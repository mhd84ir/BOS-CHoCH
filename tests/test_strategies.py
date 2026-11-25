"""Strategies and baselines (plan task E-13): mapping tables per event and position state; synthetic-trend baselines."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.config.loader import StrategyConfig
from cts.core.time import MS_PER_HOUR, month_of
from cts.core.types import LEG_STATES, Bar, Position, Regime, Signal, StructureSignal
from cts.features.structure import compute_structure
from cts.strategies.base import FLAT, LONG, SHORT, BaseStrategy, SlidingExtreme, StrategyError
from cts.strategies.baselines.buy_hold import BuyHoldStrategy
from cts.strategies.baselines.donchian import DonchianStrategy
from cts.strategies.baselines.flat import FlatStrategy
from cts.strategies.baselines.tsm import TimeSeriesMomentumStrategy, is_last_bar_of_month, month_index
from cts.strategies.bos_choch import (
    EVENT_TO_DIRECTION,
    LEG_TO_DIRECTION,
    BosChochStrategy,
)
from cts.strategies.catalog import (
    CONFIG_DIR,
    PORTFOLIO_STRATEGY_CLASSES,
    STRATEGY_CLASSES,
    build_portfolio_strategy,
    build_strategy,
    is_portfolio_strategy,
    load_strategy,
    strategy_ids,
)
from tests.synthetic import START_MS, fixture_bars, make_bar, random_walk_bars, trend_bars

SYMBOL = "BTCUSDT"
FLAT_POS = Position.flat(SYMBOL)


def _sig(bar: Bar, event: str, leg_after: int) -> StructureSignal:
    return StructureSignal(bar.close_time_ms, bar.symbol, event, leg_after, None, None, None)


def _run(strategy: BaseStrategy, bars: list[Bar], signals: dict[int, StructureSignal] | None = None) -> list[str]:
    out: list[str] = []
    for b in bars:
        s = strategy.on_bar(b, (signals or {}).get(b.close_time_ms), Regime.UNKNOWN, FLAT_POS)
        assert isinstance(s, Signal) and s.strength == 1.0 and s.decision_time_ms == b.close_time_ms
        assert s.strategy_id == strategy.strategy_id and s.symbol == SYMBOL
        out.append(s.target_direction)
    return out


# --------------------------------------------------------------------------------------
# H1a / H1b mapping tables
# --------------------------------------------------------------------------------------


class TestBosChochMappingTables:
    @pytest.mark.parametrize("leg", sorted(LEG_STATES))
    def test_leg_following_maps_every_leg_state(self, leg: int) -> None:
        strat = BosChochStrategy("leg_following", SYMBOL)
        bars = random_walk_bars(3)
        assert _run(strat, bars[:1]) == [FLAT], "no event yet: LEG_NONE → flat"
        sig = strat.on_bar(bars[1], _sig(bars[1], "BOS+", leg), Regime.UNKNOWN, FLAT_POS)
        assert sig is not None and sig.target_direction == LEG_TO_DIRECTION[leg]
        # the target persists on a bar without any signal
        assert _run(strat, bars[2:3]) == [LEG_TO_DIRECTION[leg]]

    def test_leg_following_table_is_hypothesis_1_1(self) -> None:
        assert LEG_TO_DIRECTION == {0: FLAT, 1: LONG, 4: LONG, 2: SHORT, 3: SHORT}

    def test_leg_following_ignores_zone_violations(self) -> None:
        strat = BosChochStrategy("leg_following", SYMBOL)
        bars = random_walk_bars(3)
        strat.on_bar(bars[0], _sig(bars[0], "BOS-", 2), Regime.UNKNOWN, FLAT_POS)
        sig = strat.on_bar(bars[1], _sig(bars[1], "ZONE_VIOLATED", 0), Regime.UNKNOWN, FLAT_POS)
        assert sig is not None and sig.target_direction == SHORT and strat.leg == 2

    @pytest.mark.parametrize(
        ("events", "expected"),
        [
            (["BOS+"], [LONG]),
            (["BOS+", "CHoCH-"], [LONG, FLAT]),
            (["BOS-"], [SHORT]),
            (["BOS-", "CHoCH+"], [SHORT, FLAT]),
            (["BOS+", "BOS+"], [LONG, LONG]),
            (["BOS+", "CHoCH-", "BOS-", "CHoCH+", "BOS+"], [LONG, FLAT, SHORT, FLAT, LONG]),
            (["CHoCH-"], [FLAT]),
            (["ZONE_VIOLATED"], [FLAT]),
            (["BOS-", "ZONE_VIOLATED"], [SHORT, SHORT]),
        ],
    )
    def test_bos_entry_choch_exit_table(self, events: list[str], expected: list[str]) -> None:
        strat = BosChochStrategy("bos_entry_choch_exit", SYMBOL)
        bars = random_walk_bars(len(events) + 1)
        legs = {"BOS+": 1, "BOS-": 2, "CHoCH-": 3, "CHoCH+": 4, "ZONE_VIOLATED": 0}
        got: list[str] = []
        for b, ev in zip(bars, events, strict=False):
            s = strat.on_bar(b, _sig(b, ev, legs[ev]), Regime.UNKNOWN, FLAT_POS)
            assert s is not None
            got.append(s.target_direction)
        assert got == expected
        # a bar without an event keeps the target (flat is a first-class state)
        assert _run(strat, bars[len(events) :]) == [expected[-1]]

    def test_event_table_is_hypothesis_1_2(self) -> None:
        assert EVENT_TO_DIRECTION == {"BOS+": LONG, "CHoCH-": FLAT, "BOS-": SHORT, "CHoCH+": FLAT}
        assert "ZONE_VIOLATED" not in EVENT_TO_DIRECTION

    @pytest.mark.parametrize("name", ["simple_bos_plus", "bos_chain"])
    def test_variants_on_fixture_structure_match_an_independent_replay(self, name: str) -> None:
        bars = fixture_bars(name)
        series = compute_structure(bars)
        signals = {t: series.last_at(t) for t in series.by_close_time}
        h1a = _run(BosChochStrategy("leg_following", SYMBOL), bars, signals)  # type: ignore[arg-type]
        h1b = _run(BosChochStrategy("bos_entry_choch_exit", SYMBOL), bars, signals)  # type: ignore[arg-type]
        # independent replay straight from the series
        leg, target = 0, FLAT
        exp_a: list[str] = []
        exp_b: list[str] = []
        for b in bars:
            for s in series.at(b.close_time_ms):
                if s.event == "ZONE_VIOLATED":
                    continue
                leg = s.leg_after
                target = EVENT_TO_DIRECTION[s.event]
            exp_a.append(LEG_TO_DIRECTION[leg])
            exp_b.append(target)
        assert h1a == exp_a and h1b == exp_b
        assert set(h1a) - {FLAT}, "the fixture must move the strategy off flat"

    def test_state_round_trip(self) -> None:
        bars = fixture_bars("bos_chain")
        series = compute_structure(bars)
        for variant in BosChochStrategy.variants:
            a = BosChochStrategy(variant, SYMBOL)
            full = _run(a, bars, {t: s for t in series.by_close_time if (s := series.last_at(t)) is not None})
            b = BosChochStrategy(variant, SYMBOL)
            half = len(bars) // 2
            _run(b, bars[:half], {t: s for t in series.by_close_time if (s := series.last_at(t)) is not None})
            c = BosChochStrategy(variant, SYMBOL)
            c.load_state(b.state_dict())
            rest = _run(c, bars[half:], {t: s for t in series.by_close_time if (s := series.last_at(t)) is not None})
            assert full[half:] == rest
            assert c.state_dict() == a.state_dict()

    def test_unknown_variant_and_contract_checks(self) -> None:
        with pytest.raises(StrategyError):
            BosChochStrategy("nope", SYMBOL)
        strat = BosChochStrategy("leg_following", SYMBOL)
        bars = random_walk_bars(3)
        strat.on_bar(bars[1], None, Regime.UNKNOWN, FLAT_POS)
        with pytest.raises(StrategyError, match="in order"):
            strat.on_bar(bars[0], None, Regime.UNKNOWN, FLAT_POS)
        with pytest.raises(StrategyError, match="belong to this bar"):
            strat.on_bar(bars[2], _sig(bars[1], "BOS+", 1), Regime.UNKNOWN, FLAT_POS)
        with pytest.raises(StrategyError, match="trades"):
            strat.on_bar(make_bar(5, 1, 2, 0.5, 1.5, symbol="ETHUSDT"), None, Regime.UNKNOWN, FLAT_POS)
        with pytest.raises(StrategyError):
            strat.load_state({"strategy_id": "other", "symbol": SYMBOL})


# --------------------------------------------------------------------------------------
# baselines
# --------------------------------------------------------------------------------------


class TestPassiveBaselines:
    def test_buy_hold_is_always_long(self) -> None:
        bars = random_walk_bars(50)
        assert _run(BuyHoldStrategy("default", SYMBOL), bars) == [LONG] * 50

    def test_flat_is_always_flat(self) -> None:
        bars = random_walk_bars(50)
        assert _run(FlatStrategy("default", SYMBOL), bars) == [FLAT] * 50


def _month_end_closes(bars: list[Bar]) -> dict[int, Decimal]:
    out: dict[int, Decimal] = {}
    for b in bars:
        if is_last_bar_of_month(b):
            out[month_index(month_of(b.close_time_ms))] = b.close
    return out


@pytest.fixture(scope="module")
def bars() -> list[Bar]:
    """2024-01-01 .. ~2025-05: 16 months of hourly bars; seed 5 yields both positive and negative 12-1 returns."""
    return random_walk_bars(24 * 31 * 16, seed=5, drift=0.0, vol=0.01)


class TestTimeSeriesMomentum:
    def test_decisions_only_at_month_end_and_match_hand_rule(self, bars: list[Bar]) -> None:
        strat = TimeSeriesMomentumStrategy("long_short", SYMBOL)
        targets = _run(strat, bars)
        closes = _month_end_closes(bars)
        assert len(closes) >= 15
        expected_after: dict[int, str] = {}
        for m in sorted(closes):
            a, b = closes.get(m - 12), closes.get(m - 1)
            if a is None or b is None:
                expected_after[m] = FLAT
            else:
                expected_after[m] = LONG if b > a else SHORT if b < a else FLAT
        assert any(v != FLAT for v in expected_after.values()), "the walk must produce non-flat months"
        current = FLAT
        changes = 0
        for b, t in zip(bars, targets, strict=True):
            if is_last_bar_of_month(b):
                current = expected_after[month_index(month_of(b.close_time_ms))]
            elif t != current:
                changes += 1
            assert t == current, f"wrong target at {b.close_time_ms}"
        assert changes == 0
        # the first twelve months are flat (no 12-month-old close yet)
        first_signal_month = min(m for m, v in expected_after.items() if v != FLAT)
        assert first_signal_month - min(closes) >= 12

    def test_long_flat_never_shorts_and_agrees_on_longs(self, bars: list[Bar]) -> None:
        ls = _run(TimeSeriesMomentumStrategy("long_short", SYMBOL), bars)
        lf = _run(TimeSeriesMomentumStrategy("long_flat", SYMBOL), bars)
        assert SHORT in ls and SHORT not in lf
        assert [t == LONG for t in ls] == [t == LONG for t in lf]
        assert [FLAT if t == SHORT else t for t in ls] == lf

    def test_state_round_trip(self, bars: list[Bar]) -> None:
        a = TimeSeriesMomentumStrategy("long_short", SYMBOL)
        full = _run(a, bars)
        half = len(bars) // 2
        b = TimeSeriesMomentumStrategy("long_short", SYMBOL)
        _run(b, bars[:half])
        c = TimeSeriesMomentumStrategy("long_short", SYMBOL)
        c.load_state(b.state_dict())
        assert _run(c, bars[half:]) == full[half:]
        assert c.state_dict() == a.state_dict()

    def test_month_end_detection(self) -> None:
        jan_last = make_bar(31 * 24 - 1, 1, 2, 0.5, 1.5, start_ms=START_MS)  # 2024-01-31 23:00
        assert is_last_bar_of_month(jan_last)
        assert not is_last_bar_of_month(make_bar(31 * 24 - 2, 1, 2, 0.5, 1.5, start_ms=START_MS))
        assert month_index("2024-01") + 12 == month_index("2025-01")


class TestDonchian:
    def test_window_sizes_follow_the_interval(self) -> None:
        assert (
            DonchianStrategy("long_short", SYMBOL).entry_bars,
            DonchianStrategy("long_short", SYMBOL).exit_bars,
        ) == (
            1320,
            480,
        )
        d1 = DonchianStrategy("long_short", SYMBOL, {"interval": "1d"})
        assert (d1.entry_bars, d1.exit_bars) == (55, 20)
        with pytest.raises(StrategyError):
            DonchianStrategy("long_short", SYMBOL, {"interval": "7h"})

    def test_sliding_extreme_matches_brute_force(self) -> None:
        values = [Decimal(v) for v in [5, 3, 8, 8, 1, 9, 2, 2, 7, 6, 4]]
        mx, mn = SlidingExtreme(4, want_max=True), SlidingExtreme(4, want_max=False)
        for i, v in enumerate(values):
            if i >= 4:
                window = values[i - 4 : i]
                assert mx.extreme() == max(window) and mn.extreme() == min(window)
            else:
                assert mx.extreme() is None and mn.extreme() is None
            mx.push(v)
            mn.push(v)
        copy = SlidingExtreme(4, want_max=True)
        copy.load(mx.state())
        assert copy.extreme() == mx.extreme()

    def test_uptrend_goes_long_after_warmup_then_exits_and_reverses_on_crash(self) -> None:
        up = trend_bars(1500, step=10.0, start_price=20_000.0)
        last = up[-1]
        crash = trend_bars(260, step=-100.0, start_price=float(last.close), start_ms=last.open_time_ms + MS_PER_HOUR)
        bars = up + crash
        strat = DonchianStrategy("long_short", SYMBOL)
        targets = _run(strat, bars)
        assert targets[:1320] == [FLAT] * 1320, "no entry before 1,320 previous bars exist"
        assert targets[1320] == LONG, "first warm bar of a steady uptrend breaks the 55-day high"
        assert set(targets[1320:1500]) == {LONG}
        crash_targets = targets[1500:]
        assert crash_targets[0] == LONG
        assert FLAT in crash_targets and SHORT in crash_targets
        first_flat = crash_targets.index(FLAT)
        first_short = crash_targets.index(SHORT)
        assert 0 < first_flat < first_short, "exit on the 20-day low comes before the 55-day low breaks"
        assert set(crash_targets[first_flat:first_short]) == {FLAT}
        assert set(crash_targets[first_short:]) == {SHORT}

    def test_daily_interval_scenario_brute_force(self) -> None:
        bars = random_walk_bars(400, seed=9, vol=0.02)
        strat = DonchianStrategy("long_short", SYMBOL, {"interval": "1d"})
        got = _run(strat, bars)
        target = FLAT
        exp: list[str] = []
        for i, b in enumerate(bars):
            new = None
            if i >= 55:
                hh = max(x.high for x in bars[i - 55 : i])
                ll = min(x.low for x in bars[i - 55 : i])
                if b.close > hh:
                    new = LONG
                elif b.close < ll:
                    new = SHORT
            if new is None and i >= 20:
                hh20 = max(x.high for x in bars[i - 20 : i])
                ll20 = min(x.low for x in bars[i - 20 : i])
                if target == LONG and b.close < ll20:
                    new = FLAT
                elif target == SHORT and b.close > hh20:
                    new = FLAT
            if new is not None:
                target = new
            exp.append(target)
        assert got == exp
        assert len({*got}) == 3, "the random walk should visit long, short and flat"

    def test_state_round_trip(self) -> None:
        bars = random_walk_bars(300, seed=9, vol=0.02)
        a = DonchianStrategy("long_short", SYMBOL, {"interval": "1d"})
        full = _run(a, bars)
        b = DonchianStrategy("long_short", SYMBOL, {"interval": "1d"})
        _run(b, bars[:150])
        c = DonchianStrategy("long_short", SYMBOL, {"interval": "1d"})
        c.load_state(b.state_dict())
        assert _run(c, bars[150:]) == full[150:]
        assert c.state_dict() == a.state_dict()


# --------------------------------------------------------------------------------------
# catalog and YAML configurations
# --------------------------------------------------------------------------------------


class TestCatalog:
    def test_every_registered_strategy_has_a_config_file(self) -> None:
        for name in STRATEGY_CLASSES:
            assert (CONFIG_DIR / f"{name}.yaml").is_file(), name
        for name in PORTFOLIO_STRATEGY_CLASSES:
            assert (CONFIG_DIR / f"{name}.yaml").is_file(), name
        assert set(strategy_ids()) == {
            "bos_choch/leg_following",
            "bos_choch/bos_entry_choch_exit",
            "buy_hold/default",
            "flat/default",
            "tsm_12_1/long_short",
            "tsm_12_1/long_flat",
            "donchian_20_55/long_short",
            # the portfolio catalog of E-44 (``flat`` is in both)
            "rank_carry/default",
            "rank_carry_buffered/default",
            "market_ew/default",
            "market_vol_targeted/default",
            "naive_carry/default",
            "btc_buy_hold/default",
            # the H4 catalog of E-51 (``cts.strategies.momentum``)
            "rank_momentum/default",
            "rank_momentum_buffered/default",
            "naive_momentum/default",
            # the H5 catalog of E-54 (``cts.strategies.tsm``)
            "tsm_vol_scaled/default",
            "tsm_vol_scaled_banded/default",
            "naive_tsm/default",
            # the H7 catalog of E-76 (``cts.strategies.lowvol``). Moved at E-76: the set held the ids up to E-54's; H7a
            # and its twin join it, and every earlier id stays
            "lowvol_beta_balanced/default",
            "naive_lowvol/default",
        }
        assert is_portfolio_strategy("rank_carry") and is_portfolio_strategy("flat")
        assert is_portfolio_strategy("rank_momentum") and is_portfolio_strategy("naive_momentum")
        assert not is_portfolio_strategy("buy_hold") and not is_portfolio_strategy("bos_choch")

    @pytest.mark.parametrize("path", sorted(CONFIG_DIR.glob("*.yaml")), ids=lambda p: p.stem)
    def test_build_from_yaml(self, path: Path) -> None:
        cfg = load_strategy(path.stem)
        assert cfg.params["interval"] == "1h"
        if cfg.strategy in STRATEGY_CLASSES:
            strat = build_strategy(cfg, SYMBOL)
            assert strat.strategy_id == cfg.strategy_id
            assert Decimal(str(cfg.params["unit_notional_usd"])) == Decimal(1000)
        else:
            assert is_portfolio_strategy(cfg.strategy)
            portfolio = build_portfolio_strategy(cfg)
            assert portfolio.strategy_id == cfg.strategy_id
            assert "unit_notional_usd" not in cfg.params, "a portfolio strategy is sized by the weights allocator"

    def test_variant_override_changes_the_hash(self) -> None:
        base = load_strategy("tsm_12_1")
        other = load_strategy("tsm_12_1", "long_flat")
        assert other.variant == "long_flat" and other.config_hash != base.config_hash
        assert load_strategy("tsm_12_1", "long_short").config_hash == base.config_hash
        with pytest.raises(StrategyError):
            load_strategy("missing_strategy")
        with pytest.raises(StrategyError):
            build_strategy(StrategyConfig.from_mapping({"strategy": "nope", "variant": "x"}), SYMBOL)
        with pytest.raises(StrategyError):
            build_strategy(StrategyConfig.from_mapping({"strategy": "bos_choch", "variant": "x"}), SYMBOL)
