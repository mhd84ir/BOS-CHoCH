"""E-45 Phase-2 envelope, part 6: causality and determinism with every Phase-2 limit in force at once.

The new causal inputs — the delisting window's observations, the beta estimator's closes, the liquidity measure and the
net-drift arithmetic — read nothing after the close they are evaluated at: perturbing one symbol's bars and settlements
after an instant changes nothing at or before it (the style of ``tests/test_portfolio_strategy_runs.py``), and two runs
on the same inputs are byte-identical in every result file.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from cts.backtest.dataset import MarketDataSet
from cts.backtest.portfolio import SET_RESULT_FILES, PortfolioResult
from cts.config.loader import PHASE2_RISK_LIMIT_KEYS, RiskLimits, load_risk_limits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from tests.carry_fixtures import DAY0_MS, carry_set, market
from tests.synthetic import shuffle_after
from tests.test_phase2_delisting_window import run
from tests.test_portfolio_strategy_runs import h3_test_limits

D = Decimal
H = MS_PER_HOUR
ROOT = Path(__file__).resolve().parent.parent


def every_limit() -> RiskLimits:
    """The test sizing's limits with the eight Phase-2 keys at the values of config/risk/h3.yaml."""
    base = h3_test_limits()
    h3 = load_risk_limits(ROOT / "config" / "risk" / "h3.yaml")
    data: dict[str, object] = {
        k: (str(v) if isinstance(v, Decimal) else v)
        for k in RiskLimits.__slots__
        if k not in ("config_hash", "source") and (v := getattr(base, k)) is not None
    }
    for key in PHASE2_RISK_LIMIT_KEYS:
        value = getattr(h3, key)
        data[key] = str(value) if isinstance(value, Decimal) else value
    return RiskLimits.from_mapping({"limits": data}, source="every-limit-test")


def _prefix(r: PortfolioResult, until: int) -> tuple[object, ...]:
    return (
        [p for p in r.equity if p.close_time_ms <= until],
        [row for row in r.per_bar if row.close_time_ms <= until],
        [f for f in r.fills if f.fill.fill_time_ms <= until],
        [d for d in r.decisions if d.decision_time_ms <= until],
        [f for f in r.funding if f.settlement_ms <= until],
        [a for a in r.allocations if a["decision_time_ms"] <= until],
        [w for w in r.delisting_windows if w["close_ms"] <= until],
    )


def test_every_phase2_limit_acts_and_the_records_carry_them(tmp_path: Path) -> None:
    ds, _ = carry_set(days=100, start_day=70, hhh_end_day=100)
    _, res = run(tmp_path, ds, "rank_carry", trial_id="all", limits=every_limit())
    assert res.status == "completed" and res.fills
    plans = [a for a in res.allocations if a["in_window"]]
    assert plans and all(a["hedged_book"] is True for a in plans)
    assert all(isinstance(a["net_drift"], dict) and isinstance(a["beta_exposure"], dict) for a in plans)
    # no BTCUSDT in the fixture: every beta is the fail-closed one and a dollar-neutral book's Σ wβ is zero
    assert all(a["beta_exposure"]["sum_w_beta"] == "0" and a["beta_exposure"]["scaled"] is False for a in plans)
    assert all(set(a["beta_exposure"]["fail_closed"]) == set(a["beta_exposure"]["betas"]) for a in plans)
    metrics = res.compute_metrics()
    alloc = metrics["allocation"]
    assert isinstance(alloc, dict) and alloc["beta_scale_downs"] == 0 and alloc["hedged_book"] is True
    assert alloc["net_drift_fraction_max"] is not None and alloc["btc_equivalent_fraction_max"] == "0"
    # the fraction cap binds the 50 %-vol-targeted legs at this scale: reductions are counted, nothing refused for it
    reductions = metrics["approved_reductions"]
    assert isinstance(reductions, dict) and reductions.get("position_limit", 0) > 0
    assert "liquidity_cap" not in reductions, "the fixture's volumes are deep: the liquidity cap never binds"
    assert all(d.approved or not d.reasons[0].startswith("liquidity") for d in res.decisions), (
        "every traded name has a liquidity measure: the fail-closed refusal never fires"
    )
    assert metrics["delisting_window_entries"] == 0, "the untouched fixture has no missing settlement, zero day or gap"


def test_perturbing_the_future_changes_nothing_at_or_before_the_instant(tmp_path: Path) -> None:
    ds, bars = carry_set(days=100, start_day=70, hhh_end_day=100)
    # the base run already carries a delisting window: CCC loses its settlements on days 76 … 78
    lo, hi = DAY0_MS + 76 * MS_PER_DAY, DAY0_MS + 79 * MS_PER_DAY
    ccc_funding = tuple((t, r) for t, r in ds.data["CCCUSDT"].funding if not (lo <= t < hi))
    base = MarketDataSet.from_market_data(
        [market(bars["CCCUSDT"], ccc_funding, declared_hours=8) if s == "CCCUSDT" else md for s, md in ds.data.items()],
        start_ms=ds.start_ms,
        end_ms=ds.end_ms,
        warmup_bars=ds.warmup_bars,
        listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in ds.quality.items()},
    )
    _, full = run(tmp_path / "full", base, "rank_carry_buffered", trial_id="full", limits=every_limit())
    assert full.delisting_windows, "the base run exercises the window"
    t_shift = DAY0_MS + 85 * MS_PER_DAY + H - 1  # the decision close of day 85
    # AAA (a short-leg name): bars after the shift permuted, settlements after the shift flipped, and a hole in its
    # settlements from day 90 on (a delisting window the base run never saw)
    aaa = bars["AAAUSDT"]
    t_index = next(i for i, b in enumerate(aaa) if b.close_time_ms == t_shift)
    shuffled = shuffle_after(aaa, t_index, seed=9)
    flipped = tuple(
        (t, -r if t > t_shift else r) for t, r in ds.data["AAAUSDT"].funding if t < DAY0_MS + 90 * MS_PER_DAY
    )
    other = MarketDataSet.from_market_data(
        [market(shuffled, flipped, declared_hours=8) if s == "AAAUSDT" else md for s, md in base.data.items()],
        start_ms=base.start_ms,
        end_ms=base.end_ms,
        warmup_bars=base.warmup_bars,
        listed={s: (q.listed_from_ms, q.delisted_after_ms) for s, q in base.quality.items()},
    )
    _, perturbed = run(tmp_path / "other", other, "rank_carry_buffered", trial_id="other", limits=every_limit())
    assert _prefix(full, t_shift) == _prefix(perturbed, t_shift)
    assert full.fills and [d for d in full.decisions if d.decision_time_ms <= t_shift]
    assert full.allocations[-1] != perturbed.allocations[-1], "the perturbed future really changed the later plans"
    assert any(w["symbol"] == "AAAUSDT" for w in perturbed.delisting_windows), "the later hole opened a window"
    assert not any(w["symbol"] == "AAAUSDT" for w in full.delisting_windows)


def test_two_runs_with_every_limit_are_byte_identical(tmp_path: Path) -> None:
    ds, _ = carry_set(days=95, start_day=70, hhh_end_day=95)
    bt_a, res_a = run(tmp_path / "a", ds, "rank_carry", trial_id="a", limits=every_limit())
    bt_b, res_b = run(tmp_path / "b", ds, "rank_carry", trial_id="b", limits=every_limit())
    assert res_a.fills and res_a.status == res_b.status == "completed"
    for name in SET_RESULT_FILES:
        assert (bt_a.out_dir / name).read_bytes() == (bt_b.out_dir / name).read_bytes(), name
