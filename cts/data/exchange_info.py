"""Public ``fapi/v1/exchangeInfo`` snapshot: contract type, status, onboard date, trading filters (E-42 item 6).

Read-only, unauthenticated, one request. The snapshot lists the contracts the exchange knows
*today* (trading, pending or settling); contracts delisted long ago are absent, so the point-in-time
universe comes from the Vision listing (:mod:`cts.data.vision_listing`) and this module only
decorates it with ``minNotional`` / ``stepSize`` / ``tickSize`` and the official ``onboardDate``.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

import certifi

EXCHANGE_INFO_URL: Final[str] = "https://fapi.binance.com/fapi/v1/exchangeInfo"


class ExchangeInfoError(RuntimeError):
    """The endpoint could not be fetched or the document is not an exchangeInfo payload."""


@dataclass(frozen=True, slots=True)
class ExchangeSymbol:
    symbol: str
    pair: str
    contract_type: str
    status: str
    base_asset: str
    quote_asset: str
    margin_asset: str
    onboard_date_ms: int | None
    delivery_date_ms: int | None
    min_notional: Decimal | None
    step_size: Decimal | None
    tick_size: Decimal | None
    price_precision: int | None
    quantity_precision: int | None


@dataclass(frozen=True, slots=True)
class ExchangeInfo:
    fetched_utc: str
    server_time_ms: int | None
    symbols: dict[str, ExchangeSymbol]

    def get(self, symbol: str) -> ExchangeSymbol | None:
        return self.symbols.get(symbol)


ExchangeInfoFetcher = Callable[[str], bytes]


def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=certifi.where())


def http_exchange_info_fetch(url: str = EXCHANGE_INFO_URL, timeout_s: float = 30.0) -> bytes:
    if url != EXCHANGE_INFO_URL:
        raise ExchangeInfoError(f"refusing to fetch anything but {EXCHANGE_INFO_URL}")
    req = urllib.request.Request(url, headers={"User-Agent": "cts-universe/0.1 (+E-42)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s, context=_ssl_context()) as resp:  # noqa: S310
            body: bytes = resp.read()
            return body
    except urllib.error.HTTPError as exc:
        raise ExchangeInfoError(f"HTTP {exc.code} for {url}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ExchangeInfoError(f"cannot fetch {url}: {exc}") from exc


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _int(value: object) -> int | None:
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def _filter(filters: list[dict[str, Any]], filter_type: str, field: str) -> Decimal | None:
    for f in filters:
        if f.get("filterType") == filter_type:
            return _decimal(f.get(field))
    return None


def parse_exchange_info(data: bytes, *, fetched_utc: str) -> ExchangeInfo:
    try:
        doc = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ExchangeInfoError(f"exchangeInfo is not JSON: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("symbols"), list):
        raise ExchangeInfoError("exchangeInfo has no 'symbols' list")
    symbols: dict[str, ExchangeSymbol] = {}
    for raw in doc["symbols"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("symbol"), str):
            raise ExchangeInfoError(f"malformed symbol entry: {raw!r}")
        raw_filters = raw.get("filters")
        filters: list[dict[str, Any]] = (
            [f for f in raw_filters if isinstance(f, dict)] if isinstance(raw_filters, list) else []
        )
        rec = ExchangeSymbol(
            symbol=raw["symbol"],
            pair=str(raw.get("pair", "")),
            contract_type=str(raw.get("contractType", "")),
            status=str(raw.get("status", "")),
            base_asset=str(raw.get("baseAsset", "")),
            quote_asset=str(raw.get("quoteAsset", "")),
            margin_asset=str(raw.get("marginAsset", "")),
            onboard_date_ms=_int(raw.get("onboardDate")),
            delivery_date_ms=_int(raw.get("deliveryDate")),
            min_notional=_filter(filters, "MIN_NOTIONAL", "notional"),
            step_size=_filter(filters, "LOT_SIZE", "stepSize"),
            tick_size=_filter(filters, "PRICE_FILTER", "tickSize"),
            price_precision=_int(raw.get("pricePrecision")),
            quantity_precision=_int(raw.get("quantityPrecision")),
        )
        if rec.symbol in symbols:
            raise ExchangeInfoError(f"duplicate symbol {rec.symbol} in exchangeInfo")
        symbols[rec.symbol] = rec
    return ExchangeInfo(fetched_utc=fetched_utc, server_time_ms=_int(doc.get("serverTime")), symbols=symbols)


__all__ = [
    "EXCHANGE_INFO_URL",
    "ExchangeInfo",
    "ExchangeInfoError",
    "ExchangeInfoFetcher",
    "ExchangeSymbol",
    "http_exchange_info_fetch",
    "parse_exchange_info",
]
