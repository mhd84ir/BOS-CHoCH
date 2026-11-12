"""E-71: build ``docs/e71/run_manifest_holdout.json``, every run of ``docs/e71/holdout_shortlist.md``.

Run from the repository root::

    python docs/e71/build_run_manifest_holdout.py            # rewrite docs/e71/run_manifest_holdout.json
    python docs/e71/build_run_manifest_holdout.py --check    # exit 1 when the committed file differs

The holdout is 2023-02-01 → 2024-01-31 (``docs/E71_PROTOCOL.md`` section 12.1). Every run starts fresh on its first
day with its warm-up taken from the exploration window. Nothing here reads market data and nothing is chosen
here. The inputs are the two earlier manifests, whose entries are copied onto the holdout window with nothing else
changed, and the committed Phase-3 evidence, to which the selection rule of
``docs/e71/addendum_5_holdout_selection.md`` is applied (``cts.research.e71_holdout.shortlist``); each cell carries
its exploration difference and its failed lines, so that the reading can be held against them.

* **The cells** (at most three): the overlay runs of each cell at its primary value, at 1× and 2×, on the nine voting
  coins (or on the book), and their bases.
* **Described, not tested**: the six per-coin strategy-variants of Phase 1 on the nine voting coins under both
  envelopes at 1× and 2× (the bases of the cells are among them), and the books of ``DESCRIBED_BOOKS`` as they stand
  at 1× and 2×. The six coins of the stress set ended before the holdout and have no run.

The steps keep their names (``coin``, ``overlay``, ``portfolio``, ``overlay_book``) so that the evaluation reads a
holdout run as it reads its twin; the trial ids start ``e71-ho-`` and the window is ``wh``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_holdout import shortlist  # noqa: E402

OUT = ROOT / "docs" / "e71" / "run_manifest_holdout.json"
PHASE1 = ROOT / "docs" / "e71" / "run_manifest.json"
PHASE3 = ROOT / "docs" / "e71" / "run_manifest_phase3.json"
ACCEPTANCE = ROOT / "docs" / "e71" / "evidence" / "phase3" / "acceptance.json"

WINDOW = "wh"
START, END = "2023-02-01", "2024-01-31T23:59:59.999Z"
DESCRIBED_BOOKS = ("market_ew", "rank_carry_buffered", "rank_momentum")
VOTING_TIERS = ("large", "mid", "small")


def on_the_holdout(entry: dict[str, object], *, phase_prefix: str) -> dict[str, object]:
    """The entry of an earlier manifest on the holdout window: the same run in every other respect."""
    twin = dict(entry)
    old_id, old_window = str(entry["trial_id"]), str(entry["window"])
    if not old_id.startswith(phase_prefix) or f"-{old_window}-" not in old_id:
        raise SystemExit(f"{old_id}: not a trial id this builder can move to the holdout")
    twin["trial_id"] = "e71-ho-" + old_id[len(phase_prefix) :].replace(f"-{old_window}-", f"-{WINDOW}-")
    twin["window"], twin["start"], twin["end"] = WINDOW, START, END
    twin["purpose"] = "e71-holdout" if entry["costs"] == "1.0" else "e71-holdout-cost-sensitivity"
    twin["condition"] = None
    twin["reproduces"] = None
    return twin


def cells() -> list[dict[str, object]]:
    """The shortlist: addendum 5's rule on the committed Phase-3 evidence. The rule is applied only once every
    candidate has been evaluated with all the variants in V, the books included."""
    document = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    unread = [c for c in document["candidates"] if c["verdict"] == "incomplete"]
    if unread or document["variants_in_v"] != document["n_variants"]:
        raise SystemExit(
            f"{ACCEPTANCE.name}: {len(unread)} candidates are incomplete and V holds {document['variants_in_v']} of "
            f"{document['n_variants']} variants; the shortlist is fixed only on the complete table"
        )
    return shortlist(document["candidates"])


def build() -> dict[str, object]:
    phase1 = json.loads(PHASE1.read_text(encoding="utf-8"))["runs"]
    phase3 = json.loads(PHASE3.read_text(encoding="utf-8"))["runs"]
    shortlist = cells()
    coin_cells = {(c["overlay"], c["strategy"], c["variant"]) for c in shortlist if c["kind"] == "coin"}
    book_cells = {(c["overlay"], c["strategy"], c["variant"]) for c in shortlist if c["kind"] == "book"}
    books = set(DESCRIBED_BOOKS) | {str(strategy) for _, strategy, _ in book_cells}

    def label(entry: dict[str, object]) -> str:
        overlay = entry["overlay"]
        assert isinstance(overlay, dict)
        values = ",".join(str(v) for v in overlay["params"].values())
        return f"{overlay['name']}:{values}" if values else str(overlay["name"])

    def shortlisted(entry: dict[str, object], wanted: set[tuple[object, object, object]]) -> bool:
        return entry["role"] == "primary" and (label(entry), entry["strategy"], entry["variant"]) in wanted

    runs: list[dict[str, object]] = []
    # the per-coin runs: the signal-level ones first (the cells' bases are among them), then the overlays of the
    # cells, then the as-is description; the books last
    coins = [e for e in phase1 if e["step"] == "coin" and e["tier"] in VOTING_TIERS and e["strategy"] != "flat"]
    runs += [on_the_holdout(e, phase_prefix="e71-p1-") for e in coins if e["envelope"] == "sig"]
    runs += [
        on_the_holdout(e, phase_prefix="e71-p3-")
        for e in phase3
        if e["step"] == "overlay" and shortlisted(e, coin_cells)
    ]
    runs += [on_the_holdout(e, phase_prefix="e71-p1-") for e in coins if e["envelope"] == "asis"]
    runs += [
        on_the_holdout(e, phase_prefix="e71-p1-") for e in phase1 if e["step"] == "portfolio" and e["strategy"] in books
    ]
    runs += [
        on_the_holdout(e, phase_prefix="e71-p3-")
        for e in phase3
        if e["step"] == "overlay_book" and shortlisted(e, book_cells)
    ]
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
        "shortlist": "docs/e71/holdout_shortlist.md",
        "phase": 4,
        "window": {"name": WINDOW, "start": START, "end": END},
        "cells": shortlist,
        "described_books": list(DESCRIBED_BOOKS),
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
    built = json.loads(text)
    print(f"wrote {OUT}: {len(built['cells'])} cells, {built['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
