"""The portfolio-family campaign runner (task E-46, family-aware since E-52a): §9 of docs/HYPOTHESIS_H3.md — and of
docs/HYPOTHESIS_H4.md — on symbol sets through the normal harness path.

Every run is a registered trial of :mod:`cts.backtest.portfolio` (``run_set_from_store`` / ``PortfolioBacktest``):
the family guards of ``cts/backtest/splits.py`` (a withdrawn or closed family registers nothing; a draft family
refuses any validation-reading window before the freeze; a decided family, E-60, refuses any new validation-reading
trial), the test-split lock and the registry's ceiling apply exactly
as they do to a CLI run — the campaign **surfaces** such a refusal as the harness's own exception and never works
around it. Before the freeze it therefore runs only on the burn-in (train-only, ``H3-dev``); after the freeze the same
plan ran on the decision window under ``H3``. Since E-60 (2026-11-09) H3 and H4 are decided families
(``config/family_decisions.json``): a new run on a window that reads the validation split is refused
(``DecidedFamilyError``), completed trials are still reused and analysed, and train-only windows run as before.

**The plan (§9, binding order).** The two decision runs (H3a ``rank_carry``, H3b ``rank_carry_buffered`` at 1×); E0
on them (the decomposition's tie-out to the cent and the funding identity ``payment = position × mark × rate`` at
every settlement — the reconstruction of two settlements by hand from the raw files is the operator's step); then
per variant E2, E1, E3, E8, E9 in that order; only if at least one variant survives: the five baselines at 1×, the
hand check of ``btc_buy_hold`` (E0 (a)), the cost re-runs at 0.5×, 2×, 3× of the variants and (by default) of the
baselines, E4 (T6 against ``market_ew`` and ``naive_carry``, the difference CI against ``naive_carry``, the diagnostic
CI against ``market_ew``), E5 (market regimes, funding regimes, calendar years); the 18-point grid of §2 for a
surviving variant (``exit = min(2 × entry, 0.5)`` for H3b; E6), the inverted-signal run (T10) and E7 (T1, T2 under
rules R1 and R2, T11). The gate inputs of every variant carry the restated T4, T8's two families, T9's two readings,
the kills and the registered diagnostics (§8) in their notes, for ``scripts/acceptance_gate.py``.

Trial ids are deterministic (``<prefix>-<label>``); a completed trial with artifacts is reused and a crashed one keeps
its row (the retry gets ``-r2`` …), as the H1 campaign does. ``plan()`` lists the trials without running anything.
:meth:`H3Campaign.adopt` lets a label of the plan stand on an existing registered run made under another id (the
calibration runs of §12, made by the CLI) when its strategy, cost multiplier and window are the plan's, so that no
trial is spent twice; the adopted run is analysed and evaluated exactly like one the campaign made.

**Memory (task E-50).** The campaign's footprint does not grow with the number of finished trials: a trial's
:class:`~cts.analytics.artifacts.RunArtifacts` is loaded lazily (``RunArtifacts.load(..., lazy=True)``: the metrics,
the configuration, the trial record and the equity columns), its per-bar table, fills, funding events and decision
records are read when :meth:`H3Campaign.analyze` or the E0 hand check needs them and **released** right after
(:meth:`RunArtifacts.release`), and what stays in ``runs`` and ``analyses`` is the summary — the
:class:`~cts.analytics.h3.H3RunAnalysis` with its metrics, intervals, strata, trades and diagnostics, and the released
run. A later read of a released collection (the E0 funding identity, the fill count of E1) re-reads the file. Nothing
in the outputs depends on this: every analysis is computed from a fully loaded run, in the same order as before.

**Families (task E-52a).** Everything that was an H3 constant is a :class:`FamilySpec` resolved from the document's
``hypothesis_family`` (:func:`family_spec_for`, cross-checked against the document's own block): the variants and their
labels (H3a/H3b; H4a alone since the H4 freeze, its sheet's A2: H4b fired E6 on the burn-in grid and spends no
validation-reading trial, which the summary records from the document's wording and nothing recomputes), the
baselines, the baseline of E0's hand check and of the diagnostic CI, T6's comparison set (the document's
``thresholds``), the grid builder (the same override keys for both families — ``signal.lookback_days``,
``universe.top_n``, ``legs.entry_quantile`` / ``exit_quantile`` — with ``exit = min(2 × entry, 0.5)`` for a strategy
whose class says it is buffered), the inverted request (``params.invert_direction``, honoured by every portfolio
strategy), the E3 reading (H3's restatement for H3, H1's for H4), the output directory ``experiments_<family>`` and
the summary's wording. H3's outputs stay byte-identical to E-46/E-50's (checked with ``e49_compare.py``).

**Family H5 (tasks E-54, E-55; docs/HYPOTHESIS_H5.md §5, §8.1).** :data:`H5_SPEC` is cross-checked against the document
by :func:`family_spec_for`. The grid's third axis is the per-name volatility lookback (``volatility.lookback_days``),
not a leg quantile (:data:`GRID_AXIS_VOLATILITY_LOOKBACK`). **H5 adopts nothing** (the user's decision of 2026-11-06):
:meth:`H3Campaign.adopt` requires a row's risk and execution hashes to equal the campaign's, so H3's rows, made under
``h3.yaml`` and ``h3_research.yaml``, could not stand under H5's two files; the guard stays as it is and the family's
three baselines (:data:`H5_BASELINES`) are run at the 100,000 USD scale, at 1× and the three cost re-runs:
``btc_buy_hold`` (E0's hand check, the concentrated single-name reference), ``market_vol_targeted`` (the comparable-risk
passive exposure, T6's passive comparison and the diagnostic CI) and ``naive_tsm`` (the mechanistic twin, T6's
difference CI). With the two variants and their re-runs the base plan spends 2 + 6 + 12 = 20 trials before any grid.

**Guards on wrong input (2026-11-05 hardening).** Each refuses before a trial is spent and cannot fire on a correctly
configured campaign: a completed row is reused only for the run it recorded (family, window, strategy, costs,
configuration hash, warm-up), and a completed row without artifacts under ``--artifacts-dir`` is refused instead of
retried; an adopted row must also share the warm-up, the risk and execution hashes and the symbol set. On a window that
reads the validation split under the frozen document (:attr:`H3Campaign.spends_validation_reads`) the development
settings (``run_grid`` / ``run_inverted`` ``always``, ``spend_after_early_kill``), bootstrap settings other than §8.1
``t9``'s and a label of §8.1 ``baselines_adopted`` (``new_reads: 0``) left unadopted are refused; E0's funding identity
on a decision run stops the campaign as its hand check does; the statistics are not written to a row restored from a
committed file, nor rewritten unchanged.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.cost_sensitivity import CostPoint, evaluate_cost_sensitivity
from cts.analytics.h3 import H3RunAnalysis, analyze_h3_run
from cts.analytics.regimes import UNKNOWN
from cts.analytics.run_analysis import RunAnalysis
from cts.analytics.stratified import regime_slices
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import DEFAULT_WARMUP_BARS
from cts.backtest.portfolio import (
    FORCED_CLOSE_SLIPPAGE_MULTIPLIER,
    RUN_KIND,
    PortfolioBacktest,
    PortfolioRunSpec,
    run_set_from_store,
)
from cts.backtest.splits import Splits, document_is_draft
from cts.config.loader import RiskLimits, StrategyConfig
from cts.core.time import format_utc
from cts.data.loader import SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.sim import SimConfig
from cts.research.experiments import (
    ExperimentError,
    ExperimentResult,
    PlateauResult,
    _jsonable,
    _num,
    e0_sanity,
    e1_activity_h3,
    e2_costs_h3,
    e3_funding_h1_reading,
    e3_funding_h3,
    e4_baselines,
    e5_regimes_h3,
    e6_plateau,
    e7_significance,
    e8_concentration,
    e9_delisting,
    kills_for_gate,
    require_same_closes,
)
from cts.strategies.catalog import load_strategy, strategy_is_buffered
from cts.validation.bootstrap import sharpe_difference_ci
from cts.validation.families import family_of, hypothesis_document_for
from cts.validation.gate import GateInputs, Thresholds, load_thresholds
from cts.validation.hypothesis_doc import Preregistered, load_preregistered
from cts.validation.registry import TrialRecord, TrialRegistry, committed_trial_ids

#: E3's reading of a family (docs/HYPOTHESIS_H4.md §8.1 ``evaluation_rules.e3_reading``): H3's restatement (carry
#: collected, price consumption, the paying side; the two ``e3_net_funding_received_min`` /
#: ``e3_price_consumption_of_net_funding_max`` kill levels) or H1's (the paid share of gross PnL, the paying side)
E3_READING_H3_RESTATED: Final[str] = "h3_restated"
E3_READING_H1: Final[str] = "h1"
H3_ONLY_E3_KEYS: Final[tuple[str, ...]] = ("e3_net_funding_received_min", "e3_price_consumption_of_net_funding_max")
#: the grid's third axis: the leg quantile of H3 and H4 (``legs.entry_quantile``) or H5's per-name volatility lookback
GRID_AXIS_LEG_QUANTILE: Final[str] = "leg_quantile"
GRID_AXIS_VOLATILITY_LOOKBACK: Final[str] = "volatility_lookback"


@dataclass(frozen=True, slots=True)
class FamilySpec:
    """What the campaign needs to know about a portfolio family beyond its document's §8.1 block (task E-52a).

    The document carries the thresholds, the kill levels, the grid axes, the windows and the names of the strategies
    and baselines; the spec carries the plan's labels and the roles the document's prose assigns (which baseline
    E0's hand check runs on, which one the diagnostic CI is against, how E3 is read, which families' rows may be
    adopted). :func:`family_spec_for` checks the two against each other before a trial is spent.
    """

    family: str
    #: plan label → strategy, in the document's order (``h3a``/``h3b``; ``h4a``)
    variants: Mapping[str, str]
    #: strategy → the document's label (``H3a``, ``H4a``)
    variant_labels: Mapping[str, str]
    #: the baselines of the document's §5, in its order
    baselines: tuple[str, ...]
    e0_hand_check_baseline: str
    diagnostic_ci_baseline: str
    e3_reading: str
    default_trial_prefix: str
    #: families whose completed rows a label of this plan may be adopted from (H4 adopts H3's five baselines,
    #: docs/HYPOTHESIS_H4.md §5 and §8.1 ``h4.baselines_adopted``); the campaign's own id is always admitted
    adopt_from_families: tuple[str, ...] = ()
    #: sentences the summary states under the decision table, in the document's wording: facts of the record that no
    #: run of the plan recomputes (H4b's burn-in kill); none for H3, whose summary stays byte-identical
    summary_notes: tuple[str, ...] = ()
    grid_third_axis: str = GRID_AXIS_LEG_QUANTILE
    #: the baselines of this plan that may stand on a row of ``adopt_from_families`` (:meth:`H3Campaign.adopt`); empty:
    #: every baseline may (H4). H5 adopts nothing: its ``adopt_from_families`` is empty, so no other family's row stands
    adoptable_baselines: tuple[str, ...] = ()

    @property
    def document_name(self) -> str:
        return f"docs/HYPOTHESIS_{self.family}.md"

    @property
    def output_dir_name(self) -> str:
        """``experiments_h3`` / ``experiments_h4`` / ``experiments_h5`` under the artifacts directory."""
        return f"experiments_{self.family.lower()}"

    @property
    def analysis_file_prefix(self) -> str:
        """``h3_analysis_<label>.json`` / ``h4_analysis_<label>.json`` / ``h5_analysis_<label>.json``."""
        return f"{self.family.lower()}_analysis"


H3A: Final[str] = "rank_carry"
H3B: Final[str] = "rank_carry_buffered"
H4A: Final[str] = "rank_momentum"
#: H4b: killed on the burn-in grid (docs/HYPOTHESIS_H4.md §9), no variant of the plan; its YAML stays the frozen record
H4B: Final[str] = "rank_momentum_buffered"
H5A: Final[str] = "tsm_vol_scaled"
H5B: Final[str] = "tsm_vol_scaled_banded"
#: label → strategy of the two variants (docs/HYPOTHESIS_H3.md §1.3)
H3_VARIANTS: Final[Mapping[str, str]] = {"h3a": H3A, "h3b": H3B}
H3_VARIANT_LABEL: Final[Mapping[str, str]] = {H3A: "H3a", H3B: "H3b"}
#: the five baselines of §5, in the document's order
H3_BASELINES: Final[tuple[str, ...]] = ("flat", "market_ew", "market_vol_targeted", "naive_carry", "btc_buy_hold")
#: docs/HYPOTHESIS_H4.md §5: H3's five (adopted from the H3 decision campaign) and the ``naive_momentum`` twin
H4_VARIANTS: Final[Mapping[str, str]] = {"h4a": H4A}
H4_VARIANT_LABEL: Final[Mapping[str, str]] = {H4A: "H4a"}
H4_BASELINES: Final[tuple[str, ...]] = (*H3_BASELINES, "naive_momentum")
#: docs/HYPOTHESIS_H5.md §1.3: two variants at the 100,000 USD research scale
H5_VARIANTS: Final[Mapping[str, str]] = {"h5a": H5A, "h5b": H5B}
H5_VARIANT_LABEL: Final[Mapping[str, str]] = {H5A: "H5a", H5B: "H5b"}
#: docs/HYPOTHESIS_H5.md §5: all three run at the H5 scale, 1× and the three cost re-runs each (12 trials), none adopted
H5_BASELINES: Final[tuple[str, ...]] = ("btc_buy_hold", "market_vol_targeted", "naive_tsm")
#: H5's diagnostic CI: the comparable-risk passive exposure, ``market_ew`` not being a baseline of that family
H5_DIAGNOSTIC_CI_BASELINE: Final[str] = "market_vol_targeted"
COST_RERUNS: Final[tuple[float, ...]] = (0.5, 2.0, 3.0)
DEFAULT_TRIAL_PREFIX: Final[str] = "h3"
#: the diagnostic CI of H3 and H4 (H5 has its own, above)
DIAGNOSTIC_CI_BASELINE: Final[str] = "market_ew"
E0_HAND_CHECK_BASELINE: Final[str] = "btc_buy_hold"
#: E0 (b): the funding identity is checked on BTCUSDT, ETHUSDT and the alt with the most in-position settlements
E0_FUNDING_SYMBOLS: Final[tuple[str, ...]] = ("BTCUSDT", "ETHUSDT")
HALF: Final[Decimal] = Decimal("0.5")

H3_SPEC: Final[FamilySpec] = FamilySpec(
    family="H3",
    variants=H3_VARIANTS,
    variant_labels=H3_VARIANT_LABEL,
    baselines=H3_BASELINES,
    e0_hand_check_baseline=E0_HAND_CHECK_BASELINE,
    diagnostic_ci_baseline=DIAGNOSTIC_CI_BASELINE,
    e3_reading=E3_READING_H3_RESTATED,
    default_trial_prefix=DEFAULT_TRIAL_PREFIX,
)
H4_SPEC: Final[FamilySpec] = FamilySpec(
    family="H4",
    variants=H4_VARIANTS,
    variant_labels=H4_VARIANT_LABEL,
    baselines=H4_BASELINES,
    e0_hand_check_baseline=E0_HAND_CHECK_BASELINE,
    diagnostic_ci_baseline=DIAGNOSTIC_CI_BASELINE,
    e3_reading=E3_READING_H1,
    default_trial_prefix="h4",
    adopt_from_families=("H3",),
    summary_notes=(
        f"H4b `{H4B}` is not in this campaign: it fired E6 on the family's burn-in grid (one cliff of 30.4 % of the "
        "grid maximum; docs/HYPOTHESIS_H4.md §9, §12.2) and spends no validation-reading trial, the family's first "
        "pre-registered kill (docs/decisions/h4_freeze.md A2).",
    ),
)
H5_SPEC: Final[FamilySpec] = FamilySpec(
    family="H5",
    variants=H5_VARIANTS,
    variant_labels=H5_VARIANT_LABEL,
    baselines=H5_BASELINES,
    e0_hand_check_baseline=E0_HAND_CHECK_BASELINE,
    diagnostic_ci_baseline=H5_DIAGNOSTIC_CI_BASELINE,
    e3_reading=E3_READING_H1,
    default_trial_prefix="h5",
    adopt_from_families=(),
    grid_third_axis=GRID_AXIS_VOLATILITY_LOOKBACK,
    adoptable_baselines=(),
)
FAMILY_SPECS: Final[Mapping[str, FamilySpec]] = {spec.family: spec for spec in (H3_SPEC, H4_SPEC, H5_SPEC)}


def family_spec_for(pre: Preregistered) -> FamilySpec:
    """The :class:`FamilySpec` of the document's family, checked against the document's own block.

    Refused (:class:`~cts.research.experiments.ExperimentError`) when no spec exists for the family, when the block's
    ``strategies`` or ``config_files.baselines`` name other strategies than the spec, when T6's comparison set or the
    difference-CI baseline of ``thresholds`` is not among the baselines, or when the E3 reading and the kill levels
    disagree (H3's restatement needs its two levels; H1's reading must not carry them unread).
    """
    spec = FAMILY_SPECS.get(pre.hypothesis_family)
    if spec is None:
        raise ExperimentError(
            f"no campaign specification for family {pre.hypothesis_family!r} (known: {sorted(FAMILY_SPECS)})"
        )
    block = pre.family_block
    strategies = block.get("strategies")
    if isinstance(strategies, Mapping) and {str(k): str(v) for k, v in strategies.items()} != dict(spec.variants):
        raise ExperimentError(
            f"{spec.document_name} §8.1 names the variants {dict(strategies)}, the spec {dict(spec.variants)}"
        )
    files = block.get("config_files")
    if isinstance(files, Mapping) and isinstance(files.get("baselines"), list):
        named = tuple(Path(str(p)).stem for p in files["baselines"])
        if named != spec.baselines:
            raise ExperimentError(f"{spec.document_name} §8.1 names the baselines {named}, the spec {spec.baselines}")
    superiority = pre.thresholds.get("baseline_superiority")
    names = [str(b) for b in superiority] if isinstance(superiority, list) else []
    names.append(str(pre.thresholds.get("sharpe_difference_ci_excludes_zero_vs")))
    unknown = [b for b in names if b not in spec.baselines]
    if unknown:
        raise ExperimentError(f"{spec.document_name} §8.1 T6 names {unknown}, which are not baselines of the plan")
    has_h3_keys = all(key in pre.kill_levels for key in H3_ONLY_E3_KEYS)
    if spec.e3_reading == E3_READING_H3_RESTATED and not has_h3_keys:
        raise ExperimentError(f"{spec.document_name} §8.1 lacks the kill levels of E3's restatement {H3_ONLY_E3_KEYS}")
    if spec.e3_reading == E3_READING_H1 and any(key in pre.kill_levels for key in H3_ONLY_E3_KEYS):
        raise ExperimentError(
            f"{spec.document_name} §8.1 carries H3's E3 levels {H3_ONLY_E3_KEYS} but the family reads E3 as H1 does"
        )
    return spec


@dataclass(frozen=True, slots=True)
class H3RunRequest:
    label: str
    strategy: str
    cost_multiplier: float = 1.0
    purpose: str = "research"
    param_overrides: Mapping[str, object] = field(default_factory=dict)
    notes: Mapping[str, object] = field(default_factory=dict)

    def trial_id(self, prefix: str) -> str:
        return f"{prefix}-{self.label}"


@dataclass(frozen=True, slots=True)
class PlannedTrial:
    """One row of the dry run: what would be registered, under which id, and whether a completed trial is reused."""

    trial_id: str
    strategy: str
    cost_multiplier: float
    purpose: str
    params: str
    status: str  # new | reused | retry | conditional
    stage: str  # decision | baseline | cost | grid | inverted

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class H3CampaignConfig:
    artifacts_dir: Path
    registry_path: Path
    symbols: tuple[str, ...]
    start_ms: int
    end_ms: int
    split: str
    hypothesis_path: Path = field(default_factory=lambda: hypothesis_document_for("H3"))
    hypothesis_id: str = "H3-dev"
    interval: str = "1h"
    warmup_bars: int = DEFAULT_WARMUP_BARS
    #: the trial ids are ``<prefix>-<label>``; empty: the family's default (``h3`` / ``h4``)
    trial_prefix: str = ""
    universe_source: str = ""
    screen_rule_id: str | None = None
    reps: int = 2_000
    seed: int = 20261017
    run_grid: str = "auto"  # auto (survivors of E1–E5, E8, E9) | never | always
    run_inverted: str = "auto"
    baseline_cost_reruns: bool = True  # §9 budgets the baselines' re-runs; tests switch them off
    #: development only: go on to the baselines, the cost re-runs, E4, E5 and E7 although every variant was killed at
    #: E1–E3, E8 or E9 (§9 spends them only for a survivor). Refused on a window that reads the validation split —
    #: a decision-window campaign keeps §9's order.
    spend_after_early_kill: bool = False
    min_notional_usd: Mapping[str, Decimal] = field(default_factory=dict)
    #: per-symbol ``LOT_SIZE.stepSize`` (``config/symbol_universe.csv``); passed to the runs only when the step sizes
    #: are on (below), so that a reference run without them reproduces whatever the caller loaded
    quantity_step: Mapping[str, Decimal] = field(default_factory=dict)
    #: ``None`` (the default): the document decides — on for a window that reads the validation split (a decision-window
    #: campaign) when §8.1 ``h3.execution_flags.exchange_step_sizes`` is true (E-48, docs/decisions/h3_freeze.md B6),
    #: off otherwise (the burn-in references of §12 were run without the flag and stay reproducible). An explicit
    #: value is honoured and recorded in every run's ``notes.exchange_step_sizes``.
    exchange_step_sizes: bool | None = None
    forced_close_slippage_multiplier: Decimal = FORCED_CLOSE_SLIPPAGE_MULTIPLIER
    log: Callable[[str], None] = print


def exchange_step_sizes_default(pre: Preregistered, *, reads_validation: bool) -> bool:
    """What the document says about the step sizes for a window: on only for a validation-reading (decision-window)
    campaign whose document carries ``h3.execution_flags.exchange_step_sizes: true`` (E-48, B6)."""
    return bool(reads_validation and pre.exchange_step_sizes_for_decision_window)


def _merge(base: Mapping[str, object], overrides: Mapping[str, object]) -> dict[str, object]:
    out: dict[str, object] = dict(base)
    for key, value in overrides.items():
        current = out.get(key)
        if isinstance(value, Mapping) and isinstance(current, Mapping):
            out[key] = _merge(current, value)
        else:
            out[key] = value
    return out


def request_strategy_config(req: H3RunRequest) -> StrategyConfig:
    """The configuration of a request: the strategy's committed YAML (variant ``default``) with the request's overrides
    merged in, its source naming them. Moved out of :meth:`H3Campaign.strategy_config` unchanged (task E-76), so that
    family H7's development grid (:mod:`cts.research.campaign_h7`) builds its points as the campaign builds a grid
    point's."""
    base = load_strategy(req.strategy, "default")
    if not req.param_overrides:
        return base
    params = _merge(base.params, req.param_overrides)
    return StrategyConfig.from_mapping(
        {"strategy": base.strategy, "variant": base.variant, "params": params},
        source=f"{base.source}#overrides={json.dumps(_jsonable(dict(req.param_overrides)), sort_keys=True)}",
    )


class H3Campaign:
    """Plans, registers and executes a portfolio family's §9 campaign on a symbol set; evaluates and writes the
    artifacts. The family (H3 or H4) is the document's; :attr:`spec` carries its plan (task E-52a)."""

    def __init__(
        self,
        config: H3CampaignConfig,
        *,
        registry: TrialRegistry,
        risk_limits: RiskLimits,
        sim_config: SimConfig,
        store: SilverStore | None = None,
        data: MarketDataSet | None = None,
        symbol_registry: SymbolRegistry | None = None,
        splits: Splits | None = None,
        preregistered: Preregistered | None = None,
    ) -> None:
        if store is None and data is None:
            raise ExperimentError("the campaign needs a silver store or an in-memory data set")
        self.config = config
        self.registry = registry
        self.risk_limits = risk_limits
        self.sim_config = sim_config
        self.store = store
        self._data = data
        self.symbol_registry = symbol_registry if symbol_registry is not None else (store.registry if store else None)
        self.splits: Splits = splits if splits is not None else (store.splits if store is not None else Splits.load())
        self.pre = preregistered if preregistered is not None else load_preregistered(config.hypothesis_path)
        if self.pre.hypothesis_family != family_of(config.hypothesis_id):
            raise ExperimentError(
                f"{config.hypothesis_path} governs family {self.pre.hypothesis_family}, not {config.hypothesis_id!r}"
            )
        #: the family's plan (variants, baselines, roles, E3's reading), checked against the document's block
        self.spec: FamilySpec = family_spec_for(self.pre)
        if not config.trial_prefix:
            config.trial_prefix = self.spec.default_trial_prefix
        # a looser document is refused here, before any trial is spent (plan G.6; cts/validation/gate.py)
        self.thresholds: Thresholds = load_thresholds(config.hypothesis_path, require_match=True)
        self.kill_levels: Mapping[str, float] = dict(self.thresholds.kill_levels)
        #: the exchange step sizes of this campaign's runs: the document's answer for the window unless the caller
        #: decided (E-48, B6); recorded in every run's notes
        self.exchange_step_sizes: bool = (
            exchange_step_sizes_default(self.pre, reads_validation=self.reads_validation)
            if config.exchange_step_sizes is None
            else bool(config.exchange_step_sizes)
        )
        self.runs: dict[str, RunArtifacts] = {}
        self.analyses: dict[str, H3RunAnalysis] = {}
        self.results: list[ExperimentResult] = []
        self.gate_inputs: dict[str, GateInputs] = {}
        self.reused: list[str] = []
        self.executed: list[str] = []
        #: adopted rows of another family (H4's twenty H3 baselines): restored at bootstrap from that family's committed
        #: file, which refuses a row whose content differs, so they are read and never written to
        self.other_family_rows: set[str] = set()
        #: the ids of the rows the bootstrap restores from the committed files, read on the first analysis
        self._committed_ids: frozenset[str] | None = None

    # ---- the window and the guards ---------------------------------------------------------

    @property
    def reads_validation(self) -> bool:
        return "validation" in self.splits.overlapping(self.config.start_ms, self.config.end_ms)

    @property
    def document_is_draft(self) -> bool:
        return document_is_draft(self.config.hypothesis_path)

    @property
    def spends_validation_reads(self) -> bool:
        """The window reads the validation split under the frozen document: every trial is a counted validation read.
        Under a draft the harness refuses each such trial before registration (the draft lock), so nothing can be
        spent and the guards below leave the refusal to it."""
        return self.reads_validation and not self.document_is_draft

    def check_validation_window_settings(self) -> None:
        """Refuse, before any trial, the settings a validation-reading campaign may not use: the development flags that
        spend trials out of §9's order (``run_grid`` / ``run_inverted`` ``'always'``, ``spend_after_early_kill``) and
        bootstrap replications or a seed other than the document's (§8; §8.1 ``<family>.t9`` ``reps`` / ``seed``).
        Train-only windows are unaffected."""
        if not self.spends_validation_reads:
            return
        cfg, doc = self.config, self.spec.document_name
        problems = [
            f"{setting} is a development setting for train-only windows ({doc} §9's order is binding here)"
            for setting, used in (
                ("run_grid='always' (--grid always)", cfg.run_grid == "always"),
                ("run_inverted='always' (--inverted always)", cfg.run_inverted == "always"),
                ("spend_after_early_kill (--spend-after-early-kill)", cfg.spend_after_early_kill),
            )
            if used
        ]
        for key, value in (("reps", cfg.reps), ("seed", cfg.seed)):
            documented = self.pre.t9.get(key)
            if isinstance(documented, int) and not isinstance(documented, bool) and documented != value:
                problems.append(f"the bootstrap {key} is {value}, {doc} §8 / §8.1 t9.{key} says {documented}")
        if problems:
            raise ExperimentError(
                "the window reads the validation split under the frozen document: " + "; ".join(problems)
            )

    def missing_adoptions(self) -> list[str]:
        """The labels of the base plan that §8.1 ``<family>.baselines_adopted`` (``new_reads: 0``) adopts and that stand
        on no adopted row: on a validation-reading window each would spend a trial the document says is not spent
        (H4: the five H3 baselines at the four multipliers). Empty for a train-only window or a document without the
        block."""
        block = self.pre.family_block.get("baselines_adopted")
        if not self.spends_validation_reads or not isinstance(block, Mapping):
            return []
        new_reads = block.get("new_reads")
        strategies = block.get("strategies")
        if isinstance(new_reads, bool) or new_reads != 0 or not isinstance(strategies, list):
            return []
        adopted = {str(s) for s in strategies}
        return [r.label for r in self.planned_requests() if r.strategy in adopted and r.label not in self.runs]

    def adoption_refusal(self) -> str | None:
        """Why :meth:`execute` refuses to start (:meth:`missing_adoptions`), naming the ``--adopt`` flags; ``None`` when
        nothing is missing. The document's ``trial_prefix`` (``h3r2-base``) is the rows' common prefix: the adopted
        family's campaign prefix (``h3r2``) before the label's ``base-``."""
        missing = self.missing_adoptions()
        if not missing:
            return None
        block = self.pre.family_block.get("baselines_adopted")
        assert isinstance(block, Mapping)
        prefix = str(block.get("trial_prefix") or "").removesuffix("-base")
        flags = " ".join(f"--adopt {label}={f'{prefix}-{label}' if prefix else '<trial id>'}" for label in missing)
        return (
            f"{self.spec.document_name} §8.1 {self.spec.family.lower()}.baselines_adopted (new_reads: 0) adopts "
            f"{len(missing)} label(s) of this plan that stand on no adopted row, each of which would spend a "
            f"validation-reading trial; the campaign refuses to start without {flags}"
        )

    def window_utc(self) -> dict[str, str]:
        return {"start": format_utc(self.config.start_ms), "end": format_utc(self.config.end_ms)}

    def decision_window_utc(self) -> dict[str, str]:
        """Rule R2: the family's full decision window as the harness writes ``notes.window_utc``."""
        window = self.pre.decision_window
        if window is None:
            raise ExperimentError(f"{self.config.hypothesis_path}: no decision_window in §8.1")
        return dict(window)

    # ---- the plan ---------------------------------------------------------------------------

    def planned_requests(self) -> list[H3RunRequest]:
        """§9: the decision runs (one per variant), the baselines, then the cost re-runs (variants first)."""
        spec = self.spec
        reqs = [H3RunRequest(f"{label}-1x", strategy, 1.0, "research") for label, strategy in spec.variants.items()]
        reqs += [H3RunRequest(f"base-{b}-1x", b, 1.0, "baseline") for b in spec.baselines]
        for m in COST_RERUNS:
            reqs += [H3RunRequest(f"{label}-{m:g}x", s, m, "cost_sensitivity") for label, s in spec.variants.items()]
            if self.config.baseline_cost_reruns:
                reqs += [H3RunRequest(f"base-{b}-{m:g}x", b, m, "cost_sensitivity") for b in spec.baselines]
        return reqs

    def grid_requests(self, strategy: str) -> list[H3RunRequest]:
        """The 18 points of §2 (lookback × top_n × leg quantile); a buffered variant (H3b): exit = min(2 × entry,
        0.5). The override keys are the same for both families (``signal.lookback_days``, ``universe.top_n``,
        ``legs.entry_quantile`` / ``exit_quantile``); H4's ``signal.skip_days`` stays at the YAML's value. H5's third
        axis is the per-name volatility lookback (``volatility.lookback_days``; the allocator's basket estimator and
        the band stay at the YAML's values)."""
        label = self.spec.variant_labels[strategy].lower()
        if self.spec.grid_third_axis == GRID_AXIS_VOLATILITY_LOOKBACK:
            return [
                H3RunRequest(
                    f"grid-{label}-l{lookback}n{top_n}v{volatility_days}",
                    strategy,
                    1.0,
                    "plateau",
                    {
                        "signal": {"lookback_days": lookback},
                        "universe": {"top_n": top_n},
                        "volatility": {"lookback_days": volatility_days},
                    },
                )
                for lookback, top_n, volatility_days in self.pre.grid_points()
            ]
        buffered = strategy_is_buffered(strategy)
        out: list[H3RunRequest] = []
        for lookback, top_n, q_pct in self.pre.grid_points():
            entry = Decimal(q_pct) / Decimal(100)
            exit_q = min(2 * entry, HALF) if buffered else entry
            out.append(
                H3RunRequest(
                    f"grid-{label}-l{lookback}n{top_n}q{q_pct}",
                    strategy,
                    1.0,
                    "plateau",
                    {
                        "signal": {"lookback_days": lookback},
                        "universe": {"top_n": top_n},
                        "legs": {"entry_quantile": float(entry), "exit_quantile": float(exit_q)},
                    },
                )
            )
        return out

    def inverted_request(self, strategy: str) -> H3RunRequest:
        """T10: the same configuration under ``params.invert_direction`` (every portfolio strategy flips its weights,
        :class:`~cts.strategies.carry.PortfolioStrategyBase`; the strategy id gains ``+inverted``)."""
        label = self.spec.variant_labels[strategy].lower()
        return H3RunRequest(f"inv-{label}", strategy, 1.0, "inverted_signal", {"invert_direction": True})

    def strategy_config(self, req: H3RunRequest) -> StrategyConfig:
        return request_strategy_config(req)

    def adopt(self, label: str, trial_id: str) -> RunArtifacts:
        """Stand the plan's ``label`` on the completed, registered run ``trial_id`` (same strategy, costs, window, an
        admitted family, and the warm-up, risk and execution configuration and symbol set of this campaign)."""
        req = next((r for r in self.planned_requests() if r.label == label), None)
        if req is None:
            raise ExperimentError(f"{label!r} is not a label of the base plan")
        row = self.registry.get(trial_id)
        if row is None or row.status != "completed":
            raise ExperimentError(f"trial {trial_id!r} is not a completed registered trial")
        run = RunArtifacts.load(self.config.artifacts_dir / "runs" / trial_id, lazy=True)
        strategy = str(run.config.get("strategy", ""))
        cfg = self.config
        if strategy != req.strategy or run.cost_multiplier != req.cost_multiplier:
            raise ExperimentError(
                f"{trial_id!r} is {strategy} at {run.cost_multiplier:g}x, the plan's {label!r} is {req.strategy} at "
                f"{req.cost_multiplier:g}x"
            )
        same_family = row.hypothesis_id == cfg.hypothesis_id
        adoptable = same_family or family_of(row.hypothesis_id) in self.spec.adopt_from_families
        if (row.window_start_ms, row.window_end_ms) != (cfg.start_ms, cfg.end_ms) or not adoptable:
            raise ExperimentError(
                f"{trial_id!r} was made on another window or family than this campaign's (adoptable families: "
                f"{cfg.hypothesis_id!r}{''.join(f', {f!r}' for f in self.spec.adopt_from_families)})"
            )
        adoptable_baselines = self.spec.adoptable_baselines
        if not same_family and adoptable_baselines and req.strategy not in adoptable_baselines:
            raise ExperimentError(
                f"{req.strategy} is run at family {self.spec.family}'s own scale and cannot stand on {trial_id!r} of "
                f"another family (adoptable baselines: {list(adoptable_baselines)})"
            )
        if req.param_overrides:
            raise ExperimentError("only primary-configuration runs can be adopted")
        differ = self._adoption_mismatches(req, row, run)
        if differ:
            raise ExperimentError(
                f"{trial_id!r} was made under another configuration than this campaign's {label!r}: {'; '.join(differ)}"
            )
        self.runs[label] = run
        self.reused.append(trial_id)
        if not same_family:
            self.other_family_rows.add(trial_id)
        return run

    def _adoption_mismatches(self, req: H3RunRequest, row: TrialRecord, run: RunArtifacts) -> list[str]:
        """What :meth:`adopt` compares beyond the strategy, the costs, the window and the family: the warm-up, the risk
        and execution configuration hashes and the symbol set (the run's ``config.json`` and the row's notes), each
        against this campaign's. A row of the set harness (``notes.run_kind`` ``symbol_set``) records all of them, and
        one it lacks is a mismatch; a row that never recorded a field is compared on what it holds. The data manifest
        is not compared here: this campaign's is known only once a run has loaded its data."""
        cfg = self.config
        complete = row.notes.get("run_kind") == RUN_KIND
        execution = self.sim_config.with_cost_multiplier(Decimal(str(req.cost_multiplier))).config_hash
        out: list[str] = []
        for name, recorded, expected in (
            ("warmup_bars", row.warmup_bars, cfg.warmup_bars),
            ("risk_config_hash", row.risk_config_hash or None, self.risk_limits.config_hash),
            ("execution_config_hash", row.execution_config_hash or None, execution),
        ):
            if recorded is None:
                if complete:
                    out.append(f"{name} not recorded")
            elif recorded != expected:
                out.append(f"{name} {recorded!r}, this campaign's {expected!r}")
        symbols = sorted(set(cfg.symbols))
        listed = {"config.json": run.config.get("symbols"), "notes": row.notes.get("symbols")}
        if complete and all(v is None for v in listed.values()):
            out.append("symbols not recorded")
        for source, value in listed.items():
            if value is None:
                continue
            names = sorted({str(s) for s in value}) if isinstance(value, list) else []
            if names != symbols:
                differing = len(set(names) ^ set(symbols))
                out.append(f"symbols ({source}): {len(names)}, this campaign's {len(symbols)}, {differing} not in both")
        return out

    def _reuse_mismatches(self, req: H3RunRequest, row: TrialRecord) -> list[str]:
        """The fields in which the completed row registered under the planned id differs from the run the plan asks for
        (family, window, strategy, cost multiplier, configuration hash, and the warm-up when the row records one)."""
        cfg = self.config
        try:
            same_cost = Decimal(row.cost_multiplier) == Decimal(str(req.cost_multiplier))
        except (InvalidOperation, TypeError, ValueError):
            same_cost = False
        expected_hash = self.strategy_config(req).config_hash
        checks: tuple[tuple[str, object, object, bool], ...] = (
            ("hypothesis_id", row.hypothesis_id, cfg.hypothesis_id, row.hypothesis_id == cfg.hypothesis_id),
            (
                "window",
                (row.window_start_ms, row.window_end_ms),
                (cfg.start_ms, cfg.end_ms),
                (row.window_start_ms, row.window_end_ms) == (cfg.start_ms, cfg.end_ms),
            ),
            ("strategy", row.strategy, req.strategy, row.strategy == req.strategy),
            ("cost_multiplier", row.cost_multiplier, req.cost_multiplier, same_cost),
            ("config_hash", row.config_hash, expected_hash, row.config_hash == expected_hash),
            (
                "warmup_bars",
                row.warmup_bars,
                cfg.warmup_bars,
                row.warmup_bars is None or row.warmup_bars == cfg.warmup_bars,
            ),
        )
        return [
            f"{name} {recorded!r}, the plan's {expected!r}" for name, recorded, expected, same in checks if not same
        ]

    def _free_trial_id(self, req: H3RunRequest) -> tuple[str, RunArtifacts | None, str]:
        """``(trial id, reused artifacts or None, status)``: a completed trial is reused, a crashed one keeps its row
        and the retry gets a new id.

        A completed row is reused only for the run it recorded (:meth:`_reuse_mismatches`; another family's or window's
        run under the same id is refused), and a completed row whose run directory is not under ``artifacts_dir`` is
        refused rather than retried, which would spend a new counted trial on a run that exists. Rows with status
        ``failed`` or ``running`` get the ``-rN`` retry."""
        base = req.trial_id(self.config.trial_prefix)
        trial_id, attempt = base, 1
        while True:
            row = self.registry.get(trial_id)
            if row is None:
                return trial_id, None, "new" if attempt == 1 else "retry"
            run_dir = self.config.artifacts_dir / "runs" / trial_id
            if row.status == "completed":
                if not (run_dir / "metrics.json").is_file():
                    raise ExperimentError(
                        f"completed trial {trial_id} has no artifacts under {self.config.artifacts_dir / 'runs'}: pass "
                        "the --artifacts-dir it was written to"
                    )
                differ = self._reuse_mismatches(req, row)
                if differ:
                    raise ExperimentError(
                        f"completed trial {trial_id} is registered for another run than the plan's {req.label!r}: "
                        f"{'; '.join(differ)} (a completed trial is reused only for the run it recorded; give another "
                        "--trial-prefix)"
                    )
                return trial_id, RunArtifacts.load(run_dir, lazy=True), "reused"
            attempt += 1
            trial_id = f"{base}-r{attempt}"

    def plan(self) -> list[PlannedTrial]:
        """The dry run: every trial of the base plan with its id and status, then the conditional grid and inverted
        runs (spent only for a surviving variant)."""
        rows: list[PlannedTrial] = []
        for req in self.planned_requests():
            if req.label in self.runs:
                trial_id, status = self.runs[req.label].trial_id, "adopted"
            else:
                trial_id, _existing, status = self._free_trial_id(req)
            stage = "decision" if req.purpose == "research" else ("baseline" if req.purpose == "baseline" else "cost")
            rows.append(
                PlannedTrial(trial_id, req.strategy, req.cost_multiplier, req.purpose, _params_text(req), status, stage)
            )
        for strategy in self.spec.variants.values():
            for req in self.grid_requests(strategy):
                rows.append(
                    PlannedTrial(
                        req.trial_id(self.config.trial_prefix),
                        req.strategy,
                        1.0,
                        req.purpose,
                        _params_text(req),
                        "conditional",
                        "grid",
                    )
                )
            req = self.inverted_request(strategy)
            rows.append(
                PlannedTrial(
                    req.trial_id(self.config.trial_prefix),
                    req.strategy,
                    1.0,
                    req.purpose,
                    _params_text(req),
                    "conditional",
                    "inverted",
                )
            )
        return rows

    def budget_check(self, requests: Sequence[H3RunRequest]) -> int:
        """Refuse a plan that would push the family past its ceiling; the registry enforces it again per trial."""
        new = sum(1 for r in requests if r.label not in self.runs and self._free_trial_id(r)[1] is None)
        if self.reads_validation:
            count = self.registry.count(self.config.hypothesis_id)
            if count + new > self.pre.trial_ceiling:
                raise ExperimentError(
                    f"{count} validation-reading trials of {self.config.hypothesis_id} + {new} planned > ceiling "
                    f"{self.pre.trial_ceiling} ({self.spec.document_name} §9)"
                )
        return new

    # ---- running ----------------------------------------------------------------------------

    def run(self, req: H3RunRequest) -> RunArtifacts:
        if req.label in self.runs:  # adopted (or already run in this campaign)
            return self.runs[req.label]
        trial_id, existing, _status = self._free_trial_id(req)
        if existing is not None:
            self.reused.append(trial_id)
            self.runs[req.label] = existing
            return existing
        cfg = self.config
        spec = PortfolioRunSpec(
            strategy_config=self.strategy_config(req),
            risk_limits=self.risk_limits,
            sim_config=self.sim_config.with_cost_multiplier(Decimal(str(req.cost_multiplier))),
            symbols=cfg.symbols,
            interval=cfg.interval,
            start_ms=cfg.start_ms,
            end_ms=cfg.end_ms,
            split=cfg.split,
            warmup_bars=cfg.warmup_bars,
            purpose=req.purpose,
            hypothesis_id=cfg.hypothesis_id,
            trial_id=trial_id,
            registry=self.symbol_registry,
            universe_source=cfg.universe_source,
            screen_rule_id=cfg.screen_rule_id,
            forced_close_slippage_multiplier=cfg.forced_close_slippage_multiplier,
            min_notional_usd=dict(cfg.min_notional_usd),
            quantity_step=dict(cfg.quantity_step) if self.exchange_step_sizes else {},
            notes={"experiment_label": req.label, "exchange_step_sizes": self.exchange_step_sizes, **dict(req.notes)},
        )
        cfg.log(f"run {trial_id}: {spec.strategy_config.strategy_id} {req.cost_multiplier:g}x purpose={req.purpose}")
        # the harness registers the trial before the first bar and raises its own refusals (a draft or a decided
        # family on a validation-reading window, a withdrawn or closed family, the locked test split, the ceiling):
        # they propagate as they are
        if self.store is not None:
            bt, result = run_set_from_store(
                self.store,
                spec,
                artifacts_dir=cfg.artifacts_dir,
                hypothesis_path=cfg.hypothesis_path,
                registry=self.registry,
                data=self._data,
            )
            self._data = bt.data
        else:
            assert self._data is not None
            bt = PortfolioBacktest(
                spec,
                self._data,
                artifacts_dir=cfg.artifacts_dir,
                hypothesis_path=cfg.hypothesis_path,
                splits=self.splits,
                registry=self.registry,
            )
            result = bt.run()
        if result.status != "completed":
            raise ExperimentError(f"trial {trial_id} did not complete: {result.error}")
        run = RunArtifacts.load(bt.out_dir, lazy=True)
        self.executed.append(trial_id)
        self.runs[req.label] = run
        return run

    def analysis_settings(self) -> dict[str, object]:
        """The keyword arguments :meth:`analyze` passes to :func:`cts.analytics.h3.analyze_h3_run` for every run."""
        funding = self.pre.funding_regime or {}
        return {
            "registry": self.symbol_registry,
            "reference_symbol": self.pre.market_regime_symbol,
            "funding_trailing_days": int(str(funding.get("trailing_days", 365))),
            "funding_min_observations": int(str(funding.get("min_observations", 250))),
            "e9_share_level": self.kill_levels.get("e9_forced_closed_share_of_net_max"),
            "reps": self.config.reps,
            "seed": self.config.seed,
            "t9_block_length": int(str(self.pre.t9.get("block_length", 16))),
        }

    def analyze(self, label: str) -> H3RunAnalysis:
        """The H3 analysis of a run, made once; its artifacts are read for it and released afterwards (E-50)."""
        if label not in self.analyses:
            run = self.runs[label]
            h = analyze_h3_run(run, **self.analysis_settings())  # type: ignore[arg-type]
            self.analyses[label] = h
            metrics = {**dict(run.metrics), **h.analysis.metrics.to_dict()}
            if self._writes_statistics(run.trial_id, metrics):
                self.registry.update_metrics(run.trial_id, metrics)  # the statistics join the registry row (rule R2)
            run.release()
        return self.analyses[label]

    def _writes_statistics(self, trial_id: str, metrics: Mapping[str, object]) -> bool:
        """Whether :meth:`analyze` writes the statistics to the row: not for an adopted row of another family, nor for
        a row the bootstrap restores from a committed file (``config/registered_trials_*.json``,
        ``config/historical_trials.json``) — it refuses a row whose content differs from its file, and the write moves
        ``updated_utc`` — nor when the row already holds exactly these metrics (a resumed campaign), where the write
        would change ``updated_utc`` alone. Every other row of the campaign's family gets them (rule R2)."""
        if trial_id in self.other_family_rows:
            return False
        if self._committed_ids is None:
            self._committed_ids = committed_trial_ids()
        if trial_id in self._committed_ids:
            return False
        row = self.registry.get(trial_id)
        # the text update_metrics stores (cts/validation/registry.py)
        text = json.dumps(metrics, sort_keys=True, default=str, allow_nan=False)
        return row is None or row.metrics_json != text

    def release_runs(self) -> None:
        """Drop every run's loaded collections (the summaries in ``analyses`` stay)."""
        for run in self.runs.values():
            run.release()

    # ---- execution (§9's order) -------------------------------------------------------------

    def execute(self) -> None:
        cfg = self.config
        # a validation-reading window's guards, before anything is spent: the development settings, the document's
        # bootstrap, the labels §8.1 baselines_adopted says read nothing new
        self.check_validation_window_settings()
        refusal = self.adoption_refusal()
        if refusal is not None:
            raise ExperimentError(refusal)
        base_plan = self.planned_requests()
        new = self.budget_check(base_plan)
        cfg.log(
            f"{len(base_plan)} base runs planned, {new} new trials; window {self.window_utc()} "
            f"reads_validation={self.reads_validation} document_draft={self.document_is_draft} "
            f"exchange_step_sizes={self.exchange_step_sizes}; registry count_all "
            f"{self.registry.count_all()} (rule R1), {cfg.hypothesis_id} {self.registry.count(cfg.hypothesis_id)}"
        )
        variants = self.spec.variants
        decision = {label: req for label, req in zip(variants, base_plan[: len(variants)], strict=False)}
        for req in decision.values():
            self.run(req)
        # E0 on the decision runs: the tie-out of the decomposition (raises on a mismatch) and the funding identity
        early: dict[str, list[ExperimentResult]] = {}
        survivors: list[str] = []
        for label, strategy in variants.items():
            h = self.analyze(f"{label}-1x")
            e0_identity = self._e0_funding_identity(strategy, h)
            self.results.append(e0_identity)
            if e0_identity.killed:  # §8: E0 must pass before anything else is believed, as the hand check below
                raise ExperimentError(
                    f"E0 failed on the decision run {h.trial_id}: " + "; ".join(e0_identity.kill_reasons)
                )
            r2 = e2_costs_h3(strategy, h, self.kill_levels)
            r1 = e1_activity_h3(strategy, h, self.thresholds)
            r3 = self._e3(strategy, h)
            r8 = e8_concentration(strategy, h, self.kill_levels)
            r9 = e9_delisting(strategy, h, self.kill_levels)
            early[label] = [r2, r1, r3, r8, r9]
            self.results.extend(early[label])
            if all(r.passed for r in early[label]):
                survivors.append(label)
            h.run.release()  # E0's funding events and E1's fill count re-read what analyze() had released
        if not survivors:
            if not cfg.spend_after_early_kill:
                cfg.log("no variant survived E2, E1, E3, E8, E9: the baselines and the cost re-runs are not spent")
                for label, strategy in variants.items():
                    self._gate_inputs_without_baselines(label, strategy, early[label])
                self.release_runs()
                return
            if self.reads_validation:
                raise ExperimentError(
                    "spend_after_early_kill is a development setting for train-only windows: §9's order is binding "
                    "on a window that reads the validation split"
                )
            cfg.log("no variant survived the early kills; spend_after_early_kill: the remaining stages run anyway")
        for req in base_plan[len(variants) :]:
            self.run(req)
        hand = self.runs[f"base-{self.spec.e0_hand_check_baseline}-1x"]
        btc_rows = [r for r in hand.per_bar if r.symbol == self.pre.market_regime_symbol]
        e0 = e0_sanity(hand, btc_rows[-1].close_usd if btc_rows else math.nan)
        del btc_rows
        hand.release()
        self.results.append(e0)
        if e0.killed:
            raise ExperimentError("E0 failed on the buy-and-hold baseline: " + "; ".join(e0.kill_reasons))
        for req in base_plan:
            self.analyze(req.label)
        baselines = {b: self.analyze(f"base-{b}-1x").analysis for b in self.spec.baselines}
        for label, strategy in variants.items():
            h = self.analyze(f"{label}-1x")
            a = h.analysis
            r4, diff = e4_baselines(strategy, a, baselines, self.thresholds, reps=cfg.reps, seed=cfg.seed)
            diagnostic = self._diagnostic_ci(a, baselines)
            r5 = e5_regimes_h3(strategy, h, self.thresholds, self.kill_levels)
            self.results.extend([r4, r5])
            survived = label in survivors and r4.passed and r5.passed
            points: dict[float, CostPoint] = {}
            for m in (0.5, 1.0, 2.0, 3.0):
                ca = self.analyze(f"{label}-{m:g}x").analysis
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
            grid_analyses: dict[tuple[int, int, int], RunAnalysis] = {}
            do_grid = cfg.run_grid == "always" or (cfg.run_grid == "auto" and survived)
            if do_grid:
                reqs = self.grid_requests(strategy)
                self.budget_check(reqs)
                for req in reqs:
                    self.run(req)
                    p = req.param_overrides
                    signal, universe = p["signal"], p["universe"]
                    assert isinstance(signal, Mapping) and isinstance(universe, Mapping)
                    key = (
                        int(str(signal["lookback_days"])),
                        int(str(universe["top_n"])),
                        self._grid_third_coordinate(p),
                    )
                    grid_analyses[key] = self.analyze(req.label).analysis
                r6, plat = e6_plateau(strategy, grid_analyses, self.thresholds, self.kill_levels)
            else:
                plat = PlateauResult(None, None, {}, None, ())
                r6 = ExperimentResult(
                    "E6",
                    f"Parameter fragility ({len(self.pre.grid_points())}-point grid)",
                    strategy,
                    "skipped",
                    f"plateau score < {self.kill_levels['e6_plateau_score_min']:g} or any cliff > 30 %",
                    {"reason": "grid disabled" if cfg.run_grid == "never" else "E1–E5, E8, E9 did not all pass"},
                )
            self.results.append(r6)
            inverted: RunAnalysis | None = None
            do_inv = cfg.run_inverted == "always" or (cfg.run_inverted == "auto" and survived and r6.passed)
            if do_inv:
                req = self.inverted_request(strategy)
                self.budget_check([req])
                self.run(req)
                inverted = self.analyze(req.label).analysis
            r7, dsr, inverted_lower, deflation = e7_significance(
                strategy,
                a,
                registry=self.registry,
                hypothesis_id=cfg.hypothesis_id,
                thresholds=self.thresholds,
                inverted=inverted,
                decision_window_utc=self.decision_window_utc(),
            )
            self.results.append(r7)
            all_results = [*early[label], r4, r5, r6, r7]
            self.gate_inputs[strategy] = GateInputs(
                variant=strategy,
                trial_id=a.trial_id,
                sharpe=a.metrics.sharpe_naive,
                sharpe_ci_lower=a.sharpe_ci.lower if a.sharpe_ci else math.nan,
                sharpe_ci_upper=a.sharpe_ci.upper if a.sharpe_ci else math.nan,
                closed_trades=h.closed_symbol_trades,
                actual_hours=a.metrics.hours,
                trial_count=deflation.n_trials,
                sharpe_by_multiplier={m: p.sharpe for m, p in points.items()},
                baseline_sharpes={k: b.metrics.sharpe_naive for k, b in baselines.items()},
                dsr_p_value=None if dsr is None else dsr.p_value,
                sharpe_diff_vs_donchian_ci=None if diff is None else (diff.lower, diff.upper),
                plateau_score=plat.score,
                plateau_max_cliff_drop=plat.max_adjacent_drop,
                regime_sharpes=self._market_sharpes(h),
                max_drawdown_p95_fraction=None if h.t9 is None else h.t9.usd_additive_p95,
                inverted_ci_lower=inverted_lower,
                min_backtest_length_hours=float(str(r7.values.get("min_backtest_length_hours")))
                if "min_backtest_length_hours" in r7.values
                else None,
                full_book_decision_days=h.full_book.full_book_days,
                funding_regime_sharpes=self._funding_sharpes(h),
                max_drawdown_p95_fraction_returns=None if h.t9 is None else h.t9.returns_compounded_p95,
                diagnostic_sharpe_diff_cis=diagnostic,
                kills=kills_for_gate(all_results),
                notes={
                    **self._notes(label, strategy, h, all_results),
                    "cost": cost.to_dict(),
                    "n_trials_scope": deflation.n_trials_scope,
                    "family_count": deflation.family_count,
                    "variance_scope": deflation.variance_scope,
                    "variance_trial_ids": list(deflation.variance_trial_ids),
                    "decision_window_utc": dict(deflation.decision_window_utc),
                },
            )
        self.release_runs()

    def _gate_inputs_without_baselines(self, label: str, strategy: str, early: list[ExperimentResult]) -> None:
        """A variant killed before the baselines were spent: the gate inputs carry what exists and the kills."""
        h = self.analyze(f"{label}-1x")
        a = h.analysis
        self.gate_inputs[strategy] = GateInputs(
            variant=strategy,
            trial_id=a.trial_id,
            sharpe=a.metrics.sharpe_naive,
            sharpe_ci_lower=a.sharpe_ci.lower if a.sharpe_ci else math.nan,
            sharpe_ci_upper=a.sharpe_ci.upper if a.sharpe_ci else math.nan,
            closed_trades=h.closed_symbol_trades,
            actual_hours=a.metrics.hours,
            trial_count=self.registry.count_all(),
            sharpe_by_multiplier={1.0: a.metrics.sharpe_naive},
            baseline_sharpes={},
            regime_sharpes=self._market_sharpes(h),
            max_drawdown_p95_fraction=None if h.t9 is None else h.t9.usd_additive_p95,
            full_book_decision_days=h.full_book.full_book_days,
            funding_regime_sharpes=self._funding_sharpes(h),
            max_drawdown_p95_fraction_returns=None if h.t9 is None else h.t9.returns_compounded_p95,
            kills=kills_for_gate(early),
            notes={
                **self._notes(label, strategy, h, early),
                "n_trials_scope": "validation_reading_trials_all_families",
                "variance_scope": "not_evaluated_killed_before_the_baselines",
            },
        )

    def _grid_third_coordinate(self, overrides: Mapping[str, object]) -> int:
        """The third coordinate of a grid point from a request of :meth:`grid_requests` (the family's third axis)."""
        if self.spec.grid_third_axis == GRID_AXIS_VOLATILITY_LOOKBACK:
            volatility = overrides["volatility"]
            assert isinstance(volatility, Mapping)
            return int(str(volatility["lookback_days"]))
        legs = overrides["legs"]
        assert isinstance(legs, Mapping)
        return int(round(float(str(legs["entry_quantile"])) * 100))

    def _e3(self, strategy: str, h: H3RunAnalysis) -> ExperimentResult:
        """E3 as the family reads it: H3's restatement, or H1's reading for a family that does not collect carry."""
        if self.spec.e3_reading == E3_READING_H3_RESTATED:
            return e3_funding_h3(strategy, h, self.kill_levels)
        return e3_funding_h1_reading(strategy, h, self.kill_levels)

    def _notes(
        self, label: str, strategy: str, h: H3RunAnalysis, results: Sequence[ExperimentResult]
    ) -> dict[str, object]:
        """The registered diagnostics of §8 the gate report carries over."""
        d, c, s = h.decomposition, h.concentration, h.delisting
        return {
            "variant_label": self.spec.variant_labels[strategy],
            "hypothesis_id": self.config.hypothesis_id,
            "window_utc": self.window_utc(),
            "reads_validation": self.reads_validation,
            "document_is_draft": self.document_is_draft,
            "exchange_step_sizes": self.exchange_step_sizes,
            "first_kill": next((r.id for r in results if r.killed), None),
            "survived_early_kills": all(r.passed for r in results if r.id in ("E1", "E2", "E3", "E8", "E9")),
            "diagnostic_labels": list(h.labels),
            "decomposition": {
                "long": d.long.to_dict(),
                "short": d.short.to_dict(),
                "net_usd": d.net_usd,
                "funding_share_of_net": d.funding_share_of_net,
                "net_funding_received_usd": d.net_funding_received_usd,
                "e3_consumption": d.e3_consumption if math.isfinite(d.e3_consumption) else "inf",
                "ties_to_the_cent": d.ties_to_the_cent,
            },
            "concentration": {
                "top3_symbols": list(c.top3_symbols),
                "top3_share_of_net": c.top3_share_of_net,
                "net_without_top3_usd": c.net_without_top3_usd,
                "effective_names": c.effective_names,
                "one_sided": [o.to_dict() for o in c.one_sided],
            },
            "delisting": {
                "forced_closed_symbols": list(s.forced_closed_symbols),
                "contribution_usd": s.contribution_usd,
                "share_of_abs_net": s.share_of_abs_net,
                "net_without_usd": s.net_without_usd,
                "renames_in_run": [list(x) for x in s.renames_in_run],
            },
            "expectancy_ratio_of_sums": h.expectancy_ratio_of_sums,
            "expectancy_mean_of_ratios": h.analysis.metrics.trades.expectancy_fraction_of_notional,
            "full_book": h.full_book.to_dict(),
            "funding_regime_counts": h.funding_regime.counts(),
            "calendar_years": h.calendar.to_dict(),
            "t9": None if h.t9 is None else h.t9.to_dict(),
            "beta": h.beta.to_dict(),
            "envelope": dict(h.envelope),
            "halts": h.run.metrics.get("halts"),
            "resumes": h.run.metrics.get("resumes"),
            "stopped": h.run.metrics.get("stopped"),
        }

    @staticmethod
    def _market_sharpes(h: H3RunAnalysis) -> dict[str, float] | None:
        slices = regime_slices(h.analysis.strata["regime"])
        return dict(slices.sharpe_by_regime) if slices.evaluable else None

    @staticmethod
    def _funding_sharpes(h: H3RunAnalysis) -> dict[str, float] | None:
        out = {s.key: s.sharpe for s in h.funding_strata.strata if s.key != UNKNOWN}
        return out or None

    def _diagnostic_ci(self, a: RunAnalysis, baselines: Mapping[str, RunAnalysis]) -> dict[str, tuple[float, float]]:
        name = self.spec.diagnostic_ci_baseline
        other = baselines.get(name)
        if other is None or a.returns.size != other.returns.size or a.returns.size < 10:
            return {}
        require_same_closes(a, other)
        ci = sharpe_difference_ci(a.returns, other.returns, reps=self.config.reps, seed=self.config.seed)
        return {name: (ci.lower, ci.upper)}

    def _e0_funding_identity(self, strategy: str, h: H3RunAnalysis) -> ExperimentResult:
        """E0 (b)–(c): the decomposition ties to the cent (it raised otherwise) and every settlement's payment equals
        position × mark × rate; the three symbols of §8 are named with their settlement counts."""
        run = h.run
        mismatches = [
            f.settlement_ms
            for f in run.funding
            if abs(f.payment_usd - round(f.position_quantity * f.price * f.rate, 8)) > 1e-6
        ]
        in_position: dict[str, int] = {}
        for f in run.funding:
            if f.position_quantity != 0.0:
                in_position[f.symbol] = in_position.get(f.symbol, 0) + 1
        alts = {s: n for s, n in in_position.items() if s not in E0_FUNDING_SYMBOLS}
        most = max(alts, key=lambda s: (alts[s], s)) if alts else None
        named = {s: in_position.get(s, 0) for s in E0_FUNDING_SYMBOLS}
        if most is not None:
            named[most] = alts[most]
        reasons = [f"{len(mismatches)} settlements differ from position × mark × rate"] if mismatches else []
        return ExperimentResult(
            id="E0",
            title="Harness sanity on the decision run (decomposition tie-out, funding identity)",
            variant=strategy,
            status="kill" if reasons else "pass",
            kill_criterion=(
                "the reconstruction does not tie to metrics.json to the cent, or a payment ≠ position × mark × rate"
            ),
            values={
                "tie_outs": [t.to_dict() for t in h.decomposition.tie_outs],
                "settlements_checked": len(run.funding),
                "funding_identity_mismatches": len(mismatches),
                "symbols_named": named,
                "hand_recomputation": (
                    "two settlements per named symbol from the raw funding file: the operator's step (§8 E0 (b))"
                ),
            },
            kill_reasons=reasons,
            trial_ids=[h.trial_id],
        )

    # ---- outputs ------------------------------------------------------------------------------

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
        for strategy, gi in self.gate_inputs.items():
            path = out_dir / f"gate_inputs_{strategy}.json"
            path.write_text(
                json.dumps(_jsonable(gi.to_dict()), indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
            )
            written[f"gate_inputs_{strategy}"] = path
        prefix = self.spec.analysis_file_prefix
        for label, h in sorted(self.analyses.items()):
            path = out_dir / f"{prefix}_{label}.json"
            path.write_text(
                json.dumps(_jsonable(h.to_dict()), indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
            )
            written[f"{prefix}_{label}"] = path
        runs_path = out_dir / "runs.json"
        runs_path.write_text(
            json.dumps(
                {
                    label: {
                        "trial_id": run.trial_id,
                        "strategy_id": run.strategy_id,
                        "cost_multiplier": run.cost_multiplier,
                        "reused": run.trial_id in self.reused,
                        "metrics": self.analyses[label].analysis.metrics.to_dict() if label in self.analyses else None,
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
        written["registry_export"] = self.registry.export_json(out_dir / "registry_export.json")
        return written

    def summary_markdown(self) -> str:
        cfg = self.config
        lines = [
            f"# {self.spec.family} campaign ({self.spec.document_name} §9) — summary",
            "",
            f"Family `{cfg.hypothesis_id}` on {len(cfg.symbols)} symbols, window {self.window_utc()['start']} → "
            f"{self.window_utc()['end']} (split `{cfg.split}`, reads_validation={self.reads_validation}, document "
            f"draft={self.document_is_draft}, exchange step sizes {'on' if self.exchange_step_sizes else 'off'}), "
            f"warm-up {cfg.warmup_bars} bars, costs at 1× unless stated; bootstrap {cfg.reps} replications, seed "
            f"{cfg.seed}.",
            f"Registry: count_all {self.registry.count_all()} validation-reading trials of every family (rule R1); "
            f"{cfg.hypothesis_id}: {self.registry.count(cfg.hypothesis_id)} validation-reading, "
            f"{len(self.executed)} executed in this campaign, {len(self.reused)} reused.",
            "",
            "## Decision per variant",
            "",
            "| variant | first kill | E0 | E1 | E2 | E3 | E4 | E5 | E6 | E7 | E8 | E9 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for strategy, short in self.spec.variant_labels.items():
            rs = {r.id: r for r in self.results if r.variant == strategy}
            first = next((r.id for r in sorted(rs.values(), key=lambda r: r.id) if r.killed), "—")
            cells = " | ".join(
                _cell(rs.get(eid)) for eid in ("E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9")
            )
            lines.append(f"| {short} `{strategy}` | {first} | {cells} |")
        if self.spec.summary_notes:
            lines += ["", *self.spec.summary_notes]
        lines += [
            "",
            "## Headline metrics of the 1× runs",
            "",
            "| run | trial | Sharpe | gross | net return | max DD | closed symbol-trades | full-book days | "
            "funding share of net | labels |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for label in sorted(self.analyses):
            if not label.endswith("-1x"):
                continue
            h = self.analyses[label]
            m = h.analysis.metrics
            lines.append(
                f"| {label} | `{h.trial_id}` | {m.sharpe_naive:.3f} | {m.gross_sharpe_naive:.3f} | "
                f"{m.net_return:.2%} | {m.max_drawdown_fraction:.2%} | {h.closed_symbol_trades} | "
                f"{h.full_book.full_book_days} | {_num(h.decomposition.funding_share_of_net)} | "
                f"{', '.join(h.labels) or '—'} |"
            )
        lines += ["", "## Experiments", ""]
        for r in self.results:
            tag = f" ({self.spec.variant_labels.get(r.variant or '', r.variant)})" if r.variant else ""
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
            lines.append(f"Trials: {', '.join(f'`{t}`' for t in r.trial_ids)}")
            lines.append("")
        return "\n".join(lines)


def _params_text(req: H3RunRequest) -> str:
    return json.dumps(_jsonable(dict(req.param_overrides)), sort_keys=True) if req.param_overrides else "primary"


def _cell(r: ExperimentResult | None) -> str:
    if r is None:
        return "–"
    return {"pass": "pass", "kill": "**KILL**", "not_evaluable": "n/e", "skipped": "skipped"}[r.status]


__all__ = [
    "COST_RERUNS",
    "DEFAULT_TRIAL_PREFIX",
    "DIAGNOSTIC_CI_BASELINE",
    "E0_HAND_CHECK_BASELINE",
    "E3_READING_H1",
    "E3_READING_H3_RESTATED",
    "FAMILY_SPECS",
    "GRID_AXIS_LEG_QUANTILE",
    "GRID_AXIS_VOLATILITY_LOOKBACK",
    "H3A",
    "H3B",
    "H3_BASELINES",
    "H3_SPEC",
    "H3_VARIANTS",
    "H3_VARIANT_LABEL",
    "H4A",
    "H4B",
    "H4_BASELINES",
    "H4_SPEC",
    "H4_VARIANTS",
    "H4_VARIANT_LABEL",
    "H5A",
    "H5B",
    "H5_BASELINES",
    "H5_DIAGNOSTIC_CI_BASELINE",
    "H5_SPEC",
    "H5_VARIANTS",
    "H5_VARIANT_LABEL",
    "FamilySpec",
    "H3Campaign",
    "H3CampaignConfig",
    "H3RunRequest",
    "PlannedTrial",
    "exchange_step_sizes_default",
    "family_spec_for",
    "request_strategy_config",
]
