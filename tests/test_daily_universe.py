"""E-44 item 2: the causal daily universe rule against ``causal_daily_top`` and the committed screen."""

from __future__ import annotations

import datetime as dt
import os
from decimal import Decimal
from pathlib import Path

import pytest

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, month_bounds_ms, parse_utc
from cts.data.universe_screen import ScreenParams, build_screen, causal_daily_top, rank_candidates, symbol_measures
from cts.portfolio.universe import (
    REASON_ENDED,
    REASON_HISTORY,
    REASON_NO_BAR_ON_RANKING_DAY,
    REASON_NOT_PERPETUAL,
    REASON_WINDOW_OBS,
    REASON_ZERO_MEASURE,
    DailyUniverse,
    UniverseParams,
)
from cts.strategies.portfolio import DailyVolumeAtClose, DailyVolumeHistory
from tests.carry_fixtures import DAY0_MS, hourly_bars_with_daily_volume, write_daily_silver
from tests.synthetic import DATA_DIR

#: (symbol, first day, daily quote volumes): the shapes of ``tests/test_universe_screen.py`` plus a settled history
PROFILES: tuple[tuple[str, int, list[int]], ...] = (
    ("BIGUSDT", 0, [1000] * 200),
    ("MIDUSDT", 0, [500] * 120 + [5000] * 80),
    ("LATEUSDT", 100, [9000] * 100),
    ("ENDEDUSDT", 0, [2000] * 90),
    ("DEADUSDT", 0, [0] * 200),
    ("DUPUSDT", 0, [100] * 100),
    ("SPIKEUSDT", 0, [100] * 50 + [5000] * 16 + [100] * 134),
    ("OLDUSDTSETTLED", 0, [99999] * 200),
)


@pytest.fixture(scope="module")
def hists() -> dict[str, DailyVolumeHistory]:
    """The daily series the harness would build from the hourly bars of the profiles."""
    return {
        symbol: DailyVolumeHistory.from_bars(symbol, hourly_bars_with_daily_volume(symbol, first, qv, seed=i))
        for i, (symbol, first, qv) in enumerate(PROFILES)
    }


@pytest.fixture(scope="module")
def screen_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = tmp_path_factory.mktemp("screen") / "data"
    for symbol, first, qv in PROFILES:
        write_daily_silver(data, symbol, first, qv)
    return data


def _day(d: dt.date) -> int:
    return parse_utc(d.isoformat())


class TestAgreementWithTheScreen:
    @pytest.mark.parametrize("n", [1, 2, 3, 5])
    def test_same_universe_as_causal_daily_top_on_every_day(
        self, screen_data: Path, hists: dict[str, DailyVolumeHistory], n: int
    ) -> None:
        params = ScreenParams(
            top_n=5,
            trailing_days=30,
            min_history_days=60,
            min_window_obs=20,
            start_month="2020-02",
            end_month="2020-07",
        )
        symbols = [s for s, _, _ in PROFILES if not s.endswith("SETTLED")]  # the screen never reads settled rows
        long, _ = symbol_measures(screen_data, symbols, params)
        ranked = rank_candidates(long, params)
        causal = causal_daily_top(ranked, n)
        rule = DailyUniverse(UniverseParams(top_n=n, trailing_days=30, min_history_days=60, min_window_obs=20))
        start_ms, end_ms = params.window_ms
        day = start_ms + MS_PER_DAY  # the first day whose ranking day lies inside the screen's window
        checked = 0
        while day <= end_ms + 1:
            close = day + MS_PER_HOUR - 1  # the 00:00–01:00 bar's close of day d
            mine = rule.select(day, DailyVolumeAtClose(hists, close))
            expected = causal.get(dt.datetime.fromtimestamp(day / 1000, tz=dt.UTC).date(), [])
            assert list(mine.symbols) == expected, dt.datetime.fromtimestamp(day / 1000, tz=dt.UTC).date()
            # the measures agree with the screen's floats on the ranking day
            ranking_day = dt.datetime.fromtimestamp((day - MS_PER_DAY) / 1000, tz=dt.UTC).date()
            rows = {
                r["symbol"]: r["median_qv"] for r in ranked.filter(ranked["day"] == ranking_day).iter_rows(named=True)
            }
            assert set(rows) == set(mine.measures)
            for s, m in mine.measures.items():
                assert float(m) == pytest.approx(rows[s])
            checked += 1
            day += MS_PER_DAY
        assert checked > 150

    def test_every_selected_symbol_is_inside_the_screens_union(
        self, screen_data: Path, hists: dict[str, DailyVolumeHistory]
    ) -> None:
        params = ScreenParams(
            top_n=3,
            trailing_days=30,
            min_history_days=60,
            min_window_obs=20,
            start_month="2020-02",
            end_month="2020-07",
        )
        symbols = [s for s, _, _ in PROFILES if not s.endswith("SETTLED")]
        long, bars_read = symbol_measures(screen_data, symbols, params)
        ranked = rank_candidates(long, params)
        doc = build_screen(ranked, params, bars_read=bars_read, generated_utc="t", source="s")
        start_ms, end_ms = params.window_ms
        for n in (1, 2, 3):
            rule = DailyUniverse(UniverseParams(top_n=n))
            selected: set[str] = set()
            day = start_ms + MS_PER_DAY
            while day <= end_ms + 1:
                selected |= set(rule.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1)).symbols)
                day += MS_PER_DAY
            assert selected and selected <= set(doc["union"]), n
        assert "SPIKEUSDT" in doc["union"], "the intra-month spike is a daily extra of the screen"


class TestRule:
    def test_exclusion_reasons(self, hists: dict[str, DailyVolumeHistory]) -> None:
        rule = DailyUniverse(UniverseParams(top_n=10))
        day = DAY0_MS + 70 * MS_PER_DAY
        sel = rule.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1), excluded=["BIGUSDT"])
        assert sel.excluded["OLDUSDTSETTLED"] == REASON_NOT_PERPETUAL
        assert sel.excluded["BIGUSDT"] == REASON_ENDED
        assert sel.excluded["LATEUSDT"] == REASON_NO_BAR_ON_RANKING_DAY, "not listed yet on day 69"
        assert sel.excluded["DEADUSDT"] == REASON_ZERO_MEASURE
        assert sel.symbols == ("SPIKEUSDT", "ENDEDUSDT", "MIDUSDT", "DUPUSDT"), (
            "the spike (16 of 30 days at 5000) ranks first"
        )
        assert sel.rank("SPIKEUSDT") == 1 and sel.rank("DUPUSDT") == 4 and sel.rank("BIGUSDT") is None
        rec = sel.record()
        assert rec["universe_size"] == 4 and rec["candidates"] == 4 and rec["excluded"][REASON_ENDED] == 1
        # day 95: ENDED has no bar on day 94 (its last bar is day 89) → excluded; LATE has 55 bars → history
        day = DAY0_MS + 156 * MS_PER_DAY
        sel = rule.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1))
        assert sel.excluded["ENDEDUSDT"] == REASON_NO_BAR_ON_RANKING_DAY
        assert sel.excluded["LATEUSDT"] == REASON_HISTORY, "listed on day 100: 56 days of history on day 155"
        day = DAY0_MS + 161 * MS_PER_DAY
        sel = rule.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1))
        assert sel.symbols[0] == "LATEUSDT", "its 60th day of data: eligible, and the largest"
        # a thin window: 72 days of history but only 12 observations in the trailing 30 days [60, 89]
        sparse_bars = hourly_bars_with_daily_volume("SPARSEUSDT", 0, [1000] * 90)
        kept = [b for b in sparse_bars if not (60 <= (b.open_time_ms - DAY0_MS) // MS_PER_DAY < 78)]
        sparse = {"SPARSEUSDT": DailyVolumeHistory.from_bars("SPARSEUSDT", kept)}
        day = DAY0_MS + 90 * MS_PER_DAY
        sel = rule.select(day, DailyVolumeAtClose(sparse, day + MS_PER_HOUR - 1))
        assert sel.excluded["SPARSEUSDT"] == REASON_WINDOW_OBS

    def test_rule_is_causal_in_the_accessor(self, hists: dict[str, DailyVolumeHistory]) -> None:
        rule = DailyUniverse(UniverseParams(top_n=3))
        day = DAY0_MS + 100 * MS_PER_DAY
        early = rule.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1))
        late = rule.select(day, DailyVolumeAtClose(hists, day + 23 * MS_PER_HOUR - 1))
        assert early == late, "the ranking day is d − 1 whatever the hour of the close inside d"
        with pytest.raises(ValueError, match="bound before day"):
            rule.select(day, DailyVolumeAtClose(hists, day - MS_PER_DAY))
        with pytest.raises(ValueError, match="UTC day start"):
            rule.select(day + 1, DailyVolumeAtClose(hists, day + MS_PER_HOUR))

    def test_params_from_config(self) -> None:
        assert UniverseParams.from_params({}) == UniverseParams(30, 30, 60, 20)
        p = UniverseParams.from_params({"universe": {"top_n": 20, "min_history_days": 10}})
        assert p.top_n == 20 and p.min_history_days == 10 and p.as_dict()["trailing_days"] == 30
        with pytest.raises(ConfigError, match="unknown"):
            UniverseParams.from_params({"universe": {"n": 3}})
        with pytest.raises(ConfigError, match="integer"):
            UniverseParams.from_params({"universe": {"top_n": "30"}})
        with pytest.raises(ConfigError, match="mapping"):
            UniverseParams.from_params({"universe": 3})
        with pytest.raises(ConfigError, match="positive"):
            UniverseParams(top_n=0)
        with pytest.raises(ConfigError, match="cannot exceed"):
            UniverseParams(min_window_obs=31)


# --------------------------------------------------------------------------------------
# real data (the shared research store; skipped without it)
# --------------------------------------------------------------------------------------

REAL_DATA_DIR = Path(os.environ.get("CTS_DATA_DIR", str(DATA_DIR)))
needs_data = pytest.mark.skipif(
    not (REAL_DATA_DIR / "silver").is_dir(), reason="data/silver is absent (set CTS_DATA_DIR or run the backfill)"
)


@needs_data
def test_real_train_data_universe_is_inside_the_screen_union_and_matches_its_causal_month_lists() -> None:
    """2020-10 → 2021-01 (train): the daily top-30 from the 1h bars ⊆ the committed union, and the top-40 on
    the first day of each month equals the screen's ``months_causal`` list (the ranking at the previous
    month-end, from Vision's daily files) in rank order."""
    from cts.backtest.splits import Splits
    from cts.data.loader import DataIntegrityError, SilverStore
    from cts.data.symbol_registry import SymbolRegistry
    from cts.data.symbol_universe import read_universe_csv
    from cts.data.universe_registry import registry_from_universe
    from cts.data.universe_screen import read_screen

    doc = read_screen()
    union = list(doc["union"])
    registry = registry_from_universe(read_universe_csv(), union, base=SymbolRegistry.load())
    store = SilverStore(REAL_DATA_DIR, registry=registry, splits=Splits.load())
    lo, hi = parse_utc("2020-07-01"), parse_utc("2021-01-01") + MS_PER_HOUR - 1  # train only
    hists: dict[str, DailyVolumeHistory] = {}
    for symbol in union:
        record = registry.get(symbol)
        a = max(lo, record.listed_from_ms)
        b = hi if record.delisted_after_ms is None else min(hi, record.delisted_after_ms)
        if b <= a:
            continue
        try:
            bars = store.bars(symbol, "1h", a, b)
        except DataIntegrityError as exc:
            if "no silver data" not in str(exc):
                raise
            continue
        if bars:
            hists[symbol] = DailyVolumeHistory.from_bars(symbol, bars)
    assert len(hists) >= 40
    top30 = DailyUniverse(UniverseParams(top_n=30))
    top40 = DailyUniverse(UniverseParams(top_n=40))
    selected: set[str] = set()
    day = parse_utc("2020-10-01")
    while day <= parse_utc("2020-12-31"):
        sel = top30.select(day, DailyVolumeAtClose(hists, day + MS_PER_HOUR - 1))
        assert len(sel.symbols) == 30 and sel.candidates >= 37, day
        selected |= set(sel.symbols)
        day += MS_PER_DAY
    assert selected <= set(union)
    for month in ("2020-10", "2020-11", "2020-12", "2021-01"):
        first = month_bounds_ms(month)[0]
        mine = top40.select(first, DailyVolumeAtClose(hists, first + MS_PER_HOUR - 1))
        screen = [e["symbol"] for e in doc["months_causal"][month]]
        assert set(top30.select(first, DailyVolumeAtClose(hists, first + MS_PER_HOUR - 1)).symbols) <= set(screen)
        assert list(mine.symbols) == screen, month
        assert Decimal(0) < mine.measures[mine.symbols[0]]
