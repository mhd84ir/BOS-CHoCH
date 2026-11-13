"""E-71: the acceptance rule of ``docs/E71_PROTOCOL.md`` section 11.2 for a **portfolio overlay**.

The section's last paragraph: "A portfolio overlay is read by the same lines on the book's own return series, with
the calendar years 2020, 2021 and 2022 in line 2 (January 2023 counted with 2022), the per-symbol attribution in
line 7 (any one symbol left out) and no line 1." This module is those lines for a book, as
:mod:`cts.research.e71_acceptance` is the lines for the per-coin overlays, and uses that module's numbers (the
720-hour shift, 5 %, 1.5, the deflated Sharpe ratio's p and the two program counts).

* The **series** of a book is its hourly equity return ``E_t / E_{t−1} − 1`` (protocol section 8.1); drawdowns and
  months compound.
* The **exposure** of line 4 is the mean gross notional over equity, close by close; the **scale path** of line 5
  is the overlay's gross fraction over its base's at each close, 0 where the base holds nothing.
* The **attribution** of line 7 is rebuilt from the artifacts: a symbol's result in a bar is the position its fills
  had built before the bar times the move of its close, plus every fill of the bar marked from its price to the
  close, minus that fill's fee and the settlements charged in the bar. Summed over the symbols it must be the
  change of equity; the largest gap of any bar is reported (``attribution_gap_usd``) and the rule is not evaluated
  when it exceeds one cent per bar. Leaving a symbol out removes its results from both the overlay and the base.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.research.e71_acceptance import (
    DSR_P,
    FAIL,
    MAX_SHIFT_SHARE,
    MAX_TURNOVER_RATIO,
    MIN_BARS,
    MIN_POSITIVE_BLOCKS,
    MIN_SHIFT_BARS,
    NOT_APPLICABLE,
    NOT_EVALUABLE,
    PASS,
    PROGRAM_COUNTS,
    AcceptanceError,
    sharpe_difference,
)
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED, sharpe_difference_ci
from cts.validation.dsr import deflated_sharpe_ratio

IntArray = ev.IntArray

#: line 2 for a book: the calendar years, January 2023 counted with 2022
BOOK_YEARS: Final[tuple[str, ...]] = ("2020", "2021", "2022")
LATE_YEAR: Final[Mapping[str, str]] = {"2023": "2022"}
#: the attribution must reproduce every bar's change of equity within this many USD
MAX_ATTRIBUTION_GAP_USD: Final[float] = 0.01


@dataclass(frozen=True, slots=True)
class BookSide:
    """One book run, close by close."""

    trial_id: str
    close_times: IntArray
    returns: FloatArray  # E_t / E_{t−1} − 1
    gross: FloatArray  # Σ |quantity × close| over equity
    traded_usd: float
    symbols: tuple[str, ...]
    contribution: FloatArray  # symbols × closes: the symbol's result of the bar over the equity before the bar
    attribution_gap_usd: float  # the largest |Σ symbol results − change of equity| of a bar


def book_side(run: RunArtifacts, *, keep_attribution: bool = True) -> BookSide:
    """The series of a book run and its per-symbol attribution, rebuilt from its fills, settlements and closes.
    Without ``keep_attribution`` the attribution is still summed and checked against the equity, and its rows are
    not kept (a side that line 7 does not read: 237 symbols by 26,000 closes are 50 MB)."""
    times = run.close_times
    n = int(times.shape[0])
    if n == 0:
        raise AcceptanceError(f"{run.trial_id}: the run has no close")
    equity = np.asarray(run.equity, dtype=np.float64)
    before = np.concatenate(([run.initial_equity_usd], equity[:-1]))
    positive = before > 0.0
    safe = np.where(positive, before, 1.0)
    rows = run.per_bar_by_symbol()
    symbols = tuple(sorted(rows))

    def bar_of(instant: int, what: str, symbol: str) -> int:
        bar = int(np.searchsorted(times, instant, side="left"))
        if symbol not in rows or bar >= n:
            raise AcceptanceError(f"{run.trial_id}: a {what} of {symbol} at {instant} has no bar")
        return bar

    fills: dict[str, list[tuple[int, float, float, float]]] = {}
    for fill in run.fills:
        bar = bar_of(fill.fill_time_ms, "fill", fill.symbol)
        fills.setdefault(fill.symbol, []).append((bar, fill.signed_quantity, fill.price, fill.fee_usd))
    funding: dict[str, list[tuple[int, float]]] = {}
    for event in run.funding:
        bar_of(event.settlement_ms, "settlement", event.symbol)
        funding.setdefault(event.symbol, []).append((event.settlement_ms, event.payment_usd))
    gross_usd = np.zeros(n, dtype=np.float64)
    total = np.zeros(n, dtype=np.float64)
    contribution = np.zeros((len(symbols) if keep_attribution else 0, n), dtype=np.float64)
    for i, symbol in enumerate(symbols):
        records = rows[symbol]
        own_closes = np.array([r.close_time_ms for r in records], dtype=np.int64)
        index = np.searchsorted(times, own_closes)
        closes = np.array([r.close_usd for r in records], dtype=np.float64)
        quantity = np.array([r.position_quantity for r in records], dtype=np.float64)
        np.add.at(gross_usd, index, np.abs(quantity * closes))
        # the symbol's mark at every close: a close without a bar of it keeps its last one, as the book does
        known = np.full(n, -1, dtype=np.int64)
        known[index] = np.arange(index.shape[0])
        last = np.maximum.accumulate(known)
        marks = np.where(last >= 0, closes[np.clip(last, 0, None)], 0.0)
        move = np.zeros(n, dtype=np.float64)
        move[1:] = np.where(last[:-1] >= 0, marks[1:] - marks[:-1], 0.0)
        bought = np.zeros(n, dtype=np.float64)  # the signed quantity filled in each bar
        result = np.zeros(n, dtype=np.float64)  # USD
        for bar, signed, price, fee in fills.get(symbol, ()):
            bought[bar] += signed
            result[bar] += signed * (marks[bar] - price) - fee
        for instant, payment in funding.get(symbol, ()):
            # the engine charges a settlement at the symbol's own first bar at or after it: one that falls in a
            # hole of the symbol's klines is taken from the equity at the first bar after the hole, not at the
            # close of the book that holds its nominal instant
            at = int(np.searchsorted(own_closes, instant, side="left"))
            if at >= own_closes.shape[0]:
                raise AcceptanceError(f"{run.trial_id}: a settlement of {symbol} at {instant} has no later bar of it")
            result[index[at]] -= payment
        held = np.cumsum(bought)
        result[1:] += held[:-1] * move[1:]  # the position the fills had built before the bar, times the mark's move
        total += result
        if keep_attribution:
            contribution[i] = np.where(positive, result / safe, 0.0)
    return BookSide(
        trial_id=run.trial_id,
        close_times=times,
        returns=np.where(positive, equity / safe - 1.0, 0.0),
        gross=np.where(equity > 0.0, gross_usd / np.where(equity > 0.0, equity, 1.0), 0.0),
        traded_usd=float(sum(f.notional_usd for f in run.fills)),
        symbols=symbols,
        contribution=contribution,
        attribution_gap_usd=float(np.max(np.abs(total - (equity - before)))),
    )


@dataclass(frozen=True, slots=True)
class BookPair:
    """A book overlay run and its base on the same closes."""

    base: BookSide
    overlay: BookSide

    def __post_init__(self) -> None:
        if self.base.close_times.tolist() != self.overlay.close_times.tolist():
            raise AcceptanceError(f"{self.overlay.trial_id} and its base {self.base.trial_id} differ in their closes")

    @property
    def close_times(self) -> IntArray:
        return self.base.close_times

    @property
    def scale(self) -> FloatArray:
        held = self.base.gross > 0.0
        return np.where(held, self.overlay.gross / np.where(held, self.base.gross, 1.0), 0.0)

    @property
    def difference(self) -> float:
        return sharpe_difference(self.overlay.returns, self.base.returns)

    @property
    def evaluable(self) -> bool:
        tied = max(self.base.attribution_gap_usd, self.overlay.attribution_gap_usd) <= MAX_ATTRIBUTION_GAP_USD
        return int(self.close_times.shape[0]) >= MIN_BARS and float(np.mean(self.base.gross)) > 0.0 and tied


def book_pair(base: RunArtifacts, overlay: RunArtifacts, *, keep_attribution: bool = True) -> BookPair:
    """The pair of two book runs; ``keep_attribution`` for the pair line 7 reads (the primary value at 1×)."""
    return BookPair(
        book_side(base, keep_attribution=keep_attribution), book_side(overlay, keep_attribution=keep_attribution)
    )


# --------------------------------------------------------------------------------------
# the lines
# --------------------------------------------------------------------------------------


def line_2_years(pair: BookPair) -> dict[str, object]:
    labels = np.array([LATE_YEAR.get(y, y) for y in ev.period_labels(pair.close_times, "year")])
    blocks: dict[str, float | None] = {}
    for year in BOOK_YEARS:
        inside = labels == year
        blocks[year] = (
            sharpe_difference(pair.overlay.returns[inside], pair.base.returns[inside])
            if int(inside.sum()) >= 2
            else None
        )
    positive = sum(1 for d in blocks.values() if d is not None and d > 0.0)
    return {"blocks": blocks, "positive": positive, "passed": positive >= MIN_POSITIVE_BLOCKS}


def line_3_size(pair_1x: BookPair, pair_2x: BookPair | None, *, reps: int, seed: int) -> dict[str, object]:
    ci = sharpe_difference_ci(pair_1x.overlay.returns, pair_1x.base.returns, reps=reps, seed=seed)
    at_2x = None if pair_2x is None else pair_2x.difference
    return {
        "difference_1x": ci.point_estimate,
        "lower_1x": ci.lower,
        "upper_1x": ci.upper,
        "block_length": ci.reported.block_length,
        "difference_2x": at_2x,
        "passed": ci.lower > 0.0 and at_2x is not None and at_2x > 0.0,
    }


def line_4_risk(pair: BookPair) -> dict[str, object]:
    base_gross = float(np.mean(pair.base.gross))
    k = float(np.mean(pair.overlay.gross)) / base_gross if base_gross > 0.0 else float("nan")
    times = pair.close_times
    base_dd = ev.drawdown_span(pair.base.returns, times, additive=False).depth
    overlay_dd = ev.drawdown_span(pair.overlay.returns, times, additive=False).depth
    base_month = ev.worst_period(pair.base.returns, times, "month", additive=False)
    overlay_month = ev.worst_period(pair.overlay.returns, times, "month", additive=False)
    assert base_month is not None and overlay_month is not None
    return {
        "k": k,
        "base_drawdown": base_dd,
        "overlay_drawdown": overlay_dd,
        "matched_drawdown": k * base_dd,
        "base_worst_month": base_month.to_dict(),
        "overlay_worst_month": overlay_month.to_dict(),
        "matched_worst_month": k * base_month.value,
        "passed": bool(np.isfinite(k) and overlay_dd < k * base_dd and overlay_month.value > k * base_month.value),
    }


def line_5_timing(pair: BookPair, *, min_shift: int = MIN_SHIFT_BARS) -> dict[str, object]:
    base, scale = pair.base.returns, pair.scale
    n = int(base.shape[0])
    base_sharpe = annualized_sharpe(base)
    unshifted = scale * base
    realised = annualized_sharpe(unshifted) - base_sharpe
    actual = pair.overlay.returns
    moving = float(np.std(actual)) > 0.0 and float(np.std(unshifted)) > 0.0
    tie = {
        "correlation_with_the_run": float(np.corrcoef(unshifted, actual)[0, 1]) if moving else None,
        "sum_scale_times_base": float(unshifted.sum()),
        "sum_of_the_run": float(actual.sum()),
    }
    shifts = range(min_shift, n - min_shift + 1)
    if len(shifts) == 0:
        return {"realised": realised, "shifts": 0, "share_at_least": None, "tie": tie, "passed": False}
    at_least = sum(1 for s in shifts if annualized_sharpe(np.roll(scale, s) * base) - base_sharpe >= realised)
    share = at_least / len(shifts)
    return {
        "realised": realised,
        "shifts": len(shifts),
        "share_at_least": share,
        "tie": tie,
        "passed": share <= MAX_SHIFT_SHARE,
    }


def line_6_neighbours(primary: BookPair, neighbours: Mapping[str, BookPair] | None) -> dict[str, object]:
    if neighbours is None:
        return {"passed": True, "status": NOT_APPLICABLE}
    own = primary.difference
    values = {name: p.difference for name, p in neighbours.items()}
    same = len(values) == 2 and all(d != 0.0 and (d > 0.0) == (own > 0.0) for d in values.values())
    return {"primary": own, "neighbours": values, "passed": same}


def _row(side: BookSide, symbol: str) -> FloatArray:
    if side.symbols and side.contribution.shape[0] != len(side.symbols):
        raise AcceptanceError(f"{side.trial_id} was read without its attribution, which line 7 needs")
    if symbol not in side.symbols:
        return np.zeros(side.close_times.shape[0], dtype=np.float64)
    return np.asarray(side.contribution[side.symbols.index(symbol)], dtype=np.float64)


def line_7_concentration(pair: BookPair) -> dict[str, object]:
    base, overlay = pair.base.returns, pair.overlay.returns
    without_symbol = {
        s: sharpe_difference(overlay - _row(pair.overlay, s), base - _row(pair.base, s))
        for s in sorted(set(pair.base.symbols) | set(pair.overlay.symbols))
    }
    labels = np.array(ev.period_labels(pair.close_times, "month"))
    months = sorted(set(labels.tolist()))
    without_month = {
        str(m): sharpe_difference(overlay[labels != m], base[labels != m]) for m in months if len(months) > 1
    }
    lowest_symbol = min(without_symbol, key=lambda s: without_symbol[s])
    lowest_month = min(without_month, key=lambda m: without_month[m]) if without_month else None
    return {
        "symbols": len(without_symbol),
        "without_symbol_min": without_symbol[lowest_symbol],
        "without_symbol_argmin": lowest_symbol,
        "without_month_min": None if lowest_month is None else without_month[lowest_month],
        "without_month_argmin": lowest_month,
        "passed": without_symbol[lowest_symbol] > 0.0
        and lowest_month is not None
        and without_month[lowest_month] > 0.0,
    }


def line_8_turnover(pair: BookPair) -> dict[str, object]:
    base, overlay = pair.base.traded_usd, pair.overlay.traded_usd
    ratio = overlay / base if base > 0.0 else float("inf")
    return {
        "base_traded_usd": base,
        "overlay_traded_usd": overlay,
        "ratio": ratio,
        "passed": ratio <= MAX_TURNOVER_RATIO,
    }


def difference_series(pair: BookPair) -> FloatArray:
    return np.asarray(pair.overlay.returns - pair.base.returns, dtype=np.float64)


def line_9_deflation(pair: BookPair, *, n_variants: int, var_sharpes_period: float) -> dict[str, object]:
    series = difference_series(pair)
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


def evaluate_book_overlay(
    pair_1x: BookPair,
    pair_2x: BookPair | None,
    neighbours_1x: Mapping[str, BookPair] | None,
    *,
    n_variants: int,
    var_sharpes_period: float,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    min_shift: int = MIN_SHIFT_BARS,
) -> dict[str, object]:
    """Section 11.2 for one book overlay on one base book: lines 2 to 9 on the book's own series."""
    gaps = {"base": pair_1x.base.attribution_gap_usd, "overlay": pair_1x.overlay.attribution_gap_usd}
    if not pair_1x.evaluable:
        return {"verdict": NOT_EVALUABLE, "attribution_gap_usd": gaps, "lines": {}}
    lines: dict[str, dict[str, object]] = {
        "2_years": line_2_years(pair_1x),
        "3_size": line_3_size(pair_1x, pair_2x, reps=reps, seed=seed),
        "4_risk": line_4_risk(pair_1x),
        "5_timing": line_5_timing(pair_1x, min_shift=min_shift),
        "6_neighbours": line_6_neighbours(pair_1x, neighbours_1x),
        "7_concentration": line_7_concentration(pair_1x),
        "8_turnover": line_8_turnover(pair_1x),
        "9_deflation": line_9_deflation(pair_1x, n_variants=n_variants, var_sharpes_period=var_sharpes_period),
    }
    failed = [name for name, line in lines.items() if not line["passed"]]
    return {
        "verdict": PASS if not failed else FAIL,
        "failed_lines": failed,
        "attribution_gap_usd": gaps,
        "sharpe_base": annualized_sharpe(pair_1x.base.returns),
        "sharpe_overlay": annualized_sharpe(pair_1x.overlay.returns),
        "sharpe_difference": pair_1x.difference,
        "sharpe_of_the_difference_series": annualized_sharpe(difference_series(pair_1x)),
        "lines": lines,
    }


__all__ = [
    "BOOK_YEARS",
    "MAX_ATTRIBUTION_GAP_USD",
    "BookPair",
    "BookSide",
    "book_pair",
    "book_side",
    "difference_series",
    "evaluate_book_overlay",
    "line_2_years",
    "line_3_size",
    "line_4_risk",
    "line_5_timing",
    "line_6_neighbours",
    "line_7_concentration",
    "line_8_turnover",
    "line_9_deflation",
]
