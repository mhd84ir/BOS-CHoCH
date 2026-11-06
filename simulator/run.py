"""CLI entry point for local BOS/CHoCH simulation."""

from __future__ import annotations

import argparse
import json
import webbrowser
from pathlib import Path

import pandas as pd

from simulator.engine import LEG_NAMES, BosChochEngine, EngineConfig, SimulationResult
from simulator.html_report import render_html
from simulator.visualize import render_chart

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"


def load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    required = ["open", "high", "low", "close"]
    for name in required:
        if name not in cols:
            raise ValueError(f"CSV missing column: {name}")
    out = pd.DataFrame({name: df[cols[name]].astype(float) for name in required})
    stamp = cols.get("datetime", cols.get("date"))
    if stamp is not None:
        out.index = pd.to_datetime(df[stamp], utc=True)
        if out.index.has_duplicates or not out.index.is_monotonic_increasing:
            raise ValueError(f"CSV {stamp} column must be strictly increasing (oldest bar first, no duplicates)")
    return out


def load_yfinance(symbol: str, interval: str, bars: int) -> pd.DataFrame:
    period_map = {
        "1m": "7d",
        "5m": "60d",
        "15m": "60d",
        "30m": "60d",
        "1h": "730d",
        "4h": "730d",
        "1d": "5y",
    }
    period = period_map.get(interval, "730d")
    import yfinance as yf  # optional extra `indicator-cli`; only the live-download path needs it

    raw = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=True)
    if raw.empty:
        raise RuntimeError(f"No data returned for {symbol} ({interval})")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    df = raw[["Open", "High", "Low", "Close"]].rename(
        columns={"Open": "open", "High": "high", "Low": "low", "Close": "close"}
    )
    out: pd.DataFrame = df.dropna().tail(bars)
    return out


def write_report(path: Path, result: SimulationResult, source: str, config: EngineConfig) -> None:
    counts: dict[str, int] = {}
    for ev in result.events:
        counts[ev.type] = counts.get(ev.type, 0) + 1

    lines = [
        "BOS / CHoCH Simulation Report",
        "==============================",
        f"Source: {source}",
        f"Bars: {len(result.df) if result.df is not None else 0}",
        f"Left/Right/MinBars: {config.left_bars}/{config.right_bars}/{config.min_bars}",
        "",
        "Event counts:",
    ]
    for kind in ("BOS+", "BOS-", "CHoCH+", "CHoCH-"):
        lines.append(f"  {kind}: {counts.get(kind, 0)}")
    lines.extend(
        [
            "",
            f"Final leg: {LEG_NAMES.get(result.final_leg, result.final_leg)}",
            f"Final protect level: {result.final_protect_level}",
            "",
            "Events:",
        ]
    )
    for ev in result.events:
        lines.append(
            f"  bar={ev.bar:4d}  {ev.type:6s}  y={ev.line_y:.5f}  x1={ev.x1}  x2={ev.x2}  "
            f"leg {LEG_NAMES[ev.leg_before]} -> {LEG_NAMES[ev.leg_after]}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local BOS/CHoCH simulator")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--symbol", help="yfinance symbol, e.g. EURUSD=X")
    src.add_argument("--fixture", type=Path, help="Path to OHLC CSV fixture")
    parser.add_argument("--interval", default="1h", help="Bar interval for yfinance")
    parser.add_argument("--bars", type=int, default=500, help="Number of bars to use")
    parser.add_argument("--left", type=int, default=3, dest="left_bars")
    parser.add_argument("--right", type=int, default=3, dest="right_bars")
    parser.add_argument("--min-bars", type=int, default=5, dest="min_bars")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open interactive HTML chart in browser after run",
    )
    args = parser.parse_args()
    for flag, value in (
        ("--bars", args.bars),
        ("--left", args.left_bars),
        ("--right", args.right_bars),
        ("--min-bars", args.min_bars),
    ):
        if value < 1:
            parser.error(f"{flag} must be at least 1 (Pine: minval=1), got {value}")

    config = EngineConfig(left_bars=args.left_bars, right_bars=args.right_bars, min_bars=args.min_bars)

    if args.fixture:
        df = load_csv(args.fixture if args.fixture.is_absolute() else ROOT / args.fixture)
        source = str(args.fixture)
    else:
        df = load_yfinance(args.symbol, args.interval, args.bars)
        source = f"{args.symbol} ({args.interval}, last {args.bars} bars)"

    engine = BosChochEngine(config)
    result = engine.run(df)

    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    events_path = out_dir / "events.json"
    events_path.write_text(
        json.dumps([ev.to_dict() for ev in result.events], indent=2),
        encoding="utf-8",
    )

    zone_events_path = out_dir / "zone_events.json"
    zone_events_path.write_text(
        json.dumps([ze.to_dict() for ze in result.zone_events], indent=2),
        encoding="utf-8",
    )

    chart_path = out_dir / "chart.png"
    render_chart(df, result.events, chart_path, title=f"BOS / CHoCH — {source}")

    html_path = out_dir / "chart.html"
    config_summary = f"left={config.left_bars} right={config.right_bars} min={config.min_bars}"
    render_html(df, result.events, html_path, source, config_summary)

    report_path = out_dir / "report.txt"
    write_report(report_path, result, source, config)

    print(f"Bars processed: {len(df)}")
    print(f"Events: {len(result.events)}")
    print(f"Zone violations: {len(result.zone_events)}")
    print(f"Wrote {events_path}")
    print(f"Wrote {zone_events_path}")
    print(f"Wrote {chart_path}")
    print(f"Wrote {html_path}")
    print(f"Wrote {report_path}")
    print()
    print(">>> برای دیدن چارت:")
    print(f"    open {html_path}")
    if args.open:
        if webbrowser.open(html_path.resolve().as_uri()):
            print("    (در مرورگر باز شد)")
        else:
            print("    (مرورگری در دسترس نیست؛ فایل را دستی باز کنید)")


if __name__ == "__main__":
    main()
