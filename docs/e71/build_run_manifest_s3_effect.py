"""E-71: build ``docs/e71/run_manifest_s3_effect.json``, the runs of ``docs/e71/addendum_6_s3_effect.md``.

Run from the repository root::

    python docs/e71/build_run_manifest_s3_effect.py            # rewrite docs/e71/run_manifest_s3_effect.json
    python docs/e71/build_run_manifest_s3_effect.py --check    # exit 1 when the committed file differs

The measurement of the opt-in S3 rule (``leverage_counts_same_close_orders``, ``docs/RISK_POLICY.md`` §2): the two
``bos_choch`` variants on the nine voting coins, per-coin window, 1× costs, each run twice at the system's own
sizing (``config/execution/phase1.yaml``: 1,000 USD on 2,000 USD) under a risk file without a halt:

* ``off``: ``config/risk/e71_signal_level.yaml``, the leverage cap as it stands;
* ``on``: ``config/risk/e71_signal_level_same_close.yaml``, the same file plus the key.

Every entry is the Phase-1 signal-level entry of the same strategy and coin with nothing changed but its risk file,
its execution file, its labels and its trial id (``e71-s3fx-…``). It names that Phase-1 run as its ``uncapped``
reference (100,000 USD: the cap cannot bind), and an ``on`` entry names its ``off`` twin. The selection reads no
result.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_s3_effect.json"
SOURCE = ROOT / "docs" / "e71" / "run_manifest.json"
VOTING_TIERS = ("large", "mid", "small")
STEP = "s3_effect"
PURPOSE = "e71-s3-effect"
EXECUTION = "config/execution/phase1.yaml"
#: (the label in the trial id, the envelope label, the risk file); ``None`` keeps the Phase-1 entry's file
SIDES: tuple[tuple[str, str, str | None], ...] = (
    ("off", "s3off", None),
    ("on", "s3on", "config/risk/e71_signal_level_same_close.yaml"),
)
#: the rule's subject first, then the control (addendum 6, section 2)
VARIANTS = ("leg_following", "bos_entry_choch_exit")
Entry = dict[str, object]


def _selected(entry: Entry, variant: str) -> bool:
    return (
        entry["step"] == "coin"
        and entry["envelope"] == "sig"
        and entry["tier"] in VOTING_TIERS
        and entry["window"] == "w2009"
        and entry["costs"] == "1.0"
        and entry["strategy"] == "bos_choch"
        and entry["variant"] == variant
    )


def _trial_id(uncapped: str, side: str) -> str:
    head, tail = "e71-p1-coin-", "-sig-1x"
    if not (uncapped.startswith(head) and uncapped.endswith(tail)):
        raise SystemExit(f"{uncapped}: not a Phase-1 signal-level per-coin trial id")
    return f"e71-s3fx-{uncapped[len(head) : -len(tail)]}-{side}-1x"


def build() -> dict[str, object]:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))["runs"]
    runs: list[Entry] = []
    for variant in VARIANTS:
        for entry in source:
            if not _selected(entry, variant):
                continue
            uncapped = str(entry["trial_id"])
            for side, envelope, risk in SIDES:
                run: Entry = {
                    **entry,
                    "trial_id": _trial_id(uncapped, side),
                    "step": STEP,
                    "envelope": envelope,
                    "risk_config": entry["risk_config"] if risk is None else risk,
                    "execution_config": EXECUTION,
                    "purpose": PURPOSE,
                    "uncapped": uncapped,
                }
                if side == "on":
                    run["off"] = _trial_id(uncapped, "off")
                runs.append(run)
    for order, run in enumerate(runs, start=1):
        run["order"] = order
    ids = [str(r["trial_id"]) for r in runs]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate trial ids in the manifest")
    return {
        "task": "E-71",
        "protocol": "docs/e71/addendum_6_s3_effect.md",
        "phase": 2,
        "counts": {"total": len(runs), STEP: len(runs)},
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
