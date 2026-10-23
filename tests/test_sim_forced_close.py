"""Venue rules added for symbol sets (E-43): the forced close at a symbol's last traded bar, per-symbol cancellation
and settlements that fell inside a gap of a symbol's bars."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.execution.oms import OrderState
from cts.execution.sim import SimulationError
from tests.risk_helpers import RATE, SYMBOL
from tests.synthetic import make_bar
from tests.venue_helpers import Venue, make_venue

FEE = Decimal("0.0004")
SLIP = Decimal("0.0002")
Q = Decimal("0.00000001")


@pytest.fixture
def venue(tmp_path: Path) -> Venue:
    return make_venue(tmp_path)


def _wide(i: int, open_: float = 50_000.0, close: float | None = None) -> Bar:
    c = open_ if close is None else close
    hi, lo = max(open_, c) * 1.01, min(open_, c) * 0.99
    return make_bar(i, open_, hi, lo, c, volume=Decimal("10000"))


def _long(venue: Venue, bars: list[Bar]) -> Decimal:
    venue.on_bar(bars[0])
    venue.order(bars[0], "buy")
    (fill,) = venue.sim.on_bar_open(bars[1])
    venue.sim.on_bar_close(bars[1], None)
    return fill.quantity


class TestForcedClose:
    def test_long_closed_at_close_with_double_slippage_and_taker_fee(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1), _wide(2, 50_000.0, 50_500.0)]
        q = _long(venue, bars)
        venue.sim.on_bar_open(bars[2])
        venue.sim.on_bar_close(bars[2], None)
        event = venue.sim.force_close(bars[2], reason="delisted")
        assert event is not None and event.fill is not None
        fill = event.fill
        assert fill.price == bars[2].close * (1 - 2 * SLIP) == Decimal("50479.8000") and not event.slippage_clamped
        assert fill.side == "sell" and fill.quantity == q == event.position_quantity
        assert fill.fee_usd == (q * fill.price * FEE).quantize(Q) and not fill.is_liquidation
        assert (
            fill.fill_time_ms == bars[2].close_time_ms
            and fill.client_order_id == f"end-{bars[2].close_time_ms}-{SYMBOL}"
        )
        assert event.reason == "delisted" and event.close_price == bars[2].close and event.cancelled_orders == ()
        assert venue.book.position(SYMBOL).is_flat and venue.sim.position_quantity(SYMBOL) == 0
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent
        venue.book.assert_identity()
        assert venue.sim.stats.forced_closes == 1 and venue.sim.stats.fills == 2
        logged = venue.sim.stats.fills_log[-1]
        assert (
            logged.strategy_id == "forced_close"
            and logged.reduce_only
            and logged.decision_time_ms == bars[2].close_time_ms
        )
        assert logged.slippage_usd == (abs(fill.price - bars[2].close) * q).quantize(Q)
        assert event.equity_after_usd == venue.book.equity_usd and venue.book.closed_trades == 1

    def test_short_is_bought_back_and_zero_multiplier_fills_at_the_close(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1), _wide(2)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "sell")
        venue.sim.on_bar_open(bars[1])
        venue.sim.on_bar_close(bars[1], None)
        event = venue.sim.force_close(bars[1], slippage_multiplier=Decimal(0))
        assert event is not None and event.fill is not None
        assert event.fill.side == "buy" and event.fill.price == bars[1].close and venue.book.position(SYMBOL).is_flat

    def test_price_is_clamped_to_the_bars_range(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1)]
        _long(venue, bars)
        last = make_bar(2, 50_000.0, 50_100.0, 50_000.0, 50_000.0, volume=Decimal("10000"))  # closes at its low
        venue.sim.on_bar_open(last)
        venue.sim.on_bar_close(last, None)
        event = venue.sim.force_close(last)
        assert event is not None and event.fill is not None
        assert event.fill.price == last.low == last.close and event.slippage_clamped
        assert venue.sim.stats.clamped_fills == 1

    def test_queued_orders_of_the_symbol_are_cancelled(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        order = venue.order(bars[0], "buy")
        event = venue.sim.force_close(bars[0], reason="data_ends")
        assert event is not None and event.fill is None and event.cancelled_orders == (order.client_order_id,)
        rec = venue.oms.order(order.client_order_id)
        assert rec.state is OrderState.CANCELLED and rec.reason == "symbol_ended:data_ends"
        assert venue.sim.pending == 0 and venue.sim.force_close(bars[0]) is None, "nothing left: no event"
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent

    def test_cancellation_leaves_other_symbols_orders_queued(self, tmp_path: Path) -> None:
        venue = make_venue(tmp_path)
        bars = [_wide(0)]
        venue.on_bar(bars[0])
        btc = venue.order(bars[0], "buy")
        eth_bar = make_bar(0, 3_000.0, 3_030.0, 2_970.0, 3_000.0, symbol="ETHUSDT", volume=Decimal("10000"))
        venue.on_bar(eth_bar)
        from tests.risk_helpers import intent, market

        decision = venue.engine.evaluate(intent(eth_bar, "buy", symbol="ETHUSDT"), venue.book, market(eth_bar))
        eth = venue.oms.submit(decision)
        assert venue.sim.pending == 2
        assert venue.sim.cancel_symbol_orders("ETHUSDT", eth_bar.close_time_ms, "symbol_ended:test") == (
            eth.client_order_id,
        )
        assert venue.sim.pending == 1 and venue.oms.order(btc.client_order_id).state is OrderState.SUBMITTED

    def test_negative_multiplier_is_refused(self, venue: Venue) -> None:
        with pytest.raises(SimulationError):
            venue.sim.force_close(_wide(0), slippage_multiplier=Decimal(-1))


class TestGapSettlements:
    def test_settlement_before_the_open_needs_the_flag_and_a_previous_bar(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1), _wide(4)]  # bars 2 and 3 are missing
        q = _long(venue, bars)
        gap_settlement = (bars[2].open_time_ms - MS_PER_HOUR + 5, RATE)  # at the open of the missing bar 3
        lookup = {b.close_time_ms: b for b in bars}

        def mark_known_at(ts_ms: int) -> Bar | None:
            best = [b for t, b in lookup.items() if t <= ts_ms and t >= ts_ms - MS_PER_HOUR]
            return best[-1] if best else None

        with pytest.raises(SimulationError, match="outside bar"):
            venue.sim.on_settlements(bars[2], [gap_settlement], mark_known_at=mark_known_at, prev_bar=bars[1])
        (event,) = venue.sim.on_settlements(
            bars[2], [gap_settlement], mark_known_at=mark_known_at, prev_bar=bars[1], allow_before_open=True
        )
        assert event.position_quantity == q and event.quality_flag == "mark_missing" and event.price == bars[1].close
        assert event.payment_usd == (q * bars[1].close * RATE).quantize(Q)
        too_early = (bars[1].open_time_ms + 5, RATE)  # before the previous bar's close: not "since the previous close"
        with pytest.raises(SimulationError, match="outside bar"):
            venue.sim.on_settlements(
                bars[2], [too_early], mark_known_at=mark_known_at, prev_bar=bars[1], allow_before_open=True
            )
