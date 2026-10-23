"""Synthetic fixtures for the E-44 tests: hourly bars with chosen daily quote volumes and mixed funding schedules.

Everything is seeded and pure. ``hourly_bars_with_daily_volume`` spreads a day's quote volume evenly over its
24 bars so that the sum of the 1h quote volumes equals the daily figure exactly (the E-42 screen's daily
kline), and ``daily_silver_frame`` writes the same figures as a silver ``klines/1d`` frame, so the harness's
rule and :func:`cts.data.universe_screen.causal_daily_top` can be compared on identical inputs.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import polars as pl

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import MarketData
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.silver import SILVER_KLINE_SCHEMA, write_silver_by_month
from tests.synthetic import q2

#: 2020-01-01T00:00:00Z: the fixture calendar starts where Vision's history does (inside the train split).
DAY0_MS = 1_577_836_800_000
SAT = Decimal("0.00000001")


def hourly_bars_with_daily_volume(
    symbol: str,
    first_day: int,
    daily_quote_volume: Sequence[Decimal | int | float],
    *,
    start_price: float = 100.0,
    vol: float = 0.01,
    seed: int = 1,
    day0_ms: int = DAY0_MS,
    hours_per_day: int = 24,
) -> list[Bar]:
    """24 hourly bars per day from ``first_day`` (days after ``day0_ms``), each day summing to its quote volume.

    Prices follow a seeded random walk; ``volume`` is derived from the quote volume and the close so that
    the bar stays consistent. A day with quote volume 0 is a zero-volume placeholder day.
    """
    rng = random.Random(seed)
    bars: list[Bar] = []
    price = start_price
    for di, qv in enumerate(daily_quote_volume):
        day_qv = Decimal(str(qv))
        per_bar = (day_qv / hours_per_day).quantize(SAT)
        remainder = day_qv - per_bar * hours_per_day  # the rounding residue goes to the first bar
        for h in range(hours_per_day):
            open_ms = day0_ms + (first_day + di) * MS_PER_DAY + h * MS_PER_HOUR
            o = price
            c = o * (2.718281828459045 ** (vol * rng.gauss(0.0, 1.0)))
            hi = max(o, c) * (1 + abs(rng.gauss(0.0, vol * 0.3)))
            lo = max(min(o, c) * (1 - abs(rng.gauss(0.0, vol * 0.3))), 0.01)
            oq, hq, lq, cq = q2(o), q2(hi), q2(lo), q2(c)
            hq, lq = max(hq, oq, cq), min(lq, oq, cq)
            quote = per_bar + (remainder if h == 0 else Decimal(0))
            volume = (quote / cq).quantize(SAT) if cq > 0 else Decimal(0)
            bars.append(
                Bar(
                    open_time_ms=open_ms,
                    close_time_ms=open_ms + MS_PER_HOUR - 1,
                    symbol=symbol,
                    open=oq,
                    high=hq,
                    low=lq,
                    close=cq,
                    volume=volume,
                    quote_volume=quote,
                    num_trades=0 if quote == 0 else 50,
                    quality_flag="zero_volume" if quote == 0 else "ok",
                )
            )
            price = c
    return bars


def daily_silver_frame(
    symbol: str, first_day: int, daily_quote_volume: Sequence[Decimal | int | float], *, day0_ms: int = DAY0_MS
) -> pl.DataFrame:
    """The same daily figures as a silver ``klines/1d`` frame (what the E-42 screen reads)."""
    n = len(daily_quote_volume)
    opens = [day0_ms + (first_day + i) * MS_PER_DAY for i in range(n)]
    return pl.DataFrame(
        {
            "open_time_ms": opens,
            "close_time_ms": [o + MS_PER_DAY - 1 for o in opens],
            "symbol": [symbol] * n,
            "market_type": ["futures_um"] * n,
            "dataset": ["klines"] * n,
            "interval": ["1d"] * n,
            "open": [Decimal("1")] * n,
            "high": [Decimal("1")] * n,
            "low": [Decimal("1")] * n,
            "close": [Decimal("1")] * n,
            "volume": [Decimal("1")] * n,
            "quote_volume": [Decimal(str(q)) for q in daily_quote_volume],
            "num_trades": [1] * n,
            "taker_buy_base_volume": [Decimal("0")] * n,
            "taker_buy_quote_volume": [Decimal("0")] * n,
            "quality_flag": ["ok"] * n,
            "quality_flags": [""] * n,
            "missing_bars_before": [0] * n,
            "source_file": ["synthetic"] * n,
            "ingested_utc": ["t"] * n,
        },
        schema=SILVER_KLINE_SCHEMA,
    )


def write_daily_silver(
    data_dir: Path, symbol: str, first_day: int, daily_quote_volume: Sequence[Decimal | int]
) -> None:
    write_silver_by_month(
        daily_silver_frame(symbol, first_day, daily_quote_volume),
        data_dir,
        symbol=symbol,
        dataset=Dataset.KLINES,
        interval="1d",
    )


def settlements(
    bars: Sequence[Bar],
    hours: int,
    rates: Sequence[Decimal] | Decimal,
    *,
    jitter_ms: int = 5,
    offset_hours: int = 0,
) -> tuple[tuple[int, Decimal], ...]:
    """A settlement every ``hours`` hours at the bar opens (``00:00``, ``08:00`` … or ``04:00`` … with an offset).

    ``rates`` is one rate for all, or a sequence cycled over the settlements (deterministic patterns).
    """
    out: list[tuple[int, Decimal]] = []
    i = 0
    for b in bars:
        if ((b.open_time_ms // MS_PER_HOUR) - offset_hours) % hours == 0:
            rate = rates if isinstance(rates, Decimal) else rates[i % len(rates)]
            out.append((b.open_time_ms + jitter_ms, rate))
            i += 1
    return tuple(out)


def market(
    bars: Sequence[Bar],
    funding: Sequence[tuple[int, Decimal]],
    *,
    declared_hours: int | None = None,
) -> MarketData:
    return MarketData(
        symbol=bars[0].symbol,
        interval="1h",
        bars=tuple(bars),
        mark_by_open={b.open_time_ms: b for b in bars},
        funding=tuple(funding),
        data_manifest_hash=f"synthetic-{bars[0].symbol}",
        source="synthetic",
        funding_interval_hours=() if declared_hours is None else (declared_hours,) * len(funding),
    )


#: The eight symbols of the carry fixture: (symbol, first day, daily quote volume, funding interval hours, rates).
#: Volumes rank the symbols; rates give a persistent cross-section (positive = longs pay) so that a carry rule
#: has something to rank; two names rotate sign so that legs change over time.
CARRY_SYMBOLS: tuple[tuple[str, int, int, int, tuple[str, ...]], ...] = (
    ("AAAUSDT", 0, 9_600_000, 8, ("0.0010",)),  # the most liquid, always strongly positive funding → short leg
    (
        "BBBUSDT",
        0,
        7_200_000,
        4,
        ("0.0003",),
    ),  # 4 h schedule: half the per-settlement rate, same daily carry as 0.0006/8h
    ("CCCUSDT", 0, 4_800_000, 8, ("-0.0008",)),  # strongly negative → long leg
    ("DDDUSDT", 0, 2_400_000, 4, ("-0.0002", "-0.0002", "0.0004")),  # mixed signs
    ("EEEUSDT", 0, 1_200_000, 8, ("0.0001", "-0.0001")),  # alternates: near-zero mean
    ("FFFUSDT", 0, 240_000, 8, ("0.0005",)),  # thin
    ("GGGUSDT", 40, 12_000_000, 4, ("-0.0006",)),  # lists late: eligible only after its 60th day
    ("HHHUSDT", 0, 3_600_000, 8, ("0.0007",)),  # ends early (its bars stop; see carry_set)
)


def carry_set(
    *,
    days: int = 110,
    start_day: int = 70,
    hhh_end_day: int = 95,
    seed: int = 3,
) -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    """Eight synthetic symbols over ``days`` days; the run window starts on ``start_day`` (the rest is warm-up).

    ``HHHUSDT`` stops on ``hhh_end_day`` (a delisting: the registry window ends 30 days later, so the loader
    rule "forced close at the last traded bar" applies). ``GGGUSDT`` lists on day 40.
    """
    datas: list[MarketData] = []
    bars_by: dict[str, list[Bar]] = {}
    listed: dict[str, tuple[int, int | None]] = {}
    for i, (symbol, first_day, qv, hours, rate_cycle) in enumerate(CARRY_SYMBOLS):
        last_day = hhh_end_day if symbol == "HHHUSDT" else days
        n_days = last_day - first_day
        if n_days <= 0:
            continue
        bars = hourly_bars_with_daily_volume(
            symbol, first_day, [qv] * n_days, start_price=10.0 * (i + 1), seed=seed + i
        )
        rates = tuple(Decimal(r) for r in rate_cycle)
        datas.append(market(bars, settlements(bars, hours, rates), declared_hours=hours))
        bars_by[symbol] = bars
        end = bars[-1].close_time_ms + 30 * MS_PER_DAY if symbol == "HHHUSDT" else None
        listed[symbol] = (bars[0].open_time_ms, end)
    start_ms = DAY0_MS + start_day * MS_PER_DAY
    end_ms = DAY0_MS + days * MS_PER_DAY - 1
    ds = MarketDataSet.from_market_data(
        datas, start_ms=start_ms, end_ms=end_ms, warmup_bars=start_day * 24, listed=listed
    )
    return ds, bars_by
