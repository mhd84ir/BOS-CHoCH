"""E-71: what is kept of the scratch data before it is deleted::

    .venv/bin/python scripts/experiments/e71_scratch_manifest.py --help

The runs of E-71 wrote a scratch artifacts directory (``artifacts/e71/``) and a scratch registry (``state/e71/``) in
the task's worktree: about 4 GB, in no commit. This module reads those two directories and writes what a reader needs
once they are gone (``docs/e71/evidence/scratch_deleted/``):

* ``manifest.tsv``: one line per file, sorted by path: the SHA-256 of the file, its size, its path relative to the
  worktree and, for a ``*.gz`` file, the SHA-256 and the size of what it holds. A run that is made again is compared
  by the content: its gzip bytes can differ, and ``trial.json`` and ``audit.jsonl`` hold fields that differ by run
  (:mod:`cts.research.e71_rerun` names them).
* ``registry_rows_after_holdout.json``: the E-71 rows of the scratch registry that the committed export
  (``docs/e71/evidence/holdout/registry_rows.json``) does not hold, in that file's form. Every row the export holds
  must still be in the registry as it was exported.
* ``launcher_log_after_holdout.jsonl``: the lines of the launcher's log after the committed copy
  (``docs/e71/evidence/holdout/launcher_log.jsonl``), which must be a prefix of the log byte for byte.
* ``summary.json``: the counts, and the SHA-256 of the manifest.

It reads and never deletes. The deletion is the owner's decision and is made by hand, after these files are committed.
A symbolic link is refused (the scratch data holds none): it is neither followed nor listed as a file.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

from cts.research.e71_evidence import registry_rows
from cts.research.e71_launcher import LOG_NAME, ROOT

SCRATCH_ROOTS: Final[tuple[str, ...]] = ("artifacts/e71", "state/e71")
OUT: Final[Path] = ROOT / "docs" / "e71" / "evidence" / "scratch_deleted"
HOLDOUT: Final[Path] = ROOT / "docs" / "e71" / "evidence" / "holdout"
MANIFEST_NAME: Final[str] = "manifest.tsv"
ROWS_NAME: Final[str] = "registry_rows_after_holdout.json"
LOG_TAIL_NAME: Final[str] = "launcher_log_after_holdout.jsonl"
SUMMARY_NAME: Final[str] = "summary.json"
MANIFEST_HEADER: Final[str] = (
    "# The scratch data of E-71 (the runs' artifacts and the scratch registry) as it was before it was deleted.\n"
    "# sha256\tbytes\tpath (relative to the task's worktree)\tsha256 of the content (*.gz only)\tbytes of the content\n"
)
_CHUNK: Final[int] = 1 << 20

ManifestLine = tuple[str, int, str, str, str]


def _digest(read: Callable[[int], bytes]) -> tuple[str, int]:
    sha, size = hashlib.sha256(), 0
    for chunk in iter(lambda: read(_CHUNK), b""):
        sha.update(chunk)
        size += len(chunk)
    return sha.hexdigest(), size


def file_line(path: Path, base: Path) -> ManifestLine:
    """One manifest line: the file's hash and size, its path under ``base`` and, for a gzip file, its content's."""
    if path.is_symlink():
        raise ValueError(f"{path} is a symbolic link: it is not followed and not listed")
    with path.open("rb") as handle:
        sha, size = _digest(handle.read)
    content_sha, content_size = "", ""
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as packed:
            content_sha, content_bytes = _digest(packed.read)
        content_size = str(content_bytes)
    return sha, size, path.relative_to(base).as_posix(), content_sha, content_size


def scratch_files(base: Path, roots: Sequence[str] = SCRATCH_ROOTS) -> list[Path]:
    """Every file under the scratch roots of ``base``, sorted by its relative path. A missing root is an error."""
    found: list[Path] = []
    for root in roots:
        top = base / root
        if not top.is_dir():
            raise FileNotFoundError(f"{top} is not a directory")
        found.extend(path for path in top.rglob("*") if path.is_symlink() or path.is_file())
    return sorted(found, key=lambda path: path.relative_to(base).as_posix())


def write_manifest(base: Path, out: Path, roots: Sequence[str] = SCRATCH_ROOTS) -> dict[str, object]:
    """Write the manifest of the scratch data under ``base`` to ``out`` and return its counts."""
    by_root = {root: {"files": 0, "bytes": 0} for root in roots}
    gzip_files = content_total = 0
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(MANIFEST_HEADER)
        for path in scratch_files(base, roots):
            sha, size, relative, content_sha, content_size = file_line(path, base)
            handle.write(f"{sha}\t{size}\t{relative}\t{content_sha}\t{content_size}\n")
            counts = by_root[next(root for root in roots if relative.startswith(f"{root}/"))]
            counts["files"] += 1
            counts["bytes"] += size
            if content_sha:
                gzip_files += 1
                content_total += int(content_size)
    return {
        "files": sum(counts["files"] for counts in by_root.values()),
        "bytes": sum(counts["bytes"] for counts in by_root.values()),
        "by_root": by_root,
        "gzip_files": gzip_files,
        "content_bytes": content_total,
        "manifest_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
    }


def read_manifest(path: Path) -> list[ManifestLine]:
    """The lines of a manifest, without its header."""
    lines: list[ManifestLine] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        sha, size, relative, content_sha, content_size = line.split("\t")
        lines.append((sha, int(size), relative, content_sha, content_size))
    return lines


def e71_rows(registry: Path) -> list[dict[str, object]]:
    """Every E-71 row of the scratch registry, read-only, in the form of the committed export."""
    con = sqlite3.connect(f"{registry.resolve().as_uri()}?mode=ro", uri=True)
    try:
        ids = [str(row[0]) for row in con.execute("SELECT trial_id FROM trials WHERE trial_id LIKE 'e71-%'")]
    finally:
        con.close()
    return registry_rows(registry, ids)


def rows_after(rows: Sequence[Mapping[str, object]], committed: Path) -> list[dict[str, object]]:
    """The rows the committed export does not hold. A row it holds must be in ``rows`` as it was exported."""
    known = {str(row["trial_id"]): row for row in json.loads(committed.read_text(encoding="utf-8"))}
    current = {str(row["trial_id"]): dict(row) for row in rows}
    changed = sorted(trial_id for trial_id, row in known.items() if current.get(trial_id) != row)
    if changed:
        raise ValueError(f"{len(changed)} rows of {committed} are not in the registry as exported: {changed[0]}")
    return [dict(row) for row in rows if str(row["trial_id"]) not in known]


def log_tail(log: Path, committed: Path) -> bytes:
    """The bytes of the launcher's log after the committed copy, which must be a prefix of it that ends a line."""
    whole, prefix = log.read_bytes(), committed.read_bytes()
    if not whole.startswith(prefix) or not prefix.endswith(b"\n"):
        raise ValueError(f"{committed} is not a prefix of {log}")
    return whole[len(prefix) :]


def write_record(base: Path, out_dir: Path, holdout: Path = HOLDOUT) -> dict[str, object]:
    """Write the four files of the record from the scratch data under ``base`` and return the summary."""
    artifacts, registry = base / SCRATCH_ROOTS[0], base / SCRATCH_ROOTS[1] / "trials.db"
    log = artifacts / LOG_NAME
    rows = e71_rows(registry)
    after = rows_after(rows, holdout / "registry_rows.json")
    tail = log_tail(log, holdout / "launcher_log.jsonl")
    run_dirs = {path.name for path in (artifacts / "runs").iterdir() if path.is_dir()}
    ids = {str(row["trial_id"]) for row in rows}

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ROWS_NAME).write_text(json.dumps(after, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (out_dir / LOG_TAIL_NAME).write_bytes(tail)
    # the manifest last, so that it lists the registry's files as the read above left them
    summary = write_manifest(base, out_dir / MANIFEST_NAME)
    summary["run_directories"] = len(run_dirs)
    summary["registry"] = {
        "e71_rows": len(rows),
        "in_the_holdout_export": len(rows) - len(after),
        "after_the_holdout_export": len(after),
        "rows_without_a_run_directory": sorted(ids - run_dirs),
        "run_directories_without_a_row": sorted(run_dirs - ids),
        "split": dict(Counter(str(row["split"]) for row in rows)),
        "reads_validation": dict(Counter(str(row["reads_validation"]) for row in rows)),
        "status": dict(Counter(str(row["status"]) for row in rows)),
    }
    summary["launcher_log"] = {
        "bytes": log.stat().st_size,
        "sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
        "committed_prefix_bytes": log.stat().st_size - len(tail),
        "after_bytes": len(tail),
        "after_lines": tail.count(b"\n"),
    }
    (out_dir / SUMMARY_NAME).write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="e71_scratch_manifest", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base", type=Path, default=ROOT, help="the worktree that holds artifacts/e71 and state/e71")
    parser.add_argument("--out", type=Path, default=OUT, help="the directory the record is written to")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = write_record(args.base.resolve(), args.out)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"{summary['files']} files, {summary['bytes']} bytes, {summary['run_directories']} run directories; "
        f"manifest sha256 {summary['manifest_sha256']}; written to {args.out}"
    )
    return 0


__all__ = [
    "LOG_TAIL_NAME",
    "MANIFEST_HEADER",
    "MANIFEST_NAME",
    "OUT",
    "ROWS_NAME",
    "SCRATCH_ROOTS",
    "SUMMARY_NAME",
    "e71_rows",
    "file_line",
    "log_tail",
    "main",
    "read_manifest",
    "rows_after",
    "scratch_files",
    "write_manifest",
    "write_record",
]
