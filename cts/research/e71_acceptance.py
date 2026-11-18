"""E-71: the acceptance rule of ``docs/E71_PROTOCOL.md`` section 11.2 for a per-coin overlay, line by line.

Everything is computed from pairs of series, one pair per voting coin: the unit-notional returns of an overlay run
and of its base (the Phase-1 signal-level run of the same strategy, coin, window and cost multiplier), on the same
closes, with the overlay's **scale path** (its position over the base's at each close) and each run's exposure and
traded notional. No number here is a threshold chosen after a result: the nine lines, the 7 of 9, the three year
blocks, the 720-hour shift, the 1.5 and the 0.05 are the protocol's, fixed before any run.

An overlay **passes** only if every line holds, **fails** if any does not, and is **not evaluable** with fewer than
seven evaluable coins (at least 4,380 in-window bars and a base in a position on at least 10 % of them).

1. *Breadth* — Sharpe(O) > Sharpe(B) on at least 7 of the 9 coins.
2. *Years* — the pooled Sharpe difference is positive in at least 2 of the 3 blocks 2020-09-01 → 2021-08-31,
   2021-09-01 → 2022-08-31, 2022-09-01 → 2023-01-31.
3. *Size* — at 1× the lower bound of the 95 % interval of the pooled paired Sharpe difference is above 0; at 2× its
   point estimate is above 0.
4. *Risk at matched exposure* — with ``k`` the ratio of the overlay's mean exposure to the base's, the overlay's
   pooled maximum drawdown is below ``k`` times the base's and its worst pooled calendar month is better than ``k``
   times the base's. Holding a constant fraction moves both by ``k`` and passes neither.
5. *Timing* — the scale path, shifted circularly against the base's returns by every whole number of hours from 720
   to the series length minus 720, gives a pooled Sharpe difference at least as large as the unshifted one in at most
   5 % of the shifts. The unshifted product is the overlay's result without its own costs; how closely it follows
   the overlay run is reported (``tie``) so that a scale path that does not describe the run is seen.
6. *Neighbours* — the pooled Sharpe difference has the same sign at both neighbouring parameter values (not
   applicable to an overlay without a parameter).
7. *Concentration* — the pooled Sharpe difference stays positive with any one coin left out and with any one
   calendar month left out.
8. *Turnover* — the overlay's traded notional is at most 1.5 times the base's.
9. *Deflation* — the deflated Sharpe ratio of the pooled difference series has p < 0.05 with N the count of every
   E-71 variant and V the variance of their Sharpe ratios; the same figure is reported with N + 88 and N + 275.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import PERIODS_PER_YEAR, annualized_sharpe
from cts.core.time import parse_utc
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED, sharpe_difference_ci
from cts.validation.dsr import deflated_sharpe_ratio

IntArray = ev.IntArray

MIN_COINS_BETTER: Final[int] = 7
MIN_EVALUABLE_COINS: Final[int] = 7
MIN_BARS: Final[int] = 4_380
MIN_BASE_HELD_SHARE: Final[float] = 0.10
#: line 2: the three blocks of the per-coin primary window, each by its first instant; the last ends with the window
YEAR_BLOCKS: Final[tuple[tuple[str, str], ...]] = (
    ("2020-09-01", "2021-09-01"),
    ("2021-09-01", "2022-09-01"),
    ("2022-09-01", "2023-02-01"),
)
MIN_POSITIVE_BLOCKS: Final[int] = 2
MIN_SHIFT_BARS: Final[int] = 720
MAX_SHIFT_SHARE: Final[float] = 0.05
MAX_TURNOVER_RATIO: Final[float] = 1.5
DSR_P: Final[float] = 0.05
#: the program's counts line 9 also reports with (rule R1's N and every registered row of a fresh registry)
PROGRAM_COUNTS: Final[tuple[int, int]] = (88, 275)

PASS: Final[str] = "pass"
FAIL: Final[str] = "fail"
NOT_EVALUABLE: Final[str] = "not evaluable"
NOT_APPLICABLE: Final[str] = "not applicable"


class AcceptanceError(RuntimeError):
    """The two runs of a pair do not describe the same coin, window and closes."""


@dataclass(frozen=True, slots=True)
class CoinPair:
    """One coin: an overlay run and its base on the same closes."""

    symbol: str
    close_times: IntArray
    base: FloatArray  # unit-notional returns of the base run
    overlay: FloatArray  # unit-notional returns of the overlay run
    scale: FloatArray  # the overlay's position over the base's at each close; 0 where the base is flat
    base_exposure: float  # mean gross notional over the unit
    overlay_exposure: float
    base_traded_usd: float
    overlay_traded_usd: float

    def __post_init__(self) -> None:
        n = self.close_times.shape[0]
        if not (self.base.shape[0] == self.overlay.shape[0] == self.scale.shape[0] == n):
            raise AcceptanceError(f"{self.symbol}: the series of a pair differ in length")

    @property
    def bars(self) -> int:
        return int(self.close_times.shape[0])

    @property
    def base_held_share(self) -> float:
        return float(np.mean(self.base != 0.0)) if self.bars else 0.0

    @property
    def evaluable(self) -> bool:
        return self.bars >= MIN_BARS and self.base_held_share >= MIN_BASE_HELD_SHARE


def _quantities(run: RunArtifacts, symbol: str) -> tuple[IntArray, FloatArray]:
    rows = run.per_bar_by_symbol().get(symbol)
    if not rows:
        raise AcceptanceError(f"{run.trial_id}: no per-bar row of {symbol}")
    times = np.array([r.close_time_ms for r in rows], dtype=np.int64)
    return times, np.array([r.position_quantity for r in rows], dtype=np.float64)


def pair_from_runs(symbol: str, base: RunArtifacts, overlay: RunArtifacts, unit_usd: float) -> CoinPair:
    """The pair of two one-coin runs. They must share their closes: an overlay changes what is held, not the bars."""
    if base.close_times.tolist() != overlay.close_times.tolist():
        raise AcceptanceError(f"{symbol}: {overlay.trial_id} and its base {base.trial_id} differ in their closes")
    base_times, base_q = _quantities(base, symbol)
    overlay_times, overlay_q = _quantities(overlay, symbol)
    if base_times.tolist() != base.close_times.tolist() or overlay_times.tolist() != base_times.tolist():
        raise AcceptanceError(f"{symbol}: the per-bar rows do not cover the equity closes")
    held = base_q != 0.0
    scale = np.where(held, overlay_q / np.where(held, base_q, 1.0), 0.0)
    return CoinPair(
        symbol=symbol,
        close_times=base.close_times,
        base=ev.run_returns(base, unit_usd=unit_usd),
        overlay=ev.run_returns(overlay, unit_usd=unit_usd),
        scale=scale,
        base_exposure=ev.book_exposure(base, unit_usd=unit_usd).gross_mean,
        overlay_exposure=ev.book_exposure(overlay, unit_usd=unit_usd).gross_mean,
        base_traded_usd=math.fsum(f.notional_usd for f in base.fills),
        overlay_traded_usd=math.fsum(f.notional_usd for f in overlay.fills),
    )


# --------------------------------------------------------------------------------------
# pooled series
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Pooled:
    """The pairs on the union of their closes: one row per coin, 0 where a coin has no bar."""

    symbols: tuple[str, ...]
    close_times: IntArray
    base: FloatArray  # coins × closes
    overlay: FloatArray
    scale: FloatArray

    @property
    def base_series(self) -> FloatArray:
        return np.asarray(self.base.mean(axis=0), dtype=np.float64)

    @property
    def overlay_series(self) -> FloatArray:
        return np.asarray(self.overlay.mean(axis=0), dtype=np.float64)

    def without(self, symbol: str) -> Pooled:
        keep = [i for i, s in enumerate(self.symbols) if s != symbol]
        return Pooled(
            tuple(self.symbols[i] for i in keep),
            self.close_times,
            self.base[keep],
            self.overlay[keep],
            self.scale[keep],
        )


def pool(pairs: Sequence[CoinPair]) -> Pooled:
    if not pairs:
        raise AcceptanceError("no pair to pool")
    union = np.unique(np.concatenate([p.close_times for p in pairs]))

    def rows(name: str) -> FloatArray:
        return np.vstack([ev.aligned(p.close_times, getattr(p, name), union) for p in pairs])

    return Pooled(tuple(p.symbol for p in pairs), union, rows("base"), rows("overlay"), rows("scale"))


def sharpe_difference(overlay: FloatArray, base: FloatArray) -> float:
    return annualized_sharpe(overlay) - annualized_sharpe(base)


# --------------------------------------------------------------------------------------
# the lines
# --------------------------------------------------------------------------------------


def line_1_breadth(pairs: Sequence[CoinPair]) -> dict[str, object]:
    evaluable = [p for p in pairs if p.evaluable]
    better = [p.symbol for p in evaluable if annualized_sharpe(p.overlay) > annualized_sharpe(p.base)]
    return {
        "evaluable": [p.symbol for p in evaluable],
        "better": better,
        "per_coin": {p.symbol: sharpe_difference(p.overlay, p.base) for p in pairs},
        "passed": len(better) >= MIN_COINS_BETTER,
    }


def line_2_years(pooled: Pooled) -> dict[str, object]:
    base, overlay, times = pooled.base_series, pooled.overlay_series, pooled.close_times
    blocks: dict[str, float | None] = {}
    for start, end in YEAR_BLOCKS:
        inside = (times >= parse_utc(start)) & (times < parse_utc(end))
        blocks[start] = sharpe_difference(overlay[inside], base[inside]) if int(inside.sum()) >= 2 else None
    positive = sum(1 for d in blocks.values() if d is not None and d > 0.0)
    return {"blocks": blocks, "positive": positive, "passed": positive >= MIN_POSITIVE_BLOCKS}


def line_3_size(
    pooled_1x: Pooled, pooled_2x: Pooled | None, *, reps: int = DEFAULT_REPS, seed: int = DEFAULT_SEED
) -> dict[str, object]:
    ci = sharpe_difference_ci(pooled_1x.overlay_series, pooled_1x.base_series, reps=reps, seed=seed)
    at_2x = None if pooled_2x is None else sharpe_difference(pooled_2x.overlay_series, pooled_2x.base_series)
    return {
        "difference_1x": ci.point_estimate,
        "lower_1x": ci.lower,
        "upper_1x": ci.upper,
        "block_length": ci.reported.block_length,
        "difference_2x": at_2x,
        "passed": ci.lower > 0.0 and at_2x is not None and at_2x > 0.0,
    }


def exposure_ratio(pairs: Sequence[CoinPair]) -> float:
    base = math.fsum(p.base_exposure for p in pairs)
    return math.fsum(p.overlay_exposure for p in pairs) / base if base > 0.0 else math.nan


def line_4_risk(pairs: Sequence[CoinPair], pooled: Pooled) -> dict[str, object]:
    k = exposure_ratio(pairs)
    times = pooled.close_times
    base_dd = ev.drawdown_span(pooled.base_series, times, additive=True).depth
    overlay_dd = ev.drawdown_span(pooled.overlay_series, times, additive=True).depth
    base_month = ev.worst_period(pooled.base_series, times, "month", additive=True)
    overlay_month = ev.worst_period(pooled.overlay_series, times, "month", additive=True)
    assert base_month is not None and overlay_month is not None
    drawdown_ok = overlay_dd < k * base_dd
    month_ok = overlay_month.value > k * base_month.value
    return {
        "k": k,
        "base_drawdown": base_dd,
        "overlay_drawdown": overlay_dd,
        "matched_drawdown": k * base_dd,
        "base_worst_month": base_month.to_dict(),
        "overlay_worst_month": overlay_month.to_dict(),
        "matched_worst_month": k * base_month.value,
        "passed": bool(math.isfinite(k) and drawdown_ok and month_ok),
    }


def line_5_timing(pooled: Pooled, *, min_shift: int = MIN_SHIFT_BARS) -> dict[str, object]:
    n = int(pooled.close_times.shape[0])
    base_sharpe = annualized_sharpe(pooled.base_series)
    unshifted = np.asarray((pooled.scale * pooled.base).mean(axis=0), dtype=np.float64)
    realised = annualized_sharpe(unshifted) - base_sharpe
    actual = pooled.overlay_series
    tie = {
        "correlation_with_the_run": float(np.corrcoef(unshifted, actual)[0, 1]) if float(np.std(actual)) > 0 else None,
        "sum_scale_times_base": float(unshifted.sum()),
        "sum_of_the_run": float(actual.sum()),
    }
    shifts = range(min_shift, n - min_shift + 1)
    if len(shifts) == 0:
        return {"realised": realised, "shifts": 0, "share_at_least": None, "tie": tie, "passed": False}
    at_least = 0
    for shift in shifts:
        shifted = np.asarray((np.roll(pooled.scale, shift, axis=1) * pooled.base).mean(axis=0), dtype=np.float64)
        if annualized_sharpe(shifted) - base_sharpe >= realised:
            at_least += 1
    share = at_least / len(shifts)
    return {
        "realised": realised,
        "shifts": len(shifts),
        "share_at_least": share,
        "tie": tie,
        "passed": share <= MAX_SHIFT_SHARE,
    }


def line_6_neighbours(primary: Pooled, neighbours: Mapping[str, Pooled] | None) -> dict[str, object]:
    if neighbours is None:
        return {"passed": True, "status": NOT_APPLICABLE}
    own = sharpe_difference(primary.overlay_series, primary.base_series)
    values = {name: sharpe_difference(p.overlay_series, p.base_series) for name, p in neighbours.items()}
    same = len(values) == 2 and all(d != 0.0 and (d > 0.0) == (own > 0.0) for d in values.values())
    return {"primary": own, "neighbours": values, "passed": same}


def line_7_concentration(pooled: Pooled) -> dict[str, object]:
    without_coin = {
        s: sharpe_difference(pooled.without(s).overlay_series, pooled.without(s).base_series) for s in pooled.symbols
    }
    base, overlay = pooled.base_series, pooled.overlay_series
    labels = np.array(ev.period_labels(pooled.close_times, "month"))
    without_month = {
        str(m): sharpe_difference(overlay[labels != m], base[labels != m]) for m in sorted(set(labels.tolist()))
    }
    return {
        "without_coin": without_coin,
        "without_month_min": min(without_month.values()),
        "without_month_argmin": min(without_month, key=lambda m: without_month[m]),
        "passed": min(without_coin.values()) > 0.0 and min(without_month.values()) > 0.0,
    }


def line_8_turnover(pairs: Sequence[CoinPair]) -> dict[str, object]:
    base = math.fsum(p.base_traded_usd for p in pairs)
    overlay = math.fsum(p.overlay_traded_usd for p in pairs)
    ratio = overlay / base if base > 0.0 else math.inf
    return {
        "base_traded_usd": base,
        "overlay_traded_usd": overlay,
        "ratio": ratio,
        "passed": ratio <= MAX_TURNOVER_RATIO,
    }


def difference_series(pooled: Pooled) -> FloatArray:
    return pooled.overlay_series - pooled.base_series


def line_9_deflation(pooled: Pooled, *, n_variants: int, var_sharpes_period: float) -> dict[str, object]:
    series = difference_series(pooled)
    out: dict[str, object] = {}
    for extra in (0, *PROGRAM_COUNTS):
        d = deflated_sharpe_ratio(
            series, n_trials=n_variants + extra, var_trial_sharpes_period=var_sharpes_period, threshold=DSR_P
        )
        out[f"p_value_n_{n_variants + extra}"] = d.p_value
        if extra == 0:
            out["sharpe_of_the_difference"] = d.sharpe_annual
            out["expected_max_sharpe_annual"] = d.expected_max_sharpe_annual
            out["passed"] = d.passed
    return out


# --------------------------------------------------------------------------------------
# the rule
# --------------------------------------------------------------------------------------


def evaluate_overlay(
    pairs_1x: Sequence[CoinPair],
    pairs_2x: Sequence[CoinPair] | None,
    neighbours_1x: Mapping[str, Sequence[CoinPair]] | None,
    *,
    n_variants: int,
    var_sharpes_period: float,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
) -> dict[str, object]:
    """Section 11.2 for one overlay on one base. ``neighbours_1x`` is ``None`` for an overlay without a parameter."""
    evaluable = [p.symbol for p in pairs_1x if p.evaluable]
    if len(evaluable) < MIN_EVALUABLE_COINS:
        return {"verdict": NOT_EVALUABLE, "evaluable": evaluable, "lines": {}}
    pooled = pool(pairs_1x)
    lines: dict[str, dict[str, object]] = {
        "1_breadth": line_1_breadth(pairs_1x),
        "2_years": line_2_years(pooled),
        "3_size": line_3_size(pooled, None if pairs_2x is None else pool(pairs_2x), reps=reps, seed=seed),
        "4_risk": line_4_risk(pairs_1x, pooled),
        "5_timing": line_5_timing(pooled),
        "6_neighbours": line_6_neighbours(
            pooled, None if neighbours_1x is None else {name: pool(p) for name, p in neighbours_1x.items()}
        ),
        "7_concentration": line_7_concentration(pooled),
        "8_turnover": line_8_turnover(pairs_1x),
        "9_deflation": line_9_deflation(pooled, n_variants=n_variants, var_sharpes_period=var_sharpes_period),
    }
    failed = [name for name, line in lines.items() if not line["passed"]]
    return {
        "verdict": PASS if not failed else FAIL,
        "failed_lines": failed,
        "evaluable": evaluable,
        "pooled_sharpe_base": annualized_sharpe(pooled.base_series),
        "pooled_sharpe_overlay": annualized_sharpe(pooled.overlay_series),
        "pooled_sharpe_difference": sharpe_difference(pooled.overlay_series, pooled.base_series),
        "sharpe_of_the_difference_series": annualized_sharpe(difference_series(pooled)),
        "lines": lines,
    }


def variance_of_variant_sharpes(sharpes_annual: Sequence[float], periods: int = PERIODS_PER_YEAR) -> float:
    """V of line 9: the sample variance of the variants' annualised Sharpe ratios (of their pooled difference
    series), in per-period units, as :func:`cts.validation.dsr.trial_sharpe_variance` states it."""
    values = np.asarray([s for s in sharpes_annual if math.isfinite(s)], dtype=np.float64)
    if values.size < 2:
        raise AcceptanceError("the variance of the variants' Sharpe ratios needs at least two variants")
    return float(np.var(values, ddof=1)) / periods


__all__ = [
    "FAIL",
    "NOT_APPLICABLE",
    "NOT_EVALUABLE",
    "PASS",
    "AcceptanceError",
    "CoinPair",
    "Pooled",
    "difference_series",
    "evaluate_overlay",
    "exposure_ratio",
    "line_1_breadth",
    "line_2_years",
    "line_3_size",
    "line_4_risk",
    "line_5_timing",
    "line_6_neighbours",
    "line_7_concentration",
    "line_8_turnover",
    "line_9_deflation",
    "pair_from_runs",
    "pool",
    "sharpe_difference",
    "variance_of_variant_sharpes",
]
