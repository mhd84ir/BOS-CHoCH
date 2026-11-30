"""E-77: a document that declares a forward window decides on forward data only: it unlocks no test split and admits
no validation read.

On 2026-11-25 the owner chose, for H7, «فقط داده‌ی آینده (پیشنهادی)» ("forward data only (recommended)"), item 3 of
``docs/decisions/h7_proposal.md`` §8: H7 decides on data after the test split's end (2026-10-15) only, and the test
split stays locked; the proposal's `N` = 99 at the gate is made of forward replays only. E-75 let a frozen, undecided,
parsed document declare a §8.1 ``forward_window`` and admitted a trial under it past the boundary, and left the rest
of item 3 to the document and the record: such a document could still unlock the test split (pinned as open in
``tests/test_forward_window_declaration.py``), and it still admitted a validation read. This file pins the two
refusals that close it.

* **The test split.** ``check_test_unlock`` refuses a document that declares a forward window, after every earlier
  refusal (each reads as it did, the hash rule included) and before the single-opening marker is written: with and
  without an id, at both stages, so at every path that unlocks (both harnesses before a row is registered, the loader,
  ``python -m cts.backtest --unlock-test``).
* **The validation split.** ``guard_family_may_register`` refuses a validation-reading trial under such a document, as
  its last refusal, under the family's own id and its ``-dev`` id alike (``ForwardOnlyFamilyError``, a kind of
  ``UnfrozenPreregistrationError``, so every caller that refuses one refuses it and the command exits 3). Train-only
  trials stay admitted under both ids: H7's development grid runs under ``H7-dev`` on the train split.
* **The one admission stays.** ``governing_forward_window`` asks every refusal of the guard but E-77's own, which the
  forward window itself makes, so a forward trial is admitted, registered and counted as E-75 made it.
* **Fail closed.** A document the parser accepted whose forward window cannot be read, and a process with no reader,
  unlock nothing and admit no validation read.
* **The messages.** Each new refusal names its case, the owner's item 3 words and E-77.

The test family ``HX`` (``tests/decided_helpers.py``, rule 7) and synthetic documents and bars in temporary
directories only: no data store, no ``CTS_DATA_DIR``, nothing written to ``config/``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

import cts.backtest.splits as splits
from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest
from cts.backtest.portfolio import PortfolioBacktest
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    DecidedFamilyError,
    ForwardOnlyFamilyError,
    ForwardTrial,
    LockedTestSplitError,
    OpeningRecord,
    Splits,
    UnfrozenPreregistrationError,
    check_test_unlock,
    forward_only_refusal,
    governing_forward_window,
    guard_family_may_register,
    read_test_split_opening,
    record_test_split_opening,
    require_before_forward,
)
from cts.core.time import MS_PER_DAY, parse_utc
from cts.data.loader import SilverStore
from cts.validation.hypothesis_doc import HypothesisDocumentError
from cts.validation.registry import TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, govern_undecided_family, undecided_family
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of, write_registry
from tests.synthetic import random_walk_bars
from tests.test_forward_window_declaration import (
    EARLIEST_WINDOW,
    FORWARD_END,
    FORWARD_START,
    FORWARD_WINDOW,
    draft_family,
    forward_bars,
    forward_family,
    forward_spec,
    store_of,
)
from tests.test_portfolio_harness import registry_of, set_spec

ROOT = Path(__file__).resolve().parents[1]
SPLITS = Splits.load()
TRAIN_DAY = parse_utc("2023-06-01T00:00:00.000Z")
VALIDATION_DAY = SPLITS.validation.start_ms
TEST_DAY = SPLITS.test.start_ms
#: the owner's words of item 3 (docs/decisions/h7_proposal.md, the block of 2026-11-25), with the ZWNJ of داده‌ی
ITEM_3 = "«فقط داده‌ی آینده (پیشنهادی)»"
GLOSS = '("forward data only (recommended)")'
#: what every E-77 refusal ends its reason with
E77 = f"(E-77; the owner's item 3 of 2026-11-25, {ITEM_3} {GLOSS}, docs/decisions/h7_proposal.md)"
DECLARES = "it declares a forward window (2027-02-01T00:00:00.000Z → 2030-01-31T23:59:59.999Z)"


def unlock_refusal(document: Path, clause: str = DECLARES) -> str:
    """E-77's refusal of the unlock, word for word."""
    return (
        f"the test split cannot be unlocked for family HX with {document}: {clause}, and a family that declares one "
        f"decides on data after the test split's end only, with the test split kept locked {E77}"
    )


def validation_refusal(
    document: Path, hypothesis_id: str = UNDECIDED_ID, trial_id: str = "", clause: str = DECLARES
) -> str:
    """E-77's refusal of a validation read, word for word."""
    label = f"trial {trial_id!r} " if trial_id else ""
    return (
        f"{label}under family {hypothesis_id!r} reads the validation split but {document} is a forward-only "
        f"pre-registration: {clause}, and a family that declares one decides on data after the test split's end only "
        f"and reads no validation split {E77}; train-only windows are allowed"
    )


def bars_from(start_ms: int, n: int = 48, *, symbol: str = "BTCUSDT", seed: int = 5) -> list:
    return random_walk_bars(n, seed=seed, start_ms=start_ms, symbol=symbol, volume=Decimal("5000"))


def single_run(
    tmp_path: Path, registry: TrialRegistry, document: Path, record: Path, start_ms: int, trial_id: str, **kw: object
) -> Backtest:
    """A buy-and-hold run of two days from ``start_ms``, after a day of warm-up, under ``document`` and ``record``."""
    bars = bars_from(start_ms - MS_PER_DAY, 72)
    spec = make_spec(
        bars,
        strategy="buy_hold",
        variant="default",
        start_index=24,
        trial_id=trial_id,
        hypothesis_id=str(kw.pop("hypothesis_id", UNDECIDED_ID)),
    )
    spec = dataclasses.replace(spec, split="", **kw)  # type: ignore[arg-type]
    return Backtest(
        spec,
        synthetic_market(bars),
        artifacts_dir=tmp_path / "art",
        registry=registry,
        hypothesis_path=document,
        preregistration_path=record,
    )


def set_run(
    tmp_path: Path, registry: TrialRegistry, document: Path, record: Path, start_ms: int, trial_id: str, **kw: object
) -> PortfolioBacktest:
    datas = [market_of(bars_from(start_ms - MS_PER_DAY, 72, symbol=s)) for s in ("AAAUSDT", "BBBUSDT")]
    ds = MarketDataSet.from_market_data(
        datas, start_ms=start_ms, end_ms=datas[0].bars[-1].close_time_ms, warmup_bars=24
    )
    hypothesis_id = str(kw.pop("hypothesis_id", UNDECIDED_ID))
    spec = set_spec(ds, registry_of(tmp_path, ds), trial_id=trial_id, hypothesis_id=hypothesis_id)
    spec = dataclasses.replace(spec, split="", **kw)  # type: ignore[arg-type]
    return PortfolioBacktest(
        spec,
        ds,
        artifacts_dir=tmp_path / "art",
        registry=registry,
        hypothesis_path=document,
        preregistration_path=record,
    )


class TestTheTestSplit:
    def test_a_document_that_declares_a_forward_window_unlocks_nothing(self, tmp_path: Path) -> None:
        """With and without an id (the harnesses, the loader), at both stages, and with the marker's write asked for
        or deferred: the refusal comes before anything is written."""
        document, record = forward_family(tmp_path / "hx")
        for kwargs in (
            {"hypothesis_id": UNDECIDED_ID, "write_marker": False},
            {"hypothesis_id": UNDECIDED_ID},
            {},
            {"require_hash": True},
            {"hypothesis_id": UNDECIDED_ID, "require_hash": True, "opening_token": "t-1"},
        ):
            with pytest.raises(LockedTestSplitError) as caught:
                check_test_unlock(True, document, record_path=record, **kwargs)  # type: ignore[arg-type]
            assert str(caught.value) == unlock_refusal(document), kwargs
            assert read_test_split_opening() is None, kwargs

    def test_every_earlier_refusal_reads_as_it_did(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        broken, broken_record = forward_family(tmp_path / "broken", "forward_window: null\n")
        draft = draft_family(tmp_path / "draft")
        h1_record = ROOT / "config" / "preregistration.json"
        stale = tmp_path / "stale.json"
        stale.write_text(json.dumps({"hypothesis_family": UNDECIDED_ID, "sha256": "0" * 64}) + "\n", encoding="utf-8")
        marker = tmp_path / "marker.json"
        record_test_split_opening(
            OpeningRecord(
                hypothesis_id="HQ",
                document="docs/HYPOTHESIS_HQ.md",
                document_sha256="0" * 64,
                record_sha256=None,
                commit="unknown",
                opened_utc="2026-11-30T00:00:00Z",
                opening_token="the-one",
            ),
            marker,
        )
        cases: list[tuple[str, dict[str, object], str]] = [
            ("locked", {"unlock_test": False}, "the test split is locked (plan E-10 / HYPOTHESIS.md §6)"),
            ("opened", {"marker_path": marker}, "the test split was opened once already (HQ, trial the-one"),
            ("missing", {"hypothesis_path": tmp_path / "none.md"}, "cannot be unlocked without the pre-registration"),
            ("draft", {"hypothesis_path": draft}, "is a draft (its §8.1 registered_utc is not set)"),
            ("decided", {"hypothesis_id": "H3"}, "it is decided FAIL"),
            ("foreign", {"hypothesis_id": "HZ"}, "it declares family HX and does not govern that family"),
            (
                "unparsed",
                {"hypothesis_path": broken, "record_path": broken_record},
                "reads as frozen and the parser does not accept it",
            ),
            ("another record", {"record_path": h1_record}, "it is the record of family H1"),
            ("no record", {"record_path": tmp_path / "none.json"}, "it does not exist, and the single opening"),
            ("stage 5", {"record_path": stale, "require_hash": True}, "differs from the pre-registered hash"),
        ]
        for name, overrides, said in cases:
            kwargs: dict[str, object] = {
                "unlock_test": True,
                "hypothesis_path": document,
                "record_path": record,
                "write_marker": False,
                **overrides,
            }
            unlock = kwargs.pop("unlock_test")
            with pytest.raises(LockedTestSplitError) as caught:
                check_test_unlock(unlock, **kwargs)  # type: ignore[arg-type]
            message = str(caught.value)
            assert said in message and "E-77" not in message, (name, message)
        assert read_test_split_opening() is None

    def test_a_document_that_declares_none_unlocks_as_before(self, tmp_path: Path) -> None:
        plain, record = undecided_family(tmp_path / "plain")
        assert forward_only_refusal(plain) is None
        check_test_unlock(True, plain, record_path=record, write_marker=False, hypothesis_id=UNDECIDED_ID)
        check_test_unlock(True, plain, record_path=record, require_hash=True, write_marker=False)
        assert read_test_split_opening() is None

    def test_both_harnesses_refuse_before_a_row_is_registered(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            for run in (single_run, set_run):
                bt = run(tmp_path, registry, document, record, TEST_DAY + MS_PER_DAY, run.__name__, unlock_test=True)
                assert not bt.reads_validation() and not bt.reads_forward()
                with pytest.raises(LockedTestSplitError) as caught:
                    bt.run()
                assert str(caught.value) == unlock_refusal(document), run.__name__
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
        assert read_test_split_opening() is None and not (tmp_path / "art").exists()

    def test_the_loader_refuses_before_any_file_is_read(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        store = SilverStore(
            tmp_path / "data",
            write_registry(tmp_path / "symbols.csv", {"BTCUSDT": (TRAIN_DAY, None)}),
            unlock_test=True,
            hypothesis_path=document,
            preregistration_path=record,
        )
        day = (TEST_DAY, TEST_DAY + MS_PER_DAY - 1)
        for read in (lambda: store.require_unlocked(*day), lambda: store.klines("BTCUSDT", "1h", *day)):
            with pytest.raises(LockedTestSplitError) as caught:
                read()
            assert str(caught.value) == unlock_refusal(document)
        assert not (tmp_path / "data").exists() and read_test_split_opening() is None


class TestTheValidationSplit:
    def test_a_validation_read_is_refused_under_the_familys_id_and_its_dev_id(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "hx")
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            with pytest.raises(ForwardOnlyFamilyError) as caught:
                guard_family_may_register(hypothesis_id, document, reads_validation=True, trial_id="v")
            assert str(caught.value) == validation_refusal(document, hypothesis_id, "v")
            assert isinstance(caught.value, UnfrozenPreregistrationError)
            with pytest.raises(ForwardOnlyFamilyError) as caught:
                guard_family_may_register(hypothesis_id, document, reads_validation=True)
            assert str(caught.value) == validation_refusal(document, hypothesis_id)

    def test_train_only_trials_stay_admitted_under_both_ids(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "hx")
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            guard_family_may_register(hypothesis_id, document, reads_validation=False, trial_id="t")

    def test_every_earlier_refusal_reads_as_it_did(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "hx")
        broken, _ = forward_family(tmp_path / "broken", "forward_window: null\n")
        draft = draft_family(tmp_path / "draft")
        cases: list[tuple[str, Path, type[PermissionError], str]] = [
            (UNDECIDED_ID, draft, UnfrozenPreregistrationError, "is a DRAFT (its §8.1 registered_utc is not set)"),
            (UNDECIDED_ID, tmp_path / "none.md", UnfrozenPreregistrationError, "does not exist: no validation-reading"),
            ("H3", document, DecidedFamilyError, "decided FAIL"),
            ("HZ", document, UnfrozenPreregistrationError, "declares family HX and does not govern HZ"),
            (UNDECIDED_ID, broken, UnfrozenPreregistrationError, "the parser does not accept it"),
        ]
        for hypothesis_id, path, kind, said in cases:
            with pytest.raises(kind) as caught:
                guard_family_may_register(hypothesis_id, path, reads_validation=True)
            message = str(caught.value)
            assert not isinstance(caught.value, ForwardOnlyFamilyError), (hypothesis_id, message)
            assert said in message and "E-77" not in message, (hypothesis_id, message)

    def test_a_document_that_declares_none_admits_the_read_as_before(self, tmp_path: Path) -> None:
        plain, _ = undecided_family(tmp_path / "plain")
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            guard_family_may_register(hypothesis_id, plain, reads_validation=True)

    def test_both_harnesses_refuse_a_validation_run_before_registration_and_run_a_train_one(
        self, tmp_path: Path
    ) -> None:
        document, record = forward_family(tmp_path / "hx")
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            for run in (single_run, set_run):
                for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
                    trial_id = f"val-{run.__name__}-{hypothesis_id}"
                    bt = run(
                        tmp_path,
                        registry,
                        document,
                        record,
                        VALIDATION_DAY + MS_PER_DAY,
                        trial_id,
                        hypothesis_id=hypothesis_id,
                    )
                    assert bt.reads_validation()
                    with pytest.raises(ForwardOnlyFamilyError) as caught:
                        bt.run()
                    assert str(caught.value) == validation_refusal(document, hypothesis_id, trial_id)
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            assert not (tmp_path / "art").exists()
            for run in (single_run, set_run):
                for hypothesis_id in (UNDECIDED_ID, "HX-dev"):  # the development lane: train-only, not counted
                    trial_id = f"train-{run.__name__}-{hypothesis_id}"
                    bt = run(tmp_path, registry, document, record, TRAIN_DAY, trial_id, hypothesis_id=hypothesis_id)
                    assert not bt.reads_validation() and bt.run().status == "completed"
                    row = registry.get(trial_id)
                    assert row is not None and row.split == "train" and row.reads_validation is False
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 279)


class TestTheCommandLine:
    @staticmethod
    def _args(base: Path, start: str, end: str, *extra: str) -> list[str]:
        return [
            "--strategy",
            "buy_hold",
            "--variant",
            "default",
            "--data-dir",
            str(base / "data"),
            "--artifacts-dir",
            str(base / "artifacts"),
            "--registry",
            str(base / "trials.db"),
            "--symbol-registry",
            str(base / "symbols.csv"),
            "--start",
            start,
            "--end",
            end,
            "--warmup-bars",
            "24",
            "--quiet",
            *extra,
        ]

    @staticmethod
    def _govern(monkeypatch: pytest.MonkeyPatch, root: Path) -> Path:
        family = f"hypothesis_family: {UNDECIDED_ID}\n"
        document, _ = govern_undecided_family(
            monkeypatch, root, DEFAULT_HYPOTHESIS_PATH, (family, family + FORWARD_WINDOW)
        )
        return document

    def test_unlock_test_exits_3_with_one_line_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        document = self._govern(monkeypatch, tmp_path / "hx")
        store_of(tmp_path, {"BTCUSDT": bars_from(TEST_DAY, 72)})
        args = self._args(tmp_path, "2025-06-02", "2025-06-03T23:59:59.999Z", "--unlock-test", "--trial-id", "cli-t")
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            assert cli.main([*args, "--hypothesis-id", hypothesis_id]) == 3
            captured = capsys.readouterr()
            assert captured.out == "" and captured.err == f"refused: {unlock_refusal(document)}\n", hypothesis_id
        with TrialRegistry(tmp_path / "trials.db") as registry:  # bootstrapped before the refusal, nothing added
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            assert registry.get("cli-t") is None
        assert not (tmp_path / "artifacts").exists() and read_test_split_opening() is None

    def test_a_validation_window_exits_3_and_a_train_window_runs_under_the_dev_id(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        document = self._govern(monkeypatch, tmp_path / "hx")
        store_of(tmp_path / "v", {"BTCUSDT": bars_from(VALIDATION_DAY, 72)})
        validation = self._args(tmp_path / "v", "2024-02-02", "2024-02-03T23:59:59.999Z")
        for hypothesis_id in (UNDECIDED_ID, "HX-dev"):
            trial_id = f"cli-v-{hypothesis_id}"
            assert cli.main([*validation, "--hypothesis-id", hypothesis_id, "--trial-id", trial_id]) == 3
            err = capsys.readouterr().err
            assert err == f"refused: {validation_refusal(document, hypothesis_id, trial_id)}\n", err
        with TrialRegistry(tmp_path / "v" / "trials.db") as registry:
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
        store_of(tmp_path / "t", {"BTCUSDT": bars_from(TRAIN_DAY, 72)})
        train = self._args(tmp_path / "t", "2023-06-02", "2023-06-03T23:59:59.999Z")
        assert cli.main([*train, "--hypothesis-id", "HX-dev", "--trial-id", "cli-dev"]) == 0
        with TrialRegistry(tmp_path / "t" / "trials.db") as registry:
            row = registry.get("cli-dev")
            assert row is not None and row.split == "train" and row.reads_validation is False
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 276)


class TestTheForwardAdmissionStays:
    def test_the_window_that_refuses_a_validation_read_still_governs_a_forward_trial(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "hx")
        with pytest.raises(ForwardOnlyFamilyError):
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True)
        trial = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_START + 2 * MS_PER_DAY - 1)
        assert governing_forward_window(trial) == (FORWARD_START, FORWARD_END)
        require_before_forward(FORWARD_START - MS_PER_DAY, trial.end_ms, trial=trial)

    def test_every_earlier_refusal_of_the_guard_still_admits_nothing(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "hx")
        draft = draft_family(tmp_path / "draft")
        end = FORWARD_START + MS_PER_DAY - 1
        for hypothesis_id, path in (("H3", document), ("HZ", document), (UNDECIDED_ID, draft)):
            assert governing_forward_window(ForwardTrial(hypothesis_id, path, FORWARD_START, end)) is None, (
                hypothesis_id
            )

    def test_an_admitted_forward_run_is_registered_and_counted(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx", EARLIEST_WINDOW)
        bars = forward_bars()
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                forward_spec(bars, "fwd"),
                synthetic_market(bars),
                artifacts_dir=tmp_path / "art",
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            assert bt.run().status == "completed"
            row = registry.get("fwd")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (89, 276)


class TestFailClosed:
    NO_READER = (
        "no parser has read whether it declares a forward window (cts.validation.hypothesis_doc, which installs the "
        "reading on import, was not imported in this process)"
    )

    def _refused_everywhere(self, document: Path, record: Path, clause: str) -> None:
        with pytest.raises(LockedTestSplitError) as caught:
            check_test_unlock(True, document, record_path=record, write_marker=False, hypothesis_id=UNDECIDED_ID)
        assert str(caught.value) == unlock_refusal(document, clause)
        with pytest.raises(ForwardOnlyFamilyError) as refused:
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True)
        assert str(refused.value) == validation_refusal(document, clause=clause)
        guard_family_may_register(UNDECIDED_ID, document, reads_validation=False)  # train-only is not asked
        assert read_test_split_opening() is None

    def test_without_a_reader_nothing_is_unlocked_or_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain, record = undecided_family(tmp_path / "plain")
        monkeypatch.setattr(splits, "_FORWARD_WINDOW_READER", None)
        assert forward_only_refusal(plain) == self.NO_READER
        self._refused_everywhere(plain, record, self.NO_READER)

    def test_a_reading_that_fails_is_refused_the_same_way(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain, record = undecided_family(tmp_path / "plain")
        forward, _ = forward_family(tmp_path / "hx")

        def failing(_path: Path) -> tuple[int, int] | None:
            raise HypothesisDocumentError("8.1 block: the file\n  changed under the reader")

        monkeypatch.setattr(splits, "_FORWARD_WINDOW_READER", failing)
        clause = (
            "whether it declares a forward window cannot be read (HypothesisDocumentError: 8.1 block: the file changed "
            "under the reader)"
        )
        assert forward_only_refusal(plain) == clause
        self._refused_everywhere(plain, record, clause)
        trial = ForwardTrial(UNDECIDED_ID, forward, FORWARD_START, FORWARD_START + MS_PER_DAY - 1)
        assert governing_forward_window(trial) is None


class TestTheMessages:
    def test_each_names_its_case_the_owners_words_and_e77(self, tmp_path: Path) -> None:
        proposal = (ROOT / "docs" / "decisions" / "h7_proposal.md").read_text(encoding="utf-8")
        block = proposal[proposal.index("**Items 1, 3, 4, 5 and 6 decided, and H7 opened (2026-11-25, E-75).**") :]
        assert f"**{ITEM_3}** {GLOSS}" in block, "the words as the record has them"
        assert splits._FORWARD_DATA_ONLY == (
            f"the owner's item 3 of 2026-11-25, {ITEM_3} {GLOSS}, docs/decisions/h7_proposal.md"
        )
        document, record = forward_family(tmp_path / "hx")
        with pytest.raises(LockedTestSplitError) as locked:
            check_test_unlock(True, document, record_path=record, write_marker=False)
        with pytest.raises(ForwardOnlyFamilyError) as refused:
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True, trial_id="t")
        for message, case in (
            (str(locked.value), "the test split cannot be unlocked for family HX"),
            (str(refused.value), "trial 't' under family 'HX' reads the validation split"),
        ):
            assert message.startswith(case) and DECLARES in message, message
            assert ITEM_3 in message and GLOSS in message and "(E-77; " in message and "\n" not in message, message


class TestTheInertStateToday:
    def test_no_existing_family_is_forward_only(self) -> None:
        """The five hypothesis documents declare no forward window, so nothing that was admitted under them is
        refused: their unlocks and validation reads are refused or admitted as before (their own files pin it)."""
        for name in ("HYPOTHESIS.md", "HYPOTHESIS_H2.md", "HYPOTHESIS_H3.md", "HYPOTHESIS_H4.md", "HYPOTHESIS_H5.md"):
            assert forward_only_refusal(ROOT / "docs" / name) is None, name


class TestTheMovedPins:
    """E-77 (2): the two pins of E-75's file that E-77 (1) failed, as the probe predicted, each with its reason."""

    MOVED = (
        "test_a_document_that_declares_a_forward_window_could_still_unlock_the_test_split",
        "test_the_test_split_lock_does_not_change",
    )

    def test_each_moved_pin_keeps_its_name_and_carries_its_reason(self) -> None:
        text = (ROOT / "tests" / "test_forward_window_declaration.py").read_text(encoding="utf-8")
        for name in self.MOVED:
            assert text.count(f"def {name}(") == 1, name
            body = text.split(f"def {name}(")[1].split("\n    def ")[0].split("\nclass ")[0]
            assert "Moved at E-77: this pinned " in body and "the name stays" in body, name
        assert 'assert "forward" not in body.lower()' not in text
        assert "(Moved at E-77: a document that declares a\n  forward window now unlocks no test split" in text


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
#: the dated block of E-77, and the SHA-256 of the text above it: the file as the base 1642804 left it, one blank line
#: added, computed before the block was appended and found again after it
CLOSURE_MARKER = "**E-77 (2026-11-30).**"
CLOSURE_BEFORE_E77_SHA256 = "cc9c7552077ee59d2084ff9c8e1f4bb9a953f66acdf6a7a1962a66fa44542ef5"
ENDS = "a fresh registry counts 88 / 275."


def _flat(text: str) -> str:
    return " ".join(text.split())


class TestTheRecords:
    """E-77 (3): the dated block of the closing record, the protocol, the moved record pin."""

    def test_the_closing_record_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        assert raw.count(CLOSURE_MARKER) == 1 and raw.index("**E-75 (2026-11-25).**") < raw.index(CLOSURE_MARKER)
        before = raw[: raw.index(CLOSURE_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E77_SHA256
        assert before.endswith(ENDS + "\n\n") and raw.endswith(ENDS + "\n"), "the block is the record's last"
        block = _flat(raw[raw.index(CLOSURE_MARKER) :])
        for phrase in (
            "A document that declares a forward window now decides on forward data only, in code: it unlocks no test "
            "split and admits no validation read.",
            f'**{ITEM_3}** ("forward data only (recommended)", 2026-11-25;',
            "a frozen, undecided document that declares a forward window could still unlock the test split",
            "the rows it adds to rule R1's count are all forward ones, the paper trial and the replays that take `N` "
            "from 88 to 99 at the gate",
            '**«ادامه بده»** ("continue") of 2026-11-25',
            "relayed and recorded by the orchestrator session",
            "the owner wrote nothing else for E-77.",
            "as its last refusal: after every earlier one and after the Stage 5 hash rule",
            "(`ForwardOnlyFamilyError`, a kind of `UnfrozenPreregistrationError`, so the command exits 3",
            "under the family's own id and its `-dev` id alike.",
            "**What stays admitted.** Train-only trials under such a document, under both ids",
            "E-75's one admission is unchanged",
            "It logged 1,128 calls: of the 97 unlocks that pass today, one is under a document that declares a forward "
            "window (the open pin); of the 151 validation reads that pass today, 71 are",
            "the suite gave 2 failed, 2152 passed, 5 skipped, 6 xfailed",
            "`test_a_document_that_declares_a_forward_window_could_still_unlock_the_test_split` now pins the refusal",
            "E-75's \"the block is the record's last\"",
            "no document format now admits both a forward window and a test-split opening or a validation read",
            "(2057) was its own tip's and left out E-76's 78 tests: main `1642804` gave 2135",
            "**Nothing above this block changes.** No record, evidence file, row, threshold, kill level, ceiling or "
            "count moved, the test split stays locked, and a fresh registry counts 88 / 275.",
        ):
            assert phrase in block, phrase
        for commit in ("`1642804`", "`8c45142`", "`33da02d`"):
            assert commit in block, commit

    def test_the_protocol_says_it(self) -> None:
        protocol = _flat((ROOT / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8"))
        section = protocol.split("## 5. Trials and the registry")[1].split("## 6. ")[0]
        assert section.index("**One forward window (E-75, 2026-11-25).**") < section.index(
            "**Forward data only (E-77, 2026-11-30).**"
        )
        for phrase in (
            "it never unlocks the test split, and no trial that reads the validation split is registered under it, "
            "under the family's own id or its `-dev` id.",
            "so every earlier refusal reads as it did",
            "Train-only trials under such a document stay admitted, so its development lane runs, and so does the one "
            "forward admission of E-75.",
        ):
            assert phrase in section, phrase

    def test_the_moved_record_pin_carries_its_reason(self) -> None:
        e75 = (ROOT / "tests" / "test_forward_window_declaration.py").read_text(encoding="utf-8")
        assert "Moved at E-77: this pinned that the block was the record's last" in e75
        assert '"the E-75 block ends where it ended"' in e75
