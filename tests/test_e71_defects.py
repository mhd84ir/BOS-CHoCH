"""E-71 Phase 2: the suspects of ``docs/E71_PROTOCOL.md`` section 10, each proven or pinned on synthetic bars.

A test decorated ``xfail(strict=True)`` states what the code **should** do and fails on the code as it stands; its
reason names the suspect. ``pytest --runxfail tests/test_e71_defects.py`` shows every failure, and
``docs/e71/defects/README.md`` records each one with its verdict, the lines of code, the output of the failing test
and whether a fix could move a recorded number. A plain test beside a proof is a fixed point: what the other harness
does on the same input, or an assumption the documents state, pinned so that a later measurement has something to
stand on. A fix that moves no recorded number follows the ``changing-pinned-behaviour`` skill after the Phase-1
baselines have run on the code as it stands; a fix that could move one goes to the owner.

**Fixed at E-71** (after the 409 per-coin baselines had run on the unfixed code; the logging probe of the skill found
no other test that reaches the changed lines): **S8**, **S12**, **S13**, **S18** and the listing window of the
single-symbol path. Their proofs below are plain tests now and pin the fixed behaviour; each docstring quotes what
the proof showed. Still ``xfail(strict=True)``, for the owner: S1, S2, S3, S4 and S14.

Proven (each contradicts a sentence of the repository's own documents):

* **S1** — a reduce-only exit above the participation cap fills in full and is still logged as a partial fill
  (``rejected_excess``, ``capacity_limited``). Known: ``docs/BACKTEST_PROTOCOL.md`` lists it under "Found and not
  changed … for the user's decision".
* **S2** — the abnormal-volatility limit is fed only by in-window bars, so it cannot act in the first 744 in-window
  bars of any run. ``cts/backtest/harness.py`` says the warm-up bars feed "the risk engine's volatility state".
* **S3** — the engine checks ``max_leverage`` against the book as it is filled so far and ignores what it has
  approved at the same close: two symbols that open together exceed the cap, and the opening leg of a reversal is
  cut by the position its own closing leg is about to close. ``docs/RISK_POLICY.md`` §2: gross notional / equity.
* **S4** — a flatten is asked for once. When its order does not fill (a zero-volume bar rejects every order,
  ``docs/BACKTEST_PROTOCOL.md`` §3) it is never asked for again and the position stays open under a limit whose
  stated action is "flatten".
* **S8** — the single-symbol harness never charges a settlement that falls inside a gap of the klines
  (``docs/BACKTEST_PROTOCOL.md`` §2: "at every settlement instant in the funding dataset").
* **S12** — both harnesses register the trial and then set the run up outside the ``try`` that completes the row:
  an error there leaves the row ``running`` (``harness.py``: "never left ``running``").
* **S13** — the single-symbol path of the CLI gives the harness no symbol registry, so every intent of a coin
  outside the committed five-row file is rejected ``unknown_symbol`` and the run ends completed and flat.
* **S14** — an exception while one intent is evaluated makes the engine reject every later intent of that close,
  reduce-only exits included (``docs/RISK_POLICY.md`` §4: "Reduce-only exits are never blocked").
* **S18** — the order contract admits a limit order, nothing in the risk engine, the OMS or the simulator reads the
  order type, and the order fills at the market price beyond its limit.
* **The listing window in the single-symbol path** — a window past the symbol's delisting leaves the CLI as a
  traceback and exit 1 where its contract says exit 2 and one ``error:`` line.

Pinned as documented assumptions: **S5** (the cap is a share of the fill bar's volume), **S6** (a fill clamped to
the bar's range pays no slippage at all), **S9** (no check that the funding data is current), **S11** (a position
open at the last close pays no exit). Dismissed without a test: **S7** (the liquidation check at the mark close
only: at the 1× leverage cap a long is liquidated near −99.6 % and a short near +99.6 %, so an excursion inside
one hour cannot matter), **S10** (the stale-bar check has nothing to fire on with one symbol, by construction),
**S16** (no exchange lot size without ``--exchange-step-sizes``: ``docs/RISK_POLICY.md`` §8, off by default so that
earlier runs reproduce).
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest import __main__ as cli
from cts.backtest.dataset import MarketDataSet
from cts.backtest.harness import Backtest, MarketData, fail_row_left_running
from cts.backtest.portfolio import PortfolioBacktest
from cts.config.loader import RiskLimits, load_risk_limits
from cts.core.time import MS_PER_DAY, MS_PER_HOUR
from cts.core.types import Bar, OrderIntent
from cts.execution.sim import SimConfig
from cts.risk.engine import MarketState, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, PolicyError, RiskPolicy
from cts.validation.registry import TrialRegistry
from tests.harness_helpers import RATE, ScriptedStrategy, make_spec, run_synthetic, synthetic_market
from tests.portfolio_helpers import market_of, three_symbol_set, walk, write_registry
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import START_MS, make_bar, random_walk_bars
from tests.test_fail_closed_reads import _write_store
from tests.test_portfolio_harness import registry_of, run_set, set_spec
from tests.venue_helpers import Venue, make_venue

COIN = "AAAUSDT"  # not one of the five symbols of config/symbol_registry.csv
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds on a 1,000 USD order


@pytest.fixture
def venue(tmp_path: Path) -> Venue:
    return make_venue(tmp_path)


def _bar(i: int, price: float = 50_000.0, *, quote_volume: Decimal = Decimal("500000000")) -> Bar:
    """A bar around ``price`` with a 1 % range either way (no slippage clamp) and the given quote volume."""
    return make_bar(i, price, price * 1.01, price * 0.99, price, volume=quote_volume / Decimal(str(price)))


# --------------------------------------------------------------------------------------
# S1: an exit above the participation cap
# --------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S1: a reduce-only exit above the participation cap fills in full and is logged as a partial fill",
)
def test_s1_an_exit_that_filled_in_full_is_not_logged_as_capacity_limited(venue: Venue) -> None:
    """``cts/execution/sim.py`` ``on_bar_open``: the quantity of a reduce-only order comes from
    ``_reduce_only_quantity``, which returns the whole position whatever the cap, and the excess is then computed as
    ``requested − cap`` without regard to it. A position of 500 USD is closed whole at an open whose cap is
    400 USD; the record says 100 USD of it were rejected."""
    thin = Decimal("400000")  # 0.1 % of it is 400 USD
    venue.on_bar(_bar(0))
    venue.order(_bar(0), "buy", "500")
    venue.sim.on_bar_open(_bar(1))
    venue.sim.on_bar_close(_bar(1), None)
    venue.on_bar(_bar(1))
    held = venue.book.position(SYMBOL).quantity
    venue.on_bar(_bar(2))
    venue.order(_bar(2), "sell", "1000", reduce_only=True)
    fill = venue.sim.on_bar_open(_bar(3, quote_volume=thin))[0]
    assert fill.quantity == held and venue.book.position(SYMBOL).is_flat, "the exit closed the whole position"
    assert fill.quantity * fill.price > Decimal("400"), "and it was larger than the cap of that bar"
    assert (venue.sim.stats.rejected_excess, venue.sim.stats.capacity_limited) == (0, False), (
        f"nothing was left unfilled, yet rejected_excess={venue.sim.stats.rejected_excess}, "
        f"capacity_limited={venue.sim.stats.capacity_limited}, "
        f"logged as rejected: {[str(e.rejected_notional_usd) for e in venue.sim.stats.excess_log]} USD"
    )


def test_s5_the_participation_cap_is_a_share_of_the_fill_bars_volume(venue: Venue) -> None:
    """Documented (``docs/BACKTEST_PROTOCOL.md`` §2 "Partial fills"): the cap is 0.1 % of the quote volume of the bar
    the order fills in, which nobody knows when the order is decided. It limits a fill and enters no decision."""
    decided = _bar(0, quote_volume=Decimal("1000000000"))
    filled = _bar(1, quote_volume=Decimal("400000"))
    venue.on_bar(decided)
    venue.order(decided, "buy", "1000")
    fill = venue.sim.on_bar_open(filled)[0]
    assert fill.quantity * fill.price <= Decimal("400")
    assert venue.sim.stats.excess_log[0].cap_notional_usd == Decimal("0.001") * filled.quote_volume


def test_s6_a_fill_clamped_to_the_bars_range_pays_no_slippage(venue: Venue) -> None:
    """Documented (``docs/BACKTEST_PROTOCOL.md`` §2 "Fill-within-range invariant", about 6 % of the fills on the
    validation split): a buy at the open of a bar that opened at its high fills at the open itself."""
    opens_at_its_high = make_bar(1, 50_000, 50_000, 49_500, 49_700, volume=Decimal("10000"))
    venue.on_bar(_bar(0))
    venue.order(_bar(0), "buy")
    fill = venue.sim.on_bar_open(opens_at_its_high)[0]
    event = venue.sim.stats.fills_log[0]
    assert fill.price == opens_at_its_high.open and event.slippage_clamped and event.slippage_usd == Decimal(0)


def test_s11_a_position_open_at_the_last_close_pays_no_exit(venue: Venue) -> None:
    """The end of the data cancels what is queued and closes nothing (``sim.py`` ``end_of_data``): the position is
    carried at the last close, so a run that ends in a position has paid one fee and one slippage less than a run
    that closed it. The E-71 evaluation reports that amount beside every run (``unpaid_exit_cost_usd``)."""
    venue.on_bar(_bar(0))
    venue.order(_bar(0), "buy")
    venue.sim.on_bar_open(_bar(1))
    venue.sim.on_bar_close(_bar(1), None)
    fees = venue.book.fees_usd
    assert venue.sim.end_of_data(_bar(1).close_time_ms) == ()
    assert not venue.book.position(SYMBOL).is_flat and venue.book.fees_usd == fees and venue.sim.stats.fills == 1


# --------------------------------------------------------------------------------------
# S2: the abnormal-volatility limit and the warm-up
# --------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S2: the harness feeds the abnormal-volatility limit with in-window bars only, so the limit cannot "
    "act in the first 744 in-window bars of a run",
)
def test_s2_the_volatility_limit_is_warm_at_the_start_of_the_window(tmp_path: Path) -> None:
    """800 calm warm-up bars (more than the 24 + 720 the limit needs), then 30 in-window bars fifteen times as
    volatile, then an entry. A limit that had seen the warm-up refuses the entry (``abnormal_volatility``, the
    multiple is far above 3). ``cts/backtest/harness.py`` calls ``engine.on_bar`` only ``if in_window`` (and
    ``cts/backtest/portfolio.py`` ``engine.on_close`` likewise), against the module's own words: "Warm-up bars …
    feed … the risk engine's volatility state"."""
    start = START_MS - 40 * MS_PER_DAY  # 22 November 2023: the whole run lies inside the train split
    calm = random_walk_bars(800, seed=1, vol=0.002, start_ms=start, volume=DEEP)
    wild = random_walk_bars(
        40, seed=2, vol=0.03, start_price=float(calm[-1].close), start_ms=start + 800 * MS_PER_HOUR, volume=DEEP
    )
    bars = calm + wild
    _, result = run_synthetic(
        tmp_path, bars, scripted=ScriptedStrategy(SYMBOL, {830: "long"}), start_index=800, trial_id="s2"
    )
    first = result.decisions[0]
    assert first.decision_time_ms == bars[830].close_time_ms and not first.reduce_only
    assert not first.approved and first.reasons == ("abnormal_volatility",), (
        f"an entry after 30 bars at fifteen times the usual volatility was approved={first.approved} "
        f"with reasons {first.reasons}"
    )


# --------------------------------------------------------------------------------------
# S3: the leverage cap and the orders approved at the same close
# --------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S3: max_leverage is checked against the filled book only, so two symbols opening at one close "
    "take the book beyond the cap",
)
def test_s3_two_symbols_opening_at_one_close_stay_inside_the_leverage_cap(tmp_path: Path) -> None:
    """Two coins, buy-and-hold, 1,000 USD each on 1,200 USD of equity under ``max_leverage`` 1.0. Each opening
    intent is evaluated against a book in which the other is not yet filled (``cts/risk/engine.py``:
    ``p.max_leverage * equity - book.gross_notional_usd()``), so both are approved in full."""
    aaa, bbb = walk("AAAUSDT", 48, seed=11), walk("BBBUSDT", 48, seed=12, start_price=20.0)
    ds = MarketDataSet.from_market_data(
        [market_of(aaa), market_of(bbb)],
        start_ms=aaa[0].open_time_ms,
        end_ms=aaa[-1].close_time_ms,
        warmup_bars=0,
        listed={"AAAUSDT": (aaa[0].open_time_ms, None), "BBBUSDT": (bbb[0].open_time_ms, None)},
    )
    _, result = run_set(tmp_path, ds, sim_config=SimConfig(initial_equity_usd=Decimal(1200)), trial_id="s3-two")
    metrics = result.compute_metrics()
    assert metrics["fills"] == 2 and metrics["rejected_decisions"] == 0
    gross = Decimal(str(metrics["gross_exposure_fraction_max"]))
    assert gross <= Decimal("1.05"), f"gross notional reached {gross:.3f} of equity under a leverage cap of 1.0"


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S3: the opening leg of a reversal is cut by the position its own closing leg closes at the same "
    "open, so an account below its start reverses into ever smaller positions",
)
def test_s3_a_reversal_opens_the_full_unit_when_the_account_can_carry_it(tmp_path: Path) -> None:
    """A short of 1,000 USD loses about 10 % over four days (no daily limit is reached), then the rule reverses.
    The allocator sends close-then-open; when the open is evaluated the short is still in the book, so the headroom
    is ``equity − 1,100`` instead of ``equity − 0`` and the long is approved for about 800 USD. After both fills the
    book would hold 1,000 USD on about 1,900 USD of equity, well inside ``max_leverage`` 1.0. The position cap of
    the same function does discount the opposite position (``same_direction``); the leverage check does not."""
    bars = random_walk_bars(130, seed=3, drift=0.001, vol=0.0005, volume=DEEP)
    _, result = run_synthetic(
        tmp_path, bars, scripted=ScriptedStrategy(SYMBOL, {0: "short", 100: "long"}), trial_id="s3-reversal"
    )
    assert result.extra["halts"] == 0 and not any(d.source != "strategy" for d in result.decisions)
    close, reopen = result.decisions[1], result.decisions[2]
    assert close.reduce_only and close.approved and reopen.side == "buy" and not reopen.reduce_only
    assert reopen.approved_notional_usd == Decimal(1000) and reopen.reasons == (), (
        f"the long of the reversal was approved for {reopen.approved_notional_usd:.2f} USD of 1000 "
        f"with reasons {reopen.reasons}; equity at that close was {result.equity[100].equity_usd:.2f} USD"
    )


# --------------------------------------------------------------------------------------
# S4: a flatten whose order does not fill
# --------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S4: a risk flatten is issued once; when its order is rejected at a zero-volume open nothing asks "
    "for it again and the position stays open",
)
def test_s4_a_flatten_rejected_at_a_zero_volume_open_is_asked_for_again(tmp_path: Path) -> None:
    """A long of 1,000 USD on 2,000 USD loses 8 % inside one UTC day: the daily-loss limit (3 % of the day's opening
    equity) asks for a flatten at that close. The next bar has no volume, so the simulator rejects every order
    queued for its open (``docs/BACKTEST_PROTOCOL.md`` §3). A strategy's own exit is sent again at the next close
    because the allocator compares target and position at every close; the flatten is not, because the engine
    returns ``flatten_all`` only at the close of the breach (``cts/risk/engine.py`` ``_on_close``) and the
    strategy's target still equals the position. The limit's action in ``docs/RISK_POLICY.md`` §2 is "flatten"."""
    prices = [100.0] * 10 + [98.0, 92.0] + [92.0] * 18
    bars = [make_bar(i, p, p * 1.001, p * 0.999, p, volume=DEEP) for i, p in enumerate(prices)]
    bars[12] = make_bar(12, 92.0, 92.0, 92.0, 92.0, volume=Decimal(0), quality_flag="zero_volume")
    _, result = run_synthetic(tmp_path, bars, scripted=ScriptedStrategy(SYMBOL, {0: "long"}), trial_id="s4")
    flattens = [d for d in result.decisions if d.source == "risk_flatten"]
    assert [d.decision_time_ms for d in flattens[:1]] == [bars[11].close_time_ms] and flattens[0].approved
    assert result.per_bar[12].position_quantity != 0, "the fixture: the flatten did not fill at the zero-volume open"
    assert result.per_bar[-1].position_quantity == 0, (
        f"{len(result.per_bar) - 12} closes after the daily-loss breach the position is still "
        f"{result.per_bar[-1].position_quantity}; flatten decisions made: {len(flattens)}"
    )


# --------------------------------------------------------------------------------------
# S8: a settlement inside a kline gap
# --------------------------------------------------------------------------------------


def _gapped() -> tuple[list[Bar], MarketData, int]:
    """72 hourly bars with bars 15–17 missing, a settlement every eight hours of the full calendar (so one falls at
    the open of the missing bar 16), and the number of settlements a position held from bar 1 lives through."""
    full = random_walk_bars(72, seed=5, volume=DEEP)
    bars = [b for i, b in enumerate(full) if not 15 <= i <= 17]
    funding = tuple((b.open_time_ms + 5, RATE) for i, b in enumerate(full) if i % 8 == 0)
    data = MarketData(
        symbol=bars[0].symbol,
        interval="1h",
        bars=tuple(bars),
        mark_by_open={b.open_time_ms: b for b in bars},
        funding=funding,
        data_manifest_hash="synthetic-gap",
        source="synthetic",
    )
    held_through = sum(1 for t, _ in funding if t > full[1].open_time_ms)  # the entry fills at the open of bar 1
    return bars, data, held_through


def test_s8_single_symbol_charges_a_settlement_inside_a_kline_gap(tmp_path: Path) -> None:
    """``cts/backtest/harness.py`` asks for the settlements of each bar it holds (``settlements_at_open``,
    ``settlements_later_in``); one that falls where no bar exists was never asked for.

    Fixed at E-71: this was an ``xfail(strict=True)`` proof ("7 settlements charged on a position that lived
    through 8"). The harness now also asks for the settlements between the previous bar's close and this bar's open
    (``MarketData.settlements_in_gap``) and charges them on the position carried through the gap, before the bar's
    fills, as the symbol-set harness does."""
    bars, data, held_through = _gapped()
    assert held_through == 8
    _, result = run_synthetic(
        tmp_path, bars, data=data, scripted=ScriptedStrategy(bars[0].symbol, {0: "long"}), trial_id="s8-single"
    )
    charged = {f.settlement_ms for f in result.funding if f.position_quantity != 0}
    in_gap = [t for t, _ in data.funding if bars[14].close_time_ms < t < bars[15].open_time_ms]
    assert len(in_gap) == 1, "the fixture: exactly one settlement inside the gap"
    assert len(charged) == held_through, (
        f"{len(charged)} settlements charged on a position that lived through {held_through}; "
        f"the one at {in_gap[0]} (inside the gap) is among the charged: {in_gap[0] in charged}"
    )
    # the gap's settlement is charged once, on the quantity carried through the gap, like its neighbours
    (gap_event,) = [f for f in result.funding if f.settlement_ms == in_gap[0]]
    others = {f.position_quantity for f in result.funding if f.settlement_ms != in_gap[0]}
    assert others == {gap_event.position_quantity} and gap_event.payment_usd != 0


def test_s8_without_a_gap_no_settlement_is_asked_for_twice() -> None:
    """The lookup the fix adds returns nothing between two adjacent bars, at the first bar, and for a settlement
    that carries the open's millisecond jitter: on klines without a gap the harness makes the calls it always made."""
    bars = random_walk_bars(24, seed=5, volume=DEEP)
    data = synthetic_market(bars)
    assert data.settlements_in_gap(None, bars[0]) == ()
    assert all(data.settlements_in_gap(a, b) == () for a, b in zip(bars, bars[1:], strict=False))
    assert data.settlements_at_open(bars[8]) != (), "the fixture settles at the open of every eighth bar"
    (in_gap,) = data.settlements_in_gap(bars[6], bars[9])  # bars 7 and 8 missing: the settlement of bar 8's open
    assert in_gap == data.settlements_at_open(bars[8])[0]


def test_s8_the_symbol_set_harness_charges_the_same_settlement(tmp_path: Path) -> None:
    """The fixed point of S8: the same bars, gap and funding through the set harness (BACKTEST_PROTOCOL.md §9.2)."""
    bars, data, held_through = _gapped()
    symbol = bars[0].symbol
    ds = MarketDataSet.from_market_data(
        [data],
        start_ms=bars[0].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=0,
        listed={symbol: (bars[0].open_time_ms, None)},
    )
    _, result = run_set(tmp_path, ds, strategies={symbol: ScriptedStrategy(symbol, {0: "long"})}, strategy="flat")
    charged = [f for f in result.funding if f.position_quantity != 0]
    assert len(charged) == held_through == 8


def test_s9_funding_two_days_old_does_not_stop_an_entry(tmp_path: Path) -> None:
    """Assumption, stated nowhere: the engine refuses an entry when no funding rate is known at all
    (``funding_rate_unknown``) and has no rule for a rate that is old, as it has for a bar that is old
    (``stale_bar_intervals``). A coin whose funding file ends before its klines is traded on with its last rate and
    charged nothing more. Under ``config/risk/h3.yaml`` the delisting window (§7.6, two missing settlement
    intervals) covers the case; under ``phase1.yaml`` nothing does."""
    engine = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(tmp_path / "approvals.db"))
    book = FakeBook(Decimal("2000"))
    bar = _bar(0)
    engine.on_bar(book, market(bar))
    assert engine.evaluate(intent(bar, "buy"), book, market(bar, rate=None)).reasons == ("funding_rate_unknown",)
    old = MarketState(
        bar=bar,
        now_ms=bar.close_time_ms,
        mark_price=bar.close,
        last_funding_rate=RATE,
        last_funding_time_ms=bar.open_time_ms - 48 * MS_PER_HOUR,
    )
    assert engine.evaluate(intent(bar, "buy"), book, old).approved


# --------------------------------------------------------------------------------------
# S12: an error while the run is set up, after its trial is registered
# --------------------------------------------------------------------------------------


def _unusable_limits() -> RiskLimits:
    """Risk limits the loader accepts and the policy refuses: the abnormal-volatility multiple below the policy's
    clear multiple (2.0)."""
    return dataclasses.replace(load_risk_limits(DEFAULT_RISK_CONFIG_PATH), max_realized_vol_multiple=Decimal("1.5"))


def test_s12_single_symbol_set_up_failure_completes_the_row_failed(tmp_path: Path) -> None:
    """``Backtest._run`` builds the ledger, the policy and the structure series before the ``try`` whose ``finally``
    completes the row; ``RiskPolicy`` raises there for these limits, after ``_register``.

    Fixed at E-71: this was an ``xfail(strict=True)`` proof ("the row of a run that never started its loop says
    'running'"). ``run`` now completes a row that ``_run`` left ``running`` as ``failed`` with the error
    (``fail_row_left_running``), and the exception propagates as before."""
    bars = random_walk_bars(50, seed=9, volume=Decimal("5000"))
    spec = make_spec(bars, strategy="flat", variant="default", trial_id="s12-single", risk_limits=_unusable_limits())
    with TrialRegistry(tmp_path / "trials.db") as registry:
        bt = Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry)
        with pytest.raises(PolicyError, match="vol_clear_multiple"):
            bt.run()
        row = registry.get("s12-single")
        assert row is not None, "the trial was registered before the set-up failed"
        assert row.status == "failed", f"the row of a run that never started its loop says {row.status!r}"
        assert registry.trials(status="running") == []
        assert row.error is not None and row.error.startswith("PolicyError: vol_clear_multiple")
        assert row.metrics_json is None, "a run that never started has no metrics"


def test_s12_symbol_set_set_up_failure_completes_the_row_failed(tmp_path: Path) -> None:
    """Fixed at E-71 with the single-symbol harness (the test above): it was an ``xfail(strict=True)`` proof."""
    ds, _ = three_symbol_set(n=60, ccc_bars=60)
    spec = set_spec(ds, registry_of(tmp_path, ds), trial_id="s12-set", risk_limits=_unusable_limits())
    with TrialRegistry(tmp_path / "trials.db") as registry:
        bt = PortfolioBacktest(spec, ds, artifacts_dir=tmp_path, registry=registry)
        with pytest.raises(PolicyError, match="vol_clear_multiple"):
            bt.run()
        row = registry.get("s12-set")
        assert row is not None, "the trial was registered before the set-up failed"
        assert row.status == "failed", f"the row of a run that never started its loop says {row.status!r}"
        assert registry.trials(status="running") == []
        assert row.error is not None and row.error.startswith("PolicyError: vol_clear_multiple")


def test_s12_a_row_the_loop_completed_is_left_as_it_is(tmp_path: Path) -> None:
    """The fix completes only a row that is still ``running``: a run whose own finish recorded ``failed`` or
    ``completed`` keeps that row, its metrics and its error."""
    bars = random_walk_bars(50, seed=9, volume=Decimal("5000"))
    spec = make_spec(bars, strategy="flat", variant="default", trial_id="s12-done")
    with TrialRegistry(tmp_path / "trials.db") as registry:
        Backtest(spec, synthetic_market(bars), artifacts_dir=tmp_path, registry=registry).run()
        done = registry.get("s12-done")
        assert done is not None and done.status == "completed" and done.metrics_json is not None
        fail_row_left_running(registry, "s12-done", RuntimeError("late"))
        assert registry.get("s12-done") == done
        fail_row_left_running(registry, "no-such-trial", RuntimeError("late"))  # nothing to complete: no error


# --------------------------------------------------------------------------------------
# S13 and the listing window: the single-symbol path of the CLI
# --------------------------------------------------------------------------------------


def _cli(tmp_path: Path, trial_id: str, *selection: str) -> list[str]:
    return [
        "--strategy",
        "buy_hold",
        *selection,
        "--symbol-registry",
        str(tmp_path / "symbols.csv"),
        "--hypothesis-id",
        "HX",
        "--trial-id",
        trial_id,
        "--start",
        "2024-01-01",
        "--end",
        "2024-01-02T23:59:59.999Z",
        "--warmup-bars",
        "0",
        "--data-dir",
        str(tmp_path / "data"),
        "--artifacts-dir",
        str(tmp_path / "artifacts"),
        "--registry",
        str(tmp_path / "trials.db"),
        "--quiet",
    ]


def _metrics(tmp_path: Path, trial_id: str) -> dict[str, object]:
    loaded = json.loads((tmp_path / "artifacts" / "runs" / trial_id / "metrics.json").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _listing(tmp_path: Path) -> Path:
    path = tmp_path / "coin.txt"
    path.write_text(f"{COIN}\n", encoding="utf-8")
    return path


def test_s13_single_symbol_cli_trades_a_coin_of_the_registry_it_was_given(tmp_path: Path) -> None:
    """``cts/backtest/__main__.py`` built the ``RunSpec`` of one symbol without ``registry=``; the harness then
    loaded the committed file (``spec.registry if spec.registry is not None else SymbolRegistry.load()``).

    Fixed at E-71: this was an ``xfail(strict=True)`` proof ("buy-and-hold of a listed coin ended with 0 fills and
    rejections {'unknown_symbol': 48}"). The command now hands the harness the registry it loaded, as it does on
    the symbol-set path."""
    _write_store(tmp_path, (COIN,))  # the store and a registry file that lists the coin
    assert cli.main(_cli(tmp_path, "s13-single", "--symbol", COIN)) == 0
    metrics = _metrics(tmp_path, "s13-single")
    assert metrics["status"] == "completed"
    assert metrics["fills"] != 0 and "unknown_symbol" not in json.dumps(metrics["rejection_reasons"]), (
        f"buy-and-hold of a listed coin ended with {metrics['fills']} fills and rejections "
        f"{metrics['rejection_reasons']}"
    )


def test_s13_the_set_path_trades_the_same_coin(tmp_path: Path) -> None:
    """The fixed point of S13: the same store, registry and strategy through ``--symbols-file`` (a one-symbol set),
    which is how every per-coin run of E-71 is made (``docs/E71_PROTOCOL.md`` section 4.3)."""
    _write_store(tmp_path, (COIN,))
    assert cli.main(_cli(tmp_path, "s13-set", "--symbols-file", str(_listing(tmp_path)))) == 0
    metrics = _metrics(tmp_path, "s13-set")
    assert metrics["status"] == "completed" and metrics["fills"] == 1 and metrics["rejection_reasons"] == {}


def _delisted_store(tmp_path: Path) -> None:
    """The fixture store of one coin whose registry row ends its listing after the first of its two days."""
    _write_store(tmp_path, (COIN,))
    write_registry(tmp_path / "symbols.csv", {COIN: (START_MS, START_MS + 24 * MS_PER_HOUR - 1)})


def test_single_symbol_cli_reports_a_window_past_the_delisting_as_a_bad_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fixed at E-71: this was an ``xfail(strict=True)`` proof (``SymbolNotListedError`` left ``main`` as a traceback
    and exit 1). The command now reports it as it reports every bad input: one ``error:`` line and exit 2, before
    any trial is registered."""
    _delisted_store(tmp_path)
    code = cli.main(_cli(tmp_path, "delisted-single", "--symbol", COIN))
    assert code == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "is outside the listed window" in err and err.count("\n") == 1
    with TrialRegistry(tmp_path / "trials.db") as registry:
        assert registry.get("delisted-single") is None


def test_the_set_path_clips_the_same_window_to_the_listing(tmp_path: Path) -> None:
    """The fixed point: through ``--symbols-file`` the request is clipped to the listed day and the run completes."""
    _delisted_store(tmp_path)
    assert cli.main(_cli(tmp_path, "delisted-set", "--symbols-file", str(_listing(tmp_path)))) == 0
    metrics = _metrics(tmp_path, "delisted-set")
    assert metrics["status"] == "completed" and metrics["symbol_bars"] == 24


# --------------------------------------------------------------------------------------
# S14: an exception inside the engine and the exits of the same close
# --------------------------------------------------------------------------------------


class _BookWhoseGrossFails(FakeBook):
    """A book whose gross notional cannot be computed: only an opening intent reaches that line."""

    def gross_notional_usd(self) -> Decimal:
        raise ArithmeticError("gross notional unavailable")


@pytest.mark.xfail(
    strict=True,
    reason="E-71 S14: after an exception on one intent the engine rejects every later intent of that close, "
    "reduce-only exits included",
)
def test_s14_an_exit_is_approved_at_a_close_at_which_another_intent_raised(tmp_path: Path) -> None:
    """``RiskEngine.evaluate`` remembers the close of an exception and answers ``risk_engine_exception_this_bar`` to
    everything after it. The exit below would evaluate without touching the line that failed (a reduce-only intent
    returns before any exposure limit), and ``docs/RISK_POLICY.md`` §4 says of exits that they "are never blocked
    (… every uncertainty resolves to *no new exposure*, never to *no exit*)".

    §5 of the same document states the behaviour as it is ("rejects the intent and every further intent of that
    bar"), so this test proves a conflict between two sentences of the policy and not a slip of the code: which of
    them wins is the owner's decision, and nothing is changed (``docs/e71/defects/README.md``, S14)."""
    engine = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(tmp_path / "approvals.db"))
    book = _BookWhoseGrossFails(Decimal("2000"))
    bar = _bar(0)
    engine.on_bar(book, market(bar))
    book.set_position(SYMBOL, Decimal("0.02"), bar.close)
    opening = engine.evaluate(intent(bar, "buy", "500"), book, market(bar))
    assert not opening.approved and opening.reasons[0].startswith("exception:ArithmeticError")
    exit_ = engine.evaluate(intent(bar, "sell", "1000", reduce_only=True), book, market(bar))
    assert exit_.approved, f"the exit of an open position was rejected with {exit_.reasons}"


# --------------------------------------------------------------------------------------
# S18: an order type nothing executes
# --------------------------------------------------------------------------------------


def test_s18_an_order_type_the_venue_cannot_honour_is_refused(venue: Venue) -> None:
    """``OrderIntent`` admits ``order_type = "limit"`` with a limit price. ``cts/risk/engine.py`` only wrote the
    type to the audit line and ``cts/execution`` never reads it, so a buy limited to 40,000 filled near 50,010.
    ``docs/BACKTEST_PROTOCOL.md`` §2 says limit orders are "not in Phase 1"; no strategy or allocator emits one
    today, so the path is latent, and failing closed means refusing the intent.

    Fixed at E-71: this was an ``xfail(strict=True)`` proof ("a buy limited to 40000 was approved and filled at
    50010.000000"). The engine now refuses an opening intent whose type is not ``market``
    (``order_type_not_executed``)."""
    bar = _bar(0)
    venue.on_bar(bar)
    limit = OrderIntent(
        decision_time_ms=bar.close_time_ms,
        symbol=SYMBOL,
        strategy_id="test/limit",
        side="buy",
        notional_usd=Decimal("1000"),
        reduce_only=False,
        order_type="limit",
        limit_price=Decimal("40000"),
    )
    decision = venue.engine.evaluate(limit, venue.book, market(bar))
    price = None
    if decision.approved:
        venue.oms.submit(decision)
        price = venue.sim.on_bar_open(_bar(1))[0].price
    assert not decision.approved, f"a buy limited to 40000 was approved and filled at {price}"
    assert decision.reasons == ("order_type_not_executed",) and venue.engine.ledger.count() == 0


def test_s18_a_market_order_and_an_exit_are_decided_as_before(venue: Venue) -> None:
    """What the fix leaves alone: a market intent is evaluated by every limit as it was, and a reduce-only intent
    returns before the new line whatever its type, because exits are never blocked (``docs/RISK_POLICY.md`` §4); a
    reduce-only limit intent, which nothing emits, is still approved and still goes out as the market exit the
    simulator executes."""
    bar = _bar(0)
    venue.on_bar(bar)
    opened = venue.engine.evaluate(intent(bar, "buy", "1000"), venue.book, market(bar))
    assert opened.approved and opened.reasons == ()
    venue.oms.submit(opened)
    venue.sim.on_bar_open(_bar(1))
    venue.on_bar(_bar(1))
    exit_ = OrderIntent(
        decision_time_ms=_bar(1).close_time_ms,
        symbol=SYMBOL,
        strategy_id="test/limit",
        side="sell",
        notional_usd=Decimal("1000"),
        reduce_only=True,
        order_type="limit",
        limit_price=Decimal("60000"),
    )
    assert venue.engine.evaluate(exit_, venue.book, market(_bar(1))).approved
    # the new refusal comes before the other limits of an opening intent, which a market intent still meets
    halted_first = RiskEngine(RiskPolicy.from_yaml(), ApprovalLedger(venue.engine.ledger.path.parent / "b.db"))
    book = FakeBook(Decimal("2000"))
    halted_first.on_bar(book, market(bar))
    limit = dataclasses.replace(exit_, decision_time_ms=bar.close_time_ms, side="buy", reduce_only=False)
    assert halted_first.evaluate(limit, book, market(bar, rate=None)).reasons == ("order_type_not_executed",)
    assert halted_first.evaluate(intent(bar, "buy"), book, market(bar, rate=None)).reasons == ("funding_rate_unknown",)


# --------------------------------------------------------------------------------------
# where the fixes and the open entries are recorded
# --------------------------------------------------------------------------------------


def test_the_fixes_and_the_open_entries_are_recorded() -> None:
    """The record of the class-I fixes is ``docs/BACKTEST_PROTOCOL.md`` §13 (what was, what is now, the test), the new
    refusal is in ``docs/RISK_POLICY.md`` §5, and the register names every proof that is still expected to fail.
    When this test was written no block was appended to ``docs/decisions/program_closure.md``: the task prompt closed
    every existing file of that directory. On 2026-11-18 the owner had the dated E-71 block appended («اضافه کن»,
    "add it"); ``tests/test_e71_closing_record.py`` pins it. Nothing this test asserts changed."""
    root = Path(__file__).resolve().parent.parent
    protocol = (root / "docs" / "BACKTEST_PROTOCOL.md").read_text(encoding="utf-8")
    section = protocol.split("## 13. Defects fixed at E-71")[1]
    for item in ("(S8)", "(S12)", "(S13)", "outside the symbol's listing", "(S18)", "`order_type_not_executed`"):
        assert item in section, item
    assert "**Found and not changed at E-71" in section
    for entry in ("(S1)", "(S2)", "(S3)", "(S4)", "(S14)"):
        assert entry in section.split("**Found and not changed at E-71")[1], entry
    policy = (root / "docs" / "RISK_POLICY.md").read_text(encoding="utf-8")
    assert "is rejected `order_type_not_executed`" in policy
    assert "rejects the intent and every further intent of that bar" in policy, "§5 as it was: S14 is not decided"
    register = (root / "docs" / "e71" / "defects" / "README.md").read_text(encoding="utf-8")
    source = Path(__file__).read_text(encoding="utf-8")
    mark = "@pytest.mark." + "xfail("  # in two parts, so that this line is not counted as a mark
    still_failing = [block.split("def ")[1].split("(")[0] for block in source.split(mark)[1:]]
    assert len(still_failing) == 6 and all(name in register for name in still_failing), still_failing
