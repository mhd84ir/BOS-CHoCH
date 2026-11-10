"""Shared pytest configuration.

Hypothesis: no per-example deadline (Decimal-heavy examples on a loaded CI
runner would otherwise flake), a fixed example budget of 200 and the
reproduction blob printed on a failure. Everything else is inherited from
Hypothesis's defaults for the environment: with the ``CI`` variable set (GitHub
Actions sets it) runs are derandomized and use no example database; locally examples are drawn
at random and failures are replayed from ``.hypothesis/`` (gitignored), so a
local run can draw an example that CI never does.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings

from cts.backtest import splits
from tests.decided_helpers import govern_undecided_family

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


@pytest.fixture
def hx_governed(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """The undecided test family ``HX`` with a frozen governing document, resolved from the id as a real family's is
    (E-61; ``tests/decided_helpers.py``): ``(document, record)``, a frozen copy of H1's document that declares ``HX``
    and its record, in a directory of their own so that a test's ``tmp_path`` holds only what the test writes."""
    return govern_undecided_family(monkeypatch, tmp_path_factory.mktemp("hx_family"))
