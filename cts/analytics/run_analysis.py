"""One run's complete statistical analysis (plan task E-19): metrics, intervals, strata, diagnostics.

:func:`analyze_run` bundles everything the tear sheet (E-19), the acceptance gate (E-20) and
the experiments (E-21) read for a single run; the deflated Sharpe ratio is not included because
it needs the registry's trial count and is attached by the experiment runner (E7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import (
    PERIODS_PER_YEAR,
    RunMetrics,
    Trade,
    compute_run_metrics,
    hourly_returns,
    pnl_series,
    trades_by_symbol,
    trades_from_fills,
)
from cts.analytics.regimes import market_regime_stratification
from cts.analytics.stratified import DIMENSIONS, Stratification, stratify
from cts.validation.bootstrap import (
    DEFAULT_REPS,
    DEFAULT_SEED,
    AutocorrelationDiagnostic,
    BootstrapCI,
    BootstrapError,
    DrawdownDistribution,
    autocorrelation_diagnostic,
    max_drawdown_distribution,
    sharpe_ci,
)


@dataclass(slots=True)
class RunAnalysis:
    run: RunArtifacts
    metrics: RunMetrics
    returns: FloatArray
    gross_returns: FloatArray
    pnl_usd: FloatArray
    trades: list[Trade]
    strata: dict[str, Stratification]
    sharpe_ci: BootstrapCI | None
    drawdown: DrawdownDistribution | None
    acf: AutocorrelationDiagnostic | None
    seed: int
    reps: int
    notes: dict[str, object] = field(default_factory=dict)

    @property
    def trial_id(self) -> str:
        return self.run.trial_id

    def to_dict(self) -> dict[str, object]:
        return {
            "trial_id": self.trial_id,
            "artifacts": str(self.run.path),
            "metrics": self.metrics.to_dict(),
            "sharpe_ci": None if self.sharpe_ci is None else self.sharpe_ci.to_dict(),
            "drawdown_bootstrap": None if self.drawdown is None else self.drawdown.to_dict(),
            "acf": None
            if self.acf is None
            else {"lag_1": self.acf.at(1), "lag_24": self.acf.at(24), "lag_168": self.acf.at(168)}
            if self.acf.observations > 168
            else None,
            "strata": {k: v.to_dict() for k, v in self.strata.items()},
            "closed_trades": sum(1 for t in self.trades if t.is_closed),
            "seed": self.seed,
            "reps": self.reps,
            "notes": dict(self.notes),
        }


def analyze_run(
    run: RunArtifacts,
    *,
    periods: int = PERIODS_PER_YEAR,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    bootstrap: bool = True,
) -> RunAnalysis:
    metrics = compute_run_metrics(run, periods=periods)
    returns = hourly_returns(run.equity, run.initial_equity_usd) if run.bars else np.zeros(0)
    gross = hourly_returns(run.gross_equity, run.initial_equity_usd) if run.bars else np.zeros(0)
    pnl = pnl_series(run.equity, run.initial_equity_usd) if run.bars else np.zeros(0)
    if run.is_symbol_set:
        # E-46: one trade reconstruction per symbol (HYPOTHESIS_H3.md §1.5); the strata of a set are the market
        # regime of the reference symbol (its label in force at the previous close) — the per-symbol-row dimensions
        # of a single-symbol run do not align with the portfolio's equity closes
        trades = [t for ts in trades_by_symbol(run.fills, run.funding).values() for t in ts]
        strata = {"regime": market_regime_stratification(run, periods=periods)}
    else:
        trades = trades_from_fills(run.fills, run.funding)
        strata = {d: stratify(run.per_bar, run.initial_equity_usd, d, periods=periods) for d in DIMENSIONS}
    ci: BootstrapCI | None = None
    dd: DrawdownDistribution | None = None
    acf: AutocorrelationDiagnostic | None = None
    notes: dict[str, object] = {}
    if bootstrap and run.bars:
        try:
            ci = sharpe_ci(returns, periods=periods, reps=reps, seed=seed)
            dd = max_drawdown_distribution(pnl, run.initial_equity_usd, reps=reps, seed=seed)
        except BootstrapError as exc:
            notes["bootstrap_skipped"] = str(exc)
        acf = autocorrelation_diagnostic(returns, max_lag=min(168, max(1, run.bars - 2)))
    return RunAnalysis(run, metrics, returns, gross, pnl, trades, strata, ci, dd, acf, seed, reps, notes)


def analyze_path(path: str | Path, **kw: object) -> RunAnalysis:
    return analyze_run(RunArtifacts.load(path), **kw)  # type: ignore[arg-type]


__all__ = ["RunAnalysis", "analyze_path", "analyze_run"]
