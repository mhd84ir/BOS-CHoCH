"""E-65 (2026-11-11): a mark-price or funding read that fails for any reason but "no such dataset" refuses the run.

Both harnesses read mark-price klines and funding for a run after its klines and fall back when the read fails. Until
E-65 the single-symbol harness (``cts/backtest/harness.py::load_market_data``) caught any ``Exception`` at both reads,
and the symbol-set loader (``cts/backtest/dataset.py::load_market_data_set``) caught any ``DataIntegrityError``, which
the loader raises for a dataset that does not exist and also for rows that break strict ordering or uniqueness. A
damaged mark or funding file therefore gave a run whose every bar fell back with ``mark_missing``, or a run with no
funding, instead of a refusal (``docs/QUALITY_AUDIT.md`` Q1). Now both fall back only on the loader's "no silver
data" error, recognised as the set loader's kline read already recognised it, and every other failure propagates.

What these tests pin, on fixtures under ``tmp_path``:

* the fallback as it was: a missing mark dataset gives no mark bar (every bar is counted without one), and the run
  completes with every entry rejected as ``mark_price_unknown``; a missing funding dataset gives no settlement;
* a mis-ordered file (a duplicated instant not flagged ``duplicate``) and a file with a null price or rate refuse, in
  both harnesses, for both datasets, with the exception the same damage to the kline file raises at the same place
  (``DataIntegrityError`` for the order, ``ColumnError`` for a null price; a null funding rate raises
  ``decimal.InvalidOperation`` from ``funding_from_frame``, as it already did in the set loader);
* the refusal comes before the trial is registered, so no row and no run directory exist;
* ``python -m cts.backtest`` does not catch these errors, for a damaged mark or funding file as for a damaged kline
  file: the exception leaves ``main`` and the process exits 1 with its traceback.

Moved at E-67 (2026-11-11): two of these items are no longer true, and the tests that pinned them now pin the E-67
rule (``tests/test_cli_bad_data.py``). A null funding rate is a ``DataIntegrityError`` naming the symbol, the dataset
and the first settlement (``REFUSALS``), still before the trial is registered; and ``python -m cts.backtest`` reports
every one of these damages as a bad input, one line ``error: …`` on stderr and exit 2, with nothing registered.

Every window lies in January 2024, inside the train split, under the bare test family ``HX`` (train-only runs).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from contextlib import AbstractContextManager
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.backtest import __main__ as cli
from cts.backtest.columns import ColumnError
from cts.backtest.dataset import MarketDataSet, load_market_data_set
from cts.backtest.harness import RunSpec, load_market_data, run_from_store
from cts.backtest.portfolio import PortfolioRunSpec, run_set_from_store
from cts.backtest.splits import ROOT, Splits
from cts.core.time import MS_PER_HOUR
from cts.data.binance_vision import Dataset
from cts.data.loader import DataIntegrityError, SilverStore
from cts.validation.registry import TrialRegistry
from tests.decided_helpers import UNDECIDED_ID
from tests.harness_helpers import make_spec
from tests.portfolio_helpers import market_of, settlements_every, walk, write_bars, write_funding, write_registry
from tests.synthetic import START_MS
from tests.test_portfolio_harness import set_spec

BARS = 48
END_MS = START_MS + BARS * MS_PER_HOUR - 1  # 2024-01-02T23:59:59.999Z, inside the train split
SET = ("AAAUSDT", "BBBUSDT")

#: the damage, the dataset it is done to, and what the same damage raises (the kline file's refusal at the same place)
REFUSALS = {
    ("mis-ordered", Dataset.KLINES): (DataIntegrityError, "rows break strict ordering/uniqueness on open_time_ms"),
    ("null", Dataset.KLINES): (ColumnError, "close: null price/amount in silver row"),
    ("mis-ordered", Dataset.MARK_PRICE_KLINES): (
        DataIntegrityError,
        "markPriceKlines 1h: 1 rows break strict ordering/uniqueness on open_time_ms",
    ),
    ("null", Dataset.MARK_PRICE_KLINES): (ColumnError, "close: null price/amount in silver row"),
    ("mis-ordered", Dataset.FUNDING_RATE): (
        DataIntegrityError,
        "fundingRate: 1 rows break strict ordering/uniqueness on funding_time_ms",
    ),
    # Moved at E-67: this pinned a bare decimal.InvalidOperation (no message, no file) for a null funding rate, from
    # funding_from_frame. funding_from_frame now refuses it with the loader's error for damaged data, naming the
    # symbol, the dataset and the first settlement; the four null-rate cases of both harnesses below pin that.
    ("null", Dataset.FUNDING_RATE): (DataIntegrityError, "fundingRate: 1 rows hold a null funding_rate (first at "),
}
DAMAGED = [(damage, dataset) for damage, dataset in REFUSALS if dataset != Dataset.KLINES]


def _write_store(
    root: Path, symbols: tuple[str, ...], *, mark: bool = True, funding: bool = True, mark_month_only: bool = False
) -> SilverStore:
    """``BARS`` hourly bars per symbol from 2024-01-01 with mark klines and 8-hour funding, each optional.

    ``mark_month_only`` writes the mark klines a month later than the klines: the dataset exists, and no file of it
    lies in the window."""
    data_dir = root / "data"
    for seed, symbol in enumerate(symbols, start=1):
        bars = walk(symbol, BARS, seed=seed)
        write_bars(data_dir, bars)
        if mark:
            write_bars(
                data_dir,
                walk(symbol, BARS, seed=seed, start_index=31 * 24) if mark_month_only else bars,
                dataset=Dataset.MARK_PRICE_KLINES,
            )
        if funding:
            write_funding(data_dir, symbol, settlements_every(bars, 8), 8)
    registry = write_registry(root / "symbols.csv", {s: (START_MS, None) for s in symbols})
    return SilverStore(data_dir, registry=registry, splits=Splits.load())


def _month_file(store: SilverStore, symbol: str, dataset: Dataset) -> Path:
    paths = store.month_paths(symbol, dataset, None if dataset == Dataset.FUNDING_RATE else "1h")
    assert len(paths) == 1, paths
    return paths[0]


def _damage(store: SilverStore, symbol: str, dataset: Dataset, damage: str) -> None:
    """Rewrite the symbol's one month file of ``dataset``: a row repeated (not flagged ``duplicate``), or one null."""
    path = _month_file(store, symbol, dataset)
    frame = pl.read_parquet(path)
    assert not frame["quality_flags"].str.contains("duplicate").any()
    if damage == "mis-ordered":
        frame = pl.concat([frame, frame.slice(5, 1)])
    else:
        column = "funding_rate" if dataset == Dataset.FUNDING_RATE else "close"
        dtype = frame[column].dtype
        frame = frame.with_columns(
            pl.when(pl.int_range(pl.len()) == 5).then(None).otherwise(pl.col(column)).cast(dtype).alias(column)
        )
        assert frame[column].null_count() == 1 and frame[column].dtype == dtype
    frame.write_parquet(path)


def _expect(damage: str, dataset: Dataset) -> AbstractContextManager[pytest.ExceptionInfo[BaseException]]:
    error, message = REFUSALS[(damage, dataset)]
    return pytest.raises(error, match=message.replace("(", r"\(").replace(")", r"\)") or None)


def _run_spec(trial_id: str) -> RunSpec:
    bars = walk("BTCUSDT", BARS, seed=1)
    return make_spec(bars, strategy="buy_hold", variant="default", trial_id=trial_id, hypothesis_id=UNDECIDED_ID)


def _set_spec(store: SilverStore, trial_id: str) -> PortfolioRunSpec:
    markets = [market_of(walk(s, BARS, seed=i)) for i, s in enumerate(SET, start=1)]
    ds = MarketDataSet.from_market_data(markets, start_ms=START_MS, end_ms=END_MS)
    return set_spec(ds, store.registry, trial_id=trial_id, hypothesis_id=UNDECIDED_ID)


# --------------------------------------------------------------------------------------
# the single-symbol harness
# --------------------------------------------------------------------------------------


class TestTheSingleSymbolHarness:
    def test_a_missing_mark_dataset_falls_back_with_mark_missing_as_before(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",), mark=False)
        data = load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)
        assert len(data.bars) == BARS and len(data.mark_by_open) == 0 and len(data.funding) == BARS // 8
        # the run completes; with no mark price the risk engine approves no entry, so nothing is held and no
        # settlement is charged (the intact store's run below holds the position and pays five)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_from_store(store, _run_spec("no-mark"), artifacts_dir=tmp_path / "art", registry=registry)
        metrics = result.compute_metrics()
        assert result.status == "completed" and metrics["fills"] == 0 and metrics["funding_events"] == 0
        assert metrics["rejected_decisions"] == len(result.decisions) == BARS and metrics["mark_missing"] == 0
        assert {d.reasons for d in result.decisions} == {("mark_price_unknown",)}

    def test_a_mark_dataset_without_a_file_in_the_window_falls_back_as_before(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",), mark_month_only=True)
        data = load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)
        assert len(data.bars) == BARS and len(data.mark_by_open) == 0 and len(data.funding) == BARS // 8

    def test_a_missing_funding_dataset_gives_no_settlement_as_before(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",), funding=False)
        data = load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)
        assert data.funding == () and data.funding_interval_hours == () and len(data.mark_by_open) == BARS
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_from_store(
                store, _run_spec("no-funding"), artifacts_dir=tmp_path / "art", registry=registry
            )
        metrics = result.compute_metrics()
        assert result.status == "completed" and metrics["funding_events"] == 0 and metrics["mark_missing"] == 0

    def test_the_intact_store_reads_every_mark_bar_and_settlement(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",))
        data = load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)
        assert len(data.mark_by_open) == BARS and len(data.funding) == BARS // 8
        assert data.funding_interval_hours == (8,) * (BARS // 8)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_from_store(store, _run_spec("intact"), artifacts_dir=tmp_path / "art", registry=registry)
        metrics = result.compute_metrics()
        assert result.status == "completed" and metrics["fills"] == 1 and metrics["funding_events"] == 5
        assert metrics["mark_missing"] == 0

    @pytest.mark.parametrize(("damage", "dataset"), DAMAGED)
    def test_a_damaged_file_refuses(self, tmp_path: Path, damage: str, dataset: Dataset) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",))
        _damage(store, "BTCUSDT", dataset, damage)
        with _expect(damage, dataset):
            load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)

    @pytest.mark.parametrize("damage", ["mis-ordered", "null"])
    def test_a_damaged_mark_file_refuses_as_the_damaged_kline_file_does(self, tmp_path: Path, damage: str) -> None:
        refused = {}
        for dataset in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
            store = _write_store(tmp_path / str(dataset), ("BTCUSDT",))
            _damage(store, "BTCUSDT", dataset, damage)
            with _expect(damage, dataset) as info:
                load_market_data(store, "BTCUSDT", "1h", START_MS, END_MS, 0)
            refused[dataset] = type(info.value)
        assert refused[Dataset.KLINES] is refused[Dataset.MARK_PRICE_KLINES]

    @pytest.mark.parametrize(("damage", "dataset"), DAMAGED)
    def test_the_refusal_comes_before_the_trial_is_registered(
        self, tmp_path: Path, damage: str, dataset: Dataset
    ) -> None:
        store = _write_store(tmp_path, ("BTCUSDT",))
        _damage(store, "BTCUSDT", dataset, damage)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            with _expect(damage, dataset):
                run_from_store(store, _run_spec("damaged"), artifacts_dir=tmp_path / "art", registry=registry)
            assert registry.get("damaged") is None and registry.count_all(all_splits=True) == 0
        assert not (tmp_path / "art").exists()


# --------------------------------------------------------------------------------------
# the symbol-set loader
# --------------------------------------------------------------------------------------


class TestTheSymbolSetLoader:
    def test_a_missing_mark_dataset_falls_back_with_mark_missing_as_before(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, SET, mark=False)
        ds = load_market_data_set(store, SET, "1h", START_MS, END_MS, 0)
        for symbol in SET:
            q = ds.quality[symbol]
            assert q.bars == BARS and q.mark_bars == 0 and q.bars_without_mark == BARS and q.settlements == BARS // 8
            assert len(ds.data[symbol].mark_by_open) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_set_from_store(
                store, _set_spec(store, "set-no-mark"), artifacts_dir=tmp_path / "art", registry=registry
            )
        metrics = result.compute_metrics()
        assert result.status == "completed" and metrics["fills"] == 0 and metrics["funding_events"] == 0
        assert metrics["mark_missing"] == 0, "no mark price, no entry approved: nothing held, nothing settled"

    def test_a_missing_funding_dataset_gives_no_settlement_as_before(self, tmp_path: Path) -> None:
        store = _write_store(tmp_path, SET, funding=False)
        ds = load_market_data_set(store, SET, "1h", START_MS, END_MS, 0)
        for symbol in SET:
            q = ds.quality[symbol]
            assert q.settlements == 0 and q.funding_interval_hours == () and q.mark_bars == BARS
            assert ds.data[symbol].funding == () and ds.data[symbol].funding_interval_hours == ()
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_set_from_store(
                store, _set_spec(store, "set-no-funding"), artifacts_dir=tmp_path / "art", registry=registry
            )
        metrics = result.compute_metrics()
        assert result.status == "completed" and metrics["funding_events"] == 0 and metrics["mark_missing"] == 0

    @pytest.mark.parametrize(("damage", "dataset"), DAMAGED)
    def test_a_damaged_file_of_one_symbol_refuses_the_set(self, tmp_path: Path, damage: str, dataset: Dataset) -> None:
        store = _write_store(tmp_path, SET)
        _damage(store, "BBBUSDT", dataset, damage)
        with _expect(damage, dataset):
            load_market_data_set(store, SET, "1h", START_MS, END_MS, 0)

    @pytest.mark.parametrize("damage", ["mis-ordered", "null"])
    def test_a_damaged_mark_file_refuses_as_the_damaged_kline_file_does(self, tmp_path: Path, damage: str) -> None:
        refused = {}
        for dataset in (Dataset.KLINES, Dataset.MARK_PRICE_KLINES):
            store = _write_store(tmp_path / str(dataset), SET)
            _damage(store, "BBBUSDT", dataset, damage)
            with _expect(damage, dataset) as info:
                load_market_data_set(store, SET, "1h", START_MS, END_MS, 0)
            refused[dataset] = type(info.value)
        assert refused[Dataset.KLINES] is refused[Dataset.MARK_PRICE_KLINES]

    @pytest.mark.parametrize(("damage", "dataset"), DAMAGED)
    def test_the_refusal_comes_before_the_trial_is_registered(
        self, tmp_path: Path, damage: str, dataset: Dataset
    ) -> None:
        store = _write_store(tmp_path, SET)
        _damage(store, "AAAUSDT", dataset, damage)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            with _expect(damage, dataset):
                run_set_from_store(
                    store, _set_spec(store, "set-damaged"), artifacts_dir=tmp_path / "art", registry=registry
                )
            assert registry.get("set-damaged") is None and registry.count_all(all_splits=True) == 0
        assert not (tmp_path / "art").exists()


# --------------------------------------------------------------------------------------
# the CLI
# --------------------------------------------------------------------------------------


def _cli_args(tmp_path: Path, data_dir: Path, *extra: str) -> list[str]:
    return [
        "--strategy",
        "buy_hold",
        "--hypothesis-id",
        UNDECIDED_ID,
        "--trial-id",
        "e65-cli",
        "--start",
        "2024-01-01",
        "--end",
        "2024-01-02T23:59:59.999Z",
        "--warmup-bars",
        "0",
        "--data-dir",
        str(data_dir),
        "--artifacts-dir",
        str(tmp_path / "artifacts"),
        "--registry",
        str(tmp_path / "trials.db"),
        "--quiet",
        *extra,
    ]


class TestTheCli:
    """``python -m cts.backtest`` catches neither ``DataIntegrityError`` nor ``ColumnError``: a damaged kline file
    has always left ``main`` as its exception, and a damaged mark or funding file now does the same, before the
    trial is registered (the registry is bootstrapped first, as for every run).

    Moved at E-67: since E-67 the CLI catches both, and a null funding rate's ``DataIntegrityError``, as bad inputs:
    one line ``error: …`` and exit 2, still before the trial is registered. The two tests below that pinned the
    exception and the interpreter's exit 1 pin that now."""

    def test_the_intact_store_runs(self, tmp_path: Path) -> None:
        _write_store(tmp_path, ("BTCUSDT",))
        assert cli.main(_cli_args(tmp_path, tmp_path / "data")) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("e65-cli")
            assert row is not None and row.status == "completed" and not row.reads_validation

    @pytest.mark.parametrize(
        ("damage", "dataset"),
        [("mis-ordered", Dataset.KLINES), ("null", Dataset.KLINES), *DAMAGED],
    )
    def test_a_damaged_file_is_an_error_line_and_exit_2_and_registers_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], damage: str, dataset: Dataset
    ) -> None:
        """Moved at E-67: this was ``test_a_damaged_file_leaves_main_as_its_exception_and_registers_nothing`` and
        pinned that the loader's exception left ``main``. ``main`` now prints the exception's message as one line
        ``error: …`` and returns 2; nothing is registered, as before. (Renamed: no record or hand-over cites the old
        name.)"""
        store = _write_store(tmp_path, ("BTCUSDT",))
        _damage(store, "BTCUSDT", dataset, damage)
        assert cli.main(_cli_args(tmp_path, tmp_path / "data")) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err.startswith("error: ") and captured.err.count("\n") == 1
        assert REFUSALS[(damage, dataset)][1] in captured.err
        with TrialRegistry(tmp_path / "trials.db") as registry:
            assert registry.get("e65-cli") is None and registry.count(UNDECIDED_ID, all_splits=True) == 0
        assert not (tmp_path / "artifacts" / "runs" / "e65-cli").exists()

    @pytest.mark.parametrize("dataset", [Dataset.KLINES, Dataset.MARK_PRICE_KLINES, Dataset.FUNDING_RATE])
    def test_the_process_exits_2_with_one_error_line(self, tmp_path: Path, dataset: Dataset) -> None:
        """Moved at E-67: this was ``test_the_process_exits_1_with_the_traceback`` and pinned the interpreter's exit
        1 with the ``DataIntegrityError`` traceback, the code a run that ends ``failed`` also gives. The process now
        exits 2 and its stderr is the one line ``error: …``, no traceback. (Renamed: no record or hand-over cites the
        old name.)"""
        store = _write_store(tmp_path, ("BTCUSDT",))
        _damage(store, "BTCUSDT", dataset, "mis-ordered")
        env = {k: v for k, v in os.environ.items() if k != "CTS_DATA_DIR"}
        done = subprocess.run(
            [sys.executable, "-m", "cts.backtest", *_cli_args(tmp_path, tmp_path / "data")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert done.returncode == 2, done.stderr
        assert "Traceback" not in done.stderr and done.stderr.count("\n") == 1
        assert done.stderr.startswith("error: ") and REFUSALS[("mis-ordered", dataset)][1] in done.stderr
        with TrialRegistry(tmp_path / "trials.db") as registry:
            assert registry.get("e65-cli") is None


def test_the_fixture_damage_is_what_the_loader_refuses() -> None:
    """The two kinds of damage are those the loader names (``cts/data/loader.py``): strict order and uniqueness of
    the instants, and a null price or amount (``ColumnError`` on the columnar path, E-49)."""
    assert {damage for damage, _ in REFUSALS} == {"mis-ordered", "null"}
    assert Decimal("0.0001") == settlements_every(walk("BTCUSDT", 8, seed=1), 8)[0][1]


# --------------------------------------------------------------------------------------
# the record and the protocol
# --------------------------------------------------------------------------------------

CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
PROTOCOL = ROOT / "docs" / "BACKTEST_PROTOCOL.md"
#: the closing record up to the E-65 block, as E-62 left it (the E-62 block is its last)
CLOSURE_BEFORE_E65_SHA256 = "6d326a23c23f26248d54268fb18b66b75c007cff70ed9a7b8f1fc0d0d510748b"


class TestTheClosingRecordAndTheProtocol:
    """The dated E-65 block of docs/decisions/program_closure.md §9 and the sentence of the protocol §9.1."""

    def test_the_e65_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        marker = "**E-65 (2026-11-11).**"
        assert raw.count(marker) == 1 and raw.index("**E-62 (2026-11-10).**") < raw.index(marker)
        assert hashlib.sha256(raw[: raw.index(marker)].encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E65_SHA256
        # Moved at E-67: this pinned that the E-65 block was the record's last. The E-67 block is appended after it
        # (pinned in tests/test_cli_bad_data.py), so the E-65 block now ends, as it ended, just before that one.
        after = raw.index("**E-67 (2026-11-11).**")
        assert raw[:after].rstrip().endswith("a fresh registry counts 88 / 275."), "the block ends where it ended"
        block = " ".join(raw[raw.index(marker) :].split())
        for phrase in (
            "**What was open, and since when.**",
            "caught **any** `Exception` at both reads since E-17 (`622ab2c`, 2026-10-16)",
            "caught any `DataIntegrityError` at both since E-43 (`7134bd2`, 2026-10-22)",
            "The test-split lock was not bypassed",
            "**Who found it.** The quality audit of 2026-11-10, finding Q1",
            "**«کار بعدی، بستن خواندن funding و mark روی فایل خراب، شروع شود؟»**",
            '**«بله، شروع کن»** ("yes, start")',
            '**The rule.** A mark-price or funding read that fails for any reason other than "this dataset does not '
            'exist for this symbol" refuses the run, in both harnesses.',
            "every other `DataIntegrityError` and every other exception propagates, in the single-symbol harness too",
            "before the harness is built, so before the trial is registered: no row, no run directory, no marker",
            "the process exits 1 with its traceback",
            "21 of its 37 tests fail on main",
            "**The measures**, on main `573b18b` before anything was changed.",
            '24 failures, every one "no silver data"',
            "The prediction was that no existing test would fail, and none did: no pin of the behaviour moved.",
            "Appending this block moves one pin of the record, E-62's \"the block is the record's last\"",
            'Mark klines: 236 read, 0 "no silver data", 0 other errors; funding: 236 read, 0 "no silver data", 0 '
            "other errors",
            "of the 275 trials a fresh registry restores, 237",
            "**No recorded run can have continued on a swallowed failure of either read.**",
            "**What it leaves open.**",
            "**Nothing above this block changes.**",
        ):
            assert phrase in block, phrase

    def test_the_block_names_tests_and_commits_that_exist(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        block = raw[raw.index("**E-65 (2026-11-11).**") :]
        assert "tests/test_fail_closed_reads.py" in block and Path(__file__).name == "test_fail_closed_reads.py"
        assert (ROOT / "tests" / "test_harness_failure_paths.py").is_file()
        moved = (ROOT / "tests" / "test_frozen_means_parsed.py").read_text(encoding="utf-8")
        assert "Moved at E-65: this pinned that the E-62 block was the record's last." in moved
        cited = {"622ab2c", "7134bd2", "2edfd49", "573b18b"}
        assert all(f"`{sha}`" in block for sha in cited)

    def test_the_protocol_states_the_rule_where_the_data_of_a_set_is_described(self) -> None:
        text = PROTOCOL.read_text(encoding="utf-8")
        section = text[text.index("### 9.1 Data of a set") : text.index("### 9.2 Event order at one close of the set")]
        bullet = " ".join(section[section.index("* **Mark and funding reads (E-65, 2026-11-11).**") :].split())
        for phrase in (
            "a symbol without a mark-price dataset still has no mark bar",
            "a symbol without a funding dataset still has no settlement",
            "that is the only failure of the two reads that falls back",
            "**refuses the run** as a damaged kline file does: the same exception, before the trial is registered",
            "`python -m cts.backtest` exits 1 with the traceback",
        ):
            assert phrase in bullet, phrase
