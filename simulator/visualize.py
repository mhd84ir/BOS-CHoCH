"""Render candlestick chart with BOS/CHoCH event lines."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Rectangle

from simulator.engine import StructureEvent

BULL_COLOR = "#26a69a"
BEAR_COLOR = "#ef5350"


def render_chart(
    df: pd.DataFrame,
    events: list[StructureEvent],
    output_path: Path,
    title: str = "BOS / CHoCH",
) -> None:
    fig, ax = plt.subplots(figsize=(14, 7))

    x = range(len(df))
    width = 0.6

    for i in x:
        o = df["open"].iloc[i]
        h = df["high"].iloc[i]
        lo = df["low"].iloc[i]
        c = df["close"].iloc[i]
        color = BULL_COLOR if c >= o else BEAR_COLOR
        ax.plot([i, i], [lo, h], color=color, linewidth=1)
        body_bottom = min(o, c)
        body_height = abs(c - o) or (h - lo) * 0.01
        ax.add_patch(
            Rectangle(
                (i - width / 2, body_bottom),
                width,
                body_height,
                facecolor=color,
                edgecolor=color,
            )
        )

    for ev in events:
        color = BULL_COLOR if ev.type in ("BOS+", "CHoCH+") else BEAR_COLOR
        ax.hlines(ev.line_y, ev.x1, ev.x2, colors=color, linewidth=2, alpha=0.9)
        mid = (ev.x1 + ev.x2) / 2
        ax.text(mid, ev.line_y, ev.type, color=color, fontsize=8, ha="center", va="bottom")

    ax.set_title(title)
    ax.set_xlabel("Bar index")
    ax.set_ylabel("Price")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=120)
    plt.close(fig)
