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

**Phase-2 limits of the allocator (task E-45; docs/HYPOTHESIS_H3.md §7.3–§7.4, docs/RISK_POLICY.md §8).** Two
limits of the H3 envelope are measured against the targets only the allocator knows, so they are applied here,
from the risk YAML's optional keys (:class:`AllocatorLimits`), and only to a **hedged book** (the strategy's
``hedged_book`` declaration; a passive long baseline is exempt by its definition, §5):

* **Net-drift cap (§7.3).** With the target net ``Σ targets`` (0 for a dollar-neutral book) and the *post-exit
  net* — the net the book carries once the plan's reduce-only intents have filled and before any opening
  intent, which the risk engine may refuse (fail closed) — the plan must satisfy
  ``|post-exit net − target net| ≤ fraction × equity``. On a breach the allocator replaces, on the heavier
  leg, the intents of its smallest post-exit positions by full reduce-only closes, smallest first, until the
  bound holds; a position whose full close would overshoot past the bound on the other side (its post-exit
  exposure exceeds ``|drift| + cap``) is cut by exactly the excess ``|drift| − cap`` instead (floored at the
  symbol's exchange minimum so that no dust order is asked), which restores the bound and ends the trim — a
  trim is applied only when it reduces ``|drift|``, so the loop never cascades through the leg and never
  leaves the book one-sided. Nothing is opened. Every trim is recorded (:class:`DriftTrim`).
* **Correlated-exposure factor (§7.4).** ``βᵢ`` is the OLS slope of symbol *i*'s return between consecutive
  decision closes on the reference symbol's (BTCUSDT) over the trailing ``beta_lookback_decisions`` pairs, from
  the closes the view knows (:class:`BetaEstimator`; a pair exists only when both symbols closed at both
  decisions); ``βᵢ = 1`` with fewer than ``beta_min_pairs`` pairs or a flat reference (fail closed). The
  BTC-equivalent exposure ``|Σ wᵢ βᵢ| × gross`` may not exceed ``fraction × equity``: on a breach the gross
  target is scaled down to meet it and the weights are unchanged. The per-decision ``Σ wᵢ βᵢ`` is recorded
  for every strategy (E-46 reads it); the scale-down acts on hedged books only.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from typing import Final

from cts.config.loader import ConfigError, RiskLimits
from cts.core.types import ZERO, OrderIntent, Position
from cts.portfolio.allocator import AllocatorError
from cts.strategies.portfolio import CloseView, weights_gross

ONE: Final[Decimal] = Decimal(1)
MONEY: Final[Decimal] = Decimal("0.00000001")
WEIGHT_TOLERANCE: Final[Decimal] = Decimal("1e-9")
REASON_BELOW_MIN_NOTIONAL: Final[str] = "below_min_notional"
REASON_NO_PRICE: Final[str] = "no_price"
REASON_ENDED: Final[str] = "ended"
REASON_DELISTING_WINDOW: Final[str] = "delisting_window"
#: The reference symbol of the correlated-exposure factor (docs/HYPOTHESIS_H3.md §7.4; §8.1 ``market_regime_symbol``).
BETA_REFERENCE_SYMBOL: Final[str] = "BTCUSDT"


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
# the allocator's Phase-2 limits (E-45): the net-drift cap and the correlated-exposure factor
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AllocatorLimits:
    """The optional risk-YAML keys the allocator enforces (docs/HYPOTHESIS_H3.md §7.3–§7.4); ``None`` = absent."""

    net_drift_fraction: Decimal | None = None
    btc_equivalent_fraction: Decimal | None = None
    beta_lookback: int | None = None
    beta_min_pairs: int | None = None
    reference_symbol: str = BETA_REFERENCE_SYMBOL

    def __post_init__(self) -> None:
        if self.net_drift_fraction is not None and self.net_drift_fraction <= ZERO:
            raise AllocatorError("net_drift_fraction must be positive when given")
        beta = (self.btc_equivalent_fraction, self.beta_lookback, self.beta_min_pairs)
        if any(v is None for v in beta) != all(v is None for v in beta):
            raise AllocatorError("the correlated-exposure factor needs its fraction, lookback and min pairs together")
        if self.btc_equivalent_fraction is not None:
            assert self.beta_lookback is not None and self.beta_min_pairs is not None
            if self.btc_equivalent_fraction <= ZERO or self.beta_lookback < 2 or self.beta_min_pairs < 2:
                raise AllocatorError("the correlated-exposure factor needs a positive fraction and windows >= 2")
            if self.beta_min_pairs > self.beta_lookback:
                raise AllocatorError("beta_min_pairs cannot exceed beta_lookback")
        if not self.reference_symbol:
            raise AllocatorError("the reference symbol must be named")

    @classmethod
    def from_risk_limits(
        cls, limits: RiskLimits | None, *, reference_symbol: str = BETA_REFERENCE_SYMBOL
    ) -> AllocatorLimits:
        if limits is None:
            return cls(reference_symbol=reference_symbol)
        return cls(
            net_drift_fraction=limits.net_drift_fraction_of_equity_max,
            btc_equivalent_fraction=limits.btc_equivalent_exposure_fraction_max,
            beta_lookback=limits.beta_lookback_decisions,
            beta_min_pairs=limits.beta_min_pairs,
            reference_symbol=reference_symbol,
        )

    @property
    def beta_enabled(self) -> bool:
        return self.btc_equivalent_fraction is not None

    def as_dict(self) -> dict[str, object]:
        return {
            "net_drift_fraction": None if self.net_drift_fraction is None else str(self.net_drift_fraction),
            "btc_equivalent_fraction": None
            if self.btc_equivalent_fraction is None
            else str(self.btc_equivalent_fraction),
            "beta_lookback": self.beta_lookback,
            "beta_min_pairs": self.beta_min_pairs,
            "reference_symbol": self.reference_symbol,
        }


@dataclass(frozen=True, slots=True)
class Beta:
    """``βᵢ`` of one symbol at one decision: the slope, the pairs behind it, and whether the fail-closed rule set it."""

    value: Decimal
    pairs: int
    fail_closed: bool


class BetaEstimator:
    """Per-symbol OLS betas on the reference symbol over the trailing ``lookback`` returns between decision closes.

    At every decision the estimator takes the closes of the symbols that have a bar *at this close*
    (``view.bars``: nothing later than the decision is reachable), forms for each of them the return since the
    previous decision when it also had a bar at that close, pairs it with the reference symbol's return over the
    same two closes, and appends the pair to the symbol's window. A symbol without a bar at a decision loses its
    stored price, so no pair ever spans a gap. ``β = Σ(x − x̄)(y − ȳ) / Σ(x − x̄)²`` with ``x`` the reference's
    returns; **1** when fewer than ``min_pairs`` pairs exist or the reference did not move (fail closed:
    docs/HYPOTHESIS_H3.md §7.4). Decimal arithmetic throughout.
    """

    def __init__(self, lookback: int, min_pairs: int, reference_symbol: str = BETA_REFERENCE_SYMBOL) -> None:
        if lookback < 2 or min_pairs < 2 or min_pairs > lookback:
            raise AllocatorError("beta windows need 2 <= min_pairs <= lookback")
        self.lookback = lookback
        self.min_pairs = min_pairs
        self.reference_symbol = reference_symbol
        self._prev_prices: dict[str, Decimal] = {}
        self._pairs: dict[str, deque[tuple[Decimal, Decimal]]] = {}
        self._decisions = 0

    @property
    def decisions(self) -> int:
        return self._decisions

    def pairs(self, symbol: str) -> int:
        return len(self._pairs.get(symbol, ()))

    def update(self, prices: Mapping[str, Decimal]) -> None:
        """Record the returns from the previous decision's closes to ``prices`` (the closes *at* this decision)."""
        ref_prev = self._prev_prices.get(self.reference_symbol)
        ref_now = prices.get(self.reference_symbol)
        if ref_prev is not None and ref_now is not None and ref_prev > ZERO:
            r_ref = ref_now / ref_prev - ONE
            for symbol in sorted(prices):
                p0 = self._prev_prices.get(symbol)
                p1 = prices[symbol]
                if p0 is None or p0 <= ZERO or p1 <= ZERO:
                    continue
                window = self._pairs.setdefault(symbol, deque(maxlen=self.lookback))
                window.append((p1 / p0 - ONE, r_ref))
        self._prev_prices = {s: p for s, p in prices.items() if p > ZERO}
        self._decisions += 1

    def beta(self, symbol: str) -> Beta:
        window = self._pairs.get(symbol)
        n = 0 if window is None else len(window)
        if window is None or n < self.min_pairs:
            return Beta(ONE, n, True)
        xs = [x for _, x in window]
        ys = [y for y, _ in window]
        x_mean = sum(xs, ZERO) / n
        y_mean = sum(ys, ZERO) / n
        sxx = sum(((x - x_mean) * (x - x_mean) for x in xs), ZERO)
        if sxx == ZERO:
            return Beta(ONE, n, True)
        sxy = sum(((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys, strict=True)), ZERO)
        return Beta(sxy / sxx, n, False)

    def state_dict(self) -> dict[str, object]:
        return {
            "lookback": self.lookback,
            "min_pairs": self.min_pairs,
            "reference_symbol": self.reference_symbol,
            "decisions": self._decisions,
            "prev_prices": {s: str(p) for s, p in sorted(self._prev_prices.items())},
            "pairs": {s: [[str(y), str(x)] for y, x in w] for s, w in sorted(self._pairs.items())},
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        if state.get("lookback") != self.lookback or state.get("min_pairs") != self.min_pairs:
            raise AllocatorError("beta state was saved under different windows")
        if state.get("reference_symbol") != self.reference_symbol:
            raise AllocatorError("beta state was saved under a different reference symbol")
        prices = state.get("prev_prices", {})
        pairs = state.get("pairs", {})
        if not isinstance(prices, Mapping) or not isinstance(pairs, Mapping):
            raise AllocatorError("bad beta state")
        self._prev_prices = {str(s): Decimal(str(p)) for s, p in prices.items()}
        self._pairs = {}
        for symbol, rows in pairs.items():
            if not isinstance(rows, list):
                raise AllocatorError("bad beta state")
            window: deque[tuple[Decimal, Decimal]] = deque(maxlen=self.lookback)
            for row in rows:
                if not isinstance(row, list | tuple) or len(row) != 2:
                    raise AllocatorError("bad beta state")
                window.append((Decimal(str(row[0])), Decimal(str(row[1]))))
            self._pairs[str(symbol)] = window
        self._decisions = int(str(state.get("decisions", 0)))


@dataclass(frozen=True, slots=True)
class DriftTrim:
    """One reduce-only intent the net-drift cap added (docs/HYPOTHESIS_H3.md §7.3), with the drift before and after.

    ``notional_usd`` is the whole reduce-only intent emitted for the name (the plan's own exits on it plus the trim's
    ``cut_usd``); ``residual_usd`` the name's signed post-exit exposure before the trim; ``partial`` is true when a
    full close would have overshot the bound and only the excess ``|drift| − cap`` (floored at the exchange minimum)
    was cut.
    """

    symbol: str
    side: str
    notional_usd: Decimal
    residual_usd: Decimal
    drift_before_usd: Decimal
    drift_after_usd: Decimal
    replaced_intents: int
    cut_usd: Decimal = ZERO
    partial: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "notional_usd": _text(self.notional_usd),
            "residual_usd": _text(self.residual_usd),
            "drift_before_usd": _text(self.drift_before_usd),
            "drift_after_usd": _text(self.drift_after_usd),
            "replaced_intents": self.replaced_intents,
            "cut_usd": _text(self.cut_usd),
            "partial": self.partial,
        }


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
    #: E-45: the strategy's declaration and the two allocator-side limits' records (``None`` when the key is unset)
    hedged_book: bool = True
    net_drift: Mapping[str, object] | None = None
    beta_exposure: Mapping[str, object] | None = None
    drift_trims: tuple[DriftTrim, ...] = ()

    @property
    def intents(self) -> tuple[OrderIntent, ...]:
        return self.reduce_intents + self.open_intents

    @property
    def beta_scaled(self) -> bool:
        return bool(self.beta_exposure is not None and self.beta_exposure.get("scaled"))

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
            "hedged_book": self.hedged_book,
            "net_drift": None if self.net_drift is None else dict(self.net_drift),
            "beta_exposure": None if self.beta_exposure is None else dict(self.beta_exposure),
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
        limits: AllocatorLimits | None = None,
        hedged_book: bool = True,
    ) -> None:
        self.config = config if config is not None else SizingConfig()
        self.min_notional_usd: dict[str, Decimal] = dict(min_notional_usd or {})
        for symbol, value in self.min_notional_usd.items():
            if not isinstance(value, Decimal) or value < ZERO:
                raise AllocatorError(f"min notional of {symbol} must be a non-negative Decimal")
        self.estimator = BasketVolEstimator(self.config.vol_lookback_days, self.config.annualisation_days)
        self.limits = limits if limits is not None else AllocatorLimits()
        self.hedged_book = hedged_book
        self.beta: BetaEstimator | None = None
        if self.limits.beta_enabled:
            assert self.limits.beta_lookback is not None and self.limits.beta_min_pairs is not None
            self.beta = BetaEstimator(
                self.limits.beta_lookback, self.limits.beta_min_pairs, self.limits.reference_symbol
            )
        self.plans = 0
        self.drift_trims = 0
        self.beta_scale_downs = 0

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
        beta_record: dict[str, object] | None = None
        if self.beta is not None:
            gross_target, beta_record = self._beta_scale(weights, view, equity, gross_target)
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
            if symbol in view.delisting_window:
                # §7.6: no intent of the allocator's: the harness closes the position reduce-only, the name has left
                if target != ZERO:
                    skipped.append(SkippedOrder(symbol, _side(target), abs(target), False, REASON_DELISTING_WINDOW))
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
        drift_record: dict[str, object] | None = None
        trims: tuple[DriftTrim, ...] = ()
        if self.limits.net_drift_fraction is not None:
            drift_record, trims = self._net_drift_trim(view, prices, targets, reduce, opens, equity, strategy_id)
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
            hedged_book=self.hedged_book,
            net_drift=drift_record,
            beta_exposure=beta_record,
            drift_trims=trims,
        )

    # ---- the Phase-2 limits (E-45) ----------------------------------------------------

    def _beta_scale(
        self, weights: Mapping[str, Decimal], view: CloseView, equity: Decimal, gross_target: Decimal
    ) -> tuple[Decimal, dict[str, object]]:
        """§7.4: update the betas with this decision's closes; scale a hedged book's gross down on a breach."""
        assert self.beta is not None and self.limits.btc_equivalent_fraction is not None
        self.beta.update({s: b.close for s, b in view.bars.items()})
        betas = {s: self.beta.beta(s) for s, w in sorted(weights.items()) if w != ZERO}
        sum_w_beta = sum((weights[s] * b.value for s, b in betas.items()), ZERO)
        exposure = abs(sum_w_beta) * gross_target
        cap = self.limits.btc_equivalent_fraction * equity
        before = gross_target
        scaled = False
        if self.hedged_book and exposure > cap and abs(sum_w_beta) > ZERO:
            gross_target = (cap / abs(sum_w_beta)).quantize(MONEY, rounding=ROUND_DOWN)
            scaled = True
            self.beta_scale_downs += 1
        record: dict[str, object] = {
            "applies": self.hedged_book,
            "reference_symbol": self.beta.reference_symbol,
            "sum_w_beta": _text(sum_w_beta),
            "btc_equivalent_usd": _text(exposure),
            "cap_usd": _text(cap),
            "breached": exposure > cap,
            "scaled": scaled,
            "gross_target_before_usd": _text(before),
            "gross_target_after_usd": _text(gross_target),
            "betas": {s: _text(b.value) for s, b in betas.items()},
            "pairs": {s: b.pairs for s, b in betas.items()},
            "fail_closed": [s for s, b in betas.items() if b.fail_closed],
        }
        return gross_target, record

    def _net_drift_trim(
        self,
        view: CloseView,
        prices: Mapping[str, Decimal],
        targets: Mapping[str, Decimal],
        reduce: list[OrderIntent],
        opens: list[OrderIntent],
        equity: Decimal,
        strategy_id: str,
    ) -> tuple[dict[str, object], tuple[DriftTrim, ...]]:
        """§7.3: bound |post-exit net − target net|; on a breach close the heavier leg's smallest residuals first."""
        assert self.limits.net_drift_fraction is not None
        current: dict[str, Decimal] = {}
        for symbol, position in view.positions.items():
            price = prices.get(symbol)
            if position.is_flat or price is None or symbol in view.ended:
                continue
            current[symbol] = position.quantity * price
        residual = dict(current)  # the signed exposure of every name once the plan's exits have filled
        for it in reduce:
            # the plan emits a reduce-only intent only for a priced, open, not-ended position (the loop above
            # skips ended names and names without a price before any intent), so every exit has a current exposure
            assert it.symbol in residual, f"reduce-only intent for {it.symbol} without a current exposure"
            signed = it.notional_usd if it.side == "buy" else -it.notional_usd
            residual[it.symbol] = residual[it.symbol] + signed
        target_net = sum(targets.values(), ZERO)
        current_net = sum(current.values(), ZERO)
        post_exit_net = sum(residual.values(), ZERO)
        cap = self.limits.net_drift_fraction * equity
        drift = post_exit_net - target_net
        trims: list[DriftTrim] = []
        if self.hedged_book and abs(drift) > cap:
            heavy = ONE if drift > ZERO else -ONE
            candidates = sorted(
                (s for s, r in residual.items() if r != ZERO and (r > ZERO) == (heavy > ZERO)),
                key=lambda s: (abs(residual[s]), s),
            )
            for symbol in candidates:
                if abs(drift) <= cap:
                    break
                before = drift
                r = residual[symbol]  # signed, with the sign of the drift (the heavier leg)
                exposure = current[symbol]
                planned_exits = abs(exposure) - abs(r)  # the plan's own reduce-only notional on this name
                excess = abs(drift) - cap
                if abs(r) > abs(drift) + cap:
                    # a full close would overshoot past the bound on the other side: cut exactly the excess (at least
                    # the exchange minimum, so that no dust order is asked; the remainder stays above 2 × cap)
                    cut = min(max(excess, self.min_notional(symbol)), abs(r))
                    partial = True
                else:
                    cut = abs(r)
                    partial = False
                replaced = [it for it in reduce if it.symbol == symbol] + [it for it in opens if it.symbol == symbol]
                reduce[:] = [it for it in reduce if it.symbol != symbol]
                opens[:] = [it for it in opens if it.symbol != symbol]
                notional = min(planned_exits + cut, abs(exposure))
                close = _intent(view.close_time_ms, symbol, strategy_id, _side(-exposure), notional, True)
                reduce.append(close)
                drift = before - heavy * cut
                trims.append(
                    DriftTrim(
                        symbol, close.side, notional, r, before, drift, len(replaced), cut_usd=cut, partial=partial
                    )
                )
                residual[symbol] = r - heavy * cut
                if partial:
                    break  # the bound holds (|drift| ≤ cap): a trim is applied only while it reduces |drift|
            reduce.sort(key=lambda it: it.symbol)  # every reduce-only intent first, in symbol order (10.4)
            self.drift_trims += len(trims)
        record: dict[str, object] = {
            "applies": self.hedged_book,
            "target_net_usd": _text(target_net),
            "current_net_usd": _text(current_net),
            "post_exit_net_usd": _text(post_exit_net),
            "cap_usd": _text(cap),
            "drift_before_usd": _text(post_exit_net - target_net),
            "drift_after_usd": _text(drift),
            "breached": abs(post_exit_net - target_net) > cap,
            "trims": [t.to_dict() for t in trims],
        }
        return record, tuple(trims)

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
        return {
            "kind": "weights",
            "plans": self.plans,
            "estimator": self.estimator.state_dict(),
            "hedged_book": self.hedged_book,
            "limits": self.limits.as_dict(),
            "beta": None if self.beta is None else self.beta.state_dict(),
            "drift_trims": self.drift_trims,
            "beta_scale_downs": self.beta_scale_downs,
        }

    def load_state(self, state: Mapping[str, object]) -> None:
        est = state.get("estimator", {})
        if not isinstance(est, Mapping):
            raise AllocatorError("bad allocator state")
        self.estimator.load_state(est)
        self.plans = int(str(state.get("plans", 0)))
        beta_state = state.get("beta")
        if beta_state is not None:
            if self.beta is None or not isinstance(beta_state, Mapping):
                raise AllocatorError("beta state without a beta estimator (different limits)")
            self.beta.load_state(beta_state)
        elif self.beta is not None and "beta" in state:
            raise AllocatorError("the saved allocator had no beta estimator (different limits)")
        self.drift_trims = int(str(state.get("drift_trims", 0)))
        self.beta_scale_downs = int(str(state.get("beta_scale_downs", 0)))


def _side(signed: Decimal) -> str:
    return "buy" if signed > ZERO else "sell"


def _text(value: Decimal) -> str:
    """Plain decimal text without an exponent (``0E-8`` → ``0``, ``1E+3`` → ``1000``) for the E-45 records."""
    return format(value.normalize(), "f") if value != ZERO else "0"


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
    "BETA_REFERENCE_SYMBOL",
    "MONEY",
    "REASON_BELOW_MIN_NOTIONAL",
    "REASON_DELISTING_WINDOW",
    "REASON_ENDED",
    "REASON_NO_PRICE",
    "AllocationPlan",
    "AllocatorLimits",
    "BasketVolEstimator",
    "Beta",
    "BetaEstimator",
    "DriftTrim",
    "SizingConfig",
    "SkippedOrder",
    "WeightsAllocator",
    "intents_in_order",
    "unit_weights",
]
