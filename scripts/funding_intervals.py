"""Funding-interval facts per symbol from silver funding → ``docs/funding_intervals.json`` and a table (E-42 item 5).

Usage (from the repository root)::

    uv run python scripts/funding_intervals.py --symbols-file config/universe_screen.json \\
        --out docs/funding_intervals.json --markdown docs/funding_intervals.md

For every symbol: the distinct declared ``funding_interval_hours`` values (empty in files from before
the column existed) with the first and last settlement carrying each value, the change instants
(declared value *and* observed spacing between consecutive nominal settlements), and the counts.
The H3 signal window is time-based, so a change from 8-hour to 4-hour funding changes how many
settlements fall in a window; this table is the record of where that happens.

No forward data (E-73): the script reads every silver funding month of a symbol without the loader, so a month
whose last day is after the test split's end (``config/splits.json``, 2026-10-15) is refused by its directory's name,
for every symbol, before any file is read: the command prints one line ``refused: …`` on stderr, writes nothing and
exits 3. So the last funding month it may read is 2026-09.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.backtest.splits import ForwardDataError, require_before_forward  # noqa: E402
from cts.core.time import MS_PER_HOUR, format_utc, month_bounds_ms  # noqa: E402
from cts.data.binance_vision import Dataset, utc_now_iso  # noqa: E402
from cts.data.bronze import layer_dir  # noqa: E402
from cts.data.symbol_universe import read_symbol_list  # noqa: E402


def _runs(values: list[Any], times: list[int]) -> list[dict[str, Any]]:
    """Consecutive runs of equal values: ``[{value, first_utc, last_utc, n}]``."""
    runs: list[dict[str, Any]] = []
    for v, t in zip(values, times, strict=True):
        if runs and runs[-1]["value"] == v:
            runs[-1]["last_utc"] = format_utc(t)
            runs[-1]["n"] += 1
        else:
            runs.append({"value": v, "first_utc": format_utc(t), "last_utc": format_utc(t), "n": 1})
    return runs


def funding_month_paths(data_dir: Path, symbol: str) -> list[Path]:
    """The symbol's silver funding month files; a month whose last day is after the test split's end raises
    :class:`~cts.backtest.splits.ForwardDataError` by its directory's name, before any file is read (E-73)."""
    paths = sorted(layer_dir(data_dir, "silver", symbol, Dataset.FUNDING_RATE, None).glob("*/data.parquet"))
    for path in paths:
        month = path.parent.name
        require_before_forward(*month_bounds_ms(month), what=f"silver month {month} of {symbol} fundingRate")
    return paths


def symbol_intervals(data_dir: Path, symbol: str, *, min_run: int = 3) -> dict[str, Any] | None:
    paths = funding_month_paths(data_dir, symbol)
    if not paths:
        return None
    df = (
        pl.scan_parquet([str(p) for p in paths])
        .filter(~pl.col("quality_flags").str.contains("duplicate"))
        .select("nominal_funding_time_ms", "funding_interval_hours", "interval_from_prev_ms")
        .sort("nominal_funding_time_ms")
        .collect()
    )
    if df.is_empty():
        return None
    times = [int(t) for t in df["nominal_funding_time_ms"].to_list()]
    declared = [None if v is None else int(v) for v in df["funding_interval_hours"].to_list()]
    observed_h = [None if v is None else round(int(v) / MS_PER_HOUR, 2) for v in df["interval_from_prev_ms"].to_list()]
    declared_runs = _runs(declared, times)
    observed_runs = [r for r in _runs(observed_h[1:], times[1:]) if r["n"] >= min_run]
    declared_changes = [
        {"at_utc": b["first_utc"], "from": a["value"], "to": b["value"]}
        for a, b in zip(declared_runs, declared_runs[1:], strict=False)
    ]
    observed_changes = [
        {"at_utc": b["first_utc"], "from_hours": a["value"], "to_hours": b["value"]}
        for a, b in zip(observed_runs, observed_runs[1:], strict=False)
    ]
    short_anomalies = sum(1 for r in _runs(observed_h[1:], times[1:]) if r["n"] < min_run)
    return {
        "settlements": len(times),
        "first_utc": format_utc(times[0]),
        "last_utc": format_utc(times[-1]),
        "declared_values": sorted({v for v in declared if v is not None}),
        "declared_null": sum(1 for v in declared if v is None),
        "declared_changes": declared_changes,
        "observed_spacing_hours": sorted({r["value"] for r in observed_runs if r["value"] is not None}),
        "observed_changes": observed_changes,
        "observed_runs_shorter_than_min_run": short_anomalies,
        "declared_vs_observed_disagree": any(
            d is not None and o is not None and abs(d - o) > 1e-9
            for d, o in zip(declared[1:], observed_h[1:], strict=True)
        ),
    }


def markdown_table(facts: dict[str, dict[str, Any]]) -> str:
    lines = [
        "| symbol | settlements | first | last | declared interval (h) | declared change(s) | observed spacing (h) "
        "| observed change(s) |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for symbol, f in facts.items():
        dch = "; ".join(f"{c['from']}→{c['to']} @ {c['at_utc'][:16]}Z" for c in f["declared_changes"]) or "—"
        och = (
            "; ".join(f"{c['from_hours']}→{c['to_hours']} @ {c['at_utc'][:16]}Z" for c in f["observed_changes"]) or "—"
        )
        declared = ", ".join(str(v) for v in f["declared_values"]) + (
            f" (+{f['declared_null']} null)" if f["declared_null"] else ""
        )
        lines.append(
            f"| {symbol} | {f['settlements']} | {f['first_utc'][:10]} | {f['last_utc'][:10]} | {declared} | {dch} | "
            f"{', '.join(str(v) for v in f['observed_spacing_hours'])} | {och} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbols-file", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--min-run", type=int, default=3, help="observed-spacing runs shorter than this are anomalies")
    parser.add_argument("--out", type=Path, default=Path("docs") / "funding_intervals.json")
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)

    symbols = read_symbol_list(args.symbols_file)
    try:
        for symbol in symbols:  # E-73: every symbol's months, before any file is read
            funding_month_paths(args.data_dir, symbol)
    except ForwardDataError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    facts: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for symbol in symbols:
        f = symbol_intervals(args.data_dir, symbol, min_run=args.min_run)
        if f is None:
            missing.append(symbol)
        else:
            facts[symbol] = f
    changed = {s: f for s, f in facts.items() if f["declared_changes"] or f["observed_changes"]}
    doc = {
        "generated_utc": utc_now_iso(),
        "min_run": args.min_run,
        "symbols": len(facts),
        "symbols_without_funding_data": missing,
        "symbols_with_interval_changes": sorted(changed),
        "symbols_declared_vs_observed_disagree": sorted(
            s for s, f in facts.items() if f["declared_vs_observed_disagree"]
        ),
        "declared_values_histogram": {
            str(v): sum(1 for f in facts.values() if v in f["declared_values"])
            for v in sorted({v for f in facts.values() for v in f["declared_values"]})
        },
        "per_symbol": facts,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    table = markdown_table(changed)
    if args.markdown is not None:
        args.markdown.write_text(table)
    print(table)
    print(
        f"{args.out}: {len(facts)} symbols, {len(changed)} with interval changes, "
        f"{len(doc['symbols_declared_vs_observed_disagree'])} where declared and observed disagree, "
        f"{len(missing)} without funding data"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
