"""The mechanics of one E-54 smoke run, from its artifacts alone (docs/HYPOTHESIS_H5_calibration/e54_smoke_runs.txt).

Run from the repository root: ``python docs/HYPOTHESIS_H5_calibration/e54_smoke_summary.py artifacts/runs/<trial id>``.
Nothing here is evidence about the family: the runs are train-only smoke runs on three months of the burn-in.
"""

from __future__ import annotations

import json
import statistics
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from cts.analytics.artifacts import RunArtifacts  # noqa: E402
from cts.analytics.decomposition import decompose, full_book_decision_days  # noqa: E402
from cts.backtest.result import read_jsonl  # noqa: E402
from cts.core.time import format_utc  # noqa: E402


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def summarise(run_dir: Path) -> dict[str, object]:
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    trial = json.loads((run_dir / "trial.json").read_text(encoding="utf-8"))
    every_plan = read_jsonl(run_dir / "allocations.jsonl")
    plans = [a for a in every_plan if a.get("in_window")]
    # until the basket estimator is warm the allocator's factor is 0 (no exposure): the sizing facts are read over the
    # warm decisions, the metrics of the run over the whole window, zeros included
    warm = [a for a in plans if a.get("vol_warm")]
    first_warm_ms = warm[0]["decision_time_ms"]
    allocation = metrics["allocation"]
    notionals = [abs(float(Decimal(t))) for a in warm for t in a["targets_usd"].values()]
    btc = [abs(float(Decimal(a["targets_usd"]["BTCUSDT"]))) for a in warm if "BTCUSDT" in a["targets_usd"]]
    eth = [abs(float(Decimal(a["targets_usd"]["ETHUSDT"]))) for a in warm if "ETHUSDT" in a["targets_usd"]]
    # the dust share: orders skipped below the exchange minimum / orders the allocator attempted
    intents = allocation["reduce_intents"] + allocation["open_intents"]
    dust = allocation["skipped_below_min_notional"]
    run = RunArtifacts.load(run_dir)
    mismatches = sum(
        1 for f in run.funding if abs(f.payment_usd - round(f.position_quantity * f.price * f.rate, 8)) > 1e-6
    )
    decomposition = decompose(run)
    full_book = full_book_decision_days(run)
    signalled = sum(a["signalled"] for a in plans)
    equity_at = {int(t): float(e) for t, e in zip(run.close_times.tolist(), run.equity.tolist(), strict=True)}
    gross_at: dict[int, float] = {}
    for row in run.per_bar:
        if row.close_time_ms >= first_warm_ms:
            gross_at[row.close_time_ms] = gross_at.get(row.close_time_ms, 0.0) + abs(
                row.position_quantity * row.close_usd
            )
    gross_fractions = [g / equity_at[t] for t, g in gross_at.items()]
    excess = read_jsonl(run_dir / "rejected_excess.jsonl")
    requested = sum(float(Decimal(e["requested_notional_usd"])) for e in excess)
    rejected = sum(float(Decimal(e["rejected_notional_usd"])) for e in excess)
    traded = float(Decimal(metrics["traded_notional_usd"]))
    out: dict[str, object] = {
        "trial_id": trial["trial_id"],
        "hypothesis_id": trial["hypothesis_id"],
        "split": trial["split"],
        "reads_validation": trial["reads_validation"],
        "window_start_ms": trial["window_start_ms"],
        "window_end_ms": trial["window_end_ms"],
        "warmup_bars": trial["warmup_bars"],
        "git_sha": trial["git_sha"],
        "config_hash": trial["config_hash"],
        "risk_config_hash": trial["risk_config_hash"],
        "execution_config_hash": trial["execution_config_hash"],
        "data_manifest_hash": trial["data_manifest_hash"],
        "symbols": metrics["symbol_count"],
        "symbols_with_bars": len(metrics["symbols_with_bars"]),
        "decision_days": allocation["decision_days"],
        "universe_size_min_max": [min(len(a["universe"]) for a in plans), max(len(a["universe"]) for a in plans)],
        "first_plan_with_a_universe_utc": format_utc(next(a for a in every_plan if a["universe"])["decision_time_ms"]),
        "first_warm_decision_utc": format_utc(first_warm_ms),
        "warm_decisions": len(warm),
        "hedged_book": allocation["hedged_book"],
        "gross_fraction_mean_whole_window": metrics["gross_exposure_fraction_mean"],
        "gross_fraction_max_whole_window": metrics["gross_exposure_fraction_max"],
        "gross_fraction_mean_from_the_first_warm_decision": statistics.fmean(gross_fractions),
        "gross_fraction_max_from_the_first_warm_decision": max(gross_fractions),
        "scale_mean_whole_window": allocation["scale_mean"],
        "scale_mean_warm_decisions": statistics.fmean(float(Decimal(a["scale"])) for a in warm),
        "sigma_hat_annual_mean_warm_decisions": allocation["sigma_hat_annual_mean"],
        "names_long_mean": allocation["names_long_mean"],
        "names_short_mean": allocation["names_short_mean"],
        "target_notional_per_name_usd_warm_decisions": {
            "median": statistics.median(notionals),
            "p10": percentile(notionals, 0.10),
            "p90": percentile(notionals, 0.90),
            "max": max(notionals),
            "name_decisions": len(notionals),
            "BTCUSDT_median": statistics.median(btc) if btc else None,
            "BTCUSDT_decisions_below_its_50_minimum": sum(1 for v in btc if v < 50.0),
            "BTCUSDT_decisions": len(btc),
            "ETHUSDT_median": statistics.median(eth) if eth else None,
            "ETHUSDT_decisions_below_its_20_minimum": sum(1 for v in eth if v < 20.0),
            "ETHUSDT_decisions": len(eth),
        },
        "orders": {
            "intents_emitted": intents,
            "skipped_below_exchange_minimum": dust,
            "dust_share_of_attempted": dust / (intents + dust) if intents + dust else None,
            "fills": metrics["fills"],
            "decisions": metrics["decisions"],
            "rejected_decisions": metrics["rejected_decisions"],
            "rejection_reasons": metrics["rejection_reasons"],
            "approved_reductions": metrics["approved_reductions"],
        },
        "participation_clips": {
            "orders_clipped": metrics["rejected_excess"],
            "requested_notional_usd_of_those_orders": requested,
            "rejected_notional_usd": rejected,
            "rejected_share_of_their_request": rejected / requested if requested else None,
            "rejected_share_of_all_traded_notional": rejected / traded if traded else None,
            "reasons": sorted({str(e["reason"]) for e in excess}),
        },
        "traded_notional_usd": traded,
        "capacity_limited": metrics["capacity_limited"],
        "forced_closes": metrics["forced_closes"],
        "symbols_ended": metrics["symbols_ended"],
        "delisting_window_decisions": metrics["delisting_window_decisions"],
        "halts": metrics["halts"],
        "resumes": metrics["resumes"],
        "stopped": metrics["stopped"],
        "initial_equity_usd": metrics["initial_equity_usd"],
        "final_equity_usd": metrics["final_equity_usd"],
        "net_return": metrics["net_return"],
        "max_drawdown_fraction": metrics["max_drawdown_fraction"],
        "fees_usd": metrics["fees_usd"],
        "funding_received_usd": metrics["funding_received_usd"],
        "funding_paid_usd": metrics["funding_paid_usd"],
        "funding_events": metrics["funding_events"],
        "turnover_per_day": metrics["turnover_per_day"],
        "net_drift_breaches_and_trims": [allocation["net_drift_breaches"], allocation["net_drift_trims"]],
        "beta_breaches_and_scale_downs": [allocation["beta_breaches"], allocation["beta_scale_downs"]],
        "sum_w_beta_abs_max": allocation["sum_w_beta_abs_max"],
        "funding_identity_mismatches": mismatches,
        "decomposition_ties_to_the_cent": decomposition.ties_to_the_cent,
        "full_book": full_book.to_dict(),
        "signalled_name_decisions": signalled,
        "no_signal_name_decisions": sum(a["no_signal"] for a in plans),
        "no_volatility_name_decisions": sum(a.get("no_volatility", 0) for a in plans),
    }
    if any("banded" in a for a in plans):
        banded = sum(a["banded"] for a in plans)
        out["banded_name_decisions"] = banded
        out["banded_share_of_signalled_name_decisions"] = banded / signalled if signalled else None
        by_day = [a["banded"] / a["signalled"] for a in plans if a["signalled"]]
        out["banded_share_per_decision_min_median_max"] = [min(by_day), statistics.median(by_day), max(by_day)]
    return out


if __name__ == "__main__":
    print(json.dumps(summarise(Path(sys.argv[1])), indent=2))
