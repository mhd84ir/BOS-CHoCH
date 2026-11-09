"""Run the full harness on in-memory synthetic data (no silver store, no network)."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from cts.backtest.harness import Backtest, MarketData, RunSpec
from cts.backtest.result import BacktestResult
from cts.config.loader import RiskLimits, StrategyConfig, load_risk_limits
from cts.core.types import Bar, Direction, Position, Regime, StructureSignal
from cts.execution.sim import SimConfig
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH
from cts.strategies.base import BaseStrategy
from cts.strategies.catalog import load_strategy
from cts.validation.registry import TrialRegistry

RATE = Decimal("0.0001")
SETTLE_EVERY = 8


class ScriptedStrategy(BaseStrategy):
    """Targets by bar index (0-based over the bars the strategy sees); the last entry at or below the index wins."""

    strategy = "scripted"
    variants = ("default",)

    def __init__(self, symbol: str, script: dict[int, Direction]) -> None:
        super().__init__("default", symbol)
        self._script = dict(sorted(script.items()))

    def _target(self, bar: Bar, structure: StructureSignal | None, regime: Regime, position: Position) -> Direction:
        index = self.bars_seen - 1
        target: Direction = "flat"
        for at, direction in self._script.items():
            if at <= index:
                target = direction
        return target


def synthetic_market(bars: Sequence[Bar], *, rate: Decimal = RATE, mark: bool = True) -> MarketData:
    """Mark bars equal to the klines, one settlement every eight bars (5 ms after the open, like the data)."""
    funding = tuple((b.open_time_ms + 5, rate) for i, b in enumerate(bars) if i % SETTLE_EVERY == 0)
    return MarketData(
        symbol=bars[0].symbol,
        interval="1h",
        bars=tuple(bars),
        mark_by_open={b.open_time_ms: b for b in bars} if mark else {},
        funding=funding,
        data_manifest_hash="synthetic",
        source="synthetic",
    )


def make_spec(
    bars: Sequence[Bar],
    *,
    strategy: str = "bos_choch",
    variant: str | None = "leg_following",
    start_index: int = 0,
    end_index: int | None = None,
    risk_limits: RiskLimits | None = None,
    sim_config: SimConfig | None = None,
    trial_id: str = "synthetic-run",
    strategy_config: StrategyConfig | None = None,
    hypothesis_id: str = "H1",
) -> RunSpec:
    cfg = strategy_config if strategy_config is not None else load_strategy(strategy, variant)
    last = bars[-1] if end_index is None else bars[end_index]
    return RunSpec(
        strategy_config=cfg,
        risk_limits=risk_limits if risk_limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        sim_config=sim_config if sim_config is not None else SimConfig(),
        symbol=bars[0].symbol,
        interval="1h",
        start_ms=bars[start_index].open_time_ms,
        end_ms=last.close_time_ms,
        split="synthetic",
        warmup_bars=start_index,
        purpose="test",
        trial_id=trial_id,
        hypothesis_id=hypothesis_id,
    )


def run_synthetic(
    tmp_path: Path,
    bars: Sequence[Bar],
    *,
    data: MarketData | None = None,
    scripted: BaseStrategy | None = None,
    registry: TrialRegistry | None = None,
    hypothesis_path: Path | None = None,
    **spec_kw: object,
) -> tuple[Backtest, BacktestResult]:
    """Run on in-memory data against a throwaway registry under ``tmp_path`` (never ``state/trials.db``).

    The family is H1 unless ``hypothesis_id`` says otherwise. Since E-60 a window that reads the validation split is
    refused under H1, a decided family: a test that needs one for its mechanics passes ``hypothesis_id`` (and, for a
    ceiling, ``hypothesis_path``) of the undecided test family, ``tests/decided_helpers.py``.
    """
    if scripted is not None:
        spec_kw.setdefault("strategy", "flat")
        spec_kw.setdefault("variant", "default")
    spec = make_spec(bars, **spec_kw)  # type: ignore[arg-type]
    market = data if data is not None else synthetic_market(bars)
    owns = registry is None
    reg = registry if registry is not None else TrialRegistry(tmp_path / "trials.db")
    try:
        bt = Backtest(
            spec,
            market,
            artifacts_dir=tmp_path / "artifacts",
            strategy=scripted,
            registry=reg,
            keep_per_bar=True,
            hypothesis_path=hypothesis_path,
        )
        return bt, bt.run()
    finally:
        if owns:
            reg.close()
