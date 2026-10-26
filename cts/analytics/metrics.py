"""Run metrics (plan task E-19; the statistics of plan G.5, HYPOTHESIS.md §8 preamble).

Everything is computed on **hourly simple returns of the equity curve**, ``r_t = E_t / E_{t−1} − 1``
with ``E_0`` the initial equity, annualised with 8,760 periods (a 24/7 market). "Sharpe" means the
naive annualised Sharpe ratio (mean / sample standard deviation × √8760, zero excess rate); the
Lo (2002) autocorrelation-adjusted Sharpe is reported alongside, with the autocorrelations
truncated at 168 lags (7 days) because the full 8,759-lag sum is noise. A constant equity curve
(the ``flat`` baseline) has Sharpe 0 by definition (HYPOTHESIS.md §5).

Trade statistics follow the closed-trade definition of HYPOTHESIS.md §1.3: a trade opens when the
position leaves zero and closes when it returns to zero; a reversal closes one trade and opens
the next. Per-trade PnL is price PnL − fees − funding settled while the trade was open. For a symbol
set (E-46) the trades are reconstructed per symbol (:func:`trades_by_symbol`; the closed symbol-trades of
docs/HYPOTHESIS_H3.md §1.5) and the statistics pool them. Two expectancies are reported: the **mean of
per-trade ratios** (``expectancy_fraction_of_notional``, H1's quantity, audit item 6) and the **ratio of
sums** (``expectancy_ratio_of_sums`` = Σ net PnL ÷ Σ entry notional of the closed trades), which is H3's E2
criterion (§1.5); every print labels which one it shows.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Final

import numpy as np

from cts.analytics.artifacts import FillRecord, FloatArray, FundingRecord, PerBarRecord, RunArtifacts
from cts.core.time import day_of

PERIODS_PER_YEAR: Final[int] = 8_760
LO_MAX_LAG: Final[int] = 168
ROUND_TRIP_COST_FRACTION: Final[float] = 2 * (0.0004 + 0.0002)  # HYPOTHESIS.md §8: 0.12 % of notional at 1×
#: A position below half the fills' quantity resolution (8 decimals) is flat: float sums of a position built from
#: several fills leave residues of about 1e-11 that must not open phantom trades (E-46; a fixed unit never did).
QUANTITY_EPSILON: Final[float] = 5e-9


# --------------------------------------------------------------------------------------
# return series
# --------------------------------------------------------------------------------------


def hourly_returns(equity: Sequence[float] | FloatArray, initial_equity: float) -> FloatArray:
    """``E_t / E_{t−1} − 1`` with ``E_0 = initial_equity``; one return per decision bar."""
    eq = np.asarray(equity, dtype=np.float64)
    if eq.ndim != 1:
        raise ValueError("equity must be one-dimensional")
    if initial_equity <= 0:
        raise ValueError("initial_equity must be positive")
    prev = np.concatenate(([initial_equity], eq[:-1]))
    if np.any(prev <= 0):
        raise ValueError("equity must stay positive to define simple returns")
    return eq / prev - 1.0


def pnl_series(equity: Sequence[float] | FloatArray, initial_equity: float) -> FloatArray:
    """``E_t − E_{t−1}`` in USD (additive under fixed unit notional, no compounding)."""
    eq = np.asarray(equity, dtype=np.float64)
    prev = np.concatenate(([initial_equity], eq[:-1]))
    return eq - prev


# --------------------------------------------------------------------------------------
# Sharpe, Sortino, drawdown, annualisation
# --------------------------------------------------------------------------------------


def sharpe_per_period(returns: FloatArray) -> float:
    """mean / sample std of the period returns; 0 when the series is constant or too short."""
    r = np.asarray(returns, dtype=np.float64)
    if r.size < 2:
        return 0.0
    sd = float(np.std(r, ddof=1))
    if sd == 0.0 or not math.isfinite(sd):
        return 0.0
    return float(np.mean(r)) / sd


def annualized_sharpe(returns: FloatArray, periods: int = PERIODS_PER_YEAR) -> float:
    """The naive annualised Sharpe ratio: ``sharpe_per_period × √periods``."""
    return sharpe_per_period(returns) * math.sqrt(periods)


def autocorrelations(returns: FloatArray, max_lag: int) -> FloatArray:
    """Sample autocorrelations ρ_1 … ρ_max_lag (biased estimator, as in Lo 2002); zeros when degenerate."""
    r = np.asarray(returns, dtype=np.float64)
    n = r.size
    out = np.zeros(max_lag, dtype=np.float64)
    if n < 3:
        return out
    centered = r - r.mean()
    denom = float(np.dot(centered, centered))
    if denom == 0.0:
        return out
    for k in range(1, min(max_lag, n - 1) + 1):
        out[k - 1] = float(np.dot(centered[k:], centered[:-k])) / denom
    return out


def lo_scaling_factor(
    returns: FloatArray, q: int = PERIODS_PER_YEAR, max_lag: int = LO_MAX_LAG, *, min_obs_per_lag: int = 10
) -> float:
    """Lo (2002) η(q) = q / √(q + 2 Σ_{k=1}^{q−1} (q − k) ρ_k), autocorrelations beyond ``max_lag`` taken as 0.

    For i.i.d. returns η(q) = √q and the adjusted Sharpe equals the naive one; positive
    autocorrelation lowers it, negative autocorrelation raises it. Lags are further truncated to
    ``n // min_obs_per_lag`` (a lag needs enough observations to be estimable). Returns ``nan`` when
    the denominator is not positive, which happens on short samples where the truncated sum of
    noisy autocorrelations is strongly negative; the adjustment is then undefined, not zero.
    """
    n = int(np.asarray(returns).size)
    lags = min(max_lag, q - 1, max(1, n // max(min_obs_per_lag, 1)))
    rho = autocorrelations(returns, lags)
    k = np.arange(1, rho.size + 1, dtype=np.float64)
    denom = q + 2.0 * float(np.sum((q - k) * rho))
    if denom <= 0.0:
        return math.nan
    return float(q / math.sqrt(denom))


def lo_adjusted_sharpe(returns: FloatArray, periods: int = PERIODS_PER_YEAR, max_lag: int = LO_MAX_LAG) -> float:
    """``sharpe_per_period × η(periods)``; ``nan`` when η is undefined (see :func:`lo_scaling_factor`)."""
    return sharpe_per_period(returns) * lo_scaling_factor(returns, periods, max_lag)


def sortino_ratio(returns: FloatArray, periods: int = PERIODS_PER_YEAR) -> float:
    """mean / downside deviation (root mean square of negative returns) × √periods; 0 for a constant series."""
    r = np.asarray(returns, dtype=np.float64)
    if r.size < 2:
        return 0.0
    downside = float(np.sqrt(np.mean(np.square(np.minimum(r, 0.0)))))
    mean = float(np.mean(r))
    if downside == 0.0:
        return 0.0 if mean == 0.0 else math.copysign(math.inf, mean)
    return mean / downside * math.sqrt(periods)


@dataclass(frozen=True, slots=True)
class Drawdown:
    max_drawdown_usd: float
    max_drawdown_fraction: float
    peak_equity_usd: float
    peak_index: int
    trough_index: int
    duration_bars: int  # bars from the peak to the trough


def max_drawdown(equity: Sequence[float] | FloatArray, initial_equity: float) -> Drawdown:
    """Largest peak-to-trough fall of the equity curve, the initial equity counting as the first peak."""
    eq = np.concatenate(([initial_equity], np.asarray(equity, dtype=np.float64)))
    peaks = np.maximum.accumulate(eq)
    dd = peaks - eq
    if dd.size == 0 or float(dd.max()) <= 0.0:
        return Drawdown(0.0, 0.0, float(eq[0]), 0, 0, 0)
    trough = int(np.argmax(dd))
    peak = int(np.argmax(eq[: trough + 1]))
    peak_value = float(eq[peak])
    return Drawdown(
        max_drawdown_usd=float(dd[trough]),
        max_drawdown_fraction=float(dd[trough] / peak_value) if peak_value > 0 else 0.0,
        peak_equity_usd=peak_value,
        peak_index=peak - 1,  # indices into the decision bars (−1 = the initial equity)
        trough_index=trough - 1,
        duration_bars=trough - peak,
    )


def annualized_return(total_return: float, n_periods: int, periods: int = PERIODS_PER_YEAR) -> float:
    """Geometric annualisation ``(1 + R)^(periods / n) − 1`` (stated with the 8,760 assumption)."""
    if n_periods <= 0:
        return 0.0
    base = 1.0 + total_return
    if base <= 0:
        return -1.0
    return float(base ** (periods / n_periods)) - 1.0


def calmar_ratio(annual_return: float, max_dd_fraction: float) -> float:
    if max_dd_fraction <= 0.0:
        return 0.0 if annual_return == 0.0 else math.copysign(math.inf, annual_return)
    return annual_return / max_dd_fraction


# --------------------------------------------------------------------------------------
# trades
# --------------------------------------------------------------------------------------


@dataclass(slots=True)
class Trade:
    direction: str  # long | short
    open_ms: int
    close_ms: int | None
    quantity: float
    entry_price: float
    exit_price: float | None
    gross_pnl_usd: float
    fees_usd: float
    funding_usd: float
    slippage_usd: float
    fills: int

    @property
    def net_pnl_usd(self) -> float:
        return self.gross_pnl_usd - self.fees_usd - self.funding_usd

    @property
    def is_closed(self) -> bool:
        return self.close_ms is not None

    @property
    def notional_usd(self) -> float:
        return self.quantity * self.entry_price


def trades_from_fills(fills: Sequence[FillRecord], funding: Sequence[FundingRecord] = ()) -> list[Trade]:
    """Position episodes from the fill log (HYPOTHESIS.md §1.3); funding settled while open is charged to the trade.

    Fills are processed in time order with an average entry price (the book's rule). A fill that
    crosses zero closes the trade and opens the next one at the fill price (its fee goes to the
    closing trade). A settlement at instant ``T`` belongs to the trade with ``open_ms < T ≤ close_ms``
    (the harness applies a settlement at a bar open before that bar's fills, so a trade opened at
    ``T`` does not pay it). The last trade may still be open (``close_ms is None``).
    """
    trades: list[Trade] = []
    current: Trade | None = None
    q = 0.0
    for f in sorted(fills, key=lambda x: x.fill_time_ms):  # stable: the log order of same-instant fills is kept
        signed = f.signed_quantity
        if abs(q) <= QUANTITY_EPSILON or current is None:
            current = Trade(
                direction="long" if signed > 0 else "short",
                open_ms=f.fill_time_ms,
                close_ms=None,
                quantity=abs(signed),
                entry_price=f.price,
                exit_price=None,
                gross_pnl_usd=0.0,
                fees_usd=f.fee_usd,
                funding_usd=0.0,
                slippage_usd=f.slippage_usd,
                fills=1,
            )
            q = signed
            continue
        if (q > 0) == (signed > 0):  # adding to the position
            total = abs(q) + abs(signed)
            current.entry_price = (abs(q) * current.entry_price + abs(signed) * f.price) / total
            current.quantity = total
            current.fees_usd += f.fee_usd
            current.slippage_usd += f.slippage_usd
            current.fills += 1
            q += signed
            continue
        closing = min(abs(q), abs(signed))
        direction = 1.0 if q > 0 else -1.0
        current.gross_pnl_usd += closing * (f.price - current.entry_price) * direction
        current.fees_usd += f.fee_usd
        current.slippage_usd += f.slippage_usd
        current.fills += 1
        remaining = q + signed
        if abs(remaining) <= QUANTITY_EPSILON:
            current.close_ms = f.fill_time_ms
            current.exit_price = f.price
            trades.append(current)
            current = None
            q = 0.0
        elif (remaining > 0) == (q > 0):  # partial reduce
            q = remaining
        else:  # crossed through zero: close, then open the remainder at the fill price
            current.close_ms = f.fill_time_ms
            current.exit_price = f.price
            trades.append(current)
            current = Trade(
                direction="long" if remaining > 0 else "short",
                open_ms=f.fill_time_ms,
                close_ms=None,
                quantity=abs(remaining),
                entry_price=f.price,
                exit_price=None,
                gross_pnl_usd=0.0,
                fees_usd=0.0,
                funding_usd=0.0,
                slippage_usd=0.0,
                fills=0,
            )
            q = remaining
    if current is not None:
        trades.append(current)
    for ev in funding:
        if ev.payment_usd == 0.0:
            continue
        for t in trades:
            end = math.inf if t.close_ms is None else t.close_ms
            if t.open_ms < ev.settlement_ms <= end:
                t.funding_usd += ev.payment_usd
                break
    return trades


def trades_by_symbol(fills: Sequence[FillRecord], funding: Sequence[FundingRecord] = ()) -> dict[str, list[Trade]]:
    """One :func:`trades_from_fills` reconstruction per symbol (the closed symbol-trades of HYPOTHESIS_H3.md §1.5)."""
    by_symbol: dict[str, list[FillRecord]] = {}
    for f in fills:
        by_symbol.setdefault(f.symbol, []).append(f)
    funding_by: dict[str, list[FundingRecord]] = {}
    for ev in funding:
        funding_by.setdefault(ev.symbol, []).append(ev)
    return {s: trades_from_fills(fs, funding_by.get(s, ())) for s, fs in sorted(by_symbol.items())}


@dataclass(frozen=True, slots=True)
class TradeStats:
    closed_trades: int
    open_trades: int
    win_rate: float | None
    average_win_usd: float | None
    average_loss_usd: float | None
    profit_factor: float | None
    expectancy_usd: float | None
    expectancy_fraction_of_notional: float | None  # the MEAN of per-trade ratios (H1; audit item 6)
    expectancy_ratio_of_sums: float | None  # Σ net PnL ÷ Σ entry notional (H3 §1.5, E2's criterion)
    average_bars_held: float | None
    median_bars_held: float | None
    gross_pnl_usd: float
    fees_usd: float
    funding_usd: float
    net_pnl_usd: float
    long_trades: int
    short_trades: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def trade_stats(trades: Sequence[Trade], *, interval_ms: int = 3_600_000) -> TradeStats:
    closed = [t for t in trades if t.is_closed]
    pnls = np.array([t.net_pnl_usd for t in closed], dtype=np.float64)
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    gross_profit = float(wins.sum()) if wins.size else 0.0
    gross_loss = float(-losses.sum()) if losses.size else 0.0
    held = np.array([(t.close_ms or t.open_ms) - t.open_ms for t in closed], dtype=np.float64) / interval_ms
    notionals = np.array([t.notional_usd for t in closed], dtype=np.float64)
    n = len(closed)
    profit_factor: float | None
    if n == 0:
        profit_factor = None
    elif gross_loss == 0.0:
        profit_factor = math.inf if gross_profit > 0 else 0.0
    else:
        profit_factor = gross_profit / gross_loss
    return TradeStats(
        closed_trades=n,
        open_trades=len(trades) - n,
        win_rate=float(wins.size / n) if n else None,
        average_win_usd=float(wins.mean()) if wins.size else None,
        average_loss_usd=float(losses.mean()) if losses.size else None,
        profit_factor=profit_factor,
        expectancy_usd=float(pnls.mean()) if n else None,
        expectancy_fraction_of_notional=float(np.mean(pnls / notionals)) if n and np.all(notionals > 0) else None,
        expectancy_ratio_of_sums=float(pnls.sum() / notionals.sum()) if n and float(notionals.sum()) > 0 else None,
        average_bars_held=float(held.mean()) if n else None,
        median_bars_held=float(np.median(held)) if n else None,
        gross_pnl_usd=float(sum(t.gross_pnl_usd for t in closed)),
        fees_usd=float(sum(t.fees_usd for t in closed)),
        funding_usd=float(sum(t.funding_usd for t in closed)),
        net_pnl_usd=float(pnls.sum()) if n else 0.0,
        long_trades=sum(1 for t in closed if t.direction == "long"),
        short_trades=sum(1 for t in closed if t.direction == "short"),
    )


# --------------------------------------------------------------------------------------
# exposure, turnover, tails, cost shares
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Exposure:
    bars: int
    long_bars: int
    short_bars: int
    exposure_fraction: float
    long_fraction: float
    short_fraction: float
    capital_utilization: float  # mean over bars of |position notional| / equity

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def exposure(per_bar: Sequence[PerBarRecord]) -> Exposure:
    n = len(per_bar)
    if n == 0:
        return Exposure(0, 0, 0, 0.0, 0.0, 0.0, 0.0)
    long_bars = sum(1 for r in per_bar if r.position_quantity > 0)
    short_bars = sum(1 for r in per_bar if r.position_quantity < 0)
    util = [
        abs(r.position_quantity) * r.close_usd / r.equity_usd
        for r in per_bar
        if r.equity_usd > 0 and math.isfinite(r.close_usd)
    ]
    return Exposure(
        bars=n,
        long_bars=long_bars,
        short_bars=short_bars,
        exposure_fraction=(long_bars + short_bars) / n,
        long_fraction=long_bars / n,
        short_fraction=short_bars / n,
        capital_utilization=float(np.mean(util)) if util else 0.0,
    )


@dataclass(frozen=True, slots=True)
class TailLosses:
    worst_hour_return: float
    worst_hour_close_time_ms: int | None
    worst_day_return: float
    worst_day: str | None
    var_1pct: float  # 1 % quantile of hourly returns (a loss is negative)
    es_1pct: float  # mean of the hourly returns at or below that quantile

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def tail_losses(returns: FloatArray, close_times: Sequence[int]) -> TailLosses:
    r = np.asarray(returns, dtype=np.float64)
    if r.size == 0:
        return TailLosses(0.0, None, 0.0, None, 0.0, 0.0)
    worst_i = int(np.argmin(r))
    by_day: dict[str, float] = {}
    for ret, ts in zip(r.tolist(), close_times, strict=True):
        key = day_of(int(ts))
        by_day[key] = by_day.get(key, 0.0) + float(ret)
    worst_day = min(by_day, key=lambda d: by_day[d])
    q = float(np.quantile(r, 0.01))
    tail = r[r <= q]
    return TailLosses(
        worst_hour_return=float(r[worst_i]),
        worst_hour_close_time_ms=int(close_times[worst_i]),
        worst_day_return=by_day[worst_day],
        worst_day=worst_day,
        var_1pct=q,
        es_1pct=float(tail.mean()) if tail.size else q,
    )


def share_of_gross(amount: float, gross_pnl: float) -> float | None:
    """``amount / |gross|`` (fees or funding as a share of the gross price PnL); ``None`` when gross is 0."""
    if gross_pnl == 0.0:
        return None
    return amount / abs(gross_pnl)


# --------------------------------------------------------------------------------------
# the whole set for one run
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunMetrics:
    trial_id: str
    bars: int
    hours: int
    initial_equity_usd: float
    final_equity_usd: float
    net_pnl_usd: float
    net_return: float
    gross_pnl_usd: float  # price PnL before fees, slippage and funding
    gross_return: float
    annualized_return: float
    arithmetic_annualized_return: float
    sharpe_naive: float
    sharpe_lo: float
    lo_scaling_factor: float
    gross_sharpe_naive: float  # on the zero-cost equity (fees and slippage added back; funding kept)
    sortino: float
    calmar: float
    max_drawdown_usd: float
    max_drawdown_fraction: float
    drawdown_duration_bars: int
    fees_usd: float
    slippage_usd: float
    funding_usd: float
    fees_share_of_gross: float | None
    slippage_share_of_gross: float | None
    funding_share_of_gross: float | None
    costs_share_of_gross: float | None  # fees + slippage
    traded_notional_usd: float
    turnover: float  # traded notional / initial equity
    turnover_per_year: float
    trades: TradeStats
    exposure: Exposure
    tails: TailLosses
    funding_settlements_in_position: int
    funding_paying_settlements: int
    funding_paying_share: float | None
    structure_events: int
    halted: bool
    extra: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["trades"] = self.trades.to_dict()
        d["exposure"] = self.exposure.to_dict()
        d["tails"] = self.tails.to_dict()
        finite = _finite(d)
        assert isinstance(finite, dict)
        return finite


def _finite(obj: object) -> object:
    """JSON cannot carry inf/nan: render them as strings."""
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_finite(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    return obj


def compute_run_metrics(run: RunArtifacts, *, periods: int = PERIODS_PER_YEAR) -> RunMetrics:
    initial = run.initial_equity_usd
    equity = run.equity
    n = run.bars
    returns = hourly_returns(equity, initial) if n else np.zeros(0)
    final = float(equity[-1]) if n else initial
    fees = float(run.fees_cum[-1]) if n else 0.0
    funding = float(run.funding_cum[-1]) if n else 0.0
    slippage = float(run.slippage_cum[-1]) if n else 0.0
    gross_pnl = final - initial + fees + funding + slippage  # price PnL at the bar opens (no slippage)
    gross_eq = run.gross_equity if n else equity
    gross_returns = hourly_returns(gross_eq, initial) if n else np.zeros(0)
    dd = max_drawdown(equity, initial)
    total_return = (final - initial) / initial
    ann = annualized_return(total_return, n, periods)
    if run.is_symbol_set:  # one reconstruction per symbol (§1.5), pooled
        trades = [t for ts in trades_by_symbol(run.fills, run.funding).values() for t in ts]
    else:
        trades = trades_from_fills(run.fills, run.funding)
    stats = trade_stats(trades)
    traded = float(sum(f.notional_usd for f in run.fills))
    in_pos = [f for f in run.funding if f.position_quantity != 0.0]
    paying = [f for f in in_pos if f.payment_usd > 0]
    return RunMetrics(
        trial_id=run.trial_id,
        bars=n,
        hours=n,
        initial_equity_usd=initial,
        final_equity_usd=final,
        net_pnl_usd=final - initial,
        net_return=total_return,
        gross_pnl_usd=gross_pnl,
        gross_return=gross_pnl / initial,
        annualized_return=ann,
        arithmetic_annualized_return=float(np.mean(returns)) * periods if n else 0.0,
        sharpe_naive=annualized_sharpe(returns, periods),
        sharpe_lo=lo_adjusted_sharpe(returns, periods),
        lo_scaling_factor=lo_scaling_factor(returns, periods) / math.sqrt(periods) if n else 1.0,
        gross_sharpe_naive=annualized_sharpe(gross_returns, periods),
        sortino=sortino_ratio(returns, periods),
        calmar=calmar_ratio(ann, dd.max_drawdown_fraction),
        max_drawdown_usd=dd.max_drawdown_usd,
        max_drawdown_fraction=dd.max_drawdown_fraction,
        drawdown_duration_bars=dd.duration_bars,
        fees_usd=fees,
        slippage_usd=slippage,
        funding_usd=funding,
        fees_share_of_gross=share_of_gross(fees, gross_pnl),
        slippage_share_of_gross=share_of_gross(slippage, gross_pnl),
        funding_share_of_gross=share_of_gross(funding, gross_pnl),
        costs_share_of_gross=share_of_gross(fees + slippage, gross_pnl),
        traded_notional_usd=traded,
        turnover=traded / initial,
        turnover_per_year=(traded / initial) * (periods / n) if n else 0.0,
        trades=stats,
        exposure=exposure(run.per_bar),
        tails=tail_losses(returns, run.close_times.tolist()),
        funding_settlements_in_position=len(in_pos),
        funding_paying_settlements=len(paying),
        funding_paying_share=(len(paying) / len(in_pos)) if in_pos else None,
        structure_events=run.structure_events,
        halted=bool(run.metrics.get("halted", False)),
        extra={
            "closed_trades_book": run.metrics.get("closed_trades"),
            "fills": len(run.fills),
            "cost_multiplier": run.cost_multiplier,
            "strategy_id": run.strategy_id,
            "run_kind": "symbol_set" if run.is_symbol_set else "single_symbol",
            # for a set, ``exposure`` is over symbol-bars (the portfolio's gross is in metrics.json)
            "exposure_unit": "symbol_bars" if run.is_symbol_set else "bars",
        },
    )


__all__ = [
    "LO_MAX_LAG",
    "PERIODS_PER_YEAR",
    "QUANTITY_EPSILON",
    "ROUND_TRIP_COST_FRACTION",
    "Drawdown",
    "Exposure",
    "RunMetrics",
    "TailLosses",
    "Trade",
    "TradeStats",
    "annualized_return",
    "annualized_sharpe",
    "autocorrelations",
    "calmar_ratio",
    "compute_run_metrics",
    "exposure",
    "hourly_returns",
    "lo_adjusted_sharpe",
    "lo_scaling_factor",
    "max_drawdown",
    "pnl_series",
    "share_of_gross",
    "sharpe_per_period",
    "sortino_ratio",
    "tail_losses",
    "trade_stats",
    "trades_by_symbol",
    "trades_from_fills",
]
