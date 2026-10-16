"""Regime stub (plan task E-12a): the five-regime enum is final, the detector returns UNKNOWN on every bar."""

from __future__ import annotations

import pytest

from cts.core import types as core_types
from cts.features.regime import REGIMES, Regime, RegimeDetector
from tests.synthetic import random_walk_bars


def test_enum_is_the_core_contract_with_five_regimes_plus_unknown() -> None:
    assert Regime is core_types.Regime
    assert {r.name for r in Regime} == {
        "BULL_HIGH_VOL",
        "BULL_LOW_VOL",
        "BEAR_HIGH_VOL",
        "BEAR_LOW_VOL",
        "SIDEWAYS",
        "UNKNOWN",
    }
    assert len(REGIMES) == 5 and Regime.UNKNOWN not in REGIMES


def test_stub_returns_unknown_for_every_bar_and_counts() -> None:
    det = RegimeDetector()
    bars = random_walk_bars(300, seed=1)
    labels = {det.update(b) for b in bars}
    assert labels == {Regime.UNKNOWN}
    assert det.current is Regime.UNKNOWN
    assert det.bars_seen == 300


def test_stub_refuses_out_of_order_bars() -> None:
    det = RegimeDetector()
    bars = random_walk_bars(3, seed=1)
    det.update(bars[1])
    with pytest.raises(ValueError, match="in order"):
        det.update(bars[0])


def test_state_round_trip() -> None:
    det = RegimeDetector()
    bars = random_walk_bars(10, seed=1)
    for b in bars[:4]:
        det.update(b)
    state = det.state_dict()
    other = RegimeDetector()
    other.load_state(state)
    assert other.state_dict() == state
    assert other.update(bars[4]) is Regime.UNKNOWN
    with pytest.raises(ValueError):
        other.load_state({"bars_seen": -1})
    with pytest.raises(ValueError):
        other.load_state({"bars_seen": 1, "last_close_time_ms": "x"})
