"""Regime labels and slices for the H3 analytics (task E-46; HYPOTHESIS_H3.md §4, §8; BACKTEST_PROTOCOL.md §6).

Three label families, each produced as a causal series aligned with a run's equity closes and then stratified
(:func:`cts.analytics.stratified.stratify_series`):

* **market regime** (§4.1): the E-12b label of the reference symbol (``BTCUSDT``) read from the run's own
  ``per_bar.csv``; for a symbol set the label **in force at the previous close of the reference symbol** is the
  portfolio's regime for the bar (the first bar uses its own label; a close at which the reference has no bar
  carries the last label known), as :mod:`cts.analytics.stratified` does for a single symbol. T8's first family
  and E5's first rule; ``UNKNOWN`` excluded.
* **funding regime** (§4.2): at every decision the universe median ``m_d`` of the per-day signal over the day's
  ranked names (the decision record's ``signal_per_day``); ``HIGH_FUNDING`` when ``m_d`` is above the median of
  ``m`` over the trailing calendar days ``(d − 365, d − 1]`` — the interval as the document writes it, which holds
  the 364 days ``d − 364 … d − 1`` (its phrase "the trailing 365 calendar days" differs by one day; recorded for the
  freeze in docs/BACKTEST_PROTOCOL.md §10.7) — ``LOW_FUNDING`` otherwise, ``UNKNOWN`` while fewer than 250 daily
  observations exist in that window (``regime.funding_regime`` of §8.1). The label of decision ``d``
  is in force for the bars from ``d``'s fills to the next decision, i.e. every close after ``d``'s decision close up
  to and including the next decision close. Computed from ``allocations.jsonl``, whose warm-up decisions
  (``in_window = false``) supply the trailing year; a decision without ranked names (a baseline, a thin day) is not
  an observation. T8's second family and E5's second rule.
* **calendar years** (§4.3): the net PnL and the net Sharpe of the window per calendar year of the closes (E5's
  third rule, ``e5_min_positive_calendar_years``; T12's windows).

Nothing here reads anything but the run's artifacts; the thresholds and counts come from the document's §8.1.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Final

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.stratified import Stratification, stratify_series
from cts.core.time import MS_PER_DAY, ms_to_datetime
from cts.features.regime import Regime

HIGH_FUNDING: Final[str] = "HIGH_FUNDING"
LOW_FUNDING: Final[str] = "LOW_FUNDING"
UNKNOWN: Final[str] = Regime.UNKNOWN.value
FUNDING_LABELS: Final[tuple[str, str]] = (HIGH_FUNDING, LOW_FUNDING)
DEFAULT_TRAILING_DAYS: Final[int] = 365
DEFAULT_MIN_OBSERVATIONS: Final[int] = 250
DEFAULT_REFERENCE_SYMBOL: Final[str] = "BTCUSDT"
MARKET_REGIME_DIMENSION: Final[str] = "market_regime"
FUNDING_REGIME_DIMENSION: Final[str] = "funding_regime"
CALENDAR_YEAR_DIMENSION: Final[str] = "calendar_year"


# --------------------------------------------------------------------------------------
# market regime (§4.1)
# --------------------------------------------------------------------------------------


def market_regime_labels(run: RunArtifacts, *, reference_symbol: str = DEFAULT_REFERENCE_SYMBOL) -> list[str]:
    """The market-regime label **in force** at each close of ``run`` (aligned with ``run.close_times``).

    A single-symbol run uses its own column; a set run the reference symbol's. The label in force at close ``t`` is
    the label known at the previous close (the first close uses its own); a close without a reference bar carries the
    last known label forward.
    """
    symbol = reference_symbol if run.is_symbol_set else (run.symbols[0] if run.symbols else reference_symbol)
    at_close: dict[int, str] = {r.close_time_ms: r.regime for r in run.per_bar if r.symbol == symbol}
    out: list[str] = []
    previous: str | None = None
    for t in run.close_times.tolist():
        own = at_close.get(int(t))
        in_force = own if previous is None else previous
        out.append(in_force if in_force is not None else UNKNOWN)
        if own is not None:
            previous = own
    return out


def market_regime_stratification(
    run: RunArtifacts, *, reference_symbol: str = DEFAULT_REFERENCE_SYMBOL, periods: int = 8_760
) -> Stratification:
    return stratify_series(
        run.equity,
        run.initial_equity_usd,
        market_regime_labels(run, reference_symbol=reference_symbol),
        MARKET_REGIME_DIMENSION,
        periods=periods,
    )


# --------------------------------------------------------------------------------------
# funding regime (§4.2)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FundingRegimeDecision:
    day_start_ms: int
    decision_time_ms: int
    in_window: bool
    universe_median_signal_per_day: float | None  # m_d; None when no name was ranked (not an observation)
    trailing_observations: int
    trailing_median: float | None
    label: str  # HIGH_FUNDING | LOW_FUNDING | UNKNOWN

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class FundingRegime:
    decisions: tuple[FundingRegimeDecision, ...]
    trailing_days: int
    min_observations: int
    labels_in_force: tuple[str, ...]  # one per close of the run

    @property
    def in_window(self) -> tuple[FundingRegimeDecision, ...]:
        return tuple(d for d in self.decisions if d.in_window)

    def counts(self) -> dict[str, int]:
        out = {HIGH_FUNDING: 0, LOW_FUNDING: 0, UNKNOWN: 0}
        for d in self.in_window:
            out[d.label] += 1
        return out

    def to_dict(self) -> dict[str, object]:
        return {
            "trailing_days": self.trailing_days,
            "min_observations": self.min_observations,
            "decisions": [d.to_dict() for d in self.decisions],
            "in_window_counts": self.counts(),
            "bars_in_force": {k: self.labels_in_force.count(k) for k in (HIGH_FUNDING, LOW_FUNDING, UNKNOWN)},
        }


def _median(values: Sequence[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def _signal_median(record: Mapping[str, object]) -> float | None:
    signals = record.get("signal_per_day")
    if not isinstance(signals, Mapping) or not signals:
        return None
    values: list[float] = []
    for v in signals.values():
        try:
            x = float(str(v))
        except ValueError:
            continue
        if math.isfinite(x):
            values.append(x)
    return _median(values) if values else None


def funding_regime(
    run: RunArtifacts,
    *,
    trailing_days: int = DEFAULT_TRAILING_DAYS,
    min_observations: int = DEFAULT_MIN_OBSERVATIONS,
) -> FundingRegime:
    """§4.2 on the run's decision records (warm-up included), causal: ``d`` sees the days ``(d − 365, d − 1]``."""
    records = sorted(
        (a for a in run.allocations if isinstance(a.get("decision_time_ms"), int)),
        key=lambda a: int(str(a["decision_time_ms"])),
    )
    history: list[tuple[int, float]] = []  # (day index, m_d) of the observations so far
    decisions: list[FundingRegimeDecision] = []
    for a in records:
        t = int(str(a["decision_time_ms"]))
        day_start = a.get("day_start_ms")
        day_ms = int(str(day_start)) if isinstance(day_start, int) else (t // MS_PER_DAY) * MS_PER_DAY
        day = day_ms // MS_PER_DAY
        m_d = _signal_median(a)
        window = [m for d, m in history if day - trailing_days < d <= day - 1]
        trailing = _median(window) if window else None
        if m_d is None or len(window) < min_observations or trailing is None:
            label = UNKNOWN
        else:
            label = HIGH_FUNDING if m_d > trailing else LOW_FUNDING
        decisions.append(FundingRegimeDecision(day_ms, t, bool(a.get("in_window")), m_d, len(window), trailing, label))
        if m_d is not None:
            history.append((day, m_d))
    # the label of decision d is in force from d's fills (the bar after its close) to the next decision close
    labels: list[str] = []
    i = 0
    current = UNKNOWN
    for t in run.close_times.tolist():
        while i < len(decisions) and decisions[i].decision_time_ms < int(t):
            current = decisions[i].label
            i += 1
        labels.append(current)
    return FundingRegime(tuple(decisions), trailing_days, min_observations, tuple(labels))


def funding_regime_stratification(run: RunArtifacts, regime: FundingRegime, *, periods: int = 8_760) -> Stratification:
    return stratify_series(
        run.equity, run.initial_equity_usd, list(regime.labels_in_force), FUNDING_REGIME_DIMENSION, periods=periods
    )


# --------------------------------------------------------------------------------------
# calendar years (§4.3)
# --------------------------------------------------------------------------------------


def calendar_year_labels(run: RunArtifacts) -> list[str]:
    return [str(ms_to_datetime(int(t)).year) for t in run.close_times.tolist()]


def calendar_year_stratification(run: RunArtifacts, *, periods: int = 8_760) -> Stratification:
    return stratify_series(
        run.equity, run.initial_equity_usd, calendar_year_labels(run), CALENDAR_YEAR_DIMENSION, periods=periods
    )


@dataclass(frozen=True, slots=True)
class CalendarYears:
    net_pnl_by_year: dict[str, float]
    sharpe_by_year: dict[str, float]
    bars_by_year: dict[str, int]
    positive_years: int
    years: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def calendar_years(run: RunArtifacts, *, periods: int = 8_760) -> CalendarYears:
    """§4.3: net PnL and net Sharpe per calendar year of the window, and the number of positive years (E5)."""
    strat = calendar_year_stratification(run, periods=periods)
    pnl = {s.key: s.pnl_usd for s in strat.strata}
    return CalendarYears(
        net_pnl_by_year=pnl,
        sharpe_by_year={s.key: s.sharpe for s in strat.strata},
        bars_by_year={s.key: s.bars for s in strat.strata},
        positive_years=sum(1 for v in pnl.values() if v > 0.0),
        years=len(pnl),
    )


__all__ = [
    "CALENDAR_YEAR_DIMENSION",
    "DEFAULT_MIN_OBSERVATIONS",
    "DEFAULT_REFERENCE_SYMBOL",
    "DEFAULT_TRAILING_DAYS",
    "FUNDING_LABELS",
    "FUNDING_REGIME_DIMENSION",
    "HIGH_FUNDING",
    "LOW_FUNDING",
    "MARKET_REGIME_DIMENSION",
    "UNKNOWN",
    "CalendarYears",
    "FundingRegime",
    "FundingRegimeDecision",
    "calendar_year_labels",
    "calendar_year_stratification",
    "calendar_years",
    "funding_regime",
    "funding_regime_stratification",
    "market_regime_labels",
    "market_regime_stratification",
]
