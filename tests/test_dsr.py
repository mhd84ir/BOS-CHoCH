"""Deflated Sharpe ratio and minimum backtest length against closed-form values (plan task E-19)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import stats

from cts.validation.dsr import (
    EULER_GAMMA,
    DsrError,
    deflated_sharpe_ratio,
    dsr_threshold,
    expected_max_sharpe,
    minimum_backtest_length_hours,
    minimum_backtest_length_years,
    probabilistic_sharpe_ratio,
    sample_moments,
    trial_sharpe_variance,
)


class TestClosedForms:
    def test_psr_of_zero_sharpe_against_zero_is_one_half(self) -> None:
        assert probabilistic_sharpe_ratio(0.0, 0.0, 1000, 0.0, 3.0) == pytest.approx(0.5)

    def test_psr_normal_case_matches_the_formula(self) -> None:
        sr, n = 0.02, 8760
        z = sr * math.sqrt(n - 1) / math.sqrt(1 - 0 * sr + (3 - 1) / 4 * sr * sr)
        assert probabilistic_sharpe_ratio(sr, 0.0, n, 0.0, 3.0) == pytest.approx(float(stats.norm.cdf(z)))
        # negative skew and fat tails lower the PSR for the same Sharpe
        assert probabilistic_sharpe_ratio(sr, 0.0, n, -1.0, 6.0) < probabilistic_sharpe_ratio(sr, 0.0, n, 0.0, 3.0)
        with pytest.raises(DsrError):
            probabilistic_sharpe_ratio(0.01, 0.0, 1, 0.0, 3.0)

    def test_expected_max_sharpe(self) -> None:
        assert expected_max_sharpe(1, 0.5) == 0.0 and expected_max_sharpe(10, 0.0) == 0.0
        n, v = 10, 0.04
        hand = math.sqrt(v) * (
            (1 - EULER_GAMMA) * stats.norm.ppf(1 - 1 / n) + EULER_GAMMA * stats.norm.ppf(1 - 1 / (n * math.e))
        )
        assert expected_max_sharpe(n, v) == pytest.approx(float(hand))
        assert expected_max_sharpe(100, v) > expected_max_sharpe(10, v) > 0
        with pytest.raises(DsrError):
            expected_max_sharpe(0, 0.1)

    def test_threshold_rule(self) -> None:
        assert dsr_threshold(100) == 0.05 and dsr_threshold(101) == 0.01 and dsr_threshold(1) == 0.05

    def test_trial_variance_in_per_period_units(self) -> None:
        v = trial_sharpe_variance([1.0, -1.0, 0.5, 2.0], periods=8760)
        assert v == pytest.approx(float(np.var([1.0, -1.0, 0.5, 2.0], ddof=1)) / 8760)
        with pytest.raises(DsrError):
            trial_sharpe_variance([1.0])

    def test_minimum_backtest_length(self) -> None:
        assert minimum_backtest_length_years(1, 1.0) == 0.0
        assert (
            minimum_backtest_length_years(10, 0.0) == math.inf and minimum_backtest_length_years(10, -1.0) == math.inf
        )
        n = 50
        num = (1 - EULER_GAMMA) * stats.norm.ppf(1 - 1 / n) + EULER_GAMMA * stats.norm.ppf(1 - 1 / (n * math.e))
        assert minimum_backtest_length_years(n, 1.0) == pytest.approx(float(num**2))
        assert minimum_backtest_length_years(n, 2.0) == pytest.approx(float(num**2) / 4)
        assert minimum_backtest_length_hours(n, 1.0) == pytest.approx(float(num**2) * 8760)


class TestDeflation:
    def test_more_trials_deflate_more(self) -> None:
        r = np.random.default_rng(1).normal(0.0004, 0.01, 8760)
        d1 = deflated_sharpe_ratio(r, n_trials=1, var_trial_sharpes_period=0.0)
        d10 = deflated_sharpe_ratio(r, n_trials=10, var_trial_sharpes_period=1.0 / 8760)
        d100 = deflated_sharpe_ratio(r, n_trials=100, var_trial_sharpes_period=1.0 / 8760)
        assert d1.dsr == pytest.approx(d1.psr_vs_zero) and d1.expected_max_sharpe_period == 0.0
        assert d1.dsr > d10.dsr > d100.dsr and d1.p_value < d10.p_value < d100.p_value
        assert d10.threshold == 0.05 and d100.threshold == 0.05
        d101 = deflated_sharpe_ratio(r, n_trials=101, var_trial_sharpes_period=1.0 / 8760)
        assert d101.threshold == 0.01
        assert d1.sharpe_annual == pytest.approx(d1.sharpe_period * math.sqrt(8760))
        assert d1.observations == 8760 and d1.to_dict()["n_trials"] == 1

    def test_synthetic_overfit_set_is_rejected_and_a_real_edge_survives(self) -> None:
        rng = np.random.default_rng(42)
        # 60 noise strategies: pick the best; its deflated Sharpe must not be significant
        n_obs, n_trials = 8760, 60
        sharpes = []
        best = None
        for _ in range(n_trials):
            r = rng.normal(0.0, 0.01, n_obs)
            s = float(np.mean(r) / np.std(r, ddof=1))
            sharpes.append(s * math.sqrt(8760))
            if best is None or s > best[0]:
                best = (s, r)
        assert best is not None
        var_period = float(np.var(sharpes, ddof=1)) / 8760
        d = deflated_sharpe_ratio(best[1], n_trials=n_trials, var_trial_sharpes_period=var_period)
        assert d.psr_vs_zero > 0.95, "the lucky winner looks significant before deflation"
        assert not d.passed and d.p_value > 0.05, "and is rejected after deflation"
        # a genuine edge (mean 0.0008 per hour on 1 % vol) survives the same deflation
        real = rng.normal(0.0008, 0.01, n_obs)
        e = deflated_sharpe_ratio(real, n_trials=n_trials, var_trial_sharpes_period=var_period)
        assert e.passed and e.p_value < 0.05

    def test_moments_of_a_constant_series(self) -> None:
        assert sample_moments(np.zeros(50)) == (0.0, 3.0)
        with pytest.raises(DsrError):
            deflated_sharpe_ratio(np.array([0.01]), n_trials=1, var_trial_sharpes_period=0.0)
