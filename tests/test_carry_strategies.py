"""E-44 item 3: the H3 strategies and baselines on hand-built views (signal, legs, buffer, weights, configs)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from cts.config.loader import ConfigError, StrategyConfig
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar, Position
from cts.strategies.carry import (
    PORTFOLIO_STRATEGY_CLASSES,
    BtcBuyHoldPortfolioStrategy,
    FlatPortfolioStrategy,
    MarketEqualWeightStrategy,
    NaiveCarryStrategy,
    PortfolioStrategyError,
    RankCarryBufferedStrategy,
    RankCarryStrategy,
    dollar_neutral_weights,
    equal_weights,
    funding_rate_per_day,
    leg_size,
    select_legs,
)
from cts.strategies.catalog import build_portfolio_strategy, load_strategy
from cts.strategies.portfolio import (
    CloseView,
    DailyVolumeAtClose,
    DailyVolumeHistory,
    FundingAtClose,
    FundingHistory,
    weights_gross,
)
from tests.carry_fixtures import CARRY_SYMBOLS, DAY0_MS, carry_set, hourly_bars_with_daily_volume, settlements

D = Decimal
H = MS_PER_HOUR
UNIVERSE = {"top_n": 6, "trailing_days": 30, "min_history_days": 60, "min_window_obs": 20}


def _params(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "interval": "1h",
        "decision_hour_utc": 0,
        "signal": {"lookback_days": 3},
        "universe": UNIVERSE,
        "legs": {"entry_quantile": 0.34, "exit_quantile": 0.34},
        "sizing": {"vol_target": {"enabled": False}},
    }
    base.update(extra)
    return base


class TestSignal:
    def test_per_day_rate_makes_4h_and_8h_schedules_comparable(self) -> None:
        bars = hourly_bars_with_daily_volume("AAAUSDT", 0, [1000] * 10)
        eight = FundingHistory("AAAUSDT", settlements(bars, 8, D("0.001")), [8] * 30)
        four = FundingHistory("AAAUSDT", settlements(bars, 4, D("0.0005")), [4] * 60)
        close = bars[9 * 24].close_time_ms  # the 00:00–01:00 close of day 9
        lookback = 3 * MS_PER_DAY
        s8, n8 = funding_rate_per_day(eight.known_at(close), close, lookback)
        s4, n4 = funding_rate_per_day(four.known_at(close), close, lookback)
        assert (n8, n4) == (9, 18), "three days of settlements: 9 at 8 h, 18 at 4 h"
        assert s8 == D("0.003") and s4 == D("0.003"), "0.1 % thrice a day equals 0.05 % six times a day"
        # the window is (close − 3 d, close]: the settlement exactly 3 days before the close is excluded
        at_edge = eight.known_at(close)
        window = at_edge.since(close - lookback)
        assert window[0].time_ms > close - lookback and (close - lookback) < window[0].time_ms <= close
        assert funding_rate_per_day(eight.known_at(DAY0_MS - 1), DAY0_MS - 1, lookback) == (None, 0)

    def test_schedule_change_inside_the_window_is_time_weighted(self) -> None:
        # 8 h at 0.0008 for two days, then 4 h at 0.0002: per day 0.0024 then 0.0012
        times_rates: list[tuple[int, Decimal]] = []
        declared: list[int | None] = []
        for i in range(6):
            times_rates.append((DAY0_MS + i * 8 * H, D("0.0008")))
            declared.append(8)
        for i in range(6):
            times_rates.append((DAY0_MS + 2 * MS_PER_DAY + i * 4 * H, D("0.0002")))
            declared.append(4)
        hist = FundingHistory("X", times_rates, declared)
        close = DAY0_MS + 3 * MS_PER_DAY + H - 1
        value, n = funding_rate_per_day(hist.known_at(close), close, 3 * MS_PER_DAY)
        # window (day0 00:00+, day3 00:59]: 5 of the 8 h settlements (the day-0 00:00 one is excluded), 6 of the 4 h
        # ones and the day-3 00:00 one is 4 h too → Σ rate = 5×0.0008 + 7×0.0002... counted exactly below
        window = hist.known_at(close).since(close - 3 * MS_PER_DAY)
        total = sum((s.rate for s in window), ZERO)
        covered = sum(s.interval_ms for s in window)
        assert n == len(window) and value == total * MS_PER_DAY / covered
        assert D("0.0012") < value < D("0.0024")


class TestLegs:
    def test_leg_size_floors(self) -> None:
        assert leg_size(30, D("0.2")) == 6 and leg_size(29, D("0.2")) == 5 and leg_size(4, D("0.2")) == 0
        assert leg_size(6, D("0.34")) == 2

    def test_plain_quantile_legs(self) -> None:
        ranked = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]
        shorts, longs = select_legs(ranked, D("0.2"), D("0.2"))
        assert shorts == ("A", "B") and longs == ("J", "I")
        w = dollar_neutral_weights(shorts, longs)
        assert w == {"A": D("-0.25"), "B": D("-0.25"), "J": D("0.25"), "I": D("0.25")}
        assert sum(w.values(), ZERO) == 0 and weights_gross(w) == 1
        assert dollar_neutral_weights((), ("J",)) == {} and dollar_neutral_weights(("A",), ()) == {}
        # unequal legs keep equal gross per leg
        w = dollar_neutral_weights(("A", "B", "C"), ("J",))
        assert w["A"] == D("-0.5") / 3 and w["J"] == D("0.5")
        assert abs(sum(w.values(), ZERO)) < D("1e-20"), "dollar-neutral up to the Decimal precision of ½/3"
        assert select_legs([], D("0.2"), D("0.2")) == ((), ())
        assert select_legs(["A", "B"], D("0.2"), D("0.2")) == ((), ()), "two names: a 20 % leg is empty"

    def test_buffer_hysteresis(self) -> None:
        ranked = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]
        entry, exit_ = D("0.2"), D("0.4")
        shorts, longs = select_legs(ranked, entry, exit_)
        assert shorts == ("A", "B") and longs == ("J", "I"), "no previous legs: the entry quantile alone"
        # B slips to rank 4 (inside the top 40 %): it stays; C, now rank 2, enters
        moved = ["A", "C", "D", "B", "E", "F", "G", "H", "I", "J"]
        shorts, longs = select_legs(moved, entry, exit_, previous_short=("A", "B"), previous_long=("J", "I"))
        assert shorts == ("A", "C", "B") and longs == ("J", "I")
        # B slips to rank 5 (outside the top 40 %): it leaves
        moved = ["A", "C", "D", "E", "B", "F", "G", "H", "I", "J"]
        shorts, _ = select_legs(moved, entry, exit_, previous_short=("A", "C", "B"), previous_long=("J", "I"))
        assert shorts == ("A", "C")
        # D at rank 3 is not a member: it does not enter (only the entry quantile admits)
        assert "D" not in shorts
        # a long-leg member that rises to the very top leaves the long leg (outside the bottom 50 %) and enters
        # the short leg; with exit <= 0.5 no name can qualify for both legs (the guard against it is fail-closed)
        flipped = ["J", "A", "B", "C", "D", "E", "F", "G", "H", "I"]
        shorts, longs = select_legs(flipped, D("0.2"), D("0.5"), previous_short=(), previous_long=("J",))
        assert shorts == ("J", "A") and "J" not in longs and longs == ("I", "H")
        # a member that leaves the universe leaves the leg
        shorts, longs = select_legs(ranked[:-1], entry, exit_, previous_short=("A",), previous_long=("J",))
        assert "J" not in longs and longs == ("I",), "nine names: a 20 % leg holds one"
        assert equal_weights(["A", "B"]) == {"A": D("0.5"), "B": D("0.5")} and equal_weights([]) == {}


# --------------------------------------------------------------------------------------
# strategies on views built from the carry fixture
# --------------------------------------------------------------------------------------


def _views_at(day: int, hour: int = 0) -> tuple[CloseView, dict[str, FundingHistory], dict[str, DailyVolumeHistory]]:
    ds, bars = carry_set(days=110, start_day=70)
    funding = {s: FundingHistory(s, md.funding, md.funding_interval_hours) for s, md in ds.data.items()}
    daily = {s: DailyVolumeHistory.from_bars(s, md.bars) for s, md in ds.data.items()}
    close = DAY0_MS + day * MS_PER_DAY + (hour + 1) * H - 1
    at_close = {
        s: next(b for b in bs if b.close_time_ms == close)
        for s, bs in bars.items()
        if any(b.close_time_ms == close for b in bs)
    }
    latest = {
        s: max((b for b in bs if b.close_time_ms <= close), key=lambda b: b.close_time_ms)
        for s, bs in bars.items()
        if bs[0].close_time_ms <= close
    }
    view = CloseView(
        close_time_ms=close,
        in_window=True,
        bars=at_close,
        structure={},
        regime={},
        positions={s: Position.flat(s) for s in ds.symbols},
        equity_usd=D(10_000),
        latest_bars=latest,
        ended=frozenset(),
        funding=FundingAtClose(funding, close),
        daily_quote_volume=DailyVolumeAtClose(daily, close),
    )
    return view, funding, daily


@pytest.fixture(scope="module")
def decision_view() -> CloseView:
    return _views_at(70)[0]


class TestRankCarry:
    def test_decides_only_at_the_decision_close(self, decision_view: CloseView) -> None:
        strat = RankCarryStrategy("default", _params())
        hold_view, _, _ = _views_at(70, hour=5)
        assert not strat.is_decision_close(hold_view.close_time_ms) and strat.is_decision_close(
            decision_view.close_time_ms
        )
        assert strat.on_close(decision_view) is not None and strat.decisions == 1
        assert strat.on_close(hold_view) is None and strat.decisions == 1
        with pytest.raises(PortfolioStrategyError, match="in order"):
            strat.on_close(decision_view)
        late = RankCarryStrategy("default", _params(decision_hour_utc=23))
        assert late.is_decision_close(DAY0_MS + MS_PER_DAY - 1) and not late.is_decision_close(DAY0_MS + H - 1)

    def test_legs_from_the_ranked_universe_and_dollar_neutral_weights(self, decision_view: CloseView) -> None:
        strat = RankCarryStrategy("default", _params())
        weights = strat.on_close(decision_view)
        assert weights is not None
        record = strat.decision_record()
        # day 70: GGG (listed day 40) is too young; the six most liquid of the other seven form the universe
        assert record["universe"] == ["AAAUSDT", "BBBUSDT", "CCCUSDT", "HHHUSDT", "DDDUSDT", "EEEUSDT"]
        assert record["excluded"] == {"history_below_minimum": 1}
        signals, counts = strat.signals(decision_view, tuple(record["universe"]))
        assert counts == {"AAAUSDT": 9, "BBBUSDT": 18, "CCCUSDT": 9, "HHHUSDT": 9, "DDDUSDT": 18, "EEEUSDT": 9}
        assert signals["AAAUSDT"] == D("0.003") and signals["CCCUSDT"] == D("-0.0024")
        assert signals["BBBUSDT"] == D("0.0018") and signals["HHHUSDT"] == D("0.0021")
        ranked = sorted(signals, key=lambda s: (-signals[s], s))
        shorts, longs = strat.legs
        assert shorts == tuple(ranked[:2]) == ("AAAUSDT", "HHHUSDT") and longs[0] == "CCCUSDT"
        assert set(longs) == set(ranked[-2:])
        assert weights == {**{s: D("-0.25") for s in shorts}, **{s: D("0.25") for s in longs}}
        assert sum(weights.values(), ZERO) == 0 and weights_gross(weights) == 1
        assert record["leg_size"] == 2 and record["ranked"] == 6 and record["no_signal"] == []
        assert record["short_leg"] == list(shorts) and record["long_leg"] == list(longs)

    def test_ended_symbol_leaves_the_universe_and_the_legs(self) -> None:
        view, funding, daily = _views_at(96)  # HHH's bars stopped on day 95 (its forced close happened)
        ended = CloseView(
            view.close_time_ms,
            True,
            view.bars,
            {},
            {},
            view.positions,
            view.equity_usd,
            view.latest_bars,
            frozenset({"HHHUSDT"}),
            funding=view.funding,
            daily_quote_volume=view.daily_quote_volume,
        )
        strat = RankCarryStrategy("default", _params())
        weights = strat.on_close(ended)
        assert weights is not None and "HHHUSDT" not in weights
        record = strat.decision_record()
        assert record["excluded"] == {"ended": 1, "history_below_minimum": 1}, "HHH ended; GGG (day 40) has 56 days"
        assert record["universe"] == ["AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT", "EEEUSDT", "FFFUSDT"]
        assert "HHHUSDT" not in record["universe"]

    def test_buffered_variant_keeps_members_and_validates_its_config(self, decision_view: CloseView) -> None:
        strat = RankCarryBufferedStrategy("default", _params(legs={"entry_quantile": 0.34, "exit_quantile": 0.5}))
        first = strat.on_close(decision_view)
        plain = RankCarryStrategy("default", _params()).on_close(decision_view)
        assert first == plain, "without previous legs the buffer changes nothing"
        state = strat.state_dict()
        other = RankCarryBufferedStrategy("default", _params(legs={"entry_quantile": 0.34, "exit_quantile": 0.5}))
        other.load_state(state)
        assert other.legs == strat.legs and other.decisions == 1
        with pytest.raises(ConfigError, match="exit_quantile > legs.entry_quantile"):
            RankCarryBufferedStrategy("default", _params())
        with pytest.raises(ConfigError, match="must equal"):
            RankCarryStrategy("default", _params(legs={"entry_quantile": 0.2, "exit_quantile": 0.4}))
        with pytest.raises(ConfigError, match="0 < legs.entry_quantile"):
            RankCarryStrategy("default", _params(legs={"entry_quantile": 0.6, "exit_quantile": 0.6}))
        with pytest.raises(ConfigError, match="lookback_days"):
            RankCarryStrategy("default", _params(signal={"lookback_days": 0}))
        with pytest.raises(ConfigError, match="decision_hour_utc"):
            RankCarryStrategy("default", _params(decision_hour_utc=24))
        with pytest.raises(PortfolioStrategyError, match="variant"):
            RankCarryStrategy("other", _params())
        with pytest.raises(PortfolioStrategyError, match="different strategy"):
            RankCarryStrategy("default", _params()).load_state(state)


class TestBaselines:
    def test_market_ew_is_the_equal_weight_long_of_the_universe(self, decision_view: CloseView) -> None:
        strat = MarketEqualWeightStrategy("default", _params())
        weights = strat.on_close(decision_view)
        assert weights is not None and len(weights) == 6 and all(w == D(1) / 6 for w in weights.values())
        assert weights_gross(weights) <= D(1) + D("1e-9") and set(weights) == set(strat.decision_record()["universe"])

    def test_naive_carry_follows_the_sign_of_the_last_settlement(self, decision_view: CloseView) -> None:
        strat = NaiveCarryStrategy("default", _params())
        weights = strat.on_close(decision_view)
        assert weights is not None
        for symbol, w in weights.items():
            last = decision_view.funding[symbol].last()
            assert last is not None and (w < 0) == (last.rate > 0) and (w > 0) == (last.rate < 0)
        n = len(weights)
        assert all(abs(w) == D(1) / n for w in weights.values()) and weights_gross(weights) <= D(1) + D("1e-9")
        rec = strat.decision_record()
        assert set(rec["short_leg"]) | set(rec["long_leg"]) | set(rec["no_signal"]) == set(rec["universe"])

    def test_single_symbol_adapters(self) -> None:
        bars = hourly_bars_with_daily_volume("BTCUSDT", 0, [1000] * 3)
        long_pos = Position("BTCUSDT", D(1), bars[0].close, ZERO, ZERO, ZERO, 0)

        def view(bar: Bar, position: Position, in_window: bool = True) -> CloseView:
            return CloseView(
                bar.close_time_ms,
                in_window,
                {"BTCUSDT": bar},
                {},
                {},
                {"BTCUSDT": position},
                D(10_000),
                {"BTCUSDT": bar},
                frozenset(),
            )

        hold = BtcBuyHoldPortfolioStrategy("default", {"interval": "1h", "symbol": "BTCUSDT"})
        assert hold.on_close(view(bars[0], Position.flat("BTCUSDT"), in_window=False)) == {"BTCUSDT": D(1)}
        assert hold.on_close(view(bars[1], Position.flat("BTCUSDT"), in_window=False)) is None, "warm-up: once"
        assert hold.on_close(view(bars[2], Position.flat("BTCUSDT"))) == {"BTCUSDT": D(1)}, (
            "the first in-window close acts on the target seen in the warm-up"
        )
        assert all(hold.on_close(view(b, long_pos)) is None for b in bars[3:6]), "at the target: hold"
        assert hold.on_close(view(bars[6], Position.flat("BTCUSDT"))) == {"BTCUSDT": D(1)}, "flat again: re-enter"
        assert hold.decisions == 3
        flat = FlatPortfolioStrategy("default", {"interval": "1h"})
        assert flat.on_close(view(bars[0], Position.flat("BTCUSDT"))) == {}
        assert flat.on_close(view(bars[1], Position.flat("BTCUSDT"))) is None
        state = hold.state_dict()
        other = BtcBuyHoldPortfolioStrategy("default", {"interval": "1h", "symbol": "BTCUSDT"})
        other.load_state(state)
        assert other.state_dict() == state
        no_bar = CloseView(bars[7].close_time_ms, True, {}, {}, {}, {}, D(1), {}, frozenset())
        assert BtcBuyHoldPortfolioStrategy("default", {}).on_close(no_bar) is None
        with pytest.raises(ConfigError, match="symbol"):
            BtcBuyHoldPortfolioStrategy("default", {"symbol": ""})

    @pytest.mark.parametrize("name", sorted(PORTFOLIO_STRATEGY_CLASSES))
    def test_committed_yaml_builds_and_cites_the_preregistration(self, name: str) -> None:
        cfg: StrategyConfig = load_strategy(name)
        strat = build_portfolio_strategy(cfg)
        assert strat.strategy_id == f"{name}/default"
        params: Mapping[str, object] = cfg.params
        if name == "flat":
            assert "sizing" not in params, "flat.yaml is the untouched H1 baseline file: allocator defaults apply"
            return
        sizing = params.get("sizing")
        assert isinstance(sizing, Mapping)
        vol = sizing.get("vol_target")
        assert isinstance(vol, Mapping)
        expect_vol = name in ("rank_carry", "rank_carry_buffered", "naive_carry", "market_vol_targeted")
        assert vol["enabled"] is expect_vol, name
        if name.startswith("rank_carry") or name in ("market_ew", "market_vol_targeted", "naive_carry"):
            universe = params["universe"]
            assert isinstance(universe, Mapping) and universe["top_n"] == 30 and universe["min_history_days"] == 60
            assert params["decision_hour_utc"] == 0
        if name.startswith("rank_carry"):
            legs = params["legs"]
            assert isinstance(legs, Mapping) and legs["entry_quantile"] == 0.2
            assert legs["exit_quantile"] == (0.4 if name.endswith("buffered") else 0.2)
            signal = params["signal"]
            assert isinstance(signal, Mapping) and signal["lookback_days"] == 3
            assert (
                vol["sigma_target_annual"] == 0.05 and vol["lookback_days"] == 30 and vol["warmup_gross_fraction"] == 0
            )
        text = (load_strategy.__globals__["CONFIG_DIR"] / f"{name}.yaml").read_text(encoding="utf-8")
        # E-47: the values are fixed by the pre-registration draft, no longer placeholders
        assert "docs/HYPOTHESIS_H3.md" in text and "PLACEHOLDER" not in text.upper(), "every YAML cites the document"


def test_symbol_table_of_the_fixture_is_what_the_tests_assume() -> None:
    assert [s for s, *_ in CARRY_SYMBOLS] == [
        "AAAUSDT",
        "BBBUSDT",
        "CCCUSDT",
        "DDDUSDT",
        "EEEUSDT",
        "FFFUSDT",
        "GGGUSDT",
        "HHHUSDT",
    ]
    assert {hours for _, _, _, hours, _ in CARRY_SYMBOLS} == {4, 8}, "mixed 4 h / 8 h schedules"
