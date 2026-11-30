"""Run family H7's development grid and evaluate E6 on it (task E-78; docs/HYPOTHESIS_H7.md §2, §9, §13)::

    .venv/bin/python scripts/experiments/run_h7_dev_grid.py --dry-run \\
        --registry <worktree>/state/h7dev/trials.db --artifacts-dir <worktree>/artifacts/h7dev
    .venv/bin/python scripts/experiments/run_h7_dev_grid.py --data-dir /path/to/data \\
        --registry <worktree>/state/h7dev/trials.db --artifacts-dir <worktree>/artifacts/h7dev

The grid is ``cts.research.campaign_h7.H7_DEV_SPEC``: H7a ``lowvol_beta_balanced`` at 1× costs on
``volatility.lookback_days`` {15, 21, 30, 42, 60} × ``universe.top_n`` {24, 30, 36}, under ``H7-dev``, train-only and
not counted by rule R1. Everything else comes from the family's document (``docs/HYPOTHESIS_H7.md`` §8.1 ``grid`` and
``h7.development_grid``, or ``--hypothesis``): the development window 2020-08-01 → 2024-01-31, the warm-up of 2,400
bars, the trial prefix, the risk and execution files, and E6's levels, which the gate refuses if they are looser than
H1's.
A document whose grid is not the spec's is refused before anything is planned.

``--dry-run`` plans the fifteen points (their trial ids and configuration hashes, the window, each point's warm-up need,
the train-only check, the registry path) and reads no market data: it opens neither the store nor the registry.
Without it, each point runs through the symbol-set harness (``run_set_from_store``), which registers the trial before
its first bar and asks the family guards; a completed point is reused, a point that did not complete keeps its row and
is retried under ``-r2``; then E6 is evaluated on the fifteen net Sharpes (``cts.research.experiments.e6_plateau``: a
kill if no point is positive, the plateau score is below 0.6 or an adjacent drop exceeds 30 % of the grid's maximum).
Outputs under ``<artifacts-dir>/experiments_h7_dev/``: ``E6.json``, ``runs.json``, ``summary.md``,
``registry_export.json``.

**Where it writes.** ``--registry`` and ``--artifacts-dir`` have no default. The program's registry (this checkout's
``state/trials.db`` or the main checkout's) is refused, as is a registry or an artifacts directory inside the data
store, and ``CTS_DATA_DIR`` in the environment. Run it from a clean detached checkout of the commit, with the registry
and the artifacts in the run's worktree (the ``running-on-real-data`` skill). Exit code 0 when the grid completed
(whatever E6 decided) or the dry run printed its plan, 2 when refused.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.analytics.artifacts import ArtifactsError  # noqa: E402
from cts.backtest.harness import HarnessError  # noqa: E402
from cts.backtest.splits import (  # noqa: E402
    DEFAULT_SPLITS_PATH,
    ClosedFamilyError,
    DecidedFamilyError,
    ForwardDataError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
)
from cts.config.loader import ConfigError, load_risk_limits  # noqa: E402
from cts.data.loader import DataIntegrityError, SilverStore  # noqa: E402
from cts.data.symbol_registry import SymbolRegistry, SymbolRegistryError  # noqa: E402
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, SymbolUniverseError, read_symbol_list, read_universe_csv  # noqa: E402
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe  # noqa: E402
from cts.data.universe_screen import read_screen  # noqa: E402
from cts.execution.sim import SimConfig  # noqa: E402
from cts.research.campaign_h7 import (  # noqa: E402
    DEV_GRID_OUTPUT_DIR,
    H7_DEV_SPEC,
    DevGridRunner,
    DevGridSpec,
    check_places,
    plan_dev_grid,
    read_dev_grid_document,
)
from cts.research.experiments import ExperimentError  # noqa: E402
from cts.validation.families import governing_paths  # noqa: E402
from cts.validation.gate import GateError  # noqa: E402
from cts.validation.hypothesis_doc import HypothesisDocumentError  # noqa: E402
from cts.validation.registry import RegistryError, TrialBudgetExceededError, bootstrap_registry  # noqa: E402

H7_SYMBOLS = ROOT / "config" / "universe_screen.json"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_h7_dev_grid", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--registry", type=Path, required=True, help="a scratch registry; never the program's")
    p.add_argument("--artifacts-dir", type=Path, required=True)
    p.add_argument("--data-dir", type=Path, default=None, help="the silver store (required unless --dry-run)")
    p.add_argument(
        "--hypothesis", type=Path, default=None, help="default: the governing document of H7-dev (HYPOTHESIS_H7.md)"
    )
    p.add_argument("--splits", type=Path, default=DEFAULT_SPLITS_PATH)
    p.add_argument("--symbols-file", type=Path, default=H7_SYMBOLS, help="universe_screen.json, a CSV or a text list")
    p.add_argument("--universe", type=Path, default=None, help=f"universe CSV (default {DEFAULT_UNIVERSE_PATH.name})")
    p.add_argument("--symbol-registry", type=Path, default=None)
    p.add_argument("--out-dir", type=Path, default=None, help=f"default: <artifacts-dir>/{DEV_GRID_OUTPUT_DIR}")
    p.add_argument("--dry-run", action="store_true", help="plan the points and print them; read no market data")
    return p


def main(argv: Sequence[str] | None = None, *, spec: DevGridSpec = H7_DEV_SPEC) -> int:
    args = build_parser().parse_args(argv)
    try:
        governing = governing_paths(spec.hypothesis_id)
        hypothesis_path: Path = args.hypothesis if args.hypothesis is not None else governing.document
        if not args.dry_run and args.data_dir is None:
            raise ExperimentError("--data-dir is required to run the grid (a --dry-run reads no market data)")
        check_places(registry=args.registry, artifacts_dir=args.artifacts_dir, data_dir=args.data_dir, root=ROOT)
        document = read_dev_grid_document(spec, hypothesis_path, root=ROOT)
        splits = Splits.load(args.splits)
        plan = plan_dev_grid(spec, document, splits, registry_path=args.registry)
        for line in plan.lines():
            print(line, flush=True)
        if args.dry_run:
            return 0
        assert args.data_dir is not None
        risk_limits = load_risk_limits(document.risk_path)
        sim_config = SimConfig.from_yaml(document.execution_path)
        symbols = read_symbol_list(args.symbols_file)
        screen_rule_id = None
        if args.symbols_file.suffix == ".json":
            rule = read_screen(args.symbols_file).get("rule_id")
            screen_rule_id = str(rule) if rule is not None else None
        symbol_registry = (
            SymbolRegistry.load(args.symbol_registry) if args.symbol_registry is not None else SymbolRegistry.load()
        )
        universe_path = args.universe or (DEFAULT_UNIVERSE_PATH if DEFAULT_UNIVERSE_PATH.is_file() else None)
        min_notional: dict[str, Decimal] = {}
        universe_source = ""
        if universe_path is not None:
            universe = read_universe_csv(universe_path)
            if any(s not in symbol_registry for s in symbols):
                symbol_registry = registry_from_universe(universe, symbols, base=symbol_registry)
                universe_source = str(universe_path)
            for s in symbols:
                row = universe.rows.get(s)
                if row is not None and row.min_notional is not None:
                    min_notional[s] = row.min_notional
        store = SilverStore(
            args.data_dir,
            registry=symbol_registry,
            splits=splits,
            hypothesis_path=hypothesis_path,
            preregistration_path=governing.record,
        )
        out_dir = args.out_dir if args.out_dir is not None else Path(args.artifacts_dir) / DEV_GRID_OUTPUT_DIR
        with bootstrap_registry(args.registry) as registry:
            print(
                f"registry count_all {registry.count_all()} (rule R1), {spec.hypothesis_id} "
                f"{registry.count(spec.hypothesis_id, all_splits=True)} rows before the grid",
                flush=True,
            )
            runner = DevGridRunner(
                plan,
                store=store,
                registry=registry,
                artifacts_dir=Path(args.artifacts_dir),
                risk_limits=risk_limits,
                sim_config=sim_config,
                symbols=tuple(sorted(set(symbols))),
                symbol_registry=symbol_registry,
                universe_source=universe_source,
                screen_rule_id=screen_rule_id,
                min_notional_usd=min_notional,
                log=lambda msg: print(msg, flush=True),
            )
            outcome = runner.run()
            for key, path in runner.write(outcome, out_dir).items():
                print(f"{key}: {path}")
            print(f"E6 {outcome.e6.status}: {'; '.join(outcome.e6.kill_reasons) or 'no kill'}")
            print(f"registry count_all after the grid: {registry.count_all()}")
    except (
        ExperimentError,
        ArtifactsError,
        RegistryError,
        TrialBudgetExceededError,
        HarnessError,
        DataIntegrityError,
        ConfigError,
        GateError,
        HypothesisDocumentError,
        UnfrozenPreregistrationError,
        WithdrawnFamilyError,
        ClosedFamilyError,
        DecidedFamilyError,
        LockedTestSplitError,
        ForwardDataError,
        SymbolRegistryError,
        SymbolUniverseError,
        UniverseRegistryError,
        OSError,
    ) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
