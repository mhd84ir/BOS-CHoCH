"""E-48 (the freeze; docs/decisions/h3_freeze.md D1, D3, D6): the two registry bootstrap files of the freeze.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/build_registered_trials_e48.py \\
        [--probes state/orchestrator_probes_2026-10-24.json]

* ``config/registered_trials_h3_dev.json`` (**D3**): the 34 train-only ``H3-dev`` rows of the development history —
  the twelve calibration runs of E-47 (``registry_rows.json``), the five E-45 pre-flight runs
  (``registry_rows_e45_preflight.json``), the twelve regenerated calibration runs and the five campaign runs of E-46
  (``registry_rows_e46.json``, ``registry_rows_e46_campaign.json``) — every one ``reads_validation = 0``, status
  ``completed``, window end 2021-01-31T23:59:59.999Z, with E-45's stripping convention applied again (metrics without
  the ``per_symbol`` block, notes without ``per_symbol_data_manifest_hash``; ``artifacts/runs/<trial_id>/`` of the
  worktree that made the run holds both). Outside rule R1's count.
* ``config/registered_trials_orchestrator_probes_2026-10-24.json`` (**D1**, **D6**): the orchestrator's two CLI probes
  of the E-47 family guards, read from the gitignored ``state/orchestrator_probes_2026-10-24.json`` of the main
  checkout — ``probe-h1-val`` (H1, ``flat``, BTCUSDT, one validation day 2024-03-01: validation-reading, so rule R1's
  count becomes 39) and ``probe-h3dev-train`` (``H3-dev``, ``buy_hold``, BTCUSDT, 2021-03-01 → 2021-03-02, train
  split: not counted). Written only when ``--probes`` names the source file.

Nothing here reads market data; the registry imports both files at bootstrap like every ``config/registered_trials_*``
file (idempotent).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cts.validation.registry import TrialRecord

ROOT = Path(__file__).resolve().parents[2]
CALIBRATION = ROOT / "docs" / "HYPOTHESIS_H3_calibration"
BURN_IN_END_MS = 1_612_137_599_999
EXPORTS: tuple[tuple[str, str, str], ...] = (
    ("registry_rows.json", "trials", "E-47 calibration (docs/HYPOTHESIS_H3.md §12.1)"),
    ("registry_rows_e45_preflight.json", "trials", "E-45 pre-flight (§12.3's successor paragraph)"),
    ("registry_rows_e46.json", "rows", "E-46 regenerated calibration (outputs_e46.txt)"),
    ("registry_rows_e46_campaign.json", "rows", "E-46 burn-in campaign (campaign_e46.txt)"),
)
H3_DEV_NOTE = (
    "The 34 train-only H3-dev rows of the H3 development history (docs/decisions/h3_freeze.md D3, imported at the "
    "freeze, 2026-10-28): the twelve calibration runs of E-47 (docs/HYPOTHESIS_H3.md §12.1), the five E-45 pre-flight "
    "runs (§12.3's successor paragraph), the twelve regenerated calibration runs and the five burn-in campaign runs of "
    "E-46 (docs/HYPOTHESIS_H3_calibration/outputs_e46.txt, campaign_e46.txt). Every row has reads_validation = 0, "
    "status completed and the burn-in window end 2021-01-31T23:59:59.999Z; none counts under rule R1. The rows carry "
    "every registry field as exported, with E-45's convention: metrics without the per_symbol block and notes without "
    "per_symbol_data_manifest_hash (artifacts/runs/<trial_id>/ of the worktree that made the run holds both). Imported "
    "into a fresh registry at bootstrap like every config/registered_trials_*.json (task E-36), so that the complete "
    "development history is in the program registry before the first decision-window trial (§13 checklist item 2)."
)
PROBES_NOTE = (
    "The orchestrator's two CLI probes of the E-47 family guards on 2026-10-24 (rows created 2026-10-23T20:31Z; "
    "scratch registry, worktree e47-h3-prereg-7a4129 at 19b2cf6), registered in the program registry at the freeze "
    "(docs/decisions/h3_freeze.md D1 and D6, 2026-10-28). probe-h1-val: a one-day flat run under H1 on 2024-03-01 "
    "(BTCUSDT, no exposure by construction) that read one validation-split day outside the program registry — "
    "validation-reading, so rule R1's count becomes 39 (docs/HYPOTHESIS_H3.md §0, §8, §9). probe-h3dev-train: "
    "buy_hold on BTCUSDT alone under H3-dev, 2021-03-01 → 2021-03-02 (two days of the train split that lie inside H3's "
    "decision window), warm-up 8,760 bars, one fill — train-only (reads_validation = 0, not counted), no carry logic, "
    "universe or H3 strategy ran, so no information about H3 came out of it; disclosed in "
    "docs/HYPOTHESIS_H3_ERRATA.md. Imported at bootstrap like every config/registered_trials_*.json (idempotent)."
)


def stripped(row: dict[str, object]) -> dict[str, object]:
    """E-45's export convention applied again (a no-op on rows already exported that way)."""
    out = {k: v for k, v in row.items() if k != "seq"}
    metrics = out.get("metrics")
    if isinstance(metrics, dict):
        out["metrics"] = {k: v for k, v in metrics.items() if k != "per_symbol"}
        out["metrics_json"] = json.dumps(out["metrics"], sort_keys=True, default=str)
    elif isinstance(out.get("metrics_json"), str):
        loaded = json.loads(str(out["metrics_json"]))
        if isinstance(loaded, dict):
            out["metrics"] = {k: v for k, v in loaded.items() if k != "per_symbol"}
            out["metrics_json"] = json.dumps(out["metrics"], sort_keys=True, default=str)
    notes = out.get("notes")
    if isinstance(notes, dict):
        out["notes"] = {k: v for k, v in notes.items() if k != "per_symbol_data_manifest_hash"}
        out["notes_json"] = json.dumps(out["notes"], sort_keys=True, default=str)
    out["reads_validation"] = bool(out.get("reads_validation"))
    return out


def expanded(row: dict[str, object]) -> dict[str, object]:
    """A row as the probes file holds it (``*_json`` text only) with the expanded copies added; no stripping."""
    out = {k: v for k, v in row.items() if k != "seq"}
    for key in ("params", "metrics", "notes"):
        text = out.get(f"{key}_json")
        if isinstance(text, str) and key not in out:
            out[key] = json.loads(text)
    out["reads_validation"] = bool(out.get("reads_validation"))
    return out


def check(rows: list[dict[str, object]], *, train_only: bool) -> None:
    ids = [str(r["trial_id"]) for r in rows]
    assert len(ids) == len(set(ids)), "duplicate trial id"
    for r in rows:
        TrialRecord.from_mapping(r)  # the registry accepts the row
        assert r["status"] == "completed", r["trial_id"]
        if train_only:
            assert r["reads_validation"] is False and r["hypothesis_id"] == "H3-dev", r["trial_id"]
            assert r["window_end_ms"] == BURN_IN_END_MS, r["trial_id"]
            assert "per_symbol" not in r["metrics"] and "per_symbol_data_manifest_hash" not in r["notes"]  # type: ignore[operator]


def build_h3_dev(out: Path) -> int:
    rows: list[dict[str, object]] = []
    sources: list[dict[str, object]] = []
    for name, key, what in EXPORTS:
        payload = json.loads((CALIBRATION / name).read_text(encoding="utf-8"))
        exported = payload[key]
        rows += [stripped(dict(r)) for r in exported]
        sources.append({"file": f"docs/HYPOTHESIS_H3_calibration/{name}", "rows": len(exported), "what": what})
    rows.sort(key=lambda r: str(r["created_utc"]))
    check(rows, train_only=True)
    assert len(rows) == 34, len(rows)
    payload = {
        "note": H3_DEV_NOTE,
        "source": {"exports": sources, "recorded_by": "E-48 session, 2026-10-28"},
        "trials": rows,
    }
    out.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return len(rows)


def build_probes(source: Path, out: Path) -> int:
    payload = json.loads(source.read_text(encoding="utf-8"))
    rows = [expanded(dict(r)) for r in payload["trials"]]
    rows.sort(key=lambda r: str(r["created_utc"]))
    check(rows, train_only=False)
    by_id = {str(r["trial_id"]): r for r in rows}
    assert set(by_id) == {"probe-h1-val", "probe-h3dev-train"}, sorted(by_id)
    h1 = by_id["probe-h1-val"]
    assert h1["hypothesis_id"] == "H1" and h1["reads_validation"] is True and h1["split"] == "validation"
    dev = by_id["probe-h3dev-train"]
    assert dev["hypothesis_id"] == "H3-dev" and dev["reads_validation"] is False and dev["split"] == "train"
    record = {
        "note": PROBES_NOTE,
        "source": {
            "file": "state/orchestrator_probes_2026-10-24.json (gitignored, main checkout)",
            "original_note": payload.get("note"),
            "recorded_by": "E-48 session, 2026-10-28",
        },
        "trials": rows,
    }
    out.write_text(json.dumps(record, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--probes", type=Path, default=None, help="state/orchestrator_probes_2026-10-24.json")
    ap.add_argument("--config-dir", type=Path, default=ROOT / "config")
    args = ap.parse_args()
    n = build_h3_dev(args.config_dir / "registered_trials_h3_dev.json")
    print(f"{args.config_dir / 'registered_trials_h3_dev.json'}: {n} train-only H3-dev rows")
    if args.probes is not None:
        m = build_probes(args.probes, args.config_dir / "registered_trials_orchestrator_probes_2026-10-24.json")
        print(f"{args.config_dir / 'registered_trials_orchestrator_probes_2026-10-24.json'}: {m} probe rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
