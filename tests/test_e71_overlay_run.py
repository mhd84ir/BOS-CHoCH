"""E-71: the overlay runner (``cts/research/e71_overlay_run.py``) and the book overlay, on fixtures.

The runner does what ``python -m cts.backtest`` does for a symbol set and differs only in the decision source it
hands the harness. Pinned here: a per-coin overlay run on a fixture store beside its base run through the CLI (an
overlay that does not bind writes the base's fills; the gate, closed on two days of history, writes none); the trial
it registers (id ``E71``, the base's name, the overlay in ``params``, another configuration hash, train only); what
it refuses; the rule of the book overlay on a hand-built equity path; and the book overlay inside the harness on
the carry fixture (never binding: the base's fills; binding: half the weights from that decision on).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult, PortfolioRunSpec, PortfolioStrategySource
from cts.backtest.result import read_jsonl
from cts.execution.sim import SimConfig
from cts.research import e71_overlay_run as runner
from cts.strategies.base import StrategyError
from cts.strategies.catalog import build_portfolio_strategy, load_strategy
from cts.strategies.overlays import BOOK_BRAKE_FACTOR, BookBrake, build_book_overlay
from cts.strategies.portfolio import CloseView
from cts.validation.registry import TrialRegistry
from tests.h3_helpers import h3_fixture_set, run_h3, write_h3_registry
from tests.test_e71_runner import ROOT
from tests.test_fail_closed_reads import _write_store
from tests.test_portfolio_strategy_runs import h3_test_limits, strategy_config

SIG = [
    "--risk-config",
    "config/risk/e71_signal_level.yaml",
    "--execution-config",
    "config/execution/e71_signal_level.yaml",
]


def _common(tmp_path: Path, trial_id: str, family_id: str, *, end: str = "2024-01-02T23:59:59.999Z") -> list[str]:
    return [
        "--strategy",
        "buy_hold",
        "--symbols-file",
        "docs/e71/coins/BTCUSDT.txt",
        "--start",
        "2024-01-01",
        "--end",
        end,
        "--warmup-bars",
        "0",
        *SIG,
        "--hypothesis-id",
        family_id,
        "--trial-id",
        trial_id,
        "--data-dir",
        str(tmp_path / "data"),
        "--registry",
        str(tmp_path / "trials.db"),
        "--artifacts-dir",
        str(tmp_path / "artifacts"),
        "--quiet",
    ]


def _overlay_run(tmp_path: Path, trial_id: str, name: str, *params: str, family_id: str = "E71", **kw: str) -> int:
    extra = [arg for p in params for arg in ("--overlay-param", p)]
    return runner.main([*_common(tmp_path, trial_id, family_id, **kw), "--overlay", name, *extra])


def _run_dir(tmp_path: Path, trial_id: str) -> Path:
    return tmp_path / "artifacts" / "runs" / trial_id


def _fills(tmp_path: Path, trial_id: str) -> list[tuple[object, ...]]:
    rows = read_jsonl(_run_dir(tmp_path, trial_id) / "fills.jsonl")
    return [(f["fill_time_ms"], f["symbol"], f["side"], f["price"], f["quantity"]) for f in rows]


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("CTS_DATA_DIR", raising=False)
    _write_store(tmp_path, ("BTCUSDT",))
    return tmp_path


# --------------------------------------------------------------------------------------
# a per-coin overlay beside its base
# --------------------------------------------------------------------------------------


def test_an_overlay_that_does_not_bind_writes_the_fills_of_its_base(store: Path) -> None:
    assert cli.main(_common(store, "base", "H1")) == 0
    assert _overlay_run(store, "brake", "loss_brake", "delta=0.20") == 0
    assert _fills(store, "brake") == _fills(store, "base") and len(_fills(store, "base")) == 1
    base = json.loads((_run_dir(store, "base") / "metrics.json").read_text(encoding="utf-8"))
    brake = json.loads((_run_dir(store, "brake") / "metrics.json").read_text(encoding="utf-8"))
    assert brake["final_equity_usd"] == base["final_equity_usd"] and brake["status"] == "completed"


def test_the_trial_of_an_overlay_run(store: Path) -> None:
    assert cli.main(_common(store, "base", "H1")) == 0
    assert _overlay_run(store, "scaled", "vol_scaled", "sigma_target=0.60") == 0
    base = json.loads((_run_dir(store, "base") / "trial.json").read_text(encoding="utf-8"))
    trial = json.loads((_run_dir(store, "scaled") / "trial.json").read_text(encoding="utf-8"))
    assert (trial["hypothesis_id"], trial["strategy"], trial["variant"]) == ("E71", "buy_hold", "default")
    assert trial["split"] == "train" and trial["reads_validation"] is False and trial["status"] == "completed"
    assert trial["params"]["e71_overlay"] == {"name": "vol_scaled", "params": {"sigma_target": "0.60"}}
    assert trial["params"]["unit_notional_usd"] == base["params"]["unit_notional_usd"] == 1000
    assert trial["config_hash"] != base["config_hash"], "an overlay run is another configuration"
    assert trial["risk_config_hash"] == base["risk_config_hash"]
    assert trial["execution_config_hash"] == base["execution_config_hash"]
    assert trial["data_manifest_hash"] == base["data_manifest_hash"]
    assert trial["notes"]["e71_overlay"]["name"] == "vol_scaled"
    rows = read_jsonl(_run_dir(store, "scaled") / "fills.jsonl")
    assert {r["strategy_id"] for r in rows} == {"buy_hold/default+vol_scaled:0.60"}
    with TrialRegistry(store / "trials.db") as registry:
        assert registry.count("E71", all_splits=True) == 1 and registry.count_all() == 88


def test_the_gate_is_closed_on_two_days_of_history(store: Path) -> None:
    """The regime label is UNKNOWN for a coin's first 2,880 bars: the gated run opens nothing, by its own rule."""
    assert _overlay_run(store, "gated", "regime_gate") == 0
    metrics = json.loads((_run_dir(store, "gated") / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["fills"] == 0 and metrics["decisions"] == 0 and metrics["status"] == "completed"
    assert metrics["net_pnl_usd"] in ("0", "0E-8", "0.00000000") or Decimal(metrics["net_pnl_usd"]) == 0


@pytest.mark.parametrize(
    ("name", "params", "kw", "says"),
    [
        ("vol_scaled", ("sigma_target=0.60",), {"family_id": "H1"}, "registers under E71"),
        ("loss_limit", ("limit=0.10",), {}, "one trade"),
        ("vol_scaled", (), {}, "parameters must be exactly"),
        ("vol_scaled", ("sigma_target",), {}, "KEY=VALUE"),
        ("trailing_stop", (), {}, "unknown overlay"),
        ("regime_gate", (), {"end": "2024-02-01"}, "wholly inside the train split"),
        ("book_brake", ("theta=0.075",), {}, "unknown overlay"),  # a book overlay on a single-symbol strategy
    ],
)
def test_what_the_overlay_runner_refuses(
    store: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    params: tuple[str, ...],
    kw: dict[str, str],
    says: str,
) -> None:
    assert _overlay_run(store, "refused", name, *params, **kw) == 2
    assert says in capsys.readouterr().err
    assert not _run_dir(store, "refused").exists()
    if (store / "trials.db").exists():
        with TrialRegistry(store / "trials.db") as registry:
            assert registry.get("refused") is None


def test_the_runner_has_no_split_and_no_unlock() -> None:
    options = {o for action in runner.build_parser()._actions for o in action.option_strings}
    assert not options & {"--split", "--splits", "--unlock-test"}
    with pytest.raises(runner.HarnessError, match="KEY=VALUE"):
        runner.parse_params(["a=1", "a=2"])


# --------------------------------------------------------------------------------------
# the book overlay: its rule
# --------------------------------------------------------------------------------------


class _Weights:
    """A portfolio strategy that answers the same weights at every close it is asked at."""

    strategy_id = "fixed/default"
    hedged_book = False

    def __init__(self, weights: Mapping[str, Decimal] | None) -> None:
        self.weights = weights

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None:
        return self.weights

    def decision_record(self) -> dict[str, object]:
        return {"signal_per_day": {"AAAUSDT": 0.001}}

    def state_dict(self) -> dict[str, object]:
        return {}

    def load_state(self, state: dict[str, object]) -> None:
        return None


def _view(i: int, equity: str, *, in_window: bool = True) -> CloseView:
    return CloseView(
        close_time_ms=1_704_067_200_000 + (i + 1) * 3_600_000 - 1,
        in_window=in_window,
        bars={},
        structure={},
        regime={},
        positions={},
        equity_usd=Decimal(equity),
        latest_bars={},
        ended=frozenset(),
    )


def test_book_brake_halves_the_weights_at_the_threshold_under_the_recent_peak() -> None:
    base = _Weights({"AAAUSDT": Decimal("0.5"), "BBBUSDT": Decimal("-0.5")})
    brake = BookBrake(base, Decimal("0.075"), "0.075", window=4)
    full, half = dict(base.weights or {}), {"AAAUSDT": Decimal("0.25"), "BBBUSDT": Decimal("-0.25")}
    assert BOOK_BRAKE_FACTOR == Decimal("0.5")
    path = [
        ("10000", full, "0"),  # the peak
        ("9300", full, "0.07"),  # 7 % under it: below the threshold
        ("9250", half, "0.075"),  # exactly 7.5 %: braked
        ("9000", half, "0.1"),
        ("9100", half, "0.0215"),  # the 10,000 has left the four-close window: the peak is 9,300
    ]
    for i, (equity, expected, drawdown) in enumerate(path[:4]):
        assert brake.on_close(_view(i, equity)) == expected, equity
        assert brake.drawdown == Decimal(drawdown)
        assert brake.decision_record()["e71_book_brake"] == {
            "theta": "0.075",
            "drawdown": str(Decimal(drawdown)),
            "factor": "0.5" if expected == half else "1",
        }
    assert brake.on_close(_view(4, "9100")) == full, "2.2 % under a peak of 9,300: released"
    assert float(brake.drawdown) == pytest.approx(1 - 9100 / 9300)
    assert brake.decision_record()["signal_per_day"] == {"AAAUSDT": 0.001}, "the base's record is kept"
    assert brake.strategy_id == "fixed/default+book_brake:0.075" and brake.hedged_book is False


def test_book_brake_holds_when_its_base_holds_and_ignores_the_warm_up() -> None:
    brake = BookBrake(_Weights(None), Decimal("0.05"))
    assert brake.on_close(_view(0, "10000")) is None and brake.on_close(_view(1, "5000")) is None
    warm = BookBrake(_Weights({"AAAUSDT": Decimal(1)}), Decimal("0.05"))
    assert warm.on_close(_view(0, "10000", in_window=False)) == {"AAAUSDT": Decimal(1)}
    assert warm.on_close(_view(1, "5000", in_window=False)) == {"AAAUSDT": Decimal(1)}, (
        "no equity path before the window"
    )
    assert warm.drawdown == 0
    for theta in (Decimal(0), Decimal(1), Decimal("-0.1")):
        with pytest.raises(StrategyError, match="theta"):
            BookBrake(_Weights(None), theta)
    with pytest.raises(StrategyError, match="not another overlay"):
        BookBrake(warm, Decimal("0.05"))
    with pytest.raises(StrategyError, match="exactly"):
        build_book_overlay("book_brake", _Weights(None), {})
    with pytest.raises(StrategyError, match="closed family H5"):
        build_book_overlay("book_brake", build_portfolio_strategy(load_strategy("naive_tsm")), {"theta": "0.075"})


# --------------------------------------------------------------------------------------
# the book overlay inside the harness, on the carry fixture
# --------------------------------------------------------------------------------------


def _book_run(tmp_path: Path, name: str, theta: str, trial_id: str) -> tuple[PortfolioBacktest, PortfolioResult]:
    ds, _ = h3_fixture_set()
    base = strategy_config(name)
    sim = SimConfig(initial_equity_usd=Decimal(10_000))
    params = {"theta": theta}
    spec = PortfolioRunSpec(
        strategy_config=runner.overlay_config(base, "book_brake", params),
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
    source = runner.build_source(
        base,
        "book_brake",
        params,
        symbols=ds.symbols,
        risk_limits=spec.risk_limits,
        sim_config=sim,
        min_notional_usd={},
    )
    assert isinstance(source, PortfolioStrategySource) and isinstance(source.strategy, BookBrake)
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, decision_source=source)
        return bt, bt.run()


def _book_fills(result: PortfolioResult) -> list[tuple[object, ...]]:
    return [(f.fill.fill_time_ms, f.fill.symbol, f.fill.side, f.fill.price, f.fill.quantity) for f in result.fills]


def test_a_book_brake_that_never_binds_leaves_the_book_as_it_was(tmp_path: Path) -> None:
    ds, _ = h3_fixture_set()
    _, base = run_h3(tmp_path / "base", ds, "rank_carry", trial_id="book-base")
    bt, braked = _book_run(tmp_path / "brake", "rank_carry", "0.99", "book-brake")
    assert braked.status == "completed" and base.fills
    assert _book_fills(braked) == _book_fills(base)
    assert braked.equity[-1].equity_usd == base.equity[-1].equity_usd
    plans = [a for a in read_jsonl(bt.out_dir / "allocations.jsonl") if a.get("in_window")]
    records = [a["e71_book_brake"] for a in plans]
    assert records and {r["factor"] for r in records} == {"1"} and {r["theta"] for r in records} == {"0.99"}
    config = json.loads((bt.out_dir / "config.json").read_text(encoding="utf-8"))
    assert config["portfolio_strategy"] is True and config["params"]["unit_notional_usd"] == 1
    assert config["params"]["e71_overlay"] == {"name": "book_brake", "params": {"theta": "0.99"}}


def test_a_book_brake_that_binds_holds_half_the_book(tmp_path: Path) -> None:
    ds, _ = h3_fixture_set()
    _, base = run_h3(tmp_path / "base", ds, "market_ew", trial_id="book-base")
    bt, braked = _book_run(tmp_path / "brake", "market_ew", "0.0001", "book-brake")
    plans = [a for a in read_jsonl(bt.out_dir / "allocations.jsonl") if a.get("in_window")]
    factors = [a["e71_book_brake"]["factor"] for a in plans]  # type: ignore[index]
    assert factors[0] == "1" and "0.5" in factors, "the first decision is at the peak; a later one is under it"
    gross = Decimal(str(braked.compute_metrics()["gross_exposure_fraction_mean"]))
    gross_base = Decimal(str(base.compute_metrics()["gross_exposure_fraction_mean"]))
    assert gross < gross_base and gross > gross_base * Decimal("0.4")
