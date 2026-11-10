"""Shared pytest configuration.

Hypothesis: no per-example deadline (Decimal-heavy examples on a loaded CI
runner would otherwise flake), a fixed example budget of 200 and the
reproduction blob printed on a failure. Since E-66 the profile is also
derandomized and uses no example database, everywhere: a local run draws
exactly the examples CI draws (with the ``CI`` variable set Hypothesis already
ran that way), so a verification run is reproducible. Random exploration is
still one variable away: ``HYPOTHESIS_PROFILE=cts-explore`` loads the profile
as it was before E-66 (Hypothesis's defaults for the environment: random
examples and the ``.hypothesis/`` database locally). A failure found that way
is a finding to report, with its reproduction blob.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, settings

from cts.backtest import splits
from tests.decided_helpers import govern_undecided_family

_COMMON: dict[str, Any] = {
    "deadline": None,
    "max_examples": 200,
    "suppress_health_check": [HealthCheck.too_slow],
    "print_blob": True,
}
settings.register_profile("cts", derandomize=True, database=None, **_COMMON)
settings.register_profile("cts-explore", **_COMMON)  # the profile as it was before E-66
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "cts"))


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
