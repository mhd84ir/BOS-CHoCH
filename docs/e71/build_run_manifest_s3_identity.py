"""E-71: build ``docs/e71/run_manifest_s3_identity.json``, the identity check of the opt-in S3 rule.

Run from the repository root::

    python docs/e71/build_run_manifest_s3_identity.py            # rewrite docs/e71/run_manifest_s3_identity.json
    python docs/e71/build_run_manifest_s3_identity.py --check    # exit 1 when the committed file differs

``leverage_counts_same_close_orders`` (``docs/RISK_POLICY.md`` §2) changed ``cts/risk/engine.py``, and no committed
risk file sets the key. The claim to check on real bars is therefore that **nothing moved**: a run made from a
checkout at the commit of the rule is byte for byte the run made before it. The runs are entries of the Phase-1
manifest, each copied with nothing changed but its trial id (``e71-s3id-…``), its order and its step, and with the
trial id of its ``original``:

* the three identity references of ``docs/E71_PROTOCOL.md`` section 9.3 (step ``identity_reference``). Two of them
  repeat a committed row (``reproduces``), and the comparison holds the rerun against that row too: a recorded
  result still reproduces on the code that holds the rule;
* ``bos_choch/leg_following`` as the system stands on the nine voting coins, 1× (step ``identity``): the runs in
  which the leverage limit reduced orders (``docs/e71/evidence/tables.md`` section 14), so the lines the rule
  touches are the lines these runs execute.

Every window ends on 2023-01-31 or earlier: the holdout is not read again. The selection reads no result. Compared
with ``scripts/experiments/e71_rerun_compare.py --manifest docs/e71/run_manifest_s3_identity.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_s3_identity.json"
SOURCE = ROOT / "docs" / "e71" / "run_manifest.json"
VOTING_TIERS = ("large", "mid", "small")
PREFIX = "e71-s3id-"
Entry = dict[str, object]

#: (the step of the rerun, what is selected of the Phase-1 manifest): the docstring's list as data
SELECTION: tuple[tuple[str, Callable[[Entry], bool]], ...] = (
    ("identity_reference", lambda e: e["step"] == "reference"),
    (
        "identity",
        lambda e: (
            e["step"] == "coin"
            and e["envelope"] == "asis"
            and e["tier"] in VOTING_TIERS
            and e["window"] == "w2009"
            and e["costs"] == "1.0"
            and e["variant"] == "leg_following"
        ),
    ),
)


def build() -> dict[str, object]:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))["runs"]
    runs: list[Entry] = []
    for step, wanted in SELECTION:
        for entry in source:
            if wanted(entry):
                old = str(entry["trial_id"])
                if not old.startswith("e71-"):
                    raise SystemExit(f"{old}: not a trial id of E-71")
                runs.append({**entry, "trial_id": PREFIX + old[len("e71-") :], "original": old, "step": step})
    for order, run in enumerate(runs, start=1):
        run["order"] = order
    ids = [str(r["trial_id"]) for r in runs]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate trial ids in the manifest")
    counts: dict[str, int] = {}
    for run in runs:
        counts[str(run["step"])] = counts.get(str(run["step"]), 0) + 1
    return {
        "task": "E-71",
        "protocol": "docs/E71_PROTOCOL.md",
        "phase": 2,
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
    print(f"wrote {OUT}: {json.loads(text)['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
