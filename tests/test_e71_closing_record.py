"""E-71: the dated block of the closing record (``docs/decisions/program_closure.md`` §9).

The owner's task prompt closed ``docs/decisions/`` to the task, so the record of E-71 was kept outside it. On
2026-11-18 the owner was asked whether the block should be appended, with the statement that it needs that limit
lifted for this one file and for an appended block only, and answered «اضافه کن» ("add it"). The block is appended
after E-70's and nothing above it changed. These tests pin that, hold every figure the block states against the
committed evidence it comes from, and check that the one pin the block moves carries its reason.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cts.config.loader import OPT_IN_RISK_LIMIT_KEYS, load_yaml

ROOT = Path(__file__).resolve().parent.parent
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
EVIDENCE = ROOT / "docs" / "e71" / "evidence"
#: the closing record up to the E-71 block, as E-70 left it (the E-70 block is its last), with the blank line between
CLOSURE_BEFORE_E71_SHA256 = "7a3fdd06df8aa92c87b404ce5d9547b801096bdead1b0077c0892ebb456cfaa8"
MARKER = "**E-71 (2026-11-18).**"
#: the block that follows it since 2026-11-19 (``tests/test_e71_closing_record_after.py`` pins that one)
NEXT_MARKER = "**E-71 (2026-11-19).**"
ENDS = "a fresh registry counts 88 / 275."
ADDED_CONFIG = (
    "config/risk/e71_signal_level.yaml",
    "config/risk/e71_h3_signal_level.yaml",
    "config/execution/e71_signal_level.yaml",
    "config/risk/e71_signal_level_same_close.yaml",
)


def _flat(*parts: str) -> str:
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def _block() -> str:
    """The block of 2026-11-18 alone. Moved at E-71 (2026-11-19): this read to the end of the record, which was the
    end of the block until a second block of E-71 was appended after it; it now stops where that block begins."""
    raw = CLOSURE.read_text(encoding="utf-8")
    return " ".join(raw[raw.index(MARKER) + len(MARKER) : raw.index(NEXT_MARKER)].split())


def _json(*parts: str) -> dict:
    return json.loads(EVIDENCE.joinpath(*parts).read_text(encoding="utf-8"))


def test_the_e71_block_is_appended_and_nothing_above_it_changed() -> None:
    raw = CLOSURE.read_text(encoding="utf-8")
    assert raw.count(MARKER) == 1 and raw.index("**E-70 (2026-11-11).**") < raw.index(MARKER)
    before = raw[: raw.index(MARKER)]
    assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E71_SHA256
    assert before.endswith(ENDS + "\n\n"), "the record of E-70's tip and one blank line"
    # Moved at E-71 (2026-11-19): this pinned that the block was the record's last. On the owner's word («اضافه کن»,
    # "add it") a second block of E-71 follows it, so it now pins that the block ends where it ended: the text up to
    # the second block ends with the sentence every block ends with, and one blank line.
    assert raw.count(NEXT_MARKER) == 1 and raw.index(MARKER) < raw.index(NEXT_MARKER)
    assert raw[: raw.index(NEXT_MARKER)].endswith(ENDS + "\n\n"), "the block of 2026-11-18 ends where it ended"
    block = _block()
    for phrase in (
        "on the train split only, on the owner's task prompt of 2026-11-11",
        "this block records what it changed, and nothing above it is edited",
        "The task prompt closed this directory to the task",
        "every existing file under `config/` and `docs/decisions/`, and `bos_choch.pine`. New work goes into new "
        "files.",
        '«بلوک E-71 به سند اضافه شود؟» ("shall the E-71 block be added to the record?")',
        "this needs the limit lifted for this one file and for an appended block only",
        '**«اضافه کن»** ("add it"), to the task session directly',
        "No validation or test bar was read, `--unlock-test` was never passed, no validation-reading trial was "
        "registered and nothing was added to `config/registered_trials_*.json`",
        "**What it found, as description and nothing more.**",
        "No verdict of this record moves: H1, H3 and H4 stay FAIL, H2 withdrawn and H5 closed",
        "Section 7 says what would reopen the search, and E-71 is not that.",
        "Five cannot move a recorded number and were fixed on 2026-11-12 (`fa37747`, recorded in `e83d1f8`",
        "the risk engine refuses an opening intent whose order type is not `market`, `order_type_not_executed` (S18)",
        'For four the owner chose **«رفع انتخابی»** ("the opt-in fix")',
        "which no risk file a recorded run reads sets",
        "their proofs in `tests/test_e71_defects.py` are still `xfail(strict=True)`",
        'each with **«نگه دار»** ("keep it")',
        "No existing file under `config/` or `docs/decisions/` was edited before this block, and nothing was deleted.",
        '**«بماند»** ("let it stay")',
        "The branch `claude/e71-system-evaluation` is not pushed; a PR and its merge are the owner's.",
        "E-70's \"the block is the record's last\" in `tests/test_run_directories_deleted.py`",
        "`tests/test_e71_closing_record.py` pins this block",
        "**Nothing above this block changes.** No record, evidence file, row, threshold, ceiling or count moved, the "
        "test split stays locked, and a fresh registry counts 88 / 275.",
    ):
        assert phrase in block, phrase


def test_every_figure_of_the_block_is_the_committed_evidence() -> None:
    block, report = _block(), _flat("docs", "E71_REPORT.md")
    # the runs, and that the engine never raised in one
    counted = _json("phase2", "s14_exceptions.json")
    assert counted["runs_of_e71"]["runs"] == 1672 and "1,672 runs were made, every one on the train split" in block
    silent = len(counted["recorded_rows"]["rows_without_rejection_counts"])
    assert (counted["recorded_rows"]["rows"], silent) == (275, 10)
    assert "57 of the 275 committed trial rows carry no rejection counts" in block and "the count is 10" in block
    # what it found: the report's own figures (pinned to the evidence by the report's tests)
    for figures in ("−0.40 and −0.39", "−1.22", "−1.64", "46 variants, every one counted"):
        assert figures in report, figures
    assert "at −0.40 and −0.39 on the exploration window and at −1.22 and −1.64 on the holdout" in block
    assert "Of 18 loss-control candidates (46 variants, every one counted) none passes" in block
    assert "**None of the 18 passes.**" in report
    # the five identity checks
    rerun = _json("rerun", "rerun.json")
    assert rerun["counts"] == {"identical": 97} and rerun["recorded_counts"] == {"identical": 2}
    assert {p["rerun_git_sha"][:7] for p in rerun["pairs"]} == {"80d663e"}
    assert "Ninety-seven runs made again from a fresh checkout at `80d663e` are identical" in block
    reproduced = sorted(p["reproduces"] for p in rerun["pairs"] if p.get("reproduces"))
    assert reproduced == ["e46-calibration-rank_carry-burnin-2020H2-h3limits", "e51-rank_momentum-burnin"]
    assert all(f"`{trial_id}`" in block for trial_id in reproduced)
    for name in ("s3_identity", "s4_identity", "s2_identity", "s14_identity"):
        check = _json("rerun", f"{name}.json")
        assert check["counts"] == {"identical": 12} and check["recorded_counts"] == {"identical": 2}, name
    assert "after each of the four opt-in rules twelve runs were made again" in block
    assert "12 of 12 identical each time" in block
    # the four keys, each named with its defect, and the one risk file that sets one
    defects = ("S3", "S4", "S2", "S14")
    named = [f"`{key}` ({defect}, " for key, defect in zip(OPT_IN_RISK_LIMIT_KEYS, defects, strict=True)]
    assert all(name in block for name in named), named
    setting = []
    for path in sorted((ROOT / "config" / "risk").glob("*.yaml")):
        limits = load_yaml(path)["limits"]
        assert isinstance(limits, dict)
        if set(OPT_IN_RISK_LIMIT_KEYS) & set(limits):
            setting.append(path.name)
    assert setting == ["e71_signal_level_same_close.yaml"]
    assert "(a measuring twin, the one risk file that sets an opt-in key)" in block
    for added in ADDED_CONFIG:
        assert (ROOT / added).is_file() and f"`{added}`" in block, added
    # the suite, and the six proofs that are still expected to fail
    assert "| The same suite at the branch's base `c61f549` | 1534 passed, 5 skipped" in report
    assert "**1893 passed, 5 skipped, 6 xfailed**" in report
    assert "from 1534 passed, 5 skipped on `c61f549` to 1893 passed, 5 skipped, 6 xfailed on `1867f8e`" in block
    proofs = (ROOT / "tests" / "test_e71_defects.py").read_text(encoding="utf-8")
    assert proofs.count("@pytest.mark." + "xfail(") == 6 and "S1, S2, S3 (two), S4 and S14" in block
    assert "(4.1 GB, compressed)" in report and "`artifacts/e71/`, 4.1 GB" in block
    assert len(sorted((ROOT / "docs" / "e71").glob("addendum_*.md"))) == 6 and "six addenda under `docs/e71/`" in block


def test_the_moved_record_pin_carries_its_reason() -> None:
    moved = (ROOT / "tests" / "test_run_directories_deleted.py").read_text(encoding="utf-8")
    assert "Moved at E-71: this pinned that the E-70 block was the record's last." in moved
    assert 'after = raw.index("**E-71 (2026-11-18).**")' in moved


def test_the_report_and_the_protocol_say_where_the_record_is() -> None:
    report = _flat("docs", "E71_REPORT.md")
    assert "Section 20, the same day: on the owner's word the dated E-71 block was appended" in report
    section = report.split("## 20. Addendum, 2026-11-18: the E-71 block of the closing record")[1]
    assert '«اضافه کن» ("add it")' in section and "`docs/decisions/program_closure.md` §9" in section
    assert "71 lines were added and none was changed or removed" in section
    assert CLOSURE_BEFORE_E71_SHA256 in section
    assert "**Item 6 of section 10 is closed.**" in section
    protocol = _flat("docs", "BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    assert "**The closing record since 2026-11-18.**" in protocol
    assert "the dated E-71 block of `docs/decisions/program_closure.md` §9" in protocol
