"""Generate interactive HTML chart viewer (opens in browser)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from simulator.engine import LEG_NAMES, StructureEvent

BULL_COLOR = "#26a69a"
BEAR_COLOR = "#ef5350"


def _bar_time(index: int) -> int:
    # Unix seconds — one bar = 1 hour apart (only used for x-axis ordering)
    return 1_700_000_000 + index * 3600


def render_html(
    df: pd.DataFrame,
    events: list[StructureEvent],
    output_path: Path,
    source: str,
    config_summary: str,
) -> None:
    candles = []
    for i in range(len(df)):
        candles.append(
            {
                "time": _bar_time(i),
                "open": round(float(df["open"].iloc[i]), 5),
                "high": round(float(df["high"].iloc[i]), 5),
                "low": round(float(df["low"].iloc[i]), 5),
                "close": round(float(df["close"].iloc[i]), 5),
            }
        )

    event_lines = []
    markers = []
    zone_markers = []
    for ev in events:
        bull = ev.type in ("BOS+", "CHoCH+")
        color = BULL_COLOR if bull else BEAR_COLOR
        event_lines.append(
            {
                "type": ev.type,
                "color": color,
                "points": [
                    {"time": _bar_time(ev.x1), "value": round(ev.line_y, 5)},
                    {"time": _bar_time(ev.x2), "value": round(ev.line_y, 5)},
                ],
            }
        )
        markers.append(
            {
                "time": _bar_time(ev.bar),
                "position": "aboveBar" if bull else "belowBar",
                "color": color,
                "shape": "circle",
                "text": ev.type if len(events) <= 80 else "",
            }
        )
        if ev.zone_bar is not None and ev.zone_level is not None and not ev.violated:
            zone_markers.append(
                {
                    "time": _bar_time(ev.zone_bar),
                    "position": "belowBar" if ev.zone_is_demand else "aboveBar",
                    "color": color,
                    "shape": "circle",
                    "text": "D" if ev.zone_is_demand else "S",
                }
            )

    table_rows = []
    for ev in events:
        bull = ev.type in ("BOS+", "CHoCH+")
        table_rows.append(
            {
                "bar": ev.bar,
                "type": ev.type,
                "line_y": round(ev.line_y, 5),
                "x1": ev.x1,
                "x2": ev.x2,
                "leg": f"{LEG_NAMES[ev.leg_before]} → {LEG_NAMES[ev.leg_after]}",
                "bull": bull,
                "zone_bar": ev.zone_bar,
                "zone_level": round(ev.zone_level, 5) if ev.zone_level is not None else None,
                "violated": ev.violated,
            }
        )

    payload = {
        "source": source,
        "config": config_summary,
        "bars": len(df),
        "event_count": len(events),
        "candles": candles,
        "event_lines": event_lines,
        "markers": markers,
        "zone_markers": zone_markers,
        "table": table_rows,
    }

    html = _HTML_TEMPLATE.replace("__DATA__", json.dumps(payload))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>BOS / CHoCH Viewer</title>
  <script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: #131722;
      color: #d1d4dc;
      min-height: 100vh;
    }
    header {
      padding: 16px 24px;
      border-bottom: 1px solid #2a2e39;
      background: #1e222d;
    }
    header h1 { font-size: 18px; font-weight: 600; margin-bottom: 6px; }
    header p { font-size: 13px; color: #787b86; }
    .stats {
      display: flex; gap: 12px; flex-wrap: wrap; margin-top: 10px;
    }
    .stat {
      background: #2a2e39; border-radius: 6px; padding: 6px 12px;
      font-size: 12px;
    }
    .stat b { color: #fff; }
    #chart { width: 100%; height: 520px; }
    .legend {
      display: flex; gap: 20px; padding: 10px 24px; font-size: 12px;
      border-bottom: 1px solid #2a2e39;
    }
    .legend span { display: flex; align-items: center; gap: 6px; }
    .dot { width: 12px; height: 3px; border-radius: 2px; display: inline-block; }
    .bull { background: #26a69a; }
    .bear { background: #ef5350; }
    section { padding: 16px 24px 32px; }
    section h2 { font-size: 14px; margin-bottom: 12px; color: #787b86; }
    table {
      width: 100%; border-collapse: collapse; font-size: 13px;
    }
    th, td {
      text-align: right; padding: 8px 12px;
      border-bottom: 1px solid #2a2e39;
    }
    th { color: #787b86; font-weight: 500; }
    .tag {
      display: inline-block; padding: 2px 8px; border-radius: 4px;
      font-size: 11px; font-weight: 600;
    }
    .tag-bull { background: rgba(38,166,154,.2); color: #26a69a; }
    .tag-bear { background: rgba(239,83,80,.2); color: #ef5350; }
    .hint {
      margin: 12px 24px 0; padding: 10px 14px;
      background: #1e222d; border: 1px solid #2a2e39; border-radius: 8px;
      font-size: 12px; color: #787b86;
    }
  </style>
</head>
<body>
  <header>
    <h1>BOS / CHoCH — Local Viewer</h1>
    <p id="meta"></p>
    <div class="stats" id="stats"></div>
  </header>
  <div class="hint">
    اسکرول = زوم · درگ = جابجایی · روی ردیف جدول کلیک کنید تا چارت به آن رویداد برود
  </div>
  <div class="legend">
    <span><i class="dot bull"></i> BOS+ / CHoCH+</span>
    <span><i class="dot bear"></i> BOS- / CHoCH-</span>
    <span>D / S = ناحیه تقاضا / عرضه (تا نقض)</span>
  </div>
  <div id="chart"></div>
  <section>
    <h2>رویدادها</h2>
    <table>
      <thead>
        <tr>
          <th>Bar</th><th>نوع</th><th>سطح خط</th>
          <th>از Bar</th><th>تا Bar</th><th>ناحیه</th><th>نقض</th><th>Leg</th>
        </tr>
      </thead>
      <tbody id="tbody"></tbody>
    </table>
  </section>
  <script>
    const DATA = __DATA__;

    document.getElementById("meta").textContent =
      `${DATA.source}  ·  ${DATA.config}  ·  ${DATA.bars} bars  ·  ${DATA.event_count} events`;

    const counts = {};
    DATA.table.forEach(r => { counts[r.type] = (counts[r.type]||0)+1; });
    document.getElementById("stats").innerHTML =
      ["BOS+","BOS-","CHoCH+","CHoCH-"].map(t =>
        `<div class="stat"><b>${counts[t]||0}</b> ${t}</div>`
      ).join("");

    const chartEl = document.getElementById("chart");
    const chart = LightweightCharts.createChart(chartEl, {
      layout: { background: { color: "#131722" }, textColor: "#d1d4dc" },
      grid: { vertLines: { color: "#2a2e39" }, horzLines: { color: "#2a2e39" } },
      crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
      rightPriceScale: { borderColor: "#2a2e39" },
      timeScale: { borderColor: "#2a2e39", timeVisible: true },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#26a69a", downColor: "#ef5350",
      borderUpColor: "#26a69a", borderDownColor: "#ef5350",
      wickUpColor: "#26a69a", wickDownColor: "#ef5350",
    });
    candleSeries.setData(DATA.candles);
    candleSeries.setMarkers([...DATA.markers, ...DATA.zone_markers]);

    DATA.event_lines.forEach(ev => {
      const s = chart.addLineSeries({
        color: ev.color, lineWidth: 2,
        priceLineVisible: false, lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      s.setData(ev.points);
    });

    chart.timeScale().fitContent();

    const tbody = document.getElementById("tbody");
    DATA.table.forEach(row => {
      const tr = document.createElement("tr");
      tr.style.cursor = "pointer";
      tr.innerHTML = `
        <td>${row.bar}</td>
        <td><span class="tag ${row.bull ? "tag-bull" : "tag-bear"}">${row.type}</span></td>
        <td>${row.line_y}</td>
        <td>${row.x1}</td>
        <td>${row.x2}</td>
        <td>${row.zone_bar ?? "—"} @ ${row.zone_level ?? "—"}</td>
        <td>${row.violated ? "بله" : "خیر"}</td>
        <td style="font-size:11px;color:#787b86">${row.leg}</td>`;
      tr.onclick = () => {
        const t = 1700000000 + row.bar * 3600;
        chart.timeScale().setVisibleRange({
          from: t - 30 * 3600,
          to: t + 10 * 3600,
        });
      };
      tbody.appendChild(tr);
    });

    window.addEventListener("resize", () => {
      chart.applyOptions({ width: chartEl.clientWidth });
    });
  </script>
</body>
</html>
"""
