"""Volume screen on synthetic daily silver data (E-42 item 2; no network, no real data)."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

import scripts.build_universe_screen as screen_script
from cts.core.time import MS_PER_DAY, parse_utc
from cts.data.binance_vision import Dataset
from cts.data.silver import SILVER_KLINE_SCHEMA, write_silver_by_month
from cts.data.symbol_universe import build_universe, write_universe_csv
from cts.data.universe_screen import (
    CAUSALITY_NOTE,
    SCREEN_KINDS,
    ScreenError,
    ScreenParams,
    build_screen,
    causal_daily_top,
    daily_silver_paths,
    load_daily_quote_volume,
    rank_candidates,
    symbol_measures,
    trailing_measure,
)

DAY0 = parse_utc("2020-01-01")


def _daily_silver(symbol: str, first_day: int, quote_volumes: list[float], *, interval: str = "1d") -> pl.DataFrame:
    """A silver daily frame starting ``first_day`` days after 2020-01-01 with the given quote volumes."""
    n = len(quote_volumes)
    opens = [DAY0 + (first_day + i) * MS_PER_DAY for i in range(n)]
    return pl.DataFrame(
        {
            "open_time_ms": opens,
            "close_time_ms": [o + MS_PER_DAY - 1 for o in opens],
            "symbol": [symbol] * n,
            "market_type": ["futures_um"] * n,
            "dataset": ["klines"] * n,
            "interval": [interval] * n,
            "open": [Decimal("1")] * n,
            "high": [Decimal("1")] * n,
            "low": [Decimal("1")] * n,
            "close": [Decimal("1")] * n,
            "volume": [Decimal("1")] * n,
            "quote_volume": [Decimal(str(q)) for q in quote_volumes],
            "num_trades": [1] * n,
            "taker_buy_base_volume": [Decimal("0")] * n,
            "taker_buy_quote_volume": [Decimal("0")] * n,
            "quality_flag": ["ok"] * n,
            "quality_flags": [""] * n,
            "missing_bars_before": [0] * n,
            "source_file": ["synthetic"] * n,
            "ingested_utc": ["t"] * n,
        },
        schema=SILVER_KLINE_SCHEMA,
    )


def _write(data_dir: Path, frame: pl.DataFrame, symbol: str) -> None:
    write_silver_by_month(frame, data_dir, symbol=symbol, dataset=Dataset.KLINES, interval="1d")


@pytest.fixture
def params() -> ScreenParams:
    return ScreenParams(
        top_n=2, trailing_days=30, min_history_days=60, min_window_obs=20, start_month="2020-02", end_month="2020-05"
    )


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    # BIG: 200 days from 2020-01-01, volume 1000; MID: same span, volume 500 but a spike to 5000 from day 120 on;
    # LATE: listed on day 100 (2020-04-10), volume 9000 → eligible only from its 60th bar (day 159, 2020-06-08):
    #       never a candidate inside the 2020-02 … 2020-05 window;
    # ENDED: 90 days from 2020-01-01 (last bar 2020-03-30), volume 2000 → candidate at the end of February, gone
    #       at the end of March (no bar on 03-31), but in the daily top-2 during March → daily_extra;
    # DUP: a duplicate-flagged row must be ignored.
    _write(data, _daily_silver("BIGUSDT", 0, [1000.0] * 200), "BIGUSDT")
    _write(data, _daily_silver("MIDUSDT", 0, [500.0] * 120 + [5000.0] * 80), "MIDUSDT")
    _write(data, _daily_silver("LATEUSDT", 100, [9000.0] * 100), "LATEUSDT")
    _write(data, _daily_silver("ENDEDUSDT", 0, [2000.0] * 90), "ENDEDUSDT")
    # DEADUSDT: 200 days of zero-volume placeholder bars (a delisted contract) → never a candidate
    _write(data, _daily_silver("DEADUSDT", 0, [0.0] * 200), "DEADUSDT")
    # OLDUSDTSETTLED: a settled history with the largest volume of all → never a candidate (perpetuals only)
    _write(data, _daily_silver("OLDUSDTSETTLED", 0, [99999.0] * 200), "OLDUSDTSETTLED")
    dup = _daily_silver("DUPUSDT", 0, [100.0] * 100)
    dup = pl.concat([dup, dup.head(1).with_columns(pl.lit("duplicate").alias("quality_flags"))])
    _write(data, dup, "DUPUSDT")
    return data


class TestMeasure:
    def test_trailing_median_and_history(self, params: ScreenParams) -> None:
        daily = load_daily_quote_volume([], symbol="X", end_ms=0)  # empty → empty with the measure columns added
        assert trailing_measure(daily, params).columns == [
            "symbol",
            "day",
            "quote_volume",
            "median_qv",
            "window_obs",
            "history_days",
        ]
        frame = _daily_silver("XUSDT", 0, [float(i) for i in range(1, 101)])
        daily = pl.DataFrame(
            {
                "symbol": ["XUSDT"] * 100,
                "day": [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(100)],
                "quote_volume": frame["quote_volume"].cast(pl.Float64),
            }
        )
        m = trailing_measure(daily, params)
        assert m["history_days"].to_list() == list(range(1, 101))
        assert m["median_qv"][18] is None, "19 observations in the window: below min_window_obs"
        assert m["median_qv"][19] == pytest.approx(10.5), "20 observations: median of 1..20"
        assert m["median_qv"][99] == pytest.approx(85.5), "30-day window (71..100) → median 85.5"
        assert m["window_obs"][99] == 30

    def test_guards(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad"
        _write(bad, _daily_silver("HUSDT", 0, [1.0] * 5, interval="1h"), "HUSDT")
        # Moved at E-73: this read with end_ms=10**13 (the year 2286), which load_daily_quote_volume admitted; a read
        # that ends after the test split's end is now refused before any file is read (ForwardDataError,
        # tests/test_direct_readers_forward_guard.py), so the "not 1d" refusal is pinned with an end inside the file's
        # month, 2020-01, as the files read are.
        with pytest.raises(ScreenError, match="not 1d"):
            load_daily_quote_volume(
                daily_silver_paths(bad, "HUSDT", end_month="2020-01"), symbol="HUSDT", end_ms=DAY0 + 31 * MS_PER_DAY - 1
            )
        late = tmp_path / "late"
        _write(late, _daily_silver("LUSDT", 0, [1.0] * 5), "LUSDT")
        with pytest.raises(ScreenError, match="test-split guard"):
            load_daily_quote_volume(
                daily_silver_paths(late, "LUSDT", end_month="2020-01"), symbol="LUSDT", end_ms=DAY0 + MS_PER_DAY
            )
        assert daily_silver_paths(tmp_path / "missing", "X", end_month="2020-01") == []
        with pytest.raises(ValueError):
            ScreenParams(top_n=0)
        with pytest.raises(ValueError):
            ScreenParams(min_window_obs=31, trailing_days=30)
        with pytest.raises(ValueError):
            ScreenParams(start_month="2021-01", end_month="2020-01")

    def test_end_month_bounds_the_files_read(self, data_dir: Path) -> None:
        paths = daily_silver_paths(data_dir, "BIGUSDT", end_month="2020-03")
        assert [p.parent.name for p in paths] == ["2020-01", "2020-02", "2020-03"]


class TestScreen:
    def test_month_end_top_n_daily_extra_and_union(self, data_dir: Path, params: ScreenParams) -> None:
        long, bars_read = symbol_measures(
            data_dir, ["BIGUSDT", "MIDUSDT", "LATEUSDT", "ENDEDUSDT", "DUPUSDT", "NONEUSDT", "DEADUSDT"], params
        )
        assert bars_read["DUPUSDT"] == 100 and bars_read["NONEUSDT"] == 0 and bars_read["LATEUSDT"] == 52
        assert long["day"].min() == dt.date(2020, 2, 1) and long["day"].max() == dt.date(2020, 5, 31)
        ranked = rank_candidates(long, params)
        doc = build_screen(ranked, params, bars_read=bars_read, generated_utc="t", source="synthetic")
        months = doc["months"]
        assert list(months) == ["2020-02", "2020-03", "2020-04", "2020-05"]
        # end of February (day 60 since 2020-01-01: history 60 → eligible): BIG 1000, ENDED 2000, MID 500, DUP 100
        assert [e["symbol"] for e in months["2020-02"]] == ["ENDEDUSDT", "BIGUSDT"]
        assert months["2020-02"][0]["median_30d_quote_volume"] == 2000.0 and months["2020-02"][0]["rank"] == 1
        assert doc["candidates_by_month"]["2020-02"] == 4
        # end of March: ENDED has no bar on 03-31 → BIG, MID
        assert [e["symbol"] for e in months["2020-03"]] == ["BIGUSDT", "MIDUSDT"]
        # end of May: MID's spike (from day 120 = 2020-04-30) lifts its 30-day median to 5000 → MID, BIG
        assert [e["symbol"] for e in months["2020-05"]] == ["MIDUSDT", "BIGUSDT"]
        assert "LATEUSDT" not in doc["union"], "listed 2020-04-10: its 60th bar is after the window"
        assert doc["union_month_end"] == ["BIGUSDT", "ENDEDUSDT", "MIDUSDT"]
        assert doc["daily_extra"] == [] and doc["union"] == ["BIGUSDT", "ENDEDUSDT", "MIDUSDT"]
        assert doc["first_day_in_daily_top"]["ENDEDUSDT"] == "2020-02-29"
        assert doc["params"]["top_n"] == 2 and doc["symbols_with_daily_bars"] == 6 and doc["symbols_read"] == 7
        assert "DEADUSDT" not in set(ranked["symbol"].unique().to_list()), "zero volume is not a market"

    def test_daily_extra_catches_intra_month_entries(self, tmp_path: Path) -> None:
        # SPIKE: volume 100 except a 16-day burst 2020-02-20 … 03-06 (5000). On 03-06 the trailing window
        # (02-06 … 03-06) holds 16 burst / 14 quiet days → median 5000 → daily rank 1 above BIG (1000);
        # on 03-31 the window (03-02 … 03-31) holds only 5 burst days → median 100 → not in the month-end top 1.
        data = tmp_path / "data"
        p = ScreenParams(
            top_n=1,
            trailing_days=30,
            min_history_days=60,
            min_window_obs=20,
            start_month="2020-03",
            end_month="2020-03",
        )
        burst = [100.0] * 50 + [5000.0] * 16 + [100.0] * 40
        _write(data, _daily_silver("SPIKEUSDT", 0, burst), "SPIKEUSDT")
        _write(data, _daily_silver("BIGUSDT", 0, [1000.0] * 106), "BIGUSDT")
        long, bars = symbol_measures(data, ["SPIKEUSDT", "BIGUSDT"], p)
        doc = build_screen(rank_candidates(long, p), p, bars_read=bars, generated_utc="t", source="s")
        assert [e["symbol"] for e in doc["months"]["2020-03"]] == ["BIGUSDT"]
        assert doc["daily_extra"] == ["SPIKEUSDT"] and doc["union"] == ["BIGUSDT", "SPIKEUSDT"]

    def test_causal_daily_top_is_inside_the_union(self, data_dir: Path, params: ScreenParams) -> None:
        """The screen is a superset: a causal top-n on day d (measure as of d − 1) ⊆ union for n <= top_n."""
        long, bars_read = symbol_measures(data_dir, ["BIGUSDT", "MIDUSDT", "LATEUSDT", "ENDEDUSDT", "DUPUSDT"], params)
        ranked = rank_candidates(long, params)
        doc = build_screen(ranked, params, bars_read=bars_read, generated_utc="t", source="s")
        causal = causal_daily_top(ranked, params.top_n)
        assert causal, "the window has candidates"
        assert dt.date(2020, 2, 1) not in causal, "no previous-day ranking for the first day of the window"
        assert causal[dt.date(2020, 3, 1)] == [e["symbol"] for e in doc["months"]["2020-02"]], (
            "day d uses the ranking of d − 1: 2020-03-01 sees the month-end list of February"
        )
        assert set().union(*causal.values()) <= set(doc["union"])
        for n in (1, 2):
            assert set().union(*causal_daily_top(ranked, n).values()) <= set(doc["union"])
        assert "trading universe" in doc["causality"] and doc["causality"] == CAUSALITY_NOTE
        assert list(doc["months_causal"]) == ["2020-03", "2020-04", "2020-05"], "available from the second month"
        assert doc["months_causal"]["2020-03"] == doc["months"]["2020-02"]
        assert doc["params"]["kinds"] == ["perpetual"] and SCREEN_KINDS == ("perpetual",)

    def test_no_data_at_all(self, tmp_path: Path, params: ScreenParams) -> None:
        with pytest.raises(ScreenError, match="no daily data"):
            symbol_measures(tmp_path, ["XUSDT"], params)


def test_cli_writes_document(data_dir: Path, tmp_path: Path) -> None:
    rows, _ = build_universe(
        {
            s: {"2020-01": 1}
            for s in ["BIGUSDT", "MIDUSDT", "LATEUSDT", "ENDEDUSDT", "DUPUSDT", "DEADUSDT", "OLDUSDTSETTLED"]
        },
        {},
        listing_date="2020-07-01",
        exchange_info=None,
    )
    assert {r.kind for r in rows} == {"perpetual", "settled"}
    universe = write_universe_csv(tmp_path / "universe.csv", rows, {"listing_date": "2020-07-01"})
    out = tmp_path / "screen.json"
    rc = screen_script.main(
        [
            "--data-dir",
            str(data_dir),
            "--universe",
            str(universe),
            "--start",
            "2020-02",
            "--end",
            "2020-05",
            "--top-n",
            "2",
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    doc = json.loads(out.read_text())
    assert doc["union"] == ["BIGUSDT", "ENDEDUSDT", "MIDUSDT"] and doc["rule_id"].startswith("E-42")
    assert "not a pre-registered parameter" in doc["rule_id"] and doc["params"]["window"] == ["2020-02", "2020-05"]
    assert "OLDUSDTSETTLED" not in doc["union"] and doc["symbols_read"] == 6, "the settled row was never read"
    assert all("OLDUSDTSETTLED" != e["symbol"] for rows in doc["months"].values() for e in rows)
    assert doc["causality"] == CAUSALITY_NOTE and "NOT the trading universe" in doc["rule"]


class TestCommittedScreen:
    """``config/universe_screen.json`` as committed (built from the 2026-10-18 daily backfill)."""

    def test_document_shape_and_labels(self) -> None:
        from cts.data.universe_screen import DEFAULT_SCREEN_PATH, read_screen

        doc = read_screen(DEFAULT_SCREEN_PATH)
        assert doc["rule_id"].startswith("E-42") and "not a pre-registered parameter" in doc["rule_id"]
        assert doc["params"] == {
            "top_n": 40,
            "trailing_days": 30,
            "min_history_days": 60,
            "min_window_obs": 20,
            "window": ["2020-02", "2025-05"],
            "kinds": ["perpetual"],
        }
        months = list(doc["months"])
        assert months[0] == "2020-02" and months[-1] == "2025-05" and len(months) == 64
        assert all(len(rows) <= 40 for rows in doc["months"].values())
        assert all(rows[0]["rank"] == 1 for rows in doc["months"].values() if rows)
        union = set(doc["union"])
        assert union >= {e["symbol"] for rows in doc["months"].values() for e in rows}
        assert union == set(doc["union_month_end"]) | set(doc["daily_extra"]) and doc["union"] == sorted(union)
        assert set(doc["daily_extra"]).isdisjoint(doc["union_month_end"])
        assert all("BTCUSDT" in {e["symbol"] for e in rows} for rows in doc["months"].values())
        assert doc["causality"] == CAUSALITY_NOTE and doc["params"]["kinds"] == ["perpetual"]
        assert list(doc["months_causal"]) == months[1:] and doc["months_causal"]["2021-02"] == doc["months"]["2021-01"]
        assert not any(s.endswith("SETTLED") for s in union), "settled histories are never in the screen"

    def test_depth_matches_the_proposal_burn_in_check(self) -> None:
        from cts.data.universe_screen import read_screen

        counts = read_screen()["candidates_by_month"]
        # proposal §3: "the burn-in checks that at least 30 candidates exist from 2021-02"
        assert all(n >= 30 for m, n in counts.items() if m >= "2021-02"), "fewer than 30 candidates after 2021-02"
        assert all(n >= 40 for m, n in counts.items() if m >= "2020-10")
        assert counts["2020-02"] == 3, "Vision history starts 2020-01: only BTC, ETH and BCH have 60 daily bars"
        assert counts["2021-02"] == 80 and counts["2025-05"] == 380
