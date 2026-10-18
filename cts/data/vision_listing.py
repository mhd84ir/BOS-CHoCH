"""Binance Vision bucket listing: which monthly files exist for which symbol (E-42, proposal §4, §6).

The bulk-data site is an S3 bucket whose public listing endpoint is::

    https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=<prefix>&max-keys=1000[&marker=<key>][&delimiter=/]

Every page is a ``ListBucketResult`` XML document: ``<Contents>`` entries (key, size,
last-modified) and, with a delimiter, ``<CommonPrefixes>`` (the "directories"). A truncated page
carries ``IsTruncated=true``; the next page starts after ``NextMarker`` when S3 sends one (it does so
only with a delimiter) and otherwise after the last key of the page (marker paging, verified
2026-10-18).

Monthly file keys have the layout of :mod:`cts.data.binance_vision`::

    data/futures/um/monthly/klines/<SYMBOL>/<interval>/<SYMBOL>-<interval>-<YYYY-MM>.zip[.CHECKSUM]
    data/futures/um/monthly/fundingRate/<SYMBOL>/<SYMBOL>-fundingRate-<YYYY-MM>.zip[.CHECKSUM]

so the first and last month with a file is a point-in-time record of when a symbol had a market —
delisted symbols keep their files (proposal §4). Pages are cached on disk under a listing date
(``data/raw/listing/<YYYY-MM-DD>/``) and served from fixture directories in tests; the file name of a
page is a function of its query (:func:`page_name`), so a cache is also a fixture.
"""

from __future__ import annotations

import http.client
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import certifi

from cts.data.binance_vision import Dataset

LISTING_BASE_URL: Final[str] = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
MONTHLY_PREFIX: Final[str] = "data/futures/um/monthly/"
S3_NS: Final[str] = "{http://s3.amazonaws.com/doc/2006-03-01/}"
DEFAULT_MAX_KEYS: Final[int] = 1000

_MONTHLY_KEY_RE: Final[re.Pattern[str]] = re.compile(
    r"^data/futures/um/monthly/(?P<dataset>klines|markPriceKlines|fundingRate)/(?P<symbol>[^/]+)/"
    r"(?:(?P<interval>[^/]+)/)?(?P=symbol)-(?P<tag>[^-]+)-(?P<month>\d{4}-\d{2})\.zip$"
)


class ListingError(RuntimeError):
    """Transport failure or a page that is not a ``ListBucketResult``."""


# --------------------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ListedObject:
    key: str
    size: int
    last_modified: str


@dataclass(frozen=True, slots=True)
class ListingPage:
    prefix: str
    marker: str
    delimiter: str | None
    is_truncated: bool
    next_marker: str | None
    objects: tuple[ListedObject, ...]
    common_prefixes: tuple[str, ...]

    @property
    def continuation_marker(self) -> str | None:
        """Where the next page starts, or ``None`` on the last page (S3 marker paging)."""
        if not self.is_truncated:
            return None
        if self.next_marker:
            return self.next_marker
        if self.objects:
            return self.objects[-1].key
        if self.common_prefixes:
            return self.common_prefixes[-1]
        raise ListingError("truncated page without objects, prefixes or NextMarker")


def listing_url(
    prefix: str, *, marker: str | None = None, delimiter: str | None = None, max_keys: int = DEFAULT_MAX_KEYS
) -> str:
    params: list[tuple[str, str]] = [("prefix", prefix), ("max-keys", str(max_keys))]
    if delimiter:
        params.append(("delimiter", delimiter))
    if marker:
        params.append(("marker", marker))
    return LISTING_BASE_URL + "?" + urllib.parse.urlencode(params, safe="/")


def listing_query(url: str) -> dict[str, str]:
    """The query of a listing URL as a dict (``prefix``, ``max-keys``, ``delimiter``, ``marker``)."""
    base, _, query = url.partition("?")
    if base != LISTING_BASE_URL:
        raise ListingError(f"not a listing URL: {url}")
    return {k: v[-1] for k, v in urllib.parse.parse_qs(query, keep_blank_values=True).items()}


def _slug(text: str) -> str:
    text = text.removeprefix(MONTHLY_PREFIX)
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "root"


def page_name(url: str) -> str:
    """Deterministic file name of a listing page: ``<prefix slug>__<k|d>__<marker slug or start>.xml``."""
    q = listing_query(url)
    kind = "d" if q.get("delimiter") else "k"
    marker = q.get("marker", "")
    return f"{_slug(q.get('prefix', ''))}__{kind}__{_slug(marker) if marker else 'start'}.xml"


def _text(elem: ET.Element, tag: str) -> str:
    child = elem.find(S3_NS + tag)
    return (child.text or "") if child is not None else ""


def parse_listing_page(xml: bytes) -> ListingPage:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ListingError(f"listing page is not XML: {exc}") from exc
    if root.tag != S3_NS + "ListBucketResult":
        raise ListingError(f"unexpected root element {root.tag!r}")
    objects: list[ListedObject] = []
    for item in root.findall(S3_NS + "Contents"):
        key = _text(item, "Key")
        if not key:
            raise ListingError("Contents entry without a Key")
        size_text = _text(item, "Size")
        objects.append(ListedObject(key, int(size_text) if size_text else 0, _text(item, "LastModified")))
    prefixes = tuple(_text(cp, "Prefix") for cp in root.findall(S3_NS + "CommonPrefixes"))
    delimiter = _text(root, "Delimiter") or None
    return ListingPage(
        prefix=_text(root, "Prefix"),
        marker=_text(root, "Marker"),
        delimiter=delimiter,
        is_truncated=_text(root, "IsTruncated").strip().lower() == "true",
        next_marker=_text(root, "NextMarker") or None,
        objects=tuple(objects),
        common_prefixes=prefixes,
    )


# --------------------------------------------------------------------------------------
# fetching: network, disk cache, fixtures
# --------------------------------------------------------------------------------------

ListingFetcher = Callable[[str], bytes]
"""Return the XML body of a listing URL; raise :class:`ListingError` when it cannot."""


def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=certifi.where())


def http_listing_fetch(
    url: str, timeout_s: float = 60.0, retries: int = 3, sleep: Callable[[float], None] = time.sleep
) -> bytes:
    """GET a listing page (only under :data:`LISTING_BASE_URL`), with exponential backoff on transport errors."""
    if not url.startswith(LISTING_BASE_URL + "?"):
        raise ListingError(f"refusing to fetch outside {LISTING_BASE_URL}: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "cts-listing/0.1 (+E-42)"})
    delay = 1.0
    for attempt in range(1, max(1, retries) + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_s, context=_ssl_context()) as resp:  # noqa: S310
                body: bytes = resp.read()
                return body
        except urllib.error.HTTPError as exc:
            raise ListingError(f"HTTP {exc.code} for {url}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt >= max(1, retries):
                raise ListingError(f"cannot fetch {url}: {exc}") from exc
            sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")


class KeepAliveListingFetcher:
    """:func:`http_listing_fetch` over a persistent connection (one per thread), with the same retry policy."""

    def __init__(
        self,
        timeout_s: float = 60.0,
        retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
        connection_factory: Callable[[str], http.client.HTTPSConnection] | None = None,
    ) -> None:
        self.timeout_s = timeout_s
        self.retries = retries
        self.sleep = sleep
        self._factory = connection_factory or (
            lambda host: http.client.HTTPSConnection(host, timeout=timeout_s, context=_ssl_context())
        )
        self._local = threading.local()

    def _connection(self) -> http.client.HTTPSConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._factory(urllib.parse.urlsplit(LISTING_BASE_URL).hostname or "")
            self._local.conn = conn
        assert isinstance(conn, http.client.HTTPSConnection)
        return conn

    def _drop(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            finally:
                self._local.conn = None

    def __call__(self, url: str) -> bytes:
        if not url.startswith(LISTING_BASE_URL + "?"):
            raise ListingError(f"refusing to fetch outside {LISTING_BASE_URL}: {url}")
        path = url[len(LISTING_BASE_URL.rsplit("/", 1)[0]) :]  # "/data.binance.vision?..."
        delay = 1.0
        for attempt in range(1, max(1, self.retries) + 1):
            conn = self._connection()
            try:
                conn.request("GET", path, headers={"User-Agent": "cts-listing/0.1 (+E-42)"})
                resp = conn.getresponse()
                body = resp.read()
            except (http.client.HTTPException, TimeoutError, OSError) as exc:
                self._drop()
                if attempt >= max(1, self.retries):
                    raise ListingError(f"cannot fetch {url}: {exc}") from exc
                self.sleep(delay)
                delay *= 2
                continue
            if resp.status != 200:
                raise ListingError(f"HTTP {resp.status} for {url}")
            return body
        raise AssertionError("unreachable")


class CachedListingFetcher:
    """Serve pages from ``cache_dir`` (by :func:`page_name`) and fetch the missing ones through ``inner``.

    Pages are immutable for a given listing date, so the cache directory should be named after that
    date; a cache directory is also a complete fixture for an offline rebuild.
    """

    def __init__(self, cache_dir: str | Path, inner: ListingFetcher | None = http_listing_fetch) -> None:
        self.cache_dir = Path(cache_dir)
        self.inner = inner
        self.hits = 0
        self.fetches = 0
        self._lock = threading.Lock()

    def __call__(self, url: str) -> bytes:
        path = self.cache_dir / page_name(url)
        if path.is_file():
            with self._lock:
                self.hits += 1
            return path.read_bytes()
        if self.inner is None:
            raise ListingError(f"listing page not in {self.cache_dir}: {page_name(url)} ({url})")
        body = self.inner(url)
        parse_listing_page(body)  # never cache a page that does not parse
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".{threading.get_ident()}.tmp")
        tmp.write_bytes(body)
        tmp.replace(path)
        with self._lock:
            self.fetches += 1
        return body


def local_listing_fetcher(directory: str | Path) -> CachedListingFetcher:
    """Pages from ``directory`` only (tests, offline rebuilds); a missing page is an error, never a fetch."""
    return CachedListingFetcher(directory, inner=None)


# --------------------------------------------------------------------------------------
# paging
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ListingResult:
    prefix: str
    delimiter: str | None
    objects: tuple[ListedObject, ...]
    common_prefixes: tuple[str, ...]
    pages: int


def list_prefix(
    fetch: ListingFetcher,
    prefix: str,
    *,
    delimiter: str | None = None,
    max_keys: int = DEFAULT_MAX_KEYS,
    max_pages: int = 10_000,
) -> ListingResult:
    """Every object (and common prefix) under ``prefix``, following marker paging to the end."""
    objects: list[ListedObject] = []
    prefixes: list[str] = []
    marker: str | None = None
    pages = 0
    while True:
        page = parse_listing_page(fetch(listing_url(prefix, marker=marker, delimiter=delimiter, max_keys=max_keys)))
        pages += 1
        objects.extend(page.objects)
        prefixes.extend(page.common_prefixes)
        marker = page.continuation_marker
        if marker is None:
            break
        if pages >= max_pages:
            raise ListingError(f"{prefix}: more than {max_pages} pages")
    return ListingResult(prefix, delimiter, tuple(objects), tuple(prefixes), pages)


def list_symbols(fetch: ListingFetcher, dataset: Dataset) -> tuple[ListingResult, tuple[str, ...]]:
    """Symbol "directories" under ``monthly/<dataset>/`` (one delimiter listing, a few pages)."""
    result = list_prefix(fetch, f"{MONTHLY_PREFIX}{dataset}/", delimiter="/")
    symbols = tuple(sorted(p.removeprefix(result.prefix).rstrip("/") for p in result.common_prefixes))
    return result, symbols


# --------------------------------------------------------------------------------------
# keys → months per symbol
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MonthlyKey:
    dataset: Dataset
    symbol: str
    interval: str | None
    month: str
    size: int


def parse_monthly_key(obj: ListedObject) -> MonthlyKey | None:
    """``MonthlyKey`` for a monthly ZIP key; ``None`` for ``.CHECKSUM`` siblings and anything else."""
    m = _MONTHLY_KEY_RE.match(obj.key)
    if not m:
        return None
    dataset = Dataset(m.group("dataset"))
    interval = m.group("interval")
    tag = m.group("tag")
    if dataset == Dataset.FUNDING_RATE:
        if interval is not None or tag != "fundingRate":
            return None
    elif interval is None or tag != interval:
        return None
    return MonthlyKey(dataset, m.group("symbol"), interval, m.group("month"), obj.size)


def months_by_symbol(objects: Iterable[ListedObject]) -> dict[str, dict[str, int]]:
    """``{symbol: {month: zip size}}`` from monthly ZIP keys (checksum files ignored)."""
    out: dict[str, dict[str, int]] = {}
    for obj in objects:
        key = parse_monthly_key(obj)
        if key is None:
            continue
        out.setdefault(key.symbol, {})[key.month] = key.size
    return out


def month_span(months: Mapping[str, int]) -> tuple[str, str, int]:
    """``(first month, last month, number of months with a file)``."""
    if not months:
        raise ValueError("no months")
    keys = sorted(months)
    return keys[0], keys[-1], len(keys)


__all__ = [
    "DEFAULT_MAX_KEYS",
    "LISTING_BASE_URL",
    "MONTHLY_PREFIX",
    "CachedListingFetcher",
    "KeepAliveListingFetcher",
    "ListedObject",
    "ListingError",
    "ListingFetcher",
    "ListingPage",
    "ListingResult",
    "MonthlyKey",
    "http_listing_fetch",
    "list_prefix",
    "list_symbols",
    "listing_query",
    "listing_url",
    "local_listing_fetcher",
    "month_span",
    "months_by_symbol",
    "page_name",
    "parse_listing_page",
    "parse_monthly_key",
]
