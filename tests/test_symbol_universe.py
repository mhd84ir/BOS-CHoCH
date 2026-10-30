"""Vision bucket listing, exchangeInfo parsing and the point-in-time symbol universe (E-42 item 1; no network).

Fixtures: ``tests/fixtures/listing`` (see ``make_fixtures.py`` there for the invented symbols and the
expected classification of each).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

import scripts.build_symbol_registry as build_registry
from cts.core.time import month_bounds_ms
from cts.data.binance_vision import Dataset, VisionFile
from cts.data.exchange_info import ExchangeInfoError, parse_exchange_info
from cts.data.symbol_registry import SymbolRegistry
from cts.data.symbol_universe import (
    COLUMNS,
    CONTRACT_TYPE_TRADFI_PERPETUAL,
    DEFAULT_UNIVERSE_PATH,
    KIND_DELIVERY,
    KIND_PERPETUAL,
    KIND_SETTLED,
    KIND_TRADFI_PERPETUAL,
    STATUS_ACTIVE,
    STATUS_ENDED,
    SymbolUniverseError,
    build_universe,
    classify_symbol,
    previous_month,
    read_universe_csv,
    write_universe_csv,
)
from cts.data.universe_registry import UniverseRegistryError, registry_from_universe
from cts.data.universe_screen import DEFAULT_SCREEN_PATH, read_screen
from cts.data.vision_listing import (
    LISTING_BASE_URL,
    MONTHLY_PREFIX,
    CachedListingFetcher,
    ListedObject,
    ListingError,
    list_prefix,
    list_symbols,
    listing_query,
    listing_url,
    local_listing_fetcher,
    months_by_symbol,
    page_name,
    parse_listing_page,
    parse_monthly_key,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "listing"
LISTING_DATE = "2026-10-18"

REAL_PAGE = b"""<?xml version="1.0" encoding="UTF-8"?>
<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Name>data.binance.vision</Name>
<Prefix>data/futures/um/monthly/fundingRate/</Prefix><Marker></Marker><MaxKeys>2</MaxKeys><IsTruncated>true</IsTruncated>
<Contents><Key>data/futures/um/monthly/fundingRate/0GUSDT/0GUSDT-fundingRate-2025-09.zip</Key>
<LastModified>2025-10-01T07:43:20.000Z</LastModified><ETag>&quot;952c&quot;</ETag><Size>1942</Size>
<StorageClass>STANDARD</StorageClass></Contents>
<Contents><Key>data/futures/um/monthly/fundingRate/0GUSDT/0GUSDT-fundingRate-2025-09.zip.CHECKSUM</Key>
<LastModified>2025-10-01T07:43:21.000Z</LastModified><ETag>&quot;e641&quot;</ETag><Size>97</Size>
<StorageClass>STANDARD</StorageClass></Contents></ListBucketResult>"""


class TestListingPages:
    def test_url_query_and_page_name_round_trip(self) -> None:
        url = listing_url(f"{MONTHLY_PREFIX}fundingRate/")
        assert url == f"{LISTING_BASE_URL}?prefix={MONTHLY_PREFIX}fundingRate/&max-keys=1000"
        assert listing_query(url) == {"prefix": f"{MONTHLY_PREFIX}fundingRate/", "max-keys": "1000"}
        assert page_name(url) == "fundingRate__k__start.xml"
        marker = f"{MONTHLY_PREFIX}fundingRate/BTCUSDT/BTCUSDT-fundingRate-2020-02.zip.CHECKSUM"
        assert page_name(listing_url(f"{MONTHLY_PREFIX}fundingRate/", marker=marker)) == (
            "fundingRate__k__fundingRate_BTCUSDT_BTCUSDT-fundingRate-2020-02.zip.CHECKSUM.xml"
        )
        assert page_name(listing_url(f"{MONTHLY_PREFIX}klines/", delimiter="/")) == "klines__d__start.xml"
        with pytest.raises(ListingError):
            listing_query("https://example.com/?prefix=x")

    def test_parse_real_shape(self) -> None:
        page = parse_listing_page(REAL_PAGE)
        assert page.prefix == f"{MONTHLY_PREFIX}fundingRate/" and page.is_truncated and page.next_marker is None
        assert [o.key.rsplit("/", 1)[1] for o in page.objects] == [
            "0GUSDT-fundingRate-2025-09.zip",
            "0GUSDT-fundingRate-2025-09.zip.CHECKSUM",
        ]
        assert page.objects[0].size == 1942 and page.objects[0].last_modified == "2025-10-01T07:43:20.000Z"
        assert page.continuation_marker == page.objects[-1].key, "no NextMarker → the last key is the marker"
        assert page.common_prefixes == ()

    def test_parse_rejects_garbage(self) -> None:
        with pytest.raises(ListingError):
            parse_listing_page(b"not xml")
        with pytest.raises(ListingError):
            parse_listing_page(b"<Other/>")

    def test_monthly_keys(self) -> None:
        k = parse_monthly_key(ListedObject(f"{MONTHLY_PREFIX}klines/SRMUSDT/1h/SRMUSDT-1h-2020-09.zip", 1, ""))
        assert k is not None and (k.dataset, k.symbol, k.interval, k.month) == (
            Dataset.KLINES,
            "SRMUSDT",
            "1h",
            "2020-09",
        )
        f = parse_monthly_key(
            ListedObject(f"{MONTHLY_PREFIX}fundingRate/BTCUSDT/BTCUSDT-fundingRate-2020-02.zip", 5, "")
        )
        assert f is not None and f.dataset == Dataset.FUNDING_RATE and f.interval is None and f.size == 5
        assert (
            parse_monthly_key(ListedObject(f"{MONTHLY_PREFIX}klines/SRMUSDT/1h/SRMUSDT-1h-2020-09.zip.CHECKSUM", 1, ""))
            is None
        )
        assert parse_monthly_key(ListedObject(f"{MONTHLY_PREFIX}klines/SRMUSDT/1h/OTHER-1h-2020-09.zip", 1, "")) is None
        assert (
            parse_monthly_key(ListedObject("data/spot/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2020-09.zip", 1, "")) is None
        )
        d = parse_monthly_key(
            ListedObject(f"{MONTHLY_PREFIX}klines/BTCUSDT_210326/1h/BTCUSDT_210326-1h-2021-01.zip", 1, "")
        )
        assert d is not None and d.symbol == "BTCUSDT_210326"
        assert months_by_symbol([ListedObject(f"{MONTHLY_PREFIX}klines/X/1h/X-1h-2021-01.zip", 7, "")]) == {
            "X": {"2021-01": 7}
        }


class TestPaging:
    def test_marker_paging_over_fixture_pages(self) -> None:
        fetch = local_listing_fetcher(FIXTURES)
        res = list_prefix(fetch, f"{MONTHLY_PREFIX}fundingRate/")
        assert res.pages == 2 and len(res.objects) == 42 and fetch.hits == 2 and fetch.fetches == 0
        months = months_by_symbol(res.objects)
        assert months["SRMUSDT"] == {m: 1942 for m in ["2024-03", "2024-04", "2024-05", "2024-06", "2024-07"]}
        index, symbols = list_symbols(fetch, Dataset.KLINES)
        assert index.pages == 2 and "BTCUSDT_210326" in symbols and "FUNDONLYUSDT" in symbols and len(symbols) == 11
        empty = list_prefix(fetch, f"{MONTHLY_PREFIX}klines/FUNDONLYUSDT/1h/")
        assert empty.objects == () and empty.pages == 1

    def test_missing_page_is_an_error_offline(self) -> None:
        fetch = local_listing_fetcher(FIXTURES)
        with pytest.raises(ListingError, match="not in"):
            fetch(listing_url(f"{MONTHLY_PREFIX}markPriceKlines/"))

    def test_cache_fetches_once_and_refuses_unparseable_pages(self, tmp_path: Path) -> None:
        calls: list[str] = []

        def inner(url: str) -> bytes:
            calls.append(url)
            return REAL_PAGE if len(calls) == 1 else b"<broken"

        fetch = CachedListingFetcher(tmp_path / "2026-10-18", inner)
        url = listing_url(f"{MONTHLY_PREFIX}fundingRate/", max_keys=2)
        assert fetch(url) == REAL_PAGE and fetch(url) == REAL_PAGE and len(calls) == 1
        assert (tmp_path / "2026-10-18" / page_name(url)).is_file() and fetch.fetches == 1 and fetch.hits == 1
        with pytest.raises(ListingError):
            fetch(listing_url(f"{MONTHLY_PREFIX}klines/"))
        assert not (tmp_path / "2026-10-18" / "klines__k__start.xml").exists()


class TestExchangeInfo:
    def test_parse_fixture(self) -> None:
        info = parse_exchange_info((FIXTURES / "exchangeInfo.json").read_bytes(), fetched_utc="t")
        btc = info.get("BTCUSDT")
        assert btc is not None and btc.onboard_date_ms == 1_567_965_300_000 and btc.status == "TRADING"
        assert (
            btc.min_notional == Decimal("50") and btc.step_size == Decimal("0.001") and btc.tick_size == Decimal("0.10")
        )
        assert (
            btc.contract_type == "PERPETUAL" and btc.quote_asset == "USDT" and info.server_time_ms == 1_792_137_674_760
        )
        assert info.get("SRMUSDT") is None and len(info.symbols) == 3

    def test_parse_rejects_bad_documents(self) -> None:
        with pytest.raises(ExchangeInfoError):
            parse_exchange_info(b"[]", fetched_utc="t")
        with pytest.raises(ExchangeInfoError):
            parse_exchange_info(b"{", fetched_utc="t")
        with pytest.raises(ExchangeInfoError, match="duplicate"):
            parse_exchange_info(b'{"symbols": [{"symbol": "A"}, {"symbol": "A"}]}', fetched_utc="t")


class TestClassification:
    @pytest.mark.parametrize(
        ("symbol", "kind", "traded_as", "quote"),
        [
            ("BTCUSDT", KIND_PERPETUAL, "BTCUSDT", "USDT"),
            ("1000SHIBUSDT", KIND_PERPETUAL, "1000SHIBUSDT", "USDT"),
            ("BTCBUSD", KIND_PERPETUAL, "BTCBUSD", "BUSD"),
            ("ETHUSDC", KIND_PERPETUAL, "ETHUSDC", "USDC"),
            ("BTCUSD1", KIND_PERPETUAL, "BTCUSD1", "USD1"),
            ("BNXUSDTSETTLED", KIND_SETTLED, "BNXUSDT", "USDT"),
            ("AERGOUSDTSETTLEDSETTLED", KIND_SETTLED, "AERGOUSDT", "USDT"),
            ("ICPUSDT_SETTLED", KIND_SETTLED, "ICPUSDT", "USDT"),
            ("BTCUSDT_210326", KIND_DELIVERY, "BTCUSDT", "USDT"),
            ("BTCBUSD_210129", KIND_DELIVERY, "BTCBUSD", "BUSD"),
            ("WEIRD", KIND_PERPETUAL, "WEIRD", None),
        ],
    )
    def test_kinds_and_quotes(self, symbol: str, kind: str, traded_as: str, quote: str | None) -> None:
        cls = classify_symbol(symbol)
        assert (cls.kind, cls.traded_as, cls.quote_asset) == (kind, traded_as, quote)

    def test_exchange_info_quote_hint_wins(self) -> None:
        assert classify_symbol("WEIRD", "USDT").quote_asset == "USDT"

    def test_a_tradfi_perpetual_is_classified_by_the_contract_type(self) -> None:
        """E-48 (docs/decisions/h3_freeze.md D5): the stock / commodity perpetuals are a kind of their own."""
        cls = classify_symbol("AAPLUSDT", "USDT", CONTRACT_TYPE_TRADFI_PERPETUAL)
        assert (cls.kind, cls.traded_as, cls.quote_asset) == (KIND_TRADFI_PERPETUAL, "AAPLUSDT", "USDT")
        assert classify_symbol("AAPLUSDT").kind == KIND_PERPETUAL, "the name alone cannot tell"
        assert classify_symbol("AAPLUSDT", None, "PERPETUAL").kind == KIND_PERPETUAL
        assert classify_symbol("BTCUSDT_210326", None, CONTRACT_TYPE_TRADFI_PERPETUAL).kind == KIND_DELIVERY

    def test_previous_month(self) -> None:
        assert previous_month("2026-10") == "2026-09" and previous_month("2026-01") == "2025-12"
        with pytest.raises(ValueError):
            previous_month("2026-1")

    def test_vision_file_accepts_settled_names(self) -> None:
        assert (
            VisionFile("ICPUSDT_SETTLED", Dataset.KLINES, "1h", "2023-03").filename == "ICPUSDT_SETTLED-1h-2023-03.zip"
        )
        with pytest.raises(ValueError):
            VisionFile("BTC/USDT", Dataset.KLINES, "1h", "2023-03")


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("universe") / "symbol_universe.csv"
    rc = build_registry.main(
        [
            "--offline-dir",
            str(FIXTURES),
            "--listing-date",
            LISTING_DATE,
            "--exchange-info-file",
            str(FIXTURES / "exchangeInfo.json"),
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    return out


class TestBuildFromFixtures:
    def test_rows_and_header(self, built: Path) -> None:
        uni = read_universe_csv(built)
        assert uni.header["listing_date"] == LISTING_DATE and uni.header["listing_pages"].startswith("15 (")
        assert "exchangeInfo.json" in uni.header["exchange_info"] and uni.header["excluded"] == (
            "delivery=1, quote_BUSD=1, quote_USDC=1"
        )
        assert sorted(uni.rows) == [
            "BNXUSDT",
            "BNXUSDTSETTLED",
            "BTCUSDT",
            "ETHUSDT",
            "FUNDONLYUSDT",
            "ICPUSDT_SETTLED",
            "NEWUSDT",
            "SRMUSDT",
        ]
        btc = uni.get("BTCUSDT")
        assert btc.status == STATUS_ACTIVE and btc.kind == KIND_PERPETUAL and btc.base_asset == "BTC"
        assert (btc.klines_1h_first_month, btc.klines_1h_last_month, btc.klines_1h_months) == ("2026-07", "2026-09", 3)
        assert btc.onboard_date_ms == 1_567_965_300_000 and btc.min_notional == Decimal("50")
        assert (
            btc.step_size == Decimal("0.001") and btc.tick_size == Decimal("0.10") and btc.exchange_status == "TRADING"
        )
        srm = uni.get("SRMUSDT")
        assert (
            srm.status == STATUS_ENDED and srm.funding_last_month == "2024-07" and srm.klines_1h_last_month == "2024-05"
        )
        assert srm.onboard_date_ms is None and srm.min_notional is None and srm.exchange_status is None
        settled = uni.get("BNXUSDTSETTLED")
        assert settled.kind == KIND_SETTLED and settled.traded_as == "BNXUSDT" and settled.status == STATUS_ENDED
        assert uni.get("ICPUSDT_SETTLED").traded_as == "ICPUSDT" and uni.get("ICPUSDT_SETTLED").funding_months == 0
        new = uni.get("NEWUSDT")
        assert new.status == STATUS_ACTIVE and new.funding_first_month is None and new.first_month == "2026-09"
        fund_only = uni.get("FUNDONLYUSDT")
        assert (
            fund_only.klines_1h_months == 0 and fund_only.last_month == "2021-02" and fund_only.status == STATUS_ENDED
        )
        assert uni.symbols() == sorted(uni.rows) and uni.symbols(kinds=[KIND_PERPETUAL]) == [
            "BNXUSDT",
            "BTCUSDT",
            "ETHUSDT",
            "FUNDONLYUSDT",
            "NEWUSDT",
            "SRMUSDT",
        ]

    def test_rebuild_is_deterministic_up_to_the_timestamp(self, built: Path, tmp_path: Path) -> None:
        again = tmp_path / "again.csv"
        build_registry.main(
            ["--offline-dir", str(FIXTURES), "--listing-date", LISTING_DATE, "--no-exchange-info", "--out", str(again)]
        )
        strip = lambda p: [ln for ln in p.read_text().splitlines() if not ln.startswith("#")]  # noqa: E731
        a, b = strip(built), strip(again)
        assert len(a) == len(b) == 9
        # without exchangeInfo the listing-derived columns are identical and the exchange columns empty
        for la, lb in zip(a, b, strict=True):
            assert la.split(",")[:12] == lb.split(",")[:12]
        assert all(ln.endswith(",,,,,,") for ln in b[1:])
        assert "not fetched" in read_universe_csv(again).header["exchange_info"]

    def test_status_depends_on_listing_date(self) -> None:
        months = {"2024-05": 1}
        rows, excluded = build_universe({"XUSDT": months}, {}, listing_date="2024-06-15", exchange_info=None)
        assert rows[0].status == STATUS_ACTIVE and excluded == {}
        rows, _ = build_universe({"XUSDT": months}, {}, listing_date="2024-07-01", exchange_info=None)
        assert rows[0].status == STATUS_ENDED

    def test_a_tradfi_perpetual_row_is_built_written_read_and_refused(self, tmp_path: Path) -> None:
        """E-48 (D5): the fixture row — ``contractType`` ``TRADIFI_PERPETUAL`` in exchangeInfo — becomes kind
        ``tradfi_perpetual``; it round-trips through the CSV, a row written as ``perpetual`` with that contract type is
        read as ``tradfi_perpetual`` (the committed file's shape), ``symbols()`` leaves it out and the registry
        derivation refuses it."""
        doc = {
            "serverTime": 1,
            "symbols": [
                {
                    "symbol": "AAPLUSDT",
                    "pair": "AAPLUSDT",
                    "contractType": CONTRACT_TYPE_TRADFI_PERPETUAL,
                    "status": "TRADING",
                    "baseAsset": "AAPL",
                    "quoteAsset": "USDT",
                    "marginAsset": "USDT",
                    "onboardDate": 1775483400000,
                    "filters": [{"filterType": "MIN_NOTIONAL", "notional": "5"}],
                },
                {
                    "symbol": "XRPUSDT",
                    "pair": "XRPUSDT",
                    "contractType": "PERPETUAL",
                    "status": "TRADING",
                    "baseAsset": "XRP",
                    "quoteAsset": "USDT",
                    "marginAsset": "USDT",
                    "onboardDate": 1578000000000,
                    "filters": [],
                },
            ],
        }
        import json

        info = parse_exchange_info(json.dumps(doc).encode(), fetched_utc="t")
        months = {"2026-04": 1, "2026-09": 1}
        rows, excluded = build_universe(
            {"AAPLUSDT": months, "XRPUSDT": {"2020-01": 1, "2026-09": 1}},
            {"AAPLUSDT": months, "XRPUSDT": {"2020-01": 1, "2026-09": 1}},
            listing_date="2026-10-18",
            exchange_info=info,
        )
        assert excluded == {}
        by = {r.symbol: r for r in rows}
        assert by["AAPLUSDT"].kind == KIND_TRADFI_PERPETUAL and by["AAPLUSDT"].contract_type == "TRADIFI_PERPETUAL"
        assert by["AAPLUSDT"].status == STATUS_ACTIVE and by["XRPUSDT"].kind == KIND_PERPETUAL
        path = write_universe_csv(tmp_path / "u.csv", rows, {"listing_date": "2026-10-18"})
        uni = read_universe_csv(path)
        assert uni.rows == by and uni.symbols() == ["XRPUSDT"], "the default kinds leave the tradfi row out"
        assert uni.symbols(kinds=[KIND_TRADFI_PERPETUAL]) == ["AAPLUSDT"]
        # the committed file's shape: kind 'perpetual' with the contract type set is read as tradfi_perpetual
        text = path.read_text(encoding="utf-8").replace("AAPLUSDT,tradfi_perpetual,", "AAPLUSDT,perpetual,")
        assert "AAPLUSDT,perpetual," in text
        (tmp_path / "committed_shape.csv").write_text(text, encoding="utf-8")
        again = read_universe_csv(tmp_path / "committed_shape.csv")
        assert again.get("AAPLUSDT").kind == KIND_TRADFI_PERPETUAL and again.symbols() == ["XRPUSDT"]
        # the kind without the field is malformed
        bad = text.replace("AAPLUSDT,perpetual,", "AAPLUSDT,tradfi_perpetual,").replace(
            ",TRADIFI_PERPETUAL,", ",PERPETUAL,"
        )
        (tmp_path / "bad.csv").write_text(bad, encoding="utf-8")
        with pytest.raises(SymbolUniverseError, match="needs contract_type"):
            read_universe_csv(tmp_path / "bad.csv")
        # the universe loader refuses the symbol before any data is loaded
        with pytest.raises(UniverseRegistryError, match="TRADIFI_PERPETUAL"):
            registry_from_universe(uni, ["AAPLUSDT"])
        assert "XRPUSDT" in registry_from_universe(uni, ["XRPUSDT"])

    def test_csv_round_trip_and_malformed_rows(self, tmp_path: Path) -> None:
        rows, _ = build_universe(
            {"AUSDT": {"2024-05": 1}}, {"AUSDT": {"2024-05": 2}}, listing_date="2024-06-15", exchange_info=None
        )
        path = write_universe_csv(tmp_path / "u.csv", rows, {"listing_date": "2024-06-15"})
        assert read_universe_csv(path).rows == {"AUSDT": rows[0]}
        text = path.read_text()
        bad = tmp_path / "bad.csv"
        bad.write_text(text.replace("2024-05", "202405", 1))
        with pytest.raises(SymbolUniverseError, match="YYYY-MM"):
            read_universe_csv(bad)
        bad.write_text(text + text.splitlines()[-1] + "\n")
        with pytest.raises(SymbolUniverseError, match="duplicate"):
            read_universe_csv(bad)
        bad.write_text("symbol,kind\nA,perpetual\n")
        with pytest.raises(SymbolUniverseError, match="header"):
            read_universe_csv(bad)
        with pytest.raises(SymbolUniverseError, match="cannot read"):
            read_universe_csv(tmp_path / "missing.csv")
        with pytest.raises(SymbolUniverseError, match="one line"):
            write_universe_csv(tmp_path / "x.csv", rows, {"k": "a\nb"})


class TestCommittedUniverse:
    """``config/symbol_universe.csv`` as committed: built on the listing date recorded in its header."""

    def test_header_and_size(self) -> None:
        uni = read_universe_csv()
        assert uni.source_path == DEFAULT_UNIVERSE_PATH and set(uni.header) >= {
            "listing_source",
            "listing_date",
            "listing_pages",
            "generated_utc",
            "exchange_info",
            "rows",
            "excluded",
        }
        assert uni.header["listing_source"].startswith(LISTING_BASE_URL)
        assert len(uni) >= 850, "the proposal measured 901 USDT-quoted symbols with funding files on 2026-10-18"
        assert tuple(COLUMNS) == tuple(COLUMNS) and all(r.quote_asset == "USDT" for r in uni.rows.values())

    def test_consistent_with_symbol_registry(self) -> None:
        uni = read_universe_csv()
        reg = SymbolRegistry.load()
        for symbol in reg:
            row = uni.get(symbol)
            rec = reg.get(symbol)
            assert row.status == STATUS_ACTIVE and rec.delisted_after_ms is None
            if rec.rename_history:
                # E-46: the renamed names (klines stopped, funding continues) are absent from exchangeInfo and the
                # committed row carries the derived window (the first Vision file month), docs/DATA_NOTES.md §6
                assert row.onboard_date_ms is None and row.exchange_status is None
                assert rec.listed_from_ms == month_bounds_ms(row.first_month)[0], f"{symbol}: listed_from changed"
                continue
            assert row.onboard_date_ms == rec.listed_from_ms, f"{symbol}: exchangeInfo onboardDate changed"
            assert row.klines_1h_first_month is not None and row.klines_1h_first_month <= "2020-02"
            assert row.funding_first_month is not None and row.funding_first_month <= "2020-02"
            assert row.contract_type == "PERPETUAL" and row.min_notional is not None and row.step_size is not None

    def test_delisted_history_is_retained(self) -> None:
        uni = read_universe_csv()
        srm = uni.get("SRMUSDT")
        assert (
            srm.status == STATUS_ENDED and srm.funding_first_month == "2020-09" and srm.funding_last_month == "2024-07"
        )
        assert srm.klines_1h_last_month == "2024-05"
        assert any(r.kind == KIND_SETTLED for r in uni.rows.values()), "settled histories are rows too"

    def test_the_212_tradfi_perpetuals_are_excluded_and_list_after_every_run_window(self) -> None:
        """E-48 (docs/decisions/h3_freeze.md D5): the exclusion of docs/HYPOTHESIS_H3.md §1.1 is in the loader.

        None of the 212 stock and commodity perpetuals is admitted by ``symbols()``, by the screen's union or by the
        registry derivation; every one has its first kline and funding month in 2025-12 or later and its onboard date
        after the decision window (2021-02-01 → 2025-05-31), so the exclusion changes no run made before the freeze
        (recorded in docs/HYPOTHESIS_H3_ERRATA.md).
        """
        uni = read_universe_csv()
        tradfi = {s: r for s, r in uni.rows.items() if r.contract_type == CONTRACT_TYPE_TRADFI_PERPETUAL}
        assert len(tradfi) == 212
        assert all(r.kind == KIND_TRADFI_PERPETUAL for r in tradfi.values())
        assert not any(r.kind == KIND_TRADFI_PERPETUAL for s, r in uni.rows.items() if s not in tradfi)
        assert set(uni.symbols()).isdisjoint(tradfi) and set(uni.symbols(kinds=[KIND_TRADFI_PERPETUAL])) == set(tradfi)
        assert set(read_screen(DEFAULT_SCREEN_PATH)["union"]).isdisjoint(tradfi), "the 237-symbol union has none"
        for symbol, row in tradfi.items():
            assert row.klines_1h_first_month is not None and row.klines_1h_first_month >= "2025-12", symbol
            assert row.funding_first_month is not None and row.funding_first_month >= "2025-12", symbol
            assert row.onboard_date_ms is not None and row.onboard_date_ms > 1748735999999, symbol  # 2025-05-31
        for symbol in ("AAPLUSDT", "AMZNUSDT", min(tradfi)):
            with pytest.raises(UniverseRegistryError, match="TRADIFI_PERPETUAL"):
                registry_from_universe(uni, [symbol])
        with pytest.raises(UniverseRegistryError, match="TRADIFI_PERPETUAL"):
            registry_from_universe(uni, sorted(tradfi), base=SymbolRegistry.load())
