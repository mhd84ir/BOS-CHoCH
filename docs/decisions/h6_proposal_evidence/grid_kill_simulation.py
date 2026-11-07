"""What E6 on the burn-in and T7 on the decision window do to a family whose true Sharpe is known
(docs/decisions/h6_proposal.md §1).

Synthetic: no market data and no run; the only files read are the committed registry rows of section (0). Run from
the repository root::

    .venv/bin/python docs/decisions/h6_proposal_evidence/grid_kill_simulation.py

Each grid point's measured Sharpe is its true Sharpe plus noise of standard error √(8760 / hours), the iid figure
of ``docs/decisions/next_family_proposal.md`` §1 (≈ 1.0 on the 8,784-hour burn-in, 0.48 on the 37,944-hour
decision window). The noise is correlated between grid points by a product of AR(1) kernels, one per axis. **The
correlations are assumptions, anchored as follows and varied.** Section (0) reads the five 18-point grids the
program has recorded, from their committed rows, and prints the correlation each axis step would imply if the
whole adjacent difference were noise (``ρ = 1 − (rms step / se)² / 2``): only the size of the differences is used
here, no value is used to choose a parameter, a lookback or a variant, and a real difference between neighbours
makes that figure a lower bound. The other axes come out at about 0.97 on the burn-in grids. The lookback axis is
the open one: for a return-sign signal on iid returns the signal correlation of lookbacks L1 < L2 is √(L1 / L2),
0.71 at a 2× step and 0.84 at a ×√2 step, while the recorded steps of H4's grids imply about 0.93; both are run.

The kill and the acceptance are the program's own: ``cts/research/experiments.py::plateau`` (checked below against
the vectorised copy), E6 fires when the maximum is not positive, the plateau score is below 0.6 or an adjacent
drop exceeds 30 % of the maximum; T7 passes when the plateau score is above 0.8 and no adjacent drop exceeds 30 %.
Three true surfaces: flat (every point equal: **every firing is a false kill**), sloped (the true Sharpe falls by
half along the first axis, linearly) and stepped (the same fall of one half, all of it on one adjacent step of the
first axis in the middle). Grids: H5's shape 3 × 3 × 2 at a 2× lookback step, 5 × 3 at a ×√2 step (the same span
of 4×, 15 points), 5 × 3 × 2 (30 points). A step of ×√2 has the correlation √ρ of a 2× step (an exponential kernel
in log lookback, which √(L1 / L2) is).
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path.cwd()))

from cts.research.experiments import plateau  # noqa: E402

SIMULATIONS = 40_000
SEED = 20261107
HOURS_BURN_IN, HOURS_DECISION = 8784, 37944
SE_BURN_IN, SE_DECISION = math.sqrt(8760 / HOURS_BURN_IN), math.sqrt(8760 / HOURS_DECISION)
CLIFF, KILL_PLATEAU, T7_PLATEAU = 0.30, 0.6, 0.8
OTHER_AXIS_RHO = 0.97
RECORDED_GRIDS = (
    ("H5a, burn-in", "docs/HYPOTHESIS_H5_calibration/registry_rows_e55.json", "e55-campaign-grid-h5a", SE_BURN_IN),
    ("H5b, burn-in", "docs/HYPOTHESIS_H5_calibration/registry_rows_e55.json", "e55-campaign-grid-h5b", SE_BURN_IN),
    (
        "H4a, burn-in",
        "docs/HYPOTHESIS_H4_calibration/registry_rows_e52_campaign.json",
        "e52-campaign-grid-h4a",
        SE_BURN_IN,
    ),
    (
        "H4b, burn-in",
        "docs/HYPOTHESIS_H4_calibration/registry_rows_e52_campaign.json",
        "e52-campaign-grid-h4b",
        SE_BURN_IN,
    ),
    ("H3b, decision window", "config/registered_trials_h3_decision_2026-11-03.json", "h3r2-grid-h3b", SE_DECISION),
)


def kernel(sizes: Sequence[int], rhos: Sequence[float]) -> np.ndarray:
    out = np.ones((1, 1))
    for size, rho in zip(sizes, rhos, strict=True):
        k = np.array([[rho ** abs(i - j) for j in range(size)] for i in range(size)])
        out = np.kron(out, k)
    return out


def draw(
    sizes: Sequence[int], rhos: Sequence[float], se: float, mean: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    chol = np.linalg.cholesky(kernel(sizes, rhos) + 1e-12 * np.eye(int(np.prod(sizes))))
    z = rng.standard_normal((SIMULATIONS, int(np.prod(sizes))))
    return (mean.ravel() + se * z @ chol.T).reshape((SIMULATIONS, *sizes))


def measures(grid: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(maximum, plateau score, largest adjacent |drop| / maximum)`` per simulated grid."""
    flat = grid.reshape(SIMULATIONS, -1)
    maximum = flat.max(axis=1)
    score = flat.mean(axis=1) / np.where(maximum > 0.0, maximum, np.nan)
    drop = np.zeros(SIMULATIONS)
    for axis in range(1, grid.ndim):
        if grid.shape[axis] > 1:
            step = np.abs(np.diff(grid, axis=axis)).reshape(SIMULATIONS, -1).max(axis=1)
            drop = np.maximum(drop, step)
    return maximum, score, drop / np.where(maximum > 0.0, maximum, np.nan)


def surface(sizes: Sequence[int], mu: float, kind: str) -> np.ndarray:
    first = sizes[0]
    if kind == "flat":
        profile = np.ones(first)
    elif kind == "sloped":
        profile = 1.0 - 0.5 * np.arange(first) / (first - 1)
    else:
        profile = np.where(np.arange(first) < (first + 1) // 2, 1.0, 0.5)
    shape = (first, *([1] * (len(sizes) - 1)))
    return mu * np.broadcast_to(profile.reshape(shape), tuple(sizes)).copy()


def e6_fires(grid: np.ndarray) -> np.ndarray:
    maximum, score, drop = measures(grid)
    return (maximum <= 0.0) | (score < KILL_PLATEAU) | (drop > CLIFF)


def t7_passes(grid: np.ndarray) -> np.ndarray:
    maximum, score, drop = measures(grid)
    return (maximum > 0.0) & (score > T7_PLATEAU) & (drop <= CLIFF)


def check_against_the_runner(rng: np.random.Generator) -> None:
    """The vectorised measures equal ``plateau`` on simulated 3 × 3 × 2 grids (the runner's own function)."""
    grids = draw((3, 3, 2), (0.71, OTHER_AXIS_RHO, OTHER_AXIS_RHO), SE_BURN_IN, surface((3, 3, 2), 1.5, "flat"), rng)
    maximum, score, drop = measures(grids)
    for s in range(200):
        keyed = {(a, b, c): float(grids[s, a, b, c]) for a in range(3) for b in range(3) for c in range(2)}
        res = plateau(keyed, CLIFF)
        if maximum[s] > 0.0:
            assert res.score is not None and abs(res.score - score[s]) < 1e-12
            assert res.max_adjacent_drop is not None and abs(res.max_adjacent_drop - drop[s]) < 1e-12
    print("the vectorised measures equal cts/research/experiments.py::plateau on 200 simulated grids")


def recorded_grid(path: str, prefix: str) -> dict[tuple[int, int, int], float]:
    raw = json.loads(Path(path).read_text())
    rows = raw["trials"] if "trials" in raw else next(v for v in raw.values() if isinstance(v, list))
    out: dict[tuple[int, int, int], float] = {}
    for row in rows:
        match = re.fullmatch(prefix + r"-l(\d+)n(\d+)[qv](\d+)(-r2)?", row["trial_id"])
        if match and row["status"] == "completed":
            key = (int(match[1]), int(match[2]), int(match[3]))
            out[key] = float(json.loads(row["metrics_json"])["sharpe_naive"])
    return out


def print_recorded_steps() -> None:
    print(
        "\n(0) what the recorded grids' adjacent differences imply (their size only; a real "
        "difference lowers the figure)"
    )
    names = ("lookback", "top_n", "third axis")
    for label, path, prefix, se in RECORDED_GRIDS:
        grid = recorded_grid(path, prefix)
        assert len(grid) == 18, f"{label}: {len(grid)} points"
        axes = [sorted({k[i] for k in grid}) for i in range(3)]
        print(f"    {label}: 18 points, se per run {se:.3f}")
        for axis, name in enumerate(names):
            for a, b in zip(axes[axis], axes[axis][1:], strict=False):
                steps = []
                for key, value in grid.items():
                    if key[axis] == a:
                        other = list(key)
                        other[axis] = b
                        steps.append(grid[(other[0], other[1], other[2])] - value)
                rms = math.sqrt(float(np.mean(np.square(steps))))
                print(
                    f"      {name:10s} {a:2d} → {b:2d}: rms step {rms:.3f}, implied ρ "
                    f"{1.0 - (rms / se) ** 2 / 2.0:+.3f}"
                )


def fall_that_fires(points: int) -> float:
    """The smallest true linear fall along a first axis of ``points``, in percent of the maximum, "
    "that fires E6 (no noise)."""
    for percent in range(1, 101):
        profile = 1.0 - percent / 100.0 * np.arange(points) / (points - 1)
        grid = np.broadcast_to(profile.reshape((points, 1)), (points, 3))
        keyed = {(a, b, 0): float(grid[a, b]) for a in range(points) for b in range(3)}
        res = plateau(keyed, CLIFF)
        if res.score is None or res.score < KILL_PLATEAU or res.cliffs:
            return float(percent)
    return 100.0


def main() -> None:
    rng = np.random.default_rng(SEED)
    print(
        f"# synthetic, {SIMULATIONS} simulations per cell, seed {SEED}; se per run {SE_BURN_IN:.3f} on the burn-in, "
        f"{SE_DECISION:.3f} on the decision window; the other axes' ρ {OTHER_AXIS_RHO} between "
        "neighbours (assumption, (0))"
    )
    check_against_the_runner(rng)
    print_recorded_steps()

    def shapes(rho_2x: float) -> tuple[tuple[str, tuple[int, ...], tuple[float, ...]], ...]:
        rho_fine = math.sqrt(rho_2x)
        return (
            (f"3×3×2, 2× step, ρ {rho_2x:.2f}", (3, 3, 2), (rho_2x, OTHER_AXIS_RHO, OTHER_AXIS_RHO)),
            (f"5×3,   ×√2 step, ρ {rho_fine:.2f}", (5, 3), (rho_fine, OTHER_AXIS_RHO)),
            (f"5×3×2, ×√2 step, ρ {rho_fine:.2f}", (5, 3, 2), (rho_fine, OTHER_AXIS_RHO, OTHER_AXIS_RHO)),
        )

    mus = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0)
    print("\n(A) P(E6 fires on the 12-month burn-in) on a flat true surface: every firing is a false kill")
    print("    grid, first-axis ρ          | " + " | ".join(f"SR {m:.1f}" for m in mus))
    for rho_2x in (0.71, 0.93):
        for label, sizes, rhos in shapes(rho_2x):
            cells = [
                f"{e6_fires(draw(sizes, rhos, SE_BURN_IN, surface(sizes, m, 'flat'), rng)).mean():6.1%}" for m in mus
            ]
            print(f"    {label:28s} | " + " | ".join(cells))

    print("\n(B) sensitivity on H5's 3×3×2 shape: the first axis's ρ and the other axes' ρ")
    for rho_first, rho_other in ((0.71, 0.99), (0.93, 0.90), (0.93, 0.99), (0.99, 0.99)):
        rhos = (rho_first, rho_other, rho_other)
        cells = [
            f"{e6_fires(draw((3, 3, 2), rhos, SE_BURN_IN, surface((3, 3, 2), m, 'flat'), rng)).mean():6.1%}"
            for m in mus
        ]
        print(f"    first {rho_first:.2f}, others {rho_other:.2f}       | " + " | ".join(cells))

    print("\n(C) what a finer grid gives up: the rule on a true surface with no noise, then with the burn-in's noise")
    print(
        "    the smallest true linear fall along the axis that fires E6 with no noise: "
        f"{fall_that_fires(3):.0f} % on 3 points, "
        f"{fall_that_fires(5):.0f} % on 5 points (both by the cliff rule on 3 points, by the plateau rule on 5)"
    )
    print(
        "    a fall of one half all on one adjacent step fires on either grid with no noise: a real cliff stays a cliff"
    )
    print("    P(E6 fires on the burn-in), ρ from 0.93 at a 2× step:")
    print("    grid, first-axis ρ          surface | " + " | ".join(f"SR {m:.1f}" for m in mus[2:]))
    for label, sizes, rhos in shapes(0.93):
        for kind in ("sloped", "stepped"):
            cells = [
                f"{e6_fires(draw(sizes, rhos, SE_BURN_IN, surface(sizes, m, kind), rng)).mean():6.1%}" for m in mus[2:]
            ]
            print(f"    {label:28s} {kind:7s} | " + " | ".join(cells))

    print(
        "\n(D) the chain on a flat true surface (an upper bound: E2, E3, E5, E8, E9, T2, T6, T8 and T10 are left out)"
    )
    print(
        "    P(no E6 on the burn-in) × P(T1 on the decision run: 95 % CI above 0) × P(T7 on the decision-window grid)"
    )
    print("    grid, first-axis ρ          | true SR | no E6 burn-in |    T1 |    T7 | product")
    for rho_2x in (0.71, 0.93):
        for label, sizes, rhos in shapes(rho_2x):
            for m in mus[1:]:
                no_e6 = 1.0 - float(e6_fires(draw(sizes, rhos, SE_BURN_IN, surface(sizes, m, "flat"), rng)).mean())
                t1 = float((rng.standard_normal(SIMULATIONS) * SE_DECISION + m - 1.96 * SE_DECISION > 0.0).mean())
                t7 = float(t7_passes(draw(sizes, rhos, SE_DECISION, surface(sizes, m, "flat"), rng)).mean())
                print(f"    {label:28s} | {m:7.1f} | {no_e6:13.1%} | {t1:5.1%} | {t7:5.1%} | {no_e6 * t1 * t7:6.1%}")


if __name__ == "__main__":
    main()
