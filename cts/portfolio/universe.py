"""The causal daily universe of family H3 (task E-44 item 2; proposal §3 "Universe"; DATA_NOTES §7).

On decision day ``d`` the universe is the top ``N`` candidates by the **trailing 30-day median daily quote
volume as of d − 1**. A symbol is a candidate on ``d`` when

* it is a perpetual (settled histories, ``…SETTLED``, are archives without funding and never candidates;
  the kind is read from the name exactly as ``config/symbol_universe.csv`` does);
* its data has not ended (the harness's ``view.ended``: a forced close happened);
* it has a completed daily observation on ``d − 1`` (the ranking day; a gap day is not an observation);
* it has at least ``min_history_days`` completed daily observations up to and including ``d − 1``
  (the proposal's "from its 60th day of data");
* the window ``[d − trailing_days, d − 1]`` (30 calendar days, right-closed on ``d − 1``) holds at least
  ``min_window_obs`` observations, and their median is strictly positive (zero-volume placeholder days
  are observations of zero; a market with no trades is not a candidate).

Candidates are ranked by the median, descending, ties by symbol name; the first ``N`` form the universe.
These are exactly the semantics of :func:`cts.data.universe_screen.causal_daily_top` on the E-42 screen's
ranking (``tests/test_daily_universe.py`` checks the agreement on fixture data), with one difference of
source: the screen read Vision's daily kline files, the harness sums the 1h bars it loaded per UTC day
(:class:`~cts.strategies.portfolio.DailyVolumeHistory`), because the research store holds no daily
klines for the union. The harness's warm-up must therefore cover at least ``min_history_days`` before a
run's first decision for the history counts to be exact at the window start (an older symbol with a
shorter warm-up looks younger than it is and is excluded until the loaded history reaches the minimum).

Every value here is **configuration with the proposal's placeholders** (``config/strategies/*.yaml``);
the pre-registration (E-47) fixes them. Nothing in this module reads prices.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from statistics import median
from typing import Final

from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY
from cts.core.types import ZERO
from cts.data.symbol_universe import KIND_PERPETUAL, classify_symbol
from cts.strategies.portfolio import DailyVolumeKnown

REASON_NOT_PERPETUAL: Final[str] = "not_perpetual"
REASON_ENDED: Final[str] = "ended"
REASON_NO_BAR_ON_RANKING_DAY: Final[str] = "no_observation_on_d_minus_1"
REASON_HISTORY: Final[str] = "history_below_minimum"
REASON_WINDOW_OBS: Final[str] = "window_observations_below_minimum"
REASON_ZERO_MEASURE: Final[str] = "measure_not_positive"
REASON_DELISTING_WINDOW: Final[str] = "delisting_window"


@dataclass(frozen=True, slots=True)
class UniverseParams:
    """The rule's parameters (placeholders of proposal §3 / the E-42 screen; E-47 fixes them)."""

    top_n: int = 30
    trailing_days: int = 30
    min_history_days: int = 60
    min_window_obs: int = 20

    def __post_init__(self) -> None:
        if self.top_n <= 0 or self.trailing_days <= 0 or self.min_history_days <= 0 or self.min_window_obs <= 0:
            raise ConfigError("universe parameters must be positive")
        if self.min_window_obs > self.trailing_days:
            raise ConfigError("universe.min_window_obs cannot exceed universe.trailing_days")

    @classmethod
    def from_params(cls, params: Mapping[str, object], source: str = "<memory>") -> UniverseParams:
        """``params.universe`` of a strategy configuration; absent keys take the placeholders above."""
        raw = params.get("universe", {})
        if not isinstance(raw, Mapping):
            raise ConfigError(f"{source}: params.universe must be a mapping")
        values: dict[str, int] = {}
        for key in ("top_n", "trailing_days", "min_history_days", "min_window_obs"):
            if key in raw:
                value = raw[key]
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ConfigError(f"{source}: params.universe.{key} must be an integer, got {value!r}")
                values[key] = value
        unknown = sorted(set(map(str, raw)) - {"top_n", "trailing_days", "min_history_days", "min_window_obs"})
        if unknown:
            raise ConfigError(f"{source}: unknown params.universe keys {unknown}")
        return cls(**values)

    def as_dict(self) -> dict[str, int]:
        return {
            "top_n": self.top_n,
            "trailing_days": self.trailing_days,
            "min_history_days": self.min_history_days,
            "min_window_obs": self.min_window_obs,
        }


@dataclass(frozen=True, slots=True)
class UniverseSelection:
    """The universe of one decision day: the ranked symbols, every candidate's measure, and who was excluded why."""

    day_start_ms: int
    symbols: tuple[str, ...]
    measures: Mapping[str, Decimal]
    excluded: Mapping[str, str]

    @property
    def candidates(self) -> int:
        return len(self.measures)

    def rank(self, symbol: str) -> int | None:
        """1-based rank among the candidates (not only the selected), or ``None`` for a non-candidate."""
        ranked = sorted(self.measures, key=lambda s: (-self.measures[s], s))
        try:
            return ranked.index(symbol) + 1
        except ValueError:
            return None

    def record(self) -> dict[str, object]:
        reasons: dict[str, int] = {}
        for why in self.excluded.values():
            reasons[why] = reasons.get(why, 0) + 1
        return {
            "day_start_ms": self.day_start_ms,
            "universe": list(self.symbols),
            "universe_size": len(self.symbols),
            "candidates": self.candidates,
            "excluded": dict(sorted(reasons.items())),
        }


class DailyUniverse:
    """The rule of the module docstring as a callable object; stateless, so causal by construction."""

    def __init__(self, params: UniverseParams | None = None, *, perpetuals_only: bool = True) -> None:
        self.params = params if params is not None else UniverseParams()
        self.perpetuals_only = perpetuals_only

    def measure(self, known: DailyVolumeKnown, day_start_ms: int) -> tuple[Decimal | None, str]:
        """``(median, "")`` of the trailing window as of ``day_start_ms − 1 day``, or ``(None, reason)``."""
        p = self.params
        ranking_day = day_start_ms - MS_PER_DAY
        if not known.has_day(ranking_day):
            return None, REASON_NO_BAR_ON_RANKING_DAY
        if known.count_through(ranking_day) < p.min_history_days:
            return None, REASON_HISTORY
        values = known.window(day_start_ms - p.trailing_days * MS_PER_DAY, ranking_day)
        if len(values) < p.min_window_obs:
            return None, REASON_WINDOW_OBS
        m = median(values)
        if m <= ZERO:
            return None, REASON_ZERO_MEASURE
        return Decimal(m), ""

    def select(
        self,
        day_start_ms: int,
        volumes: Mapping[str, DailyVolumeKnown],
        *,
        excluded: Iterable[str] = (),
        in_delisting_window: Iterable[str] = (),
    ) -> UniverseSelection:
        """The universe of day ``day_start_ms`` from the causal daily series of every symbol of the set.

        ``excluded`` are the ended symbols (a forced close happened); ``in_delisting_window`` the symbols the
        harness holds in the E-45 delisting window (docs/HYPOTHESIS_H3.md §7.6: the name leaves its leg).
        """
        if day_start_ms % MS_PER_DAY:
            raise ValueError(f"{day_start_ms} is not a UTC day start")
        ended = frozenset(excluded)
        window = frozenset(in_delisting_window)
        measures: dict[str, Decimal] = {}
        why: dict[str, str] = {}
        for symbol in sorted(volumes):
            if self.perpetuals_only and classify_symbol(symbol).kind != KIND_PERPETUAL:
                why[symbol] = REASON_NOT_PERPETUAL
                continue
            if symbol in ended:
                why[symbol] = REASON_ENDED
                continue
            if symbol in window:
                why[symbol] = REASON_DELISTING_WINDOW
                continue
            known = volumes[symbol]
            if known.until_ms < day_start_ms - 1:
                raise ValueError(f"{symbol}: the daily series is bound before day {day_start_ms} begins")
            m, reason = self.measure(known, day_start_ms)
            if m is None:
                why[symbol] = reason
            else:
                measures[symbol] = m
        ranked = sorted(measures, key=lambda s: (-measures[s], s))
        return UniverseSelection(day_start_ms, tuple(ranked[: self.params.top_n]), measures, why)


__all__ = [
    "REASON_DELISTING_WINDOW",
    "REASON_ENDED",
    "REASON_HISTORY",
    "REASON_NOT_PERPETUAL",
    "REASON_NO_BAR_ON_RANKING_DAY",
    "REASON_WINDOW_OBS",
    "REASON_ZERO_MEASURE",
    "DailyUniverse",
    "UniverseParams",
    "UniverseSelection",
]
