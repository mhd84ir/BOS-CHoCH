"""E-52a / E-53: docs/HYPOTHESIS_H4.md parses, governs H4 and H4-dev, is never looser than H1, carries H3's windows,
thresholds, costs, regimes and envelope, and matches the configuration files.

The document is frozen since E-53 (``registered_utc`` set): the tests pin the family map, the ceiling (60), the frozen
status, the agreement of the momentum YAMLs with ``primary_params`` and of ``config/risk/h3.yaml`` with ``h4.envelope``,
the E3 reading (H1's, not H3's restatement) and the lock the document put on the family while it was a draft, exercised
on a draft copy — a validation-reading H4 trial refused before registration, a train-only one admitted. No
decision-window number exists.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    ROOT,
    STATUS_DRAFT,
    STATUS_FROZEN,
    DecidedFamilyError,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    check_test_unlock,
    document_is_draft,
    document_status,
    guard_family_may_register,
    hypothesis_sha256,
    read_test_split_opening,
    recorded_hypothesis_sha256,
)
from cts.config.loader import PHASE2_RISK_LIMIT_KEYS, load_risk_limits
from cts.execution.sim import SimConfig
from cts.strategies.catalog import load_strategy
from cts.strategies.momentum import FUNDING_REGIME_LOOKBACK_DAYS
from cts.validation.families import governing_paths
from cts.validation.gate import GATE_CONSTANTS, KILL_LEVELS, GateError, load_thresholds, looser_than_h1
from cts.validation.hypothesis_doc import Preregistered, load_preregistered, trial_ceiling_for
from cts.validation.registry import RegistryError, TrialRegistry, bootstrap_registry, preregistration_record_files
from tests.decided_helpers import UNDECIDED_ID, undecided_document, undecided_family
from tests.h3_helpers import h3_fixture_set, write_h3_registry
from tests.test_portfolio_harness import set_spec
from tests.test_portfolio_strategy_runs import h3_test_limits

H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H3_RECORD = ROOT / "config" / "preregistration_h3.json"
H4_RECORD = ROOT / "config" / "preregistration_h4.json"
#: The SHA-256 of the committed docs/HYPOTHESIS_H4.md at the freeze (E-53); the file is never edited again.
H4_FROZEN_SHA256 = "f5641c3da0598fc6fc895a9b1ba019df191878423da749321da7fe1899cc0b8e"
#: H3's restatement of E3 (carry collected, price consumption) does not apply to a momentum book
H3_ONLY_E3_KEYS = ("e3_net_funding_received_min", "e3_price_consumption_of_net_funding_max")
BURN_IN_END_MS = 1612137599999  # 2021-01-31T23:59:59.999Z


_REGISTERED_UTC_RE = re.compile(r"^registered_utc: .*$", re.MULTILINE)


def draft_copy_of_h4(tmp_path: Path) -> Path:
    """The H4 document with ``registered_utc`` set back to ``DRAFT``: the pre-freeze state, for tests of the lock."""
    text = H4_DOC.read_text(encoding="utf-8")
    assert _REGISTERED_UTC_RE.search(text) is not None and 'registered_utc: "DRAFT"' not in text
    doc = tmp_path / "HYPOTHESIS_H4_draft.md"
    doc.write_text(_REGISTERED_UTC_RE.sub('registered_utc: "DRAFT"', text, count=1), encoding="utf-8")
    return doc


@pytest.fixture(scope="module")
def pre() -> Preregistered:
    return load_preregistered(H4_DOC)


@pytest.fixture(scope="module")
def h3() -> Preregistered:
    return load_preregistered(H3_DOC)


class TestParsesAndGoverns:
    def test_family_ceiling_and_frozen_status(self, pre: Preregistered) -> None:
        assert pre.hypothesis_family == "H4"
        # E-53: registered_utc carries the freeze instant, so the document is frozen and not a draft
        assert pre.registered_utc is not None and pre.registered_utc.startswith("2026-11-")
        assert pre.registered_utc.endswith("Z") and pre.is_frozen and not document_is_draft(H4_DOC)
        assert document_status(H4_DOC) == STATUS_FROZEN
        assert pre.trial_ceiling == 60 and pre.planned_total == 8, "1 + 1 + 6: sheet A2, H4a and the twin"
        budget = pre.trial_budget
        assert budget["maximum"] == 27 and budget["planned_total_with_one_grid"] == 26
        assert budget["variants_at_defaults"] == 1
        assert budget["count_all_at_draft"] == 87, "rule R1's count the day the family was proposed (gate_c_h3.md)"
        assert budget["baselines"] == 1 and budget["baselines_adopted"] == 5 and budget["e0_sanity"] == 0
        assert budget["cost_sensitivity_reruns_max"] == 6 and budget["inverted_signal_max"] == 1
        assert budget["cost_sensitivity_reruns_detail"] == {
            "decision_runs": 3,
            "naive_momentum": 3,
            "adopted_baselines": 0,
        }
        assert budget["grid_points_per_variant"] == 18 and budget["grid_decision_window_variants_max"] == 1
        assert budget["n_at_gate"] == {"without_grid": 95, "with_one_grid": 113, "maximum": 114}
        assert budget["t2_threshold_at_gate"] == 0.01 == pre.thresholds["dsr_p_value_lt_when_count_gt_100"]
        assert pre.unit_notional_usd is None and pre.initial_equity_usd == 10000 and pre.annualization_periods == 8760
        assert pre.cost_multipliers == (0.5, 1.0, 2.0, 3.0) and pre.alternative_timeframes == ()
        assert pre.decision_split == "train+validation"
        assert pre.test_split_rule == "once_single_configuration_higher_validation_dsr"

    def test_the_family_map_and_the_ceiling_bind_h4_and_h4_dev(self) -> None:
        for hid in ("H4", "H4-dev"):
            g = governing_paths(hid)
            assert g.family == "H4" and g.document == H4_DOC and g.record == H4_RECORD
            assert trial_ceiling_for(hid) == 60, "a draft still carries its ceiling (E-47)"
        assert preregistration_record_files() == [H3_RECORD, H4_RECORD], "the families frozen after H1"
        assert trial_ceiling_for("H4", H3_DOC) is None, "H3's document governs no other family"

    def test_the_header_and_the_headings_are_h3s(self, pre: Preregistered) -> None:
        text = H4_DOC.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0].startswith("# Pre-registration — hypothesis family H4")
        assert lines[2].startswith("**Status: FROZEN (E-53, 2026-11-04).**")
        assert "NOT FROZEN" not in text and "`registered_utc` is **unset**" not in text
        assert "`registered_utc` is set in section 8.1" in text and "config/preregistration_h4.json" in text
        h4_headings = [ln for ln in lines if ln.startswith("## ")]
        h3_headings = [ln for ln in H3_DOC.read_text(encoding="utf-8").splitlines() if ln.startswith("## ")]
        assert (
            [h.split(".")[0] for h in h4_headings]
            == [h.split(".")[0] for h in h3_headings]
            == [f"## {i}" for i in range(14)]
        )
        placeholder = "DRAFT skeleton (E-52a); text written in E-52b"
        assert placeholder not in text, "E-52b wrote the prose of sections 0-13: no placeholder is left"
        sub_headings = [ln for ln in lines if ln.startswith("### ")]
        assert len(sub_headings) == 27, "H3's sub-headings; 8.1 carries the block"
        assert re.search(r"^### 8\.1\b", text, re.MULTILINE)

    def test_the_windows_costs_and_regimes_are_h3s(self, pre: Preregistered, h3: Preregistered) -> None:
        assert (
            pre.decision_window
            == h3.decision_window
            == {
                "start": "2021-02-01T00:00:00.000Z",
                "end": "2025-05-31T23:59:59.999Z",
            }
        )
        window = pre.raw["decision_window"]
        assert isinstance(window, dict) and window["hours"] == 37944 and window["days"] == 1581
        assert (
            pre.burn_in_window
            == h3.burn_in_window
            == {
                "start": "2020-02-01T00:00:00.000Z",
                "end": "2021-01-31T23:59:59.999Z",
            }
        )
        burn_in = pre.raw["burn_in_window"]
        assert isinstance(burn_in, dict) and burn_in["role"] == "calibration_only" and burn_in["warmup_bars"] == 2400
        assert pre.costs == h3.costs
        ours = {k: v for k, v in pre.regime.items() if k != "funding_regime"}
        assert ours == {k: v for k, v in h3.regime.items() if k != "funding_regime"}
        assert pre.funding_regime is not None and h3.funding_regime is not None
        h4_funding, h3_funding = dict(pre.funding_regime), dict(h3.funding_regime)
        # the sheet's B6: the key names the statistic of a momentum run, H3 §1.2's quantity at a lookback fixed in code
        assert h4_funding.pop("statistic") == "universe_median_funding_rate_per_day_3d"
        assert h4_funding.pop("signal_lookback_days") == 3 == FUNDING_REGIME_LOOKBACK_DAYS
        assert h3_funding.pop("statistic") == "universe_median_signal_per_day"
        assert h4_funding == h3_funding, "the trailing window, the minimum and the labels are H3's"
        assert pre.calendar_years == (2021, 2022, 2023, 2024, 2025) and pre.market_regime_symbol == "BTCUSDT"
        assert pre.instrument.startswith(h3.instrument.split(" (")[0])
        assert (
            pre.family_block["warmup_bars"]
            == h3.family_block["warmup_bars"]
            == {
                "decision_window_runs": 8760,
                "calibration_runs": 2400,
            }
        )
        assert pre.t9 == h3.t9 and pre.execution_flags == {"exchange_step_sizes": True}
        assert pre.exchange_step_sizes_for_decision_window

    def test_the_grid_is_18_points_without_the_primary(self, pre: Preregistered) -> None:
        points = pre.grid_points()
        assert len(points) == 18 == len(set(points))
        assert pre.grid == {"lookback_days": (7, 14, 28), "universe_top_n": (20, 30, 40), "leg_quantile_pct": (20, 30)}
        primary = (pre.primary_params["signal_lookback_days"], pre.primary_params["universe_top_n"], 20)
        assert primary == (21, 30, 20) and primary not in points, "proposal §3 fixes the axes; 21 is not on them"
        fixed = pre.raw["grid_fixed"]
        assert isinstance(fixed, dict) and fixed["signal_skip_days"] == 1
        assert fixed["primary_lookback_is_a_grid_point"] is False

    def test_the_thresholds_are_h3s_with_t6s_baselines_changed(self, pre: Preregistered, h3: Preregistered) -> None:
        theirs, ours = dict(h3.thresholds), dict(pre.thresholds)
        assert ours.pop("baseline_superiority") == ["market_ew", "naive_momentum"]
        assert ours.pop("sharpe_difference_ci_excludes_zero_vs") == "naive_momentum"
        theirs.pop("baseline_superiority"), theirs.pop("sharpe_difference_ci_excludes_zero_vs")
        assert ours == theirs, "T1–T13 and the restatements of T4, T8, T9 are exactly H3's"
        assert pre.thresholds["test_split_above_baselines"] == ["market_ew", "flat"]

    def test_e3_is_h1s_reading_not_h3s_restatement(self, pre: Preregistered, h3: Preregistered) -> None:
        kills = dict(pre.kill_levels)
        for key in H3_ONLY_E3_KEYS:
            assert key not in kills, "H3's 'net funding received > 0' does not apply to a book that pays carry"
        assert kills.pop("e3_paying_settlement_share_min") == 0.5, "H1's structural rule, written explicitly"
        h3_kills = {k: v for k, v in h3.kill_levels.items() if k not in H3_ONLY_E3_KEYS}
        assert kills == h3_kills, "every other kill level is H3's"
        block = pre.family_block
        e3 = block["e3_reading"]
        assert isinstance(e3, Mapping) and e3["reading"] == "h1" and e3["h3_restatement_applies"] is False
        rules = block["evaluation_rules"]
        assert isinstance(rules, Mapping) and rules["e3_reading"] == "h1"
        assert rules["campaign_order"] == load_preregistered(H3_DOC).family_block["evaluation_rules"]["campaign_order"]  # type: ignore[index]

    def test_the_family_block_names_the_strategies_baselines_and_decisions(self, pre: Preregistered) -> None:
        block = pre.family_block
        assert block["strategies"] == {"h4a": "rank_momentum"}, "H4b was killed on the burn-in grid (sheet A2)"
        files = block["config_files"]
        assert isinstance(files, Mapping)
        assert files["h4a"] == "config/strategies/rank_momentum.yaml"
        assert files["h4b"] == "config/strategies/rank_momentum_buffered.yaml"
        assert files["risk"] == "config/risk/h3.yaml" and files["execution"] == "config/execution/h3_research.yaml"
        baselines = [Path(str(p)).stem for p in files["baselines"]]  # type: ignore[union-attr]
        h3_five = ["flat", "market_ew", "market_vol_targeted", "naive_carry", "btc_buy_hold"]
        assert baselines == [*h3_five, "naive_momentum"]
        for name in baselines:
            assert (ROOT / "config" / "strategies" / f"{name}.yaml").is_file(), name
        assert block["t6_comparison_set"] == ["market_ew", "naive_momentum"]
        assert block["diagnostic_ci_baseline"] == "market_ew" and block["e0_hand_check_baseline"] == "btc_buy_hold"
        adopted = block["baselines_adopted"]
        assert isinstance(adopted, Mapping) and adopted["from_family"] == "H3" and adopted["new_reads"] == 0
        assert adopted["strategies"] == baselines[:5] and adopted["trial_prefix"] == "h3r2-base"
        assert (ROOT / str(adopted["record"])).is_file()
        decisions = block["decisions_pending_user"]
        assert isinstance(decisions, Mapping) and decisions["decided_utc"] == "2026-11-04"
        assert decisions["record"] == "docs/decisions/h4_freeze.md" and "pending" not in decisions
        sheet = ROOT / "docs" / "decisions" / "h4_freeze.md"
        assert sheet.is_file(), "drafted by E-52b; answered at the freeze (E-53)"
        assert sheet.read_text(encoding="utf-8").splitlines()[2].startswith("**Status: DECIDED"), "every item answered"
        decided = decisions["decided"]
        assert isinstance(decided, Mapping) and decided["spend_validation_reading_trials"] == "proceed"
        assert decided["inconclusive_unlock"] == "option_a_paper_12m"
        assert set(decided) == {
            "sigma_target_scale_envelope",
            "budget_shape",
            "adopt_h3_baselines_and_add_twin",
            "naive_momentum_convention",
            "inconclusive_unlock",
            "primary_configuration_principle",
            "funding_regime_mechanism",
            "spend_validation_reading_trials",
        }
        sigma = block["sigma_target"]
        assert isinstance(sigma, Mapping) and sigma["value"] == 0.05 == pre.primary_params["sigma_target_annual"]
        scale, envelope = block["research_scale_usd"], block["envelope_source"]
        assert isinstance(scale, Mapping) and scale["value"] == 10000 == pre.initial_equity_usd
        assert isinstance(envelope, Mapping) and envelope["file"] == "config/risk/h3.yaml"
        for status in (sigma["status"], scale["status"], envelope["status"]):
            assert status == "decided_by_user_2026-11-04"
        text = H4_DOC.read_text(encoding="utf-8")
        assert "Pending the user" not in text and "pending the user" not in text and "(E-52c)" not in text


class TestNeverLooserThanH1:
    def test_thresholds_and_kills_are_at_least_as_demanding(self, pre: Preregistered) -> None:
        parsed = load_thresholds(H4_DOC, require_match=True)  # refuses a looser family
        assert looser_than_h1(parsed) == [] and parsed.family == "H4" and parsed.grid_points == 18
        assert parsed.min_closed_trades == 500 and parsed.min_full_book_decision_days == 100
        assert parsed.baseline_superiority == ("market_ew", "naive_momentum")
        assert parsed.sharpe_difference_ci_excludes_zero_vs == "naive_momentum"
        assert parsed.max_drawdown_p95_readings == ("usd_pnl_additive", "returns_on_equity_compounded")
        for key in ("e2_gross_minus_net_sharpe_max", "e3_funding_share_of_gross_pnl_max"):
            assert parsed.kill_levels[key] <= KILL_LEVELS[key]
        assert parsed.kill_levels["e6_plateau_score_min"] >= KILL_LEVELS["e6_plateau_score_min"]
        for key, value in GATE_CONSTANTS.items():
            assert key in pre.thresholds, key
            if isinstance(value, int | float) and not isinstance(value, bool):
                assert isinstance(pre.thresholds[key], int | float)

    def test_the_parser_does_not_read_the_statistics_name(self, tmp_path: Path) -> None:
        """The sheet's B6: the key is documentation; the labels depend on the trailing window and the minimum only."""
        text = H4_DOC.read_text(encoding="utf-8")
        name = "    statistic: universe_median_funding_rate_per_day_3d\n"
        assert text.count(name) == 1
        other = tmp_path / "H4_other_statistic.md"
        other.write_text(text.replace(name, "    statistic: anything_else\n"), encoding="utf-8")
        parsed, theirs = load_thresholds(H4_DOC, require_match=True), load_thresholds(other, require_match=True)
        assert parsed == theirs
        funding = load_preregistered(other).funding_regime
        assert funding is not None and funding["trailing_days"] == 365 and funding["min_observations"] == 250

    def test_a_loosened_copy_is_refused(self, tmp_path: Path) -> None:
        text = H4_DOC.read_text(encoding="utf-8")
        assert "  min_closed_trades: 500\n" in text and "  e3_funding_share_of_gross_pnl_max: 0.5\n" in text
        loose = tmp_path / "H4_loose.md"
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
    def test_momentum_yamls_carry_the_primary_configuration(self, pre: Preregistered) -> None:
        p = pre.primary_params
        for name, exit_key in (("rank_momentum", "exit_quantile_h4a"), ("rank_momentum_buffered", "exit_quantile_h4b")):
            params = load_strategy(name, "default").params
            assert params["decision_hour_utc"] == p["decision_hour_utc"]
            assert _get(params, "signal", "lookback_days") == p["signal_lookback_days"] == 21
            assert _get(params, "signal", "skip_days") == p["signal_skip_days"] == 1
            assert _get(params, "universe", "top_n") == p["universe_top_n"]
            assert _get(params, "universe", "trailing_days") == p["universe_trailing_days"]
            assert _get(params, "universe", "min_history_days") == p["universe_min_history_days"]
            assert _get(params, "universe", "min_window_obs") == p["universe_min_window_obs"]
            assert _get(params, "legs", "entry_quantile") == p["entry_quantile"]
            assert _get(params, "legs", "exit_quantile") == p[exit_key]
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
        # the universe and sizing blocks are H3's (the YAMLs copy them verbatim from rank_carry.yaml)
        carry = load_strategy("rank_carry", "default").params
        momentum = load_strategy("rank_momentum", "default").params
        for key in ("universe", "sizing", "interval", "decision_hour_utc"):
            assert momentum[key] == carry[key], key

    def test_the_reworded_headers_left_the_hashes_of_the_calibration_record(self) -> None:
        """The sheet's B9: the headers name the document; ``config_hash`` hashes the mapping, so the hashes are those of
        ``docs/HYPOTHESIS_H4_calibration/outputs_e52.txt`` and section 12's record stands."""
        record = (ROOT / "docs" / "HYPOTHESIS_H4_calibration" / "outputs_e52.txt").read_text(encoding="utf-8")
        for name, prefix in (
            ("rank_momentum", "35c82254"),
            ("rank_momentum_buffered", "4fc7cf79"),
            ("naive_momentum", "84fd6255"),
        ):
            assert load_strategy(name, "default").config_hash.startswith(prefix), name
            assert f"`{prefix}`" in record, name
            header = [
                ln
                for ln in (ROOT / "config" / "strategies" / f"{name}.yaml").read_text(encoding="utf-8").splitlines()
                if ln.startswith("#")
            ]
            text = " ".join(ln.lstrip("# ") for ln in header)
            assert "fixed by docs/HYPOTHESIS_H4.md" in text and "PLACEHOLDER" not in text and "DRAFT" not in text, name

    def test_baseline_sizing_as_pre_registered(self, pre: Preregistered) -> None:
        p = pre.primary_params
        sizing = pre.family_block["baseline_sizing"]
        assert isinstance(sizing, Mapping) and sizing["naive_momentum"] == "vol_target_0.05"
        twin = load_strategy("naive_momentum", "default").params
        assert _get(twin, "signal", "lookback_days") == 21 and _get(twin, "signal", "skip_days") == 1
        for name in ("market_vol_targeted", "naive_carry", "naive_momentum"):
            vt = _get(load_strategy(name, "default").params, "sizing", "vol_target")
            assert isinstance(vt, Mapping) and vt["enabled"] is True
            assert vt["sigma_target_annual"] == p["sigma_target_annual"]
            assert vt["lookback_days"] == p["vol_lookback_days"]
        for name in ("market_ew", "market_vol_targeted", "naive_carry", "naive_momentum"):
            uni = load_strategy(name, "default").params["universe"]
            assert isinstance(uni, Mapping) and uni["top_n"] == p["universe_top_n"]
        ew = load_strategy("market_ew", "default").params
        assert _get(ew, "sizing", "gross_fraction") == 1.0 and _get(ew, "sizing", "vol_target", "enabled") is False
        btc = load_strategy("btc_buy_hold", "default").params
        assert _get(btc, "sizing", "gross_fraction") == 0.10 and btc["symbol"] == "BTCUSDT"

    def test_risk_envelope_file_equals_the_8_1_block_and_h3s(self, pre: Preregistered, h3: Preregistered) -> None:
        h4 = pre.raw["h4"]
        assert isinstance(h4, dict)
        envelope, e45 = h4["envelope"], h4["envelope_e45"]
        assert isinstance(envelope, dict) and isinstance(e45, dict)
        assert envelope == h3.family_block["envelope"] and e45 == h3.family_block["envelope_e45"], "carried over"
        source = h4["envelope_source"]
        assert isinstance(source, dict) and source["file"] == "config/risk/h3.yaml" and source["dev_stage"] == "none"
        limits = load_risk_limits(ROOT / "config" / "risk" / "h3.yaml")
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

    def test_execution_config_is_h3s_at_the_research_scale(self, pre: Preregistered) -> None:
        research = SimConfig.from_yaml(ROOT / "config" / "execution" / "h3_research.yaml")
        assert research.initial_equity_usd == Decimal(pre.initial_equity_usd)
        assert research.taker_fee_rate == Decimal(str(pre.costs["taker_fee"]))
        assert research.slippage_rate == Decimal(str(pre.costs["slippage"]))
        assert research.participation_cap == Decimal(str(pre.costs["participation_cap"]))


class TestTheRecord:
    """E-53, section 13 item 7: config/preregistration_h4.json pins the frozen document; the registry and the unlock
    read it. The SHA-256 is the committed file's; a change to the document fails these tests (sections 1–12 are never
    edited).
    """

    def test_the_record_pins_the_committed_document(self, pre: Preregistered) -> None:
        record = json.loads(H4_RECORD.read_text(encoding="utf-8"))
        assert record["hypothesis_family"] == "H4" and record["document"] == "docs/HYPOTHESIS_H4.md"
        assert (
            record["sha256"] == H4_FROZEN_SHA256 == hypothesis_sha256(H4_DOC) == recorded_hypothesis_sha256(H4_RECORD)
        )
        assert record["registered_utc"] == pre.registered_utc
        commit = record["registered_in_commit"]
        assert len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)
        assert "never edited" in record["note"] and "h4-frozen" in record["note"]
        assert governing_paths("H4").record == H4_RECORD == governing_paths("H4-dev").record
        h3 = json.loads(H3_RECORD.read_text(encoding="utf-8"))
        assert set(record) == set(h3), "the same shape as H3's record"

    def test_a_fresh_registry_imports_the_three_records_and_refuses_an_edited_document(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "t.db") as reg:
            rec = reg.preregistration("H4")
            assert rec is not None and rec.sha256 == H4_FROZEN_SHA256 and rec.document == "docs/HYPOTHESIS_H4.md"
            assert rec.source["hypothesis_family"] == "H4"
            assert [r.hypothesis_id for r in reg.preregistrations()] == ["H1", "H3", "H4"]
            again = reg.import_preregistration(H4_RECORD, hypothesis_path=H4_DOC)
            assert again == rec, "re-importing the same record is idempotent"
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert len(reg.preregistrations()) == 3, "bootstrapping again adds nothing"
        edited = tmp_path / "HYPOTHESIS_H4.md"
        edited.write_text(H4_DOC.read_text(encoding="utf-8") + "\nedit\n", encoding="utf-8")
        with TrialRegistry(tmp_path / "u.db") as reg, pytest.raises(RegistryError, match="edited after registration"):
            reg.import_preregistration(H4_RECORD, hypothesis_path=edited)

    def test_the_stage_5_hash_rule_holds_and_the_decided_family_is_refused_the_unlock(self, tmp_path: Path) -> None:
        """Moved at E-60 (it was ``test_stage_5_unlock_passes_require_hash_on_a_scratch_marker_only``): section 13 item
        7 was ``check_test_unlock(require_hash=True)`` passing with this document and its record, on a scratch marker.
        H4 is decided FAIL since, and a family that passed no validation never unlocks the test split: the call is
        refused before the hash rule is reached. What the item established stays pinned: the document still hashes to
        its record, and the Stage 5 rule passes, and refuses a tampered record, on a copy of this document that
        declares the undecided test family, with a record of its own."""
        marker = tmp_path / "scratch_test_split_opened.json"
        assert hypothesis_sha256(H4_DOC) == recorded_hypothesis_sha256(H4_RECORD) == H4_FROZEN_SHA256
        with pytest.raises(LockedTestSplitError, match="for family H4 .* it is decided FAIL"):
            check_test_unlock(
                True, H4_DOC, require_hash=True, record_path=H4_RECORD, marker_path=marker, opening_token="s"
            )
        assert not marker.exists()
        document, record = undecided_family(tmp_path, H4_DOC)
        check_test_unlock(True, document, require_hash=True, record_path=record, marker_path=marker, opening_token="s")
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID and opening.opening_token == "s"
        assert opening.document_sha256 == hypothesis_sha256(document) == opening.record_sha256 != H4_FROZEN_SHA256
        assert opening.document == str(document)
        assert not (ROOT / "config" / "test_split_opened.json").exists(), "the single opening has never been written"
        # a record whose hash differs from the document is refused before any marker is written
        tampered = tmp_path / "preregistration_h4_tampered.json"
        payload = json.loads(record.read_text(encoding="utf-8"))
        payload["sha256"] = "0" * 64
        tampered.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(LockedTestSplitError, match="differs from the pre-registered hash"):
            check_test_unlock(True, document, require_hash=True, record_path=tampered, marker_path=tmp_path / "m2.json")
        assert not (tmp_path / "m2.json").exists()


class TestTheDevelopmentHistoryIsInTheRegistry:
    """The sheet's D1, D2; section 13 item 2: the 83 train-only H4-dev rows, outside rule R1's count."""

    def test_a_fresh_bootstrap_holds_the_83_rows_outside_the_count(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "t.db") as reg:
            # Gate C of H4 (2026-11-04): the one decision-window trial h4-h4a-1x reads validation and counts (88);
            # the closure of H5 (2026-11-07): 69 train-only H5-dev rows, outside the count
            assert reg.count_all() == 88 and reg.count_all(all_splits=True) == 122 + 83 + 1 + 69 == 275
            assert reg.count("H4-dev") == 0 and reg.count("H4-dev", all_splits=True) == 83
            assert reg.count("H4") == 1 and reg.count("H4", all_splits=True) == 1, "the decision run of Gate C"
            rows = reg.trials("H4-dev")
            assert len(rows) == 83 and not any(t.reads_validation for t in rows)
            assert {t.status for t in rows} == {"completed"}
            assert {t.window_end_ms for t in rows} == {BURN_IN_END_MS}, "2021-01-31T23:59:59.999Z"
            h4_reads = [t.trial_id for t in reg.trials(reads_validation=True) if t.hypothesis_id in ("H4", "H4-dev")]
            assert h4_reads == ["h4-h4a-1x"], "the decision run is the family's only validation-reading trial"
            ids = {t.trial_id for t in rows}
            assert {"e51-rank_momentum-burnin", "e51-rank_momentum_buffered-burnin"} <= ids, "the sheet's D1"
            assert sum(i.startswith("e52-calibration-") for i in ids) == 11, "section 12.1"
            assert sum(i.startswith("e52-campaign-") for i in ids) == 70, "section 12.2"
            e51 = reg.get("e51-rank_momentum-burnin")
            assert e51 is not None and e51.purpose == "integration" and e51.git_sha.startswith("9291a6a")
            for row in rows:
                assert row.metrics is not None and "per_symbol" not in row.metrics, "E-45's stripping convention"
                assert "per_symbol_data_manifest_hash" not in row.notes
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert reg.count_all(all_splits=True) == 275 and reg.count_all() == 88, "the import is idempotent"

    def test_the_file_is_the_two_exports_and_the_two_e51_rows(self) -> None:
        calibration = ROOT / "docs" / "HYPOTHESIS_H4_calibration"
        raw = json.loads((ROOT / "config" / "registered_trials_h4_dev.json").read_text(encoding="utf-8"))
        ids = {str(t["trial_id"]) for t in raw["trials"]}
        exported: set[str] = set()
        for name in ("registry_rows_e52.json", "registry_rows_e52_campaign.json"):
            exported |= {
                str(r["trial_id"]) for r in json.loads((calibration / name).read_text(encoding="utf-8"))["rows"]
            }
        assert len(exported) == 81 and ids - exported == {
            "e51-rank_momentum-burnin",
            "e51-rank_momentum_buffered-burnin",
        }
        assert exported <= ids and "D1 and D2" in str(raw["note"])


class TestTheDraftLockBoundH4:
    """E-51 found that the registry guard did not restrict ``H4-dev`` while no document existed; the draft closed it
    (exercised on a draft copy since the freeze), and the frozen document admitted what the lock refused until the
    family was decided: since E-60 a validation read under ``H4`` or ``H4-dev`` is refused by the decision, and what a
    frozen document admits is exercised on a copy that declares the undecided test family."""

    def test_the_guard_refuses_a_validation_read_and_admits_a_train_only_trial(self, tmp_path: Path) -> None:
        draft = draft_copy_of_h4(tmp_path)
        assert document_status(draft) == STATUS_DRAFT and document_is_draft(draft)
        with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_H4"):
            guard_family_may_register("H4-dev", draft, reads_validation=True, trial_id="t")
        with pytest.raises(UnfrozenPreregistrationError, match="freeze"):
            guard_family_may_register("H4", draft, reads_validation=True)
        guard_family_may_register("H4-dev", draft, reads_validation=False)
        guard_family_may_register("H4", draft, reads_validation=False)
        # Moved at E-60: the frozen document admitted a validation-reading trial under its family. H4 is decided
        # FAIL (docs/decisions/gate_c_h4.md), so the same call is refused now; train-only stays admitted, and the
        # frozen text admits a validation read under a family that is not decided.
        for hypothesis_id in ("H4", "H4-dev"):
            with pytest.raises(DecidedFamilyError, match="family H4 is decided FAIL .2026-11-04"):
                guard_family_may_register(hypothesis_id, H4_DOC, reads_validation=True, trial_id="t")
            guard_family_may_register(hypothesis_id, H4_DOC, reads_validation=False, trial_id="t")
        guard_family_may_register(UNDECIDED_ID, undecided_document(tmp_path, H4_DOC), reads_validation=True)

    def test_the_harness_resolves_the_document_from_the_id_and_applies_the_lock(self, tmp_path: Path) -> None:
        draft = draft_copy_of_h4(tmp_path)
        validation = Splits.load().get("validation")
        ds, _ = h3_fixture_set(day0_ms=validation.start_ms)  # the fixture calendar inside the validation split
        reg = write_h3_registry(tmp_path / "registry.csv", ds)
        sim = SimConfig(initial_equity_usd=Decimal(10_000))
        with TrialRegistry(tmp_path / "trials.db") as trials:
            spec = set_spec(
                ds,
                reg,
                strategy="rank_momentum",
                trial_id="h4-validation",
                hypothesis_id="H4-dev",
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            assert PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "f", registry=trials).hypothesis_path == H4_DOC
            bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "v", registry=trials, hypothesis_path=draft)
            with pytest.raises(UnfrozenPreregistrationError, match="DRAFT"):
                bt.run()
            assert trials.count_all(all_splits=True) == 0 and not (tmp_path / "v" / "runs").exists()
            # the same strategy on a train-only window registers under H4-dev with reads_validation = 0
            ds_train, _ = h3_fixture_set()
            reg_train = write_h3_registry(tmp_path / "registry_train.csv", ds_train)
            spec = set_spec(
                ds_train,
                reg_train,
                strategy="rank_momentum",
                trial_id="h4-train",
                hypothesis_id="H4-dev",
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            result = PortfolioBacktest(spec, ds_train, artifacts_dir=tmp_path / "t", registry=trials).run()
            assert result.status == "completed"
            row = trials.get("h4-train")
            assert row is not None and row.reads_validation is False and row.hypothesis_id == "H4-dev"
            assert trials.count("H4-dev") == 0 and trials.count("H4-dev", all_splits=True) == 1
            assert trials.count_all() == 0, "a train-only trial never enters rule R1's count"
            # Moved at E-60: the frozen document admitted what its draft refused, the fixture inside the validation
            # split registered and counted under H4-dev. H4 is decided now: the same run is refused by the decision
            # before a row is registered, and the frozen text's admission is exercised under the undecided test
            # family, on a copy that declares it (synthetic bars; no real bar of the split is read here)
            spec = set_spec(
                ds,
                reg,
                strategy="rank_momentum",
                trial_id="h4-frozen-validation",
                hypothesis_id="H4-dev",
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            with pytest.raises(DecidedFamilyError, match="family H4 is decided FAIL"):
                PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "f2", registry=trials).run()
            assert trials.get("h4-frozen-validation") is None and trials.count_all() == 0
            assert not (tmp_path / "f2" / "runs").exists()
            spec = set_spec(
                ds,
                reg,
                strategy="rank_momentum",
                trial_id="hx-frozen-validation",
                hypothesis_id=UNDECIDED_ID,
                risk_limits=h3_test_limits(),
                sim_config=sim,
            )
            frozen = undecided_document(tmp_path, H4_DOC)
            result = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "f3", registry=trials, hypothesis_path=frozen
            ).run()
            assert result.status == "completed"
            row = trials.get("hx-frozen-validation")
            assert row is not None and row.reads_validation is True
            assert trials.count("H4-dev") == 0 and trials.count(UNDECIDED_ID) == 1 and trials.count_all() == 1

    def test_a_draft_cannot_unlock_the_test_split(self, tmp_path: Path) -> None:
        with pytest.raises(LockedTestSplitError, match="draft"):
            check_test_unlock(True, draft_copy_of_h4(tmp_path), marker_path=tmp_path / "m.json", opening_token="x")
        assert not (tmp_path / "m.json").exists()


def _get(params: object, *keys: str) -> object:
    node = params
    for key in keys:
        assert isinstance(node, Mapping), keys
        node = node[key]
    return node
