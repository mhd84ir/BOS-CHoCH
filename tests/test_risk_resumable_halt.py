"""Halt with resume and the permanent stop (docs/RISK_POLICY.md §3, task E-33).

The two limit keys are optional: ``config/risk/phase1.yaml`` (family H1) sets neither, so the H1
engine behaviour and the H1 hashes are untouched (the existing halt tests in
``tests/test_risk_limits.py`` and ``tests/test_harness.py`` stay as they are and still pass).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.result import read_jsonl
from cts.config.loader import OPTIONAL_RISK_LIMIT_KEYS, RISK_LIMIT_KEYS, ConfigError, RiskLimits, load_risk_limits
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar, RiskDecision
from cts.data.symbol_registry import SymbolRegistry
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, RiskPolicy
from tests.harness_helpers import run_synthetic
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import make_bar, random_walk_bars

ROOT = Path(__file__).resolve().parent.parent
EXPORT = ROOT / "docs" / "decisions" / "gate_c_evidence" / "registry_export.json"
EQUITY = Decimal("2000")
P = Decimal("50000")
H1_LIMITS: Mapping[str, object] = {
    "max_position_notional_usd": 5000,
    "max_order_notional_usd": 1000,
    "min_order_notional_usd": 100,
    "max_leverage": 1.0,
    "max_daily_loss_pct": 3.0,
    "drawdown_halt_pct": 15.0,
    "max_funding_rate_abs": 0.003,
    "max_realized_vol_multiple": 3.0,
    "stale_bar_intervals": 2,
}


def resumable_limits(*, cooldown: int | None = 48, stop: float | None = 25.0, daily: float = 3.0) -> RiskLimits:
    data: dict[str, object] = {**H1_LIMITS, "max_daily_loss_pct": daily}
    if cooldown is not None:
        data["drawdown_halt_cooldown_hours"] = cooldown
    if stop is not None:
        data["drawdown_stop_pct"] = stop
    return RiskLimits.from_mapping({"limits": data}, source="resumable-test")


def resumable_policy(**kw: object) -> RiskPolicy:
    return RiskPolicy(resumable_limits(**kw), SymbolRegistry.load(), MS_PER_HOUR)  # type: ignore[arg-type]


def _bar(i: int, close: float = 50_000.0) -> Bar:
    return make_bar(i, close, close * 1.001, close * 0.999, close)


def _rejected(decision: RiskDecision, prefix: str) -> None:
    assert not decision.approved and decision.approved_order is None, decision.reasons
    assert any(r.startswith(prefix) for r in decision.reasons), decision.reasons


def _reduce_only_passes(engine: RiskEngine, book: FakeBook, bar: Bar) -> None:
    book.set_position(SYMBOL, Decimal("-0.02"), P)
    assert engine.evaluate(intent(bar, "buy", "1000", reduce_only=True), book, market(bar)).approved
    book.set_position(SYMBOL, Decimal("0"), P)


class TestOptionalLimits:
    def test_phase1_sets_neither_key_and_its_hash_is_the_stage_4_one(self) -> None:
        limits = load_risk_limits(DEFAULT_RISK_CONFIG_PATH)
        assert limits.drawdown_halt_cooldown_hours is None and limits.drawdown_stop_pct is None
        assert not limits.halt_is_resumable
        export = json.loads(EXPORT.read_text(encoding="utf-8"))
        hashes = {t["risk_config_hash"] for t in export["trials"] if t["hypothesis_id"] == "H1"}
        assert hashes == {limits.config_hash}, "config/risk/phase1.yaml must hash exactly as in every H1 trial"
        policy = RiskPolicy.from_yaml()
        assert not policy.halt_is_resumable and policy.drawdown_halt_cooldown_ms is None
        assert policy.drawdown_stop_fraction is None
        snap = policy.snapshot()
        assert snap["drawdown_halt_cooldown_hours"] is None and snap["drawdown_stop_pct"] is None

    def test_both_keys_parse_and_are_exposed_by_the_policy(self) -> None:
        limits = resumable_limits()
        assert limits.drawdown_halt_cooldown_hours == 48 and limits.drawdown_stop_pct == Decimal("25.0")
        assert limits.halt_is_resumable and limits.drawdown_halt_pct == Decimal("15.0")
        assert set(OPTIONAL_RISK_LIMIT_KEYS) == {"drawdown_halt_cooldown_hours", "drawdown_stop_pct"}
        assert not set(OPTIONAL_RISK_LIMIT_KEYS) & set(RISK_LIMIT_KEYS)
        assert limits.config_hash != resumable_limits(cooldown=None, stop=None).config_hash
        plain = RiskLimits.from_mapping({"limits": H1_LIMITS})
        assert resumable_limits(cooldown=None, stop=None).config_hash == plain.config_hash
        policy = resumable_policy()
        assert policy.halt_is_resumable and policy.drawdown_halt_cooldown_ms == 48 * MS_PER_HOUR
        assert policy.drawdown_stop_fraction == Decimal("0.25")
        snap = policy.snapshot()
        assert snap["drawdown_halt_cooldown_hours"] == 48 and snap["drawdown_stop_pct"] == "25.0"
        assert policy.policy_hash != RiskPolicy.from_yaml().policy_hash

    def test_invalid_values_are_refused(self) -> None:
        with pytest.raises(ConfigError, match="drawdown_halt_cooldown_hours.*>= 1"):
            resumable_limits(cooldown=0)
        with pytest.raises(ConfigError, match="integer"):
            RiskLimits.from_mapping({"limits": {**H1_LIMITS, "drawdown_halt_cooldown_hours": 1.5}})
        with pytest.raises(ConfigError, match="integer"):
            RiskLimits.from_mapping({"limits": {**H1_LIMITS, "drawdown_halt_cooldown_hours": None}})
        with pytest.raises(ConfigError, match="must exceed drawdown_halt_pct"):
            resumable_limits(stop=15.0)
        with pytest.raises(ConfigError, match="must exceed drawdown_halt_pct"):
            resumable_limits(stop=10.0)
        with pytest.raises(ConfigError, match="unknown"):
            RiskLimits.from_mapping({"limits": {**H1_LIMITS, "drawdown_resume_pct": 5}})
        assert resumable_limits(cooldown=1, stop=15.01).drawdown_halt_cooldown_hours == 1
        assert resumable_limits(cooldown=None).drawdown_stop_pct == Decimal("25.0"), "each key is independent"
        assert resumable_limits(stop=None).drawdown_halt_cooldown_hours == 48


class TestResumableHalt:
    def test_halt_cooldown_resume_with_peak_reset_then_a_fresh_halt(self, tmp_path: Path) -> None:
        audit = AuditLog(tmp_path / "audit.jsonl")
        engine = RiskEngine(resumable_policy(stop=None, daily=1000.0), ApprovalLedger(":memory:"), audit)
        book = FakeBook(EQUITY)
        bars = [_bar(i) for i in range(120)]
        engine.on_bar(book, market(bars[0]))
        assert engine.evaluate(intent(bars[0], "buy"), book, market(bars[0])).approved
        book.equity_usd = Decimal("1700")  # exactly -15 % from the reference peak 2000
        a = engine.on_bar(book, market(bars[1]))
        assert a.flatten_all and a.halted and not a.stopped and not a.resumed and a.new_exposure_blocked
        assert "drawdown_halt:0.1500" in a.reasons and engine.halts == 1 and engine.resumes == 0
        assert engine.halt_until_ms == bars[1].close_time_ms + 48 * MS_PER_HOUR
        _rejected(engine.evaluate(intent(bars[1], "buy"), book, market(bars[1])), "halted:drawdown_halt")
        _reduce_only_passes(engine, book, bars[1])
        # the cooldown: 47 more bar closes stay halted; a recovery of equity does not lift the halt
        for i in range(2, 49):
            book.equity_usd = Decimal("1700") if i % 2 else Decimal("1950")
            a = engine.on_bar(book, market(bars[i]))
            assert a.halted and not a.resumed and not a.flatten_all, i
            _rejected(engine.evaluate(intent(bars[i], "buy"), book, market(bars[i])), "halted")
            _reduce_only_passes(engine, book, bars[i])
        assert bars[49].close_time_ms == engine.halt_until_ms, "bar 49 closes exactly at halt_until"
        # resume at the first close >= halt_until, reference peak reset to the equity at that close
        book.equity_usd = Decimal("1700")
        a = engine.on_bar(book, market(bars[49]))
        assert a.resumed and not a.halted and not a.flatten_all and not a.new_exposure_blocked
        assert "drawdown_halt_resumed" in a.reasons
        assert engine.peak_equity == Decimal("1700") and engine.all_time_peak_equity == Decimal("2000")
        assert engine.halt_until_ms is None and engine.halt_reason == "" and engine.resumes == 1
        assert engine.evaluate(intent(bars[49], "buy"), book, market(bars[49])).approved, "may re-enter at once"
        # a second halt needs a fresh 15 % from the new reference peak: -13.5 % is not enough, -15 % is
        book.equity_usd = Decimal("1470.5")
        a = engine.on_bar(book, market(bars[50]))
        assert not a.halted and engine.halts == 1 and engine.peak_equity == Decimal("1700")
        book.equity_usd = Decimal("1445")
        a = engine.on_bar(book, market(bars[51]))
        assert a.halted and a.flatten_all and engine.halts == 2
        assert engine.halt_until_ms == bars[51].close_time_ms + 48 * MS_PER_HOUR
        audit.close()
        actions = [r for r in read_jsonl(tmp_path / "audit.jsonl") if r["kind"] == "risk_action"]
        kinds = [str(r["reasons"][0]).split(":")[0] for r in actions]  # type: ignore[index]
        assert kinds == ["drawdown_halt", "drawdown_halt_resumed", "drawdown_halt"]
        resume = actions[1]["resume"]
        assert isinstance(resume, dict) and resume["automatic_backtest_resume"] is True
        assert resume["reference_peak_reset_to_usd"] == "1700" and resume["previous_reference_peak_usd"] == "2000"
        assert "no operator" in str(resume["note"]) and resume["halt_until_ms"] == bars[49].close_time_ms
        state = actions[1]["state"]
        assert isinstance(state, dict) and state["halts"] == 1 and state["resumes"] == 1 and state["halted"] is False
        assert "resume" not in actions[0] and "resume" not in actions[2]

    def test_daily_loss_state_is_not_reset_by_a_resume(self) -> None:
        engine = RiskEngine(resumable_policy(stop=None), ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        bars = [_bar(i) for i in range(60)]  # bar 48 closes at 2024-01-03 00:59:59.999, a new UTC day
        engine.on_bar(book, market(bars[0]))
        book.equity_usd = Decimal("1700")
        a = engine.on_bar(book, market(bars[1]))
        assert a.halted and engine.daily_loss_breached  # -15 % in one day breaches the 3 % rule too
        for i in range(2, 48):
            engine.on_bar(book, market(bars[i]))
        book.equity_usd = Decimal("1640")  # -3.5 % against the 1,700 start-of-day equity of 2024-01-03
        a = engine.on_bar(book, market(bars[48]))
        assert engine.daily_loss_breached and a.halted and not a.resumed
        a = engine.on_bar(book, market(bars[49]))
        assert a.resumed and not a.halted and engine.daily_loss_breached and a.new_exposure_blocked
        _rejected(engine.evaluate(intent(bars[49], "buy"), book, market(bars[49])), "daily_loss_limit")
        _reduce_only_passes(engine, book, bars[49])
        assert engine.peak_equity == Decimal("1640")

    def test_permanent_stop_from_the_all_time_peak_has_no_resume(self) -> None:
        engine = RiskEngine(resumable_policy(daily=1000.0), ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        bars = [_bar(i) for i in range(200)]
        engine.on_bar(book, market(bars[0]))
        book.equity_usd = Decimal("1700")
        assert engine.on_bar(book, market(bars[1])).halted
        for i in range(2, 49):
            engine.on_bar(book, market(bars[i]))
        a = engine.on_bar(book, market(bars[49]))
        assert a.resumed and engine.peak_equity == Decimal("1700")
        # -25 % from the all-time peak (2000) is only -11.8 % from the reference peak: the stop fires, not a halt
        book.equity_usd = Decimal("1500")
        a = engine.on_bar(book, market(bars[50]))
        assert a.stopped and a.flatten_all and not a.halted and a.new_exposure_blocked
        assert "drawdown_stop:0.2500" in a.reasons and engine.stopped and engine.halts == 1
        assert engine.stop_reason == "drawdown_stop:0.2500" and engine.halt_until_ms is None
        _rejected(engine.evaluate(intent(bars[50], "buy"), book, market(bars[50])), "stopped:drawdown_stop")
        _reduce_only_passes(engine, book, bars[50])
        book.equity_usd = Decimal("2500")  # a full recovery does not lift the stop, nor does any cooldown
        for i in range(51, 200):
            a = engine.on_bar(book, market(bars[i]))
            assert a.stopped and not a.resumed and not a.flatten_all and not a.halted
        _rejected(engine.evaluate(intent(bars[199], "buy"), book, market(bars[199])), "stopped")
        _reduce_only_passes(engine, book, bars[199])
        assert engine.resumes == 1 and engine.all_time_peak_equity == Decimal("2500")

    def test_a_drop_past_the_stop_level_stops_without_a_halt(self) -> None:
        engine = RiskEngine(resumable_policy(daily=1000.0), ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        engine.on_bar(book, market(_bar(0)))
        book.equity_usd = Decimal("1400")  # -30 %: past both levels on one bar close
        a = engine.on_bar(book, market(_bar(1)))
        assert a.stopped and a.flatten_all and not a.halted and engine.halts == 0
        _rejected(engine.evaluate(intent(_bar(1), "buy"), book, market(_bar(1))), "stopped")

    def test_phase1_policy_keeps_the_permanent_halt(self) -> None:
        engine = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        bars = [_bar(i) for i in range(400)]
        engine.on_bar(book, market(bars[0]))
        book.equity_usd = Decimal("1700")
        a = engine.on_bar(book, market(bars[1]))
        assert a.halted and engine.halt_until_ms is None and not a.stopped
        book.equity_usd = Decimal("2500")
        for b in bars[2:]:
            a = engine.on_bar(book, market(b))
            assert a.halted and not a.resumed and not a.stopped
        assert engine.halts == 1 and engine.resumes == 0 and not engine.stopped
        _rejected(engine.evaluate(intent(bars[-1], "buy"), book, market(bars[-1])), "halted:drawdown_halt")
        book.equity_usd = Decimal("100")  # no stop level in phase1.yaml: nothing but the halt, ever
        assert not engine.on_bar(book, market(_bar(400))).stopped


class TestStateRoundTrip:
    EQUITIES = (
        [2000.0] * 10  # peak 2000
        + [1700.0] * 48  # bar 10: halt (-15 %); bars 11..57 cooldown
        + [1700.0]  # bar 58: resume, reference peak 1700
        + [1900.0] * 12  # bars 59..70: new reference peak 1900
        + [1600.0] * 48  # bar 71: second halt (-15.8 % from 1900; -20 % all-time: no stop); cooldown to 118
        + [1600.0]  # bar 119: resume
        + [1450.0] * 20  # bar 120: stop (-27.5 % from the all-time peak 2000)
    )

    @staticmethod
    def _step(engine: RiskEngine, book: FakeBook, bars: list[Bar], i: int, equity: float) -> tuple[object, ...]:
        book.equity_usd = Decimal(str(equity))
        actions = engine.on_bar(book, market(bars[i]))
        d: RiskDecision = engine.evaluate(intent(bars[i], "buy" if i % 3 else "sell"), book, market(bars[i]))
        order = d.approved_order
        return (actions, d.approved, d.approved_notional_usd, d.reasons, None if order is None else order.nonce)

    @pytest.mark.parametrize("split_at", [40, 60, 100, 125])
    def test_state_dict_round_trip_across_halt_resume_and_stop(self, split_at: int) -> None:
        policy = resumable_policy(daily=1000.0)
        bars = random_walk_bars(len(self.EQUITIES), seed=4, vol=0.01)
        full_engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        full = [self._step(full_engine, book, bars, i, e) for i, e in enumerate(self.EQUITIES)]
        assert full_engine.halts == 2 and full_engine.resumes == 2 and full_engine.stopped
        half_engine = RiskEngine(policy, ApprovalLedger(":memory:"))
        half = [self._step(half_engine, book, bars, i, e) for i, e in enumerate(self.EQUITIES[:split_at])]
        assert half == full[:split_at]
        state = half_engine.state_dict()
        restored = RiskEngine(policy, ApprovalLedger(":memory:"))
        restored.load_state(state)
        assert restored.state_dict() == state
        rest = [self._step(restored, book, bars, i, self.EQUITIES[i]) for i in range(split_at, len(self.EQUITIES))]
        assert rest == full[split_at:]
        assert {"halt_until_ms", "all_time_peak", "stopped", "stop_reason", "halts", "resumes"} <= set(state)

    def test_a_state_saved_before_e33_loads_with_the_h1_defaults(self) -> None:
        engine = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(":memory:"))
        book = FakeBook(EQUITY)
        for i in range(5):
            engine.on_bar(book, market(_bar(i)))
        old = {
            k: v
            for k, v in engine.state_dict().items()
            if k not in ("halt_until_ms", "all_time_peak", "stopped", "stop_reason", "halts", "resumes")
        }
        fresh = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(":memory:"))
        fresh.load_state(old)
        assert not fresh.stopped and fresh.halt_until_ms is None and fresh.halts == 0 and fresh.resumes == 0
        assert fresh.all_time_peak_equity is None and fresh.peak_equity == EQUITY


class TestHarness:
    SLIDE = dict(seed=5, drift=-0.008, vol=0.001, start_price=10_000.0, volume=Decimal("5000"))

    def test_buy_hold_slide_halts_resumes_and_stops(self, tmp_path: Path) -> None:
        bars = random_walk_bars(260, **self.SLIDE)  # type: ignore[arg-type]
        limits = resumable_limits(cooldown=24, stop=25.0, daily=1000.0)
        bt, result = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default", risk_limits=limits)
        ex = result.extra
        assert ex["halts"] == 1 and ex["resumes"] == 1 and ex["stopped"] and not ex["halted"]
        assert str(ex["stop_reason"]).startswith("drawdown_stop:0.25")
        actions = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "risk_action"]
        kinds = [str(a["reasons"][0]).split(":")[0] for a in actions]  # type: ignore[index]
        assert kinds == ["drawdown_halt", "drawdown_halt_resumed", "drawdown_stop"]
        halt_ms, resume_ms, stop_ms = (int(str(a["ts_ms"])) for a in actions)
        assert resume_ms == halt_ms + 24 * MS_PER_HOUR
        assert "resume" in actions[1] and "resume" not in actions[0]
        # fills: the opening, the halt flatten, the re-entry one bar after the resume, the stop flatten
        fills = [(f.fill.fill_time_ms, f.fill.side, f.reduce_only) for f in result.fills]
        assert len(fills) == 4
        assert fills[1] == (halt_ms + 1, "sell", True) and fills[2] == (resume_ms + 1, "buy", False)
        assert fills[3] == (stop_ms + 1, "sell", True)
        rejected = [d for d in result.decisions if not d.approved]
        by_reason: dict[str, int] = {}
        for d in rejected:
            by_reason[d.reasons[0].split(":")[0]] = by_reason.get(d.reasons[0].split(":")[0], 0) + 1
        assert by_reason == {"halted": 23, "stopped": 161}
        assert all(d.decision_time_ms > stop_ms for d in rejected if d.reasons[0].startswith("stopped"))
        assert all(halt_ms < d.decision_time_ms < resume_ms for d in rejected if d.reasons[0].startswith("halted"))
        metrics = result.compute_metrics()
        assert metrics["stopped"] is True and metrics["halts"] == 1 and metrics["resumes"] == 1
        assert metrics["halted"] is False and metrics["risk_flatten_decisions"] == 2
        config = json.loads((bt.out_dir / "config.json").read_text(encoding="utf-8"))
        assert config["risk"]["limits"]["drawdown_halt_cooldown_hours"] == 24
        assert config["risk"]["limits"]["drawdown_stop_pct"] == "25.0"
        assert result.per_bar[-1].position_quantity == 0

    def test_phase1_run_on_the_same_slide_is_the_permanent_halt(self, tmp_path: Path) -> None:
        bars = random_walk_bars(260, **self.SLIDE)  # type: ignore[arg-type]
        bt, result = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default")
        ex = result.extra
        assert ex["halted"] and ex["halts"] == 1 and ex["resumes"] == 0 and not ex["stopped"]
        metrics = result.compute_metrics()
        assert metrics["halted"] is True and metrics["stopped"] is False and metrics["resumes"] == 0
        config = json.loads((bt.out_dir / "config.json").read_text(encoding="utf-8"))
        assert sorted(config["risk"]["limits"]) == sorted(RISK_LIMIT_KEYS), "an H1 config.json gains no key"
        actions = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "risk_action"]
        assert "drawdown_halt_resumed" not in {str(a["reasons"][0]) for a in actions}  # type: ignore[index]
