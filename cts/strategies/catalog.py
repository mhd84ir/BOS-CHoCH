"""Strategy catalog: ``strategy`` name → class, and construction from a :class:`~cts.config.loader.StrategyConfig`."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Final

from cts.config.loader import StrategyConfig, load_strategy_config
from cts.strategies.base import BaseStrategy, StrategyError
from cts.strategies.baselines.buy_hold import BuyHoldStrategy
from cts.strategies.baselines.donchian import DonchianStrategy
from cts.strategies.baselines.flat import FlatStrategy
from cts.strategies.baselines.tsm import TimeSeriesMomentumStrategy
from cts.strategies.bos_choch import BosChochStrategy
from cts.strategies.carry import PORTFOLIO_STRATEGY_CLASSES as H3_STRATEGY_CLASSES
from cts.strategies.carry import PortfolioStrategyBase
from cts.strategies.lowvol import LOWVOL_STRATEGY_CLASSES
from cts.strategies.momentum import MOMENTUM_STRATEGY_CLASSES
from cts.strategies.tsm import TSM_STRATEGY_CLASSES

STRATEGY_CLASSES: Final[Mapping[str, type[BaseStrategy]]] = {
    cls.strategy: cls
    for cls in (BosChochStrategy, BuyHoldStrategy, FlatStrategy, TimeSeriesMomentumStrategy, DonchianStrategy)
}

#: Every portfolio strategy by name: family H3 and its baselines (E-44, ``cts.strategies.carry``), family H4
#: (E-51, ``cts.strategies.momentum``), family H5 (E-54, ``cts.strategies.tsm``) and family H7 (E-76,
#: ``cts.strategies.lowvol``); the modules keep their own tables, this is their union.
PORTFOLIO_STRATEGY_CLASSES: Final[Mapping[str, type[PortfolioStrategyBase]]] = {
    **H3_STRATEGY_CLASSES,
    **MOMENTUM_STRATEGY_CLASSES,
    **TSM_STRATEGY_CLASSES,
    **LOWVOL_STRATEGY_CLASSES,
}

CONFIG_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "config" / "strategies"


def strategy_ids() -> tuple[str, ...]:
    """Single-symbol ids, then the portfolio (E-44, E-51, E-54, E-76) ids; ``flat`` appears in both catalogs."""
    single = tuple(f"{name}/{v}" for name, cls in STRATEGY_CLASSES.items() for v in cls.variants)
    portfolio = tuple(f"{name}/{v}" for name, cls in PORTFOLIO_STRATEGY_CLASSES.items() for v in cls.variants)
    return single + tuple(p for p in portfolio if p not in single)


def is_portfolio_strategy(name: str) -> bool:
    """True for a :class:`~cts.strategies.portfolio.PortfolioStrategy`: family H3 and its baselines (E-44), family
    H4 (E-51), family H5 (E-54), family H7 (E-76).

    A symbol-set run of such a strategy goes through the weights allocator; ``flat`` is in both catalogs
    and runs as a portfolio strategy on a set (the same result: no exposure).
    """
    return name in PORTFOLIO_STRATEGY_CLASSES


def strategy_is_buffered(name: str) -> bool:
    """True for a ranked strategy with a rank buffer (``rank_carry_buffered``, ``rank_momentum_buffered``).

    The answer is the ``buffered`` class attribute of :class:`~cts.strategies.carry.RankedLegsStrategy`, so the
    analytics and the campaign runner ask the strategy, never a name pattern (task E-52a: ``full_book_decision_days``
    read a buffered book by the ``rank_carry_buffered`` name only). ``name`` may be a strategy id
    (``<strategy>/<variant>[+inverted]``); an unknown name or a strategy without legs has no buffer.
    """
    cls = PORTFOLIO_STRATEGY_CLASSES.get(name.split("/", 1)[0])
    return bool(getattr(cls, "buffered", False)) if cls is not None else False


def strategy_full_book_rule(name: str) -> str | None:
    """The ``full_book_rule`` class attribute of a strategy that declares one (the directional books of family H5,
    task E-54), or ``None``: the analytics then read the legs' rule. ``name`` may be a strategy id, as above."""
    cls = PORTFOLIO_STRATEGY_CLASSES.get(name.split("/", 1)[0])
    rule = getattr(cls, "full_book_rule", None)
    return rule if isinstance(rule, str) else None


def build_strategy(config: StrategyConfig, symbol: str) -> BaseStrategy:
    cls = STRATEGY_CLASSES.get(config.strategy)
    if cls is None:
        raise StrategyError(f"unknown strategy {config.strategy!r}; known: {sorted(STRATEGY_CLASSES)}")
    return cls(config.variant, symbol, config.params)


def build_portfolio_strategy(config: StrategyConfig) -> PortfolioStrategyBase:
    cls = PORTFOLIO_STRATEGY_CLASSES.get(config.strategy)
    if cls is None:
        raise StrategyError(
            f"unknown portfolio strategy {config.strategy!r}; known: {sorted(PORTFOLIO_STRATEGY_CLASSES)}"
        )
    return cls(config.variant, config.params, source=config.source)


def load_strategy(name: str, variant: str | None = None, *, config_dir: Path = CONFIG_DIR) -> StrategyConfig:
    """Read ``config/strategies/<name>.yaml``; ``variant`` overrides the file's variant (same hash rules apply)."""
    path = config_dir / f"{name}.yaml"
    if not path.is_file():
        raise StrategyError(f"no strategy configuration {path}")
    cfg = load_strategy_config(path)
    if cfg.strategy != name:
        raise StrategyError(f"{path}: file declares strategy {cfg.strategy!r}, expected {name!r}")
    if variant is not None and variant != cfg.variant:
        data: dict[str, object] = {"strategy": cfg.strategy, "variant": variant, "params": dict(cfg.params)}
        cfg = StrategyConfig.from_mapping(data, source=f"{path}#variant={variant}")
    return cfg


__all__ = [
    "CONFIG_DIR",
    "PORTFOLIO_STRATEGY_CLASSES",
    "STRATEGY_CLASSES",
    "build_portfolio_strategy",
    "build_strategy",
    "is_portfolio_strategy",
    "load_strategy",
    "strategy_full_book_rule",
    "strategy_ids",
    "strategy_is_buffered",
]
