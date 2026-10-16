"""Silver quality flags on the committed sample ZIPs (plan task E-09, F.4): rows retained, flags set."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.core.time import FundingSchedule
from cts.data.binance_vision import Dataset, read_zip_csv
from cts.data.bronze import funding_to_bronze, klines_to_bronze
from cts.data.silver import (
    SILVER_FUNDING_SCHEMA,
    SILVER_KLINE_SCHEMA,
    SilverError,
    build_silver_funding,
    build_silver_klines,
    quality_report_funding,
    quality_report_klines,
    silver_month_path,
    write_silver_by_month,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
HOUR = 3_600_000


def _bronze(name: str, dataset: Dataset = Dataset.KLINES) -> pl.DataFrame:
    return klines_to_bronze(
        read_zip_csv(FIXTURES / name), symbol="BTCUSDT", dataset=dataset, interval="1h", ingested_utc="t"
    )


def _synthetic(rows: list[tuple[int, str, str, str, str, str]], interval_ms: int = HOUR) -> pl.DataFrame:
    """Rows of ``(open_time_ms, open, high, low, close, volume)`` into a bronze-shaped frame."""
    base = _bronze("BTCUSDT-1h-2020-02.zip").head(0)
    data = {
        "open_time_ms": [r[0] for r in rows],
        "close_time_ms": [r[0] + interval_ms - 1 for r in rows],
        "symbol": ["BTCUSDT"] * len(rows),
        "exchange": ["binance"] * len(rows),
        "market_type": ["futures_um"] * len(rows),
        "dataset": ["klines"] * len(rows),
        "interval": ["1h"] * len(rows),
        "open": [Decimal(r[1]) for r in rows],
        "high": [Decimal(r[2]) for r in rows],
        "low": [Decimal(r[3]) for r in rows],
        "close": [Decimal(r[4]) for r in rows],
        "volume": [Decimal(r[5]) for r in rows],
        "quote_volume": [Decimal("1") for _ in rows],
        "num_trades": [1] * len(rows),
        "taker_buy_base_volume": [Decimal("0") for _ in rows],
        "taker_buy_quote_volume": [Decimal("0") for _ in rows],
        "ignore": ["0"] * len(rows),
        "source_file": ["synthetic.zip"] * len(rows),
        "source_time_unit": ["ms"] * len(rows),
        "ingested_utc": ["t"] * len(rows),
    }
    return pl.DataFrame(data, schema=base.schema)


class TestKlines:
    def test_clean_month_is_all_ok(self) -> None:
        s = build_silver_klines(_bronze("BTCUSDT-1h-2020-02.zip"), interval="1h")
        assert s.schema == SILVER_KLINE_SCHEMA and s.height == 30
        assert s["quality_flag"].unique().to_list() == ["ok"]
        assert s["quality_flags"].unique().to_list() == [""]
        assert s["missing_bars_before"].sum() == 0
        assert s["open_time_ms"].is_sorted() and s["open_time_ms"].n_unique() == 30
        assert s["num_trades"].dtype == pl.Int32

    def test_injected_anomalies_are_flagged_and_rows_retained(self) -> None:
        s = build_silver_klines(_bronze("BTCUSDT-1h-2025-03.zip"), interval="1h")
        assert s.height == 743, "rows are never dropped (744 real rows − 2 removed + 1 duplicate)"
        dup = s.filter(pl.col("open_time_ms") == 1_740_805_200_000)
        assert dup.height == 2
        kept = dup.filter(pl.col("quality_flag") != "duplicate")
        assert kept.height == 1 and kept["num_trades"][0] == 124247, "the copy with more trades is kept"
        assert dup.filter(pl.col("quality_flag") == "duplicate")["num_trades"][0] == 100
        row = {r["open_time_ms"]: r for r in s.filter(pl.col("quality_flag") != "duplicate").iter_rows(named=True)}
        assert row[1_740_830_400_000]["quality_flag"] == "gap_before"
        assert row[1_740_830_400_000]["missing_bars_before"] == 2
        assert 1_740_823_200_000 not in row and 1_740_826_800_000 not in row, "gaps are never filled"
        assert row[1_740_841_200_000]["quality_flag"] == "zero_volume"
        assert row[1_740_859_200_000]["quality_flag"] == "flash_wick"
        assert row[1_740_877_200_000]["quality_flag"] == "invalid_ohlc"
        ok = [r for r in row.values() if r["quality_flag"] == "ok"]
        assert len(ok) == 742 - 4
        assert row[1_740_927_600_000]["quality_flag"] == "ok", "a 1.4 % real wick is below the 3 % threshold"

    def test_quality_report(self) -> None:
        s = build_silver_klines(_bronze("BTCUSDT-1h-2025-03.zip"), interval="1h")
        (month,) = quality_report_klines(s, interval="1h")
        assert month["month"] == "2025-03" and month["rows"] == 743 and month["bars"] == 742
        assert month["expected_bars"] == 31 * 24 and month["missing_bars_inside_month"] == 2
        assert month["flags"] == {"invalid_ohlc": 1, "duplicate": 1, "gap_before": 1, "flash_wick": 1, "zero_volume": 1}
        assert month["flagged_bars"] == 4 and month["flagged_share"] == pytest.approx(4 / 742, abs=1e-6)
        assert quality_report_klines(s.head(0), interval="1h") == []

    def test_flag_precedence_keeps_every_flag(self) -> None:
        rows = [
            (0, "100", "106", "99", "105", "1"),
            (HOUR, "100", "106", "99", "105", "1"),
            (HOUR, "100", "80", "99", "105", "1"),  # duplicate AND invalid (high < low)
        ]
        s = build_silver_klines(_synthetic(rows), interval="1h")
        bad = s.filter(pl.col("quality_flags").str.contains("duplicate"))
        assert bad.height == 1
        assert bad["quality_flag"][0] == "invalid_ohlc" and bad["quality_flags"][0] == "invalid_ohlc|duplicate"

    def test_flash_wick_threshold_is_three_percent_of_close(self) -> None:
        rows = [
            (0, "100", "103.00", "99", "100", "1"),  # upper wick exactly 3 % -> not flagged
            (HOUR, "100", "103.01", "99", "100", "1"),  # just above -> flagged
            (2 * HOUR, "100", "101", "96.99", "100", "1"),  # lower wick 3.01 % -> flagged
        ]
        s = build_silver_klines(_synthetic(rows), interval="1h")
        assert s["quality_flag"].to_list() == ["ok", "flash_wick", "flash_wick"]

    def test_invalid_rules(self) -> None:
        rows = [
            (0, "100", "106", "99", "105", "1"),
            (HOUR, "100", "106", "99", "107", "1"),  # close above high
            (2 * HOUR, "98", "106", "99", "105", "1"),  # open below low
            (3 * HOUR, "100", "106", "0", "105", "1"),  # non-positive price
            (4 * HOUR, "100", "106", "99", "105", "-1"),  # negative volume
        ]
        s = build_silver_klines(_synthetic(rows), interval="1h")
        assert s["quality_flag"].to_list() == ["ok", "invalid_ohlc", "invalid_ohlc", "invalid_ohlc", "invalid_ohlc"]

    def test_mark_price_klines_are_not_flagged_for_zero_volume(self) -> None:
        bronze = _bronze("BTCUSDT-1h-2020-02.zip", Dataset.MARK_PRICE_KLINES).with_columns(
            pl.lit(Decimal("0")).cast(pl.Decimal(28, 8)).alias("volume")
        )
        as_mark = build_silver_klines(bronze, interval="1h", flag_zero_volume=False)
        assert as_mark["quality_flag"].unique().to_list() == ["ok"]
        as_klines = build_silver_klines(bronze, interval="1h", flag_zero_volume=True)
        assert as_klines["quality_flag"].unique().to_list() == ["zero_volume"]

    def test_structural_defects_raise(self) -> None:
        good = _synthetic([(0, "100", "106", "99", "105", "1"), (HOUR, "100", "106", "99", "105", "1")])
        with pytest.raises(SilverError, match="aligned"):
            build_silver_klines(good.with_columns(pl.col("open_time_ms") + 1), interval="1h")
        with pytest.raises(SilverError, match="close_time"):
            build_silver_klines(good.with_columns(pl.col("close_time_ms") + 1), interval="1h")
        with pytest.raises(SilverError, match="interval"):
            build_silver_klines(good, interval="4h")
        assert build_silver_klines(good.head(0), interval="1h").is_empty()

    def test_gap_across_month_boundary_is_detected(self) -> None:
        feb = _bronze("BTCUSDT-1h-2020-02.zip")
        march_open = 1_583_020_800_000  # 2020-03-01 00:00 UTC
        march = _synthetic(
            [
                (march_open, "8600", "8700", "8500", "8650", "10"),
                (march_open + HOUR, "8650", "8700", "8600", "8620", "10"),
            ]
        )
        s = build_silver_klines(pl.concat([march, feb]), interval="1h")  # file order does not matter
        assert s["open_time_ms"].is_sorted()
        first_march = s.filter(pl.col("open_time_ms") == march_open).row(0, named=True)
        last_feb_open = 1_580_619_600_000
        assert first_march["quality_flag"] == "gap_before"
        assert first_march["missing_bars_before"] == (march_open - last_feb_open) // HOUR - 1
        assert s.filter(pl.col("open_time_ms") == march_open + HOUR)["quality_flag"][0] == "ok"

    def test_write_by_month(self, tmp_path: Path) -> None:
        feb = _bronze("BTCUSDT-1h-2020-02.zip")
        march = _synthetic([(1_583_020_800_000, "8600", "8700", "8500", "8650", "10")])
        s = build_silver_klines(pl.concat([feb, march]), interval="1h")
        written = write_silver_by_month(s, tmp_path, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h")
        assert sorted(written) == ["2020-02", "2020-03"]
        assert written["2020-02"] == silver_month_path(tmp_path, "BTCUSDT", Dataset.KLINES, "1h", "2020-02")
        assert pl.read_parquet(written["2020-02"]).height == 30 and pl.read_parquet(written["2020-03"]).height == 1
        assert pl.read_parquet(written["2020-02"]).schema == SILVER_KLINE_SCHEMA
        assert write_silver_by_month(s.head(0), tmp_path, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h") == {}


class TestFunding:
    def test_flags_jitter_and_schedule(self) -> None:
        s = build_silver_funding(
            funding_to_bronze(
                read_zip_csv(FIXTURES / "BTCUSDT-fundingRate-2026-09.zip"), symbol="BTCUSDT", ingested_utc="t"
            )
        )
        assert s.schema == SILVER_FUNDING_SCHEMA and s.height == 14
        first = s.row(0, named=True)
        assert first["funding_time_ms"] == 1_788_220_800_005 and first["nominal_funding_time_ms"] == 1_788_220_800_000
        assert first["jitter_ms"] == 5 and first["quality_flag"] == "ok"
        dups = s.filter(pl.col("funding_time_ms") == 1_788_278_400_000)
        assert dups.height == 2
        assert dups["quality_flag"].to_list() == ["ok", "duplicate"]
        assert dups.filter(pl.col("quality_flag") == "ok")["funding_rate"][0] == Decimal("0.00003844"), (
            "first occurrence kept"
        )
        anomalies = s.filter(pl.col("quality_flags").str.contains("interval_anomaly"))
        assert anomalies["funding_time_ms"].to_list() == [1_788_494_400_000, 1_788_508_800_000]
        assert anomalies["interval_from_prev_ms"].to_list() == [4 * 3_600_000, 4 * 3_600_000]
        kept = s.filter(~pl.col("quality_flags").str.contains("duplicate"))
        schedule = FundingSchedule(tuple(kept["funding_time_ms"].to_list()))
        assert len(schedule) == 13 and 14_400_000 in schedule.intervals_ms()
        (month,) = quality_report_funding(s)
        assert month["month"] == "2026-09" and month["rows"] == 14 and month["settlements"] == 13
        assert month["declared_interval_hours"] == [8] and month["max_abs_jitter_ms"] == 9
        assert month["observed_interval_ms_min"] == 14_400_000 and month["observed_interval_ms_max"] == 28_800_000
        assert month["flags"] == {"invalid_rate": 0, "duplicate": 1, "interval_anomaly": 2}

    def test_empty(self) -> None:
        empty = funding_to_bronze(
            read_zip_csv(FIXTURES / "BTCUSDT-fundingRate-2026-09.zip"), symbol="BTCUSDT", ingested_utc="t"
        ).head(0)
        assert build_silver_funding(empty).is_empty() and quality_report_funding(build_silver_funding(empty)) == []
