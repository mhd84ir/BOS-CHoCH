"""Splits and the locked test partition (plan task E-10; docs/HYPOTHESIS.md §6).

Tests named by the plan: loading the test split without the unlock raises; a hash mismatch raises
(the Stage 5 rule, already implemented behind ``require_hash``). Task E-38 adds the family-aware
parameters of ``check_test_unlock`` and the program-wide single-opening marker.

Moved at E-60 (2026-11-09): until then the tests of the unlock, of the hash rule and of the marker passed with the
defaults, H1's document and record. H1 is decided FAIL and a family that passed no validation never unlocks the
test split (``tests/test_decided_families.py``), so those tests now hand ``check_test_unlock``, the harness and the
store the frozen document and record of the undecided test family ``HX`` (the ``hx`` fixture,
``tests/decided_helpers.py``): a copy of H1's document that declares ``HX``. What each of them establishes — the
flag, the document, the hash, the single opening — is unchanged; that H1's own defaults no longer unlock is pinned
where the default was used.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from cts.backtest import splits as splits_module
from cts.backtest.harness import Backtest, run_from_store
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    DEFAULT_PREREGISTRATION_PATH,
    DEFAULT_SPLITS_PATH,
    LockedTestSplitError,
    OpeningRecord,
    Split,
    Splits,
    SplitsError,
    check_test_unlock,
    current_opening_token,
    declare_test_split_opening,
    hypothesis_sha256,
    read_test_split_opening,
    record_test_split_opening,
    recorded_hypothesis_sha256,
)
from cts.core.time import parse_utc
from cts.data.binance_vision import Dataset, read_zip_csv
from cts.data.bronze import funding_to_bronze, klines_to_bronze
from cts.data.loader import SilverStore
from cts.data.silver import build_silver_funding, build_silver_klines, write_silver_by_month
from cts.validation.registry import TrialRegistry
from tests.decided_helpers import UNDECIDED_ID, undecided_family
from tests.harness_helpers import make_spec, synthetic_market
from tests.synthetic import random_walk_bars

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
ROOT = Path(__file__).resolve().parent.parent
REPO_MARKER = ROOT / "config" / "test_split_opened.json"

TRAIN = ("2020-02-01T00:00:00.000Z", "2024-01-31T23:59:59.999Z")
VALIDATION = ("2024-02-01T00:00:00.000Z", "2025-05-31T23:59:59.999Z")
TEST = ("2025-06-01T00:00:00.000Z", "2026-10-15T23:59:59.999Z")


@pytest.fixture
def hx(tmp_path: Path) -> tuple[Path, Path]:
    """``(document, record)`` of the undecided test family: frozen, hashed by its own record, and free to unlock."""
    return undecided_family(tmp_path / "hx")


class TestSplitsFile:
    def test_boundaries_match_the_pre_registration(self) -> None:
        s = Splits.load()
        assert s.source_path == DEFAULT_SPLITS_PATH and s.symbol == "BTCUSDT" and s.interval == "1h"
        assert (s.train.start_utc, s.train.end_utc) == TRAIN
        assert (s.validation.start_utc, s.validation.end_utc) == VALIDATION
        assert (s.test.start_utc, s.test.end_utc) == TEST
        hypothesis = DEFAULT_HYPOTHESIS_PATH.read_text()
        for iso in (*TRAIN, *VALIDATION, *TEST):
            date, time = iso.split("T")
            assert f"{date} {time[:-1]}" in hypothesis, f"{iso} is not the boundary written in HYPOTHESIS.md §6"

    def test_contiguous_ordered_and_roles(self) -> None:
        s = Splits.load()
        assert s.train.end_ms + 1 == s.validation.start_ms and s.validation.end_ms + 1 == s.test.start_ms
        assert s.get("validation") is s.validation and [x.name for x in s.all] == ["train", "validation", "test"]
        assert "decision" in s.validation.role and "once" in s.test.role
        with pytest.raises(SplitsError):
            s.get("holdout")

    def test_overlap_queries(self) -> None:
        s = Splits.load()
        v_end, t_start = s.validation.end_ms, s.test.start_ms
        assert s.overlapping(parse_utc("2024-06-01"), parse_utc("2024-06-30")) == ("validation",)
        assert s.overlapping(v_end - 10, t_start + 10) == ("validation", "test")
        assert s.touches_test(t_start, t_start) and not s.touches_test(v_end, v_end)
        assert s.touches_test(parse_utc("2020-01-01"), parse_utc("2030-01-01"))
        assert s.test.contains(parse_utc("2026-01-01")) and not s.train.contains(parse_utc("2026-01-01"))
        assert s.overlapping(parse_utc("2019-01-01"), parse_utc("2019-12-31")) == ()

    def test_malformed_files(self, tmp_path: Path) -> None:
        raw = json.loads(DEFAULT_SPLITS_PATH.read_text())
        raw["splits"]["validation"]["start"] = "2024-02-02T00:00:00.000Z"  # leaves a one-day hole
        bad = tmp_path / "splits.json"
        bad.write_text(json.dumps(raw))
        with pytest.raises(SplitsError, match="contiguous"):
            Splits.load(bad)
        del raw["splits"]["test"]
        bad.write_text(json.dumps(raw))
        with pytest.raises(SplitsError, match="test"):
            Splits.load(bad)
        bad.write_text("[]")
        with pytest.raises(SplitsError):
            Splits.load(bad)
        with pytest.raises(SplitsError, match="cannot read"):
            Splits.load(tmp_path / "missing.json")
        with pytest.raises(SplitsError):
            Split("train", 10, 10)
        with pytest.raises(SplitsError):
            Split("other", 0, 10)


class TestUnlockRule:
    def test_locked_without_flag(self) -> None:
        with pytest.raises(LockedTestSplitError, match="locked"):
            check_test_unlock(False)

    def test_unlock_requires_the_hypothesis_document(self, tmp_path: Path, hx: tuple[Path, Path]) -> None:
        with pytest.raises(LockedTestSplitError, match="pre-registration document"):
            check_test_unlock(True, tmp_path / "HYPOTHESIS.md")
        # the committed H1 document exists, and passed here until E-60: its family is decided FAIL
        with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
            check_test_unlock(True)
        document, record = hx
        check_test_unlock(True, document, record_path=record)  # a frozen document exists: Stage <= 4 unlock passes

    def test_hash_mismatch_raises(self, tmp_path: Path, hx: tuple[Path, Path]) -> None:
        """Moved at E-69: two of the three records of the hash rule named no family and the third did not exist, and
        all three reached the hash rule at Stage 5. Since E-69 the unlock refuses a record that is missing or names no
        family before the hash rule, so the two records now name the document's family, HX, and the hash rule is shown
        on them as before; the missing record is refused by its absence, and the hash rule's own "unreadable" is
        pinned on ``recorded_hypothesis_sha256``, which still says it."""
        document, own_record = hx
        record = tmp_path / "preregistration.json"
        record.write_text(json.dumps({"hypothesis_family": "HX", "sha256": "0" * 64}))
        with pytest.raises(LockedTestSplitError, match="edited after registration"):
            check_test_unlock(True, document, require_hash=True, record_path=record)
        record.write_text(json.dumps({"hypothesis_family": "HX", "sha256": "short"}))
        with pytest.raises(LockedTestSplitError, match="no valid sha256"):
            check_test_unlock(True, document, require_hash=True, record_path=record)
        with pytest.raises(LockedTestSplitError, match=r"none\.json: it does not exist, .* \(E-69\)$"):
            check_test_unlock(True, document, require_hash=True, record_path=tmp_path / "none.json")
        with pytest.raises(LockedTestSplitError, match="unreadable"):
            recorded_hypothesis_sha256(tmp_path / "none.json")
        # H1's committed document still matches its record (the test below); the rule is not reached for it any more
        with pytest.raises(LockedTestSplitError, match="it is decided FAIL"):
            check_test_unlock(True, require_hash=True)
        check_test_unlock(True, document, require_hash=True, record_path=own_record)  # the document matches its record

    def test_hypothesis_document_is_unchanged_since_registration(self) -> None:
        """Guards the change-control rule of HYPOTHESIS.md: any edit changes the hash and fails here."""
        record = json.loads(DEFAULT_PREREGISTRATION_PATH.read_text())
        assert record["document"] == "docs/HYPOTHESIS.md" and record["hypothesis_family"] == "H1"
        assert hypothesis_sha256() == recorded_hypothesis_sha256() == record["sha256"]

    def test_family_aware_unlock_with_another_document_and_record(self, tmp_path: Path, hx: tuple[Path, Path]) -> None:
        """E-38: the governing family's document and record are parameters; the H1 defaults are unchanged.

        Moved at E-61: the document was a one-line file, ``# family HX``, with a record of its hash, and it unlocked.
        A file without a §8.1 block is no pre-registration and no longer unlocks, whatever record stands beside it
        (pinned first); the parameters and the hash rule are exercised on the test family's frozen copy and its
        record.

        Moved at E-62: "the H1 record does not vouch for the HX document" was shown by the hash rule, at Stage 5
        alone; at Stage ≤ 4 the same pair unlocked and the marker named H1. A record of another family is refused by
        its family now, before the hash rule and at both stages; the hash rule is shown on the family's own record
        (the edited document below)."""
        bare = tmp_path / "HYPOTHESIS_HX.md"
        bare.write_text("# family HX\n", encoding="utf-8")
        bare_record = tmp_path / "preregistration_hx.json"
        bare_record.write_text(
            json.dumps({"hypothesis_family": "HX", "document": bare.name, "sha256": hypothesis_sha256(bare)})
        )
        for require_hash in (False, True):
            with pytest.raises(LockedTestSplitError, match="has no §8.1 block and is not a pre-registration"):
                check_test_unlock(
                    True,
                    bare,
                    require_hash=require_hash,
                    record_path=bare_record,
                    marker_path=tmp_path / "bare.json",
                    opening_token="bare",
                )
        assert not (tmp_path / "bare.json").exists()
        doc, record = hx
        marker = tmp_path / "opened.json"
        check_test_unlock(True, doc, require_hash=True, record_path=record, marker_path=marker, opening_token="hx-1")
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.hypothesis_id == "HX" and opening.opening_token == "hx-1"
        assert opening.document_sha256 == hypothesis_sha256(doc) == opening.record_sha256
        # the H1 record does not vouch for the HX document, with or without the hash rule
        for require_hash in (True, False):
            with pytest.raises(LockedTestSplitError, match="it is the record of family H1") as foreign:
                check_test_unlock(
                    True, doc, require_hash=require_hash, marker_path=tmp_path / "other.json", opening_token="x"
                )
            assert "edited after registration" not in str(foreign.value)
        assert not (tmp_path / "other.json").exists()
        # an edited HX document is refused against the HX record
        doc.write_text(doc.read_text(encoding="utf-8") + "\nedited after its freeze\n", encoding="utf-8")
        with pytest.raises(LockedTestSplitError, match="edited after registration"):
            check_test_unlock(
                True, doc, require_hash=True, record_path=record, marker_path=tmp_path / "x.json", opening_token="hx-2"
            )
        assert not (tmp_path / "x.json").exists(), "a refused unlock writes no marker"


class TestSingleOpening:
    """E-38: the program-wide marker is written at the first unlock and refuses every later one."""

    def test_first_unlock_writes_the_marker_and_later_attempts_are_refused(
        self, tmp_path: Path, hx: tuple[Path, Path]
    ) -> None:
        document, record = hx
        marker = tmp_path / "opened.json"

        def unlock(flag: bool = True, **kw: object) -> None:
            check_test_unlock(flag, document, record_path=record, marker_path=marker, **kw)  # type: ignore[arg-type]

        assert read_test_split_opening(marker) is None and current_opening_token() is None
        with declare_test_split_opening("trial-1"):
            assert current_opening_token() == "trial-1"
            unlock()
            unlock()  # the same opening may read again (bars, marks, funding)
        assert current_opening_token() is None
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.opening_token == "trial-1" and opening.hypothesis_id == UNDECIDED_ID
        assert opening.document == str(document) and opening.document_sha256 == hypothesis_sha256(document)
        assert opening.record_sha256 == recorded_hypothesis_sha256(record) and opening.commit not in ("", "unknown")
        assert opening.opened_utc.endswith("Z") and "once" in opening.note
        payload = json.loads(marker.read_text(encoding="utf-8"))
        assert payload == opening.to_dict() and OpeningRecord.from_mapping(payload) == opening
        # every later attempt without that token is refused, for any family, with or without a declared opening
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            unlock()
        with declare_test_split_opening("trial-2"), pytest.raises(LockedTestSplitError, match="trial trial-1"):
            unlock()
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            unlock(opening_token="trial-2")
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            check_test_unlock(True, marker_path=marker)  # H1's defaults meet the marker before their own refusal
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            check_test_unlock(
                True, tmp_path / "HYPOTHESIS_HX.md", record_path=tmp_path / "none.json", marker_path=marker
            )
        unlock(opening_token="trial-1")  # the recorded opening still passes
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            record_test_split_opening(opening, marker)
        with pytest.raises(LockedTestSplitError, match="locked"):
            unlock(False, opening_token="trial-1")

    def test_an_undeclared_unlock_locks_everything_afterwards(self, tmp_path: Path, hx: tuple[Path, Path]) -> None:
        document, record = hx
        marker = tmp_path / "opened.json"
        check_test_unlock(True, document, record_path=record, marker_path=marker)  # no token: a one-shot opening
        opening = read_test_split_opening(marker)
        assert opening is not None and opening.opening_token is None
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            check_test_unlock(True, document, record_path=record, marker_path=marker)
        with declare_test_split_opening("later"), pytest.raises(LockedTestSplitError, match="opened once already"):
            check_test_unlock(True, document, record_path=record, marker_path=marker)

    def test_default_marker_is_isolated_from_the_repository_and_unreadable_markers_lock(
        self, tmp_path: Path, hx: tuple[Path, Path]
    ) -> None:
        document, record = hx
        assert splits_module.DEFAULT_TEST_SPLIT_OPENED_PATH != REPO_MARKER, "tests/conftest.py redirects the marker"
        assert not REPO_MARKER.exists(), "the test split has never been opened"
        check_test_unlock(True, document, record_path=record, opening_token="default-path")
        assert read_test_split_opening() is not None and not REPO_MARKER.exists()
        bad = tmp_path / "bad.json"
        bad.write_text("[]")
        with pytest.raises(LockedTestSplitError, match="not a JSON object"):
            check_test_unlock(True, document, record_path=record, marker_path=bad, opening_token="x")
        bad.write_text("{not json")
        with pytest.raises(LockedTestSplitError, match="unreadable"):
            check_test_unlock(True, document, record_path=record, marker_path=bad, opening_token="x")
        with pytest.raises(ValueError):
            with declare_test_split_opening(""):
                pass

    def test_harness_run_is_the_opening_and_a_second_run_is_refused(
        self, tmp_path: Path, hx: tuple[Path, Path]
    ) -> None:
        test_start = parse_utc("2025-06-01")
        bars = random_walk_bars(40, seed=1, start_ms=test_start, volume=Decimal("5000"))
        governing = {"hypothesis_path": hx[0], "preregistration_path": hx[1]}
        spec = dataclasses.replace(
            make_spec(bars, strategy="flat", variant="default", trial_id="opening-run", hypothesis_id=UNDECIDED_ID),
            unlock_test=True,
        )
        with TrialRegistry(tmp_path / "trials.db") as registry:
            # under H1, the harness's default family, the opening is refused before a row is registered (E-60)
            decided = dataclasses.replace(spec, hypothesis_id="H1", trial_id="h1-run")
            with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
                Backtest(decided, synthetic_market(bars), artifacts_dir=tmp_path / "h1", registry=registry).run()
            assert registry.get("h1-run") is None and read_test_split_opening() is None
            bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path / "a", registry=registry, **governing)
            result = bt.run()
            assert result.status == "completed" and registry.get("opening-run") is not None
            opening = read_test_split_opening()
            assert opening is not None and opening.opening_token == "opening-run"
            assert opening.hypothesis_id == UNDECIDED_ID
            second = dataclasses.replace(spec, trial_id="second-run")
            other = Backtest(
                second, synthetic_market(bars), artifacts_dir=tmp_path / "b", registry=registry, **governing
            )
            with pytest.raises(LockedTestSplitError, match="opened once already"):
                other.run()
            assert registry.get("second-run") is None and not other.out_dir.exists()
            # the opening run itself can be replayed under its own id only through the registry's duplicate check
            with pytest.raises(Exception, match="already registered"):
                Backtest(
                    spec, synthetic_market(bars), artifacts_dir=tmp_path / "c", registry=registry, **governing
                ).run()

    def test_run_from_store_declares_the_trial_id_as_the_opening(
        self, test_period_store: SilverStore, tmp_path: Path, hx: tuple[Path, Path]
    ) -> None:
        governing = {"hypothesis_path": hx[0], "preregistration_path": hx[1]}
        store = SilverStore(test_period_store.data_dir, unlock_test=True, **governing)
        bars = store_bars = None
        with declare_test_split_opening("peek"):
            store_bars = store.bars("BTCUSDT", "1h", parse_utc("2025-06-01"), parse_utc("2025-06-02T15:59:59.999Z"))
        assert store_bars is not None and len(store_bars) == 38 and bars is None
        opening = read_test_split_opening()
        assert opening is not None and opening.opening_token == "peek"
        # the store's reads inside run_from_store carry the trial id; here the marker already names another opening
        spec = dataclasses.replace(
            make_spec(
                store_bars, strategy="flat", variant="default", trial_id="from-store", hypothesis_id=UNDECIDED_ID
            ),
            unlock_test=True,
        )
        with TrialRegistry(tmp_path / "t.db") as registry, pytest.raises(LockedTestSplitError, match="trial peek"):
            run_from_store(store, spec, artifacts_dir=tmp_path / "art", registry=registry, **governing)


@pytest.fixture
def test_period_store(tmp_path: Path) -> SilverStore:
    """Silver data inside the test split: the 2025-03 sample shifted forward so that it starts on 2025-06-01."""
    payload = read_zip_csv(FIXTURES / "BTCUSDT-1h-2025-03.zip")
    bronze = klines_to_bronze(payload, symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h", ingested_utc="t")
    shift = parse_utc("2025-06-01") - parse_utc("2025-03-01")
    bronze = bronze.with_columns(pl.col("open_time_ms") + shift, pl.col("close_time_ms") + shift)
    silver = build_silver_klines(bronze, interval="1h")
    write_silver_by_month(silver, tmp_path / "data", symbol="BTCUSDT", dataset=Dataset.KLINES, interval="1h")
    funding = build_silver_funding(
        funding_to_bronze(
            read_zip_csv(FIXTURES / "BTCUSDT-fundingRate-2026-09.zip"), symbol="BTCUSDT", ingested_utc="t"
        )
    )
    write_silver_by_month(funding, tmp_path / "data", symbol="BTCUSDT", dataset=Dataset.FUNDING_RATE, interval=None)
    return SilverStore(tmp_path / "data")


class TestLoaderLock:
    JUNE_START, JUNE_END = parse_utc("2025-06-01"), parse_utc("2025-06-02T15:59:59.999Z")

    def test_loading_test_split_without_unlock_raises(self, test_period_store: SilverStore) -> None:
        with pytest.raises(LockedTestSplitError):
            test_period_store.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)
        with pytest.raises(LockedTestSplitError):
            test_period_store.split_bars("BTCUSDT", "1h", "test")
        with pytest.raises(LockedTestSplitError):
            test_period_store.funding("BTCUSDT", parse_utc("2026-09-01"), parse_utc("2026-09-30T23:59:59.999Z"))
        with pytest.raises(LockedTestSplitError):
            test_period_store.funding_schedule(
                "BTCUSDT", parse_utc("2026-09-01"), parse_utc("2026-09-30T23:59:59.999Z")
            )

    def test_window_straddling_validation_and_test_is_locked(self, test_period_store: SilverStore) -> None:
        with pytest.raises(LockedTestSplitError):
            test_period_store.bars("BTCUSDT", "1h", parse_utc("2025-05-31"), self.JUNE_END)

    def test_validation_and_train_windows_are_not_locked(self, test_period_store: SilverStore) -> None:
        # no bars exist there in this fixture store, but the lock must not fire
        assert (
            test_period_store.bars("BTCUSDT", "1h", parse_utc("2025-05-01"), parse_utc("2025-05-31T23:59:59.999Z"))
            == []
        )
        assert test_period_store.split_bars("BTCUSDT", "1h", "validation") == []
        assert test_period_store.split_bars("BTCUSDT", "1h", "train") == []

    def test_unlock_with_document_serves_the_test_split(
        self, test_period_store: SilverStore, hx: tuple[Path, Path]
    ) -> None:
        # the store's default document is H1's, which no longer unlocks (E-60): nothing is served and no marker written
        with pytest.raises(LockedTestSplitError, match="for family H1 .* it is decided FAIL"):
            SilverStore(test_period_store.data_dir, unlock_test=True).bars(
                "BTCUSDT", "1h", self.JUNE_START, self.JUNE_END
            )
        assert read_test_split_opening() is None
        unlocked = SilverStore(
            test_period_store.data_dir, unlock_test=True, hypothesis_path=hx[0], preregistration_path=hx[1]
        )
        with declare_test_split_opening("one-opening"):  # two reads of the same declared opening (E-38)
            bars = unlocked.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)
            assert len(bars) == 38 and bars[0].open_time_ms == self.JUNE_START
            schedule = unlocked.funding_schedule(
                "BTCUSDT", parse_utc("2026-09-01"), parse_utc("2026-09-30T23:59:59.999Z")
            )
            assert len(schedule) == 13
        opening = read_test_split_opening()
        assert opening is not None and opening.opening_token == "one-opening"
        with pytest.raises(LockedTestSplitError, match="opened once already"):
            unlocked.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)

    def test_unlock_without_document_or_with_hash_mismatch_stays_locked(
        self, test_period_store: SilverStore, tmp_path: Path, hx: tuple[Path, Path]
    ) -> None:
        document, own_record = hx
        no_doc = SilverStore(test_period_store.data_dir, unlock_test=True, hypothesis_path=tmp_path / "HYPOTHESIS.md")
        with pytest.raises(LockedTestSplitError):
            no_doc.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)
        record = tmp_path / "preregistration.json"
        # Moved at E-69: the record named no family and reached the hash rule; since E-69 the unlock refuses such a
        # record before the hash rule, so it names the document's family, HX, and the mismatch is still what refuses
        record.write_text(json.dumps({"hypothesis_family": "HX", "sha256": "f" * 64}))
        stage5 = SilverStore(
            test_period_store.data_dir,
            unlock_test=True,
            hypothesis_path=document,
            require_hypothesis_hash=True,
            preregistration_path=record,
        )
        with pytest.raises(LockedTestSplitError, match="edited after registration"):
            stage5.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)
        # H1's defaults, document and matching record, served these bars until E-60; the decision refuses them now
        h1 = SilverStore(test_period_store.data_dir, unlock_test=True, require_hypothesis_hash=True)
        with pytest.raises(LockedTestSplitError, match="it is decided FAIL"):
            h1.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)
        stage5_ok = SilverStore(
            test_period_store.data_dir,
            unlock_test=True,
            hypothesis_path=document,
            require_hypothesis_hash=True,
            preregistration_path=own_record,
        )
        assert len(stage5_ok.bars("BTCUSDT", "1h", self.JUNE_START, self.JUNE_END)) == 38
