"""The harnesses' failure paths and the timing of the test split's single-opening marker (hardening of E-17/E-43/E-38).

* An interrupted run (KeyboardInterrupt, SystemExit) is completed ``failed``, never ``completed``: the campaign runner
  reuses a completed trial as a finished one, so a truncated run must get a fresh ``-r2`` id on the retry.
* A run whose artifacts cannot be written (a full disk, a serialisation error) is completed ``failed`` and its stores
  are closed; the write error propagates unless the loop's own exception already does, which is never replaced.
* The program-wide single-opening marker (``config/test_split_opened.json``) is written only once the trial is
  registered: a trial the registry refuses (a duplicate id, the family ceiling) does not consume the one opening.
"""

from __future__ import annotations

import dataclasses
import errno
import json
import os
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest, RunSpec, run_from_store
from cts.backtest.portfolio import (
    PortfolioBacktest,
    PortfolioResult,
    SymbolDecision,
    run_set_from_store,
)
from cts.backtest.result import BacktestResult, PerBarLog
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    ForwardDataError,
    LockedTestSplitError,
    OpeningRecord,
    check_test_unlock,
    read_test_split_opening,
    record_test_split_opening,
)
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.core.types import Bar, Position, Regime, StructureSignal
from cts.data.loader import SilverStore
from cts.execution.oms import OmsStore
from cts.research.campaign_h3 import H3Campaign, H3RunRequest
from cts.risk.audit import AuditLog
from cts.risk.ledger import ApprovalLedger
from cts.strategies.base import BaseStrategy
from cts.strategies.portfolio import CloseView
from cts.validation.registry import RegistryError, TrialBudgetExceededError, TrialRegistry
from tests.decided_helpers import UNDECIDED_ID, undecided_document, undecided_family, undecided_record
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of, three_symbol_set, write_bars, write_registry
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, set_spec

ENOSPC_TEXT = f"[Errno {errno.ENOSPC}] {os.strerror(errno.ENOSPC)}"
TEST_START = parse_utc("2025-06-01")  # config/splits.json: the test split starts here ...
TEST_END = parse_utc("2026-10-15T23:59:59.999Z")  # ... and ends here


def _disk_full(*_args: object, **_kwargs: object) -> dict[str, object]:
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


class Raising(BaseStrategy):
    """A flat strategy that raises ``exc`` once it has seen ``after`` bars (the loop's own failure)."""

    strategy = "flat"
    variants = ("default",)

    def __init__(self, exc: BaseException, *, after: int = 10, symbol: str = "BTCUSDT") -> None:
        super().__init__("default", symbol)
        self.exc = exc
        self.after = after

    def _target(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> str:
        if self.bars_seen >= self.after:
            raise self.exc
        return "flat"


class RaisingSource:
    """A symbol-set decision source that answers flat and raises ``exc`` at close number ``after``."""

    strategy_id = "custom/raising"

    def __init__(self, exc: BaseException | None, *, after: int = 8) -> None:
        self.exc = exc
        self.after = after
        self.closes = 0

    def on_close(self, view: CloseView) -> Mapping[str, SymbolDecision]:
        self.closes += 1
        if self.exc is not None and self.closes >= self.after:
            raise self.exc
        return {symbol: SymbolDecision("flat") for symbol in view.bars}

    def state_dict(self) -> dict[str, object]:
        return {"closes": self.closes}


def _single(tmp_path: Path, registry: TrialRegistry, *, strategy: BaseStrategy, trial_id: str) -> Backtest:
    bars = random_walk_bars(50, seed=9, volume=Decimal("5000"))  # January 2024: the train split
    spec = make_spec(bars, strategy="flat", variant="default", trial_id=trial_id)
    return Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, strategy=strategy, registry=registry)


def _set(tmp_path: Path, registry: TrialRegistry, *, source: RaisingSource, trial_id: str) -> PortfolioBacktest:
    ds, _ = three_symbol_set(n=60, ccc_bars=60)  # January 2024: the train split
    spec = set_spec(ds, registry_of(tmp_path, ds), trial_id=trial_id)
    return PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=registry, decision_source=source)


def _free_trial_id(registry: TrialRegistry, artifacts_dir: Path, prefix: str, label: str) -> tuple[str, object, str]:
    """The campaign runner's own reuse rule (``H3Campaign._free_trial_id``) against this registry and directory."""
    campaign = SimpleNamespace(
        registry=registry, config=SimpleNamespace(trial_prefix=prefix, artifacts_dir=artifacts_dir)
    )
    trial_id, existing, status = H3Campaign._free_trial_id(campaign, H3RunRequest(label, "flat"))
    return trial_id, existing, status


def _assert_failed(registry: TrialRegistry, bt: Backtest | PortfolioBacktest, error: str) -> None:
    """The row, the mirror and the in-memory result all say ``failed`` with ``error``; nothing is left running."""
    row = registry.get(bt.trial_id)
    assert row is not None and row.status == "failed" and row.error == error
    trial = json.loads((bt.out_dir / "trial.json").read_text(encoding="utf-8"))
    assert trial["status"] == "failed" and trial["error"] == error
    assert bt.result.status == "failed" and bt.result.error == error


# --------------------------------------------------------------------------------------
# an interrupted run is failed, never completed
# --------------------------------------------------------------------------------------


class TestInterruptedRunIsFailed:
    @pytest.mark.parametrize(
        ("exc", "error"),
        [(KeyboardInterrupt(), "KeyboardInterrupt: "), (SystemExit("stop"), "SystemExit: stop")],
        ids=["keyboard-interrupt", "system-exit"],
    )
    def test_single_symbol(self, tmp_path: Path, exc: BaseException, error: str) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _single(tmp_path, registry, strategy=Raising(exc), trial_id="camp-base")
            with pytest.raises(type(exc)):
                bt.run()
            _assert_failed(registry, bt, error)
            metrics = json.loads((bt.out_dir / "metrics.json").read_text(encoding="utf-8"))
            assert metrics["status"] == "failed" and metrics["error"] == error, "the truncated run's metrics say so"
            assert len(bt.result.equity) == 9 and (bt.out_dir / "state_dump.json").is_file()
            # the campaign runner does not reuse the truncated run: the retry gets a new id
            assert _free_trial_id(registry, tmp_path, "camp", "base") == ("camp-base-r2", None, "retry")

    def test_symbol_set(self, tmp_path: Path) -> None:
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _set(tmp_path, registry, source=RaisingSource(KeyboardInterrupt()), trial_id="camp-base")
            with pytest.raises(KeyboardInterrupt):
                bt.run()
            _assert_failed(registry, bt, "KeyboardInterrupt: ")
            assert len(bt.result.equity) == 7 and (bt.out_dir / "state_dump.json").is_file()
            assert json.loads((bt.out_dir / "metrics.json").read_text(encoding="utf-8"))["status"] == "failed"
            assert _free_trial_id(registry, tmp_path, "camp", "base") == ("camp-base-r2", None, "retry")


# --------------------------------------------------------------------------------------
# a failing artifact write fails the row, closes the stores and never masks the loop's exception
# --------------------------------------------------------------------------------------


@pytest.fixture
def closed_stores(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records every close of the run's three stores (the audit log, the approval ledger, the OMS store)."""
    calls: list[str] = []
    for cls in (AuditLog, ApprovalLedger, OmsStore):
        original = cls.close

        def spy(self: object, _original: Callable[[object], None] = original, _name: str = cls.__name__) -> None:
            calls.append(_name)
            _original(self)

        monkeypatch.setattr(cls, "close", spy)
    return calls


class TestFailingWriteFailsTheRow:
    def test_single_symbol_write_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, closed_stores: list[str]
    ) -> None:
        monkeypatch.setattr(BacktestResult, "write", _disk_full)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _single(tmp_path, registry, strategy=Raising(RuntimeError("never"), after=10_000), trial_id="full")
            with pytest.raises(OSError, match="No space left"):
                bt.run()
            _assert_failed(registry, bt, f"artifact write failed: OSError: {ENOSPC_TEXT}")
            row = registry.get("full")
            assert row is not None and row.metrics is None, "no metrics for a run whose files were not written"
        assert {"ApprovalLedger", "AuditLog", "OmsStore"} <= set(closed_stores), "every store is closed"

    def test_symbol_set_write_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, closed_stores: list[str]
    ) -> None:
        monkeypatch.setattr(PortfolioResult, "write", _disk_full)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _set(tmp_path, registry, source=RaisingSource(None), trial_id="full")
            with pytest.raises(OSError, match="No space left"):
                bt.run()
            _assert_failed(registry, bt, f"artifact write failed: OSError: {ENOSPC_TEXT}")
            row = registry.get("full")
            assert row is not None and row.metrics is None
        assert {"ApprovalLedger", "AuditLog", "OmsStore"} <= set(closed_stores)

    def test_streamed_per_bar_file_that_cannot_be_flushed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = PerBarLog.close

        def close_then_fail(self: PerBarLog) -> None:
            original(self)
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        monkeypatch.setattr(PerBarLog, "close", close_then_fail)
        error = f"artifact write failed: OSError: {ENOSPC_TEXT}"
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _single(tmp_path, registry, strategy=Raising(RuntimeError("never"), after=10_000), trial_id="flush")
            with pytest.raises(OSError, match="No space left"):
                bt.run()
            _assert_failed(registry, bt, error)
            metrics = json.loads((bt.out_dir / "metrics.json").read_text(encoding="utf-8"))
            assert metrics["status"] == "failed" and metrics["error"] == error, "the metrics agree with the row"

    @pytest.mark.parametrize("harness", ["single", "set"])
    def test_the_loops_exception_is_never_replaced_by_the_write_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, harness: str
    ) -> None:
        monkeypatch.setattr(BacktestResult, "write", _disk_full)
        monkeypatch.setattr(PortfolioResult, "write", _disk_full)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt: Backtest | PortfolioBacktest
            if harness == "single":
                bt = _single(tmp_path, registry, strategy=Raising(RuntimeError("boom")), trial_id="both")
            else:
                bt = _set(tmp_path, registry, source=RaisingSource(RuntimeError("boom")), trial_id="both")
            with pytest.raises(RuntimeError, match="boom") as info:
                bt.run()
            _assert_failed(registry, bt, "RuntimeError: boom")
        notes = getattr(info.value, "__notes__", [])
        assert len(notes) == 1 and "No space left" in notes[0], "the write failure is attached, not lost"

    def test_a_failing_mirror_or_state_dump_never_replaces_the_loops_exception(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class Unserialisable(Raising):
            def state_dict(self) -> dict[str, object]:
                raise ValueError("state cannot be dumped")

        def mirror_fails(self: Backtest, registry: TrialRegistry) -> None:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = _single(tmp_path, registry, strategy=Unserialisable(RuntimeError("boom")), trial_id="dump")
            with pytest.raises(RuntimeError, match="boom"):
                bt.run()
            _assert_failed(registry, bt, "RuntimeError: boom")
            assert not (bt.out_dir / "state_dump.json").exists()
            monkeypatch.setattr(Backtest, "_write_trial_mirror", mirror_fails)
            other = _single(tmp_path, registry, strategy=Raising(RuntimeError("boom")), trial_id="mirror")
            with pytest.raises(RuntimeError, match="boom"):
                other.run()
            row = registry.get("mirror")
            assert row is not None and row.status == "failed" and row.error == "RuntimeError: boom"
            assert not (other.out_dir / "trial.json").exists()


# --------------------------------------------------------------------------------------
# the single-opening marker is written once the trial is registered, never before
# --------------------------------------------------------------------------------------
#
# Moved at E-60 (2026-11-09) from the harness's default family H1 and its document to the undecided test family
# ``HX`` (tests/decided_helpers.py): every test below opens the test split, and H1, decided FAIL, never unlocks it
# any more (tests/test_decided_families.py pins that refusal for the store and for the harness). The subject here is
# when the marker is written, which is the same for any family that may unlock: each run names ``HX`` and is handed
# a frozen copy of H1's document that declares ``HX`` together with that copy's record (``_governing``).


def _governing(tmp_path: Path) -> dict[str, Path]:
    """The test family's document and record, as the keyword arguments both harnesses and the store-run functions
    take; the same two files however often a test asks."""
    document, record = undecided_family(tmp_path / "hx")
    return {"hypothesis_path": document, "preregistration_path": record}


def _test_split_bars(n: int = 40, *, start_ms: int = TEST_START, symbol: str = "BTCUSDT", seed: int = 1) -> list[Bar]:
    return random_walk_bars(n, seed=seed, start_ms=start_ms, symbol=symbol, volume=Decimal("5000"))


def _unlocked_spec(bars: Sequence[Bar], trial_id: str, *, start_index: int = 0) -> RunSpec:
    spec = make_spec(
        bars, strategy="flat", variant="default", trial_id=trial_id, start_index=start_index, hypothesis_id=UNDECIDED_ID
    )
    return dataclasses.replace(spec, unlock_test=True)


def _store(tmp_path: Path, bars_by_symbol: Mapping[str, Sequence[Bar]], governing: Mapping[str, Path]) -> SilverStore:
    for bars in bars_by_symbol.values():
        write_bars(tmp_path / "data", bars)
    registry = write_registry(
        tmp_path / "symbols.csv", {s: (bars[0].open_time_ms, None) for s, bars in bars_by_symbol.items()}
    )
    return SilverStore(tmp_path / "data", registry=registry, unlock_test=True, **governing)


def _ceiling_zero_copy(tmp_path: Path) -> Path:
    """A copy of the frozen H1 document that declares the test family and whose trial ceiling is 0: the next
    validation-reading trial under ``HX`` is refused by the registry."""
    return undecided_document(
        tmp_path / "ceiling0", DEFAULT_HYPOTHESIS_PATH, ("\n  ceiling: 150\n", "\n  ceiling: 0\n")
    )


def _expected_opening(tmp_path: Path, token: str) -> dict[str, object]:
    """What a direct unlock records for ``token`` (on a scratch marker), less the time of the opening."""
    governing = _governing(tmp_path)
    scratch = tmp_path / "reference_marker.json"
    check_test_unlock(
        True,
        governing["hypothesis_path"],
        record_path=governing["preregistration_path"],
        marker_path=scratch,
        opening_token=token,
    )
    reference = read_test_split_opening(scratch)
    assert reference is not None and reference.hypothesis_id == UNDECIDED_ID
    return {k: v for k, v in reference.to_dict().items() if k != "opened_utc"}


def _opening_without_time() -> dict[str, object] | None:
    opening = read_test_split_opening()
    return None if opening is None else {k: v for k, v in opening.to_dict().items() if k != "opened_utc"}


class TestRefusedRegistrationLeavesNoMarker:
    def test_single_symbol_duplicate_trial_id(self, tmp_path: Path) -> None:
        bars = _test_split_bars()
        spec = _unlocked_spec(bars, "dup")
        governing = _governing(tmp_path)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            registry.register(
                Backtest(
                    spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry, **governing
                ).trial_record()
            )
            bt = Backtest(
                spec, synthetic_market(bars), artifacts_dir=tmp_path / "again", registry=registry, **governing
            )
            with pytest.raises(RegistryError, match="already registered"):
                bt.run()
        assert read_test_split_opening() is None, "a refused trial does not consume the single opening"
        assert not bt.out_dir.exists()

    def test_single_symbol_family_ceiling(self, tmp_path: Path) -> None:
        # a window straddling validation and test: it reads the validation split, so the family ceiling applies
        # Moved at E-69: the run was given the document alone, so the harness took the family map's record for HX,
        # config/preregistration_hx.json, which does not exist; the unlock passed at Stage <= 4 and the registry's
        # ceiling refused the trial. Since E-69 the unlock needs the family's own record and would refuse first, so
        # the copy's own record is handed over and the ceiling is still what this test pins.
        bars = _test_split_bars(start_ms=TEST_START - 10 * MS_PER_HOUR)
        document = _ceiling_zero_copy(tmp_path)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                _unlocked_spec(bars, "over-ceiling"),
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                hypothesis_path=document,
                preregistration_path=undecided_record(document),
                registry=registry,
            )
            assert bt.reads_validation()
            with pytest.raises(TrialBudgetExceededError):
                bt.run()
            assert registry.count_all(all_splits=True) == 0
        assert read_test_split_opening() is None

    def test_run_from_store_duplicate_trial_id(self, tmp_path: Path) -> None:
        """The store's reads inside the run (bars, marks, funding) leave the marker to the registered trial."""
        bars = _test_split_bars()
        governing = _governing(tmp_path)
        store = _store(tmp_path, {"BTCUSDT": bars}, governing)
        spec = _unlocked_spec(bars, "dup-store")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            registry.register(
                Backtest(
                    spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry, **governing
                ).trial_record()
            )
            with pytest.raises(RegistryError, match="already registered"):
                run_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry, **governing)
        assert read_test_split_opening() is None

    def test_run_from_store_whose_warmup_alone_reads_the_test_split(self, tmp_path: Path) -> None:
        # Moved at E-72: this pinned that a run whose window starts after the test split and whose warm-up alone lies
        # inside it was refused as a duplicate without writing the marker, and recorded the opening once registered
        # (E-38). Every such window ends after the test split's end, which the forward-data guard refuses since E-72:
        # the loader refuses it before the registry is asked or the marker written, and the harness refuses the same
        # run on the same bars in memory, before registration. It now pins those two refusals, no row and no marker.
        # The name stays: E-72 (1) names it among the two failures the probe predicted.
        # the window starts after the test split; its twelve warm-up bars lie inside it
        bars = _test_split_bars(30, start_ms=TEST_END + 1 - 12 * MS_PER_HOUR)
        governing = _governing(tmp_path)
        store = _store(tmp_path, {"BTCUSDT": bars}, governing)
        spec = _unlocked_spec(bars, "warmup-dup", start_index=12)
        assert spec.start_ms == TEST_END + 1 and not store.splits.touches_test(spec.start_ms, spec.end_ms)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            # the store reads the warm-up too: its span starts twelve hours before the window
            with pytest.raises(
                ForwardDataError, match="the window 2026-10-15T12:00:00.000Z → 2026-10-16T17:59:59.999Z"
            ):
                run_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry, **governing)
            with pytest.raises(ForwardDataError, match="^trial 'warmup-dup' is refused: the window"):
                Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry, **governing).run()
            assert registry.get("warmup-dup") is None and registry.count_all(all_splits=True) == 0
        assert read_test_split_opening() is None

    def test_symbol_set_duplicate_trial_id_and_ceiling(self, tmp_path: Path) -> None:
        bars = {s: _test_split_bars(symbol=s, seed=i) for i, s in enumerate(("AAAUSDT", "BBBUSDT"))}
        governing = _governing(tmp_path)
        ds = MarketDataSet.from_market_data(
            [market_of(b) for b in bars.values()], start_ms=TEST_START, end_ms=bars["AAAUSDT"][-1].close_time_ms
        )
        spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="dup-set", unlock_test=True, hypothesis_id=UNDECIDED_ID)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            registry.register(
                PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=registry, **governing).trial_record()
            )
            with pytest.raises(RegistryError, match="already registered"):
                PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "again", registry=registry, **governing).run()
            assert read_test_split_opening() is None
            # the same refusal through the store's reads (run_set_from_store)
            store = _store(tmp_path / "store", bars, governing)
            with pytest.raises(RegistryError, match="already registered"):
                run_set_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry, **governing)
            assert read_test_split_opening() is None
        # the family ceiling, on a window straddling validation and test
        straddle = {
            s: _test_split_bars(start_ms=TEST_START - 10 * MS_PER_HOUR, symbol=s, seed=i) for i, s in enumerate(bars)
        }
        ds2 = MarketDataSet.from_market_data(
            [market_of(b) for b in straddle.values()],
            start_ms=TEST_START - 10 * MS_PER_HOUR,
            end_ms=straddle["AAAUSDT"][-1].close_time_ms,
        )
        spec2 = set_spec(
            ds2, registry_of(tmp_path, ds2), trial_id="over-ceiling", unlock_test=True, hypothesis_id=UNDECIDED_ID
        )
        # Moved at E-69: as in test_single_symbol_family_ceiling, the copy's own record is handed over; the family
        # map's record for HX does not exist, and since E-69 the unlock would refuse it before the ceiling is asked.
        ceiling0 = _ceiling_zero_copy(tmp_path)
        with TrialRegistry(tmp_path / "trials2.db") as registry:
            bt = PortfolioBacktest(
                spec2,
                ds2,
                artifacts_dir=tmp_path,
                hypothesis_path=ceiling0,
                preregistration_path=undecided_record(ceiling0),
                registry=registry,
            )
            assert bt.reads_validation()
            with pytest.raises(TrialBudgetExceededError):
                bt.run()
        assert read_test_split_opening() is None


class TestRegisteredRunWritesTheMarkerAsBefore:
    def test_single_symbol(self, tmp_path: Path) -> None:
        bars = _test_split_bars()
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                _unlocked_spec(bars, "opening"),
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                registry=registry,
                **_governing(tmp_path),
            )
            assert bt.run().status == "completed"
            row = registry.get("opening")
            assert row is not None and row.status == "completed" and row.hypothesis_id == UNDECIDED_ID
        assert _opening_without_time() == _expected_opening(tmp_path, "opening")

    def test_run_from_store(self, tmp_path: Path) -> None:
        bars = _test_split_bars()
        governing = _governing(tmp_path)
        store = _store(tmp_path, {"BTCUSDT": bars}, governing)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_from_store(
                store,
                _unlocked_spec(bars, "store-opening"),
                artifacts_dir=tmp_path / "a",
                registry=registry,
                **governing,
            )
            assert result.status == "completed"
            # the opening is this trial's: a second trial is refused before it registers
            with pytest.raises(LockedTestSplitError, match="opened once already"):
                run_from_store(
                    store, _unlocked_spec(bars, "second"), artifacts_dir=tmp_path / "b", registry=registry, **governing
                )
            assert registry.get("second") is None
        assert _opening_without_time() == _expected_opening(tmp_path, "store-opening")

    def test_symbol_set_from_store(self, tmp_path: Path) -> None:
        bars = {s: _test_split_bars(symbol=s, seed=i) for i, s in enumerate(("AAAUSDT", "BBBUSDT"))}
        governing = _governing(tmp_path)
        store = _store(tmp_path, bars, governing)
        ds = MarketDataSet.from_market_data(
            [market_of(b) for b in bars.values()], start_ms=TEST_START, end_ms=bars["AAAUSDT"][-1].close_time_ms
        )
        spec = set_spec(ds, store.registry, trial_id="set-opening", unlock_test=True, hypothesis_id=UNDECIDED_ID)
        assert spec.symbols == tuple(bars)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            _, result = run_set_from_store(store, spec, artifacts_dir=tmp_path / "a", registry=registry, **governing)
            assert result.status == "completed"
        assert _opening_without_time() == _expected_opening(tmp_path, "set-opening")

    def test_a_record_refused_after_registration_completes_the_row_as_failed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Another process opens the split between the guard and the record: the registered row is failed."""
        original = Backtest._register

        def register_then_another_opening(self: Backtest, registry: TrialRegistry) -> None:
            original(self, registry)
            record_test_split_opening(
                OpeningRecord(
                    UNDECIDED_ID, "HYPOTHESIS_HX.md", "0" * 64, None, "c0ffee", "2026-11-05T00:00:00Z", "other"
                )
            )

        monkeypatch.setattr(Backtest, "_register", register_then_another_opening)
        bars = _test_split_bars()
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                _unlocked_spec(bars, "raced"),
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                registry=registry,
                **_governing(tmp_path),
            )
            with pytest.raises(LockedTestSplitError, match="trial other"):
                bt.run()
            row = registry.get("raced")
            assert row is not None and row.status == "failed" and row.error is not None
            assert row.error.startswith("LockedTestSplitError: the test split was opened once already (HX, trial other")
        opening = read_test_split_opening()
        assert opening is not None and opening.opening_token == "other", "the other opening stands"
