"""The streamed per-bar rows of task E-49: the running accumulators reproduce the former end-of-run metrics.

``PerBarSummary`` is fed row by row while the loop writes ``per_bar.csv``; the metrics that the set and the
single-symbol results used to derive from ``result.per_bar`` at the end (bar counts, first and last close, long and
short bars, closed trades per symbol, the gross notional per close) must be the numbers that derivation gave on the
same rows, and the file the stream writes must be the file the end-of-run writer wrote. ``result.per_bar`` is empty
unless the harness is asked to keep it.
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult, compute_portfolio_metrics
from cts.backtest.result import PER_BAR_HEADER, PerBarRow, PerBarSummary, compute_metrics, per_bar_fields, write_csv
from cts.core.types import ZERO
from cts.validation.registry import TrialRegistry
from tests.harness_helpers import Backtest, make_spec, synthetic_market
from tests.portfolio_helpers import three_symbol_set
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, run_set, set_spec


def legacy_per_symbol(rows: list[PerBarRow], symbol: str) -> dict[str, object]:
    """What ``compute_portfolio_metrics`` computed from the rows of one symbol before E-49 (the code as it was)."""
    mine = [r for r in rows if r.symbol == symbol]
    long_bars = sum(1 for r in mine if r.position_quantity > ZERO)
    short_bars = sum(1 for r in mine if r.position_quantity < ZERO)
    closed = 0
    prev_q = ZERO
    for r in mine:
        if prev_q != ZERO and (r.position_quantity == ZERO or (r.position_quantity > ZERO) != (prev_q > ZERO)):
            closed += 1
        prev_q = r.position_quantity
    return {
        "bars": len(mine),
        "first_close_time_ms": mine[0].close_time_ms if mine else None,
        "last_close_time_ms": mine[-1].close_time_ms if mine else None,
        "long_bars": long_bars,
        "short_bars": short_bars,
        "exposure_fraction": Decimal(long_bars + short_bars) / Decimal(len(mine)) if mine else None,
        "closed_trades": closed,
    }


def legacy_gross_by_close(rows: list[PerBarRow]) -> dict[int, Decimal]:
    """The gross notional per close as ``_portfolio_exposure_metrics`` accumulated it before E-49."""
    gross: dict[int, Decimal] = {}
    for row in rows:
        gross[row.close_time_ms] = gross.get(row.close_time_ms, ZERO) + abs(row.position_quantity * row.close_usd)
    return gross


class TestAccumulators:
    def test_streamed_summary_equals_the_end_of_run_derivation(self, tmp_path: Path) -> None:
        ds, _ = three_symbol_set(n=240, start_index=24)
        bt, res = run_set(tmp_path, ds, trial_id="stream", strategy="bos_choch", variant="leg_following")
        assert res.status == "completed" and res.per_bar and res.per_bar_summary is not None
        rows = res.per_bar
        streamed = res.per_bar_summary
        rebuilt = PerBarSummary.of(rows)
        assert streamed == rebuilt
        assert streamed.rows == len(rows) and streamed.symbols_with_bars == sorted({r.symbol for r in rows})
        assert streamed.first_close_time_ms == rows[0].close_time_ms
        assert streamed.last_close_time_ms == rows[-1].close_time_ms
        assert streamed.long_bars == sum(1 for r in rows if r.position_quantity > ZERO)
        assert streamed.short_bars == sum(1 for r in rows if r.position_quantity < ZERO)
        for symbol in ds.symbols:
            legacy = legacy_per_symbol(rows, symbol)
            mine = streamed.per_symbol[symbol]
            assert mine.bars == legacy["bars"] and mine.closed_trades == legacy["closed_trades"]
            assert (mine.first_close_time_ms, mine.last_close_time_ms) == (
                legacy["first_close_time_ms"],
                legacy["last_close_time_ms"],
            )
            assert (mine.long_bars, mine.short_bars) == (legacy["long_bars"], legacy["short_bars"])
            assert mine.exposure_fraction() == legacy["exposure_fraction"]
        assert sum(s.closed_trades for s in streamed.per_symbol.values()) > 0, "the fixture closes trades"
        gross = legacy_gross_by_close(rows)
        assert streamed.gross_by_close == gross and list(streamed.gross_by_close) == list(gross)
        pairs = zip(streamed.gross_by_close.values(), gross.values(), strict=True)
        assert all(a.as_tuple() == b.as_tuple() for a, b in pairs)
        # the metrics of the streamed result are the metrics of the same result summarised from its rows, and
        # metrics.json carries them
        by_rows = compute_portfolio_metrics(replace(res, per_bar_summary=None))
        assert compute_portfolio_metrics(res) == by_rows
        written = json.loads((bt.out_dir / "metrics.json").read_text())
        assert written["symbol_bars"] == by_rows["symbol_bars"] == len(rows)
        assert written["per_symbol"]["AAAUSDT"]["closed_trades"] == by_rows["per_symbol"]["AAAUSDT"]["closed_trades"]

    def test_per_bar_is_empty_by_default_and_the_file_is_the_same(self, tmp_path: Path) -> None:
        ds, _ = three_symbol_set(n=160, start_index=24)
        with TrialRegistry(tmp_path / "trials.db") as trials:
            reg = registry_of(tmp_path, ds)
            kept_bt = PortfolioBacktest(
                set_spec(ds, reg, trial_id="kept"),
                ds,
                artifacts_dir=tmp_path / "kept",
                registry=trials,
                keep_per_bar=True,
            )
            kept = kept_bt.run()
            default_bt = PortfolioBacktest(
                set_spec(ds, reg, trial_id="default"), ds, artifacts_dir=tmp_path / "default", registry=trials
            )
            default = default_bt.run()
        assert kept.per_bar and default.per_bar == [], "E-49: rows are not retained unless asked for"
        assert default.per_bar_summary == kept.per_bar_summary
        assert compute_portfolio_metrics(default) == compute_portfolio_metrics(kept)
        for name in ("per_bar.csv", "equity.csv", "metrics.json", "fills.jsonl", "decisions.jsonl"):
            assert (kept_bt.out_dir / name).read_bytes() == (default_bt.out_dir / name).read_bytes(), name
        # the streamed file is the end-of-run writer's file for the same rows
        write_csv(tmp_path / "rows.csv", PER_BAR_HEADER, map(per_bar_fields, kept.per_bar))
        assert (tmp_path / "rows.csv").read_bytes() == (kept_bt.out_dir / "per_bar.csv").read_bytes()
        assert (kept_bt.out_dir / "per_bar.csv").read_text().count("\n") == len(kept.per_bar) + 1

    def test_single_symbol_harness_streams_too(self, tmp_path: Path) -> None:
        bars = random_walk_bars(120, seed=5, volume=Decimal("5000"))
        spec = make_spec(bars, trial_id="single", start_index=20)
        with TrialRegistry(tmp_path / "trials.db") as reg:
            default_bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path / "d", registry=reg)
            default = default_bt.run()
            kept_bt = Backtest(
                replace(spec, trial_id="single-kept"),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "k",
                registry=reg,
                keep_per_bar=True,
            )
            kept = kept_bt.run()
        assert default.per_bar == [] and len(kept.per_bar) == 100
        assert default.per_bar_summary is not None and default.per_bar_summary == PerBarSummary.of(kept.per_bar)
        assert compute_metrics(default) == compute_metrics(kept) == compute_metrics(replace(kept, per_bar_summary=None))
        assert (default_bt.out_dir / "per_bar.csv").read_bytes() == (kept_bt.out_dir / "per_bar.csv").read_bytes()
        metrics = compute_metrics(default)
        assert metrics["bars"] == 100 and metrics["first_close_time_ms"] == bars[20].close_time_ms
        assert metrics["last_close_time_ms"] == bars[-1].close_time_ms

    def test_hand_built_result_without_a_summary_still_computes(self) -> None:
        rows = [
            PerBarRow(1, "AAAUSDT", "s", "UNKNOWN", "long", Decimal("1"), Decimal("100"), Decimal("10")),
            PerBarRow(1, "BBBUSDT", "s", "UNKNOWN", "short", Decimal("-2"), Decimal("100"), Decimal("5")),
            PerBarRow(2, "AAAUSDT", "s", "UNKNOWN", "flat", Decimal("0"), Decimal("101"), Decimal("11")),
            PerBarRow(2, "BBBUSDT", "s", "UNKNOWN", "long", Decimal("3"), Decimal("101"), Decimal("6")),
        ]
        result = PortfolioResult("t", ("AAAUSDT", "BBBUSDT", "CCCUSDT"), "s", 0, 3, Decimal("100"), per_bar=rows)
        metrics = compute_portfolio_metrics(result)
        per_symbol = metrics["per_symbol"]
        assert isinstance(per_symbol, dict)
        assert per_symbol["AAAUSDT"]["closed_trades"] == 1 and per_symbol["BBBUSDT"]["closed_trades"] == 1
        assert per_symbol["CCCUSDT"]["bars"] == 0 and per_symbol["CCCUSDT"]["exposure_fraction"] is None
        assert metrics["symbol_bars"] == 4 and metrics["symbols_with_bars"] == ["AAAUSDT", "BBBUSDT"]
        summary = PerBarSummary.of(rows)
        assert summary.gross_by_close == {1: Decimal("20"), 2: Decimal("18")}
        assert summary.per_symbol["AAAUSDT"].exposure_fraction() == Decimal("0.5")
