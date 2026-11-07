"""Family H5: time-series momentum per symbol, volatility-scaled, on the H3 infrastructure (task E-54).

The three strategies here are :class:`~cts.strategies.portfolio.PortfolioStrategy` implementations on the base
class of :mod:`cts.strategies.carry`: decided at family H3's **decision close** (the close of the 00:00–01:00 UTC
bar, fills at the 01:00 open) over the same causal :class:`~cts.portfolio.universe.DailyUniverse`, ``None`` at every
other close. The book is **directional** (``hedged_book = False``): §7.3 and §7.4 of the H3 envelope apply to hedged
books only, by E-45's design, and are not applied to it.

**The signal.** H4's :class:`~cts.strategies.momentum.MomentumSignal`, unchanged: the 21-1 close-to-close return
``r = C(d − 2) / C(d − 23) − 1`` read from ``view.daily_close``. A name without both closes has no signal, and a
signal of exactly zero is no signal (``naive_carry``'s convention, kept by ``naive_momentum``).

**The volatility (:class:`RealisedVolatility`).** Per universe symbol, the annualised realised volatility of the
trailing ``volatility.lookback_days`` completed daily close-to-close returns ending at day ``d − 1``: the sample
standard deviation of the returns between the closes of the consecutive days ``d − 1 − lookback … d − 1`` (31 closes
at the placeholder 30) × √``annualisation_days``, the arithmetic of the allocator's
:class:`~cts.portfolio.weights.BasketVolEstimator`. Every one of those days must be observed: a symbol with a missing
day has fewer closes and no volatility; nothing is interpolated. A symbol whose returns do not vary at all has no
volatility either (its inverse weight is undefined). The skipped day ``d − 1`` of the signal **is** read here, the
decision day never is; nothing after the decision close is reachable through ``view.daily_close``.

``tsm_vol_scaled`` (H5a). ``wᵢ = sign(rᵢ) / σ̂ᵢ`` for every universe name with both a signal and a volatility,
normalised so that ``Σ|wᵢ| = 1``: a unit-gross basket that the allocator's basket volatility target sizes as for every
family. A name without a signal is recorded under ``no_signal``, a signalled name without a volatility under
``no_volatility``; both are flat. ``tsm_vol_scaled_banded`` (H5b) adds a no-trade band, a plain threshold without
hysteresis or state: ``zᵢ = rᵢ / (σ̂ᵢ × √(lookback / annualisation))`` holds a name long only while ``zᵢ ≥ +band.z``,
short only while ``zᵢ ≤ −band.z`` (inclusive), else flat and counted under ``banded``; the weights among the held
names are H5a's. ``naive_tsm`` is the mechanistic twin for T6: ``naive_momentum``'s rule exactly (the sign of the same
return, ``± 1 / n`` over the ``n`` signalled names, the same basket volatility target) on an unhedged book, so it
differs from H5a only by the per-name volatility scaling.

**The decision record.** Beside the legs and the per-name values, every strategy records ``signalled`` (universe names
with a non-zero signal, whether or not they could be held), ``held_long``, ``held_short`` and ``no_signal`` (universe
names without a usable signal), H5a and H5b also ``no_volatility``, H5b also ``banded``. So
``signalled = held_long + held_short + no_volatility + banded`` and ``signalled + no_signal`` is the universe.
:func:`cts.analytics.decomposition.full_book_decision_days` reads the ``all_signalled`` rule from these counts (the
class attribute :attr:`TsmVolScaledStrategy.full_book_rule`) and, for T4's count, also asks for the universe at
``top_n`` and a warm basket estimator (``docs/HYPOTHESIS_H5.md`` §1.5). ``funding_regime_record`` is carried as in
family H4, so T8's funding family and E5 read an H5 run as they read an H4 one.

Every value is configuration with the values of ``docs/decisions/h5_proposal.md`` §3
(``config/strategies/tsm_vol_scaled*.yaml``, ``naive_tsm.yaml``), which the H5 document (E-55) fixes; nothing here is
tuned on data. The state is small: the estimator's inputs are recomputed from the view at every decision. Import
boundary: no risk engine, no execution layer (``tests/test_import_boundaries.py``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar, Final

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO
from cts.strategies.carry import ONE, PortfolioStrategyBase, _dec, _int
from cts.strategies.momentum import MomentumSignal, NaiveMomentumStrategy, funding_regime_record
from cts.strategies.portfolio import CloseView, DailyCloseKnown

#: docs/decisions/h5_proposal.md §3: the lookback the basket estimator already uses, and its annualisation
DEFAULT_VOLATILITY_LOOKBACK_DAYS: Final[int] = 30
DEFAULT_ANNUALISATION_DAYS: Final[int] = 365
#: docs/decisions/h5_proposal.md §3: the no-trade band of H5b
DEFAULT_BAND_Z: Final[Decimal] = Decimal("0.5")
#: the rule of :func:`cts.analytics.decomposition.full_book_decision_days` for a directional book (module docstring)
FULL_BOOK_ALL_SIGNALLED: Final[str] = "all_signalled"


# --------------------------------------------------------------------------------------
# the volatility and the weights (pure functions, tested on their own)
# --------------------------------------------------------------------------------------


def realised_volatility(
    closes: Sequence[Decimal], annualisation_days: int = DEFAULT_ANNUALISATION_DAYS
) -> Decimal | None:
    """Sample standard deviation of the close-to-close returns × √``annualisation_days``, or ``None``.

    ``None`` with fewer than two returns, with a close that is not positive, or when the returns do not vary.
    """
    if len(closes) < 3 or any(c <= ZERO for c in closes):
        return None
    returns = [b / a - ONE for a, b in zip(closes, closes[1:], strict=False)]
    n = len(returns)
    mean = sum(returns, ZERO) / n
    var = sum(((r - mean) * (r - mean) for r in returns), ZERO) / (n - 1)
    if var <= ZERO:
        return None
    return var.sqrt() * Decimal(annualisation_days).sqrt()


@dataclass(frozen=True, slots=True)
class RealisedVolatility:
    """The ``volatility`` block: the trailing ``lookback_days`` daily returns ending at day ``d − 1``, annualised."""

    lookback_days: int = DEFAULT_VOLATILITY_LOOKBACK_DAYS
    annualisation_days: int = DEFAULT_ANNUALISATION_DAYS

    @classmethod
    def from_params(cls, params: Mapping[str, object], source: str) -> RealisedVolatility:
        lookback = _int(params, ("volatility", "lookback_days"), DEFAULT_VOLATILITY_LOOKBACK_DAYS, source)
        annualisation = _int(params, ("volatility", "annualisation_days"), DEFAULT_ANNUALISATION_DAYS, source)
        if lookback < 2:
            raise ConfigError(f"{source}: params.volatility.lookback_days must be >= 2")
        if annualisation < 1:
            raise ConfigError(f"{source}: params.volatility.annualisation_days must be >= 1")
        return cls(lookback, annualisation)

    def window(self, decision_day_start_ms: int) -> tuple[int, int]:
        """``(first day, last day)`` of the closes read on decision day ``d``: ``d − 1 − lookback`` and ``d − 1``."""
        last = decision_day_start_ms - MS_PER_DAY
        return last - self.lookback_days * MS_PER_DAY, last

    def of(self, known: DailyCloseKnown, decision_day_start_ms: int) -> Decimal | None:
        """The symbol's volatility on decision day ``d``, or ``None`` when a day of the window is not observed."""
        first, last = self.window(decision_day_start_ms)
        closes: list[Decimal] = []
        for day in range(first, last + 1, MS_PER_DAY):
            close = known.close_on(day)
            if close is None:
                return None
            closes.append(close)
        return realised_volatility(closes, self.annualisation_days)

    def record(self, decision_day_start_ms: int) -> dict[str, object]:
        """The first and last day the volatility was read on (the same for every symbol of the decision)."""
        first, last = self.window(decision_day_start_ms)
        return {"volatility_window": {"start_day_ms": first, "end_day_ms": last}}

    def values(self, view: CloseView, universe: Sequence[str]) -> dict[str, Decimal]:
        """The volatility of every universe symbol that has one (the others have none)."""
        out: dict[str, Decimal] = {}
        for symbol in universe:
            value = self.of(view.daily_close[symbol], view.day_start_ms)
            if value is not None:
                out[symbol] = value
        return out


def inverse_volatility_weights(
    shorts: Sequence[str], longs: Sequence[str], volatility: Mapping[str, Decimal]
) -> dict[str, Decimal]:
    """``sign / σ̂`` per name, normalised to an absolute sum of one; empty without a name."""
    total = sum((ONE / volatility[s] for s in (*shorts, *longs)), ZERO)
    if total <= ZERO:
        return {}
    out = {s: -(ONE / volatility[s]) / total for s in shorts}
    out.update({s: (ONE / volatility[s]) / total for s in longs})
    return out


def band_z_score(value: Decimal, sigma: Decimal, lookback_days: int, annualisation_days: int) -> Decimal:
    """``r / (σ̂ × √(lookback / annualisation))``: the return in units of its own horizon's volatility (σ̂ annualised)."""
    return value / (sigma * (Decimal(lookback_days) / Decimal(annualisation_days)).sqrt())


def band_side(z: Decimal, band: Decimal) -> int:
    """``+1`` while ``z ≥ +band``, ``−1`` while ``z ≤ −band`` (inclusive), ``0`` inside the band."""
    if z >= band:
        return 1
    return -1 if z <= -band else 0


# --------------------------------------------------------------------------------------
# H5a / H5b
# --------------------------------------------------------------------------------------


class TsmVolScaledStrategy(PortfolioStrategyBase):
    """H5a ``tsm_vol_scaled``: every universe name on the side of its own 21-1 return, inverse-volatility weights."""

    strategy = "tsm_vol_scaled"
    hedged_book = False  # directional by design: §7.3 and §7.4 of the H3 envelope apply to hedged books only
    #: read by ``cts.analytics.decomposition.full_book_decision_days`` through the catalog
    full_book_rule: ClassVar[str] = FULL_BOOK_ALL_SIGNALLED

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.signal = MomentumSignal.from_params(self._params, source)
        self.volatility = RealisedVolatility.from_params(self._params, source)

    def _side(self, value: Decimal, sigma: Decimal) -> int:
        """The side of a name with a non-zero signal and a volatility: ``+1``, ``−1``, or ``0`` for not held."""
        return 1 if value > ZERO else -1

    def _band_record(self, banded: Sequence[str]) -> dict[str, object]:
        return {}

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        universe = self._select_universe(view)
        values = self.signal.values(view, universe.symbols)
        volatility = self.volatility.values(view, universe.symbols)
        shorts: list[str] = []
        longs: list[str] = []
        banded: list[str] = []
        no_signal: list[str] = []
        no_volatility: list[str] = []
        for symbol in universe.symbols:
            value = values.get(symbol)
            sigma = volatility.get(symbol)
            if value is None or value == ZERO:
                no_signal.append(symbol)
            elif sigma is None:
                no_volatility.append(symbol)
            else:
                side = self._side(value, sigma)
                (longs if side > 0 else shorts if side < 0 else banded).append(symbol)
        self._last_record = {
            **universe.record(),
            "short_leg": shorts,
            "long_leg": longs,
            "signalled": len(universe.symbols) - len(no_signal),
            "held_long": len(longs),
            "held_short": len(shorts),
            "no_signal": len(no_signal),
            "no_volatility": len(no_volatility),
            **self._band_record(banded),
            "no_signal_names": no_signal,
            "no_volatility_names": no_volatility,
            "trailing_return": {s: str(v) for s, v in values.items()},
            "volatility": {s: str(v) for s, v in volatility.items()},
            **self.signal.record(view.day_start_ms),
            **self.volatility.record(view.day_start_ms),
            **funding_regime_record(view, universe.symbols),
        }
        return inverse_volatility_weights(shorts, longs, volatility)


class TsmVolScaledBandedStrategy(TsmVolScaledStrategy):
    """H5b ``tsm_vol_scaled_banded``: H5a with the no-trade band, a plain threshold on ``z`` (module docstring)."""

    strategy = "tsm_vol_scaled_banded"

    def __init__(self, variant: str, params: Mapping[str, object] | None = None, *, source: str = "<memory>") -> None:
        super().__init__(variant, params, source=source)
        self.band_z = _dec(self._params, ("band", "z"), DEFAULT_BAND_Z, source)
        if self.band_z <= ZERO:
            raise ConfigError(f"{source}: params.band.z must be > 0")

    def _side(self, value: Decimal, sigma: Decimal) -> int:
        z = band_z_score(value, sigma, self.signal.lookback_days, self.volatility.annualisation_days)
        return band_side(z, self.band_z)

    def _band_record(self, banded: Sequence[str]) -> dict[str, object]:
        return {"banded": len(banded)}


# --------------------------------------------------------------------------------------
# the mechanistic twin
# --------------------------------------------------------------------------------------


class NaiveTsmStrategy(NaiveMomentumStrategy):
    """``naive_tsm``: ``naive_momentum``'s rule exactly on an unhedged book, with the family's record counts."""

    strategy = "naive_tsm"
    hedged_book = False
    full_book_rule: ClassVar[str] = FULL_BOOK_ALL_SIGNALLED

    def _decide(self, view: CloseView) -> dict[str, Decimal]:
        weights = super()._decide(view)
        no_signal = self._last_record["no_signal"]
        assert isinstance(no_signal, list)
        held_long = sum(1 for w in weights.values() if w > ZERO)
        self._last_record = {
            **self._last_record,
            "signalled": len(weights),
            "held_long": held_long,
            "held_short": len(weights) - held_long,
            "no_signal": len(no_signal),
            "no_signal_names": no_signal,
        }
        return weights


TSM_STRATEGY_CLASSES: Final[Mapping[str, type[PortfolioStrategyBase]]] = {
    cls.strategy: cls for cls in (TsmVolScaledStrategy, TsmVolScaledBandedStrategy, NaiveTsmStrategy)
}


__all__ = [
    "DEFAULT_ANNUALISATION_DAYS",
    "DEFAULT_BAND_Z",
    "DEFAULT_VOLATILITY_LOOKBACK_DAYS",
    "FULL_BOOK_ALL_SIGNALLED",
    "TSM_STRATEGY_CLASSES",
    "NaiveTsmStrategy",
    "RealisedVolatility",
    "TsmVolScaledBandedStrategy",
    "TsmVolScaledStrategy",
    "band_side",
    "band_z_score",
    "inverse_volatility_weights",
    "realised_volatility",
]
