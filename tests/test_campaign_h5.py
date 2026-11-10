"""E-54, E-55: family H5's specification in the campaign runner, on a draft copy of ``docs/HYPOTHESIS_H5.md``: the
spec's internal consistency, the plan and its ids, the volatility axis of the grid, E3 under H1's reading, the outputs,
the refusal of every adoption of another family's row (the user's decision of 2026-11-06), and the two flags that name
H5's risk and execution files. The document's own contents are ``tests/test_h5_preregistration.py``'s. Since E-57 the
document itself reads CLOSED and the runner refuses ``H5`` and ``H5-dev`` against it before planning; the draft copy
(``tests/h5_helpers.py``) has its CLOSED status phrase removed."""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.experiments.run_h3_campaign as campaign_cli
from cts.backtest.result import read_jsonl
from cts.backtest.splits import (
    ROOT,
    ClosedFamilyError,
    Splits,
    UnfrozenPreregistrationError,
    document_is_draft,
    guard_family_may_register,
)
from cts.config.loader import load_risk_limits
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import (
    COST_RERUNS,
    E3_READING_H1,
    FAMILY_SPECS,
    GRID_AXIS_LEG_QUANTILE,
    GRID_AXIS_VOLATILITY_LOOKBACK,
    H3_SPEC,
    H4_SPEC,
    H5_BASELINES,
    H5_DIAGNOSTIC_CI_BASELINE,
    H5_SPEC,
    H5_VARIANTS,
    H5A,
    H5B,
    H3Campaign,
    H3CampaignConfig,
    family_spec_for,
)
from cts.research.experiments import ExperimentError
from cts.strategies.catalog import is_portfolio_strategy, load_strategy, strategy_ids
from cts.validation.families import governing_paths
from cts.validation.hypothesis_doc import HypothesisDocumentError, load_preregistered, trial_ceiling_for
from cts.validation.registry import TrialRecord, TrialRegistry
from tests.h3_helpers import h3_fixture_set, write_h3_registry
from tests.h5_helpers import H5_DOC, draft_h5_document
from tests.test_portfolio_strategy_runs import h3_test_limits

H5_RISK = ROOT / "config" / "risk" / "h5.yaml"
H5_EXECUTION = ROOT / "config" / "execution" / "h5_research.yaml"
REPS = 60


def _campaign(root: Path, registry: TrialRegistry, **kw: object) -> H3Campaign:
    ds, _ = h3_fixture_set()
    settings: dict[str, object] = {
        "artifacts_dir": root / "artifacts",
        "registry_path": root / "trials.db",
        "symbols": ds.symbols,
        "start_ms": ds.start_ms,
        "end_ms": ds.end_ms,
        "split": "train",
        "hypothesis_path": draft_h5_document(root),
        "hypothesis_id": "H5-dev",
        "warmup_bars": ds.warmup_bars,
        "trial_prefix": "t",
        "reps": REPS,
        "seed": 1,
        "baseline_cost_reruns": False,
        "log": lambda _msg: None,
    }
    settings.update(kw)
    return H3Campaign(
        H3CampaignConfig(**settings),  # type: ignore[arg-type]
        registry=registry,
        risk_limits=h3_test_limits(),
        sim_config=SimConfig(initial_equity_usd=Decimal(10_000)),
        data=ds,
        symbol_registry=write_h3_registry(root / "registry.csv", ds),
        splits=Splits.load(),
    )


def _h3_row(c: H3Campaign, label: str, strategy: str, multiplier: float, **fields: object) -> TrialRecord:
    return TrialRecord(
        trial_id=f"h3r2-{label}",
        created_utc="2026-11-01T00:00:00.000Z",
        hypothesis_id="H3",
        strategy=strategy,
        variant="default",
        params_json="{}",
        config_hash="0" * 64,
        data_manifest_hash="0" * 64,
        git_sha="0" * 40,
        split="train",
        cost_multiplier=str(multiplier),
        purpose="baseline",
        status="running",
        reads_validation=False,
        symbol="SET",
        window_start_ms=c.config.start_ms,
        window_end_ms=c.config.end_ms,
        **fields,  # type: ignore[arg-type]
    )


def _register_h3_row(root: Path, registry: TrialRegistry, row: TrialRecord) -> None:
    """A completed row of family H3 with the headers adoption reads (``metrics.json``, ``config.json``, the equity)."""
    registry.register(row)
    registry.complete(row.trial_id, "completed", metrics={"sharpe_naive": 0.0})
    run_dir = root / "artifacts" / "runs" / row.trial_id
    run_dir.mkdir(parents=True)
    (run_dir / "metrics.json").write_text('{"initial_equity_usd": 10000}', encoding="utf-8")
    (run_dir / "config.json").write_text(
        json.dumps({"strategy": row.strategy, "cost_multiplier": row.cost_multiplier}), encoding="utf-8"
    )
    (run_dir / "equity.csv").write_text(
        "close_time_ms,equity_usd,cash_usd,fees_usd,funding_usd,realized_usd,unrealized_usd\n", encoding="utf-8"
    )


class TestSpec:
    def test_the_spec_is_consistent_in_itself(self) -> None:
        ids = strategy_ids()
        for strategy in (*H5_SPEC.variants.values(), *H5_SPEC.baselines):
            assert f"{strategy}/default" in ids and is_portfolio_strategy(strategy), strategy
            assert load_strategy(strategy).strategy == strategy, "a committed YAML per strategy"
        assert H5_SPEC.variants == H5_VARIANTS == {"h5a": "tsm_vol_scaled", "h5b": "tsm_vol_scaled_banded"}
        assert H5_SPEC.variant_labels == {H5A: "H5a", H5B: "H5b"}
        assert set(H5_SPEC.variants.values()) == set(H5_SPEC.variant_labels)
        assert not set(H5_SPEC.variants.values()) & set(H5_SPEC.baselines)
        # the user's decision of 2026-11-06: three baselines, all run at the H5 scale, nothing adopted
        assert H5_SPEC.baselines == H5_BASELINES == ("btc_buy_hold", "market_vol_targeted", "naive_tsm")
        assert H5_SPEC.adopt_from_families == () and H5_SPEC.adoptable_baselines == ()
        # the roles stand on H5's own baselines: E0's hand check and the comparable-risk passive exposure's CI
        assert H5_SPEC.e0_hand_check_baseline == "btc_buy_hold"
        assert H5_SPEC.diagnostic_ci_baseline == H5_DIAGNOSTIC_CI_BASELINE == "market_vol_targeted"
        assert {H5_SPEC.e0_hand_check_baseline, H5_SPEC.diagnostic_ci_baseline} <= set(H5_SPEC.baselines)
        assert H5_SPEC.e3_reading == E3_READING_H1
        assert H5_SPEC.default_trial_prefix == "h5" and H5_SPEC.grid_third_axis == GRID_AXIS_VOLATILITY_LOOKBACK
        assert H5_SPEC.document_name == "docs/HYPOTHESIS_H5.md" and H5_SPEC.output_dir_name == "experiments_h5"
        assert H5_SPEC.analysis_file_prefix == "h5_analysis"

    def test_it_is_registered_and_the_earlier_families_are_untouched(self) -> None:
        assert FAMILY_SPECS == {"H3": H3_SPEC, "H4": H4_SPEC, "H5": H5_SPEC}
        for spec in (H3_SPEC, H4_SPEC):
            assert spec.grid_third_axis == GRID_AXIS_LEG_QUANTILE and spec.adoptable_baselines == ()
            assert spec.diagnostic_ci_baseline == "market_ew"
        assert H3_SPEC.adopt_from_families == () and H4_SPEC.adopt_from_families == ("H3",)

    def test_the_spec_resolves_from_a_document_that_names_it(self, tmp_path: Path) -> None:
        pre = load_preregistered(draft_h5_document(tmp_path))
        assert family_spec_for(pre) is H5_SPEC and not pre.is_frozen
        assert pre.family_block["config_files"]["risk"] == "config/risk/h5.yaml"  # type: ignore[index]

    def test_a_document_that_disagrees_with_the_spec_is_refused(self, tmp_path: Path) -> None:
        wrong_variants = draft_h5_document(tmp_path / "v", ("h5b: tsm_vol_scaled_banded}", "h5b: rank_momentum}"))
        with pytest.raises(ExperimentError, match="names the variants"):
            family_spec_for(load_preregistered(wrong_variants))
        wrong_baselines = draft_h5_document(tmp_path / "b", (", config/strategies/naive_tsm.yaml]", "]"))
        with pytest.raises(ExperimentError, match="names the baselines"):
            family_spec_for(load_preregistered(wrong_baselines))


class TestWithAndWithoutADocument:
    """A family without a readable document stands as ``H5-dev`` stood until E-55's draft; the draft closes the gap."""

    def test_the_runner_refuses_a_document_it_cannot_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert governing_paths("H5-dev").document == H5_DOC and governing_paths("H5").document == H5_DOC
        rc = campaign_cli.main(["--dry-run", "--hypothesis-id", "H5-dev", "--hypothesis", str(tmp_path / "missing.md")])
        err = capsys.readouterr().err
        assert rc == 2 and err.startswith("refused: cannot read") and "missing.md" in err

    @pytest.mark.parametrize("hypothesis_id", ["H5-dev", "H5"])
    def test_the_runner_resolves_the_closed_document_from_the_id_and_refuses_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str
    ) -> None:
        """Moved at E-57: this dry run printed ``family H5-dev (draft document)`` and exited 0 while the code read the
        CLOSED status as a draft; it is now refused before anything is planned, and no registry is even opened."""
        (tmp_path / "data").mkdir()
        rc = campaign_cli.main(
            [
                "--dry-run",
                *("--hypothesis-id", hypothesis_id),
                *("--data-dir", str(tmp_path / "data")),
                *("--registry", str(tmp_path / "trials.db")),
                *("--artifacts-dir", str(tmp_path / "artifacts")),
            ]
        )
        captured = capsys.readouterr()
        assert rc == 2 and captured.out == "", "nothing was planned or listed"
        assert captured.err.startswith(
            f"refused: the campaign (every trial of its plan) under family {hypothesis_id!r}"
        )
        assert "HYPOTHESIS_H5.md is CLOSED" in captured.err and "docs/decisions/gate_c_h5.md" in captured.err
        assert "train-only included" in captured.err and "draft" not in captured.err
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()

    def test_the_campaign_class_refuses_a_missing_document(self, tmp_path: Path) -> None:
        with (
            TrialRegistry(tmp_path / "trials.db") as registry,
            pytest.raises(HypothesisDocumentError, match="cannot read"),
        ):
            _campaign(tmp_path, registry, hypothesis_path=tmp_path / "missing.md")

    def test_the_campaign_class_surfaces_the_closed_familys_refusal(self, tmp_path: Path) -> None:
        """E-57: the campaign builds on the closed document (it parses) and its first trial is refused by the harness
        before registration, train-only window included; the campaign surfaces the refusal and spends nothing."""
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, hypothesis_path=H5_DOC)
            assert c.spec is H5_SPEC and c.document_is_draft and not c.reads_validation
            with pytest.raises(ClosedFamilyError, match="train-only included"):
                c.execute()
            assert registry.count_all(all_splits=True) == 0, "nothing was registered"

    def test_a_family_without_a_document_runs_train_only_and_reads_no_validation(self, tmp_path: Path) -> None:
        """A train-only run of ``python -m cts.backtest`` under a family without a document is not stopped by any
        guard and has no ceiling, as ``H5-dev`` stood until E-55's draft; the test split stays locked throughout
        (``tests/test_splits*``).

        Moved at E-61 (it was ``test_the_harness_does_not_restrict_a_family_without_a_document``, and its third line
        admitted a validation read): that was the gap this test recorded as history, "the window-end discipline was
        manual, as for ``H4-dev`` before its draft existed (E-51's hand-over, item 5), until E-55's draft closed it".
        A validation read under no document is now refused in code, as under the draft of the next test."""
        missing = tmp_path / "missing.md"
        guard_family_may_register("H5-dev", missing, reads_validation=False)
        with pytest.raises(UnfrozenPreregistrationError, match=r"its governing document .*missing\.md does not exist"):
            guard_family_may_register("H5-dev", missing, reads_validation=True)
        assert trial_ceiling_for("H5-dev", missing) is None

    def test_a_draft_closes_the_gap(self, tmp_path: Path) -> None:
        draft = draft_h5_document(tmp_path)
        assert document_is_draft(draft)
        guard_family_may_register("H5-dev", draft, reads_validation=False)
        with pytest.raises(UnfrozenPreregistrationError, match="reads the validation split"):
            guard_family_may_register("H5-dev", draft, reads_validation=True)
        assert trial_ceiling_for("H5-dev", draft) == 60, "§9's ceiling"

    def test_a_validation_window_is_refused_through_the_runner_under_the_draft(self, tmp_path: Path) -> None:
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)
        config = H3CampaignConfig(
            artifacts_dir=tmp_path / "artifacts",
            registry_path=tmp_path / "trials.db",
            symbols=ds.symbols,
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            split="validation",
            hypothesis_path=draft_h5_document(tmp_path),
            hypothesis_id="H5-dev",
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
                symbol_registry=write_h3_registry(tmp_path / "registry.csv", ds),
                splits=Splits.load(),
            )
            assert c.reads_validation and c.document_is_draft
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H5"):
                c.execute()
            assert registry.count_all(all_splits=True) == 0, "nothing was registered"


class TestPlan:
    def test_the_plan_and_its_ids(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, trial_prefix="", baseline_cost_reruns=True)
            assert c.spec is H5_SPEC and c.config.trial_prefix == "h5" and c.document_is_draft
            plan = c.plan()
            requests = c.planned_requests()
        assert [r.trial_id for r in plan[:5]] == [
            "h5-h5a-1x",
            "h5-h5b-1x",
            *(f"h5-base-{b}-1x" for b in H5_BASELINES),
        ]
        assert len(requests) == (2 + 3) * (1 + len(COST_RERUNS))
        grid = [r for r in plan if r.stage == "grid"]
        assert len(grid) == 36 and len({r.trial_id for r in grid}) == 36, "18 points per variant"
        assert [r.trial_id for r in plan if r.stage == "inverted"] == ["h5-inv-h5a", "h5-inv-h5b"]

    def test_the_grids_third_axis_is_the_per_name_volatility_lookback(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry)
            grid = c.grid_requests(H5B)
            config = c.strategy_config(next(r for r in grid if r.label == "grid-h5b-l28n40v60"))
            assert [c._grid_third_coordinate(r.param_overrides) for r in grid[:2]] == [30, 60]
        assert len(grid) == 18 and {r.purpose for r in grid} == {"plateau"}
        assert {r.param_overrides["signal"]["lookback_days"] for r in grid} == {7, 14, 28}  # type: ignore[index]
        assert {r.param_overrides["universe"]["top_n"] for r in grid} == {20, 30, 40}  # type: ignore[index]
        assert {r.param_overrides["volatility"]["lookback_days"] for r in grid} == {30, 60}  # type: ignore[index]
        assert all("legs" not in r.param_overrides for r in grid), "a directional book has no leg quantile"
        params = config.params
        assert params["signal"] == {"lookback_days": 28, "skip_days": 1} and params["universe"]["top_n"] == 40  # type: ignore[index]
        assert params["volatility"] == {"lookback_days": 60, "annualisation_days": 365}
        assert params["band"] == {"z": 0.5}, "the band stays fixed"
        assert params["sizing"]["vol_target"]["lookback_days"] == 30, "the basket estimator stays at the YAML's value"  # type: ignore[index]

    def test_the_base_plan_spends_20_trials_before_any_grid(self, tmp_path: Path) -> None:
        """§9's arithmetic: two decision runs, their six cost re-runs, twelve baseline runs at the H5 scale, none
        adopted; 18 grid points per variant and one inverted run each stay conditional on survival."""
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, trial_prefix="", baseline_cost_reruns=True)
            plan = c.plan()
            assert c.budget_check(c.planned_requests()) == 20
        spent = [r for r in plan if r.status == "new"]
        assert len(spent) == 20 and not [r for r in plan if r.status == "adopted"]
        assert {r.strategy for r in spent} == {H5A, H5B, *H5_BASELINES}
        assert sum(r.stage == "decision" for r in spent) == 2
        assert sum(r.stage == "baseline" for r in spent) == 3
        assert sum(r.stage == "cost" for r in spent) == 15, "3 × (2 variants + 3 baselines): 6 + 9"
        assert all(r.stage in ("grid", "inverted") for r in plan if r.status == "conditional")
        assert not any(r.strategy in ("flat", "market_ew", "naive_carry") for r in plan), "not baselines of H5"

    def test_nothing_is_adopted_the_document_lists_no_adoption(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry)
            assert c.missing_adoptions() == [] and c.adoption_refusal() is None

    @pytest.mark.parametrize("baseline", H5_BASELINES)
    def test_no_baseline_can_stand_on_another_familys_row(self, tmp_path: Path, baseline: str) -> None:
        """H5 adopts nothing: a row of H3 is refused whatever it recorded, here one with no hashes at all."""
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry)
            label = f"base-{baseline}-1x"
            row = _h3_row(c, label, baseline, 1.0)
            _register_h3_row(tmp_path, registry, row)
            with pytest.raises(ExperimentError, match="another window or family"):
                c.adopt(label, row.trial_id)
            assert label not in c.runs and not c.other_family_rows

    def test_a_cli_adopt_of_an_h3_row_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """``--adopt`` of the committed row ``h3r2-base-btc_buy_hold-1x``, on its own window: the guard refuses it."""
        (tmp_path / "data").mkdir()
        run_dir = tmp_path / "artifacts" / "runs" / "h3r2-base-btc_buy_hold-1x"
        run_dir.mkdir(parents=True)
        (run_dir / "metrics.json").write_text('{"initial_equity_usd": 10000}', encoding="utf-8")
        (run_dir / "config.json").write_text(
            json.dumps({"strategy": "btc_buy_hold", "cost_multiplier": "1.0"}), encoding="utf-8"
        )
        (run_dir / "equity.csv").write_text(
            "close_time_ms,equity_usd,cash_usd,fees_usd,funding_usd,realized_usd,unrealized_usd\n", encoding="utf-8"
        )
        rc = campaign_cli.main(
            [
                "--dry-run",
                *("--hypothesis-id", "H5-dev"),
                *("--hypothesis", str(draft_h5_document(tmp_path))),
                *("--window", "decision"),
                *("--data-dir", str(tmp_path / "data")),
                *("--registry", str(tmp_path / "trials.db")),
                *("--artifacts-dir", str(tmp_path / "artifacts")),
                *("--adopt", "base-btc_buy_hold-1x=h3r2-base-btc_buy_hold-1x"),
            ]
        )
        err = capsys.readouterr().err
        assert rc == 2 and err.startswith("refused:") and "another window or family" in err

    def test_the_adoption_guard_still_compares_the_files_of_an_admitted_row(self, tmp_path: Path) -> None:
        """The guard of 2026-11-05 stays as it is (the user's decision of 2026-11-06): the campaign's own family may
        still stand a label on a row of its own, and a row made under H3's two files is refused under H5's."""
        risk = load_risk_limits(H5_RISK)
        execution = SimConfig.from_yaml(H5_EXECUTION)
        h3_risk = load_risk_limits(ROOT / "config" / "risk" / "h3.yaml").config_hash
        h3_execution = SimConfig.from_yaml(ROOT / "config" / "execution" / "h3_research.yaml").config_hash
        with TrialRegistry(tmp_path / "trials.db") as registry:
            ds, _ = h3_fixture_set()
            c = H3Campaign(
                H3CampaignConfig(
                    artifacts_dir=tmp_path / "artifacts",
                    registry_path=tmp_path / "trials.db",
                    symbols=ds.symbols,
                    start_ms=ds.start_ms,
                    end_ms=ds.end_ms,
                    split="train",
                    hypothesis_path=draft_h5_document(tmp_path),
                    hypothesis_id="H5-dev",
                    warmup_bars=ds.warmup_bars,
                    log=lambda _msg: None,
                ),
                registry=registry,
                risk_limits=risk,
                sim_config=execution,
                data=ds,
                symbol_registry=write_h3_registry(tmp_path / "registry.csv", ds),
                splits=Splits.load(),
            )
            row = dataclasses.replace(
                _h3_row(
                    c,
                    "base-btc_buy_hold-1x",
                    "btc_buy_hold",
                    1.0,
                    warmup_bars=ds.warmup_bars,
                    risk_config_hash=h3_risk,
                    execution_config_hash=h3_execution,
                    notes_json=json.dumps({"run_kind": "symbol_set", "symbols": list(ds.symbols)}),
                ),
                hypothesis_id="H5-dev",
            )
            _register_h3_row(tmp_path, registry, row)
            with pytest.raises(ExperimentError, match="risk_config_hash.*execution_config_hash"):
                c.adopt("base-btc_buy_hold-1x", row.trial_id)


@pytest.fixture(scope="module")
def executed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, H3Campaign, dict[str, Path]]:
    root = tmp_path_factory.mktemp("h5campaign")
    registry = TrialRegistry(root / "trials.db")
    c = _campaign(root, registry, run_grid="never", run_inverted="always", spend_after_early_kill=True)
    c.execute()
    return root, c, c.write(root / "experiments_h5")


class TestExecution:
    def test_order_outputs_and_the_familys_names(self, executed: tuple[Path, H3Campaign, dict[str, Path]]) -> None:
        _root, c, written = executed
        ids = [r.id for r in c.results]
        assert ids[0] == "E0" and ids.index("E2") < ids.index("E1") < ids.index("E3") < ids.index("E8") < ids.index(
            "E9"
        )
        for key in ("E0", "E1", "E2", "E3", "E4", "E5", "E7", "E8", "E9", "runs", "summary", "registry_export"):
            assert key in written and written[key].is_file()
        assert "h5_analysis_h5a-1x" in written and "h5_analysis_h5b-1x" in written
        assert "h5_analysis_base-naive_tsm-1x" in written and "h5_analysis_base-market_vol_targeted-1x" in written
        assert not any(k.startswith(("h3_analysis", "h4_analysis")) for k in written)
        summary = written["summary"].read_text(encoding="utf-8")
        assert summary.startswith("# H5 campaign (docs/HYPOTHESIS_H5.md §9) — summary")
        assert "H5a `tsm_vol_scaled`" in summary and "H5b `tsm_vol_scaled_banded`" in summary
        assert c.registry.count_all() == 0 and c.registry.count("H5-dev") == 0, "train-only: nothing counted"
        assert all(t.hypothesis_id == "H5-dev" and not t.reads_validation for t in c.registry.trials())

    def test_e0s_funding_identity_holds_on_every_strategy(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        _root, c, _written = executed
        e0 = [r for r in c.results if r.id == "E0" and r.variant in (H5A, H5B)]
        assert {r.variant for r in e0} == {H5A, H5B}
        runs = {H5A: "h5a-1x", H5B: "h5b-1x", "naive_tsm": "base-naive_tsm-1x"}
        for strategy, label in runs.items():
            r = c._e0_funding_identity(strategy, c.analyses[label])
            assert r.status == "pass" and r.values["funding_identity_mismatches"] == 0, strategy
            assert r.values["settlements_checked"] > 0, strategy
            assert all(t["ties_to_the_cent"] for t in r.values["tie_outs"]), strategy

    def test_e3_is_h1s_reading_and_t6_is_the_documents_set(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        _root, c, _written = executed
        e3 = [r for r in c.results if r.id == "E3"]
        assert {r.variant for r in e3} == {H5A, H5B} and all(r.values["reading"] == "h1" for r in e3)
        assert c.thresholds.baseline_superiority == ("market_vol_targeted", "naive_tsm")
        for r in (r for r in c.results if r.id == "E4"):
            assert set(r.values["baseline_sharpes"]) == set(H5_BASELINES)
        assert len(c.gate_inputs) == 2
        for inputs in c.gate_inputs.values():
            assert set(inputs.diagnostic_sharpe_diff_cis) == {"market_vol_targeted"}

    def test_the_full_book_rule_and_the_funding_regime(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        _root, c, _written = executed
        for label in ("h5a-1x", "h5b-1x", "base-naive_tsm-1x", "inv-h5a", "inv-h5b"):
            assert c.analyses[label].full_book.rule == "all_signalled", label
            assert c.analyses[label].funding_regime.median_key == "funding_per_day", label
        assert c.analyses["base-market_vol_targeted-1x"].full_book.rule == "no_legs"
        e1 = {r.variant: r for r in c.results if r.id == "E1"}
        assert e1[H5A].values["full_book_rule"] == "all_signalled" and e1[H5A].values["designed_leg_size"] == 0

    def test_the_inverted_run_flips_every_weight_of_the_first_decision(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        _root, c, _written = executed
        plain, inverted = c.runs["h5a-1x"], c.runs["inv-h5a"]
        first = next(a for a in read_jsonl(plain.path / "allocations.jsonl") if a.get("in_window") and a["weights"])
        flip = next(a for a in read_jsonl(inverted.path / "allocations.jsonl") if a.get("in_window") and a["weights"])
        assert flip["inverted"] is True and "inverted" not in first
        assert {s: Decimal(w) for s, w in flip["weights"].items()} == {
            s: -Decimal(w) for s, w in first["weights"].items()
        }

    def test_one_grid_point_runs_with_its_volatility_lookback(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        _root, c, _written = executed
        request = next(r for r in c.grid_requests(H5A) if r.label == "grid-h5a-l7n20v60")
        run = c.run(request)
        decisions = [a for a in read_jsonl(run.path / "allocations.jsonl") if a.get("in_window")]
        window = decisions[0]["volatility_window"]
        assert (window["end_day_ms"] - window["start_day_ms"]) == 60 * 86_400_000, "61 closes"
        assert run.config["params"]["volatility"]["lookback_days"] == 60
        assert c.registry.get(run.trial_id).purpose == "plateau"  # type: ignore[union-attr]


class TestCli:
    def _args(self, root: Path, *extra: str) -> list[str]:
        return [
            "--dry-run",
            *("--hypothesis-id", "H5-dev"),
            *("--hypothesis", str(draft_h5_document(root))),
            *("--data-dir", str(root / "data")),
            *("--registry", str(root / "trials.db")),
            *("--artifacts-dir", str(root / "artifacts")),
            *("--start", "2020-08-01", "--end", "2020-10-31T23:59:59.999Z", "--warmup-bars", "1680"),
            *extra,
        ]

    def test_the_dry_run_lists_the_familys_plan(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / "data").mkdir()
        rc = campaign_cli.main(self._args(tmp_path))
        out = capsys.readouterr().out
        assert rc == 0 and "family H5-dev (draft document)" in out and "reads_validation=False" in out
        assert "h5-h5a-1x" in out and "h5-h5b-1x" in out and "h5-base-naive_tsm-1x" in out
        assert "h5-base-market_vol_targeted-3x" in out and "h5-grid-h5b-l28n40v60" in out and "h5-inv-h5b" in out
        assert "20 base trials (20 new, 0 adopted)" in out and "36 grid and 2 inverted" in out
        assert "exchange step sizes off" in out and "rank_momentum" not in out
        assert "h5-base-flat" not in out and "h5-base-market_ew" not in out and "h5-base-naive_carry" not in out

    def test_the_flags_name_the_h5_files(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The default files are the document's §8.1 ``config_files``; the two flags name the same files explicitly."""
        (tmp_path / "data").mkdir()
        seen: dict[str, object] = {}
        real = campaign_cli.H3Campaign

        def capture(config: H3CampaignConfig, **kw: object) -> H3Campaign:
            seen.update(kw)
            return real(config, **kw)  # type: ignore[arg-type]

        monkeypatch.setattr(campaign_cli, "H3Campaign", capture)
        expected_risk = load_risk_limits(H5_RISK).config_hash
        expected_execution = SimConfig.from_yaml(H5_EXECUTION).config_hash
        args = self._args(tmp_path, "--risk-config", str(H5_RISK), "--execution-config", str(H5_EXECUTION))
        assert campaign_cli.main(args) == 0
        assert seen["risk_limits"].config_hash == expected_risk  # type: ignore[attr-defined]
        assert seen["sim_config"].config_hash == expected_execution  # type: ignore[attr-defined]
        assert seen["sim_config"].initial_equity_usd == Decimal(100_000)  # type: ignore[attr-defined]
        seen.clear()
        assert campaign_cli.main(self._args(tmp_path)) == 0, "the document's config_files names the same two files"
        assert seen["risk_limits"].config_hash == expected_risk  # type: ignore[attr-defined]
        assert seen["sim_config"].config_hash == expected_execution  # type: ignore[attr-defined]
        capsys.readouterr()

    def test_a_validation_window_is_flagged_under_the_draft(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "data").mkdir()
        args = self._args(tmp_path)
        args[args.index("--start") + 1] = "2024-02-01"
        args[args.index("--end") + 1] = "2024-02-10T23:59:59.999Z"
        assert campaign_cli.main(args) == 0
        out = capsys.readouterr().out
        assert "reads_validation=True" in out and "the harness will refuse" in out
