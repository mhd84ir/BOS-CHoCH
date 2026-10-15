"""Risk cannot be bypassed (plan H.2, matrix row "Risk cannot be bypassed" / "Fail-closed"): E-15 half.

The OMS half (unapproved / consumed / unknown / mismatched nonces, the adapter refusing a strategy)
lives in ``tests/test_oms.py`` (E-16).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.types import ApprovedOrder, RiskDecision
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import RiskPolicy
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import make_bar

EQUITY = Decimal("2000")


def _bar(i: int = 0) -> object:
    return make_bar(i, 50_000, 50_050, 49_950, 50_000)


@pytest.fixture
def engine(tmp_path: Path) -> RiskEngine:
    return RiskEngine(
        RiskPolicy.from_yaml(),
        ApprovalLedger(tmp_path / "approvals.db"),
        AuditLog(tmp_path / "audit.jsonl"),
        session_id="test-session",
        git_sha="deadbeef",
    )


def test_risk_exception_fails_closed(engine: RiskEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    bar, book = make_bar(0, 50_000, 50_050, 49_950, 50_000), FakeBook(EQUITY)
    engine.on_bar(book, market(bar))

    def boom(symbol: str) -> object:
        raise RuntimeError("registry exploded")

    monkeypatch.setattr(engine.policy.registry, "get", boom)
    d = engine.evaluate(intent(bar, "buy"), book, market(bar))
    assert not d.approved and d.approved_order is None
    assert d.reasons == ("exception:RuntimeError:registry exploded",)
    monkeypatch.undo()
    # every further intent of the same bar is rejected (plan D.4), the next bar works again
    d2 = engine.evaluate(intent(bar, "buy"), book, market(bar))
    assert d2.reasons == ("risk_engine_exception_this_bar",)
    nxt = make_bar(1, 50_000, 50_050, 49_950, 50_000)
    engine.on_bar(book, market(nxt))
    assert engine.evaluate(intent(nxt, "buy"), book, market(nxt)).approved
    assert engine.ledger.count() == 1
    # a non-intent is a type-layer violation (plan H.2): TypeError, never a decision
    with pytest.raises(TypeError):
        engine.evaluate("not an intent", book, market(nxt))  # type: ignore[arg-type]


def test_nonce_recorded_exactly_once_and_consumed_once(engine: RiskEngine) -> None:
    bar, book = make_bar(0, 50_000, 50_050, 49_950, 50_000), FakeBook(EQUITY)
    engine.on_bar(book, market(bar))
    d = engine.evaluate(intent(bar, "buy"), book, market(bar))
    assert d.approved and isinstance(d.approved_order, ApprovedOrder)
    order = d.approved_order
    assert engine.ledger.count() == 1
    entry = engine.ledger.get(order.nonce)
    assert entry is not None and entry.intent_hash == d.intent.intent_hash() and not entry.consumed
    assert engine.ledger.consume(order.nonce, d.intent.intent_hash()) is True
    assert engine.ledger.consume(order.nonce, d.intent.intent_hash()) is False
    # a second approval of an identical intent gets a different nonce and id (sequence number)
    d2 = engine.evaluate(intent(bar, "buy"), book, market(bar))
    assert d2.approved and d2.approved_order is not None
    assert d2.approved_order.nonce != order.nonce and d2.approved_order.client_order_id != order.client_order_id
    assert engine.ledger.count() == 2 and engine.mints == 2


def test_ledger_refusal_fails_the_mint(engine: RiskEngine) -> None:
    bar, book = make_bar(0, 50_000, 50_050, 49_950, 50_000), FakeBook(EQUITY)
    engine.on_bar(book, market(bar))
    engine.ledger.close()
    d = engine.evaluate(intent(bar, "buy"), book, market(bar))
    assert not d.approved and d.reasons[0].startswith("ledger_refused")


def test_rejected_decision_carries_no_approved_order(engine: RiskEngine) -> None:
    bar, book = make_bar(0, 50_000, 50_050, 49_950, 50_000), FakeBook(EQUITY)
    engine.on_bar(book, market(bar))
    d = engine.evaluate(intent(bar, "buy", "5"), book, market(bar))
    assert isinstance(d, RiskDecision) and not d.approved
    assert d.approved_order is None and d.approved_notional_usd == 0
    with pytest.raises(ValueError):
        RiskDecision(d.intent, False, Decimal(0), (), ApprovedOrder("x", d.intent, Decimal(5), "n", 0))


def test_audit_trail_has_one_line_per_evaluate_and_is_append_only(engine: RiskEngine, tmp_path: Path) -> None:
    bar, book = make_bar(0, 50_000, 50_050, 49_950, 50_000), FakeBook(EQUITY)
    engine.on_bar(book, market(bar))
    engine.evaluate(intent(bar, "buy"), book, market(bar))
    engine.evaluate(intent(bar, "buy", "1"), book, market(bar))
    book.equity_usd = Decimal("1500")
    engine.on_bar(book, market(make_bar(1, 50_000, 50_050, 49_950, 50_000)))  # -25 %: drawdown halt → action line
    assert engine.audit is not None
    engine.audit.close()
    lines = list(AuditLog.read(tmp_path / "audit.jsonl"))
    decisions = [ln for ln in lines if ln["kind"] == "decision"]
    actions = [ln for ln in lines if ln["kind"] == "risk_action"]
    assert len(decisions) == 2 and len(actions) == 1
    first = decisions[0]
    assert first["session_id"] == "test-session" and first["git_sha"] == "deadbeef"
    assert set(first) >= {"ts_ms", "intent", "decision", "limits", "state", "market", "seq"}
    assert first["decision"]["approved"] is True and first["decision"]["nonce"]
    assert decisions[1]["decision"]["approved"] is False and decisions[1]["decision"]["reasons"]
    assert first["limits"]["max_position_notional_usd"] == "5000"
    assert actions[0]["flatten_all"] is True and actions[0]["reasons"][0].startswith("drawdown_halt")
    # reopening appends; nothing is ever truncated
    with AuditLog(tmp_path / "audit.jsonl") as again:
        again.append({"kind": "note"})
    assert len(list(AuditLog.read(tmp_path / "audit.jsonl"))) == 4
    assert SYMBOL == first["intent"]["symbol"]
