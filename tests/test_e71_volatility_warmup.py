"""E-71, defect S2 as an opt-in rule: ``volatility_state_from_warmup`` (the owner's decision of 2026-11-17).

``docs/e71/defects/README.md`` (S2) proves that the abnormal-volatility limit cannot act in the first 744 in-window
bars of a run: it needs 24 bars of returns and 720 values of their volatility, and the harnesses call the engine for
in-window bars only. The S2 probe showed that warming the limit moves real runs (2 of 30), so a fix by default would
move recorded numbers; the rule is a key of the risk file that no recorded run's file sets. This file pins both
halves:

* **unset, nothing moves**: the harnesses never hand a warm-up bar to the engine, the engine refuses one, the policy
  snapshot and ``config.json`` do not name the key, and the entry of the ``xfail(strict)`` proof is approved as the
  proof records;
* **set, the limit is warm at the first in-window close**: both harnesses feed every warm-up close to the engine's
  volatility state and to nothing else of it (no day, no peak, no breach, no audit line), and the proof's entry is
  refused ``abnormal_volatility``. A warm-up shorter than 744 bars leaves the limit cold for the remainder.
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
    WARMUP_RISK_LIMIT_KEYS,
    ConfigError,
    RiskLimits,
    load_risk_limits,
    load_yaml,
)
from cts.core.time import MS_PER_DAY, MS_PER_HOUR, interval_to_ms
from cts.core.types import Bar
from cts.data.symbol_registry import DEFAULT_REGISTRY_PATH, SymbolRegistry
from cts.research import e71_launcher as launcher
from cts.risk.engine import RiskEngine
from cts.risk.ledger import ApprovalLedger
from cts.risk.policy import DEFAULT_RISK_CONFIG_PATH, VOL_BASELINE_WINDOW_BARS, VOL_WINDOW_BARS, RiskPolicy
from tests.harness_helpers import ScriptedStrategy, make_spec, run_synthetic
from tests.portfolio_helpers import market_of
from tests.risk_helpers import SYMBOL, FakeBook, intent, market
from tests.synthetic import START_MS, random_walk_bars
from tests.test_portfolio_harness import run_set

KEY = "volatility_state_from_warmup"
ROOT = Path(__file__).resolve().parent.parent
DEEP = Decimal("50000")  # volume per bar: the participation cap never binds on a 1,000 USD order
NEEDED = VOL_WINDOW_BARS + VOL_BASELINE_WINDOW_BARS  # 744 bars: 24 of returns, then 720 values of their volatility
START = START_MS - 40 * MS_PER_DAY  # 22 November 2023: every run of this file lies inside the train split


def _limits(value: object = True) -> RiskLimits:
    """``config/risk/phase1.yaml`` with the key added (the file itself is never touched)."""
    doc = dict(load_yaml(DEFAULT_RISK_CONFIG_PATH))
    limits = doc["limits"]
    assert isinstance(limits, dict)
    doc["limits"] = {**limits, KEY: value}
    return RiskLimits.from_mapping(doc, source="<phase1 + volatility state from the warm-up>")


def _engine(tmp_path: Path, limits: RiskLimits | None = None, name: str = "engine") -> RiskEngine:
    policy = RiskPolicy(
        limits=limits if limits is not None else load_risk_limits(DEFAULT_RISK_CONFIG_PATH),
        registry=SymbolRegistry.load(DEFAULT_REGISTRY_PATH),
        interval_ms=interval_to_ms("1h"),
    )
    return RiskEngine(policy, ApprovalLedger(tmp_path / f"{name}.db"))


def _calm_then_wild(calm: int, wild: int, *, symbol: str = SYMBOL) -> list[Bar]:
    """``calm`` bars at a volatility of 0.2 % a bar, then ``wild`` bars at fifteen times that."""
    quiet = random_walk_bars(calm, seed=1, vol=0.002, start_ms=START, symbol=symbol, volume=DEEP)
    loud = random_walk_bars(
        wild,
        seed=2,
        vol=0.03,
        start_price=float(quiet[-1].close),
        start_ms=START + calm * MS_PER_HOUR,
        symbol=symbol,
        volume=DEEP,
    )
    return quiet + loud


# --------------------------------------------------------------------------------------
# the key
# --------------------------------------------------------------------------------------


def test_the_key_is_a_group_of_its_own_and_no_risk_file_sets_it() -> None:
    """Moved at E-71 (S14): this pinned the list of opt-in keys as exactly the S3 key, the S4 key and this one. The
    S14 key was then added after them, so it now pins that the list begins with these three, in this order: a
    snapshot or a ``config.json`` that names them still names them so. The whole list is pinned where the last key
    is, ``tests/test_e71_exits_after_exception.py``."""
    assert tuple(WARMUP_RISK_LIMIT_KEYS) == (KEY,)
    assert tuple(OPT_IN_RISK_LIMIT_KEYS)[:3] == (*SAME_CLOSE_RISK_LIMIT_KEYS, *FLATTEN_RISK_LIMIT_KEYS, KEY)
    assert not set(WARMUP_RISK_LIMIT_KEYS) & (
        set(RISK_LIMIT_KEYS) | set(OPTIONAL_RISK_LIMIT_KEYS) | set(PHASE2_RISK_LIMIT_KEYS)
    )
    files = sorted((ROOT / "config" / "risk").glob("*.yaml"))
    assert len(files) >= 5
    for path in files:
        limits = load_risk_limits(path)
        assert limits.volatility_state_from_warmup is None and limits.warms_volatility is False, path.name


def test_unset_nothing_names_it_and_set_everything_does() -> None:
    plain = RiskPolicy.from_yaml()
    assert KEY not in plain.snapshot() and plain.warms_volatility is False
    record = make_spec(random_walk_bars(40, seed=1)).config_record()["risk"]
    assert isinstance(record, dict) and KEY not in record["limits"]
    limits = _limits()
    assert limits.volatility_state_from_warmup is True and limits.warms_volatility is True
    assert limits.config_hash != load_risk_limits(DEFAULT_RISK_CONFIG_PATH).config_hash
    policy = RiskPolicy(limits=limits, registry=plain.registry, interval_ms=plain.interval_ms)
    assert policy.snapshot()[KEY] is True and policy.policy_hash != plain.policy_hash
    record = make_spec(random_walk_bars(40, seed=1), risk_limits=limits).config_record()["risk"]
    assert isinstance(record, dict) and record["limits"][KEY] is True
    for bad in (1, 0, "true", None):
        with pytest.raises(ConfigError, match="must be true or false"):
            _limits(bad)
    assert _limits(False).warms_volatility is False


# --------------------------------------------------------------------------------------
# the engine: a warm-up bar feeds the volatility state and nothing else
# --------------------------------------------------------------------------------------


def test_the_engine_refuses_a_warm_up_bar_unless_the_policy_asks_for_it(tmp_path: Path) -> None:
    bars = random_walk_bars(3, seed=1)
    for limits in (None, _limits(False)):
        engine = _engine(tmp_path, limits, name=f"refuses-{limits is None}")
        with pytest.raises(ValueError, match="does not feed the volatility state from the warm-up"):
            engine.observe_warmup(bars[:1])
        assert engine.state_dict()["closes"] == {}, "nothing was fed"


def test_a_warm_up_bar_moves_the_volatility_state_and_nothing_else(tmp_path: Path) -> None:
    engine = _engine(tmp_path, _limits())
    bars = random_walk_bars(NEEDED + 5, seed=1, vol=0.002)
    for bar in bars[: NEEDED - 1]:
        engine.observe_warmup((bar,))
    assert not engine.vol_limit_warm(SYMBOL), "743 bars: one short of the 24 + 720 the limit needs"
    engine.observe_warmup((bars[NEEDED - 1],))
    assert engine.vol_limit_warm(SYMBOL) and not engine.vol_limit_active(SYMBOL)
    state = engine.state_dict()
    assert state["day"] is None and state["peak_equity"] is None and state["start_of_day_equity"] is None
    assert (state["halts"], state["mints"], state["evaluations"], state["seq"]) == (0, 0, 0, 0)
    assert not engine.halted and not engine.daily_loss_breached and engine.all_time_peak_equity is None
    with pytest.raises(ValueError, match="must arrive in order"):
        engine.observe_warmup((bars[NEEDED - 1],))
    # the run then begins as any run does, at its first in-window close, with the limit already warm
    book = FakeBook(Decimal(2000))
    first = bars[NEEDED]
    actions = engine.on_bar(book, market(first))
    assert actions.reasons == () and engine.vol_multiple(SYMBOL) is not None
    assert engine.evaluate(intent(first, "buy"), book, market(first)).approved, "calm bars: nothing to refuse"
    with pytest.raises(ValueError, match="must arrive in order"):
        engine.on_bar(book, market(bars[NEEDED - 1]))


def test_a_warm_up_shorter_than_the_limit_needs_leaves_it_cold_for_the_remainder(tmp_path: Path) -> None:
    engine = _engine(tmp_path, _limits())
    bars = random_walk_bars(NEEDED + 1, seed=1, vol=0.002)
    for bar in bars[:100]:
        engine.observe_warmup((bar,))
    book = FakeBook(Decimal(2000))
    for bar in bars[100 : NEEDED - 1]:
        engine.on_bar(book, market(bar))
    assert not engine.vol_limit_warm(SYMBOL), "100 warm-up bars and 643 in-window ones: still one short"
    engine.on_bar(book, market(bars[NEEDED - 1]))
    assert engine.vol_limit_warm(SYMBOL)


# --------------------------------------------------------------------------------------
# the single-symbol harness: the scenario of the defect proof
# --------------------------------------------------------------------------------------


def _proof(tmp_path: Path, limits: RiskLimits | None, trial_id: str) -> BacktestResult:
    """``test_s2_the_volatility_limit_is_warm_at_the_start_of_the_window``: 800 calm warm-up bars, then 30 in-window
    bars fifteen times as volatile, then an entry."""
    bars = _calm_then_wild(800, 40)
    kw: dict[str, object] = {"trial_id": trial_id, "start_index": 800}
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_synthetic(tmp_path, bars, scripted=ScriptedStrategy(SYMBOL, {830: "long"}), **kw)
    return result


def test_unset_the_entry_is_approved_as_the_proof_records(tmp_path: Path) -> None:
    for limits, name in ((None, "s2-unset"), (_limits(False), "s2-false")):
        first = _proof(tmp_path / name, limits, name).decisions[0]
        assert not first.reduce_only and first.approved and first.reasons == (), "the limit is cold: it cannot refuse"


def test_set_the_entry_is_refused_for_abnormal_volatility(tmp_path: Path) -> None:
    result = _proof(tmp_path, _limits(), "s2-set")
    first = result.decisions[0]
    assert not first.reduce_only and not first.approved and first.reasons == ("abnormal_volatility",)
    assert result.extra["halts"] == 0 and len(result.per_bar) == 40, "the window is the 40 bars it was"


def test_set_on_calm_bars_the_run_decides_as_it_did(tmp_path: Path) -> None:
    """Warming the limit changes a run only where the limit then acts. On bars whose volatility does not change, the
    decisions with the key are the decisions without it."""
    bars = random_walk_bars(1000, seed=5, vol=0.004, start_ms=START, volume=DEEP)
    runs = []
    for limits, name in ((None, "calm-unset"), (_limits(), "calm-set")):
        script = ScriptedStrategy(SYMBOL, {805: "long", 850: "short", 900: "long", 950: "flat"})
        kw: dict[str, object] = {"trial_id": name, "start_index": 800}
        if limits is not None:
            kw["risk_limits"] = limits
        _, result = run_synthetic(tmp_path / name, bars, scripted=script, **kw)
        runs.append([(d.decision_time_ms, d.side, d.approved_notional_usd, d.reasons) for d in result.decisions])
    assert runs[0] == runs[1] and len(runs[0]) >= 4


# --------------------------------------------------------------------------------------
# the symbol-set harness
# --------------------------------------------------------------------------------------


def _set_run(tmp_path: Path, limits: RiskLimits | None, trial_id: str) -> object:
    """A one-coin set: 770 calm and 30 wild warm-up bars, then the window. ``buy_hold`` asks to enter at the first
    in-window close, where a limit that saw the warm-up is active."""
    bars = _calm_then_wild(770, 70, symbol="AAAUSDT")
    ds = MarketDataSet.from_market_data(
        [market_of(bars)],
        start_ms=bars[800].open_time_ms,
        end_ms=bars[-1].close_time_ms,
        warmup_bars=800,
        listed={"AAAUSDT": (bars[0].open_time_ms, None)},
    )
    kw: dict[str, object] = {"trial_id": trial_id}
    if limits is not None:
        kw["risk_limits"] = limits
    _, result = run_set(tmp_path, ds, **kw)
    return result


def test_a_set_run_is_warm_at_its_first_close_only_with_the_key(tmp_path: Path) -> None:
    unset = _set_run(tmp_path / "u", None, "s2-set-unset")
    first = unset.decisions[0]  # type: ignore[attr-defined]
    assert first.approved and first.reasons == (), "as it was: the limit has seen nothing of the warm-up"
    with_key = _set_run(tmp_path / "k", _limits(), "s2-set-set")
    first = with_key.decisions[0]  # type: ignore[attr-defined]
    assert first.decision_time_ms == unset.decisions[0].decision_time_ms  # type: ignore[attr-defined]
    assert not first.approved and first.reasons == ("abnormal_volatility",)


# --------------------------------------------------------------------------------------
# the identity check on real bars: its manifest
# --------------------------------------------------------------------------------------


def test_the_identity_manifest_is_the_twelve_runs_of_the_s3_check_under_other_ids() -> None:
    """``docs/e71/run_manifest_s2_identity.json``: the three identity references and ``bos_choch/leg_following`` as
    the system stands on the nine voting coins, made again from a checkout that holds this rule. Every one has a
    warm-up, so each passes through the branch the rule added; no entry's risk file sets an opt-in key."""
    spec = importlib.util.spec_from_file_location(
        "e71_build_identity", ROOT / "docs/e71/build_run_manifest_s3_identity.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert builder.OUT_S2.read_text(encoding="utf-8") == builder.render(builder.PREFIX_S2)
    raw = json.loads(builder.OUT_S2.read_text(encoding="utf-8"))
    earlier = json.loads(builder.OUT.read_text(encoding="utf-8"))
    assert raw["counts"] == earlier["counts"] == {"total": 12, "identity": 9, "identity_reference": 3}
    for run, twin in zip(raw["runs"], earlier["runs"], strict=True):
        assert run["trial_id"] == "e71-s2id-" + run["original"][len("e71-") :] and run["original"] == twin["original"]
        assert {k: v for k, v in run.items() if k != "trial_id"} == {k: v for k, v in twin.items() if k != "trial_id"}
    used: set[str] = set()
    for path in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if path != builder.OUT_S2:
            used |= {r["trial_id"] for r in json.loads(path.read_text(encoding="utf-8"))["runs"]}
    assert not {r["trial_id"] for r in raw["runs"]} & used
    closed = launcher.WindowPolicy.load()
    for entry in launcher.load_manifest(builder.OUT_S2):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed
        assert entry.end[:10] <= "2023-01-31" and entry.warmup_bars >= NEEDED
        limits = load_yaml(ROOT / entry.risk_config)["limits"]
        assert isinstance(limits, dict) and not set(OPT_IN_RISK_LIMIT_KEYS) & set(limits)


# --------------------------------------------------------------------------------------
# the committed evidence and the record
# --------------------------------------------------------------------------------------


def test_the_decision_the_rule_and_the_evidence_are_recorded() -> None:
    """The owner's decision of 2026-11-17 is in the policy, the protocol, the defect register and the report, each
    saying that the default is as it was. The committed evidence says what they say: every identity pair identical
    and both committed rows reproduced; and the probe's figures, which are why the rule is not the default, are the
    ones the report's table gives."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    evidence = ROOT / "docs" / "e71" / "evidence"
    identity = json.loads((evidence / "rerun" / "s2_identity.json").read_text(encoding="utf-8"))
    assert identity["counts"] == {"identical": 12} and identity["recorded_counts"] == {"identical": 2}
    made_at = {p["rerun_git_sha"] for p in identity["pairs"]}
    assert len(made_at) == 1 and made_at.isdisjoint({p["original_git_sha"] for p in identity["pairs"]})
    probe = json.loads((evidence / "phase2" / "probe_s2.json").read_text(encoding="utf-8"))
    cold = sum(p["abnormal_volatility_rejections"][0] for p in probe["pairs"])
    warm = sum(p["abnormal_volatility_rejections"][1] for p in probe["pairs"])
    changed = [p for p in probe["pairs"] if not p["identical"]]
    assert (len(probe["pairs"]), probe["changed"], cold, warm) == (30, 2, 100, 148)
    assert [(p["symbol"], p["strategy"]) for p in changed] == [("BTCUSDT", "buy_hold"), ("ETHUSDT", "buy_hold")]
    assert [f"{100 * r:+.1f}" for r in changed[0]["net_return"]] == ["+63.8", "+62.7"]
    assert [f"{100 * r:+.1f}" for r in changed[1]["net_return"]] == ["-10.6", "-10.2"]

    policy = flat("RISK_POLICY.md")
    assert f"`{KEY}` (optional boolean; unset in every risk file a recorded run reads)" in policy
    assert f"`{KEY}: true` hands every warm-up close to the engine's volatility state" in policy
    assert "and to nothing else of the engine" in policy and "at least 744 bars long" in policy
    section = flat("BACKTEST_PROTOCOL.md").split("## 13. Defects fixed at E-71")[1]
    opt_in = section.split("**S2 since 2026-11-17: an opt-in rule")[1]
    assert KEY in opt_in and "(S2) is still open for every risk file a recorded run reads" in opt_in
    assert "changed 2 of 30 runs" in opt_in and "No run was made with the key itself" in opt_in
    register = flat("e71", "defects", "README.md").split("**Note added on 2026-11-17: the owner's decision on S2.**")[1]
    assert KEY in register and '"رفع انتخابی" ("the opt-in fix")' in register
    assert "stays `xfail(strict=True)`" in register and "148 against 100" in register
    report = flat("E71_REPORT.md").split("## 16. Addendum, 2026-11-17: the owner's decision on S2")[1]
    assert KEY in report and '"رفع انتخابی" ("the opt-in fix")' in report and "12 of 12 identical" in report
    assert "| 100 | 148 |" in report and "| +63.8 % | +62.7 % |" in report and "| −10.6 % | −10.2 % |" in report
