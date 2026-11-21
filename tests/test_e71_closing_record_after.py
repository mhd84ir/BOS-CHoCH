"""E-71: the second dated block of the closing record (``docs/decisions/program_closure.md`` §9), of 2026-11-19.

The block of 2026-11-18 says that the task's branch is not pushed and that its scratch data is kept. Both were so on
that date. On the owner's word the branch was then pushed and merged (three PRs), the two probe tags were pushed and
the scratch data was deleted after a manifest of every file of it was committed. On 2026-11-19 the owner was asked
whether a block saying so should be appended, with the statement that the file is protected and that the text above
the block would not be touched, and answered «اضافه کن» ("add it"). These tests pin that the block is appended and
that nothing above it changed, hold the figures it states against the committed record of the scratch data and
against the report, and check that the one pin the block moves carries its reason. What is on GitHub (the merges, the
tags, the runs that did not start) cannot be pinned by a test: the block's sentences about it are pinned as text.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
SCRATCH = ROOT / "docs" / "e71" / "evidence" / "scratch_deleted"
#: the closing record up to this block, as the block of 2026-11-18 left it, with the blank line between
CLOSURE_BEFORE_THIS_BLOCK_SHA256 = "7149508c2c076a8d95a2d50476db9e3701fe8c5eda2fd7a0a5a4d4acd872b3ab"
FIRST = "**E-71 (2026-11-18).**"
MARKER = "**E-71 (2026-11-19).**"
#: the block appended after this one (E-72, 2026-11-21)
NEXT_MARKER = "**E-72 (2026-11-21).**"
ENDS = "a fresh registry counts 88 / 275."
MERGES = (("#53", "67f2132"), ("#54", "4a82504"), ("#55", "a0c8bd0"))


def _flat(*parts: str) -> str:
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def _block() -> str:
    """The block of 2026-11-19 alone. Moved at E-72: this read to the end of the record, which was the end of the
    block until the E-72 block was appended after it; it now stops where that block begins."""
    raw = CLOSURE.read_text(encoding="utf-8")
    return " ".join(raw[raw.index(MARKER) + len(MARKER) : raw.index(NEXT_MARKER)].split())


def test_the_block_is_appended_after_the_first_and_nothing_above_it_changed() -> None:
    raw = CLOSURE.read_text(encoding="utf-8")
    assert raw.count(MARKER) == 1 and raw.index(FIRST) < raw.index(MARKER)
    before = raw[: raw.index(MARKER)]
    assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_THIS_BLOCK_SHA256
    assert before.endswith(ENDS + "\n\n"), "the record as the block of 2026-11-18 left it, and one blank line"
    # Moved at E-72: this pinned that the block was the record's last. The E-72 block (2026-11-21, the forward-data
    # guard, on the owner's «بله، بساز», "yes, build it") follows it, and ends with the same sentence, so the old
    # assertion would still have passed while no longer true. It now pins that the block ends where it ended: the
    # text up to the E-72 block ends with the sentence every block ends with, and one blank line.
    assert raw.count(NEXT_MARKER) == 1 and raw.index(MARKER) < raw.index(NEXT_MARKER)
    assert raw[: raw.index(NEXT_MARKER)].endswith(ENDS + "\n\n"), "the block of 2026-11-19 ends where it ended"
    block = _block()
    for phrase in (
        "What became of E-71 after its block of 2026-11-18, recorded on the owner's word; nothing above this block is "
        "edited.",
        'It says "The branch `claude/e71-system-evaluation` is not pushed; a PR and its merge are the owner\'s"',
        'is uncommitted and kept". Both were so on its date.',
        '("shall the closing block of E-71 be added to the closing record of the program?")',
        "that the file is protected, that the block would be appended and that the text above it would not be touched",
        '**«اضافه کن»** ("add it"), to the task session directly',
        'Three times, asked by name, the owner answered **«push و PR»** ("push and a PR")',
        "The task session merged nothing.",
        "was used for local work only and was not taken as leave to push, to merge or to delete",
        "was made for none of the three PRs, and the body of each says so",
        "Since 2026-11-16 at the latest no GitHub Actions job of the repository starts",
        "ended `failure` in two seconds with no step",
        "The red mark on main is this and not a failed check.",
        '("I cannot solve the payment problem, so do not wait on it and continue")',
        "That is not the CI (the Mac's shared environment and not one built from the lock, three workers, macOS), and "
        "it is the task session's own check.",
        "carry the tags `e71-probe-s2` (at `f6b70a7`) and `e71-probe-s3` (at `3381399`)",
        '**«انجام بده این دو کار رو هم»** ("do these two things too")',
        '("shall the scratch data of E-71 (4.1 GB) be deleted for good?")',
        '**«بله، حذف کن»** ("yes, delete")',
        "`artifacts/e71/` and `state/e71/` of the task's worktree were removed",
        "No committed file was deleted, and the evidence under `docs/e71/evidence/` was not touched.",
        "The run directories of H3 and H4 cannot be made again, because a validation-reading trial under a decided "
        "family is refused.",
        "E-71's runs can: every one is on the train split, under an id the guards admit, from a committed manifest",
        "No file that a run executes changed after the block of 2026-11-18.",
        "The task's worktree and its merged branch, local and remote, are not removed.",
        "`tests/test_e71_closing_record_after.py` pins this block",
        "**Nothing above this block changes.** No record, evidence file, row, threshold, ceiling or count moved, the "
        "test split stays locked, and a fresh registry counts 88 / 275.",
    ):
        assert phrase in block, phrase


def test_every_figure_of_the_block_is_the_committed_record_or_the_report() -> None:
    block, report = _block(), _flat("docs", "E71_REPORT.md")
    # the scratch data: the committed summary of what it held
    summary = json.loads((SCRATCH / "summary.json").read_text(encoding="utf-8"))
    held = f"{summary['files']:,} files, {summary['bytes']:,} bytes, {summary['run_directories']:,} run directories"
    assert held == "35,780 files, 4,376,111,773 bytes, 1,672 run directories" and held in block
    assert f"for each of the {summary['gzip_files']:,} gzip files, the SHA-256 of its content" in block
    assert hashlib.sha256((SCRATCH / "manifest.tsv").read_bytes()).hexdigest() == summary["manifest_sha256"]
    assert f"the manifest's own SHA-256 is `{summary['manifest_sha256']}`" in block
    registry, log = summary["registry"], summary["launcher_log"]
    later = registry["after_the_holdout_export"]
    assert f"the {later} rows of the scratch registry that no earlier export held" in block
    assert f"the {log['after_lines']} later lines of the launcher's log" in block
    assert registry["e71_rows"] == 1_672 and registry["split"] == {"train": 1_672}
    assert registry["reads_validation"] == {"0": 1_672} and registry["status"] == {"completed": 1_672}
    assert "All 1,672 rows of the deleted registry were completed runs on the train split" in block
    # the three merges, as the report's addenda give them
    for number, merge in MERGES:
        assert f"PR {number} (" in block and f"merged as `{merge}`" in block and f"`{merge}`" in report, number
    assert "(the 69 commits to `0acea2c`)" in block and "`E-71 (69)`, as its tip" in report
    # the checks made in the CI's place, as sections 24 and 26 of the report give them
    suite = "| The whole suite, three workers (`-n 3 --dist loadfile`) | "
    assert "of main `67f2132` (1898 passed, 5 skipped, 6 xfailed)" in block
    assert suite + "**1898 passed, 5 skipped, 6 xfailed** in 375 s" in report
    assert "of `da70f57`, whose tree is the tree of main `a0c8bd0` (1904 passed, 5 skipped, 6 xfailed)" in block
    assert suite + "**1904 passed, 5 skipped, 6 xfailed** in 150 s" in report
    # the suite between the two blocks: the tests each record added, and the same six proofs
    assert "from 1893 passed, 5 skipped, 6 xfailed on `1867f8e` to 1904 passed, 5 skipped, 6 xfailed on" in block
    assert "(the 4 tests of that block, 1 of the tags' record and 6 of the scratch record)" in block
    first = (ROOT / "tests" / "test_e71_closing_record.py").read_text(encoding="utf-8")
    scratch = (ROOT / "tests" / "test_e71_scratch_deleted.py").read_text(encoding="utf-8")
    assert (first.count("\ndef test_"), scratch.count("\ndef test_")) == (4, 6)
    proofs = (ROOT / "tests" / "test_e71_defects.py").read_text(encoding="utf-8")
    assert proofs.count("@pytest.mark." + "xfail(") == 6
    assert "the six expected failures are the same six proofs" in block


def test_the_moved_pin_of_the_first_block_carries_its_reason() -> None:
    moved = (ROOT / "tests" / "test_e71_closing_record.py").read_text(encoding="utf-8")
    assert "Moved at E-71 (2026-11-19): this pinned that the block was the record's last." in moved
    assert "Moved at E-71 (2026-11-19): this read to the end of the record" in moved
    assert 'NEXT_MARKER = "**E-71 (2026-11-19).**"' in moved
    assert '"the block of 2026-11-18 ends where it ended"' in moved


def test_the_report_and_the_protocol_say_where_the_block_is() -> None:
    report = _flat("docs", "E71_REPORT.md")
    assert "Section 26, of 2026-11-19: on the owner's word a second dated block of E-71 was appended" in report
    title = "## 26. Addendum, 2026-11-19: a second block of the closing record, on the owner's word"
    section = report.split(title)[1]
    assert '**«اضافه کن»** ("add it")' in section and "`docs/decisions/program_closure.md` §9" in section
    assert "59 lines were added and none was changed or removed" in section
    assert CLOSURE_BEFORE_THIS_BLOCK_SHA256 in section
    assert "merged it at 23:32:31 UTC on 2026-11-18 as the merge commit `a0c8bd0`" in section
    protocol = _flat("docs", "BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    assert "**The closing record since 2026-11-19.**" in protocol
    assert "a second dated block of E-71 in `docs/decisions/program_closure.md` §9" in protocol
