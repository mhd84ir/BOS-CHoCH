"""A complete risk → OMS → simulator stack on a temp directory, for the E-16 tests."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from cts.core.types import ApprovedOrder, Bar, RiskDecision
from cts.execution.book import PortfolioState
from cts.execution.oms import OmsStore, OrderManagementSystem
from cts.execution.sim import SimConfig, SimulatedExchange
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import RiskPolicy
from tests.risk_helpers import intent, market


@dataclass
class Venue:
    policy: RiskPolicy
    ledger: ApprovalLedger
    engine: RiskEngine
    book: PortfolioState
    store: OmsStore
    oms: OrderManagementSystem
    sim: SimulatedExchange
    config: SimConfig

    def on_bar(self, bar: Bar, **market_kw: object) -> None:
        self.engine.on_bar(self.book, market(bar, **market_kw))  # type: ignore[arg-type]

    def decide(
        self, bar: Bar, side: str, notional: str | Decimal = "1000", *, reduce_only: bool = False
    ) -> RiskDecision:
        return self.engine.evaluate(intent(bar, side, notional, reduce_only=reduce_only), self.book, market(bar))

    def order(
        self, bar: Bar, side: str, notional: str | Decimal = "1000", *, reduce_only: bool = False
    ) -> ApprovedOrder:
        decision = self.decide(bar, side, notional, reduce_only=reduce_only)
        assert decision.approved, decision.reasons
        return self.oms.submit(decision)


def make_venue(
    tmp_path: Path,
    *,
    config: SimConfig | None = None,
    policy: RiskPolicy | None = None,
    equity: Decimal | None = None,
) -> Venue:
    cfg = config or SimConfig()
    pol = policy or RiskPolicy.from_yaml()
    ledger = ApprovalLedger(tmp_path / "state" / "approvals.db")
    engine = RiskEngine(pol, ledger, AuditLog(tmp_path / "audit.jsonl"), session_id="venue-test")
    book = PortfolioState(equity if equity is not None else cfg.initial_equity_usd)
    store = OmsStore(tmp_path / "state" / "oms.db")
    oms = OrderManagementSystem(ledger, store)
    sim = SimulatedExchange(cfg, book, oms)
    oms.attach_adapter(sim)
    return Venue(pol, ledger, engine, book, store, oms, sim, cfg)
