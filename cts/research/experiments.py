"""Kill experiments E0–E7 (plan task E-21; plan section J; docs/HYPOTHESIS.md §8, §9).

Every experiment is a pure function of registered run artifacts (plus the registry's trial
count for E7) that returns an :class:`ExperimentResult` with its kill criterion, the measured
values and the decision. The campaign (:class:`Campaign`) plans and executes the runs on the
**validation** split, each registered **before** it starts (E-18), with deterministic trial
ids so that re-running the script reuses completed trials instead of spending new ones. Since E-60
(2026-11-09) family H1 is decided (``config/family_decisions.json``): the harness refuses a new run
of the plan under ``H1`` (``DecidedFamilyError``); completed trials are still reused and analysed.

Kill criteria as frozen in HYPOTHESIS.md §8 (where plan J states a looser kill level than the
acceptance threshold both are recorded and both hold):

* **E0** harness sanity: buy-and-hold PnL within 0.01 % of the hand calculation
  (price change − fees − funding, replayed from the fill log), funding paid equal to
  Σ rate × notional at every settlement; look-ahead tests green in CI.
* **E1** signal frequency: fewer than 100 closed trades on the validation split → underpowered
  at 1 h (HYPOTHESIS.md §3 allows 4 h then 15 m, one trial each; otherwise "underpowered").
* **E2** cost domination: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or per-trade expectancy
  below the round-trip cost (0.12 % of notional at 1×). Gross = the same fill path with fees
  and slippage added back (funding kept).
* **E3** funding drag: funding consumes more than 50 % of gross PnL, or exposure is structurally
  on the paying side (implemented as: net funding paid > 0 **and** the position pays at ≥ 50 %
  of the settlements it is held through).
* **E4** baseline superiority: not above ``donchian_20_55`` **and** ``buy_hold`` on net Sharpe,
  or the Sharpe-difference CI versus Donchian includes 0.
* **E5** regime dependence: positive in only one regime and below −0.5 in another (needs the
  E-12b labels; with the E-12a stub every bar is ``UNKNOWN`` and E5 is *not evaluable*).
* **E6** parameter fragility: plateau score (mean / max of the 27 grid Sharpes; the 3×3×3 grid is
  the whole radius-1 neighbourhood of the primary configuration) < 0.6, or any cliff (an
  adjacent-point drop larger than 30 % of the neighbourhood maximum); acceptance T7 needs > 0.8.
* **E7** statistical significance: T1 (CI lower bound > 0), T2 (DSR p-value with ``N`` = every
  validation-reading trial of every family and ``V`` from the trials spanning the family's full
  decision window, rules R1 and R2 of docs/BACKTEST_PROTOCOL.md §6), T10 (inverted signal must not
  look profitable), T11 (minimum backtest length ≤ actual, with the same ``N``).

**Family H3 (task E-46; docs/HYPOTHESIS_H3.md §8).** The kills restated or added for the portfolio family are the
functions ``e1_activity_h3``, ``e2_costs_h3``, ``e3_funding_h3``, ``e5_regimes_h3``, ``e8_concentration`` and
``e9_delisting`` below, every one a pure function of one run's :class:`~cts.analytics.h3.H3RunAnalysis` and the
document's kill levels (``Thresholds.kill_levels`` of ``cts/validation/gate.py``, parsed from §8.1 and never looser
than H1's); E4, E6 and E7 are the H1 functions on H3's baselines, grid and registry rules. The campaign that runs
them in §9's order on symbol sets is :mod:`cts.research.campaign_h3`, family-aware since E-52a: family H4
(docs/HYPOTHESIS_H4.md §8) uses the same kills with **E3 under H1's reading** (:func:`e3_funding_h1_reading`: the paid
share of gross PnL and the paying side, on the portfolio analysis) because a momentum book does not claim to collect
carry and H3's restatement ("net funding received > 0") would kill it for a reason that is not part of its claim.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.cost_sensitivity import CostPoint, CostSensitivity, evaluate_cost_sensitivity
from cts.analytics.decomposition import e8_rule, e9_rule
from cts.analytics.h3 import H3RunAnalysis
from cts.analytics.metrics import ROUND_TRIP_COST_FRACTION
from cts.analytics.regimes import UNKNOWN
from cts.analytics.run_analysis import RunAnalysis, analyze_run
from cts.analytics.stratified import regime_slices
from cts.backtest.harness import DEFAULT_WARMUP_BARS, MarketData, RunSpec, load_market_data, run_from_store
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, Splits
from cts.config.loader import RiskLimits, StrategyConfig
from cts.core.time import format_utc
from cts.data.loader import SilverStore
from cts.execution.sim import SimConfig
from cts.strategies.catalog import load_strategy
from cts.validation.bootstrap import BootstrapCI, sharpe_difference_ci
from cts.validation.dsr import (
    DeflatedSharpe,
    DsrError,
    deflated_sharpe_ratio,
    minimum_backtest_length_hours,
    trial_sharpe_variance,
)
from cts.validation.gate import KILL_LEVELS, GateInputs, Thresholds, gate_thresholds
from cts.validation.hypothesis_doc import Preregistered, load_preregistered
from cts.validation.registry import TrialRegistry

VARIANTS: Final[tuple[str, str]] = ("leg_following", "bos_entry_choch_exit")
VARIANT_LABEL: Final[Mapping[str, str]] = {"leg_following": "H1a", "bos_entry_choch_exit": "H1b"}
BASELINES: Final[tuple[tuple[str, str, str], ...]] = (
    # (id used in tables, strategy yaml name, variant)
    ("buy_hold", "buy_hold", "default"),
    ("flat", "flat", "default"),
    ("tsm_12_1_long_short", "tsm_12_1", "long_short"),
    ("tsm_12_1_long_flat", "tsm_12_1", "long_flat"),
    ("donchian_20_55", "donchian_20_55", "long_short"),
)
COST_RERUNS: Final[tuple[float, ...]] = (0.5, 2.0, 3.0)
E0_TOLERANCE: Final[float] = 1e-4  # 0.01 % of the allocated capital
TRIAL_PREFIX: Final[str] = "s4"
#: Rule R1: ``N`` counts every validation-reading trial of every family (docs/BACKTEST_PROTOCOL.md §6).
N_TRIALS_SCOPE: Final[str] = "validation_reading_trials_all_families"
#: Rule R2: ``V`` from the validation-reading trials, across families, whose window is the full decision split …
VARIANCE_SCOPE_FULL_WINDOW: Final[str] = "full_decision_window_validation_trials_all_families"
#: … falling back to every validation-reading trial when fewer than two span the full window.
VARIANCE_SCOPE_FALLBACK: Final[str] = "all_validation_reading_trials_all_families_fallback"


class ExperimentError(RuntimeError):
    """The campaign cannot proceed (budget would be exceeded, E0 failed, missing run)."""


# --------------------------------------------------------------------------------------
# results
# --------------------------------------------------------------------------------------


@dataclass(slots=True)
class ExperimentResult:
    id: str
    title: str
    variant: str | None
    status: str  # pass | kill | not_evaluable | skipped
    kill_criterion: str
    values: dict[str, object] = field(default_factory=dict)
    kill_reasons: list[str] = field(default_factory=list)
    trial_ids: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "pass"

    @property
    def killed(self) -> bool:
        return self.status == "kill"

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["passed"] = self.passed
        d["killed"] = self.killed
        out = _jsonable(d)
        assert isinstance(out, dict)
        return out


def _jsonable(obj: object) -> object:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    if isinstance(obj, Decimal):
        return format(obj, "f")
    return obj


# --------------------------------------------------------------------------------------
# E0 — harness sanity on the buy-and-hold run
# --------------------------------------------------------------------------------------


def e0_sanity(run: RunArtifacts, last_close: float) -> ExperimentResult:
    """Replay the fill log by hand: PnL = price change − fees − funding; funding = Σ rate × notional."""
    q = entry = realized = fees = 0.0
    for f in sorted(run.fills, key=lambda x: x.fill_time_ms):
        fees += f.fee_usd
        if f.side == "buy":
            entry = (entry * q + f.price * f.quantity) / (q + f.quantity) if q + f.quantity else 0.0
            q += f.quantity
        else:
            realized += f.quantity * (f.price - entry)
            q -= f.quantity
    paid = sum(f.payment_usd for f in run.funding)
    expected = run.initial_equity_usd + realized + q * (last_close - entry) - fees - paid
    final = float(run.equity[-1]) if run.bars else run.initial_equity_usd
    pnl_gap = abs(final - expected) / run.initial_equity_usd
    funding_mismatches = [
        f.settlement_ms
        for f in run.funding
        if abs(f.payment_usd - round(f.position_quantity * f.price * f.rate, 8)) > 1e-6
    ]
    flags = sorted({f.quality_flag for f in run.funding})
    reasons: list[str] = []
    if pnl_gap >= E0_TOLERANCE:
        reasons.append(f"PnL differs from the hand calculation by {pnl_gap:.3%} of capital (limit 0.01 %)")
    if funding_mismatches:
        reasons.append(f"{len(funding_mismatches)} funding payments differ from rate × notional")
    if not run.fills:
        reasons.append("buy-and-hold produced no fill")
    return ExperimentResult(
        id="E0",
        title="Infrastructure sanity (buy-and-hold hand check)",
        variant=None,
        status="kill" if reasons else "pass",
        kill_criterion="PnL mismatch > 0.01 % of capital, or funding ≠ Σ rate × notional, or look-ahead tests red",
        values={
            "trial_id": run.trial_id,
            "final_equity_usd": final,
            "hand_calculated_equity_usd": expected,
            "gap_fraction_of_capital": pnl_gap,
            "fills": len(run.fills),
            "funding_events": len(run.funding),
            "funding_paid_usd": paid,
            "funding_quality_flags": flags,
            "lookahead_tests": "tests/test_lookahead.py, tests/test_determinism.py (CI)",
        },
        kill_reasons=reasons,
        trial_ids=[run.trial_id],
    )


# --------------------------------------------------------------------------------------
# E1 — E7 on one variant
# --------------------------------------------------------------------------------------


def e1_frequency(variant: str, a: RunAnalysis, min_closed_trades: int) -> ExperimentResult:
    m = a.metrics
    closed = m.trades.closed_trades
    years = m.bars / 8760 if m.bars else 0.0
    reasons = [] if closed >= min_closed_trades else [f"{closed} closed trades < {min_closed_trades}"]
    return ExperimentResult(
        id="E1",
        title="Signal frequency",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=f"fewer than {min_closed_trades} closed trades on the validation split",
        values={
            "closed_trades": closed,
            "structure_events": m.structure_events,
            "events_per_year": m.structure_events / years if years else None,
            "trades_per_year": closed / years if years else None,
            "fills": len(a.run.fills),
            "halted": m.halted,
        },
        kill_reasons=reasons,
        trial_ids=[a.trial_id],
        notes=(
            ["HYPOTHESIS.md §3: 4h then 15m may be attempted once each (one trial per attempt), else 'underpowered'"]
            if reasons
            else []
        ),
    )


def e2_costs(variant: str, a: RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    m = a.metrics
    gap = m.gross_sharpe_naive - m.sharpe_naive
    expectancy = m.trades.expectancy_fraction_of_notional
    reasons: list[str] = []
    if m.sharpe_naive <= 0.0:
        reasons.append(f"net Sharpe {m.sharpe_naive:.3f} ≤ 0")
    if gap > kill_levels["e2_gross_minus_net_sharpe_max"]:
        reasons.append(f"gross − net Sharpe {gap:.3f} > {kill_levels['e2_gross_minus_net_sharpe_max']:g}")
    if expectancy is None:
        reasons.append("no closed trade: expectancy undefined")
    elif expectancy < ROUND_TRIP_COST_FRACTION:
        reasons.append(f"expectancy {expectancy:.4%} of notional < round-trip cost {ROUND_TRIP_COST_FRACTION:.2%}")
    return ExperimentResult(
        id="E2",
        title="Cost domination",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion="net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or expectancy per trade < 0.12 % round trip",
        values={
            "net_sharpe": m.sharpe_naive,
            "gross_sharpe": m.gross_sharpe_naive,
            "gross_minus_net": gap,
            "expectancy_fraction_of_notional": expectancy,
            "expectancy_usd": m.trades.expectancy_usd,
            "round_trip_cost_fraction": ROUND_TRIP_COST_FRACTION,
            "fees_usd": m.fees_usd,
            "slippage_usd": m.slippage_usd,
            "costs_share_of_gross": m.costs_share_of_gross,
            "turnover_per_year": m.turnover_per_year,
        },
        kill_reasons=reasons,
        trial_ids=[a.trial_id],
    )


def e3_funding(variant: str, a: RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    m = a.metrics
    share = m.funding_share_of_gross
    paying_share = m.funding_paying_share
    reasons: list[str] = []
    limit = kill_levels["e3_funding_share_of_gross_pnl_max"]
    if share is not None and m.funding_usd > 0 and share > limit:
        reasons.append(f"funding consumes {share:.1%} of gross PnL > {limit:.0%}")
    structurally_paying = m.funding_usd > 0 and paying_share is not None and paying_share >= 0.5
    if structurally_paying:
        reasons.append(
            f"structurally on the paying side: net funding paid {m.funding_usd:.2f} USD, "
            f"paying at {paying_share:.0%} of settlements"
        )
    return ExperimentResult(
        id="E3",
        title="Funding drag",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion="funding > 50 % of gross PnL, or structurally on the paying side",
        values={
            "funding_usd": m.funding_usd,
            "gross_pnl_usd": m.gross_pnl_usd,
            "funding_share_of_gross": share,
            "settlements_in_position": m.funding_settlements_in_position,
            "paying_settlements": m.funding_paying_settlements,
            "paying_share": paying_share,
            "long_fraction": m.exposure.long_fraction,
            "short_fraction": m.exposure.short_fraction,
        },
        kill_reasons=reasons,
        trial_ids=[a.trial_id],
    )


def require_same_closes(a: RunAnalysis, b: RunAnalysis) -> None:
    """The paired Sharpe-difference bootstrap (T6, the diagnostic CI) resamples two hourly return series index by
    index, so they must be the returns of the same closes, not merely as many of them: ``returns[i]`` is the return that
    ends at ``run.close_times[i]`` (:func:`cts.analytics.metrics.hourly_returns` over the equity rows). Refused
    (:class:`ExperimentError`) otherwise."""
    ta, tb = a.run.close_times, b.run.close_times
    if ta.shape == tb.shape and bool((ta == tb).all()):
        return
    first = int((ta != tb).nonzero()[0][0]) if ta.shape == tb.shape else None
    where = "" if first is None else f" (first at index {first}: {int(ta[first])} vs {int(tb[first])})"
    raise ExperimentError(
        f"the return series of {a.trial_id} ({ta.size} closes) and {b.trial_id} ({tb.size} closes) are not on the same "
        f"closes{where}: the paired bootstrap would compare different hours"
    )


def e4_baselines(
    variant: str,
    a: RunAnalysis,
    baselines: Mapping[str, RunAnalysis],
    thresholds: Thresholds,
    *,
    reps: int,
    seed: int,
) -> tuple[ExperimentResult, BootstrapCI | None]:
    sharpes = {k: b.metrics.sharpe_naive for k, b in baselines.items()}
    reasons: list[str] = []
    missing = [b for b in thresholds.baseline_superiority if b not in baselines]
    diff: BootstrapCI | None = None
    if missing:
        return (
            ExperimentResult(
                "E4",
                "Baseline superiority",
                variant,
                "not_evaluable",
                "not above donchian_20_55 and buy_hold, or the Sharpe-difference CI vs Donchian includes 0",
                {"missing_baselines": missing},
                [],
                [a.trial_id],
            ),
            None,
        )
    for b in thresholds.baseline_superiority:
        if not a.metrics.sharpe_naive > sharpes[b]:
            reasons.append(f"net Sharpe {a.metrics.sharpe_naive:.3f} not above {b} ({sharpes[b]:.3f})")
    donchian = baselines[thresholds.sharpe_difference_ci_excludes_zero_vs]
    if a.returns.size == donchian.returns.size and a.returns.size >= 10:
        require_same_closes(a, donchian)
        diff = sharpe_difference_ci(a.returns, donchian.returns, reps=reps, seed=seed)
        if not diff.lower > 0.0:
            reasons.append(f"Sharpe-difference CI vs donchian [{diff.lower:.3f}, {diff.upper:.3f}] includes 0")
    else:
        reasons.append("return series of the variant and Donchian are not aligned")
    return (
        ExperimentResult(
            id="E4",
            title="Baseline superiority",
            variant=variant,
            status="kill" if reasons else "pass",
            kill_criterion="not above donchian_20_55 and buy_hold on net Sharpe, or diff CI vs Donchian includes 0",
            values={
                "sharpe": a.metrics.sharpe_naive,
                "baseline_sharpes": sharpes,
                "sharpe_difference_ci_vs_donchian": None if diff is None else [diff.lower, diff.upper],
                "sharpe_difference_point": None if diff is None else diff.point_estimate,
                "baseline_trial_ids": {k: b.trial_id for k, b in baselines.items()},
            },
            kill_reasons=reasons,
            trial_ids=[a.trial_id, *(b.trial_id for b in baselines.values())],
        ),
        diff,
    )


def e5_regimes(variant: str, a: RunAnalysis, thresholds: Thresholds) -> ExperimentResult:
    slices = regime_slices(
        a.strata["regime"],
        min_nonnegative=thresholds.regime_sharpe_nonnegative_min_count,
        floor=thresholds.regime_sharpe_floor,
    )
    if not slices.evaluable:
        return ExperimentResult(
            id="E5",
            title="Regime dependence",
            variant=variant,
            status="not_evaluable",
            kill_criterion="positive in only one regime and below −0.5 in another",
            values={"unknown_share": slices.unknown_share, "regime_labels": "E-12a stub: every bar UNKNOWN"},
            kill_reasons=[],
            trial_ids=[a.trial_id],
            notes=["E5 needs the E-12b regime classifier (HYPOTHESIS.md §4); not built in Stage 4"],
        )
    positives = sum(1 for v in slices.sharpe_by_regime.values() if v > 0)
    worst = slices.minimum_sharpe if slices.minimum_sharpe is not None else 0.0
    reasons: list[str] = []
    if positives <= 1 and worst < thresholds.regime_sharpe_floor:
        reasons.append(f"positive in {positives} regime(s) and {worst:.2f} in another")
    return ExperimentResult(
        id="E5",
        title="Regime dependence",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion="positive in only one regime and below −0.5 in another",
        values={**slices.to_dict(), "t8_passed": slices.passed},
        kill_reasons=reasons,
        trial_ids=[a.trial_id],
    )


@dataclass(frozen=True, slots=True)
class PlateauResult:
    score: float | None
    max_adjacent_drop: float | None
    grid_sharpes: Mapping[tuple[int, int, int], float]
    best: tuple[int, int, int] | None
    cliffs: tuple[tuple[tuple[int, int, int], tuple[int, int, int], float], ...]


def plateau(grid_sharpes: Mapping[tuple[int, int, int], float], cliff_fraction: float) -> PlateauResult:
    """mean / max over the grid, and the largest |ΔSharpe| / max between adjacent grid points."""
    if not grid_sharpes:
        return PlateauResult(None, None, {}, None, ())
    values = list(grid_sharpes.values())
    best_key = max(grid_sharpes, key=lambda k: grid_sharpes[k])
    maximum = grid_sharpes[best_key]
    if maximum <= 0.0:
        return PlateauResult(None, None, dict(grid_sharpes), best_key, ())
    score = (sum(values) / len(values)) / maximum
    axes = [sorted({k[i] for k in grid_sharpes}) for i in range(3)]
    cliffs: list[tuple[tuple[int, int, int], tuple[int, int, int], float]] = []
    max_drop = 0.0
    for key in grid_sharpes:
        for axis in range(3):
            pos = axes[axis].index(key[axis])
            if pos + 1 < len(axes[axis]):
                other = list(key)
                other[axis] = axes[axis][pos + 1]
                nkey = (other[0], other[1], other[2])
                if nkey in grid_sharpes:
                    drop = abs(grid_sharpes[key] - grid_sharpes[nkey]) / maximum
                    max_drop = max(max_drop, drop)
                    if drop > cliff_fraction:
                        cliffs.append((key, nkey, drop))
    return PlateauResult(score, max_drop, dict(grid_sharpes), best_key, tuple(cliffs))


def e6_plateau(
    variant: str,
    grid: Mapping[tuple[int, int, int], RunAnalysis],
    thresholds: Thresholds,
    kill_levels: Mapping[str, float],
) -> tuple[ExperimentResult, PlateauResult]:
    sharpes = {k: a.metrics.sharpe_naive for k, a in grid.items()}
    res = plateau(sharpes, thresholds.plateau_max_cliff_drop)
    reasons: list[str] = []
    if res.score is None:
        reasons.append("no grid point has a positive Sharpe: the plateau is undefined")
    else:
        if res.score < kill_levels["e6_plateau_score_min"]:
            reasons.append(f"plateau score {res.score:.3f} < {kill_levels['e6_plateau_score_min']:g}")
        if res.cliffs:
            reasons.append(
                f"{len(res.cliffs)} cliff(s) larger than {thresholds.plateau_max_cliff_drop:.0%} of the maximum"
            )
    return (
        ExperimentResult(
            id="E6",
            title="Parameter fragility (27-point grid)",
            variant=variant,
            status="kill" if reasons else "pass",
            kill_criterion=(
                f"plateau score < {kill_levels['e6_plateau_score_min']:g} or any cliff > 30 % (acceptance T7: > 0.8)"
            ),
            values={
                "plateau_score": res.score,
                "max_adjacent_drop": res.max_adjacent_drop,
                "grid_points": len(sharpes),
                "grid_sharpes": {"/".join(map(str, k)): v for k, v in sorted(sharpes.items())},
                "best_point": None if res.best is None else list(res.best),
                "cliffs": [["/".join(map(str, a)), "/".join(map(str, b)), d] for a, b, d in res.cliffs],
                "t7_passed": None
                if res.score is None or res.max_adjacent_drop is None
                else res.score > thresholds.plateau_score_gt
                and res.max_adjacent_drop <= thresholds.plateau_max_cliff_drop,
            },
            kill_reasons=reasons,
            trial_ids=[a.trial_id for a in grid.values()],
        ),
        res,
    )


@dataclass(frozen=True, slots=True)
class DeflationInputs:
    """``N`` and the Sharpes behind ``V`` for the deflated Sharpe ratio (rules R1 and R2, BACKTEST_PROTOCOL.md §6)."""

    n_trials: int
    n_trials_scope: str
    variance_scope: str
    variance_trial_ids: tuple[str, ...]
    sharpes: tuple[float, ...]
    family_count: int
    decision_window_utc: Mapping[str, str]

    def to_dict(self) -> dict[str, object]:
        return {
            "n_trials": self.n_trials,
            "n_trials_scope": self.n_trials_scope,
            "variance_scope": self.variance_scope,
            "variance_trial_ids": list(self.variance_trial_ids),
            "variance_sharpes": len(self.sharpes),
            "family_count": self.family_count,
            "decision_window_utc": dict(self.decision_window_utc),
        }


def deflation_inputs(
    registry: TrialRegistry, hypothesis_id: str, decision_window_utc: Mapping[str, str]
) -> DeflationInputs:
    """R1: ``N`` is every validation-reading trial of every family. R2: ``V`` is estimated from the
    validation-reading trials, across families, whose ``notes.window_utc`` equals the family's full
    decision window; when fewer than two qualify, from all validation-reading trials with a Sharpe."""
    rows: list[tuple[str, float, bool]] = []
    for row in registry.trials(reads_validation=True):
        metrics = row.metrics
        if metrics is None or metrics.get("sharpe_naive") is None:
            continue
        try:
            sharpe = float(str(metrics["sharpe_naive"]))
        except ValueError:
            continue
        if not math.isfinite(sharpe):
            continue
        window = row.notes.get("window_utc")
        full = isinstance(window, Mapping) and {str(k): v for k, v in window.items()} == dict(decision_window_utc)
        rows.append((row.trial_id, sharpe, full))
    full_rows = [(tid, s) for tid, s, is_full in rows if is_full]
    if len(full_rows) >= 2:
        chosen, scope = full_rows, VARIANCE_SCOPE_FULL_WINDOW
    else:
        chosen, scope = [(tid, s) for tid, s, _ in rows], VARIANCE_SCOPE_FALLBACK
    return DeflationInputs(
        n_trials=registry.count_all(),
        n_trials_scope=N_TRIALS_SCOPE,
        variance_scope=scope,
        variance_trial_ids=tuple(tid for tid, _ in chosen),
        sharpes=tuple(s for _, s in chosen),
        family_count=registry.count(hypothesis_id),
        decision_window_utc=dict(decision_window_utc),
    )


def e7_significance(
    variant: str,
    a: RunAnalysis,
    *,
    registry: TrialRegistry,
    hypothesis_id: str,
    thresholds: Thresholds,
    inverted: RunAnalysis | None,
    decision_window_utc: Mapping[str, str],
) -> tuple[ExperimentResult, DeflatedSharpe | None, float | None, DeflationInputs]:
    reasons: list[str] = []
    values: dict[str, object] = {}
    ci = a.sharpe_ci
    if ci is None:
        reasons.append("no bootstrap interval")
    else:
        values["sharpe_ci"] = [ci.lower, ci.upper]
        values["sharpe_ci_block"] = ci.block.to_dict()
        values["sharpe_ci_reported_from"] = ci.reported_from
        if not ci.lower > thresholds.sharpe_ci_lower_bound_gt:
            reasons.append(f"T1: CI lower bound {ci.lower:.3f} ≤ 0")
    deflation = deflation_inputs(registry, hypothesis_id, decision_window_utc)
    count = deflation.n_trials
    sharpes = list(deflation.sharpes)
    dsr: DeflatedSharpe | None = None
    try:
        var = trial_sharpe_variance(sharpes)
        dsr = deflated_sharpe_ratio(
            a.returns, n_trials=count, var_trial_sharpes_period=var, threshold=thresholds.dsr_p_threshold(count)
        )
        values["dsr"] = dsr.to_dict()
        if not dsr.passed:
            reasons.append(
                f"T2: DSR p-value {dsr.p_value:.4f} ≥ {dsr.threshold:g} with N = {count} validation-reading trials "
                f"of every family (V from {len(sharpes)} trials, {deflation.variance_scope})"
            )
    except DsrError as exc:
        reasons.append(f"T2: DSR not computable ({exc})")
    values["registry_count"] = count
    values["registered_sharpes"] = len(sharpes)
    values["deflation"] = deflation.to_dict()
    inverted_lower: float | None = None
    if inverted is None or inverted.sharpe_ci is None:
        values["inverted"] = None
        reasons.append("T10: inverted-signal run not available")
    else:
        inverted_lower = inverted.sharpe_ci.lower
        values["inverted"] = {
            "trial_id": inverted.trial_id,
            "sharpe": inverted.metrics.sharpe_naive,
            "sharpe_ci": [inverted.sharpe_ci.lower, inverted.sharpe_ci.upper],
        }
        if inverted_lower > thresholds.inverted_signal_ci_lower_bound_must_not_exceed:
            reasons.append(f"T10: the inverted variant also looks profitable (CI lower bound {inverted_lower:.3f} > 0)")
    min_btl = minimum_backtest_length_hours(max(count, 1), a.metrics.sharpe_naive)
    values["min_backtest_length_hours"] = min_btl
    values["actual_hours"] = a.metrics.hours
    if not min_btl <= a.metrics.hours:
        reasons.append(f"T11: minimum backtest length {min_btl:,.0f} h > actual {a.metrics.hours} h")
    return (
        ExperimentResult(
            id="E7",
            title="Statistical significance",
            variant=variant,
            status="kill" if reasons else "pass",
            kill_criterion=(
                "T1 CI lower bound ≤ 0, or T2 DSR p ≥ threshold, or T10 inverted profitable, or T11 too short"
            ),
            values=values,
            kill_reasons=reasons,
            trial_ids=[a.trial_id, *([inverted.trial_id] if inverted is not None else [])],
        ),
        dsr,
        inverted_lower,
        deflation,
    )


# --------------------------------------------------------------------------------------
# the H3 kills (docs/HYPOTHESIS_H3.md §8; task E-46)
# --------------------------------------------------------------------------------------


def e1_activity_h3(variant: str, h: H3RunAnalysis, thresholds: Thresholds) -> ExperimentResult:
    """E1 = T4 restated: fewer than the full-book decision days or the closed symbol-trades of §1.5 kills."""
    days_min = thresholds.min_full_book_decision_days
    trades_min = thresholds.min_closed_trades
    fb = h.full_book
    reasons: list[str] = []
    if days_min is not None and fb.full_book_days < days_min:
        reasons.append(f"{fb.full_book_days} full-book decision days < {days_min}")
    if h.closed_symbol_trades < trades_min:
        reasons.append(f"{h.closed_symbol_trades} closed symbol-trades < {trades_min}")
    return ExperimentResult(
        id="E1",
        title="Activity (T4 restated: full-book decision days and closed symbol-trades)",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=f"< {days_min} full-book decision days or < {trades_min} closed symbol-trades",
        values={
            "full_book_decision_days": fb.full_book_days,
            "full_book_decision_days_by_days_own_k": fb.full_book_days_by_days_own_k,
            "decision_days": fb.decision_days,
            "designed_leg_size": fb.k,
            "full_book_rule": fb.rule,
            "closed_symbol_trades": h.closed_symbol_trades,
            "closed_trades_book": h.run.metrics.get("closed_trades"),
            "fills": len(h.run.fills),
            "halted": h.analysis.metrics.halted,
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
    )


def e2_costs_h3(variant: str, h: H3RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    """E2 with the expectancy as a ratio of sums (§1.5): net Sharpe ≤ 0, gross − net > max, ratio of sums < min."""
    m = h.analysis.metrics
    gap = m.gross_sharpe_naive - m.sharpe_naive
    ratio = h.expectancy_ratio_of_sums
    gap_max = kill_levels["e2_gross_minus_net_sharpe_max"]
    ratio_min = kill_levels["e2_expectancy_ratio_of_sums_min"]
    reasons: list[str] = []
    if m.sharpe_naive <= 0.0:
        reasons.append(f"net Sharpe {m.sharpe_naive:.3f} ≤ 0")
    if gap > gap_max:
        reasons.append(f"gross − net Sharpe {gap:.3f} > {gap_max:g}")
    if ratio is None:
        reasons.append("no closed symbol-trade: the expectancy is undefined")
    elif ratio < ratio_min:
        reasons.append(f"expectancy as a ratio of sums {ratio:.4%} of entry notional < {ratio_min:.2%}")
    return ExperimentResult(
        id="E2",
        title="Cost domination (expectancy as a ratio of sums)",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=(
            f"net Sharpe ≤ 0, or gross − net Sharpe > {gap_max:g}, or Σ net PnL ÷ Σ entry notional of the closed "
            f"symbol-trades < {ratio_min:.2%}"
        ),
        values={
            "net_sharpe": m.sharpe_naive,
            "gross_sharpe": m.gross_sharpe_naive,
            "gross_minus_net": gap,
            "expectancy_ratio_of_sums": ratio,
            "expectancy_mean_of_ratios": m.trades.expectancy_fraction_of_notional,
            "expectancy_usd": m.trades.expectancy_usd,
            "round_trip_cost_fraction": ROUND_TRIP_COST_FRACTION,
            "fees_usd": m.fees_usd,
            "slippage_usd": m.slippage_usd,
            "turnover_per_year": m.turnover_per_year,
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
    )


def e3_funding_h3(variant: str, h: H3RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    """E3 restated: (i) net funding received ≤ min; (ii) price consumption of the net funding > max; (iii) H1's
    reading (funding paid > max share of gross PnL, or paying at ≥ 50 % of the in-position settlements, net paid)."""
    d = h.decomposition
    m = h.analysis.metrics
    received_min = kill_levels["e3_net_funding_received_min"]
    consumption_max = kill_levels["e3_price_consumption_of_net_funding_max"]
    share_max = kill_levels["e3_funding_share_of_gross_pnl_max"]
    reasons: list[str] = []
    net_funding = d.net_funding_received_usd
    if net_funding <= received_min:
        reasons.append(f"(i) net funding received {net_funding:+.2f} USD ≤ {received_min:g}: no carry collected")
    if math.isfinite(d.e3_consumption) and d.e3_consumption > consumption_max:
        reasons.append(
            f"(ii) the price PnL consumes {d.e3_consumption:.2f} of the net funding received > {consumption_max:g}"
        )
    share = m.funding_share_of_gross
    paying = m.funding_paying_share
    if share is not None and m.funding_usd > 0 and share > share_max:
        reasons.append(f"(iii) funding paid consumes {share:.1%} of the gross PnL > {share_max:.0%}")
    if m.funding_usd > 0 and paying is not None and paying >= 0.5:
        reasons.append(
            f"(iii) structurally on the paying side: net funding paid {m.funding_usd:.2f} USD, "
            f"paying at {paying:.0%} of the in-position settlements"
        )
    return ExperimentResult(
        id="E3",
        title="Funding drag (restated: carry collected, price consumption, the paying side)",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=(
            f"net funding received ≤ {received_min:g}; or max(0, −price PnL) / net funding > {consumption_max:g}; "
            f"or funding paid > {share_max:.0%} of gross PnL or paying at ≥ 50 % of the settlements"
        ),
        values={
            "net_funding_received_usd": net_funding,
            "funding_received_usd": d.total.funding_received_usd,
            "funding_paid_usd": d.total.funding_paid_usd,
            "price_pnl_usd": d.total.price_pnl_usd,
            "e3_consumption": d.e3_consumption if math.isfinite(d.e3_consumption) else "inf",
            "funding_share_of_net": d.funding_share_of_net,
            "funding_share_of_gross": share,
            "paying_share": paying,
            "long_leg": d.long.to_dict(),
            "short_leg": d.short.to_dict(),
            "labels": list(d.labels),
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
    )


def e3_funding_h1_reading(variant: str, h: H3RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    """E3 under H1's reading, for a portfolio family that does not claim to collect carry (docs/HYPOTHESIS_H4.md §8).

    (a) funding paid consumes more than ``e3_funding_share_of_gross_pnl_max`` of the gross PnL; (b) structurally on the
    paying side: net funding paid > 0 **and** paying at ≥ ``e3_paying_settlement_share_min`` of the in-position
    settlements (0.5, H1's constant, when the document does not state the level; docs/BACKTEST_PROTOCOL.md §7). H3's
    restatement — carry collected, price consumption of the net funding — is not applied. The decomposition's legs
    (funding received and paid per leg) are reported so the record shows what the book paid and collected.
    """
    d = h.decomposition
    m = h.analysis.metrics
    share_max = kill_levels["e3_funding_share_of_gross_pnl_max"]
    paying_min = kill_levels.get("e3_paying_settlement_share_min", 0.5)
    share = m.funding_share_of_gross
    paying = m.funding_paying_share
    reasons: list[str] = []
    if share is not None and m.funding_usd > 0 and share > share_max:
        reasons.append(f"(a) funding paid consumes {share:.1%} of the gross PnL > {share_max:.0%}")
    if m.funding_usd > 0 and paying is not None and paying >= paying_min:
        reasons.append(
            f"(b) structurally on the paying side: net funding paid {m.funding_usd:.2f} USD, "
            f"paying at {paying:.0%} of the in-position settlements (≥ {paying_min:.0%})"
        )
    return ExperimentResult(
        id="E3",
        title="Funding drag (H1's reading: the paid share of gross PnL, the paying side)",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=(
            f"funding paid > {share_max:.0%} of gross PnL, or net funding paid > 0 and paying at ≥ {paying_min:.0%} "
            "of the in-position settlements"
        ),
        values={
            "funding_usd": m.funding_usd,
            "gross_pnl_usd": m.gross_pnl_usd,
            "funding_share_of_gross": share,
            "settlements_in_position": m.funding_settlements_in_position,
            "paying_settlements": m.funding_paying_settlements,
            "paying_share": paying,
            "paying_share_min": paying_min,
            "net_funding_received_usd": d.net_funding_received_usd,
            "funding_received_usd": d.total.funding_received_usd,
            "funding_paid_usd": d.total.funding_paid_usd,
            "price_pnl_usd": d.total.price_pnl_usd,
            "funding_share_of_net": d.funding_share_of_net,
            "long_leg": d.long.to_dict(),
            "short_leg": d.short.to_dict(),
            "labels": list(d.labels),
            "reading": "h1",
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
    )


def e5_regimes_h3(
    variant: str, h: H3RunAnalysis, thresholds: Thresholds, kill_levels: Mapping[str, float]
) -> ExperimentResult:
    """E5's three rules: the market regimes (H1's), the funding regimes, the calendar years (§4.3)."""
    floor = thresholds.regime_sharpe_floor
    funding_floor = (
        thresholds.funding_regime_sharpe_floor if thresholds.funding_regime_sharpe_floor is not None else floor
    )
    years_min = int(kill_levels["e5_min_positive_calendar_years"])
    reasons: list[str] = []
    not_evaluable: list[str] = []
    market = regime_slices(
        h.analysis.strata["regime"], min_nonnegative=thresholds.regime_sharpe_nonnegative_min_count, floor=floor
    )
    if not market.evaluable:
        not_evaluable.append("market regimes: every bar UNKNOWN")
    else:
        positives = sum(1 for v in market.sharpe_by_regime.values() if v > 0)
        worst = market.minimum_sharpe if market.minimum_sharpe is not None else 0.0
        if positives <= 1 and worst < floor:
            reasons.append(f"market regimes: positive in {positives} regime(s) and {worst:.2f} in another")
    funding = {s.key: s.sharpe for s in h.funding_strata.strata if s.key != UNKNOWN}
    if len(funding) < 2:
        not_evaluable.append(f"funding regimes: {len(funding)} labelled regime(s) (fewer than the two of §4.2)")
    else:
        f_positives = sum(1 for v in funding.values() if v > 0)
        f_worst = min(funding.values())
        if f_positives <= 1 and f_worst < funding_floor:
            reasons.append(f"funding regimes: positive in {f_positives} regime and {f_worst:.2f} in the other")
    years = h.calendar
    if years.years == 0:
        not_evaluable.append("calendar years: none")
    elif years.positive_years < years_min:
        reasons.append(
            f"calendar years: net PnL positive in {years.positive_years} of {years.years} year(s) < {years_min}"
        )
    status = "kill" if reasons else ("not_evaluable" if not_evaluable else "pass")
    return ExperimentResult(
        id="E5",
        title="Regime dependence (market regimes, funding regimes, calendar years)",
        variant=variant,
        status=status,
        kill_criterion=(
            f"positive in only one market regime and below {floor:g} in another; or positive in only one funding "
            f"regime and below {funding_floor:g} in the other; or net PnL positive in fewer than {years_min} years"
        ),
        values={
            "market": market.to_dict(),
            "funding_sharpe_by_regime": funding,
            "funding_share_by_regime": {s.key: s.share_of_bars for s in h.funding_strata.strata},
            "funding_regime_counts": h.funding_regime.counts(),
            "calendar_years": years.to_dict(),
            "t8_market_passed": market.passed,
            "not_evaluable": not_evaluable,
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
        notes=not_evaluable,
    )


def e8_concentration(variant: str, h: H3RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    """E8: the three largest per-symbol nets (descending algebraic order) over 50 % of net, or net without them ≤ 0."""
    r = e8_rule(
        h.concentration,
        share_max=kill_levels["e8_top3_share_of_net_pnl_max"],
        without_min=kill_levels["e8_net_pnl_without_top3_min"],
    )
    reasons: list[str] = []
    if r.fires_share_rule and r.top3_share_of_net is not None:
        reasons.append(f"top 3 {list(r.top3_symbols)} = {r.top3_share_of_net:.1%} of net > {r.share_level:.0%}")
    if r.fires_without_rule:
        reasons.append(f"net without the top 3 {r.net_without_top3_usd:+.2f} USD ≤ {r.without_level:g}")
    c = h.concentration
    return ExperimentResult(
        id="E8",
        title="Concentration",
        variant=variant,
        status="kill" if reasons else ("pass" if r.evaluated else "not_evaluable"),
        kill_criterion=(
            f"when net > 0: Σ of the three largest per-symbol nets / net > {r.share_level:g}, "
            f"or net − Σ ≤ {r.without_level:g}"
        ),
        values={
            **r.to_dict(),
            "hhi": c.hhi,
            "effective_names": c.effective_names,
            "symbols_positive": c.symbols_positive,
            "symbols_negative": c.symbols_negative,
            "one_sided": [o.to_dict() for o in c.one_sided],
            "labels": list(c.labels),
            "top": [t.to_dict() for t in c.top],
            "bottom": [t.to_dict() for t in c.bottom],
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
        notes=[] if r.evaluated else ["net PnL ≤ 0: E8 is not evaluated (E2 has killed)"],
    )


def e9_delisting(variant: str, h: H3RunAnalysis, kill_levels: Mapping[str, float]) -> ExperimentResult:
    """E9: the forced-closed names' signed contribution over 25 % of |net|, or net without them ≤ 0."""
    r = e9_rule(
        h.delisting,
        share_max=kill_levels["e9_forced_closed_share_of_net_max"],
        without_min=kill_levels["e9_net_pnl_without_forced_closed_min"],
    )
    reasons: list[str] = []
    if r.fires_share_rule and r.share_of_abs_net is not None:
        reasons.append(f"forced-closed names contribute {r.share_of_abs_net:.1%} of |net| > {r.share_level:.0%}")
    if r.fires_without_rule:
        reasons.append(f"net without the forced-closed names {r.net_without_usd:+.2f} USD ≤ {r.without_level:g}")
    s = h.delisting
    return ExperimentResult(
        id="E9",
        title="Delisting dependence",
        variant=variant,
        status="kill" if reasons else "pass",
        kill_criterion=(
            f"contribution / |net| > {r.share_level:g} for a positive contribution, or net − contribution ≤ "
            f"{r.without_level:g}"
        ),
        values={
            **r.to_dict(),
            "forced_closes": [f.to_dict() for f in s.forced_closes],
            "delisting_windows": [w.to_dict() for w in s.delisting_windows],
            "renames_in_run": [list(x) for x in s.renames_in_run],
            "labels": list(s.labels),
        },
        kill_reasons=reasons,
        trial_ids=[h.trial_id],
    )


def kills_for_gate(results: Sequence[ExperimentResult]) -> dict[str, dict[str, object]]:
    """The ``kills`` mapping of :class:`~cts.validation.gate.GateInputs` from a variant's experiment results."""
    return {
        r.id: {"status": r.status, "title": r.title, "reasons": list(r.kill_reasons), "trial_ids": list(r.trial_ids)}
        for r in results
        if r.id != "E0"
    }


# --------------------------------------------------------------------------------------
# the campaign
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunRequest:
    label: str
    strategy: str
    variant: str
    cost_multiplier: float = 1.0
    purpose: str = "research"
    param_overrides: Mapping[str, object] = field(default_factory=dict)
    notes: Mapping[str, object] = field(default_factory=dict)

    @property
    def trial_id(self) -> str:
        return f"{TRIAL_PREFIX}-{self.label}"


@dataclass(slots=True)
class CampaignConfig:
    data_dir: Path
    artifacts_dir: Path
    registry_path: Path
    hypothesis_path: Path = DEFAULT_HYPOTHESIS_PATH
    hypothesis_id: str = "H1"
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    split: str = "validation"
    warmup_bars: int = DEFAULT_WARMUP_BARS
    reps: int = 2_000
    seed: int = 20261017
    run_grid: str = "auto"  # auto (only if E1–E5 pass) | never | always
    run_inverted: str = "auto"  # auto (only if E1–E5 pass) | never | always
    window_override: tuple[int, int] | None = None  # tests: a sub-window of the split (must stay inside it)
    log: Callable[[str], None] = print


class Campaign:
    """Plans, registers and executes every run of E0–E7, then evaluates and writes the artifacts."""

    def __init__(
        self,
        config: CampaignConfig,
        *,
        store: SilverStore,
        registry: TrialRegistry,
        risk_limits: RiskLimits,
        sim_config: SimConfig,
        preregistered: Preregistered | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.registry = registry
        self.risk_limits = risk_limits
        self.sim_config = sim_config
        self.pre = preregistered if preregistered is not None else load_preregistered(config.hypothesis_path)
        self.thresholds = gate_thresholds()
        self.kill_levels: Mapping[str, float] = dict(KILL_LEVELS)
        self.splits: Splits = store.splits
        self._data: MarketData | None = None
        self.runs: dict[str, RunArtifacts] = {}
        self.analyses: dict[str, RunAnalysis] = {}
        self.results: list[ExperimentResult] = []
        self.gate_inputs: dict[str, GateInputs] = {}
        self.reused: list[str] = []
        self.executed: list[str] = []

    # ---- data and runs ---------------------------------------------------------------

    @property
    def window(self) -> tuple[int, int]:
        s = self.splits.get(self.config.split)
        if self.config.window_override is not None:
            start, end = self.config.window_override
            if not (s.start_ms <= start < end <= s.end_ms):
                raise ExperimentError(f"window override must lie inside the {self.config.split} split")
            return start, end
        return s.start_ms, s.end_ms

    def decision_window_utc(self) -> dict[str, str]:
        """The family's full decision split, written as the harness writes ``notes.window_utc`` (rule R2)."""
        s = self.splits.get(self.config.split)
        return {"start": format_utc(s.start_ms), "end": format_utc(s.end_ms)}

    def market_data(self) -> MarketData:
        if self._data is None:
            start, end = self.window
            self.config.log(
                f"loading {self.config.symbol} {self.config.interval} {self.config.split} "
                f"+ {self.config.warmup_bars} warm-up bars"
            )
            self._data = load_market_data(
                self.store, self.config.symbol, self.config.interval, start, end, self.config.warmup_bars
            )
        return self._data

    def strategy_config(self, req: RunRequest) -> StrategyConfig:
        base = load_strategy(req.strategy, req.variant)
        if not req.param_overrides:
            return base
        params = {**dict(base.params), **dict(req.param_overrides)}
        return StrategyConfig.from_mapping(
            {"strategy": base.strategy, "variant": base.variant, "params": params},
            source=f"{base.source}#overrides={json.dumps(dict(req.param_overrides), sort_keys=True)}",
        )

    def _free_trial_id(self, req: RunRequest) -> tuple[str, RunArtifacts | None]:
        """A completed trial with artifacts is reused; a crashed one keeps its row and the run gets a new id."""
        trial_id = req.trial_id
        attempt = 1
        while True:
            row = self.registry.get(trial_id)
            if row is None:
                return trial_id, None
            run_dir = self.config.artifacts_dir / "runs" / trial_id
            if row.status == "completed" and (run_dir / "metrics.json").is_file():
                return trial_id, RunArtifacts.load(run_dir)
            attempt += 1
            trial_id = f"{req.trial_id}-r{attempt}"

    def run(self, req: RunRequest) -> RunArtifacts:
        trial_id, existing = self._free_trial_id(req)
        if existing is not None:
            self.reused.append(trial_id)
            self.runs[req.label] = existing
            return existing
        start, end = self.window
        spec = RunSpec(
            strategy_config=self.strategy_config(req),
            risk_limits=self.risk_limits,
            sim_config=self.sim_config.with_cost_multiplier(Decimal(str(req.cost_multiplier))),
            symbol=self.config.symbol,
            interval=self.config.interval,
            start_ms=start,
            end_ms=end,
            split=self.config.split,
            warmup_bars=self.config.warmup_bars,
            purpose=req.purpose,
            hypothesis_id=self.config.hypothesis_id,
            trial_id=trial_id,
            notes={"experiment_label": req.label, **dict(req.notes)},
        )
        self.config.log(
            f"run {trial_id}: {spec.strategy_config.strategy_id} {req.cost_multiplier:g}x purpose={req.purpose}"
        )
        bt, result = run_from_store(
            self.store,
            spec,
            artifacts_dir=self.config.artifacts_dir,
            registry=self.registry,
            data=self.market_data(),
        )
        if result.status != "completed":
            raise ExperimentError(f"trial {trial_id} did not complete: {result.error}")
        run = RunArtifacts.load(bt.out_dir)
        self.executed.append(trial_id)
        self.runs[req.label] = run
        return run

    def analyze(self, label: str) -> RunAnalysis:
        if label not in self.analyses:
            run = self.runs[label]
            self.analyses[label] = analyze_run(run, reps=self.config.reps, seed=self.config.seed)
            metrics = {**dict(run.metrics), **self.analyses[label].metrics.to_dict()}
            self.registry.update_metrics(run.trial_id, metrics)  # the E-19 statistics join the registry row
        return self.analyses[label]

    # ---- the plan ----------------------------------------------------------------------

    def planned_requests(self) -> list[RunRequest]:
        reqs = [RunRequest("e0-buy_hold", "buy_hold", "default", 1.0, "sanity")]
        for v in VARIANTS:
            reqs.append(RunRequest(f"{VARIANT_LABEL[v].lower()}-1x", "bos_choch", v, 1.0, "research"))
        for bid, name, variant in BASELINES:
            reqs.append(RunRequest(f"base-{bid}-1x", name, variant, 1.0, "baseline"))
        for m in COST_RERUNS:
            for v in VARIANTS:
                reqs.append(RunRequest(f"{VARIANT_LABEL[v].lower()}-{m:g}x", "bos_choch", v, m, "cost_sensitivity"))
            for bid, name, variant in BASELINES:
                reqs.append(RunRequest(f"base-{bid}-{m:g}x", name, variant, m, "cost_sensitivity"))
        return reqs

    def grid_requests(self, variant: str) -> list[RunRequest]:
        out = []
        for left, right, min_bars in self.pre.grid_points():
            out.append(
                RunRequest(
                    f"grid-{VARIANT_LABEL[variant].lower()}-l{left}r{right}m{min_bars}",
                    "bos_choch",
                    variant,
                    1.0,
                    "plateau",
                    {"left_bars": left, "right_bars": right, "min_bars": min_bars},
                )
            )
        return out

    def inverted_request(self, variant: str) -> RunRequest:
        return RunRequest(
            f"inv-{VARIANT_LABEL[variant].lower()}",
            "bos_choch",
            variant,
            1.0,
            "inverted_signal",
            {"invert_direction": True},
        )

    def budget_check(self, requests: Sequence[RunRequest]) -> int:
        """Refuse a plan that would push the family past its pre-registered ceiling."""
        new = sum(1 for r in requests if self._free_trial_id(r)[1] is None)
        count = self.registry.count(self.config.hypothesis_id)
        if count + new > self.pre.trial_ceiling:
            raise ExperimentError(
                f"{count} trials registered + {new} planned > ceiling {self.pre.trial_ceiling} (HYPOTHESIS.md §9)"
            )
        return new

    # ---- execution ---------------------------------------------------------------------

    def execute(self) -> None:
        cfg = self.config
        base_plan = self.planned_requests()
        new = self.budget_check(base_plan)
        cfg.log(
            f"{len(base_plan)} base runs planned, {new} new trials; "
            f"registry count {self.registry.count(cfg.hypothesis_id)}"
        )
        # E0 first: nothing is believed before the harness check passes
        e0_run = self.run(base_plan[0])
        last_close = e0_run.per_bar[-1].close_usd if e0_run.per_bar else float("nan")
        e0 = e0_sanity(e0_run, last_close)
        self.results.append(e0)
        if e0.killed:
            raise ExperimentError("E0 failed: " + "; ".join(e0.kill_reasons))
        for req in base_plan[1:]:
            self.run(req)
        # analyse every base run first so that the registry carries all 29 Sharpes before any E7 reads the
        # family's trial-Sharpe variance: both variants are then deflated against the same count and variance
        for req in base_plan:
            self.analyze(req.label)
        baselines = {bid: self.analyze(f"base-{bid}-1x") for bid, _, _ in BASELINES}
        for variant in VARIANTS:
            label = VARIANT_LABEL[variant].lower()
            a = self.analyze(f"{label}-1x")
            r1 = e1_frequency(variant, a, self.thresholds.min_closed_trades)
            r2 = e2_costs(variant, a, self.kill_levels)
            r3 = e3_funding(variant, a, self.kill_levels)
            r4, diff = e4_baselines(variant, a, baselines, self.thresholds, reps=cfg.reps, seed=cfg.seed)
            r5 = e5_regimes(variant, a, self.thresholds)
            self.results.extend([r1, r2, r3, r4, r5])
            survived = all(r.passed for r in (r1, r2, r3, r4, r5))
            # cost table from the registered re-runs
            points: dict[float, CostPoint] = {}
            for m in (0.5, 1.0, 2.0, 3.0):
                ca = self.analyze(f"{label}-{m:g}x")
                points[m] = CostPoint(
                    m,
                    ca.metrics.sharpe_naive,
                    ca.metrics.net_return,
                    ca.metrics.trades.closed_trades,
                    ca.metrics.fees_usd,
                    ca.metrics.slippage_usd,
                    ca.metrics.max_drawdown_fraction,
                    ca.trial_id,
                )
            cost = evaluate_cost_sensitivity(
                points,
                ratio_threshold=self.thresholds.cost_sharpe_2x_over_1x_ge,
                sharpe_3x_threshold=self.thresholds.cost_sharpe_3x_gt,
            )
            # E6 grid: only if E1–E5 pass (plan J), unless forced
            grid_analyses: dict[tuple[int, int, int], RunAnalysis] = {}
            do_grid = cfg.run_grid == "always" or (cfg.run_grid == "auto" and survived)
            if do_grid:
                reqs = self.grid_requests(variant)
                self.budget_check(reqs)
                for req in reqs:
                    self.run(req)
                    p = req.param_overrides
                    key = (int(str(p["left_bars"])), int(str(p["right_bars"])), int(str(p["min_bars"])))
                    grid_analyses[key] = self.analyze(req.label)
                r6, plat = e6_plateau(variant, grid_analyses, self.thresholds, self.kill_levels)
            else:
                plat = PlateauResult(None, None, {}, None, ())
                r6 = ExperimentResult(
                    "E6",
                    "Parameter fragility (27-point grid)",
                    variant,
                    "skipped",
                    "plateau score < 0.6 or any cliff > 30 %",
                    {
                        "reason": "E1–E5 did not all pass: the 27 grid trials are not spent"
                        if not survived
                        else "grid disabled"
                    },
                )
            self.results.append(r6)
            # E7: T1, T2, T11 are free; T10 needs the inverted run (a trial) — only for survivors unless forced
            inverted: RunAnalysis | None = None
            do_inv = cfg.run_inverted == "always" or (cfg.run_inverted == "auto" and survived and r6.passed)
            if do_inv:
                req = self.inverted_request(variant)
                self.budget_check([req])
                self.run(req)
                inverted = self.analyze(req.label)
            r7, dsr, inverted_lower, deflation = e7_significance(
                variant,
                a,
                registry=self.registry,
                hypothesis_id=cfg.hypothesis_id,
                thresholds=self.thresholds,
                inverted=inverted,
                decision_window_utc=self.decision_window_utc(),
            )
            self.results.append(r7)
            self.gate_inputs[variant] = GateInputs(
                variant=variant,
                trial_id=a.trial_id,
                sharpe=a.metrics.sharpe_naive,
                sharpe_ci_lower=a.sharpe_ci.lower if a.sharpe_ci else float("nan"),
                sharpe_ci_upper=a.sharpe_ci.upper if a.sharpe_ci else float("nan"),
                closed_trades=a.metrics.trades.closed_trades,
                actual_hours=a.metrics.hours,
                trial_count=deflation.n_trials,
                sharpe_by_multiplier={m: p.sharpe for m, p in points.items()},
                baseline_sharpes={k: b.metrics.sharpe_naive for k, b in baselines.items()},
                dsr_p_value=None if dsr is None else dsr.p_value,
                sharpe_diff_vs_donchian_ci=None if diff is None else (diff.lower, diff.upper),
                plateau_score=plat.score,
                plateau_max_cliff_drop=plat.max_adjacent_drop,
                regime_sharpes=_regime_sharpes(r5),
                max_drawdown_p95_fraction=None if a.drawdown is None else a.drawdown.p95_fraction_of_capital,
                inverted_ci_lower=inverted_lower,
                min_backtest_length_hours=float(str(r7.values.get("min_backtest_length_hours")))
                if "min_backtest_length_hours" in r7.values
                else None,
                notes={
                    "variant_label": VARIANT_LABEL[variant],
                    "survived_e1_to_e5": survived,
                    "cost": cost.to_dict(),
                    "first_kill": next((r.id for r in (r1, r2, r3, r4, r5, r6, r7) if r.killed), None),
                    # rules R1 / R2 (BACKTEST_PROTOCOL.md §6): what N and V were computed from
                    "n_trials_scope": deflation.n_trials_scope,
                    "family_count": deflation.family_count,
                    "variance_scope": deflation.variance_scope,
                    "variance_trial_ids": list(deflation.variance_trial_ids),
                    "decision_window_utc": dict(deflation.decision_window_utc),
                },
            )

    # ---- outputs -----------------------------------------------------------------------

    def write(self, out_dir: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        written: dict[str, Path] = {}
        by_id: dict[str, list[ExperimentResult]] = {}
        for r in self.results:
            by_id.setdefault(r.id, []).append(r)
        for eid, rs in by_id.items():
            path = out_dir / f"{eid}.json"
            payload = {
                "experiment": eid,
                "title": rs[0].title,
                "kill_criterion": rs[0].kill_criterion,
                "results": [r.to_dict() for r in rs],
                "killed_variants": [r.variant for r in rs if r.killed],
            }
            path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
            written[eid] = path
        for variant, gi in self.gate_inputs.items():
            path = out_dir / f"gate_inputs_{variant}.json"
            path.write_text(
                json.dumps(_jsonable(gi.to_dict()), indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
            )
            written[f"gate_inputs_{variant}"] = path
        runs_path = out_dir / "runs.json"
        runs_path.write_text(
            json.dumps(
                {
                    label: {
                        "trial_id": run.trial_id,
                        "strategy_id": run.strategy_id,
                        "cost_multiplier": run.cost_multiplier,
                        "reused": run.trial_id in self.reused,
                        "metrics": self.analyses[label].metrics.to_dict() if label in self.analyses else None,
                    }
                    for label, run in sorted(self.runs.items())
                },
                indent=2,
                sort_keys=True,
                default=str,
            )
            + "\n",
            encoding="utf-8",
        )
        written["runs"] = runs_path
        summary = out_dir / "summary.md"
        summary.write_text(self.summary_markdown(), encoding="utf-8")
        written["summary"] = summary
        export = self.registry.export_json(out_dir / "registry_export.json")
        written["registry_export"] = export
        return written

    def summary_markdown(self) -> str:
        cfg = self.config
        lines = [
            "# Kill experiments E0–E7 — summary",
            "",
            f"Split `{cfg.split}` ({self.splits.get(cfg.split).start_utc} → {self.splits.get(cfg.split).end_utc}), "
            f"{cfg.symbol} {cfg.interval}, warm-up {cfg.warmup_bars} bars, costs at 1× unless stated; "
            f"bootstrap {cfg.reps} replications, seed {cfg.seed}.",
            f"Registry: {self.registry.count(cfg.hypothesis_id)} validation-reading trials of {cfg.hypothesis_id} "
            f"({len(self.executed)} executed in this campaign, {len(self.reused)} reused); "
            f"N for T2 = {self.registry.count_all()} validation-reading trials of every family (rule R1).",
            "",
            "## Decision per variant",
            "",
            "| variant | first kill | E1 | E2 | E3 | E4 | E5 | E6 | E7 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for variant in VARIANTS:
            rs = {r.id: r for r in self.results if r.variant == variant}
            first = next((r.id for r in sorted(rs.values(), key=lambda r: r.id) if r.killed), "—")
            cells = " | ".join(_cell(rs.get(eid)) for eid in ("E1", "E2", "E3", "E4", "E5", "E6", "E7"))
            lines.append(f"| {VARIANT_LABEL[variant]} `{variant}` | {first} | {cells} |")
        e0 = next((r for r in self.results if r.id == "E0"), None)
        if e0 is not None:
            lines += [
                "",
                f"E0 harness sanity: **{e0.status.upper()}** — "
                + "; ".join(
                    f"{k} = {_num(v)}"
                    for k, v in e0.values.items()
                    if k in ("gap_fraction_of_capital", "fills", "funding_events", "funding_paid_usd")
                ),
            ]
        lines += [
            "",
            "## Headline metrics of the 1× runs",
            "",
            "| run | trial | Sharpe | Lo Sharpe | gross Sharpe | net return | max DD | closed trades | fees | funding "
            "| halted |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for label in sorted(self.analyses):
            if not label.endswith("-1x") and not label.startswith("inv-"):
                continue
            a = self.analyses[label]
            m = a.metrics
            lines.append(
                f"| {label} | `{a.trial_id}` | {m.sharpe_naive:.3f} | {_num(m.sharpe_lo)} | "
                f"{m.gross_sharpe_naive:.3f} | "
                f"{m.net_return:.2%} | {m.max_drawdown_fraction:.2%} | {m.trades.closed_trades} | {m.fees_usd:.2f} | "
                f"{m.funding_usd:.2f} | {m.halted} |"
            )
        lines += ["", "## Experiments", ""]
        for r in self.results:
            tag = f" ({VARIANT_LABEL.get(r.variant or '', r.variant)})" if r.variant else ""
            lines.append(f"### {r.id}{tag} — {r.title}: **{r.status.upper()}**")
            lines.append("")
            lines.append(f"Kill criterion: {r.kill_criterion}")
            if r.kill_reasons:
                lines.append("")
                lines.extend(f"- KILL: {reason}" for reason in r.kill_reasons)
            if r.notes:
                lines.append("")
                lines.extend(f"- note: {n}" for n in r.notes)
            lines.append("")
            lines.append("| value | |")
            lines.append("|---|---|")
            for k, v in r.values.items():
                if isinstance(v, dict) and len(v) > 12:
                    lines.append(f"| {k} | ({len(v)} entries, see {r.id}.json) |")
                else:
                    lines.append(f"| {k} | {_num(v)} |")
            lines.append("")
            lines.append(f"Trials: {', '.join(f'`{t}`' for t in r.trial_ids)}")
            lines.append("")
        return "\n".join(lines)


def _regime_sharpes(r5: ExperimentResult) -> dict[str, float] | None:
    raw = r5.values.get("sharpe_by_regime")
    if not isinstance(raw, dict) or not raw:
        return None
    return {str(k): float(str(v)) for k, v in raw.items()}


def _cell(r: ExperimentResult | None) -> str:
    if r is None:
        return "–"
    return {"pass": "pass", "kill": "**KILL**", "not_evaluable": "n/e", "skipped": "skipped"}[r.status]


def _num(v: object) -> str:
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, float):
        return f"{v:.4g}" if abs(v) < 1e-3 or abs(v) >= 1e5 else f"{v:.4f}"
    if isinstance(v, dict):
        return ", ".join(f"{k}: {_num(x)}" for k, x in v.items())
    if isinstance(v, list):
        return "[" + ", ".join(_num(x) for x in v) + "]"
    return str(v)


__all__ = [
    "BASELINES",
    "COST_RERUNS",
    "E0_TOLERANCE",
    "N_TRIALS_SCOPE",
    "TRIAL_PREFIX",
    "VARIANCE_SCOPE_FALLBACK",
    "VARIANCE_SCOPE_FULL_WINDOW",
    "VARIANTS",
    "VARIANT_LABEL",
    "Campaign",
    "CampaignConfig",
    "CostSensitivity",
    "DeflationInputs",
    "ExperimentError",
    "ExperimentResult",
    "PlateauResult",
    "RunRequest",
    "deflation_inputs",
    "e0_sanity",
    "e1_activity_h3",
    "e1_frequency",
    "e2_costs",
    "e2_costs_h3",
    "e3_funding",
    "e3_funding_h1_reading",
    "e3_funding_h3",
    "e4_baselines",
    "e5_regimes",
    "e5_regimes_h3",
    "e6_plateau",
    "e7_significance",
    "e8_concentration",
    "e9_delisting",
    "kills_for_gate",
    "plateau",
    "require_same_closes",
]
