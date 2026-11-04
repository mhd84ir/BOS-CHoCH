"""Family H4: cross-sectional price momentum on the H3 infrastructure (task E-51).

The three strategies here are :class:`~cts.strategies.portfolio.PortfolioStrategy` implementations on the
base classes of :mod:`cts.strategies.carry`: decided at family H3's **decision close** — the close of the
hourly bar that opened at ``decision_hour_utc`` (placeholder 0: the 00:00–01:00 UTC bar, fills at the 01:00
open) — over the same causal :class:`~cts.portfolio.universe.DailyUniverse`, ``None`` at every other close.

**The signal.** Per universe symbol, the close-to-close return over the trailing ``signal.lookback_days``
completed UTC days ending ``signal.skip_days`` days before the decision day: with ``d`` the decision day and
``C(k)`` the close of the last 1h bar of completed day ``k`` (``view.daily_close``, the causal daily close
series of E-51), ``signal = C(d − 1 − skip) / C(d − 1 − skip − lookback) − 1`` — at the placeholders 21 and 1
(the classic "21-1": the most recent completed day ``d − 1`` is skipped) ``C(d − 2) / C(d − 23) − 1``. Both
closes must be observed on exactly those days: a symbol with either day missing has no signal, is not
ranked and is recorded under ``no_signal``; nothing is interpolated. The decision day itself is never part of
the signal, whatever the decision hour. ``Decimal`` arithmetic throughout.

``rank_momentum`` (H4a) is ``rank_carry`` with the price signal and the sign reversed: the ranked universe
gives **the top quantile to the long leg and the bottom quantile to the short leg** (carry shorts the top),
equal dollar weight within a leg, legs of equal gross (``± ½ / n_leg``), dollar-neutral; formally carry's leg
rule on the negated signal, so ties resolve as carry's do (:class:`~cts.strategies.carry.RankedLegsStrategy`).
``rank_momentum_buffered`` (H4b) adds the rank buffer of ``rank_carry_buffered``: a name enters a leg inside
``legs.entry_quantile`` and leaves it only outside ``legs.exit_quantile``. ``naive_momentum`` is the
mechanistic twin of ``naive_carry`` with ``naive_carry``'s conventions kept to the letter: no ranking, long
every universe name whose signal is positive, short every name whose signal is negative, equal weights
``± 1 / n`` over the ``n`` names with a non-zero signal, not dollar-neutral (a zero signal is no signal).

**The funding regime's statistic (2026-11-04).** Family H4 keeps the funding regime of ``docs/HYPOTHESIS_H3.md``
§4.2 for T8's second family of slices and for E5: the universe median of the realised funding rate per day (H3
§1.2, :func:`cts.strategies.carry.funding_rate_per_day`) over the trailing **3 days** — §4.2's own definition,
fixed by :data:`FUNDING_REGIME_LOOKBACK_DAYS` and independent of every H4 parameter. A momentum run has no
funding signal, so every strategy here records that quantity for the day's universe under
:data:`FUNDING_PER_DAY_KEY` (``funding_per_day``: name → ``str(Decimal)``, in name order, the shape of carry's
``signal_per_day``), computed from ``view.funding``, which is causal by construction (a settlement after the
decision close is unreachable). ``cts.analytics.regimes.funding_regime`` reads it where a record has no
``signal_per_day``; the quantity is the universe's, not the signal's, so a carry run and a momentum run on the
same data label every decision day alike. It enters no weight.

Every value is configuration with the placeholders of ``docs/decisions/h4_proposal.md`` §3
(``config/strategies/rank_momentum*.yaml``, ``naive_momentum.yaml``), DRAFT until the H4 document (E-52)
fixes them; nothing here is tuned on data. Import boundary: no risk engine, no execution layer
(``tests/test_import_boundaries.py``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO
from cts.strategies.carry import ONE, PortfolioStrategyBase, RankedLegsStrategy, _int, funding_rate_per_day
from cts.strategies.portfolio import CloseView, DailyCloseKnown

#: The proposal's placeholders (docs/decisions/h4_proposal.md §3): the "21-1" rule.
DEFAULT_LOOKBACK_DAYS: Final[int] = 21
DEFAULT_SKIP_DAYS: Final[int] = 1
#: docs/HYPOTHESIS_H3.md §4.2 via §1.2: the funding regime's per-day rate is read over the trailing 3 days. Fixed —
#: not a parameter of family H4 (``signal.*`` is the price signal) and not read from any YAML (module docstring).
FUNDING_REGIME_LOOKBACK_DAYS: Final[int] = 3
#: the decision-record key of the universe's realised funding rate per day (name → ``str(Decimal)``, name order)
FUNDING_PER_DAY_KEY: Final[str] = "funding_per_day"


# --------------------------------------------------------------------------------------
# the signal (pure functions, tested on their own)
# --------------------------------------------------------------------------------------


def trailing_return(known: DailyCloseKnown, start_day_ms: int, end_day_ms: int) -> Decimal | None:
    """``C(end) / C(start) − 1`` from the completed days known at the close, or ``None``.

    Both closes must be observed on exactly those UTC days (a missing day is never interpolated), and only
    days completed by the view's close are reachable through ``known``; a start close of zero gives no signal.
    """
    end = known.close_on(end_day_ms)
    start = known.close_on(start_day_ms)
    if end is None or start is None or start <= ZERO:
        return None
    return end / start - ONE


@dataclass(frozen=True, slots=True)
class MomentumSignal:
    """The ``signal`` block: the return over ``lookback_days`` completed days ending ``skip_days`` before day ``d``."""

    lookback_days: int = DEFAULT_LOOKBACK_DAYS
    skip_days: int = DEFAULT_SKIP_DAYS

    @classmethod
    def from_params(cls, params: Mapping[str, object], source: str) -> MomentumSignal:
        lookback = _int(params, ("signal", "lookback_days"), DEFAULT_LOOKBACK_DAYS, source)
        skip = _int(params, ("signal", "skip_days"), DEFAULT_SKIP_DAYS, source)
        if lookback < 1:
            raise ConfigError(f"{source}: params.signal.lookback_days must be >= 1")
        if skip < 0:
            raise ConfigError(f"{source}: params.signal.skip_days must be >= 0")
        return cls(lookback, skip)

    def window(self, decision_day_start_ms: int) -> tuple[int, int]:
        """``(start day, end day)`` of the signal on decision day ``d``: ``d−1−skip−lookback`` and ``d−1−skip``."""
        end = decision_day_start_ms - (1 + self.skip_days) * MS_PER_DAY
        return end - self.lookback_days * MS_PER_DAY, end

    def record(self, decision_day_start_ms: int) -> dict[str, object]:
        """The two days the signal was read on (the same for every symbol of the decision)."""
        start, end = self.window(decision_day_start_ms)
        return {"signal_window": {"start_day_ms": start, "end_day_ms": end}}

    def values(self, view: CloseView, universe: Sequence[str]) -> dict[str, Decimal]:
        """The trailing return of every universe symbol whose two closes are observed (the others have none)."""
        start, end = self.window(view.day_start_ms)
        out: dict[str, Decimal] = {}
        for symbol in universe:
            value = trailing_return(view.daily_close[symbol], start, end)
            if value is not None:
                out[symbol] = value
        return out


# --------------------------------------------------------------------------------------
# the funding regime's statistic (not a signal; module docstring)
# --------------------------------------------------------------------------------------


def universe_funding_per_day(
    view: CloseView, universe: Sequence[str], lookback_days: int = FUNDING_REGIME_LOOKBACK_DAYS
) -> dict[str, Decimal]:
    """The realised funding rate per day of every universe symbol with a settlement in ``(close − lookback, close]``.

    :func:`cts.strategies.carry.funding_rate_per_day` on ``view.funding`` (causal by construction: nothing after the
    close is reachable through it), in name order. A symbol without a settlement in the window, or without a funding
    history in the view, has no entry — exactly the names carry would rank at this lookback.
    """
    lookback_ms = lookback_days * MS_PER_DAY
    out: dict[str, Decimal] = {}
    for symbol in sorted(universe):
        known = view.funding.get(symbol)
        if known is None:
            continue
        value, _count = funding_rate_per_day(known, view.close_time_ms, lookback_ms)
        if value is not None:
            out[symbol] = value
    return out


def funding_regime_record(view: CloseView, universe: Sequence[str]) -> dict[str, object]:
    """``{FUNDING_PER_DAY_KEY: {symbol: str(rate per day)}}`` for the decision record (``signal_per_day``'s shape)."""
    return {FUNDING_PER_DAY_KEY: {s: str(v) for s, v in universe_funding_per_day(view, universe).items()}}


# --------------------------------------------------------------------------------------
# H4a / H4b
# --------------------------------------------------------------------------------------


class RankMomentumStrategy(RankedLegsStrategy):
    """H4a ``rank_momentum``: long the top quantile of the trailing return, short the bottom one.

    ``rank_carry``'s leg rule with the sign reversed: the lowest return is ranked first and shorted, the
    highest is longed (``short_highest = False``); everything else — leg size, weights, buffer, state — is
    :class:`~cts.strategies.carry.RankedLegsStrategy`.
    """

    strategy = "rank_momentum"
    short_highest = False
    signal_record_key = "trailing_return"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.signal = MomentumSignal.from_params(self._params, source)

    def signals(self, view: CloseView, universe: Sequence[str]) -> dict[str, Decimal]:
        """The trailing return per universe symbol with both closes observed."""
        return self.signal.values(view, universe)

    def _signals(self, view: CloseView, universe: Sequence[str]) -> tuple[dict[str, Decimal], dict[str, object]]:
        return self.signals(view, universe), {
            **self.signal.record(view.day_start_ms),
            **funding_regime_record(view, universe),
        }


class RankMomentumBufferedStrategy(RankMomentumStrategy):
    """H4b ``rank_momentum_buffered``: H4a with the rank buffer of ``rank_carry_buffered``.

    A name enters a leg inside ``legs.entry_quantile`` and leaves it only outside ``legs.exit_quantile``.
    """

    strategy = "rank_momentum_buffered"
    buffered = True


# --------------------------------------------------------------------------------------
# the mechanistic twin
# --------------------------------------------------------------------------------------


class NaiveMomentumStrategy(PortfolioStrategyBase):
    """``naive_momentum``: the sign of the trailing return, equal weights, no ranking, not dollar-neutral.

    ``naive_carry``'s conventions on the momentum signal: every universe name with a positive signal is long,
    every one with a negative signal is short, each at ``± 1 / n`` over the ``n`` signalled names; a name
    without a signal or with a signal of exactly zero is recorded under ``no_signal`` and not held.
    """

    strategy = "naive_momentum"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.signal = MomentumSignal.from_params(self._params, source)

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        values = self.signal.values(view, universe.symbols)
        shorts: list[str] = []
        longs: list[str] = []
        no_signal: list[str] = []
        for symbol in universe.symbols:
            value = values.get(symbol)
            if value is None or value == ZERO:
                no_signal.append(symbol)
            elif value > ZERO:
                longs.append(symbol)
            else:
                shorts.append(symbol)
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
            "trailing_return": {s: str(v) for s, v in values.items()},
            **self.signal.record(view.day_start_ms),
            **funding_regime_record(view, universe.symbols),
        }
        return weights


MOMENTUM_STRATEGY_CLASSES: Final[Mapping[str, type[PortfolioStrategyBase]]] = {
    cls.strategy: cls for cls in (RankMomentumStrategy, RankMomentumBufferedStrategy, NaiveMomentumStrategy)
}


__all__ = [
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_SKIP_DAYS",
    "FUNDING_PER_DAY_KEY",
    "FUNDING_REGIME_LOOKBACK_DAYS",
    "MOMENTUM_STRATEGY_CLASSES",
    "MomentumSignal",
    "NaiveMomentumStrategy",
    "RankMomentumBufferedStrategy",
    "RankMomentumStrategy",
    "funding_regime_record",
    "trailing_return",
    "universe_funding_per_day",
]
