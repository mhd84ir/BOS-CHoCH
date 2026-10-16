"""Leakage and realism tests of plan G.2 on the whole harness (plan task E-17; matrix row on point-in-time)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.result import BacktestResult
from cts.core.types import Bar
from tests.harness_helpers import run_synthetic, synthetic_market
from tests.synthetic import random_walk_bars, shuffle_after

T = 320
K = 200


@pytest.fixture(scope="module")
def bars() -> list[Bar]:
    return random_walk_bars(T + 1 + K, seed=31, vol=0.006, volume=Decimal("5000"))


@pytest.fixture(scope="module")
def full(tmp_path_factory: pytest.TempPathFactory, bars: list[Bar]) -> BacktestResult:
    _, result = run_synthetic(tmp_path_factory.mktemp("full"), bars, trial_id="full")
    assert result.status == "completed" and len(result.fills) >= 4, "the walk must produce several fills"
    return result


def _prefix(result: BacktestResult, until_ms: int) -> tuple[object, ...]:
    return (
        [p for p in result.equity if p.close_time_ms <= until_ms],
        [r for r in result.per_bar if r.close_time_ms <= until_ms],
        [f for f in result.fills if f.fill.fill_time_ms <= until_ms],
        [d for d in result.decisions if d.decision_time_ms <= until_ms],
        [s for s in result.structure_events if s.close_time_ms <= until_ms],
        [f for f in result.funding if f.settlement_ms <= until_ms],
    )


def test_truncation_invariance(tmp_path: Path, bars: list[Bar], full: BacktestResult) -> None:
    until = bars[T].close_time_ms
    _, short = run_synthetic(tmp_path, bars[: T + 1], trial_id="short")
    assert _prefix(short, until) == _prefix(full, until)
    assert len(short.equity) == T + 1 and len(full.equity) == T + 1 + K


def test_shuffle_future_invariance(tmp_path: Path, bars: list[Bar], full: BacktestResult) -> None:
    until = bars[T].close_time_ms
    shuffled = shuffle_after(bars, T, seed=99)
    assert [b.close for b in shuffled[T + 1 :]] != [b.close for b in bars[T + 1 :]]
    _, other = run_synthetic(tmp_path, shuffled, data=synthetic_market(shuffled), trial_id="shuffled")
    assert _prefix(other, until) == _prefix(full, until)
    assert other.equity[-1] != full.equity[-1], "the future really differed"


def test_fill_after_decision(full: BacktestResult, bars: list[Bar]) -> None:
    next_open = {b.close_time_ms: b.close_time_ms + 1 for b in bars}  # the open of the bar after each close
    by_id = {d.client_order_id: d for d in full.decisions if d.client_order_id}
    for f in full.fills:
        if f.fill.is_liquidation:
            continue
        decision = by_id[f.fill.client_order_id]
        assert f.fill.fill_time_ms > decision.decision_time_ms
        assert f.fill.fill_time_ms >= next_open[decision.decision_time_ms]
        assert f.decision_time_ms == decision.decision_time_ms


def test_fill_within_range(full: BacktestResult, bars: list[Bar]) -> None:
    by_open = {b.open_time_ms: b for b in bars}
    for f in full.fills:
        bar = by_open[f.fill.fill_time_ms]
        assert bar.low <= f.fill.price <= bar.high


def test_zone_violation_after_event(full: BacktestResult) -> None:
    events = [s for s in full.structure_events if s.event != "ZONE_VIOLATED"]
    zones = [s for s in full.structure_events if s.event == "ZONE_VIOLATED"]
    assert zones, "the walk must break at least one zone"
    for z in zones:
        earlier = [
            e
            for e in events
            if e.close_time_ms < z.close_time_ms
            and e.zone_level == z.zone_level
            and e.zone_is_demand == z.zone_is_demand
        ]
        assert earlier, f"zone violation at {z.close_time_ms} has no earlier creating event"


def test_pnl_identity_and_equity_consistency(full: BacktestResult) -> None:
    initial = full.initial_equity_usd
    for p in full.equity:
        assert abs(
            (p.equity_usd - initial) - (p.realized_usd + p.unrealized_usd - p.fees_usd - p.funding_usd)
        ) <= Decimal("1e-9")
    assert [r.equity_usd for r in full.per_bar] == [p.equity_usd for p in full.equity]
