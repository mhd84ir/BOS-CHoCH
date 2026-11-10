"""Kill experiments E0–E7 (plan task E-21): each kill rule on synthetic analyses, the plateau, and the campaign."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.backfill as backfill
import scripts.experiments.run_e1_to_e7 as runner
from cts.analytics.artifacts import RunArtifacts
from cts.analytics.run_analysis import analyze_path
from cts.backtest.splits import DecidedFamilyError, Splits, UnfrozenPreregistrationError
from cts.config.loader import load_risk_limits
from cts.core.time import parse_utc
from cts.data.binance_vision import Dataset, LocalFetcher
from cts.data.loader import SilverStore
from cts.execution.sim import SimConfig
from cts.research.experiments import (
    BASELINES,
    N_TRIALS_SCOPE,
    VARIANCE_SCOPE_FALLBACK,
    VARIANCE_SCOPE_FULL_WINDOW,
    VARIANTS,
    Campaign,
    CampaignConfig,
    ExperimentError,
    RunRequest,
    deflation_inputs,
    e0_sanity,
    e1_frequency,
    e2_costs,
    e3_funding,
    e4_baselines,
    e5_regimes,
    e7_significance,
    plateau,
)
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from cts.strategies.bos_choch import BosChochStrategy
from cts.validation.gate import KILL_LEVELS, GateInputs, evaluate_gate, gate_thresholds
from cts.validation.hypothesis_doc import trial_ceiling_for
from cts.validation.registry import TrialRecord, TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID
from tests.harness_helpers import ScriptedStrategy, run_synthetic
from tests.synthetic import random_walk_bars

VISION_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
REPS = 150
VALIDATION_WINDOW = {"start": "2024-02-01T00:00:00.000Z", "end": "2025-05-31T23:59:59.999Z"}  # config/splits.json


def _trial(
    trial_id: str,
    sharpe: float,
    *,
    hypothesis_id: str = "H1",
    window: dict[str, str] | None = VALIDATION_WINDOW,
    reads_validation: bool = True,
) -> TrialRecord:
    return TrialRecord(
        trial_id=trial_id,
        created_utc="2026-10-17T00:00:00Z",
        hypothesis_id=hypothesis_id,
        strategy="bos_choch",
        variant="leg_following",
        params_json="{}",
        config_hash="c",
        data_manifest_hash="d",
        git_sha="g",
        split="validation" if reads_validation else "train",
        cost_multiplier="1",
        purpose="research",
        status="completed",
        reads_validation=reads_validation,
        metrics_json=json.dumps({"sharpe_naive": sharpe}),
        notes_json=json.dumps({} if window is None else {"window_utc": window}),
    )


def _analysis(tmp_path: Path, name: str, **kw: object):  # type: ignore[no-untyped-def]
    bars = random_walk_bars(400, seed=17, vol=0.006, volume=Decimal("5000"))
    bt, _ = run_synthetic(tmp_path / name, bars, trial_id=name, **kw)  # type: ignore[arg-type]
    return analyze_path(bt.out_dir, reps=REPS, seed=3)


class TestE0:
    def test_buy_hold_hand_check_passes_on_the_harness(self, tmp_path: Path) -> None:
        bars = random_walk_bars(120, seed=3, vol=0.004, volume=Decimal("5000"))
        bt, _ = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default", trial_id="e0")
        run = RunArtifacts.load(bt.out_dir)
        r = e0_sanity(run, float(bars[-1].close))
        assert r.passed and r.values["gap_fraction_of_capital"] < 1e-6 and r.values["funding_events"] >= 10
        broken = e0_sanity(run, float(bars[-1].close) * 1.5)  # a wrong last price breaks the hand calculation
        assert broken.killed and "PnL differs" in broken.kill_reasons[0]
        assert json.dumps(r.to_dict())


class TestKillRules:
    def test_e1_frequency(self, tmp_path: Path) -> None:
        a = _analysis(tmp_path, "h1a")
        r = e1_frequency("leg_following", a, 100)
        assert r.killed and r.values["closed_trades"] < 100 and "4h then 15m" in r.notes[0]
        assert e1_frequency("leg_following", a, 1).passed

    def test_e2_costs(self, tmp_path: Path) -> None:
        a = _analysis(tmp_path, "h1a")
        r = e2_costs("leg_following", a, KILL_LEVELS)
        assert r.values["gross_sharpe"] >= r.values["net_sharpe"]
        if a.metrics.sharpe_naive <= 0:
            assert r.killed and any("≤ 0" in x for x in r.kill_reasons)
        strict = e2_costs("leg_following", a, {**KILL_LEVELS, "e2_gross_minus_net_sharpe_max": -1.0})
        assert strict.killed and any("gross − net" in x for x in strict.kill_reasons)

    def test_e3_funding(self, tmp_path: Path) -> None:
        bars = random_walk_bars(300, seed=3, vol=0.004, volume=Decimal("5000"))
        bt, _ = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default", trial_id="bh")
        a = analyze_path(bt.out_dir, reps=REPS)
        r = e3_funding("buy_hold", a, KILL_LEVELS)
        # always long with a positive synthetic rate: structurally on the paying side
        assert r.killed and r.values["paying_share"] == 1.0 and r.values["funding_usd"] > 0
        flat_bt, _ = run_synthetic(tmp_path / "f", bars, strategy="flat", variant="default", trial_id="flat")
        assert e3_funding("flat", analyze_path(flat_bt.out_dir, bootstrap=False), KILL_LEVELS).passed

    def test_e4_baselines(self, tmp_path: Path) -> None:
        bars = random_walk_bars(400, seed=17, vol=0.006, volume=Decimal("5000"))
        strat_bt, _ = run_synthetic(tmp_path / "s", bars, trial_id="s")
        bh_bt, _ = run_synthetic(tmp_path / "b", bars, strategy="buy_hold", variant="default", trial_id="b")
        dc_bt, _ = run_synthetic(tmp_path / "d", bars, strategy="donchian_20_55", variant="long_short", trial_id="d")
        a = analyze_path(strat_bt.out_dir, reps=REPS)
        baselines = {
            "buy_hold": analyze_path(bh_bt.out_dir, reps=REPS),
            "donchian_20_55": analyze_path(dc_bt.out_dir, reps=REPS),
        }
        r, diff = e4_baselines("leg_following", a, baselines, gate_thresholds(), reps=REPS, seed=1)
        assert diff is not None and r.values["sharpe_difference_ci_vs_donchian"] == [diff.lower, diff.upper]
        above = all(a.metrics.sharpe_naive > b.metrics.sharpe_naive for b in baselines.values())
        assert r.passed == (above and diff.lower > 0)
        missing, none = e4_baselines(
            "leg_following", a, {"buy_hold": baselines["buy_hold"]}, gate_thresholds(), reps=REPS, seed=1
        )
        assert missing.status == "not_evaluable" and none is None

    def test_e5_not_evaluable_with_the_stub(self, tmp_path: Path) -> None:
        r = e5_regimes("leg_following", _analysis(tmp_path, "h1a"), gate_thresholds())
        assert r.status == "not_evaluable" and r.values["unknown_share"] == 1.0 and "E-12b" in r.notes[0]

    def test_e7_uses_the_registry_count(self, tmp_path: Path) -> None:
        a = _analysis(tmp_path, "h1a")
        with TrialRegistry(tmp_path / "t.db") as reg:
            for i, s in enumerate((0.5, -0.3, 1.2, 0.1)):
                reg.register(_trial(f"x{i}", s, window=None))  # no window in the notes: the fallback scope applies
            r, dsr, inv, deflation = e7_significance(
                "leg_following",
                a,
                registry=reg,
                hypothesis_id="H1",
                thresholds=gate_thresholds(),
                inverted=None,
                decision_window_utc=VALIDATION_WINDOW,
            )
            assert dsr is not None and dsr.n_trials == 4 and r.values["registry_count"] == 4 and inv is None
            assert deflation.variance_scope == VARIANCE_SCOPE_FALLBACK and len(deflation.sharpes) == 4
            assert deflation.variance_trial_ids == ("x0", "x1", "x2", "x3") and deflation.family_count == 4
            assert r.values["deflation"] == deflation.to_dict() and deflation.n_trials_scope == N_TRIALS_SCOPE
            assert any(x.startswith("T10") for x in r.kill_reasons), "no inverted run: T10 cannot pass"
            r2, _, inv2, _ = e7_significance(
                "leg_following",
                a,
                registry=reg,
                hypothesis_id="H1",
                thresholds=gate_thresholds(),
                inverted=a,
                decision_window_utc=VALIDATION_WINDOW,
            )
            assert inv2 == a.sharpe_ci.lower if a.sharpe_ci else inv2 is None
            assert not any(x.startswith("T10: inverted-signal run not available") for x in r2.kill_reasons)

    def test_deflation_rules_r1_and_r2(self, tmp_path: Path) -> None:
        """R1: N counts every family's validation-reading trials; R2: V from the full-window trials across families."""
        short = {"start": "2025-03-01T00:00:00.000Z", "end": "2025-03-31T23:59:59.999Z"}
        with TrialRegistry(tmp_path / "t.db") as reg:
            reg.register(_trial("h1-full-a", 0.5))
            reg.register(_trial("h1-full-b", -0.3))
            reg.register(_trial("h1-full-c", 1.2))
            reg.register(_trial("h1-probe-a", 9.0, window=short))  # one-month probes count in N, not in V
            reg.register(_trial("h1-probe-b", -5.0, window=short))
            reg.register(_trial("hx-full", 0.1, hypothesis_id="HX"))  # another family's full-window trial
            reg.register(_trial("hx-train", 3.0, hypothesis_id="HX", reads_validation=False))  # never counted
            d = deflation_inputs(reg, "H1", VALIDATION_WINDOW)
            assert d.n_trials == 6 == reg.count_all() and d.n_trials_scope == N_TRIALS_SCOPE
            assert d.family_count == 5 == reg.count("H1")
            assert d.variance_scope == VARIANCE_SCOPE_FULL_WINDOW
            assert d.variance_trial_ids == ("h1-full-a", "h1-full-b", "h1-full-c", "hx-full")
            assert d.sharpes == (0.5, -0.3, 1.2, 0.1) and d.decision_window_utc == VALIDATION_WINDOW
            assert d.to_dict()["variance_sharpes"] == 4
            # with a single full-window trial the variance falls back to every validation-reading Sharpe
            with TrialRegistry(tmp_path / "one.db") as one:
                one.register(_trial("only-full", 0.5))
                one.register(_trial("probe", 4.0, window=short))
                fallback = deflation_inputs(one, "H1", VALIDATION_WINDOW)
                assert fallback.variance_scope == VARIANCE_SCOPE_FALLBACK and fallback.sharpes == (0.5, 4.0)
                assert fallback.n_trials == 2
            # a trial without a Sharpe (crashed before the statistics) counts in N but cannot enter V
            reg.register(
                TrialRecord(
                    trial_id="h1-crashed",
                    created_utc="2026-10-17T00:00:00Z",
                    hypothesis_id="H1",
                    strategy="bos_choch",
                    variant="leg_following",
                    params_json="{}",
                    config_hash="c",
                    data_manifest_hash="d",
                    git_sha="g",
                    split="validation",
                    cost_multiplier="1",
                    purpose="research",
                    status="failed",
                    reads_validation=True,
                    notes_json=json.dumps({"window_utc": VALIDATION_WINDOW}),
                )
            )
            again = deflation_inputs(reg, "H1", VALIDATION_WINDOW)
            assert again.n_trials == 7 and again.variance_trial_ids == d.variance_trial_ids


class TestPlateau:
    def test_known_values(self) -> None:
        grid = {(x, y, z): 1.0 for x in (2, 3, 4) for y in (2, 3, 4) for z in (3, 5, 7)}
        flat = plateau(grid, 0.3)
        assert flat.score == 1.0 and flat.max_adjacent_drop == 0.0 and flat.cliffs == ()
        grid[(3, 3, 5)] = 2.0  # one spike: mean = (26 + 2)/27, max = 2 → score 0.5185; each neighbour drop 0.5
        spiky = plateau(grid, 0.3)
        assert spiky.score == pytest.approx((26 + 2) / 27 / 2) and spiky.max_adjacent_drop == pytest.approx(0.5)
        assert len(spiky.cliffs) == 6 and spiky.best == (3, 3, 5)
        assert plateau({k: -1.0 for k in grid}, 0.3).score is None
        assert plateau({}, 0.3).score is None

    def test_adjacency_is_one_step_along_one_axis(self) -> None:
        grid = {(x, y, z): 0.0 for x in (2, 3, 4) for y in (2, 3, 4) for z in (3, 5, 7)}
        grid[(2, 2, 3)] = 1.0
        res = plateau(grid, 0.3)
        assert sorted(c[1] for c in res.cliffs) == [(2, 2, 5), (2, 3, 3), (3, 2, 3)]


class TestInvertedStrategy:
    def test_invert_direction_swaps_long_and_short(self) -> None:
        normal = BosChochStrategy("leg_following", "BTCUSDT")
        inverted = BosChochStrategy("leg_following", "BTCUSDT", {"invert_direction": True})
        assert inverted.strategy_id == "bos_choch/leg_following+inverted" and normal.strategy_id.endswith(
            "leg_following"
        )
        bars = random_walk_bars(3)
        from cts.core.types import Position, Regime, StructureSignal

        sig = StructureSignal(bars[1].close_time_ms, "BTCUSDT", "BOS+", 1, None, None, None)
        pos = Position.flat("BTCUSDT")
        for b in bars[:1]:
            normal.on_bar(b, None, Regime.UNKNOWN, pos)
            inverted.on_bar(b, None, Regime.UNKNOWN, pos)
        n = normal.on_bar(bars[1], sig, Regime.UNKNOWN, pos)
        i = inverted.on_bar(bars[1], sig, Regime.UNKNOWN, pos)
        assert n is not None and i is not None and n.target_direction == "long" and i.target_direction == "short"


# --------------------------------------------------------------------------------------
# the campaign on the committed March 2025 fixtures (one real validation month, offline)
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def offline_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("campaign")
    backfill.run_backfill(
        symbol="BTCUSDT",
        months=["2025-03"],
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=root / "data",
        state_dir=root / "state",
        today="2026-10-15",
        fetch=LocalFetcher(VISION_FIXTURES),
        report_path=root / "report.json",
        log=lambda _msg: None,
    )
    return root


def _campaign(root: Path, registry: TrialRegistry, **kw: object) -> Campaign:
    config = CampaignConfig(
        data_dir=root / "data",
        artifacts_dir=root / "artifacts",
        registry_path=root / "trials.db",
        warmup_bars=0,
        reps=60,
        seed=1,
        # the offline store holds March 2025 only: clamp the window to that month (inside the validation split)
        window_override=(parse_utc("2025-03-01"), parse_utc("2025-03-31T23:59:59.999Z")),
        log=lambda _msg: None,
        **kw,  # type: ignore[arg-type]
    )
    store = SilverStore(root / "data", splits=Splits.load())
    return Campaign(
        config,
        store=store,
        registry=registry,
        risk_limits=load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        sim_config=SimConfig(),
    )


def test_campaign_plan_budget_and_reuse(offline_root: Path) -> None:
    with TrialRegistry(offline_root / "trials.db") as reg:
        campaign = _campaign(offline_root, reg, run_grid="never", run_inverted="never")
        plan = campaign.planned_requests()
        assert len(plan) == 1 + 2 + 5 + 3 * 7 == 29
        assert [r.purpose for r in plan[:8]] == [
            "sanity",
            "research",
            "research",
            "baseline",
            "baseline",
            "baseline",
            "baseline",
            "baseline",
        ]
        assert sum(1 for r in plan if r.purpose == "cost_sensitivity") == 21
        assert len(campaign.grid_requests("leg_following")) == 27 and campaign.inverted_request(
            "leg_following"
        ).param_overrides == {"invert_direction": True}
        assert campaign.budget_check(plan) == 29
        # a nearly full family refuses the plan before any run
        for i in range(130):
            reg.register(
                TrialRecord(
                    trial_id=f"fill-{i}",
                    created_utc="2026-10-17T00:00:00Z",
                    hypothesis_id="H1",
                    strategy="x",
                    variant="y",
                    params_json="{}",
                    config_hash="c",
                    data_manifest_hash="d",
                    git_sha="g",
                    split="validation",
                    cost_multiplier="1",
                    purpose="probe",
                    status="completed",
                    reads_validation=True,
                )
            )
        with pytest.raises(ExperimentError, match="ceiling"):
            campaign.budget_check(plan)


def test_campaign_executes_e0_to_e7_on_one_month(offline_root: Path, hx_governed: tuple[Path, Path]) -> None:
    """Moved at E-60: the campaign runs on a validation month, and H1, its family, is decided, so under ``H1`` the
    harness refuses the first run of the plan and nothing is registered (pinned first). The campaign's mechanics, E0
    to E7 on 29 runs, their outputs and the reuse of completed trials, are exercised under the undecided test family
    ``HX`` (``CampaignConfig.hypothesis_id``); the plan, the thresholds and the kill levels are still read from H1's
    document, which the campaign takes from ``hypothesis_path`` and never hands to the harness.

    Moved at E-61: the harness resolves each run's governing document from its id, and a validation read needs that
    document frozen. Under an id with no document (``HY``) the first run is refused like H1's and nothing is
    registered (pinned second); the 29 runs are made under ``HX`` with the family map resolving it to the test
    family's frozen document (``hx_governed``: a copy of H1's that declares ``HX``, ceiling 150)."""
    root = offline_root / "exec"
    root.mkdir()
    (root / "data").symlink_to(offline_root / "data")
    with TrialRegistry(root / "trials.db") as reg:
        decided = _campaign(root, reg, run_grid="never", run_inverted="never")
        assert decided.config.hypothesis_id == "H1"
        with pytest.raises(DecidedFamilyError, match="trial 's4-e0-buy_hold' under family 'H1' is refused"):
            decided.execute()
        assert reg.count_all(all_splits=True) == 0 and decided.executed == [] and not (root / "artifacts").exists()
        ungoverned = _campaign(root, reg, run_grid="never", run_inverted="never", hypothesis_id="HY")
        with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_HY.md does not exist"):
            ungoverned.execute()
        assert reg.count_all(all_splits=True) == 0 and ungoverned.executed == []
        assert not (root / "artifacts").exists()
        assert trial_ceiling_for(UNDECIDED_ID, hx_governed[0]) == 150
        campaign = _campaign(root, reg, run_grid="never", run_inverted="never", hypothesis_id=UNDECIDED_ID)
        campaign.execute()
        assert reg.count(UNDECIDED_ID) == 29 and len(campaign.executed) == 29 and campaign.reused == []
        assert reg.count("H1") == 0
        ids = {r.id for r in campaign.results}
        assert ids == {"E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7"}
        e0 = next(r for r in campaign.results if r.id == "E0")
        assert e0.passed
        for variant in VARIANTS:
            rs = {r.id: r for r in campaign.results if r.variant == variant}
            assert rs["E1"].killed, "one month cannot hold 100 closed trades"
            assert rs["E5"].status == "not_evaluable" and rs["E6"].status == "skipped"
            assert any(x.startswith("T10") for x in rs["E7"].kill_reasons)
            gi = campaign.gate_inputs[variant]
            assert gi.trial_count == 29 and gi.plateau_score is None and gi.inverted_ci_lower is None
            assert set(gi.sharpe_by_multiplier) == {0.5, 1.0, 2.0, 3.0}
            assert set(gi.baseline_sharpes) == {b[0] for b in BASELINES}
            # rules R1 / R2: N across families; the one-month windows are not the full split, so V falls back
            assert gi.notes["n_trials_scope"] == N_TRIALS_SCOPE and gi.notes["family_count"] == 29
            assert gi.notes["variance_scope"] == VARIANCE_SCOPE_FALLBACK
            assert len(gi.notes["variance_trial_ids"]) == 29 and gi.notes["decision_window_utc"] == VALIDATION_WINDOW
            gate = evaluate_gate(gi)
            assert not gate.passed and gate.to_dict()["notes"]["variance_scope"] == VARIANCE_SCOPE_FALLBACK
        # the registry rows carry the E-19 statistics
        row = reg.get(campaign.runs["h1a-1x"].trial_id)
        assert row is not None and row.metrics is not None and "sharpe_naive" in row.metrics
        written = campaign.write(root / "artifacts" / "experiments")
        for eid in ("E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7"):
            payload = json.loads(written[eid].read_text())
            assert payload["experiment"] == eid and payload["results"]
        gi_loaded = GateInputs.load(written["gate_inputs_leg_following"])
        assert (
            gi_loaded.variant == "leg_following"
            and gi_loaded.closed_trades == campaign.gate_inputs["leg_following"].closed_trades
        )
        summary = written["summary"].read_text()
        assert (
            "## Decision per variant" in summary and "**KILL**" in summary and "E0 harness sanity: **PASS**" in summary
        )
        export = json.loads(written["registry_export"].read_text())
        assert len(export["trials"]) == 29
        # a second campaign on the same registry reuses every completed trial and spends none
        again = _campaign(root, reg, run_grid="never", run_inverted="never", hypothesis_id=UNDECIDED_ID)
        again.execute()
        assert again.executed == [] and len(again.reused) == 29 and reg.count(UNDECIDED_ID) == 29


def test_runner_dry_run_is_refused_under_the_decided_h1(offline_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Moved at E-60 (it was ``test_runner_dry_run``, exit 0 with the plan listed): the script runs H1's campaign on
    the validation split and nothing else, and H1 is decided, so the campaign, its dry run included, is refused before
    anything is loaded or planned. What the dry run printed is still pinned from the campaign itself: the plan of 29
    runs, its first id, and the registry's 39 H1 trials against the ceiling of 150."""
    rc = runner.main(
        [
            "--data-dir",
            str(offline_root / "data"),
            "--artifacts-dir",
            str(offline_root / "dry"),
            "--registry",
            str(offline_root / "dry.db"),
            "--dry-run",
        ]
    )
    captured = capsys.readouterr()
    assert rc == 2 and captured.out == ""
    assert captured.err.startswith(
        "refused: the campaign (every trial of its plan) under family 'H1' is refused: family H1 is decided FAIL "
        "(2026-10-17; its record: docs/decisions/gate_c.md)"
    )
    assert not (offline_root / "dry.db").exists() and not (offline_root / "dry").exists()
    with bootstrap_registry(offline_root / "dry.db") as reg:
        campaign = _campaign(offline_root, reg, run_grid="never", run_inverted="never")
        plan = campaign.planned_requests()
        assert len(plan) == 29 and campaign.budget_check(plan) == 29, "29 base runs, 29 new trials"
        first = plan[0]
        assert (first.trial_id, first.strategy, first.variant, first.purpose) == (
            "s4-e0-buy_hold",
            "buy_hold",
            "default",
            "sanity",
        )
        assert reg.count(campaign.config.hypothesis_id) == 39 and campaign.pre.trial_ceiling == 150, (
            "probes, Stage 4 trials, the audit benchmark and probe-h1-val (the orchestrator's 2026-10-24 probe) are "
            "counted"
        )
    assert not (offline_root / "dry" / "experiments").exists()


def test_run_request_ids_are_deterministic() -> None:
    r = RunRequest("h1a-1x", "bos_choch", "leg_following")
    assert r.trial_id == "s4-h1a-1x" and r.purpose == "research" and r.cost_multiplier == 1.0
    assert isinstance(ScriptedStrategy, type)
