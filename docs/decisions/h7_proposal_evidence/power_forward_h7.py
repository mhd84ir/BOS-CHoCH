"""The arithmetic of docs/decisions/h7_proposal.md: what data nobody has read can decide, how long it takes, and what
the proposed stages of paper and small live trading do to a family whose true Sharpe is known.

Extends ``docs/decisions/h6_proposal_evidence/power_dsr_h6.py`` (T1, T2 and T11 by window and count, and the power to
clear each) to the windows the unread data allow, and imports the E6 machinery of
``docs/decisions/h6_proposal_evidence/grid_kill_simulation.py`` from its file (both stay as they are). Run from the
repository root::

    .venv/bin/python docs/decisions/h7_proposal_evidence/power_forward_h7.py

**Nothing here reads market data or a run.** The only files read are the committed trial rows of the registry
(``config/registered_trials_*.json``: rule R1's count and rule R2's spread, as in ``power_dsr_h6.py``) and the
deflated-Sharpe inputs of H3's decision runs (``docs/decisions/gate_c_h3_evidence/E7.json``: the skewness and the
non-excess kurtosis of H3b's hourly returns). Every probability is about the gate's arithmetic and the proposed
rules applied to a strategy whose true net Sharpe is stated; none is an estimate of any candidate's edge.

Conventions. A Sharpe ratio is annualised from hourly returns with 8,760 periods, as the gate does. Its standard error
on a window of ``h`` hours is the iid figure ``√(8760 / h)`` (``docs/decisions/next_family_proposal.md`` §1: H1's
bootstrap widths agreed with it), about 1.0 on twelve months. The measured Sharpe of a window is drawn as the true one
plus that noise; consecutive windows add independent noise, so the Sharpe of the first ``k`` years is the mean of
``k`` independent yearly draws (exact for iid normal returns of known volatility). T2's ``V`` on a window that no
committed row spans has no value in the code (the gate refuses T2 under the fallback scope), so two readings are
printed: the registry's spread (47 rows on 2021-02-01 → 2025-05-31, sd 0.627 a year) and the spread that unskilled
trials would have on the window itself (sd = its standard error). The loss section draws daily returns, normal and
Student-t with 4 degrees of freedom scaled to the same variance.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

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

SEED = 20261120
PATHS = 200_000
LOSS_PATHS = 20_000
PERIODS = 8760
DECISION_START, DECISION_END = "2021-02-01", "2025-05-31"
TEST_START, TEST_END = "2025-06-01", "2026-10-15"
#: the development window of section (E): the train split after the universe of 237 symbols is exact and the
#: volatility estimator warm (H3's burn-in preflight started on 2020-08-01, docs/HYPOTHESIS_H3.md §12)
DEV_START, DEV_END = "2020-08-01", "2024-01-31"
FORWARD_START = "2027-02-01"
BURN_IN_HOURS = 8784
E7_H3 = Path("docs/decisions/gate_c_h3_evidence/E7.json")
GRID_SIMULATION = Path("docs/decisions/h6_proposal_evidence/grid_kill_simulation.py")
#: rule R1's count at the gate of the proposal's design (§4). Path A: 88 + the paper trial (1) + the replays of R12
#: (1), R24 (3: 1×, 2×, 3× costs) and R36 (6: the three, the twin and two references) = 99. Path B: 88 + the paper
#: trial (1) + the test split's reading (6) + R12 (3) + R24 (6) = 104. The proposed ceiling is 20 such rows
N_FORWARD, N_WITH_TEST, N_CEILING = 99, 104, 108
COUNTS = (
    (89, "one forward-reading row"),
    (N_FORWARD, "path A, the proposal's design: 1 paper trial + 1 + 3 + 6 replays at R12, R24 and R36"),
    (100, "the last count at p < 0.05"),
    (N_WITH_TEST, "path B: 1 paper trial + 6 on the test split + 3 at R12 + 6 at R24"),
    (N_CEILING, "the proposed ceiling: 20 forward- or test-reading rows"),
    (10, "for comparison only, NOT offered: forward rows alone counted (a loosening of R1)"),
)
TRUE_SHARPES = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0)
#: grid_kill_simulation.txt (A), the 5 × 3 rows: the first axis at ×√2 has the correlation √ρ of a 2× step, ρ 0.71
#: (iid signals) or 0.93 (H4's recorded grids), printed there as 0.84 and 0.96
FIRST_AXIS = (("0.84", math.sqrt(0.71)), ("0.96", math.sqrt(0.93)))
H6_BURN_IN_5X3 = {"0.84": (98.0, 94.2, 85.7, 73.6, 57.6, 26.8), "0.96": (87.0, 73.7, 55.9, 36.7, 20.3, 3.9)}


def days_between(start: str, end: str) -> int:
    return int((np.datetime64(end) - np.datetime64(start)).astype(int) + 1)


def se_of(hours: float) -> float:
    return math.sqrt(PERIODS / hours)


def threshold(n: int) -> float:
    return 0.05 if n <= 100 else 0.01


def required_t2(n: int, var_period: float, skew: float, kurt: float, hours: float) -> float:
    """The smallest annualised Sharpe whose PSR against E[max SR] over ``n`` trials reaches 1 − p (bisection)."""
    sr_star = expected_max_sharpe(n, var_period)
    lo, hi = 0.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if probabilistic_sharpe_ratio(mid, sr_star, int(hours), skew, kurt) >= 1 - threshold(n):
            hi = mid
        else:
            lo = mid
    return hi * math.sqrt(PERIODS)


def required_t11(n: int, hours: float) -> float:
    lo, hi = 0.01, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if minimum_backtest_length_hours(n, mid) <= hours:
            hi = mid
        else:
            lo = mid
    return hi


def power(hurdle: float, true_sr: float, hours: float) -> float:
    return float(stats.norm.sf((hurdle - true_sr) / se_of(hours)))


def load_grid_simulation() -> ModuleType:
    spec = importlib.util.spec_from_file_location("grid_kill_simulation", GRID_SIMULATION)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot import {GRID_SIMULATION}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def registry_inputs() -> tuple[int, int, float, float, float]:
    """R1's count, the rows spanning the decision window, their sd a year, and H3b's hourly skew and kurtosis."""
    start_ms = int(np.datetime64(DECISION_START).astype("datetime64[ms]").astype(np.int64))
    end_ms = int(np.datetime64(DECISION_END).astype("datetime64[ms]").astype(np.int64)) + 24 * 3600 * 1000 - 1
    rows: list[dict[str, object]] = []
    for file in registered_trial_files():
        raw = json.loads(file.read_text())
        rows += [t for t in (raw["trials"] if isinstance(raw, dict) else raw) if t.get("reads_validation")]
    sharpes: list[float] = []
    for row in rows:
        metrics = row.get("metrics_json") or row.get("metrics") or {}
        if isinstance(metrics, str):
            metrics = json.loads(metrics)
        sharpe = metrics.get("sharpe_naive") if isinstance(metrics, dict) else None
        spans = int(str(row["window_start_ms"])) <= start_ms and int(str(row["window_end_ms"])) >= end_ms
        if sharpe is not None and spans:
            sharpes.append(float(sharpe))
    sd = math.sqrt(trial_sharpe_variance(sharpes) * PERIODS)
    moments: dict[str, tuple[float, float]] = {}
    for res in json.loads(E7_H3.read_text())["results"]:
        if isinstance(res, dict):
            dsr = (res.get("values") or {}).get("dsr")
            if isinstance(dsr, dict) and "skew" in dsr:
                moments[str(res.get("variant"))] = (float(dsr["skew"]), float(dsr["kurtosis"]))
    skew, kurt = moments["rank_carry_buffered"]
    return len(rows), len(sharpes), sd, skew, kurt


def pct(x: float) -> str:
    return f"{x:6.1%}"


def row(cells: Sequence[float]) -> str:
    return " | ".join(pct(c) for c in cells)


def main() -> None:
    rng = np.random.default_rng(SEED)
    print(
        "# command: .venv/bin/python docs/decisions/h7_proposal_evidence/power_forward_h7.py "
        "> docs/decisions/h7_proposal_evidence/power_forward_h7.txt (from the repository root)"
    )
    print(
        f"# synthetic apart from (0); seed {SEED}; {PATHS} paths per cell in (F), {LOSS_PATHS} daily paths per cell "
        "in (G); no run read, no market data read"
    )

    n_r1, n_full, sd_registry, skew, kurt = registry_inputs()
    print("\n(0) inputs, as power_dsr_h6.py reads them")
    print(
        f"    registry: {n_r1} validation-reading trials (rule R1's N); {n_full} span "
        f"{DECISION_START} → {DECISION_END} with a Sharpe, sd {sd_registry:.3f} a year (rule R2's V)"
    )
    print(f"    return moments: H3b's hourly returns on the decision window, skew {skew:.2f}, kurtosis {kurt:.1f}")

    test_days = days_between(TEST_START, TEST_END)
    test_hours = test_days * 24
    dev_hours = days_between(DEV_START, DEV_END) * 24
    windows: list[tuple[str, float]] = [
        (f"decision window {DECISION_START} → {DECISION_END} (read)", 1581 * 24),
        (f"test split {TEST_START} → {TEST_END} ({test_days} days)", test_hours),
        ("forward, 6 months", 0.5 * PERIODS),
        ("forward, 12 months", 1.0 * PERIODS),
        ("forward, 24 months", 2.0 * PERIODS),
        ("forward, 36 months", 3.0 * PERIODS),
        ("forward, 48 months", 4.0 * PERIODS),
        ("test split + 12 months forward", test_hours + 1.0 * PERIODS),
        ("test split + 24 months forward", test_hours + 2.0 * PERIODS),
    ]

    print("\n(A) the windows: length, standard error of the annualised Sharpe, and what T1 and T11 need")
    print(f"    {'window':59s} | years |   se | T1 needs | T11 at N {N_FORWARD}")
    for label, hours in windows:
        print(
            f"    {label:59s} | {hours / PERIODS:5.2f} | {se_of(hours):.2f} | {1.96 * se_of(hours):8.2f} | "
            f"{required_t11(N_FORWARD, hours):9.2f}"
        )

    print("\n(B) T2's requirement: the net annualised Sharpe the gate needs, by window, count and V")
    print("    V registry: sd 0.627 a year (the 47 rows); V window: sd = the window's own standard error")
    focus = [w for w in windows if not w[0].startswith("forward, 6")]
    for n, why in COUNTS:
        print(f"    N = {n} (p < {threshold(n):.2f}): {why}")
        emax_reg = expected_max_sharpe(n, sd_registry**2 / PERIODS) * math.sqrt(PERIODS)
        for label, hours in focus:
            reg = required_t2(n, sd_registry**2 / PERIODS, skew, kurt, hours)
            own = required_t2(n, 1.0 / hours, skew, kurt, hours)
            emax_own = expected_max_sharpe(n, 1.0 / hours) * math.sqrt(PERIODS)
            print(
                f"      {label:59s} | V registry {reg:5.2f} (E[max] {emax_reg:4.2f}) | V window {own:5.2f} "
                f"(E[max] {emax_own:4.2f})"
            )

    print(f"\n(C) power: P(the measured Sharpe clears the hurdle | true net Sharpe), iid se, at N = {N_FORWARD}")
    print(
        "    window / hurdle                                     | " + " | ".join(f"SR {s:.1f}" for s in TRUE_SHARPES)
    )
    for label, hours in windows[1:]:
        t1 = 1.96 * se_of(hours)
        t2_registry = required_t2(N_FORWARD, sd_registry**2 / PERIODS, skew, kurt, hours)
        t2_window = required_t2(N_FORWARD, 1.0 / hours, skew, kurt, hours)
        gate = max(t1, t2_window, required_t11(N_FORWARD, hours))
        print(f"    {label}")
        for name, hurdle in (
            ("T1", t1),
            ("T2, V registry", t2_registry),
            ("T2, V window", t2_window),
            ("T1, T2 (V window) and T11 together", gate),
        ):
            print(f"      {name:49s} | " + row([power(hurdle, s, hours) for s in TRUE_SHARPES]))

    print("\n(D) how long a decision needs: years of unread data for the measured Sharpe to clear the hurdle with")
    print(
        "    probability 50 % and 80 %, by true net Sharpe (T1: (1.96 + z) / SR squared; T2 and the gate by bisection)"
    )
    print("    true SR | T1 50 % | T1 80 % | gate (T1, T2 V window, T11) 50 % | 80 % | T2 V registry 50 %")

    def years_for(true_sr: float, z: float, hurdle_of: str) -> float:
        if true_sr <= 0.0:
            return math.inf
        lo, hi = 0.05, 200.0
        for _ in range(60):
            mid = (lo + hi) / 2
            hours = mid * PERIODS
            if hurdle_of == "t1":
                hurdle = 1.96 * se_of(hours)
            elif hurdle_of == "gate":
                hurdle = max(
                    1.96 * se_of(hours),
                    required_t2(N_FORWARD, 1.0 / hours, skew, kurt, hours),
                    required_t11(N_FORWARD, hours),
                )
            else:
                hurdle = required_t2(N_FORWARD, sd_registry**2 / PERIODS, skew, kurt, hours)
            if true_sr - z * se_of(hours) >= hurdle:
                hi = mid
            else:
                lo = mid
        return hi if hi < 199.0 else math.inf

    for s in TRUE_SHARPES[1:]:
        cells = [years_for(s, z, h) for h, z in (("t1", 0.0), ("t1", 0.84), ("gate", 0.0), ("gate", 0.84))]
        reg = years_for(s, 0.0, "registry")
        shown = " | ".join("never" if math.isinf(c) else f"{c:7.1f}" for c in [*cells, reg])
        print(f"    {s:7.1f} | {shown}")

    print("\n(E) E6 before the freeze: P(E6 fires) on a flat true surface (every firing a false kill), 5 × 3 grid at a")
    print("    ×√2 step (docs/decisions/h6_proposal.md §3.2), grid_kill_simulation.py's own functions and kernel")
    grid = load_grid_simulation()
    dev_se = se_of(dev_hours)
    print(
        f"    burn-in 12 months (se {se_of(BURN_IN_HOURS):.3f}) against development window {DEV_START} → {DEV_END} "
        f"({dev_hours / PERIODS:.2f} years, se {dev_se:.3f}, the train split: train-only, not counted)"
    )
    print("    window, first-axis ρ                    | " + " | ".join(f"SR {s:.1f}" for s in TRUE_SHARPES))
    no_e6_dev: dict[str, dict[float, float]] = {}
    for label_rho, rho in FIRST_AXIS:
        rhos = (rho, grid.OTHER_AXIS_RHO)
        burn = [
            float(
                grid.e6_fires(
                    grid.draw((5, 3), rhos, se_of(BURN_IN_HOURS), grid.surface((5, 3), s, "flat"), rng)
                ).mean()
            )
            for s in TRUE_SHARPES
        ]
        dev = [
            float(grid.e6_fires(grid.draw((5, 3), rhos, dev_se, grid.surface((5, 3), s, "flat"), rng)).mean())
            for s in TRUE_SHARPES
        ]
        no_e6_dev[label_rho] = {s: 1.0 - d for s, d in zip(TRUE_SHARPES, dev, strict=True)}
        print(f"    burn-in, ρ {label_rho}                          | " + row(burn))
        print(
            "      (h6 grid_kill_simulation.txt (A))       | "
            + " | ".join(f"{v:5.1f}%" for v in H6_BURN_IN_5X3[label_rho])
        )
        print(f"    development window, ρ {label_rho}               | " + row(dev))

    print("\n(F) the forward stages of the proposal's §4, on a strategy with a known true net Sharpe (an upper bound:")
    print("    the cost re-runs, T6 against the twin, the tracking rule and every operational stop are left out)")
    t1_24 = 1.96 * se_of(2 * PERIODS)
    gate_36 = max(
        1.96 * se_of(3 * PERIODS),
        required_t2(N_FORWARD, 1.0 / (3 * PERIODS), skew, kurt, 3 * PERIODS),
        required_t11(N_FORWARD, 3 * PERIODS),
    )
    gate_36_reg = max(gate_36, required_t2(N_FORWARD, sd_registry**2 / PERIODS, skew, kurt, 3 * PERIODS))
    test_years = test_hours / PERIODS
    t1_test_12 = 1.96 * se_of(test_hours + PERIODS)
    gate_test_24 = max(
        1.96 * se_of(test_hours + 2 * PERIODS),
        required_t2(N_WITH_TEST, 1.0 / (test_hours + 2 * PERIODS), skew, kurt, test_hours + 2 * PERIODS),
        required_t11(N_WITH_TEST, test_hours + 2 * PERIODS),
    )
    print(
        f"    path A, forward only: R12 continue if SR(12 m) > 0; R24 continue if T1 on 24 months (SR > {t1_24:.2f}), "
        "the earliest small live;"
    )
    print(
        f"      R36 the gate on 36 months (T1, T2 V window, T11 at N = {N_FORWARD}: SR > {gate_36:.2f}; "
        f"with V registry SR > {gate_36_reg:.2f})"
    )
    print(
        f"    path B, the test split read once at the freeze: kill if SR(test) ≤ 0; R12 T1 on test + 12 months "
        f"(SR > {t1_test_12:.2f}),"
    )
    print(
        f"      the earliest small live; R24 the gate on test + 24 months (N = {N_WITH_TEST}, p < 0.01: "
        f"SR > {gate_test_24:.2f})"
    )
    print(
        "    probability                                               | "
        + " | ".join(f"SR {s:.1f}" for s in TRUE_SHARPES)
    )
    lines: dict[str, list[float]] = {
        k: []
        for k in (
            "A R12 continue (SR 12 m > 0)",
            "A R12 continue at SR 12 m > 0.5 (alternative)",
            "A R12 continue at SR 12 m > 1.0 (alternative)",
            "A small live at R24 (R12 and T1 on 24 m)",
            "A PASS at R36, V window",
            "A PASS at R36, V registry",
            "A small live, E6 on dev first (ρ 0.84)",
            "A small live, E6 on dev first (ρ 0.96)",
            "A PASS at R36, E6 on dev first (ρ 0.96)",
            "B test split continue (SR test > 0)",
            "B small live at R12 (T1 on test + 12 m)",
            "B PASS at R24 (gate)",
        )
    }
    for s in TRUE_SHARPES:
        x = s + rng.standard_normal((PATHS, 3))  # three forward years, each with se 1
        x_test = s * test_years + math.sqrt(test_years) * rng.standard_normal(PATHS)  # the test split's sum
        sr12, sr24, sr36 = x[:, 0], x[:, :2].mean(axis=1), x.mean(axis=1)
        r12 = sr12 > 0.0
        live_a = r12 & (sr24 > t1_24)
        pass_a = live_a & (sr36 > gate_36)
        pass_a_reg = live_a & (sr36 > gate_36_reg)
        cont_b = x_test > 0.0
        live_b = cont_b & ((x_test + x[:, 0]) / (test_years + 1) > t1_test_12)
        pass_b = live_b & ((x_test + x[:, 0] + x[:, 1]) / (test_years + 2) > gate_test_24)
        values = (
            r12.mean(),
            (sr12 > 0.5).mean(),
            (sr12 > 1.0).mean(),
            live_a.mean(),
            pass_a.mean(),
            pass_a_reg.mean(),
            live_a.mean() * no_e6_dev["0.84"][s],
            live_a.mean() * no_e6_dev["0.96"][s],
            pass_a.mean() * no_e6_dev["0.96"][s],
            cont_b.mean(),
            live_b.mean(),
            pass_b.mean(),
        )
        for key, value in zip(lines, values, strict=True):
            lines[key].append(float(value))
    for key, cells in lines.items():
        print(f"    {key:57s} | " + row(cells))

    print(
        "\n(G) small live: one year of a book at a stated volatility, stopped for good when its equity falls a stated"
    )
    print("    share below the capital it started with; in % of that capital: P(stopped), the mean, the 5th percentile")
    print("    and the 1st (daily returns, none below −100 %; a stop fills at the close of the day that breaches it)")
    print("    daily law | vol a year | stop at | true SR | P(stopped) |  mean |   5 % |    1 %")
    for law in ("normal", "t(4)"):
        for vol in (0.05, 0.10, 0.20):
            for stop in (0.10, 0.20):
                for s in (0.0, 0.5, 1.0):
                    if law == "normal":
                        z = rng.standard_normal((LOSS_PATHS, 365))
                    else:
                        z = rng.standard_t(4, (LOSS_PATHS, 365)) / math.sqrt(2.0)
                    daily = np.maximum(s * vol / 365 + vol / math.sqrt(365) * z, -1.0)
                    equity = np.cumprod(1.0 + daily, axis=1)
                    breached = equity <= 1.0 - stop
                    stopped = breached.any(axis=1)
                    first = np.where(stopped, breached.argmax(axis=1), 364)
                    final = equity[np.arange(LOSS_PATHS), first] - 1.0
                    print(
                        f"    {law:9s} | {vol:10.0%} | {stop:7.0%} | {s:7.1f} | {stopped.mean():10.1%} | "
                        f"{final.mean():+5.1%} | {np.quantile(final, 0.05):+5.1%} | {np.quantile(final, 0.01):+6.1%}"
                    )

    warm_days = days_between("2026-10-16", "2027-01-31")
    for line in (
        "\n(H) the calendar. With the test split locked, a forward run's warm-up can hold no bar before 2026-10-16",
        "    (the loader checks the whole span, warm-up included: cts/backtest/dataset.py); H3's universe and",
        "    volatility rules need about 100 days of it (docs/HYPOTHESIS_H3.md §6), so the earliest clean start is",
        f"    {FORWARD_START} ({warm_days} days of warm-up, 2026-10-16 → 2027-01-31). Each reading falls a few days",
        "    after its date, when Vision has published the month's funding file",
    ):
        print(line)
    for date, label in (
        ("2027-01-31", "the latest freeze for this start (both paths); nothing after 2026-10-15 is fetched before it"),
        (FORWARD_START, "the forward window and paper trading start; path B only: the test split is read once"),
        ("2028-02-01", "path A R12 (kill or continue); path B R12, the earliest small live"),
        ("2029-02-01", "path A R24, the earliest small live; path B R24, the gate"),
        ("2030-02-01", "path A R36, the gate"),
    ):
        print(f"    {date}  {label}")


if __name__ == "__main__":
    main()
