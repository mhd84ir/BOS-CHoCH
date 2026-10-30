"""Compact storage of one symbol's bar stream (task E-49).

The harnesses held every bar of a run as a :class:`~cts.core.types.Bar` object — six :class:`~decimal.Decimal`
fields, two timestamps, two strings — for the whole window of every symbol, about 1.85 KB per symbol-bar with the
mark bar and the funding (measured, ``docs/HYPOTHESIS_H3_calibration/e49_memory.txt``), which is 11.5 GB for the 237
symbols of the H3 decision window and does not fit an 8 GB machine. :class:`BarColumns` keeps the same stream as
columns — ``int64`` coefficients for the Decimals (the silver layer stores ``Decimal(precision, scale=8)``, so one
exponent per column), ``int64`` open times, ``int32`` trade counts and one byte per quality flag — and builds the
:class:`Bar` **on access**, never retaining it: about 60 bytes per bar.

**Exactness.** A Decimal is rebuilt as ``Decimal(coefficient).scaleb(exponent)``: the coefficient and the exponent
are those of the stored value, so the result is the same number *with the same exponent* (``Decimal("7189.43000000")``,
not ``Decimal("7189.43")``), which matters because ``format(value, "f")`` — the text of every result file — and the
exponent of every Decimal product depend on it. :func:`BarColumns.from_frame` reads the coefficients from the Parquet
column itself (``Series.to_physical()``), the very integers Polars turns into the Decimals that
:func:`cts.data.loader.frame_to_bars` wrapped, and ``tests/test_bar_columns.py`` pins the round trip field by field
(``Decimal.as_tuple()`` equality) against ``frame_to_bars`` on fixtures and on real data.

**Two backings.** A stream built from existing :class:`Bar` objects (:meth:`BarColumns.from_bars`: the in-memory
fixtures of the tests, ``MarketData(bars=(...))``) keeps those objects — identity included — behind the same
interface, with only the time arrays added, so nothing that worked on a tuple of bars changes; a stream read from
the silver store (:meth:`BarColumns.from_frame`) is columnar. Both are :class:`collections.abc.Sequence` of
:class:`Bar`: ``len``, indexing, slicing (a slice is a view of the same kind), iteration and equality with any
sequence of bars.

**Validation.** The ``Bar`` constructor validates every bar it builds; a columnar stream validates the whole frame
once at load (vectorised on the coefficients: the OHLC consistency of :meth:`Bar.is_sane`, the flag literal, the
time order) and raises the ``Bar`` constructor's own error for the first offending row, so a bad silver file fails
at load exactly as it did when every bar was built there.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Final, overload

import numpy as np
import numpy.typing as npt
import polars as pl

from cts.core.types import QUALITY_FLAGS, Bar

DECIMAL_COLUMNS: Final[tuple[str, ...]] = ("open", "high", "low", "close", "volume", "quote_volume")
_INT64_MIN: Final[int] = -(2**63)
_INT64_MAX: Final[int] = 2**63 - 1


class ColumnError(ValueError):
    """A frame or bar sequence cannot be stored as columns (mixed symbols, disorder, unknown flag, overflow)."""


# --------------------------------------------------------------------------------------
# one Decimal column
# --------------------------------------------------------------------------------------


class DecimalColumn:
    """Decimals as ``int64`` coefficients with one exponent for the column: ``value[i] = coeff[i] × 10**exponent``.

    A column whose coefficients do not all fit ``int64`` (a ``Decimal(28, 8)`` volume of a token quoted in millionths
    can exceed 9.2 × 10¹⁰ units an hour) keeps the Polars Decimals themselves (``objects``); the interface is the same.
    """

    __slots__ = ("coeff", "exponent", "objects")

    def __init__(
        self, coeff: npt.NDArray[np.int64] | None, exponent: int, objects: tuple[Decimal, ...] | None = None
    ) -> None:
        if (coeff is None) == (objects is None):
            raise ColumnError("a Decimal column holds either int64 coefficients or Decimal objects")
        if coeff is not None and (coeff.dtype != np.int64 or coeff.ndim != 1):
            raise ColumnError("a Decimal column needs a one-dimensional int64 coefficient array")
        self.coeff = coeff
        self.exponent = int(exponent)
        self.objects = objects

    @classmethod
    def from_series(cls, series: pl.Series) -> DecimalColumn:
        """The coefficients of a Polars ``Decimal`` series (its physical integers) with ``-scale`` as the exponent."""
        dtype = series.dtype
        if not isinstance(dtype, pl.Decimal):
            raise ColumnError(f"{series.name}: expected a Decimal column, got {dtype}")
        if series.null_count():
            raise ColumnError(f"{series.name}: null price/amount in silver row")
        scale = dtype.scale
        if scale is None:
            raise ColumnError(f"{series.name}: a Decimal column needs a fixed scale")
        physical = series.to_physical()
        lo, hi = physical.min(), physical.max()
        if lo is not None and hi is not None and (int(str(lo)) < _INT64_MIN or int(str(hi)) > _INT64_MAX):
            return cls(None, -int(scale), tuple(series.to_list()))
        coeff = physical.cast(pl.Int64).to_numpy().astype(np.int64, copy=False)
        return cls(np.ascontiguousarray(coeff), -int(scale))

    def __len__(self) -> int:
        if self.coeff is None:
            assert self.objects is not None
            return len(self.objects)
        return int(self.coeff.shape[0])

    def __getitem__(self, index: int) -> Decimal:
        if self.coeff is None:
            assert self.objects is not None
            return self.objects[index]
        return Decimal(self.coeff.item(index)).scaleb(self.exponent)

    def slice(self, start: int, stop: int) -> DecimalColumn:
        if self.coeff is None:
            assert self.objects is not None
            return DecimalColumn(None, self.exponent, self.objects[start:stop])
        return DecimalColumn(self.coeff[start:stop], self.exponent)

    def positive(self) -> npt.NDArray[np.bool_]:
        """``value > 0`` per row (the sign of a finite Decimal is the sign of its coefficient)."""
        if self.coeff is None:
            assert self.objects is not None
            return np.fromiter((v > 0 for v in self.objects), dtype=np.bool_, count=len(self.objects))
        return self.coeff > 0

    def non_negative(self) -> npt.NDArray[np.bool_]:
        """``value >= 0`` per row."""
        if self.coeff is None:
            assert self.objects is not None
            return np.fromiter((v >= 0 for v in self.objects), dtype=np.bool_, count=len(self.objects))
        return self.coeff >= 0

    def nbytes(self) -> int:
        if self.coeff is None:
            assert self.objects is not None
            return 128 * len(self.objects)  # a Decimal object and its tuple slot, roughly
        return int(self.coeff.nbytes)


# --------------------------------------------------------------------------------------
# the bar stream
# --------------------------------------------------------------------------------------


class BarColumns(Sequence[Bar]):
    """One symbol's bars, strictly increasing in ``open_time_ms``, as columns or as the given ``Bar`` objects."""

    __slots__ = (
        "_bars",
        "_close_offset",
        "_close_time_ms",
        "_decimals",
        "_flag_codes",
        "_flags",
        "_num_trades",
        "open_time_ms",
        "symbol",
    )

    def __init__(
        self,
        symbol: str,
        open_time_ms: npt.NDArray[np.int64],
        *,
        close_time_ms: npt.NDArray[np.int64] | None = None,
        close_offset: int | None = None,
        decimals: Mapping[str, DecimalColumn] | None = None,
        num_trades: npt.NDArray[np.int32] | None = None,
        flag_codes: npt.NDArray[np.uint8] | None = None,
        flags: tuple[str, ...] = (),
        bars: tuple[Bar, ...] | None = None,
    ) -> None:
        """Either ``bars`` (object backing) or the columns; the time arrays are always present. Use the factories."""
        if open_time_ms.dtype != np.int64 or open_time_ms.ndim != 1:
            raise ColumnError("open_time_ms must be a one-dimensional int64 array")
        n = int(open_time_ms.shape[0])
        if n > 1 and not bool(np.all(np.diff(open_time_ms) > 0)):
            raise ColumnError(f"{symbol}: bars must be strictly increasing in open_time_ms")
        if (close_time_ms is None) == (close_offset is None):
            raise ColumnError("give either close_time_ms or close_offset")
        if close_time_ms is not None and (close_time_ms.dtype != np.int64 or close_time_ms.shape != (n,)):
            raise ColumnError("close_time_ms must be an int64 array of the stream's length")
        self.symbol = symbol
        self.open_time_ms = open_time_ms
        self._close_time_ms = close_time_ms
        self._close_offset = close_offset
        self._bars = bars
        if bars is None:
            if decimals is None or num_trades is None or flag_codes is None:
                raise ColumnError("a columnar stream needs its Decimal columns, trade counts and flag codes")
            if set(decimals) != set(DECIMAL_COLUMNS) or any(len(c) != n for c in decimals.values()):
                raise ColumnError("a columnar stream needs the six Decimal columns of the stream's length")
            if num_trades.shape != (n,) or flag_codes.shape != (n,):
                raise ColumnError("num_trades and flag_codes must have the stream's length")
            if not flags or (n and int(flag_codes.max()) >= len(flags)):
                raise ColumnError("every flag code needs a flag")
        elif len(bars) != n:
            raise ColumnError("bars and open_time_ms must have the same length")
        self._decimals = dict(decimals) if decimals is not None else {}
        self._num_trades = num_trades
        self._flag_codes = flag_codes
        self._flags = flags

    # ---- factories ----------------------------------------------------------------------

    @classmethod
    def from_bars(cls, bars: Iterable[Bar]) -> BarColumns:
        """Wrap existing bars (kept as they are, identity included); one symbol, strictly increasing open times."""
        if isinstance(bars, BarColumns):
            return bars
        seq = tuple(bars)
        if not seq:
            raise ColumnError("no bars")
        symbol = seq[0].symbol
        for b in seq:
            if b.symbol != symbol:
                raise ColumnError(f"mixed symbols in one stream: {symbol} and {b.symbol}")
        opens = np.fromiter((b.open_time_ms for b in seq), dtype=np.int64, count=len(seq))
        closes = np.fromiter((b.close_time_ms for b in seq), dtype=np.int64, count=len(seq))
        return cls(symbol, opens, close_time_ms=closes, bars=seq)

    @classmethod
    def from_frame(cls, df: pl.DataFrame, symbol: str | None = None) -> BarColumns:
        """The columns of a silver kline frame (``SilverStore.klines``), validated once as ``Bar`` validates each row.

        Builds exactly the bars :func:`cts.data.loader.frame_to_bars` would: the Decimal coefficients are the Parquet
        column's physical integers, the exponent its scale; ``close_time_ms`` is stored only where it is not
        ``open_time_ms + interval − 1`` for every row.
        """
        n = df.height
        if n == 0:
            raise ColumnError("no bars")
        symbols = df["symbol"].unique().to_list()
        if len(symbols) != 1 or not isinstance(symbols[0], str) or not symbols[0]:
            raise ColumnError(f"a bar stream needs exactly one non-empty symbol, got {symbols}")
        if symbol is not None and symbols[0] != symbol:
            raise ColumnError(f"frame of {symbols[0]} loaded as {symbol}")
        name = str(symbols[0])
        if df["open_time_ms"].null_count() or df["close_time_ms"].null_count() or df["num_trades"].null_count():
            raise ColumnError(f"{name}: null time or trade count in silver row")
        opens = np.ascontiguousarray(df["open_time_ms"].cast(pl.Int64).to_numpy().astype(np.int64, copy=False))
        closes = np.ascontiguousarray(df["close_time_ms"].cast(pl.Int64).to_numpy().astype(np.int64, copy=False))
        if n > 1 and not bool(np.all(np.diff(opens) > 0)):
            raise ColumnError(f"{name}: bars must be strictly increasing in open_time_ms")
        if not bool(np.all(closes > opens)):
            bad = int(np.argmin(closes > opens))
            raise ValueError(f"close_time_ms ({closes.item(bad)}) must be > open_time_ms ({opens.item(bad)})")
        offsets = closes - opens
        offset: int | None = int(offsets.item(0)) if bool(np.all(offsets == offsets.item(0))) else None
        decimals = {col: DecimalColumn.from_series(df[col]) for col in DECIMAL_COLUMNS}
        num_trades = np.ascontiguousarray(df["num_trades"].cast(pl.Int32).to_numpy().astype(np.int32, copy=False))
        flag_series = df["quality_flag"].cast(pl.String)
        if flag_series.null_count():
            raise ColumnError(f"{name}: null quality_flag in silver row")
        flags = tuple(str(f) for f in sorted(flag_series.unique().to_list()))
        for flag in flags:
            if flag not in QUALITY_FLAGS:
                raise ValueError(f"quality_flag must be one of {sorted(QUALITY_FLAGS)}, got {flag!r}")
        codes = np.ascontiguousarray(
            flag_series.replace_strict(list(flags), list(range(len(flags))), return_dtype=pl.UInt8)
            .to_numpy()
            .astype(np.uint8, copy=False)
        )
        out = cls(
            name,
            opens,
            close_time_ms=None if offset is not None else closes,
            close_offset=offset,
            decimals=decimals,
            num_trades=num_trades,
            flag_codes=codes,
            flags=flags,
        )
        out._validate_columns()
        return out

    def _validate_columns(self) -> None:
        """``Bar.__post_init__`` for every row at once: a row that is not sane must carry ``invalid_ohlc``."""
        assert self._bars is None and self._num_trades is not None and self._flag_codes is not None
        d = self._decimals
        prices = (d["open"], d["high"], d["low"], d["close"])
        exponents = {c.exponent for c in prices}
        if len(exponents) == 1 and all(p.coeff is not None for p in prices):
            o, h, lo, c = (p.coeff for p in prices)
            assert o is not None and h is not None and lo is not None and c is not None
            positive = np.minimum(np.minimum(o, h), np.minimum(lo, c)) > 0
            consistent = positive & (lo <= np.minimum(o, c)) & (h >= np.maximum(o, c))
            sane = consistent & d["volume"].non_negative() & d["quote_volume"].non_negative() & (self._num_trades >= 0)
            invalid_code = self._flags.index("invalid_ohlc") if "invalid_ohlc" in self._flags else -1
            offending = ~sane & (self._flag_codes != invalid_code)
            if bool(offending.any()):
                self.bar(int(np.argmax(offending)))  # raises the Bar constructor's own ValueError
            return
        for i in range(len(self)):  # pragma: no cover - mixed scales never come from the silver layer
            self.bar(i)

    # ---- the sequence ---------------------------------------------------------------------

    def __len__(self) -> int:
        return int(self.open_time_ms.shape[0])

    def bar(self, index: int) -> Bar:
        """The bar at a non-negative index (built here when columnar; the stored object otherwise)."""
        if self._bars is not None:
            return self._bars[index]
        assert self._num_trades is not None and self._flag_codes is not None
        d = self._decimals
        return Bar(
            open_time_ms=self.open_time_ms.item(index),
            close_time_ms=self.close_time_at(index),
            symbol=self.symbol,
            open=d["open"][index],
            high=d["high"][index],
            low=d["low"][index],
            close=d["close"][index],
            volume=d["volume"][index],
            quote_volume=d["quote_volume"][index],
            num_trades=self._num_trades.item(index),
            quality_flag=self._flags[self._flag_codes.item(index)],
        )

    @overload
    def __getitem__(self, index: int) -> Bar: ...

    @overload
    def __getitem__(self, index: slice) -> BarColumns: ...

    def __getitem__(self, index: int | slice) -> Bar | BarColumns:
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            if step != 1:
                raise ColumnError("a bar stream slice must be contiguous")
            return self.slice(start, max(start, stop))
        n = len(self)
        if index < 0:
            index += n
        if not 0 <= index < n:
            raise IndexError("bar index out of range")
        return self.bar(index)

    def __iter__(self) -> Iterator[Bar]:
        if self._bars is not None:
            return iter(self._bars)
        return (self.bar(i) for i in range(len(self)))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, BarColumns) and other is self:
            return True
        if not isinstance(other, Sequence) or isinstance(other, str | bytes):
            return NotImplemented
        return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        kind = "objects" if self._bars is not None else "columns"
        return f"BarColumns({self.symbol}, {len(self)} bars, {kind})"

    def slice(self, start: int, stop: int) -> BarColumns:
        """The bars ``[start, stop)`` as a stream of the same kind (a view of the arrays)."""
        if self._bars is not None:
            return BarColumns(
                self.symbol,
                self.open_time_ms[start:stop],
                close_time_ms=self.close_times()[start:stop],
                bars=self._bars[start:stop],
            )
        assert self._num_trades is not None and self._flag_codes is not None
        return BarColumns(
            self.symbol,
            self.open_time_ms[start:stop],
            close_time_ms=None if self._close_time_ms is None else self._close_time_ms[start:stop],
            close_offset=self._close_offset,
            decimals={k: v.slice(start, stop) for k, v in self._decimals.items()},
            num_trades=self._num_trades[start:stop],
            flag_codes=self._flag_codes[start:stop],
            flags=self._flags,
        )

    # ---- columns and lookups ---------------------------------------------------------------

    @property
    def is_columnar(self) -> bool:
        return self._bars is None

    def close_time_at(self, index: int) -> int:
        if self._close_time_ms is not None:
            return self._close_time_ms.item(index)
        assert self._close_offset is not None
        return self.open_time_ms.item(index) + self._close_offset

    def close_times(self) -> npt.NDArray[np.int64]:
        """The close times as an int64 array (materialised from the offset when not stored)."""
        if self._close_time_ms is not None:
            return self._close_time_ms
        assert self._close_offset is not None
        return self.open_time_ms + np.int64(self._close_offset)

    @property
    def first_open_time_ms(self) -> int:
        return self.open_time_ms.item(0)

    @property
    def last_close_time_ms(self) -> int:
        return self.close_time_at(len(self) - 1)

    def index_of_open(self, open_time_ms: int) -> int:
        """The index of the bar opening at ``open_time_ms``, or ``-1``."""
        i = int(np.searchsorted(self.open_time_ms, open_time_ms, side="left"))
        return i if i < len(self) and self.open_time_ms.item(i) == open_time_ms else -1

    def count_open_before(self, ts_ms: int) -> int:
        """How many bars open strictly before ``ts_ms``."""
        return int(np.searchsorted(self.open_time_ms, ts_ms, side="left"))

    def index_closed_at_or_before(self, ts_ms: int) -> int:
        """The index of the last bar whose close is ``<= ts_ms``, or ``-1`` (``bisect_right`` on the close times)."""
        if self._close_time_ms is not None:
            return int(np.searchsorted(self._close_time_ms, ts_ms, side="right")) - 1
        assert self._close_offset is not None
        return int(np.searchsorted(self.open_time_ms, ts_ms - self._close_offset, side="right")) - 1

    def flag_counts(self) -> dict[str, int]:
        """``quality_flag`` → count, as ``Counter(b.quality_flag for b in bars)`` would give."""
        if self._bars is not None:
            counts: dict[str, int] = {}
            for b in self._bars:
                counts[b.quality_flag] = counts.get(b.quality_flag, 0) + 1
            return counts
        assert self._flag_codes is not None
        values, n = np.unique(self._flag_codes, return_counts=True)
        return {self._flags[int(v)]: int(c) for v, c in zip(values, n, strict=True)}

    def last_positive_volume_index(self) -> int:
        """The index of the last bar with ``volume > 0``, or ``-1``."""
        if self._bars is not None:
            for i in range(len(self._bars) - 1, -1, -1):
                if self._bars[i].volume > 0:
                    return i
            return -1
        positive = self._decimals["volume"].positive()
        hits = np.flatnonzero(positive)
        return int(hits[-1]) if hits.size else -1

    def nbytes(self) -> int:
        """Bytes held by the arrays (the object backing counts its array part only)."""
        total = int(self.open_time_ms.nbytes)
        if self._close_time_ms is not None:
            total += int(self._close_time_ms.nbytes)
        for col in self._decimals.values():
            total += col.nbytes()
        if self._num_trades is not None:
            total += int(self._num_trades.nbytes)
        if self._flag_codes is not None:
            total += int(self._flag_codes.nbytes)
        return total


class MarkBars(Mapping[int, Bar]):
    """``{open_time_ms: mark bar}`` over a :class:`BarColumns`: the mapping the harness read mark bars through."""

    __slots__ = ("columns",)

    def __init__(self, columns: BarColumns) -> None:
        self.columns = columns

    @classmethod
    def from_mapping(cls, marks: Mapping[int, Bar]) -> MarkBars | None:
        """Wrap a ``{open_time_ms: Bar}`` mapping (sorted by open time); ``None`` for an empty one."""
        if isinstance(marks, MarkBars):
            return marks
        if not marks:
            return None
        bars = tuple(sorted(marks.values(), key=lambda b: b.open_time_ms))
        for key, bar in marks.items():
            if key != bar.open_time_ms:
                raise ColumnError(f"mark bar opening at {bar.open_time_ms} filed under {key}")
        return cls(BarColumns.from_bars(bars))

    def __getitem__(self, open_time_ms: int) -> Bar:
        i = self.columns.index_of_open(open_time_ms)
        if i < 0:
            raise KeyError(open_time_ms)
        return self.columns.bar(i)

    def get(self, key: int, default: Bar | None = None) -> Bar | None:  # type: ignore[override]
        i = self.columns.index_of_open(key)
        return default if i < 0 else self.columns.bar(i)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, int) and not isinstance(key, bool) and self.columns.index_of_open(key) >= 0

    def __iter__(self) -> Iterator[int]:
        return iter(self.columns.open_time_ms.tolist())

    def __len__(self) -> int:
        return len(self.columns)

    def __repr__(self) -> str:
        return f"MarkBars({self.columns!r})"


__all__ = ["DECIMAL_COLUMNS", "BarColumns", "ColumnError", "DecimalColumn", "MarkBars"]
