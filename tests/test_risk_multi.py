"""``RiskEngine.on_close``: one per-close update for a symbol set (E-43), equal to ``on_bar`` for one symbol."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import RiskPolicy
from tests.risk_helpers import FakeBook, market
from tests.synthetic import make_bar


def _bar(i: int, close: float, symbol: str = "BTCUSDT") -> Bar:
    return make_bar(i, close, close * 1.001, close * 0.999, close, symbol=symbol)


def _engine(tmp_path: Path, name: str) -> RiskEngine:
    return RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(":memory:"), AuditLog(tmp_path / f"{name}.jsonl"))


def test_on_close_with_one_bar_is_on_bar(tmp_path: Path) -> None:
    a, b = _engine(tmp_path, "a"), _engine(tmp_path, "b")
    book = FakeBook(Decimal(2000))
    for i in range(60):
        equity = Decimal(2000) - Decimal(i) * Decimal(4)  # a slide that breaches the daily loss
        book.equity_usd = equity
        bar = _bar(i, 50_000.0 - 100.0 * i)
        actions_a = a.on_bar(book, market(bar))
        actions_b = b.on_close(book, bar.close_time_ms, [bar])
        assert actions_a == actions_b
    assert a.state_dict() == b.state_dict() and a.halted == b.halted
    lines_a = (tmp_path / "a.jsonl").read_text().splitlines()
    lines_b = (tmp_path / "b.jsonl").read_text().splitlines()
    assert lines_a == lines_b and lines_a, "the single-bar audit lines are identical"


def test_on_close_updates_every_symbols_volatility_and_caps_only_the_abnormal_one(tmp_path: Path) -> None:
    engine = _engine(tmp_path, "multi")
    book = FakeBook(Decimal(2000))
    policy = engine.policy
    closes = {"BTCUSDT": 50_000.0, "ETHUSDT": 3_000.0}
    for i in range(policy.vol_baseline_window_bars + policy.vol_window_bars + 5):
        wobble = 1 + 0.0001 * (i % 3)
        bars = [_bar(i, closes["BTCUSDT"] * wobble, "BTCUSDT"), _bar(i, closes["ETHUSDT"] * wobble, "ETHUSDT")]
        actions = engine.on_close(book, bars[0].close_time_ms, bars)
        assert actions.position_cap_usd == {}
    assert engine.vol_limit_warm("BTCUSDT") and engine.vol_limit_warm("ETHUSDT")
    # a 15 % jump in ETH only: its cap halves, BTC's does not
    i = policy.vol_baseline_window_bars + policy.vol_window_bars + 5
    bars = [_bar(i, 50_000.0, "BTCUSDT"), _bar(i, 3_450.0, "ETHUSDT")]
    actions = engine.on_close(book, bars[0].close_time_ms, bars)
    assert set(actions.position_cap_usd) == {"ETHUSDT"} and engine.vol_limit_active("ETHUSDT")
    assert not engine.vol_limit_active("BTCUSDT") and actions.new_exposure_blocked
    assert engine.position_cap_usd("ETHUSDT") == policy.max_position_notional_usd / 2
    records = [ln for ln in (tmp_path / "multi.jsonl").read_text().splitlines() if '"risk_action"' in ln]
    assert len(records) == 1 and '"symbols":["BTCUSDT","ETHUSDT"]' in records[0] and '"per_symbol"' in records[0]


def test_daily_loss_is_judged_once_per_close_on_the_portfolio(tmp_path: Path) -> None:
    engine = _engine(tmp_path, "daily")
    book = FakeBook(Decimal(2000))
    bars = [_bar(0, 50_000.0, "BTCUSDT"), _bar(0, 3_000.0, "ETHUSDT")]
    engine.on_close(book, bars[0].close_time_ms, bars)
    book.equity_usd = Decimal(1900)  # -5 % on the day, across both symbols
    bars = [_bar(1, 49_000.0, "BTCUSDT"), _bar(1, 2_900.0, "ETHUSDT")]
    actions = engine.on_close(book, bars[0].close_time_ms, bars)
    assert actions.flatten_all and actions.reasons == ("daily_loss_limit:-0.0500",), "one reason, not one per symbol"
    assert engine.daily_loss_breached


def test_on_close_rejects_bad_inputs(tmp_path: Path) -> None:
    engine = _engine(tmp_path, "bad")
    book = FakeBook(Decimal(2000))
    with pytest.raises(ValueError, match="at least one"):
        engine.on_close(book, 0, [])
    b0, b1 = _bar(0, 50_000.0), _bar(1, 50_000.0)
    with pytest.raises(ValueError, match="one bar per symbol"):
        engine.on_close(book, b1.close_time_ms, [b0, b1])
    eth = _bar(1, 3_000.0, "ETHUSDT")
    with pytest.raises(ValueError, match="same close_time_ms"):
        engine.on_close(book, b1.close_time_ms, [b0, eth])
    with pytest.raises(ValueError, match="precede"):
        engine.on_close(book, b1.close_time_ms - 1, [b1])
    engine.on_close(book, b1.close_time_ms, [b1, eth])
    with pytest.raises(ValueError, match="in order"):
        engine.on_close(book, b1.close_time_ms + MS_PER_HOUR, [_bar(1, 50_000.0)])
