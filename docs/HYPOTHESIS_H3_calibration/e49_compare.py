"""E-49: byte-identity check of two runs (or two campaign output directories) of the same configuration.

Every result file of a run is compared byte for byte. A few files legitimately differ between a reference run and a
candidate run of the same inputs made under another trial id, another commit and another checkout, and are compared
after the fields that must differ are removed:

* ``audit.jsonl`` — ``session_id`` (the trial id) and ``git_sha`` per line;
* ``trial.json`` — the trial id, the artifacts path, the registry path, the registry sequence number, the wall-clock
  stamps, the git SHA, and the Python / platform strings; everything else (the hashes, the window, the metrics, the
  notes) must be equal;
* ``config.json``, ``data_quality.json`` and ``trial.json`` carry ``universe_source``, the absolute path of the
  universe file **inside the checkout that ran**; with ``--root`` given for each side, that root is replaced by a
  placeholder before the comparison and the report says so (``identical up to the checkout path``);
* ``state/`` (the OMS and approval SQLite files) is not a result file and is not compared.

Campaign directories (``experiments_h3*``) are compared file by file with the trial prefix of each side replaced by a
placeholder (every trial id carries it), the artifacts root of each side (the directory above the campaign directory,
which the analysis files name as the run paths) replaced likewise, and ``registry_export.json`` compared without its
``exported_utc`` stamp and ``registry`` path. Exit code 0 when everything matches, 1 otherwise::

    python docs/HYPOTHESIS_H3_calibration/e49_compare.py run <reference run dir> <candidate run dir> \\
        [--root <reference checkout> <candidate checkout>]
    python docs/HYPOTHESIS_H3_calibration/e49_compare.py campaign <ref dir> <ref prefix> <cand dir> <cand prefix> \\
        [--root <reference checkout> <candidate checkout>]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULT_FILES = (
    "equity.csv",
    "per_bar.csv",
    "fills.jsonl",
    "decisions.jsonl",
    "structure_events.jsonl",
    "funding.jsonl",
    "rejected_excess.jsonl",
    "liquidations.jsonl",
    "forced_closes.jsonl",
    "allocations.jsonl",
    "delisting_windows.jsonl",
    "metrics.json",
    "config.json",
    "data_quality.json",
)
AUDIT_VOLATILE = ("session_id", "git_sha")
TRIAL_VOLATILE = (
    "trial_id",
    "artifacts_dir",
    "registry",
    "seq",
    "created_utc",
    "completed_utc",
    "updated_utc",
    "git_sha",
    "python",
    "platform",
)
ROOT_PLACEHOLDER = "<checkout>"


def _audit_lines(path: Path) -> list[str]:
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        for key in AUDIT_VOLATILE:
            rec.pop(key, None)
        out.append(json.dumps(rec, sort_keys=True, separators=(",", ":")))
    return out


def _text(path: Path, root: str | None) -> str:
    text = path.read_text(encoding="utf-8")
    return text if root is None else text.replace(root, ROOT_PLACEHOLDER)


def _trial(path: Path, root: str | None) -> dict[str, object]:
    rec = json.loads(_text(path, root))
    assert isinstance(rec, dict)
    for key in TRIAL_VOLATILE:
        rec.pop(key, None)
    return rec


def compare_runs(ref: Path, cand: Path, ref_root: str | None = None, cand_root: str | None = None) -> list[str]:
    """The names of the files that differ (empty when the runs are identical); a file that is identical only once
    the checkout path is normalised is reported as a note, not counted."""
    problems: list[str] = []
    for name in RESULT_FILES:
        a, b = ref / name, cand / name
        if a.exists() != b.exists():
            problems.append(f"{name}: present on one side only")
        elif a.exists() and a.read_bytes() != b.read_bytes():
            if ref_root is not None and _text(a, ref_root) == _text(b, cand_root):
                print(f"  note: {name} identical up to the checkout path (universe_source)")
            else:
                problems.append(f"{name}: differs ({a.stat().st_size} vs {b.stat().st_size} bytes)")
    if _audit_lines(ref / "audit.jsonl") != _audit_lines(cand / "audit.jsonl"):
        problems.append("audit.jsonl: differs beyond session_id / git_sha")
    if _trial(ref / "trial.json", ref_root) != _trial(cand / "trial.json", cand_root):
        problems.append("trial.json: differs beyond the trial id, paths, sequence, stamps, git SHA and platform")
    return problems


def _campaign_rows(export: object) -> list[dict[str, object]]:
    if not isinstance(export, dict):
        return []
    trials = export.get("trials", [])
    rows = trials if isinstance(trials, list) else list(trials.values()) if isinstance(trials, dict) else []
    out: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict) or not str(row.get("trial_id", "")).startswith("<prefix>"):
            continue
        out.append({k: v for k, v in row.items() if k not in TRIAL_VOLATILE})
    return sorted(out, key=lambda r: str(r.get("trial_id")))


def compare_campaigns(
    ref: Path,
    ref_prefix: str,
    cand: Path,
    cand_prefix: str,
    ref_root: str | None = None,
    cand_root: str | None = None,
) -> list[str]:
    """Every file of the reference campaign directory against the candidate's, trial prefixes and roots normalised."""
    problems: list[str] = []
    ref_files = sorted(p.relative_to(ref) for p in ref.rglob("*") if p.is_file())
    cand_files = sorted(p.relative_to(cand) for p in cand.rglob("*") if p.is_file())
    if ref_files != cand_files:
        problems.append(f"file sets differ: {sorted(set(map(str, ref_files)) ^ set(map(str, cand_files)))}")
    for rel in ref_files:
        if not (cand / rel).exists():
            continue
        a = (ref / rel).read_text(encoding="utf-8", errors="replace").replace(ref_prefix, "<prefix>")
        b = (cand / rel).read_text(encoding="utf-8", errors="replace").replace(cand_prefix, "<prefix>")
        a = a.replace(str(ref.resolve().parent), "<artifacts>")
        b = b.replace(str(cand.resolve().parent), "<artifacts>")
        if ref_root is not None:
            a = a.replace(ref_root, ROOT_PLACEHOLDER)
        if cand_root is not None:
            b = b.replace(cand_root, ROOT_PLACEHOLDER)
        if rel.name == "registry_export.json":
            # the export is the whole registry at that moment: compare the campaign's own rows (the trial prefix),
            # without the per-row fields that differ between two registrations of the same configuration
            if _campaign_rows(json.loads(a)) != _campaign_rows(json.loads(b)):
                problems.append(f"{rel}: the campaign's rows differ beyond the stamps, paths, sequence and git SHA")
            continue
        if a != b:
            problems.append(f"{rel}: differs")
    return problems


def main(argv: list[str]) -> int:
    roots: tuple[str | None, str | None] = (None, None)
    if "--root" in argv:
        i = argv.index("--root")
        roots = (argv[i + 1], argv[i + 2])
        argv = argv[:i] + argv[i + 3 :]
    if len(argv) == 3 and argv[0] == "run":
        problems = compare_runs(Path(argv[1]), Path(argv[2]), *roots)
        label = f"{Path(argv[1]).name} vs {Path(argv[2]).name}"
    elif len(argv) == 5 and argv[0] == "campaign":
        problems = compare_campaigns(Path(argv[1]), argv[2], Path(argv[3]), argv[4], *roots)
        label = f"{argv[1]} vs {argv[3]}"
    else:
        print(__doc__)
        return 2
    if problems:
        print(f"DIFFERENT: {label}")
        for p in problems:
            print(f"  {p}")
        return 1
    print(f"identical: {label}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
