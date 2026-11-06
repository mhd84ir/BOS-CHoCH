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

The family is ``--hypothesis-id``'s (``cts/validation/families.py``): ``--hypothesis`` defaults to its governing
document (``H1`` → ``docs/HYPOTHESIS.md``, ``H4`` → ``docs/HYPOTHESIS_H4.md``) and a document of another family is
refused; ``--experiments-dir`` defaults to where the family's campaign writes (``<artifacts-dir>/experiments`` for H1,
``<artifacts-dir>/experiments_<family>`` for a portfolio family); a gate-inputs file of another family
(``notes.hypothesis_id``) or of a variant the document does not name (§8.1 ``<family>.strategies``) is refused; and the
default report ``<artifacts-dir>/gate_report.json``, shared by every family, is not overwritten when it records
another ``hypothesis_id`` (an explicit ``--report`` always writes).

Exit codes: 0 Gate C PASS (at least one variant), 1 FAIL, 2 refused (threshold mismatch, document or inputs of
another family, registry/artifact mismatch, unreadable inputs, another family's report at the default path).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # allow `python scripts/acceptance_gate.py` without installation
    sys.path.insert(0, str(ROOT))

from cts.backtest.harness import DEFAULT_ARTIFACTS_DIR  # noqa: E402
from cts.validation.families import H1, family_of, governing_paths  # noqa: E402
from cts.validation.gate import (  # noqa: E402
    GateError,
    GateInputs,
    GateResult,
    evaluate_gate,
    gate_c_outcome,
    load_thresholds,
    require_consistency,
)
from cts.validation.hypothesis_doc import HypothesisDocumentError, Preregistered, load_preregistered  # noqa: E402
from cts.validation.registry import DEFAULT_REGISTRY_PATH, RegistryError, TrialRegistry  # noqa: E402

#: the hypothesis id of a report written before the report recorded one (E-20 to E-46): the E-20 gate required the
#: document's thresholds to equal its H1 constants, so such a report is H1's (docs/decisions/gate_c_evidence/)
REPORT_WITHOUT_HYPOTHESIS_ID: Final[str] = H1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="acceptance_gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--inputs", action="append", type=Path, default=None, help="gate_inputs_<variant>.json (repeatable)")
    p.add_argument(
        "--experiments-dir",
        type=Path,
        default=None,
        help="where gate_inputs_*.json are looked up when --inputs is not given; default: the family's campaign "
        "output, <artifacts-dir>/experiments (H1) or <artifacts-dir>/experiments_<family> (H3, H4)",
    )
    p.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.add_argument(
        "--hypothesis", type=Path, default=None, help="default: the governing document of --hypothesis-id's family"
    )
    p.add_argument("--hypothesis-id", default="H1")
    p.add_argument(
        "--report",
        type=Path,
        default=None,
        help="default: <artifacts-dir>/gate_report.json, not overwritten when it records another hypothesis id",
    )
    p.add_argument(
        "--skip-consistency", action="store_true", help="tests only: do not compare artifacts with the registry"
    )
    return p


def governing_document(hypothesis: Path | None, hypothesis_id: str) -> tuple[str, Path, Preregistered]:
    """The family of ``hypothesis_id``, its document (``hypothesis`` or the family's governing one) and its §8.1 block.

    Refused (:class:`GateError`) when the id names no family or the document is another family's: a family's inputs
    are evaluated under its own document only (an H4 run with H1's thresholds, or the reverse, is no gate of either).
    """
    try:
        family = family_of(hypothesis_id)
    except ValueError as exc:
        raise GateError(str(exc)) from exc
    path = hypothesis if hypothesis is not None else governing_paths(hypothesis_id).document
    pre = load_preregistered(path)
    if pre.hypothesis_family != family:
        raise GateError(
            f"{path} governs family {pre.hypothesis_family}, not --hypothesis-id {hypothesis_id!r} (family {family}); "
            "pass the family's own document and id"
        )
    return family, path, pre


def default_experiments_dir(artifacts_dir: Path, family: str) -> Path:
    """Where the family's campaign writes its gate inputs: ``<artifacts-dir>/experiments`` for H1
    (``scripts/experiments/run_e1_to_e7.py``), ``<artifacts-dir>/experiments_<family>`` for a portfolio family
    (``scripts/experiments/run_h3_campaign.py``; :attr:`cts.research.campaign_h3.FamilySpec.output_dir_name`)."""
    return artifacts_dir / ("experiments" if family == H1 else f"experiments_{family.lower()}")


def family_variants(pre: Preregistered) -> frozenset[str] | None:
    """The variants the document's §8.1 ``<family>.strategies`` names (H3: ``rank_carry``, ``rank_carry_buffered``;
    H4: ``rank_momentum``), or ``None`` for a document without that list: H1's names its two variants in prose only
    (§1.1, §1.2), so H1's inputs are checked by ``notes.hypothesis_id`` alone."""
    strategies = pre.family_block.get("strategies")
    if not isinstance(strategies, Mapping):
        return None
    return frozenset(str(v) for v in strategies.values())


def check_inputs_family(path: Path, inputs: GateInputs, family: str, variants: frozenset[str] | None) -> None:
    """Refuse (:class:`GateError`) the inputs of another family (``notes.hypothesis_id``, when recorded) or of a
    variant the family's document does not name (another family's campaign, a stale file of a dropped variant)."""
    if isinstance(inputs.notes, Mapping) and "hypothesis_id" in inputs.notes:
        recorded = inputs.notes["hypothesis_id"]
        try:
            recorded_family = family_of(recorded) if isinstance(recorded, str) else None
        except ValueError:
            recorded_family = None
        if recorded_family != family:
            raise GateError(
                f"{path}: notes.hypothesis_id {recorded!r} is not of family {family}; the gate refuses another "
                "family's inputs"
            )
    if variants is not None and inputs.variant not in variants:
        raise GateError(
            f"{path}: variant {inputs.variant!r} is not one of family {family}'s variants {sorted(variants)} "
            f"(§8.1 {family.lower()}.strategies); the gate refuses another family's or a dropped variant's inputs"
        )


def check_default_report(report: Path, hypothesis_id: str) -> None:
    """Refuse (:class:`GateError`) to overwrite the default report when it records another hypothesis id.

    ``<artifacts-dir>/gate_report.json`` is shared by every family; a report without ``hypothesis_id`` is H1's
    (:data:`REPORT_WITHOUT_HYPOTHESIS_ID`), and a file that is not a readable report is not overwritten either.
    """
    if not report.exists():
        return
    hint = "pass --report to write this gate's report to another file (nothing was overwritten)"
    try:
        recorded = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GateError(f"{report} exists and is not a readable gate report ({exc}); {hint}") from exc
    if not isinstance(recorded, Mapping):
        raise GateError(f"{report} exists and is not a gate report (not a JSON object); {hint}")
    recorded_id = recorded.get("hypothesis_id", REPORT_WITHOUT_HYPOTHESIS_ID)
    if recorded_id != hypothesis_id:
        raise GateError(
            f"{report} records hypothesis_id {recorded_id!r}, not {hypothesis_id!r}: the default report path is "
            f"shared by every family; {hint}"
        )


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
    report = args.report if args.report is not None else Path(args.artifacts_dir) / "gate_report.json"
    try:
        family, hypothesis, pre = governing_document(args.hypothesis, args.hypothesis_id)
        thresholds = load_thresholds(hypothesis, require_match=True)
        if args.report is None:
            check_default_report(report, args.hypothesis_id)
    except (GateError, HypothesisDocumentError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    variants = family_variants(pre)
    experiments_dir = (
        args.experiments_dir
        if args.experiments_dir is not None
        else default_experiments_dir(Path(args.artifacts_dir), family)
    )
    inputs_paths: list[Path] = list(args.inputs or [])
    if not inputs_paths:
        inputs_paths = sorted(Path(experiments_dir).glob("gate_inputs_*.json"))
    if not inputs_paths:
        print(f"refused: no gate inputs given and none found under {experiments_dir}", file=sys.stderr)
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
            inputs = GateInputs.load(path)
            check_inputs_family(path, inputs, family, variants)
            results.append(evaluate_gate(inputs, thresholds))
    except GateError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"family {thresholds.family}: {len(results)} variant(s); restatements {thresholds.restatements() or 'none'}")
    for r in results:
        print_result(r)
    outcome = gate_c_outcome(results)
    print(f"GATE C: {'PASS' if outcome else 'FAIL'}")
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "gate_c": "PASS" if outcome else "FAIL",
                "hypothesis": str(hypothesis),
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
