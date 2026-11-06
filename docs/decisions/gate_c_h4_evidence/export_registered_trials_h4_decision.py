"""Gate C of family H4 (``docs/decisions/gate_c_h4.md``): the registry bootstrap file of the decision-window campaign.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/decisions/gate_c_h4_evidence/export_registered_trials_h4_decision.py \\
        --registry state/trials.db [--out config/registered_trials_h4_decision_2026-11-04.json]

Writes the one row of the campaign of 2026-11-04 (trial prefix ``h4``): ``h4-h4a-1x``, the decision run of H4a,
killed at E8 (concentration) so that §9 spent nothing further (the twenty H3 baseline rows the plan adopted are H3's,
already in ``config/registered_trials_h3_decision_2026-11-03.json``), **as stored** in the program registry: every
registry column, ``seq`` dropped, the parsed views ``params`` / ``metrics`` / ``notes`` omitted because the loader
rebuilds them from the ``*_json`` text (``cts.validation.registry.load_historical_trials``: the text wins when both are
present, so the export round-trips exactly). Nothing is stripped — the ``per_symbol`` block stays inside
``metrics_json`` — because a row that differs from the stored one makes the idempotent import at bootstrap raise on the
machine that ran the campaign (``TrialRegistry.import_historical``). The file is imported at bootstrap like every
``config/registered_trials_*.json`` (task E-36), so that a fresh registry's ``count_all()`` is **88** (rule R1), as
every later family's gate will see it.

Nothing here reads market data or changes a registry row.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRegistry

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "config" / "registered_trials_h4_decision_2026-11-04.json"
PREFIX = "h4-"
EXPECTED = {"completed": 1}

NOTE = (
    "The one validation-reading trial of the decision-window campaign of family H4 (docs/HYPOTHESIS_H4.md §9; trial "
    "prefix h4), run 2026-11-04T22:58Z → 23:45Z by scripts/experiments/run_h3_campaign.py from a clean detached "
    "checkout of main at b67f780 (the merge of the H4 freeze, PR #26; tag h4-frozen at 402f953) against the program "
    "registry and the program data store, on the user's word, with the twenty H3 baseline rows h3r2-base-* adopted "
    "(nothing new read for them): h4-h4a-1x, rank_momentum at the primary configuration and 1x costs, completed, "
    "killed at E8 (concentration: the three largest per-symbol nets, TRBUSDT, AXSUSDT and SOLUSDT, are 67.1 % of the "
    "net PnL, above the 50 % level) after passing E0, E2, E1, E3 (H1's reading) and E9, so that §9's order spent "
    "nothing further — no baseline re-run, no cost re-run, no grid, no inverted run. Gate C: FAIL "
    "(docs/decisions/gate_c_h4.md; evidence docs/decisions/gate_c_h4_evidence/). The row counts under rule R1, so the "
    "program-wide count is 88 = 87 before the campaign + 1. Exported from the main checkout's state/trials.db as "
    "stored (every registry column, seq dropped, the parsed params / metrics / notes views omitted because the loader "
    "rebuilds them from the *_json text; nothing stripped, the per_symbol block included), so that the idempotent "
    "import at bootstrap matches the row on the machine that ran it and reproduces it in every fresh registry, like "
    "every config/registered_trials_*.json."
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args(argv)
    with TrialRegistry(args.registry) as reg:
        records = sorted((r for r in reg.trials("H4") if r.trial_id.startswith(PREFIX)), key=lambda r: r.seq or 0)
    counts = {s: sum(1 for r in records if r.status == s) for s in {r.status for r in records}}
    if len(records) != sum(EXPECTED.values()) or counts != EXPECTED:
        print(f"refused: expected {EXPECTED} h3r2 rows, found {len(records)} with {counts}", file=sys.stderr)
        return 2
    if not all(r.reads_validation and r.hypothesis_id == "H4" for r in records):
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
                "state/trials.db (gitignored, main checkout), the one row with trial_id prefix h4- as closed at "
                "2026-11-04T23:45:47Z"
            ),
            "method": (
                "TrialRecord.to_dict() with seq and the parsed params / metrics / notes views dropped; "
                "no field changed, nothing stripped"
            ),
            "recorded_by": "orchestrator, 2026-11-06",
            "campaign_export": (
                "docs/decisions/gate_c_h4_evidence/registry_export.json.gz (the runner's own export of the whole "
                "registry at the end of the campaign, 206 rows)"
            ),
        },
        "trials": rows,
    }
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(rows)} rows: {counts}; {args.out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
