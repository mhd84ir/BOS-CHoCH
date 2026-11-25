"""E-76: the H7 strategies (``cts/strategies/lowvol.py``): the trailing β and its rules on hand-built series, the
β-balanced weights, H7a's legs and weights re-derived from raw closes with the standard library, the twin's median rule,
causality, determinism and the state round trip; then both strategies through the symbol-set harness on a synthetic set
that holds BTCUSDT (golden figures, byte-identical reruns, a permuted future changing nothing before it); last, the two
E-71 tools that read the catalog, which still refuse a strategy added after E-71."""

from __future__ import annotations

import dataclasses
import math
import statistics
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import SET_RESULT_FILES, PortfolioBacktest, PortfolioResult
from cts.config.loader import ConfigError
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar
from cts.research import e71_launcher as launcher
from cts.research import e71_overlay_run as overlay_runner
from cts.research.e71_launcher import LauncherError
from cts.strategies.carry import PortfolioStrategyError, dollar_neutral_weights
from cts.strategies.catalog import (
    PORTFOLIO_STRATEGY_CLASSES,
    build_portfolio_strategy,
    is_portfolio_strategy,
    load_strategy,
    strategy_ids,
    strategy_is_buffered,
)
from cts.strategies.lowvol import (
    DEFAULT_BETA_LOOKBACK_DAYS,
    DEFAULT_BETA_MIN_PAIRS,
    DEFAULT_BETA_REFERENCE_SYMBOL,
    LOWVOL_STRATEGY_CLASSES,
    LowVolBetaBalancedStrategy,
    NaiveLowVolStrategy,
    NameBeta,
    TrailingBeta,
    beta_balanced_weights,
    daily_return_pairs,
    median,
    ols_slope,
)
from cts.strategies.portfolio import CloseView, DailyCloseHistory, day_start_ms, is_hedged_book, weights_gross
from cts.strategies.tsm import RealisedVolatility
from tests.carry_fixtures import DAY0_MS, market, settlements
from tests.momentum_fixtures import bars_with_daily_closes, day_close_ms
from tests.synthetic import q2, shuffle_after
from tests.test_e71_runner import POLICY, _entry, _overlay
from tests.test_momentum_strategies import _day, view_at
from tests.test_portfolio_strategy_runs import daily_closes_of, run

D = Decimal
H = MS_PER_HOUR
ROOT = Path(__file__).resolve().parent.parent
ANNUAL = math.sqrt(365)
BTC = "BTCUSDT"
NAMES = ("lowvol_beta_balanced", "naive_lowvol")
DAYS = 110
TINY = D("1e-20")

#: symbol → (β to BTCUSDT's daily return, idiosyncratic amplitude, start price, daily quote volume): the lowest σ̂ are
#: the low-β names, the highest the high-β, high-noise ones; THIN is outside a top-11 universe; GAP has no bar on day 55
DESIGN: Mapping[str, tuple[str, str, int, int]] = {
    BTC: ("1", "0", 20_000, 2_000_000_000),
    "LOWAUSDT": ("0.2", "0.002", 500, 1_500_000_000),
    "LOWBUSDT": ("0.4", "0.003", 800, 1_400_000_000),
    "MIDAUSDT": ("0.8", "0.008", 300, 1_300_000_000),
    "MIDBUSDT": ("1.1", "0.006", 400, 1_200_000_000),
    "MIDCUSDT": ("0.9", "0.012", 600, 1_100_000_000),
    "MIDDUSDT": ("1.3", "0.010", 250, 1_000_000_000),
    "MIDEUSDT": ("1.0", "0.015", 150, 900_000_000),
    "HIGHAUSDT": ("2.0", "0.030", 120, 800_000_000),
    "HIGHBUSDT": ("1.6", "0.045", 900, 700_000_000),
    "GAPUSDT": ("1.0", "0.010", 700, 600_000_000),
    "THINUSDT": ("1.0", "0.010", 100, 1_000_000),
}
GAP_DAY = 55
UNIVERSE = {"top_n": 11, "trailing_days": 30, "min_history_days": 60, "min_window_obs": 20}
VOLATILITY = {"lookback_days": 30, "annualisation_days": 365}
LEGS = {"entry_quantile": 0.2, "exit_quantile": 0.2}
BETA = {"lookback_days": 30, "min_pairs": 20, "reference_symbol": BTC}


def _btc_return(t: int) -> Decimal:
    return (D("0.020"), D("-0.015"), D("0.010"), D("-0.025"), D("0.012"), D("0.004"))[t % 6]


def _noise(t: int, phase: int) -> Decimal:
    return (D(1), D(-1), D("0.5"), D(0), D("-0.5"), D(1), D(-1))[(t + phase) % 7]


def lowvol_closes(days: int = DAYS) -> dict[str, list[Decimal | None]]:
    """Daily closes, cent-quantised: ``C(t) = C(t − 1) × (1 + β r_BTC(t) + a × noise(t))``; GAP misses one day."""
    out: dict[str, list[Decimal | None]] = {}
    for phase, (symbol, (beta, amp, start, _)) in enumerate(DESIGN.items()):
        closes: list[Decimal | None] = [q2(D(start))]
        price = D(start)
        for t in range(1, days):
            price = q2(price * (1 + D(beta) * _btc_return(t) + D(amp) * _noise(t, phase)))
            closes.append(price)
        if symbol == "GAPUSDT":
            closes[GAP_DAY] = None
        out[symbol] = closes
    return out


def lowvol_bars(days: int = DAYS, *, without: Sequence[str] = ()) -> dict[str, list[Bar]]:
    return {
        s: bars_with_daily_closes(s, 0, closes, quote_volume=DESIGN[s][3])
        for s, closes in lowvol_closes(days).items()
        if s not in without
    }


def _params(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "interval": "1h",
        "decision_hour_utc": 0,
        "volatility": VOLATILITY,
        "beta": BETA,
        "universe": UNIVERSE,
        "legs": LEGS,
        "sizing": {"vol_target": {"enabled": False}},
    }
    base.update(extra)
    return base


def _history(symbol: str, closes: Sequence[Decimal | None]) -> DailyCloseHistory:
    return DailyCloseHistory.from_bars(symbol, bars_with_daily_closes(symbol, 0, list(closes)))


# --------------------------------------------------------------------------------------
# the re-derivation, in floats and the standard library (no package code)
# --------------------------------------------------------------------------------------


def plain_volatility(window: Sequence[Decimal | None]) -> float | None:
    if any(c is None for c in window):
        return None
    floats = [float(c) for c in window]  # type: ignore[arg-type]
    returns = [b / a - 1.0 for a, b in zip(floats, floats[1:], strict=False)]
    return statistics.stdev(returns) * ANNUAL


def plain_beta(name: Sequence[Decimal | None], ref: Sequence[Decimal | None] | None, d: int) -> tuple[float, int]:
    """``(β, pairs)`` on decision day ``d`` over the returns of days ``d − 30 … d − 1``; 1 below 20 pairs."""
    xs: list[float] = []
    ys: list[float] = []
    for t in range(d - 30, d):
        if ref is None:
            break
        y0, y1, x0, x1 = name[t - 1], name[t], ref[t - 1], ref[t]
        if y0 is None or y1 is None or x0 is None or x1 is None:
            continue
        ys.append(float(y1) / float(y0) - 1.0)
        xs.append(float(x1) / float(x0) - 1.0)
    if len(xs) < 20:
        return 1.0, len(xs)
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0.0:
        return 1.0, len(xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx, len(xs)


def expected_book(
    closes: Mapping[str, Sequence[Decimal | None]], universe: Sequence[str], d: int
) -> tuple[list[str], list[str], dict[str, float], dict[str, float]]:
    """``(shorts, longs, σ̂, weights)`` of H7a on decision day ``d`` from the closes alone."""
    sigma = {s: v for s in universe if (v := plain_volatility(closes[s][d - 31 : d])) is not None}
    ranked = sorted(sigma, key=lambda s: (-sigma[s], s))
    k = int(D(len(ranked)) * D("0.2"))
    shorts, longs = ranked[:k], ranked[::-1][:k]
    ref = closes.get(BTC)
    beta = {s: plain_beta(closes[s], ref, d)[0] for s in (*shorts, *longs)}
    mean_long = statistics.fmean(beta[s] for s in longs)
    mean_short = statistics.fmean(beta[s] for s in shorts)
    weights = {s: mean_short / (mean_long + mean_short) / k for s in longs}
    weights.update({s: -mean_long / (mean_long + mean_short) / k for s in shorts})
    return shorts, longs, sigma, weights


@pytest.fixture(scope="module")
def fixture_bars() -> dict[str, list[Bar]]:
    return lowvol_bars()


# --------------------------------------------------------------------------------------
# β
# --------------------------------------------------------------------------------------


class TestTrailingBeta:
    def test_the_slope_on_hand_built_pairs(self) -> None:
        xs = [D("0.01"), D("-0.02"), D("0.03"), D("0")]
        assert ols_slope([(2 * x, x) for x in xs]) == D(2)
        assert ols_slope([(2 * x + D("0.005"), x) for x in xs]) == D(2), "an intercept does not move the slope"
        assert ols_slope([(-x / 2, x) for x in xs]) == D("-0.5")
        assert ols_slope([(D("0.01"), D("0.02"))]) is None, "one pair has no slope"
        assert ols_slope([(D("0.01"), D("0.02")), (D("0.03"), D("0.02"))]) is None, "a flat reference has no slope"

    def test_the_window_is_the_volatilitys_and_every_day_pairs(self) -> None:
        closes = lowvol_closes()
        beta = TrailingBeta()
        assert (beta.lookback_days, beta.min_pairs, beta.reference_symbol) == (30, 20, BTC)
        assert (DEFAULT_BETA_LOOKBACK_DAYS, DEFAULT_BETA_MIN_PAIRS, DEFAULT_BETA_REFERENCE_SYMBOL) == (30, 20, BTC)
        assert beta.window(_day(70)) == RealisedVolatility().window(_day(70)) == (_day(39), _day(69))
        assert beta.record(_day(70)) == {"beta_window": {"start_day_ms": _day(39), "end_day_ms": _day(69)}}
        at = day_close_ms(70)
        name, ref = _history("MIDAUSDT", closes["MIDAUSDT"]).known_at(at), _history(BTC, closes[BTC]).known_at(at)
        pairs = daily_return_pairs(name, ref, _day(39), _day(69))
        assert len(pairs) == 30, "the returns of days 40 … 69"
        value = beta.of(name, ref, _day(70))
        expected, n = plain_beta(closes["MIDAUSDT"], closes[BTC], 70)
        assert n == 30 and value.pairs == 30 and not value.fallback
        assert math.isclose(float(value.value), expected, rel_tol=1e-9) and abs(expected - 0.8) < 0.1

    def test_the_reference_on_itself_is_exactly_one(self) -> None:
        closes = lowvol_closes()[BTC]
        known = _history(BTC, closes).known_at(day_close_ms(70))
        assert TrailingBeta().of(known, known, _day(70)) == NameBeta(D(1), 30, False)

    @pytest.mark.parametrize(("holes", "pairs", "fallback"), [(9, 20, False), (10, 19, True)])
    def test_fewer_than_twenty_pairs_means_one(self, holes: int, pairs: int, fallback: bool) -> None:
        """A reference missing days 40 … 40 + holes − 1 loses the pairs of those days and of the day after: 9 holes
        leave 20 pairs (a slope), 10 leave 19 (β = 1, by the rule)."""
        closes = lowvol_closes()
        ref = [None if 40 <= t < 40 + holes else c for t, c in enumerate(closes[BTC])]
        at = day_close_ms(70)
        value = TrailingBeta().of(
            _history("HIGHAUSDT", closes["HIGHAUSDT"]).known_at(at), _history(BTC, ref).known_at(at), _day(70)
        )
        assert value.pairs == pairs == plain_beta(closes["HIGHAUSDT"], ref, 70)[1]
        assert value.fallback is fallback
        if fallback:
            assert value.value == D(1)
        else:
            assert math.isclose(float(value.value), plain_beta(closes["HIGHAUSDT"], ref, 70)[0], rel_tol=1e-9)
            assert value.value != D(1)

    def test_a_missing_day_of_the_name_drops_two_pairs_and_nothing_spans_it(self) -> None:
        closes = lowvol_closes()
        at = day_close_ms(70)
        ref = _history(BTC, closes[BTC]).known_at(at)
        gap = _history("GAPUSDT", closes["GAPUSDT"]).known_at(at)
        assert len(daily_return_pairs(gap, ref, _day(39), _day(69))) == 28, "days 55 and 56 have no pair"
        value = TrailingBeta().of(gap, ref, _day(70))
        assert value.pairs == 28 and not value.fallback
        assert math.isclose(float(value.value), plain_beta(closes["GAPUSDT"], closes[BTC], 70)[0], rel_tol=1e-9)

    def test_btcusdt_missing_means_one_for_every_name(self, fixture_bars: dict[str, list[Bar]]) -> None:
        without = {s: b for s, b in fixture_bars.items() if s != BTC}
        values = TrailingBeta().values(view_at(without, 70), ["LOWAUSDT", "HIGHAUSDT"])
        assert values == {"LOWAUSDT": NameBeta(D(1), 0, True), "HIGHAUSDT": NameBeta(D(1), 0, True)}
        other = TrailingBeta(reference_symbol="ETHUSDT").values(view_at(fixture_bars, 70), ["LOWAUSDT"])
        assert other == {"LOWAUSDT": NameBeta(D(1), 0, True)}, "a reference the view does not hold: no pair"

    def test_a_flat_reference_means_one(self) -> None:
        closes = lowvol_closes()
        at = day_close_ms(70)
        flat = _history(BTC, [D(100)] * DAYS).known_at(at)
        value = TrailingBeta().of(_history("LOWAUSDT", closes["LOWAUSDT"]).known_at(at), flat, _day(70))
        assert value == NameBeta(D(1), 30, True)

    def test_beta_reads_days_d_minus_31_to_d_minus_1_only(self) -> None:
        closes = lowvol_closes()
        at = day_close_ms(70)
        ref = _history(BTC, closes[BTC]).known_at(at)

        def beta_with(day: int) -> Decimal:
            changed = [q2(D(1)) if t == day else c for t, c in enumerate(closes["MIDCUSDT"])]
            return TrailingBeta().of(_history("MIDCUSDT", changed).known_at(at), ref, _day(70)).value

        base = TrailingBeta().of(_history("MIDCUSDT", closes["MIDCUSDT"]).known_at(at), ref, _day(70)).value
        assert beta_with(69) != base and beta_with(39) != base, "d − 1 and d − 31 are read"
        assert beta_with(38) == base and beta_with(70) == base and beta_with(71) == base, "d − 32, d, d + 1 are not"

    def test_config_validation(self) -> None:
        for bad, says in (
            ({"lookback_days": 1}, "lookback_days must be >= 2"),
            ({"lookback_days": 30, "min_pairs": 31}, "min_pairs must lie in 2"),
            ({"lookback_days": 30, "min_pairs": 1}, "min_pairs must lie in 2"),
            ({"reference_symbol": ""}, "reference_symbol must be a non-empty string"),
            ({"reference_symbol": 7}, "reference_symbol must be a non-empty string"),
            ({"min_pairs": 20.5}, "must be an integer"),
        ):
            with pytest.raises(ConfigError, match=says):
                LowVolBetaBalancedStrategy("default", _params(beta=bad))
        defaults = LowVolBetaBalancedStrategy("default", {k: v for k, v in _params().items() if k != "beta"})
        assert defaults.beta == TrailingBeta(30, 20, BTC), "h6_proposal.md §3.2's values"
        assert defaults.volatility == RealisedVolatility(30, 365)


# --------------------------------------------------------------------------------------
# the weights
# --------------------------------------------------------------------------------------


class TestBetaBalancedWeights:
    def test_pure_arithmetic(self) -> None:
        """β̄_low 0.6 and β̄_high 1.8: the long leg holds 1.8 / 2.4 = 0.75 of the gross, the short leg 0.25."""
        beta = {"L1": D("0.5"), "L2": D("0.7"), "S1": D("1.8")}
        weights = beta_balanced_weights(["S1"], ["L1", "L2"], beta)
        assert weights == {"S1": D("-0.25"), "L1": D("0.375"), "L2": D("0.375")}
        assert sum(w * beta[s] for s, w in weights.items()) == ZERO and weights_gross(weights) == D(1)

    def test_equal_leg_betas_give_the_dollar_neutral_book(self) -> None:
        beta = {s: D(1) for s in ("S1", "S2", "L1", "L2")}
        assert beta_balanced_weights(["S1", "S2"], ["L1", "L2"], beta) == dollar_neutral_weights(
            ["S1", "S2"], ["L1", "L2"]
        )

    def test_sum_w_beta_is_zero_at_unit_gross_on_awkward_numbers(self) -> None:
        beta = {"S1": D("1.37"), "S2": D("2.11"), "S3": D("0.93"), "L1": D("0.41"), "L2": D("0.88"), "L3": D("1.02")}
        weights = beta_balanced_weights(["S1", "S2", "S3"], ["L1", "L2", "L3"], beta)
        assert abs(sum(w * beta[s] for s, w in weights.items())) < TINY
        assert abs(weights_gross(weights) - 1) < TINY
        assert all(weights[s] < ZERO for s in ("S1", "S2", "S3")) and all(weights[s] > ZERO for s in ("L1", "L2", "L3"))
        assert len({weights[s] for s in ("L1", "L2", "L3")}) == 1, "equal weight inside a leg"

    def test_a_book_without_both_legs_on_their_sides_is_flat(self) -> None:
        assert beta_balanced_weights([], ["L1"], {"L1": D(1)}) == {}
        assert beta_balanced_weights(["S1"], [], {"S1": D(1)}) == {}
        assert beta_balanced_weights(["S1"], ["L1"], {"S1": D("1.2"), "L1": D("-0.3")}) == {}, "opposite signs"
        assert beta_balanced_weights(["S1"], ["L1"], {"S1": D("1.2"), "L1": D(0)}) == {}, "a zero leg mean"
        both_negative = beta_balanced_weights(["S1"], ["L1"], {"S1": D("-1.5"), "L1": D("-0.5")})
        assert both_negative == {"S1": D("-0.25"), "L1": D("0.75")}, "two negative means: positive shares"


# --------------------------------------------------------------------------------------
# H7a
# --------------------------------------------------------------------------------------


#: H7a's decision of day 70 on the unit fixture: a change here means the signal, β or the weights moved
GOLDEN_DAY_70 = {
    "short_leg": ["HIGHBUSDT", "HIGHAUSDT"],
    "long_leg": ["LOWAUSDT", "LOWBUSDT"],
    "long_share": "0.858068870416",
    "beta_mean_long": "0.301572133819",
    "beta_mean_short": "1.823205810969",
}


class TestLowVolBetaBalanced:
    def test_identity_and_the_catalog(self) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params())
        assert strategy.strategy_id == "lowvol_beta_balanced/default" and is_hedged_book(strategy)
        assert strategy.short_highest and not strategy.buffered and not strategy_is_buffered("lowvol_beta_balanced")
        assert set(LOWVOL_STRATEGY_CLASSES) == set(NAMES)
        for name in NAMES:
            assert f"{name}/default" in strategy_ids() and is_portfolio_strategy(name)
            assert PORTFOLIO_STRATEGY_CLASSES[name] is LOWVOL_STRATEGY_CLASSES[name]
            assert PORTFOLIO_STRATEGY_CLASSES[name].hedged_book is True, "long-short books: §7.3 and §7.4 apply"
        with pytest.raises(PortfolioStrategyError, match="variant"):
            LowVolBetaBalancedStrategy("other", _params())
        with pytest.raises(ConfigError, match="has no buffer"):
            LowVolBetaBalancedStrategy("default", _params(legs={"entry_quantile": 0.2, "exit_quantile": 0.4}))

    def test_decides_only_at_the_decision_close(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params())
        assert strategy.on_close(view_at(fixture_bars, 70)) and strategy.decisions == 1
        assert strategy.on_close(view_at(fixture_bars, 70, hour=5)) is None and strategy.decisions == 1
        with pytest.raises(PortfolioStrategyError, match="in order"):
            strategy.on_close(view_at(fixture_bars, 70))

    @pytest.mark.parametrize("day", [70, 71, 90])
    def test_legs_and_weights_re_derived_from_the_closes(self, fixture_bars: dict[str, list[Bar]], day: int) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params())
        weights = strategy.on_close(view_at(fixture_bars, day))
        record = strategy.decision_record()
        closes = lowvol_closes()
        universe = record["universe"]
        assert "THINUSDT" not in universe and len(universe) == 11
        shorts, longs, sigma, expected = expected_book(closes, universe, day)
        assert record["short_leg"] == shorts and record["long_leg"] == longs and record["leg_size"] == 2
        assert record["no_signal"] == (["GAPUSDT"] if 56 <= day <= 86 else [])
        assert record["ranked"] == len(sigma) and list(record["volatility"]) == sorted(sigma, key=lambda s: -sigma[s])
        assert weights is not None and set(weights) == set(expected)
        for symbol, w in weights.items():
            assert math.isclose(float(w), expected[symbol], rel_tol=1e-9), symbol
        beta = {s: D(v) for s, v in record["beta"].items()}
        assert set(beta) == set(weights) and record["beta_pairs"] == {s: 30 for s in weights}
        assert record["beta_fallback"] == [] and record["beta_balanced"] is True
        assert abs(sum(w * beta[s] for s, w in weights.items())) < TINY, "Σ wβ = 0"
        assert abs(D(record["sum_w_beta"])) < TINY
        assert abs(weights_gross(weights) - 1) < TINY, "unit gross"
        assert abs(D(record["long_share"]) + D(record["short_share"]) - 1) < TINY
        mean_long, mean_short = D(record["beta_mean_long"]), D(record["beta_mean_short"])
        assert abs(D(record["long_share"]) - mean_short / (mean_long + mean_short)) < TINY
        assert record["volatility_window"] == {"start_day_ms": _day(day - 31), "end_day_ms": _day(day - 1)}
        assert record["beta_window"] == record["volatility_window"]
        assert "funding_per_day" in record, "T8's funding family reads an H7 run as it reads an H4 one"

    def test_golden_decision_of_day_70(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params())
        strategy.on_close(view_at(fixture_bars, 70))
        record = strategy.decision_record()
        q = D("1e-12")
        actual = {
            "short_leg": record["short_leg"],
            "long_leg": record["long_leg"],
            "long_share": str(D(record["long_share"]).quantize(q)),
            "beta_mean_long": str(D(record["beta_mean_long"]).quantize(q)),
            "beta_mean_short": str(D(record["beta_mean_short"]).quantize(q)),
        }
        assert actual == GOLDEN_DAY_70

    def test_btcusdt_missing_gives_the_dollar_neutral_legs(self, fixture_bars: dict[str, list[Bar]]) -> None:
        without = {s: b for s, b in fixture_bars.items() if s != BTC}
        strategy = LowVolBetaBalancedStrategy("default", _params())
        weights = strategy.on_close(view_at(without, 70))
        record = strategy.decision_record()
        shorts, longs = record["short_leg"], record["long_leg"]
        assert weights == dollar_neutral_weights(shorts, longs) and len(shorts) == len(longs) == 2
        assert sorted(record["beta_fallback"]) == sorted([*shorts, *longs])
        assert set(record["beta"].values()) == {"1"} and set(record["beta_pairs"].values()) == {0}
        assert D(record["long_share"]) == D(record["short_share"]) == D("0.5")

    def test_a_reference_with_too_few_pairs_gives_beta_one(self) -> None:
        """BTCUSDT without days 40 … 49: every leg name keeps 19 pairs, so every β is 1 and the book is ½ / ½."""
        closes = lowvol_closes()
        closes[BTC] = [None if 40 <= t < 50 else c for t, c in enumerate(closes[BTC])]
        bars = {s: bars_with_daily_closes(s, 0, c, quote_volume=DESIGN[s][3]) for s, c in closes.items()}
        strategy = LowVolBetaBalancedStrategy("default", _params())
        weights = strategy.on_close(view_at(bars, 70))
        record = strategy.decision_record()
        assert set(record["beta_pairs"].values()) == {19} and set(record["beta"].values()) == {"1"}
        assert weights == dollar_neutral_weights(record["short_leg"], record["long_leg"])
        assert BTC in record["no_signal"], "a missing day: BTCUSDT itself has no σ̂ on this decision"

    def test_opposite_leg_betas_leave_the_book_flat(
        self, fixture_bars: dict[str, list[Bar]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params())

        class OppositeBeta:
            def values(self, view: CloseView, symbols: Sequence[str]) -> dict[str, NameBeta]:
                return {s: NameBeta(D("-0.4") if s.startswith("LOW") else D("1.5"), 30, False) for s in symbols}

            def record(self, decision_day_start_ms: int) -> dict[str, object]:
                return TrailingBeta().record(decision_day_start_ms)

        monkeypatch.setattr(strategy, "beta", OppositeBeta())
        assert strategy.on_close(view_at(fixture_bars, 70)) == {}
        record = strategy.decision_record()
        assert record["beta_balanced"] is False and record["short_leg"] == [] and record["long_leg"] == []
        assert record["unheld_legs"] == {"short": ["HIGHBUSDT", "HIGHAUSDT"], "long": ["LOWAUSDT", "LOWBUSDT"]}
        assert "long_share" not in record and strategy.legs == ((), ())

    def test_a_universe_too_thin_for_a_leg_is_flat(self, fixture_bars: dict[str, list[Bar]]) -> None:
        strategy = LowVolBetaBalancedStrategy("default", _params(universe={**UNIVERSE, "top_n": 4}))
        assert strategy.on_close(view_at(fixture_bars, 70)) == {}
        record = strategy.decision_record()
        assert record["leg_size"] == 0 and record["beta"] == {} and record["beta_balanced"] is False

    def test_inverted_flag_flips_every_weight(self, fixture_bars: dict[str, list[Bar]]) -> None:
        plain = LowVolBetaBalancedStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        inverted = LowVolBetaBalancedStrategy("default", _params(invert_direction=True))
        flipped = inverted.on_close(view_at(fixture_bars, 70))
        assert plain and flipped == {s: -w for s, w in plain.items()}
        assert (
            inverted.strategy_id == "lowvol_beta_balanced/default+inverted" and inverted.decision_record()["inverted"]
        )

    def test_future_bars_change_nothing_and_day_d_minus_1_does(self, fixture_bars: dict[str, list[Bar]]) -> None:
        """The decision of day 70 reads closes through day 69: bars after the decision close are unreachable."""
        base = LowVolBetaBalancedStrategy("default", _params())
        weights = base.on_close(view_at(fixture_bars, 70))
        closes = lowvol_closes()
        for symbol in (BTC, "LOWAUSDT", "HIGHBUSDT"):
            changed = dict(fixture_bars)
            future = [c if t < 70 else q2(D(3) * (t + 1)) for t, c in enumerate(closes[symbol])]
            changed[symbol] = bars_with_daily_closes(symbol, 0, future, quote_volume=DESIGN[symbol][3])
            other = LowVolBetaBalancedStrategy("default", _params())
            assert other.on_close(view_at(changed, 70)) == weights, symbol
            assert other.decision_record() == base.decision_record(), symbol
        moved = dict(fixture_bars)
        past = [q2(c * D("1.3")) if t == 69 and c is not None else c for t, c in enumerate(closes[BTC])]
        moved[BTC] = bars_with_daily_closes(BTC, 0, past, quote_volume=DESIGN[BTC][3])
        other = LowVolBetaBalancedStrategy("default", _params())
        assert other.on_close(view_at(moved, 70)) != weights, "day d − 1 is read, through every β"

    def test_determinism_and_the_state_round_trip(self, fixture_bars: dict[str, list[Bar]]) -> None:
        a, b = LowVolBetaBalancedStrategy("default", _params()), LowVolBetaBalancedStrategy("default", _params())
        assert a.on_close(view_at(fixture_bars, 70)) == b.on_close(view_at(fixture_bars, 70))
        assert a.decision_record() == b.decision_record()
        state = a.state_dict()
        assert state["extra"] == {"short": ["HIGHBUSDT", "HIGHAUSDT"], "long": ["LOWAUSDT", "LOWBUSDT"]}
        other = LowVolBetaBalancedStrategy("default", _params())
        other.load_state(state)
        assert other.state_dict() == state
        assert other.on_close(view_at(fixture_bars, 71)) == a.on_close(view_at(fixture_bars, 71))
        assert other.decision_record() == a.decision_record() and other.decisions == 2
        with pytest.raises(PortfolioStrategyError, match="different strategy"):
            NaiveLowVolStrategy("default", _params()).load_state(state)


# --------------------------------------------------------------------------------------
# the twin
# --------------------------------------------------------------------------------------


class TestNaiveLowVol:
    def test_the_median(self) -> None:
        assert median([D(3), D(1), D(2)]) == D(2)
        assert median([D(4), D(1), D(3), D(2)]) == D("2.5")
        assert median([D(5)]) == D(5) and median([]) is None

    @pytest.mark.parametrize("day", [70, 90])
    def test_long_below_the_median_short_above_equal_weights(
        self, fixture_bars: dict[str, list[Bar]], day: int
    ) -> None:
        twin = NaiveLowVolStrategy("default", _params())
        weights = twin.on_close(view_at(fixture_bars, day))
        record = twin.decision_record()
        closes = lowvol_closes()
        sigma = {s: v for s in record["universe"] if (v := plain_volatility(closes[s][day - 31 : day])) is not None}
        middle = statistics.median(sigma.values())
        assert record["long_leg"] == [s for s in record["universe"] if s in sigma and sigma[s] < middle]
        assert record["short_leg"] == [s for s in record["universe"] if s in sigma and sigma[s] > middle]
        # day 70: GAP has no σ̂, 10 names and none at the median; day 90: GAP is back, 11 names, the middle one out
        assert len(sigma) == (10 if day == 70 else 11)
        assert record["at_median"] == ([] if day == 70 else [s for s in sigma if sigma[s] == middle])
        assert math.isclose(float(D(record["median_volatility"])), middle, rel_tol=1e-9)
        assert weights is not None and len(weights) == 10 and len(record["long_leg"]) == len(record["short_leg"]) == 5
        assert all(w == D("0.1") for s, w in weights.items() if s in record["long_leg"])
        assert all(w == D("-0.1") for s, w in weights.items() if s in record["short_leg"])
        assert sum(weights.values()) == ZERO and weights_gross(weights) == D(1)
        assert record["no_signal"] == (["GAPUSDT"] if day <= 86 else [])
        assert twin.strategy_id == "naive_lowvol/default" and twin.hedged_book is True
        assert "funding_per_day" in record and record["volatility_window"]["end_day_ms"] == _day(day - 1)

    def test_an_odd_count_leaves_the_middle_name_out(self, fixture_bars: dict[str, list[Bar]]) -> None:
        twin = NaiveLowVolStrategy("default", _params())
        weights = twin.on_close(view_at(fixture_bars, 70, ended=frozenset({"MIDEUSDT", "THINUSDT"})))
        record = twin.decision_record()
        assert len(record["at_median"]) == 1 and len(record["long_leg"]) == len(record["short_leg"]) == 4
        assert weights is not None and record["at_median"][0] not in weights
        assert set(weights.values()) == {D("0.125"), D("-0.125")}
        assert D(record["volatility"][record["at_median"][0]]) == D(record["median_volatility"])

    def test_names_of_equal_volatility_all_sit_at_the_median(self) -> None:
        closes = lowvol_closes()["MIDAUSDT"]
        bars = {s: bars_with_daily_closes(s, 0, closes, quote_volume=v) for s, v in (("AUSDT", 3), ("BUSDT", 2))}
        twin = NaiveLowVolStrategy("default", _params(universe={**UNIVERSE, "top_n": 2}))
        assert twin.on_close(view_at(bars, 70)) == {}
        assert twin.decision_record()["at_median"] == ["AUSDT", "BUSDT"]

    def test_no_quantile_no_beta_every_signalled_name_but_the_median_one(
        self, fixture_bars: dict[str, list[Bar]]
    ) -> None:
        twin = NaiveLowVolStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        h7a = LowVolBetaBalancedStrategy("default", _params()).on_close(view_at(fixture_bars, 70))
        assert twin is not None and h7a is not None and set(h7a) < set(twin)
        assert all((twin[s] > ZERO) == (h7a[s] > ZERO) for s in h7a), "the same sides on H7a's names"


# --------------------------------------------------------------------------------------
# the committed configuration files
# --------------------------------------------------------------------------------------


class TestConfigs:
    @pytest.mark.parametrize("name", NAMES)
    def test_the_committed_yaml_is_the_outlines_and_copies_the_h3_blocks(self, name: str) -> None:
        cfg = load_strategy(name)
        strategy = build_portfolio_strategy(cfg)
        assert strategy.strategy_id == f"{name}/default" and isinstance(strategy, LOWVOL_STRATEGY_CLASSES[name])
        twin = load_strategy("rank_carry" if name == "lowvol_beta_balanced" else "naive_carry")
        for key in ("interval", "decision_hour_utc", "universe", "sizing"):
            assert cfg.params[key] == twin.params[key], f"{name}: the {key} block is the H3 file's, verbatim"
        assert cfg.params["volatility"] == {"lookback_days": 30, "annualisation_days": 365}
        if name == "lowvol_beta_balanced":
            assert cfg.params["legs"] == {"entry_quantile": 0.2, "exit_quantile": 0.2}
            assert cfg.params["beta"] == {"lookback_days": 30, "min_pairs": 20, "reference_symbol": "BTCUSDT"}
        else:
            assert "legs" not in cfg.params and "beta" not in cfg.params
        text = (ROOT / "config" / "strategies" / f"{name}.yaml").read_text(encoding="utf-8")
        assert "docs/decisions/h6_proposal.md" in text and "docs/decisions/h7_proposal.md" in text
        assert "tuned on data" in text

    def test_the_dollar_neutral_form_is_not_built(self) -> None:
        assert not (ROOT / "config" / "strategies" / "lowvol_dollar_neutral.yaml").exists()
        assert "lowvol_dollar_neutral" not in PORTFOLIO_STRATEGY_CLASSES


# --------------------------------------------------------------------------------------
# through the set harness
# --------------------------------------------------------------------------------------


def lowvol_set(days: int = DAYS, start_day: int = 70) -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    """The fixture's symbols, funding every 8 h at a small positive rate, the window from ``start_day``."""
    bars_by = lowvol_bars(days)
    datas = [market(bars, settlements(bars, 8, D("0.0001")), declared_hours=8) for bars in bars_by.values()]
    ds = MarketDataSet.from_market_data(
        datas,
        start_ms=DAY0_MS + start_day * MS_PER_DAY,
        end_ms=DAY0_MS + days * MS_PER_DAY - 1,
        warmup_bars=start_day * 24,
        listed={s: (bars[0].open_time_ms, None) for s, bars in bars_by.items()},
    )
    return ds, bars_by


def _run(tmp_path: Path, ds: MarketDataSet, name: str, trial_id: str) -> tuple[PortfolioBacktest, PortfolioResult]:
    extra: dict[str, object] = {"universe": UNIVERSE, "volatility": VOLATILITY}
    if name == "lowvol_beta_balanced":
        extra.update({"legs": LEGS, "beta": BETA})
    return run(tmp_path, ds, name, trial_id=trial_id, **extra)


@pytest.fixture(scope="module")
def fixture_set() -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    return lowvol_set()


@pytest.fixture(scope="module")
def runs(
    tmp_path_factory: pytest.TempPathFactory, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
) -> dict[str, tuple[PortfolioBacktest, PortfolioResult]]:
    out: dict[str, tuple[PortfolioBacktest, PortfolioResult]] = {}
    for name in NAMES:
        out[name] = _run(tmp_path_factory.mktemp(name), fixture_set[0], name, name)
        assert out[name][1].status == "completed" and out[name][1].fills
    return out


#: The golden figures of each strategy on ``lowvol_set()``: a change here means the strategy, the allocator or the
#: simulator moved. Regenerate only after the re-derivation test below passes and the cause is known.
GOLDEN: dict[str, dict[str, object]] = {
    "lowvol_beta_balanced": {
        "fills_decisions": (120, 140),
        "final_equity_usd": "9921.961175990156920000000001",
        "first": (11, ("HIGHBUSDT", "HIGHAUSDT"), ("LOWAUSDT", "LOWBUSDT")),
    },
    "naive_lowvol": {
        "fills_decisions": (332, 358),
        "final_equity_usd": "9781.707752332261100000000002",
        "first": (
            11,
            ("MIDBUSDT", "MIDDUSDT", "MIDEUSDT", "HIGHAUSDT", "HIGHBUSDT"),
            ("BTCUSDT", "LOWAUSDT", "LOWBUSDT", "MIDAUSDT", "MIDCUSDT"),
        ),
    },
}


class TestRuns:
    def test_h7a_weights_re_derived_from_the_raw_bars(
        self,
        runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]],
        fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]],
    ) -> None:
        _, res = runs["lowvol_beta_balanced"]
        by_day = {s: daily_closes_of(bs) for s, bs in fixture_set[1].items()}
        closes = {s: [by_day[s].get(DAY0_MS + t * MS_PER_DAY) for t in range(DAYS)] for s in by_day}
        in_window = [a for a in res.allocations if a["in_window"]]
        assert len(in_window) == 40
        for a in in_window:
            d = (day_start_ms(a["decision_time_ms"]) - DAY0_MS) // MS_PER_DAY
            shorts, longs, _, expected = expected_book(closes, a["universe"], d)
            assert a["short_leg"] == shorts and a["long_leg"] == longs, d
            assert set(a["weights"]) == set(expected)
            for s, w in a["weights"].items():
                assert math.isclose(float(w), expected[s], rel_tol=1e-9), (d, s)
            assert a["beta_balanced"] is True and a["hedged_book"] is True
            assert abs(D(a["sum_w_beta"])) < TINY

    def test_decisions_at_the_decision_close_and_fills_at_the_next_open(
        self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]]
    ) -> None:
        for name in NAMES:
            _, res = runs[name]
            decisions = [d for d in res.decisions if d.source == "strategy"]
            assert decisions and all((d.decision_time_ms + 1) % MS_PER_DAY == H for d in decisions)
            assert all(f.fill.fill_time_ms % MS_PER_DAY == H for f in res.fills if f.strategy_id != "forced_close")
            assert res.compute_metrics()["allocation"]["decision_days"] == 40

    @pytest.mark.parametrize("name", NAMES)
    def test_golden_fixture_run(self, runs: dict[str, tuple[PortfolioBacktest, PortfolioResult]], name: str) -> None:
        _, res = runs[name]
        metrics = res.compute_metrics()
        first = next(a for a in res.allocations if a["in_window"])
        actual = {
            "fills_decisions": (metrics["fills"], metrics["decisions"]),
            "final_equity_usd": str(metrics["final_equity_usd"]),
            "first": (len(first["universe"]), tuple(first["short_leg"]), tuple(first["long_leg"])),
        }
        assert actual == GOLDEN[name]

    @pytest.mark.parametrize("name", NAMES)
    def test_two_runs_are_byte_identical(self, tmp_path: Path, name: str) -> None:
        ds, _ = lowvol_set(days=90)
        bt_a, res_a = _run(tmp_path / "a", ds, name, "a")
        bt_b, res_b = _run(tmp_path / "b", ds, name, "b")
        assert res_a.fills and res_a.status == res_b.status == "completed"
        for file in SET_RESULT_FILES:
            assert (bt_a.out_dir / file).read_bytes() == (bt_b.out_dir / file).read_bytes(), file

    def test_a_permuted_future_of_btcusdt_changes_no_decision_before_it(self, tmp_path: Path) -> None:
        """BTCUSDT's bars after the decision close of day 85 are permuted: every β reads them from day 86 on, so
        nothing up to that close may change, and the decision of day 86 reads the changed close of day 85."""
        ds, bars = lowvol_set(days=100)
        _, full = _run(tmp_path / "full", ds, "lowvol_beta_balanced", "full")
        t_shift = DAY0_MS + 85 * MS_PER_DAY + H - 1
        btc = bars[BTC]
        t_index = next(i for i, b in enumerate(btc) if b.close_time_ms == t_shift)
        shuffled = shuffle_after(btc, t_index, seed=21)
        assert shuffled[-1].close != btc[-1].close
        other_ds = MarketDataSet.from_market_data(
            [market(shuffled, md.funding, declared_hours=8) if s == BTC else md for s, md in ds.data.items()],
            start_ms=ds.start_ms,
            end_ms=ds.end_ms,
            warmup_bars=ds.warmup_bars,
            listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
        )
        _, other = _run(tmp_path / "other", other_ds, "lowvol_beta_balanced", "other")

        def prefix(r: PortfolioResult) -> tuple[object, ...]:
            return (
                [p for p in r.equity if p.close_time_ms <= t_shift],
                [row for row in r.per_bar if row.close_time_ms <= t_shift],
                [f for f in r.fills if f.fill.fill_time_ms <= t_shift],
                [d for d in r.decisions if d.decision_time_ms <= t_shift],
                [a for a in r.allocations if a["decision_time_ms"] <= t_shift],
            )

        assert prefix(full) == prefix(other) and full.fills
        later_full = next(a for a in full.allocations if a["decision_time_ms"] > t_shift)
        later_other = next(a for a in other.allocations if a["decision_time_ms"] > t_shift)
        assert later_full["beta"] != later_other["beta"], "day 85's close of BTCUSDT enters every β of day 86"


# --------------------------------------------------------------------------------------
# the E-71 tools that read the catalog
# --------------------------------------------------------------------------------------


class TestE71ToolsStillRefuseThem:
    """Before E-76 the two strategies had no configuration file and were not in the catalog: the E-71 launcher refused
    an entry naming one ("is not in the strategy catalog") and the overlay runner exited 2. Both still do, so a
    strategy added after E-71 is never run under E-71's ids, an overlay included (``ADDED_AFTER_E71``)."""

    def test_the_set_added_after_e71_is_h7s(self) -> None:
        assert launcher.ADDED_AFTER_E71 == frozenset(NAMES)
        assert set(launcher.e71_strategy_ids()) == set(strategy_ids()) - {f"{n}/default" for n in NAMES}

    @pytest.mark.parametrize("strategy", NAMES)
    @pytest.mark.parametrize("family_id", ["H1", "H3-dev", "H4-dev", "E71"])
    def test_the_launcher_refuses_them_under_every_id(self, strategy: str, family_id: str) -> None:
        entry = _entry(strategy=strategy, hypothesis_id=family_id, symbols_file="config/universe_screen.json")
        with pytest.raises(LauncherError, match=f"{strategy}/default is not in the strategy catalog"):
            launcher.check_entry(entry, POLICY)

    @pytest.mark.parametrize("strategy", NAMES)
    def test_the_launcher_refuses_them_inside_a_book_overlay(self, strategy: str) -> None:
        book = _overlay("book_brake", {"theta": "0.075"}, strategy=strategy, symbols_file="config/universe_screen.json")
        with pytest.raises(LauncherError, match="is not in the strategy catalog"):
            launcher.check_entry(book, POLICY)
        launcher.check_entry(dataclasses.replace(book, strategy="market_ew"), POLICY)  # the same entry on an E-71 book

    @pytest.mark.parametrize("strategy", NAMES)
    def test_the_overlay_runner_exits_2_before_reading_anything(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], strategy: str
    ) -> None:
        argv = [
            "--strategy",
            strategy,
            "--overlay",
            "book_brake",
            "--overlay-param",
            "theta=0.075",
            "--symbols-file",
            str(tmp_path / "missing.txt"),
            "--start",
            "2021-01-01",
            "--end",
            "2021-02-01",
            "--risk-config",
            str(tmp_path / "missing.yaml"),
            "--execution-config",
            str(tmp_path / "missing.yaml"),
            "--hypothesis-id",
            "E71",
            "--trial-id",
            "refused",
            "--data-dir",
            str(tmp_path / "data"),
            "--registry",
            str(tmp_path / "trials.db"),
            "--artifacts-dir",
            str(tmp_path / "artifacts"),
            "--quiet",
        ]
        assert overlay_runner.main(argv) == 2
        assert (
            f"{strategy} was added to the catalog after E-71 (E-76) and is not run under E71" in capsys.readouterr().err
        )
        assert not (tmp_path / "trials.db").exists() and not (tmp_path / "artifacts").exists()
