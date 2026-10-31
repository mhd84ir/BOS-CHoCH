"""E-49: measure the market-data load of a symbol set alone (wall time, bars, resident set).

Loads the set exactly as a set run does (``load_market_data_set`` through a ``SilverStore`` whose registry is derived
from the universe file for the symbols the committed registry lacks) and prints the counts, the wall time and the
process's maximum resident set (``ru_maxrss``). Run it under ``/usr/bin/time -l`` for the physical footprint::

    PYTHONPATH=<checkout> /usr/bin/time -l <python> docs/HYPOTHESIS_H3_calibration/e49_measure_load.py \\
        --data-dir /path/to/data --start 2020-02-01 --end 2024-01-31T23:59:59.999Z --warmup-bars 8760 --take 16

``--take N`` keeps the first N symbols (sorted) of ``--symbols-file`` that have silver 1h klines; without it the whole
set is loaded. Nothing is registered: this reads market data only (train-only windows; the store's split lock applies).
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.backtest.dataset import load_market_data_set  # noqa: E402
from cts.backtest.splits import Splits  # noqa: E402
from cts.core.time import parse_utc  # noqa: E402
from cts.data.binance_vision import Dataset  # noqa: E402
from cts.data.loader import SilverStore  # noqa: E402
from cts.data.symbol_registry import SymbolRegistry  # noqa: E402
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, read_symbol_list, read_universe_csv  # noqa: E402
from cts.data.universe_registry import registry_from_universe  # noqa: E402


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6  # macOS reports bytes


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--symbols-file", type=Path, default=ROOT / "config" / "universe_screen.json")
    p.add_argument("--universe", type=Path, default=DEFAULT_UNIVERSE_PATH)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--warmup-bars", type=int, default=8_760)
    p.add_argument("--take", type=int, default=None)
    p.add_argument("--interval", default="1h")
    args = p.parse_args()
    symbols = sorted(set(read_symbol_list(args.symbols_file)))
    universe = read_universe_csv(args.universe)
    registry = registry_from_universe(universe, symbols, base=SymbolRegistry.load())
    store = SilverStore(args.data_dir, registry=registry, splits=Splits.load())
    if args.take is not None:
        symbols = [s for s in symbols if store.months(s, Dataset.KLINES, args.interval)][: args.take]
    start_ms, end_ms = parse_utc(args.start), parse_utc(args.end)
    before = rss_mb()
    t0 = time.perf_counter()
    ds = load_market_data_set(store, symbols, args.interval, start_ms, end_ms, args.warmup_bars)
    wall = time.perf_counter() - t0
    after = rss_mb()
    bars = sum(len(md.bars) for md in ds.data.values())
    marks = sum(len(md.mark_by_open) for md in ds.data.values())
    settlements = sum(len(md.funding) for md in ds.data.values())
    report = {
        "symbols": len(symbols),
        "symbols_with_bars": len(ds.data),
        "closes": len(ds.closes),
        "kline_bars": bars,
        "mark_bars": marks,
        "settlements": settlements,
        "load_wall_s": round(wall, 1),
        "max_rss_mb_before_load": round(before, 1),
        "max_rss_mb_after_load": round(after, 1),
        "rss_delta_mb": round(after - before, 1),
        "bytes_per_symbol_bar": round((after - before) * 1e6 / bars) if bars else None,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
