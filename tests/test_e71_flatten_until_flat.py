"""E-71, defect S4 as an opt-in rule: ``flatten_until_flat`` (the owner's decision of 2026-11-17).

``docs/e71/defects/README.md`` (S4) proves that a risk flatten is asked for once, at the close of the breach: when the
next bar has no volume the venue rejects the exit, nothing asks again, and the position stays open while the engine
reports the halt. It never happened in a run of E-71, and whether it happened in a recorded run on validation data
cannot be shown, so the rule is a key of the risk file that no recorded run's file sets. This file pins both halves:

* **unset, nothing moves**: the engine never reports an outstanding flatten, the policy snapshot and ``config.json``
  do not name the key, and both harnesses leave the position open exactly as the ``xfail(strict)`` proof of
  ``tests/test_e71_defects.py`` records;
* **set, the flatten lasts until the book is flat**: while the breach holds and a position is open, the engine says
  so at every close, and the harness sends one more reduce-only exit for each position that has no order waiting.
  An exit that is still queued behind a gap in a symbol's bars is not doubled. It only ever adds exits.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.result import BacktestResult
from cts.config.loader import (
    FLATTEN_RISK_LIMIT_KEYS,
    OPT_IN_RISK_LIMIT_KEYS,
    OPTIONAL_RISK_LIMIT_KEYS,
    PHASE2_RISK_LIMIT_KEYS,
    RISK_LIMIT_KEYS,
    SAME_CLOSE_RISK_LIMIT_KEYS,
    ConfigError,
    RiskLimits,
    load_risk_limits,
    load_yaml,
)
from cts.core.time import interval_to_ms
from cts.core.types import Bar
from cts.data.symbol_registry import DEFAULT_REGISTRY_PATH, SymbolRegistry
from cts.risk.engine import RiskActions, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, RiskPolicy
from tests.harness_helpers import ScriptedStrategy, make_spec, run_synthetic
from tests.portfolio_helpers import market_of
from tests.risk_helpers import SYMBOL, FakeBook, market
from tests.synthetic import make_bar, random_walk_bars
from tests.test_portfolio_harness import run_set

KEY = "flatten_until_flat"
ROOT = Path(__file__).resolve().parent.parent
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds on a 1,000 USD order
PRICE = Decimal(50000)


def _limits(value: object = True, **more: object) -> RiskLimits:
    """``config/risk/phase1.yaml`` with the key added (the file itself is never touched)."""
    doc = dict(load_yaml(DEFAULT_RISK_CONFIG_PATH))
    limits = doc["limits"]
    assert isinstance(limits, dict)
    doc["limits"] = {**limits, KEY: value, **more}
    return RiskLimits.from_mapping(doc, source="<phase1 + flatten until flat>")


def _engine(tmp_path: Path, limits: RiskLimits | None = None, name: str = "engine") -> RiskEngine:
    policy = RiskPolicy(
        limits=limits if limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        registry=SymbolRegistry.load(DEFAULT_REGISTRY_PATH),
        interval_ms=interval_to_ms("1h"),
    )
    return RiskEngine(policy, ApprovalLedger(tmp_path / f"{name}.db"))


def _bar(i: int) -> Bar:
    return make_bar(i, 50_000.0, 50_050.0, 49_950.0, 50_000.0)


def _closes(engine: RiskEngine, book: FakeBook, equities: dict[int, int], upto: int) -> dict[int, RiskActions]:
    """``on_bar`` at every close 0..upto; the book's equity changes at the closes ``equities`` names."""
    seen: dict[int, RiskActions] = {}
    for i in range(upto + 1):
        if i in equities:
            book.equity_usd = Decimal(equities[i])
        seen[i] = engine.on_bar(book, market(_bar(i)))
    return seen


def _long_book() -> FakeBook:
    book = FakeBook(Decimal(2000))
    book.set_position(SYMBOL, Decimal("0.02"), PRICE)
    return book


# --------------------------------------------------------------------------------------
# the key
# --------------------------------------------------------------------------------------


def test_the_key_is_a_group_of_its_own_and_no_risk_file_sets_it() -> None:
    assert tuple(FLATTEN_RISK_LIMIT_KEYS) == (KEY,)
    assert tuple(OPT_IN_RISK_LIMIT_KEYS) == (*SAME_CLOSE_RISK_LIMIT_KEYS, KEY), "a set key is listed in this order"
    assert not set(FLATTEN_RISK_LIMIT_KEYS) & (
        set(RISK_LIMIT_KEYS) | set(OPTIONAL_RISK_LIMIT_KEYS) | set(PHASE2_RISK_LIMIT_KEYS)
    )
    files = sorted((ROOT / "config" / "risk").glob("*.yaml"))
    assert len(files) >= 5
    for path in files:
        limits = load_risk_limits(path)
        assert limits.flatten_until_flat is None and limits.reasks_flatten is False, path.name


def test_unset_nothing_names_it_and_set_everything_does() -> None:
    plain = RiskPolicy.from_yaml()
    assert KEY not in plain.snapshot() and plain.reasks_flatten is False
    record = make_spec(random_walk_bars(40, seed=1)).config_record()["risk"]
    assert isinstance(record, dict) and KEY not in record["limits"]
    limits = _limits()
    assert limits.flatten_until_flat is True and limits.reasks_flatten is True
    assert limits.config_hash != load_risk_limits(DEFAULT_RISK_CONFIG_PATH).config_hash
    policy = RiskPolicy(limits=limits, registry=plain.registry, interval_ms=plain.interval_ms)
    assert policy.snapshot()[KEY] is True and policy.policy_hash != plain.policy_hash
    record = make_spec(random_walk_bars(40, seed=1), risk_limits=limits).config_record()["risk"]
    assert isinstance(record, dict) and record["limits"][KEY] is True
    for bad in (1, 0, "true", None):
        with pytest.raises(ConfigError, match="must be true or false"):
            _limits(bad)
    assert _limits(False).reasks_flatten is False


# --------------------------------------------------------------------------------------
# the engine: when a flatten is outstanding
# --------------------------------------------------------------------------------------


def test_unset_the_engine_never_reports_an_outstanding_flatten(tmp_path: Path) -> None:
    """A daily-loss breach at close 1 asks for the flatten; the position is still there at every later close of the
    day, and as every recorded run's file configures the engine, it says nothing more about it."""
    for engine in (_engine(tmp_path), _engine(tmp_path, _limits(False), name="false")):
        seen = _closes(engine, _long_book(), {1: 1900}, upto=5)
        assert seen[1].flatten_all and "daily_loss_limit" in seen[1].reasons[0]
        assert not any(a.flatten_all for i, a in seen.items() if i != 1)
        assert not any(a.flatten_outstanding for a in seen.values())


def test_set_a_daily_loss_flatten_is_outstanding_until_the_book_is_flat_or_the_day_ends(tmp_path: Path) -> None:
    engine = _engine(tmp_path, _limits())
    book = _long_book()
    seen = _closes(engine, book, {1: 1900}, upto=3)
    assert seen[1].flatten_all and not seen[1].flatten_outstanding, "the close of the breach asks, as it always did"
    assert seen[2].flatten_outstanding and seen[3].flatten_outstanding
    assert not seen[2].flatten_all and seen[2].reasons == (), "nothing else about the close changes"
    book.set_position(SYMBOL, Decimal(0), PRICE)
    assert not engine.on_bar(book, market(_bar(4))).flatten_outstanding, "flat: nothing is outstanding"
    book.set_position(SYMBOL, Decimal("0.02"), PRICE)
    assert engine.on_bar(book, market(_bar(5))).flatten_outstanding
    next_day = engine.on_bar(book, market(_bar(24)))
    assert not next_day.flatten_outstanding and not next_day.new_exposure_blocked, "a new UTC day ends the breach"


def test_set_a_halt_and_a_stop_keep_the_flatten_outstanding(tmp_path: Path) -> None:
    """A permanent halt (``phase1.yaml``) holds for the rest of the run, so the flatten stays outstanding while the
    position is open. With a cooldown the halt ends, and with it the claim on the position, unless the final stop
    has been reached, which never ends."""
    permanent = _engine(tmp_path, _limits())
    seen = _closes(permanent, _long_book(), {1: 1680}, upto=60)
    assert seen[1].flatten_all and seen[1].halted
    assert all(seen[i].flatten_outstanding and seen[i].halted for i in range(2, 61))
    resumable = _limits(drawdown_halt_cooldown_hours=48, drawdown_stop_pct=25.0)
    cooled = _closes(_engine(tmp_path, resumable, name="cooldown"), _long_book(), {1: 1680}, upto=60)
    assert all(cooled[i].flatten_outstanding for i in (2, 24, 48)), "halted through the cooldown"
    assert (
        cooled[49].resumed and not cooled[49].halted and not any(cooled[i].flatten_outstanding for i in range(49, 61))
    )
    stopped = _closes(_engine(tmp_path, resumable, name="stop"), _long_book(), {1: 1480}, upto=60)
    assert stopped[1].flatten_all and stopped[1].stopped
    assert all(stopped[i].flatten_outstanding and stopped[i].stopped for i in range(2, 61))


# --------------------------------------------------------------------------------------
# the single-symbol harness: the scenario of the defect proof
# --------------------------------------------------------------------------------------


def _breach_then_no_volume(tmp_path: Path, limits: RiskLimits | None, trial_id: str) -> BacktestResult:
    """``test_s4_a_flatten_rejected_at_a_zero_volume_open_is_asked_for_again``: a long of 1,000 USD on 2,000 USD
    loses 8 % inside one UTC day, and the bar after the daily-loss breach has no volume."""
    prices = [100.0] * 10 + [98.0, 92.0] + [92.0] * 18
    bars = [make_bar(i, p, p * 1.001, p * 0.999, p, volume=DEEP) for i, p in enumerate(prices)]
    bars[12] = make_bar(12, 92.0, 92.0, 92.0, 92.0, volume=Decimal(0), quality_flag="zero_volume")
    kw: dict[str, object] = {"trial_id": trial_id}
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_synthetic(tmp_path, bars, scripted=ScriptedStrategy(SYMBOL, {0: "long"}), **kw)
    return result


def test_unset_the_position_stays_open_as_the_proof_records(tmp_path: Path) -> None:
    result = _breach_then_no_volume(tmp_path, None, "s4-unset")
    flattens = [d for d in result.decisions if d.source == "risk_flatten"]
    assert (
        len(flattens) == 1 and flattens[0].approved and flattens[0].decision_time_ms == result.per_bar[11].close_time_ms
    )
    assert all(row.position_quantity != 0 for row in result.per_bar[1:]), "open to the end of the run"


def test_set_the_flatten_is_asked_again_and_fills_at_the_next_open(tmp_path: Path) -> None:
    result = _breach_then_no_volume(tmp_path, _limits(), "s4-set")
    flattens = [d for d in result.decisions if d.source == "risk_flatten"]
    closes = [row.close_time_ms for row in result.per_bar]
    assert [d.decision_time_ms for d in flattens] == [closes[11], closes[12]], "once at the breach, once more"
    assert all(d.approved and d.reduce_only for d in flattens)
    assert result.per_bar[12].position_quantity != 0, "the fixture: the first exit did not fill at the empty open"
    assert all(row.position_quantity == 0 for row in result.per_bar[13:24]), "flat for the rest of the UTC day"
    extra = [d for d in result.decisions if d.decision_time_ms == closes[12]]
    assert [d.source for d in extra] == ["risk_flatten"], "the close of the second ask sends nothing but the exit"
    assert result.per_bar[-1].position_quantity > 0, "the next day the rule holds its target again, as it would"


# --------------------------------------------------------------------------------------
# the symbol-set harness: an empty bar, and a gap behind which the exit is still queued
# --------------------------------------------------------------------------------------


def _two_coins(tmp_path: Path, limits: RiskLimits | None, trial_id: str, *, after_breach: str) -> object:
    """AAAUSDT flat at 100, BBBUSDT loses 8 % by close 11 (a daily-loss breach of the two-coin book). BBBUSDT's bar
    12 has no volume (``empty``) or does not exist (``gap``)."""
    flat = [make_bar(i, 100.0, 100.1, 99.9, 100.0, symbol="AAAUSDT", volume=DEEP) for i in range(30)]
    prices = [100.0] * 10 + [98.0, 92.0] + [92.0] * 18
    falling = [make_bar(i, p, p * 1.001, p * 0.999, p, symbol="BBBUSDT", volume=DEEP) for i, p in enumerate(prices)]
    if after_breach == "empty":
        falling[12] = make_bar(
            12, 92.0, 92.0, 92.0, 92.0, symbol="BBBUSDT", volume=Decimal(0), quality_flag="zero_volume"
        )
    else:
        del falling[12]
    ds = MarketDataSet.from_market_data(
        [market_of(flat), market_of(falling)],
        start_ms=flat[0].open_time_ms,
        end_ms=flat[-1].close_time_ms,
        warmup_bars=0,
        listed={"AAAUSDT": (flat[0].open_time_ms, None), "BBBUSDT": (falling[0].open_time_ms, None)},
    )
    kw: dict[str, object] = {"trial_id": trial_id}
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_set(tmp_path, ds, **kw)
    return result


def _flattens(result: object, symbol: str) -> list[int]:
    return [d.decision_time_ms for d in result.decisions if d.source == "risk_flatten" and d.symbol == symbol]  # type: ignore[attr-defined]


def _quantities(result: object, symbol: str) -> dict[int, Decimal]:
    start = min(row.close_time_ms for row in result.per_bar)  # type: ignore[attr-defined]
    hour = interval_to_ms("1h")
    return {
        (row.close_time_ms - start) // hour: row.position_quantity
        for row in result.per_bar  # type: ignore[attr-defined]
        if row.symbol == symbol
    }


def test_a_set_run_asks_again_after_an_empty_bar_only_with_the_key(tmp_path: Path) -> None:
    unset = _two_coins(tmp_path / "u", None, "s4-set-unset", after_breach="empty")
    assert len(_flattens(unset, "AAAUSDT")) == len(_flattens(unset, "BBBUSDT")) == 1
    held = _quantities(unset, "BBBUSDT")
    assert held[12] != 0 and held[23] != 0, "as it was: the coin whose exit met the empty bar stays open"
    assert _quantities(unset, "AAAUSDT")[12] == 0, "the other coin's exit filled"
    with_key = _two_coins(tmp_path / "k", _limits(), "s4-set-set", after_breach="empty")
    asked = _flattens(with_key, "BBBUSDT")
    assert len(asked) == 2 and asked[1] - asked[0] == interval_to_ms("1h") and len(_flattens(with_key, "AAAUSDT")) == 1
    held = _quantities(with_key, "BBBUSDT")
    assert held[12] != 0 and all(held[i] == 0 for i in range(13, 24))


def test_an_exit_still_queued_behind_a_gap_is_not_doubled(tmp_path: Path) -> None:
    """BBBUSDT has no bar 12. Its exit waits in the queue for bar 13 and fills there. The flatten is outstanding at
    close 12, but an order is waiting, so nothing more is sent: with the key and without it the run is the same."""
    unset = _two_coins(tmp_path / "u", None, "s4-gap-unset", after_breach="gap")
    with_key = _two_coins(tmp_path / "k", _limits(), "s4-gap-set", after_breach="gap")
    for result in (unset, with_key):
        assert len(_flattens(result, "BBBUSDT")) == 1
        held = _quantities(result, "BBBUSDT")
        assert 12 not in held and held[11] != 0 and all(held[i] == 0 for i in range(13, 24))
    assert [(d.symbol, d.side, d.approved_notional_usd, d.reasons) for d in with_key.decisions] == [  # type: ignore[attr-defined]
        (d.symbol, d.side, d.approved_notional_usd, d.reasons)
        for d in unset.decisions  # type: ignore[attr-defined]
    ]
