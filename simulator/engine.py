"""Bar-by-bar BOS/CHoCH engine (batch port of ``bos_choch.pine``).

Everything the engine emits is knowable at the close of the bar it is emitted
on (plan section B.4, signal timing contract): structure events at the close of
the breaking bar ``x2``, zone violations at the close of the violating bar
``v > x2``.  The zone-violation check runs inside the bar loop *before* the
event checks of the same bar, exactly like ``f_check_zone_violations`` at Pine
line 239, so no field on an event ever depends on bars after the bar on which
it was set.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from simulator.pivots import pivot_high, pivot_low

LEG_NONE = 0
LEG_AFTER_BOS_PLUS = 1
LEG_AFTER_BOS_MINUS = 2
LEG_AFTER_CHOCH_MINUS = 3
LEG_AFTER_CHOCH_PLUS = 4

LEG_NAMES = {
    LEG_NONE: "LEG_NONE",
    LEG_AFTER_BOS_PLUS: "LEG_AFTER_BOS_PLUS",
    LEG_AFTER_BOS_MINUS: "LEG_AFTER_BOS_MINUS",
    LEG_AFTER_CHOCH_MINUS: "LEG_AFTER_CHOCH_MINUS",
    LEG_AFTER_CHOCH_PLUS: "LEG_AFTER_CHOCH_PLUS",
}

BULL_LEGS = (LEG_AFTER_BOS_PLUS, LEG_AFTER_CHOCH_PLUS)
BEAR_LEGS = (LEG_AFTER_BOS_MINUS, LEG_AFTER_CHOCH_MINUS)


@dataclass
class EngineConfig:
    left_bars: int = 3
    right_bars: int = 3
    min_bars: int = 5
    max_swings: int = 200  # Pine default (bos_choch.pine line 11); see docs/PINE_PARITY.md
    show_bos: bool = True
    show_choch: bool = True


@dataclass
class StructureEvent:
    bar: int
    type: str
    line_y: float
    x1: int
    x2: int
    leg_before: int
    leg_after: int
    protect_level: float | None = None
    active_high_bar: int | None = None
    active_low_bar: int | None = None
    zone_bar: int | None = None
    zone_level: float | None = None
    zone_is_demand: bool | None = None
    violated: bool = False
    violated_at_bar: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "bar": self.bar,
            "type": self.type,
            "line_y": self.line_y,
            "x1": self.x1,
            "x2": self.x2,
            "leg_before": self.leg_before,
            "leg_after": self.leg_after,
            "leg_before_name": LEG_NAMES[self.leg_before],
            "leg_after_name": LEG_NAMES[self.leg_after],
            "protect_level": self.protect_level,
            "active_high_bar": self.active_high_bar,
            "active_low_bar": self.active_low_bar,
            "zone_bar": self.zone_bar,
            "zone_level": self.zone_level,
            "zone_is_demand": self.zone_is_demand,
            "violated": self.violated,
            "violated_at_bar": self.violated_at_bar,
        }


ZONE_VIOLATED = "ZONE_VIOLATED"


@dataclass
class ZoneEvent:
    """A zone violation, emitted at the close of the violating bar.

    ``event_index`` points into ``SimulationResult.events`` at the structure
    event whose zone was broken; ``bar`` is always strictly greater than
    ``event_bar`` (a zone is only checked on bars after its creating event).
    """

    bar: int
    type: str
    event_index: int
    event_bar: int
    event_type: str
    zone_bar: int
    zone_level: float
    zone_is_demand: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "bar": self.bar,
            "type": self.type,
            "event_index": self.event_index,
            "event_bar": self.event_bar,
            "event_type": self.event_type,
            "zone_bar": self.zone_bar,
            "zone_level": self.zone_level,
            "zone_is_demand": self.zone_is_demand,
        }


@dataclass
class SimulationResult:
    events: list[StructureEvent] = field(default_factory=list)
    zone_events: list[ZoneEvent] = field(default_factory=list)
    final_leg: int = LEG_NONE
    final_protect_level: float | None = None
    df: pd.DataFrame | None = None


@dataclass
class _ActiveZone:
    event_index: int
    event_bar: int
    zone_bar: int
    zone_level: float
    zone_is_demand: bool


REQUIRED_COLUMNS = ("high", "low", "close")


def _validate_input(df: pd.DataFrame) -> None:
    """Reject input the engine would otherwise mis-handle silently.

    Raises ``ValueError`` when a required column is missing or non-numeric,
    when any ``high``/``low``/``close`` value is NaN or infinite, when
    ``high < low``, or when ``close`` lies outside ``[low, high]``.  ``open``
    is never read by the engine and is therefore not validated here; fixture
    level OHLC sanity (including ``open``) is tests/test_fixtures_valid.py.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"input is missing required column(s): {missing}")
    try:
        cols = {c: df[c].to_numpy(dtype=float) for c in REQUIRED_COLUMNS}
    except (TypeError, ValueError) as exc:
        raise ValueError(f"input columns {REQUIRED_COLUMNS} must be numeric: {exc}") from exc
    for name, values in cols.items():
        bad = np.flatnonzero(~np.isfinite(values))
        if bad.size:
            raise ValueError(f"column {name!r} has NaN/inf at row(s) {bad[:10].tolist()}")
    bad = np.flatnonzero(cols["high"] < cols["low"])
    if bad.size:
        raise ValueError(f"high < low at row(s) {bad[:10].tolist()}")
    bad = np.flatnonzero((cols["close"] < cols["low"]) | (cols["close"] > cols["high"]))
    if bad.size:
        raise ValueError(f"close outside [low, high] at row(s) {bad[:10].tolist()}")


def _trim_swings(bars: list[int], prices: list[float], max_swings: int) -> None:
    while len(bars) > max_swings:
        bars.pop(0)
        prices.pop(0)


def _store(bars: list[int], prices: list[float], bar: int, price: float, max_swings: int) -> None:
    bars.append(bar)
    prices.append(price)
    _trim_swings(bars, prices, max_swings)


def _range_extreme(
    highs: list[float],
    lows: list[float],
    x1: int,
    x2: int,
    want_low: bool,
) -> tuple[float | None, int | None]:
    ex_px: float | None = None
    ex_bar: int | None = None
    for b in range(max(x1, 0), x2 + 1):
        v = lows[b] if want_low else highs[b]
        if ex_px is None or (v < ex_px if want_low else v > ex_px):
            ex_px = v
            ex_bar = b
    return ex_px, ex_bar


def _pick_high(
    since_bar: int,
    want_highest: bool,
    min_px: float | None,
    bars: list[int],
    prices: list[float],
) -> tuple[float | None, int | None]:
    sp: float | None = None
    sb: int | None = None
    for b, p in zip(bars, prices, strict=True):
        if b <= since_bar:
            continue
        ok = not want_highest or min_px is None or p > min_px
        if not ok:
            continue
        if want_highest:
            if sp is None or p > sp:
                sp = p
                sb = b
        elif sb is None or b > sb:
            sp = p
            sb = b
    return sp, sb


def _pick_low(
    since_bar: int,
    want_lowest: bool,
    max_px: float | None,
    bars: list[int],
    prices: list[float],
) -> tuple[float | None, int | None]:
    sp: float | None = None
    sb: int | None = None
    for b, p in zip(bars, prices, strict=True):
        if b <= since_bar:
            continue
        ok = not want_lowest or max_px is None or p < max_px
        if not ok:
            continue
        if want_lowest:
            if sp is None or p < sp:
                sp = p
                sb = b
        elif sb is None or b > sb:
            sp = p
            sb = b
    return sp, sb


def _rescan_active_swings(
    leg: int,
    origin_bar: int,
    bos_high: float | None,
    bos_low: float | None,
    cur_hi_bar: int | None,
    cur_hi_px: float | None,
    cur_lo_bar: int | None,
    cur_lo_px: float | None,
    hi_bars: list[int],
    hi_prices: list[float],
    lo_bars: list[int],
    lo_prices: list[float],
) -> tuple[int | None, float | None, int | None, float | None]:
    hi_bar: int | None = None
    hi_px: float | None = None
    lo_bar: int | None = None
    lo_px: float | None = None
    can_p = leg == LEG_NONE or leg in BULL_LEGS
    can_m = leg == LEG_NONE or leg in BEAR_LEGS

    if can_p:
        tp, tb = _pick_high(
            origin_bar,
            leg == LEG_AFTER_BOS_PLUS,
            bos_high if leg == LEG_AFTER_BOS_PLUS else None,
            hi_bars,
            hi_prices,
        )
        if tp is not None:
            hi_bar, hi_px = tb, tp
        elif leg == LEG_AFTER_BOS_PLUS:
            hi_bar, hi_px = cur_hi_bar, cur_hi_px

    if can_m:
        tp, tb = _pick_low(
            origin_bar,
            leg == LEG_AFTER_BOS_MINUS,
            bos_low if leg == LEG_AFTER_BOS_MINUS else None,
            lo_bars,
            lo_prices,
        )
        if tp is not None:
            lo_bar, lo_px = tb, tp
        elif leg == LEG_AFTER_BOS_MINUS:
            lo_bar, lo_px = cur_lo_bar, cur_lo_px

    return hi_bar, hi_px, lo_bar, lo_px


def _zone_candle(
    event_type: str,
    highs: list[float],
    lows: list[float],
    x1: int,
    x2: int,
) -> tuple[int | None, float | None, bool | None]:
    if event_type in ("BOS+", "CHoCH+"):
        _, zone_bar = _range_extreme(highs, lows, x1, x2, True)
        if zone_bar is None:
            return None, None, None
        return zone_bar, lows[zone_bar], True
    if event_type in ("BOS-", "CHoCH-"):
        _, zone_bar = _range_extreme(highs, lows, x1, x2, False)
        if zone_bar is None:
            return None, None, None
        return zone_bar, highs[zone_bar], False
    return None, None, None


def _check_zone_violations(
    active_zones: list[_ActiveZone],
    events: list[StructureEvent],
    zone_events: list[ZoneEvent],
    bar_index: int,
    high: float,
    low: float,
) -> None:
    """Pine ``f_check_zone_violations`` (lines 108-117), run once per bar.

    A zone is examined only on bars strictly after its creating event and only
    against the current bar's ``low`` (demand) or ``high`` (supply).  A broken
    zone marks its event ``violated`` at this bar, appends a ``ZONE_VIOLATED``
    record and leaves ``active_zones``; it can never fire twice.
    """
    still_active: list[_ActiveZone] = []
    for zone in active_zones:
        if bar_index <= zone.event_bar:
            still_active.append(zone)
            continue
        broken = low < zone.zone_level if zone.zone_is_demand else high > zone.zone_level
        if not broken:
            still_active.append(zone)
            continue
        ev = events[zone.event_index]
        ev.violated = True
        ev.violated_at_bar = bar_index
        zone_events.append(
            ZoneEvent(
                bar=bar_index,
                type=ZONE_VIOLATED,
                event_index=zone.event_index,
                event_bar=zone.event_bar,
                event_type=ev.type,
                zone_bar=zone.zone_bar,
                zone_level=zone.zone_level,
                zone_is_demand=zone.zone_is_demand,
            )
        )
    active_zones[:] = still_active


def _register_zone(events: list[StructureEvent], active_zones: list[_ActiveZone]) -> None:
    """Pine ``f_add_zone``: start tracking the zone of the event just appended."""
    ev = events[-1]
    if ev.zone_bar is None or ev.zone_level is None or ev.zone_is_demand is None:
        return
    active_zones.append(
        _ActiveZone(
            event_index=len(events) - 1,
            event_bar=ev.bar,
            zone_bar=ev.zone_bar,
            zone_level=ev.zone_level,
            zone_is_demand=ev.zone_is_demand,
        )
    )


class BosChochEngine:
    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config or EngineConfig()

    def run(self, df: pd.DataFrame) -> SimulationResult:
        _validate_input(df)
        cfg = self.config
        eligible_offset = cfg.right_bars + cfg.min_bars

        highs = df["high"].astype(float).tolist()
        lows = df["low"].astype(float).tolist()
        closes = df["close"].astype(float).tolist()
        n = len(df)

        swing_high_bars: list[int] = []
        swing_high_prices: list[float] = []
        swing_low_bars: list[int] = []
        swing_low_prices: list[float] = []

        active_high_bar: int | None = None
        active_high_price: float | None = None
        active_low_bar: int | None = None
        active_low_price: float | None = None

        structure_leg = LEG_NONE
        leg_origin_bar = -1
        protect_level: float | None = None
        struct_floor_bar: int | None = None
        struct_ceil_bar: int | None = None
        last_bos_high: float | None = None
        last_bos_low: float | None = None

        events: list[StructureEvent] = []
        zone_events: list[ZoneEvent] = []
        active_zones: list[_ActiveZone] = []

        for bar_index in range(n):
            close = closes[bar_index]

            ph = pivot_high(highs, bar_index, cfg.left_bars, cfg.right_bars)
            pl = pivot_low(lows, bar_index, cfg.left_bars, cfg.right_bars)

            if ph is not None:
                pivot_bar = bar_index - cfg.right_bars
                _store(swing_high_bars, swing_high_prices, pivot_bar, ph, cfg.max_swings)

            if pl is not None:
                pivot_bar = bar_index - cfg.right_bars
                _store(swing_low_bars, swing_low_prices, pivot_bar, pl, cfg.max_swings)

            if ph is not None or pl is not None:
                active_high_bar, active_high_price, active_low_bar, active_low_price = _rescan_active_swings(
                    structure_leg,
                    leg_origin_bar,
                    last_bos_high,
                    last_bos_low,
                    active_high_bar,
                    active_high_price,
                    active_low_bar,
                    active_low_price,
                    swing_high_bars,
                    swing_high_prices,
                    swing_low_bars,
                    swing_low_prices,
                )

            # Zone violations are checked before any event on this bar (Pine line 239).
            _check_zone_violations(active_zones, events, zone_events, bar_index, highs[bar_index], lows[bar_index])

            # CHoCH- : در فاز صعودی، شکست کف (پایین‌ترین low بازه BOS+/CHoCH+)
            if (
                cfg.show_choch
                and structure_leg in BULL_LEGS
                and protect_level is not None
                and struct_floor_bar is not None
                and close < protect_level
            ):
                x1 = struct_floor_bar
                x2 = bar_index
                line_y = protect_level
                leg_before = structure_leg
                ceil_px, ceil_bar = _range_extreme(highs, lows, x1, x2, False)
                protect_level = ceil_px
                struct_ceil_bar = ceil_bar
                struct_floor_bar = None
                structure_leg = LEG_AFTER_CHOCH_MINUS
                leg_origin_bar = x2
                active_high_bar = active_high_price = active_low_bar = active_low_price = None
                active_high_bar, active_high_price, active_low_bar, active_low_price = _rescan_active_swings(
                    structure_leg,
                    leg_origin_bar,
                    last_bos_high,
                    last_bos_low,
                    active_high_bar,
                    active_high_price,
                    active_low_bar,
                    active_low_price,
                    swing_high_bars,
                    swing_high_prices,
                    swing_low_bars,
                    swing_low_prices,
                )
                zone_bar, zone_level, zone_is_demand = _zone_candle("CHoCH-", highs, lows, x1, x2)
                events.append(
                    StructureEvent(
                        bar=x2,
                        type="CHoCH-",
                        line_y=line_y,
                        x1=x1,
                        x2=x2,
                        leg_before=leg_before,
                        leg_after=structure_leg,
                        protect_level=protect_level,
                        zone_bar=zone_bar,
                        zone_level=zone_level,
                        zone_is_demand=zone_is_demand,
                    )
                )
                _register_zone(events, active_zones)

            # CHoCH+ : در فاز نزولی، شکست سقف (بالاترین high بازه BOS-/CHoCH-)
            if (
                cfg.show_choch
                and structure_leg in BEAR_LEGS
                and protect_level is not None
                and struct_ceil_bar is not None
                and close > protect_level
            ):
                x1 = struct_ceil_bar
                x2 = bar_index
                line_y = protect_level
                leg_before = structure_leg
                fl_px, fl_bar = _range_extreme(highs, lows, x1, x2, True)
                protect_level = fl_px
                struct_floor_bar = fl_bar
                struct_ceil_bar = None
                structure_leg = LEG_AFTER_CHOCH_PLUS
                leg_origin_bar = x2
                active_high_bar = active_high_price = active_low_bar = active_low_price = None
                active_high_bar, active_high_price, active_low_bar, active_low_price = _rescan_active_swings(
                    structure_leg,
                    leg_origin_bar,
                    last_bos_high,
                    last_bos_low,
                    active_high_bar,
                    active_high_price,
                    active_low_bar,
                    active_low_price,
                    swing_high_bars,
                    swing_high_prices,
                    swing_low_bars,
                    swing_low_prices,
                )
                zone_bar, zone_level, zone_is_demand = _zone_candle("CHoCH+", highs, lows, x1, x2)
                events.append(
                    StructureEvent(
                        bar=x2,
                        type="CHoCH+",
                        line_y=line_y,
                        x1=x1,
                        x2=x2,
                        leg_before=leg_before,
                        leg_after=structure_leg,
                        protect_level=protect_level,
                        zone_bar=zone_bar,
                        zone_level=zone_level,
                        zone_is_demand=zone_is_demand,
                    )
                )
                _register_zone(events, active_zones)

            can_plus_bos = structure_leg in (LEG_NONE, *BULL_LEGS)
            can_minus_bos = structure_leg in (LEG_NONE, *BEAR_LEGS)

            # BOS+ : خط افقی از bar قله تا کندل شکست؛ کف = min(low) همان بازه
            if cfg.show_bos and can_plus_bos and active_high_price is not None and active_high_bar is not None:
                if bar_index >= active_high_bar + eligible_offset and close > active_high_price:
                    x1 = active_high_bar
                    x2 = bar_index
                    line_y = active_high_price
                    leg_before = structure_leg
                    floor_px, floor_bar = _range_extreme(highs, lows, x1, x2, True)
                    protect_level = floor_px
                    struct_floor_bar = floor_bar
                    struct_ceil_bar = None
                    structure_leg = LEG_AFTER_BOS_PLUS
                    leg_origin_bar = x2
                    last_bos_high = active_high_price
                    saved_hi_bar = active_high_bar
                    active_high_bar = active_high_price = None
                    active_high_bar, active_high_price, active_low_bar, active_low_price = _rescan_active_swings(
                        structure_leg,
                        leg_origin_bar,
                        last_bos_high,
                        last_bos_low,
                        active_high_bar,
                        active_high_price,
                        active_low_bar,
                        active_low_price,
                        swing_high_bars,
                        swing_high_prices,
                        swing_low_bars,
                        swing_low_prices,
                    )
                    zone_bar, zone_level, zone_is_demand = _zone_candle("BOS+", highs, lows, x1, x2)
                    events.append(
                        StructureEvent(
                            bar=x2,
                            type="BOS+",
                            line_y=line_y,
                            x1=x1,
                            x2=x2,
                            leg_before=leg_before,
                            leg_after=structure_leg,
                            protect_level=protect_level,
                            active_high_bar=saved_hi_bar,
                            zone_bar=zone_bar,
                            zone_level=zone_level,
                            zone_is_demand=zone_is_demand,
                        )
                    )
                    _register_zone(events, active_zones)

            # BOS- : خط افقی از bar دره تا کندل شکست؛ سقف = max(high) همان بازه
            if cfg.show_bos and can_minus_bos and active_low_price is not None and active_low_bar is not None:
                if bar_index >= active_low_bar + eligible_offset and close < active_low_price:
                    x1 = active_low_bar
                    x2 = bar_index
                    line_y = active_low_price
                    leg_before = structure_leg
                    ceil_px, ceil_bar = _range_extreme(highs, lows, x1, x2, False)
                    protect_level = ceil_px
                    struct_ceil_bar = ceil_bar
                    struct_floor_bar = None
                    structure_leg = LEG_AFTER_BOS_MINUS
                    leg_origin_bar = x2
                    last_bos_low = active_low_price
                    saved_lo_bar = active_low_bar
                    active_low_bar = active_low_price = None
                    active_high_bar, active_high_price, active_low_bar, active_low_price = _rescan_active_swings(
                        structure_leg,
                        leg_origin_bar,
                        last_bos_high,
                        last_bos_low,
                        active_high_bar,
                        active_high_price,
                        active_low_bar,
                        active_low_price,
                        swing_high_bars,
                        swing_high_prices,
                        swing_low_bars,
                        swing_low_prices,
                    )
                    zone_bar, zone_level, zone_is_demand = _zone_candle("BOS-", highs, lows, x1, x2)
                    events.append(
                        StructureEvent(
                            bar=x2,
                            type="BOS-",
                            line_y=line_y,
                            x1=x1,
                            x2=x2,
                            leg_before=leg_before,
                            leg_after=structure_leg,
                            protect_level=protect_level,
                            active_low_bar=saved_lo_bar,
                            zone_bar=zone_bar,
                            zone_level=zone_level,
                            zone_is_demand=zone_is_demand,
                        )
                    )
                    _register_zone(events, active_zones)

        return SimulationResult(
            events=events,
            zone_events=zone_events,
            final_leg=structure_leg,
            final_protect_level=protect_level,
            df=df.copy(),
        )
