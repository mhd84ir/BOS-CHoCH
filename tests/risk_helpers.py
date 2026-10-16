"""Shared helpers for the risk-engine tests: a fake book, market states, intents, a synthetic registry."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

from cts.core.time import MS_PER_HOUR
from cts.core.types import ZERO, Bar, OrderIntent, Position
from cts.data.symbol_registry import SymbolRegistry
from cts.risk.engine import MarketState

SYMBOL = "BTCUSDT"
SID = "bos_choch/leg_following"
RATE = Decimal("0.0001")


class FakeBook:
    """Minimal ``PortfolioView``: equity and positions set directly by the test."""

    def __init__(
        self,
        equity: Decimal,
        positions: Mapping[str, Position] | None = None,
        prices: Mapping[str, Decimal] | None = None,
        initial: Decimal | None = None,
    ) -> None:
        self._equity = equity
        self._initial = initial if initial is not None else equity
        self._positions = dict(positions or {})
        self._prices = dict(prices or {})

    @property
    def initial_equity_usd(self) -> Decimal:
        return self._initial

    @property
    def equity_usd(self) -> Decimal:
        return self._equity

    @equity_usd.setter
    def equity_usd(self, value: Decimal) -> None:
        self._equity = value

    @property
    def positions(self) -> Mapping[str, Position]:
        return dict(self._positions)

    def position(self, symbol: str) -> Position:
        return self._positions.get(symbol, Position.flat(symbol))

    def set_position(self, symbol: str, quantity: Decimal, price: Decimal) -> None:
        self._prices[symbol] = price
        if quantity == ZERO:
            self._positions.pop(symbol, None)
        else:
            self._positions[symbol] = Position(symbol, quantity, price, ZERO, ZERO, ZERO, 0)

    def gross_notional_usd(self) -> Decimal:
        return sum((abs(p.quantity) * self._prices[s] for s, p in self._positions.items()), ZERO)


def market(
    bar: Bar,
    *,
    now_ms: int | None = None,
    mark: Decimal | None | str = "close",
    rate: Decimal | None = RATE,
) -> MarketState:
    mark_price = bar.close if mark == "close" else mark
    assert mark_price is None or isinstance(mark_price, Decimal)
    return MarketState(
        bar=bar,
        now_ms=bar.close_time_ms if now_ms is None else now_ms,
        mark_price=mark_price,
        last_funding_rate=rate,
        last_funding_time_ms=None if rate is None else bar.open_time_ms - MS_PER_HOUR,
    )


def intent(
    bar: Bar,
    side: str,
    notional: str | Decimal = "1000",
    *,
    reduce_only: bool = False,
    symbol: str = SYMBOL,
    strategy_id: str = SID,
    decision_time_ms: int | None = None,
) -> OrderIntent:
    return OrderIntent(
        decision_time_ms=bar.close_time_ms if decision_time_ms is None else decision_time_ms,
        symbol=symbol,
        strategy_id=strategy_id,
        side=side,
        notional_usd=Decimal(notional),
        reduce_only=reduce_only,
        order_type="market",
        limit_price=None,
    )


FOO_LISTED = 1_600_000_000_000
FOO_DELISTED = 1_700_000_000_000


def synthetic_registry(tmp_path: Path) -> SymbolRegistry:
    text = (
        "symbol,exchange,listed_from_ms,delisted_after_ms,contract_multiplier,rename_history,source\n"
        f"BTCUSDT,binance_futures_um,1567965300000,,1,,test\n"
        f"FOOUSDT,binance_futures_um,{FOO_LISTED},{FOO_DELISTED},1,,test\n"
    )
    path = tmp_path / "registry.csv"
    path.write_text(text, encoding="utf-8")
    return SymbolRegistry.load(path)
