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
