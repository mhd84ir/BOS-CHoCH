"""E-55 evidence: export every ``H5-dev`` row of the scratch registry, with E-45's stripping convention, for E-56's
``config/registered_trials_h5_dev.json``.

Run from the repository root::

    .venv/bin/python docs/HYPOTHESIS_H5_calibration/export_rows_e55.py state/trials.db \\
        docs/HYPOTHESIS_H5_calibration/registry_rows_e55.json

Every row keeps every registry field except ``metrics["per_symbol"]`` (one block per symbol of the 237-symbol union)
and ``notes["per_symbol_data_manifest_hash"]``, which ``artifacts/runs/<trial_id>/`` holds in full — as
``docs/HYPOTHESIS_H4_calibration/export_rows_e52.py`` exports E-52a's rows. The file is **not** a bootstrap file
(``config/registered_trials_*`` hold the program's rows; these are imported into the program registry at the H5 freeze,
E-56, not now); it asserts, for every exported row, ``hypothesis_id = H5-dev``, ``reads_validation = 0``, status
``completed`` and a window end at or before the burn-in's 2021-01-31T23:59:59.999Z, and records ``count_all()`` (rule
R1's ``N``, 88 at the draft).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from cts.validation.registry import TrialRegistry  # noqa: E402

BURN_IN_END_MS = 1_612_137_599_999
NOTE = (
    "H5-dev train-only trials of E-55 (reads_validation = 0, outside the R1 count); not a bootstrap file (imported "
    "into the program registry at the H5 freeze, E-56); metrics without the per_symbol block and notes without "
    "per_symbol_data_manifest_hash (artifacts/runs/<trial_id>/ has both)"
)


def stripped(row: dict[str, object]) -> dict[str, object]:
    out = dict(row)
    metrics = out.get("metrics")
    if isinstance(metrics, dict):
        out["metrics"] = {k: v for k, v in metrics.items() if k != "per_symbol"}
        out["metrics_json"] = json.dumps(out["metrics"], sort_keys=True, default=str)
    notes = out.get("notes")
    if isinstance(notes, dict):
        out["notes"] = {k: v for k, v in notes.items() if k != "per_symbol_data_manifest_hash"}
        out["notes_json"] = json.dumps(out["notes"], sort_keys=True, default=str)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("registry", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    with TrialRegistry(args.registry) as reg:
        rows = [stripped(r.to_dict()) for r in reg.trials() if r.hypothesis_id == "H5-dev"]
        payload = {
            "exported_from": f"the E-55 worktree's {args.registry.name} (bootstrapped at 88 validation-reading rows)",
            "note": NOTE,
            "count_all": reg.count_all(),
            "count_all_all_splits": reg.count_all(all_splits=True),
            "h5_dev_validation_reading": reg.count("H5-dev"),
            "h5_dev_all_splits": reg.count("H5-dev", all_splits=True),
            "rows": rows,
        }
    for r in rows:
        assert r["hypothesis_id"] == "H5-dev" and not r["reads_validation"], r["trial_id"]
        assert r["status"] == "completed", r["trial_id"]
        assert int(str(r["window_end_ms"])) <= BURN_IN_END_MS, r["trial_id"]
        assert "per_symbol" not in r["metrics"] and "per_symbol_data_manifest_hash" not in r["notes"]  # type: ignore[operator]
    assert payload["h5_dev_validation_reading"] == 0
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(
        f"{args.out}: {len(rows)} H5-dev rows; count_all {payload['count_all']} (H5-dev validation-reading "
        f"{payload['h5_dev_validation_reading']}); every row train-only, completed, window end ≤ {BURN_IN_END_MS}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
