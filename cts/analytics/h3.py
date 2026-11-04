"""One run's complete H3 analysis (task E-46): every registered output of docs/HYPOTHESIS_H3.md §8 in one object.

:func:`analyze_h3_run` bundles, for one symbol-set run, what the H3 campaign (:mod:`cts.research.campaign_h3`), the
gate inputs and the calibration evidence read: the decomposition and its tie-out, the concentration statistics, the
delisting sensitivity, the closed symbol-trades and the full-book decision days of §1.5, the expectancy as a ratio
of sums, the funding regime, the market regime of the reference symbol, the calendar years, the T9 readings and the
market beta. Everything is computed from the artifacts; nothing reads the registry or the data store.

**Series conventions.** The Sharpe ratios and their bootstrap intervals use the protocol's hourly returns
``r_t = E_t / E_{t−1} − 1`` with ``E_0`` the initial equity (docs/BACKTEST_PROTOCOL.md §6, as H1). The T9 readings use
the outcomes **between consecutive closes of the window** — ``np.diff(equity)`` and ``np.diff(equity) / equity[:-1]``
— exactly as the calibration reference (``analyze_run.py`` (9)) did when the document's burn-in values were made: the
outcome from the initial equity to the first close is identically zero for an H3 run (the warm-up trades nothing, the
first fills are at the next open), and the stationary bootstrap's draws depend on the length of the series, so the
burn-in percentages of §8 reproduce only on that series. Recorded for the freeze in docs/BACKTEST_PROTOCOL.md §10.7.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.decomposition import (
    Concentration,
    Decomposition,
    DelistingSensitivity,
    FullBookDays,
    MarketBeta,
    closed_symbol_trades,
    concentration,
    decompose,
    delisting_sensitivity,
    expectancy_ratio_of_sums,
    full_book_decision_days,
    market_beta,
    symbol_trades,
)
from cts.analytics.metrics import PERIODS_PER_YEAR, Trade, max_drawdown
from cts.analytics.regimes import (
    DEFAULT_MIN_OBSERVATIONS,
    DEFAULT_REFERENCE_SYMBOL,
    DEFAULT_TRAILING_DAYS,
    CalendarYears,
    FundingRegime,
    calendar_years,
    funding_regime,
    funding_regime_stratification,
    market_regime_stratification,
)
from cts.analytics.run_analysis import RunAnalysis, analyze_run
from cts.analytics.stratified import Stratification
from cts.backtest.result import artifact_file_exists, read_jsonl
from cts.data.symbol_registry import SymbolRegistry
from cts.validation.bootstrap import (
    DEFAULT_REPS,
    DEFAULT_SEED,
    T9_BLOCK_LENGTH,
    BootstrapError,
    DrawdownReadings,
    max_drawdown_readings,
)


def envelope_summary(run: RunArtifacts) -> dict[str, object]:
    """§8 "Other registered outputs": `capacity_limited` with the clipped notional and its share of the traded notional
    (§3.5), the net-drift and BTC-equivalent exposure maxima of §7.3–§7.4 with the number of decisions at which each
    limit acted, the dust skips and their total (§3.4), the halts, resumes and stops (§7.1) — from ``metrics.json``,
    ``allocations.jsonl`` and ``rejected_excess.jsonl`` (the per-decision series themselves stay in the records)."""
    m = run.metrics
    excess_path = run.path / "rejected_excess.jsonl"
    excess = read_jsonl(excess_path) if artifact_file_exists(excess_path) else []
    clipped = math.fsum(float(str(e.get("rejected_notional_usd", 0) or 0)) for e in excess)
    traded = float(str(m.get("traded_notional_usd", 0) or 0))
    skips: list[Mapping[str, object]] = []
    for a in run.allocations:
        skipped = a.get("skipped")
        if a.get("in_window") and isinstance(skipped, list):
            skips.extend(sk for sk in skipped if isinstance(sk, Mapping))
    dust = math.fsum(float(str(sk.get("notional_usd", 0) or 0)) for sk in skips)
    allocation = m.get("allocation") if isinstance(m.get("allocation"), Mapping) else {}
    assert isinstance(allocation, Mapping)
    series = {
        "net_drift": [a.get("net_drift") for a in run.allocations if a.get("in_window")],
        "beta_exposure": [a.get("beta_exposure") for a in run.allocations if a.get("in_window")],
    }
    drift_fractions = [
        float(str(x["drift_after_usd"])) / float(str(a["equity_usd"]))
        for a, x in zip([a for a in run.allocations if a.get("in_window")], series["net_drift"], strict=True)
        if isinstance(x, Mapping) and x.get("drift_after_usd") is not None and float(str(a.get("equity_usd", 0) or 0))
    ]
    btc_fractions = [
        float(str(x["btc_equivalent_usd"])) / float(str(a["equity_usd"]))
        for a, x in zip([a for a in run.allocations if a.get("in_window")], series["beta_exposure"], strict=True)
        if isinstance(x, Mapping)
        and x.get("btc_equivalent_usd") is not None
        and float(str(a.get("equity_usd", 0) or 0))
    ]
    return {
        "capacity_limited": bool(m.get("capacity_limited", False)),
        "participation_cap_clips": len(excess),
        "clipped_notional_usd": clipped,
        "clipped_share_of_traded": clipped / traded if traded else None,
        "net_drift_fraction_max": _number(m.get("net_drift_fraction_max"))
        or (max(map(abs, drift_fractions)) if drift_fractions else None),
        "net_drift_breaches": _number(m.get("net_drift_breaches")),
        "net_drift_trims": _number(m.get("net_drift_trims")),
        "btc_equivalent_fraction_max": _number(m.get("btc_equivalent_fraction_max"))
        or (max(map(abs, btc_fractions)) if btc_fractions else None),
        "beta_breaches": _number(m.get("beta_breaches")),
        "beta_scale_downs": _number(m.get("beta_scale_downs")),
        "decisions_with_net_drift_record": sum(1 for x in series["net_drift"] if isinstance(x, Mapping)),
        "decisions_with_beta_record": sum(1 for x in series["beta_exposure"] if isinstance(x, Mapping)),
        "dust_skips": len(skips),
        "dust_skipped_notional_usd": dust,
        "skipped_below_min_notional": _number(allocation.get("skipped_below_min_notional")),
        "halts": _number(m.get("halts")),
        "resumes": _number(m.get("resumes")),
        "stopped": bool(m.get("stopped", False)),
        "delisting_window_entries": _number(m.get("delisting_window_entries")),
        "delisting_window_closes": _number(m.get("delisting_window_closes")),
    }


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value))
    except ValueError:
        return None


def t9_series(run: RunArtifacts) -> tuple[FloatArray, FloatArray]:
    """``(returns, pnl_usd)`` between consecutive closes of the window (module docstring)."""
    eq = np.asarray(run.equity, dtype=np.float64)
    if eq.size < 2:
        return np.zeros(0), np.zeros(0)
    return np.diff(eq) / eq[:-1], np.diff(eq)


@dataclass(slots=True)
class H3RunAnalysis:
    analysis: RunAnalysis  # the E-19 analysis (metrics, Sharpe CI, strata); its strata hold the market regime
    decomposition: Decomposition
    concentration: Concentration
    delisting: DelistingSensitivity
    trades: dict[str, list[Trade]]
    closed_symbol_trades: int
    expectancy_ratio_of_sums: float | None
    full_book: FullBookDays
    funding_regime: FundingRegime
    funding_strata: Stratification
    market_strata: Stratification
    calendar: CalendarYears
    t9: DrawdownReadings | None
    beta: MarketBeta
    reference_symbol: str
    envelope: dict[str, object] = field(default_factory=dict)
    notes: dict[str, object] = field(default_factory=dict)

    @property
    def run(self) -> RunArtifacts:
        return self.analysis.run

    @property
    def trial_id(self) -> str:
        return self.analysis.trial_id

    @property
    def labels(self) -> tuple[str, ...]:
        """The pre-stated §8 labels that apply to this run (decomposition, concentration, delisting)."""
        return (*self.decomposition.labels, *self.concentration.labels, *self.delisting.labels)

    def to_dict(self) -> dict[str, object]:
        return {
            "trial_id": self.trial_id,
            "analysis": self.analysis.to_dict(),
            "decomposition": self.decomposition.to_dict(),
            "concentration": self.concentration.to_dict(),
            "delisting": self.delisting.to_dict(),
            "closed_symbol_trades": self.closed_symbol_trades,
            "expectancy_ratio_of_sums": self.expectancy_ratio_of_sums,
            "expectancy_mean_of_ratios": self.analysis.metrics.trades.expectancy_fraction_of_notional,
            "full_book": self.full_book.to_dict(),
            "funding_regime": self.funding_regime.to_dict(),
            "funding_strata": self.funding_strata.to_dict(),
            "market_strata": self.market_strata.to_dict(),
            "calendar_years": self.calendar.to_dict(),
            "t9": None if self.t9 is None else self.t9.to_dict(),
            "beta": self.beta.to_dict(),
            "reference_symbol": self.reference_symbol,
            "envelope": dict(self.envelope),
            "labels": list(self.labels),
            "notes": dict(self.notes),
        }


def analyze_h3_run(
    run: RunArtifacts,
    *,
    registry: SymbolRegistry | None = None,
    reference_symbol: str = DEFAULT_REFERENCE_SYMBOL,
    funding_trailing_days: int = DEFAULT_TRAILING_DAYS,
    funding_min_observations: int = DEFAULT_MIN_OBSERVATIONS,
    e9_share_level: float | None = None,
    periods: int = PERIODS_PER_YEAR,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    t9_block_length: int = T9_BLOCK_LENGTH,
    bootstrap: bool = True,
) -> H3RunAnalysis:
    analysis = analyze_run(run, periods=periods, reps=reps, seed=seed, bootstrap=bootstrap)
    d = decompose(run)
    c = concentration(d)
    s = delisting_sensitivity(run, d, registry=registry, share_level=e9_share_level)
    trades = symbol_trades(run)
    fr = funding_regime(run, trailing_days=funding_trailing_days, min_observations=funding_min_observations)
    t9: DrawdownReadings | None = None
    notes: dict[str, object] = {}
    if bootstrap and run.bars >= 11:
        returns, pnl = t9_series(run)
        dd = max_drawdown(run.equity, run.initial_equity_usd)
        try:
            t9 = max_drawdown_readings(
                returns,
                pnl,
                run.initial_equity_usd,
                observed_fraction=dd.max_drawdown_fraction,
                halts=int(str(run.metrics.get("halts", 0) or 0)),
                resumes=int(str(run.metrics.get("resumes", 0) or 0)),
                stops=1 if run.metrics.get("stopped") else 0,
                block_length=t9_block_length,
                reps=reps,
                seed=seed,
            )
        except BootstrapError as exc:
            notes["t9_skipped"] = str(exc)
    return H3RunAnalysis(
        analysis=analysis,
        decomposition=d,
        concentration=c,
        delisting=s,
        trades=trades,
        closed_symbol_trades=closed_symbol_trades(run),
        expectancy_ratio_of_sums=expectancy_ratio_of_sums([t for ts in trades.values() for t in ts]),
        full_book=full_book_decision_days(run),
        funding_regime=fr,
        funding_strata=funding_regime_stratification(run, fr, periods=periods),
        market_strata=market_regime_stratification(run, reference_symbol=reference_symbol, periods=periods),
        calendar=calendar_years(run, periods=periods),
        t9=t9,
        beta=market_beta(run, reference_symbol=reference_symbol),
        reference_symbol=reference_symbol,
        envelope=envelope_summary(run),
        notes=notes,
    )


def analyze_h3_path(path: str | Path, **kw: object) -> H3RunAnalysis:
    return analyze_h3_run(RunArtifacts.load(path), **kw)  # type: ignore[arg-type]


__all__ = ["H3RunAnalysis", "analyze_h3_path", "analyze_h3_run", "envelope_summary", "t9_series"]
