"""Synthetic fixtures for the E-51 tests: hourly bars with chosen daily closes (the inputs of the H4 signal).

``bars_with_daily_closes`` gives every day 24 hourly bars whose **last bar closes exactly at the day's chosen
close** (the other bars walk linearly from the previous day's close), a ``None`` day has no bars at all (a gap),
and the day's 1h quote volumes sum to a chosen daily figure, so the same bars rank the universe.
``momentum_closes`` is a small cross-section with known trailing returns around decision days 70 and 71.
Everything is pure and deterministic.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import Bar
from tests.carry_fixtures import DAY0_MS, SAT
from tests.synthetic import CENT, q2

DAYS = 72  # the fixture calendar: days 0 … 71; the unit tests decide on days 70 and 71


def bars_with_daily_closes(
    symbol: str,
    first_day: int,
    closes: Sequence[Decimal | int | float | None],
    *,
    quote_volume: Decimal | int = 1_000_000,
    day0_ms: int = DAY0_MS,
) -> list[Bar]:
    """24 hourly bars per day from ``first_day`` (days after ``day0_ms``); the day's last bar closes at its close.

    A ``None`` entry is a day without bars (a gap in the data); the next day's bars start from the last observed
    close. Prices are quantised to cents, the quote volume is spread evenly over the 24 bars (the residue to the
    first), so the day's volume sums exactly to ``quote_volume``.
    """
    bars: list[Bar] = []
    prev: Decimal | None = None
    day_qv = Decimal(str(quote_volume))
    per_bar = (day_qv / 24).quantize(SAT)
    remainder = day_qv - per_bar * 24
    for di, raw in enumerate(closes):
        if raw is None:
            continue
        close = q2(raw)
        start = close if prev is None else prev
        for h in range(24):
            o = start + ((close - start) * h / 24).quantize(CENT)
            c = close if h == 23 else start + ((close - start) * (h + 1) / 24).quantize(CENT)
            open_ms = day0_ms + (first_day + di) * MS_PER_DAY + h * MS_PER_HOUR
            quote = per_bar + (remainder if h == 0 else Decimal(0))
            bars.append(
                Bar(
                    open_time_ms=open_ms,
                    close_time_ms=open_ms + MS_PER_HOUR - 1,
                    symbol=symbol,
                    open=o,
                    high=max(o, c),
                    low=min(o, c),
                    close=c,
                    volume=(quote / c).quantize(SAT) if c > 0 else Decimal(0),
                    quote_volume=quote,
                    num_trades=50,
                    quality_flag="ok",
                )
            )
        prev = close
    return bars


def _geometric(start: Decimal, ratio: Decimal, n: int) -> list[Decimal]:
    out: list[Decimal] = []
    price = start
    for _ in range(n):
        out.append(q2(price))
        price = price * ratio
    return out


#: Daily quote volume per symbol: the ranking of the universe (``top_n`` 6 of these 7 drops ``THINUSDT``).
MOMENTUM_VOLUMES: Mapping[str, int] = {
    "UPUSDT": 600_000_000,
    "MIDUSDT": 500_000_000,
    "FLATUSDT": 400_000_000,
    "DNUSDT": 300_000_000,
    "DN2USDT": 200_000_000,
    "GAPUSDT": 100_000_000,
    "THINUSDT": 1_000_000,
}


def momentum_closes() -> dict[str, list[Decimal | None]]:
    """Daily closes of the seven symbols over days 0 … 71 (``DAYS``), designed around two decision days.

    Decision day 70 reads ``C(68) / C(47)`` (the "21-1" window): ``UPUSDT`` +1 %/day is the highest return,
    ``MIDUSDT`` +0.2 %/day the second, ``FLATUSDT`` exactly zero, ``DN2USDT`` −0.5 %/day and ``DNUSDT`` −1 %/day
    the two lowest, ``GAPUSDT`` has no bar on day 68 (no signal). Decision day 71 reads ``C(69) / C(48)``:
    ``MIDUSDT`` jumped 50 % on day 69 and ranks first, ``FLATUSDT`` ticked up to 50.50 on day 69 (a small
    positive signal), ``GAPUSDT`` has both closes again. ``THINUSDT`` is flat and too thin for the universe.
    """
    up = _geometric(Decimal(100), Decimal("1.01"), DAYS)
    mid = _geometric(Decimal(100), Decimal("1.002"), 69)
    mid.append(q2(mid[-1] * Decimal("1.5")))
    mid += [mid[-1]] * (DAYS - len(mid))
    flat: list[Decimal] = [Decimal("50.00")] * 69 + [Decimal("50.50")] * (DAYS - 69)
    dn = _geometric(Decimal(100), Decimal("0.99"), DAYS)
    dn2 = _geometric(Decimal(100), Decimal("0.995"), DAYS)
    gap: list[Decimal | None] = list(_geometric(Decimal(80), Decimal("1.005"), DAYS))
    gap[68] = None
    thin: list[Decimal | None] = [Decimal("10.00")] * DAYS
    return {
        "UPUSDT": list(up),
        "MIDUSDT": list(mid),
        "FLATUSDT": list(flat),
        "DNUSDT": list(dn),
        "DN2USDT": list(dn2),
        "GAPUSDT": gap,
        "THINUSDT": thin,
    }


def momentum_bars() -> dict[str, list[Bar]]:
    """The seven symbols' hourly bars from day 0 (``GAPUSDT`` without day 68)."""
    return {
        symbol: bars_with_daily_closes(symbol, 0, closes, quote_volume=MOMENTUM_VOLUMES[symbol])
        for symbol, closes in momentum_closes().items()
    }


def day_close_ms(day: int, hour: int = 0, *, day0_ms: int = DAY0_MS) -> int:
    """The close instant of the ``hour``:00–``hour``+1:00 bar of ``day`` (hour 0: the H3/H4 decision close)."""
    return day0_ms + day * MS_PER_DAY + (hour + 1) * MS_PER_HOUR - 1


__all__ = [
    "DAYS",
    "MOMENTUM_VOLUMES",
    "bars_with_daily_closes",
    "day_close_ms",
    "momentum_bars",
    "momentum_closes",
]
