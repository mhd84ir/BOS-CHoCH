"""The causal delisting window of family H3 (task E-45; docs/HYPOTHESIS_H3.md §7.6; docs/RISK_POLICY.md §8).

A symbol **enters the window** at the first close at which any of these holds, all from data known at that close:

(a) ``missing_settlement`` — its last known settlement is older than ``missing_settlement_intervals`` × its declared
    funding interval (a missing settlement is the earliest signal a delisting leaves in this data: the funding
    files stop at the last settlement while kline files continue);
(b) ``zero_volume`` — its last ``zero_volume_bars`` hourly bars all have zero quote volume (a placeholder tail or an
    untraded day);
(c) ``stale_bar`` — its last bar is older than ``stale_bar_intervals`` intervals (the existing stale-bar rule).

Inside the window no opening or increasing intent passes (the risk engine rejects it, ``delisting_window:<trigger>``;
the universe rule has already excluded the name), and the harness closes any position by a reduce-only market intent
at the next available open at the normal slippage; the name leaves its leg. The window **ends** when none of the
three holds again — a settlement and a traded bar reappeared (a delist-and-relist gap). For a symbol whose data ends
for good the forced close of ``docs/BACKTEST_PROTOCOL.md`` §9.3 stays the operative rule at its last traded bar; the
monitor never looks at an ended symbol.

The monitor is pure bookkeeping over per-symbol observations the harness hands it at every close (warm-up included,
so the state is right at the first in-window close); it records every entry and exit with its trigger, is
deterministic, and round-trips through ``state_dict`` / ``load_state``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

TRIGGER_MISSING_SETTLEMENT: Final[str] = "missing_settlement"
TRIGGER_ZERO_VOLUME: Final[str] = "zero_volume"
TRIGGER_STALE_BAR: Final[str] = "stale_bar"
TRIGGERS: Final[tuple[str, ...]] = (TRIGGER_MISSING_SETTLEMENT, TRIGGER_ZERO_VOLUME, TRIGGER_STALE_BAR)


class DelistingMonitorError(ValueError):
    """Bad parameters or a state saved under other parameters."""


@dataclass(frozen=True, slots=True)
class SymbolObservation:
    """What is known of one symbol at one close of the set."""

    symbol: str
    close_ms: int
    last_bar_close_ms: int
    zero_volume_run: int  # consecutive zero-quote-volume bars at the end of the symbol's stream
    last_settlement_ms: int | None
    declared_interval_ms: int | None  # the interval the data declares for the last settlement

    def __post_init__(self) -> None:
        if self.last_bar_close_ms > self.close_ms:
            raise DelistingMonitorError(f"{self.symbol}: a bar closing after the close is a look-ahead")
        if self.last_settlement_ms is not None and self.last_settlement_ms > self.close_ms:
            raise DelistingMonitorError(f"{self.symbol}: a settlement after the close is a look-ahead")
        if self.zero_volume_run < 0:
            raise DelistingMonitorError("zero_volume_run cannot be negative")


@dataclass(frozen=True, slots=True)
class WindowTransition:
    """One entry into or exit from the window, with the triggers that held at that close."""

    symbol: str
    close_ms: int
    event: str  # "enter" | "exit"
    triggers: tuple[str, ...]
    entered_ms: int | None = None  # on an exit: when the window had opened

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "close_ms": self.close_ms,
            "event": self.event,
            "triggers": list(self.triggers),
            "entered_ms": self.entered_ms,
        }


@dataclass(slots=True)
class _WindowState:
    entered_ms: int
    triggers: tuple[str, ...]


class DelistingWindowMonitor:
    def __init__(
        self,
        *,
        missing_settlement_intervals: int,
        zero_volume_bars: int,
        stale_bar_intervals: int,
        interval_ms: int,
    ) -> None:
        if missing_settlement_intervals < 1 or zero_volume_bars < 1 or stale_bar_intervals < 1 or interval_ms <= 0:
            raise DelistingMonitorError("the delisting window needs positive parameters")
        self.missing_settlement_intervals = missing_settlement_intervals
        self.zero_volume_bars = zero_volume_bars
        self.stale_bar_intervals = stale_bar_intervals
        self.interval_ms = interval_ms
        self._open: dict[str, _WindowState] = {}
        self.transitions: list[WindowTransition] = []
        self.entries = 0
        self.exits = 0

    # ---- queries ----------------------------------------------------------------------

    def trigger(self, symbol: str) -> str | None:
        """The first trigger that opened the symbol's window, ``None`` outside it."""
        state = self._open.get(symbol)
        return None if state is None else state.triggers[0]

    def in_window(self, symbol: str) -> bool:
        return symbol in self._open

    def active(self) -> frozenset[str]:
        return frozenset(self._open)

    def entered_ms(self, symbol: str) -> int | None:
        state = self._open.get(symbol)
        return None if state is None else state.entered_ms

    # ---- the rule ----------------------------------------------------------------------

    def triggers_at(self, obs: SymbolObservation) -> tuple[str, ...]:
        held: list[str] = []
        if obs.last_settlement_ms is not None and obs.declared_interval_ms is not None and obs.declared_interval_ms > 0:
            if obs.close_ms - obs.last_settlement_ms > self.missing_settlement_intervals * obs.declared_interval_ms:
                held.append(TRIGGER_MISSING_SETTLEMENT)
        if obs.zero_volume_run >= self.zero_volume_bars:
            held.append(TRIGGER_ZERO_VOLUME)
        if obs.close_ms - obs.last_bar_close_ms > self.stale_bar_intervals * self.interval_ms:
            held.append(TRIGGER_STALE_BAR)
        return tuple(held)

    def observe(self, obs: SymbolObservation) -> WindowTransition | None:
        """Update the symbol's window state with this close's observation; returns the transition, if any."""
        held = self.triggers_at(obs)
        state = self._open.get(obs.symbol)
        if state is None and held:
            self._open[obs.symbol] = _WindowState(obs.close_ms, held)
            self.entries += 1
            transition = WindowTransition(obs.symbol, obs.close_ms, "enter", held)
            self.transitions.append(transition)
            return transition
        if state is not None and not held:
            del self._open[obs.symbol]
            self.exits += 1
            transition = WindowTransition(obs.symbol, obs.close_ms, "exit", state.triggers, state.entered_ms)
            self.transitions.append(transition)
            return transition
        return None

    # ---- checkpointing -----------------------------------------------------------------

    def params(self) -> dict[str, int]:
        return {
            "missing_settlement_intervals": self.missing_settlement_intervals,
            "zero_volume_bars": self.zero_volume_bars,
            "stale_bar_intervals": self.stale_bar_intervals,
            "interval_ms": self.interval_ms,
        }

    def state_dict(self) -> dict[str, object]:
        return {
            **self.params(),
            "open": {
                s: {"entered_ms": w.entered_ms, "triggers": list(w.triggers)} for s, w in sorted(self._open.items())
            },
            "entries": self.entries,
            "exits": self.exits,
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        for key, value in self.params().items():
            if state.get(key) != value:
                raise DelistingMonitorError(f"delisting-window state was saved under another {key}")
        raw = state.get("open", {})
        if not isinstance(raw, Mapping):
            raise DelistingMonitorError("bad delisting-window state")
        self._open = {}
        for symbol, w in raw.items():
            if not isinstance(w, Mapping) or not isinstance(w.get("triggers"), list):
                raise DelistingMonitorError("bad delisting-window state")
            triggers = tuple(str(t) for t in w["triggers"])
            if not triggers or any(t not in TRIGGERS for t in triggers):
                raise DelistingMonitorError("bad delisting-window trigger")
            self._open[str(symbol)] = _WindowState(int(str(w["entered_ms"])), triggers)
        self.entries = int(str(state.get("entries", 0)))
        self.exits = int(str(state.get("exits", 0)))


__all__ = [
    "TRIGGERS",
    "TRIGGER_MISSING_SETTLEMENT",
    "TRIGGER_STALE_BAR",
    "TRIGGER_ZERO_VOLUME",
    "DelistingMonitorError",
    "DelistingWindowMonitor",
    "SymbolObservation",
    "WindowTransition",
]
