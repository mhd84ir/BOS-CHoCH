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
"""

from __future__ import annotations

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
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    declared_family,
    document_status,
    family_decision,
    guard_family_may_register,
)
from cts.core.time import parse_utc
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import HypothesisDocumentError, load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, undecided_document
from tests.harness_helpers import make_spec, synthetic_market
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
VALIDATION_DAY = parse_utc("2024-06-01")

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
        change, not a silent one."""
        stub = tmp_path / "HYPOTHESIS_HX.md"
        stub.write_text(
            '### 8.1 x\n\n```yaml\nhypothesis_family: HX\nregistered_utc: "2026-11-09"\n```\n', encoding="utf-8"
        )
        assert document_status(stub) == STATUS_FROZEN and declared_family(stub) == UNDECIDED_ID
        with pytest.raises(HypothesisDocumentError):
            load_preregistered(stub)
        guard_family_may_register(UNDECIDED_ID, stub, reads_validation=True)
        assert trial_ceiling_for(UNDECIDED_ID, stub) is None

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
