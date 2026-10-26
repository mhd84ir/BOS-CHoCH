"""E-46: the H3 campaign runner on the carry fixture — the plan and its ids, the 18-point grid, the §9 order, the
harness refusals surfaced, the outputs and the gate on them; and the H3 kills on the fixture analyses."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.acceptance_gate as gate_cli
import scripts.experiments.run_h3_campaign as campaign_cli
from cts.analytics.h3 import analyze_h3_path
from cts.backtest.splits import ROOT, Splits, UnfrozenPreregistrationError
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import (
    H3_BASELINES,
    H3_VARIANTS,
    H3A,
    H3B,
    H3Campaign,
    H3CampaignConfig,
)
from cts.research.experiments import (
    ExperimentError,
    e1_activity_h3,
    e2_costs_h3,
    e3_funding_h3,
    e5_regimes_h3,
    e8_concentration,
    e9_delisting,
    kills_for_gate,
)
from cts.validation.gate import GateInputs, evaluate_gate, load_thresholds
from cts.validation.hypothesis_doc import load_preregistered
from cts.validation.registry import TrialRegistry
from tests.h3_helpers import h3_fixture_set, run_h3, write_h3_registry
from tests.test_portfolio_strategy_runs import h3_test_limits

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
REPS = 60


def _campaign(root: Path, registry: TrialRegistry, **kw: object) -> H3Campaign:
    ds, _ = h3_fixture_set()
    reg = write_h3_registry(root / "registry.csv", ds)
    settings: dict[str, object] = {
        "artifacts_dir": root / "artifacts",
        "registry_path": root / "trials.db",
        "symbols": ds.symbols,
        "start_ms": ds.start_ms,
        "end_ms": ds.end_ms,
        "split": "train",
        "hypothesis_id": "H3-dev",
        "warmup_bars": ds.warmup_bars,
        "trial_prefix": "t",
        "reps": REPS,
        "seed": 1,
        "baseline_cost_reruns": False,
        "log": lambda _msg: None,
    }
    settings.update(kw)
    config = H3CampaignConfig(**settings)  # type: ignore[arg-type]
    return H3Campaign(
        config,
        registry=registry,
        risk_limits=h3_test_limits(),
        sim_config=SimConfig(initial_equity_usd=Decimal(10_000)),
        data=ds,
        symbol_registry=reg,
        splits=Splits.load(),
    )


class TestPlan:
    def test_dry_run_lists_every_trial_with_deterministic_ids(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry)
            plan = c.plan()
        base = [r for r in plan if r.status != "conditional"]
        assert [r.trial_id for r in base[:7]] == [
            "t-h3a-1x",
            "t-h3b-1x",
            *(f"t-base-{b}-1x" for b in H3_BASELINES),
        ]
        assert [r.strategy for r in base[:2]] == [H3A, H3B] and all(r.status == "new" for r in base)
        assert sum(1 for r in base if r.stage == "cost") == 6, "0.5×, 2×, 3× of the two variants; baselines off"
        grid = [r for r in plan if r.stage == "grid"]
        assert len(grid) == 36 and len({r.trial_id for r in grid}) == 36
        h3b = [r for r in grid if r.strategy == H3B]
        q30 = json.loads(next(r.params for r in h3b if "q30" in r.trial_id))
        q20 = json.loads(next(r.params for r in h3b if "q20" in r.trial_id))
        assert q30["legs"] == {"entry_quantile": 0.3, "exit_quantile": 0.5}, "exit = min(2 × entry, 0.5)"
        assert q20["legs"] == {"entry_quantile": 0.2, "exit_quantile": 0.4}
        assert all(
            json.loads(r.params)["legs"]["exit_quantile"] == json.loads(r.params)["legs"]["entry_quantile"]
            for r in grid
            if r.strategy == H3A
        )
        assert {json.loads(r.params)["signal"]["lookback_days"] for r in grid} == {1, 3, 7}
        assert {json.loads(r.params)["universe"]["top_n"] for r in grid} == {20, 30, 40}
        assert [r.trial_id for r in plan if r.stage == "inverted"] == ["t-inv-h3a", "t-inv-h3b"]
        assert "t-h3a-1x" in [r.trial_id for r in plan] and all(r.to_dict()["trial_id"] for r in plan)

    def test_with_baseline_reruns_the_plan_is_the_documents_30(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, baseline_cost_reruns=True)
            assert len(c.planned_requests()) == 2 + 5 + 21
            assert len(c.grid_requests(H3A)) == 18 and c.pre.trial_ceiling == 80

    def test_a_looser_document_is_refused_before_anything_runs(self, tmp_path: Path) -> None:
        loose = tmp_path / "H3_loose.md"
        loose.write_text(
            H3_DOC.read_text(encoding="utf-8").replace(
                "  e2_gross_minus_net_sharpe_max: 0.5\n", "  e2_gross_minus_net_sharpe_max: 0.9\n"
            )
        )
        with TrialRegistry(tmp_path / "trials.db") as registry, pytest.raises(Exception, match="loosens"):
            _campaign(tmp_path, registry, hypothesis_path=loose)
        with TrialRegistry(tmp_path / "trials2.db") as registry, pytest.raises(ExperimentError, match="governs family"):
            _campaign(tmp_path, registry, hypothesis_id="H1")


class TestHarnessRefusalIsSurfaced:
    def test_a_validation_reading_window_under_the_draft_is_refused_by_the_harness(self, tmp_path: Path) -> None:
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)  # the fixture calendar inside the validation split
        reg = write_h3_registry(tmp_path / "registry.csv", ds)
        assert validation.start_ms <= ds.start_ms < ds.end_ms <= validation.end_ms
        config = H3CampaignConfig(
            artifacts_dir=tmp_path / "artifacts",
            registry_path=tmp_path / "trials.db",
            symbols=ds.symbols,
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            split="validation",
            hypothesis_id="H3-dev",
            warmup_bars=ds.warmup_bars,
            reps=REPS,
            log=lambda _msg: None,
        )
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = H3Campaign(
                config,
                registry=registry,
                risk_limits=h3_test_limits(),
                sim_config=SimConfig(initial_equity_usd=Decimal(10_000)),
                data=ds,
                symbol_registry=reg,
                splits=Splits.load(),
            )
            assert c.reads_validation and c.document_is_draft
            with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
                c.run(c.planned_requests()[0])
            assert registry.count_all() == 0 and registry.count("H3-dev") == 0, "nothing was registered"


@pytest.fixture(scope="module")
def executed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, H3Campaign, dict[str, Path]]:
    root = tmp_path_factory.mktemp("h3campaign")
    registry = TrialRegistry(root / "trials.db")
    c = _campaign(root, registry, run_grid="never", run_inverted="always")
    c.execute()
    written = c.write(root / "experiments_h3")
    return root, c, written


class TestExecution:
    def test_order_outputs_and_gate_inputs(self, executed: tuple[Path, H3Campaign, dict[str, Path]]) -> None:
        root, c, written = executed
        ids = [r.id for r in c.results]
        assert ids[:1] == ["E0"] and ids.index("E2") < ids.index("E1") < ids.index("E3") < ids.index("E8") < ids.index(
            "E9"
        )
        assert {r.variant for r in c.results if r.id == "E0"} >= {H3A, H3B}
        for key in ("E0", "E1", "E2", "E3", "E8", "E9", "runs", "summary", "registry_export"):
            assert key in written and written[key].is_file()
        assert c.registry.count_all() == 0, "a train-only window registers no validation-reading trial"
        assert c.registry.count_all(all_splits=True) == len(c.executed) and not c.reused
        survivors = [
            v
            for v in H3_VARIANTS.values()
            if all(r.passed for r in c.results if r.variant == v and r.id in ("E1", "E2", "E3", "E8", "E9"))
        ]
        if survivors:
            assert {"E4", "E5", "E6", "E7"} <= set(ids) and "base-market_ew-1x" in c.runs
            assert "t-inv-h3a" in c.executed or "t-inv-h3b" in c.executed
        for strategy, gi in c.gate_inputs.items():
            assert gi.variant == strategy and gi.full_book_decision_days is not None
            assert gi.max_drawdown_p95_fraction is not None and gi.max_drawdown_p95_fraction_returns is not None
            assert gi.kills and gi.notes["diagnostic_labels"] is not None and gi.notes["t9"] is not None
            assert gi.notes["window_utc"] == c.window_utc() and gi.notes["reads_validation"] is False
            assert "n_trials_scope" in gi.notes and "variance_scope" in gi.notes
            back = GateInputs.load(written[f"gate_inputs_{strategy}"])
            assert back.kills == gi.kills and back.full_book_decision_days == gi.full_book_decision_days
        summary = written["summary"].read_text()
        assert "H3 campaign" in summary and "rank_carry" in summary

    def test_spending_after_an_early_kill_is_a_train_only_development_setting(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]], tmp_path: Path
    ) -> None:
        root, c, _written = executed
        killed_early = [
            v
            for v in H3_VARIANTS.values()
            if any(r.killed for r in c.results if r.variant == v and r.id in ("E1", "E2", "E3", "E8", "E9"))
        ]
        assert killed_early, "the 40-day fixture cannot reach 500 closed symbol-trades"
        if len(killed_early) == len(H3_VARIANTS):
            assert "base-market_ew-1x" not in c.runs, "§9: nothing beyond the decision runs is spent without a survivor"
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)
        reg = write_h3_registry(tmp_path / "registry.csv", ds)
        config = H3CampaignConfig(
            artifacts_dir=tmp_path / "artifacts",
            registry_path=tmp_path / "trials.db",
            symbols=ds.symbols,
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            split="validation",
            hypothesis_id="H3-dev",
            warmup_bars=ds.warmup_bars,
            reps=REPS,
            spend_after_early_kill=True,
            log=lambda _msg: None,
        )
        with TrialRegistry(tmp_path / "trials.db") as registry:
            campaign = H3Campaign(
                config,
                registry=registry,
                risk_limits=h3_test_limits(),
                sim_config=SimConfig(initial_equity_usd=Decimal(10_000)),
                data=ds,
                symbol_registry=reg,
                splits=Splits.load(),
            )
            with pytest.raises(UnfrozenPreregistrationError):
                campaign.execute()  # the harness refuses the first decision run before the setting is ever reached

    def test_an_existing_run_can_be_adopted_for_a_label(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        root, c, _written = executed
        second = _campaign(root, c.registry, run_grid="never", trial_prefix="u")
        adopted = second.adopt("h3a-1x", c.runs["h3a-1x"].trial_id)
        assert adopted.trial_id == "t-h3a-1x" and second.run(second.planned_requests()[0]) is adopted
        assert next(r for r in second.plan() if r.trial_id == "t-h3a-1x").status == "adopted"
        assert second.budget_check(second.planned_requests()) == len(second.planned_requests()) - 1
        with pytest.raises(ExperimentError, match="at 1x"):
            second.adopt("h3a-2x", c.runs["h3a-1x"].trial_id)
        with pytest.raises(ExperimentError, match="not a label"):
            second.adopt("nope", c.runs["h3a-1x"].trial_id)
        with pytest.raises(ExperimentError, match="not a completed"):
            second.adopt("h3b-1x", "missing")

    def test_the_gate_script_evaluates_the_fixture_campaign(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        root, c, written = executed
        inputs = [str(written[f"gate_inputs_{s}"]) for s in c.gate_inputs]
        rc = gate_cli.main(
            [
                *(arg for p in inputs for arg in ("--inputs", p)),
                "--hypothesis",
                str(H3_DOC),
                "--hypothesis-id",
                "H3",
                "--artifacts-dir",
                str(root / "artifacts"),
                "--registry",
                str(root / "trials.db"),
                "--report",
                str(root / "gate.json"),
            ]
        )
        out = capsys.readouterr().out
        assert rc in (0, 1) and "family H3" in out and "GATE C" in out
        report = json.loads((root / "gate.json").read_text())
        assert report["consistency"]["consistent"] is True and report["family"] == "H3"
        for variant in report["variants"]:
            ids = [cr["id"] for cr in variant["criteria"]]
            assert {"T4", "T6", "T8", "T9", "E1", "E2", "E3", "E8", "E9"} <= set(ids)
            t4 = next(cr for cr in variant["criteria"] if cr["id"] == "T4")
            assert "full-book days" in t4["value"]

    def test_the_cli_dry_run_on_a_silver_store_lists_the_plan(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pytest.importorskip("polars")
        from cts.data.binance_vision import Dataset
        from tests.carry_fixtures import CARRY_SYMBOLS
        from tests.portfolio_helpers import write_bars, write_funding

        ds, _ = h3_fixture_set()
        data_dir = tmp_path / "data"
        for symbol, md in ds.data.items():
            write_bars(data_dir, md.bars)
            write_bars(data_dir, md.bars, dataset=Dataset.MARK_PRICE_KLINES)
            name = next(
                (n for n, _f, _q, _h, _r in CARRY_SYMBOLS if (n if n != "AAAUSDT" else "BTCUSDT") == symbol), None
            )
            hours = next(h for n, _f, _q, h, _r in CARRY_SYMBOLS if n == name)
            write_funding(data_dir, symbol, md.funding, hours)
        registry_csv = write_h3_registry(tmp_path / "registry.csv", ds).source_path
        assert registry_csv is not None
        listing = tmp_path / "symbols.txt"
        listing.write_text("\n".join(ds.symbols) + "\n", encoding="utf-8")
        rc = campaign_cli.main(
            [
                "--dry-run",
                "--data-dir",
                str(data_dir),
                "--symbols-file",
                str(listing),
                "--symbol-registry",
                str(registry_csv),
                "--universe",
                str(ROOT / "config" / "symbol_universe.csv"),
                "--start",
                "2020-03-11",
                "--end",
                "2020-04-19T23:59:59.999Z",
                "--warmup-bars",
                "1680",
                "--registry",
                str(tmp_path / "trials.db"),
                "--artifacts-dir",
                str(tmp_path / "art"),
                "--trial-prefix",
                "dry",
                "--no-baseline-cost-reruns",
            ]
        )
        out = capsys.readouterr().out
        assert rc == 0 and "dry-h3a-1x" in out and "dry-grid-h3b-l7n40q30" in out and "reads_validation=False" in out
        assert "draft document" in out and "13 base trials" in out
        refused = campaign_cli.main(
            [
                "--dry-run",
                "--data-dir",
                str(data_dir),
                "--symbols-file",
                str(listing),
                "--symbol-registry",
                str(registry_csv),
                "--universe",
                str(ROOT / "config" / "symbol_universe.csv"),
                "--start",
                "2024-02-01",
                "--end",
                "2024-02-10T23:59:59.999Z",
                "--registry",
                str(tmp_path / "trials2.db"),
                "--artifacts-dir",
                str(tmp_path / "art2"),
            ]
        )
        out2 = capsys.readouterr().out
        assert refused == 0 and "the harness will refuse" in out2, "a dry run only announces the refusal"


class TestKillsOnTheFixture:
    def test_every_kill_evaluates_on_the_fixture_analysis(self, tmp_path: Path) -> None:
        ds, _ = h3_fixture_set()
        bt, _ = run_h3(tmp_path, ds, "rank_carry_buffered", trial_id="kills")
        thresholds = load_thresholds(H3_DOC)
        h = analyze_h3_path(bt.out_dir, reps=REPS, seed=2, e9_share_level=0.25, funding_min_observations=5)
        results = [
            e2_costs_h3(H3B, h, thresholds.kill_levels),
            e1_activity_h3(H3B, h, thresholds),
            e3_funding_h3(H3B, h, thresholds.kill_levels),
            e8_concentration(H3B, h, thresholds.kill_levels),
            e9_delisting(H3B, h, thresholds.kill_levels),
            e5_regimes_h3(H3B, h, thresholds, thresholds.kill_levels),
        ]
        statuses = {r.id: r.status for r in results}
        assert statuses["E1"] == "kill", "40 decision days and a handful of trades cannot meet 100 days / 500 trades"
        assert all(s in ("pass", "kill", "not_evaluable") for s in statuses.values())
        assert results[4].values["forced_closed_symbols"] == ["HHHUSDT"]
        kills = kills_for_gate(results)
        assert set(kills) == {"E1", "E2", "E3", "E5", "E8", "E9"} and kills["E1"]["status"] == "kill"
        for r in results:
            assert json.dumps(r.to_dict())
        gi = GateInputs(
            variant=H3B,
            trial_id=h.trial_id,
            sharpe=h.analysis.metrics.sharpe_naive,
            sharpe_ci_lower=0.0,
            sharpe_ci_upper=0.0,
            closed_trades=h.closed_symbol_trades,
            actual_hours=h.analysis.metrics.hours,
            trial_count=38,
            sharpe_by_multiplier={1.0: 0.0},
            baseline_sharpes={},
            kills=kills,
            full_book_decision_days=h.full_book.full_book_days,
        )
        r = evaluate_gate(gi, thresholds)
        assert not r.passed and "E1" in [c.id for c in r.failing] and "T4" in [c.id for c in r.failing]

    def test_e5_rules_on_a_hand_built_analysis(self, tmp_path: Path) -> None:
        ds, _ = h3_fixture_set()
        bt, _ = run_h3(tmp_path, ds, "rank_carry", trial_id="e5")
        thresholds = load_thresholds(H3_DOC)
        h = analyze_h3_path(bt.out_dir, reps=REPS, seed=2, funding_min_observations=5)
        r = e5_regimes_h3(H3A, h, thresholds, thresholds.kill_levels)
        assert r.values["calendar_years"]["years"] == 1 and r.status in ("kill", "not_evaluable")
        assert (
            any("calendar years" in reason or "calendar years" in note for reason in r.kill_reasons for note in [""])
            or r.status == "kill"
        )
        pre = load_preregistered(H3_DOC)
        assert pre.calendar_years == (2021, 2022, 2023, 2024, 2025)
