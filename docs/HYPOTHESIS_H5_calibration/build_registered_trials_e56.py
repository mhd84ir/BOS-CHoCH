"""E-56 (the closure; docs/decisions/h5_freeze.md D1, D2, docs/decisions/gate_c_h5.md): H5's registry bootstrap file.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H5_calibration/build_registered_trials_e56.py \\
        --e54-registry state/e54_trials_copy.db

``--e54-registry`` is a copy of the gitignored registry of the E-54 worktree
(``.claude/worktrees/e54-tsm-458cb0/state/trials.db``), which this script opens read only.

``config/registered_trials_h5_dev.json``: the 69 train-only ``H5-dev`` rows of the development history — the two E-54
smoke runs of 2026-11-06 (**D1**; ``e54-tsm_vol_scaled-smoke``, ``e54-tsm_vol_scaled_banded-smoke``) and the 67 rows of
E-55 (**D2**; ``registry_rows_e55.json``: the nine calibration runs and the 58 trials of the burn-in campaign) — every
one ``reads_validation = 0``, status ``completed``, window end no later than 2021-01-31T23:59:59.999Z, with E-45's
stripping convention applied (metrics without the ``per_symbol`` block, notes without
``per_symbol_data_manifest_hash``; ``artifacts/runs/<trial_id>/`` of the worktree that made the run holds both). Outside
rule R1's count.

Nothing here reads market data; the registry imports the file at bootstrap like every ``config/registered_trials_*``
file (idempotent).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from cts.validation.registry import TrialRecord

ROOT = Path(__file__).resolve().parents[2]
CALIBRATION = ROOT / "docs" / "HYPOTHESIS_H5_calibration"
BURN_IN_END_MS = 1_612_137_599_999
E54_TRIALS: tuple[str, ...] = ("e54-tsm_vol_scaled-smoke", "e54-tsm_vol_scaled_banded-smoke")
EXPORT = "registry_rows_e55.json"
H5_DEV_NOTE = (
    "The 69 train-only H5-dev rows of the H5 development history (docs/decisions/h5_freeze.md D1 and D2, imported at "
    "the closure of 2026-11-07, docs/decisions/gate_c_h5.md): the two E-54 smoke runs of 2026-11-06 (code 5381ca3, "
    "92 days of 2020, docs/HYPOTHESIS_H5_calibration/e54_smoke_runs.txt), the nine calibration runs of E-55 "
    "(docs/HYPOTHESIS_H5.md section 12.1) and the 58 trials of its burn-in campaign (section 12.2; code 903440e), "
    "the 36 burn-in grid points on which both variants fired E6 among them. Every row has reads_validation = 0, "
    "status completed and a window end no later than 2021-01-31T23:59:59.999Z; none counts under rule R1. The rows "
    "carry every registry field as exported, with E-45's convention: metrics without the per_symbol block and notes "
    "without per_symbol_data_manifest_hash (artifacts/runs/<trial_id>/ of the worktree that made the run holds both). "
    "Imported into a fresh registry at bootstrap like every config/registered_trials_*.json (task E-36), so that the "
    "registry records every run of the family, which closed before its freeze and has no row under H5."
)


def stripped(row: dict[str, object]) -> dict[str, object]:
    """E-45's export convention (a no-op on the rows E-55 already exported that way)."""
    out = {k: v for k, v in row.items() if k != "seq"}
    metrics = out.get("metrics")
    if isinstance(metrics, dict):
        out["metrics"] = {k: v for k, v in metrics.items() if k != "per_symbol"}
        out["metrics_json"] = json.dumps(out["metrics"], sort_keys=True, default=str)
    notes = out.get("notes")
    if isinstance(notes, dict):
        out["notes"] = {k: v for k, v in notes.items() if k != "per_symbol_data_manifest_hash"}
        out["notes_json"] = json.dumps(out["notes"], sort_keys=True, default=str)
    out["reads_validation"] = bool(out.get("reads_validation"))
    return out


def e54_rows(registry: Path) -> list[dict[str, object]]:
    """The two smoke rows of the copy of the E-54 worktree's registry, opened read only (nothing is written there)."""
    conn = sqlite3.connect(f"file:{registry.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        marks = ", ".join("?" for _ in E54_TRIALS)
        rows = conn.execute(f"SELECT * FROM trials WHERE trial_id IN ({marks})", E54_TRIALS).fetchall()
    finally:
        conn.close()
    assert sorted(str(r["trial_id"]) for r in rows) == sorted(E54_TRIALS), [str(r["trial_id"]) for r in rows]
    return [TrialRecord.from_row(r).to_dict() for r in rows]


def check(rows: list[dict[str, object]]) -> None:
    ids = [str(r["trial_id"]) for r in rows]
    assert len(ids) == len(set(ids)), "duplicate trial id"
    for r in rows:
        TrialRecord.from_mapping(r)  # the registry accepts the row
        assert r["hypothesis_id"] == "H5-dev" and r["status"] == "completed", r["trial_id"]
        assert r["reads_validation"] is False and int(str(r["window_end_ms"])) <= BURN_IN_END_MS, r["trial_id"]
        assert "per_symbol" not in r["metrics"] and "per_symbol_data_manifest_hash" not in r["notes"]  # type: ignore[operator]


def build(e54_registry: Path, out: Path) -> int:
    rows = [stripped(r) for r in e54_rows(e54_registry)]
    exported = json.loads((CALIBRATION / EXPORT).read_text(encoding="utf-8"))["rows"]
    sources: list[dict[str, object]] = [
        {
            "file": ".claude/worktrees/e54-tsm-458cb0/state/trials.db (gitignored, the E-54 worktree; a copy read)",
            "rows": len(rows),
            "what": "E-54 smoke runs (docs/HYPOTHESIS_H5.md §0; e54_smoke_runs.txt)",
        },
        {
            "file": f"docs/HYPOTHESIS_H5_calibration/{EXPORT}",
            "rows": len(exported),
            "what": "E-55 calibration and burn-in campaign (§12.1, §12.2, campaign_e55.txt)",
        },
    ]
    rows += [stripped(dict(r)) for r in exported]
    rows.sort(key=lambda r: str(r["created_utc"]))
    check(rows)
    assert len(rows) == 69, len(rows)
    payload = {"note": H5_DEV_NOTE, "source": {"exports": sources, "recorded_by": "E-56 session"}, "trials": rows}
    out.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--e54-registry", type=Path, required=True, help="a copy of the E-54 worktree's registry")
    ap.add_argument("--config-dir", type=Path, default=ROOT / "config")
    args = ap.parse_args()
    out = args.config_dir / "registered_trials_h5_dev.json"
    print(f"{out}: {build(args.e54_registry, out)} train-only H5-dev rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
