"""Symbol-registry rows derived from the point-in-time universe (task E-43; E-42 follow-up 2).

``config/symbol_registry.csv`` (plan E-09b) holds the hand-checked rows of the H1 program (``BTCUSDT``,
``ETHUSDT``). A symbol-set run needs a listed window for *every* symbol of the set, because three
consumers refuse unknown symbols: the loader's registry guard (``SilverStore``), the risk policy's
listing rule (``SymbolRecord.permits_intent``) and the harness's listing-span clipping. Editing the
committed registry for the 237-symbol union would also bloat every audit line (the policy snapshot
lists the registry). So a run derives the rows it needs from ``config/symbol_universe.csv``
(E-42 item 1, ``docs/DATA_NOTES.md`` §6) at run time, deterministically:

* ``listed_from_ms`` — the ``exchangeInfo`` ``onboardDate`` when the listing-date snapshot has the
  symbol, else the first instant of the earliest month with any Vision file (klines or funding);
* ``delisted_after_ms`` — ``None`` for an ``active`` row (status from the funding files); for an
  ``ended`` row the last instant of the last **funding** month. Kline files are not a delisting
  marker (Vision keeps publishing zero-volume placeholder bars for months after a delisting,
  DATA_NOTES §8); the precise trading end — the last traded bar — is measured from the data by
  :mod:`cts.backtest.dataset`;
* ``contract_multiplier`` — ``1000`` for ``1000…`` names, ``1_000_000`` for ``1M…`` names, else 1
  (the naming convention of the USDⓈ-M contracts; informational: the accounting is in quote-currency
  notional, ``price × quantity``);
* ``rename_history`` — empty for a derived row. Renames are visible only as klines stopping while funding
  continues (DATA_NOTES §10) and are not derivable from the listing; the three the listing shows are committed
  rows of ``config/symbol_registry.csv`` (E-46: ``EOSUSDT → AUSDT``, ``MATICUSDT → POLUSDT``, ``FRONTUSDT`` without a
  successor), whose listed windows equal the derived ones (a test pins it) so that a set run reads the same data.

Rows of the committed registry win over derived ones, so ``BTCUSDT`` keeps its exact onboard date.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from cts.core.time import month_bounds_ms
from cts.data.symbol_registry import SymbolRecord, SymbolRegistry
from cts.data.symbol_universe import KIND_PERPETUAL, KIND_TRADFI_PERPETUAL, SymbolUniverse, UniverseRow

EXCHANGE: Final[str] = "binance_futures_um"
_MULTIPLIER_RE: Final[re.Pattern[str]] = re.compile(r"^(?P<n>\d+)(?=[A-Z])")


class UniverseRegistryError(ValueError):
    """A symbol of the set has no usable universe row."""


def contract_multiplier_from_name(symbol: str) -> Decimal:
    """``1000SHIBUSDT`` → 1000, ``1MBABYDOGEUSDT`` → 1 000 000, ``1INCHUSDT`` → 1, ``BTCUSDT`` → 1."""
    m = _MULTIPLIER_RE.match(symbol)
    if m is None:
        return Decimal(1)
    digits = m.group("n")
    if digits == "1" and symbol[1:3].isalpha() and symbol[1] == "M" and symbol[2] != "M":
        return Decimal(1_000_000)  # the "1M" convention (1MBABYDOGEUSDT); 1INCHUSDT is a plain name
    n = int(digits)
    return Decimal(n) if n > 0 else Decimal(1)


def listed_window_from_row(row: UniverseRow) -> tuple[int, int | None]:
    """``(listed_from_ms, delisted_after_ms)`` by the rules of the module docstring."""
    if row.onboard_date_ms is not None:
        listed_from = row.onboard_date_ms
    else:
        listed_from = month_bounds_ms(row.first_month)[0]
    if row.is_active:
        return listed_from, None
    end_month = row.funding_last_month or row.last_month
    delisted_after = month_bounds_ms(end_month)[1]
    if delisted_after < listed_from:  # an onboard date inside the only month: keep the window non-empty
        delisted_after = max(delisted_after, listed_from)
    return listed_from, delisted_after


def derive_record(row: UniverseRow, *, universe_source: str) -> SymbolRecord:
    listed_from, delisted_after = listed_window_from_row(row)
    basis = "onboardDate" if row.onboard_date_ms is not None else f"first file month {row.first_month}"
    end = (
        "active (funding files continue)"
        if delisted_after is None
        else f"end of last funding month {row.funding_last_month or row.last_month}"
    )
    return SymbolRecord(
        symbol=row.symbol,
        exchange=EXCHANGE,
        listed_from_ms=listed_from,
        delisted_after_ms=delisted_after,
        contract_multiplier=contract_multiplier_from_name(row.symbol),
        rename_history=(),
        source=f"derived from {universe_source} (E-43): listed_from = {basis}; delisted_after = {end}",
    )


def registry_from_universe(
    universe: SymbolUniverse, symbols: Iterable[str], *, base: SymbolRegistry | None = None
) -> SymbolRegistry:
    """A registry holding every symbol of ``symbols``: the committed row when ``base`` has it, else a derived one.

    Unknown symbols (neither in ``base`` nor in the universe) raise :class:`UniverseRegistryError` — fail closed,
    a misspelt symbol must not silently vanish from a set. Settled histories (``kind = settled``) are refused
    too: they have no funding and are never a market of their own (DATA_NOTES §6). So is a stock or commodity
    perpetual (``kind = tradfi_perpetual``, exchangeInfo ``contract_type`` ``TRADIFI_PERPETUAL``): excluded by
    docs/HYPOTHESIS_H3.md §1.1 (E-48, docs/decisions/h3_freeze.md D5; none lists before 2025-12).
    """
    source = universe.source_path.name if universe.source_path is not None else "symbol_universe.csv"
    listing_date = universe.header.get("listing_date")
    if listing_date:
        source = f"{source} (listing {listing_date})"
    records: dict[str, SymbolRecord] = {}
    missing: list[str] = []
    for symbol in sorted(set(symbols)):
        if base is not None and symbol in base:
            records[symbol] = base.get(symbol)
            continue
        if symbol not in universe:
            missing.append(symbol)
            continue
        row = universe.get(symbol)
        if row.kind == KIND_TRADFI_PERPETUAL:
            raise UniverseRegistryError(
                f"{symbol}: contract_type {row.contract_type} (a stock or commodity perpetual, kind {row.kind!r}) is "
                "excluded from every universe by docs/HYPOTHESIS_H3.md §1.1 (E-48, D5)"
            )
        if row.kind != KIND_PERPETUAL:
            raise UniverseRegistryError(f"{symbol}: kind {row.kind!r} is not a tradeable perpetual (DATA_NOTES §6)")
        records[symbol] = derive_record(row, universe_source=source)
    if missing:
        raise UniverseRegistryError(f"not in the symbol registry nor in the universe file: {missing}")
    if base is not None:  # keep every committed row too, so a single-symbol path sees the same registry
        for symbol in base:
            records.setdefault(symbol, base.get(symbol))
    return SymbolRegistry(records, universe.source_path)


__all__ = [
    "EXCHANGE",
    "UniverseRegistryError",
    "contract_multiplier_from_name",
    "derive_record",
    "listed_window_from_row",
    "registry_from_universe",
]
