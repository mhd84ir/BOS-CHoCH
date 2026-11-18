"""E-71, defect S14 as an opt-in rule: ``exits_decided_after_exception`` (the owner's decision of 2026-11-18).

``docs/e71/defects/README.md`` (S14) proves that two sentences of ``docs/RISK_POLICY.md`` disagree. §5 says an
exception inside ``evaluate`` "rejects the intent and every further intent of that bar"; §4 says a reduce-only exit is
never blocked. The code follows §5, so an exit that would evaluate without touching the line that raised is rejected
with everything else of that close. No run of E-71 records an engine exception, and whether one happened in a recorded
run on validation data cannot be shown for every row, so the rule is a key of the risk file that no recorded run's file
sets. This file pins both halves:

* **unset, nothing moves**: after an exception every further intent of that close is rejected
  ``risk_engine_exception_this_bar``, an exit included, exactly as the ``xfail(strict)`` proof of
  ``tests/test_e71_defects.py`` records; the policy snapshot and ``config.json`` do not name the key;
* **set, an exit is decided after the exception**: a reduce-only intent that arrives after the exception is evaluated
  as any exit is, approved when it reduces a position on the right side and rejected with its own exception when it
  raises. An intent that opens or increases exposure is rejected as before. It only ever adds exits.
"""

from __future__ import annotations

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.config.loader import (
    EXCEPTION_RISK_LIMIT_KEYS,
    FLATTEN_RISK_LIMIT_KEYS,
    OPT_IN_RISK_LIMIT_KEYS,
    OPTIONAL_RISK_LIMIT_KEYS,
    PHASE2_RISK_LIMIT_KEYS,
    RISK_LIMIT_KEYS,
    SAME_CLOSE_RISK_LIMIT_KEYS,
    WARMUP_RISK_LIMIT_KEYS,
    ConfigError,
    RiskLimits,
    load_risk_limits,
    load_yaml,
)
from cts.core.time import interval_to_ms
from cts.core.types import Bar, OrderIntent
from cts.data.symbol_registry import DEFAULT_REGISTRY_PATH, SymbolRegistry
from cts.research import e71_defect_effects as effects
from cts.research import e71_launcher as launcher
from cts.risk.audit import AuditLog
from cts.risk.engine import MarketState, PortfolioView, RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, RiskPolicy
from tests.harness_helpers import ScriptedStrategy, make_spec, run_synthetic
from tests.portfolio_helpers import market_of
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import make_bar, random_walk_bars
from tests.test_portfolio_harness import run_set

KEY = "exits_decided_after_exception"
ROOT = Path(__file__).resolve().parent.parent
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds on a 1,000 USD order
AFTER = ("risk_engine_exception_this_bar",)  # what the engine answers to every further intent of the close


def _limits(value: object = True, **more: object) -> RiskLimits:
    """``config/risk/phase1.yaml`` with the key added (the file itself is never touched)."""
    doc = dict(load_yaml(DEFAULT_RISK_CONFIG_PATH))
    limits = doc["limits"]
    assert isinstance(limits, dict)
    doc["limits"] = {**limits, KEY: value, **more}
    return RiskLimits.from_mapping(doc, source="<phase1 + exits decided after an exception>")


def _engine(
    tmp_path: Path, limits: RiskLimits | None = None, name: str = "engine", audit: AuditLog | None = None
) -> RiskEngine:
    policy = RiskPolicy(
        limits=limits if limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        registry=SymbolRegistry.load(DEFAULT_REGISTRY_PATH),
        interval_ms=interval_to_ms("1h"),
    )
    return RiskEngine(policy, ApprovalLedger(tmp_path / f"{name}.db"), audit)


def _bar(i: int) -> Bar:
    return make_bar(i, 50_000.0, 50_050.0, 49_950.0, 50_000.0)


class _BookWhoseGrossFails(FakeBook):
    """A book whose gross notional cannot be computed: only an opening intent reaches that line."""

    def gross_notional_usd(self) -> Decimal:
        raise ArithmeticError("gross notional unavailable")


def _long_book_whose_gross_fails(engine: RiskEngine, bar: Bar, quantity: str = "0.02") -> _BookWhoseGrossFails:
    """The scenario of the defect proof: a long position, and an engine that has seen the close."""
    book = _BookWhoseGrossFails(Decimal(2000))
    engine.on_bar(book, market(bar))
    book.set_position(SYMBOL, Decimal(quantity), bar.close)
    return book


# --------------------------------------------------------------------------------------
# the key
# --------------------------------------------------------------------------------------


def test_the_key_is_a_group_of_its_own_and_no_risk_file_sets_it() -> None:
    assert tuple(EXCEPTION_RISK_LIMIT_KEYS) == (KEY,)
    assert tuple(OPT_IN_RISK_LIMIT_KEYS) == (
        *SAME_CLOSE_RISK_LIMIT_KEYS,
        *FLATTEN_RISK_LIMIT_KEYS,
        *WARMUP_RISK_LIMIT_KEYS,
        KEY,
    )
    assert not set(EXCEPTION_RISK_LIMIT_KEYS) & (
        set(RISK_LIMIT_KEYS) | set(OPTIONAL_RISK_LIMIT_KEYS) | set(PHASE2_RISK_LIMIT_KEYS)
    )
    files = sorted((ROOT / "config" / "risk").glob("*.yaml"))
    assert len(files) >= 5
    for path in files:
        limits = load_risk_limits(path)
        assert limits.exits_decided_after_exception is None, path.name
        assert limits.decides_exits_after_exception is False, path.name


def test_unset_nothing_names_it_and_set_everything_does() -> None:
    plain = RiskPolicy.from_yaml()
    assert KEY not in plain.snapshot() and plain.decides_exits_after_exception is False
    record = make_spec(random_walk_bars(40, seed=1)).config_record()["risk"]
    assert isinstance(record, dict) and KEY not in record["limits"]
    limits = _limits()
    assert limits.exits_decided_after_exception is True and limits.decides_exits_after_exception is True
    assert limits.config_hash != load_risk_limits(DEFAULT_RISK_CONFIG_PATH).config_hash
    policy = RiskPolicy(limits=limits, registry=plain.registry, interval_ms=plain.interval_ms)
    assert policy.snapshot()[KEY] is True and policy.policy_hash != plain.policy_hash
    record = make_spec(random_walk_bars(40, seed=1), risk_limits=limits).config_record()["risk"]
    assert isinstance(record, dict) and record["limits"][KEY] is True
    for bad in (1, 0, "true", None):
        with pytest.raises(ConfigError, match="must be true or false"):
            _limits(bad)
    assert _limits(False).decides_exits_after_exception is False


# --------------------------------------------------------------------------------------
# the engine
# --------------------------------------------------------------------------------------


def test_unset_the_exit_is_rejected_as_the_proof_records(tmp_path: Path) -> None:
    """``test_s14_an_exit_is_approved_at_a_close_at_which_another_intent_raised``: as every recorded run's file
    configures the engine, and with the key set to false, the exit is answered as everything after the exception
    is."""
    for limits, name in ((None, "unset"), (_limits(False), "false")):
        engine = _engine(tmp_path, limits, name=name)
        bar = _bar(0)
        book = _long_book_whose_gross_fails(engine, bar)
        opening = engine.evaluate(intent(bar, "buy", "500"), book, market(bar))
        assert not opening.approved and opening.reasons[0].startswith("exception:ArithmeticError")
        exit_ = engine.evaluate(intent(bar, "sell", "1000", reduce_only=True), book, market(bar))
        assert not exit_.approved and exit_.reasons == AFTER
        assert engine.ledger.count() == 0


def test_set_the_exit_is_decided_and_an_opening_is_refused_as_before(tmp_path: Path) -> None:
    engine = _engine(tmp_path, _limits())
    bar = _bar(0)
    book = _long_book_whose_gross_fails(engine, bar)
    opening = engine.evaluate(intent(bar, "buy", "500"), book, market(bar))
    assert not opening.approved and opening.reasons[0].startswith("exception:ArithmeticError")
    exit_ = engine.evaluate(intent(bar, "sell", "1000", reduce_only=True), book, market(bar))
    assert exit_.approved and exit_.reasons == () and exit_.approved_notional_usd == Decimal(1000)
    for side in ("buy", "sell"):
        again = engine.evaluate(intent(bar, side, "500"), book, market(bar))
        assert not again.approved and again.reasons == AFTER, "nothing that opens or increases exposure passes"
    assert engine.ledger.count() == 1, "one order was minted: the exit"


def test_set_the_next_close_decides_as_any_close_does(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The registry fails for one intent, as in ``tests/test_risk_bypass.py::test_risk_exception_fails_closed``. The
    exit of that close is decided, the close stays closed to new exposure, and the next one is an ordinary close."""

    def boom(symbol: str) -> object:
        raise RuntimeError("registry exploded")

    engine = _engine(tmp_path, _limits())
    bar, book = _bar(0), FakeBook(Decimal(2000))
    engine.on_bar(book, market(bar))
    book.set_position(SYMBOL, Decimal("0.01"), bar.close)
    with monkeypatch.context() as patch:
        patch.setattr(engine.policy.registry, "get", boom)
        first = engine.evaluate(intent(bar, "buy", "400"), book, market(bar))
    assert first.reasons == ("exception:RuntimeError:registry exploded",)
    exit_ = engine.evaluate(intent(bar, "sell", "500", reduce_only=True), book, market(bar))
    assert exit_.approved and exit_.approved_notional_usd == Decimal(500)
    assert engine.evaluate(intent(bar, "buy", "400"), book, market(bar)).reasons == AFTER
    nxt = _bar(1)
    engine.on_bar(book, market(nxt))
    assert engine.evaluate(intent(nxt, "buy", "400"), book, market(nxt)).approved
    assert engine.ledger.count() == 2


def test_set_an_exit_that_raises_is_rejected_with_its_own_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The key lets an exit be evaluated; it does not approve one. An exit whose own evaluation raises is rejected
    with the exception's text, and the exit after it is evaluated in its turn."""
    engine = _engine(tmp_path, _limits())
    bar, book = _bar(0), FakeBook(Decimal(2000))
    engine.on_bar(book, market(bar))
    book.set_position(SYMBOL, Decimal("0.01"), bar.close)
    real = engine.policy.registry.get
    asked: list[str] = []

    def fails_twice(symbol: str) -> object:
        asked.append(symbol)
        if len(asked) <= 2:
            raise RuntimeError("registry exploded")
        return real(symbol)

    monkeypatch.setattr(engine.policy.registry, "get", fails_twice)
    opening = engine.evaluate(intent(bar, "buy", "400"), book, market(bar))
    failed = engine.evaluate(intent(bar, "sell", "500", reduce_only=True), book, market(bar))
    assert opening.reasons == failed.reasons == ("exception:RuntimeError:registry exploded",)
    decided = engine.evaluate(intent(bar, "sell", "500", reduce_only=True), book, market(bar))
    assert decided.approved and len(asked) == 3 and engine.ledger.count() == 1


def test_set_nothing_but_an_exit_of_an_open_position_passes(tmp_path: Path) -> None:
    """What is let through is the rule for exits (``docs/RISK_POLICY.md`` §4) and no more of the engine: a
    reduce-only intent with no position, or on the wrong side, is rejected for that, and one larger than the position
    is cut to it. No exposure can be added by an intent that calls itself reduce-only."""
    engine = _engine(tmp_path, _limits())
    bar = _bar(0)
    book = _BookWhoseGrossFails(Decimal(2000))
    engine.on_bar(book, market(bar))
    opening = engine.evaluate(intent(bar, "buy", "500"), book, market(bar))
    assert opening.reasons[0].startswith("exception:ArithmeticError")
    flat = engine.evaluate(intent(bar, "sell", "500", reduce_only=True), book, market(bar))
    assert flat.reasons == ("reduce_only_without_position",)
    book.set_position(SYMBOL, Decimal("0.01"), bar.close)
    wrong = engine.evaluate(intent(bar, "buy", "500", reduce_only=True), book, market(bar))
    assert wrong.reasons == ("reduce_only_wrong_side",)
    cut = engine.evaluate(intent(bar, "sell", "900", reduce_only=True), book, market(bar))
    assert cut.approved and cut.approved_notional_usd == Decimal(500) and cut.reasons == ("reduced:position_notional",)
    assert engine.ledger.count() == 1


def test_the_state_and_the_audit_line_are_what_they_were_but_for_the_decision(tmp_path: Path) -> None:
    """The rule keeps no state of its own: the saved state has the keys it had, and the close of the exception is
    remembered as before. Every call is audited as before; the audit line of the exit says what was decided, and
    names the key only under a policy that sets it."""
    seen: dict[str, tuple[dict[str, object], list[dict[str, object]]]] = {}
    for limits, name in ((None, "unset"), (_limits(), "set")):
        path = tmp_path / f"{name}.jsonl"
        log = AuditLog(path)
        engine = _engine(tmp_path, limits, name=name, audit=log)
        bar = _bar(0)
        book = _long_book_whose_gross_fails(engine, bar)
        engine.evaluate(intent(bar, "buy", "500"), book, market(bar))
        engine.evaluate(intent(bar, "sell", "1000", reduce_only=True), book, market(bar))
        log.close()
        seen[name] = (dict(engine.state_dict()), [r for r in AuditLog.read(path) if r["kind"] == "decision"])
    (unset_state, unset_lines), (set_state, set_lines) = seen["unset"], seen["set"]
    assert set(unset_state) == set(set_state)
    assert unset_state["exception_bar_ms"] == set_state["exception_bar_ms"] == _bar(0).close_time_ms
    assert unset_state["evaluations"] == set_state["evaluations"] == 2
    assert (unset_state["mints"], set_state["mints"]) == (0, 1)
    assert len(unset_lines) == len(set_lines) == 2
    for lines, approved, reasons in ((unset_lines, False, list(AFTER)), (set_lines, True, [])):
        decision, limits_seen = lines[1]["decision"], lines[1]["limits"]
        assert isinstance(decision, dict) and isinstance(limits_seen, dict)
        assert decision["approved"] is approved and decision["reasons"] == reasons
        assert (KEY in limits_seen) is approved
    for a, b in zip(unset_lines, set_lines, strict=True):
        assert a["intent"] == b["intent"] and a["market"] == b["market"]


# --------------------------------------------------------------------------------------
# the symbol-set harness: a flatten, and a strategy's exit, behind another coin's exception
# --------------------------------------------------------------------------------------


def _fail(monkeypatch: pytest.MonkeyPatch, symbol: str, close_ms: int) -> None:
    """The engine cannot evaluate an intent of ``symbol`` at the close ``close_ms``: it raises inside ``evaluate``,
    which answers as it answers any exception. Every other intent is evaluated by the engine as it is."""
    real = RiskEngine._evaluate

    def failing(self: RiskEngine, it: OrderIntent, book: PortfolioView, state: MarketState) -> object:
        if it.symbol == symbol and state.now_ms == close_ms:
            raise RuntimeError("state unavailable")
        return real(self, it, book, state)

    monkeypatch.setattr(RiskEngine, "_evaluate", failing)


def _coins(prices: list[float]) -> tuple[list[Bar], list[Bar]]:
    """AAAUSDT flat at 100 and BBBUSDT on ``prices``, 30 bars each from the first hour of a UTC day."""
    first = [make_bar(i, 100.0, 100.1, 99.9, 100.0, symbol="AAAUSDT", volume=DEEP) for i in range(30)]
    second = [make_bar(i, p, p * 1.001, p * 0.999, p, symbol="BBBUSDT", volume=DEEP) for i, p in enumerate(prices)]
    return first, second


def _set_run(tmp_path: Path, coins: tuple[list[Bar], list[Bar]], limits: RiskLimits | None, **kw: object) -> object:
    first, second = coins
    ds = MarketDataSet.from_market_data(
        [market_of(first), market_of(second)],
        start_ms=first[0].open_time_ms,
        end_ms=first[-1].close_time_ms,
        warmup_bars=0,
        listed={"AAAUSDT": (first[0].open_time_ms, None), "BBBUSDT": (second[0].open_time_ms, None)},
    )
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_set(tmp_path, ds, **kw)
    return result


def _at(result: object, close_ms: int, source: str) -> dict[str, tuple[bool, tuple[str, ...]]]:
    return {
        d.symbol: (d.approved, d.reasons)
        for d in result.decisions  # type: ignore[attr-defined]
        if d.decision_time_ms == close_ms and d.source == source
    }


def _quantities(result: object, symbol: str) -> dict[int, Decimal]:
    start = min(row.close_time_ms for row in result.per_bar)  # type: ignore[attr-defined]
    hour = interval_to_ms("1h")
    return {
        (row.close_time_ms - start) // hour: row.position_quantity
        for row in result.per_bar  # type: ignore[attr-defined]
        if row.symbol == symbol
    }


FAILED = (False, ("exception:RuntimeError:state unavailable",))


@pytest.mark.parametrize(
    ("more", "second_coin_flat_from", "first_coin_flat_from"),
    [
        pytest.param(None, None, None, id="unset"),
        pytest.param({KEY: True}, 12, None, id="exits_decided_after_exception"),
        pytest.param({"flatten_until_flat": True}, 13, 13, id="flatten_until_flat"),
        pytest.param({KEY: True, "flatten_until_flat": True}, 12, 13, id="both"),
    ],
)
def test_a_flatten_behind_another_coins_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    more: dict[str, object] | None,
    second_coin_flat_from: int | None,
    first_coin_flat_from: int | None,
) -> None:
    """``buy_hold`` on two coins; BBBUSDT loses 8 % by close 11, a daily-loss breach of the book, and the engine asks
    to flatten both, AAAUSDT first. The exit of AAAUSDT cannot be evaluated at that close.

    As it was, the exit of BBBUSDT is then rejected too, and nothing asks again: both coins stay open through the
    breach. With the key the exit of BBBUSDT is decided at that close and fills at the next open. AAAUSDT's own exit
    raised, which this rule does not repair: ``flatten_until_flat`` (S4) asks for it again one close later, and the
    two keys together close everything that can be closed as early as it can be."""
    coins = _coins([100.0] * 10 + [98.0, 92.0] + [92.0] * 18)
    breach = coins[0][11].close_time_ms
    _fail(monkeypatch, "AAAUSDT", breach)
    limits = None
    if more is not None:
        doc = dict(load_yaml(DEFAULT_RISK_CONFIG_PATH))
        base = doc["limits"]
        assert isinstance(base, dict)
        doc["limits"] = {**base, **more}
        limits = RiskLimits.from_mapping(doc, source="<phase1 + opt-in keys>")
    result = _set_run(tmp_path, coins, limits, trial_id="s14-flatten")
    asked = _at(result, breach, "risk_flatten")
    decided = more is not None and KEY in more
    assert asked == {"AAAUSDT": FAILED, "BBBUSDT": (True, ()) if decided else (False, AFTER)}
    for symbol, flat_from in (("AAAUSDT", first_coin_flat_from), ("BBBUSDT", second_coin_flat_from)):
        held = _quantities(result, symbol)
        assert held[11] != 0
        for i in range(12, 24):  # the rest of the UTC day of the breach
            assert (held[i] == 0) is (flat_from is not None and i >= flat_from), (symbol, i)


def test_a_strategy_exit_behind_another_coins_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two scripted rules on flat prices: at close 5 AAAUSDT wants in and BBBUSDT wants out, and the entry of
    AAAUSDT, decided first, cannot be evaluated. As it was, the exit of BBBUSDT is rejected with it, and the rule
    asks again one close later. With the key the exit is decided at close 5. The entry is refused at that close
    either way."""
    coins = _coins([100.0] * 30)
    close = coins[0][5].close_time_ms
    _fail(monkeypatch, "AAAUSDT", close)
    flat_at: dict[str, int] = {}
    for limits, name in ((None, "unset"), (_limits(), "set")):
        strategies = {
            "AAAUSDT": ScriptedStrategy("AAAUSDT", {5: "long"}),
            "BBBUSDT": ScriptedStrategy("BBBUSDT", {0: "long", 5: "flat"}),
        }
        result = _set_run(
            tmp_path / name, coins, limits, trial_id=f"s14-{name}", strategy="flat", strategies=strategies
        )
        decided = _at(result, close, "strategy")
        assert decided["AAAUSDT"] == FAILED
        assert decided["BBBUSDT"] == ((True, ()) if limits is not None else (False, AFTER))
        held = _quantities(result, "BBBUSDT")
        flat_at[name] = min(i for i, q in held.items() if i > 5 and q == 0)
        entered = _quantities(result, "AAAUSDT")
        assert entered[6] == 0 and entered[7] != 0, "the entry is asked again at close 6 and fills at the next open"
    assert flat_at == {"unset": 7, "set": 6}


# --------------------------------------------------------------------------------------
# without an exception nothing differs
# --------------------------------------------------------------------------------------


def test_without_an_exception_a_run_decides_as_it_did(tmp_path: Path) -> None:
    """The rule is read only after an exception of the same close. A run in which the engine never raises decides
    with the key what it decides without it, in the single-symbol harness and in the symbol-set one."""
    bars = random_walk_bars(400, seed=5, vol=0.004, volume=DEEP)
    single = []
    for limits, name in ((None, "single-unset"), (_limits(), "single-set")):
        script = ScriptedStrategy(SYMBOL, {5: "long", 90: "short", 200: "long", 300: "flat"})
        kw: dict[str, object] = {"trial_id": name}
        if limits is not None:
            kw["risk_limits"] = limits
        _, result = run_synthetic(tmp_path / name, bars, scripted=script, **kw)
        single.append([(d.decision_time_ms, d.side, d.approved_notional_usd, d.reasons) for d in result.decisions])
    assert single[0] == single[1] and len(single[0]) >= 4
    coins = _coins([100.0] * 10 + [98.0, 92.0] + [92.0] * 18)
    sets = []
    for limits, name in ((None, "set-unset"), (_limits(), "set-set")):
        result = _set_run(tmp_path / name, coins, limits, trial_id=name)
        sets.append(
            [(d.symbol, d.decision_time_ms, d.side, d.approved_notional_usd, d.reasons) for d in result.decisions]  # type: ignore[attr-defined]
        )
    assert sets[0] == sets[1] and any(reasons == () for *_, reasons in sets[0])


# --------------------------------------------------------------------------------------
# the measurement: did the engine ever raise? (cts/research/e71_defect_effects.py, ``exceptions``)
# --------------------------------------------------------------------------------------


def _run_folder(scratch: Path) -> Path:
    (found,) = [p.parent for p in (scratch / "artifacts").rglob("metrics.json")]
    return found


def test_a_run_in_which_the_engine_raised_shows_it_in_its_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check behind "no run of E-71 records an engine exception". It reads what a run wrote: the intent that
    raised is counted under ``exception`` and every intent then answered unevaluated under
    ``risk_engine_exception_this_bar``. A run in which nothing raised shows neither. The runs are held against a
    manifest: an entry that never ran is missing, a conditional one that did not run is not."""
    coins = _coins([100.0] * 30)

    def run(name: str) -> Path:
        strategies = {
            "AAAUSDT": ScriptedStrategy("AAAUSDT", {5: "long"}),
            "BBBUSDT": ScriptedStrategy("BBBUSDT", {0: "long", 5: "flat"}),
        }
        _set_run(tmp_path / name, coins, None, trial_id=name, strategy="flat", strategies=strategies)
        return _run_folder(tmp_path / name)

    with monkeypatch.context() as patch:
        _fail(patch, "AAAUSDT", coins[0][5].close_time_ms)
        folders = {"s14-count-raised": run("s14-count-raised")}
    folders["s14-count-clean"] = run("s14-count-clean")
    manifest = {
        "runs": [
            {"trial_id": "s14-count-raised", "condition": None},
            {"trial_id": "s14-count-never-ran", "condition": None},
            {"trial_id": "s14-count-conditional", "condition": {"if_halted": "x"}},
        ]
    }
    ids = ["s14-count-raised", "s14-count-clean", "s14-count-killed"]
    found = effects.exceptions_of_the_runs(ids, folders.get, {"m.json": manifest})
    assert found["runs"] == 2 and found["not_completed"] == ["s14-count-killed"]
    assert found["runs_with_an_engine_exception"] == [
        {"trial_id": "s14-count-raised", "exception": 1, "risk_engine_exception_this_bar": 1}
    ]
    heads = found["rejections_by_head"]
    assert isinstance(heads, dict) and sum(heads.values()) == found["rejected_decisions"] == 2
    assert found["runs_without_rejection_counts"] == []
    assert found["manifests"] == {
        "m.json": {"entries": 3, "completed": 1, "conditional_not_run": 1, "missing": ["s14-count-never-ran"]}
    }
    assert found["completed_outside_the_manifests"] == {"s14-count-clean": 1}
    clean = effects.exceptions_of_the_runs(["s14-count-clean"], folders.get, {})
    assert clean["runs_with_an_engine_exception"] == [] and clean["rejected_decisions"] == 0


def test_a_recorded_row_is_read_from_either_field_and_a_silent_row_is_named(tmp_path: Path) -> None:
    """A committed trial row holds its run's metrics as ``metrics`` or as the text ``metrics_json``. A row whose
    metrics hold no rejection counts, or that has none, says nothing about an exception either way and is named."""
    counts = {"rejection_reasons": {"halted": 3, "abnormal_volatility": 1}}
    raised = {"rejection_reasons": {"exception": 1, "risk_engine_exception_this_bar": 4, "halted": 2}}
    rows = [
        {"trial_id": "as-metrics", "status": "completed", "metrics": counts},
        {"trial_id": "as-text", "status": "completed", "metrics_json": json.dumps(counts)},
        {"trial_id": "raised", "status": "completed", "metrics": None, "metrics_json": json.dumps(raised)},
        {"trial_id": "short-metrics", "status": "completed", "metrics": {"net_return": 0.1}},
        {"trial_id": "no-result", "status": "failed", "metrics_json": None},
    ]
    path = tmp_path / "registered_trials_test.json"
    path.write_text(json.dumps({"trials": rows}), encoding="utf-8")
    found = effects.exceptions_of_the_recorded_rows([path])
    assert (found["rows"], found["with_rejection_counts"]) == (5, 3)
    assert found["rows_with_an_engine_exception"] == [
        {"file": path.name, "trial_id": "raised", "exception": 1, "risk_engine_exception_this_bar": 4}
    ]
    assert found["rows_without_rejection_counts"] == [
        {"file": path.name, "trial_id": "short-metrics", "status": "completed"},
        {"file": path.name, "trial_id": "no-result", "status": "failed"},
    ]
    assert found["files"] == {path.name: {"rows": 5, "with_rejection_counts": 3, "with_an_engine_exception": 1}}
    both = {"rejection_reasons": {"exception:ValueError:x": 2, "exception": 1}}
    assert effects.rejections_by_head(both) == {"exception": 3}


# --------------------------------------------------------------------------------------
# the identity check on real bars: its manifest
# --------------------------------------------------------------------------------------


def test_the_identity_manifest_is_the_twelve_runs_of_the_s3_check_under_other_ids() -> None:
    """``docs/e71/run_manifest_s14_identity.json``: the three identity references and ``bos_choch/leg_following`` as
    the system stands on the nine voting coins, made again from a checkout that holds this rule. Every risk decision
    of a run passes through the condition the rule changed; no entry's risk file sets an opt-in key."""
    spec = importlib.util.spec_from_file_location(
        "e71_build_identity", ROOT / "docs/e71/build_run_manifest_s3_identity.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert builder.OUT_S14.read_text(encoding="utf-8") == builder.render(builder.PREFIX_S14)
    raw = json.loads(builder.OUT_S14.read_text(encoding="utf-8"))
    earlier = json.loads(builder.OUT.read_text(encoding="utf-8"))
    assert raw["counts"] == earlier["counts"] == {"total": 12, "identity": 9, "identity_reference": 3}
    for run, twin in zip(raw["runs"], earlier["runs"], strict=True):
        assert run["trial_id"] == "e71-s14id-" + run["original"][len("e71-") :] and run["original"] == twin["original"]
        assert {k: v for k, v in run.items() if k != "trial_id"} == {k: v for k, v in twin.items() if k != "trial_id"}
    used: set[str] = set()
    for path in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if path != builder.OUT_S14:
            used |= {r["trial_id"] for r in json.loads(path.read_text(encoding="utf-8"))["runs"]}
    assert not {r["trial_id"] for r in raw["runs"]} & used
    closed = launcher.WindowPolicy.load()
    for entry in launcher.load_manifest(builder.OUT_S14):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed
        assert entry.end[:10] <= "2023-01-31"
        limits = load_yaml(ROOT / entry.risk_config)["limits"]
        assert isinstance(limits, dict) and not set(OPT_IN_RISK_LIMIT_KEYS) & set(limits)


# --------------------------------------------------------------------------------------
# the committed evidence and the record
# --------------------------------------------------------------------------------------


def test_the_decision_the_rule_and_the_evidence_are_recorded() -> None:
    """The owner's decision of 2026-11-18 is in the policy, the protocol, the defect register and the report, each
    saying that the default is as it was. The committed evidence says what they say: every identity pair identical
    and both committed rows reproduced; no engine exception in a run of E-71 or in a committed row that carries its
    rejection counts; and ten committed rows that carry none, which is the count the record corrects (the owner was
    first told 57)."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    evidence = ROOT / "docs" / "e71" / "evidence"
    identity = json.loads((evidence / "rerun" / "s14_identity.json").read_text(encoding="utf-8"))
    assert identity["counts"] == {"identical": 12} and identity["recorded_counts"] == {"identical": 2}
    made_at = {p["rerun_git_sha"] for p in identity["pairs"]}
    assert len(made_at) == 1 and made_at.isdisjoint({p["original_git_sha"] for p in identity["pairs"]})

    found = json.loads((evidence / "phase2" / "s14_exceptions.json").read_text(encoding="utf-8"))
    assert found["engine_exception_heads"] == list(effects.ENGINE_EXCEPTION_HEADS)
    runs = found["runs_of_e71"]
    assert (runs["runs"], runs["decisions"], runs["rejected_decisions"]) == (1672, 5211119, 4607455)
    heads = runs["rejections_by_head"]
    assert len(heads) == 15 and sum(heads.values()) == runs["rejected_decisions"]
    assert not set(heads) & set(effects.ENGINE_EXCEPTION_HEADS)
    assert runs["runs_with_an_engine_exception"] == runs["runs_without_rejection_counts"] == []
    assert runs["not_completed"] == []
    manifests = runs["manifests"]
    assert len(manifests) == 11 and all(m["missing"] == [] for m in manifests.values())
    assert sum(m["completed"] for m in manifests.values()) == 1627
    assert sum(m["conditional_not_run"] for m in manifests.values()) == 12
    assert runs["completed_outside_the_manifests"] == {"e71-p2-s2probe": 30, "e71-p2-s3probe": 15}
    rows = found["recorded_rows"]
    assert (rows["rows"], rows["with_rejection_counts"]) == (275, 265) and rows["rows_with_an_engine_exception"] == []
    silent = [(r["file"], r["status"]) for r in rows["rows_without_rejection_counts"]]
    assert silent == [("registered_trials_h1.json", "completed")] * 8 + [
        ("registered_trials_h3_decision_2026-10-30.json", "failed"),
        ("registered_trials_h3_decision_2026-11-03.json", "failed"),
    ]
    # the committed rows, which are never edited, are what the evidence says of them
    assert effects.exceptions_of_the_recorded_rows([ROOT / "config" / name for name in rows["files"]]) == rows

    policy = flat("RISK_POLICY.md")
    assert f"`{KEY}` (optional boolean; unset in every risk file a recorded run reads)" in policy
    assert f"`{KEY}: true` lets §4 decide the exits of such a close" in policy
    assert "so the rule only ever adds exits" in policy and "has such an exit decided by this section instead" in policy
    assert '"Every further intent" includes a reduce-only exit' in policy
    assert "rejects the intent and every further intent of that bar" in policy, "§5's sentence is as it was"
    section = flat("BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    opt_in = section.split("**S14 since 2026-11-18: an opt-in rule")[1]
    assert KEY in opt_in and "(S14) is still open for every risk file a recorded run reads" in opt_in
    assert "none of the 1,672 runs of E-71 records an engine exception" in opt_in
    assert "The other 10 of the 275 committed rows" in opt_in and "has no measured effect" in opt_in
    note = "**Note added on 2026-11-18: the owner's decision on S14.**"
    register = flat("e71", "defects", "README.md").split(note)[1]
    assert KEY in register and '"رفع انتخابی" ("the opt-in fix")' in register
    assert "stays `xfail(strict=True)`" in register and "4,607,455 rejected" in register
    assert "57 of the 275 committed rows" in register and "The count is 10" in register
    assert "whether it changes the choice is the owner's to say" in register
    whole = flat("E71_REPORT.md")
    assert "**Addendum of 2026-11-18 (section 17).**" in whole
    report = whole.split("## 17. Addendum, 2026-11-18: the owner's decision on S14")[1]
    assert KEY in report and '"رفع انتخابی" ("the opt-in fix")' in report and "12 of 12 identical" in report
    assert "| 1,672 runs, 5,211,119 risk decisions | 4,607,455 | 0 |" in report
    assert "| 265 of 275 | | 0 |" in report and "| 10 of 275 | | not known |" in report
    assert f"| `{KEY}` | open through the breach | flat at the next open |" in report
    assert "| both keys | flat one bar later | flat at the next open |" in report
    assert "**A correction to what the owner was shown.**" in report and "265 of the 275 rows, not 218" in report
    # the owner's answer once the count was corrected: the rule stays (recorded after the note and section 17)
    answer = '"بماند" ("let it stay")'
    assert answer in register.split("**Added later on 2026-11-18: the owner's answer on the corrected count.**")[1]
    assert answer in whole.split("## 18. Addendum, later on 2026-11-18: the owner's answer on the corrected count")[1]
    assert "Section 18, later the same day" in whole
