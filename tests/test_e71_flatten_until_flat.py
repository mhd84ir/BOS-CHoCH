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

import importlib.util
import json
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
from cts.research import e71_defect_effects as effects
from cts.research import e71_launcher as launcher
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
    """Moved at E-71 (S2): this pinned the list of opt-in keys as exactly the S3 key and this one. The S2 key was
    then added after them, so it now pins that the list begins with these two, in this order: a snapshot or a
    ``config.json`` that names both still names them so. The whole list is pinned where the last key is,
    ``tests/test_e71_volatility_warmup.py``."""
    assert tuple(FLATTEN_RISK_LIMIT_KEYS) == (KEY,)
    assert tuple(OPT_IN_RISK_LIMIT_KEYS)[:2] == (*SAME_CLOSE_RISK_LIMIT_KEYS, KEY), "a set key is listed in this order"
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


# --------------------------------------------------------------------------------------
# the measurement: did it happen in a symbol-set run? (cts/research/e71_defect_effects.py, ``books``)
# --------------------------------------------------------------------------------------


def _run_folder(scratch: Path) -> Path:
    (found,) = [p.parent for p in (scratch / "artifacts").rglob("metrics.json")]
    return found


def test_the_book_check_follows_each_flatten_to_the_symbols_next_close(tmp_path: Path) -> None:
    """The check behind "S4 did not happen in a book run of E-71". It reads what a run wrote: an approved risk
    flatten whose position is still open at that symbol's next close was not filled. An exit that waits behind a gap
    and fills at the symbol's next bar is not one; with the key the first ask of an empty bar still is, and the
    second is not."""
    _two_coins(tmp_path / "empty", None, "s4-check-empty", after_breach="empty")
    found = effects.flattens_of_a_set_run(_run_folder(tmp_path / "empty"))
    assert found["flatten_requests"] == 2
    (stuck,) = found["not_filled"]  # type: ignore[misc]
    assert stuck["symbol"] == "BBBUSDT" and stuck["asked_utc"] < stuck["still_open_utc"]
    _two_coins(tmp_path / "gap", None, "s4-check-gap", after_breach="gap")
    assert effects.flattens_of_a_set_run(_run_folder(tmp_path / "gap")) == {"flatten_requests": 2, "not_filled": []}
    _two_coins(tmp_path / "key", _limits(), "s4-check-key", after_breach="empty")
    with_key = effects.flattens_of_a_set_run(_run_folder(tmp_path / "key"))
    assert with_key["flatten_requests"] == 3 and with_key["not_filled"] == [stuck], "asked again, and that one filled"


def test_the_book_check_reads_the_universe_runs_of_a_manifest_once(tmp_path: Path) -> None:
    _two_coins(tmp_path / "empty", None, "s4-book-a", after_breach="empty")
    _two_coins(tmp_path / "gap", None, "s4-book-b", after_breach="gap")
    folders = {"s4-book-a": _run_folder(tmp_path / "empty"), "s4-book-b": _run_folder(tmp_path / "gap")}
    book = {"symbols_file": effects.UNIVERSE_FILE, "strategy": "buy_hold", "variant": "default", "condition": None}
    manifest = {
        "runs": [
            {**book, "trial_id": "s4-book-a"},
            {**book, "trial_id": "s4-book-b"},
            {**book, "trial_id": "s4-book-never-ran"},
            {**book, "trial_id": "s4-book-conditional", "condition": {"if_halted": "x"}},
            {**book, "trial_id": "s4-coin", "symbols_file": "docs/e71/coins/BTCUSDT.txt"},
        ]
    }
    document = effects.flattens_of_the_books([manifest], folders.get)
    assert document["book_runs"] == 2 and document["runs_with_a_risk_flatten"] == 2
    assert document["flatten_requests"] == 4 and document["flattens_not_filled"] == 1
    assert document["runs_with_a_flatten_not_filled"] == 1 and document["missing_runs"] == ["s4-book-never-ran"]
    first, second = document["runs"]  # type: ignore[misc]
    assert first["trial_id"] == "s4-book-a" and first["strategy"] == "buy_hold" and len(first["not_filled"]) == 1
    assert second["not_filled"] == [] and second["halts"] == 0 and second["stopped"] is False


# --------------------------------------------------------------------------------------
# the identity check on real bars: its manifest
# --------------------------------------------------------------------------------------


def test_the_identity_manifest_is_the_twelve_runs_of_the_s3_check_under_other_ids() -> None:
    """``docs/e71/run_manifest_s4_identity.json``: the three identity references and ``bos_choch/leg_following`` as
    the system stands on the nine voting coins, made again from a checkout that holds this rule. Those nine runs
    all halt, so they pass through the closes at which the new flag could be set; no entry's risk file sets a key."""
    spec = importlib.util.spec_from_file_location(
        "e71_build_identity", ROOT / "docs/e71/build_run_manifest_s3_identity.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert builder.OUT_S4.read_text(encoding="utf-8") == builder.render(builder.PREFIX_S4)
    raw = json.loads(builder.OUT_S4.read_text(encoding="utf-8"))
    earlier = json.loads(builder.OUT.read_text(encoding="utf-8"))
    assert raw["counts"] == earlier["counts"] == {"total": 12, "identity": 9, "identity_reference": 3}
    for run, twin in zip(raw["runs"], earlier["runs"], strict=True):
        assert run["trial_id"] == "e71-s4id-" + run["original"][len("e71-") :] and run["original"] == twin["original"]
        assert {k: v for k, v in run.items() if k != "trial_id"} == {k: v for k, v in twin.items() if k != "trial_id"}
    used: set[str] = set()
    for path in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if path != builder.OUT_S4:
            used |= {r["trial_id"] for r in json.loads(path.read_text(encoding="utf-8"))["runs"]}
    assert not {r["trial_id"] for r in raw["runs"]} & used
    closed = launcher.WindowPolicy.load()
    for entry in launcher.load_manifest(builder.OUT_S4):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed
        assert entry.end[:10] <= "2023-01-31"
        limits = load_yaml(ROOT / entry.risk_config)["limits"]
        assert isinstance(limits, dict) and not set(OPT_IN_RISK_LIMIT_KEYS) & set(limits)


# --------------------------------------------------------------------------------------
# the committed evidence and the record
# --------------------------------------------------------------------------------------


def test_the_decision_the_rule_and_both_checks_are_recorded() -> None:
    """The owner's decision of 2026-11-17 is in the policy, the protocol, the defect register and the report, each
    saying that the default is as it was. The committed evidence says what they say: every identity pair identical
    and both committed rows reproduced, and no flatten left unfilled in a run of E-71, per coin or on the universe."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    evidence = ROOT / "docs" / "e71" / "evidence"
    identity = json.loads((evidence / "rerun" / "s4_identity.json").read_text(encoding="utf-8"))
    assert identity["counts"] == {"identical": 12} and identity["recorded_counts"] == {"identical": 2}
    made_at = {p["rerun_git_sha"] for p in identity["pairs"]}
    assert len(made_at) == 1 and made_at.isdisjoint({p["original_git_sha"] for p in identity["pairs"]})
    books = json.loads((evidence / "phase2" / "s4_books.json").read_text(encoding="utf-8"))
    assert books["book_runs"] == 53 and books["runs_with_a_risk_flatten"] == len(books["runs"]) == 10
    assert books["flatten_requests"] == sum(r["flatten_requests"] for r in books["runs"]) == 6994
    assert books["flattens_not_filled"] == books["runs_with_a_flatten_not_filled"] == 0 and books["missing_runs"] == []
    coins = json.loads((evidence / "phase2" / "baselines.json").read_text(encoding="utf-8"))["s4_flattens"]
    assert (coins["runs_with_a_flatten_request"], coins["flatten_requests"]) == (192, 1402)
    assert coins["runs_with_a_flatten_not_filled"] == 0

    policy = flat("RISK_POLICY.md")
    assert f"`{KEY}` (optional boolean; unset in every risk file a recorded run reads)" in policy
    assert f"`{KEY}: true` makes the claim last" in policy and "The rule only ever adds exits" in policy
    assert "is not doubled" in policy and "never for a permanent halt or a stop" in policy
    section = flat("BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    opt_in = section.split("**S4 since 2026-11-17: an opt-in rule")[1]
    assert KEY in opt_in and "(S4) is still open for every risk file a recorded run reads" in opt_in
    assert "6,994 flatten decisions" in opt_in and "has no measured effect on these runs" in opt_in
    register = flat("e71", "defects", "README.md").split("**Note added on 2026-11-17: the owner's decision on S4.**")[1]
    assert KEY in register and '"رفع انتخابی" ("the opt-in fix")' in register
    assert "stays `xfail(strict=True)`" in register and "6,994 flatten decisions" in register
    report = flat("E71_REPORT.md").split("## 15. Addendum, 2026-11-17: the owner's decision on S4")[1]
    assert KEY in report and '"رفع انتخابی" ("the opt-in fix")' in report and "12 of 12 identical" in report
    assert "| 192 | 1,402 | 0 |" in report and "| 10 | 6,994 | 0 |" in report
