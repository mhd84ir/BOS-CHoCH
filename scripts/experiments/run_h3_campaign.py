"""Run a portfolio family's §9 campaign on a symbol set (task E-46; family-aware since E-52a)::

    .venv/bin/python scripts/experiments/run_h3_campaign.py --dry-run      # list the trials and their ids, run nothing
    .venv/bin/python scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H3-dev \\
        --trial-prefix e46-campaign --data-dir /path/to/data --risk-config config/risk/h3.yaml
    .venv/bin/python scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H3   # after the freeze
    .venv/bin/python scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H4-dev \\
        --spend-after-early-kill --grid always --inverted always     # family H4 (docs/HYPOTHESIS_H4.md), burn-in

The family is the hypothesis id's (``H3`` / ``H3-dev`` → ``docs/HYPOTHESIS_H3.md``, ``H4`` / ``H4-dev`` →
``docs/HYPOTHESIS_H4.md``, ``H5`` / ``H5-dev`` → ``docs/HYPOTHESIS_H5.md``, ``cts/validation/families.py``);
``--hypothesis`` names the document explicitly (a copy under test); a family whose document cannot be read is refused.
The plan — variants, baselines, grid, E3's reading, output names — is the family's
(``cts.research.campaign_h3.family_spec_for``); the default risk and execution files are the document's §8.1
``config_files`` (H3's for H3 and H4; H5's document names ``config/risk/h5.yaml`` and
``config/execution/h5_research.yaml``), the default trial prefix ``h3`` / ``h4`` / ``h5``. H5 is closed before its
freeze (``docs/decisions/gate_c_h5.md``), so ``H5`` / ``H5-dev`` are refused since E-57: a withdrawn or closed family's
campaign, its dry run included, is refused before anything is planned (exit 2). H3 and H4 are decided
(``config/family_decisions.json``: FAIL, ``docs/decisions/gate_c_h3.md`` and ``gate_c_h4.md``), so since E-60 a campaign
under ``H3`` / ``H3-dev`` / ``H4`` / ``H4-dev`` whose window reads the validation split — ``--window decision``, or a
``--start`` / ``--end`` that reaches it — is refused the same way, dry run included, before anything is loaded or
planned (exit 2, nothing on stdout); a train-only window (``--window burn_in``) plans and runs as before.

Every run goes through the symbol-set harness and is registered before it starts; the family guards, the test-split
lock and the ceiling apply as they do to ``python -m cts.backtest`` — a window that reads the validation split under
a draft document is **refused by the harness** (exit 2, ``refused: …``), never bypassed. ``--window burn_in`` /
``decision`` take the windows from the document's §8.1 (``burn_in_window``, ``decision_window``) with the warm-ups of
``<family>.warmup_bars``; ``--start`` / ``--end`` give an explicit window. The exchange step sizes follow the document
unless ``--exchange-step-sizes`` / ``--no-exchange-step-sizes`` is given: on for a decision-window campaign when §8.1
``<family>.execution_flags.exchange_step_sizes`` is true (the H3 freeze decision B6), off on the burn-in so that the
§12 references reproduce. Outputs under ``<artifacts-dir>/experiments_<family>/`` (``experiments_h3``,
``experiments_h4``, ``experiments_h5``): ``E0.json`` … ``E9.json``, ``gate_inputs_<variant>.json`` (for
``scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_<F>.md --hypothesis-id <F>``),
``<family>_analysis_<label>.json``, ``runs.json``, ``summary.md``, ``registry_export.json``. Exit code 0 when the
campaign completed (whatever the kill decisions), 2 when refused.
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
from cts.analytics.decomposition import DecompositionError  # noqa: E402
from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR, HarnessError  # noqa: E402
from cts.backtest.splits import (  # noqa: E402
    DEFAULT_SPLITS_PATH,
    STATUS_FROZEN,
    ClosedFamilyError,
    DecidedFamilyError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    WithdrawnFamilyError,
    document_status,
    guard_decided_family,
    guard_family_may_register,
)
from cts.config.loader import ConfigError, load_risk_limits  # noqa: E402
from cts.core.time import parse_utc  # noqa: E402
from cts.data.loader import DataIntegrityError, SilverStore  # noqa: E402
from cts.data.symbol_registry import SymbolRegistry, SymbolRegistryError  # noqa: E402
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, SymbolUniverseError, read_symbol_list, read_universe_csv  # noqa: E402
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe  # noqa: E402
from cts.data.universe_screen import read_screen  # noqa: E402
from cts.execution.sim import SimConfig  # noqa: E402
from cts.research.campaign_h3 import (  # noqa: E402
    H3Campaign,
    H3CampaignConfig,
    exchange_step_sizes_default,
    family_spec_for,
)
from cts.research.experiments import ExperimentError  # noqa: E402
from cts.validation.families import governing_paths  # noqa: E402
from cts.validation.gate import GateError  # noqa: E402
from cts.validation.hypothesis_doc import HypothesisDocumentError, load_preregistered  # noqa: E402
from cts.validation.registry import DEFAULT_REGISTRY_PATH, RegistryError, TrialBudgetExceededError, bootstrap_registry  # noqa: E402

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H3_RISK = ROOT / "config" / "risk" / "h3.yaml"
H3_EXECUTION = ROOT / "config" / "execution" / "h3_research.yaml"
H3_SYMBOLS = ROOT / "config" / "universe_screen.json"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_h3_campaign", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument(
        "--hypothesis", type=Path, default=None, help="default: the governing document of --hypothesis-id's family"
    )
    p.add_argument(
        "--hypothesis-id",
        default="H3-dev",
        help="the family and its stage: <F>-dev before the freeze (train-only), <F> after it (H3-dev, H3, H5-dev, …)",
    )
    p.add_argument("--splits", type=Path, default=DEFAULT_SPLITS_PATH)
    p.add_argument(
        "--risk-config", type=Path, default=None, help=f"default: the document's config_files.risk ({H3_RISK.name})"
    )
    p.add_argument(
        "--execution-config",
        type=Path,
        default=None,
        help=f"default: the document's config_files.execution ({H3_EXECUTION.name})",
    )
    p.add_argument("--symbols-file", type=Path, default=H3_SYMBOLS, help="universe_screen.json, a CSV or a text list")
    p.add_argument("--universe", type=Path, default=None, help=f"universe CSV (default {DEFAULT_UNIVERSE_PATH.name})")
    p.add_argument("--symbol-registry", type=Path, default=None)
    p.add_argument("--window", choices=["burn_in", "decision"], default="burn_in", help="from the document's §8.1")
    p.add_argument("--start", default=None, help="explicit window start (UTC); with --end")
    p.add_argument("--end", default=None, help="explicit window end (UTC, inclusive)")
    p.add_argument(
        "--warmup-bars", type=int, default=None, help="default: the document's <family>.warmup_bars for the window"
    )
    p.add_argument("--trial-prefix", default=None, help="default: the family's (h3, h4, h5)")
    p.add_argument("--reps", type=int, default=2_000)
    p.add_argument("--seed", type=int, default=20261017)
    p.add_argument("--grid", choices=["auto", "never", "always"], default="auto")
    p.add_argument("--inverted", choices=["auto", "never", "always"], default="auto")
    p.add_argument("--no-baseline-cost-reruns", action="store_true", help="skip the baselines' 0.5×/2×/3× re-runs")
    p.add_argument(
        "--exchange-step-sizes",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="round quantities to the exchange step sizes (config/symbol_universe.csv step_size). Default: what the "
        "document says for the window — on for a decision-window (validation-reading) campaign when its §8.1 "
        "<family>.execution_flags.exchange_step_sizes is true (the H3 freeze, docs/decisions/h3_freeze.md B6), off for "
        "the burn-in so that the §12 references reproduce; --no-exchange-step-sizes turns it off explicitly (recorded)",
    )
    p.add_argument(
        "--spend-after-early-kill",
        action="store_true",
        help="development only (train-only windows): run the baselines, the cost re-runs, E4, E5 and E7 although "
        "every variant was killed at E1–E3, E8 or E9; refused on a validation-reading window",
    )
    p.add_argument("--out-dir", type=Path, default=None, help="default: <artifacts-dir>/experiments_<family>")
    p.add_argument(
        "--adopt",
        action="append",
        default=[],
        metavar="LABEL=TRIAL_ID",
        help="stand a label of the plan (h3a-1x, base-market_ew-1x, h4a-2x, …) on an existing registered run of the "
        "same strategy, costs and window instead of spending a trial (repeatable; H4 may adopt H3's baseline rows)",
    )
    p.add_argument("--dry-run", action="store_true", help="print every planned trial and its id, run nothing")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        governing = governing_paths(args.hypothesis_id)
        hypothesis_path: Path = args.hypothesis if args.hypothesis is not None else governing.document
        # a withdrawn or closed family governs no new trial (E-57): the harness would refuse every trial of the plan
        # before registration, so the campaign, its dry run included, is refused before anything is planned
        try:
            guard_family_may_register(args.hypothesis_id, hypothesis_path, reads_validation=False)
        except (WithdrawnFamilyError, ClosedFamilyError) as exc:
            raise type(exc)(f"the campaign (every trial of its plan) {exc}") from exc
        pre = load_preregistered(hypothesis_path)
        spec = family_spec_for(pre)  # refuses a family without a campaign specification
        out_dir = args.out_dir if args.out_dir is not None else Path(args.artifacts_dir) / spec.output_dir_name
        files = pre.family_block.get("config_files")
        files = files if isinstance(files, dict) else {}
        risk_path = args.risk_config if args.risk_config is not None else ROOT / str(files.get("risk", H3_RISK))
        execution_path = (
            args.execution_config
            if args.execution_config is not None
            else ROOT / str(files.get("execution", H3_EXECUTION))
        )
        splits = Splits.load(args.splits)
        warmups = pre.family_block.get("warmup_bars")
        if args.start is not None or args.end is not None:
            if args.start is None or args.end is None:
                raise ExperimentError("give both --start and --end")
            start_ms, end_ms = parse_utc(args.start), parse_utc(args.end)
            warmup_default = 8_760
        else:
            window = pre.burn_in_window if args.window == "burn_in" else pre.decision_window
            if window is None:
                raise ExperimentError(f"{hypothesis_path}: no {args.window} window in §8.1")
            start_ms, end_ms = parse_utc(window["start"]), parse_utc(window["end"])
            key = "calibration_runs" if args.window == "burn_in" else "decision_window_runs"
            warmup_default = int(str(warmups[key])) if isinstance(warmups, dict) and key in warmups else 8_760
        warmup_bars = args.warmup_bars if args.warmup_bars is not None else warmup_default
        if end_ms <= start_ms:
            raise ExperimentError("--end must be after --start")
        overlapping = splits.overlapping(start_ms, end_ms)
        # a decided family registers no new validation read (E-60): the harness would refuse every trial of a plan
        # whose window reads the validation split, so that campaign, its dry run included, is refused here, before
        # anything is loaded or planned; a train-only window (the burn-in) goes on as before
        try:
            guard_decided_family(args.hypothesis_id, hypothesis_path, reads_validation="validation" in overlapping)
        except DecidedFamilyError as exc:
            raise DecidedFamilyError(f"the campaign (every trial of its plan) {exc}") from exc
        risk_limits = load_risk_limits(risk_path)
        sim_config = SimConfig.from_yaml(execution_path)
        split = overlapping[0] if len(overlapping) == 1 else "+".join(overlapping)
        # the exchange step sizes (E-48, B6): the document decides for the window unless the flag was given
        documented = exchange_step_sizes_default(pre, reads_validation="validation" in overlapping)
        step_sizes_on = documented if args.exchange_step_sizes is None else bool(args.exchange_step_sizes)
        if documented and not step_sizes_on:
            print(
                f"note: {hypothesis_path} §8.1 says decision-window runs pass --exchange-step-sizes; this campaign "
                "turns them off explicitly, which every run's notes.exchange_step_sizes records (a deviation from the "
                f"pre-registration goes to docs/HYPOTHESIS_{pre.hypothesis_family}_ERRATA.md)",
                flush=True,
            )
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
        step_sizes: dict[str, Decimal] = {}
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
                if step_sizes_on and row is not None and row.step_size is not None:
                    step_sizes[s] = row.step_size
        elif step_sizes_on:
            raise ExperimentError(
                "the exchange step sizes need a universe file (step_size column); the document requires them on the "
                "decision window"
                if documented
                else "--exchange-step-sizes needs a universe file (step_size column)"
            )
        store = SilverStore(
            args.data_dir,
            registry=symbol_registry,
            splits=splits,
            hypothesis_path=hypothesis_path,
            preregistration_path=governing.record,
        )
        config = H3CampaignConfig(
            artifacts_dir=Path(args.artifacts_dir),
            registry_path=Path(args.registry),
            symbols=tuple(sorted(set(symbols))),
            start_ms=start_ms,
            end_ms=end_ms,
            split=split,
            hypothesis_path=Path(hypothesis_path),
            hypothesis_id=args.hypothesis_id,
            warmup_bars=warmup_bars,
            trial_prefix=args.trial_prefix or spec.default_trial_prefix,
            universe_source=universe_source,
            screen_rule_id=screen_rule_id,
            reps=args.reps,
            seed=args.seed,
            run_grid=args.grid,
            run_inverted=args.inverted,
            baseline_cost_reruns=not args.no_baseline_cost_reruns,
            min_notional_usd=min_notional,
            quantity_step=step_sizes,
            exchange_step_sizes=step_sizes_on,
            spend_after_early_kill=bool(args.spend_after_early_kill),
            log=lambda msg: print(msg, flush=True),
        )
        with bootstrap_registry(args.registry) as registry:
            campaign = H3Campaign(
                config,
                registry=registry,
                risk_limits=risk_limits,
                sim_config=sim_config,
                store=store,
                symbol_registry=symbol_registry,
                splits=splits,
                preregistered=pre,
            )
            for item in args.adopt:
                label, sep, trial_id = str(item).partition("=")
                if not sep or not label or not trial_id:
                    raise ExperimentError(f"--adopt wants LABEL=TRIAL_ID, got {item!r}")
                campaign.adopt(label, trial_id)
            # a validation-reading window refuses the development flags and another bootstrap than the document's
            # before the plan is listed (execute() checks the same)
            campaign.check_validation_window_settings()
            plan = campaign.plan()
            base = [r for r in plan if r.status != "conditional"]
            window_utc = campaign.window_utc()
            # draft or frozen: a withdrawn or closed document was refused above, and would read as such here
            status = document_status(hypothesis_path) if campaign.document_is_draft else STATUS_FROZEN
            print(
                f"family {args.hypothesis_id} ({status} document) on "
                f"{len(config.symbols)} symbols, window {window_utc['start']} → {window_utc['end']} "
                f"({split}; reads_validation={campaign.reads_validation}), warm-up {warmup_bars} bars; "
                f"{len(base)} base trials ({sum(1 for r in base if r.status not in ('reused', 'adopted'))} new, "
                f"{sum(1 for r in base if r.status == 'adopted')} adopted), "
                f"{sum(1 for r in plan if r.stage == 'grid')} grid and {sum(1 for r in plan if r.stage == 'inverted')} "
                f"inverted trials conditional on survival; exchange step sizes "
                f"{'on' if campaign.exchange_step_sizes else 'off'} ({len(step_sizes)} symbols with a step); registry "
                f"count_all {registry.count_all()} (rule R1), {args.hypothesis_id} {registry.count(args.hypothesis_id)}"
                f" / ceiling {campaign.pre.trial_ceiling}"
            )
            if campaign.reads_validation and campaign.document_is_draft:
                print(
                    "note: the window reads the validation split and the document is a draft — the harness will refuse "
                    "every trial before registration (no validation read before the freeze)"
                )
            if args.dry_run:
                refusal = campaign.adoption_refusal()  # execute() refuses to start on it
                if refusal is not None:
                    print(f"note: {refusal}")
                for planned in plan:
                    print(
                        f"  {planned.trial_id}: {planned.strategy} {planned.cost_multiplier:g}x "
                        f"purpose={planned.purpose} params={planned.params} [{planned.stage}: {planned.status}]"
                    )
                return 0
            campaign.execute()
            written = campaign.write(out_dir)
            for key, path in written.items():
                print(f"{key}: {path}")
            print(f"registry count_all after the campaign: {registry.count_all()}")
    except (
        ExperimentError,
        ArtifactsError,
        DecompositionError,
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
