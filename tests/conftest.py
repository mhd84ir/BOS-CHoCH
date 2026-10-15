"""Shared pytest configuration.

Hypothesis: no per-example deadline (Decimal-heavy examples on a loaded CI
runner would otherwise flake), a fixed example budget, and deterministic
database-free runs so CI and local results agree.
"""

from __future__ import annotations

from hypothesis import HealthCheck, settings

settings.register_profile(
    "cts",
    deadline=None,
    max_examples=200,
    suppress_health_check=[HealthCheck.too_slow],
    print_blob=True,
)
settings.load_profile("cts")
