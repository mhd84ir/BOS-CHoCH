"""The H4 freeze, sheet D5: a run's ``per_bar.csv``, ``audit.jsonl`` and the other large files may be gzipped after the
run; :class:`~cts.analytics.artifacts.RunArtifacts` reads ``<name>.gz`` when the plain file is absent, the analysis of
such a run is byte for byte the analysis of the plain one, and nothing changes for a plain file."""

from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

import pytest

from cts.analytics.artifacts import ArtifactsError, PerBarTable, RunArtifacts
from cts.analytics.h3 import analyze_h3_run
from cts.backtest.result import artifact_file_exists, open_artifact_text, read_jsonl
from cts.research.experiments import _jsonable
from tests.h3_helpers import h3_fixture_set, run_h3

ANALYSIS = {"reps": 60, "seed": 2, "e9_share_level": 0.25, "funding_min_observations": 5}


def gzip_in_place(path: Path) -> None:
    with path.open("rb") as src, gzip.open(path.with_name(path.name + ".gz"), "wb") as dst:
        shutil.copyfileobj(src, dst)
    path.unlink()


def analysis_text(run_dir: Path) -> str:
    """The analysis file's text with the run's own directory, the one thing that differs between two copies of a run."""
    h = analyze_h3_run(RunArtifacts.load(run_dir), **ANALYSIS)  # type: ignore[arg-type]
    return json.dumps(_jsonable(h.to_dict()), indent=2, sort_keys=True, default=str).replace(str(run_dir), "<run>")


@pytest.fixture(scope="module")
def plain_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ds, _ = h3_fixture_set()
    bt, res = run_h3(tmp_path_factory.mktemp("d5"), ds, "rank_carry", trial_id="d5-rank_carry")
    assert res.status == "completed" and res.fills
    return bt.out_dir


@pytest.fixture
def gz_copy(plain_run: Path, tmp_path: Path) -> Path:
    """The same run under another directory name with ``per_bar.csv`` and ``audit.jsonl`` compressed, as the H3 decision
    campaign's directories are."""
    copy = tmp_path / plain_run.name
    shutil.copytree(plain_run, copy)
    gzip_in_place(copy / "per_bar.csv")
    gzip_in_place(copy / "audit.jsonl")
    return copy


class TestTransparentRead:
    def test_the_analysis_of_a_gzipped_run_is_byte_identical(self, plain_run: Path, gz_copy: Path) -> None:
        assert not (gz_copy / "per_bar.csv").exists() and (gz_copy / "per_bar.csv.gz").is_file()
        assert not (gz_copy / "audit.jsonl").exists() and (gz_copy / "audit.jsonl.gz").is_file()
        assert analysis_text(gz_copy) == analysis_text(plain_run)

    def test_the_table_and_the_lazy_load_read_the_same_rows(self, plain_run: Path, gz_copy: Path) -> None:
        plain = RunArtifacts.load(plain_run)
        lazy = RunArtifacts.load(gz_copy, lazy=True)
        assert not lazy.loaded
        assert isinstance(lazy.per_bar, PerBarTable) and len(lazy.per_bar) == len(plain.per_bar) > 0
        assert [repr(r) for r in lazy.per_bar] == [repr(r) for r in plain.per_bar]
        lazy.release()
        assert not lazy.loaded and len(lazy.per_bar) == len(plain.per_bar), "released, then read again from the .gz"
        direct = PerBarTable.from_csv(gz_copy / "per_bar.csv")
        assert direct.symbols == PerBarTable.from_csv(plain_run / "per_bar.csv").symbols

    def test_every_jsonl_and_the_equity_file_may_be_compressed(self, plain_run: Path, tmp_path: Path) -> None:
        copy = tmp_path / plain_run.name
        shutil.copytree(plain_run, copy)
        names = ["equity.csv", "per_bar.csv", *sorted(p.name for p in copy.glob("*.jsonl"))]
        assert {"fills.jsonl", "funding.jsonl", "allocations.jsonl", "rejected_excess.jsonl"} <= set(names)
        for name in names:
            gzip_in_place(copy / name)
        assert not list(copy.glob("*.jsonl")) and not list(copy.glob("*.csv"))
        assert analysis_text(copy) == analysis_text(plain_run)
        plain, compressed = RunArtifacts.load(plain_run), RunArtifacts.load(copy)
        assert compressed.fills == plain.fills and compressed.funding == plain.funding
        assert compressed.allocations == plain.allocations and compressed.load_decisions() == plain.load_decisions()
        assert compressed.structure_events == plain.structure_events
        assert compressed.forced_closes == plain.forced_closes
        assert compressed.delisting_windows == plain.delisting_windows


class TestNothingChangesForAPlainFile:
    def test_the_plain_file_wins_when_both_exist(self, tmp_path: Path) -> None:
        plain = tmp_path / "x.jsonl"
        plain.write_text('{"a": 1}\n', encoding="utf-8")
        with gzip.open(tmp_path / "x.jsonl.gz", "wt", encoding="utf-8") as fh:
            fh.write('{"a": 2}\n')
        assert read_jsonl(plain) == [{"a": 1}]
        plain.unlink()
        assert read_jsonl(plain) == [{"a": 2}], "and the .gz is read once it is the only one"
        assert artifact_file_exists(plain)

    def test_neither_file_is_the_plain_files_error(self, tmp_path: Path) -> None:
        missing = tmp_path / "x.csv"
        assert not artifact_file_exists(missing)
        with pytest.raises(FileNotFoundError, match=r"x\.csv"):
            open_artifact_text(missing)
        with pytest.raises(ArtifactsError, match="cannot read"):
            PerBarTable.from_csv(missing)

    def test_a_truncated_gz_is_an_error_and_never_a_short_table(self, plain_run: Path, gz_copy: Path) -> None:
        compressed = gz_copy / "per_bar.csv.gz"
        compressed.write_bytes(compressed.read_bytes()[: compressed.stat().st_size // 2])
        with pytest.raises(ArtifactsError, match="cannot read"):
            PerBarTable.from_csv(gz_copy / "per_bar.csv")

    def test_newlines_reach_the_reader_as_in_the_plain_file(self, tmp_path: Path) -> None:
        path = tmp_path / "x.csv"
        with gzip.open(tmp_path / "x.csv.gz", "wb") as fh:
            fh.write(b"a,b\r\n1,2\r\n")
        with open_artifact_text(path, newline="") as text:
            assert text.read() == "a,b\r\n1,2\r\n"
