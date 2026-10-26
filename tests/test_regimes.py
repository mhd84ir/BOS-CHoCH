"""E-46: the funding regime (§4.2), the market regime of a set (§4.1), the calendar years (§4.3), the label slices."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import PerBarRecord, RunArtifacts
from cts.analytics.regimes import (
    HIGH_FUNDING,
    LOW_FUNDING,
    UNKNOWN,
    calendar_years,
    funding_regime,
    funding_regime_stratification,
    market_regime_labels,
    market_regime_stratification,
)
from cts.analytics.stratified import stratify_series
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from tests.h3_helpers import h3_fixture_set, run_h3

DAY0 = 1_577_836_800_000  # 2020-01-01


def fake_run(
    close_times: list[int],
    equity: list[float],
    *,
    allocations: list[dict[str, object]] | None = None,
    per_bar: list[PerBarRecord] | None = None,
    symbol_set: bool = True,
) -> RunArtifacts:
    n = len(close_times)
    return RunArtifacts(
        path=Path("."),
        trial_id="fake",
        initial_equity_usd=10_000.0,
        close_times=np.array(close_times, dtype=np.int64),
        equity=np.array(equity, dtype=np.float64),
        cash=np.zeros(n),
        fees_cum=np.zeros(n),
        funding_cum=np.zeros(n),
        realized_cum=np.zeros(n),
        unrealized=np.zeros(n),
        per_bar=per_bar or [],
        fills=[],
        funding=[],
        metrics={"run_kind": "symbol_set"} if symbol_set else {},
        config={},
        allocations=allocations or [],
    )


def decision_records(
    medians: list[float | None], *, first_day: int = 0, in_window_from: int = 0
) -> list[dict[str, object]]:
    """One decision per day at the 00:00–01:00 close with ``signal_per_day`` whose median is ``medians[i]``."""
    out: list[dict[str, object]] = []
    for i, m in enumerate(medians):
        day_ms = DAY0 + (first_day + i) * MS_PER_DAY
        rec: dict[str, object] = {
            "day_start_ms": day_ms,
            "decision_time_ms": day_ms + MS_PER_HOUR - 1,
            "in_window": i >= in_window_from,
        }
        if m is not None:
            rec["signal_per_day"] = {"A": str(m - 1.0), "B": str(m), "C": str(m + 1.0)}  # median m
        out.append(rec)
    return out


class TestFundingRegime:
    def test_labels_need_250_observations_and_compare_with_the_trailing_median(self) -> None:
        medians: list[float | None] = [float(i % 10) for i in range(300)]  # 0 … 9 repeating
        closes = [DAY0 + h * MS_PER_HOUR + MS_PER_HOUR - 1 for h in range(300 * 24)]
        run = fake_run(closes, [10_000.0] * len(closes), allocations=decision_records(medians))
        fr = funding_regime(run)
        assert [d.label for d in fr.decisions[:250]] == [UNKNOWN] * 250, (
            "fewer than 250 observations in (d − 365, d − 1]"
        )
        d250 = fr.decisions[250]
        assert d250.trailing_observations == 250 and d250.trailing_median == pytest.approx(4.5)
        assert d250.universe_median_signal_per_day == 0.0 and d250.label == LOW_FUNDING
        for d in fr.decisions[250:]:
            assert d.label == (HIGH_FUNDING if d.universe_median_signal_per_day > d.trailing_median else LOW_FUNDING)  # type: ignore[operator]
        assert {d.label for d in fr.decisions[250:]} == {HIGH_FUNDING, LOW_FUNDING}

    def test_the_trailing_window_is_365_calendar_days_and_a_day_without_ranked_names_is_no_observation(self) -> None:
        medians: list[float | None] = [1.0] * 400 + [None] * 3 + [5.0] * 10
        closes = [DAY0 + h * MS_PER_HOUR + MS_PER_HOUR - 1 for h in range(413 * 24)]
        fr = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=decision_records(medians)))
        # the document's interval (d − 365, d − 1] holds the 364 calendar days d − 364 … d − 1 (its phrase "the trailing
        # 365 calendar days" and the interval differ by one day; the interval is implemented and the freeze decides)
        assert fr.decisions[399].trailing_observations == 364
        assert fr.decisions[400].label == UNKNOWN and fr.decisions[400].universe_median_signal_per_day is None
        assert fr.decisions[403].trailing_observations == 361, "the three empty days are not observations"
        assert fr.decisions[403].label == HIGH_FUNDING

    def test_causal_and_in_force_from_the_fills_to_the_next_decision(self) -> None:
        medians: list[float | None] = [float(i % 10) for i in range(260)]
        closes = [DAY0 + h * MS_PER_HOUR + MS_PER_HOUR - 1 for h in range(260 * 24)]
        base = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=decision_records(medians)))
        shuffled = medians[:255] + [99.0] * 5
        later = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=decision_records(shuffled)))
        assert [d.label for d in base.decisions[:255]] == [d.label for d in later.decisions[:255]]
        # the label of decision d (close at 00:59:59.999 of day d) is in force from the next close through the next
        # decision close: 24 closes per label, none before the first labelled decision
        labels = base.labels_in_force
        assert len(labels) == len(closes)
        first = next(i for i, d in enumerate(base.decisions) if d.label != UNKNOWN)
        start = first * 24 + 1
        assert set(labels[:start]) == {UNKNOWN}
        assert list(labels[start : start + 24]) == [base.decisions[first].label] * 24
        assert labels[start + 24] == base.decisions[first + 1].label

    def test_on_the_fixture_with_a_short_minimum(self, tmp_path: Path) -> None:
        ds, _ = h3_fixture_set()
        bt, res = run_h3(tmp_path, ds, "rank_carry", trial_id="fr")
        run = RunArtifacts.load(bt.out_dir)
        fr = funding_regime(run, min_observations=5)
        assert fr.counts()[UNKNOWN] < len(fr.in_window) and set(fr.counts()) == {HIGH_FUNDING, LOW_FUNDING, UNKNOWN}
        strat = funding_regime_stratification(run, fr)
        assert sum(s.pnl_usd for s in strat.strata) == pytest.approx(strat.total_pnl_usd)
        assert strat.total_pnl_usd == pytest.approx(float(run.equity[-1]) - run.initial_equity_usd)
        default = funding_regime(run)
        assert default.counts()[UNKNOWN] == len(default.in_window), (
            "250 observations need a longer history than the fixture"
        )
        d = fr.to_dict()
        assert d["min_observations"] == 5 and len(d["decisions"]) == len(run.allocations)  # type: ignore[arg-type]


class TestMarketRegimeOfASet:
    def test_reference_label_in_force_at_the_previous_close(self) -> None:
        closes = [DAY0 + h * MS_PER_HOUR + MS_PER_HOUR - 1 for h in range(6)]
        btc = ["UNKNOWN", "BULL_LOW_VOL", "BULL_LOW_VOL", None, "BEAR_HIGH_VOL", "SIDEWAYS"]  # None: no BTC bar
        rows = []
        for t, label in zip(closes, btc, strict=True):
            rows.append(PerBarRecord(t, "ALTUSDT", "s", "BULL_HIGH_VOL", "none", 1.0, 1.0, 1.0))
            if label is not None:
                rows.append(PerBarRecord(t, "BTCUSDT", "s", label, "none", 0.0, 1.0, 1.0))
        run = fake_run(closes, [10_000, 10_010, 10_030, 10_025, 10_040, 10_040], per_bar=rows)
        assert market_regime_labels(run) == [
            "UNKNOWN",
            "UNKNOWN",
            "BULL_LOW_VOL",
            "BULL_LOW_VOL",
            "BULL_LOW_VOL",
            "BEAR_HIGH_VOL",
        ]
        strat = market_regime_stratification(run)
        assert strat.dimension == "market_regime" and sum(s.pnl_usd for s in strat.strata) == pytest.approx(40.0)
        assert strat.get("BULL_LOW_VOL").pnl_usd == pytest.approx(30.0)  # type: ignore[union-attr]
        single = fake_run(closes, [10_000] * 6, per_bar=[r for r in rows if r.symbol == "ALTUSDT"], symbol_set=False)
        assert set(market_regime_labels(single)) == {"BULL_HIGH_VOL"}, "a single-symbol run uses its own column"

    def test_on_the_fixture_the_reference_is_warm(self, tmp_path: Path) -> None:
        ds, _ = h3_fixture_set()
        bt, _ = run_h3(tmp_path, ds, "rank_carry", trial_id="mr")
        run = RunArtifacts.load(bt.out_dir)
        labels = market_regime_labels(run)
        assert len(labels) == run.bars and set(labels) - {UNKNOWN}, (
            "BTCUSDT lists early enough for labels in the window"
        )
        strat = market_regime_stratification(run)
        assert sum(s.pnl_usd for s in strat.strata) == pytest.approx(strat.total_pnl_usd)


class TestCalendarYears:
    def test_pnl_and_sharpe_per_year(self) -> None:
        start = 1_609_459_200_000 - 3 * MS_PER_HOUR  # three closes in 2020, then 2021
        closes = [start + h * MS_PER_HOUR + MS_PER_HOUR - 1 for h in range(8)]
        equity = [10_010.0, 10_020.0, 10_005.0, 10_015.0, 10_040.0, 10_030.0, 10_050.0, 10_060.0]
        cy = calendar_years(fake_run(closes, equity))
        assert (
            cy.years == 2
            and cy.net_pnl_by_year["2020"] == pytest.approx(5.0)
            and cy.net_pnl_by_year["2021"] == pytest.approx(55.0)
        )
        assert (
            cy.positive_years == 2
            and set(cy.sharpe_by_year) == {"2020", "2021"}
            and cy.bars_by_year == {"2020": 3, "2021": 5}
        )
        losing = calendar_years(fake_run(closes, [10_010.0, 10_020.0, 9_990.0] + [9_990.0] * 5))
        assert losing.positive_years == 0 and losing.net_pnl_by_year["2021"] == 0.0


def test_stratify_series_checks_the_lengths() -> None:
    with pytest.raises(ValueError, match="labels"):
        stratify_series([1.0, 2.0], 1.0, ["a"], "x")
    s = stratify_series([10_010.0, 10_000.0, 10_020.0], 10_000.0, ["a", "b", "a"], "x")
    assert s.get("a").pnl_usd == pytest.approx(30.0) and s.get("b").pnl_usd == pytest.approx(-10.0)  # type: ignore[union-attr]
    assert math.isfinite(s.get("a").sharpe)  # type: ignore[union-attr]
