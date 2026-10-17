"""Acceptance gate (plan task E-20; matrix row "Acceptance gate honesty" and "Documentation currency")."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

import scripts.acceptance_gate as cli
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH
from cts.validation.gate import (
    GATE_CONSTANTS,
    KILL_LEVELS,
    REQUIRED_AT_GATE_C,
    GateError,
    GateInputs,
    RegistryMismatchError,
    check_registry_consistency,
    evaluate_gate,
    gate_c_outcome,
    gate_thresholds,
    load_thresholds,
    require_consistency,
)
from cts.validation.hypothesis_doc import load_preregistered
from cts.validation.registry import TrialRecord, TrialRegistry


def passing_inputs(**overrides: object) -> GateInputs:
    base = GateInputs(
        variant="leg_following",
        trial_id="t-h1a",
        sharpe=1.4,
        sharpe_ci_lower=0.3,
        sharpe_ci_upper=2.4,
        closed_trades=150,
        actual_hours=11_664,
        trial_count=40,
        sharpe_by_multiplier={0.5: 1.6, 1.0: 1.4, 2.0: 0.9, 3.0: 0.4},
        baseline_sharpes={"donchian_20_55": 0.5, "buy_hold": 0.8, "flat": 0.0},
        dsr_p_value=0.01,
        sharpe_diff_vs_donchian_ci=(0.2, 1.6),
        plateau_score=0.9,
        plateau_max_cliff_drop=0.1,
        regime_sharpes={
            "BULL_HIGH_VOL": 1.0,
            "BULL_LOW_VOL": 0.5,
            "BEAR_HIGH_VOL": 0.2,
            "BEAR_LOW_VOL": -0.2,
            "SIDEWAYS": 0.1,
        },
        max_drawdown_p95_fraction=0.12,
        inverted_ci_lower=-2.0,
        min_backtest_length_hours=5_000.0,
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


class TestThresholds:
    def test_thresholds_parsed_from_the_hypothesis_document_equal_the_gate_constants(self) -> None:
        """Plan E-20 / matrix 'Documentation currency': HYPOTHESIS.md §8.1 == gate.py constants."""
        pre = load_preregistered(DEFAULT_HYPOTHESIS_PATH)
        assert dict(pre.thresholds) == dict(GATE_CONSTANTS)
        assert dict(pre.kill_levels) == dict(KILL_LEVELS)
        parsed = load_thresholds(DEFAULT_HYPOTHESIS_PATH, require_match=True)
        assert parsed == gate_thresholds()
        assert (
            parsed.min_closed_trades == 100
            and parsed.plateau_score_gt == 0.8
            and parsed.kill_levels["e6_plateau_score_min"] == 0.6
        )
        assert parsed.dsr_p_threshold(100) == 0.05 and parsed.dsr_p_threshold(101) == 0.01

    def test_an_edited_threshold_is_refused(self, tmp_path: Path) -> None:
        text = DEFAULT_HYPOTHESIS_PATH.read_text()
        assert "  min_closed_trades: 100\n" in text
        edited = tmp_path / "H.md"
        edited.write_text(text.replace("  min_closed_trades: 100\n", "  min_closed_trades: 50\n"))
        with pytest.raises(GateError, match="min_closed_trades"):
            load_thresholds(edited, require_match=True)
        loose = load_thresholds(edited, require_match=False)
        assert loose.min_closed_trades == 50


class TestEvaluate:
    def test_synthetic_pass(self) -> None:
        r = evaluate_gate(passing_inputs())
        assert r.passed and r.failing == () and r.blocking == ()
        by_id = {c.id: c for c in r.criteria}
        assert by_id["T3"].status == "not_applicable" and by_id["T12"].status == "deferred"
        assert by_id["T13"].status == "deferred"
        assert all(by_id[i].status == "pass" for i in REQUIRED_AT_GATE_C)
        assert gate_c_outcome([r]) and "**PASS**" in r.markdown()
        d = r.to_dict()
        assert d["passed"] is True and d["failing"] == [] and len(d["criteria"]) == 13

    @pytest.mark.parametrize(
        ("override", "criterion"),
        [
            ({"sharpe_ci_lower": 0.0}, "T1"),
            ({"sharpe_ci_lower": -0.1}, "T1"),
            ({"dsr_p_value": 0.05}, "T2"),
            ({"dsr_p_value": 0.02, "trial_count": 101}, "T2"),
            ({"closed_trades": 99}, "T4"),
            ({"sharpe_by_multiplier": {1.0: 1.4, 2.0: 0.6, 3.0: 0.4}}, "T5"),
            ({"sharpe_by_multiplier": {1.0: 1.4, 2.0: 0.9, 3.0: 0.0}}, "T5"),
            ({"baseline_sharpes": {"donchian_20_55": 1.5, "buy_hold": 0.8}}, "T6"),
            ({"baseline_sharpes": {"donchian_20_55": 0.5, "buy_hold": 1.5}}, "T6"),
            ({"sharpe_diff_vs_donchian_ci": (-0.1, 1.6)}, "T6"),
            ({"plateau_score": 0.8}, "T7"),
            ({"plateau_max_cliff_drop": 0.31}, "T7"),
            ({"regime_sharpes": {"A": 1.0, "B": 0.5, "C": -0.1, "D": -0.2, "E": -0.3}}, "T8"),
            ({"regime_sharpes": {"A": 1.0, "B": 0.5, "C": 0.1, "D": -0.6, "E": 0.3}}, "T8"),
            ({"max_drawdown_p95_fraction": 0.25}, "T9"),
            ({"inverted_ci_lower": 0.01}, "T10"),
            ({"min_backtest_length_hours": 11_665.0}, "T11"),
        ],
    )
    def test_each_failing_criterion_is_named(self, override: dict[str, object], criterion: str) -> None:
        r = evaluate_gate(passing_inputs(**override))
        assert not r.passed and [c.id for c in r.failing] == [criterion]
        assert criterion in [c.id for c in r.blocking]

    @pytest.mark.parametrize(
        ("override", "criterion"),
        [
            ({"dsr_p_value": None}, "T2"),
            ({"plateau_score": None}, "T7"),
            ({"regime_sharpes": None}, "T8"),
            ({"regime_sharpes": {}}, "T8"),
            ({"max_drawdown_p95_fraction": None}, "T9"),
            ({"inverted_ci_lower": None}, "T10"),
            ({"min_backtest_length_hours": None}, "T11"),
            ({"sharpe_diff_vs_donchian_ci": None}, "T6"),
            ({"sharpe_by_multiplier": {1.0: 1.4}}, "T5"),
        ],
    )
    def test_missing_inputs_block_a_pass(self, override: dict[str, object], criterion: str) -> None:
        r = evaluate_gate(passing_inputs(**override))
        assert not r.passed and r.failing == ()
        blocked = {c.id: c.status for c in r.blocking}
        assert blocked == {criterion: "not_evaluated"}

    def test_pbo_is_evaluated_when_given(self) -> None:
        assert evaluate_gate(passing_inputs(pbo=0.1)).passed
        r = evaluate_gate(passing_inputs(pbo=0.3))
        assert [c.id for c in r.failing] == ["T3"] and r.passed, "T3 is not required on the defaults path"

    def test_inputs_round_trip_through_json(self, tmp_path: Path) -> None:
        inp = passing_inputs()
        path = tmp_path / "gi.json"
        path.write_text(json.dumps(inp.to_dict()))
        loaded = GateInputs.load(path)
        assert loaded == inp
        with pytest.raises(GateError):
            GateInputs.load(tmp_path / "missing.json")


def _record(trial_id: str, status: str = "completed") -> TrialRecord:
    return (
        TrialRecord(
            trial_id=trial_id,
            created_utc="2026-10-17T00:00:00Z",
            hypothesis_id="H1",
            strategy="bos_choch",
            variant="leg_following",
            params_json="{}",
            config_hash="c",
            data_manifest_hash="d",
            git_sha="g",
            split="validation",
            cost_multiplier="1",
            purpose="research",
            status="running",
            reads_validation=True,
        )
        if status == "running"
        else TrialRecord(
            trial_id=trial_id,
            created_utc="2026-10-17T00:00:00Z",
            hypothesis_id="H1",
            strategy="bos_choch",
            variant="leg_following",
            params_json="{}",
            config_hash="c",
            data_manifest_hash="d",
            git_sha="g",
            split="validation",
            cost_multiplier="1",
            purpose="research",
            status="completed",
            reads_validation=True,
        )
    )


def _run_dir(root: Path, name: str) -> None:
    d = root / "runs" / name
    d.mkdir(parents=True)
    (d / "metrics.json").write_text("{}")


class TestConsistency:
    def test_registry_mismatch_refuses(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        _run_dir(artifacts, "a")
        _run_dir(artifacts, "b")
        with TrialRegistry(tmp_path / "t.db") as reg:
            reg.register(_record("a"))
            report = check_registry_consistency(reg, artifacts)
            assert report.run_directories == 2 and report.orphan_runs == ("b",) and not report.consistent
            with pytest.raises(RegistryMismatchError, match="unregistered runs \\['b'\\]"):
                require_consistency(reg, artifacts)
            reg.register(_record("b", status="running"))
            report = check_registry_consistency(reg, artifacts)
            assert report.consistent and report.incomplete_runs == ("b",) and report.registered_trials == 2
            assert report.to_dict()["consistent"] is True
        with TrialRegistry(tmp_path / "empty.db") as reg:
            assert check_registry_consistency(reg, tmp_path / "nothing").consistent


class TestScript:
    def test_cli_pass_fail_and_refusals(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        good = tmp_path / "gate_inputs_leg_following.json"
        good.write_text(json.dumps(passing_inputs().to_dict()))
        bad = tmp_path / "gate_inputs_bos_entry_choch_exit.json"
        bad.write_text(
            json.dumps(passing_inputs(variant="bos_entry_choch_exit", closed_trades=26, dsr_p_value=None).to_dict())
        )
        artifacts = tmp_path / "artifacts"
        _run_dir(artifacts, "t-h1a")
        registry = tmp_path / "t.db"
        with TrialRegistry(registry) as reg:
            reg.register(_record("t-h1a"))
        common = ["--artifacts-dir", str(artifacts), "--registry", str(registry), "--report", str(tmp_path / "r.json")]
        rc = cli.main(["--inputs", str(good), "--inputs", str(bad), *common])
        out = capsys.readouterr().out
        assert rc == 0 and "GATE C: PASS" in out and "leg_following: PASS" in out
        assert "bos_entry_choch_exit: FAIL" in out and "T4 FAIL" in out and "T2 NOT_EVALUATED" in out
        report = json.loads((tmp_path / "r.json").read_text())
        assert report["gate_c"] == "PASS" and report["consistency"]["consistent"] is True
        assert report["thresholds"] == dict(GATE_CONSTANTS) and len(report["variants"]) == 2
        # only the failing variant: FAIL
        assert cli.main(["--inputs", str(bad), *common]) == 1
        # an unregistered run directory: refused
        _run_dir(artifacts, "orphan")
        assert cli.main(["--inputs", str(good), *common]) == 2
        assert "refused: registry/artifact mismatch" in capsys.readouterr().err
        assert cli.main(["--inputs", str(good), *common, "--skip-consistency"]) == 0
        # edited thresholds: refused
        edited = tmp_path / "H.md"
        edited.write_text(
            DEFAULT_HYPOTHESIS_PATH.read_text().replace("  plateau_score_gt: 0.8\n", "  plateau_score_gt: 0.5\n")
        )
        assert cli.main(["--inputs", str(good), *common, "--hypothesis", str(edited), "--skip-consistency"]) == 2
        # no inputs found: refused
        assert cli.main(["--experiments-dir", str(tmp_path / "none"), *common, "--skip-consistency"]) == 2
        # discovery through --experiments-dir
        assert cli.main(["--experiments-dir", str(tmp_path), *common, "--skip-consistency"]) == 0
