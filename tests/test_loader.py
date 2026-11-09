"""End-to-end offline backfill on the sample ZIPs, then the loader's ordering, uniqueness and gap rules (plan E-09).

Matrix rows: "Data integrity", "No interpolation of gaps" (``test_gap_not_filled``), "Timestamp conventions".
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest

import scripts.backfill as backfill
from cts.backtest.splits import LockedTestSplitError, declare_test_split_opening
from cts.core.time import bars_between
from cts.data.binance_vision import STATUS_MISSING, STATUS_OK, Dataset, LocalFetcher
from cts.data.loader import DataIntegrityError, SilverStore, frame_to_bars
from cts.data.silver import silver_month_path
from tests.decided_helpers import undecided_family

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
MARCH_START, MARCH_END = 1_740_787_200_000, 1_743_465_599_999  # 2025-03 UTC bounds
MONTHS = ["2020-02", "2025-03", "2026-09"]


@pytest.fixture(scope="module")
def backfilled(tmp_path_factory: pytest.TempPathFactory) -> tuple[SilverStore, dict[str, Any]]:
    root = tmp_path_factory.mktemp("backfill")
    report = backfill.run_backfill(
        symbol="BTCUSDT",
        months=MONTHS,
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=root / "data",
        state_dir=root / "state",
        today="2026-10-15",
        fetch=LocalFetcher(FIXTURES),
        report_path=root / "report.json",
        log=lambda _msg: None,
    )
    return SilverStore(root / "data"), report


class TestBackfillPipeline:
    def test_report_and_layout(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, report = backfilled
        by_name = {(d["dataset"], d["interval"]): d for d in report["datasets"]}
        klines = by_name[("klines", "1h")]
        assert klines["months_missing"] == ["2026-09"]
        assert sorted(klines["silver_paths"]) == ["2020-02", "2025-03"]
        assert klines["data_manifest_hash"] and len(klines["data_manifest_hash"]) == 64
        statuses = {f["file"]: f["status"] for f in klines["files"]}
        assert statuses["BTCUSDT-1h-2020-02.zip"] == STATUS_OK and statuses["BTCUSDT-1h-2026-09.zip"] == STATUS_MISSING
        assert [m["month"] for m in klines["months"]] == ["2020-02", "2025-03"]
        funding = by_name[("fundingRate", None)]
        assert funding["months_missing"] == ["2020-02"] and list(funding["silver_paths"]) == ["2025-03", "2026-09"]
        mark = by_name[("markPriceKlines", "1h")]
        assert mark["months_missing"] == ["2026-09"] and sorted(mark["silver_paths"]) == ["2020-02", "2025-03"]
        assert store.months("BTCUSDT", Dataset.KLINES, "1h") == ["2020-02", "2025-03"]
        assert store.months("BTCUSDT", Dataset.FUNDING_RATE, None) == ["2025-03", "2026-09"]
        assert silver_month_path(store.data_dir, "BTCUSDT", Dataset.KLINES, "1h", "2025-03").is_file()
        assert (
            store.data_dir
            / "bronze"
            / "binance"
            / "futures_um"
            / "BTCUSDT"
            / "klines"
            / "1h"
            / "2025-03"
            / "data.parquet"
        ).is_file()
        written = json.loads((store.data_dir.parent / "report.json").read_text())
        assert written["symbol"] == "BTCUSDT" and len(written["datasets"]) == 3

    def test_mark_dataset_exempt_from_zero_volume(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, _ = backfilled
        # 2020-02 has no mark fixture, so the fetcher serves the kline sample for markPriceKlines there (same rows,
        # different rule); 2025-03 has the real mark file, whose volume is zero in every row by construction
        klines = store.klines("BTCUSDT", "1h", MARCH_START, MARCH_END)
        mark = store.klines("BTCUSDT", "1h", MARCH_START, MARCH_END, dataset=Dataset.MARK_PRICE_KLINES)
        zero = pl.col("open_time_ms") == 1_740_841_200_000
        assert klines.filter(zero)["quality_flag"][0] == "zero_volume"
        assert mark.filter(zero)["quality_flag"][0] == "ok"
        flags = set(mark["quality_flag"].unique().to_list())
        assert mark.height == 744 and flags <= {"ok", "flash_wick", "gap_before"}  # gap_before: years after 2020-02
        assert mark["volume"].cast(pl.Float64).sum() == 0.0


class TestLoader:
    def test_bars_are_strictly_ordered_unique_and_without_duplicates(
        self, backfilled: tuple[SilverStore, dict[str, Any]]
    ) -> None:
        store, _ = backfilled
        bars = store.bars("BTCUSDT", "1h", MARCH_START, MARCH_END)
        assert len(bars) == 742
        opens = [b.open_time_ms for b in bars]
        assert opens == sorted(opens) and len(set(opens)) == len(opens)
        assert all(b.close_time_ms == b.open_time_ms + 3_600_000 - 1 for b in bars)
        kept = next(b for b in bars if b.open_time_ms == 1_740_805_200_000)
        assert kept.num_trades == 124247 and kept.quality_flag == "ok"
        assert {b.quality_flag for b in bars} == {"ok", "gap_before", "zero_volume", "flash_wick", "invalid_ohlc"}
        invalid = next(b for b in bars if b.quality_flag == "invalid_ohlc")
        assert invalid.open_time_ms == 1_740_877_200_000 and not invalid.ohlc_is_consistent()

    def test_gap_not_filled(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, _ = backfilled
        bars = store.bars("BTCUSDT", "1h", MARCH_START, MARCH_END)
        opens = {b.open_time_ms for b in bars}
        assert 1_740_823_200_000 not in opens and 1_740_826_800_000 not in opens
        after = next(b for b in bars if b.open_time_ms == 1_740_830_400_000)
        before = bars[bars.index(after) - 1]
        assert before.open_time_ms == 1_740_819_600_000
        assert bars_between(before.open_time_ms, after.open_time_ms, "1h") == 3
        assert after.quality_flag == "gap_before"

    def test_window_is_inclusive_on_whole_bars_only(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, _ = backfilled
        first_close = MARCH_START + 3_600_000 - 1
        assert len(store.bars("BTCUSDT", "1h", MARCH_START, first_close)) == 1
        assert len(store.bars("BTCUSDT", "1h", MARCH_START, first_close - 1)) == 0, (
            "a bar closing after the clock is never returned"
        )
        assert len(store.bars("BTCUSDT", "1h", MARCH_START + 1, MARCH_END)) == 741
        with pytest.raises(ValueError):
            store.bars("BTCUSDT", "1h", MARCH_END, MARCH_START)

    def test_decimals_are_exact(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, _ = backfilled
        first = store.bars("BTCUSDT", "1h", MARCH_START, MARCH_END)[0]
        assert first.open == Decimal("84299.60") and first.close == Decimal("83817.10")
        assert first.quote_volume == Decimal("345431414.25980") and isinstance(first.volume, Decimal)
        assert first.symbol == "BTCUSDT"

    def test_include_duplicates_returns_flagged_rows(self, backfilled: tuple[SilverStore, dict[str, Any]]) -> None:
        store, _ = backfilled
        df = store.klines("BTCUSDT", "1h", MARCH_START, MARCH_END, include_duplicates=True)
        assert df.height == 743 and df.filter(pl.col("quality_flag") == "duplicate").height == 1

    def test_empty_range_and_missing_dataset(
        self, backfilled: tuple[SilverStore, dict[str, Any]], tmp_path: Path
    ) -> None:
        store, _ = backfilled
        assert (
            store.bars("BTCUSDT", "1h", 1_600_000_000_000, 1_600_003_599_999) == []
        )  # inside the fixture gap: no bars
        with pytest.raises(DataIntegrityError, match="no silver data"):
            store.bars("ETHUSDT", "1h", MARCH_START, MARCH_END)
        with pytest.raises(DataIntegrityError):
            SilverStore(tmp_path).funding("BTCUSDT", MARCH_START, MARCH_END)

    def test_corrupted_silver_is_refused(self, backfilled: tuple[SilverStore, dict[str, Any]], tmp_path: Path) -> None:
        store, _ = backfilled
        good = pl.read_parquet(silver_month_path(store.data_dir, "BTCUSDT", Dataset.KLINES, "1h", "2025-03"))
        # an unflagged duplicate instant (what a buggy silver writer could produce)
        bad = pl.concat([good, good.filter(pl.col("quality_flag") == "ok").head(1)])
        path = silver_month_path(tmp_path, "BTCUSDT", Dataset.KLINES, "1h", "2025-03")
        path.parent.mkdir(parents=True)
        bad.write_parquet(path)
        with pytest.raises(DataIntegrityError, match="strict ordering"):
            SilverStore(tmp_path).bars("BTCUSDT", "1h", MARCH_START, MARCH_END)

    def test_funding_schedule_is_read_from_data(
        self, backfilled: tuple[SilverStore, dict[str, Any]], tmp_path: Path
    ) -> None:
        locked, _ = backfilled
        # 2026-09 lies in the test split (see test_splits.py). Moved at E-60 from the store's default document, H1's,
        # to the undecided test family's: a family decided FAIL never unlocks the test split, and the subject here is
        # the schedule read from the data, not the family.
        document, record = undecided_family(tmp_path)
        with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
            SilverStore(locked.data_dir, unlock_test=True).funding_schedule(
                "BTCUSDT", 1_788_220_800_000, 1_790_899_199_999
            )
        store = SilverStore(locked.data_dir, unlock_test=True, hypothesis_path=document, preregistration_path=record)
        with declare_test_split_opening("test-loader-funding"):  # several reads of one declared opening (plan E-38)
            schedule = store.funding_schedule("BTCUSDT", 1_788_220_800_000, 1_790_899_199_999)
            assert len(schedule) == 13 and schedule.settlements_ms[0] == 1_788_220_800_005
            assert set(schedule.intervals_ms()) >= {14_400_000, 28_800_000}
            assert store.funding("BTCUSDT", 1_788_220_800_000, 1_790_899_199_999, include_duplicates=True).height == 14

    def test_frame_to_bars_rejects_nulls(self) -> None:
        df = pl.DataFrame(
            {
                "open_time_ms": [0],
                "close_time_ms": [3_599_999],
                "symbol": ["BTCUSDT"],
                "open": [None],
                "high": [None],
                "low": [None],
                "close": [None],
                "volume": [None],
                "quote_volume": [None],
                "num_trades": [0],
                "quality_flag": ["ok"],
            }
        )
        with pytest.raises(DataIntegrityError):
            list(frame_to_bars(df))


def test_cli_offline(tmp_path: Path) -> None:
    rc = backfill.main(
        [
            "--symbol",
            "BTCUSDT",
            "--start",
            "2020-02",
            "--end",
            "2020-02",
            "--dataset",
            "klines:1h",
            "--data-dir",
            str(tmp_path / "data"),
            "--state-dir",
            str(tmp_path / "state"),
            "--report",
            str(tmp_path / "report.json"),
            "--today",
            "2026-10-15",
            "--offline-dir",
            str(FIXTURES),
        ]
    )
    assert rc == 0
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["datasets"][0]["months"][0]["bars"] == 30
    assert (tmp_path / "state" / "manifest.db").is_file()
    assert backfill.parse_dataset("fundingRate") == (Dataset.FUNDING_RATE, None)
    assert backfill.parse_dataset("markPriceKlines:1h") == (Dataset.MARK_PRICE_KLINES, "1h")
    with pytest.raises(ValueError):
        backfill.parse_dataset("klines")
    with pytest.raises(ValueError):
        backfill.parse_dataset("fundingRate:1h")
