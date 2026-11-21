"""Volume screen on daily klines → ``config/universe_screen.json`` (E-42 item 2; proposal §3 universe, §4 volume).

**The E-42 screen is a data-selection rule, not a pre-registered parameter** (``docs/DATA_NOTES.md``
§6): it decides which symbols get a full 1h backfill, as a superset of any daily top-30 universe the
H3 pre-registration may fix later. Per symbol and day the measure is

    median of the daily quote volume (USDT) over the trailing 30 calendar days ``(d − 30 d, d]``,
    needing at least ``min_window_obs`` daily bars in that window;

a symbol is a *candidate* on day ``d`` when it has a daily bar on ``d``, at least
``min_history_days`` daily bars up to and including ``d`` (the proposal's "from its 60th day of
data") and a strictly positive measure (Vision keeps publishing zero-volume placeholder bars after a
contract is delisted; those are not a market). The screen records, for every month ``M`` of the
window, the top ``top_n`` candidates by the measure **on the last day of M** (point in time: only
data up to that day), and the union over months. Because a daily rule can pick a symbol between two
month-ends, the screen also keeps every symbol that was in the daily top ``top_n`` on *any* day of
the window; ``union`` is the union of both.

**Not causal, superset only.** The month-end list of month *M* ranks on the last day of *M* with a
window that includes that day (right-closed), so ``months[M]`` is *not* the trading universe of
*M* — nobody may use it as one. It is a superset for the backfill: a causal top-*n* on any day *d*
(measure through *d* − 1) is contained in the screen's daily top-``top_n`` of day *d* − 1 with the
same measure for ``n <= top_n``, and that daily pass feeds ``union``. The H3 trading universe must
be rebuilt causally per day in the harness from the daily data; :func:`causal_daily_top` is that
rule for tests and checks, and ``months_causal[M]`` (the ranking on the last day of *M* − 1) is the
causal month view, available from the second month of the window.

**Perpetuals only.** Settled histories (``kind = settled`` in the universe file) have no funding
data and are archives of a contract's earlier life, so they are never candidates; the screen takes
``kinds = (perpetual,)`` from the universe file.

Only daily bars whose open time lies inside the window are read, so the screen never looks at the
test split (``2025-06-01`` onwards) as long as the window ends in 2025-05; this module asserts it.
Rows flagged ``duplicate`` are dropped (the retained copy stays); other flags are kept — a flagged
day still traded.

**No forward data (E-73).** A screen window, an end month or a read whose end is after the test split's end
(``config/splits.json``, 2026-10-15) raises :class:`~cts.backtest.splits.ForwardDataError` before any file is listed
or read, so the last end month a screen may name is 2026-09. Until E-73 nothing here asked: an end month of 2026-10 or
later listed and read the month files that hold bars after 2026-10-15, and :class:`ScreenError` saw only bars past
the window it was given.

**Never the test split (E-74).** The screen selects the symbols strategies trade, so a test-split bar read here is
look-ahead into the test split. A screen window, an end month or a read's end that touches the test split
(``config/splits.json``, 2025-06-01 → 2026-10-15) raises :class:`~cts.backtest.splits.LockedTestSplitError` before any
file is listed or read, by the loader's rule (:func:`~cts.backtest.splits.check_test_unlock`): the screen passes no
unlock, because it is not a trial and the single opening belongs to a registered trial of a frozen, undecided family,
so the lock refuses it every time (:func:`require_outside_test_split`). The forward refusal of E-73 comes first and
keeps its words. Until E-74 the screen asked nothing: a window that ended in 2025-06 to 2026-09 read test-split bars,
and the sentence above that this module asserts it was not enforced. The committed screen's window ends in 2025-05.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import polars as pl

from cts.backtest.splits import LockedTestSplitError, Splits, check_test_unlock, require_before_forward
from cts.core.time import MS_PER_DAY, format_utc, month_bounds_ms
from cts.data.binance_vision import Dataset
from cts.data.bronze import layer_dir

DEFAULT_SCREEN_PATH: Final[Path] = Path(__file__).resolve().parents[2] / "config" / "universe_screen.json"
SCREEN_RULE_ID: Final[str] = "E-42 volume screen v1 (data selection; not a pre-registered parameter)"
SCREEN_KINDS: Final[tuple[str, ...]] = ("perpetual",)
CAUSALITY_NOTE: Final[str] = (
    "month-end lists use data through the month's last day (right-closed window): backfill superset only, never the "
    "trading universe of that month; the H3 trading universe must be rebuilt causally per day in the harness from the "
    "daily data (cts.data.universe_screen.causal_daily_top). months_causal[M] is the ranking on the last day of M-1."
)


@dataclass(frozen=True, slots=True)
class ScreenParams:
    top_n: int = 40
    trailing_days: int = 30
    min_history_days: int = 60
    min_window_obs: int = 20
    start_month: str = "2020-02"
    end_month: str = "2025-05"

    def __post_init__(self) -> None:
        if self.top_n <= 0 or self.trailing_days <= 0 or self.min_history_days <= 0 or self.min_window_obs <= 0:
            raise ValueError("screen parameters must be positive")
        if self.min_window_obs > self.trailing_days:
            raise ValueError("min_window_obs cannot exceed trailing_days")
        if self.end_month < self.start_month:
            raise ValueError("end_month precedes start_month")

    @property
    def window_ms(self) -> tuple[int, int]:
        return month_bounds_ms(self.start_month)[0], month_bounds_ms(self.end_month)[1]

    def as_dict(self) -> dict[str, Any]:
        return {
            "top_n": self.top_n,
            "trailing_days": self.trailing_days,
            "min_history_days": self.min_history_days,
            "min_window_obs": self.min_window_obs,
            "window": [self.start_month, self.end_month],
        }


class ScreenError(RuntimeError):
    """The daily data does not support the screen (wrong interval, bars past the window, …)."""


def require_outside_test_split(start_ms: int, end_ms: int, *, what: str) -> None:
    """Raise :class:`~cts.backtest.splits.LockedTestSplitError` if ``[start_ms, end_ms]`` touches the test split (E-74).

    The splits are the committed ``config/splits.json``, read at each call. The loader's rule decides: the screen asks
    :func:`~cts.backtest.splits.check_test_unlock` with no unlock and no marker, so it always refuses, and a lock that
    admitted the screen would be refused all the same (fail closed). Callers ask it after the forward refusal of E-73.
    """
    test = Splits.load().test
    if not test.overlaps(start_ms, end_ms):
        return
    try:
        check_test_unlock(False, write_marker=False)  # the loader's rule with no unlock: it refuses
    except LockedTestSplitError as exc:
        lock = str(exc)
    else:
        lock = "it admitted a screen, which never unlocks"
    raise LockedTestSplitError(
        f"the {what} {format_utc(start_ms)} → {format_utc(end_ms)} touches the test split ({format_utc(test.start_ms)} "
        f"→ {format_utc(test.end_ms)}, config/splits.json): the universe screen selects the symbols strategies trade, "
        "so a test-split bar read here is look-ahead into the test split, and the universe screen has no unlock (no "
        f"--unlock-test; E-74); the lock says: {lock}"
    )


# --------------------------------------------------------------------------------------
# daily measure per symbol
# --------------------------------------------------------------------------------------


def daily_silver_paths(data_dir: str | Path, symbol: str, *, end_month: str) -> list[Path]:
    """Month files of ``klines/1d`` up to ``end_month`` inclusive (never a later month: the test-split guard).

    An ``end_month`` whose last day is after the test split's end raises
    :class:`~cts.backtest.splits.ForwardDataError` before the directory is listed (E-73), and one whose month touches
    the test split :class:`~cts.backtest.splits.LockedTestSplitError` after it (E-74).
    """
    require_before_forward(*month_bounds_ms(end_month), what=f"universe screen month {end_month}")
    require_outside_test_split(*month_bounds_ms(end_month), what=f"universe screen month {end_month}")
    base = layer_dir(data_dir, "silver", symbol, Dataset.KLINES, "1d")
    if not base.is_dir():
        return []
    return [base / m / "data.parquet" for m in sorted(p.name for p in base.iterdir()) if m <= end_month]


def load_daily_quote_volume(paths: Sequence[Path], *, symbol: str, end_ms: int) -> pl.DataFrame:
    """``(symbol, day, quote_volume)`` from silver daily files, duplicates dropped, strictly inside ``end_ms``.

    An ``end_ms`` after the test split's end raises :class:`~cts.backtest.splits.ForwardDataError` before any file is
    read (E-73), and one inside the test split :class:`~cts.backtest.splits.LockedTestSplitError` after it (E-74).
    """
    require_before_forward(end_ms, end_ms, what=f"daily read of {symbol} ending")
    require_outside_test_split(end_ms, end_ms, what=f"daily read of {symbol} ending")
    if not paths:
        return pl.DataFrame(schema={"symbol": pl.String, "day": pl.Date, "quote_volume": pl.Float64})
    lf = pl.scan_parquet([str(p) for p in paths]).filter(~pl.col("quality_flags").str.contains("duplicate"))
    df = (
        lf.select(
            pl.col("open_time_ms"),
            pl.col("interval"),
            pl.col("quote_volume").cast(pl.Float64).alias("quote_volume"),
        )
        .sort("open_time_ms")
        .collect()
    )
    if df.is_empty():
        return pl.DataFrame(schema={"symbol": pl.String, "day": pl.Date, "quote_volume": pl.Float64})
    bad = df.filter(pl.col("interval") != "1d")
    if bad.height:
        raise ScreenError(f"{symbol}: {bad.height} rows are not 1d bars")
    last_open = df.select(pl.col("open_time_ms").max()).item()
    if int(last_open) > end_ms:
        raise ScreenError(f"{symbol}: daily bars after the screen window were read; refusing (test-split guard)")
    if int((df["open_time_ms"] % MS_PER_DAY != 0).sum()):
        raise ScreenError(f"{symbol}: daily bars not aligned to UTC midnight")
    return df.select(
        pl.lit(symbol).alias("symbol"),
        pl.from_epoch(pl.col("open_time_ms"), time_unit="ms").dt.date().alias("day"),
        pl.col("quote_volume"),
    )


def trailing_measure(daily: pl.DataFrame, params: ScreenParams) -> pl.DataFrame:
    """Add ``median_qv`` (trailing-window median), ``window_obs`` and ``history_days`` per row of one symbol."""
    if daily.is_empty():
        return daily.with_columns(
            pl.lit(None, dtype=pl.Float64).alias("median_qv"),
            pl.lit(0, dtype=pl.UInt32).alias("window_obs"),
            pl.lit(0, dtype=pl.UInt32).alias("history_days"),
        )
    df = daily.sort("day")
    rolled = df.rolling(index_column="day", period=f"{params.trailing_days}d").agg(
        pl.col("quote_volume").median().alias("median_qv"), pl.len().alias("window_obs")
    )
    out = df.join(rolled, on="day", how="left").with_columns(
        pl.int_range(1, pl.len() + 1, dtype=pl.UInt32).alias("history_days")
    )
    return out.with_columns(
        pl.when(pl.col("window_obs") >= params.min_window_obs).then(pl.col("median_qv")).otherwise(None)
    )


def symbol_measures(
    data_dir: str | Path, symbols: Iterable[str], params: ScreenParams
) -> tuple[pl.DataFrame, dict[str, int]]:
    """Long frame of every symbol's daily measure inside the window, and the number of daily bars read per symbol.

    A window that ends after the test split's end raises :class:`~cts.backtest.splits.ForwardDataError` before any
    symbol is read (E-73), and one that touches the test split raises
    :class:`~cts.backtest.splits.LockedTestSplitError` after it, before any file is listed (E-74).
    """
    start_ms, end_ms = params.window_ms
    require_before_forward(start_ms, end_ms, what="universe screen window")
    require_outside_test_split(start_ms, end_ms, what="universe screen window")
    frames: list[pl.DataFrame] = []
    bars_read: dict[str, int] = {}
    for symbol in symbols:
        paths = daily_silver_paths(data_dir, symbol, end_month=params.end_month)
        daily = load_daily_quote_volume(paths, symbol=symbol, end_ms=end_ms)
        bars_read[symbol] = daily.height
        if daily.is_empty():
            continue
        frames.append(trailing_measure(daily, params))
    if not frames:
        raise ScreenError("no daily data for any symbol")
    long = pl.concat(frames)
    start_day = dt.datetime.fromtimestamp(start_ms / 1000, tz=dt.UTC).date()
    return long.filter(pl.col("day") >= start_day), bars_read


# --------------------------------------------------------------------------------------
# the screen
# --------------------------------------------------------------------------------------


def _month_days(start_month: str, end_month: str) -> list[tuple[str, dt.date]]:
    """``(YYYY-MM, last calendar day)`` for every month of the window."""
    out: list[tuple[str, dt.date]] = []
    y, m = int(start_month[:4]), int(start_month[5:7])
    while f"{y:04d}-{m:02d}" <= end_month:
        last = dt.datetime.fromtimestamp(month_bounds_ms(f"{y:04d}-{m:02d}")[1] // 1000, tz=dt.UTC).date()
        out.append((f"{y:04d}-{m:02d}", last))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def rank_candidates(long: pl.DataFrame, params: ScreenParams) -> pl.DataFrame:
    """Candidates with their daily rank by ``median_qv`` (1 = largest; ties by symbol name, deterministic)."""
    candidates = long.filter(
        (pl.col("history_days") >= params.min_history_days)
        & pl.col("median_qv").is_not_null()
        & (pl.col("median_qv") > 0)
    ).sort(["day", "median_qv", "symbol"], descending=[False, True, False])
    return candidates.with_columns(pl.int_range(1, pl.len() + 1, dtype=pl.UInt32).over("day").alias("rank"))


def causal_daily_top(ranked: pl.DataFrame, n: int) -> dict[dt.date, list[str]]:
    """The causal daily universe rule: on day ``d`` the top ``n`` candidates by the measure **as of d − 1**.

    ``ranked`` is :func:`rank_candidates`'s frame (one row per candidate and day, with ``rank``). Day ``d`` gets
    the symbols ranked 1 … ``n`` on the previous calendar day; days whose previous day has no candidates (the
    first day of the window, or a day without data) get no entry. This is the rule the harness has to apply
    per day; the screen's ``union`` must contain every symbol it ever returns (tested).
    """
    out: dict[dt.date, list[str]] = {}
    top = ranked.filter(pl.col("rank") <= n).sort(["day", "rank"])
    for (day,), part in top.group_by("day", maintain_order=True):
        assert isinstance(day, dt.date)
        out[day + dt.timedelta(days=1)] = part["symbol"].to_list()
    return out


def build_screen(
    ranked: pl.DataFrame, params: ScreenParams, *, bars_read: Mapping[str, int], generated_utc: str, source: str
) -> dict[str, Any]:
    """The JSON document: per-month top-N at month-end, candidate counts, daily extras, union, causality note."""
    months: dict[str, list[dict[str, Any]]] = {}
    candidates_by_month: dict[str, int] = {}
    for month, last_day in _month_days(params.start_month, params.end_month):
        day_rows = ranked.filter(pl.col("day") == last_day)
        candidates_by_month[month] = day_rows.height
        top = day_rows.filter(pl.col("rank") <= params.top_n).sort("rank")
        months[month] = [
            {
                "symbol": str(r["symbol"]),
                "rank": int(r["rank"]),
                "median_30d_quote_volume": round(float(r["median_qv"]), 2),
                "history_days": int(r["history_days"]),
            }
            for r in top.iter_rows(named=True)
        ]
    month_keys = list(months)
    months_causal = {m: months[prev] for prev, m in zip(month_keys, month_keys[1:], strict=False)}
    union_month_end = sorted({e["symbol"] for rows in months.values() for e in rows})
    daily_top = ranked.filter(pl.col("rank") <= params.top_n)
    ever_daily = sorted(set(daily_top["symbol"].unique().to_list()))
    daily_extra = sorted(set(ever_daily) - set(union_month_end))
    first_seen: dict[str, str] = {}
    for r in (
        daily_top.sort("day").select("symbol", "day").unique(subset=["symbol"], keep="first").iter_rows(named=True)
    ):
        first_seen[str(r["symbol"])] = r["day"].isoformat()
    return {
        "rule_id": SCREEN_RULE_ID,
        "rule": (
            "per symbol and day: median daily quote volume (USDT) over the trailing 30 calendar days with >= "
            f"{params.min_window_obs} daily bars in the window; candidate when >= {params.min_history_days} daily bars "
            f"exist up to that day and the median is > 0; per month the top {params.top_n} candidates on the "
            "month's last day (right-closed: NOT the trading universe of that month, see 'causality'); "
            f"'daily_extra' = symbols in the daily top {params.top_n} on some day but never at a month-end; "
            "union = month-end union + daily_extra. Perpetuals only (settled histories are never candidates). "
            "Data: Binance Vision klines/1d silver, duplicates dropped."
        ),
        "causality": CAUSALITY_NOTE,
        "generated_utc": generated_utc,
        "source": source,
        "params": {**params.as_dict(), "kinds": list(SCREEN_KINDS)},
        "symbols_read": len(bars_read),
        "symbols_with_daily_bars": sum(1 for n in bars_read.values() if n),
        "candidates_by_month": candidates_by_month,
        "months": months,
        "months_causal": months_causal,
        "union_month_end": union_month_end,
        "daily_extra": daily_extra,
        "first_day_in_daily_top": {s: first_seen[s] for s in sorted(first_seen)},
        "union": sorted(set(union_month_end) | set(daily_extra)),
    }


def read_screen(path: str | Path = DEFAULT_SCREEN_PATH) -> dict[str, Any]:
    import json

    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "union" not in doc or "months" not in doc:
        raise ScreenError(f"{path}: not a universe screen document")
    return doc


__all__ = [
    "CAUSALITY_NOTE",
    "DEFAULT_SCREEN_PATH",
    "SCREEN_KINDS",
    "SCREEN_RULE_ID",
    "ScreenError",
    "ScreenParams",
    "build_screen",
    "causal_daily_top",
    "daily_silver_paths",
    "load_daily_quote_volume",
    "rank_candidates",
    "read_screen",
    "require_outside_test_split",
    "symbol_measures",
    "trailing_measure",
]
