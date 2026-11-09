"""Backtest harness (plan task E-17): routing through the risk engine, the trial record, artifacts, the CLI."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest

import scripts.backfill as backfill
from cts.backtest import __main__ as cli
from cts.backtest.harness import Backtest, HarnessError, MarketData, load_market_data
from cts.backtest.result import RESULT_FILES, read_jsonl
from cts.backtest.splits import LockedTestSplitError
from cts.config.loader import RiskLimits
from cts.core.time import parse_utc
from cts.core.types import Bar, Position, Regime, StructureSignal
from cts.data.binance_vision import Dataset, LocalFetcher
from cts.data.loader import SilverStore
from cts.execution.oms import OmsStore, OrderState
from cts.execution.sim import SimConfig
from cts.strategies.base import BaseStrategy
from cts.strategies.catalog import load_strategy
from cts.validation.registry import TrialRegistry
from tests.decided_helpers import UNDECIDED_ID
from tests.harness_helpers import RATE, SETTLE_EVERY, ScriptedStrategy, make_spec, run_synthetic, synthetic_market
from tests.synthetic import DATA_DIR, START_MS, make_bar, random_walk_bars

VISION_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vision"
MARCH_START, MARCH_END = parse_utc("2025-03-01"), parse_utc("2025-03-31T23:59:59.999Z")
needs_data = pytest.mark.skipif(
    not (DATA_DIR / "silver").is_dir(), reason="data/silver is absent (run scripts/backfill.py)"
)
#: the CLI's family for a run on a validation month since E-60 (H1, its default, is decided): tests/decided_helpers.py
UNDECIDED = ("--hypothesis-id", UNDECIDED_ID)


def _tiny_limits() -> RiskLimits:
    return RiskLimits.from_mapping(
        {
            "limits": {
                "max_position_notional_usd": 50,
                "max_order_notional_usd": 50,
                "min_order_notional_usd": 10,
                "max_leverage": 1.0,
                "max_daily_loss_pct": 3.0,
                "drawdown_halt_pct": 15.0,
                "max_funding_rate_abs": 0.003,
                "max_realized_vol_multiple": 3.0,
                "stale_bar_intervals": 2,
            }
        }
    )


class TestRouting:
    def test_backtest_with_tiny_limits_has_no_fills(self, tmp_path: Path) -> None:
        bars = random_walk_bars(300, seed=5, vol=0.006, volume=Decimal("5000"))
        _, result = run_synthetic(tmp_path, bars, risk_limits=_tiny_limits())
        assert result.fills == [] and result.decisions
        assert all(not d.approved for d in result.decisions)
        assert {d.reasons[0] for d in result.decisions} == {"above_max_order_notional"}
        assert all(p.equity_usd == result.initial_equity_usd for p in result.equity)

    def test_audit_trail_complete(self, tmp_path: Path) -> None:
        bars = random_walk_bars(400, seed=8, vol=0.006, volume=Decimal("5000"))
        bt, result = run_synthetic(tmp_path, bars)
        submitted = [d for d in result.decisions if d.submitted]
        assert submitted, "the walk must produce approved orders"
        filled_ids = {f.fill.client_order_id for f in result.fills}
        submitted_ids = {d.client_order_id for d in submitted}
        assert filled_ids <= submitted_ids, "no orphan fills"
        assert len(result.fills) == len(submitted) - len(result.cancelled_at_end)
        assert set(result.cancelled_at_end) <= submitted_ids
        assert result.extra["ledger_recorded"] == len([d for d in result.decisions if d.approved])
        assert result.extra["ledger_consumed"] == len(submitted)
        assert result.extra["oms_fill_count"] == len(result.fills)
        audit = read_jsonl(bt.out_dir / "audit.jsonl")
        assert len([a for a in audit if a["kind"] == "decision"]) == len(result.decisions)

    def test_buy_hold_matches_a_hand_calculation(self, tmp_path: Path) -> None:
        """E0 sanity (docs/HYPOTHESIS.md §8): PnL = price change − fees − funding, funding = Σ rate × notional."""
        bars = random_walk_bars(100, seed=3, vol=0.004, volume=Decimal("5000"))
        _, result = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default")
        (fill_event,) = result.fills
        fill = fill_event.fill
        assert fill.fill_time_ms == bars[1].open_time_ms and fill.side == "buy"
        assert fill.price == bars[1].open * Decimal("1.0002")
        q = fill.quantity
        # settlements fall 5 ms after a bar open: the notional is the previous bar's close (the mark known
        # at the instant; marks equal klines here) and the position must already be held at that open
        expected_funding = sum(
            (
                (q * bars[i - 1].close * RATE).quantize(Decimal("0.00000001"))
                for i in range(len(bars))
                if i % SETTLE_EVERY == 0 and i > 1
            ),
            Decimal(0),
        )
        assert [f.price for f in result.funding] == [
            bars[i - 1].close for i in range(2, len(bars)) if i % SETTLE_EVERY == 0
        ]
        assert sum((f.payment_usd for f in result.funding), Decimal(0)) == expected_funding
        assert len(result.funding) == sum(1 for i in range(2, len(bars)) if i % SETTLE_EVERY == 0)
        expected_equity = Decimal("2000") + q * (bars[-1].close - fill.price) - fill.fee_usd - expected_funding
        assert abs(result.equity[-1].equity_usd - expected_equity) <= Decimal("1e-6")
        metrics = result.compute_metrics()
        assert metrics["fills"] == 1 and metrics["closed_trades"] == 0 and metrics["exposure_fraction"] is not None
        assert Decimal(str(metrics["exposure_fraction"])) == Decimal(len(bars) - 1) / Decimal(len(bars))

    def test_settlement_at_open_applies_to_the_pre_fill_position(self, tmp_path: Path) -> None:
        """Review item 2: a fill at 08:00:00.000 does not pay the 08:00 settlement; a close at 16:00 still does."""
        bars = random_walk_bars(40, seed=6, vol=0.002, volume=Decimal("5000"))  # settlements at bars 0, 8, 16, 24, 32
        strategy = ScriptedStrategy("BTCUSDT", {7: "long", 15: "flat"})  # fill at bar 8 open, close at bar 16 open
        _, result = run_synthetic(tmp_path, bars, scripted=strategy)
        fills = [f.fill for f in result.fills]
        assert [f.fill_time_ms for f in fills] == [bars[8].open_time_ms, bars[16].open_time_ms]
        assert [f.settlement_ms for f in result.funding] == [bars[16].open_time_ms + 5]
        (ev,) = result.funding
        assert ev.position_quantity == fills[0].quantity, "charged on the position carried into bar 16"
        assert ev.price == bars[15].close and ev.price_source == "mark" and ev.quality_flag == "ok"
        assert ev.payment_usd == (fills[0].quantity * bars[15].close * RATE).quantize(Decimal("0.00000001"))
        assert result.per_bar[16].position_quantity == 0 and result.compute_metrics()["funding_events"] == 1

    def test_exit_refused_on_zero_volume_bar_is_retried(self, tmp_path: Path) -> None:
        """Review item 3 / docs/BACKTEST_PROTOCOL.md section 3: no fill on a zero-volume bar, retry at the next open."""
        bars = random_walk_bars(20, seed=6, vol=0.002, volume=Decimal("5000"))
        dead = bars[11]
        bars[11] = make_bar(
            11, dead.open, dead.high, dead.low, dead.close, volume=Decimal(0), quality_flag="zero_volume"
        )
        strategy = ScriptedStrategy("BTCUSDT", {2: "long", 10: "flat"})  # exit decided at bar 10 → fill bar 11
        bt, result = run_synthetic(tmp_path, bars, scripted=strategy)
        exits = [d for d in result.decisions if d.reduce_only]
        assert [d.decision_time_ms for d in exits] == [bars[10].close_time_ms, bars[11].close_time_ms]
        assert all(d.approved and d.submitted for d in exits), "the retry is a fresh approval on the flagged bar"
        assert exits[0].nonce != exits[1].nonce
        fills = [f.fill for f in result.fills]
        assert [f.fill_time_ms for f in fills] == [bars[3].open_time_ms, bars[12].open_time_ms]
        assert fills[1].side == "sell" and result.per_bar[12].position_quantity == 0
        store = OmsStore(bt.out_dir / "state" / "oms.db")
        try:
            first, second = (store.get(d.client_order_id or "") for d in exits)
            assert first is not None and first.state is OrderState.REJECTED and first.reason == "zero_volume_bar"
            assert second is not None and second.state is OrderState.FILLED
        finally:
            store.close()

    def test_flat_strategy_never_trades(self, tmp_path: Path) -> None:
        bars = random_walk_bars(60, seed=3, volume=Decimal("5000"))
        _, result = run_synthetic(tmp_path, bars, strategy="flat", variant="default")
        assert result.fills == [] and result.decisions == []
        assert {p.equity_usd for p in result.equity} == {Decimal("2000")}
        assert {r.target_direction for r in result.per_bar} == {"flat"}

    def test_warmup_bars_feed_state_but_never_trade(self, tmp_path: Path) -> None:
        bars = random_walk_bars(300, seed=5, vol=0.006, volume=Decimal("5000"))
        _, result = run_synthetic(tmp_path, bars, start_index=100)
        assert result.equity[0].close_time_ms == bars[100].close_time_ms and len(result.equity) == 200
        assert all(f.fill.fill_time_ms > bars[100].open_time_ms for f in result.fills)
        assert all(d.decision_time_ms >= bars[100].close_time_ms for d in result.decisions)
        assert result.extra["warmup_bars_loaded"] == 100
        assert all(s.close_time_ms >= bars[100].open_time_ms for s in result.structure_events)

    def test_drawdown_halt_flattens_and_blocks_reentry(self, tmp_path: Path) -> None:
        # a steady -0.8 %/bar slide: each UTC day breaches the 3 % daily loss (flatten, no re-entry until the
        # next day), and the re-entries accumulate a 15 % drawdown from the initial peak within a week
        bars = random_walk_bars(260, seed=5, drift=-0.008, vol=0.001, start_price=10_000.0, volume=Decimal("5000"))
        bt, result = run_synthetic(tmp_path, bars, strategy="buy_hold", variant="default")
        flattens = [d for d in result.decisions if d.source == "risk_flatten"]
        assert flattens and all(d.approved and d.reduce_only for d in flattens)
        assert result.extra["halted"] and str(result.extra["halt_reason"]).startswith("drawdown_halt")
        # daily-loss breaches flatten too (plan H.5) and block re-entry until the next UTC day
        actions = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "risk_action"]
        reasons = [str(a["reasons"][0]).split(":")[0] for a in actions]  # type: ignore[index]
        assert "daily_loss_limit" in reasons and reasons[-1] == "drawdown_halt"
        halt_ms = int(str(actions[-1]["ts_ms"]))
        after = [d for d in result.decisions if d.decision_time_ms > halt_ms]
        assert after and all(not d.approved and d.reasons[0].startswith("halted") for d in after)
        rejected_daily = [d for d in result.decisions if d.reasons and d.reasons[0] == "daily_loss_limit"]
        assert rejected_daily, "re-entry on the breach day is refused"
        closes = [f for f in result.fills if f.reduce_only]
        assert len(closes) == len(flattens) and result.per_bar[-1].position_quantity == 0
        assert result.compute_metrics()["risk_flatten_decisions"] == len(flattens)


class TestTrialRecordAndArtifacts:
    def test_artifacts_and_trial_record(self, tmp_path: Path) -> None:
        bars = random_walk_bars(120, seed=9, vol=0.006, volume=Decimal("5000"))
        bt, result = run_synthetic(tmp_path, bars, trial_id="artefacts")
        for name in RESULT_FILES:
            assert (bt.out_dir / name).is_file(), name
        assert (bt.out_dir / "state" / "approvals.db").is_file() and (bt.out_dir / "state" / "oms.db").is_file()
        trial = json.loads((bt.out_dir / "trial.json").read_text())
        assert trial["status"] == "completed" and trial["trial_id"] == "artefacts" and trial["metrics"]["bars"] == 120
        assert trial["config_hash"] == bt.spec.strategy_config.config_hash and len(trial["risk_config_hash"]) == 64
        assert trial["git_sha"] and trial["data_manifest_hash"] == "synthetic"
        assert trial["registry"] == str(tmp_path / "trials.db") and trial["reads_validation"] is False
        with TrialRegistry(tmp_path / "trials.db") as registry:
            row = registry.get("artefacts")
            assert row is not None and row.status == "completed" and row.metrics == trial["metrics"]
            assert registry.count("H1") == 0, "a January-2024 synthetic window lies in the train split"
            assert registry.count("H1", all_splits=True) == 1
        with (bt.out_dir / "per_bar.csv").open() as fh:
            rows = list(csv.DictReader(fh))
        assert list(rows[0]) == [
            "close_time_ms",
            "symbol",
            "strategy_id",
            "regime",
            "target_direction",
            "position_quantity",
            "equity_usd",
            "close_usd",
        ]
        assert {r["regime"] for r in rows} == {"UNKNOWN"} and len(rows) == 120
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["structure_engine"] == {
            "left_bars": 3,
            "right_bars": 3,
            "min_bars": 5,
            "max_swings": 200,
            "show_bos": True,
            "show_choch": True,
        }
        assert config["execution"]["config_hash"] == SimConfig().config_hash

    def test_trial_is_logged_before_running_and_failures_dump_state(self, tmp_path: Path) -> None:
        bars = random_walk_bars(50, seed=9, volume=Decimal("5000"))

        class Exploding(BaseStrategy):
            strategy = "flat"
            variants = ("default",)

            def _target(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> str:
                if self.bars_seen >= 10:
                    raise RuntimeError("boom")
                return "flat"

        spec = make_spec(bars, strategy="flat", variant="default", trial_id="explodes")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(
                spec,
                synthetic_market(bars),
                artifacts_dir=tmp_path,
                strategy=Exploding("default", "BTCUSDT"),
                registry=registry,
            )
            with pytest.raises(RuntimeError, match="boom"):
                bt.run()
            row = registry.get("explodes")
        assert row is not None and row.status == "failed" and row.error == "RuntimeError: boom"
        trial = json.loads((bt.out_dir / "trial.json").read_text())
        assert trial["status"] == "failed" and trial["error"] == "RuntimeError: boom"
        assert (bt.out_dir / "state_dump.json").is_file() and (bt.out_dir / "metrics.json").is_file()
        assert bt.result.status == "failed" and len(bt.result.equity) == 9

    def test_test_split_is_refused_without_unlock(self, tmp_path: Path) -> None:
        test_start = parse_utc("2025-06-01")
        bars = random_walk_bars(50, seed=1, start_ms=test_start, volume=Decimal("5000"))
        spec = make_spec(bars, strategy="flat", variant="default", trial_id="locked")
        with TrialRegistry(tmp_path / "trials.db") as registry:
            bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry)
            with pytest.raises(LockedTestSplitError):
                bt.run()
            assert registry.count_all() == 0, "a refused trial is never registered"
        assert not bt.out_dir.exists(), "nothing is written for a refused trial"

    def test_market_data_validation(self) -> None:
        bars = random_walk_bars(5, seed=1)
        with pytest.raises(HarnessError):
            MarketData("BTCUSDT", "1h", (), {}, ())
        with pytest.raises(HarnessError):
            MarketData("BTCUSDT", "1h", tuple(bars), {}, ((2, Decimal(0)), (1, Decimal(0))))
        md = synthetic_market(bars)
        assert md.last_funding_at(bars[0].open_time_ms) is None
        assert md.last_funding_at(bars[0].close_time_ms) == (RATE, bars[0].open_time_ms + 5)
        assert md.settlements_in(bars[1].open_time_ms, bars[1].close_time_ms) == ()
        assert md.settlements_at_open(bars[0]) == ((bars[0].open_time_ms + 5, RATE),)
        assert md.settlements_later_in(bars[0]) == ()
        assert md.mark_known_at(bars[0].open_time_ms + 5) is None, "no mark bar has ended yet"
        assert md.mark_known_at(bars[1].open_time_ms + 5) is bars[0]
        assert md.mark_known_at(bars[1].close_time_ms) is bars[1]
        gappy = synthetic_market([bars[0], bars[3], bars[4]])
        assert gappy.mark_known_at(bars[3].open_time_ms + 5) is None, "a mark older than one interval is missing"
        assert gappy.mark_known_at(bars[4].open_time_ms + 5) is bars[3]
        with pytest.raises(HarnessError):
            Backtest(
                make_spec(bars, strategy="flat", variant="default"),
                synthetic_market(random_walk_bars(5, symbol="ETHUSDT")),
            )


# --------------------------------------------------------------------------------------
# integration: the CLI on an offline silver store built from the committed sample ZIPs
# --------------------------------------------------------------------------------------


def _offline_store(root: Path) -> Path:
    """March 2025 klines (with the planted anomalies), mark klines and funding from the committed Vision ZIPs."""
    backfill.run_backfill(
        symbol="BTCUSDT",
        months=["2025-03"],
        datasets=[(Dataset.KLINES, "1h"), (Dataset.MARK_PRICE_KLINES, "1h"), (Dataset.FUNDING_RATE, None)],
        data_dir=root / "data",
        state_dir=root / "state",
        today="2026-10-15",
        fetch=LocalFetcher(VISION_FIXTURES),
        report_path=root / "report.json",
        log=lambda _msg: None,
    )
    return root / "data"


def _month_args(data_dir: Path, artifacts: Path, warmup: int = 0) -> list[str]:
    """One month of (validation) data against a throwaway registry next to the artifacts (never state/trials.db)."""
    return [
        "--start",
        "2025-03-01",
        "--end",
        "2025-03-31T23:59:59.999Z",
        "--warmup-bars",
        str(warmup),
        "--data-dir",
        str(data_dir),
        "--artifacts-dir",
        str(artifacts),
        "--registry",
        str(artifacts / "trials.db"),
        "--quiet",
    ]


def _e0_hand_check(out: Path, last_close: Decimal) -> None:
    """E0 (docs/HYPOTHESIS.md §8): replay the fills by hand; PnL = price change − fees − funding within 0.01 %."""
    metrics = json.loads((out / "metrics.json").read_text())
    fills = read_jsonl(out / "fills.jsonl")
    funding = read_jsonl(out / "funding.jsonl")
    decisions = read_jsonl(out / "decisions.jsonl")
    assert metrics["status"] == "completed" and metrics["fills"] == len(fills) >= 1
    # buy-and-hold only ever opens; every closing fill is a risk flatten (daily-loss limit, plan H.5), and every
    # flatten is followed by one re-entry on the next UTC day: fills = 1 + 2 × approved risk_flatten decisions
    flattens = [d for d in decisions if d["source"] == "risk_flatten" and d["approved"]]
    assert all(d["source"] == "risk_flatten" for d in decisions if d["reduce_only"] and d["approved"])
    assert len(fills) == 1 + 2 * len(flattens), (len(fills), len(flattens))
    q = entry = realized = fees = Decimal(0)
    for f in fills:
        price, qty, fee = Decimal(str(f["price"])), Decimal(str(f["quantity"])), Decimal(str(f["fee_usd"]))
        fees += fee
        if f["side"] == "buy":
            entry = (entry * q + price * qty) / (q + qty)
            q += qty
        else:
            realized += qty * (price - entry)
            q -= qty
    paid = sum((Decimal(str(f["payment_usd"])) for f in funding), Decimal(0))
    expected = Decimal("2000") + realized + q * (last_close - entry) - fees - paid
    final = Decimal(str(metrics["final_equity_usd"]))
    assert abs(final - expected) / Decimal("2000") < Decimal("0.0001"), "E0: PnL within 0.01 % of the hand calculation"
    assert paid == sum((Decimal(str(f["payment_usd"])) for f in funding), Decimal(0))
    for f in funding:
        notional = Decimal(str(f["position_quantity"])) * Decimal(str(f["price"]))
        assert Decimal(str(f["payment_usd"])) == (notional * Decimal(str(f["rate"]))).quantize(Decimal("0.00000001"))
    assert all(f["quality_flag"] == "ok" and f["price_source"] == "mark" for f in funding)
    assert metrics["funding_events"] == len(funding) >= 80, "three settlements a day while a position is held"


@pytest.fixture(scope="module")
def offline_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _offline_store(tmp_path_factory.mktemp("offline"))


def test_offline_store_is_a_full_month_with_the_planted_anomalies(offline_data: Path) -> None:
    store = SilverStore(offline_data)
    data = load_market_data(store, "BTCUSDT", "1h", MARCH_START, MARCH_END, 0)
    assert len(data.bars) == 742 and len(data.mark_by_open) == 744 and len(data.funding) == 93
    flags = {b.quality_flag for b in data.bars}
    assert flags == {"ok", "gap_before", "zero_volume", "flash_wick", "invalid_ohlc"}
    assert data.last_funding_at(data.bars[0].close_time_ms) is not None, (
        "the 00:00 settlement is known at the first close"
    )


@pytest.mark.usefixtures("hx_governed")
def test_cli_offline_buy_hold_e0_hand_check(offline_data: Path, tmp_path: Path) -> None:
    """Review item 6: the E0 hand check runs in CI on the committed full-month fixtures.

    Moved at E-60 from the CLI's default family H1 to the undecided test family (``--hypothesis-id HX``): the
    fixture month lies inside the validation split and H1 is decided, so the CLI refuses it there (exit 3,
    ``tests/test_decided_families.py``). The hand check and the bootstrap's rows are the subject, not the family.

    Moved at E-61: a validation read needs a frozen governing document, and the CLI takes the document from the id,
    so the bare ``HX`` is refused too (exit 3, ``tests/test_validation_needs_a_frozen_document.py``). The run is made
    under the test family's frozen document, which the family map resolves here (``hx_governed``)."""
    rc = cli.main(
        ["--strategy", "buy_hold", "--trial-id", "offline-buy-hold", *UNDECIDED, *_month_args(offline_data, tmp_path)]
    )
    assert rc == 0
    out = tmp_path / "runs" / "offline-buy-hold"
    last_close = SilverStore(offline_data).bars("BTCUSDT", "1h", MARCH_START, MARCH_END)[-1].close
    _e0_hand_check(out, last_close)
    metrics = json.loads((out / "metrics.json").read_text())
    assert metrics["bars"] == 742 and metrics["invalid_bars_skipped"] == 1 and metrics["mark_missing"] == 0
    assert metrics["capacity_limited"] is False
    trial = json.loads((out / "trial.json").read_text())
    assert trial["split"] == "validation" and len(trial["data_manifest_hash"]) == 64
    assert trial["reads_validation"] is True and trial["purpose"] == "research"
    with TrialRegistry(tmp_path / "trials.db") as registry:
        # the CLI bootstraps the registry: pre-registration hash + the 39 restored H1 trials (E-36, the audit's
        # benchmark, the orchestrator's one-day validation probe of 2026-10-24 registered at the H3 freeze); this run
        # is the test family's
        pre = registry.preregistration("H1")
        assert pre is not None and len(pre.sha256) == 64
        probes = registry.trials("H1", purpose="probe")
        assert len(probes) == 9 and all(p.reads_validation for p in probes), "eight historical probes + probe-h1-val"
        assert registry.count("H1") == 39 and registry.count(UNDECIDED_ID) == 1
        row = registry.get("offline-buy-hold")
        assert row is not None and row.hypothesis_id == UNDECIDED_ID


@pytest.mark.usefixtures("hx_governed")
def test_cli_offline_h1a_one_month(offline_data: Path, tmp_path: Path) -> None:
    """Moved at E-60 to the undecided test family, as the test above: H1a's strategy on the fixture month, its fills
    and the zero-volume bar are the subject; a new H1 trial on a validation month is what the lock refuses.

    Moved at E-61, as the test above: the run is governed by the test family's frozen document (``hx_governed``)."""
    args = ["--strategy", "bos_choch", "--variant", "leg_following", "--trial-id", "offline-h1a", *UNDECIDED]
    assert cli.main([*args, *_month_args(offline_data, tmp_path)]) == 0
    out = tmp_path / "runs" / "offline-h1a"
    metrics = json.loads((out / "metrics.json").read_text())
    assert metrics["bars"] == 742 and metrics["status"] == "completed" and metrics["fills"] >= 1
    assert metrics["closed_trades"] >= 1 and metrics["structure_events"] >= 1
    fills = read_jsonl(out / "fills.jsonl")
    assert all(int(str(f["fill_time_ms"])) > int(str(f["decision_time_ms"])) for f in fills)
    store = SilverStore(offline_data)
    by_open = {b.open_time_ms: b for b in store.bars("BTCUSDT", "1h", MARCH_START, MARCH_END)}
    for f in fills:
        bar = by_open[int(str(f["fill_time_ms"]))]
        assert bar.low <= Decimal(str(f["price"])) <= bar.high
    assert not any(int(str(f["fill_time_ms"])) == 1_740_841_200_000 for f in fills), "no fill on the zero-volume bar"


def test_cli_argument_errors(tmp_path: Path) -> None:
    common = ["--data-dir", str(tmp_path), "--artifacts-dir", str(tmp_path), "--registry", str(tmp_path / "t.db")]
    assert cli.main(["--strategy", "nope", "--split", "validation", *common]) == 2
    assert cli.main(["--strategy", "flat", *common]) == 2
    rc = cli.main(["--strategy", "flat", "--split", "validation", "--start", "2025-03-01", *common])
    assert rc == 2
    rc = cli.main(["--strategy", "flat", "--split", "test", *common])
    assert rc == 3, "the test split is locked"
    with TrialRegistry(tmp_path / "t.db") as registry:  # bootstrapped (the restored rows), nothing new registered
        # the research rows: H1's two decision runs, H3's failed first decision run (errata E4, 2026-10-30), the two
        # decision runs of H3's campaign (Gate C of H3, 2026-11-03), the two train-only decision runs of E-52a's burn-in
        # campaign (imported at the H4 freeze, outside rule R1's count) and those of E-55's (H5's closure, likewise)
        assert [t.trial_id for t in registry.trials("H1", purpose="research")] == ["s4-h1a-1x", "s4-h1b-1x"]
        assert [t.trial_id for t in registry.trials(purpose="research")] == [
            "s4-h1a-1x",
            "s4-h1b-1x",
            "h3-h3a-1x",
            "h3r2-h3a-1x",
            "h3r2-h3b-1x",
            "h4-h4a-1x",
            "e52-campaign-h4a-1x",
            "e52-campaign-h4b-1x",
            "e55-campaign-h5a-1x",
            "e55-campaign-h5b-1x",
        ]
        # 39: the 37 Stage 4 rows, the audit's benchmark and probe-h1-val (the orchestrator's 2026-10-24 probe);
        # 88 across families with h3-h3a-1x, the 47 rows of H3's decision-window campaign and H4's one (rule R1)
        assert registry.count("H1") == 39 and registry.count_all() == 88 and registry.trials(status="running") == []


@needs_data
@pytest.mark.usefixtures("hx_governed")
def test_cli_one_month_on_real_validation_data(tmp_path: Path) -> None:
    """One month of real validation data for buy_hold (E0 hand check) and for H1a, with the full warm-up.

    Moved at E-60 to the undecided test family, as the offline tests above (H1 registers no validation read).

    Moved at E-61, as they were: the two runs are governed by the test family's frozen document (``hx_governed``);
    without it the bare ``HX`` reads no validation data."""
    common = [*UNDECIDED, *_month_args(DATA_DIR, tmp_path / "artifacts", warmup=1000)]
    assert cli.main(["--strategy", "buy_hold", "--trial-id", "real-buy-hold", *common]) == 0
    out = tmp_path / "artifacts" / "runs" / "real-buy-hold"
    last_close = SilverStore(DATA_DIR).bars("BTCUSDT", "1h", MARCH_START, MARCH_END)[-1].close
    _e0_hand_check(out, last_close)
    metrics = json.loads((out / "metrics.json").read_text())
    assert metrics["bars"] == 744 and metrics["funding_events"] >= 1 and metrics["mark_missing"] == 0
    assert cli.main(["--strategy", "bos_choch", "--variant", "leg_following", "--trial-id", "real-h1a", *common]) == 0
    h1a = json.loads((tmp_path / "artifacts" / "runs" / "real-h1a" / "metrics.json").read_text())
    assert h1a["bars"] == 744 and h1a["fills"] >= 1 and h1a["status"] == "completed"
    assert START_MS < MARCH_START and load_strategy("bos_choch").variant == "bos_entry_choch_exit"
