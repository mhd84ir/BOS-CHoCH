"""Gate C of family H3 (``docs/decisions/gate_c_h3.md``): the registry bootstrap file of the decision-window campaign.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/decisions/gate_c_h3_evidence/export_registered_trials_h3_decision.py \\
        --registry state/trials.db [--out config/registered_trials_h3_decision_2026-11-03.json]

Writes the 47 rows of the campaign of 2026-10-31 → 2026-11-03 (trial prefix ``h3r2``: the 28 base trials of
``docs/HYPOTHESIS_H3.md`` §9, the 18 decision-window grid points of H3b, the grid point killed at the Claude desktop
app's restart and its retry; 46 ``completed``, 1 ``failed``) **as stored** in the program registry: every registry
column, ``seq`` dropped, the parsed views ``params`` / ``metrics`` / ``notes`` omitted because the loader rebuilds them
from the ``*_json`` text (``cts.validation.registry.load_historical_trials``: the text wins when both are present, so
the export round-trips exactly). Nothing is stripped — the ``per_symbol`` block stays inside ``metrics_json`` — because
a row that differs from the stored one makes the idempotent import at bootstrap raise on the machine that ran the
campaign (``TrialRegistry.import_historical``). The file is imported at bootstrap like every
``config/registered_trials_*.json`` (task E-36), so that a fresh registry's ``count_all()`` is **87** (rule R1), as the
gate saw it.

Nothing here reads market data or changes a registry row.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRegistry

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "config" / "registered_trials_h3_decision_2026-11-03.json"
PREFIX = "h3r2-"
EXPECTED = {"completed": 46, "failed": 1}

NOTE = (
    "The 47 validation-reading trials of the decision-window campaign of family H3 (docs/HYPOTHESIS_H3.md §9; trial "
    "prefix h3r2), run 2026-10-31T13:49Z → 2026-11-03T06:49Z by scripts/experiments/run_h3_campaign.py from a clean "
    "detached checkout of main at 5627a20 (the merge of E-50) against the program registry and the program data "
    "store, on the user's word: the two decision runs, the five baselines and the 21 cost re-runs at 0.5x / 2x / 3x "
    "(28 base trials, all completed); the 18-point decision-window grid of H3b, rank_carry_buffered, the only variant "
    "that passed E1-E5, E8 and E9 (19 rows: h3r2-grid-h3b-l3n30q30 was killed with the Claude Code session's process "
    "tree when the Claude desktop app was restarted on 2026-11-02 at about 21:11Z, 33.4 % into its window, no number "
    "read, row closed failed by the orchestrator and retried as h3r2-grid-h3b-l3n30q30-r2 under the same prefix with "
    "every completed trial reused; docs/HYPOTHESIS_H3_ERRATA.md E5). No inverted-signal run was spent: H3a was killed "
    "at E4 and H3b at E6, and T10 is conditional on reaching E7 alive. Gate C: FAIL for both variants "
    "(docs/decisions/gate_c_h3.md; evidence docs/decisions/gate_c_h3_evidence/). Every row counts under rule R1 (§9: "
    "crashed runs and retries count), so the program-wide count is 87 = 40 before the campaign + 47. Exported from "
    "the main checkout's state/trials.db as stored (every registry column, seq dropped, the parsed params / metrics / "
    "notes views omitted because the loader rebuilds them from the *_json text; nothing stripped, the per_symbol "
    "block included), so that the idempotent import at bootstrap matches the rows on the machine that ran them and "
    "reproduces them in every fresh registry, like every config/registered_trials_*.json."
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args(argv)
    with TrialRegistry(args.registry) as reg:
        records = sorted((r for r in reg.trials("H3") if r.trial_id.startswith(PREFIX)), key=lambda r: r.seq or 0)
    counts = {s: sum(1 for r in records if r.status == s) for s in {r.status for r in records}}
    if len(records) != sum(EXPECTED.values()) or counts != EXPECTED:
        print(f"refused: expected {EXPECTED} h3r2 rows, found {len(records)} with {counts}", file=sys.stderr)
        return 2
    if not all(r.reads_validation and r.hypothesis_id == "H3" for r in records):
        print("refused: a row is not a validation-reading H3 trial", file=sys.stderr)
        return 2
    rows = []
    for r in records:
        d = r.to_dict()
        for k in ("seq", "params", "metrics", "notes"):
            d.pop(k, None)
        rows.append(d)
    payload = {
        "note": NOTE,
        "source": {
            "file": (
                "state/trials.db (gitignored, main checkout), the 47 rows with trial_id prefix h3r2- as closed by "
                "2026-11-03T06:48:53Z"
            ),
            "method": (
                "TrialRecord.to_dict() with seq and the parsed params / metrics / notes views dropped; "
                "no field changed, nothing stripped"
            ),
            "recorded_by": "orchestrator, 2026-11-03",
            "campaign_export": (
                "docs/decisions/gate_c_h3_evidence/registry_export.json.gz (the runner's own export of the whole "
                "registry at the end of the campaign, 123 rows)"
            ),
        },
        "trials": rows,
    }
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(rows)} rows: {counts}; {args.out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
