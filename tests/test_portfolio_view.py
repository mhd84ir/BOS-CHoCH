"""E-44 item 1: funding settlements and the causal daily quote-volume series in the ``CloseView``; E-51: the causal
daily close series alongside them."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet, load_market_data_set
from cts.backtest.harness import MarketData
from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult, SymbolDecision
from cts.backtest.splits import Splits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import Bar, OrderIntent
from cts.data.loader import SilverStore
from cts.strategies.portfolio import (
    DEFAULT_FUNDING_INTERVAL_MS,
    EMPTY_DAILY_CLOSE,
    EMPTY_DAILY_VOLUME,
    EMPTY_FUNDING,
    CloseView,
    DailyCloseAtClose,
    DailyCloseHistory,
    DailyVolumeAtClose,
    DailyVolumeHistory,
    FundingAtClose,
    FundingHistory,
    Settlement,
    day_start_ms,
)
from cts.validation.registry import TrialRegistry
from tests.portfolio_helpers import market_of, settlements_every, walk, write_bars, write_funding, write_registry
from tests.synthetic import START_MS, shuffle_after
from tests.test_portfolio_harness import registry_of, set_spec

H = MS_PER_HOUR
R = Decimal("0.0001")


class TestFundingHistory:
    def test_intervals_from_declared_and_observed_spacing(self) -> None:
        times = [START_MS, START_MS + 8 * H, START_MS + 16 * H, START_MS + 20 * H, START_MS + 24 * H, START_MS + 72 * H]
        rates = [R, 2 * R, 3 * R, 4 * R, 5 * R, 6 * R]
        declared = [8, 8, 8, 4, 4, 4]
        hist = FundingHistory("AAAUSDT", list(zip(times, rates, strict=True)), declared)
        # first: declared; 8h steps: observed = declared; the 8→4 switch: observed 4 h; the hole 24h→72h: capped at 4 h
        assert hist.intervals_ms == (8 * H, 8 * H, 8 * H, 4 * H, 4 * H, 4 * H)
        no_decl = FundingHistory("AAAUSDT", list(zip(times, rates, strict=True)))
        assert no_decl.intervals_ms == (DEFAULT_FUNDING_INTERVAL_MS, 8 * H, 8 * H, 4 * H, 4 * H, 8 * H), (
            "without a declared interval the spacing is read from the data and a hole is capped at 8 h"
        )
        assert hist.settlement(3) == Settlement(START_MS + 20 * H, 4 * R, 4 * H)
        with pytest.raises(ValueError, match="strictly increasing"):
            FundingHistory("X", [(1, R), (1, R)])
        with pytest.raises(ValueError, match="one declared interval"):
            FundingHistory("X", [(1, R), (2, R)], [8])

    def test_known_at_is_a_causal_cut(self) -> None:
        bars = walk("AAAUSDT", 72, seed=1)
        settlements = settlements_every(bars, 8)
        hist = FundingHistory("AAAUSDT", settlements, [8] * len(settlements))
        at = bars[20].close_time_ms  # 20:59:59.999 of day 1: the 16:00 settlement is known, the 24:00 one is not
        known = hist.known_at(at)
        assert known.count == 3 and known.last() is not None and known.last().time_ms == START_MS + 16 * H + 5
        assert all(s.time_ms <= at for s in known.all())
        window = known.since(at - MS_PER_DAY)
        assert [s.time_ms - START_MS for s in window] == [5, 8 * H + 5, 16 * H + 5]
        assert hist.known_at(START_MS - 1).last() is None and hist.known_at(START_MS - 1).since(0) == ()
        # a settlement exactly at the cutoff is known (<=), one millisecond later is not
        assert hist.known_at(START_MS + 5).count == 1 and hist.known_at(START_MS + 4).count == 0
        at_close = FundingAtClose({"AAAUSDT": hist}, at)
        assert at_close["AAAUSDT"].count == 3 and list(at_close) == ["AAAUSDT"] and len(at_close) == 1
        assert at_close.bound_to(START_MS + 9 * H)["AAAUSDT"].count == 2


class TestDailyVolume:
    def test_sum_per_utc_day_and_completed_days_only(self) -> None:
        bars = walk("AAAUSDT", 60, seed=2, start_index=20)  # starts 20:00 of day 0, runs into day 3
        hist = DailyVolumeHistory.from_bars("AAAUSDT", bars)
        assert hist.day_starts == (
            START_MS,
            START_MS + MS_PER_DAY,
            START_MS + 2 * MS_PER_DAY,
            START_MS + 3 * MS_PER_DAY,
        )
        assert hist.bars == (4, 24, 24, 8)
        assert hist.quote_volume[1] == sum((b.quote_volume for b in bars[4:28]), Decimal(0))
        # at the close of the 00:00–01:00 bar of day 2, days 0 and 1 are complete, day 2 is not
        at = START_MS + 2 * MS_PER_DAY + H - 1
        known = hist.known_at(at)
        assert known.count == 2 and known.last_day_start_ms == START_MS + MS_PER_DAY
        assert known.days() == hist.day_starts[:2] and known.values() == hist.quote_volume[:2]
        assert known.window(START_MS, START_MS + 5 * MS_PER_DAY) == hist.quote_volume[:2]
        assert known.window(START_MS + MS_PER_DAY, START_MS + MS_PER_DAY) == (hist.quote_volume[1],)
        assert known.has_day(START_MS + MS_PER_DAY) and not known.has_day(START_MS + 2 * MS_PER_DAY)
        # the last instant of day 2 completes it
        assert hist.known_at(START_MS + 3 * MS_PER_DAY - 1).count == 3
        assert hist.known_at(START_MS + 3 * MS_PER_DAY - 2).count == 2
        at_close = DailyVolumeAtClose({"AAAUSDT": hist}, at)
        assert at_close["AAAUSDT"].count == 2 and at_close.bound_to(START_MS + 3 * MS_PER_DAY)["AAAUSDT"].count == 3
        assert day_start_ms(at) == START_MS + 2 * MS_PER_DAY

    def test_days_without_bars_are_not_observations(self) -> None:
        bars = walk("AAAUSDT", 72, seed=3)
        with_gap = [b for i, b in enumerate(bars) if not (24 <= i < 48)]  # day 1 entirely missing
        hist = DailyVolumeHistory.from_bars("AAAUSDT", with_gap)
        assert hist.day_starts == (START_MS, START_MS + 2 * MS_PER_DAY) and hist.bars == (24, 24)
        with pytest.raises(ValueError, match="in order"):
            DailyVolumeHistory.from_bars("AAAUSDT", list(reversed(bars)))
        with pytest.raises(ValueError, match="daily series of"):
            DailyVolumeHistory.from_bars("BBBUSDT", bars)
        with pytest.raises(ValueError, match="UTC day start"):
            DailyVolumeHistory("X", [START_MS + 1], [Decimal(1)], [1])


class TestDailyClose:
    def test_last_bar_of_the_day_and_completed_days_only(self) -> None:
        bars = walk("AAAUSDT", 60, seed=2, start_index=20)  # starts 20:00 of day 0, runs into day 3
        hist = DailyCloseHistory.from_bars("AAAUSDT", bars)
        volume = DailyVolumeHistory.from_bars("AAAUSDT", bars)
        assert hist.day_starts == volume.day_starts == tuple(START_MS + i * MS_PER_DAY for i in range(4))
        assert len(hist) == 4 and hist.close == (bars[3].close, bars[27].close, bars[51].close, bars[59].close), (
            "the close of the day's last bar: 23:00 for a full day, the last loaded bar for the partial ones"
        )
        # at the close of the 00:00–01:00 bar of day 2, days 0 and 1 are complete, day 2 is not (the same calendar
        # as the volume series: at the H3/H4 decision close the latest observation is yesterday)
        at = START_MS + 2 * MS_PER_DAY + H - 1
        known = hist.known_at(at)
        assert known.count == len(known) == 2 and known.symbol == "AAAUSDT" and known.until_ms == at
        assert known.last_day_start_ms == START_MS + MS_PER_DAY
        assert known.days() == hist.day_starts[:2] and known.values() == hist.close[:2]
        assert known.close_on(START_MS) == bars[3].close and known.close_on(START_MS + MS_PER_DAY) == bars[27].close
        assert known.close_on(START_MS + 2 * MS_PER_DAY) is None, "the running day is not an observation yet"
        assert known.close_on(START_MS - MS_PER_DAY) is None and known.close_on(START_MS + 1) is None
        assert known.has_day(START_MS + MS_PER_DAY) and not known.has_day(START_MS + 2 * MS_PER_DAY)
        assert known.count_through(START_MS + MS_PER_DAY) == 2 and known.count_through(START_MS - 1) == 0
        assert hist.known_at(START_MS + 3 * MS_PER_DAY - 1).count == 3, "the last instant of day 2 completes it"
        assert hist.known_at(START_MS + 3 * MS_PER_DAY - 2).count == 2
        assert hist.known_at(START_MS - 1).count == 0 and hist.known_at(START_MS - 1).last_day_start_ms is None
        at_close = DailyCloseAtClose({"AAAUSDT": hist}, at)
        assert at_close["AAAUSDT"].count == 2 and list(at_close) == ["AAAUSDT"] and len(at_close) == 1
        assert at_close.bound_to(START_MS + 3 * MS_PER_DAY)["AAAUSDT"].count == 3

    def test_days_without_bars_are_not_observations_and_bars_must_be_ordered(self) -> None:
        bars = walk("AAAUSDT", 72, seed=3)
        with_gap = [b for i, b in enumerate(bars) if not (24 <= i < 48)]  # day 1 entirely missing
        hist = DailyCloseHistory.from_bars("AAAUSDT", with_gap)
        assert hist.day_starts == (START_MS, START_MS + 2 * MS_PER_DAY) and hist.close == (
            bars[23].close,
            bars[71].close,
        )
        known = hist.known_at(bars[-1].close_time_ms)
        assert known.close_on(START_MS + MS_PER_DAY) is None, "never interpolated"
        # a partial day with a hole inside it: the last bar present still gives the close
        holed = [b for i, b in enumerate(bars) if i not in (10, 11, 23)]
        assert DailyCloseHistory.from_bars("AAAUSDT", holed).close[0] == bars[22].close
        with pytest.raises(ValueError, match="in order"):
            DailyCloseHistory.from_bars("AAAUSDT", list(reversed(bars)))
        with pytest.raises(ValueError, match="in order"):
            DailyCloseHistory.from_bars("AAAUSDT", [bars[0], bars[2], bars[1]])
        with pytest.raises(ValueError, match="daily series of"):
            DailyCloseHistory.from_bars("BBBUSDT", bars)
        with pytest.raises(ValueError, match="UTC day start"):
            DailyCloseHistory("X", [START_MS + 1], [Decimal(1)])
        with pytest.raises(ValueError, match="strictly increasing"):
            DailyCloseHistory("X", [START_MS, START_MS], [Decimal(1), Decimal(2)])
        with pytest.raises(ValueError, match="one entry per day"):
            DailyCloseHistory("X", [START_MS], [])

    def test_permuting_bars_after_an_instant_changes_no_close_known_before_it(self) -> None:
        bars = walk("AAAUSDT", 240, seed=8)
        t_index = 150  # 06:59:59.999 of day 6
        permuted = shuffle_after(bars, t_index, seed=9)
        assert [b.close for b in permuted[: t_index + 1]] == [b.close for b in bars[: t_index + 1]]
        assert [b.close for b in permuted[t_index + 1 :]] != [b.close for b in bars[t_index + 1 :]]
        a = DailyCloseHistory.from_bars("AAAUSDT", bars)
        b = DailyCloseHistory.from_bars("AAAUSDT", permuted)
        for i in range(t_index + 1):
            at = bars[i].close_time_ms
            assert a.known_at(at).values() == b.known_at(at).values() and a.known_at(at).days() == b.known_at(at).days()
        assert a.known_at(bars[-1].close_time_ms).values() != b.known_at(bars[-1].close_time_ms).values()
        # the day of the permutation point is complete only at its last instant, so even day 6's close differs
        # between the two histories only once day 6 is complete
        day6_end = START_MS + 7 * MS_PER_DAY - 1
        assert a.known_at(day6_end - 1).values() == b.known_at(day6_end - 1).values()


class TestViewValidation:
    def test_accessors_bound_after_the_close_are_refused(self) -> None:
        bars = walk("AAAUSDT", 3, seed=4)
        hist = FundingHistory("AAAUSDT", settlements_every(bars, 8))
        daily = DailyVolumeHistory.from_bars("AAAUSDT", bars)
        close = bars[1].close_time_ms
        closes = DailyCloseHistory.from_bars("AAAUSDT", bars)
        view = CloseView(close, True, {"AAAUSDT": bars[1]}, {}, {}, {}, Decimal(1), {"AAAUSDT": bars[1]}, frozenset())
        assert view.funding is EMPTY_FUNDING and view.daily_quote_volume is EMPTY_DAILY_VOLUME
        assert view.daily_close is EMPTY_DAILY_CLOSE and len(view.daily_close) == 0, "E-43/E-44 call sites: untouched"
        assert len(view.funding) == 0 and view.price_of("AAAUSDT") == bars[1].close and view.price_of("Z") is None
        ok = CloseView(
            close,
            True,
            {"AAAUSDT": bars[1]},
            {},
            {},
            {},
            Decimal(1),
            {"AAAUSDT": bars[1]},
            frozenset(),
            funding=FundingAtClose({"AAAUSDT": hist}, close),
            daily_quote_volume=DailyVolumeAtClose({"AAAUSDT": daily}, close),
            daily_close=DailyCloseAtClose({"AAAUSDT": closes}, close),
        )
        assert ok.funding["AAAUSDT"].count == 1 and ok.daily_quote_volume["AAAUSDT"].count == 0
        assert ok.daily_close["AAAUSDT"].count == 0, "the first day is not complete at its 01:59 close"
        with pytest.raises(ValueError, match="look-ahead"):
            CloseView(
                close,
                True,
                {"AAAUSDT": bars[1]},
                {},
                {},
                {},
                Decimal(1),
                {},
                frozenset(),
                daily_close=DailyCloseAtClose({"AAAUSDT": closes}, close + 1),
            )
        with pytest.raises(ValueError, match="look-ahead"):
            CloseView(
                close,
                True,
                {"AAAUSDT": bars[1]},
                {},
                {},
                {},
                Decimal(1),
                {},
                frozenset(),
                funding=FundingAtClose({"AAAUSDT": hist}, close + 1),
            )
        with pytest.raises(ValueError, match="look-ahead"):
            CloseView(
                close,
                True,
                {"AAAUSDT": bars[1]},
                {},
                {},
                {},
                Decimal(1),
                {},
                frozenset(),
                daily_quote_volume=DailyVolumeAtClose({"AAAUSDT": daily}, close + 1),
            )


class _Probe:
    """A source that records what the view exposes and trades on the sign of the last known settlement."""

    strategy_id = "probe/funding_sign"

    def __init__(self) -> None:
        self.seen: list[tuple[int, str, int | None, int]] = []
        self.closes_seen: list[tuple[int, str, int, Decimal | None]] = []
        self.decisions: list[tuple[int, str, str]] = []

    def on_close(self, view: CloseView) -> Mapping[str, SymbolDecision]:
        out: dict[str, SymbolDecision] = {}
        for symbol in view.bars:
            known = view.funding[symbol]
            last = known.last()
            assert all(s.time_ms <= view.close_time_ms for s in known.all())
            daily = view.daily_quote_volume[symbol]
            assert all(d + MS_PER_DAY - 1 <= view.close_time_ms for d in daily.days())
            self.seen.append((view.close_time_ms, symbol, None if last is None else last.time_ms, daily.count))
            closes = view.daily_close[symbol]
            assert closes.days() == daily.days(), "the two daily series share one calendar of completed days"
            last_day = closes.last_day_start_ms
            self.closes_seen.append(
                (view.close_time_ms, symbol, closes.count, None if last_day is None else closes.close_on(last_day))
            )
            target = "flat" if last is None else ("short" if last.rate > 0 else "long")
            position = view.positions[symbol]
            intents: tuple[OrderIntent, ...] = ()
            if view.in_window and target != position.direction and symbol not in view.ended:
                if not position.is_flat:
                    intents += (
                        OrderIntent(
                            view.close_time_ms,
                            symbol,
                            self.strategy_id,
                            "sell" if position.quantity > 0 else "buy",
                            abs(position.quantity) * view.bars[symbol].close,
                            True,
                            "market",
                            None,
                        ),
                    )
                if target != "flat":
                    intents += (
                        OrderIntent(
                            view.close_time_ms,
                            symbol,
                            self.strategy_id,
                            "buy" if target == "long" else "sell",
                            Decimal(300),
                            False,
                            "market",
                            None,
                        ),
                    )
            if view.in_window:
                self.decisions.append((view.close_time_ms, symbol, target))
            out[symbol] = SymbolDecision(target, intents)
        return out

    def state_dict(self) -> dict[str, object]:
        return {"seen": len(self.seen)}


def _two_symbol_set(funding_bbb: tuple[tuple[int, Decimal], ...]) -> MarketDataSet:
    aaa = walk("AAAUSDT", 240, seed=11)
    bbb = walk("BBBUSDT", 240, seed=12, start_price=20.0)
    return MarketDataSet.from_market_data(
        [market_of(aaa, funding_hours=8), market_of(bbb, funding=funding_bbb)],
        start_ms=aaa[24].open_time_ms,
        end_ms=aaa[-1].close_time_ms,
        warmup_bars=24,
    )


def _run(tmp_path: Path, ds: MarketDataSet, probe: _Probe, trial_id: str) -> tuple[PortfolioBacktest, PortfolioResult]:
    reg = registry_of(tmp_path, ds)
    spec = set_spec(ds, reg, trial_id=trial_id)
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, decision_source=probe)
        return bt, bt.run()


class TestThroughTheHarness:
    def test_view_exposes_the_settlements_and_days_known_at_each_close(self, tmp_path: Path) -> None:
        bbb_bars = walk("BBBUSDT", 240, seed=12, start_price=20.0)
        ds = _two_symbol_set(settlements_every(bbb_bars, 4, rate=-R))
        probe = _Probe()
        _, res = _run(tmp_path, ds, probe, "probe")
        assert res.status == "completed"
        for close, symbol, last_ms, days in probe.seen:
            md = ds.data[symbol]
            expected = md.last_funding_at(close)
            assert last_ms == (None if expected is None else expected[1]), (symbol, close)
            assert days == sum(
                1 for d in DailyVolumeHistory.from_bars(symbol, md.bars).day_starts if d + MS_PER_DAY - 1 <= close
            )
        # E-51: the daily close known at each close is the last bar's close of the latest completed day
        assert probe.closes_seen
        for close, symbol, count, last_close in probe.closes_seen:
            bars = list(ds.data[symbol].bars)
            completed = [b for b in bars if day_start_ms(b.open_time_ms) + MS_PER_DAY - 1 <= close]
            days = sorted({day_start_ms(b.open_time_ms) for b in completed})
            assert count == len(days), (symbol, close)
            expected = None if not completed else max(completed, key=lambda b: b.open_time_ms).close
            assert last_close == expected, (symbol, close)
        # the probe shorted AAA (positive funding) and bought BBB (negative funding)
        assert {f.fill.symbol: f.fill.side for f in res.fills} == {"AAAUSDT": "sell", "BBBUSDT": "buy"}

    def test_shifting_future_settlements_changes_no_decision_before_the_shift(self, tmp_path: Path) -> None:
        bbb_bars = walk("BBBUSDT", 240, seed=12, start_price=20.0)
        base = settlements_every(bbb_bars, 4, rate=-R)
        t_shift = bbb_bars[150].close_time_ms
        flipped = tuple((t, (-rate if t > t_shift else rate)) for t, rate in base)
        assert flipped != base
        probe_a, probe_b = _Probe(), _Probe()
        _, res_a = _run(tmp_path / "a", _two_symbol_set(base), probe_a, "base")
        _, res_b = _run(tmp_path / "b", _two_symbol_set(flipped), probe_b, "flipped")
        before_a = [d for d in probe_a.decisions if d[0] <= t_shift]
        before_b = [d for d in probe_b.decisions if d[0] <= t_shift]
        assert before_a == before_b and before_a
        assert [d for d in res_a.decisions if d.decision_time_ms <= t_shift] == [
            d for d in res_b.decisions if d.decision_time_ms <= t_shift
        ]
        assert [f for f in res_a.fills if f.fill.fill_time_ms <= t_shift] == [
            f for f in res_b.fills if f.fill.fill_time_ms <= t_shift
        ]
        after_a = [d for d in probe_a.decisions if d[0] > t_shift and d[1] == "BBBUSDT"]
        after_b = [d for d in probe_b.decisions if d[0] > t_shift and d[1] == "BBBUSDT"]
        assert after_a != after_b, "the flipped future really changed the later decisions"

    def test_declared_intervals_flow_from_the_silver_store(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "data"
        aaa = walk("AAAUSDT", 72, seed=5)
        bbb = walk("BBBUSDT", 72, seed=6)
        write_bars(data_dir, aaa)
        write_bars(data_dir, bbb)
        write_funding(data_dir, "AAAUSDT", settlements_every(aaa, 8), 8)
        write_funding(data_dir, "BBBUSDT", settlements_every(bbb, 4), 4)
        registry = write_registry(
            tmp_path / "registry.csv", {"AAAUSDT": (aaa[0].open_time_ms, None), "BBBUSDT": (bbb[0].open_time_ms, None)}
        )
        store = SilverStore(data_dir, registry=registry, splits=Splits.load())
        ds = load_market_data_set(store, ["AAAUSDT", "BBBUSDT"], "1h", aaa[0].open_time_ms, aaa[-1].close_time_ms, 0)
        assert ds.data["AAAUSDT"].funding_interval_hours == (8,) * 9
        assert ds.data["BBBUSDT"].funding_interval_hours == (4,) * 18
        hist = FundingHistory("BBBUSDT", ds.data["BBBUSDT"].funding, ds.data["BBBUSDT"].funding_interval_hours)
        assert set(hist.intervals_ms) == {4 * H}
        with pytest.raises(Exception, match="one entry per settlement"):
            MarketData("X", "1h", tuple(aaa[:2]), {}, ((aaa[0].open_time_ms, R),), funding_interval_hours=(8, 8))


def test_market_data_without_declared_intervals_is_unchanged(tmp_path: Path) -> None:
    bars: list[Bar] = walk("AAAUSDT", 10, seed=7)
    md = market_of(bars)
    assert md.funding_interval_hours == ()
    hist = FundingHistory(md.symbol, md.funding, md.funding_interval_hours)
    assert hist.intervals_ms == (DEFAULT_FUNDING_INTERVAL_MS,) * len(md.funding)
