"""Baseline ``donchian_20_55`` (docs/HYPOTHESIS.md §5): Turtle "System 2" channel breakout.

Enter long on a close above the highest high of the previous 55 days (1,320 bars at 1h,
**excluding the current bar**); exit to flat on a close below the lowest low of the previous
20 days (480 bars); mirror for shorts; an opposite entry while in a position is a reversal (the
entry rule has priority over the exit rule, and the 55-day extreme is always at least as far as
the 20-day one). The day-denominated windows are pre-registered; bar counts are derived from the
decision interval (``params["interval"]``, default 1h → 24 bars per day).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Final

from cts.core.time import MS_PER_DAY, interval_to_ms
from cts.core.types import Bar, Direction, Position, Regime, StructureSignal
from cts.strategies.base import FLAT, LONG, SHORT, BaseStrategy, SlidingExtreme, StrategyError, as_direction

ENTRY_DAYS: Final[int] = 55
EXIT_DAYS: Final[int] = 20
LONG_SHORT: Final[str] = "long_short"


def bars_per_day(interval: str) -> int:
    try:
        step = interval_to_ms(interval)
    except ValueError as exc:
        raise StrategyError(str(exc)) from exc
    if MS_PER_DAY % step:
        raise StrategyError(f"interval {interval!r} does not divide a day")
    return MS_PER_DAY // step


class DonchianStrategy(BaseStrategy):
    strategy: ClassVar[str] = "donchian_20_55"
    variants: ClassVar[tuple[str, ...]] = (LONG_SHORT,)

    def __init__(self, variant: str, symbol: str, params: Mapping[str, object] | None = None) -> None:
        super().__init__(variant, symbol, params)
        interval = self._params.get("interval", "1h")
        if not isinstance(interval, str):
            raise StrategyError("params['interval'] must be a string")
        per_day = bars_per_day(interval)
        self.entry_bars = ENTRY_DAYS * per_day
        self.exit_bars = EXIT_DAYS * per_day
        self._hh_entry = SlidingExtreme(self.entry_bars, want_max=True)
        self._ll_entry = SlidingExtreme(self.entry_bars, want_max=False)
        self._hh_exit = SlidingExtreme(self.exit_bars, want_max=True)
        self._ll_exit = SlidingExtreme(self.exit_bars, want_max=False)
        self._target_direction: Direction = FLAT

    @property
    def target_direction(self) -> Direction:
        return self._target_direction

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        # Windows are queried before the current bar is pushed: "previous N bars, excluding the current".
        hh_entry, ll_entry = self._hh_entry.extreme(), self._ll_entry.extreme()
        hh_exit, ll_exit = self._hh_exit.extreme(), self._ll_exit.extreme()
        current = self._target_direction
        new: Direction | None = None
        if hh_entry is not None and ll_entry is not None:
            if bar.close > hh_entry:
                new = LONG
            elif bar.close < ll_entry:
                new = SHORT
        if new is None and hh_exit is not None and ll_exit is not None:
            if current == LONG and bar.close < ll_exit:
                new = FLAT
            elif current == SHORT and bar.close > hh_exit:
                new = FLAT
        if new is not None:
            self._target_direction = new
        for window in (self._hh_entry, self._hh_exit):
            window.push(bar.high)
        for window in (self._ll_entry, self._ll_exit):
            window.push(bar.low)
        return self._target_direction

    def _extra_state(self) -> dict[str, object]:
        return {
            "target_direction": self._target_direction,
            "hh_entry": self._hh_entry.state(),
            "ll_entry": self._ll_entry.state(),
            "hh_exit": self._hh_exit.state(),
            "ll_exit": self._ll_exit.state(),
        }

    def _load_extra(self, extra: dict[str, object]) -> None:
        self._target_direction = as_direction(extra.get("target_direction", FLAT))
        for name, window in (
            ("hh_entry", self._hh_entry),
            ("ll_entry", self._ll_entry),
            ("hh_exit", self._hh_exit),
            ("ll_exit", self._ll_exit),
        ):
            st = extra.get(name)
            if not isinstance(st, dict):
                raise StrategyError(f"missing window state {name!r}")
            window.load(st)


__all__ = ["ENTRY_DAYS", "EXIT_DAYS", "DonchianStrategy", "bars_per_day"]
