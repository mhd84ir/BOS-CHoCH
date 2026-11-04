"""E-52a: the §12.1 table of docs/HYPOTHESIS_H4.md (one row per calibration run) and the mechanics the burn-in record
reports — leg sizes, ``no_signal`` counts, turnover, the scale factor and the dust skips at σ_target 5 %, the
envelope's actions, E0's identity. Mechanics only: **no number here is evidence of anything** (six months of train
data, se ≈ 1.4 on an annualised Sharpe).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H4_calibration/summary_table.py [--runs artifacts/runs] [--prefix e52-calibration-]

Reads every ``<runs>/<prefix>*`` directory with a ``metrics.json`` and prints (A) the §12.1 table in the columns of
docs/HYPOTHESIS_H3.md §12.1 (trial id, strategy / costs / risk, the hashes and the git SHA, net return, Sharpe, max
drawdown, fills · closed symbol-trades · forced, funding received / paid · fees, ``f`` mean · σ̂ mean · gross mean /
max, skipped · refused · halts), (B) the mechanics table (universe size, designed leg size, names long / short, the
leg range, ``no_signal`` symbol-days and days, turnover per day, names entering or leaving the legs per day, the dust
skips and the 10 USD refusals as counts and as a share of the attempted orders (intents plus dust skips), the
envelope's actions: halts, resumes, stop, risk flatten decisions, risk reductions by reason, net-drift trims and
breaches, BTC-equivalent scale-downs and breaches, delisting-window entries, participation-cap clips) and (C) E0 on
every run: the
reconstruction's tie-out to the cent (``cts.analytics.decomposition.decompose`` raises otherwise) and the funding
identity ``payment = position × mark × rate`` at every settlement. The registry rows are exported separately
(``export_rows_e52.py``).
"""

from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal
from pathlib import Path

import numpy as np

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.decomposition import decompose
from cts.analytics.h3 import envelope_summary
from cts.analytics.metrics import annualized_sharpe, max_drawdown
from cts.config.loader import load_risk_limits


def _f(value: object, default: float = 0.0) -> float:
    try:
        return float(str(value)) if value is not None else default
    except ValueError:
        return default


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.1%}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, default=Path("artifacts/runs"))
    ap.add_argument("--prefix", default="e52-calibration-")
    args = ap.parse_args()
    runs = sorted(p for p in args.runs.glob(f"{args.prefix}*") if (p / "metrics.json").is_file())
    risk_names = {load_risk_limits(f).config_hash: f.name for f in Path("config/risk").glob("*.yaml")}
    loaded = [RunArtifacts.load(p) for p in runs]

    print("## (A) the §12.1 table")
    print(
        "| trial id | strategy / costs / risk | window (UTC) | config · risk · execution · data · git | net return | "
        "Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | "
        "f mean · σ̂ mean · gross mean / max | skipped · refused · halts |"
    )
    print("|---|---|---|---|---:|---:|---:|---|---|---|---|")
    for run in loaded:
        m, t = run.metrics, run.trial
        eq = np.asarray(run.equity, dtype=float)
        rets = np.diff(eq) / eq[:-1]
        initial = _f(m["initial_equity_usd"])
        alloc = m.get("allocation", {})
        assert isinstance(alloc, dict)
        w = t["notes"]["window_utc"]  # type: ignore[index]
        sigma = alloc.get("sigma_hat_annual_mean")
        print(
            f"| `{t['trial_id']}` | {t['strategy']} / {t['cost_multiplier']}× / "
            f"{risk_names.get(str(t['risk_config_hash']), str(t['risk_config_hash'])[:8])} | "
            f"{str(w['start'])[:10]} → {str(w['end'])[:19]}Z | "  # type: ignore[index]
            f"`{str(t['config_hash'])[:8]}` · `{str(t['risk_config_hash'])[:8]}` · "
            f"`{str(t['execution_config_hash'])[:8]}` · `{str(t['data_manifest_hash'])[:8]}` · "
            f"`{str(t['git_sha'])[:8]}` | {eq[-1] / initial - 1:+.2%} | {annualized_sharpe(rets):.2f} | "
            f"{max_drawdown(list(eq), initial).max_drawdown_fraction:.2%} | "
            f"{m['fills']} · {m['closed_trades']} · {m['forced_closes']} | "
            f"{_f(m['funding_received_usd']):.0f} / {_f(m['funding_paid_usd']):.0f} · {_f(m['fees_usd']):.0f} | "
            f"{_f(alloc.get('scale_mean')):.3f} · {'—' if sigma is None else f'{_f(sigma):.3f}'} · "
            f"{_f(m.get('gross_exposure_fraction_mean')):.3f} / {_f(m.get('gross_exposure_fraction_max')):.3f} | "
            f"{alloc.get('skipped_orders', 0)} · {m.get('rejected_decisions', 0)} · {m.get('halts', 0)} |"
        )

    print()
    print("## (B) mechanics (in-window decisions; counts, not evidence)")
    print(
        "| trial id | universe size (mean, range) | designed k | names L / S mean (range) | no_signal symbol-days "
        "(days) | turnover / day | names entering or leaving legs / day | attempted orders = intents + dust skips · "
        "dust skips (share of attempted) · refused < 10 USD (share) · other refusals | envelope: halts · resumes · "
        "stop · risk flatten decisions · risk reductions by reason | net-drift trims / breaches · β scale-downs / "
        "breaches "
        "(BTC-equiv. max) · delisting-window entries · participation clips |"
    )
    print("|---|---|---|---|---|---:|---:|---|---|---|")
    for run in loaded:
        m = run.metrics
        alloc = m.get("allocation", {})
        assert isinstance(alloc, dict)
        decisions = [a for a in run.allocations if a.get("in_window")]
        sizes = [int(str(a.get("universe_size", 0))) for a in decisions]
        ks = sorted({int(str(a.get("leg_size", 0))) for a in decisions})
        longs = [len(a.get("long_leg") or []) for a in decisions]
        shorts = [len(a.get("short_leg") or []) for a in decisions]
        no_signal_days = sum(1 for a in decisions if a.get("no_signal"))
        no_signal_total = sum(len(a.get("no_signal") or []) for a in decisions)
        changes, prev = 0, None
        for a in decisions:
            members = set(a.get("long_leg") or []) | set(a.get("short_leg") or [])
            if prev is not None:
                changes += len(members ^ prev)
            prev = members
        per_day = changes / max(1, len(decisions) - 1)
        intents = int(_f(alloc.get("open_intents"))) + int(_f(alloc.get("reduce_intents")))
        skipped = int(_f(alloc.get("skipped_orders")))
        reasons = m.get("rejection_reasons") if isinstance(m.get("rejection_reasons"), dict) else {}
        assert isinstance(reasons, dict)
        below = sum(int(_f(v)) for k, v in reasons.items() if "min" in str(k).lower() and "notional" in str(k).lower())
        other = int(_f(m.get("rejected_decisions"))) - below
        attempted = max(1, intents + skipped)  # a dust skip never becomes an intent (§3.4), so both are attempts
        env = envelope_summary(run)
        print(
            f"| `{run.trial_id}` | {np.mean(sizes) if sizes else 0:.1f} ({min(sizes) if sizes else 0}–"
            f"{max(sizes) if sizes else 0}) | {'/'.join(map(str, ks)) or '—'} | "
            f"{np.mean(longs) if longs else 0:.2f} / {np.mean(shorts) if shorts else 0:.2f} "
            f"({min(longs) if longs else 0}–{max(longs) if longs else 0} / {min(shorts) if shorts else 0}–"
            f"{max(shorts) if shorts else 0}) | {no_signal_total} ({no_signal_days}) | "
            f"{_f(m.get('turnover_per_day')):.4f} | {per_day:.2f} | "
            f"{attempted} · {skipped} ({skipped / attempted:.0%}) · {below} ({below / attempted:.0%}) · {other} | "
            f"{m.get('halts', 0)} · {m.get('resumes', 0)} · {'yes' if m.get('stopped') else 'no'} · "
            f"{m.get('risk_flatten_decisions', 0)} · {m.get('approved_reductions', 0)} | "
            f"{int(_f(alloc.get('net_drift_trims')))} / {int(_f(alloc.get('net_drift_breaches')))} · "
            f"{int(_f(alloc.get('beta_scale_downs')))} / {int(_f(alloc.get('beta_breaches')))} "
            f"({_pct(env.get('btc_equivalent_fraction_max'))}) · "  # type: ignore[arg-type]
            f"{int(_f(m.get('delisting_window_entries')))} · {env['participation_cap_clips']} |"
        )
        print(
            f"|  ↳ refusal reasons | {dict(sorted(Counter({str(k): int(_f(v)) for k, v in reasons.items()}).items()))} "
            f"| | | | | | | | |"
        )

    print()
    print("## (C) E0 on every run: the tie-out to the cent and the identity payment = position × mark × rate")
    for run in loaded:
        d = decompose(run)  # raises DecompositionError when a sum does not tie
        mismatches = sum(
            1 for f in run.funding if abs(f.payment_usd - round(f.position_quantity * f.price * f.rate, 8)) > 1e-6
        )
        in_position = sum(1 for f in run.funding if f.position_quantity != 0.0)
        lg, sh = d.long, d.short
        share = "—" if d.funding_share_of_net is None else f"{d.funding_share_of_net:.1%}"
        print(
            f"{run.trial_id}: ties {d.ties_to_the_cent}; long net {lg.net_usd:+.2f} (price {lg.price_pnl_usd:+.2f}, "
            f"funding received {lg.funding_received_usd:.2f} / paid {lg.funding_paid_usd:.2f}); short net "
            f"{sh.net_usd:+.2f} (price {sh.price_pnl_usd:+.2f}, funding received {sh.funding_received_usd:.2f} / paid "
            f"{sh.funding_paid_usd:.2f}); net funding received {d.net_funding_received_usd:+.2f}; funding share of net "
            f"{share}; settlements {len(run.funding)} ({in_position} in position), identity mismatches {mismatches}"
        )
        run.release()
    sigma_runs = [r for r in loaded if "sigma" in r.trial_id or r.trial_id.endswith("rank_momentum-burnin-2020H2-1x")]
    if sigma_runs:
        print()
        print("## σ_target sensitivity (rank_momentum at 1×): scale factor f, gross, dust skips")
        for run in sigma_runs:
            alloc = run.metrics.get("allocation", {})
            assert isinstance(alloc, dict)
            params = run.config.get("params", {})
            assert isinstance(params, dict)
            sizing = params.get("sizing", {})
            vt = sizing.get("vol_target", {}) if isinstance(sizing, dict) else {}
            intents = int(_f(alloc.get("open_intents"))) + int(_f(alloc.get("reduce_intents")))
            skipped = int(_f(alloc.get("skipped_orders")))
            attempted = max(1, intents + skipped)
            gross_mean = _f(run.metrics.get("gross_exposure_fraction_mean"))
            print(
                f"{run.trial_id}: σ_target {Decimal(str(vt.get('sigma_target_annual', '?')))}; f mean "
                f"{_f(alloc.get('scale_mean')):.3f}; gross mean {gross_mean:.3f}; dust skips {skipped} of {attempted} "
                f"attempted orders ({skipped / attempted:.0%}); refused {run.metrics.get('rejected_decisions')}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
