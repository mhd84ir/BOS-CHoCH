"""Build ``config/universe_screen.json`` from the daily-kline silver data (E-42 item 2).

Usage (from the repository root)::

    uv run python scripts/backfill.py --symbols-file config/symbol_universe.csv --dataset klines:1d \\
        --start 2020-01 --end 2026-09 --workers 8 --report-dir artifacts/backfill_1d --report artifacts/backfill_1d.json
    uv run python scripts/build_universe_screen.py --start 2020-02 --end 2025-05

The rule is documented in :mod:`cts.data.universe_screen` and ``docs/DATA_NOTES.md`` §7; it is the
E-42 data-selection screen, not a pre-registered parameter, perpetuals only, and its month-end lists
are a backfill superset, not a causal trading universe (``causality`` in the document). Only daily
bars up to the end month are read, so with the default window the test split is never touched.

No forward data (E-73): a window whose end month's last day is after the test split's end
(``config/splits.json``, 2026-10-15) is refused before the universe file or any silver file is read: the command
prints one line ``refused: …`` on stderr and exits 3. So the last ``--end`` a screen may name is 2026-09.

Never the test split (E-74): a window that touches the test split (``config/splits.json``, 2025-06-01 → 2026-10-15) is
refused the same way, after the forward refusal and before anything is read, by the loader's rule
(``cts.backtest.splits.check_test_unlock``). The command has no ``--unlock-test``: the screen is not a trial, so the
lock refuses it every time, and the last ``--end`` a screen may name is 2025-05, the default.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.backtest.splits import LockedTestSplitError, require_before_forward  # noqa: E402
from cts.data.binance_vision import utc_now_iso  # noqa: E402
from cts.data.symbol_universe import DEFAULT_UNIVERSE_PATH, read_universe_csv  # noqa: E402
from cts.data.universe_screen import (  # noqa: E402
    DEFAULT_SCREEN_PATH,
    SCREEN_KINDS,
    ScreenParams,
    build_screen,
    rank_candidates,
    require_outside_test_split,
    symbol_measures,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--universe", type=Path, default=DEFAULT_UNIVERSE_PATH)
    parser.add_argument("--start", default="2020-02", help="first month of the screen window, YYYY-MM")
    parser.add_argument("--end", default="2025-05", help="last month (never past the decision window), YYYY-MM")
    parser.add_argument("--top-n", type=int, default=40)
    parser.add_argument("--trailing-days", type=int, default=30)
    parser.add_argument("--min-history-days", type=int, default=60)
    parser.add_argument("--min-window-obs", type=int, default=20)
    parser.add_argument("--out", type=Path, default=DEFAULT_SCREEN_PATH)
    args = parser.parse_args(argv)

    params = ScreenParams(
        top_n=args.top_n,
        trailing_days=args.trailing_days,
        min_history_days=args.min_history_days,
        min_window_obs=args.min_window_obs,
        start_month=args.start,
        end_month=args.end,
    )
    try:
        require_before_forward(*params.window_ms, what="universe screen window")  # E-73: before anything is read
        require_outside_test_split(*params.window_ms, what="universe screen window")  # E-74: the lock, after it
    except LockedTestSplitError as exc:  # ForwardDataError is one
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    universe = read_universe_csv(args.universe)
    symbols = universe.symbols(kinds=SCREEN_KINDS)  # perpetuals only: settled histories are never candidates
    long, bars_read = symbol_measures(args.data_dir, symbols, params)
    ranked = rank_candidates(long, params)
    doc = build_screen(
        ranked,
        params,
        bars_read=bars_read,
        generated_utc=utc_now_iso(),
        source=(
            f"{args.universe} (listing_date {universe.header.get('listing_date', '?')}), "
            f"silver klines/1d under {args.data_dir}"
        ),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    counts = doc["candidates_by_month"]
    print(
        f"{args.out}: {len(doc['union'])} symbols in the union ({len(doc['union_month_end'])} at month-ends, "
        f"{len(doc['daily_extra'])} daily extras); candidates per month "
        f"{min(counts.values())} … {max(counts.values())}; "
        f"{doc['symbols_with_daily_bars']}/{doc['symbols_read']} symbols had daily bars"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
