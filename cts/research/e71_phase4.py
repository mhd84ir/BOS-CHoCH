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

A table row whose runs are not all complete says ``incomplete`` and names them; nothing is estimated from a part.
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
TABLES: Final[tuple[str, ...]] = ("shift_null", "leave_one_out", "lagged", "replay")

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
    union = np.unique(np.concatenate([times for times, _ in pooled.values()]))
    series = {lag: ev.aligned(times, returns, union) for lag, (times, returns) in pooled.items()}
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
        "verdict": "computed",
        "coins": coins[0],
        "sharpe_by_lag": {str(lag): value for lag, value in sorted(sharpe.items())},
        "difference_to_unlagged": differences,
        "needs_first_bar": first is not None and sharpe[0] > 0.0 and first <= sharpe[0] / 2.0,
        "improves_when_lagged": improved,
    }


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
    document: dict[str, object] = {"min_shift": min_shift, "step": step, "reps": reps, "seed": seed}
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
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "controls.json").write_text(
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
