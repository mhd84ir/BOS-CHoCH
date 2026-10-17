"""Stratified metrics (plan task E-19): stratum PnL sums to total PnL; causal regime attribution; T8 slices."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.analytics.artifacts import PerBarRecord, RunArtifacts
from cts.analytics.stratified import DIMENSIONS, regime_slices, stratification_markdown, stratify, stratify_all
from tests.harness_helpers import run_synthetic
from tests.synthetic import random_walk_bars


def _rows() -> list[PerBarRecord]:
    spec = [
        # (regime at close, position at close, equity at close)
        ("UNKNOWN", 0.0, 2000.0),
        ("BULL_LOW_VOL", 1.0, 2010.0),  # bar earned +10 under the regime in force at the previous close (UNKNOWN)
        ("BULL_LOW_VOL", 1.0, 2030.0),  # +20 under BULL_LOW_VOL
        ("BEAR_HIGH_VOL", -1.0, 2025.0),  # −5 under BULL_LOW_VOL (label of the previous close)
        ("BEAR_HIGH_VOL", -1.0, 2040.0),  # +15 under BEAR_HIGH_VOL
        ("SIDEWAYS", 0.0, 2040.0),  # 0 under BEAR_HIGH_VOL
    ]
    return [
        PerBarRecord(i * 3_600_000 + 3_599_999, "BTCUSDT", "bos_choch/leg_following", reg, "none", q, eq, 100.0)
        for i, (reg, q, eq) in enumerate(spec)
    ]


class TestIdentity:
    def test_stratum_pnl_sums_to_total_pnl_in_every_dimension(self) -> None:
        rows = _rows()
        for dim in DIMENSIONS:
            s = stratify(rows, 2000.0, dim)
            assert sum(x.pnl_usd for x in s.strata) == pytest.approx(s.total_pnl_usd) == pytest.approx(40.0)
            assert sum(x.bars for x in s.strata) == s.bars == 6
            assert sum(x.share_of_bars for x in s.strata) == pytest.approx(1.0)

    def test_direction_uses_the_position_held_at_the_close(self) -> None:
        s = stratify(_rows(), 2000.0, "direction")
        assert s.keys == ("flat", "long", "short")
        assert s.get("long") is not None and s.get("long").pnl_usd == pytest.approx(30.0)  # type: ignore[union-attr]
        assert s.get("short").pnl_usd == pytest.approx(10.0)  # type: ignore[union-attr]
        assert s.get("flat").pnl_usd == pytest.approx(0.0) and s.get("flat").bars == 2  # type: ignore[union-attr]

    def test_regime_uses_the_label_of_the_previous_close(self) -> None:
        s = stratify(_rows(), 2000.0, "regime")
        assert s.get("UNKNOWN").pnl_usd == pytest.approx(10.0)  # type: ignore[union-attr]
        assert s.get("BULL_LOW_VOL").pnl_usd == pytest.approx(15.0)  # type: ignore[union-attr]
        assert s.get("BEAR_HIGH_VOL").pnl_usd == pytest.approx(15.0)  # type: ignore[union-attr]
        assert s.get("SIDEWAYS") is None, "the last label was never in force during a bar"
        md = stratification_markdown(s)
        assert "| BULL_LOW_VOL |" in md and "**total**" in md

    def test_symbol_and_strategy_strata(self) -> None:
        all_s = stratify_all(_rows(), 2000.0)
        assert all_s["symbol"].keys == ("BTCUSDT",) and all_s["strategy"].keys == ("bos_choch/leg_following",)
        with pytest.raises(ValueError):
            stratify(_rows(), 2000.0, "colour")


class TestRegimeSlices:
    def test_unknown_only_is_not_evaluable(self, tmp_path: Path) -> None:
        bars = random_walk_bars(200, seed=5, vol=0.006, volume=Decimal("5000"))
        bt, _ = run_synthetic(tmp_path, bars, trial_id="r")
        run = RunArtifacts.load(bt.out_dir)
        s = stratify(run.per_bar, run.initial_equity_usd, "regime")
        assert s.keys == ("UNKNOWN",)
        slices = regime_slices(s)
        assert not slices.evaluable and slices.passed is None and slices.unknown_share == 1.0

    def test_t8_rule(self) -> None:
        rows = []
        pattern = {"BULL_LOW_VOL": 0.001, "BULL_HIGH_VOL": 0.0005, "BEAR_LOW_VOL": 0.0002, "BEAR_HIGH_VOL": -0.0001}
        eq = 2000.0
        i = 0
        labels = list(pattern)
        for k in range(400):
            label = labels[k % 4]
            rows.append(PerBarRecord(i * 3_600_000, "S", "x", label, "none", 1.0, eq, 1.0))
            i += 1
            # the next bar's pnl is earned under `label`
            drift = pattern[label] * eq
            eq += drift * (1 if k % 3 else -0.5)
        s = stratify(rows, 2000.0, "regime")
        slices = regime_slices(s)
        assert slices.evaluable and slices.labelled_regimes == 4
        assert slices.passed == (slices.nonnegative_count >= 3 and (slices.minimum_sharpe or 0) >= -0.5)
        strict = regime_slices(s, min_nonnegative=5)
        assert strict.passed is False
        with pytest.raises(ValueError):
            regime_slices(stratify(rows, 2000.0, "direction"))
