"""Stationary bootstrap (plan task E-19): block rules, interval selection, known behaviours."""

from __future__ import annotations

import math

import numpy as np
import pytest

from cts.analytics.metrics import annualized_sharpe
from cts.validation.bootstrap import (
    BootstrapError,
    Interval,
    autocorrelation_diagnostic,
    choose_block_length,
    max_drawdown_distribution,
    optimal_stationary_block,
    select_reported,
    sharpe_ci,
    sharpe_difference_ci,
    trade_level_sharpe_ci,
)

REPS = 300


def _iid(n: int = 3000, mean: float = 0.0, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).normal(mean, 0.01, n)


class TestBlockLength:
    def test_minimum_is_twice_the_settlement_interval(self) -> None:
        b = choose_block_length(_iid(), settlement_interval_bars=8)
        assert b.minimum == 16 and b.selected >= 16 and b.selected >= math.ceil(b.automatic)
        assert b.automatic >= 1.0

    def test_automatic_block_grows_with_dependence(self) -> None:
        rng = np.random.default_rng(3)
        eps = rng.normal(0, 0.01, 6000)
        ar = np.zeros_like(eps)
        for i in range(1, eps.size):
            ar[i] = 0.8 * ar[i - 1] + eps[i]
        assert optimal_stationary_block(ar) > optimal_stationary_block(eps)

    def test_constant_series_has_block_one_and_a_point_interval(self) -> None:
        zeros = np.zeros(500)
        assert optimal_stationary_block(zeros) == 1.0
        ci = sharpe_ci(zeros, reps=REPS)
        assert ci.lower == ci.upper == ci.point_estimate == 0.0 and ci.reported_from == "automatic"

    def test_short_or_bad_input_raises(self) -> None:
        with pytest.raises(BootstrapError):
            sharpe_ci(np.zeros(5), reps=REPS)
        with pytest.raises(BootstrapError):
            sharpe_ci(np.array([0.0, math.nan] + [0.01] * 20), reps=REPS)
        with pytest.raises(BootstrapError):
            sharpe_difference_ci(_iid(100), _iid(101), reps=REPS)


class TestSharpeIntervals:
    def test_zero_mean_noise_interval_covers_zero_and_positive_drift_excludes_it(self) -> None:
        noise = sharpe_ci(_iid(), reps=REPS, seed=5)
        assert noise.lower < 0.0 < noise.upper
        assert noise.observations == 3000 and noise.reps == REPS and noise.seed == 5 and noise.level == 0.95
        strong = sharpe_ci(_iid(mean=0.003), reps=REPS, seed=5)
        assert strong.lower > 0.0 and strong.point_estimate == pytest.approx(annualized_sharpe(_iid(mean=0.003)))

    def test_three_intervals_are_reported_and_the_rule_is_applied(self) -> None:
        ci = sharpe_ci(_iid(), reps=REPS)
        assert [i.block_length for i in ci.fixed] == [24, 168] and ci.automatic.block_length == ci.block.selected
        ref = next(i for i in ci.fixed if i.block_length == 168)
        if ci.automatic.width < 0.8 * ref.width:
            widest = max((ci.automatic, *ci.fixed), key=lambda i: i.width)
            assert ci.reported == widest and ci.reported_from == f"widest:{widest.block_length}"
        else:
            assert ci.reported == ci.automatic and ci.reported_from == "automatic"
        d = ci.to_dict()
        assert d["lower"] == ci.lower and d["block"]["minimum"] == 16 and len(d["fixed"]) == 2

    def test_widest_rule_on_hand_built_intervals(self) -> None:
        auto = Interval(16, -0.5, 0.5)  # width 1.0
        wide168 = Interval(168, -0.8, 0.9)  # width 1.7 → automatic is 41 % narrower: report the widest
        mid24 = Interval(24, -0.6, 0.6)
        reported, source = select_reported(auto, (mid24, wide168))
        assert reported == wide168 and source == "widest:168"
        # the widest need not be the 168-bar one
        wider24 = Interval(24, -1.0, 1.0)
        reported, source = select_reported(auto, (wider24, wide168))
        assert reported == wider24 and source == "widest:24"
        # within 20 % of the 168-bar width: the automatic interval stands
        close168 = Interval(168, -0.55, 0.6)  # width 1.15; 0.8 × 1.15 = 0.92 < 1.0
        assert select_reported(auto, (mid24, close168)) == (auto, "automatic")
        assert select_reported(auto, (mid24,)) == (auto, "automatic"), "no 168-bar reference: nothing to compare"

    def test_difference_interval_is_paired(self) -> None:
        a = _iid(mean=0.002, seed=11)
        b = a + 0.0005  # b is uniformly better by a constant: the difference has little spread
        ci = sharpe_difference_ci(a, b, reps=REPS, seed=11)
        assert ci.upper < 0.0, "A − B is negative on every resample"
        same = sharpe_difference_ci(a, a, reps=REPS)
        assert same.lower == same.upper == 0.0

    def test_trade_level_interval(self) -> None:
        pnls = np.random.default_rng(4).normal(5.0, 20.0, 120)
        ci = trade_level_sharpe_ci(pnls, reps=REPS)
        assert ci.lower < ci.point_estimate < ci.upper and ci.block.minimum == 2


class TestDrawdownDistribution:
    def test_percentiles_are_ordered_and_scaled(self) -> None:
        pnl = np.random.default_rng(7).normal(0.0, 10.0, 2000)
        dd = max_drawdown_distribution(pnl, 2000.0, reps=REPS, seed=7)
        assert dd.observed_usd > 0 and dd.p50_usd <= dd.p95_usd <= dd.p99_usd
        assert dd.p95_fraction_of_capital == pytest.approx(dd.p95_usd / 2000.0)
        assert dd.block_length >= 16 and dd.reps == REPS and dd.seed == 7
        zero = max_drawdown_distribution(np.zeros(100), 2000.0, reps=REPS)
        assert zero.observed_usd == zero.p95_usd == 0.0

    def test_bigger_losses_mean_a_bigger_p95(self) -> None:
        small = max_drawdown_distribution(np.random.default_rng(1).normal(0, 5.0, 2000), 2000.0, reps=REPS)
        large = max_drawdown_distribution(np.random.default_rng(1).normal(0, 20.0, 2000), 2000.0, reps=REPS)
        assert large.p95_usd > 2 * small.p95_usd


class TestAutocorrelationDiagnostic:
    def test_white_noise_acf_is_small_and_ar_acf_is_not(self) -> None:
        d = autocorrelation_diagnostic(_iid(5000), max_lag=168)
        assert len(d.lags) == 168 and abs(d.at(1)[0]) < 0.05 and d.ljung_box_q_168 < 250
        rng = np.random.default_rng(3)
        eps = rng.normal(0, 0.01, 5000)
        ar = np.zeros_like(eps)
        for i in range(1, eps.size):
            ar[i] = 0.7 * ar[i - 1] + eps[i]
        a = autocorrelation_diagnostic(ar, max_lag=168)
        assert a.at(1)[0] == pytest.approx(0.7, abs=0.05) and a.ljung_box_q_24 > 1000
        assert a.to_dict()["observations"] == 5000
