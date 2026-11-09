"""E-58: the closing record of the family search (docs/decisions/program_closure.md, 2026-11-08).

The user answered ``docs/decisions/h6_proposal.md`` §7 item 1 with «توقف، E-58» ("stop, E-58"): the search stops and the
platform stays. The tests pin what the record states and the code already enforces: the record and its companions (the
proposal's status block, the README and ``docs/BACKTEST_PROTOCOL.md`` §7 paragraphs), rule R1's ``count_all()`` 88 and
the 275 rows of a fresh registry with nothing under ``H5`` or any ``H6*`` id, the locked test split and its unwritten
single-opening marker, the absence of a sixth family's document and record, and the live flag's default; and the dated
E-57 block appended to the record's §9 (2026-11-08). No data, no ``CTS_DATA_DIR``, no network: every registry here is a
throwaway under ``tmp_path``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from cts.backtest.splits import ROOT, LockedTestSplitError, Splits, check_test_unlock
from cts.config.settings import Settings, load_settings
from cts.data.loader import SilverStore
from cts.validation.registry import bootstrap_registry

RECORD = ROOT / "docs" / "decisions" / "program_closure.md"
PROPOSAL = ROOT / "docs" / "decisions" / "h6_proposal.md"
README = ROOT / "README.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"
H6_DOC = ROOT / "docs" / "HYPOTHESIS_H6.md"
H6_RECORD = ROOT / "config" / "preregistration_h6.json"
#: The committed marker's path; ``tests/conftest.py`` points the code's default at ``tmp_path`` for every test.
OPENED_MARKER = ROOT / "config" / "test_split_opened.json"
STOP = "«توقف، E-58»"


def _text(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


class TestTheRecord:
    """The record states the decision in the user's words and the program's counts."""

    def test_the_status_line_and_the_decision(self) -> None:
        raw = RECORD.read_text(encoding="utf-8")
        assert raw.splitlines()[2].startswith("**Status: DECIDED (E-58, 2026-11-08).**")
        text = " ".join(raw.split())
        for phrase in (
            STOP,
            '("stop, E-58")',
            "«برای برنامه کدام مسیر را انتخاب می‌کنید؟»",
            "relayed and recorded by the orchestrator session",
            "**The search stops and the platform stays**",
            "Items 2–7 of the proposal's §7 are moot",
            "rule R1's count stays 88",
            "the test split stays locked",
        ):
            assert phrase in text, phrase

    def test_the_count_the_families_and_what_is_not_claimed(self) -> None:
        text = _text(RECORD)
        for phrase in (
            "**R1 — the count never resets.**",
            "`N` = 88** = 39 (H1) + 48 (H3) + 1 (H4) + 0 (H5)",
            "**275 rows across all splits** = 88 + 35 `H3-dev` + 83 `H4-dev` + 69 `H5-dev`",
            "the thirteenth takes the count to 101 and T2 to 0.01",
            "`config/test_split_opened.json` has never been written",
            "**What is not claimed.**",
            "stays unasked",
            "**E6 on the burn-in was not changed.**",
            "**`N` resumes at 88**",
            "**Any deletion is the user's decision, file by file; this record recommends none.**",
        ):
            assert phrase in text, phrase
        for record in ("gate_c.md", "bos_choch_closure.md", "gate_c_h3.md", "gate_c_h4.md", "gate_c_h5.md"):
            assert f"`docs/decisions/{record}`" in text, record

    def test_the_e57_addendum_follows_the_seven_items(self) -> None:
        """E-57 appended a dated block to §9; the items and the summary table above it stay as E-58 wrote them."""
        text = _text(RECORD)
        assert "| Open | E-57 (post-H5 hygiene, reserved by the proposal's §4) has not been started;" in text
        marker = "**E-57 (2026-11-08).**"
        assert text.index("7. **`docs/decisions/gate_c_h3.md` §5**") < text.index(marker)
        block = text[text.index(marker) :]
        for phrase in (
            "**Fixed:** item 1",
            "refuses **every** trial under `H5` and `H5-dev`, train-only included",
            "a fresh registry counts 88 / 275",
            "Item 4, `README.md`'s H4 clause",
            "**Stay as recorded:**",
            "a re-run of the script must still reproduce the JSON's `note`",
            "items 3 and 7, an erratum to `gate_c_h3.md` being the user's call",
            "items 5 and 6, the proposal's text",
        ):
            assert phrase in block, phrase

    def test_the_record_quotes_rule_r1_as_the_protocol_words_it(self) -> None:
        protocol = _text(PROTOCOL)
        hypothesis = _text(ROOT / "docs" / "HYPOTHESIS.md")
        record = _text(RECORD)
        for quoted, source in (
            ("Opening a new family never lowers the penalty.", protocol),
            ("so that opening a new family never lowers the multiple-testing penalty", protocol),
            ("DSR (T2) uses the full count with no exclusions", hypothesis),
        ):
            assert quoted in source and quoted in record, quoted


class TestTheCompanions:
    """The proposal's status block, the README paragraph and the protocol's §7 paragraph."""

    def test_the_proposals_status_block_carries_the_decision(self) -> None:
        head = _text(PROPOSAL)[:600]
        assert head.startswith("# Proposal — a sixth family after H5, or the end of the family search (2026-11-07)")
        assert "**Status: item 1 of section 7 DECIDED by the user on 2026-11-08: stop" in head
        assert STOP in head and "items 2–7 are moot" in head
        assert "`docs/decisions/program_closure.md` (E-58)" in head

    def test_the_readme_carries_the_closure_after_the_next_decision(self) -> None:
        text = _text(README)
        assert "**The program is closed (2026-11-08).**" in text and STOP in text
        assert text.index("**The next decision (2026-11-07).**") < text.index("**The program is closed (2026-11-08).**")
        paragraph = text[text.index("**The program is closed (2026-11-08).**") :][:900]
        for phrase in ("`docs/decisions/program_closure.md`", "`N` = 88", "test split", "Nothing is pre-registered"):
            assert phrase in paragraph, phrase

    def test_the_protocol_carries_the_closure_after_h5s(self) -> None:
        text = _text(PROTOCOL)
        marker = "**The closure of the program (E-58, 2026-11-08; `docs/decisions/program_closure.md`):**"
        assert text.index("**The closure of H5 (E-56, 2026-11-07;") < text.index(marker) < text.index("## 8.")
        paragraph = text[text.index(marker) :][:1200]
        for phrase in (STOP, "**88** validation-reading trials", "**275 rows across all splits**", "test split"):
            assert phrase in paragraph, phrase


class TestRegistry:
    """Rule R1's count after five families, restored from the committed files alone."""

    def test_a_fresh_registry_counts_88_and_275_with_no_h5_or_h6_row(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "trials.db") as reg:
            assert reg.count_all() == 88, "rule R1's N: nothing after H4's one decision run"
            assert reg.count_all(all_splits=True) == 88 + 35 + 83 + 69 == 275
            assert {f: reg.count(f) for f in ("H1", "H2", "H3", "H4", "H5")} == {
                "H1": 39,
                "H2": 0,
                "H3": 48,
                "H4": 1,
                "H5": 0,
            }
            ids = {t.hypothesis_id for t in reg.trials()}
            assert ids == {"H1", "H3", "H3-dev", "H4", "H4-dev", "H5-dev"}
            assert not [i for i in ids if i == "H5" or i.startswith("H6")], "nothing pre-registered after H5"
            assert not any(t.reads_validation for t in reg.trials("H5-dev"))
            assert [r.hypothesis_id for r in reg.preregistrations()] == ["H1", "H3", "H4"]
        with bootstrap_registry(tmp_path / "trials.db") as reg:
            assert reg.count_all() == 88 and reg.count_all(all_splits=True) == 275, "the import is idempotent"


class TestWhatStaysLocked:
    """The test split, the absence of a sixth family, and the live flag."""

    def test_the_marker_was_never_written_and_the_lock_refuses_a_test_split_window(self, tmp_path: Path) -> None:
        assert not OPENED_MARKER.exists(), "the test split has never been opened"
        test = Splits.load().test
        assert (test.start_utc, test.end_utc) == ("2025-06-01T00:00:00.000Z", "2026-10-15T23:59:59.999Z")
        store = SilverStore(tmp_path / "data")
        with pytest.raises(LockedTestSplitError, match="locked"):
            store.require_unlocked(test.start_ms, test.end_ms)
        with pytest.raises(LockedTestSplitError, match="locked"):
            check_test_unlock(False, marker_path=tmp_path / "m.json")
        # moved at E-57 from match="draft": the code reads H5's CLOSED status now, and a closed document never unlocks
        with pytest.raises(LockedTestSplitError, match="is CLOSED"):
            check_test_unlock(True, H5_DOC, marker_path=tmp_path / "m.json", opening_token="x")
        with pytest.raises(LockedTestSplitError, match="without the pre-registration document"):
            check_test_unlock(True, H6_DOC, marker_path=tmp_path / "m.json", opening_token="x")
        assert not (tmp_path / "m.json").exists() and not OPENED_MARKER.exists()

    def test_no_sixth_family_document_or_record_exists(self) -> None:
        assert not H6_DOC.exists() and not H6_RECORD.exists()
        assert not list((ROOT / "docs").glob("HYPOTHESIS_H6*")) and not list((ROOT / "config").glob("*h6*"))

    def test_live_trading_is_disabled_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in list(os.environ):
            if name.startswith("CTS_"):
                monkeypatch.delenv(name, raising=False)
        assert Settings.model_fields["live_trading_enabled"].default is False
        assert load_settings(env_file=None).live_trading_enabled is False
        assert "CTS_LIVE_TRADING_ENABLED=false" in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
