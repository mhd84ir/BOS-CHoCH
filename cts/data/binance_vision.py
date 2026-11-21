"""Binance Vision bulk data: file layout, checksummed downloads, manifest, CSV reading (plan E-09, F.2–F.4).

Layout, verified against ``data.binance.vision`` on 2026-10-15::

    .../data/futures/um/{monthly,daily}/klines/<SYMBOL>/<interval>/<SYMBOL>-<interval>-<period>.zip
    .../data/futures/um/{monthly,daily}/markPriceKlines/<SYMBOL>/<interval>/<SYMBOL>-<interval>-<period>.zip
    .../data/futures/um/monthly/fundingRate/<SYMBOL>/<SYMBOL>-fundingRate-<YYYY-MM>.zip

``period`` is ``YYYY-MM`` (monthly) or ``YYYY-MM-DD`` (daily). Every ZIP has a
sibling ``.CHECKSUM`` containing ``<sha256>  <filename>``. Monthly files appear
a few days after month end and daily files the next day; ``fundingRate`` has
no daily files. BTCUSDT klines, mark-price klines and funding exist from
2020-01. Files from 2020 carry no header row, recent files do, so the header
is detected per file (plan F.4 item 2). A missing object returns HTTP 404
with an XML body: status codes, never bodies, decide.

Provenance: every download attempt is recorded in ``state/manifest.db`` with
URL, size, sha256, time and status (``ok`` / ``failed`` / ``missing``); the
checksum must match before anything is written (plan F.4 item 1), with three
attempts before ``failed``.

No file whose period ends after the test split's end is requested, read from the
cache or recorded (E-72, :func:`download`; ``cts.backtest.splits.require_before_forward``):
a bar after it belongs to no split. The 2026-10 monthly files hold days after 2026-10-15,
so they are refused, as is every daily file from 2026-10-16.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import http.client
import io
import re
import sqlite3
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

import certifi
import polars as pl

from cts.backtest.splits import require_before_forward
from cts.core.time import INTERVAL_MS, day_bounds_ms, days_in_month, month_bounds_ms

BASE_URL: Final[str] = "https://data.binance.vision/data/futures/um"
EXCHANGE: Final[str] = "binance"
MARKET_TYPE: Final[str] = "futures_um"

STATUS_OK: Final[str] = "ok"
STATUS_FAILED: Final[str] = "failed"
STATUS_MISSING: Final[str] = "missing"

_MONTH_RE: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}$")
_DAY_RE: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-fA-F]{64}$")


class VisionError(RuntimeError):
    """Transport or layout failure talking to Binance Vision."""


class Dataset(StrEnum):
    KLINES = "klines"
    MARK_PRICE_KLINES = "markPriceKlines"
    FUNDING_RATE = "fundingRate"


KLINE_DATASETS: Final[frozenset[Dataset]] = frozenset({Dataset.KLINES, Dataset.MARK_PRICE_KLINES})


def utc_now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------------------
# file identity
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VisionFile:
    """One ZIP on Binance Vision (``futures/um``)."""

    symbol: str
    dataset: Dataset
    interval: str | None
    period: str

    def __post_init__(self) -> None:
        if not self.symbol or not self.symbol.replace("_", "").isalnum():
            raise ValueError(f"bad symbol {self.symbol!r}")  # Vision names: alphanumeric, '_' in settled/delivery names
        if self.dataset in KLINE_DATASETS:
            if self.interval not in INTERVAL_MS:
                raise ValueError(f"{self.dataset} needs a known interval, got {self.interval!r}")
        elif self.interval is not None:
            raise ValueError(f"{self.dataset} has no interval")
        if not (_MONTH_RE.match(self.period) or _DAY_RE.match(self.period)):
            raise ValueError(f"period must be YYYY-MM or YYYY-MM-DD, got {self.period!r}")
        if self.dataset == Dataset.FUNDING_RATE and not _MONTH_RE.match(self.period):
            raise ValueError("fundingRate is published monthly only")

    @property
    def granularity(self) -> str:
        return "monthly" if _MONTH_RE.match(self.period) else "daily"

    @property
    def month(self) -> str:
        return self.period[:7]

    @property
    def bounds_ms(self) -> tuple[int, int]:
        """The first and the last millisecond the file covers: its month, or its day."""
        return month_bounds_ms(self.period) if self.granularity == "monthly" else day_bounds_ms(self.period)

    @property
    def filename(self) -> str:
        if self.dataset == Dataset.FUNDING_RATE:
            return f"{self.symbol}-fundingRate-{self.period}.zip"
        return f"{self.symbol}-{self.interval}-{self.period}.zip"

    @property
    def dataset_path(self) -> str:
        """``klines/1h`` or ``fundingRate``: the part of the layout shared by raw, bronze and silver."""
        return f"{self.dataset}/{self.interval}" if self.interval else str(self.dataset)

    @property
    def url(self) -> str:
        tail = f"{self.symbol}/{self.interval}" if self.interval else self.symbol
        return f"{BASE_URL}/{self.granularity}/{self.dataset}/{tail}/{self.filename}"

    @property
    def checksum_url(self) -> str:
        return self.url + ".CHECKSUM"

    @property
    def relative_dir(self) -> Path:
        return Path(self.symbol) / self.dataset_path

    @property
    def file_id(self) -> str:
        return f"{MARKET_TYPE}/{self.symbol}/{self.dataset_path}/{self.filename}"


def monthly_file(symbol: str, dataset: Dataset, interval: str | None, month: str) -> VisionFile:
    return VisionFile(symbol, dataset, interval, month)


def daily_file(symbol: str, dataset: Dataset, interval: str | None, day: str) -> VisionFile:
    return VisionFile(symbol, dataset, interval, day)


def daily_fallback_files(
    symbol: str, dataset: Dataset, interval: str | None, month: str, today: str
) -> list[VisionFile]:
    """Daily files for a month whose monthly ZIP is not out yet: every day of the month before ``today``."""
    if dataset == Dataset.FUNDING_RATE:
        return []
    yesterday = (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat()
    return [daily_file(symbol, dataset, interval, d) for d in days_in_month(month, until_day=yesterday)]


# --------------------------------------------------------------------------------------
# fetching
# --------------------------------------------------------------------------------------

Fetcher = Callable[[str], bytes | None]
"""Return the body for a URL, ``None`` when the object does not exist (HTTP 404)."""


def _ssl_context() -> ssl.SSLContext:
    """Verify against certifi's CA bundle: the uv-managed CPython does not see the macOS keychain."""
    return ssl.create_default_context(cafile=certifi.where())


def http_fetch(url: str, timeout_s: float = 60.0) -> bytes | None:
    if not url.startswith(BASE_URL + "/"):
        raise VisionError(f"refusing to fetch outside {BASE_URL}: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "cts-backfill/0.1 (+plan E-09)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s, context=_ssl_context()) as resp:  # noqa: S310
            body: bytes = resp.read()
            return body
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise VisionError(f"HTTP {exc.code} for {url}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise VisionError(f"cannot fetch {url}: {exc}") from exc


ConnectionFactory = Callable[[str], http.client.HTTPSConnection]


def _https_connection(host: str, timeout_s: float = 60.0) -> http.client.HTTPSConnection:
    return http.client.HTTPSConnection(host, timeout=timeout_s, context=_ssl_context())


class KeepAliveFetcher:
    """:func:`http_fetch` over one persistent TLS connection per thread (E-42 symbol-set backfills).

    A fresh handshake to Vision costs about a second from this host, as much as the transfer of a
    monthly ZIP; a symbol-set backfill makes tens of thousands of requests, so the connection is kept
    open and reused. A dropped connection (server idle timeout, reset) is reopened once per request;
    anything else is a :class:`VisionError` for :func:`download`'s own retry loop. Thread-local
    connections make one instance safe to share between the backfill's worker threads.
    """

    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout_s: float = 60.0,
        connection_factory: ConnectionFactory | None = None,
    ) -> None:
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise VisionError(f"KeepAliveFetcher needs an https base URL, got {base_url!r}")
        self.base_url = base_url
        self.host = parsed.hostname
        self.timeout_s = timeout_s
        self._factory = connection_factory or (lambda host: _https_connection(host, timeout_s))
        self._local = threading.local()
        self._counter_lock = threading.Lock()
        self.requests = 0
        self.reconnects = 0

    def _connection(self) -> http.client.HTTPSConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._factory(self.host)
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

    def close(self) -> None:
        """Close this thread's connection (other threads' connections close when they end)."""
        self._drop()

    def __call__(self, url: str) -> bytes | None:
        if not url.startswith(self.base_url + "/"):
            raise VisionError(f"refusing to fetch outside {self.base_url}: {url}")
        path = url[len("https://" + self.host) :]
        for attempt in (1, 2):
            conn = self._connection()
            try:
                conn.request("GET", path, headers={"User-Agent": "cts-backfill/0.1 (+plan E-09)"})
                resp = conn.getresponse()
                body = resp.read()
            except (http.client.HTTPException, TimeoutError, OSError) as exc:
                self._drop()
                with self._counter_lock:
                    self.reconnects += 1
                if attempt == 2:
                    raise VisionError(f"cannot fetch {url}: {exc}") from exc
                continue
            with self._counter_lock:
                self.requests += 1
            if resp.status == 404:
                return None
            if resp.status != 200:
                raise VisionError(f"HTTP {resp.status} for {url}")
            return body
        raise AssertionError("unreachable")


class LocalFetcher:
    """Serve ``<directory>/<dataset>/<basename>`` or ``<directory>/<basename>``; ``None`` when absent.

    For tests and offline mirrors. Klines and mark-price klines share a basename on Vision
    (``BTCUSDT-1h-2025-03.zip``), so a mirror may keep one of them in a sub-directory named after
    the dataset (``klines/``, ``markPriceKlines/``, ``fundingRate/``); the flat basename is the
    fallback.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes | None:
        self.calls.append(url)
        parts = url.split("/")
        basename = parts[-1]
        candidates: list[Path] = []
        for granularity in ("monthly", "daily"):
            if granularity in parts:
                dataset = parts[parts.index(granularity) + 1]
                candidates.append(self.directory / dataset / basename)
                break
        candidates.append(self.directory / basename)
        for path in candidates:
            if path.is_file():
                return path.read_bytes()
        return None


# --------------------------------------------------------------------------------------
# checksums
# --------------------------------------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_checksum(text: str) -> tuple[str, str]:
    """``"<sha256>  <filename>\\n"`` → ``(sha256 lower-case, filename)``."""
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 2 or not _SHA256_RE.match(parts[0]):
            raise VisionError(f"malformed .CHECKSUM line: {line!r}")
        return parts[0].lower(), parts[1]
    raise VisionError("empty .CHECKSUM")


def verify_checksum(data: bytes, checksum_text: str, expected_filename: str | None = None) -> bool:
    try:
        digest, name = parse_checksum(checksum_text)
    except VisionError:
        return False
    if expected_filename is not None and name != expected_filename:
        return False
    return sha256_hex(data) == digest


# --------------------------------------------------------------------------------------
# manifest (state/manifest.db)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    file_id: str
    url: str
    local_path: str | None
    size: int
    sha256: str | None
    downloaded_utc: str
    status: str
    attempts: int
    note: str


class Manifest:
    """SQLite record of every download: provenance for the data-manifest hash of each trial (plan F.4 item 9)."""

    _DDL = """
        CREATE TABLE IF NOT EXISTS downloads (
            file_id        TEXT PRIMARY KEY,
            url            TEXT NOT NULL,
            local_path     TEXT,
            size           INTEGER NOT NULL DEFAULT 0,
            sha256         TEXT,
            downloaded_utc TEXT NOT NULL,
            status         TEXT NOT NULL,
            attempts       INTEGER NOT NULL DEFAULT 0,
            note           TEXT NOT NULL DEFAULT ''
        )
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # one connection shared by the backfill's worker threads, serialised by the lock (E-42 multi-symbol runs)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute(self._DDL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> Manifest:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def upsert(self, entry: ManifestEntry) -> None:
        with self._lock:
            self._upsert(entry)

    def _upsert(self, entry: ManifestEntry) -> None:
        self._conn.execute(
            """
            INSERT INTO downloads (file_id, url, local_path, size, sha256, downloaded_utc, status, attempts, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(file_id) DO UPDATE SET
                url = excluded.url, local_path = excluded.local_path, size = excluded.size,
                sha256 = excluded.sha256, downloaded_utc = excluded.downloaded_utc,
                status = excluded.status, attempts = excluded.attempts, note = excluded.note
            """,
            (
                entry.file_id,
                entry.url,
                entry.local_path,
                entry.size,
                entry.sha256,
                entry.downloaded_utc,
                entry.status,
                entry.attempts,
                entry.note,
            ),
        )
        self._conn.commit()

    def get(self, file_id: str) -> ManifestEntry | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT file_id, url, local_path, size, sha256, downloaded_utc, status, attempts, note "
                "FROM downloads WHERE file_id = ?",
                (file_id,),
            ).fetchone()
        return None if row is None else ManifestEntry(*row)

    def entries(self, status: str | None = None) -> list[ManifestEntry]:
        sql = "SELECT file_id, url, local_path, size, sha256, downloaded_utc, status, attempts, note FROM downloads"
        params: tuple[object, ...] = ()
        if status is not None:
            sql += " WHERE status = ?"
            params = (status,)
        with self._lock:
            rows = self._conn.execute(sql + " ORDER BY file_id", params).fetchall()
        return [ManifestEntry(*r) for r in rows]

    @staticmethod
    def data_manifest_hash(sha256s: Iterable[str]) -> str:
        """SHA-256 over the sorted sha256 values of the files a run read (plan F.4 item 9); order-independent."""
        joined = "\n".join(sorted(set(sha256s)))
        return hashlib.sha256(joined.encode("ascii")).hexdigest()

    @staticmethod
    def data_set_manifest_hash(per_symbol: Mapping[str, str]) -> str:
        """One hash for a symbol set (E-42 item 4): SHA-256 over sorted ``"<symbol>\\t<per-symbol hash>"`` lines.

        Keyed by symbol so that the same files attributed to different symbols give a different hash
        (a flat union of file digests would not see the difference); independent of the mapping's order.
        """
        if not per_symbol:
            raise ValueError("data_set_manifest_hash needs at least one symbol")
        lines = [f"{symbol}\t{digest}" for symbol, digest in sorted(per_symbol.items())]
        return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------------------
# download
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DownloadResult:
    file: VisionFile
    status: str
    path: Path | None
    sha256: str | None
    size: int
    attempts: int
    from_cache: bool
    note: str = ""


def local_paths(file: VisionFile, raw_dir: Path) -> tuple[Path, Path]:
    zip_path = raw_dir / file.relative_dir / file.filename
    return zip_path, zip_path.with_name(file.filename + ".CHECKSUM")


Sleeper = Callable[[float], None]


def _fetch_with_retry(fetch: Fetcher, url: str, retries: int, sleep: Sleeper) -> bytes | None:
    """Call ``fetch`` up to ``retries`` times on transport errors (1 s, 2 s, 4 s … backoff); re-raise the last one."""
    delay = 1.0
    for attempt in range(1, max(1, retries) + 1):
        try:
            return fetch(url)
        except VisionError:
            if attempt >= max(1, retries):
                raise
            sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")


def download(
    file: VisionFile,
    raw_dir: str | Path,
    manifest: Manifest,
    fetch: Fetcher = http_fetch,
    retries: int = 3,
    force: bool = False,
    sleep: Sleeper = time.sleep,
) -> DownloadResult:
    """Fetch ``file`` and its ``.CHECKSUM``; write only a verified ZIP; record the outcome in the manifest.

    * ``ok``: checksum verified (from a previous run when the local copy still verifies, unless ``force``).
    * ``missing``: the object does not exist (404), e.g. the current month's monthly file.
    * ``failed``: checksum mismatch ``retries`` times, a ZIP published without a ``.CHECKSUM``, or a
      transport error that persisted through ``retries`` attempts with exponential backoff (a single
      file never aborts a whole backfill; the manifest records the reason and a later run retries it).

    A file whose period ends after the test split's end raises :class:`~cts.backtest.splits.ForwardDataError`
    before anything is fetched, read or recorded (E-72).
    """
    require_before_forward(*file.bounds_ms, what=f"Vision file {file.filename}")
    raw_dir = Path(raw_dir)
    zip_path, chk_path = local_paths(file, raw_dir)
    try:
        return _download(file, zip_path, chk_path, manifest, fetch, retries, force, sleep)
    except VisionError as exc:
        note = f"transport error after {max(1, retries)} attempts: {exc}"
        manifest.upsert(
            ManifestEntry(file.file_id, file.url, None, 0, None, utc_now_iso(), STATUS_FAILED, retries, note)
        )
        return DownloadResult(file, STATUS_FAILED, None, None, 0, max(1, retries), False, note)


def _download(
    file: VisionFile,
    zip_path: Path,
    chk_path: Path,
    manifest: Manifest,
    fetch: Fetcher,
    retries: int,
    force: bool,
    sleep: Sleeper,
) -> DownloadResult:

    if not force and zip_path.is_file() and chk_path.is_file():
        data = zip_path.read_bytes()
        chk_text = chk_path.read_text()
        if verify_checksum(data, chk_text, file.filename):
            digest = sha256_hex(data)
            manifest.upsert(
                ManifestEntry(
                    file.file_id, file.url, str(zip_path), len(data), digest, utc_now_iso(), STATUS_OK, 0, "cached"
                )
            )
            return DownloadResult(file, STATUS_OK, zip_path, digest, len(data), 0, True, "cached")

    chk_text_bytes = _fetch_with_retry(fetch, file.checksum_url, retries, sleep)
    if chk_text_bytes is None:
        probe = _fetch_with_retry(fetch, file.url, retries, sleep)
        if probe is None:
            manifest.upsert(
                ManifestEntry(file.file_id, file.url, None, 0, None, utc_now_iso(), STATUS_MISSING, 1, "404")
            )
            return DownloadResult(file, STATUS_MISSING, None, None, 0, 1, False, "404")
        note = "ZIP exists but no .CHECKSUM is published; refusing unverified data"
        manifest.upsert(
            ManifestEntry(file.file_id, file.url, None, len(probe), None, utc_now_iso(), STATUS_FAILED, 1, note)
        )
        return DownloadResult(file, STATUS_FAILED, None, None, len(probe), 1, False, note)
    chk_text = chk_text_bytes.decode("utf-8", errors="replace")

    attempts = 0
    last_size = 0
    while attempts < max(1, retries):
        attempts += 1
        body = _fetch_with_retry(fetch, file.url, retries, sleep)
        if body is None:
            manifest.upsert(
                ManifestEntry(file.file_id, file.url, None, 0, None, utc_now_iso(), STATUS_MISSING, attempts, "404")
            )
            return DownloadResult(file, STATUS_MISSING, None, None, 0, attempts, False, "404")
        last_size = len(body)
        if verify_checksum(body, chk_text, file.filename):
            zip_path.parent.mkdir(parents=True, exist_ok=True)
            zip_path.write_bytes(body)
            chk_path.write_text(chk_text)
            digest = sha256_hex(body)
            manifest.upsert(
                ManifestEntry(
                    file.file_id, file.url, str(zip_path), len(body), digest, utc_now_iso(), STATUS_OK, attempts, ""
                )
            )
            return DownloadResult(file, STATUS_OK, zip_path, digest, len(body), attempts, False)

    note = f"checksum mismatch after {attempts} attempts"
    manifest.upsert(
        ManifestEntry(file.file_id, file.url, None, last_size, None, utc_now_iso(), STATUS_FAILED, attempts, note)
    )
    return DownloadResult(file, STATUS_FAILED, None, None, last_size, attempts, False, note)


# --------------------------------------------------------------------------------------
# reading the CSV inside a ZIP
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CsvPayload:
    """The single CSV of a Vision ZIP, read as text columns; ``header`` is ``None`` for header-less files."""

    source_file: str
    member: str
    header: tuple[str, ...] | None
    frame: pl.DataFrame


def has_header_row(first_line: str) -> bool:
    """Vision data rows start with an integer timestamp; a header row starts with a column name."""
    first = first_line.split(",", 1)[0].strip().lstrip("﻿")
    if not first:
        return False
    try:
        float(first)
    except ValueError:
        return True
    return False


def read_zip_csv(source: Path | bytes, source_file: str | None = None) -> CsvPayload:
    """Read the one ``.csv`` member of a Vision ZIP; all columns stay ``String`` (typing is bronze's job)."""
    if isinstance(source, Path):
        buffer: io.BytesIO | Path = source
        name = source_file or source.name
    else:
        buffer = io.BytesIO(source)
        name = source_file or "<bytes>"
    with zipfile.ZipFile(buffer) as zf:
        members = [m for m in zf.namelist() if m.lower().endswith(".csv")]
        if len(members) != 1:
            raise VisionError(f"{name}: expected exactly one .csv member, found {members}")
        raw = zf.read(members[0])
    if not raw.strip():
        raise VisionError(f"{name}: empty CSV")
    first_line = raw.split(b"\n", 1)[0].decode("utf-8", errors="replace")
    header = has_header_row(first_line)
    frame = pl.read_csv(io.BytesIO(raw), has_header=header, infer_schema=False)
    names = tuple(c.strip() for c in frame.columns) if header else None
    return CsvPayload(name, members[0], names, frame)


__all__ = [
    "BASE_URL",
    "EXCHANGE",
    "KLINE_DATASETS",
    "MARKET_TYPE",
    "STATUS_FAILED",
    "STATUS_MISSING",
    "STATUS_OK",
    "CsvPayload",
    "Dataset",
    "DownloadResult",
    "ConnectionFactory",
    "Fetcher",
    "KeepAliveFetcher",
    "LocalFetcher",
    "Manifest",
    "Sleeper",
    "ManifestEntry",
    "VisionError",
    "VisionFile",
    "daily_fallback_files",
    "daily_file",
    "download",
    "has_header_row",
    "http_fetch",
    "local_paths",
    "monthly_file",
    "parse_checksum",
    "read_zip_csv",
    "sha256_hex",
    "utc_now_iso",
    "verify_checksum",
]
