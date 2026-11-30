"""E-72: the forward-data guard of ``docs/decisions/h7_proposal.md`` §5.1 item 1, pinned at every entry point.

Until E-72 a window after the test split's end belonged to no split and was admitted as a train-only trial is: under
an id with no document and under the decided ids H1, H3 and H4, uncounted by rule R1, and unseen by the loader's lock
unless its warm-up reached back into the test split (the proposal's §1 item 6; ``tests/test_h7_proposal.py`` pinned it
as open). On 2026-11-21 the owner answered «بله، بساز» ("yes, build it"). Now one rule holds everywhere a window is
read, run or fetched: **a window that ends after the test split's end is refused**, under every id and every flag.

* The boundary is the test split's end in ``config/splits.json``, read at each check and never hard-coded; the splits
  a caller was given (a test's, the command line's ``--splits``) do not move it.
* The loader refuses it after the lock's own checks, and a window that also touches the test split writes no marker.
* Both harnesses refuse a run whose window, or whose data, reaches past it, after every earlier refusal and before the
  trial is registered: no row, no marker.
* ``python -m cts.backtest`` refuses it with exit 3 and one ``refused: …`` line, before the store, the registry or any
  file is opened.
* ``scripts/backfill.py`` refuses a month whose last day is after it (the 2026-10 monthly files included) before
  anything is fetched, exit 3; ``cts.data.binance_vision.download`` refuses any single file past it.
* The exception the proposal named ("a frozen, undecided document that declares a forward window") is not built: no
  document format declares one, so a frozen undecided document unlocking the test split is refused as well.
* Refuse more, never less: every row of a fresh registry ends before the test split, so 88 / 275 do not move.
* The records (E-72 (3)): the dated block of ``docs/decisions/program_closure.md`` §9 and the one at the end of the
  proposal, each above an unchanged text pinned by its SHA-256, and the sentences of the protocol and the data notes.

Synthetic bars and fakes only: no data store, no ``CTS_DATA_DIR``, no network, no real bar after 2026-10-15.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.backfill as backfill
from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet, load_market_data_set
from cts.backtest.harness import Backtest, load_market_data, run_from_store
from cts.backtest.portfolio import PortfolioBacktest, run_set_from_store
from cts.backtest.splits import (
    DEFAULT_SPLITS_PATH,
    ClosedFamilyError,
    ForwardDataError,
    LockedTestSplitError,
    Splits,
    WithdrawnFamilyError,
    forward_boundary_ms,
    reaches_forward,
    read_test_split_opening,
    require_before_forward,
)
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, format_utc, parse_utc
from cts.core.types import Bar
from cts.data.binance_vision import Dataset, Manifest, daily_file, download, monthly_file
from cts.data.loader import SilverStore
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, undecided_family
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of, write_registry
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, set_spec

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = Splits.load().test.end_ms
FORWARD_START = parse_utc("2027-02-01T00:00:00.000Z")
FORWARD_END = parse_utc("2030-01-31T23:59:59.999Z")
RULE_END = "with a parser rule and its count under rule R1"
CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
PROPOSAL = ROOT / "docs" / "decisions" / "h7_proposal.md"
#: the dated blocks of E-72, and the SHA-256 of the text above each: the file as the base 2cfdb31 left it, one blank
#: line added, computed before the block was appended and found again after it
CLOSURE_MARKER = "**E-72 (2026-11-21).**"
CLOSURE_BEFORE_E72_SHA256 = "caf4e5dbd347f378730952e59c2db8ab20187da74f961693cb42e512f22ee988"
PROPOSAL_MARKER = "**Item 2 decided and built (2026-11-21, E-72).**"
PROPOSAL_BEFORE_E72_SHA256 = "c7b894e8986806f173019a7f6db72139d1e47de2803a84b1e96af9a72c0a3869"
ENDS = "a fresh registry counts 88 / 275."
#: ids whose train-only trials the family guard admits: no document, decided ones, and H7, a draft since E-78.
#: Moved at E-75: this said "the never-opened H7". The owner opened H7 on 2026-11-25, and it has no document until its
#: freeze, so it declares no forward window and its forward runs keep E-72's refusal word for word; the ids are as they
#: were (tests/test_forward_window_declaration.py pins the one admission, under a document that declares one).
#: Since E-78 H7's document is a draft: its declared window governs nothing until it is frozen, so the ids stay.
ADMITTED_IDS = ("HY", "H1", "H3", "H4", "H7", "H7-dev")


def _bars(n: int = 30, *, start_ms: int = BOUNDARY + 1, symbol: str = "BTCUSDT", seed: int = 3) -> list[Bar]:
    return random_walk_bars(n, seed=seed, start_ms=start_ms, symbol=symbol, volume=Decimal("5000"))


def _no_row(registry: TrialRegistry, trial_id: str) -> None:
    assert registry.get(trial_id) is None and registry.count_all(all_splits=True) == 0


class TestTheBoundary:
    def test_it_is_the_test_splits_end_in_config_splits_json(self) -> None:
        assert forward_boundary_ms() == Splits.load(DEFAULT_SPLITS_PATH).test.end_ms == BOUNDARY
        assert format_utc(BOUNDARY) == "2026-10-15T23:59:59.999Z"

    def test_it_is_read_from_the_file_and_not_hard_coded(self, tmp_path: Path) -> None:
        raw = json.loads(DEFAULT_SPLITS_PATH.read_text(encoding="utf-8"))
        raw["splits"]["test"]["end"] = "2027-12-31T23:59:59.999Z"
        moved = tmp_path / "splits.json"
        moved.write_text(json.dumps(raw), encoding="utf-8")
        assert forward_boundary_ms(moved) == parse_utc("2027-12-31T23:59:59.999Z")
        for module in ("cts/backtest/splits.py", "cts/data/loader.py", "cts/data/binance_vision.py"):
            source = (ROOT / module).read_text(encoding="utf-8")
            assert str(BOUNDARY) not in source and "2026-10-15T23:59:59" not in source, module
        for module in ("cts/backtest/harness.py", "cts/backtest/portfolio.py", "cts/backtest/__main__.py"):
            assert "2026-10-15" not in (ROOT / module).read_text(encoding="utf-8"), module
        assert "2026-10-15T23:59:59" not in (ROOT / "scripts" / "backfill.py").read_text(encoding="utf-8")

    def test_a_window_that_ends_at_the_boundary_passes_and_one_ms_later_is_refused(self) -> None:
        require_before_forward(BOUNDARY - MS_PER_DAY, BOUNDARY)
        assert not reaches_forward(BOUNDARY) and reaches_forward(BOUNDARY + 1)
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(BOUNDARY + 1, BOUNDARY + MS_PER_DAY, trial_id="t-1")
        message = str(caught.value)
        assert message.startswith("trial 't-1' is refused: the window 2026-10-16T00:00:00.000Z → ")
        assert "ends after the test split's end (2026-10-15T23:59:59.999Z, config/splits.json)" in message
        assert "under any family or id (E-72; docs/decisions/h7_proposal.md §5.1 item 1)" in message
        assert message.endswith(RULE_END)

    def test_the_refusal_is_a_locked_read(self) -> None:
        # every handler of a locked read (the command line's exit 3 among them) handles it as one
        assert issubclass(ForwardDataError, LockedTestSplitError) and issubclass(ForwardDataError, PermissionError)


class TestTheLoader:
    def test_a_forward_window_is_refused_under_any_settings(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "hx")
        locked = SilverStore(tmp_path / "data")
        unlocked = SilverStore(
            tmp_path / "data", unlock_test=True, hypothesis_path=document, preregistration_path=record
        )
        for store in (locked, unlocked):
            for start in (BOUNDARY + 1, FORWARD_START):
                with pytest.raises(ForwardDataError, match=r"\(E-72"):
                    store.require_unlocked(start, FORWARD_END)
        assert read_test_split_opening() is None

    def test_the_locks_own_refusal_comes_first(self, tmp_path: Path) -> None:
        store = SilverStore(tmp_path / "data")
        with pytest.raises(LockedTestSplitError, match="the test split is locked") as caught:
            store.require_unlocked(FORWARD_START - 120 * MS_PER_DAY, FORWARD_END)  # a warm-up from 2026-10-04
        assert not isinstance(caught.value, ForwardDataError)

    def test_an_unlock_that_would_pass_writes_no_marker_for_a_window_past_the_boundary(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "hx")
        store = SilverStore(tmp_path / "data", unlock_test=True, hypothesis_path=document, preregistration_path=record)
        test_start = Splits.load().test.start_ms
        with pytest.raises(ForwardDataError):
            store.require_unlocked(test_start, BOUNDARY + 1)
        assert read_test_split_opening() is None
        store.require_unlocked(test_start, BOUNDARY)  # the same unlock, ending at the boundary: it opens the split
        opening = read_test_split_opening()
        assert opening is not None and opening.hypothesis_id == UNDECIDED_ID

    def test_reads_are_refused_before_any_file_is_touched(self, tmp_path: Path) -> None:
        registry = write_registry(tmp_path / "symbols.csv", {"BTCUSDT": (BOUNDARY - 30 * MS_PER_DAY, None)})
        store = SilverStore(tmp_path / "empty", registry=registry)  # no file at all: a read would fail on that
        with pytest.raises(ForwardDataError):
            store.klines("BTCUSDT", "1h", BOUNDARY + 1, BOUNDARY + MS_PER_DAY)
        with pytest.raises(ForwardDataError):
            store.funding("BTCUSDT", BOUNDARY + 1, BOUNDARY + MS_PER_DAY)
        with pytest.raises(ForwardDataError):
            load_market_data(store, "BTCUSDT", "1h", BOUNDARY + 1, BOUNDARY + MS_PER_DAY, 0)
        with pytest.raises(ForwardDataError):
            load_market_data_set(store, ["BTCUSDT"], "1h", BOUNDARY + 1, BOUNDARY + MS_PER_DAY, 0)


class TestTheSingleSymbolHarness:
    def test_a_forward_run_is_refused_before_registration_under_every_admitted_id(self, tmp_path: Path) -> None:
        bars = _bars()
        for hypothesis_id in ADMITTED_IDS:
            spec = make_spec(bars, strategy="flat", variant="default", trial_id=f"fwd-{hypothesis_id}")
            spec = dataclasses.replace(spec, hypothesis_id=hypothesis_id)
            with TrialRegistry(tmp_path / f"{hypothesis_id}.db") as registry:
                bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry)
                with pytest.raises(ForwardDataError, match=rf"^trial 'fwd-{hypothesis_id}' is refused: the window"):
                    bt.run()
                _no_row(registry, spec.trial_id or "")
            assert not (tmp_path / "runs" / f"fwd-{hypothesis_id}").exists()

    def test_the_earlier_family_refusals_come_first(self, tmp_path: Path) -> None:
        bars = _bars()
        for hypothesis_id, error in (("H2", WithdrawnFamilyError), ("H5", ClosedFamilyError)):
            spec = dataclasses.replace(
                make_spec(bars, strategy="flat", variant="default", trial_id="fwd"), hypothesis_id=hypothesis_id
            )
            with TrialRegistry(tmp_path / f"{hypothesis_id}.db") as registry:
                with pytest.raises(error):
                    Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry).run()
                _no_row(registry, "fwd")

    def test_a_frozen_undecided_document_admits_no_forward_window(self, tmp_path: Path) -> None:
        # the exception the proposal named is not built: the test family's frozen document unlocks the test split,
        # and a window from the test split into the forward data is refused all the same, with no marker written
        document, record = undecided_family(tmp_path / "hx")
        bars = _bars(48, start_ms=BOUNDARY + 1 - 24 * MS_PER_HOUR)
        spec = make_spec(bars, strategy="flat", variant="default", trial_id="fwd-hx", hypothesis_id=UNDECIDED_ID)
        spec = dataclasses.replace(spec, unlock_test=True)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                spec,
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            with pytest.raises(
                ForwardDataError, match="the window 2026-10-15T00:00:00.000Z → 2026-10-16T23:59:59.999Z"
            ):
                bt.run()
            _no_row(registry, "fwd-hx")
        assert read_test_split_opening() is None

    def test_data_past_the_boundary_are_refused_when_the_window_ends_before_it(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "hx")
        bars = _bars(48, start_ms=BOUNDARY + 1 - 24 * MS_PER_HOUR)
        spec = make_spec(
            bars, strategy="flat", variant="default", trial_id="fwd-data", end_index=23, hypothesis_id=UNDECIDED_ID
        )
        assert spec.end_ms == BOUNDARY
        spec = dataclasses.replace(spec, unlock_test=True)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                spec,
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            with pytest.raises(ForwardDataError, match="the last bar of the run's data 2026-10-16T23:00:00.000Z"):
                bt.run()
            _no_row(registry, "fwd-data")
        assert read_test_split_opening() is None

    def test_run_from_store_is_refused_by_the_loader_before_anything_is_read(self, tmp_path: Path) -> None:
        bars = _bars()
        registry_csv = write_registry(tmp_path / "symbols.csv", {"BTCUSDT": (bars[0].open_time_ms, None)})
        store = SilverStore(tmp_path / "empty", registry=registry_csv)
        spec = make_spec(bars, strategy="flat", variant="default", trial_id="fwd-store", hypothesis_id="H7")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            with pytest.raises(ForwardDataError):
                run_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry)
            _no_row(registry, "fwd-store")
        assert not (tmp_path / "art").exists()


class TestTheSymbolSetHarness:
    def _set(self, start_ms: int, *, n: int = 30, end_ms: int | None = None) -> MarketDataSet:
        datas = [market_of(_bars(n, start_ms=start_ms, symbol=s, seed=i)) for i, s in enumerate(("AAAUSDT", "BBBUSDT"))]
        end = end_ms if end_ms is not None else datas[0].bars[-1].close_time_ms
        return MarketDataSet.from_market_data(datas, start_ms=start_ms, end_ms=end)

    def test_a_forward_run_is_refused_before_registration_under_every_admitted_id(self, tmp_path: Path) -> None:
        ds = self._set(BOUNDARY + 1)
        for hypothesis_id in ADMITTED_IDS:
            spec = set_spec(ds, registry_of(tmp_path, ds), trial_id=f"set-{hypothesis_id}", hypothesis_id=hypothesis_id)
            with TrialRegistry(tmp_path / f"{hypothesis_id}.db") as registry:
                bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=registry)
                with pytest.raises(ForwardDataError, match=rf"^trial 'set-{hypothesis_id}' is refused: the window"):
                    bt.run()
                _no_row(registry, f"set-{hypothesis_id}")

    def test_the_earlier_family_refusal_comes_first(self, tmp_path: Path) -> None:
        ds = self._set(BOUNDARY + 1)
        spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="set-h2", hypothesis_id="H2")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            with pytest.raises(WithdrawnFamilyError):
                PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=registry).run()
            _no_row(registry, "set-h2")

    def test_data_past_the_boundary_are_refused_under_a_frozen_undecided_document(self, tmp_path: Path) -> None:
        document, record = undecided_family(tmp_path / "hx")
        ds = self._set(BOUNDARY + 1 - 24 * MS_PER_HOUR, n=48, end_ms=BOUNDARY)  # the window ends at it, the bars after
        spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="set-hx", hypothesis_id=UNDECIDED_ID, unlock_test=True)
        assert spec.end_ms == BOUNDARY and ds.last_close_ms > BOUNDARY
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = PortfolioBacktest(
                spec,
                ds,
                artifacts_dir=tmp_path,
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            with pytest.raises(ForwardDataError, match="the last bar of the run's data"):
                bt.run()
            _no_row(registry, "set-hx")
        assert read_test_split_opening() is None

    def test_run_set_from_store_is_refused_by_the_loader(self, tmp_path: Path) -> None:
        ds = self._set(BOUNDARY + 1)
        registry_csv = registry_of(tmp_path, ds)
        store = SilverStore(tmp_path / "empty", registry=registry_csv)
        spec = set_spec(ds, registry_csv, trial_id="set-store", hypothesis_id="H7")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            with pytest.raises(ForwardDataError):
                run_set_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry)
            _no_row(registry, "set-store")


class TestTheCommandLine:
    def _args(self, tmp_path: Path, *extra: str) -> list[str]:
        return [
            "--strategy",
            "flat",
            "--variant",
            "default",
            "--data-dir",
            str(tmp_path / "data"),
            "--artifacts-dir",
            str(tmp_path / "artifacts"),
            "--registry",
            str(tmp_path / "trials.db"),
            "--quiet",
            *extra,
        ]

    def test_exit_3_and_one_refused_line_and_nothing_written(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], hx_governed: tuple[Path, Path]
    ) -> None:
        window = ("--start", "2026-10-16", "--end", "2026-10-20")
        cases = [("--hypothesis-id", h) for h in ADMITTED_IDS] + [("--hypothesis-id", UNDECIDED_ID, "--unlock-test")]
        cases.append(("--hypothesis-id", "H1", "--symbol", "BTCUSDT", "--symbol", "ETHUSDT"))  # the set path
        for case in cases:
            assert cli.main(self._args(tmp_path, *window, *case)) == 3, case
            err = capsys.readouterr().err
            assert err.startswith(
                "refused: the window 2026-10-16T00:00:00.000Z → 2026-10-20T00:00:00.000Z ends after the test split's "
                "end (2026-10-15T23:59:59.999Z, config/splits.json): "
            ), case
            assert err.rstrip("\n").endswith(RULE_END) and err.count("\n") == 1, case
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()
        assert not (tmp_path / "data").exists() and read_test_split_opening() is None

    def test_another_splits_file_does_not_move_the_boundary(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        raw = json.loads(DEFAULT_SPLITS_PATH.read_text(encoding="utf-8"))
        raw["splits"]["test"]["end"] = "2030-12-31T23:59:59.999Z"
        moved = tmp_path / "splits.json"
        moved.write_text(json.dumps(raw), encoding="utf-8")
        args = self._args(tmp_path, "--start", "2026-10-16", "--end", "2026-10-20", "--splits", str(moved))
        assert cli.main(args) == 3
        assert (
            "ends after the test split's end (2026-10-15T23:59:59.999Z, config/splits.json)" in capsys.readouterr().err
        )

    def test_a_window_that_ends_at_the_boundary_meets_the_lock_as_before(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.main(self._args(tmp_path, "--split", "test", "--hypothesis-id", "H7")) == 3
        err = capsys.readouterr().err
        assert err.startswith("refused: the test split is locked") and "(E-72" not in err


class TestTheBackfill:
    def test_a_month_past_the_boundary_is_refused(self) -> None:
        backfill.refuse_forward_months(["2026-08", "2026-09"])
        for months, refused in ((["2026-09", "2026-10"], "2026-10"), (["2026-11"], "2026-11")):
            with pytest.raises(ForwardDataError, match=rf"^the backfill month {refused} {refused}-01T00:00:00.000Z"):
                backfill.refuse_forward_months(months)

    def test_nothing_is_fetched(self, tmp_path: Path) -> None:
        calls: list[str] = []

        def fetch(url: str) -> bytes | None:
            calls.append(url)
            return None

        with Manifest(tmp_path / "state" / "manifest.db") as manifest:
            with pytest.raises(ForwardDataError, match="backfill month 2026-10"):
                backfill.backfill_dataset(
                    symbol="BTCUSDT",
                    dataset=Dataset.KLINES,
                    interval="1h",
                    months=["2026-09", "2026-10"],
                    data_dir=tmp_path / "data",
                    manifest=manifest,
                    fetch=fetch,
                    today="2026-10-18",
                    log=lambda _msg: None,
                )
            assert manifest.entries() == []
        for run in (backfill.run_backfill, backfill.run_backfill_many):
            kwargs: dict[str, object] = (
                {"symbol": "BTCUSDT"} if run is backfill.run_backfill else {"symbols": ["BTCUSDT"]}
            )
            with pytest.raises(ForwardDataError):
                run(  # type: ignore[operator]
                    **kwargs,
                    months=["2026-10"],
                    datasets=[(Dataset.FUNDING_RATE, None)],
                    data_dir=tmp_path / "data2",
                    state_dir=tmp_path / "state2",
                    today="2026-11-20",
                    fetch=fetch,
                    log=lambda _msg: None,
                )
        assert calls == [] and not (tmp_path / "data").exists() and not (tmp_path / "state2").exists()

    def test_the_command_exits_3_before_anything_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dirs = ["--data-dir", str(tmp_path / "data"), "--state-dir", str(tmp_path / "state")]
        offline = ["--offline-dir", str(tmp_path / "mirror")]
        # the 2026-10 re-run that docs/DATA_NOTES.md §5 lists, and the default --end (the current month)
        for months in (["--start", "2020-01", "--end", "2026-10"], ["--start", "2026-09", "--today", "2026-11-20"]):
            assert backfill.main([*months, *dirs, *offline]) == 3
            err = capsys.readouterr().err
            assert err.startswith("refused: the backfill month 2026-10 2026-10-01T00:00:00.000Z → ") and err.rstrip(
                "\n"
            ).endswith(RULE_END)
        assert not (tmp_path / "data").exists() and not (tmp_path / "state").exists()

    def test_download_refuses_a_file_past_the_boundary(self, tmp_path: Path) -> None:
        calls: list[str] = []

        def fetch(url: str) -> bytes | None:
            calls.append(url)
            return None

        with Manifest(tmp_path / "manifest.db") as manifest:
            for file in (
                daily_file("BTCUSDT", Dataset.KLINES, "1h", "2026-10-16"),
                daily_file("BTCUSDT", Dataset.MARK_PRICE_KLINES, "1h", "2026-10-17"),
                monthly_file("BTCUSDT", Dataset.KLINES, "1h", "2026-10"),
                monthly_file("BTCUSDT", Dataset.FUNDING_RATE, None, "2026-10"),
            ):
                with pytest.raises(ForwardDataError, match=rf"^the Vision file {file.filename} "):
                    download(file, tmp_path / "raw", manifest, fetch)
            assert calls == [] and manifest.entries() == []
            last = download(
                daily_file("BTCUSDT", Dataset.KLINES, "1h", "2026-10-15"), tmp_path / "raw", manifest, fetch
            )
            assert last.status == "missing" and calls and all("2026-10-15" in url for url in calls)  # not refused


class TestTheCounts:
    def test_a_fresh_registry_counts_88_of_275_and_every_row_is_admitted(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            assert registry.count_all() == 88 and registry.count_all(all_splits=True) == 275
            rows = registry.trials()
            assert len(rows) == 275
            for row in rows:
                require_before_forward(row.window_start_ms, row.window_end_ms)  # none is refused
            assert max(row.window_end_ms for row in rows) < Splits.load().test.start_ms


class TestTheMovedPins:
    """E-72 (2): the two tests the guard failed, exactly the two the probe predicted, each with its reason."""

    MOVED = (
        ("tests/test_h7_proposal.py", "test_the_lock_sees_it_only_when_the_span_reaches_back_into_the_test_split"),
        ("tests/test_harness_failure_paths.py", "test_run_from_store_whose_warmup_alone_reads_the_test_split"),
    )

    def test_each_moved_test_keeps_its_name_and_carries_its_reason(self) -> None:
        for path, name in self.MOVED:
            source = (ROOT / path).read_text(encoding="utf-8")
            assert source.count(f"    def {name}(") == 1, (path, name)
            body = source.split(f"    def {name}(", 1)[1].split("\n    def ", 1)[0]
            assert "Moved at E-72" in body and "ForwardDataError" in body, (path, name)


def _flat(text: str) -> str:
    return " ".join(text.split())


class TestTheRecords:
    """E-72 (3): the dated blocks of the closing record and of the proposal, the protocol, the data notes."""

    def test_the_closing_record_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        assert raw.count(CLOSURE_MARKER) == 1 and raw.index("**E-71 (2026-11-19).**") < raw.index(CLOSURE_MARKER)
        before = raw[: raw.index(CLOSURE_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E72_SHA256
        # Moved at E-73: this pinned that the block was the record's last (raw.rstrip().endswith(ENDS)). It still
        # passed once the E-73 block was appended, because every block ends with the same sentence, and was no longer
        # true; it now pins that the E-72 block ends where it ended, right above the E-73 block. The block reader
        # read to the end of the record and now stops at the E-73 block.
        after = raw.index("**E-73 (2026-11-21).**")
        assert before.endswith(ENDS + "\n\n") and raw[:after].endswith(ENDS + "\n\n"), (
            "the E-72 block ends where it ended"
        )
        block = _flat(raw[raw.index(CLOSURE_MARKER) : after])
        for phrase in (
            "The data after the test split are protected in code: a window that ends after the test split's end is "
            "refused at every entry point, under every family and id.",
            '**«نه، توقف»** ("no, stop")',
            '**«نگهبان داده‌های بعد از ۱۵ اکتبر ۲۰۲۶ ساخته شود؟»** ("shall the guard on data after 2026-10-15 be '
            'built?")',
            'on 2026-11-21 (UTC, about 03:15) the owner answered **«بله، بساز»** ("yes, build it"); relayed and '
            "recorded by the orchestrator session",
            "The proposal session, in `docs/decisions/h7_proposal.md` (2026-11-20, §1 items 6 and 7)",
            "Nothing used the path: every row of a fresh registry ends before 2025-06-01.",
            "**The exception the proposal named is not built.**",
            "With the rule in and nothing moved (`ffff675`), the suite failed in exactly those two",
            "`tests/test_forward_data_guard.py` pins the rule at every entry point",
            "**What it leaves open.**",
            "the backfill cannot fetch it: a task that needs it decides how.",
            "`scripts/funding_intervals.py` and `scripts/aggregate_quality_report.py` read silver Parquet directly",
            "**Nothing above this block changes.** No record, evidence file, row, threshold, kill level, ceiling or "
            "count moved, the test split stays locked, and a fresh registry counts 88 / 275.",
        ):
            assert phrase in block, phrase
        for _path, name in TestTheMovedPins.MOVED:
            assert name in block, name

    def test_the_proposal_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = PROPOSAL.read_text(encoding="utf-8")
        assert raw.count(PROPOSAL_MARKER) == 1 and raw.index("**Item 1 decided (2026-11-20).**") < raw.index(
            PROPOSAL_MARKER
        )
        before = raw[: raw.index(PROPOSAL_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == PROPOSAL_BEFORE_E72_SHA256
        # Moved at E-75: this read the block to the end of the file and pinned that it ended there
        # (block.endswith("Nothing above this block changes.\n")). It still passed once the block of 2026-11-25 (E-75)
        # was appended, because that block ends with the same sentence, and was no longer true; the reader now stops at
        # the E-75 block and pins that the E-72 block ends where it ended, with its last sentence and one blank line.
        block = raw[
            raw.index(PROPOSAL_MARKER) : raw.index("**Items 1, 3, 4, 5 and 6 decided, and H7 opened (2026-11-25")
        ]
        assert "\n#" not in block and "\n---" not in block and block.endswith("Nothing above this block changes.\n\n")
        block = _flat(block)
        for phrase in (
            '**«بله، بساز»** ("yes, build it")',
            "**Item 2 is decided, and the guard of section 5.1 item 1 is built at E-72.**",
            "The exception that section 5.1 item 1 allowed, a frozen, undecided document that declares a forward "
            "window, is not built",
            "Rule R1's count stays **88**, a fresh registry counts **88 / 275**, and the test split stays locked.",
        ):
            assert phrase in block, phrase

    def test_the_protocol_and_the_data_notes_say_it(self) -> None:
        protocol = _flat((ROOT / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8"))
        section = protocol.split("## 5. Trials and the registry")[1].split("## 6. ")[0]
        assert "**No forward data (E-72, 2026-11-21).**" in section
        assert "no row of a fresh registry reaches it, so 88 / 275 did not move." in section
        notes = _flat((ROOT / "docs" / "DATA_NOTES.md").read_text(encoding="utf-8"))
        follow_ups = notes.split("## 5. Follow-ups noted, not done")[1].split("# Part II")[0]
        assert "Re-run the backfill after 2026-11-01 so that 2026-10 funding" in follow_ups, "the item stays as it was"
        assert "**The re-run is refused past the boundary (E-72, 2026-11-21).**" in follow_ups

    def test_the_moved_record_pins_carry_their_reasons(self) -> None:
        after = (ROOT / "tests" / "test_e71_closing_record_after.py").read_text(encoding="utf-8")
        assert "Moved at E-72: this pinned that the block was the record's last." in after
        assert "Moved at E-72: this read to the end of the record" in after
        assert '"the block of 2026-11-19 ends where it ended"' in after
        proposal = (ROOT / "tests" / "test_h7_proposal.py").read_text(encoding="utf-8")
        assert "Moved at E-72: this pinned that the block of 2026-11-20 was the file's last." in proposal
