"""Golden regression tests (plan task E-04).

Each ``tests/fixtures/<name>_expected.json`` is the recorded event list for
``tests/fixtures/<name>.csv``.  The files are regression baselines, not an
oracle: the first two events of each fixture were re-derived independently
from the Pine rules and the derivation is recorded in docs/PINE_PARITY.md
section 4.  Regenerate a golden file only after repeating that check and
recording the reason in the commit message.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from simulator.engine import BosChochEngine, EngineConfig

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN_SUFFIX = "_expected.json"
GOLDEN_FIELDS = (
    "bar",
    "type",
    "line_y",
    "x1",
    "x2",
    "leg_before",
    "leg_after",
    "protect_level",
    "active_high_bar",
    "active_low_bar",
)
FLOAT_FIELDS = ("line_y", "protect_level")
TOLERANCE = 1e-8
NAMES = sorted(p.name[: -len(GOLDEN_SUFFIX)] for p in FIXTURES.glob(f"*{GOLDEN_SUFFIX}"))


def _load_golden(name: str) -> list[dict[str, Any]]:
    data = json.loads((FIXTURES / f"{name}{GOLDEN_SUFFIX}").read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def _float_equal(actual: float | None, expected: float | None) -> bool:
    if actual is None or expected is None:
        return actual is None and expected is None
    return math.isclose(actual, expected, rel_tol=0.0, abs_tol=TOLERANCE)


def test_every_fixture_has_a_golden_file_and_vice_versa() -> None:
    assert NAMES, "no golden files found"
    assert sorted(p.stem for p in FIXTURES.glob("*.csv")) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_golden_events(name: str) -> None:
    expected = _load_golden(name)
    result = BosChochEngine(EngineConfig()).run(pd.read_csv(FIXTURES / f"{name}.csv"))
    actual = [ev.to_dict() for ev in result.events]

    assert [a["type"] for a in actual] == [e["type"] for e in expected], f"{name}: event sequence differs"
    for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
        for field in GOLDEN_FIELDS:
            assert field in e, f"{name}: golden event {i} lacks field {field!r}"
            if field in FLOAT_FIELDS:
                assert _float_equal(a[field], e[field]), f"{name}: event {i} {field}: {a[field]!r} != {e[field]!r}"
            else:
                assert a[field] == e[field], f"{name}: event {i} {field}: {a[field]!r} != {e[field]!r}"
