"""Metrics against known values (plan task E-19; matrix row "Statistics correctness")."""

from __future__ import annotations

import math
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import FillRecord, FundingRecord, PerBarRecord, RunArtifacts
from cts.analytics.metrics import (
    PERIODS_PER_YEAR,
    annualized_return,
    annualized_sharpe,
    autocorrelations,
    calmar_ratio,
    compute_run_metrics,
    exposure,
    hourly_returns,
    lo_adjusted_sharpe,
    lo_scaling_factor,
    max_drawdown,
    pnl_series,
    sharpe_per_period,
    sortino_ratio,
    tail_losses,
    trade_stats,
    trades_from_fills,
)
from tests.harness_helpers import ScriptedStrategy, run_synthetic
from tests.synthetic import random_walk_bars


def _fill(i: int, side: str, price: float, qty: float = 1.0, fee: float = 0.4, reduce_only: bool = False) -> FillRecord:
    return FillRecord(
        client_order_id=f"o{i}",
        fill_time_ms=i * 3_600_000,
        decision_time_ms=i * 3_600_000 - 1,
        side=side,
        price=price,
        quantity=qty,
        notional_usd=price * qty,
        fee_usd=fee,
        slippage_usd=0.2,
        reduce_only=reduce_only,
        is_liquidation=False,
        strategy_id="s",
        symbol="BTCUSDT",
    )


class TestReturnsAndSharpe:
    def test_hourly_returns_use_initial_equity_as_first_base(self) -> None:
        r = hourly_returns([2020.0, 2000.0, 2100.0], 2000.0)
        assert r.tolist() == pytest.approx([0.01, 2000 / 2020 - 1, 0.05])
        assert pnl_series([2020.0, 2000.0, 2100.0], 2000.0).tolist() == pytest.approx([20.0, -20.0, 100.0])
        with pytest.raises(ValueError):
            hourly_returns([1.0], 0.0)

    def test_constant_equity_has_sharpe_zero(self) -> None:
        r = hourly_returns([2000.0] * 50, 2000.0)
        assert annualized_sharpe(r) == 0.0 and lo_adjusted_sharpe(r) == 0.0 and sortino_ratio(r) == 0.0

    def test_sharpe_known_value(self) -> None:
        # returns alternate +1 % / −0.5 %: mean 0.0025, sample std known in closed form
        r = np.array([0.01, -0.005] * 100)
        mean = 0.0025
        sd = math.sqrt(np.sum((r - mean) ** 2) / (r.size - 1))
        assert sharpe_per_period(r) == pytest.approx(mean / sd)
        assert annualized_sharpe(r) == pytest.approx(mean / sd * math.sqrt(8760))
        assert annualized_sharpe(r, periods=252) == pytest.approx(mean / sd * math.sqrt(252))

    def test_lo_factor_is_sqrt_q_for_white_noise_and_matches_a_hand_sum(self) -> None:
        rng = np.random.default_rng(1)
        r = rng.normal(0, 0.01, 20_000)
        eta = lo_scaling_factor(r, q=8760, max_lag=168)
        # 168 sample autocorrelations of ±1/√n each enter the denominator with weight ≈ q, so the estimator is
        # noisy even for white noise (sd of Σρ ≈ √168/√n ≈ 0.09 here); the identity holds in expectation
        assert eta == pytest.approx(math.sqrt(8760), rel=0.15)
        assert lo_scaling_factor(r, q=8760, max_lag=1) == pytest.approx(math.sqrt(8760), rel=0.02)
        # hand computation of q / sqrt(q + 2 Σ (q − k) ρ_k) with the same autocorrelations
        small = np.array([0.01, 0.02, -0.01, 0.0, 0.015, -0.02, 0.01, 0.005])
        rho = autocorrelations(small, 3)
        centered = small - small.mean()
        denom = float(np.dot(centered, centered))
        expected_rho = [float(np.dot(centered[k:], centered[:-k])) / denom for k in (1, 2, 3)]
        assert rho.tolist() == pytest.approx(expected_rho)
        q = 4
        hand = q / math.sqrt(q + 2 * sum((q - k) * rho[k - 1] for k in (1, 2, 3)))
        assert lo_scaling_factor(small, q=q, max_lag=3, min_obs_per_lag=1) == pytest.approx(hand)
        assert lo_scaling_factor(small, q=q, max_lag=3) == pytest.approx(q / math.sqrt(q + 2 * (q - 1) * rho[0]))

    def test_positive_autocorrelation_lowers_the_lo_sharpe(self) -> None:
        rng = np.random.default_rng(2)
        eps = rng.normal(0, 0.01, 30_000)
        ar = np.zeros_like(eps)
        for i in range(1, eps.size):
            ar[i] = 0.5 * ar[i - 1] + eps[i]
        ar += 0.0005
        assert lo_adjusted_sharpe(ar) < annualized_sharpe(ar) * 0.8
        neg = np.zeros_like(eps)
        for i in range(1, eps.size):
            neg[i] = -0.5 * neg[i - 1] + eps[i]
        neg += 0.0005
        assert lo_adjusted_sharpe(neg) > annualized_sharpe(neg)

    def test_sortino_known_value(self) -> None:
        r = np.array([0.02, -0.01, 0.02, -0.01])
        downside = math.sqrt(np.mean(np.square(np.minimum(r, 0.0))))  # sqrt((0 + 1e-4 + 0 + 1e-4)/4)
        assert sortino_ratio(r, periods=1) == pytest.approx(0.005 / downside)
        assert sortino_ratio(np.array([0.01, 0.02, 0.03]), periods=1) == math.inf


class TestDrawdownAndAnnualisation:
    def test_max_drawdown_known(self) -> None:
        dd = max_drawdown([110.0, 120.0, 90.0, 95.0, 130.0, 100.0], 100.0)
        assert dd.max_drawdown_usd == 30.0 and dd.max_drawdown_fraction == pytest.approx(0.25)
        assert dd.peak_equity_usd == 120.0 and dd.peak_index == 1 and dd.trough_index == 2
        assert dd.duration_bars == 1
        flat = max_drawdown([100.0, 100.0], 100.0)
        assert flat.max_drawdown_usd == 0.0 and flat.max_drawdown_fraction == 0.0
        initial_peak = max_drawdown([80.0, 90.0], 100.0)
        assert initial_peak.max_drawdown_usd == 20.0 and initial_peak.peak_index == -1

    def test_annualized_return_and_calmar(self) -> None:
        assert annualized_return(0.1, PERIODS_PER_YEAR) == pytest.approx(0.1)
        assert annualized_return(0.1, PERIODS_PER_YEAR // 2) == pytest.approx(1.1**2 - 1)
        assert annualized_return(-1.5, 100) == -1.0
        assert calmar_ratio(0.2, 0.1) == pytest.approx(2.0)
        assert calmar_ratio(0.0, 0.0) == 0.0 and calmar_ratio(0.1, 0.0) == math.inf


class TestTrades:
    def test_episodes_fees_funding_and_reversal(self) -> None:
        fills = [
            _fill(1, "buy", 100.0),
            _fill(5, "sell", 110.0, reduce_only=True),  # trade 1: +10 gross − 0.8 fees − funding
            _fill(7, "sell", 100.0),
            _fill(9, "buy", 95.0, reduce_only=True),  # trade 2 (short): +5 gross
            _fill(10, "buy", 100.0),
            _fill(12, "sell", 90.0, qty=2.0),  # crosses zero: closes the long at 90 (−10) and opens a short
        ]
        funding = [
            FundingRecord(1 * 3_600_000, "BTCUSDT", 1e-4, 100.0, 1.0, 100.0, 0.01, "ok"),  # at the open fill: not ours
            FundingRecord(3 * 3_600_000, "BTCUSDT", 1e-4, 100.0, 1.0, 100.0, 0.02, "ok"),  # inside trade 1
            FundingRecord(5 * 3_600_000, "BTCUSDT", 1e-4, 100.0, 1.0, 100.0, 0.03, "ok"),  # at the closing fill: ours
            FundingRecord(8 * 3_600_000, "BTCUSDT", 1e-4, 100.0, -1.0, 100.0, -0.04, "ok"),  # short receives
            FundingRecord(14 * 3_600_000, "BTCUSDT", 1e-4, 100.0, -1.0, 100.0, 0.05, "ok"),  # the open short
        ]
        trades = trades_from_fills(fills, funding)
        assert [t.direction for t in trades] == ["long", "short", "long", "short"]
        t1, t2, t3, t4 = trades
        assert t1.gross_pnl_usd == pytest.approx(10.0) and t1.fees_usd == pytest.approx(0.8)
        assert t1.funding_usd == pytest.approx(0.05) and t1.net_pnl_usd == pytest.approx(10 - 0.8 - 0.05)
        assert t1.open_ms == 1 * 3_600_000 and t1.close_ms == 5 * 3_600_000 and t1.fills == 2
        assert t2.gross_pnl_usd == pytest.approx(5.0) and t2.funding_usd == pytest.approx(-0.04)
        assert t3.gross_pnl_usd == pytest.approx(-10.0) and t3.is_closed and t3.exit_price == 90.0
        assert not t4.is_closed and t4.quantity == 1.0 and t4.entry_price == 90.0 and t4.fees_usd == 0.0
        assert t4.funding_usd == pytest.approx(0.05)
        stats = trade_stats(trades)
        assert stats.closed_trades == 3 and stats.open_trades == 1
        assert stats.long_trades == 2 and stats.short_trades == 1
        assert stats.win_rate == pytest.approx(2 / 3)
        pnls = [t.net_pnl_usd for t in trades[:3]]
        assert stats.expectancy_usd == pytest.approx(sum(pnls) / 3)
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        assert stats.average_win_usd == pytest.approx(sum(wins) / 2)
        assert stats.average_loss_usd == pytest.approx(losses[0])
        assert stats.profit_factor == pytest.approx(sum(wins) / -losses[0])
        assert stats.average_bars_held == pytest.approx((4 + 2 + 2) / 3)

    def test_no_trades(self) -> None:
        stats = trade_stats([])
        assert stats.closed_trades == 0 and stats.win_rate is None and stats.profit_factor is None
        assert stats.expectancy_usd is None


class TestExposureAndTails:
    def test_exposure_and_tails(self) -> None:
        rows = [
            PerBarRecord(i * 3_600_000 + 3_599_999, "BTCUSDT", "s", "UNKNOWN", "long", q, 2000.0, 100.0)
            for i, q in enumerate([0.0, 10.0, 10.0, -10.0])
        ]
        e = exposure(rows)
        assert e.bars == 4 and e.long_bars == 2 and e.short_bars == 1
        assert e.exposure_fraction == 0.75 and e.capital_utilization == pytest.approx((0 + 0.5 + 0.5 + 0.5) / 4)
        r = np.array([0.01, -0.02, 0.005, -0.03, 0.0])
        times = [86_400_000 * (i // 2) + 3_600_000 * i for i in range(5)]  # two bars per UTC day
        t = tail_losses(r, times)
        assert t.worst_hour_return == -0.03 and t.worst_day_return == pytest.approx(-0.025)
        assert t.var_1pct <= -0.02 and t.es_1pct == pytest.approx(-0.03)


class TestOnRunArtifacts:
    def test_compute_run_metrics_on_a_synthetic_run(self, tmp_path: Path) -> None:
        bars = random_walk_bars(400, seed=17, vol=0.006, volume=Decimal("5000"))
        bt, result = run_synthetic(tmp_path, bars, trial_id="m")
        run = RunArtifacts.load(bt.out_dir)
        assert run.bars == 400 and run.trial_id == "m" and len(run.fills) == len(result.fills)
        m = compute_run_metrics(run)
        book_metrics = result.compute_metrics()
        assert m.final_equity_usd == pytest.approx(float(str(book_metrics["final_equity_usd"])))
        assert m.fees_usd == pytest.approx(float(str(book_metrics["fees_usd"])))
        assert m.funding_usd == pytest.approx(float(str(book_metrics["funding_usd"])))
        assert m.trades.closed_trades == book_metrics["closed_trades"], "the fill log reproduces the book's trade count"
        assert m.exposure.exposure_fraction == pytest.approx(float(str(book_metrics["exposure_fraction"])))
        # gross equity = net equity + fees + slippage: the zero-cost Sharpe is at least the net one here
        assert m.slippage_usd > 0 and run.gross_equity[-1] == pytest.approx(
            m.final_equity_usd + m.fees_usd + m.slippage_usd
        )
        assert m.gross_pnl_usd == pytest.approx(m.net_pnl_usd + m.fees_usd + m.funding_usd + m.slippage_usd)
        assert math.isfinite(m.sharpe_naive)
        assert math.isfinite(m.sharpe_lo) or math.isnan(m.sharpe_lo), "Lo is undefined, never wrong, on short samples"
        d = m.to_dict()
        assert d["trades"]["closed_trades"] == m.trades.closed_trades and d["bars"] == 400

    def test_buy_hold_metrics(self, tmp_path: Path) -> None:
        bars = random_walk_bars(120, seed=3, vol=0.004, volume=Decimal("5000"))
        bt, _ = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default", trial_id="bh")
        m = compute_run_metrics(RunArtifacts.load(bt.out_dir))
        assert m.trades.closed_trades == 0 and m.trades.open_trades == 1
        assert m.exposure.long_fraction == pytest.approx(119 / 120)
        assert m.funding_settlements_in_position == m.funding_paying_settlements  # positive rate, long pays
        assert m.funding_paying_share == 1.0

    def test_flat_run_is_all_zero(self, tmp_path: Path) -> None:
        bars = random_walk_bars(60, seed=3, volume=Decimal("5000"))
        bt, _ = run_synthetic(tmp_path, bars, strategy="flat", variant="default", trial_id="flat")
        m = compute_run_metrics(RunArtifacts.load(bt.out_dir))
        assert m.sharpe_naive == 0.0 and m.net_pnl_usd == 0.0 and m.max_drawdown_usd == 0.0
        assert m.fees_share_of_gross is None and m.exposure.exposure_fraction == 0.0

    def test_scripted_reversal_matches_the_book(self, tmp_path: Path) -> None:
        bars = random_walk_bars(60, seed=6, vol=0.002, volume=Decimal("5000"))
        strategy = ScriptedStrategy("BTCUSDT", {2: "long", 10: "short", 20: "flat", 30: "short", 40: "long"})
        bt, result = run_synthetic(tmp_path, bars, scripted=strategy)
        run = RunArtifacts.load(bt.out_dir)
        m = compute_run_metrics(run)
        # long (3→11), short (11→21, closed by the flat target), short (31→41) closed by the reversal, long open
        assert m.trades.closed_trades == result.compute_metrics()["closed_trades"] == 3
        assert m.trades.open_trades == 1 and m.trades.long_trades == 1 and m.trades.short_trades == 2
        assert [t.direction for t in trades_from_fills(run.fills)] == ["long", "short", "short", "long"]
