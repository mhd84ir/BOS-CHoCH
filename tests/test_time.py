"""Timestamp conventions (plan task E-07, matrix row "Timestamp conventions").

``close_time = open_time + interval − 1 ms``; settlement detection is read from
the data, including the millisecond jitter real funding files carry.
"""

from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cts.core.time import (
    INTERVAL_MS,
    MS_PER_HOUR,
    FundingSchedule,
    bars_between,
    ceil_to_interval,
    close_time_from_open,
    datetime_to_ms,
    day_bounds_ms,
    days_in_month,
    expected_open_times,
    floor_to_interval,
    format_utc,
    interval_to_ms,
    is_aligned,
    is_settlement,
    month_bounds_ms,
    month_of,
    month_range,
    ms_to_datetime,
    nominal_settlement_ms,
    open_time_from_close,
    parse_utc,
)

MS = st.integers(min_value=0, max_value=4_102_444_800_000)
INTERVALS = st.sampled_from(sorted(INTERVAL_MS))


@given(MS, INTERVALS)
def test_close_time_is_open_plus_interval_minus_one(open_ms: int, interval: str) -> None:
    close = close_time_from_open(open_ms, interval)
    assert close == open_ms + interval_to_ms(interval) - 1
    assert open_time_from_close(close, interval) == open_ms


def test_binance_example() -> None:
    # first 1h bar of BTCUSDT-1h-2020-02.csv: 1580515200000 ... 1580518799999
    assert close_time_from_open(1_580_515_200_000, "1h") == 1_580_518_799_999
    assert format_utc(1_580_515_200_000) == "2020-02-01T00:00:00.000Z"
    assert format_utc(1_580_518_799_999) == "2020-02-01T00:59:59.999Z"


def test_unknown_interval() -> None:
    with pytest.raises(ValueError, match="unknown interval"):
        interval_to_ms("7h")


@given(MS, INTERVALS)
def test_floor_and_ceil(ts: int, interval: str) -> None:
    step = interval_to_ms(interval)
    lo, hi = floor_to_interval(ts, interval), ceil_to_interval(ts, interval)
    assert lo <= ts <= hi and lo % step == 0 and hi % step == 0
    assert hi - lo in (0, step)
    assert is_aligned(lo, interval) and is_aligned(hi, interval)
    assert (hi == lo) == is_aligned(ts, interval)


@given(st.integers(min_value=0, max_value=10_000), st.integers(min_value=0, max_value=10_000), INTERVALS)
def test_expected_open_times_and_bars_between(a: int, n: int, interval: str) -> None:
    step = interval_to_ms(interval)
    first, last = a * step, (a + n) * step
    seq = expected_open_times(first, last, interval)
    assert len(seq) == n + 1
    assert seq[0] == first and seq[-1] == last
    assert bars_between(first, last, interval) == n


def test_expected_open_times_rejects_misaligned_and_handles_reversed() -> None:
    with pytest.raises(ValueError):
        expected_open_times(1, MS_PER_HOUR, "1h")
    assert len(expected_open_times(MS_PER_HOUR, 0, "1h")) == 0
    with pytest.raises(ValueError):
        bars_between(0, MS_PER_HOUR + 1, "1h")


@given(MS)
def test_format_parse_roundtrip(ts: int) -> None:
    assert parse_utc(format_utc(ts)) == ts
    assert datetime_to_ms(ms_to_datetime(ts)) == ts


def test_parse_utc_forms() -> None:
    assert parse_utc("2024-02-01") == 1_706_745_600_000
    assert parse_utc("2024-02-01T00:00:00Z") == 1_706_745_600_000
    assert parse_utc("2024-02-01T00:00:00.000+00:00") == 1_706_745_600_000
    assert parse_utc("2024-02-01T02:00:00+02:00") == 1_706_745_600_000
    assert parse_utc("2025-05-31T23:59:59.999Z") == 1_748_735_999_999
    with pytest.raises(ValueError):
        parse_utc("yesterday")
    with pytest.raises(ValueError, match="naive"):
        datetime_to_ms(dt.datetime(2024, 2, 1))


def test_month_helpers() -> None:
    assert month_range("2020-02", "2020-04") == ["2020-02", "2020-03", "2020-04"]
    assert month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert month_range("2026-03", "2026-02") == []
    start, end = month_bounds_ms("2020-02")
    assert format_utc(start) == "2020-02-01T00:00:00.000Z"
    assert format_utc(end) == "2020-02-29T23:59:59.999Z"
    start, end = month_bounds_ms("2025-12")
    assert format_utc(end) == "2025-12-31T23:59:59.999Z"
    assert month_of(start) == "2025-12"
    assert days_in_month("2024-02") == [f"2024-02-{d:02d}" for d in range(1, 30)]
    assert days_in_month("2026-10", until_day="2026-10-03") == ["2026-10-01", "2026-10-02", "2026-10-03"]
    assert day_bounds_ms("2026-10-14") == (1_791_936_000_000, 1_792_022_399_999)
    with pytest.raises(ValueError):
        month_bounds_ms("2020/02")


class TestFundingSchedule:
    # real BTCUSDT settlements (2026-09): nominal 8h schedule with ms jitter on some instants
    RAW = (1_788_220_800_005, 1_788_249_600_000, 1_788_278_400_000, 1_788_307_200_002)

    def test_schedule_is_read_from_data_not_assumed(self) -> None:
        s = FundingSchedule.from_iterable(reversed(self.RAW))
        assert s.settlements_ms == self.RAW
        assert s.intervals_ms() == (28_799_995, 28_800_000, 28_800_002)
        four_hourly = FundingSchedule.from_iterable(range(0, 5 * 14_400_000, 14_400_000))
        assert set(four_hourly.intervals_ms()) == {14_400_000}

    def test_duplicates_rejected(self) -> None:
        with pytest.raises(ValueError, match="strictly increasing"):
            FundingSchedule.from_iterable([1, 2, 2, 3])

    def test_is_settlement_exact_and_with_tolerance(self) -> None:
        s = FundingSchedule.from_iterable(self.RAW)
        assert s.is_settlement(1_788_249_600_000)
        assert not s.is_settlement(1_788_220_800_000)  # the data says ...005, not ...000
        assert s.is_settlement(1_788_220_800_000, tolerance_ms=10)
        assert is_settlement(1_788_220_800_005, self.RAW)
        assert not is_settlement(1_788_220_800_006, list(self.RAW))
        with pytest.raises(ValueError):
            s.is_settlement(0, tolerance_ms=-1)

    def test_settlements_in_bar_window(self) -> None:
        s = FundingSchedule.from_iterable(self.RAW)
        bar_open = floor_to_interval(1_788_220_800_005, "1h")
        assert s.settlements_in(bar_open, close_time_from_open(bar_open, "1h")) == (1_788_220_800_005,)
        prev_open = bar_open - MS_PER_HOUR
        assert s.settlements_in(prev_open, close_time_from_open(prev_open, "1h")) == ()
        assert s.settlements_in(0, 10**13) == self.RAW
        assert s.next_settlement_after(1_788_220_800_005) == 1_788_249_600_000
        assert s.next_settlement_after(self.RAW[-1]) is None
        assert len(s) == 4

    @given(st.lists(MS, min_size=1, unique=True), MS)
    def test_membership_matches_set_semantics(self, instants: list[int], probe: int) -> None:
        s = FundingSchedule.from_iterable(instants)
        assert s.is_settlement(probe) == (probe in set(instants))

    def test_nominal_settlement_rounds_jitter_to_the_minute(self) -> None:
        assert nominal_settlement_ms(1_788_220_800_005) == 1_788_220_800_000
        assert nominal_settlement_ms(1_790_784_000_002) == 1_790_784_000_000
        assert nominal_settlement_ms(1_788_220_799_990) == 1_788_220_800_000
        with pytest.raises(ValueError):
            nominal_settlement_ms(1, granularity_ms=0)
