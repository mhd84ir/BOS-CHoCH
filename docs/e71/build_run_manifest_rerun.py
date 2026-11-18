"""E-71: build ``docs/e71/run_manifest_rerun.json``, the clean rerun of ``docs/E71_PROTOCOL.md`` section 12.

Run from the repository root::

    python docs/e71/build_run_manifest_rerun.py            # rewrite docs/e71/run_manifest_rerun.json
    python docs/e71/build_run_manifest_rerun.py --check    # exit 1 when the committed file differs

"Every key result" is fixed here as the runs the report's statements rest on, each copied from its manifest with
nothing changed but its trial id (``e71-rr-…``), its order and its step, and with the trial id of its ``original``:

* the three identity references of section 9.3 (step ``rerun_reference``), which the protocol runs "at the first
  E-71 SHA and again at the SHA of the report": two of them repeat a committed row (``reproduces``), and the
  comparison holds the rerun against that row too;
* Phase 1, per coin: the six strategy-variants on the nine voting coins, signal level, 1× (54), and
  ``bos_choch/leg_following`` as the system stands, 1× (9);
* Phase 3: ``vol_scaled`` at its primary value on both ``bos_choch`` variants, 1× (18);
* Phase 4: ``bos_choch/leg_following`` acted on four bars late (9);
* the books (step ``rerun_book``): ``market_ew`` and the two primaries as they stand, 1× (3), and the book brake at
  its primary value on ``rank_momentum``, 1× (1).

They are run from a fresh detached checkout at the final commit and compared with
``scripts/experiments/e71_rerun_compare.py``. The selection reads no result.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "e71" / "run_manifest_rerun.json"
MANIFESTS = {
    "p1": ROOT / "docs" / "e71" / "run_manifest.json",
    "p3": ROOT / "docs" / "e71" / "run_manifest_phase3.json",
    "p4": ROOT / "docs" / "e71" / "run_manifest_phase4.json",
}
VOTING_TIERS = ("large", "mid", "small")
BOOKS = ("market_ew", "rank_carry_buffered", "rank_momentum")
Entry = dict[str, object]


def _overlay(entry: Entry) -> tuple[str, dict[str, str]]:
    overlay = entry.get("overlay")
    if not isinstance(overlay, dict):
        return "", {}
    return str(overlay["name"]), {str(k): str(v) for k, v in overlay["params"].items()}


def _coin(entry: Entry) -> bool:
    return entry["tier"] in VOTING_TIERS and entry["window"] == "w2009" and entry["costs"] == "1.0"


def _bos(entry: Entry) -> bool:
    return entry["strategy"] == "bos_choch"


#: (manifest, the step of the rerun, what is selected): the docstring's list as data
SELECTION: tuple[tuple[str, str, Callable[[Entry], bool]], ...] = (
    ("p1", "rerun_reference", lambda e: e["step"] == "reference"),
    ("p1", "rerun", lambda e: e["step"] == "coin" and e["envelope"] == "sig" and _coin(e) and e["strategy"] != "flat"),
    (
        "p1",
        "rerun",
        lambda e: e["step"] == "coin" and e["envelope"] == "asis" and _coin(e) and e["variant"] == "leg_following",
    ),
    (
        "p3",
        "rerun",
        lambda e: (
            e["step"] == "overlay" and _coin(e) and _bos(e) and _overlay(e) == ("vol_scaled", {"sigma_target": "0.60"})
        ),
    ),
    (
        "p4",
        "rerun",
        lambda e: (
            e["step"] == "lag"
            and _coin(e)
            and e["variant"] == "leg_following"
            and _overlay(e) == ("lagged", {"bars": "4"})
        ),
    ),
    ("p1", "rerun_book", lambda e: e["step"] == "portfolio" and e["costs"] == "1.0" and e["strategy"] in BOOKS),
    (
        "p3",
        "rerun_book",
        lambda e: (
            e["step"] == "overlay_book"
            and e["costs"] == "1.0"
            and e["strategy"] == "rank_momentum"
            and e["role"] == "primary"
        ),
    ),
)


def build() -> dict[str, object]:
    loaded = {key: json.loads(path.read_text(encoding="utf-8"))["runs"] for key, path in MANIFESTS.items()}
    runs: list[Entry] = []
    for key, step, wanted in SELECTION:
        for entry in loaded[key]:
            if wanted(entry):
                old = str(entry["trial_id"])
                if not old.startswith("e71-"):
                    raise SystemExit(f"{old}: not a trial id of E-71")
                runs.append({**entry, "trial_id": "e71-rr-" + old[len("e71-") :], "original": old, "step": step})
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
        "phase": 4,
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
