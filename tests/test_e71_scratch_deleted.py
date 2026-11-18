"""E-71: the record of the scratch data, written before the data was deleted (``cts.research.e71_scratch``).

The scratch data itself (``artifacts/e71/`` and ``state/e71/`` of the task's worktree) is in no commit and no test
reads it: these tests build small trees of their own, and then pin the committed record
(``docs/e71/evidence/scratch_deleted/``) to itself and to the evidence that was committed before it.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from cts.research.e71_scratch import (
    LOG_TAIL_NAME,
    MANIFEST_HEADER,
    MANIFEST_NAME,
    ROWS_NAME,
    SUMMARY_NAME,
    file_line,
    log_tail,
    main,
    read_manifest,
    rows_after,
    write_manifest,
    write_record,
)

ROW = {
    "trial_id": "e71-a",
    "hypothesis_id": "E71",
    "strategy": "buy_hold",
    "variant": None,
    "symbol": "BTCUSDT",
    "split": "train",
    "reads_validation": 0,
    "window_start_ms": 1,
    "window_end_ms": 2,
    "warmup_bars": 3,
    "cost_multiplier": 1.0,
    "purpose": "integration",
    "status": "completed",
    "config_hash": "c",
    "risk_config_hash": "r",
    "execution_config_hash": "x",
    "data_manifest_hash": "d",
    "git_sha": "g",
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tree(base: Path) -> None:
    """A scratch tree of two runs, a launcher log and a registry with three rows (one of them not E-71's)."""
    runs = base / "artifacts" / "e71" / "runs"
    for trial_id in ("e71-a", "e71-b"):
        (runs / trial_id / "state").mkdir(parents=True)
        (runs / trial_id / "trial.json").write_text(json.dumps({"trial_id": trial_id}), encoding="utf-8")
        (runs / trial_id / "fills.jsonl").write_bytes(b"")
        with gzip.open(runs / trial_id / "equity.csv.gz", "wb") as packed:
            packed.write(f"equity of {trial_id}\n".encode())
        (runs / trial_id / "state" / "oms.db").write_bytes(b"\x00oms")
    (base / "artifacts" / "e71" / "e71_launcher_log.jsonl").write_bytes(b'{"n": 1}\n{"n": 2}\n{"n": 3}\n')
    (base / "state" / "e71").mkdir(parents=True)
    con = sqlite3.connect(base / "state" / "e71" / "trials.db")
    con.execute(f"CREATE TABLE trials (seq INTEGER PRIMARY KEY, {', '.join(ROW)})")
    for trial_id in ("h1-recorded", "e71-a", "e71-b"):
        row = {**ROW, "trial_id": trial_id}
        con.execute(f"INSERT INTO trials ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
    con.commit()
    con.close()


def _holdout(base: Path) -> Path:
    """The committed export as it was when only the first run and the first log line existed."""
    holdout = base / "holdout"
    holdout.mkdir()
    (holdout / "registry_rows.json").write_text(json.dumps([ROW]), encoding="utf-8")
    (holdout / "launcher_log.jsonl").write_bytes(b'{"n": 1}\n')
    return holdout


def test_a_manifest_line_gives_the_file_and_for_a_gzip_file_its_content(tmp_path: Path) -> None:
    """A plain file has its own hash and size; a gzip file also has the hash and size of what it holds, which is
    what a run made again is compared by; a symbolic link is refused."""
    plain, packed = tmp_path / "runs" / "metrics.json", tmp_path / "runs" / "equity.csv.gz"
    plain.parent.mkdir()
    plain.write_bytes(b"{}\n")
    with gzip.open(packed, "wb") as handle:
        handle.write(b"t,equity\n0,2000\n")

    assert file_line(plain, tmp_path) == (_sha(b"{}\n"), 3, "runs/metrics.json", "", "")
    sha, size, relative, content_sha, content_size = file_line(packed, tmp_path)
    assert (sha, size, relative) == (_sha(packed.read_bytes()), packed.stat().st_size, "runs/equity.csv.gz")
    assert (content_sha, content_size) == (_sha(b"t,equity\n0,2000\n"), "16")

    link = tmp_path / "runs" / "link.json"
    link.symlink_to(plain)
    with pytest.raises(ValueError, match="symbolic link"):
        file_line(link, tmp_path)


def test_the_manifest_lists_every_file_once_sorted_and_counts_them(tmp_path: Path) -> None:
    """Every file of both roots, empty ones included, sorted by path; the counts are those of the lines; a root that
    is missing is an error and a link anywhere in the tree stops the manifest."""
    _tree(tmp_path)
    out = tmp_path / "manifest.tsv"
    counts = write_manifest(tmp_path, out)
    lines = read_manifest(out)

    assert out.read_text(encoding="utf-8").startswith(MANIFEST_HEADER)
    paths = [line[2] for line in lines]
    assert paths == sorted(paths) and len(set(paths)) == len(paths) == 10
    assert "artifacts/e71/runs/e71-a/fills.jsonl" in paths and "state/e71/trials.db" in paths
    assert counts["files"] == 10 and counts["bytes"] == sum(line[1] for line in lines)
    assert counts["by_root"] == {
        "artifacts/e71": {"files": 9, "bytes": sum(line[1] for line in lines if line[2].startswith("artifacts/"))},
        "state/e71": {"files": 1, "bytes": (tmp_path / "state" / "e71" / "trials.db").stat().st_size},
    }
    assert counts["gzip_files"] == 2 == sum(1 for line in lines if line[3])
    assert counts["content_bytes"] == sum(int(line[4]) for line in lines if line[3]) == 2 * len(b"equity of e71-a\n")
    assert counts["manifest_sha256"] == _sha(out.read_bytes())

    with pytest.raises(FileNotFoundError):
        write_manifest(tmp_path, out, roots=("artifacts/e71", "state/none"))
    (tmp_path / "artifacts" / "e71" / "link").symlink_to(tmp_path / "state")
    with pytest.raises(ValueError, match="symbolic link"):
        write_manifest(tmp_path, out)


def test_the_log_tail_and_the_later_rows_need_the_committed_copies_as_they_were(tmp_path: Path) -> None:
    """Only what the committed copies do not hold is written, so each must still be part of the scratch data: the
    committed log a prefix of the log that ends a line, and every committed row in the registry as exported."""
    log, committed = tmp_path / "log.jsonl", tmp_path / "committed.jsonl"
    log.write_bytes(b'{"n": 1}\n{"n": 2}\n')
    committed.write_bytes(b'{"n": 1}\n')
    assert log_tail(log, committed) == b'{"n": 2}\n'
    committed.write_bytes(b'{"n": 1}')
    with pytest.raises(ValueError, match="not a prefix"):
        log_tail(log, committed)
    committed.write_bytes(b'{"n": 9}\n')
    with pytest.raises(ValueError, match="not a prefix"):
        log_tail(log, committed)

    export = tmp_path / "rows.json"
    export.write_text(json.dumps([ROW]), encoding="utf-8")
    later = {**ROW, "trial_id": "e71-b"}
    assert rows_after([ROW, later], export) == [later]
    with pytest.raises(ValueError, match="not in the registry as exported: e71-a"):
        rows_after([{**ROW, "status": "failed"}, later], export)
    with pytest.raises(ValueError, match="not in the registry as exported: e71-a"):
        rows_after([later], export)


def test_the_record_is_written_from_a_scratch_tree_and_nothing_is_deleted(tmp_path: Path) -> None:
    """End to end on a built tree: the four files, the later row and the later log lines only, the summary's counts,
    the scratch tree left as it was; and exit 2 with one line when the scratch data is not there."""
    _tree(tmp_path)
    holdout, out = _holdout(tmp_path), tmp_path / "record"
    before = sorted(str(path) for path in (tmp_path / "artifacts").rglob("*"))
    summary = write_record(tmp_path, out, holdout)

    assert sorted(path.name for path in out.iterdir()) == sorted(
        [LOG_TAIL_NAME, MANIFEST_NAME, ROWS_NAME, SUMMARY_NAME]
    )
    assert json.loads((out / SUMMARY_NAME).read_text(encoding="utf-8")) == summary
    assert json.loads((out / ROWS_NAME).read_text(encoding="utf-8")) == [{**ROW, "trial_id": "e71-b"}]
    assert (out / LOG_TAIL_NAME).read_bytes() == b'{"n": 2}\n{"n": 3}\n'
    assert summary["run_directories"] == 2 and summary["files"] == len(read_manifest(out / MANIFEST_NAME))
    assert summary["registry"] == {
        "e71_rows": 2,
        "in_the_holdout_export": 1,
        "after_the_holdout_export": 1,
        "rows_without_a_run_directory": [],
        "run_directories_without_a_row": [],
        "split": {"train": 2},
        "reads_validation": {"0": 2},
        "status": {"completed": 2},
    }
    log = tmp_path / "artifacts" / "e71" / "e71_launcher_log.jsonl"
    assert summary["launcher_log"] == {
        "bytes": 27,
        "sha256": _sha(log.read_bytes()),
        "committed_prefix_bytes": 9,
        "after_bytes": 18,
        "after_lines": 2,
    }
    assert sorted(str(path) for path in (tmp_path / "artifacts").rglob("*")) == before

    assert main(["--base", str(tmp_path / "nowhere"), "--out", str(tmp_path / "unused")]) == 2
    assert not (tmp_path / "unused").exists()
