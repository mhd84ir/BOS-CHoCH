"""E-75: H7 opened on forward data only, and the forward-window declaration that E-72 left to its own task.

On 2026-11-25 the owner answered «H7 را باز کن» ("open H7") and chose forward data only, with the test split kept
locked (``docs/decisions/h7_proposal.md`` §8 items 1 and 3). E-72 had made every window past the test split's end
refused under every id, and its record said that a family wanting forward data "needs its own task to add the
declaration, its parser rule and its count under rule R1". This file pins that task.

* **The declaration and its parser rule.** A §8.1 block may declare ``forward_window`` with a quoted ``start`` and
  ``end``: the start a 00:00 UTC strictly after the test split's end (``config/splits.json``) and not before the
  document's freeze, the end the last millisecond of a UTC day after it, and no other key. A broken declaration makes
  the whole block unparseable, so the document governs nothing. Every existing document parses exactly as before.
* **The one admission.** ``require_before_forward`` admits a span past the boundary only for a caller that names the
  trial it reads for (the two harnesses, ``python -m cts.backtest``, and the loader and the manifest hash inside a
  harness's run from a store), and only when the trial's document would admit a validation read under its id (frozen,
  undecided, the id's family, parsed), it declares a forward window, the trial runs under the family's own id, its
  window lies inside the forward window, and everything it reads, warm-up included, lies after the test split's end and
  not after its window. Every other case keeps E-72's refusal word for word; a declared window that does not admit a
  trial refuses with its own words, naming it.
* **The count.** Such a trial is registered with the counting flag set (split ``forward``), so ``count_all()`` counts it
  as a validation read and the family's ceiling bounds it. A fresh registry still counts 88 / 275.
* **What stays refused.** The backfill, ``download`` and every direct reader of E-73 and E-74 name no trial and refuse
  whatever is declared around them. The test-split lock does not change. (Moved at E-77: a document that declares a
  forward window now unlocks no test split and admits no validation read, ``tests/test_forward_only_lock.py``; the
  two pins of the lock below say so.)
* **The inert state today.** No document in the repository declares a forward window, so nothing is admitted until H7's
  freeze.

The test family ``HX`` (``tests/decided_helpers.py``, rule 7) and synthetic bars in temporary directories only: no
data store, no ``CTS_DATA_DIR``, no network, no real bar after 2026-10-15. The bars dated 2026-10-15 onwards that this
file writes are random walks.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from decimal import Decimal
from pathlib import Path

import pytest

import cts.backtest.splits as splits
import scripts.aggregate_quality_report as aggregate
import scripts.backfill as backfill
import scripts.funding_intervals as intervals
from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest, RunSpec, data_manifest_hash, load_market_data, run_from_store
from cts.backtest.portfolio import PortfolioBacktest, PortfolioRunSpec, run_set_from_store
from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    STATUS_DRAFT,
    ForwardDataError,
    ForwardTrial,
    LockedTestSplitError,
    Splits,
    UnfrozenPreregistrationError,
    check_test_unlock,
    declare_forward_trial,
    declared_family,
    declared_forward_trial,
    document_status,
    governing_forward_window,
    guard_family_may_register,
    install_forward_window_reader,
    read_test_split_opening,
    require_before_forward,
)
from cts.core.time import MS_PER_DAY, format_utc, month_bounds_ms, parse_utc
from cts.core.types import Bar
from cts.data.binance_vision import Dataset, Manifest, daily_file, download
from cts.data.bronze import layer_dir
from cts.data.loader import SilverStore
from cts.data.universe_screen import ScreenParams, daily_silver_paths, load_daily_quote_volume, symbol_measures
from cts.validation import hypothesis_doc
from cts.validation.families import hypothesis_document_for
from cts.validation.hypothesis_doc import (
    ForwardWindow,
    HypothesisDocumentError,
    extract_preregistered_yaml,
    forward_window_of,
    load_preregistered,
    preregistration_refusal,
    trial_ceiling_for,
)
from cts.validation.registry import TrialBudgetExceededError, TrialRegistry, bootstrap_registry
from tests.decided_helpers import UNDECIDED_ID, govern_undecided_family, undecided_family
from tests.harness_helpers import make_spec, synthetic_market
from tests.portfolio_helpers import market_of, settlements_every, write_bars, write_funding, write_registry
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import registry_of, set_spec

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = Splits.load().test.end_ms
FORWARD_START = parse_utc("2027-02-01T00:00:00.000Z")
FORWARD_END = parse_utc("2030-01-31T23:59:59.999Z")
#: H7's window as the proposal has it (§3.2, §4): from 2027-02-01, the R36 reading three years later
FORWARD_WINDOW = 'forward_window:\n  start: "2027-02-01T00:00:00.000Z"\n  end: "2030-01-31T23:59:59.999Z"\n'
#: a window from the first day after the test split, for runs whose warm-up must reach back to the boundary
EARLIEST_WINDOW = 'forward_window:\n  start: "2026-10-16T00:00:00.000Z"\n  end: "2030-01-31T23:59:59.999Z"\n'
#: what E-72's refusal ends with, word for word: every case but the one admission still reads it
NO_FORWARD_DATA = (
    "a bar after it belongs to no split, and no window that reaches past it is read, run, registered or fetched, under "
    "any family or id (E-72; docs/decisions/h7_proposal.md §5.1 item 1); a family that wants forward data needs its "
    "own task to declare a forward window in its document, with a parser rule and its count under rule R1"
)
#: what every refusal by a declared forward window ends with
E75_TAIL = (
    "(E-75; a forward trial runs under its family's own id, its window lies inside its document's forward window, and "
    "all it reads lies after the test split's end and not after the trial's window)"
)
#: what the §8.1 parser made of every existing document at the base 42660b6, and makes now: the SHA-256 of the repr of
#: every field but ``forward_window``, and the parser's refusal of it as its declared family's pre-registration
BASE_PARSE = {
    "HYPOTHESIS.md": ("bcd3b57a1381c1374a017a45b94cbb3fcf49888c7c06c72520cec8bb46d0074b", None),
    "HYPOTHESIS_H2.md": (
        "f7fab93fb9a654f9e8a760c4f7396fe7ed02286e79e48f245d92c96f4e81fb0c",
        "8.1 block: 'registered_utc' is 'DRAFT' to the parser, a draft's",
    ),
    "HYPOTHESIS_H3.md": ("aba49c61589fd1ed0da8dc1f00024048c593dee1f09a9947a844f339e54113b5", None),
    "HYPOTHESIS_H4.md": ("e9022965fe39096f25e3243e8a290b1b4694e22c1dbb67af53a1e29141a3f898", None),
    "HYPOTHESIS_H5.md": (
        "b64f58be1bf89e733e8a0733a4423e92ea1f555e5d302b4316eb381cfd5394af",
        "8.1 block: 'registered_utc' is 'DRAFT' to the parser, a draft's",
    ),
}


def e72(what: str, start_ms: int, end_ms: int, trial_id: str = "") -> str:
    """E-72's refusal of ``[start_ms, end_ms]``, word for word."""
    label = f"trial {trial_id!r} is refused: " if trial_id else ""
    return (
        f"{label}the {what} {format_utc(start_ms)} → {format_utc(end_ms)} ends after the test split's end "
        f"(2026-10-15T23:59:59.999Z, config/splits.json): {NO_FORWARD_DATA}"
    )


def forward_family(root: Path, block: str = FORWARD_WINDOW, *extra: tuple[str, str]) -> tuple[Path, Path]:
    """``(document, record)`` of the test family ``HX``: H1's frozen document (registered 2026-10-15) declaring ``HX``,
    with ``block`` added to its §8.1 block and each ``extra`` pair replaced once."""
    family = f"hypothesis_family: {UNDECIDED_ID}\n"
    return undecided_family(root, DEFAULT_HYPOTHESIS_PATH, (family, family + block), *extra)


def draft_family(root: Path, block: str = FORWARD_WINDOW) -> Path:
    """The same copy as a draft (``registered_utc: "DRAFT"``), which the frozen-copy helper does not make."""
    text = DEFAULT_HYPOTHESIS_PATH.read_text(encoding="utf-8")
    for old, new in (
        ("hypothesis_family: H1\n", f"hypothesis_family: {UNDECIDED_ID}\n{block}"),
        ('registered_utc: "2026-10-15"\n', 'registered_utc: "DRAFT"\n'),
    ):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    document = root / f"HYPOTHESIS_{UNDECIDED_ID}.md"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_text(text, encoding="utf-8")
    assert document_status(document) == STATUS_DRAFT and declared_family(document) == UNDECIDED_ID
    return document


def forward_bars(n: int = 72, *, start_ms: int = FORWARD_START - MS_PER_DAY, symbol: str = "BTCUSDT") -> list[Bar]:
    """Hourly random-walk bars from ``start_ms``: by default one day of warm-up before 2027-02-01 and two days after."""
    return random_walk_bars(n, seed=11, start_ms=start_ms, symbol=symbol, volume=Decimal("5000"))


def forward_spec(
    bars: list[Bar], trial_id: str, *, hypothesis_id: str = UNDECIDED_ID, start_index: int = 24
) -> RunSpec:
    """A buy-and-hold run over ``bars`` after ``start_index`` warm-up bars, with no split (the record names it)."""
    spec = make_spec(
        bars,
        strategy="buy_hold",
        variant="default",
        start_index=start_index,
        trial_id=trial_id,
        hypothesis_id=hypothesis_id,
    )
    return dataclasses.replace(spec, split="")


def store_of(tmp_path: Path, bars_by_symbol: dict[str, list[Bar]]) -> SilverStore:
    """A silver store under ``tmp_path`` holding the bars, their mark bars and 8-hourly funding, and its registry."""
    data = tmp_path / "data"
    for symbol, bars in bars_by_symbol.items():
        write_bars(data, bars)
        write_bars(data, bars, dataset=Dataset.MARK_PRICE_KLINES)
        write_funding(data, symbol, settlements_every(bars, 8), 8)
    registry = write_registry(
        tmp_path / "symbols.csv", {s: (bars[0].open_time_ms, None) for s, bars in bars_by_symbol.items()}
    )
    return SilverStore(data, registry=registry)


def _fingerprint(document: Path) -> tuple[str, str | None]:
    try:
        pre = load_preregistered(document)
        fields = [(f.name, getattr(pre, f.name)) for f in dataclasses.fields(pre) if f.name != "forward_window"]
        text = repr(fields)
    except HypothesisDocumentError as exc:
        text = f"error: {exc}"
    family = declared_family(document)
    refusal = preregistration_refusal(document, family) if family else None
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), refusal


class TestTheParserRule:
    def test_every_existing_document_parses_exactly_as_before(self) -> None:
        """Moved at E-78: this pinned that the hypothesis documents were the five of the base 42660b6, none declaring a
        forward window. E-78 adds ``docs/HYPOTHESIS_H7.md``, a draft that declares H7's window, so it now pins that the
        five parse exactly as before and that the sixth is that draft: the parser reads its declaration, and it is
        refused as a draft's, so it governs nothing (``tests/test_h7_document.py``). The name stays."""
        documents = [p for p in sorted((ROOT / "docs").glob("HYPOTHESIS*.md")) if "ERRATA" not in p.name]
        assert [p.name for p in documents] == [*BASE_PARSE, "HYPOTHESIS_H7.md"]
        for document in documents[:-1]:
            assert _fingerprint(document) == BASE_PARSE[document.name], document.name
            raw = extract_preregistered_yaml(document.read_text(encoding="utf-8"))
            assert "forward_window" not in raw, document.name
            assert load_preregistered(document).forward_window is None and forward_window_of(document) is None
        h7 = documents[-1]
        assert load_preregistered(h7).forward_window == ForwardWindow(FORWARD_START, FORWARD_END)
        assert forward_window_of(h7) == (FORWARD_START, FORWARD_END)
        assert _fingerprint(h7)[1] == "8.1 block: 'registered_utc' is 'DRAFT' to the parser, a draft's"

    def test_a_declared_forward_window_is_read(self, tmp_path: Path) -> None:
        document, _record = forward_family(tmp_path / "fw")
        pre = load_preregistered(document)
        assert pre.forward_window == ForwardWindow(FORWARD_START, FORWARD_END)
        assert forward_window_of(document) == (FORWARD_START, FORWARD_END)
        assert (
            preregistration_refusal(document, UNDECIDED_ID) is None and trial_ceiling_for(UNDECIDED_ID, document) == 150
        )
        # nothing else of the block is read differently: the copy without the key parses to the same fields
        plain, _ = undecided_family(tmp_path / "plain")
        without = load_preregistered(plain)
        for field in dataclasses.fields(pre):
            if field.name not in ("raw", "forward_window"):
                assert getattr(pre, field.name) == getattr(without, field.name), field.name
        assert {k: v for k, v in pre.raw.items() if k != "forward_window"} == dict(without.raw)

    @pytest.mark.parametrize(
        ("block", "extra", "said"),
        [
            ("forward_window: null\n", (), "'forward_window' must be a mapping of exactly 'start' and 'end'"),
            ('forward_window: "2027-02-01"\n', (), "'forward_window' must be a mapping of exactly 'start' and 'end'"),
            (
                'forward_window:\n  start: "2027-02-01T00:00:00.000Z"\n',
                (),
                "'forward_window' must be a mapping of exactly 'start' and 'end'",
            ),
            (
                FORWARD_WINDOW + "  readings: [R12, R24, R36]\n",
                (),
                "'forward_window' must be a mapping of exactly 'start' and 'end'",
            ),
            (
                'forward_window:\n  start: 2027-02-01T00:00:00Z\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.start' must be a quoted UTC timestamp",
            ),
            (
                'forward_window:\n  start: "2027-02-01"\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.start' must be written as YYYY-MM-DDTHH:MM:SS.sssZ ('2027-02-01T00:00:00.000Z')",
            ),
            (
                'forward_window:\n  start: "after the freeze"\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.start' is not a UTC timestamp",
            ),
            (
                'forward_window:\n  start: "2027-02-01T01:00:00.000Z"\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.start' must be 00:00:00.000 UTC",
            ),
            (
                'forward_window:\n  start: "2026-10-15T00:00:00.000Z"\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.start' 2026-10-15T00:00:00.000Z must be after the test split's end "
                "(2026-10-15T23:59:59.999Z, config/splits.json)",
            ),
            (
                'forward_window:\n  start: "2025-06-01T00:00:00.000Z"\n  end: "2030-01-31T23:59:59.999Z"\n',
                (),
                "must be after the test split's end",
            ),
            (
                'forward_window:\n  start: "2027-02-01T00:00:00.000Z"\n  end: "2030-01-31T00:00:00.000Z"\n',
                (),
                "'forward_window.end' must be the last millisecond of a UTC day (23:59:59.999Z) after its start",
            ),
            (
                'forward_window:\n  start: "2027-02-01T00:00:00.000Z"\n  end: "2027-01-31T23:59:59.999Z"\n',
                (),
                "'forward_window.end' must be the last millisecond of a UTC day (23:59:59.999Z) after its start",
            ),
            (
                FORWARD_WINDOW,
                (('registered_utc: "2026-10-15"\n', 'registered_utc: "2027-02-01T00:00:01Z"\n'),),
                "'forward_window.start' 2027-02-01T00:00:00.000Z is before the freeze ('registered_utc' "
                "'2027-02-01T00:00:01Z'): a forward window starts on or after its document's freeze",
            ),
            (
                FORWARD_WINDOW,
                (('registered_utc: "2026-10-15"\n', 'registered_utc: "at the tag"\n'),),
                "'registered_utc' 'at the tag' is not a UTC timestamp, so the forward window cannot be checked "
                "against the freeze",
            ),
        ],
    )
    def test_a_broken_declaration_fails_closed(
        self, tmp_path: Path, block: str, extra: tuple[tuple[str, str], ...], said: str
    ) -> None:
        """The block does not parse, so the document governs nothing: no ceiling, no validation read, no unlock, and
        no forward read, which is refused with E-72's words."""
        document, record = forward_family(tmp_path / "broken", block, *extra)
        with pytest.raises(HypothesisDocumentError, match=re.escape(said)):
            load_preregistered(document)
        refusal = preregistration_refusal(document, UNDECIDED_ID)
        assert refusal is not None and said in refusal
        assert trial_ceiling_for(UNDECIDED_ID, document) is None
        with pytest.raises(UnfrozenPreregistrationError, match="the parser does not accept it"):
            guard_family_may_register(UNDECIDED_ID, document, reads_validation=True)
        trial = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_START + 2 * MS_PER_DAY - 1)
        assert governing_forward_window(trial) is None
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(trial.start_ms, trial.end_ms, trial=trial)
        assert str(caught.value) == e72("window", trial.start_ms, trial.end_ms)

    def test_the_earliest_start_and_a_start_on_the_freeze_parse(self, tmp_path: Path) -> None:
        first, _ = forward_family(tmp_path / "first", EARLIEST_WINDOW)
        assert load_preregistered(first).forward_window == ForwardWindow(BOUNDARY + 1, FORWARD_END)
        on_freeze, _ = forward_family(
            tmp_path / "on", FORWARD_WINDOW, ('registered_utc: "2026-10-15"\n', 'registered_utc: "2027-02-01"\n')
        )
        assert load_preregistered(on_freeze).forward_window == ForwardWindow(FORWARD_START, FORWARD_END)

    def test_a_draft_may_declare_one_and_admits_nothing(self, tmp_path: Path) -> None:
        document = draft_family(tmp_path / "draft")
        pre = load_preregistered(document)  # the freeze rule waits for the freeze
        assert pre.forward_window == ForwardWindow(FORWARD_START, FORWARD_END) and not pre.is_frozen
        trial = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_START + MS_PER_DAY - 1)
        assert governing_forward_window(trial) is None
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(trial.start_ms, trial.end_ms, trial=trial, trial_id="draft")
        assert str(caught.value) == e72("window", trial.start_ms, trial.end_ms, "draft")

    def test_the_boundary_is_read_from_config_splits_json(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document, _ = forward_family(tmp_path / "fw")
        assert "2026-10-15" not in (ROOT / "cts" / "validation" / "hypothesis_doc.py").read_text(encoding="utf-8")
        later = parse_utc("2027-12-31T23:59:59.999Z")
        monkeypatch.setattr(hypothesis_doc, "forward_boundary_ms", lambda: later)
        with pytest.raises(HypothesisDocumentError, match=re.escape("after the test split's end (2027-12-31T23:59")):
            load_preregistered(document)

    def test_the_reading_is_handed_down_once(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        assert splits._FORWARD_WINDOW_READER is hypothesis_doc.forward_window_of
        with pytest.raises(RuntimeError, match=r"cannot replace it \(E-75\)"):
            install_forward_window_reader(lambda _path: (FORWARD_START, FORWARD_END))
        install_forward_window_reader(hypothesis_doc.forward_window_of)  # the same reader again: accepted
        document, _ = forward_family(tmp_path / "fw")
        trial = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_START + MS_PER_DAY - 1)
        assert governing_forward_window(trial) == (FORWARD_START, FORWARD_END)
        monkeypatch.setattr(splits, "_FORWARD_WINDOW_READER", None)  # a process that never imported the parser
        assert governing_forward_window(trial) is None
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(trial.start_ms, trial.end_ms, trial=trial)
        assert str(caught.value) == e72("window", trial.start_ms, trial.end_ms)


class TestTheAdmission:
    def test_the_one_admission(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "fw")
        trial = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_START + 2 * MS_PER_DAY - 1)
        assert governing_forward_window(trial) == (FORWARD_START, FORWARD_END)
        require_before_forward(trial.start_ms, trial.end_ms, trial=trial)  # the window
        require_before_forward(FORWARD_START - MS_PER_DAY, trial.end_ms, trial=trial)  # with a day of warm-up
        require_before_forward(BOUNDARY + 1, trial.end_ms, trial=trial)  # a warm-up from the first forward millisecond
        whole = ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_END)  # the declared window itself
        require_before_forward(BOUNDARY + 1, FORWARD_END, trial=whole)

    def test_every_document_that_declares_no_governing_window_keeps_e72s_words(self, tmp_path: Path) -> None:
        forward, _ = forward_family(tmp_path / "fw")
        plain, _ = undecided_family(tmp_path / "plain")
        cases: list[tuple[str, Path]] = [
            ("HY", hypothesis_document_for("HY")),  # no document
            ("H7", hypothesis_document_for("H7")),  # opened 2026-11-25; a draft since E-78, governing nothing
            ("H7-dev", hypothesis_document_for("H7-dev")),
            ("H1", hypothesis_document_for("H1")),  # decided
            ("H3", hypothesis_document_for("H3")),
            ("H4", hypothesis_document_for("H4")),
            ("H2", hypothesis_document_for("H2")),  # withdrawn
            ("H5", hypothesis_document_for("H5")),  # closed
            (UNDECIDED_ID, plain),  # frozen, undecided, parsed, and declaring no forward window
            (UNDECIDED_ID, draft_family(tmp_path / "draft")),  # declaring one, a draft
            ("HZ", forward),  # declaring one for another family
            ("H3", forward),  # declaring one, under a decided id
        ]
        start, end = FORWARD_START, FORWARD_START + MS_PER_DAY - 1
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(start, end, trial_id="none")  # no trial named: the fetchers, the direct readers
        assert str(caught.value) == e72("window", start, end, "none")
        for hypothesis_id, document in cases:
            trial = ForwardTrial(hypothesis_id, document, start, end)
            assert governing_forward_window(trial) is None, (hypothesis_id, document)
            with pytest.raises(ForwardDataError) as caught:
                require_before_forward(start, end, trial_id="t", trial=trial)
            assert str(caught.value) == e72("window", start, end, "t"), (hypothesis_id, document)

    def test_a_declared_window_refuses_what_it_does_not_admit_with_its_own_words(self, tmp_path: Path) -> None:
        document, _ = forward_family(tmp_path / "fw")
        end = FORWARD_START + 2 * MS_PER_DAY - 1
        declared = f"the forward window that {document} declares for family HX (2027-02-01T00:00:00.000Z → "
        cases = [
            (
                ForwardTrial("HX-dev", document, FORWARD_START, end),
                (FORWARD_START, end),
                "the trial's id 'HX-dev' is not",
            ),
            (
                ForwardTrial(UNDECIDED_ID, document, FORWARD_START - MS_PER_DAY, end),
                (FORWARD_START - MS_PER_DAY, end),
                "the trial's window 2027-01-31T00:00:00.000Z → 2027-02-02T23:59:59.999Z does not lie inside the "
                "forward window",
            ),
            (
                ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_END + 1),
                (FORWARD_START, FORWARD_END + 1),
                "does not lie inside the forward window",
            ),
            (
                ForwardTrial(UNDECIDED_ID, document, FORWARD_START, end),
                (BOUNDARY, end),
                "it does not begin after the test split's end, and a forward trial reads nothing up to it, warm-up "
                "included",
            ),
            (
                ForwardTrial(UNDECIDED_ID, document, FORWARD_START, end),
                (FORWARD_START, end + 1),
                "it ends after the trial's window, which ends 2027-02-02T23:59:59.999Z",
            ),
        ]
        for trial, (start_ms, end_ms), reason in cases:
            with pytest.raises(ForwardDataError) as caught:
                require_before_forward(start_ms, end_ms, trial_id="t", trial=trial)
            message = str(caught.value)
            assert message.startswith(
                f"trial 't' is refused: the window {format_utc(start_ms)} → {format_utc(end_ms)} ends after the test "
                f"split's end (2026-10-15T23:59:59.999Z, config/splits.json), and {declared}"
            ), message
            assert reason in message and message.endswith(E75_TAIL) and NO_FORWARD_DATA not in message, message
        with pytest.raises(ForwardDataError) as caught:
            require_before_forward(
                FORWARD_START, end + 1, trial=ForwardTrial(UNDECIDED_ID, document, FORWARD_START, end)
            )
        assert str(caught.value) == (
            "the window 2027-02-01T00:00:00.000Z → 2027-02-03T00:00:00.000Z ends after the test split's end "
            f"(2026-10-15T23:59:59.999Z, config/splits.json), and the forward window that {document} declares for "
            "family HX (2027-02-01T00:00:00.000Z → 2030-01-31T23:59:59.999Z) does not admit it: it ends after the "
            f"trial's window, which ends 2027-02-02T23:59:59.999Z {E75_TAIL}"
        )

    def test_a_span_up_to_the_boundary_asks_nothing(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        def asked(_trial: ForwardTrial) -> None:
            raise AssertionError("a span that ends at the boundary asked for a forward window")

        monkeypatch.setattr(splits, "governing_forward_window", asked)
        trial = ForwardTrial("HY", tmp_path / "none.md", BOUNDARY - MS_PER_DAY, BOUNDARY)
        require_before_forward(BOUNDARY - MS_PER_DAY, BOUNDARY, trial=trial)


class TestTheSingleSymbolHarness:
    def test_an_admitted_forward_run_is_registered_and_counted(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        bars = forward_bars()
        spec = forward_spec(bars, "fwd-hx")
        assert spec.start_ms == FORWARD_START and spec.end_ms > BOUNDARY and bars[0].open_time_ms > BOUNDARY
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            bt = Backtest(
                spec,
                synthetic_market(bars),
                artifacts_dir=tmp_path / "art",
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            assert bt.reads_forward() and not bt.reads_validation()
            result = bt.run()
            assert result.status == "completed"
            row = registry.get("fwd-hx")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (89, 276)
            assert registry.count(UNDECIDED_ID) == 1
        assert read_test_split_opening() is None

    def test_the_familys_ceiling_bounds_forward_trials(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx", FORWARD_WINDOW, ("  ceiling: 150\n", "  ceiling: 1\n"))
        bars = forward_bars()
        with TrialRegistry(tmp_path / "trials.db") as registry:
            for trial_id in ("fwd-1", "fwd-2"):
                bt = Backtest(
                    forward_spec(bars, trial_id),
                    synthetic_market(bars),
                    artifacts_dir=tmp_path / "art",
                    registry=registry,
                    hypothesis_path=document,
                    preregistration_path=record,
                )
                if trial_id == "fwd-1":
                    assert bt.run().status == "completed"
                    continue
                with pytest.raises(TrialBudgetExceededError, match="HX: 1 validation-reading trials registered"):
                    bt.run()
            assert registry.get("fwd-2") is None and registry.count(UNDECIDED_ID) == 1 == registry.count_all()

    def test_every_other_run_keeps_e72s_refusal_before_registration(self, tmp_path: Path) -> None:
        plain, record = undecided_family(tmp_path / "plain")
        bars = forward_bars()
        cases: list[tuple[str, Path | None]] = [(UNDECIDED_ID, plain), ("HY", None), ("H7", None), ("H1", None)]
        with TrialRegistry(tmp_path / "trials.db") as registry:
            for hypothesis_id, document in cases:
                spec = forward_spec(bars, f"fwd-{hypothesis_id}", hypothesis_id=hypothesis_id)
                bt = Backtest(
                    spec,
                    synthetic_market(bars),
                    artifacts_dir=tmp_path / "art",
                    registry=registry,
                    hypothesis_path=document,
                    preregistration_path=record if document is not None else None,
                )
                with pytest.raises(ForwardDataError) as caught:
                    bt.run()
                assert str(caught.value) == e72("window", spec.start_ms, spec.end_ms, f"fwd-{hypothesis_id}")
            assert registry.count_all(all_splits=True) == 0
        assert not (tmp_path / "art").exists()

    def test_a_declared_window_refuses_a_run_it_does_not_admit(self, tmp_path: Path) -> None:
        earliest, record = forward_family(tmp_path / "early", EARLIEST_WINDOW)
        late, late_record = forward_family(tmp_path / "late")
        in_the_test_split = forward_bars(start_ms=BOUNDARY + 1 - MS_PER_DAY)  # a day of warm-up inside the test split
        bars = forward_bars()
        cases = [
            # the window from 2026-10-16 admitted, its warm-up from 2026-10-15 not
            (earliest, record, in_the_test_split, forward_spec(in_the_test_split, "warm"), "run's data", "warm-up"),
            # a window that starts a day before the declared start
            (late, late_record, bars, forward_spec(bars, "early", start_index=0), "window", "does not lie inside"),
            # data after the window's end
            (
                late,
                late_record,
                bars,
                dataclasses.replace(forward_spec(bars, "past"), end_ms=bars[47].close_time_ms),
                "last bar of the run's data",
                "it ends after the trial's window",
            ),
            # the -dev lane
            (late, late_record, bars, forward_spec(bars, "dev", hypothesis_id="HX-dev"), "window", "'HX-dev' is not"),
        ]
        with TrialRegistry(tmp_path / "trials.db") as registry:
            for document, rec, data, spec, what, reason in cases:
                bt = Backtest(
                    spec,
                    synthetic_market(data),
                    artifacts_dir=tmp_path / "art",
                    registry=registry,
                    hypothesis_path=document,
                    preregistration_path=rec,
                )
                with pytest.raises(ForwardDataError) as caught:
                    bt.run()
                message = str(caught.value)
                assert message.startswith(f"trial {spec.trial_id!r} is refused: the {what} "), message
                assert reason in message and message.endswith(E75_TAIL), message
            assert registry.count_all(all_splits=True) == 0


class TestTheSymbolSetHarness:
    def _set(self, start_ms: int = FORWARD_START - MS_PER_DAY) -> MarketDataSet:
        datas = [market_of(forward_bars(start_ms=start_ms, symbol=s)) for s in ("AAAUSDT", "BBBUSDT")]
        warm = start_ms + 24 * 3_600_000
        return MarketDataSet.from_market_data(
            datas, start_ms=warm, end_ms=datas[0].bars[-1].close_time_ms, warmup_bars=24
        )

    def test_an_admitted_forward_run_is_registered_and_counted(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        ds = self._set()
        spec = dataclasses.replace(
            set_spec(ds, registry_of(tmp_path, ds), trial_id="set-fwd", hypothesis_id=UNDECIDED_ID), split=""
        )
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            bt = PortfolioBacktest(
                spec,
                ds,
                artifacts_dir=tmp_path / "art",
                registry=registry,
                hypothesis_path=document,
                preregistration_path=record,
            )
            assert bt.reads_forward() and bt.run().status == "completed"
            row = registry.get("set-fwd")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (89, 276)

    def test_every_other_run_is_refused_before_registration(self, tmp_path: Path) -> None:
        plain, plain_record = undecided_family(tmp_path / "plain")
        earliest, record = forward_family(tmp_path / "early", EARLIEST_WINDOW)
        ds = self._set()
        spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="set-plain", hypothesis_id=UNDECIDED_ID)
        warm = self._set(BOUNDARY + 1 - MS_PER_DAY)
        warm_spec = set_spec(warm, registry_of(tmp_path, warm), trial_id="set-warm", hypothesis_id=UNDECIDED_ID)
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = PortfolioBacktest(
                spec,
                ds,
                artifacts_dir=tmp_path,
                registry=registry,
                hypothesis_path=plain,
                preregistration_path=plain_record,
            )
            with pytest.raises(ForwardDataError) as caught:
                bt.run()
            assert str(caught.value) == e72("window", spec.start_ms, spec.end_ms, "set-plain")
            bt = PortfolioBacktest(
                warm_spec,
                warm,
                artifacts_dir=tmp_path,
                registry=registry,
                hypothesis_path=earliest,
                preregistration_path=record,
            )
            with pytest.raises(
                ForwardDataError, match=r"^trial 'set-warm' is refused: the run's data 2026-10-15T00"
            ) as c:
                bt.run()
            assert "warm-up included" in str(c.value) and str(c.value).endswith(E75_TAIL)
            assert registry.count_all(all_splits=True) == 0


class TestRunsFromAStore:
    def test_run_from_store_reads_and_counts_an_admitted_trial(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        bars = forward_bars()
        store = store_of(tmp_path, {"BTCUSDT": bars})
        spec = forward_spec(bars, "store-fwd")
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            _bt, result = run_from_store(
                store,
                spec,
                artifacts_dir=tmp_path / "art",
                hypothesis_path=document,
                preregistration_path=record,
                registry=registry,
            )
            assert result.status == "completed"
            row = registry.get("store-fwd")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert row.data_manifest_hash and registry.count_all() == 89
        assert declared_forward_trial() is None, "the declaration ends with the run's loading"

    def test_run_set_from_store_reads_and_counts_an_admitted_trial(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        bars = {s: forward_bars(symbol=s) for s in ("AAAUSDT", "BBBUSDT")}
        store = store_of(tmp_path, bars)
        base = forward_spec(bars["AAAUSDT"], "base")
        spec = PortfolioRunSpec(
            strategy_config=base.strategy_config,
            risk_limits=base.risk_limits,
            sim_config=base.sim_config,
            symbols=("AAAUSDT", "BBBUSDT"),
            interval="1h",
            start_ms=FORWARD_START,
            end_ms=bars["AAAUSDT"][-1].close_time_ms,
            split="",
            warmup_bars=24,
            purpose="test",
            hypothesis_id=UNDECIDED_ID,
            trial_id="set-store-fwd",
        )
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            _bt, result = run_set_from_store(
                store,
                spec,
                artifacts_dir=tmp_path / "art",
                hypothesis_path=document,
                preregistration_path=record,
                registry=registry,
            )
            assert result.status == "completed"
            row = registry.get("set-store-fwd")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert registry.count_all() == 89

    def test_outside_a_run_the_store_keeps_e72s_refusal(self, tmp_path: Path) -> None:
        document, record = forward_family(tmp_path / "hx")
        plain, _ = undecided_family(tmp_path / "plain")
        bars = forward_bars()
        store = store_of(tmp_path, {"BTCUSDT": bars})
        start, end = bars[0].open_time_ms, bars[-1].close_time_ms
        unlocked = SilverStore(
            store.data_dir,
            registry=store.registry,
            unlock_test=True,
            hypothesis_path=document,
            preregistration_path=record,
        )
        for s in (store, unlocked):  # the store's settings never admit a forward read
            with pytest.raises(ForwardDataError) as caught:
                s.klines("BTCUSDT", "1h", start, end)
            assert str(caught.value) == e72("window", start, end)
        with pytest.raises(ForwardDataError) as caught:
            load_market_data(store, "BTCUSDT", "1h", FORWARD_START, end, 24)
        assert str(caught.value) == e72("window", start, end)
        with pytest.raises(ForwardDataError) as caught:
            data_manifest_hash(store, "BTCUSDT", "1h", start, end)
        assert str(caught.value) == e72("data manifest window", start, end)
        with declare_forward_trial(ForwardTrial(UNDECIDED_ID, plain, FORWARD_START, end)):
            with pytest.raises(ForwardDataError) as caught:  # declared for a trial whose document declares none
                store.klines("BTCUSDT", "1h", start, end)
            assert str(caught.value) == e72("window", start, end)
        with declare_forward_trial(ForwardTrial(UNDECIDED_ID, document, FORWARD_START, end)):
            assert store.klines("BTCUSDT", "1h", start, end).height == len(bars)
            assert len(data_manifest_hash(store, "BTCUSDT", "1h", start, end)) == 64
            assert load_market_data(store, "BTCUSDT", "1h", FORWARD_START, end, 24).bars[0].open_time_ms == start
        assert declared_forward_trial() is None


class TestTheCommandLine:
    def _args(self, tmp_path: Path, *extra: str) -> list[str]:
        return [
            "--strategy",
            "buy_hold",
            "--variant",
            "default",
            "--data-dir",
            str(tmp_path / "data"),
            "--artifacts-dir",
            str(tmp_path / "artifacts"),
            "--registry",
            str(tmp_path / "trials.db"),
            "--symbol-registry",
            str(tmp_path / "symbols.csv"),
            "--start",
            "2027-02-01",
            "--end",
            "2027-02-02T23:59:59.999Z",
            "--quiet",
            *extra,
        ]

    def test_an_admitted_window_runs_and_is_counted(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        family = f"hypothesis_family: {UNDECIDED_ID}\n"
        govern_undecided_family(
            monkeypatch, tmp_path / "hx", DEFAULT_HYPOTHESIS_PATH, (family, family + FORWARD_WINDOW)
        )
        store_of(tmp_path, {"BTCUSDT": forward_bars()})
        args = self._args(tmp_path, "--hypothesis-id", UNDECIDED_ID, "--warmup-bars", "24", "--trial-id", "cli-fwd")
        assert cli.main(args) == 0
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("cli-fwd")
            assert row is not None and row.split == "forward" and row.reads_validation is True
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (89, 276)

    def test_every_other_window_exits_3_with_one_line_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        family = f"hypothesis_family: {UNDECIDED_ID}\n"
        document, _ = govern_undecided_family(
            monkeypatch, tmp_path / "hx", DEFAULT_HYPOTHESIS_PATH, (family, family + FORWARD_WINDOW)
        )
        write_registry(tmp_path / "symbols.csv", {"BTCUSDT": (FORWARD_START - MS_PER_DAY, None)})
        start, end = FORWARD_START, parse_utc("2027-02-02T23:59:59.999Z")
        for hypothesis_id in ("HY", "H7", "H1"):  # no document, a draft (H7, E-78) or a decided one: E-72's line
            assert cli.main(self._args(tmp_path, "--hypothesis-id", hypothesis_id, "--warmup-bars", "24")) == 3
            assert capsys.readouterr().err == f"refused: {e72('window', start, end)}\n", hypothesis_id
        # the declared window: the default warm-up of 8,760 bars reaches back into the test split, and the -dev lane
        assert cli.main(self._args(tmp_path, "--hypothesis-id", UNDECIDED_ID)) == 3
        err = capsys.readouterr().err
        assert err.startswith(
            "refused: the window with its warm-up 2026-02-01T00:00:00.000Z → 2027-02-02T23:59:59.999Z ends after the "
            f"test split's end (2026-10-15T23:59:59.999Z, config/splits.json), and the forward window that {document} "
            "declares for family HX"
        ), err
        assert "warm-up included" in err and err.endswith(E75_TAIL + "\n") and err.count("\n") == 1, err
        assert cli.main(self._args(tmp_path, "--hypothesis-id", "HX-dev", "--warmup-bars", "24")) == 3
        err = capsys.readouterr().err
        assert "the trial's id 'HX-dev' is not the family's own id 'HX'" in err and err.count("\n") == 1, err
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()
        assert not (tmp_path / "data").exists()


class TestWhatStaysRefused:
    def test_the_fetchers_and_the_direct_readers_name_no_trial(self, tmp_path: Path) -> None:
        """Inside a run's declaration for an admitted trial, the backfill, ``download`` and every direct reader of
        E-73 and E-74 refuse a forward span with E-72's words: they name no trial, so nothing declared reaches them."""
        document, _ = forward_family(tmp_path / "hx")
        data = tmp_path / "data"
        garbage = layer_dir(data, "silver", "BTCUSDT", Dataset.FUNDING_RATE, None) / "2027-02" / "data.parquet"
        garbage.parent.mkdir(parents=True)
        garbage.write_bytes(b"not parquet")
        february = month_bounds_ms("2027-02")
        calls: list[str] = []

        def fetch(url: str) -> bytes | None:
            calls.append(url)
            return None

        with declare_forward_trial(ForwardTrial(UNDECIDED_ID, document, FORWARD_START, FORWARD_END)):
            with pytest.raises(ForwardDataError) as caught:
                backfill.refuse_forward_months(["2027-02"])
            assert str(caught.value) == e72("backfill month 2027-02", *february)
            file = daily_file("BTCUSDT", Dataset.KLINES, "1h", "2027-02-01")
            with Manifest(tmp_path / "manifest.db") as manifest:
                with pytest.raises(ForwardDataError) as caught:
                    download(file, tmp_path / "raw", manifest, fetch)
                assert str(caught.value) == e72(f"Vision file {file.filename}", *file.bounds_ms)
            with pytest.raises(ForwardDataError) as caught:
                symbol_measures(data, ["BTCUSDT"], ScreenParams(start_month="2020-02", end_month="2027-02"))
            assert str(caught.value).endswith(NO_FORWARD_DATA)
            with pytest.raises(ForwardDataError) as caught:
                daily_silver_paths(data, "BTCUSDT", end_month="2027-02")
            assert str(caught.value) == e72("universe screen month 2027-02", *february)
            with pytest.raises(ForwardDataError) as caught:
                load_daily_quote_volume([], symbol="BTCUSDT", end_ms=FORWARD_START)
            assert str(caught.value).endswith(NO_FORWARD_DATA)
            with pytest.raises(ForwardDataError) as caught:
                intervals.funding_month_paths(data, "BTCUSDT")
            assert str(caught.value) == e72("silver month 2027-02 of BTCUSDT fundingRate", *february)
            report = {
                "dataset": "klines",
                "interval": "1h",
                "months_requested": ["2027-02"],
                "months": [],
                "months_missing": [],
            }
            with pytest.raises(ForwardDataError) as caught:
                aggregate.refuse_forward_months("BTCUSDT", report, data)
            assert str(caught.value) == e72("report month 2027-02 of BTCUSDT klines 1h", *february)
            dirs = ["--data-dir", str(tmp_path / "bf"), "--state-dir", str(tmp_path / "st")]
            assert (
                backfill.main(["--start", "2027-02", "--end", "2027-02", *dirs, "--offline-dir", str(tmp_path / "m")])
                == 3
            )
        assert calls == [] and not (tmp_path / "bf").exists() and not (tmp_path / "st").exists()

    def test_only_the_code_that_reads_for_a_trial_names_one(self) -> None:
        named: dict[str, set[str]] = {}
        for top in ("cts", "scripts"):
            for path in sorted((ROOT / top).rglob("*.py")):
                code = "\n".join(
                    line.split("#", 1)[0]
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if not line.lstrip().startswith("def ")  # the definitions in splits.py name nothing
                )
                found = {
                    name
                    for name, pattern in (
                        ("declares", r"\bdeclare_forward_trial\("),
                        ("reads the declaration", r"\bdeclared_forward_trial\(\)"),
                        # a require_before_forward call that names a trial (one level of nested calls allowed)
                        ("names a trial", r"\brequire_before_forward\((?:[^()]|\([^()]*\))*\btrial="),
                    )
                    if re.search(pattern, code)
                }
                if found:
                    named[path.relative_to(ROOT).as_posix()] = found
        assert named == {
            "cts/backtest/harness.py": {"declares", "reads the declaration", "names a trial"},
            "cts/backtest/portfolio.py": {"declares", "names a trial"},
            "cts/backtest/__main__.py": {"names a trial"},
            "cts/data/loader.py": {"reads the declaration", "names a trial"},
        }
        for reader in (
            "scripts/backfill.py",
            "cts/data/binance_vision.py",
            "cts/data/universe_screen.py",
            "scripts/build_universe_screen.py",
            "scripts/funding_intervals.py",
            "scripts/aggregate_quality_report.py",
        ):
            text = (ROOT / reader).read_text(encoding="utf-8")
            assert "require_before_forward" in text and "trial=" not in text and "ForwardTrial" not in text, reader

    def test_the_test_split_lock_does_not_change(self, tmp_path: Path) -> None:
        """Item 3 is forward only: a run whose window touches the test split meets the lock as before, inside a run's
        declaration and under a document that declares a forward window.

        Moved at E-77: this pinned that the lock's code asked nothing of a forward window ("forward" not in
        check_test_unlock's body). E-77 adds the refusal item 3 asks for: a document that declares one unlocks
        nothing, asked once, last (after the Stage 5 hash rule) and before the marker is written, so every earlier
        refusal reads as it did. It now pins that place, and still that the lock's first refusal meets such a run
        (the name stays, as E-75 gave it: what does not change is every refusal the lock made before).
        """
        document, record = forward_family(tmp_path / "hx", EARLIEST_WINDOW)
        store = SilverStore(tmp_path / "empty", hypothesis_path=document, preregistration_path=record)
        test_start = Splits.load().test.start_ms
        with declare_forward_trial(ForwardTrial(UNDECIDED_ID, document, BOUNDARY + 1, FORWARD_END)):
            with pytest.raises(LockedTestSplitError, match="the test split is locked") as caught:
                store.require_unlocked(test_start, FORWARD_START)
        assert not isinstance(caught.value, ForwardDataError)
        lock = (ROOT / "cts" / "backtest" / "splits.py").read_text(encoding="utf-8")
        body = lock.split("def check_test_unlock(")[1].split("\n__all__")[0].split("\ndef ")[0]
        code = body.split('"""')[2]  # after the docstring
        assert code.count("forward_only_refusal(") == 1
        asked = code.index("forward_only_refusal(hp)")
        assert code.index("recorded_hypothesis_sha256(record_path)") < asked < code.index("record_test_split_opening(")
        assert asked < code.index("deferred.unlocked = True")

    def test_a_document_that_declares_a_forward_window_could_still_unlock_the_test_split(self, tmp_path: Path) -> None:
        """Pinned as open (E-75 leaves the lock as it is): the lock asks what it asked before, so a frozen, undecided
        document admits the single opening whether or not it declares a forward window. Item 3 ("forward data only")
        binds H7 by its document and the record, not yet by the code; whoever adds that refusal moves this pin.

        Moved at E-77: this pinned as open that such a document could still unlock the test split. E-77 adds the
        refusal, on the owner's item 3 of 2026-11-25 ("forward data only (recommended)"): a document that declares a
        forward window unlocks nothing, with or without an id, at both stages, and writes nothing
        (``tests/test_forward_only_lock.py``). It now pins that refusal (the name stays: the E-75 hand-over cites it).
        """
        document, record = forward_family(tmp_path / "hx")
        for hypothesis_id in (UNDECIDED_ID, None):
            with pytest.raises(LockedTestSplitError) as caught:
                check_test_unlock(True, document, record_path=record, write_marker=False, hypothesis_id=hypothesis_id)
            message = str(caught.value)
            assert message.startswith(
                f"the test split cannot be unlocked for family HX with {document}: it declares a forward window "
                "(2027-02-01T00:00:00.000Z → 2030-01-31T23:59:59.999Z)"
            ), message
            assert "(E-77; the owner's item 3 of 2026-11-25" in message and not isinstance(
                caught.value, ForwardDataError
            )
        assert read_test_split_opening() is None


class TestTheInertStateToday:
    def test_no_document_in_the_repository_declares_a_forward_window(self) -> None:
        """Moved at E-78: this pinned that no document declared a forward window and that no H7 file existed. E-78
        writes ``docs/HYPOTHESIS_H7.md`` as a draft that declares H7's window, so it now pins that this draft is the one
        document that declares one, and that nothing else is named for H7; a draft's declaration admits nothing, which
        ``test_so_today_no_id_is_admitted`` keeps pinning, now with that draft in place. The name stays."""
        declaring = [
            path.relative_to(ROOT).as_posix()
            for top in ("docs", "config")
            for path in sorted((ROOT / top).rglob("*"))
            if path.is_file()
            and path.suffix in (".md", ".json", ".yaml", ".yml")
            and re.search(r"^\s*forward_window\s*:", path.read_text(encoding="utf-8"), re.MULTILINE)
        ]
        assert declaring == ["docs/HYPOTHESIS_H7.md"]
        assert document_status(ROOT / "docs" / "HYPOTHESIS_H7.md") == STATUS_DRAFT
        assert [p.name for p in (ROOT / "docs").glob("HYPOTHESIS_H7*")] == ["HYPOTHESIS_H7.md"]
        assert not list((ROOT / "config").rglob("*h7*"))

    def test_so_today_no_id_is_admitted(self) -> None:
        for family in ("H1", "H2", "H3", "H4", "H5", "H6", "H7", "HX", "HY"):
            for hypothesis_id in (family, f"{family}-dev"):
                trial = ForwardTrial(hypothesis_id, hypothesis_document_for(hypothesis_id), FORWARD_START, FORWARD_END)
                assert governing_forward_window(trial) is None, hypothesis_id
                with pytest.raises(ForwardDataError) as caught:
                    require_before_forward(BOUNDARY + 1, FORWARD_END, trial=trial)
                assert str(caught.value) == e72("window", BOUNDARY + 1, FORWARD_END), hypothesis_id

    def test_a_fresh_registry_counts_88_of_275_and_holds_no_forward_row(self, tmp_path: Path) -> None:
        with bootstrap_registry(tmp_path / "trials.db") as registry:
            assert (registry.count_all(), registry.count_all(all_splits=True)) == (88, 275)
            rows = registry.trials()
            assert all(row.split != "forward" and row.window_end_ms <= BOUNDARY for row in rows)


class TestTheMovedPins:
    """E-75 (2): no pin moved for the rule (the probe predicted none and none failed). The pins whose words said H7 was
    not opened are reworded, each with its reason: their assertions hold as they were, because H7 has no document."""

    MOVED = (
        ("tests/test_forward_data_guard.py", "ADMITTED_IDS = "),
        ("tests/test_h7_proposal.py", "def test_the_family_guard_admits_it_as_a_train_only_trial("),
        ("tests/test_h7_proposal.py", "def test_no_document_record_or_configuration_for_h7("),
    )

    def test_each_reworded_pin_carries_its_reason(self) -> None:
        for path, anchor in self.MOVED:
            text = (ROOT / path).read_text(encoding="utf-8")
            assert text.count(anchor) == 1, anchor
            head, body = text.split(anchor)
            near = head[-700:] if anchor.startswith("ADMITTED") else body.split("\n    def ")[0]
            assert "Moved at E-75: this " in near and "2026-11-25" in near, anchor
        e72_file = (ROOT / "tests" / "test_forward_data_guard.py").read_text(encoding="utf-8")
        assert "decided ones, the never-opened H7\n" not in e72_file, "the old words stand only as quoted"


CLOSURE = ROOT / "docs" / "decisions" / "program_closure.md"
PROPOSAL = ROOT / "docs" / "decisions" / "h7_proposal.md"
#: the dated blocks of E-75, and the SHA-256 of the text above each: the file as the base 42660b6 left it, one blank
#: line added, computed before the block was appended and found again after it
CLOSURE_MARKER = "**E-75 (2026-11-25).**"
CLOSURE_BEFORE_E75_SHA256 = "68c9c088a3e2e4b94a26b7863882c0a732934e85781951259933df52eea2b4d8"
PROPOSAL_MARKER = "**Items 1, 3, 4, 5 and 6 decided, and H7 opened (2026-11-25, E-75).**"
PROPOSAL_BEFORE_E75_SHA256 = "8b63cd08f518ca31ad7b78c5e679f4c1bd1dac78dea23f172f30b395f21bfacc"
ENDS = "a fresh registry counts 88 / 275."


def _flat(text: str) -> str:
    return " ".join(text.split())


class TestTheRecords:
    """E-75 (3): the dated blocks of the proposal and of the closing record, the protocol, the data notes."""

    def test_the_proposal_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = PROPOSAL.read_text(encoding="utf-8")
        assert raw.count(PROPOSAL_MARKER) == 1
        assert raw.index("**Item 2 decided and built (2026-11-21, E-72).**") < raw.index(PROPOSAL_MARKER)
        before = raw[: raw.index(PROPOSAL_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == PROPOSAL_BEFORE_E75_SHA256
        block = raw[raw.index(PROPOSAL_MARKER) :]
        assert "\n#" not in block and "\n---" not in block and block.endswith("Nothing above this block changes.\n")
        block = _flat(block)
        for phrase in (
            "All of what follows happened on 2026-11-25 (UTC, the orchestrator session's clock), in the orchestrator "
            "session, which relayed and recorded it.",
            '**«خب الان سیستم به اون بلوغ برای معامله رسیده؟»** ("so has the system now reached the maturity for '
            'trading?")',
            '**«یکاری کن که اوکی بشه»** ("do something so that it becomes OK")',
            "that no change can make a failed strategy pass, that the only honest route is this proposal, and that "
            "opening H7 needs an exception to E-72's guard, for H7's frozen document only",
            '**Item 1.** The owner answered **«H7 را باز کن»** ("open H7").',
            'The block of 2026-11-20 above, the owner\'s «نه، توقف» ("no, stop") to the same item, stays as of its '
            "date.",
            '**«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)"), so the test split stays locked',
            '**«ضد نوسان، β-خنثی (پیشنهادی)»** ("against volatility, β-neutral (recommended)")',
            '**«پنجره‌ی ۳٫۵ ساله (پیشنهادی)»** ("the 3.5-year window (recommended)"), that is E6 on the development '
            "window 2020-08-01 → 2024-01-31 with the kill levels unchanged",
            '**«معامله‌ی کوچک بعد از R24 (پیشنهادی)»** ("small trading after R24 (recommended)"), that is small live '
            "trading after R24 only if T1 passes on 24 months, at about 10,000 USD with a 10 % permanent stop.",
            "which only the owner can settle (section 5.1 item 7); this answer does not settle it.",
            "the owner wrote nothing else for it. **H7 is opened.**",
            "No `docs/HYPOTHESIS_H7.md` is drafted, no `config/preregistration_h7.json` is written, and no trial is "
            "registered under `H7` or `H7-dev`. Rule R1's count stays **88**, a fresh registry counts **88 / 275**, "
            "and the test split stays locked.",
            "The freeze must come by 2027-01-31 for the forward window to start on 2027-02-01",
            "**Section 3.2's rule binds from now**",
            "No document declares one until H7's freeze, so today it admits nothing.",
        ):
            assert phrase in block, phrase

    def test_the_closing_record_block_is_appended_and_nothing_above_it_changed(self) -> None:
        raw = CLOSURE.read_text(encoding="utf-8")
        assert raw.count(CLOSURE_MARKER) == 1 and raw.index("**E-74 (2026-11-21).**") < raw.index(CLOSURE_MARKER)
        before = raw[: raw.index(CLOSURE_MARKER)]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == CLOSURE_BEFORE_E75_SHA256
        # Moved at E-77: this pinned that the block was the record's last (raw.endswith(ENDS + "\n")). It still passed
        # once the E-77 block was appended, because every block ends with the same sentence, and was no longer true;
        # it now pins that the E-75 block ends where it ended, right above the E-77 block. The block reader read to
        # the end of the record and now stops at the E-77 block.
        after = raw.index("**E-77 (2026-11-30).**")
        assert before.endswith(ENDS + "\n\n") and raw[:after].endswith(ENDS + "\n\n"), (
            "the E-75 block ends where it ended"
        )
        block = _flat(raw[raw.index(CLOSURE_MARKER) : after])
        for phrase in (
            "The family search reopens for H7 alone, on forward data, and for the first time the program admits "
            "something an earlier guard refused: a window after the test split's end, under a frozen document that "
            "declares it.",
            '"A family that wants forward data needs its own task to add that declaration, its parser rule and its '
            'count under rule R1" (2026-11-21)',
            '**«یکاری کن که اوکی بشه»** ("do something so that it becomes OK")',
            '**«H7 را باز کن»** ("open H7")',
            "The orchestrator session started this task on those answers and assigned the number E-75; the owner "
            "wrote nothing else for it.",
            "**The search reopens under §7's rule, for H7 only.**",
            "H1 to H5 stay as recorded: H1, H3 and H4 FAIL, H2 withdrawn, H5 closed, and every guard on their ids "
            "refuses as before. No other family is opened.",
            "**The declaration and its parser rule.**",
            "**The one admission.**",
            "Every other case is refused with E-72's words, word for word and in its place.",
            "**The count.** Such a trial is registered before it runs, with the counting flag `reads_validation` set "
            "and the split `forward`",
            "**What stays refused.**",
            "The test-split lock does not change: item 3 is forward only, with no unlock.",
            "**The first admission.** Every guard change before this one only refused more "
            '("refuse more, never less").',
            "and it admits only under a frozen document that declares a forward window. None exists until H7's "
            "freeze, so today it admits nothing",
            "It logged 78 calls past the boundary in 33 tests of five files",
            "the suite gave 2052 passed, 5 skipped, 6 xfailed, exit 0",
            "**Moved pins.** None for the rule.",
            "**What it leaves open.** The test-split lock does not know item 3",
            "**Nothing above this block changes.** No record, evidence file, row, threshold, kill level, ceiling or "
            "count moved, the test split stays locked, and a fresh registry counts 88 / 275.",
        ):
            assert phrase in block, phrase
        for path, _anchor in TestTheMovedPins.MOVED:
            assert path in block, path
        assert "`tests/test_universe_screen_test_split_lock.py`" in block and "`df5e264`" in block

    def test_the_protocol_and_the_data_notes_say_it(self) -> None:
        protocol = _flat((ROOT / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8"))
        section = protocol.split("## 5. Trials and the registry")[1].split("## 6. ")[0]
        assert section.index("**The universe screen asks the test-split lock (E-74, 2026-11-21).**") < section.index(
            "**One forward window (E-75, 2026-11-25).**"
        )
        for phrase in (
            "The owner opened H7 on forward data only, with the test split kept locked",
            "so rule R1 counts it as a validation read and the family's ceiling bounds it.",
            "No document declares a forward window until H7's freeze, so today nothing is admitted and a fresh "
            "registry still counts 88 / 275.",
        ):
            assert phrase in section, phrase
        notes = _flat((ROOT / "docs" / "DATA_NOTES.md").read_text(encoding="utf-8"))
        follow_ups = notes.split("## 5. Follow-ups noted, not done")[1].split("# Part II")[0]
        assert follow_ups.index("**The direct readers refuse it too (E-73, 2026-11-21).**") < follow_ups.index(
            "**The backfill stays refused after H7's opening (E-75, 2026-11-25).**"
        )
        assert "the re-run of the second item above included" in follow_ups

    def test_the_moved_record_pins_carry_their_reasons(self) -> None:
        e74 = (ROOT / "tests" / "test_universe_screen_test_split_lock.py").read_text(encoding="utf-8")
        assert "Moved at E-75: this pinned that the block was the record's last" in e74
        assert '"the E-74 block ends where it ended"' in e74
        e72 = (ROOT / "tests" / "test_forward_data_guard.py").read_text(encoding="utf-8")
        assert "Moved at E-75: this read the block to the end of the file" in e72
