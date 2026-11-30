"""Family H7's runner spec, for the development grid only (task E-76; docs/decisions/h7_proposal.md §4, §5.1 item 2).

The owner chose on 2026-11-25 to run E6 **before the freeze**, on a development window of the train split,
2020-08-01 → 2024-01-31 (``h7_proposal.md`` §4, "Fragility, before the freeze"): train-only, under the id ``H7-dev``,
not counted by rule R1, a kill only. :data:`H7_DEV_SPEC` is that grid: the fifteen points of
``docs/decisions/h6_proposal.md`` §3.2, ``volatility.lookback_days`` {15, 21, 30, 42, 60} × ``universe.top_n``
{24, 30, 36}, on H7a ``lowvol_beta_balanced``, with the primary (30, 30) at the centre. Each point is a
:class:`~cts.research.campaign_h3.H3RunRequest` (purpose ``plateau``, labels ``grid-h7a-l<lookback>n<top_n>``) whose
configuration is built as the campaign runner builds a grid point's
(:func:`~cts.research.campaign_h3.request_strategy_config`), so the centre's configuration hash is the committed YAML's.
:meth:`DevGridSpec.check_window` refuses, before anything is spent, a window that is not wholly inside the train split.

**The runner (task E-78; ``docs/HYPOTHESIS_H7.md`` §2, §9, §13).** :func:`read_dev_grid_document` reads what the
family's draft fixes for the grid (§8.1 ``grid`` and ``h7.development_grid``: the window, the axes, the warm-up, the
trial prefix, the configuration files, and E6's levels through the gate's never-looser check) and refuses a document
whose grid is not the spec's; :func:`plan_dev_grid` is the dry run (the trial ids, the window, each point's warm-up
need, the train-only check, the registry path) and reads no market data; :class:`DevGridRunner` runs each point through
:func:`~cts.backtest.portfolio.run_set_from_store`, which registers it under ``H7-dev`` before its first bar, and
evaluates E6 on the fifteen Sharpes with :func:`~cts.research.experiments.e6_plateau`. A completed point is reused on a
second run, and a point whose run did not complete keeps its row and is retried under ``-r2``, as the campaign runner
does. The script is ``scripts/experiments/run_h7_dev_grid.py``; E-78 ran it on synthetic stores only.

**Fixed, not moved by the grid** (``h6_proposal.md`` §3.2): the leg quantile 20 %, the basket estimator's 30 days, and
β's 30 returns and 20 pairs (``config/strategies/lowvol_beta_balanced.yaml``). The quantile is the grid key's third
coordinate, a single value, so that :func:`cts.research.experiments.plateau`, whose neighbours step along three axes,
reads the two-axis grid unchanged (a single value has no neighbour). The legs follow
:func:`cts.strategies.carry.leg_size`, which truncates: 4 + 4 names at ``top_n`` 24, 6 + 6 at 30 and 7 + 7 at 36 when
every universe name has a signal.

**What this is not.** It is not a :class:`~cts.research.campaign_h3.FamilySpec` and is not in ``FAMILY_SPECS``: that
runner plans §9's campaign on the validation split (decision runs, baselines, cost re-runs, the inverted run, the
gate), and family H7 decides on forward readings. The forward readings, R12, R24 and R36, the thresholds and E6's kill
levels, the count and the baselines' roles are the document's (``docs/HYPOTHESIS_H7.md`` §8), a draft since E-78. The
runner names no family guard (``tests/test_decided_families.py`` pins who does): it reads the document's status as text,
and the harness asks the guards before it registers a point.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.run_analysis import RunAnalysis, analyze_run
from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import PortfolioRunSpec, run_set_from_store
from cts.backtest.splits import (
    STATUS_CLOSED,
    STATUS_MISSING,
    STATUS_WITHDRAWN,
    Splits,
    document_status,
)
from cts.config.loader import RiskLimits, StrategyConfig
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, format_utc, parse_utc
from cts.data.loader import SilverStore
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import H3RunRequest, request_strategy_config
from cts.research.e71_launcher import main_worktree
from cts.research.experiments import ExperimentError, ExperimentResult, PlateauResult, _jsonable, e6_plateau
from cts.validation.gate import Thresholds, load_thresholds
from cts.validation.hypothesis_doc import Preregistered, load_preregistered
from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRecord, TrialRegistry

#: H7a, the primary and the only configuration taken forward (h7_proposal.md §4), and its twin for T6
H7A: Final[str] = "lowvol_beta_balanced"
H7_TWIN: Final[str] = "naive_lowvol"
#: h6_proposal.md §3.2's grid row, which h7_proposal.md §4 keeps
H7_GRID_LOOKBACK_DAYS: Final[tuple[int, ...]] = (15, 21, 30, 42, 60)
H7_GRID_TOP_N: Final[tuple[int, ...]] = (24, 30, 36)
H7_PRIMARY: Final[tuple[int, int]] = (30, 30)
#: the leg quantile in percent, fixed (the third coordinate of every grid key)
H7_LEG_QUANTILE_PCT: Final[int] = 20
#: h7_proposal.md §4: the development window of the train split, 3.5 years, ending at the train split's last millisecond
H7_DEVELOPMENT_WINDOW_UTC: Final[tuple[str, str]] = ("2020-08-01T00:00:00.000Z", "2024-01-31T23:59:59.999Z")


@dataclass(frozen=True, slots=True)
class DevGridSpec:
    """A family's development grid: train-only, under its ``-dev`` id, on one strategy, centred on the primary."""

    family: str
    hypothesis_id: str
    strategy: str
    #: the document's label of the strategy (``H7a``); the request labels use it in lower case
    variant_label: str
    lookback_days: tuple[int, ...]
    top_n: tuple[int, ...]
    primary: tuple[int, int]
    quantile_pct: int
    development_window_utc: tuple[str, str]
    #: the trial ids are ``<prefix>-<label>``
    trial_prefix: str

    def __post_init__(self) -> None:
        if self.hypothesis_id != f"{self.family}-dev":
            raise ExperimentError(f"a development grid runs under {self.family}-dev, not {self.hypothesis_id!r}")
        for name, axis, value in (
            ("lookback_days", self.lookback_days, self.primary[0]),
            ("top_n", self.top_n, self.primary[1]),
        ):
            if list(axis) != sorted(set(axis)):
                raise ExperimentError(f"the {name} axis must be strictly increasing: {axis}")
            if len(axis) % 2 == 0 or axis[len(axis) // 2] != value:
                raise ExperimentError(f"the primary's {name} {value} is not the centre of the axis {axis}")
        start, end = (parse_utc(t) for t in self.development_window_utc)
        if end <= start:
            raise ExperimentError("the development window must end after it starts")

    @property
    def centre(self) -> tuple[int, int, int]:
        """The primary's grid key: ``(lookback_days, top_n, quantile_pct)``."""
        return (*self.primary, self.quantile_pct)

    def points(self) -> tuple[tuple[int, int, int], ...]:
        """Every grid key, lookback outer and ``top_n`` inner (the order of a document's §8.1 grid)."""
        return tuple((lookback, top_n, self.quantile_pct) for lookback in self.lookback_days for top_n in self.top_n)

    def request(self, point: tuple[int, int, int]) -> H3RunRequest:
        """The run of one grid key: the strategy at 1× costs with the signal's lookback and the universe size moved."""
        lookback, top_n, quantile_pct = point
        if lookback not in self.lookback_days or top_n not in self.top_n or quantile_pct != self.quantile_pct:
            raise ExperimentError(f"{point} is not a point of the {self.family} development grid")
        return H3RunRequest(
            f"grid-{self.variant_label.lower()}-l{lookback}n{top_n}",
            self.strategy,
            1.0,
            "plateau",
            {"volatility": {"lookback_days": lookback}, "universe": {"top_n": top_n}},
        )

    def requests(self) -> list[H3RunRequest]:
        """The runs of :meth:`points`, in their order."""
        return [self.request(point) for point in self.points()]

    def strategy_config(self, req: H3RunRequest) -> StrategyConfig:
        """The configuration of a request, built as the campaign runner builds a grid point's."""
        return request_strategy_config(req)

    def trial_id(self, req: H3RunRequest) -> str:
        return req.trial_id(self.trial_prefix)

    def development_window_ms(self) -> tuple[int, int]:
        start, end = self.development_window_utc
        return parse_utc(start), parse_utc(end)

    def check_window(self, splits: Splits, start_ms: int, end_ms: int) -> None:
        """Refuse a window that is empty or not wholly inside the train split: the grid is train-only."""
        if end_ms <= start_ms:
            raise ExperimentError("the window must end after it starts")
        overlapping = splits.overlapping(start_ms, end_ms)
        if overlapping != ("train",):
            raise ExperimentError(
                f"the {self.family} development grid runs under {self.hypothesis_id} on the train split only; "
                f"the window touches {', '.join(overlapping) or 'no split'}"
            )
        # E-78: overlapping() asks for an intersection, so a window that begins before the train split's start (in no
        # split) touched the train split alone and was admitted; "wholly inside" is containment
        if start_ms < splits.train.start_ms:
            raise ExperimentError(
                f"the {self.family} development grid runs under {self.hypothesis_id} on the train split only; "
                f"{format_utc(start_ms)} is before its start {splits.train.start_utc}"
            )


H7_DEV_SPEC: Final[DevGridSpec] = DevGridSpec(
    family="H7",
    hypothesis_id="H7-dev",
    strategy=H7A,
    variant_label="H7a",
    lookback_days=H7_GRID_LOOKBACK_DAYS,
    top_n=H7_GRID_TOP_N,
    primary=H7_PRIMARY,
    quantile_pct=H7_LEG_QUANTILE_PCT,
    development_window_utc=H7_DEVELOPMENT_WINDOW_UTC,
    trial_prefix="h7dev",
)


# --------------------------------------------------------------------------------------
# the runner (task E-78; docs/HYPOTHESIS_H7.md §2, §9, §13)
# --------------------------------------------------------------------------------------

#: the family block's key that fixes the development grid (docs/HYPOTHESIS_H7.md §8.1 ``h7.development_grid``)
DEV_GRID_BLOCK: Final[str] = "development_grid"
#: the grid's interval and its bars per day (the warm-up is counted in hourly bars, as every portfolio run's is)
DEV_GRID_INTERVAL: Final[str] = "1h"
BARS_PER_DAY: Final[int] = MS_PER_DAY // MS_PER_HOUR
#: where the runner writes E6 and the runs, under the artifacts directory
DEV_GRID_OUTPUT_DIR: Final[str] = "experiments_h7_dev"


def _params_int(params: Mapping[str, object], *path: str) -> int:
    value: object = params
    for key in path:
        if not isinstance(value, Mapping) or key not in value:
            raise ExperimentError(f"the configuration has no {'.'.join(path)}")
        value = value[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ExperimentError(f"the configuration's {'.'.join(path)} must be an integer, got {value!r}")
    return value


def warmup_need_bars(config: StrategyConfig) -> int:
    """The hourly bars before a window's first decision that a warm book needs (``docs/HYPOTHESIS_H5.md`` §6).

    The harness holds no bar before the warm-up's start, so the universe's history rule gives the first universe
    ``min_history_days`` days in, σ̂ needs ``lookback + 1`` closes and β ``beta.lookback_days + 1``; the basket
    estimator then needs ``vol_target.lookback_days`` returns between decisions on top of it: ``(max(60, lookback + 1,
    31) + 31) × 24`` = 2,184 bars up to lookback 59 and 2,208 at 60 for H7a.
    """
    params = config.params
    beta = params.get("beta")
    first_day = max(
        _params_int(params, "universe", "min_history_days"),
        _params_int(params, "volatility", "lookback_days") + 1,
        _params_int(params, "beta", "lookback_days") + 1 if isinstance(beta, Mapping) else 0,
    )
    return (first_day + _params_int(params, "sizing", "vol_target", "lookback_days") + 1) * BARS_PER_DAY


@dataclass(frozen=True, slots=True)
class DevGridDocument:
    """What the family's document fixes for its development grid, read and checked against the spec."""

    path: Path
    pre: Preregistered
    #: the thresholds and kill levels, read through the gate's never-looser check (E6's levels come from here)
    thresholds: Thresholds
    window_ms: tuple[int, int]
    warmup_bars: int
    risk_path: Path
    execution_path: Path


def _block_text(block: Mapping[str, object], key: str) -> str:
    value = block.get(key)
    if not isinstance(value, str) or not value:
        raise ExperimentError(f"§8.1 {DEV_GRID_BLOCK}.{key} must be a non-empty string, got {value!r}")
    return value


def read_dev_grid_document(spec: DevGridSpec, path: Path, *, root: Path) -> DevGridDocument:
    """The document's development grid, refused unless it is the spec's: the family, the axes (§8.1 ``grid``), the id,
    the strategy, the window, the primary, the trial prefix and 1× costs; then its warm-up, its configuration files
    (relative to ``root``) and its thresholds, which :func:`~cts.validation.gate.load_thresholds` refuses if looser
    than H1's. A missing, withdrawn or closed document is refused here, as the text says it; the harness asks the family
    guards again before each point is registered."""
    status = document_status(path)
    if status in (STATUS_MISSING, STATUS_WITHDRAWN, STATUS_CLOSED):
        raise ExperimentError(f"{path} is {status}: the {spec.family} development grid runs under no such document")
    pre = load_preregistered(path)
    if pre.hypothesis_family != spec.family:
        raise ExperimentError(f"{path} governs family {pre.hypothesis_family}, not {spec.family}")
    axes = {
        "volatility_lookback_days": spec.lookback_days,
        "universe_top_n": spec.top_n,
        "leg_quantile_pct": (spec.quantile_pct,),
    }
    if dict(pre.grid) != axes:
        raise ExperimentError(f"{path} §8.1 grid {dict(pre.grid)} is not the spec's {axes}")
    raw = pre.family_block.get(DEV_GRID_BLOCK)
    if not isinstance(raw, Mapping):
        raise ExperimentError(f"{path} §8.1 has no {pre.hypothesis_family.lower()}.{DEV_GRID_BLOCK} block")
    block: Mapping[str, object] = {str(k): v for k, v in raw.items()}
    window = block.get("window")
    if not isinstance(window, Mapping):
        raise ExperimentError(f"§8.1 {DEV_GRID_BLOCK}.window must be a mapping")
    expected: tuple[tuple[str, object, object], ...] = (
        ("hypothesis_id", block.get("hypothesis_id"), spec.hypothesis_id),
        ("strategy", block.get("strategy"), spec.strategy),
        ("window", (window.get("start"), window.get("end")), spec.development_window_utc),
        ("axes.volatility_lookback_days", _axis(block, "volatility_lookback_days"), spec.lookback_days),
        ("axes.universe_top_n", _axis(block, "universe_top_n"), spec.top_n),
        ("primary", _sequence(block, "primary"), spec.primary),
        ("trial_prefix", block.get("trial_prefix"), spec.trial_prefix),
        ("cost_multiplier", block.get("cost_multiplier"), 1.0),
    )
    differ = [f"{name} {got!r}, the spec's {want!r}" for name, got, want in expected if got != want]
    if differ:
        raise ExperimentError(f"{path} §8.1 {DEV_GRID_BLOCK} is not the spec's: {'; '.join(differ)}")
    warmup = block.get("warmup_bars")
    if isinstance(warmup, bool) or not isinstance(warmup, int) or warmup <= 0:
        raise ExperimentError(f"§8.1 {DEV_GRID_BLOCK}.warmup_bars must be a positive integer, got {warmup!r}")
    files = pre.family_block.get("config_files")
    if not isinstance(files, Mapping):
        raise ExperimentError(f"{path} §8.1 has no {pre.hypothesis_family.lower()}.config_files block")
    files = {str(k): v for k, v in files.items()}
    return DevGridDocument(
        path=path,
        pre=pre,
        thresholds=load_thresholds(path, require_match=True),
        window_ms=spec.development_window_ms(),
        warmup_bars=warmup,
        risk_path=root / _block_text(files, "risk"),
        execution_path=root / _block_text(files, "execution"),
    )


def _sequence(block: Mapping[str, object], key: str) -> tuple[object, ...]:
    values = block.get(key)
    return tuple(values) if isinstance(values, list) else ()


def _axis(block: Mapping[str, object], name: str) -> tuple[object, ...]:
    axes = block.get("axes")
    return _sequence({str(k): v for k, v in axes.items()}, name) if isinstance(axes, Mapping) else ()


def check_places(*, registry: Path, artifacts_dir: Path, data_dir: Path | None, root: Path) -> None:
    """Refuse a run that could write where it must not: ``CTS_DATA_DIR`` set, the program's registry (this checkout's
    ``state/trials.db`` or the main checkout's), or a registry or an artifacts directory inside the data store."""
    if "CTS_DATA_DIR" in os.environ:
        raise ExperimentError("CTS_DATA_DIR is set; the development grid reads the store with --data-dir only")
    reg = registry.resolve()
    program = {DEFAULT_REGISTRY_PATH.resolve(), (root / "state" / "trials.db").resolve()}
    main = main_worktree(root)
    if main is not None:
        program.add(main / "state" / "trials.db")
    if reg in program:
        raise ExperimentError(f"{reg} is the program's registry: the development grid writes a scratch registry only")
    if data_dir is not None:
        data = data_dir.resolve()
        for name, place in (("registry", reg), ("artifacts directory", artifacts_dir.resolve())):
            if place == data or data in place.parents:
                raise ExperimentError(f"the {name} {place} lies inside the data store {data}")


@dataclass(frozen=True, slots=True)
class PlannedPoint:
    key: tuple[int, int, int]
    request: H3RunRequest
    trial_id: str
    config_hash: str
    warmup_need_bars: int


@dataclass(frozen=True, slots=True)
class DevGridPlan:
    """The dry run: every point with its trial id, configuration hash and warm-up need, on the document's window."""

    spec: DevGridSpec
    document: DevGridDocument
    registry_path: Path
    points: tuple[PlannedPoint, ...]

    @property
    def start_ms(self) -> int:
        return self.document.window_ms[0]

    @property
    def end_ms(self) -> int:
        return self.document.window_ms[1]

    @property
    def warmup_bars(self) -> int:
        return self.document.warmup_bars

    @property
    def warmup_start_ms(self) -> int:
        return self.start_ms - self.warmup_bars * MS_PER_HOUR

    def lines(self) -> list[str]:
        spec, doc = self.spec, self.document
        status = document_status(doc.path)
        kill = doc.thresholds.kill_levels["e6_plateau_score_min"]
        cliff = doc.thresholds.plateau_max_cliff_drop
        registry = "exists" if self.registry_path.exists() else "new: bootstrapped at the first run"
        out = [
            f"family {spec.family} development grid ({status} document {doc.path}): {spec.variant_label} "
            f"{spec.strategy} under {spec.hypothesis_id}, {len(self.points)} points, 1x costs",
            f"window {format_utc(self.start_ms)} → {format_utc(self.end_ms)} (train only); warm-up {self.warmup_bars} "
            f"bars from {format_utc(self.warmup_start_ms)} (train only), the largest need "
            f"{max(p.warmup_need_bars for p in self.points)} bars",
            f"E6: kill if no point has a positive Sharpe, the plateau score is below {kill:g} or any adjacent drop "
            f"exceeds {cliff:.0%} of the grid's maximum; a kill only, never a selection",
            f"registry {self.registry_path} ({registry}); every row train-only, not counted by rule R1",
        ]
        for p in self.points:
            moved = ", ".join(
                f"{block}.{key}={value}"
                for block, values in sorted(p.request.param_overrides.items())
                if isinstance(values, Mapping)
                for key, value in sorted(values.items())
            )
            out.append(
                f"  {p.trial_id}: {spec.strategy} {moved} warm-up need {p.warmup_need_bars} bars "
                f"config_hash {p.config_hash[:12]}"
            )
        return out


def plan_dev_grid(spec: DevGridSpec, document: DevGridDocument, splits: Splits, *, registry_path: Path) -> DevGridPlan:
    """Plan the grid on the document's window; refused unless the window and the warm-up lie wholly inside the train
    split and the warm-up covers every point's need (:func:`warmup_need_bars`). Reads no market data."""
    start_ms, end_ms = document.window_ms
    spec.check_window(splits, start_ms, end_ms)
    warmup_start = start_ms - document.warmup_bars * MS_PER_HOUR
    if warmup_start < splits.train.start_ms:
        raise ExperimentError(
            f"the warm-up of {document.warmup_bars} bars starts at {format_utc(warmup_start)}, outside the train "
            f"split: the {spec.family} development grid reads the train split only"
        )
    points: list[PlannedPoint] = []
    for key in spec.points():
        req = spec.request(key)
        config = spec.strategy_config(req)
        need = warmup_need_bars(config)
        if document.warmup_bars < need:
            raise ExperimentError(
                f"{req.label} needs {need} bars of warm-up for a warm book at the window's start; the document gives "
                f"{document.warmup_bars}"
            )
        points.append(PlannedPoint(key, req, spec.trial_id(req), config.config_hash, need))
    return DevGridPlan(spec, document, registry_path, tuple(points))


@dataclass(frozen=True, slots=True)
class DevGridPointResult:
    key: tuple[int, int, int]
    label: str
    trial_id: str
    reused: bool
    sharpe: float
    metrics: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class DevGridOutcome:
    points: tuple[DevGridPointResult, ...]
    e6: ExperimentResult
    plateau: PlateauResult


@dataclass
class DevGridRunner:
    """Runs a planned grid on a silver store, one point at a time, and evaluates E6 on it."""

    plan: DevGridPlan
    store: SilverStore
    registry: TrialRegistry
    artifacts_dir: Path
    risk_limits: RiskLimits
    sim_config: SimConfig
    symbols: tuple[str, ...]
    symbol_registry: SymbolRegistry | None = None
    universe_source: str = ""
    screen_rule_id: str | None = None
    min_notional_usd: Mapping[str, Decimal] = field(default_factory=dict)
    log: Callable[[str], None] = print
    #: the market data loaded by the first run, handed to every later one (one load for the grid, as the campaign does)
    _data: MarketDataSet | None = field(default=None, init=False, repr=False)

    def _reuse_mismatches(self, point: PlannedPoint, row: TrialRecord) -> list[str]:
        try:
            same_cost = Decimal(row.cost_multiplier) == Decimal(str(point.request.cost_multiplier))
        except (InvalidOperation, TypeError, ValueError):
            same_cost = False
        plan = self.plan
        checks: tuple[tuple[str, object, object, bool], ...] = (
            ("hypothesis_id", row.hypothesis_id, plan.spec.hypothesis_id, row.hypothesis_id == plan.spec.hypothesis_id),
            (
                "window",
                (row.window_start_ms, row.window_end_ms),
                (plan.start_ms, plan.end_ms),
                (row.window_start_ms, row.window_end_ms) == (plan.start_ms, plan.end_ms),
            ),
            ("strategy", row.strategy, point.request.strategy, row.strategy == point.request.strategy),
            ("cost_multiplier", row.cost_multiplier, point.request.cost_multiplier, same_cost),
            ("config_hash", row.config_hash, point.config_hash, row.config_hash == point.config_hash),
            (
                "warmup_bars",
                row.warmup_bars,
                plan.warmup_bars,
                row.warmup_bars is None or row.warmup_bars == plan.warmup_bars,
            ),
        )
        return [f"{name} {got!r}, the plan's {want!r}" for name, got, want, same in checks if not same]

    def _free_trial_id(self, point: PlannedPoint) -> tuple[str, RunArtifacts | None]:
        """``(trial id, the reused run or None)``: a completed point is reused, a row that did not complete keeps its id
        and the retry gets ``-r2``, ``-r3`` … (the campaign runner's rule, ``H3Campaign._free_trial_id``)."""
        trial_id, attempt = point.trial_id, 1
        while True:
            row = self.registry.get(trial_id)
            if row is None:
                return trial_id, None
            if row.status == "completed":
                run_dir = self.artifacts_dir / "runs" / trial_id
                if not (run_dir / "metrics.json").is_file():
                    raise ExperimentError(
                        f"completed trial {trial_id} has no artifacts under {self.artifacts_dir / 'runs'}: pass the "
                        "--artifacts-dir it was written to"
                    )
                differ = self._reuse_mismatches(point, row)
                if differ:
                    raise ExperimentError(
                        f"completed trial {trial_id} is registered for another run than {point.request.label!r}: "
                        f"{'; '.join(differ)}"
                    )
                return trial_id, RunArtifacts.load(run_dir, lazy=True)
            attempt += 1
            trial_id = f"{point.trial_id}-r{attempt}"

    def run_point(self, point: PlannedPoint) -> tuple[DevGridPointResult, RunAnalysis]:
        plan = self.plan
        trial_id, run = self._free_trial_id(point)
        reused = run is not None
        if run is None:
            spec = PortfolioRunSpec(
                strategy_config=plan.spec.strategy_config(point.request),
                risk_limits=self.risk_limits,
                sim_config=self.sim_config.with_cost_multiplier(Decimal(str(point.request.cost_multiplier))),
                symbols=self.symbols,
                interval=DEV_GRID_INTERVAL,
                start_ms=plan.start_ms,
                end_ms=plan.end_ms,
                split="train",
                warmup_bars=plan.warmup_bars,
                purpose=point.request.purpose,
                hypothesis_id=plan.spec.hypothesis_id,
                trial_id=trial_id,
                registry=self.symbol_registry,
                universe_source=self.universe_source,
                screen_rule_id=self.screen_rule_id,
                min_notional_usd=dict(self.min_notional_usd),
                notes={"experiment_label": point.request.label, "exchange_step_sizes": False},
            )
            self.log(f"run {trial_id}: {spec.strategy_config.strategy_id} {point.request.label}")
            # the harness registers the trial before the first bar and raises the family guards' refusals itself
            bt, outcome = run_set_from_store(
                self.store,
                spec,
                artifacts_dir=self.artifacts_dir,
                hypothesis_path=plan.document.path,
                registry=self.registry,
                data=self._data,
            )
            self._data = bt.data
            if outcome.status != "completed":
                raise ExperimentError(f"trial {trial_id} did not complete: {outcome.error}")
            run = RunArtifacts.load(bt.out_dir, lazy=True)
        else:
            self.log(f"reuse {trial_id}: {point.request.label}")
        analysis = analyze_run(run, bootstrap=False)
        metrics = {**dict(run.metrics), **analysis.metrics.to_dict()}
        row = self.registry.get(trial_id)
        text = json.dumps(metrics, sort_keys=True, default=str, allow_nan=False)
        if row is not None and row.metrics_json != text:
            self.registry.update_metrics(trial_id, metrics)  # the statistics join the row, as the campaign's do
        run.release()
        result = DevGridPointResult(
            point.key, point.request.label, trial_id, reused, analysis.metrics.sharpe_naive, metrics
        )
        return result, analysis

    def run(self) -> DevGridOutcome:
        results: list[DevGridPointResult] = []
        analyses: dict[tuple[int, int, int], RunAnalysis] = {}
        for point in self.plan.points:
            result, analysis = self.run_point(point)
            results.append(result)
            analyses[point.key] = analysis
        thresholds = self.plan.document.thresholds
        e6, plateau = e6_plateau(self.plan.spec.strategy, analyses, thresholds, thresholds.kill_levels)
        e6.notes.append(
            f"{self.plan.spec.family} development grid on {format_utc(self.plan.start_ms)} → "
            f"{format_utc(self.plan.end_ms)} under {self.plan.spec.hypothesis_id}: a kill only, never a selection; "
            "t7_passed decides nothing here (docs/HYPOTHESIS_H7.md §2)"
        )
        return DevGridOutcome(tuple(results), e6, plateau)

    def write(self, outcome: DevGridOutcome, out_dir: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        written: dict[str, Path] = {}
        e6_path = out_dir / "E6.json"
        e6_path.write_text(json.dumps(outcome.e6.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written["E6"] = e6_path
        runs_path = out_dir / "runs.json"
        runs = {
            r.label: {
                "key": list(r.key),
                "trial_id": r.trial_id,
                "reused": r.reused,
                "sharpe_naive": r.sharpe,
                "metrics": _jsonable(dict(r.metrics)),
            }
            for r in outcome.points
        }
        runs_path.write_text(json.dumps(runs, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
        written["runs"] = runs_path
        summary = out_dir / "summary.md"
        summary.write_text(self.summary_markdown(outcome), encoding="utf-8")
        written["summary"] = summary
        written["registry_export"] = self.registry.export_json(out_dir / "registry_export.json")
        return written

    def summary_markdown(self, outcome: DevGridOutcome) -> str:
        plan = self.plan
        lines = [
            f"# {plan.spec.family} development grid: E6 {outcome.e6.status.upper()}",
            "",
            f"{plan.spec.variant_label} `{plan.spec.strategy}` under `{plan.spec.hypothesis_id}` on "
            f"{format_utc(plan.start_ms)} → {format_utc(plan.end_ms)}, warm-up {plan.warmup_bars} bars, 1x costs; "
            f"document `{plan.document.path}`. A kill only, never a selection.",
            "",
            "| point | trial | net Sharpe |",
            "|---|---|---:|",
        ]
        lines += [f"| {r.label} | `{r.trial_id}` | {r.sharpe:.3f} |" for r in outcome.points]
        values = outcome.e6.values
        lines += [
            "",
            f"E6: {outcome.e6.status}; plateau score {values.get('plateau_score')}, largest adjacent drop "
            f"{values.get('max_adjacent_drop')}, cliffs {values.get('cliffs')}.",
        ]
        lines += [f"- {reason}" for reason in outcome.e6.kill_reasons]
        return "\n".join(lines) + "\n"


__all__ = [
    "BARS_PER_DAY",
    "DEV_GRID_BLOCK",
    "DEV_GRID_INTERVAL",
    "DEV_GRID_OUTPUT_DIR",
    "H7A",
    "H7_DEVELOPMENT_WINDOW_UTC",
    "H7_DEV_SPEC",
    "H7_GRID_LOOKBACK_DAYS",
    "H7_GRID_TOP_N",
    "H7_LEG_QUANTILE_PCT",
    "H7_PRIMARY",
    "H7_TWIN",
    "DevGridDocument",
    "DevGridOutcome",
    "DevGridPlan",
    "DevGridPointResult",
    "DevGridRunner",
    "DevGridSpec",
    "PlannedPoint",
    "check_places",
    "plan_dev_grid",
    "read_dev_grid_document",
    "warmup_need_bars",
]
