"""Command-line backtest (plan task E-17)::

    uv run python -m cts.backtest --strategy bos_choch --variant bos_entry_choch_exit --split validation --costs 1.0

Every run is registered in the trial registry (``--registry``, default ``state/trials.db``;
plan E-18, docs/HYPOTHESIS.md §9) before it starts and writes ``artifacts/runs/<trial_id>/``
(plan G.7) with ``trial.json`` mirroring the registry row. The registry is bootstrapped on
first use with ``config/preregistration.json`` and the historical probe runs of
``config/historical_trials.json``. The test split is refused unless ``--unlock-test`` is
passed and ``docs/HYPOTHESIS.md`` exists (plan E-10); the window may also be given explicitly
with ``--start``/``--end`` (UTC dates or timestamps), which must then lie inside one split.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR, DEFAULT_WARMUP_BARS, HarnessError, RunSpec, run_from_store
from cts.backtest.splits import DEFAULT_SPLITS_PATH, LockedTestSplitError, Splits
from cts.config.loader import ConfigError, load_risk_limits, load_strategy_config
from cts.core.time import parse_utc
from cts.data.loader import SilverStore
from cts.execution.sim import DEFAULT_EXECUTION_CONFIG_PATH, SimConfig
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from cts.strategies.base import StrategyError
from cts.strategies.catalog import CONFIG_DIR, load_strategy, strategy_ids
from cts.validation.registry import DEFAULT_REGISTRY_PATH, RegistryError, bootstrap_registry


def _decimal(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not value.is_finite() or value < 0:
        raise argparse.ArgumentTypeError(f"must be a finite non-negative number: {text!r}")
    return value


def _ts(text: str) -> int:
    if text.isdigit():
        return int(text)
    return parse_utc(text)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m cts.backtest", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--strategy", required=True, help="strategy name (config/strategies/<name>.yaml), or a YAML path")
    p.add_argument("--variant", default=None, help="variant override; known: " + ", ".join(strategy_ids()))
    p.add_argument("--split", default=None, choices=["train", "validation", "test"], help="window = this split")
    p.add_argument("--start", default=None, type=_ts, help="window start (UTC date/time or ms); with --end")
    p.add_argument("--end", default=None, type=_ts, help="window end, inclusive (UTC date = that day's 00:00; or ms)")
    p.add_argument("--costs", default="1.0", type=_decimal, help="cost multiplier on fees and slippage (not funding)")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--interval", default="1h")
    p.add_argument("--warmup-bars", default=DEFAULT_WARMUP_BARS, type=int, help="history bars before the window")
    p.add_argument("--data-dir", default=Path("data"), type=Path)
    p.add_argument("--artifacts-dir", default=DEFAULT_ARTIFACTS_DIR, type=Path)
    p.add_argument("--risk-config", default=DEFAULT_RISK_CONFIG_PATH, type=Path)
    p.add_argument("--execution-config", default=DEFAULT_EXECUTION_CONFIG_PATH, type=Path)
    p.add_argument("--splits", default=DEFAULT_SPLITS_PATH, type=Path)
    p.add_argument("--registry", default=DEFAULT_REGISTRY_PATH, type=Path, help="trial registry (SQLite, plan E-18)")
    p.add_argument("--purpose", default="research", help="research | sanity | cost_sensitivity | calibration | …")
    p.add_argument("--hypothesis-id", default="H1")
    p.add_argument("--trial-id", default=None, help="fixed trial id (tests); default: timestamp + random suffix")
    p.add_argument("--unlock-test", action="store_true", help="deliberately open the locked test split (plan E-10)")
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        strategy_path = Path(args.strategy)
        if strategy_path.suffix in (".yaml", ".yml") and strategy_path.is_file():
            strategy_config = load_strategy_config(strategy_path)
            if args.variant is not None and args.variant != strategy_config.variant:
                strategy_config = load_strategy(strategy_config.strategy, args.variant, config_dir=strategy_path.parent)
        else:
            strategy_config = load_strategy(args.strategy, args.variant, config_dir=CONFIG_DIR)
        risk_limits = load_risk_limits(args.risk_config)
        sim_config = SimConfig.from_yaml(args.execution_config, cost_multiplier=args.costs)
        splits = Splits.load(args.splits)
        if args.split is not None and (args.start is not None or args.end is not None):
            raise HarnessError("give either --split or --start/--end, not both")
        if args.split is not None:
            s = splits.get(args.split)
            start_ms, end_ms, split_name = s.start_ms, s.end_ms, args.split
        elif args.start is not None and args.end is not None:
            start_ms, end_ms = args.start, args.end
            if end_ms <= start_ms:
                raise HarnessError("--end must be after --start")
            overlapping = splits.overlapping(start_ms, end_ms)
            split_name = overlapping[0] if len(overlapping) == 1 else "+".join(overlapping)
        else:
            raise HarnessError("a window is required: --split, or --start and --end")
        spec = RunSpec(
            strategy_config=strategy_config,
            risk_limits=risk_limits,
            sim_config=sim_config,
            symbol=args.symbol,
            interval=args.interval,
            start_ms=start_ms,
            end_ms=end_ms,
            split=split_name,
            warmup_bars=args.warmup_bars,
            purpose=args.purpose,
            hypothesis_id=args.hypothesis_id,
            unlock_test=args.unlock_test,
            trial_id=args.trial_id,
        )
        store = SilverStore(args.data_dir, splits=splits, unlock_test=args.unlock_test)
        with bootstrap_registry(args.registry) as registry:
            bt, result = run_from_store(store, spec, artifacts_dir=args.artifacts_dir, registry=registry)
    except LockedTestSplitError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except RegistryError as exc:
        print(f"refused by the trial registry: {exc}", file=sys.stderr)
        return 3
    except (HarnessError, ConfigError, StrategyError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    metrics = result.compute_metrics()
    if not args.quiet:
        summary = {
            k: metrics[k]
            for k in (
                "bars",
                "fills",
                "closed_trades",
                "final_equity_usd",
                "net_pnl_usd",
                "net_return",
                "fees_usd",
                "funding_usd",
                "max_drawdown_fraction",
                "exposure_fraction",
                "rejected_decisions",
                "capacity_limited",
                "mark_missing",
                "halted",
                "status",
            )
        }
        print(f"trial {bt.trial_id}: {result.strategy_id} on {spec.symbol} {spec.interval} {split_name}")
        print(f"artifacts: {bt.out_dir}")
        print(json.dumps(summary, indent=2))
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
