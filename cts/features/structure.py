"""Structure feature adapter: engine events → :class:`~cts.core.types.StructureSignal` (plan task E-11, D.3 step 2).

Stage ≤ 4 (this module): :func:`compute_structure` runs the batch
:class:`~simulator.engine.BosChochEngine` **once** over the loaded bars and
emits every structure event and every ``ZONE_VIOLATED`` record as a
``StructureSignal`` stamped with the ``close_time_ms`` of its own bar. This is
causal because every field of an engine event is a function of bars ``≤ x2``
(plan B.4 signal timing contract, enforced by ``tests/test_engine_causal.py``)
and zone violations are stamped at the violating bar; the adapter's own
truncation test and the harness's truncation and shuffle-future tests
(``tests/test_lookahead.py``) prove it end to end. Stage 5 switches the
implementation to ``StructureTracker.step()`` (E-03b) behind the same
:class:`StructureSeries` interface.

Per-bar semantics
-----------------
The engine can emit up to two structure events on one bar (``CHoCH-`` followed
by ``BOS-``, or ``CHoCH+`` followed by ``BOS+``) plus any number of zone
violations, which it checks *before* the event checks of the same bar. The
series keeps them all, in emission order (zone violations first, then
structure events), and :meth:`StructureSeries.last_at` returns the last one:
its ``leg_after`` is the engine's leg state after the bar, which is what the
``Strategy.on_bar`` contract (one optional signal per bar) needs.

Prices
------
The engine works in ``float``; levels are converted back with
``Decimal(repr(x))`` (shortest round-tripping text), so a level equal to a bar's
``low``/``high`` compares equal to that bar's Decimal price.

Invalid bars
------------
A bar flagged ``invalid_ohlc`` (retained by the silver layer, never edited,
plan F.4) has no usable high/low/close, and the engine refuses such input. The
adapter treats it like a **missing** bar (plan D.4: state advances only on real
bars): it is left out of the engine's input and can carry no signal; its close
times are listed in :attr:`StructureSeries.skipped_close_times`. Real BTCUSDT
data has no such bar (docs/DATA_NOTES.md); the committed sample ZIP does.
"""

from __future__ import annotations

from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Final

import pandas as pd

from cts.core.types import Bar, StructureSignal
from simulator.engine import (
    LEG_NONE,
    ZONE_VIOLATED,
    BosChochEngine,
    EngineConfig,
    SimulationResult,
    StructureEvent,
    ZoneEvent,
)

ENGINE_PARAM_KEYS: Final[tuple[str, ...]] = ("left_bars", "right_bars", "min_bars", "max_swings")


class StructureError(ValueError):
    """The bar stream cannot be turned into structure signals (mixed symbols, disorder, bad params)."""


def engine_config_from_params(params: Mapping[str, object]) -> EngineConfig:
    """Build the engine configuration from a strategy's ``params`` mapping (plan E-13: parameters from YAML).

    Missing keys take the Pine defaults of :class:`EngineConfig`; present keys must be positive ints.
    """
    cfg = EngineConfig()
    for key in ENGINE_PARAM_KEYS:
        if key not in params:
            continue
        value = params[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise StructureError(f"engine parameter {key!r} must be a positive int, got {value!r}")
        setattr(cfg, key, value)
    return cfg


def _dec(value: float) -> Decimal:
    return Decimal(repr(value))


def _opt_dec(value: float | None) -> Decimal | None:
    return None if value is None else _dec(value)


def bars_to_frame(bars: Sequence[Bar]) -> pd.DataFrame:
    """``high``/``low``/``close`` as floats, in stream order (the engine never reads ``open`` or volume)."""
    return pd.DataFrame(
        {
            "high": [float(b.high) for b in bars],
            "low": [float(b.low) for b in bars],
            "close": [float(b.close) for b in bars],
        }
    )


@dataclass(frozen=True, slots=True)
class StructureSeries:
    """Every structure signal of one symbol over one bar stream, indexed by bar close time."""

    symbol: str
    close_times: Sequence[int]  # an ``array("q")``: 8 bytes per bar, not a tuple of ints (E-49)
    signals: tuple[StructureSignal, ...]
    by_close_time: Mapping[int, tuple[StructureSignal, ...]]
    final_leg: int
    final_protect_level: Decimal | None
    skipped_close_times: tuple[int, ...] = ()

    def at(self, close_time_ms: int) -> tuple[StructureSignal, ...]:
        """All signals emitted at the close of the bar closing at ``close_time_ms`` (empty when none)."""
        return self.by_close_time.get(close_time_ms, ())

    def last_at(self, close_time_ms: int) -> StructureSignal | None:
        """The last signal of that bar (its ``leg_after`` is the leg state after the bar), or ``None``."""
        found = self.by_close_time.get(close_time_ms)
        return found[-1] if found else None

    @property
    def structure_signals(self) -> tuple[StructureSignal, ...]:
        return tuple(s for s in self.signals if s.event != ZONE_VIOLATED)

    @property
    def zone_signals(self) -> tuple[StructureSignal, ...]:
        return tuple(s for s in self.signals if s.event == ZONE_VIOLATED)

    def truncated(self, close_time_ms: int) -> tuple[StructureSignal, ...]:
        """Signals with ``close_time_ms`` at or before the given instant (used by the invariance tests)."""
        return tuple(s for s in self.signals if s.close_time_ms <= close_time_ms)


def _validate_stream(bars: Sequence[Bar]) -> str:
    if not bars:
        raise StructureError("no bars")
    symbol = bars[0].symbol
    prev = bars[0].open_time_ms - 1
    for b in bars:
        if b.symbol != symbol:
            raise StructureError(f"mixed symbols in one stream: {symbol} and {b.symbol}")
        if b.open_time_ms <= prev:
            raise StructureError(f"bars are not strictly ordered at open_time_ms={b.open_time_ms}")
        prev = b.open_time_ms
    return symbol


def _signal_from_event(ev: StructureEvent, bars: Sequence[Bar], symbol: str) -> StructureSignal:
    return StructureSignal(
        close_time_ms=bars[ev.bar].close_time_ms,
        symbol=symbol,
        event=ev.type,
        leg_after=ev.leg_after,
        protect_level=_opt_dec(ev.protect_level),
        zone_level=_opt_dec(ev.zone_level),
        zone_is_demand=ev.zone_is_demand,
    )


def _signal_from_zone(
    z: ZoneEvent, bars: Sequence[Bar], symbol: str, leg_at_bar: int, protect_at_bar: Decimal | None
) -> StructureSignal:
    """A zone violation carries the leg state *at the moment of the check* (before the bar's own events)."""
    return StructureSignal(
        close_time_ms=bars[z.bar].close_time_ms,
        symbol=symbol,
        event=ZONE_VIOLATED,
        leg_after=leg_at_bar,
        protect_level=protect_at_bar,
        zone_level=_dec(z.zone_level),
        zone_is_demand=z.zone_is_demand,
    )


def series_from_result(result: SimulationResult, bars: Sequence[Bar], symbol: str) -> StructureSeries:
    """Translate an engine result into a :class:`StructureSeries` (pure; used by the adapter and its tests)."""
    # Leg / protect level in force before each bar's own events: walk structure events in order.
    events = result.events
    zone_events = result.zone_events
    signals: list[StructureSignal] = []
    by_bar: dict[int, list[StructureSignal]] = {}

    ei = 0
    leg = LEG_NONE
    protect: Decimal | None = None
    for z in zone_events:
        # Advance the leg state through every structure event on bars strictly before the violating bar.
        while ei < len(events) and events[ei].bar < z.bar:
            leg = events[ei].leg_after
            protect = _opt_dec(events[ei].protect_level)
            ei += 1
        by_bar.setdefault(z.bar, []).append(_signal_from_zone(z, bars, symbol, leg, protect))
    for ev in events:
        by_bar.setdefault(ev.bar, []).append(_signal_from_event(ev, bars, symbol))

    by_close: dict[int, tuple[StructureSignal, ...]] = {}
    for bar_index in sorted(by_bar):
        group = tuple(by_bar[bar_index])
        signals.extend(group)
        by_close[bars[bar_index].close_time_ms] = group

    return StructureSeries(
        symbol=symbol,
        close_times=array("q", (b.close_time_ms for b in bars)),
        signals=tuple(signals),
        by_close_time=MappingProxyType(by_close),
        final_leg=result.final_leg,
        final_protect_level=_opt_dec(result.final_protect_level),
    )


def compute_structure(bars: Sequence[Bar], config: EngineConfig | None = None) -> StructureSeries:
    """Run the batch engine once over ``bars`` and emit every event at its own bar's close."""
    symbol = _validate_stream(bars)
    valid = [b for b in bars if b.quality_flag != "invalid_ohlc"]
    skipped = tuple(b.close_time_ms for b in bars if b.quality_flag == "invalid_ohlc")
    if not valid:
        raise StructureError("every bar is invalid_ohlc")
    engine = BosChochEngine(config or EngineConfig())
    try:
        result = engine.run(bars_to_frame(valid))
    except ValueError as exc:  # engine input validation (NaN, high < low, close outside range)
        raise StructureError(f"engine rejected the bar stream: {exc}") from exc
    series = series_from_result(result, valid, symbol)
    if not skipped:
        return series
    return StructureSeries(
        symbol=series.symbol,
        close_times=array("q", (b.close_time_ms for b in bars)),
        signals=series.signals,
        by_close_time=series.by_close_time,
        final_leg=series.final_leg,
        final_protect_level=series.final_protect_level,
        skipped_close_times=skipped,
    )


__all__ = [
    "ENGINE_PARAM_KEYS",
    "StructureError",
    "StructureSeries",
    "bars_to_frame",
    "compute_structure",
    "engine_config_from_params",
    "series_from_result",
]
