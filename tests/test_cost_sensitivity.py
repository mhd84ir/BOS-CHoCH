"""Cost sensitivity rule T5 (plan task E-19)."""

from __future__ import annotations

import pytest

from cts.analytics.cost_sensitivity import (
    CostPoint,
    CostSensitivityError,
    cost_table_markdown,
    evaluate_cost_sensitivity,
)


def _points(s05: float, s1: float, s2: float, s3: float) -> dict[float, CostPoint]:
    return {
        m: CostPoint(m, s, net_return=0.1, closed_trades=120, fees_usd=10.0)
        for m, s in zip((0.5, 1.0, 2.0, 3.0), (s05, s1, s2, s3), strict=True)
    }


def test_pass_and_fail_cases() -> None:
    ok = evaluate_cost_sensitivity(_points(1.4, 1.2, 0.7, 0.2))
    assert ok.passed and ok.passes_ratio and ok.passes_3x and ok.ratio_2x_over_1x == pytest.approx(0.7 / 1.2)
    assert ok.sharpe_slope_per_multiplier < 0
    ratio_fail = evaluate_cost_sensitivity(_points(1.4, 1.2, 0.5, 0.2))
    assert not ratio_fail.passes_ratio and ratio_fail.passes_3x and not ratio_fail.passed
    three_fail = evaluate_cost_sensitivity(_points(1.4, 1.2, 0.7, 0.0))
    assert three_fail.passes_ratio and not three_fail.passes_3x and not three_fail.passed
    boundary = evaluate_cost_sensitivity(_points(1.4, 1.0, 0.5, 0.01))
    assert boundary.passed, "2x exactly half of 1x passes (>=); 3x just above zero passes (>)"


def test_degenerate_and_missing() -> None:
    zero = evaluate_cost_sensitivity(_points(0.0, 0.0, 0.0, 0.0))
    assert zero.ratio_2x_over_1x is None and zero.passes_ratio and not zero.passes_3x
    negative = evaluate_cost_sensitivity(_points(-0.5, -1.0, -1.5, -2.0))
    assert not negative.passes_ratio  # −1.5 < 0.5 × (−1.0)
    with pytest.raises(CostSensitivityError):
        evaluate_cost_sensitivity({1.0: CostPoint(1.0, 1.0), 2.0: CostPoint(2.0, 0.6)})


def test_markdown_table() -> None:
    md = cost_table_markdown(evaluate_cost_sensitivity(_points(1.4, 1.2, 0.7, 0.2)))
    assert "| 0.5× | 1.400 |" in md and "| 3× | 0.200 |" in md and "overall PASS" in md
    d = evaluate_cost_sensitivity(_points(1.4, 1.2, 0.7, 0.2)).to_dict()
    assert d["points"][0]["multiplier"] == 0.5 and d["passed"] is True
