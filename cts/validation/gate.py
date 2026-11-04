"""Acceptance gate (plan task E-20): the frozen thresholds of docs/HYPOTHESIS.md §8 applied to one variant.

The gate keeps its **own** copy of every threshold (:data:`GATE_CONSTANTS`, :data:`KILL_LEVELS`)
and, at load time, parses the machine-readable §8.1 block of the hypothesis document and refuses
to run unless the two agree (plan I, "Documentation currency"; ``tests/test_gate.py`` asserts the
same equality). Thresholds are never read from anywhere else and are never loosened for H1.

Criteria evaluated at Gate C (validation split, net of costs at 1×): T1, T2, T4, T5, T6, T7, T8,
T9, T10, T11. T3 (PBO) applies only where a configuration is *selected* and is marked
``not_applicable`` on the pre-registered-defaults path; T12 (walk-forward) and T13 (test split)
belong to Gate D and the single test-split opening and are listed as ``deferred``. A criterion
whose input is missing is ``not_evaluated`` and **blocks** a PASS (fail closed): Gate C needs
every required criterion to pass.

The gate also refuses to run when the artifacts and the trial registry disagree (a run directory
without a registry row, or more run directories than registered trials): an unregistered run
would make the DSR count a lie (HYPOTHESIS.md §9).

T2's trial count ``N`` is the number of validation-reading trials of **every** family and its
variance ``V`` comes from the trials that span the family's full decision window (rules R1 and R2,
docs/BACKTEST_PROTOCOL.md §6); the experiments supply both in :class:`GateInputs` and record the
scopes and the trial ids behind ``V`` in the inputs' ``notes``, which the gate report carries over.

**Family H3 (task E-46; docs/HYPOTHESIS_H3.md §8).** The same gate evaluates a later family's document with its
restatements, which the document's §8.1 switches on and which are absent for H1 (the H1 path is unchanged):
T4 as ``min_full_book_decision_days`` **and** ``min_closed_trades`` (both from the inputs), T6 against the
document's baseline names with the difference CI against ``sharpe_difference_ci_excludes_zero_vs`` (``naive_carry``)
and any diagnostic CIs reported alongside, T8 as the market-regime family **and** the funding-regime family
(``funding_regime_nonnegative_min_count`` / ``funding_regime_sharpe_floor``), T9 under both readings when
``max_drawdown_p95_readings`` lists two quantities, and the kill experiments of §8 (E1–E9, supplied in the inputs'
``kills``): a kill that fired, or one that could not be evaluated, blocks a PASS (§11: a PASS needs every criterion
and no kill). The ``n_trials_scope`` / ``variance_scope`` notes carry rules R1 and R2 (a fallback variance is never
a PASS: the gate refuses T2 under the fallback scope).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Final

from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH
from cts.validation.dsr import dsr_threshold
from cts.validation.families import H1
from cts.validation.hypothesis_doc import load_preregistered
from cts.validation.registry import TrialRegistry

#: The gate's frozen copy of HYPOTHESIS.md §8.1 ``thresholds`` (plan G.6; never loosened for H1).
GATE_CONSTANTS: Final[Mapping[str, object]] = {
    "sharpe_ci_lower_bound_gt": 0.0,
    "dsr_p_value_lt_when_count_le_100": 0.05,
    "dsr_p_value_lt_when_count_gt_100": 0.01,
    "pbo_lt": 0.30,
    "min_closed_trades": 100,
    "cost_sharpe_2x_over_1x_ge": 0.5,
    "cost_sharpe_3x_gt": 0.0,
    "baseline_superiority": ["donchian_20_55", "buy_hold"],
    "sharpe_difference_ci_excludes_zero_vs": "donchian_20_55",
    "plateau_score_gt": 0.8,
    "plateau_max_cliff_drop": 0.30,
    "regime_sharpe_nonnegative_min_count": 3,
    "regime_sharpe_floor": -0.5,
    "max_drawdown_p95_lt_fraction_of_capital": 0.25,
    "inverted_signal_ci_lower_bound_must_not_exceed": 0.0,
    "walk_forward_sd_over_mean_lt": 0.5,
    "walk_forward_decay_corr_gt": -0.3,
    "walk_forward_positive_window_fraction_ge": 0.60,
    "test_split_sharpe_gt": 0.0,
    "test_split_above_baselines": ["buy_hold", "flat"],
}

#: The gate's frozen copy of HYPOTHESIS.md §8.1 ``kill_levels`` (plan J; applied by E2, E3, E6).
KILL_LEVELS: Final[Mapping[str, float]] = {
    "e2_gross_minus_net_sharpe_max": 0.5,
    "e3_funding_share_of_gross_pnl_max": 0.5,
    "e6_plateau_score_min": 0.6,
}

REQUIRED_AT_GATE_C: Final[tuple[str, ...]] = ("T1", "T2", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "T11")
NOT_APPLICABLE: Final[str] = "not_applicable"
NOT_EVALUATED: Final[str] = "not_evaluated"
DEFERRED: Final[str] = "deferred"
#: Rule R2 (docs/BACKTEST_PROTOCOL.md §6; HYPOTHESIS_H3.md §8): the variance-scope note under which T2 is never a PASS.
VARIANCE_SCOPE_FALLBACK_NOTE: Final[str] = "all_validation_reading_trials_all_families_fallback"
KILL_STATUS_FIRED: Final[str] = "kill"
KILL_STATUS_PASS: Final[str] = "pass"
#: how the campaign's JSON writer spells a non-finite float (``cts.research.experiments._jsonable``): T11's minimum
#: backtest length is ``inf`` for a variant whose Sharpe is not positive, and must read back as a float (E-52a)
_NON_FINITE: Final[frozenset[str]] = frozenset({"inf", "-inf", "nan", "Infinity", "-Infinity", "NaN"})


class GateError(RuntimeError):
    """The gate cannot run (threshold mismatch with the document, missing inputs file)."""


class RegistryMismatchError(GateError):
    """Artifacts and registry disagree: an unregistered run exists."""


# --------------------------------------------------------------------------------------
# thresholds
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Thresholds:
    sharpe_ci_lower_bound_gt: float
    dsr_p_value_lt_when_count_le_100: float
    dsr_p_value_lt_when_count_gt_100: float
    pbo_lt: float
    min_closed_trades: int
    cost_sharpe_2x_over_1x_ge: float
    cost_sharpe_3x_gt: float
    baseline_superiority: tuple[str, ...]
    sharpe_difference_ci_excludes_zero_vs: str
    plateau_score_gt: float
    plateau_max_cliff_drop: float
    regime_sharpe_nonnegative_min_count: int
    regime_sharpe_floor: float
    max_drawdown_p95_lt_fraction_of_capital: float
    inverted_signal_ci_lower_bound_must_not_exceed: float
    walk_forward_sd_over_mean_lt: float
    walk_forward_decay_corr_gt: float
    walk_forward_positive_window_fraction_ge: float
    test_split_sharpe_gt: float
    test_split_above_baselines: tuple[str, ...]
    kill_levels: Mapping[str, float] = field(default_factory=lambda: dict(KILL_LEVELS))
    #: the family the thresholds belong to and its grid size (for the report's text); H1 by default
    family: str = H1
    grid_points: int | None = None
    #: the restatements of a later family (docs/HYPOTHESIS_H3.md §8); ``None`` / empty for H1
    min_full_book_decision_days: int | None = None
    funding_regime_nonnegative_min_count: int | None = None
    funding_regime_sharpe_floor: float | None = None
    max_drawdown_p95_readings: tuple[str, ...] = ()

    @classmethod
    def from_mapping(
        cls,
        thresholds: Mapping[str, object],
        kill_levels: Mapping[str, object],
        *,
        family: str = H1,
        grid_points: int | None = None,
    ) -> Thresholds:
        def num(key: str) -> float:
            v = thresholds.get(key)
            if isinstance(v, bool) or not isinstance(v, int | float):
                raise GateError(f"threshold {key!r} must be a number, got {v!r}")
            return float(v)

        def integer(key: str) -> int:
            v = thresholds.get(key)
            if isinstance(v, bool) or not isinstance(v, int):
                raise GateError(f"threshold {key!r} must be an integer, got {v!r}")
            return v

        def names(key: str) -> tuple[str, ...]:
            v = thresholds.get(key)
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise GateError(f"threshold {key!r} must be a list of names, got {v!r}")
            return tuple(v)

        def name(key: str) -> str:
            v = thresholds.get(key)
            if not isinstance(v, str):
                raise GateError(f"threshold {key!r} must be a name, got {v!r}")
            return v

        def optional_int(key: str) -> int | None:
            return None if thresholds.get(key) is None else integer(key)

        def optional_num(key: str) -> float | None:
            return None if thresholds.get(key) is None else num(key)

        kills = {}
        for key, v in kill_levels.items():
            if isinstance(v, bool) or not isinstance(v, int | float):
                raise GateError(f"kill level {key!r} must be a number, got {v!r}")
            kills[str(key)] = float(v)
        readings = thresholds.get("max_drawdown_p95_readings")
        if readings is not None and (not isinstance(readings, list) or not all(isinstance(x, str) for x in readings)):
            raise GateError(f"threshold 'max_drawdown_p95_readings' must be a list of names, got {readings!r}")
        return cls(
            sharpe_ci_lower_bound_gt=num("sharpe_ci_lower_bound_gt"),
            dsr_p_value_lt_when_count_le_100=num("dsr_p_value_lt_when_count_le_100"),
            dsr_p_value_lt_when_count_gt_100=num("dsr_p_value_lt_when_count_gt_100"),
            pbo_lt=num("pbo_lt"),
            min_closed_trades=integer("min_closed_trades"),
            cost_sharpe_2x_over_1x_ge=num("cost_sharpe_2x_over_1x_ge"),
            cost_sharpe_3x_gt=num("cost_sharpe_3x_gt"),
            baseline_superiority=names("baseline_superiority"),
            sharpe_difference_ci_excludes_zero_vs=name("sharpe_difference_ci_excludes_zero_vs"),
            plateau_score_gt=num("plateau_score_gt"),
            plateau_max_cliff_drop=num("plateau_max_cliff_drop"),
            regime_sharpe_nonnegative_min_count=integer("regime_sharpe_nonnegative_min_count"),
            regime_sharpe_floor=num("regime_sharpe_floor"),
            max_drawdown_p95_lt_fraction_of_capital=num("max_drawdown_p95_lt_fraction_of_capital"),
            inverted_signal_ci_lower_bound_must_not_exceed=num("inverted_signal_ci_lower_bound_must_not_exceed"),
            walk_forward_sd_over_mean_lt=num("walk_forward_sd_over_mean_lt"),
            walk_forward_decay_corr_gt=num("walk_forward_decay_corr_gt"),
            walk_forward_positive_window_fraction_ge=num("walk_forward_positive_window_fraction_ge"),
            test_split_sharpe_gt=num("test_split_sharpe_gt"),
            test_split_above_baselines=names("test_split_above_baselines"),
            kill_levels=kills,
            family=family,
            grid_points=grid_points,
            min_full_book_decision_days=optional_int("min_full_book_decision_days"),
            funding_regime_nonnegative_min_count=optional_int("funding_regime_nonnegative_min_count"),
            funding_regime_sharpe_floor=optional_num("funding_regime_sharpe_floor"),
            max_drawdown_p95_readings=() if readings is None else tuple(readings),
        )

    def as_constants(self) -> dict[str, object]:
        """The mapping form, comparable with :data:`GATE_CONSTANTS` (the H1 keys; a family's restatements apart)."""
        d = asdict(self)
        for key in _FAMILY_FIELDS:
            d.pop(key)
        d["baseline_superiority"] = list(self.baseline_superiority)
        d["test_split_above_baselines"] = list(self.test_split_above_baselines)
        return d

    def restatements(self) -> dict[str, object]:
        """The restated criteria of a later family (empty for H1)."""
        out: dict[str, object] = {}
        if self.min_full_book_decision_days is not None:
            out["min_full_book_decision_days"] = self.min_full_book_decision_days
        if self.funding_regime_nonnegative_min_count is not None:
            out["funding_regime_nonnegative_min_count"] = self.funding_regime_nonnegative_min_count
        if self.funding_regime_sharpe_floor is not None:
            out["funding_regime_sharpe_floor"] = self.funding_regime_sharpe_floor
        if self.max_drawdown_p95_readings:
            out["max_drawdown_p95_readings"] = list(self.max_drawdown_p95_readings)
        return out

    def dsr_p_threshold(self, trial_count: int) -> float:
        return dsr_threshold(
            trial_count, le_100=self.dsr_p_value_lt_when_count_le_100, gt_100=self.dsr_p_value_lt_when_count_gt_100
        )


_FAMILY_FIELDS: Final[tuple[str, ...]] = (
    "kill_levels",
    "family",
    "grid_points",
    "min_full_book_decision_days",
    "funding_regime_nonnegative_min_count",
    "funding_regime_sharpe_floor",
    "max_drawdown_p95_readings",
)


def gate_thresholds() -> Thresholds:
    """The gate's own constants as a :class:`Thresholds` object."""
    return Thresholds.from_mapping(GATE_CONSTANTS, KILL_LEVELS, grid_points=27)


#: Per threshold, the direction in which a later family may move it: ``"ge"`` (must be ≥ H1's) or ``"le"`` (≤ H1's).
#: Names of baselines are family-specific and only have to be present (``"names"``).
_STRICTER_DIRECTION: Final[Mapping[str, str]] = {
    "sharpe_ci_lower_bound_gt": "ge",
    "dsr_p_value_lt_when_count_le_100": "le",
    "dsr_p_value_lt_when_count_gt_100": "le",
    "pbo_lt": "le",
    "min_closed_trades": "ge",
    "cost_sharpe_2x_over_1x_ge": "ge",
    "cost_sharpe_3x_gt": "ge",
    "baseline_superiority": "names",
    "sharpe_difference_ci_excludes_zero_vs": "names",
    "plateau_score_gt": "ge",
    "plateau_max_cliff_drop": "le",
    "regime_sharpe_nonnegative_min_count": "ge",
    "regime_sharpe_floor": "ge",
    "max_drawdown_p95_lt_fraction_of_capital": "le",
    "inverted_signal_ci_lower_bound_must_not_exceed": "le",
    "walk_forward_sd_over_mean_lt": "le",
    "walk_forward_decay_corr_gt": "ge",
    "walk_forward_positive_window_fraction_ge": "ge",
    "test_split_sharpe_gt": "ge",
    "test_split_above_baselines": "names",
}
_STRICTER_KILL_DIRECTION: Final[Mapping[str, str]] = {
    "e2_gross_minus_net_sharpe_max": "le",
    "e3_funding_share_of_gross_pnl_max": "le",
    "e6_plateau_score_min": "ge",
}


def looser_than_h1(parsed: Thresholds, own: Thresholds | None = None) -> list[str]:
    """The thresholds and kill levels of ``parsed`` that are looser than the gate's H1 constants (plan G.6).

    A later family may restate a criterion for its own instruments, but never loosen it: every H1 numeric
    threshold must be at least as demanding (direction per key above), every H1 kill level too, and the
    family-specific baseline names must be present; extra keys (new criteria or kills) are allowed.
    """
    base = own if own is not None else gate_thresholds()
    theirs, ours = parsed.as_constants(), base.as_constants()
    looser: list[str] = []
    for key, direction in _STRICTER_DIRECTION.items():
        a, b = theirs.get(key), ours.get(key)
        if direction == "names":
            if not a:
                looser.append(key)
            continue
        if not isinstance(a, int | float) or not isinstance(b, int | float):
            looser.append(key)
        elif (direction == "ge" and a < b) or (direction == "le" and a > b):
            looser.append(key)
    for key, direction in _STRICTER_KILL_DIRECTION.items():
        if key not in parsed.kill_levels:
            looser.append(f"kill_levels.{key}")
            continue
        a, b = parsed.kill_levels[key], base.kill_levels[key]
        if (direction == "ge" and a < b) or (direction == "le" and a > b):
            looser.append(f"kill_levels.{key}")
    return sorted(looser)


def load_thresholds(path: str | Path = DEFAULT_HYPOTHESIS_PATH, *, require_match: bool = True) -> Thresholds:
    """Parse a hypothesis document's §8.1 thresholds.

    With ``require_match`` the H1 document must carry exactly the gate's constants (documentation currency),
    and the document of any other family must be **at least as demanding** on every H1 criterion and kill
    level (:func:`looser_than_h1`); either violation refuses the gate.
    """
    pre = load_preregistered(path)
    parsed = Thresholds.from_mapping(
        pre.thresholds, pre.kill_levels, family=pre.hypothesis_family, grid_points=len(pre.grid_points()) or None
    )
    if require_match and pre.hypothesis_family != H1:
        looser = looser_than_h1(parsed)
        if looser:
            raise GateError(
                f"{path}: family {pre.hypothesis_family} loosens the H1 thresholds on {looser}; thresholds are "
                "never loosened for a later family (plan G.6), the gate refuses to run"
            )
        return parsed
    if require_match:
        own = gate_thresholds()
        if parsed.as_constants() != own.as_constants() or dict(parsed.kill_levels) != dict(own.kill_levels):
            diffs = [
                k
                for k in set(parsed.as_constants()) | set(own.as_constants())
                if parsed.as_constants().get(k) != own.as_constants().get(k)
            ]
            diffs += [
                k
                for k in set(parsed.kill_levels) | set(own.kill_levels)
                if parsed.kill_levels.get(k) != own.kill_levels.get(k)
            ]
            raise GateError(
                f"{path}: the pre-registered thresholds differ from the gate's constants on {sorted(diffs)}; "
                "the gate refuses to run (plan I, documentation currency)"
            )
    return parsed


# --------------------------------------------------------------------------------------
# inputs and evaluation
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GateInputs:
    """The numbers of one variant's primary configuration (produced by the experiments, E-21)."""

    variant: str
    trial_id: str
    sharpe: float
    sharpe_ci_lower: float
    sharpe_ci_upper: float
    closed_trades: int
    actual_hours: int
    trial_count: int
    sharpe_by_multiplier: Mapping[float, float]  # keys 1.0, 2.0, 3.0 (0.5 optional)
    baseline_sharpes: Mapping[str, float]  # at least donchian_20_55 and buy_hold
    dsr_p_value: float | None = None
    #: the 95 % CI of the Sharpe difference vs the family's ``sharpe_difference_ci_excludes_zero_vs`` baseline
    #: (``donchian_20_55`` for H1, hence the name; ``naive_carry`` for H3)
    sharpe_diff_vs_donchian_ci: tuple[float, float] | None = None
    plateau_score: float | None = None
    plateau_max_cliff_drop: float | None = None
    regime_sharpes: Mapping[str, float] | None = None  # known labels only (UNKNOWN excluded)
    max_drawdown_p95_fraction: float | None = None
    inverted_ci_lower: float | None = None
    min_backtest_length_hours: float | None = None
    pbo: float | None = None
    notes: Mapping[str, object] = field(default_factory=dict)
    # ---- the restatements of a later family (docs/HYPOTHESIS_H3.md §8; task E-46); unused for H1 ----
    #: T4 restated: decision days with a full book (§1.5), evaluated together with ``closed_trades``
    full_book_decision_days: int | None = None
    #: T8's second family: the funding-regime Sharpes (``UNKNOWN`` excluded)
    funding_regime_sharpes: Mapping[str, float] | None = None
    #: T9 reading (a2): hourly returns resampled and compounded, p95 of the maximum drawdown from the running peak
    #: (``max_drawdown_p95_fraction`` is reading (a1), H1's quantity)
    max_drawdown_p95_fraction_returns: float | None = None
    #: diagnostic Sharpe-difference CIs (``market_ew`` for H3), reported next to T6, never part of its decision
    diagnostic_sharpe_diff_cis: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    #: the kill experiments of the family's campaign: ``{"E2": {"status": "pass" | "kill" | …, "reasons": [...]}}``
    kills: Mapping[str, Mapping[str, object]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["sharpe_by_multiplier"] = {str(k): v for k, v in self.sharpe_by_multiplier.items()}
        d["diagnostic_sharpe_diff_cis"] = {k: list(v) for k, v in self.diagnostic_sharpe_diff_cis.items()}
        d["kills"] = {k: dict(v) for k, v in self.kills.items()}
        return d

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateInputs:
        kwargs: dict[str, object] = dict(data)
        multipliers = kwargs.get("sharpe_by_multiplier", {})
        if isinstance(multipliers, Mapping):
            kwargs["sharpe_by_multiplier"] = {float(k): float(str(v)) for k, v in multipliers.items()}
        diff = kwargs.get("sharpe_diff_vs_donchian_ci")
        if isinstance(diff, list):
            kwargs["sharpe_diff_vs_donchian_ci"] = (float(diff[0]), float(diff[1]))
        diagnostics = kwargs.get("diagnostic_sharpe_diff_cis")
        if isinstance(diagnostics, Mapping):
            kwargs["diagnostic_sharpe_diff_cis"] = {
                str(k): (float(str(v[0])), float(str(v[1])))
                for k, v in diagnostics.items()
                if isinstance(v, list | tuple)
            }
        elif diagnostics is None:
            kwargs["diagnostic_sharpe_diff_cis"] = {}
        if kwargs.get("kills") is None:
            kwargs["kills"] = {}
        for key, value in list(kwargs.items()):  # non-finite floats come back from JSON as strings
            if isinstance(value, str) and value in _NON_FINITE:
                kwargs[key] = float(value)
        fields = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in kwargs.items() if k in fields})  # type: ignore[arg-type]

    @classmethod
    def load(cls, path: str | Path) -> GateInputs:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GateError(f"cannot read gate inputs {path}: {exc}") from exc
        if not isinstance(raw, Mapping):
            raise GateError(f"{path}: expected a JSON object")
        return cls.from_mapping({str(k): v for k, v in raw.items()})


@dataclass(frozen=True, slots=True)
class CriterionResult:
    id: str
    name: str
    value: str
    threshold: str
    passed: bool | None  # None: not evaluated / not applicable / deferred
    status: str  # "pass" | "fail" | not_evaluated | not_applicable | deferred
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class GateResult:
    variant: str
    trial_id: str
    passed: bool
    criteria: tuple[CriterionResult, ...]
    trial_count: int
    notes: Mapping[str, object] = field(default_factory=dict)  # the inputs' notes: deflation scopes, trial ids behind V

    @property
    def failing(self) -> tuple[CriterionResult, ...]:
        return tuple(c for c in self.criteria if c.status == "fail")

    @property
    def blocking(self) -> tuple[CriterionResult, ...]:
        return tuple(c for c in self.criteria if _required(c.id) and c.status in ("fail", NOT_EVALUATED))

    def to_dict(self) -> dict[str, object]:
        return {
            "variant": self.variant,
            "trial_id": self.trial_id,
            "passed": self.passed,
            "trial_count": self.trial_count,
            "criteria": [c.to_dict() for c in self.criteria],
            "failing": [c.id for c in self.failing],
            "blocking": [c.id for c in self.blocking],
            "notes": dict(self.notes),
        }

    def markdown(self) -> str:
        lines = [
            f"**{self.variant}** (trial `{self.trial_id}`, registry count {self.trial_count}): "
            f"**{'PASS' if self.passed else 'FAIL'}**",
            "",
            "| # | criterion | value | frozen threshold | result |",
            "|---|---|---|---|---|",
        ]
        for c in self.criteria:
            mark = {"pass": "PASS", "fail": "FAIL"}.get(c.status, c.status)
            detail = f" — {c.detail}" if c.detail else ""
            lines.append(f"| {c.id} | {c.name} | {c.value} | {c.threshold} | {mark}{detail} |")
        return "\n".join(lines)


def _fmt(value: float | None, spec: str = ".3f") -> str:
    return "–" if value is None else format(value, spec)


def _required(criterion_id: str) -> bool:
    """The criteria a PASS needs: T1–T11 at Gate C and every kill experiment the inputs carry (E1 … E9)."""
    return criterion_id in REQUIRED_AT_GATE_C or (criterion_id.startswith("E") and criterion_id[1:].isdigit())


def evaluate_gate(inputs: GateInputs, thresholds: Thresholds | None = None) -> GateResult:
    t = thresholds if thresholds is not None else gate_thresholds()
    out: list[CriterionResult] = []

    def add(cid: str, name: str, value: str, threshold: str, passed: bool | None, detail: str = "") -> None:
        if passed is None:
            status = detail if detail in (NOT_APPLICABLE, NOT_EVALUATED, DEFERRED) else NOT_EVALUATED
            detail_text = "" if detail in (NOT_APPLICABLE, NOT_EVALUATED, DEFERRED) else detail
            out.append(CriterionResult(cid, name, value, threshold, None, status, detail_text))
        else:
            out.append(CriterionResult(cid, name, value, threshold, passed, "pass" if passed else "fail", detail))

    # T1 bootstrap CI lower bound
    add(
        "T1",
        "bootstrap 95 % CI for Sharpe, lower bound",
        f"[{inputs.sharpe_ci_lower:.3f}, {inputs.sharpe_ci_upper:.3f}] (point {inputs.sharpe:.3f})",
        f"> {t.sharpe_ci_lower_bound_gt:g}",
        inputs.sharpe_ci_lower > t.sharpe_ci_lower_bound_gt,
    )
    # T2 DSR p-value with N = every validation-reading trial of every family (rule R1)
    p_thr = t.dsr_p_threshold(inputs.trial_count)
    fallback = inputs.notes.get("variance_scope") == VARIANCE_SCOPE_FALLBACK_NOTE
    if inputs.dsr_p_value is None:
        add("T2", "deflated Sharpe p-value", "–", f"< {p_thr:g} (count {inputs.trial_count})", None, NOT_EVALUATED)
    else:
        add(
            "T2",
            "deflated Sharpe p-value",
            f"{inputs.dsr_p_value:.4f}" + (" (variance from the fallback scope)" if fallback else ""),
            f"< {p_thr:g} (N = {inputs.trial_count} validation-reading trials of every family; "
            "rule: ≤ 100 → 0.05, > 100 → 0.01)",
            inputs.dsr_p_value < p_thr and not fallback,
            "the fallback variance scope (rule R2) is never a PASS" if fallback and inputs.dsr_p_value < p_thr else "",
        )
    # T3 PBO
    if inputs.pbo is None:
        add("T3", "PBO (CSCV, S = 16)", "–", f"< {t.pbo_lt:g}", None, NOT_APPLICABLE)
    else:
        add("T3", "PBO (CSCV, S = 16)", f"{inputs.pbo:.3f}", f"< {t.pbo_lt:g}", inputs.pbo < t.pbo_lt)
    # T4 closed trades — restated for a portfolio family: full-book decision days AND closed symbol-trades
    if t.min_full_book_decision_days is None:
        add(
            "T4",
            "closed trades in the validation split",
            str(inputs.closed_trades),
            f"≥ {t.min_closed_trades}",
            inputs.closed_trades >= t.min_closed_trades,
        )
    elif inputs.full_book_decision_days is None:
        t4_rule = f"≥ {t.min_full_book_decision_days} full-book days and ≥ {t.min_closed_trades} closed symbol-trades"
        add(
            "T4",
            "activity: full-book decision days and closed symbol-trades",
            f"full-book days –, closed symbol-trades {inputs.closed_trades}",
            t4_rule,
            None,
            NOT_EVALUATED,
        )
    else:
        t4_rule = f"≥ {t.min_full_book_decision_days} full-book days and ≥ {t.min_closed_trades} closed symbol-trades"
        days_ok = inputs.full_book_decision_days >= t.min_full_book_decision_days
        trades_ok = inputs.closed_trades >= t.min_closed_trades
        add(
            "T4",
            "activity: full-book decision days and closed symbol-trades",
            f"full-book days {inputs.full_book_decision_days}, closed symbol-trades {inputs.closed_trades}",
            t4_rule,
            days_ok and trades_ok,
            ""
            if days_ok and trades_ok
            else ("too few full-book days" if not days_ok else "too few closed symbol-trades"),
        )
    # T5 cost sensitivity
    s = inputs.sharpe_by_multiplier
    if not all(m in s for m in (1.0, 2.0, 3.0)):
        add("T5", "cost sensitivity", "–", "Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0", None, NOT_EVALUATED)
    else:
        ratio_ok = s[2.0] >= t.cost_sharpe_2x_over_1x_ge * s[1.0]
        three_ok = s[3.0] > t.cost_sharpe_3x_gt
        add(
            "T5",
            "cost sensitivity",
            f"Sharpe 1× {s[1.0]:.3f}, 2× {s[2.0]:.3f}, 3× {s[3.0]:.3f}",
            f"Sharpe(2×) ≥ {t.cost_sharpe_2x_over_1x_ge:g} × Sharpe(1×) and Sharpe(3×) > {t.cost_sharpe_3x_gt:g}",
            ratio_ok and three_ok,
            "" if ratio_ok and three_ok else ("2× ratio fails" if not ratio_ok else "3× not positive"),
        )
    # T6 baseline superiority
    missing = [b for b in t.baseline_superiority if b not in inputs.baseline_sharpes]
    if missing or inputs.sharpe_diff_vs_donchian_ci is None:
        add(
            "T6",
            "baseline superiority",
            "–",
            f"above {' and '.join(t.baseline_superiority)}; diff CI vs {t.sharpe_difference_ci_excludes_zero_vs} "
            "excludes 0",
            None,
            NOT_EVALUATED,
        )
    else:
        above = all(inputs.sharpe > inputs.baseline_sharpes[b] for b in t.baseline_superiority)
        lo, hi = inputs.sharpe_diff_vs_donchian_ci
        excludes = lo > 0.0  # "above" and "excludes zero" together: the whole interval lies above zero
        baselines_text = ", ".join(f"{b} {inputs.baseline_sharpes[b]:.3f}" for b in t.baseline_superiority)
        diagnostics = "".join(
            f"; diagnostic diff CI vs {name} [{a:.3f}, {b:.3f}]"
            for name, (a, b) in inputs.diagnostic_sharpe_diff_cis.items()
        )
        add(
            "T6",
            "baseline superiority",
            f"Sharpe {inputs.sharpe:.3f} vs {baselines_text}; diff CI vs {t.sharpe_difference_ci_excludes_zero_vs} "
            f"[{lo:.3f}, {hi:.3f}]{diagnostics}",
            f"net Sharpe above {' and '.join(t.baseline_superiority)}; 95 % CI of the Sharpe difference vs "
            f"{t.sharpe_difference_ci_excludes_zero_vs} excludes 0",
            above and excludes,
            "" if above and excludes else ("not above both baselines" if not above else "difference CI includes 0"),
        )
    # T7 plateau
    grid_name = f"{t.grid_points}-point grid" if t.grid_points else "pre-registered grid"
    if inputs.plateau_score is None or inputs.plateau_max_cliff_drop is None:
        add(
            "T7",
            f"plateau score and cliffs over the {grid_name}",
            "–",
            f"> {t.plateau_score_gt:g}; no adjacent drop > {t.plateau_max_cliff_drop:.0%} of the neighbourhood max",
            None,
            NOT_EVALUATED,
        )
    else:
        ok = inputs.plateau_score > t.plateau_score_gt and inputs.plateau_max_cliff_drop <= t.plateau_max_cliff_drop
        add(
            "T7",
            f"plateau score and cliffs over the {grid_name}",
            f"score {inputs.plateau_score:.3f}, max adjacent drop {inputs.plateau_max_cliff_drop:.3f}",
            f"> {t.plateau_score_gt:g}; no adjacent drop > {t.plateau_max_cliff_drop:.0%} of the neighbourhood max",
            ok,
        )
    # T8 regime slices: the market-regime family, and for a later family the funding-regime family too
    regime_rule = (
        f"Sharpe ≥ 0 in ≥ {t.regime_sharpe_nonnegative_min_count} of 5 regimes, none below {t.regime_sharpe_floor:g}"
    )
    funding_family = t.funding_regime_nonnegative_min_count is not None and t.funding_regime_sharpe_floor is not None
    if funding_family:
        regime_rule += (
            f"; funding regimes: Sharpe ≥ {t.funding_regime_sharpe_floor:g} in both and ≥ 0 in at least "
            f"{t.funding_regime_nonnegative_min_count}"
        )
    name_t8 = "regime slices (UNKNOWN excluded)" + (", market and funding families" if funding_family else "")
    if not inputs.regime_sharpes or (funding_family and not inputs.funding_regime_sharpes):
        add("T8", name_t8, "–", regime_rule, None, NOT_EVALUATED)
    else:
        nonneg = sum(1 for v in inputs.regime_sharpes.values() if v >= 0.0)
        worst = min(inputs.regime_sharpes.values())
        market_ok = nonneg >= t.regime_sharpe_nonnegative_min_count and worst >= t.regime_sharpe_floor
        text = ", ".join(f"{k} {v:.2f}" for k, v in sorted(inputs.regime_sharpes.items()))
        funding_ok = True
        if funding_family:
            assert inputs.funding_regime_sharpes is not None
            assert t.funding_regime_nonnegative_min_count is not None and t.funding_regime_sharpe_floor is not None
            f_nonneg = sum(1 for v in inputs.funding_regime_sharpes.values() if v >= 0.0)
            f_worst = min(inputs.funding_regime_sharpes.values())
            funding_ok = (
                len(inputs.funding_regime_sharpes) >= 2
                and f_nonneg >= t.funding_regime_nonnegative_min_count
                and f_worst >= t.funding_regime_sharpe_floor
            )
            text += "; funding " + ", ".join(f"{k} {v:.2f}" for k, v in sorted(inputs.funding_regime_sharpes.items()))
        add(
            "T8",
            name_t8,
            text,
            regime_rule,
            market_ok and funding_ok,
            ""
            if market_ok and funding_ok
            else ("market-regime rule fails" if not market_ok else "funding-regime rule fails"),
        )
    # T9 drawdown p95 — under both readings when the family lists two quantities (HYPOTHESIS_H3.md §8)
    both = len(t.max_drawdown_p95_readings) >= 2
    t9_rule = f"< {t.max_drawdown_p95_lt_fraction_of_capital:.0%} of capital" + (
        " under both readings (USD PnL additive; returns on equity compounded)" if both else ""
    )
    if inputs.max_drawdown_p95_fraction is None or (both and inputs.max_drawdown_p95_fraction_returns is None):
        add("T9", "max-drawdown bootstrap 95th percentile", "–", t9_rule, None, NOT_EVALUATED)
    elif both:
        assert inputs.max_drawdown_p95_fraction_returns is not None
        a1_ok = inputs.max_drawdown_p95_fraction < t.max_drawdown_p95_lt_fraction_of_capital
        a2_ok = inputs.max_drawdown_p95_fraction_returns < t.max_drawdown_p95_lt_fraction_of_capital
        add(
            "T9",
            "max-drawdown bootstrap 95th percentile",
            f"(a1) USD PnL {inputs.max_drawdown_p95_fraction:.2%}, (a2) returns compounded "
            f"{inputs.max_drawdown_p95_fraction_returns:.2%} of capital",
            t9_rule,
            a1_ok and a2_ok,
            "" if a1_ok and a2_ok else ("the USD reading fails" if not a1_ok else "the returns reading fails"),
        )
    else:
        add(
            "T9",
            "max-drawdown bootstrap 95th percentile",
            f"{inputs.max_drawdown_p95_fraction:.2%} of capital",
            t9_rule,
            inputs.max_drawdown_p95_fraction < t.max_drawdown_p95_lt_fraction_of_capital,
        )
    # T10 inverted signal
    if inputs.inverted_ci_lower is None:
        add(
            "T10",
            "inverted-signal sanity",
            "–",
            f"inverted CI lower bound must not exceed {t.inverted_signal_ci_lower_bound_must_not_exceed:g}",
            None,
            NOT_EVALUATED,
        )
    else:
        add(
            "T10",
            "inverted-signal sanity",
            f"inverted CI lower bound {inputs.inverted_ci_lower:.3f}",
            f"must not exceed {t.inverted_signal_ci_lower_bound_must_not_exceed:g}",
            not inputs.inverted_ci_lower > t.inverted_signal_ci_lower_bound_must_not_exceed,
        )
    # T11 minimum backtest length
    if inputs.min_backtest_length_hours is None:
        add("T11", "minimum backtest length", "–", f"≤ {inputs.actual_hours} h (actual)", None, NOT_EVALUATED)
    else:
        add(
            "T11",
            "minimum backtest length",
            f"{inputs.min_backtest_length_hours:,.0f} h",
            f"≤ {inputs.actual_hours} h (actual validation length)",
            inputs.min_backtest_length_hours <= inputs.actual_hours,
        )
    # T12, T13 deferred
    add(
        "T12", "walk-forward (Gate D)", "–", "SD/mean < 0.5; decay corr > −0.3; ≥ 60 % windows positive", None, DEFERRED
    )
    add(
        "T13",
        "test split (opened once)",
        "–",
        f"net Sharpe > {t.test_split_sharpe_gt:g} and above {' and '.join(t.test_split_above_baselines)}",
        None,
        DEFERRED,
    )

    # the kill experiments of the family's campaign (HYPOTHESIS_H3.md §8, §11): a PASS needs none to have fired and
    # every one evaluated
    for kill_id in sorted(inputs.kills, key=lambda k: (len(k), k)):
        record = inputs.kills[kill_id]
        status = str(record.get("status", NOT_EVALUATED))
        reasons = record.get("reasons")
        reason_text = "; ".join(str(r) for r in reasons) if isinstance(reasons, list) else ""
        title = str(record.get("title") or f"kill experiment {kill_id}")
        if status == KILL_STATUS_FIRED:
            add(kill_id, title, "fired", "must not fire", False, reason_text)
        elif status == KILL_STATUS_PASS:
            add(kill_id, title, "passed", "must not fire", True)
        else:
            add(kill_id, title, status, "must not fire", None, NOT_EVALUATED)
    passed = all(c.status == "pass" for c in out if _required(c.id))
    return GateResult(inputs.variant, inputs.trial_id, passed, tuple(out), inputs.trial_count, dict(inputs.notes))


# --------------------------------------------------------------------------------------
# registry / artifact consistency
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConsistencyReport:
    run_directories: int
    registered_trials: int
    registered_validation_trials: int
    orphan_runs: tuple[str, ...]  # run directories without a registry row
    incomplete_runs: tuple[str, ...]  # registered but not completed

    @property
    def consistent(self) -> bool:
        return not self.orphan_runs and self.registered_trials >= self.run_directories

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "consistent": self.consistent}


def check_registry_consistency(
    registry: TrialRegistry, artifacts_dir: str | Path, hypothesis_id: str = "H1"
) -> ConsistencyReport:
    runs_dir = Path(artifacts_dir) / "runs"
    run_dirs = (
        sorted(p for p in runs_dir.iterdir() if p.is_dir() and (p / "metrics.json").is_file())
        if runs_dir.is_dir()
        else []
    )
    orphans: list[str] = []
    incomplete: list[str] = []
    for d in run_dirs:
        row = registry.get(d.name)
        if row is None:
            orphans.append(d.name)
        elif row.status == "running":
            incomplete.append(d.name)
    return ConsistencyReport(
        run_directories=len(run_dirs),
        registered_trials=registry.count_all(all_splits=True),
        registered_validation_trials=registry.count(hypothesis_id),
        orphan_runs=tuple(orphans),
        incomplete_runs=tuple(incomplete),
    )


def require_consistency(
    registry: TrialRegistry, artifacts_dir: str | Path, hypothesis_id: str = "H1"
) -> ConsistencyReport:
    report = check_registry_consistency(registry, artifacts_dir, hypothesis_id)
    if not report.consistent:
        raise RegistryMismatchError(
            f"registry/artifact mismatch under {artifacts_dir}: {report.run_directories} run directories, "
            f"{report.registered_trials} registered trials, unregistered runs {list(report.orphan_runs)}; "
            "the gate refuses to run (HYPOTHESIS.md §9: every run is registered)"
        )
    return report


def gate_c_outcome(results: Sequence[GateResult]) -> bool:
    """Gate C passes when at least one variant's primary configuration passes (HYPOTHESIS.md §8)."""
    return any(r.passed for r in results)


__all__ = [
    "DEFERRED",
    "GATE_CONSTANTS",
    "KILL_LEVELS",
    "KILL_STATUS_FIRED",
    "KILL_STATUS_PASS",
    "NOT_APPLICABLE",
    "NOT_EVALUATED",
    "REQUIRED_AT_GATE_C",
    "VARIANCE_SCOPE_FALLBACK_NOTE",
    "ConsistencyReport",
    "CriterionResult",
    "GateError",
    "GateInputs",
    "GateResult",
    "RegistryMismatchError",
    "Thresholds",
    "check_registry_consistency",
    "evaluate_gate",
    "gate_c_outcome",
    "gate_thresholds",
    "load_thresholds",
    "looser_than_h1",
    "require_consistency",
]
