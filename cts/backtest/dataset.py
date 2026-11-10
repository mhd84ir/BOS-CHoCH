"""Market data of a symbol set over one window (task E-43, item 1; proposal §6 "E-43 multi-symbol harness").

A :class:`MarketDataSet` holds one :class:`~cts.backtest.harness.MarketData` per symbol (bars, mark bars,
funding settlements, warm-up included), loaded through the existing :class:`~cts.data.loader.SilverStore`
so that the registry guard and the test-split lock apply to every symbol exactly as they do to one.

**Listing-span clipping (E-42).** A symbol contributes only the bars it has: its request window is
``[max(start − warm-up, listed_from), min(end, delisted_after)]`` by the symbol registry (for the union,
the registry derived from ``config/symbol_universe.csv`` by :mod:`cts.data.universe_registry`), so a
symbol listed after the window start, or delisted before the window end, simply has fewer bars. A
symbol without a bar inside the run window is kept in the set (it still contributes to the set
manifest hash and to the quality summary) but has no :class:`MarketData` and is never traded.

**Placeholder tails.** Vision keeps publishing zero-volume, frozen-price kline bars for months after a
delisting (``docs/DATA_NOTES.md`` §8, §10). For a symbol the registry marks as ended, the loaded bar
stream is cut after its **last bar with positive volume**; the dropped count is recorded. The
funding stream stays as read, so the last settlement is visible in the summary. For an active symbol
nothing is cut: an untraded hour of a thin name is a market with no trades, not a placeholder.

**Hashes.** The per-symbol data manifest hash is the one the single-symbol harness records
(:func:`~cts.backtest.harness.data_manifest_hash` over ``[start − warm-up, end]``: months without a
silver file contribute nothing, so clamping to the listing changes nothing), and the set hash is
:func:`~cts.backtest.harness.data_set_manifest_hash` over those (E-42 item 4). The hash covers every
silver month file of the three datasets in that span for every symbol of the set — placeholder months
after a delisting included, since they are files a run could read — not the rows the loader kept.

**Quality summary.** Per symbol: the listed window, the clipped request, bars loaded and in window,
flag counts, gaps (missing bars inside the stream, the longest one), mark coverage, settlements and
the observed funding intervals in hours (1 h / 2 h / 4 h / 8 h episodes, DATA_NOTES §9), placeholder
bars dropped, months of the span without a silver file per dataset, and whether the symbol starts
after the window start or ends before the set's last close (the harness's forced-close rule).

**Memory (task E-49).** The bars of every symbol are held as columns (:mod:`cts.backtest.columns`,
about 60 bytes per bar instead of about 1 KB of ``Bar`` and ``Decimal`` objects) and built as
:class:`~cts.core.types.Bar` only when the loop reaches them; the quality summary and the clipping
read the columns. The loaded values are those the row-wise loader produced, exponent included.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final

import numpy as np

from cts.backtest.columns import BarColumns, MarkBars
from cts.backtest.harness import HarnessError, MarketData, data_set_manifest_hash, funding_from_frame
from cts.core.time import MS_PER_HOUR, format_utc, interval_to_ms, month_of, month_range
from cts.core.types import Bar
from cts.data.binance_vision import Dataset, Manifest
from cts.data.loader import DataIntegrityError, SilverStore
from cts.data.symbol_registry import SymbolRecord

DATASETS: Final[tuple[tuple[str, Dataset], ...]] = (
    ("klines", Dataset.KLINES),
    ("markPriceKlines", Dataset.MARK_PRICE_KLINES),
    ("fundingRate", Dataset.FUNDING_RATE),
)


@dataclass(frozen=True, slots=True)
class SymbolQuality:
    """What the loader found for one symbol of the set (``data_quality.json`` of a set run)."""

    symbol: str
    listed_from_ms: int
    delisted_after_ms: int | None
    request_start_ms: int
    request_end_ms: int
    bars: int
    bars_in_window: int
    first_bar_open_ms: int | None
    last_bar_close_ms: int | None
    placeholder_bars_dropped: int
    flags: Mapping[str, int]
    missing_bars_inside: int
    longest_gap_bars: int
    gaps_over_24_bars: int
    mark_bars: int
    bars_without_mark: int
    settlements: int
    first_settlement_ms: int | None
    last_settlement_ms: int | None
    funding_interval_hours: tuple[int, ...]
    months_missing: Mapping[str, tuple[str, ...]]
    starts_after_window_start: bool
    data_manifest_hash: str
    note: str = ""

    def to_dict(self) -> dict[str, object]:
        def utc(ts: int | None) -> str | None:
            return None if ts is None else format_utc(ts)

        return {
            "symbol": self.symbol,
            "listed_from_ms": self.listed_from_ms,
            "listed_from_utc": utc(self.listed_from_ms),
            "delisted_after_ms": self.delisted_after_ms,
            "delisted_after_utc": utc(self.delisted_after_ms),
            "request_start_ms": self.request_start_ms,
            "request_end_ms": self.request_end_ms,
            "bars": self.bars,
            "bars_in_window": self.bars_in_window,
            "first_bar_open_ms": self.first_bar_open_ms,
            "first_bar_open_utc": utc(self.first_bar_open_ms),
            "last_bar_close_ms": self.last_bar_close_ms,
            "last_bar_close_utc": utc(self.last_bar_close_ms),
            "placeholder_bars_dropped": self.placeholder_bars_dropped,
            "flags": dict(sorted(self.flags.items())),
            "missing_bars_inside": self.missing_bars_inside,
            "longest_gap_bars": self.longest_gap_bars,
            "gaps_over_24_bars": self.gaps_over_24_bars,
            "mark_bars": self.mark_bars,
            "bars_without_mark": self.bars_without_mark,
            "settlements": self.settlements,
            "first_settlement_ms": self.first_settlement_ms,
            "last_settlement_ms": self.last_settlement_ms,
            "last_settlement_utc": utc(self.last_settlement_ms),
            "funding_interval_hours": list(self.funding_interval_hours),
            "months_missing": {k: list(v) for k, v in self.months_missing.items()},
            "starts_after_window_start": self.starts_after_window_start,
            "data_manifest_hash": self.data_manifest_hash,
            "note": self.note,
        }


def summarize_symbol(
    symbol: str,
    interval: str,
    bars: Sequence[Bar],
    mark_by_open: Mapping[int, Bar],
    funding: Sequence[tuple[int, Decimal]],
    *,
    start_ms: int,
    listed_from_ms: int,
    delisted_after_ms: int | None,
    request_start_ms: int,
    request_end_ms: int,
    placeholder_bars_dropped: int = 0,
    months_missing: Mapping[str, Sequence[str]] | None = None,
    data_manifest_hash: str = "",
    note: str = "",
) -> SymbolQuality:
    """The quality summary of one symbol from its (already clipped) in-memory data.

    Read from the columns (E-49): the same counts the row-wise pass over ``Bar`` objects produced.
    """
    step = interval_to_ms(interval)
    columns = BarColumns.from_bars(bars) if len(bars) else None
    marks = MarkBars.from_mapping(mark_by_open)
    flags = columns.flag_counts() if columns is not None else {}
    missing = 0
    longest = 0
    long_gaps = 0
    if columns is not None and len(columns) > 1:
        gaps = np.diff(columns.open_time_ms) // step - 1
        positive = gaps[gaps > 0]
        missing = int(positive.sum())
        longest = int(positive.max()) if positive.size else 0
        long_gaps = int((gaps > 24).sum())
    times = [t for t, _ in funding]
    hours = sorted({max(1, round((b - a) / MS_PER_HOUR)) for a, b in zip(times, times[1:], strict=False)})
    if columns is None:
        without_mark = 0
    elif marks is None:
        without_mark = len(columns)
    else:
        without_mark = len(columns) - int(np.isin(columns.open_time_ms, marks.columns.open_time_ms).sum())
    return SymbolQuality(
        symbol=symbol,
        listed_from_ms=listed_from_ms,
        delisted_after_ms=delisted_after_ms,
        request_start_ms=request_start_ms,
        request_end_ms=request_end_ms,
        bars=len(bars),
        bars_in_window=len(columns) - columns.count_open_before(start_ms) if columns is not None else 0,
        first_bar_open_ms=columns.first_open_time_ms if columns is not None else None,
        last_bar_close_ms=columns.last_close_time_ms if columns is not None else None,
        placeholder_bars_dropped=placeholder_bars_dropped,
        flags=dict(sorted(flags.items())),
        missing_bars_inside=missing,
        longest_gap_bars=longest,
        gaps_over_24_bars=long_gaps,
        mark_bars=len(mark_by_open),
        bars_without_mark=without_mark,
        settlements=len(funding),
        first_settlement_ms=times[0] if times else None,
        last_settlement_ms=times[-1] if times else None,
        funding_interval_hours=tuple(hours),
        months_missing={k: tuple(v) for k, v in (months_missing or {}).items()},
        starts_after_window_start=columns is not None and columns.first_open_time_ms > start_ms,
        data_manifest_hash=data_manifest_hash,
        note=note,
    )


def clip_placeholder_tail(bars: Sequence[Bar]) -> tuple[Sequence[Bar], int]:
    """Cut the stream after its last bar with positive volume; returns ``(kept, dropped count)``.

    A :class:`BarColumns` comes back as a column slice, any other sequence as a tuple.
    """
    if isinstance(bars, BarColumns):
        last = bars.last_positive_volume_index()
        kept_columns = bars.slice(0, last + 1)
        return kept_columns, len(bars) - len(kept_columns)
    last = -1
    for i in range(len(bars) - 1, -1, -1):
        if bars[i].volume > 0:
            last = i
            break
    kept = tuple(bars[: last + 1])
    return kept, len(bars) - len(kept)


@dataclass(frozen=True, slots=True)
class MarketDataSet:
    """Per-symbol market data of a symbol set over one window, aligned by the harness on ``close_time_ms``."""

    symbols: tuple[str, ...]
    interval: str
    start_ms: int
    end_ms: int
    warmup_bars: int
    data: Mapping[str, MarketData]
    quality: Mapping[str, SymbolQuality]
    data_set_manifest_hash: str
    per_symbol_manifest_hash: Mapping[str, str]
    universe_source: str = ""
    source: str = "<memory>"
    closes: tuple[int, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.symbols:
            raise HarnessError("a symbol set needs at least one symbol")
        if tuple(sorted(set(self.symbols))) != self.symbols:
            raise HarnessError("symbols must be sorted and unique")
        if self.end_ms <= self.start_ms:
            raise HarnessError("end_ms must be after start_ms")
        unknown = sorted(set(self.data) - set(self.symbols))
        if unknown:
            raise HarnessError(f"market data for symbols outside the set: {unknown}")
        for symbol, md in self.data.items():
            if md.symbol != symbol:
                raise HarnessError(f"market data of {md.symbol} filed under {symbol}")
            if md.interval != self.interval:
                raise HarnessError(f"{symbol}: interval {md.interval} differs from the set's {self.interval}")
        if set(self.quality) != set(self.symbols):
            raise HarnessError("every symbol of the set needs a quality summary")
        if set(self.per_symbol_manifest_hash) != set(self.symbols):
            raise HarnessError("every symbol of the set needs a data manifest hash")
        arrays = [md.columns.close_times() for md in self.data.values()]
        closes = np.unique(np.concatenate(arrays)) if arrays else np.zeros(0, dtype=np.int64)
        object.__setattr__(self, "closes", tuple(int(t) for t in closes.tolist()))

    @property
    def interval_ms(self) -> int:
        return interval_to_ms(self.interval)

    @property
    def symbols_with_bars(self) -> tuple[str, ...]:
        return tuple(sorted(self.data))

    @property
    def last_close_ms(self) -> int:
        if not self.closes:
            raise HarnessError("the set has no bars")
        return self.closes[-1]

    @property
    def first_window_close_ms(self) -> int | None:
        for t in self.closes:
            if t - self.interval_ms + 1 >= self.start_ms:
                return t
        return None

    def ends_early(self, symbol: str) -> bool:
        """True when the symbol's last bar closes before the set's last close (its data ends inside the run)."""
        md = self.data.get(symbol)
        return md is not None and md.columns.last_close_time_ms < self.last_close_ms

    def iter_closes(self) -> Iterator[tuple[int, dict[str, Bar]]]:
        """``(close_time_ms, {symbol: bar})`` for every close of the union, symbols in sorted order."""
        heap: list[tuple[int, str, int]] = []
        for symbol in sorted(self.data):
            heap.append((self.data[symbol].columns.close_time_at(0), symbol, 0))
        heapq.heapify(heap)
        while heap:
            close = heap[0][0]
            at_close: dict[str, Bar] = {}
            while heap and heap[0][0] == close:
                _, symbol, index = heapq.heappop(heap)
                bars = self.data[symbol].columns
                at_close[symbol] = bars.bar(index)  # built here (columnar) or the stored object
                if index + 1 < len(bars):
                    heapq.heappush(heap, (bars.close_time_at(index + 1), symbol, index + 1))
            yield close, dict(sorted(at_close.items()))

    def quality_report(self) -> dict[str, object]:
        return {
            "interval": self.interval,
            "window": {
                "start_ms": self.start_ms,
                "end_ms": self.end_ms,
                "start_utc": format_utc(self.start_ms),
                "end_utc": format_utc(self.end_ms),
            },
            "warmup_bars": self.warmup_bars,
            "universe_source": self.universe_source,
            "source": self.source,
            "data_set_manifest_hash": self.data_set_manifest_hash,
            "symbols": list(self.symbols),
            "symbols_with_bars": list(self.symbols_with_bars),
            "symbols_without_bars": [s for s in self.symbols if s not in self.data],
            "symbols_ending_early": [s for s in self.symbols_with_bars if self.ends_early(s)],
            "closes": len(self.closes),
            "first_close_ms": self.closes[0] if self.closes else None,
            "last_close_ms": self.closes[-1] if self.closes else None,
            "per_symbol": {s: self.quality[s].to_dict() for s in self.symbols},
        }

    @classmethod
    def from_market_data(
        cls,
        datas: Iterable[MarketData],
        *,
        start_ms: int,
        end_ms: int,
        warmup_bars: int = 0,
        universe_source: str = "<memory>",
        listed: Mapping[str, tuple[int, int | None]] | None = None,
    ) -> MarketDataSet:
        """A set from in-memory :class:`MarketData` (tests, synthetic fixtures); hashes from each data's own hash."""
        by_symbol = {md.symbol: md for md in datas}
        symbols = tuple(sorted(by_symbol))
        per_hash = {s: by_symbol[s].data_manifest_hash for s in symbols}
        quality: dict[str, SymbolQuality] = {}
        for s in symbols:
            md = by_symbol[s]
            listed_from, delisted_after = (listed or {}).get(s, (md.columns.first_open_time_ms, None))
            quality[s] = summarize_symbol(
                s,
                md.interval,
                md.bars,
                md.mark_by_open,
                md.funding,
                start_ms=start_ms,
                listed_from_ms=listed_from,
                delisted_after_ms=delisted_after,
                request_start_ms=md.columns.first_open_time_ms,
                request_end_ms=end_ms,
                data_manifest_hash=per_hash[s],
            )
        interval = by_symbol[symbols[0]].interval if symbols else "1h"
        return cls(
            symbols=symbols,
            interval=interval,
            start_ms=start_ms,
            end_ms=end_ms,
            warmup_bars=warmup_bars,
            data=by_symbol,
            quality=quality,
            data_set_manifest_hash=Manifest.data_set_manifest_hash(per_hash) if per_hash else "",
            per_symbol_manifest_hash=per_hash,
            universe_source=universe_source,
            source=by_symbol[symbols[0]].source if symbols else "<memory>",
        )


def _months_missing(store: SilverStore, symbol: str, interval: str, lo: int, hi: int) -> dict[str, tuple[str, ...]]:
    span = month_range(month_of(lo), month_of(hi))
    out: dict[str, tuple[str, ...]] = {}
    for name, dataset in DATASETS:
        have = set(store.months(symbol, dataset, interval if dataset != Dataset.FUNDING_RATE else None))
        out[name] = tuple(m for m in span if m not in have)
    return out


def load_market_data_set(
    store: SilverStore,
    symbols: Iterable[str],
    interval: str,
    start_ms: int,
    end_ms: int,
    warmup_bars: int,
    *,
    universe_source: str | None = None,
) -> MarketDataSet:
    """Load every symbol of the set through ``store`` (registry guard and test-split lock per symbol).

    Each symbol's request is clipped to its listed window; an ended symbol loses its placeholder tail;
    a symbol with no bar inside the run window gets a summary but no market data. Unknown symbols
    raise (:class:`~cts.data.symbol_registry.UnknownSymbolError`), never vanish.
    """
    if end_ms <= start_ms:
        raise HarnessError("end_ms must be after start_ms")
    wanted = tuple(sorted(set(symbols)))
    if not wanted:
        raise HarnessError("a symbol set needs at least one symbol")
    step = interval_to_ms(interval)
    warm_start = start_ms - warmup_bars * step
    store.require_unlocked(warm_start, end_ms)  # the whole run window, before any file is hashed or read
    source = str(store.data_dir)
    if universe_source is None:
        universe_source = str(store.registry.source_path) if store.registry.source_path is not None else ""

    loaded: dict[
        str, tuple[BarColumns, BarColumns | None, tuple[tuple[int, Decimal], ...], tuple[int | None, ...]]
    ] = {}
    quality: dict[str, SymbolQuality] = {}
    for symbol in wanted:
        record = store.registry.get(symbol)
        lo = max(warm_start, record.listed_from_ms)
        hi = end_ms if record.delisted_after_ms is None else min(end_ms, record.delisted_after_ms)

        def summary(
            bars: Sequence[Bar],
            mark_by_open: Mapping[int, Bar],
            funding: Sequence[tuple[int, Decimal]],
            *,
            dropped: int = 0,
            months_missing: Mapping[str, Sequence[str]] | None = None,
            note: str = "",
            _symbol: str = symbol,
            _record: SymbolRecord = record,
            _lo: int = lo,
            _hi: int = hi,
        ) -> SymbolQuality:
            return summarize_symbol(
                _symbol,
                interval,
                bars,
                mark_by_open,
                funding,
                start_ms=start_ms,
                listed_from_ms=_record.listed_from_ms,
                delisted_after_ms=_record.delisted_after_ms,
                request_start_ms=_lo,
                request_end_ms=_hi,
                placeholder_bars_dropped=dropped,
                months_missing=months_missing,
                note=note,
            )

        if hi <= lo:
            quality[symbol] = summary((), {}, (), note="listed window outside the run window")
            continue
        months_missing = _months_missing(store, symbol, interval, lo, hi)
        bars: BarColumns | None
        try:
            frame = store.klines(symbol, interval, lo, hi)
            bars = BarColumns.from_frame(frame, symbol) if frame.height else None
        except DataIntegrityError as exc:
            if "no silver data" not in str(exc):
                raise
            bars = None
        dropped = 0
        if bars is not None and record.delisted_after_ms is not None:
            kept, dropped = clip_placeholder_tail(bars)
            assert isinstance(kept, BarColumns)
            bars = kept if len(kept) else None
        # as for the klines above, only "no such dataset" falls back (E-65): a damaged or mis-ordered mark or
        # funding file refuses the set
        marks: BarColumns | None
        try:
            mark_frame = store.klines(symbol, interval, lo, hi, dataset=Dataset.MARK_PRICE_KLINES)
            marks = BarColumns.from_frame(mark_frame, symbol) if mark_frame.height else None
        except DataIntegrityError as exc:  # no mark dataset at all: no bar has a mark bar (mark_missing; the
            # risk engine approves no entry without a mark price, mark_price_unknown)
            if "no silver data" not in str(exc):
                raise
            marks = None
        mark_by_open: Mapping[int, Bar] = {} if marks is None else MarkBars(marks)
        try:
            funding, intervals = funding_from_frame(store.funding(symbol, lo, hi))
        except DataIntegrityError as exc:  # no funding dataset at all: no settlement is charged
            if "no silver data" not in str(exc):
                raise
            funding, intervals = (), ()
        note = ""
        if bars is None:
            note = "no bars in the listed window" if not dropped else "only placeholder bars in the listed window"
        elif bars.open_time_ms.item(-1) < start_ms:
            note = "bars only before the run window"
        quality[symbol] = summary(
            () if bars is None else bars,
            mark_by_open,
            funding,
            dropped=dropped,
            months_missing=months_missing,
            note=note,
        )
        if note or bars is None:
            continue
        loaded[symbol] = (bars, marks, funding, intervals)
    set_hash, per_hash = data_set_manifest_hash(store, wanted, interval, warm_start, end_ms)
    quality = {s: replace(q, data_manifest_hash=per_hash[s]) for s, q in quality.items()}
    data = {
        symbol: MarketData(
            symbol=symbol,
            interval=interval,
            bars=bars,
            mark_by_open={} if marks is None else MarkBars(marks),
            funding=funding,
            data_manifest_hash=per_hash[symbol],
            source=source,
            funding_interval_hours=intervals,
        )
        for symbol, (bars, marks, funding, intervals) in loaded.items()
    }
    return MarketDataSet(
        symbols=wanted,
        interval=interval,
        start_ms=start_ms,
        end_ms=end_ms,
        warmup_bars=warmup_bars,
        data=data,
        quality=quality,
        data_set_manifest_hash=set_hash,
        per_symbol_manifest_hash=per_hash,
        universe_source=universe_source,
        source=source,
    )


__all__ = [
    "DATASETS",
    "MarketDataSet",
    "SymbolQuality",
    "clip_placeholder_tail",
    "load_market_data_set",
    "summarize_symbol",
]
