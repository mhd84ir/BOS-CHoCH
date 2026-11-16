"""E-71, defect S3 as an opt-in rule: ``leverage_counts_same_close_orders`` (the owner's decision of 2026-11-16).

``docs/e71/defects/README.md`` (S3) proves that ``max_leverage`` is checked against the filled book only: two symbols
that open at one close pass the cap together, and the opening leg of a reversal is cut by the position its own closing
leg closes. A fix by default would move recorded numbers, so the rule is a key of the risk file that no committed file
sets. This file pins both halves:

* **unset, nothing moves**: the loader, the policy snapshot, ``config.json``, the engine's state and its audit lines
  are what they were, and the engine decides the two S3 scenarios exactly as before (the two ``xfail(strict)`` proofs
  of ``tests/test_e71_defects.py`` stay as they are for the same reason);
* **set, the cap is evaluated on the book as it will be**: the opening orders already approved at this close count,
  and a reversal's opening leg is not charged for the position its own closing leg closes in full. A full exit is
  credited to its own symbol only.
"""

from __future__ import annotations

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

from cts.backtest.dataset import MarketDataSet
from cts.backtest.result import BacktestResult
from cts.config.loader import (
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
from cts.execution.sim import SimConfig
from cts.research import e71_launcher as launcher
from cts.research import e71_rerun as rerun
from cts.risk.audit import AuditLog
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, RiskPolicy
from tests.harness_helpers import ScriptedStrategy, make_spec, run_synthetic
from tests.portfolio_helpers import market_of, walk
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import make_bar, random_walk_bars
from tests.test_e71_runner import _argv
from tests.test_portfolio_harness import run_set

KEY = "leverage_counts_same_close_orders"
OTHER = "ETHUSDT"
ROOT = Path(__file__).resolve().parent.parent
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds on a 1,000 USD order
IDENTITY_MANIFEST = ROOT / "docs" / "e71" / "run_manifest_s3_identity.json"
MEASURING_TWIN = "e71_signal_level_same_close.yaml"  # docs/e71/addendum_6_s3_effect.md: the one file with the key
NOT_COPIED = ("trial_id", "order", "step", "original")


def _limits(value: object = True) -> RiskLimits:
    """``config/risk/phase1.yaml`` with the key added (the file itself is never touched)."""
    doc = dict(load_yaml(DEFAULT_RISK_CONFIG_PATH))
    limits = doc["limits"]
    assert isinstance(limits, dict)
    doc["limits"] = {**limits, KEY: value}
    return RiskLimits.from_mapping(doc, source="<phase1 + same-close leverage>")


def _policy(limits: RiskLimits | None = None) -> RiskPolicy:
    return RiskPolicy(
        limits=limits if limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        registry=SymbolRegistry.load(DEFAULT_REGISTRY_PATH),
        interval_ms=interval_to_ms("1h"),
    )


def _engine(tmp_path: Path, limits: RiskLimits | None = None, name: str = "engine") -> RiskEngine:
    return RiskEngine(_policy(limits), ApprovalLedger(tmp_path / f"{name}.db"), AuditLog(tmp_path / f"{name}.jsonl"))


def _bar(i: int = 0, close: float = 50_000.0, symbol: str = SYMBOL) -> Bar:
    return make_bar(i, close, close * 1.001, close * 0.999, close, symbol=symbol)


BTC, ETH = _bar(), _bar(close=2_000.0, symbol=OTHER)


def _both(tmp_path: Path) -> tuple[RiskEngine, RiskEngine]:
    """The engine as every committed file configures it, and the same engine with the key set."""
    return _engine(tmp_path, name="as-it-was"), _engine(tmp_path, _limits(), name="same-close")


# --------------------------------------------------------------------------------------
# unset: nothing moves
# --------------------------------------------------------------------------------------


def test_no_committed_risk_file_sets_the_key() -> None:
    """Every risk file of ``config/risk`` that a run on record reads parses to ``None``: the rule exists for none of
    them, so their hashes, their runs' ``config.json`` and their recorded results cannot have moved.

    Moved at E-71 (addendum 6): this pinned "no file of ``config/risk`` sets the key". The owner then asked for the
    rule's effect to be measured, which needs one file that sets it. It now pins that the only such file is the
    measuring twin, and that the twin is ``e71_signal_level.yaml`` value for value but for the key. (The name
    stays: the record of 2026-11-16 cites it.)"""
    files = sorted((ROOT / "config" / "risk").glob("*.yaml"))
    assert len(files) >= 4
    for path in files:
        if path.name == MEASURING_TWIN:
            continue
        limits = load_risk_limits(path)
        assert limits.leverage_counts_same_close_orders is None and limits.same_close_leverage is False, path.name
        raw = load_yaml(path)["limits"]
        assert isinstance(raw, dict) and KEY not in raw, path.name
    twin = load_yaml(ROOT / "config" / "risk" / MEASURING_TWIN)["limits"]
    plain = load_yaml(ROOT / "config" / "risk" / "e71_signal_level.yaml")["limits"]
    assert isinstance(twin, dict) and isinstance(plain, dict)
    assert twin[KEY] is True and {k: v for k, v in twin.items() if k != KEY} == dict(plain)
    assert load_risk_limits(ROOT / "config" / "risk" / MEASURING_TWIN).same_close_leverage is True


def test_the_key_is_a_group_of_its_own() -> None:
    """The earlier groups are pinned by their own tests (E-33, E-45); this key joins neither."""
    assert tuple(SAME_CLOSE_RISK_LIMIT_KEYS) == (KEY,)
    assert not set(SAME_CLOSE_RISK_LIMIT_KEYS) & (
        set(RISK_LIMIT_KEYS) | set(OPTIONAL_RISK_LIMIT_KEYS) | set(PHASE2_RISK_LIMIT_KEYS)
    )
    assert KEY in RiskLimits.__slots__


def test_unset_the_snapshot_the_config_record_and_the_state_do_not_name_it(tmp_path: Path) -> None:
    """The policy snapshot is hashed and written into every audit line, ``config.json`` and the saved state are
    compared byte for byte by the rerun check: none of them may gain a field for a file without the key."""
    plain = _policy()
    assert KEY not in plain.snapshot() and plain.same_close_leverage is False
    spec = make_spec(random_walk_bars(40, seed=1))
    record = spec.config_record()["risk"]
    assert isinstance(record, dict) and KEY not in record["limits"]
    engine = _engine(tmp_path)
    book = FakeBook(Decimal(2000))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved
    assert "same_close" not in engine.state_dict()
    line = json.loads((tmp_path / "engine.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["kind"] == "decision" and KEY not in line["limits"]
    assert not [k for k in line["state"] if k.startswith("same_close")]


def test_set_they_name_it(tmp_path: Path) -> None:
    limits = _limits()
    assert limits.leverage_counts_same_close_orders is True and limits.same_close_leverage is True
    assert limits.config_hash != load_risk_limits(DEFAULT_RISK_CONFIG_PATH).config_hash
    policy = _policy(limits)
    assert policy.snapshot()[KEY] is True and policy.policy_hash != _policy().policy_hash
    record = make_spec(random_walk_bars(40, seed=1), risk_limits=limits).config_record()["risk"]
    assert isinstance(record, dict) and record["limits"][KEY] is True
    engine = _engine(tmp_path, limits)
    book = FakeBook(Decimal(2000))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved
    state = engine.state_dict()
    assert state["same_close"] == {"ms": BTC.close_time_ms, "open_usd": "1000", "exits": {}}
    line = json.loads((tmp_path / "engine.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["limits"][KEY] is True
    assert line["state"]["same_close_open_usd"] == "1000" and line["state"]["same_close_exits"] == []


def test_the_key_must_be_a_boolean_and_false_is_off(tmp_path: Path) -> None:
    for bad in (1, 0, "true", "yes", None, 1.0):
        with pytest.raises(ConfigError, match="must be true or false"):
            _limits(bad)
    off = _limits(False)
    assert off.leverage_counts_same_close_orders is False and off.same_close_leverage is False
    engine = _engine(tmp_path, off)
    book = FakeBook(Decimal(1200))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved_notional_usd == Decimal(1000)
    second = engine.evaluate(intent(ETH, "buy", symbol=OTHER), book, market(ETH))
    assert second.approved_notional_usd == Decimal(1000) and second.reasons == (), "false decides as unset does"
    assert "same_close" not in engine.state_dict()


def test_a_saved_state_carries_the_account_and_restores_it(tmp_path: Path) -> None:
    """A run resumed between two intents of one close must decide the second as it would have."""
    engine = _engine(tmp_path, _limits())
    book = FakeBook(Decimal(1900))
    book.set_position(SYMBOL, Decimal("-0.022"), Decimal(50000))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy", "1100", reduce_only=True), book, market(BTC)).approved
    state = engine.state_dict()
    account = state["same_close"]
    assert isinstance(account, dict) and account["ms"] == BTC.close_time_ms and account["open_usd"] == "0"
    assert {s: Decimal(v) for s, v in account["exits"].items()} == {SYMBOL: Decimal(1100)}
    twin = _engine(tmp_path, _limits(), name="twin")
    twin.load_state(state)
    assert twin.state_dict() == state
    reopened = twin.evaluate(intent(BTC, "buy"), book, market(BTC))
    assert reopened.approved_notional_usd == Decimal(1000) and reopened.reasons == ()
    with pytest.raises(ValueError, match="same_close must be a mapping"):
        _engine(tmp_path, _limits(), name="bad").load_state({**state, "same_close": "x"})


# --------------------------------------------------------------------------------------
# the reversal
# --------------------------------------------------------------------------------------


def test_a_reversal_opens_the_full_unit_only_with_the_key(tmp_path: Path) -> None:
    """A short of 1,100 USD on 1,900 USD of equity is closed and a long of 1,000 USD opened at one close. As it was,
    the long is cut to the headroom the short leaves (800 USD); with the key the short, which its own closing leg
    closes in full, is not charged, and after both fills the book holds 1,000 USD on 1,900 USD."""
    for engine, expected, reasons in zip(
        _both(tmp_path), (Decimal(800), Decimal(1000)), (("reduced:leverage_limit",), ()), strict=True
    ):
        book = FakeBook(Decimal(1900))
        book.set_position(SYMBOL, Decimal("-0.022"), Decimal(50000))
        engine.on_bar(book, market(BTC))
        closing = engine.evaluate(intent(BTC, "buy", "1100", reduce_only=True), book, market(BTC))
        assert closing.approved and closing.approved_notional_usd == Decimal(1100)
        opening = engine.evaluate(intent(BTC, "buy"), book, market(BTC))
        assert opening.approved_notional_usd == expected and opening.reasons == reasons


def test_a_partial_exit_is_not_credited(tmp_path: Path) -> None:
    """Only an exit that closes the whole position counts as done: after a partial one the position is still there."""
    for engine in _both(tmp_path):
        book = FakeBook(Decimal(1900))
        book.set_position(SYMBOL, Decimal("-0.022"), Decimal(50000))
        engine.on_bar(book, market(BTC))
        assert engine.evaluate(intent(BTC, "buy", "500", reduce_only=True), book, market(BTC)).approved
        opening = engine.evaluate(intent(BTC, "buy"), book, market(BTC))
        assert opening.approved_notional_usd == Decimal(800) and opening.reasons == ("reduced:leverage_limit",)


def test_an_exit_of_another_symbol_is_not_credited(tmp_path: Path) -> None:
    """A full exit is credited to its own symbol only: for another symbol the leaving position still counts, as it
    did. The rule never approves more for a symbol because a different one is being sold."""
    for engine in _both(tmp_path):
        book = FakeBook(Decimal(1200))
        book.set_position(OTHER, Decimal("0.5"), Decimal(2000))
        engine.on_bar(book, market(BTC))
        assert engine.evaluate(intent(ETH, "sell", symbol=OTHER, reduce_only=True), book, market(ETH)).approved
        opening = engine.evaluate(intent(BTC, "buy"), book, market(BTC))
        assert opening.approved_notional_usd == Decimal(200) and opening.reasons == ("reduced:leverage_limit",)


def test_a_reversed_symbol_counts_twice_for_the_others(tmp_path: Path) -> None:
    """The stated cost of crediting an exit to its own symbol only: after a reversal the symbol counts with the
    position that is leaving and with the order that replaces it when another symbol is evaluated at that close.
    It errs toward refusing: 900 USD where the book after the fills would have carried 1,000."""
    engine = _engine(tmp_path, _limits())
    book = FakeBook(Decimal(3000))
    book.set_position(SYMBOL, Decimal("-0.022"), Decimal(50000))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy", "1100", reduce_only=True), book, market(BTC)).approved
    assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved_notional_usd == Decimal(1000)
    other = engine.evaluate(intent(ETH, "buy", symbol=OTHER), book, market(ETH))
    assert other.approved_notional_usd == Decimal(900) and other.reasons == ("reduced:leverage_limit",)


# --------------------------------------------------------------------------------------
# openings at one close
# --------------------------------------------------------------------------------------


def test_two_openings_at_one_close_stay_inside_the_cap_only_with_the_key(tmp_path: Path) -> None:
    """1,000 USD each on 1,200 USD under ``max_leverage`` 1.0. As it was, both are approved in full (1.67 of
    equity once filled). With the key the second gets the 200 USD the first leaves and a third gets nothing."""
    as_it_was, same_close = _both(tmp_path)
    for engine, expected, reasons in (
        (as_it_was, Decimal(1000), ()),
        (same_close, Decimal(200), ("reduced:leverage_limit",)),
    ):
        book = FakeBook(Decimal(1200))
        engine.on_bar(book, market(BTC))
        assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved_notional_usd == Decimal(1000)
        second = engine.evaluate(intent(ETH, "buy", symbol=OTHER), book, market(ETH))
        assert second.approved_notional_usd == expected and second.reasons == reasons
    third = same_close.evaluate(intent(BTC, "buy", "100"), FakeBook(Decimal(1200)), market(BTC))
    assert not third.approved and third.reasons == ("leverage_limit",)


def test_a_rejected_opening_adds_nothing(tmp_path: Path) -> None:
    engine = _engine(tmp_path, _limits())
    book = FakeBook(Decimal(1200))
    engine.on_bar(book, market(BTC))
    refused = engine.evaluate(intent(BTC, "buy", "50"), book, market(BTC))
    assert not refused.approved and refused.reasons == ("below_min_order_notional",)
    assert engine.evaluate(intent(ETH, "buy", symbol=OTHER), book, market(ETH)).approved_notional_usd == Decimal(1000)


def test_the_account_starts_afresh_at_the_next_close(tmp_path: Path) -> None:
    """What was approved at a close is in the book, or has failed, by the next one: nothing is carried over."""
    engine = _engine(tmp_path, _limits())
    book = FakeBook(Decimal(1200))
    engine.on_bar(book, market(BTC))
    assert engine.evaluate(intent(BTC, "buy"), book, market(BTC)).approved_notional_usd == Decimal(1000)
    later = _bar(1)
    engine.on_bar(book, market(later))
    again = engine.evaluate(intent(later, "buy"), book, market(later))
    assert again.approved_notional_usd == Decimal(1000) and again.reasons == ()
    assert engine.state_dict()["same_close"] == {"ms": later.close_time_ms, "open_usd": "1000", "exits": {}}


# --------------------------------------------------------------------------------------
# through the harnesses: the two scenarios of tests/test_e71_defects.py
# --------------------------------------------------------------------------------------


def _reversal(
    tmp_path: Path, limits: RiskLimits | None, trial_id: str, bars: list[Bar] | None = None
) -> BacktestResult:
    walked = bars if bars is not None else random_walk_bars(130, seed=3, drift=0.001, vol=0.0005, volume=DEEP)
    kw: dict[str, object] = {"trial_id": trial_id}
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_synthetic(tmp_path, walked, scripted=ScriptedStrategy(SYMBOL, {0: "short", 100: "long"}), **kw)
    return result


def test_the_reversal_of_the_defect_proof_through_the_harness(tmp_path: Path) -> None:
    """The scenario of ``test_s3_a_reversal_opens_the_full_unit_when_the_account_can_carry_it``: a short of 1,000 USD
    loses about 10 %, then the rule reverses. Unset, the long is cut as the proof records; set, it is the unit."""
    as_it_was = _reversal(tmp_path / "a", None, "s3-reversal-unset")
    close, reopen = as_it_was.decisions[1], as_it_was.decisions[2]
    assert close.reduce_only and close.approved and reopen.side == "buy" and not reopen.reduce_only
    assert reopen.reasons == ("reduced:leverage_limit",) and reopen.approved_notional_usd < Decimal(900)
    false = _reversal(tmp_path / "f", _limits(False), "s3-reversal-false")
    assert [(d.approved_notional_usd, d.reasons) for d in false.decisions] == [
        (d.approved_notional_usd, d.reasons) for d in as_it_was.decisions
    ], "false decides every intent as unset does"
    with_key = _reversal(tmp_path / "k", _limits(), "s3-reversal-set")
    assert with_key.extra["halts"] == 0 and not any(d.source != "strategy" for d in with_key.decisions)
    close, reopen = with_key.decisions[1], with_key.decisions[2]
    assert close.reduce_only and close.approved and reopen.side == "buy" and not reopen.reduce_only
    assert reopen.approved_notional_usd == Decimal(1000) and reopen.reasons == ()
    last = with_key.per_bar[-1]
    assert last.position_quantity > 0 and last.position_quantity * last.close_usd <= last.equity_usd


def test_a_reversal_whose_exit_cannot_fill_does_not_open_either(tmp_path: Path) -> None:
    """The rule counts an exit as done before it fills. If the next open has no volume the simulator rejects every
    order queued for it, the opening leg with the exit, so the credit never leaves the book above the cap: after
    that bar the short is still there and nothing was added to it."""
    bars = random_walk_bars(130, seed=3, drift=0.001, vol=0.0005, volume=DEEP)
    flat = float(bars[100].close)
    bars[101] = make_bar(101, flat, flat, flat, flat, volume=Decimal(0), quality_flag="zero_volume")
    result = _reversal(tmp_path, _limits(), "s3-reversal-no-volume", bars)
    close, reopen = result.decisions[1], result.decisions[2]
    assert close.reduce_only and close.approved and reopen.approved_notional_usd == Decimal(1000), "the credit applied"
    at_decision, after = result.per_bar[100], result.per_bar[101]
    assert at_decision.position_quantity < 0 and after.position_quantity == at_decision.position_quantity
    assert result.per_bar[-1].position_quantity > 0, "the reversal completes once a bar trades"
    for row in result.per_bar:
        assert abs(row.position_quantity) * row.close_usd <= row.equity_usd, row.close_time_ms


def test_two_symbols_of_the_defect_proof_through_the_harness(tmp_path: Path) -> None:
    """The scenario of ``test_s3_two_symbols_opening_at_one_close_stay_inside_the_leverage_cap``: two coins,
    buy-and-hold, 1,000 USD each on 1,200 USD. Set, the second opening is cut to what the first leaves."""
    aaa, bbb = walk("AAAUSDT", 48, seed=11), walk("BBBUSDT", 48, seed=12, start_price=20.0)
    ds = MarketDataSet.from_market_data(
        [market_of(aaa), market_of(bbb)],
        start_ms=aaa[0].open_time_ms,
        end_ms=aaa[-1].close_time_ms,
        warmup_bars=0,
        listed={"AAAUSDT": (aaa[0].open_time_ms, None), "BBBUSDT": (bbb[0].open_time_ms, None)},
    )
    _, result = run_set(
        tmp_path,
        ds,
        sim_config=SimConfig(initial_equity_usd=Decimal(1200)),
        trial_id="s3-two-set",
        risk_limits=_limits(),
    )
    metrics = result.compute_metrics()
    assert metrics["fills"] == 2 and metrics["rejected_decisions"] == 0
    opened = [d for d in result.decisions if d.approved and not d.reduce_only]
    assert [d.approved_notional_usd for d in opened] == [Decimal(1000), Decimal(200)]
    assert opened[1].reasons == ("reduced:leverage_limit",)
    gross = Decimal(str(metrics["gross_exposure_fraction_max"]))
    assert gross <= Decimal("1.05"), f"gross notional reached {gross:.3f} of equity under a leverage cap of 1.0"


# --------------------------------------------------------------------------------------
# the identity check on real bars: its manifest
# --------------------------------------------------------------------------------------


def test_the_identity_manifest_is_its_builders_output_and_every_entry_is_its_original() -> None:
    """``docs/e71/run_manifest_s3_identity.json``: twelve runs of the Phase-1 manifest made again from a checkout
    that holds the rule, each the same run in every field the launcher passes on. No committed risk file sets the
    key, so the comparison with the originals is the check that nothing moved. No window reaches the holdout."""
    spec = importlib.util.spec_from_file_location(
        "e71_build_s3_identity", ROOT / "docs/e71/build_run_manifest_s3_identity.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert IDENTITY_MANIFEST.read_text(encoding="utf-8") == builder.render()
    raw = json.loads(IDENTITY_MANIFEST.read_text(encoding="utf-8"))
    assert raw["counts"] == {"total": 12, "identity": 9, "identity_reference": 3}
    originals = {r["trial_id"]: r for r in json.loads(builder.SOURCE.read_text(encoding="utf-8"))["runs"]}
    used: set[str] = set()
    for path in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if path != IDENTITY_MANIFEST:
            used |= {r["trial_id"] for r in json.loads(path.read_text(encoding="utf-8"))["runs"]}
    for run in raw["runs"]:
        original = originals[run["original"]]
        assert run["trial_id"] == "e71-s3id-" + run["original"][len("e71-") :] and run["trial_id"] not in used
        assert {k: v for k, v in run.items() if k not in NOT_COPIED} == {
            k: v for k, v in original.items() if k not in NOT_COPIED
        }
    closed = launcher.WindowPolicy.load()
    assert closed.holdout_open is False
    entries = launcher.load_manifest(IDENTITY_MANIFEST)
    for entry, run in zip(entries, raw["runs"], strict=True):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed: no window reaches past 2023-01-31
        assert entry.end[:10] <= "2023-01-31"
        assert _argv(entry, "x") == _argv(launcher.Entry.from_mapping(originals[run["original"]]), "x")
        risk = load_yaml(ROOT / entry.risk_config)["limits"]
        assert isinstance(risk, dict) and KEY not in risk, "an identity run is a run without the key"
    references = [e for e in entries if e.step == "identity_reference"]
    assert entries[:3] == references and {e.harness for e in references} == {"single", "set"}
    repeated = [e.reproduces for e in references if e.reproduces is not None]
    assert repeated == ["e46-calibration-rank_carry-burnin-2020H2-h3limits", "e51-rank_momentum-burnin"]
    for trial_id in repeated:
        assert rerun.recorded_row(trial_id)["status"] == "completed"
    others = [e for e in entries if e.step == "identity"]
    assert len(others) == 9 and {(e.strategy, e.variant, e.envelope, e.costs) for e in others} == {
        ("bos_choch", "leg_following", "asis", "1.0")
    }


def test_the_decision_the_rule_and_the_identity_check_are_recorded() -> None:
    """The owner's decision of 2026-11-16 is in the policy, the protocol, the defect register and the report, each
    saying that the default is as it was; and the committed comparison of the identity runs says what they say:
    every pair identical, both committed rows reproduced, the reruns made at one commit after the rule.

    Moved at E-71 (addendum 6): the two policy sentences said "unset in every committed risk file". With the
    measuring twin committed they say "in every risk file a recorded run reads" and name the twin. The dated
    paragraph of the protocol is left as it was written; a later paragraph of it names the twin."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    policy = flat("RISK_POLICY.md")
    assert f"`{KEY}` (optional boolean; unset in every risk file a recorded run reads)" in policy
    assert f"`{KEY}: true` evaluates the cap on the filled book" in policy
    assert "A full exit is credited to its own symbol only" in policy and "A partial exit is not credited" in policy
    assert "The key is unset in every risk file a recorded run reads" in policy
    assert f"One file sets it: `config/risk/{MEASURING_TWIN}`" in policy
    section = flat("BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    opt_in = section.split("**S3 since 2026-11-16: an opt-in rule")[1]
    assert KEY in opt_in and "(S3) is still open for every committed risk file" in opt_in
    assert "No committed risk file sets the key" in opt_in
    register = flat("e71", "defects", "README.md").split("**Note added on 2026-11-16: the owner's decision on S3.**")[1]
    assert KEY in register and '"رفع انتخابی" ("the opt-in fix")' in register
    assert "stay `xfail(strict=True)`" in register
    report = flat("E71_REPORT.md").split("## 12. Addendum, 2026-11-16")[1]
    assert KEY in report and '"رفع انتخابی" ("the opt-in fix")' in report and "12 of 12 identical" in report
    comparison = json.loads((ROOT / "docs/e71/evidence/rerun/s3_identity.json").read_text(encoding="utf-8"))
    assert comparison["counts"] == {"identical": 12} and comparison["recorded_counts"] == {"identical": 2}
    manifest = json.loads(IDENTITY_MANIFEST.read_text(encoding="utf-8"))
    assert [p["rerun"] for p in comparison["pairs"]] == [r["trial_id"] for r in manifest["runs"]]
    assert [p["original"] for p in comparison["pairs"]] == [r["original"] for r in manifest["runs"]]
    made_at = {p["rerun_git_sha"] for p in comparison["pairs"]}
    assert len(made_at) == 1 and made_at.isdisjoint({p["original_git_sha"] for p in comparison["pairs"]})
