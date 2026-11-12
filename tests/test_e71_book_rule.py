"""E-71: the acceptance rule for a portfolio overlay (``cts/research/e71_book_rule.py``, protocol section 11.2).

Two things are tested. On the carry fixture, through the harness: the per-symbol attribution rebuilt from a run's
fills, settlements and closes is the run's own change of equity, bar by bar, and a book brake against its base is a
pair whose scale path says where the brake held half. On built series of three years: the lines of the rule, with
an overlay that only holds half of its base (it fails the lines a smaller book must fail) and an overlay that is out
of the base's bad stretches (it passes them).
"""

from __future__ import annotations

import numpy as np
import pytest

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import RunArtifacts
from cts.core.time import parse_utc
from cts.research import e71_book_rule as rule
from cts.research.e71_acceptance import AcceptanceError
from cts.research.e71_book_rule import BookPair, BookSide
from tests.h3_helpers import h3_fixture_set, run_h3
from tests.test_e71_overlay_run import _book_run

HOUR = 3_600_000
START = parse_utc("2020-02-01")
N = 1_096 * 24  # 2020-02-01 to 2023-01-31, the books' window (2020 has 366 days)
FAR = 12_000  # a minimum shift that leaves about 2,300 shifts: the test of line 5 need not try 25,000


# --------------------------------------------------------------------------------------
# the attribution of a book run
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, RunArtifacts]:
    tmp = tmp_path_factory.mktemp("e71-book-rule")
    ds, _ = h3_fixture_set()
    base_bt, base = run_h3(tmp / "base", ds, "market_ew", trial_id="book-base")
    loose_bt, loose = _book_run(tmp / "loose", "market_ew", "0.99", "book-loose")
    tight_bt, tight = _book_run(tmp / "tight", "market_ew", "0.0001", "book-tight")
    assert base.status == loose.status == tight.status == "completed" and base.fills
    return {
        name: RunArtifacts.load(bt.out_dir)
        for name, bt in (("base", base_bt), ("loose", loose_bt), ("tight", tight_bt))
    }


def test_the_attribution_of_a_book_is_its_change_of_equity_bar_by_bar(runs: dict[str, RunArtifacts]) -> None:
    run = runs["base"]
    side = rule.book_side(run)
    assert side.attribution_gap_usd < 1e-6, "fills marked to the close, the carried position, fees and funding"
    assert side.contribution.shape == (len(side.symbols), run.bars) and len(side.symbols) >= 3
    assert float(np.max(np.abs(side.contribution.sum(axis=0) - side.returns))) < 1e-10
    assert float(np.mean(side.gross)) == pytest.approx(ev.book_exposure(run).gross_mean)
    assert side.traded_usd == pytest.approx(sum(f.notional_usd for f in run.fills))
    assert float(np.sum(np.abs(side.contribution))) > 0.0 and len(run.funding) > 0, "the book traded and was charged"
    # without the rows the series and the check are the same, and line 7 cannot be read
    light = rule.book_side(run, keep_attribution=False)
    assert light.contribution.shape == (0, run.bars) and light.attribution_gap_usd == side.attribution_gap_usd
    assert np.array_equal(light.returns, side.returns) and np.array_equal(light.gross, side.gross)
    with pytest.raises(AcceptanceError, match="without its attribution"):
        rule.line_7_concentration(BookPair(light, light))


def test_a_brake_and_its_base_are_a_pair_whose_scale_says_where_it_held_half(runs: dict[str, RunArtifacts]) -> None:
    loose = rule.book_pair(runs["base"], runs["loose"])
    held = loose.base.gross > 0.0
    assert held.any() and np.allclose(loose.scale[held], 1.0) and not loose.scale[~held].any()
    assert loose.difference == 0.0 and np.array_equal(loose.overlay.returns, loose.base.returns)
    tight = rule.book_pair(runs["base"], runs["tight"])
    assert tight.overlay.attribution_gap_usd < 1e-6
    scale = tight.scale[tight.base.gross > 0.0]
    assert float(scale.min()) == pytest.approx(0.5, abs=0.1) and float(scale.max()) <= 1.05
    assert float(np.mean(tight.overlay.gross)) < float(np.mean(tight.base.gross))
    # a fixture of some days is no book of half a year: the rule gives no verdict on it
    verdict = rule.evaluate_book_overlay(tight, None, None, n_variants=46, var_sharpes_period=1e-6, reps=50)
    assert verdict["verdict"] == "not evaluable" and verdict["lines"] == {}
    with pytest.raises(AcceptanceError, match="differ in their closes"):
        short = rule.book_side(runs["base"])
        BookPair(
            short,
            BookSide(
                "cut",
                short.close_times[:-1],
                short.returns[:-1],
                short.gross[:-1],
                0.0,
                short.symbols,
                short.contribution[:, :-1],
                0.0,
            ),
        )


# --------------------------------------------------------------------------------------
# the lines on built books
# --------------------------------------------------------------------------------------


def _times() -> np.ndarray:
    return START + (np.arange(N, dtype=np.int64) + 1) * HOUR - 1


def _good(seed: int) -> np.ndarray:
    """True in the stretches where the book earns: blocks of 200 to 900 hours, good and bad in turn."""
    rng = np.random.default_rng(seed)
    out = np.zeros(N, dtype=bool)
    at, good = 0, True
    while at < N:
        length = int(rng.integers(200, 900))
        out[at : at + length] = good
        at, good = at + length, not good
    return out


def _book(seed: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The base book: two symbols' contributions (their sum is its return), and its good stretches."""
    good = _good(seed)
    rng = np.random.default_rng(seed + 50)
    drift = np.where(good, 0.00012, -0.00010)
    first = 0.5 * drift + 0.0012 * rng.standard_normal(N)
    second = 0.5 * drift + 0.0012 * rng.standard_normal(N)
    return first, second, good


def _side(name: str, rows: tuple[np.ndarray, np.ndarray], gross: np.ndarray, traded: float = 1e6) -> BookSide:
    contribution = np.vstack(rows)
    return BookSide(name, _times(), contribution.sum(axis=0), gross, traded, ("AUSDT", "BUSDT"), contribution, 0.0)


def _pair(scale: np.ndarray, *, traded: float = 1e6, seed: int = 3) -> BookPair:
    """An overlay that holds ``scale`` of the base book at each close."""
    first, second, _ = _book(seed)
    base = _side("base", (first, second), np.ones(N))
    return BookPair(base, _side("overlay", (scale * first, scale * second), scale.astype(np.float64), traded))


def _timed() -> BookPair:
    return _pair(np.where(_book()[2], 1.0, 0.5))


def _halved() -> BookPair:
    return _pair(np.full(N, 0.5))


def _evaluate(pair: BookPair, **kw: object) -> dict[str, object]:
    arguments: dict[str, object] = {"n_variants": 46, "var_sharpes_period": 1e-5, "reps": 200, "min_shift": FAR}
    arguments.update(kw)
    return rule.evaluate_book_overlay(pair, pair, None, **arguments)  # type: ignore[arg-type]


def test_years_are_the_calendar_years_with_january_2023_in_2022() -> None:
    line = rule.line_2_years(_timed())
    assert sorted(line["blocks"]) == ["2020", "2021", "2022"] and line["positive"] == 3 and line["passed"]  # type: ignore[call-overload]
    # the same overlay, right in 2020 only: one year of three
    good = _book()[2]
    labels = np.array(ev.period_labels(_times(), "year"))
    assert set(labels.tolist()) == {"2020", "2021", "2022", "2023"} and int((labels == "2023").sum()) == 744
    only_2020 = _pair(np.where(labels == "2020", np.where(good, 1.0, 0.5), np.where(good, 0.5, 1.0)))
    line = rule.line_2_years(only_2020)
    assert line["positive"] == 1 and not line["passed"]
    assert line["blocks"]["2020"] > 0 > line["blocks"]["2022"]  # type: ignore[index]


def test_a_book_that_only_holds_half_fails_the_lines_a_smaller_book_must_fail() -> None:
    verdict = _evaluate(_halved())
    assert verdict["verdict"] == "fail"
    lines = verdict["lines"]
    assert isinstance(lines, dict)
    assert lines["4_risk"]["k"] == pytest.approx(0.5) and not lines["4_risk"]["passed"], "half the book, half the fall"
    assert not lines["5_timing"]["passed"] and lines["5_timing"]["share_at_least"] == 1.0, "every shift is the same"
    assert not lines["3_size"]["passed"] and not lines["7_concentration"]["passed"]
    assert lines["8_turnover"]["passed"] and "1_breadth" not in lines, "a book has no line 1"
    assert set(verdict["failed_lines"]) >= {"3_size", "4_risk", "5_timing", "7_concentration", "9_deflation"}  # type: ignore[call-overload]


def test_a_book_that_is_out_of_its_bases_bad_stretches_passes_them() -> None:
    pair = _timed()
    neighbours = {"lower": _pair(np.where(_book()[2], 1.0, 0.4)), "upper": _pair(np.where(_book()[2], 1.0, 0.6))}
    verdict = rule.evaluate_book_overlay(
        pair, pair, neighbours, n_variants=46, var_sharpes_period=1e-5, reps=200, min_shift=FAR
    )
    lines = verdict["lines"]
    assert isinstance(lines, dict)
    assert verdict["verdict"] == "pass", verdict["failed_lines"]
    assert (
        0.5 < lines["4_risk"]["k"] < 1.0 and lines["4_risk"]["overlay_drawdown"] < lines["4_risk"]["matched_drawdown"]
    )
    assert lines["5_timing"]["share_at_least"] == 0.0 and lines["5_timing"]["tie"]["correlation_with_the_run"] > 0.999
    assert lines["6_neighbours"]["passed"] and lines["7_concentration"]["symbols"] == 2
    assert lines["7_concentration"]["without_symbol_min"] > 0.0 and lines["7_concentration"]["without_month_min"] > 0.0
    assert verdict["sharpe_overlay"] > verdict["sharpe_base"] and verdict["sharpe_difference"] > 0.0  # type: ignore[operator]
    # the same book with twice the turnover of its base fails line 8 and nothing else
    busy = rule.evaluate_book_overlay(
        _pair(np.where(_book()[2], 1.0, 0.5), traded=2e6),
        pair,
        neighbours,
        n_variants=46,
        var_sharpes_period=1e-5,
        reps=200,
        min_shift=FAR,
    )
    assert busy["failed_lines"] == ["8_turnover"]
    # a neighbour of the other sign fails line 6
    against = {**neighbours, "upper": _pair(np.where(_book()[2], 0.5, 1.0))}
    assert not rule.line_6_neighbours(pair, against)["passed"]
    assert rule.line_6_neighbours(pair, None) == {"passed": True, "status": "not applicable"}


def test_one_symbol_must_not_carry_the_books_difference() -> None:
    first, second, good = _book()
    base = _side("base", (first, second), np.ones(N))
    # the overlay is out of the bad stretches of the first symbol only, and worse than the base on the second
    scale = np.where(good, 1.0, 0.2)
    rng = np.random.default_rng(9)
    overlay = _side("overlay", (scale * first, second - 0.00002 + 0.0001 * rng.standard_normal(N)), np.ones(N))
    pair = BookPair(base, overlay)
    assert pair.difference > 0.0
    line = rule.line_7_concentration(pair)
    assert line["without_symbol_argmin"] == "AUSDT" and line["without_symbol_min"] < 0.0 and not line["passed"]  # type: ignore[operator]


def test_a_book_whose_attribution_does_not_tie_gets_no_verdict() -> None:
    pair = _timed()
    loose = BookSide(
        "overlay",
        pair.overlay.close_times,
        pair.overlay.returns,
        pair.overlay.gross,
        pair.overlay.traded_usd,
        pair.overlay.symbols,
        pair.overlay.contribution,
        0.5,  # half a dollar of a bar's change of equity is in no symbol
    )
    verdict = _evaluate(BookPair(pair.base, loose))
    assert verdict["verdict"] == "not evaluable" and verdict["attribution_gap_usd"] == {"base": 0.0, "overlay": 0.5}
