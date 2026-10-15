"""Allocator: target direction → :class:`~cts.core.types.OrderIntent` (plan task E-14, D.3 step 3).

Phase 1 rules (plan C.3, G.1, docs/HYPOTHESIS.md §1): a fixed unit notional
from configuration, one net position per symbol, no pyramiding, no
compounding (a config flag, off), exits as ``reduce_only`` intents, and a
reversal as **two** intents in this order: close the open position
(``reduce_only``), then open the new one. Strength scales the opening
notional (always 1.0 in H1).

Per-strategy weights exist so that a later regime gate can set a strategy's
weight to zero. A zero weight means *no new exposure*: the allocator emits no
opening intent for that strategy, while exits (target ``flat``, or the closing
half of a reversal) still go out, matching the HYPOTHESIS.md §4 gate ("no new
exposure while …; exits follow the variant's normal rules").

The allocator never sees the risk engine or the execution layer; its intents
are desired changes, not executable orders (plan H.1).
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from cts.config.loader import ConfigError, StrategyConfig
from cts.core.types import ZERO, OrderIntent, Position, Signal, decimal_canonical

ONE: Final[Decimal] = Decimal(1)


class AllocatorError(ValueError):
    """Inconsistent inputs (symbol mismatch, non-positive prices, bad weights)."""


def unit_notional_from_config(config: StrategyConfig) -> Decimal:
    """``params.unit_notional_usd`` of a strategy configuration (required, positive)."""
    raw = config.params.get("unit_notional_usd")
    if raw is None or isinstance(raw, bool) or not isinstance(raw, int | float | str):
        raise ConfigError(f"{config.source}: params.unit_notional_usd is required")
    value = Decimal(str(raw))
    if not value.is_finite() or value <= ZERO:
        raise ConfigError(f"{config.source}: params.unit_notional_usd must be > 0, got {raw!r}")
    return value


class Allocator:
    def __init__(
        self,
        unit_notional_usd: Decimal,
        *,
        weights: Mapping[str, Decimal] | None = None,
        compounding: bool = False,
        initial_equity_usd: Decimal | None = None,
    ) -> None:
        if not isinstance(unit_notional_usd, Decimal) or unit_notional_usd <= ZERO:
            raise AllocatorError("unit_notional_usd must be a positive Decimal")
        self.unit_notional_usd = unit_notional_usd
        self._weights: dict[str, Decimal] = {}
        for sid, w in (weights or {}).items():
            self.set_weight(sid, w)
        self.compounding = compounding
        if compounding and (initial_equity_usd is None or initial_equity_usd <= ZERO):
            raise AllocatorError("compounding needs a positive initial_equity_usd")
        self.initial_equity_usd = initial_equity_usd

    # ---- weights ----------------------------------------------------------------------

    def weight(self, strategy_id: str) -> Decimal:
        return self._weights.get(strategy_id, ONE)

    def set_weight(self, strategy_id: str, weight: Decimal) -> None:
        if not isinstance(weight, Decimal) or not weight.is_finite() or weight < ZERO:
            raise AllocatorError(f"weight of {strategy_id!r} must be a finite Decimal >= 0, got {weight!r}")
        self._weights[strategy_id] = weight

    # ---- sizing -----------------------------------------------------------------------

    def opening_notional(self, signal: Signal, equity_usd: Decimal | None = None) -> Decimal:
        """Notional of a new position for this signal: unit × weight × strength (× equity/initial if compounding)."""
        notional = self.unit_notional_usd * self.weight(signal.strategy_id) * Decimal(repr(signal.strength))
        if self.compounding:
            if equity_usd is None or self.initial_equity_usd is None:
                raise AllocatorError("compounding needs the current equity")
            notional = notional * equity_usd / self.initial_equity_usd
        return Decimal(decimal_canonical(notional)) if notional > ZERO else ZERO

    # ---- intents ----------------------------------------------------------------------

    def intents(
        self, signal: Signal, position: Position, price: Decimal, equity_usd: Decimal | None = None
    ) -> tuple[OrderIntent, ...]:
        """Desired change from ``position`` to the signal's target, valued at ``price`` (the decision close)."""
        if position.symbol != signal.symbol:
            raise AllocatorError(f"position {position.symbol} does not match signal {signal.symbol}")
        if not isinstance(price, Decimal) or price <= ZERO:
            raise AllocatorError("price must be a positive Decimal")
        target = signal.target_direction
        current = position.direction
        if target == current:
            return ()  # already there: no pyramiding, no churn
        out: list[OrderIntent] = []
        if current != "flat":
            out.append(self._close(signal.decision_time_ms, signal.strategy_id, position, price))
        if target != "flat":
            notional = self.opening_notional(signal, equity_usd)
            if notional > ZERO:
                out.append(
                    OrderIntent(
                        decision_time_ms=signal.decision_time_ms,
                        symbol=signal.symbol,
                        strategy_id=signal.strategy_id,
                        side="buy" if target == "long" else "sell",
                        notional_usd=notional,
                        reduce_only=False,
                        order_type="market",
                        limit_price=None,
                    )
                )
        return tuple(out)

    def flatten(
        self, decision_time_ms: int, strategy_id: str, position: Position, price: Decimal
    ) -> tuple[OrderIntent, ...]:
        """A reduce-only close of the whole position (risk halts, end-of-run), or nothing when flat."""
        if position.is_flat:
            return ()
        return (self._close(decision_time_ms, strategy_id, position, price),)

    def reduce(
        self, decision_time_ms: int, strategy_id: str, position: Position, price: Decimal, notional_to_cut: Decimal
    ) -> tuple[OrderIntent, ...]:
        """A reduce-only intent cutting ``notional_to_cut`` (capped at the position's notional)."""
        if position.is_flat or notional_to_cut <= ZERO:
            return ()
        full = abs(position.quantity) * price
        return (self._close(decision_time_ms, strategy_id, position, price, min(notional_to_cut, full)),)

    @staticmethod
    def _close(
        decision_time_ms: int, strategy_id: str, position: Position, price: Decimal, notional: Decimal | None = None
    ) -> OrderIntent:
        return OrderIntent(
            decision_time_ms=decision_time_ms,
            symbol=position.symbol,
            strategy_id=strategy_id,
            side="sell" if position.quantity > ZERO else "buy",
            notional_usd=abs(position.quantity) * price if notional is None else notional,
            reduce_only=True,
            order_type="market",
            limit_price=None,
        )


__all__ = ["Allocator", "AllocatorError", "unit_notional_from_config"]
