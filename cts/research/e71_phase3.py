"""E-71 Phase 3: the acceptance rule of section 11.2 applied to every per-coin overlay, from the artifacts::

    .venv/bin/python scripts/experiments/e71_phase3.py --artifacts-dir A --out docs/e71/evidence/phase3

It reads the launcher's log for the completed attempt of every entry of the Phase-1 and the Phase-3 manifests, pairs
each overlay run with its base (the Phase-1 signal-level run of the same strategy, coin, window and cost multiplier:
the manifest test pins that every overlay run has one) and applies :func:`cts.research.e71_acceptance.evaluate_overlay`.
It runs nothing and chooses nothing: the candidates, their values and the count N are the addendum's.

* A **variant** is an overlay on a base at one parameter value: 37 per coin, 9 for the books, **N = 46**.
* **V** of line 9 is the variance of the variants' Sharpe ratios, each the annualised Sharpe ratio of its pooled
  difference series at 1×. It is computed from the variants whose runs are complete; the output says how many that
  is, and a verdict reached with fewer than all 46 says so (``variants_in_v``).
* The rule is evaluated for each **primary** value; the neighbours enter line 6 and are reported with their own
  pooled differences. A candidate whose runs are not all complete is listed as ``incomplete`` with what is missing,
  and gets no verdict.

* The **book candidate** (``book_brake`` on three books) is read by the same lines on each book's own series
  (section 11.2, last paragraph; :mod:`cts.research.e71_book_rule`): its base is the Phase-1 run of the same book,
  window, envelope and costs, its nine variants count in V with the others, and in the table its "pooled" columns
  hold the book's own Sharpe ratios.

Written to ``--out``: ``acceptance.json`` (every line of every candidate) and ``acceptance.csv`` (one row each,
``kind`` telling a per-coin candidate from a book).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.research import e71_acceptance as acc
from cts.research import e71_book_rule as book
from cts.research.e71_launcher import (
    DEFAULT_MANIFEST,
    LOG_NAME,
    ROOT,
    Entry,
    attempts_by_entry,
    completed_run_dir,
    load_manifest,
    read_log,
)
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED

PHASE3_MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest_phase3.json"
#: N of line 9: every variant of docs/e71/addendum_1_phase3_candidates.md section 4
N_VARIANTS: Final[int] = 46
PRIMARY: Final[str] = "primary"
NEIGHBOUR: Final[str] = "neighbour"
BOOK_STEP: Final[str] = "overlay_book"
#: the symbol set of the books in the trial ids of both manifests
BOOK_SET: Final[str] = "u237"

#: a candidate: (overlay, base strategy, base variant); a variant adds the parameter value's label
Candidate = tuple[str, str, str]


class Phase3Error(RuntimeError):
    """The manifests or the artifacts do not allow the analysis."""


def base_id(entry: Entry) -> str:
    """The Phase-1 trial an overlay run is compared with."""
    tag = entry.strategy if entry.variant == "default" else f"{entry.strategy}.{entry.variant}"
    if entry.step == BOOK_STEP:
        return f"e71-p1-port-{tag}-{BOOK_SET}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"
    symbol = Path(str(entry.symbols_file)).stem
    return f"e71-p1-coin-{tag}-{symbol}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"


def _unit(run: RunArtifacts) -> float:
    params = run.config.get("params")
    unit = params.get("unit_notional_usd") if isinstance(params, dict) else None
    if unit is None:
        raise Phase3Error(f"{run.trial_id}: no unit_notional_usd in its params")
    return float(str(unit))


def build_pairs(
    entries: Sequence[Entry], run_dir: Callable[[str], Path | None], *, base_of: Callable[[Entry], str] = base_id
) -> tuple[list[acc.CoinPair], list[str]]:
    """The pairs of the given overlay entries (one coin each) and the trial ids whose runs are not complete.
    ``base_of`` names the run an overlay run is compared with (the Phase-1 run unless another manifest says so)."""
    pairs: list[acc.CoinPair] = []
    missing: list[str] = []
    for entry in entries:
        overlay_dir, base_dir = run_dir(entry.trial_id), run_dir(base_of(entry))
        if overlay_dir is None or base_dir is None:
            missing.extend(t for t, d in ((entry.trial_id, overlay_dir), (base_of(entry), base_dir)) if d is None)
            continue
        symbol = Path(str(entry.symbols_file)).stem
        base, overlay = RunArtifacts.load(base_dir, lazy=True), RunArtifacts.load(overlay_dir, lazy=True)
        pairs.append(acc.pair_from_runs(symbol, base, overlay, _unit(base)))
        base.release()
        overlay.release()
    return pairs, missing


def build_book_pair(
    entry: Entry,
    run_dir: Callable[[str], Path | None],
    *,
    keep_attribution: bool,
    base_of: Callable[[Entry], str] = base_id,
) -> tuple[book.BookPair | None, list[str]]:
    """The pair of one book overlay run and its base (the Phase-1 run unless ``base_of`` names another), or the
    trial ids whose runs are not complete."""
    overlay_dir, base_dir = run_dir(entry.trial_id), run_dir(base_of(entry))
    if overlay_dir is None or base_dir is None:
        return None, [t for t, d in ((entry.trial_id, overlay_dir), (base_of(entry), base_dir)) if d is None]
    sides: list[book.BookSide] = []
    for path in (base_dir, overlay_dir):
        run = RunArtifacts.load(path, lazy=True)
        sides.append(book.book_side(run, keep_attribution=keep_attribution))
        run.release()
    return book.BookPair(sides[0], sides[1]), []


def analyse(
    phase1: Sequence[Entry],
    phase3: Sequence[Entry],
    *,
    artifacts_dir: Path,
    out_dir: Path,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    say: Callable[[str], None] = print,
) -> dict[str, object]:
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    known = {e.trial_id for e in phase1} | {e.trial_id for e in phase3}

    def run_dir(trial_id: str) -> Path | None:
        if trial_id not in known:
            raise Phase3Error(f"{trial_id} is in neither manifest")
        return completed_run_dir(trial_id, attempts, artifacts_dir)

    coin_entries = [e for e in phase3 if e.step == "overlay"]
    # (candidate, value label, costs) → the entries of the nine coins
    cells: dict[tuple[Candidate, str, str], list[Entry]] = {}
    roles: dict[tuple[Candidate, str], str] = {}
    for e in coin_entries:
        candidate = (str(e.overlay_name), e.strategy, e.variant)
        cells.setdefault((candidate, e.overlay_label, e.costs), []).append(e)
        roles[candidate, e.overlay_label] = e.role
    pairs: dict[tuple[Candidate, str, str], list[acc.CoinPair]] = {}
    missing: dict[tuple[Candidate, str, str], list[str]] = {}
    for key, members in sorted(cells.items()):
        pairs[key], missing[key] = build_pairs(members, run_dir)
        say(f"paired {key[0][0]} {key[1]} on {key[0][1]}/{key[0][2]} at {key[2]}x: {len(pairs[key])} coins")
    # V of line 9: the Sharpe ratio of every complete variant's pooled difference series at 1x
    sharpes: dict[tuple[Candidate, str], float] = {}
    for (candidate, label, costs), found in pairs.items():
        if costs == "1.0" and found and not missing[candidate, label, costs]:
            sharpes[candidate, label] = annualized_sharpe(acc.difference_series(acc.pool(found)))
    # the book candidate: one run per value and cost; read without the attribution first, for V
    book_cells: dict[tuple[Candidate, str, str], Entry] = {}
    book_roles: dict[tuple[Candidate, str], str] = {}
    for e in phase3:
        if e.step == BOOK_STEP:
            candidate = (str(e.overlay_name), e.strategy, e.variant)
            book_cells[candidate, e.overlay_label, e.costs] = e
            book_roles[candidate, e.overlay_label] = e.role
    books: dict[tuple[Candidate, str, str], book.BookPair] = {}
    for key, entry in sorted(book_cells.items()):
        found_book, missing[key] = build_book_pair(entry, run_dir, keep_attribution=False)
        state = "no pair" if found_book is None else "a pair"
        say(f"paired {key[0][0]} {key[1]} on the book {key[0][1]} at {key[2]}x: {state}")
        if found_book is not None:
            books[key] = found_book
            if key[2] == "1.0":
                sharpes[key[0], key[1]] = annualized_sharpe(book.difference_series(found_book))
    variance = acc.variance_of_variant_sharpes(list(sharpes.values())) if len(sharpes) >= 2 else None
    results: list[dict[str, object]] = []
    book_rows: list[dict[str, object]] = []  # listed after the per-coin candidates
    row: dict[str, object]
    for candidate in sorted({c for c, _ in book_roles}):
        labels = sorted(label for c, label in book_roles if c == candidate)
        primary = next(label for label in labels if book_roles[candidate, label] == PRIMARY)
        neighbours = [label for label in labels if book_roles[candidate, label] == NEIGHBOUR]
        needed = [
            (candidate, primary, "1.0"),
            (candidate, primary, "2.0"),
            *((candidate, n, "1.0") for n in neighbours),
        ]
        lacking = sorted(t for key in needed for t in missing.get(key, ["<no entry>"]))
        row = {
            "kind": "book",
            "overlay": candidate[0],
            "strategy": candidate[1],
            "variant": candidate[2],
            "primary": primary,
            "neighbours": neighbours,
            "variants_in_v": len(sharpes),
            "n_variants": N_VARIANTS,
        }
        if lacking or variance is None:
            row.update({"verdict": "incomplete", "missing_runs": lacking})
        else:
            # line 7 reads the per-symbol attribution of the primary value at 1x: that pair is read again with it
            full, _ = build_book_pair(book_cells[candidate, primary, "1.0"], run_dir, keep_attribution=True)
            assert full is not None
            row.update(
                book.evaluate_book_overlay(
                    full,
                    books[candidate, primary, "2.0"],
                    {n: books[candidate, n, "1.0"] for n in neighbours} if neighbours else None,
                    n_variants=N_VARIANTS,
                    var_sharpes_period=variance,
                    reps=reps,
                    seed=seed,
                )
            )
            row["neighbour_differences"] = {n: books[candidate, n, "1.0"].difference for n in neighbours}
            # the table's columns: for a book the "pooled" series is the book's own
            for column in ("base", "overlay", "difference"):
                row[f"pooled_sharpe_{column}"] = row.get(f"sharpe_{column}")
        book_rows.append(row)
        say(f"{candidate[0]} on the book {candidate[1]}: {row['verdict']}")
    for candidate in sorted({c for c, _ in roles}):
        labels = sorted(label for c, label in roles if c == candidate)
        primary = next(label for label in labels if roles[candidate, label] == PRIMARY)
        neighbours = [label for label in labels if roles[candidate, label] == NEIGHBOUR]
        needed = [
            (candidate, primary, "1.0"),
            (candidate, primary, "2.0"),
            *((candidate, n, "1.0") for n in neighbours),
        ]
        lacking = sorted(t for key in needed for t in missing.get(key, ["<no entry>"]))
        row = {
            "kind": "coin",
            "overlay": candidate[0],
            "strategy": candidate[1],
            "variant": candidate[2],
            "primary": primary,
            "neighbours": neighbours,
            "variants_in_v": len(sharpes),
            "n_variants": N_VARIANTS,
        }
        if lacking or variance is None:
            row.update({"verdict": "incomplete", "missing_runs": lacking})
        else:
            row.update(
                acc.evaluate_overlay(
                    pairs[candidate, primary, "1.0"],
                    pairs[candidate, primary, "2.0"],
                    {n: pairs[candidate, n, "1.0"] for n in neighbours} if neighbours else None,
                    n_variants=N_VARIANTS,
                    var_sharpes_period=variance,
                    reps=reps,
                    seed=seed,
                )
            )
            row["neighbour_differences"] = {
                n: acc.sharpe_difference(
                    acc.pool(pairs[candidate, n, "1.0"]).overlay_series,
                    acc.pool(pairs[candidate, n, "1.0"]).base_series,
                )
                for n in neighbours
            }
        results.append(row)
        say(f"{candidate[0]} on {candidate[1]}/{candidate[2]}: {row['verdict']}")
    results.extend(book_rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    document = {
        "n_variants": N_VARIANTS,
        "variants_in_v": len(sharpes),
        "variance_of_variant_sharpes_period": variance,
        "variant_sharpes": {f"{label} on {c[1]}/{c[2]}": s for (c, label), s in sorted(sharpes.items())},
        "candidates": results,
    }
    (out_dir / "acceptance.json").write_text(
        json.dumps(document, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    columns: tuple[str, ...] = (
        "kind",
        "overlay",
        "strategy",
        "variant",
        "primary",
        "verdict",
        "failed_lines",
        "pooled_sharpe_base",
        "pooled_sharpe_overlay",
        "pooled_sharpe_difference",
        "sharpe_of_the_difference_series",
    )
    with (out_dir / "acceptance.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in results:
            flat = dict(row)
            flat["failed_lines"] = " ".join(row.get("failed_lines", []))  # type: ignore[arg-type]
            writer.writerow({k: flat.get(k, "") for k in columns})
    verdicts: dict[str, int] = {}
    for row in results:
        verdicts[str(row["verdict"])] = verdicts.get(str(row["verdict"]), 0) + 1
    return {"candidates": len(results), "verdicts": verdicts, "variants_in_v": len(sharpes)}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_phase3", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="the Phase-1 manifest (the bases)")
    p.add_argument("--phase3-manifest", type=Path, default=PHASE3_MANIFEST)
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
            load_manifest(args.phase3_manifest),
            artifacts_dir=args.artifacts_dir.resolve(),
            out_dir=args.out,
            reps=args.reps,
            seed=args.seed,
        )
    except (Phase3Error, acc.AcceptanceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
