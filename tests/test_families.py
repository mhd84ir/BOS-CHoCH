"""E-47: the document that governs a family — the map, the ceiling by family, the draft lock.

docs/BACKTEST_PROTOCOL.md §5 states the rule; ``cts/validation/families.py`` implements the map.
"""

from __future__ import annotations

import dataclasses
import json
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
    STATUS_DRAFT,
    STATUS_FROZEN,
    STATUS_MISSING,
    STATUS_UNKNOWN,
    STATUS_WITHDRAWN,
    LockedTestSplitError,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    check_test_unlock,
    document_is_draft,
    document_status,
    guard_family_may_register,
)
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.validation.families import family_of, governing_paths, hypothesis_document_for, preregistration_record_for
from cts.validation.hypothesis_doc import load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialBudgetExceededError, TrialRecord, TrialRegistry
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, set_spec

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H2_DOC = ROOT / "docs" / "HYPOTHESIS_H2.md"


def frozen_copy_of_h3(tmp_path: Path) -> Path:
    """The H3 document with ``registered_utc`` set: what the freeze produces, for tests of the frozen behaviour."""
    text = H3_DOC.read_text(encoding="utf-8")
    assert 'registered_utc: "DRAFT"' in text
    doc = tmp_path / "HYPOTHESIS_H3_frozen.md"
    doc.write_text(text.replace('registered_utc: "DRAFT"', 'registered_utc: "2099-01-01"'), encoding="utf-8")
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
        assert pre.hypothesis_family == "H3" and not pre.is_frozen
        assert trial_ceiling_for("H3") == pre.trial_ceiling == trial_ceiling_for("H3-dev")
        assert trial_ceiling_for("H3", DEFAULT_HYPOTHESIS_PATH) is None

    def test_a_portfolio_run_under_h3_is_refused_at_the_h3_ceiling(self, tmp_path: Path) -> None:
        """The harness resolves docs/HYPOTHESIS_H3.md from the id; the registry refuses the run past the ceiling.

        While the document is a draft a validation-reading run is refused earlier, by the pre-freeze lock, so the
        ceiling is exercised against a frozen copy of the document (``hypothesis_path``). The count is per
        hypothesis id (HYPOTHESIS.md §9), so ``H3-dev`` is ceilinged the same way on its own count; a train-only
        window is never counted and still runs.
        """
        ceiling = trial_ceiling_for("H3")
        assert ceiling is not None
        ds = validation_set()
        reg = registry_of(tmp_path, ds)
        frozen = frozen_copy_of_h3(tmp_path)
        assert document_status(frozen) == STATUS_FROZEN and trial_ceiling_for("H3", frozen) == ceiling
        with TrialRegistry(tmp_path / "trials.db") as trials:
            # the draft refuses the validation read first, before anything is registered
            spec = set_spec(ds, reg, trial_id="h3-draft-validation", hypothesis_id="H3")
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "d", registry=trials)
            assert bt.hypothesis_path == H3_DOC
            with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
                bt.run()
            assert trials.count_all(all_splits=True) == 0
            for hid in ("H3", "H3-dev"):
                for i in range(ceiling):
                    trials.register(_filler(f"{hid}-filler-{i}", hid))
                assert trials.count(hid) == ceiling
                spec = set_spec(ds, reg, trial_id=f"{hid}-over", hypothesis_id=hid)
                bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / hid, registry=trials, hypothesis_path=frozen)
                with pytest.raises(TrialBudgetExceededError):
                    bt.run()
                assert trials.get(f"{hid}-over") is None and trials.count(hid) == ceiling
            # a train-only H3 window is not counted and runs, against the draft itself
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
        assert document_status(H3_DOC) == STATUS_DRAFT
        assert document_status(ROOT / "docs" / "HYPOTHESIS_HX.md") == STATUS_MISSING
        assert (
            document_is_draft(H2_DOC) and document_is_draft(H3_DOC) and not document_is_draft(DEFAULT_HYPOTHESIS_PATH)
        )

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
        assert document_status(frozen_copy_of_h3(tmp_path)) == STATUS_FROZEN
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
        with pytest.raises(UnfrozenPreregistrationError, match="freeze"):
            guard_family_may_register("H3", H3_DOC, reads_validation=True, trial_id="t")
        guard_family_may_register("H3", H3_DOC, reads_validation=False)  # train-only: admitted
        guard_family_may_register("H1", DEFAULT_HYPOTHESIS_PATH, reads_validation=True)  # frozen: unchanged
        guard_family_may_register("H3", frozen_copy_of_h3(tmp_path), reads_validation=True)
        bare = tmp_path / "bare.md"
        bare.write_text("# test double\n", encoding="utf-8")
        guard_family_may_register("HX", bare, reads_validation=True)  # no block: as before
        guard_family_may_register("HX", tmp_path / "none.md", reads_validation=True)  # no document: as before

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
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H3.md"):
                Backtest(spec, synthetic_market(validation), artifacts_dir=tmp_path / "a", registry=trials).run()
            assert trials.count_all(all_splits=True) == 0
            # the same window under the frozen H1 document runs, and under a frozen copy of H3 too
            h1 = dataclasses.replace(spec, hypothesis_id="H1", trial_id="h1-val")
            Backtest(h1, synthetic_market(validation), artifacts_dir=tmp_path / "b", registry=trials).run()
            frozen = frozen_copy_of_h3(tmp_path)
            h3f = dataclasses.replace(spec, trial_id="h3-val-frozen")
            Backtest(
                h3f, synthetic_market(validation), artifacts_dir=tmp_path / "c", registry=trials, hypothesis_path=frozen
            ).run()
            assert trials.count("H1") == 1 and trials.count("H3") == 1
            # train-only under the draft runs
            train = random_walk_bars(30, seed=2, volume=Decimal("5000"))
            h3t = dataclasses.replace(
                make_spec(train, strategy="flat", variant="default", trial_id="h3-train"), hypothesis_id="H3"
            )
            Backtest(h3t, synthetic_market(train), artifacts_dir=tmp_path / "d", registry=trials).run()
            assert trials.count("H3") == 1 and trials.count("H3", all_splits=True) == 2


class TestDraftLock:
    def test_the_h3_draft_cannot_unlock_the_test_split(self, tmp_path: Path) -> None:
        assert document_is_draft(H3_DOC) and not document_is_draft(DEFAULT_HYPOTHESIS_PATH)
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, H3_DOC, marker_path=tmp_path / "m.json", opening_token="x")
        assert not (tmp_path / "m.json").exists()

    def test_a_document_without_a_block_is_not_a_draft_and_h1_still_unlocks(self, tmp_path: Path) -> None:
        doc = tmp_path / "H.md"
        doc.write_text("# no block\n", encoding="utf-8")
        assert not document_is_draft(doc)
        check_test_unlock(True, doc, marker_path=tmp_path / "m.json", opening_token="t")
        check_test_unlock(True, marker_path=tmp_path / "h1.json", opening_token="h1")  # H1: frozen, unchanged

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
