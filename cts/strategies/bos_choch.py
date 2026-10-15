"""Hypothesis family H1: the BOS/CHoCH structure rule (plan task E-13; docs/HYPOTHESIS.md §1.1–1.2).

Two pre-registered variants on the same structure signals:

* ``leg_following`` (H1a): the target is a function of the engine's leg state after the bar:
  ``LEG_AFTER_BOS_PLUS`` / ``LEG_AFTER_CHOCH_PLUS`` → long, ``LEG_AFTER_BOS_MINUS`` /
  ``LEG_AFTER_CHOCH_MINUS`` → short, ``LEG_NONE`` → flat.
* ``bos_entry_choch_exit`` (H1b): the target changes only on events: ``BOS+`` → long,
  ``CHoCH-`` → flat, ``BOS-`` → short, ``CHoCH+`` → flat; every other bar keeps the target.

Neither variant reads zones or ``ZONE_VIOLATED`` (zone ablations are Gate D work). Strength is
always 1.0. Engine parameters (``left_bars``, ``right_bars``, ``min_bars``, ``max_swings``) come
from the strategy YAML and are consumed by the structure feature, not here: the strategy only
maps signals to targets, so the mapping tables below are the whole rule.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Final

from cts.core.types import LEG_STATES, Bar, Direction, Position, Regime, StructureSignal
from cts.strategies.base import FLAT, LONG, SHORT, BaseStrategy, StrategyError, as_direction

LEG_NONE: Final[int] = 0
LEG_AFTER_BOS_PLUS: Final[int] = 1
LEG_AFTER_BOS_MINUS: Final[int] = 2
LEG_AFTER_CHOCH_MINUS: Final[int] = 3
LEG_AFTER_CHOCH_PLUS: Final[int] = 4

#: H1a mapping table (docs/HYPOTHESIS.md §1.1).
LEG_TO_DIRECTION: Final[Mapping[int, Direction]] = {
    LEG_NONE: FLAT,
    LEG_AFTER_BOS_PLUS: LONG,
    LEG_AFTER_CHOCH_PLUS: LONG,
    LEG_AFTER_BOS_MINUS: SHORT,
    LEG_AFTER_CHOCH_MINUS: SHORT,
}

#: H1b mapping table (docs/HYPOTHESIS.md §1.2); events not listed keep the current target.
EVENT_TO_DIRECTION: Final[Mapping[str, Direction]] = {
    "BOS+": LONG,
    "CHoCH-": FLAT,
    "BOS-": SHORT,
    "CHoCH+": FLAT,
}

ZONE_VIOLATED: Final[str] = "ZONE_VIOLATED"
LEG_FOLLOWING: Final[str] = "leg_following"
BOS_ENTRY_CHOCH_EXIT: Final[str] = "bos_entry_choch_exit"

assert set(LEG_TO_DIRECTION) == LEG_STATES


class BosChochStrategy(BaseStrategy):
    strategy: ClassVar[str] = "bos_choch"
    variants: ClassVar[tuple[str, ...]] = (LEG_FOLLOWING, BOS_ENTRY_CHOCH_EXIT)

    def __init__(self, variant: str, symbol: str, params: Mapping[str, object] | None = None) -> None:
        super().__init__(variant, symbol, params)
        self._leg: int = LEG_NONE
        self._target_direction: Direction = FLAT

    @property
    def leg(self) -> int:
        return self._leg

    @property
    def target_direction(self) -> Direction:
        return self._target_direction

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        if structure is not None and structure.event != ZONE_VIOLATED:
            self._leg = structure.leg_after
            mapped = EVENT_TO_DIRECTION.get(structure.event)
            if mapped is not None:
                self._target_direction = mapped
        if self._variant == LEG_FOLLOWING:
            return LEG_TO_DIRECTION[self._leg]
        return self._target_direction

    def _extra_state(self) -> dict[str, object]:
        return {"leg": self._leg, "target_direction": self._target_direction}

    def _load_extra(self, extra: dict[str, object]) -> None:
        leg = extra.get("leg", LEG_NONE)
        if isinstance(leg, bool) or not isinstance(leg, int) or leg not in LEG_STATES:
            raise StrategyError(f"bad leg state {leg!r}")
        self._leg = leg
        self._target_direction = as_direction(extra.get("target_direction", FLAT))


__all__ = [
    "BOS_ENTRY_CHOCH_EXIT",
    "EVENT_TO_DIRECTION",
    "LEG_FOLLOWING",
    "LEG_TO_DIRECTION",
    "BosChochStrategy",
]
