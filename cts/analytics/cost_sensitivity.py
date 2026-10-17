"""Cost sensitivity across the pre-registered multipliers 0.5×, 1×, 2×, 3× (plan task E-19; criterion T5).

The multiplier scales fees and slippage, never funding (HYPOTHESIS.md §1). Each multiplier is a
separate registered run; this module only arranges their metrics into a table and applies the
frozen rule ``Sharpe(2×) ≥ 0.5 × Sharpe(1×)`` **and** ``Sharpe(3×) > 0``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Final

MULTIPLIERS: Final[tuple[float, ...]] = (0.5, 1.0, 2.0, 3.0)


class CostSensitivityError(ValueError):
    """A required multiplier is missing."""


@dataclass(frozen=True, slots=True)
class CostPoint:
    multiplier: float
    sharpe: float
    net_return: float | None = None
    closed_trades: int | None = None
    fees_usd: float | None = None
    slippage_usd: float | None = None
    max_drawdown_fraction: float | None = None
    trial_id: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CostSensitivity:
    points: tuple[CostPoint, ...]
    sharpe_1x: float
    sharpe_2x: float
    sharpe_3x: float
    ratio_2x_over_1x: float | None  # None when Sharpe(1×) == 0
    passes_ratio: bool
    passes_3x: bool
    passed: bool
    sharpe_slope_per_multiplier: float  # least-squares slope of Sharpe against the multiplier
    ratio_threshold: float
    sharpe_3x_threshold: float

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["points"] = [p.to_dict() for p in self.points]
        return d


def evaluate_cost_sensitivity(
    points: Mapping[float, CostPoint],
    *,
    ratio_threshold: float = 0.5,
    sharpe_3x_threshold: float = 0.0,
) -> CostSensitivity:
    """Apply T5 to the Sharpe ratios of the 1×, 2× and 3× runs (0.5× is reported, not a criterion)."""
    missing = [m for m in (1.0, 2.0, 3.0) if m not in points]
    if missing:
        raise CostSensitivityError(f"cost sensitivity needs the 1x, 2x and 3x runs; missing {missing}")
    s1, s2, s3 = points[1.0].sharpe, points[2.0].sharpe, points[3.0].sharpe
    passes_ratio = s2 >= ratio_threshold * s1
    passes_3x = s3 > sharpe_3x_threshold
    xs = sorted(points)
    ys = [points[m].sharpe for m in xs]
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    var_x = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / var_x if var_x > 0 else 0.0
    return CostSensitivity(
        points=tuple(points[m] for m in xs),
        sharpe_1x=s1,
        sharpe_2x=s2,
        sharpe_3x=s3,
        ratio_2x_over_1x=(s2 / s1) if s1 != 0.0 else None,
        passes_ratio=passes_ratio,
        passes_3x=passes_3x,
        passed=passes_ratio and passes_3x,
        sharpe_slope_per_multiplier=slope,
        ratio_threshold=ratio_threshold,
        sharpe_3x_threshold=sharpe_3x_threshold,
    )


def cost_table_markdown(result: CostSensitivity) -> str:
    lines = [
        "| multiplier | Sharpe | net return | closed trades | fees (USD) | slippage (USD) | max DD |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for p in result.points:
        lines.append(
            f"| {p.multiplier:g}× | {p.sharpe:.3f} | {_fmt(p.net_return, '.2%')} | {_fmt(p.closed_trades, 'd')} | "
            f"{_fmt(p.fees_usd, '.2f')} | {_fmt(p.slippage_usd, '.2f')} | {_fmt(p.max_drawdown_fraction, '.2%')} |"
        )
    ratio = "n/a" if result.ratio_2x_over_1x is None else f"{result.ratio_2x_over_1x:.3f}"
    lines.append("")
    lines.append(
        f"T5: Sharpe(2×)/Sharpe(1×) = {ratio} (≥ {result.ratio_threshold:g} → {_pf(result.passes_ratio)}); "
        f"Sharpe(3×) = {result.sharpe_3x:.3f} (> {result.sharpe_3x_threshold:g} → {_pf(result.passes_3x)}); "
        f"overall {_pf(result.passed)}."
    )
    return "\n".join(lines)


def _fmt(value: object, spec: str) -> str:
    if value is None:
        return "–"
    return format(value, spec)


def _pf(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


__all__ = [
    "MULTIPLIERS",
    "CostPoint",
    "CostSensitivity",
    "CostSensitivityError",
    "cost_table_markdown",
    "evaluate_cost_sensitivity",
]
