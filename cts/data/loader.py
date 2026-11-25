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
instead of silently clipping. Then the split lock (plan E-10): a window that
intersects the test split raises :class:`~cts.backtest.splits.LockedTestSplitError`
unless the store was built with ``unlock_test=True`` and ``docs/HYPOTHESIS.md``
exists (Stage 5 adds the pre-registration hash check, ``require_hypothesis_hash``).
Since E-62 the unlock also asks the parser whether the governing document is a
pre-registration it accepts, and refuses a record of another family than the
document's; the parser is imported here for that alone (it hands its check to
``cts.backtest.splits`` when imported, and without it every unlock is refused).
Since E-72 a window that ends after the test split's end is refused last, under any settings
(:func:`~cts.backtest.splits.require_before_forward`, a
:class:`~cts.backtest.splits.ForwardDataError`): a bar after it belongs to no split.
Since E-75 the loader admits one such window: a read made inside a harness's run from this store for a trial whose
frozen document declares a forward window that admits it (:func:`~cts.backtest.splits.declare_forward_trial`); the
store's settings never do, and every other read is refused as before.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import polars as pl

from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_PREREGISTRATION_PATH,
    Splits,
    check_test_unlock,
    declared_forward_trial,
    opening_marker_deferred,
    reaches_forward,
    require_before_forward,
)
from cts.core.time import FundingSchedule
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.bronze import layer_dir
from cts.data.symbol_registry import SymbolRegistry
from cts.validation import hypothesis_doc as _parser  # noqa: F401  (E-62: installs the parser's check, see above)


class DataIntegrityError(RuntimeError):
    """The silver data violates ordering or uniqueness, or does not exist."""


class SilverStore:
    """Access to the silver layer under ``data_dir``, gated by the symbol registry and the split lock."""

    def __init__(
        self,
        data_dir: str | Path,
        registry: SymbolRegistry | None = None,
        splits: Splits | None = None,
        *,
        unlock_test: bool = False,
        hypothesis_path: str | Path = DEFAULT_HYPOTHESIS_PATH,
        require_hypothesis_hash: bool = False,
        preregistration_path: str | Path = DEFAULT_PREREGISTRATION_PATH,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.registry = registry if registry is not None else SymbolRegistry.load()
        self.splits = splits if splits is not None else Splits.load()
        self.unlock_test = unlock_test
        self.hypothesis_path = Path(hypothesis_path)
        self.require_hypothesis_hash = require_hypothesis_hash
        self.preregistration_path = Path(preregistration_path)

    def _guard(self, symbol: str, start_ms: int, end_ms: int) -> None:
        """Registry window, then the test-split lock; both before any data is touched."""
        if end_ms < start_ms:
            raise ValueError("end_ms must be >= start_ms")
        self.registry.require_listed_window(symbol, start_ms, end_ms)
        self.require_unlocked(start_ms, end_ms)

    def require_unlocked(self, start_ms: int, end_ms: int) -> None:
        """The test-split lock alone: raise unless ``[start_ms, end_ms]`` may be read under this store's settings.

        The symbol-set loader (E-43) checks the whole run window here before it hashes or reads any file,
        so that a set whose every symbol is clipped away from the split is still refused like a single symbol.
        Inside a harness run from this store (an opening declared with ``defer_marker=True``) the single-opening
        marker is left to the harness, which writes it once the trial is registered (E-38); any other read writes
        it at the first passing unlock, as always.

        Since E-72 a window that ends after the test split's end is refused after the lock's own checks, whatever
        this store's settings (:func:`~cts.backtest.splits.require_before_forward`). Such a window that also
        touches the test split runs every check of the unlock first, so each refusal reads as it did, but writes no
        marker: the read it would open is refused.

        Since E-75 a read made inside a harness's run from this store names the run's trial
        (:func:`~cts.backtest.splits.declared_forward_trial`), and is admitted past the test split's end when that
        trial's document declares a forward window that admits the trial and the read; a read outside one names none.
        """
        forward = reaches_forward(end_ms)
        if self.splits.touches_test(start_ms, end_ms):
            check_test_unlock(
                self.unlock_test,
                self.hypothesis_path,
                require_hash=self.require_hypothesis_hash,
                record_path=self.preregistration_path,
                write_marker=not opening_marker_deferred() and not forward,
            )
        if forward:
            require_before_forward(start_ms, end_ms, trial=declared_forward_trial())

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
        self._guard(symbol, start_ms, end_ms)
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

    def split_bars(self, symbol: str, interval: str, split: str, *, dataset: Dataset = Dataset.KLINES) -> list[Bar]:
        """Bars of a named split (``train`` / ``validation`` / ``test``); the test split goes through the lock."""
        s = self.splits.get(split)
        return self.bars(symbol, interval, s.start_ms, s.end_ms, dataset=dataset)

    # ---- funding ----------------------------------------------------------------------

    def funding(self, symbol: str, start_ms: int, end_ms: int, *, include_duplicates: bool = False) -> pl.DataFrame:
        self._guard(symbol, start_ms, end_ms)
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
