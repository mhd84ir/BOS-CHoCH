"""Deflated Sharpe ratio and minimum backtest length (plan task E-19; Bailey & López de Prado 2014).

Notation: ``sr`` is the **per-period** (hourly) Sharpe ratio, ``n`` the number of return
observations, ``skew`` the sample skewness and ``kurt`` the sample (non-excess) kurtosis of the
returns (3 for a normal distribution).

* **Probabilistic Sharpe ratio** ``PSR(SR*) = Φ[(SR − SR*) √(n − 1) / √(1 − γ₃ SR + (γ₄ − 1)/4 SR²)]``.
* **Expected maximum Sharpe of N unskilled trials** with variance ``V`` of the trial Sharpes
  ``E[max] = √V · [(1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e))]`` (γ the Euler–Mascheroni constant).
* **Deflated Sharpe ratio** ``DSR = PSR(E[max])``; its p-value is ``1 − DSR`` (criterion T2 compares it
  with 0.05 when ``N`` is ≤ 100, 0.01 above that).
* **Minimum backtest length** (years) ``MinBTL ≈ [((1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e))) / SR_annual]²``:
  the shortest history on which an annualised Sharpe of the observed size separates from the
  expected maximum of N noise trials; criterion T11 requires it to be at most the actual length.

The trial count ``N`` is the registry's count of validation-reading trials of **every** family
(rule R1, ``TrialRegistry.count_all()``; no exclusions) and ``V`` the variance of the Sharpe ratios
recorded for the trials of rule R2's scope, converted to per-period units (``V_annual / periods``).
Trials spanning short windows carry noisier Sharpes and inflate ``V``, which makes the deflation
more conservative.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Final

import numpy as np
from scipy import stats

from cts.analytics.artifacts import FloatArray
from cts.analytics.metrics import PERIODS_PER_YEAR, sharpe_per_period

EULER_GAMMA: Final[float] = 0.5772156649015329


class DsrError(ValueError):
    """Inputs the deflation cannot work with."""


def sample_moments(returns: FloatArray) -> tuple[float, float]:
    """Sample skewness and non-excess kurtosis (biased, as in the PSR derivation); (0, 3) when constant."""
    r = np.asarray(returns, dtype=np.float64)
    if r.size < 4 or float(np.std(r)) == 0.0:
        return 0.0, 3.0
    return float(stats.skew(r, bias=True)), float(stats.kurtosis(r, fisher=False, bias=True))


def probabilistic_sharpe_ratio(sr: float, sr_benchmark: float, n: int, skew: float, kurt: float) -> float:
    if n < 2:
        raise DsrError("PSR needs at least two observations")
    denom_sq = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if denom_sq <= 0.0:
        raise DsrError("PSR denominator is not positive (inconsistent moments)")
    z = (sr - sr_benchmark) * math.sqrt(n - 1.0) / math.sqrt(denom_sq)
    return float(stats.norm.cdf(z))


def expected_max_sharpe(n_trials: int, var_sharpe: float) -> float:
    """``√V · [(1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e))]``; 0 for a single trial or zero variance."""
    if n_trials < 1:
        raise DsrError("n_trials must be at least 1")
    if var_sharpe < 0.0:
        raise DsrError("var_sharpe must be non-negative")
    if n_trials == 1 or var_sharpe == 0.0:
        return 0.0
    a = float(stats.norm.ppf(1.0 - 1.0 / n_trials))
    b = float(stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
    return math.sqrt(var_sharpe) * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b)


def trial_sharpe_variance(sharpes_annual: Sequence[float], periods: int = PERIODS_PER_YEAR) -> float:
    """Sample variance of the registered trials' annualised Sharpes, in per-period units (``/ periods``)."""
    values = np.asarray([s for s in sharpes_annual if math.isfinite(s)], dtype=np.float64)
    if values.size < 2:
        raise DsrError("the variance of the trial Sharpes needs at least two registered Sharpe values")
    return float(np.var(values, ddof=1)) / periods


@dataclass(frozen=True, slots=True)
class DeflatedSharpe:
    sharpe_period: float
    sharpe_annual: float
    observations: int
    skew: float
    kurtosis: float
    n_trials: int
    var_trial_sharpes_period: float
    expected_max_sharpe_period: float
    expected_max_sharpe_annual: float
    psr_vs_zero: float
    dsr: float
    p_value: float
    threshold: float
    passed: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def dsr_threshold(n_trials: int, *, le_100: float = 0.05, gt_100: float = 0.01) -> float:
    """The conditional rule of criterion T2: 0.05 when the final count is ≤ 100, 0.01 above."""
    return le_100 if n_trials <= 100 else gt_100


def deflated_sharpe_ratio(
    returns: FloatArray,
    *,
    n_trials: int,
    var_trial_sharpes_period: float,
    periods: int = PERIODS_PER_YEAR,
    threshold: float | None = None,
) -> DeflatedSharpe:
    r = np.asarray(returns, dtype=np.float64)
    if r.size < 2:
        raise DsrError("DSR needs at least two observations")
    sr = sharpe_per_period(r)
    skew, kurt = sample_moments(r)
    sr_star = expected_max_sharpe(n_trials, var_trial_sharpes_period)
    psr0 = probabilistic_sharpe_ratio(sr, 0.0, r.size, skew, kurt)
    dsr = probabilistic_sharpe_ratio(sr, sr_star, r.size, skew, kurt)
    thr = dsr_threshold(n_trials) if threshold is None else threshold
    p_value = 1.0 - dsr
    return DeflatedSharpe(
        sharpe_period=sr,
        sharpe_annual=sr * math.sqrt(periods),
        observations=int(r.size),
        skew=skew,
        kurtosis=kurt,
        n_trials=n_trials,
        var_trial_sharpes_period=var_trial_sharpes_period,
        expected_max_sharpe_period=sr_star,
        expected_max_sharpe_annual=sr_star * math.sqrt(periods),
        psr_vs_zero=psr0,
        dsr=dsr,
        p_value=p_value,
        threshold=thr,
        passed=p_value < thr,
    )


def minimum_backtest_length_years(n_trials: int, sharpe_annual: float) -> float:
    """Bailey et al. (2014) MinBTL in years; ``inf`` when the observed annual Sharpe is not positive."""
    if n_trials < 1:
        raise DsrError("n_trials must be at least 1")
    if sharpe_annual <= 0.0:
        return math.inf
    if n_trials == 1:
        return 0.0
    a = float(stats.norm.ppf(1.0 - 1.0 / n_trials))
    b = float(stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
    numerator = (1.0 - EULER_GAMMA) * a + EULER_GAMMA * b
    return (numerator / sharpe_annual) ** 2


def minimum_backtest_length_hours(n_trials: int, sharpe_annual: float, periods: int = PERIODS_PER_YEAR) -> float:
    return minimum_backtest_length_years(n_trials, sharpe_annual) * periods


__all__ = [
    "EULER_GAMMA",
    "DeflatedSharpe",
    "DsrError",
    "deflated_sharpe_ratio",
    "dsr_threshold",
    "expected_max_sharpe",
    "minimum_backtest_length_hours",
    "minimum_backtest_length_years",
    "probabilistic_sharpe_ratio",
    "sample_moments",
    "trial_sharpe_variance",
]
