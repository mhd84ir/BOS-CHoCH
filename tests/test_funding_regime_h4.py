"""The funding regime of docs/HYPOTHESIS_H3.md §4.2 on a run of family H4 (2026-11-04).

The momentum strategies record the universe's realised funding rate per day (``funding_per_day``, the fixed 3-day
lookback of §1.2) and ``cts.analytics.regimes.funding_regime`` reads it where a record has no carry ``signal_per_day``:
hand-built views, fake records under the document's 250-observation rule, a momentum run against a carry run on the
same fixture (the quantity is the universe's, so the labels agree decision by decision), a settlement after the
decision close, a fixture long enough for the default minimum with E5's funding rule evaluated, and the unchanged
shape of an H3 run's output (its byte identity is checked on the real campaign; this pins the dict).
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.h3 import analyze_h3_run
from cts.analytics.regimes import (
    HIGH_FUNDING,
    LOW_FUNDING,
    MEDIAN_KEYS,
    SIGNAL_PER_DAY_KEY,
    UNKNOWN,
    funding_regime,
    funding_regime_stratification,
)
from cts.backtest.splits import ROOT
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.research.campaign_h3 import H3Campaign
from cts.research.experiments import e5_regimes_h3
from cts.strategies.carry import RankCarryStrategy, funding_rate_per_day
from cts.strategies.momentum import (
    FUNDING_PER_DAY_KEY,
    FUNDING_REGIME_LOOKBACK_DAYS,
    MOMENTUM_STRATEGY_CLASSES,
    funding_regime_record,
    universe_funding_per_day,
)
from cts.strategies.portfolio import CloseView, FundingAtClose, FundingHistory
from cts.validation.gate import load_thresholds
from tests.carry_fixtures import DAY0_MS, settlements
from tests.h3_helpers import h3_fixture_set, run_h3
from tests.momentum_fixtures import momentum_bars
from tests.test_momentum_strategies import _params, view_at
from tests.test_regimes import decision_records, fake_run

H4_DOC = ROOT / "docs" / "HYPOTHESIS_H4.md"
E46_SHAPE = {"trailing_days", "min_observations", "decisions", "in_window_counts", "bars_in_force"}
Settlements = tuple[tuple[int, Decimal], ...]


def _day(day: int) -> int:
    return DAY0_MS + day * MS_PER_DAY


def _close(day: int, hour: int = 0) -> int:
    return _day(day) + (hour + 1) * MS_PER_HOUR - 1


def _with_funding(view: CloseView, histories: dict[str, FundingHistory]) -> CloseView:
    return replace(view, funding=FundingAtClose(histories, view.close_time_ms))


def _histories(bars_by: dict[str, list], rates: dict[str, Decimal], hours: int = 8) -> dict[str, FundingHistory]:
    out: dict[str, FundingHistory] = {}
    for symbol, rate in rates.items():
        s = settlements(bars_by[symbol], hours, rate)
        out[symbol] = FundingHistory(symbol, s, (hours,) * len(s))
    return out


# --------------------------------------------------------------------------------------
# the record on hand-built views
# --------------------------------------------------------------------------------------


class TestRecordOnViews:
    def test_the_lookback_is_the_frozen_carry_signals(self) -> None:
        """§4.2 reads §1.2's per-day rate: the fixed 3 days are ``rank_carry.yaml``'s ``signal.lookback_days``."""
        carry = yaml.safe_load((ROOT / "config" / "strategies" / "rank_carry.yaml").read_text(encoding="utf-8"))
        assert FUNDING_REGIME_LOOKBACK_DAYS == 3 == carry["params"]["signal"]["lookback_days"]
        assert MEDIAN_KEYS == (SIGNAL_PER_DAY_KEY, FUNDING_PER_DAY_KEY) == ("signal_per_day", "funding_per_day")
        assert RankCarryStrategy.signal_record_key == SIGNAL_PER_DAY_KEY

    def test_carrys_per_day_rate_at_three_days_in_name_order(self) -> None:
        bars_by = momentum_bars()
        rates = {"UPUSDT": Decimal("0.0010"), "DNUSDT": Decimal("-0.0008"), "MIDUSDT": Decimal("0.0003")}
        histories = _histories(bars_by, rates)
        # one more name whose last settlement lies before the window, and a universe name without any history
        early = settlements(bars_by["FLATUSDT"][: 24 * 60], 8, Decimal("0.0005"))
        histories["FLATUSDT"] = FundingHistory("FLATUSDT", early, (8,) * len(early))
        view = _with_funding(view_at(bars_by, 70), histories)
        universe = ["UPUSDT", "MIDUSDT", "FLATUSDT", "DNUSDT", "NOHISTUSDT"]
        out = universe_funding_per_day(view, universe)
        assert list(out) == ["DNUSDT", "MIDUSDT", "UPUSDT"], (
            "name order; no settlement in the window / no history → no entry"
        )
        for symbol, value in out.items():
            expected, count = funding_rate_per_day(
                histories[symbol].known_at(view.close_time_ms), view.close_time_ms, 3 * MS_PER_DAY
            )
            assert value == expected and count == 9, "nine 8 h settlements in (close − 3 d, close]"
        assert out["UPUSDT"] == Decimal("0.0010") * 9 * MS_PER_DAY / Decimal(9 * 8 * MS_PER_HOUR)
        record = funding_regime_record(view, universe)
        assert record == {FUNDING_PER_DAY_KEY: {s: str(v) for s, v in out.items()}}
        assert universe_funding_per_day(view, universe, lookback_days=1)["UPUSDT"] == out["UPUSDT"], "a constant rate"
        assert universe_funding_per_day(view_at(bars_by, 70), universe) == {}, "a view without funding: no entries"

    def test_a_settlement_after_the_decision_close_is_unreachable(self) -> None:
        bars_by = momentum_bars()
        base = _histories(bars_by, {"UPUSDT": Decimal("0.0010")})
        times = [t for t, _ in settlements(bars_by["UPUSDT"], 8, Decimal(0))]
        after = next(t for t in times if t > _close(70))  # day 70, 08:00:00.005: after the 00:59:59.999 close
        before = max(t for t in times if t <= _close(70))  # day 70, 00:00:00.005: known at the close
        changed = {
            "UPUSDT": FundingHistory(
                "UPUSDT",
                tuple(
                    (t, Decimal("0.0090") if t == after else r)
                    for t, r in zip(times, [Decimal("0.0010")] * len(times), strict=True)
                ),
                (8,) * len(times),
            )
        }
        at_close = universe_funding_per_day(_with_funding(view_at(bars_by, 70), base), ["UPUSDT"])
        at_close_changed = universe_funding_per_day(_with_funding(view_at(bars_by, 70), changed), ["UPUSDT"])
        assert at_close == at_close_changed, "the 08:00 settlement is after the close: nothing changes at the close"
        later = universe_funding_per_day(_with_funding(view_at(bars_by, 70, hour=8), changed), ["UPUSDT"])
        assert later != at_close, "at the 08:59 close the changed settlement is known"
        assert before < _close(70) < after

    @pytest.mark.parametrize("name", sorted(MOMENTUM_STRATEGY_CLASSES))
    def test_every_momentum_strategy_records_it_and_carry_does_not(self, name: str) -> None:
        bars_by = momentum_bars()
        rates = {s: Decimal("0.0002") * (i + 1) for i, s in enumerate(sorted(bars_by))}
        view = _with_funding(view_at(bars_by, 70), _histories(bars_by, rates))
        legs = {"entry_quantile": 0.4, "exit_quantile": 0.5 if name.endswith("buffered") else 0.4}
        strat = MOMENTUM_STRATEGY_CLASSES[name]("default", _params(legs=legs))
        assert strat.on_close(view) is not None
        record = strat.decision_record()
        universe = list(record["universe"])  # type: ignore[arg-type]
        assert record[FUNDING_PER_DAY_KEY] == funding_regime_record(view, universe)[FUNDING_PER_DAY_KEY]
        assert list(record[FUNDING_PER_DAY_KEY]) == sorted(universe)  # type: ignore[arg-type]
        assert SIGNAL_PER_DAY_KEY not in record and "trailing_return" in record
        carry = RankCarryStrategy("default", {**_params(), "signal": {"lookback_days": 3}})
        assert carry.on_close(view) is not None
        carry_record = carry.decision_record()
        assert FUNDING_PER_DAY_KEY not in carry_record and SIGNAL_PER_DAY_KEY in carry_record, (
            "carry's record is untouched"
        )
        # the same quantity over the same names, in another order (carry's is rank order)
        assert dict(sorted(carry_record[SIGNAL_PER_DAY_KEY].items())) == record[FUNDING_PER_DAY_KEY]  # type: ignore[attr-defined]


# --------------------------------------------------------------------------------------
# fake records: the fallback under the document's rule
# --------------------------------------------------------------------------------------


def _momentum_records(medians: list[float | None]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for rec in decision_records(medians):
        if SIGNAL_PER_DAY_KEY in rec:
            rec[FUNDING_PER_DAY_KEY] = rec.pop(SIGNAL_PER_DAY_KEY)
        out.append(rec)
    return out


class TestFakeRecords:
    def test_funding_per_day_labels_exactly_as_signal_per_day_does(self) -> None:
        medians: list[float | None] = [float(i % 10) for i in range(300)]
        closes = [_close(0) + h * MS_PER_HOUR for h in range(300 * 24)]
        carry = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=decision_records(medians)))
        momentum = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=_momentum_records(medians)))
        assert [d.to_dict() for d in momentum.decisions] == [d.to_dict() for d in carry.decisions]
        assert momentum.labels_in_force == carry.labels_in_force
        assert [d.label for d in momentum.decisions[:250]] == [UNKNOWN] * 250
        assert {d.label for d in momentum.decisions[250:]} == {HIGH_FUNDING, LOW_FUNDING}
        assert momentum.median_key == FUNDING_PER_DAY_KEY and carry.median_key == SIGNAL_PER_DAY_KEY
        m, c = momentum.to_dict(), carry.to_dict()
        assert m.pop("median_key") == FUNDING_PER_DAY_KEY and m == c, "the dict differs by that one key only"
        assert set(c) == E46_SHAPE

    def test_precedence_and_the_mixed_case(self) -> None:
        both = decision_records([1.0, 2.0, 3.0])
        for rec in both:
            rec[FUNDING_PER_DAY_KEY] = {"A": "99", "B": "99", "C": "99"}
        closes = [_close(0) + h * MS_PER_HOUR for h in range(3 * 24)]
        fr = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=both))
        assert [d.universe_median_signal_per_day for d in fr.decisions] == [1.0, 2.0, 3.0], "signal_per_day wins"
        assert fr.median_key == SIGNAL_PER_DAY_KEY
        mixed = decision_records([1.0, 2.0]) + _momentum_records([None, None, 5.0])[2:]
        fr = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=mixed))
        assert fr.median_key == "funding_per_day+signal_per_day" and fr.to_dict()["median_key"] == fr.median_key
        empty = funding_regime(fake_run(closes, [10_000.0] * len(closes), allocations=decision_records([None] * 3)))
        assert empty.median_key == SIGNAL_PER_DAY_KEY and "median_key" not in empty.to_dict(), "no observation: H3's"
        nothing = funding_regime(fake_run(closes, [10_000.0] * len(closes)))
        assert nothing.median_key == SIGNAL_PER_DAY_KEY and set(nothing.to_dict()) == E46_SHAPE


# --------------------------------------------------------------------------------------
# the fixture: a momentum run against a carry run on the same data
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def fixture_runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, RunArtifacts, RunArtifacts]:
    root = tmp_path_factory.mktemp("t8")
    ds, _ = h3_fixture_set()
    carry, _ = run_h3(root, ds, "rank_carry", trial_id="t8-carry")
    momentum, _ = run_h3(root, ds, "rank_momentum", trial_id="t8-momentum", hypothesis_id="H4-dev")
    return root, RunArtifacts.load(carry.out_dir), RunArtifacts.load(momentum.out_dir)


class TestOnTheFixture:
    def test_the_record_is_the_universes_quantity(self, fixture_runs: tuple[Path, RunArtifacts, RunArtifacts]) -> None:
        _root, carry, momentum = fixture_runs
        assert len(carry.allocations) == len(momentum.allocations) > 100, "one record per day, warm-up included"
        for c, m in zip(carry.allocations, momentum.allocations, strict=True):
            assert c["decision_time_ms"] == m["decision_time_ms"] and c["universe"] == m["universe"]
            assert SIGNAL_PER_DAY_KEY not in m and FUNDING_PER_DAY_KEY not in c
            values = m[FUNDING_PER_DAY_KEY]
            assert isinstance(values, dict) and list(values) == sorted(values)
            assert values == dict(sorted(c[SIGNAL_PER_DAY_KEY].items())), "the same Decimal strings over the same names"
            assert all(Decimal(v).is_finite() for v in values.values())

    def test_labels_and_medians_equal_carrys(self, fixture_runs: tuple[Path, RunArtifacts, RunArtifacts]) -> None:
        _root, carry, momentum = fixture_runs
        fc = funding_regime(carry, min_observations=5)
        fm = funding_regime(momentum, min_observations=5)
        assert [d.to_dict() for d in fm.decisions] == [d.to_dict() for d in fc.decisions]
        assert fm.labels_in_force == fc.labels_in_force
        assert fm.median_key == FUNDING_PER_DAY_KEY and fc.median_key == SIGNAL_PER_DAY_KEY
        labelled = [d for d in fm.decisions if d.label != UNKNOWN]
        assert labelled and all(d.label == UNKNOWN for d in fm.decisions if d.trailing_observations < 5)
        assert all(
            d.label != UNKNOWN
            for d in fm.decisions
            if d.trailing_observations >= 5 and d.universe_median_signal_per_day is not None
        )
        assert fm.counts()[UNKNOWN] == 0 and sum(fm.counts().values()) == len(fm.in_window) == 40
        strat = funding_regime_stratification(momentum, fm)
        assert sum(s.pnl_usd for s in strat.strata) == pytest.approx(strat.total_pnl_usd)
        # under the document's minimum the fixture is too short — for both families alike
        assert (
            funding_regime(momentum).counts()[UNKNOWN] == len(fm.in_window) == funding_regime(carry).counts()[UNKNOWN]
        )

    def test_a_settlement_after_the_decision_close_changes_no_record_up_to_it(
        self, fixture_runs: tuple[Path, RunArtifacts, RunArtifacts]
    ) -> None:
        root, _carry, momentum = fixture_runs
        day = 80
        close = _close(day)
        touched: list[int] = []

        def hook(symbol: str, s: Settlements) -> Settlements:
            if symbol != "CCCUSDT":
                return s
            # CCCUSDT settles every 8 h: the 08:00 settlement of day 80 is after the 00:59:59.999 decision close
            target = next(t for t, _ in s if close < t < _day(day + 1))
            touched.append(target)
            return tuple((t, Decimal("0.0008") if t == target else r) for t, r in s)

        ds, _ = h3_fixture_set(funding_hook=hook)
        assert touched == [_day(day) + 8 * MS_PER_HOUR + 5]
        bt, _ = run_h3(root, ds, "rank_momentum", trial_id="t8-causal", hypothesis_id="H4-dev")
        other = RunArtifacts.load(bt.out_dir)
        upto = [a for a in momentum.allocations if a["decision_time_ms"] <= close]
        other_upto = [a for a in other.allocations if a["decision_time_ms"] <= close]
        assert upto == other_upto and upto[-1]["decision_time_ms"] == close, "every record through day 80 is identical"
        nxt = next(a for a in momentum.allocations if a["decision_time_ms"] > close)
        other_nxt = next(a for a in other.allocations if a["decision_time_ms"] > close)
        assert nxt[FUNDING_PER_DAY_KEY]["CCCUSDT"] != other_nxt[FUNDING_PER_DAY_KEY]["CCCUSDT"], "day 81 sees it"
        assert nxt["trailing_return"] == other_nxt["trailing_return"], "the price signal does not read funding"

    def test_an_h3_runs_output_keeps_e46s_shape(self, fixture_runs: tuple[Path, RunArtifacts, RunArtifacts]) -> None:
        _root, carry, _momentum = fixture_runs
        h = analyze_h3_run(carry, funding_min_observations=5, bootstrap=False)
        out = h.to_dict()["funding_regime"]
        assert isinstance(out, dict) and set(out) == E46_SHAPE and "median_key" not in json.dumps(out)
        assert {k for d in out["decisions"] for k in d} == {  # type: ignore[attr-defined]
            "day_start_ms",
            "decision_time_ms",
            "in_window",
            "universe_median_signal_per_day",
            "trailing_observations",
            "trailing_median",
            "label",
        }


# --------------------------------------------------------------------------------------
# a fixture long enough for the document's 250 observations
# --------------------------------------------------------------------------------------

STEP_DAY = 262  # from here every settlement pays 0.005: the universe's funding level jumps
LONG_DAYS = 272


def _step(_symbol: str, s: Settlements) -> Settlements:
    return tuple((t, Decimal("0.005") if t >= _day(STEP_DAY) else r) for t, r in s)


@pytest.fixture(scope="module")
def long_run(tmp_path_factory: pytest.TempPathFactory) -> RunArtifacts:
    root = tmp_path_factory.mktemp("t8long")
    ds, _ = h3_fixture_set(days=LONG_DAYS, funding_hook=_step)
    bt, _ = run_h3(root, ds, "rank_momentum", trial_id="t8-long", hypothesis_id="H4-dev")
    return RunArtifacts.load(bt.out_dir)


class TestOnTheLongFixture:
    def test_unknown_only_while_fewer_than_250_observations_and_both_labels(self, long_run: RunArtifacts) -> None:
        fr = funding_regime(long_run)
        assert fr.min_observations == 250 and fr.trailing_days == 365 and fr.median_key == FUNDING_PER_DAY_KEY
        days = {(d.day_start_ms - DAY0_MS) // MS_PER_DAY: d for d in fr.decisions}
        assert all((d.label == UNKNOWN) == (d.trailing_observations < 250) for d in fr.decisions)
        first = min(day for day, d in days.items() if d.label != UNKNOWN)
        assert days[first].trailing_observations == 250 and days[first - 1].trailing_observations == 249
        assert first < STEP_DAY < LONG_DAYS - 1
        assert {days[day].label for day in range(first, STEP_DAY)} == {LOW_FUNDING}, "a level equal to its past"
        assert {days[day].label for day in range(STEP_DAY + 3, LONG_DAYS)} == {HIGH_FUNDING}, (
            "the jump, fully in the window"
        )
        counts = fr.counts()
        assert counts[HIGH_FUNDING] > 0 and counts[LOW_FUNDING] > 0 and counts[UNKNOWN] > 0
        assert sum(counts.values()) == len(fr.in_window)
        bars = fr.to_dict()["bars_in_force"]
        assert isinstance(bars, dict) and bars[HIGH_FUNDING] > 0 and bars[LOW_FUNDING] > 0

    def test_e5_and_t8s_second_family_are_evaluated(self, long_run: RunArtifacts) -> None:
        h = analyze_h3_run(long_run, bootstrap=False)
        assert h.funding_regime.median_key == FUNDING_PER_DAY_KEY
        assert h.to_dict()["funding_regime"]["median_key"] == FUNDING_PER_DAY_KEY  # type: ignore[index]
        assert {s.key for s in h.funding_strata.strata} == {HIGH_FUNDING, LOW_FUNDING, UNKNOWN}
        sharpes = H3Campaign._funding_sharpes(h)
        assert sharpes is not None and set(sharpes) == {HIGH_FUNDING, LOW_FUNDING}, "T8's second family has its inputs"
        thresholds = load_thresholds(H4_DOC)
        r = e5_regimes_h3("rank_momentum", h, thresholds, thresholds.kill_levels)
        assert r.id == "E5" and not any("funding regimes" in note for note in r.values["not_evaluable"])
        assert set(r.values["funding_sharpe_by_regime"]) == {HIGH_FUNDING, LOW_FUNDING}
        assert r.values["funding_regime_counts"] == h.funding_regime.counts()
        assert r.status in ("pass", "kill"), "evaluated (the fixture has one calendar year: the years rule may kill)"
