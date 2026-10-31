"""E-50: what one run's artifacts cost in memory — the per-bar table as columns against the former record list, and
the lazy load → H3 analysis → release cycle the campaign runner performs per trial. Reads a run directory only (no
market data). Resident-set figures are ``ru_maxrss`` high-water marks of this process (so each step's figure is the
growth of the high-water mark, measured on a fresh interpreter per step when ``--step`` is given, and an undercount
when the machine swaps); the traced figures are ``tracemalloc``'s current and peak Python allocations, which see the
retained objects directly but slow the parse several-fold (``--no-trace`` for the timings). Megabytes are decimal::

    PYTHONPATH=<checkout> python docs/HYPOTHESIS_H3_calibration/e50_measure_load.py <run dir> [--reps 200] \\
        [--step table|records|analysis|all] [--no-trace]
"""

from __future__ import annotations

import argparse
import csv
import resource
import sys
import time
import tracemalloc
from pathlib import Path

from cts.analytics.artifacts import PerBarRecord, PerBarTable, RunArtifacts
from cts.analytics.h3 import analyze_h3_run

MB = 10**6  # decimal megabytes, as the /usr/bin/time figures of e49_memory.txt and e50_runner_memory.txt are quoted


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / MB


def records_as_the_list_was_read(path: Path) -> list[PerBarRecord]:
    """The reader of ``per_bar.csv`` before E-50 (a dictionary per row, then a record per row)."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [
        PerBarRecord(
            close_time_ms=int(r["close_time_ms"]),
            symbol=r["symbol"],
            strategy_id=r["strategy_id"],
            regime=r["regime"],
            target_direction=r["target_direction"],
            position_quantity=float(r["position_quantity"]),
            equity_usd=float(r["equity_usd"]),
            close_usd=float(r.get("close_usd") or "nan"),
        )
        for r in rows
    ]


def traced() -> tuple[float, float]:
    if not tracemalloc.is_tracing():
        return (float("nan"), float("nan"))
    current, peak = tracemalloc.get_traced_memory()
    return current / MB, peak / MB


def step_table(run_dir: Path) -> None:
    rss0, (tr0, _) = rss_mb(), traced()
    t0 = time.perf_counter()
    table = PerBarTable.from_csv(run_dir / "per_bar.csv")
    dt = time.perf_counter() - t0
    tr1, peak = traced()
    per_row = table.nbytes / max(len(table), 1)
    print(
        f"table    {len(table):>9,} rows  {dt:6.2f} s  arrays {table.nbytes / MB:7.1f} MB ({per_row:.1f} B/row)"
        f"  max RSS +{rss_mb() - rss0:.0f} MB  traced +{tr1 - tr0:.0f} MB (peak +{peak - tr0:.0f} MB)"
    )
    t0 = time.perf_counter()
    n = sum(1 for _ in table)
    print(f"         one full iteration over {n:,} records: {time.perf_counter() - t0:.2f} s")


def step_records(run_dir: Path) -> None:
    rss0, (tr0, _) = rss_mb(), traced()
    t0 = time.perf_counter()
    records = records_as_the_list_was_read(run_dir / "per_bar.csv")
    dt = time.perf_counter() - t0
    tr1, peak = traced()
    per_row = (tr1 - tr0) * MB / max(len(records), 1)
    print(
        f"records  {len(records):>9,} rows  {dt:6.2f} s  (the reader before E-50)"
        f"  max RSS +{rss_mb() - rss0:.0f} MB  traced +{tr1 - tr0:.0f} MB kept ({per_row:.0f} B/row),"
        f" peak +{peak - tr0:.0f} MB"
    )


def step_analysis(run_dir: Path, reps: int) -> None:
    rss0, (tr0, _) = rss_mb(), traced()
    t0 = time.perf_counter()
    run = RunArtifacts.load(run_dir, lazy=True)
    t_lazy = time.perf_counter() - t0
    tr_lazy, _ = traced()
    print(f"lazy load {t_lazy:5.2f} s  traced +{tr_lazy - tr0:.0f} MB  loaded={run.loaded}  {run.bars:,} closes")
    t0 = time.perf_counter()
    h = analyze_h3_run(run, reps=reps, seed=20261017)
    t_an = time.perf_counter() - t0
    tr_an, peak_an = traced()
    rss_an = rss_mb()
    print(
        f"analysis  {t_an:5.1f} s  reps={reps}  max RSS +{rss_an - rss0:.0f} MB  traced +{tr_an - tr0:.0f} MB"
        f" (peak +{peak_an - tr0:.0f} MB)  loaded={run.loaded}  Sharpe {h.analysis.metrics.sharpe_naive:.3f}"
    )
    run.release()
    tr_rel, _ = traced()
    print(f"release   traced +{tr_rel - tr0:.0f} MB kept (the H3RunAnalysis and the released run)  loaded={run.loaded}")


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_dir", type=Path)
    p.add_argument("--reps", type=int, default=200)
    p.add_argument("--step", choices=["table", "records", "analysis", "all"], default="all")
    p.add_argument("--no-trace", action="store_true")
    args = p.parse_args(argv)
    if not args.no_trace:
        tracemalloc.start()
    print(f"{args.run_dir.name}: RSS at start {rss_mb():.0f} MB")
    if args.step in ("table", "all"):
        step_table(args.run_dir)
    if args.step in ("records", "all"):
        step_records(args.run_dir)
    if args.step in ("analysis", "all"):
        step_analysis(args.run_dir, args.reps)
    print(f"max RSS at end {rss_mb():.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
