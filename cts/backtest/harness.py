"""Backtest harness: the event loop of plan D.3 over one symbol (plan task E-17).

Per bar, in this order (every step is causal by construction):

1. **open of bar t** — settlements whose nominal instant *is* the bar's open (the data
   carries millisecond jitter) are applied first, to the position carried into the bar;
   then the simulator fills the orders decided at the close of *t−1* (never earlier);
   then any settlement later inside the bar; then the book is marked at the close and
   the liquidation check runs; the PnL identity and the venue/book reconciliation are
   asserted. Funding notional is valued at the mark price known at the settlement
   instant (``MarketData.mark_known_at``), see docs/HYPOTHESIS_ERRATA.md.
2. **close of bar t** — the structure signal of the bar (precomputed causally, E-11),
   the regime label (E-12a), the risk engine's per-bar update (halts, caps), the
   strategy's target, the allocator's intents, one risk decision per intent, and the
   OMS submission of every approved order into the simulator's queue for bar *t+1*.

Warm-up bars (before ``start_ms``) feed the structure engine, the regime detector,
the strategy and the risk engine's volatility state, but no order is ever created on
them and they are absent from the equity curve and the per-bar log.

The trial is registered in the SQLite trial registry (``state/trials.db``,
:mod:`cts.validation.registry`, plan E-18) **before** the loop starts (plan D.3 step 7,
G.7) and completed with status and metrics afterwards (an interrupted run, Ctrl-C included, and a run
whose artifacts cannot be written are completed ``failed``, never left ``running``); a run whose window intersects
the validation split counts against the family's pre-registered ceiling
(docs/HYPOTHESIS.md §9) and is refused when the ceiling is reached. ``trial.json`` in
the artifact directory is a mirror of the registry row, written after completion so
that the artifacts stay self-describing; the registry is the record.

Memory (task E-49): the market data is held as columns (:mod:`cts.backtest.columns`) and each
bar is built when the loop reaches it; the per-bar rows are streamed to ``per_bar.csv`` as they
are produced and summarised on the way (:class:`~cts.backtest.result.PerBarLog`), so
``result.per_bar`` is empty unless ``keep_per_bar=True`` asks for the rows. The outputs are
byte-identical to the all-in-memory harness (``docs/HYPOTHESIS_H3_calibration/e49_memory.txt``).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import secrets
import sys
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Final

import polars as pl

from cts.backtest.columns import BarColumns, MarkBars
from cts.backtest.result import BacktestResult, DecisionRecord, EquityPoint, PerBarLog, PerBarRow
from cts.backtest.splits import (
    ForwardTrial,
    Splits,
    check_test_unlock,
    declare_forward_trial,
    declare_test_split_opening,
    declared_forward_trial,
    deferred_unlock_passed,
    git_sha,
    guard_family_may_register,
    reaches_forward,
    require_before_forward,
)
from cts.config.loader import (
    OPT_IN_RISK_LIMIT_KEYS,
    OPTIONAL_RISK_LIMIT_KEYS,
    PHASE2_RISK_LIMIT_KEYS,
    RiskLimits,
    StrategyConfig,
    load_risk_limits,
)
from cts.core.time import format_utc, interval_to_ms, nominal_settlement_ms
from cts.core.types import ZERO, Bar, OrderIntent, RiskDecision
from cts.data.binance_vision import Dataset, Manifest
from cts.data.loader import DataIntegrityError, SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.book import PortfolioState
from cts.execution.oms import OmsStore, OrderManagementSystem, StateCorruptionError
from cts.execution.sim import SimConfig, SimulatedExchange
from cts.features.regime import RegimeDetector
from cts.features.structure import StructureSeries, compute_structure, engine_config_from_params
from cts.portfolio.allocator import Allocator, unit_notional_from_config
from cts.risk.audit import AuditLog
from cts.risk.engine import MarketState, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, RiskPolicy
from cts.strategies.base import BaseStrategy
from cts.strategies.catalog import build_strategy
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import trial_ceiling_for
from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRecord, TrialRegistry

DEFAULT_ARTIFACTS_DIR: Final[Path] = Path("artifacts")
DEFAULT_WARMUP_BARS: Final[int] = 8_760  # 365 days at 1h: covers TSM's 13 month-end closes and the vol baseline
ROOT: Final[Path] = Path(__file__).resolve().parents[2]


class HarnessError(RuntimeError):
    """A run could not be set up or finished (bad window, no data, trial not allowed)."""


# --------------------------------------------------------------------------------------
# market data bundle
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MarketData:
    """Bars, mark bars and funding settlements of one symbol, including warm-up history.

    ``bars`` may be given as any sequence of :class:`Bar` (the in-memory fixtures) or as a
    :class:`~cts.backtest.columns.BarColumns` (the silver loader); it is held as a ``BarColumns``
    either way (:attr:`columns`), the given objects kept as they are. ``mark_by_open`` likewise
    becomes a :class:`~cts.backtest.columns.MarkBars` view over :attr:`marks` (E-49).
    """

    symbol: str
    interval: str
    bars: Sequence[Bar]
    mark_by_open: Mapping[int, Bar]
    funding: tuple[tuple[int, Decimal], ...]  # (settlement_ms, rate), strictly increasing
    data_manifest_hash: str = ""
    source: str = "<memory>"
    #: the interval the funding data declares per settlement (``funding_interval_hours``, DATA_NOTES §9); empty
    #: when unknown (in-memory fixtures), else one entry per settlement. E-44's time-based signal reads it.
    funding_interval_hours: tuple[int | None, ...] = ()
    #: the mark bars as columns (``None`` without any mark bar); ``mark_by_open`` is the mapping view over them
    marks: BarColumns | None = field(default=None, init=False, repr=False)
    settlement_times: tuple[int, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.bars:
            raise HarnessError("no bars")
        columns = self.bars if isinstance(self.bars, BarColumns) else BarColumns.from_bars(self.bars)
        object.__setattr__(self, "bars", columns)
        marks = MarkBars.from_mapping(self.mark_by_open)
        object.__setattr__(self, "marks", None if marks is None else marks.columns)
        object.__setattr__(self, "mark_by_open", {} if marks is None else marks)
        for a, b in zip(self.funding, self.funding[1:], strict=False):
            if b[0] <= a[0]:
                raise HarnessError("funding settlements must be strictly increasing")
        if self.funding_interval_hours and len(self.funding_interval_hours) != len(self.funding):
            raise HarnessError("funding_interval_hours needs one entry per settlement (or none)")
        object.__setattr__(self, "settlement_times", tuple(t for t, _ in self.funding))

    @property
    def columns(self) -> BarColumns:
        """The bars as a :class:`BarColumns` (what ``bars`` holds after construction)."""
        assert isinstance(self.bars, BarColumns)
        return self.bars

    @property
    def interval_ms(self) -> int:
        return interval_to_ms(self.interval)

    def mark_for(self, bar: Bar) -> Bar | None:
        if self.marks is None:
            return None
        i = self.marks.index_of_open(bar.open_time_ms)
        return None if i < 0 else self.marks.bar(i)

    def mark_known_at(self, ts_ms: int) -> Bar | None:
        """The most recent mark bar that ended at or before ``ts_ms`` and at most one interval earlier."""
        if self.marks is None:
            return None
        i = self.marks.index_closed_at_or_before(ts_ms)
        if i < 0:
            return None
        if self.marks.close_time_at(i) < ts_ms - self.interval_ms:
            return None  # stale by more than one interval: treat as missing
        return self.marks.bar(i)

    def settlements_at_open(self, bar: Bar) -> tuple[tuple[int, Decimal], ...]:
        """Settlements inside the bar whose nominal instant is the bar's open (millisecond jitter tolerated)."""
        return tuple(
            s
            for s in self.settlements_in(bar.open_time_ms, bar.close_time_ms)
            if nominal_settlement_ms(s[0]) == bar.open_time_ms
        )

    def settlements_later_in(self, bar: Bar) -> tuple[tuple[int, Decimal], ...]:
        return tuple(
            s
            for s in self.settlements_in(bar.open_time_ms, bar.close_time_ms)
            if nominal_settlement_ms(s[0]) != bar.open_time_ms
        )

    def settlements_in_gap(self, prev_bar: Bar | None, bar: Bar) -> tuple[tuple[int, Decimal], ...]:
        """Settlements after ``prev_bar``'s close and before ``bar``'s open: none unless klines are missing between
        the two (E-71 S8)."""
        if prev_bar is None or prev_bar.close_time_ms + 1 >= bar.open_time_ms:
            return ()
        return self.settlements_in(prev_bar.close_time_ms + 1, bar.open_time_ms - 1)

    def settlements_in(self, start_ms: int, end_ms: int) -> tuple[tuple[int, Decimal], ...]:
        times = self.settlement_times
        lo = bisect_right(times, start_ms - 1)
        hi = bisect_right(times, end_ms)
        return self.funding[lo:hi]

    def last_funding_at(self, ts_ms: int) -> tuple[Decimal, int] | None:
        """The most recent settled rate at or before ``ts_ms`` (what is *known* at a decision time)."""
        i = bisect_right(self.settlement_times, ts_ms)
        if i == 0:
            return None
        t, rate = self.funding[i - 1]
        return rate, t


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def data_manifest_hash(store: SilverStore, symbol: str, interval: str, start_ms: int, end_ms: int) -> str:
    """SHA-256 over the sorted sha256 of every silver month file a run reads (plan F.4 item 9).

    It hashes the files' bytes without the loader, so a window that ends after the test split's end raises
    :class:`~cts.backtest.splits.ForwardDataError` before any file is opened (E-73). Every caller reaches it after the
    loader has admitted the same window, so no admitted run meets this refusal. Since E-75 that includes a forward
    trial's window, inside a run from a store that declared the trial
    (:func:`~cts.backtest.splits.declare_forward_trial`): the hash asks the loader's question on the same trial's
    behalf; outside such a run it is refused as before.
    """
    from cts.core.time import month_of

    require_before_forward(start_ms, end_ms, what="data manifest window", trial=declared_forward_trial())

    months = {month_of(start_ms), month_of(end_ms)}
    t = start_ms
    while t < end_ms:
        months.add(month_of(t))
        t += 28 * 24 * 3_600_000
    digests: list[str] = []
    for dataset, iv in (
        (Dataset.KLINES, interval),
        (Dataset.MARK_PRICE_KLINES, interval),
        (Dataset.FUNDING_RATE, None),
    ):
        base = store.dataset_dir(symbol, dataset, iv)
        for month in sorted(months):
            path = base / month / "data.parquet"
            if path.is_file():
                digests.append(_file_sha256(path))
    return hashlib.sha256("\n".join(sorted(set(digests))).encode("ascii")).hexdigest()


def data_set_manifest_hash(
    store: SilverStore, symbols: Iterable[str], interval: str, start_ms: int, end_ms: int
) -> tuple[str, dict[str, str]]:
    """One hash for a symbol set (E-42 item 4): the per-symbol hashes keyed by symbol, then
    :meth:`~cts.data.binance_vision.Manifest.data_set_manifest_hash` over them (sorted; order-independent).

    Returns ``(set hash, {symbol: per-symbol hash})`` so a multi-symbol trial can record both. A symbol without any
    silver file in the window still contributes (the hash of an empty file list), so a missing symbol changes the set
    hash rather than disappearing from it.
    """
    per_symbol = {s: data_manifest_hash(store, s, interval, start_ms, end_ms) for s in set(symbols)}
    if not per_symbol:
        raise HarnessError("data_set_manifest_hash needs at least one symbol")
    return Manifest.data_set_manifest_hash(per_symbol), dict(sorted(per_symbol.items()))


def load_market_data(
    store: SilverStore, symbol: str, interval: str, start_ms: int, end_ms: int, warmup_bars: int
) -> MarketData:
    """Bars from ``start − warmup`` (clamped to the symbol's listing) to ``end``, with mark bars and funding."""
    if end_ms <= start_ms:
        raise HarnessError("end_ms must be after start_ms")
    record = store.registry.get(symbol)
    warm_start = max(start_ms - warmup_bars * interval_to_ms(interval), record.listed_from_ms)
    frame = store.klines(symbol, interval, warm_start, end_ms)
    if frame.height == 0:
        raise HarnessError(f"no {symbol} {interval} bars between {format_utc(warm_start)} and {format_utc(end_ms)}")
    bars = BarColumns.from_frame(frame, symbol)  # validated once here, as every bar was when it was built here
    if bars.open_time_ms.item(-1) < start_ms:
        raise HarnessError("no bars inside the run window")
    # only "no such dataset" falls back (E-65): a damaged or mis-ordered mark or funding file refuses the run as a
    # damaged kline file does, before the trial is registered
    marks: BarColumns | None
    try:
        mark_frame = store.klines(symbol, interval, warm_start, end_ms, dataset=Dataset.MARK_PRICE_KLINES)
        marks = BarColumns.from_frame(mark_frame, symbol) if mark_frame.height else None
    except DataIntegrityError as exc:  # no mark dataset at all: no bar has a mark bar (mark_missing; the
        # risk engine approves no entry without a mark price, mark_price_unknown)
        if "no silver data" not in str(exc):
            raise
        marks = None
    try:
        funding, intervals = funding_from_frame(store.funding(symbol, warm_start, end_ms))
    except DataIntegrityError as exc:  # no funding dataset at all: no settlement is charged
        if "no silver data" not in str(exc):
            raise
        funding, intervals = (), ()
    return MarketData(
        symbol=symbol,
        interval=interval,
        bars=bars,
        mark_by_open={} if marks is None else MarkBars(marks),
        funding=funding,
        data_manifest_hash=data_manifest_hash(store, symbol, interval, warm_start, end_ms),
        source=str(store.data_dir),
        funding_interval_hours=intervals,
    )


def funding_from_frame(
    funding_df: pl.DataFrame,
) -> tuple[tuple[tuple[int, Decimal], ...], tuple[int | None, ...]]:
    """``((settlement_ms, rate), ...)`` and the declared interval hours per settlement from a silver funding frame.

    The interval column is optional (older fixtures); absent or null entries are ``None``. A null rate refuses the
    frame with :class:`DataIntegrityError` naming the symbol, the dataset and the first such settlement, as the
    loader names a mis-ordered one (E-67; it was a bare ``decimal.InvalidOperation``).
    """
    nulls = funding_df.filter(pl.col("funding_rate").is_null()) if funding_df.height else funding_df
    if nulls.height:
        symbol = f"{nulls['symbol'][0]} " if "symbol" in nulls.columns else ""
        raise DataIntegrityError(
            f"{symbol}{Dataset.FUNDING_RATE}: {nulls.height} rows hold a null funding_rate "
            f"(first at {nulls['funding_time_ms'][0]})"
        )
    has_interval = "funding_interval_hours" in funding_df.columns
    funding: list[tuple[int, Decimal]] = []
    intervals: list[int | None] = []
    for row in funding_df.iter_rows(named=True):
        funding.append((int(row["funding_time_ms"]), Decimal(str(row["funding_rate"]))))
        declared = row["funding_interval_hours"] if has_interval else None
        intervals.append(None if declared is None else int(declared))
    return tuple(funding), tuple(intervals) if has_interval else ()


# --------------------------------------------------------------------------------------
# run specification
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunSpec:
    strategy_config: StrategyConfig
    risk_limits: RiskLimits
    sim_config: SimConfig
    symbol: str
    interval: str
    start_ms: int
    end_ms: int
    split: str | None = None
    warmup_bars: int = DEFAULT_WARMUP_BARS
    purpose: str = "research"
    hypothesis_id: str = "H1"
    unlock_test: bool = False
    registry: SymbolRegistry | None = None
    realized_vol_baseline: Decimal | None = None
    trial_id: str | None = None
    notes: Mapping[str, object] = field(default_factory=dict)

    @property
    def cost_multiplier(self) -> Decimal:
        return self.sim_config.cost_multiplier

    def config_record(self) -> dict[str, object]:
        """Deterministic configuration summary written to ``config.json`` and the trial record."""
        return {
            "strategy": self.strategy_config.strategy,
            "variant": self.strategy_config.variant,
            "strategy_id": self.strategy_config.strategy_id,
            "params": _plain(self.strategy_config.params),
            "config_hash": self.strategy_config.config_hash,
            "risk": {
                # the optional halt-with-resume keys appear only when the YAML sets them (Phase 1 config.json unchanged)
                "limits": {
                    k: _plain(getattr(self.risk_limits, k))
                    for k in (
                        *_RISK_KEYS,
                        *OPTIONAL_RISK_LIMIT_KEYS,
                        *PHASE2_RISK_LIMIT_KEYS,
                        *OPT_IN_RISK_LIMIT_KEYS,
                    )
                    if k in _RISK_KEYS or getattr(self.risk_limits, k) is not None
                },
                "config_hash": self.risk_limits.config_hash,
                "realized_vol_baseline": None
                if self.realized_vol_baseline is None
                else str(self.realized_vol_baseline),
            },
            "execution": {**self.sim_config.as_dict(), "config_hash": self.sim_config.config_hash},
            "symbol": self.symbol,
            "interval": self.interval,
            "window": {"start_ms": self.start_ms, "end_ms": self.end_ms, "split": self.split},
            "warmup_bars": self.warmup_bars,
            "cost_multiplier": str(self.cost_multiplier),
            "purpose": self.purpose,
            "hypothesis_id": self.hypothesis_id,
            "notes": _plain(self.notes),
        }


_RISK_KEYS: Final[tuple[str, ...]] = (
    "max_position_notional_usd",
    "max_order_notional_usd",
    "min_order_notional_usd",
    "max_leverage",
    "max_daily_loss_pct",
    "drawdown_halt_pct",
    "max_funding_rate_abs",
    "max_realized_vol_multiple",
    "stale_bar_intervals",
)


def _plain(obj: object) -> object:
    if isinstance(obj, Mapping):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_plain(v) for v in obj]
    if isinstance(obj, Decimal):
        return format(obj, "f")
    return obj


def _plain_mapping(obj: Mapping[str, object]) -> Mapping[str, object]:
    plain = _plain(obj)
    assert isinstance(plain, Mapping)
    return plain


def new_trial_id(spec: RunSpec) -> str:
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{spec.strategy_config.strategy}-{spec.strategy_config.variant}-{secrets.token_hex(3)}"


# --------------------------------------------------------------------------------------
# the harness
# --------------------------------------------------------------------------------------


class Backtest:
    def __init__(
        self,
        spec: RunSpec,
        data: MarketData,
        *,
        artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
        strategy: BaseStrategy | None = None,
        hypothesis_path: Path | None = None,
        preregistration_path: Path | None = None,
        splits: Splits | None = None,
        registry: TrialRegistry | None = None,
        registry_path: Path = DEFAULT_REGISTRY_PATH,
        keep_per_bar: bool = False,
    ) -> None:
        if data.symbol != spec.symbol:
            raise HarnessError("market data symbol does not match the run")
        self.spec = spec
        self.data = data
        #: E-49: the per-bar rows are streamed to ``per_bar.csv``; keep them in ``result.per_bar`` only when asked
        self.keep_per_bar = keep_per_bar
        self.trial_id = spec.trial_id or new_trial_id(spec)
        self.out_dir = artifacts_dir / "runs" / self.trial_id
        self.strategy = strategy if strategy is not None else build_strategy(spec.strategy_config, spec.symbol)
        # the governing document and record of the run's family (E-47): H1 → docs/HYPOTHESIS.md, H3 and H3-dev →
        # docs/HYPOTHESIS_H3.md; an explicit path (tests, a frozen copy) wins
        governing = governing_paths(spec.hypothesis_id)
        self.hypothesis_path = hypothesis_path if hypothesis_path is not None else governing.document
        self.preregistration_path = preregistration_path if preregistration_path is not None else governing.record
        self.splits = splits
        self.registry = registry  # None: the default registry is opened (and closed) by run()
        self.registry_path = registry_path
        self.git_sha = git_sha()
        self.result = BacktestResult(
            trial_id=self.trial_id,
            symbol=spec.symbol,
            strategy_id=self.strategy.strategy_id,
            start_ms=spec.start_ms,
            end_ms=spec.end_ms,
            initial_equity_usd=spec.sim_config.initial_equity_usd,
            config=spec.config_record(),
        )

    # ---- trial registration (plan E-18) ----------------------------------------------

    def _splits(self) -> Splits:
        return self.splits if self.splits is not None else Splits.load()

    def _guard_test_split(self) -> None:
        """The governing family's document and record, and this trial's id as the single-opening token (E-38).

        Every check runs here, before registration, but the marker is not written yet: :meth:`_open_test_split`
        writes it once the trial is registered. The run's hypothesis id goes with it: a decided family never unlocks
        the test split, whatever document the run was given (E-60). Neither does a document the parser does not
        accept as the family's pre-registration, nor a record of another family than the document's (E-62), nor,
        since E-69, a record that is missing, cannot be read or names no family: the record must be the family's own.
        The run's default record is the family map's for its id, so a run under a family without one is refused here,
        before its trial is registered.
        """
        if self._splits().touches_test(self.spec.start_ms, self.spec.end_ms):
            check_test_unlock(
                self.spec.unlock_test,
                self.hypothesis_path,
                record_path=self.preregistration_path,
                opening_token=self.trial_id,
                write_marker=False,
                hypothesis_id=self.spec.hypothesis_id,
            )

    def _open_test_split(self, registry: TrialRegistry) -> None:
        """Record the single opening of the test split (E-38) for the registered trial, with the guard's arguments.

        Only after registration: a trial the registry refuses (the family ceiling, a duplicate id) leaves no marker.
        A run from a store whose reads unlocked the split for its warm-up alone is recorded too, as those reads
        recorded it themselves before. Should the record be refused now (another process opened the split since the
        guard), the registered row is completed as failed before the refusal propagates.
        """
        if not (
            self._splits().touches_test(self.spec.start_ms, self.spec.end_ms) or deferred_unlock_passed(self.trial_id)
        ):
            return
        try:
            check_test_unlock(
                self.spec.unlock_test,
                self.hypothesis_path,
                record_path=self.preregistration_path,
                opening_token=self.trial_id,
                write_marker=True,
                hypothesis_id=self.spec.hypothesis_id,
            )
        except BaseException as exc:
            registry.complete(self.trial_id, "failed", error=f"{type(exc).__name__}: {exc}")
            raise

    def forward_trial(self) -> ForwardTrial:
        """This run as the trial a read past the test split's end would be made for (E-75)."""
        return ForwardTrial(self.spec.hypothesis_id, Path(self.hypothesis_path), self.spec.start_ms, self.spec.end_ms)

    def _guard_forward(self) -> None:
        """No run reaches past the test split's end (E-72): neither its window nor the data it was given, whatever
        its id, document or flags. After every earlier refusal, so each reads as it did, and before the trial is
        registered, so a refused run leaves no row and no marker.

        Since E-75 one run is admitted: its governing document is a frozen, undecided, parsed pre-registration of its
        id's family that declares a forward window, its window lies inside that window, and all its data, warm-up
        included, lie after the test split's end and not after its window
        (:func:`~cts.backtest.splits.require_before_forward` with this trial). Every other run is refused as before.
        """
        trial = self.forward_trial()
        require_before_forward(self.spec.start_ms, self.spec.end_ms, trial_id=self.trial_id, trial=trial)
        first, last = self.data.bars[0], self.data.bars[-1]
        require_before_forward(
            last.open_time_ms,
            last.close_time_ms,
            what="last bar of the run's data",
            trial_id=self.trial_id,
            trial=trial,
        )
        # E-75: an admitted forward run's whole data, its warm-up included (no earlier call can reach past the boundary)
        require_before_forward(
            first.open_time_ms, last.close_time_ms, what="run's data", trial_id=self.trial_id, trial=trial
        )

    def _guard_family(self) -> None:
        """A withdrawn or closed family registers nothing; a draft one registers no validation read (E-47, E-57);
        neither does a decided one (H1, H3, H4), whose train-only trials stay admitted (E-60, ``DecidedFamilyError``),
        nor an id whose governing document is missing, has no §8.1 block or is another family's (E-61): a validation
        read is registered under a frozen governing document or not at all. Frozen means parsed (E-62): a §8.1 block
        that reads as frozen and that the parser does not accept as the family's pre-registration is refused too.
        """
        guard_family_may_register(
            self.spec.hypothesis_id,
            self.hypothesis_path,
            reads_validation=self.reads_validation(),
            trial_id=self.trial_id,
        )

    def reads_validation(self) -> bool:
        """Whether the run window intersects the validation split (the counting rule of HYPOTHESIS.md §9)."""
        return "validation" in self._splits().overlapping(self.spec.start_ms, self.spec.end_ms)

    def reads_forward(self) -> bool:
        """Whether the run window reaches past the test split's end: a forward trial, which :meth:`_guard_forward`
        admits under its document's forward window alone and which rule R1 counts as a validation read (E-75)."""
        return reaches_forward(self.spec.end_ms)

    def trial_record(self) -> TrialRecord:
        """The registry row of this run as registered before the first bar (status ``running``)."""
        spec = self.spec
        return TrialRecord(
            trial_id=self.trial_id,
            created_utc=dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            hypothesis_id=spec.hypothesis_id,
            strategy=spec.strategy_config.strategy,
            variant=spec.strategy_config.variant,
            params_json=json.dumps(_plain(spec.strategy_config.params), sort_keys=True),
            config_hash=spec.strategy_config.config_hash,
            risk_config_hash=spec.risk_limits.config_hash,
            execution_config_hash=spec.sim_config.config_hash,
            data_manifest_hash=self.data.data_manifest_hash,
            git_sha=self.git_sha,
            symbol=spec.symbol,
            interval=spec.interval,
            # E-75: a forward trial is recorded as such and counted under rule R1 as a validation read is
            split=spec.split
            or "+".join(self._splits().overlapping(spec.start_ms, spec.end_ms))
            or ("forward" if self.reads_forward() else "none"),
            reads_validation=self.reads_validation() or self.reads_forward(),
            window_start_ms=spec.start_ms,
            window_end_ms=spec.end_ms,
            warmup_bars=spec.warmup_bars,
            cost_multiplier=str(spec.cost_multiplier),
            purpose=spec.purpose,
            status="running",
            artifacts_dir=str(self.out_dir),
            python=sys.version.split()[0],
            platform=platform.platform(),
            notes_json=json.dumps(
                {
                    "data_source": self.data.source,
                    "window_utc": {"start": format_utc(spec.start_ms), "end": format_utc(spec.end_ms)},
                    "strategy_id": self.strategy.strategy_id,
                    **{str(k): v for k, v in _plain_mapping(spec.notes).items()},
                },
                sort_keys=True,
                default=str,
            ),
        )

    def _register(self, registry: TrialRegistry) -> None:
        ceiling = trial_ceiling_for(self.spec.hypothesis_id, self.hypothesis_path)
        registry.register(self.trial_record(), ceiling=ceiling)

    def _write_trial_mirror(self, registry: TrialRegistry) -> None:
        record = registry.get(self.trial_id)
        if record is None:  # pragma: no cover - registered a few lines earlier
            raise HarnessError(f"trial {self.trial_id} vanished from the registry")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        payload = {**record.to_dict(), "registry": str(registry.path) if registry.path is not None else ":memory:"}
        text = json.dumps(payload, sort_keys=True, indent=2, default=str)
        (self.out_dir / "trial.json").write_text(text + "\n", encoding="utf-8")

    # ---- run -------------------------------------------------------------------------

    def run(self) -> BacktestResult:
        self._guard_family()
        self._guard_test_split()
        self._guard_forward()
        owns_registry = self.registry is None
        trials = self.registry if self.registry is not None else TrialRegistry(self.registry_path)
        try:
            self._register(trials)  # logged before running (plan D.3 step 7; HYPOTHESIS.md §9)
            self._open_test_split(trials)  # the single opening is recorded for a registered trial only (E-38)
            try:
                return self._run(trials)
            except BaseException as exc:
                fail_row_left_running(trials, self.trial_id, exc)
                raise
        finally:
            if owns_registry:
                trials.close()

    def _run(self, trials: TrialRegistry) -> BacktestResult:
        spec = self.spec
        state_dir = self.out_dir / "state"
        ledger = ApprovalLedger(state_dir / "approvals.db")
        audit = AuditLog(self.out_dir / "audit.jsonl")
        registry = spec.registry if spec.registry is not None else SymbolRegistry.load()
        policy = RiskPolicy(
            limits=spec.risk_limits,
            registry=registry,
            interval_ms=interval_to_ms(spec.interval),
            realized_vol_baseline=spec.realized_vol_baseline,
        )
        engine = RiskEngine(policy, ledger, audit, session_id=self.trial_id, git_sha=self.git_sha)
        book = PortfolioState(spec.sim_config.initial_equity_usd)
        store = OmsStore(state_dir / "oms.db")
        oms = OrderManagementSystem(ledger, store)
        sim = SimulatedExchange(spec.sim_config, book, oms)
        oms.attach_adapter(sim)
        allocator = Allocator(
            unit_notional_from_config(spec.strategy_config),
            compounding=spec.sim_config.compounding,
            initial_equity_usd=spec.sim_config.initial_equity_usd,
        )
        regime = RegimeDetector()
        series: StructureSeries = compute_structure(
            self.data.bars, engine_config_from_params(spec.strategy_config.params)
        )
        result = self.result
        result.structure_events = tuple(s for s in series.signals if s.close_time_ms >= spec.start_ms)
        result.config["structure_engine"] = _plain(vars(engine_config_from_params(spec.strategy_config.params)))

        strategy = self.strategy
        symbol = spec.symbol
        mark_missing_checks = 0
        status, error = "completed", None
        loop_error: BaseException | None = None  # propagating from the loop: nothing in the finish replaces it
        per_bar_log = PerBarLog(self.out_dir / "per_bar.csv", keep_rows=self.keep_per_bar)
        try:
            prev_bar: Bar | None = None
            for bar in self.data.bars:
                in_window = bar.open_time_ms >= spec.start_ms
                mark_bar = self.data.mark_for(bar)
                if in_window:
                    at_open = self.data.settlements_at_open(bar)
                    # E-71 (S8): a settlement that fell where the klines have a gap is charged here too, on the
                    # position carried through the gap, as the symbol-set harness charges it (BACKTEST_PROTOCOL.md
                    # §9.2). Without a gap there is none and the call below is the one it always was.
                    in_gap = self.data.settlements_in_gap(prev_bar, bar)
                    if in_gap:
                        sim.on_settlements(
                            bar,
                            in_gap + at_open,
                            mark_known_at=self.data.mark_known_at,
                            prev_bar=prev_bar,
                            allow_before_open=True,
                        )
                    elif at_open:  # charged on the position carried into the bar, before this bar's fills
                        sim.on_settlements(bar, at_open, mark_known_at=self.data.mark_known_at, prev_bar=prev_bar)
                    sim.on_bar_open(bar)
                    later = self.data.settlements_later_in(bar)
                    if later:
                        sim.on_settlements(bar, later, mark_known_at=self.data.mark_known_at, prev_bar=prev_bar)
                    sim.on_bar_close(bar, mark_bar)
                    if mark_bar is None and not book.position(symbol).is_flat:
                        mark_missing_checks += 1
                    book.assert_identity()
                    recon = oms.reconcile(sim.snapshot(), book)
                    if not recon.consistent:
                        self._dump_state(book, engine, strategy)
                        raise StateCorruptionError("; ".join(recon.differences))
                else:
                    sim.on_bar_close(bar, mark_bar)
                prev_bar = bar

                known = self.data.last_funding_at(bar.close_time_ms)
                market = MarketState(
                    bar=bar,
                    now_ms=bar.close_time_ms,
                    mark_price=None if mark_bar is None else mark_bar.close,
                    last_funding_rate=None if known is None else known[0],
                    last_funding_time_ms=None if known is None else known[1],
                )
                label = regime.update(bar)
                structure = series.last_at(bar.close_time_ms)
                position = book.position(symbol)

                flattened = False
                if in_window:
                    actions = engine.on_bar(book, market)
                    if actions.flatten_all:
                        flattened = True
                        for sym, pos in book.positions.items():
                            price = book.mark_price(sym) or bar.close
                            for it in allocator.flatten(bar.close_time_ms, strategy.strategy_id, pos, price):
                                self._decide(engine, oms, book, market, it, "risk_flatten")
                    elif actions.flatten_outstanding:
                        # only with flatten_until_flat (docs/RISK_POLICY.md §2): an earlier flatten did not fill
                        for sym, pos in book.positions.items():
                            if pos.is_flat or sim.has_queued(sym):
                                continue
                            price = book.mark_price(sym) or bar.close
                            for it in allocator.flatten(bar.close_time_ms, strategy.strategy_id, pos, price):
                                flattened = True
                                self._decide(engine, oms, book, market, it, "risk_flatten")
                    elif actions.position_cap_usd:
                        for sym, cap in actions.position_cap_usd.items():
                            exposure = book.exposure_usd(sym)
                            if exposure > cap:
                                price = book.mark_price(sym) or bar.close
                                for it in allocator.reduce(
                                    bar.close_time_ms, strategy.strategy_id, book.position(sym), price, exposure - cap
                                ):
                                    self._decide(engine, oms, book, market, it, "risk_reduce")
                elif engine.policy.warms_volatility:
                    # only with volatility_state_from_warmup (docs/RISK_POLICY.md §2): the limit is warm at the
                    # first in-window close; nothing else of the engine sees a warm-up bar
                    engine.observe_warmup((bar,))

                signal = strategy.on_bar(bar, structure, label, position)
                if in_window:
                    if signal is not None and not flattened:
                        for it in allocator.intents(signal, position, bar.close, book.equity_usd):
                            self._decide(engine, oms, book, market, it, "strategy")
                    per_bar_log.append(
                        PerBarRow(
                            close_time_ms=bar.close_time_ms,
                            symbol=symbol,
                            strategy_id=strategy.strategy_id,
                            regime=label.value,
                            target_direction="none" if signal is None else signal.target_direction,
                            position_quantity=position.quantity,
                            equity_usd=book.equity_usd,
                            close_usd=bar.close,
                        )
                    )
                    result.equity.append(
                        EquityPoint(
                            close_time_ms=bar.close_time_ms,
                            equity_usd=book.equity_usd,
                            cash_usd=book.cash_usd,
                            unrealized_usd=book.unrealized_pnl_usd,
                            realized_usd=book.realized_pnl_usd,
                            fees_usd=book.fees_usd,
                            funding_usd=book.funding_usd,
                        )
                    )
            result.cancelled_at_end = sim.end_of_data(self.data.columns.last_close_time_ms)
        except BaseException as exc:
            # BaseException: a KeyboardInterrupt or SystemExit truncates the run like any error, and a truncated run
            # is never completed (the campaign runner reuses a completed trial as a finished one)
            status, error = "failed", f"{type(exc).__name__}: {exc}"
            loop_error = exc
            self._dump_state(book, engine, strategy)
            raise
        finally:
            # nothing below may leave the row 'running': a write that fails (a full disk, a serialisation error) fails
            # the trial, the stores are closed and the row is completed whatever happened, then the first such error
            # propagates unless the loop's own exception already does (see _raise_finish_errors)
            finish_errors: list[Exception] = []
            _best_effort(finish_errors, per_bar_log.close)
            if finish_errors:
                status, error = "failed", _artifact_write_failure(error, finish_errors[0])
            result.per_bar = per_bar_log.rows
            result.per_bar_summary = per_bar_log.summary
            result.fills = list(sim.stats.fills_log)
            result.funding = list(sim.stats.funding_log)
            result.rejected_excess = list(sim.stats.excess_log)
            result.liquidations = list(sim.stats.liquidation_log)
            result.status = status
            result.error = error
            result.extra = {
                "closed_trades": book.closed_trades,
                "halted": engine.halted,
                "halt_reason": engine.halt_reason,
                "stopped": engine.stopped,
                "stop_reason": engine.stop_reason,
                "halts": engine.halts,
                "resumes": engine.resumes,
                "mark_missing_checks": mark_missing_checks,
                "ledger_recorded": ledger.count(),
                "ledger_consumed": ledger.count(consumed=True),
                "oms_fill_count": oms.fill_count(),
                "warmup_bars_loaded": self.data.columns.count_open_before(spec.start_ms),
                "invalid_bars_skipped": sum(1 for t in series.skipped_close_times if t >= spec.start_ms),
            }
            metrics: dict[str, object] | None = None
            try:
                metrics = result.write(self.out_dir, per_bar_written=True)
            except Exception as exc:
                finish_errors.append(exc)
            for close_store in (audit.close, ledger.close, store.close):
                _best_effort(finish_errors, close_store)
            if finish_errors:
                status, error = "failed", _artifact_write_failure(error, finish_errors[0])
                result.status, result.error = status, error
            trials.complete(self.trial_id, status, metrics=metrics, error=error)
            _best_effort(finish_errors, self._write_trial_mirror, trials)
            _raise_finish_errors(finish_errors, loop_error)
        return result

    def _decide(
        self,
        engine: RiskEngine,
        oms: OrderManagementSystem,
        book: PortfolioState,
        market: MarketState,
        intent: OrderIntent,
        source: str,
    ) -> RiskDecision:
        decision, record = evaluate_and_submit(engine, oms, book, market, intent, source)
        self.result.decisions.append(record)
        return decision

    def _dump_state(self, book: PortfolioState, engine: RiskEngine, strategy: BaseStrategy) -> None:
        """Best effort: a dump that cannot be written (a full disk, a state that fails to serialise) never replaces
        the exception the dump accompanies."""
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            dump = {"book": book.state_dict(), "risk": engine.state_dict(), "strategy": strategy.state_dict()}
            (self.out_dir / "state_dump.json").write_text(json.dumps(dump, sort_keys=True, indent=2, default=str))
        except Exception:  # diagnostics only: the run fails with its own exception
            pass


def fail_row_left_running(trials: TrialRegistry, trial_id: str, exc: BaseException) -> None:
    """E-71 (S12): a run that raised while it was being set up (its stores, its risk policy, its structure series:
    everything between the registration and the loop, whose own finish completes the row) is completed ``failed``
    with its error, so no registered trial stays ``running`` after its process has gone on. A row the loop's finish
    already completed is left as it is. Best effort: the run's own exception is the one that propagates."""
    try:
        row = trials.get(trial_id)
        if row is not None and row.status == "running":
            trials.complete(trial_id, "failed", error=f"{type(exc).__name__}: {exc}")
    except Exception:  # the registry itself failed: nothing more can be recorded
        pass


def _best_effort(errors: list[Exception], action: Callable[..., object], *args: object) -> None:
    """One step of a run's finish: an exception is collected in ``errors`` instead of skipping the steps after it."""
    try:
        action(*args)
    except Exception as exc:
        errors.append(exc)


def _artifact_write_failure(error: str | None, exc: Exception) -> str:
    """The registry error of a run whose artifacts could not be finished: the loop's own error, when there is one."""
    return error if error is not None else f"artifact write failed: {type(exc).__name__}: {exc}"


def _raise_finish_errors(errors: Sequence[Exception], loop_error: BaseException | None) -> None:
    """After the row is completed: the first error of the finish propagates unless the loop's exception already does;
    every other one is attached as a note to the exception that propagates, so that none is lost or masks another."""
    if not errors:
        return
    primary = loop_error if loop_error is not None else errors[0]
    for other in errors:
        if other is not primary:
            primary.add_note(f"while finishing the run: {type(other).__name__}: {other}")
    if loop_error is None:
        raise errors[0]


def evaluate_and_submit(
    engine: RiskEngine,
    oms: OrderManagementSystem,
    book: PortfolioState,
    market: MarketState,
    intent: OrderIntent,
    source: str,
) -> tuple[RiskDecision, DecisionRecord]:
    """One risk decision and, when approved, its OMS submission; the record the harness logs for it."""
    decision = engine.evaluate(intent, book, market)
    submitted = False
    if decision.approved:
        oms.submit(decision)
        submitted = True
    order = decision.approved_order
    record = DecisionRecord(
        decision_time_ms=intent.decision_time_ms,
        symbol=intent.symbol,
        strategy_id=intent.strategy_id,
        side=intent.side,
        notional_usd=intent.notional_usd,
        reduce_only=intent.reduce_only,
        approved=decision.approved,
        approved_notional_usd=decision.approved_notional_usd,
        reasons=decision.reasons,
        client_order_id=None if order is None else order.client_order_id,
        nonce=None if order is None else order.nonce,
        submitted=submitted,
        source=source,
    )
    return decision, record


# --------------------------------------------------------------------------------------
# convenience: a complete run from a silver store
# --------------------------------------------------------------------------------------


def run_from_store(
    store: SilverStore,
    spec: RunSpec,
    *,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    hypothesis_path: Path | None = None,
    preregistration_path: Path | None = None,
    registry: TrialRegistry | None = None,
    registry_path: Path = DEFAULT_REGISTRY_PATH,
    data: MarketData | None = None,
    keep_per_bar: bool = False,
) -> tuple[Backtest, BacktestResult]:
    if spec.unlock_test:
        # the single test-split opening (E-38): the trial id is the opening token for every guard of this run,
        # the store's data reads included, so it is fixed here before anything is read; the reads leave the marker
        # to the harness, which writes it once the trial is registered (a refused trial does not consume it)
        if spec.trial_id is None:
            spec = replace(spec, trial_id=new_trial_id(spec))
        assert spec.trial_id is not None
        with declare_test_split_opening(spec.trial_id, defer_marker=True):
            return _run_from_store(
                store,
                spec,
                artifacts_dir,
                hypothesis_path,
                preregistration_path,
                registry,
                registry_path,
                data,
                keep_per_bar,
            )
    return _run_from_store(
        store, spec, artifacts_dir, hypothesis_path, preregistration_path, registry, registry_path, data, keep_per_bar
    )


def _run_from_store(
    store: SilverStore,
    spec: RunSpec,
    artifacts_dir: Path,
    hypothesis_path: Path | None,
    preregistration_path: Path | None,
    registry: TrialRegistry | None,
    registry_path: Path,
    data: MarketData | None,
    keep_per_bar: bool = False,
) -> tuple[Backtest, BacktestResult]:
    if data is None:
        # E-75: the store's reads are made for this trial, so a span past the test split's end is admitted to them
        # only as the harness's own guard admits it, under the run's governing document
        document = hypothesis_path if hypothesis_path is not None else governing_paths(spec.hypothesis_id).document
        with declare_forward_trial(ForwardTrial(spec.hypothesis_id, document, spec.start_ms, spec.end_ms)):
            data = load_market_data(store, spec.symbol, spec.interval, spec.start_ms, spec.end_ms, spec.warmup_bars)
    bt = Backtest(
        spec,
        data,
        artifacts_dir=artifacts_dir,
        hypothesis_path=hypothesis_path,
        preregistration_path=preregistration_path,
        splits=store.splits,
        registry=registry,
        registry_path=registry_path,
        keep_per_bar=keep_per_bar,
    )
    return bt, bt.run()


def default_risk_limits(path: Path = DEFAULT_RISK_CONFIG_PATH) -> RiskLimits:
    return load_risk_limits(path)


def window_for_split(splits: Splits, split: str) -> tuple[int, int]:
    s = splits.get(split)
    return s.start_ms, s.end_ms


def has_position(book: PortfolioState, symbol: str) -> bool:
    return book.position(symbol).quantity != ZERO


__all__ = [
    "DEFAULT_ARTIFACTS_DIR",
    "DEFAULT_WARMUP_BARS",
    "Backtest",
    "HarnessError",
    "MarketData",
    "RunSpec",
    "Sequence",
    "data_manifest_hash",
    "data_set_manifest_hash",
    "default_risk_limits",
    "evaluate_and_submit",
    "fail_row_left_running",
    "funding_from_frame",
    "git_sha",
    "load_market_data",
    "new_trial_id",
    "run_from_store",
    "window_for_split",
]
