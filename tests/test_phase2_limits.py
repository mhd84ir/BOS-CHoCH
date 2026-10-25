"""E-45 Phase-2 envelope, part 1: the loader's optional keys, the policy, and the engine-side limits.

The engine-side limits of docs/HYPOTHESIS_H3.md §7 are the per-asset cap as a fraction of current equity (§7.2),
the liquidity cap per order (§7.5) and the delisting-window gate (§7.6). Every key is optional: ``phase1.yaml``
sets none, so family H1 keeps its behaviour and its hash (``tests/test_risk_resumable_halt.py`` pins the hash).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.config.loader import (
    BETA_LIMIT_KEYS,
    DELISTING_WINDOW_KEYS,
    OPTIONAL_RISK_LIMIT_KEYS,
    PHASE2_RISK_LIMIT_KEYS,
    RISK_LIMIT_KEYS,
    ConfigError,
    RiskLimits,
    load_risk_limits,
)
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.data.symbol_registry import SymbolRegistry
from cts.risk.engine import MarketState, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, PolicyError, RiskPolicy
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import make_bar

ROOT = Path(__file__).resolve().parent.parent
H3_YAML = ROOT / "config" / "risk" / "h3.yaml"
D = Decimal
P = D(100)  # price of the fixture symbol: 1 unit = 100 USD
BASE: Mapping[str, object] = {
    "max_position_notional_usd": 1500,
    "max_order_notional_usd": 1500,
    "min_order_notional_usd": 10,
    "max_leverage": 1.0,
    "max_daily_loss_pct": 3.0,
    "drawdown_halt_pct": 15.0,
    "max_funding_rate_abs": 0.003,
    "max_realized_vol_multiple": 3.0,
    "stale_bar_intervals": 2,
}
PHASE2: Mapping[str, object] = {
    "per_asset_fraction_of_equity": 0.15,
    "net_drift_fraction_of_equity_max": 0.10,
    "btc_equivalent_exposure_fraction_max": 0.10,
    "beta_lookback_decisions": 30,
    "beta_min_pairs": 20,
    "liquidity_cap_fraction_of_median_daily_volume": 0.005,
    "delisting_missing_settlement_intervals": 2,
    "delisting_zero_volume_bars": 24,
}


def limits(**extra: object) -> RiskLimits:
    return RiskLimits.from_mapping({"limits": {**BASE, **extra}}, source="phase2-test")


def policy(**extra: object) -> RiskPolicy:
    return RiskPolicy(limits(**extra), SymbolRegistry.load(), MS_PER_HOUR)


def engine(**extra: object) -> RiskEngine:
    return RiskEngine(policy(**extra), ApprovalLedger(":memory:"))


def _bar(i: int = 0, close: Decimal = P) -> Bar:
    return make_bar(i, close, close, close, close)


class TestLoader:
    def test_phase1_sets_no_phase2_key_and_the_keys_are_disjoint(self) -> None:
        p1 = load_risk_limits(DEFAULT_RISK_CONFIG_PATH)
        assert p1.phase2_keys_set == () and not p1.beta_limit_enabled and not p1.delisting_window_enabled
        assert all(getattr(p1, k) is None for k in PHASE2_RISK_LIMIT_KEYS)
        assert not set(PHASE2_RISK_LIMIT_KEYS) & (set(RISK_LIMIT_KEYS) | set(OPTIONAL_RISK_LIMIT_KEYS))
        assert set(OPTIONAL_RISK_LIMIT_KEYS) == {"drawdown_halt_cooldown_hours", "drawdown_stop_pct"}, "E-33 untouched"
        assert set(BETA_LIMIT_KEYS) | set(DELISTING_WINDOW_KEYS) < set(PHASE2_RISK_LIMIT_KEYS)
        # the same mapping with and without a None-valued absence hashes identically: absence is the H1 state
        assert limits().config_hash == RiskLimits.from_mapping({"limits": dict(BASE)}).config_hash

    def test_h3_yaml_sets_every_phase2_key_with_the_section_7_values(self) -> None:
        h3 = load_risk_limits(H3_YAML)
        assert h3.phase2_keys_set == tuple(PHASE2_RISK_LIMIT_KEYS)
        assert h3.per_asset_fraction_of_equity == D("0.15") and h3.net_drift_fraction_of_equity_max == D("0.1")
        assert h3.btc_equivalent_exposure_fraction_max == D("0.1")
        assert h3.beta_lookback_decisions == 30 and h3.beta_min_pairs == 20
        assert h3.liquidity_cap_fraction_of_median_daily_volume == D("0.005")
        assert h3.delisting_missing_settlement_intervals == 2 and h3.delisting_zero_volume_bars == 24
        assert h3.beta_limit_enabled and h3.delisting_window_enabled
        assert h3.config_hash != limits().config_hash

    def test_values_are_validated(self) -> None:
        for key in (
            "per_asset_fraction_of_equity",
            "net_drift_fraction_of_equity_max",
            "liquidity_cap_fraction_of_median_daily_volume",
        ):
            with pytest.raises(ConfigError, match=r"\(0, 1\]"):
                limits(**{key: 0})
            with pytest.raises(ConfigError, match=r"\(0, 1\]"):
                limits(**{key: 1.5})
            assert getattr(limits(**{key: 1}), key) == D(1)
        with pytest.raises(ConfigError, match="set together"):
            limits(btc_equivalent_exposure_fraction_max=0.1)
        with pytest.raises(ConfigError, match="set together"):
            limits(beta_lookback_decisions=30, beta_min_pairs=20)
        with pytest.raises(ConfigError, match="must not exceed beta_lookback_decisions"):
            limits(btc_equivalent_exposure_fraction_max=0.1, beta_lookback_decisions=10, beta_min_pairs=20)
        with pytest.raises(ConfigError, match=">= 2"):
            limits(btc_equivalent_exposure_fraction_max=0.1, beta_lookback_decisions=1, beta_min_pairs=1)
        with pytest.raises(ConfigError, match="integer"):
            limits(btc_equivalent_exposure_fraction_max=0.1, beta_lookback_decisions=30.0, beta_min_pairs=20)
        with pytest.raises(ConfigError, match="set together"):
            limits(delisting_zero_volume_bars=24)
        with pytest.raises(ConfigError, match=">= 1"):
            limits(delisting_missing_settlement_intervals=0, delisting_zero_volume_bars=24)
        with pytest.raises(ConfigError, match="unknown"):
            limits(delisting_window_bars=3)
        both = limits(**PHASE2)
        assert both.phase2_keys_set == tuple(PHASE2_RISK_LIMIT_KEYS)
        # each independent limit can be set alone
        assert limits(per_asset_fraction_of_equity=0.15).phase2_keys_set == ("per_asset_fraction_of_equity",)
        assert limits(liquidity_cap_fraction_of_median_daily_volume=0.005).liquidity_cap_fraction_of_median_daily_volume


class TestPolicy:
    def test_snapshot_and_cap_without_the_keys_are_the_h1_ones(self) -> None:
        p1 = RiskPolicy.from_yaml()
        snap = p1.snapshot()
        assert all(snap[k] is None for k in PHASE2_RISK_LIMIT_KEYS)
        assert p1.position_cap_usd(D(10)) == p1.position_cap_usd(None) == p1.max_position_notional_usd == D(5000)
        assert p1.liquidity_cap_fraction is None and not p1.delisting_window_enabled
        assert p1.net_drift_fraction_max is None and p1.btc_equivalent_fraction_max is None

    def test_snapshot_carries_the_keys_and_the_cap_is_the_smaller_of_the_two(self) -> None:
        pol = RiskPolicy.from_yaml(H3_YAML)
        snap = pol.snapshot()
        assert snap["per_asset_fraction_of_equity"] == "0.15" and snap["beta_lookback_decisions"] == 30
        assert snap["delisting_zero_volume_bars"] == 24
        assert snap["liquidity_cap_fraction_of_median_daily_volume"] == "0.005"
        assert pol.policy_hash != RiskPolicy.from_yaml().policy_hash
        assert pol.position_cap_usd(D(10_000)) == D("1500.00"), "0.15 × 10,000 = 1,500: the fixed cap at the scale"
        assert pol.position_cap_usd(D(5_000)) == D("750.00"), "the fraction binds when equity falls"
        assert pol.position_cap_usd(D(100_000)) == D(1500), "the fixed cap stays a ceiling when equity grows"
        assert pol.position_cap_usd(D(-5)) == D(0) and pol.position_cap_usd(None) == D(1500)
        assert pol.delisting_window_enabled and pol.beta_lookback_decisions == 30 and pol.beta_min_pairs == 20
        with pytest.raises(PolicyError):
            RiskPolicy(limits(), SymbolRegistry.load(), 0)

    def test_config_records_list_the_keys_only_when_set(self) -> None:
        from tests.harness_helpers import make_spec
        from tests.synthetic import random_walk_bars

        bars = random_walk_bars(30, seed=3)
        spec = make_spec(bars, strategy="buy_hold", variant="default", start_index=5, trial_id="x")
        record = spec.config_record()["risk"]
        assert isinstance(record, dict)
        assert not set(PHASE2_RISK_LIMIT_KEYS) & set(record["limits"]), "a phase1 run's config.json is unchanged"
        h3 = dataclasses.replace(spec, risk_limits=load_risk_limits(H3_YAML)).config_record()["risk"]
        assert isinstance(h3, dict) and set(PHASE2_RISK_LIMIT_KEYS) <= set(h3["limits"])
        assert h3["limits"]["per_asset_fraction_of_equity"] == "0.15" and h3["limits"]["beta_min_pairs"] == 20


class TestEnginePerAssetFraction:
    def test_opening_intent_above_the_fraction_cap_is_reduced_then_refused(self) -> None:
        eng = engine(per_asset_fraction_of_equity=0.15)
        bar = _bar()
        book = FakeBook(D(5_000))  # cap = min(1,500, 0.15 × 5,000 = 750)
        eng.on_bar(book, market(bar))
        d = eng.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == D("750.00") and d.reasons == ("reduced:position_limit",)
        book.set_position(SYMBOL, D("7.5"), P)  # 750 long: at the cap
        d = eng.evaluate(intent(bar, "buy", "100"), book, market(bar))
        assert not d.approved and d.reasons == ("position_limit",)
        # a reduce-only exit passes regardless of the cap (RISK_POLICY §4)
        assert eng.evaluate(intent(bar, "sell", "750", reduce_only=True), book, market(bar)).approved
        assert eng.position_cap_usd(SYMBOL, D(5_000)) == D("750.00") and eng.position_cap_usd(SYMBOL) == D(1500)

    def test_without_the_key_the_cap_is_the_fixed_usd_value(self) -> None:
        eng = engine()
        bar = _bar()
        book = FakeBook(D(5_000))
        eng.on_bar(book, market(bar))
        d = eng.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == D(1000) and d.reasons == ()
        assert eng.position_cap_usd(SYMBOL, D(5_000)) == D(1500)

    def test_the_fraction_cap_is_halved_with_the_volatility_limit_and_tracks_equity(self) -> None:
        eng = engine(per_asset_fraction_of_equity=0.5)
        bar = _bar()
        book = FakeBook(D(1_000))
        eng.on_bar(book, market(bar))
        eng._vol_active[SYMBOL] = True  # the abnormal-volatility state halves the cap in force
        assert eng.position_cap_usd(SYMBOL, D(1_000)) == D("250.0")
        book.equity_usd = D(2_000)
        assert eng.position_cap_usd(SYMBOL, book.equity_usd) == D("500.0")


class TestEngineLiquidityCap:
    def test_within_the_cap_passes_above_it_is_reduced_never_refused(self) -> None:
        eng = engine(liquidity_cap_fraction_of_median_daily_volume=0.005)
        bar = _bar()
        book = FakeBook(D(100_000))
        eng.on_bar(book, market(bar))
        liquid = MarketState(
            bar=bar,
            now_ms=bar.close_time_ms,
            mark_price=P,
            last_funding_rate=D("0.0001"),
            median_daily_quote_volume_usd=D(1_000_000),
        )  # cap 5,000
        d = eng.evaluate(intent(bar, "buy", "1200"), book, liquid)
        assert d.approved and d.approved_notional_usd == D(1200) and d.reasons == ()
        thin = MarketState(
            bar=bar,
            now_ms=bar.close_time_ms,
            mark_price=P,
            last_funding_rate=D("0.0001"),
            median_daily_quote_volume_usd=D(100_000),
        )  # cap 500
        d = eng.evaluate(intent(bar, "buy", "1200"), book, thin)
        assert d.approved and d.approved_notional_usd == D("500.000") and d.reasons == ("reduced:liquidity_cap",)
        # the reduction then meets the other reductions: the fraction cap on top of the liquidity cap
        eng2 = engine(liquidity_cap_fraction_of_median_daily_volume=0.005, per_asset_fraction_of_equity=0.15)
        eng2.on_bar(book, market(bar))
        small = FakeBook(D(2_000))  # per-asset cap 300 < liquidity cap 500
        d = eng2.evaluate(intent(bar, "buy", "1200"), small, thin)
        assert d.approved and d.approved_notional_usd == D("300.00")
        assert d.reasons == ("reduced:liquidity_cap", "reduced:position_limit")
        # a reduction below the engine minimum is refused with both reasons recorded
        dust = MarketState(
            bar=bar,
            now_ms=bar.close_time_ms,
            mark_price=P,
            last_funding_rate=D("0.0001"),
            median_daily_quote_volume_usd=D(1_000),
        )  # cap 5 < min order 10
        d = eng.evaluate(intent(bar, "buy", "100"), book, dust)
        assert not d.approved and d.reasons == ("reduced:liquidity_cap", "reduced_below_min_order_notional")

    def test_unknown_or_zero_measure_fails_closed_and_exits_pass(self) -> None:
        eng = engine(liquidity_cap_fraction_of_median_daily_volume=0.005)
        bar = _bar()
        book = FakeBook(D(10_000))
        eng.on_bar(book, market(bar))
        d = eng.evaluate(intent(bar, "buy", "100"), book, market(bar))  # no measure in the market state
        assert not d.approved and d.reasons == ("liquidity_measure_unknown",)
        zero = MarketState(
            bar=bar,
            now_ms=bar.close_time_ms,
            mark_price=P,
            last_funding_rate=D("0.0001"),
            median_daily_quote_volume_usd=D(0),
        )
        d = eng.evaluate(intent(bar, "buy", "100"), book, zero)
        assert not d.approved and d.reasons == ("liquidity_cap_zero",)
        book.set_position(SYMBOL, D(5), P)
        d = eng.evaluate(intent(bar, "sell", "500", reduce_only=True), book, market(bar))
        assert d.approved and d.approved_notional_usd == D(500), "reduce-only exits bypass the liquidity cap"
        # without the key the measure is ignored entirely (phase1 behaviour)
        plain = engine()
        plain.on_bar(book, market(bar))
        assert plain.evaluate(intent(bar, "buy", "100"), FakeBook(D(10_000)), market(bar)).approved
        with pytest.raises(ValueError):
            MarketState(bar=bar, now_ms=bar.close_time_ms, median_daily_quote_volume_usd=D(-1))


class TestEngineDelistingWindowGate:
    def test_opening_intents_are_refused_in_the_window_and_exits_pass(self) -> None:
        eng = engine(delisting_missing_settlement_intervals=2, delisting_zero_volume_bars=24)
        bar = _bar()
        book = FakeBook(D(10_000))
        eng.on_bar(book, market(bar))
        inside = MarketState(
            bar=bar,
            now_ms=bar.close_time_ms,
            mark_price=P,
            last_funding_rate=D("0.0001"),
            delisting_window="missing_settlement",
        )
        d = eng.evaluate(intent(bar, "buy", "100"), book, inside)
        assert not d.approved and d.reasons == ("delisting_window:missing_settlement",)
        book.set_position(SYMBOL, D(5), P)
        d = eng.evaluate(intent(bar, "buy", "100"), book, inside)  # increasing: refused too
        assert not d.approved and d.reasons == ("delisting_window:missing_settlement",)
        d = eng.evaluate(intent(bar, "sell", "500", reduce_only=True), book, inside)
        assert d.approved and d.approved_notional_usd == D(500)
        audit_free = eng.evaluate(intent(bar, "sell", "100"), FakeBook(D(10_000)), market(bar))
        assert audit_free.approved, "outside the window (None) nothing changes"
