"""E-71 Phase 4: random entries at the same exposure (``docs/E71_PROTOCOL.md`` section 12).

The question for a rule's result: is it the **timing** of its positions, or would the same positions, with the same
sizes, holding times and turnover, have earned as much at other times? The control keeps a run's position path
exactly and moves it against the coin's returns: for a shift of τ bars the path is laid over the return series
rotated by τ (the series is joined end to start by its *returns*, so no price jump is invented). Every τ from 720
hours to the series length minus 720 gives one result; the share of them at least as good as the unshifted one is
what the control reports. Every coin of a pooled series is rotated by the same τ, so what the coins share at a
close stays shared.

One shifted result is computed without the engine, from four per-bar arrays of a coin (its closes, the signed
exposure the run held during each bar, the funding rate settled at each bar's open, and the run's own fee and
slippage rates). It follows the simulator's own arithmetic (``cts/execution/sim.py``):

* a trade entered at the open of bar ``a`` and left at the open of bar ``b`` holds bars ``a … b−1``. Its fill price
  is the previous close moved by the slippage, ``E = S[a−1] · (1 ± s)``; its quantity is its notional over that
  price, so with ``z`` its notional at the fill over the unit it earns ``± z · (S[t] − S[t−1]) / E`` per unit on
  each bar it holds;
* it pays the slippage and the fee of its entry (``z · s / (1 ± s)`` and ``z · f``) and of its exit (the exit
  valued at the previous close moved by the slippage), and at each settlement it is carried into,
  ``± z · S[t−1] / E · rate`` (a long pays a positive rate; the harness settles at a bar's open before that bar's
  fills, so the position of the bar before pays);
* a position still open at the last bar pays no exit, as in the engine.

Kept under a shift: every trade's bars, its side and ``z``, its notional at entry. What the calculation does not
have: the open of a bar is taken as the previous close (the artifacts hold closes), a fill is not clamped to the
bar's range, funding is valued at the close and not at the mark, and a position whose size changes without passing
through flat is costed as an exit and an entry. :func:`tie` therefore measures, at zero shift, how far the
calculation is from the engine's own series, and :func:`shift_null` reports ``tied`` false when any coin is
farther than the two bounds below, which were written before any run was read. The tests check the calculation
against the engine bar by bar, at zero shift and on bars rotated the same way.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.core.types import Direction

IntArray = ev.IntArray
BoolArray = NDArray[np.bool_]

MIN_SHIFT_BARS: Final[int] = 720
#: a quantity below this is flat (float residue of Decimal quantities)
QUANTITY_EPSILON: Final[float] = 5e-9
#: the tie of a coin: the annualised Sharpe ratios of the calculation and of the engine at zero shift differ by at
#: most this, and the two series correlate at least this much
TIE_MAX_SHARPE_GAP: Final[float] = 0.02
TIE_MIN_CORRELATION: Final[float] = 0.999


class ShiftNullError(RuntimeError):
    """The artifacts do not describe the same coin and closes, or a series cannot be rotated."""


@dataclass(frozen=True, slots=True)
class CoinSeries:
    """One coin of a run, bar by bar."""

    symbol: str
    close_times: IntArray
    closes: FloatArray
    exposure: FloatArray  # signed size held during each bar: ± notional at the entry fill over the unit; 0 when flat
    funding_rate: FloatArray  # the rate settled at the open of each bar; 0 where no settlement falls
    fee_rate: float
    slippage_rate: float
    engine_returns: FloatArray  # the run's own unit-notional returns, for the tie

    def __post_init__(self) -> None:
        n = self.close_times.shape[0]
        for name in ("closes", "exposure", "funding_rate", "engine_returns"):
            if getattr(self, name).shape[0] != n:
                raise ShiftNullError(f"{self.symbol}: {name} has {getattr(self, name).shape[0]} bars, not {n}")
        if n < 2 or not bool(np.all(self.closes > 0.0)):
            raise ShiftNullError(f"{self.symbol}: a series needs at least two bars with positive closes")


def exposure_path(quantity: FloatArray, closes: FloatArray, unit_usd: float, slippage_rate: float) -> FloatArray:
    """The signed size of each bar's position: its quantity times the modelled fill price of its entry (the close
    before the entry bar moved by the slippage), over the unit, held constant until the quantity changes (the
    allocator sizes at entry and never trims)."""
    n = quantity.shape[0]
    out = np.zeros(n, dtype=np.float64)
    size = 0.0
    for t in range(n):
        q = float(quantity[t])
        if abs(q) < QUANTITY_EPSILON:
            size = 0.0
        elif t == 0 or abs(q - float(quantity[t - 1])) > QUANTITY_EPSILON:
            before = float(closes[t - 1] if t > 0 else closes[0])
            size = q * before * (1.0 + (slippage_rate if q > 0 else -slippage_rate)) / unit_usd
        out[t] = size
    return out


def funding_by_bar(close_times: IntArray, settlements: Sequence[tuple[int, float]]) -> FloatArray:
    """The rate settled at the open of each bar: a settlement at instant ``s`` belongs to the bar that closes first
    after it. Two settlements in one bar add."""
    out = np.zeros(close_times.shape[0], dtype=np.float64)
    for instant, rate in settlements:
        index = int(np.searchsorted(close_times, instant, side="left"))
        if index < out.shape[0]:
            out[index] += rate
    return out


def unit_of(run: RunArtifacts) -> float:
    """``params.unit_notional_usd`` of the run's configuration: the unit its series are per."""
    params = run.config.get("params")
    unit = params.get("unit_notional_usd") if isinstance(params, dict) else None
    if unit is None:
        raise ShiftNullError(f"{run.trial_id}: no unit_notional_usd in its params")
    return float(str(unit))


def run_path(symbol: str, run: RunArtifacts, unit_usd: float) -> tuple[FloatArray, FloatArray, float, float]:
    """The closes of ``symbol`` in ``run``, the exposure path the run held, and its slippage and fee rates."""
    rows = run.per_bar_by_symbol().get(symbol)
    if not rows or [r.close_time_ms for r in rows] != run.close_times.tolist():
        raise ShiftNullError(f"{run.trial_id}: the per-bar rows of {symbol} do not cover its closes")
    closes = np.array([r.close_usd for r in rows], dtype=np.float64)
    quantity = np.array([r.position_quantity for r in rows], dtype=np.float64)
    execution = run.config.get("execution")
    if not isinstance(execution, dict):
        raise ShiftNullError(f"{run.trial_id}: config.json has no execution block")
    multiplier = run.cost_multiplier
    slippage = float(str(execution["slippage_rate"])) * multiplier
    fee = float(str(execution["taker_fee_rate"])) * multiplier
    return closes, exposure_path(quantity, closes, unit_usd, slippage), slippage, fee


def coin_series(symbol: str, run: RunArtifacts, market: RunArtifacts, unit_usd: float) -> CoinSeries:
    """The series of ``run`` for the control. ``market`` is a run of the same coin and window that was in a position
    at every settlement (the signal-level buy-and-hold run): its funding events carry the rates, because a run logs
    a settlement only when it holds a position."""
    closes, exposure, slippage, fee = run_path(symbol, run, unit_usd)
    if market.close_times.tolist() != run.close_times.tolist():
        raise ShiftNullError(f"{run.trial_id} and {market.trial_id} differ in their closes")
    return CoinSeries(
        symbol=symbol,
        close_times=run.close_times,
        closes=closes,
        exposure=exposure,
        funding_rate=funding_by_bar(run.close_times, [(f.settlement_ms, f.rate) for f in market.funding]),
        fee_rate=fee,
        slippage_rate=slippage,
        engine_returns=ev.run_returns(run, unit_usd=unit_usd),
    )


def replay_schedule(close_times: IntArray, exposure: FloatArray, shift: int) -> dict[int, tuple[Direction, float]]:
    """The path moved ``shift`` bars later, as decisions for an engine run on the same bars: bar ``u`` holds what the
    path held at bar ``u − shift`` (modulo the length), so the path meets the returns it meets in
    :func:`shifted_returns` at the same shift, away from the two seams. The key is the close before the bar, where
    the engine decides; bar 0 holds nothing because nothing is decided before it. Flat bars have no entry."""
    n = int(close_times.shape[0])
    rolled = np.roll(exposure, shift % n)
    out: dict[int, tuple[Direction, float]] = {}
    for u in range(1, n):
        z = float(rolled[u])
        if z != 0.0:
            side: Direction = "long" if z > 0 else "short"
            out[int(close_times[u - 1])] = (side, min(1.0, abs(z)))
    return out


def replayed_series(series: CoinSeries, shift: int, engine_returns: FloatArray | None = None) -> CoinSeries:
    """``series`` with its path moved as :func:`replay_schedule` moves it (bar 0 flat): what an engine run of that
    schedule holds, for the tie of a replay run against the calculation."""
    rolled = np.roll(series.exposure, shift % int(series.closes.shape[0]))
    rolled[0] = 0.0
    return CoinSeries(
        symbol=series.symbol,
        close_times=series.close_times,
        closes=series.closes,
        exposure=rolled,
        funding_rate=series.funding_rate,
        fee_rate=series.fee_rate,
        slippage_rate=series.slippage_rate,
        engine_returns=series.engine_returns if engine_returns is None else engine_returns,
    )


@dataclass(frozen=True, slots=True)
class _Prepared:
    """What does not depend on the shift. The return and rate series are held twice over, so a rotation is a slice."""

    bars: int
    returns: FloatArray  # close-to-close simple returns, 0 for the first bar; twice over
    funding_rate: FloatArray  # twice over
    held: BoolArray
    trade_of_bar: IntArray  # the index of the trade holding each bar; 0 when flat (masked by ``held``)
    carried: BoolArray  # a position was held during the bar before
    trade_before: IntArray  # the trade of the bar before; 0 when none
    entry_bar: IntArray  # per trade
    closed: BoolArray  # per trade: it ends inside the series
    exit_bar: IntArray  # per closed trade
    signed_size: FloatArray  # per trade: ± z
    direction: FloatArray  # per trade: ± 1
    entry_cost: FloatArray  # per bar: the entry slippage and fee of the trade entered at that bar (never shifts)
    fee_rate: float
    slippage_rate: float


def _prepare(series: CoinSeries) -> _Prepared:
    closes, exposure = series.closes, series.exposure
    n = int(closes.shape[0])
    returns = np.zeros(n, dtype=np.float64)
    returns[1:] = closes[1:] / closes[:-1] - 1.0
    trade_of_bar = np.zeros(n, dtype=np.int64)
    entries: list[int] = []
    exits: list[int] = []
    sizes: list[float] = []
    for t in range(n):
        e = float(exposure[t])
        if e == 0.0:
            continue
        if t == 0 or float(exposure[t - 1]) != e:
            entries.append(t)
            sizes.append(e)
            exits.append(n)
        trade_of_bar[t] = len(entries) - 1
        if t + 1 < n and float(exposure[t + 1]) != e:
            exits[-1] = t + 1
    signed = np.array(sizes, dtype=np.float64)
    direction = np.sign(signed)
    s, f = series.slippage_rate, series.fee_rate
    entry_bar = np.array(entries, dtype=np.int64)
    entry_cost = np.zeros(n, dtype=np.float64)
    np.subtract.at(entry_cost, entry_bar, np.abs(signed) * (s / (1.0 + direction * s) + f))
    held = exposure != 0.0
    exit_bar = np.array(exits, dtype=np.int64)
    closed = exit_bar < n
    return _Prepared(
        bars=n,
        returns=np.concatenate((returns, returns)),
        funding_rate=np.concatenate((series.funding_rate, series.funding_rate)),
        held=held,
        trade_of_bar=trade_of_bar,
        carried=np.concatenate(([False], held[:-1])),
        trade_before=np.concatenate(([0], trade_of_bar[:-1])),
        entry_bar=entry_bar,
        closed=closed,
        exit_bar=exit_bar[closed],
        signed_size=signed,
        direction=direction,
        entry_cost=entry_cost,
        fee_rate=f,
        slippage_rate=s,
    )


def _shifted(p: _Prepared, shift: int) -> FloatArray:
    n = p.bars
    if p.entry_bar.shape[0] == 0:
        return np.zeros(n, dtype=np.float64)
    path = np.cumprod(1.0 + p.returns[shift : shift + n])  # the synthetic close of each bar, from a close of 1
    before = np.concatenate(([1.0], path[:-1]))  # the synthetic close before each bar
    rate = p.funding_rate[shift : shift + n]
    entry_price = before[p.entry_bar] * (1.0 + p.direction * p.slippage_rate)  # per trade
    per_price = p.signed_size / entry_price  # per trade: the signed quantity per unit
    out = np.where(p.held, per_price[p.trade_of_bar] * (path - before), 0.0) + p.entry_cost
    # the exit of every trade that ends inside the series: slippage and fee, valued at the close before the exit bar
    cost = p.slippage_rate + p.fee_rate * (1.0 - p.direction[p.closed] * p.slippage_rate)
    np.subtract.at(out, p.exit_bar, np.abs(per_price[p.closed]) * cost * before[p.exit_bar])
    # funding: the settlement at the open of a bar is paid by the position held during the bar before
    out -= np.where(p.carried, per_price[p.trade_before] * before * rate, 0.0)
    return np.asarray(out, dtype=np.float64)


def shifted_returns(series: CoinSeries, shift: int) -> FloatArray:
    """The run's unit-notional returns with its position path laid over the returns rotated by ``shift`` bars:
    bar ``t`` of the path meets the return of bar ``t + shift`` (modulo the length)."""
    return _shifted(_prepare(series), shift % int(series.closes.shape[0]))


def tie(series: CoinSeries) -> dict[str, object]:
    """At zero shift: the calculation against the engine's own series, and whether the two are within the bounds."""
    computed = shifted_returns(series, 0)
    engine = series.engine_returns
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


def shift_null(coins: Sequence[CoinSeries], *, min_shift: int = MIN_SHIFT_BARS, step: int = 1) -> dict[str, object]:
    """The control on the pooled equal-weight series of ``coins``, which must share their closes: the Sharpe ratio of
    every ``step``-th shift from ``min_shift`` to the length minus ``min_shift``, against the unshifted one."""
    if not coins:
        raise ShiftNullError("no coin")
    if min_shift < 1 or step < 1:
        raise ShiftNullError("min_shift and step are at least 1")
    n = int(coins[0].close_times.shape[0])
    for coin in coins:
        if coin.close_times.tolist() != coins[0].close_times.tolist():
            raise ShiftNullError(f"{coin.symbol} and {coins[0].symbol} differ in their closes: align them first")
    prepared = [_prepare(c) for c in coins]

    def pooled(shift: int) -> float:
        total = np.zeros(n, dtype=np.float64)
        for p in prepared:
            total += _shifted(p, shift)
        return annualized_sharpe(total / len(prepared))

    ties = {c.symbol: tie(c) for c in coins}
    realised = pooled(0)
    out: dict[str, object] = {
        "coins": [c.symbol for c in coins],
        "bars": n,
        "realised_sharpe": realised,
        "engine_sharpe": annualized_sharpe(np.mean([c.engine_returns for c in coins], axis=0)),
        "ties": ties,
        "tied": all(bool(t["tied"]) for t in ties.values()),
        "exposure_mean_abs": float(np.mean([np.mean(np.abs(c.exposure)) for c in coins])),
        "trades": int(sum(p.entry_bar.shape[0] for p in prepared)),
        "min_shift": min_shift,
        "step": step,
    }
    shifts = range(min_shift, n - min_shift + 1, step)
    if len(shifts) == 0:
        out.update({"shifts": 0, "share_at_least": None})
        return out
    values = np.array([pooled(s) for s in shifts], dtype=np.float64)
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


def on_common_closes(coins: Sequence[CoinSeries]) -> list[CoinSeries]:
    """The coins on the union of their closes. At a close where a coin has no bar it keeps its last close (a return
    of zero) and its last exposure, and has no funding and no engine return; before its first bar it is flat at its
    first close. So every coin has the same number of bars."""
    union = np.unique(np.concatenate([c.close_times for c in coins]))
    out: list[CoinSeries] = []
    for c in coins:
        if c.close_times.shape[0] == union.shape[0]:
            out.append(c)
            continue
        last = np.searchsorted(c.close_times, union, side="right") - 1  # the coin's last bar at or before each close
        listed = last >= 0
        at = np.clip(last, 0, None)
        own = np.zeros(union.shape[0], dtype=bool)
        own[np.searchsorted(union, c.close_times)] = True
        out.append(
            CoinSeries(
                symbol=c.symbol,
                close_times=union,
                closes=c.closes[at],
                exposure=np.where(listed, c.exposure[at], 0.0),
                funding_rate=np.where(own, c.funding_rate[at], 0.0),
                fee_rate=c.fee_rate,
                slippage_rate=c.slippage_rate,
                engine_returns=np.where(own, c.engine_returns[at], 0.0),
            )
        )
    return out


__all__ = [
    "MIN_SHIFT_BARS",
    "TIE_MAX_SHARPE_GAP",
    "TIE_MIN_CORRELATION",
    "CoinSeries",
    "ShiftNullError",
    "coin_series",
    "exposure_path",
    "funding_by_bar",
    "on_common_closes",
    "replay_schedule",
    "replayed_series",
    "run_path",
    "shift_null",
    "shifted_returns",
    "tie",
    "unit_of",
]
