"""Deterministic bar streams for the Stage 3 tests (fixtures, random walks, trends).

Everything here is pure and seeded so that two test runs build byte-identical
inputs; the real-data tests live next to the modules they exercise and skip
when ``data/silver`` is absent.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

import pandas as pd

from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
START_MS = 1_704_067_200_000  # 2024-01-01T00:00:00Z
CENT = Decimal("0.01")
SAT = Decimal("0.00000001")


def q2(x: Decimal | float) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_EVEN)


def make_bar(
    i: int,
    o: Decimal | float,
    h: Decimal | float,
    lo: Decimal | float,
    c: Decimal | float,
    *,
    start_ms: int = START_MS,
    symbol: str = "BTCUSDT",
    volume: Decimal = Decimal("100"),
    quality_flag: str = "ok",
) -> Bar:
    """Bar ``i`` of an hourly stream starting at ``start_ms``; prices rounded to cents."""
    open_ms = start_ms + i * MS_PER_HOUR
    oq, hq, lq, cq = q2(o), q2(h), q2(lo), q2(c)
    hq = max(hq, oq, cq)
    lq = min(lq, oq, cq)
    return Bar(
        open_time_ms=open_ms,
        close_time_ms=open_ms + MS_PER_HOUR - 1,
        symbol=symbol,
        open=oq,
        high=hq,
        low=lq,
        close=cq,
        volume=volume,
        quote_volume=(volume * cq).quantize(SAT),
        num_trades=100,
        quality_flag=quality_flag,
    )


def fixture_frame(name: str) -> pd.DataFrame:
    return pd.read_csv(FIXTURES / f"{name}.csv")


def fixture_bars(name: str, *, start_ms: int = START_MS, symbol: str = "BTCUSDT") -> list[Bar]:
    """The engine fixtures as hourly ``Bar`` streams (volume synthetic: the engine never reads it)."""
    df = fixture_frame(name)
    return [
        make_bar(i, row.open, row.high, row.low, row.close, start_ms=start_ms, symbol=symbol)
        for i, row in enumerate(df.itertuples(index=False))
    ]


def random_walk_bars(
    n: int,
    *,
    seed: int = 7,
    start_price: float = 50_000.0,
    drift: float = 0.0,
    vol: float = 0.004,
    start_ms: int = START_MS,
    symbol: str = "BTCUSDT",
    volume: Decimal = Decimal("100"),
) -> list[Bar]:
    """Seeded geometric random walk with intrabar ranges; ``drift`` and ``vol`` are per bar (log units)."""
    rng = random.Random(seed)
    bars: list[Bar] = []
    price = start_price
    for i in range(n):
        o = price
        r = drift + vol * rng.gauss(0.0, 1.0)
        c = o * (2.718281828459045**r)
        wick_up = abs(rng.gauss(0.0, vol * 0.5)) * o
        wick_dn = abs(rng.gauss(0.0, vol * 0.5)) * o
        h = max(o, c) + wick_up
        lo = max(min(o, c) - wick_dn, 1.0)
        bars.append(make_bar(i, o, h, lo, c, start_ms=start_ms, symbol=symbol, volume=volume))
        price = c
    return bars


def trend_bars(
    n: int,
    *,
    step: float = 10.0,
    start_price: float = 1_000.0,
    start_ms: int = START_MS,
    symbol: str = "BTCUSDT",
    wobble: float = 2.0,
    seed: int = 3,
) -> list[Bar]:
    """A monotonic drift of ``step`` per bar with a small seeded wobble (positive step = uptrend)."""
    rng = random.Random(seed)
    bars: list[Bar] = []
    price = start_price
    for i in range(n):
        o = price
        c = o + step + rng.uniform(-wobble, wobble)
        h = max(o, c) + rng.uniform(0, wobble)
        lo = max(min(o, c) - rng.uniform(0, wobble), 1.0)
        bars.append(make_bar(i, o, h, lo, c, start_ms=start_ms, symbol=symbol))
        price = c
    return bars


def shuffle_after(bars: Sequence[Bar], t_index: int, *, seed: int = 11) -> list[Bar]:
    """Keep bars ``[0, t_index]`` and permute the *contents* of later bars onto the same timestamps."""
    head = list(bars[: t_index + 1])
    tail = list(bars[t_index + 1 :])
    rng = random.Random(seed)
    contents = tail[:]
    rng.shuffle(contents)
    out = head
    for slot, src in zip(tail, contents, strict=True):
        out.append(
            Bar(
                open_time_ms=slot.open_time_ms,
                close_time_ms=slot.close_time_ms,
                symbol=slot.symbol,
                open=src.open,
                high=src.high,
                low=src.low,
                close=src.close,
                volume=src.volume,
                quote_volume=src.quote_volume,
                num_trades=src.num_trades,
                quality_flag=src.quality_flag,
            )
        )
    return out
