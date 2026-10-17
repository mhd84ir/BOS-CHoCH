"""Strategy base class (plan task E-13; contract ``Strategy`` in plan D.2).

A strategy is a pure target generator: it sees the bar that just closed, the
structure signal of that bar (if any), the causal regime label and its own
position, and answers with a :class:`~cts.core.types.Signal` naming a target
direction (``long`` / ``short`` / ``flat``) with strength 1.0, or ``None`` when
it has no opinion. It never sees prices after the bar, never constructs an
order, and (import boundary, plan H.2) can never reach the risk engine, the
execution layer or the exchange: ``tests/test_import_boundaries.py`` fails on
any such import under ``cts/strategies``.

Subclasses implement :meth:`BaseStrategy._target`; the base class validates
ordering and symbol, builds the ``Signal`` and serialises the common state.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar, Final, get_args

from cts.core.types import Bar, Direction, Position, Regime, Signal, StructureSignal

DIRECTIONS: Final[tuple[Direction, ...]] = get_args(Direction)
LONG: Final[Direction] = "long"
SHORT: Final[Direction] = "short"
FLAT: Final[Direction] = "flat"


class StrategyError(ValueError):
    """Bad variant, bad parameters, or a bar stream that violates the contract."""


def as_direction(value: object) -> Direction:
    if value == LONG:
        return LONG
    if value == SHORT:
        return SHORT
    if value == FLAT:
        return FLAT
    raise StrategyError(f"not a direction: {value!r}")


class BaseStrategy(ABC):
    """Common machinery; a concrete strategy sets ``strategy`` / ``variants`` and implements ``_target``."""

    strategy: ClassVar[str]
    variants: ClassVar[tuple[str, ...]]

    def __init__(self, variant: str, symbol: str, params: Mapping[str, object] | None = None) -> None:
        if variant not in self.variants:
            raise StrategyError(f"{self.strategy}: unknown variant {variant!r}; one of {self.variants}")
        if not symbol:
            raise StrategyError("symbol is required")
        self._variant = variant
        self._symbol = symbol
        self._params: Mapping[str, object] = dict(params or {})
        self._last_close_time_ms: int | None = None
        self._bars_seen = 0

    # ---- identity -----------------------------------------------------------------------

    @property
    def strategy_id(self) -> str:
        base = f"{self.strategy}/{self._variant}"
        return base + "+inverted" if self.inverted else base

    @property
    def inverted(self) -> bool:
        """``params.invert_direction``: the inverted-signal sanity check of plan G.2 (criterion T10).

        The inverted strategy swaps ``long`` and ``short`` in every target it emits (``flat`` stays
        flat); it is a different configuration (its own ``config_hash`` and ``strategy_id``) and is
        registered like any trial.
        """
        return bool(self._params.get("invert_direction", False))

    @property
    def variant(self) -> str:
        return self._variant

    @property
    def symbol(self) -> str:
        return self._symbol

    @property
    def params(self) -> Mapping[str, object]:
        return self._params

    @property
    def bars_seen(self) -> int:
        return self._bars_seen

    # ---- the contract -------------------------------------------------------------------

    def on_bar(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> Signal | None:
        if bar.symbol != self._symbol:
            raise StrategyError(f"{self.strategy_id} trades {self._symbol}, got a bar of {bar.symbol}")
        if self._last_close_time_ms is not None and bar.close_time_ms <= self._last_close_time_ms:
            raise StrategyError(f"bars must arrive in order: {bar.close_time_ms} after {self._last_close_time_ms}")
        if structure is not None and (structure.symbol != bar.symbol or structure.close_time_ms != bar.close_time_ms):
            raise StrategyError("the structure signal must belong to this bar")
        if position.symbol != self._symbol:
            raise StrategyError("the position must be this strategy's symbol")
        self._last_close_time_ms = bar.close_time_ms
        self._bars_seen += 1
        target = self._target(bar, structure, regime, position)
        if target is None:
            return None
        if self.inverted:
            target = SHORT if target == LONG else LONG if target == SHORT else FLAT
        return Signal(
            decision_time_ms=bar.close_time_ms,
            symbol=self._symbol,
            strategy_id=self.strategy_id,
            target_direction=target,
            strength=1.0,
        )

    @abstractmethod
    def _target(
        self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position
    ) -> Direction | None: ...

    # ---- checkpointing ------------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "symbol": self._symbol,
            "last_close_time_ms": self._last_close_time_ms,
            "bars_seen": self._bars_seen,
            "extra": self._extra_state(),
        }

    def load_state(self, state: dict[str, object]) -> None:
        if state.get("strategy_id") != self.strategy_id or state.get("symbol") != self._symbol:
            raise StrategyError("state belongs to a different strategy or symbol")
        last = state.get("last_close_time_ms")
        if last is not None and (isinstance(last, bool) or not isinstance(last, int)):
            raise StrategyError("last_close_time_ms must be int or None")
        seen = state.get("bars_seen", 0)
        if isinstance(seen, bool) or not isinstance(seen, int) or seen < 0:
            raise StrategyError("bars_seen must be a non-negative int")
        extra = state.get("extra", {})
        if not isinstance(extra, dict):
            raise StrategyError("extra must be a mapping")
        self._load_extra(extra)
        self._last_close_time_ms = last
        self._bars_seen = seen

    def _extra_state(self) -> dict[str, object]:
        return {}

    def _load_extra(self, extra: dict[str, object]) -> None:
        return None


# --------------------------------------------------------------------------------------
# helpers shared by the baselines
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Entry:
    index: int
    value: Decimal


class SlidingExtreme:
    """Max (or min) over the last ``window`` pushed values in O(1) amortised (monotonic deque).

    ``extreme()`` is ``None`` until ``window`` values have been pushed. Query *before* pushing the
    current bar to get the extreme over the previous ``window`` bars excluding the current one.
    """

    def __init__(self, window: int, *, want_max: bool) -> None:
        if window < 1:
            raise StrategyError("window must be >= 1")
        self.window = window
        self.want_max = want_max
        self._count = 0
        self._deque: deque[_Entry] = deque()

    def push(self, value: Decimal) -> None:
        index = self._count
        self._count += 1
        dq = self._deque
        if self.want_max:
            while dq and dq[-1].value <= value:
                dq.pop()
        else:
            while dq and dq[-1].value >= value:
                dq.pop()
        dq.append(_Entry(index, value))
        oldest_allowed = index - self.window + 1
        while dq and dq[0].index < oldest_allowed:
            dq.popleft()

    @property
    def warm(self) -> bool:
        return self._count >= self.window

    def extreme(self) -> Decimal | None:
        return self._deque[0].value if self.warm else None

    def state(self) -> dict[str, object]:
        return {"count": self._count, "entries": [[e.index, str(e.value)] for e in self._deque]}

    def load(self, state: Mapping[str, object]) -> None:
        count = state.get("count")
        entries = state.get("entries")
        if isinstance(count, bool) or not isinstance(count, int) or not isinstance(entries, list):
            raise StrategyError("bad SlidingExtreme state")
        self._count = count
        self._deque = deque(_Entry(int(e[0]), Decimal(str(e[1]))) for e in entries)


__all__ = [
    "DIRECTIONS",
    "FLAT",
    "LONG",
    "SHORT",
    "BaseStrategy",
    "SlidingExtreme",
    "StrategyError",
    "as_direction",
]
