"""Command-line backtest (plan task E-17; symbol sets in E-43)::

    uv run python -m cts.backtest --strategy bos_choch --variant bos_entry_choch_exit --split validation --costs 1.0
    uv run python -m cts.backtest --strategy buy_hold --symbol ADAUSDT --symbol ATOMUSDT --symbol BTCUSDT \\
        --start 2021-02-01 --end 2021-04-01 --hypothesis-id H3-dev --purpose integration

One ``--symbol`` (the default ``BTCUSDT``) runs the single-symbol harness exactly as before. Several
``--symbol`` values, or ``--symbols-file`` (a universe CSV, a ``universe_screen.json`` or a text list),
run the symbol-set harness of :mod:`cts.backtest.portfolio`: one portfolio book, one equity curve, the
same strategy on every symbol. A **portfolio strategy** (family H3 and its baselines, E-44:
``rank_carry``, ``rank_carry_buffered``, ``market_ew``, ``market_vol_targeted``, ``naive_carry``,
``btc_buy_hold``, ``flat``; family H4, E-51: ``rank_momentum``, ``rank_momentum_buffered``,
``naive_momentum``; family H5, E-54: ``tsm_vol_scaled``, ``tsm_vol_scaled_banded``, ``naive_tsm``)
always runs the set harness through the weights allocator, with the
per-symbol minimum notionals of the universe file; the research scale is the execution config's
``initial_equity_usd`` (``config/execution/h3_research.yaml``: 10,000 USD;
``config/execution/h5_research.yaml``: 100,000 USD). Symbols missing from
``config/symbol_registry.csv`` get their listed window derived from the universe file (``--universe``,
default ``config/symbol_universe.csv``).

Every run is registered in the trial registry (``--registry``, default ``state/trials.db``;
plan E-18, docs/HYPOTHESIS.md §9) before it starts and writes ``artifacts/runs/<trial_id>/``
(plan G.7) with ``trial.json`` mirroring the registry row. The registry is bootstrapped on
first use with ``config/preregistration.json`` and the historical probe runs of
``config/historical_trials.json``. The governing document and record follow from
``--hypothesis-id`` (``H1`` → ``docs/HYPOTHESIS.md``; ``H3`` and ``H3-dev`` → ``docs/HYPOTHESIS_H3.md``,
:mod:`cts.validation.families`): the trial ceiling is read from that document; a withdrawn family (``H2``)
or a closed one (``H5``, E-57) registers no trial, a draft family registers train-only trials (no validation read
before the freeze), a decided family (``H1``, ``H3``, ``H4`` and their ``-dev`` ids; E-60,
``config/family_decisions.json``) registers train-only trials and no new validation read (exit 3, like the other
refusals), an id whose family has no document under ``docs/`` (or one without a §8.1 block) registers train-only
trials and no validation read either (E-61: a validation read needs a frozen governing document; exit 3), a
document that reads as frozen and that the parser does not accept as the family's pre-registration is refused the
same way (E-62: frozen means parsed), and
the test split is refused unless ``--unlock-test`` is passed and that document exists, is frozen, parses and its
family is not decided (plan E-10, E-47, E-60, E-62); the
window may also be given explicitly with ``--start``/``--end`` (UTC dates or timestamps), which must then lie
inside one split.

Exit codes: 0, the run completed; 2, a bad input, one line ``error: …`` on stderr and nothing registered, which since
E-67 includes a damaged kline, mark or funding file (mis-ordered rows, a null price or funding rate) and a governing
document whose trial ceiling is not an integer; 3, ``refused: …`` by a family guard, the test-split lock or the trial
registry; a run that fails once registered (its row completed ``failed``) leaves as its exception, exit 1.

Since E-72 a window that ends after the test split's end (``config/splits.json``, whatever ``--splits`` names) is
refused under every ``--hypothesis-id`` and with or without ``--unlock-test``: exit 3, one line ``refused: …`` on
stderr that names the window and ends with the rule, printed once every other input has been read and before the
store, the trial registry or any data file is opened, so nothing is registered and no file is written.

Since E-75 one such window runs: the governing document of ``--hypothesis-id`` is a frozen, undecided, parsed
pre-registration of its family that declares a forward window, the window lies inside it, and the window with its
``--warmup-bars`` begins after the test split's end. The trial is registered and counted under rule R1 as a validation
read is. A declared forward window that does not admit the window refuses with exit 3 and a line that names it; every
other case is refused as before. No document declares one until H7's freeze.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cts.backtest.columns import ColumnError
from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR, DEFAULT_WARMUP_BARS, HarnessError, RunSpec, run_from_store
from cts.backtest.portfolio import FORCED_CLOSE_SLIPPAGE_MULTIPLIER, PortfolioRunSpec, run_set_from_store
from cts.backtest.splits import (
    DEFAULT_SPLITS_PATH,
    ClosedFamilyError,
    DecidedFamilyError,
    ForwardDataError,
    ForwardTrial,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    reaches_forward,
    require_before_forward,
)
from cts.config.loader import ConfigError, load_risk_limits, load_strategy_config
from cts.core.time import interval_to_ms, parse_utc
from cts.data.loader import DataIntegrityError, SilverStore
from cts.data.symbol_registry import SymbolNotListedError, SymbolRegistry, SymbolRegistryError, UnknownSymbolError
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, SymbolUniverseError, read_symbol_list, read_universe_csv
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe
from cts.data.universe_screen import read_screen
from cts.execution.sim import DEFAULT_EXECUTION_CONFIG_PATH, SimConfig
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from cts.strategies.base import StrategyError
from cts.strategies.catalog import CONFIG_DIR, is_portfolio_strategy, load_strategy, strategy_ids
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import HypothesisDocumentError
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
    p.add_argument(
        "--symbol",
        action="append",
        default=None,
        help="repeatable; default BTCUSDT; several run the symbol-set harness",
    )
    p.add_argument(
        "--symbols-file", default=None, type=Path, help="universe CSV, universe_screen.json or a text list (symbol set)"
    )
    p.add_argument(
        "--universe",
        default=None,
        type=Path,
        help=f"universe file: listed windows for symbols the registry lacks (default {DEFAULT_UNIVERSE_PATH.name})",
    )
    p.add_argument(
        "--symbol-registry", default=None, type=Path, help="symbol registry CSV (default: config/symbol_registry.csv)"
    )
    p.add_argument(
        "--screen-rule-id", default=None, help="screen rule recorded with a set run (default: the screen file's)"
    )
    p.add_argument(
        "--exchange-step-sizes",
        action="store_true",
        help="round fill quantities down to each symbol's exchange step size (universe file step_size; symbols "
        "without one keep the execution config's quantity_step); off by default so that earlier runs reproduce",
    )
    p.add_argument(
        "--forced-close-slippage",
        default=FORCED_CLOSE_SLIPPAGE_MULTIPLIER,
        type=_decimal,
        help="slippage multiplier of a forced close at a symbol's last traded bar (symbol sets)",
    )
    p.add_argument("--interval", default="1h")
    p.add_argument("--warmup-bars", default=DEFAULT_WARMUP_BARS, type=int, help="history bars before the window")
    p.add_argument("--data-dir", default=Path("data"), type=Path)
    p.add_argument("--artifacts-dir", default=DEFAULT_ARTIFACTS_DIR, type=Path)
    p.add_argument("--risk-config", default=DEFAULT_RISK_CONFIG_PATH, type=Path)
    p.add_argument("--execution-config", default=DEFAULT_EXECUTION_CONFIG_PATH, type=Path)
    p.add_argument("--splits", default=DEFAULT_SPLITS_PATH, type=Path)
    p.add_argument("--registry", default=DEFAULT_REGISTRY_PATH, type=Path, help="trial registry (SQLite, plan E-18)")
    p.add_argument("--purpose", default="research", help="research | sanity | cost_sensitivity | calibration | …")
    p.add_argument(
        "--hypothesis-id",
        default="H1",
        help="family (or <family>-dev): fixes the governing document and the ceiling; a window that reads the "
        "validation split needs that document to exist and be frozen (E-61)",
    )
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
        symbols: list[str] = list(args.symbol or [])
        screen_rule_id = args.screen_rule_id
        if args.symbols_file is not None:
            symbols += [sym for sym in read_symbol_list(args.symbols_file) if sym not in symbols]
            if screen_rule_id is None and args.symbols_file.suffix == ".json":
                rule = read_screen(args.symbols_file).get("rule_id")
                screen_rule_id = str(rule) if rule is not None else None
        if not symbols:
            symbols = ["BTCUSDT"]
        symbol_registry = (
            SymbolRegistry.load(args.symbol_registry) if args.symbol_registry is not None else SymbolRegistry.load()
        )
        universe_source = ""
        min_notional: dict[str, Decimal] = {}
        step_sizes: dict[str, Decimal] = {}
        universe_path = args.universe or (DEFAULT_UNIVERSE_PATH if DEFAULT_UNIVERSE_PATH.is_file() else None)
        portfolio_run = is_portfolio_strategy(strategy_config.strategy)
        if any(sym not in symbol_registry for sym in symbols) or (portfolio_run and universe_path is not None):
            if universe_path is None:
                raise HarnessError(
                    f"symbols outside the registry need a universe file: {sorted(set(symbols) - set(symbol_registry))}"
                )
            universe = read_universe_csv(universe_path)
            if any(sym not in symbol_registry for sym in symbols):
                symbol_registry = registry_from_universe(universe, symbols, base=symbol_registry)
                universe_source = str(universe_path)
            # the weights allocator's per-symbol exchange minimum (E-44); symbols without one take the default
            for sym in symbols:
                row = universe.rows.get(sym)
                if row is not None and row.min_notional is not None:
                    min_notional[sym] = row.min_notional
                # the simulator's per-symbol step size (E-45), only when asked: symbols without an exchangeInfo row
                # (18 of the 237 union symbols) keep the execution config's quantity_step
                if args.exchange_step_sizes and row is not None and row.step_size is not None:
                    step_sizes[sym] = row.step_size
        elif args.exchange_step_sizes:
            raise HarnessError("--exchange-step-sizes needs a universe file (step_size column)")
        set_run = len(symbols) > 1 or args.symbols_file is not None or portfolio_run
        governing = governing_paths(args.hypothesis_id)
        # E-72: a window past the test split's end is refused here, once every input above has been read and before
        # the store, the registry or a data file is opened; the boundary is config/splits.json's, not --splits'.
        # E-75: unless the id's governing document declares a forward window that admits it, warm-up included
        forward_trial = ForwardTrial(args.hypothesis_id, governing.document, start_ms, end_ms)
        require_before_forward(start_ms, end_ms, trial=forward_trial)
        if reaches_forward(end_ms):
            warm_start = start_ms - args.warmup_bars * interval_to_ms(args.interval)
            require_before_forward(warm_start, end_ms, what="window with its warm-up", trial=forward_trial)
        store = SilverStore(
            args.data_dir,
            registry=symbol_registry,
            splits=splits,
            unlock_test=args.unlock_test,
            hypothesis_path=governing.document,
            preregistration_path=governing.record,
        )
        if set_run:
            set_spec = PortfolioRunSpec(
                strategy_config=strategy_config,
                risk_limits=risk_limits,
                sim_config=sim_config,
                symbols=tuple(symbols),
                interval=args.interval,
                start_ms=start_ms,
                end_ms=end_ms,
                split=split_name,
                warmup_bars=args.warmup_bars,
                purpose=args.purpose,
                hypothesis_id=args.hypothesis_id,
                unlock_test=args.unlock_test,
                trial_id=args.trial_id,
                universe_source=universe_source,
                screen_rule_id=screen_rule_id,
                forced_close_slippage_multiplier=args.forced_close_slippage,
                min_notional_usd=min_notional,
                quantity_step=step_sizes,
                notes={"exchange_step_sizes": bool(args.exchange_step_sizes)},
            )
            with bootstrap_registry(args.registry) as registry:
                set_bt, set_result = run_set_from_store(
                    store,
                    set_spec,
                    artifacts_dir=args.artifacts_dir,
                    hypothesis_path=governing.document,
                    preregistration_path=governing.record,
                    registry=registry,
                )
            set_metrics = set_result.compute_metrics()
            if not args.quiet:
                summary = {
                    k: set_metrics[k]
                    for k in (
                        "symbol_count",
                        "closes",
                        "symbol_bars",
                        "fills",
                        "closed_trades",
                        "forced_closes",
                        "final_equity_usd",
                        "net_pnl_usd",
                        "net_return",
                        "fees_usd",
                        "funding_usd",
                        "max_drawdown_fraction",
                        "rejected_decisions",
                        "capacity_limited",
                        "mark_missing",
                        "halted",
                        "status",
                    )
                }
                print(
                    f"trial {set_bt.trial_id}: {set_result.strategy_id} on {len(symbols)} symbols "
                    f"{args.interval} {split_name}"
                )
                print(f"artifacts: {set_bt.out_dir}")
                print(json.dumps(summary, indent=2))
            return 0 if set_result.status == "completed" else 1
        spec = RunSpec(
            strategy_config=strategy_config,
            risk_limits=risk_limits,
            sim_config=sim_config,
            symbol=symbols[0],
            interval=args.interval,
            start_ms=start_ms,
            end_ms=end_ms,
            split=split_name,
            warmup_bars=args.warmup_bars,
            purpose=args.purpose,
            hypothesis_id=args.hypothesis_id,
            unlock_test=args.unlock_test,
            trial_id=args.trial_id,
            # E-71 (S13): the registry this command loaded (the committed file, --symbol-registry, or the universe
            # file's rows for a coin outside it) is the one the risk engine reads, as on the symbol-set path;
            # without it the harness fell back to the committed file and rejected every other coin as unknown
            registry=symbol_registry,
        )
        with bootstrap_registry(args.registry) as registry:
            bt, result = run_from_store(
                store,
                spec,
                artifacts_dir=args.artifacts_dir,
                hypothesis_path=governing.document,
                preregistration_path=governing.record,
                registry=registry,
            )
    except (
        ForwardDataError,  # a window after the test split's end (E-72), before anything is opened or registered
        LockedTestSplitError,
        WithdrawnFamilyError,
        ClosedFamilyError,
        UnfrozenPreregistrationError,
        DecidedFamilyError,
    ) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except RegistryError as exc:
        print(f"refused by the trial registry: {exc}", file=sys.stderr)
        return 3
    except (
        HarnessError,
        ConfigError,
        StrategyError,
        FileNotFoundError,
        SymbolRegistryError,
        SymbolUniverseError,
        UniverseRegistryError,
        UnknownSymbolError,
        SymbolNotListedError,  # a single-symbol window outside the symbol's listing (E-71); a set run clips it
        DataIntegrityError,  # a damaged or mis-ordered kline, mark or funding file, or a null funding rate (E-67)
        ColumnError,  # a null price in a kline or mark file (E-67)
        HypothesisDocumentError,  # a governing document whose trial ceiling is not an integer (E-67)
    ) as exc:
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
