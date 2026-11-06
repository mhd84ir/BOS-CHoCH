"""docs/decisions/h5_proposal.md §1 item 2: the T2 / T11 requirement on the decision window at N = 88 and at the counts
a fifth family would reach, with rule R2's variance from every committed validation-reading row that spans the window
(H3's 46 and H4's 1). Mirrors docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py (C); reads only
config/registered_trials_*.json and docs/decisions/gate_c_h3_evidence/E7.json — no market data, no registry.

Run from the repository root::

    PYTHONPATH=. .venv/bin/python docs/decisions/h5_proposal_evidence/power_dsr_h5.py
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
DAYS = int((np.datetime64(WINDOW_END) - np.datetime64(WINDOW_START)).astype(int) + 1)
HOURS = DAYS * 24
WINDOW_START_MS = int(np.datetime64(WINDOW_START).astype("datetime64[ms]").astype(np.int64))
WINDOW_END_MS = int(np.datetime64(WINDOW_END).astype("datetime64[ms]").astype(np.int64)) + 24 * 3600 * 1000 - 1
E7_H3 = Path("docs/decisions/gate_c_h3_evidence/E7.json")
#: 88 today; 90 after two decision runs; 100 / 101 the threshold's step; 114–124 the budgets of §3 (one variant 119,
#: two variants 122–124); 130 for the slope
N_VALUES = (88, 90, 96, 100, 101, 114, 118, 120, 130)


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


rows: list[dict[str, object]] = []
for file in registered_trial_files():
    raw = json.loads(file.read_text())
    rows += [t for t in (raw["trials"] if isinstance(raw, dict) else raw) if t.get("reads_validation")]
full_window: list[tuple[str, float]] = []
for row in rows:
    metrics = row.get("metrics_json") or {}
    if isinstance(metrics, str):
        metrics = json.loads(metrics)
    sharpe = metrics.get("sharpe_naive") if isinstance(metrics, dict) else None
    spans = int(row["window_start_ms"]) <= WINDOW_START_MS and int(row["window_end_ms"]) >= WINDOW_END_MS  # type: ignore[arg-type]
    if sharpe is not None and spans:
        full_window.append((str(row["trial_id"]), float(sharpe)))
sharpes = [s for _, s in full_window]
var_full = trial_sharpe_variance(sharpes)
sd_full = math.sqrt(var_full * 8760)
lowest, highest = min(full_window, key=lambda x: x[1]), max(full_window, key=lambda x: x[1])
print(
    f"rows (rule R1) {len(rows)}; full-window rows with a Sharpe {len(full_window)}; sd {sd_full:.3f}/yr, "
    f"min {lowest[1]:.2f} ({lowest[0]}), max {highest[1]:.2f} ({highest[0]})"
)
print("H4 row:", [x for x in full_window if x[0].startswith("h4-")])

e7 = json.loads(E7_H3.read_text())
moments: dict[str, tuple[float, float]] = {}
for res in e7["results"]:
    if isinstance(res, dict):
        dsr = (res.get("values") or {}).get("dsr")
        if isinstance(dsr, dict) and "skew" in dsr:
            moments[str(res.get("variant"))] = (float(dsr["skew"]), float(dsr["kurtosis"]))
skew, kurt = moments["rank_carry_buffered"]
print(f"H3b moments skew {skew:.2f} kurt {kurt:.1f}")

se = math.sqrt(8760 / HOURS)
print(f"HOURS {HOURS}; se {se:.3f}; T1 needs > {1.96 * se:.2f}")
print(f"N   | p    | sd 0.50 | realised sd {sd_full:.2f} | sd 1.00   (H3b's moments)")
for n in N_VALUES:
    p = 0.05 if n <= 100 else 0.01
    cells = [required_annual_sr(n, sd**2 / 8760, skew, kurt, p) for sd in (0.50, sd_full, 1.00)]
    print(f"{n:3d} | {p:.2f} | {cells[0]:7.2f} | {cells[1]:16.2f} | {cells[2]:7.2f}")
print("T11: required SR at N = " + "; ".join(f"{n}: {t11_required_sr(n):.2f}" for n in (88, 101, 120)))
