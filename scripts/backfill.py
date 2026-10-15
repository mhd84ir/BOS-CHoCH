"""Backfill Binance Vision data: raw ZIPs → bronze → silver + quality report (plan task E-09, F.3–F.5).

Usage (from the repository root)::

    uv run python scripts/backfill.py --symbol BTCUSDT --start 2020-02 --end 2026-10 \\
        --dataset klines:1h --dataset markPriceKlines:1h --dataset fundingRate \\
        --report docs/data_quality_report.json

For every month: the monthly ZIP is downloaded with its ``.CHECKSUM`` (cached when the local copy
still verifies); when the monthly file does not exist yet for the current month, the daily ZIPs of
the days before today are used instead (``fundingRate`` has no daily files, so the running month
has no funding until its monthly file appears). Each month becomes one bronze Parquet (verbatim,
typed); the whole dataset is then flagged in one pass (so gaps across month boundaries are seen)
and written to silver, one Parquet per month. The report lists per-month flag counts, missing
months, every file's status and the data-manifest hash of the files read.

``--offline-dir`` serves files from a local directory instead of the network (tests, mirrors).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow `python scripts/backfill.py` from any cwd (virtual uv project)
    sys.path.insert(0, str(ROOT))

from cts.core.time import month_range  # noqa: E402
from cts.data.binance_vision import (  # noqa: E402
    STATUS_MISSING,
    STATUS_OK,
    CsvPayload,
    Dataset,
    DownloadResult,
    Fetcher,
    LocalFetcher,
    Manifest,
    daily_fallback_files,
    download,
    http_fetch,
    monthly_file,
    read_zip_csv,
    utc_now_iso,
)
from cts.data.bronze import bronze_month_path, payloads_to_bronze, write_parquet  # noqa: E402
from cts.data.silver import (  # noqa: E402
    build_silver_funding,
    build_silver_klines,
    quality_report_funding,
    quality_report_klines,
    write_silver_by_month,
)

Logger = Callable[[str], None]


def parse_dataset(text: str) -> tuple[Dataset, str | None]:
    """``"klines:1h"`` → ``(Dataset.KLINES, "1h")``; ``"fundingRate"`` → ``(Dataset.FUNDING_RATE, None)``."""
    name, _, interval = text.partition(":")
    dataset = Dataset(name)
    if dataset == Dataset.FUNDING_RATE:
        if interval:
            raise ValueError("fundingRate takes no interval")
        return dataset, None
    if not interval:
        raise ValueError(f"{name} needs an interval, e.g. {name}:1h")
    return dataset, interval


def _result_dict(res: DownloadResult) -> dict[str, Any]:
    return {
        "file": res.file.filename,
        "status": res.status,
        "sha256": res.sha256,
        "size": res.size,
        "attempts": res.attempts,
        "from_cache": res.from_cache,
        "note": res.note,
    }


def backfill_dataset(
    *,
    symbol: str,
    dataset: Dataset,
    interval: str | None,
    months: Sequence[str],
    data_dir: Path,
    manifest: Manifest,
    fetch: Fetcher,
    today: str,
    force: bool = False,
    log: Logger = print,
) -> dict[str, Any]:
    raw_dir = data_dir / "raw" / "binance_vision" / "futures_um"
    ingested_utc = utc_now_iso()
    files: list[dict[str, Any]] = []
    months_missing: list[str] = []
    months_partial: dict[str, list[str]] = {}
    bronze_frames: list[pl.DataFrame] = []
    sha256s: list[str] = []
    label = f"{symbol} {dataset}" + (f" {interval}" if interval else "")

    for month in months:
        res = download(monthly_file(symbol, dataset, interval, month), raw_dir, manifest, fetch, force=force)
        files.append(_result_dict(res))
        payloads: list[CsvPayload] = []
        if res.status == STATUS_OK and res.path is not None and res.sha256:
            payloads.append(read_zip_csv(res.path))
            sha256s.append(res.sha256)
        elif res.status == STATUS_MISSING and month == today[:7]:
            missing_days: list[str] = []
            for daily in daily_fallback_files(symbol, dataset, interval, month, today):
                dres = download(daily, raw_dir, manifest, fetch, force=force)
                files.append(_result_dict(dres))
                if dres.status == STATUS_OK and dres.path is not None and dres.sha256:
                    payloads.append(read_zip_csv(dres.path))
                    sha256s.append(dres.sha256)
                else:
                    missing_days.append(daily.period)
            if payloads:
                months_partial[month] = missing_days
        if not payloads:
            months_missing.append(month)
            log(f"{label} {month}: no data ({res.status}{': ' + res.note if res.note else ''})")
            continue
        bronze = payloads_to_bronze(
            payloads, symbol=symbol, dataset=dataset, interval=interval, ingested_utc=ingested_utc
        )
        write_parquet(bronze, bronze_month_path(data_dir, symbol, dataset, interval, month))
        bronze_frames.append(bronze)
        log(f"{label} {month}: {bronze.height} rows from {len(payloads)} file(s)")

    report: dict[str, Any] = {
        "symbol": symbol,
        "dataset": str(dataset),
        "interval": interval,
        "months_requested": list(months),
        "months_missing": months_missing,
        "months_from_daily_files": months_partial,
        "files": files,
        "data_manifest_hash": Manifest.data_manifest_hash(sha256s) if sha256s else None,
        "months": [],
        "silver_paths": {},
    }
    if not bronze_frames:
        return report
    bronze_all = pl.concat(bronze_frames)
    if dataset == Dataset.FUNDING_RATE:
        silver = build_silver_funding(bronze_all)
        report["months"] = quality_report_funding(silver)
    else:
        assert interval is not None
        silver = build_silver_klines(bronze_all, interval=interval, flag_zero_volume=dataset == Dataset.KLINES)
        report["months"] = quality_report_klines(silver, interval=interval)
    written = write_silver_by_month(silver, data_dir, symbol=symbol, dataset=dataset, interval=interval)
    report["silver_paths"] = {m: str(p) for m, p in written.items()}
    report["silver_rows"] = silver.height
    log(f"{label}: silver {silver.height} rows in {len(written)} month file(s)")
    return report


def run_backfill(
    *,
    symbol: str,
    months: Sequence[str],
    datasets: Sequence[tuple[Dataset, str | None]],
    data_dir: Path,
    state_dir: Path,
    today: str,
    fetch: Fetcher = http_fetch,
    report_path: Path | None = None,
    force: bool = False,
    log: Logger = print,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "generated_utc": utc_now_iso(),
        "today": today,
        "symbol": symbol,
        "months": [months[0], months[-1]] if months else [],
        "datasets": [],
    }
    with Manifest(state_dir / "manifest.db") as manifest:
        for dataset, interval in datasets:
            report["datasets"].append(
                backfill_dataset(
                    symbol=symbol,
                    dataset=dataset,
                    interval=interval,
                    months=months,
                    data_dir=data_dir,
                    manifest=manifest,
                    fetch=fetch,
                    today=today,
                    force=force,
                    log=log,
                )
            )
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n")
        log(f"report written to {report_path}")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--start", default="2020-02", help="first month, YYYY-MM")
    parser.add_argument("--end", default=None, help="last month, YYYY-MM (default: current month)")
    parser.add_argument(
        "--dataset",
        action="append",
        dest="datasets",
        default=None,
        help="klines:<interval> | markPriceKlines:<interval> | fundingRate (repeatable)",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--state-dir", type=Path, default=Path("state"))
    parser.add_argument("--report", type=Path, default=None, help="where to write data_quality_report.json")
    parser.add_argument("--today", default=None, help="UTC date YYYY-MM-DD (default: now); bounds the daily fallback")
    parser.add_argument("--offline-dir", type=Path, default=None, help="serve ZIPs from this directory, no network")
    parser.add_argument("--force", action="store_true", help="re-download even when the local copy verifies")
    args = parser.parse_args(argv)

    today = args.today or dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    end = args.end or today[:7]
    datasets = [parse_dataset(d) for d in (args.datasets or ["klines:1h", "markPriceKlines:1h", "fundingRate"])]
    fetch: Fetcher = LocalFetcher(args.offline_dir) if args.offline_dir else http_fetch
    run_backfill(
        symbol=args.symbol,
        months=month_range(args.start, end),
        datasets=datasets,
        data_dir=args.data_dir,
        state_dir=args.state_dir,
        today=today,
        fetch=fetch,
        report_path=args.report,
        force=args.force,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
