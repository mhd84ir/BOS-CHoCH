"""Binance Vision ingestion and the bronze layer on the committed sample ZIPs (plan task E-09; no network).

Fixtures: ``tests/fixtures/vision`` (see ``make_fixtures.py`` there for provenance and injected anomalies).
"""

from __future__ import annotations

import io
import shutil
import zipfile
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.data.binance_vision import (
    BASE_URL,
    STATUS_FAILED,
    STATUS_MISSING,
    STATUS_OK,
    CsvPayload,
    Dataset,
    LocalFetcher,
    Manifest,
    VisionError,
    VisionFile,
    daily_fallback_files,
    daily_file,
    download,
    has_header_row,
    monthly_file,
    parse_checksum,
    read_zip_csv,
    sha256_hex,
    verify_checksum,
)
from cts.data.bronze import (
    BRONZE_FUNDING_SCHEMA,
    BRONZE_KLINE_SCHEMA,
    FUNDING_HEADER,
    KLINE_HEADER,
    BronzeError,
    bronze_month_path,
    funding_to_bronze,
    klines_to_bronze,
    payloads_to_bronze,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
KLINES_2020 = "BTCUSDT-1h-2020-02.zip"
KLINES_2025 = "BTCUSDT-1h-2025-03.zip"
FUNDING_2026 = "BTCUSDT-fundingRate-2026-09.zip"
ALL_ZIPS = (KLINES_2020, KLINES_2025, FUNDING_2026)


class TestLayout:
    def test_monthly_daily_and_funding_urls(self) -> None:
        f = monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02")
        assert f.url == f"{BASE_URL}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2020-02.zip"
        assert f.checksum_url == f.url + ".CHECKSUM"
        assert f.file_id == "futures_um/BTCUSDT/klines/1h/BTCUSDT-1h-2020-02.zip"
        assert f.relative_dir == Path("BTCUSDT/klines/1h") and f.month == "2020-02" and f.granularity == "monthly"
        d = daily_file("BTCUSDT", Dataset.MARK_PRICE_KLINES, "1h", "2026-10-14")
        assert d.url == f"{BASE_URL}/daily/markPriceKlines/BTCUSDT/1h/BTCUSDT-1h-2026-10-14.zip"
        assert d.month == "2026-10" and d.granularity == "daily"
        fr = monthly_file("BTCUSDT", Dataset.FUNDING_RATE, None, "2026-09")
        assert fr.url == f"{BASE_URL}/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-09.zip"
        assert fr.file_id == "futures_um/BTCUSDT/fundingRate/BTCUSDT-fundingRate-2026-09.zip"

    def test_invalid_files(self) -> None:
        with pytest.raises(ValueError):
            VisionFile("BTCUSDT", Dataset.FUNDING_RATE, "1h", "2026-09")
        with pytest.raises(ValueError):
            VisionFile("BTCUSDT", Dataset.KLINES, None, "2026-09")
        with pytest.raises(ValueError):
            VisionFile("BTCUSDT", Dataset.KLINES, "7h", "2026-09")
        with pytest.raises(ValueError):
            VisionFile("BTCUSDT", Dataset.FUNDING_RATE, None, "2026-09-01")
        with pytest.raises(ValueError):
            VisionFile("BTCUSDT", Dataset.KLINES, "1h", "202609")

    def test_daily_fallback_covers_days_before_today(self) -> None:
        files = daily_fallback_files("BTCUSDT", Dataset.KLINES, "1h", "2026-10", today="2026-10-15")
        assert [f.period for f in files] == [f"2026-10-{d:02d}" for d in range(1, 15)]
        assert daily_fallback_files("BTCUSDT", Dataset.FUNDING_RATE, None, "2026-10", today="2026-10-15") == []
        assert daily_fallback_files("BTCUSDT", Dataset.KLINES, "1h", "2026-10", today="2026-10-01") == []


class TestChecksum:
    @pytest.mark.parametrize("name", ALL_ZIPS)
    def test_fixture_checksums_verify(self, name: str) -> None:
        data = (FIXTURES / name).read_bytes()
        text = (FIXTURES / f"{name}.CHECKSUM").read_text()
        digest, filename = parse_checksum(text)
        assert filename == name and digest == sha256_hex(data)
        assert verify_checksum(data, text, name)
        assert not verify_checksum(data + b"x", text, name)
        assert not verify_checksum(data, text, "other.zip")

    def test_malformed_checksum(self) -> None:
        with pytest.raises(VisionError):
            parse_checksum("not-a-digest  file.zip")
        with pytest.raises(VisionError):
            parse_checksum("\n\n")
        assert verify_checksum(b"x", "garbage") is False


class TestDownload:
    def test_ok_then_cached(self, tmp_path: Path) -> None:
        fetch = LocalFetcher(FIXTURES)
        raw = tmp_path / "raw"
        with Manifest(tmp_path / "state" / "manifest.db") as manifest:
            res = download(monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"), raw, manifest, fetch)
            assert res.status == STATUS_OK and res.path is not None and res.path.is_file() and res.attempts == 1
            assert res.path == raw / "BTCUSDT" / "klines" / "1h" / KLINES_2020
            assert res.path.with_name(KLINES_2020 + ".CHECKSUM").is_file()
            assert res.sha256 == sha256_hex((FIXTURES / KLINES_2020).read_bytes())
            entry = manifest.get(res.file.file_id)
            assert entry is not None and entry.status == STATUS_OK and entry.sha256 == res.sha256
            assert entry.size == res.size == (FIXTURES / KLINES_2020).stat().st_size
            calls_before = len(fetch.calls)
            again = download(monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"), raw, manifest, fetch)
            assert again.status == STATUS_OK and again.from_cache and len(fetch.calls) == calls_before
            assert [e.file_id for e in manifest.entries(STATUS_OK)] == [res.file.file_id]

    def test_checksum_mismatch_is_failed_after_three_attempts(self, tmp_path: Path) -> None:
        mirror = tmp_path / "mirror"
        mirror.mkdir()
        shutil.copy(FIXTURES / KLINES_2020, mirror / KLINES_2020)
        (mirror / f"{KLINES_2020}.CHECKSUM").write_text("0" * 64 + f"  {KLINES_2020}\n")
        fetch = LocalFetcher(mirror)
        raw = tmp_path / "raw"
        with Manifest(tmp_path / "manifest.db") as manifest:
            res = download(monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"), raw, manifest, fetch, retries=3)
            assert res.status == STATUS_FAILED and res.attempts == 3 and res.path is None
            assert "mismatch" in res.note
            assert not list(raw.rglob("*.zip")), "an unverified ZIP must never be written"
            entry = manifest.get(res.file.file_id)
            assert entry is not None and entry.status == STATUS_FAILED and entry.attempts == 3
        assert len(fetch.calls) == 1 + 3  # one checksum fetch, three zip attempts

    def test_missing_object(self, tmp_path: Path) -> None:
        fetch = LocalFetcher(FIXTURES)
        with Manifest(tmp_path / "manifest.db") as manifest:
            res = download(monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2021-01"), tmp_path / "raw", manifest, fetch)
            assert res.status == STATUS_MISSING and res.path is None
            entry = manifest.get(res.file.file_id)
            assert entry is not None and entry.status == STATUS_MISSING
            assert [e.status for e in manifest.entries()] == [STATUS_MISSING]

    def test_zip_without_published_checksum_is_refused(self, tmp_path: Path) -> None:
        mirror = tmp_path / "mirror"
        mirror.mkdir()
        shutil.copy(FIXTURES / KLINES_2020, mirror / KLINES_2020)
        with Manifest(tmp_path / "manifest.db") as manifest:
            res = download(
                monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"),
                tmp_path / "raw",
                manifest,
                LocalFetcher(mirror),
            )
            assert res.status == STATUS_FAILED and "no .CHECKSUM" in res.note
            assert not list((tmp_path / "raw").rglob("*")) if (tmp_path / "raw").exists() else True

    def test_stale_local_copy_is_redownloaded(self, tmp_path: Path) -> None:
        fetch = LocalFetcher(FIXTURES)
        raw = tmp_path / "raw"
        f = monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02")
        with Manifest(tmp_path / "manifest.db") as manifest:
            first = download(f, raw, manifest, fetch)
            assert first.path is not None
            first.path.write_bytes(b"corrupted")
            second = download(f, raw, manifest, fetch)
            assert second.status == STATUS_OK and not second.from_cache
            assert first.path.read_bytes() == (FIXTURES / KLINES_2020).read_bytes()

    def test_transient_transport_errors_are_retried_with_backoff(self, tmp_path: Path) -> None:
        inner = LocalFetcher(FIXTURES)
        failures = {"left": 2}
        slept: list[float] = []

        def flaky(url: str) -> bytes | None:
            if failures["left"] > 0:
                failures["left"] -= 1
                raise VisionError(f"connection reset while fetching {url}")
            return inner(url)

        with Manifest(tmp_path / "manifest.db") as manifest:
            res = download(
                monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"),
                tmp_path / "raw",
                manifest,
                flaky,
                sleep=slept.append,
            )
            assert res.status == STATUS_OK and res.path is not None and res.path.is_file()
            assert slept == [1.0, 2.0], "exponential backoff between attempts"

    def test_persistent_transport_error_is_failed_not_fatal(self, tmp_path: Path) -> None:
        slept: list[float] = []

        def dead(url: str) -> bytes | None:
            raise VisionError("connection reset by peer")

        with Manifest(tmp_path / "manifest.db") as manifest:
            res = download(
                monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2020-02"),
                tmp_path / "raw",
                manifest,
                dead,
                retries=3,
                sleep=slept.append,
            )
            assert res.status == STATUS_FAILED and res.path is None and "transport error" in res.note
            entry = manifest.get(res.file.file_id)
            assert entry is not None and entry.status == STATUS_FAILED and "connection reset" in entry.note
        assert slept == [1.0, 2.0] and not (tmp_path / "raw").exists()

    def test_manifest_hash_is_order_independent(self) -> None:
        a, b = sha256_hex(b"a"), sha256_hex(b"b")
        assert Manifest.data_manifest_hash([a, b]) == Manifest.data_manifest_hash([b, a, a])
        assert Manifest.data_manifest_hash([a]) != Manifest.data_manifest_hash([b])


class TestReadZipCsv:
    def test_header_detection(self) -> None:
        old = read_zip_csv(FIXTURES / KLINES_2020)
        assert old.header is None and old.frame.width == 12 and old.frame.height == 30
        assert old.member == "BTCUSDT-1h-2020-02.csv" and old.source_file == KLINES_2020
        new = read_zip_csv(FIXTURES / KLINES_2025)
        assert new.header == KLINE_HEADER and new.frame.height == 743
        fund = read_zip_csv((FIXTURES / FUNDING_2026).read_bytes(), source_file=FUNDING_2026)
        assert fund.header == FUNDING_HEADER and fund.frame.height == 14
        assert all(dtype == pl.String for dtype in new.frame.dtypes), "typing is bronze's job"

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("open_time,open,high", True),
            ("1580515200000,9364.50,9407.14", False),
            ("calc_time,funding_interval_hours,last_funding_rate", True),
            ("﻿open_time,open", True),
            ("", False),
        ],
    )
    def test_has_header_row(self, line: str, expected: bool) -> None:
        assert has_header_row(line) is expected

    def test_rejects_multi_member_and_empty(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("a.csv", "1,2\n")
            zf.writestr("b.csv", "3,4\n")
        with pytest.raises(VisionError, match="exactly one"):
            read_zip_csv(buf.getvalue())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("a.csv", "\n")
        with pytest.raises(VisionError, match="empty"):
            read_zip_csv(buf.getvalue())


def _payload(rows: list[str], header: tuple[str, ...] | None, source: str = "synthetic.zip") -> CsvPayload:
    text = ("\n".join(([",".join(header)] if header else []) + rows) + "\n").encode()
    frame = pl.read_csv(io.BytesIO(text), has_header=header is not None, infer_schema=False)
    return CsvPayload(source, "synthetic.csv", header, frame)


class TestBronze:
    def test_klines_typed_verbatim(self) -> None:
        df = klines_to_bronze(
            read_zip_csv(FIXTURES / KLINES_2020),
            symbol="BTCUSDT",
            dataset=Dataset.KLINES,
            interval="1h",
            ingested_utc="t",
        )
        assert df.schema == BRONZE_KLINE_SCHEMA and df.height == 30
        first = df.row(0, named=True)
        assert first["open_time_ms"] == 1_580_515_200_000 and first["close_time_ms"] == 1_580_518_799_999
        assert first["open"] == Decimal("9364.50") and isinstance(first["open"], Decimal)
        assert first["quote_volume"] == Decimal("44028166.69423")
        assert first["num_trades"] == 9060 and first["ignore"] == "0"
        assert first["source_time_unit"] == "ms" and first["source_file"] == KLINES_2020
        assert first["symbol"] == "BTCUSDT" and first["dataset"] == "klines" and first["interval"] == "1h"

    def test_header_file_and_mark_dataset(self) -> None:
        df = klines_to_bronze(
            read_zip_csv(FIXTURES / KLINES_2025),
            symbol="BTCUSDT",
            dataset=Dataset.MARK_PRICE_KLINES,
            interval="1h",
            ingested_utc="t",
        )
        assert df.height == 743 and df["dataset"][0] == "markPriceKlines"
        assert df.filter(pl.col("open_time_ms") == 1_740_805_200_000).height == 2  # verbatim: duplicates kept

    def test_microsecond_timestamps_are_normalised(self) -> None:
        row = (
            "1740787200000000,84299.60,84588.40,83779.00,83817.10,4104.741,"
            "1740790799999999,345431414.2598,95254,2196.178,184818486.7589,0"
        )
        df = klines_to_bronze(
            _payload([row], KLINE_HEADER), symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t"
        )
        assert df["open_time_ms"][0] == 1_740_787_200_000 and df["close_time_ms"][0] == 1_740_790_799_999
        assert df["source_time_unit"][0] == "us"

    def test_rejects_unknown_layouts(self) -> None:
        with pytest.raises(BronzeError, match="columns"):
            klines_to_bronze(
                _payload(["1,2,3"], None), symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t"
            )
        bad_header = ("time",) + KLINE_HEADER[1:]
        row = "1580515200000,1,2,0.5,1.5,1,1580518799999,1,1,1,1,0"
        with pytest.raises(BronzeError, match="unknown header"):
            klines_to_bronze(
                _payload([row], bad_header), symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t"
            )
        with pytest.raises(BronzeError):
            klines_to_bronze(
                _payload([row], KLINE_HEADER),
                symbol="BTCUSDT",
                dataset=Dataset.FUNDING_RATE,
                interval="1h",
                ingested_utc="t",
            )

    def test_funding_typed(self) -> None:
        df = funding_to_bronze(read_zip_csv(FIXTURES / FUNDING_2026), symbol="BTCUSDT", ingested_utc="t")
        assert df.schema == BRONZE_FUNDING_SCHEMA and df.height == 14
        first = df.row(0, named=True)
        assert first["funding_time_ms"] == 1_788_220_800_005 and first["funding_interval_hours"] == 8
        assert first["funding_rate"] == Decimal("0.00008482")
        blank = funding_to_bronze(
            _payload(["1580515200000,,0.0001"], FUNDING_HEADER), symbol="BTCUSDT", ingested_utc="t"
        )
        assert blank["funding_interval_hours"][0] is None

    def test_payloads_concat_and_paths(self, tmp_path: Path) -> None:
        payloads = [read_zip_csv(FIXTURES / KLINES_2020), read_zip_csv(FIXTURES / KLINES_2025)]
        df = payloads_to_bronze(payloads, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t")
        assert df.height == 30 + 743 and df["source_file"].n_unique() == 2
        empty = payloads_to_bronze([], symbol="BTCUSDT", dataset=Dataset.FUNDING_RATE, interval=None, ingested_utc="t")
        assert empty.schema == BRONZE_FUNDING_SCHEMA and empty.is_empty()
        assert bronze_month_path(tmp_path, "BTCUSDT", Dataset.KLINES, "1h", "2020-02") == (
            tmp_path / "bronze" / "binance" / "futures_um" / "BTCUSDT" / "klines" / "1h" / "2020-02" / "data.parquet"
        )
        assert bronze_month_path(tmp_path, "BTCUSDT", Dataset.FUNDING_RATE, None, "2020-02") == (
            tmp_path / "bronze" / "binance" / "futures_um" / "BTCUSDT" / "fundingRate" / "2020-02" / "data.parquet"
        )
