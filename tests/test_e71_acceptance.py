"""E-71: the acceptance rule of ``docs/E71_PROTOCOL.md`` section 11.2 (``cts/research/e71_acceptance.py``).

Each line is exercised on series built to pass it and on series built to fail it, so that the rule is known to
discriminate before any result is read: an overlay that only holds less fails the risk line and the timing line; one
whose scale path follows the base's good and bad stretches passes them; one coin that carries the pooled result fails
the concentration line. The pair of two harness runs is checked against the overlay's own rule. Synthetic series.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.backtest.dataset import MarketDataSet
from cts.core.time import MS_PER_DAY, parse_utc
from cts.execution.sim import SimConfig
from cts.research import e71_acceptance as acc
from cts.research.e71_acceptance import CoinPair
from cts.strategies.overlays import LossLimit, VolScaled
from tests.harness_helpers import ScriptedStrategy
from tests.portfolio_helpers import market_of
from tests.synthetic import START_MS, make_bar, random_walk_bars
from tests.test_portfolio_harness import run_set

HOUR = 3_600_000
WINDOW_START = parse_utc("2020-09-01")
N = 6_000  # 250 days from the start of the per-coin window: more than the 4,380 bars a coin needs
COINS = tuple(f"C{i}USDT" for i in range(9))


def _times(n: int = N, start: int = WINDOW_START) -> np.ndarray:
    return np.array([start + (i + 1) * HOUR - 1 for i in range(n)], dtype=np.int64)


def _regimes(seed: int, n: int = N) -> np.ndarray:
    """1 in a good stretch and 0 in a bad one; stretches of 100 to 400 bars of irregular length."""
    rng = np.random.default_rng(seed)
    out = np.zeros(n)
    i, good = 0, True
    while i < n:
        length = int(rng.integers(100, 400))
        out[i : i + length] = 1.0 if good else 0.0
        i, good = i + length, not good
    return out


def _base(seed: int, good: np.ndarray) -> np.ndarray:
    """A base that earns in its good stretches and loses, with twice the volatility, in its bad ones."""
    rng = np.random.default_rng(1000 + seed)
    drift = np.where(good == 1.0, 0.0006, -0.0006)
    return drift + rng.normal(0.0, 0.004, good.shape[0]) * np.where(good == 1.0, 1.0, 2.0)


def _pair(symbol: str, base: np.ndarray, scale: np.ndarray, *, traded: float = 1.0, n: int | None = None) -> CoinPair:
    m = base.shape[0] if n is None else n
    return CoinPair(
        symbol=symbol,
        close_times=_times(m),
        base=base[:m],
        overlay=(scale * base)[:m],
        scale=scale[:m],
        base_exposure=1.0,
        overlay_exposure=float(np.mean(np.abs(scale[:m]))),
        base_traded_usd=100_000.0,
        overlay_traded_usd=100_000.0 * traded,
    )


def _timed() -> list[CoinPair]:
    """Nine coins whose overlay is out of the base's bad stretches: the scale path carries real timing."""
    pairs = []
    for i, symbol in enumerate(COINS):
        good = _regimes(i)
        pairs.append(_pair(symbol, _base(i, good), good))
    return pairs


def _halved() -> list[CoinPair]:
    """Nine coins whose overlay holds half of the base at every close: less risk, no information."""
    return [_pair(s, _base(i, _regimes(i)), np.full(N, 0.5)) for i, s in enumerate(COINS)]


# --------------------------------------------------------------------------------------
# pairs and pooling
# --------------------------------------------------------------------------------------


def test_a_coin_is_evaluable_with_half_a_year_of_bars_and_a_base_that_trades() -> None:
    good = _regimes(0)
    assert _pair("A", _base(0, good), good).evaluable
    assert not _pair("A", _base(0, good), good, n=4_379).evaluable, "one bar short of 4,380"
    idle = np.zeros(N)
    idle[:500] = 0.001  # the base is in a position on 8.3 % of the bars
    assert not _pair("A", idle, np.ones(N)).evaluable
    with pytest.raises(acc.AcceptanceError, match="differ in length"):
        CoinPair("A", _times(3), np.zeros(3), np.zeros(2), np.zeros(3), 1.0, 1.0, 1.0, 1.0)


def test_pooling_is_on_the_union_of_closes_with_zero_where_a_coin_has_no_bar() -> None:
    a = CoinPair(
        "A",
        _times(4),
        np.array([0.01, 0.02, 0.03, 0.04]),
        np.array([0.0, 0.02, 0.03, 0.0]),
        np.array([0.0, 1, 1, 0]),
        1,
        0.5,
        1,
        1,
    )
    times_b = _times(4)[[0, 1, 3]]
    b = CoinPair(
        "B", times_b, np.array([0.02, 0.0, -0.02]), np.array([0.01, 0.0, -0.01]), np.full(3, 0.5), 1, 0.5, 1, 1
    )
    pooled = acc.pool([a, b])
    assert pooled.symbols == ("A", "B") and pooled.close_times.tolist() == _times(4).tolist()
    assert pooled.base_series.tolist() == pytest.approx([0.015, 0.01, 0.015, 0.01])
    assert pooled.overlay_series.tolist() == pytest.approx([0.005, 0.01, 0.015, -0.005])
    assert pooled.scale.tolist() == [[0.0, 1.0, 1.0, 0.0], [0.5, 0.5, 0.0, 0.5]]
    assert pooled.without("A").symbols == ("B",) and pooled.without("A").base_series.tolist() == [0.02, 0.0, 0.0, -0.02]
    with pytest.raises(acc.AcceptanceError, match="no pair"):
        acc.pool([])


# --------------------------------------------------------------------------------------
# the lines, on an overlay with timing and on one that only holds less
# --------------------------------------------------------------------------------------


def test_breadth_counts_the_coins_on_which_the_overlay_has_the_higher_sharpe() -> None:
    timed = acc.line_1_breadth(_timed())
    assert timed["passed"] and len(timed["better"]) == 9  # type: ignore[arg-type]
    halved = acc.line_1_breadth(_halved())
    assert not halved["passed"] and halved["better"] == [], (
        "half of a series has the same Sharpe ratio, not a higher one"
    )
    mixed = _timed()[:6] + _halved()[6:]
    assert not acc.line_1_breadth(mixed)["passed"], "six of nine is not seven"
    seven = _timed()[:7] + _halved()[7:]
    assert acc.line_1_breadth(seven)["passed"]


def test_risk_at_matched_exposure_is_not_passed_by_holding_less() -> None:
    halved = _halved()
    risk = acc.line_4_risk(halved, acc.pool(halved))
    assert risk["k"] == pytest.approx(0.5)
    assert risk["overlay_drawdown"] == pytest.approx(risk["matched_drawdown"])  # type: ignore[arg-type]
    assert not risk["passed"], "half the size has exactly half the drawdown and half the worst month: neither is beaten"
    timed = _timed()
    better = acc.line_4_risk(timed, acc.pool(timed))
    assert 0.3 < float(better["k"]) < 0.7 and better["passed"]  # type: ignore[arg-type]
    assert float(better["overlay_drawdown"]) < float(better["matched_drawdown"])  # type: ignore[arg-type]


def test_timing_is_the_scale_path_against_its_own_circular_shifts() -> None:
    timed = acc.line_5_timing(acc.pool(_timed()))
    assert timed["shifts"] == N - 2 * 720 + 1 and timed["passed"]
    assert float(timed["share_at_least"]) <= 0.05 and float(timed["realised"]) > 0  # type: ignore[arg-type]
    tie = timed["tie"]
    assert isinstance(tie, dict) and tie["correlation_with_the_run"] == pytest.approx(1.0)
    assert tie["sum_scale_times_base"] == pytest.approx(tie["sum_of_the_run"])
    halved = acc.line_5_timing(acc.pool(_halved()))
    assert halved["share_at_least"] == 1.0 and not halved["passed"], "a constant scale is the same at every shift"
    short = acc.line_5_timing(acc.pool([_pair("A", _base(0, _regimes(0)), _regimes(0), n=1_000)]))
    assert short["shifts"] == 0 and not short["passed"], "no shift of 720 hours fits in 1,000 bars"


def test_years_are_the_three_blocks_of_the_window() -> None:
    n = 883 * 24  # 2020-09-01 to 2023-01-31
    times = _times(n)
    rng = np.random.default_rng(5)
    base = rng.normal(0.0002, 0.004, n)
    lift = np.zeros(n)
    first, second = (
        (times < parse_utc("2021-09-01")),
        (times >= parse_utc("2021-09-01")) & (times < parse_utc("2022-09-01")),
    )
    lift[first] = 0.0004
    lift[second] = -0.0004
    lift[~first & ~second] = 0.0004
    pair = CoinPair("A", times, base, base + lift, np.ones(n), 1.0, 1.0, 1.0, 1.0)
    years = acc.line_2_years(acc.pool([pair]))
    blocks = years["blocks"]
    assert isinstance(blocks, dict) and list(blocks) == ["2020-09-01", "2021-09-01", "2022-09-01"]
    assert blocks["2020-09-01"] > 0 and blocks["2021-09-01"] < 0 and blocks["2022-09-01"] > 0
    assert years["positive"] == 2 and years["passed"]
    worse = CoinPair("A", times, base, base - np.abs(lift), np.ones(n), 1.0, 1.0, 1.0, 1.0)
    assert acc.line_2_years(acc.pool([worse]))["positive"] == 0
    early = acc.line_2_years(acc.pool(_timed()))  # 250 days: the second and third blocks hold no bar
    assert early["blocks"]["2021-09-01"] is None and early["positive"] == 1 and not early["passed"]  # type: ignore[index]


def test_size_needs_the_interval_above_zero_at_1x_and_the_point_above_zero_at_2x() -> None:
    timed = acc.pool(_timed())
    both = acc.line_3_size(timed, timed, reps=200)
    assert both["passed"] and float(both["lower_1x"]) > 0 and both["difference_2x"] == both["difference_1x"]  # type: ignore[arg-type]
    assert not acc.line_3_size(timed, None, reps=200)["passed"], "without the 2x runs the line is not passed"
    assert not acc.line_3_size(timed, acc.pool(_halved()), reps=200)["passed"], "a zero difference at 2x is not above 0"
    assert not acc.line_3_size(acc.pool(_halved()), timed, reps=200)["passed"]


def test_neighbours_must_share_the_sign_of_the_primary() -> None:
    timed, halved = acc.pool(_timed()), acc.pool(_halved())
    worse = acc.pool([_pair(s, _base(i, _regimes(i)), 1.0 - _regimes(i)) for i, s in enumerate(COINS)])
    assert acc.line_6_neighbours(timed, {"0.40": timed, "0.80": timed})["passed"]
    assert not acc.line_6_neighbours(timed, {"0.40": timed, "0.80": worse})["passed"]
    assert not acc.line_6_neighbours(timed, {"0.40": timed, "0.80": halved})["passed"], "a zero difference has no sign"
    assert not acc.line_6_neighbours(timed, {"0.40": timed})["passed"], "one neighbour is not two"
    assert acc.line_6_neighbours(timed, None) == {"passed": True, "status": "not applicable"}


def test_one_coin_must_not_carry_the_pooled_result() -> None:
    good = _regimes(0)
    star = _pair(COINS[0], _base(0, good) * 6.0, good)  # one coin six times as large, with real timing
    rest = _halved()[1:]
    pairs = [star, *rest]
    pooled = acc.pool(pairs)
    assert acc.sharpe_difference(pooled.overlay_series, pooled.base_series) > 0
    concentration = acc.line_7_concentration(pooled)
    without = concentration["without_coin"]
    assert isinstance(without, dict) and without[COINS[0]] == pytest.approx(0.0, abs=1e-9)
    assert not concentration["passed"], "without that coin nothing is left of the difference"
    spread = acc.line_7_concentration(acc.pool(_timed()))
    assert spread["passed"] and float(spread["without_month_min"]) > 0  # type: ignore[arg-type]


def test_turnover_and_deflation() -> None:
    assert acc.line_8_turnover([_pair("A", _base(0, _regimes(0)), _regimes(0), traded=1.5)])["passed"]
    over = acc.line_8_turnover([_pair("A", _base(0, _regimes(0)), _regimes(0), traded=1.51)])
    assert not over["passed"] and over["ratio"] == pytest.approx(1.51)
    pooled = acc.pool(_timed())
    variance = acc.variance_of_variant_sharpes([0.1, -0.2, 0.4, 0.0, 0.3])
    assert variance == pytest.approx(float(np.var([0.1, -0.2, 0.4, 0.0, 0.3], ddof=1)) / 8760)
    deflation = acc.line_9_deflation(pooled, n_variants=46, var_sharpes_period=variance)
    assert deflation["p_value_n_46"] <= deflation["p_value_n_134"] <= deflation["p_value_n_321"]  # type: ignore[operator]
    assert deflation["passed"] and float(deflation["sharpe_of_the_difference"]) > 0  # type: ignore[arg-type]
    none = acc.line_9_deflation(acc.pool(_halved()), n_variants=46, var_sharpes_period=variance)
    assert not none["passed"], "half of a base is not an edge over it"
    with pytest.raises(acc.AcceptanceError, match="at least two"):
        acc.variance_of_variant_sharpes([0.3])


# --------------------------------------------------------------------------------------
# the whole rule
# --------------------------------------------------------------------------------------


def _var() -> float:
    return acc.variance_of_variant_sharpes([0.1, -0.2, 0.4, 0.0, 0.3])


def test_an_overlay_that_only_holds_less_fails_the_rule() -> None:
    halved = _halved()
    out = acc.evaluate_overlay(
        halved, halved, {"a": halved, "b": halved}, n_variants=46, var_sharpes_period=_var(), reps=200
    )
    assert out["verdict"] == "fail"
    assert {"1_breadth", "3_size", "4_risk", "5_timing", "6_neighbours", "7_concentration", "9_deflation"} <= set(
        out["failed_lines"]  # type: ignore[call-overload]
    )
    assert out["pooled_sharpe_difference"] == pytest.approx(0.0, abs=1e-9)


def test_an_overlay_with_real_timing_fails_only_the_line_its_fixture_cannot_meet() -> None:
    """250 days of bars hold one of the three year blocks, so line 2 cannot pass; every other line does."""
    timed = _timed()
    out = acc.evaluate_overlay(
        timed, timed, {"a": timed, "b": timed}, n_variants=46, var_sharpes_period=_var(), reps=200
    )
    assert out["verdict"] == "fail" and out["failed_lines"] == ["2_years"]
    assert float(out["pooled_sharpe_overlay"]) > float(out["pooled_sharpe_base"])  # type: ignore[arg-type]
    gate = acc.evaluate_overlay(timed, timed, None, n_variants=46, var_sharpes_period=_var(), reps=200)
    assert gate["lines"]["6_neighbours"]["status"] == "not applicable"  # type: ignore[index]


def test_fewer_than_seven_evaluable_coins_is_not_evaluable() -> None:
    pairs = _timed()[:6] + [_pair(s, _base(i, _regimes(i)), _regimes(i), n=2_000) for i, s in enumerate(COINS[6:], 6)]
    out = acc.evaluate_overlay(pairs, pairs, None, n_variants=46, var_sharpes_period=_var())
    assert out == {"verdict": "not evaluable", "evaluable": list(COINS[:6]), "lines": {}}


# --------------------------------------------------------------------------------------
# a pair from two harness runs
# --------------------------------------------------------------------------------------


def _one_coin(tmp_path: Path, name: str, strategy: object, bars: list, start_index: int = 0) -> RunArtifacts:  # type: ignore[type-arg]
    ds = MarketDataSet.from_market_data(
        [market_of(bars)],
        start_ms=bars[start_index].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=start_index,
        listed={"BTCUSDT": (bars[0].open_time_ms, None)},
    )
    scale = SimConfig(initial_equity_usd=Decimal(100_000))
    bt, _ = run_set(
        tmp_path / name, ds, strategies={"BTCUSDT": strategy}, strategy="flat", sim_config=scale, trial_id=name
    )
    return RunArtifacts.load(bt.out_dir)


def test_the_scale_path_of_a_sized_entry_is_its_strength(tmp_path: Path) -> None:
    bars = random_walk_bars(820, seed=4, vol=0.01, start_ms=START_MS - 40 * MS_PER_DAY, volume=Decimal("50000"))
    script = {780: "long"}
    base = _one_coin(tmp_path, "base", ScriptedStrategy("BTCUSDT", script), bars, 760)  # type: ignore[arg-type]
    sized = _one_coin(tmp_path, "sized", VolScaled(ScriptedStrategy("BTCUSDT", script), 0.60), bars, 760)  # type: ignore[arg-type]
    pair = acc.pair_from_runs("BTCUSDT", base, sized, 1_000.0)
    held = pair.scale[pair.scale != 0.0]
    assert pair.bars == 60 and held.shape[0] == 39, "flat for the entry's decision bar, then held to the end"
    assert float(held.min()) == pytest.approx(float(held.max()), rel=1e-6) and 0.5 < float(held[0]) < 0.8
    assert pair.overlay_exposure / pair.base_exposure == pytest.approx(float(held[0]), rel=1e-6)
    assert pair.overlay_traded_usd / pair.base_traded_usd == pytest.approx(float(held[0]), rel=1e-6)
    # the scale path times the base's returns is the overlay's result, up to the cost of the smaller entry
    assert float(np.sum(pair.scale * pair.base)) == pytest.approx(float(np.sum(pair.overlay)), abs=1e-3)
    with pytest.raises(acc.AcceptanceError, match="differ in their closes"):
        acc.pair_from_runs(
            "BTCUSDT", base, _one_coin(tmp_path, "other", ScriptedStrategy("BTCUSDT", script), bars, 770), 1_000.0
        )  # type: ignore[arg-type]


def test_the_scale_path_of_a_stopped_position_is_zero_after_the_stop(tmp_path: Path) -> None:
    closes = [100.0] * 5 + [97.0, 94.0, 91.0, 89.5, 88.0, 87.0] + [87.0] * 9
    bars = [make_bar(i, c, c * 1.002, c * 0.998, c, volume=Decimal("50000")) for i, c in enumerate(closes)]
    base = _one_coin(tmp_path, "base", ScriptedStrategy("BTCUSDT", {0: "long"}), bars)  # type: ignore[arg-type]
    stopped = _one_coin(tmp_path, "stopped", LossLimit(ScriptedStrategy("BTCUSDT", {0: "long"}), Decimal("0.10")), bars)  # type: ignore[arg-type]
    pair = acc.pair_from_runs("BTCUSDT", base, stopped, 1_000.0)
    assert pair.scale.tolist() == [0.0] + [1.0] * 8 + [0.0] * 11, "in from bar 1, out at the open of bar 9"
    assert float(np.sum(pair.overlay)) > float(np.sum(pair.base)), "the stop saved the fall from 88 to 87"
