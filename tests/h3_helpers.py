"""Fixtures for the E-46 H3 analytics and campaign tests: the carry set with a ``BTCUSDT`` reference symbol, a registry
with a rename link, and a run helper that mirrors ``tests/test_portfolio_strategy_runs.py`` with a cost multiplier."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal
from pathlib import Path

from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import MarketData
from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult, PortfolioRunSpec
from cts.config.loader import RiskLimits, StrategyConfig
from cts.core.time import MS_PER_DAY
from cts.core.types import Bar
from cts.data.symbol_registry import SymbolRegistry
from cts.execution.sim import SimConfig
from cts.validation.registry import TrialRegistry
from tests.carry_fixtures import CARRY_SYMBOLS, DAY0_MS, hourly_bars_with_daily_volume, market, settlements
from tests.test_portfolio_strategy_runs import h3_test_limits, strategy_config

#: The most liquid name of the carry fixture is ``BTCUSDT`` here (the market-regime reference symbol and the
#: ``btc_buy_hold`` baseline's instrument); it lists ``btc_lead_days`` before the fixture calendar so that the E-12b
#: classifier (2,880-bar warm-up) is warm at the window start.
RENAMED: Mapping[str, str] = {"AAAUSDT": "BTCUSDT"}


def h3_fixture_set(
    *,
    days: int = 110,
    start_day: int = 70,
    hhh_end_day: int = 95,
    btc_lead_days: int = 55,
    seed: int = 3,
    day0_ms: int = DAY0_MS,
    funding_hook: Callable[[str, tuple[tuple[int, Decimal], ...]], tuple[tuple[int, Decimal], ...]] | None = None,
) -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    """The carry set with ``BTCUSDT`` as its most liquid name; ``funding_hook(symbol, settlements)`` may rewrite a
    symbol's settlements (same instants, other rates: the funding-regime tests) and defaults to none."""
    datas: list[MarketData] = []
    bars_by: dict[str, list[Bar]] = {}
    listed: dict[str, tuple[int, int | None]] = {}
    for i, (name, first_day, qv, hours, rate_cycle) in enumerate(CARRY_SYMBOLS):
        symbol = RENAMED.get(name, name)
        if symbol == "BTCUSDT":
            first_day = -btc_lead_days
        last_day = hhh_end_day if symbol == "HHHUSDT" else days
        n_days = last_day - first_day
        if n_days <= 0:
            continue
        bars = hourly_bars_with_daily_volume(
            symbol, first_day, [qv] * n_days, start_price=10.0 * (i + 1), seed=seed + i, day0_ms=day0_ms
        )
        rates = tuple(Decimal(r) for r in rate_cycle)
        funding = settlements(bars, hours, rates)
        if funding_hook is not None:
            funding = funding_hook(symbol, funding)
        datas.append(market(bars, funding, declared_hours=hours))
        bars_by[symbol] = bars
        end = bars[-1].close_time_ms + 30 * MS_PER_DAY if symbol == "HHHUSDT" else None
        listed[symbol] = (bars[0].open_time_ms, end)
    start_ms = day0_ms + start_day * MS_PER_DAY
    end_ms = day0_ms + days * MS_PER_DAY - 1
    ds = MarketDataSet.from_market_data(
        datas, start_ms=start_ms, end_ms=end_ms, warmup_bars=start_day * 24, listed=listed
    )
    return ds, bars_by


def write_h3_registry(path: Path, ds: MarketDataSet, *, renames: Mapping[str, str] | None = None) -> SymbolRegistry:
    """A registry CSV for the set; ``renames`` maps an old name to ``OLD->NEW@ms`` text (E-46 rename history)."""
    lines = ["symbol,exchange,listed_from_ms,delisted_after_ms,contract_multiplier,rename_history,source"]
    for symbol in sorted(ds.quality):
        q = ds.quality[symbol]
        delisted = "" if q.delisted_after_ms is None else str(q.delisted_after_ms)
        history = (renames or {}).get(symbol, "")
        lines.append(f"{symbol},binance_futures_um,{q.listed_from_ms},{delisted},1,{history},test")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return SymbolRegistry.load(path)


def run_h3(
    tmp_path: Path,
    ds: MarketDataSet,
    name: str,
    *,
    trial_id: str,
    cost_multiplier: Decimal = Decimal(1),
    registry: SymbolRegistry | None = None,
    trials: TrialRegistry | None = None,
    risk_limits: RiskLimits | None = None,
    config: StrategyConfig | None = None,
    purpose: str = "test",
    hypothesis_id: str = "H1",
    **overrides: object,
) -> tuple[PortfolioBacktest, PortfolioResult]:
    reg = registry if registry is not None else write_h3_registry(tmp_path / "registry.csv", ds)
    spec = PortfolioRunSpec(
        strategy_config=config if config is not None else strategy_config(name, **overrides),
        risk_limits=risk_limits if risk_limits is not None else h3_test_limits(),
        sim_config=SimConfig(initial_equity_usd=Decimal(10_000), cost_multiplier=cost_multiplier),
        symbols=ds.symbols,
        interval="1h",
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        split="synthetic",
        warmup_bars=ds.warmup_bars,
        purpose=purpose,
        hypothesis_id=hypothesis_id,
        trial_id=trial_id,
        registry=reg,
    )
    if trials is not None:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, keep_per_bar=True)
        return bt, bt.run()
    with TrialRegistry(tmp_path / "trials.db") as own:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=own, keep_per_bar=True)
        return bt, bt.run()


__all__ = ["RENAMED", "h3_fixture_set", "run_h3", "write_h3_registry"]
