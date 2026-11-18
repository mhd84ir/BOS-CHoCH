"""E-71 Phase 4: the controls of a book from its artifacts (``docs/e71/addendum_4_book_controls.md``).

**The weight matrix moved against the returns** (section 3). A book run is taken apart into what it held and what
that met:

* ``held[i, t]`` — the position symbol ``i`` held during bar ``t`` (after the fills at the bar's open), valued at
  the close before the bar, over the equity before the bar;
* ``carried[i, t]`` — the same for the position carried into the bar, which is what a settlement at its open is
  charged on;
* ``returns[i, t]`` — the symbol's close-to-close return, 0 where it has no bar (its mark stays, as in the book);
* ``cost[t]`` — everything of the bar's result that is neither a price move nor funding, over the equity before
  the bar: the fees, and each fill's distance from the mark it is measured against (an open fill from the close
  before, a fill at the close from that close);
* the settlement rates, from a run that held every name (:func:`funding_matrix`).

With these the book's return of a bar is ``Σ held · returns − cost − Σ carried · rate``: exactly its change of
equity where no settlement falls, and with funding repriced from the rates where one does. At a shift of ``τ`` bars
``held``, ``carried`` and ``cost`` stay and meet the returns and the rates of ``τ`` bars later, rotated end to
start. :func:`book_tie` measures the calculation against the run's own equity returns at zero shift, with the
bounds of :mod:`cts.research.e71_shift_null`.

**No single symbol or month** (section 4): :func:`attribution_summary`, from the per-symbol attribution of
:mod:`cts.research.e71_book_rule`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.research.e71_book_rule import BookSide
from cts.research.e71_shift_null import TIE_MAX_SHARPE_GAP, TIE_MIN_CORRELATION, ShiftNullError

IntArray = ev.IntArray

BARS_PER_DAY: Final[int] = 24
MIN_SHIFT_DAYS: Final[int] = 30
TOP_SYMBOLS: Final[int] = 5


@dataclass(frozen=True, slots=True)
class BookPath:
    """What a book run held, bar by bar, and what it met (module docstring). Rows are the symbols it ever held."""

    trial_id: str
    close_times: IntArray
    symbols: tuple[str, ...]
    held: FloatArray  # symbols × closes
    carried: FloatArray  # symbols × closes
    returns: FloatArray  # symbols × closes
    cost: FloatArray  # closes
    engine_returns: FloatArray  # closes: E_t / E_{t−1} − 1
    #: symbols × closes: 1 where the symbol has a bar and a close before it, 0 where a weight would earn nothing
    live: FloatArray | None = None


def book_path(run: RunArtifacts) -> BookPath:
    """The path of a book run, from its per-bar closes and its fills."""
    times = run.close_times
    n = int(times.shape[0])
    if n < 2:
        raise ShiftNullError(f"{run.trial_id}: a book path needs at least two closes")
    equity = np.asarray(run.equity, dtype=np.float64)
    before = np.concatenate(([run.initial_equity_usd], equity[:-1]))
    if not bool(np.all(before > 0.0)):
        raise ShiftNullError(f"{run.trial_id}: the equity is not positive at every close")
    rows = run.per_bar_by_symbol()
    at_open: dict[str, list[tuple[int, float, float, float]]] = {}
    at_close: dict[str, list[tuple[int, float, float, float]]] = {}
    for fill in run.fills:
        bar = int(np.searchsorted(times, fill.fill_time_ms, side="left"))
        if fill.symbol not in rows or bar >= n:
            raise ShiftNullError(f"{run.trial_id}: a fill of {fill.symbol} at {fill.fill_time_ms} has no bar")
        book = at_open if fill.fill_time_ms == fill.bar_open_ms else at_close
        book.setdefault(fill.symbol, []).append((bar, fill.signed_quantity, fill.price, fill.fee_usd))
    symbols = tuple(sorted(set(at_open) | set(at_close)))
    held = np.zeros((len(symbols), n), dtype=np.float64)
    carried = np.zeros((len(symbols), n), dtype=np.float64)
    returns = np.zeros((len(symbols), n), dtype=np.float64)
    live = np.zeros((len(symbols), n), dtype=np.float64)
    cost_usd = np.zeros(n, dtype=np.float64)
    for i, symbol in enumerate(symbols):
        records = rows[symbol]
        index = np.searchsorted(times, np.array([r.close_time_ms for r in records], dtype=np.int64))
        closes = np.array([r.close_usd for r in records], dtype=np.float64)
        known = np.full(n, -1, dtype=np.int64)
        known[index] = np.arange(index.shape[0])
        last = np.maximum.accumulate(known)
        marks = np.where(last >= 0, closes[np.clip(last, 0, None)], 0.0)
        mark_before = np.concatenate(([0.0], marks[:-1]))
        listed_before = np.concatenate(([False], last[:-1] >= 0))
        returns[i] = np.where(listed_before, marks / np.where(listed_before, mark_before, 1.0) - 1.0, 0.0)
        live[i] = listed_before & (known >= 0)
        opened = np.zeros(n, dtype=np.float64)  # the signed quantity filled at each bar's open
        closed = np.zeros(n, dtype=np.float64)  # and at its close (a forced close, a liquidation)
        for bar, signed, price, fee in at_open.get(symbol, ()):
            opened[bar] += signed
            # a symbol's first fill comes at the open after its first close; without a mark before it, its own price
            reference = mark_before[bar] if listed_before[bar] else price
            cost_usd[bar] += signed * (price - reference) + fee
        for bar, signed, price, fee in at_close.get(symbol, ()):
            closed[bar] += signed
            cost_usd[bar] += signed * (price - marks[bar]) + fee
        after = np.cumsum(opened + closed)  # the position after everything of each bar
        into = np.concatenate(([0.0], after[:-1]))  # carried into each bar
        during = into + opened
        held[i] = during * mark_before / before
        carried[i] = into * mark_before / before
    return BookPath(
        trial_id=run.trial_id,
        close_times=times,
        symbols=symbols,
        held=held,
        carried=carried,
        returns=returns,
        cost=cost_usd / before,
        engine_returns=equity / before - 1.0,
        live=live,
    )


def funding_matrix(path: BookPath, *sources: RunArtifacts) -> FloatArray:
    """The rate settled at the open of each bar for each symbol of ``path``, read from the funding events of
    ``sources``: runs on the same closes, the first of which that logs a settlement of a symbol gives its rate
    (a run logs a settlement only for a symbol it holds; the signal-level equal-weight book holds the universe).
    A settlement none of them logged has rate 0. Two settlements of a symbol in one bar add. A settlement that
    falls where the symbol has no bar is placed at the symbol's first bar after it, which is where the engine
    charges it."""
    row = {s: i for i, s in enumerate(path.symbols)}
    n = int(path.close_times.shape[0])
    rates = np.zeros((len(path.symbols), n), dtype=np.float64)
    charged_at: IntArray | None = None
    if path.live is not None:
        # for every symbol and bar, the symbol's first bar at or after it (n where there is none)
        bars = np.where(path.live > 0.0, np.arange(n, dtype=np.int64), n)
        charged_at = np.minimum.accumulate(bars[:, ::-1], axis=1)[:, ::-1]
    seen: set[tuple[int, int]] = set()
    for market in sources:
        if market.close_times.tolist() != path.close_times.tolist():
            raise ShiftNullError(f"{path.trial_id} and {market.trial_id} differ in their closes")
        logged: set[tuple[int, int]] = set()
        for event in market.funding:
            i = row.get(event.symbol)
            bar = int(np.searchsorted(path.close_times, event.settlement_ms, side="left"))
            if i is None or bar >= n or (i, event.settlement_ms) in seen:
                continue
            if charged_at is not None:
                bar = int(charged_at[i, bar])
                if bar >= n:
                    continue
            rates[i, bar] += event.rate
            logged.add((i, event.settlement_ms))
        seen |= logged
    return rates


@dataclass(frozen=True, slots=True)
class _Doubled:
    """The return and rate matrices twice over, so a rotation is a slice."""

    returns: FloatArray
    rates: FloatArray
    live: FloatArray | None


def _doubled(path: BookPath, rates: FloatArray) -> _Doubled:
    if rates.shape != path.returns.shape:
        raise ShiftNullError(f"{path.trial_id}: the rates are {rates.shape}, the path {path.returns.shape}")
    return _Doubled(
        np.concatenate((path.returns, path.returns), axis=1),
        np.concatenate((rates, rates), axis=1),
        None if path.live is None else np.concatenate((path.live, path.live), axis=1),
    )


def _unmet(gross: FloatArray, doubled: _Doubled, shift: int) -> float | None:
    """The share of the gross held that lies, at this shift, on a bar its symbol does not have: it earns nothing
    there while the book's costs stay whole. ``None`` for a path built without that knowledge."""
    total = float(gross.sum())
    if doubled.live is None or total <= 0.0:
        return None
    n = int(gross.shape[1])
    return 1.0 - float(np.einsum("it,it->", gross, doubled.live[:, shift : shift + n])) / total


def _shifted(path: BookPath, doubled: _Doubled, shift: int) -> FloatArray:
    n = int(path.close_times.shape[0])
    met = doubled.returns[:, shift : shift + n]
    charged = doubled.rates[:, shift : shift + n]
    price = np.einsum("it,it->t", path.held, met)
    funding = np.einsum("it,it->t", path.carried, charged)
    return np.asarray(price - path.cost - funding, dtype=np.float64)


def shifted_book_returns(path: BookPath, rates: FloatArray, shift: int) -> FloatArray:
    """The book's hourly returns with what it held laid over the returns and rates of ``shift`` bars later."""
    return _shifted(path, _doubled(path, rates), shift % int(path.close_times.shape[0]))


def book_tie(path: BookPath, rates: FloatArray) -> dict[str, object]:
    """At zero shift: the calculation against the book's own equity returns, and whether it is within the bounds."""
    computed = shifted_book_returns(path, rates, 0)
    engine = path.engine_returns
    moving = float(np.std(engine)) > 0.0 and float(np.std(computed)) > 0.0
    correlation = float(np.corrcoef(computed, engine)[0, 1]) if moving else 1.0
    gap = annualized_sharpe(computed) - annualized_sharpe(engine)
    largest = float(np.max(np.abs(computed - engine)))
    return {
        "computed_total": float(computed.sum()),
        "engine_total": float(engine.sum()),
        "difference": float(computed.sum() - engine.sum()),
        "largest_bar_difference": largest,
        "correlation": correlation,
        "computed_sharpe": annualized_sharpe(computed),
        "engine_sharpe": annualized_sharpe(engine),
        "tied": (moving or largest == 0.0) and abs(gap) <= TIE_MAX_SHARPE_GAP and correlation >= TIE_MIN_CORRELATION,
    }


def book_shift_null(
    path: BookPath, rates: FloatArray, *, min_shift_days: int = MIN_SHIFT_DAYS, bars_per_day: int = BARS_PER_DAY
) -> dict[str, object]:
    """The control: the Sharpe ratio at every whole-day shift from ``min_shift_days`` to the length minus that,
    against the unshifted one. ``unmet_share`` says how much of the gross held meets no bar of its symbol, as the
    book ran and on average over the shifts: the larger the second, the thinner the shifted books and the more the
    comparison favours the real one (the addendum's section 3)."""
    if min_shift_days < 1 or bars_per_day < 1:
        raise ShiftNullError("min_shift_days and bars_per_day are at least 1")
    n = int(path.close_times.shape[0])
    doubled = _doubled(path, rates)
    gross = np.abs(path.held)
    realised = annualized_sharpe(_shifted(path, doubled, 0))
    out: dict[str, object] = {
        "bars": n,
        "symbols": len(path.symbols),
        "realised_sharpe": realised,
        "engine_sharpe": annualized_sharpe(path.engine_returns),
        "tie": book_tie(path, rates),
        "gross_mean": float(np.mean(np.abs(path.held).sum(axis=0))),
        "cost_total": float(path.cost.sum()),
        "min_shift_days": min_shift_days,
        "unmet_share": {"realised": _unmet(gross, doubled, 0), "null_mean": None},
    }
    out["tied"] = bool(out["tie"]["tied"])  # type: ignore[index]
    first = min_shift_days * bars_per_day
    shifts = range(first, n - first + 1, bars_per_day)
    if len(shifts) == 0:
        out.update({"shifts": 0, "share_at_least": None})
        return out
    values = np.array([annualized_sharpe(_shifted(path, doubled, s)) for s in shifts], dtype=np.float64)
    unmet = [_unmet(gross, doubled, s) for s in shifts]
    out["unmet_share"]["null_mean"] = (  # type: ignore[index]
        None if any(u is None for u in unmet) else float(np.mean([u for u in unmet if u is not None]))
    )
    out.update(
        {
            "shifts": len(shifts),
            "share_at_least": float(np.mean(values >= realised)),
            "null_mean": float(values.mean()),
            "null_sd": float(values.std(ddof=1)) if values.shape[0] > 1 else 0.0,
            "null_quantiles": {q: float(np.quantile(values, float(q))) for q in ("0.05", "0.5", "0.95")},
        }
    )
    return out


def attribution_summary(side: BookSide, *, top: int = TOP_SYMBOLS) -> dict[str, object]:
    """Section 4: the symbols with the largest share of the summed hourly returns and the Sharpe ratio without each,
    the best and the worst calendar month and the Sharpe ratio without each, and whether the sign survives."""
    if side.symbols and side.contribution.shape[0] != len(side.symbols):
        raise ShiftNullError(f"{side.trial_id} was read without its attribution")
    returns = side.returns
    full = annualized_sharpe(returns)
    total = float(returns.sum())
    sums = side.contribution.sum(axis=1) if side.symbols else np.zeros(0)
    order = np.argsort(-np.abs(sums))[:top]
    symbols = [
        {
            "symbol": side.symbols[int(i)],
            "sum": float(sums[int(i)]),
            "share": float(sums[int(i)]) / total if total != 0.0 else None,
            "sharpe_without": annualized_sharpe(returns - side.contribution[int(i)]),
        }
        for i in order
    ]
    labels = np.array(ev.period_labels(side.close_times, "month"))
    months = sorted(set(labels.tolist()))
    by_month = {str(m): float(returns[labels == m].sum()) for m in months}
    out: dict[str, object] = {
        "sharpe": full,
        "sum_of_returns": total,
        "attribution_gap_usd": side.attribution_gap_usd,
        "top_symbols": symbols,
    }
    kept_symbols = all((float(str(s["sharpe_without"])) > 0.0) == (full > 0.0) for s in symbols)
    kept_months = True
    if len(months) > 1:
        best = max(by_month, key=lambda m: by_month[m])
        worst = min(by_month, key=lambda m: by_month[m])
        without = {m: annualized_sharpe(returns[labels != m]) for m in (best, worst)}
        out["best_month"] = {"month": best, "sum": by_month[best], "sharpe_without": without[best]}
        out["worst_month"] = {"month": worst, "sum": by_month[worst], "sharpe_without": without[worst]}
        kept_months = all((v > 0.0) == (full > 0.0) for v in without.values())
    out["sign_kept_without_any_top_symbol"] = kept_symbols
    out["sign_kept_without_best_or_worst_month"] = kept_months
    return out


__all__ = [
    "BARS_PER_DAY",
    "MIN_SHIFT_DAYS",
    "BookPath",
    "attribution_summary",
    "book_path",
    "book_shift_null",
    "book_tie",
    "funding_matrix",
    "shifted_book_returns",
]
