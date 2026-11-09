"""Run the kill experiments E0–E7 on the validation split (plan task E-21; plan section J)::

    uv run python scripts/experiments/run_e1_to_e7.py --reps 2000

Every run is registered in the trial registry before it starts (E-18) and reuses a completed
trial with the same deterministic id, so the script is restartable without spending trials.
Outputs under ``artifacts/experiments/``: ``E0.json`` … ``E7.json`` (one file per experiment,
both variants), ``gate_inputs_<variant>.json`` (consumed by ``scripts/acceptance_gate.py``),
``runs.json``, ``summary.md`` (the kill decisions), ``registry_export.json`` and a tear sheet per
1× run under ``tearsheets/``.

The 27-point plateau grid (E6) and the inverted-signal run (T10) are executed only for a
variant that passed E1–E5 (``--grid auto`` / ``--inverted auto``), because each grid point is
a registered trial; ``--grid never`` / ``--grid always`` override that. Exit code 0 when the
campaign completed (whatever the kill decisions), 2 when it was refused (budget, E0 failure,
missing data).

Since E-60 (2026-11-09) this campaign is refused: family H1 is decided (FAIL, ``docs/decisions/gate_c.md``;
``config/family_decisions.json``) and every run of the plan reads the validation split, so the harness would refuse
each new trial (``DecidedFamilyError``). The script says so before anything is loaded or planned, its dry run
included (exit 2, nothing on stdout). The recorded campaign stays readable: ``scripts/acceptance_gate.py`` on the
committed gate inputs registers nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.analytics.tearsheet import write_tearsheet  # noqa: E402
from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR, DEFAULT_WARMUP_BARS, HarnessError  # noqa: E402
from cts.backtest.splits import (  # noqa: E402
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_SPLITS_PATH,
    DecidedFamilyError,
    Splits,
    guard_decided_family,
)
from cts.config.loader import ConfigError, load_risk_limits  # noqa: E402
from cts.data.loader import DataIntegrityError, SilverStore  # noqa: E402
from cts.execution.sim import DEFAULT_EXECUTION_CONFIG_PATH, SimConfig  # noqa: E402
from cts.research.experiments import VARIANT_LABEL, Campaign, CampaignConfig, ExperimentError  # noqa: E402
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH  # noqa: E402
from cts.validation.registry import DEFAULT_REGISTRY_PATH, RegistryError, bootstrap_registry  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_e1_to_e7", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument("--hypothesis", type=Path, default=DEFAULT_HYPOTHESIS_PATH)
    p.add_argument("--splits", type=Path, default=DEFAULT_SPLITS_PATH)
    p.add_argument("--risk-config", type=Path, default=DEFAULT_RISK_CONFIG_PATH)
    p.add_argument("--execution-config", type=Path, default=DEFAULT_EXECUTION_CONFIG_PATH)
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--interval", default="1h")
    p.add_argument("--split", default="validation", choices=["validation"], help="experiments run on validation only")
    p.add_argument("--warmup-bars", type=int, default=DEFAULT_WARMUP_BARS)
    p.add_argument("--reps", type=int, default=2_000, help="bootstrap replications")
    p.add_argument("--seed", type=int, default=20261017)
    p.add_argument("--grid", choices=["auto", "never", "always"], default="auto")
    p.add_argument("--inverted", choices=["auto", "never", "always"], default="auto")
    p.add_argument("--no-tearsheets", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="print the planned runs and the budget, run nothing")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_dir = Path(args.artifacts_dir) / "experiments"
    config = CampaignConfig(
        data_dir=Path(args.data_dir),
        artifacts_dir=Path(args.artifacts_dir),
        registry_path=Path(args.registry),
        hypothesis_path=Path(args.hypothesis),
        symbol=args.symbol,
        interval=args.interval,
        split=args.split,
        warmup_bars=args.warmup_bars,
        reps=args.reps,
        seed=args.seed,
        run_grid=args.grid,
        run_inverted=args.inverted,
        log=lambda msg: print(msg, flush=True),
    )
    # the campaign's family is the configuration's (H1) and its window is the validation split (--split has no other
    # choice): under a decided family the harness refuses every new trial of the plan (E-60), so the campaign, its dry
    # run included, is refused here, before anything is loaded or planned
    try:
        guard_decided_family(config.hypothesis_id, config.hypothesis_path, reads_validation=True)
    except DecidedFamilyError as exc:
        print(f"refused: the campaign (every trial of its plan) {exc}", file=sys.stderr)
        return 2
    try:
        splits = Splits.load(args.splits)
        store = SilverStore(args.data_dir, splits=splits)
        risk_limits = load_risk_limits(args.risk_config)
        sim_config = SimConfig.from_yaml(args.execution_config)
    except (ConfigError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    try:
        with bootstrap_registry(args.registry, hypothesis_path=args.hypothesis) as registry:
            campaign = Campaign(config, store=store, registry=registry, risk_limits=risk_limits, sim_config=sim_config)
            plan = campaign.planned_requests()
            new = campaign.budget_check(plan)
            print(
                f"plan: {len(plan)} base runs ({new} new trials), up to {27 * 2} grid runs and 2 inverted runs "
                f"conditional on E1–E5; registry count {registry.count(config.hypothesis_id)} / ceiling "
                f"{campaign.pre.trial_ceiling}"
            )
            if args.dry_run:
                for req in plan:
                    print(
                        f"  {req.trial_id}: {req.strategy}/{req.variant} {req.cost_multiplier:g}x purpose={req.purpose}"
                    )
                return 0
            campaign.execute()
            written = campaign.write(out_dir)
            if not args.no_tearsheets:
                ts_dir = out_dir / "tearsheets"
                for label, analysis in sorted(campaign.analyses.items()):
                    if label.endswith("-1x") or label.startswith("inv-"):
                        title = label
                        for variant, short in VARIANT_LABEL.items():
                            if label.startswith(short.lower()):
                                title = f"{short} {variant} {label}"
                        write_tearsheet(analysis, ts_dir, title=title, stem=analysis.trial_id)
                print(f"tear sheets: {ts_dir}")
            for key, path in written.items():
                print(f"{key}: {path}")
            print(f"registry count after the campaign: {registry.count(config.hypothesis_id)}")
    except (ExperimentError, RegistryError, HarnessError, DataIntegrityError, DecidedFamilyError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
