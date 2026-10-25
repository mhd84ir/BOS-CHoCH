"""E-47: docs/HYPOTHESIS_H3.md (DRAFT) parses, governs, is never looser than H1, and matches the configuration files.

The document is a draft: the tests pin what must already be true (the family map, the ceiling, the draft lock, the
not-looser rule, the agreement of the strategy YAMLs and config/risk/h3.yaml with §8.1) and what the freeze changes
(``registered_utc``), not any decision-window number — there is none.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, ROOT, document_is_draft
from cts.config.loader import PHASE2_RISK_LIMIT_KEYS, load_risk_limits
from cts.data.symbol_universe import read_universe_csv
from cts.execution.sim import SimConfig
from cts.strategies.catalog import load_strategy
from cts.validation.gate import GATE_CONSTANTS, KILL_LEVELS, GateError, gate_thresholds, load_thresholds, looser_than_h1
from cts.validation.hypothesis_doc import Preregistered, load_preregistered

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
DECISION_START_MS = 1612137600000  # 2021-02-01T00:00:00Z
DECISION_END_MS = 1748735999999  # 2025-05-31T23:59:59.999Z


@pytest.fixture(scope="module")
def pre() -> Preregistered:
    return load_preregistered(H3_DOC)


class TestParsesAndGoverns:
    def test_family_ceiling_and_draft_status(self, pre: Preregistered) -> None:
        assert pre.hypothesis_family == "H3"
        assert pre.registered_utc == "DRAFT" and not pre.is_frozen and document_is_draft(H3_DOC)
        assert pre.trial_ceiling == 80 and pre.planned_total == 30
        budget = pre.trial_budget
        assert budget["maximum"] == 66 and budget["count_all_at_draft"] == 38 and budget["e0_sanity"] == 0
        assert pre.unit_notional_usd is None, "no fixed unit: a portfolio family sized by a volatility target"
        assert pre.initial_equity_usd == 10000 and pre.annualization_periods == 8760
        assert pre.cost_multipliers == (0.5, 1.0, 2.0, 3.0) and pre.alternative_timeframes == ()
        assert pre.decision_split == "train+validation" and pre.test_split_rule == GATE_H1_TEST_RULE

    def test_grid_is_18_points_with_the_primary_inside(self, pre: Preregistered) -> None:
        points = pre.grid_points()
        assert len(points) == 18 and (3, 30, 20) in points and len(set(points)) == 18
        assert pre.grid == {"lookback_days": (1, 3, 7), "universe_top_n": (20, 30, 40), "leg_quantile_pct": (20, 30)}

    def test_decision_window_is_the_accepted_one_and_the_header_says_draft(self, pre: Preregistered) -> None:
        window = pre.raw["decision_window"]
        assert isinstance(window, dict)
        assert window["start"] == "2021-02-01T00:00:00.000Z" and window["end"] == "2025-05-31T23:59:59.999Z"
        assert window["hours"] == 37944
        assert window["days"] == 1581 == (DECISION_END_MS + 1 - DECISION_START_MS) // 86_400_000
        text = H3_DOC.read_text(encoding="utf-8")
        assert text.startswith("# Pre-registration draft — hypothesis family H3")
        assert "DRAFT — NOT FROZEN" in text.splitlines()[2]
        assert "DECISION PENDING: user" in text


class TestNeverLooserThanH1:
    def test_thresholds_are_at_least_as_demanding(self, pre: Preregistered) -> None:
        parsed = load_thresholds(H3_DOC, require_match=True)  # refuses a looser family
        assert looser_than_h1(parsed) == []
        t, own = parsed, gate_thresholds()
        assert t.min_closed_trades == 500 >= own.min_closed_trades
        assert t.baseline_superiority == ("market_ew", "naive_carry")
        assert t.sharpe_difference_ci_excludes_zero_vs == "naive_carry"
        assert t.test_split_above_baselines == ("market_ew", "flat")
        for key in ("e2_gross_minus_net_sharpe_max", "e3_funding_share_of_gross_pnl_max"):
            assert t.kill_levels[key] <= KILL_LEVELS[key]
        assert t.kill_levels["e6_plateau_score_min"] >= KILL_LEVELS["e6_plateau_score_min"]
        # the H3-only additions exist (restated T4, the funding regime, E8 and E9)
        th = pre.thresholds
        assert th["min_full_book_decision_days"] == 100 and th["funding_regime_sharpe_floor"] == -0.5
        for key in (
            "e2_expectancy_ratio_of_sums_min",
            "e3_net_funding_received_min",
            "e3_price_consumption_of_net_funding_max",
            "e5_min_positive_calendar_years",
            "e8_top3_share_of_net_pnl_max",
            "e8_net_pnl_without_top3_min",
            "e9_net_pnl_without_forced_closed_min",
            "e9_forced_closed_share_of_net_max",
        ):
            assert key in pre.kill_levels, key
        # every H1 numeric threshold is still present with a value no looser than the constant
        for key, value in GATE_CONSTANTS.items():
            assert key in th, key
            if isinstance(value, int | float) and not isinstance(value, bool):
                assert isinstance(th[key], int | float)

    def test_a_loosened_copy_is_refused(self, tmp_path: Path) -> None:
        text = H3_DOC.read_text(encoding="utf-8")
        assert "  min_closed_trades: 500\n" in text
        loose = tmp_path / "H3_loose.md"
        loose.write_text(text.replace("  min_closed_trades: 500\n", "  min_closed_trades: 90\n"), encoding="utf-8")
        with pytest.raises(GateError, match="loosens"):
            load_thresholds(loose, require_match=True)
        loose.write_text(
            text.replace("  e8_top3_share_of_net_pnl_max: 0.5\n", "  e8_top3_share_of_net_pnl_max: 0.9\n").replace(
                "  e3_funding_share_of_gross_pnl_max: 0.5\n", "  e3_funding_share_of_gross_pnl_max: 0.6\n"
            ),
            encoding="utf-8",
        )
        with pytest.raises(GateError, match="kill_levels.e3_funding_share_of_gross_pnl_max"):
            load_thresholds(loose, require_match=True)

    def test_h1_document_still_requires_exact_equality(self) -> None:
        assert load_thresholds(DEFAULT_HYPOTHESIS_PATH, require_match=True) == gate_thresholds()


class TestConfigurationFilesMatchTheDocument:
    def test_strategy_yamls_carry_the_primary_configuration(self, pre: Preregistered) -> None:
        p = pre.primary_params
        for name, exit_key in (("rank_carry", "exit_quantile_h3a"), ("rank_carry_buffered", "exit_quantile_h3b")):
            cfg = load_strategy(name, "default")
            params = cfg.params
            assert params["decision_hour_utc"] == p["decision_hour_utc"]
            assert _get(params, "signal", "lookback_days") == p["signal_lookback_days"]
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
            assert "PLACEHOLDER" not in Path(cfg.source).read_text(encoding="utf-8")

    def test_baseline_sizing_as_pre_registered(self, pre: Preregistered) -> None:
        p = pre.primary_params
        ew = load_strategy("market_ew", "default").params
        assert _get(ew, "sizing", "gross_fraction") == 1.0 and _get(ew, "sizing", "vol_target", "enabled") is False
        for name in ("market_vol_targeted", "naive_carry"):
            vt = _get(load_strategy(name, "default").params, "sizing", "vol_target")
            assert isinstance(vt, Mapping) and vt["enabled"] is True
            assert vt["sigma_target_annual"] == p["sigma_target_annual"]
            assert vt["lookback_days"] == p["vol_lookback_days"]
        for name in ("market_ew", "market_vol_targeted", "naive_carry"):
            uni = load_strategy(name, "default").params["universe"]
            assert isinstance(uni, Mapping) and uni["top_n"] == p["universe_top_n"]
        btc = load_strategy("btc_buy_hold", "default").params
        assert _get(btc, "sizing", "gross_fraction") == 0.10 and _get(btc, "sizing", "vol_target", "enabled") is False
        assert btc["symbol"] == "BTCUSDT"

    def test_risk_envelope_file_equals_the_8_1_block(self, pre: Preregistered) -> None:
        h3 = pre.raw["h3"]
        assert isinstance(h3, dict)
        envelope = h3["envelope"]
        assert isinstance(envelope, dict)
        limits = load_risk_limits(ROOT / "config" / "risk" / "h3.yaml")
        assert limits.drawdown_halt_cooldown_hours == envelope["drawdown_halt_cooldown_hours"] == 48
        assert limits.drawdown_stop_pct == Decimal(str(envelope["drawdown_stop_pct"])) == Decimal("25.0")
        for key in (
            "max_position_notional_usd",
            "max_order_notional_usd",
            "min_order_notional_usd",
            "max_leverage",
            "max_daily_loss_pct",
            "drawdown_halt_pct",
            "max_funding_rate_abs",
            "max_realized_vol_multiple",
        ):
            assert Decimal(str(getattr(limits, key))) == Decimal(str(envelope[key])), key
        assert limits.stale_bar_intervals == envelope["stale_bar_intervals"] == 2
        # E-45: every Phase-2 key of §7.2–§7.6 is explicit in the file and equals the block (and envelope_e45)
        e45 = h3["envelope_e45"]
        assert isinstance(e45, dict)
        for key in (
            "per_asset_fraction_of_equity",
            "net_drift_fraction_of_equity_max",
            "btc_equivalent_exposure_fraction_max",
            "liquidity_cap_fraction_of_median_daily_volume",
        ):
            assert Decimal(str(getattr(limits, key))) == Decimal(str(envelope[key])) == Decimal(str(e45[key])), key
        for key in ("beta_lookback_decisions", "beta_min_pairs"):
            assert getattr(limits, key) == envelope[key] == e45[key], key
        window = e45["delisting_window"]
        assert isinstance(window, dict)
        assert limits.delisting_missing_settlement_intervals == envelope["delisting_missing_settlement_intervals"]
        assert limits.delisting_missing_settlement_intervals == window["missing_settlement_intervals"] == 2
        assert limits.delisting_zero_volume_bars == envelope["delisting_zero_volume_bars"] == window["zero_volume_bars"]
        assert limits.delisting_zero_volume_bars == 24 and window["stale_bar_intervals"] == limits.stale_bar_intervals
        assert set(PHASE2_RISK_LIMIT_KEYS) <= set(envelope) and set(envelope) <= set(limits.__slots__)
        assert limits.phase2_keys_set == tuple(PHASE2_RISK_LIMIT_KEYS), "every Phase-2 key is explicit in h3.yaml"
        assert e45["hedged_book_only_limits"] == ["net_drift", "btc_equivalent_exposure"]
        # never looser than phase1 on the limits phase1 has, except the two order bounds the document resizes (§3.4,
        # §7.2)
        # (the per-asset cap is a fraction of equity there, not a multiple of a unit)
        phase1 = load_risk_limits(ROOT / "config" / "risk" / "phase1.yaml")
        assert limits.max_leverage == phase1.max_leverage and limits.max_daily_loss_pct == phase1.max_daily_loss_pct
        assert limits.drawdown_halt_pct == phase1.drawdown_halt_pct
        assert limits.max_funding_rate_abs == phase1.max_funding_rate_abs
        assert limits.max_realized_vol_multiple == phase1.max_realized_vol_multiple
        assert phase1.phase2_keys_set == (), "phase1.yaml sets no Phase-2 key (H1 behaviour unchanged)"

    def test_execution_config_is_phase1_at_the_research_scale(self, pre: Preregistered) -> None:
        research = SimConfig.from_yaml(ROOT / "config" / "execution" / "h3_research.yaml")
        phase1 = SimConfig.from_yaml(ROOT / "config" / "execution" / "phase1.yaml")
        assert research.initial_equity_usd == Decimal(pre.initial_equity_usd)
        assert research.taker_fee_rate == phase1.taker_fee_rate == Decimal(str(pre.costs["taker_fee"]))
        assert research.slippage_rate == phase1.slippage_rate == Decimal(str(pre.costs["slippage"]))
        assert research.participation_cap == phase1.participation_cap == Decimal(str(pre.costs["participation_cap"]))

    def test_no_tradifi_perpetual_lists_inside_the_decision_window(self) -> None:
        """Freeze checklist item 5: the stock and commodity perpetuals of 2025-12 are outside the window by rule."""
        universe = read_universe_csv(ROOT / "config" / "symbol_universe.csv")
        inside = [
            s
            for s, row in universe.rows.items()
            if row.contract_type == "TRADIFI_PERPETUAL"
            and row.onboard_date_ms is not None
            and row.onboard_date_ms <= DECISION_END_MS
        ]
        assert inside == []


GATE_H1_TEST_RULE = "once_single_configuration_higher_validation_dsr"


def _get(params: object, *keys: str) -> object:
    node = params
    for key in keys:
        assert isinstance(node, Mapping), keys
        node = node[key]
    return node
