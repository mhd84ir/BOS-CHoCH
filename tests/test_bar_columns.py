"""The columnar bar store of task E-49 (``cts.backtest.columns``): the bars it builds are the loader's bars.

Field by field, ``Decimal.as_tuple()`` included (the exponent decides ``format(value, "f")`` and the exponent of
every product, so the result files depend on it), against ``frame_to_bars`` on the synthetic silver store and on the
committed Vision fixtures with their planted anomalies; the ``MarketData`` lookups and the quality summary agree
between the object backing (fixtures) and the columnar backing (the store); the whole-frame validation raises the
``Bar`` constructor's error for an unflagged inconsistent row.
"""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.backtest.columns import BarColumns, ColumnError, DecimalColumn, MarkBars
from cts.backtest.dataset import clip_placeholder_tail, load_market_data_set, summarize_symbol
from cts.backtest.harness import MarketData, load_market_data
from cts.backtest.splits import Splits
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.loader import SilverStore, frame_to_bars
from cts.data.symbol_registry import SymbolRegistry
from tests.portfolio_helpers import (
    market_of,
    placeholder_bars,
    settlements_every,
    walk,
    write_bars,
    write_funding,
    write_registry,
)
from tests.synthetic import START_MS
from tests.test_harness import _offline_store

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
REAL_DATA_DIR = Path(os.environ.get("CTS_DATA_DIR", str(DATA_DIR)))


def same_bar(a: Bar, b: Bar) -> bool:
    """Equality plus the exponent of every Decimal field."""
    if a != b:
        return False
    return all(
        getattr(a, f).as_tuple() == getattr(b, f).as_tuple()
        for f in ("open", "high", "low", "close", "volume", "quote_volume")
    )


@pytest.fixture
def store(tmp_path: Path) -> SilverStore:
    """AAAUSDT 300 bars with a zero-volume bar; CCCUSDT 200 traded bars then 40 placeholders (ended)."""
    data_dir = tmp_path / "data"
    aaa = walk("AAAUSDT", 300, seed=1)
    dead = aaa[150]
    aaa[150] = Bar(
        dead.open_time_ms,
        dead.close_time_ms,
        dead.symbol,
        dead.open,
        dead.high,
        dead.low,
        dead.close,
        Decimal(0),
        Decimal(0),
        0,
        "zero_volume",
    )
    ccc = walk("CCCUSDT", 200, seed=3, start_price=5.0)
    tail = placeholder_bars("CCCUSDT", ccc[-1], 40)
    for bars in (aaa, ccc + tail):
        write_bars(data_dir, bars)
        write_bars(data_dir, bars, dataset=Dataset.MARK_PRICE_KLINES)
    write_funding(data_dir, "AAAUSDT", settlements_every(aaa, 8), 8)
    write_funding(data_dir, "CCCUSDT", settlements_every(ccc, 8), 8)
    registry = write_registry(
        tmp_path / "registry.csv", {"AAAUSDT": (START_MS, None), "CCCUSDT": (START_MS, tail[-1].close_time_ms)}
    )
    return SilverStore(data_dir, registry=registry, splits=Splits.load())


class TestRoundTrip:
    def test_columns_rebuild_the_loaders_bars_exactly(self, store: SilverStore) -> None:
        end = START_MS + 300 * MS_PER_HOUR - 1
        for symbol in ("AAAUSDT", "CCCUSDT"):
            delisted = store.registry.get(symbol).delisted_after_ms
            symbol_end = end if delisted is None else min(end, delisted)
            for dataset in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
                frame = store.klines(symbol, "1h", START_MS, symbol_end, dataset=dataset)
                columns = BarColumns.from_frame(frame, symbol)
                reference = list(frame_to_bars(frame))
                assert columns.is_columnar and len(columns) == len(reference) == frame.height
                assert all(same_bar(a, b) for a, b in zip(columns, reference, strict=True))
                assert same_bar(columns[-1], reference[-1]) and same_bar(columns[0], reference[0])
                assert columns == reference and columns[10:20] == reference[10:20]
                assert columns.flag_counts() == {
                    f: sum(1 for b in reference if b.quality_flag == f) for f in {b.quality_flag for b in reference}
                }
        aaa = BarColumns.from_frame(store.klines("AAAUSDT", "1h", START_MS, end))
        assert aaa.flag_counts().get("zero_volume") == 1 and aaa[150].volume == 0
        assert aaa[150].volume.as_tuple() == Decimal("0E-8").as_tuple(), "the silver scale is kept on zero too"
        assert aaa.nbytes() / len(aaa) < 70, "about 60 bytes per bar"

    def test_lookups_and_slices(self, store: SilverStore) -> None:
        end = START_MS + 300 * MS_PER_HOUR - 1
        columns = BarColumns.from_frame(store.klines("AAAUSDT", "1h", START_MS, end))
        bars = list(columns)
        assert (
            columns.index_of_open(bars[17].open_time_ms) == 17
            and columns.index_of_open(bars[17].open_time_ms + 1) == -1
        )
        assert columns.index_closed_at_or_before(bars[17].close_time_ms) == 17
        assert columns.index_closed_at_or_before(bars[17].close_time_ms - 1) == 16
        assert columns.index_closed_at_or_before(START_MS) == -1
        assert columns.count_open_before(bars[5].open_time_ms) == 5 and columns.count_open_before(START_MS) == 0
        assert columns.first_open_time_ms == START_MS and columns.last_close_time_ms == bars[-1].close_time_ms
        assert columns.close_times().tolist() == [b.close_time_ms for b in bars]
        part = columns[100:110]
        assert isinstance(part, BarColumns) and len(part) == 10 and part[0] == bars[100] and part[-1] == bars[109]
        assert part.first_open_time_ms == bars[100].open_time_ms and part.last_close_time_ms == bars[109].close_time_ms
        assert len(columns[290:400]) == 10 and len(columns[5:5]) == 0
        with pytest.raises(IndexError):
            columns[300]
        with pytest.raises(ColumnError):
            columns[::2]
        marks = MarkBars(columns)
        assert len(marks) == 300 and bars[7].open_time_ms in marks and bars[7].open_time_ms + 1 not in marks
        assert marks[bars[7].open_time_ms] == bars[7] and marks.get(123) is None
        assert list(marks)[:3] == [b.open_time_ms for b in bars[:3]] and dict(marks) == {
            b.open_time_ms: b for b in bars
        }

    def test_object_backing_keeps_the_given_bars(self) -> None:
        bars = walk("AAAUSDT", 50, seed=9)
        columns = BarColumns.from_bars(bars)
        assert not columns.is_columnar and len(columns) == 50
        assert columns[3] is bars[3] and columns[-1] is bars[-1] and list(columns) == bars
        assert columns.index_of_open(bars[4].open_time_ms) == 4 and columns.last_positive_volume_index() == 49
        assert columns.flag_counts() == {"ok": 50} and columns[10:12] == tuple(bars[10:12])
        assert BarColumns.from_bars(columns) is columns
        with pytest.raises(ColumnError):
            BarColumns.from_bars([])
        with pytest.raises(ColumnError, match="mixed symbols"):
            BarColumns.from_bars(bars[:2] + walk("BBBUSDT", 1, seed=1, start_index=5))
        with pytest.raises(ColumnError, match="strictly increasing"):
            BarColumns.from_bars([bars[1], bars[0]])

    def test_decimal_column_round_trip(self) -> None:
        series = pl.Series(
            "x", [Decimal("1.50000000"), Decimal("0E-8"), Decimal("-2.25000000")], dtype=pl.Decimal(18, 8)
        )
        column = DecimalColumn.from_series(series)
        assert [column[i] for i in range(3)] == series.to_list()
        assert [column[i].as_tuple() for i in range(3)] == [v.as_tuple() for v in series.to_list()]
        assert column.positive().tolist() == [True, False, False]
        assert column.non_negative().tolist() == [True, True, False] and column.coeff is not None
        with pytest.raises(ColumnError):
            DecimalColumn.from_series(pl.Series("y", [1, 2]))
        # a volume beyond int64 at scale 8 (9.2 × 10¹⁰ units): the Polars Decimals are kept, same interface
        huge = [Decimal("123456789012345.67890000"), Decimal("0E-8"), Decimal("1.00000000")]
        wide = DecimalColumn.from_series(pl.Series("v", huge, dtype=pl.Decimal(28, 8)))
        assert wide.coeff is None and [wide[i] for i in range(3)] == huge
        assert [wide[i].as_tuple() for i in range(3)] == [v.as_tuple() for v in huge]
        assert (
            wide.positive().tolist() == [True, False, True]
            and len(wide.slice(1, 3)) == 2
            and wide.slice(1, 3)[1] == huge[2]
        )


class TestValidation:
    def test_an_unflagged_inconsistent_row_raises_the_bar_error_at_load(self, store: SilverStore) -> None:
        end = START_MS + 300 * MS_PER_HOUR - 1
        frame = store.klines("AAAUSDT", "1h", START_MS, end)
        broken = frame.with_columns(
            pl.when(pl.int_range(pl.len()) == 42).then(pl.col("low") * 2).otherwise(pl.col("low")).alias("low")
        )
        with pytest.raises(ValueError, match="invalid_ohlc"):
            BarColumns.from_frame(broken)
        with pytest.raises(ValueError, match="invalid_ohlc"):
            list(frame_to_bars(broken))  # the row-wise loader raised the same way
        flagged = broken.with_columns(
            pl.when(pl.int_range(pl.len()) == 42)
            .then(pl.lit("invalid_ohlc"))
            .otherwise(pl.col("quality_flag"))
            .alias("quality_flag")
        )
        columns = BarColumns.from_frame(flagged)
        assert columns[42].quality_flag == "invalid_ohlc" and columns.flag_counts()["invalid_ohlc"] == 1
        with pytest.raises(ValueError, match="quality_flag"):
            BarColumns.from_frame(frame.with_columns(pl.lit("weird").alias("quality_flag")))
        with pytest.raises(ColumnError, match="loaded as"):
            BarColumns.from_frame(frame.with_columns(pl.lit("BBBUSDT").alias("symbol")), "AAAUSDT")
        with pytest.raises(ColumnError, match="one non-empty symbol"):
            BarColumns.from_frame(pl.concat([frame, frame.with_columns(pl.lit("BBBUSDT").alias("symbol"))]))

    def test_the_committed_vision_fixtures_with_planted_anomalies(self, tmp_path: Path) -> None:
        """March 2025 of BTCUSDT from the committed ZIPs: every flag the silver layer knows, ``invalid_ohlc`` kept."""
        data_dir = _offline_store(tmp_path)
        march_start, march_end = parse_utc("2025-03-01"), parse_utc("2025-03-31T23:59:59.999Z")
        store = SilverStore(data_dir)
        for dataset in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
            frame = store.klines("BTCUSDT", "1h", march_start, march_end, dataset=dataset)
            columns = BarColumns.from_frame(frame, "BTCUSDT")
            reference = list(frame_to_bars(frame))
            assert all(same_bar(a, b) for a, b in zip(columns, reference, strict=True))
        data = load_market_data(store, "BTCUSDT", "1h", march_start, march_end, 0)
        assert data.columns.is_columnar and data.marks is not None and data.marks.is_columnar
        assert data.columns.flag_counts().keys() == {"ok", "gap_before", "zero_volume", "flash_wick", "invalid_ohlc"}
        assert len(data.bars) == 742 and len(data.mark_by_open) == 744


class TestMarketDataBackings:
    def test_lookups_agree_between_objects_and_columns(self, store: SilverStore) -> None:
        end = START_MS + 300 * MS_PER_HOUR - 1
        ds = load_market_data_set(store, ["AAAUSDT", "CCCUSDT"], "1h", START_MS + 24 * MS_PER_HOUR, end, 24)
        for symbol in ("AAAUSDT", "CCCUSDT"):
            columnar = ds.data[symbol]
            objects = MarketData(
                symbol=symbol,
                interval="1h",
                bars=tuple(columnar.bars),
                mark_by_open={t: b for t, b in columnar.mark_by_open.items()},
                funding=columnar.funding,
                funding_interval_hours=columnar.funding_interval_hours,
            )
            assert columnar.columns.is_columnar and not objects.columns.is_columnar
            assert list(objects.bars) == list(columnar.bars) and objects.settlement_times == columnar.settlement_times
            for bar in list(columnar.bars)[::7]:
                assert objects.mark_for(bar) == columnar.mark_for(bar)
                for ts in (bar.open_time_ms + 5, bar.close_time_ms, bar.close_time_ms + MS_PER_HOUR + 1):
                    assert objects.mark_known_at(ts) == columnar.mark_known_at(ts)
                    assert objects.last_funding_at(ts) == columnar.last_funding_at(ts)
                assert objects.settlements_in(bar.open_time_ms, bar.close_time_ms) == columnar.settlements_in(
                    bar.open_time_ms, bar.close_time_ms
                )
            quality = ds.quality[symbol]
            summary = summarize_symbol(
                symbol,
                "1h",
                objects.bars,
                objects.mark_by_open,
                objects.funding,
                start_ms=ds.start_ms,
                listed_from_ms=quality.listed_from_ms,
                delisted_after_ms=quality.delisted_after_ms,
                request_start_ms=quality.request_start_ms,
                request_end_ms=quality.request_end_ms,
                placeholder_bars_dropped=quality.placeholder_bars_dropped,
                months_missing=quality.months_missing,
                data_manifest_hash=quality.data_manifest_hash,
            )
            assert summary == quality
        assert ds.quality["CCCUSDT"].placeholder_bars_dropped == 40 and ds.quality["AAAUSDT"].flags["zero_volume"] == 1
        assert ds.quality["AAAUSDT"].bars_without_mark == 0 and ds.quality["CCCUSDT"].bars == 200

    def test_clip_placeholder_tail_on_both_backings(self) -> None:
        ccc = walk("CCCUSDT", 20, seed=3, start_price=5.0)
        tail = placeholder_bars("CCCUSDT", ccc[-1], 4)
        kept, dropped = clip_placeholder_tail(ccc + tail)
        assert isinstance(kept, tuple) and kept == tuple(ccc) and dropped == 4
        columns = BarColumns.from_bars(ccc + tail)
        kept_columns, dropped_columns = clip_placeholder_tail(columns)
        assert isinstance(kept_columns, BarColumns) and len(kept_columns) == 20 and dropped_columns == 4
        assert list(kept_columns) == ccc
        assert clip_placeholder_tail(tuple(tail)) == ((), 4)

    def test_a_market_without_marks_and_a_gap_in_marks(self) -> None:
        bars = walk("AAAUSDT", 10, seed=2)
        none = market_of(bars, mark=False)
        assert none.marks is None and none.mark_by_open == {} and none.mark_for(bars[3]) is None
        assert none.mark_known_at(bars[3].close_time_ms) is None
        gappy = MarketData("AAAUSDT", "1h", tuple(bars), {b.open_time_ms: b for b in (bars[0], bars[3], bars[4])}, ())
        assert gappy.mark_known_at(bars[3].open_time_ms + 5) is None, "a mark older than one interval is missing"
        assert gappy.mark_known_at(bars[4].open_time_ms + 5) is bars[3] and gappy.mark_for(bars[1]) is None
        assert len(gappy.mark_by_open) == 3 and bars[4].open_time_ms in gappy.mark_by_open
        with pytest.raises(ColumnError, match="filed under"):
            MarketData("AAAUSDT", "1h", tuple(bars), {bars[0].open_time_ms + 1: bars[0]}, ())


@pytest.mark.skipif(
    not (REAL_DATA_DIR / "silver").is_dir(), reason="data/silver is absent (set CTS_DATA_DIR or run the backfill)"
)
def test_real_btcusdt_train_month_round_trips() -> None:
    """One train-split month of real BTCUSDT: the columns rebuild every kline and mark bar of the loader exactly."""
    store = SilverStore(REAL_DATA_DIR, registry=SymbolRegistry.load(), splits=Splits.load())
    start, end = parse_utc("2021-03-01"), parse_utc("2021-03-31T23:59:59.999Z")
    for dataset in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
        frame = store.klines("BTCUSDT", "1h", start, end, dataset=dataset)
        if frame.height == 0:
            pytest.skip("BTCUSDT 2021-03 is not in the store")
        columns = BarColumns.from_frame(frame, "BTCUSDT")
        assert all(same_bar(a, b) for a, b in zip(columns, frame_to_bars(frame), strict=True))
