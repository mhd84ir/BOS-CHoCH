"""Build ``config/symbol_universe.csv`` from the Binance Vision bucket listing (E-42 item 1, proposal §4, §6).

Usage (from the repository root)::

    uv run python scripts/build_symbol_registry.py        # live listing, cached under data/raw/listing/<date>
    uv run python scripts/build_symbol_registry.py --offline-dir tests/fixtures/listing --listing-date 2026-10-18 \\
        --exchange-info-file tests/fixtures/listing/exchangeInfo.json --out /tmp/universe.csv

Three listings are paged (``max-keys=1000``, marker paging): every key under ``monthly/fundingRate/``,
the symbol index under ``monthly/klines/`` (delimiter ``/``) and, per symbol, the keys under
``monthly/klines/<SYMBOL>/1h/``. Each page is cached by its query under ``<cache-dir>/<listing-date>/``
so a second run on the same day is offline, and a cache directory doubles as a test fixture. The public
``fapi/v1/exchangeInfo`` snapshot is fetched once (cached beside the pages) for ``minNotional``,
``stepSize``, ``tickSize``, ``onboardDate``, status and contract type; when it is unreachable those
columns stay empty and the header says so.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.data.binance_vision import Dataset, utc_now_iso  # noqa: E402
from cts.data.exchange_info import (  # noqa: E402
    EXCHANGE_INFO_URL,
    ExchangeInfo,
    ExchangeInfoError,
    http_exchange_info_fetch,
    parse_exchange_info,
)
from cts.data.symbol_universe import (  # noqa: E402
    DEFAULT_UNIVERSE_PATH,
    KIND_SETTLED,
    KIND_TRADFI_PERPETUAL,
    STATUS_ACTIVE,
    build_universe,
    write_universe_csv,
)
from cts.data.vision_listing import (  # noqa: E402
    LISTING_BASE_URL,
    MONTHLY_PREFIX,
    CachedListingFetcher,
    KeepAliveListingFetcher,
    ListingFetcher,
    list_prefix,
    list_symbols,
    local_listing_fetcher,
    months_by_symbol,
)

Logger = Callable[[str], None]
EXCHANGE_INFO_CACHE_NAME = "exchangeInfo.json"


def load_exchange_info(
    cache_path: Path | None,
    *,
    fetch: Callable[[], bytes] | None,
    log: Logger,
) -> tuple[ExchangeInfo | None, str]:
    """``(snapshot or None, one-line provenance for the header)``; a cached copy wins, a failure is reported."""
    if cache_path is not None and cache_path.is_file():
        fetched = dt.datetime.fromtimestamp(cache_path.stat().st_mtime, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        info = parse_exchange_info(cache_path.read_bytes(), fetched_utc=fetched)
        return (
            info,
            f"{EXCHANGE_INFO_URL} cached copy {cache_path.name} (fetched {fetched}, {len(info.symbols)} symbols)",
        )
    if fetch is None:
        return None, "not fetched (--no-exchange-info)"
    try:
        body = fetch()
    except ExchangeInfoError as exc:
        log(f"exchangeInfo not reachable: {exc}")
        return None, f"{EXCHANGE_INFO_URL} NOT REACHABLE ({exc}); minNotional/stepSize/tickSize left empty"
    fetched = utc_now_iso()
    info = parse_exchange_info(body, fetched_utc=fetched)
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(body)
    return info, (
        f"{EXCHANGE_INFO_URL} fetched {fetched} serverTime={info.server_time_ms} ({len(info.symbols)} symbols)"
    )


def build(
    *,
    fetch: ListingFetcher,
    listing_date: str,
    exchange_info: ExchangeInfo | None,
    exchange_info_note: str,
    out: Path,
    workers: int = 1,
    log: Logger = print,
) -> Path:
    funding_listing = list_prefix(fetch, f"{MONTHLY_PREFIX}{Dataset.FUNDING_RATE}/")
    funding = months_by_symbol(funding_listing.objects)
    log(f"fundingRate: {len(funding_listing.objects)} keys, {len(funding)} symbols, {funding_listing.pages} pages")

    index_listing, symbols = list_symbols(fetch, Dataset.KLINES)
    log(f"klines symbol index: {len(symbols)} symbols, {index_listing.pages} pages")
    klines: dict[str, dict[str, int]] = {}
    symbol_pages = 0

    def one(symbol: str) -> tuple[str, dict[str, int], int]:
        res = list_prefix(fetch, f"{MONTHLY_PREFIX}{Dataset.KLINES}/{symbol}/1h/")
        return symbol, months_by_symbol(res.objects).get(symbol, {}), res.pages

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, (symbol, months, n_pages) in enumerate(pool.map(one, symbols), start=1):
            symbol_pages += n_pages
            if months:
                klines[symbol] = months
            if i % 100 == 0 or i == len(symbols):
                log(f"klines 1h listings: {i}/{len(symbols)} symbols")
    pages = funding_listing.pages + index_listing.pages + symbol_pages

    rows, excluded = build_universe(klines, funding, listing_date=listing_date, exchange_info=exchange_info)
    active = sum(1 for r in rows if r.status == STATUS_ACTIVE)
    settled = sum(1 for r in rows if r.kind == KIND_SETTLED)
    header = {
        "file": "config/symbol_universe.csv: point-in-time USDT perpetual universe from the Vision listing (E-42)",
        "listing_source": (
            f"{LISTING_BASE_URL}?prefix={MONTHLY_PREFIX}{{fundingRate/, klines/ (delimiter), klines/<SYMBOL>/1h/}}"
        ),
        "listing_date": listing_date,
        "listing_pages": (
            f"{pages} (fundingRate {funding_listing.pages}, klines index {index_listing.pages}, "
            f"klines 1h per symbol {symbol_pages} over {len(symbols)} symbols)"
        ),
        "generated_utc": utc_now_iso(),
        "exchange_info": exchange_info_note,
        "rows": f"{len(rows)} USDT-quoted ({active} active, {len(rows) - active} ended; {settled} settled histories)",
        "excluded": ", ".join(f"{k}={v}" for k, v in excluded.items()) or "none",
        "status_rule": (
            "active when the last fundingRate file month (klines/1h month for rows without funding files) >= "
            "the month before listing_date (monthly files for month M appear early in M+1); otherwise ended "
            "(delisted or renamed). klines/1h files continue after delisting with zero-volume placeholder bars "
            "(klines_after_funding counts those months)"
        ),
    }
    write_universe_csv(out, rows, header)
    tradfi = sum(1 for r in rows if r.kind == KIND_TRADFI_PERPETUAL)
    log(
        f"{out}: {len(rows)} rows ({active} active; {tradfi} tradfi_perpetual, never universe candidates), "
        f"{pages} listing pages, excluded {excluded}"
    )
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listing-date", default=None, help="UTC date YYYY-MM-DD of the listing (default: today)")
    parser.add_argument("--cache-dir", type=Path, default=Path("data") / "raw" / "listing")
    parser.add_argument("--offline-dir", type=Path, default=None, help="serve listing pages from here only")
    parser.add_argument("--exchange-info-file", type=Path, default=None, help="use this exchangeInfo JSON")
    parser.add_argument("--no-exchange-info", action="store_true", help="do not fetch fapi/v1/exchangeInfo")
    parser.add_argument("--out", type=Path, default=DEFAULT_UNIVERSE_PATH)
    parser.add_argument("--workers", type=int, default=1, help="parallel per-symbol listings (threads)")
    args = parser.parse_args(argv)

    listing_date = args.listing_date or dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    if args.offline_dir is not None:
        fetch: ListingFetcher = local_listing_fetcher(args.offline_dir)
        cache_root = args.offline_dir
    else:
        fetch = CachedListingFetcher(args.cache_dir / listing_date, KeepAliveListingFetcher())
        cache_root = args.cache_dir / listing_date
    if args.exchange_info_file is not None:
        exchange_info, note = load_exchange_info(args.exchange_info_file, fetch=None, log=print)
    elif args.no_exchange_info or args.offline_dir is not None:
        exchange_info, note = None, "not fetched"
    else:
        exchange_info, note = load_exchange_info(
            cache_root / EXCHANGE_INFO_CACHE_NAME, fetch=http_exchange_info_fetch, log=print
        )
    build(
        fetch=fetch,
        listing_date=listing_date,
        exchange_info=exchange_info,
        exchange_info_note=note,
        out=args.out,
        workers=args.workers,
    )
    if isinstance(fetch, CachedListingFetcher):
        print(f"listing pages: {fetch.fetches} fetched, {fetch.hits} from cache")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
