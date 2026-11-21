"""Aggregate per-symbol backfill reports of a symbol set into ``docs/data_quality_report_universe.json`` (E-42 item 3).

Usage (from the repository root)::

    uv run python scripts/aggregate_quality_report.py --report-dir artifacts/backfill_1h \\
        --set-report artifacts/backfill_1h.json --symbols-file config/universe_screen.json \\
        --out docs/data_quality_report_universe.json

Per symbol and dataset: months requested / with data / missing, failed files, silver rows, flag totals
(per flag, over all months), gaps (``gap_before`` bars and missing bars inside months), coverage, the
first and last bar read from silver, sizes on disk (raw ZIPs, bronze and silver Parquet). Set level:
totals, symbols with failed files, symbols with missing months other than the running month, symbols
whose mark-price klines start later than their klines, symbols with gaps, the symbols with the largest
flagged share, and the set-level ``data_set_manifest_hash`` of the run.

No forward data (E-73): the script reads the first and last bar of each dataset from silver without the loader, and
the backfill reports count every month they name. So a month whose last day is after the test split's end
(``config/splits.json``, 2026-10-15) is refused, before any silver file is read: a month a report or the set report
names, and a silver or bronze month directory, by its name. The command prints one line ``refused: …`` on stderr,
writes nothing and exits 3. A report of a backfill that reached 2026-10 is therefore refused as it stands: its
statistics include bars after the boundary, and the committed ``docs/data_quality_report_universe.json`` built from
one (2026-10-18) is left as it was committed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.backtest.splits import ForwardDataError, require_before_forward  # noqa: E402
from cts.core.time import format_utc, month_bounds_ms  # noqa: E402
from cts.data.binance_vision import Dataset, utc_now_iso  # noqa: E402
from cts.data.bronze import layer_dir  # noqa: E402
from cts.data.silver import FUNDING_FLAG_PRECEDENCE, KLINE_FLAG_PRECEDENCE  # noqa: E402
from cts.data.symbol_universe import read_symbol_list  # noqa: E402

KLINE_SETS = (Dataset.KLINES, Dataset.MARK_PRICE_KLINES)


def _dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.is_dir() else 0


def _first_last(paths: list[Path], time_col: str, end_col: str) -> tuple[int | None, int | None]:
    if not paths:
        return None, None
    first = pl.scan_parquet(str(paths[0])).select(pl.col(time_col).min()).collect().item()
    last = pl.scan_parquet(str(paths[-1])).select(pl.col(end_col).max()).collect().item()
    return (int(first) if first is not None else None), (int(last) if last is not None else None)


def refuse_forward_months(symbol: str, d: dict[str, Any], data_dir: Path) -> None:
    """Raise :class:`~cts.backtest.splits.ForwardDataError` for the first month past the test split's end that a
    dataset's report names or whose silver or bronze directory exists, by its name and before any file is read
    (E-73)."""
    dataset = Dataset(d["dataset"])
    interval = d["interval"]
    label = f"{symbol} {dataset}" + (f" {interval}" if interval else "")
    named = [*d["months_requested"], *(m["month"] for m in d["months"]), *d["months_missing"]]
    for month in named:
        require_before_forward(*month_bounds_ms(month), what=f"report month {month} of {label}")
    for layer in ("silver", "bronze"):
        for path in sorted(layer_dir(data_dir, layer, symbol, dataset, interval).glob("*/data.parquet")):
            month = path.parent.name
            require_before_forward(*month_bounds_ms(month), what=f"{layer} month {month} of {label}")


def summarize_dataset(symbol: str, d: dict[str, Any], data_dir: Path, today_month: str) -> dict[str, Any]:
    refuse_forward_months(symbol, d, data_dir)
    dataset = Dataset(d["dataset"])
    interval = d["interval"]
    silver_dir = layer_dir(data_dir, "silver", symbol, dataset, interval)
    month_paths = sorted(silver_dir.glob("*/data.parquet"))
    flags = FUNDING_FLAG_PRECEDENCE if dataset == Dataset.FUNDING_RATE else KLINE_FLAG_PRECEDENCE
    totals = {f: 0 for f in flags}
    bars = expected = missing_inside = gap_months = 0
    flagged_months_over_1pct: list[str] = []
    for m in d["months"]:
        for f in flags:
            totals[f] += int(m["flags"].get(f, 0))
        if dataset == Dataset.FUNDING_RATE:
            bars += int(m["settlements"])
        else:
            bars += int(m["bars"])
            expected += int(m["expected_bars"])
            missing_inside += int(m["missing_bars_inside_month"])
            if int(m["flags"].get("gap_before", 0)):
                gap_months += 1
            share = m.get("flagged_share")
            if share is not None and float(share) > 0.01:
                flagged_months_over_1pct.append(m["month"])
    if dataset == Dataset.FUNDING_RATE:
        first, last = _first_last(month_paths, "funding_time_ms", "funding_time_ms")
    else:
        first, last = _first_last(month_paths, "open_time_ms", "close_time_ms")
    failed = [f["file"] for f in d["files"] if f["status"] not in ("ok", "missing")]
    missing = [m for m in d["months_missing"] if m != today_month]
    out: dict[str, Any] = {
        "dataset": str(dataset),
        "interval": interval,
        "months_requested": len(d["months_requested"]),
        "first_month_requested": d["months_requested"][0] if d["months_requested"] else None,
        "last_month_requested": d["months_requested"][-1] if d["months_requested"] else None,
        "months_with_data": len(d["months"]),
        "months_missing": missing,
        "running_month_missing": today_month in d["months_missing"],
        "months_from_daily_files": d.get("months_from_daily_files", {}),
        "files_failed": failed,
        "silver_rows": int(d.get("silver_rows", 0)),
        "rows": bars,
        "flags": totals,
        "first_utc": format_utc(first) if first is not None else None,
        "last_utc": format_utc(last) if last is not None else None,
        "raw_bytes": _dir_size(
            data_dir
            / "raw"
            / "binance_vision"
            / "futures_um"
            / symbol
            / (f"{dataset}/{interval}" if interval else str(dataset))
        ),
        "bronze_bytes": _dir_size(layer_dir(data_dir, "bronze", symbol, dataset, interval)),
        "silver_bytes": _dir_size(silver_dir),
    }
    if dataset != Dataset.FUNDING_RATE:
        out["expected_bars"] = expected
        out["coverage"] = round(bars / expected, 6) if expected else None
        out["missing_bars_inside_months"] = missing_inside
        out["months_with_gaps"] = gap_months
        out["flagged_share"] = round(sum(totals[f] for f in flags if f != "duplicate") / bars, 6) if bars else None
        out["months_flagged_over_1pct"] = flagged_months_over_1pct
    return out


def aggregate(
    report_dir: Path, symbols: Sequence[str], data_dir: Path, set_report: dict[str, Any] | None
) -> dict[str, Any]:
    today = str(set_report.get("today", "")) if set_report else ""
    today_month = today[:7]
    for month in set_report.get("months", []) if set_report else []:  # E-73: before any report or file is read
        require_before_forward(*month_bounds_ms(month), what=f"set report month {month}")
    reports: dict[str, dict[str, Any]] = {}
    missing_reports: list[str] = []
    for symbol in symbols:
        path = report_dir / f"{symbol}.json"
        if not path.is_file():
            missing_reports.append(symbol)
            continue
        reports[symbol] = json.loads(path.read_text())
        for d in reports[symbol]["datasets"]:  # E-73: every symbol's months, before any silver file is read
            refuse_forward_months(symbol, d, data_dir)
    per_symbol: dict[str, Any] = {}
    for symbol, rep in reports.items():
        per_symbol[symbol] = {
            "datasets": {
                (f"{d['dataset']}:{d['interval']}" if d["interval"] else d["dataset"]): summarize_dataset(
                    symbol, d, data_dir, today_month
                )
                for d in rep["datasets"]
            }
        }

    def ds(symbol: str, key: str) -> dict[str, Any] | None:
        found = per_symbol[symbol]["datasets"].get(key)
        return dict(found) if isinstance(found, dict) else None

    kl, mk, fr = "klines:1h", "markPriceKlines:1h", "fundingRate"
    mark_later: dict[str, dict[str, Any]] = {}
    failures: dict[str, list[str]] = {}
    missing_months: dict[str, dict[str, list[str]]] = {}
    gaps: dict[str, dict[str, int]] = {}
    no_funding: list[str] = []
    no_mark: list[str] = []
    flagged: list[tuple[float, str]] = []
    for symbol in per_symbol:
        k, m, f = ds(symbol, kl), ds(symbol, mk), ds(symbol, fr)
        if k and m and k["first_utc"] and m["first_utc"] and m["first_utc"] > k["first_utc"]:
            mark_later[symbol] = {"klines_first_utc": k["first_utc"], "mark_first_utc": m["first_utc"]}
        if k and k["rows"] and (not m or not m["rows"]):
            no_mark.append(symbol)
        if k and k["rows"] and (not f or not f["rows"]):
            no_funding.append(symbol)
        for key, d in per_symbol[symbol]["datasets"].items():
            if d["files_failed"]:
                failures.setdefault(symbol, []).extend(d["files_failed"])
            if d["months_missing"]:
                missing_months.setdefault(symbol, {})[key] = d["months_missing"]
        if k and (k["months_with_gaps"] or k["flags"].get("gap_before")):
            gaps[symbol] = {
                "gap_bars": int(k["flags"].get("gap_before", 0)),
                "missing_bars_inside_months": int(k["missing_bars_inside_months"]),
                "months_with_gaps": int(k["months_with_gaps"]),
            }
        if k and k["flagged_share"] is not None:
            flagged.append((float(k["flagged_share"]), symbol))
    flagged.sort(reverse=True)
    sizes = {
        "raw_bytes": sum(d["raw_bytes"] for s in per_symbol.values() for d in s["datasets"].values()),
        "bronze_bytes": sum(d["bronze_bytes"] for s in per_symbol.values() for d in s["datasets"].values()),
        "silver_bytes": sum(d["silver_bytes"] for s in per_symbol.values() for d in s["datasets"].values()),
    }
    totals = {
        "symbols": len(per_symbol),
        "klines_rows": sum(d["rows"] for s in per_symbol.values() for k, d in s["datasets"].items() if k == kl),
        "mark_rows": sum(d["rows"] for s in per_symbol.values() for k, d in s["datasets"].items() if k == mk),
        "funding_rows": sum(d["rows"] for s in per_symbol.values() for k, d in s["datasets"].items() if k == fr),
        "files_failed": sum(len(v) for v in failures.values()),
    }
    return {
        "generated_utc": utc_now_iso(),
        "source": {
            "report_dir": str(report_dir),
            "today": today,
            "backfill_generated_utc": set_report.get("generated_utc") if set_report else None,
            "backfill_wall_s": set_report.get("wall_s") if set_report else None,
            "workers": set_report.get("workers") if set_report else None,
            "datasets": set_report.get("datasets") if set_report else None,
            "months": set_report.get("months") if set_report else None,
        },
        "data_set_manifest_hash": set_report.get("data_set_manifest_hash") if set_report else None,
        "totals": totals,
        "sizes": sizes,
        "symbols_without_report": missing_reports,
        "symbols_with_failed_files": failures,
        "symbols_with_missing_months": missing_months,
        "symbols_mark_starts_after_klines": mark_later,
        "symbols_without_mark_klines": sorted(no_mark),
        "symbols_without_funding": sorted(no_funding),
        "symbols_with_gaps": gaps,
        "most_flagged_klines": [{"symbol": s, "flagged_share": v} for v, s in flagged[:25]],
        "per_symbol": per_symbol,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--set-report", type=Path, default=None)
    parser.add_argument("--symbols-file", type=Path, required=True, help="universe_screen.json (union) or text list")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("docs") / "data_quality_report_universe.json")
    args = parser.parse_args(argv)

    symbols = read_symbol_list(args.symbols_file)
    set_report = json.loads(args.set_report.read_text()) if args.set_report else None
    try:
        doc = aggregate(args.report_dir, symbols, args.data_dir, set_report)
    except ForwardDataError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    t, s = doc["totals"], doc["sizes"]
    print(
        f"{args.out}: {t['symbols']} symbols, {t['klines_rows']} klines, {t['mark_rows']} mark bars, "
        f"{t['funding_rows']} settlements; silver {s['silver_bytes'] / 1e6:.1f} MB; "
        f"{len(doc['symbols_with_failed_files'])} with failed files, "
        f"{len(doc['symbols_with_missing_months'])} with missing months, "
        f"{len(doc['symbols_mark_starts_after_klines'])} mark-later, {len(doc['symbols_with_gaps'])} with gaps"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
