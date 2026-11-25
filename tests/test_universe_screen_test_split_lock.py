"""E-74: the universe screen asks the test-split lock, and every direct reader of the store is decided for it.

E-73 refused a forward window at the readers that bypass the loader, and its record left one gap open: "The universe
screen does not ask the test-split lock" (``docs/decisions/program_closure.md`` §9, the E-73 block). The screen reads
``klines/1d`` silver itself, so a window ending in 2025-06 to 2026-09 read test-split daily bars without an unlock, and
the screen selects the symbols strategies trade: such a read is look-ahead into the test split. Now a screen window,
an end month or a read's end that touches the test split (``config/splits.json``) is refused by the loader's rule,
:func:`~cts.backtest.splits.check_test_unlock`, before any file is listed or read. The screen passes no unlock: it is
not a trial, and the single opening belongs to a registered trial of a frozen, undecided family, so the lock always
refuses it. ``scripts/build_universe_screen.py`` exits 3 with one ``refused: …`` line before the universe file is
read. The E-73 forward refusal comes first and keeps its words; every earlier refusal keeps its words and its place.

The other direct readers of E-73's inventory are decided here too (:data:`TEST_SPLIT_DECISIONS`). The ingestion
(``scripts/backfill.py``, ``cts.data.binance_vision``) and the data-engineering facts (``scripts/funding_intervals.py``,
``scripts/aggregate_quality_report.py``) read every month by recorded design (``docs/DATA_NOTES.md`` Part II, §8, §9;
``docs/decisions/h7_proposal.md`` §3.1), and nothing in ``cts/`` or ``scripts/`` reads what they write, so they are no
strategy input; they stay as they are. ``cts.backtest.harness.data_manifest_hash`` hashes bytes and is reached only
after the loader's lock admitted the same window.

Synthetic files only: no data store, no ``CTS_DATA_DIR``, no network. A silver file this file writes inside the test
split holds garbage bytes, so a refusal by its name is also a proof that it was not read.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

import cts.backtest.splits as splits
import cts.data.universe_screen as universe_screen
import scripts.build_universe_screen as screen_script
from cts.backtest.splits import ForwardDataError, LockedTestSplitError, Splits
from cts.core.time import month_bounds_ms
from cts.data.binance_vision import Dataset
from cts.data.bronze import layer_dir
from cts.data.universe_screen import (
    ScreenError,
    ScreenParams,
    daily_silver_paths,
    load_daily_quote_volume,
    require_outside_test_split,
    symbol_measures,
)
from tests import test_direct_readers_forward_guard as e73

ROOT = Path(__file__).resolve().parents[1]
TEST = Splits.load().test
TOUCHES = "touches the test split (2025-06-01T00:00:00.000Z → 2026-10-15T23:59:59.999Z, config/splits.json): "
LOCK = (
    "the test split is locked (plan E-10 / HYPOTHESIS.md §6): it is opened once, for one configuration; pass "
    "--unlock-test (unlock_test=True) deliberately"
)


def _garbage_month(data_dir: Path, month: str) -> Path:
    """A ``klines/1d`` month whose ``data.parquet`` is not Parquet: a read fails, so a refusal proves no read."""
    path = layer_dir(data_dir, "silver", "BTCUSDT", Dataset.KLINES, "1d") / month / "data.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not parquet: a read of this file fails")
    return path


def _locked_not_forward(caught: pytest.ExceptionInfo[LockedTestSplitError]) -> str:
    assert not isinstance(caught.value, ForwardDataError), caught.value
    message = str(caught.value)
    assert TOUCHES in message and message.endswith(LOCK) and "\n" not in message, message
    return message


class TestTheScreenAsksTheLock:
    @pytest.mark.parametrize(
        ("start", "end"),
        [("2020-02", "2025-06"), ("2020-02", "2026-09"), ("2025-06", "2025-06"), ("2025-07", "2026-03")],
    )
    def test_a_window_that_touches_the_test_split_is_refused_before_any_symbol_is_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str, end: str
    ) -> None:
        def no_read(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("a silver file was listed or read")

        monkeypatch.setattr(universe_screen.pl, "scan_parquet", no_read)
        monkeypatch.setattr(universe_screen, "layer_dir", no_read)
        params = ScreenParams(start_month=start, end_month=end)
        with pytest.raises(LockedTestSplitError) as caught:
            symbol_measures(tmp_path / "data", ["BTCUSDT"], params)
        message = _locked_not_forward(caught)
        assert message.startswith(f"the universe screen window {start}-01T00:00:00.000Z → "), message
        assert "the universe screen has no unlock (no --unlock-test; E-74)" in message

    def test_a_window_that_ends_in_2025_05_is_not_refused(self, tmp_path: Path) -> None:
        for params in (ScreenParams(), ScreenParams(start_month="2020-02", end_month="2025-05")):
            assert params.end_month == "2025-05"
            with pytest.raises(ScreenError, match="no daily data for any symbol"):  # the empty store's own refusal
                symbol_measures(tmp_path / "data", ["BTCUSDT"], params)

    def test_the_end_month_is_refused_before_the_directory_is_listed(self, tmp_path: Path) -> None:
        data = tmp_path / "data"
        may = _garbage_month(data, "2025-05")
        _garbage_month(data, "2025-06")
        for month in ("2025-06", "2026-09"):
            with pytest.raises(LockedTestSplitError) as caught:
                daily_silver_paths(data, "BTCUSDT", end_month=month)
            assert _locked_not_forward(caught).startswith(f"the universe screen month {month} {month}-01T00:00:00.000Z")
        assert daily_silver_paths(data, "BTCUSDT", end_month="2025-05") == [may]

    def test_a_read_that_reaches_the_test_split_is_refused_before_any_file_is_read(self, tmp_path: Path) -> None:
        garbage = _garbage_month(tmp_path / "data", "2025-06")
        for end_ms in (TEST.start_ms, TEST.end_ms):
            with pytest.raises(LockedTestSplitError) as caught:
                load_daily_quote_volume([garbage], symbol="BTCUSDT", end_ms=end_ms)
            assert _locked_not_forward(caught).startswith("the daily read of BTCUSDT ending ")
        assert load_daily_quote_volume([], symbol="BTCUSDT", end_ms=TEST.start_ms - 1).is_empty()  # before: passes

    def test_the_forward_refusal_comes_first_with_its_words(self, tmp_path: Path) -> None:
        """E-73's refusal keeps its place: a window past the boundary touches the test split too, and meets it first."""
        data = tmp_path / "data"
        with pytest.raises(ForwardDataError, match=rf"^the universe screen window .*{re.escape(e73.TAIL)}"):
            symbol_measures(data, ["BTCUSDT"], ScreenParams(start_month="2020-02", end_month="2026-10"))
        with pytest.raises(ForwardDataError, match=rf"^the universe screen month 2026-10 {e73.OCTOBER}"):
            daily_silver_paths(data, "BTCUSDT", end_month="2026-10")
        with pytest.raises(ForwardDataError, match=r"^the daily read of BTCUSDT ending 2026-10-16T00:00:00.000Z"):
            load_daily_quote_volume([], symbol="BTCUSDT", end_ms=TEST.end_ms + 1)
        with pytest.raises(ValueError, match="end_month precedes start_month"):  # the parameters' own, before both
            ScreenParams(start_month="2025-07", end_month="2025-06")

    def test_the_lock_is_asked_and_the_screen_fails_closed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

        def refuses(*args: object, **kwargs: object) -> None:
            calls.append((args, kwargs))
            raise LockedTestSplitError("the lock's own words")

        monkeypatch.setattr(universe_screen, "check_test_unlock", refuses)
        with pytest.raises(LockedTestSplitError, match=r"the lock says: the lock's own words$"):
            require_outside_test_split(TEST.start_ms, TEST.start_ms, what="probe")
        assert calls == [((False,), {"write_marker": False})], calls

        monkeypatch.setattr(universe_screen, "check_test_unlock", lambda *_a, **_k: None)  # a lock that admits
        with pytest.raises(LockedTestSplitError, match="the lock says: it admitted a screen, which never unlocks"):
            require_outside_test_split(TEST.start_ms, TEST.start_ms, what="probe")
        calls.clear()
        monkeypatch.setattr(universe_screen, "check_test_unlock", refuses)
        require_outside_test_split(0, TEST.start_ms - 1, what="probe")  # before the test split: the lock is not asked
        assert calls == []

    def test_no_marker_is_written(self, tmp_path: Path) -> None:
        with pytest.raises(LockedTestSplitError):
            symbol_measures(tmp_path / "data", ["BTCUSDT"], ScreenParams(end_month="2025-06"))
        assert not Path(splits.DEFAULT_TEST_SPLIT_OPENED_PATH).exists()
        assert not (ROOT / "config" / "test_split_opened.json").exists()


class TestTheCommand:
    def _base(self, tmp_path: Path) -> list[str]:
        missing = tmp_path / "no_universe.csv"  # reading it would fail: the refusal comes first
        return ["--data-dir", str(tmp_path / "data"), "--universe", str(missing), "--out", str(tmp_path / "s.json")]

    def test_it_exits_3_before_the_universe_is_read(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        base = self._base(tmp_path)
        for window in (["--end", "2025-06"], ["--end", "2026-09"], ["--start", "2025-07", "--end", "2025-08"]):
            assert screen_script.main([*base, *window]) == 3
            err = capsys.readouterr().err
            assert err.startswith("refused: the universe screen window ") and err.count("\n") == 1, err
            assert TOUCHES in err and err.rstrip("\n").endswith(LOCK), err
        assert not (tmp_path / "s.json").exists() and not (tmp_path / "data").exists()

    def test_2025_05_is_not_refused_and_the_forward_line_comes_first(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = self._base(tmp_path)
        with pytest.raises(Exception) as caught:  # 2025-05, the default: the missing universe file is the refusal
            screen_script.main(base)
        assert not isinstance(caught.value, LockedTestSplitError) and "no_universe.csv" in str(caught.value)
        assert screen_script.main([*base, "--end", "2026-10"]) == 3
        e73._one_refused_line(capsys.readouterr().err, "universe screen window 2020-02-01T00:00:00.000Z →")

    def test_the_command_has_no_unlock(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit) as caught:
            screen_script.main([*self._base(tmp_path), "--unlock-test"])
        assert caught.value.code == 2


class TestTheCommittedScreen:
    def test_the_committed_screen_never_read_the_test_split(self) -> None:
        """``config/universe_screen.json`` (2026-10-18) ends in 2025-05: no recorded screen read a test-split bar."""
        doc = json.loads((ROOT / "config" / "universe_screen.json").read_text(encoding="utf-8"))
        assert doc["params"]["window"] == ["2020-02", "2025-05"]
        assert max(doc["months"]) == max(doc["candidates_by_month"]) == max(doc["months_causal"]) == "2025-05"
        assert max(doc["first_day_in_daily_top"].values()) < "2025-06-01"
        params = ScreenParams(start_month=doc["params"]["window"][0], end_month=doc["params"]["window"][1])
        assert params.window_ms[1] == TEST.start_ms - 1
        require_outside_test_split(*params.window_ms, what="universe screen window")  # admitted


#: E-74's decision for each direct reader of E-73's inventory: can it read a test-split month without the lock?
TEST_SPLIT_DECISIONS = {
    "cts/data/loader.py": "the lock itself: require_unlocked asks check_test_unlock for any window touching the split",
    "cts/data/universe_screen.py": "E-74: a window, end month or read's end touching the test split is refused",
    "cts/data/binance_vision.py": "ingestion: every month by recorded design (DATA_NOTES Part II); no strategy input",
    "cts/backtest/harness.py": "data_manifest_hash hashes bytes, reached only after the loader's lock admitted it",
    "scripts/backfill.py": "ingestion: every month by recorded design (DATA_NOTES Part II, §8); no strategy input",
    "scripts/funding_intervals.py": "data facts over every month (DATA_NOTES §9); nothing reads its output",
    "scripts/aggregate_quality_report.py": "data quality over every month (DATA_NOTES §8); nothing reads its output",
}
#: what each data-engineering reader writes, and the one module of cts/ and scripts/ that names it
OUTPUTS = {
    "funding_intervals.json": "scripts/funding_intervals.py",
    "funding_intervals.md": "scripts/funding_intervals.py",
    "data_quality_report_universe.json": "scripts/aggregate_quality_report.py",
}


def _flat(text: str) -> str:
    return " ".join(text.split())


class TestTheInventory:
    def test_every_direct_reader_is_decided_for_the_test_split(self) -> None:
        assert set(TEST_SPLIT_DECISIONS) == set(e73.DIRECT_READERS)

    def test_no_code_reads_what_the_data_engineering_readers_write(self) -> None:
        for name, writer in OUTPUTS.items():
            naming = {
                path.relative_to(ROOT).as_posix()
                for top in ("cts", "scripts")
                for path in sorted((ROOT / top).rglob("*.py"))
                if name in path.read_text(encoding="utf-8")
            }
            assert naming == {writer}, (name, naming)

    def test_the_recorded_design_says_every_month_is_read_and_no_strategy_reads_it(self) -> None:
        notes = _flat((ROOT / "docs" / "DATA_NOTES.md").read_text(encoding="utf-8"))
        part_two = notes.split("# Part II")[1].split("## 6. ")[0]
        assert "nothing read from the validation or test split by any strategy code" in part_two
        assert "--start 2020-01 --end 2026-10 --today 2026-10-18" in part_two  # the union's backfill, every month
        proposal = _flat((ROOT / "docs" / "decisions" / "h7_proposal.md").read_text(encoding="utf-8"))
        unread = proposal.split("### 3.1 What is unread, exactly")[1].split("### 3.2")[0]
        for phrase in (
            "| **Test split** 2025-06-01 → 2026-10-15, 502 days | no; the lock refuses any span that touches it",
            "the ingestion: BTCUSDT on 2026-10-15 and the union on 2026-10-18, with their quality counts committed",
            "The funding-interval changes of 2025-12 and 2026-01 are committed in `docs/funding_intervals.json`",
        ):
            assert phrase in unread, phrase

    def test_the_manifest_hash_is_reached_only_after_the_loaders_lock(self) -> None:
        harness = (ROOT / "cts" / "backtest" / "harness.py").read_text(encoding="utf-8")
        single = harness.split("def load_market_data(")[1].split("\ndef ")[0]
        assert single.index("store.klines(symbol, interval, warm_start, end_ms)") < single.index(
            "data_manifest_hash(store, symbol, interval, warm_start, end_ms)"
        )
        dataset = (ROOT / "cts" / "backtest" / "dataset.py").read_text(encoding="utf-8")
        assert dataset.index("store.require_unlocked(warm_start, end_ms)") < dataset.index(
            "data_set_manifest_hash(store, wanted, interval, warm_start, end_ms)"
        )
        callers = {
            path.relative_to(ROOT).as_posix()
            for path in sorted((ROOT / "cts").rglob("*.py"))
            for line in path.read_text(encoding="utf-8").splitlines()
            if re.search(r"\bdata_(set_)?manifest_hash\(store", line) and "def " not in line
        }
        assert callers == {"cts/backtest/harness.py", "cts/backtest/dataset.py"}, callers
        # the test split starts on a month: a window the lock admits without an unlock hashes no test-split month
        assert TEST.start_ms == month_bounds_ms("2025-06")[0]


class TestTheMovedPins:
    """E-74 (2): the five pins that failed on E-74 (1): the four the probe predicted and the static caller list."""

    MOVED = (
        ("tests/test_direct_readers_forward_guard.py", "test_a_window_that_ends_in_2026_09_is_not_refused"),
        ("tests/test_direct_readers_forward_guard.py", "test_the_end_month_is_refused_before_the_directory_is_listed"),
        (
            "tests/test_direct_readers_forward_guard.py",
            "test_a_read_past_the_boundary_is_refused_before_any_file_is_read",
        ),
        ("tests/test_direct_readers_forward_guard.py", "test_the_command_exits_3_before_the_universe_is_read"),
        ("tests/test_decided_families.py", "test_the_lock_is_reached_from_the_registering_paths_only"),
    )

    def test_each_moved_test_keeps_its_name_and_carries_its_reason(self) -> None:
        for path, name in self.MOVED:
            text = (ROOT / path).read_text(encoding="utf-8")
            assert text.count(f"def {name}(") == 1, name
            body = text.split(f"def {name}(")[1].split("\n    def ")[0]
            assert "Moved at E-74: this " in body, name
            pinned = ("LockedTestSplitError", '"cts/data/universe_screen.py": {"check_test_unlock"}')
            assert any(what in body for what in pinned), name
            assert '"2026-09") == []' not in body and "end_ms=BOUNDARY).is_empty()" not in body, name


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
#: the dated block of E-74, and the SHA-256 of the text above it: the file as the base 82d77b7 left it, one blank line
#: added, computed before the block was appended and found again after it
CLOSURE_MARKER = "**E-74 (2026-11-21).**"
CLOSURE_BEFORE_E74_SHA256 = "0e406290b994d744a408cbd625cfb0fdde867e0c5a73a3fe557fc164e98dcfec"
ENDS = "a fresh registry counts 88 / 275."


class TestTheRecords:
    """E-74 (3): the dated block of the closing record, the protocol, the data notes, the moved record pin."""

    def test_the_closing_record_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        assert raw.count(CLOSURE_MARKER) == 1 and raw.index("**E-73 (2026-11-21).**") < raw.index(CLOSURE_MARKER)
        before = raw[: raw.index(CLOSURE_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E74_SHA256
        # Moved at E-75: this pinned that the block was the record's last (raw.endswith(ENDS + "\n")). It still passed
        # once the E-75 block was appended, because every block ends with the same sentence, and was no longer true;
        # it now pins that the E-74 block ends where it ended, right above the E-75 block. The block reader read to
        # the end of the record and now stops at the E-75 block.
        after = raw.index("**E-75 (2026-11-25).**")
        assert before.endswith(ENDS + "\n\n") and raw[:after].endswith(ENDS + "\n\n"), (
            "the E-74 block ends where it ended"
        )
        block = _flat(raw[raw.index(CLOSURE_MARKER) : after])
        for phrase in (
            "The universe screen now asks the test-split lock.",
            '"The universe screen does not ask the test-split lock"',
            "After PR #58 (E-73) was opened, the orchestrator session proposed this task as a proposal card in the "
            "app, and the owner started it from that card (the task session was created at 15:47:59 UTC on "
            "2026-11-21).",
            "The owner wrote no words for this task: starting it from the card is the owner's act.",
            "The orchestrator session assigned the number E-74.",
            "by the loader's rule: `require_outside_test_split` asks `check_test_unlock` with no unlock and no marker",
            "**The committed screen did not read the test split.**",
            "(`6b73916` and `0856657`, 2026-10-18), has the window 2020-02 → 2025-05",
            "No erratum is needed.",
            "**Each direct reader is decided for the test split.**",
            '"data only: no strategy, no backtest, nothing read from the validation or test split by any strategy '
            'code"',
            "It logged 6 calls in 4 tests",
            "(5 failed, 2001 passed, 5 skipped, 6 xfailed)",
            "`tests/test_decided_families.py::TestWhatDoesNotPassThroughTheLock::"
            "test_the_lock_is_reached_from_the_registering_paths_only`",
            "**What it leaves open.**",
            "**Nothing above this block changes.** No record, evidence file, row, threshold, kill level, ceiling or "
            "count moved, the test split stays locked, and a fresh registry counts 88 / 275.",
        ):
            assert phrase in block, phrase
        for _path, name in TestTheMovedPins.MOVED[-1:]:
            assert name in block, name

    def test_the_protocol_and_the_data_notes_say_it(self) -> None:
        protocol = _flat((ROOT / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8"))
        section = protocol.split("## 5. Trials and the registry")[1].split("## 6. ")[0]
        assert section.index("**No forward data at the direct readers (E-73, 2026-11-21).**") < section.index(
            "**The universe screen asks the test-split lock (E-74, 2026-11-21).**"
        )
        assert "the last end month a screen may name is 2025-05, and the screen has no unlock." in section
        notes = _flat((ROOT / "docs" / "DATA_NOTES.md").read_text(encoding="utf-8"))
        seven = notes.split("## 7. ")[1].split(" ## 8. ")[0]
        assert seven.index("Since E-73 (2026-11-21) the screen refuses") < seven.index(
            "Since E-74 (2026-11-21) the screen asks the test-split lock as well"
        )
        assert "Both committed versions of the screen have the window 2020-02 → 2025-05." in seven

    def test_the_moved_record_pin_carries_its_reason(self) -> None:
        text = (ROOT / "tests" / "test_direct_readers_forward_guard.py").read_text(encoding="utf-8")
        assert "Moved at E-74: this pinned that the block was the record's last" in text
        assert '"the E-73 block ends where it ended"' in text
