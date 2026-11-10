"""E-47 / E-48 / E-57: the document that governs a family — the map, the ceiling by family, the draft lock, the frozen
H3, the closed H5.

docs/BACKTEST_PROTOCOL.md §5 states the rule; ``cts/validation/families.py`` implements the map. docs/HYPOTHESIS_H3.md
is frozen since E-48 (2026-10-28), so the pre-freeze lock is exercised on a draft copy of it and the frozen behaviour on
the committed document. Since E-60 (2026-11-09) H1, H3 and H4 are decided families: what a frozen document admits (a
validation-reading trial up to the ceiling, the Stage ≤ 4 unlock) is exercised on a copy that declares the undecided
test family ``HX`` (``tests/decided_helpers.py``), and each test that moved pins what the committed document's family
now refuses; the lock itself is ``tests/test_decided_families.py``. Since E-61 (2026-11-09) a validation read needs a
frozen governing document: a document without a §8.1 block and a family without a document refuse it as a draft does
(``tests/test_validation_needs_a_frozen_document.py``).
"""

from __future__ import annotations

import dataclasses
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_PREREGISTRATION_PATH,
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
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    check_test_unlock,
    document_is_draft,
    document_status,
    guard_family_may_register,
    read_test_split_opening,
)
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.validation.families import family_of, governing_paths, hypothesis_document_for, preregistration_record_for
from cts.validation.hypothesis_doc import load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialBudgetExceededError, TrialRecord, TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, undecided_document, undecided_record
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, set_spec

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H2_DOC = ROOT / "docs" / "HYPOTHESIS_H2.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"


_REGISTERED_UTC_RE = re.compile(r"^registered_utc: .*$", re.MULTILINE)


def draft_copy_of_h3(tmp_path: Path) -> Path:
    """The H3 document with ``registered_utc`` set back to ``DRAFT``: the pre-freeze state, for tests of the lock."""
    text = H3_DOC.read_text(encoding="utf-8")
    assert _REGISTERED_UTC_RE.search(text) is not None and 'registered_utc: "DRAFT"' not in text
    doc = tmp_path / "HYPOTHESIS_H3_draft.md"
    doc.write_text(_REGISTERED_UTC_RE.sub('registered_utc: "DRAFT"', text, count=1), encoding="utf-8")
    return doc


def validation_set(seed: int = 0) -> MarketDataSet:
    june = parse_utc("2024-06-01")  # inside the validation split
    bars = {
        s: random_walk_bars(40, seed=seed + i, start_ms=june, symbol=s, volume=Decimal("5000"))
        for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
    }
    return MarketDataSet.from_market_data(
        [market_of(b) for b in bars.values()], start_ms=june, end_ms=bars["AAAUSDT"][-1].close_time_ms
    )


def train_set(seed: int = 0) -> MarketDataSet:
    march = parse_utc("2021-03-01")  # inside the train split
    bars = {
        s: random_walk_bars(40, seed=seed + i, start_ms=march, symbol=s, volume=Decimal("5000"))
        for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
    }
    return MarketDataSet.from_market_data(
        [market_of(b) for b in bars.values()], start_ms=march, end_ms=bars["AAAUSDT"][-1].close_time_ms
    )


class TestTheMap:
    def test_family_of_strips_the_dev_suffix(self) -> None:
        assert family_of("H1") == "H1" and family_of("H3") == "H3" and family_of("H3-dev") == "H3"
        assert family_of("H3-dev-2") == "H3"
        with pytest.raises(ValueError):
            family_of("-dev")

    def test_h1_resolves_to_the_frozen_originals(self) -> None:
        g = governing_paths("H1")
        assert g.family == "H1"
        assert g.document == DEFAULT_HYPOTHESIS_PATH == ROOT / "docs" / "HYPOTHESIS.md"
        assert g.record == DEFAULT_PREREGISTRATION_PATH == ROOT / "config" / "preregistration.json"

    def test_other_families_follow_the_naming_convention(self, tmp_path: Path) -> None:
        for hid in ("H3", "H3-dev"):
            g = governing_paths(hid)
            assert g.family == "H3"
            assert g.document == ROOT / "docs" / "HYPOTHESIS_H3.md"
            assert g.record == ROOT / "config" / "preregistration_h3.json"
            assert g.record.is_file(), "written at the H3 freeze (E-48, 2026-10-28)"
        assert hypothesis_document_for("HX", tmp_path) == tmp_path / "docs" / "HYPOTHESIS_HX.md"
        assert preregistration_record_for("HX", tmp_path) == tmp_path / "config" / "preregistration_hx.json"
        assert hypothesis_document_for("H1", tmp_path) == tmp_path / "docs" / "HYPOTHESIS.md"


class TestCeilingByFamily:
    def test_h1_ceiling_is_unchanged(self) -> None:
        assert trial_ceiling_for("H1") == 150 == trial_ceiling_for("H1", DEFAULT_HYPOTHESIS_PATH)
        assert trial_ceiling_for("H2", DEFAULT_HYPOTHESIS_PATH) is None, "H1's document governs no other family"
        assert trial_ceiling_for("HX") is None, "a family without a document has no ceiling"

    def test_h3_and_h3_dev_read_the_h3_document(self) -> None:
        pre = load_preregistered(H3_DOC)
        assert pre.hypothesis_family == "H3" and pre.is_frozen, "frozen since E-48 (2026-10-28)"
        assert trial_ceiling_for("H3") == pre.trial_ceiling == trial_ceiling_for("H3-dev")
        assert trial_ceiling_for("H3", DEFAULT_HYPOTHESIS_PATH) is None

    def test_a_portfolio_run_under_h3_is_refused_at_the_h3_ceiling(self, tmp_path: Path) -> None:
        """The harness resolves docs/HYPOTHESIS_H3.md from the id; the registry refuses the run past the ceiling.

        While the document was a draft a validation-reading run was refused earlier, by the pre-freeze lock (exercised
        here on a draft copy, ``hypothesis_path``); under the frozen document the ceiling is what refuses it. The count
        is per hypothesis id (HYPOTHESIS.md §9), so ``H3-dev`` is ceilinged the same way on its own count; a train-only
        window is never counted and still runs.

        Moved at E-60: H3 is decided, so under ``H3`` and ``H3-dev`` a validation-reading run is refused by the
        decision before the ceiling is asked (pinned below, with the ceiling full and with it empty). The ceiling of
        H3's frozen document is exercised on a copy that declares the undecided test family, under ``HX`` and
        ``HX-dev``: the same block, the same 80.
        """
        ceiling = trial_ceiling_for("H3")
        assert ceiling is not None
        ds = validation_set()
        reg = registry_of(tmp_path, ds)
        draft = draft_copy_of_h3(tmp_path)
        assert document_status(draft) == STATUS_DRAFT and trial_ceiling_for("H3", draft) == ceiling
        assert document_status(H3_DOC) == STATUS_FROZEN
        frozen = undecided_document(tmp_path, H3_DOC)
        assert trial_ceiling_for(UNDECIDED_ID, frozen) == trial_ceiling_for("HX-dev", frozen) == ceiling == 80
        with TrialRegistry(tmp_path / "trials.db") as trials:
            # a draft refuses the validation read first, before anything is registered
            spec = set_spec(ds, reg, trial_id="h3-draft-validation", hypothesis_id="H3")
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "d", registry=trials, hypothesis_path=draft)
            with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
                bt.run()
            assert trials.count_all(all_splits=True) == 0
            assert PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "d", registry=trials).hypothesis_path == H3_DOC
            for hid, family_id in (("H3", UNDECIDED_ID), ("H3-dev", "HX-dev")):
                # the committed document's family: refused by its decision, whether the ceiling has room or not
                spec = set_spec(ds, reg, trial_id=f"{hid}-decided", hypothesis_id=hid)
                with pytest.raises(DecidedFamilyError, match="family H3 is decided FAIL"):
                    PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / hid, registry=trials).run()
                assert trials.count(hid, all_splits=True) == 0
                for i in range(ceiling):
                    trials.register(_filler(f"{hid}-filler-{i}", hid))
                with pytest.raises(DecidedFamilyError, match="family H3 is decided FAIL"):
                    PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / hid, registry=trials).run()
                assert trials.get(f"{hid}-decided") is None and trials.count(hid) == ceiling
                # the frozen document's ceiling, under the test family: one run short of it is admitted, the next
                # is refused by the registry
                for i in range(ceiling - 1):
                    trials.register(_filler(f"{family_id}-filler-{i}", family_id))
                spec = set_spec(ds, reg, trial_id=f"{family_id}-last", hypothesis_id=family_id)
                PortfolioBacktest(
                    spec, ds, artifacts_dir=tmp_path / family_id, registry=trials, hypothesis_path=frozen
                ).run()
                assert trials.count(family_id) == ceiling
                spec = set_spec(ds, reg, trial_id=f"{family_id}-over", hypothesis_id=family_id)
                bt = PortfolioBacktest(
                    spec, ds, artifacts_dir=tmp_path / family_id, registry=trials, hypothesis_path=frozen
                )
                with pytest.raises(TrialBudgetExceededError):
                    bt.run()
                assert trials.get(f"{family_id}-over") is None and trials.count(family_id) == ceiling
            # a train-only H3 window is not counted and runs, against the document itself
            ds_train = train_set()
            spec = set_spec(ds_train, registry_of(tmp_path / "t", ds_train), trial_id="h3-train", hypothesis_id="H3")
            PortfolioBacktest(spec, ds_train, artifacts_dir=tmp_path / "train", registry=trials).run()
            row = trials.get("h3-train")
            assert row is not None and row.reads_validation is False and trials.count("H3") == ceiling
            # an explicit document wins over the map (tests, a frozen copy)
            spec = set_spec(ds, reg, trial_id="h3-explicit", hypothesis_id="H3")
            bt = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "x", registry=trials, hypothesis_path=DEFAULT_HYPOTHESIS_PATH
            )
            assert bt.hypothesis_path == DEFAULT_HYPOTHESIS_PATH


class TestDocumentStatus:
    def test_the_three_committed_documents(self) -> None:
        assert document_status(DEFAULT_HYPOTHESIS_PATH) == STATUS_FROZEN
        assert document_status(H2_DOC) == STATUS_WITHDRAWN
        assert document_status(H3_DOC) == STATUS_FROZEN, "frozen since E-48 (2026-10-28)"
        assert document_status(ROOT / "docs" / "HYPOTHESIS_HX.md") == STATUS_MISSING
        assert document_is_draft(H2_DOC) and not document_is_draft(H3_DOC)
        assert not document_is_draft(DEFAULT_HYPOTHESIS_PATH)

    def test_status_from_copies(self, tmp_path: Path) -> None:
        h2 = tmp_path / "H2.md"
        h2.write_text(H2_DOC.read_text(encoding="utf-8"), encoding="utf-8")
        assert document_status(h2) == STATUS_WITHDRAWN
        # the machine key in §8.1 marks a withdrawal too, whatever the header says
        keyed = tmp_path / "H3_withdrawn.md"
        keyed.write_text(
            H3_DOC.read_text(encoding="utf-8").replace(
                "hypothesis_family: H3\n", "hypothesis_family: H3\nstatus: WITHDRAWN\n"
            ),
            encoding="utf-8",
        )
        assert document_status(keyed) == STATUS_WITHDRAWN
        assert document_status(draft_copy_of_h3(tmp_path)) == STATUS_DRAFT
        bare = tmp_path / "bare.md"
        bare.write_text("# a document without a block\n", encoding="utf-8")
        assert document_status(bare) == STATUS_UNKNOWN

    def test_a_withdrawn_family_governs_nothing(self) -> None:
        assert trial_ceiling_for("H2") is None, "docs/HYPOTHESIS_H2.md parses (ceiling 66) but is withdrawn"
        with pytest.raises(WithdrawnFamilyError, match="WITHDRAWN"):
            guard_family_may_register("H2", H2_DOC, reads_validation=False, trial_id="t")
        with pytest.raises(WithdrawnFamilyError):
            guard_family_may_register("H2-dev", H2_DOC, reads_validation=True)

    def test_the_guard_on_the_other_statuses(self, tmp_path: Path) -> None:
        draft = draft_copy_of_h3(tmp_path)
        with pytest.raises(UnfrozenPreregistrationError, match="freeze"):
            guard_family_may_register("H3", draft, reads_validation=True, trial_id="t")
        guard_family_may_register("H3", draft, reads_validation=False)  # train-only under a draft: admitted
        # Moved at E-60: these two lines pinned that the frozen H1 and H3 documents admit a validation read. Both
        # families are decided now and refuse it; a frozen document of an undecided family admits it, as they did.
        with pytest.raises(DecidedFamilyError, match="family H1 is decided FAIL"):
            guard_family_may_register("H1", DEFAULT_HYPOTHESIS_PATH, reads_validation=True)
        with pytest.raises(DecidedFamilyError, match="family H3 is decided FAIL"):
            guard_family_may_register("H3", H3_DOC, reads_validation=True)
        frozen = undecided_document(tmp_path, H3_DOC)
        assert document_status(frozen) == STATUS_FROZEN
        guard_family_may_register(UNDECIDED_ID, frozen, reads_validation=True)  # frozen and undecided: admitted
        guard_family_may_register("H1", DEFAULT_HYPOTHESIS_PATH, reads_validation=False)  # train-only: unchanged
        guard_family_may_register("H3-dev", H3_DOC, reads_validation=False)
        # Moved at E-61: the last two lines pinned that a document without a block and a family without a document
        # admit a validation read ("as before"). They are the limiting case of the draft above, a validation read
        # under no pre-registration at all, and are refused as it is; train-only stays as it was under both.
        bare = tmp_path / "bare.md"
        bare.write_text("# test double\n", encoding="utf-8")
        assert document_status(bare) == STATUS_UNKNOWN and document_status(tmp_path / "none.md") == STATUS_MISSING
        with pytest.raises(UnfrozenPreregistrationError, match="has no §8.1 block and is not a pre-registration"):
            guard_family_may_register("HX", bare, reads_validation=True)
        with pytest.raises(UnfrozenPreregistrationError, match=r"its governing document .*none\.md does not exist"):
            guard_family_may_register("HX", tmp_path / "none.md", reads_validation=True)
        guard_family_may_register("HX", bare, reads_validation=False)
        guard_family_may_register("HX", tmp_path / "none.md", reads_validation=False)

    def test_both_harnesses_refuse_a_withdrawn_family_before_registration(self, tmp_path: Path) -> None:
        ds = train_set()
        reg = registry_of(tmp_path, ds)
        with TrialRegistry(tmp_path / "trials.db") as trials:
            spec = set_spec(ds, reg, trial_id="h2-set", hypothesis_id="H2")
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials)
            assert bt.hypothesis_path == H2_DOC
            with pytest.raises(WithdrawnFamilyError, match="governs nothing"):
                bt.run()
            # a copy of the withdrawn document given explicitly is refused as well
            h2 = tmp_path / "H2copy.md"
            h2.write_text(H2_DOC.read_text(encoding="utf-8"), encoding="utf-8")
            spec = set_spec(ds, reg, trial_id="hx-set", hypothesis_id="HX")
            with pytest.raises(WithdrawnFamilyError):
                PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "hx", registry=trials, hypothesis_path=h2).run()
            bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))  # train-dated single-symbol run
            single = dataclasses.replace(
                make_spec(bars, strategy="flat", variant="default", trial_id="h2-single"), hypothesis_id="H2"
            )
            with pytest.raises(WithdrawnFamilyError):
                Backtest(single, synthetic_market(bars), artifacts_dir=tmp_path / "single", registry=trials).run()
            assert trials.count_all(all_splits=True) == 0, "nothing was registered"
            assert not (tmp_path / "set").exists() and not (tmp_path / "single").exists()

    def test_the_single_symbol_harness_applies_the_pre_freeze_lock(self, tmp_path: Path) -> None:
        validation = random_walk_bars(30, seed=2, start_ms=parse_utc("2024-06-01"), volume=Decimal("5000"))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            spec = dataclasses.replace(
                make_spec(validation, strategy="flat", variant="default", trial_id="h3-val"), hypothesis_id="H3"
            )
            draft = draft_copy_of_h3(tmp_path)
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H3_draft.md"):
                Backtest(
                    spec,
                    synthetic_market(validation),
                    artifacts_dir=tmp_path / "a",
                    registry=trials,
                    hypothesis_path=draft,
                ).run()
            assert trials.count_all(all_splits=True) == 0
            # Moved at E-60: the same window ran under the frozen H1 document and under the frozen H3 document
            # (E-48), each trial admitted and counted. Both families are decided now, so the harness refuses the
            # window under them, the document still resolved from the id; what a frozen document admits is run under
            # the test family, on a copy of H3's document that declares it.
            h1 = dataclasses.replace(spec, hypothesis_id="H1", trial_id="h1-val")
            with pytest.raises(DecidedFamilyError, match="family H1 is decided FAIL"):
                Backtest(h1, synthetic_market(validation), artifacts_dir=tmp_path / "b", registry=trials).run()
            bt = Backtest(spec, synthetic_market(validation), artifacts_dir=tmp_path / "c", registry=trials)
            assert bt.hypothesis_path == H3_DOC
            with pytest.raises(DecidedFamilyError, match="family H3 is decided FAIL"):
                bt.run()
            assert trials.count_all(all_splits=True) == 0 and not (tmp_path / "b").exists()
            hx = dataclasses.replace(spec, hypothesis_id=UNDECIDED_ID, trial_id="hx-val")
            Backtest(
                hx,
                synthetic_market(validation),
                artifacts_dir=tmp_path / "c",
                registry=trials,
                hypothesis_path=undecided_document(tmp_path, H3_DOC),
            ).run()
            assert trials.count("H1") == 0 and trials.count("H3") == 0 and trials.count(UNDECIDED_ID) == 1
            row = trials.get("hx-val")
            assert row is not None and row.reads_validation, "a frozen family's validation read is admitted and counted"
            # train-only under the committed document runs, as it did under the draft
            train = random_walk_bars(30, seed=2, volume=Decimal("5000"))
            h3t = dataclasses.replace(
                make_spec(train, strategy="flat", variant="default", trial_id="h3-train"), hypothesis_id="H3"
            )
            Backtest(h3t, synthetic_market(train), artifacts_dir=tmp_path / "d", registry=trials).run()
            assert trials.count("H3") == 0 and trials.count("H3", all_splits=True) == 1


class TestClosedStatus:
    """E-57: the CLOSED status of a family whose record is decided (docs/HYPOTHESIS_H5.md, closed before its freeze on
    2026-11-07, ``docs/decisions/gate_c_h5.md``). Like a withdrawn document it governs no new trial and never unlocks
    the test split; unlike one it still parses and keeps its ceiling. H2's withdrawal and the frozen documents read
    as they did."""

    def test_the_five_committed_documents(self) -> None:
        assert document_status(DEFAULT_HYPOTHESIS_PATH) == STATUS_FROZEN
        assert document_status(H2_DOC) == STATUS_WITHDRAWN, "H2 unchanged"
        assert document_status(H3_DOC) == STATUS_FROZEN and document_status(H4_DOC) == STATUS_FROZEN, "unchanged"
        assert document_status(H5_DOC) == STATUS_CLOSED, "its status line: **Status: CLOSED BEFORE THE FREEZE …"
        assert document_is_draft(H5_DOC) and document_is_draft(H2_DOC), "neither ever unlocks the test split"
        assert not document_is_draft(H3_DOC) and not document_is_draft(H4_DOC)
        pre = load_preregistered(H5_DOC)
        assert pre.hypothesis_family == "H5" and not pre.is_frozen, "a closed document still parses as the record"
        assert trial_ceiling_for("H5") == trial_ceiling_for("H5-dev") == 60, "and keeps its ceiling"
        assert trial_ceiling_for("H2") is None, "a withdrawn one governs nothing, as before"

    def test_closed_from_copies(self, tmp_path: Path) -> None:
        h3 = H3_DOC.read_text(encoding="utf-8")
        head = "**Status: FROZEN (E-48, 2026-10-28).**"
        assert h3.count(head) == 1
        # the status line opening with CLOSED wins over a set registered_utc, as WITHDRAWN does
        closed = tmp_path / "H3_closed.md"
        closed.write_text(h3.replace(head, "**Status: CLOSED (a test copy).**"), encoding="utf-8")
        assert document_status(closed) == STATUS_CLOSED and load_preregistered(closed).is_frozen
        # the machine key in §8.1 marks a closure too, whatever the header says
        keyed = tmp_path / "H3_closed_key.md"
        keyed.write_text(
            h3.replace("hypothesis_family: H3\n", "hypothesis_family: H3\nstatus: CLOSED\n"), encoding="utf-8"
        )
        assert document_status(keyed) == STATUS_CLOSED
        # the word anywhere else on the status line is not the status
        mention = tmp_path / "H3_mention.md"
        mention.write_text(
            h3.replace(head, "**Status: FROZEN (E-48, 2026-10-28; Gate C closed it).**"), encoding="utf-8"
        )
        assert document_status(mention) == STATUS_FROZEN
        # a status line naming both reads as withdrawn, the stronger of the two (no ceiling)
        both = tmp_path / "H3_both.md"
        both.write_text(h3.replace(head, "**Status: CLOSED AND WITHDRAWN.**"), encoding="utf-8")
        assert document_status(both) == STATUS_WITHDRAWN

    def test_a_closed_family_governs_no_new_trial(self) -> None:
        for hid in ("H5", "H5-dev"):
            for reads_validation in (False, True):
                with pytest.raises(ClosedFamilyError) as refused:
                    guard_family_may_register(hid, H5_DOC, reads_validation=reads_validation, trial_id="t")
                message = str(refused.value)
                assert message.startswith(f"trial 't' under family {hid!r} is refused: ")
                assert "HYPOTHESIS_H5.md is CLOSED (its record: docs/decisions/gate_c_h5.md)" in message
                assert "train-only included" in message
        with pytest.raises(WithdrawnFamilyError, match="is WITHDRAWN and governs nothing"):
            guard_family_may_register("H2", H2_DOC, reads_validation=False, trial_id="t")  # H2 unchanged
        # Moved at E-60: E-57 left the frozen documents unchanged, and this line admitted a validation read under
        # H3. The closed status still refuses nothing under them; H3's own decision refuses that read now, with
        # another error and train-only left open, where the closed H5 refuses both.
        with pytest.raises(DecidedFamilyError, match="train-only trials remain allowed") as decided:
            guard_family_may_register("H3", H3_DOC, reads_validation=True)
        assert not isinstance(decided.value, ClosedFamilyError)
        guard_family_may_register("H3", H3_DOC, reads_validation=False)
        guard_family_may_register("H4-dev", H4_DOC, reads_validation=False)

    def test_both_harnesses_refuse_a_closed_family_before_registration(self, tmp_path: Path) -> None:
        ds = train_set()
        reg = registry_of(tmp_path, ds)
        with TrialRegistry(tmp_path / "trials.db") as trials:
            spec = set_spec(ds, reg, trial_id="h5-set", hypothesis_id="H5-dev")
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials)
            assert bt.hypothesis_path == H5_DOC
            with pytest.raises(ClosedFamilyError, match="train-only included"):
                bt.run()
            bars = random_walk_bars(30, seed=2, volume=Decimal("5000"))  # train-dated single-symbol run
            single = dataclasses.replace(
                make_spec(bars, strategy="flat", variant="default", trial_id="h5-single"), hypothesis_id="H5"
            )
            with pytest.raises(ClosedFamilyError, match="CLOSED"):
                Backtest(single, synthetic_market(bars), artifacts_dir=tmp_path / "single", registry=trials).run()
            assert trials.count_all(all_splits=True) == 0, "nothing was registered"
            assert not (tmp_path / "set").exists() and not (tmp_path / "single").exists()

    def test_a_closed_document_never_unlocks_the_test_split(self, tmp_path: Path) -> None:
        marker = tmp_path / "m.json"
        with pytest.raises(LockedTestSplitError, match="is CLOSED") as refused:
            check_test_unlock(True, H5_DOC, marker_path=marker, opening_token="x")
        assert "draft" not in str(refused.value)
        closed = tmp_path / "H3_closed.md"
        closed.write_text(
            H3_DOC.read_text(encoding="utf-8").replace("**Status: FROZEN (E-48", "**Status: CLOSED (E-48", 1),
            encoding="utf-8",
        )
        with pytest.raises(LockedTestSplitError, match="is CLOSED"):
            check_test_unlock(True, closed, marker_path=marker, opening_token="x")  # frozen and closed: refused
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, H2_DOC, marker_path=marker, opening_token="x")  # H2's refusal unchanged
        assert not marker.exists()

    def test_the_bootstrap_restores_the_closed_familys_rows_without_the_guard(self, tmp_path: Path) -> None:
        """``bootstrap_registry`` imports the 69 committed ``H5-dev`` rows directly (``import_historical``), never
        through a harness, so the closed document does not refuse them: a fresh registry counts 88 / 275."""
        assert document_status(H5_DOC) == STATUS_CLOSED
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert trials.count_all() == 88 and trials.count_all(all_splits=True) == 275
            assert trials.count("H5-dev", all_splits=True) == 69 and trials.count("H5", all_splits=True) == 0


class TestDraftLock:
    def test_a_draft_h3_cannot_unlock_the_test_split_and_the_decided_frozen_one_cannot_either(
        self, tmp_path: Path
    ) -> None:
        """Moved at E-60 (it was ``…_and_the_frozen_one_passes_stage_4``): the frozen H3 document passed the Stage ≤ 4
        rule on a scratch marker. H3 is decided FAIL, and a family that passed no validation never unlocks the test
        split; the rule's pass for a frozen document is exercised on a copy that declares the undecided test family.

        Moved at E-62: that copy's unlock was given no record, so it took the default, H1's, and the marker it wrote
        named H1 for a document of ``HX``. A record of another family than the document's is refused now, before
        anything is written (pinned first); with its own record the frozen copy passes the Stage ≤ 4 rule as before,
        and the marker names the document's family."""
        draft = draft_copy_of_h3(tmp_path)
        assert (
            document_is_draft(draft)
            and not document_is_draft(H3_DOC)
            and not document_is_draft(DEFAULT_HYPOTHESIS_PATH)
        )
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, draft, marker_path=tmp_path / "m.json", opening_token="x")
        assert not (tmp_path / "m.json").exists()
        with pytest.raises(LockedTestSplitError, match="for family H3 .* it is decided FAIL") as refused:
            check_test_unlock(True, H3_DOC, marker_path=tmp_path / "m2.json", opening_token="scratch")
        assert "draft" not in str(refused.value) and not (tmp_path / "m2.json").exists()
        # a frozen document of an undecided family passes the Stage ≤ 4 rule, on a scratch marker only (never the real
        # one, tests/conftest.py)
        frozen = undecided_document(tmp_path, H3_DOC)
        with pytest.raises(LockedTestSplitError, match="it is the record of family H1") as foreign:
            check_test_unlock(True, frozen, marker_path=tmp_path / "m3.json", opening_token="scratch")
        assert str(DEFAULT_PREREGISTRATION_PATH) in str(foreign.value) and not (tmp_path / "m3.json").exists()
        check_test_unlock(
            True,
            frozen,
            record_path=undecided_record(frozen),
            marker_path=tmp_path / "m3.json",
            opening_token="scratch",
        )
        opening = read_test_split_opening(tmp_path / "m3.json")
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID
        assert (tmp_path / "m3.json").is_file() and not (ROOT / "config" / "test_split_opened.json").exists()

    def test_a_document_without_a_block_is_not_a_draft_and_h1_no_longer_unlocks(self, tmp_path: Path) -> None:
        """Moved at E-60 (it was ``…_and_h1_still_unlocks``): H1's frozen document unlocked on a scratch marker, as
        before E-47. H1 is decided FAIL and never unlocks now; a document without a block, of no family, still does.

        Moved at E-61 (the name stays, the closing record's E-61 block cites it): that last clause was the pin of an
        open door. A document without a block is still not called a draft, but it is no pre-registration at all and
        does not unlock the test split any more; a frozen document of an undecided family is what unlocks
        (``test_a_draft_h3_cannot_unlock_…`` above, ``tests/test_splits.py``)."""
        doc = tmp_path / "H.md"
        doc.write_text("# no block\n", encoding="utf-8")
        assert not document_is_draft(doc) and document_status(doc) == STATUS_UNKNOWN
        with pytest.raises(LockedTestSplitError, match="has no §8.1 block and is not a pre-registration") as refused:
            check_test_unlock(True, doc, marker_path=tmp_path / "m.json", opening_token="t")
        assert "only a frozen pre-registration can unlock the test split (E-61" in str(refused.value)
        assert not (tmp_path / "m.json").exists()
        assert not document_is_draft(DEFAULT_HYPOTHESIS_PATH), "H1 is frozen, as it was"
        with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
            check_test_unlock(True, marker_path=tmp_path / "h1.json", opening_token="h1")
        assert not (tmp_path / "h1.json").exists()

    def test_registered_utc_variants(self, tmp_path: Path) -> None:
        def doc(value: str) -> Path:
            p = tmp_path / f"d{abs(hash(value))}.md"
            p.write_text(f"### 8.1 x\n\n```yaml\nhypothesis_family: HX\n{value}\n```\n", encoding="utf-8")
            return p

        assert document_is_draft(doc('registered_utc: "DRAFT"'))
        assert document_is_draft(doc("registered_utc:"))
        assert document_is_draft(doc("other: 1"))
        assert not document_is_draft(doc('registered_utc: "2026-10-15"'))


def _filler(trial_id: str, hypothesis_id: str) -> TrialRecord:
    return TrialRecord(
        trial_id=trial_id,
        created_utc="2026-10-23T00:00:00Z",
        hypothesis_id=hypothesis_id,
        strategy="rank_carry",
        variant="default",
        params_json=json.dumps({}),
        config_hash="c" * 64,
        data_manifest_hash="d" * 64,
        git_sha="abc",
        split="validation",
        cost_multiplier="1.0",
        purpose="filler",
        status="completed",
        reads_validation=True,
        window_start_ms=parse_utc("2024-06-01"),
        window_end_ms=parse_utc("2024-06-01") + 40 * MS_PER_HOUR,
    )
