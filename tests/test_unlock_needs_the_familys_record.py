"""E-69: the test-split unlock needs the record of the document's own family (2026-11-11).

Since E-62 ``check_test_unlock`` refuses a pre-registration record of another family than the document's, before the
hash rule and before anything is written. A record that was missing, could not be read or named no family passed: at
Stage ≤ 4 nothing asked for a record, so the single-opening marker, the one file of the program that is written once
and never again, was written on a record that is not the family's, carrying no record hash or that record's. The E-62
block of ``docs/decisions/program_closure.md`` §9 pins it as open. Now such a record is refused at the same place, at
both stages, with or without an id. The hash rule stays Stage 5's.

The tests pin each kind of bad record refused with no marker written, the refusal coming before the hash rule, the
earlier refusals reading as they did and coming first, the loader and both harnesses refusing before a row is
registered, what a caller that passes no record gets, the family's own record still opening the split once on a
scratch marker that names the family and carries the record's hash, what the hash rule still leaves to Stage 5, the
program's marker absent, and the bootstrap's 88 / 275. No market data is read: the bars are synthetic, every registry
is a throwaway under ``tmp_path`` and every marker a scratch file.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_PREREGISTRATION_PATH,
    ROOT,
    LockedTestSplitError,
    Splits,
    check_test_unlock,
    hypothesis_sha256,
    read_test_split_opening,
)
from cts.data.loader import SilverStore
from cts.validation import families
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, undecided_document, undecided_family
from tests.harness_helpers import synthetic_market
from tests.synthetic import random_walk_bars
from tests.test_frozen_means_parsed import (
    STUB_REASON,
    TEST_SPLIT_DAY,
    _single,
    _test_split_set,
    _unlock_message,
)
from tests.test_portfolio_harness import registry_of, set_spec

#: the committed marker's path; ``tests/conftest.py`` points the code's default at ``tmp_path`` for every test
OPENED_MARKER = ROOT / "config" / "test_split_opened.json"
#: the end of every refusal of this rule
TAIL = (
    "and the single opening is recorded under the family whose document unlocks, with that family's own record (E-69)"
)
IDS = (None, UNDECIDED_ID, "HX-dev")


def _write(path: Path, content: str | bytes | None) -> Path:
    if isinstance(content, bytes):
        path.write_bytes(content)
    elif content is not None:
        path.write_text(content, encoding="utf-8")
    return path


def _bad_records(root: Path, sha: str) -> dict[str, tuple[Path, str]]:
    """Every kind of record that names no family: ``name → (record, what the refusal says it is)``. The ones that
    cannot be read end with the error's own words, so only their start is given (see :func:`_assert_refused`)."""
    root.mkdir(parents=True, exist_ok=True)
    directory = root / "a-directory.json"
    directory.mkdir()
    nameless = {"document": "HYPOTHESIS_HX.md", "sha256": sha}
    return {
        "missing": (root / "no-record.json", "does not exist"),
        "a-directory": (directory, "cannot be read (IsADirectoryError: "),
        "not-utf-8": (
            _write(root / "latin.json", b'{"hypothesis_family": "\xe9"}'),
            "cannot be read (UnicodeDecodeError: ",
        ),
        "not-json": (_write(root / "broken.json", "{hypothesis_family: HX"), "cannot be read (JSONDecodeError: "),
        "empty": (_write(root / "empty.json", ""), "cannot be read (JSONDecodeError: "),
        "not-an-object": (_write(root / "list.json", json.dumps(["HX", sha])), "is not a JSON object"),
        "no-family": (
            _write(root / "nameless.json", json.dumps(nameless)),
            "names no family (its hypothesis_family is missing or empty)",
        ),
        "an-empty-family": (
            _write(root / "blank.json", json.dumps({**nameless, "hypothesis_family": "  "})),
            "names no family (its hypothesis_family is missing or empty)",
        ),
        "a-null-family": (
            _write(root / "null.json", json.dumps({**nameless, "hypothesis_family": None})),
            "names no family (its hypothesis_family is missing or empty)",
        ),
    }


def _message(document: Path, record: Path, problem: str) -> str:
    return (
        f"the test split cannot be unlocked for family HX ({document}) with the pre-registration record {record}: "
        f"it {problem}, {TAIL}"
    )


def _assert_refused(
    refused: pytest.ExceptionInfo[LockedTestSplitError], document: Path, record: Path, said: str
) -> None:
    text = str(refused.value)
    if said.startswith("cannot be read ("):
        head, tail = _message(document, record, said).split(f", {TAIL}")
        assert text.startswith(head) and text.endswith(f"), {TAIL}") and "\n" not in text, text
    else:
        assert text == _message(document, record, said)


class TestTheRule:
    """``check_test_unlock``: a record that is missing, unreadable or names no family unlocks nothing."""

    def test_each_kind_is_refused_at_both_stages_with_and_without_an_id_and_nothing_is_written(
        self, tmp_path: Path
    ) -> None:
        document = undecided_document(tmp_path / "document")
        records = _bad_records(tmp_path / "records", hypothesis_sha256(document))
        marker = tmp_path / "m.json"
        calls = 0
        for record, said in records.values():
            for require_hash in (False, True):
                for hypothesis_id in IDS:
                    for write_marker in (True, False):
                        with pytest.raises(LockedTestSplitError) as refused:
                            check_test_unlock(
                                True,
                                document,
                                require_hash=require_hash,
                                record_path=record,
                                marker_path=marker,
                                opening_token="x",
                                hypothesis_id=hypothesis_id,
                                write_marker=write_marker,
                            )
                        _assert_refused(refused, document, record, said)
                        calls += 1
        assert calls == 9 * 2 * 3 * 2
        assert not marker.exists() and read_test_split_opening() is None and not OPENED_MARKER.exists()

    def test_the_refusal_comes_before_the_hash_rule(self, tmp_path: Path) -> None:
        """A record that names no family and carries the document's hash passed Stage 5 and wrote the marker; one with
        another hash, or none, was refused by the hash rule there. Each is refused by its family now."""
        document = undecided_document(tmp_path / "document")
        marker = tmp_path / "m.json"
        for name, sha in (("vouching", hypothesis_sha256(document)), ("stale", "0" * 64), ("short", "short")):
            record = _write(tmp_path / f"{name}.json", json.dumps({"sha256": sha}))
            with pytest.raises(LockedTestSplitError) as refused:
                check_test_unlock(True, document, require_hash=True, record_path=record, marker_path=marker)
            assert str(refused.value) == _message(
                document, record, "names no family (its hypothesis_family is missing or empty)"
            )
            assert "edited after registration" not in str(refused.value) and "no valid sha256" not in str(refused.value)
        missing = tmp_path / "none.json"
        with pytest.raises(LockedTestSplitError) as refused:
            check_test_unlock(True, document, require_hash=True, record_path=missing, marker_path=marker)
        assert str(refused.value) == _message(document, missing, "does not exist"), "not the hash rule's 'unreadable'"
        assert not marker.exists()

    def test_every_earlier_refusal_comes_first_and_reads_as_it_did(self, tmp_path: Path) -> None:
        """With a missing record beside each: the flag, the marker, the document's status, the decision, the id's
        family, the parser and another family's record are asked first, in their order, word for word."""
        missing = tmp_path / "no-record.json"
        marker = tmp_path / "m.json"
        with pytest.raises(LockedTestSplitError, match="the test split is locked"):
            check_test_unlock(False, record_path=missing, marker_path=marker)
        absent = tmp_path / "absent.md"
        with pytest.raises(LockedTestSplitError) as refused:
            check_test_unlock(True, absent, record_path=missing, marker_path=marker)
        assert str(refused.value) == f"the test split cannot be unlocked without the pre-registration document {absent}"
        draft = _write(
            tmp_path / "draft.md", '### 8.1 x\n\n```yaml\nhypothesis_family: HX\nregistered_utc: "DRAFT"\n```\n'
        )
        with pytest.raises(LockedTestSplitError) as refused:
            check_test_unlock(True, draft, record_path=missing, marker_path=marker)
        assert str(refused.value) == (
            f"{draft} is a draft (its §8.1 registered_utc is not set): an unfrozen pre-registration cannot unlock the "
            "test split (E-47; the freeze sets registered_utc and records the hash)"
        )
        double = _write(tmp_path / "double.md", "# test double\n")
        with pytest.raises(LockedTestSplitError, match=r"has no §8.1 block and is not a pre-registration: .* \(E-61;"):
            check_test_unlock(True, double, record_path=missing, marker_path=marker)
        for decided in ("HYPOTHESIS.md", "HYPOTHESIS_H3.md", "HYPOTHESIS_H4.md"):
            with pytest.raises(LockedTestSplitError, match="it is decided FAIL .* never opens the test split"):
                check_test_unlock(True, ROOT / "docs" / decided, record_path=missing, marker_path=marker)
        document = undecided_document(tmp_path / "document")
        with pytest.raises(LockedTestSplitError) as refused:
            check_test_unlock(True, document, record_path=missing, marker_path=marker, hypothesis_id="HY")
        assert str(refused.value) == (
            f"the test split cannot be unlocked for family HY with {document}: it declares family HX and does not "
            "govern that family; only the family's own frozen pre-registration can unlock the test split (E-61)"
        )
        stub = _write(
            tmp_path / "stub.md", '### 8.1 x\n\n```yaml\nhypothesis_family: HX\nregistered_utc: "2026-11-09"\n```\n'
        )
        for hypothesis_id in (None, UNDECIDED_ID):
            with pytest.raises(LockedTestSplitError) as refused:
                check_test_unlock(True, stub, record_path=missing, marker_path=marker, hypothesis_id=hypothesis_id)
            assert str(refused.value) == _unlock_message(stub, STUB_REASON)
        with pytest.raises(LockedTestSplitError) as refused:  # E-62's refusal, as it reads, for a record of H1
            check_test_unlock(True, document, record_path=DEFAULT_PREREGISTRATION_PATH, marker_path=marker)
        assert str(refused.value) == (
            f"the test split cannot be unlocked for family HX ({document}) with the pre-registration record "
            f"{DEFAULT_PREREGISTRATION_PATH}: it is the record of family H1, and the single opening is recorded "
            "under the family whose document unlocks, with that family's own record (E-62)"
        )
        assert not marker.exists() and not OPENED_MARKER.exists()


class TestTheCallers:
    """The loader, both harnesses and a caller that passes no record."""

    def test_the_loader_refuses_it_at_both_stages(self, tmp_path: Path) -> None:
        document = undecided_document(tmp_path / "document")
        test = Splits.load().test
        records = _bad_records(tmp_path / "records", hypothesis_sha256(document))
        for name in ("missing", "not-json", "no-family"):
            record, said = records[name]
            for stage5 in (False, True):
                store = SilverStore(
                    tmp_path / "data",
                    unlock_test=True,
                    hypothesis_path=document,
                    preregistration_path=record,
                    require_hypothesis_hash=stage5,
                )
                with pytest.raises(LockedTestSplitError) as refused:
                    store.require_unlocked(test.start_ms, test.end_ms)
                _assert_refused(refused, document, record, said)
        # the loader's default record is H1's: refused as another family's, as since E-62
        default = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=document)
        with pytest.raises(LockedTestSplitError, match="it is the record of family H1"):
            default.require_unlocked(test.start_ms, test.end_ms)
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()

    @pytest.mark.parametrize("given", ["no-record-given", "missing", "no-family"])
    def test_both_harnesses_refuse_it_before_a_row_is_registered(self, tmp_path: Path, given: str) -> None:
        """A harness given no record takes the family map's, ``config/preregistration_hx.json`` for ``HX``, which
        does not exist: until E-69 the run was registered and wrote the opening marker."""
        document = undecided_document(tmp_path / "document")
        default = families.governing_paths(UNDECIDED_ID).record
        assert default == ROOT / "config" / "preregistration_hx.json" and not default.exists()
        if given == "no-record-given":
            record, said, governing = default, "does not exist", {"hypothesis_path": document}
        else:
            record, said = _bad_records(tmp_path / "records", hypothesis_sha256(document))[given]
            governing = {"hypothesis_path": document, "preregistration_path": record}
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        ds = _test_split_set()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            single = Backtest(
                dataclasses.replace(_single(bars, "e69-single"), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "single",
                registry=trials,
                **governing,
            )
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="e69-set", hypothesis_id="HX-dev", unlock_test=True)
            portfolio = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "set", registry=trials, **governing)
            for bt in (single, portfolio):
                assert bt.preregistration_path == record
                with pytest.raises(LockedTestSplitError) as refused:
                    bt.run()
                _assert_refused(refused, document, record, said)
            assert trials.count_all(all_splits=True) == 0 and trials.trials(status="running") == []
        assert read_test_split_opening() is None and not OPENED_MARKER.exists()
        assert not (tmp_path / "single").exists() and not (tmp_path / "set").exists()

    def test_a_call_with_no_record_takes_h1s_and_is_refused_as_before(self, tmp_path: Path) -> None:
        document = undecided_document(tmp_path / "document")
        for hypothesis_id in IDS:
            with pytest.raises(LockedTestSplitError, match="it is the record of family H1, .* \\(E-62\\)$"):
                check_test_unlock(True, document, marker_path=tmp_path / "m.json", hypothesis_id=hypothesis_id)
        assert not (tmp_path / "m.json").exists()

    def test_the_cli_and_the_campaigns_hand_over_the_familys_record(self, hx_governed: tuple[Path, Path]) -> None:
        """``python -m cts.backtest`` and the H3 campaign pass the family map's record of the id, the same one the
        harnesses default to; under the governed test family that is the copy's own record."""
        _, record = hx_governed
        assert families.governing_paths(UNDECIDED_ID).record == record
        for path in ("cts/backtest/__main__.py", "scripts/experiments/run_h3_campaign.py"):
            assert "preregistration_path=governing.record" in (ROOT / path).read_text(encoding="utf-8"), path


class TestTheFamilysOwnRecord:
    """The record of the document's family still opens the split once, and the hash rule is still Stage 5's."""

    def test_it_opens_the_split_once_and_the_marker_names_the_family_and_carries_the_records_hash(
        self, tmp_path: Path
    ) -> None:
        document, record = undecided_family(tmp_path / "document")
        sha = hypothesis_sha256(document)
        for hypothesis_id in IDS:
            for require_hash in (False, True):
                marker = tmp_path / f"m-{hypothesis_id}-{require_hash}.json"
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
                assert not marker.exists(), "deferred: nothing written"
                check_test_unlock(
                    True,
                    document,
                    require_hash=require_hash,
                    record_path=record,
                    marker_path=marker,
                    opening_token="x",
                    hypothesis_id=hypothesis_id,
                )
                opening = read_test_split_opening(marker)
                assert opening is not None and opening.hypothesis_id == UNDECIDED_ID and opening.opening_token == "x"
                assert opening.document_sha256 == sha == opening.record_sha256
                assert json.loads(record.read_text(encoding="utf-8"))["sha256"] == opening.record_sha256
                with pytest.raises(LockedTestSplitError, match="opened once already"):
                    check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token="y")
        bars = random_walk_bars(30, seed=2, start_ms=TEST_SPLIT_DAY, volume=Decimal("5000"))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            result = Backtest(
                dataclasses.replace(_single(bars, "e69-own"), unlock_test=True),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "own",
                registry=trials,
                hypothesis_path=document,
                preregistration_path=record,
            ).run()
            assert result.status == "completed" and trials.count(UNDECIDED_ID, all_splits=True) == 1
        opening = read_test_split_opening()
        assert opening is not None and opening.opening_token == "e69-own" and opening.hypothesis_id == UNDECIDED_ID
        assert opening.record_sha256 == sha and not OPENED_MARKER.exists()

    def test_what_the_hash_rule_still_leaves_to_stage_5(self, tmp_path: Path) -> None:
        """Left open, as the record says: the family's own record is asked for no hash at Stage ≤ 4. One without a
        valid hash, or with another document's, unlocks there, and the marker carries that hash, or none."""
        document = undecided_document(tmp_path / "document")
        for name, sha, recorded, stage5 in (
            ("no-hash", None, None, "no valid sha256"),
            ("stale-hash", "0" * 64, "0" * 64, "edited after registration"),
        ):
            payload = {"hypothesis_family": UNDECIDED_ID, **({"sha256": sha} if sha else {})}
            record = _write(tmp_path / f"{name}.json", json.dumps(payload))
            marker = tmp_path / f"{name}-m.json"
            with pytest.raises(LockedTestSplitError, match=stage5):
                check_test_unlock(True, document, require_hash=True, record_path=record, marker_path=marker)
            assert not marker.exists()
            check_test_unlock(True, document, record_path=record, marker_path=marker, opening_token=name)
            opening = read_test_split_opening(marker)
            assert opening is not None and opening.hypothesis_id == UNDECIDED_ID
            assert opening.record_sha256 == recorded and opening.document_sha256 == hypothesis_sha256(document)


class TestNothingElseMoves:
    def test_the_programs_marker_has_never_been_written(self) -> None:
        assert not OPENED_MARKER.exists()

    def test_a_fresh_bootstrap_counts_88_and_275(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "trials.db") as trials:
            assert (trials.count_all(), trials.count_all(all_splits=True)) == (88, 275)

    def test_the_real_records_name_their_families(self) -> None:
        """What a real unlock would be given: each family's record names its family, so the rule refuses none of
        them for its family (H1, H3 and H4 are refused earlier, as decided)."""
        for family in ("H1", "H3", "H4"):
            record = families.governing_paths(family).record
            assert json.loads(record.read_text(encoding="utf-8"))["hypothesis_family"] == family


#: the five tests the rule moved at E-69, each with its reason where it sits (the names stay)
MOVED = (
    ("test_frozen_means_parsed.py", "test_the_marker_names_the_family_the_document_declares"),
    ("test_harness_failure_paths.py", "test_single_symbol_family_ceiling"),
    ("test_harness_failure_paths.py", "test_symbol_set_duplicate_trial_id_and_ceiling"),
    ("test_splits.py", "test_hash_mismatch_raises"),
    ("test_splits.py", "test_unlock_without_document_or_with_hash_mismatch_stays_locked"),
)


def test_the_moved_pins_carry_their_reason() -> None:
    for name, test in MOVED:
        source = (ROOT / "tests" / name).read_text(encoding="utf-8")
        assert source.count(f"def {test}(") == 1, test
        body = source.split(f"def {test}(", 1)[1].split("\n    def ", 1)[0]
        assert "Moved at E-69" in body, f"{test} says why it moved, where it sits"


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
#: the closing record up to the E-69 block, as E-68 left it (the E-68 block is its last), with the blank line between
CLOSURE_BEFORE_E69_SHA256 = "375ad08ecdeddd3655892dc3ec977578037e5ad2ce3a3c42c1dd735f45d008a6"


class TestTheClosingRecordTheProtocolAndTheDocstrings:
    """The dated E-69 block of docs/decisions/program_closure.md §9, the protocol's paragraph and the docstrings."""

    def test_the_e69_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-69 (2026-11-11).**"
        assert raw.count(marker) == 1 and raw.index("**E-68 (2026-11-11).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E69_SHA256
        # Moved at E-70: this pinned that the E-69 block was the record's last. The E-70 block is appended after it
        # (pinned in tests/test_run_directories_deleted.py), so the E-69 block now ends, as it ended, just before
        # that one.
        after = raw.index("**E-70 (2026-11-11).**")
        assert raw[:after].rstrip().endswith("a fresh registry counts 88 / 275."), "the block ends where it ended"
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "The test-split unlock needs the record of the document's own family; a tightening",
            '"A record that is missing or names no family is not refused at Stage ≤ 4, and the marker then carries no '
            "record hash, or that record's (pinned as open).\"",
            "the one file of the program that is written once and never again",
            "**Who recorded it.** The E-62 session, in that block",
            'the owner said **«کار های باقی مانده را انجام بده تا تمام شود»** ("do the remaining tasks until it is '
            'finished")',
            "relayed by the orchestrator session",
            "**It was not used in the record.** `config/test_split_opened.json` has never been written.",
            "after every earlier refusal, which keep their order and their messages word for word, and before the "
            "hash rule; at both stages, with or without a hypothesis id, before anything is written",
            "The record given must exist and name the family the unlocking document declares.",
            "**The callers.** The loader's default record is H1's",
            "the map gives `config/preregistration_hx.json`, which does not exist, and such a run is now refused "
            "before its trial is registered",
            "**The measures**, on main `0b03fe9` in a detached scratch checkout, before anything was changed",
            "(1491 passed, 5 skipped). 152 unlock calls reached the record check: 83 with the record of the "
            "document's family",
            "57 with another family's (all refused by E-62's rule, none wrote)",
            "6 with a record that did not exist (5 passed, of which 3 wrote a scratch marker with no record hash",
            "6 with a record that names no family (3 passed and wrote a scratch marker carrying that record's hash",
            "none with a record that cannot be read",
            "The 12 calls of the last two kinds came from five tests, the prediction",
            "the suite failed in exactly those five (1515 passed, 5 failed, 5 skipped)",
            "E-68's \"the block is the record's last\" in `tests/test_gate_c_errata.py`",
            "**What it leaves open.** The hash rule stays Stage 5's",
            "its `document` field is not compared with the document that unlocks",
            "**Nothing above this block changes.** The E-62 block stays as written",
            "are superseded here",
        ):
            assert phrase in block, phrase
        assert all(f"`{sha}`" in block for sha in ("0b03fe9", "ee45aa1", "820911e"))
        for name, test in MOVED:
            assert f"`tests/{name}::" in block or f"::{test}`" in block, test
            assert test in block, test

    def test_the_record_above_the_block_is_e68s(self) -> None:
        """The prefix is the record as E-68 left it, byte for byte, plus the one blank line before the block."""
        raw = CLOSURE.read_text(encoding="utf-8")
        before = raw[: raw.index("**E-69 (2026-11-11).**")]
        assert before.endswith("a fresh registry counts 88 / 275.\n\n")
        assert hashlib.sha256(before[:-1].encode("utf-8")).hexdigest() == (
            "b731dd075642046aab4d811d47069b061c16f8dfc077b308e2a8b7e492416827"
        ), "the record of E-68's tip"
        e62 = " ".join(before[before.index("**E-62 (2026-11-10).**") :].split())
        assert "A record that is missing or names no family is not refused at Stage ≤ 4" in e62, "stays as written"

    def test_the_moved_record_pin_carries_its_reason(self) -> None:
        moved = (ROOT / "tests" / "test_gate_c_errata.py").read_text(encoding="utf-8")
        assert "Moved at E-69: this pinned that the E-68 block was the record's last." in moved

    def test_the_protocol_states_the_rule(self) -> None:
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        lock = protocol[protocol.index("**Test-split lock (plan E-10; E-38; E-47).**") :]
        lock = lock[: lock.index("## 6. Statistics")]
        paragraph = lock[lock.index("**The record must be the family's own (E-69, 2026-11-11).**") :]
        for phrase in (
            "Since E-69 `check_test_unlock` refuses a record that is missing, cannot be read (not a file, not UTF-8, "
            "not JSON, not a JSON object) or names no family, as it refuses a record of another family",
            "after every earlier refusal and before the hash rule, at both stages, with or without a hypothesis id, "
            "before anything is written",
            'The sentence above that such a record "is not" refused is superseded.',
            "a harness given no record takes the family map's record for its id, so a run under a family that has "
            "none is refused",
            "The hash rule stays Stage 5's",
        ):
            assert phrase in paragraph, phrase
        assert "a record that is missing or names no family is not" in lock, "E-62's sentence stays as written"

    def test_the_docstrings_say_the_rule(self) -> None:
        from cts.backtest import harness, splits

        for text in (
            splits.__doc__,
            splits.check_test_unlock.__doc__,
            splits.OpeningRecord.__doc__,
            splits._record_family.__doc__,
            harness.Backtest._guard_test_split.__doc__,
        ):
            assert text is not None and "E-69" in " ".join(text.split()), text
        unlock = " ".join((splits.check_test_unlock.__doc__ or "").split())
        assert "Since E-69 the record must be **the document's family's own**" in unlock
        assert "is not refused here" not in unlock
