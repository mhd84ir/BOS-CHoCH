"""E-47: the capacity ceiling implied by the participation cap at the research scale (docs/HYPOTHESIS_H3.md §3, §8).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/capacity.py artifacts/runs/<run> --data-dir <store>

Reads, for every name that was in the run's universe on some decision day, the quote volume of the **fill bars**
(the 01:00–02:00 UTC bar after the decision close; zero-volume bars excluded, they fill nothing) over the run
window from the silver store (train data only: the run window ends 2021-01-31), and compares the 0.1 %
participation cap with the run's order sizes. Also lists the liquidity-cap statistic of §7 (order notional /
trailing-30-day median daily quote volume of the symbol).
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from cts.data.loader import SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.data.symbol_universe import read_universe_csv
from cts.data.universe_registry import registry_from_universe

ap = argparse.ArgumentParser()
ap.add_argument("run", type=Path)
ap.add_argument("--data-dir", type=Path, default=Path("data"))
args = ap.parse_args()
A = args.run
m = json.load(open(A / "metrics.json"))
trial = json.load(open(A / "trial.json"))
allocs = [json.loads(line) for line in open(A / "allocations.jsonl")]
fills = [json.loads(line) for line in open(A / "fills.jsonl")]
dec = [a for a in allocs if a["in_window"]]
members = sorted({s for a in dec for s in a.get("universe", [])})
start, end = m["first_close_time_ms"] - 3_600_000 + 1, m["last_close_time_ms"]
hour = (dec[0]["decision_time_ms"] + 1) // 3_600_000 % 24  # the fill hour (UTC) after the decision close

universe = read_universe_csv(Path("config/symbol_universe.csv"))
registry = registry_from_universe(universe, members, base=SymbolRegistry.load())
store = SilverStore(args.data_dir, registry=registry, unlock_test=False)
fill_bar_qv: dict[str, list[float]] = defaultdict(list)
daily_qv: dict[str, dict[int, float]] = defaultdict(dict)
for s in members:
    listed_from, delisted_after = registry.get(s).listed_window
    lo, hi = max(start, listed_from), end if delisted_after is None else min(end, delisted_after)
    if hi <= lo:
        continue
    for b in store.bars(s, "1h", lo, hi):
        if b.quote_volume <= 0:
            continue  # a zero-volume bar fills nothing (docs/BACKTEST_PROTOCOL.md §3) and a placeholder tail is not a market  # noqa: E501
        if (b.open_time_ms // 3_600_000) % 24 == hour:
            fill_bar_qv[s].append(float(b.quote_volume))
        day = b.open_time_ms // 86_400_000
        daily_qv[s][day] = daily_qv[s].get(day, 0.0) + float(b.quote_volume)

p01 = {s: float(np.quantile(v, 0.01)) for s, v in fill_bar_qv.items() if v}
med = {s: float(np.median(v)) for s, v in fill_bar_qv.items() if v}
thin = sorted(p01.items(), key=lambda kv: kv[1])[:5]
print(f"capacity: {len(members)} universe members over the window, fill hour {hour:02d}:00 UTC")
print(f"  thinnest fill bars (1st percentile of quote volume, USD): {[(s, round(v)) for s, v in thin]}")
print(
    f"  median fill-bar quote volume across members: min {min(med.values()):,.0f}, median {np.median(list(med.values())):,.0f}, max {max(med.values()):,.0f} USD"  # noqa: E501
)
cap_p01 = 0.001 * min(p01.values())
cap_med = 0.001 * np.median(list(med.values()))
orders = sorted(float(f["notional_usd"]) for f in fills)
print(
    f"  0.1 % participation cap: {cap_p01:,.0f} USD per order on the thinnest member's 1st-percentile bar, {cap_med:,.0f} on the median member's median bar"  # noqa: E501
)
print(
    f"  run's fill notionals: median {orders[len(orders) // 2]:,.0f}, p95 {orders[int(0.95 * len(orders))]:,.0f}, max {orders[-1]:,.0f} USD; capacity_limited = {m['capacity_limited']}"  # noqa: E501
)
print(
    f"  scale multiple before the thinnest member's 1st-percentile fill bar clips a p95 order: ×{cap_p01 / orders[int(0.95 * len(orders))]:.1f}; "  # noqa: E501
    f"before the median member's median bar does: ×{cap_med / orders[int(0.95 * len(orders))]:.0f}"
)
# liquidity cap statistic of §7: order notional / trailing-30-day median daily quote volume at the decision
ratios = []
for f in fills:
    s, day = f["symbol"], f["bar_open_time_ms"] // 86_400_000
    window = [daily_qv[s][d] for d in range(day - 30, day) if d in daily_qv[s]]
    if len(window) >= 20:
        ratios.append(float(f["notional_usd"]) / float(np.median(window)))
if ratios:
    print(
        f"  order notional / trailing-30-day median daily quote volume: median {np.median(ratios):.2e}, p99 {np.quantile(ratios, 0.99):.2e}, max {max(ratios):.2e} ({len(ratios)} fills with ≥ 20 days)"  # noqa: E501
    )
