"""Backfill Binance Vision data: raw ZIPs → bronze → silver + quality report (plan E-09, F.3–F.5; E-42 symbol sets).

Usage (from the repository root)::

    uv run python scripts/backfill.py --symbol BTCUSDT --start 2020-02 --end 2026-10 \\
        --dataset klines:1h --dataset markPriceKlines:1h --dataset fundingRate \\
        --report docs/data_quality_report.json

    # every symbol of the universe file, daily klines, eight download workers, one report per symbol
    uv run python scripts/backfill.py --symbols-file config/symbol_universe.csv --dataset klines:1d \\
        --start 2020-01 --end 2026-09 --workers 8 --report-dir artifacts/backfill_1d --report artifacts/backfill_1d.json

For every month: the monthly ZIP is downloaded with its ``.CHECKSUM`` (cached when the local copy
still verifies); when the monthly file does not exist yet for the current month, the daily ZIPs of
the days before today are used instead (``fundingRate`` has no daily files, so the running month
has no funding until its monthly file appears). Each month becomes one bronze Parquet (verbatim,
typed); the whole dataset is then flagged in one pass (so gaps across month boundaries are seen)
and written to silver, one Parquet per month. The report lists per-month flag counts, missing
months, every file's status and the data-manifest hash of the files read.

Symbol sets (E-42): ``--symbol`` repeats, or ``--symbols-file`` names ``config/symbol_universe.csv``
(every row), a ``universe_screen.json`` (its ``union``) or a text file (one symbol per line). With a
universe file (``--universe``, default ``config/symbol_universe.csv`` when present) each symbol's
month range is clipped to the months the Vision listing has files for, so nothing is requested for
months before a listing or after a delisting. Symbols run on ``--workers`` threads sharing one
manifest; each symbol's full report goes to ``--report-dir/<SYMBOL>.json`` and ``--report`` holds a
compact summary per symbol plus the set-level ``data_set_manifest_hash``.

``--offline-dir`` serves files from a local directory instead of the network (tests, mirrors).

No forward data (E-72): a month whose last day is after the test split's end (``config/splits.json``,
2026-10-15) is refused before anything is fetched, for every symbol and dataset: the command prints one
line ``refused: …`` on stderr and exits 3. So the last month a backfill may name is 2026-09, the 2026-10
monthly files (which hold 2026-10-16 to 10-31) and the default ``--end`` (the current month) are refused,
and ``cts.data.binance_vision.download`` refuses any single file past the boundary as well.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow `python scripts/backfill.py` from any cwd (virtual uv project)
    sys.path.insert(0, str(ROOT))

from cts.backtest.splits import ForwardDataError, require_before_forward  # noqa: E402
from cts.core.time import month_bounds_ms, month_range  # noqa: E402
from cts.data.binance_vision import (  # noqa: E402
    STATUS_MISSING,
    STATUS_OK,
    CsvPayload,
    Dataset,
    DownloadResult,
    Fetcher,
    KeepAliveFetcher,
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
from cts.data.symbol_universe import (  # noqa: E402
    DEFAULT_UNIVERSE_PATH,
    SymbolUniverse,
    UniverseRow,
    read_symbol_list,
    read_universe_csv,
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


def refuse_forward_months(months: Sequence[str]) -> None:
    """Raise :class:`~cts.backtest.splits.ForwardDataError` for the first month whose last day is after the test
    split's end (E-72), before any file of the backfill is fetched."""
    for month in months:
        require_before_forward(*month_bounds_ms(month), what=f"backfill month {month}")


def clip_months(months: Sequence[str], row: UniverseRow | None, dataset: Dataset) -> list[str]:
    """Months the listing has files for (klines/1h months stand in for every kline interval); all when no row.

    An ``active`` row is not clipped at its last listed month: the listing only knows months whose monthly file
    exists, and the running month comes from the daily files (``fundingRate`` has none; its request is one 404).
    """
    if row is None:
        return list(months)
    if dataset == Dataset.FUNDING_RATE:
        first, last = row.funding_first_month, row.funding_last_month
    else:
        first, last = row.klines_1h_first_month, row.klines_1h_last_month
    if first is None or last is None:
        return []
    if row.is_active:
        return [m for m in months if first <= m]
    return [m for m in months if first <= m <= last]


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
    retries: int = 3,
    log: Logger = print,
) -> dict[str, Any]:
    refuse_forward_months(months)  # E-72: before any file is fetched
    raw_dir = data_dir / "raw" / "binance_vision" / "futures_um"
    ingested_utc = utc_now_iso()
    files: list[dict[str, Any]] = []
    months_missing: list[str] = []
    months_partial: dict[str, list[str]] = {}
    bronze_frames: list[pl.DataFrame] = []
    sha256s: list[str] = []
    label = f"{symbol} {dataset}" + (f" {interval}" if interval else "")

    for month in months:
        res = download(
            monthly_file(symbol, dataset, interval, month), raw_dir, manifest, fetch, retries=retries, force=force
        )
        files.append(_result_dict(res))
        payloads: list[CsvPayload] = []
        if res.status == STATUS_OK and res.path is not None and res.sha256:
            payloads.append(read_zip_csv(res.path))
            sha256s.append(res.sha256)
        elif res.status == STATUS_MISSING and month == today[:7]:
            missing_days: list[str] = []
            for daily in daily_fallback_files(symbol, dataset, interval, month, today):
                dres = download(daily, raw_dir, manifest, fetch, retries=retries, force=force)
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


def backfill_symbol(
    *,
    symbol: str,
    months: Sequence[str],
    datasets: Sequence[tuple[Dataset, str | None]],
    data_dir: Path,
    manifest: Manifest,
    fetch: Fetcher,
    today: str,
    row: UniverseRow | None = None,
    force: bool = False,
    retries: int = 3,
    log: Logger = print,
) -> dict[str, Any]:
    """Every dataset of one symbol; the month range is clipped per dataset to the universe row when given."""
    report: dict[str, Any] = {"symbol": symbol, "months": [months[0], months[-1]] if months else [], "datasets": []}
    for dataset, interval in datasets:
        clipped = clip_months(months, row, dataset)
        if not clipped:
            log(f"{symbol} {dataset}{' ' + interval if interval else ''}: no months inside the listing; skipped")
            report["datasets"].append(
                {
                    "symbol": symbol,
                    "dataset": str(dataset),
                    "interval": interval,
                    "months_requested": [],
                    "months_missing": [],
                    "months_from_daily_files": {},
                    "files": [],
                    "data_manifest_hash": None,
                    "months": [],
                    "silver_paths": {},
                }
            )
            continue
        report["datasets"].append(
            backfill_dataset(
                symbol=symbol,
                dataset=dataset,
                interval=interval,
                months=clipped,
                data_dir=data_dir,
                manifest=manifest,
                fetch=fetch,
                today=today,
                force=force,
                retries=retries,
                log=log,
            )
        )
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
    row: UniverseRow | None = None,
) -> dict[str, Any]:
    refuse_forward_months(months)  # E-72: before the manifest is opened
    report: dict[str, Any] = {
        "generated_utc": utc_now_iso(),
        "today": today,
        "symbol": symbol,
        "months": [months[0], months[-1]] if months else [],
        "datasets": [],
    }
    with Manifest(state_dir / "manifest.db") as manifest:
        report["datasets"] = backfill_symbol(
            symbol=symbol,
            months=months,
            datasets=datasets,
            data_dir=data_dir,
            manifest=manifest,
            fetch=fetch,
            today=today,
            row=row,
            force=force,
            log=log,
        )["datasets"]
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n")
        log(f"report written to {report_path}")
    return report


# --------------------------------------------------------------------------------------
# symbol sets (E-42)
# --------------------------------------------------------------------------------------


def summarize_symbol_report(report: dict[str, Any]) -> dict[str, Any]:
    """The per-symbol facts a set-level report keeps: counts, missing months, failures, rows, hashes."""
    out: dict[str, Any] = {"symbol": report["symbol"], "datasets": []}
    for d in report["datasets"]:
        failed = [f["file"] for f in d["files"] if f["status"] not in (STATUS_OK, STATUS_MISSING)]
        months_ok = [m["month"] for m in d["months"]]
        out["datasets"].append(
            {
                "dataset": d["dataset"],
                "interval": d["interval"],
                "months_requested": len(d["months_requested"]),
                "first_month": d["months_requested"][0] if d["months_requested"] else None,
                "last_month": d["months_requested"][-1] if d["months_requested"] else None,
                "months_with_data": len(months_ok),
                "months_missing": d["months_missing"],
                "months_from_daily_files": d["months_from_daily_files"],
                "files_failed": failed,
                "silver_rows": d.get("silver_rows", 0),
                "data_manifest_hash": d["data_manifest_hash"],
            }
        )
    return out


def run_backfill_many(
    *,
    symbols: Sequence[str],
    months: Sequence[str],
    datasets: Sequence[tuple[Dataset, str | None]],
    data_dir: Path,
    state_dir: Path,
    today: str,
    fetch: Fetcher = http_fetch,
    report_path: Path | None = None,
    report_dir: Path | None = None,
    universe: SymbolUniverse | None = None,
    workers: int = 1,
    force: bool = False,
    retries: int = 3,
    log: Logger = print,
) -> dict[str, Any]:
    """Backfill a symbol set on ``workers`` threads: full reports in ``report_dir``, a summary in ``report_path``."""
    if len(set(symbols)) != len(symbols):
        raise ValueError("duplicate symbols in the set")
    refuse_forward_months(months)  # E-72: before any symbol starts
    started = time.monotonic()
    log_lock = threading.Lock()

    def locked_log(msg: str) -> None:
        with log_lock:
            log(msg)

    if report_dir is not None:
        report_dir.mkdir(parents=True, exist_ok=True)

    def one(symbol: str) -> dict[str, Any]:
        row = universe.rows.get(symbol) if universe is not None else None
        try:
            rep = backfill_symbol(
                symbol=symbol,
                months=months,
                datasets=datasets,
                data_dir=data_dir,
                manifest=manifest,
                fetch=fetch,
                today=today,
                row=row,
                force=force,
                retries=retries,
                log=locked_log,
            )
        except Exception as exc:  # one symbol's malformed file must not abort a multi-hour set run
            locked_log(f"{symbol}: FAILED {type(exc).__name__}: {exc}")
            return {"symbol": symbol, "datasets": [], "error": f"{type(exc).__name__}: {exc}"}
        rep["generated_utc"] = utc_now_iso()
        rep["today"] = today
        if report_dir is not None:
            (report_dir / f"{symbol}.json").write_text(json.dumps(rep, indent=1, sort_keys=False) + "\n")
        return summarize_symbol_report(rep)

    summaries: list[dict[str, Any]] = []
    with Manifest(state_dir / "manifest.db") as manifest:
        if workers <= 1:
            for i, symbol in enumerate(symbols, start=1):
                summaries.append(one(symbol))
                locked_log(f"[{i}/{len(symbols)}] {symbol} done")
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for i, summary in enumerate(pool.map(one, symbols), start=1):
                    summaries.append(summary)
                    locked_log(f"[{i}/{len(symbols)}] {summary['symbol']} done")

    per_symbol_hashes: dict[str, str] = {}
    for summary in summaries:
        digests = [d["data_manifest_hash"] for d in summary["datasets"] if d["data_manifest_hash"]]
        if digests:
            per_symbol_hashes[summary["symbol"]] = Manifest.data_manifest_hash(digests)
    report: dict[str, Any] = {
        "generated_utc": utc_now_iso(),
        "today": today,
        "months": [months[0], months[-1]] if months else [],
        "datasets": [f"{d}:{iv}" if iv else str(d) for d, iv in datasets],
        "symbols": list(symbols),
        "workers": workers,
        "retries": retries,
        "wall_s": round(time.monotonic() - started, 1),
        "symbols_with_data": sorted(per_symbol_hashes),
        "symbols_failed": {s["symbol"]: s["error"] for s in summaries if "error" in s},
        "per_symbol_data_manifest_hash": dict(sorted(per_symbol_hashes.items())),
        "data_set_manifest_hash": Manifest.data_set_manifest_hash(per_symbol_hashes) if per_symbol_hashes else None,
        "summaries": summaries,
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=1, sort_keys=False) + "\n")
        log(f"set report written to {report_path}")
    log(
        f"{len(symbols)} symbols in {report['wall_s']} s on {workers} worker(s); "
        f"{len(report['symbols_failed'])} failed with an exception"
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbol", action="append", dest="symbols", default=None, help="repeatable; default BTCUSDT")
    parser.add_argument(
        "--symbols-file", type=Path, default=None, help="universe CSV, universe_screen.json or text list"
    )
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
    parser.add_argument("--report", type=Path, default=None, help="where to write the (set) quality report JSON")
    parser.add_argument("--report-dir", type=Path, default=None, help="per-symbol full reports (symbol sets)")
    parser.add_argument(
        "--universe",
        type=Path,
        default=None,
        help=f"clip each symbol's months to its listing span (default: {DEFAULT_UNIVERSE_PATH.name} when present)",
    )
    parser.add_argument("--no-universe-clip", action="store_true", help="request every month for every symbol")
    parser.add_argument("--workers", type=int, default=1, help="symbols processed concurrently (threads)")
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="download attempts per file (1 s, 2 s, 4 s … backoff on transport errors)",
    )
    parser.add_argument("--today", default=None, help="UTC date YYYY-MM-DD (default: now); bounds the daily fallback")
    parser.add_argument("--offline-dir", type=Path, default=None, help="serve ZIPs from this directory, no network")
    parser.add_argument("--force", action="store_true", help="re-download even when the local copy verifies")
    args = parser.parse_args(argv)

    today = args.today or dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    end = args.end or today[:7]
    datasets = [parse_dataset(d) for d in (args.datasets or ["klines:1h", "markPriceKlines:1h", "fundingRate"])]
    fetch: Fetcher = LocalFetcher(args.offline_dir) if args.offline_dir else KeepAliveFetcher()
    months = month_range(args.start, end)
    try:
        refuse_forward_months(months)  # E-72: before the universe, the manifest or any file is read
    except ForwardDataError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3

    symbols: list[str] = list(args.symbols or [])
    if args.symbols_file is not None:
        symbols += [s for s in read_symbol_list(args.symbols_file) if s not in symbols]
    if not symbols:
        symbols = ["BTCUSDT"]

    universe: SymbolUniverse | None = None
    if not args.no_universe_clip:
        universe_path = args.universe or (DEFAULT_UNIVERSE_PATH if DEFAULT_UNIVERSE_PATH.is_file() else None)
        if universe_path is not None:
            universe = read_universe_csv(universe_path)
            print(f"month ranges clipped to the listing spans of {universe_path} ({len(universe)} symbols)")

    if len(symbols) == 1 and args.report_dir is None:
        run_backfill(
            symbol=symbols[0],
            months=months,
            datasets=datasets,
            data_dir=args.data_dir,
            state_dir=args.state_dir,
            today=today,
            fetch=fetch,
            report_path=args.report,
            force=args.force,
            row=universe.rows.get(symbols[0]) if universe is not None else None,
        )
        return 0
    run_backfill_many(
        symbols=symbols,
        months=months,
        datasets=datasets,
        data_dir=args.data_dir,
        state_dir=args.state_dir,
        today=today,
        fetch=fetch,
        report_path=args.report,
        report_dir=args.report_dir,
        universe=universe,
        workers=max(1, args.workers),
        force=args.force,
        retries=max(1, args.retries),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
