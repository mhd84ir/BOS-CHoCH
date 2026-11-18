"""E-71: the evaluation metrics of ``docs/E71_PROTOCOL.md`` section 8 (``cts/analytics/evaluation.py``), on hand-built
series and on the carry fixture. No market data.

Every number is checked against a value worked out by hand or against an independent computation: a brute-force
loop, the existing analytics (``stratify_series``, ``market_regime_labels``, ``compute_run_metrics``) or the run's
own ``metrics.json``.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path

import numpy as np
import pytest

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FillRecord, RunArtifacts
from cts.analytics.decomposition import DecompositionError
from cts.analytics.metrics import annualized_sharpe, compute_run_metrics, hourly_returns
from cts.analytics.regimes import market_regime_labels
from cts.analytics.stratified import stratify_series
from cts.core.time import parse_utc
from tests.h3_helpers import h3_fixture_set, run_h3

HOUR = 3_600_000


def _closes(start: str, n: int) -> np.ndarray:
    """``n`` hourly closes from the UTC instant ``start`` (the close of a bar is its open + 1 h − 1 ms)."""
    first = parse_utc(start)
    return np.array([first + (i + 1) * HOUR - 1 for i in range(n)], dtype=np.int64)


def _r(*values: float) -> np.ndarray:
    return np.array(values, dtype=np.float64)


# --------------------------------------------------------------------------------------
# series
# --------------------------------------------------------------------------------------


def test_unit_notional_returns_are_usd_changes_over_the_unit() -> None:
    returns = ev.unit_notional_returns([100_010.0, 99_990.0, 100_040.0], 100_000.0, 1_000.0)
    assert returns.tolist() == pytest.approx([0.01, -0.02, 0.05])
    assert ev.total_return(returns, additive=True) == pytest.approx(0.04)
    with pytest.raises(ValueError, match="positive"):
        ev.unit_notional_returns([1.0], 1.0, 0.0)


def test_the_annualised_volatility_is_the_sample_deviation_times_root_periods() -> None:
    r = _r(0.01, -0.01, 0.02, 0.0)
    assert ev.annualized_volatility(r) == pytest.approx(float(np.std(r, ddof=1)) * math.sqrt(8760))
    assert ev.annualized_volatility(r, periods=4) == pytest.approx(float(np.std(r, ddof=1)) * 2.0)
    assert ev.annualized_volatility(_r(0.5)) == 0.0 and ev.annualized_volatility(_r()) == 0.0


def test_the_two_series_total_differently() -> None:
    r = _r(0.5, -0.5, 1.0)
    assert ev.total_return(r, additive=True) == pytest.approx(1.0)
    assert ev.total_return(r, additive=False) == pytest.approx(0.5)  # 1.5 × 0.5 × 2 − 1
    assert ev.wealth_path(r, additive=True).tolist() == pytest.approx([0.0, 0.5, 0.0, 1.0])
    assert ev.wealth_path(r, additive=False).tolist() == pytest.approx([1.0, 1.5, 0.75, 1.5])
    assert ev.total_return(_r(), additive=False) == 0.0


# --------------------------------------------------------------------------------------
# drawdown and recovery
# --------------------------------------------------------------------------------------


def test_a_drawdown_that_is_recovered() -> None:
    times = _closes("2021-01-01", 6)
    # path 0, .10, -.10, -.20, -.05, .15, .10: peak after bar 0, trough after bar 2, regained at bar 4
    span = ev.drawdown_span(_r(0.10, -0.20, -0.10, 0.15, 0.20, -0.05), times, additive=True)
    assert span.depth == pytest.approx(0.30)
    assert (span.peak_index, span.trough_index, span.recovery_index) == (0, 2, 4)
    assert (span.peak_time_ms, span.trough_time_ms, span.recovery_time_ms) == (times[0], times[2], times[4])
    assert span.peak_to_trough_bars == 2 and span.peak_to_recovery_bars == 4 and span.recovered
    assert span.to_dict()["recovered"] is True


def test_a_drawdown_the_window_ends_in() -> None:
    span = ev.drawdown_span(_r(0.10, -0.20, 0.05), _closes("2021-01-01", 3), additive=True)
    assert span.depth == pytest.approx(0.20) and span.trough_index == 1
    assert span.recovery_index is None and span.recovery_time_ms is None and span.peak_to_recovery_bars is None
    assert not span.recovered


def test_a_drawdown_from_the_start_of_the_window() -> None:
    times = _closes("2021-01-01", 3)
    span = ev.drawdown_span(_r(-0.10, -0.10, 0.30), times, additive=True)
    assert span.depth == pytest.approx(0.20)
    assert span.peak_index == -1 and span.peak_time_ms is None, "the peak is the start, before the first bar"
    assert span.trough_index == 1 and span.recovery_index == 2 and span.peak_to_recovery_bars == 3


def test_a_flat_stretch_at_the_peak_is_not_drawdown() -> None:
    span = ev.drawdown_span(_r(0.10, 0.0, 0.0, -0.10), _closes("2021-01-01", 4), additive=True)
    assert span.peak_index == 2 and span.trough_index == 3 and span.peak_to_trough_bars == 1


def test_an_equity_drawdown_is_a_fraction_of_its_peak() -> None:
    # path 1, 1.5, .75, 1.5, 1.2: the fall of .75 from 1.5 is one half; a later fall of .3 from 1.5 is one fifth
    span = ev.drawdown_span(_r(0.5, -0.5, 1.0, -0.2), _closes("2021-01-01", 4), additive=False)
    assert span.depth == pytest.approx(0.5) and (span.peak_index, span.trough_index, span.recovery_index) == (0, 1, 2)
    # the deepest relative fall need not be the deepest fall in money: 1 → .6 (40 %) and later 3 → 2 (33 %, 1.0)
    relative = ev.drawdown_span(_r(-0.4, 4.0, -1 / 3), _closes("2021-01-01", 3), additive=False)
    assert relative.depth == pytest.approx(0.4) and relative.trough_index == 0
    additive = ev.drawdown_span(_r(-0.4, 2.4, -1.0), _closes("2021-01-01", 3), additive=True)
    assert additive.depth == pytest.approx(1.0) and additive.trough_index == 2


def test_no_drawdown_and_mismatched_lengths() -> None:
    span = ev.drawdown_span(_r(0.1, 0.0, 0.2), _closes("2021-01-01", 3), additive=True)
    assert span.depth == 0.0 and span.peak_index == -1 and span.recovery_index is None and not span.recovered
    assert ev.drawdown_span(_r(), _closes("2021-01-01", 0), additive=False).depth == 0.0
    with pytest.raises(ev.EvaluationError, match="close times"):
        ev.drawdown_span(_r(0.1), _closes("2021-01-01", 2), additive=True)


def test_the_drawdown_agrees_with_a_brute_force_search() -> None:
    rng = np.random.default_rng(7)
    r = rng.normal(0.0, 0.01, 500)
    times = _closes("2021-01-01", 500)
    for additive in (True, False):
        path = ev.wealth_path(r, additive=additive)
        best = (0.0, 0, 0)
        for j in range(len(path)):
            for i in range(j):
                fall = path[i] - path[j] if additive else (path[i] - path[j]) / path[i]
                if fall > best[0]:
                    best = (float(fall), i, j)
        span = ev.drawdown_span(r, times, additive=additive)
        assert span.depth == pytest.approx(best[0])
        assert (span.peak_index, span.trough_index) == (best[1] - 1, best[2] - 1)


# --------------------------------------------------------------------------------------
# calendar periods
# --------------------------------------------------------------------------------------


def test_period_labels_are_utc_days_iso_weeks_and_months() -> None:
    first_close = parse_utc("2021-01-01") + HOUR - 1  # the bar 00:00–01:00 of a Friday
    assert ev.period_label(first_close, "day") == "2021-01-01"
    assert ev.period_label(first_close, "week") == "2020-W53", "the ISO week of 1 January 2021 belongs to 2020"
    assert ev.period_label(first_close, "month") == "2021-01" and ev.period_label(first_close, "year") == "2021"
    last_of_day = parse_utc("2021-01-02") - 1  # 23:59:59.999 of 1 January: the close of the day's last bar
    assert ev.period_label(last_of_day, "day") == "2021-01-01"
    assert ev.period_label(parse_utc("2021-01-04") + HOUR - 1, "week") == "2021-W01"
    with pytest.raises(ValueError, match="unknown period"):
        ev.period_label(first_close, "quarter")


def test_the_worst_day_week_and_month() -> None:
    # 38 days of hourly bars from Friday 1 January 2021 to Sunday 7 February; every hour +0.001, except two bad days
    n = 38 * 24
    times = _closes("2021-01-01", n)
    r = np.full(n, 0.001)
    r[5 * 24 : 6 * 24] = -0.004  # Wednesday 6 January: −0.096 in sum
    r[35 * 24 : 36 * 24] = -0.003  # Friday 5 February: −0.072 in sum
    day = ev.worst_period(r, times, "day", additive=True)
    assert day is not None and day.label == "2021-01-06" and day.value == pytest.approx(-0.096) and day.bars == 24
    week = ev.worst_period(r, times, "week", additive=True)
    # ISO week 1 of 2021 is 4–10 January: six good days (+0.144) and the bad one
    assert week is not None and week.label == "2021-W01" and week.value == pytest.approx(0.144 - 0.096)
    assert week.bars == 7 * 24
    month = ev.worst_period(r, times, "month", additive=True)
    # February holds 7 days of the series: 6 good ones (+0.144) and the bad one; January nets +0.624
    assert month is not None and month.label == "2021-02" and month.value == pytest.approx(0.144 - 0.072)
    compounded = ev.worst_period(r, times, "day", additive=False)
    assert compounded is not None and compounded.label == "2021-01-06"
    assert compounded.value == pytest.approx(0.996**24 - 1.0)
    rows = ev.period_returns(r, ev.period_labels(times, "month"), additive=True)
    assert [p.label for p in rows] == ["2021-01", "2021-02"] and [p.bars for p in rows] == [31 * 24, 7 * 24]
    assert sum(p.value for p in rows) == pytest.approx(float(np.sum(r)))
    assert ev.worst_period(_r(), _closes("2021-01-01", 0), "day", additive=True) is None


def test_series_stats_of_the_two_kinds() -> None:
    rng = np.random.default_rng(3)
    r = rng.normal(0.0002, 0.01, 2000)
    times = _closes("2021-03-01", 2000)
    unit = ev.series_stats(r, times, additive=True)
    assert unit.kind == ev.UNIT_NOTIONAL and unit.bars == 2000
    assert unit.total_return == pytest.approx(float(np.sum(r)))
    assert unit.annualized_return == pytest.approx(float(np.mean(r)) * 8760)
    assert unit.sharpe_naive == pytest.approx(annualized_sharpe(r))
    assert unit.sharpe_naive == pytest.approx(unit.annualized_return / unit.annualized_volatility)
    equity = ev.series_stats(r, times, additive=False)
    assert equity.kind == ev.EQUITY and equity.total_return == pytest.approx(float(np.prod(1 + r)) - 1)
    assert equity.annualized_return == pytest.approx((1 + equity.total_return) ** (8760 / 2000) - 1)
    assert equity.sharpe_naive == unit.sharpe_naive, "the Sharpe ratio is of the same hourly numbers"
    assert equity.drawdown.depth != unit.drawdown.depth
    as_json = json.dumps(unit.to_dict())
    assert '"recovered"' in as_json and '"worst_week"' in as_json
    flat = ev.series_stats(np.zeros(48), _closes("2021-03-01", 48), additive=False)
    assert flat.sharpe_naive == 0.0 and flat.drawdown.depth == 0.0 and flat.annualized_volatility == 0.0
    empty = ev.series_stats(_r(), _closes("2021-03-01", 0), additive=True)
    assert empty.bars == 0 and empty.worst_day is None and empty.annualized_return == 0.0


# --------------------------------------------------------------------------------------
# labels
# --------------------------------------------------------------------------------------


def test_cells_by_label_sum_to_the_whole_and_match_the_existing_strata() -> None:
    rng = np.random.default_rng(11)
    n = 600
    equity = 10_000.0 * np.cumprod(1 + rng.normal(0.0, 0.005, n))
    returns = hourly_returns(equity, 10_000.0)
    labels = [("BULL", "BEAR", "UNKNOWN")[i % 3] for i in range(n)]
    net = np.diff(equity, prepend=10_000.0)
    fees, slippage, funding = (np.abs(rng.normal(0.0, s, n)) for s in (0.4, 0.2, 0.1))
    costs = ev.BarCosts(net=net, fees=fees, slippage=slippage, funding=funding - 0.05)
    cells = ev.by_label(labels, returns, costs, additive=False)
    assert [c.label for c in cells] == ["BEAR", "BULL", "UNKNOWN"] and sum(c.bars for c in cells) == n
    assert sum(c.share_of_bars for c in cells) == pytest.approx(1.0)
    assert sum(c.net_pnl_usd for c in cells) == pytest.approx(float(equity[-1]) - 10_000.0)
    for c in cells:
        assert c.price_usd == pytest.approx(c.net_pnl_usd + c.fees_usd + c.slippage_usd + c.funding_usd)
    strata = stratify_series(equity, 10_000.0, labels, "regime")
    for c in cells:
        stratum = strata.get(c.label)
        assert stratum is not None and c.bars == stratum.bars
        assert c.sharpe == pytest.approx(stratum.sharpe) and c.net_pnl_usd == pytest.approx(stratum.pnl_usd)
        assert c.annualized_mean_return == pytest.approx(stratum.mean_return * 8760)
    bare = ev.by_label(labels, returns, additive=True)
    assert all(c.net_pnl_usd == 0.0 and c.fees_usd == 0.0 for c in bare)
    assert sum(c.total_return for c in bare) == pytest.approx(float(np.sum(returns)))
    with pytest.raises(ev.EvaluationError, match="labels"):
        ev.by_label(labels[:-1], returns, additive=True)


def test_the_label_in_force_is_the_reference_label_before_the_close() -> None:
    ref_times = _closes("2021-01-01", 5)
    ref_labels = ["A", "B", "C", "D", "E"]
    # the same closes: each bar carries the label known at the previous close, the first its own
    assert ev.labels_in_force(ref_times, ref_labels, ref_times) == ["A", "A", "B", "C", "D"]
    # a series that starts later and runs past the reference's end
    later = _closes("2021-01-01T02:00", 5)
    assert ev.labels_in_force(ref_times, ref_labels, later) == ["B", "C", "D", "E", "E"]
    # a series with a hole, and a close before the reference's first close
    holes = np.array([ref_times[0] - HOUR, ref_times[1], ref_times[4]], dtype=np.int64)
    assert ev.labels_in_force(ref_times, ref_labels, holes) == ["UNKNOWN", "A", "D"]
    with pytest.raises(ev.EvaluationError, match="reference labels"):
        ev.labels_in_force(ref_times, ref_labels[:-1], ref_times)
    with pytest.raises(ev.EvaluationError, match="strictly increasing"):
        ev.labels_in_force(ref_times[::-1], ref_labels, ref_times)


# --------------------------------------------------------------------------------------
# pooled series
# --------------------------------------------------------------------------------------


def test_the_pooled_series_is_the_equal_weight_mean_on_the_union_of_closes() -> None:
    times = _closes("2021-01-01", 4)
    a = (times, _r(0.01, 0.02, -0.01, 0.00))
    b = (times[[0, 1, 3]], _r(0.03, -0.02, 0.04))  # no bar at the third close
    union, pooled = ev.pooled_returns({"A": a, "B": b})
    assert union.tolist() == times.tolist()
    assert pooled.tolist() == pytest.approx([0.02, 0.0, -0.005, 0.02])
    assert float(np.sum(pooled)) == pytest.approx((0.02 + 0.05) / 2), "nothing is lost: half of each unit's total"
    assert ev.aligned(b[0], b[1], union).tolist() == pytest.approx([0.03, -0.02, 0.0, 0.04])
    with pytest.raises(ev.EvaluationError, match="lack"):
        ev.aligned(times, a[1], times[:3])
    with pytest.raises(ev.EvaluationError, match="no series"):
        ev.pooled_returns({})
    with pytest.raises(ev.EvaluationError, match="closes for"):
        ev.pooled_returns({"A": (times, _r(0.1))})


# --------------------------------------------------------------------------------------
# the risk engine's actions
# --------------------------------------------------------------------------------------


def _audit(path: Path, records: list[dict[str, object]], *, packed: bool = False) -> None:
    text = "".join(json.dumps(r) + "\n" for r in records)
    if packed:
        path.with_name(path.name + ".gz").write_bytes(gzip.compress(text.encode()))
    else:
        path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("packed", [False, True])
def test_risk_events_are_read_from_the_audit_log(tmp_path: Path, packed: bool) -> None:
    times = _closes("2021-05-18", 72)
    _audit(
        tmp_path / "audit.jsonl",
        [
            {"kind": "decision", "ts_ms": int(times[0]), "reasons": ["drawdown_halt:0.9"]},
            {
                "kind": "risk_action",
                "ts_ms": int(times[3]),
                "flatten_all": False,
                "reasons": ["abnormal_volatility:3.5"],
            },
            {
                "kind": "risk_action",
                "ts_ms": int(times[30]),
                "flatten_all": True,
                "reasons": ["drawdown_halt:0.1523", "daily_loss_limit:-0.0312", "abnormal_volatility:4.000"],
            },
            {
                "kind": "risk_action",
                "ts_ms": int(times[60]),
                "flatten_all": False,
                "reasons": ["drawdown_halt_resumed"],
            },
            {"kind": "risk_action", "ts_ms": int(times[70]), "flatten_all": True, "reasons": ["drawdown_stop:0.2501"]},
        ],
        packed=packed,
    )
    events = ev.risk_events(tmp_path)
    assert [(e.kind, e.value) for e in events] == [
        ("abnormal_volatility", 3.5),
        ("drawdown_halt", 0.1523),
        ("daily_loss_limit", -0.0312),
        ("abnormal_volatility", 4.0),
        ("drawdown_halt_resumed", None),
        ("drawdown_stop", 0.2501),
    ]
    assert events[1].flatten_all and not events[0].flatten_all
    line = ev.risk_timeline(events, times)
    assert (line.halts, line.stops, line.resumes, line.daily_loss_flattens) == (1, 1, 1, 1)
    assert line.halt_times_ms == (int(times[30]),) and line.resume_times_ms == (int(times[60]),)
    # halted after close 30 up to and including the resume's close (30 closes), then stopped for the last one
    assert line.halted_closes == 30 + 1 and line.halted_share == pytest.approx(31 / 72)
    # the breach is at the seventh hour of 19 May: the 17 later closes of that day are blocked
    assert line.daily_loss_blocked_closes == 17
    assert line.abnormal_volatility_closes == 2 and line.abnormal_volatility_share == pytest.approx(2 / 72)


def test_a_permanent_halt_lasts_to_the_end_and_a_quiet_run_has_no_events(tmp_path: Path) -> None:
    times = _closes("2021-05-18", 48)
    halt = [ev.RiskEvent(int(times[9]), ev.HALT, 0.15, True)]
    line = ev.risk_timeline(halt, times)
    assert line.halted_closes == 38 and line.halts == 1 and line.resumes == 0 and line.stops == 0
    assert ev.risk_events(tmp_path) == []
    quiet = ev.risk_timeline([], times)
    assert quiet.halted_share == 0.0 and quiet.halt_times_ms == () and quiet.daily_loss_blocked_closes == 0
    assert ev.risk_timeline([], []).halted_share == 0.0


def test_the_excess_records_of_exits_are_told_from_those_of_entries() -> None:
    """Defect S1 of ``docs/e71/defects/README.md``: an exit above the participation cap fills in full and is still
    logged in ``rejected_excess.jsonl``; only the record of an entry says that capacity was missing."""

    def fill(order: str, *, reduce_only: bool) -> FillRecord:
        return FillRecord(order, 0, 0, "sell", 100.0, 5.0, 500.0, 0.2, 0.1, reduce_only, False, "s/default", "AAAUSDT")

    fills = [fill("entry-1", reduce_only=False), fill("exit-1", reduce_only=True), fill("exit-2", reduce_only=True)]
    excess = [
        {"client_order_id": "entry-1", "rejected_notional_usd": "250"},
        {"client_order_id": "exit-1", "rejected_notional_usd": "99.9"},
        {"client_order_id": "exit-2", "rejected_notional_usd": "0.1"},
    ]
    assert ev.excess_breakdown(fills, excess) == {
        "records": 3,
        "exits_filled_in_full": 2,
        "entries_cut": 1,
        "notional_logged_as_rejected_on_exits_usd": pytest.approx(100.0),
    }
    assert ev.excess_breakdown(fills, [])["records"] == 0


# --------------------------------------------------------------------------------------
# a run of the carry fixture
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, RunArtifacts]:
    ds, _ = h3_fixture_set()
    out: dict[str, RunArtifacts] = {}
    for name in ("rank_carry", "market_ew"):
        bt, result = run_h3(tmp_path_factory.mktemp(name), ds, name, trial_id=f"e71-eval-{name}")
        assert result.status == "completed" and result.fills
        out[name] = RunArtifacts.load(bt.out_dir)
    return out


@pytest.mark.parametrize("name", ["rank_carry", "market_ew"])
def test_the_cost_split_ties_to_the_net_result(runs: dict[str, RunArtifacts], name: str) -> None:
    run = runs[name]
    split = ev.cost_split(run)
    net = float(run.equity[-1]) - run.initial_equity_usd
    assert split.ties and split.net_pnl_usd == pytest.approx(net, abs=1e-6)
    assert split.price_usd - split.slippage_usd - split.fees_usd - split.funding_usd == pytest.approx(net, abs=0.005)
    assert split.fees_usd == pytest.approx(float(str(run.metrics["fees_usd"])), abs=1e-4)
    assert split.funding_usd == pytest.approx(float(str(run.metrics["funding_usd"])), abs=1e-4)
    assert split.slippage_usd > 0.0 and split.slippage_usd == pytest.approx(float(run.slippage_cum[-1]), abs=1e-6)
    # the existing run metrics define the price result as the residual: the independent reconstruction agrees
    assert split.price_usd == pytest.approx(compute_run_metrics(run).gross_pnl_usd, abs=0.005)
    costs = ev.bar_costs(run)
    assert float(np.sum(costs.net)) == pytest.approx(net, abs=1e-6)
    assert float(np.sum(costs.fees)) == pytest.approx(split.fees_usd, abs=1e-4)
    assert float(np.sum(costs.funding)) == pytest.approx(split.funding_usd, abs=1e-4)
    assert float(np.sum(costs.price)) == pytest.approx(split.price_usd, abs=0.005)


def test_a_split_that_does_not_tie_is_refused(runs: dict[str, RunArtifacts]) -> None:
    run = runs["rank_carry"]
    broken = run.replace(metrics={**run.metrics, "net_pnl_usd": str(float(str(run.metrics["net_pnl_usd"])) + 1.0)})
    with pytest.raises(DecompositionError, match="does not tie"):
        ev.cost_split(broken)


def test_the_exposure_of_a_book_matches_the_runs_own_metrics(runs: dict[str, RunArtifacts]) -> None:
    run = runs["rank_carry"]
    exposure = ev.book_exposure(run)
    assert exposure.closes == run.bars
    assert exposure.gross_mean == pytest.approx(float(str(run.metrics["gross_exposure_fraction_mean"])), rel=1e-9)
    assert exposure.gross_max == pytest.approx(float(str(run.metrics["gross_exposure_fraction_max"])), rel=1e-9)
    assert exposure.long_names_mean > 0.0 and exposure.short_names_mean > 0.0, "a hedged book holds both sides"
    assert abs(exposure.net_mean) < exposure.gross_mean
    long_only = ev.book_exposure(runs["market_ew"])
    assert long_only.short_names_mean == 0.0 and long_only.net_mean == pytest.approx(long_only.gross_mean)
    # on the unit base the same notionals are divided by the unit
    unit = ev.book_exposure(run, unit_usd=1_000.0)
    assert unit.closes_with_a_position == exposure.closes_with_a_position
    assert unit.exposure_fraction == exposure.exposure_fraction and unit.gross_max > exposure.gross_max


def test_the_regime_labels_of_a_set_are_the_existing_ones(runs: dict[str, RunArtifacts]) -> None:
    run = runs["rank_carry"]
    times, labels = ev.reference_regime(run, "BTCUSDT")
    assert ev.labels_in_force(times, labels, run.close_times) == market_regime_labels(run)
    with pytest.raises(ev.EvaluationError, match="no per-bar row"):
        ev.reference_regime(run, "NOPEUSDT")


@pytest.mark.parametrize("unit_usd", [None, 1_000.0])
def test_a_run_is_evaluated_whole(runs: dict[str, RunArtifacts], unit_usd: float | None) -> None:
    run = runs["rank_carry"]
    out = ev.evaluate_run(run, unit_usd=unit_usd, reps=50)
    json.dumps(out)  # JSON-ready
    capital = unit_usd if unit_usd is not None else run.initial_equity_usd
    net = float(run.equity[-1]) - run.initial_equity_usd
    series = out["series"]
    assert isinstance(series, dict) and series["bars"] == run.bars
    assert series["kind"] == (ev.UNIT_NOTIONAL if unit_usd is not None else ev.EQUITY)
    assert out["capital_base_usd"] == capital and out["net_return"] == pytest.approx(net / capital)
    assert series["total_return"] == pytest.approx(net / capital), "both series total to the net result over the base"
    by_year = out["by_year"]
    assert isinstance(by_year, list) and sum(c["bars"] for c in by_year) == run.bars
    assert sum(c["net_pnl_usd"] for c in by_year) == pytest.approx(net, abs=1e-6)
    by_regime = out["by_regime"]
    assert isinstance(by_regime, list) and sum(c["bars"] for c in by_regime) == run.bars
    assert sum(c["net_pnl_usd"] for c in by_regime) == pytest.approx(net, abs=1e-6)
    assert sum(c["price_usd"] - c["slippage_usd"] - c["fees_usd"] - c["funding_usd"] for c in by_regime) == (
        pytest.approx(net, abs=0.005)
    )
    turnover = float(str(run.metrics["traded_notional_usd"])) / capital * 8760 / run.bars
    assert out["turnover_per_year"] == pytest.approx(turnover)
    counts = out["counts"]
    assert isinstance(counts, dict) and counts["fills"] == run.metrics["fills"] and counts["status"] == "completed"
    risk = out["risk"]
    assert isinstance(risk, dict) and risk["halts"] == run.metrics["halts"]
    boot = out["bootstrap"]
    assert isinstance(boot, dict)
    assert boot["sharpe"]["point_estimate"] == pytest.approx(series["sharpe_naive"])
    assert boot["sharpe"]["lower"] < boot["sharpe"]["upper"]
    assert boot["sharpe"]["reps"] == 50 and boot["sharpe"]["seed"] == 20261017
    assert boot["max_drawdown"]["initial_equity_usd"] == capital
    again = ev.evaluate_run(run, unit_usd=unit_usd, reps=50)
    assert again == out, "the evaluation is a deterministic function of the artifacts"
    assert "bootstrap" not in ev.evaluate_run(run, unit_usd=unit_usd, bootstrap=False)


def test_the_two_series_of_a_run_are_the_same_hours_on_two_bases(runs: dict[str, RunArtifacts]) -> None:
    run = runs["market_ew"]
    equity = ev.run_returns(run)
    unit = ev.run_returns(run, unit_usd=1_000.0)
    assert equity.tolist() == hourly_returns(run.equity, run.initial_equity_usd).tolist()
    assert float(np.sum(unit)) * 1_000.0 == pytest.approx(float(run.equity[-1]) - run.initial_equity_usd)
    assert float(np.corrcoef(unit, equity)[0, 1]) > 0.999
