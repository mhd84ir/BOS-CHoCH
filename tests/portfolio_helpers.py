"""Helpers for the multi-symbol harness tests (E-43): synthetic sets in memory and on a silver store."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

import polars as pl

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import MarketData
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.bronze import BRONZE_FUNDING_SCHEMA, BRONZE_KLINE_SCHEMA
from cts.data.silver import build_silver_funding, build_silver_klines, write_silver_by_month
from cts.data.symbol_registry import SymbolRegistry
from tests.synthetic import START_MS, make_bar, random_walk_bars

RATE = Decimal("0.0001")


def bars_to_bronze(bars: Sequence[Bar], *, dataset: Dataset = Dataset.KLINES, interval: str = "1h") -> pl.DataFrame:
    n = len(bars)
    return pl.DataFrame(
        {
            "open_time_ms": [b.open_time_ms for b in bars],
            "close_time_ms": [b.close_time_ms for b in bars],
            "symbol": [b.symbol for b in bars],
            "exchange": ["binance"] * n,
            "market_type": ["futures_um"] * n,
            "dataset": [str(dataset)] * n,
            "interval": [interval] * n,
            "open": [b.open for b in bars],
            "high": [b.high for b in bars],
            "low": [b.low for b in bars],
            "close": [b.close for b in bars],
            "volume": [b.volume for b in bars],
            "quote_volume": [b.quote_volume for b in bars],
            "num_trades": [b.num_trades for b in bars],
            "taker_buy_base_volume": [Decimal(0)] * n,
            "taker_buy_quote_volume": [Decimal(0)] * n,
            "ignore": ["0"] * n,
            "source_file": ["synthetic"] * n,
            "source_time_unit": ["ms"] * n,
            "ingested_utc": ["t"] * n,
        },
        schema=BRONZE_KLINE_SCHEMA,
    )


def write_bars(data_dir: Path, bars: Sequence[Bar], *, dataset: Dataset = Dataset.KLINES, interval: str = "1h") -> None:
    """Silver month files of ``bars`` (flags recomputed by the silver rules: gaps, zero volume, …)."""
    if not bars:
        return
    silver = build_silver_klines(
        bars_to_bronze(bars, dataset=dataset, interval=interval),
        interval=interval,
        flag_zero_volume=dataset == Dataset.KLINES,
    )
    write_silver_by_month(silver, data_dir, symbol=bars[0].symbol, dataset=dataset, interval=interval)


def write_funding(data_dir: Path, symbol: str, settlements: Sequence[tuple[int, Decimal]], interval_hours: int) -> None:
    if not settlements:
        return
    n = len(settlements)
    bronze = pl.DataFrame(
        {
            "funding_time_ms": [t for t, _ in settlements],
            "symbol": [symbol] * n,
            "exchange": ["binance"] * n,
            "market_type": ["futures_um"] * n,
            "dataset": ["fundingRate"] * n,
            "funding_interval_hours": [interval_hours] * n,
            "funding_rate": [r for _, r in settlements],
            "source_file": ["synthetic"] * n,
            "source_time_unit": ["ms"] * n,
            "ingested_utc": ["t"] * n,
        },
        schema=BRONZE_FUNDING_SCHEMA,
    )
    write_silver_by_month(
        build_silver_funding(bronze), data_dir, symbol=symbol, dataset=Dataset.FUNDING_RATE, interval=None
    )


def write_registry(path: Path, windows: Mapping[str, tuple[int, int | None]]) -> SymbolRegistry:
    lines = ["symbol,exchange,listed_from_ms,delisted_after_ms,contract_multiplier,rename_history,source"]
    for symbol, (listed, delisted) in sorted(windows.items()):
        lines.append(f"{symbol},binance_futures_um,{listed},{'' if delisted is None else delisted},1,,test")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return SymbolRegistry.load(path)


def settlements_every(
    bars: Sequence[Bar], hours: int, *, rate: Decimal = RATE, jitter_ms: int = 5
) -> tuple[tuple[int, Decimal], ...]:
    """A settlement ``jitter_ms`` after every ``hours``-th bar open, like the data (00:00, 08:00, 16:00 …)."""
    return tuple((b.open_time_ms + jitter_ms, rate) for b in bars if (b.open_time_ms // MS_PER_HOUR) % hours == 0)


def market_of(
    bars: Sequence[Bar],
    *,
    funding_hours: int = 8,
    rate: Decimal = RATE,
    mark: bool = True,
    funding: Sequence[tuple[int, Decimal]] | None = None,
) -> MarketData:
    return MarketData(
        symbol=bars[0].symbol,
        interval="1h",
        bars=tuple(bars),
        mark_by_open={b.open_time_ms: b for b in bars} if mark else {},
        funding=tuple(funding) if funding is not None else settlements_every(bars, funding_hours, rate=rate),
        data_manifest_hash=f"synthetic-{bars[0].symbol}",
        source="synthetic",
    )


def walk(
    symbol: str, n: int, *, seed: int, start_index: int = 0, start_price: float = 100.0, vol: float = 0.004
) -> list[Bar]:
    """``n`` hourly bars of ``symbol`` starting ``start_index`` hours after the common origin (deep volume)."""
    return random_walk_bars(
        n,
        seed=seed,
        start_price=start_price,
        vol=vol,
        start_ms=START_MS + start_index * MS_PER_HOUR,
        symbol=symbol,
        volume=Decimal("50000"),
    )


def placeholder_bars(symbol: str, after: Bar, n: int) -> list[Bar]:
    """``n`` frozen-price, zero-volume bars after ``after`` (what Vision publishes after a delisting)."""
    first = (after.open_time_ms - START_MS) // MS_PER_HOUR + 1
    price = after.close
    return [
        make_bar(first + i, price, price, price, price, symbol=symbol, volume=Decimal(0), quality_flag="zero_volume")
        for i in range(n)
    ]


def three_symbol_set(
    *,
    n: int = 240,
    start_index: int = 0,
    end_index: int | None = None,
    gap_at: tuple[int, int] | None = (100, 110),
    ccc_bars: int = 160,
) -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    """AAAUSDT: full span, 8 h funding; BBBUSDT: lists at bar 40, 4 h funding, a gap; CCCUSDT: delists at bar 160.

    Returns the set and the bar lists per symbol (the bars the set holds, placeholder tail of CCC excluded).
    """
    aaa = walk("AAAUSDT", n, seed=11, start_price=100.0)
    bbb_full = walk("BBBUSDT", n - 40, seed=12, start_index=40, start_price=20.0)
    bbb = [b for i, b in enumerate(bbb_full) if gap_at is None or not (gap_at[0] <= i + 40 < gap_at[1])]
    ccc = walk("CCCUSDT", min(ccc_bars, n), seed=13, start_price=5.0)
    end_ms = (aaa[-1] if end_index is None else aaa[end_index]).close_time_ms
    # BBB's funding runs through its kline gap, as the exchange's does through a data hole
    datas = [
        market_of(aaa, funding_hours=8),
        market_of(bbb, funding=settlements_every(bbb_full, 4)),
        market_of(ccc, funding_hours=8),
    ]
    listed = {
        "AAAUSDT": (aaa[0].open_time_ms, None),
        "BBBUSDT": (bbb[0].open_time_ms, None),
        "CCCUSDT": (ccc[0].open_time_ms, ccc[-1].close_time_ms + 30 * 24 * MS_PER_HOUR),
    }
    data_set = MarketDataSet.from_market_data(
        datas, start_ms=aaa[start_index].open_time_ms, end_ms=end_ms, warmup_bars=start_index, listed=listed
    )
    return data_set, {"AAAUSDT": aaa, "BBBUSDT": bbb, "CCCUSDT": ccc}
