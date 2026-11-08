"""E-55, E-56: docs/HYPOTHESIS_H5.md (closed before its freeze, 2026-11-07) parses, governs H5 and H5-dev, is never
looser than H1, carries H3's windows, costs, regimes and thresholds with T6's and T13's baselines named for the family,
and matches the configuration files.

The document was never frozen (``registered_utc`` unset): the tests pin the family map, the ceiling (60), the budget
from ``N`` = 88, the status and the lock it puts on the family, the agreement of the three strategy YAMLs with
``primary_params`` and of ``config/risk/h5.yaml`` with ``h5.envelope``, the E3 reading (H1's) and the baseline decision
of 2026-11-06 (three, all run at the H5 scale, nothing adopted). No decision-window number exists. E-56 (the sheet's A2,
option (i)) closed the family: the CLOSED status, the record ``docs/decisions/gate_c_h5.md``, the 69 train-only rows and
``count_all()`` 88 are pinned here. Until E-57 the code read the unfrozen text as a draft (a validation-reading H5 trial
refused, a train-only one admitted); since E-57 it reads the status line as CLOSED, and no trial at all, train-only
included, is registered under ``H5`` or ``H5-dev``. What a draft H5 document admits is pinned on a draft copy
(``tests/h5_helpers.py``), as H4's lock is since its freeze.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.experiments.run_h3_campaign as campaign_cli
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    ROOT,
    STATUS_CLOSED,
    STATUS_DRAFT,
    ClosedFamilyError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    check_test_unlock,
    document_is_draft,
    document_status,
    guard_family_may_register,
)
from cts.config.loader import PHASE2_RISK_LIMIT_KEYS, load_risk_limits
from cts.execution.sim import SimConfig
from cts.research.campaign_h3 import H5_BASELINES, H5_SPEC, family_spec_for
from cts.strategies.catalog import load_strategy
from cts.validation.families import governing_paths
from cts.validation.gate import GATE_CONSTANTS, KILL_LEVELS, GateError, load_thresholds, looser_than_h1
from cts.validation.hypothesis_doc import Preregistered, load_preregistered, trial_ceiling_for
from cts.validation.registry import (
    TrialRegistry,
    bootstrap_registry,
    preregistration_record_files,
    registered_trial_files,
)
from tests.h3_helpers import h3_fixture_set, write_h3_registry
from tests.h5_helpers import draft_h5_document
from tests.test_portfolio_harness import set_spec
from tests.test_portfolio_strategy_runs import h3_test_limits

H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"
H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H5_RECORD = ROOT / "config" / "preregistration_h5.json"
H5_RISK = ROOT / "config" / "risk" / "h5.yaml"
H5_EXECUTION = ROOT / "config" / "execution" / "h5_research.yaml"
H5_DEV_ROWS = ROOT / "config" / "registered_trials_h5_dev.json"
H5_GATE_C = ROOT / "docs" / "decisions" / "gate_c_h5.md"
BURN_IN_END_MS = 1_612_137_599_999  # 2021-01-31T23:59:59.999Z
H3_ONLY_E3_KEYS = ("e3_net_funding_received_min", "e3_price_consumption_of_net_funding_max")


@pytest.fixture(scope="module")
def pre() -> Preregistered:
    return load_preregistered(H5_DOC)


@pytest.fixture(scope="module")
def h4() -> Preregistered:
    return load_preregistered(H4_DOC)


class TestParsesAndGoverns:
    def test_family_ceiling_budget_and_the_status_of_a_document_never_frozen(self, pre: Preregistered) -> None:
        assert pre.hypothesis_family == "H5"
        assert pre.registered_utc == "DRAFT" and not pre.is_frozen, "the closure left registered_utc unset (E-56)"
        assert document_status(H5_DOC) == STATUS_CLOSED, "moved at E-57 from STATUS_DRAFT: the code reads CLOSED now"
        assert document_is_draft(H5_DOC), "a closed document never unlocks the test split, as a draft does not"
        assert pre.trial_ceiling == 60 and pre.planned_total == 20
        budget = pre.trial_budget
        assert budget["count_all_at_draft"] == 88, "rule R1's count when the family was proposed (gate_c_h4.md §7)"
        assert budget["variants_at_defaults"] == 2 and budget["baselines"] == 3 and budget["baselines_adopted"] == 0
        assert budget["cost_sensitivity_reruns_max"] == 15 and budget["inverted_signal_max"] == 2
        detail = budget["cost_sensitivity_reruns_detail"]
        assert detail == {"decision_runs": 6, "baselines": 9, "adopted_baselines": 0}
        assert budget["grid_points_per_variant"] == 18 and budget["grid_decision_window_variants_max"] == 1
        assert budget["planned_total_with_one_grid"] == 38 and budget["maximum"] == 40
        assert budget["one_variant_maximum"] == 1 + 3 + 12 + 18 + 1 == 35
        assert budget["n_at_gate"] == {
            "after_the_two_decision_runs": 90,
            "without_grid": 108,
            "with_one_grid": 126,
            "maximum": 128,
            "one_variant_maximum": 123,
        }
        assert budget["t2_threshold_at_gate"] == 0.01 == pre.thresholds["dsr_p_value_lt_when_count_gt_100"]
        assert pre.unit_notional_usd is None and pre.initial_equity_usd == 100000 and pre.annualization_periods == 8760
        assert pre.cost_multipliers == (0.5, 1.0, 2.0, 3.0) and pre.alternative_timeframes == ()
        assert pre.decision_split == "train+validation"
        assert pre.test_split_rule == "once_single_configuration_higher_validation_dsr"

    def test_the_family_map_and_the_ceiling_bind_h5_and_h5_dev(self) -> None:
        for hid in ("H5", "H5-dev"):
            g = governing_paths(hid)
            assert g.family == "H5" and g.document == H5_DOC and g.record == H5_RECORD
            assert trial_ceiling_for(hid) == 60, "a draft carries its ceiling (E-47), a closed document keeps it (E-57)"
        assert not H5_RECORD.exists(), "the family closed before its freeze (E-56): no record was ever written"
        assert H5_RECORD not in preregistration_record_files()
        assert trial_ceiling_for("H5", H4_DOC) is None, "H4's document governs no other family"

    def test_the_header_and_the_headings_are_h4s(self, pre: Preregistered) -> None:
        text = H5_DOC.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0].startswith("# Pre-registration — hypothesis family H5")
        assert lines[2].startswith("**Status: CLOSED BEFORE THE FREEZE (E-56, 2026-11-07).**")
        status = " ".join(text.split("\n\n")[1].split())
        for phrase in (
            "**never frozen**",
            "`registered_utc` stays unset",
            "no `config/preregistration_h5.json` exists",
            "**both variants fire E6**",
            "the sheet's A2, option (i)",
            "`docs/decisions/gate_c_h5.md`",
            "rule R1's count still 88",
            "were never decided and are moot",
        ):
            assert phrase in status, phrase
        h5_headings = [ln for ln in lines if ln.startswith("## ")]
        h4_lines = H4_DOC.read_text(encoding="utf-8").splitlines()
        h4_headings = [ln for ln in h4_lines if ln.startswith("## ")]
        assert (
            [h.split(".")[0] for h in h5_headings]
            == [h.split(".")[0] for h in h4_headings]
            == [f"## {i}" for i in range(14)]
        )
        numbered = re.compile(r"^### (\d+\.\d+)")
        h5_numbers = [m.group(1) for ln in lines if (m := numbered.match(ln))]
        h4_numbers = [m.group(1) for ln in h4_lines if (m := numbered.match(ln))]
        assert h5_numbers == h4_numbers
        assert sum(ln.startswith("### ") for ln in lines) == 27, "H4's sub-headings; 8.1 carries the block"

    def test_the_prose_is_written_and_the_pending_blocks_stay_as_the_drafts_record(self) -> None:
        text = " ".join(H5_DOC.read_text(encoding="utf-8").split())
        for placeholder in ("DRAFT skeleton (E-55)", "@@", "TODO"):
            assert placeholder not in text, placeholder
        assert "DECISION PENDING: user — recommended: Option A" in text, "section 11: moot, the status paragraph says"
        assert "DECISION PENDING: user — recommended: the primary configuration's principle" in text, "section 2: moot"
        assert "(21, 30, 30) is not a grid point" in text
        assert "**H5a fires E6**" in text and "**H5b fires E6**" in text, "the burn-in's fact, stated and not acted on"
        for cited in ("outputs_e55.txt", "campaign_e55.txt", "gate_report_e55_burnin.json", "power_dsr_h5_e55.txt"):
            assert cited in text and (ROOT / "docs" / "HYPOTHESIS_H5_calibration" / cited).is_file(), cited
        assert (ROOT / "docs" / "HYPOTHESIS_H5_calibration" / "funding_regime_e55.txt").is_file()
        assert (ROOT / "docs" / "HYPOTHESIS_H5_calibration" / "registry_rows_e55.json").is_file()

    def test_the_sheet_is_decided_for_the_closure_with_every_item(self) -> None:
        sheet = ROOT / "docs" / "decisions" / "h5_freeze.md"
        text = sheet.read_text(encoding="utf-8")
        assert text.splitlines()[2].startswith("**Status: DECIDED (closure)"), "drafted by E-55, answered for E-56"
        for item in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8"):
            assert f"### {item}. " in text, item
        assert "**Decision:** **(i)** — the rule stands" in text and "«قاعده بماند، ببند»" in text, "A2, 2026-11-07"
        assert text.count("moot by A2 (2026-11-07)") == 8, "A4–A8 and Parts B, C and D, each with one line"
        assert "**Part E, under A2 (i) (2026-11-07):**" in text
        assert text.count("**Decision:** recorded as the user's of 2026-11-06.") == 2, "A1 and A3 as recorded"

    def test_the_spec_accepts_the_document(self, pre: Preregistered) -> None:
        assert family_spec_for(pre) is H5_SPEC
        files = pre.family_block["config_files"]
        assert isinstance(files, Mapping)
        assert tuple(Path(str(p)).stem for p in files["baselines"]) == H5_BASELINES  # type: ignore[union-attr]

    def test_the_windows_costs_and_regimes_are_h4s(self, pre: Preregistered, h4: Preregistered) -> None:
        assert (
            pre.decision_window
            == h4.decision_window
            == {
                "start": "2021-02-01T00:00:00.000Z",
                "end": "2025-05-31T23:59:59.999Z",
            }
        )
        window = pre.raw["decision_window"]
        assert isinstance(window, dict) and window["hours"] == 37944 and window["days"] == 1581
        assert pre.burn_in_window == h4.burn_in_window
        burn_in = pre.raw["burn_in_window"]
        assert isinstance(burn_in, dict) and burn_in["role"] == "calibration_only" and burn_in["warmup_bars"] == 2400
        assert pre.costs == h4.costs and pre.regime == h4.regime and pre.funding_regime == h4.funding_regime
        assert pre.calendar_years == (2021, 2022, 2023, 2024, 2025) and pre.market_regime_symbol == "BTCUSDT"
        assert pre.instrument == h4.instrument
        assert pre.family_block["warmup_bars"] == h4.family_block["warmup_bars"]
        assert pre.t9 == h4.t9 and pre.execution_flags == {"exchange_step_sizes": True}
        assert pre.exchange_step_sizes_for_decision_window

    def test_the_grid_is_18_points_with_the_volatility_axis(self, pre: Preregistered) -> None:
        points = pre.grid_points()
        assert len(points) == 18 == len(set(points))
        assert pre.grid == {
            "lookback_days": (7, 14, 28),
            "universe_top_n": (20, 30, 40),
            "volatility_lookback_days": (30, 60),
        }
        primary = (
            pre.primary_params["signal_lookback_days"],
            pre.primary_params["universe_top_n"],
            pre.primary_params["volatility_lookback_days"],
        )
        assert primary == (21, 30, 30) and primary not in points, "the primary lookback 21 is off its axis"
        fixed = pre.raw["grid_fixed"]
        assert isinstance(fixed, dict) and fixed["signal_skip_days"] == 1 and fixed["band_z_h5b"] == 0.5
        assert fixed["basket_vol_lookback_days"] == 30 and fixed["primary_lookback_is_a_grid_point"] is False

    def test_the_thresholds_are_h4s_with_t6s_and_t13s_baselines_changed(
        self, pre: Preregistered, h4: Preregistered
    ) -> None:
        theirs, ours = dict(h4.thresholds), dict(pre.thresholds)
        assert ours.pop("baseline_superiority") == ["market_vol_targeted", "naive_tsm"]
        assert ours.pop("sharpe_difference_ci_excludes_zero_vs") == "naive_tsm"
        assert ours.pop("test_split_above_baselines") == ["market_vol_targeted", "flat"]
        for key in ("baseline_superiority", "sharpe_difference_ci_excludes_zero_vs", "test_split_above_baselines"):
            theirs.pop(key)
        assert ours == theirs, "T1–T13 and the restatements of T4, T8, T9 are exactly H3's and H4's"

    def test_e3_is_h1s_reading_and_the_kill_levels_are_h4s(self, pre: Preregistered, h4: Preregistered) -> None:
        assert pre.kill_levels == h4.kill_levels
        for key in H3_ONLY_E3_KEYS:
            assert key not in pre.kill_levels
        assert pre.kill_levels["e3_paying_settlement_share_min"] == 0.5
        assert pre.kill_levels["e8_top3_share_of_net_pnl_max"] == 0.5, "E8 as H1's level cannot be loosened"
        block = pre.family_block
        e3 = block["e3_reading"]
        assert isinstance(e3, Mapping) and e3["reading"] == "h1" and e3["h3_restatement_applies"] is False
        rules = block["evaluation_rules"]
        assert isinstance(rules, Mapping) and rules["e3_reading"] == "h1"
        assert rules["campaign_order"] == h4.family_block["evaluation_rules"]["campaign_order"]  # type: ignore[index]

    def test_the_family_block_names_the_strategies_baselines_and_pending_decisions(self, pre: Preregistered) -> None:
        block = pre.family_block
        assert block["strategies"] == {"h5a": "tsm_vol_scaled", "h5b": "tsm_vol_scaled_banded"}
        files = block["config_files"]
        assert isinstance(files, Mapping)
        assert files["h5a"] == "config/strategies/tsm_vol_scaled.yaml"
        assert files["h5b"] == "config/strategies/tsm_vol_scaled_banded.yaml"
        assert files["risk"] == "config/risk/h5.yaml" and files["execution"] == "config/execution/h5_research.yaml"
        baselines = [Path(str(p)).stem for p in files["baselines"]]  # type: ignore[union-attr]
        assert baselines == ["btc_buy_hold", "market_vol_targeted", "naive_tsm"]
        for name in baselines:
            assert (ROOT / "config" / "strategies" / f"{name}.yaml").is_file(), name
        assert block["t6_comparison_set"] == ["market_vol_targeted", "naive_tsm"]
        assert block["diagnostic_ci_baseline"] == "market_vol_targeted"
        assert block["e0_hand_check_baseline"] == "btc_buy_hold"
        assert "baselines_adopted" not in block, "the runner's adoption_refusal() reads this key: H5 adopts nothing"
        assert block["baselines_adopted_from_other_families"] == "none"
        for name in baselines:
            entry = block["baselines_new"][name]  # type: ignore[index]
            assert entry["trials"] == 4 and entry["cost_multipliers"] == [1.0, 0.5, 2.0, 3.0]
        pending = block["decisions_pending_user"]
        assert isinstance(pending, Mapping) and pending["status"] == "moot_closed_before_the_freeze_2026-11-07"
        assert pending["record"] == "docs/decisions/h5_freeze.md"
        assert set(pending["pending"]) == {"inconclusive_unlock", "primary_configuration_principle"}  # type: ignore[arg-type]
        for key in ("sigma_target", "research_scale_usd", "envelope_source"):
            entry = block[key]
            assert isinstance(entry, Mapping) and entry["status"] == "decided_by_user_2026-11-06", key
        assert block["sigma_target"]["value"] == 0.05 == pre.primary_params["sigma_target_annual"]  # type: ignore[index]
        assert block["research_scale_usd"]["value"] == 100000 == pre.initial_equity_usd  # type: ignore[index]
        rule = block["full_book_rule"]
        assert isinstance(rule, Mapping) and rule["declaration"] == "all_signalled"
        assert rule["t4_counts_a_day_when"] == ["all_signalled", "universe_at_top_n", "basket_estimator_warm"]


class TestNeverLooserThanH1:
    def test_thresholds_and_kills_are_at_least_as_demanding(self, pre: Preregistered) -> None:
        parsed = load_thresholds(H5_DOC, require_match=True)  # refuses a looser family
        assert looser_than_h1(parsed) == [] and parsed.family == "H5" and parsed.grid_points == 18
        assert parsed.min_closed_trades == 500 and parsed.min_full_book_decision_days == 100
        assert parsed.baseline_superiority == ("market_vol_targeted", "naive_tsm")
        assert parsed.sharpe_difference_ci_excludes_zero_vs == "naive_tsm"
        assert parsed.max_drawdown_p95_readings == ("usd_pnl_additive", "returns_on_equity_compounded")
        for key in ("e2_gross_minus_net_sharpe_max", "e3_funding_share_of_gross_pnl_max"):
            assert parsed.kill_levels[key] <= KILL_LEVELS[key]
        assert parsed.kill_levels["e6_plateau_score_min"] >= KILL_LEVELS["e6_plateau_score_min"]
        for key, value in GATE_CONSTANTS.items():
            assert key in pre.thresholds, key
            if isinstance(value, int | float) and not isinstance(value, bool):
                assert isinstance(pre.thresholds[key], int | float)

    def test_a_loosened_copy_is_refused(self, tmp_path: Path) -> None:
        text = H5_DOC.read_text(encoding="utf-8")
        assert "  min_closed_trades: 500\n" in text and "  e3_funding_share_of_gross_pnl_max: 0.5\n" in text
        loose = tmp_path / "H5_loose.md"
        loose.write_text(text.replace("  min_closed_trades: 500\n", "  min_closed_trades: 90\n"), encoding="utf-8")
        with pytest.raises(GateError, match="loosens"):
            load_thresholds(loose, require_match=True)
        loose.write_text(
            text.replace("  e3_funding_share_of_gross_pnl_max: 0.5\n", "  e3_funding_share_of_gross_pnl_max: 0.6\n"),
            encoding="utf-8",
        )
        with pytest.raises(GateError, match="kill_levels.e3_funding_share_of_gross_pnl_max"):
            load_thresholds(loose, require_match=True)


class TestConfigurationFilesMatchTheDocument:
    def test_the_three_yamls_carry_the_primary_configuration(self, pre: Preregistered) -> None:
        p = pre.primary_params
        for name in ("tsm_vol_scaled", "tsm_vol_scaled_banded", "naive_tsm"):
            params = load_strategy(name, "default").params
            assert params["decision_hour_utc"] == p["decision_hour_utc"], name
            assert _get(params, "signal", "lookback_days") == p["signal_lookback_days"] == 21
            assert _get(params, "signal", "skip_days") == p["signal_skip_days"] == 1
            assert _get(params, "universe", "top_n") == p["universe_top_n"]
            assert _get(params, "universe", "trailing_days") == p["universe_trailing_days"]
            assert _get(params, "universe", "min_history_days") == p["universe_min_history_days"]
            assert _get(params, "universe", "min_window_obs") == p["universe_min_window_obs"]
            sizing = params["sizing"]
            assert isinstance(sizing, Mapping)
            assert sizing["gross_fraction"] == p["gross_fraction"]
            assert sizing["min_notional_default_usd"] == p["min_notional_default_usd"]
            vt = sizing["vol_target"]
            assert isinstance(vt, Mapping) and vt["enabled"] is True
            assert vt["sigma_target_annual"] == p["sigma_target_annual"]
            assert vt["lookback_days"] == p["vol_lookback_days"]
            assert vt["warmup_gross_fraction"] == p["warmup_gross_fraction"]
            assert vt["annualisation_days"] == p["annualisation_days"]
        for name in ("tsm_vol_scaled", "tsm_vol_scaled_banded"):
            params = load_strategy(name, "default").params
            assert _get(params, "volatility", "lookback_days") == p["volatility_lookback_days"] == 30
            assert _get(params, "volatility", "annualisation_days") == p["volatility_annualisation_days"] == 365
        assert _get(load_strategy("tsm_vol_scaled_banded", "default").params, "band", "z") == p["band_z_h5b"] == 0.5
        assert "band" not in load_strategy("tsm_vol_scaled", "default").params
        # the universe and sizing blocks are H3's and H4's
        carry = load_strategy("rank_carry", "default").params
        tsm = load_strategy("tsm_vol_scaled", "default").params
        for key in ("universe", "sizing", "interval", "decision_hour_utc"):
            assert tsm[key] == carry[key], key

    def test_baseline_sizing_as_pre_registered(self, pre: Preregistered) -> None:
        p = pre.primary_params
        sizing = pre.family_block["baseline_sizing"]
        assert sizing == {
            "btc_buy_hold": "fixed_fraction_0.10",
            "market_vol_targeted": "vol_target_0.05",
            "naive_tsm": "vol_target_0.05",
        }
        for name in ("market_vol_targeted", "naive_tsm"):
            vt = _get(load_strategy(name, "default").params, "sizing", "vol_target")
            assert isinstance(vt, Mapping) and vt["enabled"] is True
            assert vt["sigma_target_annual"] == p["sigma_target_annual"]
            assert vt["lookback_days"] == p["vol_lookback_days"]
            assert _get(load_strategy(name, "default").params, "universe", "top_n") == p["universe_top_n"]
        btc = load_strategy("btc_buy_hold", "default").params
        assert _get(btc, "sizing", "gross_fraction") == 0.10 and btc["symbol"] == "BTCUSDT"

    def test_the_risk_file_equals_the_8_1_block(self, pre: Preregistered, h4: Preregistered) -> None:
        h5 = pre.raw["h5"]
        assert isinstance(h5, dict)
        envelope, e45 = h5["envelope"], h5["envelope_e45"]
        assert isinstance(envelope, dict) and isinstance(e45, dict)
        h4_envelope = h4.family_block["envelope"]
        assert isinstance(h4_envelope, Mapping)
        differ = {k for k in envelope if envelope[k] != h4_envelope[k]}
        assert differ == {"max_position_notional_usd", "max_order_notional_usd"}, "the two USD caps alone"
        assert envelope["max_position_notional_usd"] == envelope["max_order_notional_usd"] == 15000
        assert e45 == h4.family_block["envelope_e45"], "every Phase-2 limit is H3's"
        source = h5["envelope_source"]
        assert isinstance(source, dict) and source["file"] == "config/risk/h5.yaml" and source["dev_stage"] == "none"
        limits = load_risk_limits(H5_RISK)
        assert limits.drawdown_halt_cooldown_hours == envelope["drawdown_halt_cooldown_hours"] == 48
        for key in (
            "max_position_notional_usd",
            "max_order_notional_usd",
            "min_order_notional_usd",
            "max_leverage",
            "max_daily_loss_pct",
            "drawdown_halt_pct",
            "drawdown_stop_pct",
            "max_funding_rate_abs",
            "max_realized_vol_multiple",
            "per_asset_fraction_of_equity",
            "net_drift_fraction_of_equity_max",
            "btc_equivalent_exposure_fraction_max",
            "liquidity_cap_fraction_of_median_daily_volume",
        ):
            assert Decimal(str(getattr(limits, key))) == Decimal(str(envelope[key])), key
        for key in (
            "stale_bar_intervals",
            "beta_lookback_decisions",
            "beta_min_pairs",
            "delisting_missing_settlement_intervals",
            "delisting_zero_volume_bars",
        ):
            assert getattr(limits, key) == envelope[key], key
        assert set(PHASE2_RISK_LIMIT_KEYS) <= set(envelope) and set(envelope) <= set(limits.__slots__)
        assert limits.phase2_keys_set == tuple(PHASE2_RISK_LIMIT_KEYS)

    def test_the_execution_file_is_the_research_scale(self, pre: Preregistered) -> None:
        research = SimConfig.from_yaml(H5_EXECUTION)
        assert research.initial_equity_usd == Decimal(pre.initial_equity_usd) == Decimal(100_000)
        assert research.taker_fee_rate == Decimal(str(pre.costs["taker_fee"]))
        assert research.slippage_rate == Decimal(str(pre.costs["slippage"]))
        assert research.participation_cap == Decimal(str(pre.costs["participation_cap"]))


class TestRegistry:
    """The sheet's D1, D2; docs/decisions/gate_c_h5.md §1: the 69 train-only H5-dev rows, outside rule R1's count."""

    def test_a_fresh_registry_counts_88_with_the_69_rows_and_no_h5_row(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "trials.db") as reg:
            assert reg.count_all() == 88, "rule R1's count; nothing of H5 enters it"
            assert reg.count_all(all_splits=True) == 206 + 69 == 275
            assert reg.count("H5") == 0 and reg.count("H5", all_splits=True) == 0, "no validation-reading trial spent"
            assert reg.count("H5-dev") == 0 and reg.count("H5-dev", all_splits=True) == 69
            assert not [t.trial_id for t in reg.trials() if t.hypothesis_id == "H5"]
            rows = reg.trials("H5-dev")
            assert len(rows) == 69 and not any(t.reads_validation for t in rows)
            assert {t.status for t in rows} == {"completed"}
            assert all(t.window_end_ms is not None and t.window_end_ms <= BURN_IN_END_MS for t in rows)
            ids = {t.trial_id for t in rows}
            assert {"e54-tsm_vol_scaled-smoke", "e54-tsm_vol_scaled_banded-smoke"} <= ids, "the sheet's D1"
            assert sum(i.startswith("e55-calibration-") for i in ids) == 9, "section 12.1"
            assert sum(i.startswith("e55-campaign-") for i in ids) == 58, "section 12.2"
            assert sum(i.startswith("e55-campaign-grid-") for i in ids) == 36, "the burn-in grid E6 was read on"
            for row in rows:
                assert row.metrics is not None and "per_symbol" not in row.metrics, "E-45's stripping convention"
                assert "per_symbol_data_manifest_hash" not in row.notes
            assert "H5" not in [r.hypothesis_id for r in reg.preregistrations()]
        with bootstrap_registry(tmp_path / "trials.db") as reg:
            assert reg.count_all(all_splits=True) == 275 and reg.count_all() == 88, "the import is idempotent"

    def test_the_file_is_the_export_and_the_two_e54_rows(self) -> None:
        calibration = ROOT / "docs" / "HYPOTHESIS_H5_calibration"
        raw = json.loads(H5_DEV_ROWS.read_text(encoding="utf-8"))
        assert len(raw["trials"]) == 69 and "D1 and D2" in str(raw["note"]) and H5_DEV_ROWS in registered_trial_files()
        exported = json.loads((calibration / "registry_rows_e55.json").read_text(encoding="utf-8"))["rows"]
        ids = {str(t["trial_id"]) for t in raw["trials"]}
        assert len(exported) == 67 and {str(r["trial_id"]) for r in exported} <= ids
        assert ids - {str(r["trial_id"]) for r in exported} == {
            "e54-tsm_vol_scaled-smoke",
            "e54-tsm_vol_scaled_banded-smoke",
        }
        assert all(t["hypothesis_id"] == "H5-dev" and t["reads_validation"] is False for t in raw["trials"])
        assert (calibration / "build_registered_trials_e56.py").is_file()


class TestTheClosure:
    """E-56 (the sheet's A2, option (i), 2026-11-07): the record, and its numbers against the committed campaign."""

    def test_the_record_states_the_closure_in_the_terms_of_section_11(self) -> None:
        text = " ".join(H5_GATE_C.read_text(encoding="utf-8").split())
        for phrase in (
            "**Decision: H5 is closed before the freeze",
            "no validation-reading trial was spent",
            "rule R1's count stays 88",
            "the document was never frozen",
            "a kill at E1–E9, including E6 on the burn-in grid",
            "«قاعده بماند، ببند»",
            "is a post-hoc family on the burn-in that defeats the E6 rule and is not offered",
        ):
            assert phrase in text, phrase
        document = " ".join(H5_DOC.read_text(encoding="utf-8").split())
        assert "a kill at E1–E9, including E6 on the burn-in grid" in document, "the record quotes section 11"

    @pytest.mark.parametrize(
        ("label", "marker", "plateau"),
        [
            ("H5a", "### E6 · tsm_vol_scaled · kill", "0.598"),
            ("H5b", "### E6 · tsm_vol_scaled_banded · kill", "0.703"),
        ],
    )
    def test_the_records_grid_is_the_campaigns(self, label: str, marker: str, plateau: str) -> None:
        """The 2 × 18 table against ``campaign_e55.txt``'s values, and E6 recomputed from them: the rule fires."""
        campaign = (ROOT / "docs" / "HYPOTHESIS_H5_calibration" / "campaign_e55.txt").read_text(encoding="utf-8")
        block = campaign[campaign.index(marker) :]
        block = block[: block.index("t7_passed")]
        found = re.findall(r"^\s+(\d+)/(\d+)/(\d+): ([0-9.]+)$", block, re.MULTILINE)
        grid = {(int(lb), int(n), int(v)): float(s) for lb, n, v, s in found}
        assert len(grid) == 18
        record = H5_GATE_C.read_text(encoding="utf-8")
        for lookback in (7, 14, 28):
            row = next(ln for ln in record.splitlines() if ln.startswith(f"| {label}") and f"{lookback} days |" in ln)
            cells = [c.strip().strip("*") for c in row.strip("|").split("|")[1:]]
            expected = [f"{grid[(lookback, n, v)]:.3f}" for n in (20, 30, 40) for v in (30, 60)]
            assert cells == expected, row
        top = max(grid.values())
        assert f"{sum(grid.values()) / 18 / top:.3f}" == plateau
        drops = {
            (lb, n, v): abs(grid[(lb, n, v)] - grid[(next_lb, n, v)]) / top
            for lb, next_lb in ((7, 14), (14, 28))
            for n in (20, 30, 40)
            for v in (30, 60)
        }
        assert sum(d > 0.3 for d in drops.values()) == 6, "the six cliffs of the record"
        assert all(d > 0.3 for key, d in drops.items() if key[0] == 7), "every one on the 7 → 14-day step"

    def test_the_closed_document_still_refuses_a_validation_read(self) -> None:
        """Moved at E-57: the status was ``STATUS_DRAFT`` ("CLOSED is prose") and the refusal the draft lock's; the code
        reads CLOSED now and the refusal is the closed family's, for every trial."""
        assert document_status(H5_DOC) == STATUS_CLOSED
        for hid in ("H5", "H5-dev"):
            with pytest.raises(ClosedFamilyError, match=r"HYPOTHESIS_H5\.md is CLOSED.*docs/decisions/gate_c_h5\.md"):
                guard_family_may_register(hid, H5_DOC, reads_validation=True, trial_id="t")


class TestTheDraftLockBindsH5:
    """E-54 left ``H5-dev`` restricted only by the test-split lock while no document existed; the draft closed it, and
    the closure, which froze nothing, left the lock in place. Since E-57 the closed document refuses every trial, so the
    draft lock itself is exercised on a draft copy (``tests/h5_helpers.py``), as H4's is since its freeze."""

    def test_the_guard_refuses_a_validation_read_and_admits_a_train_only_trial(self, tmp_path: Path) -> None:
        """Moved at E-57: the train-only admission held on the real document while it read as a draft; it holds on a
        draft copy now, and the real document refuses the train-only trial too (``ClosedFamilyError``)."""
        draft = draft_h5_document(tmp_path)
        assert document_status(draft) == STATUS_DRAFT and document_is_draft(draft)
        with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H5_draft.md"):
            guard_family_may_register("H5-dev", draft, reads_validation=True, trial_id="t")
        with pytest.raises(UnfrozenPreregistrationError, match="freeze"):
            guard_family_may_register("H5", draft, reads_validation=True)
        guard_family_may_register("H5-dev", draft, reads_validation=False)
        guard_family_may_register("H5", draft, reads_validation=False)  # H4's draft stood the same way
        for hid in ("H5", "H5-dev"):
            for reads_validation in (False, True):
                with pytest.raises(ClosedFamilyError, match="train-only included"):
                    guard_family_may_register(hid, H5_DOC, reads_validation=reads_validation)

    def test_the_harness_resolves_the_document_from_the_id_and_applies_the_lock(self, tmp_path: Path) -> None:
        """Moved at E-57: the harness resolved the real document from ``H5-dev`` and registered the train-only trial;
        it still resolves it and now refuses both windows before registration, and the draft lock (the validation
        window refused, the train-only one registered) runs on a draft copy passed as ``hypothesis_path``."""
        draft = draft_h5_document(tmp_path)
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)  # the fixture calendar inside the validation split
        reg = write_h3_registry(tmp_path / "registry.csv", ds)
        sim = SimConfig(initial_equity_usd=Decimal(100_000))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            spec = set_spec(
                ds,
                reg,
                strategy="tsm_vol_scaled",
                trial_id="h5-validation",
                hypothesis_id="H5-dev",
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "v", registry=trials)
            assert bt.hypothesis_path == H5_DOC
            with pytest.raises(ClosedFamilyError, match="CLOSED"):
                bt.run()
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "v", registry=trials, hypothesis_path=draft)
            with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
                bt.run()
            assert trials.count_all(all_splits=True) == 0 and not (tmp_path / "v" / "runs").exists()
            # the same strategy on a train-only window: refused under the real document, registered under H5-dev
            # with reads_validation = 0 under the draft copy
            ds_train, _ = h3_fixture_set()
            reg_train = write_h3_registry(tmp_path / "registry_train.csv", ds_train)
            spec = set_spec(
                ds_train,
                reg_train,
                strategy="tsm_vol_scaled",
                trial_id="h5-train",
                hypothesis_id="H5-dev",
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            with pytest.raises(ClosedFamilyError, match="train-only included"):
                PortfolioBacktest(spec, ds_train, artifacts_dir=tmp_path / "t", registry=trials).run()
            assert trials.count_all(all_splits=True) == 0 and not (tmp_path / "t" / "runs").exists()
            result = PortfolioBacktest(
                spec, ds_train, artifacts_dir=tmp_path / "t", registry=trials, hypothesis_path=draft
            ).run()
            assert result.status == "completed"
            row = trials.get("h5-train")
            assert row is not None and row.reads_validation is False and row.hypothesis_id == "H5-dev"
            assert trials.count("H5-dev") == 0 and trials.count("H5-dev", all_splits=True) == 1
            assert trials.count_all() == 0, "a train-only trial never enters rule R1's count"

    def test_a_draft_cannot_unlock_the_test_split(self, tmp_path: Path) -> None:
        """Moved at E-57: the real document's refusal said "draft"; it says CLOSED now, a draft copy's says draft."""
        with pytest.raises(LockedTestSplitError, match="is CLOSED") as refused:
            check_test_unlock(True, H5_DOC, marker_path=tmp_path / "m.json", opening_token="x")
        assert "draft" not in str(refused.value)
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, draft_h5_document(tmp_path), marker_path=tmp_path / "m.json", opening_token="x")
        assert not (tmp_path / "m.json").exists()


class TestTheRunnerUnderTheDraft:
    """``scripts/experiments/run_h3_campaign.py`` on the family: the closed document refused before anything is planned
    (E-57); a draft copy's files, plan and window, as the document's were until E-57."""

    def _args(self, root: Path, *extra: str) -> list[str]:
        (root / "data").mkdir(exist_ok=True)
        return [
            "--dry-run",
            *("--data-dir", str(root / "data")),
            *("--registry", str(root / "trials.db")),
            *("--artifacts-dir", str(root / "artifacts")),
            *extra,
        ]

    @pytest.mark.parametrize("window", ["burn_in", "decision"])
    @pytest.mark.parametrize("hypothesis_id", ["H5-dev", "H5"])
    def test_the_closed_document_is_refused_before_anything_is_planned(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str, window: str
    ) -> None:
        """The dry run of either id on either window: exit 2, the closed family's refusal, no plan line, no registry."""
        assert campaign_cli.main(self._args(tmp_path, "--hypothesis-id", hypothesis_id, "--window", window)) == 2
        captured = capsys.readouterr()
        assert captured.out == "", "no plan line"
        assert captured.err.startswith("refused: the campaign (every trial of its plan) under family")
        assert "HYPOTHESIS_H5.md is CLOSED (its record: docs/decisions/gate_c_h5.md)" in captured.err
        assert not (tmp_path / "trials.db").exists()

    def test_it_admits_h5_dev_on_the_burn_in_with_the_documents_files(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Moved at E-57 onto a draft copy (``--hypothesis``): the real document is refused before planning now. The
        copy is the document's text with the CLOSED phrase removed, so its §8.1 files, windows and plan are the
        document's."""
        draft = draft_h5_document(tmp_path)
        seen: dict[str, object] = {}
        real = campaign_cli.H3Campaign

        def capture(config: object, **kw: object) -> object:
            seen.update(kw, config=config)
            return real(config, **kw)  # type: ignore[arg-type]

        monkeypatch.setattr(campaign_cli, "H3Campaign", capture)
        args = self._args(tmp_path, "--hypothesis-id", "H5-dev", "--hypothesis", str(draft), "--window", "burn_in")
        assert campaign_cli.main(args) == 0
        out = capsys.readouterr().out
        assert "family H5-dev (draft document)" in out and "reads_validation=False" in out
        assert "warm-up 2400 bars" in out and "20 base trials (20 new, 0 adopted)" in out
        assert "36 grid and 2 inverted" in out and "exchange step sizes off" in out and "count_all 88" in out
        assert seen["risk_limits"].config_hash == load_risk_limits(H5_RISK).config_hash  # type: ignore[attr-defined]
        assert seen["sim_config"].config_hash == SimConfig.from_yaml(H5_EXECUTION).config_hash  # type: ignore[attr-defined]
        assert seen["config"].hypothesis_path == draft  # type: ignore[attr-defined]

    @pytest.mark.parametrize("hypothesis_id", ["H5-dev", "H5"])
    def test_a_validation_window_is_flagged_and_the_guard_refuses_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hypothesis_id: str
    ) -> None:
        """Moved at E-57 onto a draft copy, as the test above: the draft lock's note and refusal are the draft's."""
        draft = draft_h5_document(tmp_path)
        args = self._args(
            tmp_path, "--hypothesis-id", hypothesis_id, "--hypothesis", str(draft), "--window", "decision"
        )
        assert campaign_cli.main(args) == 0
        out = capsys.readouterr().out
        assert "reads_validation=True" in out and "the harness will refuse" in out
        with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H5"):
            guard_family_may_register(hypothesis_id, draft, reads_validation=True)


def _get(params: object, *keys: str) -> object:
    node = params
    for key in keys:
        assert isinstance(node, Mapping), keys
        node = node[key]
    return node
