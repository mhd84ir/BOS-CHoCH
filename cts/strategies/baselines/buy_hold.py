"""Baseline ``buy_hold`` (docs/HYPOTHESIS.md §5): long one unit from the first bar of the split to the last."""

from __future__ import annotations

from typing import ClassVar

from cts.core.types import Bar, Direction, Position, Regime, StructureSignal
from cts.strategies.base import LONG, BaseStrategy


class BuyHoldStrategy(BaseStrategy):
    strategy: ClassVar[str] = "buy_hold"
    variants: ClassVar[tuple[str, ...]] = ("default",)

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        return LONG


__all__ = ["BuyHoldStrategy"]
