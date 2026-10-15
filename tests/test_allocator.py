"""Allocator (plan task E-14): fixed unit, one net position, reduce-only exits, reversal = close then open."""

from __future__ import annotations

from decimal import Decimal

import pytest

from cts.config.loader import ConfigError, StrategyConfig
from cts.core.types import OrderIntent, Position, Signal
from cts.portfolio.allocator import Allocator, AllocatorError, unit_notional_from_config

SYMBOL = "BTCUSDT"
SID = "bos_choch/leg_following"
T = 1_704_070_799_999
PRICE = Decimal("50000")
UNIT = Decimal("1000")


def _signal(direction: str, strength: float = 1.0, sid: str = SID) -> Signal:
    return Signal(T, SYMBOL, sid, direction, strength)


def _pos(qty: str) -> Position:
    q = Decimal(qty)
    return Position(SYMBOL, q, PRICE if q else Decimal(0), Decimal(0), Decimal(0), Decimal(0), T)


LONG_POS, SHORT_POS, FLAT_POS = _pos("0.02"), _pos("-0.02"), _pos("0")


def _describe(intents: tuple[OrderIntent, ...]) -> list[tuple[str, str, bool]]:
    return [(i.side, str(i.notional_usd), i.reduce_only) for i in intents]


class TestTransitions:
    alloc = Allocator(UNIT)

    @pytest.mark.parametrize(
        ("target", "position", "expected"),
        [
            ("long", FLAT_POS, [("buy", "1000", False)]),
            ("short", FLAT_POS, [("sell", "1000", False)]),
            ("flat", LONG_POS, [("sell", "1000.00", True)]),
            ("flat", SHORT_POS, [("buy", "1000.00", True)]),
            ("short", LONG_POS, [("sell", "1000.00", True), ("sell", "1000", False)]),
            ("long", SHORT_POS, [("buy", "1000.00", True), ("buy", "1000", False)]),
            ("long", LONG_POS, []),
            ("short", SHORT_POS, []),
            ("flat", FLAT_POS, []),
        ],
    )
    def test_every_direction_and_position_state(self, target: str, position: Position, expected: list[object]) -> None:
        intents = self.alloc.intents(_signal(target), position, PRICE)
        assert _describe(intents) == expected
        for i in intents:
            assert i.symbol == SYMBOL and i.strategy_id == SID and i.decision_time_ms == T
            assert i.order_type == "market" and i.limit_price is None
        if len(intents) == 2:
            assert intents[0].reduce_only and not intents[1].reduce_only, "reversal: close first, then open"

    def test_close_notional_is_position_at_decision_price(self) -> None:
        pos = _pos("0.0123")
        (close,) = self.alloc.intents(_signal("flat"), pos, Decimal("61234.5"))
        assert close.notional_usd == Decimal("0.0123") * Decimal("61234.5") and close.reduce_only

    def test_no_pyramiding_even_when_position_is_smaller_than_the_unit(self) -> None:
        small = _pos("0.001")  # 50 USD long
        assert self.alloc.intents(_signal("long"), small, PRICE) == ()


class TestSizing:
    def test_strength_and_weight_scale_only_the_opening_leg(self) -> None:
        alloc = Allocator(UNIT, weights={SID: Decimal("0.5")})
        (open_,) = alloc.intents(_signal("long", strength=0.5), FLAT_POS, PRICE)
        assert open_.notional_usd == Decimal("250")
        close, reopen = alloc.intents(_signal("short"), LONG_POS, PRICE)
        assert close.notional_usd == Decimal("1000.00") and reopen.notional_usd == Decimal("500")

    def test_zero_weight_means_no_new_exposure_but_exits_still_go_out(self) -> None:
        alloc = Allocator(UNIT, weights={SID: Decimal(0)})
        assert alloc.intents(_signal("long"), FLAT_POS, PRICE) == ()
        (close,) = alloc.intents(_signal("flat"), LONG_POS, PRICE)
        assert close.reduce_only
        (only_close,) = alloc.intents(_signal("short"), LONG_POS, PRICE)
        assert only_close.reduce_only, "a reversal under a zero weight closes and does not reopen"
        assert alloc.intents(_signal("long", sid="other/x"), FLAT_POS, PRICE)[0].notional_usd == UNIT

    def test_zero_strength_opens_nothing(self) -> None:
        assert Allocator(UNIT).intents(_signal("long", strength=0.0), FLAT_POS, PRICE) == ()

    def test_compounding_off_by_default_and_on_when_asked(self) -> None:
        off = Allocator(UNIT)
        assert off.opening_notional(_signal("long"), Decimal("4000")) == UNIT
        on = Allocator(UNIT, compounding=True, initial_equity_usd=Decimal("2000"))
        assert on.opening_notional(_signal("long"), Decimal("4000")) == Decimal("2000")
        assert on.opening_notional(_signal("long"), Decimal("1000")) == Decimal("500")
        with pytest.raises(AllocatorError):
            on.opening_notional(_signal("long"))
        with pytest.raises(AllocatorError):
            Allocator(UNIT, compounding=True)

    def test_bad_inputs(self) -> None:
        with pytest.raises(AllocatorError):
            Allocator(Decimal(0))
        with pytest.raises(AllocatorError):
            Allocator(UNIT, weights={SID: Decimal(-1)})
        alloc = Allocator(UNIT)
        with pytest.raises(AllocatorError):
            alloc.intents(_signal("long"), Position.flat("ETHUSDT"), PRICE)
        with pytest.raises(AllocatorError):
            alloc.intents(_signal("long"), FLAT_POS, Decimal(0))


class TestHelpers:
    def test_flatten_and_reduce(self) -> None:
        alloc = Allocator(UNIT)
        assert alloc.flatten(T, SID, FLAT_POS, PRICE) == ()
        (close,) = alloc.flatten(T, SID, SHORT_POS, PRICE)
        assert (close.side, close.reduce_only, close.notional_usd) == ("buy", True, Decimal("1000.00"))
        (cut,) = alloc.reduce(T, SID, LONG_POS, PRICE, Decimal("300"))
        assert (cut.side, cut.reduce_only, cut.notional_usd) == ("sell", True, Decimal("300"))
        (capped,) = alloc.reduce(T, SID, LONG_POS, PRICE, Decimal("5000"))
        assert capped.notional_usd == Decimal("1000.00")
        assert alloc.reduce(T, SID, LONG_POS, PRICE, Decimal(0)) == ()
        assert alloc.reduce(T, SID, FLAT_POS, PRICE, Decimal("10")) == ()

    def test_unit_notional_from_config(self) -> None:
        def cfg(**params: object) -> StrategyConfig:
            return StrategyConfig.from_mapping({"strategy": "flat", "variant": "default", "params": params})

        assert unit_notional_from_config(cfg(unit_notional_usd=1000)) == UNIT
        with pytest.raises(ConfigError):
            unit_notional_from_config(cfg())
        with pytest.raises(ConfigError):
            unit_notional_from_config(cfg(unit_notional_usd=-5))
