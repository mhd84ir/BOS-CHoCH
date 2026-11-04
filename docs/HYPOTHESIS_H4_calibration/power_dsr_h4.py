"""E-52b: the a-priori numbers of docs/HYPOTHESIS_H4.md — the σ_target bounds carried over from H3 §3.2 (§3.2), the
research-scale arithmetic at the momentum basket's measured scale factor (§3.3), the power statement and the T2 / T11
requirements on the decision window at H4's trial counts (§8, §12.4), rule R2's realised variance (§8).

Modelled on ``docs/HYPOTHESIS_H3_calibration/power_dsr_h3.py`` (E-47 / E-48). Run from the repository root with
``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py

Nothing here reads market data: the inputs are the window length, the registry's committed trial rows
(``config/registered_trials_*.json``: the validation-reading trials of rule R1 — **87** the day H4 was proposed,
``docs/decisions/gate_c_h3.md``; the train-only rows are skipped), the deflated-Sharpe inputs the H3 gate recorded for
its two decision runs (``docs/decisions/gate_c_h3_evidence/E7.json``: the sample skewness and the non-excess kurtosis
of H3b's hourly returns on the whole decision window, which ``cts/validation/dsr.py::sample_moments`` reports), and the
scale factor the burn-in measured for the momentum basket (``outputs_e52.txt``: ``f`` mean 0.126 at σ_target 5 %). The N
values are 87 (the count at the freeze), 95 (87 + the 8 trials of the decided campaign without a grid), 100 / 101 (the
threshold's step), 113 (87 + 26, one grid), 114 (87 + the maximum of §9, 27; the sheet's A2) and 135 (the proposal's
last row), with 99, 117 and 119 (the two-variant budget of the draft) kept so that ``power_dsr_h4_e52b.txt`` stays
comparable; the H3 document's figures at N = 72 and 119 under a normal are reproduced as the check
(``power_dsr_h3_e48.txt``). ``power_dsr_h4_e53.txt`` is this script's output at the freeze (E-53).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from cts.validation.dsr import (
    expected_max_sharpe,
    minimum_backtest_length_hours,
    probabilistic_sharpe_ratio,
    trial_sharpe_variance,
)
from cts.validation.registry import registered_trial_files

WINDOW_START, WINDOW_END = "2021-02-01", "2025-05-31"
DAYS = (np.datetime64(WINDOW_END) - np.datetime64(WINDOW_START)).astype(int) + 1
HOURS = int(DAYS) * 24
T_YEARS = DAYS / 365.0
WINDOW_START_MS = int(np.datetime64(WINDOW_START).astype("datetime64[ms]").astype(np.int64))
WINDOW_END_MS = int(np.datetime64(WINDOW_END).astype("datetime64[ms]").astype(np.int64)) + 24 * 3600 * 1000 - 1
HALT, BUDGET = 0.15, 0.25
STEP = 0.005
SCALE = 10_000.0
#: the scale factor the burn-in measured for the momentum basket at σ_target 5 % (outputs_e52.txt, f mean of
#: e52-calibration-rank_momentum-burnin-2020H2-1x) and at the two sensitivities
F_MEASURED = {"σ 3 %": 0.075, "σ 5 % (carried over)": 0.126, "σ 8 %": 0.201}
E7_H3 = Path("docs/decisions/gate_c_h3_evidence/E7.json")
N_VALUES = (87, 95, 99, 100, 101, 113, 114, 117, 119, 135)
H3_CHECK_N = (72, 119)

print(f"decision window {WINDOW_START} → {WINDOW_END}: {DAYS} days = {HOURS} hours = {T_YEARS:.3f} years")

# ---- (A) σ_target from the two drawdown bounds — H3 §3.2's derivation, which depends on the window, the halt and the
# T9 budget and not on the signal, so it carries over unchanged (docs/HYPOTHESIS_H4.md §3.2) ----------------------
rng = np.random.default_rng(20261017)
n_paths = 20_000
r = rng.standard_normal((n_paths, int(DAYS))) / math.sqrt(365.0)  # unit annual volatility, zero drift, daily steps
paths = np.hstack([np.zeros((n_paths, 1)), np.cumsum(r, axis=1)])
dd = (np.maximum.accumulate(paths, axis=1) - paths).max(axis=1) / math.sqrt(T_YEARS)
mean_factor, p95_factor, p99_factor = float(dd.mean()), float(np.quantile(dd, 0.95)), float(np.quantile(dd, 0.99))
del r, paths, dd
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
    f"{sigma_budget:.4f}; the smaller, floored to the {STEP:.1%} step → σ_target = {chosen:.3f} (H3 §3.2, unchanged)"
)
for s in (0.03, chosen, 0.08):
    print(
        f"    at σ = {s:.1%}: expected max drawdown {theory * s * math.sqrt(T_YEARS):.2%}, p95 {p95_factor * s * math.sqrt(T_YEARS):.2%}, "  # noqa: E501
        f"p99 {p99_factor * s * math.sqrt(T_YEARS):.2%}; the 15 % halt is a {HALT / (s * math.sqrt(T_YEARS)):.2f} σ√T event"  # noqa: E501
    )

# ---- (B) research scale against the minimum notionals, at the momentum basket's measured scale factor ------------
print(f"(B) research scale {SCALE:,.0f} USD; per-name notional = f × equity / (2 × leg size):")
for label, f in (*F_MEASURED.items(), ("full factor", 1.0)):
    for n_leg in (6, 5, 4):
        per = f * SCALE / (2 * n_leg)
        print(
            f"    {label:22s} f = {f:.3f}, leg size {n_leg}: {per:7.0f} USD per name = {per / 5:5.1f} × 5 USDT (alts), "
            f"{per / 20:4.1f} × 20 USDT (ETH/LTC/LINK/BCH/ETC), {per / 50:4.1f} × 50 USDT (BTC)"
        )
f5 = F_MEASURED["σ 5 % (carried over)"]
print(
    "    a rebalance delta is executed only above max(exchange minimum, 10 USD risk minimum): the book may drift from its "  # noqa: E501
    f"target by up to 10 USD per name per day, {10 / (f5 * SCALE / 12):.1%} of a {f5 * SCALE / 12:.0f} USD position at "
    f"f = {f5:.3f} and {10 / (SCALE / 12):.1%} at f = 1"
)

# ---- (C) power on the decision window ----------------------------------------------------------------------------
se = math.sqrt(8760 / HOURS)
print(
    f"(C) se(annualised Sharpe) ≈ √(8760 / {HOURS}) = {se:.3f} (iid); T1 (95 % CI lower bound > 0) needs SR > {1.96 * se:.2f}"  # noqa: E501
)
for hours, label in (
    (4416, "the six-month calibration window of §12.1"),
    (8784, "the twelve-month §8.1 burn-in window"),
):
    print(f"    for comparison, se on {label} ({hours} hours) ≈ {math.sqrt(8760 / hours):.2f}")

rows = []
for file in registered_trial_files():
    raw = json.loads(file.read_text())
    # rule R1 counts validation-reading trials only (the H3-dev / H4-dev development rows and the probes are train-only)
    rows += [t for t in (raw["trials"] if isinstance(raw, dict) else raw) if t.get("reads_validation")]
sh_all, sh_full = [], []
for row in rows:
    mj = row.get("metrics_json") or row.get("metrics") or {}
    if isinstance(mj, str):
        mj = json.loads(mj)
    s = mj.get("sharpe_naive") if isinstance(mj, dict) else None
    if s is None:
        continue
    sh_all.append(float(s))
    if int(row["window_start_ms"]) <= WINDOW_START_MS and int(row["window_end_ms"]) >= WINDOW_END_MS:
        sh_full.append(float(s))
var_full = trial_sharpe_variance(sh_full)
print(
    f"    registry: {len(rows)} validation-reading trials (rule R1 starts N at {len(rows)}), {len(sh_all)} with a "
    f"Sharpe; {len(sh_full)} span H4's full decision window (H3's completed decision-window rows), sd "
    f"{math.sqrt(var_full * 8760):.2f} per year from {min(sh_full):.2f} to {max(sh_full):.2f} — rule R2's V exists "
    "before the first H4 decision run (the H3 rows share the window) and never falls back"
)

e7 = json.loads(E7_H3.read_text())
dsr_rows = [res for res in e7["results"] if isinstance(res, dict)]
moments: dict[str, tuple[float, float]] = {}
for res in dsr_rows:
    values = res.get("values", {})
    d = values.get("dsr") if isinstance(values, dict) else None
    if isinstance(d, dict) and "skew" in d and "kurtosis" in d:
        moments[str(res.get("variant"))] = (float(d["skew"]), float(d["kurtosis"]))
h3b_skew, h3b_kurt = moments["rank_carry_buffered"]
print(
    f"    return moments used: H3b's hourly returns on the whole decision window (gate_c_h3_evidence/E7.json) skew "
    f"{h3b_skew:.2f}, kurtosis {h3b_kurt:.1f} (non-excess, as sample_moments reports it); H3a's skew "
    f"{moments['rank_carry'][0]:.2f}, kurtosis {moments['rank_carry'][1]:.1f}; and normal (0, 3)"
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


scenarios = [
    (f"V realised: the {len(sh_full)} H3 decision-window rows (sd {math.sqrt(var_full * 8760):.2f})", var_full),
    ("full-window trials with sd 0.25", 0.25**2 / 8760),
    ("full-window trials with sd 0.50", 0.50**2 / 8760),
    ("full-window trials with sd 1.00", 1.0**2 / 8760),
]
print("    T2 (DSR p < 0.05 for N ≤ 100, < 0.01 above): net annualised Sharpe required on the decision window")
for n in N_VALUES:
    p = 0.05 if n <= 100 else 0.01
    for label, var_p in scenarios:
        emax = expected_max_sharpe(n, var_p) * math.sqrt(8760)
        req_n = required_annual_sr(n, var_p, 0.0, 3.0, p)
        req_m = required_annual_sr(n, var_p, h3b_skew, h3b_kurt, p)
        print(
            f"      N = {n:3d} (p < {p}): {label:58s} E[max SR] {emax:5.2f} → required {req_n:5.2f} (normal) / {req_m:5.2f} (H3b's moments)"  # noqa: E501
        )
print(
    "    the proposal's table (docs/decisions/h4_proposal.md §1 item 2; H3b's moments): N × sd of the full-window SRs"
)
print("      N   | threshold | sd 0.50 | sd 0.63 (H3's realised) | sd 1.00")
for n in N_VALUES:
    p = 0.05 if n <= 100 else 0.01
    cells = [required_annual_sr(n, sd**2 / 8760, h3b_skew, h3b_kurt, p) for sd in (0.50, 0.63, 1.00)]
    print(f"      {n:3d} | {p:9.2f} | {cells[0]:7.2f} | {cells[1]:23.2f} | {cells[2]:7.2f}")
print("    the H3 document's check (docs/HYPOTHESIS_H3.md §8, power_dsr_h3_e48.txt; normal, sd 0.25 / 0.50 / 1.00)")
for n in H3_CHECK_N:
    p = 0.05 if n <= 100 else 0.01
    cells = [required_annual_sr(n, sd**2 / 8760, 0.0, 3.0, p) for sd in (0.25, 0.50, 1.00)]
    print(f"      N = {n:3d} (p < {p}): {cells[0]:.2f} / {cells[1]:.2f} / {cells[2]:.2f}")
print("    T11 (MinBTL ≤ actual hours): required annualised Sharpe")
for n in N_VALUES:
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
print(
    "    the INCONCLUSIVE band (docs/HYPOTHESIS_H4.md §8, §11): a net Sharpe above T1's "
    f"{1.96 * se:.2f} and T11's requirement but below T2's at the count the gate sees"
)
