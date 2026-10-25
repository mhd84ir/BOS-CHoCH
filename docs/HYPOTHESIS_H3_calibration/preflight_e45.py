"""E-45 pre-flight comparison (docs/HYPOTHESIS_H3.md §12.3's successor paragraph; freeze checklist item 4).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/preflight_e45.py [--runs artifacts/runs] [--registry <trials.db>]

For each primary configuration (H3a ``rank_carry``, H3b ``rank_carry_buffered``) it compares the reference run under
``config/risk/h3_dev.yaml`` with the pre-flight run under the complete ``config/risk/h3.yaml``: (1) the reference
reproduces E-47's §12.1 run (``registry_rows.json``: final equity to the digit, fills, closed trades, fees, funding,
drawdown, refusals, forced closes); (2) the result files are byte-identical, or the differences are listed; (3) every
action of a §7.1–§7.6 limit in the pre-flight is counted (per-asset reductions, liquidity reductions, net-drift trims,
beta scale-downs, delisting-window entries / exits / closes, halts / resumes / stops, daily-loss flattens, refusals by
reason). The step-size run (``--exchange-step-sizes``) is reported against the pre-flight run when present. The
``H3-dev`` registry rows of the E-45 trials are exported to ``registry_rows_e45_preflight.json`` (train-only,
``reads_validation = 0``; not a bootstrap file).
"""

from __future__ import annotations

import argparse
import csv
import filecmp
import json
from decimal import Decimal
from pathlib import Path

from cts.validation.registry import TrialRegistry

E = Path("docs/HYPOTHESIS_H3_calibration")
FILES = ("equity.csv", "fills.jsonl", "per_bar.csv", "funding.jsonl", "decisions.jsonl", "forced_closes.jsonl")
E47 = {
    "rank_carry": "e47-calibration-rank_carry-burnin-2020H2-1x",
    "rank_carry_buffered": "e47-calibration-rank_carry_buffered-burnin-2020H2-1x",
}
REPRODUCED_KEYS = (
    "final_equity_usd",
    "net_pnl_usd",
    "fills",
    "closed_trades",
    "fees_usd",
    "funding_usd",
    "funding_received_usd",
    "funding_paid_usd",
    "max_drawdown_fraction",
    "rejected_decisions",
    "rejection_reasons",
    "forced_closes",
    "traded_notional_usd",
    "halts",
    "resumes",
)

ap = argparse.ArgumentParser()
ap.add_argument("--runs", type=Path, default=Path("artifacts/runs"))
ap.add_argument("--registry", type=Path, default=Path("state/trials.db"))
args = ap.parse_args()


def load(trial_id: str, name: str) -> dict[str, object]:
    path = args.runs / trial_id / name
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    data: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return data


def count_lines(trial_id: str, name: str) -> int:
    path = args.runs / trial_id / name
    return sum(1 for _ in path.open(encoding="utf-8")) if path.is_file() else 0


def actions(m: dict[str, object]) -> dict[str, object]:
    alloc = m.get("allocation", {})
    assert isinstance(alloc, dict)
    return {
        "approved_reductions": m.get("approved_reductions", {}),
        "rejection_reasons": m.get("rejection_reasons", {}),
        "net_drift_breaches": alloc.get("net_drift_breaches"),
        "net_drift_trims": alloc.get("net_drift_trims"),
        "net_drift_fraction_max": alloc.get("net_drift_fraction_max"),
        "beta_breaches": alloc.get("beta_breaches"),
        "beta_scale_downs": alloc.get("beta_scale_downs"),
        "sum_w_beta_abs_max": alloc.get("sum_w_beta_abs_max"),
        "btc_equivalent_fraction_max": alloc.get("btc_equivalent_fraction_max"),
        "beta_fail_closed_names": alloc.get("beta_fail_closed_names"),
        "skipped_delisting_window": alloc.get("skipped_delisting_window"),
        "delisting_window_entries": m.get("delisting_window_entries"),
        "delisting_window_in_window_entries": m.get("delisting_window_in_window_entries"),
        "delisting_window_exits": m.get("delisting_window_exits"),
        "delisting_window_triggers": m.get("delisting_window_triggers"),
        "delisting_window_symbols": m.get("delisting_window_symbols"),
        "delisting_window_decisions": m.get("delisting_window_decisions"),
        "delisting_window_closes": m.get("delisting_window_closes"),
        "halts": m.get("halts"),
        "resumes": m.get("resumes"),
        "stopped": m.get("stopped"),
        "risk_flatten_decisions": m.get("risk_flatten_decisions"),
        "risk_reduce_decisions": m.get("risk_reduce_decisions"),
        "liquidations": m.get("liquidations"),
        "forced_closes": m.get("forced_closes"),
    }


def first_difference(a: Path, b: Path) -> str:
    with a.open(encoding="utf-8") as fa, b.open(encoding="utf-8") as fb:
        for i, (la, lb) in enumerate(zip(fa, fb, strict=False), start=1):
            if la != lb:
                return f"line {i}: {la.strip()[:160]!r} vs {lb.strip()[:160]!r}"
    return f"line counts differ ({count_lines(a.parent.name, a.name)} vs {count_lines(b.parent.name, b.name)})"


e47_rows = {t["trial_id"]: t for t in json.load(open(E / "registry_rows.json", encoding="utf-8"))["trials"]}
for strategy in ("rank_carry", "rank_carry_buffered"):
    ref = f"e45-preflight-{strategy}-burnin-2020H2-h3dev"
    pre = f"e45-preflight-{strategy}-burnin-2020H2-h3"
    m_ref, m_pre = load(ref, "metrics.json"), load(pre, "metrics.json")
    t_ref, t_pre = load(ref, "trial.json"), load(pre, "trial.json")
    print(f"## {strategy}")
    print(
        f"reference {ref}: risk {str(t_ref['risk_config_hash'])[:12]} git {str(t_ref['git_sha'])[:12]} "
        f"data {str(t_ref['data_manifest_hash'])[:12]} execution {str(t_ref['execution_config_hash'])[:12]}"
    )
    print(f"pre-flight {pre}: risk {str(t_pre['risk_config_hash'])[:12]} git {str(t_pre['git_sha'])[:12]}")
    print(
        f"window end {t_ref['notes']['window_utc']['end']} reads_validation {t_ref['reads_validation']} / {t_pre['reads_validation']}"  # noqa: E501
    )  # noqa: E501
    # (1) the reference reproduces E-47
    e47 = e47_rows[E47[strategy]]["metrics"]
    same = {k: m_ref.get(k) == e47.get(k) for k in REPRODUCED_KEYS if k in e47}
    print(
        f"(1) reference reproduces E-47 {E47[strategy]} on {sum(same.values())}/{len(same)} metrics: "
        + ("all equal" if all(same.values()) else "DIFFER " + str([k for k, v in same.items() if not v]))
    )
    print(f"    final equity reference {m_ref['final_equity_usd']} | E-47 {e47['final_equity_usd']}")
    eq_ref = [r["equity_usd"] for r in csv.DictReader(open(args.runs / ref / "equity.csv", encoding="utf-8"))]
    print(f"    equity.csv rows {len(eq_ref)}, last {eq_ref[-1]}")
    # (2) byte comparison
    print("(2) pre-flight vs reference, byte comparison:")
    for name in FILES:
        a, b = args.runs / ref / name, args.runs / pre / name
        if filecmp.cmp(a, b, shallow=False):
            print(f"    {name}: identical ({count_lines(ref, name)} lines)")
        else:
            print(f"    {name}: DIFFER — {first_difference(a, b)}")
    print(
        f"    final equity pre-flight {m_pre['final_equity_usd']} (Δ {Decimal(str(m_pre['final_equity_usd'])) - Decimal(str(m_ref['final_equity_usd']))})"  # noqa: E501
    )  # noqa: E501
    # (3) the limits' actions
    print("(3) limit actions (reference → pre-flight):")
    a_ref, a_pre = actions(m_ref), actions(m_pre)
    for key in a_pre:
        flag = "" if a_ref[key] == a_pre[key] else "   <-- changed"
        print(f"    {key}: {a_ref[key]} → {a_pre[key]}{flag}")
    windows = args.runs / pre / "delisting_windows.jsonl"
    rows = [json.loads(ln) for ln in windows.open(encoding="utf-8")] if windows.is_file() else []
    for w in rows:
        print(
            f"    window {w['event']} {w['symbol']} at {w['close_ms']} triggers {w['triggers']} "
            f"in_window {w['in_window']} position {w['position_quantity']} cancelled {w['cancelled_orders']}"
        )
    # the step-size run
    steps = f"e45-preflight-{strategy}-burnin-2020H2-h3-steps"
    if (args.runs / steps / "metrics.json").is_file():
        m_steps = load(steps, "metrics.json")
        cfg = load(steps, "config.json")
        print(
            f"(4) step-size run {steps}: {len(cfg['quantity_step'])} symbols with a step, default {cfg['quantity_step_default']}"  # noqa: E501
        )  # noqa: E501
        print(
            f"    final equity {m_steps['final_equity_usd']} (Δ vs pre-flight {Decimal(str(m_steps['final_equity_usd'])) - Decimal(str(m_pre['final_equity_usd']))}), "  # noqa: E501
            f"fills {m_steps['fills']} vs {m_pre['fills']}, traded {m_steps['traded_notional_usd']} vs {m_pre['traded_notional_usd']}"  # noqa: E501
        )  # noqa: E501
        fills_pre = [json.loads(ln) for ln in (args.runs / pre / "fills.jsonl").open(encoding="utf-8")]
        fills_steps = [json.loads(ln) for ln in (args.runs / steps / "fills.jsonl").open(encoding="utf-8")]
        rounded = sum(1 for f in fills_steps if Decimal(f["quantity"]) == Decimal(f["quantity"]).to_integral_value())
        print(
            f"    fills with an integer quantity: {rounded} of {len(fills_steps)} (pre-flight: "
            f"{sum(1 for f in fills_pre if Decimal(f['quantity']) == Decimal(f['quantity']).to_integral_value())} of {len(fills_pre)})"  # noqa: E501
        )  # noqa: E501
        print(f"    rejection reasons {m_steps['rejection_reasons']}")
        print(f"    approved reductions {m_steps['approved_reductions']}")
    print()

if args.registry.is_file():
    with TrialRegistry(args.registry) as reg:
        rows = [r.to_dict() for r in reg.trials("H3-dev") if r.trial_id.startswith("e45-preflight-")]
        assert all(not r["reads_validation"] for r in rows), "a pre-flight run read the validation split"
        for r in rows:  # the per-symbol blocks (237 symbols) stay in artifacts/
            if isinstance(r.get("metrics"), dict):
                r["metrics"] = {k: v for k, v in r["metrics"].items() if k != "per_symbol"}
            r["metrics_json"] = json.dumps(r["metrics"], sort_keys=True, default=str) if r.get("metrics") else None
            if isinstance(r.get("notes"), dict):
                r["notes"] = {k: v for k, v in r["notes"].items() if k != "per_symbol_data_manifest_hash"}
                r["notes_json"] = json.dumps(r["notes"], sort_keys=True, default=str)
        total = reg.count_all()
    out = E / "registry_rows_e45_preflight.json"
    out.write_text(
        json.dumps(
            {
                "note": "H3-dev train-only pre-flight trials of E-45 (reads_validation = 0, outside the R1 count); not a bootstrap file; metrics without the per_symbol block and notes without per_symbol_data_manifest_hash (artifacts/runs/<trial_id>/ has both)",  # noqa: E501
                "count_all_validation_reading": total,
                "trials": rows,
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"registry {args.registry}: {len(rows)} H3-dev pre-flight rows exported to {out}; count_all() = {total}")
