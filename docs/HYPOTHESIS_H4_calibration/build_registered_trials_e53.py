"""E-53 (the freeze; docs/decisions/h4_freeze.md D1, D2): the registry bootstrap file of the H4 freeze.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H4_calibration/build_registered_trials_e53.py \\
        --e51-registry .claude/worktrees/e51-momentum/state/trials.db

``config/registered_trials_h4_dev.json``: the 83 train-only ``H4-dev`` rows of the development history — the two E-51
integration runs of 2026-11-03 (**D1**; ``e51-rank_momentum-burnin``, ``e51-rank_momentum_buffered-burnin``, read from
the gitignored registry of the E-51 worktree, which this script opens read only), the eleven calibration runs of E-52a
(**D2**; ``registry_rows_e52.json``) and the 70 trials of its burn-in campaign (``registry_rows_e52_campaign.json``) —
every one ``reads_validation = 0``, status ``completed``, window end 2021-01-31T23:59:59.999Z, with E-45's stripping
convention applied (metrics without the ``per_symbol`` block, notes without ``per_symbol_data_manifest_hash``;
``artifacts/runs/<trial_id>/`` of the worktree that made the run holds both). Outside rule R1's count.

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
CALIBRATION = ROOT / "docs" / "HYPOTHESIS_H4_calibration"
BURN_IN_END_MS = 1_612_137_599_999
E51_TRIALS: tuple[str, ...] = ("e51-rank_momentum-burnin", "e51-rank_momentum_buffered-burnin")
EXPORTS: tuple[tuple[str, str], ...] = (
    ("registry_rows_e52.json", "E-52a calibration (docs/HYPOTHESIS_H4.md §12.1)"),
    ("registry_rows_e52_campaign.json", "E-52a burn-in campaign (§12.2, campaign_e52.txt)"),
)
H4_DEV_NOTE = (
    "The 83 train-only H4-dev rows of the H4 development history (docs/decisions/h4_freeze.md D1 and D2, imported "
    "at the freeze): the two pre-draft E-51 integration runs of 2026-11-03 (code 9291a6a, the second -dirty with "
    "uncommitted documentation files; config/risk/h3_dev.yaml; made before any H4 document existed, so the family "
    "guard did not restrict H4-dev, and the window end was kept by discipline; docs/HYPOTHESIS_H4.md section 0, "
    "section 6), the eleven calibration runs of E-52a (section 12.1) and the 70 trials of its burn-in campaign "
    "(section 12.2). Every row has reads_validation = 0, status completed and the burn-in window end "
    "2021-01-31T23:59:59.999Z; none counts under rule R1. The rows carry every registry field as exported, with "
    "E-45's convention: metrics without the per_symbol block and notes without per_symbol_data_manifest_hash "
    "(artifacts/runs/<trial_id>/ of the worktree that made the run holds both). Imported into a fresh registry at "
    "bootstrap like every config/registered_trials_*.json (task E-36), so that the complete development history is "
    "in the program registry before the first decision-window trial (section 13 checklist item 2)."
)


def stripped(row: dict[str, object]) -> dict[str, object]:
    """E-45's export convention (a no-op on the rows E-52a already exported that way)."""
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


def e51_rows(registry: Path) -> list[dict[str, object]]:
    """The two integration rows of the E-51 worktree's registry, opened read only (nothing is written there)."""
    conn = sqlite3.connect(f"file:{registry.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        marks = ", ".join("?" for _ in E51_TRIALS)
        rows = conn.execute(f"SELECT * FROM trials WHERE trial_id IN ({marks})", E51_TRIALS).fetchall()
    finally:
        conn.close()
    assert sorted(str(r["trial_id"]) for r in rows) == sorted(E51_TRIALS), [str(r["trial_id"]) for r in rows]
    return [TrialRecord.from_row(r).to_dict() for r in rows]


def check(rows: list[dict[str, object]]) -> None:
    ids = [str(r["trial_id"]) for r in rows]
    assert len(ids) == len(set(ids)), "duplicate trial id"
    for r in rows:
        TrialRecord.from_mapping(r)  # the registry accepts the row
        assert r["hypothesis_id"] == "H4-dev" and r["status"] == "completed", r["trial_id"]
        assert r["reads_validation"] is False and r["window_end_ms"] == BURN_IN_END_MS, r["trial_id"]
        assert "per_symbol" not in r["metrics"] and "per_symbol_data_manifest_hash" not in r["notes"]  # type: ignore[operator]


def build(e51_registry: Path, out: Path) -> int:
    rows = [stripped(r) for r in e51_rows(e51_registry)]
    sources: list[dict[str, object]] = [
        {
            "file": ".claude/worktrees/e51-momentum/state/trials.db (gitignored, the E-51 worktree)",
            "rows": len(rows),
            "what": "E-51 integration runs (docs/HYPOTHESIS_H4.md §0, §6)",
        }
    ]
    for name, what in EXPORTS:
        exported = json.loads((CALIBRATION / name).read_text(encoding="utf-8"))["rows"]
        rows += [stripped(dict(r)) for r in exported]
        sources.append({"file": f"docs/HYPOTHESIS_H4_calibration/{name}", "rows": len(exported), "what": what})
    rows.sort(key=lambda r: str(r["created_utc"]))
    check(rows)
    assert len(rows) == 83, len(rows)
    payload = {"note": H4_DEV_NOTE, "source": {"exports": sources, "recorded_by": "E-53 session"}, "trials": rows}
    out.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--e51-registry", type=Path, required=True, help="the E-51 worktree's state/trials.db (read only)")
    ap.add_argument("--config-dir", type=Path, default=ROOT / "config")
    args = ap.parse_args()
    out = args.config_dir / "registered_trials_h4_dev.json"
    print(f"{out}: {build(args.e51_registry, out)} train-only H4-dev rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
