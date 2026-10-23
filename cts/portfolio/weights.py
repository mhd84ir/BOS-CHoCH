"""Weights allocator: target weights × gross target → per-symbol :class:`~cts.core.types.OrderIntent` (E-44 item 4).

A :class:`~cts.strategies.portfolio.PortfolioStrategy` answers a close with signed weights (fractions of
equity at full scale, absolute sum at most 1). This allocator turns them into intents:

* **gross target** ``= equity × gross_fraction × f``, with ``f = min(1, σ_target / σ̂_t)`` when the volatility
  target is on and warm, where ``σ̂_t`` is the trailing realised volatility (annualised) of the **unit-gross
  basket** the weights describe — the equal-weight long-short basket of family H3, the equal-weight long
  basket of ``market_vol_targeted`` — over its last ``lookback_days`` daily returns between consecutive
  decisions, computed causally from the view's latest closes (:class:`BasketVolEstimator`); ``gross_fraction``
  is at most 1, so the gross never exceeds 1 × equity (the Phase-1 leverage rule, which the risk engine
  enforces anyway: nothing here bypasses it). While ``σ̂_t`` is not warm the factor is
  ``warmup_gross_fraction`` (placeholder **0**: no exposure). Why no exposure: a volatility target without
  an estimate is a guess, every uncertainty of this platform resolves to *no new exposure* (plan H.5), and
  the harness's warm-up bars exist precisely so that the estimate is warm at the first in-window decision.
* **target notional** per symbol ``= weight × gross target``; the desired change is the difference to the
  current signed exposure (quantity × latest close). A change of side closes the position first and opens
  the new one afterwards; an increase never goes beyond the target (no pyramiding); one net position per
  symbol.
* **ordering**: every reduce-only intent (closing legs that leave, cutting legs that shrink, closing before
  a reversal) comes first, in symbol order; then every opening or increasing intent, in symbol order. The
  risk engine evaluates them in that order, so the gross freed by the exits is available to the entries.
* **minimum notional**: an opening or increasing intent, or a partial reduction, below the symbol's minimum
  notional (``config/symbol_universe.csv`` ``min_notional``, else ``min_notional_default_usd`` = 5 USDT) is
  **skipped and recorded** (:class:`SkippedOrder`); a full close is never skipped (a position must always be
  closable). The Phase-1 risk minimum (``min_order_notional_usd``) is the engine's and stays its own.

Every parameter is configuration with the proposal's placeholders (``params.sizing`` of the strategy
YAML); E-47 fixes them. Like the Phase-1 :class:`~cts.portfolio.allocator.Allocator`, this module never
imports the risk engine or the execution layer; its intents are desired changes, not orders (plan H.1).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from typing import Final

from cts.config.loader import ConfigError
from cts.core.types import ZERO, OrderIntent, Position
from cts.portfolio.allocator import AllocatorError
from cts.strategies.portfolio import CloseView, weights_gross

ONE: Final[Decimal] = Decimal(1)
MONEY: Final[Decimal] = Decimal("0.00000001")
WEIGHT_TOLERANCE: Final[Decimal] = Decimal("1e-9")
REASON_BELOW_MIN_NOTIONAL: Final[str] = "below_min_notional"
REASON_NO_PRICE: Final[str] = "no_price"
REASON_ENDED: Final[str] = "ended"


def _dec(value: object, key: str, source: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ConfigError(f"{source}: {key} must be a number, got {value!r}")
    d = Decimal(str(value))
    if not d.is_finite():
        raise ConfigError(f"{source}: {key} must be finite, got {value!r}")
    return d


def _int(value: object, key: str, source: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{source}: {key} must be an integer, got {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class SizingConfig:
    """``params.sizing`` of a portfolio strategy configuration (placeholders of proposal §3; E-47 fixes them)."""

    gross_fraction: Decimal = ONE
    vol_target_enabled: bool = False
    sigma_target_annual: Decimal = Decimal("0.05")
    vol_lookback_days: int = 30
    warmup_gross_fraction: Decimal = ZERO
    annualisation_days: int = 365
    min_notional_default_usd: Decimal = Decimal(5)

    def __post_init__(self) -> None:
        if not (ZERO <= self.gross_fraction <= ONE):
            raise ConfigError("sizing.gross_fraction must lie in [0, 1] (gross never above 1 × equity)")
        if self.sigma_target_annual <= ZERO:
            raise ConfigError("sizing.vol_target.sigma_target_annual must be > 0")
        if self.vol_lookback_days < 2:
            raise ConfigError("sizing.vol_target.lookback_days must be >= 2")
        if not (ZERO <= self.warmup_gross_fraction <= ONE):
            raise ConfigError("sizing.vol_target.warmup_gross_fraction must lie in [0, 1]")
        if self.annualisation_days < 1:
            raise ConfigError("sizing.vol_target.annualisation_days must be >= 1")
        if self.min_notional_default_usd < ZERO:
            raise ConfigError("sizing.min_notional_default_usd must be >= 0")

    @classmethod
    def from_params(cls, params: Mapping[str, object], source: str = "<memory>") -> SizingConfig:
        raw = params.get("sizing", {})
        if not isinstance(raw, Mapping):
            raise ConfigError(f"{source}: params.sizing must be a mapping")
        known = {"gross_fraction", "vol_target", "min_notional_default_usd"}
        unknown = sorted(set(map(str, raw)) - known)
        if unknown:
            raise ConfigError(f"{source}: unknown params.sizing keys {unknown}")
        values: dict[str, object] = {}
        if "gross_fraction" in raw:
            values["gross_fraction"] = _dec(raw["gross_fraction"], "sizing.gross_fraction", source)
        if "min_notional_default_usd" in raw:
            values["min_notional_default_usd"] = _dec(
                raw["min_notional_default_usd"], "sizing.min_notional_default_usd", source
            )
        vt = raw.get("vol_target", {})
        if not isinstance(vt, Mapping):
            raise ConfigError(f"{source}: params.sizing.vol_target must be a mapping")
        vt_known = {"enabled", "sigma_target_annual", "lookback_days", "warmup_gross_fraction", "annualisation_days"}
        unknown = sorted(set(map(str, vt)) - vt_known)
        if unknown:
            raise ConfigError(f"{source}: unknown params.sizing.vol_target keys {unknown}")
        if "enabled" in vt:
            if not isinstance(vt["enabled"], bool):
                raise ConfigError(f"{source}: sizing.vol_target.enabled must be a bool")
            values["vol_target_enabled"] = vt["enabled"]
        if "sigma_target_annual" in vt:
            values["sigma_target_annual"] = _dec(
                vt["sigma_target_annual"], "sizing.vol_target.sigma_target_annual", source
            )
        if "lookback_days" in vt:
            values["vol_lookback_days"] = _int(vt["lookback_days"], "sizing.vol_target.lookback_days", source)
        if "warmup_gross_fraction" in vt:
            values["warmup_gross_fraction"] = _dec(
                vt["warmup_gross_fraction"], "sizing.vol_target.warmup_gross_fraction", source
            )
        if "annualisation_days" in vt:
            values["annualisation_days"] = _int(
                vt["annualisation_days"], "sizing.vol_target.annualisation_days", source
            )
        return cls(**values)  # type: ignore[arg-type]

    def as_dict(self) -> dict[str, object]:
        return {
            "gross_fraction": str(self.gross_fraction),
            "vol_target": {
                "enabled": self.vol_target_enabled,
                "sigma_target_annual": str(self.sigma_target_annual),
                "lookback_days": self.vol_lookback_days,
                "warmup_gross_fraction": str(self.warmup_gross_fraction),
                "annualisation_days": self.annualisation_days,
            },
            "min_notional_default_usd": str(self.min_notional_default_usd),
        }


# --------------------------------------------------------------------------------------
# the basket's realised volatility
# --------------------------------------------------------------------------------------


def unit_weights(weights: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """The weights scaled to an absolute sum of 1 (the unit-gross basket); empty when they are all zero."""
    gross = weights_gross(weights)
    if gross <= ZERO:
        return {}
    return {s: w / gross for s, w in weights.items() if w != ZERO}


class BasketVolEstimator:
    """Trailing realised volatility of the unit-gross basket's returns between consecutive decisions.

    At every decision the return of the *previous* decision's basket over the elapsed period is
    ``Σ w_prev[s] × (p_now[s] / p_prev[s] − 1)`` at the latest closes the view knows, appended to the history;
    then the current basket and prices are stored for the next decision. A decision with no basket (no
    weights) records no return — there was nothing whose volatility could be measured. ``sigma_hat`` is the
    sample standard deviation of the last ``lookback`` returns × √``annualisation_days``, or ``None`` until
    ``lookback`` returns exist. Decimal arithmetic throughout (byte-identical reruns).
    """

    def __init__(self, lookback: int, annualisation_days: int = 365) -> None:
        if lookback < 2:
            raise AllocatorError("the volatility lookback needs at least two returns")
        self.lookback = lookback
        self.annualisation_days = annualisation_days
        self._returns: deque[Decimal] = deque(maxlen=lookback)
        self._prev_weights: dict[str, Decimal] = {}
        self._prev_prices: dict[str, Decimal] = {}
        self._observations = 0

    @property
    def observations(self) -> int:
        """Returns recorded so far (all time, not only the window)."""
        return self._observations

    @property
    def warm(self) -> bool:
        return len(self._returns) >= self.lookback

    @property
    def returns(self) -> tuple[Decimal, ...]:
        return tuple(self._returns)

    def update(self, weights: Mapping[str, Decimal], prices: Mapping[str, Decimal]) -> Decimal | None:
        """Record the previous basket's return at ``prices``, store the new basket, return ``sigma_hat``."""
        if self._prev_weights:
            r = ZERO
            for s, w in self._prev_weights.items():
                p0 = self._prev_prices.get(s)
                p1 = prices.get(s)
                if p0 is None or p1 is None or p0 <= ZERO:
                    continue  # a symbol without a price in one of the two decisions contributes nothing
                r += w * (p1 / p0 - ONE)
            self._returns.append(r)
            self._observations += 1
        unit = unit_weights(weights)
        self._prev_weights = unit
        self._prev_prices = {s: prices[s] for s in unit if s in prices}
        return self.sigma_hat

    @property
    def sigma_hat(self) -> Decimal | None:
        if not self.warm:
            return None
        n = len(self._returns)
        mean = sum(self._returns, ZERO) / n
        var = sum(((r - mean) * (r - mean) for r in self._returns), ZERO) / (n - 1)
        return var.sqrt() * Decimal(self.annualisation_days).sqrt()

    def state_dict(self) -> dict[str, object]:
        return {
            "lookback": self.lookback,
            "annualisation_days": self.annualisation_days,
            "returns": [str(r) for r in self._returns],
            "prev_weights": {s: str(w) for s, w in self._prev_weights.items()},
            "prev_prices": {s: str(p) for s, p in self._prev_prices.items()},
            "observations": self._observations,
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        if state.get("lookback") != self.lookback:
            raise AllocatorError("volatility state was saved under a different lookback")
        returns = state.get("returns", [])
        weights = state.get("prev_weights", {})
        prices = state.get("prev_prices", {})
        if not isinstance(returns, list) or not isinstance(weights, dict) or not isinstance(prices, dict):
            raise AllocatorError("bad volatility state")
        self._returns = deque((Decimal(str(r)) for r in returns), maxlen=self.lookback)
        self._prev_weights = {str(s): Decimal(str(w)) for s, w in weights.items()}
        self._prev_prices = {str(s): Decimal(str(p)) for s, p in prices.items()}
        self._observations = int(str(state.get("observations", len(self._returns))))


# --------------------------------------------------------------------------------------
# the plan of one decision
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkippedOrder:
    """An order the allocator did not emit, and why (recorded, never silent)."""

    symbol: str
    side: str
    notional_usd: Decimal
    reduce_only: bool
    reason: str
    min_notional_usd: Decimal | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "notional_usd": str(self.notional_usd),
            "reduce_only": self.reduce_only,
            "reason": self.reason,
            "min_notional_usd": None if self.min_notional_usd is None else str(self.min_notional_usd),
        }


@dataclass(frozen=True, slots=True)
class AllocationPlan:
    """What one decision asked for: the sizing numbers, the intents in execution order and the skips."""

    decision_time_ms: int
    in_window: bool
    equity_usd: Decimal
    gross_target_usd: Decimal
    scale: Decimal
    sigma_hat_annual: Decimal | None
    vol_warm: bool
    weights: Mapping[str, Decimal]
    targets_usd: Mapping[str, Decimal]
    reduce_intents: tuple[OrderIntent, ...]
    open_intents: tuple[OrderIntent, ...]
    skipped: tuple[SkippedOrder, ...]
    strategy_record: Mapping[str, object] = field(default_factory=dict)

    @property
    def intents(self) -> tuple[OrderIntent, ...]:
        return self.reduce_intents + self.open_intents

    @property
    def names_long(self) -> int:
        return sum(1 for w in self.weights.values() if w > ZERO)

    @property
    def names_short(self) -> int:
        return sum(1 for w in self.weights.values() if w < ZERO)

    def intents_for(self, symbol: str) -> tuple[OrderIntent, ...]:
        return tuple(it for it in self.intents if it.symbol == symbol)

    def record(self) -> dict[str, object]:
        return {
            "decision_time_ms": self.decision_time_ms,
            "in_window": self.in_window,
            "equity_usd": str(self.equity_usd),
            "gross_target_usd": str(self.gross_target_usd),
            "scale": str(self.scale),
            "sigma_hat_annual": None if self.sigma_hat_annual is None else str(self.sigma_hat_annual),
            "vol_warm": self.vol_warm,
            "names_long": self.names_long,
            "names_short": self.names_short,
            "weights": {s: str(w) for s, w in sorted(self.weights.items())},
            "targets_usd": {s: str(t) for s, t in sorted(self.targets_usd.items())},
            "reduce_intents": len(self.reduce_intents),
            "open_intents": len(self.open_intents),
            "intents": [
                {
                    "symbol": it.symbol,
                    "side": it.side,
                    "notional_usd": str(it.notional_usd),
                    "reduce_only": it.reduce_only,
                }
                for it in self.intents
            ],
            "skipped": [s.to_dict() for s in self.skipped],
            **{str(k): v for k, v in self.strategy_record.items()},
        }


# --------------------------------------------------------------------------------------
# the allocator
# --------------------------------------------------------------------------------------


class WeightsAllocator:
    def __init__(
        self,
        config: SizingConfig | None = None,
        *,
        min_notional_usd: Mapping[str, Decimal] | None = None,
    ) -> None:
        self.config = config if config is not None else SizingConfig()
        self.min_notional_usd: dict[str, Decimal] = dict(min_notional_usd or {})
        for symbol, value in self.min_notional_usd.items():
            if not isinstance(value, Decimal) or value < ZERO:
                raise AllocatorError(f"min notional of {symbol} must be a non-negative Decimal")
        self.estimator = BasketVolEstimator(self.config.vol_lookback_days, self.config.annualisation_days)
        self.plans = 0

    def min_notional(self, symbol: str) -> Decimal:
        return self.min_notional_usd.get(symbol, self.config.min_notional_default_usd)

    # ---- sizing -----------------------------------------------------------------------

    def scale_factor(self, sigma_hat: Decimal | None) -> Decimal:
        """``gross_fraction × min(1, σ_target / σ̂)``; the warm-up fraction while σ̂ is unknown; 1 without a target."""
        cfg = self.config
        if not cfg.vol_target_enabled:
            return cfg.gross_fraction
        if sigma_hat is None:
            return cfg.gross_fraction * cfg.warmup_gross_fraction
        if sigma_hat <= ZERO:
            return cfg.gross_fraction
        return cfg.gross_fraction * min(ONE, cfg.sigma_target_annual / sigma_hat)

    # ---- the plan ---------------------------------------------------------------------

    def plan(
        self,
        weights: Mapping[str, Decimal],
        view: CloseView,
        strategy_id: str,
        *,
        strategy_record: Mapping[str, object] | None = None,
    ) -> AllocationPlan:
        """Intents that move the book from ``view.positions`` to ``weights × gross target`` (reduce-only first)."""
        self._validate(weights)
        prices: dict[str, Decimal] = {}
        for symbol in set(weights) | {s for s, p in view.positions.items() if not p.is_flat}:
            price = view.price_of(symbol)
            if price is not None and price > ZERO:
                prices[symbol] = price
        sigma = self.estimator.update(weights, prices)
        scale = self.scale_factor(sigma)
        equity = max(view.equity_usd, ZERO)
        gross_target = (equity * scale).quantize(MONEY, rounding=ROUND_DOWN)
        targets = {s: (w * gross_target).quantize(MONEY, rounding=ROUND_DOWN) for s, w in weights.items() if w != ZERO}

        reduce: list[OrderIntent] = []
        opens: list[OrderIntent] = []
        skipped: list[SkippedOrder] = []
        now = view.close_time_ms
        symbols = sorted(set(targets) | {s for s, p in view.positions.items() if not p.is_flat})
        for symbol in symbols:
            target = targets.get(symbol, ZERO)
            position = view.positions.get(symbol, Position.flat(symbol))
            price = prices.get(symbol)
            if symbol in view.ended:
                if target != ZERO:
                    skipped.append(SkippedOrder(symbol, _side(target), abs(target), False, REASON_ENDED))
                continue
            if price is None:
                if target != ZERO:
                    skipped.append(SkippedOrder(symbol, _side(target), abs(target), False, REASON_NO_PRICE))
                continue
            current = position.quantity * price
            floor = self.min_notional(symbol)
            if current == ZERO and target == ZERO:
                continue
            if current != ZERO and (target == ZERO or (current > ZERO) != (target > ZERO)):
                reduce.append(_intent(now, symbol, strategy_id, _side(-current), abs(current), True))
                if target != ZERO:
                    self._open(opens, skipped, now, symbol, strategy_id, target, abs(target), floor)
                continue
            delta = abs(target) - abs(current)
            if delta > ZERO:
                self._open(opens, skipped, now, symbol, strategy_id, target, delta, floor)
            elif delta < ZERO:
                cut = -delta
                if cut >= floor:
                    reduce.append(_intent(now, symbol, strategy_id, _side(-current), cut, True))
                else:
                    skipped.append(SkippedOrder(symbol, _side(-current), cut, True, REASON_BELOW_MIN_NOTIONAL, floor))
        self.plans += 1
        return AllocationPlan(
            decision_time_ms=now,
            in_window=view.in_window,
            equity_usd=view.equity_usd,
            gross_target_usd=gross_target,
            scale=scale,
            sigma_hat_annual=sigma,
            vol_warm=self.estimator.warm,
            weights=dict(weights),
            targets_usd=targets,
            reduce_intents=tuple(reduce),
            open_intents=tuple(opens),
            skipped=tuple(skipped),
            strategy_record=dict(strategy_record or {}),
        )

    @staticmethod
    def _open(
        opens: list[OrderIntent],
        skipped: list[SkippedOrder],
        now: int,
        symbol: str,
        strategy_id: str,
        target: Decimal,
        notional: Decimal,
        floor: Decimal,
    ) -> None:
        notional = notional.quantize(MONEY, rounding=ROUND_DOWN)
        if notional <= ZERO:
            return
        if notional < floor:
            skipped.append(SkippedOrder(symbol, _side(target), notional, False, REASON_BELOW_MIN_NOTIONAL, floor))
            return
        opens.append(_intent(now, symbol, strategy_id, _side(target), notional, False))

    @staticmethod
    def _validate(weights: Mapping[str, Decimal]) -> None:
        for symbol, w in weights.items():
            if not isinstance(w, Decimal) or not w.is_finite():
                raise AllocatorError(f"weight of {symbol!r} must be a finite Decimal, got {w!r}")
        if weights_gross(weights) > ONE + WEIGHT_TOLERANCE:
            raise AllocatorError(f"absolute weights sum to {weights_gross(weights)} > 1")

    # ---- checkpointing ----------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        return {"kind": "weights", "plans": self.plans, "estimator": self.estimator.state_dict()}

    def load_state(self, state: Mapping[str, object]) -> None:
        est = state.get("estimator", {})
        if not isinstance(est, Mapping):
            raise AllocatorError("bad allocator state")
        self.estimator.load_state(est)
        self.plans = int(str(state.get("plans", 0)))


def _side(signed: Decimal) -> str:
    return "buy" if signed > ZERO else "sell"


def _intent(now: int, symbol: str, strategy_id: str, side: str, notional: Decimal, reduce_only: bool) -> OrderIntent:
    return OrderIntent(
        decision_time_ms=now,
        symbol=symbol,
        strategy_id=strategy_id,
        side=side,
        notional_usd=notional,
        reduce_only=reduce_only,
        order_type="market",
        limit_price=None,
    )


def intents_in_order(plans: Sequence[AllocationPlan]) -> tuple[OrderIntent, ...]:
    out: list[OrderIntent] = []
    for p in plans:
        out.extend(p.intents)
    return tuple(out)


__all__ = [
    "MONEY",
    "REASON_BELOW_MIN_NOTIONAL",
    "REASON_ENDED",
    "REASON_NO_PRICE",
    "AllocationPlan",
    "BasketVolEstimator",
    "SizingConfig",
    "SkippedOrder",
    "WeightsAllocator",
    "intents_in_order",
    "unit_weights",
]
