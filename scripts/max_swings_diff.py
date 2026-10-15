"""Diff BOS/CHoCH events between two ``max_swings`` settings (plan task E-05a / E-05b).

``max_swings`` caps the stored pivot arrays (Pine ``f_trim_swings``).  Because
``_pick_high``/``_pick_low`` only look at pivots after the current leg origin,
the cap can only change events when more than ``max_swings`` pivots formed since
the leg began.  This script measures whether that ever happens on a set of CSVs
by running the engine with two values and diffing the event lists.

Usage::

    uv run python scripts/max_swings_diff.py                      # the three test fixtures
    uv run python scripts/max_swings_diff.py data/btcusdt_1h.csv  # any OHLC CSV(s)
    uv run python scripts/max_swings_diff.py --a 200 --b 2000 --json out.json --strict

Exit status is 0 unless ``--strict`` is given and any file differs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow `python scripts/max_swings_diff.py` from any cwd (virtual uv project)
    sys.path.insert(0, str(ROOT))

from simulator.engine import BosChochEngine, EngineConfig, StructureEvent  # noqa: E402
from simulator.pivots import pivot_high, pivot_low  # noqa: E402

DEFAULT_FIXTURES = sorted((ROOT / "tests" / "fixtures").glob("*.csv"))

# Fields that identify a structure event; zone/violation fields are derived from these.
EVENT_KEY_FIELDS = ("bar", "type", "line_y", "x1", "x2", "leg_before", "leg_after", "protect_level")


def _event_key(ev: StructureEvent) -> tuple[Any, ...]:
    d = ev.to_dict()
    return tuple(d[f] for f in EVENT_KEY_FIELDS)


def _count_pivots(df: pd.DataFrame, left: int, right: int) -> tuple[int, int]:
    highs = df["high"].astype(float).tolist()
    lows = df["low"].astype(float).tolist()
    n_high = sum(pivot_high(highs, i, left, right) is not None for i in range(len(highs)))
    n_low = sum(pivot_low(lows, i, left, right) is not None for i in range(len(lows)))
    return n_high, n_low


def diff_file(path: Path, a: int, b: int, left: int, right: int, min_bars: int) -> dict[str, Any]:
    df = pd.read_csv(path)
    res_a = BosChochEngine(EngineConfig(left_bars=left, right_bars=right, min_bars=min_bars, max_swings=a)).run(df)
    res_b = BosChochEngine(EngineConfig(left_bars=left, right_bars=right, min_bars=min_bars, max_swings=b)).run(df)
    keys_a = [_event_key(ev) for ev in res_a.events]
    keys_b = [_event_key(ev) for ev in res_b.events]
    only_a = sorted(set(keys_a) - set(keys_b))
    only_b = sorted(set(keys_b) - set(keys_a))
    n_high, n_low = _count_pivots(df, left, right)
    full_identical = [ev.to_dict() for ev in res_a.events] == [ev.to_dict() for ev in res_b.events] and [
        z.to_dict() for z in res_a.zone_events
    ] == [z.to_dict() for z in res_b.zone_events]
    return {
        "file": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "rows": int(len(df)),
        "pivot_highs": n_high,
        "pivot_lows": n_low,
        f"events_{a}": len(res_a.events),
        f"events_{b}": len(res_b.events),
        f"zone_events_{a}": len(res_a.zone_events),
        f"zone_events_{b}": len(res_b.zone_events),
        "ordered_identical": keys_a == keys_b,
        "fully_identical": full_identical,
        f"only_in_{a}": [dict(zip(EVENT_KEY_FIELDS, k, strict=True)) for k in only_a],
        f"only_in_{b}": [dict(zip(EVENT_KEY_FIELDS, k, strict=True)) for k in only_b],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="*", type=Path, help="OHLC CSV files (default: tests/fixtures/*.csv)")
    parser.add_argument("--a", type=int, default=200, help="first max_swings value (default 200, Pine default)")
    parser.add_argument(
        "--b", type=int, default=2000, help="second max_swings value (default 2000, the old Python default)"
    )
    parser.add_argument("--left", type=int, default=3, dest="left_bars")
    parser.add_argument("--right", type=int, default=3, dest="right_bars")
    parser.add_argument("--min-bars", type=int, default=5, dest="min_bars")
    parser.add_argument("--json", type=Path, help="write the full result list to this JSON file")
    parser.add_argument("--strict", action="store_true", help="exit 1 if any file differs")
    args = parser.parse_args(argv)

    files = args.csv or DEFAULT_FIXTURES
    results = [diff_file(p, args.a, args.b, args.left_bars, args.right_bars, args.min_bars) for p in files]

    a, b = args.a, args.b
    header = (
        f"{'file':40s} {'rows':>6s} {'pivH':>5s} {'pivL':>5s} {f'ev@{a}':>8s} {f'ev@{b}':>8s} {'differ':>7s}  verdict"
    )
    print(header)
    print("-" * len(header))
    any_diff = False
    for r in results:
        n_diff = len(r[f"only_in_{a}"]) + len(r[f"only_in_{b}"])
        identical = bool(r["fully_identical"])
        any_diff |= not identical
        print(
            f"{r['file']:40s} {r['rows']:6d} {r['pivot_highs']:5d} {r['pivot_lows']:5d} "
            f"{r[f'events_{a}']:8d} {r[f'events_{b}']:8d} {n_diff:7d}  {'IDENTICAL' if identical else 'DIFFERENT'}"
        )
    total_a = sum(int(r[f"events_{a}"]) for r in results)
    total_diff = sum(len(r[f"only_in_{a}"]) + len(r[f"only_in_{b}"]) for r in results)
    pct = (100.0 * total_diff / total_a) if total_a else 0.0
    print(f"\nmax_swings {a} vs {b}: {total_diff} differing event(s) out of {total_a} ({pct:.2f}%)")

    if args.json:
        args.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Wrote {args.json}")
    return 1 if (args.strict and any_diff) else 0


if __name__ == "__main__":
    sys.exit(main())
