"""E-47 calibration analysis of one burn-in run (docs/HYPOTHESIS_H3.md §12; every number cited there comes from here).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/analyze_run.py artifacts/runs/<trial_id> [--full-book-size 6]

Sections: (1) the reconstruction of price PnL per symbol and bar from ``per_bar.csv`` and ``fills.jsonl``
(``q_prev × (c_t − c_prev) + Σ_fills s_f × qty_f × (c_t − p_f)``; the leg of a bar is the sign of the position after
its fills; funding and fees from the run's own records), which must tie to ``metrics.json`` to the cent — the
registered decomposition of §8 (audit item 3); (2) per-leg price / funding / fees / net and the restated E3;
(3) per-symbol concentration (top-3 share, the result without them, one-sided holdings); (4) market beta of the
daily returns; (5) the universe path; (6) dust and refusals; (7) sizing: the factor, σ̂, gross and net exposure,
per-name notionals; (8) forced closes and the result without the forced-closed names (the delisting
sensitivity of §8); (9) return statistics: Sharpe net and gross, the observed max drawdown and the T9 bootstrap
under both readings (USD PnL and returns on equity); (10) decision days with a full book and the closed
symbol-trades (T4 restated); (11) monthly net PnL.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

import numpy as np
from arch.bootstrap import StationaryBootstrap

from cts.analytics.metrics import annualized_sharpe, lo_adjusted_sharpe, max_drawdown
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED, max_drawdown_distribution

HOUR, DAY = 3_600_000, 86_400_000
BLOCK = 16  # 2 × the 8 h settlement interval in bars (docs/BACKTEST_PROTOCOL.md §6)


def ols(y: list[float], x: list[float]) -> tuple[float, float, float]:
    n = len(y)
    mx, my = sum(x) / n, sum(y) / n
    vx = sum((xi - mx) ** 2 for xi in x)
    b = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y, strict=True)) / vx
    a = my - b * mx
    ss_res = sum((yi - a - b * xi) ** 2 for xi, yi in zip(x, y, strict=True))
    ss_tot = sum((yi - my) ** 2 for yi in y)
    return a, b, 1 - ss_res / ss_tot if ss_tot else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--full-book-size", type=int, default=6, help="names per leg that make a full book (H3a: 6)")
    ap.add_argument("--buffered", action="store_true", help="a full book has at least --full-book-size names per leg")
    args = ap.parse_args()
    A = args.run
    per_bar = list(csv.DictReader(open(A / "per_bar.csv")))
    equity = list(csv.DictReader(open(A / "equity.csv")))
    fills = [json.loads(line) for line in open(A / "fills.jsonl")]
    funding = [json.loads(line) for line in open(A / "funding.jsonl")]
    allocs = [json.loads(line) for line in open(A / "allocations.jsonl")]
    forced = [json.loads(line) for line in open(A / "forced_closes.jsonl")]
    decisions = [json.loads(line) for line in open(A / "decisions.jsonl")]
    excess = [json.loads(line) for line in open(A / "rejected_excess.jsonl")]
    m = json.load(open(A / "metrics.json"))
    trial = json.load(open(A / "trial.json"))
    START = m["first_close_time_ms"]
    initial = float(m["initial_equity_usd"])
    print(
        f"run {A.name}: {m['strategy_id'] if 'strategy_id' in m else trial['strategy']} window {trial['notes']['window_utc']}"  # noqa: E501
    )
    print(
        f"  hashes: config {trial['config_hash'][:12]} risk {trial['risk_config_hash'][:12]} execution "
        f"{trial['execution_config_hash'][:12]} data {trial['data_manifest_hash'][:12]} git {trial['git_sha'][:12]}"
    )

    # ---- (1) reconstruction ---------------------------------------------------------------------------------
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
    long_bars: dict[str, int] = defaultdict(int)
    short_bars: dict[str, int] = defaultdict(int)
    daily_leg: dict[int, dict[str, D]] = defaultdict(lambda: {"long": D(0), "short": D(0)})
    for s, rows in bars.items():
        q_prev, c_prev = D(0), None
        for t, c, q in rows:
            if c_prev is None:
                c_prev, q_prev = c, q
                continue
            pnl = q_prev * (c - c_prev)
            leg = (
                "long"
                if (q > 0 or (q == 0 and q_prev > 0))
                else "short"
                if (q < 0 or (q == 0 and q_prev < 0))
                else None
            )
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
                if q > 0:
                    long_bars[s] += 1
                elif q < 0:
                    short_bars[s] += 1
            q_prev, c_prev = q, c
    fund_sym: dict[str, D] = defaultdict(D)
    fund_leg = {"long": D(0), "short": D(0)}
    paid = received = D(0)
    for f in funding:
        if f["settlement_ms"] < START:
            continue
        p = -D(f["payment_usd"])  # positive = received
        fund_sym[f["symbol"]] += p
        fund_leg["long" if D(f["position_quantity"]) > 0 else "short"] += p
        if p >= 0:
            received += p
        else:
            paid -= p
    total_price = sum(pnl_sym.values(), D(0))
    total_fund = sum(fund_sym.values(), D(0))
    total_fee = sum(fee_sym.values(), D(0))
    print(
        f"(1) reconstruction: price {total_price:.2f} (metrics {D(m['gross_pnl_usd']):.2f}), funding {total_fund:.2f} "
        f"(metrics {-D(m['funding_usd']):.2f}), fees {total_fee:.2f} (metrics {D(m['fees_usd']):.2f}); "
        f"received {received:.2f} paid {paid:.2f} (metrics {D(m['funding_received_usd']):.2f} / {D(m['funding_paid_usd']):.2f})"  # noqa: E501
    )
    tie = abs(total_price - D(m["gross_pnl_usd"])) < D("0.005") and abs(total_fee - D(m["fees_usd"])) < D("0.005")
    print(f"    ties to the cent: {tie}")

    # ---- (2) by leg and the restated E3 ----------------------------------------------------------------------
    net_total = total_price + total_fund - total_fee
    print("(2) by leg (price + funding − fees = net):")
    for leg in ("long", "short"):
        net = pnl_leg[leg] + fund_leg[leg] - fee_leg[leg]
        print(
            f"  {leg:5s}: price {pnl_leg[leg]:+9.2f}  funding {fund_leg[leg]:+8.2f}  fees {fee_leg[leg]:7.2f}  net {net:+9.2f}"  # noqa: E501
        )
    net_funding = received - paid
    share = float(total_fund / net_total) if net_total else float("nan")
    consumption = float(-total_price / net_funding) if net_funding > 0 else float("inf")
    print(
        f"    net {net_total:+.2f}; funding share of net {share:.1%}; net funding received {net_funding:+.2f}; "
        f"E3 restated: price PnL consumption of net funding = max(0, −price/net funding) = {max(0.0, consumption):.2f} "
        f"(kill if > 0.5 or net funding ≤ 0)"
    )

    # ---- (3) concentration ------------------------------------------------------------------------------------
    net_sym = {s: pnl_sym[s] + fund_sym[s] - fee_sym[s] for s in set(pnl_sym) | set(fund_sym)}
    ranked = sorted(net_sym.items(), key=lambda kv: -kv[1])
    print("(3) by symbol, net = price + funding − fees (top 8, bottom 5):")
    for s, v in ranked[:8] + ranked[-5:]:
        lb, sb = long_bars[s], short_bars[s]
        print(
            f"  {s:12s} net {v:+8.2f}  price {pnl_sym[s]:+8.2f}  funding {fund_sym[s]:+7.2f}  bars long/short {lb}/{sb}"
        )
    top3 = ranked[:3]
    top3_sum = sum((v for _, v in top3), D(0))
    pos_sum = sum((v for _, v in ranked if v > 0), D(0))
    print(
        f"    top 3 {[s for s, _ in top3]}: {top3_sum:+.2f} = {float(top3_sum / net_total):.0%} of net {net_total:+.2f} "  # noqa: E501
        f"({float(top3_sum / pos_sum):.0%} of the positive contributions {pos_sum:+.2f}); without them {net_total - top3_sum:+.2f}"  # noqa: E501
    )
    hhi = sum((float(abs(v) / sum((abs(w) for _, w in ranked), D(0))) ** 2 for _, v in ranked))
    pos = sum(1 for _, v in ranked if v > 0)
    print(
        f"    symbols with PnL {len(ranked)}: {pos} positive, {len(ranked) - pos} negative; HHI of |net| {hhi:.3f} (1/HHI = {1 / hhi:.1f} effective names)"  # noqa: E501
    )
    one_sided = []
    for s, v in ranked:
        held = long_bars[s] + short_bars[s]
        if held and max(long_bars[s], short_bars[s]) / held >= 0.9 and abs(v) >= abs(net_total) * D("0.10"):
            one_sided.append((s, "long" if long_bars[s] >= short_bars[s] else "short", held, float(v / net_total)))
    one_sided.sort(key=lambda x: -abs(x[3]))
    print(
        f"    one-sided names (≥ 90 % of held bars on one side and ≥ 10 % of |net|; up to 6 by |share|): {one_sided[:6]}"  # noqa: E501
    )

    # ---- (4) market beta --------------------------------------------------------------------------------------
    dec = [a for a in allocs if a["in_window"]]
    eq_at = {int(r["close_time_ms"]): D(r["equity_usd"]) for r in equity}
    close_at: dict[str, dict[int, D]] = defaultdict(dict)
    for s, rows in bars.items():
        for t, c, _q in rows:
            close_at[s][t] = c
    btc = close_at.get("BTCUSDT", {})
    rp, rm_univ, rm_btc, r_long, r_short = [], [], [], [], []
    for a0, a1 in zip(dec, dec[1:], strict=False):
        t0, t1 = a0["decision_time_ms"], a1["decision_time_ms"]
        e0 = eq_at[t0]
        rp.append(float(eq_at[t1] / e0 - 1))
        rs = [
            float(close_at[s][t1] / close_at[s][t0] - 1)
            for s in a0.get("universe", [])
            if t0 in close_at[s] and t1 in close_at[s]
        ]
        rm_univ.append(sum(rs) / len(rs) if rs else 0.0)
        rm_btc.append(float(btc[t1] / btc[t0] - 1) if t0 in btc and t1 in btc else 0.0)
        days = range(t0 // DAY + 1, t1 // DAY + 1)
        r_long.append(float(sum((daily_leg[d]["long"] for d in days), D(0)) / e0))
        r_short.append(float(sum((daily_leg[d]["short"] for d in days), D(0)) / e0))
    print(f"(4) daily returns between decision closes, n={len(rp)}")
    if len(rp) > 2 and any(rm_univ):
        for name, x in (("universe EW", rm_univ), ("BTC", rm_btc)):
            a, b, r2 = ols(rp, x)
            explained = sum(b * xi * float(eq_at[a0["decision_time_ms"]]) for xi, a0 in zip(x, dec, strict=False))
            print(
                f"  portfolio vs {name:12s}: beta {b:+.3f} alpha {a:+.4%}/day R² {r2:.3f} beta-explained PnL {explained:+.0f} USD"  # noqa: E501
            )
            if any(r_long) and any(r_short):
                _, bl, r2l = ols(r_long, x)
                _, bs, r2s = ols(r_short, x)
                print(f"     long leg beta {bl:+.3f} (R² {r2l:.2f}), short leg beta {bs:+.3f} (R² {r2s:.2f})")

    # ---- (5) universe path ------------------------------------------------------------------------------------
    sizes = [a.get("universe_size", 0) for a in dec]
    cands = [a.get("candidates", 0) for a in dec]
    ever = {s for a in dec for s in a.get("universe", [])}
    if dec and "day_start_ms" in dec[-1]:
        print(
            f"(5) universe size min/mean/max {min(sizes)}/{sum(sizes) / len(sizes):.1f}/{max(sizes)}; candidates first/last "  # noqa: E501
            f"{cands[0]}/{cands[-1]} (last decision day {dec[-1]['day_start_ms'] // DAY} = "
            f"{np.datetime64(dec[-1]['day_start_ms'] // DAY, 'D')}); distinct members {len(ever)}; "
            f"first-day exclusions {dec[0].get('excluded')}; last-day {dec[-1].get('excluded')}"
        )
        ranked_counts = [a.get("ranked") for a in dec if "ranked" in a]
        if ranked_counts:
            no_sig = sum(len(a.get("no_signal", [])) for a in dec)
            print(
                f"    ranked names min/max {min(ranked_counts)}/{max(ranked_counts)}; names without a settlement in the window (sum over days) {no_sig}"  # noqa: E501
            )

    # ---- (6) dust and refusals ---------------------------------------------------------------------------------
    skipped = [s for a in dec for s in a["skipped"]]
    refused = defaultdict(int)
    for d in decisions:
        if not d["approved"]:
            refused[",".join(d["reasons"])] += 1
    sk_notional = sorted(D(s["notional_usd"]) for s in skipped)
    print(
        f"(6) fills {len(fills)}; allocator skips below the exchange minimum {len(skipped)} (total "
        f"{sum(sk_notional, D(0)):.2f} USD, median {sk_notional[len(sk_notional) // 2] if sk_notional else 0:.2f} USD, "
        f"max {sk_notional[-1] if sk_notional else 0:.2f}); risk refusals {dict(refused)}; participation-cap "
        f"excess rejections {len(excess)} (rejected notional {sum((D(e['rejected_notional_usd']) for e in excess), D(0)):.2f} USD)"  # noqa: E501
    )

    # ---- (7) sizing ----------------------------------------------------------------------------------------------
    scales = [float(a["scale"]) for a in dec]
    sig = [float(a["sigma_hat_annual"]) for a in dec if a.get("sigma_hat_annual")]
    gt = [float(a["gross_target_usd"]) / float(a["equity_usd"]) for a in dec]
    if scales:
        sig_text = f"{min(sig):.3f}/{np.mean(sig):.3f}/{max(sig):.3f}" if sig else "none (no volatility target)"
        print(
            f"(7) factor f min/mean/max {min(scales):.3f}/{np.mean(scales):.3f}/{max(scales):.3f}; σ̂ min/mean/max "
            f"{sig_text}; gross target / equity min/mean/max "
            f"{min(gt):.3f}/{np.mean(gt):.3f}/{max(gt):.3f}; warm decisions {sum(1 for a in dec if a['vol_warm'])}/{len(dec)}"  # noqa: E501
        )
    by_close: dict[int, list[tuple[str, D]]] = defaultdict(list)
    for r in per_bar:
        t = int(r["close_time_ms"])
        if t >= START and r["position_quantity"] != "0":
            by_close[t].append((r["symbol"], D(r["position_quantity"]) * D(r["close_usd"])))
    gross_f, net_f, name_f, name_g = [], [], [], []
    for t, items in by_close.items():
        e = float(eq_at[t])
        g = sum(abs(float(n)) for _, n in items)
        n_ = sum(float(n) for _, n in items)
        gross_f.append(g / e)
        net_f.append(n_ / e)
        biggest = max(abs(float(n)) for _, n in items)
        name_f.append(biggest / e)
        name_g.append(biggest / g if g else 0.0)
    if gross_f:
        print(
            f"    gross exposure / equity mean/max {np.mean(gross_f):.3f}/{max(gross_f):.3f}; net exposure / equity "
            f"mean {np.mean(net_f):+.4f} min/max {min(net_f):+.4f}/{max(net_f):+.4f}, mean |net| {np.mean(np.abs(net_f)):.4f}; "  # noqa: E501
            f"largest single name / equity max {max(name_f):.4f}, / gross max {max(name_g):.3f}"
        )
    order_notionals = sorted(float(f["notional_usd"]) for f in fills)
    if order_notionals:
        print(
            f"    fill notionals: median {order_notionals[len(order_notionals) // 2]:.0f} USD, p95 "
            f"{order_notionals[int(0.95 * len(order_notionals))]:.0f}, max {order_notionals[-1]:.0f}; traded per day "
            f"{float(m.get('traded_notional_per_day_usd', 0)):.0f} USD, turnover per day {float(m.get('turnover_per_day', 0)):.3f}"  # noqa: E501
        )
    changes = [
        len(set(a1.get("short_leg", [])) ^ set(a0.get("short_leg", [])))
        + len(set(a1.get("long_leg", [])) ^ set(a0.get("long_leg", [])))
        for a0, a1 in zip(dec, dec[1:], strict=False)
    ]
    if changes:
        print(
            f"    leg membership changes per decision (names entering + leaving): mean {np.mean(changes):.1f} max {max(changes)}"  # noqa: E501
        )

    # ---- (8) forced closes ---------------------------------------------------------------------------------------
    fc_syms = sorted({f["symbol"] for f in forced})
    fc_pnl = sum((net_sym.get(s, D(0)) for s in fc_syms), D(0))
    print(
        f"(8) forced closes {len(forced)} {[(f['symbol'], f['reason'], str(np.datetime64(f['ts_ms'] // 1000, 's'))) for f in forced]}; "  # noqa: E501
        f"net PnL of the forced-closed names {fc_pnl:+.2f} USD; net without them {net_total - fc_pnl:+.2f} "
        f"({float((net_total - fc_pnl) / D(initial)):+.2%} of capital vs {float(net_total / D(initial)):+.2%})"
    )

    # ---- (9) returns, Sharpe, drawdown, T9 ---------------------------------------------------------------------
    eq = np.array([float(r["equity_usd"]) for r in equity])
    fees_cum = np.array([float(r["fees_usd"]) for r in equity])
    times = [int(r["close_time_ms"]) for r in equity]
    slip_by_close: dict[int, float] = defaultdict(float)
    for f in fills:
        slip_by_close[f["bar_open_time_ms"] + HOUR - 1] += float(f["slippage_usd"])
    slip_cum = np.cumsum([slip_by_close.get(t, 0.0) for t in times])
    gross_eq = eq + fees_cum + slip_cum
    rets = np.diff(eq) / eq[:-1]
    grets = np.diff(gross_eq) / gross_eq[:-1]
    sh, gsh = annualized_sharpe(rets), annualized_sharpe(grets)
    dd = max_drawdown(eq, initial)
    hours = len(rets)
    print(
        f"(9) hours {hours}; net return {eq[-1] / initial - 1:+.2%}; Sharpe net {sh:.3f} (Lo {lo_adjusted_sharpe(rets):.3f}) "  # noqa: E501
        f"gross {gsh:.3f}; gross − net {gsh - sh:+.3f}; observed max drawdown {dd.max_drawdown_fraction:.2%} "
        f"({dd.max_drawdown_usd:.2f} USD); daily σ of hourly returns ×√8760 = {np.std(rets, ddof=1) * math.sqrt(8760):.3f} annualised"  # noqa: E501
    )
    pnl = np.diff(eq)
    usd = max_drawdown_distribution(pnl, initial, reps=DEFAULT_REPS, seed=DEFAULT_SEED, block_length=BLOCK)
    bs = StationaryBootstrap(BLOCK, rets, seed=DEFAULT_SEED)
    draws = []
    for data in bs.bootstrap(DEFAULT_REPS):
        r = np.asarray(data[0][0], dtype=np.float64)
        path = initial * np.cumprod(1.0 + r)
        peaks = np.maximum.accumulate(np.concatenate(([initial], path)))
        draws.append(float(np.max((peaks - np.concatenate(([initial], path))) / peaks)))
    p95_ret = float(np.quantile(draws, 0.95))
    print(
        f"    T9 reading (a), stationary bootstrap block {BLOCK}, {DEFAULT_REPS} reps, seed {DEFAULT_SEED}: p95 of max drawdown of "  # noqa: E501
        f"resampled hourly USD PnL {usd.p95_fraction_of_capital:.2%} of capital (p50 {usd.p50_usd / initial:.2%}, p99 "
        f"{usd.p99_usd / initial:.2%}); resampled hourly returns compounded {p95_ret:.2%} (p50 {np.quantile(draws, 0.5):.2%}, "  # noqa: E501
        f"p99 {np.quantile(draws, 0.99):.2%}); reading (b), the halted path's observed drawdown {dd.max_drawdown_fraction:.2%}; "  # noqa: E501
        f"halts {m.get('halts', 0)}"
    )
    skew = float(((rets - rets.mean()) ** 3).mean() / rets.std() ** 3)
    kurt = float(((rets - rets.mean()) ** 4).mean() / rets.std() ** 4)
    print(
        f"    hourly return moments: skew {skew:.2f} kurtosis {kurt:.1f}; share of zero hours {np.mean(rets == 0):.1%}"
    )

    # ---- (10) T4 restated -----------------------------------------------------------------------------------------
    k = args.full_book_size
    full = sum(
        1
        for a in dec
        if (len(a.get("short_leg", [])) >= k and len(a.get("long_leg", [])) >= k)
        if args.buffered or (len(a.get("short_leg", [])) == k and len(a.get("long_leg", [])) == k)
    )
    traded = float(m.get("traded_notional_usd", 0) or 0)
    print(
        f"(10) decision days {len(dec)}, with a full book (≥ {k} names per leg{'' if args.buffered else ', exactly'}) {full}; "  # noqa: E501
        f"closed symbol-trades {m['closed_trades']} ({m['closed_trades'] / (hours / 8760):.0f} per year); expectancy as a ratio of "  # noqa: E501
        f"sums ≈ net / (traded notional / 2) = {float(net_total) / (traded / 2):+.4%} of entry notional"
        if traded
        else "(10) no traded notional"  # noqa: E501
    )

    # ---- (11) monthly ----------------------------------------------------------------------------------------------
    by_month: dict[str, float] = defaultdict(float)
    for t, p in zip(times[1:], pnl, strict=True):
        by_month[str(np.datetime64(t // 1000, "s"))[:7]] += float(p)
    print("(11) net PnL by month: " + ", ".join(f"{k} {v:+.0f}" for k, v in sorted(by_month.items())))


if __name__ == "__main__":
    main()
