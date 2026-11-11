"""E-71: build ``docs/e71/run_manifest.json``, the list of every Phase-1 run of ``docs/E71_PROTOCOL.md``.

Run from the repository root::

    python docs/e71/build_run_manifest.py            # rewrite docs/e71/run_manifest.json
    python docs/e71/build_run_manifest.py --check    # exit 1 when the committed file differs

It reads three committed files and no market data: ``config/universe_screen.json`` and
``config/symbol_universe.csv`` for the coin rule of section 4, and nothing else beyond the constants below. The
manifest is the record the protocol fixes before the first run: a run that is not in it is not a Phase-1 run, and
the launcher (built after the owner's go-ahead) executes entries of this file and nothing else. Later phases append
their own manifests (``run_manifest_phase3.json`` and so on), each committed before its first run.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest.json"
SCREEN = ROOT / "config" / "universe_screen.json"
UNIVERSE = ROOT / "config" / "symbol_universe.csv"

#: windows (UTC; the end is inclusive and is always written as the last millisecond of its day)
WINDOWS = {
    "w2002": ("2020-02-01", "2023-01-31T23:59:59.999Z"),  # the owner's exploration window
    "w2009": ("2020-09-01", "2023-01-31T23:59:59.999Z"),  # the per-coin primary window (section 4)
    "smoke": ("2020-09-01", "2020-09-30T23:59:59.999Z"),
    "ref2021q1": ("2021-02-01", "2021-04-01"),  # E-49's single-symbol reference window, as it was run
    "burnin2020h2": ("2020-08-01", "2021-01-31T23:59:59.999Z"),
}
#: never run before the shortlist of Phase 4 is committed; listed so that the launcher can refuse it
HOLDOUT = ("2023-02-01", "2024-01-31T23:59:59.999Z")
EXPLORATION_LAST_MS_DAY = "2023-01-31"

MIN_REFERENCE_NAMES = 30  # the first causal month list with at least this many names is the reference list
STRESS_LAST_FUNDING_MONTH = "2023-01"  # an ended symbol whose funding stops by this month is in the stress set

#: single-symbol strategies in run order (BOS/CHoCH first); every one registers under the H1 train-only lane
COIN_STRATEGIES = (
    ("bos_choch", "leg_following"),
    ("bos_choch", "bos_entry_choch_exit"),
    ("buy_hold", "default"),
    ("donchian_20_55", "long_short"),
    ("tsm_12_1", "long_short"),
    ("tsm_12_1", "long_flat"),
)
#: portfolio strategies in run order with the id of their family's train-only lane
PORTFOLIO_STRATEGIES = (
    ("market_ew", "H3-dev"),
    ("market_vol_targeted", "H3-dev"),
    ("btc_buy_hold", "H3-dev"),
    ("rank_carry", "H3-dev"),
    ("rank_carry_buffered", "H3-dev"),
    ("naive_carry", "H3-dev"),
    ("rank_momentum", "H4-dev"),
    ("rank_momentum_buffered", "H4-dev"),
    ("naive_momentum", "H4-dev"),
)
PASSIVE = ("market_ew", "market_vol_targeted", "btc_buy_hold")
#: refused by the family guard (H5 is closed): never run, never relabelled; listed for the owner's decision
REFUSED = ("tsm_vol_scaled", "tsm_vol_scaled_banded", "naive_tsm")

ENVELOPES = {
    # name: (risk config, execution config) of the per-coin runs
    "asis": ("config/risk/phase1.yaml", "config/execution/phase1.yaml"),
    "sig": ("config/risk/e71_signal_level.yaml", "config/execution/e71_signal_level.yaml"),
}
PORTFOLIO_ENVELOPES = {
    "asis": ("config/risk/h3.yaml", "config/execution/h3_research.yaml"),
    "sig": ("config/risk/e71_h3_signal_level.yaml", "config/execution/h3_research.yaml"),
}
COSTS = ("1.0", "2.0")
UNIVERSE_FILE = "config/universe_screen.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def coin_rule() -> dict[str, object]:
    """Section 4 of the protocol, applied to the committed files: the reference list, the tiers and the stress set."""
    screen = json.loads(SCREEN.read_text(encoding="utf-8"))
    causal = screen["months_causal"]
    month = next(m for m in sorted(causal) if len(causal[m]) >= MIN_REFERENCE_NAMES)
    ranked = causal[month]
    n = len(ranked)
    middle = (n + 1) // 2  # the median rank of the list (16 of 31)
    tiers = {
        "large": ranked[0:3],
        "mid": ranked[middle - 2 : middle + 1],
        "small": ranked[n - 3 : n],
    }
    rows = {
        r["symbol"]: r
        for r in csv.DictReader(
            line for line in UNIVERSE.read_text(encoding="utf-8").splitlines() if not line.startswith("#")
        )
    }
    stress = sorted(
        s
        for s in screen["union"]
        if rows[s]["status"] == "ended" and rows[s]["funding_last_month"] <= STRESS_LAST_FUNDING_MONTH
    )
    coins: list[dict[str, object]] = []
    for tier, items in tiers.items():
        for item in items:
            row = rows[item["symbol"]]
            coins.append(
                {
                    "symbol": item["symbol"],
                    "tier": tier,
                    "rank": item["rank"],
                    "median_30d_quote_volume_usd": item["median_30d_quote_volume"],
                    "history_days_at_ranking": item["history_days"],
                    "klines_1h_first_month": row["klines_1h_first_month"],
                    "funding_last_month": row["funding_last_month"],
                    "status": row["status"],
                    "votes": True,
                }
            )
    for symbol in stress:
        row = rows[symbol]
        coins.append(
            {
                "symbol": symbol,
                "tier": "stress",
                "rank": None,
                "median_30d_quote_volume_usd": None,
                "history_days_at_ranking": None,
                "klines_1h_first_month": row["klines_1h_first_month"],
                "funding_last_month": row["funding_last_month"],
                "status": row["status"],
                "votes": False,
            }
        )
    return {
        "reference_month": month,
        "reference_ranking_day": "the last day of the month before the reference month",
        "reference_names": n,
        "tier_ranks": {t: [i["rank"] for i in items] for t, items in tiers.items()},
        "coins": coins,
    }


def tag(strategy: str, variant: str) -> str:
    return strategy if variant == "default" else f"{strategy}.{variant}"


def purpose(costs: str) -> str:
    return "e71-baseline" if costs == "1.0" else "e71-cost-sensitivity"


def run(**fields: object) -> dict[str, object]:
    base: dict[str, object] = {
        "harness": "set",
        "variant": "default",
        "symbol": None,
        "symbols_file": None,
        "tier": None,
        "warmup_bars": 8760,
        "exchange_step_sizes": False,
        "costs": "1.0",
        "condition": None,
        "reproduces": None,
    }
    base.update(fields)
    window = str(base["window"])
    base["start"], base["end"] = WINDOWS[window]
    return base


def build() -> dict[str, object]:
    rule = coin_rule()
    coins = [(str(c["symbol"]), str(c["tier"])) for c in rule["coins"]]  # type: ignore[union-attr]
    runs: list[dict[str, object]] = []

    # step 1: one short run that bootstraps the scratch registry and proves the path end to end
    risk, execution = ENVELOPES["asis"]
    runs.append(
        run(
            trial_id="e71-p1-smoke-buy_hold-BTCUSDT",
            step="smoke",
            strategy="buy_hold",
            symbols_file="docs/e71/coins/BTCUSDT.txt",
            tier="large",
            window="smoke",
            envelope="asis",
            risk_config=risk,
            execution_config=execution,
            hypothesis_id="H1",
            purpose="e71-smoke",
        )
    )

    # step 2: the references of the byte-identity check (section 9): one through the single-symbol harness, two that
    # reproduce committed train-only rows
    runs.append(
        run(
            trial_id="e71-p1-ref-bos_choch.leg_following-BTCUSDT-2021Q1",
            step="reference",
            harness="single",
            strategy="bos_choch",
            variant="leg_following",
            symbol="BTCUSDT",
            window="ref2021q1",
            envelope="asis",
            risk_config=risk,
            execution_config=execution,
            hypothesis_id="H1",
            purpose="e71-reference",
        )
    )
    runs.append(
        run(
            trial_id="e71-p1-ref-rank_carry-burnin2020H2-h3limits",
            step="reference",
            strategy="rank_carry",
            symbols_file=UNIVERSE_FILE,
            window="burnin2020h2",
            envelope="asis",
            risk_config="config/risk/h3.yaml",
            execution_config="config/execution/h3_research.yaml",
            warmup_bars=2400,
            hypothesis_id="H3-dev",
            purpose="e71-reference",
            reproduces="e46-calibration-rank_carry-burnin-2020H2-h3limits",
        )
    )
    runs.append(
        run(
            trial_id="e71-p1-ref-rank_momentum-burnin2020H2",
            step="reference",
            strategy="rank_momentum",
            symbols_file=UNIVERSE_FILE,
            window="burnin2020h2",
            envelope="asis",
            risk_config="config/risk/h3_dev.yaml",
            execution_config="config/execution/h3_research.yaml",
            warmup_bars=2400,
            hypothesis_id="H4-dev",
            purpose="e71-reference",
            reproduces="e51-rank_momentum-burnin",
        )
    )

    # step 3: the per-coin baselines on the primary window, BOS/CHoCH first; then BTCUSDT and ETHUSDT on the owner's
    # full window; then one flat run as the zero yardstick
    def coin_runs(window: str, selected: list[tuple[str, str]], step: str) -> None:
        for strategy, variant in COIN_STRATEGIES:
            for symbol, tier in selected:
                for envelope, (risk_file, execution_file) in ENVELOPES.items():
                    for costs in COSTS:
                        runs.append(
                            run(
                                trial_id=f"e71-p1-coin-{tag(strategy, variant)}-{symbol}-{window}-{envelope}-"
                                f"{costs[0]}x",
                                step=step,
                                strategy=strategy,
                                variant=variant,
                                symbols_file=f"docs/e71/coins/{symbol}.txt",
                                tier=tier,
                                window=window,
                                envelope=envelope,
                                risk_config=risk_file,
                                execution_config=execution_file,
                                costs=costs,
                                hypothesis_id="H1",
                                purpose=purpose(costs),
                            )
                        )

    coin_runs("w2009", coins, "coin")
    coin_runs("w2002", [c for c in coins if c[0] in ("BTCUSDT", "ETHUSDT")], "coin_full_window")
    runs.append(
        run(
            trial_id="e71-p1-coin-flat-BTCUSDT-w2009-asis-1x",
            step="coin",
            strategy="flat",
            symbols_file="docs/e71/coins/BTCUSDT.txt",
            tier="large",
            window="w2009",
            envelope="asis",
            risk_config=risk,
            execution_config=execution,
            hypothesis_id="H1",
            purpose="e71-baseline",
        )
    )

    # step 4: the portfolio strategies and the passive baselines on the 237-symbol union, the frozen decision
    # configuration, 1x for all nine and then 2x; flat once
    def portfolio_run(strategy: str, family_id: str, envelope: str, costs: str, **extra: object) -> dict[str, object]:
        risk_file, execution_file = PORTFOLIO_ENVELOPES[envelope]
        return run(
            trial_id=f"e71-p1-port-{strategy}-u237-w2002-{envelope}-{costs[0]}x",
            step="portfolio" if envelope == "asis" else "portfolio_signal_level",
            strategy=strategy,
            symbols_file=UNIVERSE_FILE,
            window="w2002",
            envelope=envelope,
            risk_config=risk_file,
            execution_config=execution_file,
            exchange_step_sizes=True,
            costs=costs,
            hypothesis_id=family_id,
            purpose=purpose(costs),
            **extra,
        )

    for costs in COSTS:
        for strategy, family_id in PORTFOLIO_STRATEGIES:
            runs.append(portfolio_run(strategy, family_id, "asis", costs))
    runs.append(portfolio_run("flat", "H3-dev", "asis", "1.0"))

    # step 5: the signal-level envelope for the three passive long books (always), and for a hedged book only when
    # its as-is 1x run records a drawdown halt, a stop or a daily-loss flatten
    for costs in COSTS:
        for strategy, family_id in PORTFOLIO_STRATEGIES:
            condition = None
            if strategy not in PASSIVE:
                condition = {
                    "if_trial": f"e71-p1-port-{strategy}-u237-w2002-asis-1x",
                    "records": "a drawdown halt, a stop or a daily-loss flatten (metrics halts > 0, stopped, or a "
                    "decision of source risk_flatten)",
                }
            runs.append(portfolio_run(strategy, family_id, "sig", costs, condition=condition))

    for order, entry in enumerate(runs, start=1):
        entry["order"] = order
    ids = [str(r["trial_id"]) for r in runs]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate trial ids in the manifest")
    counts: dict[str, int] = {}
    for entry in runs:
        key = str(entry["step"]) + ("" if entry["condition"] is None else " (conditional)")
        counts[key] = counts.get(key, 0) + 1
    return {
        "task": "E-71",
        "protocol": "docs/E71_PROTOCOL.md",
        "phase": 1,
        "inputs_sha256": {
            "config/universe_screen.json": sha256(SCREEN),
            "config/symbol_universe.csv": sha256(UNIVERSE),
        },
        "windows": {name: {"start": w[0], "end": w[1]} for name, w in WINDOWS.items()},
        "holdout": {"start": HOLDOUT[0], "end": HOLDOUT[1], "runs": "none before the Phase-4 shortlist is committed"},
        "coin_rule": rule,
        "refused_by_the_family_guard": list(REFUSED),
        "counts": {"total": len(runs), **dict(sorted(counts.items()))},
        "runs": runs,
    }


def render() -> str:
    return json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the committed file instead of writing it")
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != text:
            print(f"{OUT} differs from what this script builds", file=sys.stderr)
            return 1
        print(f"{OUT} is what this script builds")
        return 0
    OUT.write_text(text, encoding="utf-8")
    counts = json.loads(text)["counts"]
    print(f"wrote {OUT}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
