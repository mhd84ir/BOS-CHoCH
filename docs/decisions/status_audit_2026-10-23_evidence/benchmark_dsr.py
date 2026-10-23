"""Audit items 2, 6, 7 (docs/decisions/status_audit_2026-10-23.md).

Run from the repository root with ``PYTHONPATH=.`` after the benchmark trial
``python -m cts.backtest --strategy buy_hold --split validation --risk-config <phase1 with drawdown_halt_pct and
max_daily_loss_pct set to 1000> --hypothesis-id H1 --purpose benchmark_no_halt
--trial-id audit-buy_hold-validation-nohalt``.

Item 2: the benchmark's Sharpe and drawdown without the Phase-1 envelope (harness run + a price-only cross-check).
Item 6: the expectancy as reported (mean of per-trade ratios) next to the ratio of sums approximated from the
recorded aggregates (sum of entry notionals ~ traded notional / 2).
Item 7: the net Sharpe a strategy would need for the T2 deflated-Sharpe criterion (p < 0.05) on the 11,664-hour
validation split, with the variance of the registered trial Sharpes under rule R1 (all trials) and rule R2
(full-window trials), using H1a's return moments.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

from cts.analytics.metrics import annualized_sharpe, lo_adjusted_sharpe, max_drawdown
from cts.backtest.splits import DEFAULT_SPLITS_PATH, Splits
from cts.data.loader import SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.validation.dsr import expected_max_sharpe, probabilistic_sharpe_ratio, trial_sharpe_variance

EVIDENCE = Path("docs/decisions/gate_c_evidence")

# (2) harness run without the envelope
eq = [
    float(r["equity_usd"]) for r in csv.DictReader(open("artifacts/runs/audit-buy_hold-validation-nohalt/equity.csv"))
]
rets = np.diff(eq) / np.array(eq[:-1])
dd = max_drawdown(eq, 2000.0)
print(
    f"(2) buy_hold validation, halt and daily-loss disabled: final {eq[-1]:.2f} net {eq[-1] / 2000 - 1:+.2%} "
    f"Sharpe {annualized_sharpe(rets):.3f} Lo {lo_adjusted_sharpe(rets):.3f} max DD {dd.max_drawdown_fraction:.2%}"
)

# (2) price-only cross-check straight from the silver store
splits = Splits.load(DEFAULT_SPLITS_PATH)
v = splits.get("validation")
store = SilverStore(Path("data"), registry=SymbolRegistry.load(), splits=splits, unlock_test=False)
bars = list(store.bars("BTCUSDT", "1h", v.start_ms, v.end_ms))
closes = [float(b.close) for b in bars]
times = [b.close_time_ms for b in bars]
fund = [
    (int(r["funding_time_ms"]), float(r["funding_rate"]))
    for r in store.funding("BTCUSDT", v.start_ms, v.end_ms).iter_rows(named=True)
]


def passive(exposure: float, with_funding: bool, capital: float = 2000.0) -> tuple[float, float, float]:
    q = exposure * capital / closes[0]
    e = [capital]
    fi = 0
    for i in range(1, len(closes)):
        f = 0.0
        if with_funding:
            while fi < len(fund) and fund[fi][0] <= times[i]:
                f += fund[fi][1] * q * closes[i]
                fi += 1
        e.append(e[-1] + q * (closes[i] - closes[i - 1]) - f)
    r = np.diff(e) / np.array(e[:-1])
    peak, mdd = e[0], 0.0
    for x in e:
        peak = max(peak, x)
        mdd = max(mdd, (peak - x) / peak)
    return e[-1] / capital - 1, float(np.mean(r) / np.std(r, ddof=1) * math.sqrt(8760)), mdd


for expo in (0.5, 1.0):
    for wf in (False, True):
        ret, sh, mdd = passive(expo, wf)
        print(
            f"    price-only exposure {expo:.0%} funding={'yes' if wf else 'no '}: net {ret:+.2%} Sharpe {sh:.3f} max DD {mdd:.2%}"  # noqa: E501
        )

# (6) expectancy
runs = json.load(open(EVIDENCE / "runs.json"))
for k in ("h1a-1x", "h1b-1x"):
    mm = runs[k]["metrics"]
    t = mm["trades"]
    entry = mm["traded_notional_usd"] / 2
    print(
        f"(6) {k}: mean of ratios {t['expectancy_fraction_of_notional']:.4%}; ratio of sums ~ {t['net_pnl_usd'] / entry:.4%} "  # noqa: E501
        f"({t['closed_trades']} trades, mean entry ~ {entry / t['closed_trades']:.0f} USD)"
    )

# (7) required Sharpe under T2
rows = json.load(open(EVIDENCE / "registry_export.json"))
rows = rows["trials"] if isinstance(rows, dict) and "trials" in rows else rows
sh_all, sh_full = [], []
for r in rows:
    mj = r.get("metrics_json") or {}
    if isinstance(mj, str):
        mj = json.loads(mj)
    s = mj.get("sharpe_naive")
    if s is None:
        continue
    sh_all.append(float(s))
    if int(r["window_start_ms"]) <= v.start_ms and int(r["window_end_ms"]) >= v.end_ms:
        sh_full.append(float(s))
e7 = json.load(open(EVIDENCE / "E7.json"))
skew, kurt = 0.0, 3.0
for res in e7.get("results", []):
    d = res.get("values", {}).get("dsr")
    if res.get("variant") == "leg_following" and d:
        skew, kurt = d["skew"], d["kurtosis"]
N_OBS = 11_664


def required_sr_annual(n_trials: int, var_period: float, p: float = 0.05) -> tuple[float, float]:
    sr_star = expected_max_sharpe(n_trials, var_period)
    lo, hi = 0.0, 5.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if probabilistic_sharpe_ratio(mid, sr_star, N_OBS, skew, kurt) >= 1 - p:
            hi = mid
        else:
            lo = mid
    return sr_star * math.sqrt(8760), hi * math.sqrt(8760)


print(
    f"(7) H1a moments skew {skew:.2f} kurtosis {kurt:.1f}; registered Sharpes {len(sh_all)}, full-window {len(sh_full)}"
)
for label, sh in (("R1: all registered trials", sh_all), ("R2: full-window trials", sh_full)):
    var_p = trial_sharpe_variance(sh)
    for n in (len(sh_all), len(sh_all) + 1):
        emax, req = required_sr_annual(n, var_p)
        print(
            f"    {label:28s} sd {math.sqrt(var_p * 8760):.2f}, N={n}: E[max SR] {emax:.2f} -> required net Sharpe {req:.2f}"  # noqa: E501
        )
print(f"    no deflation (PSR vs 0): required {required_sr_annual(1, 0.0)[1]:.2f}")
