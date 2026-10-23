"""The portfolio-strategy hook of the symbol-set harness (task E-43 item 4; implemented in E-44).

A single-symbol :class:`~cts.strategies.base.BaseStrategy` sees one bar and answers with a target
direction. The symbol-set harness (:mod:`cts.backtest.portfolio`) asks a **decision source** once per
close for every symbol at once. This stage ships one source — one single-symbol strategy per symbol
through the Phase-1 allocator — and fixes the seam where E-44's :class:`PortfolioStrategy` plugs in:

* :class:`CloseView` is everything a strategy may know at a close of the set: the bars that closed
  at this instant, each symbol's structure signal and regime label, every position, the equity, the
  latest bar of every symbol seen so far and the symbols whose data has ended. Nothing in it is
  later than ``close_time_ms``.
* :class:`PortfolioStrategy` maps a view to **target weights** per symbol (signed fractions of
  equity). E-44 implements the cross-sectional funding-carry rule of family H3 behind it and the
  allocator that turns weights into per-symbol intents (reduce-only first, volatility targeting,
  rank buffer, minimum-notional handling); none of that exists here.

Import boundary (plan H.2): this module, like every strategy, never imports the risk engine or
the execution layer (``tests/test_import_boundaries.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from cts.core.types import Bar, Position, Regime, StructureSignal


@dataclass(frozen=True, slots=True)
class CloseView:
    """What a decision source sees at one close of a symbol set (causal by construction)."""

    close_time_ms: int
    in_window: bool
    bars: Mapping[str, Bar]
    structure: Mapping[str, StructureSignal | None]
    regime: Mapping[str, Regime]
    positions: Mapping[str, Position]
    equity_usd: Decimal
    latest_bars: Mapping[str, Bar]
    ended: frozenset[str]

    def __post_init__(self) -> None:
        for symbol, bar in self.bars.items():
            if bar.symbol != symbol or bar.close_time_ms != self.close_time_ms:
                raise ValueError(f"bar of {bar.symbol} closing at {bar.close_time_ms} filed under {symbol}")
        for symbol, bar in self.latest_bars.items():
            if bar.close_time_ms > self.close_time_ms:
                raise ValueError(f"{symbol}: a latest bar closing after the view's close is a look-ahead")


class PortfolioStrategy(Protocol):
    """E-44's interface: bars of the set at a close → target weights (signed fraction of equity per symbol).

    A weight of zero (or an absent symbol) means flat; the allocator of E-44 turns the weights into
    intents. The strategy never sees prices after ``view.close_time_ms`` and never constructs an order.
    """

    @property
    def strategy_id(self) -> str: ...

    def on_close(self, view: CloseView) -> Mapping[str, Decimal]: ...

    def state_dict(self) -> dict[str, object]: ...

    def load_state(self, state: dict[str, object]) -> None: ...


__all__ = ["CloseView", "PortfolioStrategy"]
