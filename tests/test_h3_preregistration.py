"""E-47 / E-48: docs/HYPOTHESIS_H3.md parses, governs, is never looser than H1, and matches the configuration files.

The document is frozen (E-48, 2026-10-28): the tests pin the family map, the ceiling, the frozen status and the
user's recorded decisions (docs/decisions/h3_freeze.md), the not-looser rule, the agreement of the strategy YAMLs and
config/risk/h3.yaml with §8.1, and the universe exclusion of §1.1 — not any decision-window number: there is none.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    ROOT,
    STATUS_FROZEN,
    LockedTestSplitError,
    check_test_unlock,
    document_is_draft,
    document_status,
    hypothesis_sha256,
    read_test_split_opening,
    recorded_hypothesis_sha256,
)
from cts.config.loader import PHASE2_RISK_LIMIT_KEYS, load_risk_limits
from cts.data.symbol_universe import KIND_TRADFI_PERPETUAL, read_universe_csv
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe
from cts.execution.sim import SimConfig
from cts.strategies.catalog import load_strategy
from cts.validation.families import governing_paths
from cts.validation.gate import GATE_CONSTANTS, KILL_LEVELS, GateError, gate_thresholds, load_thresholds, looser_than_h1
from cts.validation.hypothesis_doc import Preregistered, load_preregistered
from cts.validation.registry import RegistryError, TrialRegistry, bootstrap_registry, preregistration_record_files
from tests.decided_helpers import UNDECIDED_ID, undecided_family

H3_DOC = ROOT / "docs" / "HYPOTHESIS_H3.md"
H3_RECORD = ROOT / "config" / "preregistration_h3.json"
#: The SHA-256 of the committed docs/HYPOTHESIS_H3.md at the freeze (E-48, 2026-10-28); the file is never edited again.
H3_FROZEN_SHA256 = "b26f0299f32de13abaf32cd946202b9a9a6c73c10b60f04d9608bd36a176f62b"
DECISION_START_MS = 1612137600000  # 2021-02-01T00:00:00Z
DECISION_END_MS = 1748735999999  # 2025-05-31T23:59:59.999Z


@pytest.fixture(scope="module")
def pre() -> Preregistered:
    return load_preregistered(H3_DOC)


class TestParsesAndGoverns:
    def test_family_ceiling_and_frozen_status(self, pre: Preregistered) -> None:
        assert pre.hypothesis_family == "H3"
        # E-48: registered_utc carries the freeze instant (2026-10-28), so the document is frozen and not a draft
        assert pre.registered_utc is not None and pre.registered_utc.startswith("2026-10-28T")
        assert pre.registered_utc.endswith("Z") and pre.is_frozen and not document_is_draft(H3_DOC)
        assert document_status(H3_DOC) == STATUS_FROZEN
        assert pre.trial_ceiling == 80 and pre.planned_total == 30
        budget = pre.trial_budget
        # 39: rule R1's count at the freeze (the 38 of the draft plus probe-h1-val, docs/decisions/h3_freeze.md D1)
        assert budget["maximum"] == 66 and budget["count_all_at_freeze"] == 39 and budget["e0_sanity"] == 0
        assert "count_all_at_draft" not in budget
        assert pre.unit_notional_usd is None, "no fixed unit: a portfolio family sized by a volatility target"
        assert pre.initial_equity_usd == 10000 and pre.annualization_periods == 8760
        assert pre.cost_multipliers == (0.5, 1.0, 2.0, 3.0) and pre.alternative_timeframes == ()
        assert pre.decision_split == "train+validation" and pre.test_split_rule == GATE_H1_TEST_RULE

    def test_the_users_decisions_of_the_freeze_sheet_are_recorded(self, pre: Preregistered) -> None:
        """docs/decisions/h3_freeze.md A1–A4 and B6 in the §8.1 block (E-48)."""
        h3 = pre.family_block
        decisions = h3["decisions_pending_user"]
        assert isinstance(decisions, Mapping)
        assert decisions["decided_utc"] == "2026-10-28" and decisions["record"] == "docs/decisions/h3_freeze.md"
        assert decisions["decided"] == {
            "research_scale": 10000,
            "inconclusive_unlock": "option_a_paper_12m",
            "t9_reading": "a_both_quantities",
            "spend_validation_reading_trials": "proceed",
        }
        scale = h3["research_scale_usd"]
        assert isinstance(scale, Mapping) and scale["value"] == 10000 == pre.initial_equity_usd
        assert str(scale["status"]).startswith("decided_by_user_2026-10-28")
        assert scale["kind"] == "research_setting_not_capital_allocation"
        assert pre.execution_flags == {"exchange_step_sizes": True} and pre.exchange_step_sizes_for_decision_window
        t9 = pre.t9
        assert t9["criterion_reading"] == "bootstrap_no_halt" and t9["both_below"] == 0.25
        assert t9["quantities"] == ["usd_pnl_additive", "returns_on_equity_compounded"]
        assert (ROOT / "docs" / "decisions" / "h3_freeze.md").is_file()
        text = H3_DOC.read_text(encoding="utf-8")
        for item in ("A1", "A2", "A3", "A4", "B2", "B3", "B6", "C3", "C13", "D1", "D3", "D5", "D6"):
            assert f"`docs/decisions/h3_freeze.md` {item}" in text or f"sheet item {item}" in text, item

    def test_grid_is_18_points_with_the_primary_inside(self, pre: Preregistered) -> None:
        points = pre.grid_points()
        assert len(points) == 18 and (3, 30, 20) in points and len(set(points)) == 18
        assert pre.grid == {"lookback_days": (1, 3, 7), "universe_top_n": (20, 30, 40), "leg_quantile_pct": (20, 30)}

    def test_decision_window_is_the_accepted_one_and_the_header_says_frozen(self, pre: Preregistered) -> None:
        window = pre.raw["decision_window"]
        assert isinstance(window, dict)
        assert window["start"] == "2021-02-01T00:00:00.000Z" and window["end"] == "2025-05-31T23:59:59.999Z"
        assert window["hours"] == 37944
        assert window["days"] == 1581 == (DECISION_END_MS + 1 - DECISION_START_MS) // 86_400_000
        text = H3_DOC.read_text(encoding="utf-8")
        assert text.startswith("# Pre-registration — hypothesis family H3")
        assert "**Status: FROZEN (E-48, 2026-10-28).**" in text.splitlines()[2]
        assert "DRAFT — NOT FROZEN" not in text and "DECISION PENDING" not in text and "DECISION_PENDING" not in text
        assert "docs/HYPOTHESIS_H3_ERRATA.md" in text and (ROOT / "docs" / "HYPOTHESIS_H3_ERRATA.md").is_file()


class TestTheRecord:
    """E-48, §13 item 7: config/preregistration_h3.json pins the frozen document; the registry and the unlock read it.

    The SHA-256 is the committed file's; a change to the document fails these tests (sections 1–12 are never edited).
    """

    def test_the_record_pins_the_committed_document(self, pre: Preregistered) -> None:
        record = json.loads(H3_RECORD.read_text(encoding="utf-8"))
        assert record["hypothesis_family"] == "H3" and record["document"] == "docs/HYPOTHESIS_H3.md"
        assert (
            record["sha256"] == H3_FROZEN_SHA256 == hypothesis_sha256(H3_DOC) == recorded_hypothesis_sha256(H3_RECORD)
        )
        assert record["registered_utc"] == pre.registered_utc == "2026-10-28T00:09:16Z"
        commit = record["registered_in_commit"]
        assert len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)
        assert "never edited" in record["note"] and "h3-frozen" in record["note"]
        assert governing_paths("H3").record == H3_RECORD == governing_paths("H3-dev").record
        assert preregistration_record_files()[0] == H3_RECORD, "the first family frozen after H1"
        h1 = json.loads((ROOT / "config" / "preregistration.json").read_text(encoding="utf-8"))
        assert set(record) == set(h1), "the same shape as H1's record"

    def test_a_fresh_registry_imports_the_record_and_refuses_an_edited_document(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "t.db") as reg:
            rec = reg.preregistration("H3")
            assert rec is not None and rec.sha256 == H3_FROZEN_SHA256 and rec.document == "docs/HYPOTHESIS_H3.md"
            assert rec.registered_utc == "2026-10-28T00:09:16Z" and rec.source["hypothesis_family"] == "H3"
            imported = len(reg.preregistrations())
            assert [r.hypothesis_id for r in reg.preregistrations()][:2] == ["H1", "H3"]
            again = reg.import_preregistration(H3_RECORD, hypothesis_path=H3_DOC)
            assert again == rec, "re-importing the same record is idempotent"
        with bootstrap_registry(tmp_path / "t.db") as reg:
            assert len(reg.preregistrations()) == imported, "bootstrapping again adds nothing"
        edited = tmp_path / "HYPOTHESIS_H3.md"
        edited.write_text(H3_DOC.read_text(encoding="utf-8") + "\nedit\n", encoding="utf-8")
        with TrialRegistry(tmp_path / "u.db") as reg, pytest.raises(RegistryError, match="edited after registration"):
            reg.import_preregistration(H3_RECORD, hypothesis_path=edited)
        # H1's record may not masquerade as a family record
        with pytest.raises(RegistryError, match="family H1"):
            bootstrap_registry(tmp_path / "v.db", family_record_paths=[ROOT / "config" / "preregistration.json"])

    def test_the_stage_5_hash_rule_holds_and_the_decided_family_is_refused_the_unlock(self, tmp_path: Path) -> None:
        """Moved at E-60 (it was ``test_stage_5_unlock_passes_require_hash_on_a_scratch_marker_only``): §13 item 7 was
        ``check_test_unlock(require_hash=True)`` passing with this document and its record against a scratch marker.
        H3 is decided FAIL since, and a family that passed no validation never unlocks the test split: the call is
        refused before the hash rule is reached. What the item established stays pinned: the document still hashes to
        its record, and the Stage 5 rule passes, and refuses a tampered record, on a copy of this document that
        declares the undecided test family, with a record of its own."""
        marker = tmp_path / "scratch_test_split_opened.json"
        assert hypothesis_sha256(H3_DOC) == recorded_hypothesis_sha256(H3_RECORD) == H3_FROZEN_SHA256
        with pytest.raises(LockedTestSplitError, match="for family H3 .* it is decided FAIL"):
            check_test_unlock(
                True, H3_DOC, require_hash=True, record_path=H3_RECORD, marker_path=marker, opening_token="s"
            )
        assert not marker.exists()
        document, record = undecided_family(tmp_path, H3_DOC)
        check_test_unlock(True, document, require_hash=True, record_path=record, marker_path=marker, opening_token="s")
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID and opening.opening_token == "s"
        assert opening.document_sha256 == hypothesis_sha256(document) == opening.record_sha256 != H3_FROZEN_SHA256
        assert opening.document == str(document)
        assert not (ROOT / "config" / "test_split_opened.json").exists(), "the single opening has never been written"
        # a record whose hash differs from the document is refused before any marker is written
        tampered = tmp_path / "preregistration_h3_tampered.json"
        payload = json.loads(record.read_text(encoding="utf-8"))
        payload["sha256"] = "0" * 64
        tampered.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(LockedTestSplitError, match="differs from the pre-registered hash"):
            check_test_unlock(True, document, require_hash=True, record_path=tampered, marker_path=tmp_path / "m2.json")
        assert not (tmp_path / "m2.json").exists()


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
        """Freeze checklist item 5: the stock and commodity perpetuals of 2025-12 are outside the window by rule, and
        since the freeze the universe loader excludes the kind by its contract_type field (E-48, sheet item D5)."""
        universe = read_universe_csv(ROOT / "config" / "symbol_universe.csv")
        tradfi = {s: row for s, row in universe.rows.items() if row.contract_type == "TRADIFI_PERPETUAL"}
        inside = [
            s for s, row in tradfi.items() if row.onboard_date_ms is None or row.onboard_date_ms <= DECISION_END_MS
        ]
        assert inside == [] and len(tradfi) == 212
        assert all(row.kind == KIND_TRADFI_PERPETUAL for row in tradfi.values())
        assert set(universe.symbols()).isdisjoint(tradfi), "the loader's default kinds leave them out"
        with pytest.raises(UniverseRegistryError, match="TRADIFI_PERPETUAL"):
            registry_from_universe(universe, ["AAPLUSDT"])


GATE_H1_TEST_RULE = "once_single_configuration_higher_validation_dsr"


def _get(params: object, *keys: str) -> object:
    node = params
    for key in keys:
        assert isinstance(node, Mapping), keys
        node = node[key]
    return node
