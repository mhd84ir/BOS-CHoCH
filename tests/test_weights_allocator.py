"""E-44 item 4: the weights allocator (vol target, ordering, min-notional skips, no pyramiding, state)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_DOWN, Decimal

import pytest

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO, Bar, Position
from cts.portfolio.allocator import AllocatorError
from cts.portfolio.weights import (
    REASON_BELOW_MIN_NOTIONAL,
    REASON_ENDED,
    REASON_NO_PRICE,
    AllocationPlan,
    BasketVolEstimator,
    SizingConfig,
    WeightsAllocator,
    unit_weights,
)
from cts.strategies.portfolio import CloseView
from tests.synthetic import START_MS, make_bar

D = Decimal
SID = "test/weights"
EQUITY = D(10_000)


def _bar(symbol: str, price: Decimal | float, day: int = 0) -> Bar:
    return make_bar(day * 24, price, price, price, price, symbol=symbol)


def _pos(symbol: str, qty: Decimal, price: Decimal) -> Position:
    return Position(symbol, qty, price, ZERO, ZERO, ZERO, 0)


def _view(
    prices: Mapping[str, Decimal],
    positions: Mapping[str, Position] | None = None,
    *,
    equity: Decimal = EQUITY,
    day: int = 0,
    in_window: bool = True,
    ended: frozenset[str] = frozenset(),
) -> CloseView:
    bars = {s: _bar(s, p, day) for s, p in prices.items()}
    close = START_MS + day * MS_PER_DAY + 3_600_000 - 1
    return CloseView(
        close_time_ms=close,
        in_window=in_window,
        bars=bars,
        structure={},
        regime={},
        positions=positions or {s: Position.flat(s) for s in prices},
        equity_usd=equity,
        latest_bars=bars,
        ended=ended,
    )


class TestSizingConfig:
    def test_from_params_and_defaults(self) -> None:
        cfg = SizingConfig.from_params({})
        assert cfg == SizingConfig() and not cfg.vol_target_enabled and cfg.gross_fraction == 1
        cfg = SizingConfig.from_params(
            {
                "sizing": {
                    "gross_fraction": 0.5,
                    "vol_target": {"enabled": True, "sigma_target_annual": 0.05, "lookback_days": 30},
                    "min_notional_default_usd": 5,
                }
            }
        )
        assert cfg.gross_fraction == D("0.5") and cfg.vol_target_enabled and cfg.vol_lookback_days == 30
        assert cfg.as_dict()["vol_target"]["sigma_target_annual"] == "0.05"
        for bad in (
            {"sizing": {"nope": 1}},
            {"sizing": {"vol_target": {"nope": 1}}},
            {"sizing": {"gross_fraction": 1.5}},
            {"sizing": {"vol_target": {"enabled": "yes"}}},
            {"sizing": {"vol_target": {"lookback_days": 1}}},
            {"sizing": 3},
            {"sizing": {"vol_target": {"sigma_target_annual": 0}}},
        ):
            with pytest.raises(ConfigError):
                SizingConfig.from_params(bad)


class TestVolEstimator:
    def test_returns_and_sigma_arithmetic(self) -> None:
        est = BasketVolEstimator(lookback=3, annualisation_days=365)
        w = {"A": D("0.5"), "B": D("-0.5")}
        assert est.update(w, {"A": D(100), "B": D(50)}) is None and est.observations == 0
        # A +10 %, B −10 %: a dollar-neutral basket earns 0.5 × 0.1 + (−0.5) × (−0.1) = +0.10
        assert est.update(w, {"A": D(110), "B": D(45)}) is None and est.returns == (D("0.1"),)
        # A −10 % from 110, B +20 % from 45: 0.5 × (−0.1) + (−0.5) × 0.2 = −0.15
        assert est.update(w, {"A": D(99), "B": D(54)}) is None
        sigma = est.update(w, {"A": D(99), "B": D(54)})  # flat: 0
        assert est.returns == (D("0.1"), D("-0.15"), D("0")) and est.warm and sigma is not None
        mean = (D("0.1") - D("0.15") + 0) / 3
        var = sum(((r - mean) ** 2 for r in est.returns), ZERO) / 2
        assert sigma == var.sqrt() * D(365).sqrt()
        # the window slides: a fourth return drops the first
        est.update(w, {"A": D(99), "B": D(54)})
        assert est.returns == (D("-0.15"), D("0"), D("0"))

    def test_empty_basket_records_no_return_and_missing_prices_contribute_nothing(self) -> None:
        est = BasketVolEstimator(lookback=2)
        est.update({}, {"A": D(1)})
        est.update({}, {"A": D(2)})
        assert est.observations == 0, "no basket, nothing to measure"
        est.update({"A": D(1)}, {"A": D(2)})
        est.update({"A": D(1)}, {"B": D(3)})  # A has no current price: contributes nothing → return 0
        assert est.returns == (D(0),)
        assert unit_weights({"A": D("0.2"), "B": D("-0.6")}) == {"A": D("0.25"), "B": D("-0.75")}
        assert unit_weights({"A": ZERO}) == {}
        with pytest.raises(AllocatorError):
            BasketVolEstimator(lookback=1)

    def test_state_round_trip(self) -> None:
        est = BasketVolEstimator(lookback=2)
        w = {"A": D(1)}
        for p in (D(1), D(2), D(3)):
            est.update(w, {"A": p})
        other = BasketVolEstimator(lookback=2)
        other.load_state(est.state_dict())
        assert other.returns == est.returns and other.sigma_hat == est.sigma_hat and other.observations == 2
        assert other.update(w, {"A": D(6)}) == est.update(w, {"A": D(6)})
        with pytest.raises(AllocatorError, match="different lookback"):
            BasketVolEstimator(lookback=3).load_state(est.state_dict())


def _plan(alloc: WeightsAllocator, weights: Mapping[str, Decimal], view: CloseView) -> AllocationPlan:
    return alloc.plan(weights, view, SID)


class TestPlan:
    def test_opens_from_flat_with_equal_dollar_legs(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D(1)))
        w = {"A": D("0.25"), "B": D("0.25"), "C": D("-0.25"), "D": D("-0.25")}
        plan = _plan(alloc, w, _view({"A": D(10), "B": D(20), "C": D(30), "D": D(40)}))
        assert plan.gross_target_usd == D(10_000) and plan.scale == 1 and plan.sigma_hat_annual is None
        assert plan.reduce_intents == () and [it.symbol for it in plan.open_intents] == ["A", "B", "C", "D"]
        assert {it.symbol: (it.side, it.notional_usd) for it in plan.open_intents} == {
            "A": ("buy", D(2500)),
            "B": ("buy", D(2500)),
            "C": ("sell", D(2500)),
            "D": ("sell", D(2500)),
        }
        assert all(not it.reduce_only and it.order_type == "market" for it in plan.open_intents)
        assert plan.names_long == 2 and plan.names_short == 2 and plan.skipped == ()
        rec = plan.record()
        assert rec["open_intents"] == 4 and rec["targets_usd"]["C"] == "-2500.00000000" and rec["in_window"] is True

    def test_reduce_only_first_then_opens_and_never_beyond_the_target(self) -> None:
        alloc = WeightsAllocator()
        prices = {"A": D(10), "B": D(20), "C": D(30), "D": D(40)}
        positions = {
            "A": _pos("A", D(100), D(10)),  # 1,000 long, target +2,500 → increase by 1,500 (no pyramiding beyond)
            "B": _pos("B", D(-50), D(20)),  # 1,000 short, target +2,500 → close 1,000 then buy 2,500 (reversal)
            "C": _pos("C", D(100), D(30)),  # 3,000 long, target −2,500 → close 3,000 then sell 2,500
            "D": _pos("D", D(-100), D(40)),  # 4,000 short, target −2,500 → cut 1,500
            "E": _pos("E", D(10), D(5)),  # not in the weights → close
        }
        view = _view({**prices, "E": D(5)}, positions)
        w = {"A": D("0.25"), "B": D("0.25"), "C": D("-0.25"), "D": D("-0.25")}
        plan = _plan(alloc, w, view)
        assert [(it.symbol, it.side, it.notional_usd, it.reduce_only) for it in plan.reduce_intents] == [
            ("B", "buy", D(1000), True),
            ("C", "sell", D(3000), True),
            ("D", "buy", D(1500), True),
            ("E", "sell", D(50), True),
        ]
        assert [(it.symbol, it.side, it.notional_usd, it.reduce_only) for it in plan.open_intents] == [
            ("A", "buy", D(1500), False),
            ("B", "buy", D(2500), False),
            ("C", "sell", D(2500), False),
        ]
        assert plan.intents == plan.reduce_intents + plan.open_intents
        assert plan.intents_for("B") == (plan.reduce_intents[0], plan.open_intents[1])
        # already at the target: nothing
        at_target = {"A": _pos("A", D(250), D(10))}
        again = _plan(WeightsAllocator(), {"A": D("0.25")}, _view({"A": D(10)}, at_target))
        assert again.intents == ()

    def test_min_notional_skips_are_recorded_but_full_closes_never_skipped(self) -> None:
        alloc = WeightsAllocator(SizingConfig(min_notional_default_usd=D(5)), min_notional_usd={"BTC": D(50)})
        prices = {"A": D(10), "BTC": D(20_000), "C": D(1)}
        positions = {"A": _pos("A", D("0.2"), D(10)), "C": _pos("C", D(1000), D(1))}  # A: 2 USD dust; C: 1,000
        view = _view(prices, positions, equity=D(10_000))
        # A: target 3 USD (weight 0.0003) → increase by 1 USD < 5 → skipped; BTC: 40 USD < 50 → skipped;
        # C: target 999 → cut 1 USD < 5 → skipped
        w = {"A": D("0.0003"), "BTC": D("0.004"), "C": D("0.0999")}
        plan = _plan(alloc, w, view)
        assert plan.intents == ()
        assert [(s.symbol, s.reason, s.reduce_only, s.notional_usd, s.min_notional_usd) for s in plan.skipped] == [
            ("A", REASON_BELOW_MIN_NOTIONAL, False, D("1.00000000"), D(5)),
            ("BTC", REASON_BELOW_MIN_NOTIONAL, False, D("40.00000000"), D(50)),
            ("C", REASON_BELOW_MIN_NOTIONAL, True, D("1.00000000"), D(5)),
        ]
        assert plan.record()["skipped"][1]["symbol"] == "BTC"
        # the dust position A leaves the weights: closed in full although 2 USD < 5
        plan = _plan(alloc, {"C": D("0.1")}, view)
        assert [(it.symbol, it.notional_usd, it.reduce_only) for it in plan.reduce_intents] == [("A", D(2), True)]
        assert plan.open_intents == () and plan.skipped == ()
        with pytest.raises(AllocatorError):
            WeightsAllocator(min_notional_usd={"X": D(-1)})

    def test_no_price_and_ended_symbols_are_skipped_with_a_reason(self) -> None:
        alloc = WeightsAllocator()
        view = _view({"A": D(10)}, ended=frozenset({"A"}))
        plan = _plan(alloc, {"A": D("0.5"), "Z": D("0.5")}, view)
        assert plan.intents == ()
        assert {s.symbol: s.reason for s in plan.skipped} == {"A": REASON_ENDED, "Z": REASON_NO_PRICE}

    def test_weights_are_validated(self) -> None:
        alloc = WeightsAllocator()
        view = _view({"A": D(10), "B": D(10)})
        with pytest.raises(AllocatorError, match="> 1"):
            _plan(alloc, {"A": D("0.6"), "B": D("-0.6")}, view)
        with pytest.raises(AllocatorError, match="finite Decimal"):
            _plan(alloc, {"A": D("nan")}, view)
        _plan(alloc, {"A": D("0.5"), "B": D("-0.5")}, view)  # exactly 1 is fine

    def test_gross_fraction_scales_everything(self) -> None:
        alloc = WeightsAllocator(SizingConfig(gross_fraction=D("0.5")))
        plan = _plan(alloc, {"A": D(1)}, _view({"A": D(10)}, equity=D(2000)))
        assert plan.gross_target_usd == D(1000) and plan.open_intents[0].notional_usd == D(1000)
        zero = _plan(WeightsAllocator(), {"A": D(1)}, _view({"A": D(10)}, equity=D(-5)))
        assert zero.gross_target_usd == ZERO and zero.intents == ()


class TestVolTarget:
    def test_warm_up_means_no_exposure_then_the_target_scales_the_gross(self) -> None:
        cfg = SizingConfig(
            vol_target_enabled=True, sigma_target_annual=D("0.05"), vol_lookback_days=3, annualisation_days=365
        )
        alloc = WeightsAllocator(cfg)
        w = {"A": D("0.5"), "B": D("-0.5")}
        path = [(D(100), D(50)), (D(110), D(45)), (D(99), D(54)), (D(99), D(54)), (D(100), D(55))]
        plans = [_plan(alloc, w, _view({"A": a, "B": b}, day=i)) for i, (a, b) in enumerate(path)]
        # three decisions deliver no return, no return, one return, two returns: not warm → scale 0, no exposure
        assert [p.vol_warm for p in plans] == [False, False, False, True, True]
        assert all(p.scale == 0 and p.gross_target_usd == 0 and p.intents == () for p in plans[:3])
        sigma = plans[3].sigma_hat_annual
        assert sigma is not None and plans[4].sigma_hat_annual is not None
        assert plans[3].scale == min(D(1), D("0.05") / sigma)
        assert plans[3].gross_target_usd == (D(10_000) * plans[3].scale).quantize(D("0.00000001"), rounding=ROUND_DOWN)
        assert plans[3].open_intents[0].notional_usd == (plans[3].gross_target_usd / 2).quantize(
            D("0.00000001"), rounding=ROUND_DOWN
        )
        assert plans[3].scale < 1, "a basket with 10 % daily moves is far above a 5 % annual target"

    def test_floor_fraction_during_warm_up_and_cap_at_one(self) -> None:
        cfg = SizingConfig(vol_target_enabled=True, warmup_gross_fraction=D("0.2"), vol_lookback_days=2)
        alloc = WeightsAllocator(cfg)
        plan = _plan(alloc, {"A": D(1)}, _view({"A": D(10)}))
        assert plan.scale == D("0.2") and plan.gross_target_usd == D(2000)
        # a basket that never moves: σ̂ = 0 → the factor is capped at 1
        for i in range(1, 4):
            plan = _plan(alloc, {"A": D(1)}, _view({"A": D(10)}, day=i))
        assert plan.vol_warm and plan.sigma_hat_annual == 0 and plan.scale == 1
        # σ_target above the realised vol: also capped at 1
        calm = WeightsAllocator(SizingConfig(vol_target_enabled=True, sigma_target_annual=D(5), vol_lookback_days=2))
        for i, p in enumerate((D(100), D(101), D(100))):
            plan = _plan(calm, {"A": D(1)}, _view({"A": p}, day=i))
        assert plan.vol_warm and plan.scale == 1

    def test_allocator_state_round_trip(self) -> None:
        cfg = SizingConfig(vol_target_enabled=True, vol_lookback_days=2)
        a, b = WeightsAllocator(cfg), WeightsAllocator(cfg)
        for i, p in enumerate((D(100), D(103), D(99))):
            _plan(a, {"A": D(1)}, _view({"A": p}, day=i))
        b.load_state(a.state_dict())
        view = _view({"A": D(101)}, day=3)
        assert _plan(a, {"A": D(1)}, view).record() == _plan(b, {"A": D(1)}, view).record()
        assert b.plans == a.plans
