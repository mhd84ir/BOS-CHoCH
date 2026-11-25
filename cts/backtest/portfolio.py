"""Symbol-set backtest harness: the event loop of plan D.3 over several symbols at once (task E-43).

One loop over the **union of bar close times** of the set, aligned on ``close_time_ms``. At every
close *t*, in this order:

1. for every symbol with a bar closing at *t*, in sorted symbol order: the settlements due since
   the symbol's previous processed bar (those at the bar's open, and any that fell inside a gap
   of this symbol) applied to the position carried into the bar, **before** the bar's fills; then
   the simulated exchange fills that symbol's orders decided at earlier closes at this bar's open
   (within its range, participation cap of this bar); then settlements later inside the bar; then
   the book is marked at the kline close; once every symbol of the close is marked, the
   **cross-margin liquidation check** runs once for the whole account (E-45: Σ maintenance margin
   over every open position at its mark — the mark close of the symbols that closed, the latest
   known mark of the others — against the equity at those marks; funding and liquidation prices
   exactly as in the single-symbol harness and ``docs/HYPOTHESIS_ERRATA.md`` E1; one position is
   the single-symbol rule to the digit);
2. the PnL identity across symbols and the venue/book reconciliation are asserted once;
3. **forced closes**: a symbol whose last loaded bar closes at *t* while the set goes on is closed
   by the venue at this close with twice the modelled slippage (``forced_close_slippage_multiplier``),
   its queued orders cancelled, an audit line written, and no further order of it is accepted
   (``docs/BACKTEST_PROTOCOL.md`` §9); the loader has already cut a delisted symbol's placeholder
   tail, so this is its last *traded* bar;
4. the risk engine's per-close update **once** on the portfolio equity (day roll, peaks, daily
   loss, drawdown halt; the volatility state of every symbol that closed), then the halts' flatten
   and the caps' reduce intents per symbol; then (E-45, when the risk YAML sets the delisting-window
   keys) the causal delisting window of every symbol seen so far is updated from what is known at
   this close — a missing settlement, a zero-volume day, a stale bar (``docs/HYPOTHESIS_H3.md`` §7.6)
   — and a position held inside the window is closed by a reduce-only intent at the next available
   open (source ``delisting_window``), its queued orders cancelled at the entry;
5. the decision source (this stage: one single-symbol strategy per symbol through the Phase-1
   allocator; E-44: a :class:`~cts.strategies.portfolio.PortfolioStrategy` and its allocator) sees
   the :class:`~cts.strategies.portfolio.CloseView` and answers per symbol; one risk decision per
   intent, in symbol order, and the OMS submission of every approved order for the symbols' next bars;
6. one per-bar row per symbol that closed, one equity point for the portfolio.

A symbol without a bar at *t* (gap, not yet listed, delisted) is skipped for that close and its
position carried, marked at its latest mark. Warm-up bars feed the structure engine, the regime
detector, the strategies and the risk engine's volatility state, trade nothing and are absent from
the logs. With one symbol the loop reduces to the single-symbol harness and produces byte-identical
``equity.csv``, ``per_bar.csv``, ``fills.jsonl``, ``funding.jsonl`` and ``decisions.jsonl``
(``tests/test_portfolio_harness.py``).

The trial is registered before the loop (status ``running``) and completed afterwards; the row's
``symbol`` names the set, ``data_manifest_hash`` is the set hash and the notes carry the symbol
list, the universe source, the screen rule id and the per-symbol hashes; the test-split lock is the
single-symbol one (``check_test_unlock`` with the family's document and record).

Memory (task E-49): the set's bars are columns built into :class:`~cts.core.types.Bar` objects
as the loop reaches each close (:mod:`cts.backtest.columns`); the per-bar rows are streamed to
``per_bar.csv`` and summarised on the way (:class:`~cts.backtest.result.PerBarLog`), so
``result.per_bar`` stays empty unless ``keep_per_bar=True``; the per-symbol structure series and
daily-volume series are built from one transient pass per symbol. Every result file is
byte-identical to the all-in-memory harness (``docs/HYPOTHESIS_H3_calibration/e49_memory.txt``).
"""

from __future__ import annotations

import datetime as dt
import json
import platform
import secrets
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol

from cts.backtest.dataset import MarketDataSet, load_market_data_set
from cts.backtest.harness import (
    _RISK_KEYS,
    DEFAULT_ARTIFACTS_DIR,
    DEFAULT_WARMUP_BARS,
    HarnessError,
    _artifact_write_failure,
    _best_effort,
    _plain,
    _plain_mapping,
    _raise_finish_errors,
    evaluate_and_submit,
    fail_row_left_running,
)
from cts.backtest.result import (
    DecisionRecord,
    EquityPoint,
    PerBarLog,
    PerBarRow,
    PerBarSummary,
    dec_text,
    per_bar_summary_of,
    write_event_files,
    write_jsonl,
)
from cts.backtest.splits import (
    ForwardTrial,
    Splits,
    check_test_unlock,
    declare_forward_trial,
    declare_test_split_opening,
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
)
from cts.core.time import MS_PER_HOUR, day_of, format_utc, interval_to_ms, nominal_settlement_ms
from cts.core.types import ZERO, Bar, OrderIntent, Regime, RiskDecision, StructureSignal
from cts.data.loader import SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.book import PortfolioState, SymbolTotals
from cts.execution.oms import OmsStore, OrderManagementSystem, StateCorruptionError
from cts.execution.sim import (
    FillEvent,
    ForcedCloseEvent,
    FundingEvent,
    LiquidationEvent,
    RejectedExcess,
    SimConfig,
    SimulatedExchange,
)
from cts.features.regime import RegimeDetector
from cts.features.structure import StructureSeries, compute_structure, engine_config_from_params
from cts.portfolio.allocator import Allocator, unit_notional_from_config
from cts.portfolio.universe import DailyUniverse, UniverseParams
from cts.portfolio.weights import AllocationPlan, AllocatorLimits, SizingConfig, WeightsAllocator
from cts.risk.audit import AuditLog
from cts.risk.delisting import DelistingWindowMonitor, SymbolObservation
from cts.risk.engine import MarketState, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import RiskPolicy
from cts.strategies.base import BaseStrategy
from cts.strategies.catalog import build_portfolio_strategy, build_strategy, is_portfolio_strategy
from cts.strategies.portfolio import (
    CloseView,
    DailyCloseAtClose,
    DailyCloseHistory,
    DailyVolumeAtClose,
    DailyVolumeHistory,
    FundingAtClose,
    FundingHistory,
    PortfolioStrategy,
    day_start_ms,
    is_hedged_book,
)
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import trial_ceiling_for
from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRecord, TrialRegistry

RUN_KIND: Final[str] = "symbol_set"
FORCED_CLOSE_SLIPPAGE_MULTIPLIER: Final[Decimal] = Decimal(2)
MAX_SYMBOLS_IN_LABEL: Final[int] = 8
SET_RESULT_FILES: Final[tuple[str, ...]] = (
    "equity.csv",
    "per_bar.csv",
    "fills.jsonl",
    "decisions.jsonl",
    "structure_events.jsonl",
    "funding.jsonl",
    "rejected_excess.jsonl",
    "liquidations.jsonl",
    "forced_closes.jsonl",
    "allocations.jsonl",
    "delisting_windows.jsonl",
    "metrics.json",
    "config.json",
    "data_quality.json",
)


# --------------------------------------------------------------------------------------
# decision sources (the seam for E-44)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SymbolDecision:
    """What a decision source wants for one symbol at a close: a label for the log and the intents."""

    target_direction: str
    intents: tuple[OrderIntent, ...] = ()


class DecisionSource(Protocol):
    """Asked once per close with the :class:`CloseView`; answers per symbol that closed, nothing for the others.

    Called for warm-up closes too (``view.in_window`` false) so that stateful strategies see every bar; the
    harness ignores intents outside the window, after a risk flatten of the same close and for ended symbols.
    """

    @property
    def strategy_id(self) -> str: ...

    def on_close(self, view: CloseView) -> Mapping[str, SymbolDecision]: ...

    def state_dict(self) -> dict[str, object]: ...


class OrderedDecisions(dict[str, SymbolDecision]):
    """Per-symbol decisions plus the order in which the harness must put the intents to the risk engine.

    The weights allocator orders every reduce-only intent before every opening one across symbols; a plain
    mapping is decided symbol by symbol (the per-symbol source).
    """

    def __init__(self, decisions: Mapping[str, SymbolDecision], intent_order: Sequence[OrderIntent]) -> None:
        super().__init__(decisions)
        self.intent_order: tuple[OrderIntent, ...] = tuple(intent_order)


class PortfolioStrategySource:
    """E-44's source: a :class:`~cts.strategies.portfolio.PortfolioStrategy` through the weights allocator.

    At a decision (weights returned) the allocator plans the intents against the view's positions and the
    plan is recorded (``allocations.jsonl``); at every other close the book is held. Every symbol with a bar
    at the close gets the direction of its held target weight as its per-bar label.
    """

    def __init__(self, strategy: PortfolioStrategy, allocator: WeightsAllocator) -> None:
        self.strategy = strategy
        self.allocator = allocator
        self.plans: list[AllocationPlan] = []
        self.held_weights: dict[str, Decimal] = {}

    @property
    def strategy_id(self) -> str:
        return self.strategy.strategy_id

    def on_close(self, view: CloseView) -> OrderedDecisions:
        weights = self.strategy.on_close(view)
        order: tuple[OrderIntent, ...] = ()
        by_symbol: dict[str, list[OrderIntent]] = {}
        if weights is not None:
            record_fn = getattr(self.strategy, "decision_record", None)
            record = record_fn() if callable(record_fn) else {}
            plan = self.allocator.plan(weights, view, self.strategy_id, strategy_record=record)
            self.plans.append(plan)
            self.held_weights = {s: w for s, w in weights.items() if w != ZERO}
            if view.in_window:
                order = plan.intents
                for it in order:
                    by_symbol.setdefault(it.symbol, []).append(it)
        out: dict[str, SymbolDecision] = {}
        for symbol in set(view.bars) | set(by_symbol):
            w = self.held_weights.get(symbol, ZERO)
            label = "long" if w > ZERO else "short" if w < ZERO else "flat"
            out[symbol] = SymbolDecision(label, tuple(by_symbol.get(symbol, ())))
        return OrderedDecisions(out, order)

    def state_dict(self) -> dict[str, object]:
        return {
            "kind": "portfolio",
            "strategy": self.strategy.state_dict(),
            "allocator": self.allocator.state_dict(),
            "held_weights": {s: str(w) for s, w in sorted(self.held_weights.items())},
        }


class PerSymbolStrategies:
    """This stage's source: one single-symbol strategy per symbol and the Phase-1 allocator (one net position each)."""

    def __init__(self, strategies: Mapping[str, BaseStrategy], allocator: Allocator) -> None:
        if not strategies:
            raise HarnessError("PerSymbolStrategies needs at least one strategy")
        ids = {s.strategy_id for s in strategies.values()}
        if len(ids) != 1:
            raise HarnessError(f"every symbol must run the same strategy configuration, got {sorted(ids)}")
        for symbol, strategy in strategies.items():
            if strategy.symbol != symbol:
                raise HarnessError(f"strategy of {strategy.symbol} filed under {symbol}")
        self.strategies = dict(sorted(strategies.items()))
        self.allocator = allocator
        self._strategy_id = ids.pop()

    @property
    def strategy_id(self) -> str:
        return self._strategy_id

    def on_close(self, view: CloseView) -> dict[str, SymbolDecision]:
        out: dict[str, SymbolDecision] = {}
        for symbol, bar in view.bars.items():
            strategy = self.strategies.get(symbol)
            if strategy is None:
                raise HarnessError(f"no strategy for {symbol}")
            position = view.positions[symbol]
            signal = strategy.on_bar(bar, view.structure.get(symbol), view.regime[symbol], position)
            if signal is None:
                out[symbol] = SymbolDecision("none")
                continue
            intents: tuple[OrderIntent, ...] = ()
            if view.in_window and symbol not in view.ended:
                intents = self.allocator.intents(signal, position, bar.close, view.equity_usd)
            out[symbol] = SymbolDecision(signal.target_direction, intents)
        return out

    def state_dict(self) -> dict[str, object]:
        return {"kind": "per_symbol", "strategies": {s: st.state_dict() for s, st in self.strategies.items()}}


# --------------------------------------------------------------------------------------
# run specification
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PortfolioRunSpec:
    strategy_config: StrategyConfig
    risk_limits: RiskLimits
    sim_config: SimConfig
    symbols: tuple[str, ...]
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
    universe_source: str = ""
    screen_rule_id: str | None = None
    forced_close_slippage_multiplier: Decimal = FORCED_CLOSE_SLIPPAGE_MULTIPLIER
    #: per-symbol exchange minimum notional (``config/symbol_universe.csv`` ``min_notional``) for the weights
    #: allocator of a portfolio strategy (E-44); symbols absent here take the strategy's default (5 USDT)
    min_notional_usd: Mapping[str, Decimal] = field(default_factory=dict)
    #: per-symbol exchange step size (``config/symbol_universe.csv`` ``step_size``, ``LOT_SIZE.stepSize``) the
    #: simulator rounds quantities down to (E-45); symbols absent here take the execution config's ``quantity_step``
    #: (the symbols without an exchangeInfo row: 18 of the 237 union symbols). The CLI fills it with
    #: ``--exchange-step-sizes``.
    quantity_step: Mapping[str, Decimal] = field(default_factory=dict)

    def __post_init__(self) -> None:
        symbols = tuple(sorted(set(self.symbols)))
        if not symbols:
            raise HarnessError("a symbol set needs at least one symbol")
        object.__setattr__(self, "symbols", symbols)
        if self.end_ms <= self.start_ms:
            raise HarnessError("end_ms must be after start_ms")
        if self.forced_close_slippage_multiplier < ZERO:
            raise HarnessError("forced_close_slippage_multiplier must be non-negative")
        for symbol, step in self.quantity_step.items():
            if not isinstance(step, Decimal) or not step.is_finite() or step <= ZERO:
                raise HarnessError(f"quantity step of {symbol} must be a positive Decimal, got {step!r}")
            if symbol not in symbols:
                raise HarnessError(f"quantity step for {symbol}, which is not in the set")

    @property
    def cost_multiplier(self) -> Decimal:
        return self.sim_config.cost_multiplier

    @property
    def symbol_label(self) -> str:
        """The registry's ``symbol`` column: the symbols joined for small sets, else the count (list in the notes)."""
        if len(self.symbols) <= MAX_SYMBOLS_IN_LABEL:
            return "+".join(self.symbols)
        return f"set[{len(self.symbols)}]"

    def config_record(self) -> dict[str, object]:
        return {
            "run_kind": RUN_KIND,
            "strategy": self.strategy_config.strategy,
            "variant": self.strategy_config.variant,
            "strategy_id": self.strategy_config.strategy_id,
            "params": _plain(self.strategy_config.params),
            "config_hash": self.strategy_config.config_hash,
            "risk": {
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
            "symbols": list(self.symbols),
            "symbol_count": len(self.symbols),
            "universe_source": self.universe_source,
            "screen_rule_id": self.screen_rule_id,
            "interval": self.interval,
            "window": {"start_ms": self.start_ms, "end_ms": self.end_ms, "split": self.split},
            "warmup_bars": self.warmup_bars,
            "cost_multiplier": str(self.cost_multiplier),
            "forced_close": {
                "rule": "a symbol whose data ends before the set's last close is closed by the venue at the close of "
                "its last traded bar, queued orders cancelled, no new exposure afterwards",
                "slippage_multiplier": str(self.forced_close_slippage_multiplier),
            },
            "portfolio_strategy": is_portfolio_strategy(self.strategy_config.strategy),
            "min_notional_usd": {s: str(v) for s, v in sorted(self.min_notional_usd.items())},
            "quantity_step": {s: format(v, "f") for s, v in sorted(self.quantity_step.items())},
            "quantity_step_default": format(self.sim_config.quantity_step, "f"),
            "liquidation_check": "cross_margin_once_per_close",
            "purpose": self.purpose,
            "hypothesis_id": self.hypothesis_id,
            "notes": _plain(self.notes),
        }


def new_set_trial_id(spec: PortfolioRunSpec) -> str:
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    cfg = spec.strategy_config
    return f"{stamp}-{cfg.strategy}-{cfg.variant}-set{len(spec.symbols)}-{secrets.token_hex(3)}"


# --------------------------------------------------------------------------------------
# result and metrics
# --------------------------------------------------------------------------------------


def forced_close_to_dict(e: ForcedCloseEvent) -> dict[str, object]:
    return {
        "ts_ms": e.ts_ms,
        "symbol": e.symbol,
        "reason": e.reason,
        "close_price": dec_text(e.close_price),
        "slippage_multiplier": dec_text(e.slippage_multiplier),
        "position_quantity": dec_text(e.position_quantity),
        "fill": None if e.fill is None else e.fill.client_order_id,
        "fill_price": None if e.fill is None else dec_text(e.fill.price),
        "fee_usd": None if e.fill is None else dec_text(e.fill.fee_usd),
        "slippage_clamped": e.slippage_clamped,
        "cancelled_orders": list(e.cancelled_orders),
        "equity_after_usd": dec_text(e.equity_after_usd),
    }


def _symbol_totals_dict(t: SymbolTotals) -> dict[str, object]:
    return {
        "quantity": dec_text(t.quantity),
        "entry_price": dec_text(t.entry_price),
        "mark_price": dec_text(t.mark_price),
        "realized_pnl_usd": dec_text(t.realized_usd),
        "fees_usd": dec_text(t.fees_usd),
        "funding_usd": dec_text(t.funding_usd),
        "unrealized_pnl_usd": dec_text(t.unrealized_usd),
        "net_pnl_usd": dec_text(t.net_usd),
    }


@dataclass(slots=True)
class PortfolioResult:
    trial_id: str
    symbols: tuple[str, ...]
    strategy_id: str
    start_ms: int
    end_ms: int
    initial_equity_usd: Decimal
    equity: list[EquityPoint] = field(default_factory=list)
    per_bar: list[PerBarRow] = field(default_factory=list)
    fills: list[FillEvent] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    structure_events: tuple[StructureSignal, ...] = ()
    funding: list[FundingEvent] = field(default_factory=list)
    rejected_excess: list[RejectedExcess] = field(default_factory=list)
    liquidations: list[LiquidationEvent] = field(default_factory=list)
    forced_closes: list[ForcedCloseEvent] = field(default_factory=list)
    cancelled_at_end: tuple[str, ...] = ()
    status: str = "running"
    error: str | None = None
    extra: dict[str, object] = field(default_factory=dict)
    config: dict[str, object] = field(default_factory=dict)
    symbol_totals: dict[str, SymbolTotals] = field(default_factory=dict)
    data_quality: dict[str, object] = field(default_factory=dict)
    allocations: list[dict[str, object]] = field(default_factory=list)
    #: E-45: every entry into and exit from the causal delisting window (docs/HYPOTHESIS_H3.md §7.6), with its trigger
    delisting_windows: list[dict[str, object]] = field(default_factory=list)
    #: E-49: the running summary of the streamed per-bar rows; ``None`` for a result built by hand from ``per_bar``
    per_bar_summary: PerBarSummary | None = None

    def compute_metrics(self) -> dict[str, object]:
        return compute_portfolio_metrics(self)

    def write(self, out_dir: Path, *, per_bar_written: bool = False) -> dict[str, object]:
        """Write every result file; ``per_bar_written`` when the harness streamed ``per_bar.csv`` already (E-49)."""
        out_dir.mkdir(parents=True, exist_ok=True)
        write_event_files(
            out_dir,
            equity=self.equity,
            per_bar=None if per_bar_written else self.per_bar,
            fills=self.fills,
            decisions=self.decisions,
            structure_events=self.structure_events,
            funding=self.funding,
            rejected_excess=self.rejected_excess,
            liquidations=self.liquidations,
        )
        write_jsonl(out_dir / "forced_closes.jsonl", (forced_close_to_dict(e) for e in self.forced_closes))
        write_jsonl(out_dir / "allocations.jsonl", self.allocations)
        write_jsonl(out_dir / "delisting_windows.jsonl", self.delisting_windows)
        metrics = self.compute_metrics()
        (out_dir / "metrics.json").write_text(_json(metrics) + "\n", encoding="utf-8")
        (out_dir / "config.json").write_text(_json(self.config) + "\n", encoding="utf-8")
        (out_dir / "data_quality.json").write_text(_json(self.data_quality) + "\n", encoding="utf-8")
        return metrics


def _json(obj: object) -> str:
    from cts.backtest.result import _json as result_json

    return result_json(obj)


def _drawdown(equity: Sequence[EquityPoint], initial: Decimal) -> tuple[Decimal, Decimal]:
    peak = initial
    max_dd = ZERO
    max_dd_frac = ZERO
    for p in equity:
        peak = max(peak, p.equity_usd)
        dd = peak - p.equity_usd
        if dd > max_dd:
            max_dd = dd
            max_dd_frac = dd / peak if peak > ZERO else ZERO
    return max_dd, max_dd_frac


def _ended_symbols(extra: Mapping[str, object]) -> set[str]:
    raw = extra.get("symbols_ended", ())
    return {str(s) for s in raw} if isinstance(raw, list | tuple | set | frozenset) else set()


def compute_portfolio_metrics(result: PortfolioResult) -> dict[str, object]:
    """Portfolio totals (one row per close) and the same bookkeeping per symbol."""
    equity = result.equity
    initial = result.initial_equity_usd
    final = equity[-1].equity_usd if equity else initial
    max_dd, max_dd_frac = _drawdown(equity, initial)
    fees = equity[-1].fees_usd if equity else ZERO
    funding = equity[-1].funding_usd if equity else ZERO
    realized = equity[-1].realized_usd if equity else ZERO
    unrealized = equity[-1].unrealized_usd if equity else ZERO
    gross = realized + unrealized
    approved = [d for d in result.decisions if d.approved]
    rejected = [d for d in result.decisions if not d.approved]
    reasons: dict[str, int] = {}
    for d in rejected:
        key = d.reasons[0].split(":")[0] if d.reasons else "unspecified"
        reasons[key] = reasons.get(key, 0) + 1
    # E-45: approved intents the engine cut down, by limit (``reduced:<limit>``: position_limit, leverage_limit,
    # liquidity_cap, position_notional)
    reductions: dict[str, int] = {}
    for d in approved:
        for reason in d.reasons:
            if reason.startswith("reduced:"):
                limit = reason.split(":", 1)[1]
                reductions[limit] = reductions.get(limit, 0) + 1
    window_entries = [w for w in result.delisting_windows if w.get("event") == "enter"]
    window_exits = [w for w in result.delisting_windows if w.get("event") == "exit"]
    # the closes the window asked for that the venue filled (an ask at a zero-volume open is rejected and repeated)
    window_order_ids = {d.client_order_id for d in approved if d.source == "delisting_window" and d.client_order_id}
    market_fills = [f for f in result.fills if not f.fill.is_liquidation and f.strategy_id != "forced_close"]
    traded_notional = sum((f.filled_notional_usd for f in result.fills), ZERO)
    closes = len(equity)
    per_bar = per_bar_summary_of(result)  # E-49: accumulated while the rows were streamed (or from the rows)
    portfolio = _portfolio_exposure_metrics(result, per_bar)
    per_symbol: dict[str, dict[str, object]] = {}
    for symbol in result.symbols:
        rows = per_bar.per_symbol.get(symbol)
        fills = [f for f in result.fills if f.fill.symbol == symbol]
        decisions = [d for d in result.decisions if d.symbol == symbol]
        fund = [f for f in result.funding if f.symbol == symbol]
        forced = [e for e in result.forced_closes if e.symbol == symbol]
        totals = result.symbol_totals.get(symbol)
        per_symbol[symbol] = {
            "bars": rows.bars if rows is not None else 0,
            "first_close_time_ms": rows.first_close_time_ms if rows is not None else None,
            "last_close_time_ms": rows.last_close_time_ms if rows is not None else None,
            "long_bars": rows.long_bars if rows is not None else 0,
            "short_bars": rows.short_bars if rows is not None else 0,
            "exposure_fraction": dec_text(rows.exposure_fraction()) if rows is not None else None,
            "fills": len(fills),
            "market_fills": sum(1 for f in fills if not f.fill.is_liquidation and f.strategy_id != "forced_close"),
            "closing_fills": sum(1 for f in fills if f.reduce_only),
            "closed_trades": rows.closed_trades if rows is not None else 0,
            "traded_notional_usd": dec_text(sum((f.filled_notional_usd for f in fills), ZERO)),
            "decisions": len(decisions),
            "approved_decisions": sum(1 for d in decisions if d.approved),
            "rejected_decisions": sum(1 for d in decisions if not d.approved),
            "funding_events": len(fund),
            "mark_missing_funding": sum(1 for f in fund if f.quality_flag == "mark_missing"),
            "liquidations": sum(1 for e in result.liquidations for f in e.fills if f.symbol == symbol),
            "forced_close": forced_close_to_dict(forced[0]) if forced else None,
            **(_symbol_totals_dict(totals) if totals is not None else {}),
        }
    return {
        "run_kind": RUN_KIND,
        "symbols": list(result.symbols),
        "symbol_count": len(result.symbols),
        "symbols_with_bars": per_bar.symbols_with_bars,
        "closes": closes,
        "symbol_bars": per_bar.rows,
        "first_close_time_ms": equity[0].close_time_ms if equity else None,
        "last_close_time_ms": equity[-1].close_time_ms if equity else None,
        "initial_equity_usd": dec_text(initial),
        "final_equity_usd": dec_text(final),
        "net_pnl_usd": dec_text(final - initial),
        "net_return": dec_text((final - initial) / initial) if initial > ZERO else None,
        "gross_pnl_usd": dec_text(gross),
        "realized_pnl_usd": dec_text(realized),
        "unrealized_pnl_usd": dec_text(unrealized),
        "fees_usd": dec_text(fees),
        "funding_usd": dec_text(funding),
        "funding_paid_usd": dec_text(sum((f.payment_usd for f in result.funding if f.payment_usd > ZERO), ZERO)),
        "funding_received_usd": dec_text(-sum((f.payment_usd for f in result.funding if f.payment_usd < ZERO), ZERO)),
        "fees_share_of_gross": dec_text(fees / abs(gross)) if gross != ZERO else None,
        "funding_share_of_gross": dec_text(funding / abs(gross)) if gross != ZERO else None,
        "max_drawdown_usd": dec_text(max_dd),
        "max_drawdown_fraction": dec_text(max_dd_frac),
        "fills": len(result.fills),
        "market_fills": len(market_fills),
        "closing_fills": sum(1 for f in result.fills if f.reduce_only),
        "closed_trades": result.extra.get("closed_trades", 0),
        "traded_notional_usd": dec_text(traded_notional),
        "turnover": dec_text(traded_notional / initial) if initial > ZERO else None,
        **portfolio,
        "decisions": len(result.decisions),
        "approved_decisions": len(approved),
        "submitted_decisions": sum(1 for d in approved if d.submitted),
        "rejected_decisions": len(rejected),
        "rejection_reasons": dict(sorted(reasons.items())),
        "approved_reductions": dict(sorted(reductions.items())),
        "risk_flatten_decisions": sum(1 for d in result.decisions if d.source == "risk_flatten"),
        "risk_reduce_decisions": sum(1 for d in result.decisions if d.source == "risk_reduce"),
        "delisting_window_decisions": sum(1 for d in result.decisions if d.source == "delisting_window"),
        "delisting_window_closes": sum(1 for f in result.fills if f.fill.client_order_id in window_order_ids),
        "delisting_window_entries": len(window_entries),
        "delisting_window_exits": len(window_exits),
        "delisting_window_in_window_entries": sum(1 for w in window_entries if w.get("in_window")),
        "delisting_window_symbols": sorted({str(w["symbol"]) for w in window_entries}),
        "delisting_window_triggers": _trigger_counts(window_entries),
        "cancelled_at_end": len(result.cancelled_at_end),
        "structure_events": sum(1 for s in result.structure_events if s.event != "ZONE_VIOLATED"),
        "zone_violations": sum(1 for s in result.structure_events if s.event == "ZONE_VIOLATED"),
        "funding_events": len(result.funding),
        "mark_missing": sum(1 for f in result.funding if f.quality_flag == "mark_missing")
        + int(str(result.extra.get("mark_missing_checks", 0))),
        "capacity_limited": bool(result.rejected_excess),
        "rejected_excess": len(result.rejected_excess),
        "slippage_clamped_fills": sum(1 for f in result.fills if f.slippage_clamped),
        "liquidations": len(result.liquidations),
        "forced_closes": len(result.forced_closes),
        "forced_close_fills": sum(1 for e in result.forced_closes if e.fill is not None),
        "symbols_ended": sorted({e.symbol for e in result.forced_closes} | _ended_symbols(result.extra)),
        "halted": bool(result.extra.get("halted", False)),
        "stopped": bool(result.extra.get("stopped", False)),
        "halts": int(str(result.extra.get("halts", 0))),
        "resumes": int(str(result.extra.get("resumes", 0))),
        "invalid_bars_skipped": int(str(result.extra.get("invalid_bars_skipped", 0))),
        "status": result.status,
        "error": result.error,
        "allocation": _allocation_metrics(result.allocations),
        "per_symbol": per_symbol,
    }


def _sub_records(plans: Sequence[Mapping[str, object]], key: str) -> list[tuple[Decimal, Mapping[str, object]]]:
    """``(equity, plan[key])`` for every plan whose ``key`` holds a record (the E-45 limit records)."""
    out: list[tuple[Decimal, Mapping[str, object]]] = []
    for a in plans:
        sub = a.get(key)
        if isinstance(sub, Mapping):
            out.append((Decimal(str(a["equity_usd"])), sub))
    return out


def _length(value: object) -> int:
    return len(value) if isinstance(value, Sequence) else 0


def _trigger_counts(entries: Sequence[Mapping[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for w in entries:
        raw = w.get("triggers", ())
        if isinstance(raw, Sequence):
            for t in raw:
                counts[str(t)] = counts.get(str(t), 0) + 1
    return dict(sorted(counts.items()))


def _portfolio_exposure_metrics(result: PortfolioResult, per_bar: PerBarSummary) -> dict[str, object]:
    """Turnover per day and the mean gross exposure (Σ |quantity × close| / equity over the closes), E-44.

    The gross notional per close comes from the per-bar summary (E-49), accumulated row by row as the former pass
    over ``result.per_bar`` did.
    """
    initial = result.initial_equity_usd
    days = len({day_of(p.close_time_ms) for p in result.equity})
    traded = sum((f.filled_notional_usd for f in result.fills), ZERO)
    gross_by_close = per_bar.gross_by_close
    equity_by_close = {p.close_time_ms: p.equity_usd for p in result.equity}
    fractions = [g / equity_by_close[t] for t, g in gross_by_close.items() if equity_by_close.get(t, ZERO) > ZERO]
    mean_fraction = sum(fractions, ZERO) / len(fractions) if fractions else None
    return {
        "window_days": days,
        "traded_notional_per_day_usd": dec_text(traded / days) if days else None,
        "turnover_per_day": dec_text(traded / initial / days) if days and initial > ZERO else None,
        "gross_exposure_fraction_mean": dec_text(mean_fraction),
        "gross_exposure_fraction_max": dec_text(max(fractions)) if fractions else None,
    }


def _allocation_metrics(allocations: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Decision-level summary of a portfolio strategy's plans inside the window (``allocations.jsonl``)."""
    plans = [a for a in allocations if a.get("in_window")]
    if not plans:
        return {"decision_days": 0}

    def mean_of(key: str) -> str | None:
        values = [Decimal(str(a[key])) for a in plans if a.get(key) is not None]
        return dec_text(sum(values, ZERO) / len(values)) if values else None

    skipped: list[Mapping[str, object]] = []
    for a in plans:
        raw = a.get("skipped", ())
        if isinstance(raw, Sequence):
            skipped.extend(s for s in raw if isinstance(s, Mapping))
    # E-45: the allocator-side limits' actions (docs/HYPOTHESIS_H3.md §7.3–§7.4) and the series E-46 reads
    drifts = _sub_records(plans, "net_drift")
    betas = _sub_records(plans, "beta_exposure")
    drift_fractions = [abs(Decimal(str(d["drift_before_usd"]))) / equity for equity, d in drifts if equity > ZERO]
    btc_fractions = [Decimal(str(b["btc_equivalent_usd"])) / equity for equity, b in betas if equity > ZERO]
    return {
        "decision_days": len(plans),
        "hedged_book": all(bool(a.get("hedged_book", True)) for a in plans),
        "net_drift_breaches": sum(1 for _, d in drifts if bool(d.get("breached"))),
        "net_drift_trims": sum(_length(d.get("trims")) for _, d in drifts),
        "net_drift_fraction_max": dec_text(max(drift_fractions)) if drift_fractions else None,
        "beta_breaches": sum(1 for _, b in betas if bool(b.get("breached"))),
        "beta_scale_downs": sum(1 for _, b in betas if bool(b.get("scaled"))),
        "beta_fail_closed_names": sum(_length(b.get("fail_closed")) for _, b in betas),
        "sum_w_beta_abs_max": dec_text(max(abs(Decimal(str(b["sum_w_beta"]))) for _, b in betas)) if betas else None,
        "btc_equivalent_fraction_max": dec_text(max(btc_fractions)) if btc_fractions else None,
        "skipped_delisting_window": sum(1 for s in skipped if s.get("reason") == "delisting_window"),
        "names_long_mean": mean_of("names_long"),
        "names_short_mean": mean_of("names_short"),
        "scale_mean": mean_of("scale"),
        "gross_target_fraction_mean": dec_text(
            sum(
                (
                    Decimal(str(a["gross_target_usd"])) / Decimal(str(a["equity_usd"]))
                    for a in plans
                    if Decimal(str(a["equity_usd"])) > ZERO
                ),
                ZERO,
            )
            / len(plans)
        ),
        "sigma_hat_annual_mean": mean_of("sigma_hat_annual"),
        "vol_warm_decisions": sum(1 for a in plans if a.get("vol_warm")),
        "reduce_intents": sum(int(str(a.get("reduce_intents", 0))) for a in plans),
        "open_intents": sum(int(str(a.get("open_intents", 0))) for a in plans),
        "skipped_orders": len(skipped),
        "skipped_below_min_notional": sum(1 for s in skipped if s.get("reason") == "below_min_notional"),
    }


# --------------------------------------------------------------------------------------
# the harness
# --------------------------------------------------------------------------------------


class PortfolioBacktest:
    def __init__(
        self,
        spec: PortfolioRunSpec,
        data: MarketDataSet,
        *,
        artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
        decision_source: DecisionSource | None = None,
        strategies: Mapping[str, BaseStrategy] | None = None,
        hypothesis_path: Path | None = None,
        preregistration_path: Path | None = None,
        splits: Splits | None = None,
        registry: TrialRegistry | None = None,
        registry_path: Path = DEFAULT_REGISTRY_PATH,
        keep_per_bar: bool = False,
    ) -> None:
        if data.symbols != spec.symbols:
            raise HarnessError(f"market data symbols {data.symbols} do not match the run's {spec.symbols}")
        if data.interval != spec.interval or data.start_ms != spec.start_ms or data.end_ms != spec.end_ms:
            raise HarnessError("market data window or interval does not match the run")
        if not data.data:
            raise HarnessError("no symbol of the set has bars inside the run window")
        self.spec = spec
        self.data = data
        #: E-49: the per-bar rows are streamed to ``per_bar.csv``; keep them in ``result.per_bar`` only when asked
        self.keep_per_bar = keep_per_bar
        self.trial_id = spec.trial_id or new_set_trial_id(spec)
        self.out_dir = artifacts_dir / "runs" / self.trial_id
        # the governing document and record of the run's family (E-47): H1 → docs/HYPOTHESIS.md, H3 and H3-dev →
        # docs/HYPOTHESIS_H3.md; an explicit path (tests, a frozen copy) wins
        governing = governing_paths(spec.hypothesis_id)
        self.hypothesis_path = hypothesis_path if hypothesis_path is not None else governing.document
        self.preregistration_path = preregistration_path if preregistration_path is not None else governing.record
        self.splits = splits
        self.registry = registry
        self.registry_path = registry_path
        self.git_sha = git_sha()
        self._given_source = decision_source
        self._given_strategies = strategies
        if decision_source is not None and strategies is not None:
            raise HarnessError("give either a decision source or per-symbol strategies, not both")
        self.strategy_id = (
            decision_source.strategy_id if decision_source is not None else spec.strategy_config.strategy_id
        )
        if strategies is not None:
            ids = {s.strategy_id for s in strategies.values()}
            if len(ids) == 1:
                self.strategy_id = ids.pop()
        self.result = PortfolioResult(
            trial_id=self.trial_id,
            symbols=spec.symbols,
            strategy_id=self.strategy_id,
            start_ms=spec.start_ms,
            end_ms=spec.end_ms,
            initial_equity_usd=spec.sim_config.initial_equity_usd,
            config=spec.config_record(),
        )

    # ---- trial registration ------------------------------------------------------------

    def _splits(self) -> Splits:
        return self.splits if self.splits is not None else Splits.load()

    def _guard_test_split(self) -> None:
        """As in the single-symbol harness (E-38): every check runs before registration, and
        :meth:`_open_test_split` writes the marker once the trial is registered."""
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
        """As in the single-symbol harness (:meth:`cts.backtest.harness.Backtest._open_test_split`): the opening is
        written for a registered trial only; a refusal now completes the registered row as failed."""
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
        """As in the single-symbol harness (E-72): neither the run's window nor its data's last close reaches past
        the test split's end, checked after every earlier refusal and before the trial is registered. Since E-75 the
        one admission is the single-symbol harness's (:meth:`cts.backtest.harness.Backtest._guard_forward`): the
        window inside its document's forward window, and all its data, warm-up included, after the test split's end
        and not after its window."""
        trial = self.forward_trial()
        require_before_forward(self.spec.start_ms, self.spec.end_ms, trial_id=self.trial_id, trial=trial)
        if not self.data.closes:
            return  # a set without bars is the run's own error to raise, as before
        last_close = self.data.last_close_ms
        require_before_forward(
            last_close - self.data.interval_ms + 1,
            last_close,
            what="last bar of the run's data",
            trial_id=self.trial_id,
            trial=trial,
        )
        # E-75: an admitted forward run's whole data, its warm-up included (no earlier call can reach past the boundary)
        require_before_forward(
            self.data.closes[0] - self.data.interval_ms + 1,
            last_close,
            what="run's data",
            trial_id=self.trial_id,
            trial=trial,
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
        return "validation" in self._splits().overlapping(self.spec.start_ms, self.spec.end_ms)

    def reads_forward(self) -> bool:
        """A forward trial: admitted by :meth:`_guard_forward` alone, counted under rule R1 as a validation read is
        (E-75; :meth:`cts.backtest.harness.Backtest.reads_forward`)."""
        return reaches_forward(self.spec.end_ms)

    def trial_record(self) -> TrialRecord:
        spec = self.spec
        data = self.data
        notes: dict[str, object] = {
            "run_kind": RUN_KIND,
            "data_source": data.source,
            "window_utc": {"start": format_utc(spec.start_ms), "end": format_utc(spec.end_ms)},
            "strategy_id": self.strategy_id,
            "symbols": list(spec.symbols),
            "symbol_count": len(spec.symbols),
            "symbols_with_bars": list(data.symbols_with_bars),
            "universe_source": spec.universe_source or data.universe_source,
            "screen_rule_id": spec.screen_rule_id,
            "data_set_manifest_hash": data.data_set_manifest_hash,
            "per_symbol_data_manifest_hash": dict(data.per_symbol_manifest_hash),
            "forced_close_slippage_multiplier": str(spec.forced_close_slippage_multiplier),
            **{str(k): v for k, v in _plain_mapping(spec.notes).items()},
        }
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
            data_manifest_hash=data.data_set_manifest_hash,
            git_sha=self.git_sha,
            symbol=spec.symbol_label,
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
            notes_json=json.dumps(notes, sort_keys=True, default=str),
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

    def run(self) -> PortfolioResult:
        self._guard_family()
        self._guard_test_split()
        self._guard_forward()
        owns_registry = self.registry is None
        trials = self.registry if self.registry is not None else TrialRegistry(self.registry_path)
        try:
            self._register(trials)
            self._open_test_split(trials)  # the single opening is recorded for a registered trial only (E-38)
            try:
                return self._run(trials)
            except BaseException as exc:
                fail_row_left_running(trials, self.trial_id, exc)  # E-71 (S12): a failure while setting up
                raise
        finally:
            if owns_registry:
                trials.close()

    def _build_source(self, allocator: Allocator) -> DecisionSource:
        if self._given_source is not None:
            return self._given_source
        cfg = self.spec.strategy_config
        if self._given_strategies is None and is_portfolio_strategy(cfg.strategy):
            strategy = build_portfolio_strategy(cfg)
            weights_allocator = WeightsAllocator(
                SizingConfig.from_params(cfg.params, cfg.source),
                min_notional_usd=self.spec.min_notional_usd,
                limits=AllocatorLimits.from_risk_limits(self.spec.risk_limits),
                hedged_book=is_hedged_book(strategy),
            )
            return PortfolioStrategySource(strategy, weights_allocator)
        strategies = self._given_strategies
        if strategies is None:
            strategies = {s: build_strategy(self.spec.strategy_config, s) for s in self.data.symbols_with_bars}
        missing = sorted(set(self.data.symbols_with_bars) - set(strategies))
        if missing:
            raise HarnessError(f"no strategy for {missing}")
        return PerSymbolStrategies(strategies, allocator)

    def _run(self, trials: TrialRegistry) -> PortfolioResult:
        spec = self.spec
        data = self.data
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
        # E-45: the causal delisting window (§7.6) and the liquidity measure (§7.5) exist only when the risk YAML sets
        # their keys; phase1.yaml sets neither, so an H1 run's market states and audit lines are unchanged
        monitor: DelistingWindowMonitor | None = None
        if policy.delisting_window_enabled:
            assert policy.delisting_missing_settlement_intervals is not None
            assert policy.delisting_zero_volume_bars is not None
            monitor = DelistingWindowMonitor(
                missing_settlement_intervals=policy.delisting_missing_settlement_intervals,
                zero_volume_bars=policy.delisting_zero_volume_bars,
                stale_bar_intervals=policy.stale_bar_intervals,
                interval_ms=policy.interval_ms,
            )
        liquidity_rule: DailyUniverse | None = None
        if policy.liquidity_cap_fraction is not None:
            liquidity_rule = DailyUniverse(
                UniverseParams.from_params(spec.strategy_config.params, spec.strategy_config.source)
            )
        book = PortfolioState(spec.sim_config.initial_equity_usd)
        store = OmsStore(state_dir / "oms.db")
        oms = OrderManagementSystem(ledger, store)
        sim = SimulatedExchange(spec.sim_config, book, oms, quantity_steps=spec.quantity_step)
        oms.attach_adapter(sim)
        # the Phase-1 allocator sizes PerSymbolStrategies and builds the risk engine's flatten / reduce intents
        # (reduce-only, size-independent); a portfolio strategy has no unit notional, its sizing is the weights
        # allocator's, so the unit here is a placeholder that no opening intent ever uses
        portfolio_run = (
            self._given_source is None
            and self._given_strategies is None
            and is_portfolio_strategy(spec.strategy_config.strategy)
        )
        allocator = Allocator(
            Decimal(1) if portfolio_run else unit_notional_from_config(spec.strategy_config),
            compounding=spec.sim_config.compounding,
            initial_equity_usd=spec.sim_config.initial_equity_usd,
        )
        source = self._build_source(allocator)
        engine_config = engine_config_from_params(spec.strategy_config.params)
        symbols = data.symbols_with_bars
        # the structure series, (E-44) the causal daily-volume series and (E-51) the causal daily-close series of every
        # symbol, from one transient pass over its bars (E-49: the bars are columns; the Bar objects of this pass are
        # dropped before the next symbol; the two daily series keep one value per symbol-day)
        series: dict[str, StructureSeries] = {}
        daily_volume_histories: dict[str, DailyVolumeHistory] = {}
        daily_close_histories: dict[str, DailyCloseHistory] = {}
        for s in symbols:
            symbol_bars = list(data.data[s].bars)
            series[s] = compute_structure(symbol_bars, engine_config)
            daily_volume_histories[s] = DailyVolumeHistory.from_bars(s, symbol_bars)
            daily_close_histories[s] = DailyCloseHistory.from_bars(s, symbol_bars)
            del symbol_bars
        regimes: dict[str, RegimeDetector] = {s: RegimeDetector() for s in symbols}
        # E-44: the funding series of the view, built once per symbol and bound to each close below
        funding_histories = {
            s: FundingHistory(s, data.data[s].funding, data.data[s].funding_interval_hours) for s in symbols
        }
        result = self.result
        result.structure_events = tuple(
            sorted(
                (sig for s in symbols for sig in series[s].signals if sig.close_time_ms >= spec.start_ms),
                key=lambda sig: (sig.close_time_ms, sig.symbol),
            )
        )
        result.config["structure_engine"] = _plain(vars(engine_config))
        result.data_quality = data.quality_report()
        strategy_id = source.strategy_id
        last_close = data.last_close_ms
        last_close_of = {s: data.data[s].columns.last_close_time_ms for s in symbols}
        prev: dict[str, Bar] = {}
        latest: dict[str, Bar] = {}
        ended: set[str] = set()
        zero_runs: dict[str, int] = {}  # consecutive zero-quote-volume bars at the end of each symbol's stream
        mark_missing_checks = 0
        status, error = "completed", None
        loop_error: BaseException | None = None  # propagating from the loop: nothing in the finish replaces it

        def market_for(symbol: str, now_ms: int) -> MarketState:
            bar = latest[symbol]
            md = data.data[symbol]
            mark_bar = md.mark_for(bar)
            known = md.last_funding_at(now_ms)
            measure: Decimal | None = None
            if liquidity_rule is not None:
                measure, _why = liquidity_rule.measure(
                    daily_volume_histories[symbol].known_at(now_ms), day_start_ms(now_ms)
                )
            return MarketState(
                bar=bar,
                now_ms=now_ms,
                mark_price=None if mark_bar is None else mark_bar.close,
                last_funding_rate=None if known is None else known[0],
                last_funding_time_ms=None if known is None else known[1],
                median_daily_quote_volume_usd=measure,
                delisting_window=None if monitor is None else monitor.trigger(symbol),
            )

        def observe(symbol: str, close_ms: int) -> SymbolObservation:
            md = data.data[symbol]
            known = funding_histories[symbol].known_at(close_ms)
            last = known.last()
            declared: int | None = None
            if last is not None:
                hours = md.funding_interval_hours[known.count - 1] if md.funding_interval_hours else None
                declared = hours * MS_PER_HOUR if hours is not None and hours > 0 else last.interval_ms
            return SymbolObservation(
                symbol=symbol,
                close_ms=close_ms,
                last_bar_close_ms=latest[symbol].close_time_ms,
                zero_volume_run=zero_runs.get(symbol, 0),
                last_settlement_ms=None if last is None else last.time_ms,
                declared_interval_ms=declared,
            )

        per_bar_log = PerBarLog(self.out_dir / "per_bar.csv", keep_rows=self.keep_per_bar)
        try:
            for close, bars_at in data.iter_closes():
                first_bar = next(iter(bars_at.values()))
                in_window = first_bar.open_time_ms >= spec.start_ms
                marks_at_close: dict[str, tuple[Decimal, str]] = {}
                # 1. per symbol: settlements due, fills at this bar's open, later settlements, mark; then the
                #    cross-margin liquidation check once over the whole account (E-45)
                for symbol, bar in bars_at.items():
                    md = data.data[symbol]
                    mark_bar = md.mark_for(bar)
                    p = prev.get(symbol)
                    if in_window:
                        since = p.close_time_ms + 1 if p is not None else bar.open_time_ms
                        due = md.settlements_in(since, bar.close_time_ms)
                        before = tuple(
                            s for s in due if s[0] < bar.open_time_ms or nominal_settlement_ms(s[0]) == bar.open_time_ms
                        )
                        later = tuple(s for s in due if s not in before)
                        if before:
                            sim.on_settlements(
                                bar, before, mark_known_at=md.mark_known_at, prev_bar=p, allow_before_open=True
                            )
                        sim.on_bar_open(bar)
                        if later:
                            sim.on_settlements(bar, later, mark_known_at=md.mark_known_at, prev_bar=p)
                        sim.on_bar_close(bar, mark_bar, check_liquidation=False)
                        if not book.position(symbol).is_flat:
                            marks_at_close[symbol] = sim.mark_close_for(bar, mark_bar)
                            if mark_bar is None:
                                mark_missing_checks += 1
                    else:
                        sim.on_bar_close(bar, mark_bar, check_liquidation=False)
                    prev[symbol] = bar
                    latest[symbol] = bar
                    zero_runs[symbol] = zero_runs.get(symbol, 0) + 1 if bar.quote_volume <= ZERO else 0
                if in_window:
                    sim.check_liquidation(close, marks_at_close, bar_open_time_ms=first_bar.open_time_ms)
                # 2. the identities, once per close
                if in_window:
                    book.assert_identity()
                    recon = oms.reconcile(sim.snapshot(), book)
                    if not recon.consistent:
                        self._dump_state(book, engine, source, monitor)
                        raise StateCorruptionError("; ".join(recon.differences))
                # 3. forced closes: a symbol's last loaded bar while the set goes on
                for symbol, bar in bars_at.items():
                    if close < last_close and bar.close_time_ms == last_close_of[symbol]:
                        reason = "delisted" if data.quality[symbol].delisted_after_ms is not None else "data_ends"
                        event = sim.force_close(
                            bar, slippage_multiplier=spec.forced_close_slippage_multiplier, reason=reason
                        )
                        ended.add(symbol)
                        if event is not None:
                            result.forced_closes.append(event)
                            audit.append(
                                {
                                    "kind": "forced_close",
                                    "ts_ms": close,
                                    "session_id": self.trial_id,
                                    "git_sha": self.git_sha,
                                    "symbol": symbol,
                                    "reason": reason,
                                    "rule": "data of the symbol ends before the set's last close: position closed "
                                    "at the close of its last traded bar, queued orders cancelled, no new exposure",
                                    **forced_close_to_dict(event),
                                }
                            )
                            book.assert_identity()
                # 4. the risk engine once per close on the portfolio equity, then its flatten / reduce intents
                flattened = False
                if in_window:
                    actions = engine.on_close(book, close, tuple(bars_at.values()))
                    if actions.flatten_all:
                        flattened = True
                        for symbol, pos in sorted(book.positions.items()):
                            price = book.mark_price(symbol) or latest[symbol].close
                            for it in allocator.flatten(close, strategy_id, pos, price):
                                self._decide(engine, oms, book, market_for(symbol, close), it, "risk_flatten")
                    elif actions.flatten_outstanding:
                        # only with flatten_until_flat (docs/RISK_POLICY.md §2): an earlier flatten did not fill.
                        # An exit still queued behind a gap in the symbol's bars is left to fill: nothing is doubled,
                        # and a close at which nothing is asked again goes on as it would have
                        for symbol, pos in sorted(book.positions.items()):
                            if pos.is_flat or symbol in ended or sim.has_queued(symbol):
                                continue
                            price = book.mark_price(symbol) or latest[symbol].close
                            for it in allocator.flatten(close, strategy_id, pos, price):
                                flattened = True
                                self._decide(engine, oms, book, market_for(symbol, close), it, "risk_flatten")
                    elif actions.position_cap_usd:
                        for symbol, cap in sorted(actions.position_cap_usd.items()):
                            exposure = book.exposure_usd(symbol)
                            if exposure > cap:
                                price = book.mark_price(symbol) or latest[symbol].close
                                for it in allocator.reduce(
                                    close, strategy_id, book.position(symbol), price, exposure - cap
                                ):
                                    self._decide(engine, oms, book, market_for(symbol, close), it, "risk_reduce")
                elif engine.policy.warms_volatility:
                    # only with volatility_state_from_warmup (docs/RISK_POLICY.md §2): the limit is warm at the
                    # first in-window close; nothing else of the engine sees a warm-up close
                    engine.observe_warmup(tuple(bars_at.values()))
                # 4b. the causal delisting window (E-45, §7.6): entries and exits from what is known at this close,
                #     the queued orders of an entering symbol cancelled, a position held inside the window closed
                #     reduce-only at the next available open (re-asked while it stays open with nothing queued, e.g.
                #     after a zero-volume fill bar rejected the close)
                if monitor is not None:
                    for symbol in sorted(latest):
                        if symbol in ended:
                            continue
                        transition = monitor.observe(observe(symbol, close))
                        if transition is None:
                            continue
                        cancelled: tuple[str, ...] = ()
                        if transition.event == "enter":
                            cancelled = sim.cancel_symbol_orders(
                                symbol, close, f"delisting_window:{transition.triggers[0]}"
                            )
                        record = {
                            **transition.to_dict(),
                            "in_window": in_window,
                            "position_quantity": dec_text(book.position(symbol).quantity),
                            "cancelled_orders": list(cancelled),
                        }
                        result.delisting_windows.append(record)
                        audit.append(
                            {
                                "kind": "delisting_window",
                                "ts_ms": close,
                                "session_id": self.trial_id,
                                "git_sha": self.git_sha,
                                "rule": "docs/HYPOTHESIS_H3.md §7.6: no new exposure inside the window, the position "
                                "closed reduce-only at the next available open; the window ends when a settlement "
                                "and a traded bar reappear",
                                **record,
                            }
                        )
                    if in_window and not flattened:
                        for symbol in sorted(monitor.active()):
                            pos = book.position(symbol)
                            if pos.is_flat or sim.has_queued(symbol):
                                continue
                            price = book.mark_price(symbol) or latest[symbol].close
                            for it in allocator.flatten(close, strategy_id, pos, price):
                                self._decide(engine, oms, book, market_for(symbol, close), it, "delisting_window")
                # 5. the decision source, then one risk decision per intent in symbol order
                regime_at: dict[str, Regime] = {s: regimes[s].update(b) for s, b in bars_at.items()}
                view = CloseView(
                    close_time_ms=close,
                    in_window=in_window,
                    bars=bars_at,
                    structure={s: series[s].last_at(close) for s in bars_at},
                    regime=regime_at,
                    positions={s: book.position(s) for s in symbols},
                    equity_usd=book.equity_usd,
                    latest_bars=dict(latest),
                    ended=frozenset(ended),
                    funding=FundingAtClose(funding_histories, close),
                    daily_quote_volume=DailyVolumeAtClose(daily_volume_histories, close),
                    delisting_window=frozenset() if monitor is None else monitor.active(),
                    daily_close=DailyCloseAtClose(daily_close_histories, close),
                )
                decisions = source.on_close(view)
                if in_window:
                    intent_order = getattr(decisions, "intent_order", None)
                    if intent_order is not None:
                        # a portfolio source fixes the order itself (every reduce-only intent before every open)
                        for it in intent_order:
                            if it.symbol in latest and it.symbol not in ended and not flattened:
                                self._decide(engine, oms, book, market_for(it.symbol, close), it, "strategy")
                    else:
                        for symbol in bars_at:
                            decision = decisions.get(symbol)
                            if decision is not None and not flattened and symbol not in ended:
                                for it in decision.intents:
                                    self._decide(engine, oms, book, market_for(symbol, close), it, "strategy")
                        # a per-symbol source may want out of a symbol that has no bar at this close (a gap):
                        # its intents are decided against the symbol's latest bar, where the stale-bar rule
                        # lets only reduce-only exits pass; there is no per-bar row because there is no bar
                        for symbol in sorted(set(decisions) - set(bars_at)):
                            if symbol in latest and symbol not in ended and not flattened:
                                for it in decisions[symbol].intents:
                                    self._decide(engine, oms, book, market_for(symbol, close), it, "strategy")
                    for symbol, bar in bars_at.items():
                        decision = decisions.get(symbol)
                        # 6. the per-bar row of the symbol (streamed to per_bar.csv, summarised on the way)
                        per_bar_log.append(
                            PerBarRow(
                                close_time_ms=close,
                                symbol=symbol,
                                strategy_id=strategy_id,
                                regime=regime_at[symbol].value,
                                target_direction="none" if decision is None else decision.target_direction,
                                position_quantity=book.position(symbol).quantity,
                                equity_usd=book.equity_usd,
                                close_usd=bar.close,
                            )
                        )
                    result.equity.append(
                        EquityPoint(
                            close_time_ms=close,
                            equity_usd=book.equity_usd,
                            cash_usd=book.cash_usd,
                            unrealized_usd=book.unrealized_pnl_usd,
                            realized_usd=book.realized_pnl_usd,
                            fees_usd=book.fees_usd,
                            funding_usd=book.funding_usd,
                        )
                    )
            result.cancelled_at_end = sim.end_of_data(last_close)
        except BaseException as exc:
            # BaseException: a KeyboardInterrupt or SystemExit truncates the run like any error, and a truncated run
            # is never completed (the campaign runner reuses a completed trial as a finished one)
            status, error = "failed", f"{type(exc).__name__}: {exc}"
            loop_error = exc
            self._dump_state(book, engine, source, monitor)
            raise
        finally:
            # as in the single-symbol harness: a failing write fails the trial, the stores are closed and the row is
            # completed whatever happened, and the loop's own exception is never replaced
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
            result.forced_closes = list(sim.stats.forced_close_log)
            if isinstance(source, PortfolioStrategySource):
                result.allocations = [p.record() for p in source.plans]
            result.symbol_totals = {s: book.symbol_totals(s) for s in spec.symbols}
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
                "warmup_bars_loaded": sum(data.data[s].columns.count_open_before(spec.start_ms) for s in symbols),
                "invalid_bars_skipped": sum(
                    1 for s in symbols for t in series[s].skipped_close_times if t >= spec.start_ms
                ),
                "symbols_ended": sorted(ended),
                "symbols_without_bars": [s for s in spec.symbols if s not in data.data],
                "delisting_window_entries": 0 if monitor is None else monitor.entries,
                "delisting_window_exits": 0 if monitor is None else monitor.exits,
                "delisting_window_open_at_end": [] if monitor is None else sorted(monitor.active()),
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

    def _dump_state(
        self,
        book: PortfolioState,
        engine: RiskEngine,
        source: DecisionSource,
        monitor: DelistingWindowMonitor | None = None,
    ) -> None:
        """Best effort, as in the single-symbol harness: a failing dump never replaces the exception it accompanies."""
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            dump = {
                "book": book.state_dict(),
                "risk": engine.state_dict(),
                "strategy": source.state_dict(),
                "delisting_window": None if monitor is None else monitor.state_dict(),
            }
            (self.out_dir / "state_dump.json").write_text(json.dumps(dump, sort_keys=True, indent=2, default=str))
        except Exception:  # diagnostics only: the run fails with its own exception
            pass


# --------------------------------------------------------------------------------------
# convenience: a complete set run from a silver store
# --------------------------------------------------------------------------------------


def run_set_from_store(
    store: SilverStore,
    spec: PortfolioRunSpec,
    *,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    hypothesis_path: Path | None = None,
    preregistration_path: Path | None = None,
    registry: TrialRegistry | None = None,
    registry_path: Path = DEFAULT_REGISTRY_PATH,
    data: MarketDataSet | None = None,
    decision_source: DecisionSource | None = None,
    keep_per_bar: bool = False,
) -> tuple[PortfolioBacktest, PortfolioResult]:
    """Load the set through ``store`` (its registry must know every symbol) and run it; the store's registry is the
    run's symbol registry unless the spec names one. ``keep_per_bar`` retains the per-bar rows in memory (E-49)."""
    if spec.registry is None:
        spec = replace(spec, registry=store.registry)
    if spec.unlock_test:
        if spec.trial_id is None:
            spec = replace(spec, trial_id=new_set_trial_id(spec))
        assert spec.trial_id is not None
        # the store's reads leave the single-opening marker to the harness, written once the trial is registered (E-38)
        with declare_test_split_opening(spec.trial_id, defer_marker=True):
            return _run_set_from_store(
                store,
                spec,
                artifacts_dir,
                hypothesis_path,
                preregistration_path,
                registry,
                registry_path,
                data,
                decision_source,
                keep_per_bar,
            )
    return _run_set_from_store(
        store,
        spec,
        artifacts_dir,
        hypothesis_path,
        preregistration_path,
        registry,
        registry_path,
        data,
        decision_source,
        keep_per_bar,
    )


def _run_set_from_store(
    store: SilverStore,
    spec: PortfolioRunSpec,
    artifacts_dir: Path,
    hypothesis_path: Path | None,
    preregistration_path: Path | None,
    registry: TrialRegistry | None,
    registry_path: Path,
    data: MarketDataSet | None,
    decision_source: DecisionSource | None,
    keep_per_bar: bool = False,
) -> tuple[PortfolioBacktest, PortfolioResult]:
    if data is None:
        # E-75: the store's reads are made for this trial (cts.backtest.harness._run_from_store)
        document = hypothesis_path if hypothesis_path is not None else governing_paths(spec.hypothesis_id).document
        with declare_forward_trial(ForwardTrial(spec.hypothesis_id, document, spec.start_ms, spec.end_ms)):
            data = load_market_data_set(
                store,
                spec.symbols,
                spec.interval,
                spec.start_ms,
                spec.end_ms,
                spec.warmup_bars,
                universe_source=spec.universe_source or None,
            )
    bt = PortfolioBacktest(
        spec,
        data,
        artifacts_dir=artifacts_dir,
        decision_source=decision_source,
        hypothesis_path=hypothesis_path,
        preregistration_path=preregistration_path,
        splits=store.splits,
        registry=registry,
        registry_path=registry_path,
        keep_per_bar=keep_per_bar,
    )
    return bt, bt.run()


__all__ = [
    "FORCED_CLOSE_SLIPPAGE_MULTIPLIER",
    "RUN_KIND",
    "SET_RESULT_FILES",
    "DecisionSource",
    "OrderedDecisions",
    "PerSymbolStrategies",
    "PortfolioBacktest",
    "PortfolioStrategySource",
    "PortfolioResult",
    "PortfolioRunSpec",
    "SymbolDecision",
    "compute_portfolio_metrics",
    "forced_close_to_dict",
    "new_set_trial_id",
    "run_set_from_store",
]
