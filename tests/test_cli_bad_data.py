"""E-67 (2026-11-11): ``python -m cts.backtest`` reports a damaged data file and an unusable trial ceiling as errors.

Two records left this open. E-65 (``docs/decisions/program_closure.md`` §9): a damaged kline, mark or funding file is
refused before the trial is registered, but the CLI caught none of the exceptions, so the process exited 1 with a
traceback, the code a run that ends ``failed`` also gives; and a null funding rate was refused with a bare
``decimal.InvalidOperation`` that named no file. E-62: a governing document whose ``trial_budget.ceiling`` is not an
integer raises ``HypothesisDocumentError`` when a harness reads the ceiling, before a row is registered, and the CLI did
not catch that either. These are bad inputs, and the CLI's convention for bad inputs is one line ``error: …`` on stderr
and exit code 2.

What these tests pin, on fixtures under ``tmp_path`` (January 2024, inside the train split, test family ``HX``):

* a mis-ordered file and a null price (a null rate for funding) in each of the three datasets, through both harness
  paths the CLI has (one symbol; a symbol set): exit 2, nothing on stdout, exactly the line ``error: <the loader's
  message>`` on stderr, no row, no run directory;
* the same for a governing document without an integer ceiling (train-only windows; a validation window is refused
  earlier by the guard, exit 3, which ``tests/test_frozen_means_parsed.py`` pins);
* the process: exit 2 and one line, no traceback;
* a null funding rate is a ``DataIntegrityError`` naming the symbol, the dataset and the first instant, in both
  harnesses' loaders (``funding_from_frame``), and still comes before the trial is registered;
* exit codes 0, 1 and 3 mean what they meant: an intact store runs (0); a run that fails inside its loop leaves
  ``main`` as its exception after its row is completed ``failed`` (the process exits 1); the test-split lock still
  refuses first (3), on a damaged store too.
"""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from cts.backtest import __main__ as cli
from cts.backtest.dataset import load_market_data_set
from cts.backtest.harness import funding_from_frame, load_market_data
from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, ROOT
from cts.data.binance_vision import Dataset
from cts.data.loader import DataIntegrityError, SilverStore
from cts.validation.registry import TrialRegistry
from tests import test_fail_closed_reads as e65
from tests.decided_helpers import UNDECIDED_ID, govern_undecided_family
from tests.synthetic import START_MS
from tests.test_fail_closed_reads import END_MS, SET, _damage, _month_file, _write_store

TRIAL = "e67-cli"
DATASETS = (Dataset.KLINES, Dataset.MARK_PRICE_KLINES, Dataset.FUNDING_RATE)
CASES = [(damage, dataset) for dataset in DATASETS for damage in ("mis-ordered", "null")]
#: one symbol, or a symbol set (two symbols, the second damaged): the two harness paths of the CLI
PATHS = {"single": ("BTCUSDT",), "set": SET}
#: what the E-62 case ``no-ceiling`` replaces in the frozen copy: the block keeps ``trial_budget`` and loses its ceiling
NO_CEILING = ("  ceiling: 150\n", "  ceiling_was: 150\n")
CEILING_ERROR = "8.1 block: 'ceiling' must be an integer"


def _store(tmp_path: Path, path: str) -> tuple[SilverStore, str]:
    """The fixture store of the path and the symbol a test damages (the set's second)."""
    symbols = PATHS[path]
    return _write_store(tmp_path, symbols), symbols[-1]


def _args(tmp_path: Path, path: str, *extra: str) -> list[str]:
    symbols = [arg for symbol in PATHS[path] for arg in ("--symbol", symbol)]
    registry = ["--symbol-registry", str(tmp_path / "symbols.csv")] if path == "set" else []
    return [
        "--strategy",
        "buy_hold",
        "--hypothesis-id",
        UNDECIDED_ID,
        "--trial-id",
        TRIAL,
        *symbols,
        *registry,
        "--start",
        "2024-01-01",
        "--end",
        "2024-01-02T23:59:59.999Z",
        "--warmup-bars",
        "0",
        "--data-dir",
        str(tmp_path / "data"),
        "--artifacts-dir",
        str(tmp_path / "artifacts"),
        "--registry",
        str(tmp_path / "trials.db"),
        "--quiet",
        *extra,
    ]


def _message(store: SilverStore, symbol: str, dataset: Dataset, damage: str) -> str:
    """What the loader says of the damage :func:`_damage` does: it repeats or nulls the file's row 5."""
    if damage == "null" and dataset != Dataset.FUNDING_RATE:
        return "close: null price/amount in silver row"
    column = "funding_time_ms" if dataset == Dataset.FUNDING_RATE else "open_time_ms"
    instant = pl.read_parquet(_month_file(store, symbol, dataset))[column][5]
    if damage == "null":
        return f"{symbol} fundingRate: 1 rows hold a null funding_rate (first at {instant})"
    what = f"{symbol} {dataset}" if dataset == Dataset.FUNDING_RATE else f"{symbol} {dataset} 1h"
    return f"{what}: 1 rows break strict ordering/uniqueness on {column} (first at {instant})"


def _nothing_registered(tmp_path: Path) -> None:
    with TrialRegistry(tmp_path / "trials.db") as registry:
        assert registry.get(TRIAL) is None and registry.count(UNDECIDED_ID, all_splits=True) == 0
        assert registry.trials(status="running") == []
    assert not (tmp_path / "artifacts" / "runs" / TRIAL).exists()


def _process(tmp_path: Path, argv: list[str], *, code: str | None = None) -> subprocess.CompletedProcess[str]:
    command = ["-m", "cts.backtest"] if code is None else ["-c", code]
    env = {k: v for k, v in os.environ.items() if k != "CTS_DATA_DIR"}
    return subprocess.run(
        [sys.executable, *command, *argv],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


# --------------------------------------------------------------------------------------
# a damaged file
# --------------------------------------------------------------------------------------


class TestADamagedFile:
    @pytest.mark.parametrize("path", sorted(PATHS))
    @pytest.mark.parametrize(("damage", "dataset"), CASES)
    def test_is_one_error_line_and_exit_2_and_registers_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], path: str, damage: str, dataset: Dataset
    ) -> None:
        store, symbol = _store(tmp_path, path)
        expected = _message(store, symbol, dataset, damage)
        _damage(store, symbol, dataset, damage)
        assert cli.main(_args(tmp_path, path)) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == f"error: {expected}\n"
        _nothing_registered(tmp_path)

    @pytest.mark.parametrize(("damage", "dataset"), [("mis-ordered", Dataset.KLINES), ("null", Dataset.FUNDING_RATE)])
    def test_the_process_exits_2_with_one_line_and_no_traceback(
        self, tmp_path: Path, damage: str, dataset: Dataset
    ) -> None:
        store, symbol = _store(tmp_path, "single")
        expected = _message(store, symbol, dataset, damage)
        _damage(store, symbol, dataset, damage)
        done = _process(tmp_path, _args(tmp_path, "single"))
        assert done.returncode == 2, done.stderr
        assert done.stdout == "" and done.stderr == f"error: {expected}\n"
        _nothing_registered(tmp_path)


# --------------------------------------------------------------------------------------
# a null funding rate, in both harnesses' loaders
# --------------------------------------------------------------------------------------


class TestANullFundingRate:
    def test_is_a_data_integrity_error_that_names_the_symbol_and_the_dataset(self, tmp_path: Path) -> None:
        store, symbol = _store(tmp_path, "single")
        expected = _message(store, symbol, Dataset.FUNDING_RATE, "null")
        _damage(store, symbol, Dataset.FUNDING_RATE, "null")
        with pytest.raises(DataIntegrityError) as refused:
            load_market_data(store, symbol, "1h", START_MS, END_MS, 0)
        assert str(refused.value) == expected and "BTCUSDT fundingRate" in expected

    def test_the_set_loader_raises_the_same_for_the_damaged_symbol(self, tmp_path: Path) -> None:
        store, symbol = _store(tmp_path / "set", "set")
        _damage(store, symbol, Dataset.FUNDING_RATE, "null")
        with pytest.raises(DataIntegrityError) as refused:
            load_market_data_set(store, SET, "1h", START_MS, END_MS, 0)
        assert str(refused.value) == _message(store, symbol, Dataset.FUNDING_RATE, "null")
        assert str(refused.value).startswith("BBBUSDT fundingRate: ")

    def test_the_parse_counts_every_null_and_names_the_first(self, tmp_path: Path) -> None:
        store, symbol = _store(tmp_path, "single")
        frame = store.funding(symbol, START_MS, END_MS)
        times = frame["funding_time_ms"]
        damaged = frame.with_columns(
            pl.when(pl.int_range(pl.len()).is_in([2, 4]))
            .then(None)
            .otherwise(pl.col("funding_rate"))
            .alias("funding_rate")
        )
        with pytest.raises(DataIntegrityError) as refused:
            funding_from_frame(damaged)
        assert str(refused.value) == f"{symbol} fundingRate: 2 rows hold a null funding_rate (first at {times[2]})"
        funding, intervals = funding_from_frame(frame)  # the intact frame parses as before
        assert [t for t, _ in funding] == times.to_list() and len(intervals) == frame.height


# --------------------------------------------------------------------------------------
# a governing document without an integer ceiling
# --------------------------------------------------------------------------------------


class TestADocumentWithoutAnIntegerCeiling:
    @pytest.mark.parametrize("path", sorted(PATHS))
    @pytest.mark.parametrize("replacement", [NO_CEILING, ("  ceiling: 150\n", '  ceiling: "150"\n')])
    def test_is_one_error_line_and_exit_2_and_registers_nothing(
        self,
        tmp_path: Path,
        tmp_path_factory: pytest.TempPathFactory,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        path: str,
        replacement: tuple[str, str],
    ) -> None:
        """A train-only window under a frozen copy of H1's document whose ceiling is missing or a string: the guard
        admits the window (train-only), and the harness reads the ceiling before it registers the row."""
        govern_undecided_family(
            monkeypatch, tmp_path_factory.mktemp("hx_ceiling"), DEFAULT_HYPOTHESIS_PATH, replacement
        )
        _store(tmp_path, path)
        assert cli.main(_args(tmp_path, path)) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err == f"error: {CEILING_ERROR}\n"
        _nothing_registered(tmp_path)


# --------------------------------------------------------------------------------------
# exit codes 0, 1 and 3
# --------------------------------------------------------------------------------------


class TestTheOtherExitCodes:
    @pytest.mark.parametrize("path", sorted(PATHS))
    def test_an_intact_store_runs_and_exits_0(self, tmp_path: Path, path: str) -> None:
        _store(tmp_path, path)
        assert cli.main(_args(tmp_path, path)) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get(TRIAL)
            assert row is not None and row.status == "completed" and not row.reads_validation

    def test_a_run_that_fails_in_its_loop_still_exits_1_with_its_traceback(self, tmp_path: Path) -> None:
        """Not a bad input: the trial is registered, and its row is completed ``failed`` before the exception
        leaves ``main``; the interpreter exits 1, as before E-67."""
        _store(tmp_path, "single")
        code = (
            "import sys\n"
            "import cts.backtest.harness as harness\n"
            "def fail(*args, **kwargs):\n"
            "    raise RuntimeError('e67: the loop fails')\n"
            "harness.evaluate_and_submit = fail\n"
            "from cts.backtest.__main__ import main\n"
            "sys.exit(main(sys.argv[1:]))\n"
        )
        done = _process(tmp_path, _args(tmp_path, "single"), code=code)
        assert done.returncode == 1, done.stderr
        assert "Traceback" in done.stderr and done.stderr.strip().endswith("RuntimeError: e67: the loop fails")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get(TRIAL)
            assert row is not None and row.status == "failed" and row.error == "RuntimeError: e67: the loop fails"

    @pytest.mark.parametrize("dataset", DATASETS)
    def test_the_test_split_lock_still_refuses_first_with_exit_3(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], dataset: Dataset
    ) -> None:
        store, symbol = _store(tmp_path, "single")
        _damage(store, symbol, dataset, "mis-ordered")
        argv = _args(tmp_path, "single")
        window = argv.index("--start")
        argv[window : window + 4] = ["--split", "test"]
        assert cli.main(argv) == 3
        captured = capsys.readouterr()
        assert captured.err.startswith("refused: ") and captured.err.count("\n") == 1
        _nothing_registered(tmp_path)


def test_the_moved_pins_carry_their_reason() -> None:
    """The E-65 pins E-67 moved (``tests/test_fail_closed_reads.py``): the null-rate entry of the refusal table,
    which four tests of both harnesses read, and the two CLI tests, each renamed and with its ``Moved at E-67``
    reason."""
    source = inspect.getsource(e65)
    table = source[source.index("REFUSALS = {") : source.index("DAMAGED = [")]
    assert "# Moved at E-67: this pinned a bare decimal.InvalidOperation" in table
    for name in (
        "test_a_damaged_file_is_an_error_line_and_exit_2_and_registers_nothing",
        "test_the_process_exits_2_with_one_error_line",
    ):
        assert "Moved at E-67" in inspect.getsource(getattr(e65.TestTheCli, name)), name
    assert "Moved at E-67" in (e65.TestTheCli.__doc__ or "") and "Moved at E-67" in (e65.__doc__ or "")
    assert not hasattr(e65.TestTheCli, "test_the_process_exits_1_with_the_traceback")
    assert "InvalidOperation" not in source.replace("decimal.InvalidOperation", "")
