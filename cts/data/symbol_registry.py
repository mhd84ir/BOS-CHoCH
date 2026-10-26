"""Symbol registry: listing windows, contract multipliers, rename history (plan task E-09b, F.4 item 10).

``config/symbol_registry.csv`` columns::

    symbol, exchange, listed_from_ms, delisted_after_ms, contract_multiplier, rename_history, source

* ``listed_from_ms`` — first instant the contract traded (Binance ``onboardDate``), ms UTC.
* ``delisted_after_ms`` — last instant it traded, ms UTC; empty while listed.
* ``contract_multiplier`` — quantity units per contract (1 for ordinary linear perpetuals;
  ``1000`` for ``1000XXXUSDT``-style contracts).
* ``rename_history`` — ``OLD->NEW@<effective_ms>`` entries separated by ``;``, oldest first; empty when none.
  ``effective_ms`` is the first instant of the new name (its ``onboardDate``); ``NEW`` is ``(none)`` when the old
  name's klines stopped and no successor contract exists (``effective_ms`` is then the old name's last traded bar).
  Filled by E-46 for the three renames the Vision listing shows (``docs/DATA_NOTES.md`` §6: ``EOSUSDT → AUSDT``,
  ``MATICUSDT → POLUSDT``, ``FRONTUSDT`` without a successor); the rows carry the listed windows exactly as
  :mod:`cts.data.universe_registry` derives them, so a symbol-set run reads the same windows as before and the
  analytics (:mod:`cts.analytics.decomposition`) report an old and a new name side by side with their link,
  never merged into one position history (``docs/HYPOTHESIS_H3.md`` §7.6).
* ``source`` — where the values came from and when they were checked.

Two consumers enforce it: the loader refuses to return bars outside the listed window
(:meth:`SymbolRegistry.require_listed_window`), and the risk policy (E-15) rejects intents that
open or increase exposure past ``delisted_after_ms`` while allowing reduce-only exits
(:meth:`SymbolRecord.permits_intent`). Maintenance procedure: plan E-32 (``docs/RUNBOOK.md``).
"""

from __future__ import annotations

import csv
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from cts.core.time import format_utc

DEFAULT_REGISTRY_PATH: Final[Path] = Path(__file__).resolve().parents[2] / "config" / "symbol_registry.csv"
#: The ``NEW`` of a rename entry whose old name has no successor contract (its klines simply stopped).
NO_SUCCESSOR: Final[str] = "(none)"
COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "exchange",
    "listed_from_ms",
    "delisted_after_ms",
    "contract_multiplier",
    "rename_history",
    "source",
)


class SymbolRegistryError(ValueError):
    """The registry file is malformed."""


class UnknownSymbolError(KeyError):
    """The symbol is not in the registry (fail closed: unknown symbols are untradeable and unloadable)."""


class SymbolNotListedError(ValueError):
    """The requested window extends outside the symbol's listed window."""


@dataclass(frozen=True, slots=True)
class Rename:
    old_symbol: str
    new_symbol: str  # :data:`NO_SUCCESSOR` when the old name's klines stopped without a successor contract
    effective_ms: int

    @property
    def has_successor(self) -> bool:
        return self.new_symbol != NO_SUCCESSOR


@dataclass(frozen=True, slots=True)
class SymbolRecord:
    symbol: str
    exchange: str
    listed_from_ms: int
    delisted_after_ms: int | None
    contract_multiplier: Decimal
    rename_history: tuple[Rename, ...]
    source: str

    def __post_init__(self) -> None:
        if self.delisted_after_ms is not None and self.delisted_after_ms < self.listed_from_ms:
            raise SymbolRegistryError(f"{self.symbol}: delisted_after_ms precedes listed_from_ms")
        if self.contract_multiplier <= 0:
            raise SymbolRegistryError(f"{self.symbol}: contract_multiplier must be > 0")

    @property
    def listed_window(self) -> tuple[int, int | None]:
        return self.listed_from_ms, self.delisted_after_ms

    def is_listed_at(self, ts_ms: int) -> bool:
        return self.listed_from_ms <= ts_ms and (self.delisted_after_ms is None or ts_ms <= self.delisted_after_ms)

    def is_delisted_at(self, ts_ms: int) -> bool:
        return self.delisted_after_ms is not None and ts_ms > self.delisted_after_ms

    def covers(self, start_ms: int, end_ms: int) -> bool:
        return self.is_listed_at(start_ms) and self.is_listed_at(end_ms)

    def permits_intent(self, ts_ms: int, *, reduce_only: bool) -> bool:
        """Risk rule of plan H.3 (last row): past ``delisted_after_ms`` only reduce-only intents pass.

        Before ``listed_from_ms`` nothing passes (there is no market to trade).
        """
        if ts_ms < self.listed_from_ms:
            return False
        if self.is_delisted_at(ts_ms):
            return reduce_only
        return True


def _parse_renames(text: str, symbol: str) -> tuple[Rename, ...]:
    out: list[Rename] = []
    for chunk in (c.strip() for c in text.split(";") if c.strip()):
        try:
            pair, at = chunk.rsplit("@", 1)
            old, new = pair.split("->", 1)
            if not old.strip() or not new.strip():
                raise ValueError("empty name")
            out.append(Rename(old.strip(), new.strip(), int(at)))
        except ValueError as exc:
            raise SymbolRegistryError(
                f"{symbol}: bad rename_history entry {chunk!r} (want OLD->NEW@ms, NEW = {NO_SUCCESSOR!r} without one)"
            ) from exc
    if any(b.effective_ms < a.effective_ms for a, b in zip(out, out[1:], strict=False)):
        raise SymbolRegistryError(f"{symbol}: rename_history must be oldest first")
    return tuple(out)


def _record_from_row(row: Mapping[str, str], line: int) -> SymbolRecord:
    symbol = row["symbol"].strip()
    if not symbol:
        raise SymbolRegistryError(f"line {line}: empty symbol")
    try:
        listed = int(row["listed_from_ms"].strip())
    except ValueError as exc:
        raise SymbolRegistryError(f"{symbol}: listed_from_ms must be int ms") from exc
    delisted_text = row["delisted_after_ms"].strip()
    try:
        delisted = int(delisted_text) if delisted_text else None
    except ValueError as exc:
        raise SymbolRegistryError(f"{symbol}: delisted_after_ms must be int ms or empty") from exc
    try:
        multiplier = Decimal(row["contract_multiplier"].strip() or "1")
    except InvalidOperation as exc:
        raise SymbolRegistryError(f"{symbol}: contract_multiplier must be a number") from exc
    source = row["source"].strip()
    if not source:
        raise SymbolRegistryError(f"{symbol}: a source is required for every entry")
    return SymbolRecord(
        symbol=symbol,
        exchange=row["exchange"].strip(),
        listed_from_ms=listed,
        delisted_after_ms=delisted,
        contract_multiplier=multiplier,
        rename_history=_parse_renames(row["rename_history"], symbol),
        source=source,
    )


class SymbolRegistry:
    def __init__(self, records: Mapping[str, SymbolRecord], source_path: Path | None = None) -> None:
        self._records = dict(records)
        self.source_path = source_path

    @classmethod
    def load(cls, path: str | Path = DEFAULT_REGISTRY_PATH) -> SymbolRegistry:
        p = Path(path)
        try:
            text = p.read_text(encoding="utf-8")
        except OSError as exc:
            raise SymbolRegistryError(f"cannot read {p}: {exc}") from exc
        reader = csv.DictReader(text.splitlines())
        if reader.fieldnames is None or tuple(f.strip() for f in reader.fieldnames) != COLUMNS:
            raise SymbolRegistryError(f"{p}: header must be {','.join(COLUMNS)}, got {reader.fieldnames}")
        records: dict[str, SymbolRecord] = {}
        for i, row in enumerate(reader, start=2):
            rec = _record_from_row(row, i)
            if rec.symbol in records:
                raise SymbolRegistryError(f"{p}: duplicate symbol {rec.symbol}")
            records[rec.symbol] = rec
        return cls(records, p)

    def __contains__(self, symbol: object) -> bool:
        return symbol in self._records

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._records))

    def __len__(self) -> int:
        return len(self._records)

    def get(self, symbol: str) -> SymbolRecord:
        try:
            return self._records[symbol]
        except KeyError:
            raise UnknownSymbolError(f"{symbol!r} is not in the symbol registry") from None

    def renames(self) -> tuple[Rename, ...]:
        """Every rename entry of the registry, oldest first (the committed rename history, E-46)."""
        return tuple(
            sorted((r for rec in self._records.values() for r in rec.rename_history), key=lambda r: r.effective_ms)
        )

    def successor_of(self, symbol: str) -> Rename | None:
        """The rename that ends ``symbol``'s history under that name, if the registry records one."""
        for r in self.renames():
            if r.old_symbol == symbol:
                return r
        return None

    def predecessor_of(self, symbol: str) -> Rename | None:
        """The rename under which ``symbol`` continues an older name's history, if the registry records one."""
        for r in self.renames():
            if r.new_symbol == symbol:
                return r
        return None

    def require_listed_window(self, symbol: str, start_ms: int, end_ms: int) -> SymbolRecord:
        """Return the record, or raise when ``[start_ms, end_ms]`` is not entirely inside the listed window."""
        rec = self.get(symbol)
        if not rec.covers(start_ms, end_ms):
            until = "listed" if rec.delisted_after_ms is None else format_utc(rec.delisted_after_ms)
            raise SymbolNotListedError(
                f"{symbol}: requested [{format_utc(start_ms)}, {format_utc(end_ms)}] is outside the listed window "
                f"[{format_utc(rec.listed_from_ms)}, {until}]"
            )
        return rec


__all__ = [
    "COLUMNS",
    "DEFAULT_REGISTRY_PATH",
    "NO_SUCCESSOR",
    "Rename",
    "SymbolNotListedError",
    "SymbolRecord",
    "SymbolRegistry",
    "SymbolRegistryError",
    "UnknownSymbolError",
]
