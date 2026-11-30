"""E-78: the runner of family H7's development grid (``cts/research/campaign_h7.py``, its script
``scripts/experiments/run_h7_dev_grid.py``).

What it reads from the draft (``docs/HYPOTHESIS_H7.md`` §8.1 ``grid`` and ``h7.development_grid``) and what it refuses
there; each point's warm-up need; the dry run, which plans the fifteen points and reads no market data; where it
refuses to write; and the real path end to end on a tiny synthetic grid (three points, a four-day window in the train
split): each point registered under ``H7-dev`` before it runs, train-only and uncounted, E6 evaluated on the three
Sharpes as the document says, a completed point reused and a point that did not complete retried under ``-r2``.

Synthetic stores in temporary directories only: no data store, no ``CTS_DATA_DIR``, no bar outside the train split, and
the program's registry is never opened.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.experiments.run_h7_dev_grid as cli
from cts.analytics.artifacts import RunArtifacts
from cts.analytics.run_analysis import analyze_run
from cts.backtest.splits import Splits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, format_utc, parse_utc
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.research.campaign_h7 import (
    DEV_GRID_OUTPUT_DIR,
    H7_DEV_SPEC,
    DevGridSpec,
    check_places,
    plan_dev_grid,
    read_dev_grid_document,
    warmup_need_bars,
)
from cts.research.e71_launcher import main_worktree
from cts.research.experiments import ExperimentError, plateau
from cts.strategies.catalog import load_strategy
from cts.validation.families import hypothesis_document_for
from cts.validation.gate import GateError
from cts.validation.registry import DEFAULT_REGISTRY_PATH, TrialRegistry
from tests.momentum_fixtures import bars_with_daily_closes
from tests.portfolio_helpers import settlements_every, write_bars, write_funding, write_registry
from tests.test_lowvol_strategies import DESIGN, lowvol_closes

ROOT = Path(__file__).resolve().parents[1]
H7_DOC = hypothesis_document_for("H7")
SPLITS = Splits.load()

# ---- a tiny grid in the train split -------------------------------------------------------------------------------

DAY0_MS = parse_utc("2023-06-01T00:00:00.000Z")
DAYS = 100
WINDOW_FIRST_DAY = 96
TINY_WINDOW = (
    format_utc(DAY0_MS + WINDOW_FIRST_DAY * MS_PER_DAY),
    format_utc(DAY0_MS + DAYS * MS_PER_DAY - 1),
)
TINY_WARMUP_BARS = WINDOW_FIRST_DAY * 24
TINY = DevGridSpec(
    family="H7",
    hypothesis_id="H7-dev",
    strategy="lowvol_beta_balanced",
    variant_label="H7a",
    lookback_days=(21, 30, 42),
    top_n=(5,),
    primary=(30, 5),
    quantile_pct=20,
    development_window_utc=TINY_WINDOW,
    trial_prefix="tiny",
)
SYMBOLS = ("BTCUSDT", "LOWAUSDT", "LOWBUSDT", "MIDAUSDT", "MIDBUSDT", "HIGHAUSDT", "HIGHBUSDT")


def document_copy(directory: Path, *replacements: tuple[str, str]) -> Path:
    """A copy of the draft with each ``(old, new)`` replaced exactly once."""
    text = H7_DOC.read_text(encoding="utf-8")
    for old, new in replacements:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "HYPOTHESIS_H7.md"
    path.write_text(text, encoding="utf-8")
    return path


def tiny_document(directory: Path, *extra: tuple[str, str]) -> Path:
    """The draft with its grid and development block set to :data:`TINY`'s."""
    return document_copy(
        directory,
        (
            "  volatility_lookback_days: [15, 21, 30, 42, 60]\n  universe_top_n: [24, 30, 36]\n",
            "  volatility_lookback_days: [21, 30, 42]\n  universe_top_n: [5]\n",
        ),
        (
            "axes: {volatility_lookback_days: [15, 21, 30, 42, 60], universe_top_n: [24, 30, 36]}",
            "axes: {volatility_lookback_days: [21, 30, 42], universe_top_n: [5]}",
        ),
        (
            'window: {start: "2020-08-01T00:00:00.000Z", end: "2024-01-31T23:59:59.999Z", split: train, days: 1279}',
            f'window: {{start: "{TINY_WINDOW[0]}", end: "{TINY_WINDOW[1]}", split: train, days: 4}}',
        ),
        ("    primary: [30, 30]\n", "    primary: [30, 5]\n"),
        ("    warmup_bars: 2400\n", f"    warmup_bars: {TINY_WARMUP_BARS}\n"),
        ("    trial_prefix: h7dev\n", "    trial_prefix: tiny\n"),
        *extra,
    )


def tiny_bars() -> dict[str, list[Bar]]:
    closes = lowvol_closes(DAYS)
    return {s: bars_with_daily_closes(s, 0, closes[s], quote_volume=DESIGN[s][3], day0_ms=DAY0_MS) for s in SYMBOLS}


def tiny_store(tmp_path: Path) -> tuple[Path, Path, Path]:
    """``(data dir, symbol registry CSV, symbol list)`` of the tiny store: bars, mark bars and 8-hourly funding."""
    data = tmp_path / "data"
    bars_by = tiny_bars()
    for symbol, bars in bars_by.items():
        write_bars(data, bars)
        write_bars(data, bars, dataset=Dataset.MARK_PRICE_KLINES)
        write_funding(data, symbol, settlements_every(bars, 8, rate=Decimal("0.0001")), 8)
    registry_csv = tmp_path / "symbols.csv"
    write_registry(registry_csv, {s: (bars[0].open_time_ms, None) for s, bars in bars_by.items()})
    symbols = tmp_path / "symbols.txt"
    symbols.write_text("\n".join(SYMBOLS) + "\n", encoding="utf-8")
    return data, registry_csv, symbols


# ---- what the runner reads from the document -----------------------------------------------------------------------


class TestTheDocument:
    def test_the_draft_is_read_as_the_specs_grid(self) -> None:
        doc = read_dev_grid_document(H7_DEV_SPEC, H7_DOC, root=ROOT)
        assert doc.pre.hypothesis_family == "H7" and not doc.pre.is_frozen
        assert doc.window_ms == H7_DEV_SPEC.development_window_ms()
        assert tuple(format_utc(t) for t in doc.window_ms) == ("2020-08-01T00:00:00.000Z", "2024-01-31T23:59:59.999Z")
        assert doc.warmup_bars == 2400
        assert doc.risk_path == ROOT / "config" / "risk" / "h3.yaml"
        assert doc.execution_path == ROOT / "config" / "execution" / "h3_research.yaml"
        # E6's levels: H1's, through the gate's never-looser check
        assert doc.thresholds.kill_levels["e6_plateau_score_min"] == 0.6
        assert doc.thresholds.plateau_max_cliff_drop == 0.30

    @pytest.mark.parametrize(
        ("old", "new", "says"),
        [
            ("  universe_top_n: [24, 30, 36]\n", "  universe_top_n: [20, 30, 40]\n", "§8.1 grid"),
            ("    primary: [30, 30]\n", "    primary: [21, 30]\n", "primary"),
            ("    trial_prefix: h7dev\n", "    trial_prefix: other\n", "trial_prefix"),
            ("    hypothesis_id: H7-dev\n", "    hypothesis_id: H7\n", "hypothesis_id"),
            (
                'window: {start: "2020-08-01T00:00:00.000Z"',
                'window: {start: "2020-09-01T00:00:00.000Z"',
                "window",
            ),
            ("    cost_multiplier: 1.0\n", "    cost_multiplier: 2.0\n", "cost_multiplier"),
            ("    warmup_bars: 2400\n", "    warmup_bars: 0\n", "warmup_bars must be a positive integer"),
            ("hypothesis_family: H7\n", "hypothesis_family: H8\n", "governs family H8"),
            ("  development_grid:\n", "  development_grid_renamed:\n", "no h7.development_grid block"),
        ],
    )
    def test_a_document_that_is_not_the_specs_is_refused(self, tmp_path: Path, old: str, new: str, says: str) -> None:
        with pytest.raises(ExperimentError, match=says):
            read_dev_grid_document(H7_DEV_SPEC, document_copy(tmp_path, (old, new)), root=ROOT)

    def test_a_looser_kill_level_is_refused_by_the_gates_check(self, tmp_path: Path) -> None:
        looser = document_copy(tmp_path, ("  e6_plateau_score_min: 0.6\n", "  e6_plateau_score_min: 0.5\n"))
        with pytest.raises(GateError, match="loosens the H1 thresholds"):
            read_dev_grid_document(H7_DEV_SPEC, looser, root=ROOT)

    @pytest.mark.parametrize("status", ["CLOSED BEFORE THE FREEZE (test)", "WITHDRAWN (test)"])
    def test_a_closed_or_withdrawn_document_is_refused(self, tmp_path: Path, status: str) -> None:
        path = document_copy(tmp_path, ("**Status: DRAFT (E-78, 2026-11-30); not frozen.**", f"**Status: {status}.**"))
        with pytest.raises(ExperimentError, match=r"is (closed|withdrawn): the H7 development grid"):
            read_dev_grid_document(H7_DEV_SPEC, path, root=ROOT)
        with pytest.raises(ExperimentError, match="is missing"):
            read_dev_grid_document(H7_DEV_SPEC, tmp_path / "absent.md", root=ROOT)


class TestTheWarmUp:
    def test_each_points_need_by_h5s_arithmetic(self) -> None:
        needs = {
            key: warmup_need_bars(H7_DEV_SPEC.strategy_config(H7_DEV_SPEC.request(key))) for key in H7_DEV_SPEC.points()
        }
        assert {k: v for k, v in needs.items() if k[0] != 60} == {k: 2184 for k in needs if k[0] != 60}
        assert {k: v for k, v in needs.items() if k[0] == 60} == {(60, n, 20): 2208 for n in (24, 30, 36)}
        assert (60 + 31) * 24 == 2184 and (61 + 31) * 24 == 2208, "docs/HYPOTHESIS_H5.md §6: (60 + 31) × 24"
        assert max(needs.values()) <= 2400, "the document's 2,400 bars cover every point"

    def test_the_twin_has_no_beta_and_its_need_is_the_universes(self) -> None:
        assert warmup_need_bars(load_strategy("naive_lowvol", "default")) == 2184


class TestThePlan:
    def test_fifteen_points_on_the_documents_window(self, tmp_path: Path) -> None:
        doc = read_dev_grid_document(H7_DEV_SPEC, H7_DOC, root=ROOT)
        plan = plan_dev_grid(H7_DEV_SPEC, doc, SPLITS, registry_path=tmp_path / "trials.db")
        assert [p.key for p in plan.points] == list(H7_DEV_SPEC.points())
        assert [p.trial_id for p in plan.points] == [
            f"h7dev-grid-h7a-l{lb}n{n}" for lb in (15, 21, 30, 42, 60) for n in (24, 30, 36)
        ]
        centre = next(p for p in plan.points if p.key == (30, 30, 20))
        assert centre.config_hash == load_strategy("lowvol_beta_balanced", "default").config_hash
        assert len({p.config_hash for p in plan.points}) == 15
        assert format_utc(plan.warmup_start_ms) == "2020-04-23T00:00:00.000Z"
        assert SPLITS.overlapping(plan.warmup_start_ms, plan.end_ms) == ("train",)
        text = "\n".join(plan.lines())
        assert "H7a lowvol_beta_balanced under H7-dev, 15 points, 1x costs" in text
        assert "window 2020-08-01T00:00:00.000Z → 2024-01-31T23:59:59.999Z (train only)" in text
        assert "warm-up 2400 bars from 2020-04-23T00:00:00.000Z (train only), the largest need 2208 bars" in text
        assert "plateau score is below 0.6 or any adjacent drop exceeds 30% of the grid's maximum" in text
        assert "not counted by rule R1" in text and str(tmp_path / "trials.db") in text
        assert not (tmp_path / "trials.db").exists()

    def test_a_warm_up_below_a_points_need_is_refused(self, tmp_path: Path) -> None:
        path = document_copy(tmp_path, ("    warmup_bars: 2400\n", "    warmup_bars: 2200\n"))
        doc = read_dev_grid_document(H7_DEV_SPEC, path, root=ROOT)
        with pytest.raises(ExperimentError, match="grid-h7a-l60n24 needs 2208 bars of warm-up"):
            plan_dev_grid(H7_DEV_SPEC, doc, SPLITS, registry_path=tmp_path / "trials.db")

    def test_a_warm_up_outside_the_train_split_is_refused(self, tmp_path: Path) -> None:
        early = dataclasses.replace(
            TINY, development_window_utc=("2020-03-01T00:00:00.000Z", "2020-03-04T23:59:59.999Z")
        )
        path = tiny_document(
            tmp_path,
            (
                f'start: "{TINY_WINDOW[0]}", end: "{TINY_WINDOW[1]}"',
                'start: "2020-03-01T00:00:00.000Z", end: "2020-03-04T23:59:59.999Z"',
            ),
        )
        doc = read_dev_grid_document(early, path, root=ROOT)
        with pytest.raises(ExperimentError, match="starts at 2019-11-26T00:00:00.000Z, outside the train split"):
            plan_dev_grid(early, doc, SPLITS, registry_path=tmp_path / "trials.db")
        # an intersection is not containment: the warm-up touches the train split alone and still begins before it
        assert SPLITS.overlapping(parse_utc("2019-11-26T00:00:00.000Z"), parse_utc("2020-03-04T23:59:59.999Z")) == (
            "train",
        )


class TestWhereItWrites:
    def test_scratch_paths_are_admitted(self, tmp_path: Path) -> None:
        check_places(
            registry=tmp_path / "r" / "trials.db", artifacts_dir=tmp_path / "a", data_dir=tmp_path / "d", root=ROOT
        )

    def test_the_programs_registry_is_refused(self, tmp_path: Path) -> None:
        programs = [DEFAULT_REGISTRY_PATH, ROOT / "state" / "trials.db"]
        main = main_worktree(ROOT)
        if main is not None:
            programs.append(main / "state" / "trials.db")
        for registry in programs:
            with pytest.raises(ExperimentError, match="is the program's registry"):
                check_places(registry=registry, artifacts_dir=tmp_path / "a", data_dir=None, root=ROOT)

    def test_nothing_inside_the_data_store_and_no_cts_data_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = tmp_path / "data"
        with pytest.raises(ExperimentError, match="registry .* lies inside the data store"):
            check_places(registry=data / "trials.db", artifacts_dir=tmp_path / "a", data_dir=data, root=ROOT)
        with pytest.raises(ExperimentError, match="artifacts directory .* lies inside the data store"):
            check_places(registry=tmp_path / "trials.db", artifacts_dir=data, data_dir=data, root=ROOT)
        monkeypatch.setenv("CTS_DATA_DIR", str(data))
        with pytest.raises(ExperimentError, match="CTS_DATA_DIR is set"):
            check_places(registry=tmp_path / "trials.db", artifacts_dir=tmp_path / "a", data_dir=None, root=ROOT)


# ---- the command ---------------------------------------------------------------------------------------------------


class TestTheDryRun:
    def test_it_plans_fifteen_points_and_reads_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def no_read(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("the dry run opened the store or the registry")

        monkeypatch.setattr(cli, "SilverStore", no_read)
        monkeypatch.setattr(cli, "bootstrap_registry", no_read)
        argv = ["--dry-run", "--registry", str(tmp_path / "r" / "trials.db"), "--artifacts-dir", str(tmp_path / "a")]
        assert cli.main([*argv, "--data-dir", str(tmp_path / "no-such-store")]) == 0
        out = capsys.readouterr().out
        ids = [line.split(":")[0].strip() for line in out.splitlines() if line.startswith("  h7dev-")]
        assert ids == [f"h7dev-grid-h7a-l{lb}n{n}" for lb in (15, 21, 30, 42, 60) for n in (24, 30, 36)]
        assert "(draft document " in out and "train only" in out
        assert list(tmp_path.iterdir()) == [], "the dry run writes nothing"

    def test_its_refusals_exit_2_before_anything_is_planned(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = ["--registry", str(DEFAULT_REGISTRY_PATH), "--artifacts-dir", str(tmp_path / "a"), "--dry-run"]
        assert cli.main(argv) == 2
        assert capsys.readouterr().err.startswith("refused: ") and not (tmp_path / "a").exists()
        assert cli.main(["--registry", str(tmp_path / "trials.db"), "--artifacts-dir", str(tmp_path / "a")]) == 2
        assert "--data-dir is required" in capsys.readouterr().err
        other = document_copy(tmp_path / "doc", ("  universe_top_n: [24, 30, 36]\n", "  universe_top_n: [24, 30]\n"))
        argv = ["--dry-run", "--registry", str(tmp_path / "trials.db"), "--artifacts-dir", str(tmp_path / "a")]
        assert cli.main([*argv, "--hypothesis", str(other)]) == 2
        assert "is not the spec's" in capsys.readouterr().err
        assert not (tmp_path / "trials.db").exists()


class TestTheRealPath:
    """Three points (lookback 21, 30, 42 at ``top_n`` 5), a four-day window of 2023 with 96 days of warm-up."""

    def _argv(self, tmp_path: Path, document: Path) -> list[str]:
        data, registry_csv, symbols = (
            tiny_store(tmp_path)
            if not (tmp_path / "data").exists()
            else (
                tmp_path / "data",
                tmp_path / "symbols.csv",
                tmp_path / "symbols.txt",
            )
        )
        return [
            "--data-dir",
            str(data),
            "--registry",
            str(tmp_path / "state" / "trials.db"),
            "--artifacts-dir",
            str(tmp_path / "artifacts"),
            "--hypothesis",
            str(document),
            "--symbols-file",
            str(symbols),
            "--symbol-registry",
            str(registry_csv),
        ]

    def test_end_to_end(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        document = tiny_document(tmp_path / "doc")
        argv = self._argv(tmp_path, document)
        assert cli.main(argv, spec=TINY) == 0
        out = capsys.readouterr().out
        ids = [f"tiny-grid-h7a-l{lb}n5" for lb in (21, 30, 42)]
        assert all(f"run {tid}: lowvol_beta_balanced/default" in out for tid in ids), out
        out_dir = tmp_path / "artifacts" / DEV_GRID_OUTPUT_DIR
        assert sorted(p.name for p in out_dir.iterdir()) == [
            "E6.json",
            "registry_export.json",
            "runs.json",
            "summary.md",
        ]

        # every point registered under H7-dev, train-only and uncounted, with the document's warm-up and window
        with TrialRegistry(tmp_path / "state" / "trials.db") as registry:
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 278)
            rows = {tid: registry.get(tid) for tid in ids}
            for tid, row in rows.items():
                assert row is not None and row.status == "completed", tid
                assert row.hypothesis_id == "H7-dev" and not row.reads_validation and row.split == "train"
                assert (row.window_start_ms, row.window_end_ms) == TINY.development_window_ms()
                assert row.warmup_bars == TINY_WARMUP_BARS and row.purpose == "plateau"
                assert (
                    row.config_hash
                    == TINY.strategy_config(
                        TINY.request(next(k for k in TINY.points() if f"l{k[0]}n" in tid))
                    ).config_hash
                )
                assert "sharpe_naive" in json.loads(str(row.metrics_json)), "the statistics join the row"

        # E6, recomputed from the runs' own artifacts
        runs = json.loads((out_dir / "runs.json").read_text(encoding="utf-8"))
        sharpes = {}
        for label, run in runs.items():
            recomputed = analyze_run(
                RunArtifacts.load(tmp_path / "artifacts" / "runs" / run["trial_id"]), bootstrap=False
            )
            assert run["sharpe_naive"] == recomputed.metrics.sharpe_naive, label
            assert run["metrics"]["fills"] > 0 and run["metrics"]["allocation"]["decision_days"] == 4, label
            sharpes[tuple(run["key"])] = run["sharpe_naive"]
        expected = plateau(sharpes, 0.30)
        e6 = json.loads((out_dir / "E6.json").read_text(encoding="utf-8"))
        assert e6["id"] == "E6" and e6["variant"] == "lowvol_beta_balanced" and e6["trial_ids"] == ids
        assert e6["kill_criterion"].startswith("plateau score < 0.6 or any cliff > 30 %")
        assert e6["values"]["plateau_score"] == expected.score
        assert len(e6["values"]["cliffs"]) == len(expected.cliffs)
        fires = expected.score is None or expected.score < 0.6 or bool(expected.cliffs)
        assert e6["status"] == ("kill" if fires else "pass")
        assert any("a kill only, never a selection" in note for note in e6["notes"])
        assert f"E6 {e6['status']}" in out and "registry count_all after the grid: 88" in out

        # a second run reuses every completed point and spends nothing
        assert cli.main(argv, spec=TINY) == 0
        out = capsys.readouterr().out
        assert all(f"reuse {tid}" in out for tid in ids) and "run tiny-" not in out
        assert json.loads((out_dir / "E6.json").read_text(encoding="utf-8")) == e6

        # a point whose run did not complete keeps its row and is retried under -r2
        with TrialRegistry(tmp_path / "state" / "trials.db") as registry:
            registry.complete(ids[1], "failed", error="E-78 test: a crashed run")
        assert cli.main(argv, spec=TINY) == 0
        out = capsys.readouterr().out
        assert f"run {ids[1]}-r2" in out and f"reuse {ids[0]}" in out and f"reuse {ids[2]}" in out
        with TrialRegistry(tmp_path / "state" / "trials.db") as registry:
            assert registry.count_all(all_splits=True) == 279 and registry.count_all() == 88
            assert registry.get(ids[1]).status == "failed"  # type: ignore[union-attr]
            assert registry.get(f"{ids[1]}-r2").status == "completed"  # type: ignore[union-attr]
        e6_again = json.loads((out_dir / "E6.json").read_text(encoding="utf-8"))
        assert e6_again["trial_ids"] == [ids[0], f"{ids[1]}-r2", ids[2]]
        assert e6_again["values"]["grid_sharpes"] == e6["values"]["grid_sharpes"], "the same run, made again"

    def test_a_window_past_the_train_split_is_refused_before_any_row(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        later = dataclasses.replace(
            TINY, development_window_utc=("2024-02-01T00:00:00.000Z", "2024-02-04T23:59:59.999Z")
        )
        document = tiny_document(
            tmp_path / "doc",
            (
                f'start: "{TINY_WINDOW[0]}", end: "{TINY_WINDOW[1]}"',
                'start: "2024-02-01T00:00:00.000Z", end: "2024-02-04T23:59:59.999Z"',
            ),
        )
        assert cli.main(self._argv(tmp_path, document), spec=later) == 2
        err = capsys.readouterr().err
        assert "on the train split only; the window touches validation" in err
        assert not (tmp_path / "state").exists() and not (tmp_path / "artifacts").exists()

    def test_the_tiny_window_lies_in_the_train_split(self) -> None:
        start, end = TINY.development_window_ms()
        assert SPLITS.overlapping(start - TINY_WARMUP_BARS * MS_PER_HOUR, end) == ("train",)
        assert start - TINY_WARMUP_BARS * MS_PER_HOUR == DAY0_MS
