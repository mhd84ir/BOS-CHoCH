"""Acceptance gate CLI (plan task E-20)::

    uv run python scripts/acceptance_gate.py --inputs artifacts/experiments/gate_inputs_leg_following.json \\
        --inputs artifacts/experiments/gate_inputs_bos_entry_choch_exit.json

Reads the frozen thresholds from docs/HYPOTHESIS.md §8.1 (refusing to run if they differ from
the gate's own constants), checks that every run directory under the artifacts has a registry
row (refusing on a mismatch), evaluates every variant's inputs, prints PASS / FAIL with every
failing or unevaluated criterion and writes ``artifacts/gate_report.json``.

A later family's document (``--hypothesis docs/HYPOTHESIS_H3.md --hypothesis-id H3``) is accepted only when it is at
least as demanding as H1 on every criterion and kill level (a looser document is refused, exit 2) and is evaluated
with its restatements (T4, T6, T8, T9) and its kill experiments (task E-46; ``cts/validation/gate.py``).

Exit codes: 0 Gate C PASS (at least one variant), 1 FAIL, 2 refused (threshold mismatch,
registry/artifact mismatch, unreadable inputs).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # allow `python scripts/acceptance_gate.py` without installation
    sys.path.insert(0, str(ROOT))

from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR  # noqa: E402
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH  # noqa: E402
from cts.validation.gate import (  # noqa: E402
    GateError,
    GateInputs,
    GateResult,
    evaluate_gate,
    gate_c_outcome,
    load_thresholds,
    require_consistency,
)
from cts.validation.hypothesis_doc import HypothesisDocumentError  # noqa: E402
from cts.validation.registry import DEFAULT_REGISTRY_PATH, RegistryError, TrialRegistry  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="acceptance_gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--inputs", action="append", type=Path, default=None, help="gate_inputs_<variant>.json (repeatable)")
    p.add_argument(
        "--experiments-dir",
        type=Path,
        default=DEFAULT_ARTIFACTS_DIR / "experiments",
        help="where gate_inputs_*.json are looked up when --inputs is not given",
    )
    p.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument("--hypothesis", type=Path, default=DEFAULT_HYPOTHESIS_PATH)
    p.add_argument("--hypothesis-id", default="H1")
    p.add_argument("--report", type=Path, default=None, help="default: <artifacts-dir>/gate_report.json")
    p.add_argument(
        "--skip-consistency", action="store_true", help="tests only: do not compare artifacts with the registry"
    )
    return p


def print_result(result: GateResult) -> None:
    verdict = "PASS" if result.passed else "FAIL"
    print(f"{result.variant}: {verdict} (trial {result.trial_id}, registry count {result.trial_count})")
    for c in result.criteria:
        if c.status == "pass":
            print(f"  {c.id} pass  {c.name}: {c.value} | threshold {c.threshold}")
    for c in result.criteria:
        if c.status != "pass":
            tail = f" ({c.detail})" if c.detail else ""
            print(f"  {c.id} {c.status.upper()}  {c.name}: {c.value} | threshold {c.threshold}{tail}")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        thresholds = load_thresholds(args.hypothesis, require_match=True)
    except (GateError, HypothesisDocumentError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    inputs_paths: list[Path] = list(args.inputs or [])
    if not inputs_paths:
        inputs_paths = sorted(Path(args.experiments_dir).glob("gate_inputs_*.json"))
    if not inputs_paths:
        print(f"refused: no gate inputs given and none found under {args.experiments_dir}", file=sys.stderr)
        return 2
    consistency = None
    if not args.skip_consistency:
        try:
            with TrialRegistry(args.registry) as registry:
                consistency = require_consistency(registry, args.artifacts_dir, args.hypothesis_id)
        except (GateError, RegistryError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
    results: list[GateResult] = []
    try:
        for path in inputs_paths:
            results.append(evaluate_gate(GateInputs.load(path), thresholds))
    except GateError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"family {thresholds.family}: {len(results)} variant(s); restatements {thresholds.restatements() or 'none'}")
    for r in results:
        print_result(r)
    outcome = gate_c_outcome(results)
    print(f"GATE C: {'PASS' if outcome else 'FAIL'}")
    report = args.report if args.report is not None else Path(args.artifacts_dir) / "gate_report.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "gate_c": "PASS" if outcome else "FAIL",
                "hypothesis": str(args.hypothesis),
                "hypothesis_id": args.hypothesis_id,
                "family": thresholds.family,
                "thresholds": thresholds.as_constants(),
                "restatements": thresholds.restatements(),
                "kill_levels": dict(thresholds.kill_levels),
                "consistency": None if consistency is None else consistency.to_dict(),
                "variants": [r.to_dict() for r in results],
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"report: {report}")
    return 0 if outcome else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
