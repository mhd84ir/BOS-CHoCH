"""Order management: the state machine between a risk decision and the venue (plan task E-16, H.2 runtime layer).

States: ``PENDING → SUBMITTED → PARTIAL → FILLED | CANCELLED | REJECTED``, persisted in
SQLite (``state/oms.db``: one row per order, an append-only transition log, a fill log).

:meth:`OrderManagementSystem.submit` takes a :class:`~cts.core.types.RiskDecision`, never an
intent or a bare order (passing anything else is a ``TypeError``, plan H.2 type layer), and
accepts it only when ``decision.approved`` is true, ``decision.approved_order`` is an
``ApprovedOrder`` and ``ledger.consume(nonce, intent_hash)`` returns True; everything else is
an :class:`UnapprovedOrderError` logged at CRITICAL. The adapters accept only orders the OMS
has consumed: :class:`SimulatedExchange` and later ``ccxt_adapter`` check
``ledger.is_consumed`` on ``place``.

Reconciliation (plan D.4, E-28 in full) is fail-closed and never auto-corrects: it reports
every difference between a venue snapshot and the book; the caller halts.
"""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from cts.core.types import ZERO, ApprovedOrder, Fill, RiskDecision
from cts.execution.book import PortfolioState
from cts.risk.ledger import ApprovalLedger

log = logging.getLogger("cts.execution.oms")

DEFAULT_OMS_PATH: Final[Path] = Path("state") / "oms.db"
MEMORY: Final[str] = ":memory:"


class OrderState(StrEnum):
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


TRANSITIONS: Final[Mapping[OrderState, frozenset[OrderState]]] = {
    OrderState.PENDING: frozenset({OrderState.SUBMITTED, OrderState.REJECTED, OrderState.CANCELLED}),
    OrderState.SUBMITTED: frozenset({OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELLED, OrderState.REJECTED}),
    OrderState.PARTIAL: frozenset({OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELLED}),
    OrderState.FILLED: frozenset(),
    OrderState.CANCELLED: frozenset(),
    OrderState.REJECTED: frozenset(),
}
TERMINAL: Final[frozenset[OrderState]] = frozenset({OrderState.FILLED, OrderState.CANCELLED, OrderState.REJECTED})
OPEN_STATES: Final[frozenset[OrderState]] = frozenset({OrderState.PENDING, OrderState.SUBMITTED, OrderState.PARTIAL})


class UnapprovedOrderError(PermissionError):
    """A decision that the risk engine did not approve, or whose approval is not in the ledger."""


class IllegalTransitionError(RuntimeError):
    """The order state machine refused a transition."""


class StateCorruptionError(RuntimeError):
    """OMS, book and venue disagree (plan D.4: dump state, abort the run)."""


@dataclass(frozen=True, slots=True)
class OrderRecord:
    client_order_id: str
    nonce: str
    intent_hash: str
    symbol: str
    strategy_id: str
    side: str
    reduce_only: bool
    approved_notional_usd: Decimal
    filled_notional_usd: Decimal
    filled_quantity: Decimal
    state: OrderState
    created_ms: int
    updated_ms: int
    reason: str

    @property
    def remaining_notional_usd(self) -> Decimal:
        return max(self.approved_notional_usd - self.filled_notional_usd, ZERO)


@dataclass(frozen=True, slots=True)
class ExchangeSnapshot:
    """What the venue says it holds (signed quantities) and which client order ids are still open."""

    ts_ms: int
    positions: Mapping[str, Decimal]
    open_orders: tuple[str, ...]
    balance_usd: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ReconcileResult:
    consistent: bool
    differences: tuple[str, ...]


class ExecutionAdapter(Protocol):
    def place(self, order: ApprovedOrder) -> None: ...

    def cancel(self, client_order_id: str) -> None: ...

    def snapshot(self) -> ExchangeSnapshot: ...


_SCHEMA: Final[str] = """
CREATE TABLE IF NOT EXISTS orders (
    client_order_id       TEXT PRIMARY KEY,
    nonce                 TEXT NOT NULL,
    intent_hash           TEXT NOT NULL,
    symbol                TEXT NOT NULL,
    strategy_id           TEXT NOT NULL,
    side                  TEXT NOT NULL,
    reduce_only           INTEGER NOT NULL,
    approved_notional_usd TEXT NOT NULL,
    filled_notional_usd   TEXT NOT NULL,
    filled_quantity       TEXT NOT NULL,
    state                 TEXT NOT NULL,
    created_ms            INTEGER NOT NULL,
    updated_ms            INTEGER NOT NULL,
    reason                TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transitions (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id TEXT NOT NULL,
    from_state      TEXT,
    to_state        TEXT NOT NULL,
    ts_ms           INTEGER NOT NULL,
    reason          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS fills (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id TEXT NOT NULL,
    fill_time_ms    INTEGER NOT NULL,
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL,
    price           TEXT NOT NULL,
    quantity        TEXT NOT NULL,
    fee_usd         TEXT NOT NULL,
    is_maker        INTEGER NOT NULL,
    is_liquidation  INTEGER NOT NULL
);
"""


class OmsStore:
    """SQLite persistence of orders, transitions and fills."""

    def __init__(self, path: str | Path = DEFAULT_OMS_PATH) -> None:
        self.path = Path(path) if str(path) != MEMORY else None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path) if self.path is not None else MEMORY, isolation_level=None)
        if self.path is not None:
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def upsert(self, rec: OrderRecord) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rec.client_order_id,
                rec.nonce,
                rec.intent_hash,
                rec.symbol,
                rec.strategy_id,
                rec.side,
                int(rec.reduce_only),
                str(rec.approved_notional_usd),
                str(rec.filled_notional_usd),
                str(rec.filled_quantity),
                rec.state.value,
                rec.created_ms,
                rec.updated_ms,
                rec.reason,
            ),
        )

    def get(self, client_order_id: str) -> OrderRecord | None:
        row = self._conn.execute("SELECT * FROM orders WHERE client_order_id = ?", (client_order_id,)).fetchone()
        return None if row is None else self._row(row)

    def orders(self, states: frozenset[OrderState] | None = None) -> list[OrderRecord]:
        rows = self._conn.execute("SELECT * FROM orders ORDER BY created_ms, client_order_id").fetchall()
        out = [self._row(r) for r in rows]
        return out if states is None else [o for o in out if o.state in states]

    def transition(
        self,
        client_order_id: str,
        from_state: OrderState | None,
        to_state: OrderState,
        ts_ms: int,
        reason: str,
    ) -> None:
        self._conn.execute(
            "INSERT INTO transitions (client_order_id, from_state, to_state, ts_ms, reason) VALUES (?, ?, ?, ?, ?)",
            (client_order_id, None if from_state is None else from_state.value, to_state.value, ts_ms, reason),
        )

    def transitions(self, client_order_id: str) -> list[tuple[str | None, str, int, str]]:
        rows = self._conn.execute(
            "SELECT from_state, to_state, ts_ms, reason FROM transitions WHERE client_order_id = ? ORDER BY seq",
            (client_order_id,),
        ).fetchall()
        return [(r[0], r[1], int(r[2]), r[3]) for r in rows]

    def record_fill(self, fill: Fill) -> None:
        self._conn.execute(
            "INSERT INTO fills (client_order_id, fill_time_ms, symbol, side, price, quantity, fee_usd, is_maker, "
            "is_liquidation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fill.client_order_id,
                fill.fill_time_ms,
                fill.symbol,
                fill.side,
                str(fill.price),
                str(fill.quantity),
                str(fill.fee_usd),
                int(fill.is_maker),
                int(fill.is_liquidation),
            ),
        )

    def fill_count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0])

    @staticmethod
    def _row(row: tuple[object, ...]) -> OrderRecord:
        return OrderRecord(
            client_order_id=str(row[0]),
            nonce=str(row[1]),
            intent_hash=str(row[2]),
            symbol=str(row[3]),
            strategy_id=str(row[4]),
            side=str(row[5]),
            reduce_only=bool(row[6]),
            approved_notional_usd=Decimal(str(row[7])),
            filled_notional_usd=Decimal(str(row[8])),
            filled_quantity=Decimal(str(row[9])),
            state=OrderState(str(row[10])),
            created_ms=int(str(row[11])),
            updated_ms=int(str(row[12])),
            reason=str(row[13]),
        )


class OrderManagementSystem:
    def __init__(self, ledger: ApprovalLedger, store: OmsStore, adapter: ExecutionAdapter | None = None) -> None:
        self.ledger = ledger
        self.store = store
        self._adapter = adapter
        self._submitted = 0
        self._refused = 0

    @property
    def submitted(self) -> int:
        return self._submitted

    @property
    def refused(self) -> int:
        return self._refused

    def attach_adapter(self, adapter: ExecutionAdapter) -> None:
        self._adapter = adapter

    # ---- submit: the three checks of plan H.2 ------------------------------------------

    def submit(self, decision: RiskDecision) -> ApprovedOrder:
        if not isinstance(decision, RiskDecision):
            raise TypeError("OMS.submit() takes a RiskDecision (plan H.2 type layer)")
        order = decision.approved_order
        if not decision.approved or not isinstance(order, ApprovedOrder):
            self._refuse("decision not approved or without an ApprovedOrder")
        assert order is not None
        intent_hash = order.intent.intent_hash()
        if not self.ledger.consume(order.nonce, intent_hash):
            self._refuse(f"nonce {order.nonce[:12]}… unknown, mismatched or already consumed")
        if self.store.get(order.client_order_id) is not None:
            self._refuse(f"duplicate client_order_id {order.client_order_id}")
        rec = OrderRecord(
            client_order_id=order.client_order_id,
            nonce=order.nonce,
            intent_hash=intent_hash,
            symbol=order.intent.symbol,
            strategy_id=order.intent.strategy_id,
            side=order.intent.side,
            reduce_only=order.intent.reduce_only,
            approved_notional_usd=order.notional_usd,
            filled_notional_usd=ZERO,
            filled_quantity=ZERO,
            state=OrderState.PENDING,
            created_ms=order.issued_at_ms,
            updated_ms=order.issued_at_ms,
            reason="",
        )
        self.store.upsert(rec)
        self.store.transition(rec.client_order_id, None, OrderState.PENDING, order.issued_at_ms, "submitted")
        self._submitted += 1
        if self._adapter is not None:
            try:
                self._adapter.place(order)
            except Exception as exc:
                self._move(rec, OrderState.REJECTED, order.issued_at_ms, f"adapter:{type(exc).__name__}:{exc}")
                raise
            self._move(rec, OrderState.SUBMITTED, order.issued_at_ms, "placed")
        return order

    def _refuse(self, why: str) -> None:
        self._refused += 1
        log.critical("OMS refused an order: %s", why)
        raise UnapprovedOrderError(why)

    # ---- venue callbacks ----------------------------------------------------------------

    def on_fill(self, fill: Fill, *, complete: bool) -> OrderRecord:
        rec = self.order(fill.client_order_id)
        if rec.state not in (OrderState.SUBMITTED, OrderState.PARTIAL):
            raise IllegalTransitionError(f"{rec.client_order_id}: fill in state {rec.state}")
        if fill.symbol != rec.symbol or fill.side != rec.side:
            raise StateCorruptionError(f"{rec.client_order_id}: fill does not match the order")
        self.store.record_fill(fill)
        updated = dataclasses.replace(
            rec,
            filled_notional_usd=rec.filled_notional_usd + fill.notional_usd,
            filled_quantity=rec.filled_quantity + fill.quantity,
        )
        return self._move(updated, OrderState.FILLED if complete else OrderState.PARTIAL, fill.fill_time_ms, "fill")

    def cancel(self, client_order_id: str, ts_ms: int, reason: str) -> OrderRecord:
        rec = self.order(client_order_id)
        if self._adapter is not None and rec.state in (OrderState.SUBMITTED, OrderState.PARTIAL):
            self._adapter.cancel(client_order_id)
        return self._move(rec, OrderState.CANCELLED, ts_ms, reason)

    def reject(self, client_order_id: str, ts_ms: int, reason: str) -> OrderRecord:
        return self._move(self.order(client_order_id), OrderState.REJECTED, ts_ms, reason)

    def _move(self, rec: OrderRecord, to_state: OrderState, ts_ms: int, reason: str) -> OrderRecord:
        if to_state not in TRANSITIONS[rec.state]:
            raise IllegalTransitionError(f"{rec.client_order_id}: {rec.state} → {to_state} is not allowed")
        updated = dataclasses.replace(rec, state=to_state, updated_ms=ts_ms, reason=reason)
        self.store.upsert(updated)
        self.store.transition(rec.client_order_id, rec.state, to_state, ts_ms, reason)
        return updated

    # ---- queries ------------------------------------------------------------------------

    def order(self, client_order_id: str) -> OrderRecord:
        rec = self.store.get(client_order_id)
        if rec is None:
            raise KeyError(f"unknown order {client_order_id}")
        return rec

    def open_orders(self) -> list[OrderRecord]:
        return self.store.orders(OPEN_STATES)

    def orders(self, states: frozenset[OrderState] | None = None) -> list[OrderRecord]:
        return self.store.orders(states)

    def fill_count(self) -> int:
        return self.store.fill_count()

    # ---- reconciliation (never auto-corrects) -------------------------------------------

    def reconcile(self, snapshot: ExchangeSnapshot, book: PortfolioState) -> ReconcileResult:
        diffs: list[str] = []
        ours = {s: p.quantity for s, p in book.positions.items()}
        theirs = {s: q for s, q in snapshot.positions.items() if q != ZERO}
        for symbol in sorted(set(ours) | set(theirs)):
            a, b = ours.get(symbol, ZERO), theirs.get(symbol, ZERO)
            if a != b:
                diffs.append(f"position {symbol}: book {a} vs venue {b}")
        open_ids = {o.client_order_id for o in self.open_orders() if o.state != OrderState.PENDING}
        venue_ids = set(snapshot.open_orders)
        for cid in sorted(open_ids - venue_ids):
            diffs.append(f"order {cid}: open in the OMS, unknown to the venue")
        for cid in sorted(venue_ids - open_ids):
            diffs.append(f"order {cid}: open at the venue, not open in the OMS")
        return ReconcileResult(consistent=not diffs, differences=tuple(diffs))


__all__ = [
    "DEFAULT_OMS_PATH",
    "OPEN_STATES",
    "TERMINAL",
    "TRANSITIONS",
    "ExchangeSnapshot",
    "ExecutionAdapter",
    "IllegalTransitionError",
    "OmsStore",
    "OrderManagementSystem",
    "OrderRecord",
    "OrderState",
    "ReconcileResult",
    "StateCorruptionError",
    "UnapprovedOrderError",
]
