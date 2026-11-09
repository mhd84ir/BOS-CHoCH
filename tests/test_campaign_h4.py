"""E-52a: the family-aware campaign runner on family H4 (docs/HYPOTHESIS_H4.md) over the carry fixture — the spec
resolved from the document and cross-checked against it, the plan and its ids (E-53, the sheet's A2: H4a and the twin,
27 trials at most, no H4b trial), the 18-point grid, the draft lock surfaced, E3 under H1's reading, the full-book rule
from the strategy class, the inverted run, cross-family adoption of the twenty H3 rows, the outputs and the gate on
them; and that H3 resolves to the same plan as before.
2026-11-04: the funding regime of an H4 run is read from the universe's ``funding_per_day`` the momentum strategies
record, so E5's funding rule and T8's second family are evaluable (on this 110-day fixture they stay unlabelled for the
document's 250-observation minimum alone, as H3's do; ``tests/test_funding_regime_h4.py`` runs the long fixture)."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.acceptance_gate as gate_cli
import scripts.experiments.run_h3_campaign as campaign_cli
from cts.analytics.artifacts import RunArtifacts
from cts.analytics.decomposition import full_book_decision_days
from cts.analytics.h3 import analyze_h3_path
from cts.analytics.regimes import HIGH_FUNDING, LOW_FUNDING, UNKNOWN, funding_regime
from cts.backtest.result import read_jsonl
from cts.backtest.splits import ROOT, Splits, UnfrozenPreregistrationError, document_is_draft
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import (
    DEFAULT_TRIAL_PREFIX,
    DIAGNOSTIC_CI_BASELINE,
    E0_HAND_CHECK_BASELINE,
    E3_READING_H1,
    E3_READING_H3_RESTATED,
    FAMILY_SPECS,
    H3_BASELINES,
    H3_SPEC,
    H3_VARIANT_LABEL,
    H3_VARIANTS,
    H4_BASELINES,
    H4_SPEC,
    H4_VARIANTS,
    H4A,
    H4B,
    H3Campaign,
    H3CampaignConfig,
    family_spec_for,
)
from cts.research.experiments import ExperimentError, e3_funding, e3_funding_h1_reading, e3_funding_h3
from cts.validation.gate import GateInputs, load_thresholds
from cts.validation.hypothesis_doc import load_preregistered
from cts.validation.registry import TrialRecord, TrialRegistry
from tests.decided_helpers import runner_before_the_decisions
from tests.h3_helpers import h3_fixture_set, run_h3, write_h3_registry
from tests.test_portfolio_strategy_runs import h3_test_limits

H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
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
        "hypothesis_path": H4_DOC,
        "hypothesis_id": "H4-dev",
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


def _register_h3_baseline_rows(root: Path, registry: TrialRegistry, c: H3Campaign) -> dict[str, str]:
    """The twenty ``h3r2-base-*`` rows as a registry and an artifacts directory hold them (the headers only: adoption
    reads the row and the lazy part of the run), under family H3 on the campaign's window."""
    columns = "close_time_ms,equity_usd,cash_usd,fees_usd,funding_usd,realized_usd,unrealized_usd\n"
    adopted: dict[str, str] = {}
    for baseline in H3_BASELINES:
        for m in (0.5, 1.0, 2.0, 3.0):
            label, trial_id = f"base-{baseline}-{m:g}x", f"h3r2-base-{baseline}-{m:g}x"
            registry.register(
                TrialRecord(
                    trial_id=trial_id,
                    created_utc="2026-11-01T00:00:00.000Z",
                    hypothesis_id="H3",
                    strategy=baseline,
                    variant="default",
                    params_json="{}",
                    config_hash="0" * 64,
                    data_manifest_hash="0" * 64,
                    git_sha="0" * 40,
                    split="train",
                    cost_multiplier=str(m),
                    purpose="baseline",
                    status="running",
                    reads_validation=False,
                    symbol="SET",
                    window_start_ms=c.config.start_ms,
                    window_end_ms=c.config.end_ms,
                )
            )
            registry.complete(trial_id, "completed", metrics={"sharpe_naive": 0.0})
            run_dir = root / "artifacts" / "runs" / trial_id
            run_dir.mkdir(parents=True)
            (run_dir / "metrics.json").write_text('{"initial_equity_usd": 10000}', encoding="utf-8")
            (run_dir / "config.json").write_text(
                json.dumps({"strategy": baseline, "cost_multiplier": str(m)}), encoding="utf-8"
            )
            (run_dir / "equity.csv").write_text(columns, encoding="utf-8")
            adopted[label] = trial_id
    return adopted


def draft_copy_of_h4(tmp_path: Path) -> Path:
    """The H4 document with ``registered_utc`` set back to ``DRAFT``: the pre-freeze state, for the refusal test."""
    text = re.sub(
        r"^registered_utc: .*$", 'registered_utc: "DRAFT"', H4_DOC.read_text(encoding="utf-8"), count=1, flags=re.M
    )
    doc = tmp_path / "HYPOTHESIS_H4_draft.md"
    doc.write_text(text, encoding="utf-8")
    return doc


def _copy(tmp_path: Path, doc: Path, name: str, *pairs: tuple[str, str]) -> Path:
    text = doc.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    out = tmp_path / name
    out.write_text(text, encoding="utf-8")
    return out


class TestFamilySpec:
    def test_h3_and_h4_resolve_from_their_documents(self) -> None:
        h3 = family_spec_for(load_preregistered(H3_DOC))
        h4 = family_spec_for(load_preregistered(H4_DOC))
        assert h3 is H3_SPEC and h4 is H4_SPEC and FAMILY_SPECS["H3"] is H3_SPEC and FAMILY_SPECS["H4"] is H4_SPEC
        # H3's plan is the E-46 one, constant for constant
        assert h3.variants == H3_VARIANTS and h3.variant_labels == H3_VARIANT_LABEL and h3.baselines == H3_BASELINES
        assert h3.e0_hand_check_baseline == E0_HAND_CHECK_BASELINE == "btc_buy_hold"
        assert h3.diagnostic_ci_baseline == DIAGNOSTIC_CI_BASELINE == "market_ew"
        assert h3.e3_reading == E3_READING_H3_RESTATED and h3.default_trial_prefix == DEFAULT_TRIAL_PREFIX == "h3"
        assert h3.adopt_from_families == () and h3.output_dir_name == "experiments_h3" and h3.summary_notes == ()
        assert h3.analysis_file_prefix == "h3_analysis" and h3.document_name == "docs/HYPOTHESIS_H3.md"
        # H4's: the proposal's, with H4b killed on the burn-in grid (the sheet's A2)
        assert h4.variants == H4_VARIANTS == {"h4a": "rank_momentum"}
        assert h4.variant_labels == {H4A: "H4a"} and h4.baselines == H4_BASELINES
        assert len(h4.summary_notes) == 1 and H4B in h4.summary_notes[0] and "30.4 %" in h4.summary_notes[0]
        assert h4.baselines == (*H3_BASELINES, "naive_momentum")
        assert h4.e0_hand_check_baseline == "btc_buy_hold" and h4.diagnostic_ci_baseline == "market_ew"
        assert h4.e3_reading == E3_READING_H1 and h4.default_trial_prefix == "h4" and h4.adopt_from_families == ("H3",)
        assert h4.output_dir_name == "experiments_h4" and h4.analysis_file_prefix == "h4_analysis"

    def test_a_document_that_disagrees_with_its_spec_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ExperimentError, match="no campaign specification"):
            family_spec_for(
                load_preregistered(_copy(tmp_path, H4_DOC, "h9.md", ("hypothesis_family: H4", "hypothesis_family: H9")))
            )
        with pytest.raises(ExperimentError, match="names the variants"):
            family_spec_for(
                load_preregistered(
                    _copy(
                        tmp_path, H4_DOC, "v.md", ("strategies: {h4a: rank_momentum}", "strategies: {h4a: rank_carry}")
                    )
                )
            )
        with pytest.raises(
            ExperimentError, match="names the variants"
        ):  # the killed variant cannot come back unnoticed
            family_spec_for(
                load_preregistered(
                    _copy(
                        tmp_path,
                        H4_DOC,
                        "v2.md",
                        ("strategies: {h4a: rank_momentum}", f"strategies: {{h4a: rank_momentum, h4b: {H4B}}}"),
                    )
                )
            )
        with pytest.raises(ExperimentError, match="names the baselines"):
            family_spec_for(
                load_preregistered(_copy(tmp_path, H4_DOC, "b.md", (", config/strategies/naive_momentum.yaml]", "]")))
            )
        with pytest.raises(ExperimentError, match="T6 names"):
            family_spec_for(
                load_preregistered(
                    _copy(
                        tmp_path,
                        H4_DOC,
                        "t6.md",
                        (
                            "baseline_superiority: [market_ew, naive_momentum]",
                            "baseline_superiority: [market_ew, nope]",
                        ),
                    )
                )
            )
        with pytest.raises(ExperimentError, match="carries H3's E3 levels"):
            family_spec_for(
                load_preregistered(
                    _copy(
                        tmp_path,
                        H4_DOC,
                        "e3.md",
                        (
                            "  e3_paying_settlement_share_min: 0.5\n",
                            "  e3_paying_settlement_share_min: 0.5\n  e3_net_funding_received_min: 0.0\n"
                            "  e3_price_consumption_of_net_funding_max: 0.5\n",
                        ),
                    )
                )
            )
        with pytest.raises(ExperimentError, match="lacks the kill levels"):
            family_spec_for(
                load_preregistered(
                    _copy(
                        tmp_path,
                        H3_DOC,
                        "h3e3.md",
                        ("  e3_net_funding_received_min: 0.0\n", ""),
                        ("  e3_price_consumption_of_net_funding_max: 0.5\n", ""),
                    )
                )
            )


class TestPlan:
    def test_the_h4_plan_and_its_ids(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry)
            assert c.spec is H4_SPEC and c.pre.hypothesis_family == "H4" and not c.document_is_draft
            plan = c.plan()
        base = [r for r in plan if r.status != "conditional"]
        assert [r.trial_id for r in base[:7]] == ["t-h4a-1x", *(f"t-base-{b}-1x" for b in H4_BASELINES)]
        assert "t-base-naive_momentum-1x" in [r.trial_id for r in base] and len(base) == 1 + 6 + 3
        assert base[0].strategy == H4A and all(r.status == "new" for r in base)
        assert not any("h4b" in r.trial_id or r.strategy == H4B for r in plan), "H4b spends no trial (the sheet's A2)"
        grid = [r for r in plan if r.stage == "grid"]
        assert len(grid) == 18 and len({r.trial_id for r in grid}) == 18
        assert {json.loads(r.params)["signal"]["lookback_days"] for r in grid} == {7, 14, 28}
        assert {json.loads(r.params)["universe"]["top_n"] for r in grid} == {20, 30, 40}
        assert all("skip_days" not in json.loads(r.params)["signal"] for r in grid), "skip_days stays the YAML's 1"
        assert all(
            json.loads(r.params)["legs"]["exit_quantile"] == json.loads(r.params)["legs"]["entry_quantile"]
            for r in grid
        )
        assert "t-grid-h4a-l28n40q30" in [r.trial_id for r in grid]
        assert [r.trial_id for r in plan if r.stage == "inverted"] == ["t-inv-h4a"]
        inv = c.inverted_request(H4A)
        assert inv.param_overrides == {"invert_direction": True} and inv.purpose == "inverted_signal"

    def test_the_default_prefix_and_budget_are_the_familys(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, trial_prefix="", baseline_cost_reruns=True)
            assert c.config.trial_prefix == "h4" and c.plan()[0].trial_id == "h4-h4a-1x"
            assert len(c.planned_requests()) == 1 + 6 + 3 * 7 and c.pre.trial_ceiling == 60
            assert len(c.grid_requests(H4A)) == 18
        with TrialRegistry(tmp_path / "trials2.db") as registry, pytest.raises(ExperimentError, match="governs family"):
            _campaign(tmp_path, registry, hypothesis_id="H3-dev")

    def test_with_the_twenty_h3_rows_adopted_the_plan_spends_27_trials_at_most(self, tmp_path: Path) -> None:
        """The sheet's A2 and A3: H4a at 1×, the twin at 1×, three re-runs of each, the 18-point grid, one inverted run;
        the five H3 baselines at the four multipliers are adopted, so the labels resolve and nothing new is read."""
        with TrialRegistry(tmp_path / "trials.db") as registry:
            c = _campaign(tmp_path, registry, trial_prefix="", baseline_cost_reruns=True)
            adopted = _register_h3_baseline_rows(tmp_path, registry, c)
            for label, trial_id in adopted.items():
                c.adopt(label, trial_id)
            plan = c.plan()
            assert c.budget_check(c.planned_requests()) == 8
        assert len(adopted) == 20 and len(plan) == 20 + 27 and len(c.planned_requests()) == 28
        resolved = {r.trial_id: r for r in plan if r.status == "adopted"}
        assert set(resolved) == set(adopted.values()), "every adopted label stands on its h3r2-base row"
        spent = [r for r in plan if r.status != "adopted"]
        assert len(spent) == 27 and not any(r.purpose == "baseline" and r.strategy in H3_BASELINES for r in spent)
        assert [r.trial_id for r in spent[:2]] == ["h4-h4a-1x", "h4-base-naive_momentum-1x"]
        assert sum(r.stage == "cost" for r in spent) == 6
        assert sum(r.stage == "grid" for r in spent) == 18 and sum(r.stage == "inverted" for r in spent) == 1
        assert not any("h4b" in r.trial_id or r.strategy == H4B for r in plan)
        budget = c.pre.trial_budget
        assert len(spent) == budget["maximum"] and sum(r.status == "new" for r in spent) == budget["planned_total"]

    def test_a_validation_reading_window_is_refused_by_the_harness_under_the_draft(self, tmp_path: Path) -> None:
        """E-51 reported that nothing restricted H4-dev without a document; the draft closed it — through the runner
        (on a draft copy since the freeze)."""
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)
        reg = write_h3_registry(tmp_path / "registry.csv", ds)
        draft = draft_copy_of_h4(tmp_path)
        assert document_is_draft(draft) and not document_is_draft(H4_DOC)
        config = H3CampaignConfig(
            artifacts_dir=tmp_path / "artifacts",
            registry_path=tmp_path / "trials.db",
            symbols=ds.symbols,
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            split="validation",
            hypothesis_path=draft,
            hypothesis_id="H4-dev",
            warmup_bars=ds.warmup_bars,
            reps=REPS,
            spend_after_early_kill=True,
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
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H4"):
                c.execute()
            assert registry.count_all(all_splits=True) == 0, "nothing was registered"


@pytest.fixture(scope="module")
def executed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, H3Campaign, dict[str, Path]]:
    root = tmp_path_factory.mktemp("h4campaign")
    registry = TrialRegistry(root / "trials.db")
    c = _campaign(root, registry, run_grid="never", run_inverted="always", spend_after_early_kill=True)
    c.execute()
    written = c.write(root / "experiments_h4")
    return root, c, written


class TestExecution:
    def test_order_outputs_and_the_familys_names(self, executed: tuple[Path, H3Campaign, dict[str, Path]]) -> None:
        root, c, written = executed
        ids = [r.id for r in c.results]
        assert ids[:1] == ["E0"] and ids.index("E2") < ids.index("E1") < ids.index("E3") < ids.index("E8") < ids.index(
            "E9"
        )
        assert {r.variant for r in c.results if r.id == "E0"} >= {H4A}
        assert H4B not in {r.variant for r in c.results} and not any("h4b" in label for label in c.runs)
        for key in ("E0", "E1", "E2", "E3", "E4", "E5", "E7", "E8", "E9", "runs", "summary", "registry_export"):
            assert key in written and written[key].is_file()
        assert all(k.startswith("h4_analysis_") for k in written if "analysis" in k)
        assert "h4_analysis_h4a-1x" in written and "h4_analysis_base-naive_momentum-1x" in written
        assert not any(k.startswith("h3_analysis") for k in written)
        assert c.registry.count_all() == 0 and c.registry.count("H4-dev") == 0, "train-only: nothing counted"
        assert all(json.loads(t.notes_json)["exchange_step_sizes"] is False for t in c.registry.trials())
        assert all(t.hypothesis_id == "H4-dev" and not t.reads_validation for t in c.registry.trials())
        assert set(c.runs) >= {"h4a-1x", "base-naive_momentum-1x", "base-market_ew-1x", "inv-h4a"}
        summary = written["summary"].read_text()
        assert summary.startswith("# H4 campaign (docs/HYPOTHESIS_H4.md §9) — summary")
        assert "H4a `rank_momentum`" in summary and "| H4b" not in summary, "no row for the killed variant"
        assert H4_SPEC.summary_notes[0] in summary, "the burn-in kill is stated from the document, not recomputed"
        assert "H3 campaign" not in summary and "rank_carry" not in summary
        for strategy, gi in c.gate_inputs.items():
            assert gi.variant == strategy and gi.notes["variant_label"] == H4_SPEC.variant_labels[strategy]
            assert gi.notes["hypothesis_id"] == "H4-dev" and gi.notes["reads_validation"] is False
            assert set(gi.baseline_sharpes) == set(H4_BASELINES)
            assert gi.diagnostic_sharpe_diff_cis is not None and set(gi.diagnostic_sharpe_diff_cis) == {"market_ew"}
            assert gi.kills and gi.kills["E3"]["status"] in ("pass", "kill")
            back = GateInputs.load(written[f"gate_inputs_{strategy}"])
            assert back.kills == gi.kills and back.baseline_sharpes == gi.baseline_sharpes

    def test_e3_is_h1s_reading_and_e4_compares_against_the_documents_set(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        root, c, _written = executed
        e3s = [r for r in c.results if r.id == "E3"]
        assert len(e3s) == 1
        for r in e3s:
            assert r.title.startswith("Funding drag (H1's reading") and r.values["reading"] == "h1"
            assert "paying_share_min" in r.values and r.values["paying_share_min"] == 0.5
            assert not any(
                "net funding received" in reason or "consumes" in reason and "net funding" in reason
                for reason in r.kill_reasons
            )
            # the same verdict as H1's function on the plain analysis
            label = next(lab for lab, s in H4_VARIANTS.items() if s == r.variant)
            h = c.analyses[f"{label}-1x"]
            h1 = e3_funding(r.variant or "", h.analysis, c.kill_levels)
            assert h1.status == r.status and len(h1.kill_reasons) == len(r.kill_reasons)
            restated = e3_funding_h3(
                r.variant or "",
                h,
                {**c.kill_levels, "e3_net_funding_received_min": 0.0, "e3_price_consumption_of_net_funding_max": 0.5},
            )
            assert restated.id == "E3", "H3's restatement still evaluates; the H4 campaign does not use it"
        e4s = [r for r in c.results if r.id == "E4"]
        assert len(e4s) == 1
        for r in e4s:
            assert set(r.values["baseline_sharpes"]) == set(H4_BASELINES)
            assert c.thresholds.baseline_superiority == ("market_ew", "naive_momentum")
            assert c.thresholds.sharpe_difference_ci_excludes_zero_vs == "naive_momentum"
            diff = r.values["sharpe_difference_ci_vs_donchian"]  # the H1 function's key; the baseline is the document's
            assert diff is None or len(diff) == 2

    def test_the_full_book_rule_comes_from_the_strategy_class(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]], tmp_path: Path
    ) -> None:
        root, c, _written = executed
        assert c.analyses["h4a-1x"].full_book.rule == "exactly_k_per_leg"
        assert c.analyses["base-market_ew-1x"].full_book.rule == "no_legs"
        assert c.analyses["inv-h4a"].full_book.rule == "exactly_k_per_leg", "the +inverted id is parsed"
        # H4b is no variant of the plan (the sheet's A2); its class still says it is buffered (E-51 item 3)
        ds, _ = h3_fixture_set()
        bt, _ = run_h3(tmp_path, ds, H4B, trial_id="h4b-rule", hypothesis_id="H4-dev")
        run = RunArtifacts.load(bt.out_dir)
        assert run.strategy_id.startswith("rank_momentum_buffered/")
        assert full_book_decision_days(run).rule == "at_least_k_per_leg"
        assert full_book_decision_days(run, at_least=False).rule == "exactly_k_per_leg"

    def test_the_inverted_run_flips_every_weight_of_the_first_decision(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        root, c, _written = executed
        for label, inv_label in (("h4a-1x", "inv-h4a"),):
            plain, inverted = c.runs[label], c.runs[inv_label]
            # config.json records the configured id (no suffix, as for H3); the override and the records carry the flag
            assert inverted.strategy_id == plain.strategy_id and "invert_direction" not in plain.config["params"]
            assert inverted.config["params"]["invert_direction"] is True
            first = next(a for a in read_jsonl(plain.path / "allocations.jsonl") if a.get("in_window") and a["weights"])
            first_inv = next(
                a for a in read_jsonl(inverted.path / "allocations.jsonl") if a.get("in_window") and a["weights"]
            )
            assert first_inv["inverted"] is True and "inverted" not in first
            assert first_inv["short_leg"] == first["short_leg"] and first_inv["long_leg"] == first["long_leg"]
            assert {s: Decimal(w) for s, w in first_inv["weights"].items()} == {
                s: -Decimal(w) for s, w in first["weights"].items()
            }
        e7 = [r for r in c.results if r.id == "E7"]
        assert len(e7) == 1 and all("inverted" in json.dumps(r.values) for r in e7)

    def test_the_funding_regime_of_an_h4_run_is_read_from_the_universe_record(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]]
    ) -> None:
        """E5 was `not_evaluable` and T8 `not_evaluated` on every H4 run for a structural reason (E-52a); the momentum
        strategies now record the universe's funding per day and the analytics read it, so the only thing that keeps
        this fixture unlabelled is the document's 250-observation minimum — exactly as for the H3 campaign on it."""
        root, c, written = executed
        for label in ("h4a-1x", "base-naive_momentum-1x", "inv-h4a"):
            fr = c.analyses[label].funding_regime
            assert fr.median_key == "funding_per_day" and fr.min_observations == 250
            observed = [d for d in fr.decisions if d.universe_median_signal_per_day is not None]
            assert len(observed) > 100 and all(d.trailing_observations < 250 for d in fr.decisions)
            assert fr.counts()[UNKNOWN] == len(fr.in_window), "unlabelled for the count alone on 110 days"
        for label in ("base-market_ew-1x", "base-btc_buy_hold-1x"):
            fr = c.analyses[label].funding_regime
            assert fr.median_key == "signal_per_day" and "median_key" not in fr.to_dict(), "no observation: H3's shape"
        e5 = {r.variant: r for r in c.results if r.id == "E5"}
        assert set(e5) == {H4A}
        for r in e5.values():
            assert r.status in ("kill", "not_evaluable"), "the years rule may kill on one calendar year"
            assert any(note.startswith("funding regimes: 0 labelled") for note in r.values["not_evaluable"])
            assert not any("funding" in reason for reason in r.kill_reasons)
            assert r.values["funding_regime_counts"][UNKNOWN] > 0
        # the same runs label both regimes once the minimum fits the fixture
        for label in ("h4a-1x", "base-naive_momentum-1x"):
            short = funding_regime(RunArtifacts.load(c.runs[label].path), min_observations=5)
            assert short.counts()[UNKNOWN] == 0 and short.median_key == "funding_per_day"
            labelled = {d.label for d in short.decisions} - {UNKNOWN}
            assert labelled and labelled <= {HIGH_FUNDING, LOW_FUNDING}
        # the analysis file written by the campaign says where m_d came from
        analysis = json.loads(written["h4_analysis_h4a-1x"].read_text(encoding="utf-8"))
        assert analysis["funding_regime"]["median_key"] == "funding_per_day"
        assert (
            "median_key"
            not in json.loads(written["h4_analysis_base-market_ew-1x"].read_text(encoding="utf-8"))["funding_regime"]
        )
        for gi in c.gate_inputs.values():
            assert gi.funding_regime_sharpes is None, "T8's second family: no labelled regime on 110 days (the count)"

    def test_adoption_across_families_follows_the_spec(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]], tmp_path: Path
    ) -> None:
        root, c, _written = executed
        # an H3-dev campaign on the same fixture: its market_ew row may be adopted by H4 (H4 adopts H3's baselines)
        h3 = _campaign(
            root, c.registry, hypothesis_path=H3_DOC, hypothesis_id="H3-dev", trial_prefix="u", run_grid="never"
        )
        ew = h3.run(next(r for r in h3.planned_requests() if r.label == "base-market_ew-1x"))
        assert c.registry.get(ew.trial_id) is not None and ew.trial_id == "u-base-market_ew-1x"
        h4 = _campaign(root, c.registry, trial_prefix="w", run_grid="never")
        adopted = h4.adopt("base-market_ew-1x", ew.trial_id)
        assert adopted.trial_id == ew.trial_id
        assert next(r for r in h4.plan() if r.trial_id == ew.trial_id).status == "adopted"
        # analysing an adopted row of another family leaves it as stored: the bootstrap restores those rows from their
        # committed file and refuses one whose content differs, so a write here would refuse every later bootstrap
        stored = c.registry.get(ew.trial_id)
        assert stored is not None and h4.other_family_rows == {ew.trial_id}
        h4.analyze("base-market_ew-1x")
        assert c.registry.get(ew.trial_id) == stored, "not even updated_utc moves"
        assert c.registry.import_historical([stored]) == 0, "the re-import of the bootstrap accepts it"
        # a row of the campaign's own family still takes the statistics (rule R2)
        own = c.registry.get(c.runs["h4a-1x"].trial_id)
        assert own is not None and own.metrics is not None and "sharpe_naive" in own.metrics
        assert not c.other_family_rows
        with pytest.raises(ExperimentError, match="another window or family"):
            h3.adopt("base-naive_carry-1x", c.runs["base-naive_carry-1x"].trial_id)  # H3 adopts nothing from H4
        with pytest.raises(ExperimentError, match="is market_ew at 1x, the plan's 'h4a-1x' is rank_momentum"):
            h4.adopt("h4a-1x", ew.trial_id)
        with pytest.raises(ExperimentError, match="not a label"):
            h4.adopt("base-naive_nothing-1x", ew.trial_id)

    def test_the_gate_script_evaluates_the_h4_campaign(
        self, executed: tuple[Path, H3Campaign, dict[str, Path]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        root, c, written = executed
        inputs = [str(written[f"gate_inputs_{s}"]) for s in c.gate_inputs]
        rc = gate_cli.main(
            [
                *(arg for p in inputs for arg in ("--inputs", p)),
                "--hypothesis",
                str(H4_DOC),
                "--hypothesis-id",
                "H4",
                "--artifacts-dir",
                str(root / "artifacts"),
                "--registry",
                str(root / "trials.db"),
                "--report",
                str(root / "gate.json"),
            ]
        )
        out = capsys.readouterr().out
        assert rc in (0, 1) and "family H4" in out and "GATE C" in out
        # a variant whose Sharpe is not positive has an infinite MinBTL, written as "inf": T11 reads it back and fails
        # instead of crashing the script (found on this fixture, E-52a)
        loaded = [GateInputs.load(p) for p in inputs]
        assert all(isinstance(gi.min_backtest_length_hours, float) for gi in loaded)
        report = json.loads((root / "gate.json").read_text())
        assert report["consistency"]["consistent"] is True and report["family"] == "H4"
        assert "e3_net_funding_received_min" not in report["kill_levels"]
        assert report["kill_levels"]["e3_paying_settlement_share_min"] == 0.5
        for variant in report["variants"]:
            ids = [cr["id"] for cr in variant["criteria"]]
            assert {"T4", "T6", "T8", "T9", "E1", "E2", "E3", "E8", "E9"} <= set(ids)
            t6 = next(cr for cr in variant["criteria"] if cr["id"] == "T6")
            assert "naive_momentum" in t6["threshold"] and "naive_carry" not in t6["threshold"]


class TestE3ReadingOnTheFixture:
    def test_h1s_reading_on_an_h4b_run(self, tmp_path: Path) -> None:
        ds, _ = h3_fixture_set()
        bt, _ = run_h3(tmp_path, ds, "rank_momentum_buffered", trial_id="e3h1", hypothesis_id="H4-dev")
        thresholds = load_thresholds(H4_DOC)
        h = analyze_h3_path(bt.out_dir, reps=REPS, seed=2, e9_share_level=0.25, funding_min_observations=5)
        r = e3_funding_h1_reading(H4B, h, thresholds.kill_levels)
        assert r.id == "E3" and r.status in ("pass", "kill") and r.values["reading"] == "h1"
        assert r.values["funding_received_usd"] >= 0 and r.values["funding_paid_usd"] >= 0
        assert json.dumps(r.to_dict())
        # without the document's level the function falls back to H1's constant 0.5
        bare = e3_funding_h1_reading(H4B, h, {"e3_funding_share_of_gross_pnl_max": 0.5})
        assert bare.values["paying_share_min"] == 0.5 and bare.status == r.status
        # a stricter paying-share level can only add a kill, never remove one
        strict = e3_funding_h1_reading(H4B, h, {**thresholds.kill_levels, "e3_paying_settlement_share_min": 0.0})
        assert len(strict.kill_reasons) >= len(r.kill_reasons)
        assert h.full_book.rule == "at_least_k_per_leg"


class TestCli:
    def test_the_dry_run_resolves_the_family_from_the_id(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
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
        common = [
            "--dry-run",
            "--data-dir",
            str(data_dir),
            "--symbols-file",
            str(listing),
            "--symbol-registry",
            str(registry_csv),
            "--universe",
            str(ROOT / "config" / "symbol_universe.csv"),
            "--registry",
            str(tmp_path / "trials.db"),
            "--artifacts-dir",
            str(tmp_path / "art"),
            "--no-baseline-cost-reruns",
        ]
        # a development run takes its own trial prefix: since Gate C of H4 (2026-11-04) every fresh registry holds the
        # completed decision-window row h4-h4a-1x, which a plan under the default prefix h4 would meet and, without that
        # run's artifacts, be refused (C1); the H4-dev ids below are h4dev-*
        dev = ["--hypothesis-id", "H4-dev", "--trial-prefix", "h4dev"]
        rc = campaign_cli.main(
            [
                *common,
                *dev,
                "--start",
                "2020-03-11",
                "--end",
                "2020-04-19T23:59:59.999Z",
                "--warmup-bars",
                "1680",
            ]
        )
        out = capsys.readouterr().out
        assert rc == 0 and "family H4-dev (frozen document)" in out and "reads_validation=False" in out
        assert "h4dev-h4a-1x" in out and "h4dev-base-naive_momentum-1x" in out and "h4dev-grid-h4a-l28n40q30" in out
        assert "h4dev-inv-h4a" in out and "10 base trials" in out and "/ ceiling 60" in out and "h4b" not in out
        assert "exchange step sizes off" in out and "rank_carry" not in out
        # a validation-reading window. Moved at E-60: the frozen document admitted it and a draft copy's dry run said
        # the harness would refuse it. H4 is decided FAIL, so the runner refuses both before anything is planned, the
        # copy included (the id is what binds) ...
        validation = ["--start", "2024-02-01", "--end", "2024-02-10T23:59:59.999Z"]
        draft = ["--hypothesis", str(draft_copy_of_h4(tmp_path))]
        for extra in ([], draft):
            rc2 = campaign_cli.main([*common, *dev, *extra, *validation])
            captured = capsys.readouterr()
            assert rc2 == 2 and captured.out == ""
            assert captured.err.startswith(
                "refused: the campaign (every trial of its plan) under family 'H4-dev' is refused: family H4 is "
                "decided FAIL (2026-11-04; its record: docs/decisions/gate_c_h4.md)"
            )
        # ... and the two listings are read from the runner as it ran before the decision (its pre-plan check
        # stubbed; a dry run registers nothing, and the harness's guard is untouched)
        with monkeypatch.context() as before:
            runner_before_the_decisions(before, campaign_cli)
            rc2 = campaign_cli.main([*common, *dev, *validation])
            out2 = capsys.readouterr().out
            assert rc2 == 0 and "reads_validation=True" in out2 and "the harness will refuse" not in out2
            rc2 = campaign_cli.main([*common, *dev, *draft, *validation])
            out2 = capsys.readouterr().out
            assert rc2 == 0 and "(draft document)" in out2 and "the harness will refuse" in out2
        # --hypothesis naming another family's document than the id's is refused
        rc3 = campaign_cli.main([*common, *dev, "--hypothesis", str(H3_DOC)])
        err = capsys.readouterr().err
        assert rc3 == 2 and "governs family H3" in err
        # H3 by default: the same plan as before (prefix h3, the H3 document)
        rc4 = campaign_cli.main(
            [*common, "--start", "2020-03-11", "--end", "2020-04-19T23:59:59.999Z", "--warmup-bars", "1680"]
        )
        out4 = capsys.readouterr().out
        assert rc4 == 0 and "frozen document" in out4 and "h3-h3a-1x" in out4 and "13 base trials" in out4
        assert re.search(r"h3-grid-h3b-l7n40q30", out4)
