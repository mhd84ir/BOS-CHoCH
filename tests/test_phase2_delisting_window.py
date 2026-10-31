"""E-45 Phase-2 envelope, part 3: the causal delisting window of docs/HYPOTHESIS_H3.md §7.6.

The monitor fires on a missing settlement, a zero-volume day and a stale bar, and ends when a settlement and a traded
bar reappear; on the set harness a position held inside the window is closed reduce-only at the next available open
(a relist gap is no longer carried through), the name leaves its leg, every entry and exit is recorded with its
trigger, and without the keys (phase1 limits) nothing of this exists.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import SET_RESULT_FILES, PortfolioBacktest, PortfolioResult, PortfolioRunSpec
from cts.backtest.result import read_jsonl
from cts.config.loader import RiskLimits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import ZERO, Bar
from cts.execution.sim import SimConfig
from cts.risk.delisting import (
    TRIGGER_MISSING_SETTLEMENT,
    TRIGGER_STALE_BAR,
    TRIGGER_ZERO_VOLUME,
    DelistingMonitorError,
    DelistingWindowMonitor,
    SymbolObservation,
)
from cts.validation.registry import TrialRegistry
from tests.carry_fixtures import CARRY_SYMBOLS, DAY0_MS, carry_set, market
from tests.portfolio_helpers import write_registry
from tests.test_portfolio_strategy_runs import h3_test_limits, strategy_config

D = Decimal
H = MS_PER_HOUR


def window_limits() -> RiskLimits:
    base = h3_test_limits()
    data: dict[str, object] = {
        k: (str(v) if isinstance(v, Decimal) else v)
        for k in RiskLimits.__slots__
        if k not in ("config_hash", "source") and (v := getattr(base, k)) is not None
    }
    data["delisting_missing_settlement_intervals"] = 2
    data["delisting_zero_volume_bars"] = 24
    return RiskLimits.from_mapping({"limits": data}, source="window-test")


def run(
    tmp_path: Path, ds: MarketDataSet, name: str, *, trial_id: str, limits: RiskLimits
) -> tuple[PortfolioBacktest, PortfolioResult]:
    registry = write_registry(
        tmp_path / "registry.csv", {s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()}
    )
    spec = PortfolioRunSpec(
        strategy_config=strategy_config(name),
        risk_limits=limits,
        sim_config=SimConfig(initial_equity_usd=D(10_000)),
        symbols=ds.symbols,
        interval="1h",
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        split="synthetic",
        warmup_bars=ds.warmup_bars,
        purpose="test",
        trial_id=trial_id,
        registry=registry,
    )
    with TrialRegistry(tmp_path / "trials.db") as trials:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path / "art", registry=trials, keep_per_bar=True)
        return bt, bt.run()


def _rebuild(
    ds: MarketDataSet, replacements: dict[str, tuple[list[Bar], tuple[tuple[int, Decimal], ...]]]
) -> MarketDataSet:
    datas = []
    for s, md in ds.data.items():
        if s in replacements:
            bars, funding = replacements[s]
            hours = next(h for sym, _, _, h, _ in CARRY_SYMBOLS if sym == s)
            datas.append(market(bars, funding, declared_hours=hours))
        else:
            datas.append(md)
    return MarketDataSet.from_market_data(
        datas,
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        warmup_bars=ds.warmup_bars,
        listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
    )


def _zero(bar: Bar) -> Bar:
    return Bar(
        bar.open_time_ms,
        bar.close_time_ms,
        bar.symbol,
        bar.close,
        bar.close,
        bar.close,
        bar.close,
        ZERO,
        ZERO,
        0,
        quality_flag="zero_volume",
    )


def _day_close(day: int, hour: int = 0) -> int:
    """The close of the bar that opened at ``hour`` on fixture day ``day``."""
    return DAY0_MS + day * MS_PER_DAY + (hour + 1) * H - 1


class TestMonitor:
    def _monitor(self) -> DelistingWindowMonitor:
        return DelistingWindowMonitor(
            missing_settlement_intervals=2, zero_volume_bars=24, stale_bar_intervals=2, interval_ms=H
        )

    def _obs(
        self, close: int, *, bar_age_h: int = 0, zero_run: int = 0, settle_age_h: int | None = 4, interval_h: int = 8
    ) -> SymbolObservation:
        return SymbolObservation(
            "AAAUSDT",
            close,
            close - bar_age_h * H,
            zero_run,
            None if settle_age_h is None else close - settle_age_h * H,
            interval_h * H,
        )

    def test_each_trigger_opens_the_window_and_the_window_closes_when_all_clear(self) -> None:
        m = self._monitor()
        t = DAY0_MS + H - 1
        assert m.observe(self._obs(t)) is None and not m.in_window("AAAUSDT")
        # (a): a settlement older than 2 × 8 h; exactly 16 h is not yet "older"
        assert m.observe(self._obs(t, settle_age_h=16)) is None
        enter = m.observe(self._obs(t + H, settle_age_h=17))
        assert enter is not None and enter.event == "enter" and enter.triggers == (TRIGGER_MISSING_SETTLEMENT,)
        assert m.trigger("AAAUSDT") == TRIGGER_MISSING_SETTLEMENT and m.active() == frozenset({"AAAUSDT"})
        assert m.observe(self._obs(t + 2 * H, settle_age_h=18)) is None, "still inside: no transition"
        leave = m.observe(self._obs(t + 3 * H, settle_age_h=1))
        assert leave is not None and leave.event == "exit" and leave.entered_ms == t + H
        assert leave.triggers == (TRIGGER_MISSING_SETTLEMENT,) and m.active() == frozenset()
        # (b): 24 zero-volume bars; 23 are not enough
        assert m.observe(self._obs(t + 4 * H, zero_run=23)) is None
        enter = m.observe(self._obs(t + 5 * H, zero_run=24))
        assert enter is not None and enter.triggers == (TRIGGER_ZERO_VOLUME,)
        assert m.observe(self._obs(t + 6 * H, zero_run=0)) is not None
        # (c): the last bar older than 2 intervals; 2 h is not yet stale
        assert m.observe(self._obs(t + 7 * H, bar_age_h=2)) is None
        enter = m.observe(self._obs(t + 8 * H, bar_age_h=3))
        assert enter is not None and enter.triggers == (TRIGGER_STALE_BAR,)
        # a 4 h schedule: 9 h is older than 2 × 4 h; several triggers are all recorded
        both = self._monitor()
        enter = both.observe(self._obs(t, settle_age_h=9, interval_h=4, zero_run=30))
        assert enter is not None and enter.triggers == (TRIGGER_MISSING_SETTLEMENT, TRIGGER_ZERO_VOLUME)
        assert both.trigger("AAAUSDT") == TRIGGER_MISSING_SETTLEMENT
        # no settlement known yet (a new listing): (a) cannot fire
        fresh = self._monitor()
        assert fresh.observe(self._obs(t, settle_age_h=None)) is None
        assert m.entries == 3 and m.exits == 2 and len(m.transitions) == 5

    def test_validation_and_state_round_trip(self) -> None:
        with pytest.raises(DelistingMonitorError):
            DelistingWindowMonitor(
                missing_settlement_intervals=0, zero_volume_bars=24, stale_bar_intervals=2, interval_ms=H
            )
        t = DAY0_MS + H - 1
        with pytest.raises(DelistingMonitorError, match="look-ahead"):
            SymbolObservation("A", t, t + 1, 0, None, None)
        with pytest.raises(DelistingMonitorError, match="look-ahead"):
            SymbolObservation("A", t, t, 0, t + 1, 8 * H)
        m = self._monitor()
        m.observe(self._obs(t, settle_age_h=20))
        m.observe(SymbolObservation("BBBUSDT", t, t, 0, t - H, 8 * H))
        twin = self._monitor()
        twin.load_state(m.state_dict())
        assert twin.state_dict() == m.state_dict() and twin.active() == frozenset({"AAAUSDT"})
        assert twin.observe(self._obs(t + H, settle_age_h=1)) == m.observe(self._obs(t + H, settle_age_h=1))
        other = DelistingWindowMonitor(
            missing_settlement_intervals=3, zero_volume_bars=24, stale_bar_intervals=2, interval_ms=H
        )
        with pytest.raises(DelistingMonitorError):
            other.load_state(m.state_dict())


@pytest.fixture(scope="module")
def base() -> tuple[MarketDataSet, dict[str, list[Bar]]]:
    return carry_set(days=100, start_day=70, hhh_end_day=100)


class TestHarnessMissingSettlement:
    GAP_FROM, GAP_TO = 80, 84  # CCC's settlements are missing on days 80 … 83 while its bars continue

    def _set(self, base: tuple[MarketDataSet, dict[str, list[Bar]]]) -> MarketDataSet:
        ds, bars = base
        ccc = bars["CCCUSDT"]
        lo, hi = DAY0_MS + self.GAP_FROM * MS_PER_DAY, DAY0_MS + self.GAP_TO * MS_PER_DAY
        funding = tuple((t, r) for t, r in ds.data["CCCUSDT"].funding if not (lo <= t < hi))
        return _rebuild(ds, {"CCCUSDT": (ccc, funding)})

    def test_window_opens_closes_the_position_reduce_only_and_the_name_leaves_its_leg(
        self, tmp_path: Path, base: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds = self._set(base)
        bt, res = run(tmp_path, ds, "rank_carry", trial_id="missing", limits=window_limits())
        assert res.status == "completed"
        entries = [w for w in res.delisting_windows if w["event"] == "enter"]
        exits = [w for w in res.delisting_windows if w["event"] == "exit"]
        assert [w["symbol"] for w in entries] == ["CCCUSDT"] and [w["symbol"] for w in exits] == ["CCCUSDT"]
        (enter,), (leave,) = entries, exits
        # the last settlement before the hole is the 16:00 one of day 79: at the 08:59:59.999 close of day 80 it is
        # 16 h 59 min old, older than 2 × 8 h, so that close opens the window (the 07:59:59.999 close did not)
        assert enter["triggers"] == [TRIGGER_MISSING_SETTLEMENT] and enter["close_ms"] == _day_close(80, 8)
        assert enter["in_window"] is True and D(str(enter["position_quantity"])) > 0, "CCC was in the long leg"
        # the position is closed reduce-only at the next available open (09:00 on day 80) at the normal slippage
        closes = [d for d in res.decisions if d.source == "delisting_window"]
        assert len(closes) == 1 and closes[0].symbol == "CCCUSDT" and closes[0].reduce_only and closes[0].approved
        assert closes[0].decision_time_ms == enter["close_ms"]
        fill = next(f for f in res.fills if f.fill.client_order_id == closes[0].client_order_id)
        assert fill.fill.fill_time_ms == enter["close_ms"] + 1 and fill.fill.side == "sell" and fill.reduce_only
        assert fill.strategy_id == "rank_carry/default" and not fill.slippage_clamped
        after = [r for r in res.per_bar if r.symbol == "CCCUSDT" and r.close_time_ms > enter["close_ms"]]
        inside = [r for r in after if r.close_time_ms < leave["close_ms"]]
        assert inside and all(r.position_quantity == 0 for r in inside), "flat for the whole window"
        # the window ends with the first settlement that reappears (00:00 on day 84) and the first traded bar
        assert leave["close_ms"] == _day_close(84, 0) and leave["entered_ms"] == enter["close_ms"]
        # inside the window the strategy's universe excludes the name and the allocator plans nothing for it
        plans = [a for a in res.allocations if enter["close_ms"] < a["decision_time_ms"] < leave["close_ms"]]
        assert plans and all("CCCUSDT" not in a["long_leg"] + a["short_leg"] for a in plans)
        assert all(a["excluded"].get("delisting_window") == 1 for a in plans)
        assert not any(
            d.symbol == "CCCUSDT" and enter["close_ms"] < d.decision_time_ms < leave["close_ms"] for d in res.decisions
        )
        # after the exit the name re-qualifies by the ordinary rule and re-enters its leg
        later = [a for a in res.allocations if a["decision_time_ms"] > leave["close_ms"] and a["in_window"]]
        assert later and any("CCCUSDT" in a["long_leg"] for a in later)
        metrics = res.compute_metrics()
        assert metrics["delisting_window_entries"] == 1 and metrics["delisting_window_exits"] == 1
        assert metrics["delisting_window_closes"] == 1 and metrics["delisting_window_decisions"] == 1
        assert metrics["delisting_window_symbols"] == ["CCCUSDT"]
        assert metrics["delisting_window_triggers"] == {TRIGGER_MISSING_SETTLEMENT: 1}
        assert res.extra["delisting_window_entries"] == 1 and res.extra["delisting_window_open_at_end"] == []
        assert "delisting_windows.jsonl" in SET_RESULT_FILES
        assert read_jsonl(bt.out_dir / "delisting_windows.jsonl") == res.delisting_windows
        audit = [a for a in read_jsonl(bt.out_dir / "audit.jsonl") if a["kind"] == "delisting_window"]
        assert [a["event"] for a in audit] == ["enter", "exit"] and audit[0]["symbol"] == "CCCUSDT"
        rejected = [d for d in res.decisions if d.symbol == "CCCUSDT" and not d.approved]
        assert not any(r.startswith("delisting_window") for d in rejected for r in d.reasons), (
            "the allocator never asks for a window name, so the engine's gate has nothing to refuse here"
        )

    def test_without_the_keys_nothing_of_this_exists(
        self, tmp_path: Path, base: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds = self._set(base)
        bt, res = run(tmp_path, ds, "rank_carry", trial_id="plain", limits=h3_test_limits())
        assert res.status == "completed" and res.delisting_windows == []
        assert not any(d.source == "delisting_window" for d in res.decisions)
        metrics = res.compute_metrics()
        assert metrics["delisting_window_entries"] == 0 and metrics["delisting_window_symbols"] == []
        assert (bt.out_dir / "delisting_windows.jsonl").read_bytes() == b""
        held = [
            r for r in res.per_bar if r.symbol == "CCCUSDT" and _day_close(80, 9) < r.close_time_ms < _day_close(81, 0)
        ]
        assert held and all(r.position_quantity > 0 for r in held), "E-43/E-44 behaviour: the position stays"


class TestHarnessRelistGap:
    GAP_FROM, GAP_TO = 80, 83  # AAA has neither bars nor settlements on days 80 … 82 and relists on day 83

    def _set(self, base: tuple[MarketDataSet, dict[str, list[Bar]]]) -> MarketDataSet:
        ds, bars = base
        lo, hi = DAY0_MS + self.GAP_FROM * MS_PER_DAY, DAY0_MS + self.GAP_TO * MS_PER_DAY
        aaa = [b for b in bars["AAAUSDT"] if not (lo <= b.open_time_ms < hi)]
        funding = tuple((t, r) for t, r in ds.data["AAAUSDT"].funding if not (lo <= t < hi))
        return _rebuild(ds, {"AAAUSDT": (aaa, funding)})

    def test_the_close_is_queued_at_the_entry_and_fills_at_the_first_open_after_the_gap(
        self, tmp_path: Path, base: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds = self._set(base)
        _, res = run(tmp_path, ds, "rank_carry", trial_id="gap", limits=window_limits())
        assert res.status == "completed"
        entries = [w for w in res.delisting_windows if w["event"] == "enter" and w["symbol"] == "AAAUSDT"]
        exits = [w for w in res.delisting_windows if w["event"] == "exit" and w["symbol"] == "AAAUSDT"]
        assert len(entries) == 1 and len(exits) == 1
        enter, leave = entries[0], exits[0]
        # the last bar closes at 23:59:59.999 on day 79; at the 02:59:59.999 close of day 80 (a close of the other
        # symbols) it is 3 h old, older than 2 intervals, and the window opens (at 01:59:59.999 it was exactly 2 h)
        assert enter["close_ms"] == _day_close(80, 2) and enter["triggers"] == [TRIGGER_STALE_BAR]
        assert D(str(enter["position_quantity"])) < 0, "AAA was in the short leg"
        (close,) = [d for d in res.decisions if d.source == "delisting_window"]
        assert close.symbol == "AAAUSDT" and close.approved and close.decision_time_ms == enter["close_ms"]
        fill = next(f for f in res.fills if f.fill.client_order_id == close.client_order_id)
        first_open_after_gap = DAY0_MS + self.GAP_TO * MS_PER_DAY
        assert fill.fill.fill_time_ms == first_open_after_gap and fill.fill.side == "buy" and fill.reduce_only
        rows = [r for r in res.per_bar if r.symbol == "AAAUSDT" and r.close_time_ms >= first_open_after_gap]
        assert rows[0].position_quantity == 0, "nothing is carried past the first open after the gap"
        assert leave["close_ms"] == _day_close(83, 0), "a bar and the 00:00 settlement reappeared"
        assert res.compute_metrics()["delisting_window_triggers"] == {TRIGGER_STALE_BAR: 1}

    def test_without_the_keys_the_close_waits_for_the_next_decision(
        self, tmp_path: Path, base: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        """E-44 behaviour: a name without an observation on d − 1 leaves the universe at the next decision and the
        allocator closes it then; the position is carried through the gap until that close fills after it."""
        ds = self._set(base)
        _, res = run(tmp_path, ds, "rank_carry", trial_id="carried", limits=h3_test_limits())
        assert res.delisting_windows == [] and not any(d.source == "delisting_window" for d in res.decisions)
        first_open_after_gap = DAY0_MS + self.GAP_TO * MS_PER_DAY
        closes = [
            d
            for d in res.decisions
            if d.symbol == "AAAUSDT" and d.reduce_only and _day_close(79, 23) < d.decision_time_ms
        ]
        assert closes and closes[0].source == "strategy" and closes[0].decision_time_ms == _day_close(81, 0)
        fill = next(f for f in res.fills if f.fill.client_order_id == closes[0].client_order_id)
        assert fill.fill.fill_time_ms == first_open_after_gap
        before = [r for r in res.per_bar if r.symbol == "AAAUSDT" and r.close_time_ms < first_open_after_gap][-1]
        assert before.position_quantity < 0 and before.close_time_ms == _day_close(79, 23)


class TestHarnessZeroVolumeDay:
    FIRST, N = 80, 30  # CCC's 30 bars from 04:00 on day 80 have zero quote volume (an untraded stretch)

    def _set(self, base: tuple[MarketDataSet, dict[str, list[Bar]]]) -> MarketDataSet:
        ds, bars = base
        lo = DAY0_MS + self.FIRST * MS_PER_DAY + 4 * H
        hi = lo + self.N * H
        ccc = [_zero(b) if lo <= b.open_time_ms < hi else b for b in bars["CCCUSDT"]]
        return _rebuild(ds, {"CCCUSDT": (ccc, ds.data["CCCUSDT"].funding)})

    def test_window_opens_at_the_24th_zero_bar_and_the_close_waits_for_a_traded_bar(
        self, tmp_path: Path, base: tuple[MarketDataSet, dict[str, list[Bar]]]
    ) -> None:
        ds = self._set(base)
        _, res = run(tmp_path, ds, "rank_carry", trial_id="zero", limits=window_limits())
        assert res.status == "completed"
        entries = [w for w in res.delisting_windows if w["event"] == "enter"]
        assert [(w["symbol"], w["triggers"]) for w in entries] == [("CCCUSDT", [TRIGGER_ZERO_VOLUME])]
        enter = entries[0]
        assert enter["close_ms"] == _day_close(80, 4 + 23), "the 24th zero-volume bar closes the day's 03:59 + 24 h"
        closes = [d for d in res.decisions if d.source == "delisting_window"]
        assert closes and all(d.symbol == "CCCUSDT" and d.approved for d in closes)
        # the fills at zero-volume opens are rejected by the venue and the close is asked again each close
        first_traded_open = DAY0_MS + self.FIRST * MS_PER_DAY + (4 + self.N) * H
        assert len(closes) == self.N - 24 + 1, "one ask per remaining zero-volume bar, the last one fills"
        fills = [f for f in res.fills if f.fill.symbol == "CCCUSDT" and f.reduce_only]
        window_fill = [f for f in fills if f.fill.fill_time_ms == first_traded_open]
        assert len(window_fill) == 1 and window_fill[0].strategy_id == "rank_carry/default"
        exits = [w for w in res.delisting_windows if w["event"] == "exit"]
        assert len(exits) == 1 and exits[0]["close_ms"] == first_traded_open + H - 1
        metrics = res.compute_metrics()
        assert metrics["delisting_window_closes"] == 1 and metrics["delisting_window_decisions"] == len(closes)


class TestEndedSymbolKeepsTheForcedClose:
    def test_the_forced_close_at_the_last_traded_bar_stays_the_operative_rule(self, tmp_path: Path) -> None:
        ds, _ = carry_set(days=100, start_day=70, hhh_end_day=90)
        _, res = run(tmp_path, ds, "rank_carry", trial_id="ended", limits=window_limits())
        assert res.status == "completed"
        (event,) = res.forced_closes
        assert event.symbol == "HHHUSDT" and event.fill is not None
        assert not any(w["symbol"] == "HHHUSDT" for w in res.delisting_windows), (
            "HHH's settlements run to its last bar and its bars never stale before the data ends: no window, the"
            " forced close is the rule"
        )
        assert res.compute_metrics()["symbols_ended"] == ["HHHUSDT"]


def test_two_runs_are_byte_identical_with_the_window_on(tmp_path: Path) -> None:
    ds, bars = carry_set(days=95, start_day=70, hhh_end_day=95)
    lo, hi = DAY0_MS + 80 * MS_PER_DAY, DAY0_MS + 83 * MS_PER_DAY
    aaa = [b for b in bars["AAAUSDT"] if not (lo <= b.open_time_ms < hi)]
    funding = tuple((t, r) for t, r in ds.data["AAAUSDT"].funding if not (lo <= t < hi))
    ds = _rebuild(ds, {"AAAUSDT": (aaa, funding)})
    bt_a, res_a = run(tmp_path / "a", ds, "rank_carry", trial_id="a", limits=window_limits())
    bt_b, res_b = run(tmp_path / "b", ds, "rank_carry", trial_id="b", limits=window_limits())
    assert res_a.delisting_windows and res_a.status == res_b.status == "completed"
    for name in SET_RESULT_FILES:
        assert (bt_a.out_dir / name).read_bytes() == (bt_b.out_dir / name).read_bytes(), name
