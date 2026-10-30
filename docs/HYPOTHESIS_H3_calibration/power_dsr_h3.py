"""E-47: the a-priori numbers of docs/HYPOTHESIS_H3.md — σ_target from the drawdown bounds (§3), the research-scale
arithmetic (§3), the power statement and the T2/T11 requirements on the decision window (§8), the R2 fallback (§8).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/power_dsr_h3.py [artifacts/runs/<rank_carry 1x run>]

Nothing here reads market data: the inputs are the window length, the registry's committed trial rows
(``config/registered_trials_*.json``: the validation-reading trials of rule R1 — 38 at the draft, **39** at the freeze
with the orchestrator's one-day probe ``probe-h1-val``, E-48 / docs/decisions/h3_freeze.md D1; the train-only rows of
``registered_trials_h3_dev.json`` and ``probe-h3dev-train`` are skipped) and, for the return moments, the hourly returns
of the burn-in run given on the command line (default: the rank_carry 1× calibration run; the 2026-10-23 audit run
``artifacts/runs/audit-rank_carry-burnin-2020H2`` is byte-identical in ``equity.csv``). The N values are 39 (the
count at the freeze), 72 (39 + the 33 trials of a campaign without a grid) and 119 (39 + the ceiling of 80);
E-47's run at 38 / 71 / 118 is the ``(C)`` block of ``outputs.txt``, E-48's is ``power_dsr_h3_e48.txt``.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

from cts.backtest.splits import DEFAULT_SPLITS_PATH, Splits
from cts.validation.dsr import (
    expected_max_sharpe,
    minimum_backtest_length_hours,
    probabilistic_sharpe_ratio,
    sample_moments,
    trial_sharpe_variance,
)
from cts.validation.registry import registered_trial_files

WINDOW_START, WINDOW_END = "2021-02-01", "2025-05-31"
DAYS = (np.datetime64(WINDOW_END) - np.datetime64(WINDOW_START)).astype(int) + 1
HOURS = int(DAYS) * 24
T_YEARS = DAYS / 365.0
HALT, BUDGET = 0.15, 0.25
STEP = 0.005
SCALE = 10_000.0
run = Path(sys.argv[1] if len(sys.argv) > 1 else "artifacts/runs/e47-calibration-rank_carry-burnin-2020H2-1x")

print(f"decision window {WINDOW_START} → {WINDOW_END}: {DAYS} days = {HOURS} hours = {T_YEARS:.3f} years")

# ---- (A) σ_target from the two drawdown bounds (proposal §3; T9 budget) ------------------------------------------
rng = np.random.default_rng(20261017)
n_paths = 20_000
r = rng.standard_normal((n_paths, int(DAYS))) / math.sqrt(365.0)  # unit annual volatility, zero drift, daily steps
paths = np.hstack([np.zeros((n_paths, 1)), np.cumsum(r, axis=1)])
dd = (np.maximum.accumulate(paths, axis=1) - paths).max(axis=1) / math.sqrt(T_YEARS)
mean_factor, p95_factor, p99_factor = float(dd.mean()), float(np.quantile(dd, 0.95)), float(np.quantile(dd, 0.99))
theory = math.sqrt(math.pi / 2)
sigma_halt = HALT / (theory * math.sqrt(T_YEARS))
sigma_budget = BUDGET / (p95_factor * math.sqrt(T_YEARS))
chosen = math.floor(min(sigma_halt, sigma_budget) / STEP) * STEP
print(
    f"(A) max drawdown of a driftless path over T as a multiple of σ√T: mean {mean_factor:.3f} (continuous-time theory "
    f"√(π/2) = {theory:.4f}), p95 {p95_factor:.3f}, p99 {p99_factor:.3f} ({n_paths} daily-step paths, seed 20261017)"
)
print(
    f"    halt bound: 1.2533 σ √T ≤ {HALT:.0%} → σ ≤ {sigma_halt:.4f}; budget bound (T9): p95 ≤ {BUDGET:.0%} → σ ≤ "
    f"{sigma_budget:.4f}; the smaller, floored to the {STEP:.1%} step → σ_target = {chosen:.3f}"
)
for s in (0.03, chosen, 0.08):
    print(
        f"    at σ = {s:.1%}: expected max drawdown {theory * s * math.sqrt(T_YEARS):.2%}, p95 {p95_factor * s * math.sqrt(T_YEARS):.2%}, "  # noqa: E501
        f"p99 {p99_factor * s * math.sqrt(T_YEARS):.2%}; the 15 % halt is a {HALT / (s * math.sqrt(T_YEARS)):.2f} σ√T event"  # noqa: E501
    )

# ---- (B) research scale against the minimum notionals ------------------------------------------------------------
print(f"(B) research scale {SCALE:,.0f} USD; per-name notional = f × equity / (2 × leg size):")
for n_leg in (6, 5, 4):
    for f in (0.19, 1.0):
        per = f * SCALE / (2 * n_leg)
        print(
            f"    leg size {n_leg}, f = {f:.2f}: {per:7.0f} USD per name = {per / 5:5.1f} × 5 USDT (alts), {per / 20:4.1f} × 20 USDT "  # noqa: E501
            f"(ETH/LTC/LINK/BCH/ETC), {per / 50:4.1f} × 50 USDT (BTC)"
        )
print(
    "    a rebalance delta is executed only above max(exchange minimum, 10 USD risk minimum): the book may drift from its "  # noqa: E501
    f"target by up to 10 USD per name per day, {10 / (0.19 * SCALE / 12):.1%} of a 158 USD position at f = 0.19 and "
    f"{10 / (SCALE / 12):.1%} at f = 1"
)

# ---- (C) power on the decision window ----------------------------------------------------------------------------
se = math.sqrt(8760 / HOURS)
print(
    f"(C) se(annualised Sharpe) ≈ √(8760 / {HOURS}) = {se:.3f} (iid); T1 (95 % CI lower bound > 0) needs SR > {1.96 * se:.2f}"  # noqa: E501
)

rows = []
for file in registered_trial_files():
    raw = json.loads(file.read_text())
    # rule R1 counts validation-reading trials only (the H3-dev development rows and probe-h3dev-train are train-only)
    rows += [r for r in (raw["trials"] if isinstance(raw, dict) else raw) if r.get("reads_validation")]
splits = Splits.load(DEFAULT_SPLITS_PATH)
v = splits.get("validation")
sh_all, sh_full = [], []
for row in rows:
    mj = row.get("metrics_json") or row.get("metrics") or {}
    if isinstance(mj, str):
        mj = json.loads(mj)
    s = mj.get("sharpe_naive") if isinstance(mj, dict) else None
    if s is None:
        continue
    sh_all.append(float(s))
    if int(row["window_start_ms"]) <= v.start_ms and int(row["window_end_ms"]) >= v.end_ms:
        sh_full.append(float(s))
print(
    f"    registry: {len(rows)} validation-reading trials (rule R1 starts N at {len(rows)}), {len(sh_all)} with a Sharpe, "  # noqa: E501
    f"{len(sh_full)} spanning the whole validation split; none spans the H3 decision window, so rule R2's V falls back to "  # noqa: E501
    f"all {len(sh_all)} (sd {math.sqrt(trial_sharpe_variance(sh_all) * 8760):.2f}) until the first H3 full-window trials exist"  # noqa: E501
)

eq = [float(r["equity_usd"]) for r in csv.DictReader(open(run / "equity.csv"))]
rets = np.diff(eq) / np.array(eq[:-1])
skew, kurt = sample_moments(rets)
print(
    f"    return moments used: burn-in rank_carry hourly returns skew {skew:.2f} kurtosis {kurt:.1f}; and normal (0, 3)"
)


def required_annual_sr(n_trials: int, var_period: float, sk: float, ku: float, p: float = 0.05) -> float:
    sr_star = expected_max_sharpe(n_trials, var_period)
    lo, hi = 0.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if probabilistic_sharpe_ratio(mid, sr_star, HOURS, sk, ku) >= 1 - p:
            hi = mid
        else:
            lo = mid
    return hi * math.sqrt(8760)


print("    T2 (DSR p < 0.05 for N ≤ 100, < 0.01 above): net annualised Sharpe required on the decision window")
scenarios = [
    (f"R2 fallback: all {len(sh_all)} registered Sharpes", trial_sharpe_variance(sh_all)),
    ("30 full-validation-window H1 trials (reference)", trial_sharpe_variance(sh_full)),
    ("H3 full-window trials with sd 0.25", 0.25**2 / 8760),
    ("H3 full-window trials with sd 0.50", 0.50**2 / 8760),
    ("H3 full-window trials with sd 1.00", 1.0**2 / 8760),
]
for n in (39, 72, 119):
    p = 0.05 if n <= 100 else 0.01
    for label, var_p in scenarios:
        emax = expected_max_sharpe(n, var_p) * math.sqrt(8760)
        req_n = required_annual_sr(n, var_p, 0.0, 3.0, p)
        req_m = required_annual_sr(n, var_p, skew, kurt, p)
        print(
            f"      N = {n:3d} (p < {p}): {label:48s} E[max SR] {emax:5.2f} → required {req_n:5.2f} (normal) / {req_m:5.2f} (burn-in moments)"  # noqa: E501
        )
print("    T11 (MinBTL ≤ actual hours): required annualised Sharpe")
for n in (39, 72, 119):
    lo, hi = 0.01, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if minimum_backtest_length_hours(n, mid) <= HOURS:
            hi = mid
        else:
            lo = mid
    print(
        f"      N = {n:3d}: SR ≥ {hi:.2f} (MinBTL at SR 1.0: {minimum_backtest_length_hours(n, 1.0):,.0f} h; at 1.5: {minimum_backtest_length_hours(n, 1.5):,.0f} h)"  # noqa: E501
    )
print(f"    no deflation (PSR vs 0 at p < 0.05, normal): SR > {required_annual_sr(1, 0.0, 0.0, 3.0):.2f}")
