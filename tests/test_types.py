"""Contract invariants for :mod:`cts.core.types` (plan task E-07).

Property-based: for every consistent OHLC a :class:`Bar` can be built and its
invariants ``high >= max(open, close)`` and ``low <= min(open, close)`` hold;
every inconsistent OHLC is rejected unless it is flagged ``invalid_ohlc``;
every contract is frozen; money fields reject floats.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cts.core.types import (
    CONTRACTS,
    QUALITY_FLAGS,
    ApprovedOrder,
    Bar,
    Fill,
    OrderIntent,
    Position,
    Regime,
    RiskDecision,
    Signal,
    StructureSignal,
    decimal_canonical,
)

PRICE = st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1000000"), places=2)
QTY = st.decimals(min_value=Decimal("0"), max_value=Decimal("1000000"), places=8)
MS = st.integers(min_value=0, max_value=4_102_444_800_000)


@st.composite
def consistent_bars(draw: st.DrawFn) -> Bar:
    a, b, c, d = draw(PRICE), draw(PRICE), draw(PRICE), draw(PRICE)
    open_ms = draw(MS) // 3_600_000 * 3_600_000
    return Bar(
        open_time_ms=open_ms,
        close_time_ms=open_ms + 3_599_999,
        symbol="BTCUSDT",
        open=a,
        high=max(a, b, c),
        low=min(a, b, d),
        close=b,
        volume=draw(QTY),
        quote_volume=draw(QTY),
        num_trades=draw(st.integers(min_value=0, max_value=10**7)),
        quality_flag=draw(st.sampled_from(sorted(QUALITY_FLAGS - {"invalid_ohlc"}))),
    )


def _bar(**overrides: object) -> Bar:
    base: dict[str, object] = {
        "open_time_ms": 1_580_515_200_000,
        "close_time_ms": 1_580_518_799_999,
        "symbol": "BTCUSDT",
        "open": Decimal("9364.50"),
        "high": Decimal("9407.14"),
        "low": Decimal("9357.42"),
        "close": Decimal("9394.21"),
        "volume": Decimal("4692.986"),
        "quote_volume": Decimal("44028166.69423"),
        "num_trades": 9060,
        "quality_flag": "ok",
    }
    base.update(overrides)
    return Bar(**base)  # type: ignore[arg-type]


def _intent(**overrides: object) -> OrderIntent:
    base: dict[str, object] = {
        "decision_time_ms": 1_580_518_799_999,
        "symbol": "BTCUSDT",
        "strategy_id": "bos_choch/bos_entry_choch_exit",
        "side": "buy",
        "notional_usd": Decimal("1000"),
        "reduce_only": False,
        "order_type": "market",
        "limit_price": None,
    }
    base.update(overrides)
    return OrderIntent(**base)  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------
# Bar
# --------------------------------------------------------------------------------------


class TestBar:
    @given(consistent_bars())
    def test_invariants_hold_for_every_consistent_bar(self, bar: Bar) -> None:
        assert bar.high >= max(bar.open, bar.close)
        assert bar.low <= min(bar.open, bar.close)
        assert bar.high >= bar.low
        assert bar.ohlc_is_consistent() and bar.is_sane()
        assert bar.interval_ms == 3_600_000
        assert bar.close_time_ms == bar.open_time_ms + bar.interval_ms - 1

    @given(consistent_bars())
    def test_bars_are_frozen(self, bar: Bar) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            bar.close = bar.close + 1
        with pytest.raises(dataclasses.FrozenInstanceError):
            bar.quality_flag = "ok"
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            bar.new_attribute = 1  # slots: no new attributes either

    @given(consistent_bars(), PRICE)
    def test_high_below_body_is_rejected_unless_flagged(self, bar: Bar, extra: Decimal) -> None:
        bad_high = max(bar.open, bar.close) - Decimal("0.01")
        kwargs = {f.name: getattr(bar, f.name) for f in dataclasses.fields(bar)}
        kwargs["high"] = bad_high
        kwargs["quality_flag"] = "ok"
        with pytest.raises(ValueError, match="invalid_ohlc"):
            Bar(**kwargs)  # type: ignore[arg-type]
        kwargs["quality_flag"] = "invalid_ohlc"
        flagged = Bar(**kwargs)  # type: ignore[arg-type]
        assert not flagged.ohlc_is_consistent()
        assert flagged.quality_flag == "invalid_ohlc"

    @given(consistent_bars())
    def test_low_above_body_is_rejected(self, bar: Bar) -> None:
        kwargs = {f.name: getattr(bar, f.name) for f in dataclasses.fields(bar)}
        kwargs["low"] = min(bar.open, bar.close) + Decimal("0.01")
        kwargs["quality_flag"] = "gap_before"
        with pytest.raises(ValueError):
            Bar(**kwargs)  # type: ignore[arg-type]

    @pytest.mark.parametrize("field", ["open", "high", "low", "close", "volume", "quote_volume"])
    def test_float_money_is_rejected(self, field: str) -> None:
        with pytest.raises(TypeError, match="Decimal"):
            _bar(**{field: 9400.0})

    def test_non_finite_decimal_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="finite"):
            _bar(close=Decimal("NaN"))
        with pytest.raises(ValueError, match="finite"):
            _bar(high=Decimal("Infinity"))

    def test_zero_or_negative_price_needs_invalid_flag(self) -> None:
        with pytest.raises(ValueError):
            _bar(low=Decimal("0"))
        assert _bar(low=Decimal("0"), quality_flag="invalid_ohlc").quality_flag == "invalid_ohlc"

    def test_unknown_flag_and_bad_times_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="quality_flag"):
            _bar(quality_flag="suspicious")
        with pytest.raises(ValueError, match="close_time_ms"):
            _bar(close_time_ms=1_580_515_200_000)
        with pytest.raises(TypeError):
            _bar(open_time_ms=1.5e12)
        with pytest.raises(TypeError):
            _bar(num_trades=True)

    def test_negative_volume_needs_invalid_flag(self) -> None:
        with pytest.raises(ValueError):
            _bar(volume=Decimal("-1"))
        assert _bar(volume=Decimal("-1"), quality_flag="invalid_ohlc").is_sane() is False

    def test_is_ok(self) -> None:
        assert _bar().is_ok
        assert not _bar(quality_flag="zero_volume").is_ok


# --------------------------------------------------------------------------------------
# every contract is frozen
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("contract", CONTRACTS, ids=lambda c: c.__name__)
def test_every_contract_is_a_frozen_dataclass(contract: type) -> None:
    assert dataclasses.is_dataclass(contract)
    params = contract.__dataclass_params__
    assert params.frozen is True
    assert params.eq is True


# --------------------------------------------------------------------------------------
# the other contracts
# --------------------------------------------------------------------------------------


class TestStructureSignal:
    def test_valid_and_frozen(self) -> None:
        s = StructureSignal(1, "BTCUSDT", "BOS+", 1, Decimal("9000"), Decimal("8950"), True)
        with pytest.raises(dataclasses.FrozenInstanceError):
            s.event = "BOS-"

    def test_rejects_unknown_event_and_leg(self) -> None:
        with pytest.raises(ValueError, match="event"):
            StructureSignal(1, "BTCUSDT", "BOS", 1, None, None, None)
        with pytest.raises(ValueError, match="leg_after"):
            StructureSignal(1, "BTCUSDT", "BOS+", 7, None, None, None)
        with pytest.raises(TypeError):
            StructureSignal(1, "BTCUSDT", "BOS+", 1, 9000.0, None, None)  # type: ignore[arg-type]


class TestSignal:
    @given(st.floats(min_value=0.0, max_value=1.0))
    def test_strength_in_unit_interval(self, strength: float) -> None:
        assert Signal(1, "BTCUSDT", "s", "long", strength).strength == strength

    @pytest.mark.parametrize("strength", [-0.1, 1.1, float("nan"), float("inf")])
    def test_bad_strength(self, strength: float) -> None:
        with pytest.raises(ValueError):
            Signal(1, "BTCUSDT", "s", "flat", strength)

    def test_bad_direction(self) -> None:
        with pytest.raises(ValueError, match="target_direction"):
            Signal(1, "BTCUSDT", "s", "buy", 1.0)


class TestOrderIntent:
    def test_market_intent(self) -> None:
        i = _intent()
        assert i.side == "buy" and i.limit_price is None

    def test_limit_needs_price_and_market_forbids_it(self) -> None:
        with pytest.raises(ValueError, match="limit_price"):
            _intent(order_type="limit")
        with pytest.raises(ValueError, match="limit_price"):
            _intent(limit_price=Decimal("9000"))
        assert _intent(order_type="limit", limit_price=Decimal("9000")).limit_price == Decimal("9000")

    def test_notional_positive_decimal(self) -> None:
        with pytest.raises(ValueError):
            _intent(notional_usd=Decimal("0"))
        with pytest.raises(TypeError):
            _intent(notional_usd=1000.0)

    def test_intent_hash_is_canonical_and_sensitive(self) -> None:
        a = _intent(notional_usd=Decimal("1000"))
        b = _intent(notional_usd=Decimal("1000.00"))
        c = _intent(notional_usd=Decimal("1000.01"))
        assert a.intent_hash() == b.intent_hash()
        assert a.intent_hash() != c.intent_hash()
        assert a.intent_hash() != _intent(side="sell").intent_hash()
        assert len(a.intent_hash()) == 64


class TestApprovedOrderAndRiskDecision:
    def test_approved_order_cannot_exceed_intent(self) -> None:
        intent = _intent()
        ApprovedOrder("c1", intent, Decimal("1000"), "nonce", 1)
        ApprovedOrder("c1", intent, Decimal("500"), "nonce", 1)  # reduced is fine
        with pytest.raises(ValueError, match="exceed"):
            ApprovedOrder("c1", intent, Decimal("1000.01"), "nonce", 1)
        with pytest.raises(TypeError):
            ApprovedOrder("c1", "not an intent", Decimal("1"), "n", 1)  # type: ignore[arg-type]

    def test_rejected_decision_carries_no_order(self) -> None:
        intent = _intent()
        d = RiskDecision(intent, False, Decimal("0"), ("max_leverage",), None)
        assert d.approved_order is None
        order = ApprovedOrder("c1", intent, Decimal("1000"), "nonce", 1)
        with pytest.raises(ValueError):
            RiskDecision(intent, False, Decimal("0"), (), order)
        with pytest.raises(ValueError):
            RiskDecision(intent, False, Decimal("1"), (), None)

    def test_approved_decision_embeds_matching_order(self) -> None:
        intent = _intent()
        order = ApprovedOrder("c1", intent, Decimal("1000"), "nonce", 1)
        d = RiskDecision(intent, True, Decimal("1000"), (), order)
        assert d.approved_order is order
        with pytest.raises(ValueError):
            RiskDecision(intent, True, Decimal("1000"), (), None)
        with pytest.raises(ValueError):
            RiskDecision(intent, True, Decimal("999"), (), order)
        other = ApprovedOrder("c2", _intent(side="sell"), Decimal("1000"), "nonce2", 1)
        with pytest.raises(ValueError):
            RiskDecision(intent, True, Decimal("1000"), (), other)
        with pytest.raises(TypeError):
            RiskDecision(intent, True, Decimal("1000"), ["reason"], order)  # type: ignore[arg-type]


class TestFillAndPosition:
    def test_fill(self) -> None:
        f = Fill("c1", 2, "BTCUSDT", "buy", Decimal("9400"), Decimal("0.1"), Decimal("0.376"), False, False)
        assert f.notional_usd == Decimal("940.0")
        with pytest.raises(ValueError):
            Fill("c1", 2, "BTCUSDT", "buy", Decimal("0"), Decimal("0.1"), Decimal("0"), False, False)
        with pytest.raises(ValueError):
            Fill("c1", 2, "BTCUSDT", "buy", Decimal("1"), Decimal("1"), Decimal("-1"), False, False)

    def test_position_directions(self) -> None:
        flat = Position.flat("BTCUSDT")
        assert flat.is_flat and flat.direction == "flat"
        long = Position("BTCUSDT", Decimal("0.1"), Decimal("9400"), Decimal(0), Decimal("1"), Decimal(0), 1)
        short = Position("BTCUSDT", Decimal("-0.1"), Decimal("9400"), Decimal(0), Decimal("-1"), Decimal(0), 1)
        assert long.direction == "long" and short.direction == "short"
        with pytest.raises(ValueError):
            Position("BTCUSDT", Decimal("0.1"), Decimal("0"), Decimal(0), Decimal(0), Decimal(0), 1)
        with pytest.raises(ValueError):
            Position("BTCUSDT", Decimal("0"), Decimal("0"), Decimal(0), Decimal("5"), Decimal(0), 1)


def test_regime_has_exactly_six_members() -> None:
    assert {r.name for r in Regime} == {
        "BULL_HIGH_VOL",
        "BULL_LOW_VOL",
        "BEAR_HIGH_VOL",
        "BEAR_LOW_VOL",
        "SIDEWAYS",
        "UNKNOWN",
    }


@given(st.decimals(allow_nan=False, allow_infinity=False, places=8))
def test_decimal_canonical_roundtrips_value(value: Decimal) -> None:
    text = decimal_canonical(value)
    assert Decimal(text) == value
    assert "E" not in text and "e" not in text
