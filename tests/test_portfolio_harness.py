"""The symbol-set harness (task E-43): alignment, settlements per symbol, forced closes, identities, determinism,
look-ahead, the single-symbol golden check, the trial record and the test-split lock."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest, HarnessError
from cts.backtest.portfolio import (
    SET_RESULT_FILES,
    PerSymbolStrategies,
    PortfolioBacktest,
    PortfolioResult,
    PortfolioRunSpec,
    SymbolDecision,
)
from cts.backtest.result import RESULT_FILES, read_jsonl
from cts.backtest.splits import DecidedFamilyError, LockedTestSplitError, UnfrozenPreregistrationError
from cts.config.loader import RiskLimits, load_risk_limits
from cts.core.time import MS_PER_HOUR, parse_utc
from cts.core.types import ZERO, Bar, OrderIntent
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.sim import SimConfig
from cts.portfolio.allocator import Allocator
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from cts.strategies.catalog import build_strategy, load_strategy
from cts.strategies.portfolio import CloseView
from cts.validation.registry import TrialRegistry
from tests.decided_helpers import UNDECIDED_ID, undecided_document
from tests.harness_helpers import ScriptedStrategy, make_spec, synthetic_market
from tests.portfolio_helpers import market_of, three_symbol_set, walk, write_registry
from tests.synthetic import START_MS, random_walk_bars, shuffle_after

SLIP = Decimal("0.0002")


def set_spec(
    ds: MarketDataSet,
    registry: SymbolRegistry,
    *,
    strategy: str = "buy_hold",
    variant: str = "default",
    trial_id: str = "set-run",
    risk_limits: RiskLimits | None = None,
    sim_config: SimConfig | None = None,
    **kw: object,
) -> PortfolioRunSpec:
    return PortfolioRunSpec(
        strategy_config=load_strategy(strategy, variant),
        risk_limits=risk_limits if risk_limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        sim_config=sim_config if sim_config is not None else SimConfig(),
        symbols=ds.symbols,
        interval="1h",
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        split="synthetic",
        warmup_bars=ds.warmup_bars,
        purpose="test",
        trial_id=trial_id,
        registry=registry,
        **kw,  # type: ignore[arg-type]
    )


def registry_of(tmp_path: Path, ds: MarketDataSet) -> SymbolRegistry:
    return write_registry(
        tmp_path / "registry.csv", {s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()}
    )


def run_set(tmp_path: Path, ds: MarketDataSet, **kw: object) -> tuple[PortfolioBacktest, PortfolioResult]:
    strategies = kw.pop("strategies", None)
    registry = kw.pop("registry", None)
    reg = registry if isinstance(registry, SymbolRegistry) else registry_of(tmp_path, ds)
    spec = set_spec(ds, reg, **kw)  # type: ignore[arg-type]
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(
            spec,
            ds,
            artifacts_dir=tmp_path / "artifacts",
            registry=trials,
            strategies=strategies,  # type: ignore[arg-type]
            keep_per_bar=True,  # the tests read result.per_bar (E-49: empty by default)
        )
        return bt, bt.run()


@pytest.fixture(scope="module")
def three(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]:
    ds, bars = three_symbol_set(n=240, start_index=24)
    bt, res = run_set(tmp_path_factory.mktemp("three"), ds, trial_id="three")
    assert res.status == "completed"
    return bt, res, ds, bars


class TestAlignmentAndSkipping:
    def test_one_equity_point_per_close_and_rows_per_symbol_with_a_bar(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, ds, bars = three
        in_window = [t for t in ds.closes if t - MS_PER_HOUR + 1 >= ds.start_ms]
        assert [p.close_time_ms for p in res.equity] == in_window and len(in_window) == 216
        rows = {s: [r for r in res.per_bar if r.symbol == s] for s in ds.symbols}
        assert len(rows["AAAUSDT"]) == 216 and len(rows["CCCUSDT"]) == 160 - 24
        assert len(rows["BBBUSDT"]) == len([b for b in bars["BBBUSDT"] if b.open_time_ms >= ds.start_ms]) == 190
        gap_closes = {bars["AAAUSDT"][i].close_time_ms for i in range(100, 110)}
        assert not any(r.close_time_ms in gap_closes for r in rows["BBBUSDT"]), "no row for a symbol without a bar"
        assert gap_closes <= {r.close_time_ms for r in rows["AAAUSDT"]}, "the symbol with a bar has its row"
        # the per-bar equity of every symbol at a close is the portfolio equity of that close
        by_close = {p.close_time_ms: p.equity_usd for p in res.equity}
        assert all(r.equity_usd == by_close[r.close_time_ms] for r in res.per_bar)
        metrics = res.compute_metrics()
        assert metrics["closes"] == 216 and metrics["symbol_bars"] == 216 + 190 + 136
        assert metrics["symbols_with_bars"] == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]

    def test_position_is_carried_through_a_gap(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, _, bars = three
        rows = [r for r in res.per_bar if r.symbol == "BBBUSDT"]
        before = next(r for r in rows if r.close_time_ms == bars["AAAUSDT"][99].close_time_ms)
        after = next(r for r in rows if r.close_time_ms == bars["AAAUSDT"][110].close_time_ms)
        assert before.position_quantity == after.position_quantity > ZERO
        fills = [f for f in res.fills if f.fill.symbol == "BBBUSDT"]
        assert [f.fill.fill_time_ms for f in fills] == [bars["BBBUSDT"][1].open_time_ms], "one entry at its 2nd bar"


class TestSettlements:
    def test_each_symbol_settles_on_its_own_schedule(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, ds, bars = three
        by_symbol = {s: [f for f in res.funding if f.symbol == s] for s in ds.symbols}
        entry = {s: next(f.fill for f in res.fills if f.fill.symbol == s and f.fill.side == "buy") for s in ds.symbols}
        for s, events in by_symbol.items():
            held_from = entry[s].fill_time_ms
            last = ds.data[s].bars[-1].close_time_ms
            expected = [t for t, _ in ds.data[s].funding if held_from < t <= last and t >= ds.start_ms]
            assert [e.settlement_ms for e in events] == expected, s
            assert all(e.position_quantity == entry[s].quantity for e in events), s
        assert ds.quality["BBBUSDT"].funding_interval_hours == (4,) and ds.quality[
            "AAAUSDT"
        ].funding_interval_hours == (8,)
        day3 = (START_MS + 48 * MS_PER_HOUR, START_MS + 72 * MS_PER_HOUR)
        aaa_day = sum(1 for e in by_symbol["AAAUSDT"] if day3[0] <= e.settlement_ms < day3[1])
        bbb_day = sum(1 for e in by_symbol["BBBUSDT"] if day3[0] <= e.settlement_ms < day3[1])
        assert (aaa_day, bbb_day) == (3, 6), "the same UTC day: three 8 h settlements against six 4 h ones"

    def test_settlement_at_open_valued_at_the_mark_known_then(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, ds, bars = three
        for e in res.funding:
            md = ds.data[e.symbol]
            mark = md.mark_known_at(e.settlement_ms)
            if mark is not None:
                assert e.price == mark.close and e.price_source == "mark" and e.quality_flag == "ok"
                assert mark.close_time_ms < e.settlement_ms, "the previous bar's mark, never the settlement bar's"
            else:
                assert e.quality_flag == "mark_missing" and e.price_source == "close"
            assert e.payment_usd == (e.position_quantity * e.price * e.rate).quantize(Decimal("0.00000001"))

    def test_settlements_inside_a_gap_are_charged_on_the_carried_position(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, ds, bars = three
        gap_start, gap_end = bars["AAAUSDT"][100].open_time_ms, bars["AAAUSDT"][110].open_time_ms
        in_gap = [e for e in res.funding if e.symbol == "BBBUSDT" and gap_start <= e.settlement_ms < gap_end]
        assert [e.settlement_ms - START_MS for e in in_gap] == [
            100 * MS_PER_HOUR + 5,
            104 * MS_PER_HOUR + 5,
            108 * MS_PER_HOUR + 5,
        ]
        assert in_gap[0].quality_flag == "ok", "the mark of bar 99 is known at the 100:00 settlement"
        assert [e.quality_flag for e in in_gap[1:]] == ["mark_missing", "mark_missing"], "older marks are stale"
        assert all(e.price == ds.data["BBBUSDT"].bars[59].close for e in in_gap[1:]), "fallback: the last kline close"


class TestForcedClose:
    def test_delisted_symbol_is_closed_at_its_last_traded_bar_with_double_slippage(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        bt, res, ds, bars = three
        (event,) = res.forced_closes
        last = ds.data["CCCUSDT"].bars[-1]
        assert event.symbol == "CCCUSDT" and event.reason == "delisted" and event.ts_ms == last.close_time_ms
        assert event.fill is not None and event.fill.fill_time_ms == last.close_time_ms and event.fill.side == "sell"
        raw = last.close * (1 - 2 * SLIP)
        assert event.fill.price == max(raw, last.low) and event.slippage_clamped == (raw < last.low)
        assert event.fill.fee_usd == (event.fill.quantity * event.fill.price * Decimal("0.0004")).quantize(
            Decimal("0.00000001")
        )
        assert event.fill.quantity == event.position_quantity > ZERO
        fills = read_jsonl(bt.out_dir / "fills.jsonl")
        forced = [f for f in fills if f["strategy_id"] == "forced_close"]
        assert len(forced) == 1 and forced[0]["symbol"] == "CCCUSDT" and forced[0]["reduce_only"] is True
        assert [e["symbol"] for e in read_jsonl(bt.out_dir / "forced_closes.jsonl")] == ["CCCUSDT"]
        audit = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "forced_close"]
        assert len(audit) == 1 and audit[0]["symbol"] == "CCCUSDT" and audit[0]["reason"] == "delisted"
        rows = [r for r in res.per_bar if r.symbol == "CCCUSDT"]
        assert rows[-1].close_time_ms == last.close_time_ms and rows[-1].position_quantity == ZERO
        assert not any(d.symbol == "CCCUSDT" and d.decision_time_ms >= last.close_time_ms for d in res.decisions)
        assert all(e.settlement_ms <= last.close_time_ms for e in res.funding if e.symbol == "CCCUSDT")
        metrics = res.compute_metrics()
        assert metrics["forced_closes"] == 1 and metrics["symbols_ended"] == ["CCCUSDT"]
        assert (
            metrics["per_symbol"]["CCCUSDT"]["closed_trades"] == 1
            and metrics["per_symbol"]["CCCUSDT"]["quantity"] == "0"
        )

    def test_active_symbol_whose_bars_stop_is_closed_as_data_ends(self, tmp_path: Path) -> None:
        aaa = walk("AAAUSDT", 120, seed=21)
        bbb = walk("BBBUSDT", 80, seed=22)  # an active symbol (no delisting) whose files simply stop: a rename
        ds = MarketDataSet.from_market_data(
            [market_of(aaa), market_of(bbb)], start_ms=aaa[0].open_time_ms, end_ms=aaa[-1].close_time_ms
        )
        bt, res = run_set(tmp_path, ds, trial_id="rename")
        (event,) = res.forced_closes
        assert event.symbol == "BBBUSDT" and event.reason == "data_ends" and event.ts_ms == bbb[-1].close_time_ms
        assert res.compute_metrics()["per_symbol"]["BBBUSDT"]["forced_close"]["reason"] == "data_ends"

    def test_no_forced_close_when_every_symbol_reaches_the_last_close(self, tmp_path: Path) -> None:
        ds, _ = three_symbol_set(n=150, ccc_bars=150)
        _, res = run_set(tmp_path, ds, trial_id="full")
        assert res.forced_closes == [] and res.compute_metrics()["symbols_ended"] == []


class TestIdentities:
    def test_pnl_identity_across_symbols_at_every_close(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        _, res, ds, _ = three
        initial = res.initial_equity_usd
        for p in res.equity:
            assert abs(
                (p.equity_usd - initial) - (p.realized_usd + p.unrealized_usd - p.fees_usd - p.funding_usd)
            ) <= Decimal("1e-9")
        totals = res.symbol_totals
        assert sum((t.realized_usd for t in totals.values()), ZERO) == res.equity[-1].realized_usd
        assert sum((t.fees_usd for t in totals.values()), ZERO) == res.equity[-1].fees_usd
        assert sum((t.funding_usd for t in totals.values()), ZERO) == res.equity[-1].funding_usd
        assert sum((t.unrealized_usd for t in totals.values()), ZERO) == res.equity[-1].unrealized_usd
        net = sum((t.net_usd for t in totals.values()), ZERO)
        assert abs(net - (res.equity[-1].equity_usd - initial)) <= Decimal("1e-9")
        metrics = res.compute_metrics()
        per = metrics["per_symbol"]
        assert isinstance(per, dict)
        assert sum((Decimal(str(v["net_pnl_usd"])) for v in per.values()), ZERO) == net
        assert sum((Decimal(str(v["funding_usd"])) for v in per.values()), ZERO) == Decimal(str(metrics["funding_usd"]))
        # per-symbol unrealised at that symbol's latest mark
        for s, t in totals.items():
            if t.quantity != ZERO:
                assert t.mark_price == ds.data[s].bars[-1].close

    def test_risk_engine_runs_once_per_close_on_portfolio_equity(self, tmp_path: Path) -> None:
        """A slide in every symbol: the daily-loss flatten fires once per close and closes every position."""
        bars = {
            s: random_walk_bars(
                100,
                seed=i,
                drift=-0.012,
                vol=0.001,
                start_price=1_000.0,
                start_ms=START_MS,
                symbol=s,
                volume=Decimal("50000"),
            )
            for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
        }
        ds = MarketDataSet.from_market_data(
            [market_of(b) for b in bars.values()], start_ms=START_MS, end_ms=bars["AAAUSDT"][-1].close_time_ms
        )
        bt, res = run_set(tmp_path, ds, trial_id="slide")
        flattens = [d for d in res.decisions if d.source == "risk_flatten"]
        assert flattens and all(d.approved for d in flattens)
        by_time: dict[int, list[str]] = {}
        for d in flattens:
            by_time.setdefault(d.decision_time_ms, []).append(d.symbol)
        assert all(symbols == ["AAAUSDT", "BBBUSDT"] for symbols in by_time.values()), "both symbols at the same close"
        actions = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "risk_action"]
        assert actions and all(a["symbols"] == ["AAAUSDT", "BBBUSDT"] for a in actions), "one action line per close"
        assert all(isinstance(a["state"], dict) and "per_symbol" in a["state"] for a in actions)
        assert res.extra["halted"] and res.compute_metrics()["risk_flatten_decisions"] == len(flattens)


class TestDeterminismAndLookAhead:
    def test_two_runs_are_byte_identical(self, tmp_path: Path) -> None:
        ds, _ = three_symbol_set(n=200, start_index=24)
        bt_a, res_a = run_set(tmp_path / "a", ds, trial_id="run-a", strategy="bos_choch", variant="leg_following")
        bt_b, res_b = run_set(tmp_path / "b", ds, trial_id="run-b", strategy="bos_choch", variant="leg_following")
        assert res_a.status == res_b.status == "completed" and res_a.fills
        for name in SET_RESULT_FILES:
            a, b = (bt_a.out_dir / name).read_bytes(), (bt_b.out_dir / name).read_bytes()
            assert a == b, name
        audit_a = [json.loads(ln) for ln in (bt_a.out_dir / "audit.jsonl").read_text().splitlines()]
        audit_b = [json.loads(ln) for ln in (bt_b.out_dir / "audit.jsonl").read_text().splitlines()]
        for ra, rb in zip(audit_a, audit_b, strict=True):
            ra.pop("session_id")
            rb.pop("session_id")
            assert ra == rb

    def test_shifting_one_symbols_future_changes_nothing_before_the_shift(self, tmp_path: Path) -> None:
        t_index = 150
        ds, bars = three_symbol_set(n=240, start_index=24, ccc_bars=240)
        _, full = run_set(tmp_path / "full", ds, trial_id="full", strategy="bos_choch", variant="leg_following")
        shuffled = shuffle_after(bars["AAAUSDT"], t_index, seed=5)
        assert [b.close for b in shuffled[t_index + 1 :]] != [b.close for b in bars["AAAUSDT"][t_index + 1 :]]
        other_ds = MarketDataSet.from_market_data(
            [market_of(shuffled), ds.data["BBBUSDT"], ds.data["CCCUSDT"]],
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            warmup_bars=ds.warmup_bars,
            listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
        )
        _, other = run_set(
            tmp_path / "other", other_ds, trial_id="other", strategy="bos_choch", variant="leg_following"
        )
        until = bars["AAAUSDT"][t_index].close_time_ms

        def prefix(r: PortfolioResult) -> tuple[object, ...]:
            return (
                [p for p in r.equity if p.close_time_ms <= until],
                [row for row in r.per_bar if row.close_time_ms <= until],
                [f for f in r.fills if f.fill.fill_time_ms <= until],
                [d for d in r.decisions if d.decision_time_ms <= until],
                [f for f in r.funding if f.settlement_ms <= until],
                [s for s in r.structure_events if s.close_time_ms <= until],
            )

        assert prefix(full) == prefix(other)
        assert full.equity[-1] != other.equity[-1], "the future really differed"
        assert full.fills, "the walk must trade"


class TestGoldenSingleSymbol:
    @pytest.mark.parametrize(("strategy", "variant"), [("buy_hold", "default"), ("bos_choch", "leg_following")])
    def test_one_symbol_set_matches_the_single_symbol_harness(
        self, tmp_path: Path, strategy: str, variant: str
    ) -> None:
        bars = random_walk_bars(400, seed=17, vol=0.006, volume=Decimal("5000"))
        md = synthetic_market(bars)  # BTCUSDT: the committed registry governs both runs
        single_spec = make_spec(bars, strategy=strategy, variant=variant, start_index=50, trial_id="single")
        with TrialRegistry(tmp_path / "single.db") as trials:
            single = Backtest(single_spec, md, artifacts_dir=tmp_path / "single", registry=trials)
            single_res = single.run()
        ds = MarketDataSet.from_market_data(
            [md], start_ms=single_spec.start_ms, end_ms=single_spec.end_ms, warmup_bars=50
        )
        set_spec_ = PortfolioRunSpec(
            strategy_config=single_spec.strategy_config,
            risk_limits=single_spec.risk_limits,
            sim_config=single_spec.sim_config,
            symbols=("BTCUSDT",),
            interval="1h",
            start_ms=single_spec.start_ms,
            end_ms=single_spec.end_ms,
            split="synthetic",
            warmup_bars=50,
            purpose="test",
            trial_id="as-set",
        )
        with TrialRegistry(tmp_path / "set.db") as trials:
            as_set = PortfolioBacktest(set_spec_, ds, artifacts_dir=tmp_path / "set", registry=trials)
            set_res = as_set.run()
        assert single_res.fills and set_res.status == "completed"
        for name in (
            "equity.csv",
            "per_bar.csv",
            "fills.jsonl",
            "funding.jsonl",
            "decisions.jsonl",
            "structure_events.jsonl",
            "rejected_excess.jsonl",
            "liquidations.jsonl",
        ):
            assert (single.out_dir / name).read_bytes() == (as_set.out_dir / name).read_bytes(), name
        a = [json.loads(ln) for ln in (single.out_dir / "audit.jsonl").read_text().splitlines()]
        b = [json.loads(ln) for ln in (as_set.out_dir / "audit.jsonl").read_text().splitlines()]
        for ra, rb in zip(a, b, strict=True):
            ra.pop("session_id")
            rb.pop("session_id")
            assert ra == rb
        single_metrics = json.loads((single.out_dir / "metrics.json").read_text())
        set_metrics = json.loads((as_set.out_dir / "metrics.json").read_text())
        for key in (
            "final_equity_usd",
            "fees_usd",
            "funding_usd",
            "fills",
            "max_drawdown_fraction",
            "decisions",
            "closed_trades",
        ):
            assert single_metrics[key] == set_metrics[key], key
        assert set_metrics["closes"] == single_metrics["bars"] == 350
        assert sorted(RESULT_FILES) == sorted(set(RESULT_FILES) & set(SET_RESULT_FILES))


class TestTrialRecordAndLock:
    def test_trial_record_and_artifacts(
        self, three: tuple[PortfolioBacktest, PortfolioResult, MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        bt, res, ds, _ = three
        for name in SET_RESULT_FILES:
            assert (bt.out_dir / name).is_file(), name
        trial = json.loads((bt.out_dir / "trial.json").read_text())
        assert trial["symbol"] == "AAAUSDT+BBBUSDT+CCCUSDT" and trial["status"] == "completed"
        assert trial["data_manifest_hash"] == ds.data_set_manifest_hash and len(trial["data_manifest_hash"]) == 64
        notes = trial["notes"]
        assert notes["run_kind"] == "symbol_set" and notes["symbols"] == list(ds.symbols)
        assert notes["per_symbol_data_manifest_hash"] == dict(ds.per_symbol_manifest_hash)
        assert notes["data_set_manifest_hash"] == ds.data_set_manifest_hash and notes["screen_rule_id"] is None
        assert trial["reads_validation"] is False and trial["metrics"]["closes"] == 216
        assert trial["metrics"]["per_symbol"]["CCCUSDT"]["forced_close"]["reason"] == "delisted"
        with TrialRegistry(bt.registry_path if bt.registry is None else Path(str(bt.registry.path))) as registry:
            row = registry.get("three")
            assert row is not None and row.symbol == trial["symbol"] and row.notes["symbol_count"] == 3
            assert registry.count("H1") == 0 and registry.count("H1", all_splits=True) == 1
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["run_kind"] == "symbol_set" and config["symbols"] == list(ds.symbols)
        assert config["forced_close"]["slippage_multiplier"] == "2"
        quality = json.loads((bt.out_dir / "data_quality.json").read_text())
        assert quality["symbols_ending_early"] == ["CCCUSDT"] and quality["per_symbol"]["BBBUSDT"][
            "funding_interval_hours"
        ] == [4]
        with (bt.out_dir / "per_bar.csv").open() as fh:
            rows = list(csv.DictReader(fh))
        assert {r["symbol"] for r in rows} == set(ds.symbols) and list(rows[0]) == [
            "close_time_ms",
            "symbol",
            "strategy_id",
            "regime",
            "target_direction",
            "position_quantity",
            "equity_usd",
            "close_usd",
        ]

    def test_large_sets_are_labelled_by_count(self) -> None:
        cfg = load_strategy("buy_hold")
        spec = PortfolioRunSpec(
            cfg,
            load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
            SimConfig(),
            tuple(f"S{i}USDT" for i in range(9)),
            "1h",
            0,
            1,
        )
        assert spec.symbol_label == "set[9]" and spec.symbols[0] == "S0USDT"
        small = PortfolioRunSpec(cfg, spec.risk_limits, SimConfig(), ("B", "A", "A"), "1h", 0, 1)
        assert small.symbols == ("A", "B") and small.symbol_label == "A+B"
        with pytest.raises(HarnessError):
            PortfolioRunSpec(cfg, spec.risk_limits, SimConfig(), (), "1h", 0, 1)

    def test_window_touching_the_test_split_is_refused_without_unlock(self, tmp_path: Path) -> None:
        june = parse_utc("2025-06-01")
        bars = {
            s: random_walk_bars(50, seed=i, start_ms=june - 10 * MS_PER_HOUR, symbol=s, volume=Decimal("5000"))
            for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
        }
        ds = MarketDataSet.from_market_data(
            [market_of(b) for b in bars.values()],
            start_ms=june - 10 * MS_PER_HOUR,
            end_ms=bars["AAAUSDT"][-1].close_time_ms,
        )
        reg = registry_of(tmp_path, ds)
        # Moved at E-60 from the default family H1 to the undecided test family: the window starts ten hours before
        # the test split, so it reads the validation split too, and under a decided family the family guard, which
        # runs first, refuses that read before the test-split lock is asked. The subject is the lock without unlock.
        # Moved at E-61: the bare id ``HX`` has no document, and a validation read with no frozen governing document
        # is refused by the same family guard (pinned first); the test family's frozen document lets the window
        # through to the lock, which is what refuses it.
        spec = set_spec(ds, reg, trial_id="locked", hypothesis_id=UNDECIDED_ID)
        with TrialRegistry(tmp_path / "trials.db") as trials:
            bare = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=trials)
            assert bare.reads_validation()
            with pytest.raises(UnfrozenPreregistrationError, match="HYPOTHESIS_HX.md does not exist"):
                bare.run()
            bt = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path, registry=trials, hypothesis_path=undecided_document(tmp_path / "hx")
            )
            assert bt.reads_validation()
            with pytest.raises(LockedTestSplitError, match="locked"):
                bt.run()
            # under H1 the same window is refused one guard earlier, and as surely
            decided = PortfolioBacktest(
                set_spec(ds, reg, trial_id="decided"), ds, artifacts_dir=tmp_path, registry=trials
            )
            with pytest.raises(DecidedFamilyError, match="family H1 is decided FAIL"):
                decided.run()
            assert trials.count_all(all_splits=True) == 0, "a refused trial is never registered"
        assert not bt.out_dir.exists() and not decided.out_dir.exists()

    def test_data_must_match_the_spec(self, tmp_path: Path) -> None:
        ds, _ = three_symbol_set(n=60)
        reg = registry_of(tmp_path, ds)
        spec = PortfolioRunSpec(
            load_strategy("buy_hold"),
            load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
            SimConfig(),
            ("AAAUSDT",),
            "1h",
            ds.start_ms,
            ds.end_ms,
            registry=reg,
        )
        with pytest.raises(HarnessError, match="do not match"):
            PortfolioBacktest(spec, ds, artifacts_dir=tmp_path)


class TestDecisionSourceHook:
    def test_a_custom_source_plugs_into_the_loop(self, tmp_path: Path) -> None:
        """The E-44 seam: a source that sees the CloseView and answers per symbol (here: long AAA only, from bar 5)."""
        ds, bars = three_symbol_set(n=80, ccc_bars=80)

        class LongAaa:
            strategy_id = "custom/long_aaa"

            def __init__(self) -> None:
                self.views: list[CloseView] = []
                self.allocator = Allocator(Decimal(500))

            def on_close(self, view: CloseView) -> Mapping[str, SymbolDecision]:
                self.views.append(view)
                out: dict[str, SymbolDecision] = {}
                for symbol in view.bars:
                    if symbol == "AAAUSDT" and len(self.views) > 5:
                        position = view.positions[symbol]
                        intents: tuple[OrderIntent, ...] = ()
                        if position.is_flat:
                            intents = (
                                OrderIntent(
                                    view.close_time_ms,
                                    symbol,
                                    self.strategy_id,
                                    "buy",
                                    Decimal(500),
                                    False,
                                    "market",
                                    None,
                                ),
                            )
                        out[symbol] = SymbolDecision("long", intents)
                    else:
                        out[symbol] = SymbolDecision("flat")
                return out

            def state_dict(self) -> dict[str, object]:
                return {"views": len(self.views)}

        source = LongAaa()
        reg = registry_of(tmp_path, ds)
        spec = set_spec(ds, reg, trial_id="hook")
        with TrialRegistry(tmp_path / "trials.db") as trials:
            bt = PortfolioBacktest(
                spec, ds, artifacts_dir=tmp_path / "art", registry=trials, decision_source=source, keep_per_bar=True
            )
            res = bt.run()
        assert bt.strategy_id == "custom/long_aaa" and len(source.views) == 80
        assert all(v.close_time_ms == t for v, t in zip(source.views, ds.closes, strict=True))
        assert all(set(v.positions) == set(ds.symbols) and v.ended == frozenset() for v in source.views)
        assert {f.fill.symbol for f in res.fills} == {"AAAUSDT"} and len(res.fills) == 1
        assert {r.target_direction for r in res.per_bar if r.symbol == "BBBUSDT"} == {"flat"}
        assert res.compute_metrics()["per_symbol"]["AAAUSDT"]["long_bars"] > 0
        assert json.loads((bt.out_dir / "trial.json").read_text())["notes"]["strategy_id"] == "custom/long_aaa"

    def test_per_symbol_source_validation_and_view_invariants(self, tmp_path: Path) -> None:
        cfg = load_strategy("buy_hold")
        a = build_strategy(cfg, "AAAUSDT")
        with pytest.raises(HarnessError, match="filed under"):
            PerSymbolStrategies({"BBBUSDT": a}, Allocator(Decimal(100)))
        with pytest.raises(HarnessError, match="same strategy"):
            PerSymbolStrategies(
                {"AAAUSDT": a, "BBBUSDT": build_strategy(load_strategy("flat"), "BBBUSDT")}, Allocator(Decimal(100))
            )
        bar = walk("AAAUSDT", 2, seed=1)
        with pytest.raises(ValueError, match="look-ahead"):
            CloseView(
                bar[0].close_time_ms,
                True,
                {"AAAUSDT": bar[0]},
                {},
                {},
                {},
                Decimal(1),
                {"AAAUSDT": bar[1]},
                frozenset(),
            )
        with pytest.raises(ValueError, match="filed under"):
            CloseView(bar[0].close_time_ms, True, {"BBBUSDT": bar[0]}, {}, {}, {}, Decimal(1), {}, frozenset())

    def test_scripted_strategies_per_symbol(self, tmp_path: Path) -> None:
        """Different scripts per symbol through the per-symbol source: a reversal in one, nothing in another."""
        ds, bars = three_symbol_set(n=60, ccc_bars=60, gap_at=None)
        strategies = {
            "AAAUSDT": ScriptedStrategy("AAAUSDT", {3: "long", 20: "short", 40: "flat"}),
            "BBBUSDT": ScriptedStrategy("BBBUSDT", {}),
            "CCCUSDT": ScriptedStrategy("CCCUSDT", {10: "short"}),
        }
        _, res = run_set(tmp_path, ds, trial_id="scripted", strategy="flat", strategies=strategies)
        aaa = [f.fill for f in res.fills if f.fill.symbol == "AAAUSDT"]
        assert [f.side for f in aaa] == ["buy", "sell", "sell", "buy"], "open, reversal (close + open), close"
        assert [f.fill_time_ms for f in aaa] == [bars["AAAUSDT"][i].open_time_ms for i in (4, 21, 21, 41)]
        assert not any(f.fill.symbol == "BBBUSDT" for f in res.fills)
        ccc = [f.fill for f in res.fills if f.fill.symbol == "CCCUSDT"]
        assert len(ccc) == 1 and ccc[0].side == "sell" and ccc[0].fill_time_ms == bars["CCCUSDT"][10 + 1].open_time_ms
        assert res.compute_metrics()["closed_trades"] == 2
