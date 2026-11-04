"""E-51: the H4 strategies on hand-built views (the 21-1 signal, the leg sign, the buffer, the twin, the configs)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO, Bar, Position
from cts.strategies.carry import PORTFOLIO_STRATEGY_CLASSES as H3_CLASSES
from cts.strategies.carry import PortfolioStrategyError, RankCarryStrategy, leg_size
from cts.strategies.catalog import PORTFOLIO_STRATEGY_CLASSES, build_portfolio_strategy, load_strategy, strategy_ids
from cts.strategies.momentum import (
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SKIP_DAYS,
    MOMENTUM_STRATEGY_CLASSES,
    MomentumSignal,
    NaiveMomentumStrategy,
    RankMomentumBufferedStrategy,
    RankMomentumStrategy,
    trailing_return,
)
from cts.strategies.portfolio import (
    CloseView,
    DailyCloseAtClose,
    DailyCloseHistory,
    DailyVolumeAtClose,
    DailyVolumeHistory,
    is_hedged_book,
    weights_gross,
)
from tests.carry_fixtures import DAY0_MS
from tests.momentum_fixtures import bars_with_daily_closes, day_close_ms, momentum_bars, momentum_closes
from tests.synthetic import q2

D = Decimal
ROOT = Path(__file__).resolve().parent.parent
UNIVERSE = {"top_n": 6, "trailing_days": 30, "min_history_days": 60, "min_window_obs": 20}
MOMENTUM_NAMES = ("rank_momentum", "rank_momentum_buffered", "naive_momentum")


def _params(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "interval": "1h",
        "decision_hour_utc": 0,
        "signal": {"lookback_days": 21, "skip_days": 1},
        "universe": UNIVERSE,
        "legs": {"entry_quantile": 0.4, "exit_quantile": 0.4},
        "sizing": {"vol_target": {"enabled": False}},
    }
    base.update(extra)
    return base


def _day(day: int) -> int:
    return DAY0_MS + day * MS_PER_DAY


def _plain(obj: object) -> object:
    if isinstance(obj, Mapping):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_plain(v) for v in obj]
    return obj


# --------------------------------------------------------------------------------------
# the signal
# --------------------------------------------------------------------------------------


class TestSignal:
    def test_trailing_return_reads_exactly_the_two_days(self) -> None:
        closes = momentum_closes()["UPUSDT"]
        hist = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, closes))
        signal = MomentumSignal.from_params(_params(), "test")
        assert (signal.lookback_days, signal.skip_days) == (21, 1) == (DEFAULT_LOOKBACK_DAYS, DEFAULT_SKIP_DAYS)
        assert signal.window(_day(70)) == (_day(47), _day(68)), "decision day 70: C(68) / C(47) − 1"
        at = day_close_ms(70)
        known = hist.known_at(at)
        value = trailing_return(known, *signal.window(_day(70)))
        c68, c47 = closes[68], closes[47]
        assert c68 is not None and c47 is not None and value == c68 / c47 - 1
        assert signal.values(_view_of({"UPUSDT": hist}, at), ["UPUSDT"]) == {"UPUSDT": value}
        # the days around the window do not enter: changing C(69) (the skipped day) or C(46) changes nothing
        for day in (69, 46):
            changed = [q2(D(1)) if i == day else c for i, c in enumerate(closes)]
            other = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, changed))
            assert trailing_return(other.known_at(at), _day(47), _day(68)) == value, day
        # the two days of the window do: changing C(68) or C(47) changes the signal
        for day in (68, 47):
            changed = [q2(D(1)) if i == day else c for i, c in enumerate(closes)]
            other = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, changed))
            assert trailing_return(other.known_at(at), _day(47), _day(68)) != value, day
        # other placeholders: no skip reads C(69); a 7-day lookback reads C(61)
        no_skip = MomentumSignal.from_params(_params(signal={"lookback_days": 21, "skip_days": 0}), "t")
        assert no_skip.window(_day(70)) == (_day(48), _day(69))
        short = MomentumSignal.from_params(_params(signal={"lookback_days": 7, "skip_days": 1}), "t")
        assert short.window(_day(70)) == (_day(61), _day(68))
        c69, c48 = closes[69], closes[48]
        assert c69 is not None and c48 is not None
        assert trailing_return(known, *no_skip.window(_day(70))) == c69 / c48 - 1
        assert signal.record(_day(70)) == {"signal_window": {"start_day_ms": _day(47), "end_day_ms": _day(68)}}

    def test_missing_or_unfinished_day_gives_no_signal_and_nothing_is_interpolated(self) -> None:
        closes = momentum_closes()["GAPUSDT"]  # no bars on day 68
        hist = DailyCloseHistory.from_bars("GAPUSDT", bars_with_daily_closes("GAPUSDT", 0, closes))
        assert not hist.known_at(day_close_ms(70)).has_day(_day(68))
        assert trailing_return(hist.known_at(day_close_ms(70)), _day(47), _day(68)) is None, "end day missing"
        assert trailing_return(hist.known_at(day_close_ms(71)), _day(48), _day(69)) is not None, "both days back"
        # the start day missing
        gap_start: list[Decimal | None] = [None if i == 47 else c for i, c in enumerate(momentum_closes()["UPUSDT"])]
        hist2 = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, gap_start))
        assert trailing_return(hist2.known_at(day_close_ms(70)), _day(47), _day(68)) is None
        # the end day is in the history but not yet complete at the view's instant: unreachable (causal cut)
        full = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, momentum_closes()["UPUSDT"]))
        at_noon_68 = day_close_ms(68, hour=11)
        assert full.known_at(at_noon_68).close_on(_day(68)) is None and full.known_at(at_noon_68).count == 68
        assert trailing_return(full.known_at(at_noon_68), _day(47), _day(68)) is None
        assert full.known_at(day_close_ms(68, hour=23)).close_on(_day(68)) == momentum_closes()["UPUSDT"][68]
        # a symbol whose data ended: its last completed days are still known, later days are not observations
        ended = DailyCloseHistory.from_bars("UPUSDT", bars_with_daily_closes("UPUSDT", 0, closes[:60]))
        assert (
            ended.known_at(day_close_ms(70)).count == 60 and ended.known_at(day_close_ms(70)).close_on(_day(68)) is None
        )
        assert trailing_return(ended.known_at(day_close_ms(70)), _day(47), _day(68)) is None

    def test_signal_config_validation(self) -> None:
        with pytest.raises(ConfigError, match="lookback_days must be >= 1"):
            RankMomentumStrategy("default", _params(signal={"lookback_days": 0, "skip_days": 1}))
        with pytest.raises(ConfigError, match="skip_days must be >= 0"):
            RankMomentumStrategy("default", _params(signal={"lookback_days": 21, "skip_days": -1}))
        with pytest.raises(ConfigError, match="must be an integer"):
            RankMomentumStrategy("default", _params(signal={"lookback_days": 21.5, "skip_days": 1}))
        with pytest.raises(ConfigError, match="must be an integer"):
            NaiveMomentumStrategy("default", _params(signal={"lookback_days": 21, "skip_days": True}))
        defaults = NaiveMomentumStrategy("default", {k: v for k, v in _params().items() if k != "signal"})
        assert (defaults.signal.lookback_days, defaults.signal.skip_days) == (21, 1), "the proposal's placeholders"


# --------------------------------------------------------------------------------------
# views built from the momentum fixture
# --------------------------------------------------------------------------------------


def _view_of(closes: Mapping[str, DailyCloseHistory], at: int) -> CloseView:
    return CloseView(at, True, {}, {}, {}, {}, D(1), {}, frozenset(), daily_close=DailyCloseAtClose(closes, at))


@pytest.fixture(scope="module")
def fixture_bars() -> dict[str, list[Bar]]:
    return momentum_bars()


def view_at(
    bars_by: Mapping[str, list[Bar]], day: int, hour: int = 0, *, ended: frozenset[str] = frozenset()
) -> CloseView:
    close = day_close_ms(day, hour)
    at_close = {s: b for s, bs in bars_by.items() for b in bs if b.close_time_ms == close}
    latest = {
        s: max((b for b in bs if b.close_time_ms <= close), key=lambda b: b.close_time_ms)
        for s, bs in bars_by.items()
        if bs[0].close_time_ms <= close
    }
    return CloseView(
        close_time_ms=close,
        in_window=True,
        bars=at_close,
        structure={},
        regime={},
        positions={s: Position.flat(s) for s in bars_by},
        equity_usd=D(10_000),
        latest_bars=latest,
        ended=ended,
        daily_quote_volume=DailyVolumeAtClose(
            {s: DailyVolumeHistory.from_bars(s, bs) for s, bs in bars_by.items()}, close
        ),
        daily_close=DailyCloseAtClose({s: DailyCloseHistory.from_bars(s, bs) for s, bs in bars_by.items()}, close),
    )


def expected_signals(day: int, lookback: int = 21, skip: int = 1) -> dict[str, Decimal]:
    """The fixture's trailing returns on decision day ``day``, from the designed daily closes."""
    out: dict[str, Decimal] = {}
    for symbol, closes in momentum_closes().items():
        end, start = closes[day - 1 - skip], closes[day - 1 - skip - lookback]
        if end is not None and start is not None:
            out[symbol] = end / start - 1
    return out


class TestRankMomentum:
    def test_decides_only_at_the_decision_close(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strat = RankMomentumStrategy("default", _params())
        decision = view_at(fixture_bars, 70)
        hold = view_at(fixture_bars, 70, hour=5)
        assert strat.is_decision_close(decision.close_time_ms) and not strat.is_decision_close(hold.close_time_ms)
        assert strat.on_close(decision) is not None and strat.decisions == 1
        assert strat.on_close(hold) is None and strat.decisions == 1
        with pytest.raises(PortfolioStrategyError, match="in order"):
            strat.on_close(decision)
        assert strat.strategy_id == "rank_momentum/default" and is_hedged_book(strat)

    def test_top_quantile_long_bottom_quantile_short_dollar_neutral(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strat = RankMomentumStrategy("default", _params())
        view = view_at(fixture_bars, 70)
        weights = strat.on_close(view)
        assert weights is not None
        record = strat.decision_record()
        assert record["universe"] == ["UPUSDT", "MIDUSDT", "FLATUSDT", "DNUSDT", "DN2USDT", "GAPUSDT"], "by volume"
        assert record["excluded"] == {}, "THINUSDT is the seventh candidate of a top-6 universe, not an exclusion"
        expected = expected_signals(70)
        assert "GAPUSDT" not in expected and record["no_signal"] == ["GAPUSDT"], "no bar on day 68: not ranked"
        signals = strat.signals(view, tuple(record["universe"]))
        assert signals == {s: expected[s] for s in record["universe"] if s in expected}
        assert signals["FLATUSDT"] == ZERO and signals["UPUSDT"] > signals["MIDUSDT"] > ZERO > signals["DN2USDT"]
        assert signals["DN2USDT"] > signals["DNUSDT"]
        assert record["ranked"] == 5 and record["leg_size"] == leg_size(5, D("0.4")) == 2
        # the sign convention of H4: the highest returns are LONG, the lowest SHORT (carry shorts its top)
        assert record["long_leg"] == ["UPUSDT", "MIDUSDT"] and record["short_leg"] == ["DNUSDT", "DN2USDT"]
        assert strat.legs == (("DNUSDT", "DN2USDT"), ("UPUSDT", "MIDUSDT"))
        assert weights == {"UPUSDT": D("0.25"), "MIDUSDT": D("0.25"), "DNUSDT": D("-0.25"), "DN2USDT": D("-0.25")}
        assert sum(weights.values(), ZERO) == 0 and weights_gross(weights) == 1
        assert record["trailing_return"] == {s: str(signals[s]) for s in signals}
        assert record["signal_window"] == {"start_day_ms": _day(47), "end_day_ms": _day(68)}
        assert set(record["trailing_return"]) == set(signals) and "FLATUSDT" not in weights

    def test_ranking_is_carry_on_the_negated_signal(self) -> None:
        momentum = RankMomentumStrategy("default", _params())
        carry = RankCarryStrategy("default", _params(signal={"lookback_days": 3}))
        signals = {"A": D("0.1"), "B": D("0.1"), "C": D("-0.2"), "D": D("0.0"), "E": D("-0.2"), "F": D("0.3")}
        assert momentum.ranked(signals) == ["C", "E", "D", "A", "B", "F"], "lowest first, ties by name"
        assert momentum.ranked(signals) == carry.ranked({s: -v for s, v in signals.items()})
        assert carry.ranked(signals) == ["F", "A", "B", "D", "C", "E"], "carry: highest first, ties by name"

    def test_inverted_flag_flips_every_weight(self, fixture_bars: dict[str, list[Bar]]) -> None:
        plain = RankMomentumStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        inverted = RankMomentumStrategy("default", _params(invert_direction=True))
        flipped = inverted.on_close(view_at(fixture_bars, 70))
        assert plain is not None and flipped == {s: -w for s, w in plain.items()}
        assert inverted.strategy_id == "rank_momentum/default+inverted" and inverted.decision_record()["inverted"]

    def test_ended_symbol_leaves_the_universe_and_the_legs(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strat = RankMomentumStrategy("default", _params())
        weights = strat.on_close(view_at(fixture_bars, 70, ended=frozenset({"UPUSDT"})))
        assert weights is not None and "UPUSDT" not in weights
        record = strat.decision_record()
        assert record["excluded"] == {"ended": 1} and "UPUSDT" not in record["universe"]
        assert record["universe"] == ["MIDUSDT", "FLATUSDT", "DNUSDT", "DN2USDT", "GAPUSDT", "THINUSDT"]
        # THINUSDT joins the universe and has a flat signal (0): ranked, but neither top nor bottom
        assert record["no_signal"] == ["GAPUSDT"] and record["ranked"] == 5
        assert record["long_leg"] == ["MIDUSDT", "FLATUSDT"] or record["long_leg"] == ["MIDUSDT", "THINUSDT"]
        assert record["short_leg"] == ["DNUSDT", "DN2USDT"]

    def test_buffer_keeps_a_member_inside_the_exit_quantile(self, fixture_bars: dict[str, list[Bar]]) -> None:
        legs = {"entry_quantile": 0.2, "exit_quantile": 0.5}
        buffered = RankMomentumBufferedStrategy("default", _params(legs=legs))
        plain = RankMomentumStrategy("default", _params(legs={"entry_quantile": 0.2, "exit_quantile": 0.2}))
        first = buffered.on_close(view_at(fixture_bars, 70))
        assert first == plain.on_close(view_at(fixture_bars, 70)), "without previous legs the buffer changes nothing"
        assert buffered.legs == (("DNUSDT",), ("UPUSDT",)), "5 ranked names: a 20 % leg holds one"
        # day 71: MID's 50 % jump on day 69 makes it the top return; UP slips to the second rank, inside the top
        # 50 % (3 of 6): it stays in the long leg while MID enters; the plain rule holds MID alone
        expected = expected_signals(71)
        assert expected["MIDUSDT"] > expected["UPUSDT"] > expected["GAPUSDT"] > expected["FLATUSDT"] > ZERO
        second = buffered.on_close(view_at(fixture_bars, 71))
        assert buffered.legs == (("DNUSDT",), ("MIDUSDT", "UPUSDT")) and second is not None
        assert second == {"MIDUSDT": D("0.25"), "UPUSDT": D("0.25"), "DNUSDT": D("-0.5")}
        assert plain.on_close(view_at(fixture_bars, 71)) == {"MIDUSDT": D("0.5"), "DNUSDT": D("-0.5")}
        assert buffered.decision_record()["no_signal"] == [], "GAPUSDT has both closes on day 71"
        # state round trip carries the legs
        state = buffered.state_dict()
        other = RankMomentumBufferedStrategy("default", _params(legs=legs))
        other.load_state(state)
        assert other.legs == buffered.legs and other.decisions == 2 and other.state_dict() == state
        with pytest.raises(PortfolioStrategyError, match="different strategy"):
            RankMomentumStrategy("default", _params(legs={"entry_quantile": 0.2, "exit_quantile": 0.2})).load_state(
                state
            )

    def test_leg_config_validation(self) -> None:
        with pytest.raises(ConfigError, match="exit_quantile > legs.entry_quantile"):
            RankMomentumBufferedStrategy("default", _params())
        with pytest.raises(ConfigError, match="must equal"):
            RankMomentumStrategy("default", _params(legs={"entry_quantile": 0.2, "exit_quantile": 0.4}))
        with pytest.raises(ConfigError, match="0 < legs.entry_quantile"):
            RankMomentumStrategy("default", _params(legs={"entry_quantile": 0.6, "exit_quantile": 0.6}))
        with pytest.raises(ConfigError, match="decision_hour_utc"):
            RankMomentumStrategy("default", _params(decision_hour_utc=24))
        with pytest.raises(PortfolioStrategyError, match="variant"):
            RankMomentumStrategy("other", _params())


class TestNaiveMomentum:
    def test_sign_of_the_signal_equal_weights_not_dollar_neutral(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strat = NaiveMomentumStrategy("default", _params())
        weights = strat.on_close(view_at(fixture_bars, 70))
        assert weights is not None and strat.strategy_id == "naive_momentum/default" and is_hedged_book(strat)
        record = strat.decision_record()
        assert record["long_leg"] == ["UPUSDT", "MIDUSDT"] and record["short_leg"] == ["DNUSDT", "DN2USDT"]
        assert record["no_signal"] == ["FLATUSDT", "GAPUSDT"], "a zero signal is no signal, like a zero rate"
        assert weights == {"UPUSDT": D("0.25"), "MIDUSDT": D("0.25"), "DNUSDT": D("-0.25"), "DN2USDT": D("-0.25")}
        assert set(record["trailing_return"]) == {"UPUSDT", "MIDUSDT", "FLATUSDT", "DNUSDT", "DN2USDT"}
        # day 71: four positive signals, two negative: ± 1/6 each, net long one third (naive_carry's convention)
        second = strat.on_close(view_at(fixture_bars, 71))
        assert second is not None
        record = strat.decision_record()
        assert record["long_leg"] == ["UPUSDT", "MIDUSDT", "FLATUSDT", "GAPUSDT"]
        assert record["short_leg"] == ["DNUSDT", "DN2USDT"] and record["no_signal"] == []
        assert all(abs(w) == D(1) / 6 for w in second.values()) and weights_gross(second) <= D(1) + D("1e-9")
        assert abs(sum(second.values(), ZERO) - D(2) / 6) < D("1e-20"), "net long a third: no equal-gross legs"
        assert set(record["long_leg"]) | set(record["short_leg"]) | set(record["no_signal"]) == set(record["universe"])
        assert strat.decisions == 2 and strat.on_close(view_at(fixture_bars, 71, hour=7)) is None


# --------------------------------------------------------------------------------------
# catalog and committed YAMLs
# --------------------------------------------------------------------------------------


class TestCatalogAndConfigs:
    def test_catalog_union(self) -> None:
        assert set(MOMENTUM_STRATEGY_CLASSES) == set(MOMENTUM_NAMES)
        assert not (set(MOMENTUM_STRATEGY_CLASSES) & set(H3_CLASSES)), "the two tables do not overlap"
        assert set(PORTFOLIO_STRATEGY_CLASSES) == set(H3_CLASSES) | set(MOMENTUM_STRATEGY_CLASSES)
        ids = strategy_ids()
        assert all(f"{name}/default" in ids for name in MOMENTUM_NAMES)
        for name in MOMENTUM_NAMES:
            assert PORTFOLIO_STRATEGY_CLASSES[name].hedged_book is True, "dollar-neutral books and their twin: hedged"

    @pytest.mark.parametrize("name", MOMENTUM_NAMES)
    def test_committed_yaml_is_the_proposal_value_copied_from_the_carry_file(self, name: str) -> None:
        cfg = load_strategy(name)
        strat = build_portfolio_strategy(cfg)
        assert strat.strategy_id == f"{name}/default" and isinstance(strat, MOMENTUM_STRATEGY_CLASSES[name])
        params = _plain(cfg.params)
        assert isinstance(params, dict)
        twin = _plain(load_strategy("naive_carry" if name == "naive_momentum" else "rank_carry").params)
        assert isinstance(twin, dict)
        for key in ("interval", "decision_hour_utc", "universe", "sizing"):
            assert params[key] == twin[key], f"{name}: the {key} block is the H3 file's, verbatim"
        assert params["signal"] == {"lookback_days": 21, "skip_days": 1}, "the proposal's 21-1 signal"
        if name.startswith("rank_momentum"):
            assert params["legs"] == {"entry_quantile": 0.2, "exit_quantile": 0.4 if name.endswith("buffered") else 0.2}
        else:
            assert "legs" not in params
        text = (ROOT / "config" / "strategies" / f"{name}.yaml").read_text(encoding="utf-8")
        # the H4 freeze (sheet B9): the headers name the document that fixes the values; no value changed
        assert "docs/decisions/h4_proposal.md" in text and "docs/HYPOTHESIS_H4.md" in text
        assert "DRAFT" not in text and "PLACEHOLDER" not in text.upper()
        assert "tuned on data" in text
