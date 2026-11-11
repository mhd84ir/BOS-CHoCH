"""E-71: ``cts/research/e71_evidence.py`` end to end on a fixture store (January 2024, synthetic bars).

Four per-coin runs are made by the launcher through the real CLI (two coins, the signal-level and the as-is
envelope), then evaluated twice. What is pinned: which series each run is read on, where its regime labels come
from, the pooled series, the unpaid exit cost of an open position, the cache, and that the evidence files are a
deterministic function of the artifacts.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.research import e71_evidence as evaluate
from cts.research import e71_launcher as launcher
from tests.test_e71_runner import OPEN, ROOT, _entry
from tests.test_fail_closed_reads import _write_store

SIG = {"risk_config": "config/risk/e71_signal_level.yaml", "execution_config": "config/execution/e71_signal_level.yaml"}
WINDOW = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "warmup_bars": 0, "window": "w", "tier": "large"}


def test_the_script_is_the_command_line_of_the_module() -> None:
    path = ROOT / "scripts" / "experiments" / "e71_evaluate.py"
    spec = importlib.util.spec_from_file_location("e71_script_evaluate", path)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    assert loaded.main is evaluate.main


def _entries() -> list[launcher.Entry]:
    def coin(order: int, strategy: str, symbol: str, envelope: str, **more: object) -> launcher.Entry:
        return _entry(
            order=order,
            trial_id=f"e71-t-{strategy}-{symbol}-{envelope}",
            strategy=strategy,
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            hypothesis_id="E71",
            envelope=envelope,
            **WINDOW,
            **(SIG if envelope == "sig" else {}),
            **more,
        )

    return [
        coin(1, "buy_hold", "BTCUSDT", "sig"),
        coin(2, "buy_hold", "ETHUSDT", "sig"),
        coin(3, "buy_hold", "ETHUSDT", "asis"),
        coin(4, "bos_choch", "BTCUSDT", "sig", variant="leg_following"),
    ]


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The scratch directory of four finished runs (``artifacts/`` and ``trials.db``)."""
    tmp = tmp_path_factory.mktemp("e71-evaluate")
    _write_store(tmp, ("BTCUSDT", "ETHUSDT"))
    scratch = tmp / "scratch"
    scratch.mkdir()

    def in_process(argv: Sequence[str], stdout: Path, stderr: Path) -> int:
        return cli.main([*argv, "--quiet"])

    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = launcher.run_entries(
            _entries(),
            policy=OPEN,
            data_dir=tmp / "data",
            registry=scratch / "trials.db",
            artifacts_dir=scratch / "artifacts",
            execute=in_process,
            git_sha="0" * 40,
            say=lambda line: None,
        )
    assert len(summary.ran) == 4 and summary.exit_code == 0
    return scratch


def _evaluate(scratch: Path, out: Path, **kwargs: object) -> dict[str, object]:
    return evaluate.evaluate_manifest(
        _entries(),
        artifacts_dir=scratch / "artifacts",
        registry=scratch / "trials.db",
        out_dir=out,
        reps=30,
        say=lambda line: None,
        **kwargs,  # type: ignore[arg-type]
    )


def test_the_runs_are_evaluated_once_and_the_evidence_is_deterministic(finished: Path, tmp_path: Path) -> None:
    first = _evaluate(finished, tmp_path / "a")
    assert first == {
        "entries": 4,
        "completed": 4,
        "evaluated_now": 4,
        "pooled_cells": 4,  # buy_hold and bos_choch, each as "all" and as the tier "large"
        "regime_windows": ["w"],
    }
    second = _evaluate(finished, tmp_path / "b")
    assert second["evaluated_now"] == 0, "every run is read from the cache"
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == [
        "by_regime.csv",
        "by_year.csv",
        "cross_coin.csv",
        "evaluation.jsonl",
        "launcher_log.jsonl",
        "pooled.json",
        "registry_rows.json",
        "runs.csv",
    ]
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    forced = _evaluate(finished, tmp_path / "c", force=True)
    assert forced["evaluated_now"] == 4
    assert (tmp_path / "c" / "evaluation.jsonl").read_bytes() == (tmp_path / "a" / "evaluation.jsonl").read_bytes()


def test_each_run_is_read_on_the_series_of_its_envelope(finished: Path, tmp_path: Path) -> None:
    _evaluate(finished, tmp_path)
    with (tmp_path / "runs.csv").open(encoding="utf-8", newline="") as fh:
        rows = {r["trial_id"]: r for r in csv.DictReader(fh)}
    assert list(rows) == [e.trial_id for e in _entries()]
    assert rows["e71-t-buy_hold-ETHUSDT-sig"]["series_kind"] == "unit_notional"
    assert rows["e71-t-buy_hold-ETHUSDT-asis"]["series_kind"] == "equity"
    lines = (tmp_path / "evaluation.jsonl").read_text(encoding="utf-8").splitlines()
    by_id = {json.loads(line)["entry"]["trial_id"]: json.loads(line) for line in lines}
    sig, asis = by_id["e71-t-buy_hold-ETHUSDT-sig"], by_id["e71-t-buy_hold-ETHUSDT-asis"]
    # the signal-level run: 1,000 USD of notional measured on 100,000 USD; the as-is run: the same on 2,000 USD
    assert sig["capital_base_usd"] == 1000.0 and sig["initial_equity_usd"] == 100000.0
    assert asis["capital_base_usd"] == 2000.0
    assert sig["net_return"] == pytest.approx(sig["net_pnl_usd"] / 1000.0)
    assert sig["net_pnl_usd"] == pytest.approx(asis["net_pnl_usd"], abs=1e-6), "the same rule earns the same money"
    assert asis["net_return"] == pytest.approx(sig["net_return"] / 2.0)
    for e in by_id.values():
        assert e["cost_split_usd"]["ties_to_the_cent"] is True
        assert e["entry"]["split"] == "train" and e["entry"]["reads_validation"] is False
        assert e["entry"]["hypothesis_id"] == "E71" and len(e["entry"]["data_manifest_hash"]) == 64


def test_the_regime_of_another_coin_comes_from_the_btc_run(finished: Path, tmp_path: Path) -> None:
    _evaluate(finished, tmp_path)
    lines = (tmp_path / "evaluation.jsonl").read_text(encoding="utf-8").splitlines()
    by_id = {json.loads(line)["entry"]["trial_id"]: json.loads(line) for line in lines}
    assert by_id["e71-t-buy_hold-BTCUSDT-sig"]["regime_reference"] == "own"
    assert by_id["e71-t-bos_choch-BTCUSDT-sig"]["regime_reference"] == "own"
    eth = by_id["e71-t-buy_hold-ETHUSDT-sig"]
    assert eth["regime_reference"] == "reference"
    assert sum(c["bars"] for c in eth["by_regime"]) == 48 == sum(c["bars"] for c in eth["by_year"])
    assert [c["label"] for c in eth["by_year"]] == ["2024"]
    # two days of history: the classifier of docs/HYPOTHESIS.md §4 is not warm, so every bar is UNKNOWN
    assert [c["label"] for c in eth["by_regime"]] == ["UNKNOWN"]


def test_an_open_position_reports_the_exit_it_did_not_pay(finished: Path, tmp_path: Path) -> None:
    _evaluate(finished, tmp_path)
    lines = (tmp_path / "evaluation.jsonl").read_text(encoding="utf-8").splitlines()
    held = next(json.loads(x) for x in lines if json.loads(x)["entry"]["trial_id"] == "e71-t-buy_hold-ETHUSDT-sig")
    end = held["end_of_run"]
    assert end["open_positions"] == 1 and end["open_notional_usd"] > 900.0
    assert end["exit_cost_rate"] == pytest.approx(0.0004 + 2 * 0.0002)
    assert end["unpaid_exit_cost_usd"] == pytest.approx(end["open_notional_usd"] * 0.0008)


def test_the_pooled_series_is_the_mean_of_the_coins(finished: Path, tmp_path: Path) -> None:
    _evaluate(finished, tmp_path)
    cells = json.loads((tmp_path / "pooled.json").read_text(encoding="utf-8"))
    lines = (tmp_path / "evaluation.jsonl").read_text(encoding="utf-8").splitlines()
    net = {json.loads(x)["entry"]["trial_id"]: json.loads(x)["net_return"] for x in lines}
    both = next(c for c in cells if c["strategy"] == "buy_hold" and c["selection"] == "all")
    assert both["coins"] == ["BTCUSDT", "ETHUSDT"] and both["complete"] is False, "two coins of the nine"
    mean = (net["e71-t-buy_hold-BTCUSDT-sig"] + net["e71-t-buy_hold-ETHUSDT-sig"]) / 2
    assert both["series"]["total_return"] == pytest.approx(mean)
    assert both["series"]["kind"] == "unit_notional" and both["series"]["bars"] == 48
    assert both["bootstrap"]["sharpe"]["reps"] == 30
    alone = next(c for c in cells if c["strategy"] == "bos_choch" and c["selection"] == "all")
    assert alone["coins"] == ["BTCUSDT"]
    with (tmp_path / "cross_coin.csv").open(encoding="utf-8", newline="") as fh:
        cross = list(csv.DictReader(fh))
    row = next(r for r in cross if r["strategy"] == "buy_hold" and r["envelope"] == "sig")
    assert row["coins"] == "2" and float(row["net_return_median"]) == pytest.approx(mean)


def test_the_registry_rows_of_the_runs_are_exported(finished: Path, tmp_path: Path) -> None:
    _evaluate(finished, tmp_path)
    rows = json.loads((tmp_path / "registry_rows.json").read_text(encoding="utf-8"))
    assert [r["trial_id"] for r in rows] == [e.trial_id for e in _entries()]
    assert {r["status"] for r in rows} == {"completed"} and {r["reads_validation"] for r in rows} == {0}
    assert {r["hypothesis_id"] for r in rows} == {"E71"} and {r["split"] for r in rows} == {"train"}
    log = (tmp_path / "launcher_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log) == 12, "a start, an end and a compression record per run"


def test_a_run_that_is_not_train_only_is_refused(finished: Path, tmp_path: Path) -> None:
    source = finished / "artifacts" / "runs" / "e71-t-buy_hold-BTCUSDT-sig"
    copy = tmp_path / "run"
    copy.mkdir()
    for path in source.iterdir():
        if path.is_file():
            (copy / path.name).write_bytes(path.read_bytes())
    trial = json.loads((copy / "trial.json").read_text(encoding="utf-8"))
    (copy / "trial.json").write_text(json.dumps({**trial, "split": "validation"}), encoding="utf-8")
    with pytest.raises(evaluate.EvaluateError, match="not a train-only run"):
        evaluate.evaluate_entry(_entries()[0], "x", copy, regime=None, reps=30, seed=1)
