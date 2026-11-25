"""E-71: one run of a catalog strategy under an overlay, through the symbol-set harness::

    .venv/bin/python scripts/experiments/e71_overlay_run.py --strategy bos_choch --variant leg_following \\
        --symbols-file docs/e71/coins/BTCUSDT.txt --overlay vol_scaled --overlay-param sigma_target=0.60 \\
        --start 2020-09-01 --end 2023-01-31T23:59:59.999Z --hypothesis-id E71 --trial-id <id> \\
        --risk-config config/risk/e71_signal_level.yaml --execution-config config/execution/e71_signal_level.yaml \\
        --data-dir <store> --registry <scratch>/trials.db --artifacts-dir <scratch>/artifacts

The overlays (``cts/strategies/overlays.py``, ``docs/e71/addendum_1_phase3_candidates.md``) are outside the catalog,
so ``python -m cts.backtest`` cannot run them. This module does what that command does for a symbol set (the same
loaders, the same store, the same harness, the same registry bootstrap, the same exit codes) and differs in one
thing: the decision source of the run is built here, from the base strategy of the catalog wrapped in the overlay,
and handed to the harness through its own ``decision_source`` seam.

* A **per-coin overlay** wraps the base strategy of every symbol and goes through the Phase-1 allocator, exactly as
  the harness builds its own per-symbol source.
* The **book overlay** wraps the base portfolio strategy and goes through the weights allocator built as the harness
  builds it (the base's sizing, the universe file's minimum notionals, the risk file's limits).
* The **replay control** of Phase 4 (``--overlay replay --overlay-param source=<trial id> --overlay-param
  shift=<bars>``) wraps ``buy_hold`` on one coin and holds the position path of a completed run of that coin and
  window, read from ``<artifacts-dir>/runs/<trial id>`` and moved ``shift`` bars later.
* The trial is registered under the base strategy's name and variant with the overlay recorded in ``params``
  (``e71_overlay``), so its configuration hash differs from the base's. A book overlay's ``params`` also carry
  ``unit_notional_usd: 1``: with an injected source the harness asks for a unit for its flatten intents, which are
  sized by the position and never by the unit.

What it refuses (exit 2): any id but ``E71`` (``docs/E71_PROTOCOL.md`` section 3.2), a window that is not wholly
inside the train split, and every cell the protocol excludes (the overlay builders refuse them). Since E-76 also a
strategy added to the catalog after E-71 (:data:`cts.research.e71_launcher.ADDED_AFTER_E71`, family H7's), which had
no configuration file before and was refused then. There is no ``--split`` and no ``--unlock-test``. A refusal by a
family guard or by the registry is exit 3, as in the CLI.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from cts.analytics.artifacts import ArtifactsError, RunArtifacts
from cts.backtest.columns import ColumnError
from cts.backtest.harness import DEFAULT_WARMUP_BARS, HarnessError
from cts.backtest.portfolio import (
    DecisionSource,
    PerSymbolStrategies,
    PortfolioRunSpec,
    PortfolioStrategySource,
    run_set_from_store,
)
from cts.backtest.splits import (
    ClosedFamilyError,
    DecidedFamilyError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
)
from cts.config.loader import ConfigError, RiskLimits, StrategyConfig, load_risk_limits, thaw
from cts.core.time import parse_utc
from cts.data.loader import DataIntegrityError, SilverStore
from cts.data.symbol_registry import SymbolRegistry, SymbolRegistryError, UnknownSymbolError
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, SymbolUniverseError, read_symbol_list, read_universe_csv
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe
from cts.data.universe_screen import read_screen
from cts.execution.sim import SimConfig
from cts.portfolio.allocator import Allocator, unit_notional_from_config
from cts.portfolio.weights import AllocatorLimits, SizingConfig, WeightsAllocator
from cts.research.e71_launcher import ADDED_AFTER_E71
from cts.research.e71_shift_null import ShiftNullError, replay_schedule, run_path, unit_of
from cts.strategies.base import BaseStrategy, StrategyError
from cts.strategies.catalog import (
    CONFIG_DIR,
    build_portfolio_strategy,
    build_strategy,
    is_portfolio_strategy,
    load_strategy,
)
from cts.strategies.overlays import REPLAY, Replayed, build_book_overlay, build_overlay
from cts.strategies.portfolio import is_hedged_book
from cts.validation.families import governing_paths
from cts.validation.registry import RegistryError, bootstrap_registry

OVERLAY_ID: Final[str] = "E71"
OVERLAY_KEY: Final[str] = "e71_overlay"


def overlay_config(base: StrategyConfig, name: str, params: Mapping[str, str]) -> StrategyConfig:
    """The configuration an overlay run is registered under: the base's, with the overlay in its ``params``."""
    thawed = thaw(base.params)
    assert isinstance(thawed, dict)
    merged: dict[str, object] = dict(thawed)
    merged[OVERLAY_KEY] = {"name": name, "params": dict(sorted(params.items()))}
    if is_portfolio_strategy(base.strategy):
        merged["unit_notional_usd"] = 1  # the harness's flatten allocator; no order is sized by it (module docstring)
    return StrategyConfig.from_mapping(
        {"strategy": base.strategy, "variant": base.variant, "params": merged}, source=f"{base.source}+{name}"
    )


def replay_strategy(base: StrategyConfig, params: Mapping[str, str], symbol: str, artifacts_dir: Path) -> Replayed:
    """The replay control of Phase 4 on ``symbol``: the position path of the completed run ``params["source"]`` (a
    run of this coin and window under the same artifacts directory), moved ``params["shift"]`` bars later."""
    if set(params) != {"source", "shift"} or not params["shift"].isdigit():
        raise HarnessError(f"{REPLAY} takes source=<trial id> and shift=<bars>, got {sorted(params)}")
    source_dir = artifacts_dir / "runs" / params["source"]
    try:
        source = RunArtifacts.load(source_dir, lazy=True)
        _, exposure, _, _ = run_path(symbol, source, unit_of(source))
    except (ArtifactsError, ShiftNullError) as exc:
        raise HarnessError(f"{REPLAY}: the source run {params['source']!r} cannot be replayed: {exc}") from exc
    schedule = replay_schedule(source.close_times, exposure, int(params["shift"]))
    source.release()
    return Replayed(build_strategy(base, symbol), schedule, f"{params['source']}.s{params['shift']}")


def build_source(
    base: StrategyConfig,
    name: str,
    params: Mapping[str, str],
    *,
    symbols: Sequence[str],
    risk_limits: RiskLimits,
    sim_config: SimConfig,
    min_notional_usd: Mapping[str, Decimal],
    artifacts_dir: Path | None = None,
) -> DecisionSource:
    """The decision source of an overlay run, built as the harness builds the base's own."""
    strategies: dict[str, BaseStrategy]
    if is_portfolio_strategy(base.strategy):
        book = build_book_overlay(name, build_portfolio_strategy(base), params)
        weights = WeightsAllocator(
            SizingConfig.from_params(base.params, base.source),
            min_notional_usd=min_notional_usd,
            limits=AllocatorLimits.from_risk_limits(risk_limits),
            hedged_book=is_hedged_book(book),
        )
        return PortfolioStrategySource(book, weights)
    if name == REPLAY:
        if len(symbols) != 1 or artifacts_dir is None:
            raise HarnessError(f"{REPLAY} runs one coin and reads its path under the artifacts directory")
        strategies = {symbols[0]: replay_strategy(base, params, symbols[0], artifacts_dir)}
    else:
        strategies = {symbol: build_overlay(name, build_strategy(base, symbol), params) for symbol in symbols}
    allocator = Allocator(
        unit_notional_from_config(base),
        compounding=sim_config.compounding,
        initial_equity_usd=sim_config.initial_equity_usd,
    )
    return PerSymbolStrategies(strategies, allocator)


def parse_params(items: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key or not value or key in out:
            raise HarnessError(f"--overlay-param takes KEY=VALUE once per key, got {item!r}")
        out[key] = value
    return out


def _ts(text: str) -> int:
    try:
        return parse_utc(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _decimal(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from exc
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError(f"must be a finite positive number: {text!r}")
    return value


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_overlay_run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--strategy", required=True, help="the base strategy, by its catalog name")
    p.add_argument("--variant", default=None)
    p.add_argument(
        "--overlay",
        required=True,
        help="vol_scaled | loss_limit | regime_gate | loss_brake | book_brake, or a control: lagged | replay | "
        "book_lagged",
    )
    p.add_argument("--overlay-param", action="append", default=[], help="KEY=VALUE, once per parameter")
    p.add_argument("--symbols-file", required=True, type=Path)
    p.add_argument("--start", required=True, type=_ts)
    p.add_argument("--end", required=True, type=_ts)
    p.add_argument("--costs", default="1.0", type=_decimal)
    p.add_argument("--warmup-bars", default=DEFAULT_WARMUP_BARS, type=int)
    p.add_argument("--exchange-step-sizes", action="store_true")
    p.add_argument("--risk-config", required=True, type=Path)
    p.add_argument("--execution-config", required=True, type=Path)
    p.add_argument("--hypothesis-id", required=True, help="E71, the only id an overlay run registers under")
    p.add_argument("--purpose", default="e71-overlay")
    p.add_argument("--trial-id", required=True)
    p.add_argument("--data-dir", required=True, type=Path)
    p.add_argument("--registry", required=True, type=Path)
    p.add_argument("--artifacts-dir", required=True, type=Path)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.hypothesis_id != OVERLAY_ID:
            raise HarnessError(f"an overlay run registers under {OVERLAY_ID}, not {args.hypothesis_id!r}")
        if args.strategy in ADDED_AFTER_E71:
            # E-76: before family H7's strategies were in the catalog load_strategy refused them (exit 2); still refused
            raise HarnessError(
                f"{args.strategy} was added to the catalog after E-71 (E-76) and is not run under {OVERLAY_ID}"
            )
        base = load_strategy(args.strategy, args.variant, config_dir=CONFIG_DIR)
        params = parse_params(args.overlay_param)
        risk_limits = load_risk_limits(args.risk_config)
        sim_config = SimConfig.from_yaml(args.execution_config, cost_multiplier=args.costs)
        splits = Splits.load()
        if args.end <= args.start:
            raise HarnessError("--end must be after --start")
        if list(splits.overlapping(args.start, args.end)) != ["train"]:
            raise HarnessError("an overlay run lies wholly inside the train split")
        symbols = list(read_symbol_list(args.symbols_file))
        screen_rule_id: str | None = None
        if args.symbols_file.suffix == ".json":
            rule = read_screen(args.symbols_file).get("rule_id")
            screen_rule_id = str(rule) if rule is not None else None
        # the registry, the minimum notionals and the step sizes as ``python -m cts.backtest`` derives them
        symbol_registry = SymbolRegistry.load()
        universe_source = ""
        min_notional: dict[str, Decimal] = {}
        step_sizes: dict[str, Decimal] = {}
        universe_path = DEFAULT_UNIVERSE_PATH if DEFAULT_UNIVERSE_PATH.is_file() else None
        book = is_portfolio_strategy(base.strategy)
        if any(s not in symbol_registry for s in symbols) or (book and universe_path is not None):
            if universe_path is None:
                raise HarnessError("symbols outside the registry need the universe file")
            universe = read_universe_csv(universe_path)
            if any(s not in symbol_registry for s in symbols):
                symbol_registry = registry_from_universe(universe, symbols, base=symbol_registry)
                universe_source = str(universe_path)
            for symbol in symbols:
                row = universe.rows.get(symbol)
                if row is not None and row.min_notional is not None:
                    min_notional[symbol] = row.min_notional
                if args.exchange_step_sizes and row is not None and row.step_size is not None:
                    step_sizes[symbol] = row.step_size
        elif args.exchange_step_sizes:
            raise HarnessError("--exchange-step-sizes needs the universe file (step_size column)")
        source = build_source(
            base,
            args.overlay,
            params,
            symbols=symbols,
            risk_limits=risk_limits,
            sim_config=sim_config,
            min_notional_usd=min_notional,
            artifacts_dir=args.artifacts_dir,
        )
        governing = governing_paths(args.hypothesis_id)
        store = SilverStore(
            args.data_dir,
            registry=symbol_registry,
            splits=splits,
            unlock_test=False,
            hypothesis_path=governing.document,
            preregistration_path=governing.record,
        )
        spec = PortfolioRunSpec(
            strategy_config=overlay_config(base, args.overlay, params),
            risk_limits=risk_limits,
            sim_config=sim_config,
            symbols=tuple(symbols),
            interval="1h",
            start_ms=args.start,
            end_ms=args.end,
            split="train",
            warmup_bars=args.warmup_bars,
            purpose=args.purpose,
            hypothesis_id=args.hypothesis_id,
            unlock_test=False,
            trial_id=args.trial_id,
            universe_source=universe_source,
            screen_rule_id=screen_rule_id,
            min_notional_usd=min_notional,
            quantity_step=step_sizes,
            notes={
                "exchange_step_sizes": bool(args.exchange_step_sizes),
                OVERLAY_KEY: {"name": args.overlay, "params": dict(sorted(params.items()))},
            },
        )
        with bootstrap_registry(args.registry) as registry:
            bt, result = run_set_from_store(
                store,
                spec,
                artifacts_dir=args.artifacts_dir,
                hypothesis_path=governing.document,
                preregistration_path=governing.record,
                registry=registry,
                decision_source=source,
            )
    except (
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
        DataIntegrityError,
        ColumnError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not args.quiet:
        metrics = result.compute_metrics()
        summary = {
            k: metrics[k]
            for k in ("closes", "fills", "closed_trades", "net_pnl_usd", "max_drawdown_fraction", "status")
        }
        print(f"trial {bt.trial_id}: {result.strategy_id} on {len(symbols)} symbols")
        print(f"artifacts: {bt.out_dir}")
        print(json.dumps(summary, indent=2))
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
