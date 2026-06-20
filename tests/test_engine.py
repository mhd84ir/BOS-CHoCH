"""Tests for BOS/CHoCH simulator engine."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from simulator.engine import (
    LEG_AFTER_BOS_PLUS,
    LEG_AFTER_BOS_MINUS,
    LEG_AFTER_CHOCH_MINUS,
    LEG_AFTER_CHOCH_PLUS,
    BosChochEngine,
    EngineConfig,
)
from simulator.pivots import pivot_high, pivot_low

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> pd.DataFrame:
    return pd.read_csv(FIXTURES / f"{name}.csv")


def _run(name: str) -> list[str]:
    engine = BosChochEngine(EngineConfig())
    result = engine.run(_load(name))
    return [ev.type for ev in result.events]


class TestPivots:
    def test_pivot_high_detected(self) -> None:
        highs = [10, 11, 12, 13, 14, 15, 14, 13, 12, 11, 10]
        assert pivot_high(highs, 8, 3, 3) == 15.0

    def test_pivot_low_detected(self) -> None:
        lows = [10, 9, 8, 7, 6, 5, 6, 7, 8, 9, 10]
        assert pivot_low(lows, 8, 3, 3) == 5.0

    def test_no_pivot_without_enough_bars(self) -> None:
        highs = [10, 11, 12]
        assert pivot_high(highs, 2, 3, 3) is None


class TestFixtures:
    def test_simple_bos_plus_has_choch(self) -> None:
        types = _run("simple_bos_plus")
        assert types[0] == "BOS+"
        assert "CHoCH-" in types

    def test_bos_plus_can_repeat_before_choch(self) -> None:
        engine = BosChochEngine(EngineConfig())
        result = engine.run(_load("simple_bos_plus"))
        types = [e.type for e in result.events]
        choch_idx = types.index("CHoCH-")
        assert types[:choch_idx].count("BOS+") >= 1

    def test_choch_floor_is_min_low_in_bos_range(self) -> None:
        engine = BosChochEngine(EngineConfig())
        df = _load("simple_bos_plus")
        result = engine.run(df)
        bos = next(ev for ev in result.events if ev.type == "BOS+")
        lo = float(df["low"].iloc[bos.x1 : bos.x2 + 1].min())
        assert abs(bos.protect_level - lo) < 0.01

    def test_bos_chain_has_alternation(self) -> None:
        types = _run("bos_chain")
        assert "BOS+" in types
        assert "CHoCH-" in types
        assert "BOS-" in types

    def test_no_false_bos(self) -> None:
        assert _run("no_false_bos") == []

    def test_choch_leg_rules(self) -> None:
        engine = BosChochEngine(EngineConfig())
        for name in ("simple_bos_plus", "bos_chain"):
            result = engine.run(_load(name))
            for ev in result.events:
                if ev.type == "CHoCH-":
                    assert ev.leg_before in (LEG_AFTER_BOS_PLUS, LEG_AFTER_CHOCH_PLUS)
                    assert ev.leg_after == LEG_AFTER_CHOCH_MINUS
                if ev.type == "CHoCH+":
                    assert ev.leg_before in (LEG_AFTER_BOS_MINUS, LEG_AFTER_CHOCH_MINUS)
                    assert ev.leg_after == LEG_AFTER_CHOCH_PLUS

    def test_bos_plus_sets_bull_leg(self) -> None:
        result = BosChochEngine(EngineConfig()).run(_load("simple_bos_plus"))
        bos = next(ev for ev in result.events if ev.type == "BOS+")
        assert bos.leg_after == LEG_AFTER_BOS_PLUS

    def test_bos_plus_zone_is_demand_candle(self) -> None:
        engine = BosChochEngine(EngineConfig())
        df = _load("simple_bos_plus")
        result = engine.run(df)
        bos = next(ev for ev in result.events if ev.type == "BOS+")
        assert bos.zone_is_demand is True
        assert bos.zone_bar is not None
        assert bos.zone_level == float(df["low"].iloc[bos.zone_bar])
        assert bos.zone_level == bos.protect_level

    def test_choch_minus_zone_is_supply_candle(self) -> None:
        engine = BosChochEngine(EngineConfig())
        df = _load("simple_bos_plus")
        result = engine.run(df)
        choch = next(ev for ev in result.events if ev.type == "CHoCH-")
        assert choch.zone_is_demand is False
        assert choch.zone_bar is not None
        assert choch.zone_level == float(df["high"].iloc[choch.zone_bar])

    def test_demand_zone_violated_when_price_breaks_low(self) -> None:
        engine = BosChochEngine(EngineConfig())
        df = _load("simple_bos_plus")
        result = engine.run(df)
        bos = next(ev for ev in result.events if ev.type == "BOS+")
        assert bos.violated is True
        assert bos.violated_at_bar is not None
        assert float(df["low"].iloc[bos.violated_at_bar]) < bos.zone_level


class TestEngineConfig:
    def test_respects_show_flags(self) -> None:
        cfg = EngineConfig(show_bos=False, show_choch=False)
        result = BosChochEngine(cfg).run(_load("simple_bos_plus"))
        assert result.events == []
