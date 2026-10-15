"""Bronze layer: Vision CSV → typed Parquet, verbatim (plan E-09, F.3).

Nothing is filtered, deduplicated or corrected here: every source row becomes
one bronze row with explicit types (``int64`` ms UTC for times, ``Decimal`` for
prices and amounts), a ``source_file`` and an ``ingested_utc``. Quality
judgements belong to :mod:`cts.data.silver`.

Column layouts verified against real files on 2026-10-15: klines and
mark-price klines share the 12-column kline layout (mark-price files carry
zero volume and ``count`` = number of mark samples); funding files have
``calc_time, funding_interval_hours, last_funding_rate``.

Decimal widths: prices ``DECIMAL(18, 8)`` as in plan F.3; amounts
``DECIMAL(28, 8)`` because hourly BTCUSDT quote volume already exceeds 10
integer digits (4.8e9 USDT on 2025-03-02) and would overflow 18/8 on busy
days (deviation from F.3 recorded in docs/DATA_NOTES.md).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

import polars as pl

from cts.data.binance_vision import EXCHANGE, MARKET_TYPE, CsvPayload, Dataset

KLINE_HEADER: Final[tuple[str, ...]] = (
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote_volume",
    "ignore",
)
FUNDING_HEADER: Final[tuple[str, ...]] = ("calc_time", "funding_interval_hours", "last_funding_rate")

PRICE: Final[pl.DataType] = pl.Decimal(18, 8)
AMOUNT: Final[pl.DataType] = pl.Decimal(28, 8)
RATE: Final[pl.DataType] = pl.Decimal(18, 8)

#: Above this a Vision timestamp cannot be milliseconds (10**14 ms is year 5138); it is microseconds.
MICROSECOND_THRESHOLD: Final[int] = 10**14

BRONZE_KLINE_SCHEMA: Final[pl.Schema] = pl.Schema(
    {
        "open_time_ms": pl.Int64(),
        "close_time_ms": pl.Int64(),
        "symbol": pl.String(),
        "exchange": pl.String(),
        "market_type": pl.String(),
        "dataset": pl.String(),
        "interval": pl.String(),
        "open": PRICE,
        "high": PRICE,
        "low": PRICE,
        "close": PRICE,
        "volume": AMOUNT,
        "quote_volume": AMOUNT,
        "num_trades": pl.Int64(),
        "taker_buy_base_volume": AMOUNT,
        "taker_buy_quote_volume": AMOUNT,
        "ignore": pl.String(),
        "source_file": pl.String(),
        "source_time_unit": pl.String(),
        "ingested_utc": pl.String(),
    }
)

BRONZE_FUNDING_SCHEMA: Final[pl.Schema] = pl.Schema(
    {
        "funding_time_ms": pl.Int64(),
        "symbol": pl.String(),
        "exchange": pl.String(),
        "market_type": pl.String(),
        "dataset": pl.String(),
        "funding_interval_hours": pl.Int32(),
        "funding_rate": RATE,
        "source_file": pl.String(),
        "source_time_unit": pl.String(),
        "ingested_utc": pl.String(),
    }
)


class BronzeError(ValueError):
    """The CSV does not have the layout this module knows."""


def _positional(payload: CsvPayload, expected: tuple[str, ...]) -> pl.DataFrame:
    frame = payload.frame
    if frame.width != len(expected):
        raise BronzeError(f"{payload.source_file}: expected {len(expected)} columns, found {frame.width}")
    if payload.header is not None and payload.header != expected:
        raise BronzeError(f"{payload.source_file}: unknown header {payload.header}; expected {expected}")
    return frame.rename(dict(zip(frame.columns, expected, strict=True)))


def _time_unit(series: pl.Series) -> str:
    if series.is_empty():
        return "ms"
    mx = series.cast(pl.Int64).max()
    return "us" if isinstance(mx, int) and mx > MICROSECOND_THRESHOLD else "ms"


def _to_ms(name: str, unit: str) -> pl.Expr:
    col = pl.col(name).str.strip_chars().cast(pl.Int64)
    return (col // 1_000 if unit == "us" else col).alias(name)


def _decimal(name: str, dtype: pl.DataType) -> pl.Expr:
    return pl.col(name).str.strip_chars().str.to_decimal(scale=8).cast(dtype).alias(name)


def klines_to_bronze(
    payload: CsvPayload, *, symbol: str, dataset: Dataset, interval: str, ingested_utc: str
) -> pl.DataFrame:
    """Type a kline / mark-price-kline CSV verbatim."""
    if dataset not in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
        raise BronzeError(f"{dataset} is not a kline dataset")
    raw = _positional(payload, KLINE_HEADER)
    if raw.is_empty():
        return pl.DataFrame(schema=BRONZE_KLINE_SCHEMA)
    unit = _time_unit(raw["open_time"])
    typed = raw.select(
        _to_ms("open_time", unit).alias("open_time_ms"),
        _to_ms("close_time", unit).alias("close_time_ms"),
        pl.lit(symbol).alias("symbol"),
        pl.lit(EXCHANGE).alias("exchange"),
        pl.lit(MARKET_TYPE).alias("market_type"),
        pl.lit(str(dataset)).alias("dataset"),
        pl.lit(interval).alias("interval"),
        _decimal("open", PRICE),
        _decimal("high", PRICE),
        _decimal("low", PRICE),
        _decimal("close", PRICE),
        _decimal("volume", AMOUNT),
        _decimal("quote_volume", AMOUNT),
        pl.col("count").str.strip_chars().cast(pl.Int64).alias("num_trades"),
        _decimal("taker_buy_volume", AMOUNT).alias("taker_buy_base_volume"),
        _decimal("taker_buy_quote_volume", AMOUNT).alias("taker_buy_quote_volume"),
        pl.col("ignore").alias("ignore"),
        pl.lit(payload.source_file).alias("source_file"),
        pl.lit(unit).alias("source_time_unit"),
        pl.lit(ingested_utc).alias("ingested_utc"),
    )
    return typed.select(list(BRONZE_KLINE_SCHEMA.names())).cast(BRONZE_KLINE_SCHEMA)


def funding_to_bronze(payload: CsvPayload, *, symbol: str, ingested_utc: str) -> pl.DataFrame:
    """Type a funding-rate CSV verbatim (``funding_interval_hours`` may be empty in old files → null)."""
    raw = _positional(payload, FUNDING_HEADER)
    if raw.is_empty():
        return pl.DataFrame(schema=BRONZE_FUNDING_SCHEMA)
    unit = _time_unit(raw["calc_time"])
    typed = raw.select(
        _to_ms("calc_time", unit).alias("funding_time_ms"),
        pl.lit(symbol).alias("symbol"),
        pl.lit(EXCHANGE).alias("exchange"),
        pl.lit(MARKET_TYPE).alias("market_type"),
        pl.lit(str(Dataset.FUNDING_RATE)).alias("dataset"),
        pl.when(pl.col("funding_interval_hours").str.strip_chars() == "")
        .then(None)
        .otherwise(pl.col("funding_interval_hours").str.strip_chars())
        .cast(pl.Int32)
        .alias("funding_interval_hours"),
        _decimal("last_funding_rate", RATE).alias("funding_rate"),
        pl.lit(payload.source_file).alias("source_file"),
        pl.lit(unit).alias("source_time_unit"),
        pl.lit(ingested_utc).alias("ingested_utc"),
    )
    return typed.select(list(BRONZE_FUNDING_SCHEMA.names())).cast(BRONZE_FUNDING_SCHEMA)


def payloads_to_bronze(
    payloads: Sequence[CsvPayload], *, symbol: str, dataset: Dataset, interval: str | None, ingested_utc: str
) -> pl.DataFrame:
    """Concatenate several files (e.g. the daily files of one month) in the order given."""
    if dataset == Dataset.FUNDING_RATE:
        frames = [funding_to_bronze(p, symbol=symbol, ingested_utc=ingested_utc) for p in payloads]
        return pl.concat(frames) if frames else pl.DataFrame(schema=BRONZE_FUNDING_SCHEMA)
    if interval is None:
        raise BronzeError("kline datasets need an interval")
    frames = [
        klines_to_bronze(p, symbol=symbol, dataset=dataset, interval=interval, ingested_utc=ingested_utc)
        for p in payloads
    ]
    return pl.concat(frames) if frames else pl.DataFrame(schema=BRONZE_KLINE_SCHEMA)


# --------------------------------------------------------------------------------------
# storage layout: data/bronze/binance/futures_um/<symbol>/<dataset>[/<interval>]/<YYYY-MM>/data.parquet
# --------------------------------------------------------------------------------------


def layer_dir(data_dir: str | Path, layer: str, symbol: str, dataset: Dataset, interval: str | None) -> Path:
    base = Path(data_dir) / layer / EXCHANGE / MARKET_TYPE / symbol / str(dataset)
    return base / interval if interval else base


def bronze_month_path(data_dir: str | Path, symbol: str, dataset: Dataset, interval: str | None, month: str) -> Path:
    return layer_dir(data_dir, "bronze", symbol, dataset, interval) / month / "data.parquet"


def write_parquet(frame: pl.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(path, compression="zstd")
    return path


__all__ = [
    "AMOUNT",
    "BRONZE_FUNDING_SCHEMA",
    "BRONZE_KLINE_SCHEMA",
    "FUNDING_HEADER",
    "KLINE_HEADER",
    "MICROSECOND_THRESHOLD",
    "PRICE",
    "RATE",
    "BronzeError",
    "bronze_month_path",
    "funding_to_bronze",
    "klines_to_bronze",
    "layer_dir",
    "payloads_to_bronze",
    "write_parquet",
]
