"""Read silver Parquet into strictly ordered, unique :class:`~cts.core.types.Bar` streams (plan E-09, D.3, F.6).

The loader scans ``data/silver/.../<YYYY-MM>/data.parquet`` lazily with
predicate pushdown, drops nothing but the rows flagged ``duplicate`` (the
retained copy of each duplicated instant stays), and then **asserts** that the
result is strictly increasing in ``open_time_ms``; any violation is a
:class:`DataIntegrityError`, never a silent fix. Gaps stay gaps: no bar is
ever synthesised (plan F.4 item 5).

A window is ``[start_ms, end_ms]`` on the bar itself: a bar is returned only
when ``open_time_ms >= start_ms`` and ``close_time_ms <= end_ms``, so the
loader never returns a bar that closes after the caller's clock (plan F.6).

Every window is checked against the symbol registry first (plan E-09b): an
unknown symbol or a window reaching outside the symbol's listed window raises
instead of silently clipping.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import polars as pl

from cts.core.time import FundingSchedule
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.bronze import layer_dir
from cts.data.symbol_registry import SymbolRegistry


class DataIntegrityError(RuntimeError):
    """The silver data violates ordering or uniqueness, or does not exist."""


class SilverStore:
    """Access to the silver layer under ``data_dir``, gated by the symbol registry."""

    def __init__(self, data_dir: str | Path, registry: SymbolRegistry | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.registry = registry if registry is not None else SymbolRegistry.load()

    # ---- layout -----------------------------------------------------------------------

    def dataset_dir(self, symbol: str, dataset: Dataset, interval: str | None) -> Path:
        return layer_dir(self.data_dir, "silver", symbol, dataset, interval)

    def months(self, symbol: str, dataset: Dataset, interval: str | None) -> list[str]:
        base = self.dataset_dir(symbol, dataset, interval)
        if not base.is_dir():
            return []
        return sorted(p.name for p in base.iterdir() if (p / "data.parquet").is_file())

    def month_paths(self, symbol: str, dataset: Dataset, interval: str | None) -> list[Path]:
        base = self.dataset_dir(symbol, dataset, interval)
        return [base / m / "data.parquet" for m in self.months(symbol, dataset, interval)]

    def scan(self, symbol: str, dataset: Dataset, interval: str | None) -> pl.LazyFrame:
        paths = self.month_paths(symbol, dataset, interval)
        if not paths:
            raise DataIntegrityError(f"no silver data for {symbol} {dataset} {interval or ''} under {self.data_dir}")
        return pl.scan_parquet([str(p) for p in paths])

    # ---- klines -----------------------------------------------------------------------

    def klines(
        self,
        symbol: str,
        interval: str,
        start_ms: int,
        end_ms: int,
        *,
        dataset: Dataset = Dataset.KLINES,
        include_duplicates: bool = False,
    ) -> pl.DataFrame:
        """Silver rows of bars lying inside ``[start_ms, end_ms]``, strictly ordered and unique."""
        if end_ms < start_ms:
            raise ValueError("end_ms must be >= start_ms")
        self.registry.require_listed_window(symbol, start_ms, end_ms)
        lf = self.scan(symbol, dataset, interval).filter(
            (pl.col("open_time_ms") >= start_ms) & (pl.col("close_time_ms") <= end_ms)
        )
        if not include_duplicates:
            lf = lf.filter(~pl.col("quality_flags").str.contains("duplicate"))
        df = lf.sort("open_time_ms").collect()
        if not include_duplicates:
            _assert_strictly_increasing(df, "open_time_ms", f"{symbol} {dataset} {interval}")
        return df

    def iter_bars(
        self, symbol: str, interval: str, start_ms: int, end_ms: int, *, dataset: Dataset = Dataset.KLINES
    ) -> Iterator[Bar]:
        df = self.klines(symbol, interval, start_ms, end_ms, dataset=dataset)
        yield from frame_to_bars(df)

    def bars(
        self, symbol: str, interval: str, start_ms: int, end_ms: int, *, dataset: Dataset = Dataset.KLINES
    ) -> list[Bar]:
        return list(self.iter_bars(symbol, interval, start_ms, end_ms, dataset=dataset))

    # ---- funding ----------------------------------------------------------------------

    def funding(self, symbol: str, start_ms: int, end_ms: int, *, include_duplicates: bool = False) -> pl.DataFrame:
        if end_ms < start_ms:
            raise ValueError("end_ms must be >= start_ms")
        self.registry.require_listed_window(symbol, start_ms, end_ms)
        lf = self.scan(symbol, Dataset.FUNDING_RATE, None).filter(
            (pl.col("funding_time_ms") >= start_ms) & (pl.col("funding_time_ms") <= end_ms)
        )
        if not include_duplicates:
            lf = lf.filter(~pl.col("quality_flags").str.contains("duplicate"))
        df = lf.sort("funding_time_ms").collect()
        if not include_duplicates:
            _assert_strictly_increasing(df, "funding_time_ms", f"{symbol} fundingRate")
        return df

    def funding_schedule(self, symbol: str, start_ms: int, end_ms: int) -> FundingSchedule:
        """Settlement instants **as observed** (with their ms jitter), read from the data."""
        df = self.funding(symbol, start_ms, end_ms)
        return FundingSchedule(tuple(int(t) for t in df["funding_time_ms"].to_list()))


def _assert_strictly_increasing(df: pl.DataFrame, col: str, what: str) -> None:
    if df.height < 2:
        return
    diffs = df[col].diff().slice(1)
    bad = int((diffs <= 0).sum())
    if bad:
        first_bad = df.filter(pl.col(col).diff() <= 0).row(0, named=True)[col]
        raise DataIntegrityError(f"{what}: {bad} rows break strict ordering/uniqueness on {col} (first at {first_bad})")


def frame_to_bars(df: pl.DataFrame) -> Iterator[Bar]:
    """Row-wise conversion; polars Decimal cells arrive as :class:`decimal.Decimal`."""
    for row in df.iter_rows(named=True):
        yield Bar(
            open_time_ms=int(row["open_time_ms"]),
            close_time_ms=int(row["close_time_ms"]),
            symbol=str(row["symbol"]),
            open=_dec(row["open"]),
            high=_dec(row["high"]),
            low=_dec(row["low"]),
            close=_dec(row["close"]),
            volume=_dec(row["volume"]),
            quote_volume=_dec(row["quote_volume"]),
            num_trades=int(row["num_trades"]),
            quality_flag=str(row["quality_flag"]),
        )


def _dec(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        raise DataIntegrityError("null price/amount in silver row")
    return Decimal(str(value))


__all__ = ["DataIntegrityError", "SilverStore", "frame_to_bars"]
