"""Family H3: cross-sectional funding-rate carry and its baselines as portfolio strategies (task E-44 item 3).

Every strategy here implements :class:`~cts.strategies.portfolio.PortfolioStrategy`: at the **decision close**
of each day — the close of the bar that opened at ``decision_hour_utc`` (placeholder 0: the 00:00–01:00 UTC
bar, so the 00:00 settlement is known and the fills happen at the 01:00 open) — it answers with target
weights; at every other close it answers ``None`` and the book is held (no intraday changes). The universe of
the day is the causal :class:`~cts.portfolio.universe.DailyUniverse` of ``params.universe``.

``rank_carry`` (H3a). The signal of a symbol is its **realised funding rate per day** over the trailing
``signal.lookback_days`` (placeholder 3): ``Σ rate_i / Σ interval_i`` over the settlements known at the close
whose instant lies in ``(close − lookback, close]``, with ``interval_i`` in days — the time-weighted mean of
the per-day-equivalent rate of each settlement, so a 4 h symbol paying 0.01 % eight times a day and an 8 h
symbol paying 0.02 % three times a day compare by what they pay per day (DATA_NOTES §9: intervals are per
symbol and per date; the brief's "time-weighted mean realised funding rate" is read as this per-day rate;
E-47 fixes the definition). A symbol without a settlement in the window has no signal and is not ranked.
The ranked universe (highest funding first, ties by name) gives the legs: **short the top quantile, long the
bottom quantile** (``legs.entry_quantile``, placeholder 0.2; leg size ``⌊q × n⌉`` with ``n`` ranked names),
equal dollar weight within a leg, legs of equal gross (``∓ ½ / n_leg``), so the weights sum to zero and their
absolute sum to one. When either leg would be empty, both are (dollar neutrality cannot hold with one leg).

``rank_carry_buffered`` (H3b). As H3a, with a rank buffer: a name **enters** a leg when it is in the top or
bottom ``entry_quantile`` and **leaves** only when it falls outside the top or bottom ``exit_quantile``
(placeholder 0.4), ranks measured in the day's ranked universe; a name that leaves the universe leaves its
leg; a name qualifying for both legs is dropped from both (fail closed).

Baselines: ``market_ew`` (equal-weight long of the day's universe), ``market_vol_targeted`` (the same weights
through the volatility target, set in its YAML), ``naive_carry`` (short every universe name whose last
settlement rate is positive, long every one whose rate is negative, equal weights, no ranking, not
dollar-neutral), ``btc_buy_hold`` and ``flat`` (the single-symbol baselines of the catalog wrapped into a
portfolio strategy: a weight of +1, −1 or 0 whenever their target changes).

Every parameter is configuration with the proposal's placeholders (``config/strategies/*.yaml``); the
pre-registration (E-47) fixes them and nothing here is tuned on data. Import boundary: no risk engine,
no execution layer (``tests/test_import_boundaries.py``).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import ClassVar, Final

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Position, Regime
from cts.portfolio.universe import DailyUniverse, UniverseParams, UniverseSelection
from cts.strategies.base import BaseStrategy
from cts.strategies.baselines.buy_hold import BuyHoldStrategy
from cts.strategies.baselines.flat import FlatStrategy
from cts.strategies.portfolio import CloseView, FundingKnown, weights_gross

ONE: Final[Decimal] = Decimal(1)
HALF: Final[Decimal] = Decimal("0.5")
WEIGHT_TOLERANCE: Final[Decimal] = Decimal("1e-9")


class PortfolioStrategyError(ValueError):
    """Bad variant or parameters, or a view stream that violates the contract."""


def _dec(params: Mapping[str, object], path: tuple[str, ...], default: Decimal, source: str) -> Decimal:
    node: object = params
    for key in path:
        if not isinstance(node, Mapping) or key not in node:
            return default
        node = node[key]
    if isinstance(node, bool) or not isinstance(node, int | float | str):
        raise ConfigError(f"{source}: params.{'.'.join(path)} must be a number, got {node!r}")
    value = Decimal(str(node))
    if not value.is_finite():
        raise ConfigError(f"{source}: params.{'.'.join(path)} must be finite")
    return value


def _int(params: Mapping[str, object], path: tuple[str, ...], default: int, source: str) -> int:
    node: object = params
    for key in path:
        if not isinstance(node, Mapping) or key not in node:
            return default
        node = node[key]
    if isinstance(node, bool) or not isinstance(node, int):
        raise ConfigError(f"{source}: params.{'.'.join(path)} must be an integer, got {node!r}")
    return node


# --------------------------------------------------------------------------------------
# the signal and the legs (pure functions, tested on their own)
# --------------------------------------------------------------------------------------


def funding_rate_per_day(known: FundingKnown, close_ms: int, lookback_ms: int) -> tuple[Decimal | None, int]:
    """``(Σ rate / Σ interval_days, count)`` over the settlements in ``(close − lookback, close]``, or ``(None, 0)``.

    Each settlement's rate is spread over the period it covered (its ``interval_ms``), so the result is the
    realised funding **per day**: comparable across 1 h, 2 h, 4 h and 8 h schedules and across schedule
    changes inside the window. Only settlements the view knows at the close are reachable (``known``).
    """
    window = known.since(close_ms - lookback_ms)
    if not window:
        return None, 0
    total_rate = sum((s.rate for s in window), ZERO)
    covered_ms = sum(s.interval_ms for s in window)
    return total_rate * MS_PER_DAY / Decimal(covered_ms), len(window)


def leg_size(n: int, quantile: Decimal) -> int:
    """``⌊quantile × n⌉``: the number of names in a leg of a ranked universe of ``n`` (0 when too few)."""
    return int(Decimal(n) * quantile)


def select_legs(
    ranked: Sequence[str],
    entry_quantile: Decimal,
    exit_quantile: Decimal,
    *,
    previous_short: Sequence[str] = (),
    previous_long: Sequence[str] = (),
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(short leg, long leg)`` from the universe ranked highest-funding first, with the rank buffer.

    A name enters the short leg when its rank from the top is within ``⌊entry × n⌉`` and stays while it is
    within ``⌊exit × n⌉``; the long leg mirrors it from the bottom. With ``exit == entry`` there is no
    buffer (H3a). Legs are returned in rank order (shorts from the top, longs from the bottom). A name
    qualifying for both legs is dropped from both.
    """
    n = len(ranked)
    k_in = leg_size(n, entry_quantile)
    k_out = leg_size(n, exit_quantile)
    from_top = {s: i + 1 for i, s in enumerate(ranked)}
    from_bottom = {s: n - i for i, s in enumerate(ranked)}
    prev_short = set(previous_short)
    prev_long = set(previous_long)
    shorts = {s for s in ranked if from_top[s] <= k_in or (s in prev_short and from_top[s] <= k_out)}
    longs = {s for s in ranked if from_bottom[s] <= k_in or (s in prev_long and from_bottom[s] <= k_out)}
    both = shorts & longs
    shorts -= both
    longs -= both
    return (
        tuple(s for s in ranked if s in shorts),
        tuple(s for s in reversed(ranked) if s in longs),
    )


def dollar_neutral_weights(shorts: Sequence[str], longs: Sequence[str]) -> dict[str, Decimal]:
    """``−½/n_S`` per short and ``+½/n_L`` per long: sum zero, absolute sum one; empty when a leg is empty."""
    if not shorts or not longs:
        return {}
    ws = -HALF / len(shorts)
    wl = HALF / len(longs)
    out = {s: ws for s in shorts}
    out.update({s: wl for s in longs})
    return out


def equal_weights(symbols: Sequence[str], sign: Decimal = ONE) -> dict[str, Decimal]:
    if not symbols:
        return {}
    w = sign / len(symbols)
    return {s: w for s in symbols}


# --------------------------------------------------------------------------------------
# base class
# --------------------------------------------------------------------------------------


class PortfolioStrategyBase(ABC):
    """Daily decisions at the decision close, ``None`` otherwise; validation, records and checkpoints."""

    strategy: ClassVar[str]
    variants: ClassVar[tuple[str, ...]] = ("default",)
    uses_universe: ClassVar[bool] = True
    #: E-45 (docs/HYPOTHESIS_H3.md §5, §7.3–§7.4): a hedged book is subject to the net-drift cap and the
    #: correlated-exposure factor; a passive long baseline declares ``False`` (its market exposure is its definition).
    #: The default is the fail-closed one: a strategy that says nothing is treated as hedged and the limits apply.
    hedged_book: ClassVar[bool] = True

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        if variant not in self.variants:
            raise PortfolioStrategyError(f"{self.strategy}: unknown variant {variant!r}; one of {self.variants}")
        self._variant = variant
        self._params: Mapping[str, object] = dict(params or {})
        self._source = source
        hour = _int(self._params, ("decision_hour_utc",), 0, source)
        if not 0 <= hour <= 23:
            raise ConfigError(f"{source}: params.decision_hour_utc must lie in 0 … 23")
        self.decision_hour_utc = hour
        self.universe = DailyUniverse(UniverseParams.from_params(self._params, source)) if self.uses_universe else None
        invert = self._params.get("invert_direction", False)
        if not isinstance(invert, bool):
            raise ConfigError(f"{source}: params.invert_direction must be a boolean")
        self.inverted = invert
        self._last_close_time_ms: int | None = None
        self._decisions = 0
        self._last_record: dict[str, object] = {}

    # ---- identity -----------------------------------------------------------------------

    @property
    def strategy_id(self) -> str:
        """``<strategy>/<variant>``, plus ``+inverted`` under ``params.invert_direction`` (T10, as the H1 base)."""
        base = f"{self.strategy}/{self._variant}"
        return base + "+inverted" if self.inverted else base

    @property
    def variant(self) -> str:
        return self._variant

    @property
    def params(self) -> Mapping[str, object]:
        return self._params

    @property
    def decisions(self) -> int:
        return self._decisions

    # ---- the contract -------------------------------------------------------------------

    def is_decision_close(self, close_time_ms: int) -> bool:
        """True at the close of the hourly bar that opened at ``decision_hour_utc``."""
        return (close_time_ms + 1) % MS_PER_DAY == ((self.decision_hour_utc + 1) % 24) * MS_PER_HOUR

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None:
        if self._last_close_time_ms is not None and view.close_time_ms <= self._last_close_time_ms:
            raise PortfolioStrategyError(
                f"closes must arrive in order: {view.close_time_ms} after {self._last_close_time_ms}"
            )
        self._last_close_time_ms = view.close_time_ms
        if not self.is_decision_close(view.close_time_ms):
            return None
        weights = self._decide(view)
        if self.inverted:
            # the inverted-signal sanity run of T10 (docs/HYPOTHESIS_H3.md §8: long the top quantile, short the
            # bottom): every weight flips sign, the record keeps the ranking the sign was flipped on
            weights = {s: -w for s, w in weights.items()}
            self._last_record = {**self._last_record, "inverted": True}
        for symbol, w in weights.items():
            if not isinstance(w, Decimal) or not w.is_finite():
                raise PortfolioStrategyError(f"{self.strategy_id}: weight of {symbol!r} is not a finite Decimal")
        if weights_gross(weights) > ONE + WEIGHT_TOLERANCE:
            raise PortfolioStrategyError(f"{self.strategy_id}: absolute weights sum above one")
        self._decisions += 1
        return weights

    @abstractmethod
    def _decide(self, view: CloseView) -> dict[str, Decimal]: ...

    def decision_record(self) -> Mapping[str, object]:
        """Diagnostics of the last decision (universe size, legs, …) for ``allocations.jsonl``."""
        return dict(self._last_record)

    def _select_universe(self, view: CloseView) -> UniverseSelection:
        assert self.universe is not None
        return self.universe.select(
            view.day_start_ms, view.daily_quote_volume, excluded=view.ended, in_delisting_window=view.delisting_window
        )

    # ---- checkpointing ------------------------------------------------------------------

    def state_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "last_close_time_ms": self._last_close_time_ms,
            "decisions": self._decisions,
            "extra": self._extra_state(),
        }

    def load_state(self, state: dict[str, object]) -> None:
        if state.get("strategy_id") != self.strategy_id:
            raise PortfolioStrategyError("state belongs to a different strategy")
        last = state.get("last_close_time_ms")
        if last is not None and (isinstance(last, bool) or not isinstance(last, int)):
            raise PortfolioStrategyError("last_close_time_ms must be int or None")
        extra = state.get("extra", {})
        if not isinstance(extra, dict):
            raise PortfolioStrategyError("extra must be a mapping")
        self._load_extra(extra)
        self._last_close_time_ms = last
        self._decisions = int(str(state.get("decisions", 0)))

    def _extra_state(self) -> dict[str, object]:
        return {}

    def _load_extra(self, extra: dict[str, object]) -> None:
        return None


# --------------------------------------------------------------------------------------
# ranked legs: the leg logic shared by H3a / H3b and (E-51) by H4a / H4b of cts.strategies.momentum
# --------------------------------------------------------------------------------------


class RankedLegsStrategy(PortfolioStrategyBase):
    """A ranked universe cut into a short leg and a long leg at the decision close.

    The subclass supplies the signal (:meth:`_signals`) and says which end of the ranking it shorts
    (:attr:`short_highest`: carry shorts the highest funding and longs the lowest; momentum, E-51, shorts the
    lowest return and longs the highest — carry's rule on the negated signal, so ties resolve identically).
    The quantile legs, the rank buffer, the dollar-neutral weights, the record and the leg state live here once.
    """

    buffered: ClassVar[bool] = False
    #: ``True``: the highest signal is ranked first and shorted (carry); ``False``: the lowest is (momentum)
    short_highest: ClassVar[bool] = True
    #: the record key of the per-symbol signal values, in rank order
    signal_record_key: ClassVar[str] = "signal"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        p = self._params
        self.entry_quantile = _dec(p, ("legs", "entry_quantile"), Decimal("0.2"), source)
        self.exit_quantile = _dec(p, ("legs", "exit_quantile"), self.entry_quantile, source)
        if not (ZERO < self.entry_quantile <= self.exit_quantile <= HALF):
            raise ConfigError(f"{source}: need 0 < legs.entry_quantile <= legs.exit_quantile <= 0.5")
        if self.buffered and self.exit_quantile <= self.entry_quantile:
            raise ConfigError(f"{source}: {self.strategy} needs legs.exit_quantile > legs.entry_quantile")
        if not self.buffered and self.exit_quantile != self.entry_quantile:
            raise ConfigError(f"{source}: {self.strategy} has no buffer: legs.exit_quantile must equal entry_quantile")
        self._short: tuple[str, ...] = ()
        self._long: tuple[str, ...] = ()

    @property
    def legs(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return self._short, self._long

    @abstractmethod
    def _signals(self, view: CloseView, universe: Sequence[str]) -> tuple[dict[str, Decimal], dict[str, object]]:
        """The signal of every universe symbol that has one (the others are not ranked), and extra record entries."""

    def ranked(self, signals: Mapping[str, Decimal]) -> list[str]:
        """The signalled names in **short-first** order, ties by name: highest signal first when the strategy
        shorts the highest, lowest first otherwise (:func:`select_legs` shorts from the top, longs from the bottom)."""
        return sorted(signals, key=lambda s: (-signals[s] if self.short_highest else signals[s], s))

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        signals, extra = self._signals(view, universe.symbols)
        ranked = self.ranked(signals)
        shorts, longs = select_legs(
            ranked,
            self.entry_quantile,
            self.exit_quantile,
            previous_short=self._short if self.buffered else (),
            previous_long=self._long if self.buffered else (),
        )
        weights = dollar_neutral_weights(shorts, longs)
        self._short, self._long = (shorts, longs) if weights else ((), ())
        self._last_record = {
            **universe.record(),
            "ranked": len(ranked),
            "no_signal": sorted(set(universe.symbols) - set(signals)),
            "leg_size": leg_size(len(ranked), self.entry_quantile),
            "short_leg": list(shorts),
            "long_leg": list(longs),
            self.signal_record_key: {s: str(signals[s]) for s in ranked},
            **extra,
        }
        return weights

    def _extra_state(self) -> dict[str, object]:
        return {"short": list(self._short), "long": list(self._long)}

    def _load_extra(self, extra: dict[str, object]) -> None:
        short = extra.get("short", [])
        long = extra.get("long", [])
        if not isinstance(short, list) or not isinstance(long, list):
            raise PortfolioStrategyError("legs must be lists")
        self._short = tuple(str(s) for s in short)
        self._long = tuple(str(s) for s in long)


# --------------------------------------------------------------------------------------
# H3a / H3b
# --------------------------------------------------------------------------------------


class RankCarryStrategy(RankedLegsStrategy):
    """H3a ``rank_carry``: short the top quantile of the realised per-day funding rate, long the bottom one."""

    strategy = "rank_carry"
    signal_record_key = "signal_per_day"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        lookback_days = _dec(self._params, ("signal", "lookback_days"), Decimal(3), source)
        if lookback_days <= ZERO:
            raise ConfigError(f"{source}: params.signal.lookback_days must be > 0")
        self.lookback_ms = int(lookback_days * MS_PER_DAY)

    def signals(self, view: CloseView, universe: Sequence[str]) -> tuple[dict[str, Decimal], dict[str, int]]:
        """Per-day funding rate per universe symbol with a settlement in the window; the settlement counts too."""
        out: dict[str, Decimal] = {}
        counts: dict[str, int] = {}
        for symbol in universe:
            value, n = funding_rate_per_day(view.funding[symbol], view.close_time_ms, self.lookback_ms)
            if value is not None:
                out[symbol] = value
                counts[symbol] = n
        return out, counts

    def _signals(self, view: CloseView, universe: Sequence[str]) -> tuple[dict[str, Decimal], dict[str, object]]:
        signals, counts = self.signals(view, universe)
        return signals, {"settlements_in_window": counts}


class RankCarryBufferedStrategy(RankCarryStrategy):
    """H3b ``rank_carry_buffered``: H3a with the rank buffer.

    A name enters a leg inside ``legs.entry_quantile`` and leaves it only outside ``legs.exit_quantile``.
    """

    strategy = "rank_carry_buffered"
    buffered = True


# --------------------------------------------------------------------------------------
# baselines
# --------------------------------------------------------------------------------------


class MarketEqualWeightStrategy(PortfolioStrategyBase):
    """``market_ew``: long every name of the day's universe with equal weight (gross one), rebalanced daily."""

    strategy = "market_ew"
    hedged_book = False  # §5: a passive long baseline; its target net is its gross

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        self._last_record = {**universe.record(), "long_leg": list(universe.symbols), "short_leg": []}
        return equal_weights(universe.symbols)


class MarketVolTargetedStrategy(MarketEqualWeightStrategy):
    """``market_vol_targeted``: the weights of ``market_ew``; its YAML switches the allocator's volatility target on."""

    strategy = "market_vol_targeted"


class NaiveCarryStrategy(PortfolioStrategyBase):
    """``naive_carry``: the sign of the last settlement rate, equal weights, no ranking, not dollar-neutral."""

    strategy = "naive_carry"

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        shorts: list[str] = []
        longs: list[str] = []
        no_signal: list[str] = []
        for symbol in universe.symbols:
            last = view.funding[symbol].last()
            if last is None or last.rate == ZERO:
                no_signal.append(symbol)
            elif last.rate > ZERO:
                shorts.append(symbol)
            else:
                longs.append(symbol)
        n = len(shorts) + len(longs)
        weights: dict[str, Decimal] = {}
        if n:
            weights.update({s: -ONE / n for s in shorts})
            weights.update({s: ONE / n for s in longs})
        self._last_record = {
            **universe.record(),
            "short_leg": shorts,
            "long_leg": longs,
            "no_signal": no_signal,
        }
        return weights


class SingleSymbolPortfolioStrategy(PortfolioStrategyBase):
    """A single-symbol :class:`~cts.strategies.base.BaseStrategy` as a portfolio strategy on ``params.symbol``.

    The inner strategy sees the symbol's bar at every close it has one; its target maps to a weight of
    ``+1`` (long), ``−1`` (short) or nothing (flat), returned when the target changes or while the book is
    not yet at the target inside the window (a target first seen in the warm-up is acted on at the first
    in-window close), so a buy-and-hold trades once and a flat baseline never. Decisions are not tied to the
    decision hour: the baseline enters where its single-symbol twin does.
    """

    inner_class: ClassVar[type[BaseStrategy]]
    uses_universe = False
    hedged_book = False  # §5: the single-symbol baselines (btc_buy_hold, flat) are passive

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        symbol = self._params.get("symbol", "BTCUSDT")
        if not isinstance(symbol, str) or not symbol:
            raise ConfigError(f"{source}: params.symbol must be a non-empty string")
        self.symbol = symbol
        self.inner = self.inner_class(self.inner_class.variants[0], symbol, self._params)
        self._last_weights: dict[str, Decimal] | None = None

    def on_close(self, view: CloseView) -> Mapping[str, Decimal] | None:
        if self._last_close_time_ms is not None and view.close_time_ms <= self._last_close_time_ms:
            raise PortfolioStrategyError("closes must arrive in order")
        self._last_close_time_ms = view.close_time_ms
        bar = view.bars.get(self.symbol)
        if bar is None:
            return None
        position = view.positions.get(self.symbol, Position.flat(self.symbol))
        signal = self.inner.on_bar(
            bar, view.structure.get(self.symbol), view.regime.get(self.symbol, Regime.UNKNOWN), position
        )
        if signal is None:
            return None
        weights: dict[str, Decimal] = {}
        if signal.target_direction == "long":
            weights = {self.symbol: ONE}
        elif signal.target_direction == "short":
            weights = {self.symbol: -ONE}
        # a new decision when the target changes, or (inside the window) while the book is not at the target yet:
        # a target first seen during the warm-up must still be acted on at the first in-window close
        unchanged = self._last_weights is not None and weights == self._last_weights
        at_target = position.direction == signal.target_direction
        if unchanged and (not view.in_window or at_target):
            return None
        self._last_weights = weights
        self._decisions += 1
        self._last_record = {"target_direction": signal.target_direction, "symbol": self.symbol}
        return weights

    def _decide(self, view: CloseView) -> dict[str, Decimal]:  # pragma: no cover - on_close is overridden
        return dict(self._last_weights or {})

    def _extra_state(self) -> dict[str, object]:
        return {
            "inner": self.inner.state_dict(),
            "last_weights": None if self._last_weights is None else {s: str(w) for s, w in self._last_weights.items()},
        }

    def _load_extra(self, extra: dict[str, object]) -> None:
        inner = extra.get("inner")
        if isinstance(inner, dict):
            self.inner.load_state(inner)
        last = extra.get("last_weights")
        if last is None:
            self._last_weights = None
        elif isinstance(last, Mapping):
            self._last_weights = {str(s): Decimal(str(w)) for s, w in last.items()}
        else:
            raise PortfolioStrategyError("last_weights must be a mapping or None")


class BtcBuyHoldPortfolioStrategy(SingleSymbolPortfolioStrategy):
    """``btc_buy_hold``: the ``buy_hold`` baseline on ``params.symbol`` (BTCUSDT) as a portfolio of one weight."""

    strategy = "btc_buy_hold"
    inner_class = BuyHoldStrategy


class FlatPortfolioStrategy(SingleSymbolPortfolioStrategy):
    """``flat``: no exposure, ever (the ``flat`` baseline as a portfolio strategy)."""

    strategy = "flat"
    inner_class = FlatStrategy


PORTFOLIO_STRATEGY_CLASSES: Final[Mapping[str, type[PortfolioStrategyBase]]] = {
    cls.strategy: cls
    for cls in (
        RankCarryStrategy,
        RankCarryBufferedStrategy,
        MarketEqualWeightStrategy,
        MarketVolTargetedStrategy,
        NaiveCarryStrategy,
        BtcBuyHoldPortfolioStrategy,
        FlatPortfolioStrategy,
    )
}


__all__ = [
    "PORTFOLIO_STRATEGY_CLASSES",
    "BtcBuyHoldPortfolioStrategy",
    "FlatPortfolioStrategy",
    "MarketEqualWeightStrategy",
    "MarketVolTargetedStrategy",
    "NaiveCarryStrategy",
    "PortfolioStrategyBase",
    "PortfolioStrategyError",
    "RankCarryBufferedStrategy",
    "RankCarryStrategy",
    "RankedLegsStrategy",
    "SingleSymbolPortfolioStrategy",
    "dollar_neutral_weights",
    "equal_weights",
    "funding_rate_per_day",
    "leg_size",
    "select_legs",
]
