"""Pre-E0 comparison of the mark price against the kline close at every funding settlement (plan task E-09 done-when).

The fill simulator (E-16) values funding and the liquidation check at the 1h mark-price kline of the
settlement bar and falls back to the kline close with ``quality_flag = mark_missing`` when no mark
bar exists (plan G.1). Before any strategy result is believed, this script measures on the
**validation** split how far that fallback would be from the mark, and how often it would be needed:

* ``mark_open_vs_prev_close``: mark *open* of the bar that starts at the settlement (the mark price
  at the settlement instant) versus the kline *close* of the preceding bar (the last traded price
  before the settlement; what the fallback would use).
* ``mark_close_vs_close``: mark close versus kline close of the settlement bar.
* ``mark_range_outside_kline``: settlements whose mark high/low lies outside the kline high/low.

Only the validation split is read; the test split stays locked (E-10). Usage::

    uv run python scripts/mark_vs_close.py --split validation --json docs/mark_vs_close_validation.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow `python scripts/mark_vs_close.py` from any cwd (virtual uv project)
    sys.path.insert(0, str(ROOT))

from cts.core.time import MS_PER_HOUR, floor_to_interval, format_utc  # noqa: E402
from cts.data.binance_vision import Dataset  # noqa: E402
from cts.data.loader import SilverStore  # noqa: E402


def _bp_stats(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    absolute = sorted(abs(v) for v in values)
    signed = sorted(values)

    def pct(xs: Sequence[float], q: float) -> float:
        idx = min(len(xs) - 1, max(0, round(q * (len(xs) - 1))))
        return xs[idx]

    return {
        "n": len(values),
        "mean_bp": round(statistics.fmean(values), 3),
        "median_bp": round(statistics.median(values), 3),
        "sd_bp": round(statistics.pstdev(values), 3) if len(values) > 1 else 0.0,
        "p05_bp": round(pct(signed, 0.05), 3),
        "p95_bp": round(pct(signed, 0.95), 3),
        "abs_median_bp": round(pct(absolute, 0.50), 3),
        "abs_p95_bp": round(pct(absolute, 0.95), 3),
        "abs_p99_bp": round(pct(absolute, 0.99), 3),
        "abs_max_bp": round(absolute[-1], 3),
    }


def compare(store: SilverStore, symbol: str, interval: str, start_ms: int, end_ms: int) -> dict[str, Any]:
    step = MS_PER_HOUR if interval == "1h" else None
    if step is None:
        raise SystemExit("only 1h is supported here (the Phase 1 decision timeframe)")
    schedule = store.funding_schedule(symbol, start_ms, end_ms)
    klines = store.klines(symbol, interval, start_ms - step, end_ms).select(
        "open_time_ms",
        pl.col("open").cast(pl.Float64).alias("k_open"),
        pl.col("high").cast(pl.Float64).alias("k_high"),
        pl.col("low").cast(pl.Float64).alias("k_low"),
        pl.col("close").cast(pl.Float64).alias("k_close"),
        pl.col("quality_flag").alias("k_flag"),
    )
    mark = store.klines(symbol, interval, start_ms - step, end_ms, dataset=Dataset.MARK_PRICE_KLINES).select(
        "open_time_ms",
        pl.col("open").cast(pl.Float64).alias("m_open"),
        pl.col("high").cast(pl.Float64).alias("m_high"),
        pl.col("low").cast(pl.Float64).alias("m_low"),
        pl.col("close").cast(pl.Float64).alias("m_close"),
        pl.col("quality_flag").alias("m_flag"),
    )
    k_by_open = {int(r["open_time_ms"]): r for r in klines.iter_rows(named=True)}
    m_by_open = {int(r["open_time_ms"]): r for r in mark.iter_rows(named=True)}

    open_vs_prev_close: list[float] = []
    close_vs_close: list[float] = []
    missing_mark: list[int] = []
    missing_kline: list[int] = []
    range_outside = 0
    flagged_kline = 0
    jitter: list[int] = []
    worst: list[tuple[float, int]] = []
    for t in schedule.settlements_ms:
        bar_open = floor_to_interval(t, interval)
        jitter.append(t - bar_open)
        k, m, k_prev = k_by_open.get(bar_open), m_by_open.get(bar_open), k_by_open.get(bar_open - step)
        if k is None:
            missing_kline.append(t)
            continue
        if m is None:
            missing_mark.append(t)
            continue
        if k["k_flag"] != "ok":
            flagged_kline += 1
        if k_prev is not None and k_prev["k_close"] > 0:
            bp = (m["m_open"] - k_prev["k_close"]) / k_prev["k_close"] * 1e4
            open_vs_prev_close.append(bp)
            worst.append((abs(bp), t))
        if k["k_close"] > 0:
            close_vs_close.append((m["m_close"] - k["k_close"]) / k["k_close"] * 1e4)
        if m["m_high"] > k["k_high"] or m["m_low"] < k["k_low"]:
            range_outside += 1

    worst.sort(reverse=True)
    return {
        "symbol": symbol,
        "interval": interval,
        "window": [format_utc(start_ms), format_utc(end_ms)],
        "settlements": len(schedule),
        "settlement_intervals_ms": sorted(set(schedule.intervals_ms())),
        "settlement_offset_in_bar_ms": {"min": min(jitter) if jitter else None, "max": max(jitter) if jitter else None},
        "kline_bars": klines.height,
        "mark_bars": mark.height,
        "settlements_without_kline_bar": len(missing_kline),
        "settlements_without_mark_bar": len(missing_mark),
        "settlements_without_mark_bar_utc": [format_utc(t) for t in missing_mark[:20]],
        "settlements_on_flagged_kline": flagged_kline,
        "mark_range_outside_kline": range_outside,
        "mark_open_vs_prev_close": _bp_stats(open_vs_prev_close),
        "mark_close_vs_close": _bp_stats(close_vs_close),
        "largest_mark_open_vs_prev_close": [{"utc": format_utc(t), "abs_bp": round(bp, 2)} for bp, t in worst[:5]],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="1h")
    parser.add_argument("--split", default="validation", choices=["train", "validation"])
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--json", type=Path, default=None, help="write the full result here")
    args = parser.parse_args(argv)

    store = SilverStore(args.data_dir)  # never unlocked: the test split is not an allowed choice above
    split = store.splits.get(args.split)
    result = compare(store, args.symbol, args.interval, split.start_ms, split.end_ms)
    result["split"] = args.split
    text = json.dumps(result, indent=2)
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
