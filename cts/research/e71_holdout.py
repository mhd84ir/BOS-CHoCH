"""E-71 Phase 4: the one reading of the holdout (``docs/E71_PROTOCOL.md`` section 12.1), from the artifacts::

    .venv/bin/python scripts/experiments/e71_holdout.py --artifacts-dir A --out docs/e71/evidence/holdout

It reads the launcher's log for the completed attempt of every entry of the holdout manifest
(``docs/e71/run_manifest_holdout.json``, committed with ``docs/e71/holdout_shortlist.md`` before the window is read),
pairs each overlay run of a shortlisted cell with its base run **on the holdout** and gives the cell one of the three
readings the protocol fixed before any run. The shortlist states how each is computed:

* **contradicted** — the 95 % interval of the paired Sharpe difference at 1× lies wholly below 0, or the overlay's
  risk is worse than the base's own: a deeper maximum drawdown or a worse worst calendar month, neither scaled by the
  exposure ratio;
* **consistent** — not contradicted, the difference at 1× is positive (the sign every shortlisted cell had in
  exploration) and line 4 of section 11.2 holds on the holdout;
* **uninformative** — anything else.

A per-coin cell is read on the pooled series of its nine coins, a book cell on the book's own equity returns, each
with the functions of the acceptance rule (:mod:`cts.research.e71_acceptance`, :mod:`cts.research.e71_book_rule`):
the interval is line 3's, the risk comparison line 4's. The paired difference is the only inferential statistic:
twelve months give a Sharpe ratio a standard error near 1, so **consistent means "not contradicted"** and nothing
more, and no reading changes a verdict of section 11.2. A cell whose runs are not all complete is listed as
``incomplete`` with what is missing, and gets no reading. It runs nothing: the cells are the manifest's, and the
manifest's are what :func:`shortlist` gives on the Phase-3 evidence, which is the selection rule of
``docs/e71/addendum_5_holdout_selection.md`` (written before any book overlay had run).

Written to ``--out``: ``holdout.json`` (every figure of every cell) and ``holdout.csv`` (one row each).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from cts.analytics.metrics import annualized_sharpe
from cts.research import e71_acceptance as acc
from cts.research import e71_book_rule as book
from cts.research.e71_launcher import (
    LOG_NAME,
    ROOT,
    Entry,
    LauncherError,
    attempts_by_entry,
    completed_run_dir,
    load_manifest,
    read_log,
)
from cts.research.e71_phase3 import BOOK_SET, BOOK_STEP, Phase3Error, build_book_pair, build_pairs
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED

HOLDOUT_MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest_holdout.json"
CONSISTENT: Final[str] = "consistent"
CONTRADICTED: Final[str] = "contradicted"
UNINFORMATIVE: Final[str] = "uninformative"
INCOMPLETE: Final[str] = "incomplete"
COIN: Final[str] = "coin"
BOOK: Final[str] = "book"
COSTS: Final[tuple[str, str]] = ("1.0", "2.0")
#: docs/E71_PROTOCOL.md section 12.1: at most three overlay × base cells
MAX_CELLS: Final[int] = 3


class HoldoutError(RuntimeError):
    """The manifest or the artifacts do not allow the reading."""


def base_id(entry: Entry) -> str:
    """The holdout run an overlay run of the holdout is compared with."""
    tag = entry.strategy if entry.variant == "default" else f"{entry.strategy}.{entry.variant}"
    if entry.step == BOOK_STEP:
        return f"e71-ho-port-{tag}-{BOOK_SET}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"
    symbol = Path(str(entry.symbols_file)).stem
    return f"e71-ho-coin-{tag}-{symbol}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"


def _number(mapping: Mapping[str, object], key: str) -> float:
    value = mapping[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HoldoutError(f"{key!r} is not a number: {value!r}")
    return float(value)


def _month(risk: Mapping[str, object], key: str) -> float:
    month = risk[key]
    if not isinstance(month, Mapping):
        raise HoldoutError(f"{key!r} is not a period: {month!r}")
    return _number(month, "value")


def worse_than_the_base(risk: Mapping[str, object]) -> bool:
    """The overlay's risk against the base's own, unscaled: a deeper drawdown or a worse worst month."""
    deeper = _number(risk, "overlay_drawdown") > _number(risk, "base_drawdown")
    return deeper or _month(risk, "overlay_worst_month") < _month(risk, "base_worst_month")


def reading(size: Mapping[str, object], risk: Mapping[str, object]) -> str:
    """One of the three readings of section 12.1, from line 3's interval and line 4's comparison on the holdout.
    Contradicted is decided first: a cell that is both is contradicted."""
    if _number(size, "upper_1x") < 0.0 or worse_than_the_base(risk):
        return CONTRADICTED
    if _number(size, "difference_1x") > 0.0 and risk["passed"] is True:
        return CONSISTENT
    return UNINFORMATIVE


def read_coin_cell(
    pairs_1x: Sequence[acc.CoinPair],
    pairs_2x: Sequence[acc.CoinPair] | None,
    *,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
) -> dict[str, object]:
    """A per-coin cell on the pooled series of its coins."""
    pooled = acc.pool(pairs_1x)
    size = acc.line_3_size(pooled, None if not pairs_2x else acc.pool(pairs_2x), reps=reps, seed=seed)
    risk = acc.line_4_risk(pairs_1x, pooled)
    return {
        "coins": [p.symbol for p in pairs_1x],
        "bars": int(pooled.close_times.shape[0]),
        "sharpe_base": annualized_sharpe(pooled.base_series),
        "sharpe_overlay": annualized_sharpe(pooled.overlay_series),
        "size": size,
        "risk": risk,
        "worse_than_the_base": worse_than_the_base(risk),
        "per_coin": acc.line_1_breadth(pairs_1x)["per_coin"],
        "turnover": acc.line_8_turnover(pairs_1x),
        "reading": reading(size, risk),
    }


def read_book_cell(
    pair_1x: book.BookPair, pair_2x: book.BookPair | None, *, reps: int = DEFAULT_REPS, seed: int = DEFAULT_SEED
) -> dict[str, object]:
    """A book cell on the book's own equity returns."""
    size = book.line_3_size(pair_1x, pair_2x, reps=reps, seed=seed)
    risk = book.line_4_risk(pair_1x)
    return {
        "bars": int(pair_1x.close_times.shape[0]),
        "sharpe_base": annualized_sharpe(pair_1x.base.returns),
        "sharpe_overlay": annualized_sharpe(pair_1x.overlay.returns),
        "size": size,
        "risk": risk,
        "worse_than_the_base": worse_than_the_base(risk),
        "turnover": book.line_8_turnover(pair_1x),
        "reading": reading(size, risk),
    }


def eligible(candidate: Mapping[str, Any]) -> bool:
    """Addendum 5: a candidate of Phase 3 may be shortlisted when the rule was evaluated for it, its Sharpe
    difference is positive at 1× and at 2×, it holds line 2 (years) and, per coin, line 1 (breadth)."""
    if candidate.get("verdict") not in (acc.PASS, acc.FAIL):
        return False
    lines = candidate["lines"]
    size = lines["3_size"]
    at_2x = size["difference_2x"]
    if not (float(size["difference_1x"]) > 0.0 and at_2x is not None and float(at_2x) > 0.0):
        return False
    breadth = lines.get("1_breadth")
    return bool(lines["2_years"]["passed"]) and (breadth is None or bool(breadth["passed"]))


def shortlist(candidates: Sequence[Mapping[str, Any]], *, max_cells: int = MAX_CELLS) -> list[dict[str, object]]:
    """Addendum 5: the eligible candidates in order — the fewest failed lines first (a candidate that passes has
    none), then the larger Sharpe ratio of the difference series — and the first ``max_cells`` of them, each with
    what exploration said of it."""
    ordered = sorted(
        (c for c in candidates if eligible(c)),
        key=lambda c: (
            len(c["failed_lines"]),
            -float(c["sharpe_of_the_difference_series"]),
            str(c["kind"]),
            str(c["overlay"]),
            str(c["strategy"]),
            str(c["variant"]),
        ),
    )
    return [
        {
            "kind": c["kind"],
            "overlay": c["primary"],
            "strategy": c["strategy"],
            "variant": c["variant"],
            "exploration_difference": c["pooled_sharpe_difference"],
            "exploration_verdict": c["verdict"],
            "exploration_failed_lines": list(c["failed_lines"]),
            "exploration_sharpe_of_the_difference": c["sharpe_of_the_difference_series"],
        }
        for c in ordered[:max_cells]
    ]


def load_cells(path: Path) -> list[dict[str, object]]:
    """The shortlisted cells of the holdout manifest: ``kind``, ``overlay`` (its label), ``strategy``, ``variant``
    and the exploration difference each had, which must be positive (a cell with nothing to confirm is not one)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    cells = raw.get("cells") if isinstance(raw, dict) else None
    if not isinstance(cells, list):
        raise HoldoutError(f"{path}: expected a 'cells' list")
    out: list[dict[str, object]] = []
    for cell in cells:
        if not isinstance(cell, dict) or cell.get("kind") not in (COIN, BOOK):
            raise HoldoutError(f"{path}: a cell needs a kind, {COIN!r} or {BOOK!r}: {cell!r}")
        for key in ("overlay", "strategy", "variant"):
            if not isinstance(cell.get(key), str) or not cell[key]:
                raise HoldoutError(f"{path}: a cell needs {key!r}: {cell!r}")
        if _number(cell, "exploration_difference") <= 0.0:
            raise HoldoutError(f"{path}: the cell {cell['overlay']} on {cell['strategy']} had no positive difference")
        out.append(dict(cell))
    return out


def analyse(
    entries: Sequence[Entry],
    cells: Sequence[Mapping[str, object]],
    *,
    artifacts_dir: Path,
    out_dir: Path,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    say: Callable[[str], None] = print,
) -> dict[str, object]:
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    known = {e.trial_id for e in entries}

    def run_dir(trial_id: str) -> Path | None:
        if trial_id not in known:
            raise HoldoutError(f"{trial_id} is not in the holdout manifest")
        return completed_run_dir(trial_id, attempts, artifacts_dir)

    rows: list[dict[str, object]] = []
    for cell in cells:
        kind, label = str(cell["kind"]), str(cell["overlay"])
        members = {
            costs: [
                e
                for e in entries
                if e.overlay_label == label
                and (e.strategy, e.variant) == (cell["strategy"], cell["variant"])
                and e.costs == costs
                and (e.step == BOOK_STEP) == (kind == BOOK)
            ]
            for costs in COSTS
        }
        row: dict[str, object] = dict(cell)
        if not members["1.0"]:
            raise HoldoutError(f"the cell {label} on {cell['strategy']}/{cell['variant']} has no run in the manifest")
        missing: list[str] = []
        if kind == COIN:
            found = {}
            for costs in COSTS:
                found[costs], lacking = build_pairs(members[costs], run_dir, base_of=base_id)
                missing += lacking
            if not missing:
                row.update(read_coin_cell(found["1.0"], found["2.0"] or None, reps=reps, seed=seed))
        else:
            pairs: dict[str, book.BookPair | None] = {}
            for costs in COSTS:
                pairs[costs] = None
                for entry in members[costs][:1]:
                    pairs[costs], lacking = build_book_pair(entry, run_dir, keep_attribution=False, base_of=base_id)
                    missing += lacking
            first = pairs["1.0"]
            if not missing and first is not None:
                row.update(read_book_cell(first, pairs["2.0"], reps=reps, seed=seed))
        if missing:
            row.update({"reading": INCOMPLETE, "missing_runs": sorted(missing)})
        rows.append(row)
        say(f"{label} on {cell['strategy']}/{cell['variant']}: {row['reading']}")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "holdout.json").write_text(
        json.dumps({"cells": rows}, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    columns = (
        "kind",
        "overlay",
        "strategy",
        "variant",
        "reading",
        "exploration_difference",
        "difference_1x",
        "lower_1x",
        "upper_1x",
        "difference_2x",
        "sharpe_base",
        "sharpe_overlay",
        "k",
        "base_drawdown",
        "overlay_drawdown",
        "matched_drawdown",
        "risk_line_holds",
        "worse_than_the_base",
    )
    with (out_dir / "holdout.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            for block in ("size", "risk"):
                inner = row.get(block)
                if isinstance(inner, Mapping):
                    flat.update({k: v for k, v in inner.items() if k in columns})
                    if block == "risk":
                        flat["risk_line_holds"] = inner["passed"]
            writer.writerow({k: flat.get(k, "") for k in columns})
    readings: dict[str, int] = {}
    for row in rows:
        readings[str(row["reading"])] = readings.get(str(row["reading"]), 0) + 1
    return {"cells": len(rows), "readings": readings}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_holdout", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=HOLDOUT_MANIFEST, help="the holdout manifest")
    p.add_argument("--artifacts-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--reps", type=int, default=DEFAULT_REPS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = analyse(
            load_manifest(args.manifest),
            load_cells(args.manifest),
            artifacts_dir=args.artifacts_dir.resolve(),
            out_dir=args.out,
            reps=args.reps,
            seed=args.seed,
        )
    except (HoldoutError, Phase3Error, LauncherError, acc.AcceptanceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
