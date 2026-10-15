"""Offline check of scripts/mark_vs_close.py on the sample ZIPs (plan task E-09 done-when, pre-E0 comparison)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import polars as pl
import pytest

import scripts.mark_vs_close as mvc
from cts.core.time import parse_utc
from cts.data.binance_vision import CsvPayload, Dataset, read_zip_csv
from cts.data.bronze import FUNDING_HEADER, funding_to_bronze, klines_to_bronze
from cts.data.loader import SilverStore
from cts.data.silver import build_silver_funding, build_silver_klines, write_silver_by_month

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
START, END = parse_utc("2024-06-01"), parse_utc("2024-06-02T15:59:59.999Z")  # inside the validation split


@pytest.fixture
def store(tmp_path: Path) -> SilverStore:
    """Klines and mark klines from the 2025-03 sample shifted into validation; the mark series is scaled by +1 bp."""
    payload = read_zip_csv(FIXTURES / "BTCUSDT-1h-2025-03.zip")
    shift = START - parse_utc("2025-03-01")
    klines = klines_to_bronze(payload, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t")
    klines = klines.with_columns(pl.col("open_time_ms") + shift, pl.col("close_time_ms") + shift)
    mark = klines_to_bronze(
        payload, symbol="BTCUSDT", dataset=Dataset.MARK_PRICE_KLINES, interval="1h", ingested_utc="t"
    )
    mark = mark.with_columns(
        pl.col("open_time_ms") + shift,
        pl.col("close_time_ms") + shift,
        *[(pl.col(c) * pl.lit(1.0001)).cast(pl.Decimal(18, 8)).alias(c) for c in ("open", "high", "low", "close")],
    )
    write_silver_by_month(
        build_silver_klines(klines, interval="1h"), tmp_path, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h"
    )
    write_silver_by_month(
        build_silver_klines(mark, interval="1h", flag_zero_volume=False),
        tmp_path,
        symbol="BTCUSDT",
        dataset=Dataset.MARK_PRICE_KLINES,
        interval="1h",
    )
    rows = [f"{START + h * 3_600_000 + jitter},8,0.0001" for h, jitter in ((0, 0), (8, 5), (16, 0), (24, 2), (32, 0))]
    text = (",".join(FUNDING_HEADER) + "\n" + "\n".join(rows) + "\n").encode()
    frame = pl.read_csv(io.BytesIO(text), has_header=True, infer_schema=False)
    funding = funding_to_bronze(
        CsvPayload("synthetic.zip", "synthetic.csv", FUNDING_HEADER, frame), symbol="BTCUSDT", ingested_utc="t"
    )
    write_silver_by_month(
        build_silver_funding(funding), tmp_path, symbol="BTCUSDT", dataset=Dataset.FUNDING_RATE, interval=None
    )
    return SilverStore(tmp_path)


def test_compare_on_fixture_store(store: SilverStore) -> None:
    result = mvc.compare(store, "BTCUSDT", "1h", START, END)
    assert result["settlements"] == 5
    assert result["settlement_intervals_ms"] == [28_799_995, 28_799_998, 28_800_002, 28_800_005]
    assert result["settlement_offset_in_bar_ms"] == {"min": 0, "max": 5}
    # the first settlement has no previous bar (window starts there); the 32 h one falls after the sample's end
    assert result["settlements_without_kline_bar"] == 0 and result["settlements_without_mark_bar"] == 0
    close_stats = result["mark_close_vs_close"]
    assert close_stats["n"] == 5 and close_stats["median_bp"] == pytest.approx(1.0, abs=0.01)
    assert close_stats["abs_max_bp"] == pytest.approx(1.0, abs=0.01)
    open_stats = result["mark_open_vs_prev_close"]
    assert open_stats["n"] == 4  # the window's first bar has no predecessor inside the window
    assert result["mark_range_outside_kline"] == 5, "a +1 bp mark high exceeds the kline high in every bar"
    # the sample's flagged bars sit at 12:00 (gap_before), 15:00 (zero_volume), 20:00 (flash_wick) and 01:00 of
    # day 2 (invalid_ohlc): none coincides with a settlement bar (00:00 / 08:00 / 16:00)
    assert result["settlements_on_flagged_kline"] == 0
    assert len(result["largest_mark_open_vs_prev_close"]) == 4


def test_cli_refuses_the_test_split_and_writes_json(
    store: SilverStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        mvc.main(["--split", "test", "--data-dir", str(store.data_dir)])
    out = tmp_path / "out.json"
    assert mvc.main(["--split", "validation", "--data-dir", str(store.data_dir), "--json", str(out)]) == 0
    written = json.loads(out.read_text())
    assert written["split"] == "validation" and written["symbol"] == "BTCUSDT"
    assert "settlements" in capsys.readouterr().out


def test_bp_stats_empty() -> None:
    assert mvc._bp_stats([]) == {"n": 0}
