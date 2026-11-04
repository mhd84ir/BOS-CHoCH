"""Backtest result and its artifacts (plan task E-17; layout of plan G.7).

Everything a run produced, written under ``artifacts/runs/<trial_id>/``:

* ``equity.csv`` — one row per decision bar: equity, cash, unrealized, realized, fees, funding.
* ``per_bar.csv`` — ``(close_time_ms, symbol, strategy_id, regime, target_direction,
  position_quantity, equity, close)`` so metrics can be stratified (E-19).
* ``fills.jsonl``, ``decisions.jsonl``, ``structure_events.jsonl``, ``funding.jsonl``,
  ``rejected_excess.jsonl``, ``liquidations.jsonl`` — event logs.
* ``metrics.json`` — the run-level numbers of :func:`compute_metrics` (the honest statistics are E-19).
* ``config.json`` — strategy, risk and execution configuration with their hashes.

The result files above are deterministic functions of the inputs (no wall-clock, no random
ids): two runs on the same inputs are byte-identical (``tests/test_determinism.py``).
``trial.json`` (the trial record, written by the harness before the run and completed after)
carries the wall-clock timestamps and is excluded from that comparison.

**Per-bar rows are streamed (task E-49).** A run of 237 symbols over the H3 decision window
produces about six million per-bar rows; held as :class:`PerBarRow` objects until the end they
cost several gigabytes. The harnesses write each row to ``per_bar.csv`` as it is produced through
:class:`PerBarLog` and keep the running :class:`PerBarSummary` from which the metrics that used
to be derived from the rows at the end (bar counts, first and last close, long and short bars,
closed trades per symbol, gross notional per close) are computed — the same numbers, in the same
order of Decimal operations. ``result.per_bar`` stays empty unless the harness is asked to keep
the rows (``keep_per_bar=True``; tests do); a result built by hand with rows and no summary is
summarised from the rows, so :func:`compute_metrics` reads the same either way.
"""

from __future__ import annotations

import csv
import gzip
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import IO, Final, Protocol

from cts.core.types import ZERO, StructureSignal
from cts.execution.sim import FillEvent, FundingEvent, LiquidationEvent, RejectedExcess

RESULT_FILES: Final[tuple[str, ...]] = (
    "equity.csv",
    "per_bar.csv",
    "fills.jsonl",
    "decisions.jsonl",
    "structure_events.jsonl",
    "funding.jsonl",
    "rejected_excess.jsonl",
    "liquidations.jsonl",
    "metrics.json",
    "config.json",
)


def dec_text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


class PortfolioResultLike(Protocol):
    """What :func:`per_bar_summary_of` needs of a result (the single-symbol and the set result both have it)."""

    @property
    def per_bar(self) -> list[PerBarRow]: ...

    @property
    def per_bar_summary(self) -> PerBarSummary | None: ...


@dataclass(frozen=True, slots=True)
class EquityPoint:
    close_time_ms: int
    equity_usd: Decimal
    cash_usd: Decimal
    unrealized_usd: Decimal
    realized_usd: Decimal
    fees_usd: Decimal
    funding_usd: Decimal


@dataclass(frozen=True, slots=True)
class PerBarRow:
    close_time_ms: int
    symbol: str
    strategy_id: str
    regime: str
    target_direction: str
    position_quantity: Decimal
    equity_usd: Decimal
    close_usd: Decimal = ZERO  # the bar's close: position notional and the open trade's mark for the analytics


PER_BAR_HEADER: Final[tuple[str, ...]] = (
    "close_time_ms",
    "symbol",
    "strategy_id",
    "regime",
    "target_direction",
    "position_quantity",
    "equity_usd",
    "close_usd",
)


def per_bar_fields(r: PerBarRow) -> tuple[object, ...]:
    """The ``per_bar.csv`` cells of one row (the only formatting of a per-bar row anywhere)."""
    return (
        r.close_time_ms,
        r.symbol,
        r.strategy_id,
        r.regime,
        r.target_direction,
        dec_text(r.position_quantity),
        dec_text(r.equity_usd),
        dec_text(r.close_usd),
    )


@dataclass(slots=True)
class SymbolBarSummary:
    """What the per-symbol metrics read from one symbol's per-bar rows, accumulated row by row (E-49).

    ``closed_trades`` counts the rows whose position quantity is zero or of the opposite sign after a non-zero
    previous row — the sign-change rule the end-of-run code applied to the rows of the symbol.
    """

    bars: int = 0
    first_close_time_ms: int | None = None
    last_close_time_ms: int | None = None
    long_bars: int = 0
    short_bars: int = 0
    closed_trades: int = 0
    prev_quantity: Decimal = ZERO

    def add(self, row: PerBarRow) -> None:
        q = row.position_quantity
        self.bars += 1
        if self.first_close_time_ms is None:
            self.first_close_time_ms = row.close_time_ms
        self.last_close_time_ms = row.close_time_ms
        if q > ZERO:
            self.long_bars += 1
        elif q < ZERO:
            self.short_bars += 1
        prev = self.prev_quantity
        if prev != ZERO and (q == ZERO or (q > ZERO) != (prev > ZERO)):
            self.closed_trades += 1
        self.prev_quantity = q

    def exposure_fraction(self) -> Decimal | None:
        return Decimal(self.long_bars + self.short_bars) / Decimal(self.bars) if self.bars else None


@dataclass(slots=True)
class PerBarSummary:
    """Everything the end-of-run metrics derived from ``result.per_bar``, accumulated as the rows are produced.

    Row order is the order of the loop (closes ascending, symbols sorted within a close), so ``per_symbol`` lists the
    symbols in order of first appearance and ``gross_by_close`` the closes in order; the gross notional of a close is
    ``Σ |position_quantity × close_usd|`` over its rows, added in row order starting from zero, exactly as the former
    end-of-run pass did.
    """

    rows: int = 0
    first_close_time_ms: int | None = None
    last_close_time_ms: int | None = None
    long_bars: int = 0
    short_bars: int = 0
    per_symbol: dict[str, SymbolBarSummary] = field(default_factory=dict)
    gross_by_close: dict[int, Decimal] = field(default_factory=dict)

    def add(self, row: PerBarRow) -> None:
        q = row.position_quantity
        self.rows += 1
        if self.first_close_time_ms is None:
            self.first_close_time_ms = row.close_time_ms
        self.last_close_time_ms = row.close_time_ms
        if q > ZERO:
            self.long_bars += 1
        elif q < ZERO:
            self.short_bars += 1
        symbol = self.per_symbol.get(row.symbol)
        if symbol is None:
            symbol = self.per_symbol[row.symbol] = SymbolBarSummary()
        symbol.add(row)
        t = row.close_time_ms
        self.gross_by_close[t] = self.gross_by_close.get(t, ZERO) + abs(q * row.close_usd)

    @classmethod
    def of(cls, rows: Iterable[PerBarRow]) -> PerBarSummary:
        """The summary of rows held in memory (a result built by hand, the tests' cross-check)."""
        summary = cls()
        for row in rows:
            summary.add(row)
        return summary

    @property
    def symbols_with_bars(self) -> list[str]:
        return sorted(self.per_symbol)

    def exposure_fraction(self) -> Decimal | None:
        return Decimal(self.long_bars + self.short_bars) / Decimal(self.rows) if self.rows else None


class PerBarLog:
    """Streams per-bar rows to ``per_bar.csv`` as the loop produces them and keeps the :class:`PerBarSummary`.

    The file is opened (header written) when the log is created and closed by :meth:`close`; its bytes are those
    :func:`write_csv` writes for the same rows. ``keep_rows`` also retains the rows in :attr:`rows`.
    """

    def __init__(self, path: Path, *, keep_rows: bool = False) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._fh: IO[str] | None = path.open("w", encoding="utf-8", newline="")
        self._writer = csv.writer(self._fh, lineterminator="\n")
        self._writer.writerow(PER_BAR_HEADER)
        self.summary = PerBarSummary()
        self.rows: list[PerBarRow] = []
        self.keep_rows = keep_rows

    def append(self, row: PerBarRow) -> None:
        if self._fh is None:
            raise ValueError("the per-bar log is closed")
        self._writer.writerow(per_bar_fields(row))
        self.summary.add(row)
        if self.keep_rows:
            self.rows.append(row)

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    decision_time_ms: int
    symbol: str
    strategy_id: str
    side: str
    notional_usd: Decimal
    reduce_only: bool
    approved: bool
    approved_notional_usd: Decimal
    reasons: tuple[str, ...]
    client_order_id: str | None
    nonce: str | None
    submitted: bool
    source: str  # "strategy" | "risk_flatten" | "risk_reduce"


@dataclass(slots=True)
class BacktestResult:
    trial_id: str
    symbol: str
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
    cancelled_at_end: tuple[str, ...] = ()
    status: str = "running"
    error: str | None = None
    extra: dict[str, object] = field(default_factory=dict)
    config: dict[str, object] = field(default_factory=dict)
    #: E-49: the running summary of the streamed per-bar rows; ``None`` for a result built by hand from ``per_bar``
    per_bar_summary: PerBarSummary | None = None

    # ---- metrics ----------------------------------------------------------------------

    def compute_metrics(self) -> dict[str, object]:
        return compute_metrics(self)

    # ---- writing ----------------------------------------------------------------------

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
        metrics = self.compute_metrics()
        (out_dir / "metrics.json").write_text(_json(metrics) + "\n", encoding="utf-8")
        (out_dir / "config.json").write_text(_json(self.config) + "\n", encoding="utf-8")
        return metrics


def write_event_files(
    out_dir: Path,
    *,
    equity: Sequence[EquityPoint],
    per_bar: Sequence[PerBarRow] | None,
    fills: Sequence[FillEvent],
    decisions: Sequence[DecisionRecord],
    structure_events: Sequence[StructureSignal],
    funding: Sequence[FundingEvent],
    rejected_excess: Sequence[RejectedExcess],
    liquidations: Sequence[LiquidationEvent],
) -> None:
    """The deterministic event files shared by the single-symbol and the symbol-set results (same bytes).

    ``per_bar=None`` leaves ``per_bar.csv`` alone: the harness streamed it through :class:`PerBarLog` (E-49).
    """
    write_csv(
        out_dir / "equity.csv",
        ("close_time_ms", "equity_usd", "cash_usd", "unrealized_usd", "realized_usd", "fees_usd", "funding_usd"),
        (
            (
                p.close_time_ms,
                dec_text(p.equity_usd),
                dec_text(p.cash_usd),
                dec_text(p.unrealized_usd),
                dec_text(p.realized_usd),
                dec_text(p.fees_usd),
                dec_text(p.funding_usd),
            )
            for p in equity
        ),
    )
    if per_bar is not None:
        write_csv(out_dir / "per_bar.csv", PER_BAR_HEADER, (per_bar_fields(r) for r in per_bar))
    write_jsonl(out_dir / "fills.jsonl", (fill_event_to_dict(f) for f in fills))
    write_jsonl(out_dir / "decisions.jsonl", (decision_to_dict(d) for d in decisions))
    write_jsonl(out_dir / "structure_events.jsonl", (structure_to_dict(s) for s in structure_events))
    write_jsonl(out_dir / "funding.jsonl", (funding_to_dict(f) for f in funding))
    write_jsonl(out_dir / "rejected_excess.jsonl", (excess_to_dict(e) for e in rejected_excess))
    write_jsonl(out_dir / "liquidations.jsonl", (liquidation_to_dict(e) for e in liquidations))


# --------------------------------------------------------------------------------------
# metrics (run-level bookkeeping; the statistics of plan G.5 are E-19)
# --------------------------------------------------------------------------------------


def per_bar_summary_of(result: BacktestResult | PortfolioResultLike) -> PerBarSummary:
    """The streamed summary of a run, or the summary of the rows a hand-built result holds (E-49)."""
    return result.per_bar_summary if result.per_bar_summary is not None else PerBarSummary.of(result.per_bar)


def compute_metrics(result: BacktestResult) -> dict[str, object]:
    equity = result.equity
    initial = result.initial_equity_usd
    final = equity[-1].equity_usd if equity else initial
    peak = initial
    max_dd = ZERO
    max_dd_frac = ZERO
    for p in equity:
        peak = max(peak, p.equity_usd)
        dd = peak - p.equity_usd
        if dd > max_dd:
            max_dd = dd
            max_dd_frac = dd / peak if peak > ZERO else ZERO
    per_bar = per_bar_summary_of(result)
    bars = per_bar.rows
    long_bars = per_bar.long_bars
    short_bars = per_bar.short_bars
    approved = [d for d in result.decisions if d.approved]
    rejected = [d for d in result.decisions if not d.approved]
    reasons: dict[str, int] = {}
    for d in rejected:
        key = d.reasons[0].split(":")[0] if d.reasons else "unspecified"
        reasons[key] = reasons.get(key, 0) + 1
    fills = [f for f in result.fills if not f.fill.is_liquidation]
    traded_notional = sum((f.filled_notional_usd for f in result.fills), ZERO)
    closing_fills = sum(1 for f in result.fills if f.reduce_only)
    fees = equity[-1].fees_usd if equity else ZERO
    funding = equity[-1].funding_usd if equity else ZERO
    realized = equity[-1].realized_usd if equity else ZERO
    unrealized = equity[-1].unrealized_usd if equity else ZERO
    gross = realized + unrealized
    return {
        "bars": bars,
        "first_close_time_ms": per_bar.first_close_time_ms,
        "last_close_time_ms": per_bar.last_close_time_ms,
        "initial_equity_usd": dec_text(initial),
        "final_equity_usd": dec_text(final),
        "net_pnl_usd": dec_text(final - initial),
        "net_return": dec_text((final - initial) / initial) if initial > ZERO else None,
        "gross_pnl_usd": dec_text(gross),
        "realized_pnl_usd": dec_text(realized),
        "unrealized_pnl_usd": dec_text(unrealized),
        "fees_usd": dec_text(fees),
        "funding_usd": dec_text(funding),
        "fees_share_of_gross": dec_text(fees / abs(gross)) if gross != ZERO else None,
        "funding_share_of_gross": dec_text(funding / abs(gross)) if gross != ZERO else None,
        "max_drawdown_usd": dec_text(max_dd),
        "max_drawdown_fraction": dec_text(max_dd_frac),
        "fills": len(result.fills),
        "market_fills": len(fills),
        "closing_fills": closing_fills,
        "closed_trades": result.extra.get("closed_trades", closing_fills),
        "traded_notional_usd": dec_text(traded_notional),
        "turnover": dec_text(traded_notional / initial) if initial > ZERO else None,
        "exposure_fraction": dec_text(per_bar.exposure_fraction()),
        "long_bars": long_bars,
        "short_bars": short_bars,
        "decisions": len(result.decisions),
        "approved_decisions": len(approved),
        "submitted_decisions": sum(1 for d in approved if d.submitted),
        "rejected_decisions": len(rejected),
        "rejection_reasons": dict(sorted(reasons.items())),
        "risk_flatten_decisions": sum(1 for d in result.decisions if d.source == "risk_flatten"),
        "risk_reduce_decisions": sum(1 for d in result.decisions if d.source == "risk_reduce"),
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
        "halted": bool(result.extra.get("halted", False)),
        "stopped": bool(result.extra.get("stopped", False)),
        "halts": int(str(result.extra.get("halts", 0))),
        "resumes": int(str(result.extra.get("resumes", 0))),
        "invalid_bars_skipped": int(str(result.extra.get("invalid_bars_skipped", 0))),
        "status": result.status,
        "error": result.error,
    }


# --------------------------------------------------------------------------------------
# serialisation helpers
# --------------------------------------------------------------------------------------


def fill_event_to_dict(f: FillEvent) -> dict[str, object]:
    return {
        "client_order_id": f.fill.client_order_id,
        "fill_time_ms": f.fill.fill_time_ms,
        "decision_time_ms": f.decision_time_ms,
        "bar_open_time_ms": f.bar_open_time_ms,
        "symbol": f.fill.symbol,
        "strategy_id": f.strategy_id,
        "side": f.fill.side,
        "price": dec_text(f.fill.price),
        "quantity": dec_text(f.fill.quantity),
        "notional_usd": dec_text(f.filled_notional_usd),
        "requested_notional_usd": dec_text(f.requested_notional_usd),
        "fee_usd": dec_text(f.fill.fee_usd),
        "is_maker": f.fill.is_maker,
        "is_liquidation": f.fill.is_liquidation,
        "reduce_only": f.reduce_only,
        "slippage_clamped": f.slippage_clamped,
        "bar_open_price": dec_text(f.bar_open_price),
        "slippage_usd": dec_text(f.slippage_usd),
    }


def decision_to_dict(d: DecisionRecord) -> dict[str, object]:
    return {
        "decision_time_ms": d.decision_time_ms,
        "symbol": d.symbol,
        "strategy_id": d.strategy_id,
        "side": d.side,
        "notional_usd": dec_text(d.notional_usd),
        "reduce_only": d.reduce_only,
        "approved": d.approved,
        "approved_notional_usd": dec_text(d.approved_notional_usd),
        "reasons": list(d.reasons),
        "client_order_id": d.client_order_id,
        "nonce": d.nonce,
        "submitted": d.submitted,
        "source": d.source,
    }


def structure_to_dict(s: StructureSignal) -> dict[str, object]:
    return {
        "close_time_ms": s.close_time_ms,
        "symbol": s.symbol,
        "event": s.event,
        "leg_after": s.leg_after,
        "protect_level": dec_text(s.protect_level),
        "zone_level": dec_text(s.zone_level),
        "zone_is_demand": s.zone_is_demand,
    }


def funding_to_dict(f: FundingEvent) -> dict[str, object]:
    return {
        "settlement_ms": f.settlement_ms,
        "symbol": f.symbol,
        "rate": dec_text(f.rate),
        "price": dec_text(f.price),
        "price_source": f.price_source,
        "quality_flag": f.quality_flag,
        "position_quantity": dec_text(f.position_quantity),
        "notional_usd": dec_text(f.notional_usd),
        "payment_usd": dec_text(f.payment_usd),
    }


def excess_to_dict(e: RejectedExcess) -> dict[str, object]:
    return {
        "client_order_id": e.client_order_id,
        "bar_open_time_ms": e.bar_open_time_ms,
        "requested_notional_usd": dec_text(e.requested_notional_usd),
        "filled_notional_usd": dec_text(e.filled_notional_usd),
        "rejected_notional_usd": dec_text(e.rejected_notional_usd),
        "cap_notional_usd": dec_text(e.cap_notional_usd),
        "reason": e.reason,
    }


def liquidation_to_dict(e: LiquidationEvent) -> dict[str, object]:
    return {
        "ts_ms": e.ts_ms,
        "mark_price": dec_text(e.mark_price),
        "price_source": e.price_source,
        "equity_before_usd": dec_text(e.equity_before_usd),
        "maintenance_margin_usd": dec_text(e.maintenance_margin_usd),
        "equity_after_usd": dec_text(e.equity_after_usd),
        "fills": [f.client_order_id for f in e.fills],
        "legs": [
            {
                "symbol": leg.symbol,
                "mark_price": dec_text(leg.mark_price),
                "price_source": leg.price_source,
                "quantity": dec_text(leg.quantity),
                "maintenance_margin_usd": dec_text(leg.maintenance_margin_usd),
            }
            for leg in e.legs
        ],
    }


def _json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, default=_json_default, allow_nan=False)


def _json_default(obj: object) -> object:
    if isinstance(obj, Decimal):
        return format(obj, "f")
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, tuple | set | frozenset):
        return list(obj)
    if isinstance(obj, Mapping):
        return dict(obj)
    raise TypeError(f"not JSON serialisable: {type(obj).__name__}")


def write_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def write_jsonl(path: Path, records: Iterable[Mapping[str, object]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True, separators=(",", ":"), default=_json_default, allow_nan=False))
            fh.write("\n")


def artifact_file_exists(path: Path) -> bool:
    """A run's ``per_bar.csv`` / ``*.jsonl`` file is there, plain or compressed as ``<name>.gz`` (sheet D5 of the H4
    freeze: the H3 decision campaign's ``per_bar.csv`` and ``audit.jsonl`` were gzipped after the campaign)."""
    return path.is_file() or path.with_name(path.name + ".gz").is_file()


def open_artifact_text(path: Path, *, newline: str | None = None) -> IO[str]:
    """Open a run's text file for reading: the plain file when it exists (nothing changes for it), else ``<name>.gz``
    with the same content; with neither, the plain file's ``FileNotFoundError``."""
    compressed = path.with_name(path.name + ".gz")
    if not path.is_file() and compressed.is_file():
        return gzip.open(compressed, "rt", encoding="utf-8", newline=newline)
    return path.open(encoding="utf-8", newline=newline)


def read_jsonl(path: Path) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    with open_artifact_text(path) as fh:
        for line in fh:
            if line.strip():
                loaded = json.loads(line)
                assert isinstance(loaded, dict)
                out.append(loaded)
    return out


__all__ = [
    "PER_BAR_HEADER",
    "RESULT_FILES",
    "BacktestResult",
    "DecisionRecord",
    "EquityPoint",
    "PerBarLog",
    "PerBarRow",
    "PerBarSummary",
    "SymbolBarSummary",
    "artifact_file_exists",
    "compute_metrics",
    "dec_text",
    "open_artifact_text",
    "per_bar_fields",
    "per_bar_summary_of",
    "read_jsonl",
    "write_event_files",
    "write_csv",
    "write_jsonl",
]
