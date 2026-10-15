"""Causality tests for the batch engine (plan task E-03a).

The engine must satisfy the signal timing contract of plan section B.4: every
field it emits is fixed at the close of the bar on which it is emitted and
never depends on later bars.  Zone violations in particular are computed
inside the bar loop, before the event checks of the same bar, exactly like
``f_check_zone_violations`` at line 239 of ``bos_choch.pine``.
"""

from __future__ import annotations

import inspect
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from simulator.engine import ZONE_VIOLATED, BosChochEngine, EngineConfig, SimulationResult, _validate_input

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_NAMES = ("simple_bos_plus", "bos_chain", "no_false_bos")


def _load(name: str) -> pd.DataFrame:
    return pd.read_csv(FIXTURES / f"{name}.csv")


def _run(df: pd.DataFrame, **config: Any) -> SimulationResult:
    return BosChochEngine(EngineConfig(**config)).run(df)


def _prefix(df: pd.DataFrame, n_bars: int) -> pd.DataFrame:
    return df.iloc[:n_bars].reset_index(drop=True)


def _legacy_post_hoc_violations(events: list[dict[str, Any]], highs: list[float], lows: list[float]) -> None:
    """Verbatim port of the pre-E-03a ``_apply_zone_violations`` (ran after the loop, looked ahead)."""
    n = len(highs)
    for ev in events:
        ev["violated"] = False
        ev["violated_at_bar"] = None
        if ev["zone_bar"] is None or ev["zone_level"] is None or ev["zone_is_demand"] is None:
            continue
        for b in range(ev["bar"] + 1, n):
            if ev["zone_is_demand"] and lows[b] < ev["zone_level"]:
                ev["violated"] = True
                ev["violated_at_bar"] = b
                break
            if not ev["zone_is_demand"] and highs[b] > ev["zone_level"]:
                ev["violated"] = True
                ev["violated_at_bar"] = b
                break


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_zone_violation_set_at_violating_bar_only(name: str) -> None:
    """Replay the loop on every prefix of the data: a flag exists only once its bar has closed."""
    df = _load(name)
    full = _run(df)
    if name != "no_false_bos":
        assert any(ev.violated for ev in full.events), "fixture is expected to contain a zone violation"

    for ev in full.events:
        if ev.violated:
            assert ev.violated_at_bar is not None and ev.violated_at_bar > ev.bar
        else:
            assert ev.violated_at_bar is None

    for z in full.zone_events:
        ev = full.events[z.event_index]
        assert z.type == ZONE_VIOLATED
        assert z.event_bar == ev.bar and z.event_type == ev.type
        assert z.bar == ev.violated_at_bar and z.bar > z.event_bar
        assert (z.zone_bar, z.zone_level, z.zone_is_demand) == (ev.zone_bar, ev.zone_level, ev.zone_is_demand)
        # The zone was broken at exactly this bar and at no earlier bar after the event.
        broken = (df["low"] < z.zone_level) if z.zone_is_demand else (df["high"] > z.zone_level)
        later = np.flatnonzero(broken.to_numpy()[z.event_bar + 1 :])
        assert later.size and int(later[0]) + z.event_bar + 1 == z.bar

    # Prefix replay: the result on bars [0, t) must equal the full result restricted to bars < t,
    # with `violated` set only when the violating bar is itself < t.
    for t in range(len(df) + 1):
        part = _run(_prefix(df, t))
        expected_events = []
        for ev in full.events:
            if ev.bar >= t:
                break
            d = ev.to_dict()
            if ev.violated_at_bar is None or ev.violated_at_bar >= t:
                d["violated"], d["violated_at_bar"] = False, None
            expected_events.append(d)
        assert [ev.to_dict() for ev in part.events] == expected_events, f"{name}: prefix {t}"
        expected_zone_events = [z.to_dict() for z in full.zone_events if z.bar < t]
        assert [z.to_dict() for z in part.zone_events] == expected_zone_events, f"{name}: prefix {t}"


def test_zone_violation_order_matches_pine() -> None:
    """The violation check runs before event detection on the same bar (Pine line 239).

    bos_chain contains three bars on which an older zone is violated *and* a new
    structure event fires (bars 50, 84, 88).  The violated zone must belong to an
    earlier event, and the event created on that bar must not be violated on it
    (Pine only examines zones with ``bar_index > eventBar``).  Because a zone can
    never be broken on its creation bar (its level is the extreme of a range that
    includes that bar), the two orders are not distinguishable from the output
    alone, so the order is also pinned structurally in the loop body.
    """
    df = _load("bos_chain")
    result = _run(df)
    event_at_bar = {ev.bar: i for i, ev in enumerate(result.events)}
    same_bar = [z for z in result.zone_events if z.bar in event_at_bar]
    assert [z.bar for z in same_bar] == [50, 84, 88]
    for z in same_bar:
        new_event_index = event_at_bar[z.bar]
        assert z.event_index < new_event_index
        new_event = result.events[new_event_index]
        assert new_event.violated_at_bar != z.bar
        # Replaying up to and including that bar: the violation is known, the new event's zone is intact.
        part = _run(_prefix(df, z.bar + 1))
        assert part.events[-1].bar == z.bar and part.events[-1].violated is False
        assert part.zone_events[-1].to_dict() == z.to_dict()

    source = inspect.getsource(BosChochEngine.run)
    loop_body = source[source.index("for bar_index in range(n):") :]
    assert loop_body.index("_check_zone_violations(") < loop_body.index('"CHoCH-"')
    assert loop_body.index("_check_zone_violations(") < loop_body.index('"BOS+"')


def _valid_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [1.0, 1.1, 1.2],
            "high": [1.5, 1.6, 1.7],
            "low": [0.5, 0.6, 0.7],
            "close": [1.2, 1.3, 1.4],
        }
    )


@pytest.mark.parametrize(
    ("column", "row", "value", "message"),
    [
        ("close", 1, math.nan, "NaN/inf"),
        ("high", 0, math.inf, "NaN/inf"),
        ("low", 2, -math.inf, "NaN/inf"),
        ("high", 1, 0.55, "high < low"),
        ("close", 0, 1.51, "close outside"),
        ("close", 2, 0.69, "close outside"),
    ],
)
def test_input_validation_rejects_bad_ohlc(column: str, row: int, value: float, message: str) -> None:
    df = _valid_frame()
    df.loc[row, column] = value
    with pytest.raises(ValueError, match=message):
        BosChochEngine().run(df)
    with pytest.raises(ValueError, match=message):
        _validate_input(df)


def test_input_validation_missing_or_non_numeric_column() -> None:
    with pytest.raises(ValueError, match="missing required column"):
        BosChochEngine().run(_valid_frame().drop(columns=["close"]))
    df = _valid_frame()
    df["close"] = ["1.2", "x", "1.4"]
    with pytest.raises(ValueError, match="must be numeric"):
        BosChochEngine().run(df)


def test_input_validation_accepts_valid_and_ignores_open() -> None:
    _validate_input(_valid_frame())
    assert BosChochEngine().run(_valid_frame().iloc[0:0]).events == []
    df = _valid_frame()
    df["open"] = [9.0, -9.0, 0.0]  # engine never reads `open`
    _validate_input(df)
    assert BosChochEngine().run(df.drop(columns=["open"])).events == []


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_events_identical_before_and_after_change(name: str) -> None:
    """Causal engine (max_swings 200) == legacy engine (max_swings 2000 + post-hoc look-ahead scan)."""
    df = _load(name)
    after = _run(df)
    assert BosChochEngine().config.max_swings == 200

    before = _run(df, max_swings=2000)
    reference = [ev.to_dict() for ev in before.events]
    _legacy_post_hoc_violations(reference, df["high"].astype(float).tolist(), df["low"].astype(float).tolist())

    assert [ev.to_dict() for ev in after.events] == reference
    assert after.final_leg == before.final_leg and after.final_protect_level == before.final_protect_level
    assert [(z.event_index, z.bar) for z in after.zone_events] == [
        (i, ev["violated_at_bar"]) for i, ev in enumerate(reference) if ev["violated"]
    ]
