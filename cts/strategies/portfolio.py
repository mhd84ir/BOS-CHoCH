"""The portfolio-strategy hook of the symbol-set harness (task E-43 item 4; filled in by E-44).

A single-symbol :class:`~cts.strategies.base.BaseStrategy` sees one bar and answers with a target
direction. The symbol-set harness (:mod:`cts.backtest.portfolio`) asks a **decision source** once per
close for every symbol at once. Two sources exist: one single-symbol strategy per symbol through the
Phase-1 allocator (E-43), and a :class:`PortfolioStrategy` through the weights allocator of
:mod:`cts.portfolio.weights` (E-44).

* :class:`CloseView` is everything a strategy may know at a close of the set: the bars that closed
  at this instant, each symbol's structure signal and regime label, every position, the equity, the
  latest bar of every symbol seen so far, the symbols whose data has ended, and per symbol the
  **funding settlements known at the close** (instant, rate, interval; E-44), the **causal daily
  quote-volume series** (the sum of the 1h quote volumes per UTC day, completed days only; E-44) and
  the **causal daily close series** (the close of the last 1h bar of each UTC day, completed days
  only; E-51, the price series of family H4). Nothing in it is later than ``close_time_ms``: the
  three series are exposed through accessors bound to the close, which cannot return a later
  settlement or an unfinished day by construction, and the view's validation refuses an accessor
  bound after the close.
* :class:`PortfolioStrategy` maps a view to **target weights** per symbol (signed fractions of
  equity at full scale; the allocator scales them by its volatility target, never above 1), or to
  ``None`` to hold what it has (no intents at this close). The strategies of family H3 live in
  :mod:`cts.strategies.carry`, those of family H4 in :mod:`cts.strategies.momentum`.

Import boundary (plan H.2): this module, like every strategy, never imports the risk engine or
the execution layer (``tests/test_import_boundaries.py``).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, Protocol

from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar, Position, Regime, StructureSignal

#: The interval assumed for a settlement whose data declares none and that has no predecessor (Binance's
#: original schedule; DATA_NOTES §9 says intervals are read from the data wherever the data has them).
DEFAULT_FUNDING_INTERVAL_MS: Final[int] = 8 * MS_PER_HOUR


# --------------------------------------------------------------------------------------
# funding settlements known at a close
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Settlement:
    """One realised funding settlement: its instant, the rate paid by longs, and the period it covered.

    ``interval_ms`` is the time the settlement's rate applies to: the observed spacing since the previous
    settlement, capped at the interval the data declares for it (a hole in the funding files covers at
    most the declared interval, an exchange shortening the schedule is read from the spacing); the first
    settlement of a history takes the declared interval, else :data:`DEFAULT_FUNDING_INTERVAL_MS`. A
    time-based signal weights settlements by it, so 1 h, 2 h, 4 h and 8 h symbols are comparable.
    """

    time_ms: int
    rate: Decimal
    interval_ms: int


class FundingHistory:
    """Every settlement of one symbol a run loaded, as sorted arrays; :meth:`known_at` cuts it causally."""

    __slots__ = ("intervals_ms", "rates", "symbol", "times")

    def __init__(
        self,
        symbol: str,
        settlements: Sequence[tuple[int, Decimal]],
        declared_interval_hours: Sequence[int | None] = (),
    ) -> None:
        if declared_interval_hours and len(declared_interval_hours) != len(settlements):
            raise ValueError(f"{symbol}: one declared interval per settlement, or none")
        times: list[int] = []
        rates: list[Decimal] = []
        intervals: list[int] = []
        for i, (t, rate) in enumerate(settlements):
            if times and t <= times[-1]:
                raise ValueError(f"{symbol}: funding settlements must be strictly increasing")
            declared = declared_interval_hours[i] if declared_interval_hours else None
            declared_ms = declared * MS_PER_HOUR if declared is not None and declared > 0 else None
            if not times:
                interval = declared_ms if declared_ms is not None else DEFAULT_FUNDING_INTERVAL_MS
            else:
                observed = t - times[-1]
                cap = declared_ms if declared_ms is not None else DEFAULT_FUNDING_INTERVAL_MS
                interval = min(observed, cap)
            times.append(t)
            rates.append(rate)
            intervals.append(max(1, interval))
        self.symbol = symbol
        self.times: tuple[int, ...] = tuple(times)
        self.rates: tuple[Decimal, ...] = tuple(rates)
        self.intervals_ms: tuple[int, ...] = tuple(intervals)

    def __len__(self) -> int:
        return len(self.times)

    def settlement(self, index: int) -> Settlement:
        return Settlement(self.times[index], self.rates[index], self.intervals_ms[index])

    def known_at(self, until_ms: int) -> FundingKnown:
        """The settlements with ``time_ms <= until_ms`` (what a decision at ``until_ms`` may know)."""
        return FundingKnown(self, until_ms, bisect_right(self.times, until_ms))


@dataclass(frozen=True, slots=True)
class FundingKnown:
    """A causal slice of a :class:`FundingHistory`: nothing after ``until_ms`` is reachable through it."""

    history: FundingHistory
    until_ms: int
    count: int

    @property
    def symbol(self) -> str:
        return self.history.symbol

    def __len__(self) -> int:
        return self.count

    def last(self) -> Settlement | None:
        """The most recent settlement at or before the cutoff."""
        return self.history.settlement(self.count - 1) if self.count else None

    def since(self, start_exclusive_ms: int) -> tuple[Settlement, ...]:
        """Settlements with ``start_exclusive_ms < time_ms <= until_ms`` (a trailing time-based window)."""
        lo = bisect_right(self.history.times, start_exclusive_ms)
        return tuple(self.history.settlement(i) for i in range(lo, self.count))

    def all(self) -> tuple[Settlement, ...]:
        return tuple(self.history.settlement(i) for i in range(self.count))


class FundingAtClose(Mapping[str, FundingKnown]):
    """Per-symbol funding histories bound to one instant: ``view.funding[symbol]`` is causal by construction."""

    __slots__ = ("_histories", "until_ms")

    def __init__(self, histories: Mapping[str, FundingHistory], until_ms: int) -> None:
        self._histories = histories
        self.until_ms = until_ms

    def __getitem__(self, symbol: str) -> FundingKnown:
        return self._histories[symbol].known_at(self.until_ms)

    def __iter__(self) -> Iterator[str]:
        return iter(self._histories)

    def __len__(self) -> int:
        return len(self._histories)

    def bound_to(self, until_ms: int) -> FundingAtClose:
        return FundingAtClose(self._histories, until_ms)


# --------------------------------------------------------------------------------------
# daily quote volume known at a close
# --------------------------------------------------------------------------------------


def day_start_ms(ts_ms: int) -> int:
    """Open instant of the UTC day containing ``ts_ms``."""
    return ts_ms - ts_ms % MS_PER_DAY


class DailyVolumeHistory:
    """Quote volume per UTC day of one symbol (the sum of its 1h bars' ``quote_volume``), with the bar count.

    Days without any bar have no entry (a gap or a day before the listing is not an observation, exactly
    as a missing Vision daily file is none for the E-42 screen); a day of zero-volume placeholder bars is
    an observation of zero, which the universe rule's "measure > 0" excludes.
    """

    __slots__ = ("bars", "day_starts", "quote_volume", "symbol")

    def __init__(
        self, symbol: str, day_starts: Sequence[int], quote_volume: Sequence[Decimal], bars: Sequence[int]
    ) -> None:
        if not (len(day_starts) == len(quote_volume) == len(bars)):
            raise ValueError(f"{symbol}: day_starts, quote_volume and bars must have one entry per day")
        for a, b in zip(day_starts, day_starts[1:], strict=False):
            if b <= a:
                raise ValueError(f"{symbol}: days must be strictly increasing")
        for d in day_starts:
            if d % MS_PER_DAY:
                raise ValueError(f"{symbol}: {d} is not a UTC day start")
        self.symbol = symbol
        self.day_starts: tuple[int, ...] = tuple(day_starts)
        self.quote_volume: tuple[Decimal, ...] = tuple(quote_volume)
        self.bars: tuple[int, ...] = tuple(bars)

    @classmethod
    def from_bars(cls, symbol: str, bars: Iterable[Bar]) -> DailyVolumeHistory:
        days: list[int] = []
        volume: list[Decimal] = []
        counts: list[int] = []
        for bar in bars:
            if bar.symbol != symbol:
                raise ValueError(f"bar of {bar.symbol} in the daily series of {symbol}")
            day = day_start_ms(bar.open_time_ms)
            if days and day == days[-1]:
                volume[-1] += bar.quote_volume
                counts[-1] += 1
            else:
                if days and day < days[-1]:
                    raise ValueError(f"{symbol}: bars must arrive in order")
                days.append(day)
                volume.append(bar.quote_volume)
                counts.append(1)
        return cls(symbol, days, volume, counts)

    def __len__(self) -> int:
        return len(self.day_starts)

    def known_at(self, until_ms: int) -> DailyVolumeKnown:
        """The completed days: those whose last instant ``day_start + 1 day − 1`` is at or before ``until_ms``."""
        return DailyVolumeKnown(self, until_ms, bisect_right(self.day_starts, until_ms - MS_PER_DAY + 1))


@dataclass(frozen=True, slots=True)
class DailyVolumeKnown:
    """A causal slice of a :class:`DailyVolumeHistory`: only days completed by ``until_ms``."""

    history: DailyVolumeHistory
    until_ms: int
    count: int

    @property
    def symbol(self) -> str:
        return self.history.symbol

    def __len__(self) -> int:
        return self.count

    @property
    def last_day_start_ms(self) -> int | None:
        return self.history.day_starts[self.count - 1] if self.count else None

    def has_day(self, day_start: int) -> bool:
        i = bisect_right(self.history.day_starts, day_start, 0, self.count)
        return i > 0 and self.history.day_starts[i - 1] == day_start

    def count_through(self, day_start: int) -> int:
        """Number of completed days at or before ``day_start`` (the history length as of that day)."""
        return bisect_right(self.history.day_starts, day_start, 0, self.count)

    def window(self, first_day_start: int, last_day_start: int) -> tuple[Decimal, ...]:
        """Quote volumes of the completed days with ``first_day_start <= day <= last_day_start``."""
        starts = self.history.day_starts
        lo = bisect_right(starts, first_day_start - 1, 0, self.count)
        hi = bisect_right(starts, last_day_start, 0, self.count)
        return self.history.quote_volume[lo:hi]

    def days(self) -> tuple[int, ...]:
        return self.history.day_starts[: self.count]

    def values(self) -> tuple[Decimal, ...]:
        return self.history.quote_volume[: self.count]


class DailyVolumeAtClose(Mapping[str, DailyVolumeKnown]):
    """Per-symbol daily series bound to one instant: ``view.daily_quote_volume[symbol]`` is causal by construction."""

    __slots__ = ("_histories", "until_ms")

    def __init__(self, histories: Mapping[str, DailyVolumeHistory], until_ms: int) -> None:
        self._histories = histories
        self.until_ms = until_ms

    def __getitem__(self, symbol: str) -> DailyVolumeKnown:
        return self._histories[symbol].known_at(self.until_ms)

    def __iter__(self) -> Iterator[str]:
        return iter(self._histories)

    def __len__(self) -> int:
        return len(self._histories)

    def bound_to(self, until_ms: int) -> DailyVolumeAtClose:
        return DailyVolumeAtClose(self._histories, until_ms)


# --------------------------------------------------------------------------------------
# daily close known at a close (task E-51: the price series of family H4)
# --------------------------------------------------------------------------------------


class DailyCloseHistory:
    """The close of the **last 1h bar of each UTC day** of one symbol: one ``Decimal`` per symbol-day.

    Built the way :class:`DailyVolumeHistory` is, with the same calendar: days without any bar have no
    entry (a gap or a day before the listing is not an observation and is never interpolated); a day of
    zero-volume placeholder bars is an observation of its frozen close, exactly as it is an observation of
    zero volume for the universe rule (the loader cuts a delisted symbol's placeholder tail, §9.3, so such
    a day inside a live history is an exchange outage, not a delisting). Nothing per bar is kept (E-49).
    """

    __slots__ = ("close", "day_starts", "symbol")

    def __init__(self, symbol: str, day_starts: Sequence[int], close: Sequence[Decimal]) -> None:
        if len(day_starts) != len(close):
            raise ValueError(f"{symbol}: day_starts and close must have one entry per day")
        for a, b in zip(day_starts, day_starts[1:], strict=False):
            if b <= a:
                raise ValueError(f"{symbol}: days must be strictly increasing")
        for d in day_starts:
            if d % MS_PER_DAY:
                raise ValueError(f"{symbol}: {d} is not a UTC day start")
        self.symbol = symbol
        self.day_starts: tuple[int, ...] = tuple(day_starts)
        self.close: tuple[Decimal, ...] = tuple(close)

    @classmethod
    def from_bars(cls, symbol: str, bars: Iterable[Bar]) -> DailyCloseHistory:
        """The day's last bar (the latest open) gives the day's close; bars must arrive in time order."""
        days: list[int] = []
        closes: list[Decimal] = []
        last_open: int | None = None
        for bar in bars:
            if bar.symbol != symbol:
                raise ValueError(f"bar of {bar.symbol} in the daily series of {symbol}")
            if last_open is not None and bar.open_time_ms <= last_open:
                raise ValueError(f"{symbol}: bars must arrive in order")
            last_open = bar.open_time_ms
            day = day_start_ms(bar.open_time_ms)
            if days and day == days[-1]:
                closes[-1] = bar.close
            else:
                days.append(day)
                closes.append(bar.close)
        return cls(symbol, days, closes)

    def __len__(self) -> int:
        return len(self.day_starts)

    def known_at(self, until_ms: int) -> DailyCloseKnown:
        """The completed days: those whose last instant ``day_start + 1 day − 1`` is at or before ``until_ms``."""
        return DailyCloseKnown(self, until_ms, bisect_right(self.day_starts, until_ms - MS_PER_DAY + 1))


@dataclass(frozen=True, slots=True)
class DailyCloseKnown:
    """A causal slice of a :class:`DailyCloseHistory`: only days completed by ``until_ms``."""

    history: DailyCloseHistory
    until_ms: int
    count: int

    @property
    def symbol(self) -> str:
        return self.history.symbol

    def __len__(self) -> int:
        return self.count

    @property
    def last_day_start_ms(self) -> int | None:
        return self.history.day_starts[self.count - 1] if self.count else None

    def has_day(self, day_start: int) -> bool:
        i = bisect_right(self.history.day_starts, day_start, 0, self.count)
        return i > 0 and self.history.day_starts[i - 1] == day_start

    def close_on(self, day_start: int) -> Decimal | None:
        """The close of exactly that completed day, or ``None`` when the day is unobserved or not yet complete."""
        i = bisect_right(self.history.day_starts, day_start, 0, self.count)
        if i > 0 and self.history.day_starts[i - 1] == day_start:
            return self.history.close[i - 1]
        return None

    def count_through(self, day_start: int) -> int:
        """Number of completed days at or before ``day_start`` (the history length as of that day)."""
        return bisect_right(self.history.day_starts, day_start, 0, self.count)

    def days(self) -> tuple[int, ...]:
        return self.history.day_starts[: self.count]

    def values(self) -> tuple[Decimal, ...]:
        return self.history.close[: self.count]


class DailyCloseAtClose(Mapping[str, DailyCloseKnown]):
    """Per-symbol daily close series bound to one instant: ``view.daily_close[symbol]`` is causal by construction."""

    __slots__ = ("_histories", "until_ms")

    def __init__(self, histories: Mapping[str, DailyCloseHistory], until_ms: int) -> None:
        self._histories = histories
        self.until_ms = until_ms

    def __getitem__(self, symbol: str) -> DailyCloseKnown:
        return self._histories[symbol].known_at(self.until_ms)

    def __iter__(self) -> Iterator[str]:
        return iter(self._histories)

    def __len__(self) -> int:
        return len(self._histories)

    def bound_to(self, until_ms: int) -> DailyCloseAtClose:
        return DailyCloseAtClose(self._histories, until_ms)


#: Empty accessors for views built without the series (E-43 call sites, tests, the single-symbol harness); bound
#: to the epoch, so they can never be a look-ahead and never answer for any symbol.
EMPTY_FUNDING: Final[FundingAtClose] = FundingAtClose({}, 0)
EMPTY_DAILY_VOLUME: Final[DailyVolumeAtClose] = DailyVolumeAtClose({}, 0)
EMPTY_DAILY_CLOSE: Final[DailyCloseAtClose] = DailyCloseAtClose({}, 0)


# --------------------------------------------------------------------------------------
# the view and the strategy protocol
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CloseView:
    """What a decision source sees at one close of a symbol set (causal by construction).

    ``funding``, ``daily_quote_volume`` and ``daily_close`` are per-symbol accessors bound to this close: a
    settlement after it or a day not yet completed at it is unreachable; an accessor bound to a later
    instant is a look-ahead and is refused here.
    """

    close_time_ms: int
    in_window: bool
    bars: Mapping[str, Bar]
    structure: Mapping[str, StructureSignal | None]
    regime: Mapping[str, Regime]
    positions: Mapping[str, Position]
    equity_usd: Decimal
    latest_bars: Mapping[str, Bar]
    ended: frozenset[str]
    funding: FundingAtClose = field(default_factory=lambda: EMPTY_FUNDING)
    daily_quote_volume: DailyVolumeAtClose = field(default_factory=lambda: EMPTY_DAILY_VOLUME)
    #: E-45 (docs/HYPOTHESIS_H3.md §7.6): the symbols the harness holds in the causal delisting window at this close;
    #: a strategy drops them from its universe and the allocator emits no intent for them (the harness closes them)
    delisting_window: frozenset[str] = frozenset()
    #: E-51: the causal daily close series (the close of each completed UTC day's last bar), the price series of
    #: family H4; empty by default so that every E-43/E-44 call site and the single-symbol harness are untouched
    daily_close: DailyCloseAtClose = field(default_factory=lambda: EMPTY_DAILY_CLOSE)

    def __post_init__(self) -> None:
        for symbol, bar in self.bars.items():
            if bar.symbol != symbol or bar.close_time_ms != self.close_time_ms:
                raise ValueError(f"bar of {bar.symbol} closing at {bar.close_time_ms} filed under {symbol}")
        for symbol, bar in self.latest_bars.items():
            if bar.close_time_ms > self.close_time_ms:
                raise ValueError(f"{symbol}: a latest bar closing after the view's close is a look-ahead")
        if self.funding.until_ms > self.close_time_ms:
            raise ValueError("funding known after the view's close is a look-ahead")
        if self.daily_quote_volume.until_ms > self.close_time_ms:
            raise ValueError("daily quote volume known after the view's close is a look-ahead")
        if self.daily_close.until_ms > self.close_time_ms:
            raise ValueError("daily closes known after the view's close are a look-ahead")

    @property
    def day_start_ms(self) -> int:
        """Open instant of the UTC day the close belongs to (the decision day ``d`` of the H3 rules)."""
        return day_start_ms(self.close_time_ms)

    def price_of(self, symbol: str) -> Decimal | None:
        """The latest close known for ``symbol`` (the valuation price of a decision), or ``None`` if never seen."""
        bar = self.latest_bars.get(symbol)
        return None if bar is None else bar.close


class PortfolioStrategy(Protocol):
    """E-44's interface: a view of the set at a close → target weights, or ``None`` to hold.

    A weight is a signed fraction of equity at full scale (the allocator of :mod:`cts.portfolio.weights`
    scales every weight by its volatility-target factor, which never exceeds 1); the absolute weights of a
    decision sum to at most 1. A weight of zero, or an absent symbol, means flat. ``None`` means "no new
    decision at this close": the allocator emits nothing and the positions are held. The strategy never
    sees prices after ``view.close_time_ms`` and never constructs an order.
    """

    @property
    def strategy_id(self) -> str: ...

    @property
    def hedged_book(self) -> bool:
        """E-45: ``True`` for a book whose target is hedged (H3a, H3b, ``naive_carry``), to which the net-drift cap
        and the correlated-exposure factor of docs/HYPOTHESIS_H3.md §7.3–§7.4 apply; ``False`` for a passive long
        baseline, whose market exposure is its definition (§5), and for a directional book (family H5, E-54). A
        declaration, never a name list."""
        ...

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None: ...

    def state_dict(self) -> dict[str, object]: ...

    def load_state(self, state: dict[str, object]) -> None: ...


def is_hedged_book(strategy: object) -> bool:
    """The strategy's :attr:`PortfolioStrategy.hedged_book` declaration; a strategy without one is hedged (fail closed:
    the limits apply)."""
    declared = getattr(strategy, "hedged_book", True)
    return bool(declared)


def weights_gross(weights: Mapping[str, Decimal]) -> Decimal:
    """Sum of the absolute weights (the gross of the basket at full scale)."""
    return sum((abs(w) for w in weights.values()), ZERO)


__all__ = [
    "DEFAULT_FUNDING_INTERVAL_MS",
    "EMPTY_DAILY_CLOSE",
    "EMPTY_DAILY_VOLUME",
    "EMPTY_FUNDING",
    "CloseView",
    "DailyCloseAtClose",
    "DailyCloseHistory",
    "DailyCloseKnown",
    "DailyVolumeAtClose",
    "DailyVolumeHistory",
    "DailyVolumeKnown",
    "FundingAtClose",
    "FundingHistory",
    "FundingKnown",
    "PortfolioStrategy",
    "Settlement",
    "day_start_ms",
    "is_hedged_book",
    "weights_gross",
]
