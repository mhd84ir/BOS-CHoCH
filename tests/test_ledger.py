"""Approval ledger (plan task E-15, H.2 runtime layer): single-use nonces keyed by intent hash, durable on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from cts.risk.ledger import ApprovalLedger, LedgerError


def test_record_then_consume_exactly_once(tmp_path: Path) -> None:
    with ApprovalLedger(tmp_path / "approvals.db") as ledger:
        ledger.record("n1", "h1", 1000)
        assert ledger.count() == 1 and ledger.count(consumed=False) == 1
        entry = ledger.get("n1")
        assert entry is not None and (entry.intent_hash, entry.issued_at_ms, entry.consumed) == ("h1", 1000, False)
        assert ledger.consume("n1", "h1") is True
        assert ledger.consume("n1", "h1") is False, "a replayed approval is already consumed"
        assert ledger.count(consumed=True) == 1
        assert ledger.is_consumed("n1", "h1") and not ledger.is_consumed("n1", "other")


def test_unknown_and_mismatched_nonces_do_not_consume(tmp_path: Path) -> None:
    with ApprovalLedger(tmp_path / "approvals.db") as ledger:
        ledger.record("n1", "h1", 1)
        assert ledger.consume("missing", "h1") is False
        assert ledger.consume("n1", "tampered") is False, "a tampered intent fails the hash match"
        assert ledger.consume("n1", "h1") is True
        assert ledger.get("missing") is None


def test_duplicate_nonce_is_refused(tmp_path: Path) -> None:
    with ApprovalLedger(tmp_path / "approvals.db") as ledger:
        ledger.record("n1", "h1", 1)
        with pytest.raises(LedgerError):
            ledger.record("n1", "h2", 2)
        with pytest.raises(LedgerError):
            ledger.record("", "h2", 2)
        assert ledger.count() == 1


def test_ledger_survives_restart(tmp_path: Path) -> None:
    path = tmp_path / "state" / "approvals.db"
    first = ApprovalLedger(path)
    first.record("n1", "h1", 1)
    first.record("n2", "h2", 2)
    assert first.consume("n1", "h1")
    first.close()
    second = ApprovalLedger(path)
    assert second.count() == 2
    assert second.consume("n1", "h1") is False, "consumed stays consumed after a restart"
    assert second.consume("n2", "h2") is True
    second.close()
    third = ApprovalLedger(path)
    assert third.count(consumed=True) == 2
    third.close()
    with pytest.raises(LedgerError):
        third.record("n3", "h3", 3)


def test_memory_ledger_for_tests() -> None:
    ledger = ApprovalLedger(":memory:")
    ledger.record("n", "h", 0)
    assert ledger.consume("n", "h") and ledger.path is None
