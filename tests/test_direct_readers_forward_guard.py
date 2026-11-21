"""E-73: the forward-data guard of E-72 at the readers that bypass the loader.

E-72 refused a window that ends after the test split's end at every entry point a window is read, run or fetched
through, and its record left one gap open: "Code that reads the store's files without the loader is not guarded"
(``docs/decisions/program_closure.md`` §9, the E-72 block). E-73 decides each such reader:

* ``cts.data.universe_screen`` reads ``klines/1d`` silver itself. Its window is a parameter, and an end month of
  2026-10 or later listed and read the month files that hold bars after 2026-10-15 (its :class:`ScreenError` saw only
  bars past the window it was given). Now the window, the end month and a read's end are refused before any file is
  listed or read, and ``scripts/build_universe_screen.py`` exits 3 before the universe file is read.
* ``scripts/funding_intervals.py`` reads every silver funding month of a symbol. A month whose last day is after the
  boundary is refused by its directory's name, for every symbol, before any file is read; the command exits 3.
* ``scripts/aggregate_quality_report.py`` reads the first and last bar of each dataset from silver and sums the
  backfill reports' month statistics. A month past the boundary that a report or the set report names, or whose silver
  or bronze directory exists, is refused by its name before any silver file is read; the command exits 3. The
  committed ``docs/data_quality_report_universe.json`` (2026-10-18) was built from a backfill that reached 2026-10, so
  a re-run of it is refused, and the committed file stays as it was.
* ``cts.backtest.harness.data_manifest_hash`` hashes silver month files' bytes. A window past the boundary is refused
  before any file is opened; every caller reaches it after the loader admitted the same window.
* Every other reader of the store's files is named here, and a new one fails :class:`TestTheInventory`.

Refuse more, never less: every earlier refusal keeps its words and its place. Synthetic files only: no data store,
no ``CTS_DATA_DIR``, no network, no real bar after 2026-10-15. A silver file this file writes past the boundary holds
garbage bytes, so that a refusal by its name is also a proof that it was not read.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import polars as pl
import pytest

import cts.backtest.harness as harness
import cts.data.universe_screen as universe_screen
import scripts.aggregate_quality_report as aggregate
import scripts.build_universe_screen as screen_script
import scripts.funding_intervals as intervals
from cts.backtest.splits import ForwardDataError, LockedTestSplitError, Splits
from cts.core.time import MS_PER_DAY
from cts.data.binance_vision import Dataset
from cts.data.bronze import layer_dir
from cts.data.loader import SilverStore
from cts.data.universe_screen import (
    ScreenError,
    ScreenParams,
    daily_silver_paths,
    load_daily_quote_volume,
    symbol_measures,
)

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = Splits.load().test.end_ms
TEST_START = Splits.load().test.start_ms
LOCKED = "touches the test split (2025-06-01T00:00:00.000Z → 2026-10-15T23:59:59.999Z, config/splits.json)"
TAIL = "ends after the test split's end (2026-10-15T23:59:59.999Z, config/splits.json): "
RULE_END = "with a parser rule and its count under rule R1"
OCTOBER = "2026-10-01T00:00:00.000Z → 2026-10-31T23:59:59.999Z"


def _garbage_month(data_dir: Path, layer: str, symbol: str, dataset: Dataset, interval: str | None, month: str) -> Path:
    """A month directory whose ``data.parquet`` is not Parquet: a read fails, so a refusal by name proves no read."""
    path = layer_dir(data_dir, layer, symbol, dataset, interval) / month / "data.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not parquet: a read of this file fails")
    return path


def _one_refused_line(err: str, what: str) -> None:
    assert err.startswith(f"refused: the {what} ") and TAIL in err, err
    assert err.rstrip("\n").endswith(RULE_END) and err.count("\n") == 1, err


class TestTheUniverseScreen:
    def test_a_window_past_the_boundary_is_refused_before_any_symbol_is_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_read(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("a silver file was read")

        monkeypatch.setattr(universe_screen.pl, "scan_parquet", no_read)
        monkeypatch.setattr(universe_screen, "layer_dir", no_read)
        for end in ("2026-10", "2026-11", "2030-01"):
            params = ScreenParams(start_month="2020-02", end_month=end)
            with pytest.raises(ForwardDataError, match=r"^the universe screen window 2020-02-01T00:00:00.000Z → "):
                symbol_measures(tmp_path / "data", ["BTCUSDT"], params)

    def test_a_window_that_ends_in_2026_09_is_not_refused(self, tmp_path: Path) -> None:
        """Not refused by the forward guard.

        Moved at E-74: this pinned that a window ending in 2026-09 passed the screen and met the empty store's own
        ScreenError. Such a window touches the test split, and since E-74 the screen asks the test-split lock before
        any file is listed, so it is refused there. It now pins that the refusal is the lock's and not a
        ForwardDataError, and that a window ending in 2025-05 meets the empty store's ScreenError as before. The name
        stays: the forward guard still does not refuse it.
        """
        params = ScreenParams(start_month="2020-02", end_month="2026-09")
        with pytest.raises(LockedTestSplitError, match=re.escape(LOCKED)) as caught:
            symbol_measures(tmp_path / "data", ["BTCUSDT"], params)
        assert not isinstance(caught.value, ForwardDataError), caught.value
        with pytest.raises(ScreenError, match="no daily data for any symbol"):  # the empty store's own refusal
            symbol_measures(tmp_path / "data", ["BTCUSDT"], ScreenParams(start_month="2020-02", end_month="2025-05"))

    def test_the_end_month_is_refused_before_the_directory_is_listed(self, tmp_path: Path) -> None:
        _garbage_month(tmp_path / "data", "silver", "BTCUSDT", Dataset.KLINES, "1d", "2026-10")
        with pytest.raises(ForwardDataError, match=rf"^the universe screen month 2026-10 {OCTOBER} {re.escape(TAIL)}"):
            daily_silver_paths(tmp_path / "data", "BTCUSDT", end_month="2026-10")
        # Moved at E-74: this asserted that end_month="2026-09" listed the directory (an empty list); that month is
        # inside the test split, so since E-74 it is refused by the lock, after the forward guard that admits it, and
        # the last end month listed is 2025-05.
        with pytest.raises(LockedTestSplitError, match=re.escape(LOCKED)) as caught:
            daily_silver_paths(tmp_path / "data", "BTCUSDT", end_month="2026-09")
        assert not isinstance(caught.value, ForwardDataError), caught.value
        assert daily_silver_paths(tmp_path / "data", "BTCUSDT", end_month="2025-05") == []

    def test_a_read_past_the_boundary_is_refused_before_any_file_is_read(self, tmp_path: Path) -> None:
        garbage = _garbage_month(tmp_path / "data", "silver", "BTCUSDT", Dataset.KLINES, "1d", "2026-10")
        with pytest.raises(ForwardDataError, match=r"^the daily read of BTCUSDT ending 2026-10-16T00:00:00.000Z"):
            load_daily_quote_volume([garbage], symbol="BTCUSDT", end_ms=BOUNDARY + 1)
        # Moved at E-74: this asserted that a read ending at the boundary passed; the boundary is the test split's
        # last millisecond, so since E-74 that read is refused by the lock, after the forward guard that admits it,
        # and the last read end that passes is the millisecond before the test split.
        with pytest.raises(LockedTestSplitError, match=re.escape(LOCKED)) as caught:
            load_daily_quote_volume([], symbol="BTCUSDT", end_ms=BOUNDARY)
        assert not isinstance(caught.value, ForwardDataError), caught.value
        assert load_daily_quote_volume([], symbol="BTCUSDT", end_ms=TEST_START - 1).is_empty()  # before the split

    def test_the_command_exits_3_before_the_universe_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "screen.json"
        missing = tmp_path / "no_universe.csv"  # reading it would fail: the refusal comes first
        base = ["--data-dir", str(tmp_path / "data"), "--universe", str(missing), "--out", str(out)]
        for end in ("2026-10", "2027-01"):
            assert screen_script.main([*base, "--end", end]) == 3
            _one_refused_line(capsys.readouterr().err, "universe screen window 2020-02-01T00:00:00.000Z →")
        assert not out.exists() and not (tmp_path / "data").exists()
        # Moved at E-74: this asserted that --end 2026-09 was not refused and met the missing universe file; that
        # window touches the test split, so since E-74 the command refuses it with the lock's one line and exits 3,
        # and the last --end that reaches the universe file is 2025-05.
        assert screen_script.main([*base, "--end", "2026-09"]) == 3
        err = capsys.readouterr().err
        assert err.startswith("refused: the universe screen window ") and LOCKED in err and err.count("\n") == 1, err
        assert TAIL not in err, "the lock's refusal, not the forward one"
        with pytest.raises(Exception) as caught:  # 2025-05 is not refused: the missing universe file is
            screen_script.main([*base, "--end", "2025-05"])
        assert not isinstance(caught.value, LockedTestSplitError) and "no_universe.csv" in str(caught.value)


class TestTheFundingIntervals:
    def test_a_month_past_the_boundary_is_refused_by_its_name(self, tmp_path: Path) -> None:
        data = tmp_path / "data"
        for month in ("2026-09", "2026-10"):
            _garbage_month(data, "silver", "BTCUSDT", Dataset.FUNDING_RATE, None, month)
        expected = rf"^the silver month 2026-10 of BTCUSDT fundingRate {OCTOBER} {re.escape(TAIL)}"
        for call in (intervals.funding_month_paths, intervals.symbol_intervals):
            with pytest.raises(ForwardDataError, match=expected):
                call(data, "BTCUSDT")

    def test_months_up_to_2026_09_are_read_as_before(self, tmp_path: Path) -> None:
        data = tmp_path / "data"
        path = _garbage_month(data, "silver", "BTCUSDT", Dataset.FUNDING_RATE, None, "2026-09")
        assert intervals.funding_month_paths(data, "BTCUSDT") == [path]
        with pytest.raises(pl.exceptions.PolarsError):  # not refused: the garbage file is read and fails
            intervals.symbol_intervals(data, "BTCUSDT")
        assert intervals.symbol_intervals(data, "NODATAUSDT") is None

    def test_the_command_exits_3_before_any_symbol_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        data = tmp_path / "data"
        _garbage_month(data, "silver", "AAAUSDT", Dataset.FUNDING_RATE, None, "2026-09")  # read first, it would fail
        _garbage_month(data, "silver", "BBBUSDT", Dataset.FUNDING_RATE, None, "2026-11")
        (tmp_path / "symbols.txt").write_text("AAAUSDT\nBBBUSDT\n")
        out, table = tmp_path / "facts.json", tmp_path / "facts.md"
        args = ["--symbols-file", str(tmp_path / "symbols.txt"), "--data-dir", str(data), "--out", str(out)]
        assert intervals.main([*args, "--markdown", str(table)]) == 3
        _one_refused_line(capsys.readouterr().err, "silver month 2026-11 of BBBUSDT fundingRate")
        assert not out.exists() and not table.exists()

    def test_the_committed_facts_end_before_the_boundary(self) -> None:
        """So the refusal changes nothing the committed ``docs/funding_intervals.json`` (2026-10-18) records."""
        doc = json.loads((ROOT / "docs" / "funding_intervals.json").read_text(encoding="utf-8"))
        lasts = [facts["last_utc"] for facts in doc["per_symbol"].values()]
        assert len(lasts) == doc["symbols"] == 237
        assert max(lasts) <= "2026-09-30T23:59:59.999Z"


def _report(months: list[str], *, missing: tuple[str, ...] = (), dataset: str = "klines", interval: str | None = "1h"):
    requested = sorted({*months, *missing})
    return {
        "dataset": dataset,
        "interval": interval,
        "months_requested": requested,
        "months": [
            {"month": m, "flags": {}, "bars": 0, "expected_bars": 0, "missing_bars_inside_month": 0} for m in months
        ],
        "months_missing": list(missing),
        "files": [],
    }


class TestTheQualityReport:
    def test_a_month_a_report_names_past_the_boundary_is_refused(self, tmp_path: Path) -> None:
        aggregate.refuse_forward_months("BTCUSDT", _report(["2026-08", "2026-09"]), tmp_path / "data")
        for report in (_report(["2026-09", "2026-10"]), _report(["2026-09"], missing=("2026-10",))):
            with pytest.raises(ForwardDataError, match=rf"^the report month 2026-10 of BTCUSDT klines 1h {OCTOBER}"):
                aggregate.refuse_forward_months("BTCUSDT", report, tmp_path / "data")
        report = {**_report(["2026-09"]), "months": [{"month": "2026-10"}]}  # a month with data the request omits
        with pytest.raises(ForwardDataError, match=r"^the report month 2026-10 of BTCUSDT klines 1h"):
            aggregate.refuse_forward_months("BTCUSDT", report, tmp_path / "data")

    def test_a_silver_or_bronze_month_past_the_boundary_is_refused_by_its_name(self, tmp_path: Path) -> None:
        for layer in ("silver", "bronze"):
            data = tmp_path / layer
            _garbage_month(data, layer, "BTCUSDT", Dataset.FUNDING_RATE, None, "2026-10")
            with pytest.raises(ForwardDataError, match=rf"^the {layer} month 2026-10 of BTCUSDT fundingRate {OCTOBER}"):
                aggregate.refuse_forward_months(
                    "BTCUSDT", _report(["2026-09"], dataset="fundingRate", interval=None), data
                )
            with pytest.raises(ForwardDataError):
                aggregate.summarize_dataset(
                    "BTCUSDT", _report(["2026-09"], dataset="fundingRate", interval=None), data, "2026-10"
                )

    def test_the_set_report_and_every_symbol_are_checked_before_any_silver_file_is_read(self, tmp_path: Path) -> None:
        data, reports = tmp_path / "data", tmp_path / "reports"
        reports.mkdir()
        _garbage_month(data, "silver", "AAAUSDT", Dataset.KLINES, "1h", "2026-09")  # read first, it would fail
        (reports / "AAAUSDT.json").write_text(json.dumps({"datasets": [_report(["2026-09"])]}))
        (reports / "BBBUSDT.json").write_text(json.dumps({"datasets": [_report(["2026-09", "2026-10"])]}))
        with pytest.raises(ForwardDataError, match=r"^the report month 2026-10 of BBBUSDT klines 1h"):
            aggregate.aggregate(reports, ["AAAUSDT", "BBBUSDT"], data, None)
        with pytest.raises(ForwardDataError, match=rf"^the set report month 2026-10 {OCTOBER}"):
            aggregate.aggregate(reports, ["AAAUSDT"], data, {"today": "2026-10-18", "months": ["2020-01", "2026-10"]})
        with pytest.raises(pl.exceptions.PolarsError):  # not refused: AAAUSDT's 2026-09 file is read and fails
            aggregate.aggregate(reports, ["AAAUSDT"], data, {"today": "2026-10-15", "months": ["2020-01", "2026-09"]})

    def test_the_command_exits_3_and_writes_nothing(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        reports = tmp_path / "reports"
        reports.mkdir()
        (reports / "BTCUSDT.json").write_text(json.dumps({"datasets": [_report(["2026-09", "2026-10"])]}))
        (tmp_path / "symbols.txt").write_text("BTCUSDT\n")
        out = tmp_path / "quality.json"
        args = ["--report-dir", str(reports), "--symbols-file", str(tmp_path / "symbols.txt")]
        assert aggregate.main([*args, "--data-dir", str(tmp_path / "data"), "--out", str(out)]) == 3
        _one_refused_line(capsys.readouterr().err, "report month 2026-10 of BTCUSDT klines 1h")
        assert not out.exists()

    def test_the_committed_report_is_refused_as_a_set_report_and_stays_as_committed(self, tmp_path: Path) -> None:
        """The committed report counted the store's bars of 2026-10-16 and 10-17 (``docs/DATA_NOTES.md`` §8): a
        re-run from the same backfill is refused, and nothing here rewrites the committed file."""
        doc = json.loads((ROOT / "docs" / "data_quality_report_universe.json").read_text(encoding="utf-8"))
        source = doc["source"]
        assert source["months"] == ["2020-01", "2026-10"] and source["today"] == "2026-10-18"
        btc = doc["per_symbol"]["BTCUSDT"]["datasets"]["klines:1h"]
        assert btc["last_utc"] == "2026-10-17T23:59:59.999Z", "the committed entry still counts the two days"
        with pytest.raises(ForwardDataError, match="the set report month 2026-10"):
            aggregate.aggregate(tmp_path, [], tmp_path, source)


class TestTheManifestHash:
    def test_a_window_past_the_boundary_is_refused_before_any_file_is_opened(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = SilverStore(tmp_path / "data")
        _garbage_month(tmp_path / "data", "silver", "BTCUSDT", Dataset.KLINES, "1h", "2026-10")

        def no_open(_path: Path) -> str:
            raise AssertionError("a silver file was opened")

        monkeypatch.setattr(harness, "_file_sha256", no_open)
        with pytest.raises(ForwardDataError, match=r"^the data manifest window 2026-10-01T00:00:00.000Z → "):
            harness.data_manifest_hash(store, "BTCUSDT", "1h", BOUNDARY + 1 - 15 * MS_PER_DAY, BOUNDARY + 1)
        with pytest.raises(ForwardDataError, match="the data manifest window"):
            harness.data_set_manifest_hash(store, ["BTCUSDT"], "1h", BOUNDARY - 1, BOUNDARY + 1)

    def test_a_window_that_ends_at_the_boundary_hashes_as_before(self, tmp_path: Path) -> None:
        store = SilverStore(tmp_path / "data")
        path = _garbage_month(tmp_path / "data", "silver", "BTCUSDT", Dataset.KLINES, "1h", "2026-10")
        digest = harness.data_manifest_hash(store, "BTCUSDT", "1h", BOUNDARY - 1, BOUNDARY)
        inner = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == hashlib.sha256(inner.encode("ascii")).hexdigest()


#: every module of ``cts/`` and ``scripts/`` that reads the store's files without the loader's window, and why it
#: cannot reach a bar after the boundary (E-73). A new direct reader fails :class:`TestTheInventory` until decided.
DIRECT_READERS = {
    "cts/data/loader.py": "the loader: SilverStore.scan is reached only by klines and funding, after require_unlocked",
    "cts/data/universe_screen.py": "E-73: the window, the end month and the read's end are refused",
    "cts/data/binance_vision.py": "read_zip_csv reads the ZIPs download (E-72) fetched or verified",
    "cts/backtest/harness.py": "E-73: data_manifest_hash refuses a window past the boundary",
    "scripts/backfill.py": "read_zip_csv on the files download returned, months refused first (E-72)",
    "scripts/funding_intervals.py": "E-73: a month past the boundary is refused by its name",
    "scripts/aggregate_quality_report.py": "E-73: a month past the boundary is refused by its name",
}
_DIRECT_READ = re.compile(r"scan_parquet|read_parquet|ParquetFile|ZipFile|read_zip_csv\(|_file_sha256\(|\.scan\(")


class TestTheInventory:
    def test_every_direct_reader_of_the_store_is_decided(self) -> None:
        found = {
            path.relative_to(ROOT).as_posix()
            for top in ("cts", "scripts")
            for path in sorted((ROOT / top).rglob("*.py"))
            if _DIRECT_READ.search(path.read_text(encoding="utf-8"))
        }
        assert found == set(DIRECT_READERS), found ^ set(DIRECT_READERS)

    def test_the_loaders_scan_is_called_only_after_its_guard(self) -> None:
        loader = (ROOT / "cts" / "data" / "loader.py").read_text(encoding="utf-8")
        assert loader.count("self.scan(") == 2
        for method in ("def klines(", "def funding("):
            body = loader.split(method)[1].split("\n    def ")[0]
            assert body.index("self._guard(") < body.index("self.scan("), method

    def test_each_guarded_reader_says_so(self) -> None:
        for path in (
            "cts/data/universe_screen.py",
            "scripts/build_universe_screen.py",
            "scripts/funding_intervals.py",
            "scripts/aggregate_quality_report.py",
            "cts/backtest/harness.py",
        ):
            text = (ROOT / path).read_text(encoding="utf-8")
            assert "require_before_forward" in text and "(E-73)" in text, path


class TestTheMovedPins:
    """E-73 (2): the one pin the probe predicted and the one that failed on E-73 (1)."""

    MOVED = (("tests/test_universe_screen.py", "test_guards"),)

    def test_each_moved_test_keeps_its_name_and_carries_its_reason(self) -> None:
        for path, name in self.MOVED:
            text = (ROOT / path).read_text(encoding="utf-8")
            assert f"def {name}(" in text, name
            body = text.split(f"def {name}(")[1].split("\n    def ")[0]
            assert "Moved at E-73: this read with end_ms=10**13" in body, name
            assert "end_ms=10**13)" not in body and "end_ms=DAY0 + 31 * MS_PER_DAY - 1" in body, name


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
#: the dated block of E-73, and the SHA-256 of the text above it: the file as the base fbb3aea left it, one blank line
#: added, computed before the block was appended and found again after it
CLOSURE_MARKER = "**E-73 (2026-11-21).**"
CLOSURE_BEFORE_E73_SHA256 = "16942e3b3faec6d41a6c0126eb9649258c7241f870f2e313fc6867d1e44c3026"
ENDS = "a fresh registry counts 88 / 275."


def _flat(text: str) -> str:
    return " ".join(text.split())


class TestTheRecords:
    """E-73 (3): the dated block of the closing record, the protocol, the data notes, the moved record pin."""

    def test_the_closing_record_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        assert raw.count(CLOSURE_MARKER) == 1 and raw.index("**E-72 (2026-11-21).**") < raw.index(CLOSURE_MARKER)
        before = raw[: raw.index(CLOSURE_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E73_SHA256
        # Moved at E-74: this pinned that the block was the record's last (raw.endswith(ENDS + "\n")). It still passed
        # once the E-74 block was appended, because every block ends with the same sentence, and was no longer true;
        # it now pins that the E-73 block ends where it ended, right above the E-74 block. The block reader read to
        # the end of the record and now stops at the E-74 block.
        after = raw.index("**E-74 (2026-11-21).**")
        assert before.endswith(ENDS + "\n\n") and raw[:after].endswith(ENDS + "\n\n"), (
            "the E-73 block ends where it ended"
        )
        block = _flat(raw[raw.index(CLOSURE_MARKER) : after])
        for phrase in (
            "The forward-data guard of E-72 now also holds at the code that reads the store's files without the "
            "loader.",
            '"Code that reads the store\'s files without the loader is not guarded"',
            # Corrected at E-73 (4): this quoted the block's first account of how the task started ("under the
            # owner's «بله، بساز» … on the guard; its brief relays no new word of the owner", and the number as
            # proposed by the task). The owner started the task from the orchestrator's proposal card, wrote no words
            # for it, and the orchestrator session assigned the number; the block's sentence was corrected and the
            # pin with it.
            "The owner merged PR #57 at 10:51:10 UTC on 2026-11-21 (main `fbb3aea`); the orchestrator session then "
            "proposed this task, to close that gap by refusing more and never less, as a proposal card in the app, "
            "and the owner started it from that card (the task session was created at 11:00:34 UTC on 2026-11-21).",
            "The owner wrote no words for this task: starting it from the card is the owner's act, and «بله، بساز» "
            "(\"yes, build it\") was the owner's word for E-72's guard, not for this task.",
            "The orchestrator session assigned the number E-73.",
            "found two more readers: `cts/data/universe_screen.py` and `cts.backtest.harness.data_manifest_hash`.",
            "**Each reader is decided.**",
            "**the committed file is not touched and no statistic in it changes.**",
            "A reader that counted up to the boundary and dropped the later days would change those statistics, so "
            "it is not built: that is the owner's call.",
            "`tests/test_universe_screen.py::TestMeasure::test_guards`",
            "the suite failed in exactly that one (1983 passed, 1 failed, 5 skipped, 6 xfailed)",
            "**What it leaves open.** The universe screen does not ask the test-split lock",
            "**Nothing above this block changes.** No record, evidence file, row, threshold, kill level, ceiling or "
            "count moved, the test split stays locked, and a fresh registry counts 88 / 275.",
        ):
            assert phrase in block, phrase
        for path, _name in TestTheMovedPins.MOVED:
            assert path in block, path
        assert "its brief relays no new word" not in block and "this task proposed" not in block, (
            "corrected at E-73 (4)"
        )
        for reader in DIRECT_READERS:
            if reader.startswith("scripts/") and reader != "scripts/backfill.py":
                assert f"`{reader}`" in block, reader

    def test_the_protocol_and_the_data_notes_say_it(self) -> None:
        protocol = _flat((ROOT / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8"))
        section = protocol.split("## 5. Trials and the registry")[1].split("## 6. ")[0]
        assert section.index("**No forward data (E-72, 2026-11-21).**") < section.index(
            "**No forward data at the direct readers (E-73, 2026-11-21).**"
        )
        assert "so a new one has to be decided." in section
        notes = _flat((ROOT / "docs" / "DATA_NOTES.md").read_text(encoding="utf-8"))
        follow_ups = notes.split("## 5. Follow-ups noted, not done")[1].split("# Part II")[0]
        assert "**The direct readers refuse it too (E-73, 2026-11-21).**" in follow_ups
        for heading, phrase in (
            ("## 7. ", "Since E-73 (2026-11-21) the screen refuses a window whose end month is after 2026-09"),
            ("## 8. ", "cannot be regenerated from its backfill; it stays as it was committed on 2026-10-18."),
            ("## 9. ", "Every symbol above ends on or before 2026-09-30, so the facts are unchanged by it."),
        ):
            assert phrase in notes.split(heading)[1].split("\n## ")[0].split(" ## ")[0], heading

    def test_the_moved_record_pin_carries_its_reason(self) -> None:
        e72 = (ROOT / "tests" / "test_forward_data_guard.py").read_text(encoding="utf-8")
        assert "Moved at E-73: this pinned that the block was the record's last" in e72
        assert '"the E-72 block ends where it ended"' in e72
