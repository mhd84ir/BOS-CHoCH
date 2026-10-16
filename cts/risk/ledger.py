"""Approval ledger: persisted single-use nonces keyed by intent hash (plan task E-15, H.2 runtime layer).

``RiskEngine.evaluate`` is the only writer (:meth:`ApprovalLedger.record`, one row per mint) and
the OMS the only consumer (:meth:`ApprovalLedger.consume`, true exactly once). The ledger is a
SQLite file (``state/approvals.db`` in paper/live, a per-run file in backtests) so a restart
cannot resurrect a consumed approval: a hand-built ``ApprovedOrder`` has no row, a replayed one
is already consumed, a tampered one fails the intent-hash match.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Final

DEFAULT_LEDGER_PATH: Final[Path] = Path("state") / "approvals.db"
MEMORY: Final[str] = ":memory:"

_SCHEMA: Final[str] = """
CREATE TABLE IF NOT EXISTS approvals (
    nonce        TEXT PRIMARY KEY,
    intent_hash  TEXT NOT NULL,
    issued_at_ms INTEGER NOT NULL,
    record_seq   INTEGER NOT NULL,
    consumed     INTEGER NOT NULL DEFAULT 0,
    consume_seq  INTEGER
);
CREATE INDEX IF NOT EXISTS approvals_intent ON approvals (intent_hash);
"""


class LedgerError(RuntimeError):
    """A write the ledger must refuse (duplicate nonce, closed ledger)."""


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    nonce: str
    intent_hash: str
    issued_at_ms: int
    record_seq: int
    consumed: bool
    consume_seq: int | None


class ApprovalLedger:
    def __init__(self, path: str | Path = DEFAULT_LEDGER_PATH) -> None:
        self.path = Path(path) if str(path) != MEMORY else None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path) if self.path is not None else MEMORY, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL") if self.path is not None else None
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)
        self._closed = False

    # ---- lifecycle --------------------------------------------------------------------

    def close(self) -> None:
        if not self._closed:
            self._conn.close()
            self._closed = True

    def __enter__(self) -> ApprovalLedger:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _check_open(self) -> None:
        if self._closed:
            raise LedgerError("ledger is closed")

    # ---- the two operations of plan D.2 -----------------------------------------------

    def record(self, nonce: str, intent_hash: str, issued_at_ms: int) -> None:
        """Write a fresh nonce; a duplicate nonce is a :class:`LedgerError` (the mint must then fail)."""
        self._check_open()
        if not nonce or not intent_hash:
            raise LedgerError("nonce and intent_hash are required")
        seq = self._next_seq("record_seq")
        try:
            self._conn.execute(
                "INSERT INTO approvals (nonce, intent_hash, issued_at_ms, record_seq) VALUES (?, ?, ?, ?)",
                (nonce, intent_hash, int(issued_at_ms), seq),
            )
        except sqlite3.IntegrityError as exc:
            raise LedgerError(f"nonce {nonce[:12]}… already recorded") from exc

    def consume(self, nonce: str, intent_hash: str) -> bool:
        """True exactly once per recorded ``(nonce, intent_hash)``; False if unknown, mismatched or consumed."""
        self._check_open()
        seq = self._next_seq("consume_seq")
        cur = self._conn.execute(
            "UPDATE approvals SET consumed = 1, consume_seq = ? WHERE nonce = ? AND intent_hash = ? AND consumed = 0",
            (seq, nonce, intent_hash),
        )
        return cur.rowcount == 1

    # ---- read side --------------------------------------------------------------------

    def get(self, nonce: str) -> LedgerEntry | None:
        self._check_open()
        row = self._conn.execute(
            "SELECT nonce, intent_hash, issued_at_ms, record_seq, consumed, consume_seq FROM approvals WHERE nonce = ?",
            (nonce,),
        ).fetchone()
        if row is None:
            return None
        return LedgerEntry(row[0], row[1], int(row[2]), int(row[3]), bool(row[4]), row[5])

    def is_consumed(self, nonce: str, intent_hash: str) -> bool:
        """True only for a recorded, matching and already consumed approval (what an adapter may accept)."""
        entry = self.get(nonce)
        return entry is not None and entry.intent_hash == intent_hash and entry.consumed

    def count(self, *, consumed: bool | None = None) -> int:
        self._check_open()
        if consumed is None:
            row = self._conn.execute("SELECT COUNT(*) FROM approvals").fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) FROM approvals WHERE consumed = ?", (int(consumed),)).fetchone()
        return int(row[0])

    def _next_seq(self, column: str) -> int:
        row = self._conn.execute(f"SELECT COALESCE(MAX({column}), 0) + 1 FROM approvals").fetchone()  # noqa: S608
        return int(row[0])


__all__ = ["DEFAULT_LEDGER_PATH", "MEMORY", "ApprovalLedger", "LedgerEntry", "LedgerError"]
