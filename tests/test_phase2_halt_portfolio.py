"""E-45 Phase-2 envelope, part 5: the halt with resume, the permanent stop and the daily-loss rule on the portfolio.

E-33's engine already implements the semantics (docs/RISK_POLICY.md §3); the set loop calls ``engine.on_close`` once
per close. These tests check, on a multi-symbol fixture, that a halt flattens every position through the
``risk_flatten`` path at the next opens, that the cooldown refuses opening intents and passes reduce-only ones, that
the resume resets the reference peak and the strategy's next decision re-enters through the allocator, that the stop
is permanent, and that the daily-loss rule flattens and blocks new exposure until the next UTC day.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import PortfolioBacktest, PortfolioResult
from cts.backtest.result import read_jsonl
from cts.config.loader import RiskLimits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, day_of
from cts.core.types import Bar
from tests.carry_fixtures import carry_set
from tests.test_phase2_delisting_window import run
from tests.test_portfolio_strategy_runs import h3_test_limits

D = Decimal
H = MS_PER_HOUR


def limits(**overrides: object) -> RiskLimits:
    base = h3_test_limits()
    data: dict[str, object] = {
        k: (str(v) if isinstance(v, Decimal) else v)
        for k in RiskLimits.__slots__
        if k not in ("config_hash", "source") and (v := getattr(base, k)) is not None
    }
    data.update(overrides)
    return RiskLimits.from_mapping({"limits": data}, source="halt-test")


def _actions(bt: PortfolioBacktest, prefix: str) -> list[dict[str, object]]:
    return [
        a
        for a in read_jsonl(bt.out_dir / "audit.jsonl")
        if a["kind"] == "risk_action" and any(str(r).startswith(prefix) for r in a["reasons"])  # type: ignore[union-attr]
    ]


def _positions_at(res: PortfolioResult, close_ms: int) -> dict[str, Decimal]:
    return {
        r.symbol: r.position_quantity for r in res.per_bar if r.close_time_ms == close_ms and r.position_quantity != 0
    }


def _equity_at(res: PortfolioResult, close_ms: int) -> Decimal:
    return next(p.equity_usd for p in res.equity if p.close_time_ms == close_ms)


@pytest.fixture(scope="module")
def fixture_set() -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    return carry_set(days=110, start_day=70, hhh_end_day=110)


class TestHaltWithResume:
    def test_halt_flattens_everything_cooldown_refuses_opens_and_the_resume_re_enters(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds, _ = fixture_set
        bt, res = run(
            tmp_path,
            ds,
            "rank_carry",
            trial_id="halt",
            limits=limits(drawdown_halt_pct=0.3, drawdown_halt_cooldown_hours=24, drawdown_stop_pct=40.0),
        )
        assert res.status == "completed" and res.extra["halts"] >= 1 and not res.extra["stopped"]
        halts = _actions(bt, "drawdown_halt:")
        resumes = _actions(bt, "drawdown_halt_resumed")
        assert len(halts) == res.extra["halts"] and len(resumes) == res.extra["resumes"]
        assert len(resumes) in (len(halts), len(halts) - 1), "every halt resumes unless the run ends inside a cooldown"
        t_halt = int(str(halts[0]["ts_ms"]))
        # the halt flattens every open position through risk_flatten at this close: one reduce-only intent per name
        held = _positions_at(res, t_halt)
        flattens = [d for d in res.decisions if d.source == "risk_flatten" and d.decision_time_ms == t_halt]
        assert held and sorted(d.symbol for d in flattens) == sorted(held)
        assert all(d.approved and d.reduce_only and d.submitted for d in flattens)
        fills = {f.fill.symbol for f in res.fills if f.fill.fill_time_ms == t_halt + 1 and f.reduce_only}
        assert fills == set(held), "filled at the next opens"
        assert _positions_at(res, t_halt + H) == {}, "flat at the next close"
        # the strategy's intents of the halt close are suppressed (the flatten wins)
        assert not any(d.source == "strategy" and d.decision_time_ms == t_halt for d in res.decisions)
        # inside the cooldown: every opening intent is refused `halted:`, reduce-only ones pass, no opening fill
        t_resume = int(str(resumes[0]["ts_ms"]))
        assert t_resume == t_halt + 24 * H
        inside = [d for d in res.decisions if t_halt < d.decision_time_ms < t_resume and d.source == "strategy"]
        opens = [d for d in inside if not d.reduce_only]
        assert opens and all(not d.approved and d.reasons[0].startswith("halted:drawdown_halt") for d in opens)
        assert all(d.approved for d in inside if d.reduce_only)
        assert not any(t_halt < f.fill.fill_time_ms <= t_resume and not f.reduce_only for f in res.fills)
        assert all(_positions_at(res, t) == {} for t in range(t_halt + H, t_resume + 1, H))
        # the resume resets the reference peak to the equity at that close; the audit line says so
        resume = resumes[0]["resume"]
        assert isinstance(resume, dict)
        assert D(str(resume["reference_peak_reset_to_usd"])) == _equity_at(res, t_resume)
        assert resume["halt_until_ms"] == t_resume and resume["automatic_backtest_resume"] is True
        # the strategy's next decision (the daily decision close after the resume) re-enters through the allocator
        re_entry = [
            d
            for d in res.decisions
            if d.decision_time_ms > t_resume and d.source == "strategy" and not d.reduce_only and d.approved
        ]
        assert re_entry and (re_entry[0].decision_time_ms + 1) % MS_PER_DAY == H, "at a decision close"
        next_halt = int(str(halts[1]["ts_ms"])) if len(halts) > 1 else None
        assert next_halt is None or re_entry[0].decision_time_ms < next_halt
        plan = next(a for a in res.allocations if a["decision_time_ms"] == re_entry[0].decision_time_ms)
        assert plan["open_intents"] >= 1 and plan["in_window"]
        assert any(f.fill.fill_time_ms == re_entry[0].decision_time_ms + 1 and not f.reduce_only for f in res.fills)
        metrics = res.compute_metrics()
        assert metrics["halts"] == res.extra["halts"] and metrics["resumes"] == res.extra["resumes"]
        assert metrics["risk_flatten_decisions"] == sum(1 for d in res.decisions if d.source == "risk_flatten")
        assert metrics["halted"] == (len(resumes) < len(halts))

    def test_the_stop_is_permanent_on_the_portfolio(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds, _ = fixture_set
        bt, res = run(
            tmp_path,
            ds,
            "rank_carry",
            trial_id="stop",
            limits=limits(drawdown_halt_pct=0.3, drawdown_halt_cooldown_hours=24, drawdown_stop_pct=0.6),
        )
        assert res.status == "completed" and res.extra["stopped"] and not res.extra["halted"]
        stops = _actions(bt, "drawdown_stop:")
        assert len(stops) == 1
        t_stop = int(str(stops[0]["ts_ms"]))
        assert str(res.extra["stop_reason"]).startswith("drawdown_stop:")
        held = _positions_at(res, t_stop)
        flattens = [d for d in res.decisions if d.source == "risk_flatten" and d.decision_time_ms == t_stop]
        assert sorted(d.symbol for d in flattens) == sorted(held) and all(d.approved for d in flattens)
        later = [d for d in res.decisions if d.decision_time_ms > t_stop and not d.reduce_only]
        assert later and all(not d.approved and d.reasons[0].startswith("stopped:drawdown_stop") for d in later)
        assert all(_positions_at(res, p.close_time_ms) == {} for p in res.equity if p.close_time_ms > t_stop)
        assert not any(f.fill.fill_time_ms > t_stop + 1 for f in res.fills), "no fill after the stop's flatten"
        metrics = res.compute_metrics()
        assert metrics["stopped"] is True and metrics["halted"] is False
        assert not any(a["ts_ms"] > t_stop for a in _actions(bt, "drawdown_halt_resumed"))


class TestDailyLoss:
    def test_daily_loss_flattens_and_blocks_new_exposure_until_the_next_utc_day(
        self, tmp_path: Path, fixture_set: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds, _ = fixture_set
        bt, res = run(tmp_path, ds, "rank_carry", trial_id="daily", limits=limits(max_daily_loss_pct=0.25))
        assert res.status == "completed"
        breaches = _actions(bt, "daily_loss_limit:")
        assert breaches, "the fixture's book loses more than 0.25 % of start-of-day equity on some day"
        for breach in breaches:
            t = int(str(breach["ts_ms"]))
            held = _positions_at(res, t)
            flattens = [d for d in res.decisions if d.source == "risk_flatten" and d.decision_time_ms == t]
            assert sorted(d.symbol for d in flattens) == sorted(held) and all(d.approved for d in flattens)
            day = day_of(t)
            same_day = [
                d
                for d in res.decisions
                if d.decision_time_ms > t and day_of(d.decision_time_ms) == day and not d.reduce_only
            ]
            assert all(not d.approved and d.reasons == ("daily_loss_limit",) for d in same_day)
            assert not any(
                day_of(f.fill.fill_time_ms - 1) == day and f.fill.fill_time_ms > t + 1 and not f.reduce_only
                for f in res.fills
            ), "no new exposure for the rest of the UTC day"
        # the next UTC day re-enters at its decision close
        first = int(str(breaches[0]["ts_ms"]))
        next_day_opens = [
            d
            for d in res.decisions
            if day_of(d.decision_time_ms) > day_of(first) and d.source == "strategy" and not d.reduce_only
        ]
        assert next_day_opens and next_day_opens[0].approved
        assert res.extra["halts"] == 0 and not res.extra["halted"]
