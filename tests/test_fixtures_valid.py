"""Fixture sanity (plan task E-04).

Every row of every CSV fixture must be a valid OHLC candle, and because the
engine never reads ``open``, repairing a fixture's ``open`` column can never
change its events.  ``tests/fixtures/bos_chain.csv`` had 26 rows whose ``open``
lay outside ``[low, high]``; E-04 clamped them, and the original values are
kept here so the repair's event-neutrality is asserted, not assumed.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from simulator.engine import BosChochEngine, EngineConfig, SimulationResult

FIXTURES = Path(__file__).parent / "fixtures"
CSV_NAMES = sorted(p.stem for p in FIXTURES.glob("*.csv"))
OHLC = ("open", "high", "low", "close")

# `open` values of tests/fixtures/bos_chain.csv as committed before E-04, for the 26 rows (0-based,
# header excluded) where they lay outside [low, high]. Every other cell of the file is unchanged.
ORIGINAL_BOS_CHAIN_OPEN: dict[int, float] = {
    9: 197.7,
    10: 197.45,
    11: 197.2,
    13: 197.5,
    14: 198.04999999999998,
    15: 198.6,
    21: 201.89999999999998,
    22: 202.45,
    23: 202.39999999999998,
    25: 202.29999999999998,
    26: 202.25,
    27: 202.2,
    62: 197.85,
    63: 197.7,
    64: 197.54999999999998,
    65: 197.39999999999998,
    66: 197.25,
    67: 197.1,
    68: 196.95,
    75: 197.35,
    76: 197.64999999999998,
    77: 197.95,
    78: 198.25,
    79: 198.54999999999998,
    80: 198.85,
    81: 199.14999999999998,
}


def ohlc_violations(df: pd.DataFrame) -> list[str]:
    """Describe every OHLC sanity violation in ``df`` (empty list == valid)."""
    missing = [c for c in OHLC if c not in df.columns]
    if missing:
        return [f"missing column(s): {missing}"]
    cols = {c: df[c].to_numpy(dtype=float) for c in OHLC}
    out: list[str] = []
    for name, values in cols.items():
        out.extend(f"row {int(i)}: {name} is not finite" for i in np.flatnonzero(~np.isfinite(values)))
    out.extend(f"row {int(i)}: high < low" for i in np.flatnonzero(cols["high"] < cols["low"]))
    for name in ("open", "close"):
        outside = (cols[name] < cols["low"]) | (cols[name] > cols["high"])
        out.extend(f"row {int(i)}: {name} outside [low, high]" for i in np.flatnonzero(outside))
    return out


def _run(df: pd.DataFrame) -> SimulationResult:
    return BosChochEngine(EngineConfig()).run(df)


def _outputs(result: SimulationResult) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, float | None]:
    return (
        [ev.to_dict() for ev in result.events],
        [z.to_dict() for z in result.zone_events],
        result.final_leg,
        result.final_protect_level,
    )


@pytest.mark.parametrize("name", CSV_NAMES)
def test_fixture_rows_are_valid_ohlc(name: str) -> None:
    df = pd.read_csv(FIXTURES / f"{name}.csv")
    assert list(df.columns) == list(OHLC)
    assert len(df) > 0
    assert ohlc_violations(df) == []


def test_validator_detects_each_defect() -> None:
    df = pd.DataFrame({"open": [1.0] * 5, "high": [2.0] * 5, "low": [0.5] * 5, "close": [1.5] * 5})
    df.loc[0, "open"] = 2.5
    df.loc[1, "close"] = 0.25
    df.loc[2, "high"] = 0.4
    df.loc[3, "low"] = math.nan
    df.loc[4, "close"] = math.inf
    assert ohlc_violations(df) == [
        "row 3: low is not finite",
        "row 4: close is not finite",
        "row 2: high < low",
        "row 0: open outside [low, high]",
        "row 2: open outside [low, high]",
        "row 1: close outside [low, high]",
        "row 2: close outside [low, high]",
        "row 4: close outside [low, high]",
    ]
    assert ohlc_violations(df.drop(columns=["low"])) == ["missing column(s): ['low']"]


def test_bos_chain_repair_did_not_change_events() -> None:
    repaired = pd.read_csv(FIXTURES / "bos_chain.csv")
    original = repaired.copy()
    for row, value in ORIGINAL_BOS_CHAIN_OPEN.items():
        original.loc[row, "open"] = value

    bad = [v for v in ohlc_violations(original) if v.endswith("open outside [low, high]")]
    assert len(bad) == 26 and ohlc_violations(repaired) == []
    clamped = np.clip(original["open"].to_numpy(), original["low"].to_numpy(), original["high"].to_numpy())
    np.testing.assert_array_equal(clamped, repaired["open"].to_numpy())
    unchanged = [c for c in OHLC if c != "open"]
    pd.testing.assert_frame_equal(original[unchanged], repaired[unchanged])

    assert _outputs(_run(original)) == _outputs(_run(repaired))


@pytest.mark.parametrize("name", CSV_NAMES)
def test_open_column_never_affects_events(name: str) -> None:
    df = pd.read_csv(FIXTURES / f"{name}.csv")
    reference = _outputs(_run(df))
    below = df.assign(open=df["low"] - 1.0)
    above = df.assign(open=df["high"] + 1.0)
    assert _outputs(_run(below)) == reference
    assert _outputs(_run(above)) == reference
    assert _outputs(_run(df.drop(columns=["open"]))) == reference
