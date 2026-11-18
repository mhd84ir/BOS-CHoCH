"""E-71 Phase 2: the measured effect of the defects that were found and not changed (``docs/e71/defects/README.md``).

A fix that could move a recorded number is not made; the owner receives its measured effect instead
(``docs/E71_PROTOCOL.md`` section 10). Two measurements, both from run artifacts and neither with a code change on
the task branch::

    .venv/bin/python scripts/experiments/e71_defect_effects.py baselines --artifacts-dir A
    .venv/bin/python scripts/experiments/e71_defect_effects.py probe --probe-manifest M --artifacts-dir A --out O
    .venv/bin/python scripts/experiments/e71_defect_effects.py books --artifacts-dir A
    .venv/bin/python scripts/experiments/e71_defect_effects.py exceptions --artifacts-dir A
    .venv/bin/python scripts/experiments/e71_defect_effects.py capacity

* ``baselines`` — what the Phase-1 per-coin runs already show, read from ``docs/e71/evidence/phase1/evaluation.jsonl``
  and, for S4, from the runs themselves. **S1**: the excess records that are exits which filled in full, beside the
  entries the participation cap did cut. **S3**: the opening orders the engine reduced for the leverage limit.
  **S4**: the flatten requests (a halt, a stop, a daily-loss breach) after which the position was still open at the
  next close, that is, a flatten that did not fill and was not asked for again.
* ``probe`` — a probe manifest lists runs made by a patched commit in a detached scratch checkout, each with the
  trial id of its **twin**, the same run of Phase 1 on the unpatched code. For every pair: whether the two equity
  series are the same, the first close at which they differ, and the result, drawdown, Sharpe ratio, fills, halts,
  first halt and the engine's reductions and volatility rejections of both.
* ``books`` — **S4** over the symbol-set runs on the whole universe, which ``baselines`` does not cover: every run of
  the given manifests whose symbols file is the universe's. For each run that records a risk flatten, every flatten
  decision the engine approved is followed to the symbol's next close: a position still open there was not flattened
  and, as the engine stands, is not asked for again. The files are streamed, because a 237-symbol run's per-bar file
  does not fit a table on this machine.
* ``exceptions`` — **S14**: whether the risk engine ever raised. An exception inside ``evaluate`` is a rejected
  decision whose first reason is ``exception:<type>:<text>``, and every intent the engine then answers without
  evaluating it is one whose reason is ``risk_engine_exception_this_bar``; a run's metrics count its rejected
  decisions by the first reason up to its first colon. The command sums those counts over every run the launcher
  completed, names a run that shows either head, and holds the runs against the manifests of ``docs/e71``. It reads
  the committed trial rows (``config/registered_trials*.json``) the same way: a row that carries its run's metrics
  shows an exception or does not, and a row that carries none is named.
* ``capacity`` — **S1** beyond the per-coin runs of ``baselines``: per step and envelope of the Phase-1 evaluation
  rows, the excess records, those that are exits which filled in full, the notional they report as rejected and
  that notional beside what the same runs traded. And what the committed trial rows hold of the two counters the
  defect overstates, ``capacity_limited`` and ``rejected_excess``: a row holds the count and nothing by which an exit
  could be told from an entry. It reads committed files only.

It runs no backtest and reads no market data.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import RunArtifacts
from cts.backtest.result import open_artifact_text
from cts.core.time import format_utc
from cts.research.e71_launcher import LOG_NAME, ROOT, attempts_by_entry, completed_run_dir, read_log

EVALUATION: Final[Path] = ROOT / "docs" / "e71" / "evidence" / "phase1" / "evaluation.jsonl"
OUT_DIR: Final[Path] = ROOT / "docs" / "e71" / "evidence" / "phase2"
#: the manifests whose symbol-set runs ``books`` reads: every book run of E-71 once (the clean rerun repeats four)
BOOK_MANIFESTS: Final[tuple[Path, ...]] = tuple(
    ROOT / "docs" / "e71" / name
    for name in (
        "run_manifest.json",
        "run_manifest_phase3.json",
        "run_manifest_phase4.json",
        "run_manifest_holdout.json",
    )
)
UNIVERSE_FILE: Final[str] = "config/universe_screen.json"
RISK_FLATTEN: Final[str] = "risk_flatten"
COIN_STEPS: Final[tuple[str, ...]] = ("coin", "coin_full_window")
LEVERAGE: Final[str] = "leverage_limit"
ABNORMAL_VOLATILITY: Final[str] = "abnormal_volatility"
#: how a run's metrics count an engine exception: the intent that raised, and every intent then answered unevaluated
ENGINE_EXCEPTION_HEADS: Final[tuple[str, ...]] = ("exception", "risk_engine_exception_this_bar")
MANIFESTS_DIR: Final[Path] = ROOT / "docs" / "e71"
RECORDED_ROWS_DIR: Final[Path] = ROOT / "config"
#: two equity series are the same when no close differs by more than this many USD
SAME_EQUITY_USD: Final[float] = 1e-9

RunDir = Callable[[str], Path | None]


class EffectError(RuntimeError):
    """The evidence or the artifacts do not allow the measurement."""


def _strategy(entry: Mapping[str, Any]) -> str:
    variant = str(entry.get("variant", ""))
    return str(entry["strategy"]) if variant in ("", "default") else f"{entry['strategy']}/{variant}"


# --------------------------------------------------------------------------------------
# what the baselines show
# --------------------------------------------------------------------------------------


def excess_by_envelope(evaluations: Sequence[Mapping[str, Any]]) -> list[dict[str, object]]:
    """S1: per envelope, the excess records of the per-coin runs, split into entries the cap cut and exits that
    filled in full and were logged as cut."""
    rows: dict[str, dict[str, Any]] = {}
    for e in evaluations:
        excess = e["excess"]
        row = rows.setdefault(
            str(e["entry"]["envelope"]),
            {
                "envelope": e["entry"]["envelope"],
                "runs": 0,
                "runs_with_records": 0,
                "records": 0,
                "entries_cut": 0,
                "exits_filled_in_full": 0,
                "usd_logged_as_rejected_on_exits": 0.0,
            },
        )
        row["runs"] += 1
        row["runs_with_records"] += int(excess["records"] > 0)
        row["records"] += int(excess["records"])
        row["entries_cut"] += int(excess["entries_cut"])
        row["exits_filled_in_full"] += int(excess["exits_filled_in_full"])
        row["usd_logged_as_rejected_on_exits"] += float(excess["notional_logged_as_rejected_on_exits_usd"])
    return [rows[key] for key in sorted(rows)]


def leverage_reductions(evaluations: Sequence[Mapping[str, Any]]) -> list[dict[str, object]]:
    """S3: per envelope and strategy, the runs in which the engine reduced an order for the leverage limit, the
    reductions and the fills they are a part of."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for e in evaluations:
        key = (str(e["entry"]["envelope"]), _strategy(e["entry"]))
        row = rows.setdefault(
            key,
            {"envelope": key[0], "strategy": key[1], "runs": 0, "runs_with_reductions": 0, "reductions": 0, "fills": 0},
        )
        reduced = int(e["counts"]["approved_reductions"].get(LEVERAGE, 0))
        row["runs"] += 1
        row["runs_with_reductions"] += int(reduced > 0)
        row["reductions"] += reduced
        row["fills"] += int(e["counts"]["fills"])
    return [rows[key] for key in sorted(rows)]


def unfilled_flattens(close_times: Sequence[int], quantity: Sequence[float], requests: Sequence[int]) -> list[int]:
    """The flatten requests after which the position was still open: a flatten asked at a close fills at the next
    open, so the position must be flat at the next close. A request at the last close has no next close and is not
    counted; a request made while flat has nothing to fill."""
    index = {int(t): i for i, t in enumerate(close_times)}
    stuck: list[int] = []
    for request in requests:
        i = index.get(int(request))
        if i is not None and i + 1 < len(quantity) and quantity[i] != 0.0 and quantity[i + 1] != 0.0:
            stuck.append(int(request))
    return stuck


def flattens_of_the_baselines(evaluations: Sequence[Mapping[str, Any]], run_dir: RunDir) -> dict[str, object]:
    """S4 over the per-coin runs that record a halt, a stop or a daily-loss breach."""
    checked = requests = 0
    found: list[dict[str, object]] = []
    for e in evaluations:
        risk = e["risk"]
        times = sorted({*risk["halt_times_ms"], *risk["stop_times_ms"], *risk["daily_loss_times_ms"]})
        if not times:
            continue
        trial_id, symbol = str(e["trial_id"]), str(e["entry"]["symbol"])
        path = run_dir(trial_id)
        if path is None:
            raise EffectError(f"{trial_id}: evaluated, but its run is not in the artifacts directory")
        run = RunArtifacts.load(path, lazy=True)
        rows = run.per_bar_by_symbol().get(symbol)
        if not rows:
            raise EffectError(f"{trial_id}: no per-bar row of {symbol}")
        stuck = unfilled_flattens([r.close_time_ms for r in rows], [r.position_quantity for r in rows], times)
        run.release()
        checked += 1
        requests += len(times)
        if stuck:
            found.append(
                {"trial_id": trial_id, "requests": len(times), "not_filled_utc": [format_utc(t) for t in stuck]}
            )
    return {
        "runs_with_a_flatten_request": checked,
        "flatten_requests": requests,
        "runs_with_a_flatten_not_filled": len(found),
        "not_filled": found,
    }


def baselines(evaluations: Sequence[Mapping[str, Any]], run_dir: RunDir) -> dict[str, object]:
    coin = [e for e in evaluations if e["entry"]["step"] in COIN_STEPS]
    return {
        "source": "docs/e71/evidence/phase1/evaluation.jsonl",
        "runs": len(coin),
        "s1_excess_records": excess_by_envelope(coin),
        "s3_leverage_reductions": leverage_reductions(coin),
        "s4_flattens": flattens_of_the_baselines(coin, run_dir),
    }


# --------------------------------------------------------------------------------------
# S4 over the symbol-set runs
# --------------------------------------------------------------------------------------


def flattens_of_a_set_run(run_dir: Path) -> dict[str, object]:
    """S4 in one symbol-set run: the approved risk-flatten decisions and those whose position was still open at the
    symbol's next close. Two passes over the run's files, a line at a time."""
    requests: set[tuple[str, int]] = set()
    with open_artifact_text(run_dir / "decisions.jsonl") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("source") == RISK_FLATTEN and row.get("approved"):
                requests.add((str(row["symbol"]), int(row["decision_time_ms"])))
    previous: dict[str, tuple[int, bool]] = {}
    stuck: list[dict[str, object]] = []
    with open_artifact_text(run_dir / "per_bar.csv", newline="") as fh:
        for row in csv.DictReader(fh):
            symbol, close, held = row["symbol"], int(row["close_time_ms"]), float(row["position_quantity"]) != 0.0
            before = previous.get(symbol)
            if before is not None and before[1] and held and (symbol, before[0]) in requests:
                stuck.append(
                    {"symbol": symbol, "asked_utc": format_utc(before[0]), "still_open_utc": format_utc(close)}
                )
            previous[symbol] = (close, held)
    return {"flatten_requests": len(requests), "not_filled": stuck}


def flattens_of_the_books(manifests: Sequence[Mapping[str, Any]], run_dir: RunDir) -> dict[str, object]:
    """S4 over every run of the manifests on the whole universe. A run that is not complete is named and not read."""
    rows: list[dict[str, object]] = []
    missing: list[str] = []
    book_runs = requests = runs_not_filled = not_filled = 0
    for manifest in manifests:
        for entry in manifest["runs"]:
            if entry.get("symbols_file") != UNIVERSE_FILE:
                continue
            trial_id = str(entry["trial_id"])
            path = run_dir(trial_id)
            if path is None:
                if entry.get("condition") is None:  # a conditional entry that did not run is not a missing run
                    missing.append(trial_id)
                continue
            book_runs += 1
            metrics = _metrics(path)
            if not int(metrics.get("risk_flatten_decisions") or 0):
                continue
            found = flattens_of_a_set_run(path)
            stuck = found["not_filled"]
            assert isinstance(stuck, list)
            requests += int(str(found["flatten_requests"]))
            not_filled += len(stuck)
            runs_not_filled += bool(stuck)
            rows.append(
                {
                    "trial_id": trial_id,
                    "strategy": _strategy(entry),
                    "halts": int(metrics.get("halts") or 0),
                    "stopped": bool(metrics.get("stopped")),
                    **found,
                }
            )
    return {
        "book_runs": book_runs,
        "runs_with_a_risk_flatten": len(rows),
        "flatten_requests": requests,
        "runs_with_a_flatten_not_filled": runs_not_filled,
        "flattens_not_filled": not_filled,
        "runs": rows,
        "missing_runs": sorted(missing),
    }


# --------------------------------------------------------------------------------------
# S14: did the engine ever raise?
# --------------------------------------------------------------------------------------


def rejections_by_head(metrics: Mapping[str, Any]) -> dict[str, int] | None:
    """A run's rejected decisions by the first reason up to its first colon; ``None`` when its metrics hold no such
    count (they are then silent about an exception, which is not the same as showing none)."""
    reasons = metrics.get("rejection_reasons")
    if not isinstance(reasons, Mapping):
        return None
    heads: dict[str, int] = {}
    for reason, count in reasons.items():
        head = str(reason).split(":")[0]
        heads[head] = heads.get(head, 0) + int(count)
    return heads


def _engine_exceptions(heads: Mapping[str, int]) -> dict[str, int]:
    return {head: heads[head] for head in ENGINE_EXCEPTION_HEADS if heads.get(head)}


def _row_metrics(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """A committed trial row's metrics: the mapping ``metrics`` or the JSON text ``metrics_json`` (the decision rows
    carry only the text); ``None`` when the row has neither, as a run that did not complete."""
    metrics = row.get("metrics")
    if not isinstance(metrics, Mapping) and isinstance(row.get("metrics_json"), str):
        metrics = json.loads(row["metrics_json"])
    return metrics if isinstance(metrics, Mapping) else None


def exceptions_of_the_runs(
    trial_ids: Sequence[str], run_dir: RunDir, manifests: Mapping[str, Mapping[str, Any]]
) -> dict[str, object]:
    """S14 over the runs ``trial_ids`` (every trial the launcher's log names). A trial with no completed run is named
    and not read. ``manifests`` (by file name) are held against the runs: an entry with no completed run is missing
    unless it is a conditional entry that did not run."""
    heads: dict[str, int] = {}
    raised: list[dict[str, object]] = []
    silent: list[str] = []
    not_completed: list[str] = []
    completed: set[str] = set()
    decisions = rejected = 0
    for trial_id in sorted(trial_ids):
        path = run_dir(trial_id)
        if path is None:
            not_completed.append(trial_id)
            continue
        completed.add(trial_id)
        metrics = _metrics(path)
        decisions += int(metrics.get("decisions") or 0)
        rejected += int(metrics.get("rejected_decisions") or 0)
        of_run = rejections_by_head(metrics)
        if of_run is None:
            silent.append(trial_id)
            continue
        for head, count in of_run.items():
            heads[head] = heads.get(head, 0) + count
        found = _engine_exceptions(of_run)
        if found:
            raised.append({"trial_id": trial_id, **found})
    listed: set[str] = set()
    by_manifest: dict[str, dict[str, object]] = {}
    for name, manifest in sorted(manifests.items()):
        entries = [(str(e["trial_id"]), e.get("condition") is not None) for e in manifest["runs"]]
        listed |= {trial_id for trial_id, _ in entries}
        by_manifest[name] = {
            "entries": len(entries),
            "completed": sum(1 for trial_id, _ in entries if trial_id in completed),
            "conditional_not_run": sum(1 for trial_id, cond in entries if cond and trial_id not in completed),
            "missing": sorted(trial_id for trial_id, cond in entries if not cond and trial_id not in completed),
        }
    outside: dict[str, int] = {}
    for trial_id in sorted(completed - listed):
        group = "-".join(trial_id.split("-")[:3])
        outside[group] = outside.get(group, 0) + 1
    return {
        "runs": len(completed),
        "decisions": decisions,
        "rejected_decisions": rejected,
        "rejections_by_head": dict(sorted(heads.items())),
        "runs_with_an_engine_exception": raised,
        "runs_without_rejection_counts": silent,
        "not_completed": not_completed,
        "manifests": by_manifest,
        "completed_outside_the_manifests": outside,
    }


def exceptions_of_the_recorded_rows(paths: Sequence[Path]) -> dict[str, object]:
    """S14 as the committed trial rows show it. A row holds its run's metrics as ``metrics`` or as the JSON text
    ``metrics_json``; a row whose metrics hold no rejection counts, or that has none (a run that did not complete), is
    named with its status."""
    files: dict[str, dict[str, int]] = {}
    rows_total = with_counts = 0
    raised: list[dict[str, object]] = []
    silent: list[dict[str, object]] = []
    for path in sorted(paths):
        rows = json.loads(path.read_text(encoding="utf-8"))["trials"]
        of_file = {"rows": len(rows), "with_rejection_counts": 0, "with_an_engine_exception": 0}
        for row in rows:
            metrics = _row_metrics(row)
            heads = rejections_by_head(metrics) if metrics is not None else None
            if heads is None:
                silent.append({"file": path.name, "trial_id": row["trial_id"], "status": row.get("status")})
                continue
            of_file["with_rejection_counts"] += 1
            found = _engine_exceptions(heads)
            if found:
                of_file["with_an_engine_exception"] += 1
                raised.append({"file": path.name, "trial_id": row["trial_id"], **found})
        rows_total += len(rows)
        with_counts += of_file["with_rejection_counts"]
        files[path.name] = of_file
    return {
        "rows": rows_total,
        "with_rejection_counts": with_counts,
        "rows_with_an_engine_exception": raised,
        "rows_without_rejection_counts": silent,
        "files": files,
    }


def engine_exceptions(
    trial_ids: Sequence[str], run_dir: RunDir, manifests: Mapping[str, Mapping[str, Any]], row_files: Sequence[Path]
) -> dict[str, object]:
    return {
        "engine_exception_heads": list(ENGINE_EXCEPTION_HEADS),
        "runs_of_e71": exceptions_of_the_runs(trial_ids, run_dir, manifests),
        "recorded_rows": exceptions_of_the_recorded_rows(row_files),
    }


# --------------------------------------------------------------------------------------
# S1: what the capacity counters hold
# --------------------------------------------------------------------------------------


def excess_by_step(evaluations: Sequence[Mapping[str, Any]]) -> list[dict[str, object]]:
    """S1 over every kind of run of the evaluation rows (:func:`excess_by_envelope` reads the per-coin runs): per
    step and envelope, the excess records, those that are exits which filled in full, the notional those report as
    rejected, that notional as a share of what the same runs traded, and the run in which that share is largest."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for e in evaluations:
        excess, entry = e["excess"], e["entry"]
        key = (str(entry["step"]), str(entry.get("envelope", "")))
        row = rows.setdefault(
            key,
            {
                "step": key[0],
                "envelope": key[1],
                "runs": 0,
                "runs_with_records": 0,
                "runs_with_exits": 0,
                "records": 0,
                "entries_cut": 0,
                "exits_filled_in_full": 0,
                "usd_logged_as_rejected_on_exits": 0.0,
                "traded_notional_usd": 0.0,
                "largest_share": None,
            },
        )
        on_exits = float(excess["notional_logged_as_rejected_on_exits_usd"])
        traded = float(e["traded_notional_usd"])
        row["runs"] += 1
        row["runs_with_records"] += int(excess["records"] > 0)
        row["runs_with_exits"] += int(excess["exits_filled_in_full"] > 0)
        row["records"] += int(excess["records"])
        row["entries_cut"] += int(excess["entries_cut"])
        row["exits_filled_in_full"] += int(excess["exits_filled_in_full"])
        row["usd_logged_as_rejected_on_exits"] += on_exits
        row["traded_notional_usd"] += traded
        share = on_exits / traded if traded > 0 else 0.0
        if share > 0 and (row["largest_share"] is None or share > row["largest_share"]["share"]):
            row["largest_share"] = {"trial_id": str(e["trial_id"]), "share": share}
    out: list[dict[str, object]] = []
    for key in sorted(rows):
        row = rows[key]
        traded = row["traded_notional_usd"]
        row["share_of_traded_notional"] = row["usd_logged_as_rejected_on_exits"] / traded if traded > 0 else 0.0
        out.append(row)
    return out


def capacity_of_the_recorded_rows(paths: Sequence[Path]) -> dict[str, object]:
    """S1 and the committed trial rows: how many carry ``capacity_limited``, how many of those are flagged, the
    excess records they count, and the flagged rows of validation-reading runs. A row holds the count and nothing by
    which an exit that filled in full could be told from an entry the cap cut. A row without the flag is named."""
    keys = ("rows", "with_the_flag", "capacity_limited", "rejected_excess", "capacity_limited_reading_validation")
    files: dict[str, dict[str, int]] = {}
    silent: list[dict[str, object]] = []
    for path in sorted(paths):
        rows = json.loads(path.read_text(encoding="utf-8"))["trials"]
        of_file = dict.fromkeys(keys, 0)
        of_file["rows"] = len(rows)
        for row in rows:
            metrics = _row_metrics(row)
            if metrics is None or "capacity_limited" not in metrics:
                silent.append({"file": path.name, "trial_id": row["trial_id"], "status": row.get("status")})
                continue
            flagged = bool(metrics["capacity_limited"])
            of_file["with_the_flag"] += 1
            of_file["capacity_limited"] += int(flagged)
            of_file["rejected_excess"] += int(metrics.get("rejected_excess") or 0)
            of_file["capacity_limited_reading_validation"] += int(flagged and bool(row.get("reads_validation")))
        files[path.name] = of_file
    totals: dict[str, object] = {key: sum(of_file[key] for of_file in files.values()) for key in keys}
    return {**totals, "rows_without_the_flag": silent, "files": files}


def capacity_counters(evaluations: Sequence[Mapping[str, Any]], row_files: Sequence[Path]) -> dict[str, object]:
    return {
        "runs_of_phase1": excess_by_step(evaluations),
        "recorded_rows": capacity_of_the_recorded_rows(row_files),
    }


# --------------------------------------------------------------------------------------
# a probe against its twins
# --------------------------------------------------------------------------------------


def _metrics(run_dir: Path) -> dict[str, Any]:
    loaded = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise EffectError(f"{run_dir}: metrics.json is not an object")
    return loaded


def _first_halt(run_dir: Path) -> str | None:
    for event in ev.risk_events(run_dir):
        if event.kind in (ev.HALT, ev.STOP):
            return format_utc(event.ts_ms)
    return None


def compare_pair(twin_dir: Path, probe_dir: Path) -> dict[str, object]:
    """One pair: the Phase-1 run (first of every two values) and the same run on the probe commit (second)."""
    twin, probe = RunArtifacts.load(twin_dir, lazy=True), RunArtifacts.load(probe_dir, lazy=True)
    same_closes = twin.close_times.tolist() == probe.close_times.tolist()
    if same_closes:
        differing = np.flatnonzero(np.abs(twin.equity - probe.equity) > SAME_EQUITY_USD)
        first = None if differing.size == 0 else format_utc(int(twin.close_times[int(differing[0])]))
    else:
        first = "the closes differ"
    metrics = (_metrics(twin_dir), _metrics(probe_dir))
    sharpe = tuple(
        float(ev.series_stats(ev.run_returns(run), run.close_times, additive=False).sharpe_naive)
        for run in (twin, probe)
    )
    row: dict[str, object] = {
        "identical": first is None,
        "first_difference_utc": first,
        "net_return": [float(m["net_return"]) for m in metrics],
        "max_drawdown": [float(m["max_drawdown_fraction"]) for m in metrics],
        "sharpe": list(sharpe),
        "fills": [int(m["fills"]) for m in metrics],
        "halts": [int(m["halts"]) for m in metrics],
        "first_halt_utc": [_first_halt(twin_dir), _first_halt(probe_dir)],
        "leverage_reductions": [int((m.get("approved_reductions") or {}).get(LEVERAGE, 0)) for m in metrics],
        "abnormal_volatility_rejections": [
            int((m.get("rejection_reasons") or {}).get(ABNORMAL_VOLATILITY, 0)) for m in metrics
        ],
    }
    twin.release()
    probe.release()
    return row


def compare_probe(manifest: Mapping[str, Any], run_dir: RunDir) -> dict[str, object]:
    """Every pair of a probe manifest. A pair with a run that is not complete is listed as missing and not compared."""
    pairs: list[dict[str, object]] = []
    missing: list[str] = []
    for entry in manifest["runs"]:
        probe_dir, twin_dir = run_dir(str(entry["trial_id"])), run_dir(str(entry["twin"]))
        if probe_dir is None or twin_dir is None:
            missing += [str(t) for t, d in ((entry["trial_id"], probe_dir), (entry["twin"], twin_dir)) if d is None]
            continue
        pairs.append(
            {
                "symbol": Path(str(entry["symbols_file"])).stem,
                "strategy": _strategy(entry),
                "twin": entry["twin"],
                "probe": entry["trial_id"],
                **compare_pair(twin_dir, probe_dir),
            }
        )
    return {
        "probe": manifest["probe"],
        "pairs": pairs,
        "changed": sum(1 for p in pairs if not p["identical"]),
        "missing_runs": sorted(missing),
    }


# --------------------------------------------------------------------------------------
# the command line
# --------------------------------------------------------------------------------------


def _run_dir(artifacts_dir: Path) -> RunDir:
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    return lambda trial_id: completed_run_dir(trial_id, attempts, artifacts_dir)


def _write(path: Path, document: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_defect_effects", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="command", required=True)
    base = sub.add_parser("baselines", help="S1, S3 and S4 as the Phase-1 per-coin runs show them")
    base.add_argument("--evaluation", type=Path, default=EVALUATION)
    base.add_argument("--artifacts-dir", type=Path, required=True)
    base.add_argument("--out", type=Path, default=OUT_DIR / "baselines.json")
    probe = sub.add_parser("probe", help="the runs of a probe manifest against their Phase-1 twins")
    probe.add_argument("--probe-manifest", type=Path, required=True)
    probe.add_argument("--artifacts-dir", type=Path, required=True)
    probe.add_argument("--out", type=Path, required=True)
    books = sub.add_parser("books", help="S4 over the symbol-set runs on the whole universe")
    books.add_argument("--manifest", type=Path, action="append", help="a manifest to read (default: the four of E-71)")
    books.add_argument("--artifacts-dir", type=Path, required=True)
    books.add_argument("--out", type=Path, default=OUT_DIR / "s4_books.json")
    raised = sub.add_parser("exceptions", help="S14: whether the risk engine raised in a run or in a recorded row")
    raised.add_argument("--manifest", type=Path, action="append", help="a manifest to hold the runs against")
    raised.add_argument("--rows", type=Path, action="append", help="a file of recorded trial rows to read")
    raised.add_argument("--artifacts-dir", type=Path, required=True)
    raised.add_argument("--out", type=Path, default=OUT_DIR / "s14_exceptions.json")
    capacity = sub.add_parser("capacity", help="S1: what the capacity counters hold, in the runs and the recorded rows")
    capacity.add_argument("--evaluation", type=Path, default=EVALUATION)
    capacity.add_argument("--rows", type=Path, action="append", help="a file of recorded trial rows to read")
    capacity.add_argument("--out", type=Path, default=OUT_DIR / "s1_capacity.json")
    return p


def _capacity(args: argparse.Namespace) -> tuple[dict[str, object], dict[str, object]]:
    lines = args.evaluation.read_text(encoding="utf-8").splitlines()
    rows = args.rows or sorted(RECORDED_ROWS_DIR.glob("registered_trials*.json"))
    document = capacity_counters([json.loads(line) for line in lines if line.strip()], rows)
    of_rows = document["recorded_rows"]
    assert isinstance(of_rows, dict)
    summary: dict[str, object] = {
        "runs_of_phase1": document["runs_of_phase1"],
        "recorded_rows": {k: v for k, v in of_rows.items() if k != "files"},
    }
    return document, summary


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary: dict[str, object]
    if args.command == "capacity":  # the one command that reads no run: committed files only
        try:
            document, summary = _capacity(args)
        except (OSError, KeyError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        _write(args.out, document)
        print(json.dumps(summary, indent=1, default=str))
        return 0
    run_dir = _run_dir(args.artifacts_dir.resolve())
    try:
        if args.command == "exceptions":
            paths = args.manifest or sorted(MANIFESTS_DIR.glob("run_manifest*.json"))
            rows = args.rows or sorted(RECORDED_ROWS_DIR.glob("registered_trials*.json"))
            trial_ids = sorted(attempts_by_entry(read_log(args.artifacts_dir.resolve() / LOG_NAME)))
            manifests = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}
            document = engine_exceptions(trial_ids, run_dir, manifests, rows)
            of_runs, of_rows = document["runs_of_e71"], document["recorded_rows"]
            assert isinstance(of_runs, dict) and isinstance(of_rows, dict)
            summary = {
                "runs_of_e71": {k: v for k, v in of_runs.items() if k != "manifests"},
                "recorded_rows": {k: v for k, v in of_rows.items() if k != "files"},
            }
        elif args.command == "baselines":
            lines = args.evaluation.read_text(encoding="utf-8").splitlines()
            document = baselines([json.loads(line) for line in lines if line.strip()], run_dir)
            summary = {"runs": document["runs"], "s4": document["s4_flattens"]}
        elif args.command == "books":
            paths = args.manifest or list(BOOK_MANIFESTS)
            document = flattens_of_the_books([json.loads(p.read_text(encoding="utf-8")) for p in paths], run_dir)
            summary = {k: v for k, v in document.items() if k != "runs"}
        else:
            manifest = json.loads(args.probe_manifest.read_text(encoding="utf-8"))
            document = compare_probe(manifest, run_dir)
            summary = {k: document[k] for k in ("probe", "changed", "missing_runs")}
            summary["pairs"] = len(document["pairs"])  # type: ignore[arg-type]
    except (EffectError, OSError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _write(args.out, document)
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
