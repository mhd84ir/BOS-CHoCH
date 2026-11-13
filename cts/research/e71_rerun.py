"""E-71 Phase 4: the clean rerun (``docs/E71_PROTOCOL.md`` section 12), compared byte for byte::

    .venv/bin/python scripts/experiments/e71_rerun_compare.py --artifacts-dir A --root R1 --root R2 --root R3

``docs/e71/run_manifest_rerun.json`` lists key runs of the earlier manifests again under new trial ids, each with the
trial id of its ``original``. They are run through the launcher from a fresh detached checkout at the final commit.
This module compares every rerun with its original, file by file, by the rules of
``docs/HYPOTHESIS_H3_calibration/e49_compare.py`` (the program's byte-identity check), reading a file the launcher
gzipped through its plain content:

* the result files (the equity, the per-bar rows, the fills, the decisions, the funding, the metrics, the
  configuration and the others of ``RESULT_FILES``) must be equal byte for byte;
* ``audit.jsonl`` is compared without ``session_id`` (the trial id) and ``git_sha`` per line;
* ``trial.json`` without the trial id, the paths, the registry sequence, the wall-clock stamps, the git SHA and the
  Python and platform strings;
* a file may name the absolute path of a file inside the checkout that ran: every ``--root`` given (the checkouts
  the originals and the reruns were made from) is replaced by one placeholder on both sides first.

A pair is ``identical`` or lists the files that differ; a pair with a run that is not complete is ``missing``.

A rerun whose entry names a committed row it ``reproduces`` (the identity references of section 9.3) is also held
against that row of ``config/registered_trials_*.json``: the four hashes of its inputs and every metric the row
holds must be equal (``recorded``: ``identical`` or the keys that differ). That is the check that a recorded result
still reproduces on the code of the final commit.

Written to ``--out``: ``rerun.json``, one row per pair with both commits. Exit code 0 when every pair is identical
and every recorded row is reproduced. It runs nothing itself.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from cts.backtest.result import open_artifact_text
from cts.research.e71_launcher import LOG_NAME, ROOT, attempts_by_entry, completed_run_dir, read_log

RERUN_MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest_rerun.json"
OUT: Final[Path] = ROOT / "docs" / "e71" / "evidence" / "rerun" / "rerun.json"
#: as docs/HYPOTHESIS_H3_calibration/e49_compare.py lists them
RESULT_FILES: Final[tuple[str, ...]] = (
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
AUDIT_VOLATILE: Final[tuple[str, ...]] = ("session_id", "git_sha")
TRIAL_VOLATILE: Final[tuple[str, ...]] = (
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
ROOT_PLACEHOLDER: Final[str] = "<checkout>"
IDENTICAL: Final[str] = "identical"
DIFFERS: Final[str] = "differs"
MISSING: Final[str] = "missing"
#: the committed rows an identity reference repeats
RECORDED_ROWS: Final[tuple[Path, ...]] = (
    ROOT / "config" / "registered_trials_h3_dev.json",
    ROOT / "config" / "registered_trials_h4_dev.json",
)
RECORDED_HASHES: Final[tuple[str, ...]] = (
    "config_hash",
    "risk_config_hash",
    "execution_config_hash",
    "data_manifest_hash",
)

RunDir = Callable[[str], Path | None]
Recorded = Callable[[str], Mapping[str, Any]]


def recorded_row(trial_id: str, files: Sequence[Path] = RECORDED_ROWS) -> Mapping[str, Any]:
    """The committed row of a trial id."""
    for path in files:
        for row in json.loads(path.read_text(encoding="utf-8"))["trials"]:
            if row.get("trial_id") == trial_id:
                assert isinstance(row, dict)
                return row
    raise KeyError(f"{trial_id}: not a row of {', '.join(p.name for p in files)}")


def compare_with_recorded(run_dir: Path, row: Mapping[str, Any]) -> list[str]:
    """What differs between a finished run and the committed row it repeats (empty when the row is reproduced): the
    hashes of its strategy, risk and execution configurations and of its data, and every metric the row holds."""
    with open_artifact_text(run_dir / "trial.json") as fh:
        trial = json.load(fh)
    with open_artifact_text(run_dir / "metrics.json") as fh:
        metrics = json.load(fh)
    recorded = row["metrics"]
    problems = [f"{key}: differs" for key in RECORDED_HASHES if trial.get(key) != row.get(key)]
    problems += [f"metrics.{key}: not in the run" for key in sorted(set(recorded) - set(metrics))]
    problems += [
        f"metrics.{key}: differs" for key in sorted(set(recorded) & set(metrics)) if metrics[key] != recorded[key]
    ]
    return problems


def _exists(path: Path) -> bool:
    return path.is_file() or path.with_name(path.name + ".gz").is_file()


def _text(path: Path, roots: Sequence[str]) -> str:
    with open_artifact_text(path, newline="") as fh:
        text = fh.read()
    for root in sorted(roots, key=len, reverse=True):
        text = text.replace(root, ROOT_PLACEHOLDER)
    return text


def _audit(path: Path, roots: Sequence[str]) -> list[str]:
    out: list[str] = []
    for line in _text(path, roots).splitlines():
        if line.strip():
            record = json.loads(line)
            for key in AUDIT_VOLATILE:
                record.pop(key, None)
            out.append(json.dumps(record, sort_keys=True, separators=(",", ":")))
    return out


def _trial(path: Path, roots: Sequence[str]) -> dict[str, Any]:
    record = json.loads(_text(path, roots))
    if not isinstance(record, dict):
        raise ValueError(f"{path}: not an object")
    for key in TRIAL_VOLATILE:
        record.pop(key, None)
    return record


def compare_runs(original: Path, rerun: Path, roots: Sequence[str] = ()) -> list[str]:
    """What differs between two run directories of the same inputs (empty when they are identical)."""
    problems: list[str] = []
    for name in RESULT_FILES:
        a, b = original / name, rerun / name
        if _exists(a) != _exists(b):
            problems.append(f"{name}: present on one side only")
        elif _exists(a) and _text(a, roots) != _text(b, roots):
            problems.append(f"{name}: differs")
    for name, read in (("audit.jsonl", _audit), ("trial.json", _trial)):
        a, b = original / name, rerun / name
        if _exists(a) != _exists(b):
            problems.append(f"{name}: present on one side only")
        elif _exists(a) and read(a, roots) != read(b, roots):
            problems.append(f"{name}: differs beyond the fields that name the run")
    return problems


def _sha(run_dir: Path) -> str | None:
    with open_artifact_text(run_dir / "trial.json") as fh:
        record = json.load(fh)
    return None if not isinstance(record, dict) else record.get("git_sha")


def compare_manifest(
    manifest: Mapping[str, Any], run_dir: RunDir, roots: Sequence[str] = (), *, recorded: Recorded = recorded_row
) -> dict[str, Any]:
    pairs: list[dict[str, object]] = []
    for entry in manifest["runs"]:
        rerun_id, original_id = str(entry["trial_id"]), str(entry["original"])
        rerun_dir, original_dir = run_dir(rerun_id), run_dir(original_id)
        row: dict[str, object] = {"original": original_id, "rerun": rerun_id, "step": entry["step"]}
        if entry.get("reproduces"):
            row["reproduces"] = entry["reproduces"]
            if rerun_dir is None:
                row["recorded"] = MISSING
            else:
                differing = compare_with_recorded(rerun_dir, recorded(str(entry["reproduces"])))
                row["recorded"] = IDENTICAL if not differing else DIFFERS
                row["recorded_problems"] = differing
        if rerun_dir is None or original_dir is None:
            row.update(
                {
                    "verdict": MISSING,
                    "not_complete": [t for t, d in ((original_id, original_dir), (rerun_id, rerun_dir)) if d is None],
                }
            )
        else:
            problems = compare_runs(original_dir, rerun_dir, roots)
            row.update(
                {
                    "verdict": IDENTICAL if not problems else DIFFERS,
                    "problems": problems,
                    "original_git_sha": _sha(original_dir),
                    "rerun_git_sha": _sha(rerun_dir),
                }
            )
        pairs.append(row)
    counts: dict[str, int] = {}
    recorded_counts: dict[str, int] = {}
    for row in pairs:
        counts[str(row["verdict"])] = counts.get(str(row["verdict"]), 0) + 1
        if "recorded" in row:
            recorded_counts[str(row["recorded"])] = recorded_counts.get(str(row["recorded"]), 0) + 1
    return {"pairs": pairs, "counts": counts, "recorded_counts": recorded_counts}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_rerun_compare", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=RERUN_MANIFEST)
    p.add_argument("--artifacts-dir", type=Path, required=True)
    p.add_argument("--root", action="append", default=[], help="a checkout a run was made from (repeatable)")
    p.add_argument("--out", type=Path, default=OUT)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    artifacts_dir = args.artifacts_dir.resolve()
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        document = compare_manifest(
            manifest,
            lambda trial_id: completed_run_dir(trial_id, attempts, artifacts_dir),
            [str(Path(r)) for r in args.root],
        )
    except (OSError, KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"pairs": document["counts"], "recorded": document["recorded_counts"]}, indent=1))
    return 0 if set(document["counts"]) | set(document["recorded_counts"]) <= {IDENTICAL} else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
