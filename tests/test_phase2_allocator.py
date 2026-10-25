"""E-45 Phase-2 envelope, part 2: the allocator-side limits of docs/HYPOTHESIS_H3.md §7.3–§7.4.

The net-drift trim closes the heavier leg's smallest post-exit positions first and never opens; the correlated-exposure
factor scales the gross target down and leaves the weights unchanged; both act on hedged books only (the strategy's
``hedged_book`` declaration, not a name list) and record what they measured; the betas are causal OLS slopes with the
fail-closed value 1 below the minimum number of pairs; every new state round-trips.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from cts.config.loader import load_risk_limits
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO, Bar, Position
from cts.portfolio.allocator import AllocatorError
from cts.portfolio.weights import (
    BETA_REFERENCE_SYMBOL,
    REASON_DELISTING_WINDOW,
    AllocationPlan,
    AllocatorLimits,
    Beta,
    BetaEstimator,
    SizingConfig,
    WeightsAllocator,
)
from cts.strategies.carry import PORTFOLIO_STRATEGY_CLASSES
from cts.strategies.portfolio import CloseView, is_hedged_book
from tests.synthetic import START_MS
from tests.test_phase2_limits import H3_YAML

D = Decimal
SID = "test/phase2"
EQUITY = D(10_000)
BTC = BETA_REFERENCE_SYMBOL


def _bar(symbol: str, price: Decimal | float, day: int = 0) -> Bar:
    """A flat hourly bar at an exact Decimal price (no cent rounding: the beta tests need exact returns)."""
    p = Decimal(str(price))
    open_ms = START_MS + day * MS_PER_DAY
    return Bar(open_ms, open_ms + 3_600_000 - 1, symbol, p, p, p, p, Decimal(100), Decimal(100) * p, 100)


def _pos(symbol: str, qty: Decimal, price: Decimal) -> Position:
    return Position(symbol, qty, price, ZERO, ZERO, ZERO, 0)


def _view(
    prices: Mapping[str, Decimal],
    positions: Mapping[str, Position] | None = None,
    *,
    equity: Decimal = EQUITY,
    day: int = 0,
    delisting_window: frozenset[str] = frozenset(),
) -> CloseView:
    bars = {s: _bar(s, p, day) for s, p in prices.items()}
    close = START_MS + day * MS_PER_DAY + 3_600_000 - 1
    return CloseView(
        close_time_ms=close,
        in_window=True,
        bars=bars,
        structure={},
        regime={},
        positions=positions or {s: Position.flat(s) for s in prices},
        equity_usd=equity,
        latest_bars=bars,
        ended=frozenset(),
        delisting_window=delisting_window,
    )


def _plan(alloc: WeightsAllocator, weights: Mapping[str, Decimal], view: CloseView) -> AllocationPlan:
    return alloc.plan(weights, view, SID)


H3_LIMITS = AllocatorLimits.from_risk_limits(load_risk_limits(H3_YAML))


class TestDeclarationsAndLimits:
    def test_hedged_book_is_a_declaration_of_the_strategy_class(self) -> None:
        hedged = {name for name, cls in PORTFOLIO_STRATEGY_CLASSES.items() if cls.hedged_book}
        assert hedged == {"rank_carry", "rank_carry_buffered", "naive_carry"}
        passive = set(PORTFOLIO_STRATEGY_CLASSES) - hedged
        assert passive == {"market_ew", "market_vol_targeted", "btc_buy_hold", "flat"}
        assert is_hedged_book(object()) is True, "a strategy that declares nothing is hedged: the limits apply"
        assert is_hedged_book(PORTFOLIO_STRATEGY_CLASSES["market_ew"]("default", {"interval": "1h"})) is False

    def test_limits_from_the_risk_yaml_and_validation(self) -> None:
        assert H3_LIMITS.net_drift_fraction == D("0.1") and H3_LIMITS.btc_equivalent_fraction == D("0.1")
        assert H3_LIMITS.beta_lookback == 30 and H3_LIMITS.beta_min_pairs == 20 and H3_LIMITS.reference_symbol == BTC
        none = AllocatorLimits.from_risk_limits(None)
        assert none.net_drift_fraction is None and not none.beta_enabled
        phase1 = AllocatorLimits.from_risk_limits(load_risk_limits("config/risk/phase1.yaml"))
        assert phase1 == none and WeightsAllocator(limits=phase1).beta is None
        with pytest.raises(AllocatorError, match="together"):
            AllocatorLimits(btc_equivalent_fraction=D("0.1"))
        with pytest.raises(AllocatorError, match="exceed"):
            AllocatorLimits(btc_equivalent_fraction=D("0.1"), beta_lookback=5, beta_min_pairs=6)
        with pytest.raises(AllocatorError, match="positive"):
            AllocatorLimits(net_drift_fraction=D(0))
        assert H3_LIMITS.as_dict()["beta_lookback"] == 30
        # a plan without the keys records neither limit (the E-44 record, unchanged)
        plan = _plan(WeightsAllocator(), {"A": D("0.5"), "B": D("-0.5")}, _view({"A": D(10), "B": D(20)}))
        assert plan.net_drift is None and plan.beta_exposure is None and plan.hedged_book
        rec = plan.record()
        assert rec["net_drift"] is None and rec["beta_exposure"] is None and rec["hedged_book"] is True


class TestNetDriftTrim:
    LIMITS = AllocatorLimits(net_drift_fraction=D("0.10"))

    def _book(self) -> tuple[dict[str, Decimal], dict[str, Position]]:
        prices = {"A": D(10), "B": D(10), "C": D(10), "D": D(10), "E": D(10)}
        positions = {
            "A": _pos("A", D(200), D(10)),  # 2,000 long; target +1,000 → cut 1,000
            "B": _pos("B", D(150), D(10)),  # 1,500 long; target +1,000 → cut 500
            "C": _pos("C", D(40), D(10)),  # 400 long; not in the weights → closed
            "D": _pos("D", D(-20), D(10)),  # 200 short; target −1,000 → sell 800 (open)
            "E": _pos("E", D(-10), D(10)),  # 100 short; target −1,000 → sell 900 (open)
        }
        return prices, positions

    def test_trim_closes_the_heavier_legs_smallest_residuals_first_and_never_opens(self) -> None:
        prices, positions = self._book()
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.4")), limits=self.LIMITS)
        w = {"A": D("0.25"), "B": D("0.25"), "D": D("-0.25"), "E": D("-0.25")}
        plan = _plan(alloc, w, _view(prices, positions))
        # post-exit net = (2000 + 1500 + 400 − 200 − 100) − (1000 + 500 + 400) = 1,700 > cap 1,000 → long leg heavy
        # residuals after the exits: A 1,000, B 1,000 (tie → name order): A closed in full (2,000), drift 700 ≤ cap
        assert plan.net_drift is not None and plan.net_drift["breached"] is True and plan.net_drift["applies"] is True
        assert plan.net_drift["target_net_usd"] == "0" and plan.net_drift["post_exit_net_usd"] == "1700"
        assert plan.net_drift["drift_before_usd"] == "1700" and plan.net_drift["drift_after_usd"] == "700"
        assert plan.net_drift["cap_usd"] == "1000"
        assert [(t.symbol, t.side, t.notional_usd, t.residual_usd, t.replaced_intents) for t in plan.drift_trims] == [
            ("A", "sell", D(2000), D(1000), 1)
        ]
        assert [(it.symbol, it.side, it.notional_usd, it.reduce_only) for it in plan.reduce_intents] == [
            ("A", "sell", D(2000), True),
            ("B", "sell", D(500), True),
            ("C", "sell", D(400), True),
        ]
        assert [(it.symbol, it.side, it.notional_usd) for it in plan.open_intents] == [
            ("D", "sell", D(800)),
            ("E", "sell", D(900)),
        ]
        assert plan.weights == w and plan.targets_usd["A"] == D("1000.00000000"), "the targets are untouched"
        rec = plan.record()
        assert rec["net_drift"]["trims"][0]["symbol"] == "A" and rec["reduce_intents"] == 3  # type: ignore[index]
        assert alloc.drift_trims == 1

    def test_a_trim_may_need_several_names_and_drops_a_planned_increase(self) -> None:
        prices = {"A": D(10), "B": D(10), "C": D(10), "D": D(10)}
        positions = {
            "A": _pos("A", D(300), D(10)),  # 3,000 long
            "B": _pos("B", D(60), D(10)),  # 600 long
            "C": _pos("C", D(50), D(10)),  # 500 long
            "D": _pos("D", D(-10), D(10)),  # 100 short
        }
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.8")), limits=self.LIMITS)
        # targets at gross 8,000: A +3,200 (increase 200), B +600 (hold), C +600 (increase 100), D −3,600 (sell 3,500)
        w = {"A": D("0.4"), "B": D("0.075"), "C": D("0.075"), "D": D("-0.45")}
        plan = _plan(alloc, w, _view(prices, positions))
        # post-exit net = 3000 + 600 + 500 − 100 = 4,000; target net = 3200 + 600 + 600 − 3600 = 800; drift 3,200
        # smallest residuals first: C (500) → 2,700; B (600) → 2,100; A (3,000) → −900 ≤ 1,000: three trims
        assert [t.symbol for t in plan.drift_trims] == ["C", "B", "A"]
        assert [t.drift_after_usd for t in plan.drift_trims] == [D(2700), D(2100), D(-900)]
        assert [t["drift_after_usd"] for t in plan.net_drift["trims"]] == ["2700", "2100", "-900"]  # type: ignore[index]
        assert [(it.symbol, it.notional_usd) for it in plan.reduce_intents] == [
            ("A", D(3000)),
            ("B", D(600)),
            ("C", D(500)),
        ]
        assert [(it.symbol, it.notional_usd) for it in plan.open_intents] == [("D", D(3500))], "D's open stays"
        assert plan.drift_trims[2].replaced_intents == 1 and plan.drift_trims[0].replaced_intents == 1
        assert plan.drift_trims[1].replaced_intents == 0, "B was at its target: nothing to replace"

    def test_an_overshooting_close_becomes_a_partial_cut_and_the_trim_never_cascades(self) -> None:
        """The orchestrator's scenario: longs +2,100 / +2,200, shorts −1,600 / −1,650, target net 0, cap 1,000.

        A full close of the smallest long (2,100 > drift 1,050 + cap 1,000) would overshoot to −1,050 and the old loop
        went on to close the whole leg; the trim must instead cut exactly the excess (50) and stop.
        """
        prices = {"A": D(10), "B": D(10), "C": D(10), "D": D(10)}
        positions = {
            "A": _pos("A", D(210), D(10)),  # +2,100
            "B": _pos("B", D(220), D(10)),  # +2,200
            "C": _pos("C", D(-160), D(10)),  # −1,600
            "D": _pos("D", D(-165), D(10)),  # −1,650
        }
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.9")), limits=self.LIMITS)
        w = {"A": D("0.25"), "B": D("0.25"), "C": D("-0.25"), "D": D("-0.25")}  # targets ±2,250: increases only
        plan = _plan(alloc, w, _view(prices, positions))
        assert plan.net_drift is not None and plan.net_drift["breached"] is True
        assert plan.net_drift["post_exit_net_usd"] == "1050" and plan.net_drift["drift_after_usd"] == "1000"
        (trim,) = plan.drift_trims
        assert trim.symbol == "A" and trim.partial is True and trim.cut_usd == D(50) and trim.notional_usd == D(50)
        assert trim.residual_usd == D(2100) and trim.drift_before_usd == D(1050) and trim.drift_after_usd == D(1000)
        assert trim.replaced_intents == 1, "A's planned increase (150) is dropped"
        assert [(it.symbol, it.side, it.notional_usd, it.reduce_only) for it in plan.reduce_intents] == [
            ("A", "sell", D(50), True)
        ]
        assert [(it.symbol, it.notional_usd) for it in plan.open_intents] == [
            ("B", D(50)),
            ("C", D(650)),
            ("D", D(600)),
        ]
        rec = plan.net_drift["trims"][0]  # type: ignore[index]
        assert rec["partial"] is True and rec["cut_usd"] == "50" and rec["notional_usd"] == "50"
        # the book after the plan's exits: A 2,050 and B 2,200 long against C and D short — never one-sided
        post_exit = D(2100) - D(50) + D(2200) - D(1600) - D(1650)
        assert abs(post_exit) <= D(1000) and post_exit == D(1000)
        # an excess below the exchange minimum is cut at the minimum (no dust order), still inside the bound
        alloc = WeightsAllocator(
            SizingConfig(gross_fraction=D("0.9"), min_notional_default_usd=D(5)), limits=self.LIMITS
        )
        positions["A"] = _pos("A", D("205.3"), D(10))  # +2,053: post-exit net 1,003, excess 3 < minimum 5
        plan = _plan(alloc, w, _view(prices, positions))
        (trim,) = plan.drift_trims
        assert trim.partial and trim.cut_usd == D(5) and trim.drift_after_usd == D(998) and trim.symbol == "A"
        assert plan.net_drift is not None and plan.net_drift["drift_after_usd"] == "998"
        # a planned partial cut on the trimmed name is kept and the trim's cut is added to it
        positions = {
            "A": _pos("A", D(230), D(10)),  # +2,300; target +2,250 → the plan cuts 50; residual 2,250
            "B": _pos("B", D(240), D(10)),  # +2,400; the plan cuts 150; residual 2,250 (tie with A: name order)
            "C": _pos("C", D(-165), D(10)),  # −1,650
            "D": _pos("D", D(-170), D(10)),  # −1,700
        }
        plan = _plan(alloc, w, _view(prices, positions))
        # post-exit net = 2,250 + 2,250 − 1,650 − 1,700 = 1,150 → excess 150; A's residual 2,250 > 1,150 + 1,000
        (trim,) = plan.drift_trims
        assert trim.symbol == "A" and trim.partial and trim.cut_usd == D(150) and trim.replaced_intents == 1
        assert trim.notional_usd == D(200), "the plan's cut of 50 plus the trim's 150, one reduce-only intent"
        assert [(it.symbol, it.notional_usd) for it in plan.reduce_intents] == [("A", D(200)), ("B", D(150))]
        assert plan.net_drift is not None and plan.net_drift["drift_after_usd"] == "1000"
        # a full close that lands exactly on the bound is still a full close (the smallest position first)
        positions = {
            "A": _pos("A", D(210), D(10)),  # +2,100 → increase; the smallest long, residual 2,100
            "B": _pos("B", D(230), D(10)),  # +2,300 → the plan cuts 50; residual 2,250
            "C": _pos("C", D(-160), D(10)),  # −1,600
            "D": _pos("D", D(-165), D(10)),  # −1,650
        }
        # post-exit net = 2,100 + 2,250 − 1,600 − 1,650 = 1,100; A's residual 2,100 equals 1,100 + 1,000: closing it
        # fully lands on −1,000, inside the bound
        plan = _plan(alloc, w, _view(prices, positions))
        (trim,) = plan.drift_trims
        assert trim.symbol == "A" and not trim.partial and trim.cut_usd == D(2100) and trim.drift_after_usd == D(-1000)
        assert [(it.symbol, it.notional_usd) for it in plan.reduce_intents] == [("A", D(2100)), ("B", D(50))]

    def test_within_the_cap_nothing_is_trimmed_and_the_record_says_so(self) -> None:
        prices = {"A": D(10), "B": D(10)}
        positions = {"A": _pos("A", D(100), D(10)), "B": _pos("B", D(-95), D(10))}  # net +50 of 10,000
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.2")), limits=self.LIMITS)
        plan = _plan(alloc, {"A": D("0.5"), "B": D("-0.5")}, _view(prices, positions))
        assert plan.drift_trims == () and plan.net_drift is not None and plan.net_drift["breached"] is False
        assert plan.net_drift["drift_before_usd"] == plan.net_drift["drift_after_usd"] == "50"
        assert [(it.symbol, it.notional_usd) for it in plan.open_intents] == [("B", D(50))]

    def test_passive_long_baselines_are_exempt_but_measured(self) -> None:
        prices, positions = self._book()
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.4")), limits=self.LIMITS, hedged_book=False)
        w = {"A": D("0.25"), "B": D("0.25"), "D": D("-0.25"), "E": D("-0.25")}
        plan = _plan(alloc, w, _view(prices, positions))
        assert plan.drift_trims == () and plan.hedged_book is False
        assert plan.net_drift is not None and plan.net_drift["applies"] is False and plan.net_drift["breached"] is True
        assert [(it.symbol, it.notional_usd) for it in plan.reduce_intents] == [
            ("A", D(1000)),
            ("B", D(500)),
            ("C", D(400)),
        ]
        assert plan.record()["hedged_book"] is False

    def test_a_passive_long_target_has_zero_drift_by_definition(self) -> None:
        prices = {"A": D(10), "B": D(10)}
        positions = {"A": _pos("A", D(300), D(10)), "B": _pos("B", D(300), D(10))}
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.6")), limits=self.LIMITS, hedged_book=False)
        plan = _plan(alloc, {"A": D("0.5"), "B": D("0.5")}, _view(prices, positions))
        assert plan.net_drift is not None and plan.net_drift["target_net_usd"] == "6000"
        assert plan.net_drift["drift_before_usd"] == plan.net_drift["drift_after_usd"] == "0"


class TestBetaEstimator:
    def test_ols_slope_on_the_reference_and_the_fail_closed_rules(self) -> None:
        est = BetaEstimator(lookback=5, min_pairs=3)
        p_btc = D(100)
        p_a = D(10)
        p_b = D(50)
        est.update({BTC: p_btc, "A": p_a, "B": p_b})
        for r in (D("0.01"), D("-0.02"), D("0.03"), D("0.005")):
            p_btc *= 1 + r
            p_a *= 1 + 2 * r  # A moves twice BTC
            p_b *= 1 + D("0.001")  # B does not care
            est.update({BTC: p_btc, "A": p_a, "B": p_b})
        a, b, ref = est.beta("A"), est.beta("B"), est.beta(BTC)
        assert a.pairs == b.pairs == ref.pairs == 4 and not a.fail_closed and not b.fail_closed
        assert abs(a.value - 2) < D("1e-12") and abs(b.value) < D("1e-12") and ref.value == 1
        assert est.beta("Z") == Beta(D(1), 0, True), "unknown symbol: one, fail closed"
        short = BetaEstimator(lookback=5, min_pairs=5)
        short.load_state(est.state_dict() | {"min_pairs": 5})
        assert short.beta("A") == Beta(D(1), 4, True), "fewer pairs than the minimum: one, fail closed"
        flat = BetaEstimator(lookback=3, min_pairs=2)
        for p in (D(10), D(11), D(12)):
            flat.update({BTC: D(100), "A": p})
        assert flat.beta("A") == Beta(D(1), 2, True), "a reference that did not move: one, fail closed"
        with pytest.raises(AllocatorError):
            BetaEstimator(lookback=3, min_pairs=4)

    def test_a_missing_bar_breaks_the_chain_and_the_window_rolls(self) -> None:
        est = BetaEstimator(lookback=3, min_pairs=2)
        est.update({BTC: D(100), "A": D(10)})
        est.update({BTC: D(101), "A": D(11)})  # pair 1
        est.update({BTC: D(102)})  # A has no bar at this decision: no pair, its chain restarts
        est.update({BTC: D(103), "A": D(12)})  # no pair (no stored price for A)
        assert est.pairs("A") == 1
        for p in (D(104), D(105), D(106)):
            est.update({BTC: p, "A": D(12)})
        assert est.pairs("A") == 3, "the window holds the last three pairs only"
        assert est.decisions == 7

    def test_state_round_trip(self) -> None:
        est = BetaEstimator(lookback=4, min_pairs=2)
        for i, (pb, pa) in enumerate(((100, 10), (102, 10.5), (101, 10.1), (105, 11))):
            est.update({BTC: D(pb), "A": D(str(pa)), "C": D(3 + i)})
        twin = BetaEstimator(lookback=4, min_pairs=2)
        twin.load_state(est.state_dict())
        assert twin.state_dict() == est.state_dict() and twin.beta("A") == est.beta("A")
        twin.update({BTC: D(107), "A": D(12), "C": D(9)})
        est.update({BTC: D(107), "A": D(12), "C": D(9)})
        assert twin.beta("C") == est.beta("C") and twin.pairs("C") == 4
        with pytest.raises(AllocatorError):
            BetaEstimator(lookback=5, min_pairs=2).load_state(est.state_dict())


class TestBetaScaleDown:
    LIMITS = AllocatorLimits(btc_equivalent_fraction=D("0.10"), beta_lookback=5, beta_min_pairs=2)

    def _warm(self, alloc: WeightsAllocator) -> dict[str, Decimal]:
        """Feed decisions so that A has β 2 and B β 0.5 exactly (by construction); returns the next closes."""
        assert alloc.beta is not None
        pb, pa, pbb = D(100), D(10), D(20)
        alloc.beta.update({BTC: pb, "A": pa, "B": pbb})
        for r in (D("0.01"), D("-0.02"), D("0.03"), D("0.005")):
            pb *= 1 + r
            pa *= 1 + 2 * r
            pbb *= 1 + r / 2
            if r != D("0.005"):
                alloc.beta.update({BTC: pb, "A": pa, "B": pbb})
        return {BTC: pb, "A": pa, "B": pbb}

    def test_scale_down_keeps_the_weights_and_records_the_series(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)), limits=self.LIMITS)
        prices = self._warm(alloc)
        w = {"A": D("0.5"), "B": D("-0.5")}
        plan = _plan(alloc, w, _view(prices))  # this plan adds one more pair per name (same betas)
        # Σ w β = 0.5 × 2 − 0.5 × 0.5 = 0.75; BTC-equivalent at gross 10,000 = 7,500 > cap 1,000 → gross 1,333.33
        assert plan.beta_exposure is not None and plan.beta_exposure["scaled"] is True
        assert D(str(plan.beta_exposure["sum_w_beta"])).quantize(D("0.0001")) == D("0.7500")
        assert plan.beta_exposure["cap_usd"] == "1000" and plan.beta_exposure["applies"] is True
        assert plan.gross_target_usd == D("1333.33333333") and plan.weights == w
        assert plan.targets_usd == {"A": D("666.66666666"), "B": D("-666.66666666")}
        assert plan.scale == 1, "the volatility-target factor is reported as it was; the beta cap scales the gross"
        assert plan.beta_exposure["fail_closed"] == [] and plan.beta_exposure["pairs"] == {"A": 4, "B": 4}
        assert [(it.symbol, it.notional_usd) for it in plan.open_intents] == [
            ("A", D("666.66666666")),
            ("B", D("666.66666666")),
        ]
        assert alloc.beta_scale_downs == 1 and plan.beta_scaled

    def test_within_the_cap_nothing_changes_and_fail_closed_betas_are_one(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)), limits=self.LIMITS)
        prices = {BTC: D(100), "A": D(10), "B": D(20)}
        plan = _plan(alloc, {"A": D("0.5"), "B": D("-0.5")}, _view(prices))  # no pairs yet: β = 1 for both
        assert plan.beta_exposure is not None and plan.beta_exposure["betas"] == {"A": "1", "B": "1"}
        assert plan.beta_exposure["fail_closed"] == ["A", "B"] and plan.beta_exposure["sum_w_beta"] == "0"
        assert plan.beta_exposure["scaled"] is False and plan.gross_target_usd == D(10_000)
        # a one-sided book with fail-closed betas is BTC-equivalent to its gross: the cap binds
        plan = _plan(alloc, {"A": D("0.5"), "B": D("0.5")}, _view(prices, day=1))
        assert plan.beta_exposure is not None and plan.beta_exposure["scaled"] is True
        assert plan.gross_target_usd == D("1000.00000000")

    def test_passive_long_baselines_are_exempt_but_the_series_is_recorded(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)), limits=self.LIMITS, hedged_book=False)
        prices = self._warm(alloc)
        plan = _plan(alloc, {"A": D("0.5"), "B": D("0.5")}, _view(prices))
        assert plan.beta_exposure is not None and plan.beta_exposure["applies"] is False
        assert plan.beta_exposure["breached"] is True and plan.beta_exposure["scaled"] is False
        assert plan.gross_target_usd == D(10_000)
        assert D(str(plan.beta_exposure["sum_w_beta"])).quantize(D("0.000001")) == D("1.25")

    def test_allocator_state_round_trip_with_beta_and_trim_counts(self) -> None:
        limits = AllocatorLimits(
            net_drift_fraction=D("0.1"), btc_equivalent_fraction=D("0.1"), beta_lookback=5, beta_min_pairs=2
        )
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)), limits=limits)
        prices = self._warm(alloc)
        _plan(alloc, {"A": D("0.5"), "B": D("-0.5")}, _view(prices))
        state = alloc.state_dict()
        assert state["beta_scale_downs"] == 1 and state["limits"]["beta_lookback"] == 5  # type: ignore[index]
        twin = WeightsAllocator(SizingConfig(gross_fraction=D(1)), limits=limits)
        twin.load_state(state)
        assert twin.state_dict() == state
        view = _view({BTC: D(101), "A": D(10), "B": D(20)}, day=1)
        assert (
            twin.plan({"A": D("0.5"), "B": D("-0.5")}, view, SID).record()
            == alloc.plan({"A": D("0.5"), "B": D("-0.5")}, view, SID).record()
        )
        with pytest.raises(AllocatorError):
            WeightsAllocator(SizingConfig(gross_fraction=D(1))).load_state(state)


class TestDelistingWindowSkips:
    def test_names_in_the_window_get_no_intent_and_are_recorded(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)))
        prices = {"A": D(10), "B": D(10)}
        positions = {"A": _pos("A", D(100), D(10))}  # a position the harness will close itself
        plan = _plan(alloc, {"A": D("0.5"), "B": D("0.5")}, _view(prices, positions, delisting_window=frozenset({"A"})))
        assert [(it.symbol, it.notional_usd) for it in plan.intents] == [("B", D(5000))]
        assert [(s.symbol, s.reason, s.notional_usd) for s in plan.skipped] == [("A", REASON_DELISTING_WINDOW, D(5000))]
