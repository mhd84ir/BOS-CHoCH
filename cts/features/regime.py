"""Causal regime label (plan task E-12a: the stub; E-12b: the classifier of docs/HYPOTHESIS.md §4).

The :class:`~cts.core.types.Regime` enum (five regimes plus ``UNKNOWN``) lives
in ``cts.core.types`` so the ``Strategy`` contract could be typed in E-07; it
is re-exported here as the plan's ``cts.features.regime.Regime``.

Stage 3 ships :class:`RegimeDetector` as a **stub** that returns
``Regime.UNKNOWN`` for every bar, so that the strategy interface, the per-bar
log and the stratified metrics are final while experiments E1–E4 run. The
pre-registered classifier (SMA(50)/SMA(200) trend bands, trailing 30-day
realized-volatility percentile, 2-bar hysteresis, 24-bar dwell, 2,880-bar
warm-up) is implemented in E-12b, only before experiment E5, behind the same
``update``/``state_dict``/``load_state`` interface.
"""

from __future__ import annotations

from typing import Final

from cts.core.types import Bar, Regime

REGIMES: Final[tuple[Regime, ...]] = (
    Regime.BULL_HIGH_VOL,
    Regime.BULL_LOW_VOL,
    Regime.BEAR_HIGH_VOL,
    Regime.BEAR_LOW_VOL,
    Regime.SIDEWAYS,
)


class RegimeDetector:
    """E-12a stub: ``UNKNOWN`` on every bar; counts bars so a checkpoint round-trips."""

    def __init__(self) -> None:
        self._bars_seen = 0
        self._last_close_time_ms: int | None = None

    def update(self, bar: Bar) -> Regime:
        """Consume the bar closed at ``bar.close_time_ms`` (strictly increasing) and return the label."""
        if self._last_close_time_ms is not None and bar.close_time_ms <= self._last_close_time_ms:
            raise ValueError(f"bars must arrive in order: {bar.close_time_ms} after {self._last_close_time_ms}")
        self._last_close_time_ms = bar.close_time_ms
        self._bars_seen += 1
        return Regime.UNKNOWN

    @property
    def current(self) -> Regime:
        return Regime.UNKNOWN

    @property
    def bars_seen(self) -> int:
        return self._bars_seen

    def state_dict(self) -> dict[str, object]:
        return {"kind": "stub", "bars_seen": self._bars_seen, "last_close_time_ms": self._last_close_time_ms}

    def load_state(self, state: dict[str, object]) -> None:
        bars_seen = state.get("bars_seen", 0)
        last = state.get("last_close_time_ms")
        if not isinstance(bars_seen, int) or isinstance(bars_seen, bool) or bars_seen < 0:
            raise ValueError("bars_seen must be a non-negative int")
        if last is not None and (not isinstance(last, int) or isinstance(last, bool)):
            raise ValueError("last_close_time_ms must be an int or None")
        self._bars_seen = bars_seen
        self._last_close_time_ms = last


__all__ = ["REGIMES", "Regime", "RegimeDetector"]
