"""Every Phase 1 limit enforced (plan task E-15, H.3; matrix row "Every limit enforced"): one test per limit."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar, OrderIntent, RiskDecision
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, PolicyError, RiskPolicy
from tests.risk_helpers import FOO_DELISTED, FOO_LISTED, SYMBOL, FakeBook, intent, market, synthetic_registry
from tests.synthetic import START_MS, make_bar, random_walk_bars

EQUITY = Decimal("2000")
P = Decimal("50000")


@pytest.fixture
def policy() -> RiskPolicy:
    return RiskPolicy.from_yaml()


@pytest.fixture
def engine(policy: RiskPolicy, tmp_path: Path) -> RiskEngine:
    return RiskEngine(policy, ApprovalLedger(tmp_path / "approvals.db"), AuditLog(tmp_path / "audit.jsonl"))


def _bar(i: int = 0, close: float = 50_000.0, **kw: object) -> Bar:
    return make_bar(i, close, close * 1.001, close * 0.999, close, **kw)  # type: ignore[arg-type]


def _warm(engine: RiskEngine, book: FakeBook, bar: Bar) -> None:
    engine.on_bar(book, market(bar))


def _assert_rejected(decision: RiskDecision, reason_prefix: str) -> None:
    assert not decision.approved and decision.approved_order is None and decision.approved_notional_usd == 0
    assert any(r.startswith(reason_prefix) for r in decision.reasons), decision.reasons


class TestLimits:
    def test_plain_open_is_approved_and_minted_once(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        d = engine.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("1000") and d.reasons == ()
        order = d.approved_order
        assert order is not None and order.intent is d.intent and order.notional_usd == Decimal("1000")
        assert order.issued_at_ms == bar.close_time_ms
        assert engine.ledger.count() == 1 and engine.ledger.get(order.nonce) is not None
        assert engine.mints == 1

    def test_max_position_notional_reduces_to_headroom_then_rejects(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(Decimal("100000"))
        _warm(engine, book, bar)
        book.set_position(SYMBOL, Decimal("0.08"), P)  # 4000 long, headroom 1000
        d = engine.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("1000") and d.reasons == ()
        book.set_position(SYMBOL, Decimal("0.09"), P)  # 4500 long, headroom 500
        d = engine.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("500") and d.reasons == ("reduced:position_limit",)
        book.set_position(SYMBOL, Decimal("0.1"), P)  # 5000 long, headroom 0
        _assert_rejected(engine.evaluate(intent(bar, "buy", "1000"), book, market(bar)), "position_limit")
        # a position in the other direction does not count against the cap of a (closing-first) open
        book.set_position(SYMBOL, Decimal("-0.1"), P)
        assert engine.evaluate(intent(bar, "buy", "1000"), FakeBook(Decimal("100000")), market(bar)).approved

    def test_max_order_notional(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(Decimal("100000"))
        _warm(engine, book, bar)
        _assert_rejected(engine.evaluate(intent(bar, "buy", "1000.01"), book, market(bar)), "above_max_order_notional")
        assert engine.evaluate(intent(bar, "buy", "1000"), book, market(bar)).approved

    def test_min_order_notional(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        _assert_rejected(engine.evaluate(intent(bar, "buy", "99.99"), book, market(bar)), "below_min_order_notional")
        assert engine.evaluate(intent(bar, "buy", "100"), book, market(bar)).approved

    def test_max_leverage_reduces_the_excess_and_rejects_at_zero_headroom(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        book.set_position("ETHUSDT", Decimal("0.5"), Decimal("3000"))  # gross 1500 of 2000 allowed at 1x
        d = engine.evaluate(intent(bar, "buy", "1000"), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("500") and d.reasons == ("reduced:leverage_limit",)
        book.set_position("ETHUSDT", Decimal("0.65"), Decimal("3000"))  # gross 1950 → headroom 50 < min order 100
        _assert_rejected(engine.evaluate(intent(bar, "buy", "1000"), book, market(bar)), "reduced_below_min")
        book.set_position("ETHUSDT", Decimal("1"), Decimal("3000"))  # gross 3000 > equity
        _assert_rejected(engine.evaluate(intent(bar, "buy", "1000"), book, market(bar)), "leverage_limit")
        book.equity_usd = Decimal("0")
        _assert_rejected(engine.evaluate(intent(bar, "buy", "1000"), book, market(bar)), "non_positive_equity")

    def test_daily_loss_blocks_new_exposure_flattens_and_clears_next_utc_day(self, engine: RiskEngine) -> None:
        bars = [_bar(i) for i in range(30)]  # 2024-01-01 00:00 .. 2024-01-02 05:00
        book = FakeBook(EQUITY)
        first = engine.on_bar(book, market(bars[0]))
        assert not first.flatten_all and engine.start_of_day_equity == EQUITY
        book.equity_usd = Decimal("1950")  # -2.5 %: not yet
        assert not engine.on_bar(book, market(bars[1])).flatten_all
        book.equity_usd = Decimal("1939")  # -3.05 %
        actions = engine.on_bar(book, market(bars[2]))
        assert actions.flatten_all and actions.new_exposure_blocked and engine.daily_loss_breached
        assert any(r.startswith("daily_loss_limit") for r in actions.reasons)
        _assert_rejected(engine.evaluate(intent(bars[2], "buy"), book, market(bars[2])), "daily_loss_limit")
        book.set_position(SYMBOL, Decimal("0.02"), P)
        assert engine.evaluate(intent(bars[2], "sell", "1000", reduce_only=True), book, market(bars[2])).approved
        book.set_position(SYMBOL, Decimal("0"), P)
        for b in bars[3:24]:  # rest of the day: still blocked, no second flatten
            a = engine.on_bar(book, market(b))
            assert not a.flatten_all and a.new_exposure_blocked
        a = engine.on_bar(book, market(bars[24]))  # 2024-01-02 00:00 close: new UTC day
        assert not a.new_exposure_blocked and not engine.daily_loss_breached
        assert engine.start_of_day_equity == Decimal("1939")
        assert engine.loss_streak == 1
        assert engine.evaluate(intent(bars[24], "buy"), book, market(bars[24])).approved

    def test_drawdown_halt_flattens_and_stays_halted(self, engine: RiskEngine) -> None:
        bars = [_bar(i) for i in range(5)]
        book = FakeBook(EQUITY)
        engine.on_bar(book, market(bars[0]))
        book.equity_usd = Decimal("2200")  # new peak
        engine.on_bar(book, market(bars[1]))
        assert engine.peak_equity == Decimal("2200")
        book.equity_usd = Decimal(
            "1900"
        )  # -13.6 % from peak: fine (daily limit also fine: -5 %? no: start of day 2000)
        book.equity_usd = Decimal("2000")
        engine.on_bar(book, market(bars[2]))
        book.equity_usd = Decimal("1870")  # exactly -15 % from 2200
        actions = engine.on_bar(book, market(bars[3]))
        assert (
            actions.flatten_all and actions.halted and engine.halted and engine.halt_reason.startswith("drawdown_halt")
        )
        _assert_rejected(engine.evaluate(intent(bars[3], "buy"), book, market(bars[3])), "halted:drawdown_halt")
        book.equity_usd = Decimal("2500")  # recovery does not lift a halt
        a = engine.on_bar(book, market(bars[4]))
        assert a.halted and not a.flatten_all
        _assert_rejected(engine.evaluate(intent(bars[4], "buy"), book, market(bars[4])), "halted")
        book.set_position(SYMBOL, Decimal("-0.02"), P)
        assert engine.evaluate(intent(bars[4], "buy", "1000", reduce_only=True), book, market(bars[4])).approved

    def test_funding_rate_blocks_same_direction_opening_only(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        hot = market(bar, rate=Decimal("0.0031"))
        _assert_rejected(engine.evaluate(intent(bar, "buy"), book, hot), "funding_rate_too_high_for_long")
        assert engine.evaluate(intent(bar, "sell"), book, hot).approved
        cold = market(bar, rate=Decimal("-0.0031"))
        _assert_rejected(engine.evaluate(intent(bar, "sell"), book, cold), "funding_rate_too_negative_for_short")
        assert engine.evaluate(intent(bar, "buy"), book, cold).approved
        edge = market(bar, rate=Decimal("0.003"))
        assert engine.evaluate(intent(bar, "buy"), book, edge).approved
        _assert_rejected(engine.evaluate(intent(bar, "buy"), book, market(bar, rate=None)), "funding_rate_unknown")

    def test_stale_bar_blocks_new_orders(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        ok = market(bar, now_ms=bar.close_time_ms + 2 * MS_PER_HOUR)
        assert engine.evaluate(intent(bar, "buy"), book, ok).approved
        stale = market(bar, now_ms=bar.close_time_ms + 2 * MS_PER_HOUR + 1)
        _assert_rejected(engine.evaluate(intent(bar, "buy"), book, stale), "stale_bar")
        book.set_position(SYMBOL, Decimal("0.02"), P)
        assert engine.evaluate(intent(bar, "sell", reduce_only=True), book, stale).approved, "exits never go stale"

    def test_flagged_bar_and_missing_mark_block_new_exposure(self, engine: RiskEngine) -> None:
        flagged = _bar(quality_flag="gap_before")
        book = FakeBook(EQUITY)
        _warm(engine, book, flagged)
        _assert_rejected(engine.evaluate(intent(flagged, "buy"), book, market(flagged)), "bar_flagged:gap_before")
        clean = _bar(1)
        engine.on_bar(book, market(clean))
        _assert_rejected(engine.evaluate(intent(clean, "buy"), book, market(clean, mark=None)), "mark_price_unknown")
        assert engine.evaluate(intent(clean, "buy"), book, market(clean)).approved

    def test_abnormal_volatility_halves_cap_rejects_opening_and_clears_after_two_calm_bars(
        self, tmp_path: Path
    ) -> None:
        policy = RiskPolicy.from_yaml(realized_vol_baseline=Decimal("0.01"))  # 1 % per bar as the calibrated baseline
        engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        book = FakeBook(Decimal("100000"))
        closes = [50_000.0] * 30 + [50_000.0 * (1.05 if i % 2 else 0.95) for i in range(6)] + [50_000.0] * 60
        bars = [_bar(i, c) for i, c in enumerate(closes)]
        states: list[tuple[int, float | None, bool, dict[str, Decimal]]] = []
        for b in bars:
            a = engine.on_bar(book, market(b))
            states.append(
                (
                    b.close_time_ms,
                    engine.vol_multiple(SYMBOL),
                    engine.vol_limit_active(SYMBOL),
                    dict(a.position_cap_usd),
                )
            )
        multiples = [m for _, m, _, _ in states]
        assert multiples[:24] == [None] * 24 and all(m == 0.0 for m in multiples[24:30] if m is not None)
        spike_bar = next(i for i, (_, m, _, _) in enumerate(states) if m is not None and m >= 3.0)
        assert 30 <= spike_bar <= 33, "three alternating 5 % moves lift the 24-bar vol above 3x the 1 % baseline"
        assert states[spike_bar][2] and states[spike_bar][3] == {SYMBOL: Decimal("2500")}
        assert engine.position_cap_usd(SYMBOL) == Decimal("5000") or not engine.vol_limit_active(SYMBOL)
        # while active: opening rejected, the cap is halved, reduce-only passes
        active_bar = bars[spike_bar]
        decision_engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        for b in bars[: spike_bar + 1]:
            decision_engine.on_bar(book, market(b))
        assert decision_engine.vol_limit_active(SYMBOL) and decision_engine.position_cap_usd(SYMBOL) == Decimal("2500")
        _assert_rejected(
            decision_engine.evaluate(intent(active_bar, "buy"), book, market(active_bar)), "abnormal_volatility"
        )
        book.set_position(SYMBOL, Decimal("0.02"), P)
        assert decision_engine.evaluate(intent(active_bar, "sell", reduce_only=True), book, market(active_bar)).approved
        # clearance: exactly on the second consecutive bar whose multiple is below 2.0
        below = [i for i, (_, m, _, _) in enumerate(states) if i > spike_bar and m is not None and m < 2.0]
        first_clear = next(i for i in below if i - 1 in below)
        assert not states[first_clear][2] and states[first_clear - 1][2]
        assert all(not st[2] for st in states[first_clear:])
        assert states[first_clear][3] == {}

    def test_causal_baseline_warms_after_its_window(self) -> None:
        limits = RiskPolicy.from_yaml().limits
        policy = RiskPolicy(limits, RiskPolicy.from_yaml().registry, MS_PER_HOUR, vol_baseline_window_bars=10)
        engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        book = FakeBook(Decimal("100000"))
        bars = random_walk_bars(60, seed=3, vol=0.002)
        for i, b in enumerate(bars):
            engine.on_bar(book, market(b))
            assert engine.vol_limit_warm(SYMBOL) == (i >= 24 + 10 - 1), i
        assert engine.vol_multiple(SYMBOL) is not None and not engine.vol_limit_active(SYMBOL)
        last = bars[-1]
        spike = [_bar(60 + i, float(last.close) * (1.3 if i % 2 else 0.7)) for i in range(4)]
        for b in spike:
            engine.on_bar(book, market(b))
        assert engine.vol_limit_active(SYMBOL)

    def test_delisted_symbol_reduce_only(self, tmp_path: Path) -> None:
        registry = synthetic_registry(tmp_path)
        policy = RiskPolicy.from_yaml(registry=registry)
        engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        after = make_bar(0, 100, 101, 99, 100, start_ms=FOO_DELISTED + 1, symbol="FOOUSDT")
        engine.on_bar(book, market(after))
        _assert_rejected(
            engine.evaluate(intent(after, "buy", symbol="FOOUSDT"), book, market(after)), "symbol_delisted"
        )
        book.set_position("FOOUSDT", Decimal("10"), Decimal("100"))
        d = engine.evaluate(intent(after, "sell", "1000", reduce_only=True, symbol="FOOUSDT"), book, market(after))
        assert d.approved and d.approved_notional_usd == Decimal("1000")
        before = make_bar(0, 100, 101, 99, 100, start_ms=FOO_LISTED - 10 * MS_PER_HOUR, symbol="FOOUSDT")
        fresh = RiskEngine(policy, ApprovalLedger(":memory:"))
        fresh.on_bar(book, market(before))
        _assert_rejected(
            fresh.evaluate(intent(before, "buy", symbol="FOOUSDT"), book, market(before)), "symbol_not_listed"
        )
        unknown = make_bar(0, 100, 101, 99, 100, symbol="NOPEUSDT")
        other = RiskEngine(policy, ApprovalLedger(":memory:"))
        other.on_bar(book, market(unknown))
        _assert_rejected(
            other.evaluate(intent(unknown, "buy", symbol="NOPEUSDT"), book, market(unknown)), "unknown_symbol"
        )

    def test_reduce_only_rules(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        _assert_rejected(
            engine.evaluate(intent(bar, "sell", reduce_only=True), book, market(bar)), "reduce_only_without"
        )
        book.set_position(SYMBOL, Decimal("0.02"), P)  # 1000 long
        _assert_rejected(
            engine.evaluate(intent(bar, "buy", reduce_only=True), book, market(bar)), "reduce_only_wrong_side"
        )
        d = engine.evaluate(intent(bar, "sell", "1500", reduce_only=True), book, market(bar))
        assert (
            d.approved and d.approved_notional_usd == Decimal("1000.00") and d.reasons == ("reduced:position_notional",)
        )
        d = engine.evaluate(intent(bar, "sell", "400", reduce_only=True), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("400")

    def test_reduce_only_exit_below_min_order_notional_is_approved(self, engine: RiskEngine) -> None:
        """Plan H.5: exits are never blocked; the policy minimum applies to new exposure only (review item 5)."""
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        book.set_position(SYMBOL, Decimal("0.001"), P)  # a 50 USD remnant, below the 100 USD minimum
        d = engine.evaluate(intent(bar, "sell", "50", reduce_only=True), book, market(bar))
        assert d.approved and d.approved_notional_usd == Decimal("50") and d.reasons == ()
        _assert_rejected(engine.evaluate(intent(bar, "buy", "50"), book, market(bar)), "below_min_order_notional")

    def test_market_state_mismatch_and_future_decision(self, engine: RiskEngine) -> None:
        bar, book = _bar(), FakeBook(EQUITY)
        _warm(engine, book, bar)
        eth = make_bar(0, 3000, 3010, 2990, 3000, symbol="ETHUSDT")
        _assert_rejected(engine.evaluate(intent(bar, "buy"), book, market(eth)), "market_state_symbol_mismatch")
        future = intent(bar, "buy", decision_time_ms=bar.close_time_ms + 1)
        _assert_rejected(engine.evaluate(future, book, market(bar)), "decision_time_in_future")


class TestPolicy:
    def test_from_yaml_matches_hypothesis_section_7(self, policy: RiskPolicy) -> None:
        assert policy.limits.source.endswith("phase1.yaml") and DEFAULT_RISK_CONFIG_PATH.is_file()
        assert policy.max_position_notional_usd == 5000 and policy.max_order_notional_usd == 1000
        assert policy.min_order_notional_usd == 100 and policy.max_leverage == 1
        assert policy.max_daily_loss_fraction == Decimal("0.03") and policy.drawdown_halt_fraction == Decimal("0.15")
        assert policy.max_funding_rate_abs == Decimal("0.003") and policy.max_realized_vol_multiple == 3
        assert policy.stale_bar_intervals == 2 and policy.stale_after_ms == 2 * MS_PER_HOUR
        assert len(policy.policy_hash) == 64 and policy.policy_hash == RiskPolicy.from_yaml().policy_hash
        # the committed rows: BTC, ETH and, since E-46, the three renamed names with their rename history
        assert policy.snapshot()["symbol_registry"] == ["BTCUSDT", "EOSUSDT", "ETHUSDT", "FRONTUSDT", "MATICUSDT"]

    def test_policy_rejects_inconsistent_values(self, policy: RiskPolicy) -> None:
        with pytest.raises(PolicyError):
            RiskPolicy(policy.limits, policy.registry, 0)
        with pytest.raises(PolicyError):
            RiskPolicy(policy.limits, policy.registry, MS_PER_HOUR, realized_vol_baseline=Decimal(0))
        with pytest.raises(PolicyError):
            RiskPolicy(policy.limits, policy.registry, MS_PER_HOUR, vol_clear_multiple=Decimal("3.5"))
        with pytest.raises(PolicyError):
            RiskPolicy(policy.limits, policy.registry, MS_PER_HOUR, vol_window_bars=1)


class TestStateRoundTrip:
    def test_state_dict_round_trip_reproduces_decisions(self, policy: RiskPolicy, tmp_path: Path) -> None:
        bars = random_walk_bars(40, seed=4, vol=0.01)
        a = RiskEngine(policy, ApprovalLedger(":memory:"))
        b = RiskEngine(policy, ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        equities = [EQUITY + Decimal(i * 7 - (i % 5) * 40) for i in range(40)]

        def step(engine: RiskEngine, i: int) -> tuple[object, ...]:
            book.equity_usd = equities[i]
            actions = engine.on_bar(book, market(bars[i]))
            d: RiskDecision = engine.evaluate(intent(bars[i], "buy" if i % 3 else "sell"), book, market(bars[i]))
            order = d.approved_order
            return (
                actions,
                d.approved,
                d.approved_notional_usd,
                d.reasons,
                None if order is None else (order.nonce, order.client_order_id),
            )

        full = [step(a, i) for i in range(40)]
        half = [step(b, i) for i in range(20)]
        assert half == full[:20]
        state = b.state_dict()
        c = RiskEngine(policy, ApprovalLedger(":memory:"))
        c.load_state(state)
        assert c.state_dict() == state
        rest = [step(c, i) for i in range(20, 40)]
        assert rest == full[20:]
        with pytest.raises(ValueError):
            RiskEngine(RiskPolicy.from_yaml(realized_vol_baseline=Decimal(1)), ApprovalLedger(":memory:")).load_state(
                state
            )
        assert (
            isinstance(full[0][1], bool)
            and isinstance(bars[0], Bar)
            and isinstance(intent(bars[0], "buy"), OrderIntent)
        )
        assert START_MS == bars[0].open_time_ms
