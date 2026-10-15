"""Baseline ``flat`` (docs/HYPOTHESIS.md §5): no exposure, zero return by construction (its Sharpe is 0)."""

from __future__ import annotations

from typing import ClassVar

from cts.core.types import Bar, Direction, Position, Regime, StructureSignal
from cts.strategies.base import FLAT, BaseStrategy


class FlatStrategy(BaseStrategy):
    strategy: ClassVar[str] = "flat"
    variants: ClassVar[tuple[str, ...]] = ("default",)

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        return FLAT


__all__ = ["FlatStrategy"]
