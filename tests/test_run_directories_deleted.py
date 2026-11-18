"""E-70: the manifest of the H3 and H4 decision-run directories deleted on 2026-11-11.

On the owner's word the orchestrator removed the two detached worktrees that kept the uncommitted run outputs of the
H3 and H4 decision campaigns, ``.claude/worktrees/h3-decision-run2`` and ``h4-decision-run1``, after writing a
manifest of every file: ``docs/decisions/run_directories_deleted_2026-11-11.tsv``, committed unchanged. It keeps each
file's name, size and SHA-256 (and each symbolic link's target), not its content. The tests pin the manifest's bytes
and what it says, and that the records it bears on are unchanged. No data, no network, no registry written.
"""

from __future__ import annotations

import hashlib
from collections import Counter

from cts.backtest.splits import ROOT

MANIFEST = ROOT / "docs" / "decisions" / "run_directories_deleted_2026-11-11.tsv"
#: the manifest as the orchestrator wrote it before the deletion (its sha256 begins 1d57489bb0ded0a4)
MANIFEST_SHA256 = "1d57489bb0ded0a43d8657fdf6bd4e1d4f514046ec235e3d22b2544d2f3e04b5"
H3 = ".claude/worktrees/h3-decision-run2/artifacts/"
H4 = ".claude/worktrees/h4-decision-run1/artifacts/"


def _rows() -> list[list[str]]:
    lines = MANIFEST.read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if not line.startswith("#")]


def test_the_manifest_is_committed_unchanged() -> None:
    raw = MANIFEST.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == MANIFEST_SHA256 and len(raw) == 155_147
    header = MANIFEST.read_text(encoding="utf-8").splitlines()[:2]
    assert header[0].startswith("# The uncommitted run artifacts of the H3 and H4 decision campaigns")
    assert header[1] == "# sha256 (or 'symlink')\tbytes\tpath (relative to the repository root)\tsymlink target"


def test_957_rows_903_under_h3_and_54_under_h4_with_20_links() -> None:
    rows = _rows()
    assert len(rows) == 957 and all(len(row) == 4 for row in rows)
    by_tree = Counter(H3 if row[2].startswith(H3) else H4 if row[2].startswith(H4) else "?" for row in rows)
    assert by_tree == {H3: 903, H4: 54}
    links = [row for row in rows if row[0] == "symlink"]
    assert len(links) == 20 and all(row[2].startswith(H4 + "runs/h3r2-base-") and row[1] == "0" for row in links)
    assert all(row[3].endswith(H3 + "runs/" + row[2].rsplit("/", 1)[1]) for row in links), "the adopted H3 directories"
    files = [row for row in rows if row[0] != "symlink"]
    assert all(len(row[0]) == 64 and row[3] == "" for row in files)
    assert sum(int(row[1]) for row in files if row[2].startswith(H3)) == 9_345_848_617
    assert sum(int(row[1]) for row in files if row[2].startswith(H4)) == 227_736_836
    assert len({row[2] for row in rows}) == 957, "one row per path"


def test_the_two_decision_runs_are_in_it() -> None:
    paths = {row[2] for row in _rows()}
    assert H4 + "runs/h4-h4a-1x/trial.json" in paths
    assert H3 + "experiments_h3/E0.json" in paths
    runs = {p[len(H3 + "runs/") :].split("/", 1)[0] for p in paths if p.startswith(H3 + "runs/h3r2-")}
    with_metrics = {p[len(H3 + "runs/") :].split("/", 1)[0] for p in paths if p.endswith("/metrics.json")}
    assert len(runs) == 47, "the 47 run directories of gate_c_h3.md §6"
    assert runs - with_metrics == {"h3r2-grid-h3b-l3n30q30"}, "the one failed grid run wrote no metrics"


def test_the_records_that_cite_the_directories_are_unchanged() -> None:
    """They describe the state of their dates and stay as written."""
    for path, line, phrase in (
        (
            "docs/decisions/gate_c_h3.md",
            202,
            "audits; 32 GB) stay on the machine under `.claude/worktrees/h3-decision-run2",
        ),
        ("docs/decisions/gate_c_h4.md", 123, "under `.claude/worktrees/h4-decision-run1/artifacts/runs/` and is not"),
        ("docs/decisions/h4_freeze.md", 354, "`.claude/worktrees/h3-decision-run2/artifacts/runs/` (32 GB;"),
        ("docs/HYPOTHESIS_H4.md", 589, "(`.claude/worktrees/h3-decision-run2/artifacts/runs/`, kept on the machine"),
        ("docs/decisions/program_closure.md", 190, "| H3's 47 run directories and outputs |"),
        ("docs/decisions/program_closure.md", 191, "| H4's run directory and outputs |"),
        ("docs/decisions/program_closure.md", 195, "| Merged branches | `origin/claude/*` on GitHub | 28 remain"),
    ):
        text = (ROOT / path).read_text(encoding="utf-8").splitlines()[line - 1]
        assert phrase in text, (path, line)


def test_what_stays_committed() -> None:
    """The gate records' evidence and the registered rows are what is left of the two campaigns."""
    for name in ("gate_c_h3_evidence", "gate_c_h4_evidence"):
        assert (ROOT / "docs" / "decisions" / name).is_dir(), name
    for name in ("registered_trials_h3_decision_2026-11-03.json", "registered_trials_h4_decision_2026-11-04.json"):
        assert (ROOT / "config" / name).is_file(), name


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
#: the closing record up to the E-70 block, as E-69 left it (the E-69 block is its last), with the blank line between
CLOSURE_BEFORE_E70_SHA256 = "4cd3dfd931b95d7c3cb4eebfd1bd606f8ed56e496a93024f91b3f68c05067014"


def _flat(path: str) -> str:
    return " ".join((ROOT / path).read_text(encoding="utf-8").split())


class TestTheClosingRecord:
    """The dated E-70 block of docs/decisions/program_closure.md §9."""

    def test_the_e70_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-70 (2026-11-11).**"
        assert raw.count(marker) == 1 and raw.index("**E-69 (2026-11-11).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E70_SHA256
        # Moved at E-71: this pinned that the E-70 block was the record's last. The E-71 block is appended after it
        # (pinned in tests/test_e71_closing_record.py), so the E-70 block now ends, as it ended, just before that
        # one.
        after = raw.index("**E-71 (2026-11-18).**")
        assert raw[:after].rstrip().endswith("a fresh registry counts 88 / 275."), "the block ends where it ended"
        before = raw[: raw.index(marker)]
        assert before.endswith("a fresh registry counts 88 / 275.\n\n")
        assert hashlib.sha256(before[:-1].encode("utf-8")).hexdigest() == (
            "5b7aa6d9c8fff6b0e37ee62ee0293f5e1e3cb6b1ff803e053d1eab723cc12186"
        ), "the record of E-69's tip"
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "The kept outputs of the H3 and H4 decision campaigns are deleted, on the owner's word",
            "`.claude/worktrees/h3-decision-run2` (HEAD `5627a20`) and `.claude/worktrees/h4-decision-run1` (HEAD "
            "`b67f780`)",
            "`docs/decisions/h4_freeze.md` D5 (lines 351–363",
            "`docs/HYPOTHESIS_H4.md` §5, line 589",
            "None of these files is edited: each sentence describes the state of its date.",
            "«دو پوشهٔ اجرای H3 و H4 (۸٫۹ گیگابایت، غیرقابل بازتولید) برای همیشه حذف شوند؟»",
            '**«بله، حذف کن»** ("yes, delete")',
            "relayed and recorded by the orchestrator session",
            "with `git worktree remove --force` on 2026-11-11",
            "903 files, 9,345,848,617 bytes",
            "34 files, 227,736,836 bytes, plus 20 symbolic links",
            "`docs/decisions/run_directories_deleted_2026-11-11.tsv`, committed unchanged (`a249691`; 957 rows",
            "sha256 `1d57489bb0ded0a43d8657fdf6bd4e1d4f514046ec235e3d22b2544d2f3e04b5`",
            "it preserves **no content**",
            "The raw per-run outputs behind `gate_c_h3.md` and `gate_c_h4.md` no longer exist on the machine",
            "Every number the two gate records state is in those files.",
            "What can no longer be re-derived is anything else",
            "a validation-reading trial under H3 or H4 is refused since E-60",
            "the 42 merged `origin/claude/*` branches on GitHub with `git push origin --delete`",
            "stays as written of 2026-11-08 and is superseded for the state of today",
            "**Nothing above this block changes.**",
        ):
            assert phrase in block, phrase
        assert MANIFEST_SHA256 in block

    def test_the_block_quotes_the_records_as_they_stand(self) -> None:
        block = " ".join(CLOSURE.read_text(encoding="utf-8").split("**E-70 (2026-11-11).**", 1)[1].split())
        for path, quoted in (
            ("docs/decisions/gate_c_h3.md", "a clean detached worktree (`.claude/worktrees/h3-decision-run2`"),
            (
                "docs/decisions/gate_c_h3.md",
                "The 47 run directories (per-bar tables, trades, fills, `metrics.json`, the compressed audits; 32 GB) "
                "stay on the machine under `.claude/worktrees/h3-decision-run2/artifacts/runs/` and are not committed",
            ),
            (
                "docs/decisions/gate_c_h4.md",
                "The run directory (fills, funding, decisions, allocations, equity, `metrics.json`, the compressed "
                "tables; about 0.1 GB) stays on the machine under `.claude/worktrees/h4-decision-run1/artifacts/runs/` "
                "and is not committed",
            ),
            (
                "docs/decisions/h4_freeze.md",
                "(i)** — keep the `h3-decision-run2` worktree and its artifacts until the H4 campaign has ended",
            ),
            (
                "docs/HYPOTHESIS_H4.md",
                "`.claude/worktrees/h3-decision-run2/artifacts/runs/`, kept on the machine until the H4 campaign has "
                "ended, sheet D5",
            ),
            (
                "docs/decisions/program_closure.md",
                "28 remain (the orchestrator's tooling cannot delete remote branches)",
            ),
        ):
            assert quoted in _flat(path), (path, quoted)
            assert quoted.replace("(i)** — ", "(i) — ") in block, quoted

    def test_the_moved_record_pin_carries_its_reason(self) -> None:
        moved = (ROOT / "tests" / "test_unlock_needs_the_familys_record.py").read_text(encoding="utf-8")
        assert "Moved at E-70: this pinned that the E-69 block was the record's last." in moved
