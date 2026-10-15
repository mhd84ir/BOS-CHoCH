"""Time arithmetic for bars and funding settlements (plan task E-07; conventions of F.3, F.4, F.6).

All timestamps are ``int`` milliseconds since the Unix epoch, UTC. A bar with
``open_time_ms = o`` on interval ``i`` covers ``[o, o + i - 1]``: this is
exactly how Binance klines report ``close_time`` (``…59999``), so
``close_time_ms = open_time_ms + interval_ms - 1`` everywhere in ``cts``.

Funding settlements are **read from the data** (plan F.4 item 7): a
:class:`FundingSchedule` is built from the ``calc_time`` column of the funding
dataset and never assumes 8 hours. Observed settlement instants can be a few
milliseconds after the nominal hour (for example ``…800005``), so lookups take
an explicit tolerance and :func:`nominal_settlement_ms` rounds to the minute.
"""

from __future__ import annotations

import bisect
import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

INTERVAL_MS: Final[Mapping[str, int]] = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
}

MS_PER_SECOND: Final[int] = 1_000
MS_PER_MINUTE: Final[int] = 60_000
MS_PER_HOUR: Final[int] = 3_600_000
MS_PER_DAY: Final[int] = 86_400_000

_EPOCH: Final[dt.datetime] = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)
_MONTH_RE: Final[re.Pattern[str]] = re.compile(r"^(\d{4})-(\d{2})$")
_DAY_RE: Final[re.Pattern[str]] = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


# --------------------------------------------------------------------------------------
# intervals and bar boundaries
# --------------------------------------------------------------------------------------


def interval_to_ms(interval: str) -> int:
    """``"1h"`` → ``3_600_000``; unknown intervals raise ``ValueError``."""
    try:
        return INTERVAL_MS[interval]
    except KeyError:
        raise ValueError(f"unknown interval {interval!r}; known: {sorted(INTERVAL_MS)}") from None


def close_time_from_open(open_time_ms: int, interval: str) -> int:
    """``open + interval - 1`` (Binance convention: a 1h bar opened at 08:00:00.000 closes at 08:59:59.999)."""
    return open_time_ms + interval_to_ms(interval) - 1


def open_time_from_close(close_time_ms: int, interval: str) -> int:
    return close_time_ms - interval_to_ms(interval) + 1


def is_aligned(ts_ms: int, interval: str) -> bool:
    """True when ``ts_ms`` is an exact bar open of ``interval``."""
    return ts_ms % interval_to_ms(interval) == 0


def floor_to_interval(ts_ms: int, interval: str) -> int:
    """Open time of the bar containing ``ts_ms``."""
    step = interval_to_ms(interval)
    return ts_ms - ts_ms % step


def ceil_to_interval(ts_ms: int, interval: str) -> int:
    """Smallest aligned open time ``>= ts_ms``."""
    step = interval_to_ms(interval)
    rem = ts_ms % step
    return ts_ms if rem == 0 else ts_ms + step - rem


def bars_between(earlier_open_ms: int, later_open_ms: int, interval: str) -> int:
    """Number of intervals from one aligned open to another (0 for the same bar); raises if misaligned."""
    step = interval_to_ms(interval)
    diff = later_open_ms - earlier_open_ms
    if diff % step:
        raise ValueError(f"{earlier_open_ms} and {later_open_ms} are not a whole number of {interval} apart")
    return diff // step


def expected_open_times(first_open_ms: int, last_open_ms: int, interval: str) -> range:
    """Every aligned open time in ``[first, last]`` (inclusive); the gap detector compares against this."""
    step = interval_to_ms(interval)
    if first_open_ms % step or last_open_ms % step:
        raise ValueError("first_open_ms and last_open_ms must be aligned bar opens")
    if last_open_ms < first_open_ms:
        return range(0)
    return range(first_open_ms, last_open_ms + 1, step)


# --------------------------------------------------------------------------------------
# UTC text <-> ms
# --------------------------------------------------------------------------------------


def ms_to_datetime(ts_ms: int) -> dt.datetime:
    return _EPOCH + dt.timedelta(milliseconds=ts_ms)


def datetime_to_ms(when: dt.datetime) -> int:
    """Timezone-aware datetimes are converted to UTC; naive ones are an error (plan F.6 forbids ambiguity)."""
    if when.tzinfo is None:
        raise ValueError("naive datetimes are ambiguous; pass a timezone-aware value")
    delta = when.astimezone(dt.UTC) - _EPOCH
    return delta.days * MS_PER_DAY + delta.seconds * MS_PER_SECOND + delta.microseconds // 1_000


def parse_utc(text: str) -> int:
    """Parse ``YYYY-MM-DD``, ``YYYY-MM-DDTHH:MM[:SS[.fff]]`` with optional ``Z``/``+00:00`` into ms UTC.

    A date without a time means midnight UTC. Offsets other than UTC are
    honoured by conversion; a naive text is taken as UTC (the only timezone in
    this system).
    """
    s = text.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        when = dt.datetime.fromisoformat(s)
    except ValueError as exc:
        raise ValueError(f"cannot parse UTC timestamp {text!r}") from exc
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.UTC)
    return datetime_to_ms(when)


def format_utc(ts_ms: int) -> str:
    """``1580515200000`` → ``"2020-02-01T00:00:00.000Z"`` (always milliseconds, always ``Z``)."""
    d = ms_to_datetime(ts_ms)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


# --------------------------------------------------------------------------------------
# calendar helpers for the Binance Vision layout (monthly and daily files)
# --------------------------------------------------------------------------------------


def month_bounds_ms(year_month: str) -> tuple[int, int]:
    """``"2020-02"`` → ``(first ms of the month, last ms of the month)``."""
    m = _MONTH_RE.match(year_month)
    if not m:
        raise ValueError(f"expected YYYY-MM, got {year_month!r}")
    year, month = int(m.group(1)), int(m.group(2))
    start = dt.datetime(year, month, 1, tzinfo=dt.UTC)
    end = dt.datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=dt.UTC)
    return datetime_to_ms(start), datetime_to_ms(end) - 1


def month_of(ts_ms: int) -> str:
    return ms_to_datetime(ts_ms).strftime("%Y-%m")


def day_of(ts_ms: int) -> str:
    return ms_to_datetime(ts_ms).strftime("%Y-%m-%d")


def month_range(start: str, end: str) -> list[str]:
    """Inclusive list of ``YYYY-MM`` from ``start`` to ``end``."""
    ms, me = _MONTH_RE.match(start), _MONTH_RE.match(end)
    if not ms or not me:
        raise ValueError("month_range expects YYYY-MM strings")
    y, m = int(ms.group(1)), int(ms.group(2))
    ye, me_ = int(me.group(1)), int(me.group(2))
    out: list[str] = []
    while (y, m) <= (ye, me_):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def days_in_month(year_month: str, until_day: str | None = None) -> list[str]:
    """Every ``YYYY-MM-DD`` of the month, optionally stopping at ``until_day`` (inclusive)."""
    start_ms, end_ms = month_bounds_ms(year_month)
    out: list[str] = []
    cur = start_ms
    while cur <= end_ms:
        d = day_of(cur)
        if until_day is not None and d > until_day:
            break
        out.append(d)
        cur += MS_PER_DAY
    return out


def day_bounds_ms(day: str) -> tuple[int, int]:
    if not _DAY_RE.match(day):
        raise ValueError(f"expected YYYY-MM-DD, got {day!r}")
    start = parse_utc(day)
    return start, start + MS_PER_DAY - 1


# --------------------------------------------------------------------------------------
# funding settlements
# --------------------------------------------------------------------------------------


def nominal_settlement_ms(ts_ms: int, granularity_ms: int = MS_PER_MINUTE) -> int:
    """Round an observed settlement instant to the nearest ``granularity_ms`` (data carries ms jitter)."""
    if granularity_ms <= 0:
        raise ValueError("granularity_ms must be positive")
    return (ts_ms + granularity_ms // 2) // granularity_ms * granularity_ms


@dataclass(frozen=True, slots=True)
class FundingSchedule:
    """Strictly increasing settlement instants read from the funding dataset."""

    settlements_ms: tuple[int, ...]

    def __post_init__(self) -> None:
        for a, b in zip(self.settlements_ms, self.settlements_ms[1:], strict=False):
            if b <= a:
                raise ValueError(f"settlements must be strictly increasing; {a} is followed by {b}")

    @classmethod
    def from_iterable(cls, instants: Iterable[int]) -> FundingSchedule:
        """Sort and validate; duplicates raise (they are a data defect to be flagged upstream)."""
        return cls(tuple(sorted(int(x) for x in instants)))

    def __len__(self) -> int:
        return len(self.settlements_ms)

    def is_settlement(self, ts_ms: int, tolerance_ms: int = 0) -> bool:
        """True when a settlement lies within ``[ts - tolerance, ts + tolerance]``."""
        if tolerance_ms < 0:
            raise ValueError("tolerance_ms must be >= 0")
        i = bisect.bisect_left(self.settlements_ms, ts_ms - tolerance_ms)
        return i < len(self.settlements_ms) and self.settlements_ms[i] <= ts_ms + tolerance_ms

    def settlements_in(self, start_ms: int, end_ms: int) -> tuple[int, ...]:
        """Settlements with ``start <= t <= end`` (both inclusive, matching a bar's ``[open, close]``)."""
        lo = bisect.bisect_left(self.settlements_ms, start_ms)
        hi = bisect.bisect_right(self.settlements_ms, end_ms)
        return self.settlements_ms[lo:hi]

    def next_settlement_after(self, ts_ms: int) -> int | None:
        i = bisect.bisect_right(self.settlements_ms, ts_ms)
        return self.settlements_ms[i] if i < len(self.settlements_ms) else None

    def intervals_ms(self) -> tuple[int, ...]:
        """Observed spacing between consecutive settlements (how the schedule is *read*, never assumed)."""
        return tuple(b - a for a, b in zip(self.settlements_ms, self.settlements_ms[1:], strict=False))


def is_settlement(ts_ms: int, schedule: FundingSchedule | Sequence[int], tolerance_ms: int = 0) -> bool:
    """Plan E-07 helper: ``is_settlement(ts, schedule)`` over a schedule or a plain sorted sequence."""
    if not isinstance(schedule, FundingSchedule):
        schedule = FundingSchedule.from_iterable(schedule)
    return schedule.is_settlement(ts_ms, tolerance_ms)


__all__ = [
    "INTERVAL_MS",
    "MS_PER_DAY",
    "MS_PER_HOUR",
    "MS_PER_MINUTE",
    "MS_PER_SECOND",
    "FundingSchedule",
    "bars_between",
    "ceil_to_interval",
    "close_time_from_open",
    "datetime_to_ms",
    "day_bounds_ms",
    "day_of",
    "days_in_month",
    "expected_open_times",
    "floor_to_interval",
    "format_utc",
    "interval_to_ms",
    "is_aligned",
    "is_settlement",
    "month_bounds_ms",
    "month_of",
    "month_range",
    "ms_to_datetime",
    "nominal_settlement_ms",
    "open_time_from_close",
    "parse_utc",
]
