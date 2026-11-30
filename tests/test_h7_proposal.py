"""The proposal for a seventh family (docs/decisions/h7_proposal.md, 2026-11-20): what it says about the code, pinned.

The proposal is for the owner's decision and pre-registers nothing. Four things are pinned here.

1. **The gap of its section 1 item 6, as the code has it today, pinned as open.** A window after the test split
   overlaps no split, so the loader's lock does not see it, rule R1 does not count it (no validation read), and the
   family guard admits it as a train-only trial: under an id with no document and under a decided id alike; only a
   withdrawn or closed document refuses it. A forward run whose warm-up reaches back into the test split is refused
   by the lock, which is why the proposal's earliest clean start is 2027-02-01. Whoever builds the forward-data guard
   of the proposal's section 5.1 item 1 moves these pins, each with its reason. E-72 built it (2026-11-21) and moved
   the one that failed, the loader's, with its "Moved at E-72" reason; ``tests/test_forward_data_guard.py`` pins
   the guard.
2. **Nothing is pre-registered for H7**, and every committed trial row ends before the test split starts. Since E-75
   (2026-11-25) H7 is opened, and still nothing is pre-registered for it until its freeze. Since E-78 its document,
   ``docs/HYPOTHESIS_H7.md``, is a draft, which pre-registers nothing until it is frozen.
3. **The evidence.** The figures the proposal quotes from ``power_forward_h7.txt`` are in that file, and its
   closed-form part (the registry's inputs, the windows' standard errors and T1, and T2 and T11 at the proposal's
   counts) is recomputed here with the script's own functions, which call the gate's. The simulations are not run
   again: a seeded run takes about 15 s, and a printed last digit could depend on the platform's linear algebra.
4. **The owner's answer to item 1 (H7 proposal (3), 2026-11-20).** The dated block appended at the file's end:
   «نه، توقف» ("no, stop"), relayed and recorded by the orchestrator session; what follows from it; and that item 2,
   the forward-data guard, is not decided. The text above the block is the proposal as committed in H7 proposal (2),
   pinned by its SHA-256. No earlier assertion pinned the file's end, so none moves.

No data, no ``CTS_DATA_DIR``, no network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
from pathlib import Path
from types import ModuleType

import pytest

from cts.backtest.splits import (
    STATUS_DRAFT,
    ClosedFamilyError,
    ForwardDataError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    document_status,
    guard_family_may_register,
)
from cts.core.time import parse_utc
from cts.data.loader import SilverStore
from cts.validation.families import governing_paths, hypothesis_document_for
from cts.validation.hypothesis_doc import load_preregistered
from cts.validation.registry import registered_trial_files

ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = ROOT / "docs" / "decisions" / "h7_proposal.md"
EVIDENCE_DIR = ROOT / "docs" / "decisions" / "h7_proposal_evidence"
SCRIPT = EVIDENCE_DIR / "power_forward_h7.py"
EVIDENCE = EVIDENCE_DIR / "power_forward_h7.txt"
FORWARD_START = parse_utc("2027-02-01T00:00:00.000Z")
FORWARD_END = parse_utc("2030-01-31T23:59:59.999Z")
DAY_MS = 24 * 3600 * 1000
#: the dated block of the owner's answer to item 1, and the SHA-256 of the text above it: the file as H7 proposal (2)
#: committed it (db70232), byte for byte
DECISION = "**Item 1 decided (2026-11-20).**"
PROPOSAL_BEFORE_DECISION_SHA256 = "0d82e6ca00e57d42b5640c8afc3de21246579438d0f955ee815425a05ce44f6e"
#: the dated block of item 2, decided and built at E-72 (2026-11-21), appended after it
ITEM_TWO = "**Item 2 decided and built (2026-11-21, E-72).**"


def _text(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("power_forward_h7", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheForwardGap:
    """Pinned as open (the proposal's section 1 item 6): moved by the forward-data guard of its section 5.1 item 1.

    Moved at E-72 (2026-11-21): the guard is built. One test failed and is moved (the loader's). The other three hold
    as they were: no split overlaps a window after the test split (E-72 adds none), the family guard takes no window
    and admits train-only trials as before (the forward refusal sits beside it in both harnesses), and the proposal's
    sentences are the proposal's.
    """

    def test_a_window_after_the_test_split_overlaps_no_split(self) -> None:
        splits = Splits.load()
        assert splits.test.end_utc == "2026-10-15T23:59:59.999Z"
        for start in (splits.test.end_ms + 1, FORWARD_START):
            assert splits.overlapping(start, FORWARD_END) == ()
            assert not splits.touches_test(start, FORWARD_END)

    def test_the_lock_sees_it_only_when_the_span_reaches_back_into_the_test_split(self, tmp_path: Path) -> None:
        """Moved at E-72: this pinned that the loader admitted a window after the test split (from 2027-02-01, and
        with 108 days of warm-up from 2026-10-16) and refused one only when its warm-up reached back into the test
        split. Since E-72 the loader refuses every window that ends after the test split's end
        (:class:`ForwardDataError`, its message citing E-72), and a span that reaches back into the test split meets
        the lock's own refusal first, word for word as before. The name stays: E-72 (1) names it among the two
        failures the probe predicted."""
        store = SilverStore(tmp_path / "data")
        for start in (FORWARD_START, Splits.load().test.end_ms + 1):  # the window alone; 108 days of warm-up
            with pytest.raises(ForwardDataError, match=r"\(E-72"):
                store.require_unlocked(start, FORWARD_END)
        with pytest.raises(LockedTestSplitError, match="locked") as caught:
            store.require_unlocked(FORWARD_START - 120 * DAY_MS, FORWARD_END)  # a warm-up from 2026-10-04
        assert not isinstance(caught.value, ForwardDataError), "the lock's refusal comes first"

    def test_the_family_guard_admits_it_as_a_train_only_trial(self) -> None:
        """Moved at E-75: this pinned the guard of a never-opened H7. The owner opened H7 on 2026-11-25, and it has no
        document until its freeze, so every assertion holds as it was: its train-only trials are admitted and a
        validation read under it is refused because its document does not exist. The name stays.

        Moved at E-78: this pinned that H7 had no document, so that its validation read was refused because the
        document "does not exist". E-78 writes ``docs/HYPOTHESIS_H7.md`` as a draft (the proposal's §5.1 item 3), so
        the read is refused, under ``H7`` and ``H7-dev`` alike, because the document is a draft ("is a DRAFT"); the
        train-only trials are admitted as before (``tests/test_h7_document.py``)."""
        for hypothesis_id in ("H7", "H7-dev", "H1", "H3", "H4"):
            # no validation read, so no frozen document is asked for and a decided family does not refuse
            guard_family_may_register(hypothesis_id, hypothesis_document_for(hypothesis_id), reads_validation=False)
        assert document_status(hypothesis_document_for("H7")) == STATUS_DRAFT
        for hypothesis_id in ("H7", "H7-dev"):
            with pytest.raises(UnfrozenPreregistrationError, match="is a DRAFT"):
                guard_family_may_register(hypothesis_id, hypothesis_document_for(hypothesis_id), reads_validation=True)
        with pytest.raises(WithdrawnFamilyError):
            guard_family_may_register("H2", hypothesis_document_for("H2"), reads_validation=False)
        with pytest.raises(ClosedFamilyError):
            guard_family_may_register("H5", hypothesis_document_for("H5"), reads_validation=False)

    def test_the_proposal_states_the_gap(self) -> None:
        text = _text(PROPOSAL)
        for phrase in (
            "**Nothing in the code protects the data after the test split.**",
            "A window after it overlaps no split (`Splits.overlapping` returns nothing)",
            "`tests/test_h7_proposal.py` pins this as open.",
            "**One thing is recommended either way: protect the forward data in code**",
        ):
            assert phrase in text, phrase


class TestNothingIsPreregistered:
    def test_no_document_record_or_configuration_for_h7(self) -> None:
        """Moved at E-75: this pinned that nothing was pre-registered for H7 while it was not opened. The owner opened
        H7 on 2026-11-25 (the proposal's block of that date), and E-75 writes no document, record or configuration for
        it, so the assertions hold as they were: they now pin that nothing is pre-registered for the opened H7 before
        the tasks that write its document and freeze it. Whoever writes ``docs/HYPOTHESIS_H7.md`` moves this pin.

        Moved at E-78: this pinned that no ``docs/HYPOTHESIS_H7*`` existed. E-78 writes ``docs/HYPOTHESIS_H7.md`` as a
        draft, so it now pins that the one H7 document is that draft, to the text and to the parser, and that nothing
        is pre-registered: no record ``config/preregistration_h7.json`` and no configuration file named for H7 until the
        freeze (``tests/test_h7_document.py``). The name stays: E-75 (2) names it."""
        assert [p.name for p in (ROOT / "docs").glob("HYPOTHESIS_H7*")] == ["HYPOTHESIS_H7.md"]
        document = hypothesis_document_for("H7")
        assert document_status(document) == STATUS_DRAFT and not load_preregistered(document).is_frozen
        assert not governing_paths("H7").record.exists()
        assert not list((ROOT / "config").rglob("*h7*"))

    def test_every_committed_row_ends_before_the_test_split(self) -> None:
        test_start = Splits.load().test.start_ms
        rows: list[dict[str, object]] = []
        for file in registered_trial_files():
            raw = json.loads(file.read_text(encoding="utf-8"))
            rows += raw["trials"] if isinstance(raw, dict) else raw
        assert len(rows) == 275
        assert sum(1 for row in rows if row.get("reads_validation")) == 88
        assert max(int(str(row["window_end_ms"])) for row in rows) < test_start

    def test_the_proposal_says_so(self) -> None:
        text = _text(PROPOSAL)
        for phrase in (
            "**Status: for the owner's decision (section 8). Nothing here is pre-registered:",
            "rule R1's count is 88, a fresh registry counts 88 / 275, and the test split is locked.",
            "**Do not open H7 now: stop, as the record stands**",
        ):
            assert phrase in text, phrase


class TestTheEvidence:
    def test_the_command_line_is_the_first_line(self) -> None:
        first = EVIDENCE.read_text(encoding="utf-8").splitlines()[0]
        assert first == (
            "# command: .venv/bin/python docs/decisions/h7_proposal_evidence/power_forward_h7.py "
            "> docs/decisions/h7_proposal_evidence/power_forward_h7.txt (from the repository root)"
        )

    @pytest.mark.parametrize(
        ("in_the_proposal", "evidence_label", "cells"),
        [
            ("told from zero with even odds after 3.8 years", "        1.0 |", "3.8 |     7.8 |    17.4 |    25.1"),
            ("probability 0.4 to 0.7 %", "A PASS at R36, V window", "|   0.0% |   0.0% |   0.7% |"),
            ("probability 0.4 to 0.7 %", "A PASS at R36, V registry", "|   0.0% |   0.0% |   0.4% |"),
            (
                "29 % at a true Sharpe of 1, 2.4 % at a true Sharpe of 0",
                "A small live at R24",
                "|   2.4% |  10.4% |  29.0% |",
            ),
            ("**11.0 – 22.0 %**", "A small live, E6 on dev first (ρ 0.84)", "|   0.1% |   1.3% |  11.0% |"),
            ("**11.0 – 22.0 %**", "A small live, E6 on dev first (ρ 0.96)", "|   0.3% |   4.4% |  22.0% |"),
            ("33.7 % at a true Sharpe of 1 and 2.5 % at 0", "B small live at R12", "|   2.5% |  11.6% |  33.7% |"),
            (
                "a true Sharpe of 1 fires it **24 to 62 %**",
                "development window, ρ 0.84",
                "|  97.9% |  87.4% |  62.2% |",
            ),
            (
                "a true Sharpe of 1 fires it **24 to 62 %**",
                "development window, ρ 0.96",
                "|  87.0% |  58.2% |  24.3% |",
            ),
            (
                "nineteen years in twenty end above −8.2 %",
                "normal    |         5% |     10% |     0.0",
                "| +0.0% | -8.2% |",
            ),
            ("is reached in 3.4 % of years", "normal    |         5% |     10% |     0.0", "|       3.4% |"),
            ("gate needs a measured **2.41**", "R36 the gate on 36 months", "SR > 2.41; with V registry SR > 2.54)"),
            (
                "would still need 1.86 to 1.94 on 36",
                "      forward, 36 months",
                "V registry  1.94 (E[max] 0.99) | V window  1.86",
            ),
            ("on 108 days of warm-up", "    2027-02-01 (108 days of warm-up", "2026-10-16 → 2027-01-31)"),
        ],
    )
    def test_the_quoted_figures_are_in_the_evidence(
        self, in_the_proposal: str, evidence_label: str, cells: str
    ) -> None:
        assert in_the_proposal in _text(PROPOSAL)
        lines = [
            line
            for line in EVIDENCE.read_text(encoding="utf-8").splitlines()
            if line.startswith(evidence_label) or line.lstrip().startswith(evidence_label.strip())
        ]
        assert any(cells in line for line in lines), (evidence_label, lines)

    def test_the_closed_form_part_is_recomputed(self) -> None:
        script = _script()
        evidence = EVIDENCE.read_text(encoding="utf-8")
        n_r1, n_full, sd, skew, kurt = script.registry_inputs()
        assert (n_r1, n_full, f"{sd:.3f}", f"{skew:.2f}", f"{kurt:.1f}") == (88, 47, "0.627", "-0.13", "15.8")
        assert (script.N_FORWARD, script.N_WITH_TEST, script.N_CEILING) == (99, 104, 108)
        periods = script.PERIODS
        year = float(periods)
        assert f"{script.se_of(year):.2f}" == "1.00" and math.isclose(1.96 * script.se_of(year), 1.96)
        lines = {
            "forward, 12 months": (1.0 * year, "|  1.00 | 1.00 |     1.96 |      2.53"),
            "forward, 24 months": (2.0 * year, "|  2.00 | 0.71 |     1.39 |      1.79"),
            "forward, 36 months": (3.0 * year, "|  3.00 | 0.58 |     1.13 |      1.46"),
        }
        for label, (hours, cells) in lines.items():
            recomputed = (
                f"|  {hours / periods:.2f} | {script.se_of(hours):.2f} | {1.96 * script.se_of(hours):8.2f} | "
                f"{script.required_t11(99, hours):9.2f}"
            )
            assert recomputed == cells
            assert f"{label:59s} {cells}" in evidence
        for n, hours, registry, window in ((99, 3.0 * year, "2.54", "2.41"), (104, 3.0 * year, "2.94", "2.82")):
            assert f"{script.required_t2(n, sd**2 / periods, skew, kurt, hours):.2f}" == registry
            assert f"{script.required_t2(n, 1.0 / hours, skew, kurt, hours):.2f}" == window
        # the decision window at N = 89 and 100, as docs/decisions/h6_proposal_evidence/power_dsr_h6.txt (A) has them
        decision_hours = 1581 * 24
        assert f"{script.required_t2(89, sd**2 / periods, skew, kurt, decision_hours):.2f}" == "2.35"
        assert f"{script.required_t2(100, sd**2 / periods, skew, kurt, decision_hours):.2f}" == "2.38"


class TestTheOwnersAnswerToItemOne:
    """H7 proposal (3): the block appended on the owner's «نه، توقف» ("no, stop"), 2026-11-20."""

    def test_the_text_above_the_block_is_the_proposal_as_committed(self) -> None:
        raw = PROPOSAL.read_text(encoding="utf-8")
        assert raw.count(DECISION) == 1
        above = raw[: raw.index("\n---\n\n" + DECISION)]
        assert hashlib.sha256(above.encode("utf-8")).hexdigest() == PROPOSAL_BEFORE_DECISION_SHA256

    def test_the_block_is_the_files_last(self) -> None:
        """Moved at E-72: this pinned that the block of 2026-11-20 was the file's last. The block of item 2, decided
        and built at E-72 (2026-11-21), follows it, so this now pins that the block ends where it ended: the text up
        to the E-72 block ends with its last sentence and one blank line, with no heading or rule in between. The
        name stays: H7 proposal (3) names it."""
        raw = PROPOSAL.read_text(encoding="utf-8")
        start = raw.index(DECISION)
        assert raw.index("## 8. Decisions needed from the owner") < start
        assert raw.count(ITEM_TWO) == 1 and start < raw.index(ITEM_TWO)
        block = raw[start : raw.index(ITEM_TWO)]
        assert "\n#" not in block and "\n---" not in block
        assert block.endswith("pins\nthe text above it by its SHA-256.\n\n")

    def test_the_owners_words_the_date_and_what_follows(self) -> None:
        block = _text(PROPOSAL)
        block = block[block.index(DECISION) :]
        for phrase in (
            'On 2026-11-20 (UTC) the owner answered item 1 of section 8 ("Open H7 at all?")',
            '**«نه، توقف»** ("no, stop")',
            "relayed and recorded by the orchestrator session",
            "**H7 is not opened**",
            "no `docs/HYPOTHESIS_H7.md` is drafted, no `config/preregistration_h7.json` is written",
            "no trial is registered under `H7` or `H7-dev`",
            "Rule R1's count stays **88**, a fresh registry counts **88 / 275**, and the test split stays locked.",
            "Items 3 to 6 of section 8 are moot",
            "Nothing above this block changes",
        ):
            assert phrase in block, phrase

    def test_item_two_is_open(self) -> None:
        """As the block of 2026-11-20 says it, of its date; since E-72 the block after it records item 2 decided and
        built (``tests/test_forward_data_guard.py``)."""
        block = _text(PROPOSAL)
        block = block[block.index(DECISION) :]
        for phrase in (
            "**Item 2, the forward-data guard of section 5.1 item 1, is not decided**",
            "the owner has not answered it, and nothing is built.",
            "Until it is decided or built, no session fetches, opens or reads a bar after 2026-10-15",
            "the re-run of the 2026-10 backfill that `docs/DATA_NOTES.md` §5 lists included",
        ):
            assert phrase in block, phrase
