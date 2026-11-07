"""E-55: the §12.1 table of docs/HYPOTHESIS_H5.md (one row per calibration run) and the mechanics the burn-in record
reports — names long and short, the ``no_signal`` and ``no_volatility`` counts, turnover, the band share, the
BTC-equivalent count, the scale factor and the dust skips at σ_target 5 %, the envelope's actions, the scale and
capacity arithmetic of §3.3 and §3.5, E0's identity. Mechanics only: **no number here is evidence of anything** (six
months of train data, se ≈ 1.4 on an annualised Sharpe; twelve, se ≈ 1.0).

Run from the repository root (``python -m`` is not needed; the working directory is put on the path)::

    .venv/bin/python docs/HYPOTHESIS_H5_calibration/summary_table.py [--runs artifacts/runs] \\
        [--prefix e55-calibration-] [--prefix e55-campaign-h5a-1x ...]

Reads every ``<runs>/<prefix>*`` directory with a ``metrics.json`` and prints (A) the §12.1 table in the columns of
docs/HYPOTHESIS_H4.md §12.1 plus the band share and the BTC-equivalent count, (B) the mechanics table, (C) E0 on every
run (the reconstruction's tie-out to the cent, the funding identity ``payment = position × mark × rate`` at every
settlement), (D) the scale and capacity arithmetic over the warm decisions and (E) the σ_target sensitivity of H5a. The
registry rows are exported separately (``export_rows_e55.py``).
"""

from __future__ import annotations

import argparse
import statistics
import sys
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path.cwd()))

from cts.analytics.artifacts import RunArtifacts  # noqa: E402
from cts.analytics.decomposition import decompose, designed_universe_size, full_book_decision_days  # noqa: E402
from cts.analytics.h3 import envelope_summary  # noqa: E402
from cts.analytics.metrics import annualized_sharpe, max_drawdown  # noqa: E402
from cts.config.loader import load_risk_limits  # noqa: E402
from cts.core.time import format_utc  # noqa: E402

BTC_MINIMUM_USD, ETH_MINIMUM_USD = 50.0, 20.0


def _f(value: object, default: float = 0.0) -> float:
    try:
        return float(str(value)) if value is not None else default
    except ValueError:
        return default


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.1%}"


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def _count_or_length(value: object) -> int:
    """H5's records carry ``no_signal`` as a count, H3's and H4's as a list of names."""
    if isinstance(value, list):
        return len(value)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _band_share(decisions: list[Mapping[str, object]]) -> float | None:
    if not any("banded" in a for a in decisions):
        return None
    signalled = sum(_count_or_length(a.get("signalled")) for a in decisions)
    return sum(_count_or_length(a.get("banded")) for a in decisions) / signalled if signalled else None


def table_a(loaded: list[RunArtifacts], risk_names: Mapping[str, str]) -> None:
    print("## (A) the §12.1 table")
    print(
        "| trial id | strategy / costs / risk | window (UTC) | config · risk · execution · data · git | net return | "
        "Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | "
        "f mean · σ̂ mean · gross mean / max | skipped · refused · halts | band share | BTC-equiv. > 10 % (decisions) |"
    )
    print("|---|---|---|---|---:|---:|---:|---|---|---|---|---:|---:|")
    for run in loaded:
        m, t = run.metrics, run.trial
        eq = np.asarray(run.equity, dtype=float)
        rets = np.diff(eq) / eq[:-1]
        initial = _f(m["initial_equity_usd"])
        alloc = m.get("allocation", {})
        assert isinstance(alloc, dict)
        w = t["notes"]["window_utc"]  # type: ignore[index]
        sigma = alloc.get("sigma_hat_annual_mean")
        decisions = [a for a in run.allocations if a.get("in_window")]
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
            f"{alloc.get('skipped_orders', 0)} · {m.get('rejected_decisions', 0)} · {m.get('halts', 0)} | "
            f"{_pct(_band_share(decisions))} | {int(_f(alloc.get('beta_breaches')))} |"
        )


def table_b(loaded: list[RunArtifacts]) -> None:
    print()
    print("## (B) mechanics (in-window decisions; counts, not evidence)")
    print(
        "| trial id | universe size (mean, range) | names L / S mean (range) | no_signal · no_volatility name-days "
        "| full-book days: T4's count / the rule alone / decision days | turnover / day | names entering, leaving or "
        "flipping / day | attempted orders = intents + dust skips · dust skips (share of attempted) · refused < 10 USD "
        "(share) · other refusals | envelope: halts · resumes · stop · risk flatten · risk reduce decisions · "
        "approved reductions | net-drift trims / breaches · β scale-downs / breaches (BTC-equiv. max, largest |Σ wβ|) "
        "· delisting-window entries · participation clips |"
    )
    print("|---|---|---|---|---|---:|---:|---|---|---|")
    for run in loaded:
        m = run.metrics
        alloc = m.get("allocation", {})
        assert isinstance(alloc, dict)
        decisions = [a for a in run.allocations if a.get("in_window")]
        sizes = [int(str(a.get("universe_size", 0))) for a in decisions]
        longs = [int(str(a.get("names_long", 0))) for a in decisions]
        shorts = [int(str(a.get("names_short", 0))) for a in decisions]
        no_signal = sum(_count_or_length(a.get("no_signal")) for a in decisions)
        no_volatility = sum(_count_or_length(a.get("no_volatility")) for a in decisions)
        fb = full_book_decision_days(run)
        changes, prev = 0, None
        for a in decisions:
            weights = a.get("weights")
            assert isinstance(weights, Mapping)
            sides = {(s, Decimal(str(w)) > 0) for s, w in weights.items()}
            if prev is not None:
                changes += len(sides ^ prev)
            prev = sides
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
            f"{max(sizes) if sizes else 0}) | "
            f"{np.mean(longs) if longs else 0:.2f} / {np.mean(shorts) if shorts else 0:.2f} "
            f"({min(longs) if longs else 0}–{max(longs) if longs else 0} / {min(shorts) if shorts else 0}–"
            f"{max(shorts) if shorts else 0}) | {no_signal} · {no_volatility} | "
            f"{fb.full_book_days} / {fb.full_book_days_by_days_own_k} / {fb.decision_days} ({fb.rule}) | "
            f"{_f(m.get('turnover_per_day')):.4f} | {per_day:.2f} | "
            f"{attempted} · {skipped} ({skipped / attempted:.0%}) · {below} ({below / attempted:.0%}) · {other} | "
            f"{m.get('halts', 0)} · {m.get('resumes', 0)} · {'yes' if m.get('stopped') else 'no'} · "
            f"{m.get('risk_flatten_decisions', 0)} · {m.get('risk_reduce_decisions', 0)} · "
            f"{m.get('approved_reductions', 0)} | "
            f"{int(_f(alloc.get('net_drift_trims')))} / {int(_f(alloc.get('net_drift_breaches')))} · "
            f"{int(_f(alloc.get('beta_scale_downs')))} / {int(_f(alloc.get('beta_breaches')))} "
            f"({_pct(env.get('btc_equivalent_fraction_max'))}, {_f(alloc.get('sum_w_beta_abs_max')):.3f}) · "  # type: ignore[arg-type]
            f"{int(_f(m.get('delisting_window_entries')))} · {env['participation_cap_clips']} |"
        )
        print(
            f"|  ↳ refusal reasons | {dict(sorted(Counter({str(k): int(_f(v)) for k, v in reasons.items()}).items()))} "
            f"| | | | | | | | |"
        )


def section_c(loaded: list[RunArtifacts]) -> None:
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


def section_d(loaded: list[RunArtifacts]) -> None:
    """§3.3 and §3.5: what a name holds at this scale, what is dust, what the participation cap rejects."""
    print()
    print("## (D) the scale and capacity arithmetic (warm decisions; the notionals are the allocator's targets)")
    for run in loaded:
        m = run.metrics
        alloc = m.get("allocation", {})
        assert isinstance(alloc, dict)
        decisions = [a for a in run.allocations if a.get("in_window")]
        warm = [a for a in decisions if a.get("vol_warm")]
        rows: list[tuple[str, float]] = []
        for a in warm or decisions:
            targets = a.get("targets_usd")
            assert isinstance(targets, Mapping)
            rows += [(str(s), abs(float(Decimal(str(t))))) for s, t in targets.items()]
        notionals = [n for _, n in rows]
        btc = [n for s, n in rows if s == "BTCUSDT"]
        eth = [n for s, n in rows if s == "ETHUSDT"]
        env = envelope_summary(run)
        traded = _f(m.get("traded_notional_usd"))
        intents = int(_f(alloc.get("open_intents"))) + int(_f(alloc.get("reduce_intents")))
        skipped = int(_f(alloc.get("skipped_orders")))
        scales = [float(Decimal(str(a["scale"]))) for a in warm]
        print(f"{run.trial_id}: decisions {len(decisions)} (warm {len(warm)})")
        if notionals:
            print(
                f"  per-name target USD: median {statistics.median(notionals):,.2f}, "
                f"p10 {_percentile(notionals, 0.1):,.2f}, p90 {_percentile(notionals, 0.9):,.2f}, "
                f"max {max(notionals):,.2f} over {len(notionals)} name-decisions"
            )
            median = statistics.median(notionals)
            print(
                f"  the 10 USD threshold's drift at the median name: {10 / median:.2%} of the position; "
                f"median / 5 USDT {median / 5:.1f}, / 20 USDT {median / 20:.1f}, / 50 USDT {median / 50:.1f}"
            )
        if btc:
            print(
                f"  BTCUSDT: median {statistics.median(btc):,.2f} USD over {len(btc)} decisions, "
                f"{sum(n < BTC_MINIMUM_USD for n in btc)} below its {BTC_MINIMUM_USD:.0f} USDT minimum"
            )
        if eth:
            print(
                f"  ETHUSDT: median {statistics.median(eth):,.2f} USD over {len(eth)} decisions, "
                f"{sum(n < ETH_MINIMUM_USD for n in eth)} below its {ETH_MINIMUM_USD:.0f} USDT minimum"
            )
        top_n = designed_universe_size(run)
        at_top_n = [a for a in decisions if _count_or_length(a.get("universe_size")) == top_n > 0]
        if at_top_n:
            print(
                f"  universe at top_n = {top_n} on {len(at_top_n)} decisions, the first "
                f"{format_utc(int(str(at_top_n[0]['decision_time_ms'])))}; first warm decision "
                f"{format_utc(int(str(warm[0]['decision_time_ms'])))}"
            )
        nets = [
            sum(float(Decimal(str(w))) for w in a["weights"].values())  # type: ignore[attr-defined]
            for a in decisions
            if a.get("weights")
        ]
        if nets and any(_count_or_length(a.get("names_short")) for a in decisions):
            print(
                f"  net of the unit-gross weights: mean {statistics.fmean(nets):+.3f}, min {min(nets):+.3f}, max "
                f"{max(nets):+.3f}; decisions with no short {sum(n >= 0.999999 for n in nets)}, with no long "
                f"{sum(n <= -0.999999 for n in nets)}, of {len(nets)} with a book"
            )
        print(
            f"  f (warm decisions) mean {statistics.fmean(scales) if scales else 0:.4f}; gross mean "
            f"{_f(m.get('gross_exposure_fraction_mean')):.4f} max {_f(m.get('gross_exposure_fraction_max')):.4f}; "
            f"turnover / day {_f(m.get('turnover_per_day')):.4f}; traded notional {traded:,.2f} USD"
        )
        print(
            f"  dust: {skipped} skipped of {intents + skipped} attempted ({skipped / max(1, intents + skipped):.1%}), "
            f"{_f(env['dust_skipped_notional_usd']):,.2f} USD in total"
        )
        print(
            f"  participation cap: {env['participation_cap_clips']} clips, {_f(env['clipped_notional_usd']):,.2f} USD "
            f"rejected, {_pct(env['clipped_share_of_traded'])} of the traded notional; capacity_limited "  # type: ignore[arg-type]
            f"{env['capacity_limited']}"
        )
        print(
            f"  BTC-equivalent above 10 % of equity on {int(_f(alloc.get('beta_breaches')))} decisions, scale-downs "
            f"{int(_f(alloc.get('beta_scale_downs')))}; max {_pct(env['btc_equivalent_fraction_max'])} of equity; "  # type: ignore[arg-type]
            f"largest |Σ wβ| {_f(alloc.get('sum_w_beta_abs_max')):.3f}; "
            f"net-drift max {_pct(env['net_drift_fraction_max'])}"  # type: ignore[arg-type]
        )
        share = _band_share(decisions)
        if share is not None:
            by_day = [
                _count_or_length(a.get("banded")) / _count_or_length(a.get("signalled"))
                for a in decisions
                if _count_or_length(a.get("signalled"))
            ]
            print(
                f"  band share of the signalled name-decisions {share:.1%}; per decision min {min(by_day):.1%}, median "
                f"{statistics.median(by_day):.1%}, max {max(by_day):.1%}"
            )


def section_e(loaded: list[RunArtifacts]) -> None:
    sigma_runs = [r for r in loaded if "sigma" in r.trial_id or r.trial_id.endswith("tsm_vol_scaled-burnin-2020H2-1x")]
    if not sigma_runs:
        return
    print()
    print("## (E) σ_target sensitivity (tsm_vol_scaled at 1×): scale factor f, gross, dust skips")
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
        print(
            f"{run.trial_id}: σ_target {Decimal(str(vt.get('sigma_target_annual', '?')))}; f mean "
            f"{_f(alloc.get('scale_mean')):.3f}; gross mean {_f(run.metrics.get('gross_exposure_fraction_mean')):.3f} "
            f"max {_f(run.metrics.get('gross_exposure_fraction_max')):.3f}; dust skips {skipped} of {attempted} "
            f"attempted orders ({skipped / attempted:.0%}); refused {run.metrics.get('rejected_decisions')}; "
            f"risk flatten decisions {run.metrics.get('risk_flatten_decisions', 0)}; "
            f"clips {run.metrics.get('rejected_excess', 0)}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, default=Path("artifacts/runs"))
    ap.add_argument("--prefix", action="append", default=None)
    args = ap.parse_args()
    runs = sorted(
        {
            p
            for prefix in (args.prefix or ["e55-calibration-"])
            for p in args.runs.glob(f"{prefix}*")
            if (p / "metrics.json").is_file()
        }
    )
    risk_names = {load_risk_limits(f).config_hash: f.name for f in Path("config/risk").glob("*.yaml")}
    loaded = [RunArtifacts.load(p) for p in runs]
    table_a(loaded, risk_names)
    table_b(loaded)
    section_c(loaded)
    section_d(loaded)
    section_e(loaded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
