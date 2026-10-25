"""E-45 Phase-2 envelope, part 4: the venue — the cross-margin liquidation check and the per-symbol step sizes.

The maintenance margin of a cross-margined USDT account is the sum over every open position and the check compares
the whole account's equity at the marks with it (every position liquidated on a breach); with one position the rule is
the Phase-1 per-symbol check to the digit (the single-symbol goldens of ``tests/test_portfolio_harness.py`` pin the
harness side). Quantities are rounded down to the symbol's exchange step size when the harness hands one in.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import PortfolioRunSpec
from cts.backtest.result import liquidation_to_dict, read_jsonl
from cts.config.loader import load_risk_limits
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar
from cts.data.binance_vision import Dataset
from cts.data.symbol_universe import build_universe, write_universe_csv
from cts.execution.sim import SimConfig, SimulatedExchange, SimulationError
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from tests.carry_fixtures import CARRY_SYMBOLS, carry_set
from tests.harness_helpers import make_spec
from tests.portfolio_helpers import market_of, write_bars, write_funding, write_registry
from tests.risk_helpers import intent, market
from tests.synthetic import START_MS, make_bar, random_walk_bars
from tests.test_portfolio_harness import run_set
from tests.venue_helpers import Venue, make_venue

D = Decimal
ROOT = Path(__file__).resolve().parent.parent
BTC, ETH = "BTCUSDT", "ETHUSDT"


DEEP_QUOTE_VOLUME = D("500000000")


def _bar(i: int, symbol: str, price: float, *, qv: Decimal = DEEP_QUOTE_VOLUME) -> Bar:
    return make_bar(i, price, price * 1.01, price * 0.99, price, symbol=symbol, volume=qv / D(str(price)))


def _open_two(venue: Venue, notional: str = "700") -> tuple[Bar, Bar]:
    """Long BTC and long ETH (``notional`` each) filled at bar 1; returns the two bar-1 bars."""
    b0, e0 = _bar(0, BTC, 50_000.0), _bar(0, ETH, 2_000.0)
    venue.engine.on_close(venue.book, b0.close_time_ms, (b0, e0))
    for bar in (b0, e0):
        decision = venue.engine.evaluate(intent(bar, "buy", notional, symbol=bar.symbol), venue.book, market(bar))
        assert decision.approved, decision.reasons
        venue.oms.submit(decision)
    b1, e1 = _bar(1, BTC, 50_000.0), _bar(1, ETH, 2_000.0)
    venue.sim.on_bar_open(b1)
    venue.sim.on_bar_open(e1)
    return b1, e1


class TestCrossMargin:
    def test_the_sum_of_maintenance_margins_liquidates_every_position(self, tmp_path: Path) -> None:
        # equity ≈ 1,500 after fees; 700 USD per position: a 0.8 maintenance rate gives 560 per position (< 1,500,
        # no per-symbol liquidation) but 1,120 in total ... still below; 1.1 gives 770 each → 1,540 > 1,500: a breach
        # of the cross-margined account that no per-symbol check would see
        cfg = SimConfig(maintenance_margin_rate=D("1.1"), initial_equity_usd=D(1_500))
        venue = make_venue(tmp_path, config=cfg)
        b1, e1 = _open_two(venue)
        assert venue.sim.on_bar_close(b1, b1, check_liquidation=False) is None
        assert venue.sim.on_bar_close(e1, e1, check_liquidation=False) is None
        marks = {BTC: venue.sim.mark_close_for(b1, b1), ETH: venue.sim.mark_close_for(e1, e1)}
        per_symbol_equity = venue.book.equity_usd
        event = venue.sim.check_liquidation(b1.close_time_ms, marks, bar_open_time_ms=b1.open_time_ms)
        assert event is not None and [leg.symbol for leg in event.legs] == [BTC, ETH]
        assert event.maintenance_margin_usd == sum((leg.maintenance_margin_usd for leg in event.legs), D(0))
        assert all(leg.maintenance_margin_usd < per_symbol_equity for leg in event.legs), (
            "neither position alone reaches the account's equity: only the aggregated check liquidates"
        )
        assert event.equity_before_usd <= event.maintenance_margin_usd
        assert [f.symbol for f in event.fills] == [BTC, ETH] and all(f.is_liquidation for f in event.fills)
        assert all(f.client_order_id == f"liq-{b1.close_time_ms}-{f.symbol}" for f in event.fills)
        assert venue.book.position(BTC).is_flat and venue.book.position(ETH).is_flat
        assert venue.sim.stats.liquidations == 1 and venue.sim.stats.fills == 4
        assert event.mark_price == event.legs[0].mark_price and event.price_source == "mark"
        venue.book.assert_identity()
        assert venue.oms.reconcile(venue.sim.snapshot(), venue.book).consistent
        record = liquidation_to_dict(event)
        assert [leg["symbol"] for leg in record["legs"]] == [BTC, ETH]  # type: ignore[index]
        assert record["maintenance_margin_usd"] == str(event.maintenance_margin_usd)

    def test_the_other_positions_mark_is_the_latest_known_when_it_did_not_close(self, tmp_path: Path) -> None:
        cfg = SimConfig(maintenance_margin_rate=D("1.1"), initial_equity_usd=D(1_500))
        venue = make_venue(tmp_path, config=cfg)
        b1, e1 = _open_two(venue)
        venue.sim.on_bar_close(b1, b1, check_liquidation=False)
        venue.sim.on_bar_close(e1, e1, check_liquidation=False)
        b2 = _bar(2, BTC, 50_000.0)  # ETH has no bar at this close: its latest kline close values it
        venue.sim.on_bar_close(b2, b2, check_liquidation=False)
        event = venue.sim.check_liquidation(
            b2.close_time_ms, {BTC: venue.sim.mark_close_for(b2, b2)}, bar_open_time_ms=b2.open_time_ms
        )
        assert event is not None and [leg.price_source for leg in event.legs] == ["mark", "latest_close"]
        assert event.legs[1].mark_price == e1.close

    def test_one_position_is_the_phase1_rule_to_the_digit(self, tmp_path: Path) -> None:
        cfg = SimConfig(maintenance_margin_rate=D("2.5"))  # the absurd tier of the Phase-1 test
        a, b = make_venue(tmp_path / "a", config=cfg), make_venue(tmp_path / "b", config=cfg)
        bars = [_bar(0, BTC, 50_000.0), _bar(1, BTC, 50_000.0)]
        mark = make_bar(1, 49_900, 49_950, 49_850, 49_900, volume=D(0))
        for venue in (a, b):
            venue.on_bar(bars[0])
            venue.order(bars[0], "buy")
            venue.sim.on_bar_open(bars[1])
        per_symbol = a.sim.on_bar_close(bars[1], mark)  # the Phase-1 path (single-symbol harness)
        assert b.sim.on_bar_close(bars[1], mark, check_liquidation=False) is None
        aggregated = b.sim.check_liquidation(
            bars[1].close_time_ms, {BTC: b.sim.mark_close_for(bars[1], mark)}, bar_open_time_ms=bars[1].open_time_ms
        )
        assert per_symbol is not None and aggregated is not None
        assert liquidation_to_dict(per_symbol) == liquidation_to_dict(aggregated)
        assert per_symbol == aggregated and a.book.equity_usd == b.book.equity_usd
        assert a.sim.stats.fills_log[-1] == b.sim.stats.fills_log[-1]
        assert (
            per_symbol.legs[0].symbol == BTC
            and per_symbol.legs[0].maintenance_margin_usd == per_symbol.maintenance_margin_usd
        )

    def test_no_breach_no_event_and_an_unmarked_position_is_a_bug(self, tmp_path: Path) -> None:
        venue = make_venue(tmp_path, config=SimConfig(initial_equity_usd=D(1_500)))
        b1, e1 = _open_two(venue)
        venue.sim.on_bar_close(b1, b1, check_liquidation=False)
        venue.sim.on_bar_close(e1, e1, check_liquidation=False)
        marks = {BTC: venue.sim.mark_close_for(b1, b1), ETH: venue.sim.mark_close_for(e1, e1)}
        assert venue.sim.check_liquidation(b1.close_time_ms, marks, bar_open_time_ms=b1.open_time_ms) is None
        assert venue.sim.check_liquidation(b1.close_time_ms, {}, bar_open_time_ms=b1.open_time_ms) is None
        fresh = make_venue(tmp_path / "fresh", config=SimConfig(initial_equity_usd=D(1_500)))
        assert fresh.sim.check_liquidation(0, {}, bar_open_time_ms=0) is None, "no position: nothing to check"

    def test_harness_liquidates_the_whole_account_once(self, tmp_path: Path) -> None:
        bars = {
            s: random_walk_bars(
                60, seed=i, vol=0.001, start_price=1_000.0, start_ms=START_MS, symbol=s, volume=D(50000)
            )
            for i, s in enumerate(("AAAUSDT", "BBBUSDT"))
        }
        ds = MarketDataSet.from_market_data(
            [market_of(b) for b in bars.values()], start_ms=START_MS, end_ms=bars["AAAUSDT"][-1].close_time_ms
        )
        # buy_hold: 1,000 USD in each symbol on 2,000 of equity; a 1.1 maintenance rate: 1,100 per position is below
        # the equity, 2,200 in total is not → one cross-margin liquidation of both at the close after the fills
        bt, res = run_set(tmp_path, ds, trial_id="cross", sim_config=SimConfig(maintenance_margin_rate=D("1.1")))
        assert res.status == "completed" and res.liquidations
        # buy_hold re-enters after every liquidation, so the account is liquidated again and again; each event is
        # one cross-margin event over both positions (never a per-symbol one)
        assert all(
            [leg.symbol for leg in e.legs] == ["AAAUSDT", "BBBUSDT"] and len(e.fills) == 2 for e in res.liquidations
        )
        event = res.liquidations[0]
        first_fill = min(f.fill.fill_time_ms for f in res.fills if not f.fill.is_liquidation)
        assert event.ts_ms == first_fill + MS_PER_HOUR - 1, "at the close of the fill bar"
        at_event = [r for r in res.per_bar if r.close_time_ms == event.ts_ms]
        assert len(at_event) == 2 and all(r.position_quantity == 0 for r in at_event)
        logged = read_jsonl(bt.out_dir / "liquidations.jsonl")
        assert len(logged) == len(res.liquidations)
        assert [leg["symbol"] for leg in logged[0]["legs"]] == ["AAAUSDT", "BBBUSDT"]
        metrics = res.compute_metrics()
        assert metrics["liquidations"] == len(res.liquidations)
        assert metrics["per_symbol"]["AAAUSDT"]["liquidations"] == metrics["per_symbol"]["BBBUSDT"]["liquidations"]
        assert metrics["per_symbol"]["AAAUSDT"]["liquidations"] == len(res.liquidations)
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["liquidation_check"] == "cross_margin_once_per_close"


class TestStepSizes:
    def test_quantities_round_down_to_the_symbols_step_and_default_otherwise(self, tmp_path: Path) -> None:
        venue = make_venue(tmp_path, config=SimConfig(initial_equity_usd=D(5_000)))
        venue.sim.quantity_steps[BTC] = D("0.001")  # ETH keeps the config's 1e-8
        assert venue.sim.quantity_step_for(BTC) == D("0.001") and venue.sim.quantity_step_for(ETH) == D("0.00000001")
        b1, e1 = _open_two(venue, "700")
        btc = venue.book.position(BTC).quantity
        eth = venue.book.position(ETH).quantity
        assert btc == btc.quantize(D("0.001")) and btc * (D(50_000) * D("1.0002")) < D(700)
        assert eth != eth.quantize(D("0.001")), "ETH's quantity has the fine default step"
        assert btc == (D(700) / (D(50_000) * D("1.0002"))).quantize(D("0.001"), rounding="ROUND_DOWN")
        # a reduce-only close of the whole position is exact whatever the step
        venue.sim.on_bar_close(b1, b1, check_liquidation=False)
        venue.sim.on_bar_close(e1, e1, check_liquidation=False)
        close = venue.engine.evaluate(
            intent(b1, "sell", str(btc * b1.close), reduce_only=True, symbol=BTC), venue.book, market(b1)
        )
        assert close.approved
        venue.oms.submit(close)
        venue.sim.on_bar_open(_bar(2, BTC, 50_000.0))
        assert venue.book.position(BTC).is_flat
        with pytest.raises(SimulationError):
            SimulatedExchange(SimConfig(), venue.book, venue.oms, quantity_steps={BTC: D(0)})

    def test_spec_validates_and_records_the_steps(self) -> None:
        bars = random_walk_bars(30, seed=3)
        single = make_spec(bars, strategy="buy_hold", variant="default", start_index=5, trial_id="x")
        spec = PortfolioRunSpec(
            strategy_config=single.strategy_config,
            risk_limits=single.risk_limits,
            sim_config=single.sim_config,
            symbols=("BTCUSDT", "ETHUSDT"),
            interval="1h",
            start_ms=single.start_ms,
            end_ms=single.end_ms,
            quantity_step={"BTCUSDT": D("0.001")},
        )
        record = spec.config_record()
        assert record["quantity_step"] == {"BTCUSDT": "0.001"} and record["quantity_step_default"] == "0.00000001"
        with pytest.raises(Exception, match="not in the set"):
            dataclasses.replace(spec, quantity_step={"ZZZUSDT": D(1)})
        with pytest.raises(Exception, match="positive Decimal"):
            dataclasses.replace(spec, quantity_step={"BTCUSDT": D(-1)})

    def test_cli_reads_the_universe_step_sizes_only_when_asked(self, tmp_path: Path) -> None:
        ds, _ = carry_set(days=85, start_day=70, hhh_end_day=85)
        data_dir = tmp_path / "data"
        for symbol, md in ds.data.items():
            write_bars(data_dir, md.bars)
            write_bars(data_dir, md.bars, dataset=Dataset.MARK_PRICE_KLINES)
            hours = next(h for s, _, _, h, _ in CARRY_SYMBOLS if s == symbol)
            write_funding(data_dir, symbol, md.funding, hours)
        registry = tmp_path / "registry.csv"
        write_registry(registry, {s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()})
        listing = tmp_path / "symbols.txt"
        listing.write_text("\n".join(ds.symbols) + "\n", encoding="utf-8")
        # a universe file with a step size of 1 for every fixture symbol but DDDUSDT (no exchangeInfo row)
        months = {s: {"2020-01": 1, "2020-04": 1} for s in ds.symbols}
        rows, _ = build_universe(months, months, listing_date="2020-05-01", exchange_info=None)
        rows = [
            dataclasses.replace(r, step_size=None if r.symbol == "DDDUSDT" else D(1), min_notional=D(5)) for r in rows
        ]
        universe = write_universe_csv(tmp_path / "universe.csv", rows, {"listing_date": "2020-05-01"})
        risk = tmp_path / "risk.yaml"
        risk.write_text(
            "limits:\n  max_position_notional_usd: 10000\n  max_order_notional_usd: 10000\n"
            "  min_order_notional_usd: 10\n"
            "  max_leverage: 1.0\n  max_daily_loss_pct: 50.0\n  drawdown_halt_pct: 50.0\n  max_funding_rate_abs: 0.01\n"
            "  max_realized_vol_multiple: 100.0\n  stale_bar_intervals: 2\n",
            encoding="utf-8",
        )
        common = [
            "--strategy",
            "market_ew",
            "--symbols-file",
            str(listing),
            "--symbol-registry",
            str(registry),
            "--universe",
            str(universe),
            "--start",
            str(ds.start_ms),
            "--end",
            str(ds.end_ms),
            "--warmup-bars",
            str(ds.warmup_bars),
            "--data-dir",
            str(data_dir),
            "--artifacts-dir",
            str(tmp_path / "art"),
            "--registry",
            str(tmp_path / "trials.db"),
            "--risk-config",
            str(risk),
            "--execution-config",
            str(ROOT / "config" / "execution" / "h3_research.yaml"),
            "--hypothesis-id",
            "H3-dev",
            "--purpose",
            "integration",
            "--quiet",
        ]
        assert cli.main([*common, "--trial-id", "plain"]) == 0
        assert cli.main([*common, "--trial-id", "steps", "--exchange-step-sizes"]) == 0
        plain = json.loads((tmp_path / "art" / "runs" / "plain" / "config.json").read_text())
        steps = json.loads((tmp_path / "art" / "runs" / "steps" / "config.json").read_text())
        assert plain["quantity_step"] == {} and plain["notes"]["exchange_step_sizes"] is False
        assert steps["notes"]["exchange_step_sizes"] is True
        assert steps["quantity_step"] == {s: "1" for s in ds.symbols if s != "DDDUSDT"}
        assert steps["quantity_step_default"] == "0.00000001"
        fills = read_jsonl(tmp_path / "art" / "runs" / "steps" / "fills.jsonl")
        assert fills and all(
            D(f["quantity"]) == D(f["quantity"]).to_integral_value() for f in fills if f["symbol"] != "DDDUSDT"
        )
        plain_fills = read_jsonl(tmp_path / "art" / "runs" / "plain" / "fills.jsonl")
        assert any(D(f["quantity"]) != D(f["quantity"]).to_integral_value() for f in plain_fills)
        assert load_risk_limits(DEFAULT_RISK_CONFIG_PATH).phase2_keys_set == ()
