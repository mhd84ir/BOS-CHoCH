"""``MarketDataSet`` loading through the silver store: clipping, placeholder tails, hashes, quality, the lock (E-43)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet, clip_placeholder_tail, load_market_data_set
from cts.backtest.harness import HarnessError, data_manifest_hash, data_set_manifest_hash, load_market_data
from cts.backtest.splits import LockedTestSplitError, Splits
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.data.binance_vision import Dataset, Manifest
from cts.data.loader import SilverStore
from cts.data.symbol_registry import UnknownSymbolError
from tests.portfolio_helpers import (
    placeholder_bars,
    settlements_every,
    three_symbol_set,
    walk,
    write_bars,
    write_funding,
    write_registry,
)
from tests.synthetic import START_MS


@pytest.fixture
def store(tmp_path: Path) -> SilverStore:
    """AAAUSDT 300 bars from the origin (8 h funding); BBBUSDT lists at bar 48 (4 h funding) with a 6-bar gap;
    CCCUSDT trades bars 0–199 then 40 placeholder bars (ended at the registry: the end of bar 239)."""
    data_dir = tmp_path / "data"
    aaa = walk("AAAUSDT", 300, seed=1)
    bbb_full = walk("BBBUSDT", 252, seed=2, start_index=48)
    bbb = [b for i, b in enumerate(bbb_full) if not (100 <= i < 106)]
    ccc = walk("CCCUSDT", 200, seed=3)
    tail = placeholder_bars("CCCUSDT", ccc[-1], 40)
    for bars in (aaa, bbb, ccc + tail):
        write_bars(data_dir, bars)
        write_bars(data_dir, bars, dataset=Dataset.MARK_PRICE_KLINES)
    write_funding(data_dir, "AAAUSDT", settlements_every(aaa, 8), 8)
    write_funding(data_dir, "BBBUSDT", settlements_every(bbb_full, 4), 4)
    write_funding(data_dir, "CCCUSDT", settlements_every(ccc, 8), 8)
    registry = write_registry(
        tmp_path / "registry.csv",
        {
            "AAAUSDT": (START_MS, None),
            "BBBUSDT": (bbb[0].open_time_ms, None),
            "CCCUSDT": (START_MS, tail[-1].close_time_ms),
            "NODATAUSDT": (START_MS, None),
        },
    )
    return SilverStore(data_dir, registry=registry, splits=Splits.load())


def test_set_is_clipped_per_symbol_and_summarised(store: SilverStore) -> None:
    start = START_MS + 24 * MS_PER_HOUR
    end = START_MS + 300 * MS_PER_HOUR - 1
    ds = load_market_data_set(store, ["CCCUSDT", "AAAUSDT", "BBBUSDT"], "1h", start, end, warmup_bars=24)
    assert ds.symbols == ("AAAUSDT", "BBBUSDT", "CCCUSDT") == ds.symbols_with_bars
    assert len(ds.data["AAAUSDT"].bars) == 300 and ds.data["AAAUSDT"].bars[0].open_time_ms == START_MS
    bbb = ds.quality["BBBUSDT"]
    assert ds.data["BBBUSDT"].bars[0].open_time_ms == START_MS + 48 * MS_PER_HOUR
    assert bbb.starts_after_window_start and bbb.missing_bars_inside == 6 and bbb.longest_gap_bars == 6
    assert bbb.funding_interval_hours == (4,) and ds.quality["AAAUSDT"].funding_interval_hours == (8,)
    assert bbb.flags.get("gap_before") == 1 and bbb.bars == 252 - 6 and bbb.request_start_ms == bbb.listed_from_ms
    ccc = ds.quality["CCCUSDT"]
    assert ccc.placeholder_bars_dropped == 40 and ccc.bars == 200 and ds.ends_early("CCCUSDT")
    assert ccc.last_bar_close_ms == ds.data["CCCUSDT"].bars[-1].close_time_ms == START_MS + 200 * MS_PER_HOUR - 1
    assert ccc.last_settlement_ms is not None and ccc.last_settlement_ms < ccc.last_bar_close_ms
    assert ccc.request_end_ms == store.registry.get("CCCUSDT").delisted_after_ms
    assert not ds.ends_early("AAAUSDT") and ds.last_close_ms == end
    assert ds.closes[0] == START_MS + MS_PER_HOUR - 1 and len(ds.closes) == 300
    assert ds.first_window_close_ms == start + MS_PER_HOUR - 1
    report = ds.quality_report()
    assert report["symbols_ending_early"] == ["CCCUSDT"] and report["symbols_without_bars"] == []
    assert report["per_symbol"]["CCCUSDT"]["months_missing"]["fundingRate"] == []


def test_hashes_match_the_single_symbol_harness(store: SilverStore) -> None:
    start = START_MS + 24 * MS_PER_HOUR
    end = START_MS + 300 * MS_PER_HOUR - 1
    ds = load_market_data_set(store, ["AAAUSDT", "BBBUSDT"], "1h", start, end, warmup_bars=24)
    single = load_market_data(store, "AAAUSDT", "1h", start, end, 24)
    assert ds.per_symbol_manifest_hash["AAAUSDT"] == single.data_manifest_hash == ds.data["AAAUSDT"].data_manifest_hash
    expected_set, expected_per = data_set_manifest_hash(store, ["AAAUSDT", "BBBUSDT"], "1h", START_MS, end)
    assert ds.data_set_manifest_hash == expected_set and dict(ds.per_symbol_manifest_hash) == expected_per
    assert ds.data_set_manifest_hash == Manifest.data_set_manifest_hash(ds.per_symbol_manifest_hash)
    assert ds.per_symbol_manifest_hash["BBBUSDT"] == data_manifest_hash(store, "BBBUSDT", "1h", START_MS, end)
    assert len(ds.data_set_manifest_hash) == 64 and ds.universe_source.endswith("registry.csv")


def test_symbol_without_bars_stays_in_the_set_and_unknown_symbols_raise(store: SilverStore) -> None:
    start = START_MS + 24 * MS_PER_HOUR
    end = START_MS + 300 * MS_PER_HOUR - 1
    ds = load_market_data_set(store, ["AAAUSDT", "NODATAUSDT"], "1h", start, end, warmup_bars=0)
    assert ds.symbols == ("AAAUSDT", "NODATAUSDT") and ds.symbols_with_bars == ("AAAUSDT",)
    q = ds.quality["NODATAUSDT"]
    assert q.bars == 0 and q.note == "no bars in the listed window" and "NODATAUSDT" in ds.per_symbol_manifest_hash
    assert q.months_missing["klines"] == ("2024-01",)
    assert ds.quality_report()["symbols_without_bars"] == ["NODATAUSDT"]
    # a window entirely before a symbol's listing: summarised, not loaded
    late = load_market_data_set(store, ["BBBUSDT"], "1h", START_MS, START_MS + 10 * MS_PER_HOUR - 1, warmup_bars=0)
    assert late.data == {} and late.quality["BBBUSDT"].note == "listed window outside the run window"
    with pytest.raises(UnknownSymbolError):
        load_market_data_set(store, ["AAAUSDT", "ZZZUSDT"], "1h", start, end, warmup_bars=0)
    with pytest.raises(HarnessError):
        load_market_data_set(store, [], "1h", start, end, warmup_bars=0)


def test_only_placeholders_in_window_means_no_market(store: SilverStore) -> None:
    start = START_MS + 210 * MS_PER_HOUR
    ds = load_market_data_set(store, ["CCCUSDT"], "1h", start, START_MS + 230 * MS_PER_HOUR - 1, warmup_bars=0)
    assert ds.data == {} and ds.quality["CCCUSDT"].note == "only placeholder bars in the listed window"
    assert ds.quality["CCCUSDT"].placeholder_bars_dropped == 20
    kept, dropped = clip_placeholder_tail(placeholder_bars("CCCUSDT", walk("CCCUSDT", 1, seed=1)[0], 3))
    assert kept == () and dropped == 3


def test_test_split_lock_applies_to_every_symbol_of_a_set(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    june = parse_utc("2025-06-01")
    aaa = walk("AAAUSDT", 48, seed=4)
    write_bars(data_dir, aaa)
    bbb = walk("BBBUSDT", 48, seed=5)
    shifted = [b for b in walk("BBBUSDT", 48, seed=5, start_index=(june - START_MS) // MS_PER_HOUR)]
    write_bars(data_dir, bbb)
    write_bars(data_dir, shifted)
    registry = write_registry(tmp_path / "r.csv", {"AAAUSDT": (START_MS, None), "BBBUSDT": (START_MS, None)})
    locked = SilverStore(data_dir, registry=registry, splits=Splits.load())
    with pytest.raises(LockedTestSplitError):
        load_market_data_set(locked, ["AAAUSDT", "BBBUSDT"], "1h", june, june + 10 * MS_PER_HOUR - 1, warmup_bars=0)
    with pytest.raises(LockedTestSplitError):  # a window that merely touches the split is refused too
        load_market_data_set(locked, ["AAAUSDT"], "1h", june - 5 * MS_PER_HOUR, june + 1, warmup_bars=0)
    fine = load_market_data_set(locked, ["AAAUSDT", "BBBUSDT"], "1h", START_MS, START_MS + 48 * MS_PER_HOUR - 1, 0)
    assert fine.symbols_with_bars == ("AAAUSDT", "BBBUSDT")
    # every symbol delisted long before the split: nothing of the split could be read, the window is refused anyway
    ended = write_registry(tmp_path / "e.csv", {"AAAUSDT": (START_MS, START_MS + 48 * MS_PER_HOUR)})
    with pytest.raises(LockedTestSplitError):
        load_market_data_set(
            SilverStore(data_dir, registry=ended, splits=Splits.load()), ["AAAUSDT"], "1h", june, june + 1, 0
        )


def test_in_memory_set_validation_and_iteration() -> None:
    ds, bars = three_symbol_set(n=120, gap_at=(60, 64))
    closes = list(ds.iter_closes())
    assert [t for t, _ in closes] == list(ds.closes) and len(closes) == 120
    assert list(closes[0][1]) == ["AAAUSDT", "CCCUSDT"], "BBBUSDT lists at bar 40"
    assert list(closes[50][1]) == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
    assert "BBBUSDT" not in closes[61][1] and "BBBUSDT" in closes[64][1], "the gap is skipped"
    assert all(b.close_time_ms == t for t, at in closes for b in at.values())
    assert ds.ends_early("CCCUSDT") is False, "CCC's 160 bars outlast a 120-bar set"
    with pytest.raises(HarnessError, match="sorted"):
        MarketDataSet(
            symbols=("B", "A"),
            interval="1h",
            start_ms=0,
            end_ms=1,
            warmup_bars=0,
            data={},
            quality={},
            data_set_manifest_hash="",
            per_symbol_manifest_hash={},
        )
    with pytest.raises(HarnessError, match="quality"):
        MarketDataSet(
            symbols=("A",),
            interval="1h",
            start_ms=0,
            end_ms=1,
            warmup_bars=0,
            data={},
            quality={},
            data_set_manifest_hash="",
            per_symbol_manifest_hash={"A": ""},
        )
