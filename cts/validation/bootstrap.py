"""Stationary-bootstrap confidence intervals (plan task E-19; plan G.5; HYPOTHESIS.md §8 preamble).

Politis–Romano (1994) stationary bootstrap through ``arch.bootstrap.StationaryBootstrap`` with the
Politis–White (2004) / Patton–Politis–White (2009) automatic block length
(``arch.bootstrap.optimal_block_length``). Rules fixed in E-19:

* the selected block length is logged with every result and is **at least twice the symbol's
  settlement interval in bars** (8 h → 16 bars at 1 h);
* every interval is also computed with fixed 24-bar and 168-bar blocks, and **the widest of the
  three is reported when the automatic interval is more than 20 % narrower than the 168-bar
  interval** (an automatically chosen short block would understate the variance under
  funding-cycle and volatility clustering); otherwise the automatic interval is reported;
* return-level resampling by default (hourly simple returns, HYPOTHESIS.md §8), trade-level
  optional; the max-drawdown distribution resamples hourly PnL in USD (additive under the
  fixed unit notional) and reports its 95th percentile (criterion T9);
* percentile intervals; the seed is recorded with every result (plan G.7).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Final

import numpy as np
import pandas as pd
from arch.bootstrap import StationaryBootstrap, optimal_block_length

from cts.analytics.artifacts import FloatArray
from cts.analytics.metrics import PERIODS_PER_YEAR, annualized_sharpe, autocorrelations

DEFAULT_REPS: Final[int] = 2_000
DEFAULT_SEED: Final[int] = 20261017
FIXED_BLOCKS: Final[tuple[int, int]] = (24, 168)
SETTLEMENT_INTERVAL_BARS_1H: Final[int] = 8
NARROWER_THAN_168_TOLERANCE: Final[float] = 0.20
CONFIDENCE: Final[float] = 0.95


class BootstrapError(ValueError):
    """Inputs the bootstrap cannot work with (too short, non-finite, mismatched lengths)."""


@dataclass(frozen=True, slots=True)
class BlockLength:
    automatic: float  # Politis–White stationary estimate on the input series
    minimum: int  # 2 × settlement interval in bars
    selected: int  # max(ceil(automatic), minimum)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Interval:
    block_length: int
    lower: float
    upper: float

    @property
    def width(self) -> float:
        return self.upper - self.lower

    def to_dict(self) -> dict[str, object]:
        return {"block_length": self.block_length, "lower": self.lower, "upper": self.upper, "width": self.width}


@dataclass(frozen=True, slots=True)
class BootstrapCI:
    """One statistic's interval with the automatic and the two fixed-block cross-checks."""

    statistic: str
    point_estimate: float
    reported: Interval
    reported_from: str  # "automatic" | "widest:<block>"
    automatic: Interval
    fixed: tuple[Interval, ...]
    block: BlockLength
    reps: int
    seed: int
    level: float
    observations: int

    @property
    def lower(self) -> float:
        return self.reported.lower

    @property
    def upper(self) -> float:
        return self.reported.upper

    def to_dict(self) -> dict[str, object]:
        return {
            "statistic": self.statistic,
            "point_estimate": self.point_estimate,
            "lower": self.lower,
            "upper": self.upper,
            "reported_from": self.reported_from,
            "automatic": self.automatic.to_dict(),
            "fixed": [i.to_dict() for i in self.fixed],
            "block": self.block.to_dict(),
            "reps": self.reps,
            "seed": self.seed,
            "level": self.level,
            "observations": self.observations,
        }


def _check(x: FloatArray, name: str = "series") -> FloatArray:
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 1 or arr.size < 10:
        raise BootstrapError(f"{name} needs at least 10 observations, got shape {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise BootstrapError(f"{name} contains non-finite values")
    return arr


def optimal_stationary_block(x: FloatArray) -> float:
    """Politis–White stationary block length of the series (``arch.bootstrap.optimal_block_length``)."""
    arr = _check(x)
    if float(np.std(arr)) == 0.0:
        return 1.0
    table = optimal_block_length(pd.Series(arr))
    value = float(table["stationary"].iloc[0])
    return value if math.isfinite(value) and value >= 1.0 else 1.0


def choose_block_length(x: FloatArray, *, settlement_interval_bars: int = SETTLEMENT_INTERVAL_BARS_1H) -> BlockLength:
    automatic = optimal_stationary_block(x)
    minimum = 2 * settlement_interval_bars
    return BlockLength(automatic=automatic, minimum=minimum, selected=max(int(math.ceil(automatic)), minimum))


def _percentile_interval(
    arrays: tuple[FloatArray, ...],
    statistic: Callable[..., float],
    *,
    block_length: int,
    reps: int,
    seed: int,
    level: float,
) -> Interval:
    bs = StationaryBootstrap(block_length, *arrays, seed=seed)

    def func(*data: FloatArray) -> FloatArray:
        return np.array([statistic(*data)], dtype=np.float64)

    ci = bs.conf_int(func, reps=reps, method="percentile", size=level)
    return Interval(block_length=block_length, lower=float(ci[0, 0]), upper=float(ci[1, 0]))


def bootstrap_ci(
    statistic_name: str,
    statistic: Callable[..., float],
    *arrays: FloatArray,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    level: float = CONFIDENCE,
    settlement_interval_bars: int = SETTLEMENT_INTERVAL_BARS_1H,
    fixed_blocks: tuple[int, ...] = FIXED_BLOCKS,
) -> BootstrapCI:
    """Percentile CI of ``statistic(*arrays)`` under the stationary bootstrap with the E-19 block rules.

    Several arrays are resampled jointly (same indices), which is how paired differences such as
    Sharpe(A) − Sharpe(B) carry the common time structure.
    """
    checked = tuple(_check(a, f"series[{i}]") for i, a in enumerate(arrays))
    n = checked[0].size
    if any(a.size != n for a in checked):
        raise BootstrapError("all series must have the same length")
    block = choose_block_length(checked[0], settlement_interval_bars=settlement_interval_bars)
    point = float(statistic(*checked))
    if all(float(np.std(a)) == 0.0 for a in checked):  # degenerate constant input: the interval is the point
        degenerate = Interval(block.selected, point, point)
        fixed = tuple(Interval(b, point, point) for b in fixed_blocks)
        return BootstrapCI(
            statistic_name, point, degenerate, "automatic", degenerate, fixed, block, reps, seed, level, n
        )
    automatic = _percentile_interval(checked, statistic, block_length=block.selected, reps=reps, seed=seed, level=level)
    fixed = tuple(
        _percentile_interval(checked, statistic, block_length=b, reps=reps, seed=seed, level=level)
        for b in fixed_blocks
    )
    reported, source = select_reported(automatic, fixed)
    return BootstrapCI(statistic_name, point, reported, source, automatic, fixed, block, reps, seed, level, n)


def select_reported(
    automatic: Interval, fixed: Sequence[Interval], *, tolerance: float = NARROWER_THAN_168_TOLERANCE
) -> tuple[Interval, str]:
    """E-19 rule: the automatic interval, unless it is more than ``tolerance`` narrower than the 168-bar one,
    in which case the widest of the three is reported (with the block it came from)."""
    by_block = {i.block_length: i for i in fixed}
    reference = by_block.get(168)
    if reference is not None and automatic.width < (1.0 - tolerance) * reference.width:
        widest = max((automatic, *fixed), key=lambda i: i.width)
        return widest, f"widest:{widest.block_length}"
    return automatic, "automatic"


# --------------------------------------------------------------------------------------
# the intervals the gate needs
# --------------------------------------------------------------------------------------


def sharpe_ci(
    returns: FloatArray,
    *,
    periods: int = PERIODS_PER_YEAR,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    settlement_interval_bars: int = SETTLEMENT_INTERVAL_BARS_1H,
) -> BootstrapCI:
    """95 % CI of the annualised naive Sharpe ratio on hourly returns (criteria T1, T10)."""
    return bootstrap_ci(
        "sharpe_naive",
        lambda r: annualized_sharpe(r, periods),
        returns,
        reps=reps,
        seed=seed,
        settlement_interval_bars=settlement_interval_bars,
    )


def sharpe_difference_ci(
    returns_a: FloatArray,
    returns_b: FloatArray,
    *,
    periods: int = PERIODS_PER_YEAR,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    settlement_interval_bars: int = SETTLEMENT_INTERVAL_BARS_1H,
) -> BootstrapCI:
    """95 % CI of Sharpe(A) − Sharpe(B) with the two return series resampled on the same indices (T6)."""
    return bootstrap_ci(
        "sharpe_difference",
        lambda a, b: annualized_sharpe(a, periods) - annualized_sharpe(b, periods),
        returns_a,
        returns_b,
        reps=reps,
        seed=seed,
        settlement_interval_bars=settlement_interval_bars,
    )


def trade_level_sharpe_ci(
    trade_pnls: FloatArray,
    *,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
) -> BootstrapCI:
    """Optional trade-level interval: mean / std of per-trade net PnL (not annualised), blocks over trades."""
    return bootstrap_ci(
        "trade_sharpe",
        lambda p: float(np.mean(p) / np.std(p, ddof=1)) if np.std(p, ddof=1) > 0 else 0.0,
        trade_pnls,
        reps=reps,
        seed=seed,
        settlement_interval_bars=1,
        fixed_blocks=(5, 20),
    )


def _max_drawdown_of_pnl(pnl: FloatArray, initial_equity: float) -> float:
    equity = initial_equity + np.cumsum(pnl)
    peaks = np.maximum.accumulate(np.concatenate(([initial_equity], equity)))
    return float(np.max(peaks - np.concatenate(([initial_equity], equity))))


@dataclass(frozen=True, slots=True)
class DrawdownDistribution:
    observed_usd: float
    p50_usd: float
    p95_usd: float
    p99_usd: float
    p95_fraction_of_capital: float
    initial_equity_usd: float
    block_length: int
    reps: int
    seed: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def max_drawdown_distribution(
    pnl_usd: FloatArray,
    initial_equity: float,
    *,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    block_length: int | None = None,
    settlement_interval_bars: int = SETTLEMENT_INTERVAL_BARS_1H,
) -> DrawdownDistribution:
    """Bootstrap distribution of the maximum drawdown (USD) of resampled hourly PnL paths (criterion T9)."""
    pnl = _check(pnl_usd, "pnl")
    if block_length is None:
        block_length = choose_block_length(pnl, settlement_interval_bars=settlement_interval_bars).selected
    observed = _max_drawdown_of_pnl(pnl, initial_equity)
    if float(np.std(pnl)) == 0.0:
        fraction = observed / initial_equity
        return DrawdownDistribution(
            observed, observed, observed, observed, fraction, initial_equity, block_length, reps, seed
        )
    bs = StationaryBootstrap(block_length, pnl, seed=seed)
    draws = np.array(
        [_max_drawdown_of_pnl(np.asarray(data[0][0], dtype=np.float64), initial_equity) for data in bs.bootstrap(reps)],
        dtype=np.float64,
    )
    p50, p95, p99 = (float(np.quantile(draws, q)) for q in (0.50, 0.95, 0.99))
    return DrawdownDistribution(observed, p50, p95, p99, p95 / initial_equity, initial_equity, block_length, reps, seed)


def _max_drawdown_of_compounded(returns: FloatArray, initial_equity: float) -> float:
    """The maximum drawdown from the running peak of ``initial × Π (1 + r)``, as a fraction of that peak."""
    path = np.concatenate(([initial_equity], initial_equity * np.cumprod(1.0 + returns)))
    peaks = np.maximum.accumulate(path)
    return float(np.max((peaks - path) / peaks))


@dataclass(frozen=True, slots=True)
class DrawdownReadings:
    """Criterion T9 of docs/HYPOTHESIS_H3.md §8 under both readings of the paragraph "T9 semantics" (task E-46).

    Reading (a), the bootstrap with **no halt in the paths**: (a1) hourly USD PnL resampled and summed from the initial
    equity, the 95th percentile of the maximum drawdown as a fraction of the initial equity (H1's
    :func:`max_drawdown_distribution`); (a2) hourly returns on equity resampled and compounded from the initial equity,
    the 95th percentile of the maximum drawdown from the running peak. Both must be below the threshold. The block
    length is the document's (16 = 2 × the settlement interval in bars), cross-checked at 24 and 168. Reading (b), the
    observed maximum drawdown of the halted path with the halts, resumes and stops, is a diagnostic. A difference
    between (a1) and (a2) beyond five points of capital is flagged ``drift_dependent``.
    """

    usd_additive: DrawdownDistribution  # (a1)
    usd_additive_p95_by_block: dict[int, float]  # the cross-checks (p95 as a fraction of the initial equity)
    returns_compounded_p50: float
    returns_compounded_p95: float  # (a2)
    returns_compounded_p99: float
    returns_compounded_p95_by_block: dict[int, float]
    observed_fraction: float  # (b): the halted path's observed maximum drawdown (fraction of the peak)
    halts: int
    resumes: int
    stops: int
    block_length: int
    reps: int
    seed: int
    drift_dependent: bool
    drift_threshold: float

    @property
    def usd_additive_p95(self) -> float:
        return self.usd_additive.p95_fraction_of_capital

    @property
    def worst_reading_p95(self) -> float:
        return max(self.usd_additive_p95, self.returns_compounded_p95)

    def to_dict(self) -> dict[str, object]:
        return {
            "usd_additive": self.usd_additive.to_dict(),
            "usd_additive_p95": self.usd_additive_p95,
            "usd_additive_p95_by_block": {str(k): v for k, v in self.usd_additive_p95_by_block.items()},
            "returns_compounded_p50": self.returns_compounded_p50,
            "returns_compounded_p95": self.returns_compounded_p95,
            "returns_compounded_p99": self.returns_compounded_p99,
            "returns_compounded_p95_by_block": {str(k): v for k, v in self.returns_compounded_p95_by_block.items()},
            "observed_fraction": self.observed_fraction,
            "halts": self.halts,
            "resumes": self.resumes,
            "stops": self.stops,
            "block_length": self.block_length,
            "reps": self.reps,
            "seed": self.seed,
            "drift_dependent": self.drift_dependent,
            "drift_threshold": self.drift_threshold,
            "worst_reading_p95": self.worst_reading_p95,
        }


T9_BLOCK_LENGTH: Final[int] = 2 * SETTLEMENT_INTERVAL_BARS_1H
T9_CROSSCHECK_BLOCKS: Final[tuple[int, ...]] = FIXED_BLOCKS
T9_DRIFT_THRESHOLD: Final[float] = 0.05


def max_drawdown_readings(
    returns: FloatArray,
    pnl_usd: FloatArray,
    initial_equity: float,
    *,
    observed_fraction: float,
    halts: int = 0,
    resumes: int = 0,
    stops: int = 0,
    block_length: int = T9_BLOCK_LENGTH,
    crosscheck_blocks: tuple[int, ...] = T9_CROSSCHECK_BLOCKS,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    drift_threshold: float = T9_DRIFT_THRESHOLD,
) -> DrawdownReadings:
    """T9 under both readings (:class:`DrawdownReadings`); the same seed and block for every bootstrap."""
    r = _check(returns, "returns")
    pnl = _check(pnl_usd, "pnl")
    if r.size != pnl.size:
        raise BootstrapError("returns and pnl must have the same length")
    usd = max_drawdown_distribution(pnl, initial_equity, reps=reps, seed=seed, block_length=block_length)
    usd_by_block = {
        b: max_drawdown_distribution(pnl, initial_equity, reps=reps, seed=seed, block_length=b).p95_fraction_of_capital
        for b in crosscheck_blocks
    }

    def compounded(block: int) -> tuple[float, float, float]:
        if float(np.std(r)) == 0.0:
            observed = _max_drawdown_of_compounded(r, initial_equity)
            return observed, observed, observed
        bs = StationaryBootstrap(block, r, seed=seed)
        draws = np.array(
            [
                _max_drawdown_of_compounded(np.asarray(data[0][0], dtype=np.float64), initial_equity)
                for data in bs.bootstrap(reps)
            ],
            dtype=np.float64,
        )
        return tuple(float(np.quantile(draws, q)) for q in (0.50, 0.95, 0.99))  # type: ignore[return-value]

    p50, p95, p99 = compounded(block_length)
    by_block = {b: compounded(b)[1] for b in crosscheck_blocks}
    return DrawdownReadings(
        usd_additive=usd,
        usd_additive_p95_by_block=usd_by_block,
        returns_compounded_p50=p50,
        returns_compounded_p95=p95,
        returns_compounded_p99=p99,
        returns_compounded_p95_by_block=by_block,
        observed_fraction=observed_fraction,
        halts=halts,
        resumes=resumes,
        stops=stops,
        block_length=block_length,
        reps=reps,
        seed=seed,
        drift_dependent=abs(usd.p95_fraction_of_capital - p95) > drift_threshold,
        drift_threshold=drift_threshold,
    )


# --------------------------------------------------------------------------------------
# autocorrelation diagnostic (tear sheet)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AutocorrelationDiagnostic:
    lags: tuple[int, ...]
    returns_acf: tuple[float, ...]
    squared_returns_acf: tuple[float, ...]
    ljung_box_q_24: float
    ljung_box_q_168: float
    observations: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def at(self, lag: int) -> tuple[float, float]:
        i = self.lags.index(lag)
        return self.returns_acf[i], self.squared_returns_acf[i]


def autocorrelation_diagnostic(returns: FloatArray, max_lag: int = 168) -> AutocorrelationDiagnostic:
    """ACF of returns and of squared returns to 7 days plus Ljung–Box Q at 24 and 168 lags."""
    r = np.asarray(returns, dtype=np.float64)
    n = r.size
    acf = autocorrelations(r, max_lag)
    acf2 = autocorrelations(np.square(r), max_lag)

    def ljung_box(rho: FloatArray, lags: int) -> float:
        if n <= lags + 1:
            return math.nan
        k = np.arange(1, lags + 1, dtype=np.float64)
        return float(n * (n + 2) * np.sum(np.square(rho[:lags]) / (n - k)))

    return AutocorrelationDiagnostic(
        lags=tuple(range(1, max_lag + 1)),
        returns_acf=tuple(float(v) for v in acf),
        squared_returns_acf=tuple(float(v) for v in acf2),
        ljung_box_q_24=ljung_box(acf, min(24, max_lag)),
        ljung_box_q_168=ljung_box(acf, max_lag),
        observations=n,
    )


__all__ = [
    "CONFIDENCE",
    "DEFAULT_REPS",
    "DEFAULT_SEED",
    "FIXED_BLOCKS",
    "SETTLEMENT_INTERVAL_BARS_1H",
    "T9_BLOCK_LENGTH",
    "T9_CROSSCHECK_BLOCKS",
    "T9_DRIFT_THRESHOLD",
    "AutocorrelationDiagnostic",
    "BlockLength",
    "BootstrapCI",
    "BootstrapError",
    "DrawdownDistribution",
    "DrawdownReadings",
    "Interval",
    "autocorrelation_diagnostic",
    "bootstrap_ci",
    "choose_block_length",
    "max_drawdown_distribution",
    "max_drawdown_readings",
    "optimal_stationary_block",
    "sharpe_ci",
    "select_reported",
    "sharpe_difference_ci",
    "trade_level_sharpe_ci",
]
