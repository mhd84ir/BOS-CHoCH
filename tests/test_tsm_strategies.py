"""E-54: the H5 strategies: the per-name volatility on hand-computed series, the inverse-volatility weights, the band,
the twin, causality, determinism and the state round trip; then through the symbol-set harness on the carry fixture,
with the weights re-derived from the raw bars, golden figures and the full-book rule of a directional book."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.decomposition import full_book_decision_days
from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import SET_RESULT_FILES, PortfolioBacktest, PortfolioResult, PortfolioRunSpec
from cts.config.loader import ConfigError, load_risk_limits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar
from cts.execution.sim import SimConfig
from cts.strategies.carry import PortfolioStrategyError
from cts.strategies.catalog import (
    PORTFOLIO_STRATEGY_CLASSES,
    is_portfolio_strategy,
    strategy_full_book_rule,
    strategy_ids,
)
from cts.strategies.momentum import NaiveMomentumStrategy
from cts.strategies.portfolio import DailyCloseHistory, day_start_ms, is_hedged_book, weights_gross
from cts.strategies.tsm import (
    DEFAULT_BAND_Z,
    FULL_BOOK_ALL_SIGNALLED,
    NaiveTsmStrategy,
    RealisedVolatility,
    TsmVolScaledBandedStrategy,
    TsmVolScaledStrategy,
    band_side,
    band_z_score,
    inverse_volatility_weights,
    realised_volatility,
)
from cts.validation.registry import TrialRegistry
from tests.carry_fixtures import DAY0_MS, carry_set, market
from tests.h3_helpers import write_h3_registry
from tests.h5_helpers import draft_h5_document
from tests.momentum_fixtures import bars_with_daily_closes, day_close_ms, momentum_bars, momentum_closes
from tests.synthetic import q2, shuffle_after
from tests.test_momentum_strategies import _day, expected_signals, view_at
from tests.test_portfolio_strategy_runs import daily_closes_of, run, strategy_config

D = Decimal
H = MS_PER_HOUR
ROOT = Path(__file__).resolve().parent.parent
UNIVERSE = {"top_n": 6, "trailing_days": 30, "min_history_days": 60, "min_window_obs": 20}
TSM_NAMES = ("tsm_vol_scaled", "tsm_vol_scaled_banded", "naive_tsm")
ANNUAL = math.sqrt(365)


def _params(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "interval": "1h",
        "decision_hour_utc": 0,
        "signal": {"lookback_days": 21, "skip_days": 1},
        "volatility": {"lookback_days": 30, "annualisation_days": 365},
        "universe": UNIVERSE,
        "sizing": {"vol_target": {"enabled": False}},
    }
    base.update(extra)
    return base


def _history(symbol: str, closes: list[Decimal | None]) -> DailyCloseHistory:
    return DailyCloseHistory.from_bars(symbol, bars_with_daily_closes(symbol, 0, closes))


def plain_volatility(closes: list[Decimal]) -> float:
    """The annualised sample volatility of the closes' returns, in floats and the standard library (no package code)."""
    returns = [float(b) / float(a) - 1.0 for a, b in zip(closes, closes[1:], strict=False)]
    return statistics.stdev(returns) * ANNUAL


@pytest.fixture(scope="module")
def fixture_bars() -> dict[str, list[Bar]]:
    return momentum_bars()


# --------------------------------------------------------------------------------------
# the volatility estimator
# --------------------------------------------------------------------------------------


class TestRealisedVolatility:
    def test_hand_computed_series(self) -> None:
        """Returns +10 %, −10 %, 0: mean 0, sample variance 0.01, standard deviation 0.1, × √365."""
        closes = [D(100), D(110), D(99), D(99)]
        assert realised_volatility(closes) == D("0.1") * D(365).sqrt()
        assert realised_volatility(closes, 252) == D("0.1") * D(252).sqrt(), "the annualisation is a parameter"
        history = _history("AUSDT", list(closes))
        estimator = RealisedVolatility(3, 365)
        assert estimator.window(_day(4)) == (_day(0), _day(3)), "decision day d reads d−4 … d−1 (lookback + 1 closes)"
        assert estimator.of(history.known_at(day_close_ms(4)), _day(4)) == D("0.1") * D(365).sqrt()
        assert estimator.record(_day(4)) == {"volatility_window": {"start_day_ms": _day(0), "end_day_ms": _day(3)}}

    def test_thirty_returns_match_the_standard_library(self) -> None:
        closes = momentum_closes()["MIDUSDT"]
        history = _history("MIDUSDT", closes)
        value = RealisedVolatility().of(history.known_at(day_close_ms(70)), _day(70))
        window = closes[39:70]
        assert len(window) == 31 and all(c is not None for c in window), "31 closes: days 39 … 69 for decision day 70"
        assert value is not None and math.isclose(float(value), plain_volatility(window), rel_tol=1e-12)  # type: ignore[arg-type]

    def test_minimum_history_is_31_closes(self) -> None:
        closes: list[Decimal | None] = [q2(D(100) + i + (i % 3)) for i in range(31)]
        history = _history("AUSDT", closes)
        estimator = RealisedVolatility()
        assert estimator.of(history.known_at(day_close_ms(31)), _day(31)) is not None, "31 closes: days 0 … 30"
        assert estimator.of(history.known_at(day_close_ms(30)), _day(30)) is None, "30 closes: day −1 is not observed"

    def test_a_missing_day_means_no_volatility_and_nothing_is_interpolated(self) -> None:
        closes = list(momentum_closes()["UPUSDT"])
        estimator = RealisedVolatility()
        for gap in (39, 55, 69):  # the first, an inner and the last day of decision day 70's window
            holed = [None if i == gap else c for i, c in enumerate(closes)]
            assert estimator.of(_history("UPUSDT", holed).known_at(day_close_ms(70)), _day(70)) is None, gap
        for gap in (38, 70):  # the days around the window
            holed = [None if i == gap else c for i, c in enumerate(closes)]
            assert estimator.of(_history("UPUSDT", holed).known_at(day_close_ms(70)), _day(70)) is not None, gap

    def test_no_variation_or_no_positive_close_means_no_volatility(self) -> None:
        assert realised_volatility([D(10)] * 31) is None, "a frozen close has no inverse weight"
        assert realised_volatility([D(10), D(11)]) is None, "one return has no sample deviation"
        assert realised_volatility([D(10), D(0), D(11), D(12)]) is None

    def test_the_decision_day_is_never_read_and_the_skipped_day_is(self) -> None:
        """Causality at the level of the series: the window ends at ``d − 1``, which the signal skips."""
        closes = list(momentum_closes()["MIDUSDT"])
        at = day_close_ms(70)
        base = RealisedVolatility().of(_history("MIDUSDT", closes).known_at(at), _day(70))
        changed = lambda day: [q2(D(3)) if i == day else c for i, c in enumerate(closes)]  # noqa: E731
        assert RealisedVolatility().of(_history("MIDUSDT", changed(69)).known_at(at), _day(70)) != base, "d − 1 is read"
        assert RealisedVolatility().of(_history("MIDUSDT", changed(39)).known_at(at), _day(70)) != base, (
            "d − 31 is read"
        )
        assert RealisedVolatility().of(_history("MIDUSDT", changed(38)).known_at(at), _day(70)) == base, "d − 32 is not"
        assert RealisedVolatility().of(_history("MIDUSDT", changed(70)).known_at(at), _day(70)) == base, "d is not"
        assert RealisedVolatility().of(_history("MIDUSDT", changed(71)).known_at(at), _day(70)) == base, "d + 1 is not"
        # at the same decision hour on the day before, day d − 1 is unfinished, so it is simply unreachable
        assert _history("MIDUSDT", closes).known_at(day_close_ms(69, hour=11)).close_on(_day(69)) is None

    def test_config_validation(self) -> None:
        with pytest.raises(ConfigError, match="lookback_days must be >= 2"):
            TsmVolScaledStrategy("default", _params(volatility={"lookback_days": 1}))
        with pytest.raises(ConfigError, match="annualisation_days must be >= 1"):
            TsmVolScaledStrategy("default", _params(volatility={"lookback_days": 30, "annualisation_days": 0}))
        with pytest.raises(ConfigError, match="must be an integer"):
            TsmVolScaledStrategy("default", _params(volatility={"lookback_days": 30.5}))
        defaults = TsmVolScaledStrategy("default", {k: v for k, v in _params().items() if k != "volatility"})
        assert (defaults.volatility.lookback_days, defaults.volatility.annualisation_days) == (30, 365), "§3's values"


# --------------------------------------------------------------------------------------
# H5a
# --------------------------------------------------------------------------------------


class TestTsmVolScaled:
    def test_identity_and_the_catalog(self) -> None:
        strategy = TsmVolScaledStrategy("default", _params())
        assert strategy.strategy_id == "tsm_vol_scaled/default" and not is_hedged_book(strategy)
        assert strategy.uses_universe and strategy.universe is not None
        for name in TSM_NAMES:
            assert f"{name}/default" in strategy_ids() and is_portfolio_strategy(name)
            assert PORTFOLIO_STRATEGY_CLASSES[name].hedged_book is False
            assert strategy_full_book_rule(name) == FULL_BOOK_ALL_SIGNALLED
            assert strategy_full_book_rule(f"{name}/default+inverted") == FULL_BOOK_ALL_SIGNALLED
        assert strategy_full_book_rule("rank_momentum") is None and strategy_full_book_rule("nope") is None
        with pytest.raises(PortfolioStrategyError, match="variant"):
            TsmVolScaledStrategy("other", _params())

    def test_decides_only_at_the_decision_close(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = TsmVolScaledStrategy("default", _params())
        assert strategy.on_close(view_at(fixture_bars, 70)) is not None and strategy.decisions == 1
        assert strategy.on_close(view_at(fixture_bars, 70, hour=5)) is None and strategy.decisions == 1
        with pytest.raises(PortfolioStrategyError, match="in order"):
            strategy.on_close(view_at(fixture_bars, 70))

    def test_signs_inverse_volatility_unit_gross_and_exclusions(self, fixture_bars: dict[str, list[Bar]]) -> None:
        """Decision day 70 (``tests/momentum_fixtures.py``): UP and MID rise, DN and DN2 fall, FLAT's return is exactly
        zero and GAP has no bar on day 68: both are flat and recorded; the record counts them apart."""
        strategy = TsmVolScaledStrategy("default", _params())
        weights = strategy.on_close(view_at(fixture_bars, 70))
        assert weights is not None and set(weights) == {"UPUSDT", "MIDUSDT", "DNUSDT", "DN2USDT"}
        assert weights["UPUSDT"] > ZERO and weights["MIDUSDT"] > ZERO
        assert weights["DNUSDT"] < ZERO and weights["DN2USDT"] < ZERO
        assert abs(weights_gross(weights) - 1) < D("1e-20"), "unit gross; the allocator's basket target sizes it"
        closes = momentum_closes()
        sigma = {s: plain_volatility(closes[s][39:70]) for s in weights}  # type: ignore[arg-type]
        total = sum(1.0 / v for v in sigma.values())
        for symbol, w in weights.items():
            assert math.isclose(abs(float(w)), (1.0 / sigma[symbol]) / total, rel_tol=1e-9), symbol
        record = strategy.decision_record()
        assert record["universe"] == ["UPUSDT", "MIDUSDT", "FLATUSDT", "DNUSDT", "DN2USDT", "GAPUSDT"]
        assert record["signalled"] == 4 and record["held_long"] == 2 and record["held_short"] == 2
        assert record["no_signal"] == 2 and record["no_volatility"] == 0 and "banded" not in record
        assert record["no_signal_names"] == ["FLATUSDT", "GAPUSDT"] and record["no_volatility_names"] == []
        assert record["long_leg"] == ["UPUSDT", "MIDUSDT"] and record["short_leg"] == ["DNUSDT", "DN2USDT"]
        assert record["signal_window"] == {"start_day_ms": _day(47), "end_day_ms": _day(68)}
        assert record["volatility_window"] == {"start_day_ms": _day(39), "end_day_ms": _day(69)}
        expected = expected_signals(70)
        assert record["trailing_return"] == {s: str(expected[s]) for s in record["universe"] if s in expected}
        assert "funding_per_day" in record, "T8's funding family reads an H5 run as it reads an H4 one"

    def test_a_signalled_name_without_a_volatility_is_flat_and_counted_apart(
        self, fixture_bars: dict[str, list[Bar]]
    ) -> None:
        """Decision day 71: GAP has both closes of the signal again, but day 68 is inside its volatility window."""
        strategy = TsmVolScaledStrategy("default", _params())
        weights = strategy.on_close(view_at(fixture_bars, 71))
        assert weights is not None and "GAPUSDT" not in weights
        record = strategy.decision_record()
        assert expected_signals(71)["GAPUSDT"] > ZERO and "GAPUSDT" in record["trailing_return"]
        assert "GAPUSDT" not in record["volatility"]
        assert record["signalled"] == 6 and record["no_signal"] == 0
        assert record["no_volatility"] == 1 and record["no_volatility_names"] == ["GAPUSDT"]
        assert record["held_long"] + record["held_short"] == 5 and abs(weights_gross(weights) - 1) < D("1e-20")

    def test_no_held_name_gives_an_empty_book(self) -> None:
        assert inverse_volatility_weights((), (), {}) == {}

    def test_inverse_volatility_weights_are_pure_arithmetic(self) -> None:
        weights = inverse_volatility_weights(["S"], ["L1", "L2"], {"S": D("0.5"), "L1": D("0.5"), "L2": D("1.0")})
        assert weights == {"S": D("-0.4"), "L1": D("0.4"), "L2": D("0.2")}

    def test_an_ended_name_leaves_the_universe_and_the_book(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = TsmVolScaledStrategy("default", _params())
        weights = strategy.on_close(view_at(fixture_bars, 70, ended=frozenset({"UPUSDT"})))
        assert weights is not None and "UPUSDT" not in weights
        assert strategy.decision_record()["excluded"] == {"ended": 1}

    def test_inverted_flag_flips_every_weight(self, fixture_bars: dict[str, list[Bar]]) -> None:
        plain = TsmVolScaledStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        inverted = TsmVolScaledStrategy("default", _params(invert_direction=True))
        flipped = inverted.on_close(view_at(fixture_bars, 70))
        assert plain is not None and flipped == {s: -w for s, w in plain.items()}
        assert inverted.strategy_id == "tsm_vol_scaled/default+inverted" and inverted.decision_record()["inverted"]

    @pytest.mark.parametrize("cls", [TsmVolScaledStrategy, TsmVolScaledBandedStrategy, NaiveTsmStrategy])
    def test_state_round_trip(self, cls: type[TsmVolScaledStrategy], fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = cls("default", _params())
        strategy.on_close(view_at(fixture_bars, 70))
        state = strategy.state_dict()
        assert state["extra"] == {} and state["decisions"] == 1, "the estimator's inputs are recomputed from the view"
        other = cls("default", _params())
        other.load_state(state)
        assert other.state_dict() == state
        assert other.on_close(view_at(fixture_bars, 71)) == strategy.on_close(view_at(fixture_bars, 71))
        assert other.decision_record() == strategy.decision_record() and other.decisions == 2
        with pytest.raises(PortfolioStrategyError, match="different strategy"):
            NaiveMomentumStrategy("default", _params()).load_state(state)


# --------------------------------------------------------------------------------------
# H5b
# --------------------------------------------------------------------------------------


def _zigzag(up: str, down: str, days: int = 72) -> list[Decimal | None]:
    """Daily closes alternating ``+up`` and ``+down``: a return of a chosen size against a daily sd of a chosen size."""
    out: list[Decimal | None] = [D(100)]
    price = D(100)
    for i in range(1, days):
        price = price * (D(1) + D(up if i % 2 else down))
        out.append(q2(price))
    return out


@pytest.fixture(scope="module")
def band_bars() -> dict[str, list[Bar]]:
    """A cross-section for the band: LONG and SHORT trend through a 5 % daily noise (|z| about 2.4), EVEN and ODD only
    zigzag (|z| about 0.2); on decision day 70 their 21-1 returns are of opposite sign and inside the band."""
    closes = {
        "LONGUSDT": _zigzag("0.07", "-0.03"),
        "SHORTUSDT": _zigzag("-0.07", "0.03"),
        "EVENUSDT": _zigzag("0.05", "-0.05"),
        "ODDUSDT": _zigzag("-0.05", "0.05"),
    }
    volumes = {"LONGUSDT": 400_000_000, "SHORTUSDT": 300_000_000, "EVENUSDT": 200_000_000, "ODDUSDT": 100_000_000}
    return {s: bars_with_daily_closes(s, 0, c, quote_volume=volumes[s]) for s, c in closes.items()}


def _z_scores(bars_by: Mapping[str, list[Bar]], day: int) -> dict[str, Decimal]:
    strategy = TsmVolScaledStrategy("default", _params())
    view = view_at(bars_by, day)
    universe = list(bars_by)
    values, sigma = strategy.signal.values(view, universe), strategy.volatility.values(view, universe)
    return {s: band_z_score(values[s], sigma[s], 21, 365) for s in universe}


class TestBand:
    def test_the_side_of_a_z_score_inclusive_thresholds(self) -> None:
        band = D("0.5")
        assert band_side(D("0.5"), band) == 1 and band_side(D("-0.5"), band) == -1, "exactly at the band: held"
        assert band_side(D("0.4999999999999"), band) == 0 and band_side(D("-0.4999999999999"), band) == 0
        assert band_side(D("0.5000000000001"), band) == 1 and band_side(D("-0.5000000000001"), band) == -1
        assert band_side(ZERO, band) == 0

    def test_the_z_score_is_the_return_in_units_of_its_horizon(self) -> None:
        z = band_z_score(D("0.1"), D("0.5"), 21, 365)
        assert math.isclose(float(z), 0.1 / (0.5 * math.sqrt(21 / 365)), rel_tol=1e-12)
        assert math.isclose(
            float(band_z_score(D("0.1"), D("0.5"), 7, 365)), 0.1 / (0.5 * math.sqrt(7 / 365)), rel_tol=1e-12
        )

    def test_inside_and_outside_the_band(self, band_bars: dict[str, list[Bar]]) -> None:
        z = _z_scores(band_bars, 70)
        assert z["LONGUSDT"] > D("0.5") and z["SHORTUSDT"] < D("-0.5")
        assert abs(z["EVENUSDT"]) < D("0.5") and abs(z["ODDUSDT"]) < D("0.5")
        banded = TsmVolScaledBandedStrategy("default", _params(band={"z": 0.5}))
        weights = banded.on_close(view_at(band_bars, 70))
        assert weights is not None and set(weights) == {"LONGUSDT", "SHORTUSDT"}
        record = banded.decision_record()
        assert record["signalled"] == 4 and record["held_long"] == 1 and record["held_short"] == 1
        assert record["banded"] == 2 and record["no_signal"] == 0 and record["no_volatility"] == 0
        assert record["long_leg"] == ["LONGUSDT"] and record["short_leg"] == ["SHORTUSDT"]
        # the same names in H5a: the book holds all four, and H5b's weights among the held names are H5a's renormalised
        plain = TsmVolScaledStrategy("default", _params()).on_close(view_at(band_bars, 70))
        assert plain is not None and set(plain) == set(z)
        held = abs(plain["LONGUSDT"]) + abs(plain["SHORTUSDT"])
        assert abs(weights["LONGUSDT"] - plain["LONGUSDT"] / held) < D("1e-20")
        assert abs(weights["SHORTUSDT"] - plain["SHORTUSDT"] / held) < D("1e-20")
        assert abs(weights_gross(weights) - 1) < D("1e-20")

    @pytest.mark.parametrize("symbol", ["LONGUSDT", "SHORTUSDT"])
    def test_a_name_exactly_at_the_band_is_held_and_just_inside_it_is_not(
        self, band_bars: dict[str, list[Bar]], symbol: str
    ) -> None:
        z = _z_scores(band_bars, 70)[symbol]
        at = TsmVolScaledBandedStrategy("default", _params(band={"z": str(abs(z))}))
        weights = at.on_close(view_at(band_bars, 70))
        assert weights is not None and symbol in weights, "an inclusive threshold"
        assert (weights[symbol] > ZERO) == (z > ZERO)
        above = TsmVolScaledBandedStrategy("default", _params(band={"z": str(abs(z) + D("1e-20"))}))
        weights = above.on_close(view_at(band_bars, 70))
        assert weights is not None and symbol not in weights
        assert above.decision_record()["banded"] >= 1

    def test_the_square_root_uses_the_signals_lookback(self, band_bars: dict[str, list[Bar]]) -> None:
        strategy = TsmVolScaledBandedStrategy("default", _params(signal={"lookback_days": 7, "skip_days": 1}))
        view = view_at(band_bars, 70)
        value = strategy.signal.values(view, ["LONGUSDT"])["LONGUSDT"]
        sigma = strategy.volatility.values(view, ["LONGUSDT"])["LONGUSDT"]
        z = band_z_score(value, sigma, 7, 365)
        assert strategy._side(value, sigma) == band_side(z, D("0.5"))
        at_seven = TsmVolScaledBandedStrategy(
            "default", _params(signal={"lookback_days": 7, "skip_days": 1}, band={"z": str(abs(z))})
        )
        assert at_seven._side(value, sigma) == (1 if z > ZERO else -1)
        # the same threshold under a 21-day root would read a smaller z and leave the name inside the band
        at_twenty_one = TsmVolScaledBandedStrategy("default", _params(band={"z": str(abs(z))}))
        assert at_twenty_one._side(value, sigma) == 0

    def test_a_zero_signal_is_no_signal_not_banded(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = TsmVolScaledBandedStrategy("default", _params())
        strategy.on_close(view_at(fixture_bars, 70))
        record = strategy.decision_record()
        assert record["no_signal_names"] == ["FLATUSDT", "GAPUSDT"], "FLAT's z is exactly zero: no signal, not banded"
        # the one banded name is MID: a small return against the 50 % jump of day 69 inside its volatility window
        assert record["signalled"] == 4 and record["banded"] == 1 and record["long_leg"] == ["UPUSDT"]
        assert record["short_leg"] == ["DNUSDT", "DN2USDT"]

    def test_a_plain_threshold_without_hysteresis_or_state(self, band_bars: dict[str, list[Bar]]) -> None:
        carried = TsmVolScaledBandedStrategy("default", _params())
        carried.on_close(view_at(band_bars, 70))
        fresh = TsmVolScaledBandedStrategy("default", _params())
        assert carried.on_close(view_at(band_bars, 71)) == fresh.on_close(view_at(band_bars, 71))
        assert carried.state_dict()["extra"] == {}

    def test_config(self) -> None:
        assert TsmVolScaledBandedStrategy("default", _params()).band_z == DEFAULT_BAND_Z == D("0.5")
        assert TsmVolScaledBandedStrategy("default", _params(band={"z": 1})).band_z == D(1)
        for bad in (0, -0.5):
            with pytest.raises(ConfigError, match="band.z must be > 0"):
                TsmVolScaledBandedStrategy("default", _params(band={"z": bad}))
        with pytest.raises(ConfigError, match="must be a number"):
            TsmVolScaledBandedStrategy("default", _params(band={"z": True}))


# --------------------------------------------------------------------------------------
# the twin
# --------------------------------------------------------------------------------------


class TestNaiveTsm:
    @pytest.mark.parametrize("day", [70, 71])
    def test_the_weights_are_naive_momentums(self, fixture_bars: dict[str, list[Bar]], day: int) -> None:
        twin = NaiveTsmStrategy("default", _params())
        naive = NaiveMomentumStrategy("default", _params())
        assert twin.on_close(view_at(fixture_bars, day)) == naive.on_close(view_at(fixture_bars, day))
        assert twin.strategy_id == "naive_tsm/default" and twin.hedged_book is False and naive.hedged_book is True
        record, source = twin.decision_record(), naive.decision_record()
        for key in ("universe", "long_leg", "short_leg", "trailing_return", "signal_window", "funding_per_day"):
            assert record[key] == source[key], key
        assert record["no_signal_names"] == source["no_signal"], "naive_momentum's list, kept under its own key"
        assert record["no_signal"] == len(source["no_signal"])
        assert record["held_long"] == len(source["long_leg"]) and record["held_short"] == len(source["short_leg"])
        assert record["signalled"] == record["held_long"] + record["held_short"]

    def test_it_differs_from_h5a_by_the_per_name_scaling_only(self, fixture_bars: dict[str, list[Bar]]) -> None:
        twin = NaiveTsmStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        h5a = TsmVolScaledStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        assert twin is not None and h5a is not None and set(twin) == set(h5a)
        assert all((twin[s] > ZERO) == (h5a[s] > ZERO) for s in twin), "the same signs on the same names"
        assert all(abs(w) == D("0.25") for w in twin.values()) and twin != h5a


# --------------------------------------------------------------------------------------
# through the set harness
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def fixture_set() -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    return carry_set()


@pytest.fixture(scope="module")
def runs(
    tmp_path_factory: pytest.TempPathFactory, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
) -> dict[str, tuple[PortfolioBacktest, PortfolioResult]]:
    out: dict[str, tuple[PortfolioBacktest, PortfolioResult]] = {}
    for name in (*TSM_NAMES, "naive_momentum"):
        out[name] = run(tmp_path_factory.mktemp(name), fixture_set[0], name, trial_id=name)
        assert out[name][1].status == "completed" and out[name][1].fills
    return out


#: The golden figures of each strategy on ``carry_set()`` under ``strategy_config``: a change here means the strategy,
#: the allocator or the simulator moved. Regenerate only after the re-derivation test below passes and the cause is
#: known.
GOLDEN: dict[str, dict[str, object]] = {
    "tsm_vol_scaled": {
        "fills_decisions": (233, 253),
        "final_equity_usd": "9152.218745836049579999999994",
        "first_counts": (6, 3, 3, 0),
    },
    "tsm_vol_scaled_banded": {
        "fills_decisions": (163, 177),
        "final_equity_usd": "9361.879789873328580000000000",
        "first_counts": (6, 2, 3, 0),
    },
    "naive_tsm": {
        "fills_decisions": (242, 256),
        "final_equity_usd": "9120.493349698468560000000000",
        "first_counts": (6, 3, 3, 0),
    },
}


class TestRuns:
    def test_h5a_weights_re_derived_from_the_raw_bars(
        self,
        runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]],
        fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]],
    ) -> None:
        _, res = runs["tsm_vol_scaled"]
        closes = {s: daily_closes_of(bs) for s, bs in fixture_set[1].items()}
        in_window = [a for a in res.allocations if a["in_window"]]
        assert len(in_window) == 40
        for a in in_window:
            d = day_start_ms(a["decision_time_ms"])
            assert a["volatility_window"] == {"start_day_ms": d - 31 * MS_PER_DAY, "end_day_ms": d - MS_PER_DAY}
            sign: dict[str, float] = {}
            sigma: dict[str, float] = {}
            for s in a["universe"]:
                end, start = closes[s].get(d - 2 * MS_PER_DAY), closes[s].get(d - 23 * MS_PER_DAY)
                window = [closes[s].get(d - (31 - i) * MS_PER_DAY) for i in range(31)]
                assert end is not None and start is not None and all(c is not None for c in window)
                sign[s] = 1.0 if end > start else -1.0
                sigma[s] = plain_volatility(window)  # type: ignore[arg-type]
            total = sum(1.0 / v for v in sigma.values())
            assert a["signalled"] == len(sigma) == 6 and a["no_signal"] == 0 and a["no_volatility"] == 0
            assert a["held_long"] + a["held_short"] == 6
            assert a["names_long"] == a["held_long"] and a["names_short"] == a["held_short"]
            assert set(a["weights"]) == set(sigma)
            for s, w in a["weights"].items():
                assert math.isclose(float(w), sign[s] * (1.0 / sigma[s]) / total, rel_tol=1e-9), (d, s)
            assert a["hedged_book"] is False

    def test_decisions_at_the_decision_close_and_fills_at_the_next_open(
        self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]]
    ) -> None:
        bt, res = runs["tsm_vol_scaled"]
        decisions = [d for d in res.decisions if d.source == "strategy"]
        assert decisions and all((d.decision_time_ms + 1) % MS_PER_DAY == H for d in decisions)
        assert all(f.fill.fill_time_ms % MS_PER_DAY == H for f in res.fills if f.strategy_id != "forced_close")
        metrics = res.compute_metrics()
        assert metrics["allocation"]["decision_days"] == 40 and D(str(metrics["gross_exposure_fraction_mean"])) > 0

    def test_h5b_accounts_for_every_signalled_name(
        self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]]
    ) -> None:
        _, res = runs["tsm_vol_scaled_banded"]
        in_window = [a for a in res.allocations if a["in_window"]]
        for a in in_window:
            assert a["held_long"] + a["held_short"] + a["banded"] + a["no_volatility"] == a["signalled"]
            assert a["signalled"] + a["no_signal"] == len(a["universe"])
            assert a["names_long"] == a["held_long"] and a["names_short"] == a["held_short"]
        assert any(a["banded"] for a in in_window), "the band binds on this fixture"
        assert any(a["held_long"] + a["held_short"] for a in in_window)

    def test_naive_tsm_trades_naive_momentums_book_on_every_decision(
        self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]]
    ) -> None:
        twin = [a["weights"] for a in runs["naive_tsm"][1].allocations]
        naive = [a["weights"] for a in runs["naive_momentum"][1].allocations]
        assert twin == naive and any(twin)
        assert all(a["hedged_book"] is False for a in runs["naive_tsm"][1].allocations)
        assert all(a["hedged_book"] is True for a in runs["naive_momentum"][1].allocations)

    @pytest.mark.parametrize("name", TSM_NAMES)
    def test_golden_fixture_run(self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]], name: str) -> None:
        _, res = runs[name]
        metrics = res.compute_metrics()
        first = next(a for a in res.allocations if a["in_window"])
        actual = {
            "fills_decisions": (metrics["fills"], metrics["decisions"]),
            "final_equity_usd": str(metrics["final_equity_usd"]),
            "first_counts": (first["signalled"], first["held_long"], first["held_short"], first["no_signal"]),
        }
        assert actual == GOLDEN[name]

    @pytest.mark.parametrize("name", TSM_NAMES)
    def test_two_runs_are_byte_identical(self, tmp_path: Path, name: str) -> None:
        ds, _ = carry_set(days=95, start_day=70, hhh_end_day=95)
        bt_a, res_a = run(tmp_path / "a", ds, name, trial_id="a")
        bt_b, res_b = run(tmp_path / "b", ds, name, trial_id="b")
        assert res_a.fills and res_a.status == res_b.status == "completed"
        for file in SET_RESULT_FILES:
            assert (bt_a.out_dir / file).read_bytes() == (bt_b.out_dir / file).read_bytes(), file

    @pytest.mark.parametrize("name", ["tsm_vol_scaled", "tsm_vol_scaled_banded"])
    def test_future_bars_change_no_decision_before_the_shift(self, tmp_path: Path, name: str) -> None:
        """Permuting one symbol's bars after a decision close changes nothing before it. The permutation starts with the
        01:00 bar of day 85, so C(85) is the first changed daily close: the decision of day 86 still has its signal (the
        skip day) and reads C(85) in the volatility, the one difference to H4's series."""
        ds, bars = carry_set(days=100, start_day=70, hhh_end_day=100)
        _, full = run(tmp_path / "full", ds, name, trial_id="full")
        t_shift = DAY0_MS + 85 * MS_PER_DAY + H - 1
        aaa = bars["AAAUSDT"]
        t_index = next(i for i, b in enumerate(aaa) if b.close_time_ms == t_shift)
        shuffled = shuffle_after(aaa, t_index, seed=21)
        assert shuffled[-1].close != aaa[-1].close
        other_ds = MarketDataSet.from_market_data(
            [market(shuffled, md.funding, declared_hours=8) if s == "AAAUSDT" else md for s, md in ds.data.items()],
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            warmup_bars=ds.warmup_bars,
            listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
        )
        _, other = run(tmp_path / "other", other_ds, name, trial_id="other")

        def prefix(r: PortfolioResult) -> tuple[object, ...]:
            return (
                [p for p in r.equity if p.close_time_ms <= t_shift],
                [row for row in r.per_bar if row.close_time_ms <= t_shift],
                [f for f in r.fills if f.fill.fill_time_ms <= t_shift],
                [d for d in r.decisions if d.decision_time_ms <= t_shift],
                [a for a in r.allocations if a["decision_time_ms"] <= t_shift],
            )

        assert prefix(full) == prefix(other) and full.fills
        later_full = [a for a in full.allocations if a["decision_time_ms"] > t_shift]
        later_other = [a for a in other.allocations if a["decision_time_ms"] > t_shift]
        assert later_full[0]["trailing_return"]["AAAUSDT"] == later_other[0]["trailing_return"]["AAAUSDT"]
        assert later_full[0]["volatility"]["AAAUSDT"] != later_other[0]["volatility"]["AAAUSDT"]
        assert later_full[1]["trailing_return"]["AAAUSDT"] != later_other[1]["trailing_return"]["AAAUSDT"]

    def test_the_h5_scale_and_envelope_through_the_harness(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        """The two committed H5 files: the book starts at 100,000 USD and E-45's two hedged limits are recorded as not
        applying, by the strategy's declaration. Moved at E-57 onto a draft copy of H5's document (``hypothesis_path``):
        the real one reads CLOSED and registers no ``H5-dev`` trial, train-only included."""
        ds = fixture_set[0]
        spec = PortfolioRunSpec(
            strategy_config=strategy_config("tsm_vol_scaled"),
            risk_limits=load_risk_limits(ROOT / "config" / "risk" / "h5.yaml"),
            sim_config=SimConfig.from_yaml(ROOT / "config" / "execution" / "h5_research.yaml"),
            symbols=ds.symbols,
            interval="1h",
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            split="synthetic",
            warmup_bars=ds.warmup_bars,
            purpose="test",
            hypothesis_id="H5-dev",
            trial_id="h5-envelope",
            registry=write_h3_registry(tmp_path / "registry.csv", ds),
        )
        with TrialRegistry(tmp_path / "trials.db") as trials:
            res = PortfolioBacktest(
                spec,
                ds,
                artifacts_dir=tmp_path / "art",
                registry=trials,
                keep_per_bar=True,
                hypothesis_path=draft_h5_document(tmp_path),
            ).run()
            row = trials.get("h5-envelope")
        assert res.status == "completed" and res.compute_metrics()["initial_equity_usd"] == "100000"
        assert row is not None and row.hypothesis_id == "H5-dev" and not row.reads_validation
        in_window = [a for a in res.allocations if a["in_window"]]
        assert in_window and all(a["hedged_book"] is False for a in in_window)
        assert all(a["net_drift"]["applies"] is False and not a["net_drift"]["trims"] for a in in_window)
        assert all(a["beta_exposure"]["applies"] is False and not a["beta_exposure"]["scaled"] for a in in_window)


# --------------------------------------------------------------------------------------
# the full-book rule of a directional book
# --------------------------------------------------------------------------------------


def _stub(strategy_id: str, *records: Mapping[str, object]) -> RunArtifacts:
    return SimpleNamespace(  # type: ignore[return-value]
        strategy_id=strategy_id,
        allocations=[{"in_window": True, "universe_size": 30, "vol_warm": True, **r} for r in records],
        config={"params": {"universe": {"top_n": 30}}},
    )


class TestFullBookRule:
    def test_h5a_and_the_twin_every_signalled_name_is_held(self) -> None:
        for name in ("tsm_vol_scaled/default", "tsm_vol_scaled/default+inverted", "naive_tsm/default"):
            full = {"signalled": 28, "held_long": 20, "held_short": 8, "no_signal": 2}
            lost = {"signalled": 28, "held_long": 20, "held_short": 7, "no_signal": 2, "no_volatility": 1}
            none = {"signalled": 0, "held_long": 0, "held_short": 0, "no_signal": 30}
            days = full_book_decision_days(_stub(name, full, lost, none, {"in_window": False, **full}))
            assert days.rule == "all_signalled" and days.decision_days == 3
            assert days.full_book_days == days.full_book_days_by_days_own_k == 1
            assert days.k == 0 and days.leg_sizes == ()

    def test_h5b_a_banded_name_counts_as_accounted_for(self) -> None:
        full = {"signalled": 30, "held_long": 12, "held_short": 8, "banded": 10, "no_signal": 0}
        lost = {"signalled": 30, "held_long": 12, "held_short": 8, "banded": 9, "no_signal": 0, "no_volatility": 1}
        assert full_book_decision_days(_stub("tsm_vol_scaled_banded/default", full, lost)).full_book_days == 1
        # every name inside the band is still a full book: the rule asks whether a name could be held, not if it was
        flat = {"signalled": 30, "held_long": 0, "held_short": 0, "banded": 30, "no_signal": 0}
        assert full_book_decision_days(_stub("tsm_vol_scaled_banded/default", flat)).full_book_days == 1

    def test_a_record_without_the_counts_is_not_a_full_book(self) -> None:
        assert full_book_decision_days(_stub("tsm_vol_scaled/default", {"universe": []})).full_book_days == 0
        bad = {"signalled": True, "held_long": True, "held_short": 0}
        assert full_book_decision_days(_stub("tsm_vol_scaled/default", bad)).full_book_days == 0

    def test_t4s_count_needs_the_universe_at_top_n_and_a_warm_estimator(self) -> None:
        """docs/HYPOTHESIS_H5.md §1.5: the smoke runs' 92 of 92 included the flat days and the universe of 25."""
        full = {"signalled": 30, "held_long": 20, "held_short": 10, "no_signal": 0}
        thin = {**full, "signalled": 25, "held_long": 15, "universe_size": 25}
        cold = {**full, "vol_warm": False}
        for name in ("tsm_vol_scaled/default", "tsm_vol_scaled_banded/default", "naive_tsm/default"):
            days = full_book_decision_days(_stub(name, full, thin, cold))
            assert days.rule == "all_signalled" and days.decision_days == 3
            assert days.full_book_days == 1, "T4's count"
            assert days.full_book_days_by_days_own_k == 3, "the rule on each day's own universe, reported alongside"

    def test_t4s_count_fails_closed_on_a_record_or_a_config_that_does_not_say(self) -> None:
        full = {"signalled": 30, "held_long": 20, "held_short": 10, "no_signal": 0}
        run = _stub("tsm_vol_scaled/default", full)
        no_size = {k: v for k, v in run.allocations[0].items() if k != "universe_size"}
        no_warm = {k: v for k, v in run.allocations[0].items() if k != "vol_warm"}
        assert full_book_decision_days(_stub("tsm_vol_scaled/default")).decision_days == 0
        for record in (no_size, no_warm):
            bare = SimpleNamespace(strategy_id=run.strategy_id, allocations=[record], config=run.config)
            assert full_book_decision_days(bare).full_book_days == 0  # type: ignore[arg-type]
            assert full_book_decision_days(bare).full_book_days_by_days_own_k == 1  # type: ignore[arg-type]
        no_top_n = SimpleNamespace(strategy_id=run.strategy_id, allocations=run.allocations, config={"params": {}})
        assert full_book_decision_days(no_top_n).full_book_days == 0  # type: ignore[arg-type]

    def test_the_leg_rules_are_untouched(self) -> None:
        legs = {"leg_size": 2, "short_leg": ["A", "B"], "long_leg": ["C", "D"]}
        assert full_book_decision_days(_stub("rank_momentum/default", legs), k=2).rule == "exactly_k_per_leg"
        assert full_book_decision_days(_stub("rank_carry_buffered/default", legs), k=2).rule == "at_least_k_per_leg"
        assert full_book_decision_days(_stub("market_ew/default", {})).rule == "no_legs"
        # a caller that asks for a leg rule gets it on a directional run too
        assert full_book_decision_days(_stub("tsm_vol_scaled/default", legs), k=2).rule == "exactly_k_per_leg"

    def test_on_the_fixture_runs(self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]]) -> None:
        for name in TSM_NAMES:
            bt, _ = runs[name]
            days = full_book_decision_days(RunArtifacts.load(bt.out_dir))
            assert days.rule == "all_signalled" and days.decision_days == 40 and days.full_book_days == 40, name
