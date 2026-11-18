"""E-71: build ``docs/e71/run_manifest_s3_effect.json``, the runs of ``docs/e71/addendum_6_s3_effect.md``, and
``docs/e71/run_manifest_s3_effect_full_window.json``, the four runs its section 6 added after the first reading.

Run from the repository root::

    python docs/e71/build_run_manifest_s3_effect.py            # rewrite both manifests
    python docs/e71/build_run_manifest_s3_effect.py --check    # exit 1 when a committed file differs

The measurement of the opt-in S3 rule (``leverage_counts_same_close_orders``, ``docs/RISK_POLICY.md`` §2): the two
``bos_choch`` variants on the nine voting coins, per-coin window, 1× costs, each run twice at the system's own
sizing (``config/execution/phase1.yaml``: 1,000 USD on 2,000 USD) under a risk file without a halt:

* ``off``: ``config/risk/e71_signal_level.yaml``, the leverage cap as it stands;
* ``on``: ``config/risk/e71_signal_level_same_close.yaml``, the same file plus the key.

Every entry is the Phase-1 signal-level entry of the same strategy and coin with nothing changed but its risk file,
its execution file, its labels and its trial id (``e71-s3fx-…``). It names that Phase-1 run as its ``uncapped``
reference (100,000 USD: the cap cannot bind), and an ``on`` entry names its ``off`` twin. The selection reads no
result.

The second manifest is **post hoc** (addendum 6, section 6): ``bos_choch/leg_following`` on BTCUSDT and ETHUSDT from
2020-02-01, the Phase-1 full-window entries, off and on in the same way. It was written after the 36 runs had been
read, to see whether the seven months before the per-coin window carry the difference to H2's calibration record.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_s3_effect.json"
OUT_FULL_WINDOW = ROOT / "docs" / "e71" / "run_manifest_s3_effect_full_window.json"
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


def _selected(entry: Entry, variant: str, step: str, window: str) -> bool:
    return (
        entry["step"] == step
        and entry["envelope"] == "sig"
        and entry["tier"] in VOTING_TIERS
        and entry["window"] == window
        and entry["costs"] == "1.0"
        and entry["strategy"] == "bos_choch"
        and entry["variant"] == variant
    )


def _trial_id(uncapped: str, side: str) -> str:
    head, tail = "e71-p1-coin-", "-sig-1x"
    if not (uncapped.startswith(head) and uncapped.endswith(tail)):
        raise SystemExit(f"{uncapped}: not a Phase-1 signal-level per-coin trial id")
    return f"e71-s3fx-{uncapped[len(head) : -len(tail)]}-{side}-1x"


def build(
    *, variants: tuple[str, ...] = VARIANTS, step: str = "coin", window: str = "w2009", post_hoc: bool = False
) -> dict[str, object]:
    """The planned manifest by default: the Phase-1 per-coin entries of the nine voting coins."""
    source = json.loads(SOURCE.read_text(encoding="utf-8"))["runs"]
    runs: list[Entry] = []
    for variant in variants:
        for entry in source:
            if not _selected(entry, variant, step, window):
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
    document: dict[str, object] = {
        "task": "E-71",
        "protocol": "docs/e71/addendum_6_s3_effect.md",
        "phase": 2,
        "counts": {"total": len(runs), STEP: len(runs)},
        "runs": runs,
    }
    if post_hoc:
        document["post_hoc"] = "addendum 6, section 6: added after the planned runs had been read"
    return document


def build_full_window() -> dict[str, object]:
    """The post-hoc manifest: the subject on BTCUSDT and ETHUSDT from 2020-02-01 (Phase 1's full-window entries)."""
    return build(variants=VARIANTS[:1], step="coin_full_window", window="w2002", post_hoc=True)


def render() -> str:
    return json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def render_full_window() -> str:
    return json.dumps(build_full_window(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the committed files instead of writing them")
    args = parser.parse_args(argv)
    status = 0
    for path, text in ((OUT, render()), (OUT_FULL_WINDOW, render_full_window())):
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                print(f"{path} differs from what this script builds", file=sys.stderr)
                status = 1
            else:
                print(f"{path} is what this script builds")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path}: {json.loads(text)['counts']}")
    return status


if __name__ == "__main__":
    sys.exit(main())
