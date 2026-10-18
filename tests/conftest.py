"""Shared pytest configuration.

Hypothesis: no per-example deadline (Decimal-heavy examples on a loaded CI
runner would otherwise flake), a fixed example budget, and deterministic
database-free runs so CI and local results agree.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings

from cts.backtest import splits

settings.register_profile(
    "cts",
    deadline=None,
    max_examples=200,
    suppress_health_check=[HealthCheck.too_slow],
    print_blob=True,
)
settings.load_profile("cts")


@pytest.fixture(autouse=True)
def _isolated_test_split_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The single-opening marker (E-38) is resolved at call time: no test may write config/test_split_opened.json."""
    monkeypatch.setattr(splits, "DEFAULT_TEST_SPLIT_OPENED_PATH", tmp_path / "test_split_opened.json")
