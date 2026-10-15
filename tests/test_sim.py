"""Fill simulator (plan task E-16, G.1 rules; matrix rows on fill realism, fees and funding, liquidation)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.execution.oms import OrderState
from cts.execution.sim import DEFAULT_EXECUTION_CONFIG_PATH, BankruptError, SimConfig, SimulationError
from tests.risk_helpers import SYMBOL
from tests.synthetic import START_MS, make_bar, random_walk_bars
from tests.venue_helpers import Venue, make_venue

FEE = Decimal("0.0004")
SLIP = Decimal("0.0002")


@pytest.fixture
def venue(tmp_path: Path) -> Venue:
    return make_venue(tmp_path)


def _wide(i: int, open_: float = 50_000.0, *, qv: Decimal = Decimal("500000000")) -> Bar:
    """A bar with a comfortable range around its open (no slippage clamp) and deep volume."""
    return make_bar(i, open_, open_ * 1.01, open_ * 0.99, open_, volume=qv / Decimal(str(open_)))


class TestFills:
    def test_fill_timing_at_next_bar_open(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        order = venue.order(bars[0], "buy")
        assert venue.sim.pending == 1 and venue.oms.order(order.client_order_id).state is OrderState.SUBMITTED
        (fill,) = venue.sim.on_bar_open(bars[1])
        assert fill.fill_time_ms == bars[1].open_time_ms
        assert fill.fill_time_ms > order.intent.decision_time_ms and fill.fill_time_ms == order.issued_at_ms + 1
        assert venue.oms.order(order.client_order_id).state is OrderState.FILLED
        assert venue.book.position(SYMBOL).quantity == fill.quantity > 0
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent

    def test_fill_inside_decision_bar_is_impossible(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        venue.sim.on_bar_open(bars[0])
        venue.on_bar(bars[1])
        venue.order(bars[1], "buy")
        with pytest.raises(SimulationError, match="next bar"):
            venue.sim.on_bar_open(bars[1])

    def test_slippage_direction_and_fees(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1, 50_000.0), _wide(2, 50_000.0), _wide(3, 51_000.0)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        (buy,) = venue.sim.on_bar_open(bars[1])
        assert buy.price == bars[1].open * (1 + SLIP) == Decimal("50010.0000")
        assert buy.quantity == (Decimal("1000") / buy.price).quantize(Decimal("0.00000001"))
        assert buy.fee_usd == (buy.quantity * buy.price * FEE).quantize(Decimal("0.00000001"))
        assert not buy.is_maker and not buy.is_liquidation
        venue.sim.on_bar_close(bars[1], None)
        venue.on_bar(bars[1])
        venue.on_bar(bars[2])
        venue.order(bars[2], "sell", venue.book.position(SYMBOL).quantity * bars[2].close, reduce_only=True)
        (sell,) = venue.sim.on_bar_open(bars[3])
        assert sell.price == bars[3].open * (1 - SLIP) == Decimal("50989.8000")
        assert venue.book.position(SYMBOL).is_flat and venue.book.closed_trades == 1
        assert venue.book.realized_pnl_usd == buy.quantity * (sell.price - buy.price)
        venue.book.assert_identity()

    def test_cost_multiplier_scales_fee_and_slippage(self, tmp_path: Path) -> None:
        venue = make_venue(tmp_path, config=SimConfig().with_cost_multiplier(Decimal("3")))
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "sell")
        (fill,) = venue.sim.on_bar_open(bars[1])
        assert fill.price == bars[1].open * (1 - 3 * SLIP)
        assert fill.fee_usd == (fill.quantity * fill.price * 3 * FEE).quantize(Decimal("0.00000001"))

    def test_fill_within_range_invariant_clamps_at_the_bar_extreme(self, venue: Venue) -> None:
        opens_at_high = make_bar(1, 50_000, 50_000, 49_500, 49_700, volume=Decimal("10000"))
        venue.on_bar(_wide(0))
        venue.order(_wide(0), "buy")
        (fill,) = venue.sim.on_bar_open(opens_at_high)
        assert fill.price == opens_at_high.high == Decimal("50000")
        assert opens_at_high.low <= fill.price <= opens_at_high.high
        assert venue.sim.stats.clamped_fills == 1 and venue.sim.stats.fills_log[-1].slippage_clamped

    def test_invalid_fill_bar_rejects_the_order(self, venue: Venue) -> None:
        bad = Bar(
            open_time_ms=START_MS + MS_PER_HOUR,
            close_time_ms=START_MS + 2 * MS_PER_HOUR - 1,
            symbol=SYMBOL,
            open=Decimal("50000"),
            high=Decimal("49000"),
            low=Decimal("50000"),
            close=Decimal("49500"),
            volume=Decimal("1"),
            quote_volume=Decimal("49500"),
            num_trades=1,
            quality_flag="invalid_ohlc",
        )
        venue.on_bar(_wide(0))
        order = venue.order(_wide(0), "buy")
        assert venue.sim.on_bar_open(bad) == []
        assert venue.oms.order(order.client_order_id).state is OrderState.REJECTED
        assert venue.sim.stats.rejected_orders == 1 and venue.book.position(SYMBOL).is_flat

    def test_partial_fill_at_the_participation_cap_rejects_the_excess(self, venue: Venue) -> None:
        thin = _wide(1, qv=Decimal("400000"))  # cap = 0.1 % × 400,000 = 400 USD
        venue.on_bar(_wide(0))
        order = venue.order(_wide(0), "buy")
        (fill,) = venue.sim.on_bar_open(thin)
        assert fill.quantity * fill.price <= Decimal("400")
        assert fill.quantity == (Decimal("400") / fill.price).quantize(Decimal("0.00000001"))
        rec = venue.oms.order(order.client_order_id)
        assert rec.state is OrderState.CANCELLED and rec.reason == "participation_cap_excess_rejected"
        assert [t[1] for t in venue.store.transitions(order.client_order_id)][-2:] == ["PARTIAL", "CANCELLED"]
        stats = venue.sim.stats
        assert stats.capacity_limited and stats.rejected_excess == 1
        (excess,) = stats.excess_log
        assert excess.requested_notional_usd == Decimal("1000") and excess.cap_notional_usd == Decimal("400")
        assert (
            excess.rejected_notional_usd == Decimal("600") and excess.filled_notional_usd == fill.quantity * fill.price
        )

    def test_zero_volume_bar_rejects(self, venue: Venue) -> None:
        empty = make_bar(1, 50_000, 50_000, 50_000, 50_000, volume=Decimal(0), quality_flag="zero_volume")
        venue.on_bar(_wide(0))
        order = venue.order(_wide(0), "buy")
        assert venue.sim.on_bar_open(empty) == []
        assert venue.oms.order(order.client_order_id).state is OrderState.REJECTED

    def test_reduce_only_closes_exactly_and_never_flips(self, venue: Venue) -> None:
        bars = [_wide(i, 50_000.0 + 300 * i) for i in range(6)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        venue.sim.on_bar_open(bars[1])
        venue.sim.on_bar_close(bars[1], None)
        venue.on_bar(bars[1])
        held = venue.book.position(SYMBOL).quantity
        # half close valued at the decision close
        venue.order(bars[1], "sell", held / 2 * bars[1].close, reduce_only=True)
        (half,) = venue.sim.on_bar_open(bars[2])
        assert half.quantity == (held / 2).quantize(Decimal("0.00000001"))
        venue.sim.on_bar_close(bars[2], None)
        venue.on_bar(bars[2])
        remaining = venue.book.position(SYMBOL).quantity
        # a full close sized at the decision close closes exactly, even though the open moved
        venue.order(bars[2], "sell", remaining * bars[2].close, reduce_only=True)
        (rest,) = venue.sim.on_bar_open(bars[3])
        assert rest.quantity == remaining and venue.book.position(SYMBOL).is_flat
        assert venue.sim.position_quantity(SYMBOL) == 0 and venue.book.closed_trades == 1
        venue.sim.on_bar_close(bars[3], None)
        venue.on_bar(bars[3])
        assert not venue.decide(bars[3], "sell", "100", reduce_only=True).approved

    def test_end_of_data_cancels_queued_orders(self, venue: Venue) -> None:
        venue.on_bar(_wide(0))
        order = venue.order(_wide(0), "buy")
        assert venue.sim.end_of_data(_wide(0).close_time_ms) == (order.client_order_id,)
        rec = venue.oms.order(order.client_order_id)
        assert rec.state is OrderState.CANCELLED and rec.reason == "end_of_data" and venue.sim.pending == 0


class TestFunding:
    def test_funding_sign_and_timing(self, venue: Venue) -> None:
        bars = [_wide(i) for i in range(10)]  # bar 8 opens 2024-01-01 08:00
        t8 = bars[8].open_time_ms + 5  # the 08:00 settlement, with the ms jitter the data carries
        rate = Decimal("0.0001")
        mark8 = make_bar(8, 50_010, 50_020, 50_000, 50_015, volume=Decimal(0))
        # a position opened at 08:00 (decided at the 07:59:59.999 close) pays at the 08:00 settlement
        venue.on_bar(bars[7])
        venue.order(bars[7], "buy")
        (fill,) = venue.sim.on_bar_open(bars[8])
        events = venue.sim.on_settlements(bars[8], mark8, [(t8, rate)])
        assert len(events) == 1
        ev = events[0]
        assert ev.price == mark8.close and ev.price_source == "mark" and ev.quality_flag == "ok"
        assert ev.payment_usd == (fill.quantity * mark8.close * rate).quantize(Decimal("0.00000001")) > 0
        assert (
            venue.book.funding_usd == ev.payment_usd
            and venue.book.cash_usd == venue.book.initial_equity_usd - fill.fee_usd - ev.payment_usd
        )
        venue.book.assert_identity()
        # a position opened at 09:00 (decided after the settlement) does not pay the 08:00 settlement
        other = make_venue(venue.store.path.parent.parent / "other")  # type: ignore[union-attr]
        other.on_bar(bars[8])
        other.order(bars[8], "sell")
        assert other.sim.on_settlements(bars[8], mark8, [(t8, rate)]) == []
        (short_fill,) = other.sim.on_bar_open(bars[9])
        t9 = bars[9].open_time_ms + 1
        (short_ev,) = other.sim.on_settlements(bars[9], None, [(t9, rate)])
        assert short_ev.payment_usd < 0, "a short receives when the rate is positive"
        assert short_ev.price_source == "close" and short_ev.quality_flag == "mark_missing"
        assert short_ev.price == bars[9].close and other.sim.stats.mark_missing == 1
        assert short_ev.position_quantity == -short_fill.quantity
        other.book.assert_identity()

    def test_settlement_outside_bar_is_a_bug(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        venue.sim.on_bar_open(bars[1])
        with pytest.raises(SimulationError):
            venue.sim.on_settlements(bars[1], None, [(bars[0].open_time_ms, Decimal("0.0001"))])


class TestLiquidation:
    def test_liquidation_at_mark_with_penalty(self, tmp_path: Path) -> None:
        cfg = SimConfig(maintenance_margin_rate=Decimal("2.5"))  # absurd tier so that 1x can liquidate
        venue = make_venue(tmp_path, config=cfg)
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        (fill,) = venue.sim.on_bar_open(bars[1])
        mark = make_bar(1, 49_900, 49_950, 49_850, 49_900, volume=Decimal(0))
        event = venue.sim.on_bar_close(bars[1], mark)
        assert event is not None and event.mark_price == mark.close and event.price_source == "mark"
        (liq,) = event.fills
        assert liq.is_liquidation and liq.price == mark.close and liq.quantity == fill.quantity and liq.side == "sell"
        assert liq.fee_usd == (fill.quantity * mark.close * cfg.liquidation_fee_rate).quantize(Decimal("0.00000001"))
        assert venue.book.position(SYMBOL).is_flat and venue.sim.position_quantity(SYMBOL) == 0
        assert venue.sim.stats.liquidations == 1 and event.equity_after_usd == venue.book.equity_usd
        venue.book.assert_identity()
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent

    def test_no_liquidation_at_one_x(self, venue: Venue) -> None:
        bars = [_wide(0), _wide(1), _wide(2, 25_000.0)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        venue.sim.on_bar_open(bars[1])
        assert venue.sim.on_bar_close(bars[1], None) is None
        assert venue.sim.on_bar_close(bars[2], None) is None, "a 50 % drop at 1x is a loss, not a liquidation"
        assert venue.book.equity_usd > 0

    def test_bankruptcy_ends_the_run(self, tmp_path: Path) -> None:
        cfg = SimConfig(maintenance_margin_rate=Decimal("2.5"), liquidation_fee_rate=Decimal("3"))
        venue = make_venue(tmp_path, config=cfg)
        bars = [_wide(0), _wide(1)]
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        venue.sim.on_bar_open(bars[1])
        with pytest.raises(BankruptError):
            venue.sim.on_bar_close(bars[1], None)


class TestConfig:
    def test_from_yaml_matches_hypothesis_costs(self) -> None:
        cfg = SimConfig.from_yaml(DEFAULT_EXECUTION_CONFIG_PATH)
        assert (cfg.taker_fee_rate, cfg.maker_fee_rate, cfg.slippage_rate) == (FEE, Decimal("0.0002"), SLIP)
        assert cfg.participation_cap == Decimal("0.001") and cfg.initial_equity_usd == Decimal("2000")
        assert not cfg.compounding and cfg.cost_multiplier == 1 and len(cfg.config_hash) == 64
        doubled = SimConfig.from_yaml(cost_multiplier=Decimal("2"))
        assert doubled.effective_taker_fee_rate == 2 * FEE and doubled.effective_slippage_rate == 2 * SLIP
        assert (
            doubled.config_hash != cfg.config_hash
            and doubled.with_cost_multiplier(Decimal(1)).config_hash == cfg.config_hash
        )

    def test_bad_yaml(self, tmp_path: Path) -> None:
        p = tmp_path / "x.yaml"
        p.write_text("execution:\n  taker_fee_rate: 0.1\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="missing"):
            SimConfig.from_yaml(p)
        with pytest.raises(ConfigError):
            SimConfig(taker_fee_rate=Decimal("-1"))


def test_identity_holds_across_a_random_session(tmp_path: Path) -> None:
    venue = make_venue(tmp_path)
    bars = random_walk_bars(40, seed=12, vol=0.01, volume=Decimal("20000"))
    rate = Decimal("0.0001")
    venue.sim.on_bar_close(bars[0], None)
    venue.on_bar(bars[0])
    for i in range(1, len(bars)):
        venue.sim.on_bar_open(bars[i])
        if i % 8 == 0:
            venue.sim.on_settlements(bars[i], bars[i], [(bars[i].open_time_ms + 3, rate)])
        venue.sim.on_bar_close(bars[i], bars[i])
        venue.on_bar(bars[i])
        venue.book.assert_identity()
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent
        pos = venue.book.position(SYMBOL)
        if pos.is_flat:
            decision = venue.decide(bars[i], "buy" if i % 2 else "sell")
        else:
            decision = venue.decide(
                bars[i], "sell" if pos.quantity > 0 else "buy", abs(pos.quantity) * bars[i].close, reduce_only=True
            )
        if decision.approved:
            venue.oms.submit(decision)
    assert venue.book.fills > 10 and venue.book.closed_trades >= 5
    assert venue.oms.fill_count() == venue.book.fills
