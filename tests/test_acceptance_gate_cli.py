"""The acceptance-gate CLI's family-consistent defaults and input checks (hardening: gate, G1–G4).

G1 ``--hypothesis`` defaults to the governing document of ``--hypothesis-id``'s family and a document of another family
is refused; G2 ``--experiments-dir`` defaults to the family's campaign output; G3 a gate-inputs file of another family
(``notes.hypothesis_id``) or of a variant the document does not name is refused; G4 the default report, shared by every
family, is not overwritten when it records another ``hypothesis_id``. Every report the gate does write is byte-equal to
the one the code before these checks wrote (:func:`report_before_the_checks`, its formula at 515bdb3).
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

import scripts.acceptance_gate as cli
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, ROOT
from cts.research.campaign_h3 import FAMILY_SPECS
from cts.validation.gate import (
    GateInputs,
    check_registry_consistency,
    evaluate_gate,
    gate_c_outcome,
    load_thresholds,
)
from cts.validation.registry import TrialRegistry
from tests.test_gate import _record, _run_dir, passing_inputs
from tests.test_gate_h3 import h3_passing_inputs

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
#: the H1 report of the E-20 gate, written before the report recorded a hypothesis id
E20_H1_REPORT = ROOT / "docs" / "decisions" / "gate_c_evidence" / "gate_report.json"
SCOPE = "full_decision_window_validation_trials_all_families"


def h1_pair() -> list[GateInputs]:
    """H1's two variants as ``scripts/experiments/run_e1_to_e7.py`` writes them (no ``notes.hypothesis_id``)."""
    return [
        passing_inputs(),
        passing_inputs(variant="bos_entry_choch_exit", closed_trades=26, dsr_p_value=None),
    ]


def h3_pair(hypothesis_id: str = "H3") -> list[GateInputs]:
    """H3's two variants as the campaign writes them (``notes.hypothesis_id`` is the campaign's id)."""
    notes = {"variance_scope": SCOPE, "hypothesis_id": hypothesis_id}
    return [
        h3_passing_inputs(notes=notes),
        h3_passing_inputs(
            variant="rank_carry_buffered",
            trial_id="t-h3b",
            full_book_decision_days=90,
            kills={**h3_passing_inputs().kills, "E1": {"status": "kill", "reasons": ["90 full-book days < 100"]}},
            notes=notes,
        ),
    ]


def h4_inputs(**overrides: object) -> GateInputs:
    """H4a's inputs (the frozen document's one variant, T6 against ``market_ew`` and ``naive_momentum``)."""
    base = h3_passing_inputs(
        variant="rank_momentum",
        trial_id="t-h4a",
        baseline_sharpes={"market_ew": 0.6, "naive_momentum": 0.4, "flat": 0.0, "btc_buy_hold": 0.7},
        notes={"variance_scope": SCOPE, "hypothesis_id": "H4"},
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


def write_inputs(directory: Path, inputs: Sequence[GateInputs]) -> list[Path]:
    """``gate_inputs_<variant>.json`` per variant, in the order the gate's glob reads them."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for gi in inputs:
        path = directory / f"gate_inputs_{gi.variant}.json"
        path.write_text(json.dumps(gi.to_dict()), encoding="utf-8")
        paths.append(path)
    return sorted(paths)


def report_before_the_checks(
    hypothesis: Path | str,
    hypothesis_id: str,
    inputs_paths: Sequence[Path],
    consistency: dict[str, object] | None = None,
) -> str:
    """The report the gate wrote at 515bdb3 for these inputs: the same thresholds, evaluation and serialisation."""
    thresholds = load_thresholds(hypothesis, require_match=True)
    results = [evaluate_gate(GateInputs.load(p), thresholds) for p in inputs_paths]
    outcome = gate_c_outcome(results)
    return (
        json.dumps(
            {
                "gate_c": "PASS" if outcome else "FAIL",
                "hypothesis": str(hypothesis),
                "hypothesis_id": hypothesis_id,
                "family": thresholds.family,
                "thresholds": thresholds.as_constants(),
                "restatements": thresholds.restatements(),
                "kill_levels": dict(thresholds.kill_levels),
                "consistency": consistency,
                "variants": [r.to_dict() for r in results],
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
        + "\n"
    )


def gate(argv: Sequence[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    rc = cli.main([str(a) for a in argv])
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


# --------------------------------------------------------------------------------------
# G1: --hypothesis follows --hypothesis-id's family
# --------------------------------------------------------------------------------------


class TestHypothesisDocumentOfTheFamily:
    @pytest.mark.parametrize(
        ("hypothesis_id", "document", "inputs"),
        [
            ("H3", H3_DOC, h3_pair()),
            ("H4", H4_DOC, [h4_inputs()]),
            ("H4-dev", H4_DOC, [h4_inputs(notes={"variance_scope": SCOPE, "hypothesis_id": "H4-dev"})]),
        ],
    )
    def test_the_default_document_is_the_governing_document_of_the_id(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        hypothesis_id: str,
        document: Path,
        inputs: list[GateInputs],
    ) -> None:
        paths = write_inputs(tmp_path / "in", inputs)
        report = tmp_path / "r.json"
        argv = ["--hypothesis-id", hypothesis_id, *(a for p in paths for a in ("--inputs", p))]
        rc, out, _ = gate([*argv, "--skip-consistency", "--report", report], capsys)
        family = hypothesis_id.split("-")[0]
        assert rc in (0, 1) and f"family {family}: {len(paths)} variant(s)" in out
        written = json.loads(report.read_text(encoding="utf-8"))
        assert written["hypothesis"] == str(document) and written["family"] == family
        # byte-equal to what the gate wrote before when given the same document explicitly
        assert report.read_text(encoding="utf-8") == report_before_the_checks(document, hypothesis_id, paths)

    def test_h1s_default_document_and_report_are_unchanged(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        paths = write_inputs(tmp_path / "in", h1_pair())
        report = tmp_path / "r.json"
        rc, out, _ = gate(
            [*(a for p in paths for a in ("--inputs", p)), "--skip-consistency", "--report", report], capsys
        )
        assert rc == 0 and "GATE C: PASS" in out and "family H1: 2 variant(s)" in out
        assert json.loads(report.read_text(encoding="utf-8"))["hypothesis"] == str(DEFAULT_HYPOTHESIS_PATH)
        assert report.read_text(encoding="utf-8") == report_before_the_checks(DEFAULT_HYPOTHESIS_PATH, "H1", paths)

    @pytest.mark.parametrize(
        ("argv", "message"),
        [
            (["--hypothesis", H3_DOC], "governs family H3, not --hypothesis-id 'H1' (family H1)"),
            (["--hypothesis", H4_DOC], "governs family H4, not --hypothesis-id 'H1' (family H1)"),
            (["--hypothesis", H4_DOC, "--hypothesis-id", "H3"], "governs family H4, not --hypothesis-id 'H3'"),
            (["--hypothesis", DEFAULT_HYPOTHESIS_PATH, "--hypothesis-id", "H4"], "governs family H1, not"),
            (["--hypothesis", H3_DOC, "--hypothesis-id", "H4-dev"], "governs family H3, not --hypothesis-id 'H4-dev'"),
        ],
    )
    def test_a_document_of_another_family_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[object], message: str
    ) -> None:
        paths = write_inputs(tmp_path / "in", [passing_inputs()])
        report = tmp_path / "r.json"
        rc, out, err = gate([*argv, "--inputs", paths[0], "--skip-consistency", "--report", report], capsys)
        assert rc == 2 and err.startswith("refused: ") and message in err
        assert out == "" and not report.exists()

    def test_an_id_that_names_no_family_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        paths = write_inputs(tmp_path / "in", [passing_inputs()])
        report = tmp_path / "r.json"
        rc, out, err = gate(
            ["--hypothesis-id", " ", "--inputs", paths[0], "--skip-consistency", "--report", report], capsys
        )
        assert rc == 2 and "refused: " in err and "names no family" in err
        assert out == "" and not report.exists()


# --------------------------------------------------------------------------------------
# G2: --experiments-dir follows the family's campaign output
# --------------------------------------------------------------------------------------


class TestExperimentsDirOfTheFamily:
    def test_the_default_is_where_each_familys_campaign_writes(self, tmp_path: Path) -> None:
        assert cli.default_experiments_dir(tmp_path, "H1") == tmp_path / "experiments"
        assert sorted(FAMILY_SPECS) == ["H3", "H4", "H5"]
        for family, spec in FAMILY_SPECS.items():
            assert cli.default_experiments_dir(tmp_path, family) == tmp_path / spec.output_dir_name

    def test_h1_without_arguments_reads_artifacts_experiments_as_before(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The README's H1 command: ``acceptance_gate.py`` with no argument (here without the registry)."""
        monkeypatch.chdir(tmp_path)
        paths = write_inputs(Path("artifacts") / "experiments", h1_pair())
        rc, out, _ = gate(["--skip-consistency"], capsys)
        assert rc == 0 and "family H1: 2 variant(s)" in out and "report: artifacts/gate_report.json" in out
        assert Path("artifacts/gate_report.json").read_text(encoding="utf-8") == report_before_the_checks(
            DEFAULT_HYPOTHESIS_PATH, "H1", paths
        )

    def test_h1_with_the_registry_reads_and_reports_as_before(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)
        paths = write_inputs(Path("artifacts") / "experiments", h1_pair())
        _run_dir(Path("artifacts"), "t-h1a")
        registry = tmp_path / "t.db"
        with TrialRegistry(registry) as reg:
            reg.register(_record("t-h1a"))
            consistency = check_registry_consistency(reg, Path("artifacts"), "H1").to_dict()
        rc, out, _ = gate(["--registry", registry], capsys)
        assert rc == 0 and "GATE C: PASS" in out
        assert consistency["consistent"] is True and consistency["run_directories"] == 1
        assert Path("artifacts/gate_report.json").read_text(encoding="utf-8") == report_before_the_checks(
            DEFAULT_HYPOTHESIS_PATH, "H1", paths, consistency
        )

    def test_h1_reads_the_experiments_of_its_artifacts_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)  # nothing under ./artifacts: the gate must read --artifacts-dir's experiments
        artifacts = tmp_path / "elsewhere"
        paths = write_inputs(artifacts / "experiments", h1_pair())
        report = tmp_path / "r.json"
        rc, out, err = gate(["--artifacts-dir", artifacts, "--skip-consistency", "--report", report], capsys)
        assert rc == 0, err
        assert [v["variant"] for v in json.loads(report.read_text(encoding="utf-8"))["variants"]] == [
            "bos_entry_choch_exit",
            "leg_following",
        ]
        assert report.read_text(encoding="utf-8") == report_before_the_checks(DEFAULT_HYPOTHESIS_PATH, "H1", paths)

    @pytest.mark.parametrize(
        ("hypothesis_id", "document", "directory", "inputs"),
        [
            ("H3", H3_DOC, "experiments_h3", h3_pair()),
            ("H4", H4_DOC, "experiments_h4", [h4_inputs()]),
        ],
    )
    @pytest.mark.parametrize("give_artifacts_dir", [True, False])
    def test_a_portfolio_family_reads_its_campaign_output(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        hypothesis_id: str,
        document: Path,
        directory: str,
        inputs: list[GateInputs],
        give_artifacts_dir: bool,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        artifacts = tmp_path / "art" if give_artifacts_dir else Path("artifacts")
        paths = write_inputs(artifacts / directory, inputs)
        write_inputs(artifacts / "experiments", h1_pair())  # H1's campaign output next to it: not read
        write_inputs(Path("artifacts") / "experiments", h1_pair())  # nor H1's default directory
        report = tmp_path / "r.json"
        argv = ["--hypothesis", document, "--hypothesis-id", hypothesis_id, "--skip-consistency", "--report", report]
        rc, out, err = gate([*argv, *(["--artifacts-dir", artifacts] if give_artifacts_dir else [])], capsys)
        assert rc in (0, 1), err
        assert f"family {hypothesis_id}: {len(inputs)} variant(s)" in out
        variants = [v["variant"] for v in json.loads(report.read_text(encoding="utf-8"))["variants"]]
        assert variants == sorted(gi.variant for gi in inputs)
        assert report.read_text(encoding="utf-8") == report_before_the_checks(document, hypothesis_id, paths)

    def test_the_refusal_names_the_familys_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)
        rc, out, err = gate(["--hypothesis-id", "H4", "--skip-consistency", "--report", tmp_path / "r.json"], capsys)
        assert rc == 2 and out == ""
        assert err == f"refused: no gate inputs given and none found under {Path('artifacts') / 'experiments_h4'}\n"


# --------------------------------------------------------------------------------------
# G3: the inputs belong to the gate's family
# --------------------------------------------------------------------------------------


class TestInputsOfTheFamily:
    @pytest.mark.parametrize(
        ("hypothesis_id", "good", "bad", "message"),
        [
            pytest.param(
                "H3",
                h3_pair()[0],
                dataclasses.replace(h3_pair()[1], notes={"variance_scope": SCOPE, "hypothesis_id": "H4"}),
                "notes.hypothesis_id 'H4' is not of family H3",
                id="H3-gate-H4-notes",
            ),
            pytest.param(
                "H3",
                h3_pair()[0],
                h4_inputs(notes={"variance_scope": SCOPE}),
                "variant 'rank_momentum' is not one of family H3's variants ['rank_carry', 'rank_carry_buffered']",
                id="H3-gate-H4-variant",
            ),
            pytest.param(
                "H4",
                h4_inputs(),
                h4_inputs(variant="rank_momentum_buffered", notes={"variance_scope": SCOPE, "hypothesis_id": "H4-dev"}),
                "variant 'rank_momentum_buffered' is not one of family H4's variants ['rank_momentum']",
                id="H4-gate-dropped-H4b",
            ),
            pytest.param(
                "H1",
                passing_inputs(),
                h3_pair()[0],
                "notes.hypothesis_id 'H3' is not of family H1",
                id="H1-gate-H3-inputs",
            ),
            pytest.param(
                "H3",
                h3_pair()[0],
                h3_passing_inputs(variant="rank_carry_buffered", notes={"hypothesis_id": 3}),
                "notes.hypothesis_id 3 is not of family H3",
                id="H3-gate-non-string-id",
            ),
            pytest.param(
                "H3",
                h3_pair()[0],
                h3_passing_inputs(variant="rank_carry_buffered", notes={"hypothesis_id": ""}),
                "notes.hypothesis_id '' is not of family H3",
                id="H3-gate-empty-id",
            ),
        ],
    )
    def test_inputs_of_another_family_are_refused(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        hypothesis_id: str,
        good: GateInputs,
        bad: GateInputs,
        message: str,
    ) -> None:
        good_path = write_inputs(tmp_path / "good", [good])[0]
        bad_path = write_inputs(tmp_path / "bad", [bad])[0]
        report = tmp_path / "r.json"
        argv = ["--hypothesis-id", hypothesis_id, "--inputs", good_path, "--inputs", bad_path]
        rc, out, err = gate([*argv, "--skip-consistency", "--report", report], capsys)
        assert rc == 2 and out == "" and not report.exists()
        assert err.startswith(f"refused: {bad_path}: {message}") and "the gate refuses" in err

    def test_a_stale_file_of_a_dropped_variant_in_the_campaign_output_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """E-52's burn-in wrote ``gate_inputs_rank_momentum_buffered.json``; the frozen H4 document names H4a only."""
        artifacts = tmp_path / "artifacts"
        write_inputs(
            artifacts / "experiments_h4",
            [h4_inputs(), h4_inputs(variant="rank_momentum_buffered", trial_id="t-h4b")],
        )
        argv = ["--hypothesis", H4_DOC, "--hypothesis-id", "H4", "--artifacts-dir", artifacts]
        rc, out, err = gate([*argv, "--experiments-dir", artifacts / "experiments_h4", "--skip-consistency"], capsys)
        assert rc == 2 and out == "" and "variant 'rank_momentum_buffered'" in err
        assert not (artifacts / "gate_report.json").exists()

    @pytest.mark.parametrize(
        ("hypothesis_id", "document", "inputs"),
        [
            ("H3", H3_DOC, h3_pair("H3")),
            ("H3", H3_DOC, h3_pair("H3-dev")),  # the burn-in campaign's inputs, gated under H3 (campaign_e46.txt)
            ("H4", H4_DOC, [h4_inputs(notes={"variance_scope": SCOPE, "hypothesis_id": "H4-dev"})]),
            ("H1", DEFAULT_HYPOTHESIS_PATH, h1_pair()),
            ("H1", DEFAULT_HYPOTHESIS_PATH, [passing_inputs(notes={"hypothesis_id": "H1"})]),
        ],
    )
    def test_inputs_of_the_family_are_evaluated_as_before(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        hypothesis_id: str,
        document: Path,
        inputs: list[GateInputs],
    ) -> None:
        paths = write_inputs(tmp_path / "in", inputs)
        report = tmp_path / "r.json"
        argv = [
            "--hypothesis",
            document,
            "--hypothesis-id",
            hypothesis_id,
            *(a for p in paths for a in ("--inputs", p)),
        ]
        rc, _, err = gate([*argv, "--skip-consistency", "--report", report], capsys)
        assert rc in (0, 1) and err == ""
        assert report.read_text(encoding="utf-8") == report_before_the_checks(document, hypothesis_id, paths)


# --------------------------------------------------------------------------------------
# G4: the default report is not another family's to overwrite
# --------------------------------------------------------------------------------------


class TestDefaultReport:
    @staticmethod
    def h1_report(artifacts: Path, capsys: pytest.CaptureFixture[str]) -> bytes:
        """H1's gate run with the default report under ``artifacts``."""
        paths = write_inputs(artifacts / "experiments", h1_pair())
        rc, _, _ = gate(
            ["--artifacts-dir", artifacts, "--experiments-dir", paths[0].parent, "--skip-consistency"], capsys
        )
        assert rc == 0
        return (artifacts / "gate_report.json").read_bytes()

    def test_another_familys_report_at_the_default_path_is_not_overwritten(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        artifacts = tmp_path / "artifacts"
        before = self.h1_report(artifacts, capsys)
        assert json.loads(before)["hypothesis_id"] == "H1"
        write_inputs(artifacts / "experiments_h4", [h4_inputs()])
        argv = ["--hypothesis", H4_DOC, "--hypothesis-id", "H4", "--artifacts-dir", artifacts]
        rc, out, err = gate([*argv, "--experiments-dir", artifacts / "experiments_h4", "--skip-consistency"], capsys)
        assert rc == 2 and out == ""
        assert f"refused: {artifacts / 'gate_report.json'} records hypothesis_id 'H1', not 'H4'" in err
        assert "pass --report" in err and "nothing was overwritten" in err
        assert (artifacts / "gate_report.json").read_bytes() == before

    def test_an_explicit_report_always_writes(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        artifacts = tmp_path / "artifacts"
        self.h1_report(artifacts, capsys)
        paths = write_inputs(artifacts / "experiments_h4", [h4_inputs()])
        default = artifacts / "gate_report.json"
        argv = ["--hypothesis", H4_DOC, "--hypothesis-id", "H4", "--artifacts-dir", artifacts, "--inputs", paths[0]]
        rc, _, err = gate([*argv, "--skip-consistency", "--report", default], capsys)
        assert rc in (0, 1) and err == ""
        assert default.read_text(encoding="utf-8") == report_before_the_checks(H4_DOC, "H4", paths)

    def test_the_same_ids_report_is_overwritten_as_before(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        artifacts = tmp_path / "artifacts"
        self.h1_report(artifacts, capsys)
        paths = write_inputs(tmp_path / "in", [passing_inputs(variant="leg_following", dsr_p_value=None)])
        rc, out, _ = gate(["--artifacts-dir", artifacts, "--inputs", paths[0], "--skip-consistency"], capsys)
        assert rc == 1 and "GATE C: FAIL" in out
        assert (artifacts / "gate_report.json").read_text(encoding="utf-8") == report_before_the_checks(
            DEFAULT_HYPOTHESIS_PATH, "H1", paths
        )

    def test_a_report_without_an_id_is_h1s(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """The E-20 gate's report (``docs/decisions/gate_c_evidence/``) records no id: it is H1's."""
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        default = artifacts / "gate_report.json"
        shutil.copyfile(E20_H1_REPORT, default)
        assert "hypothesis_id" not in json.loads(default.read_text(encoding="utf-8"))
        write_inputs(artifacts / "experiments_h3", h3_pair())
        argv = ["--hypothesis", H3_DOC, "--hypothesis-id", "H3", "--artifacts-dir", artifacts]
        rc, out, err = gate([*argv, "--experiments-dir", artifacts / "experiments_h3", "--skip-consistency"], capsys)
        assert rc == 2 and out == "" and "records hypothesis_id 'H1', not 'H3'" in err
        assert default.read_bytes() == E20_H1_REPORT.read_bytes()
        # H1's own gate replaces it, as before
        h1_paths = write_inputs(artifacts / "experiments", h1_pair())
        argv = ["--artifacts-dir", artifacts, "--experiments-dir", artifacts / "experiments", "--skip-consistency"]
        rc, _, err = gate(argv, capsys)
        assert rc == 0 and err == ""
        assert default.read_text(encoding="utf-8") == report_before_the_checks(DEFAULT_HYPOTHESIS_PATH, "H1", h1_paths)

    @pytest.mark.parametrize(
        ("content", "message"),
        [("{not json", "is not a readable gate report"), ("[1, 2]", "is not a gate report (not a JSON object)")],
    )
    def test_a_file_that_is_no_report_is_not_overwritten(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, message: str
    ) -> None:
        artifacts = tmp_path / "artifacts"
        write_inputs(artifacts / "experiments", h1_pair())
        default = artifacts / "gate_report.json"
        default.write_text(content, encoding="utf-8")
        argv = ["--artifacts-dir", artifacts, "--experiments-dir", artifacts / "experiments", "--skip-consistency"]
        rc, out, err = gate(argv, capsys)
        assert rc == 2 and out == "" and message in err and "pass --report" in err
        assert default.read_text(encoding="utf-8") == content
