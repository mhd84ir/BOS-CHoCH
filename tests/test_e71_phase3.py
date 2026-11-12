"""E-71: ``cts/research/e71_phase3.py`` end to end on a fixture store: the pairing of an overlay run with its base.

The rule itself is tested on built series in ``tests/test_e71_acceptance.py``. Here the plumbing is: the launcher
makes the base runs through the CLI and the overlay runs through the overlay runner, and the analysis finds each
overlay run's base by its Phase-1 trial id, builds the pairs, computes V from the complete variants and gives a
verdict (two coins and two days are "not evaluable", as the rule says) or says which run is missing.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.research import e71_launcher as launcher
from cts.research import e71_overlay_run as overlay_runner
from cts.research import e71_phase3 as phase3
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
