"""Regenerate the synthetic Binance Vision *listing* fixtures (E-42; no network).

Run from the repository root::

    uv run python tests/fixtures/listing/make_fixtures.py

The pages imitate the real ``ListBucketResult`` XML of
``https://s3-ap-northeast-1.amazonaws.com/data.binance.vision`` as observed on 2026-10-18 (same
element names and namespace, ``.CHECKSUM`` siblings after every ZIP, marker paging without
``NextMarker`` for key listings and with it for delimiter listings). Symbols and months are invented
so the fixture stays small; ``listing_date`` for the expected statuses is 2026-10-18.

Symbols
-------
BTCUSDT, ETHUSDT       klines 1h and funding 2026-07 → 2026-09 → ``active``; in exchangeInfo
BNXUSDT                2026-08 → 2026-09 → active, relisted name (in exchangeInfo)
BNXUSDTSETTLED         klines 2022-11 → 2023-01, funding the same → ``settled``, traded_as BNXUSDT, ended
ICPUSDT_SETTLED        klines 2023-03 only, no funding → settled (underscore form), ended
SRMUSDT                klines 2024-03 → 2024-05, funding 2024-03 → 2024-07 → ended (funding outlives klines)
NEWUSDT                klines 2026-09 only, no funding file yet → active, funding columns empty
FUNDONLYUSDT           funding 2021-01 → 2021-02, no 1h klines → row with empty klines columns, ended
BTCBUSD                2026-08 → 2026-09 → excluded (quote BUSD)
ETHUSDC                2026-09 → excluded (quote USDC)
BTCUSDT_210326         klines 2021-01 → 2021-03 → excluded (delivery contract)

The funding key listing is split into two pages after the 7th key (``IsTruncated`` + marker = last
key); the klines symbol index is split into two delimiter pages with ``NextMarker``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.core.time import month_range  # noqa: E402
from cts.data.vision_listing import MONTHLY_PREFIX, listing_url, page_name  # noqa: E402

LISTING_DATE = "2026-10-18"

KLINES_1H: dict[str, list[str]] = {
    "BTCUSDT": month_range("2026-07", "2026-09"),
    "ETHUSDT": month_range("2026-07", "2026-09"),
    "BNXUSDT": month_range("2026-08", "2026-09"),
    "BNXUSDTSETTLED": month_range("2022-11", "2023-01"),
    "ICPUSDT_SETTLED": ["2023-03"],
    "SRMUSDT": month_range("2024-03", "2024-05"),
    "NEWUSDT": ["2026-09"],
    "BTCBUSD": month_range("2026-08", "2026-09"),
    "ETHUSDC": ["2026-09"],
    "BTCUSDT_210326": month_range("2021-01", "2021-03"),
}
FUNDING: dict[str, list[str]] = {
    "BTCUSDT": month_range("2026-07", "2026-09"),
    "ETHUSDT": month_range("2026-07", "2026-09"),
    "BNXUSDT": month_range("2026-08", "2026-09"),
    "BNXUSDTSETTLED": month_range("2022-11", "2023-01"),
    "SRMUSDT": month_range("2024-03", "2024-07"),
    "FUNDONLYUSDT": month_range("2021-01", "2021-02"),
    "BTCBUSD": month_range("2026-08", "2026-09"),
    "ETHUSDC": ["2026-09"],
}
INDEX_SYMBOLS = sorted(set(KLINES_1H) | {"FUNDONLYUSDT"})  # FUNDONLYUSDT has a klines dir but no 1h files

HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'


def _contents(key: str, size: int) -> str:
    return (
        f"<Contents><Key>{key}</Key><LastModified>2026-10-01T07:43:20.000Z</LastModified>"
        f"<ETag>&quot;952c278edaad129208371e0a5805f92b&quot;</ETag><Size>{size}</Size>"
        f"<StorageClass>STANDARD</StorageClass></Contents>"
    )


def _page(prefix: str, marker: str, keys: list[tuple[str, int]], *, truncated: bool) -> str:
    body = "".join(_contents(k, s) for k, s in keys)
    return (
        f"{HEAD}<Name>data.binance.vision</Name><Prefix>{prefix}</Prefix><Marker>{marker}</Marker>"
        f"<MaxKeys>1000</MaxKeys><IsTruncated>{'true' if truncated else 'false'}</IsTruncated>"
        f"{body}</ListBucketResult>\n"
    )


def _delimiter_page(prefix: str, marker: str, prefixes: list[str], *, next_marker: str | None) -> str:
    nm = f"<NextMarker>{next_marker}</NextMarker>" if next_marker else ""
    body = "".join(f"<CommonPrefixes><Prefix>{p}</Prefix></CommonPrefixes>" for p in prefixes)
    return (
        f"{HEAD}<Name>data.binance.vision</Name><Prefix>{prefix}</Prefix><Marker>{marker}</Marker>{nm}"
        f"<MaxKeys>1000</MaxKeys><Delimiter>/</Delimiter>"
        f"<IsTruncated>{'true' if next_marker else 'false'}</IsTruncated>"
        f"{body}</ListBucketResult>\n"
    )


def _write(url: str, text: str) -> None:
    (HERE / page_name(url)).write_text(text, encoding="utf-8")


def _zip_and_checksum(key: str, size: int) -> list[tuple[str, int]]:
    return [(key, size), (key + ".CHECKSUM", 97)]


def main() -> None:
    for old in HERE.glob("*.xml"):
        old.unlink()

    # funding: one key listing, split in two pages after 7 keys (marker = last key of page 1)
    prefix = f"{MONTHLY_PREFIX}fundingRate/"
    keys: list[tuple[str, int]] = []
    for symbol in sorted(FUNDING):
        for month in FUNDING[symbol]:
            keys += _zip_and_checksum(f"{prefix}{symbol}/{symbol}-fundingRate-{month}.zip", 1942)
    first, rest = keys[:7], keys[7:]
    _write(listing_url(prefix), _page(prefix, "", first, truncated=True))
    _write(listing_url(prefix, marker=first[-1][0]), _page(prefix, first[-1][0], rest, truncated=False))

    # klines symbol index: delimiter listing in two pages with NextMarker
    prefix = f"{MONTHLY_PREFIX}klines/"
    dirs = [f"{prefix}{s}/" for s in INDEX_SYMBOLS]
    cut = 4
    _write(listing_url(prefix, delimiter="/"), _delimiter_page(prefix, "", dirs[:cut], next_marker=dirs[cut - 1]))
    _write(
        listing_url(prefix, marker=dirs[cut - 1], delimiter="/"),
        _delimiter_page(prefix, dirs[cut - 1], dirs[cut:], next_marker=None),
    )

    # klines 1h per symbol: one page each (FUNDONLYUSDT: an empty page)
    for symbol in INDEX_SYMBOLS:
        sp = f"{prefix}{symbol}/1h/"
        keys = []
        for month in KLINES_1H.get(symbol, []):
            keys += _zip_and_checksum(f"{sp}{symbol}-1h-{month}.zip", 25925)
        _write(listing_url(sp), _page(sp, "", keys, truncated=False))

    # exchangeInfo: the shape of the real document, three symbols
    def sym(name: str, onboard: int, status: str, notional: str, step: str, tick: str) -> dict[str, object]:
        return {
            "symbol": name,
            "pair": name,
            "contractType": "PERPETUAL",
            "deliveryDate": 4133404800000,
            "onboardDate": onboard,
            "status": status,
            "baseAsset": name.removesuffix("USDT"),
            "quoteAsset": "USDT",
            "marginAsset": "USDT",
            "pricePrecision": 2,
            "quantityPrecision": 3,
            "filters": [
                {"tickSize": tick, "filterType": "PRICE_FILTER", "minPrice": "556.80", "maxPrice": "4529764"},
                {"minQty": step, "maxQty": "1000", "filterType": "LOT_SIZE", "stepSize": step},
                {"filterType": "MIN_NOTIONAL", "notional": notional},
            ],
        }

    info = {
        "timezone": "UTC",
        "serverTime": 1792137674760,
        "futuresType": "U_MARGINED",
        "rateLimits": [],
        "exchangeFilters": [],
        "assets": [],
        "symbols": [
            sym("BTCUSDT", 1567965300000, "TRADING", "50", "0.001", "0.10"),
            sym("ETHUSDT", 1574840700000, "TRADING", "5", "0.001", "0.01"),
            sym("BNXUSDT", 1677000000000, "TRADING", "5", "0.1", "0.001"),
        ],
    }
    (HERE / "exchangeInfo.json").write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(list(HERE.glob('*.xml')))} pages and exchangeInfo.json to {HERE}")


if __name__ == "__main__":
    main()
