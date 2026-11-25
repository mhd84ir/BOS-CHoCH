"""Family H7: betting against volatility, β-balanced, on the H3 infrastructure (task E-76).

The two strategies here are :class:`~cts.strategies.portfolio.PortfolioStrategy` implementations on the base classes
of :mod:`cts.strategies.carry`: decided at family H3's **decision close** (the close of the 00:00–01:00 UTC bar, fills
at the 01:00 open) over the same causal :class:`~cts.portfolio.universe.DailyUniverse`, ``None`` at every other close.
Both books are long-short and declare themselves hedged (the default of the base class): §7.3 and §7.4 of the H3
envelope apply to them, as ``docs/decisions/h6_proposal.md`` §3.2 says ("hedged books: §7.3 and §7.4 apply"). The design
is that row's, which ``docs/decisions/h7_proposal.md`` §4 takes unchanged; ``docs/HYPOTHESIS_H7.md`` fixes it.

**The signal.** Per universe symbol, H5's :class:`~cts.strategies.tsm.RealisedVolatility`, unchanged: the annualised
sample standard deviation of the trailing ``volatility.lookback_days`` (30) daily close-to-close returns ending at day
``d − 1``, from ``view.daily_close``. A missing day in the window means no signal (nothing is interpolated); so do a
close that is not positive and returns that do not vary at all (that class's rules). A name without a signal is not
ranked and is recorded under ``no_signal``.

``lowvol_beta_balanced`` (H7a, the primary and the only configuration taken forward). The ranked universe, highest
σ̂ first, gives the legs through :class:`~cts.strategies.carry.RankedLegsStrategy`: **short the highest quantile, long
the lowest** (``legs.entry_quantile`` 0.2 = ``exit_quantile``: no buffer; 6 + 6 at ``top_n`` 30), equal weight inside
a leg. The legs are then scaled so that **Σ wᵢ βᵢ = 0 at unit gross**: with β̄_low the mean β of the long (low-σ̂)
leg and β̄_high that of the short leg, the long leg's share of the gross is ``β̄_high / (β̄_low + β̄_high)`` and the
short leg's ``β̄_low / (β̄_low + β̄_high)``, each spread equally over its names (:func:`beta_balanced_weights`).

**β (:class:`TrailingBeta`).** Per leg name, the OLS slope of its daily close-to-close returns on BTCUSDT's
(``beta.reference_symbol``) over the trailing ``beta.lookback_days`` (30) daily returns ending at day ``d − 1``, from
``view.daily_close`` — the allocator's arithmetic (:class:`cts.portfolio.weights.BetaEstimator`,
``β = Σ(x − x̄)(y − ȳ) / Σ(x − x̄)²`` with ``x`` the reference's returns) on daily closes instead of decision closes.
With fewer than ``beta.min_pairs`` (20) pairs, β is **1**.

Choices the outline leaves open, fixed here before any run (``docs/HYPOTHESIS_H7.md`` restates them):

1. **β's window is fixed at 30 returns** and does not follow ``volatility.lookback_days``: the development grid moves
   the signal's lookback (``h6_proposal.md`` §3.2, "the quantile 20 % and the basket estimator's 30 days fixed"), and β
   is the hedge, not the signal. Its window is volatility's: the closes of days ``d − 31 … d − 1``.
2. **A pair** is a day ``t`` of that window on which the name and the reference both closed on ``t − 1`` and ``t``
   (consecutive calendar days, positive closes): no pair spans a gap, as in the allocator.
3. **β is also 1 when the reference's returns over the pairs do not vary** (the slope is undefined), as in the
   allocator, and when the name or the reference has no daily series in the view: **with BTCUSDT missing every β is
   1**, both leg means are 1 and the book is dollar-neutral (½ / ½).
4. **When β̄_low and β̄_high are not of the same sign** (or either is zero), no book holds both legs on their own sides
   with Σ wβ = 0 at unit gross: the decision is **flat** (no weights; fail closed), the record says so
   (``beta_balanced`` false) and keeps the legs it could not hold under ``unheld_legs``. Two negative means give
   positive shares and are held, by the formula.
5. **β is computed for the leg names only**, and recorded with its pair count; a name whose β fell back to 1 is
   listed under ``beta_fallback``.
6. Like families H4 and H5, both strategies record ``funding_per_day``
   (:func:`cts.strategies.momentum.funding_regime_record`), so that T8's funding family and E5 read an H7 run as they
   read an H4 one; it enters no weight.

``naive_lowvol``, the mechanistic twin for T6: no quantile, no β. Every universe name with a σ̂ **below the median σ̂**
of the day's signalled names is long, every one **above** it is short, each at ``± 1 / n`` over the ``n`` held names
(``naive_carry``'s convention; dollar-neutral whenever no name but the middle one sits exactly at the median). A name
exactly at the median (the middle name of an odd count) is held on neither side and is recorded under ``at_median``.

**Not built:** the dollar-neutral form of the outline (H6b ``lowvol_dollar_neutral``): the owner chose one
configuration (2026-11-25).

Every value is configuration with the values of ``h6_proposal.md`` §3.2
(``config/strategies/lowvol_beta_balanced.yaml``, ``naive_lowvol.yaml``); nothing here is tuned on data. The state is
small: σ̂ and β are recomputed from the view at every decision. Import boundary: no risk engine, no execution layer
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
from cts.strategies.carry import ONE, PortfolioStrategyBase, RankedLegsStrategy, _int
from cts.strategies.momentum import funding_regime_record
from cts.strategies.portfolio import CloseView, DailyCloseKnown
from cts.strategies.tsm import RealisedVolatility

#: docs/decisions/h6_proposal.md §3.2: β on BTCUSDT over the trailing 30 daily returns, at least 20 pairs, else 1
DEFAULT_BETA_LOOKBACK_DAYS: Final[int] = 30
DEFAULT_BETA_MIN_PAIRS: Final[int] = 20
DEFAULT_BETA_REFERENCE_SYMBOL: Final[str] = "BTCUSDT"


# --------------------------------------------------------------------------------------
# β and the weights (pure functions, tested on their own)
# --------------------------------------------------------------------------------------


def daily_return_pairs(
    known: DailyCloseKnown, reference: DailyCloseKnown, first_day_ms: int, last_day_ms: int
) -> list[tuple[Decimal, Decimal]]:
    """``(the name's return, the reference's return)`` for every day ``t`` in ``(first, last]`` on which both closed
    on ``t − 1`` and ``t`` with positive closes; a day either misses gives no pair (nothing spans a gap)."""
    out: list[tuple[Decimal, Decimal]] = []
    for day in range(first_day_ms + MS_PER_DAY, last_day_ms + 1, MS_PER_DAY):
        y0, y1 = known.close_on(day - MS_PER_DAY), known.close_on(day)
        x0, x1 = reference.close_on(day - MS_PER_DAY), reference.close_on(day)
        if y0 is None or y1 is None or x0 is None or x1 is None:
            continue
        if y0 <= ZERO or y1 <= ZERO or x0 <= ZERO or x1 <= ZERO:
            continue
        out.append((y1 / y0 - ONE, x1 / x0 - ONE))
    return out


def ols_slope(pairs: Sequence[tuple[Decimal, Decimal]]) -> Decimal | None:
    """``Σ(x − x̄)(y − ȳ) / Σ(x − x̄)²`` over ``(y, x)`` pairs, or ``None`` with fewer than two or a flat ``x``."""
    n = len(pairs)
    if n < 2:
        return None
    x_mean = sum((x for _, x in pairs), ZERO) / n
    y_mean = sum((y for y, _ in pairs), ZERO) / n
    sxx = sum(((x - x_mean) * (x - x_mean) for _, x in pairs), ZERO)
    if sxx == ZERO:
        return None
    sxy = sum(((x - x_mean) * (y - y_mean) for y, x in pairs), ZERO)
    return sxy / sxx


@dataclass(frozen=True, slots=True)
class NameBeta:
    """``β`` of one name at one decision: the value, the pairs behind it, and whether the rule set it to 1."""

    value: Decimal
    pairs: int
    fallback: bool


@dataclass(frozen=True, slots=True)
class TrailingBeta:
    """The ``beta`` block: each name's slope on the reference over the trailing ``lookback_days`` daily returns."""

    lookback_days: int = DEFAULT_BETA_LOOKBACK_DAYS
    min_pairs: int = DEFAULT_BETA_MIN_PAIRS
    reference_symbol: str = DEFAULT_BETA_REFERENCE_SYMBOL

    @classmethod
    def from_params(cls, params: Mapping[str, object], source: str) -> TrailingBeta:
        lookback = _int(params, ("beta", "lookback_days"), DEFAULT_BETA_LOOKBACK_DAYS, source)
        min_pairs = _int(params, ("beta", "min_pairs"), DEFAULT_BETA_MIN_PAIRS, source)
        block = params.get("beta")
        reference = (
            block.get("reference_symbol", DEFAULT_BETA_REFERENCE_SYMBOL)
            if isinstance(block, Mapping)
            else DEFAULT_BETA_REFERENCE_SYMBOL
        )
        if lookback < 2:
            raise ConfigError(f"{source}: params.beta.lookback_days must be >= 2")
        if not 2 <= min_pairs <= lookback:
            raise ConfigError(f"{source}: params.beta.min_pairs must lie in 2 … beta.lookback_days")
        if not isinstance(reference, str) or not reference:
            raise ConfigError(f"{source}: params.beta.reference_symbol must be a non-empty string")
        return cls(lookback, min_pairs, reference)

    def window(self, decision_day_start_ms: int) -> tuple[int, int]:
        """``(first day, last day)`` of the closes read on decision day ``d``: ``d − 1 − lookback`` and ``d − 1``."""
        last = decision_day_start_ms - MS_PER_DAY
        return last - self.lookback_days * MS_PER_DAY, last

    def of(
        self, known: DailyCloseKnown | None, reference: DailyCloseKnown | None, decision_day_start_ms: int
    ) -> NameBeta:
        """The name's β on decision day ``d``: the slope with at least ``min_pairs`` pairs and a reference that moved,
        else 1 (a name or reference without a daily series has no pair)."""
        pairs: list[tuple[Decimal, Decimal]] = []
        if known is not None and reference is not None:
            pairs = daily_return_pairs(known, reference, *self.window(decision_day_start_ms))
        slope = ols_slope(pairs) if len(pairs) >= self.min_pairs else None
        return NameBeta(ONE, len(pairs), True) if slope is None else NameBeta(slope, len(pairs), False)

    def values(self, view: CloseView, symbols: Sequence[str]) -> dict[str, NameBeta]:
        """The β of each of ``symbols`` (every name has one: the rule's 1 when it cannot be estimated)."""
        reference = view.daily_close.get(self.reference_symbol)
        return {s: self.of(view.daily_close.get(s), reference, view.day_start_ms) for s in symbols}

    def record(self, decision_day_start_ms: int) -> dict[str, object]:
        """The first and last day β was read on (the same for every name of the decision)."""
        first, last = self.window(decision_day_start_ms)
        return {"beta_window": {"start_day_ms": first, "end_day_ms": last}}


def beta_balanced_weights(
    shorts: Sequence[str], longs: Sequence[str], beta: Mapping[str, Decimal]
) -> dict[str, Decimal]:
    """Long leg ``+s_L / n_L`` per name, short leg ``−s_S / n_S``, with ``s_L = β̄_S / (β̄_L + β̄_S)`` and
    ``s_S = β̄_L / (β̄_L + β̄_S)``: Σ wβ = 0 and Σ|w| = 1. Empty when a leg is empty or when the two leg means are
    not of the same sign (no such book exists; module docstring, choice 4)."""
    if not shorts or not longs:
        return {}
    mean_long = sum((beta[s] for s in longs), ZERO) / len(longs)
    mean_short = sum((beta[s] for s in shorts), ZERO) / len(shorts)
    if mean_long * mean_short <= ZERO:
        return {}
    total = mean_long + mean_short
    w_long = mean_short / total / len(longs)
    w_short = -(mean_long / total) / len(shorts)
    out = {s: w_short for s in shorts}
    out.update({s: w_long for s in longs})
    return out


def median(values: Sequence[Decimal]) -> Decimal | None:
    """The middle value, or the mean of the two middle values of an even count; ``None`` without a value."""
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return None
    mid = n // 2
    return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2


# --------------------------------------------------------------------------------------
# H7a
# --------------------------------------------------------------------------------------


class LowVolBetaBalancedStrategy(RankedLegsStrategy):
    """H7a ``lowvol_beta_balanced``: short the highest-σ̂ quantile, long the lowest, the legs scaled to Σ wβ = 0.

    The legs are :class:`~cts.strategies.carry.RankedLegsStrategy`'s (carry's orientation: the highest signal is
    ranked first and shorted); the dollar-neutral weights it gives are replaced by :func:`beta_balanced_weights`.
    """

    strategy = "lowvol_beta_balanced"
    signal_record_key = "volatility"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.volatility = RealisedVolatility.from_params(self._params, source)
        self.beta = TrailingBeta.from_params(self._params, source)

    def _signals(self, view: CloseView, universe: Sequence[str]) -> tuple[dict[str, Decimal], dict[str, object]]:
        return self.volatility.values(view, universe), {
            **self.volatility.record(view.day_start_ms),
            **funding_regime_record(view, universe),
        }

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        held = super()._decide(view)  # the legs and the record; its dollar-neutral weights are not the book
        shorts, longs = self.legs
        betas = self.beta.values(view, (*longs, *shorts)) if held else {}
        weights = beta_balanced_weights(shorts, longs, {s: b.value for s, b in betas.items()})
        record: dict[str, object] = {
            **self._last_record,
            **self.beta.record(view.day_start_ms),
            "beta": {s: str(b.value) for s, b in betas.items()},
            "beta_pairs": {s: b.pairs for s, b in betas.items()},
            "beta_fallback": [s for s, b in betas.items() if b.fallback],
            "beta_balanced": bool(weights),
        }
        if weights:
            mean_long = sum((betas[s].value for s in longs), ZERO) / len(longs)
            mean_short = sum((betas[s].value for s in shorts), ZERO) / len(shorts)
            record.update(
                {
                    "beta_mean_long": str(mean_long),
                    "beta_mean_short": str(mean_short),
                    "long_share": str(sum((weights[s] for s in longs), ZERO)),
                    "short_share": str(-sum((weights[s] for s in shorts), ZERO)),
                    "sum_w_beta": str(sum((w * betas[s].value for s, w in weights.items()), ZERO)),
                }
            )
        elif held:
            # no book holds both legs on their sides at Σ wβ = 0 (module docstring, choice 4): flat, legs not held
            record.update(
                {"short_leg": [], "long_leg": [], "unheld_legs": {"short": list(shorts), "long": list(longs)}}
            )
            self._short, self._long = (), ()
        self._last_record = record
        return weights


# --------------------------------------------------------------------------------------
# the mechanistic twin
# --------------------------------------------------------------------------------------


class NaiveLowVolStrategy(PortfolioStrategyBase):
    """``naive_lowvol``: long below the median σ̂, short above it, equal weights ``± 1 / n``, no quantile, no β."""

    strategy = "naive_lowvol"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.volatility = RealisedVolatility.from_params(self._params, source)

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        sigma = self.volatility.values(view, universe.symbols)
        middle = median(list(sigma.values()))
        shorts: list[str] = []
        longs: list[str] = []
        at_median: list[str] = []
        no_signal: list[str] = []
        for symbol in universe.symbols:
            value = sigma.get(symbol)
            if value is None or middle is None:
                no_signal.append(symbol)
            elif value < middle:
                longs.append(symbol)
            elif value > middle:
                shorts.append(symbol)
            else:
                at_median.append(symbol)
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
            "at_median": at_median,
            "median_volatility": None if middle is None else str(middle),
            "volatility": {s: str(v) for s, v in sigma.items()},
            **self.volatility.record(view.day_start_ms),
            **funding_regime_record(view, universe.symbols),
        }
        return weights


LOWVOL_STRATEGY_CLASSES: Final[Mapping[str, type[PortfolioStrategyBase]]] = {
    cls.strategy: cls for cls in (LowVolBetaBalancedStrategy, NaiveLowVolStrategy)
}


__all__ = [
    "DEFAULT_BETA_LOOKBACK_DAYS",
    "DEFAULT_BETA_MIN_PAIRS",
    "DEFAULT_BETA_REFERENCE_SYMBOL",
    "LOWVOL_STRATEGY_CLASSES",
    "LowVolBetaBalancedStrategy",
    "NaiveLowVolStrategy",
    "NameBeta",
    "TrailingBeta",
    "beta_balanced_weights",
    "daily_return_pairs",
    "median",
    "ols_slope",
]
