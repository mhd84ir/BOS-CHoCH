"""Stratified metrics from the per-bar log (plan task E-19): by direction, regime, symbol, strategy.

Every decision bar earns ``pnl_t = E_t − E_{t−1}`` and ``r_t = E_t / E_{t−1} − 1``. Each bar belongs to
exactly one stratum per dimension, so the stratum PnLs sum to the total PnL (asserted by a test):

* **direction**: the sign of the position held at the bar's close (``long`` / ``short`` / ``flat``) —
  the position that earned the bar's mark-to-market move after any fill at its open;
* **regime**: the label known at the **previous** bar's close (the regime in force when the
  exposure carried into the bar was decided; the first bar uses its own label), so the slice is
  causal. Criterion T8 excludes ``UNKNOWN`` bars;
* **symbol** and **strategy**: the per-bar row's own values (one of each in Phase 1).

A stratum's Sharpe is the annualised Sharpe of the concatenated hourly returns of its bars.

:func:`stratify_series` is the same arithmetic on an explicit label per equity close (E-46): the market regime of a
symbol set (the reference symbol's label in force), the funding regime and the calendar years of
:mod:`cts.analytics.regimes`, whose dimensions are not per-bar columns.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Final

import numpy as np

from cts.analytics.artifacts import PerBarRecord
from cts.analytics.metrics import PERIODS_PER_YEAR, annualized_sharpe

DIMENSIONS: Final[tuple[str, ...]] = ("direction", "regime", "symbol", "strategy")
#: the market regime of a symbol set (the reference symbol's label in force; :mod:`cts.analytics.regimes`)
MARKET_REGIME_DIMENSION: Final[str] = "market_regime"


@dataclass(frozen=True, slots=True)
class Stratum:
    dimension: str
    key: str
    bars: int
    share_of_bars: float
    pnl_usd: float
    mean_return: float
    sharpe: float
    hit_rate: float  # share of the stratum's bars with positive PnL
    worst_bar_return: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Stratification:
    dimension: str
    strata: tuple[Stratum, ...]
    total_pnl_usd: float
    bars: int

    def to_dict(self) -> dict[str, object]:
        return {
            "dimension": self.dimension,
            "strata": [s.to_dict() for s in self.strata],
            "total_pnl_usd": self.total_pnl_usd,
            "bars": self.bars,
        }

    def get(self, key: str) -> Stratum | None:
        for s in self.strata:
            if s.key == key:
                return s
        return None

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(s.key for s in self.strata)


def _key_functions(per_bar: Sequence[PerBarRecord]) -> dict[str, Callable[[int], str]]:
    def regime_in_force(i: int) -> str:
        return per_bar[i - 1].regime if i > 0 else per_bar[i].regime

    return {
        "direction": lambda i: per_bar[i].direction,
        "regime": regime_in_force,
        "symbol": lambda i: per_bar[i].symbol,
        "strategy": lambda i: per_bar[i].strategy_id,
    }


def stratify(
    per_bar: Sequence[PerBarRecord],
    initial_equity: float,
    dimension: str,
    *,
    periods: int = PERIODS_PER_YEAR,
) -> Stratification:
    if dimension not in DIMENSIONS:
        raise ValueError(f"unknown dimension {dimension!r}; one of {DIMENSIONS}")
    key_of = _key_functions(per_bar)[dimension]
    labels = [key_of(i) for i in range(len(per_bar))]
    return stratify_series([r.equity_usd for r in per_bar], initial_equity, labels, dimension, periods=periods)


def stratify_series(
    equity: Sequence[float] | np.ndarray[tuple[int], np.dtype[np.float64]],
    initial_equity: float,
    labels: Sequence[str],
    dimension: str,
    *,
    periods: int = PERIODS_PER_YEAR,
) -> Stratification:
    """Strata of the equity closes by an explicit label per close (the label in force during the bar)."""
    eq = np.asarray(equity, dtype=np.float64)
    n = int(eq.shape[0])
    if len(labels) != n:
        raise ValueError(f"{dimension}: {len(labels)} labels for {n} equity closes")
    prev = np.concatenate(([initial_equity], eq[:-1])) if n else np.zeros(0)
    pnl = eq - prev
    returns = eq / prev - 1.0 if n else np.zeros(0)
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(labels):
        groups.setdefault(label, []).append(i)
    strata: list[Stratum] = []
    for key in sorted(groups):
        idx = np.array(groups[key], dtype=np.int64)
        r = returns[idx]
        strata.append(
            Stratum(
                dimension=dimension,
                key=key,
                bars=int(idx.size),
                share_of_bars=float(idx.size / n),
                pnl_usd=float(pnl[idx].sum()),
                mean_return=float(r.mean()),
                sharpe=annualized_sharpe(r, periods),
                hit_rate=float(np.mean(pnl[idx] > 0)),
                worst_bar_return=float(r.min()),
            )
        )
    return Stratification(dimension, tuple(strata), float(pnl.sum()), n)


def stratify_all(
    per_bar: Sequence[PerBarRecord], initial_equity: float, *, periods: int = PERIODS_PER_YEAR
) -> dict[str, Stratification]:
    return {d: stratify(per_bar, initial_equity, d, periods=periods) for d in DIMENSIONS}


@dataclass(frozen=True, slots=True)
class RegimeSlices:
    """Criterion T8 on the regime stratification (``UNKNOWN`` excluded)."""

    sharpe_by_regime: dict[str, float]
    share_by_regime: dict[str, float]
    labelled_regimes: int
    nonnegative_count: int
    minimum_sharpe: float | None
    unknown_share: float
    evaluable: bool  # False when no bar carries a known label (E-12a stub)
    passed: bool | None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def regime_slices(
    strat: Stratification, *, min_nonnegative: int = 3, floor: float = -0.5, unknown_label: str = "UNKNOWN"
) -> RegimeSlices:
    if strat.dimension not in ("regime", MARKET_REGIME_DIMENSION):
        raise ValueError("regime_slices needs the regime stratification")
    known = [s for s in strat.strata if s.key != unknown_label]
    unknown = strat.get(unknown_label)
    unknown_share = unknown.share_of_bars if unknown is not None else 0.0
    sharpes = {s.key: s.sharpe for s in known}
    if not known:
        return RegimeSlices(sharpes, {}, 0, 0, None, unknown_share, False, None)
    nonneg = sum(1 for s in known if s.sharpe >= 0.0)
    minimum = min(s.sharpe for s in known)
    passed = nonneg >= min_nonnegative and minimum >= floor
    return RegimeSlices(
        sharpe_by_regime=sharpes,
        share_by_regime={s.key: s.share_of_bars for s in known},
        labelled_regimes=len(known),
        nonnegative_count=nonneg,
        minimum_sharpe=minimum,
        unknown_share=unknown_share,
        evaluable=True,
        passed=passed,
    )


def stratification_markdown(strat: Stratification) -> str:
    lines = [
        f"| {strat.dimension} | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in strat.strata:
        lines.append(
            f"| {s.key} | {s.bars} | {s.share_of_bars:.1%} | {s.pnl_usd:,.2f} | {s.sharpe:.3f} | "
            f"{s.hit_rate:.1%} | {s.worst_bar_return:.2%} |"
        )
    lines.append(f"| **total** | {strat.bars} | 100.0% | {strat.total_pnl_usd:,.2f} | | | |")
    return "\n".join(lines)


__all__ = [
    "DIMENSIONS",
    "MARKET_REGIME_DIMENSION",
    "RegimeSlices",
    "Stratification",
    "Stratum",
    "regime_slices",
    "stratification_markdown",
    "stratify",
    "stratify_all",
    "stratify_series",
]
