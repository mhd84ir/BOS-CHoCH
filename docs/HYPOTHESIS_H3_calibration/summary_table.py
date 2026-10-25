"""E-47: one row per calibration run (docs/HYPOTHESIS_H3.md §12.1) and the exported registry rows.

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/summary_table.py [--registry state/trials.db]

Reads every ``artifacts/runs/e47-calibration-*`` directory, prints the markdown table of §12.1 (trial id, window,
the four hashes and the git SHA, the headline metrics) and writes ``docs/HYPOTHESIS_H3_calibration/registry_rows.json``
with the ``H3-dev`` rows of the registry (train-only, ``reads_validation = 0``; they never enter the R1 count and
are **not** a ``config/registered_trials_*.json`` file, which the bootstrap would import).
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from cts.analytics.metrics import annualized_sharpe, max_drawdown
from cts.config.loader import load_risk_limits
from cts.validation.registry import TrialRegistry

ap = argparse.ArgumentParser()
ap.add_argument("--registry", type=Path, default=Path("state/trials.db"))
ap.add_argument("--runs", type=Path, default=Path("artifacts/runs"))
args = ap.parse_args()

runs = sorted(p for p in args.runs.glob("e47-calibration-*") if (p / "metrics.json").is_file())
risk_names = {load_risk_limits(f).config_hash: f.name for f in Path("config/risk").glob("*.yaml")}
print(
    "| trial id | strategy / costs / risk | window (UTC) | config · risk · execution · data · git | net return | Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | f mean · σ̂ mean · gross mean / max | skipped · refused · halts |"  # noqa: E501
)
print("|---|---|---|---|---:|---:|---:|---|---|---|---|")
for p in runs:
    m = json.load(open(p / "metrics.json"))
    t = json.load(open(p / "trial.json"))
    cfg = json.load(open(p / "config.json"))
    eq = [float(r["equity_usd"]) for r in csv.DictReader(open(p / "equity.csv"))]
    rets = np.diff(eq) / np.array(eq[:-1])
    initial = float(m["initial_equity_usd"])
    alloc = m.get("allocation", {})
    risk_name = risk_names.get(t["risk_config_hash"], t["risk_config_hash"][:8])
    refused = m.get("rejected_decisions", 0)
    w = t["notes"]["window_utc"]
    print(
        f"| `{t['trial_id']}` | {t['strategy']} / {t['cost_multiplier']}× / {risk_name} | {w['start'][:10]} → {w['end'][:19]}Z | "  # noqa: E501
        f"`{t['config_hash'][:8]}` · `{t['risk_config_hash'][:8]}` · `{t['execution_config_hash'][:8]}` · `{t['data_manifest_hash'][:8]}` · `{t['git_sha'][:8]}` | "  # noqa: E501
        f"{eq[-1] / initial - 1:+.2%} | {annualized_sharpe(rets):.2f} | {max_drawdown(eq, initial).max_drawdown_fraction:.2%} | "  # noqa: E501
        f"{m['fills']} · {m['closed_trades']} · {m['forced_closes']} | {float(m['funding_received_usd']):.0f} / {float(m['funding_paid_usd']):.0f} · {float(m['fees_usd']):.0f} | "  # noqa: E501
        f"{float(alloc.get('scale_mean', 0)):.3f} · {float(alloc.get('sigma_hat_annual_mean') or 0):.3f} · {float(m.get('gross_exposure_fraction_mean', 0)):.3f} / {float(m.get('gross_exposure_fraction_max', 0)):.3f} | "  # noqa: E501
        f"{alloc.get('skipped_orders', 0)} · {refused} · {m.get('halts', 0)} |"
    )

if args.registry.is_file():
    with TrialRegistry(args.registry) as reg:
        rows = [r.to_dict() for r in reg.trials("H3-dev") if r.trial_id.startswith("e47-calibration-")]
        assert all(not r["reads_validation"] for r in rows), "a calibration run read the validation split"
        for (
            r
        ) in rows:  # the per-symbol block of the portfolio metrics (237 symbols × 12 runs, 5 MB) stays in artifacts/  # noqa: E501
            if isinstance(r.get("metrics"), dict):
                r["metrics"] = {k: v for k, v in r["metrics"].items() if k != "per_symbol"}
            r["metrics_json"] = json.dumps(r["metrics"], sort_keys=True, default=str) if r.get("metrics") else None
            if isinstance(r.get("notes"), dict):  # the per-symbol hash map (237 entries) likewise; the set hash stays
                r["notes"] = {k: v for k, v in r["notes"].items() if k != "per_symbol_data_manifest_hash"}
                r["notes_json"] = json.dumps(r["notes"], sort_keys=True, default=str)
        total = reg.count_all()
    out = Path("docs/HYPOTHESIS_H3_calibration/registry_rows.json")
    out.write_text(
        json.dumps(
            {
                "note": "H3-dev train-only calibration trials of E-47 (reads_validation = 0, outside the R1 count); not a bootstrap file; metrics without the per_symbol block and notes without per_symbol_data_manifest_hash (artifacts/runs/<trial_id>/ has both)",  # noqa: E501
                "count_all_validation_reading": total,
                "trials": rows,
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
        + "\n"
    )
    print(
        f"\nregistry {args.registry}: {len(rows)} H3-dev calibration rows exported to {out}; count_all() = {total} (unchanged by them)"  # noqa: E501
    )
