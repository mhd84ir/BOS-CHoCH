"""Typed readers for one run's artifact directory (``artifacts/runs/<trial_id>/``, plan G.7).

Every statistic of E-19 to E-21 is computed from these files, never from the live objects of a
run, so that a tear sheet, the gate and the experiments can be re-derived from the artifacts
alone (reproducibility, plan G.7). Prices and money are read as ``float`` here: the accounting
itself is done in ``Decimal`` by the simulator; the statistics are floating-point by nature.

Symbol sets (E-43, E-46): a set run (``metrics.json`` ``run_kind = symbol_set``) writes one ``equity.csv`` row per
close of the set and one ``per_bar.csv`` row per symbol **and** close, so ``per_bar`` is longer than ``equity`` and
is grouped by symbol by the analytics (:mod:`cts.analytics.decomposition`); the set's own files
(``allocations.jsonl`` with the warm-up decisions, ``forced_closes.jsonl``, ``delisting_windows.jsonl``) are read
here too, and ``decisions.jsonl`` on demand (:meth:`RunArtifacts.load_decisions`). For a single-symbol run every
set-only list is empty and nothing else changes.

**Memory (task E-50).** A run's ``per_bar.csv`` is the one large table of its artifacts (one row per symbol and
close: 393,014 rows for a burn-in trial, about 4.7 million for a trial of the H3 decision window). Read as a list
of :class:`PerBarRecord` objects it cost about 1 KB per row while parsing and 400 B per row kept, and the campaign
runner kept every finished trial's artifacts for the whole campaign (docs/BACKTEST_PROTOCOL.md §11.6). Two things
changed, neither of which alters a value:

* :class:`PerBarTable` holds the table as columns — ``int64`` close times, ``float64`` quantities, equities and
  closes, and one ``int32`` code per row for each of the four text columns with the distinct strings kept once —
  about 48 bytes per row — and builds a :class:`PerBarRecord` **on access**, never retaining it. Every cell is
  parsed exactly as before (``int(text)``, ``float(text)``, the ``close_usd`` fallback to ``nan``) and the record a
  consumer sees is field for field the one the list held; the table is a :class:`collections.abc.Sequence` of
  records (``len``, indexing, slicing, iteration, equality with any sequence of records) and
  :meth:`PerBarTable.by_symbol` yields one view per symbol in the order the symbols first appear, each in file
  order — what :meth:`RunArtifacts.per_bar_by_symbol` returned as lists.
* :meth:`RunArtifacts.load` reads the whole directory by default, as it always did; ``lazy=True`` reads only
  ``metrics.json``, ``config.json``, ``trial.json`` and ``equity.csv`` and parses the per-bar table, the fills, the
  funding events, the decision records, the forced closes and the delisting windows on first access.
  :meth:`RunArtifacts.release` drops those parsed collections from a run read from a directory (a later access
  re-reads the files); the campaign runner releases a trial's artifacts as soon as its analysis is made, so its
  footprint no longer grows with the number of finished trials. A run built from records in memory (the tests'
  hand-built runs) keeps them: ``release`` leaves it alone.

**Compressed files (sheet D5 of the H4 freeze).** ``per_bar.csv``, ``equity.csv`` and every ``*.jsonl`` are read from
``<name>.gz`` when the plain file is absent (:func:`cts.backtest.result.open_artifact_text`), with the same content, so
a finished run's large files can be gzipped; nothing changes for a plain file, which wins when both exist.
"""

from __future__ import annotations

import csv
import json
import math
from array import array
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, overload

import numpy as np
from numpy.typing import NDArray

from cts.backtest.result import artifact_file_exists, open_artifact_text, read_jsonl

FloatArray = NDArray[np.float64]

#: rows materialised per step when a :class:`PerBarTable` is iterated (``tolist`` of each column's slice)
_CHUNK: Final[int] = 65_536
_NAN: Final[float] = math.nan


class ArtifactsError(RuntimeError):
    """A run directory is missing a required file or holds inconsistent data."""


@dataclass(frozen=True, slots=True)
class FillRecord:
    client_order_id: str
    fill_time_ms: int
    decision_time_ms: int
    side: str
    price: float
    quantity: float
    notional_usd: float
    fee_usd: float
    slippage_usd: float
    reduce_only: bool
    is_liquidation: bool
    strategy_id: str
    symbol: str
    #: the open of the bar the fill belongs to (``fills.jsonl`` ``bar_open_time_ms``); a forced close fills at the
    #: close of its bar, every other fill at the open. ``None`` (hand-built records) means the fill time itself.
    bar_open_time_ms: int | None = None

    @property
    def signed_quantity(self) -> float:
        return self.quantity if self.side == "buy" else -self.quantity

    @property
    def bar_open_ms(self) -> int:
        return self.fill_time_ms if self.bar_open_time_ms is None else self.bar_open_time_ms


@dataclass(frozen=True, slots=True)
class FundingRecord:
    settlement_ms: int
    symbol: str
    rate: float
    price: float
    position_quantity: float
    notional_usd: float
    payment_usd: float
    quality_flag: str


@dataclass(frozen=True, slots=True)
class ForcedCloseRecord:
    """One row of ``forced_closes.jsonl`` (docs/BACKTEST_PROTOCOL.md §9.3): a symbol's data ended inside the run."""

    ts_ms: int
    symbol: str
    reason: str  # delisted | data_ends
    close_price: float
    position_quantity: float
    fill_order_id: str | None  # None when the symbol was flat and only its queued orders were cancelled
    fill_price: float | None
    fee_usd: float | None
    cancelled_orders: int


@dataclass(frozen=True, slots=True)
class PerBarRecord:
    close_time_ms: int
    symbol: str
    strategy_id: str
    regime: str
    target_direction: str
    position_quantity: float
    equity_usd: float
    close_usd: float

    @property
    def direction(self) -> str:
        if self.position_quantity > 0:
            return "long"
        if self.position_quantity < 0:
            return "short"
        return "flat"


# --------------------------------------------------------------------------------------
# the per-bar table as columns (E-50)
# --------------------------------------------------------------------------------------


class _Codes:
    """The distinct strings of one text column in order of first appearance, and the code of each."""

    __slots__ = ("codes", "names", "values")

    def __init__(self) -> None:
        self.values = array("i")
        self.codes: dict[str, int] = {}
        self.names: list[str] = []

    def append(self, text: str) -> None:
        code = self.codes.get(text)
        if code is None:
            code = len(self.names)
            self.codes[text] = code
            self.names.append(text)
        self.values.append(code)


class PerBarTable(Sequence[PerBarRecord]):
    """``per_bar.csv`` as columns; a :class:`collections.abc.Sequence` of :class:`PerBarRecord` built on access.

    A table read from a file (:meth:`from_csv`) or built from records (:meth:`from_records`) owns its columns; a
    slice or a :meth:`by_symbol` entry is a **view**: the same columns behind an ``int64`` array of row positions,
    in the order the view presents them. Records are built with ``int(column[i])`` and ``float(column[i])`` — the
    very values ``int(text)`` and ``float(text)`` produced when the table was read — and the strings of the four
    text columns are the file's, kept once each. ``nbytes`` is the size of the arrays.
    """

    __slots__ = (
        "_close",
        "_close_time",
        "_equity",
        "_index",
        "_quantity",
        "_regime",
        "_regimes",
        "_strategies",
        "_strategy",
        "_symbol",
        "_symbols",
        "_target",
        "_targets",
    )

    def __init__(
        self,
        *,
        close_time: NDArray[np.int64],
        symbol: NDArray[np.int32],
        strategy: NDArray[np.int32],
        regime: NDArray[np.int32],
        target: NDArray[np.int32],
        quantity: FloatArray,
        equity: FloatArray,
        close: FloatArray,
        symbols: tuple[str, ...],
        strategies: tuple[str, ...],
        regimes: tuple[str, ...],
        targets: tuple[str, ...],
        index: NDArray[np.int64] | None = None,
    ) -> None:
        n = close_time.shape[0]
        if any(a.shape[0] != n for a in (symbol, strategy, regime, target, quantity, equity, close)):
            raise ArtifactsError("per-bar columns differ in length")
        self._close_time = close_time
        self._symbol = symbol
        self._strategy = strategy
        self._regime = regime
        self._target = target
        self._quantity = quantity
        self._equity = equity
        self._close = close
        self._symbols = symbols
        self._strategies = strategies
        self._regimes = regimes
        self._targets = targets
        self._index = index

    # ---- construction ------------------------------------------------------------------------

    @classmethod
    def from_csv(cls, path: str | Path) -> PerBarTable:
        """Read ``per_bar.csv``: every cell parsed as the record list was (``int``, ``float``; a missing or empty
        ``close_usd`` is ``nan``; a missing required column raises ``KeyError`` as the dictionary rows did)."""
        p = Path(path)
        close_time = array("q")
        quantity, equity, close = array("d"), array("d"), array("d")
        symbol, strategy, regime, target = _Codes(), _Codes(), _Codes(), _Codes()
        try:
            with open_artifact_text(p, newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, None)
                if header is not None:
                    col = {name: i for i, name in enumerate(header)}
                    i_time, i_symbol = col["close_time_ms"], col["symbol"]
                    i_strategy, i_regime = col["strategy_id"], col["regime"]
                    i_target, i_quantity, i_equity = (
                        col["target_direction"],
                        col["position_quantity"],
                        col["equity_usd"],
                    )
                    i_close = col.get("close_usd")
                    for row in reader:
                        close_time.append(int(row[i_time]))
                        symbol.append(row[i_symbol])
                        strategy.append(row[i_strategy])
                        regime.append(row[i_regime])
                        target.append(row[i_target])
                        quantity.append(float(row[i_quantity]))
                        equity.append(float(row[i_equity]))
                        text = row[i_close] if i_close is not None else ""
                        close.append(float(text) if text else _NAN)
        except (OSError, EOFError) as exc:
            raise ArtifactsError(f"cannot read {p}: {exc}") from exc
        return cls(
            close_time=np.frombuffer(close_time, dtype=np.int64) if len(close_time) else np.zeros(0, dtype=np.int64),
            symbol=_int32(symbol.values),
            strategy=_int32(strategy.values),
            regime=_int32(regime.values),
            target=_int32(target.values),
            quantity=_float64(quantity),
            equity=_float64(equity),
            close=_float64(close),
            symbols=tuple(symbol.names),
            strategies=tuple(strategy.names),
            regimes=tuple(regime.names),
            targets=tuple(target.names),
        )

    @classmethod
    def from_records(cls, records: Iterable[PerBarRecord]) -> PerBarTable:
        """The columns of a sequence of records (the inverse of iterating the table)."""
        close_time = array("q")
        quantity, equity, close = array("d"), array("d"), array("d")
        symbol, strategy, regime, target = _Codes(), _Codes(), _Codes(), _Codes()
        for r in records:
            close_time.append(r.close_time_ms)
            symbol.append(r.symbol)
            strategy.append(r.strategy_id)
            regime.append(r.regime)
            target.append(r.target_direction)
            quantity.append(r.position_quantity)
            equity.append(r.equity_usd)
            close.append(r.close_usd)
        return cls(
            close_time=np.frombuffer(close_time, dtype=np.int64) if len(close_time) else np.zeros(0, dtype=np.int64),
            symbol=_int32(symbol.values),
            strategy=_int32(strategy.values),
            regime=_int32(regime.values),
            target=_int32(target.values),
            quantity=_float64(quantity),
            equity=_float64(equity),
            close=_float64(close),
            symbols=tuple(symbol.names),
            strategies=tuple(strategy.names),
            regimes=tuple(regime.names),
            targets=tuple(target.names),
        )

    def _view(self, index: NDArray[np.int64]) -> PerBarTable:
        return PerBarTable(
            close_time=self._close_time,
            symbol=self._symbol,
            strategy=self._strategy,
            regime=self._regime,
            target=self._target,
            quantity=self._quantity,
            equity=self._equity,
            close=self._close,
            symbols=self._symbols,
            strategies=self._strategies,
            regimes=self._regimes,
            targets=self._targets,
            index=index,
        )

    # ---- the sequence protocol -------------------------------------------------------------

    def __len__(self) -> int:
        return int(self._index.shape[0]) if self._index is not None else int(self._close_time.shape[0])

    def _positions(self) -> NDArray[np.int64]:
        """The row positions this table presents, in order."""
        if self._index is not None:
            return self._index
        return np.arange(self._close_time.shape[0], dtype=np.int64)

    def _record(self, j: int) -> PerBarRecord:
        return PerBarRecord(
            int(self._close_time[j]),
            self._symbols[int(self._symbol[j])],
            self._strategies[int(self._strategy[j])],
            self._regimes[int(self._regime[j])],
            self._targets[int(self._target[j])],
            float(self._quantity[j]),
            float(self._equity[j]),
            float(self._close[j]),
        )

    @overload
    def __getitem__(self, index: int) -> PerBarRecord: ...

    @overload
    def __getitem__(self, index: slice) -> PerBarTable: ...

    def __getitem__(self, index: int | slice) -> PerBarRecord | PerBarTable:
        if isinstance(index, slice):
            return self._view(self._positions()[index])
        n = len(self)
        i = index + n if index < 0 else index
        if not 0 <= i < n:
            raise IndexError("per-bar row index out of range")
        return self._record(int(self._index[i]) if self._index is not None else i)

    def __iter__(self) -> Iterator[PerBarRecord]:
        n = len(self)
        symbols, strategies, regimes, targets = self._symbols, self._strategies, self._regimes, self._targets
        for start in range(0, n, _CHUNK):
            stop = min(start + _CHUNK, n)
            if self._index is not None:
                idx = self._index[start:stop]
                columns = (
                    self._close_time[idx],
                    self._symbol[idx],
                    self._strategy[idx],
                    self._regime[idx],
                    self._target[idx],
                    self._quantity[idx],
                    self._equity[idx],
                    self._close[idx],
                )
            else:
                columns = (
                    self._close_time[start:stop],
                    self._symbol[start:stop],
                    self._strategy[start:stop],
                    self._regime[start:stop],
                    self._target[start:stop],
                    self._quantity[start:stop],
                    self._equity[start:stop],
                    self._close[start:stop],
                )
            times, sym, strat, reg, tgt, qty, eq, cl = (c.tolist() for c in columns)
            for t, s, st, rg, tg, q, e, c in zip(times, sym, strat, reg, tgt, qty, eq, cl, strict=True):
                yield PerBarRecord(t, symbols[s], strategies[st], regimes[rg], targets[tg], q, e, c)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, PerBarTable):
            return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))
        if isinstance(other, Sequence) and not isinstance(other, str | bytes):
            return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        kind = "view" if self._index is not None else "table"
        return f"PerBarTable({kind}, {len(self)} rows, {len(self.symbols)} symbols)"

    # ---- columns and grouping --------------------------------------------------------------

    @property
    def close_time_ms(self) -> NDArray[np.int64]:
        """The close times of the presented rows, in order (a copy for a view)."""
        return self._close_time if self._index is None else self._close_time[self._index]

    @property
    def symbols(self) -> tuple[str, ...]:
        """The symbols with a row in this table, sorted."""
        if self._index is None:
            return tuple(sorted(self._symbols))
        return tuple(sorted(self._symbols[int(c)] for c in np.unique(self._symbol[self._index])))

    def by_symbol(self) -> dict[str, PerBarTable]:
        """One view per symbol in the order the symbols first appear, each in the table's row order."""
        positions = self._positions()
        codes = self._symbol[positions]
        if codes.shape[0] == 0:
            return {}
        # ``np.unique`` gives the distinct codes ascending with each one's first position and count; the stable
        # argsort lists the positions code by code in file order, so consecutive slices of it are the groups
        distinct, first_seen, counts = np.unique(codes, return_index=True, return_counts=True)
        order = np.argsort(codes, kind="stable")
        bounds = [0, *np.cumsum(counts).tolist()]
        groups = {
            int(c): positions[order[a:b]] for c, a, b in zip(distinct.tolist(), bounds[:-1], bounds[1:], strict=True)
        }
        by_first_appearance = sorted(zip(first_seen.tolist(), distinct.tolist(), strict=True))
        return {self._symbols[c]: self._view(groups[c]) for _, c in by_first_appearance}

    @property
    def nbytes(self) -> int:
        arrays: tuple[NDArray[np.int64] | NDArray[np.int32] | FloatArray, ...] = (
            self._close_time,
            self._symbol,
            self._strategy,
            self._regime,
            self._target,
            self._quantity,
            self._equity,
            self._close,
        )
        total = sum(int(a.nbytes) for a in arrays)
        return total + (int(self._index.nbytes) if self._index is not None else 0)


def _int32(values: array[int]) -> NDArray[np.int32]:
    return np.frombuffer(values, dtype=np.int32) if len(values) else np.zeros(0, dtype=np.int32)


def _float64(values: array[float]) -> FloatArray:
    return np.frombuffer(values, dtype=np.float64) if len(values) else np.zeros(0, dtype=np.float64)


# --------------------------------------------------------------------------------------
# one run
# --------------------------------------------------------------------------------------


class RunArtifacts:
    """One run, loaded. ``equity`` and ``close_times`` are aligned arrays over the decision bars.

    The per-bar table, the fills, the funding events, the decision records (``allocations``), the forced closes and
    the delisting windows are read from the directory on first access when the run was loaded with ``lazy=True``
    and dropped again by :meth:`release` (module docstring); a run built from records in memory holds what it was
    given.
    """

    __slots__ = (
        "_allocations",
        "_delisting_windows",
        "_fills",
        "_forced_closes",
        "_from_directory",
        "_funding",
        "_per_bar",
        "_structure_events",
        "cash",
        "close_times",
        "config",
        "equity",
        "fees_cum",
        "funding_cum",
        "initial_equity_usd",
        "metrics",
        "path",
        "realized_cum",
        "trial",
        "trial_id",
        "unrealized",
    )

    def __init__(
        self,
        path: Path,
        trial_id: str,
        initial_equity_usd: float,
        close_times: NDArray[np.int64],
        equity: FloatArray,
        cash: FloatArray,
        fees_cum: FloatArray,
        funding_cum: FloatArray,
        realized_cum: FloatArray,
        unrealized: FloatArray,
        per_bar: Sequence[PerBarRecord] | None = None,
        fills: list[FillRecord] | None = None,
        funding: list[FundingRecord] | None = None,
        metrics: Mapping[str, object] | None = None,
        config: Mapping[str, object] | None = None,
        trial: Mapping[str, object] | None = None,
        structure_events: int | None = 0,
        allocations: list[dict[str, object]] | None = None,
        forced_closes: list[ForcedCloseRecord] | None = None,
        delisting_windows: list[dict[str, object]] | None = None,
        *,
        from_directory: bool = False,
    ) -> None:
        self.path = path
        self.trial_id = trial_id
        self.initial_equity_usd = initial_equity_usd
        self.close_times = close_times
        self.equity = equity
        self.cash = cash
        self.fees_cum = fees_cum
        self.funding_cum = funding_cum
        self.realized_cum = realized_cum
        self.unrealized = unrealized
        self.metrics: Mapping[str, object] = metrics if metrics is not None else {}
        self.config: Mapping[str, object] = config if config is not None else {}
        self.trial: Mapping[str, object] = trial if trial is not None else {}
        self._from_directory = from_directory
        if from_directory:
            # ``None`` means "not read yet": the collection is parsed from the directory on first access
            self._per_bar: Sequence[PerBarRecord] | None = per_bar
            self._fills: list[FillRecord] | None = fills
            self._funding: list[FundingRecord] | None = funding
            self._structure_events: int | None = structure_events
            self._allocations: list[dict[str, object]] | None = allocations
            self._forced_closes: list[ForcedCloseRecord] | None = forced_closes
            self._delisting_windows: list[dict[str, object]] | None = delisting_windows
        else:
            self._per_bar = per_bar if per_bar is not None else []
            self._fills = fills if fills is not None else []
            self._funding = funding if funding is not None else []
            self._structure_events = structure_events if structure_events is not None else 0
            self._allocations = allocations if allocations is not None else []
            self._forced_closes = forced_closes if forced_closes is not None else []
            self._delisting_windows = delisting_windows if delisting_windows is not None else []

    def __repr__(self) -> str:
        state = "loaded" if self.loaded else "released"
        return f"RunArtifacts({self.trial_id!r}, {self.bars} bars, {state}, path={str(self.path)!r})"

    # ---- the collections, read on first access -------------------------------------------------

    @property
    def per_bar(self) -> Sequence[PerBarRecord]:
        """The rows of ``per_bar.csv`` (a :class:`PerBarTable` for a run read from a directory)."""
        if self._per_bar is None:
            self._per_bar = self._read_per_bar()
        return self._per_bar

    @property
    def fills(self) -> list[FillRecord]:
        if self._fills is None:
            self._fills = _read_fills(self.path)
        return self._fills

    @property
    def funding(self) -> list[FundingRecord]:
        if self._funding is None:
            self._funding = _read_funding(self.path)
        return self._funding

    @property
    def structure_events(self) -> int:
        """The structure events of the run other than zone violations (``structure_events.jsonl``)."""
        if self._structure_events is None:
            self._structure_events = _count_structure_events(self.path)
        return self._structure_events

    @property
    def allocations(self) -> list[dict[str, object]]:
        """Symbol sets (E-46): the decision records, warm-up included (``in_window`` marks the window)."""
        if self._allocations is None:
            self._allocations = _read_allocations(self.path)
        return self._allocations

    @property
    def forced_closes(self) -> list[ForcedCloseRecord]:
        if self._forced_closes is None:
            self._forced_closes = _read_forced_closes(self.path)
        return self._forced_closes

    @property
    def delisting_windows(self) -> list[dict[str, object]]:
        """The E-45 delisting-window events; an empty list for a single-symbol run."""
        if self._delisting_windows is None:
            self._delisting_windows = _read_delisting_windows(self.path)
        return self._delisting_windows

    @property
    def loaded(self) -> bool:
        """Whether any of the collections read on demand is in memory (always true for a hand-built run)."""
        return any(
            x is not None
            for x in (
                self._per_bar,
                self._fills,
                self._funding,
                self._allocations,
                self._forced_closes,
                self._delisting_windows,
            )
        )

    def release(self) -> None:
        """Drop the collections read from the directory (the per-bar table, the fills, the funding events, the
        decision records, the forced closes, the delisting windows); a later access reads the files again. The
        metrics, the configuration, the trial record and the equity arrays stay. No effect on a hand-built run."""
        if not self._from_directory:
            return
        self._per_bar = None
        self._fills = None
        self._funding = None
        self._allocations = None
        self._forced_closes = None
        self._delisting_windows = None

    def replace(self, **changes: object) -> RunArtifacts:
        """A copy with the given attributes replaced (what ``dataclasses.replace`` gave while this was a dataclass):
        the arrays and the collections are shared with the original, their loaded state included."""
        fields: dict[str, object] = {
            "path": self.path,
            "trial_id": self.trial_id,
            "initial_equity_usd": self.initial_equity_usd,
            "close_times": self.close_times,
            "equity": self.equity,
            "cash": self.cash,
            "fees_cum": self.fees_cum,
            "funding_cum": self.funding_cum,
            "realized_cum": self.realized_cum,
            "unrealized": self.unrealized,
            "per_bar": self._per_bar,
            "fills": self._fills,
            "funding": self._funding,
            "metrics": self.metrics,
            "config": self.config,
            "trial": self.trial,
            "structure_events": self._structure_events,
            "allocations": self._allocations,
            "forced_closes": self._forced_closes,
            "delisting_windows": self._delisting_windows,
        }
        unknown = sorted(set(changes) - set(fields))
        if unknown:
            raise TypeError(f"RunArtifacts has no attribute {', '.join(unknown)}")
        fields.update(changes)
        return RunArtifacts(**fields, from_directory=self._from_directory)  # type: ignore[arg-type]

    def load_all(self) -> RunArtifacts:
        """Read every collection now, in the order :meth:`load` always read them."""
        _ = self.per_bar, self.fills, self.funding, self.structure_events
        _ = self.allocations, self.forced_closes, self.delisting_windows
        return self

    def _read_per_bar(self) -> PerBarTable:
        table = PerBarTable.from_csv(self.path / "per_bar.csv")
        if self.is_symbol_set:
            if not bool(np.isin(table.close_time_ms, self.close_times).all()):
                raise ArtifactsError(f"{self.path}: per_bar.csv has a close that equity.csv lacks")
        elif len(table) != self.bars:
            raise ArtifactsError(f"{self.path}: per_bar.csv and equity.csv disagree on the number of bars")
        return table

    # ---- derived ---------------------------------------------------------------------------------

    @property
    def bars(self) -> int:
        return int(self.equity.shape[0])

    @property
    def is_symbol_set(self) -> bool:
        """A set run: ``per_bar`` holds one row per symbol and close (``metrics.json`` ``run_kind``)."""
        return str(self.metrics.get("run_kind", "")) == "symbol_set"

    @property
    def symbols(self) -> tuple[str, ...]:
        """The symbols with a per-bar row, sorted (a single-symbol run: its one symbol)."""
        rows = self.per_bar
        if isinstance(rows, PerBarTable):
            return rows.symbols
        return tuple(sorted({r.symbol for r in rows}))

    @property
    def first_close_time_ms(self) -> int | None:
        return int(self.close_times[0]) if self.bars else None

    def per_bar_by_symbol(self) -> dict[str, Sequence[PerBarRecord]]:
        """The per-bar rows grouped by symbol, in time order (the order of the file within a symbol); the symbols in
        the order they first appear."""
        rows = self.per_bar
        if isinstance(rows, PerBarTable):
            return dict(rows.by_symbol())
        out: dict[str, list[PerBarRecord]] = {}
        for r in rows:
            out.setdefault(r.symbol, []).append(r)
        return dict(out)

    def load_decisions(self) -> list[dict[str, object]]:
        """``decisions.jsonl`` (every risk decision; large, hence on demand); ``[]`` when absent."""
        path = self.path / "decisions.jsonl"
        return list(read_jsonl(path)) if artifact_file_exists(path) else []

    @property
    def strategy_id(self) -> str:
        return str(self.config.get("strategy_id", ""))

    @property
    def cost_multiplier(self) -> float:
        return float(str(self.config.get("cost_multiplier", "1")))

    @property
    def slippage_cum(self) -> FloatArray:
        """Cumulative slippage cost at each bar close (fills at or before the close)."""
        out = np.zeros(self.bars, dtype=np.float64)
        fills = self.fills
        if not fills or self.bars == 0:
            return out
        times = np.array([f.fill_time_ms for f in fills], dtype=np.int64)
        amounts = np.array([f.slippage_usd for f in fills], dtype=np.float64)
        idx = np.searchsorted(self.close_times, times, side="left")  # first close >= fill time
        np.add.at(out, idx[idx < self.bars], amounts[idx < self.bars])
        return np.cumsum(out)

    @property
    def gross_equity(self) -> FloatArray:
        """Zero-cost equity: fees and slippage added back on the realized fill path (funding stays)."""
        return self.equity + self.fees_cum + self.slippage_cum

    @classmethod
    def load(cls, path: str | Path, *, lazy: bool = False) -> RunArtifacts:
        """Read a run directory. By default every file is read here; with ``lazy=True`` only ``metrics.json``,
        ``config.json``, ``trial.json`` and ``equity.csv`` are, and the collections follow on first access."""
        p = Path(path)
        if not p.is_dir():
            raise ArtifactsError(f"not a run directory: {p}")
        metrics = _read_json(p / "metrics.json")
        config = _read_json(p / "config.json")
        trial = _read_json(p / "trial.json") if (p / "trial.json").is_file() else {}
        execution = config.get("execution")
        fallback = execution.get("initial_equity_usd") if isinstance(execution, dict) else None
        initial = float(str(metrics.get("initial_equity_usd") or fallback))
        equity_rows = _read_csv(p / "equity.csv")
        close_times = np.array([int(r["close_time_ms"]) for r in equity_rows], dtype=np.int64)
        if close_times.size and np.any(np.diff(close_times) <= 0):
            raise ArtifactsError(f"{p}: equity.csv is not strictly increasing in time")
        run = cls(
            path=p,
            trial_id=str(trial.get("trial_id") or p.name),
            initial_equity_usd=initial,
            close_times=close_times,
            equity=_column(equity_rows, "equity_usd"),
            cash=_column(equity_rows, "cash_usd"),
            fees_cum=_column(equity_rows, "fees_usd"),
            funding_cum=_column(equity_rows, "funding_usd"),
            realized_cum=_column(equity_rows, "realized_usd"),
            unrealized=_column(equity_rows, "unrealized_usd"),
            metrics=metrics,
            config=config,
            trial=trial,
            structure_events=None,
            from_directory=True,
        )
        return run if lazy else run.load_all()


def _read_fills(p: Path) -> list[FillRecord]:
    return [
        FillRecord(
            client_order_id=str(f["client_order_id"]),
            fill_time_ms=int(str(f["fill_time_ms"])),
            decision_time_ms=int(str(f["decision_time_ms"])),
            bar_open_time_ms=int(str(f.get("bar_open_time_ms", f["fill_time_ms"]))),
            side=str(f["side"]),
            price=float(str(f["price"])),
            quantity=float(str(f["quantity"])),
            notional_usd=float(str(f["notional_usd"])),
            fee_usd=float(str(f["fee_usd"])),
            slippage_usd=float(str(f.get("slippage_usd") or 0)),
            reduce_only=bool(f["reduce_only"]),
            is_liquidation=bool(f["is_liquidation"]),
            strategy_id=str(f.get("strategy_id", "")),
            symbol=str(f["symbol"]),
        )
        for f in read_jsonl(p / "fills.jsonl")
    ]


def _read_funding(p: Path) -> list[FundingRecord]:
    return [
        FundingRecord(
            settlement_ms=int(str(f["settlement_ms"])),
            symbol=str(f["symbol"]),
            rate=float(str(f["rate"])),
            price=float(str(f["price"])),
            position_quantity=float(str(f["position_quantity"])),
            notional_usd=float(str(f["notional_usd"])),
            payment_usd=float(str(f["payment_usd"])),
            quality_flag=str(f["quality_flag"]),
        )
        for f in read_jsonl(p / "funding.jsonl")
    ]


def _count_structure_events(p: Path) -> int:
    if not artifact_file_exists(p / "structure_events.jsonl"):
        return 0
    return sum(1 for e in read_jsonl(p / "structure_events.jsonl") if e.get("event") != "ZONE_VIOLATED")


def _read_allocations(p: Path) -> list[dict[str, object]]:
    return list(read_jsonl(p / "allocations.jsonl")) if artifact_file_exists(p / "allocations.jsonl") else []


def _read_forced_closes(p: Path) -> list[ForcedCloseRecord]:
    return [
        ForcedCloseRecord(
            ts_ms=int(str(e["ts_ms"])),
            symbol=str(e["symbol"]),
            reason=str(e["reason"]),
            close_price=float(str(e["close_price"])),
            position_quantity=float(str(e.get("position_quantity") or 0)),
            fill_order_id=None if e.get("fill") is None else str(e["fill"]),
            fill_price=None if e.get("fill_price") is None else float(str(e["fill_price"])),
            fee_usd=None if e.get("fee_usd") is None else float(str(e["fee_usd"])),
            cancelled_orders=_count(e.get("cancelled_orders")),
        )
        for e in (read_jsonl(p / "forced_closes.jsonl") if artifact_file_exists(p / "forced_closes.jsonl") else [])
    ]


def _read_delisting_windows(p: Path) -> list[dict[str, object]]:
    return (
        list(read_jsonl(p / "delisting_windows.jsonl")) if artifact_file_exists(p / "delisting_windows.jsonl") else []
    )


def _count(value: object) -> int:
    return len(value) if isinstance(value, list) else 0


def _read_json(path: Path) -> dict[str, object]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactsError(f"cannot read {path}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ArtifactsError(f"{path}: expected a JSON object")
    return loaded


def _read_csv(path: Path) -> list[dict[str, str]]:
    try:
        with open_artifact_text(path, newline="") as fh:
            return list(csv.DictReader(fh))
    except (OSError, EOFError) as exc:
        raise ArtifactsError(f"cannot read {path}: {exc}") from exc


def _column(rows: list[dict[str, str]], key: str) -> FloatArray:
    return np.array([float(r[key]) for r in rows], dtype=np.float64)


__all__ = [
    "ArtifactsError",
    "FillRecord",
    "FloatArray",
    "ForcedCloseRecord",
    "FundingRecord",
    "PerBarRecord",
    "PerBarTable",
    "RunArtifacts",
]
