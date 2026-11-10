"""E-61: a trial whose window reads the validation split is registered only under a frozen governing document
(2026-11-09).

The gap was as old as E-47. ``guard_family_may_register`` refused a validation read under a draft and left "a document
without a §8.1 block (test doubles) and a family without a document" unrestricted, so an id that names no family of
the program — ``HX``, which the family map resolves to a ``docs/HYPOTHESIS_HX.md`` that does not exist — registered a
validation-reading trial that rule R1 counts, under no pre-registration and no ceiling, while a draft document
refused the same read. The orchestrator session found it while verifying E-60 and proposed this task; the user
started it on 2026-11-09, which is their decision to close the gap.

The tests pin the guard for every document status and both reads, the three new refusals word for word, the earlier
refusals reading as they did, both harnesses refusing before a row is registered, the CLI's exit code under an id
without a document, the campaign runner (which parses its document before it plans), the test family's frozen copy
still admitted and counted, train-only unchanged, and the bootstrap's 88 / 275. No market data is read: the bars are
synthetic or the committed March 2025 fixtures, and every registry is a throwaway under ``tmp_path``.

The test-split unlock had the same limiting case: ``check_test_unlock`` refused a missing document, a draft and a
closed one, and passed a file without a §8.1 block. The task's first report recorded it as open; the user answered
"Yes, close it" on 2026-11-09, and ``TestTheTestSplitUnlock`` pins the refusal, in the function, in the loader and in
both harnesses, with the earlier refusals reading as they did.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import re
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.experiments.run_e1_to_e7 as h1_runner
import scripts.experiments.run_h3_campaign as campaign_cli
from cts.backtest import __main__ as cli
from cts.backtest import harness as harness_module
from cts.backtest import portfolio as portfolio_module
from cts.backtest import splits as splits_module
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    ROOT,
    STATUS_CLOSED,
    STATUS_DRAFT,
    STATUS_FROZEN,
    STATUS_MISSING,
    STATUS_UNKNOWN,
    STATUS_WITHDRAWN,
    ClosedFamilyError,
    DecidedFamilyError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    check_test_unlock,
    declared_family,
    document_status,
    family_decision,
    guard_family_may_register,
    hypothesis_sha256,
    read_test_split_opening,
)
from cts.core.time import parse_utc
from cts.data.loader import SilverStore
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import HypothesisDocumentError, load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, undecided_document, undecided_record
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of
from tests.synthetic import random_walk_bars
from tests.test_families import train_set, validation_set
from tests.test_harness import _month_args, _offline_store
from tests.test_portfolio_harness import registry_of, set_spec

H2_DOC = ROOT / "docs" / "HYPOTHESIS_H2.md"
H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"
HX_DOC = ROOT / "docs" / "HYPOTHESIS_HX.md"
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
README = ROOT / "README.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
#: SHA-256 of the closing record up to its E-61 block: E-58's record with the E-57, E-59 and E-60 blocks, as E-60 left
#: them
CLOSURE_BEFORE_E61_SHA256 = "b6f687c2b35bb9bbf6ac166677dd5242c87745aaf1451c90b71f433c032e4bb3"
#: SHA-256 of the closing record up to the E-61 test-split paragraph: the E-61 block included, as its first commits
#: left it
CLOSURE_BEFORE_E61_UNLOCK_SHA256 = "da3e9ad8e96a9732bc66fb108c737e9e9fd002805b819602638205d3ee0ab261"
VALIDATION_DAY = parse_utc("2024-06-01")
TEST_SPLIT_DAY = parse_utc("2025-06-01")
#: the committed marker's path; ``tests/conftest.py`` points the code's default at ``tmp_path`` for every test
OPENED_MARKER = ROOT / "config" / "test_split_opened.json"

#: what every refusal of the rule ends with
RULE = (
    "no validation-reading trial without a frozen governing document (E-61); a new family needs its own document, "
    "frozen (the freeze sets registered_utc, records the hash in the family's preregistration record and tags the "
    "commit); train-only windows are allowed"
)


def _documents(root: Path) -> dict[str, Path]:
    """One document of each kind the rule tells apart, all of the test family or of none."""
    frozen = undecided_document(root / "frozen")
    text = frozen.read_text(encoding="utf-8")
    draft = root / "HYPOTHESIS_HX_draft.md"
    draft.write_text(
        re.sub(r"^registered_utc: .*$", 'registered_utc: "DRAFT"', text, count=1, flags=re.MULTILINE),
        encoding="utf-8",
    )
    double = root / "double.md"
    double.write_text("# test double\n", encoding="utf-8")
    nameless = root / "nameless.md"
    nameless.write_text(text.replace(f"hypothesis_family: {UNDECIDED_ID}\n", "", 1), encoding="utf-8")
    documents = {"frozen": frozen, "draft": draft, "double": double, "nameless": nameless, "none": root / "none.md"}
    assert [document_status(documents[name]) for name in ("frozen", "draft", "double", "nameless", "none")] == [
        STATUS_FROZEN,
        STATUS_DRAFT,
        STATUS_UNKNOWN,
        STATUS_FROZEN,
        STATUS_MISSING,
    ]
    assert declared_family(frozen) == UNDECIDED_ID and declared_family(nameless) is None
    return documents


class TestTheGuard:
    """``guard_family_may_register``: a validation read under a frozen governing document, or not at all."""

    def test_every_status_and_both_reads(self, tmp_path: Path) -> None:
        """The whole table. Only a frozen document of an undecided family that declares the id's family admits a
        validation read; train-only is refused by a withdrawn and by a closed document alone, as before E-61."""
        documents = _documents(tmp_path)
        table: list[tuple[str, Path, type[Exception] | None, type[Exception] | None]] = [
            # id, document, the validation read, the train-only trial
            ("H2", H2_DOC, WithdrawnFamilyError, WithdrawnFamilyError),
            ("H5-dev", H5_DOC, ClosedFamilyError, ClosedFamilyError),
            (UNDECIDED_ID, documents["draft"], UnfrozenPreregistrationError, None),
            (UNDECIDED_ID, documents["double"], UnfrozenPreregistrationError, None),
            (UNDECIDED_ID, documents["none"], UnfrozenPreregistrationError, None),
            (UNDECIDED_ID, HX_DOC, UnfrozenPreregistrationError, None),
            ("H1", DEFAULT_HYPOTHESIS_PATH, DecidedFamilyError, None),
            ("H3-dev", H3_DOC, DecidedFamilyError, None),
            ("H4", H4_DOC, DecidedFamilyError, None),
            ("HY", documents["frozen"], UnfrozenPreregistrationError, None),
            (UNDECIDED_ID, documents["nameless"], UnfrozenPreregistrationError, None),
            (UNDECIDED_ID, documents["frozen"], None, None),
            ("HX-dev", documents["frozen"], None, None),
        ]
        assert {document_status(path) for _, path, _, _ in table} == {
            STATUS_WITHDRAWN,
            STATUS_CLOSED,
            STATUS_DRAFT,
            STATUS_UNKNOWN,
            STATUS_MISSING,
            STATUS_FROZEN,
        }, "every status the code knows"
        for hypothesis_id, path, validation, train_only in table:
            for reads_validation, refusal in ((True, validation), (False, train_only)):
                if refusal is None:
                    guard_family_may_register(hypothesis_id, path, reads_validation=reads_validation, trial_id="t")
                    continue
                with pytest.raises(refusal) as refused:
                    guard_family_may_register(hypothesis_id, path, reads_validation=reads_validation, trial_id="t")
                assert type(refused.value) is refusal, (hypothesis_id, path)
                assert isinstance(refused.value, PermissionError), "one family of refusals"

    def test_the_new_refusals_name_the_case_and_what_a_new_family_needs(self, tmp_path: Path) -> None:
        documents = _documents(tmp_path)
        cases = {
            documents["double"]: f"{documents['double']} has no §8.1 block and is not a pre-registration",
            documents["none"]: f"its governing document {documents['none']} does not exist",
            HX_DOC: f"its governing document {HX_DOC} does not exist",
            documents["nameless"]: f"{documents['nameless']} declares no family and does not govern HX",
        }
        for path, found in cases.items():
            with pytest.raises(UnfrozenPreregistrationError) as refused:
                guard_family_may_register(UNDECIDED_ID, path, reads_validation=True, trial_id="t")
            assert str(refused.value) == f"trial 't' under family 'HX' reads the validation split but {found}: {RULE}"
        with pytest.raises(UnfrozenPreregistrationError) as refused:
            guard_family_may_register("HY-dev", documents["frozen"], reads_validation=True)
        assert str(refused.value) == (
            f"under family 'HY-dev' reads the validation split but {documents['frozen']} declares family HX and does "
            f"not govern HY: {RULE}"
        )

    def test_the_draft_refusal_reads_as_it_did(self, tmp_path: Path) -> None:
        """E-47's sentence, word for word: E-61 generalises the rule and leaves its first case alone."""
        draft = _documents(tmp_path)["draft"]
        with pytest.raises(UnfrozenPreregistrationError) as refused:
            guard_family_may_register(UNDECIDED_ID, draft, reads_validation=True, trial_id="t")
        assert str(refused.value) == (
            f"trial 't' under family 'HX' reads the validation split but {draft} is a DRAFT (its §8.1 registered_utc "
            "is not set): no validation-reading trial before the freeze (the freeze sets registered_utc, records the "
            "hash in the family's preregistration record and tags the commit); train-only windows are allowed"
        )
        assert "E-61" not in str(refused.value)

    def test_the_withdrawn_closed_and_decided_refusals_read_as_they_did(self, tmp_path: Path) -> None:
        for reads_validation in (True, False):
            with pytest.raises(WithdrawnFamilyError) as withdrawn:
                guard_family_may_register("H2", H2_DOC, reads_validation=reads_validation, trial_id="t")
            assert str(withdrawn.value) == (
                f"trial 't' under family 'H2' is refused: {H2_DOC} is WITHDRAWN and governs nothing; no trial may be "
                "registered under a withdrawn family (a new family needs its own document)"
            )
            with pytest.raises(ClosedFamilyError) as closed:
                guard_family_may_register("H5-dev", H5_DOC, reads_validation=reads_validation, trial_id="t")
            assert str(closed.value) == (
                f"trial 't' under family 'H5-dev' is refused: {H5_DOC} is CLOSED (its record: "
                "docs/decisions/gate_c_h5.md) and governs no new trial; no trial may be registered under a closed "
                "family, train-only included (E-57; a new family needs its own document)"
            )
        with pytest.raises(DecidedFamilyError) as decided:
            guard_family_may_register("H3-dev", H3_DOC, reads_validation=True, trial_id="t")
        assert str(decided.value) == (
            "trial 't' under family 'H3-dev' is refused: family H3 is decided FAIL (2026-11-03; its record: "
            "docs/decisions/gate_c_h3.md) and admits no new trial that reads the validation split (E-60); train-only "
            "trials remain allowed; a new question needs a new family with its own document "
            "(docs/decisions/program_closure.md §7)"
        )
        # the decision speaks before the question of whose document it is: a decided id under the test family's
        # frozen document, and the test family's id under a decided family's, are refused as E-60 refused them
        frozen = _documents(tmp_path)["frozen"]
        with pytest.raises(DecidedFamilyError, match="under family 'H1' is refused: family H1 is decided FAIL"):
            guard_family_may_register("H1", frozen, reads_validation=True)
        with pytest.raises(DecidedFamilyError, match="is the document of family H4, decided FAIL"):
            guard_family_may_register(UNDECIDED_ID, H4_DOC, reads_validation=True)

    def test_the_document_that_admits_the_read_is_the_one_whose_ceiling_counts_it(self, tmp_path: Path) -> None:
        """What the rule buys: the document that admits the read is the one whose ceiling the registry enforces. A
        document that governs nothing under an id (missing, block-less, another family's) gives no ceiling and now
        admits no validation read either; the family is compared as ``trial_ceiling_for`` compares it."""
        documents = _documents(tmp_path)
        ids = (UNDECIDED_ID, "HX-dev", " HX ", "hx", "HX2", "HY", "H6", "H")
        admitted = []
        for hypothesis_id in ids:
            for name, path in documents.items():
                try:
                    guard_family_may_register(hypothesis_id, path, reads_validation=True)
                except UnfrozenPreregistrationError:
                    continue
                admitted.append((hypothesis_id, name))
                assert trial_ceiling_for(hypothesis_id, path) == 150, (hypothesis_id, name)
                assert family_decision(hypothesis_id, path) is None
        assert admitted == [(UNDECIDED_ID, "frozen"), ("HX-dev", "frozen"), (" HX ", "frozen")]
        for hypothesis_id in ("hx", "HX2", "HY", "H6", "H"):
            assert trial_ceiling_for(hypothesis_id, documents["frozen"]) is None, "no ceiling, and no validation read"
        for name in ("double", "none", "nameless"):
            assert trial_ceiling_for(UNDECIDED_ID, documents[name]) is None, name
        assert trial_ceiling_for(UNDECIDED_ID) is None and not HX_DOC.exists()

    def test_what_the_rule_does_not_check(self, tmp_path: Path) -> None:
        """Found, flagged, not closed by E-61: the guard reads the document's text (status, declared family), not
        its contents. A §8.1 block with a family and a date that the parser refuses is "frozen" to the guard and
        admits the read with no ceiling. It takes writing such a block on purpose, where an id without a document
        took nothing; the hash rule stays the test-split unlock's alone. Pinned so that closing it is a visible
        change, not a silent one.

        Moved at E-62 (the name stays: the E-61 hand-over cites it): this was the pin of the open item, and the
        item is closed. The block still reads as frozen and of ``HX`` to the text and the parser still refuses it;
        the guard, which admitted the read, now asks the parser last and refuses it, and so does the unlock, at
        Stage ≤ 4, where it passed and wrote a marker, and at Stage 5 before the hash rule, which was what stopped
        it. What E-62 in turn does not check is pinned in ``tests/test_frozen_means_parsed.py``."""
        stub = tmp_path / "HYPOTHESIS_HX.md"
        stub.write_text(
            '### 8.1 x\n\n```yaml\nhypothesis_family: HX\nregistered_utc: "2026-11-09"\n```\n', encoding="utf-8"
        )
        assert document_status(stub) == STATUS_FROZEN and declared_family(stub) == UNDECIDED_ID
        with pytest.raises(HypothesisDocumentError):
            load_preregistered(stub)
        with pytest.raises(UnfrozenPreregistrationError, match="reads as frozen and the parser does not accept it"):
            guard_family_may_register(UNDECIDED_ID, stub, reads_validation=True)
        guard_family_may_register(UNDECIDED_ID, stub, reads_validation=False)  # train-only: not asked
        assert trial_ceiling_for(UNDECIDED_ID, stub) is None
        for require_hash, marker in ((False, tmp_path / "m.json"), (True, tmp_path / "m5.json")):
            with pytest.raises(LockedTestSplitError, match="reads as frozen and the parser does not accept it") as no:
                check_test_unlock(True, stub, require_hash=require_hash, marker_path=marker, opening_token="x")
            assert "'grid' must be a mapping" in str(no.value) and "edited after registration" not in str(no.value)
            assert not marker.exists()
        assert not OPENED_MARKER.exists()

    def test_the_guard_has_no_switch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No parameter, flag or environment variable admits the read, and the command line cannot name a document
        for an id: the only way to a validation read is a frozen document where the family map looks for it."""
        assert list(inspect.signature(guard_family_may_register).parameters) == [
            "hypothesis_id",
            "hypothesis_path",
            "reads_validation",
            "trial_id",
        ]
        for name in ("CTS_ALLOW_UNGOVERNED", "CTS_HYPOTHESIS", "CTS_HYPOTHESIS_PATH", "CTS_UNFROZEN"):
            monkeypatch.setenv(name, "1")
        with pytest.raises(UnfrozenPreregistrationError):
            guard_family_may_register(UNDECIDED_ID, HX_DOC, reads_validation=True)
        options = {option for action in cli.build_parser()._actions for option in action.option_strings}
        assert [o for o in sorted(options) if "hypothesis" in o or "document" in o] == ["--hypothesis-id"]
        assert not [o for o in options if "frozen" in o or "govern" in o or "prereg" in o]


def _single(bars: list, trial_id: str, hypothesis_id: str):  # type: ignore[no-untyped-def,type-arg]
    return make_spec(bars, strategy="flat", variant="default", trial_id=trial_id, hypothesis_id=hypothesis_id)


#: (the id, which document of ``_documents`` the run is handed or ``None`` for the family map's, the refusal's words)
UNGOVERNED = {
    "no-document": (UNDECIDED_ID, None, "its governing document .*docs/HYPOTHESIS_HX.md does not exist"),
    "a-missing-document": (UNDECIDED_ID, "none", r"its governing document .*none\.md does not exist"),
    "no-block": (UNDECIDED_ID, "double", r"double\.md has no §8\.1 block and is not a pre-registration"),
    "a-draft": (UNDECIDED_ID, "draft", r"HYPOTHESIS_HX_draft\.md is a DRAFT"),
    "another-familys-document": ("HY", "frozen", "declares family HX and does not govern HY"),
    "a-document-of-no-family": (UNDECIDED_ID, "nameless", "declares no family and does not govern HX"),
}


class TestBothHarnesses:
    """The refusal comes before registration: the registry holds what it held, and nothing is written."""

    @pytest.mark.parametrize("case", list(UNGOVERNED))
    def test_a_validation_read_is_refused_before_a_row_is_registered(self, tmp_path: Path, case: str) -> None:
        hypothesis_id, name, words = UNGOVERNED[case]
        path = _documents(tmp_path / "documents")[name] if name is not None else None
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        ds = validation_set()
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)
            single = Backtest(
                _single(bars, "ungoverned-single", hypothesis_id),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=path,
            )
            assert single.reads_validation()
            if name is None:
                assert single.hypothesis_path == HX_DOC, "resolved from the id, and not there"
            with pytest.raises(UnfrozenPreregistrationError, match=f"trial 'ungoverned-single' under family .*{words}"):
                single.run()
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="ungoverned-set", hypothesis_id=hypothesis_id)
            portfolio = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=path
            )
            assert portfolio.reads_validation()
            with pytest.raises(UnfrozenPreregistrationError, match=f"trial 'ungoverned-set' under family .*{words}"):
                portfolio.run()
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275), "nothing was registered"
            assert trials.get("ungoverned-single") is None and trials.get("ungoverned-set") is None
            assert trials.count(hypothesis_id, all_splits=True) == 0 and trials.trials(status="running") == []
        assert not (tmp_path / "single").exists() and not (tmp_path / "set").exists()

    @pytest.mark.parametrize("case", list(UNGOVERNED))
    def test_a_train_only_trial_registers_and_runs_as_before(self, tmp_path: Path, case: str) -> None:
        """Under no document, a missing one, a test double, a draft, another family's or a nameless one: the
        train-only lane is where the platform's tests and engineering runs live, and rule R1 never counts it."""
        hypothesis_id, name, _ = UNGOVERNED[case]
        path = _documents(tmp_path / "documents")[name] if name is not None else None
        bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))  # train-dated
        ds = train_set()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            single = Backtest(
                _single(bars, "train-single", hypothesis_id),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=path,
            )
            assert not single.reads_validation()
            result = single.run()
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="train-set", hypothesis_id=hypothesis_id)
            set_result = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=path
            ).run()
            assert result.status == set_result.status == "completed"
            assert trials.count(hypothesis_id) == 0 and trials.count(hypothesis_id, all_splits=True) == 2
            assert trials.count_all() == 0, "train-only trials never enter rule R1's count"

    def test_the_familys_frozen_document_admits_the_read_and_counts_it(self, tmp_path: Path) -> None:
        """The other side of the rule: a frozen copy that declares the test family, handed to the harness, admits
        the same window, and the trial is counted under that document's ceiling."""
        document = _documents(tmp_path / "documents")["frozen"]
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        ds = validation_set()
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            single = Backtest(
                _single(bars, "governed-single", UNDECIDED_ID),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
            )
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="governed-set", hypothesis_id="HX-dev")
            portfolio = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=document
            )
            assert single.run().status == portfolio.run().status == "completed"
            assert trials.count(UNDECIDED_ID) == 1 == trials.count("HX-dev")
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88 + 2, 275 + 2)
            for trial_id in ("governed-single", "governed-set"):
                row = trials.get(trial_id)
                assert row is not None and row.reads_validation and row.status == "completed"
            assert trial_ceiling_for(UNDECIDED_ID, document) == trial_ceiling_for("HX-dev", document) == 150


@pytest.fixture(scope="module")
def offline_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """March 2025 of the committed Vision fixtures: one month inside the validation split, read offline."""
    return _offline_store(tmp_path_factory.mktemp("ungoverned"))


class TestTheCli:
    """``python -m cts.backtest``: exit code 3 and ``refused:``, as for the other family refusals."""

    @pytest.mark.parametrize("hypothesis_id", [UNDECIDED_ID, "HX-dev", "H6", "H6-dev", "scratch"])
    def test_an_id_without_a_document_exits_3_on_a_validation_window(
        self, offline_data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str
    ) -> None:
        document = governing_paths(hypothesis_id).document
        assert document.parent == ROOT / "docs" and not document.exists()
        args = ["--strategy", "flat", "--trial-id", "cli-ungoverned", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--hypothesis-id", hypothesis_id]) == 3
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == (
            f"refused: trial 'cli-ungoverned' under family {hypothesis_id!r} reads the validation split but its "
            f"governing document {document} does not exist: {RULE}\n"
        )
        assert not (tmp_path / "runs").exists()
        with TrialRegistry(tmp_path / "trials.db") as registry:  # bootstrapped before the refusal, nothing added
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            assert registry.get("cli-ungoverned") is None and registry.trials(status="running") == []

    @pytest.mark.usefixtures("hx_governed")
    def test_the_same_command_runs_once_the_family_has_a_frozen_document(
        self, offline_data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """With the family map resolving ``HX`` to a frozen document, as for a family written and frozen under
        ``docs/``; an id the map does not know stays refused beside it."""
        args = ["--strategy", "flat", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--trial-id", "cli-governed", "--hypothesis-id", UNDECIDED_ID]) == 0
        assert cli.main([*args, "--trial-id", "cli-other", "--hypothesis-id", "HY"]) == 3
        assert "docs/HYPOTHESIS_HY.md does not exist" in capsys.readouterr().err
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("cli-governed")
            assert row is not None and row.reads_validation and row.hypothesis_id == UNDECIDED_ID
            assert registry.get("cli-other") is None and registry.count_all() == 88 + 1


class TestTheCampaignRunners:
    """The runners need no new check before the plan: each parses its document first, and a document that cannot
    be parsed (missing, no §8.1 block) is refused there, before anything is loaded, planned or registered."""

    def _args(self, root: Path, *extra: str) -> list[str]:
        (root / "data").mkdir(exist_ok=True)
        return [
            *("--data-dir", str(root / "data")),
            *("--registry", str(root / "trials.db")),
            *("--artifacts-dir", str(root / "artifacts")),
            *extra,
        ]

    @pytest.mark.parametrize("dry_run", [True, False])
    @pytest.mark.parametrize(
        "window",
        [("--window", "decision"), ("--start", "2024-02-01", "--end", "2024-02-10T23:59:59.999Z")],
        ids=["decision", "explicit"],
    )
    def test_the_portfolio_runner_refuses_an_id_without_a_document_and_a_test_double(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], window: tuple[str, ...], dry_run: bool
    ) -> None:
        double = _documents(tmp_path / "documents")["double"]
        mode = ("--dry-run",) if dry_run else ()
        for flags, words in (
            (("--hypothesis-id", UNDECIDED_ID), f"refused: cannot read {HX_DOC}"),
            (("--hypothesis-id", "HX-dev"), f"refused: cannot read {HX_DOC}"),
            (("--hypothesis-id", UNDECIDED_ID, "--hypothesis", str(double)), "refused: no '### 8.1' heading"),
        ):
            assert campaign_cli.main(self._args(tmp_path, *flags, *window, *mode)) == 2
            captured = capsys.readouterr()
            assert captured.out == "" and captured.err.startswith(words), flags
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()

    def test_h1s_runner_takes_no_id_and_is_refused_whole_as_before(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        options = {option for action in h1_runner.build_parser()._actions for option in action.option_strings}
        assert "--hypothesis-id" not in options, "its family is H1, the configuration's"
        assert h1_runner.main(self._args(tmp_path, "--dry-run")) == 2
        assert "under family 'H1' is refused: family H1 is decided FAIL" in capsys.readouterr().err
        assert not (tmp_path / "trials.db").exists()


class TestTheRecordIsUntouched:
    """The rule refuses new registrations; what is recorded is restored without passing through it."""

    def test_the_bootstrap_restores_88_and_275_without_the_guard(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def touched(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("the guard was consulted")

        for module in (splits_module, harness_module, portfolio_module):
            monkeypatch.setattr(module, "guard_family_may_register", touched)
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)
            rows = trials.trials()
        ids = {row.hypothesis_id for row in rows}
        assert ids == {"H1", "H3", "H3-dev", "H4", "H4-dev", "H5-dev"}
        # the gap was never used in the record: every restored row is under an id whose document exists, and every
        # validation-reading one under a family whose document is frozen
        assert all(governing_paths(hypothesis_id).document.is_file() for hypothesis_id in ids)
        reading = {row.hypothesis_id for row in rows if row.reads_validation}
        assert reading == {"H1", "H3", "H4"}
        assert all(
            document_status(governing_paths(hypothesis_id).document) == STATUS_FROZEN for hypothesis_id in reading
        )

    def test_the_ceilings_are_what_they_were(self) -> None:
        assert trial_ceiling_for("H1") == 150
        assert trial_ceiling_for("H3") == trial_ceiling_for("H3-dev") == 80
        assert trial_ceiling_for("H4") == trial_ceiling_for("H4-dev") == 60
        assert trial_ceiling_for("H5") == 60 and trial_ceiling_for("H2") is None
        assert trial_ceiling_for(UNDECIDED_ID) is None and trial_ceiling_for("HX-dev") is None


class TestTheTestFamily:
    """``tests/decided_helpers.py``: the frozen copy the suite runs its validation-dated mechanics under."""

    def test_no_document_of_the_test_family_is_committed(self) -> None:
        for hypothesis_id in (UNDECIDED_ID, "HX-dev", "HY"):
            governing = governing_paths(hypothesis_id)
            assert not governing.document.exists() and not governing.record.exists(), hypothesis_id
        assert governing_paths(UNDECIDED_ID).document == HX_DOC

    def test_the_fixture_moves_the_map_for_the_test_family_alone(self, hx_governed: tuple[Path, Path]) -> None:
        document, record = hx_governed
        assert not document.is_relative_to(ROOT) and document_status(document) == STATUS_FROZEN
        assert declared_family(document) == UNDECIDED_ID and family_decision(UNDECIDED_ID, document) is None
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            governing = governing_paths(hypothesis_id)
            assert (governing.document, governing.record) == (document, record)
            assert trial_ceiling_for(hypothesis_id) == 150, "the copy keeps the ceiling of the document it copies"
            guard_family_may_register(hypothesis_id, governing.document, reads_validation=True)
        assert governing_paths("H1").document == DEFAULT_HYPOTHESIS_PATH
        for family in ("H2", "H3", "H4", "H5", "HY"):
            assert governing_paths(family).document == ROOT / "docs" / f"HYPOTHESIS_{family}.md"
            assert governing_paths(family).record == ROOT / "config" / f"preregistration_{family.lower()}.json"
        assert not HX_DOC.exists(), "nothing is written under docs/"


def _test_split_set() -> MarketDataSet:
    bars = {
        s: random_walk_bars(40, seed=i, start_ms=TEST_SPLIT_DAY, symbol=s, volume=Decimal("5000"))
        for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
    }
    return MarketDataSet.from_market_data(
        [market_of(b) for b in bars.values()], start_ms=TEST_SPLIT_DAY, end_ms=bars["AAAUSDT"][-1].close_time_ms
    )


class TestTheTestSplitUnlock:
    """``check_test_unlock``: only a frozen pre-registration unlocks. A file without a §8.1 block passed the
    Stage ≤ 4 rule until the user's "Yes, close it" of 2026-11-09; it is refused now, as a draft is."""

    def test_every_status(self, tmp_path: Path) -> None:
        documents = _documents(tmp_path)
        marker = tmp_path / "m.json"
        none, draft, double = documents["none"], documents["draft"], documents["double"]
        refusals = {
            none: f"the test split cannot be unlocked without the pre-registration document {none}",
            H5_DOC: (
                f"{H5_DOC} is CLOSED (its record decided): a closed pre-registration cannot unlock the test split "
                "(E-57)"
            ),
            draft: (
                f"{draft} is a draft (its §8.1 registered_utc is not set): an unfrozen pre-registration "
                "cannot unlock the test split (E-47; the freeze sets registered_utc and records the hash)"
            ),
            H2_DOC: (
                f"{H2_DOC} is a draft (its §8.1 registered_utc is not set): an unfrozen pre-registration cannot "
                "unlock the test split (E-47; the freeze sets registered_utc and records the hash)"
            ),
            double: (
                f"{double} has no §8.1 block and is not a pre-registration: only a frozen "
                "pre-registration can unlock the test split (E-61; a new family needs its own document, frozen: the "
                "freeze sets registered_utc and records the hash)"
            ),
        }
        assert {document_status(path) for path in refusals} == {
            STATUS_MISSING,
            STATUS_CLOSED,
            STATUS_DRAFT,
            STATUS_WITHDRAWN,
            STATUS_UNKNOWN,
        }
        for path, message in refusals.items():
            with pytest.raises(LockedTestSplitError) as refused:
                check_test_unlock(True, path, marker_path=marker, opening_token="x", hypothesis_id=UNDECIDED_ID)
            assert str(refused.value) == message, path
        for path in (DEFAULT_HYPOTHESIS_PATH, H3_DOC, H4_DOC):  # frozen, and decided: E-60's refusal, as it read
            with pytest.raises(LockedTestSplitError, match="it is decided FAIL .* never opens the test split"):
                check_test_unlock(True, path, marker_path=marker, opening_token="x")
        with pytest.raises(LockedTestSplitError, match="the test split is locked"):
            check_test_unlock(False, documents["frozen"], marker_path=marker)  # the flag is still asked for first
        assert not marker.exists()
        # frozen and undecided: the one status that unlocks, on a scratch marker. Moved at E-62: this call was given
        # no record and took the default, H1's, so the marker it wrote named H1 for a document of HX; a record of
        # another family is refused now (pinned first), and the status unlocks with the family's own record
        frozen = documents["frozen"]
        with pytest.raises(LockedTestSplitError, match="it is the record of family H1"):
            check_test_unlock(True, frozen, marker_path=marker, opening_token="x", hypothesis_id=UNDECIDED_ID)
        assert not marker.exists()
        check_test_unlock(
            True,
            frozen,
            record_path=undecided_record(frozen),
            marker_path=marker,
            opening_token="x",
            hypothesis_id=UNDECIDED_ID,
        )
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.opening_token == "x" and not OPENED_MARKER.exists()
        assert opening.hypothesis_id == UNDECIDED_ID

    def test_no_record_vouches_for_a_file_without_a_block(self, tmp_path: Path) -> None:
        """The refusal comes before the hash rule: a record of the file's own hash, which made it pass Stage 5 too,
        does not help, and neither does an id."""
        double = _documents(tmp_path)["double"]
        record = undecided_record(double)
        assert hypothesis_sha256(double) in record.read_text(encoding="utf-8")
        for require_hash in (False, True):
            for hypothesis_id in (None, UNDECIDED_ID, "HX-dev", "H6"):
                with pytest.raises(LockedTestSplitError, match="has no §8.1 block and is not a pre-registration"):
                    check_test_unlock(
                        True,
                        double,
                        require_hash=require_hash,
                        record_path=record,
                        marker_path=tmp_path / "m.json",
                        opening_token="x",
                        hypothesis_id=hypothesis_id,
                    )
        assert not (tmp_path / "m.json").exists() and not OPENED_MARKER.exists()

    def test_another_familys_document_does_not_unlock_under_an_id(self, tmp_path: Path) -> None:
        """With the id known (both harnesses give it), the document must be that family's own, as for a validation
        read; the refusal comes after the decided check and before the hash rule. The loader passes no id and binds
        by the document alone, as before: the CLI resolves that document from the id for it.

        Moved at E-62: the last lines pinned, as it stood, that the loader's unlock wrote a marker naming the family
        of the record it was given, its default, H1's, under a document of ``HX``. The marker names the family the
        document declares now, and a record of another family is refused before anything is written: the loader
        with its default record is refused (pinned), and with the family's own record it unlocks by the document
        alone, as before, and records ``HX``."""
        documents = _documents(tmp_path)
        frozen, nameless = documents["frozen"], documents["nameless"]
        marker = tmp_path / "m.json"
        for hypothesis_id, path, whose in (("H6", frozen, "family HX"), ("HY-dev", frozen, "family HX")):
            with pytest.raises(LockedTestSplitError) as refused:
                check_test_unlock(True, path, marker_path=marker, opening_token="x", hypothesis_id=hypothesis_id)
            family = hypothesis_id.split("-")[0]
            assert str(refused.value) == (
                f"the test split cannot be unlocked for family {family} with {path}: it declares {whose} and does "
                "not govern that family; only the family's own frozen pre-registration can unlock the test split "
                "(E-61)"
            )
        with pytest.raises(LockedTestSplitError, match="declares no family and does not govern that family"):
            check_test_unlock(True, nameless, marker_path=marker, opening_token="x", hypothesis_id=UNDECIDED_ID)
        # a decided id under the test family's document: the decision speaks first, as E-60 pinned it
        with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
            check_test_unlock(True, frozen, marker_path=marker, opening_token="x", hypothesis_id="H1-dev")
        # a matching record does not help a foreign document, and the refusal writes no marker
        record = undecided_record(frozen)
        with pytest.raises(LockedTestSplitError, match="does not govern that family"):
            check_test_unlock(
                True,
                frozen,
                require_hash=True,
                record_path=record,
                marker_path=marker,
                opening_token="x",
                hypothesis_id="H6",
            )
        assert not marker.exists()
        # without an id (the loader), the frozen document unlocks by itself, as before E-61; not on H1's record
        test = Splits.load().test
        store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=frozen)
        with pytest.raises(LockedTestSplitError, match="it is the record of family H1"):
            store.require_unlocked(test.start_ms, test.end_ms)
        assert read_test_split_opening() is None
        store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=frozen, preregistration_path=record)
        store.require_unlocked(test.start_ms, test.end_ms)
        opening = read_test_split_opening()
        assert (
            opening is not None
            and opening.hypothesis_id == UNDECIDED_ID
            and opening.document_sha256 == hypothesis_sha256(frozen)
        )
        assert not OPENED_MARKER.exists()

    def test_the_loader_and_both_harnesses_refuse_it(self, tmp_path: Path) -> None:
        """What a throwaway test showed before the change: a window inside the test split alone, under ``HX`` with
        ``unlock_test`` set and a one-line file as its document, ran, was registered and wrote the opening marker.
        It reads no validation data, so the family guard has nothing to say; the unlock refuses it now."""
        double = _documents(tmp_path / "documents")["double"]
        test = Splits.load().test
        store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=double)
        with pytest.raises(LockedTestSplitError, match="has no §8.1 block"):
            store.require_unlocked(test.start_ms, test.end_ms)
        frozen = _documents(tmp_path / "documents")["frozen"]
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        ds = _test_split_set()
        cases = (
            ("blockless", UNDECIDED_ID, double, "has no §8.1 block and is not a pre-registration"),
            ("foreign", "HY", frozen, "for family HY with .* declares family HX and does not govern that family"),
        )
        with TrialRegistry(tmp_path / "trials.db") as trials:
            for name, hypothesis_id, path, words in cases:
                single = Backtest(
                    dataclasses.replace(_single(bars, f"{name}-single", hypothesis_id), unlock_test=True),
                    synthetic_market(bars),
                    artifacts_dir=tmp_path / f"{name}-single",
                    registry=trials,
                    hypothesis_path=path,
                )
                spec = set_spec(
                    ds, registry_of(tmp_path, ds), trial_id=f"{name}-set", hypothesis_id=hypothesis_id, unlock_test=True
                )
                portfolio = PortfolioBacktest(
                    spec, ds, artifacts_dir=tmp_path / f"{name}-set", registry=trials, hypothesis_path=path
                )
                for bt in (single, portfolio):
                    assert not bt.reads_validation(), "the family guard admits it: no validation data is read"
                    guard_family_may_register(hypothesis_id, path, reads_validation=False)
                    with pytest.raises(LockedTestSplitError, match=words):
                        bt.run()
            assert trials.count_all(all_splits=True) == 0 and trials.trials(status="running") == []
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()
        assert not [path for path in tmp_path.iterdir() if path.name.endswith(("-single", "-set"))]

    def test_the_test_familys_frozen_document_still_opens_it_once(self, tmp_path: Path) -> None:
        """The other side: the same window under the frozen copy runs, is registered and records the single opening
        (on the scratch marker of ``tests/conftest.py``), as before."""
        document = _documents(tmp_path / "documents")["frozen"]
        record = undecided_record(document)
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            result = Backtest(
                dataclasses.replace(_single(bars, "frozen-single", UNDECIDED_ID), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
                preregistration_path=record,
            ).run()
            assert result.status == "completed" and trials.count(UNDECIDED_ID, all_splits=True) == 1
            assert trials.count_all() == 0, "a test-split window reads no validation data"
        opening = read_test_split_opening()
        assert (
            opening is not None and opening.opening_token == "frozen-single" and opening.hypothesis_id == UNDECIDED_ID
        )
        assert not OPENED_MARKER.exists()


class TestTheClosingRecordAndTheProtocol:
    """The dated E-61 block of docs/decisions/program_closure.md §9 and the rule's sentences in the protocol §5."""

    def test_the_e61_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-61 (2026-11-09).**"
        assert raw.count(marker) == 1 and raw.index("**E-60 (2026-11-09).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E61_SHA256
        assert raw.splitlines()[2].startswith("**Status: DECIDED (E-58, 2026-11-08).**")
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "A gap as old as E-47 is closed",
            "under no pre-registration and no ceiling, while a draft document refused the same read",
            "the orchestrator session found it while verifying E-60 and proposed this task",
            "**the user started it on 2026-11-09: closing the gap is their decision**",
            "**It was never used in the record.**",
            "holds 207 rows under the first five of those ids and no other",
            "**The rule.** A trial whose window reads the validation split is registered only under a frozen governing "
            "document",
            "raises `UnfrozenPreregistrationError`, as it does for a draft",
            "when the document has no §8.1 block, when it does not exist, and when it is frozen but declares another "
            "family than the id's",
            "is the limiting case of the draft refusal",
            "`python -m cts.backtest` exits 3",
            "The order is withdrawn, closed, not frozen, decided, another family's",
            "is this task's addition to the two its brief named",
            "**What it leaves open.** Train-only trials, under every status that admitted them",
            "No hash is asked of a validation read: the hash rule stays the test-split unlock's",
            "**Recorded, not fixed:** `check_test_unlock` still passes a document without a §8.1 block at Stage ≤ 4",
            "Closing that is a decision of the same kind as this one, and the user's.",
            "11 tests reached it through a harness with a validation read under no document, all under `HX`",
            "ten of them registering 39 such trials on throwaway registries",
            "Those 16 tests in 8 files",
            "**Nothing above this block changes.**",
            "a fresh registry counts 88 / 275",
        ):
            assert phrase in block, phrase

    def test_the_block_quotes_the_earlier_text_and_the_code_as_they_stand(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = raw.index("**E-61 (2026-11-09).**")
        above, block = " ".join(raw[:marker].split()), " ".join(raw[marker:].split())
        section_4 = above[above.index("## 4. What stays locked") : above.index("## 5. ")]
        e60_block = above[above.index("**E-60 (2026-11-09).**") :]
        for quoted, source in (
            ("exists **and is frozen**", section_4),
            ("run the mechanics under an undecided test family `HX`", e60_block),
        ):
            assert source.count(quoted) == 1 and f'"{quoted}"' in block, quoted
        # the sentence the rule generalises, from the guard's docstring, and the test the open item cites
        docstring = " ".join((guard_family_may_register.__doc__ or "").split())
        selection = "a validation read under an unfrozen pre-registration would be an unregistered selection"
        assert selection in docstring and f'"{selection}"' in block
        assert "are not restricted here" not in docstring, "the sentence the block quotes as the gap is gone"
        cited = "test_a_document_without_a_block_is_not_a_draft_and_h1_no_longer_unlocks"
        assert f"`tests/test_families.py::TestDraftLock::{cited}`" in block
        assert f"def {cited}(" in (ROOT / "tests" / "test_families.py").read_text(encoding="utf-8")

    def test_the_protocol_states_the_rule(self) -> None:
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        statuses = protocol[protocol.index("**The governing document of a family (task E-47;") :]
        statuses = statuses[: statuses.index("The parser (`cts/validation/hypothesis_doc.py`)")]
        for phrase in (
            "Since E-61 (2026-11-09) the draft is one case of a general rule",
            "is registered **only under a frozen governing document**",
            "A document without a §8.1 block (*unknown*), a family **without a document**",
            "a frozen document that declares another family than the id's",
            "a validation read under no pre-registration is the limiting case of one under an unfrozen "
            "pre-registration, not an exception to it",
            "Train-only trials are admitted under all of these as before",
        ):
            assert phrase in statuses, phrase
        assert "a frozen or unknown document and a family without one are not restricted here" not in protocol
        assert statuses.index("Since E-61 (2026-11-09)") < statuses.index("Since E-57 a document is *closed*")

    def test_no_command_the_readme_shows_runs_under_an_id_without_a_document(self) -> None:
        """Why the README has no E-61 sentence: every ``--hypothesis-id`` it shows names a family whose document
        exists (what those families refuse is E-57's and E-60's, and the README says so)."""
        ids = set(re.findall(r"--hypothesis-id ([A-Za-z0-9-]+)", README.read_text(encoding="utf-8")))
        assert ids == {"H3", "H3-dev", "H4", "H4-dev"}
        assert all(governing_paths(hypothesis_id).document.is_file() for hypothesis_id in ids)
        assert DEFAULT_HYPOTHESIS_PATH.is_file(), "the default id, H1"

    def test_the_test_split_paragraph_is_appended_and_the_e61_block_above_it_stays(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-61, the test-split unlock (2026-11-10).**"
        assert raw.count(marker) == 1 and raw.index("**E-61 (2026-11-09).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E61_UNLOCK_SHA256
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            'The item the block above records as "Recorded, not fixed" is closed, as one more commit of E-61',
            "The task session found it",
            '**"Yes, close it"** to the session\'s question on 2026-11-09',
            "the orchestrator session directed the fix on the texts' own wording",
            "The user reviews it with the PR.",
            "**The rule.** `check_test_unlock` refuses a document without a §8.1 block in a sentence of its own",
            "before the decided check and the hash rule",
            "a frozen document that declares another family than the id's is refused too, after the decided check",
            "The loader passes no id and is unchanged",
            "No hash is asked of a Stage ≤ 4 unlock: the hash rule stays Stage 5's",
            "the whole suite failed in four tests that unlocked with a block-less file or pinned that it did",
            "The second condition moved none.",
            "the program's marker never written",
            '"exists **and is frozen**" is now exact for a block-less file as well',
            "**Nothing above this block changes.** The E-61 block stays as written",
        ):
            assert phrase in block, phrase
        above = " ".join(raw[: raw.index(marker)].split())
        assert "**Recorded, not fixed:** `check_test_unlock` still passes a document without a §8.1 block" in above
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        for phrase in (
            "A draft also **cannot unlock the test split** (`check_test_unlock`), and since E-61 neither can a "
            "document without a §8.1 block, nor, under a hypothesis id, another family's document.",
            "a draft is refused, and since E-61 so is a file without a §8.1 block, which is no pre-registration at "
            "all; with the hypothesis id known, as both harnesses give it, the document must also declare that id's "
            "family",
        ):
            assert phrase in protocol, phrase
