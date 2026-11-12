"""The evaluation metrics of task E-71 (``docs/E71_PROTOCOL.md`` section 8): what the analytics of E-19 and E-46 lack.

Everything is computed from a run's artifacts (:class:`~cts.analytics.artifacts.RunArtifacts`), hourly, annualised
with 8,760 periods, and nothing here changes what an existing function returns. Two return series (section 8.1):

* **equity returns** ``E_t / E_{t−1} − 1`` (the repository's convention, :func:`cts.analytics.metrics.hourly_returns`):
  an as-is run and every portfolio run. They compound: a period's return is ``Π (1 + r) − 1`` and a drawdown is a
  fraction of the running peak;
* **unit-notional returns** ``(E_t − E_{t−1}) / unit``: a signal-level per-coin run, whose capital (100,000 USD) is a
  measuring scale and whose position is one unit (1,000 USD) at entry. They add: a period's return is ``Σ r``, a
  drawdown is the fall of the cumulative sum in units of the notional, and a short position can lose more than 1.

What is added to the existing analytics:

* the annualised volatility; the maximum drawdown with its peak, its trough and its **recovery** (the first close at
  or above the peak after the trough; ``None`` when the window ends first), the peak being the last close at which
  the running peak was touched, so that a flat stretch at the peak is not counted as drawdown;
* the worst UTC day, ISO week and calendar month (a period cut by an end of the window is kept and counted with the
  bars it has);
* the split of a run's net result into price (fills priced at the bar open, positions marked at the close),
  slippage, fees and funding, rebuilt from the fills and the per-bar rows by
  :func:`cts.analytics.decomposition.decompose`, which refuses a reconstruction that does not tie to
  ``metrics.json`` to the cent; and the same split per label (calendar year, market regime) from the cumulative
  columns of ``equity.csv``;
* the market-regime label **of the reference symbol** for a run that does not hold it (a one-coin run of another
  coin): the label known at the reference's last close before the bar, as :mod:`cts.analytics.regimes` reads a set;
* a book's exposure per close (gross and net notional over the capital base, names per side);
* the risk engine's actions in time order from ``audit.jsonl`` (drawdown halts and stops, resumes, daily-loss
  flattens, closes under the abnormal-volatility cap) and the share of the window spent halted;
* the pooled equal-weight series of several runs, and the stationary-bootstrap intervals of section 8.4 through
  :mod:`cts.validation.bootstrap` unchanged.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray

from cts.analytics.artifacts import FillRecord, FloatArray, RunArtifacts
from cts.analytics.decomposition import decompose
from cts.analytics.metrics import (
    PERIODS_PER_YEAR,
    annualized_return,
    annualized_sharpe,
    hourly_returns,
    lo_adjusted_sharpe,
    pnl_series,
    sortino_ratio,
)
from cts.backtest.result import artifact_file_exists, open_artifact_text, read_jsonl
from cts.core.time import day_of, ms_to_datetime
from cts.validation.bootstrap import (
    DEFAULT_REPS,
    DEFAULT_SEED,
    BootstrapError,
    bootstrap_ci,
    max_drawdown_distribution,
    sharpe_ci,
)

IntArray = NDArray[np.int64]

EQUITY: Final[str] = "equity"
UNIT_NOTIONAL: Final[str] = "unit_notional"
PERIODS: Final[tuple[str, ...]] = ("day", "week", "month")
UNKNOWN_REGIME: Final[str] = "UNKNOWN"
CENT: Final[float] = 0.005

#: the reasons of a ``risk_action`` line of ``audit.jsonl`` (``cts/risk/engine.py``), by their prefix
HALT: Final[str] = "drawdown_halt"
STOP: Final[str] = "drawdown_stop"
RESUME: Final[str] = "drawdown_halt_resumed"
DAILY_LOSS: Final[str] = "daily_loss_limit"
ABNORMAL_VOLATILITY: Final[str] = "abnormal_volatility"
RISK_KINDS: Final[tuple[str, ...]] = (RESUME, HALT, STOP, DAILY_LOSS, ABNORMAL_VOLATILITY)  # longest prefix first


class EvaluationError(RuntimeError):
    """The artifacts cannot be evaluated as asked (mismatched lengths, a split that does not tie)."""


# --------------------------------------------------------------------------------------
# return series
# --------------------------------------------------------------------------------------


def unit_notional_returns(equity: Sequence[float] | FloatArray, initial_equity: float, unit_usd: float) -> FloatArray:
    """``(E_t − E_{t−1}) / unit`` with ``E_0 = initial_equity``: the hourly result per unit of notional."""
    if unit_usd <= 0:
        raise ValueError("unit_usd must be positive")
    return pnl_series(equity, initial_equity) / unit_usd


def annualized_volatility(returns: FloatArray, periods: int = PERIODS_PER_YEAR) -> float:
    """Sample standard deviation of the period returns × √periods; 0 for fewer than two returns."""
    r = np.asarray(returns, dtype=np.float64)
    if r.size < 2:
        return 0.0
    return float(np.std(r, ddof=1)) * math.sqrt(periods)


def wealth_path(returns: FloatArray, *, additive: bool) -> FloatArray:
    """The path a drawdown is measured on, its starting point first: ``0, Σ r`` for unit-notional returns and
    ``1, Π (1 + r)`` for equity returns."""
    r = np.asarray(returns, dtype=np.float64)
    if additive:
        return np.concatenate(([0.0], np.cumsum(r)))
    return np.concatenate(([1.0], np.cumprod(1.0 + r)))


def total_return(returns: FloatArray, *, additive: bool) -> float:
    r = np.asarray(returns, dtype=np.float64)
    if r.size == 0:
        return 0.0
    return float(np.sum(r)) if additive else float(np.prod(1.0 + r)) - 1.0


# --------------------------------------------------------------------------------------
# drawdown with its recovery
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DrawdownSpan:
    """The largest drawdown of a return series. ``depth`` is a fraction of the peak for equity returns and a
    multiple of the unit notional for unit-notional returns. An index is a bar of the series; ``-1`` is the start
    of the window, before the first bar (its time is ``None``)."""

    depth: float
    peak_index: int
    trough_index: int
    recovery_index: int | None
    peak_time_ms: int | None
    trough_time_ms: int | None
    recovery_time_ms: int | None
    peak_to_trough_bars: int
    peak_to_recovery_bars: int | None

    @property
    def recovered(self) -> bool:
        return self.recovery_index is not None

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "recovered": self.recovered}


def drawdown_span(returns: FloatArray, close_times: Sequence[int] | IntArray, *, additive: bool) -> DrawdownSpan:
    """The largest peak-to-trough fall of the series' :func:`wealth_path` and when, if ever, the peak was regained."""
    path = wealth_path(returns, additive=additive)
    times = np.asarray(close_times, dtype=np.int64)
    if times.shape[0] != path.shape[0] - 1:
        raise EvaluationError(f"{times.shape[0]} close times for {path.shape[0] - 1} returns")
    peaks = np.maximum.accumulate(path)
    falls = peaks - path if additive else (peaks - path) / peaks
    if path.shape[0] <= 1 or float(falls.max()) <= 0.0:
        return DrawdownSpan(0.0, -1, -1, None, None, None, None, 0, None)
    trough = int(np.argmax(falls))
    # the last point at which the running peak was touched: a flat stretch at the peak is not drawdown
    peak = trough - int(np.argmax(path[: trough + 1][::-1] == peaks[trough]))
    regained = np.nonzero(path[trough + 1 :] >= path[peak])[0]
    recovery = trough + 1 + int(regained[0]) if regained.size else None

    def when(index: int | None) -> int | None:
        return None if index is None or index == 0 else int(times[index - 1])

    return DrawdownSpan(
        depth=float(falls[trough]),
        peak_index=peak - 1,
        trough_index=trough - 1,
        recovery_index=None if recovery is None else recovery - 1,
        peak_time_ms=when(peak),
        trough_time_ms=when(trough),
        recovery_time_ms=when(recovery),
        peak_to_trough_bars=trough - peak,
        peak_to_recovery_bars=None if recovery is None else recovery - peak,
    )


# --------------------------------------------------------------------------------------
# calendar periods
# --------------------------------------------------------------------------------------


def period_label(ts_ms: int, period: str) -> str:
    """The UTC day (``2021-05-19``), ISO week (``2021-W20``) or calendar month (``2021-05``) of a close."""
    when = ms_to_datetime(ts_ms)
    if period == "day":
        return when.strftime("%Y-%m-%d")
    if period == "week":
        year, week, _ = when.isocalendar()
        return f"{year}-W{week:02d}"
    if period == "month":
        return when.strftime("%Y-%m")
    if period == "year":
        return str(when.year)
    raise ValueError(f"unknown period {period!r}")


def period_labels(close_times: Sequence[int] | IntArray, period: str) -> list[str]:
    return [period_label(int(t), period) for t in np.asarray(close_times, dtype=np.int64).tolist()]


@dataclass(frozen=True, slots=True)
class PeriodReturn:
    label: str
    value: float
    bars: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def period_returns(returns: FloatArray, labels: Sequence[str], *, additive: bool) -> list[PeriodReturn]:
    """The return of every label in order of first appearance: ``Σ r`` (additive) or ``Π (1 + r) − 1``."""
    r = np.asarray(returns, dtype=np.float64)
    if len(labels) != r.shape[0]:
        raise EvaluationError(f"{len(labels)} labels for {r.shape[0]} returns")
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(labels):
        groups.setdefault(label, []).append(i)
    out: list[PeriodReturn] = []
    for label, index in groups.items():
        out.append(PeriodReturn(label, total_return(r[np.array(index, dtype=np.int64)], additive=additive), len(index)))
    return out


def worst_period(
    returns: FloatArray, close_times: Sequence[int] | IntArray, period: str, *, additive: bool
) -> PeriodReturn | None:
    """The calendar period of the lowest return (the earliest one on a tie); ``None`` for an empty series."""
    rows = period_returns(returns, period_labels(close_times, period), additive=additive)
    return min(rows, key=lambda p: p.value) if rows else None


# --------------------------------------------------------------------------------------
# one series
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SeriesStats:
    """Section 8.2 for one hourly return series."""

    kind: str  # equity | unit_notional
    bars: int
    total_return: float
    annualized_return: float  # geometric for equity returns, arithmetic (mean × periods) for unit-notional ones
    annualized_volatility: float
    sharpe_naive: float
    sharpe_lo: float
    sortino: float
    drawdown: DrawdownSpan
    worst_day: PeriodReturn | None
    worst_week: PeriodReturn | None
    worst_month: PeriodReturn | None

    def to_dict(self) -> dict[str, object]:
        out = _finite(asdict(self))
        assert isinstance(out, dict)
        out["drawdown"] = _finite(self.drawdown.to_dict())
        return out


def series_stats(
    returns: FloatArray, close_times: Sequence[int] | IntArray, *, additive: bool, periods: int = PERIODS_PER_YEAR
) -> SeriesStats:
    r = np.asarray(returns, dtype=np.float64)
    n = int(r.shape[0])
    total = total_return(r, additive=additive)
    if additive:
        annual = float(np.mean(r)) * periods if n else 0.0
    else:
        annual = annualized_return(total, n, periods)
    return SeriesStats(
        kind=UNIT_NOTIONAL if additive else EQUITY,
        bars=n,
        total_return=total,
        annualized_return=annual,
        annualized_volatility=annualized_volatility(r, periods),
        sharpe_naive=annualized_sharpe(r, periods),
        sharpe_lo=lo_adjusted_sharpe(r, periods) if n else 0.0,
        sortino=sortino_ratio(r, periods),
        drawdown=drawdown_span(r, close_times, additive=additive),
        worst_day=worst_period(r, close_times, "day", additive=additive),
        worst_week=worst_period(r, close_times, "week", additive=additive),
        worst_month=worst_period(r, close_times, "month", additive=additive),
    )


# --------------------------------------------------------------------------------------
# the split of the result: price, slippage, fees, funding
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CostSplit:
    """``net = price − slippage − fees − funding`` in USD. ``price`` is the result with every fill priced at the open
    of its bar; ``funding`` is what was paid net of what was received (negative when the run received funding)."""

    price_usd: float
    slippage_usd: float
    fees_usd: float
    funding_usd: float
    net_pnl_usd: float

    @property
    def residual_usd(self) -> float:
        return self.price_usd - self.slippage_usd - self.fees_usd - self.funding_usd - self.net_pnl_usd

    @property
    def ties(self) -> bool:
        return abs(self.residual_usd) < CENT

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "residual_usd": self.residual_usd, "ties_to_the_cent": self.ties}


def cost_split(run: RunArtifacts) -> CostSplit:
    """The split of a set run, rebuilt from its fills, funding events and per-bar closes (the registered
    decomposition, which raises when its sums do not tie to ``metrics.json`` to the cent)."""
    d = decompose(run)
    slippage = math.fsum(f.slippage_usd for f in run.fills)
    split = CostSplit(
        price_usd=d.total.price_pnl_usd + slippage,
        slippage_usd=slippage,
        fees_usd=d.total.fees_usd,
        funding_usd=-d.total.funding_usd,
        net_pnl_usd=float(str(run.metrics["net_pnl_usd"])),
    )
    if not split.ties:
        raise EvaluationError(f"{run.trial_id}: the cost split leaves {split.residual_usd:.4f} USD unexplained")
    return split


@dataclass(frozen=True, slots=True)
class BarCosts:
    """Per decision bar, in USD: the net result and the fees, slippage and funding booked by that close."""

    net: FloatArray
    fees: FloatArray
    slippage: FloatArray
    funding: FloatArray

    @property
    def price(self) -> FloatArray:
        return self.net + self.fees + self.slippage + self.funding


def bar_costs(run: RunArtifacts) -> BarCosts:
    """The increments of ``equity.csv``'s cumulative columns (a fill's slippage is booked at the first close at or
    after it, as :attr:`~cts.analytics.artifacts.RunArtifacts.slippage_cum` places it)."""

    def increments(cumulative: FloatArray) -> FloatArray:
        return np.diff(cumulative, prepend=0.0)

    return BarCosts(
        net=pnl_series(run.equity, run.initial_equity_usd),
        fees=increments(run.fees_cum),
        slippage=increments(run.slippage_cum),
        funding=increments(run.funding_cum),
    )


# --------------------------------------------------------------------------------------
# breakdown by a label per close (calendar year, market regime)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LabelCell:
    label: str
    bars: int
    share_of_bars: float
    total_return: float
    annualized_mean_return: float  # mean period return × periods
    sharpe: float
    net_pnl_usd: float
    price_usd: float
    slippage_usd: float
    fees_usd: float
    funding_usd: float

    def to_dict(self) -> dict[str, object]:
        out = _finite(asdict(self))
        assert isinstance(out, dict)
        return out


def by_label(
    labels: Sequence[str],
    returns: FloatArray,
    costs: BarCosts | None = None,
    *,
    additive: bool,
    periods: int = PERIODS_PER_YEAR,
) -> list[LabelCell]:
    """One cell per label, sorted by label. A cell's Sharpe is of the concatenated returns of its bars, as
    :func:`cts.analytics.stratified.stratify_series` computes it; the USD columns are 0 without ``costs``."""
    r = np.asarray(returns, dtype=np.float64)
    n = int(r.shape[0])
    if len(labels) != n:
        raise EvaluationError(f"{len(labels)} labels for {n} returns")
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(labels):
        groups.setdefault(label, []).append(i)
    cells: list[LabelCell] = []
    for label in sorted(groups):
        index = np.array(groups[label], dtype=np.int64)
        cell = r[index]

        def usd(column: FloatArray | None, at: NDArray[np.int64] = index) -> float:
            return 0.0 if column is None else float(np.sum(column[at]))

        cells.append(
            LabelCell(
                label=label,
                bars=int(index.shape[0]),
                share_of_bars=float(index.shape[0] / n),
                total_return=total_return(cell, additive=additive),
                annualized_mean_return=float(np.mean(cell)) * periods,
                sharpe=annualized_sharpe(cell, periods),
                net_pnl_usd=usd(None if costs is None else costs.net),
                price_usd=usd(None if costs is None else costs.price),
                slippage_usd=usd(None if costs is None else costs.slippage),
                fees_usd=usd(None if costs is None else costs.fees),
                funding_usd=usd(None if costs is None else costs.funding),
            )
        )
    return cells


def labels_in_force(
    reference_times: Sequence[int] | IntArray,
    reference_labels: Sequence[str],
    close_times: Sequence[int] | IntArray,
    *,
    unknown: str = UNKNOWN_REGIME,
) -> list[str]:
    """For every close, the reference's label known at its last close **before** that close (the label in force
    while the bar was traded). A close with no earlier reference close takes the reference's own label at that
    close, as the first bar does in :func:`cts.analytics.regimes.market_regime_labels`, and ``unknown`` without one.
    """
    ref = np.asarray(reference_times, dtype=np.int64)
    if ref.shape[0] != len(reference_labels):
        raise EvaluationError(f"{len(reference_labels)} reference labels for {ref.shape[0]} reference closes")
    if ref.shape[0] > 1 and bool(np.any(np.diff(ref) <= 0)):
        raise EvaluationError("the reference closes are not strictly increasing")
    times = np.asarray(close_times, dtype=np.int64)
    before = np.searchsorted(ref, times, side="left") - 1
    own = dict(zip(ref.tolist(), reference_labels, strict=True))
    return [
        reference_labels[int(i)] if i >= 0 else own.get(int(t), unknown)
        for i, t in zip(before.tolist(), times.tolist(), strict=True)
    ]


def reference_regime(run: RunArtifacts, symbol: str) -> tuple[IntArray, list[str]]:
    """The closes of ``symbol`` in ``run`` and its regime label at each (the reference of :func:`labels_in_force`)."""
    rows = run.per_bar_by_symbol().get(symbol)
    if not rows:
        raise EvaluationError(f"{run.trial_id}: no per-bar row of {symbol}")
    return np.array([r.close_time_ms for r in rows], dtype=np.int64), [r.regime for r in rows]


# --------------------------------------------------------------------------------------
# exposure of a book
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BookExposure:
    """Per close of the run: ``gross`` is ``Σ |quantity × close|`` and ``net`` its signed sum, both over the capital
    base (the equity at that close, or the unit notional)."""

    closes: int
    closes_with_a_position: int
    exposure_fraction: float
    gross_mean: float
    gross_max: float
    net_mean: float
    long_names_mean: float
    short_names_mean: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def book_exposure(run: RunArtifacts, *, unit_usd: float | None = None) -> BookExposure:
    """The exposure of ``run`` close by close; ``unit_usd`` makes the unit notional the capital base."""
    n = run.bars
    if n == 0:
        return BookExposure(0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    position = {int(t): i for i, t in enumerate(run.close_times.tolist())}
    gross = np.zeros(n, dtype=np.float64)
    net = np.zeros(n, dtype=np.float64)
    longs = np.zeros(n, dtype=np.float64)
    shorts = np.zeros(n, dtype=np.float64)
    for row in run.per_bar:
        q = row.position_quantity
        if q == 0.0:
            continue
        i = position[row.close_time_ms]
        notional = q * row.close_usd
        gross[i] += abs(notional)
        net[i] += notional
        if q > 0.0:
            longs[i] += 1.0
        else:
            shorts[i] += 1.0
    base = np.full(n, unit_usd, dtype=np.float64) if unit_usd is not None else run.equity
    held = (longs + shorts) > 0.0
    usable = base > 0.0
    gross_fraction = np.where(usable, gross / np.where(usable, base, 1.0), 0.0)
    net_fraction = np.where(usable, net / np.where(usable, base, 1.0), 0.0)
    return BookExposure(
        closes=n,
        closes_with_a_position=int(np.sum(held)),
        exposure_fraction=float(np.mean(held)),
        gross_mean=float(np.mean(gross_fraction)),
        gross_max=float(np.max(gross_fraction)),
        net_mean=float(np.mean(net_fraction)),
        long_names_mean=float(np.mean(longs)),
        short_names_mean=float(np.mean(shorts)),
    )


# --------------------------------------------------------------------------------------
# the risk engine's actions
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RiskEvent:
    ts_ms: int
    kind: str  # one of RISK_KINDS
    value: float | None  # the drawdown, the day's loss or the volatility multiple the reason carries
    flatten_all: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _kind_of(reason: str) -> tuple[str, float | None] | None:
    for kind in RISK_KINDS:
        if reason == kind or reason.startswith(kind + ":"):
            text = reason.partition(":")[2]
            try:
                return kind, float(text) if text else None
            except ValueError:
                return kind, None
    return None


def risk_events(run_dir: Path) -> list[RiskEvent]:
    """The ``risk_action`` lines of ``audit.jsonl`` (plain or gzipped) as one event per reason, in file order."""
    path = run_dir / "audit.jsonl"
    if not artifact_file_exists(path):
        return []
    events: list[RiskEvent] = []
    with open_artifact_text(path) as fh:
        for line in fh:
            if '"risk_action"' not in line:
                continue
            record = json.loads(line)
            if record.get("kind") != "risk_action":
                continue
            for reason in record.get("reasons", ()):
                parsed = _kind_of(str(reason))
                if parsed is not None:
                    kind, value = parsed
                    events.append(RiskEvent(int(record["ts_ms"]), kind, value, bool(record.get("flatten_all", False))))
    return events


@dataclass(frozen=True, slots=True)
class RiskTimeline:
    halts: int
    stops: int
    resumes: int
    daily_loss_flattens: int
    halt_times_ms: tuple[int, ...]
    stop_times_ms: tuple[int, ...]
    resume_times_ms: tuple[int, ...]
    daily_loss_times_ms: tuple[int, ...]
    halted_closes: int  # closes after a halt or a stop and before the resume (the triggering close not counted)
    halted_share: float
    daily_loss_blocked_closes: int  # closes after a daily-loss breach, to the end of its UTC day
    daily_loss_blocked_share: float
    abnormal_volatility_closes: int
    abnormal_volatility_share: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def risk_timeline(events: Sequence[RiskEvent], close_times: Sequence[int] | IntArray) -> RiskTimeline:
    """What the engine did over the window's closes. The engine halts at a close for the closes after it; a
    permanent halt and a stop last to the end of the window, a halt with a cooldown to its resume; a daily-loss
    breach blocks new exposure for the rest of its UTC day."""
    times = np.asarray(close_times, dtype=np.int64).tolist()
    n = len(times)
    at: dict[int, list[RiskEvent]] = {}
    for event in events:
        at.setdefault(event.ts_ms, []).append(event)
    halted = stopped = False
    blocked_day: str | None = None
    halted_closes = blocked_closes = volatile_closes = 0
    for t in times:
        if halted or stopped:
            halted_closes += 1
        if blocked_day is not None and day_of(t) == blocked_day:
            blocked_closes += 1
        elif blocked_day is not None:
            blocked_day = None
        kinds = {e.kind for e in at.get(t, ())}
        if RESUME in kinds:
            halted = False
        if HALT in kinds:
            halted = True
        if STOP in kinds:
            stopped = True
        if DAILY_LOSS in kinds:
            blocked_day = day_of(t)
        if ABNORMAL_VOLATILITY in kinds:
            volatile_closes += 1

    def times_of(kind: str) -> tuple[int, ...]:
        return tuple(e.ts_ms for e in events if e.kind == kind)

    return RiskTimeline(
        halts=len(times_of(HALT)),
        stops=len(times_of(STOP)),
        resumes=len(times_of(RESUME)),
        daily_loss_flattens=len(times_of(DAILY_LOSS)),
        halt_times_ms=times_of(HALT),
        stop_times_ms=times_of(STOP),
        resume_times_ms=times_of(RESUME),
        daily_loss_times_ms=times_of(DAILY_LOSS),
        halted_closes=halted_closes,
        halted_share=halted_closes / n if n else 0.0,
        daily_loss_blocked_closes=blocked_closes,
        daily_loss_blocked_share=blocked_closes / n if n else 0.0,
        abnormal_volatility_closes=volatile_closes,
        abnormal_volatility_share=volatile_closes / n if n else 0.0,
    )


# --------------------------------------------------------------------------------------
# pooled series and intervals
# --------------------------------------------------------------------------------------


def pooled_returns(series: Mapping[str, tuple[IntArray, FloatArray]]) -> tuple[IntArray, FloatArray]:
    """The equal-weight mean of several return series hour by hour, on the union of their closes. A series without a
    bar at a close contributes 0 to it (its unit is idle and what it earned is booked at its next bar) and still
    counts in the divisor, so the pooled series is the result of holding every unit throughout."""
    if not series:
        raise EvaluationError("no series to pool")
    for name, (times, returns) in series.items():
        if times.shape[0] != returns.shape[0]:
            raise EvaluationError(f"{name}: {times.shape[0]} closes for {returns.shape[0]} returns")
    union = np.unique(np.concatenate([times for times, _ in series.values()]))
    total = np.zeros(union.shape[0], dtype=np.float64)
    for times, returns in series.values():
        np.add.at(total, np.searchsorted(union, times), returns)
    return union, total / len(series)


def aligned(times: IntArray, returns: FloatArray, onto: IntArray) -> FloatArray:
    """``returns`` on the closes ``onto`` (a superset of ``times``), 0 where the series has no bar."""
    out = np.zeros(onto.shape[0], dtype=np.float64)
    index = np.searchsorted(onto, times)
    if bool(np.any(index >= onto.shape[0])) or bool(np.any(onto[index] != times)):
        raise EvaluationError("the series has a close the target closes lack")
    out[index] = returns
    return out


def bootstrap_summary(
    returns: FloatArray,
    pnl_usd: FloatArray,
    capital_usd: float,
    *,
    periods: int = PERIODS_PER_YEAR,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
) -> dict[str, object] | None:
    """Section 8.4: the stationary-bootstrap intervals of the Sharpe ratio and of the annualised mean return, and the
    distribution of the maximum drawdown of resampled hourly PnL (USD and as a fraction of ``capital_usd``).
    ``None`` for a series the bootstrap refuses (fewer than ten returns)."""
    try:
        sharpe = sharpe_ci(returns, periods=periods, reps=reps, seed=seed)
        mean = bootstrap_ci(
            "annualized_mean_return", lambda r: float(np.mean(r)) * periods, returns, reps=reps, seed=seed
        )
        drawdown = max_drawdown_distribution(pnl_usd, capital_usd, reps=reps, seed=seed)
    except BootstrapError:
        return None
    return {
        "sharpe": sharpe.to_dict(),
        "annualized_mean_return": mean.to_dict(),
        "max_drawdown": drawdown.to_dict(),
    }


# --------------------------------------------------------------------------------------
# one run
# --------------------------------------------------------------------------------------


def excess_breakdown(fills: Sequence[FillRecord], excess: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """The records of ``rejected_excess.jsonl`` split by what their order was. An **exit** above the participation
    cap fills in full and is logged as if part of it had been rejected (``docs/e71/defects/README.md`` S1): those
    records say nothing about capacity, and the notional they report as rejected was filled."""
    reduce_only = {f.client_order_id: f.reduce_only for f in fills}
    exits = [e for e in excess if reduce_only.get(str(e.get("client_order_id")), False)]
    return {
        "records": len(excess),
        "exits_filled_in_full": len(exits),
        "entries_cut": len(excess) - len(exits),
        "notional_logged_as_rejected_on_exits_usd": math.fsum(float(str(e["rejected_notional_usd"])) for e in exits),
    }


def _excess_records(run_dir: Path) -> list[dict[str, object]]:
    path = run_dir / "rejected_excess.jsonl"
    return read_jsonl(path) if artifact_file_exists(path) else []


def run_returns(run: RunArtifacts, *, unit_usd: float | None = None) -> FloatArray:
    """The run's hourly series of section 8.1: unit-notional returns when ``unit_usd`` is given, else equity returns."""
    if run.bars == 0:
        return np.zeros(0, dtype=np.float64)
    if unit_usd is not None:
        return unit_notional_returns(run.equity, run.initial_equity_usd, unit_usd)
    return hourly_returns(run.equity, run.initial_equity_usd)


def evaluate_run(
    run: RunArtifacts,
    *,
    unit_usd: float | None = None,
    regime: tuple[IntArray, Sequence[str]] | None = None,
    bootstrap: bool = True,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    periods: int = PERIODS_PER_YEAR,
) -> dict[str, object]:
    """Everything section 8 reports for one set run, as a JSON-ready mapping.

    ``unit_usd`` selects the unit-notional series (a signal-level per-coin run) and makes the unit the capital base
    of the turnover, the exposure and the cost fractions; without it the capital base is the initial equity.
    ``regime`` is the reference symbol's closes and labels (:func:`reference_regime`); without it the run's own
    reference rows are used when it holds them, and the regime table is left out otherwise.
    """
    additive = unit_usd is not None
    capital = unit_usd if unit_usd is not None else run.initial_equity_usd
    returns = run_returns(run, unit_usd=unit_usd)
    times = run.close_times
    n = run.bars
    stats = series_stats(returns, times, additive=additive, periods=periods)
    split = cost_split(run)
    costs = bar_costs(run)
    traded = math.fsum(f.notional_usd for f in run.fills)
    timeline = risk_timeline(risk_events(run.path), times)
    out: dict[str, object] = {
        "trial_id": run.trial_id,
        "series": stats.to_dict(),
        "capital_base_usd": capital,
        "initial_equity_usd": run.initial_equity_usd,
        "net_pnl_usd": split.net_pnl_usd,
        "net_return": split.net_pnl_usd / capital,
        "first_close_time_ms": int(times[0]) if n else None,
        "last_close_time_ms": int(times[-1]) if n else None,
        "cost_split_usd": split.to_dict(),
        "cost_split_of_capital": {
            "price": split.price_usd / capital,
            "slippage": split.slippage_usd / capital,
            "fees": split.fees_usd / capital,
            "funding": split.funding_usd / capital,
        },
        "traded_notional_usd": traded,
        "turnover_per_year": (traded / capital) * (periods / n) if n else 0.0,
        "exposure": book_exposure(run, unit_usd=unit_usd).to_dict(),
        "by_year": [c.to_dict() for c in by_label(period_labels(times, "year"), returns, costs, additive=additive)],
        "risk": timeline.to_dict(),
        "excess": excess_breakdown(run.fills, _excess_records(run.path)),
        "counts": {
            key: run.metrics.get(key)
            for key in (
                "fills",
                "closed_trades",
                "decisions",
                "rejected_decisions",
                "rejection_reasons",
                "risk_flatten_decisions",
                "risk_reduce_decisions",
                "approved_reductions",
                "rejected_excess",
                "slippage_clamped_fills",
                "liquidations",
                "forced_closes",
                "mark_missing",
                "halted",
                "stopped",
                "halts",
                "resumes",
                "status",
            )
        },
    }
    if regime is None and "BTCUSDT" in run.symbols:
        regime = reference_regime(run, "BTCUSDT")
    if regime is not None:
        labels = labels_in_force(regime[0], regime[1], times)
        out["by_regime"] = [c.to_dict() for c in by_label(labels, returns, costs, additive=additive)]
    if bootstrap:
        out["bootstrap"] = bootstrap_summary(returns, costs.net, capital, periods=periods, reps=reps, seed=seed)
    return json_ready(out)


def json_ready(obj: Mapping[str, object]) -> dict[str, object]:
    """``obj`` as ``json.loads(json.dumps(obj, sort_keys=True))`` returns it (tuples as lists, keys in order), with a
    non-finite float as its text, so that a freshly computed mapping and one read back from a file are the same."""
    out = json.loads(json.dumps(_finite(dict(obj)), sort_keys=True, allow_nan=False))
    assert isinstance(out, dict)
    return out


def _finite(obj: object) -> object:
    """JSON cannot carry inf or nan: render them as strings (as :mod:`cts.analytics.metrics` does)."""
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_finite(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    return obj


__all__ = [
    "ABNORMAL_VOLATILITY",
    "DAILY_LOSS",
    "EQUITY",
    "HALT",
    "RESUME",
    "STOP",
    "UNIT_NOTIONAL",
    "UNKNOWN_REGIME",
    "BarCosts",
    "BookExposure",
    "CostSplit",
    "DrawdownSpan",
    "EvaluationError",
    "LabelCell",
    "PeriodReturn",
    "RiskEvent",
    "RiskTimeline",
    "SeriesStats",
    "aligned",
    "annualized_volatility",
    "bar_costs",
    "book_exposure",
    "bootstrap_summary",
    "by_label",
    "cost_split",
    "drawdown_span",
    "evaluate_run",
    "excess_breakdown",
    "json_ready",
    "labels_in_force",
    "period_label",
    "period_labels",
    "period_returns",
    "pooled_returns",
    "reference_regime",
    "risk_events",
    "risk_timeline",
    "run_returns",
    "series_stats",
    "total_return",
    "unit_notional_returns",
    "wealth_path",
    "worst_period",
]
