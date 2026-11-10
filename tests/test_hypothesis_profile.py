"""The suite's Hypothesis profile is deterministic by default (task E-66; docs/QUALITY_AUDIT.md T2)."""

from __future__ import annotations

import os

import pytest
from hypothesis import settings


def test_the_default_profile_is_derandomized_and_uses_no_example_database() -> None:
    if os.environ.get("HYPOTHESIS_PROFILE", "cts") != "cts":
        pytest.skip("another Hypothesis profile was asked for by HYPOTHESIS_PROFILE")
    current = settings()
    assert current.derandomize is True
    assert current.database is None
    assert current.max_examples == 200
    assert current.deadline is None
    assert current.print_blob is True


def test_the_explore_profile_keeps_the_shared_options() -> None:
    explore = settings.get_profile("cts-explore")
    assert explore.max_examples == 200
    assert explore.deadline is None
    assert explore.print_blob is True
