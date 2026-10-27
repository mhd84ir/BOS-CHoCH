"""Point-in-time symbol universe ``config/symbol_universe.csv`` (E-42 item 1; proposal §4, §6).

One row per USDT-quoted perpetual that ever had a monthly ``klines/1h`` or ``fundingRate`` file on
Binance Vision, delisted ones included. Columns::

    symbol                 Vision symbol (the directory name; the name the contract traded under,
                           except for ``kind = settled``)
    kind                   perpetual | settled | tradfi_perpetual. ``settled`` (``<NAME>SETTLED`` /
                           ``<NAME>_SETTLED``): the archived history of an earlier contract with the same
                           name, kept by Vision when the name was reused after a token migration.
                           ``tradfi_perpetual``: a row whose exchangeInfo ``contract_type`` is
                           ``TRADIFI_PERPETUAL`` (the stock and commodity perpetuals quoted in USDT, listed
                           from 2025-12), excluded from every universe by docs/HYPOTHESIS_H3.md §1.1 — the
                           reader classifies such a row by that field whatever the ``kind`` column says (the
                           committed file of 2026-10-18 writes ``perpetual`` there; E-48, the H3 freeze,
                           docs/decisions/h3_freeze.md D5), :meth:`SymbolUniverse.symbols` leaves it out by
                           default and :func:`cts.data.universe_registry.registry_from_universe` refuses it
    traded_as              the name the contract traded under (``symbol`` without the SETTLED suffix)
    quote_asset, base_asset
    klines_1h_first_month, klines_1h_last_month, klines_1h_months   (YYYY-MM, YYYY-MM, count)
    funding_first_month, funding_last_month, funding_months
    status                 active | ended — from the **funding** files: ``active`` when the last funding
                           month is at least the month before the listing date (monthly files for month M
                           appear early in M+1), ``ended`` otherwise (delisted or renamed). Rows without
                           funding files (settled histories) use the klines months instead. Klines files
                           are not a delisting marker: Vision keeps publishing 1h kline files with flat,
                           zero-volume placeholder bars after a contract is delisted (measured 2026-10-18 on
                           FTTUSDT, BNXUSDT and SRMUSDT), while funding files stop at the last settlement
    klines_after_funding   number of klines/1h file months after the last funding month (those placeholders)
    exchange_status, contract_type, onboard_date_ms, min_notional, step_size, tick_size
                           from ``fapi/v1/exchangeInfo`` on the listing date; empty when the symbol is
                           not in that snapshot (delisted) or the endpoint was not fetched

The file starts with ``#`` header lines (listing source, listing date, page count, generation time,
exchangeInfo provenance, exclusion counts); :func:`read_universe_csv` returns them as a dict.

Excluded from the rows and counted in the header: delivery contracts (``<NAME>_<YYMMDD>``), contracts
quoted in anything but USDT (BUSD, USDC, USD1, BTC, …).
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from decimal import Decimal
from pathlib import Path
from typing import Final

from cts.data.exchange_info import ExchangeInfo
from cts.data.vision_listing import month_span

DEFAULT_UNIVERSE_PATH: Final[Path] = Path(__file__).resolve().parents[2] / "config" / "symbol_universe.csv"
KIND_PERPETUAL: Final[str] = "perpetual"
KIND_SETTLED: Final[str] = "settled"
KIND_DELIVERY: Final[str] = "delivery"
#: A stock or commodity perpetual (exchangeInfo ``contractType`` ``TRADIFI_PERPETUAL``): never a universe candidate
#: (docs/HYPOTHESIS_H3.md §1.1; E-48, docs/decisions/h3_freeze.md D5). Classified by the field, not by the name.
KIND_TRADFI_PERPETUAL: Final[str] = "tradfi_perpetual"
CONTRACT_TYPE_TRADFI_PERPETUAL: Final[str] = "TRADIFI_PERPETUAL"
#: The kinds a universe CSV row may carry.
ROW_KINDS: Final[tuple[str, ...]] = (KIND_PERPETUAL, KIND_SETTLED, KIND_TRADFI_PERPETUAL)
STATUS_ACTIVE: Final[str] = "active"
STATUS_ENDED: Final[str] = "ended"
QUOTE_ASSETS: Final[tuple[str, ...]] = ("USDT", "USDC", "BUSD", "USD1", "BTC")

_DELIVERY_RE: Final[re.Pattern[str]] = re.compile(r"^(?P<name>.+)_(?P<expiry>\d{6})$")
_SETTLED_RE: Final[re.Pattern[str]] = re.compile(r"^(?P<name>.+?)(?:_?SETTLED)+$")
_MONTH_RE: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}$")


class SymbolUniverseError(ValueError):
    """The universe file is malformed."""


@dataclass(frozen=True, slots=True)
class SymbolClass:
    kind: str
    traded_as: str
    quote_asset: str | None


def classify_symbol(symbol: str, quote_hint: str | None = None, contract_type: str | None = None) -> SymbolClass:
    """Delivery / settled / perpetual / tradfi_perpetual and the quote asset.

    The kind is read from the name (``_<YYMMDD>`` a delivery, ``SETTLED`` a settled history, else a perpetual); a
    perpetual whose exchangeInfo ``contract_type`` is ``TRADIFI_PERPETUAL`` is a ``tradfi_perpetual`` (E-48, D5).
    ``quote_hint`` from exchangeInfo wins over the suffix when given.
    """
    m = _DELIVERY_RE.match(symbol)
    if m:
        name = m.group("name")
        return SymbolClass(KIND_DELIVERY, name, quote_hint or _quote_by_suffix(name))
    m = _SETTLED_RE.match(symbol)
    if m:
        name = m.group("name")
        return SymbolClass(KIND_SETTLED, name, quote_hint or _quote_by_suffix(name))
    kind = KIND_TRADFI_PERPETUAL if contract_type == CONTRACT_TYPE_TRADFI_PERPETUAL else KIND_PERPETUAL
    return SymbolClass(kind, symbol, quote_hint or _quote_by_suffix(symbol))


def _quote_by_suffix(name: str) -> str | None:
    for quote in QUOTE_ASSETS:
        if name.endswith(quote) and len(name) > len(quote):
            return quote
    return None


@dataclass(frozen=True, slots=True)
class UniverseRow:
    symbol: str
    kind: str
    traded_as: str
    quote_asset: str
    base_asset: str
    klines_1h_first_month: str | None
    klines_1h_last_month: str | None
    klines_1h_months: int
    funding_first_month: str | None
    funding_last_month: str | None
    funding_months: int
    status: str
    klines_after_funding: int
    exchange_status: str | None
    contract_type: str | None
    onboard_date_ms: int | None
    min_notional: Decimal | None
    step_size: Decimal | None
    tick_size: Decimal | None

    @property
    def first_month(self) -> str:
        """Earliest month with any file (klines or funding)."""
        months = [m for m in (self.klines_1h_first_month, self.funding_first_month) if m]
        return min(months)

    @property
    def last_month(self) -> str:
        months = [m for m in (self.klines_1h_last_month, self.funding_last_month) if m]
        return max(months)

    @property
    def is_active(self) -> bool:
        return self.status == STATUS_ACTIVE


COLUMNS: Final[tuple[str, ...]] = tuple(f.name for f in fields(UniverseRow))


def previous_month(year_month: str) -> str:
    if not _MONTH_RE.match(year_month):
        raise ValueError(f"expected YYYY-MM, got {year_month!r}")
    y, m = int(year_month[:4]), int(year_month[5:7])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


def build_universe(
    klines_1h: Mapping[str, Mapping[str, int]],
    funding: Mapping[str, Mapping[str, int]],
    *,
    listing_date: str,
    exchange_info: ExchangeInfo | None,
) -> tuple[list[UniverseRow], dict[str, int]]:
    """Rows (sorted by symbol) for every USDT-quoted perpetual or settled history, and the exclusion counts.

    ``klines_1h`` and ``funding`` map ``symbol → {month: size}`` as :func:`cts.data.vision_listing.months_by_symbol`
    returns them. ``status`` is ``active`` when the symbol's last funding month (klines month when it has no
    funding files) is at least the month before ``listing_date``'s month.
    """
    expected_last = previous_month(listing_date[:7])
    rows: list[UniverseRow] = []
    excluded: dict[str, int] = {}
    for symbol in sorted(set(klines_1h) | set(funding)):
        info = exchange_info.get(symbol) if exchange_info is not None else None
        cls = classify_symbol(
            symbol,
            info.quote_asset if info is not None else None,
            info.contract_type if info is not None else None,
        )
        if cls.kind == KIND_DELIVERY:
            excluded["delivery"] = excluded.get("delivery", 0) + 1
            continue
        if cls.quote_asset != "USDT":
            key = f"quote_{cls.quote_asset or 'unknown'}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        k_first = k_last = f_first = f_last = None
        k_count = f_count = 0
        if symbol in klines_1h and klines_1h[symbol]:
            k_first, k_last, k_count = month_span(klines_1h[symbol])
        if symbol in funding and funding[symbol]:
            f_first, f_last, f_count = month_span(funding[symbol])
        last = f_last if f_last is not None else k_last
        assert last is not None  # the symbol came from one of the two listings
        after_funding = (
            sum(1 for m in klines_1h[symbol] if m > f_last) if f_last is not None and symbol in klines_1h else 0
        )
        base = info.base_asset if info is not None and info.base_asset else cls.traded_as.removesuffix("USDT")
        rows.append(
            UniverseRow(
                symbol=symbol,
                kind=cls.kind,
                traded_as=cls.traded_as,
                quote_asset="USDT",
                base_asset=base,
                klines_1h_first_month=k_first,
                klines_1h_last_month=k_last,
                klines_1h_months=k_count,
                funding_first_month=f_first,
                funding_last_month=f_last,
                funding_months=f_count,
                status=STATUS_ACTIVE if last >= expected_last else STATUS_ENDED,
                klines_after_funding=after_funding,
                exchange_status=info.status if info is not None else None,
                contract_type=info.contract_type if info is not None else None,
                onboard_date_ms=info.onboard_date_ms if info is not None else None,
                min_notional=info.min_notional if info is not None else None,
                step_size=info.step_size if info is not None else None,
                tick_size=info.tick_size if info is not None else None,
            )
        )
    return rows, dict(sorted(excluded.items()))


# --------------------------------------------------------------------------------------
# CSV with a '#' header block
# --------------------------------------------------------------------------------------


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def write_universe_csv(path: str | Path, rows: Iterable[UniverseRow], header: Mapping[str, str]) -> Path:
    out = Path(path)
    buf = io.StringIO()
    for key, value in header.items():
        if "\n" in value:
            raise SymbolUniverseError(f"header value for {key} must be one line")
        buf.write(f"# {key}: {value}\n")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([_cell(getattr(row, col)) for col in COLUMNS])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(buf.getvalue(), encoding="utf-8")
    return out


@dataclass(frozen=True, slots=True)
class SymbolUniverse:
    header: dict[str, str]
    rows: dict[str, UniverseRow]
    source_path: Path | None = None

    def __len__(self) -> int:
        return len(self.rows)

    def __contains__(self, symbol: object) -> bool:
        return symbol in self.rows

    def get(self, symbol: str) -> UniverseRow:
        try:
            return self.rows[symbol]
        except KeyError:
            raise SymbolUniverseError(f"{symbol!r} is not in the symbol universe") from None

    def symbols(self, *, kinds: Iterable[str] = (KIND_PERPETUAL, KIND_SETTLED)) -> list[str]:
        """The symbols of the given kinds; ``tradfi_perpetual`` rows are left out unless asked for (E-48, D5)."""
        wanted = set(kinds)
        return [s for s, r in self.rows.items() if r.kind in wanted]


def _opt_month(text: str, what: str) -> str | None:
    text = text.strip()
    if not text:
        return None
    if not _MONTH_RE.match(text):
        raise SymbolUniverseError(f"{what}: expected YYYY-MM, got {text!r}")
    return text


def _opt_int(text: str, what: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise SymbolUniverseError(f"{what}: expected an integer, got {text!r}") from exc


def _opt_decimal(text: str, what: str) -> Decimal | None:
    text = text.strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except ArithmeticError as exc:
        raise SymbolUniverseError(f"{what}: expected a number, got {text!r}") from exc


def row_from_mapping(row: Mapping[str, str]) -> UniverseRow:
    symbol = row["symbol"].strip()
    if not symbol:
        raise SymbolUniverseError("empty symbol")
    kind = row["kind"].strip()
    if kind not in ROW_KINDS:
        raise SymbolUniverseError(f"{symbol}: unknown kind {kind!r}")
    contract_type = row["contract_type"].strip() or None
    if kind == KIND_PERPETUAL and contract_type == CONTRACT_TYPE_TRADFI_PERPETUAL:
        kind = KIND_TRADFI_PERPETUAL  # classified by the field (E-48, D5): the 2026-10-18 file writes 'perpetual'
    if kind == KIND_TRADFI_PERPETUAL and contract_type != CONTRACT_TYPE_TRADFI_PERPETUAL:
        raise SymbolUniverseError(f"{symbol}: kind {kind!r} needs contract_type {CONTRACT_TYPE_TRADFI_PERPETUAL}")
    status = row["status"].strip()
    if status not in (STATUS_ACTIVE, STATUS_ENDED):
        raise SymbolUniverseError(f"{symbol}: unknown status {status!r}")
    rec = UniverseRow(
        symbol=symbol,
        kind=kind,
        traded_as=row["traded_as"].strip() or symbol,
        quote_asset=row["quote_asset"].strip(),
        base_asset=row["base_asset"].strip(),
        klines_1h_first_month=_opt_month(row["klines_1h_first_month"], symbol),
        klines_1h_last_month=_opt_month(row["klines_1h_last_month"], symbol),
        klines_1h_months=_opt_int(row["klines_1h_months"], symbol) or 0,
        funding_first_month=_opt_month(row["funding_first_month"], symbol),
        funding_last_month=_opt_month(row["funding_last_month"], symbol),
        funding_months=_opt_int(row["funding_months"], symbol) or 0,
        status=status,
        klines_after_funding=_opt_int(row["klines_after_funding"], symbol) or 0,
        exchange_status=row["exchange_status"].strip() or None,
        contract_type=contract_type,
        onboard_date_ms=_opt_int(row["onboard_date_ms"], symbol),
        min_notional=_opt_decimal(row["min_notional"], symbol),
        step_size=_opt_decimal(row["step_size"], symbol),
        tick_size=_opt_decimal(row["tick_size"], symbol),
    )
    if rec.klines_1h_first_month is None and rec.funding_first_month is None:
        raise SymbolUniverseError(f"{symbol}: a row needs at least one dataset")
    return rec


def read_symbol_list(path: str | Path) -> list[str]:
    """Symbols from a universe CSV (all rows), a ``universe_screen.json`` (``union``) or a text list (one per line)."""
    import json

    p = Path(path)
    if p.suffix == ".csv":
        return read_universe_csv(p).symbols()
    if p.suffix == ".json":
        doc = json.loads(p.read_text(encoding="utf-8"))
        union = doc.get("union") if isinstance(doc, dict) else None
        if not isinstance(union, list) or not all(isinstance(x, str) for x in union):
            raise SymbolUniverseError(f"{p}: expected a 'union' list of symbols")
        return list(union)
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def read_universe_csv(path: str | Path = DEFAULT_UNIVERSE_PATH) -> SymbolUniverse:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise SymbolUniverseError(f"cannot read {p}: {exc}") from exc
    header: dict[str, str] = {}
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            key, sep, value = line[1:].partition(":")
            if sep:
                header[key.strip()] = value.strip()
            continue
        body.append(line)
    reader = csv.DictReader(body)
    if reader.fieldnames is None or tuple(f.strip() for f in reader.fieldnames) != COLUMNS:
        raise SymbolUniverseError(f"{p}: header must be {','.join(COLUMNS)}, got {reader.fieldnames}")
    rows: dict[str, UniverseRow] = {}
    for raw in reader:
        rec = row_from_mapping(raw)
        if rec.symbol in rows:
            raise SymbolUniverseError(f"{p}: duplicate symbol {rec.symbol}")
        rows[rec.symbol] = rec
    return SymbolUniverse(header, rows, p)


__all__ = [
    "COLUMNS",
    "CONTRACT_TYPE_TRADFI_PERPETUAL",
    "DEFAULT_UNIVERSE_PATH",
    "KIND_DELIVERY",
    "KIND_PERPETUAL",
    "KIND_SETTLED",
    "KIND_TRADFI_PERPETUAL",
    "QUOTE_ASSETS",
    "ROW_KINDS",
    "STATUS_ACTIVE",
    "STATUS_ENDED",
    "SymbolClass",
    "SymbolUniverse",
    "SymbolUniverseError",
    "UniverseRow",
    "build_universe",
    "classify_symbol",
    "previous_month",
    "read_symbol_list",
    "read_universe_csv",
    "row_from_mapping",
    "write_universe_csv",
]
