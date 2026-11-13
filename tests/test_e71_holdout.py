"""E-71 Phase 4: the reading of the holdout (``cts/research/e71_holdout.py``, ``docs/E71_PROTOCOL.md`` section 12.1).

The three readings are pinned first on the two blocks they are decided from, then on built pairs whose answer is
known (an overlay that steps aside before a fall, one that leans into it), then through the launcher's layout: a
cell of two coins on the synthetic store and a book cell on the carry fixture, each paired with its base **of the
holdout manifest** and never with a Phase-1 run.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from cts.core.time import parse_utc
from cts.research import e71_acceptance as acc
from cts.research import e71_holdout as holdout
from cts.research import e71_launcher as launcher
from cts.research.e71_book_rule import BookPair, BookSide
from tests.h3_helpers import h3_fixture_set, run_h3
from tests.test_e71_overlay_run import _book_run
from tests.test_e71_phase3 import COINS, SIG, WINDOW, _run
from tests.test_e71_runner import ROOT, _entry
from tests.test_fail_closed_reads import _write_store

HOUR = 3_600_000
START = parse_utc("2023-02-01")
N = 24 * 90


def _block(difference: float, lower: float, upper: float) -> dict[str, object]:
    return {"difference_1x": difference, "lower_1x": lower, "upper_1x": upper, "difference_2x": difference}


def _risk(*, k: float, base_dd: float, overlay_dd: float, base_month: float, overlay_month: float) -> dict[str, object]:
    return {
        "k": k,
        "base_drawdown": base_dd,
        "overlay_drawdown": overlay_dd,
        "base_worst_month": {"value": base_month},
        "overlay_worst_month": {"value": overlay_month},
        "passed": overlay_dd < k * base_dd and overlay_month > k * base_month,
    }


def test_the_three_readings_are_decided_from_the_interval_and_the_risk_comparison() -> None:
    held = _risk(k=0.6, base_dd=0.50, overlay_dd=0.20, base_month=-0.20, overlay_month=-0.05)
    assert held["passed"] is True
    assert holdout.reading(_block(0.3, -0.4, 1.0), held) == holdout.CONSISTENT, "positive and the risk line holds"
    assert holdout.reading(_block(-0.3, -1.0, 0.4), held) == holdout.UNINFORMATIVE, "the sign is not exploration's"
    assert holdout.reading(_block(-0.9, -1.6, -0.1), held) == holdout.CONTRADICTED, "the interval is below zero"
    # between the base's own risk and the base scaled to the overlay's exposure: the line fails, nothing is worse
    between = _risk(k=0.6, base_dd=0.50, overlay_dd=0.40, base_month=-0.20, overlay_month=-0.15)
    assert between["passed"] is False and holdout.worse_than_the_base(between) is False
    assert holdout.reading(_block(0.3, -0.4, 1.0), between) == holdout.UNINFORMATIVE
    deeper = _risk(k=0.6, base_dd=0.50, overlay_dd=0.55, base_month=-0.20, overlay_month=-0.05)
    assert holdout.reading(_block(0.3, 0.1, 1.0), deeper) == holdout.CONTRADICTED, "a deeper drawdown than the base"
    month = _risk(k=0.6, base_dd=0.50, overlay_dd=0.20, base_month=-0.20, overlay_month=-0.25)
    assert holdout.reading(_block(0.3, 0.1, 1.0), month) == holdout.CONTRADICTED, "a worse worst month than the base"
    # an overlay that holds more than its base can pass line 4 and still be worse than the base: contradicted first
    leveraged = _risk(k=1.5, base_dd=0.50, overlay_dd=0.60, base_month=-0.20, overlay_month=-0.25)
    assert leveraged["passed"] is True
    assert holdout.reading(_block(0.3, 0.1, 1.0), leveraged) == holdout.CONTRADICTED
    with pytest.raises(holdout.HoldoutError, match="not a number"):
        holdout.reading({"upper_1x": None, "difference_1x": 0.1}, held)


# --------------------------------------------------------------------------------------
# built pairs
# --------------------------------------------------------------------------------------


def _times(n: int = N) -> np.ndarray:
    return START + (np.arange(n, dtype=np.int64) + 1) * HOUR - 1


def _base(seed: int) -> np.ndarray:
    """Ninety days of small moves with a fall of sixty hours in March."""
    out = 0.002 * np.random.default_rng(seed).standard_normal(N) + 0.0002
    out[24 * 40 : 24 * 40 + 60] = -0.008
    return out


def _pair(symbol: str, seed: int, scale_in_the_fall: float) -> acc.CoinPair:
    base = _base(seed)
    scale = np.ones(N)
    scale[24 * 40 - 12 : 24 * 40 + 72] = scale_in_the_fall
    return acc.CoinPair(
        symbol,
        _times(),
        base,
        base * scale,
        scale,
        base_exposure=1.0,
        overlay_exposure=float(scale.mean()),
        base_traded_usd=10_000.0,
        overlay_traded_usd=12_000.0,
    )


def test_an_overlay_that_steps_aside_before_a_fall_is_consistent_and_one_that_leans_in_is_contradicted() -> None:
    aside = [_pair("BTCUSDT", 1, 0.2), _pair("ETHUSDT", 2, 0.2)]
    cell = holdout.read_coin_cell(aside, aside, reps=200)
    assert cell["reading"] == holdout.CONSISTENT and cell["coins"] == ["BTCUSDT", "ETHUSDT"] and cell["bars"] == N
    size, risk = cell["size"], cell["risk"]
    assert isinstance(size, dict) and isinstance(risk, dict)
    assert size["difference_1x"] > 0.0 and size["difference_2x"] == pytest.approx(size["difference_1x"])
    assert risk["passed"] is True and risk["overlay_drawdown"] < risk["matched_drawdown"] < risk["base_drawdown"]
    assert cell["sharpe_overlay"] - cell["sharpe_base"] == pytest.approx(size["difference_1x"])  # type: ignore[operator]
    assert cell["worse_than_the_base"] is False and cell["turnover"]["ratio"] == pytest.approx(1.2)  # type: ignore[index]
    lean = [_pair("BTCUSDT", 1, 2.0), _pair("ETHUSDT", 2, 2.0)]
    cell = holdout.read_coin_cell(lean, None, reps=200)
    assert cell["reading"] == holdout.CONTRADICTED and cell["worse_than_the_base"] is True
    assert cell["size"]["difference_2x"] is None  # type: ignore[index]


def _side(trial_id: str, returns: np.ndarray, gross: float) -> BookSide:
    return BookSide(trial_id, _times(), returns, np.full(N, gross), 50_000.0, (), np.zeros((0, N)), 0.0)


def test_a_book_cell_is_read_on_the_books_own_returns() -> None:
    base = _base(3) * 0.5
    scale = np.ones(N)
    scale[24 * 40 - 12 : 24 * 40 + 72] = 0.2
    pair = BookPair(_side("base", base, 1.0), _side("braked", base * scale, float(scale.mean())))
    cell = holdout.read_book_cell(pair, pair, reps=200)
    assert cell["reading"] == holdout.CONSISTENT and cell["bars"] == N and "coins" not in cell
    assert cell["risk"]["k"] == pytest.approx(float(scale.mean()))  # type: ignore[index]
    worse = BookPair(_side("base", base, 1.0), _side("levered", base * (3.0 - 2.0 * scale), 1.2))
    assert holdout.read_book_cell(worse, None, reps=200)["reading"] == holdout.CONTRADICTED


# --------------------------------------------------------------------------------------
# through the launcher's layout
# --------------------------------------------------------------------------------------

CELL = {"kind": "coin", "overlay": "loss_brake:0.20", "strategy": "buy_hold", "variant": "default"}
BOOK_CELL = {"kind": "book", "overlay": "book_brake:0.0001", "strategy": "market_ew", "variant": "default"}
BOOK_WINDOW = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "window": "wh", "envelope": "asis"}
BOOK_BASE = "e71-ho-port-market_ew-u237-wh-asis-{}x"
BOOK_OVERLAY = "e71-ho-book_brake0.0001-market_ew-u237-wh-asis-{}x"


def _bases() -> list[launcher.Entry]:
    return [
        _entry(
            order=10 + i,
            trial_id=f"e71-ho-coin-buy_hold-{symbol}-w-sig-{costs[0]}x",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            costs=costs,
            tier="large",
            **WINDOW,
            **SIG,
        )
        for i, (symbol, costs) in enumerate((s, c) for s in COINS for c in ("1.0", "2.0"))
    ]


def _overlays() -> list[launcher.Entry]:
    return [
        _entry(
            order=100 + i,
            trial_id=f"e71-ho-loss_brake0.20-buy_hold-{symbol}-w-sig-{costs[0]}x",
            step="overlay",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            costs=costs,
            tier="large",
            hypothesis_id="E71",
            overlay={"name": "loss_brake", "params": {"delta": "0.20"}},
            role="primary",
            **WINDOW,
            **SIG,
        )
        for i, (symbol, costs) in enumerate((s, c) for s in COINS for c in ("1.0", "2.0"))
    ]


def _book_entries() -> list[launcher.Entry]:
    common = {"strategy": "market_ew", "symbols_file": "config/universe_screen.json", **BOOK_WINDOW}
    bases = [
        _entry(
            order=20 + i, trial_id=BOOK_BASE.format(c[0]), step="portfolio", costs=c, hypothesis_id="H3-dev", **common
        )
        for i, c in enumerate(("1.0", "2.0"))
    ]
    overlays = [
        _entry(
            order=300 + i,
            trial_id=BOOK_OVERLAY.format(c[0]),
            step="overlay_book",
            costs=c,
            hypothesis_id="E71",
            overlay={"name": "book_brake", "params": {"theta": "0.0001"}},
            role="primary",
            **common,
        )
        for i, c in enumerate(("1.0", "2.0"))
    ]
    return [*bases, *overlays]


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The artifacts directory of a finished holdout: a per-coin cell run through the launcher on the synthetic
    store, and a book cell (the carry fixture's equal-weight book and a brake on it) laid out as the launcher
    leaves its runs. The 2× book runs are copies of the 1× ones, which is all the pairing needs."""
    tmp = tmp_path_factory.mktemp("e71-holdout")
    _write_store(tmp, COINS)
    scratch = tmp / "scratch"
    scratch.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", [*_bases(), *_overlays()])
    assert len(summary.ran) == 8 and summary.exit_code == 0
    artifacts = scratch / "artifacts"
    ds, _ = h3_fixture_set()
    base_bt, base = run_h3(tmp / "base", ds, "market_ew", trial_id="base")
    brake_bt, brake = _book_run(tmp / "brake", "market_ew", "0.0001", "brake")
    assert base.status == "completed" and brake.status == "completed"
    made = {BOOK_BASE.format(c): base_bt.out_dir for c in ("1", "2")}
    made.update({BOOK_OVERLAY.format(c): brake_bt.out_dir for c in ("1", "2")})
    for trial_id, source in made.items():
        shutil.copytree(source, artifacts / "runs" / trial_id)
        for event in ({"event": "start"}, {"event": "end", "outcome": launcher.COMPLETED}):
            launcher.append_log(
                artifacts / launcher.LOG_NAME, {"base_trial_id": trial_id, "trial_id": trial_id, **event}
            )
    return artifacts


def test_the_base_of_a_holdout_overlay_run_is_a_run_of_the_holdout_manifest() -> None:
    assert holdout.base_id(_overlays()[1]) == "e71-ho-coin-buy_hold-BTCUSDT-w-sig-2x"
    assert holdout.base_id(_book_entries()[2]) == BOOK_BASE.format("1")


def test_a_cell_is_paired_on_the_holdout_and_given_one_reading(finished: Path, tmp_path: Path) -> None:
    entries = [*_bases(), *_overlays(), *_book_entries()]
    cells = [{**CELL, "exploration_difference": 0.4}, {**BOOK_CELL, "exploration_difference": 0.2}]
    said: list[str] = []
    summary = holdout.analyse(entries, cells, artifacts_dir=finished, out_dir=tmp_path, reps=200, say=said.append)
    assert summary["cells"] == 2 and sum(summary["readings"].values()) == 2  # type: ignore[union-attr]
    coin, book = json.loads((tmp_path / "holdout.json").read_text(encoding="utf-8"))["cells"]
    # on two days the brake never binds: the overlay is its base, the difference is nothing and nothing is confirmed
    assert coin["coins"] == list(COINS) and coin["size"]["difference_1x"] == 0.0
    assert coin["reading"] == holdout.UNINFORMATIVE and coin["exploration_difference"] == 0.4
    assert coin["risk"]["k"] == pytest.approx(1.0) and coin["worse_than_the_base"] is False
    # a brake at one basis point cuts the book at its first loss
    assert book["kind"] == "book" and book["risk"]["k"] < 1.0 and "coins" not in book
    assert book["reading"] in (holdout.CONSISTENT, holdout.CONTRADICTED, holdout.UNINFORMATIVE)
    assert book["reading"] == holdout.reading(book["size"], book["risk"])
    with (tmp_path / "holdout.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["kind"] for r in rows] == ["coin", "book"] and rows[0]["reading"] == holdout.UNINFORMATIVE
    assert float(rows[0]["difference_1x"]) == 0.0 and rows[0]["risk_line_holds"] == "False"
    assert float(rows[1]["k"]) == pytest.approx(book["risk"]["k"])
    assert len(said) == 2


def test_a_cell_with_a_missing_run_gets_no_reading(finished: Path, tmp_path: Path) -> None:
    extra = _entry(
        order=999,
        trial_id="e71-ho-loss_brake0.20-buy_hold-ETHUSDT-w-sig-9x",
        step="overlay",
        symbols_file="docs/e71/coins/ETHUSDT.txt",
        costs="2.0",
        tier="large",
        hypothesis_id="E71",
        overlay={"name": "loss_brake", "params": {"delta": "0.20"}},
        role="primary",
        **WINDOW,
        **SIG,
    )
    overlays = [e for e in _overlays() if e.trial_id != "e71-ho-loss_brake0.20-buy_hold-ETHUSDT-w-sig-2x"] + [extra]
    cells = [{**CELL, "exploration_difference": 0.4}]
    summary = holdout.analyse(
        [*_bases(), *overlays], cells, artifacts_dir=finished, out_dir=tmp_path, reps=200, say=lambda s: None
    )
    assert summary["readings"] == {holdout.INCOMPLETE: 1}
    (cell,) = json.loads((tmp_path / "holdout.json").read_text(encoding="utf-8"))["cells"]
    assert cell["missing_runs"] == ["e71-ho-loss_brake0.20-buy_hold-ETHUSDT-w-sig-9x"] and "size" not in cell
    with pytest.raises(holdout.HoldoutError, match="not in the holdout manifest"):
        holdout.analyse(_overlays(), cells, artifacts_dir=finished, out_dir=tmp_path, say=lambda s: None)
    with pytest.raises(holdout.HoldoutError, match="has no run in the manifest"):
        holdout.analyse(_bases(), cells, artifacts_dir=finished, out_dir=tmp_path, say=lambda s: None)


def test_the_cells_of_a_manifest_are_checked_when_they_are_read(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"

    def write(cells: object) -> Path:
        path.write_text(json.dumps({"cells": cells, "runs": []}), encoding="utf-8")
        return path

    good = {**CELL, "exploration_difference": 0.47}
    assert holdout.load_cells(write([good])) == [good]
    with pytest.raises(holdout.HoldoutError, match="'cells' list"):
        holdout.load_cells(write(None))
    with pytest.raises(holdout.HoldoutError, match="needs a kind"):
        holdout.load_cells(write([{**good, "kind": "pair"}]))
    with pytest.raises(holdout.HoldoutError, match="needs 'strategy'"):
        holdout.load_cells(write([{**good, "strategy": ""}]))
    with pytest.raises(holdout.HoldoutError, match="no positive difference"):
        holdout.load_cells(write([{**good, "exploration_difference": -0.1}]))


# --------------------------------------------------------------------------------------
# which cells are shortlisted (addendum 5)
# --------------------------------------------------------------------------------------


def _candidate(
    name: str,
    *,
    kind: str = "coin",
    failed: int = 1,
    sharpe: float = 0.5,
    at_1x: float = 0.3,
    at_2x: float | None = 0.3,
    years: bool = True,
    breadth: bool = True,
    verdict: str | None = None,
) -> dict[str, object]:
    lines: dict[str, dict[str, object]] = {
        "2_years": {"passed": years},
        "3_size": {"difference_1x": at_1x, "difference_2x": at_2x},
    }
    if kind == "coin":
        lines["1_breadth"] = {"passed": breadth}
    return {
        "kind": kind,
        "overlay": name,
        "strategy": "bos_choch",
        "variant": "leg_following",
        "primary": f"{name}:0.5",
        "verdict": verdict or ("pass" if failed == 0 else "fail"),
        "failed_lines": [f"{i}_x" for i in range(failed)],
        "pooled_sharpe_difference": at_1x,
        "sharpe_of_the_difference_series": sharpe,
        "lines": lines,
    }


def test_the_shortlist_is_the_eligible_candidates_with_the_fewest_failed_lines() -> None:
    candidates = [
        _candidate("four", failed=4, sharpe=0.65),
        _candidate("no_breadth", failed=1, sharpe=2.0, breadth=False),
        _candidate("three", failed=3, sharpe=0.69),
        _candidate("book_two", kind="book", failed=2, sharpe=0.1),
        _candidate("negative_at_2x", failed=1, at_2x=-0.01),
        _candidate("no_2x", failed=1, at_2x=None),
        _candidate("negative", failed=1, at_1x=-0.2),
        _candidate("no_years", failed=1, years=False),
        _candidate("one", failed=1, sharpe=0.89),
        _candidate("one_smaller", failed=1, sharpe=0.5),
        _candidate("not_run", verdict="incomplete"),
        _candidate("too_short", verdict="not evaluable"),
    ]
    assert [c["overlay"] for c in holdout.shortlist(candidates)] == ["one:0.5", "one_smaller:0.5", "book_two:0.5"]
    assert [c["overlay"] for c in holdout.shortlist(candidates, max_cells=6)] == [
        "one:0.5",
        "one_smaller:0.5",
        "book_two:0.5",
        "three:0.5",
        "four:0.5",
    ], "five are eligible, in the order of their failed lines and then of the Sharpe ratio of the difference"
    passed = _candidate("passes", failed=0, sharpe=0.1)
    first = holdout.shortlist([*candidates, passed])[0]
    assert first == {
        "kind": "coin",
        "overlay": "passes:0.5",
        "strategy": "bos_choch",
        "variant": "leg_following",
        "exploration_difference": 0.3,
        "exploration_verdict": "pass",
        "exploration_failed_lines": [],
        "exploration_sharpe_of_the_difference": 0.1,
    }
    assert holdout.shortlist([c for c in candidates if not holdout.eligible(c)]) == []
    assert holdout.MAX_CELLS == 3


def test_the_committed_holdout_manifest_is_the_rule_on_the_committed_evidence_and_nothing_else() -> None:
    spec = importlib.util.spec_from_file_location("e71_build_holdout", ROOT / "docs/e71/build_run_manifest_holdout.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert holdout.HOLDOUT_MANIFEST.read_text(encoding="utf-8") == builder.render()
    raw = json.loads(holdout.HOLDOUT_MANIFEST.read_text(encoding="utf-8"))
    # the cells are addendum 5's rule on the complete Phase-3 table: nobody chose them
    acceptance = json.loads((ROOT / "docs/e71/evidence/phase3/acceptance.json").read_text(encoding="utf-8"))
    assert acceptance["variants_in_v"] == acceptance["n_variants"] == 46
    assert all(c["verdict"] in ("pass", "fail") for c in acceptance["candidates"])
    assert raw["cells"] == holdout.shortlist(acceptance["candidates"]) == holdout.load_cells(holdout.HOLDOUT_MANIFEST)
    assert [(c["overlay"], c["strategy"], c["variant"]) for c in raw["cells"]] == [
        ("vol_scaled:0.60", "bos_choch", "bos_entry_choch_exit"),
        ("vol_scaled:0.60", "bos_choch", "leg_following"),
        ("regime_gate", "donchian_20_55", "long_short"),
    ]
    assert raw["counts"] == {"total": 276, "coin": 216, "overlay": 54, "portfolio": 6}
    # every run is on the holdout window and on nothing else: refused while the holdout is closed, admitted once
    # the shortlist is committed; and an overlay run's base is a run of this manifest, never a Phase-1 run
    entries = launcher.load_manifest(holdout.HOLDOUT_MANIFEST)
    closed, opened = launcher.WindowPolicy.load(), launcher.WindowPolicy.load(holdout_open=True)
    ids = {e.trial_id for e in entries}
    earlier = {
        run["trial_id"]
        for name in ("run_manifest.json", "run_manifest_phase3.json", "run_manifest_phase4.json")
        for run in json.loads((ROOT / "docs/e71" / name).read_text(encoding="utf-8"))["runs"]
    }
    assert len(ids) == len(entries) and not ids & earlier
    for entry in entries:
        assert entry.trial_id.startswith("e71-ho-") and entry.window == "wh"
        assert (entry.start, entry.end) == ("2023-02-01", "2024-01-31T23:59:59.999Z")
        launcher.check_entry(entry, opened)
        with pytest.raises(launcher.LauncherError, match="holdout"):
            launcher.check_entry(entry, closed)
        if entry.overlay_name:
            assert holdout.base_id(entry) in ids
    overlays = [e for e in entries if e.step == "overlay"]
    assert {(e.overlay_name, e.strategy, e.variant) for e in overlays} == {
        ("vol_scaled", "bos_choch", "bos_entry_choch_exit"),
        ("vol_scaled", "bos_choch", "leg_following"),
        ("regime_gate", "donchian_20_55", "long_short"),
    }
    assert all(e.envelope == "sig" for e in overlays) and {e.costs for e in overlays} == {"1.0", "2.0"}
    assert len({e.symbols_file for e in overlays}) == 9, "a per-coin cell is read on the nine voting coins"
    books = [e for e in entries if e.step == "portfolio"]
    assert entries[-6:] == books and {e.strategy for e in books} == set(raw["described_books"])
    assert all(e.envelope == "asis" for e in books)
    # the document that opens the holdout names every cell
    text = launcher.HOLDOUT_SHORTLIST.read_text(encoding="utf-8")
    for cell in raw["cells"]:
        assert f"`{cell['overlay']}` on `{cell['strategy']}/{cell['variant']}`" in text


def test_the_launcher_opens_the_holdout_only_with_its_flag_and_the_committed_shortlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = launcher.load_manifest(holdout.HOLDOUT_MANIFEST)[0].trial_id
    argv = ["--manifest", str(holdout.HOLDOUT_MANIFEST), "--only", first, "--dry-run"]
    argv += ["--data-dir", str(tmp_path / "data"), "--registry", str(tmp_path / "trials.db")]
    argv += ["--artifacts-dir", str(tmp_path / "artifacts"), "--min-free-gb", "0"]
    monkeypatch.setattr(launcher.signal, "signal", lambda *args: None)  # main installs a handler: not in a test
    # without the flag a holdout run is refused whatever is committed
    assert launcher.main(argv) == launcher.EXIT_REFUSED_TO_START
    assert "reads the holdout" in capsys.readouterr().err
    # with the flag and the shortlist committed the run is planned (a dry run: nothing runs, nothing is written)
    monkeypatch.setattr(launcher, "is_committed", lambda path, **kwargs: True)
    assert launcher.main([*argv, "--holdout"]) == 0
    assert first in capsys.readouterr().out and not (tmp_path / "artifacts").exists()
    # with the flag and no committed shortlist nothing is planned
    monkeypatch.setattr(launcher, "is_committed", lambda path, **kwargs: path != launcher.HOLDOUT_SHORTLIST)
    assert launcher.main([*argv, "--holdout"]) == launcher.EXIT_REFUSED_TO_START
    assert "--holdout needs docs/e71/holdout_shortlist.md committed first" in capsys.readouterr().err
