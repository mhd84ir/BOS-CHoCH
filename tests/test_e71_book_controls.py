"""E-71: the controls of a book (``cts/research/e71_book_controls.py``, ``docs/e71/addendum_4_book_controls.md``).

The calculation that moves a book's weight matrix against the returns is first shown to be the book: on the carry
fixture, through the harness, what a run held times what it met, less its costs and its funding repriced from the
rates, is the run's own equity return bar by bar. Then on built paths: a shift is a rotation of what the weights
meet and of nothing else; a book that holds the same weights at every bar is the same book at every shift; a book
that knows its returns has no shift as good. Last, the per-symbol and per-month reading of a book's attribution.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.metrics import annualized_sharpe
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import MarketData
from cts.core.time import parse_utc
from cts.research import e71_book_controls as controls
from cts.research import e71_book_rule as rule
from cts.research.e71_book_controls import BookPath
from cts.research.e71_book_rule import BookSide
from cts.research.e71_shift_null import ShiftNullError
from tests.h3_helpers import h3_fixture_set, run_h3
from tests.harness_helpers import RATE, ScriptedStrategy
from tests.synthetic import random_walk_bars
from tests.test_portfolio_harness import run_set

HOUR = 3_600_000
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds
START = parse_utc("2020-02-01")


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, RunArtifacts]:
    tmp = tmp_path_factory.mktemp("e71-book-controls")
    ds, _ = h3_fixture_set()
    out: dict[str, RunArtifacts] = {}
    for name in ("market_ew", "rank_carry"):
        bt, result = run_h3(tmp / name, ds, name, trial_id=f"book-{name}")
        assert result.status == "completed" and result.fills and result.funding
        out[name] = RunArtifacts.load(bt.out_dir)
    return out


# --------------------------------------------------------------------------------------
# the calculation is the book
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["market_ew", "rank_carry"])
def test_what_a_book_held_times_what_it_met_is_its_equity_return(runs: dict[str, RunArtifacts], name: str) -> None:
    run = runs[name]
    path = controls.book_path(run)
    assert path.held.shape == (len(path.symbols), run.bars) and set(path.symbols) == {f.symbol for f in run.fills}
    assert float(np.max(np.abs(path.held).sum(axis=0))) > 0.1, "the book is invested"
    assert path.live is not None and path.live.shape == path.returns.shape
    assert set(np.unique(path.live).tolist()) <= {0.0, 1.0} and bool(np.all(path.returns[path.live == 0.0] == 0.0))
    # without funding the identity is exact: price moves less costs is the change of equity plus what funding took
    paid = np.zeros(run.bars)
    equity_before = np.concatenate(([run.initial_equity_usd], run.equity[:-1]))
    for event in run.funding:
        paid[int(np.searchsorted(run.close_times, event.settlement_ms))] += event.payment_usd
    no_rates = np.zeros_like(path.returns)
    without_funding = controls.shifted_book_returns(path, no_rates, 0)
    assert float(np.max(np.abs(without_funding - (path.engine_returns + paid / equity_before)))) < 1e-10
    # with the rates of a run that held every name, funding is repriced and the book ties
    rates = controls.funding_matrix(path, runs["market_ew"])
    assert np.count_nonzero(rates) > 0
    tie = controls.book_tie(path, rates)
    assert tie["tied"] is True and tie["largest_bar_difference"] < 1e-9, tie
    assert np.array_equal(
        controls.shifted_book_returns(path, rates, run.bars), controls.shifted_book_returns(path, rates, 0)
    )


def test_the_rates_come_from_a_run_on_the_same_closes(runs: dict[str, RunArtifacts]) -> None:
    path = controls.book_path(runs["rank_carry"])
    cut = BookPath(
        path.trial_id,
        path.close_times[:-1],
        path.symbols,
        path.held[:, :-1],
        path.carried[:, :-1],
        path.returns[:, :-1],
        path.cost[:-1],
        path.engine_returns[:-1],
    )
    with pytest.raises(ShiftNullError, match="differ in their closes"):
        controls.funding_matrix(cut, runs["market_ew"])
    with pytest.raises(ShiftNullError, match="the rates are"):
        controls.shifted_book_returns(path, np.zeros((1, 3)), 0)


def test_the_rates_of_several_runs_are_one_matrix_and_the_first_run_that_logs_a_settlement_gives_it(
    runs: dict[str, RunArtifacts],
) -> None:
    """The reference book does not hold every name at every settlement; the book's own run logs the rest. Read
    together, no settlement is counted twice."""
    path = controls.book_path(runs["rank_carry"])
    reference = controls.funding_matrix(path, runs["market_ew"])
    own = controls.funding_matrix(path, runs["rank_carry"])
    both = controls.funding_matrix(path, runs["rank_carry"], runs["market_ew"])
    assert np.array_equal(controls.funding_matrix(path, runs["market_ew"], runs["market_ew"]), reference)
    assert np.count_nonzero(both) >= max(np.count_nonzero(own), np.count_nonzero(reference))
    # where both runs logged a settlement they logged the same rate, so the union is either of them there
    assert np.allclose(both[own != 0.0], own[own != 0.0]) and np.allclose(both[own == 0.0], reference[own == 0.0])
    assert controls.book_tie(path, both)["tied"] is True


def test_a_settlement_in_a_hole_of_a_symbols_klines_is_booked_where_the_engine_charges_it(tmp_path: Path) -> None:
    """Two coins held together; one has no bar for three hours, and a settlement falls inside the hole. The engine
    takes it from the equity at that coin's first bar after the hole. The attribution and the rate matrix book it
    there too: booked at the close of the book that holds its nominal instant, a real book's attribution left its
    equity by up to a dollar on the days of the two holes of 2022 that ``docs/DATA_NOTES.md`` lists."""
    full = {
        "BTCUSDT": random_walk_bars(72, seed=5, volume=DEEP),
        "ETHUSDT": random_walk_bars(72, seed=6, volume=DEEP, symbol="ETHUSDT", start_price=3_000.0),
    }
    kept = {"BTCUSDT": full["BTCUSDT"], "ETHUSDT": [b for i, b in enumerate(full["ETHUSDT"]) if not 15 <= i <= 17]}
    datas = [
        MarketData(
            symbol=symbol,
            interval="1h",
            bars=tuple(bars),
            mark_by_open={b.open_time_ms: b for b in bars},
            funding=tuple((b.open_time_ms + 5, RATE) for i, b in enumerate(full[symbol]) if i % 8 == 0),
            data_manifest_hash="synthetic-hole",
            source="synthetic",
        )
        for symbol, bars in kept.items()
    ]
    first, last = full["BTCUSDT"][0].open_time_ms, full["BTCUSDT"][-1].close_time_ms
    ds = MarketDataSet.from_market_data(
        datas, start_ms=first, end_ms=last, warmup_bars=0, listed={s: (first, None) for s in kept}
    )
    bt, result = run_set(tmp_path, ds, strategies={s: ScriptedStrategy(s, {0: "long"}) for s in kept}, strategy="flat")
    assert result.status == "completed"
    run = RunArtifacts.load(bt.out_dir)
    assert run.bars == 72, "the book has a close at every hour, the hole included"
    before, after = kept["ETHUSDT"][14], kept["ETHUSDT"][15]
    (in_hole,) = [
        f for f in run.funding if f.symbol == "ETHUSDT" and before.close_time_ms < f.settlement_ms < after.open_time_ms
    ]
    assert in_hole.payment_usd != 0
    assert rule.book_side(run).attribution_gap_usd < 1e-6
    path = controls.book_path(run)
    rates = controls.funding_matrix(path, run)
    eth = path.symbols.index("ETHUSDT")
    nominal = int(np.searchsorted(run.close_times, in_hole.settlement_ms))
    charged = int(np.searchsorted(run.close_times, after.close_time_ms))
    assert charged == nominal + 2 and path.live is not None and path.live[eth, nominal] == 0.0
    assert rates[eth, nominal] == 0.0 and rates[eth, charged] == pytest.approx(float(RATE))
    tie = controls.book_tie(path, rates)
    assert tie["tied"] is True and tie["largest_bar_difference"] < 1e-6, tie


# --------------------------------------------------------------------------------------
# a shift on built paths
# --------------------------------------------------------------------------------------


def _times(n: int) -> np.ndarray:
    return START + (np.arange(n, dtype=np.int64) + 1) * HOUR - 1


def _path(held: np.ndarray, returns: np.ndarray, cost: np.ndarray | None = None) -> BookPath:
    n = held.shape[1]
    carried = np.concatenate((np.zeros((held.shape[0], 1)), held[:, :-1]), axis=1)
    own_cost = cost if cost is not None else np.zeros(n)
    engine = np.einsum("it,it->t", held, returns) - own_cost
    return BookPath(
        "built", _times(n), tuple(f"S{i}USDT" for i in range(held.shape[0])), held, carried, returns, own_cost, engine
    )


def _regimes(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros(n)
    at, sign = 0, 1.0
    while at < n:
        length = int(rng.integers(30, 200))
        out[at : at + length] = sign
        at, sign = at + length, -sign
    return out


def test_a_shift_moves_what_the_weights_meet_and_nothing_else() -> None:
    n = 240
    rng = np.random.default_rng(1)
    returns = 0.01 * rng.standard_normal((2, n))
    held = np.vstack((np.linspace(0.2, 0.6, n), -np.linspace(0.5, 0.1, n)))
    cost = np.full(n, 1e-5)
    path = _path(held, returns, cost)
    rates = np.zeros((2, n))
    rates[0, ::8] = 1e-4
    rates[1, ::8] = -2e-4
    for shift in (0, 24, 100):
        expected = (
            np.einsum("it,it->t", held, np.roll(returns, -shift, axis=1))
            - cost
            - np.einsum("it,it->t", path.carried, np.roll(rates, -shift, axis=1))
        )
        assert np.allclose(controls.shifted_book_returns(path, rates, shift), expected, atol=1e-15)
    first = controls.shifted_book_returns(path, rates, 0)
    assert first[8] == pytest.approx(held[:, 8] @ returns[:, 8] - 1e-5 - (held[0, 7] * 1e-4 - held[1, 7] * 2e-4))
    assert first[0] == pytest.approx(held[:, 0] @ returns[:, 0] - 1e-5), "nothing is carried into the first bar"


def test_a_book_of_constant_weights_is_the_same_book_at_every_shift() -> None:
    n = 24 * 200
    rng = np.random.default_rng(2)
    returns = 0.004 * rng.standard_normal((3, n)) + 0.0001
    path = _path(np.tile(np.array([[0.3], [0.3], [-0.2]]), (1, n)), returns)
    result = controls.book_shift_null(path, np.zeros((3, n)))
    assert result["tied"] is True and result["shifts"] == len(range(30 * 24, n - 30 * 24 + 1, 24))
    # every shift sums the same returns in another order: the same Sharpe ratio up to the last bits of a float
    assert result["null_sd"] == pytest.approx(0.0, abs=1e-9)
    assert result["null_mean"] == pytest.approx(result["realised_sharpe"], abs=1e-9)
    assert result["gross_mean"] == pytest.approx(0.8) and result["symbols"] == 3
    assert result["unmet_share"] == {"realised": None, "null_mean": None}, "a path built without its listings"


def test_the_null_says_how_much_of_a_shifted_book_meets_no_bar() -> None:
    """A symbol listed halfway: as the book ran it is held only where it has bars; shifted, a part of its weights
    lies on its unlisted half, earns nothing and still pays the book's costs. The table reports that share."""
    n = 24 * 100
    rng = np.random.default_rng(8)
    returns = 0.004 * rng.standard_normal((2, n))
    returns[1, : n // 2] = 0.0
    live = np.ones((2, n))
    live[1, : n // 2] = 0.0
    held = np.vstack((np.full(n, 0.5), np.where(np.arange(n) >= n // 2, 0.5, 0.0)))
    path = dataclasses.replace(_path(held, returns), live=live)
    result = controls.book_shift_null(path, np.zeros((2, n)))
    shifts = range(30 * 24, n - 30 * 24 + 1, 24)
    # at a shift of s bars the second symbol's last min(s, n − s) held bars meet its unlisted half
    expected = float(np.mean([0.5 * min(s, n - s) / (0.75 * n) for s in shifts]))
    assert result["unmet_share"]["realised"] == pytest.approx(0.0, abs=1e-12)  # type: ignore[index]
    assert result["unmet_share"]["null_mean"] == pytest.approx(expected, abs=1e-12)  # type: ignore[index]
    assert expected > 0.25, "more than a quarter of this book's gross earns nothing under the average shift"


def test_a_book_that_knows_its_returns_has_no_shift_as_good() -> None:
    n = 24 * 250
    regime = _regimes(n, seed=3)
    rng = np.random.default_rng(4)
    returns = np.vstack((0.0015 * regime, -0.0015 * regime)) + 0.006 * rng.standard_normal((2, n))
    knowing = _path(np.vstack((0.5 * regime, -0.5 * regime)), returns)
    result = controls.book_shift_null(knowing, np.zeros((2, n)))
    assert float(str(result["realised_sharpe"])) > 3.0 and result["share_at_least"] == 0.0
    # the same weights on returns they know nothing of
    other = 0.006 * np.random.default_rng(5).standard_normal((2, n))
    blind = controls.book_shift_null(_path(knowing.held, other), np.zeros((2, n)))
    assert 0.05 < float(str(blind["share_at_least"])) < 0.95
    short = controls.book_shift_null(_path(knowing.held[:, :1000], other[:, :1000]), np.zeros((2, 1000)))
    assert short["shifts"] == 0 and short["share_at_least"] is None
    with pytest.raises(ShiftNullError, match="at least 1"):
        controls.book_shift_null(knowing, np.zeros((2, n)), min_shift_days=0)


def test_a_book_that_does_not_tie_says_so() -> None:
    n = 2_000
    rng = np.random.default_rng(6)
    returns = 0.005 * rng.standard_normal((2, n))
    good = _path(np.tile(np.array([[0.5], [0.5]]), (1, n)), returns)
    assert controls.book_tie(good, np.zeros((2, n)))["tied"] is True
    drifted = BookPath(
        good.trial_id,
        good.close_times,
        good.symbols,
        good.held,
        good.carried,
        good.returns,
        good.cost,
        good.engine_returns - 2e-5,
    )
    tie = controls.book_tie(drifted, np.zeros((2, n)))
    assert tie["tied"] is False and tie["difference"] == pytest.approx(2e-5 * n)
    assert controls.book_shift_null(drifted, np.zeros((2, n)))["tied"] is False


# --------------------------------------------------------------------------------------
# no single symbol or month
# --------------------------------------------------------------------------------------


def test_the_attribution_names_the_symbols_and_the_months_that_carry_a_book(runs: dict[str, RunArtifacts]) -> None:
    n = 24 * 120  # February to May 2020
    rng = np.random.default_rng(7)
    carrier = 0.0006 + 0.002 * rng.standard_normal(n)  # one symbol earns the book's result
    drag = -0.0001 + 0.002 * rng.standard_normal(n)
    noise = 0.0005 * rng.standard_normal(n)
    contribution = np.vstack((carrier, drag, noise))
    side = BookSide(
        "built", _times(n), contribution.sum(axis=0), np.ones(n), 0.0, ("AUSDT", "BUSDT", "CUSDT"), contribution, 0.0
    )
    summary = controls.attribution_summary(side, top=2)
    top = summary["top_symbols"]
    assert isinstance(top, list) and [s["symbol"] for s in top] == ["AUSDT", "BUSDT"]
    assert top[0]["share"] > 1.0 and top[1]["share"] < 0.0, "the carrier earns more than the whole, the drag loses"
    assert top[0]["sharpe_without"] < 0.0 < float(str(summary["sharpe"]))
    assert summary["sign_kept_without_any_top_symbol"] is False
    assert top[0]["sharpe_without"] == pytest.approx(annualized_sharpe(drag + noise))
    best, worst = summary["best_month"], summary["worst_month"]
    assert isinstance(best, dict) and isinstance(worst, dict)
    assert best["month"] != worst["month"] and best["sum"] > worst["sum"]
    assert {best["month"], worst["month"]} <= {"2020-02", "2020-03", "2020-04", "2020-05"}
    # on a run of the harness the summary is of the run's own attribution
    real = controls.attribution_summary(rule.book_side(runs["rank_carry"]))
    assert float(str(real["attribution_gap_usd"])) < 1e-6 and len(real["top_symbols"]) >= 3  # type: ignore[arg-type]
    shares = [s["share"] for s in real["top_symbols"]]  # type: ignore[union-attr]
    assert all(isinstance(share, float) for share in shares)
    with pytest.raises(ShiftNullError, match="without its attribution"):
        controls.attribution_summary(rule.book_side(runs["rank_carry"], keep_attribution=False))
