"""Baseline ``tsm_12_1`` (docs/HYPOTHESIS.md §5): time-series momentum, monthly, 12-1.

At the **last 1h close of each UTC calendar month** ``m`` the rule looks at the month-end
closes ``C``: the sign of the return from the close 12 months earlier (``C[m-12]``) to the close
1 month earlier (``C[m-1]``), skipping the latest month. Long if positive; short (variant
``long_short``) or flat (variant ``long_flat``) if negative; flat if exactly zero. The target is
held for the next calendar month (the fill lands at the first open of ``m+1``). Until twelve
month-end closes exist the target is flat, which is why registered runs warm the strategy up on
train-split history (HYPOTHESIS.md §5 allows lookback before the split start).

The month end is detected from the bar's own close time (``close_time_ms + 1`` starts a new
month); a missing final hour of a month means no rebalance that month and the position carries.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import ClassVar, Final

from cts.core.time import month_of
from cts.core.types import Bar, Direction, Position, Regime, StructureSignal
from cts.strategies.base import FLAT, LONG, SHORT, BaseStrategy, StrategyError, as_direction

LOOKBACK_MONTHS: Final[int] = 12
SKIP_MONTHS: Final[int] = 1
LONG_SHORT: Final[str] = "long_short"
LONG_FLAT: Final[str] = "long_flat"


def month_index(year_month: str) -> int:
    year, month = year_month.split("-")
    return int(year) * 12 + int(month) - 1


def is_last_bar_of_month(bar: Bar) -> bool:
    return month_of(bar.close_time_ms + 1) != month_of(bar.close_time_ms)


class TimeSeriesMomentumStrategy(BaseStrategy):
    strategy: ClassVar[str] = "tsm_12_1"
    variants: ClassVar[tuple[str, ...]] = (LONG_SHORT, LONG_FLAT)

    def __init__(self, variant: str, symbol: str, params: Mapping[str, object] | None = None) -> None:
        super().__init__(variant, symbol, params)
        self._month_end_closes: dict[int, Decimal] = {}
        self._target_direction: Direction = FLAT
        self._last_signal_month: int | None = None

    @property
    def target_direction(self) -> Direction:
        return self._target_direction

    @property
    def month_end_closes(self) -> Mapping[int, Decimal]:
        return dict(self._month_end_closes)

    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None:
        if is_last_bar_of_month(bar):
            m = month_index(month_of(bar.close_time_ms))
            self._month_end_closes[m] = bar.close
            self._last_signal_month = m
            start = self._month_end_closes.get(m - LOOKBACK_MONTHS)
            end = self._month_end_closes.get(m - SKIP_MONTHS)
            if start is not None and end is not None:
                if end > start:
                    self._target_direction = LONG
                elif end < start:
                    self._target_direction = SHORT if self._variant == LONG_SHORT else FLAT
                else:
                    self._target_direction = FLAT
            else:
                self._target_direction = FLAT
            # keep only what later decisions can read
            oldest = m - LOOKBACK_MONTHS
            for key in [k for k in self._month_end_closes if k < oldest]:
                del self._month_end_closes[key]
        return self._target_direction

    def _extra_state(self) -> dict[str, object]:
        return {
            "month_end_closes": {str(k): str(v) for k, v in sorted(self._month_end_closes.items())},
            "target_direction": self._target_direction,
            "last_signal_month": self._last_signal_month,
        }

    def _load_extra(self, extra: dict[str, object]) -> None:
        closes = extra.get("month_end_closes", {})
        if not isinstance(closes, dict):
            raise StrategyError("month_end_closes must be a mapping")
        self._month_end_closes = {int(k): Decimal(str(v)) for k, v in closes.items()}
        self._target_direction = as_direction(extra.get("target_direction", FLAT))
        last = extra.get("last_signal_month")
        self._last_signal_month = None if last is None else int(str(last))


__all__ = ["LONG_FLAT", "LONG_SHORT", "TimeSeriesMomentumStrategy", "is_last_bar_of_month", "month_index"]
