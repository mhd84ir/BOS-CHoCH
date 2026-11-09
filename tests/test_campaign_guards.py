"""2026-11-05 hardening of the portfolio-family campaign runner (``cts/research/campaign_h3.py``,
``scripts/experiments/run_h3_campaign.py``): each guard refuses a wrong input before a trial is spent, and each is
shown next to the correct path it leaves alone — the program's own H4 dry run (``dry_run_e53.txt``) is reproduced line
for line through the CLI with the guards in place.

C1 a completed row is reused only for the run it recorded, and one without artifacts is refused, not retried; C2 §8.1
``baselines_adopted`` (``new_reads: 0``); C3 the development flags on a validation-reading window; C4 the document's
bootstrap; C5 what an adopted row must share; C6 no statistics written to a committed row, none rewritten unchanged;
C7 E0's funding identity on the decision run stops the campaign; C8 the CLI's refusals; C9 the paired bootstrap's
closes; C10 the resume path (a failed or running row is retried, a second instance reuses, a dry run counts nothing).

The names the hardening adds are reached through their modules inside the tests (``experiments.require_same_closes``,
``registry_module.committed_trial_ids``), so that against the code before it each test fails on its own assertion."""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import cts.research.experiments as experiments
import cts.validation.registry as registry_module
import scripts.experiments.run_h3_campaign as campaign_cli
from cts.analytics.artifacts import RunArtifacts
from cts.analytics.decomposition import DecompositionError
from cts.analytics.run_analysis import analyze_run
from cts.backtest.dataset import MarketDataSet
from cts.backtest.splits import ROOT, Splits, document_is_draft
from cts.config.loader import RiskLimits
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import H3_BASELINES, H4A, H3Campaign, H3CampaignConfig
from cts.research.experiments import ExperimentError, e4_baselines
from cts.strategies.catalog import load_strategy
from cts.validation.gate import load_thresholds
from cts.validation.registry import (
    DEFAULT_HISTORICAL_PATH,
    TrialRecord,
    TrialRegistry,
    bootstrap_registry,
    load_historical_trials,
    registered_trial_files,
)
from tests.decided_helpers import runner_before_the_decisions
from tests.h3_helpers import h3_fixture_set, write_h3_registry
from tests.test_portfolio_strategy_runs import h3_test_limits

H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
DRY_RUN_E53 = ROOT / "docs" / "HYPOTHESIS_H4_calibration" / "dry_run_e53.txt"
H3_DECISION_ROWS = ROOT / "config" / "registered_trials_h3_decision_2026-11-03.json"
H3_RESUME_DRY_RUN = (
    ROOT / "docs" / "decisions" / "gate_c_h3_evidence" / "campaign_logs" / "dry_run_resume_2026-11-02.txt"
)
H4_DEV_ROWS = ROOT / "config" / "registered_trials_h4_dev.json"
#: Gate C of H4 (docs/decisions/gate_c_h4.md, 2026-11-04): the campaign's one row, h4-h4a-1x, completed, killed at E8.
#: ``TestProgramCli`` runs without it, because dry_run_e53.txt was recorded before the campaign (count_all 87, every
#: planned trial new); ``TestProgramCliAfterGateC`` bootstraps with it and shows what the guards do once the row exists.
H4_DECISION_ROW = ROOT / "config" / "registered_trials_h4_decision_2026-11-04.json"
REPS = 60
#: docs/HYPOTHESIS_H4.md §8 and §8.1 ``h4.t9``
DOC_REPS, DOC_SEED = 2_000, 20261017
EQUITY_HEADER = "close_time_ms,equity_usd,cash_usd,fees_usd,funding_usd,realized_usd,unrealized_usd\n"
#: the twenty labels §8.1 ``h4.baselines_adopted`` stands on the ``h3r2-base`` rows
ADOPTED: tuple[str, ...] = tuple(f"base-{b}-{m:g}x" for m in (1.0, 0.5, 2.0, 3.0) for b in H3_BASELINES)
ADOPT_FLAGS: tuple[str, ...] = tuple(arg for label in ADOPTED for arg in ("--adopt", f"{label}=h3r2-{label}"))


class _Stop(Exception):
    """Raised where a test stops a campaign that got past its guards."""


def _stop(*_args: object, **_kwargs: object) -> int:
    raise _Stop


def _other_limits() -> RiskLimits:
    """``h3_test_limits()`` with another daily-loss limit: another risk configuration hash."""
    limits = RiskLimits.from_mapping(
        {
            "limits": {
                "max_position_notional_usd": 10_000,
                "max_order_notional_usd": 10_000,
                "min_order_notional_usd": 10,
                "max_leverage": 1.0,
                "max_daily_loss_pct": 40.0,
                "drawdown_halt_pct": 50.0,
                "max_funding_rate_abs": 0.01,
                "max_realized_vol_multiple": 100.0,
                "stale_bar_intervals": 2,
            }
        }
    )
    assert limits.config_hash != h3_test_limits().config_hash
    return limits


def _campaign(
    root: Path,
    registry: TrialRegistry,
    ds: MarketDataSet,
    *,
    risk_limits: RiskLimits | None = None,
    sim_config: SimConfig | None = None,
    **kw: object,
) -> H3Campaign:
    """An H4-dev campaign on the carry fixture (train-only unless the data set and ``kw`` say otherwise)."""
    settings: dict[str, object] = {
        "artifacts_dir": root / "artifacts",
        "registry_path": root / "trials.db",
        "symbols": ds.symbols,
        "start_ms": ds.start_ms,
        "end_ms": ds.end_ms,
        "split": "train",
        "hypothesis_path": H4_DOC,
        "hypothesis_id": "H4-dev",
        "warmup_bars": ds.warmup_bars,
        "trial_prefix": "g",
        "reps": REPS,
        "seed": 1,
        "baseline_cost_reruns": False,
        "log": lambda _msg: None,
    }
    settings.update(kw)
    return H3Campaign(
        H3CampaignConfig(**settings),  # type: ignore[arg-type]
        registry=registry,
        risk_limits=risk_limits if risk_limits is not None else h3_test_limits(),
        sim_config=sim_config if sim_config is not None else SimConfig(initial_equity_usd=Decimal(10_000)),
        data=ds,
        symbol_registry=write_h3_registry(root / "symbols.csv", ds),
        splits=Splits.load(),
    )


def _decision_campaign(root: Path, registry: TrialRegistry, ds: MarketDataSet, **kw: object) -> H3Campaign:
    """The H4 decision campaign's settings on a validation-reading fixture window under the frozen document: the
    document's bootstrap, the default flags, the baselines' cost re-runs (the plan of dry_run_e53.txt)."""
    settings: dict[str, object] = {
        "split": "validation",
        "hypothesis_id": "H4",
        "trial_prefix": "h4",
        "reps": DOC_REPS,
        "seed": DOC_SEED,
        "baseline_cost_reruns": True,
    }
    settings.update(kw)
    return _campaign(root, registry, ds, **settings)


def _record(c: H3Campaign, label: str, trial_id: str, **changes: Any) -> TrialRecord:
    """The row the set harness registers for ``label`` of ``c``'s plan (every field the runner reads), changed."""
    req = next(r for r in c.planned_requests() if r.label == label)
    cfg = c.config
    record = TrialRecord(
        trial_id=trial_id,
        created_utc="2026-11-05T00:00:00Z",
        hypothesis_id=cfg.hypothesis_id,
        strategy=req.strategy,
        variant="default",
        params_json="{}",
        config_hash=c.strategy_config(req).config_hash,
        data_manifest_hash="0" * 64,
        git_sha="0" * 40,
        split=cfg.split,
        cost_multiplier=str(req.cost_multiplier),
        purpose=req.purpose,
        status="running",
        reads_validation=c.reads_validation,
        symbol=f"set[{len(cfg.symbols)}]",
        risk_config_hash=c.risk_limits.config_hash,
        execution_config_hash=c.sim_config.with_cost_multiplier(Decimal(str(req.cost_multiplier))).config_hash,
        window_start_ms=cfg.start_ms,
        window_end_ms=cfg.end_ms,
        warmup_bars=cfg.warmup_bars,
        notes_json=json.dumps({"run_kind": "symbol_set", "symbols": list(cfg.symbols), "experiment_label": label}),
    )
    return dataclasses.replace(record, **changes)


def _write_headers(artifacts: Path, row: TrialRecord, *, symbols: bool) -> None:
    """The files of ``row``'s run directory that a lazy load and the reuse and adoption checks read (the metrics, the
    configuration's strategy, cost multiplier and, with ``symbols``, the row's symbol list, the equity header)."""
    run_dir = artifacts / "runs" / row.trial_id
    run_dir.mkdir(parents=True)
    config: dict[str, object] = {"strategy": row.strategy, "cost_multiplier": row.cost_multiplier}
    if symbols:
        config["symbols"] = row.notes["symbols"]
    (run_dir / "metrics.json").write_text('{"initial_equity_usd": 10000}', encoding="utf-8")
    (run_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
    (run_dir / "equity.csv").write_text(EQUITY_HEADER, encoding="utf-8")


def _register(
    registry: TrialRegistry, root: Path, record: TrialRecord, *, status: str = "completed", artifacts: bool = True
) -> None:
    """Register ``record``, finish it with ``status`` and, with ``artifacts``, write the files a lazy load reads."""
    registry.register(record)
    if status != "running":
        registry.complete(record.trial_id, status, metrics={"sharpe_naive": 0.0})
    if artifacts:
        _write_headers(root / "artifacts", record, symbols="symbols" in record.notes)


def _adopt_rows(c: H3Campaign, registry: TrialRegistry, root: Path, *, leave_out: str | None = None) -> None:
    """The H3 rows of the adopted labels on the campaign's window (family H3, the campaign's configuration), adopted."""
    for label in ADOPTED:
        if label == leave_out:
            continue
        _register(registry, root, _record(c, label, f"h3r2-{label}", hypothesis_id="H3"))
        c.adopt(label, f"h3r2-{label}")


@pytest.fixture(scope="module")
def train_set() -> MarketDataSet:
    return h3_fixture_set()[0]


@pytest.fixture(scope="module")
def validation_set() -> MarketDataSet:
    return h3_fixture_set(day0_ms=Splits.load().get("validation").start_ms)[0]


@pytest.fixture(scope="module")
def made(
    tmp_path_factory: pytest.TempPathFactory, train_set: MarketDataSet
) -> Iterator[tuple[Path, TrialRegistry, RunArtifacts]]:
    """One real decision run of the H4-dev plan (``g-h4a-1x``, train-only), made by the campaign through the harness."""
    root = tmp_path_factory.mktemp("guards")
    registry = TrialRegistry(root / "trials.db")
    c = _campaign(root, registry, train_set)
    run = c.run(c.planned_requests()[0])
    assert run.trial_id == "g-h4a-1x" and c.executed == ["g-h4a-1x"]
    yield root, registry, run
    registry.close()


# ---- C1, C10 (a), (b): reuse by id -----------------------------------------------------------------------------


class TestReuseById:
    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"hypothesis_id": "H3-dev"}, "hypothesis_id"),
            ({"window_start_ms": 0}, "window"),
            ({"strategy": "rank_carry"}, "strategy"),
            ({"cost_multiplier": "2.0"}, "cost_multiplier"),
            ({"config_hash": "0" * 64}, "config_hash"),
            ({"warmup_bars": 24}, "warmup_bars"),
        ],
    )
    def test_a_completed_row_of_another_run_under_the_planned_id_is_refused(
        self, tmp_path: Path, train_set: MarketDataSet, change: dict[str, object], field: str
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, train_set, trial_prefix="x")
            _register(registry, tmp_path, _record(c, "h4a-1x", "x-h4a-1x", **change))
            with pytest.raises(ExperimentError, match=rf"x-h4a-1x is registered for another run .*\b{field} "):
                c.plan()  # the dry run shows it before anything is spent
            with pytest.raises(ExperimentError, match=rf"\b{field} "):
                c.execute()
            assert "h4a-1x" not in c.runs and not c.executed and not c.reused
            assert registry.count_all(all_splits=True) == 1, "nothing was registered"

    def test_the_row_of_the_planned_run_is_reused(self, tmp_path: Path, train_set: MarketDataSet) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, train_set, trial_prefix="x")
            _register(registry, tmp_path, _record(c, "h4a-1x", "x-h4a-1x"))
            # the cost multiplier compares as a number; a row without a warm-up is compared on the rest
            _register(registry, tmp_path, _record(c, "base-flat-1x", "x-base-flat-1x", cost_multiplier="1"))
            _register(registry, tmp_path, _record(c, "base-market_ew-1x", "x-base-market_ew-1x", warmup_bars=None))
            plan = {r.trial_id: r.status for r in c.plan() if r.stage != "grid" and r.stage != "inverted"}
            assert len(plan) == len(c.planned_requests()) == 10
            assert [t for t, s in plan.items() if s == "reused"] == [
                "x-h4a-1x",
                "x-base-flat-1x",
                "x-base-market_ew-1x",
            ]
            assert all(
                s == "new" for t, s in plan.items() if t not in ("x-h4a-1x", "x-base-flat-1x", "x-base-market_ew-1x")
            )
            assert c.budget_check(c.planned_requests()) == len(c.planned_requests()) - 3

    def test_a_completed_row_without_artifacts_is_refused_not_retried(
        self, tmp_path: Path, train_set: MarketDataSet
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, train_set, trial_prefix="x")
            _register(registry, tmp_path, _record(c, "h4a-1x", "x-h4a-1x"), artifacts=False)
            runs = tmp_path / "artifacts" / "runs"
            with pytest.raises(ExperimentError) as info:
                c.plan()
            assert str(info.value) == (
                f"completed trial x-h4a-1x has no artifacts under {runs}: pass the --artifacts-dir it was written to"
            )
            with pytest.raises(ExperimentError, match="has no artifacts under"):
                c.execute()
            assert registry.get("x-h4a-1x-r2") is None and registry.count_all(all_splits=True) == 1
            assert not c.executed

    def test_a_failed_or_running_row_is_retried_and_the_dry_run_counts_nothing(
        self, tmp_path: Path, validation_set: MarketDataSet
    ) -> None:
        """C10 (a), on a validation-reading window, where the count is the program's: ``running`` (a crash) and
        ``failed`` rows keep their ids and the retry gets the next ``-rN``, whatever directory a failed row left."""
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _decision_campaign(tmp_path, registry, validation_set)
            assert c.reads_validation and not c.document_is_draft
            _register(registry, tmp_path, _record(c, "h4a-1x", "h4-h4a-1x"), status="running", artifacts=False)
            twin = "base-naive_momentum-1x"
            _register(registry, tmp_path, _record(c, twin, f"h4-{twin}"), status="failed", artifacts=False)
            _register(registry, tmp_path, _record(c, twin, f"h4-{twin}-r2"), status="failed")
            before = (registry.count_all(), registry.count_all(all_splits=True), registry.export())
            assert before[0] == 3
            plan = {r.trial_id: r.status for r in c.plan()}
            assert plan["h4-h4a-1x-r2"] == "retry" and plan[f"h4-{twin}-r3"] == "retry"
            assert "h4-h4a-1x" not in plan and f"h4-{twin}" not in plan and f"h4-{twin}-r2" not in plan
            assert c.budget_check(c.planned_requests()) == len(c.planned_requests()) == 28
            assert (registry.count_all(), registry.count_all(all_splits=True), registry.export()) == before

    def test_a_second_instance_reuses_the_completed_trial_and_spends_nothing(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet
    ) -> None:
        """C10 (b): the real row of a campaign-made run passes every reuse check of C1."""
        root, registry, run = made
        before = (registry.count_all(all_splits=True), registry.get(run.trial_id))
        second = _campaign(root, registry, train_set)
        plan = second.plan()
        assert (plan[0].trial_id, plan[0].status) == (run.trial_id, "reused") and len(plan) == 10 + 18 + 1
        assert all(p.status in ("new", "conditional") for p in plan[1:])
        assert second.budget_check(second.planned_requests()) == len(second.planned_requests()) - 1
        reused = second.run(second.planned_requests()[0])
        assert reused.trial_id == run.trial_id and reused.path == run.path
        assert second.reused == [run.trial_id] and second.executed == []
        assert (registry.count_all(all_splits=True), registry.get(run.trial_id)) == before


# ---- C2, C3, C4: a validation-reading window ----------------------------------------------------------------------


class TestValidationWindowGuards:
    def test_the_decision_plan_with_its_twenty_adoptions_passes_the_guards(
        self, tmp_path: Path, validation_set: MarketDataSet, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _decision_campaign(tmp_path, registry, validation_set)
            _adopt_rows(c, registry, tmp_path)
            assert c.spends_validation_reads and len(c.runs) == 20
            assert c.missing_adoptions() == [] and c.adoption_refusal() is None
            c.check_validation_window_settings()
            before = registry.export()
            monkeypatch.setattr(c, "budget_check", _stop)
            with pytest.raises(_Stop):  # past the guards: the next step is the plan's budget check
                c.execute()
            assert registry.export() == before and not c.executed

    def test_unadopted_baselines_are_refused_before_a_trial_is_read(
        self, tmp_path: Path, validation_set: MarketDataSet
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _decision_campaign(tmp_path, registry, validation_set)
            with pytest.raises(
                ExperimentError, match=r"h4\.baselines_adopted \(new_reads: 0\) adopts 20 label"
            ) as info:
                c.execute()
            assert all(f"--adopt {label}=h3r2-{label}" in str(info.value) for label in ADOPTED)
            assert "naive_momentum" not in str(info.value), "the twin is H4's own new baseline"
            assert registry.count_all(all_splits=True) == 0 and not c.executed
            assert sorted(c.missing_adoptions()) == sorted(ADOPTED)
            # nineteen adopted: the one left out is named, and only it
            _adopt_rows(c, registry, tmp_path, leave_out="base-naive_carry-2x")
            assert c.missing_adoptions() == ["base-naive_carry-2x"]
            with pytest.raises(
                ExperimentError, match=r"adopts 1 label.*--adopt base-naive_carry-2x=h3r2-base-naive_carry-2x$"
            ):
                c.execute()
            assert registry.count_all(all_splits=True) == 19 and not c.executed

    def test_a_train_only_window_and_a_draft_document_leave_the_adoptions_alone(
        self, tmp_path: Path, train_set: MarketDataSet, validation_set: MarketDataSet
    ) -> None:
        draft = tmp_path / "HYPOTHESIS_H4_draft.md"
        text = re.sub(
            r"^registered_utc: .*$", 'registered_utc: "DRAFT"', H4_DOC.read_text(encoding="utf-8"), count=1, flags=re.M
        )
        draft.write_text(text, encoding="utf-8")
        assert document_is_draft(draft) and not document_is_draft(H4_DOC)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            train = _decision_campaign(tmp_path, registry, train_set, split="train", hypothesis_id="H4-dev")
            assert not train.reads_validation and train.missing_adoptions() == []
            train.check_validation_window_settings()
            # under a draft the harness refuses the first validation read itself (tests/test_campaign_h4.py runs it
            # with spend_after_early_kill and 60 replications, as here, and expects the harness's refusal)
            under_draft = _decision_campaign(
                tmp_path,
                registry,
                validation_set,
                hypothesis_path=draft,
                hypothesis_id="H4-dev",
                reps=REPS,
                spend_after_early_kill=True,
            )
            assert under_draft.reads_validation and not under_draft.spends_validation_reads
            assert under_draft.missing_adoptions() == []
            under_draft.check_validation_window_settings()

    @pytest.mark.parametrize(
        ("setting", "named"),
        [
            ({"run_grid": "always"}, "--grid always"),
            ({"run_inverted": "always"}, "--inverted always"),
            ({"spend_after_early_kill": True}, "--spend-after-early-kill"),
            ({"reps": REPS}, f"t9.reps says {DOC_REPS}"),
            ({"seed": 1}, f"t9.seed says {DOC_SEED}"),
        ],
    )
    def test_a_development_flag_or_another_bootstrap_is_refused_before_a_trial(
        self, tmp_path: Path, validation_set: MarketDataSet, setting: dict[str, object], named: str
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _decision_campaign(tmp_path, registry, validation_set, **setting)
            _adopt_rows(c, registry, tmp_path)
            before = registry.export()
            with pytest.raises(ExperimentError, match="the window reads the validation split") as info:
                c.execute()
            assert named in str(info.value)
            assert registry.export() == before and not c.executed and not c.results
            with pytest.raises(ExperimentError, match="the window reads the validation split"):
                c.check_validation_window_settings()

    def test_the_development_flags_stay_open_on_a_train_only_window(
        self, tmp_path: Path, train_set: MarketDataSet
    ) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(
                tmp_path, registry, train_set, run_grid="always", run_inverted="always", spend_after_early_kill=True
            )
            assert not c.reads_validation and c.config.reps == REPS
            c.check_validation_window_settings()


# ---- C5: what an adopted row must share ---------------------------------------------------------------------------


class TestAdoption:
    def test_the_run_of_the_same_configuration_is_adopted(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet
    ) -> None:
        root, registry, run = made
        c = _campaign(root, registry, train_set, trial_prefix="w")
        assert c.adopt("h4a-1x", run.trial_id) is c.runs["h4a-1x"]
        assert c.plan()[0].status == "adopted" and c.reused == [run.trial_id]

    @pytest.mark.parametrize("field", ["warmup_bars", "risk_config_hash", "execution_config_hash", "symbols"])
    def test_a_run_of_another_configuration_is_refused(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet, field: str
    ) -> None:
        root, registry, run = made
        kw: dict[str, Any] = {
            "warmup_bars": {"warmup_bars": train_set.warmup_bars - 24},
            "risk_config_hash": {"risk_limits": _other_limits()},
            "execution_config_hash": {"sim_config": SimConfig(initial_equity_usd=Decimal(20_000))},
            "symbols": {"symbols": train_set.symbols[:-1]},
        }[field]
        c = _campaign(root, registry, train_set, trial_prefix="w", **kw)
        with pytest.raises(ExperimentError, match=rf"made under another configuration than this campaign's .*{field}"):
            c.adopt("h4a-1x", run.trial_id)
        assert "h4a-1x" not in c.runs and not c.reused

    def test_a_set_harness_row_that_lacks_a_field_is_refused(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet
    ) -> None:
        root, registry, run = made
        row = registry.get(run.trial_id)
        assert row is not None and row.notes["run_kind"] == "symbol_set"
        copy_id = "g2-h4a-1x"
        registry.import_historical([dataclasses.replace(row, trial_id=copy_id, risk_config_hash="", seq=None)])
        shutil.copytree(run.path, root / "artifacts" / "runs" / copy_id)
        c = _campaign(root, registry, train_set, trial_prefix="w")
        with pytest.raises(ExperimentError, match="risk_config_hash not recorded"):
            c.adopt("h4a-1x", copy_id)
        assert "h4a-1x" not in c.runs


# ---- C6: the statistics -------------------------------------------------------------------------------------------


class TestStatistics:
    def test_the_committed_ids_are_those_the_bootstrap_restores(self) -> None:
        ids = registry_module.committed_trial_ids()
        files = [DEFAULT_HISTORICAL_PATH, *registered_trial_files()]
        assert len(files) >= 8
        assert ids == {r.trial_id for f in files for r in load_historical_trials(f)}
        assert {"h3r2-base-flat-1x", "e52-campaign-h4a-1x", "s4-h1a-1x"} <= ids
        assert registry_module.committed_trial_ids(historical_path=None, registered_trials_paths=[]) == frozenset()

    def test_a_row_restored_from_a_committed_file_is_left_as_committed(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet, tmp_path: Path
    ) -> None:
        """A campaign that reuses a committed row of its own family (here the H4-dev burn-in campaign's decision run,
        ``e52-campaign-h4a-1x``, its directory stood in by the fixture's) analyses it and leaves the row as the
        bootstrap restores it; before, the write moved it and the next bootstrap refused the registry."""
        _root, _registry, run = made
        committed = next(r for r in load_historical_trials(H4_DEV_ROWS) if r.trial_id == "e52-campaign-h4a-1x")
        assert committed.window_start_ms is not None and committed.window_end_ms is not None
        assert committed.warmup_bars is not None
        with TrialRegistry(tmp_path / "trials.db") as registry:
            assert registry.import_historical([committed]) == 1  # what bootstrap_registry restores
            stored = registry.get(committed.trial_id)
            run_dir = tmp_path / "artifacts" / "runs" / committed.trial_id
            shutil.copytree(run.path, run_dir)
            trial = json.loads((run_dir / "trial.json").read_text(encoding="utf-8"))
            (run_dir / "trial.json").write_text(json.dumps({**trial, "trial_id": committed.trial_id}), encoding="utf-8")
            c = _campaign(
                tmp_path,
                registry,
                train_set,
                trial_prefix="e52-campaign",
                start_ms=committed.window_start_ms,
                end_ms=committed.window_end_ms,
                warmup_bars=committed.warmup_bars,
            )
            reused = c.run(c.planned_requests()[0])
            assert reused.trial_id == committed.trial_id and c.reused == [committed.trial_id] and not c.executed
            c.analyze("h4a-1x")
            assert registry.get(committed.trial_id) == stored, "not even updated_utc moves"
            assert registry.import_historical([committed]) == 0, "the next bootstrap accepts the registry"

    def test_the_statistics_are_written_once_and_never_rewritten_unchanged(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root, registry, run = made
        first = _campaign(root, registry, train_set)
        first.run(first.planned_requests()[0])
        h = first.analyze("h4a-1x")
        row = registry.get(run.trial_id)
        merged = {**dict(first.runs["h4a-1x"].metrics), **h.analysis.metrics.to_dict()}
        assert row is not None and row.metrics_json == json.dumps(merged, sort_keys=True, default=str, allow_nan=False)
        assert set(h.analysis.metrics.to_dict()) - set(first.runs["h4a-1x"].metrics), (
            "the row of its own family took them"
        )
        assert first._e0_funding_identity(H4A, h).status == "pass", "E0 passes on a campaign-made run"
        monkeypatch.setattr(registry_module, "utc_now", lambda: "2099-01-01T00:00:00Z")
        again = _campaign(root, registry, train_set)
        again.run(again.planned_requests()[0])
        again.analyze("h4a-1x")
        assert registry.get(run.trial_id) == row, "the same statistics: no write, updated_utc unchanged"


# ---- C7: E0 on the decision run --------------------------------------------------------------------------------


class TestE0OnTheDecisionRun:
    def test_a_funding_identity_mismatch_stops_the_campaign(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet, tmp_path: Path
    ) -> None:
        """The decision run's directory copied under another artifacts directory with every in-position settlement's
        rate moved by 0.001 (the payments, which the decomposition ties out, unchanged): E0 (b) kills and the campaign
        stops there, as on a failed hand check, instead of going on to E2 and the baselines."""
        _root, registry, run = made
        copy = tmp_path / "artifacts" / "runs" / run.trial_id
        shutil.copytree(run.path, copy)
        funding = [json.loads(line) for line in (copy / "funding.jsonl").read_text(encoding="utf-8").splitlines()]
        held = [f for f in funding if Decimal(str(f["position_quantity"])) != 0]
        assert len(held) > 10, "the fixture run holds positions at settlements"
        for f in held:
            f["rate"] = str(Decimal(str(f["rate"])) + Decimal("0.001"))
        (copy / "funding.jsonl").write_text("".join(json.dumps(f) + "\n" for f in funding), encoding="utf-8")
        before = registry.count_all(all_splits=True)
        c = _campaign(tmp_path, registry, train_set)
        with pytest.raises(
            ExperimentError, match=rf"^E0 failed on the decision run {run.trial_id}: \d+ settlements differ"
        ):
            c.execute()
        assert [(r.id, r.status) for r in c.results] == [("E0", "kill")], "nothing after E0 is evaluated"
        assert int(str(c.results[0].values["funding_identity_mismatches"])) > 10
        assert c.reused == [run.trial_id] and not c.executed and set(c.runs) == {"h4a-1x"}
        assert registry.count_all(all_splits=True) == before


# ---- C9: the paired bootstrap's closes --------------------------------------------------------------------------


class TestPairedBootstrapAlignment:
    def test_returns_on_other_closes_are_refused(
        self, made: tuple[Path, TrialRegistry, RunArtifacts], train_set: MarketDataSet, tmp_path: Path
    ) -> None:
        _root, _registry, run = made
        a = analyze_run(RunArtifacts.load(run.path), reps=REPS, seed=1)
        shifted = dataclasses.replace(a, run=a.run.replace(close_times=a.run.close_times + 3_600_000))
        assert shifted.returns.size == a.returns.size >= 10 and (shifted.returns == a.returns).all()
        thresholds = load_thresholds(H4_DOC)
        r, diff = e4_baselines(H4A, a, {"market_ew": a, "naive_momentum": a}, thresholds, reps=REPS, seed=1)
        assert diff is not None and r.values["sharpe_difference_ci_vs_donchian"] == [diff.lower, diff.upper]
        with pytest.raises(ExperimentError, match="are not on the same closes"):
            e4_baselines(H4A, a, {"market_ew": a, "naive_momentum": shifted}, thresholds, reps=REPS, seed=1)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, train_set)
            assert set(c._diagnostic_ci(a, {"market_ew": a})) == {"market_ew"}
            with pytest.raises(ExperimentError, match="are not on the same closes"):
                c._diagnostic_ci(a, {"market_ew": shifted})
        experiments.require_same_closes(a, dataclasses.replace(a))
        with pytest.raises(ExperimentError, match=r"first at index 0"):
            experiments.require_same_closes(a, shifted)


# ---- C1, C2, C3, C4, C8, C10 (c) through the CLI, on the program's inputs ----------------------------------------


@pytest.fixture(scope="module")
def program(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The program as it stood at the H4 freeze, when dry_run_e53.txt was recorded: a registry bootstrapped from the
    committed files except the H4 decision row (count_all 87, every planned trial new) and an artifacts directory
    holding the headers of the twenty ``h3r2-base`` runs as the H3 decision campaign wrote them (strategy, cost
    multiplier, symbols). The CLI bootstraps the registry it is given from the same file list
    (``TestProgramCli.before_gate_c``); the row of Gate C of H4 is tested in ``TestProgramCliAfterGateC``. The 69
    train-only ``H5-dev`` rows of H5's closure (2026-11-07) are in the list and change no line of the recorded dry run:
    they are outside ``count_all`` and none is a planned trial id."""
    root = tmp_path_factory.mktemp("program")
    assert len(ADOPTED) == len(set(ADOPTED)) == 20
    files = [p for p in registered_trial_files() if p != H4_DECISION_ROW]
    assert len(files) == len(registered_trial_files()) - 1 and H4_DECISION_ROW.is_file()
    bootstrap_registry(root / "trials.db", registered_trials_paths=files).close()
    rows = {r.trial_id: r for r in load_historical_trials(H3_DECISION_ROWS)}
    for label in ADOPTED:
        _write_headers(root / "h3_artifacts", rows[f"h3r2-{label}"], symbols=True)
    return root


def _registry_copy(program: Path, tmp_path: Path) -> Path:
    for path in program.glob("trials.db*"):
        shutil.copyfile(path, tmp_path / path.name)
    return tmp_path / "trials.db"


def _snapshot(path: Path) -> tuple[int, int, list[dict[str, object]]]:
    with TrialRegistry(path) as registry:
        return registry.count_all(), registry.count_all(all_splits=True), registry.export()


def _cli_args(program: Path, registry: Path, *extra: str, artifacts: Path | None = None) -> list[str]:
    """``run_h3_campaign.py --window decision --hypothesis-id H4`` as dry_run_e53.txt ran it (the committed symbol
    list, universe and configuration files), on the scratch registry; no bar is read by a dry run or a refusal."""
    return [
        "--window",
        "decision",
        "--hypothesis-id",
        "H4",
        "--data-dir",
        str(program / "data"),
        "--registry",
        str(registry),
        "--artifacts-dir",
        str(artifacts if artifacts is not None else program / "h3_artifacts"),
        *extra,
    ]


def _recorded_dry_run() -> list[str]:
    return [line for line in DRY_RUN_E53.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]


class TestProgramCli:
    """The campaign's guards through the CLI, on the program's inputs as they stood at the H4 freeze.

    Moved at E-60 (2026-11-09): every test here is a dry run, or a refusal by one of the campaign's own guards, of a
    decision-window campaign under ``H4`` or ``H3``, and both families are decided FAIL since, so the runner refuses
    such a campaign before anything is planned and none of these guards is reached. The records these tests
    reproduce (``dry_run_e53.txt``, the H3 resume of 2026-11-02) are H3's and H4's, so the tests cannot move to
    another family: ``before_gate_c`` runs the runner as it ran at the freeze, which now also means before the
    decision, with its pre-plan check stubbed and nothing else. No test here registers a trial (each asserts the
    registry's snapshot or stops at a refusal), and the harness's guard, which refuses a trial, is untouched. What
    the runner answers today on the same arguments is pinned in ``TestProgramCliAfterGateC``."""

    @pytest.fixture(autouse=True)
    def before_gate_c(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The CLI bootstraps the registry it is given from every committed ``config/registered_trials_*.json``; here it
        runs as it ran at the H4 freeze, before the decision row of Gate C existed (the ``program`` fixture's list)
        and before the family's decision was made binding on the runner (E-60)."""
        files = [p for p in registered_trial_files() if p != H4_DECISION_ROW]
        monkeypatch.setattr(registry_module, "registered_trial_files", lambda *args, **kwargs: list(files))
        runner_before_the_decisions(monkeypatch, campaign_cli)

    def test_the_recorded_h4_dry_run_is_reproduced_line_for_line(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The correct path of every guard on the program's inputs: the twenty real ``h3r2-base`` rows pass the
        adoption checks against the CLI's configuration, nothing is missing, the defaults are the document's."""
        registry = _registry_copy(program, tmp_path)
        before = _snapshot(registry)
        assert before[0] == 87
        rc = campaign_cli.main(_cli_args(program, registry, "--dry-run", *ADOPT_FLAGS))
        out = capsys.readouterr().out
        assert rc == 0 and out.splitlines() == _recorded_dry_run() and len(out.splitlines()) == 48
        assert _snapshot(registry) == before, "the dry run counts and writes nothing (C10 c)"

    def test_the_recorded_h3_resume_reuses_every_committed_row(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """C1's correct path on the one resume the program made: the H3 decision campaign relaunched with the same
        arguments on 2026-11-02 (docs/decisions/gate_c_h3.md). On the committed rows every completed ``h3r2`` row
        passes the reuse checks, and the listing is the recorded one, line for line."""
        registry = _registry_copy(program, tmp_path)
        before = _snapshot(registry)
        completed = [r for r in load_historical_trials(H3_DECISION_ROWS) if r.status == "completed"]
        assert len(completed) == 46
        for row in completed:
            _write_headers(tmp_path / "h3r2_artifacts", row, symbols=False)
        args = [
            *(
                "--window",
                "decision",
                "--hypothesis-id",
                "H3",
                "--risk-config",
                str(ROOT / "config" / "risk" / "h3.yaml"),
            ),
            *("--data-dir", str(program / "data"), "--registry", str(registry)),
            *("--artifacts-dir", str(tmp_path / "h3r2_artifacts"), "--trial-prefix", "h3r2", "--dry-run"),
        ]
        rc = campaign_cli.main(args)
        listing = [line for line in capsys.readouterr().out.splitlines() if line.startswith("  ")]
        recorded = [
            line for line in H3_RESUME_DRY_RUN.read_text(encoding="utf-8").splitlines() if line.startswith("  ")
        ]
        assert rc == 0 and listing == recorded and len(listing) == 28 + 36 + 2
        assert sum(line.endswith(": reused]") for line in listing) == 28
        assert _snapshot(registry) == before

    def test_without_the_adoptions_the_dry_run_names_them_and_the_campaign_refuses(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        registry = _registry_copy(program, tmp_path)
        before = _snapshot(registry)
        rc = campaign_cli.main(_cli_args(program, registry, "--dry-run"))
        lines = capsys.readouterr().out.splitlines()
        notes = [line for line in lines if line.startswith("note: ")]
        assert rc == 0 and len(notes) == 1
        assert notes[0].startswith("note: docs/HYPOTHESIS_H4.md §8.1 h4.baselines_adopted (new_reads: 0) adopts 20")
        assert all(f"--adopt {label}=h3r2-{label}" in notes[0] for label in ADOPTED)
        listing = [line for line in lines if line.startswith("  ")]
        assert (
            len(listing) == 47
            and listing[0] == "  h4-h4a-1x: rank_momentum 1x purpose=research params=primary [decision: new]"
        )
        assert "  h4-base-flat-1x: flat 1x purpose=baseline params=primary [baseline: new]" in listing
        assert _snapshot(registry) == before
        rc = campaign_cli.main(_cli_args(program, registry))  # not a dry run: refused before the first trial
        captured = capsys.readouterr()
        assert rc == 2 and captured.err.startswith("refused: docs/HYPOTHESIS_H4.md §8.1 h4.baselines_adopted")
        assert _snapshot(registry) == before

    @pytest.mark.parametrize(
        ("extra", "named"),
        [
            (("--grid", "always"), "--grid always"),
            (("--spend-after-early-kill",), "--spend-after-early-kill"),
            (("--reps", "500"), "t9.reps says 2000"),
        ],
    )
    def test_a_development_flag_or_another_bootstrap_is_refused_before_the_listing(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: tuple[str, ...], named: str
    ) -> None:
        """One flag of each kind through the CLI (the campaign-level test above covers the five settings)."""
        registry = _registry_copy(program, tmp_path)
        before = _snapshot(registry)
        rc = campaign_cli.main(_cli_args(program, registry, "--dry-run", *ADOPT_FLAGS, *extra))
        captured = capsys.readouterr()
        assert rc == 2 and captured.out == "" and named in captured.err
        assert captured.err.startswith("refused: the window reads the validation split under the frozen document: ")
        assert _snapshot(registry) == before

    def test_a_completed_row_without_artifacts_under_a_planned_id_is_refused_by_the_dry_run(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        registry = _registry_copy(program, tmp_path)
        source = next(r for r in load_historical_trials(H3_DECISION_ROWS) if r.trial_id == "h3r2-base-naive_carry-1x")
        twin = dataclasses.replace(
            source,
            trial_id="h4-base-naive_momentum-1x",
            hypothesis_id="H4",
            strategy="naive_momentum",
            config_hash=load_strategy("naive_momentum", "default").config_hash,
            seq=None,
        )
        with TrialRegistry(registry) as reg:
            assert reg.import_historical([twin]) == 1
        before = _snapshot(registry)
        rc = campaign_cli.main(_cli_args(program, registry, "--dry-run", *ADOPT_FLAGS))
        captured = capsys.readouterr()
        runs = program / "h3_artifacts" / "runs"
        assert rc == 2 and "h4-base-naive_momentum-1x-r2" not in captured.out
        assert captured.err == (
            f"refused: completed trial h4-base-naive_momentum-1x has no artifacts under {runs}: pass the "
            "--artifacts-dir it was written to\n"
        )
        assert _snapshot(registry) == before

    def test_a_wrong_artifacts_dir_for_an_adopted_row_is_a_refusal(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        registry = _registry_copy(program, tmp_path)
        elsewhere = tmp_path / "elsewhere"
        args = _cli_args(
            program, registry, "--dry-run", "--adopt", "base-flat-1x=h3r2-base-flat-1x", artifacts=elsewhere
        )
        rc = campaign_cli.main(args)
        err = capsys.readouterr().err
        assert rc == 2 and err == f"refused: not a run directory: {elsewhere / 'runs' / 'h3r2-base-flat-1x'}\n"

    def test_a_tie_out_mismatch_is_a_refusal(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def tie_out(_self: H3Campaign) -> None:
            raise DecompositionError("h4-h4a-1x: the reconstruction does not tie to metrics.json")

        monkeypatch.setattr(H3Campaign, "execute", tie_out)
        registry = _registry_copy(program, tmp_path)
        rc = campaign_cli.main(_cli_args(program, registry, *ADOPT_FLAGS))
        err = capsys.readouterr().err
        assert rc == 2 and err == "refused: h4-h4a-1x: the reconstruction does not tie to metrics.json\n"


class TestProgramCliAfterGateC:
    """The program as it stands since Gate C of H4 (2026-11-04): the committed row h4-h4a-1x comes back at bootstrap;
    and since E-60 (2026-11-09): the decided family's decision-window campaign is refused before anything is planned."""

    def test_the_decision_row_is_restored_and_the_dry_run_demands_its_artifacts(
        self, program: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gate C of H4 (2026-11-04): the committed row h4-h4a-1x (completed, killed at E8) is what every fresh registry
        now holds (count_all 88), so the same dry run meets a completed planned id and, without the directory the
        campaign wrote, is refused by C1 rather than retried — the run's artifacts live on the machine that ran it.

        Moved at E-60: as the program stands now the runner refuses that dry run one step earlier, because H4 is
        decided FAIL (pinned first: exit 2, nothing on stdout, the registry untouched). C1's refusal is what the
        campaign's own guard still answers behind it, read with the runner's pre-plan check stubbed."""
        registry = tmp_path / "trials.db"
        bootstrap_registry(registry).close()  # every committed file, the decision row included
        before = _snapshot(registry)
        assert before[0] == 88 and before[1] == 275
        with TrialRegistry(registry) as reg:
            row = reg.get("h4-h4a-1x")
            assert row is not None and row.status == "completed" and row.hypothesis_id == "H4" and row.reads_validation
        for flags in (("--dry-run", *ADOPT_FLAGS), ADOPT_FLAGS, ("--dry-run",)):
            rc = campaign_cli.main(_cli_args(program, registry, *flags))
            captured = capsys.readouterr()
            assert rc == 2 and captured.out == ""
            assert captured.err.startswith(
                "refused: the campaign (every trial of its plan) under family 'H4' is refused: family H4 is decided "
                "FAIL (2026-11-04; its record: docs/decisions/gate_c_h4.md) and admits no new trial that reads the "
                "validation split (E-60)"
            )
            assert _snapshot(registry) == before, "the decision's refusal counts and writes nothing"
        runner_before_the_decisions(monkeypatch, campaign_cli)
        rc = campaign_cli.main(_cli_args(program, registry, "--dry-run", *ADOPT_FLAGS))
        captured = capsys.readouterr()
        runs = program / "h3_artifacts" / "runs"
        assert rc == 2 and "h4-h4a-1x-r2" not in captured.out
        assert captured.err == (
            f"refused: completed trial h4-h4a-1x has no artifacts under {runs}: "
            "pass the --artifacts-dir it was written to\n"
        )
        assert _snapshot(registry) == before, "a refusal counts and writes nothing"
