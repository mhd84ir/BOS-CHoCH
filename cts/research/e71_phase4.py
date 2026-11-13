"""E-71 Phase 4: the controls of the Phase-1 primaries, from the artifacts::

    .venv/bin/python scripts/experiments/e71_phase4.py --artifacts-dir A --out docs/e71/evidence/phase4

``docs/E71_PROTOCOL.md`` section 12 and ``docs/e71/addendum_3_phase4_controls.md``. A **primary** here is a per-coin
strategy of Phase 1 on the nine voting coins, primary window, signal-level envelope, read as the pooled equal-weight
series of section 8.1. This module runs no backtest and chooses nothing; it reads the completed attempts the
launcher's log names and writes ``controls.json`` with four tables:

* ``shift_null`` — random entries at the same exposure (:mod:`cts.research.e71_shift_null`) for every primary at
  each cost multiplier: the share of the circular shifts whose pooled Sharpe ratio is at least the realised one,
  and whether the calculation ties to the engine at zero shift.
* ``leave_one_out`` — the pooled Sharpe ratio without each coin and without each calendar month, and whether its
  sign survives every one of them.
* ``lagged`` — the pooled Sharpe ratio with the signal 1, 2, 4, 8 and 24 bars late (the ``lagged`` control runs of
  the Phase-4 manifest) beside the unlagged primary, the paired interval of each difference, and the two flags of
  the addendum: ``needs_first_bar`` and ``improves_when_lagged``.
* ``replay`` — the engine cross-check of the shift calculation: each replay run against the calculation on the path
  it held (the tie) and against the calculation's shifted result of its source at the same shift.

And three for the books (``docs/e71/addendum_4_book_controls.md``; the two primary books and ``market_ew`` as the
reference row, as-is envelope):

* ``book_shift_null`` — the book's weight matrix moved against the returns by whole days
  (:mod:`cts.research.e71_book_controls`), with the settlement rates of the signal-level ``market_ew`` run;
* ``book_attribution`` — the symbols and the months that carry the book, and the Sharpe ratio without each;
* ``book_lagged`` — the book's Sharpe ratio with its decisions acted on 1, 2, 4 and 8 closes late (the
  ``book_lagged`` control runs), read as ``lagged`` is.

A table row whose runs are not all complete says ``incomplete`` and names them; nothing is estimated from a part.
With ``--table`` only the named tables are computed and the others stay in ``controls.json`` as an earlier call
wrote them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.research import e71_book_controls as controls
from cts.research import e71_book_rule as book_rule
from cts.research import e71_shift_null as null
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
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED, BootstrapError, sharpe_difference_ci

PHASE4_MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest_phase4.json"
VOTING_TIERS: Final[tuple[str, ...]] = ("large", "mid", "small")
PRIMARY_WINDOW: Final[str] = "w2009"
MARKET_STRATEGY: Final[str] = "buy_hold"
#: a replay run and the calculation's shifted result of its source may differ by one trade cut at each seam: the
#: annualised Sharpe ratios of the two are within this (addendum 3, section 4)
REPLAY_MAX_SHARPE_GAP: Final[float] = 0.10
#: the books of addendum 4: the two primaries and the reference row, their Phase-1 step and their symbol set
BOOK_PRIMARIES: Final[tuple[str, ...]] = ("rank_carry_buffered", "rank_momentum")
BOOK_REFERENCE: Final[str] = "market_ew"
BOOK_STEP: Final[str] = "portfolio"
BOOK_LAG_STEP: Final[str] = "book_lag"
BOOK_SET: Final[str] = "u237"
COIN_TABLES: Final[tuple[str, ...]] = ("shift_null", "leave_one_out", "lagged", "replay")
BOOK_TABLES: Final[tuple[str, ...]] = ("book_shift_null", "book_attribution", "book_lagged")
TABLES: Final[tuple[str, ...]] = (*COIN_TABLES, *BOOK_TABLES)

RunDir = Callable[[str], Path | None]
#: a primary: (strategy, variant, cost multiplier)
Primary = tuple[str, str, str]


class Phase4Error(RuntimeError):
    """The manifests or the artifacts do not allow the analysis."""


def symbol_of(entry: Entry) -> str:
    return Path(str(entry.symbols_file)).stem


def primaries(phase1: Sequence[Entry]) -> dict[Primary, list[Entry]]:
    """The per-coin signal-level runs of the voting coins in the primary window, by strategy, variant and costs."""
    out: dict[Primary, list[Entry]] = {}
    for e in phase1:
        if e.step == "coin" and e.envelope == "sig" and e.window == PRIMARY_WINDOW and e.tier in VOTING_TIERS:
            out.setdefault((e.strategy, e.variant, e.costs), []).append(e)
    return out


def market_id(entry: Entry) -> str:
    """The run whose funding events carry the coin's settlement rates: buy-and-hold, same coin, window and costs."""
    return f"e71-p1-coin-{MARKET_STRATEGY}-{symbol_of(entry)}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"


def _load(trial_id: str, run_dir: RunDir, missing: list[str]) -> RunArtifacts | None:
    path = run_dir(trial_id)
    if path is None:
        missing.append(trial_id)
        return None
    return RunArtifacts.load(path, lazy=True)


def coin_series_of(entry: Entry, run_dir: RunDir, missing: list[str]) -> null.CoinSeries | None:
    """The series of one per-coin run for the shift calculation, or ``None`` with the missing runs recorded."""
    run = _load(entry.trial_id, run_dir, missing)
    market = (
        run
        if entry.strategy == MARKET_STRATEGY and entry.overlay is None
        else _load(market_id(entry), run_dir, missing)
    )
    if run is None or market is None:
        return None
    series = null.coin_series(symbol_of(entry), run, market, null.unit_of(run))
    run.release()
    market.release()
    return series


def returns_of(entry: Entry, run_dir: RunDir, missing: list[str]) -> tuple[ev.IntArray, FloatArray] | None:
    run = _load(entry.trial_id, run_dir, missing)
    if run is None:
        return None
    out = (run.close_times, ev.run_returns(run, unit_usd=null.unit_of(run)))
    run.release()
    return out


# --------------------------------------------------------------------------------------
# the four tables
# --------------------------------------------------------------------------------------


def shift_null_row(members: Sequence[Entry], run_dir: RunDir, *, min_shift: int, step: int) -> dict[str, object]:
    missing: list[str] = []
    coins = [s for s in (coin_series_of(e, run_dir, missing) for e in members) if s is not None]
    if missing:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    result = null.shift_null(null.on_common_closes(coins), min_shift=min_shift, step=step)
    share = result["share_at_least"]
    if not result["tied"]:
        verdict = "not tied"
    elif share is None:
        verdict = "no shift"
    else:
        verdict = "timing" if float(str(share)) <= 0.05 else "not distinguishable"
    return {"verdict": verdict, **result}


def leave_one_out(series: Mapping[str, tuple[ev.IntArray, FloatArray]]) -> dict[str, object]:
    """The pooled Sharpe ratio, without each coin, and without each calendar month of the pooled closes."""
    times, pooled = ev.pooled_returns(series)
    full = annualized_sharpe(pooled)
    without_coin = {
        name: annualized_sharpe(ev.pooled_returns({k: v for k, v in series.items() if k != name})[1])
        for name in sorted(series)
        if len(series) > 1
    }
    labels = np.array(ev.period_labels(times, "month"))
    months = sorted(set(labels.tolist()))
    without_month = {str(m): annualized_sharpe(pooled[labels != m]) for m in months if len(months) > 1}

    def kept(values: Mapping[str, float]) -> bool:
        return all((v > 0.0) == (full > 0.0) for v in values.values())

    return {
        "sharpe": full,
        "coins": sorted(series),
        "without_coin": without_coin,
        "without_month": without_month,
        "sign_kept_without_any_coin": kept(without_coin),
        "sign_kept_without_any_month": kept(without_month),
    }


def leave_one_out_row(members: Sequence[Entry], run_dir: RunDir) -> dict[str, object]:
    missing: list[str] = []
    series = {symbol_of(e): r for e in members if (r := returns_of(e, run_dir, missing)) is not None}
    if missing:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    return {"verdict": "computed", **leave_one_out(series)}


def lagged_row(
    base: Sequence[Entry], lagged: Mapping[int, Sequence[Entry]], run_dir: RunDir, *, reps: int, seed: int
) -> dict[str, object]:
    """The pooled series of a primary and of each of its lags, on the union of all their closes."""
    missing: list[str] = []
    cells: dict[int, dict[str, tuple[ev.IntArray, FloatArray]]] = {}
    for lag, members in [(0, base), *sorted(lagged.items())]:
        cells[lag] = {symbol_of(e): r for e in members if (r := returns_of(e, run_dir, missing)) is not None}
    if missing:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    coins = {lag: sorted(cell) for lag, cell in cells.items()}
    if any(names != coins[0] for names in coins.values()):
        raise Phase4Error(f"the lags of a primary cover different coins: {coins}")
    pooled = {lag: ev.pooled_returns(cell) for lag, cell in cells.items()}
    return {"verdict": "computed", "coins": coins[0], **lag_reading(pooled, reps=reps, seed=seed)}


def lag_reading(by_lag: Mapping[int, tuple[ev.IntArray, FloatArray]], *, reps: int, seed: int) -> dict[str, object]:
    """The reading of addenda 3 and 4 for a series at lag 0 and at each lag, put on the union of their closes: the
    Sharpe ratio at each lag, the paired interval of its difference to lag 0, and the two flags."""
    union = np.unique(np.concatenate([times for times, _ in by_lag.values()]))
    series = {lag: ev.aligned(times, returns, union) for lag, (times, returns) in by_lag.items()}
    sharpe = {lag: annualized_sharpe(r) for lag, r in series.items()}
    differences: dict[str, object] = {}
    improved: list[int] = []
    for lag in sorted(k for k in series if k != 0):
        try:
            interval: object = sharpe_difference_ci(series[lag], series[0], reps=reps, seed=seed).to_dict()
        except BootstrapError:
            interval = None
        differences[str(lag)] = {"sharpe_difference": sharpe[lag] - sharpe[0], "interval": interval}
        if sharpe[lag] > sharpe[0]:
            improved.append(lag)
    first = sharpe.get(1)
    return {
        "sharpe_by_lag": {str(lag): value for lag, value in sorted(sharpe.items())},
        "difference_to_unlagged": differences,
        "needs_first_bar": first is not None and sharpe[0] > 0.0 and first <= sharpe[0] / 2.0,
        "improves_when_lagged": improved,
    }


# --------------------------------------------------------------------------------------
# the three tables of the books (addendum 4)
# --------------------------------------------------------------------------------------


def books(phase1: Sequence[Entry]) -> dict[tuple[str, str], Entry]:
    """The as-is Phase-1 runs of the two primary books and of the reference book, by strategy and costs."""
    return {
        (e.strategy, e.costs): e
        for e in phase1
        if e.step == BOOK_STEP and e.envelope == "asis" and e.strategy in (*BOOK_PRIMARIES, BOOK_REFERENCE)
    }


def book_id(strategy: str, entry: Entry, envelope: str | None = None) -> str:
    """The Phase-1 trial of the book ``strategy`` on the window and costs of ``entry``."""
    return f"e71-p1-port-{strategy}-{BOOK_SET}-{entry.window}-{envelope or entry.envelope}-{entry.costs[0]}x"


def book_shift_null_row(entry: Entry, run_dir: RunDir, *, min_shift_days: int) -> dict[str, object]:
    """Addendum 4, section 3: the book's weight matrix moved against the returns, with the settlement rates of the
    signal-level run of the reference book."""
    missing: list[str] = []
    run = _load(entry.trial_id, run_dir, missing)
    market = _load(book_id(BOOK_REFERENCE, entry, "sig"), run_dir, missing)
    if run is None or market is None:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    path = controls.book_path(run)
    rates = controls.funding_matrix(path, market)
    # not in the addendum, added after the first reading of this table (its dated note): the same control with the
    # rates the book's own run logged put before the reference book's, for a book the reference does not cover
    own_rates = controls.funding_matrix(path, run, market)
    run.release()
    market.release()

    def read(result: dict[str, object]) -> str:
        share = result["share_at_least"]
        if not result["tied"]:
            return "not tied"
        if share is None:
            return "no shift"
        return "timing" if float(str(share)) <= 0.05 else "not distinguishable"

    result = controls.book_shift_null(path, rates, min_shift_days=min_shift_days)
    own = controls.book_shift_null(path, own_rates, min_shift_days=min_shift_days)
    kept = ("realised_sharpe", "engine_sharpe", "tied", "share_at_least", "null_mean", "null_quantiles", "shifts")
    return {
        "verdict": read(result),
        **result,
        "with_own_rates": {"verdict": read(own), **{key: own.get(key) for key in kept}},
    }


def book_attribution_row(entry: Entry, run_dir: RunDir) -> dict[str, object]:
    """Addendum 4, section 4: the symbols and the months that carry the book."""
    missing: list[str] = []
    run = _load(entry.trial_id, run_dir, missing)
    if run is None:
        return {"verdict": "incomplete", "missing_runs": missing}
    side = book_rule.book_side(run)
    run.release()
    summary = controls.attribution_summary(side)
    tied = side.attribution_gap_usd <= book_rule.MAX_ATTRIBUTION_GAP_USD
    return {"verdict": "computed" if tied else "not tied", **summary}


def book_lagged_row(
    base: Entry, lagged: Mapping[int, Entry], run_dir: RunDir, *, reps: int, seed: int
) -> dict[str, object]:
    """Addendum 4, section 2: the book's equity returns with its decisions acted on 1, 2, 4 and 8 closes late."""
    missing: list[str] = []
    by_lag: dict[int, tuple[ev.IntArray, FloatArray]] = {}
    for lag, entry in [(0, base), *sorted(lagged.items())]:
        run = _load(entry.trial_id, run_dir, missing)
        if run is not None:
            by_lag[lag] = (run.close_times, ev.run_returns(run))
            run.release()
    if missing:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    return {"verdict": "computed", **lag_reading(by_lag, reps=reps, seed=seed)}


def replay_row(entry: Entry, run_dir: RunDir) -> dict[str, object]:
    """One replay run against the calculation: on the path it held, on the path it was given, and against the
    shifted result of its source."""
    symbol = symbol_of(entry)
    source_id, shift = entry.overlay_params["source"], int(entry.overlay_params["shift"])
    missing: list[str] = []
    source = _load(source_id, run_dir, missing)
    market = _load(
        f"e71-p1-coin-{MARKET_STRATEGY}-{symbol}-{entry.window}-{entry.envelope}-{entry.costs[0]}x", run_dir, missing
    )
    replay = _load(entry.trial_id, run_dir, missing)
    if source is None or market is None or replay is None:
        return {"verdict": "incomplete", "missing_runs": sorted(set(missing))}
    unit = null.unit_of(source)
    of_source = null.coin_series(symbol, source, market, unit)
    held = null.coin_series(symbol, replay, market, unit)
    own_tie = null.tie(held)
    schedule_tie = null.tie(null.replayed_series(of_source, shift, held.engine_returns))
    expected = null.shifted_returns(of_source, shift)
    gap = annualized_sharpe(held.engine_returns) - annualized_sharpe(expected)
    for run in (source, market, replay):
        run.release()
    within = bool(own_tie["tied"]) and abs(gap) <= REPLAY_MAX_SHARPE_GAP
    return {
        "verdict": "within" if within else "outside",
        "symbol": symbol,
        "source": source_id,
        "shift": shift,
        "bars": int(held.closes.shape[0]),
        "engine_total": float(held.engine_returns.sum()),
        "engine_sharpe": annualized_sharpe(held.engine_returns),
        "shifted_total": float(expected.sum()),
        "shifted_sharpe": annualized_sharpe(expected),
        "sharpe_gap": gap,
        "own_tie": own_tie,
        "schedule_tie": schedule_tie,
    }


# --------------------------------------------------------------------------------------
# the document
# --------------------------------------------------------------------------------------


def analyse(
    phase1: Sequence[Entry],
    phase4: Sequence[Entry],
    *,
    artifacts_dir: Path,
    out_dir: Path,
    tables: Sequence[str] = TABLES,
    min_shift: int = null.MIN_SHIFT_BARS,
    step: int = 1,
    min_shift_days: int = controls.MIN_SHIFT_DAYS,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    say: Callable[[str], None] = print,
) -> dict[str, object]:
    unknown = [t for t in tables if t not in TABLES]
    if unknown:
        raise Phase4Error(f"unknown table {unknown}; one of {TABLES}")
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    known = {e.trial_id for e in phase1} | {e.trial_id for e in phase4}

    def run_dir(trial_id: str) -> Path | None:
        if trial_id not in known:
            raise Phase4Error(f"{trial_id} is in neither manifest")
        return completed_run_dir(trial_id, attempts, artifacts_dir)

    groups = primaries(phase1)
    document: dict[str, object] = {
        "min_shift": min_shift,
        "step": step,
        "min_shift_days": min_shift_days,
        "reps": reps,
        "seed": seed,
    }
    verdicts: dict[str, dict[str, int]] = {}

    def record(table: str, row: dict[str, object], head: Mapping[str, object]) -> dict[str, object]:
        counts = verdicts.setdefault(table, {})
        counts[str(row["verdict"])] = counts.get(str(row["verdict"]), 0) + 1
        say(f"{table}: {' '.join(str(v) for v in head.values())}: {row['verdict']}")
        return {**head, **row}

    if "shift_null" in tables:
        document["shift_null"] = [
            record(
                "shift_null",
                shift_null_row(members, run_dir, min_shift=min_shift, step=step),
                {"strategy": strategy, "variant": variant, "costs": costs},
            )
            for (strategy, variant, costs), members in sorted(groups.items())
        ]
    if "leave_one_out" in tables:
        document["leave_one_out"] = [
            record(
                "leave_one_out",
                leave_one_out_row(members, run_dir),
                {"strategy": strategy, "variant": variant, "costs": costs},
            )
            for (strategy, variant, costs), members in sorted(groups.items())
        ]
    if "lagged" in tables:
        lags: dict[tuple[str, str], dict[int, list[Entry]]] = {}
        for e in phase4:
            if e.step == "lag":
                lags.setdefault((e.strategy, e.variant), {}).setdefault(int(e.overlay_params["bars"]), []).append(e)
        rows: list[dict[str, object]] = []
        for (strategy, variant), by_lag in sorted(lags.items()):
            base = groups.get((strategy, variant, "1.0"))
            if base is None:
                raise Phase4Error(f"{strategy}/{variant} has lag runs and no primary at 1x")
            rows.append(
                record(
                    "lagged",
                    lagged_row(base, by_lag, run_dir, reps=reps, seed=seed),
                    {"strategy": strategy, "variant": variant},
                )
            )
        document["lagged"] = rows
    if "replay" in tables:
        replays = [
            record("replay", replay_row(e, run_dir), {"trial_id": e.trial_id}) for e in phase4 if e.step == "replay"
        ]
        document["replay"] = replays
        document["replay_validated"] = bool(replays) and all(r["verdict"] == "within" for r in replays)
    held = books(phase1)
    if "book_shift_null" in tables:
        document["book_shift_null"] = [
            record(
                "book_shift_null",
                book_shift_null_row(entry, run_dir, min_shift_days=min_shift_days),
                {"strategy": strategy, "costs": costs},
            )
            for (strategy, costs), entry in sorted(held.items())
        ]
    if "book_attribution" in tables:
        document["book_attribution"] = [
            record("book_attribution", book_attribution_row(entry, run_dir), {"strategy": strategy, "costs": costs})
            for (strategy, costs), entry in sorted(held.items())
        ]
    if "book_lagged" in tables:
        book_lags: dict[str, dict[int, Entry]] = {}
        for e in phase4:
            if e.step == BOOK_LAG_STEP:
                book_lags.setdefault(e.strategy, {})[int(e.overlay_params["bars"])] = e
        book_rows: list[dict[str, object]] = []
        for strategy, by_book_lag in sorted(book_lags.items()):
            base_book = held.get((strategy, "1.0"))
            if base_book is None:
                raise Phase4Error(f"{strategy} has lag runs and no Phase-1 book at 1x")
            book_rows.append(
                record(
                    "book_lagged",
                    book_lagged_row(base_book, by_book_lag, run_dir, reps=reps, seed=seed),
                    {"strategy": strategy},
                )
            )
        document["book_lagged"] = book_rows
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "controls.json"
    if set(tables) != set(TABLES) and target.is_file():
        # some tables only: the others stay as an earlier call wrote them (each is a function of the artifacts alone)
        earlier = json.loads(target.read_text(encoding="utf-8"))
        document = {**earlier, **ev.json_ready(document)}
    target.write_text(
        json.dumps(ev.json_ready(document), indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    return {"tables": list(tables), "verdicts": verdicts}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_phase4", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="the Phase-1 manifest (the primaries)")
    p.add_argument("--phase4-manifest", type=Path, default=PHASE4_MANIFEST)
    p.add_argument("--artifacts-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--table", action="append", default=[], choices=TABLES, help="a table to compute (default: all)")
    p.add_argument("--min-shift", type=int, default=null.MIN_SHIFT_BARS)
    p.add_argument("--step", type=int, default=1, help="every step-th shift (1: every offset, as the protocol says)")
    p.add_argument("--min-shift-days", type=int, default=controls.MIN_SHIFT_DAYS, help="the books' smallest shift")
    p.add_argument("--reps", type=int, default=DEFAULT_REPS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = analyse(
            load_manifest(args.manifest),
            load_manifest(args.phase4_manifest),
            artifacts_dir=args.artifacts_dir.resolve(),
            out_dir=args.out,
            tables=tuple(args.table) or TABLES,
            min_shift=args.min_shift,
            step=args.step,
            min_shift_days=args.min_shift_days,
            reps=args.reps,
            seed=args.seed,
        )
    except (Phase4Error, null.ShiftNullError, ev.EvaluationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
