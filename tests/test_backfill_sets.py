"""Symbol-set backfills (E-42 items 2–4): symbol lists, listing-span clipping, worker threads, set manifest hash.

Offline: a mirror directory serves the committed BTCUSDT sample ZIPs under a second symbol's file names
(the CSV rows carry no symbol; bronze stamps the symbol it is asked for).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import scripts.backfill as backfill
from cts.data.binance_vision import Dataset, LocalFetcher, Manifest, sha256_hex
from cts.data.loader import SilverStore
from cts.data.symbol_universe import (
    SymbolUniverseError,
    build_universe,
    read_symbol_list,
    read_universe_csv,
    write_universe_csv,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
UNIVERSE_HEADER = (
    "symbol,kind,traded_as,quote_asset,base_asset,klines_1h_first_month,klines_1h_last_month,klines_1h_months,"
)
"funding_first_month,funding_last_month,funding_months,status,exchange_status,contract_type,onboard_date_ms,"
"min_notional,step_size,tick_size"


def _mirror(tmp_path: Path, symbols: list[str]) -> Path:
    """``tmp/mirror`` with the klines samples of 2020-02 and 2025-03 and the 2025-03 funding under every symbol."""
    mirror = tmp_path / "mirror"
    (mirror / "markPriceKlines").mkdir(parents=True)
    for symbol in symbols:
        for name in ("BTCUSDT-1h-2020-02.zip", "BTCUSDT-1h-2025-03.zip", "BTCUSDT-fundingRate-2025-03.zip"):
            new = name.replace("BTCUSDT", symbol)
            shutil.copy(FIXTURES / name, mirror / new)
            (mirror / f"{new}.CHECKSUM").write_text(f"{sha256_hex((FIXTURES / name).read_bytes())}  {new}\n")
        mark = "BTCUSDT-1h-2025-03.zip"
        new = mark.replace("BTCUSDT", symbol)
        shutil.copy(FIXTURES / "markPriceKlines" / mark, mirror / "markPriceKlines" / new)
        digest = sha256_hex((FIXTURES / "markPriceKlines" / mark).read_bytes())
        (mirror / "markPriceKlines" / f"{new}.CHECKSUM").write_text(f"{digest}  {new}\n")
    return mirror


def _universe(tmp_path: Path) -> Path:
    """ETHUSDT listed for 2020-02 only (klines) and 2025-03 (funding); BTCUSDT for the whole range."""
    rows, _ = build_universe(
        {"BTCUSDT": {"2020-01": 1, "2026-09": 1}, "ETHUSDT": {"2020-02": 1}},
        {"BTCUSDT": {"2020-01": 1, "2026-09": 1}, "ETHUSDT": {"2025-03": 1}},
        listing_date="2026-10-18",
        exchange_info=None,
    )
    return write_universe_csv(tmp_path / "universe.csv", rows, {"listing_date": "2026-10-18"})


class TestClipping:
    def test_clip_months_follows_the_listing_span(self, tmp_path: Path) -> None:
        uni = read_universe_csv(_universe(tmp_path))
        months = ["2020-01", "2020-02", "2020-03", "2025-03", "2026-09", "2026-10"]
        eth = uni.get("ETHUSDT")
        assert backfill.clip_months(months, eth, Dataset.KLINES) == ["2020-02"]
        assert backfill.clip_months(months, eth, Dataset.MARK_PRICE_KLINES) == ["2020-02"]
        assert backfill.clip_months(months, eth, Dataset.FUNDING_RATE) == ["2025-03"]
        assert backfill.clip_months(months, uni.get("BTCUSDT"), Dataset.KLINES) == months, (
            "an active symbol is open-ended: the running month comes from daily files"
        )
        assert backfill.clip_months(months, uni.get("BTCUSDT"), Dataset.FUNDING_RATE) == months
        assert backfill.clip_months(months, None, Dataset.KLINES) == months
        rows, _ = build_universe({"XUSDT": {"2024-01": 1}}, {}, listing_date="2024-03-01", exchange_info=None)
        assert backfill.clip_months(months, rows[0], Dataset.FUNDING_RATE) == []


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, object]]:
    tmp_path = tmp_path_factory.mktemp("set")
    mirror = _mirror(tmp_path, ["BTCUSDT", "ETHUSDT"])
    report = backfill.run_backfill_many(
        symbols=["ETHUSDT", "BTCUSDT"],
        months=["2020-02", "2025-03", "2026-09"],
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=tmp_path / "data",
        state_dir=tmp_path / "state",
        today="2026-10-15",
        fetch=LocalFetcher(mirror),
        report_path=tmp_path / "set.json",
        report_dir=tmp_path / "reports",
        universe=read_universe_csv(_universe(tmp_path)),
        workers=2,
        log=lambda _msg: None,
    )
    return tmp_path, report


class TestSetRun:
    def test_per_symbol_reports_and_silver(self, run: tuple[Path, dict[str, object]]) -> None:
        tmp_path, report = run
        assert sorted(p.name for p in (tmp_path / "reports").iterdir()) == ["BTCUSDT.json", "ETHUSDT.json"]
        eth = json.loads((tmp_path / "reports" / "ETHUSDT.json").read_text())
        by = {(d["dataset"], d["interval"]): d for d in eth["datasets"]}
        assert by[("klines", "1h")]["months_requested"] == ["2020-02"], "clipped to the listing span"
        assert by[("fundingRate", None)]["months_requested"] == ["2025-03"]
        assert by[("klines", "1h")]["months"][0]["bars"] == 30
        store = SilverStore(tmp_path / "data")
        assert store.months("ETHUSDT", Dataset.KLINES, "1h") == ["2020-02"]
        assert store.months("BTCUSDT", Dataset.KLINES, "1h") == ["2020-02", "2025-03"]
        assert store.months("BTCUSDT", Dataset.FUNDING_RATE, None) == ["2025-03"]
        with Manifest(tmp_path / "state" / "manifest.db") as manifest:
            ids = {e.file_id for e in manifest.entries()}
        assert "futures_um/ETHUSDT/klines/1h/ETHUSDT-1h-2020-02.zip" in ids
        assert "futures_um/BTCUSDT/klines/1h/BTCUSDT-1h-2026-09.zip" in ids, "missing months are recorded too"

    def test_set_report_and_hash(self, run: tuple[Path, dict[str, object]]) -> None:
        tmp_path, report = run
        written = json.loads((tmp_path / "set.json").read_text())
        assert written["symbols"] == ["ETHUSDT", "BTCUSDT"] and written["workers"] == 2
        assert written["symbols_with_data"] == ["BTCUSDT", "ETHUSDT"]
        per_symbol = written["per_symbol_data_manifest_hash"]
        assert set(per_symbol) == {"BTCUSDT", "ETHUSDT"} and all(len(h) == 64 for h in per_symbol.values())
        assert written["data_set_manifest_hash"] == Manifest.data_set_manifest_hash(per_symbol)
        summaries = {s["symbol"]: s for s in written["summaries"]}
        btc_klines = next(d for d in summaries["BTCUSDT"]["datasets"] if d["dataset"] == "klines")
        assert btc_klines["months_requested"] == 3 and btc_klines["months_with_data"] == 2
        assert btc_klines["months_missing"] == ["2026-09"] and btc_klines["files_failed"] == []
        assert btc_klines["silver_rows"] == 773 and btc_klines["first_month"] == "2020-02"
        assert report["wall_s"] >= 0

    def test_duplicate_symbols_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            backfill.run_backfill_many(
                symbols=["BTCUSDT", "BTCUSDT"],
                months=["2020-02"],
                datasets=[(Dataset.KLINES, "1h")],
                data_dir=tmp_path,
                state_dir=tmp_path,
                today="2026-10-15",
                fetch=LocalFetcher(FIXTURES),
            )


class TestSetHash:
    def test_keyed_by_symbol_and_order_independent(self) -> None:
        a = Manifest.data_set_manifest_hash({"BTCUSDT": "a" * 64, "ETHUSDT": "b" * 64})
        assert a == Manifest.data_set_manifest_hash({"ETHUSDT": "b" * 64, "BTCUSDT": "a" * 64})
        swapped = Manifest.data_set_manifest_hash({"BTCUSDT": "b" * 64, "ETHUSDT": "a" * 64})
        assert swapped != a, "the same digests attributed to other symbols is a different data set"
        assert Manifest.data_manifest_hash(["a" * 64, "b" * 64]) == Manifest.data_manifest_hash(["b" * 64, "a" * 64])
        assert Manifest.data_set_manifest_hash({"BTCUSDT": "a" * 64}) != a and len(a) == 64
        with pytest.raises(ValueError):
            Manifest.data_set_manifest_hash({})


def test_cli_symbol_set_offline(tmp_path: Path) -> None:
    mirror = _mirror(tmp_path, ["BTCUSDT", "ETHUSDT"])
    listing = tmp_path / "symbols.txt"
    listing.write_text("# two symbols\nBTCUSDT\nETHUSDT\n")
    rc = backfill.main(
        [
            "--symbols-file",
            str(listing),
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
            str(tmp_path / "set.json"),
            "--report-dir",
            str(tmp_path / "reports"),
            "--today",
            "2026-10-15",
            "--offline-dir",
            str(mirror),
            "--workers",
            "2",
            "--no-universe-clip",
        ]
    )
    assert rc == 0
    report = json.loads((tmp_path / "set.json").read_text())
    assert report["symbols"] == ["BTCUSDT", "ETHUSDT"] and report["datasets"] == ["klines:1h"]
    assert (tmp_path / "reports" / "ETHUSDT.json").is_file()
    screen = tmp_path / "screen.json"
    screen.write_text(json.dumps({"union": ["ETHUSDT"]}))
    assert read_symbol_list(screen) == ["ETHUSDT"]
    screen.write_text(json.dumps({"union": "ETHUSDT"}))
    with pytest.raises(SymbolUniverseError):
        read_symbol_list(screen)


class TestHarnessSetHash:
    """``cts.backtest.harness.data_set_manifest_hash`` over the silver files of a symbol set."""

    def test_keyed_order_independent_and_sensitive(self, run: tuple[Path, dict[str, object]], tmp_path: Path) -> None:
        import shutil

        from cts.backtest.harness import HarnessError, data_manifest_hash, data_set_manifest_hash

        tmp_path_run, _ = run
        store = SilverStore(tmp_path_run / "data")
        start, end = 1_580_515_200_000, 1_743_465_599_999  # 2020-02-01 … 2025-03-31
        set_hash, per_symbol = data_set_manifest_hash(store, ["ETHUSDT", "BTCUSDT"], "1h", start, end)
        assert list(per_symbol) == ["BTCUSDT", "ETHUSDT"] and len(set_hash) == 64
        assert per_symbol["BTCUSDT"] == data_manifest_hash(store, "BTCUSDT", "1h", start, end)
        assert set_hash == data_set_manifest_hash(store, ["BTCUSDT", "ETHUSDT", "BTCUSDT"], "1h", start, end)[0]
        assert set_hash == Manifest.data_set_manifest_hash(per_symbol)
        assert set_hash != data_set_manifest_hash(store, ["BTCUSDT"], "1h", start, end)[0]
        # swapping the two symbols' silver trees changes the set hash although the file digests are the same
        swapped = tmp_path / "swapped"
        base = tmp_path_run / "data" / "silver" / "binance" / "futures_um"
        shutil.copytree(base / "BTCUSDT", swapped / "silver" / "binance" / "futures_um" / "ETHUSDT")
        shutil.copytree(base / "ETHUSDT", swapped / "silver" / "binance" / "futures_um" / "BTCUSDT")
        other, _ = data_set_manifest_hash(SilverStore(swapped), ["BTCUSDT", "ETHUSDT"], "1h", start, end)
        assert other != set_hash
        # a symbol without silver data still contributes a (constant) hash rather than vanishing
        with_missing, per = data_set_manifest_hash(store, ["BTCUSDT", "ETHUSDT", "NOPEUSDT"], "1h", start, end)
        assert with_missing != set_hash and per["NOPEUSDT"] == data_manifest_hash(store, "NOPEUSDT", "1h", start, end)
        with pytest.raises(HarnessError):
            data_set_manifest_hash(store, [], "1h", start, end)


def test_a_malformed_file_fails_only_its_symbol(tmp_path: Path) -> None:
    """A ZIP whose CSV has the wrong layout raises in bronze; the set run records it and finishes the others."""
    import zipfile

    mirror = _mirror(tmp_path, ["BTCUSDT", "BADUSDT"])
    bad = mirror / "BADUSDT-1h-2020-02.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("BADUSDT-1h-2020-02.csv", "1580515200000,1,2\n")  # three columns, not twelve
    (mirror / "BADUSDT-1h-2020-02.zip.CHECKSUM").write_text(f"{sha256_hex(bad.read_bytes())}  {bad.name}\n")
    report = backfill.run_backfill_many(
        symbols=["BADUSDT", "BTCUSDT"],
        months=["2020-02"],
        datasets=[(Dataset.KLINES, "1h")],
        data_dir=tmp_path / "data",
        state_dir=tmp_path / "state",
        today="2026-10-15",
        fetch=LocalFetcher(mirror),
        report_dir=tmp_path / "reports",
        workers=2,
        log=lambda _msg: None,
    )
    assert list(report["symbols_failed"]) == ["BADUSDT"] and "BronzeError" in report["symbols_failed"]["BADUSDT"]
    assert report["symbols_with_data"] == ["BTCUSDT"] and (tmp_path / "reports" / "BTCUSDT.json").is_file()
    assert not (tmp_path / "reports" / "BADUSDT.json").exists()
    assert report["data_set_manifest_hash"] == Manifest.data_set_manifest_hash(report["per_symbol_data_manifest_hash"])
