"""E-60: the lock that makes the decisions of H1, H3 and H4 binding on registration (2026-11-09).

On 2026-11-09 the user answered «بله، بساز» ("yes, build it") to a program-wide lock on new trials under H1 to H4.
A family whose gate record is decided admits no new trial that reads the validation split and never unlocks the test
split; its train-only trials stay admitted. H2 and H5 were refused before, by their documents' own status; H1, H3 and
H4 are frozen documents that cannot carry a status, so their decision is read from ``config/family_decisions.json``.

The tests pin the file against the records it mirrors, the guard under ``H1``, ``H3``, ``H3-dev``, ``H4`` and
``H4-dev`` for both reads, both harnesses refusing before a row is registered, the CLI's exit code, the campaign
runners' dry runs, the test-split unlock, an undecided family left alone, the bootstrap's 88 / 275, and the dated
E-60 block appended to ``docs/decisions/program_closure.md`` §9 with its sentences in the README and the protocol. No
market data is read: the bars are synthetic or the committed March 2025 fixtures, and every registry is a throwaway
under ``tmp_path``.

Since E-61 (2026-11-09) "an undecided family left alone" has a condition: a validation read needs the family's own
frozen document (``tests/test_validation_needs_a_frozen_document.py``). Four tests here pinned an admission under a
test double or under no document at all; each is moved with its reason in place, and the lock itself reads as it did.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.acceptance_gate as gate_cli
import scripts.experiments.run_e1_to_e7 as h1_runner
import scripts.experiments.run_h3_campaign as campaign_cli
from cts.backtest import __main__ as cli
from cts.backtest import splits as splits_module
from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_FAMILY_DECISIONS_PATH,
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_PREREGISTRATION_PATH,
    FAMILY_DECISIONS,
    ROOT,
    STATUS_CLOSED,
    STATUS_FROZEN,
    STATUS_WITHDRAWN,
    ClosedFamilyError,
    DecidedFamilyError,
    FamilyDecision,
    FamilyDecisionsError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    check_test_unlock,
    declared_family,
    document_status,
    family_decision,
    guard_decided_family,
    guard_family_may_register,
    hypothesis_sha256,
    load_family_decisions,
    read_test_split_opening,
    recorded_hypothesis_sha256,
)
from cts.core.time import parse_utc
from cts.data.loader import SilverStore
from cts.validation.families import family_of, governing_paths
from cts.validation.hypothesis_doc import load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, govern_undecided_family, undecided_family
from tests.harness_helpers import make_spec, synthetic_market
from tests.synthetic import random_walk_bars
from tests.test_families import draft_copy_of_h3, train_set, validation_set
from tests.test_harness import _month_args, _offline_store
from tests.test_portfolio_harness import registry_of, set_spec

CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
README = ROOT / "README.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
#: SHA-256 of the closing record up to its E-60 block: E-58's record with the E-57 and E-59 blocks, as E-59 left them
CLOSURE_BEFORE_E60_SHA256 = "871d93ff4e5f83d2acd54cfa6e3c33598786ceb4ccac2968b714ba9d4e9cf692"
H2_DOC = ROOT / "docs" / "HYPOTHESIS_H2.md"
H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"
H3_RECORD = ROOT / "config" / "preregistration_h3.json"
H4_RECORD = ROOT / "config" / "preregistration_h4.json"
H4_GATE_INPUTS = ROOT / "docs" / "decisions" / "gate_c_h4_evidence" / "gate_inputs_rank_momentum.json"
#: the committed marker's path; ``tests/conftest.py`` points the code's default at ``tmp_path`` for every test
OPENED_MARKER = ROOT / "config" / "test_split_opened.json"

#: every id the program registered under a decided family, with the family's document, date and record
DECIDED = {
    "H1": (DEFAULT_HYPOTHESIS_PATH, "2026-10-17", "docs/decisions/gate_c.md"),
    "H3": (H3_DOC, "2026-11-03", "docs/decisions/gate_c_h3.md"),
    "H3-dev": (H3_DOC, "2026-11-03", "docs/decisions/gate_c_h3.md"),
    "H4": (H4_DOC, "2026-11-04", "docs/decisions/gate_c_h4.md"),
    "H4-dev": (H4_DOC, "2026-11-04", "docs/decisions/gate_c_h4.md"),
}
VALIDATION_DAY = parse_utc("2024-06-01")
TEST_SPLIT_DAY = parse_utc("2025-06-01")


def _refusal(hypothesis_id: str) -> str:
    """The sentence every refusal of the lock carries for ``hypothesis_id``."""
    _, date, record = DECIDED[hypothesis_id]
    return f"family {family_of(hypothesis_id)} is decided FAIL ({date}; its record: {record})"


def _table_rows() -> dict[str, list[str]]:
    """The rows of the closing record's §2 table, by family: outcome, date, …, record, decision window read."""
    text = CLOSURE.read_text(encoding="utf-8")
    section = text[text.index("## 2. The record") : text.index("## 3. The count")]
    rows: dict[str, list[str]] = {}
    for line in section.splitlines():
        match = re.match(r"\| \*\*(H\d)\*\* ", line)
        if match is not None:
            rows[match.group(1)] = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return rows


def _single(bars: list, trial_id: str, hypothesis_id: str, **kw: object):  # type: ignore[no-untyped-def,type-arg]
    spec = make_spec(bars, strategy="flat", variant="default", trial_id=trial_id)
    return dataclasses.replace(spec, hypothesis_id=hypothesis_id, **kw)  # type: ignore[arg-type]


class TestTheDecisionsFile:
    """``config/family_decisions.json`` against the records it mirrors: the two cannot drift apart."""

    def test_it_mirrors_the_closing_records_table(self) -> None:
        rows = _table_rows()
        assert set(rows) == {"H1", "H2", "H3", "H4", "H5"} and all(len(cells) == 7 for cells in rows.values())
        decided = load_family_decisions()
        assert set(decided) == {"H1", "H3", "H4"} and FAMILY_DECISIONS == ("FAIL",)
        for family, entry in decided.items():
            _, outcome, date, _, _, record, _ = rows[family]
            assert entry.family == family and entry.decision == "FAIL"
            assert outcome.startswith("**FAIL**"), family
            assert date.startswith(entry.date), family
            assert record == f"`{entry.record}`", family
        # H4's cell carries both of its dates; the file takes the decision run's, the first
        assert rows["H4"][2] == "2026-11-04 (gate run 2026-11-06)" and decided["H4"].date == "2026-11-04"

    def test_every_row_of_the_table_is_bound_in_code(self) -> None:
        """The other two families are not in the file: their documents carry a status line the code reads, which
        refuses every trial under them (E-47, E-57). No row of the table is bound by neither."""
        rows, decided = _table_rows(), load_family_decisions()
        assert rows["H2"][1].startswith("**withdrawn before its freeze**") and "H2" not in decided
        assert rows["H5"][1].startswith("**closed before its freeze**") and "H5" not in decided
        assert document_status(H2_DOC) == STATUS_WITHDRAWN and document_status(H5_DOC) == STATUS_CLOSED
        for family in rows:
            status = document_status(governing_paths(family).document)
            assert (family in decided) != (status in (STATUS_WITHDRAWN, STATUS_CLOSED)), family

    def test_each_entry_against_its_record_and_its_document(self) -> None:
        for family, entry in load_family_decisions().items():
            record = (ROOT / entry.record).read_text(encoding="utf-8")
            lines = record.splitlines()
            assert lines[0].startswith(f"# Gate C decision — hypothesis family {family} "), family
            assert lines[2].startswith("**Decision: FAIL"), family
            assert entry.date in record, family
            document = ROOT / entry.document
            assert document == governing_paths(family).document and declared_family(document) == family
            # frozen: the document cannot say what its record decided, which is why the file exists
            assert document_status(document) == STATUS_FROZEN and load_preregistered(document).is_frozen
            assert "FAIL" not in document.read_text(encoding="utf-8")[:4000].split("\n", 3)[2], family
        assert hypothesis_sha256(H3_DOC) == recorded_hypothesis_sha256(H3_RECORD), "H3's bytes are pinned"
        assert hypothesis_sha256(H4_DOC) == recorded_hypothesis_sha256(H4_RECORD), "and H4's"

    def test_the_file_is_the_checkouts_and_says_what_it_is(self) -> None:
        assert DEFAULT_FAMILY_DECISIONS_PATH == ROOT / "config" / "family_decisions.json"
        raw = json.loads(DEFAULT_FAMILY_DECISIONS_PATH.read_text(encoding="utf-8"))
        assert raw["source"] == "docs/decisions/program_closure.md" and set(raw) == {"note", "source", "families"}
        for phrase in ("E-60", "Train-only trials are not refused by this file", "H2 and H5", "never removed"):
            assert phrase in raw["note"], phrase
        assert load_family_decisions()["H3"] == FamilyDecision(
            "H3", "FAIL", "2026-11-03", "docs/decisions/gate_c_h3.md", "docs/HYPOTHESIS_H3.md"
        )

    def test_the_reader_refuses_a_file_it_cannot_trust(self, tmp_path: Path) -> None:
        good = json.loads(DEFAULT_FAMILY_DECISIONS_PATH.read_text(encoding="utf-8"))
        path = tmp_path / "decisions.json"

        def write(families: object) -> Path:
            path.write_text(json.dumps({"families": families}), encoding="utf-8")
            return path

        assert set(load_family_decisions(write(good["families"]))) == {"H1", "H3", "H4"}
        with pytest.raises(FamilyDecisionsError, match="cannot read"):
            load_family_decisions(tmp_path / "missing.json")
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(FamilyDecisionsError, match="cannot read"):
            load_family_decisions(path)
        for empty in ({}, [], None):
            with pytest.raises(FamilyDecisionsError, match="non-empty 'families'"):
                load_family_decisions(write(empty))
        h3 = good["families"]["H3"]
        with pytest.raises(FamilyDecisionsError, match="not a family id"):
            load_family_decisions(write({"H3-dev": h3}))
        with pytest.raises(FamilyDecisionsError, match="needs 'decision', 'date', 'record' and 'document'"):
            load_family_decisions(write({"H3": {k: v for k, v in h3.items() if k != "record"}}))
        with pytest.raises(FamilyDecisionsError, match="not a UTC date"):
            load_family_decisions(write({"H3": {**h3, "date": "3 November"}}))
        with pytest.raises(FamilyDecisionsError, match="listed twice"):
            load_family_decisions(write({"H3": h3, "h3": h3}))
        # no word in the file opens anything: a decision the code does not know is an error, not a pass
        for word in ("PASS", "INCONCLUSIVE", "fail", "OPEN"):
            with pytest.raises(FamilyDecisionsError, match="has decision"):
                load_family_decisions(write({"H3": {**h3, "decision": word}}))


class TestTheGuard:
    """``guard_family_may_register`` under a decided family: no validation read, train-only admitted."""

    @pytest.mark.parametrize("hypothesis_id", list(DECIDED))
    def test_a_validation_read_is_refused_and_a_train_only_trial_admitted(self, hypothesis_id: str) -> None:
        document, _, record = DECIDED[hypothesis_id]
        with pytest.raises(DecidedFamilyError) as refused:
            guard_family_may_register(hypothesis_id, document, reads_validation=True, trial_id="t")
        message = str(refused.value)
        assert message.startswith(f"trial 't' under family {hypothesis_id!r} is refused: {_refusal(hypothesis_id)}")
        assert "admits no new trial that reads the validation split (E-60)" in message
        assert "train-only trials remain allowed" in message
        assert message.endswith(
            "a new question needs a new family with its own document (docs/decisions/program_closure.md §7)"
        )
        assert (ROOT / record).is_file()
        guard_family_may_register(hypothesis_id, document, reads_validation=False, trial_id="t")  # admitted
        guard_decided_family(hypothesis_id, document, reads_validation=False)
        assert isinstance(refused.value, PermissionError), "the family of the other refusals"

    def test_the_family_of_the_id_binds_whatever_document_is_passed(self, tmp_path: Path) -> None:
        """A copy, a draft copy, a test double, another family's document or none at all: the id is what the registry
        counts under, so none of them lifts the decision."""
        copy = tmp_path / "HYPOTHESIS_H3_copy.md"
        copy.write_text(H3_DOC.read_text(encoding="utf-8"), encoding="utf-8")
        double = tmp_path / "double.md"
        double.write_text("# test double\n", encoding="utf-8")
        hx, _ = undecided_family(tmp_path / "hx")
        ids = ("H3", "H3-dev", "h3-dev", " H3 ")
        for document in (copy, hx, DEFAULT_HYPOTHESIS_PATH):
            for hypothesis_id in ids:
                with pytest.raises(DecidedFamilyError, match=r"family H3 is decided FAIL \(2026-11-03"):
                    guard_family_may_register(hypothesis_id, document, reads_validation=True)
                guard_family_may_register(hypothesis_id, document, reads_validation=False)
        # Moved at E-61: the test double and the missing document stood in the loop above. A validation read under
        # no frozen document is refused one check earlier now, whatever the id, as under the draft copy below; the
        # decision still binds by the id (guard_decided_family, which the runners call), and train-only is admitted.
        for document, found in ((double, "has no §8.1 block"), (tmp_path / "none.md", "does not exist")):
            for hypothesis_id in ids:
                with pytest.raises(UnfrozenPreregistrationError, match=found):
                    guard_family_may_register(hypothesis_id, document, reads_validation=True)
                with pytest.raises(DecidedFamilyError, match=r"family H3 is decided FAIL \(2026-11-03"):
                    guard_decided_family(hypothesis_id, document, reads_validation=True)
                guard_family_may_register(hypothesis_id, document, reads_validation=False)
        # under a draft copy the pre-freeze lock speaks first, and it refuses too
        draft = draft_copy_of_h3(tmp_path)
        with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
            guard_family_may_register("H3", draft, reads_validation=True)
        with pytest.raises(DecidedFamilyError, match="family H3 is decided FAIL"):
            guard_decided_family("H3", draft, reads_validation=True)

    def test_a_decided_familys_document_binds_under_another_id(self, tmp_path: Path) -> None:
        copy = tmp_path / "HYPOTHESIS_H4_copy.md"
        copy.write_text(H4_DOC.read_text(encoding="utf-8"), encoding="utf-8")
        for document in (H4_DOC, copy):
            with pytest.raises(DecidedFamilyError) as refused:
                guard_family_may_register(UNDECIDED_ID, document, reads_validation=True, trial_id="t")
            message = str(refused.value)
            assert message.startswith(f"trial 't' under family 'HX' is refused: {document} is the document of family")
            assert "family H4, decided FAIL (2026-11-04; its record: docs/decisions/gate_c_h4.md)" in message
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=False)
        assert family_decision(UNDECIDED_ID, H4_DOC) == family_decision("H4") == load_family_decisions()["H4"]
        assert family_decision(None, copy) == load_family_decisions()["H4"] and family_decision(None) is None

    def test_an_undecided_family_is_bound_by_no_decision_and_reads_validation_under_its_frozen_document(
        self, tmp_path: Path
    ) -> None:
        """Moved at E-61 (it was ``test_an_undecided_family_is_not_restricted``): it pinned that every undecided id
        was admitted a validation read under a frozen copy, a test double and no document alike. No decision binds
        any of them, as before, and train-only is admitted under each; the validation read is now admitted under the
        family's own frozen document alone, and refused under a double, under no document and under the frozen
        document of another family (``UnfrozenPreregistrationError``, E-61)."""
        document, _ = undecided_family(tmp_path)
        double = tmp_path / "double.md"
        double.write_text("# test double\n", encoding="utf-8")
        ungoverned = {double: "has no §8.1 block", tmp_path / "none.md": "none.md does not exist"}
        ungoverned[ROOT / "docs" / "HYPOTHESIS_HX.md"] = "docs/HYPOTHESIS_HX.md does not exist"
        ids = (UNDECIDED_ID, "HX-dev", "H6", "H13", "H")
        for path in (document, *ungoverned):
            for hypothesis_id in ids:
                assert family_decision(hypothesis_id, path) is None
                guard_decided_family(hypothesis_id, path, reads_validation=True, trial_id="t")  # E-60's lock: silent
                guard_family_may_register(hypothesis_id, path, reads_validation=False)
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            guard_family_may_register(hypothesis_id, document, reads_validation=True, trial_id="t")
        for hypothesis_id in ("H6", "H13", "H"):
            with pytest.raises(
                UnfrozenPreregistrationError, match=f"declares family HX and does not govern {hypothesis_id}:"
            ):
                guard_family_may_register(hypothesis_id, document, reads_validation=True, trial_id="t")
        for path, found in ungoverned.items():
            for hypothesis_id in ids:
                with pytest.raises(UnfrozenPreregistrationError, match=found):
                    guard_family_may_register(hypothesis_id, path, reads_validation=True, trial_id="t")
        assert trial_ceiling_for(UNDECIDED_ID, document) == 150, "the copy keeps the ceiling of the document it copies"
        assert trial_ceiling_for(UNDECIDED_ID) is None, "the id alone has no document and no ceiling"

    def test_h2_and_h5_are_refused_as_before_by_their_own_documents(self) -> None:
        for reads_validation in (False, True):
            with pytest.raises(WithdrawnFamilyError, match="is WITHDRAWN and governs nothing"):
                guard_family_may_register("H2", H2_DOC, reads_validation=reads_validation)
            with pytest.raises(ClosedFamilyError, match="train-only included"):
                guard_family_may_register("H5-dev", H5_DOC, reads_validation=reads_validation)
        assert family_decision("H2", H2_DOC) is None and family_decision("H5-dev", H5_DOC) is None

    def test_the_ceilings_are_what_they_were(self) -> None:
        """A ceiling only refuses: the lock sits in front of it and changes none."""
        assert trial_ceiling_for("H1") == 150
        assert trial_ceiling_for("H3") == trial_ceiling_for("H3-dev") == 80
        assert trial_ceiling_for("H4") == trial_ceiling_for("H4-dev") == 60
        assert trial_ceiling_for("H5") == 60 and trial_ceiling_for("H2") is None

    def test_decisions_that_cannot_be_read_refuse_every_validation_read(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.json"
        for hypothesis_id in ("H3", UNDECIDED_ID):
            with pytest.raises(DecidedFamilyError, match="the families' decisions cannot be read"):
                guard_decided_family(hypothesis_id, reads_validation=True, decisions_path=missing)
            guard_decided_family(hypothesis_id, reads_validation=False, decisions_path=missing)  # nothing to read

    def test_the_guards_read_the_committed_file_and_take_no_other(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No environment variable and no flag: the two guards the harnesses call have no decisions parameter."""
        import inspect

        assert "decisions_path" not in inspect.signature(guard_family_may_register).parameters
        assert "decisions_path" not in inspect.signature(check_test_unlock).parameters
        for name in ("CTS_FAMILY_DECISIONS", "CTS_DECISIONS", "CTS_UNLOCK_DECIDED"):
            monkeypatch.setenv(name, str(tmp_path / "other.json"))
        with pytest.raises(DecidedFamilyError):
            guard_family_may_register("H1", DEFAULT_HYPOTHESIS_PATH, reads_validation=True)
        for parser in (cli.build_parser(), campaign_cli.build_parser(), h1_runner.build_parser()):
            options = {option for action in parser._actions for option in action.option_strings}
            assert not [o for o in options if "decid" in o or "decision" in o], options


class TestBothHarnesses:
    """The refusal comes before registration: the registry holds what it held, and nothing is written."""

    @pytest.mark.parametrize("hypothesis_id", list(DECIDED))
    def test_a_validation_read_is_refused_before_a_row_is_registered(self, tmp_path: Path, hypothesis_id: str) -> None:
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        ds = validation_set()
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)
            single = Backtest(
                _single(bars, "decided-single", hypothesis_id),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
            )
            assert single.hypothesis_path == DECIDED[hypothesis_id][0] and single.reads_validation()
            with pytest.raises(DecidedFamilyError, match=re.escape(_refusal(hypothesis_id))):
                single.run()
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="decided-set", hypothesis_id=hypothesis_id)
            portfolio = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials)
            with pytest.raises(DecidedFamilyError, match="trial 'decided-set' under family"):
                portfolio.run()
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275), "nothing was registered"
            assert trials.get("decided-single") is None and trials.get("decided-set") is None
            assert trials.trials(status="running") == []
        assert not (tmp_path / "single").exists() and not (tmp_path / "set").exists()

    @pytest.mark.parametrize("hypothesis_id", list(DECIDED))
    def test_a_train_only_trial_still_registers_and_runs(self, tmp_path: Path, hypothesis_id: str) -> None:
        bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))  # train-dated
        ds = train_set()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            result = Backtest(
                _single(bars, "train-single", hypothesis_id),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
            ).run()
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="train-set", hypothesis_id=hypothesis_id)
            set_result = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials).run()
            assert result.status == set_result.status == "completed"
            assert trials.count(hypothesis_id) == 0 and trials.count(hypothesis_id, all_splits=True) == 2
            assert trials.count_all() == 0, "train-only trials never enter rule R1's count"

    def test_a_copied_document_does_not_lift_it_and_an_undecided_family_runs(self, tmp_path: Path) -> None:
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        copy = tmp_path / "HYPOTHESIS_copy.md"
        copy.write_text(DEFAULT_HYPOTHESIS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        document, record = undecided_family(tmp_path / "hx")
        with TrialRegistry(tmp_path / "trials.db") as trials:
            for name, hypothesis_id, path in (("copy", "H1", copy), ("hx-doc", "H1", document), ("h1-doc", "HX", copy)):
                bt = Backtest(
                    _single(bars, name, hypothesis_id),
                    synthetic_market(bars),
                    artifacts_dir=tmp_path / name,
                    registry=trials,
                    hypothesis_path=path,
                )
                with pytest.raises(DecidedFamilyError, match="H1,? (is )?decided FAIL"):
                    bt.run()
            assert trials.count_all(all_splits=True) == 0
            # the same window under the test family with its own frozen document. Moved at E-61: a second run,
            # "hx-bare", registered the window under the bare id with no document at all; that is refused now
            # (no validation read without a frozen governing document), before a row is registered.
            Backtest(
                _single(bars, "hx-governed", UNDECIDED_ID),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "hx-governed",
                registry=trials,
                hypothesis_path=document,
                preregistration_path=record,
            ).run()
            bare = Backtest(
                _single(bars, "hx-bare", UNDECIDED_ID),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "hx-bare",
                registry=trials,
            )
            assert bare.hypothesis_path == ROOT / "docs" / "HYPOTHESIS_HX.md" and not bare.hypothesis_path.exists()
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_HX.md does not exist"):
                bare.run()
            assert trials.get("hx-bare") is None and not (tmp_path / "hx-bare").exists()
            assert trials.count(UNDECIDED_ID) == 1 == trials.count_all()


@pytest.fixture(scope="module")
def offline_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """March 2025 of the committed Vision fixtures: one month inside the validation split, read offline."""
    return _offline_store(tmp_path_factory.mktemp("decided"))


class TestTheCli:
    """``python -m cts.backtest``: exit code 3 and ``refused:``, as for a withdrawn or a closed family."""

    @pytest.mark.parametrize("hypothesis_id", list(DECIDED))
    def test_a_validation_window_exits_3_and_registers_nothing(
        self, offline_data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str
    ) -> None:
        args = ["--strategy", "flat", "--trial-id", "cli-decided", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--hypothesis-id", hypothesis_id]) == 3
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith(
            f"refused: trial 'cli-decided' under family {hypothesis_id!r} is refused: {_refusal(hypothesis_id)}"
        )
        assert not (tmp_path / "runs").exists()
        with TrialRegistry(tmp_path / "trials.db") as registry:  # bootstrapped before the refusal, nothing added
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            assert registry.get("cli-decided") is None and registry.trials(status="running") == []

    def test_h1_is_the_default_id_and_an_undecided_id_runs_the_same_window_under_its_frozen_document(
        self, offline_data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Moved at E-61 (it was ``…_and_an_undecided_id_runs_the_same_window``): the run under ``--hypothesis-id
        HX`` was admitted with no document behind the id. The CLI now refuses it as it refuses H1's (exit 3, nothing
        registered), and the same command runs once the family map resolves ``HX`` to a frozen document, as it would
        for a family written and frozen under ``docs/``."""
        args = ["--strategy", "flat", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--trial-id", "by-default"]) == 3
        assert "under family 'H1' is refused: family H1 is decided FAIL" in capsys.readouterr().err
        undecided = [*args, "--trial-id", "undecided", "--hypothesis-id", UNDECIDED_ID]
        assert cli.main(undecided) == 3
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err.startswith(
            "refused: trial 'undecided' under family 'HX' reads the validation split but its governing document"
        )
        assert "docs/HYPOTHESIS_HX.md does not exist: no validation-reading trial without a frozen" in captured.err
        with TrialRegistry(tmp_path / "trials.db") as registry:
            assert registry.get("undecided") is None and registry.count_all() == 88
        govern_undecided_family(monkeypatch, tmp_path / "hx_family")
        assert cli.main(undecided) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("undecided")
            assert row is not None and row.reads_validation and row.status == "completed"
            assert registry.get("by-default") is None and registry.count_all() == 88 + 1
            assert registry.count("H1") == 39 and registry.count(UNDECIDED_ID) == 1


class TestTheCampaignRunners:
    """A campaign whose window reads the validation split is refused before anything is loaded or planned, its dry
    run included; a train-only window plans as before."""

    def _args(self, root: Path, *extra: str) -> list[str]:
        (root / "data").mkdir(exist_ok=True)
        return [
            "--dry-run",
            *("--data-dir", str(root / "data")),
            *("--registry", str(root / "trials.db")),
            *("--artifacts-dir", str(root / "artifacts")),
            *extra,
        ]

    @pytest.mark.parametrize(
        "window",
        [("--window", "decision"), ("--start", "2024-02-01", "--end", "2024-02-10T23:59:59.999Z")],
        ids=["decision", "explicit"],
    )
    @pytest.mark.parametrize("hypothesis_id", ["H3", "H3-dev", "H4", "H4-dev"])
    def test_a_validation_reading_dry_run_is_refused_before_anything_is_planned(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str, window: tuple[str, ...]
    ) -> None:
        assert campaign_cli.main(self._args(tmp_path, "--hypothesis-id", hypothesis_id, *window)) == 2
        captured = capsys.readouterr()
        assert captured.out == "", "no plan line, no note"
        assert captured.err.startswith(
            f"refused: the campaign (every trial of its plan) under family {hypothesis_id!r} is refused: "
            f"{_refusal(hypothesis_id)}"
        )
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()
        # the run itself is refused the same way
        run = [a for a in self._args(tmp_path, "--hypothesis-id", hypothesis_id, *window) if a != "--dry-run"]
        assert campaign_cli.main(run) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and _refusal(hypothesis_id) in captured.err
        assert not (tmp_path / "trials.db").exists()

    def test_a_copy_of_the_document_does_not_lift_it(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        draft = draft_copy_of_h3(tmp_path)
        args = self._args(tmp_path, "--hypothesis-id", "H3-dev", "--hypothesis", str(draft), "--window", "decision")
        assert campaign_cli.main(args) == 2
        captured = capsys.readouterr()
        assert (
            captured.out == "" and _refusal("H3-dev") in captured.err and "the harness will refuse" not in captured.err
        )

    @pytest.mark.parametrize(
        ("hypothesis_id", "conditional"),
        [("H3-dev", "36 grid and 2 inverted trials"), ("H4-dev", "18 grid and 1 inverted trials")],
    )
    def test_the_burn_in_window_still_plans(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str, conditional: str
    ) -> None:
        """The train-only window of each family's document, under its development id: the dry run lists the plan as
        it did. (A prefix of its own: the default ``h4`` would meet the committed decision row ``h4-h4a-1x``.)"""
        args = self._args(tmp_path, "--hypothesis-id", hypothesis_id, "--window", "burn_in", "--trial-prefix", "e60")
        assert campaign_cli.main(args) == 0
        out = capsys.readouterr().out
        assert f"family {hypothesis_id} (frozen document)" in out and "(train; reads_validation=False)" in out
        assert "28 base trials (28 new, 0 adopted)" in out and conditional in out
        assert "count_all 88 (rule R1)" in out and "e60-grid-" in out
        with TrialRegistry(tmp_path / "trials.db") as registry:  # bootstrapped by the dry run, nothing registered
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)

    @pytest.mark.parametrize("dry_run", [True, False])
    def test_h1s_campaign_is_refused_whole(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], dry_run: bool
    ) -> None:
        """``run_e1_to_e7.py`` runs on the validation split only, under H1: nothing of it is left to run."""
        args = [
            *("--data-dir", str(tmp_path / "data")),
            *("--artifacts-dir", str(tmp_path / "artifacts")),
            *("--registry", str(tmp_path / "trials.db")),
            *(("--dry-run",) if dry_run else ()),
        ]
        assert h1_runner.main(args) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith(
            f"refused: the campaign (every trial of its plan) under family 'H1' is refused: {_refusal('H1')}"
        )
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()


class TestTheTestSplit:
    """A family decided FAIL passed no validation: it never unlocks the test split (program_closure.md §4)."""

    @pytest.mark.parametrize(
        ("family", "document", "record"),
        [
            ("H1", DEFAULT_HYPOTHESIS_PATH, DEFAULT_PREREGISTRATION_PATH),
            ("H3", H3_DOC, H3_RECORD),
            ("H4", H4_DOC, H4_RECORD),
        ],
    )
    def test_a_decided_familys_document_never_unlocks(
        self, tmp_path: Path, family: str, document: Path, record: Path
    ) -> None:
        marker = tmp_path / "m.json"
        sentence = re.escape(f"the test split cannot be unlocked for family {family} ({document}): it is decided FAIL")
        with pytest.raises(LockedTestSplitError, match=sentence) as refused:
            check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token="x")
        assert _refusal(family).removeprefix(f"family {family} is ") in str(refused.value)
        assert "never opens the test split (E-60; docs/decisions/program_closure.md §4)" in str(refused.value)
        # before the hash rule: the true record does not help, and a tampered one is not what is reported
        assert hypothesis_sha256(document) == recorded_hypothesis_sha256(record)
        tampered = tmp_path / "tampered.json"
        tampered.write_text(json.dumps({"hypothesis_family": family, "sha256": "0" * 64}), encoding="utf-8")
        for record_path in (record, tampered):
            with pytest.raises(LockedTestSplitError, match="it is decided FAIL"):
                check_test_unlock(
                    True, document, require_hash=True, record_path=record_path, marker_path=marker, opening_token="x"
                )
        # a copy still declares the family, and the id binds a test double
        copy = tmp_path / "copy.md"
        copy.write_text(document.read_text(encoding="utf-8"), encoding="utf-8")
        with pytest.raises(LockedTestSplitError, match=f"for family {family} "):
            check_test_unlock(True, copy, marker_path=marker, opening_token="x")
        # Moved at E-61: the id was shown to bind on a test double, which reached the decision because a file
        # without a §8.1 block passed every check before it. Such a file unlocks nothing now and is refused first,
        # as a draft is; that the id binds whatever document is passed is shown on a frozen, undecided one.
        double = tmp_path / "double.md"
        double.write_text("# test double\n", encoding="utf-8")
        with pytest.raises(LockedTestSplitError, match="has no §8.1 block and is not a pre-registration"):
            check_test_unlock(True, double, marker_path=marker, opening_token="x", hypothesis_id=f"{family}-dev")
        undecided, _ = undecided_family(tmp_path / "hx")
        with pytest.raises(LockedTestSplitError, match=f"for family {family} "):
            check_test_unlock(True, undecided, marker_path=marker, opening_token="x", hypothesis_id=f"{family}-dev")
        with pytest.raises(LockedTestSplitError, match="locked"):
            check_test_unlock(False, document, marker_path=marker)  # the flag is still asked for first
        assert not marker.exists() and not OPENED_MARKER.exists()

    def test_the_other_refusals_read_as_before_and_an_undecided_family_unlocks(self, tmp_path: Path) -> None:
        marker = tmp_path / "m.json"
        with pytest.raises(LockedTestSplitError, match="is CLOSED"):
            check_test_unlock(True, H5_DOC, marker_path=marker, opening_token="x")
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, H2_DOC, marker_path=marker, opening_token="x")
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, draft_copy_of_h3(tmp_path), marker_path=marker, opening_token="x")
        with pytest.raises(LockedTestSplitError, match="without the pre-registration document"):
            check_test_unlock(True, tmp_path / "none.md", marker_path=marker, opening_token="x", hypothesis_id="H1")
        assert not marker.exists()
        # the Stage 5 rule on the test family's frozen copy and its record: what a new family's freeze would pass
        document, record = undecided_family(tmp_path / "hx")
        check_test_unlock(
            True,
            document,
            require_hash=True,
            record_path=record,
            marker_path=marker,
            opening_token="hx",
            hypothesis_id=UNDECIDED_ID,
        )
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID and opening.opening_token == "hx"
        assert not OPENED_MARKER.exists()

    def test_the_store_and_the_harness_refuse_it_too(self, tmp_path: Path) -> None:
        test = Splits.load().test
        for document in (DEFAULT_HYPOTHESIS_PATH, H3_DOC, H4_DOC):
            store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=document)
            with pytest.raises(LockedTestSplitError, match="it is decided FAIL"):
                store.require_unlocked(test.start_ms, test.end_ms)
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        double = tmp_path / "double.md"
        double.write_text("# test double\n", encoding="utf-8")
        undecided, _ = undecided_family(tmp_path / "hx")
        # Moved at E-61: the third run was H3 under the test double and was refused as decided. A file without a
        # §8.1 block is refused before the decision is asked now (the fourth run); the id binding a document that is
        # not its family's is shown on a frozen, undecided one (the third).
        runs = (
            ("h1", "H1", None, "for family H1 "),
            ("h4dev", "H4-dev", None, "for family H4 "),
            ("h3", "H3", undecided, "for family H3 "),
            ("h3-double", "H3", double, "has no §8.1 block and is not a pre-registration"),
        )
        with TrialRegistry(tmp_path / "trials.db") as trials:
            for name, hypothesis_id, path, words in runs:
                bt = Backtest(
                    _single(bars, name, hypothesis_id, unlock_test=True),
                    synthetic_market(bars),
                    artifacts_dir=tmp_path / name,
                    registry=trials,
                    hypothesis_path=path,
                )
                assert not bt.reads_validation()
                with pytest.raises(LockedTestSplitError, match=words):
                    bt.run()
            assert trials.count_all(all_splits=True) == 0
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()

    def test_decisions_that_cannot_be_read_keep_it_locked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document, record = undecided_family(tmp_path)
        monkeypatch.setattr(splits_module, "DEFAULT_FAMILY_DECISIONS_PATH", tmp_path / "missing.json")
        with pytest.raises(LockedTestSplitError, match="the families' decisions cannot be read"):
            check_test_unlock(True, document, record_path=record, marker_path=tmp_path / "m.json", opening_token="x")
        with pytest.raises(DecidedFamilyError, match="the families' decisions cannot be read"):
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True)
        assert not (tmp_path / "m.json").exists()


class TestWhatDoesNotPassThroughTheLock:
    """The bootstrap and the readers of what is recorded: none of them reads the decisions."""

    @pytest.fixture
    def no_lock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Any path through the lock reads the decisions: here that read fails the test."""

        def touched(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("the lock was consulted")

        monkeypatch.setattr(splits_module, "load_family_decisions", touched)

    def test_the_bootstrap_restores_88_and_275_without_it(self, tmp_path: Path, no_lock: None) -> None:
        """``bootstrap_registry`` imports the committed rows directly (``import_historical``), never through a
        harness: the 88 validation-reading rows of the decided families come back as they were recorded."""
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)
            assert {i: trials.count(i) for i in DECIDED} == {"H1": 39, "H3": 48, "H3-dev": 0, "H4": 1, "H4-dev": 0}
            assert trials.count("H3-dev", all_splits=True) == 35 and trials.count("H4-dev", all_splits=True) == 83
            assert [r.hypothesis_id for r in trials.preregistrations()] == ["H1", "H3", "H4"]
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275), "idempotent"

    def test_the_recorded_gate_of_h4_is_re_printed_without_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], no_lock: None
    ) -> None:
        """``scripts/acceptance_gate.py`` on H4's committed gate inputs: a reader of what was recorded, which
        registers nothing and still prints the recorded FAIL."""
        bootstrap_registry(tmp_path / "trials.db").close()
        rc = gate_cli.main(
            [
                *("--inputs", str(H4_GATE_INPUTS), "--hypothesis-id", "H4", "--skip-consistency"),
                *("--registry", str(tmp_path / "trials.db"), "--report", str(tmp_path / "gate_report.json")),
            ]
        )
        out = capsys.readouterr().out
        assert rc == 1 and "family H4: 1 variant(s)" in out and "rank_momentum: FAIL" in out and "GATE C: FAIL" in out
        assert json.loads((tmp_path / "gate_report.json").read_text(encoding="utf-8"))["gate_c"] == "FAIL"
        with TrialRegistry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)

    def test_the_lock_is_reached_from_the_registering_paths_only(self) -> None:
        """Who names the guards: the module that defines them, the two harnesses, the two campaign runners, the
        loader for the unlock and, since E-74, the universe screen for the lock. The registry, the gate, the analytics
        and every other script do not.

        Moved at E-74: this pinned six modules; the universe screen now asks check_test_unlock, with no unlock, before
        it lists or reads a daily file of a span that touches the test split, so it is the seventh. It names no other
        guard, and nothing else in the list changes.
        """
        callers: dict[str, set[str]] = {}
        names = ("guard_family_may_register", "guard_decided_family", "check_test_unlock", "family_decision")
        for base in ("cts", "scripts"):
            for path in sorted((ROOT / base).rglob("*.py")):
                code = "\n".join(line.split("#", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())
                found = {name for name in names if re.search(rf"\b{name}\(", code)}
                if found:
                    callers[str(path.relative_to(ROOT))] = found
        assert callers == {
            "cts/backtest/splits.py": set(names),
            "cts/backtest/harness.py": {"guard_family_may_register", "check_test_unlock"},
            "cts/backtest/portfolio.py": {"guard_family_may_register", "check_test_unlock"},
            "cts/data/loader.py": {"check_test_unlock"},
            "cts/data/universe_screen.py": {"check_test_unlock"},  # E-74: the lock, with no unlock
            "scripts/experiments/run_h3_campaign.py": {"guard_family_may_register", "guard_decided_family"},
            "scripts/experiments/run_e1_to_e7.py": {"guard_decided_family"},
        }


class TestTheClosingRecordAndItsCompanions:
    """The dated E-60 block of docs/decisions/program_closure.md §9, and its sentences in README.md and the protocol."""

    def test_the_e60_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-60 (2026-11-09).**"
        assert raw.count(marker) == 1 and raw.index("**E-59 (2026-11-09).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E60_SHA256
        assert raw.splitlines()[2].startswith("**Status: DECIDED (E-58, 2026-11-08).**")
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "«بعد از این errata، قفل سراسری برای ثبت trial تازه زیر H1 تا H4 ساخته شود؟»",
            '**«بله، بساز»** ("yes, build it"), relayed and recorded by the orchestrator session',
            'for H6\'s freeze and campaign on its "yes" path, which did not start',
            "**What the lock refuses.**",
            "raises `DecidedFamilyError` under `H1`, `H3`, `H3-dev`, `H4` and `H4-dev` before a row is registered",
            "its dry run included, before anything is loaded or planned (exit 2)",
            "**What it does not refuse.** Train-only trials under H1, H3 and H4 stay admitted",
            "breaks 129 tests and errors 86 more across 27 files",
            "refusing validation-reading trials alone breaks 17 tests in 8 files",
            "it is no licence for a new research run under a decided family",
            '**Where "decided" is read from.** `config/family_decisions.json`, new: H1, H3 and H4, each FAIL',
            "no flag or environment variable turns it off",
            "**The test split.** `check_test_unlock` refuses a decided family before the hash rule",
            "It is the same decision, not a new rule",
            "is superseded by this block and stays as written",
            "**Nothing above this block changes.**",
            "a fresh registry counts 88 / 275",
            "53 in 15 files",
        ):
            assert phrase in block, phrase

    def test_the_block_quotes_the_earlier_text_as_it_stands(self) -> None:
        """What the block supersedes and what it makes binding are quoted word for word from the text above it."""
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = raw.index("**E-60 (2026-11-09).**")
        above, block = " ".join(raw[:marker].split()), " ".join(raw[marker:].split())
        for quoted in (
            "No guard refuses new trials under H1 to H4: that would be a program-level decision for the user, not "
            "hygiene.",
            "No family passed its validation criteria, so it has not been opened for any",
            "unless `unlock_test` is set and the governing family's document exists **and is frozen**",
        ):
            assert above.count(quoted) == 1 and f'"{quoted}"' in block, quoted
        assert "a run under a decided family would be the user's decision" in above, "the E-59 block, cited"

    def test_the_readme_and_the_protocol_carry_the_lock(self) -> None:
        readme = " ".join(README.read_text(encoding="utf-8").split())
        closed = readme[readme.index("**The program is closed (2026-11-08).**") :]
        closed = closed[: closed.index("**Outcome (2026-11-04).**")]
        for phrase in ("Since E-60 (2026-11-09", "«بله، بساز»", "`config/family_decisions.json`", "are refused now"):
            assert phrase in closed, phrase
        assert "train-only runs staying admitted" in closed
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        statuses = protocol[protocol.index("**The governing document of a family (task E-47;") :]
        statuses = statuses[: statuses.index("The parser (`cts/validation/hypothesis_doc.py`)")]
        for phrase in (
            "Since E-60 (2026-11-09) a frozen document is not enough when its family is *decided*",
            "`config/family_decisions.json` lists H1, H3 and H4, each FAIL",
            "**no new trial whose window reads the validation split**",
            "`DecidedFamilyError`",
            "**Train-only trials stay admitted**, which is the asymmetry with H5",
            "**never unlocks the test split** (`check_test_unlock`, before the hash rule)",
            "its dry run included, before anything is planned (exit 2)",
        ):
            assert phrase in statuses, phrase
        marker = "**The closure of the program (E-58, 2026-11-08; `docs/decisions/program_closure.md`):**"
        closure = protocol[protocol.index(marker) : protocol.index("## 8.")]
        assert (
            "Since E-60 (2026-11-09) the decisions of H1, H3 and H4 are binding in code as H5's closure is" in closure
        )
        assert "train-only trials staying admitted (§5; `config/family_decisions.json`)" in closure
