"""E-71: evaluate the finished runs of a manifest and write the evidence tables (``docs/E71_PROTOCOL.md`` section 8)::

    .venv/bin/python scripts/experiments/e71_evaluate.py --artifacts-dir A --registry R --out docs/e71/evidence/phase1

``scripts/experiments/e71_evaluate.py`` is the command line of this module. It reads what the launcher
(:mod:`cts.research.e71_launcher`) left in the artifacts directory (its log names the completed attempt of every
manifest entry) and runs nothing. For every completed entry it computes
:func:`cts.analytics.evaluation.evaluate_run`:

* a **signal-level per-coin run** on its unit-notional series (the unit is the strategy's ``unit_notional_usd``), an
  as-is per-coin run and every portfolio run on their equity returns (section 8.1);
* the market regime of every run from **BTCUSDT**: a run that holds it uses its own rows, another coin's run the rows
  of the BTCUSDT ``buy_hold`` run of the same window, and a BTCUSDT run is checked against that reference, since the
  label must not depend on the strategy;
* the result a position still open at the last close would have paid to leave (the taker fee and twice the slippage
  on its notional at that close), reported beside the run and never folded into it (section 4.3).

Then, per strategy, cost multiplier and window, the **pooled** series of the nine voting coins' signal-level runs and
of each tier, and the cross-coin median, minimum, maximum and count of positive values (section 8.3).

One run's evaluation is cached in ``<artifacts-dir>/evaluation/`` (the bootstrap of one run takes seconds, of 450
runs an hour); a cached file is reused while the evaluation version, the bootstrap settings and the run's completion
stamp are the ones it was computed with. Files written to ``--out``, each a deterministic function of the artifacts:
``evaluation.jsonl`` (one line per run), ``runs.csv``, ``by_year.csv``, ``by_regime.csv``, ``cross_coin.csv``,
``pooled.json``, ``registry_rows.json`` (the E-71 rows of the scratch registry) and ``launcher_log.jsonl``.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sqlite3
import statistics
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray, RunArtifacts
from cts.research.e71_launcher import (
    DEFAULT_MANIFEST,
    LOG_NAME,
    Entry,
    attempts_by_entry,
    completed_run_dir,
    load_manifest,
    read_log,
)
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED

EVALUATION_VERSION: Final[str] = "1"
REFERENCE_SYMBOL: Final[str] = "BTCUSDT"
#: the steps whose runs hold one coin (section 4.3): the signal-level ones are read per unit of notional
COIN_STEPS: Final[frozenset[str]] = frozenset({"smoke", "coin", "coin_full_window", "overlay"})
#: the steps whose runs are pooled over the voting coins and summarised across them
POOLED_STEPS: Final[tuple[str, ...]] = ("coin", "coin_full_window", "overlay")
VOTING_TIERS: Final[tuple[str, ...]] = ("large", "mid", "small")
#: the first columns of every table: what identifies a run
HEAD_COLUMNS: Final[int] = 11
#: a position left open at the last close: one taker fee and twice the slippage on its notional (section 4.3)
EXIT_SLIPPAGE_MULTIPLE: Final[int] = 2


class EvaluateError(RuntimeError):
    """The artifacts cannot be evaluated as the protocol says."""


def _dumps(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _variant_label(entry: Mapping[str, object]) -> str:
    """The variant of a run with its overlay, so that an overlay run is never grouped with its base."""
    overlay = str(entry.get("overlay") or "")
    return f"{entry['variant']}+{overlay}" if overlay else str(entry["variant"])


# --------------------------------------------------------------------------------------
# one entry
# --------------------------------------------------------------------------------------


def symbol_of(entry: Entry) -> str | None:
    """The coin of a per-coin entry (its one-symbol file is ``<SYMBOL>.txt``); ``None`` for a book."""
    if entry.step not in COIN_STEPS:
        return None
    if entry.symbol is not None:
        return entry.symbol
    return Path(str(entry.symbols_file)).stem


def unit_of(entry: Entry, run: RunArtifacts) -> float | None:
    """The unit notional a signal-level per-coin run is read on; ``None`` for every run read on its equity."""
    if entry.step not in COIN_STEPS or entry.envelope != "sig":
        return None
    params = run.config.get("params")
    unit = params.get("unit_notional_usd") if isinstance(params, Mapping) else None
    if unit is None:
        raise EvaluateError(f"{run.trial_id}: a signal-level per-coin run without unit_notional_usd in its params")
    return float(str(unit))


def end_of_run(run: RunArtifacts) -> dict[str, object]:
    """The position still open at the last close and what leaving it would have cost at the run's own rates."""
    execution = run.config.get("execution")
    if not isinstance(execution, Mapping):
        raise EvaluateError(f"{run.trial_id}: config.json has no execution block")
    rate = (
        float(str(execution["taker_fee_rate"])) + EXIT_SLIPPAGE_MULTIPLE * float(str(execution["slippage_rate"]))
    ) * run.cost_multiplier
    last: dict[str, tuple[float, float]] = {}
    for symbol, rows in run.per_bar_by_symbol().items():
        if rows:
            row = rows[-1]
            last[symbol] = (row.position_quantity, row.close_usd)
    notional = sum(abs(q * c) for q, c in last.values() if q != 0.0)
    return {
        "open_positions": sum(1 for q, _ in last.values() if q != 0.0),
        "open_notional_usd": notional,
        "unpaid_exit_cost_usd": notional * rate,
        "exit_cost_rate": rate,
    }


def describe(entry: Entry, attempt: str, run: RunArtifacts) -> dict[str, object]:
    trial = run.trial
    return {
        "order": entry.order,
        "manifest_trial_id": entry.trial_id,
        "trial_id": attempt,
        "step": entry.step,
        "strategy": entry.strategy,
        "variant": entry.variant,
        "overlay": entry.overlay_label,
        "symbol": symbol_of(entry),
        "tier": entry.tier,
        "window": entry.window,
        "start": entry.start,
        "end": entry.end,
        "envelope": entry.envelope,
        "costs": entry.costs,
        "hypothesis_id": entry.hypothesis_id,
        "purpose": entry.purpose,
        "git_sha": trial.get("git_sha"),
        "config_hash": trial.get("config_hash"),
        "risk_config_hash": trial.get("risk_config_hash"),
        "execution_config_hash": trial.get("execution_config_hash"),
        "data_manifest_hash": trial.get("data_manifest_hash"),
        "split": trial.get("split"),
        "reads_validation": trial.get("reads_validation"),
    }


def evaluate_entry(
    entry: Entry,
    attempt: str,
    run_dir: Path,
    *,
    regime: tuple[ev.IntArray, Sequence[str]] | None,
    reps: int,
    seed: int,
    bootstrap: bool = True,
) -> dict[str, object]:
    run = RunArtifacts.load(run_dir, lazy=True)
    if run.trial.get("reads_validation") or run.trial.get("split") != "train":
        raise EvaluateError(f"{attempt}: not a train-only run; E-71 evaluates nothing else")
    own = REFERENCE_SYMBOL in run.symbols
    if own and regime is not None:
        times, labels = ev.reference_regime(run, REFERENCE_SYMBOL)
        if times.tolist() != regime[0].tolist() or list(labels) != list(regime[1]):
            raise EvaluateError(f"{attempt}: its {REFERENCE_SYMBOL} regime labels differ from the reference run's")
    out = ev.evaluate_run(
        run,
        unit_usd=unit_of(entry, run),
        regime=None if own else regime,
        bootstrap=bootstrap,
        reps=reps,
        seed=seed,
    )
    out["entry"] = describe(entry, attempt, run)
    out["end_of_run"] = end_of_run(run)
    out["regime_reference"] = "own" if own else ("reference" if regime is not None else None)
    run.release()
    return ev.json_ready(out)


def cache_key(run_dir: Path, *, reps: int, seed: int, bootstrap: bool, regime: bool) -> dict[str, object]:
    trial = json.loads((run_dir / "trial.json").read_text(encoding="utf-8"))
    return {
        "evaluation_version": EVALUATION_VERSION,
        "reps": reps,
        "seed": seed,
        "bootstrap": bootstrap,
        "regime": regime,
        "completed_utc": trial.get("completed_utc"),
    }


# --------------------------------------------------------------------------------------
# across coins
# --------------------------------------------------------------------------------------


def _series(evaluation: Mapping[str, object], key: str) -> float:
    series = evaluation["series"]
    assert isinstance(series, Mapping)
    value = series[key]
    return float(value) if isinstance(value, int | float) else float("nan")


def _depth(evaluation: Mapping[str, object]) -> float:
    series = evaluation["series"]
    assert isinstance(series, Mapping)
    drawdown = series["drawdown"]
    assert isinstance(drawdown, Mapping)
    return float(drawdown["depth"])


def _entry_of(evaluation: Mapping[str, object]) -> Mapping[str, object]:
    entry = evaluation["entry"]
    assert isinstance(entry, Mapping)
    return entry


def cross_coin(evaluations: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """Per strategy, window, envelope and cost multiplier: the median, minimum, maximum and count of positive values
    of the voting coins' Sharpe ratio and net return, and the median and maximum of their drawdown depth."""
    groups: dict[tuple[str, str, str, str, str], list[Mapping[str, object]]] = {}
    for e in evaluations:
        entry = _entry_of(e)
        if entry["step"] in POOLED_STEPS and entry["tier"] in VOTING_TIERS:
            key = (
                str(entry["strategy"]),
                _variant_label(entry),
                str(entry["window"]),
                str(entry["envelope"]),
                str(entry["costs"]),
            )
            groups.setdefault(key, []).append(e)
    rows: list[dict[str, object]] = []
    for (strategy, variant, window, envelope, costs), members in sorted(groups.items()):
        sharpes = [_series(m, "sharpe_naive") for m in members]
        nets = [float(str(m["net_return"])) for m in members]
        depths = [_depth(m) for m in members]
        rows.append(
            {
                "strategy": strategy,
                "variant": variant,
                "window": window,
                "envelope": envelope,
                "costs": costs,
                "coins": len(members),
                "sharpe_median": statistics.median(sharpes),
                "sharpe_min": min(sharpes),
                "sharpe_max": max(sharpes),
                "sharpe_positive": sum(1 for s in sharpes if s > 0.0),
                "net_return_median": statistics.median(nets),
                "net_return_min": min(nets),
                "net_return_max": max(nets),
                "net_return_positive": sum(1 for r in nets if r > 0.0),
                "drawdown_median": statistics.median(depths),
                "drawdown_max": max(depths),
            }
        )
    return rows


def pooled(
    evaluations: Sequence[Mapping[str, object]],
    artifacts_dir: Path,
    *,
    regime_of: Mapping[str, tuple[ev.IntArray, Sequence[str]]],
    reps: int,
    seed: int,
    bootstrap: bool = True,
    expected: int = 9,
) -> list[dict[str, object]]:
    """The pooled equal-weight series of the voting coins' signal-level runs (section 8.1), per strategy, window and
    cost multiplier: all of them, and each tier. A cell with fewer coins than the manifest holds says so."""
    groups: dict[tuple[str, str, str, str], list[Mapping[str, object]]] = {}
    for e in evaluations:
        entry = _entry_of(e)
        if entry["step"] in POOLED_STEPS and entry["envelope"] == "sig" and entry["tier"] in VOTING_TIERS:
            key = (str(entry["strategy"]), _variant_label(entry), str(entry["window"]), str(entry["costs"]))
            groups.setdefault(key, []).append(e)
    cells: list[dict[str, object]] = []
    for (strategy, variant, window, costs), members in sorted(groups.items()):
        series: dict[str, tuple[ev.IntArray, FloatArray]] = {}
        tiers: dict[str, list[str]] = {}
        unit = 0.0
        for m in members:
            entry = _entry_of(m)
            run = RunArtifacts.load(artifacts_dir / "runs" / str(entry["trial_id"]), lazy=True)
            unit = float(str(m["capital_base_usd"]))
            series[str(entry["symbol"])] = (run.close_times, ev.run_returns(run, unit_usd=unit))
            tiers.setdefault(str(entry["tier"]), []).append(str(entry["symbol"]))
        selections = {"all": sorted(series), **{tier: sorted(names) for tier, names in sorted(tiers.items())}}
        for selection, names in selections.items():
            times, returns = ev.pooled_returns({name: series[name] for name in names})
            cell: dict[str, object] = {
                "strategy": strategy,
                "variant": variant,
                "window": window,
                "costs": costs,
                "selection": selection,
                "coins": names,
                "complete": len(names) == (expected if selection == "all" else expected // len(VOTING_TIERS)),
                "series": ev.series_stats(returns, times, additive=True).to_dict(),
                "by_year": [c.to_dict() for c in ev.by_label(ev.period_labels(times, "year"), returns, additive=True)],
            }
            reference = regime_of.get(window)
            if reference is not None:
                labels = ev.labels_in_force(reference[0], reference[1], times)
                cell["by_regime"] = [c.to_dict() for c in ev.by_label(labels, returns, additive=True)]
            if bootstrap:
                cell["bootstrap"] = ev.bootstrap_summary(returns, returns * unit, unit, reps=reps, seed=seed)
            cells.append(cell)
    return cells


# --------------------------------------------------------------------------------------
# tables
# --------------------------------------------------------------------------------------

RUN_COLUMNS: Final[tuple[str, ...]] = (
    "order",
    "trial_id",
    "step",
    "strategy",
    "variant",
    "overlay",
    "symbol",
    "tier",
    "window",
    "envelope",
    "costs",
    "series_kind",
    "bars",
    "net_return",
    "annualized_return",
    "annualized_volatility",
    "sharpe",
    "sharpe_lo",
    "sharpe_ci_lower",
    "sharpe_ci_upper",
    "sortino",
    "max_drawdown",
    "drawdown_peak_to_trough_bars",
    "drawdown_peak_to_recovery_bars",
    "bootstrap_drawdown_p95",
    "worst_day",
    "worst_day_return",
    "worst_week",
    "worst_week_return",
    "worst_month",
    "worst_month_return",
    "turnover_per_year",
    "exposure_fraction",
    "gross_exposure_mean",
    "gross_exposure_max",
    "long_names_mean",
    "short_names_mean",
    "price_of_capital",
    "slippage_of_capital",
    "fees_of_capital",
    "funding_of_capital",
    "fills",
    "closed_trades",
    "rejected_decisions",
    "halts",
    "stops",
    "daily_loss_flattens",
    "first_halt_utc",
    "halted_share",
    "unpaid_exit_cost_of_capital",
)


def _get(mapping: object, *path: str) -> object:
    for key in path:
        if not isinstance(mapping, Mapping):
            return None
        mapping = mapping.get(key)
    return mapping


def run_row(e: Mapping[str, object]) -> dict[str, object]:
    capital = float(str(e["capital_base_usd"]))
    halts = _get(e, "risk", "halt_times_ms")
    first_halt = ev.period_label(int(halts[0]), "day") if isinstance(halts, list) and halts else None
    return {
        **{k: _get(e, "entry", k) for k in RUN_COLUMNS[:HEAD_COLUMNS]},
        "series_kind": _get(e, "series", "kind"),
        "bars": _get(e, "series", "bars"),
        "net_return": e["net_return"],
        "annualized_return": _get(e, "series", "annualized_return"),
        "annualized_volatility": _get(e, "series", "annualized_volatility"),
        "sharpe": _get(e, "series", "sharpe_naive"),
        "sharpe_lo": _get(e, "series", "sharpe_lo"),
        "sharpe_ci_lower": _get(e, "bootstrap", "sharpe", "lower"),
        "sharpe_ci_upper": _get(e, "bootstrap", "sharpe", "upper"),
        "sortino": _get(e, "series", "sortino"),
        "max_drawdown": _get(e, "series", "drawdown", "depth"),
        "drawdown_peak_to_trough_bars": _get(e, "series", "drawdown", "peak_to_trough_bars"),
        "drawdown_peak_to_recovery_bars": _get(e, "series", "drawdown", "peak_to_recovery_bars"),
        "bootstrap_drawdown_p95": _get(e, "bootstrap", "max_drawdown", "p95_fraction_of_capital"),
        "worst_day": _get(e, "series", "worst_day", "label"),
        "worst_day_return": _get(e, "series", "worst_day", "value"),
        "worst_week": _get(e, "series", "worst_week", "label"),
        "worst_week_return": _get(e, "series", "worst_week", "value"),
        "worst_month": _get(e, "series", "worst_month", "label"),
        "worst_month_return": _get(e, "series", "worst_month", "value"),
        "turnover_per_year": e["turnover_per_year"],
        "exposure_fraction": _get(e, "exposure", "exposure_fraction"),
        "gross_exposure_mean": _get(e, "exposure", "gross_mean"),
        "gross_exposure_max": _get(e, "exposure", "gross_max"),
        "long_names_mean": _get(e, "exposure", "long_names_mean"),
        "short_names_mean": _get(e, "exposure", "short_names_mean"),
        "price_of_capital": _get(e, "cost_split_of_capital", "price"),
        "slippage_of_capital": _get(e, "cost_split_of_capital", "slippage"),
        "fees_of_capital": _get(e, "cost_split_of_capital", "fees"),
        "funding_of_capital": _get(e, "cost_split_of_capital", "funding"),
        "fills": _get(e, "counts", "fills"),
        "closed_trades": _get(e, "counts", "closed_trades"),
        "rejected_decisions": _get(e, "counts", "rejected_decisions"),
        "halts": _get(e, "risk", "halts"),
        "stops": _get(e, "risk", "stops"),
        "daily_loss_flattens": _get(e, "risk", "daily_loss_flattens"),
        "first_halt_utc": first_halt,
        "halted_share": _get(e, "risk", "halted_share"),
        "unpaid_exit_cost_of_capital": float(str(_get(e, "end_of_run", "unpaid_exit_cost_usd"))) / capital,
    }


LABEL_COLUMNS: Final[tuple[str, ...]] = (
    *RUN_COLUMNS[:HEAD_COLUMNS],
    "label",
    "bars",
    "share_of_bars",
    "total_return",
    "annualized_mean_return",
    "sharpe",
    "net_pnl_usd",
    "price_usd",
    "slippage_usd",
    "fees_usd",
    "funding_usd",
)


def label_rows(e: Mapping[str, object], table: str) -> list[dict[str, object]]:
    cells = e.get(table)
    if not isinstance(cells, list):
        return []
    head = {k: _get(e, "entry", k) for k in RUN_COLUMNS[:HEAD_COLUMNS]}
    return [{**head, **cell} for cell in cells if isinstance(cell, Mapping)]


def write_csv(path: Path, rows: Sequence[Mapping[str, object]], columns: Sequence[str] | None = None) -> None:
    names = list(columns) if columns is not None else (list(rows[0]) if rows else [])
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=names, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _cell(row.get(k)) for k in names})


def _cell(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return value


def registry_rows(registry: Path, trial_ids: Sequence[str]) -> list[dict[str, object]]:
    """The rows of the scratch registry for the given trial ids, read-only, without the bulky JSON columns."""
    if not registry.is_file():
        return []
    columns = (
        "trial_id",
        "hypothesis_id",
        "strategy",
        "variant",
        "symbol",
        "split",
        "reads_validation",
        "window_start_ms",
        "window_end_ms",
        "warmup_bars",
        "cost_multiplier",
        "purpose",
        "status",
        "config_hash",
        "risk_config_hash",
        "execution_config_hash",
        "data_manifest_hash",
        "git_sha",
    )
    con = sqlite3.connect(f"{registry.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = con.execute(f"SELECT {', '.join(columns)} FROM trials ORDER BY seq").fetchall()
    finally:
        con.close()
    wanted = set(trial_ids)
    return [dict(zip(columns, row, strict=True)) for row in rows if row[0] in wanted]


# --------------------------------------------------------------------------------------
# the whole manifest
# --------------------------------------------------------------------------------------


def evaluate_manifest(
    entries: Sequence[Entry],
    *,
    artifacts_dir: Path,
    registry: Path,
    out_dir: Path,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    bootstrap: bool = True,
    force: bool = False,
    expected_voting_coins: int = 9,
    say: Callable[[str], None] = print,
) -> dict[str, object]:
    log = read_log(artifacts_dir / LOG_NAME)
    attempts = attempts_by_entry(log)
    completed: list[tuple[Entry, Path]] = []
    for entry in entries:
        run_dir = completed_run_dir(entry.trial_id, attempts, artifacts_dir)
        if run_dir is not None and entry.harness == "set":
            completed.append((entry, run_dir))
    # the regime reference of a window: the BTCUSDT buy-and-hold run on it (any BTCUSDT run carries the same labels)
    regime_of: dict[str, tuple[ev.IntArray, Sequence[str]]] = {}
    for entry, run_dir in completed:
        if symbol_of(entry) == REFERENCE_SYMBOL and entry.strategy == "buy_hold" and entry.window not in regime_of:
            run = RunArtifacts.load(run_dir, lazy=True)
            regime_of[entry.window] = ev.reference_regime(run, REFERENCE_SYMBOL)
            run.release()
    cache = artifacts_dir / "evaluation"
    cache.mkdir(parents=True, exist_ok=True)
    evaluations: list[dict[str, object]] = []
    computed = 0
    for entry, run_dir in completed:
        regime = regime_of.get(entry.window) if entry.step in COIN_STEPS else None
        key = cache_key(run_dir, reps=reps, seed=seed, bootstrap=bootstrap, regime=regime is not None)
        cached = cache / f"{run_dir.name}.json"
        evaluation: dict[str, object] | None = None
        if cached.is_file() and not force:
            stored = json.loads(cached.read_text(encoding="utf-8"))
            if stored.get("cache_key") == key:
                evaluation = stored["evaluation"]
        if evaluation is None:
            evaluation = evaluate_entry(
                entry, run_dir.name, run_dir, regime=regime, reps=reps, seed=seed, bootstrap=bootstrap
            )
            cached.write_text(_dumps({"cache_key": key, "evaluation": evaluation}), encoding="utf-8")
            computed += 1
            say(f"{entry.order:>4}  evaluated  {run_dir.name}")
        evaluations.append(evaluation)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "evaluation.jsonl").open("w", encoding="utf-8") as fh:
        for evaluation in evaluations:
            fh.write(_dumps(evaluation) + "\n")
    write_csv(out_dir / "runs.csv", [run_row(e) for e in evaluations], RUN_COLUMNS)
    for table in ("by_year", "by_regime"):
        rows = [row for e in evaluations for row in label_rows(e, table)]
        write_csv(out_dir / f"{table}.csv", rows, LABEL_COLUMNS)
    write_csv(out_dir / "cross_coin.csv", cross_coin(evaluations))
    cells = pooled(
        evaluations,
        artifacts_dir,
        regime_of=regime_of,
        reps=reps,
        seed=seed,
        bootstrap=bootstrap,
        expected=expected_voting_coins,
    )
    (out_dir / "pooled.json").write_text(
        json.dumps(cells, indent=1, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    ids = [str(record["trial_id"]) for record in log if record.get("event") == "start"]
    (out_dir / "registry_rows.json").write_text(
        json.dumps(registry_rows(registry, ids), indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    if (artifacts_dir / LOG_NAME).is_file():
        shutil.copyfile(artifacts_dir / LOG_NAME, out_dir / "launcher_log.jsonl")
    return {
        "entries": len(entries),
        "completed": len(completed),
        "evaluated_now": computed,
        "pooled_cells": len(cells),
        "regime_windows": sorted(regime_of),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_evaluate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    p.add_argument("--artifacts-dir", type=Path, required=True, help="where e71_run.py wrote the runs and its log")
    p.add_argument("--registry", type=Path, required=True, help="the scratch trial registry of E-71 (read only)")
    p.add_argument("--out", type=Path, required=True, help="the directory of the evidence tables")
    p.add_argument("--reps", type=int, default=DEFAULT_REPS, help="bootstrap replications")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED, help="bootstrap seed")
    p.add_argument("--no-bootstrap", action="store_true", help="leave the intervals out (a quick look)")
    p.add_argument("--force", action="store_true", help="recompute every run, ignoring the cache")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = evaluate_manifest(
            load_manifest(args.manifest),
            artifacts_dir=args.artifacts_dir.resolve(),
            registry=args.registry.resolve(),
            out_dir=args.out,
            reps=args.reps,
            seed=args.seed,
            bootstrap=not args.no_bootstrap,
            force=args.force,
        )
    except (EvaluateError, ev.EvaluationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
