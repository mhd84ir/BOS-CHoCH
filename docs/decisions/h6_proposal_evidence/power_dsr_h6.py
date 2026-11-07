"""The arithmetic of docs/decisions/h6_proposal.md §1: T1, T2 and T11 at the counts a sixth family can reach, with
power.

Extends ``docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py`` (C), which stays in place, with the budgets of the
proposal's §3 and with the probability of clearing each hurdle at a stated true Sharpe. Run from the repository
root::

    .venv/bin/python docs/decisions/h6_proposal_evidence/power_dsr_h6.py

Nothing here reads market data or a run: the inputs are the window length, the committed trial rows of the
registry (``config/registered_trials_*.json``, the validation-reading trials of rule R1; **88** after H5's
closure, ``docs/decisions/gate_c_h5.md`` §6) and the deflated-Sharpe inputs of H3's decision runs
(``docs/decisions/gate_c_h3_evidence/E7.json``: the skewness and the non-excess kurtosis of H3b's hourly returns).
The power is the normal approximation ``P(measured SR ≥ required | true SR)`` with the iid standard error, which
the H1 bootstrap widths confirmed (``docs/decisions/next_family_proposal.md`` §1); it is an arithmetic statement
about the gate and says nothing about any candidate. The fifth proposal's table is reproduced as the check.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats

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
WINDOW_START_MS = int(np.datetime64(WINDOW_START).astype("datetime64[ms]").astype(np.int64))
WINDOW_END_MS = int(np.datetime64(WINDOW_END).astype("datetime64[ms]").astype(np.int64)) + 24 * 3600 * 1000 - 1
E7_H3 = Path("docs/decisions/gate_c_h3_evidence/E7.json")
#: (N, what reaches it); the budgets are the proposal's §3: decision runs, cost re-runs, the twin at 1× and its three
#: re-runs (the five H3 rows adopted at no read), the grid, the inverted runs
BUDGETS = (
    (88, "no new trial"),
    (89, "one variant killed on its decision run"),
    (90, "two variants killed on their decision runs"),
    (100, "12 trials: the last count at p < 0.05"),
    (101, "the 13th trial: the first count at p < 0.01"),
    (112, "one variant + twin + 15-point grid + 1 inverted: 1 + 3 + 4 + 15 + 1 = 24"),
    (117, "two variants + twin + 15-point grid + 2 inverted: 2 + 6 + 4 + 15 + 2 = 29"),
    (120, "the same with an 18-point grid: 32"),
    (125, "two variants, 15-point grid, three baselines at a new scale: 2 + 6 + 12 + 15 + 2 = 37"),
)
TRUE_SHARPES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
CHECK_N = (88, 90, 96, 100, 101, 114, 118, 120, 130)
OTHER_WINDOWS = (
    ("2022-01-01", "2025-05-31", "positioning data for most names (h5_proposal.md §2), no burn-in"),
    ("2023-01-01", "2025-05-31", "the same with 2022 cut off as a burn-in"),
)


def required_annual_sr(
    n_trials: int, var_period: float, skew: float, kurt: float, p: float, hours: int = HOURS
) -> float:
    """The smallest annualised Sharpe whose PSR against E[max SR] over ``n_trials`` reaches 1 − p (bisection)."""
    sr_star = expected_max_sharpe(n_trials, var_period)
    lo, hi = 0.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if probabilistic_sharpe_ratio(mid, sr_star, hours, skew, kurt) >= 1 - p:
            hi = mid
        else:
            lo = mid
    return hi * math.sqrt(8760)


def t11_required_sr(n_trials: int, hours: int = HOURS) -> float:
    lo, hi = 0.01, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if minimum_backtest_length_hours(n_trials, mid) <= hours:
            hi = mid
        else:
            lo = mid
    return hi


def threshold(n: int) -> float:
    return 0.05 if n <= 100 else 0.01


print(
    "# docs/decisions/h6_proposal_evidence/power_dsr_h6.py, from the committed registered-trial files and "
    "gate_c_h3_evidence/E7.json; no run read, no market data read"
)
se = math.sqrt(8760 / HOURS)
print(f"decision window {WINDOW_START} → {WINDOW_END}: {DAYS} days = {HOURS} hours; se(annualised Sharpe) ≈ {se:.3f}")
print(f"T1 (95 % CI lower bound > 0) needs SR > {1.96 * se:.2f}")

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
    f"registry: {len(rows)} validation-reading trials (rule R1's N), {len(full_window)} span the full decision window "
    f"with a Sharpe, sd {sd_full:.3f} per year from {lowest[1]:.2f} ({lowest[0]}) to {highest[1]:.2f} ({highest[0]})"
)
e7 = json.loads(E7_H3.read_text())
moments: dict[str, tuple[float, float]] = {}
for res in e7["results"]:
    if isinstance(res, dict):
        dsr = (res.get("values") or {}).get("dsr")
        if isinstance(dsr, dict) and "skew" in dsr:
            moments[str(res.get("variant"))] = (float(dsr["skew"]), float(dsr["kurtosis"]))
skew, kurt = moments["rank_carry_buffered"]
print(f"return moments: H3b's hourly returns on the whole decision window, skew {skew:.2f}, kurtosis {kurt:.1f}")

print("\n(A) T2's requirement: the net annualised Sharpe the gate needs, by the count it sees")
print(f"   N | p    | sd 0.50 | realised {sd_full:.2f} | sd 1.00 | T11 | E[max SR] at {sd_full:.2f} | what reaches it")
required: dict[int, float] = {}
for n, why in BUDGETS:
    p = threshold(n)
    cells = [required_annual_sr(n, sd**2 / 8760, skew, kurt, p) for sd in (0.50, sd_full, 1.00)]
    required[n] = cells[1]
    emax = expected_max_sharpe(n, var_full) * math.sqrt(8760)
    print(
        f" {n:3d} | {p:.2f} | {cells[0]:7.2f} | {cells[1]:13.2f} | {cells[2]:7.2f} | {t11_required_sr(n):.2f} | "
        f"{emax:14.2f} | {why}"
    )

print("\n(B) power on the 4.3-year window: P(measured SR clears the hurdle | true net SR), iid se, the realised sd")
print("   hurdle                     | " + " | ".join(f"SR {s:.1f}" for s in TRUE_SHARPES))
power_rows = [("T1 (the INCONCLUSIVE band's floor)", 1.96 * se)]
power_rows += [(f"T2 at N = {n} (needs {required[n]:.2f})", required[n]) for n in (100, 101, 117, 125)]
for label, hurdle in power_rows:
    cells = [f"{float(stats.norm.sf((hurdle - s) / se)):6.1%}" for s in TRUE_SHARPES]
    print(f"   {label:34s} | " + " | ".join(cells))

print(
    "\n(C) a shorter window, as a family on data that starts later would have (T2 at N = 101, the "
    "realised sd if R2 held)"
)
for start, end, why in OTHER_WINDOWS:
    days = int((np.datetime64(end) - np.datetime64(start)).astype(int) + 1)
    hours = days * 24
    s = math.sqrt(8760 / hours)
    req = required_annual_sr(101, var_full, skew, kurt, 0.01, hours)
    print(
        f"   {start} → {end}: {days} days = {hours} hours = {days / 365:.2f} years, se {s:.3f}, T1 "
        f"needs {1.96 * s:.2f}, "
        f"T2 at N = 101 needs {req:.2f}, T11 {t11_required_sr(101, hours):.2f} ({why})"
    )
print(
    "   rule R2's V counts the validation-reading trials whose window equals the family's full "
    "decision window: none of the "
    "47 rows has that window, so V would be the family's own rows, and the gate refuses T2 under the fallback scope"
)

print("\n(D) the check: docs/decisions/h5_proposal.md §1 item 2's table (h5_proposal_evidence/power_dsr_h5.txt)")
for n in CHECK_N:
    p = threshold(n)
    cells = [required_annual_sr(n, sd**2 / 8760, skew, kurt, p) for sd in (0.50, sd_full, 1.00)]
    print(f"   {n:3d} | {p:.2f} | {cells[0]:7.2f} | {cells[1]:7.2f} | {cells[2]:7.2f}")
