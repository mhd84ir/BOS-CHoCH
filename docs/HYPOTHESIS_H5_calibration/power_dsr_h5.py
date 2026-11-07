"""E-55: the a-priori numbers of docs/HYPOTHESIS_H5.md — the σ_target bounds carried over from H3 §3.2 (§3.2), the
research-scale arithmetic at the directional book's measured scale factor (§3.3), the power statement and the T2 / T11
requirements on the decision window at H5's trial counts (§8, §12.4), rule R2's realised variance (§8).

Extends ``docs/decisions/h5_proposal_evidence/power_dsr_h5.py`` (the proposal's evidence, left in place) with the
sections of ``docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py``. Run from the repository root::

    .venv/bin/python docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py

Nothing here reads market data or a run: the inputs are the window length, the registry's committed trial rows
(``config/registered_trials_*.json``: the validation-reading trials of rule R1 — **88** the day H5 was proposed,
``docs/decisions/gate_c_h4.md`` §7; the train-only rows are skipped), the deflated-Sharpe inputs of H3's two decision
runs (``docs/decisions/gate_c_h3_evidence/E7.json``: the sample skewness and the non-excess kurtosis of H3b's hourly
returns on the whole decision window, which ``cts/validation/dsr.py::sample_moments`` reports) and the scale factors the
burn-in measured (``outputs_e55.txt``). The N values are 88 (the count at the draft), 90 (a kill after the two decision
runs), 100 / 101 (the threshold's step), 108 (the base plan), 123 (one variant), 126 (two variants and one grid) and 128
(the maximum of §9). The proposal's §1 table is reproduced at its own counts as the check.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path.cwd()))

from cts.validation.dsr import (  # noqa: E402
    expected_max_sharpe,
    minimum_backtest_length_hours,
    probabilistic_sharpe_ratio,
    trial_sharpe_variance,
)
from cts.validation.registry import registered_trial_files  # noqa: E402

WINDOW_START, WINDOW_END = "2021-02-01", "2025-05-31"
DAYS = int((np.datetime64(WINDOW_END) - np.datetime64(WINDOW_START)).astype(int) + 1)
HOURS = DAYS * 24
T_YEARS = DAYS / 365.0
WINDOW_START_MS = int(np.datetime64(WINDOW_START).astype("datetime64[ms]").astype(np.int64))
WINDOW_END_MS = int(np.datetime64(WINDOW_END).astype("datetime64[ms]").astype(np.int64)) + 24 * 3600 * 1000 - 1
HALT, BUDGET = 0.15, 0.25
STEP = 0.005
SCALE = 100_000.0
#: the scale factors the burn-in measured (outputs_e55.txt (A), f mean over the window's decisions, on 2020H2)
F_MEASURED = {
    "H5a σ 3 %": 0.067,
    "H5a σ 5 % (carried over)": 0.112,
    "H5a σ 8 %": 0.179,
    "H5b σ 5 %": 0.087,
}
E7_H3 = Path("docs/decisions/gate_c_h3_evidence/E7.json")
N_VALUES = (88, 90, 100, 101, 108, 123, 126, 128)
PROPOSAL_N = (88, 90, 96, 100, 101, 114, 118, 120, 130)


def required_annual_sr(n_trials: int, var_period: float, skew: float, kurt: float, p: float) -> float:
    """The smallest annualised Sharpe whose PSR against E[max SR] over ``n_trials`` reaches 1 − p (bisection)."""
    sr_star = expected_max_sharpe(n_trials, var_period)
    lo, hi = 0.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if probabilistic_sharpe_ratio(mid, sr_star, HOURS, skew, kurt) >= 1 - p:
            hi = mid
        else:
            lo = mid
    return hi * math.sqrt(8760)


def t11_required_sr(n_trials: int) -> float:
    lo, hi = 0.01, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if minimum_backtest_length_hours(n_trials, mid) <= HOURS:
            hi = mid
        else:
            lo = mid
    return hi


print(
    "# E-55: docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py, from the committed registered-trial files and Gate C "
    "evidence and the factors of outputs_e55.txt; no run read, no market data read"
)
print(f"decision window {WINDOW_START} → {WINDOW_END}: {DAYS} days = {HOURS} hours = {T_YEARS:.3f} years")

# ---- (A) σ_target from the two drawdown bounds: H3 §3.2's derivation, which depends on the window, the halt and the T9
# budget and not on the signal or the book's direction, so it carries over unchanged (docs/HYPOTHESIS_H5.md §3.2) ----
rng = np.random.default_rng(20261017)
n_paths = 20_000
r = rng.standard_normal((n_paths, DAYS)) / math.sqrt(365.0)  # unit annual volatility, zero drift, daily steps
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
    root = s * math.sqrt(T_YEARS)
    print(
        f"    at σ = {s:.1%}: expected max drawdown {theory * root:.2%}, p95 {p95_factor * root:.2%}, "
        f"p99 {p99_factor * root:.2%}; the 15 % halt is a {HALT / root:.2f} σ√T event"
    )

# ---- (B) the research scale against the minimum notionals, at the directional book's measured scale factors. The
# weights are inverse-volatility, so a name's notional differs from the mean; the mean per name is f × equity / n ------
print(f"(B) research scale {SCALE:,.0f} USD; mean per-name notional = f × equity / (names held):")
for label, f in (*F_MEASURED.items(), ("full factor", 1.0)):
    for n in (30, 25, 20):
        per = f * SCALE / n
        print(
            f"    {label:26s} f = {f:.3f}, {n} names: {per:7.0f} USD per name = {per / 5:6.1f} × 5 USDT (alts), "
            f"{per / 20:5.1f} × 20 USDT (ETH/LTC/LINK/BCH/ETC), {per / 50:5.1f} × 50 USDT (BTC)"
        )
f5 = F_MEASURED["H5a σ 5 % (carried over)"]
per5 = f5 * SCALE / 30
print(
    "    a rebalance delta is executed only above max(exchange minimum, 10 USD risk minimum): the book may drift from "
    f"its target by up to 10 USD per name per day, {10 / per5:.1%} of a {per5:.0f} USD position at f = {f5:.3f} and "
    f"{10 / (SCALE / 30):.2%} at f = 1"
)
print(
    f"    per-asset and order caps: {0.15 * SCALE:,.0f} USD = 15 % of the scale; at the full factor a name is "
    f"{SCALE / 30:,.0f} USD on the equal weight, 1/30 of equity"
)

# ---- (C) power on the decision window ---------------------------------------------------------------------------
se = math.sqrt(8760 / HOURS)
print(
    f"(C) se(annualised Sharpe) ≈ √(8760 / {HOURS}) = {se:.3f} (iid); "
    f"T1 (95 % CI lower bound > 0) needs SR > {1.96 * se:.2f}"
)
for hours, label in (
    (4416, "the six-month calibration window of §12.1"),
    (8784, "the twelve-month §8.1 burn-in window"),
):
    print(f"    for comparison, se on {label} ({hours} hours) ≈ {math.sqrt(8760 / hours):.2f}")

rows: list[dict[str, object]] = []
for file in registered_trial_files():
    raw = json.loads(file.read_text())
    rows += [t for t in (raw["trials"] if isinstance(raw, dict) else raw) if t.get("reads_validation")]
full_window: list[tuple[str, float]] = []
for row in rows:
    metrics = row.get("metrics_json") or row.get("metrics") or {}
    if isinstance(metrics, str):
        metrics = json.loads(metrics)
    sharpe = metrics.get("sharpe_naive") if isinstance(metrics, dict) else None
    spans = int(str(row["window_start_ms"])) <= WINDOW_START_MS and int(str(row["window_end_ms"])) >= WINDOW_END_MS
    if sharpe is not None and spans:
        full_window.append((str(row["trial_id"]), float(sharpe)))
var_full = trial_sharpe_variance([s for _, s in full_window])
sd_full = math.sqrt(var_full * 8760)
lowest, highest = min(full_window, key=lambda x: x[1]), max(full_window, key=lambda x: x[1])
print(
    f"    registry: {len(rows)} validation-reading trials (rule R1 starts N at {len(rows)}), {len(full_window)} span "
    f"H5's full decision window with a Sharpe (H3's 46 and h4-h4a-1x), sd {sd_full:.3f} per year from {lowest[1]:.2f} "
    f"({lowest[0]}) to {highest[1]:.2f} ({highest[0]}): rule R2's V exists before the first H5 decision run"
)

e7 = json.loads(E7_H3.read_text())
moments: dict[str, tuple[float, float]] = {}
for res in e7["results"]:
    if isinstance(res, dict):
        dsr = (res.get("values") or {}).get("dsr")
        if isinstance(dsr, dict) and "skew" in dsr:
            moments[str(res.get("variant"))] = (float(dsr["skew"]), float(dsr["kurtosis"]))
skew, kurt = moments["rank_carry_buffered"]
print(
    f"    return moments used: H3b's hourly returns on the whole decision window (gate_c_h3_evidence/E7.json) skew "
    f"{skew:.2f}, kurtosis {kurt:.1f} (non-excess, as sample_moments reports it); and normal (0, 3)"
)

print("    T2 (DSR p < 0.05 for N ≤ 100, < 0.01 above): net annualised Sharpe required on the decision window")
print(
    f"      N   | threshold | E[max SR] at sd {sd_full:.2f} | sd 0.50 | realised sd {sd_full:.2f} | sd 1.00 "
    "(H3b's moments)"
)
for n in N_VALUES:
    p = 0.05 if n <= 100 else 0.01
    emax = expected_max_sharpe(n, var_full) * math.sqrt(8760)
    cells = [required_annual_sr(n, sd**2 / 8760, skew, kurt, p) for sd in (0.50, sd_full, 1.00)]
    print(f"      {n:3d} | {p:9.2f} | {emax:20.2f} | {cells[0]:7.2f} | {cells[1]:16.2f} | {cells[2]:7.2f}")
print("    the same under a normal (0, 3): sd 0.50 | realised | sd 1.00")
for n in N_VALUES:
    p = 0.05 if n <= 100 else 0.01
    cells = [required_annual_sr(n, sd**2 / 8760, 0.0, 3.0, p) for sd in (0.50, sd_full, 1.00)]
    print(f"      {n:3d} | {p:9.2f} | {cells[0]:7.2f} | {cells[1]:7.2f} | {cells[2]:7.2f}")
print("    the proposal's table (docs/decisions/h5_proposal.md §1 item 2; the check)")
for n in PROPOSAL_N:
    p = 0.05 if n <= 100 else 0.01
    cells = [required_annual_sr(n, sd**2 / 8760, skew, kurt, p) for sd in (0.50, sd_full, 1.00)]
    print(f"      {n:3d} | {p:.2f} | {cells[0]:7.2f} | {cells[1]:16.2f} | {cells[2]:7.2f}")
print("    T11 (MinBTL ≤ actual hours): required annualised Sharpe")
for n in N_VALUES:
    print(
        f"      N = {n:3d}: SR ≥ {t11_required_sr(n):.2f} (MinBTL at SR 1.0: "
        f"{minimum_backtest_length_hours(n, 1.0):,.0f} h; at 1.5: {minimum_backtest_length_hours(n, 1.5):,.0f} h)"
    )
print(f"    no deflation (PSR vs 0 at p < 0.05, normal): SR > {required_annual_sr(1, 0.0, 0.0, 3.0, 0.05):.2f}")
print(
    "    the INCONCLUSIVE band (docs/HYPOTHESIS_H5.md §8, §11): a net Sharpe above T1's "
    f"{1.96 * se:.2f} and T11's requirement but below T2's at the count the gate sees"
)
