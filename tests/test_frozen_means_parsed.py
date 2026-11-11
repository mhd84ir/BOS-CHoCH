"""E-62: frozen means parsed, and the single-opening marker names the family whose document unlocked (2026-11-10).

Two items the E-61 record pinned as open, both in the family guards of ``cts/backtest/splits.py``.

**Item 1.** ``document_status`` reads a document's text: *frozen* was a §8.1 ``registered_utc`` that is not a draft
marker, and nothing asked whether the block was a pre-registration. A block with a family and a date that the parser
refuses passed ``guard_family_may_register`` for a validation read with no ceiling, and passed ``check_test_unlock``
at Stage ≤ 4. Now both ask the parser last (``cts.validation.hypothesis_doc.preregistration_refusal``, handed down
to ``splits.py``, which stays below the parser): the block must parse, carry its ceiling, and be frozen and of the
family to the parser as it is to the text.

**Item 2.** The marker of the single opening named the family of the *record* the unlock was given, whose default is
H1's, so the loader could open the split under one family's document and record the opening under another. Now the
marker names the family the document declares, and a record of another family is refused before anything is written.

The tests pin what the parser refuses of a block that reads as frozen, the refusal at every entry point (the guard,
both harnesses before a row is registered, the CLI's exit code, the unlock with and without an id and with and
without the hash rule, the loader), the earlier refusals reading as they did and coming first, train-only unchanged,
the real documents and the test family's frozen copy behaving as before, the marker's family, the refused record, and
the bootstrap's 88 / 275. No market data is read: the bars are synthetic or the committed March 2025 fixtures, every
registry is a throwaway under ``tmp_path`` and every marker a scratch file.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import inspect
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.backtest import splits as splits_module
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_PREREGISTRATION_PATH,
    ROOT,
    STATUS_FROZEN,
    ClosedFamilyError,
    DecidedFamilyError,
    LockedTestSplitError,
    OpeningRecord,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    check_test_unlock,
    declared_family,
    document_status,
    guard_family_may_register,
    hypothesis_sha256,
    install_preregistration_check,
    parser_refusal,
    read_test_split_opening,
    record_test_split_opening,
)
from cts.core.time import parse_utc
from cts.data.loader import SilverStore
from cts.validation import hypothesis_doc
from cts.validation.hypothesis_doc import (
    HypothesisDocumentError,
    load_preregistered,
    preregistration_refusal,
    trial_ceiling_for,
)
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import (
    UNDECIDED_ID,
    govern_undecided_family,
    undecided_document,
    undecided_family,
    undecided_record,
)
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
H3_RECORD = ROOT / "config" / "preregistration_h3.json"
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
#: SHA-256 of the closing record up to its E-62 block: E-58's record with the blocks of E-57, E-59, E-60 and both of
#: E-61, as E-61 left them
CLOSURE_BEFORE_E62_SHA256 = "beb26dc5c3b6ba1519928e3e09032d9ed4ad54518e4de8b62b9a9a924e6c5b43"
VALIDATION_DAY = parse_utc("2024-06-01")
TEST_SPLIT_DAY = parse_utc("2025-06-01")
#: the committed marker's path; ``tests/conftest.py`` points the code's default at ``tmp_path`` for every test
OPENED_MARKER = ROOT / "config" / "test_split_opened.json"

#: what every refusal of a validation read under item 1 ends with
RULE = (
    "no validation-reading trial under a document that only reads as frozen (E-62); the family's document must "
    "parse as its pre-registration, frozen and with its trial ceiling; train-only windows are allowed"
)
#: what every refusal of the unlock under item 1 ends with
UNLOCK_RULE = "only a frozen pre-registration that parses can unlock the test split (E-62)"

_LAST_LINE = "test_split_rule: once_single_configuration_higher_validation_dsr\n"
#: A block that reads as frozen and of the test family, and that the parser does not accept: the one replacement
#: that makes it from the frozen copy of H1's document (``tests/decided_helpers.py``), what the parser says of it,
#: and what ``trial_ceiling_for`` did with it before E-62 and still does (``None``, an integer, or the error raised).
UNPARSED: dict[str, tuple[tuple[str, str], str, int | None | type[Exception]]] = {
    "a-key-missing": (("trial_budget:\n", "trial_budget_was:\n"), "8.1 block: 'trial_budget' must be a mapping", None),
    "a-wrong-type": (
        ("initial_equity_usd: 2000\n", 'initial_equity_usd: "2000"\n'),
        "8.1 block: 'initial_equity_usd' must be an integer",
        None,
    ),
    "invalid-yaml": ((_LAST_LINE, _LAST_LINE + "broken: [1, 2\n"), "invalid yaml in the 8.1 block: ", None),
    "no-ceiling": (
        ("  ceiling: 150\n", "  ceiling_was: 150\n"),
        "8.1 block: 'ceiling' must be an integer",
        HypothesisDocumentError,
    ),
    "a-draft-to-the-parser": (
        (_LAST_LINE, _LAST_LINE + 'registered_utc: "DRAFT"\n'),
        "8.1 block: 'registered_utc' is 'DRAFT' to the parser, a draft's",
        150,
    ),
    "another-family-to-the-parser": (
        (_LAST_LINE, _LAST_LINE + "hypothesis_family: HY\n"),
        "8.1 block: 'hypothesis_family' is 'HY' to the parser, not 'HX'",
        None,
    ),
    "a-decided-family-to-the-parser": (
        (_LAST_LINE, _LAST_LINE + "hypothesis_family: H3\n"),
        "8.1 block: 'hypothesis_family' is 'H3' to the parser, not 'HX'",
        None,
    ),
}
#: the two-line block of the E-61 record's open item: a family and a date, and nothing a pre-registration carries
STUB = '### 8.1 x\n\n```yaml\nhypothesis_family: HX\nregistered_utc: "2026-11-09"\n```\n'
STUB_REASON = "8.1 block: 'grid' must be a mapping"


def _unparsed(root: Path, case: str) -> tuple[Path, str]:
    """``(document, the parser's reason)`` of one case of :data:`UNPARSED`, or of the stub, under ``root``."""
    if case == "the-stub":
        root.mkdir(parents=True, exist_ok=True)
        stub = root / "HYPOTHESIS_HX.md"
        stub.write_text(STUB, encoding="utf-8")
        return stub, STUB_REASON
    replacement, reason, _ = UNPARSED[case]
    document = undecided_document(root, DEFAULT_HYPOTHESIS_PATH, replacement)
    if case == "invalid-yaml":  # the YAML error names the position; the whole reason is the parser's, on one line
        said = preregistration_refusal(document, UNDECIDED_ID)
        assert said is not None and said.startswith(reason) and "\n" not in said
        reason = said
    return document, reason


CASES = ["the-stub", *UNPARSED]


def _guard_message(document: Path, reason: str, *, trial_id: str = "t", hypothesis_id: str = UNDECIDED_ID) -> str:
    label = f"trial {trial_id!r} " if trial_id else ""
    return (
        f"{label}under family {hypothesis_id!r} reads the validation split but {document} reads as frozen and the "
        f"parser does not accept it as the pre-registration of family HX ({reason}): {RULE}"
    )


def _unlock_message(document: Path, reason: str) -> str:
    return (
        f"{document} reads as frozen and the parser does not accept it as the pre-registration of family HX "
        f"({reason}): {UNLOCK_RULE}"
    )


class TestTheParsersWord:
    """``cts.validation.hypothesis_doc.preregistration_refusal`` and how ``splits.py`` comes to ask it."""

    @pytest.mark.parametrize("case", CASES)
    def test_what_the_parser_refuses_of_a_block_that_reads_as_frozen(self, tmp_path: Path, case: str) -> None:
        """The measure, case by case: frozen and of the test family to the text; refused by the parser, for the
        reason the refusals quote; and what the ceiling made of it before E-62, which is unchanged."""
        document, reason = _unparsed(tmp_path, case)
        assert document_status(document) == STATUS_FROZEN and declared_family(document) == UNDECIDED_ID
        assert preregistration_refusal(document, UNDECIDED_ID) == reason == parser_refusal(document, UNDECIDED_ID)
        ceiling = None if case == "the-stub" else UNPARSED[case][2]
        if isinstance(ceiling, type):
            with pytest.raises(ceiling, match="'ceiling' must be an integer"):
                trial_ceiling_for(UNDECIDED_ID, document)
            assert load_preregistered(document).hypothesis_family == UNDECIDED_ID, "the block itself parses"
        else:
            assert trial_ceiling_for(UNDECIDED_ID, document) == ceiling
        if ceiling == 150:  # the one case with a ceiling: the text and the parser disagree on the freeze alone
            assert not load_preregistered(document).is_frozen

    def test_a_key_written_twice_is_one_thing_to_the_text_and_another_to_the_parser(self, tmp_path: Path) -> None:
        """Why the parser is asked for the freeze and the family too: the text reader takes the first
        ``registered_utc`` and the first ``hypothesis_family`` of the block, YAML the last."""
        draft, _ = _unparsed(tmp_path / "draft", "a-draft-to-the-parser")
        assert document_status(draft) == STATUS_FROZEN and load_preregistered(draft).registered_utc == "DRAFT"
        decided, _ = _unparsed(tmp_path / "decided", "a-decided-family-to-the-parser")
        assert declared_family(decided) == UNDECIDED_ID and load_preregistered(decided).hypothesis_family == "H3"
        # the decision of H3 is read from the text's family, which says HX: until E-62 this block registered a
        # validation read under HX with H3's keys and no ceiling
        assert splits_module.family_decision(UNDECIDED_ID, decided) is None

    def test_the_real_documents_and_the_frozen_copy_are_accepted(self, tmp_path: Path) -> None:
        for family, path in (("H1", DEFAULT_HYPOTHESIS_PATH), ("H3", H3_DOC), ("H4", H4_DOC)):
            assert preregistration_refusal(path, family) is None is parser_refusal(path, family), family
            assert document_status(path) == STATUS_FROZEN and declared_family(path) == family
        frozen = undecided_document(tmp_path)
        assert preregistration_refusal(frozen, UNDECIDED_ID) is None
        assert preregistration_refusal(frozen, "HY") == "8.1 block: 'hypothesis_family' is 'HX' to the parser, not 'HY'"
        # H2 (withdrawn) and H5 (closed before its freeze) are refused by their status long before the parser is
        # asked; to the parser both are drafts, which is what their blocks say
        for family, path in (("H2", H2_DOC), ("H5", H5_DOC)):
            said = preregistration_refusal(path, family)
            assert said is not None and said.endswith("to the parser, a draft's"), family
        assert parser_refusal(frozen, None) == "its §8.1 block declares no hypothesis_family"

    def test_the_check_is_handed_down_and_splits_imports_nothing_from_above(self) -> None:
        """``splits.py`` stays below the parser: no import of it or of YAML, at the top or inside a function. The
        parser installs its check when it is imported, and every module whose path reaches the guard or the unlock
        imports the parser (the loader for this alone)."""
        assert splits_module._PREREGISTRATION_CHECK is hypothesis_doc.preregistration_refusal
        tree = ast.parse(Path(splits_module.__file__).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        assert {name for name in imported if name.startswith("cts")} == {"cts.core.time"}
        assert "yaml" not in imported and "importlib" not in imported and "__import__" not in ast.dump(tree)
        alone = (
            "import sys; from cts.backtest import splits; "
            "assert splits._PREREGISTRATION_CHECK is None; "
            "assert 'cts.validation.hypothesis_doc' not in sys.modules and 'yaml' not in sys.modules"
        )
        installed = (
            "import importlib, sys; importlib.import_module(sys.argv[1]); from cts.backtest import splits; "
            "from cts.validation import hypothesis_doc; "
            "assert splits._PREREGISTRATION_CHECK is hypothesis_doc.preregistration_refusal"
        )
        commands = [[alone]] + [
            [installed, module]
            for module in ("cts.data.loader", "cts.backtest.harness", "cts.backtest.portfolio", "cts.backtest.__main__")
        ]
        for command in commands:
            done = subprocess.run(
                [sys.executable, "-c", *command], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False
            )
            assert done.returncode == 0, (command[1:], done.stderr)

    def test_without_a_parser_nothing_is_admitted(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A process that never imported the parser has no check installed: the frozen copy, which is admitted
        everywhere else, is then refused its validation read and its unlock. Train-only is not asked."""
        document, record = undecided_family(tmp_path)
        monkeypatch.setattr(splits_module, "_PREREGISTRATION_CHECK", None)
        reason = (
            "no parser has read it: cts.validation.hypothesis_doc, which installs the parser's check on import, was "
            "not imported in this process"
        )
        assert parser_refusal(document, UNDECIDED_ID) == reason
        with pytest.raises(UnfrozenPreregistrationError) as refused:
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True, trial_id="t")
        assert str(refused.value) == _guard_message(document, reason)
        guard_family_may_register(UNDECIDED_ID, document, reads_validation=False)
        with pytest.raises(LockedTestSplitError) as locked:
            check_test_unlock(True, document, record_path=record, marker_path=tmp_path / "m.json", opening_token="x")
        assert str(locked.value) == _unlock_message(document, reason)
        assert not (tmp_path / "m.json").exists()

    def test_no_other_check_can_take_the_parsers_place(self, tmp_path: Path) -> None:
        def lenient(path: Path, family: str) -> str | None:
            return None

        with pytest.raises(RuntimeError, match="already installed .*preregistration_refusal.* cannot replace it"):
            install_preregistration_check(lenient)
        install_preregistration_check(hypothesis_doc.preregistration_refusal)  # the same check again: accepted
        assert splits_module._PREREGISTRATION_CHECK is hypothesis_doc.preregistration_refusal
        stub, _ = _unparsed(tmp_path, "the-stub")
        with pytest.raises(UnfrozenPreregistrationError):
            guard_family_may_register(UNDECIDED_ID, stub, reads_validation=True)


class TestTheGuard:
    """``guard_family_may_register``: a validation read under a document the parser accepts, or not at all."""

    @pytest.mark.parametrize("case", CASES)
    def test_a_block_the_parser_refuses_admits_no_validation_read(self, tmp_path: Path, case: str) -> None:
        document, reason = _unparsed(tmp_path, case)
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            with pytest.raises(UnfrozenPreregistrationError) as refused:
                guard_family_may_register(hypothesis_id, document, reads_validation=True, trial_id="t")
            assert str(refused.value) == _guard_message(document, reason, hypothesis_id=hypothesis_id)
            assert isinstance(refused.value, PermissionError), "one family of refusals"
            guard_family_may_register(hypothesis_id, document, reads_validation=False, trial_id="t")  # train-only
        with pytest.raises(UnfrozenPreregistrationError) as unlabelled:
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True)
        assert str(unlabelled.value) == _guard_message(document, reason, trial_id="")

    def test_every_earlier_refusal_comes_first_and_reads_as_it_did(self, tmp_path: Path) -> None:
        """The order is withdrawn, closed, not frozen, decided, another family's, and only then the parser: a block
        that no parser accepts is still refused for its status, its decision or its family, in the words those
        refusals had."""

        def block(name: str, *lines: str, head: str = "") -> Path:
            path = tmp_path / f"{name}.md"
            path.write_text(f"{head}### 8.1 x\n\n```yaml\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
            assert preregistration_refusal(path, UNDECIDED_ID) is not None, name
            return path

        date = 'registered_utc: "2026-11-09"'
        withdrawn = block("withdrawn", "hypothesis_family: HX", date, "status: WITHDRAWN")
        closed = block("closed", "hypothesis_family: HX", date, head="**Status: CLOSED BEFORE THE FREEZE**\n\n")
        draft = block("draft", "hypothesis_family: HX", 'registered_utc: "DRAFT"')
        decided = block("decided", "hypothesis_family: H3", date)
        nameless = block("nameless", date)
        stub = block("stub", "hypothesis_family: HX", date)
        for reads_validation in (True, False):
            with pytest.raises(WithdrawnFamilyError, match="is WITHDRAWN and governs nothing"):
                guard_family_may_register(UNDECIDED_ID, withdrawn, reads_validation=reads_validation)
            with pytest.raises(ClosedFamilyError, match="is CLOSED .* and governs no new trial"):
                guard_family_may_register(UNDECIDED_ID, closed, reads_validation=reads_validation)
        with pytest.raises(UnfrozenPreregistrationError) as refused:
            guard_family_may_register(UNDECIDED_ID, draft, reads_validation=True, trial_id="t")
        assert str(refused.value) == (
            f"trial 't' under family 'HX' reads the validation split but {draft} is a DRAFT (its §8.1 registered_utc "
            "is not set): no validation-reading trial before the freeze (the freeze sets registered_utc, records the "
            "hash in the family's preregistration record and tags the commit); train-only windows are allowed"
        )
        e61 = (
            "no validation-reading trial without a frozen governing document (E-61); a new family needs its own "
            "document, frozen (the freeze sets registered_utc, records the hash in the family's preregistration "
            "record and tags the commit); train-only windows are allowed"
        )
        for path, found in (
            (tmp_path / "double.md", f"{tmp_path / 'double.md'} has no §8.1 block and is not a pre-registration"),
            (tmp_path / "none.md", f"its governing document {tmp_path / 'none.md'} does not exist"),
            (nameless, f"{nameless} declares no family and does not govern HX"),
        ):
            if path.name == "double.md":
                path.write_text("# test double\n", encoding="utf-8")
            with pytest.raises(UnfrozenPreregistrationError) as refused:
                guard_family_may_register(UNDECIDED_ID, path, reads_validation=True, trial_id="t")
            assert str(refused.value) == f"trial 't' under family 'HX' reads the validation split but {found}: {e61}"
        with pytest.raises(UnfrozenPreregistrationError) as foreign:
            guard_family_may_register("HY", stub, reads_validation=True, trial_id="t")
        assert str(foreign.value) == (
            f"trial 't' under family 'HY' reads the validation split but {stub} declares family HX and does not "
            f"govern HY: {e61}"
        )
        with pytest.raises(DecidedFamilyError, match="is the document of family H3, decided FAIL"):
            guard_family_may_register(UNDECIDED_ID, decided, reads_validation=True)
        with pytest.raises(DecidedFamilyError, match="under family 'H3-dev' is refused: family H3 is decided FAIL"):
            guard_family_may_register("H3-dev", stub, reads_validation=True)
        # and last, the parser: the same two lines under the id they name
        with pytest.raises(UnfrozenPreregistrationError) as last:
            guard_family_may_register(UNDECIDED_ID, stub, reads_validation=True, trial_id="t")
        assert str(last.value) == _guard_message(stub, STUB_REASON)

    def test_the_decided_documents_and_the_frozen_copy_behave_as_before(self, tmp_path: Path) -> None:
        for hypothesis_id, path in (("H1", DEFAULT_HYPOTHESIS_PATH), ("H3-dev", H3_DOC), ("H4", H4_DOC)):
            with pytest.raises(DecidedFamilyError, match="decided FAIL"):
                guard_family_may_register(hypothesis_id, path, reads_validation=True)
            guard_family_may_register(hypothesis_id, path, reads_validation=False)
        frozen = undecided_document(tmp_path)
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            guard_family_may_register(hypothesis_id, frozen, reads_validation=True)
            guard_family_may_register(hypothesis_id, frozen, reads_validation=False)
            assert trial_ceiling_for(hypothesis_id, frozen) == 150, "the document that admits the read ceilings it"

    def test_the_guard_has_no_new_switch(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        assert list(inspect.signature(guard_family_may_register).parameters) == [
            "hypothesis_id",
            "hypothesis_path",
            "reads_validation",
            "trial_id",
        ]
        assert "parse" not in " ".join(inspect.signature(check_test_unlock).parameters)
        for name in ("CTS_SKIP_PARSER", "CTS_UNPARSED", "CTS_ALLOW_UNPARSED"):
            monkeypatch.setenv(name, "1")
        stub, _ = _unparsed(tmp_path, "the-stub")
        with pytest.raises(UnfrozenPreregistrationError):
            guard_family_may_register(UNDECIDED_ID, stub, reads_validation=True)


def _single(bars: list, trial_id: str, hypothesis_id: str = UNDECIDED_ID):  # type: ignore[no-untyped-def,type-arg]
    return make_spec(bars, strategy="flat", variant="default", trial_id=trial_id, hypothesis_id=hypothesis_id)


class TestBothHarnesses:
    """The refusal comes before registration: the registry holds what it held, and nothing is written."""

    @pytest.mark.parametrize("case", CASES)
    def test_a_validation_read_is_refused_before_a_row_is_registered(self, tmp_path: Path, case: str) -> None:
        document, reason = _unparsed(tmp_path / "document", case)
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        ds = validation_set()
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)
            single = Backtest(
                _single(bars, "unparsed-single"),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
            )
            assert single.reads_validation()
            with pytest.raises(UnfrozenPreregistrationError) as refused:
                single.run()
            assert str(refused.value) == _guard_message(document, reason, trial_id="unparsed-single")
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="unparsed-set", hypothesis_id="HX-dev")
            portfolio = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=document
            )
            assert portfolio.reads_validation()
            with pytest.raises(UnfrozenPreregistrationError) as refused:
                portfolio.run()
            assert str(refused.value) == _guard_message(
                document, reason, trial_id="unparsed-set", hypothesis_id="HX-dev"
            )
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275), "nothing was registered"
            assert trials.get("unparsed-single") is None and trials.get("unparsed-set") is None
            assert trials.count(UNDECIDED_ID, all_splits=True) == 0 and trials.trials(status="running") == []
        assert not (tmp_path / "single").exists() and not (tmp_path / "set").exists()

    @pytest.mark.parametrize("case", CASES)
    def test_a_train_only_trial_does_what_it_did(self, tmp_path: Path, case: str) -> None:
        """Train-only is not asked the parser's question. Under each of these blocks it registers and runs as it
        did, with one exception that is as old as the ceiling: a block whose ``trial_budget`` has no integer
        ``ceiling`` fails when the harness reads the ceiling, before a row is registered, train-only too. E-62
        leaves that as it found it."""
        document, _ = _unparsed(tmp_path / "document", case)
        bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))  # train-dated
        ds = train_set()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            single = Backtest(
                _single(bars, "train-single"),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
            )
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="train-set", hypothesis_id=UNDECIDED_ID)
            portfolio = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=document
            )
            assert not single.reads_validation() and not portfolio.reads_validation()
            if case == "no-ceiling":
                for bt in (single, portfolio):
                    with pytest.raises(HypothesisDocumentError, match="'ceiling' must be an integer"):
                        bt.run()
                assert trials.count(UNDECIDED_ID, all_splits=True) == 0
                return
            assert single.run().status == portfolio.run().status == "completed"
            assert trials.count(UNDECIDED_ID) == 0 and trials.count(UNDECIDED_ID, all_splits=True) == 2
            assert trials.count_all() == 0, "train-only trials never enter rule R1's count"

    def test_the_frozen_copy_admits_the_read_and_counts_it(self, tmp_path: Path) -> None:
        document = undecided_document(tmp_path / "document")
        bars = random_walk_bars(30, seed=2, start_ms=VALIDATION_DAY, volume=Decimal("5000"))
        ds = validation_set()
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            single = Backtest(
                _single(bars, "parsed-single"),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
            )
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="parsed-set", hypothesis_id="HX-dev")
            portfolio = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "set", registry=trials, hypothesis_path=document
            )
            assert single.run().status == portfolio.run().status == "completed"
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88 + 2, 275 + 2)


@pytest.fixture(scope="module")
def offline_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """March 2025 of the committed Vision fixtures: one month inside the validation split, read offline."""
    return _offline_store(tmp_path_factory.mktemp("unparsed"))


class TestTheCli:
    """``python -m cts.backtest``: exit code 3 and ``refused:``, as for the other family refusals."""

    @pytest.mark.parametrize("case", ["a-key-missing", "no-ceiling", "a-decided-family-to-the-parser"])
    def test_a_family_whose_document_does_not_parse_exits_3_on_a_validation_window(
        self,
        offline_data: Path,
        tmp_path: Path,
        tmp_path_factory: pytest.TempPathFactory,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        case: str,
    ) -> None:
        """The family map resolves ``HX`` to a block that reads as frozen and does not parse, as if such a file had
        been written under ``docs/``: the command that ran under the frozen copy is refused before a row."""
        replacement, reason, _ = UNPARSED[case]
        document, _ = govern_undecided_family(
            monkeypatch, tmp_path_factory.mktemp("hx_unparsed"), DEFAULT_HYPOTHESIS_PATH, replacement
        )
        args = ["--strategy", "flat", "--trial-id", "cli-unparsed", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--hypothesis-id", UNDECIDED_ID]) == 3
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == f"refused: {_guard_message(document, reason, trial_id='cli-unparsed')}\n"
        assert not (tmp_path / "runs").exists()
        with TrialRegistry(tmp_path / "trials.db") as registry:  # bootstrapped before the refusal, nothing added
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            assert registry.get("cli-unparsed") is None and registry.trials(status="running") == []

    @pytest.mark.usefixtures("hx_governed")
    def test_the_same_command_runs_under_the_frozen_copy(self, offline_data: Path, tmp_path: Path) -> None:
        args = ["--strategy", "flat", "--trial-id", "cli-parsed", *_month_args(offline_data, tmp_path)]
        assert cli.main([*args, "--hypothesis-id", UNDECIDED_ID, "--quiet"]) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("cli-parsed")
            assert row is not None and row.reads_validation and registry.count_all() == 88 + 1


def _test_split_set() -> MarketDataSet:
    bars = {
        s: random_walk_bars(40, seed=i, start_ms=TEST_SPLIT_DAY, symbol=s, volume=Decimal("5000"))
        for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
    }
    return MarketDataSet.from_market_data(
        [market_of(b) for b in bars.values()], start_ms=TEST_SPLIT_DAY, end_ms=bars["AAAUSDT"][-1].close_time_ms
    )


class TestTheUnlock:
    """``check_test_unlock``: only a pre-registration the parser accepts unlocks, at either stage."""

    @pytest.mark.parametrize("case", CASES)
    def test_a_block_the_parser_refuses_unlocks_nothing(self, tmp_path: Path, case: str) -> None:
        """With and without an id, with and without the hash rule, and with a record of the file's own hash beside
        it, which made it pass Stage 5 as well: the refusal comes before the hash rule and no marker is written."""
        document, reason = _unparsed(tmp_path / "document", case)
        record = undecided_record(document)
        assert hypothesis_sha256(document) in record.read_text(encoding="utf-8")
        marker = tmp_path / "m.json"
        for require_hash in (False, True):
            for hypothesis_id in (None, UNDECIDED_ID, "HX-dev"):
                for record_path in (record, tmp_path / "no-record.json"):
                    with pytest.raises(LockedTestSplitError) as refused:
                        check_test_unlock(
                            True,
                            document,
                            require_hash=require_hash,
                            record_path=record_path,
                            marker_path=marker,
                            opening_token="x",
                            hypothesis_id=hypothesis_id,
                        )
                    assert str(refused.value) == _unlock_message(document, reason), (require_hash, hypothesis_id)
        with pytest.raises(LockedTestSplitError, match="reads as frozen and the parser does not accept it"):
            check_test_unlock(True, document, record_path=record, marker_path=marker, write_marker=False)
        assert not marker.exists() and read_test_split_opening() is None and not OPENED_MARKER.exists()

    def test_every_earlier_refusal_comes_first_and_reads_as_it_did(self, tmp_path: Path) -> None:
        marker = tmp_path / "m.json"
        date = 'registered_utc: "2026-11-09"'

        def block(name: str, *lines: str, head: str = "") -> Path:
            path = tmp_path / f"{name}.md"
            path.write_text(f"{head}### 8.1 x\n\n```yaml\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
            return path

        none = tmp_path / "none.md"
        double = block("double")
        double.write_text("# test double\n", encoding="utf-8")
        closed = block("closed", "hypothesis_family: HX", date, head="**Status: CLOSED BEFORE THE FREEZE**\n\n")
        draft = block("draft", "hypothesis_family: HX", 'registered_utc: "DRAFT"')
        decided = block("decided", "hypothesis_family: H3", date)
        stub = block("stub", "hypothesis_family: HX", date)
        nameless = block("nameless", date)
        refusals: list[tuple[Path, str | None, str]] = [
            (none, None, f"the test split cannot be unlocked without the pre-registration document {none}"),
            (
                closed,
                None,
                f"{closed} is CLOSED (its record decided): a closed pre-registration cannot unlock the test split "
                "(E-57)",
            ),
            (
                draft,
                None,
                f"{draft} is a draft (its §8.1 registered_utc is not set): an unfrozen pre-registration cannot "
                "unlock the test split (E-47; the freeze sets registered_utc and records the hash)",
            ),
            (
                double,
                None,
                f"{double} has no §8.1 block and is not a pre-registration: only a frozen pre-registration can "
                "unlock the test split (E-61; a new family needs its own document, frozen: the freeze sets "
                "registered_utc and records the hash)",
            ),
            (
                decided,
                None,
                f"the test split cannot be unlocked for family H3 ({decided}): it is decided FAIL (2026-11-03; its "
                "record: docs/decisions/gate_c_h3.md), and a family that passed no validation never opens the test "
                "split (E-60; docs/decisions/program_closure.md §4)",
            ),
            (
                stub,
                "HY",
                f"the test split cannot be unlocked for family HY with {stub}: it declares family HX and does not "
                "govern that family; only the family's own frozen pre-registration can unlock the test split (E-61)",
            ),
            (
                nameless,
                UNDECIDED_ID,
                f"the test split cannot be unlocked for family HX with {nameless}: it declares no family and does "
                "not govern that family; only the family's own frozen pre-registration can unlock the test split "
                "(E-61)",
            ),
            # and last, the parser
            (stub, UNDECIDED_ID, _unlock_message(stub, STUB_REASON)),
            (stub, None, _unlock_message(stub, STUB_REASON)),
            # without an id (the loader) a frozen block that declares no family passed until E-62
            (
                nameless,
                None,
                f"{nameless} reads as frozen and the parser does not accept it as the pre-registration of a family "
                f"(its §8.1 block declares no hypothesis_family): {UNLOCK_RULE}",
            ),
        ]
        for path, hypothesis_id, message in refusals:
            for require_hash in (False, True):
                with pytest.raises(LockedTestSplitError) as refused:
                    check_test_unlock(
                        True,
                        path,
                        require_hash=require_hash,
                        marker_path=marker,
                        opening_token="x",
                        hypothesis_id=hypothesis_id,
                    )
                assert str(refused.value) == message, (path.name, hypothesis_id)
        with pytest.raises(LockedTestSplitError, match="the test split is locked"):
            check_test_unlock(False, stub, marker_path=marker)  # the flag is still asked for first
        for path in (DEFAULT_HYPOTHESIS_PATH, H3_DOC, H4_DOC):  # the real, decided documents: E-60's refusal
            with pytest.raises(LockedTestSplitError, match="it is decided FAIL .* never opens the test split"):
                check_test_unlock(True, path, marker_path=marker, opening_token="x")
        assert not marker.exists() and not OPENED_MARKER.exists()

    def test_the_loader_and_both_harnesses_refuse_it(self, tmp_path: Path) -> None:
        """A window inside the test split alone reads no validation data, so the family guard has nothing to say;
        until E-62 it ran under the two-line block, was registered and wrote the opening marker."""
        stub, reason = _unparsed(tmp_path / "document", "the-stub")
        record = undecided_record(stub)
        test = Splits.load().test
        for stage5 in (False, True):
            store = SilverStore(
                tmp_path / "data",
                unlock_test=True,
                hypothesis_path=stub,
                preregistration_path=record,
                require_hypothesis_hash=stage5,
            )
            with pytest.raises(LockedTestSplitError) as refused:
                store.require_unlocked(test.start_ms, test.end_ms)
            assert str(refused.value) == _unlock_message(stub, reason)
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        ds = _test_split_set()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            single = Backtest(
                dataclasses.replace(_single(bars, "stub-single"), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "stub-single",
                registry=trials,
                hypothesis_path=stub,
                preregistration_path=record,
            )
            spec = set_spec(
                ds, registry_of(tmp_path, ds), trial_id="stub-set", hypothesis_id="HX-dev", unlock_test=True
            )
            portfolio = PortfolioBacktest(
                spec,
                ds,
                artifacts_dir=tmp_path / "stub-set",
                registry=trials,
                hypothesis_path=stub,
                preregistration_path=record,
            )
            for bt in (single, portfolio):
                assert not bt.reads_validation(), "the family guard admits it: no validation data is read"
                with pytest.raises(LockedTestSplitError) as refused:
                    bt.run()
                assert str(refused.value) == _unlock_message(stub, reason)
            assert trials.count_all(all_splits=True) == 0 and trials.trials(status="running") == []
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()
        assert not (tmp_path / "stub-single").exists() and not (tmp_path / "stub-set").exists()

    def test_the_frozen_copy_still_opens_it_once(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "document")
        marker = tmp_path / "m.json"
        for hypothesis_id in (None, UNDECIDED_ID):
            for require_hash in (False, True):
                check_test_unlock(
                    True,
                    document,
                    require_hash=require_hash,
                    record_path=record,
                    marker_path=marker,
                    opening_token="x",
                    hypothesis_id=hypothesis_id,
                    write_marker=False,
                )
        assert not marker.exists()
        check_test_unlock(True, document, require_hash=True, record_path=record, marker_path=marker, opening_token="x")
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.opening_token == "x" and opening.hypothesis_id == UNDECIDED_ID
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token="y")
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            result = Backtest(
                dataclasses.replace(_single(bars, "frozen-single"), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                hypothesis_path=document,
                preregistration_path=record,
            ).run()
            assert result.status == "completed" and trials.count(UNDECIDED_ID, all_splits=True) == 1
        opening = read_test_split_opening()
        assert opening is not None and opening.opening_token == "frozen-single"
        assert opening.hypothesis_id == UNDECIDED_ID and not OPENED_MARKER.exists()


def _record(path: Path, family: str | None, sha256: str | None) -> Path:
    payload = {key: value for key, value in (("hypothesis_family", family), ("sha256", sha256)) if value is not None}
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    return path


def _mismatch_message(document: Path, record: Path, family: str) -> str:
    return (
        f"the test split cannot be unlocked for family HX ({document}) with the pre-registration record {record}: "
        f"it is the record of family {family}, and the single opening is recorded under the family whose document "
        "unlocks, with that family's own record (E-62)"
    )


class TestTheMarker:
    """Item 2: the one file that is written once names the family whose document unlocked, and a record of
    another family is refused before anything is written."""

    def test_the_marker_names_the_family_the_document_declares(self, tmp_path: Path) -> None:
        """Whatever the record says or does not say: its own record, no record at all, a record that names no
        family. Until E-62 the last two wrote ``unknown``.

        Moved at E-69: this pinned that the last two, no record and a record that names no family, still opened the
        split at Stage ≤ 4 and wrote a marker naming the document's family, with no record hash or the nameless
        record's. Since E-69 the unlock needs the family's own record, so both are refused before anything is
        written (``tests/test_unlock_needs_the_familys_record.py``); the marker still names the family the document
        declares, now with its own record's hash, and the two others are pinned refused here, with no marker."""
        document, record = undecided_family(tmp_path / "document")
        sha = hypothesis_sha256(document)
        nameless = _record(tmp_path / "nameless.json", None, "a" * 64)
        for hypothesis_id in (None, UNDECIDED_ID, "HX-dev"):
            marker = tmp_path / f"own-{hypothesis_id}.json"
            check_test_unlock(
                True,
                document,
                record_path=record,
                marker_path=marker,
                opening_token="x",
                hypothesis_id=hypothesis_id,
            )
            opening = read_test_split_opening(marker)
            assert opening is not None and opening.hypothesis_id == UNDECIDED_ID, hypothesis_id
            assert opening.document_sha256 == sha and opening.record_sha256 == sha
            assert opening.document == str(document) and opening.opening_token == "x"
        for name, record_path, problem in (
            ("none", tmp_path / "no-record.json", "does not exist"),
            ("nameless", nameless, "names no family (its hypothesis_family is missing or empty)"),
        ):
            for hypothesis_id in (None, UNDECIDED_ID, "HX-dev"):
                marker = tmp_path / f"{name}-{hypothesis_id}.json"
                with pytest.raises(LockedTestSplitError) as refused:
                    check_test_unlock(
                        True,
                        document,
                        record_path=record_path,
                        marker_path=marker,
                        opening_token="x",
                        hypothesis_id=hypothesis_id,
                    )
                assert str(refused.value) == (
                    f"the test split cannot be unlocked for family HX ({document}) with the pre-registration record "
                    f"{record_path}: it {problem}, and the single opening is recorded under the family whose document "
                    "unlocks, with that family's own record (E-69)"
                ), (name, hypothesis_id)
                assert not marker.exists(), (name, hypothesis_id)

    def test_the_loader_records_the_documents_family(self, tmp_path: Path) -> None:
        """The loader passes no id. With the family's own record it opens the split and the marker says ``HX``;
        with its default record, H1's, it wrote a marker that said ``H1`` until E-62 and is refused now."""
        document, record = undecided_family(tmp_path / "document")
        test = Splits.load().test
        default = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=document)
        assert default.preregistration_path == DEFAULT_PREREGISTRATION_PATH
        with pytest.raises(LockedTestSplitError) as refused:
            default.require_unlocked(test.start_ms, test.end_ms)
        assert str(refused.value) == _mismatch_message(document, DEFAULT_PREREGISTRATION_PATH, "H1")
        assert read_test_split_opening() is None
        store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=document, preregistration_path=record)
        store.require_unlocked(test.start_ms, test.end_ms)
        opening = read_test_split_opening()
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID
        assert opening.document_sha256 == hypothesis_sha256(document) == opening.record_sha256
        assert not OPENED_MARKER.exists()

    def test_a_record_of_another_family_is_refused_and_nothing_is_written(self, tmp_path: Path) -> None:
        """With and without an id, at both stages. A record that names another family and carries this document's
        hash passed Stage 5 and wrote a marker naming that family; the refusal comes before the hash rule."""
        document = undecided_document(tmp_path / "document")
        sha = hypothesis_sha256(document)
        marker = tmp_path / "m.json"
        vouching = _record(tmp_path / "vouching.json", "H1", sha)
        other = _record(tmp_path / "other.json", "HY", sha)
        for record_path, family in (
            (DEFAULT_PREREGISTRATION_PATH, "H1"),
            (H3_RECORD, "H3"),
            (vouching, "H1"),
            (other, "HY"),
        ):
            for require_hash in (False, True):
                for hypothesis_id in (None, UNDECIDED_ID, "HX-dev"):
                    for write_marker in (True, False):
                        with pytest.raises(LockedTestSplitError) as refused:
                            check_test_unlock(
                                True,
                                document,
                                require_hash=require_hash,
                                record_path=record_path,
                                marker_path=marker,
                                opening_token="x",
                                hypothesis_id=hypothesis_id,
                                write_marker=write_marker,
                            )
                        assert str(refused.value) == _mismatch_message(document, record_path, family)
        assert not marker.exists() and read_test_split_opening() is None and not OPENED_MARKER.exists()
        # the family is compared as it is written: no case folding, as for the id's family
        with pytest.raises(LockedTestSplitError, match="it is the record of family hx"):
            check_test_unlock(
                True, document, record_path=_record(tmp_path / "lower.json", "hx", sha), marker_path=marker
            )
        assert not marker.exists()

    def test_both_harnesses_refuse_it_before_a_row_is_registered(self, tmp_path: Path) -> None:
        document = undecided_document(tmp_path / "document")
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        ds = _test_split_set()
        governing = {"hypothesis_path": document, "preregistration_path": DEFAULT_PREREGISTRATION_PATH}
        with TrialRegistry(tmp_path / "trials.db") as trials:
            single = Backtest(
                dataclasses.replace(_single(bars, "foreign-record-single"), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                **governing,
            )
            spec = set_spec(
                ds, registry_of(tmp_path, ds), trial_id="foreign-record-set", hypothesis_id="HX-dev", unlock_test=True
            )
            portfolio = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials, **governing)
            for bt in (single, portfolio):
                with pytest.raises(LockedTestSplitError) as refused:
                    bt.run()
                assert str(refused.value) == _mismatch_message(document, DEFAULT_PREREGISTRATION_PATH, "H1")
            assert trials.count_all(all_splits=True) == 0 and trials.trials(status="running") == []
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()
        assert not (tmp_path / "single").exists() and not (tmp_path / "set").exists()

    def test_the_second_opening_is_still_refused_and_the_format_is_unchanged(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "document")
        marker = tmp_path / "m.json"
        check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token="first")
        opening = read_test_split_opening(marker)
        assert opening is not None
        payload = json.loads(marker.read_text(encoding="utf-8"))
        assert sorted(payload) == [
            "commit",
            "document",
            "document_sha256",
            "hypothesis_id",
            "note",
            "opened_utc",
            "opening_token",
            "record_sha256",
        ], "the fields E-38 wrote, no more and no fewer"
        assert payload == opening.to_dict() and OpeningRecord.from_mapping(payload) == opening
        assert [field.name for field in dataclasses.fields(OpeningRecord)] == [
            "hypothesis_id",
            "document",
            "document_sha256",
            "record_sha256",
            "commit",
            "opened_utc",
            "opening_token",
            "note",
        ]
        for token in (None, "second"):
            with pytest.raises(LockedTestSplitError, match=r"opened once already \(HX, trial first, "):
                check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token=token)
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            record_test_split_opening(opening, marker)
        check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token="first")  # the same
        assert json.loads(marker.read_text(encoding="utf-8")) == payload, "written once"

    def test_the_programs_marker_has_never_been_written(self) -> None:
        assert not OPENED_MARKER.exists()
        assert splits_module.DEFAULT_TEST_SPLIT_OPENED_PATH != OPENED_MARKER, "tests/conftest.py redirects it"
        tracked = subprocess.run(
            ["git", "ls-files", "config/test_split_opened.json"], cwd=ROOT, capture_output=True, text=True, check=False
        )
        assert tracked.stdout.strip() == ""


class TestTheRecordIsUntouched:
    def test_the_bootstrap_restores_88_and_275_without_the_parsers_check(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def touched(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("the parser's check was consulted")

        monkeypatch.setattr(splits_module, "_PREREGISTRATION_CHECK", touched)
        monkeypatch.setattr(splits_module, "parser_refusal", touched)
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)

    def test_the_ceilings_are_what_they_were(self) -> None:
        assert trial_ceiling_for("H1") == 150
        assert trial_ceiling_for("H3") == trial_ceiling_for("H3-dev") == 80
        assert trial_ceiling_for("H4") == trial_ceiling_for("H4-dev") == 60
        assert trial_ceiling_for("H5") == 60 and trial_ceiling_for("H2") is None
        assert trial_ceiling_for(UNDECIDED_ID) is None and trial_ceiling_for("HX-dev") is None

    def test_the_block_of_the_frozen_copy_is_h1s_with_one_line_changed(self, tmp_path: Path) -> None:
        """What the cases of this file are made from, so that each of them differs from an accepted block by the
        one replacement its name says."""
        frozen = undecided_document(tmp_path)
        pattern = re.compile(r"^###\s+8\.1\b.*?```yaml\s*\n(?P<block>.*?)\n```", re.MULTILINE | re.DOTALL)
        ours = pattern.search(frozen.read_text(encoding="utf-8"))
        h1 = pattern.search(DEFAULT_HYPOTHESIS_PATH.read_text(encoding="utf-8"))
        assert ours is not None and h1 is not None
        assert ours.group("block") == h1.group("block").replace("hypothesis_family: H1", "hypothesis_family: HX", 1)
        assert _LAST_LINE.strip() == ours.group("block").splitlines()[-1]


class TestTheClosingRecordAndTheProtocol:
    """The dated E-62 block of docs/decisions/program_closure.md §9 and the two rules in the protocol §5."""

    def test_the_e62_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-62 (2026-11-10).**"
        assert raw.count(marker) == 1
        assert raw.index("**E-61, the test-split unlock (2026-11-10).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E62_SHA256
        assert raw.splitlines()[2].startswith("**Status: DECIDED (E-58, 2026-11-08).**")
        # Moved at E-65: this pinned that the E-62 block was the record's last. The E-65 block is appended after it
        # (pinned in tests/test_fail_closed_reads.py), so the E-62 block now ends, as it ended, just before that one.
        after = raw.index("**E-65 (2026-11-11).**")
        assert raw[:after].rstrip().endswith("a fresh registry counts 88 / 275."), "the block ends where it ended"
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "The two items the E-61 blocks above pin as open are closed",
            "and both are tightenings",
            '**What was open, and since when.** (1) "Frozen" was read from a document\'s text alone',
            "Since E-47 (`document_status`, 2026-10-23)",
            "(2) Since E-38 (2026-10-18) the single-opening marker named the `hypothesis_family` of the record",
            "in the one file of the program that is written once and never again",
            "The E-61 session found both.",
            'On 2026-11-10 the user said **«ادامه بده»** ("continue") in the orchestrator session, after the '
            "orchestrator had reported these two items as open with the user; the user reviews the result with the PR.",
            "**Neither was used in the record.**",
            "**Rule 1: frozen means parsed.** A validation-reading trial is registered, and the test split is "
            "unlocked, only under a document the parser accepts as the family's pre-registration",
            "carries an integer `trial_budget.ceiling`, and is frozen and of the id's family to the parser as it is "
            "to the text",
            "the text reader takes the first `registered_utc` and the first `hypothesis_family`, YAML the last",
            "after withdrawn, closed, not frozen, decided and another family's, which read as they did",
            "`python -m cts.backtest` exits 3",
            "after every earlier refusal and before the hash rule, with or without an id and at either stage",
            "**Where the check lives.** `splits.py` reads text and stays below the parser",
            "a process in which it was never imported is refused",
            "**Rule 2: the marker names the family whose document unlocked.**",
            "A record that names another family than the document's is refused before anything is written and before "
            "the hash rule",
            "The marker's fields and `read_test_split_opening` are unchanged",
            "**The measures**, on main `76e8e16` before anything was moved.",
            "of 25 blocks that read as frozen to the text",
            "the parser refuses 17 outright",
            "88 → 89 on a throwaway registry",
            "Of 89 guard calls that reached the family comparison with a validation read, 65 were admitted, 64 under "
            "a document the parser accepts and one under the two-line block",
            "of 79 unlock calls that passed every refusal before the hash rule, two were under that block",
            "no test registered a trial through the gap",
            "six had a record of another family, always the default, H1's, beside a document of `HX`, in five tests",
            "four of those six passed Stage ≤ 4 and wrote a scratch marker naming H1",
            "the whole suite failed in exactly those five tests",
            "**What it leaves open.** Train-only trials, under every status that admitted them",
            "The parser judges a block's shape, not its sense",
            "No hash is asked of a validation read or of a Stage ≤ 4 unlock: the hash rule stays Stage 5's.",
            "A record that is missing or names no family is not refused at Stage ≤ 4",
            "**Nothing above this block changes.** The E-61 blocks stay as written",
            "are superseded here",
            "a fresh registry counts 88 / 275",
        ):
            assert phrase in block, phrase

    def test_the_block_quotes_the_earlier_text_as_it_stands_and_names_tests_that_exist(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = raw.index("**E-62 (2026-11-10).**")
        above, block = " ".join(raw[:marker].split()), " ".join(raw[marker:].split())
        e61 = above[
            above.index("**E-61 (2026-11-09).**") : above.index("**E-61, the test-split unlock (2026-11-10).**")
        ]
        e61_unlock = above[above.index("**E-61, the test-split unlock (2026-11-10).**") :]
        section_4 = above[above.index("## 4. What stays locked") : above.index("## 5. ")]
        for quoted, source in (
            ("a §8.1 block with a family and a date that the parser refuses passes it and has no ceiling", e61),
            (
                "the marker it writes names the family of the record it was given (its default is H1's), as before",
                e61_unlock,
            ),
            ("names the family of the record it was given (its default is H1's), as before", e61_unlock),
            ("exists **and is frozen**", section_4),
        ):
            assert source.count(quoted) == 1 and f'"{quoted}"' in block, quoted
        # the sentences the block supersedes are still there, as written
        assert "(pinned as open)" in e61 and "the E-61 block's open item, pinned as open" in e61_unlock
        # every test the block names exists under that name
        sources = {
            name: (ROOT / "tests" / name).read_text(encoding="utf-8")
            for name in ("test_validation_needs_a_frozen_document.py", "test_families.py", "test_splits.py")
        }
        for name, test in (
            ("test_validation_needs_a_frozen_document.py", "test_what_the_rule_does_not_check"),
            ("test_validation_needs_a_frozen_document.py", "test_every_status"),
            ("test_validation_needs_a_frozen_document.py", "test_another_familys_document_does_not_unlock_under_an_id"),
            (
                "test_families.py",
                "test_a_draft_h3_cannot_unlock_the_test_split_and_the_decided_frozen_one_cannot_either",
            ),
            ("test_splits.py", "test_family_aware_unlock_with_another_document_and_record"),
        ):
            assert f"::{test}`" in block and f"def {test}(" in sources[name], test
            body = sources[name].split(f"def {test}(", 1)[1].split("\n    def ", 1)[0]
            assert "Moved at E-62" in body, f"{test} says why it moved, where it sits"
        assert "`tests/test_frozen_means_parsed.py` pins both rules at every entry point" in block
        # the code the block names
        for name in ("install_preregistration_check", "parser_refusal"):
            assert callable(getattr(splits_module, name))
        assert "`hypothesis_doc.preregistration_refusal`" in block and "`splits.install_preregistration_check`" in block
        assert "`OpeningRecord.hypothesis_id` is the family the unlocking document declares in §8.1" in block

    def test_the_protocol_states_both_rules(self) -> None:
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        statuses = protocol[protocol.index("**The governing document of a family (task E-47;") :]
        statuses = statuses[: statuses.index("The parser (`cts/validation/hypothesis_doc.py`)")]
        for phrase in (
            "Since E-62 (2026-11-10) **frozen means parsed**.",
            "a key written twice is the first one to the text reader and the last one to YAML",
            "`cts/validation/hypothesis_doc.py::preregistration_refusal`, handed down to `splits.py` when the parser "
            "is imported",
            "a process in which the parser was never imported is refused",
            "the block must parse, carry an integer `trial_budget.ceiling`, and be frozen and of the id's family to "
            "the parser as it is to the text",
            "registers **no validation-reading trial** (`UnfrozenPreregistrationError`, quoting what the parser said) "
            "and **unlocks nothing**, with or without a hypothesis id and at either stage",
            "every earlier refusal comes first and reads as it did, and train-only trials are not asked",
        ):
            assert phrase in statuses, phrase
        assert statuses.index("Since E-61 (2026-11-09)") < statuses.index("Since E-62 (2026-11-10)")
        assert statuses.index("Since E-62 (2026-11-10)") < statuses.index("Since E-57 a document is *closed*")
        lock = protocol[protocol.index("**Test-split lock (plan E-10; E-38; E-47).**") :]
        lock = lock[: lock.index("## 6. Statistics")]
        for phrase in (
            "Since E-62 the document must also be a pre-registration the parser accepts (above), and the marker names "
            "**the family the unlocking document declares**.",
            "Until then it named the family of the record the unlock was given, whose default is H1's",
            "A record that names **another family than the document's is refused** before anything is written, before "
            "the hash rule, with or without an id",
            "a record that is missing or names no family is not",
            "The marker's fields are unchanged.",
            "it has never been written",
        ):
            assert phrase in lock, phrase
