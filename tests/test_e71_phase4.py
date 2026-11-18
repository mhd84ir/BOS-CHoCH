"""E-71: the Phase-4 controls end to end on a fixture store (``cts/research/e71_phase4.py``), the replay control
(``cts/strategies/overlays.py``, the overlay runner) and the committed Phase-4 manifest.

The arithmetic of the shift calculation is tested against the engine in ``tests/test_e71_shift_null.py``. Here the
plumbing is: the launcher makes the primaries through the CLI and the lag and replay controls through the overlay
runner; the analysis finds every run by its id in the two manifests, pools the coins, and says which run is missing
when one is. The replay control itself is tested first: it holds the path it is given and nothing else.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult, PortfolioRunSpec
from cts.core.time import MS_PER_HOUR
from cts.core.types import Direction
from cts.execution.sim import SimConfig
from cts.research import e71_launcher as launcher
from cts.research import e71_overlay_run as overlay_runner
from cts.research import e71_phase4 as phase4
from cts.research import e71_shift_null as null
from cts.research.e71_launcher import LauncherError
from cts.strategies.base import StrategyError
from cts.strategies.catalog import build_strategy, load_strategy
from cts.strategies.overlays import BookLagged, Replayed, build_book_overlay, build_overlay
from cts.strategies.portfolio import CloseView
from cts.validation.registry import TrialRegistry
from tests.h3_helpers import h3_fixture_set, run_h3, write_h3_registry
from tests.harness_helpers import ScriptedStrategy
from tests.portfolio_helpers import market_of
from tests.test_e71_phase3 import SIG, _run
from tests.test_e71_runner import OPEN, POLICY, ROOT, _argv, _entry
from tests.test_e71_shift_null import ALWAYS, SCRIPT, SYMBOL, UNIT, _bars, _rates, _settlements, _walk
from tests.test_fail_closed_reads import _write_store
from tests.test_portfolio_harness import run_set
from tests.test_portfolio_strategy_runs import h3_test_limits, strategy_config

COINS = ("BTCUSDT", "ETHUSDT")
WINDOW = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "warmup_bars": 0, "window": "w2009"}
PHASE4 = ROOT / "docs" / "e71" / "run_manifest_phase4.json"


def _buy_hold() -> object:
    return build_strategy(load_strategy("buy_hold", "default"), SYMBOL)


# --------------------------------------------------------------------------------------
# the replay control
# --------------------------------------------------------------------------------------


def test_the_replay_control_takes_a_path_and_buy_hold_as_its_base() -> None:
    schedule: dict[int, tuple[Direction, float]] = {1_000: ("long", 1.0), 2_000: ("short", 0.5)}
    control = Replayed(_buy_hold(), schedule, "src.s7")  # type: ignore[arg-type]
    assert control.strategy_id == "buy_hold/default+replay:src.s7"
    with pytest.raises(StrategyError, match="the base is buy_hold"):
        Replayed(ScriptedStrategy(SYMBOL, ALWAYS), schedule)
    with pytest.raises(StrategyError, match="a side and a strength"):
        Replayed(_buy_hold(), {1_000: ("flat", 1.0)})  # type: ignore[arg-type]
    with pytest.raises(StrategyError, match="a side and a strength"):
        Replayed(_buy_hold(), {1_000: ("long", 0.0)})  # type: ignore[arg-type]
    with pytest.raises(StrategyError, match="built from a recorded path"):
        build_overlay("replay", _buy_hold(), {"source": "x", "shift": "1"})  # type: ignore[arg-type]


def _engine(tmp_path: Path, name: str, strategy: object, closes: np.ndarray, rates: np.ndarray) -> RunArtifacts:
    bars = _bars(closes, 100.0)
    ds = MarketDataSet.from_market_data(
        [market_of(bars, funding=_settlements(bars, rates))],
        start_ms=bars[0].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=0,
        listed={SYMBOL: (bars[0].open_time_ms, None)},
    )
    scale = SimConfig(initial_equity_usd=Decimal(100_000))
    bt, result = run_set(
        tmp_path / name, ds, strategies={SYMBOL: strategy}, strategy="flat", sim_config=scale, trial_id=name
    )
    assert result.status == "completed"
    return RunArtifacts.load(bt.out_dir)


@pytest.fixture(scope="module")
def scripted(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, np.ndarray, np.ndarray, null.CoinSeries]:
    tmp = tmp_path_factory.mktemp("e71-replay")
    closes, rates = _walk(240, seed=3), _rates(240)
    run = _engine(tmp, "run", ScriptedStrategy(SYMBOL, SCRIPT), closes, rates)
    market = _engine(tmp, "market", ScriptedStrategy(SYMBOL, ALWAYS), closes, rates)
    return tmp, closes, rates, null.coin_series(SYMBOL, run, market, UNIT)


def _replay(
    scripted: tuple[Path, np.ndarray, np.ndarray, null.CoinSeries], shift: int
) -> tuple[RunArtifacts, np.ndarray]:
    tmp, closes, rates, series = scripted
    schedule = null.replay_schedule(series.close_times, series.exposure, shift)
    run = _engine(tmp, f"replay-{shift}", Replayed(_buy_hold(), schedule), closes, rates)  # type: ignore[arg-type]
    return run, np.diff(np.concatenate(([run.initial_equity_usd], run.equity))) / UNIT


def test_a_replay_without_a_shift_is_the_run_it_replays(
    scripted: tuple[Path, np.ndarray, np.ndarray, null.CoinSeries],
) -> None:
    series = scripted[3]
    run, engine = _replay(scripted, 0)
    assert len(run.fills) == 8, "six targets of the script, two of them reversals"
    assert float(np.max(np.abs(engine - series.engine_returns))) < 1e-9
    assert float(np.max(np.abs(engine - null.shifted_returns(series, 240)))) < 1e-9, "a whole turn is no shift"


@pytest.mark.parametrize("shift", [140, 100])
def test_a_replayed_path_is_the_calculations_path_on_the_engine(
    scripted: tuple[Path, np.ndarray, np.ndarray, null.CoinSeries], shift: int
) -> None:
    series = scripted[3]
    _, engine = _replay(scripted, shift)
    given = null.replayed_series(series, shift)
    assert given.exposure[0] == 0.0 and given.exposure[shift + 21] == series.exposure[21] != 0.0
    assert float(np.max(np.abs(null.shifted_returns(given, 0) - engine))) < 1e-9, "the engine held the given path"
    shifted = null.shifted_returns(series, shift)
    if shift == 140:  # the path is flat at both seams: rotating the returns is moving the path, bar for bar
        assert float(np.max(np.abs(np.roll(shifted, shift) - engine))) < 1e-9
    else:  # a trade is cut at the seam: one more entry, and the two results differ by that and no more
        assert 1e-6 < abs(float(shifted.sum()) - float(engine.sum())) < 5e-3


# --------------------------------------------------------------------------------------
# the launcher and the manifest
# --------------------------------------------------------------------------------------


def _replay_entry(**changes: object) -> launcher.Entry:
    fields: dict[str, object] = {
        "trial_id": "e71-p4-replay-buy_hold-BTCUSDT-w2009-sig-1x-s10",
        "step": "replay",
        "hypothesis_id": "E71",
        "overlay": {"name": "replay", "params": {"source": "e71-p1-coin-buy_hold-BTCUSDT-w2009-sig-1x", "shift": "10"}},
        "role": "control",
        "tier": "large",
        "envelope": "sig",
        **WINDOW,
        **SIG,
    }
    fields.update(changes)
    return _entry(**fields)


def test_the_launcher_admits_a_replay_of_a_named_run_and_nothing_else() -> None:
    entry = _replay_entry()
    launcher.check_entry(entry, OPEN)
    with pytest.raises(LauncherError, match="holdout"):
        launcher.check_entry(entry, POLICY)  # the fixture's two days lie after the exploration window
    argv = _argv(entry)
    assert launcher.module_of(argv) == launcher.OVERLAY_MODULE
    assert argv[argv.index("--overlay") + 1] == "replay"
    assert "shift=10" in argv and "source=e71-p1-coin-buy_hold-BTCUSDT-w2009-sig-1x" in argv

    def params(**values: str) -> dict[str, object]:
        return {"name": "replay", "params": values}

    with pytest.raises(LauncherError, match="replay wraps buy_hold"):
        launcher.check_entry(_replay_entry(strategy="bos_choch", variant="leg_following"), OPEN)
    with pytest.raises(LauncherError, match="a whole number of bars"):
        launcher.check_entry(_replay_entry(overlay=params(source="a", shift="1.5")), OPEN)
    with pytest.raises(LauncherError, match="a whole number of bars"):
        launcher.check_entry(_replay_entry(overlay=params(source="a")), OPEN)
    with pytest.raises(LauncherError, match="takes exactly"):
        launcher.check_entry(_replay_entry(overlay=params(source="a", shift="3", bars="1")), OPEN)
    with pytest.raises(LauncherError, match="registers under E71"):
        launcher.check_entry(_replay_entry(hypothesis_id="H1"), OPEN)


def test_the_phase_4_manifest_is_the_addendums_table() -> None:
    """``docs/e71/addendum_3_phase4_controls.md``: 225 lag runs and 15 replay runs; ``addendum_4_book_controls.md``:
    8 lag runs of the two primary books. Every one under ``E71``."""
    spec = importlib.util.spec_from_file_location("e71_build_phase4", ROOT / "docs/e71/build_run_manifest_phase4.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert PHASE4.read_text(encoding="utf-8") == builder.render()
    assert phase4.PHASE4_MANIFEST == PHASE4
    entries = launcher.load_manifest(PHASE4)
    for entry in entries:
        launcher.check_entry(entry, POLICY)
        argv = _argv(entry)
        assert launcher.module_of(argv) == launcher.OVERLAY_MODULE and not set(launcher.NEVER_PASSED) & set(argv)
    assert {e.hypothesis_id for e in entries} == {"E71"} and {e.role for e in entries} == {"control"}
    lag = [e for e in entries if e.step == "lag"]
    replay = [e for e in entries if e.step == "replay"]
    book_lag = [e for e in entries if e.step == "book_lag"]
    assert len(lag) == 225 and len(replay) == 15 and len(book_lag) == 8 and len(entries) == 248
    assert {(e.window, e.envelope, e.costs) for e in [*lag, *replay]} == {("w2009", "sig", "1.0")}
    # the books come last, on the books' own window, envelope and symbol set, with the exchange's step sizes
    assert entries[-8:] == book_lag and {(e.window, e.envelope, e.costs) for e in book_lag} == {
        ("w2002", "asis", "1.0")
    }
    assert {(e.strategy, int(e.overlay_params["bars"])) for e in book_lag} == {
        (book, k) for book in phase4.BOOK_PRIMARIES for k in (1, 2, 4, 8)
    }
    assert all(e.overlay_name == "book_lagged" and e.exchange_step_sizes for e in book_lag)
    assert {(e.risk_config, e.execution_config, e.symbols_file) for e in book_lag} == {
        ("config/risk/h3.yaml", "config/execution/h3_research.yaml", "config/universe_screen.json")
    }
    phase1 = launcher.load_manifest(launcher.DEFAULT_MANIFEST)
    primaries = phase4.primaries(phase1)
    assert len(primaries) == 12 and all(len(members) == 9 for members in primaries.values())
    # every lag run delays a primary of Phase 1 on a voting coin; buy_hold has no signal and is not delayed
    lagged = {(e.strategy, e.variant) for e in lag}
    assert lagged == {(s, v) for s, v, _ in primaries} - {("buy_hold", "default")} and len(lagged) == 5
    assert {int(e.overlay_params["bars"]) for e in lag} == {1, 2, 4, 8, 24}
    voting = {phase4.symbol_of(e) for members in primaries.values() for e in members}
    assert {phase4.symbol_of(e) for e in lag} == voting and len(voting) == 9
    # every replay run names a completed-or-not Phase-1 run of its own coin, and a shift the control may use
    ids = {e.trial_id for e in phase1}
    assert {e.overlay_params["source"] for e in replay} <= ids
    assert all(phase4.symbol_of(e) in e.overlay_params["source"] for e in replay)
    shifts = sorted({int(e.overlay_params["shift"]) for e in replay})
    assert len(shifts) == 5 and null.MIN_SHIFT_BARS <= shifts[0] and shifts[-1] <= 883 * 24 - null.MIN_SHIFT_BARS
    assert {phase4.symbol_of(e) for e in replay} == {"BTCUSDT", "ATOMUSDT", "ZILUSDT"}, "the first coin of each tier"
    assert all(phase4.market_id(e) in ids for e in [*lag, *replay])
    # every book lag run has its Phase-1 book, and the books of the shift calculation have their rates run
    held = phase4.books(phase1)
    assert sorted(held) == sorted(
        (book, costs) for book in (*phase4.BOOK_PRIMARIES, phase4.BOOK_REFERENCE) for costs in ("1.0", "2.0")
    )
    assert all(held[e.strategy, "1.0"].trial_id == phase4.book_id(e.strategy, e) for e in book_lag)
    assert all(phase4.book_id(phase4.BOOK_REFERENCE, e, "sig") in ids for e in held.values())


# --------------------------------------------------------------------------------------
# the analysis on a fixture store
# --------------------------------------------------------------------------------------


def _primaries() -> list[launcher.Entry]:
    return [
        _entry(
            order=10 + i,
            trial_id=f"e71-p1-coin-buy_hold-{symbol}-w2009-sig-{costs[0]}x",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            costs=costs,
            tier="large",
            envelope="sig",
            **WINDOW,
            **SIG,
        )
        for i, (symbol, costs) in enumerate((s, c) for s in COINS for c in ("1.0", "2.0"))
    ]


def _controls() -> list[launcher.Entry]:
    lags = [
        _entry(
            order=100 + i,
            trial_id=f"e71-p4-lagged{lag}-buy_hold-{symbol}-w2009-sig-1x",
            step="lag",
            symbols_file=f"docs/e71/coins/{symbol}.txt",
            tier="large",
            envelope="sig",
            hypothesis_id="E71",
            overlay={"name": "lagged", "params": {"bars": str(lag)}},
            role="control",
            **WINDOW,
            **SIG,
        )
        for i, (symbol, lag) in enumerate((s, k) for s in COINS for k in (1, 4))
    ]
    return [*lags, _replay_entry(order=200)]


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("e71-phase4")
    _write_store(tmp, COINS)
    scratch = tmp / "scratch"
    scratch.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", [*_primaries(), *_controls()])
    assert len(summary.ran) == 9 and summary.exit_code == 0
    return scratch


def _analyse(finished: Path, out: Path, controls: Sequence[launcher.Entry], **kw: object) -> dict[str, object]:
    return phase4.analyse(
        _primaries(),
        controls,
        artifacts_dir=finished / "artifacts",
        out_dir=out,
        min_shift=5,
        reps=50,
        say=lambda line: None,
        **kw,  # type: ignore[arg-type]
    )


def test_the_controls_of_a_primary_are_read_from_its_runs(finished: Path, tmp_path: Path) -> None:
    summary = _analyse(finished, tmp_path, _controls())
    assert summary["tables"] == list(phase4.TABLES)
    document = json.loads((tmp_path / "controls.json").read_text(encoding="utf-8"))
    # random entries at the same exposure: one row per primary and cost, the two coins pooled
    nulls = document["shift_null"]
    assert [(r["strategy"], r["costs"]) for r in nulls] == [("buy_hold", "1.0"), ("buy_hold", "2.0")]
    for row in nulls:
        assert row["coins"] == list(COINS) and row["bars"] == 48 and row["shifts"] == len(range(5, 48 - 5 + 1))
        assert row["trades"] == 2 and 0.0 <= row["share_at_least"] <= 1.0
        expected = (
            "not tied" if not row["tied"] else "timing" if row["share_at_least"] <= 0.05 else "not distinguishable"
        )
        assert row["verdict"] == expected
        assert all(abs(t["difference"]) < 1e-3 for t in row["ties"].values()), "a clamped fill at most"
    # no single coin or month
    (one, _) = document["leave_one_out"]
    assert one["verdict"] == "computed" and sorted(one["without_coin"]) == list(COINS)
    assert one["without_month"] == {}, "two days are one month: there is none to leave out"
    assert one["sharpe"] != one["without_coin"]["BTCUSDT"]
    # the lagged signal: buy-and-hold entered one and four bars late is another series
    (lagged,) = document["lagged"]
    assert lagged["verdict"] == "computed" and sorted(lagged["sharpe_by_lag"]) == ["0", "1", "4"]
    assert lagged["sharpe_by_lag"]["4"] != lagged["sharpe_by_lag"]["0"]
    assert sorted(lagged["difference_to_unlagged"]) == ["1", "4"]
    assert isinstance(lagged["needs_first_bar"], bool) and set(lagged["improves_when_lagged"]) <= {1, 4}
    # the replay: buy-and-hold's path ten bars later is flat for bar 10 and for bar 0
    (replay,) = document["replay"]
    assert replay["shift"] == 10 and replay["bars"] == 48 and replay["symbol"] == "BTCUSDT"
    assert replay["schedule_tie"]["largest_bar_difference"] < 1e-3, "the engine held the path it was given"
    assert replay["verdict"] in ("within", "outside") and document["replay_validated"] == (
        replay["verdict"] == "within"
    )
    run = RunArtifacts.load(finished / "artifacts" / "runs" / "e71-p4-replay-buy_hold-BTCUSDT-w2009-sig-1x-s10")
    assert [f.fill_time_ms for f in run.fills] == [int(run.close_times[i]) + 1 for i in (0, 9, 10)]
    assert int(run.close_times[1] - run.close_times[0]) == MS_PER_HOUR


def test_a_control_with_a_missing_run_is_incomplete(finished: Path, tmp_path: Path) -> None:
    never_run = _replay_entry(
        order=300,
        trial_id="e71-p4-replay-buy_hold-ETHUSDT-w2009-sig-1x-s7",
        symbols_file="docs/e71/coins/ETHUSDT.txt",
        overlay={"name": "replay", "params": {"source": "e71-p1-coin-buy_hold-ETHUSDT-w2009-sig-1x", "shift": "7"}},
    )
    missing_lag = [e for e in _controls() if e.trial_id != "e71-p4-lagged4-buy_hold-ETHUSDT-w2009-sig-1x"]
    late = _entry(
        order=301,
        trial_id="e71-p4-lagged4-buy_hold-ETHUSDT-w2009-sig-9x",
        step="lag",
        symbols_file="docs/e71/coins/ETHUSDT.txt",
        tier="large",
        envelope="sig",
        hypothesis_id="E71",
        overlay={"name": "lagged", "params": {"bars": "4"}},
        **WINDOW,
        **SIG,
    )
    summary = _analyse(finished, tmp_path, [*missing_lag, late, never_run], tables=("lagged", "replay"))
    verdicts = summary["verdicts"]
    assert isinstance(verdicts, dict) and verdicts["lagged"] == {"incomplete": 1}
    assert verdicts["replay"]["incomplete"] == 1 and sum(verdicts["replay"].values()) == 2, "the one that ran is read"
    document = json.loads((tmp_path / "controls.json").read_text(encoding="utf-8"))
    assert document["lagged"][0]["missing_runs"] == ["e71-p4-lagged4-buy_hold-ETHUSDT-w2009-sig-9x"]
    assert document["replay"][-1]["missing_runs"] == ["e71-p4-replay-buy_hold-ETHUSDT-w2009-sig-1x-s7"]
    assert document["replay_validated"] is False and "shift_null" not in document
    with pytest.raises(phase4.Phase4Error, match="unknown table"):
        _analyse(finished, tmp_path, _controls(), tables=("lags",))
    one_coin = _primaries()[1:]  # without BTCUSDT at 1x: the replay's source and half of the lags' primary
    with pytest.raises(phase4.Phase4Error, match="neither manifest"):
        phase4.analyse(
            one_coin,
            _controls(),
            artifacts_dir=finished / "artifacts",
            out_dir=tmp_path,
            tables=("replay",),
            say=lambda s: None,
        )
    with pytest.raises(phase4.Phase4Error, match="cover different coins"):
        phase4.analyse(
            one_coin,
            _controls(),
            artifacts_dir=finished / "artifacts",
            out_dir=tmp_path,
            tables=("lagged",),
            reps=50,
            say=lambda s: None,
        )


def test_the_runner_refuses_a_replay_of_a_run_it_cannot_find(
    finished: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    entry = _replay_entry(
        trial_id="e71-p4-replay-nothing",
        overlay={"name": "replay", "params": {"source": "e71-p1-no-such-run", "shift": "10"}},
    )
    argv = launcher.build_argv(
        entry,
        data_dir=finished.parent / "data",
        registry=tmp_path / "trials.db",
        artifacts_dir=finished / "artifacts",
        trial_id=entry.trial_id,
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        assert overlay_runner.main([*argv, "--quiet"]) == 2
    assert "the source run 'e71-p1-no-such-run' cannot be replayed" in capsys.readouterr().err
    assert not (finished / "artifacts" / "runs" / "e71-p4-replay-nothing").exists(), "refused before anything ran"


# --------------------------------------------------------------------------------------
# the controls of a book (addendum 4)
# --------------------------------------------------------------------------------------

BOOK = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "window": "w2002", "envelope": "asis"}
PRIMARY_BOOK = "rank_carry_buffered"


class _Fixed:
    """A book that decides at the closes it is told to, and holds otherwise."""

    strategy_id = "fixed/default"
    hedged_book = False

    def __init__(self, decisions: dict[int, dict[str, Decimal]]) -> None:
        self._decisions = decisions
        self._last = -1

    def on_close(self, view: CloseView) -> dict[str, Decimal] | None:
        self._last = view.close_time_ms
        return self._decisions.get(view.close_time_ms)

    def decision_record(self) -> dict[str, object]:
        return {"decided": self._last}

    def state_dict(self) -> dict[str, object]:
        return {}

    def load_state(self, state: dict[str, object]) -> None:
        raise NotImplementedError


def _view(i: int, *, in_window: bool = True) -> CloseView:
    return CloseView(
        close_time_ms=i,
        in_window=in_window,
        bars={},
        structure={},
        regime={},
        positions={},
        equity_usd=Decimal(1000),
        latest_bars={},
        ended=frozenset(),
    )


def test_the_book_lag_control_hands_a_decision_on_a_fixed_number_of_closes_late() -> None:
    first, second = {"AUSDT": Decimal("0.5")}, {"AUSDT": Decimal("-0.5")}
    control = BookLagged(_Fixed({1: first, 4: second}), 2, "2")
    assert control.strategy_id == "fixed/default+book_lagged:2" and control.hedged_book is False
    answers = [control.on_close(_view(i)) for i in range(8)]
    assert answers == [None, None, None, first, None, None, second, None], "decided at 1 and 4, handed on at 3 and 6"
    assert control.decision_record() == {"decided": 4, "e71_book_lagged": {"bars": 2, "decided_close_time_ms": 4}}
    # a close before the window passes through: the harness acts on none of them, and the count starts in the window
    warm = BookLagged(_Fixed({0: first, 2: second}), 1)
    assert warm.on_close(_view(0, in_window=False)) == first
    assert [warm.on_close(_view(i)) for i in (1, 2, 3)] == [None, None, second]
    with pytest.raises(StrategyError, match="at least 1"):
        BookLagged(_Fixed({}), 0)
    with pytest.raises(StrategyError, match="not another overlay"):
        BookLagged(control, 1)
    with pytest.raises(StrategyError, match=r"parameters must be exactly \['bars'\]"):
        build_book_overlay("book_lagged", _Fixed({}), {"theta": "0.1"})  # type: ignore[arg-type]
    with pytest.raises(StrategyError, match="a whole number"):
        build_book_overlay("book_lagged", _Fixed({}), {"bars": "1.5"})  # type: ignore[arg-type]
    built = build_book_overlay("book_lagged", _Fixed({}), {"bars": "4"})  # type: ignore[arg-type]
    assert isinstance(built, BookLagged) and built.bars == 4


def _lagged_book(tmp_path: Path, name: str, bars: str, trial_id: str) -> tuple[PortfolioBacktest, PortfolioResult]:
    """A book of the carry fixture under the lag control, built as the overlay runner builds it."""
    ds, _ = h3_fixture_set()
    base = strategy_config(name)
    sim = SimConfig(initial_equity_usd=Decimal(10_000))
    params = {"bars": bars}
    spec = PortfolioRunSpec(
        strategy_config=overlay_runner.overlay_config(base, "book_lagged", params),
        risk_limits=h3_test_limits(),
        sim_config=sim,
        symbols=ds.symbols,
        interval="1h",
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        split="synthetic",
        warmup_bars=ds.warmup_bars,
        purpose="test",
        hypothesis_id="E71",
        trial_id=trial_id,
        registry=write_h3_registry(tmp_path / "registry.csv", ds),
    )
    source = overlay_runner.build_source(
        base,
        "book_lagged",
        params,
        symbols=ds.symbols,
        risk_limits=spec.risk_limits,
        sim_config=sim,
        min_notional_usd={},
    )
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, decision_source=source)
        return bt, bt.run()


def _book_entry(strategy: str, costs: str = "1.0", envelope: str = "asis", **changes: object) -> launcher.Entry:
    fields: dict[str, object] = {
        "trial_id": f"e71-p1-port-{strategy}-u237-w2002-{envelope}-{costs[0]}x",
        "step": "portfolio",
        "strategy": strategy,
        "symbols_file": "config/universe_screen.json",
        "costs": costs,
        "hypothesis_id": "H3-dev",
        **BOOK,
        "envelope": envelope,
    }
    fields.update(changes)
    return _entry(**fields)


def _book_lag_entry(bars: int, **changes: object) -> launcher.Entry:
    fields: dict[str, object] = {
        "trial_id": f"e71-p4-book_lagged{bars}-{PRIMARY_BOOK}-u237-w2002-asis-1x",
        "step": "book_lag",
        "hypothesis_id": "E71",
        "overlay": {"name": "book_lagged", "params": {"bars": str(bars)}},
        "role": "control",
    }
    fields.update(changes)
    return _book_entry(str(fields.pop("strategy", PRIMARY_BOOK)), **fields)


@pytest.fixture(scope="module")
def book_runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two books of the carry fixture and one of them acted on three closes late, laid out as the launcher leaves
    its runs. The rates run of the shift calculation is the equal-weight book itself, under the signal-level id."""
    tmp = tmp_path_factory.mktemp("e71-phase4-books")
    artifacts = tmp / "artifacts"
    ds, _ = h3_fixture_set()
    made: dict[str, Path] = {}
    for name in (PRIMARY_BOOK, "market_ew"):
        bt, result = run_h3(tmp / name, ds, name, trial_id=name)
        assert result.status == "completed" and result.fills
        made[_book_entry(name).trial_id] = bt.out_dir
    made[_book_entry("market_ew", envelope="sig").trial_id] = made[_book_entry("market_ew").trial_id]
    late_bt, late = _lagged_book(tmp / "late", PRIMARY_BOOK, "3", "late")
    assert late.status == "completed" and late.fills
    made[_book_lag_entry(3).trial_id] = late_bt.out_dir
    for trial_id, source in made.items():
        shutil.copytree(source, artifacts / "runs" / trial_id)
        for event in ({"event": "start"}, {"event": "end", "outcome": launcher.COMPLETED}):
            launcher.append_log(
                artifacts / launcher.LOG_NAME, {"base_trial_id": trial_id, "trial_id": trial_id, **event}
            )
    return artifacts


def test_the_launcher_admits_the_book_lag_control_on_a_book_only() -> None:
    entry = _book_lag_entry(3)
    launcher.check_entry(entry, OPEN)
    argv = _argv(entry)
    assert launcher.module_of(argv) == launcher.OVERLAY_MODULE and "bars=3" in argv
    with pytest.raises(LauncherError, match="book_lagged wraps a book"):
        launcher.check_entry(_book_lag_entry(3, strategy="buy_hold"), OPEN)
    with pytest.raises(LauncherError, match="takes exactly"):
        launcher.check_entry(_book_lag_entry(3, overlay={"name": "book_lagged", "params": {"theta": "0.1"}}), OPEN)
    with pytest.raises(LauncherError, match="registers under E71"):
        launcher.check_entry(_book_lag_entry(3, hypothesis_id="H3-dev"), OPEN)


def test_a_book_acted_on_late_fills_the_same_decisions_later(book_runs: Path) -> None:
    base = RunArtifacts.load(book_runs / "runs" / _book_entry(PRIMARY_BOOK).trial_id)
    late = RunArtifacts.load(book_runs / "runs" / _book_lag_entry(3).trial_id)
    first_base, first_late = min(f.fill_time_ms for f in base.fills), min(f.fill_time_ms for f in late.fills)
    assert first_late - first_base == 3 * MS_PER_HOUR, "the first decision is filled three opens later"
    assert {f.symbol for f in late.fills if f.fill_time_ms == first_late} == {
        f.symbol for f in base.fills if f.fill_time_ms == first_base
    }, "and it is the same decision: the same names"
    plans = [a for a in late.allocations if a.get("in_window")]
    assert plans and all(a["e71_book_lagged"]["bars"] == 3 for a in plans)  # type: ignore[index]
    late_by = {int(str(a["decision_time_ms"])) - int(a["e71_book_lagged"]["decided_close_time_ms"]) for a in plans}  # type: ignore[index]
    assert late_by == {3 * MS_PER_HOUR}, "every plan is sized three closes after the base decided"


def test_the_controls_of_a_book_are_read_from_its_runs(book_runs: Path, tmp_path: Path) -> None:
    phase1 = [_book_entry(PRIMARY_BOOK), _book_entry("market_ew"), _book_entry("market_ew", envelope="sig")]
    said: list[str] = []
    summary = phase4.analyse(
        phase1,
        [_book_lag_entry(3)],
        artifacts_dir=book_runs,
        out_dir=tmp_path,
        tables=phase4.BOOK_TABLES,
        min_shift_days=1,
        reps=50,
        say=said.append,
    )
    assert summary["tables"] == list(phase4.BOOK_TABLES)
    document = json.loads((tmp_path / "controls.json").read_text(encoding="utf-8"))
    nulls = {row["strategy"]: row for row in document["book_shift_null"]}
    assert sorted(nulls) == ["market_ew", PRIMARY_BOOK]
    for row in nulls.values():
        assert row["tied"] is True and row["tie"]["largest_bar_difference"] < 1e-9, "the calculation is the book"
        assert row["verdict"] in ("timing", "not distinguishable", "no shift") and row["min_shift_days"] == 1
        # the form with the book's own rates first: on the fixture the reference book holds every name, so the two
        # forms agree
        own = row["with_own_rates"]
        assert own["tied"] is True and own["verdict"] == row["verdict"]
        assert own["realised_sharpe"] == pytest.approx(row["realised_sharpe"], abs=1e-9)
    attribution = {row["strategy"]: row for row in document["book_attribution"]}
    assert all(row["verdict"] == "computed" and row["attribution_gap_usd"] < 1e-6 for row in attribution.values())
    assert len(attribution[PRIMARY_BOOK]["top_symbols"]) >= 3
    (lagged,) = document["book_lagged"]
    assert lagged["strategy"] == PRIMARY_BOOK and sorted(lagged["sharpe_by_lag"]) == ["0", "3"]
    assert lagged["sharpe_by_lag"]["3"] != lagged["sharpe_by_lag"]["0"] and lagged["needs_first_bar"] is False
    assert "shift_null" not in document, "the per-coin tables were not asked for"
    # a later call for one table keeps the tables an earlier call wrote
    phase4.analyse(
        phase1, [], artifacts_dir=book_runs, out_dir=tmp_path, tables=("book_attribution",), say=lambda s: None
    )
    again = json.loads((tmp_path / "controls.json").read_text(encoding="utf-8"))
    assert again["book_shift_null"] == document["book_shift_null"] and again["book_lagged"] == document["book_lagged"]
    # a book whose rates run, or whose lag run, is missing
    never_run = [
        _book_entry(PRIMARY_BOOK, "2.0"),
        _book_entry("market_ew", "2.0"),
        _book_entry("market_ew", "2.0", "sig"),
    ]
    missing = phase4.analyse(
        [*phase1, *never_run],
        [_book_lag_entry(3), _book_lag_entry(8)],
        artifacts_dir=book_runs,
        out_dir=tmp_path / "missing",
        tables=("book_shift_null", "book_lagged"),
        min_shift_days=1,
        reps=50,
        say=lambda s: None,
    )
    verdicts = missing["verdicts"]
    assert isinstance(verdicts, dict) and verdicts["book_shift_null"]["incomplete"] == 2, "the two books at 2x"
    assert sum(verdicts["book_shift_null"].values()) == 4 and verdicts["book_lagged"] == {"incomplete": 1}
    with pytest.raises(phase4.Phase4Error, match="neither manifest"):  # the rates run is named in no manifest
        phase4.analyse(
            phase1[:2], [], artifacts_dir=book_runs, out_dir=tmp_path, tables=("book_shift_null",), say=lambda s: None
        )
