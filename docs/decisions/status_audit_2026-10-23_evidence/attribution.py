"""Audit items 3-5 (docs/decisions/status_audit_2026-10-23.md): attribution of the rank_carry burn-in run.

Run from the repository root (``PYTHONPATH=.``) after
``python -m cts.backtest --strategy rank_carry --symbols-file config/universe_screen.json --start 2020-08-01
--end 2021-01-31T23:59:59.999Z --warmup-bars 2400 --execution-config config/execution/h3_research.yaml
--risk-config config/risk/h3_dev.yaml --hypothesis-id H3-dev --purpose attribution
--trial-id audit-rank_carry-burnin-2020H2``.

Price PnL per symbol and bar is reconstructed exactly from the per-bar rows and the fills:
``q_prev * (c_t - c_prev) + sum over the bar's fills of s_f * qty_f * (c_t - p_f)``; the leg of a bar is the
sign of the position after its fills. Funding and fees are taken from the run's own records. The
reconstruction ties to metrics.json to the cent.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

A = Path(sys.argv[1] if len(sys.argv) > 1 else "artifacts/runs/audit-rank_carry-burnin-2020H2")
per_bar = list(csv.DictReader(open(A / "per_bar.csv")))
equity = list(csv.DictReader(open(A / "equity.csv")))
fills = [json.loads(line) for line in open(A / "fills.jsonl")]
funding = [json.loads(line) for line in open(A / "funding.jsonl")]
allocs = [json.loads(line) for line in open(A / "allocations.jsonl")]
m = json.load(open(A / "metrics.json"))
START = m["first_close_time_ms"]
HOUR, DAY = 3_600_000, 86_400_000

bars: dict[str, list[tuple[int, D, D]]] = defaultdict(list)
for r in per_bar:
    bars[r["symbol"]].append((int(r["close_time_ms"]), D(r["close_usd"]), D(r["position_quantity"])))
fills_by: dict[tuple[str, int], list[dict]] = defaultdict(list)
for f in fills:
    fills_by[(f["symbol"], f["bar_open_time_ms"])].append(f)

pnl_sym: dict[str, D] = defaultdict(D)
pnl_leg = {"long": D(0), "short": D(0)}
fee_leg = {"long": D(0), "short": D(0)}
fee_sym: dict[str, D] = defaultdict(D)
daily_leg: dict[int, dict[str, D]] = defaultdict(lambda: {"long": D(0), "short": D(0)})
for s, rows in bars.items():
    q_prev, c_prev = D(0), None
    for t, c, q in rows:
        if c_prev is None:
            c_prev, q_prev = c, q
            continue
        pnl = q_prev * (c - c_prev)
        leg = "long" if (q > 0 or (q == 0 and q_prev > 0)) else "short" if (q < 0 or (q == 0 and q_prev < 0)) else None
        for f in fills_by.get((s, t - HOUR + 1), []):
            sgn = D(1) if f["side"] == "buy" else D(-1)
            pnl += sgn * D(f["quantity"]) * (c - D(f["price"]))
            fee_sym[s] += D(f["fee_usd"])
            fee_leg[leg or "long"] += D(f["fee_usd"])
        if t >= START:
            pnl_sym[s] += pnl
            if leg:
                pnl_leg[leg] += pnl
                daily_leg[t // DAY][leg] += pnl
        q_prev, c_prev = q, c

fund_sym: dict[str, D] = defaultdict(D)
fund_leg = {"long": D(0), "short": D(0)}
for f in funding:
    if f["settlement_ms"] < START:
        continue
    p = -D(f["payment_usd"])  # positive = received
    fund_sym[f["symbol"]] += p
    fund_leg["long" if D(f["position_quantity"]) > 0 else "short"] += p

total_price = sum(pnl_sym.values(), D(0))
total_fund = sum(fund_sym.values(), D(0))
total_fee = sum(fee_sym.values(), D(0))
print(
    f"reconstruction: price {total_price:.2f} (metrics {D(m['gross_pnl_usd']):.2f}), funding {total_fund:.2f} "
    f"(metrics {-D(m['funding_usd']):.2f}), fees {total_fee:.2f} (metrics {D(m['fees_usd']):.2f})"
)
print("(a) by leg:")
for leg in ("long", "short"):
    net = pnl_leg[leg] + fund_leg[leg] - fee_leg[leg]
    print(
        f"  {leg:5s}: price {pnl_leg[leg]:+9.2f}  funding {fund_leg[leg]:+8.2f}  fees {fee_leg[leg]:7.2f}  net {net:+9.2f}"  # noqa: E501
    )
net_sym = {s: pnl_sym[s] + fund_sym[s] - fee_sym[s] for s in set(pnl_sym) | set(fund_sym)}
ranked = sorted(net_sym.items(), key=lambda kv: -kv[1])
print("(a) by symbol, net = price + funding - fees (top 8, bottom 5):")
for s, v in ranked[:8] + ranked[-5:]:
    print(f"  {s:12s} net {v:+8.2f}  price {pnl_sym[s]:+8.2f}  funding {fund_sym[s]:+7.2f}")
total_net = sum(net_sym.values(), D(0))
top3 = ranked[:3]
top3_sum = sum((v for _, v in top3), D(0))
print(
    f"(c) top 3 {[s for s, _ in top3]}: {top3_sum:+.2f} = {float(top3_sum / total_net):.0%} of {total_net:+.2f}; "
    f"without them {total_net - top3_sum:+.2f}"
)
pos = sum(1 for _, v in ranked if v > 0)
print(f"    symbols {len(ranked)}: {pos} positive, {len(ranked) - pos} negative")

# (b) market beta of the daily returns between decision closes
dec = [a for a in allocs if a["in_window"]]
eq_at = {int(r["close_time_ms"]): D(r["equity_usd"]) for r in equity}
close_at: dict[str, dict[int, D]] = defaultdict(dict)
for s, rows in bars.items():
    for t, c, _q in rows:
        close_at[s][t] = c
btc = close_at["BTCUSDT"]
rp, rm_univ, rm_btc, r_long, r_short = [], [], [], [], []
for a0, a1 in zip(dec, dec[1:], strict=False):
    t0, t1 = a0["decision_time_ms"], a1["decision_time_ms"]
    e0 = eq_at[t0]
    rp.append(float(eq_at[t1] / e0 - 1))
    rs = [
        float(close_at[s][t1] / close_at[s][t0] - 1) for s in a0["universe"] if t0 in close_at[s] and t1 in close_at[s]
    ]
    rm_univ.append(sum(rs) / len(rs))
    rm_btc.append(float(btc[t1] / btc[t0] - 1))
    days = range(t0 // DAY + 1, t1 // DAY + 1)
    r_long.append(float(sum((daily_leg[d]["long"] for d in days), D(0)) / e0))
    r_short.append(float(sum((daily_leg[d]["short"] for d in days), D(0)) / e0))


def ols(y: list[float], x: list[float]) -> tuple[float, float, float]:
    n = len(y)
    mx, my = sum(x) / n, sum(y) / n
    vx = sum((xi - mx) ** 2 for xi in x)
    b = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y, strict=True)) / vx
    a = my - b * mx
    ss_res = sum((yi - a - b * xi) ** 2 for xi, yi in zip(x, y, strict=True))
    ss_tot = sum((yi - my) ** 2 for yi in y)
    return a, b, 1 - ss_res / ss_tot


print(f"(b) daily returns between decision closes, n={len(rp)}")
for name, x in (("universe EW", rm_univ), ("BTC", rm_btc)):
    a, b, r2 = ols(rp, x)
    explained = sum(b * xi * float(eq_at[a0["decision_time_ms"]]) for xi, a0 in zip(x, dec, strict=False))
    print(
        f"  portfolio vs {name:12s}: beta {b:+.3f} alpha {a:+.4%}/day R² {r2:.3f} beta-explained PnL {explained:+.0f} USD"  # noqa: E501
    )
    _, bl, r2l = ols(r_long, x)
    _, bs, r2s = ols(r_short, x)
    print(f"     long leg beta {bl:+.3f} (R² {r2l:.2f}), short leg beta {bs:+.3f} (R² {r2s:.2f})")

# (4) universe path
sizes = [a["universe_size"] for a in dec]
cands = [a["candidates"] for a in dec]
ever = {s for a in dec for s in a["universe"]}
print(
    f"(4) universe size min/mean/max {min(sizes)}/{sum(sizes) / len(sizes):.1f}/{max(sizes)}; candidates first/last "
    f"{cands[0]}/{cands[-1]}; distinct members {len(ever)}; first-day exclusions {dec[0]['excluded']}; "
    f"last-day {dec[-1]['excluded']}"
)

# (5) dust
rows = list(csv.DictReader(line for line in open("config/symbol_universe.csv") if not line.startswith("#")))
mn = {r["symbol"]: D(r["min_notional"]) for r in rows if r.get("min_notional")}
dust = [f for f in fills if D(f["notional_usd"]) < mn.get(f["symbol"], D(5))]
skipped = [s for a in dec for s in a["skipped"]]
print(
    f"(5) fills {len(fills)}; below the exchange minimum {len(dust)}; allocator skips {len(skipped)} "
    f"(total {sum((D(s['notional_usd']) for s in skipped), D(0)):.2f} USD, "
    f"median {sorted(D(s['notional_usd']) for s in skipped)[len(skipped) // 2]:.2f} USD)"
)
