"""E-44 item 5: the H3 strategies through the symbol-set harness on the synthetic carry fixture.

Ordering (reduce-only first), daily decisions only, dollar neutrality of the fills, min-notional skips,
determinism (byte-identical reruns), look-ahead (a shifted future changes nothing before the shift), the
baselines, and the CLI on a silver store built from the fixture. The E-43 golden check and its look-ahead
tests live in ``tests/test_portfolio_harness.py`` and run unchanged. E-51 adds the H4 strategies on the same
fixture: the legs re-derived from the raw bars, a golden run, determinism, look-ahead on the bars alone.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import SET_RESULT_FILES, PortfolioBacktest, PortfolioResult, PortfolioRunSpec
from cts.backtest.result import read_jsonl
from cts.config.loader import RiskLimits, StrategyConfig
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar
from cts.data.binance_vision import Dataset
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.sim import SimConfig
from cts.strategies.carry import leg_size
from cts.strategies.portfolio import day_start_ms
from cts.validation.families import GoverningPaths, governing_paths
from cts.validation.registry import TrialRegistry
from tests.carry_fixtures import CARRY_SYMBOLS, DAY0_MS, carry_set, hourly_bars_with_daily_volume, market, settlements
from tests.h5_helpers import draft_h5_document
from tests.portfolio_helpers import write_bars, write_funding, write_registry
from tests.synthetic import shuffle_after

D = Decimal
H = MS_PER_HOUR
ROOT = Path(__file__).resolve().parent.parent
H3_DEV_RISK = ROOT / "config" / "risk" / "h3_dev.yaml"
H3_EXECUTION = ROOT / "config" / "execution" / "h3_research.yaml"
UNIVERSE = {"top_n": 6, "trailing_days": 30, "min_history_days": 60, "min_window_obs": 20}
TEST_SIZING = {
    "gross_fraction": 1.0,
    "vol_target": {"enabled": True, "sigma_target_annual": 0.5, "lookback_days": 5, "warmup_gross_fraction": 0},
    "min_notional_default_usd": 5,
}


def h3_test_limits() -> RiskLimits:
    """Limits sized for a 10,000 USD book of a few names (the Phase-1 file refuses 2,500 USD legs: see §10)."""
    return RiskLimits.from_mapping(
        {
            "limits": {
                "max_position_notional_usd": 10_000,
                "max_order_notional_usd": 10_000,
                "min_order_notional_usd": 10,
                "max_leverage": 1.0,
                "max_daily_loss_pct": 50.0,
                "drawdown_halt_pct": 50.0,
                "max_funding_rate_abs": 0.01,
                "max_realized_vol_multiple": 100.0,
                "stale_bar_intervals": 2,
            }
        }
    )


def strategy_config(name: str, **overrides: object) -> StrategyConfig:
    params: dict[str, object] = {"interval": "1h", "decision_hour_utc": 0, "universe": UNIVERSE, "sizing": TEST_SIZING}
    if name.startswith("rank_carry"):
        params["signal"] = {"lookback_days": 3}
        params["legs"] = {"entry_quantile": 0.34, "exit_quantile": 0.5 if name.endswith("buffered") else 0.34}
    if name.startswith("rank_momentum") or name == "naive_momentum":
        params["signal"] = {"lookback_days": 21, "skip_days": 1}  # E-51: the proposal's 21-1 placeholder
    if name.startswith("rank_momentum"):
        params["legs"] = {"entry_quantile": 0.34, "exit_quantile": 0.5 if name.endswith("buffered") else 0.34}
    if name.startswith("tsm_vol_scaled") or name == "naive_tsm":
        params["signal"] = {"lookback_days": 21, "skip_days": 1}  # E-54: H4's signal, docs/decisions/h5_proposal.md §3
    if name.startswith("tsm_vol_scaled"):
        params["volatility"] = {"lookback_days": 30, "annualisation_days": 365}
    if name == "tsm_vol_scaled_banded":
        params["band"] = {"z": 0.5}
    if name in ("market_ew", "btc_buy_hold", "flat"):
        params["sizing"] = {**TEST_SIZING, "vol_target": {"enabled": False}}
    params.update(overrides)
    return StrategyConfig.from_mapping({"strategy": name, "variant": "default", "params": params})


def run(
    tmp_path: Path,
    ds: MarketDataSet,
    name: str,
    *,
    trial_id: str = "carry",
    min_notional: Mapping[str, Decimal] | None = None,
    **overrides: object,
) -> tuple[PortfolioBacktest, PortfolioResult]:
    registry = write_registry(
        tmp_path / "registry.csv", {s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()}
    )
    spec = PortfolioRunSpec(
        strategy_config=strategy_config(name, **overrides),
        risk_limits=h3_test_limits(),
        sim_config=SimConfig(initial_equity_usd=D(10_000)),
        symbols=ds.symbols,
        interval="1h",
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        split="synthetic",
        warmup_bars=ds.warmup_bars,
        purpose="test",
        trial_id=trial_id,
        registry=registry,
        min_notional_usd=dict(min_notional or {}),
    )
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, keep_per_bar=True)
        return bt, bt.run()


@pytest.fixture(scope="module")
def fixture_set() -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    return carry_set()


@pytest.fixture(scope="module")
def rank_run(
    tmp_path_factory: pytest.TempPathFactory, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
) -> tuple[PortfolioBacktest, PortfolioResult]:
    bt, res = run(tmp_path_factory.mktemp("rank"), fixture_set[0], "rank_carry")
    assert res.status == "completed" and res.fills
    return bt, res


def _is_decision_close(ts: int) -> bool:
    return (ts + 1) % MS_PER_DAY == H


class TestRankCarryRun:
    def test_decisions_only_at_the_decision_close_and_reduce_only_first(
        self, rank_run: tuple[PortfolioBacktest, PortfolioResult]
    ) -> None:
        bt, res = rank_run
        strategy_decisions = [d for d in res.decisions if d.source == "strategy"]
        assert strategy_decisions and all(_is_decision_close(d.decision_time_ms) for d in strategy_decisions)
        by_close: dict[int, list[bool]] = {}
        for d in strategy_decisions:
            by_close.setdefault(d.decision_time_ms, []).append(d.reduce_only)
        for flags in by_close.values():
            first_open = flags.index(False) if False in flags else len(flags)
            assert all(not f for f in flags[first_open:]), "every reduce-only intent precedes every opening one"
        assert any(True in flags and False in flags for flags in by_close.values()), "some day rebalances both ways"
        # the decision log order is the allocator's order: the same ordering in decisions.jsonl
        logged = read_jsonl(bt.out_dir / "decisions.jsonl")
        assert [(d["decision_time_ms"], d["symbol"], d["reduce_only"]) for d in logged] == [
            (d.decision_time_ms, d.symbol, d.reduce_only) for d in res.decisions
        ]

    def test_fills_are_dollar_neutral_within_the_legs(
        self, rank_run: tuple[PortfolioBacktest, PortfolioResult]
    ) -> None:
        _, res = rank_run
        first_day = min(f.fill.fill_time_ms for f in res.fills)
        opening = [f for f in res.fills if f.fill.fill_time_ms == first_day and not f.reduce_only]
        buys = sum((f.filled_notional_usd for f in opening if f.fill.side == "buy"), ZERO)
        sells = sum((f.filled_notional_usd for f in opening if f.fill.side == "sell"), ZERO)
        assert buys > 0 and sells > 0
        assert abs(buys - sells) / (buys + sells) < D("0.001"), "equal gross per leg up to slippage and rounding"
        assert len({f.fill.symbol for f in opening if f.fill.side == "buy"}) == 2
        assert len({f.fill.symbol for f in opening if f.fill.side == "sell"}) == 2
        strategy_fills = [f for f in res.fills if f.strategy_id != "forced_close"]
        assert all(f.fill.fill_time_ms % MS_PER_DAY == H for f in strategy_fills), "fills at the 01:00 open"

    def test_allocations_file_metrics_and_labels(self, rank_run: tuple[PortfolioBacktest, PortfolioResult]) -> None:
        bt, res = rank_run
        assert "allocations.jsonl" in SET_RESULT_FILES
        allocations = read_jsonl(bt.out_dir / "allocations.jsonl")
        assert allocations == res.allocations and len(allocations) == 110, "one plan per day, warm-up included"
        in_window = [a for a in allocations if a["in_window"]]
        assert len(in_window) == 40 and all(a["vol_warm"] for a in in_window)
        assert all(a["names_long"] == 2 and a["names_short"] == 2 for a in in_window)
        assert all(isinstance(a["short_leg"], list) and isinstance(a["universe"], list) for a in in_window)
        assert "signal_per_day" in in_window[0] and "settlements_in_window" in in_window[0]
        metrics = res.compute_metrics()
        alloc = metrics["allocation"]
        assert isinstance(alloc, dict) and alloc["decision_days"] == 40 and alloc["names_long_mean"] == "2"
        assert D(str(alloc["scale_mean"])) <= 1 and alloc["vol_warm_decisions"] == 40
        assert metrics["funding_paid_usd"] is not None and metrics["funding_received_usd"] is not None
        paid, received = D(str(metrics["funding_paid_usd"])), D(str(metrics["funding_received_usd"]))
        assert paid - received == D(str(metrics["funding_usd"]))
        assert received > paid, "short the high payers, long the negative payers: funding is received on net"
        assert D(str(metrics["turnover_per_day"])) > 0 and D(str(metrics["gross_exposure_fraction_mean"])) > 0
        assert metrics["window_days"] == 40
        labels = {r.target_direction for r in res.per_bar}
        assert labels <= {"long", "short", "flat"} and "none" not in labels
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["portfolio_strategy"] is True and config["strategy"] == "rank_carry"

    def test_ended_symbol_is_closed_by_the_venue_and_leaves_the_legs(
        self, rank_run: tuple[PortfolioBacktest, PortfolioResult]
    ) -> None:
        _, res = rank_run
        (event,) = res.forced_closes
        assert event.symbol == "HHHUSDT" and event.fill is not None, "HHH was in the short leg when its data ended"
        after = [a for a in res.allocations if a["decision_time_ms"] > event.ts_ms and a["in_window"]]
        assert after and all("HHHUSDT" not in a["short_leg"] + a["long_leg"] for a in after)
        assert not any(d.symbol == "HHHUSDT" and d.decision_time_ms > event.ts_ms for d in res.decisions)

    def test_min_notional_skips_are_recorded_and_the_symbol_is_never_traded(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        bt, res = run(tmp_path, fixture_set[0], "rank_carry", trial_id="skip", min_notional={"AAAUSDT": D(1_000_000)})
        assert res.status == "completed" and not any(f.fill.symbol == "AAAUSDT" for f in res.fills)
        skipped = [s for a in res.allocations if a["in_window"] for s in a["skipped"]]
        assert skipped and all(s["symbol"] == "AAAUSDT" and s["reason"] == "below_min_notional" for s in skipped)
        assert all(s["min_notional_usd"] == "1000000" for s in skipped)
        assert res.compute_metrics()["allocation"]["skipped_below_min_notional"] == len(skipped)
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["min_notional_usd"] == {"AAAUSDT": "1000000"}


@pytest.fixture(scope="module")
def momentum_run(
    tmp_path_factory: pytest.TempPathFactory, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
) -> tuple[PortfolioBacktest, PortfolioResult]:
    bt, res = run(tmp_path_factory.mktemp("momentum"), fixture_set[0], "rank_momentum")
    assert res.status == "completed" and res.fills
    return bt, res


def daily_closes_of(bars: list[Bar]) -> dict[int, Decimal]:
    """Day start → the close of the day's last bar, straight from the raw fixture bars (no package code)."""
    out: dict[int, Decimal] = {}
    for bar in bars:
        out[day_start_ms(bar.open_time_ms)] = bar.close  # bars arrive in order: the last one of the day wins
    return out


class TestRankMomentumRun:
    """E-51: H4a through the harness on the carry fixture (random-walk prices rank the names)."""

    def test_legs_are_the_trailing_return_quantiles_re_derived_from_the_raw_bars(
        self,
        momentum_run: tuple[PortfolioBacktest, PortfolioResult],
        fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]],
    ) -> None:
        _, res = momentum_run
        closes = {s: daily_closes_of(bs) for s, bs in fixture_set[1].items()}
        in_window = [a for a in res.allocations if a["in_window"]]
        assert len(in_window) == 40
        for a in in_window:
            d = day_start_ms(a["decision_time_ms"])
            assert a["signal_window"] == {"start_day_ms": d - 23 * MS_PER_DAY, "end_day_ms": d - 2 * MS_PER_DAY}
            expected: dict[str, Decimal] = {}
            for s in a["universe"]:
                end, start = closes[s].get(d - 2 * MS_PER_DAY), closes[s].get(d - 23 * MS_PER_DAY)
                if end is not None and start is not None:
                    expected[s] = end / start - 1
            k = leg_size(len(expected), D("0.34"))
            assert a["ranked"] == len(expected) == 6 and a["leg_size"] == k == 2, a["decision_time_ms"]
            assert a["no_signal"] == sorted(set(a["universe"]) - set(expected)) == []
            assert a["trailing_return"] == {s: str(v) for s, v in expected.items()}
            # the sign convention: the two highest returns are long, the two lowest short (carry shorts its top)
            assert a["long_leg"] == sorted(expected, key=lambda s: (-expected[s], s))[:k]
            assert a["short_leg"] == sorted(expected, key=lambda s: (expected[s], s))[:k]
            assert a["names_long"] == a["names_short"] == 2
            weights = {s: D(w) for s, w in a["weights"].items()}
            assert all(weights[s] == D("0.25") for s in a["long_leg"])
            assert all(weights[s] == D("-0.25") for s in a["short_leg"])

    def test_decisions_at_the_decision_close_and_dollar_neutral_fills(
        self, momentum_run: tuple[PortfolioBacktest, PortfolioResult]
    ) -> None:
        bt, res = momentum_run
        strategy_decisions = [d for d in res.decisions if d.source == "strategy"]
        assert strategy_decisions and all(_is_decision_close(d.decision_time_ms) for d in strategy_decisions)
        first_day = min(f.fill.fill_time_ms for f in res.fills)
        opening = [f for f in res.fills if f.fill.fill_time_ms == first_day and not f.reduce_only]
        buys = sum((f.filled_notional_usd for f in opening if f.fill.side == "buy"), ZERO)
        sells = sum((f.filled_notional_usd for f in opening if f.fill.side == "sell"), ZERO)
        assert buys > 0 and sells > 0 and abs(buys - sells) / (buys + sells) < D("0.001")
        assert all(f.fill.fill_time_ms % MS_PER_DAY == H for f in res.fills if f.strategy_id != "forced_close")
        config = json.loads((bt.out_dir / "config.json").read_text())
        assert config["portfolio_strategy"] is True and config["strategy"] == "rank_momentum"
        metrics = res.compute_metrics()
        assert metrics["allocation"]["decision_days"] == 40 and metrics["allocation"]["names_long_mean"] == "2"
        assert D(str(metrics["turnover_per_day"])) > 0

    def test_golden_fixture_run(self, momentum_run: tuple[PortfolioBacktest, PortfolioResult]) -> None:
        """The fixture run's figures, pinned: a change here means the strategy, the allocator or the simulator moved.

        Regenerate only after the E-51 re-derivation test above still passes and the cause is understood.
        """
        _, res = momentum_run
        metrics = res.compute_metrics()
        first = next(a for a in res.allocations if a["in_window"])
        actual = {
            "fills_decisions": (metrics["fills"], metrics["decisions"]),
            "final_equity_usd": str(metrics["final_equity_usd"]),
            "first_legs": (first["long_leg"], first["short_leg"]),
        }
        assert actual == GOLDEN_RANK_MOMENTUM


#: The golden figures of ``rank_momentum`` on ``carry_set()`` under ``strategy_config`` (filled by the first run).
GOLDEN_RANK_MOMENTUM: dict[str, object] = {
    "fills_decisions": (183, 190),
    "final_equity_usd": "10359.54862740948704000000002",
    "first_legs": (["BBBUSDT", "AAAUSDT"], ["DDDUSDT", "HHHUSDT"]),
}


class TestDeterminismAndLookAhead:
    @pytest.mark.parametrize("name", ["rank_carry", "rank_momentum"])
    def test_two_runs_are_byte_identical(self, tmp_path: Path, name: str) -> None:
        ds, _ = carry_set(days=95, start_day=70, hhh_end_day=95)
        bt_a, res_a = run(tmp_path / "a", ds, name, trial_id="a")
        bt_b, res_b = run(tmp_path / "b", ds, name, trial_id="b")
        assert res_a.fills and res_a.status == res_b.status == "completed"
        for file in SET_RESULT_FILES:
            assert (bt_a.out_dir / file).read_bytes() == (bt_b.out_dir / file).read_bytes(), file

    def test_future_bars_change_no_momentum_decision_before_the_shift(self, tmp_path: Path) -> None:
        """E-51: the daily close series is the signal's only input; permuting one symbol's bars after a decision
        close changes nothing before it (closes, universe, legs, fills, equity) and does change the later legs."""
        ds, bars = carry_set(days=100, start_day=70, hhh_end_day=100)
        _, full = run(tmp_path / "full", ds, "rank_momentum_buffered", trial_id="full")
        t_shift = DAY0_MS + 85 * MS_PER_DAY + H - 1  # the decision close of day 85
        aaa = bars["AAAUSDT"]
        t_index = next(i for i, b in enumerate(aaa) if b.close_time_ms == t_shift)
        shuffled = shuffle_after(aaa, t_index, seed=21)
        assert shuffled[-1].close != aaa[-1].close
        other_ds = MarketDataSet.from_market_data(
            [market(shuffled, md.funding, declared_hours=8) if s == "AAAUSDT" else md for s, md in ds.data.items()],
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            warmup_bars=ds.warmup_bars,
            listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
        )
        _, other = run(tmp_path / "other", other_ds, "rank_momentum_buffered", trial_id="other")

        def prefix(r: PortfolioResult) -> tuple[object, ...]:
            return (
                [p for p in r.equity if p.close_time_ms <= t_shift],
                [row for row in r.per_bar if row.close_time_ms <= t_shift],
                [f for f in r.fills if f.fill.fill_time_ms <= t_shift],
                [d for d in r.decisions if d.decision_time_ms <= t_shift],
                [a for a in r.allocations if a["decision_time_ms"] <= t_shift],
            )

        assert prefix(full) == prefix(other)
        assert full.fills and [d for d in full.decisions if d.decision_time_ms <= t_shift]
        # the permutation starts with the 01:00 bar of day 85, so C(85) is the first changed daily close; with the
        # skip day, the decision of day 86 still reads C(84) and the decision of day 87 is the first to read C(85)
        later_full = [a["trailing_return"]["AAAUSDT"] for a in full.allocations if a["decision_time_ms"] > t_shift]
        later_other = [a["trailing_return"]["AAAUSDT"] for a in other.allocations if a["decision_time_ms"] > t_shift]
        assert later_full[:1] == later_other[:1], "day 86 reads C(84), a close before the shift"
        assert later_full[1:] != later_other[1:], "from day 87 the signal reads C(85), a permuted close"
        assert (
            full.allocations[-1]["long_leg"] + full.allocations[-1]["short_leg"]
            != (other.allocations[-1]["long_leg"] + other.allocations[-1]["short_leg"])
            or full.allocations[-1]["weights"] != other.allocations[-1]["weights"]
        )

    def test_future_funding_and_bars_change_nothing_before_the_shift(self, tmp_path: Path) -> None:
        ds, bars = carry_set(days=100, start_day=70, hhh_end_day=100)
        _, full = run(tmp_path / "full", ds, "rank_carry_buffered", trial_id="full")
        t_shift = DAY0_MS + 85 * MS_PER_DAY + H - 1  # the decision close of day 85
        # CCC: its bars after the shift are permuted, its settlements after the shift flip sign
        ccc = bars["CCCUSDT"]
        t_index = next(i for i, b in enumerate(ccc) if b.close_time_ms == t_shift)
        shuffled = shuffle_after(ccc, t_index, seed=9)
        base = ds.data["CCCUSDT"]
        flipped = tuple((t, -r if t > t_shift else r) for t, r in base.funding)
        assert flipped != base.funding and shuffled[-1].close != ccc[-1].close
        other_ds = MarketDataSet.from_market_data(
            [market(shuffled, flipped, declared_hours=8) if s == "CCCUSDT" else md for s, md in ds.data.items()],
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            warmup_bars=ds.warmup_bars,
            listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
        )
        _, other = run(tmp_path / "other", other_ds, "rank_carry_buffered", trial_id="other")

        def prefix(r: PortfolioResult) -> tuple[object, ...]:
            return (
                [p for p in r.equity if p.close_time_ms <= t_shift],
                [row for row in r.per_bar if row.close_time_ms <= t_shift],
                [f for f in r.fills if f.fill.fill_time_ms <= t_shift],
                [d for d in r.decisions if d.decision_time_ms <= t_shift],
                [f for f in r.funding if f.settlement_ms <= t_shift],
                [a for a in r.allocations if a["decision_time_ms"] <= t_shift],
            )

        assert prefix(full) == prefix(other)
        assert full.fills and [d for d in full.decisions if d.decision_time_ms <= t_shift]
        assert full.allocations[-1] != other.allocations[-1], "the flipped future really changed the later legs"


class TestBaselineRuns:
    @pytest.mark.parametrize(
        "name",
        [
            "market_ew",
            "market_vol_targeted",
            "naive_carry",
            "rank_carry_buffered",
            "naive_momentum",
            "rank_momentum_buffered",
        ],
    )
    def test_baselines_complete_with_fills(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]], name: str
    ) -> None:
        _, res = run(tmp_path, fixture_set[0], name, trial_id=name)
        assert res.status == "completed" and res.fills
        metrics = res.compute_metrics()
        in_window = [a for a in res.allocations if a["in_window"]]
        assert metrics["allocation"]["decision_days"] == len(in_window) == 40
        if name.startswith("market"):
            assert all(a["names_short"] == 0 and a["names_long"] == 6 for a in in_window)
            assert all(f.fill.side == "buy" for f in res.fills if not f.reduce_only)
        if name == "market_ew":
            assert all(D(a["scale"]) == 1 for a in in_window), "no volatility target: fully invested"
        if name == "market_vol_targeted":
            assert all(a["vol_warm"] and a["sigma_hat_annual"] is not None and D(a["scale"]) <= 1 for a in in_window)
            assert any(D(a["scale"]) < 1 for a in in_window), (
                "the long basket's vol exceeds the 50 % target on some days"
            )
        if name in ("naive_carry", "naive_momentum"):
            assert any(a["names_short"] and a["names_long"] for a in in_window)
            assert all(
                a["names_long"] + a["names_short"] == len(a["universe"]) - len(a["no_signal"]) for a in in_window
            )
        if name == "naive_momentum":
            for a in in_window:
                returns = {s: D(v) for s, v in a["trailing_return"].items()}
                assert a["long_leg"] == [s for s in a["universe"] if s in returns and returns[s] > 0]
                assert a["short_leg"] == [s for s in a["universe"] if s in returns and returns[s] < 0]
                n = a["names_long"] + a["names_short"]
                assert all(abs(D(w)) == D(1) / n for w in a["weights"].values()), "equal weights, no ranking"
        if name == "rank_momentum_buffered":
            assert all(a["names_long"] >= 2 and a["names_short"] >= 2 for a in in_window), "at least k per leg"
            assert any(a["names_long"] > 2 or a["names_short"] > 2 for a in in_window), "the buffer holds extra names"

    def test_btc_buy_hold_trades_once_and_flat_never(self, tmp_path: Path) -> None:
        bars = hourly_bars_with_daily_volume("BTCUSDT", 0, [5_000_000] * 10, start_price=30_000.0, seed=5)
        other = hourly_bars_with_daily_volume("ETHUSDT", 0, [3_000_000] * 10, start_price=2_000.0, seed=6)
        ds = MarketDataSet.from_market_data(
            [market(bars, settlements(bars, 8, D("0.0001"))), market(other, settlements(other, 8, D("0.0001")))],
            start_ms=bars[24].open_time_ms,
            end_ms=bars[-1].close_time_ms,
            warmup_bars=24,
        )
        registry = SymbolRegistry.load()  # BTCUSDT and ETHUSDT are committed rows
        for name, expected_fills in (("btc_buy_hold", 1), ("flat", 0)):
            spec = PortfolioRunSpec(
                strategy_config=strategy_config(name),
                risk_limits=h3_test_limits(),
                sim_config=SimConfig(initial_equity_usd=D(10_000)),
                symbols=ds.symbols,
                interval="1h",
                start_ms=ds.start_ms,
                end_ms=ds.end_ms,
                split="synthetic",
                warmup_bars=24,
                purpose="test",
                trial_id=name,
                registry=registry,
            )
            with TrialRegistry(tmp_path / f"{name}.db") as trials:
                bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / name, registry=trials, keep_per_bar=True)
                res = bt.run()
            assert res.status == "completed" and len(res.fills) == expected_fills, name
            if name == "btc_buy_hold":
                (fill,) = res.fills
                assert fill.fill.symbol == "BTCUSDT" and fill.fill.side == "buy"
                assert fill.requested_notional_usd == D(10_000) and fill.fill.fill_time_ms == bars[25].open_time_ms
                assert len([a for a in res.allocations if a["in_window"]]) == 1, "one decision, then hold"
            else:
                assert res.decisions == [] and all(r.target_direction == "flat" for r in res.per_bar)


@pytest.mark.parametrize("name", ["rank_carry", "rank_momentum", "tsm_vol_scaled"])
def test_cli_runs_a_portfolio_strategy_on_a_silver_store(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ds, bars = carry_set(days=95, start_day=70, hhh_end_day=95)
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
    cfg = tmp_path / f"{name}_test.yaml"
    # each family's development id: the document is a draft or frozen, and the fixture's window is train-only (H5's
    # document is closed since E-57: the run is refused under it, then made under a draft copy, below)
    hypothesis_id = {"rank_carry": "H3-dev", "rank_momentum": "H4-dev", "tsm_vol_scaled": "H5-dev"}[name]
    signal = "{lookback_days: 3}" if name == "rank_carry" else "{lookback_days: 21, skip_days: 1}"
    cfg.write_text(
        f"strategy: {name}\nvariant: default\nparams:\n  interval: 1h\n  decision_hour_utc: 0\n"
        f"  signal: {signal}\n"
        "  universe: {top_n: 6, trailing_days: 30, min_history_days: 60, min_window_obs: 20}\n"
        "  legs: {entry_quantile: 0.34, exit_quantile: 0.34}\n"
        "  sizing: {gross_fraction: 1.0, vol_target: {enabled: true, sigma_target_annual: 0.5, lookback_days: 5,"
        " warmup_gross_fraction: 0}, min_notional_default_usd: 5}\n",
        encoding="utf-8",
    )
    risk = tmp_path / "risk.yaml"
    risk.write_text(
        "limits:\n  max_position_notional_usd: 10000\n  max_order_notional_usd: 10000\n  min_order_notional_usd: 10\n"
        "  max_leverage: 1.0\n  max_daily_loss_pct: 50.0\n  drawdown_halt_pct: 50.0\n  max_funding_rate_abs: 0.01\n"
        "  max_realized_vol_multiple: 100.0\n  stale_bar_intervals: 2\n",
        encoding="utf-8",
    )
    argv = [
        "--strategy",
        str(cfg),
        "--symbols-file",
        str(listing),
        "--symbol-registry",
        str(registry),
        "--universe",
        str(ROOT / "config" / "symbol_universe.csv"),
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
        str(H3_EXECUTION),
        "--hypothesis-id",
        hypothesis_id,
        "--purpose",
        "integration",
        "--trial-id",
        f"cli-{name}",
        "--quiet",
    ]
    if hypothesis_id == "H5-dev":
        # moved at E-57: the CLI registered this train-only H5-dev run against the real document; it is refused now
        assert cli.main(argv) == 3
        assert "HYPOTHESIS_H5.md is CLOSED" in capsys.readouterr().err
        assert not (tmp_path / "art" / "runs" / f"cli-{name}").exists()
        with TrialRegistry(tmp_path / "trials.db") as trials:
            assert trials.get(f"cli-{name}") is None and trials.count("H5-dev", all_splits=True) == 69
        draft = draft_h5_document(tmp_path)

        def governing_draft(hid: str) -> GoverningPaths:
            return dataclasses.replace(governing_paths(hid), document=draft)

        monkeypatch.setattr(cli, "governing_paths", governing_draft)
    assert cli.main(argv) == 0
    out = tmp_path / "art" / "runs" / f"cli-{name}"
    metrics = json.loads((out / "metrics.json").read_text())
    assert metrics["run_kind"] == "symbol_set" and metrics["fills"] > 0 and metrics["allocation"]["decision_days"] == 25
    assert metrics["initial_equity_usd"] == "10000", "the research scale comes from the execution config"
    trial = json.loads((out / "trial.json").read_text())
    assert (
        trial["hypothesis_id"] == hypothesis_id
        and trial["purpose"] == "integration"
        and trial["reads_validation"] is False
    )
    assert json.loads((out / "config.json").read_text())["strategy"] == name
    assert read_jsonl(out / "allocations.jsonl")
    assert json.loads((out / "config.json").read_text())["portfolio_strategy"] is True
    assert H3_DEV_RISK.is_file()
