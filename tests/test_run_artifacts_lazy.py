"""E-50: the per-bar table as columns, the lazily loaded and releasable run, and the equality of the analyses made
from a run that is read on demand and released with those made from an eagerly loaded one — on the carry fixture."""

from __future__ import annotations

import csv
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import ArtifactsError, PerBarRecord, PerBarTable, RunArtifacts
from cts.analytics.h3 import analyze_h3_run
from cts.research.experiments import _jsonable, e0_sanity
from tests.h3_helpers import h3_fixture_set, run_h3

REPS = 60
ANALYSIS = {"reps": REPS, "seed": 2, "e9_share_level": 0.25, "funding_min_observations": 5}


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ds, _ = h3_fixture_set()
    bt, res = run_h3(tmp_path_factory.mktemp("e50"), ds, "rank_carry", trial_id="e50-rank_carry")
    assert res.status == "completed" and res.fills
    return bt.out_dir


def records_as_the_list_was_read(path: Path) -> list[PerBarRecord]:
    """The reader of ``per_bar.csv`` before E-50: a dictionary row per line, a record built from each."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [
        PerBarRecord(
            close_time_ms=int(r["close_time_ms"]),
            symbol=r["symbol"],
            strategy_id=r["strategy_id"],
            regime=r["regime"],
            target_direction=r["target_direction"],
            position_quantity=float(r["position_quantity"]),
            equity_usd=float(r["equity_usd"]),
            close_usd=float(r.get("close_usd") or "nan"),
        )
        for r in rows
    ]


def same_record(a: PerBarRecord, b: PerBarRecord) -> bool:
    """Field-for-field equality with ``nan == nan`` (the record's own ``==`` is false between two nan closes)."""
    for name in ("close_time_ms", "symbol", "strategy_id", "regime", "target_direction"):
        if getattr(a, name) != getattr(b, name):
            return False
    for name in ("position_quantity", "equity_usd", "close_usd"):
        x, y = getattr(a, name), getattr(b, name)
        if not (x == y or (math.isnan(x) and math.isnan(y))):
            return False
    return True


def dumps(obj: object) -> str:
    return json.dumps(_jsonable(obj), sort_keys=True, default=str)


def grouped(records: list[PerBarRecord]) -> dict[str, list[PerBarRecord]]:
    out: dict[str, list[PerBarRecord]] = {}
    for r in records:
        out.setdefault(r.symbol, []).append(r)
    return out


class TestPerBarTable:
    def test_every_record_field_for_field_as_the_list_held_it(self, run_dir: Path) -> None:
        table = PerBarTable.from_csv(run_dir / "per_bar.csv")
        old = records_as_the_list_was_read(run_dir / "per_bar.csv")
        assert len(table) == len(old) > 0 and len({r.symbol for r in old}) > 1
        assert all(same_record(a, b) for a, b in zip(old, table, strict=True)), "iteration"
        assert all(same_record(old[i], table[i]) for i in range(len(old))), "indexing"
        assert same_record(old[-1], table[-1]) and table == old and table != old[:-1]
        assert table.nbytes == 48 * len(table), "int64 time, four int32 codes, three float64 columns"
        assert table.close_time_ms.tolist() == [r.close_time_ms for r in old]
        assert table.symbols == tuple(sorted({r.symbol for r in old}))

    def test_by_symbol_groups_in_first_appearance_order_each_in_file_order(self, run_dir: Path) -> None:
        table = PerBarTable.from_csv(run_dir / "per_bar.csv")
        old = grouped(records_as_the_list_was_read(run_dir / "per_bar.csv"))
        views = table.by_symbol()
        assert list(views) == list(old), "the symbols in the order they first appear (the former dict's order)"
        for symbol, rows in old.items():
            view = views[symbol]
            assert len(view) == len(rows) and all(same_record(a, b) for a, b in zip(rows, view, strict=True))
            assert view == rows and view.symbols == (symbol,) and view[1:3] == rows[1:3] and view[-1] == rows[-1]
            assert view.close_time_ms.tolist() == [r.close_time_ms for r in rows]
            assert list(view.by_symbol()) == [symbol]

    def test_slices_are_views_and_the_index_is_checked(self, run_dir: Path) -> None:
        table = PerBarTable.from_csv(run_dir / "per_bar.csv")
        old = records_as_the_list_was_read(run_dir / "per_bar.csv")
        assert isinstance(table[3:9], PerBarTable) and table[3:9] == old[3:9] and table[::7] == old[::7]
        assert table[-4:] == old[-4:] and len(table[:0]) == 0 and table[:0] == [] and table[5:9][1:] == old[6:9]
        with pytest.raises(IndexError):
            table[len(table)]
        with pytest.raises(IndexError):
            table[-len(table) - 1]
        assert "rows" in repr(table) and "view" in repr(table[1:2])

    def test_from_records_round_trip_and_the_close_fallbacks(self, tmp_path: Path) -> None:
        records = [
            PerBarRecord(3_599_999, "AAAUSDT", "s/default", "UNKNOWN", "long", 1.5, 10_000.0, 100.0),
            PerBarRecord(3_599_999, "BBBUSDT", "s/default", "BULL", "short", -2.0, 10_000.0, math.nan),
            PerBarRecord(7_199_999, "AAAUSDT", "s/default", "BULL", "flat", 0.0, 10_010.0, 101.0),
        ]
        table = PerBarTable.from_records(records)
        assert len(table) == 3 and all(same_record(a, b) for a, b in zip(records, table, strict=True))
        assert list(table.by_symbol()) == ["AAAUSDT", "BBBUSDT"] and table.symbols == ("AAAUSDT", "BBBUSDT")
        # a file without the close_usd column (older runs) and one with an empty cell both read as nan
        header = "close_time_ms,symbol,strategy_id,regime,target_direction,position_quantity,equity_usd"
        without = tmp_path / "without.csv"
        without.write_text(f"{header}\n1,A,s,R,flat,0,10000\n2,A,s,R,long,1,10001\n", encoding="utf-8")
        t = PerBarTable.from_csv(without)
        assert [math.isnan(r.close_usd) for r in t] == [True, True] and t[1].position_quantity == 1.0
        empty_cell = tmp_path / "empty_cell.csv"
        empty_cell.write_text(
            f"{header},close_usd\n1,A,s,R,flat,0,10000,\n2,A,s,R,long,1,10001,7.5\n", encoding="utf-8"
        )
        t = PerBarTable.from_csv(empty_cell)
        assert math.isnan(t[0].close_usd) and t[1].close_usd == 7.5
        header_only = tmp_path / "header_only.csv"
        header_only.write_text(f"{header},close_usd\n", encoding="utf-8")
        t = PerBarTable.from_csv(header_only)
        assert len(t) == 0 and t.by_symbol() == {} and t.symbols == () and t == [] and t.nbytes == 0

    def test_a_missing_column_or_file_raises_as_the_list_reader_did(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.csv"
        bad.write_text("close_time_ms,symbol\n1,A\n", encoding="utf-8")
        with pytest.raises(KeyError):
            PerBarTable.from_csv(bad)
        with pytest.raises(ArtifactsError):
            PerBarTable.from_csv(tmp_path / "absent.csv")


class TestLazyRun:
    def test_lazy_load_equals_the_eager_load_once_the_collections_are_read(self, run_dir: Path) -> None:
        eager = RunArtifacts.load(run_dir)
        lazy = RunArtifacts.load(run_dir, lazy=True)
        assert eager.loaded and not lazy.loaded
        assert lazy.trial_id == eager.trial_id and lazy.bars == eager.bars and lazy.is_symbol_set
        assert np.array_equal(lazy.equity, eager.equity) and np.array_equal(lazy.close_times, eager.close_times)
        assert lazy.metrics == eager.metrics and lazy.config == eager.config and lazy.trial == eager.trial
        assert lazy.fills == eager.fills and lazy.funding == eager.funding and lazy.allocations == eager.allocations
        assert lazy.forced_closes == eager.forced_closes and lazy.delisting_windows == eager.delisting_windows
        assert lazy.structure_events == eager.structure_events and lazy.symbols == eager.symbols
        assert isinstance(lazy.per_bar, PerBarTable) and lazy.per_bar == eager.per_bar and lazy.loaded
        assert list(lazy.per_bar_by_symbol()) == list(eager.per_bar_by_symbol())
        assert np.array_equal(lazy.gross_equity, eager.gross_equity)

    def test_a_lazy_load_reads_nothing_beyond_the_summary_files(self, run_dir: Path, tmp_path: Path) -> None:
        copy = tmp_path / "copy"
        shutil.copytree(run_dir, copy)
        (copy / "per_bar.csv").unlink()
        (copy / "fills.jsonl").unlink()
        lazy = RunArtifacts.load(copy, lazy=True)  # the per-bar table and the fills are not needed yet
        assert lazy.bars > 0 and lazy.metrics and lazy.strategy_id.startswith("rank_carry") and not lazy.loaded
        assert lazy.funding == RunArtifacts.load(run_dir).funding
        with pytest.raises(ArtifactsError):
            _ = lazy.per_bar
        with pytest.raises(ArtifactsError):
            RunArtifacts.load(copy)

    def test_release_drops_the_collections_and_a_later_read_reloads_the_same_values(self, run_dir: Path) -> None:
        run = RunArtifacts.load(run_dir, lazy=True)
        table, fills, funding, allocations = run.per_bar, run.fills, run.funding, run.allocations
        assert run.loaded
        run.release()
        assert not run.loaded and run.bars > 0 and run.metrics, "the summary stays"
        assert run.per_bar is not table and run.per_bar == table
        assert run.fills == fills and run.funding == funding and run.allocations == allocations and run.loaded
        run.release()
        assert len(run.fills) == len(fills) and "released" not in repr(run)
        eager = RunArtifacts.load(run_dir)
        eager.release()
        assert not eager.loaded and eager.per_bar == table

    def test_release_leaves_a_hand_built_run_alone(self) -> None:
        rows = [PerBarRecord(3_599_999, "AAAUSDT", "s", "UNKNOWN", "flat", 0.0, 10_000.0, 1.0)]
        run = RunArtifacts(
            path=Path("."),
            trial_id="hand",
            initial_equity_usd=10_000.0,
            close_times=np.array([3_599_999], dtype=np.int64),
            equity=np.array([10_000.0]),
            cash=np.zeros(1),
            fees_cum=np.zeros(1),
            funding_cum=np.zeros(1),
            realized_cum=np.zeros(1),
            unrealized=np.zeros(1),
            per_bar=rows,
            fills=[],
            funding=[],
            metrics={},
            config={},
        )
        assert run.loaded and run.per_bar is rows and run.symbols == ("AAAUSDT",)
        assert run.per_bar_by_symbol() == {"AAAUSDT": rows} and run.structure_events == 0
        run.release()
        assert run.loaded and run.per_bar is rows and run.fills == [] and run.allocations == []

    def test_replace_copies_a_run_with_its_loaded_state(self, run_dir: Path) -> None:
        lazy = RunArtifacts.load(run_dir, lazy=True)
        copy = lazy.replace(metrics={**dict(lazy.metrics), "fees_usd": "1"})
        assert copy.metrics["fees_usd"] == "1" and lazy.metrics["fees_usd"] != "1" and copy.trial_id == lazy.trial_id
        assert not copy.loaded and copy.equity is lazy.equity and copy.per_bar == lazy.per_bar and copy.loaded
        loaded = RunArtifacts.load(run_dir).replace(trial_id="other")
        assert loaded.loaded and loaded.trial_id == "other" and loaded.fills == lazy.fills
        loaded.release()
        assert not loaded.loaded and loaded.fills == lazy.fills, "a copy of a directory run is released like one"
        with pytest.raises(TypeError, match="no attribute"):
            lazy.replace(bars=3)

    def test_an_inconsistent_per_bar_table_is_refused_when_it_is_read(self, run_dir: Path, tmp_path: Path) -> None:
        copy = tmp_path / "copy"
        shutil.copytree(run_dir, copy)
        lines = (copy / "per_bar.csv").read_text(encoding="utf-8").splitlines()
        cells = lines[1].split(",")
        cells[0] = "1"  # a close equity.csv lacks
        lines[1] = ",".join(cells)
        (copy / "per_bar.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        with pytest.raises(ArtifactsError, match="a close that equity.csv lacks"):
            RunArtifacts.load(copy)
        lazy = RunArtifacts.load(copy, lazy=True)
        with pytest.raises(ArtifactsError, match="a close that equity.csv lacks"):
            _ = lazy.per_bar


class TestAnalysesAgree:
    def test_the_h3_analysis_of_a_run_read_on_demand_equals_the_eager_one(self, run_dir: Path) -> None:
        eager = RunArtifacts.load(run_dir)
        lazy = RunArtifacts.load(run_dir, lazy=True)
        he = analyze_h3_run(eager, **ANALYSIS)  # type: ignore[arg-type]
        hl = analyze_h3_run(lazy, **ANALYSIS)  # type: ignore[arg-type]
        lazy.release()
        assert hl.run is lazy and not hl.run.loaded, "the analysis stands without the collections"
        assert dumps(hl.to_dict()) == dumps(he.to_dict())
        assert hl.decomposition.ties_to_the_cent and hl.closed_symbol_trades == he.closed_symbol_trades
        # what the campaign reads after the release re-reads the files and agrees with the eager run
        assert len(hl.run.fills) == len(he.run.fills) and hl.run.funding == he.run.funding
        last = next(r.close_usd for r in reversed(eager.per_bar) if r.symbol == "BTCUSDT")
        lazy.release()
        assert dumps(e0_sanity(lazy, last).to_dict()) == dumps(e0_sanity(eager, last).to_dict())
