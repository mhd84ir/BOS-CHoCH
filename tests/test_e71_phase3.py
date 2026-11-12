"""E-71: ``cts/research/e71_phase3.py`` end to end on a fixture store: the pairing of an overlay run with its base.

The rule itself is tested on built series in ``tests/test_e71_acceptance.py``. Here the plumbing is: the launcher
makes the base runs through the CLI and the overlay runs through the overlay runner, and the analysis finds each
overlay run's base by its Phase-1 trial id, builds the pairs, computes V from the complete variants and gives a
verdict (two coins and two days are "not evaluable", as the rule says) or says which run is missing.
"""

from __future__ import annotations

import csv
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.research import e71_launcher as launcher
from cts.research import e71_overlay_run as overlay_runner
from cts.research import e71_phase3 as phase3
from tests.h3_helpers import h3_fixture_set, run_h3
from tests.test_e71_overlay_run import _book_run
from tests.test_e71_runner import OPEN, ROOT, _entry
from tests.test_fail_closed_reads import _write_store

SIG = {"risk_config": "config/risk/e71_signal_level.yaml", "execution_config": "config/execution/e71_signal_level.yaml"}
WINDOW = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "warmup_bars": 0, "window": "w", "envelope": "sig"}
COINS = ("BTCUSDT", "ETHUSDT")


def _bases() -> list[launcher.Entry]:
    return [
        _entry(
            order=10 + i,
            trial_id=f"e71-p1-coin-buy_hold-{symbol}-w-sig-{costs[0]}x",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            costs=costs,
            tier="large",
            **WINDOW,
            **SIG,
        )
        for i, (symbol, costs) in enumerate((s, c) for s in COINS for c in ("1.0", "2.0"))
    ]


def _overlays() -> list[launcher.Entry]:
    cells = [
        ("0.20", "primary", "1.0"),
        ("0.20", "primary", "2.0"),
        ("0.15", "neighbour", "1.0"),
        ("0.25", "neighbour", "1.0"),
    ]
    return [
        _entry(
            order=100 + i,
            trial_id=f"e71-p3-loss_brake{value}-buy_hold-{symbol}-w-sig-{costs[0]}x",
            step="overlay",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            costs=costs,
            tier="large",
            hypothesis_id="E71",
            overlay={"name": "loss_brake", "params": {"delta": value}},
            role=role,
            **WINDOW,
            **SIG,
        )
        for i, (symbol, (value, role, costs)) in enumerate((s, c) for s in COINS for c in cells)
    ]


def _run(scratch: Path, data: Path, entries: Sequence[launcher.Entry]) -> launcher.Summary:
    def in_process(argv: Sequence[str], stdout: Path, stderr: Path) -> int:
        main = overlay_runner.main if launcher.module_of(argv) == launcher.OVERLAY_MODULE else cli.main
        return main([*argv, "--quiet"])

    return launcher.run_entries(
        entries,
        policy=OPEN,
        data_dir=data,
        registry=scratch / "trials.db",
        artifacts_dir=scratch / "artifacts",
        execute=in_process,
        git_sha="0" * 40,
        say=lambda line: None,
    )


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("e71-phase3")
    _write_store(tmp, COINS)
    scratch = tmp / "scratch"
    scratch.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", [*_bases(), *_overlays()])
    assert len(summary.ran) == 12 and summary.exit_code == 0
    return scratch


def test_an_overlay_run_is_paired_with_its_phase_1_base(finished: Path, tmp_path: Path) -> None:
    said: list[str] = []
    summary = phase3.analyse(
        _bases(), _overlays(), artifacts_dir=finished / "artifacts", out_dir=tmp_path, say=said.append
    )
    assert summary == {"candidates": 1, "verdicts": {"not evaluable": 1}, "variants_in_v": 3}
    document = json.loads((tmp_path / "acceptance.json").read_text(encoding="utf-8"))
    assert document["n_variants"] == 46 and document["variants_in_v"] == 3
    assert sorted(document["variant_sharpes"]) == [
        "loss_brake:0.15 on buy_hold/default",
        "loss_brake:0.20 on buy_hold/default",
        "loss_brake:0.25 on buy_hold/default",
    ]
    (candidate,) = document["candidates"]
    assert candidate["primary"] == "loss_brake:0.20" and candidate["neighbours"] == [
        "loss_brake:0.15",
        "loss_brake:0.25",
    ]
    assert candidate["verdict"] == "not evaluable" and candidate["evaluable"] == [], "two days are not half a year"
    assert candidate["neighbour_differences"] == {"loss_brake:0.15": 0.0, "loss_brake:0.25": 0.0}, (
        "on two days the brake never binds: the overlay is its base"
    )
    with (tmp_path / "acceptance.csv").open(encoding="utf-8", newline="") as fh:
        (row,) = list(csv.DictReader(fh))
    assert (row["overlay"], row["strategy"], row["verdict"]) == ("loss_brake", "buy_hold", "not evaluable")
    assert sum("2 coins" in line for line in said) == 4, "four cells of two coins each were paired"


def test_the_base_of_an_overlay_run_is_its_phase_1_trial_id() -> None:
    overlay = _overlays()[1]
    assert phase3.base_id(overlay) == "e71-p1-coin-buy_hold-BTCUSDT-w-sig-2x"
    for entry in launcher.load_manifest(phase3.PHASE3_MANIFEST):
        if entry.step == "overlay":
            assert phase3.base_id(entry).startswith("e71-p1-coin-") and entry.role in ("primary", "neighbour")


def test_a_candidate_with_a_missing_run_gets_no_verdict(finished: Path, tmp_path: Path) -> None:
    bases = _bases()
    extra = _entry(
        order=999,
        trial_id="e71-p3-loss_brake0.20-buy_hold-ETHUSDT-w-sig-9x",
        step="overlay",
        symbols_file="docs/e71/coins/ETHUSDT.txt",
        costs="2.0",
        hypothesis_id="E71",
        overlay={"name": "loss_brake", "params": {"delta": "0.20"}},
        role="primary",
        **WINDOW,
        **SIG,
    )
    overlays = [e for e in _overlays() if e.trial_id != "e71-p3-loss_brake0.20-buy_hold-ETHUSDT-w-sig-2x"] + [extra]
    summary = phase3.analyse(
        bases, overlays, artifacts_dir=finished / "artifacts", out_dir=tmp_path, say=lambda s: None
    )
    assert summary["verdicts"] == {"incomplete": 1}
    (candidate,) = json.loads((tmp_path / "acceptance.json").read_text(encoding="utf-8"))["candidates"]
    assert candidate["missing_runs"] == ["e71-p3-loss_brake0.20-buy_hold-ETHUSDT-w-sig-9x"]
    with pytest.raises(phase3.Phase3Error, match="neither manifest"):
        phase3.analyse(
            bases[:1], _overlays(), artifacts_dir=finished / "artifacts", out_dir=tmp_path, say=lambda s: None
        )


# --------------------------------------------------------------------------------------
# the book candidate
# --------------------------------------------------------------------------------------

BOOK = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "window": "w2002", "envelope": "asis"}
BOOK_BASE = "e71-p1-port-market_ew-u237-w2002-asis-{}x"
BOOK_OVERLAY = "e71-p3-book_brake{}-market_ew-u237-w2002-asis-{}x"
THETAS = {"0.0001": "primary", "0.5": "neighbour", "0.99": "neighbour"}


def _book_bases() -> list[launcher.Entry]:
    return [
        _entry(
            order=20 + i,
            trial_id=BOOK_BASE.format(costs[0]),
            step="portfolio",
            strategy="market_ew",
            symbols_file="config/universe_screen.json",
            costs=costs,
            hypothesis_id="H3-dev",
            **BOOK,
        )
        for i, costs in enumerate(("1.0", "2.0"))
    ]


def _book_overlays() -> list[launcher.Entry]:
    cells = [(theta, role, "1.0") for theta, role in THETAS.items()] + [("0.0001", "primary", "2.0")]
    return [
        _entry(
            order=300 + i,
            trial_id=BOOK_OVERLAY.format(theta, costs[0]),
            step="overlay_book",
            strategy="market_ew",
            symbols_file="config/universe_screen.json",
            costs=costs,
            hypothesis_id="E71",
            overlay={"name": "book_brake", "params": {"theta": theta}},
            role=role,
            **BOOK,
        )
        for i, (theta, role, costs) in enumerate(cells)
    ]


@pytest.fixture(scope="module")
def books(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The carry fixture's equal-weight book and three brakes on it, laid out as the launcher leaves its runs: one
    directory per trial id and a log that names each as completed. The 2× cells hold copies of the 1× runs, which
    is all the pairing needs."""
    tmp = tmp_path_factory.mktemp("e71-phase3-books")
    artifacts = tmp / "artifacts"
    ds, _ = h3_fixture_set()
    base_bt, base = run_h3(tmp / "base", ds, "market_ew", trial_id="base")
    assert base.status == "completed" and base.fills
    made = {BOOK_BASE.format(c): base_bt.out_dir for c in ("1", "2")}
    for theta in THETAS:
        bt, result = _book_run(tmp / f"brake-{theta}", "market_ew", theta, f"brake-{theta}")
        assert result.status == "completed"
        made[BOOK_OVERLAY.format(theta, "1")] = bt.out_dir
        if THETAS[theta] == "primary":
            made[BOOK_OVERLAY.format(theta, "2")] = bt.out_dir
    for trial_id, source in made.items():
        shutil.copytree(source, artifacts / "runs" / trial_id)
        for event in ({"event": "start"}, {"event": "end", "outcome": launcher.COMPLETED}):
            launcher.append_log(
                artifacts / launcher.LOG_NAME, {"base_trial_id": trial_id, "trial_id": trial_id, **event}
            )
    return artifacts


def test_a_book_overlay_is_paired_with_the_phase_1_run_of_its_book(books: Path, tmp_path: Path) -> None:
    overlays = _book_overlays()
    assert phase3.base_id(overlays[0]) == "e71-p1-port-market_ew-u237-w2002-asis-1x"
    assert phase3.base_id(overlays[-1]) == "e71-p1-port-market_ew-u237-w2002-asis-2x"
    for entry in launcher.load_manifest(phase3.PHASE3_MANIFEST):
        if entry.step == "overlay_book":
            assert phase3.base_id(entry).startswith("e71-p1-port-") and "-u237-" in entry.trial_id
    said: list[str] = []
    summary = phase3.analyse(_book_bases(), overlays, artifacts_dir=books, out_dir=tmp_path, reps=50, say=said.append)
    assert summary == {"candidates": 1, "verdicts": {"not evaluable": 1}, "variants_in_v": 3}
    document = json.loads((tmp_path / "acceptance.json").read_text(encoding="utf-8"))
    assert sorted(document["variant_sharpes"]) == [
        "book_brake:0.0001 on market_ew/default",
        "book_brake:0.5 on market_ew/default",
        "book_brake:0.99 on market_ew/default",
    ]
    (candidate,) = document["candidates"]
    assert candidate["kind"] == "book" and candidate["primary"] == "book_brake:0.0001"
    assert candidate["neighbours"] == ["book_brake:0.5", "book_brake:0.99"]
    assert candidate["verdict"] == "not evaluable", "a fixture of some days is no book of half a year"
    assert max(candidate["attribution_gap_usd"].values()) < 1e-6
    assert candidate["neighbour_differences"]["book_brake:0.99"] == 0.0, "a brake that never binds is its base"
    assert document["variant_sharpes"]["book_brake:0.0001 on market_ew/default"] != 0.0, "the one that binds is not"
    with (tmp_path / "acceptance.csv").open(encoding="utf-8", newline="") as fh:
        (row,) = list(csv.DictReader(fh))
    assert (row["kind"], row["overlay"], row["strategy"]) == ("book", "book_brake", "market_ew")
    assert sum("on the book market_ew" in line for line in said) == 5, "four cells paired, one candidate judged"


def test_a_book_candidate_with_a_missing_run_gets_no_verdict(books: Path, tmp_path: Path) -> None:
    never_run = _entry(
        order=400,
        trial_id=BOOK_OVERLAY.format("0.5", "9"),
        step="overlay_book",
        strategy="market_ew",
        symbols_file="config/universe_screen.json",
        hypothesis_id="E71",
        overlay={"name": "book_brake", "params": {"theta": "0.5"}},
        role="neighbour",
        **BOOK,
    )
    overlays = [e for e in _book_overlays() if e.trial_id != BOOK_OVERLAY.format("0.5", "1")] + [never_run]
    summary = phase3.analyse(_book_bases(), overlays, artifacts_dir=books, out_dir=tmp_path, say=lambda s: None)
    assert summary["verdicts"] == {"incomplete": 1}
    (candidate,) = json.loads((tmp_path / "acceptance.json").read_text(encoding="utf-8"))["candidates"]
    assert candidate["missing_runs"] == [BOOK_OVERLAY.format("0.5", "9")]
