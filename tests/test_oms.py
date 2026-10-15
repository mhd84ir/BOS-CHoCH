"""OMS state machine and the H.2 bypass tests on the OMS/adapter side (plan task E-16)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.types import (
    ApprovedOrder,
    Bar,
    Fill,
    OrderIntent,
    Position,
    Regime,
    RiskDecision,
    Signal,
    StructureSignal,
)
from cts.execution.oms import (
    ExchangeSnapshot,
    IllegalTransitionError,
    OmsStore,
    OrderState,
    UnapprovedOrderError,
)
from cts.strategies.base import BaseStrategy
from tests.risk_helpers import SYMBOL, intent
from tests.synthetic import random_walk_bars
from tests.venue_helpers import Venue, make_venue


@pytest.fixture
def venue(tmp_path: Path) -> Venue:
    return make_venue(tmp_path)


@pytest.fixture
def bars() -> list[Bar]:
    return random_walk_bars(12, seed=2)


class TestSubmitChecks:
    def test_oms_rejects_unapproved_decision(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        rejected = venue.decide(bars[0], "buy", "5")  # below the minimum order notional
        assert not rejected.approved
        with pytest.raises(UnapprovedOrderError):
            venue.oms.submit(rejected)
        assert venue.oms.refused == 1 and venue.oms.submitted == 0

    def test_type_layer_refuses_intents_and_bare_orders(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        approved = venue.decide(bars[0], "buy")
        assert approved.approved and approved.approved_order is not None
        with pytest.raises(TypeError):
            venue.oms.submit(approved.intent)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            venue.oms.submit(approved.approved_order)  # type: ignore[arg-type]

    def test_oms_rejects_unknown_nonce(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        it = intent(bars[0], "buy")
        hand_built = ApprovedOrder("cts-hand-built", it, Decimal("1000"), "a" * 64, bars[0].close_time_ms)
        decision = RiskDecision(it, True, Decimal("1000"), (), hand_built)
        with pytest.raises(UnapprovedOrderError, match="unknown"):
            venue.oms.submit(decision)

    def test_oms_rejects_consumed_nonce(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        decision = venue.decide(bars[0], "buy")
        venue.oms.submit(decision)
        with pytest.raises(UnapprovedOrderError):
            venue.oms.submit(decision)  # a replay
        assert venue.ledger.count(consumed=True) == 1

    def test_oms_rejects_nonce_intent_mismatch(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        real = venue.decide(bars[0], "buy")
        assert real.approved_order is not None
        tampered_intent = intent(bars[0], "buy", "999")  # different content, same nonce
        tampered = ApprovedOrder(
            real.approved_order.client_order_id,
            tampered_intent,
            Decimal("999"),
            real.approved_order.nonce,
            real.approved_order.issued_at_ms,
        )
        with pytest.raises(UnapprovedOrderError):
            venue.oms.submit(RiskDecision(tampered_intent, True, Decimal("999"), (), tampered))
        assert venue.ledger.count(consumed=True) == 0, "the real approval is still unconsumed"
        assert venue.oms.submit(real) is real.approved_order

    def test_duplicate_client_order_id_is_refused(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        real = venue.decide(bars[0], "buy")
        assert real.approved_order is not None
        venue.oms.submit(real)
        again = venue.decide(bars[0], "buy")
        assert again.approved_order is not None
        clone = ApprovedOrder(
            real.approved_order.client_order_id,
            again.intent,
            again.approved_notional_usd,
            again.approved_order.nonce,
            again.approved_order.issued_at_ms,
        )
        with pytest.raises(UnapprovedOrderError, match="duplicate"):
            venue.oms.submit(RiskDecision(again.intent, True, again.approved_notional_usd, (), clone))


class TestStateMachine:
    def test_transitions_and_persistence(self, venue: Venue, bars: list[Bar], tmp_path: Path) -> None:
        venue.on_bar(bars[0])
        order = venue.order(bars[0], "buy")
        rec = venue.oms.order(order.client_order_id)
        assert rec.state is OrderState.SUBMITTED and rec.approved_notional_usd == Decimal("1000")
        assert [t[1] for t in venue.store.transitions(order.client_order_id)] == ["PENDING", "SUBMITTED"]
        fills = venue.sim.on_bar_open(bars[1])
        assert len(fills) == 1 and venue.oms.order(order.client_order_id).state is OrderState.FILLED
        with pytest.raises(IllegalTransitionError):
            venue.oms.cancel(order.client_order_id, bars[1].open_time_ms, "late")
        with pytest.raises(IllegalTransitionError):
            venue.oms.on_fill(fills[0], complete=True)
        venue.store.close()
        reopened = OmsStore(tmp_path / "state" / "oms.db")
        assert reopened.get(order.client_order_id) is not None and reopened.fill_count() == 1
        assert [t[1] for t in reopened.transitions(order.client_order_id)] == ["PENDING", "SUBMITTED", "FILLED"]
        reopened.close()

    def test_fill_in_pending_state_and_mismatched_fill_are_refused(self, tmp_path: Path, bars: list[Bar]) -> None:
        venue = make_venue(tmp_path)
        venue.oms.attach_adapter(None)  # type: ignore[arg-type]
        venue.on_bar(bars[0])
        order = venue.order(bars[0], "buy")  # no adapter: stays PENDING
        assert venue.oms.order(order.client_order_id).state is OrderState.PENDING
        fill = Fill(
            order.client_order_id, bars[1].open_time_ms, SYMBOL, "buy", Decimal(1), Decimal(1), Decimal(0), False, False
        )
        with pytest.raises(IllegalTransitionError):
            venue.oms.on_fill(fill, complete=True)
        rec = venue.oms.reject(order.client_order_id, bars[1].open_time_ms, "venue down")
        assert rec.state is OrderState.REJECTED
        with pytest.raises(IllegalTransitionError):
            venue.oms.reject(order.client_order_id, bars[1].open_time_ms, "twice")
        with pytest.raises(KeyError):
            venue.oms.order("nope")

    def test_partial_then_cancel(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        order = venue.order(bars[0], "buy")
        rec = venue.oms.order(order.client_order_id)
        half = Fill(
            order.client_order_id,
            bars[1].open_time_ms,
            SYMBOL,
            "buy",
            Decimal("50000"),
            Decimal("0.01"),
            Decimal(0),
            False,
            False,
        )
        rec = venue.oms.on_fill(half, complete=False)
        assert rec.state is OrderState.PARTIAL and rec.filled_notional_usd == Decimal("500")
        rec = venue.oms.cancel(order.client_order_id, bars[1].open_time_ms, "cap")
        assert rec.state is OrderState.CANCELLED and rec.remaining_notional_usd == Decimal("500")
        assert venue.oms.open_orders() == []


class TestAdapterBoundary:
    def test_strategy_cannot_reach_adapter(self, venue: Venue, bars: list[Bar]) -> None:
        class RogueStrategy(BaseStrategy):
            strategy = "rogue"
            variants = ("default",)

            def __init__(self, adapter: object) -> None:
                super().__init__("default", SYMBOL)
                self.adapter = adapter

            def _target(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> str:
                signal = Signal(bar.close_time_ms, SYMBOL, self.strategy_id, "long", 1.0)
                self.adapter.place(signal)  # type: ignore[attr-defined]
                return "long"

        rogue = RogueStrategy(venue.sim)
        with pytest.raises(TypeError):
            rogue.on_bar(bars[0], None, Regime.UNKNOWN, Position.flat(SYMBOL))
        it: OrderIntent = intent(bars[0], "buy")
        hand_built = ApprovedOrder("cts-rogue", it, Decimal("1000"), "b" * 64, bars[0].close_time_ms)
        with pytest.raises(UnapprovedOrderError):
            venue.sim.place(hand_built)
        assert venue.sim.pending == 0


class TestReconcile:
    def test_reconcile_reports_differences_and_never_corrects(self, venue: Venue, bars: list[Bar]) -> None:
        venue.on_bar(bars[0])
        venue.order(bars[0], "buy")
        venue.sim.on_bar_open(bars[1])
        snap = venue.sim.snapshot()
        ok = venue.oms.reconcile(snap, venue.book)
        assert ok.consistent and ok.differences == ()
        wrong = ExchangeSnapshot(snap.ts_ms, {SYMBOL: Decimal("0.5")}, ("ghost-order",))
        bad = venue.oms.reconcile(wrong, venue.book)
        assert not bad.consistent and len(bad.differences) == 2
        assert venue.book.position(SYMBOL).quantity != Decimal("0.5"), "nothing was auto-corrected"
