"""Causal market-regime classifier (plan task E-12b; the definitions of docs/HYPOTHESIS.md §4, frozen, not tuned).

The :class:`~cts.core.types.Regime` enum (five regimes plus ``UNKNOWN``) lives in ``cts.core.types`` so the
``Strategy`` contract could be typed in E-07; it is re-exported here as the plan's ``cts.features.regime.Regime``.

E-12a shipped a stub that returned ``UNKNOWN`` on every bar so that the strategy interface, the per-bar log and the
stratified metrics were final while the H1 experiments ran. E-46 replaces it with the pre-registered classifier,
behind the same ``update`` / ``state_dict`` / ``load_state`` interface, exactly as HYPOTHESIS.md §4 states it (every
constant is in :data:`REGIME_CONSTANTS` and a test asserts it equals the document's §8.1 ``regime`` block):

* **trend ratio** ``r_t = SMA_50(close) / SMA_200(close)`` over the 50 and 200 most recent 1h bars, inclusive of
  ``t``; raw trend ``BULL`` if ``r_t > 1.05``, ``BEAR`` if ``r_t < 0.95``, else ``SIDEWAYS``;
* **realised volatility** ``RV30_t``: sample standard deviation of the 720 most recent hourly log returns of the
  close (30 days) × √8760; **volatility percentile**: the fraction of the 2,160 most recent ``RV30`` values
  (90 days, inclusive of ``t``) that are ≤ ``RV30_t``; ``HIGH_VOL`` when the percentile is ≥ 0.50, else ``LOW_VOL``;
* **combination**: ``SIDEWAYS`` is volatility-agnostic, otherwise ``<trend>_<vol>``;
* **hysteresis**: the trend label changes only after the raw label has been on the new side for 2 consecutive bar
  closes (the change is applied at the second close);
* **minimum dwell**: a regime label, once assigned, is held for at least 24 bars; a change is applied at the first
  bar at or after dwell expiry on which the hysteresis-confirmed conditions still call for it;
* **warm-up**: ``UNKNOWN`` until SMA_200, the 720-return ``RV30`` and its 2,160-value history all exist — the
  2,880th bar seen is the first labelled one;
* **gaps**: windows count bars actually present; no interpolation and no reset on ``gap_before``.

Everything at the close of bar ``t`` is computed from bars ≤ ``t`` only (filtered, never smoothed, never recomputed
with later data); the moving averages are rolling Decimal sums, the volatility is summed afresh over its window at
every bar (``math.fsum``, so a checkpoint restores it bit for bit) and the percentile is taken on a sorted copy of
the ``RV30`` window. The trend ratio is computed in ``Decimal`` from the bars' Decimal closes so that the 1.05 /
0.95 bands are compared exactly; the log returns and ``RV30`` are floats (a standard deviation is a floating-point
statistic). No strategy of the catalog reads the label (HYPOTHESIS.md §4 budgets regime-gated variants that were
never spent; H3 pre-registers none), so the label changes nothing but the ``regime`` column of ``per_bar.csv`` and
the regime slices of the analytics (``tests/test_regime.py`` demonstrates it on the harness).

For a symbol set the label in force at the previous close of ``BTCUSDT`` is the portfolio's market regime for the bar
(docs/BACKTEST_PROTOCOL.md §6; docs/HYPOTHESIS_H3.md §4.1): the set harness runs one detector per symbol and the
analytics (:mod:`cts.analytics.regimes`) read the reference symbol's column.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right, insort
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from cts.core.types import Bar, Regime

REGIMES: Final[tuple[Regime, ...]] = (
    Regime.BULL_HIGH_VOL,
    Regime.BULL_LOW_VOL,
    Regime.BEAR_HIGH_VOL,
    Regime.BEAR_LOW_VOL,
    Regime.SIDEWAYS,
)

PERIODS_PER_YEAR: Final[int] = 8_760
TREND_BULL: Final[str] = "BULL"
TREND_BEAR: Final[str] = "BEAR"
TREND_SIDEWAYS: Final[str] = "SIDEWAYS"
VOL_HIGH: Final[str] = "HIGH_VOL"
VOL_LOW: Final[str] = "LOW_VOL"
STATE_KIND: Final[str] = "e12b"


@dataclass(frozen=True, slots=True)
class RegimeParams:
    """The pre-registered constants of HYPOTHESIS.md §4 (§8.1 ``regime``); the defaults are the frozen values."""

    sma_fast: int = 50
    sma_slow: int = 200
    bull_above: Decimal = Decimal("1.05")
    bear_below: Decimal = Decimal("0.95")
    rv_window_bars: int = 720
    rv_rank_window_bars: int = 2160
    high_vol_percentile: float = 0.50
    hysteresis_bars: int = 2
    min_dwell_bars: int = 24
    warmup_bars: int = 2880

    def __post_init__(self) -> None:
        if not 0 < self.sma_fast <= self.sma_slow:
            raise ValueError("0 < sma_fast <= sma_slow is required")
        if not self.bear_below < self.bull_above:
            raise ValueError("bear_below must be below bull_above")
        if self.rv_window_bars < 2 or self.rv_rank_window_bars < 1:
            raise ValueError("rv_window_bars >= 2 and rv_rank_window_bars >= 1 are required")
        if self.hysteresis_bars < 1 or self.min_dwell_bars < 1:
            raise ValueError("hysteresis_bars and min_dwell_bars must be positive")
        needed = self.required_bars
        if self.warmup_bars < needed:
            raise ValueError(f"warmup_bars {self.warmup_bars} is shorter than the {needed} bars the windows need")

    @property
    def required_bars(self) -> int:
        """Bars until SMA_slow, the first ``RV`` value and its full rank window all exist (2,880 at the defaults)."""
        return max(self.sma_slow, self.rv_window_bars + self.rv_rank_window_bars)

    def as_constants(self) -> dict[str, object]:
        return {
            "sma_fast": self.sma_fast,
            "sma_slow": self.sma_slow,
            "bull_above": float(self.bull_above),
            "bear_below": float(self.bear_below),
            "rv_window_bars": self.rv_window_bars,
            "rv_rank_window_bars": self.rv_rank_window_bars,
            "high_vol_percentile": self.high_vol_percentile,
            "hysteresis_bars": self.hysteresis_bars,
            "min_dwell_bars": self.min_dwell_bars,
            "warmup_bars": self.warmup_bars,
        }


DEFAULT_PARAMS: Final[RegimeParams] = RegimeParams()
#: The classifier's copy of HYPOTHESIS.md §8.1 ``regime`` (without ``gate_rule``, a strategy rule); a test pins it.
REGIME_CONSTANTS: Final[Mapping[str, object]] = DEFAULT_PARAMS.as_constants()


def combine(trend: str, vol: str) -> Regime:
    """``SIDEWAYS`` is volatility-agnostic; otherwise ``<trend>_<vol>``."""
    if trend == TREND_SIDEWAYS:
        return Regime.SIDEWAYS
    return Regime[f"{trend}_{vol}"]


class RegimeDetector:
    """The E-12b classifier: one instance per symbol, fed every bar in order (warm-up bars included)."""

    def __init__(self, params: RegimeParams = DEFAULT_PARAMS) -> None:
        self.params = params
        self._bars_seen = 0
        self._last_close_time_ms: int | None = None
        self._prev_close: Decimal | None = None
        self._closes: deque[Decimal] = deque()  # the sma_slow most recent closes (sma_fast is its tail)
        self._sum_fast = Decimal(0)
        self._sum_slow = Decimal(0)
        self._returns: deque[float] = deque()  # the rv_window_bars most recent log returns
        self._rv: deque[float] = deque()  # the rv_rank_window_bars most recent RV30 values, oldest first
        self._rv_sorted: list[float] = []  # the same values, sorted (for the percentile)
        self._confirmed_trend: str | None = None  # hysteresis-confirmed trend label
        self._pending_trend: str | None = None
        self._pending_count = 0
        self._current = Regime.UNKNOWN
        self._held_bars = 0  # bars the current label has been held (dwell)
        # the latest raw quantities, exposed for diagnostics and tests
        self.trend_ratio: Decimal | None = None
        self.raw_trend: str | None = None
        self.rv_annual: float | None = None
        self.vol_percentile: float | None = None
        self.vol_label: str | None = None

    # ---- the update -------------------------------------------------------------------

    def update(self, bar: Bar) -> Regime:
        """Consume the bar closed at ``bar.close_time_ms`` (strictly increasing) and return the label in force."""
        if self._last_close_time_ms is not None and bar.close_time_ms <= self._last_close_time_ms:
            raise ValueError(f"bars must arrive in order: {bar.close_time_ms} after {self._last_close_time_ms}")
        self._last_close_time_ms = bar.close_time_ms
        self._bars_seen += 1
        p = self.params
        close = bar.close
        # trend: rolling sums over the sma_slow window; the fast sum is maintained over its last sma_fast entries
        self._closes.append(close)
        self._sum_slow += close
        self._sum_fast += close
        n = len(self._closes)
        if n > p.sma_fast:
            self._sum_fast -= self._closes[n - p.sma_fast - 1]
        if n > p.sma_slow:
            self._sum_slow -= self._closes.popleft()
            n -= 1
        if n >= p.sma_slow:
            ratio = (self._sum_fast / p.sma_fast) / (self._sum_slow / p.sma_slow)
            self.trend_ratio = ratio
            if ratio > p.bull_above:
                self.raw_trend = TREND_BULL
            elif ratio < p.bear_below:
                self.raw_trend = TREND_BEAR
            else:
                self.raw_trend = TREND_SIDEWAYS
        # volatility: log returns of the close, RV over the last rv_window_bars returns, percentile over the rank window
        if self._prev_close is not None:
            r = math.log(float(close) / float(self._prev_close))
            self._returns.append(r)
            if len(self._returns) > p.rv_window_bars:
                self._returns.popleft()
            if len(self._returns) >= p.rv_window_bars:
                # the sums are taken afresh over the window (``fsum``: exactly rounded) so that the value depends on
                # the window's contents alone — no rolling drift, and a checkpoint restores it bit for bit
                m = len(self._returns)
                total = math.fsum(self._returns)
                var = (math.fsum(x * x for x in self._returns) - total * total / m) / (m - 1)
                rv = math.sqrt(max(var, 0.0)) * math.sqrt(PERIODS_PER_YEAR)
                self.rv_annual = rv
                self._rv.append(rv)
                insort(self._rv_sorted, rv)
                if len(self._rv) > p.rv_rank_window_bars:
                    gone = self._rv.popleft()
                    del self._rv_sorted[bisect_left(self._rv_sorted, gone)]
                if len(self._rv) >= p.rv_rank_window_bars:
                    pct = bisect_right(self._rv_sorted, rv) / len(self._rv_sorted)
                    self.vol_percentile = pct
                    self.vol_label = VOL_HIGH if pct >= p.high_vol_percentile else VOL_LOW
        self._prev_close = close
        if self._bars_seen < p.warmup_bars or self.raw_trend is None or self.vol_label is None:
            return Regime.UNKNOWN
        self._apply_hysteresis(self.raw_trend)
        assert self._confirmed_trend is not None
        candidate = combine(self._confirmed_trend, self.vol_label)
        if self._current is Regime.UNKNOWN:
            self._current, self._held_bars = candidate, 1
        elif candidate is not self._current and self._held_bars >= p.min_dwell_bars:
            self._current, self._held_bars = candidate, 1
        else:
            self._held_bars += 1
        return self._current

    def _apply_hysteresis(self, raw: str) -> None:
        if self._confirmed_trend is None:
            self._confirmed_trend = raw  # the first labelled bar takes the raw trend: nothing to change from
            return
        if raw == self._confirmed_trend:
            self._pending_trend, self._pending_count = None, 0
            return
        if raw == self._pending_trend:
            self._pending_count += 1
        else:
            self._pending_trend, self._pending_count = raw, 1
        if self._pending_count >= self.params.hysteresis_bars:
            self._confirmed_trend = raw
            self._pending_trend, self._pending_count = None, 0

    # ---- introspection ------------------------------------------------------------------

    @property
    def current(self) -> Regime:
        return self._current

    @property
    def bars_seen(self) -> int:
        return self._bars_seen

    @property
    def confirmed_trend(self) -> str | None:
        return self._confirmed_trend

    @property
    def held_bars(self) -> int:
        return self._held_bars

    # ---- checkpoint ---------------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        return {
            "kind": STATE_KIND,
            "params": self.params.as_constants(),
            "bars_seen": self._bars_seen,
            "last_close_time_ms": self._last_close_time_ms,
            "prev_close": None if self._prev_close is None else str(self._prev_close),
            "closes": [str(c) for c in self._closes],
            "returns": list(self._returns),
            "rv": list(self._rv),
            "confirmed_trend": self._confirmed_trend,
            "pending_trend": self._pending_trend,
            "pending_count": self._pending_count,
            "current": self._current.value,
            "held_bars": self._held_bars,
            "trend_ratio": None if self.trend_ratio is None else str(self.trend_ratio),
            "raw_trend": self.raw_trend,
            "rv_annual": self.rv_annual,
            "vol_percentile": self.vol_percentile,
            "vol_label": self.vol_label,
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        bars_seen = state.get("bars_seen", 0)
        last = state.get("last_close_time_ms")
        if not isinstance(bars_seen, int) or isinstance(bars_seen, bool) or bars_seen < 0:
            raise ValueError("bars_seen must be a non-negative int")
        if last is not None and (not isinstance(last, int) or isinstance(last, bool)):
            raise ValueError("last_close_time_ms must be an int or None")
        kind = state.get("kind", STATE_KIND)
        if kind != STATE_KIND:
            raise ValueError(f"regime state of kind {kind!r} cannot be loaded into the {STATE_KIND} classifier")
        closes = state.get("closes", [])
        returns = state.get("returns", [])
        rv = state.get("rv", [])
        if not isinstance(closes, list) or not isinstance(returns, list) or not isinstance(rv, list):
            raise ValueError("closes, returns and rv must be lists")
        self._bars_seen = bars_seen
        self._last_close_time_ms = last
        prev = state.get("prev_close")
        self._prev_close = None if prev is None else Decimal(str(prev))
        self._closes = deque(Decimal(str(c)) for c in closes)
        p = self.params
        self._sum_slow = sum(self._closes, Decimal(0))
        self._sum_fast = sum(list(self._closes)[-p.sma_fast :], Decimal(0))
        self._returns = deque(float(x) for x in returns)
        self._rv = deque(float(x) for x in rv)
        self._rv_sorted = sorted(self._rv)
        trend = state.get("confirmed_trend")
        self._confirmed_trend = None if trend is None else str(trend)
        pending = state.get("pending_trend")
        self._pending_trend = None if pending is None else str(pending)
        count = state.get("pending_count", 0)
        self._pending_count = count if isinstance(count, int) and not isinstance(count, bool) else 0
        self._current = Regime(str(state.get("current", Regime.UNKNOWN.value)))
        held = state.get("held_bars", 0)
        self._held_bars = held if isinstance(held, int) and not isinstance(held, bool) else 0
        ratio = state.get("trend_ratio")
        self.trend_ratio = None if ratio is None else Decimal(str(ratio))
        raw = state.get("raw_trend")
        self.raw_trend = None if raw is None else str(raw)
        rva = state.get("rv_annual")
        self.rv_annual = None if rva is None else float(str(rva))
        pct = state.get("vol_percentile")
        self.vol_percentile = None if pct is None else float(str(pct))
        vol = state.get("vol_label")
        self.vol_label = None if vol is None else str(vol)


__all__ = [
    "DEFAULT_PARAMS",
    "REGIMES",
    "REGIME_CONSTANTS",
    "STATE_KIND",
    "Regime",
    "RegimeDetector",
    "RegimeParams",
    "combine",
]
