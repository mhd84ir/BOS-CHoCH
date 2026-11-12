"""E-71: the random-entry control of ``cts/research/e71_shift_null.py`` (``docs/E71_PROTOCOL.md`` section 12).

The control computes a run's result with its position path laid over rotated returns, without the engine. So the
first thing tested is that the calculation **is** the engine's: bar by bar at zero shift, and bar by bar against an
engine run on bars rotated the same way (the same scripted positions, the bars built from the rotated returns, the
settlements moved with them). Then the control itself on built series: a path that knows its series is found in the
tail of its own shifts and a path that knows nothing is not; the costs and the funding of a path do not depend on
the shift; coins with different closes are aligned before they are pooled.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.backtest.dataset import MarketDataSet
from cts.core.time import MS_PER_HOUR
from cts.core.types import Bar, Direction
from cts.execution.sim import SimConfig
from cts.research import e71_shift_null as null
from cts.research.e71_shift_null import CoinSeries
from cts.strategies.overlays import VolScaled
from tests.harness_helpers import ScriptedStrategy
from tests.portfolio_helpers import market_of
from tests.synthetic import START_MS
from tests.test_portfolio_harness import run_set

SYMBOL = "BTCUSDT"
UNIT = 1_000.0
FEE, SLIP = 0.0004, 0.0002
# the first entry comes after the first settlement of any rotation: the engine refuses an entry before it knows a rate
SCRIPT: dict[int, Direction] = {20: "long", 55: "short", 90: "flat", 130: "short", 170: "long", 215: "flat"}
ALWAYS: dict[int, Direction] = {0: "long"}


def _walk(n: int, seed: int, vol: float = 0.006, start: float = 100.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.asarray(start * np.exp(np.cumsum(vol * rng.standard_normal(n))), dtype=np.float64)


def _bars(closes: np.ndarray, first_open: float, start_ms: int = START_MS) -> list[Bar]:
    """Hourly bars that open at the previous close, with a range no fill can leave, and no rounding of the prices."""
    bars: list[Bar] = []
    previous = first_open
    for i, close in enumerate(closes.tolist()):
        o, c = Decimal(repr(previous)), Decimal(repr(close))
        bars.append(
            Bar(
                open_time_ms=start_ms + i * MS_PER_HOUR,
                close_time_ms=start_ms + (i + 1) * MS_PER_HOUR - 1,
                symbol=SYMBOL,
                open=o,
                high=max(o, c) * Decimal("1.01"),
                low=min(o, c) * Decimal("0.99"),
                close=c,
                volume=Decimal(50_000),
                quote_volume=Decimal(50_000) * c,
                num_trades=100,
            )
        )
        previous = close
    return bars


def _settlements(bars: list[Bar], rates: np.ndarray) -> list[tuple[int, Decimal]]:
    """One settlement 5 ms after the open of every bar with a rate, like the data."""
    return [(b.open_time_ms + 5, Decimal(repr(float(r)))) for b, r in zip(bars, rates, strict=True) if r != 0.0]


def _rates(n: int) -> np.ndarray:
    """A rate at every eighth bar, of both signs and several sizes."""
    rates = np.zeros(n, dtype=np.float64)
    for k, i in enumerate(range(0, n, 8)):
        rates[i] = (1 + k % 5) * 1e-4 * (-1.0 if k % 3 == 0 else 1.0)
    return rates


def _engine(
    tmp_path: Path, name: str, strategy: object, bars: list[Bar], rates: np.ndarray, start_index: int = 0
) -> RunArtifacts:
    ds = MarketDataSet.from_market_data(
        [market_of(bars, funding=_settlements(bars, rates))],
        start_ms=bars[start_index].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=start_index,
        listed={SYMBOL: (bars[0].open_time_ms, None)},
    )
    scale = SimConfig(initial_equity_usd=Decimal(100_000))  # the signal-level scale: no limit of the engine acts
    bt, result = run_set(
        tmp_path / name, ds, strategies={SYMBOL: strategy}, strategy="flat", sim_config=scale, trial_id=name
    )
    assert result.status == "completed"
    return RunArtifacts.load(bt.out_dir)


def _series(tmp_path: Path, tag: str, script: dict[int, Direction], bars: list[Bar], rates: np.ndarray) -> CoinSeries:
    run = _engine(tmp_path, f"{tag}-run", ScriptedStrategy(SYMBOL, script), bars, rates)
    market = _engine(tmp_path, f"{tag}-market", ScriptedStrategy(SYMBOL, ALWAYS), bars, rates)
    return null.coin_series(SYMBOL, run, market, UNIT)


# --------------------------------------------------------------------------------------
# the calculation is the engine's
# --------------------------------------------------------------------------------------


def test_at_zero_shift_the_calculation_is_the_engines_series_bar_by_bar(tmp_path: Path) -> None:
    closes = _walk(240, seed=3)
    bars, rates = _bars(closes, 100.0), _rates(240)
    series = _series(tmp_path, "zero", SCRIPT, bars, rates)
    held = series.exposure
    assert held[21] == pytest.approx(1.0, abs=1e-8) and held[20] == 0.0, "decided at the close of bar 20, in from 21"
    assert held[56] == pytest.approx(-1.0, abs=1e-8) and held[91] == 0.0 and held[216] == 0.0
    assert series.funding_rate[8] == rates[8] and series.funding_rate[9] == 0.0
    assert series.funding_rate[0] == 0.0, "the market run holds nothing at the first settlement: its rate is unknown"
    computed = null.shifted_returns(series, 0)
    assert float(np.max(np.abs(computed - series.engine_returns))) < 1e-9
    assert float(np.sum(np.abs(series.engine_returns))) > 0.5, "the run traded and moved"
    tie = null.tie(series)
    assert tie["tied"] is True and tie["difference"] == pytest.approx(0.0, abs=1e-8)


def test_at_zero_shift_a_sized_entry_ties_too(tmp_path: Path) -> None:
    closes = _walk(840, seed=5, vol=0.01)
    bars, rates = _bars(closes, 100.0, start_ms=START_MS - 760 * MS_PER_HOUR), _rates(840)
    script: dict[int, Direction] = {775: "long", 800: "flat", 810: "short"}
    sized = _engine(tmp_path, "sized", VolScaled(ScriptedStrategy(SYMBOL, script), 0.60), bars, rates, 760)
    market = _engine(tmp_path, "market", ScriptedStrategy(SYMBOL, ALWAYS), bars, rates, 760)
    series = null.coin_series(SYMBOL, sized, market, UNIT)
    sizes = sorted({round(abs(float(e)), 6) for e in series.exposure if e != 0.0})
    assert len(sizes) == 2 and all(0.2 < z < 1.0 for z in sizes), "two entries, each sized below the unit"
    assert float(np.max(np.abs(null.shifted_returns(series, 0) - series.engine_returns))) < 1e-9


@pytest.mark.parametrize("shift", [37, 100, 201])
def test_a_shifted_result_is_the_engines_on_bars_rotated_the_same_way(tmp_path: Path, shift: int) -> None:
    n = 240
    closes = _walk(n, seed=3)
    bars, rates = _bars(closes, 100.0), _rates(n)
    series = _series(tmp_path, "base", SCRIPT, bars, rates)
    # the rotated market: bar t has the return and the settlement of bar t + shift
    returns = np.zeros(n, dtype=np.float64)
    returns[1:] = closes[1:] / closes[:-1] - 1.0
    rotated_closes = 100.0 * np.cumprod(1.0 + np.roll(returns, -shift))
    rotated_rates = np.roll(series.funding_rate, -shift)
    rotated = _engine(
        tmp_path, "rotated", ScriptedStrategy(SYMBOL, SCRIPT), _bars(rotated_closes, 100.0), rotated_rates
    )
    engine = np.diff(np.concatenate(([rotated.initial_equity_usd], rotated.equity))) / UNIT
    computed = null.shifted_returns(series, shift)
    assert float(np.max(np.abs(computed - engine))) < 1e-9, "the same positions over the rotated returns"
    assert abs(float(computed.sum()) - float(null.shifted_returns(series, 0).sum())) > 1e-3, "and not the unshifted"
    assert np.array_equal(null.shifted_returns(series, shift + n), computed), "a shift is modulo the length"


# --------------------------------------------------------------------------------------
# the arithmetic on built series
# --------------------------------------------------------------------------------------


def _coin(
    closes: np.ndarray,
    exposure: np.ndarray,
    *,
    rates: np.ndarray | None = None,
    symbol: str = SYMBOL,
    times: np.ndarray | None = None,
    engine: np.ndarray | None = None,
) -> CoinSeries:
    n = closes.shape[0]
    series = CoinSeries(
        symbol=symbol,
        close_times=times if times is not None else START_MS + (np.arange(n, dtype=np.int64) + 1) * MS_PER_HOUR - 1,
        closes=closes,
        exposure=exposure,
        funding_rate=rates if rates is not None else np.zeros(n, dtype=np.float64),
        fee_rate=FEE,
        slippage_rate=SLIP,
        engine_returns=engine if engine is not None else np.zeros(n, dtype=np.float64),
    )
    if engine is not None:
        return series
    own = null.shifted_returns(series, 0)  # a built series is its own engine: the tie holds by construction
    return _coin(closes, exposure, rates=rates, symbol=symbol, times=times, engine=own)


def test_on_a_flat_price_a_path_costs_the_same_at_every_shift() -> None:
    n = 400
    exposure = np.zeros(n, dtype=np.float64)
    exposure[10:60] = 1.0  # a long round trip
    exposure[100:180] = -0.5  # a short one at half the unit
    exposure[300:] = 1.0  # a long still open at the end: no exit
    rate = 1e-4
    series = _coin(np.full(n, 50.0), exposure, rates=np.full(n, rate))
    long_entry, short_entry = SLIP / (1 + SLIP) + FEE, SLIP / (1 - SLIP) + FEE
    long_exit = (SLIP + FEE * (1 - SLIP)) / (1 + SLIP)
    short_exit = (SLIP + FEE * (1 + SLIP)) / (1 - SLIP)
    costs = (long_entry + long_exit) + 0.5 * (short_entry + short_exit) + long_entry
    # a bar pays the settlement at its open when the bar before held: 50, 80 and 99 such bars
    funding = rate * (50 / (1 + SLIP) - 0.5 * 80 / (1 - SLIP) + 99 / (1 + SLIP))
    for shift in (0, 1, 123, 399):
        result = null.shifted_returns(series, shift)
        assert float(result.sum()) == pytest.approx(-costs - funding, abs=1e-12)
    first = null.shifted_returns(series, 0)
    assert first[10] == pytest.approx(-long_entry) and first[60] == pytest.approx(-long_exit - rate / (1 + SLIP))
    assert first[11] == pytest.approx(-rate / (1 + SLIP)), "a long pays a positive rate"
    assert first[101] == pytest.approx(0.5 * rate / (1 - SLIP)), "a short receives it"


def test_a_reversal_is_an_exit_and_an_entry_at_the_same_open() -> None:
    n = 50
    exposure = np.zeros(n, dtype=np.float64)
    exposure[5:20] = 1.0
    exposure[20:35] = -1.0
    series = _coin(np.full(n, 10.0), exposure)
    result = null.shifted_returns(series, 0)
    long_exit = (SLIP + FEE * (1 - SLIP)) / (1 + SLIP)
    short_entry = SLIP / (1 - SLIP) + FEE
    assert result[20] == pytest.approx(-long_exit - short_entry)
    assert np.count_nonzero(result) == 3, "an entry, the reversal and an exit on a flat price"


def _regimes(n: int, seed: int) -> np.ndarray:
    """Blocks of 40 to 160 bars, up or down."""
    rng = np.random.default_rng(seed)
    out = np.zeros(n, dtype=np.float64)
    at, sign = 0, 1.0
    while at < n:
        length = int(rng.integers(40, 160))
        out[at : at + length] = sign
        at, sign = at + length, -sign
    return out


def _market(n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Closes that drift with their regime, and the regime."""
    regime = _regimes(n, seed)
    rng = np.random.default_rng(seed + 1000)
    returns = 0.0015 * regime + 0.006 * rng.standard_normal(n)
    return np.asarray(100.0 * np.exp(np.cumsum(returns)), dtype=np.float64), regime


def test_a_path_that_knows_its_series_is_in_the_tail_of_its_own_shifts() -> None:
    n = 4_000
    closes, regime = _market(n, seed=1)
    knowing = regime.copy()
    knowing[0] = 0.0
    result = null.shift_null([_coin(closes, knowing)], min_shift=200, step=7)
    assert result["tied"] is True and result["shifts"] == len(range(200, n - 200 + 1, 7))
    assert float(str(result["realised_sharpe"])) > 3.0 and result["share_at_least"] == 0.0
    assert float(str(result["null_quantiles"]["0.95"])) < float(str(result["realised_sharpe"]))  # type: ignore[index]
    # the same positions on a series they know nothing of: the realised result is one of the shifts
    other, _ = _market(n, seed=2)
    blind = null.shift_null([_coin(other, knowing)], min_shift=200, step=7)
    assert 0.05 < float(str(blind["share_at_least"])) < 0.95
    assert blind["trades"] == result["trades"] and blind["exposure_mean_abs"] == result["exposure_mean_abs"]


def test_the_coins_of_a_pool_are_rotated_together() -> None:
    n = 3_000
    closes, regime = _market(n, seed=4)
    path = regime.copy()
    path[0] = 0.0
    # two coins with the same series: pooled, the path that knows it stays in the tail
    pair = [_coin(closes, path, symbol="AUSDT"), _coin(closes, path, symbol="BUSDT")]
    pooled = null.shift_null(pair, min_shift=200, step=11)
    alone = null.shift_null(pair[:1], min_shift=200, step=11)
    assert pooled["realised_sharpe"] == pytest.approx(alone["realised_sharpe"])
    assert pooled["share_at_least"] == alone["share_at_least"] == 0.0
    assert pooled["coins"] == ["AUSDT", "BUSDT"] and pooled["trades"] == 2 * int(str(alone["trades"]))
    with pytest.raises(null.ShiftNullError, match="differ in their closes"):
        null.shift_null([pair[0], _coin(closes[:-1], path[:-1], symbol="BUSDT")])


def test_a_window_too_short_for_a_shift_has_no_share() -> None:
    closes, regime = _market(1_000, seed=6)
    result = null.shift_null([_coin(closes, regime)])
    assert result["shifts"] == 0 and result["share_at_least"] is None and result["min_shift"] == 720
    with pytest.raises(null.ShiftNullError, match="at least 1"):
        null.shift_null([_coin(closes, regime)], step=0)
    with pytest.raises(null.ShiftNullError, match="no coin"):
        null.shift_null([])


def test_the_tie_fails_when_the_calculation_is_not_the_engines_series() -> None:
    closes, regime = _market(2_000, seed=7)
    path = regime.copy()
    path[0] = 0.0
    good = _coin(closes, path)
    assert null.tie(good)["tied"] is True
    drifted = _coin(closes, path, engine=good.engine_returns + 2e-5)  # a cost the calculation does not have
    tie = null.tie(drifted)
    assert tie["tied"] is False and float(str(tie["correlation"])) > 0.999
    assert abs(float(str(tie["computed_sharpe"])) - float(str(tie["engine_sharpe"]))) > null.TIE_MAX_SHARPE_GAP
    rng = np.random.default_rng(0)
    noisy = _coin(closes, path, engine=good.engine_returns + 0.002 * rng.standard_normal(2_000))
    assert null.tie(noisy)["tied"] is False and float(str(null.tie(noisy)["correlation"])) < 0.999
    assert null.shift_null([noisy], min_shift=900)["tied"] is False
    flat = _coin(closes, np.zeros(2_000, dtype=np.float64))
    assert null.tie(flat)["tied"] is True and not null.shifted_returns(flat, 5).any(), "a run that never traded"


# --------------------------------------------------------------------------------------
# the series of a run
# --------------------------------------------------------------------------------------


def test_a_settlement_belongs_to_the_bar_that_opens_with_it() -> None:
    times = START_MS + (np.arange(24, dtype=np.int64) + 1) * MS_PER_HOUR - 1
    opens = times - MS_PER_HOUR + 1
    rates = null.funding_by_bar(
        times,
        [
            (int(opens[8]), 1e-4),  # on the open
            (int(opens[16]) + 5, 2e-4),  # 5 ms late, like the data
            (int(opens[16]) + 9, 3e-4),  # a second one in the same bar adds
            (int(opens[0]) - 1, 4e-4),  # before the first bar: carried into it
            (int(times[-1]) + 1, 5e-4),  # after the last close: not in the series
        ],
    )
    assert rates[8] == 1e-4 and rates[16] == pytest.approx(5e-4) and rates[0] == 4e-4
    assert np.count_nonzero(rates) == 3


def test_the_size_of_a_position_is_its_notional_at_the_modelled_fill() -> None:
    closes = np.array([100.0, 100.0, 110.0, 120.0, 120.0, 90.0, 90.0], dtype=np.float64)
    quantity = np.array([0.0, 10.0, 10.0, 0.0, -5.0, -5.0, -2.0], dtype=np.float64)
    path = null.exposure_path(quantity, closes, UNIT, SLIP)
    assert path.tolist() == pytest.approx(
        [0.0, 1.0002, 1.0002, 0.0, -0.5 * 1.2 * 0.9998, -0.5 * 1.2 * 0.9998, -0.18 * 0.9998]
    )
    assert path[2] == path[1], "the size is the entry's: a higher close does not change it"


def test_a_run_and_its_market_must_share_their_closes(tmp_path: Path) -> None:
    closes = _walk(60, seed=9)
    bars, rates = _bars(closes, 100.0), _rates(60)
    run = _engine(tmp_path, "run", ScriptedStrategy(SYMBOL, {3: "long"}), bars, rates)
    shorter = _engine(tmp_path, "shorter", ScriptedStrategy(SYMBOL, ALWAYS), bars[:50], rates[:50])
    with pytest.raises(null.ShiftNullError, match="differ in their closes"):
        null.coin_series(SYMBOL, run, shorter, UNIT)
    with pytest.raises(null.ShiftNullError, match="do not cover"):
        null.coin_series("ETHUSDT", run, run, UNIT)
    with pytest.raises(null.ShiftNullError, match="has 3 bars"):
        _coin(closes, np.zeros(3, dtype=np.float64))


def test_coins_with_different_closes_are_put_on_their_union() -> None:
    n = 300
    times = START_MS + (np.arange(n, dtype=np.int64) + 1) * MS_PER_HOUR - 1
    closes, regime = _market(n, seed=8)
    path = regime.copy()
    path[0] = 0.0
    whole = _coin(closes, path, symbol="AUSDT", times=times)
    # a coin listed 20 bars late and without bars 100 … 109
    keep = np.ones(n, dtype=bool)
    keep[:20] = False
    keep[100:110] = False
    part_path = path[keep].copy()
    part_path[0] = 0.0
    part = _coin(closes[keep], part_path, symbol="BUSDT", times=times[keep], rates=_rates(n)[keep])
    a, b = null.on_common_closes([whole, part])
    assert a is whole and b.close_times.tolist() == times.tolist()
    assert b.closes[:20].tolist() == [closes[20]] * 20 and not b.exposure[:20].any(), "flat before its first bar"
    assert b.closes[100:110].tolist() == [closes[99]] * 10, "the last close is kept through the gap"
    assert b.exposure[100:110].tolist() == [part.exposure[79]] * 10, "and the position is carried"
    assert not b.funding_rate[100:110].any() and not b.engine_returns[100:110].any()
    assert float(b.engine_returns.sum()) == pytest.approx(float(part.engine_returns.sum()))
    assert float(b.funding_rate.sum()) == pytest.approx(float(part.funding_rate.sum()))
    result = null.shift_null([a, b], min_shift=50, step=5)
    assert result["bars"] == n and result["shifts"] == len(range(50, n - 50 + 1, 5))
