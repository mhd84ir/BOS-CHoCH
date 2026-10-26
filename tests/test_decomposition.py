"""E-46: the registered decomposition of docs/HYPOTHESIS_H3.md §8 on the carry fixture and on hand-built inputs."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.decomposition import (
    LABEL_CONCENTRATED,
    LABEL_DELISTING_DEPENDENT,
    LABEL_LONG_LEG_PRICE,
    LABEL_REVERSAL,
    Concentration,
    Decomposition,
    DecompositionError,
    DelistingSensitivity,
    LegTotals,
    SymbolTotals,
    closed_symbol_trades,
    concentration,
    decompose,
    delisting_sensitivity,
    designed_leg_size,
    e8_rule,
    e9_rule,
    expectancy_ratio_of_sums,
    full_book_decision_days,
    market_beta,
    symbol_trades,
)
from cts.analytics.metrics import QUANTITY_EPSILON, compute_run_metrics, trades_by_symbol
from cts.data.symbol_registry import NO_SUCCESSOR
from tests.h3_helpers import h3_fixture_set, run_h3, write_h3_registry


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, RunArtifacts]:
    ds, _ = h3_fixture_set()
    out: dict[str, RunArtifacts] = {}
    for name in ("rank_carry", "rank_carry_buffered", "market_ew"):
        bt, res = run_h3(tmp_path_factory.mktemp(name), ds, name, trial_id=f"dec-{name}")
        assert res.status == "completed" and res.fills
        out[name] = RunArtifacts.load(bt.out_dir)
    return out


class TestArtifactsOfASet:
    def test_set_files_are_read(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        assert run.is_symbol_set and len(run.per_bar) > run.bars and set(run.symbols) <= set(run.per_bar_by_symbol())
        assert any(not a["in_window"] for a in run.allocations) and any(a["in_window"] for a in run.allocations)
        assert [f.symbol for f in run.forced_closes] == ["HHHUSDT"] and run.forced_closes[0].reason == "delisted"
        assert run.forced_closes[0].fill_order_id is not None and run.load_decisions()
        assert all(f.bar_open_time_ms is not None and f.bar_open_ms <= f.fill_time_ms for f in run.fills)


class TestDecomposition:
    @pytest.mark.parametrize("name", ["rank_carry", "rank_carry_buffered", "market_ew"])
    def test_ties_to_metrics_and_the_identities_hold(self, runs: dict[str, RunArtifacts], name: str) -> None:
        run = runs[name]
        d = decompose(run)
        assert d.ties_to_the_cent and all(abs(t.difference) < 0.005 for t in d.tie_outs)
        assert d.net_usd == pytest.approx(float(run.equity[-1]) - run.initial_equity_usd, abs=1e-6)
        assert math.fsum(t.net_usd for t in d.by_symbol.values()) == pytest.approx(d.net_usd, abs=1e-6)
        assert d.long.price_pnl_usd + d.short.price_pnl_usd == pytest.approx(d.total.price_pnl_usd, abs=1e-6)
        assert d.long.fees_usd + d.short.fees_usd == pytest.approx(d.total.fees_usd, abs=1e-9)
        assert d.long.funding_usd + d.short.funding_usd == pytest.approx(d.total.funding_usd, abs=1e-9)
        nets = [t.net_usd for t in d.by_symbol.values()]
        assert nets == sorted(nets, reverse=True), "descending algebraic order (E8)"
        if name == "market_ew":
            assert d.short.net_usd == 0.0 and d.short.fees_usd == 0.0, "a long-only baseline has no short leg"
            assert d.e3_consumption == math.inf or d.e3_consumption >= 0.0
        else:
            assert d.long.fees_usd > 0.0 and d.short.fees_usd > 0.0

    def test_a_broken_metrics_file_is_refused(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        broken = dataclasses.replace(
            run, metrics={**dict(run.metrics), "fees_usd": str(float(str(run.metrics["fees_usd"])) + 1)}
        )
        with pytest.raises(DecompositionError, match="fees_usd"):
            decompose(broken)
        assert not decompose(broken, require_tie=False).ties_to_the_cent

    def test_consumption_and_labels(self) -> None:
        d = _decomposition({"A": (80.0, 5.0, 1.0, 1.0)}, long_price=80.0, short_price=0.0)
        assert d.e3_consumption == 0.0 and d.funding_share_of_net == pytest.approx(4.0 / 83.0)
        assert d.labels == (LABEL_LONG_LEG_PRICE,), "funding below 25 % of net and the long leg above half of net"
        eaten = _decomposition({"A": (-30.0, 50.0, 0.0, 0.0)}, long_price=-30.0, short_price=0.0)
        assert eaten.e3_consumption == pytest.approx(0.6) and eaten.labels == ()
        paid = _decomposition({"A": (10.0, 1.0, 5.0, 0.0)}, long_price=10.0, short_price=0.0)
        assert paid.e3_consumption == math.inf, "no net funding received"


def _decomposition(
    symbols: dict[str, tuple[float, float, float, float]],
    *,
    long_price: float,
    short_price: float,
    long_bars: dict[str, int] | None = None,
    short_bars: dict[str, int] | None = None,
) -> Decomposition:
    """``symbol → (price, received, paid, fees)``; the legs' price split as given, their funding and fees pooled."""
    totals = {
        s: SymbolTotals(s, p, r, pd, f, (long_bars or {}).get(s, 10), (short_bars or {}).get(s, 0), 2, 3)
        for s, (p, r, pd, f) in symbols.items()
    }
    received = math.fsum(t.funding_received_usd for t in totals.values())
    paid = math.fsum(t.funding_paid_usd for t in totals.values())
    fees = math.fsum(t.fees_usd for t in totals.values())
    total = LegTotals(long_price + short_price, received, paid, fees)
    ranked = dict(sorted(totals.items(), key=lambda kv: (-kv[1].net_usd, kv[0])))
    d = Decomposition(
        "hand", LegTotals(long_price, received, paid, fees), LegTotals(short_price, 0, 0, 0), total, ranked, (), ()
    )
    from cts.analytics.decomposition import decomposition_labels

    d.labels = decomposition_labels(d)
    return d


class TestConcentration:
    def test_table_hhi_one_sided_and_e8(self, runs: dict[str, RunArtifacts]) -> None:
        d = decompose(runs["rank_carry"])
        c = concentration(d)
        assert len(c.top) <= 8 and len(c.bottom) <= 5 and c.symbols == len(d.by_symbol)
        assert c.symbols_positive + c.symbols_negative <= c.symbols
        assert c.hhi is not None and 0.0 < c.hhi <= 1.0 and c.effective_names == pytest.approx(1.0 / c.hhi)
        assert c.top3_symbols == tuple(list(d.by_symbol)[:3])
        assert c.net_without_top3_usd == pytest.approx(d.net_usd - c.top3_usd)
        r = e8_rule(c, share_max=0.5, without_min=0.0)
        assert r.evaluated == (d.net_usd > 0.0)
        if r.evaluated:
            assert r.top3_share_of_net == pytest.approx(c.top3_usd / d.net_usd)

    def test_e8_rules_on_hand_built_nets(self) -> None:
        # net 100 with the three largest summing to 105: both rules fire
        d = _decomposition(
            {s: (v, 0.0, 0.0, 0.0) for s, v in {"A": 50.0, "B": 30.0, "C": 25.0, "D": 10.0, "E": -15.0}.items()},
            long_price=100.0,
            short_price=0.0,
        )
        r = e8_rule(concentration(d), share_max=0.5, without_min=0.0)
        assert (
            r.evaluated
            and r.fires_share_rule
            and r.fires_without_rule
            and r.killed
            and r.top3_symbols == ("A", "B", "C")
        )
        # net 100 spread over nine names: the top three are 45 %, nothing fires
        spread = {s: (v, 0.0, 0.0, 0.0) for s, v in zip("ABCDEFGHI", [20, 15, 10, 10, 10, 10, 10, 10, 5], strict=True)}
        ok = e8_rule(
            concentration(_decomposition(spread, long_price=100.0, short_price=0.0)), share_max=0.5, without_min=0.0
        )
        assert ok.evaluated and not ok.killed and ok.top3_share_of_net == pytest.approx(0.45)
        # a non-positive net is not evaluated (E2 has already killed)
        loss = _decomposition(
            {"A": (5.0, 0.0, 0.0, 0.0), "B": (-20.0, 0.0, 0.0, 0.0)}, long_price=-15.0, short_price=0.0
        )
        assert not e8_rule(concentration(loss), share_max=0.5, without_min=0.0).evaluated

    def test_one_sided_names_and_the_labels(self) -> None:
        nets = {"A": 30.0, "B": 30.0, "C": 30.0, "D": 10.0}
        d = _decomposition(
            {s: (v, 0.0, 0.0, 0.0) for s, v in nets.items()},
            long_price=100.0,
            short_price=0.0,
            long_bars={"A": 95, "B": 90, "C": 100, "D": 50},
            short_bars={"A": 5, "B": 10, "C": 0, "D": 50},
        )
        c = concentration(d)
        assert [o.symbol for o in c.one_sided] == ["A", "B", "C"] and all(o.side == "long" for o in c.one_sided)
        assert LABEL_REVERSAL in c.labels and LABEL_CONCENTRATED in c.labels and c.effective_names < 10
        # D is held on both sides and is 10 % of net: not one-sided; below the 10 % share nothing qualifies
        small = _decomposition(
            {"A": (3.0, 0, 0, 0), "B": (97.0, 0, 0, 0)},
            long_price=100.0,
            short_price=0.0,
            long_bars={"A": 100, "B": 50},
            short_bars={"A": 0, "B": 50},
        )
        assert concentration(small).one_sided == ()


class TestTradesFullBookExpectancy:
    @pytest.mark.parametrize("name", ["rank_carry", "rank_carry_buffered", "market_ew"])
    def test_closed_symbol_trades_equal_the_book(self, runs: dict[str, RunArtifacts], name: str) -> None:
        run = runs[name]
        per_symbol = run.metrics["per_symbol"]
        assert isinstance(per_symbol, dict)
        trades = symbol_trades(run)
        for symbol, ts in trades.items():
            assert sum(1 for t in ts if t.is_closed) == per_symbol[symbol]["closed_trades"], symbol
        assert closed_symbol_trades(run) == run.metrics["closed_trades"]
        m = compute_run_metrics(run)
        assert m.trades.closed_trades == run.metrics["closed_trades"] and m.extra["run_kind"] == "symbol_set"

    def test_float_residues_do_not_open_phantom_trades(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        for ts in trades_by_symbol(run.fills, run.funding).values():
            for t in ts:
                assert t.quantity > QUANTITY_EPSILON, "no trade of a residual quantity"

    def test_expectancy_ratio_of_sums_is_not_the_mean_of_ratios(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        trades = [t for ts in symbol_trades(run).values() for t in ts]
        closed = [t for t in trades if t.is_closed]
        ratio = expectancy_ratio_of_sums(trades)
        assert ratio == pytest.approx(
            math.fsum(t.net_pnl_usd for t in closed) / math.fsum(t.notional_usd for t in closed)
        )
        stats = compute_run_metrics(run).trades
        assert stats.expectancy_ratio_of_sums == pytest.approx(ratio)
        assert stats.expectancy_fraction_of_notional is not None
        assert stats.expectancy_fraction_of_notional != pytest.approx(ratio), "a mean of ratios weights trades equally"
        assert expectancy_ratio_of_sums([]) is None

    def test_full_book_days(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        assert designed_leg_size(run) == 2  # ⌊0.34 × 6⌉ of the fixture configuration
        fb = full_book_decision_days(run)
        decisions = [a for a in run.allocations if a["in_window"]]
        by_hand = sum(1 for a in decisions if len(a["short_leg"]) == 2 and len(a["long_leg"]) == 2)
        assert (fb.decision_days, fb.full_book_days, fb.k, fb.rule) == (len(decisions), by_hand, 2, "exactly_k_per_leg")
        assert fb.full_book_days_by_days_own_k >= 0 and fb.leg_sizes
        buffered = full_book_decision_days(runs["rank_carry_buffered"])
        at_least = sum(
            1
            for a in runs["rank_carry_buffered"].allocations
            if a["in_window"] and len(a["short_leg"]) >= 2 and len(a["long_leg"]) >= 2
        )
        assert buffered.rule == "at_least_k_per_leg" and buffered.full_book_days == at_least
        assert full_book_decision_days(run, k=3).full_book_days <= fb.full_book_days
        base = full_book_decision_days(runs["market_ew"])
        assert base.rule == "no_legs" and base.full_book_days == 0 and base.k == 0


class TestDelisting:
    def test_forced_close_report_and_the_rename_link(self, runs: dict[str, RunArtifacts], tmp_path: Path) -> None:
        run = runs["rank_carry"]
        d = decompose(run)
        ds, _ = h3_fixture_set()
        registry = write_h3_registry(
            tmp_path / "reg.csv",
            ds,
            renames={"HHHUSDT": "HHHUSDT->IIIUSDT@1800000000000", "BBBUSDT": f"BBBUSDT->{NO_SUCCESSOR}@1700000000000"},
        )
        s = delisting_sensitivity(run, d, registry=registry, share_level=0.25)
        (fc,) = s.forced_closes
        assert fc.symbol == "HHHUSDT" and fc.reason == "delisted" and fc.fill_price is not None
        assert fc.closed_trade_net_usd is not None and fc.symbol_net_usd == pytest.approx(
            d.by_symbol["HHHUSDT"].net_usd
        )
        assert fc.successor == "IIIUSDT" and fc.successor_effective_ms == 1800000000000 and fc.successor_net_usd is None
        assert s.forced_closed_symbols == ("HHHUSDT",) and s.contribution_usd == pytest.approx(fc.symbol_net_usd)
        assert s.net_without_usd == pytest.approx(d.net_usd - s.contribution_usd)
        assert ("HHHUSDT", "IIIUSDT", 1800000000000) in s.renames_in_run and (
            "BBBUSDT",
            NO_SUCCESSOR,
            1700000000000,
        ) in s.renames_in_run
        assert s.delisting_windows == (), "h3_test_limits has no delisting-window keys"
        without = delisting_sensitivity(run, d)
        assert without.renames_in_run == () and without.forced_closes[0].successor is None

    def test_e9_rules_on_hand_built_sensitivities(self) -> None:
        def sens(contribution: float, net: float, closed: tuple[str, ...] = ("X",)) -> DelistingSensitivity:
            return DelistingSensitivity(
                (), closed, contribution, net, contribution / abs(net) if net else None, net - contribution, (), (), ()
            )

        dependent = e9_rule(sens(30.0, 100.0), share_max=0.25, without_min=0.0)
        assert dependent.fires_share_rule and not dependent.fires_without_rule and dependent.killed
        loser = e9_rule(sens(-30.0, 100.0), share_max=0.25, without_min=0.0)
        assert not loser.killed, "a negative contribution never fires the share rule"
        hollow = e9_rule(sens(120.0, 100.0), share_max=0.25, without_min=0.0)
        assert hollow.fires_without_rule and hollow.killed
        none = e9_rule(sens(0.0, 100.0, closed=()), share_max=0.25, without_min=0.0)
        assert not none.killed and not none.fires_without_rule
        labelled = DelistingSensitivity((), ("X",), 30.0, 100.0, 0.3, 70.0, (), (), (LABEL_DELISTING_DEPENDENT,))
        assert LABEL_DELISTING_DEPENDENT in labelled.labels


class TestBeta:
    def test_regressions_exist_against_the_universe_and_the_reference(self, runs: dict[str, RunArtifacts]) -> None:
        run = runs["rank_carry"]
        b = market_beta(run)
        decisions = sum(1 for a in run.allocations if a["in_window"])
        assert b.versus_universe is not None and b.versus_universe.observations == decisions - 1
        assert b.versus_reference is not None and b.reference_symbol == "BTCUSDT"
        assert b.long_leg_versus_universe is not None and b.short_leg_versus_universe is not None
        assert math.isfinite(b.versus_universe.beta) and -1.0 <= b.versus_universe.r2 <= 1.0
        assert market_beta(run, reference_symbol="NOPEUSDT").versus_reference is None


def test_envelope_summary_reports_the_other_registered_outputs(runs: dict[str, RunArtifacts]) -> None:
    from cts.analytics.h3 import analyze_h3_run, envelope_summary

    run = runs["rank_carry"]
    env = envelope_summary(run)
    assert set(env) >= {"capacity_limited", "clipped_notional_usd", "dust_skips", "halts", "net_drift_breaches"}
    assert env["dust_skips"] == sum(len(a["skipped"]) for a in run.allocations if a["in_window"])
    assert env["halts"] == 0.0 and env["stopped"] is False
    h = analyze_h3_run(run, bootstrap=False)
    assert h.envelope == env and h.to_dict()["envelope"]["dust_skips"] == env["dust_skips"]


def test_concentration_of_an_empty_decomposition() -> None:
    d = Decomposition("empty", LegTotals(0, 0, 0, 0), LegTotals(0, 0, 0, 0), LegTotals(0, 0, 0, 0), {}, (), ())
    c: Concentration = concentration(d)
    assert c.hhi is None and c.effective_names is None and c.top3_symbols == () and c.top3_share_of_net is None
