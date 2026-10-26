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
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cts.backtest.result import read_jsonl

FloatArray = NDArray[np.float64]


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


@dataclass(slots=True)
class RunArtifacts:
    """One run, loaded. ``equity`` and ``close_times`` are aligned arrays over the decision bars."""

    path: Path
    trial_id: str
    initial_equity_usd: float
    close_times: NDArray[np.int64]
    equity: FloatArray
    cash: FloatArray
    fees_cum: FloatArray
    funding_cum: FloatArray
    realized_cum: FloatArray
    unrealized: FloatArray
    per_bar: list[PerBarRecord]
    fills: list[FillRecord]
    funding: list[FundingRecord]
    metrics: Mapping[str, object]
    config: Mapping[str, object]
    trial: Mapping[str, object] = field(default_factory=dict)
    structure_events: int = 0
    #: symbol sets (E-46): the decision records (warm-up included, ``in_window`` marks the window), the forced
    #: closes and the E-45 delisting-window events; empty lists for a single-symbol run
    allocations: list[dict[str, object]] = field(default_factory=list)
    forced_closes: list[ForcedCloseRecord] = field(default_factory=list)
    delisting_windows: list[dict[str, object]] = field(default_factory=list)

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
        return tuple(sorted({r.symbol for r in self.per_bar}))

    @property
    def first_close_time_ms(self) -> int | None:
        return int(self.close_times[0]) if self.bars else None

    def per_bar_by_symbol(self) -> dict[str, list[PerBarRecord]]:
        """The per-bar rows grouped by symbol, in time order (the order of the file within a symbol)."""
        out: dict[str, list[PerBarRecord]] = {}
        for r in self.per_bar:
            out.setdefault(r.symbol, []).append(r)
        return out

    def load_decisions(self) -> list[dict[str, object]]:
        """``decisions.jsonl`` (every risk decision; large, hence on demand); ``[]`` when absent."""
        path = self.path / "decisions.jsonl"
        return list(read_jsonl(path)) if path.is_file() else []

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
        if not self.fills or self.bars == 0:
            return out
        times = np.array([f.fill_time_ms for f in self.fills], dtype=np.int64)
        amounts = np.array([f.slippage_usd for f in self.fills], dtype=np.float64)
        idx = np.searchsorted(self.close_times, times, side="left")  # first close >= fill time
        np.add.at(out, idx[idx < self.bars], amounts[idx < self.bars])
        return np.cumsum(out)

    @property
    def gross_equity(self) -> FloatArray:
        """Zero-cost equity: fees and slippage added back on the realized fill path (funding stays)."""
        return self.equity + self.fees_cum + self.slippage_cum

    @classmethod
    def load(cls, path: str | Path) -> RunArtifacts:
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
        per_bar_rows = _read_csv(p / "per_bar.csv")
        per_bar = [
            PerBarRecord(
                close_time_ms=int(r["close_time_ms"]),
                symbol=r["symbol"],
                strategy_id=r["strategy_id"],
                regime=r["regime"],
                target_direction=r["target_direction"],
                position_quantity=float(r["position_quantity"]),
                equity_usd=float(r["equity_usd"]),
                close_usd=float(r.get("close_usd") or "nan"),
            )
            for r in per_bar_rows
        ]
        symbol_set = str(metrics.get("run_kind", "")) == "symbol_set"
        if symbol_set:
            closes = set(close_times.tolist())
            if any(r.close_time_ms not in closes for r in per_bar):
                raise ArtifactsError(f"{p}: per_bar.csv has a close that equity.csv lacks")
        elif len(per_bar) != len(equity_rows):
            raise ArtifactsError(f"{p}: per_bar.csv and equity.csv disagree on the number of bars")
        fills = [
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
        funding = [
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
        events = 0
        if (p / "structure_events.jsonl").is_file():
            events = sum(1 for e in read_jsonl(p / "structure_events.jsonl") if e.get("event") != "ZONE_VIOLATED")
        allocations = list(read_jsonl(p / "allocations.jsonl")) if (p / "allocations.jsonl").is_file() else []
        forced = [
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
            for e in (read_jsonl(p / "forced_closes.jsonl") if (p / "forced_closes.jsonl").is_file() else [])
        ]
        windows = list(read_jsonl(p / "delisting_windows.jsonl")) if (p / "delisting_windows.jsonl").is_file() else []
        return cls(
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
            per_bar=per_bar,
            fills=fills,
            funding=funding,
            metrics=metrics,
            config=config,
            trial=trial,
            structure_events=events,
            allocations=allocations,
            forced_closes=forced,
            delisting_windows=windows,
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
        with path.open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError as exc:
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
    "RunArtifacts",
]
