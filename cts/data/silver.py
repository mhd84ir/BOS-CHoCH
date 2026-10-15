"""Silver layer: quality-flagged bars and funding rows, **rows retained** (plan E-09, F.4).

Rules (F.4 items 3–7), each producing a flag, never a dropped or edited row:

* ``invalid_ohlc``  — any price null or ≤ 0, ``high < low``, ``open``/``close`` outside ``[low, high]``,
  negative volume, quote volume or trade count.
* ``duplicate``     — repeated ``open_time_ms``; the row with the largest ``num_trades`` is kept
  unflagged (ties: lowest ``source_file``), the others are flagged.
* ``gap_before``    — first bar after missing bars; ``missing_bars_before`` counts them. Never interpolated.
* ``zero_volume``   — ``volume == 0`` (not evaluated for mark-price klines, which have no volume).
* ``flash_wick``    — the larger wick beyond the body exceeds 3 % of ``close``.

``quality_flag`` is the single primary flag in the precedence order above (``"ok"`` when none);
``quality_flags`` keeps every flag that applies, joined by ``|``. Structural defects that cannot be
"flagged and kept" because they mean the wrong dataset was read — a misaligned ``open_time_ms`` or a
``close_time_ms`` that is not ``open + interval − 1`` — raise :class:`SilverError`.

Funding rows: sorted by ``funding_time_ms``; ``duplicate`` for a repeated instant (first kept),
``invalid_rate`` for a null rate, ``interval_anomaly`` when the spacing between nominal settlement
instants differs from the declared ``funding_interval_hours``. ``nominal_funding_time_ms`` rounds the
observed instant to the minute and ``jitter_ms`` records the difference (real files carry a few ms).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Final

import polars as pl

from cts.core.time import MS_PER_HOUR, MS_PER_MINUTE, interval_to_ms, month_bounds_ms
from cts.data.binance_vision import Dataset
from cts.data.bronze import AMOUNT, PRICE, RATE, layer_dir, write_parquet

KLINE_FLAG_PRECEDENCE: Final[tuple[str, ...]] = ("invalid_ohlc", "duplicate", "gap_before", "flash_wick", "zero_volume")
FUNDING_FLAG_PRECEDENCE: Final[tuple[str, ...]] = ("invalid_rate", "duplicate", "interval_anomaly")
FLASH_WICK_RATIO: Final[float] = 0.03

SILVER_KLINE_SCHEMA: Final[pl.Schema] = pl.Schema(
    {
        "open_time_ms": pl.Int64(),
        "close_time_ms": pl.Int64(),
        "symbol": pl.String(),
        "market_type": pl.String(),
        "dataset": pl.String(),
        "interval": pl.String(),
        "open": PRICE,
        "high": PRICE,
        "low": PRICE,
        "close": PRICE,
        "volume": AMOUNT,
        "quote_volume": AMOUNT,
        "num_trades": pl.Int32(),
        "taker_buy_base_volume": AMOUNT,
        "taker_buy_quote_volume": AMOUNT,
        "quality_flag": pl.String(),
        "quality_flags": pl.String(),
        "missing_bars_before": pl.Int32(),
        "source_file": pl.String(),
        "ingested_utc": pl.String(),
    }
)

SILVER_FUNDING_SCHEMA: Final[pl.Schema] = pl.Schema(
    {
        "funding_time_ms": pl.Int64(),
        "nominal_funding_time_ms": pl.Int64(),
        "jitter_ms": pl.Int32(),
        "symbol": pl.String(),
        "market_type": pl.String(),
        "dataset": pl.String(),
        "funding_interval_hours": pl.Int32(),
        "funding_rate": RATE,
        "interval_from_prev_ms": pl.Int64(),
        "quality_flag": pl.String(),
        "quality_flags": pl.String(),
        "source_file": pl.String(),
        "ingested_utc": pl.String(),
    }
)


class SilverError(ValueError):
    """Structural defect: the frame cannot be what it claims to be."""


def _flags_expr(conditions: Sequence[tuple[str, pl.Expr]]) -> tuple[pl.Expr, pl.Expr]:
    """``(quality_flag, quality_flags)`` from ``[(name, condition), ...]`` in precedence order."""
    parts = [pl.when(cond).then(pl.lit(name)).otherwise(pl.lit(None, dtype=pl.String)) for name, cond in conditions]
    flags_list = pl.concat_list(parts).list.drop_nulls()
    primary = flags_list.list.first().fill_null("ok").alias("quality_flag")
    joined = flags_list.list.join("|").alias("quality_flags")
    return primary, joined


# --------------------------------------------------------------------------------------
# klines
# --------------------------------------------------------------------------------------


def build_silver_klines(bronze: pl.DataFrame, *, interval: str, flag_zero_volume: bool = True) -> pl.DataFrame:
    """Flag a bronze kline frame (any number of months, any file order) and return it sorted."""
    if bronze.is_empty():
        return pl.DataFrame(schema=SILVER_KLINE_SCHEMA)
    step = interval_to_ms(interval)

    wrong_interval = bronze.filter(pl.col("interval") != interval)
    if wrong_interval.height:
        raise SilverError(f"frame carries interval {wrong_interval['interval'][0]!r}, expected {interval!r}")
    misaligned = bronze.filter(pl.col("open_time_ms") % step != 0)
    if misaligned.height:
        raise SilverError(f"{misaligned.height} rows have open_time_ms not aligned to {interval}: {misaligned.row(0)}")
    bad_close = bronze.filter(pl.col("close_time_ms") != pl.col("open_time_ms") + step - 1)
    if bad_close.height:
        raise SilverError(f"{bad_close.height} rows violate close_time = open_time + {step} - 1: {bad_close.row(0)}")

    df = bronze.sort(
        ["open_time_ms", "num_trades", "source_file"], descending=[False, True, False], maintain_order=True
    )

    o, h, lo, c = pl.col("open"), pl.col("high"), pl.col("low"), pl.col("close")
    invalid = (
        o.is_null()
        | h.is_null()
        | lo.is_null()
        | c.is_null()
        | (o <= 0)
        | (h <= 0)
        | (lo <= 0)
        | (c <= 0)
        | (h < lo)
        | (o < lo)
        | (o > h)
        | (c < lo)
        | (c > h)
        | (pl.col("volume") < 0)
        | (pl.col("quote_volume") < 0)
        | (pl.col("num_trades") < 0)
    )
    duplicate = pl.int_range(pl.len()).over("open_time_ms") > 0
    df = df.with_columns(invalid.alias("_invalid"), duplicate.alias("_duplicate"))

    kept = df.filter(~pl.col("_duplicate")).with_columns(
        ((pl.col("open_time_ms") - pl.col("open_time_ms").shift(1)) // step - 1)
        .fill_null(0)
        .cast(pl.Int32)
        .alias("missing_bars_before")
    )
    dups = df.filter(pl.col("_duplicate")).with_columns(pl.lit(0, dtype=pl.Int32).alias("missing_bars_before"))
    df = pl.concat([kept, dups]).sort(
        ["open_time_ms", "_duplicate", "num_trades"], descending=[False, False, True], maintain_order=True
    )

    body_hi = pl.max_horizontal(o, c)
    body_lo = pl.min_horizontal(o, c)
    wick = pl.max_horizontal(h - body_hi, body_lo - lo).cast(pl.Float64)
    flash = (~pl.col("_invalid")) & (wick / c.cast(pl.Float64) > FLASH_WICK_RATIO)
    zero_vol = (~pl.col("_invalid")) & (pl.col("volume") == 0) if flag_zero_volume else pl.lit(False)

    primary, joined = _flags_expr(
        [
            ("invalid_ohlc", pl.col("_invalid")),
            ("duplicate", pl.col("_duplicate")),
            ("gap_before", pl.col("missing_bars_before") > 0),
            ("flash_wick", flash),
            ("zero_volume", zero_vol),
        ]
    )
    out = df.with_columns(primary, joined).select(list(SILVER_KLINE_SCHEMA.names()))
    return out.cast(SILVER_KLINE_SCHEMA)


# --------------------------------------------------------------------------------------
# funding
# --------------------------------------------------------------------------------------


def build_silver_funding(bronze: pl.DataFrame) -> pl.DataFrame:
    if bronze.is_empty():
        return pl.DataFrame(schema=SILVER_FUNDING_SCHEMA)
    df = bronze.sort(["funding_time_ms", "source_file"], maintain_order=True)
    nominal = ((pl.col("funding_time_ms") + MS_PER_MINUTE // 2) // MS_PER_MINUTE * MS_PER_MINUTE).alias(
        "nominal_funding_time_ms"
    )
    df = df.with_columns(
        nominal,
        (pl.int_range(pl.len()).over("funding_time_ms") > 0).alias("_duplicate"),
        pl.col("funding_rate").is_null().alias("_invalid_rate"),
    ).with_columns((pl.col("funding_time_ms") - pl.col("nominal_funding_time_ms")).cast(pl.Int32).alias("jitter_ms"))

    kept = df.filter(~pl.col("_duplicate")).with_columns(
        (pl.col("nominal_funding_time_ms") - pl.col("nominal_funding_time_ms").shift(1)).alias("interval_from_prev_ms")
    )
    dups = df.filter(pl.col("_duplicate")).with_columns(pl.lit(None, dtype=pl.Int64).alias("interval_from_prev_ms"))
    df = pl.concat([kept, dups]).sort(["funding_time_ms", "_duplicate", "source_file"], maintain_order=True)

    declared_ms = pl.col("funding_interval_hours").cast(pl.Int64) * MS_PER_HOUR
    anomaly = (
        pl.col("interval_from_prev_ms").is_not_null()
        & declared_ms.is_not_null()
        & (pl.col("interval_from_prev_ms") != declared_ms)
    )
    primary, joined = _flags_expr(
        [
            ("invalid_rate", pl.col("_invalid_rate")),
            ("duplicate", pl.col("_duplicate")),
            ("interval_anomaly", anomaly),
        ]
    )
    out = df.with_columns(primary, joined).select(list(SILVER_FUNDING_SCHEMA.names()))
    return out.cast(SILVER_FUNDING_SCHEMA)


# --------------------------------------------------------------------------------------
# storage: data/silver/binance/futures_um/<symbol>/<dataset>[/<interval>]/<YYYY-MM>/data.parquet
# --------------------------------------------------------------------------------------


def silver_month_path(data_dir: str | Path, symbol: str, dataset: Dataset, interval: str | None, month: str) -> Path:
    return layer_dir(data_dir, "silver", symbol, dataset, interval) / month / "data.parquet"


def _month_col(time_col: str) -> pl.Expr:
    return pl.from_epoch(pl.col(time_col), time_unit="ms").dt.strftime("%Y-%m").alias("_month")


def write_silver_by_month(
    silver: pl.DataFrame, data_dir: str | Path, *, symbol: str, dataset: Dataset, interval: str | None
) -> dict[str, Path]:
    """Partition by calendar month of the row's time and write one Parquet per month; returns ``{month: path}``."""
    time_col = "funding_time_ms" if dataset == Dataset.FUNDING_RATE else "open_time_ms"
    written: dict[str, Path] = {}
    if silver.is_empty():
        return written
    with_month = silver.with_columns(_month_col(time_col))
    for (month,), part in with_month.group_by("_month", maintain_order=True):
        assert isinstance(month, str)
        path = silver_month_path(data_dir, symbol, dataset, interval, month)
        write_parquet(part.drop("_month"), path)
        written[month] = path
    return written


# --------------------------------------------------------------------------------------
# quality report (plan F.4 item 8)
# --------------------------------------------------------------------------------------


def quality_report_klines(silver: pl.DataFrame, *, interval: str) -> list[dict[str, object]]:
    """Per month: rows, kept bars, expected bars, coverage, flagged share and the count of every flag."""
    if silver.is_empty():
        return []
    step = interval_to_ms(interval)
    report: list[dict[str, object]] = []
    with_month = silver.with_columns(_month_col("open_time_ms"))
    for (month,), part in with_month.group_by("_month", maintain_order=True):
        assert isinstance(month, str)
        start, end = month_bounds_ms(month)
        expected = (end - start + 1) // step
        kept = part.filter(~pl.col("quality_flags").str.contains("duplicate"))
        flagged = kept.filter(pl.col("quality_flag") != "ok").height
        counts = {
            flag: int(part.filter(pl.col("quality_flags").str.split("|").list.contains(flag)).height)
            for flag in KLINE_FLAG_PRECEDENCE
        }
        missing_total = int(kept["missing_bars_before"].sum())
        report.append(
            {
                "month": month,
                "rows": part.height,
                "bars": kept.height,
                "expected_bars": expected,
                "coverage": round(kept.height / expected, 6) if expected else None,
                "flagged_bars": flagged,
                "flagged_share": round(flagged / kept.height, 6) if kept.height else None,
                "missing_bars_inside_month": missing_total,
                "flags": counts,
            }
        )
    return report


def _opt_int(value: object) -> int | None:
    """Narrow a polars scalar aggregate (``int | float | Decimal | None | ...``) to ``int`` or ``None``."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise TypeError(f"expected a numeric aggregate, got {type(value).__name__}")
    return int(value)


def quality_report_funding(silver: pl.DataFrame) -> list[dict[str, object]]:
    if silver.is_empty():
        return []
    report: list[dict[str, object]] = []
    with_month = silver.with_columns(_month_col("funding_time_ms"))
    for (month,), part in with_month.group_by("_month", maintain_order=True):
        assert isinstance(month, str)
        kept = part.filter(~pl.col("quality_flags").str.contains("duplicate"))
        intervals = kept["interval_from_prev_ms"].drop_nulls()
        declared = kept["funding_interval_hours"].drop_nulls().unique().sort().to_list()
        counts = {
            flag: int(part.filter(pl.col("quality_flags").str.split("|").list.contains(flag)).height)
            for flag in FUNDING_FLAG_PRECEDENCE
        }
        report.append(
            {
                "month": month,
                "rows": part.height,
                "settlements": kept.height,
                "declared_interval_hours": declared,
                "observed_interval_ms_min": _opt_int(intervals.min()),
                "observed_interval_ms_max": _opt_int(intervals.max()),
                "max_abs_jitter_ms": _opt_int(kept["jitter_ms"].abs().max()),
                "flags": counts,
            }
        )
    return report


__all__ = [
    "FLASH_WICK_RATIO",
    "FUNDING_FLAG_PRECEDENCE",
    "KLINE_FLAG_PRECEDENCE",
    "SILVER_FUNDING_SCHEMA",
    "SILVER_KLINE_SCHEMA",
    "SilverError",
    "build_silver_funding",
    "build_silver_klines",
    "quality_report_funding",
    "quality_report_klines",
    "silver_month_path",
    "write_silver_by_month",
]
