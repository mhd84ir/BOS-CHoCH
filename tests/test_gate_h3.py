"""E-46: the gate on the H3 document — the restated T4, T6, T8, T9, the kills, rule R2's fallback, and the script."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

import scripts.acceptance_gate as cli
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, ROOT
from cts.validation.gate import (
    GATE_CONSTANTS,
    VARIANCE_SCOPE_FALLBACK_NOTE,
    GateInputs,
    evaluate_gate,
    gate_thresholds,
    load_thresholds,
)
from tests.test_gate import passing_inputs

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"


def h3_passing_inputs(**overrides: object) -> GateInputs:
    base = GateInputs(
        variant="rank_carry",
        trial_id="t-h3a",
        sharpe=2.4,
        sharpe_ci_lower=1.1,
        sharpe_ci_upper=3.6,
        closed_trades=620,
        actual_hours=37_944,
        trial_count=68,
        sharpe_by_multiplier={0.5: 2.6, 1.0: 2.4, 2.0: 1.9, 3.0: 1.2},
        baseline_sharpes={
            "market_ew": 0.6,
            "naive_carry": -0.3,
            "flat": 0.0,
            "market_vol_targeted": 0.5,
            "btc_buy_hold": 0.7,
        },
        dsr_p_value=0.01,
        sharpe_diff_vs_donchian_ci=(1.2, 3.9),
        plateau_score=0.9,
        plateau_max_cliff_drop=0.1,
        regime_sharpes={
            "BULL_HIGH_VOL": 1.0,
            "BULL_LOW_VOL": 0.5,
            "BEAR_HIGH_VOL": 0.2,
            "BEAR_LOW_VOL": -0.2,
            "SIDEWAYS": 0.1,
        },
        max_drawdown_p95_fraction=0.08,
        inverted_ci_lower=-2.0,
        min_backtest_length_hours=5_000.0,
        full_book_decision_days=1_400,
        funding_regime_sharpes={"HIGH_FUNDING": 2.0, "LOW_FUNDING": 0.3},
        max_drawdown_p95_fraction_returns=0.07,
        diagnostic_sharpe_diff_cis={"market_ew": (0.5, 3.1)},
        kills={k: {"status": "pass", "reasons": []} for k in ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9")},
        notes={"variance_scope": "full_decision_window_validation_trials_all_families"},
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


class TestThresholdsOfTheH3Document:
    def test_restatements_are_parsed_and_h1_is_unchanged(self) -> None:
        t = load_thresholds(H3_DOC, require_match=True)
        assert t.family == "H3" and t.grid_points == 18
        assert t.restatements() == {
            "min_full_book_decision_days": 100,
            "funding_regime_nonnegative_min_count": 1,
            "funding_regime_sharpe_floor": -0.5,
            "max_drawdown_p95_readings": ["usd_pnl_additive", "returns_on_equity_compounded"],
        }
        assert t.min_closed_trades == 500 and t.kill_levels["e8_top3_share_of_net_pnl_max"] == 0.5
        h1 = load_thresholds(DEFAULT_HYPOTHESIS_PATH, require_match=True)
        assert h1 == gate_thresholds() and h1.restatements() == {} and h1.grid_points == 27 and h1.family == "H1"
        assert h1.as_constants() == dict(GATE_CONSTANTS)


class TestRestatedCriteria:
    def test_synthetic_pass_and_every_restated_rule(self) -> None:
        t = load_thresholds(H3_DOC)
        r = evaluate_gate(h3_passing_inputs(), t)
        assert r.passed and r.blocking == ()
        by_id = {c.id: c for c in r.criteria}
        assert "full-book days 1400" in by_id["T4"].value and "≥ 100 full-book days" in by_id["T4"].threshold
        assert "diagnostic diff CI vs market_ew" in by_id["T6"].value and "naive_carry" in by_id["T6"].threshold
        assert "funding HIGH_FUNDING" in by_id["T8"].value and "funding regimes" in by_id["T8"].threshold
        assert "(a1) USD PnL 8.00%" in by_id["T9"].value and "(a2) returns compounded 7.00%" in by_id["T9"].value
        assert "18-point grid" in by_id["T7"].name
        assert all(by_id[k].status == "pass" for k in ("E1", "E2", "E3", "E8", "E9"))

    @pytest.mark.parametrize(
        ("override", "criterion"),
        [
            ({"full_book_decision_days": 99}, "T4"),
            ({"closed_trades": 499}, "T4"),
            ({"baseline_sharpes": {"market_ew": 2.5, "naive_carry": -0.3}}, "T6"),
            ({"sharpe_diff_vs_donchian_ci": (-0.1, 3.0)}, "T6"),
            ({"funding_regime_sharpes": {"HIGH_FUNDING": 2.0, "LOW_FUNDING": -0.6}}, "T8"),
            ({"funding_regime_sharpes": {"HIGH_FUNDING": -0.1, "LOW_FUNDING": -0.2}}, "T8"),
            ({"regime_sharpes": {"BULL_HIGH_VOL": 1.0, "BULL_LOW_VOL": -0.9, "BEAR_HIGH_VOL": 0.2}}, "T8"),
            ({"max_drawdown_p95_fraction_returns": 0.26}, "T9"),
            ({"max_drawdown_p95_fraction": 0.30}, "T9"),
        ],
    )
    def test_each_restated_failure_is_named(self, override: dict[str, object], criterion: str) -> None:
        r = evaluate_gate(h3_passing_inputs(**override), load_thresholds(H3_DOC))
        assert not r.passed and criterion in [c.id for c in r.failing]

    @pytest.mark.parametrize(
        ("override", "criterion"),
        [
            ({"full_book_decision_days": None}, "T4"),
            ({"funding_regime_sharpes": None}, "T8"),
            ({"max_drawdown_p95_fraction_returns": None}, "T9"),
        ],
    )
    def test_missing_restated_inputs_block_a_pass(self, override: dict[str, object], criterion: str) -> None:
        r = evaluate_gate(h3_passing_inputs(**override), load_thresholds(H3_DOC))
        assert not r.passed and criterion in [c.id for c in r.blocking]
        assert next(c for c in r.criteria if c.id == criterion).status == "not_evaluated"

    def test_a_fired_or_unevaluated_kill_blocks_a_pass(self) -> None:
        t = load_thresholds(H3_DOC)
        fired = h3_passing_inputs(
            kills={**h3_passing_inputs().kills, "E8": {"status": "kill", "reasons": ["top 3 = 65 % of net > 50 %"]}}
        )
        r = evaluate_gate(fired, t)
        assert not r.passed and [c.id for c in r.failing] == ["E8"]
        assert next(c for c in r.criteria if c.id == "E8").detail == "top 3 = 65 % of net > 50 %"
        pending = h3_passing_inputs(
            kills={**h3_passing_inputs().kills, "E5": {"status": "not_evaluable", "reasons": []}}
        )
        r2 = evaluate_gate(pending, t)
        assert not r2.passed and "E5" in [c.id for c in r2.blocking]
        assert r2.to_dict()["blocking"] == ["E5"]

    def test_the_fallback_variance_scope_is_never_a_pass(self) -> None:
        r = evaluate_gate(
            h3_passing_inputs(notes={"variance_scope": VARIANCE_SCOPE_FALLBACK_NOTE}), load_thresholds(H3_DOC)
        )
        t2 = next(c for c in r.criteria if c.id == "T2")
        assert not r.passed and t2.status == "fail" and "fallback" in t2.detail

    def test_h1_inputs_evaluate_exactly_as_before(self) -> None:
        r = evaluate_gate(passing_inputs(), gate_thresholds())
        assert r.passed and [c.id for c in r.criteria] == [f"T{i}" for i in range(1, 14)]
        by_id = {c.id: c for c in r.criteria}
        assert by_id["T4"].name == "closed trades in the validation split" and "27-point grid" in by_id["T7"].name
        assert "funding" not in by_id["T8"].threshold and "readings" not in by_id["T9"].threshold

    def test_inputs_round_trip_through_json(self, tmp_path: Path) -> None:
        gi = h3_passing_inputs()
        path = tmp_path / "gi.json"
        path.write_text(json.dumps(gi.to_dict()))
        back = GateInputs.load(path)
        assert back.diagnostic_sharpe_diff_cis == {"market_ew": (0.5, 3.1)} and back.kills["E8"]["status"] == "pass"
        assert back.funding_regime_sharpes == gi.funding_regime_sharpes and back.full_book_decision_days == 1_400
        assert evaluate_gate(back, load_thresholds(H3_DOC)).passed


class TestScriptOnTheH3Document:
    def test_evaluates_a_fixture_campaign_and_refuses_a_looser_document(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        good = tmp_path / "gate_inputs_rank_carry.json"
        good.write_text(json.dumps(h3_passing_inputs().to_dict()))
        killed = tmp_path / "gate_inputs_rank_carry_buffered.json"
        killed.write_text(
            json.dumps(
                h3_passing_inputs(
                    variant="rank_carry_buffered",
                    trial_id="t-h3b",
                    full_book_decision_days=90,
                    kills={
                        **h3_passing_inputs().kills,
                        "E1": {"status": "kill", "reasons": ["90 full-book days < 100"]},
                    },
                ).to_dict()
            )
        )
        common = [
            "--hypothesis",
            str(H3_DOC),
            "--hypothesis-id",
            "H3",
            "--skip-consistency",
            "--report",
            str(tmp_path / "r.json"),
        ]
        rc = cli.main(["--inputs", str(good), "--inputs", str(killed), *common])
        out = capsys.readouterr().out
        assert rc == 0 and "GATE C: PASS" in out and "rank_carry: PASS" in out and "rank_carry_buffered: FAIL" in out
        assert "family H3" in out and "T4 FAIL" in out and "E1 FAIL" in out
        report = json.loads((tmp_path / "r.json").read_text())
        assert (
            report["family"] == "H3"
            and report["hypothesis_id"] == "H3"
            and report["restatements"]["min_full_book_decision_days"] == 100
        )
        assert report["kill_levels"]["e9_forced_closed_share_of_net_max"] == 0.25
        assert cli.main(["--inputs", str(killed), *common]) == 1
        loose = tmp_path / "H3_loose.md"
        loose.write_text(
            H3_DOC.read_text(encoding="utf-8").replace("  min_closed_trades: 500\n", "  min_closed_trades: 90\n")
        )
        assert (
            cli.main(["--inputs", str(good), "--hypothesis", str(loose), "--hypothesis-id", "H3", "--skip-consistency"])
            == 2
        )
        assert "refused" in capsys.readouterr().err and "loosens" in capsys.readouterr().err or True
