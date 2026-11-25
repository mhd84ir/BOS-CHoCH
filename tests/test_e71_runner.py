"""E-71: the launcher of ``docs/E71_PROTOCOL.md`` section 9.1 (``cts/research/e71_launcher.py``), on fixtures.

What these tests pin, with no market data:

* the committed manifest is what its builder builds, and every one of its entries is a run the launcher may make;
* no command line the launcher builds carries ``--split``, ``--splits`` or ``--unlock-test``, and the window is always
  ``--start`` / ``--end``;
* the window rule of section 2: a window outside the train split is refused always, a window that reads the holdout
  (``--end 2023-02-01`` reads one bar of it) is refused while the holdout is closed;
* the id rule and the H5 rule of section 3: only ``H1``, ``H3-dev``, ``H4-dev`` and ``E71`` run, and a strategy of the
  closed family H5 is refused under every one of them;
* resuming: a completed entry is skipped, a refusal is a result and is not repeated, a killed attempt is repeated
  under ``<id>-r2``, a failed one only on request, a conditional entry waits for the trial it names;
* the places: nothing inside the data store, nothing from the main checkout, ``CTS_DATA_DIR`` unset;
* compression: every gzipped file reads back to the same bytes and the analytics read the run as before;
* end to end on a fixture store (January 2024, inside the train split): the command line of a per-coin entry runs the
  symbol-set harness of the real CLI under ``H1``, the family id of the strategy, and a second invocation runs nothing.
"""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import importlib.util
import json
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.backtest import __main__ as cli
from cts.backtest.result import open_artifact_text
from cts.research import e71_launcher as launcher
from cts.research.e71_launcher import Entry, LauncherError, WindowPolicy
from cts.validation.registry import TrialRegistry
from tests.test_fail_closed_reads import _write_store

ROOT = launcher.ROOT
POLICY = WindowPolicy.load()
OPEN = WindowPolicy.load(holdout_open=True)


def _entry(**changes: object) -> Entry:
    """A per-coin entry of the manifest's shape; ``changes`` replace fields."""
    base = Entry(
        order=1,
        trial_id="t-1",
        step="coin",
        harness="set",
        strategy="buy_hold",
        variant="default",
        symbol=None,
        symbols_file="docs/e71/coins/BTCUSDT.txt",
        start="2020-09-01",
        end="2023-01-31T23:59:59.999Z",
        warmup_bars=8760,
        exchange_step_sizes=False,
        costs="1.0",
        risk_config="config/risk/phase1.yaml",
        execution_config="config/execution/phase1.yaml",
        hypothesis_id="H1",
        purpose="e71-baseline",
        condition=None,
        reproduces=None,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


def _argv(entry: Entry, trial_id: str | None = None) -> list[str]:
    return launcher.build_argv(
        entry,
        data_dir=Path("/d"),
        registry=Path("/r/trials.db"),
        artifacts_dir=Path("/a"),
        trial_id=trial_id or entry.trial_id,
    )


# --------------------------------------------------------------------------------------
# the committed manifest
# --------------------------------------------------------------------------------------


def test_the_committed_manifest_is_what_its_builder_builds() -> None:
    spec = importlib.util.spec_from_file_location("e71_build_run_manifest", ROOT / "docs/e71/build_run_manifest.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert launcher.DEFAULT_MANIFEST.read_text(encoding="utf-8") == builder.render()


def test_every_entry_of_the_committed_manifest_may_run() -> None:
    entries = launcher.load_manifest(launcher.DEFAULT_MANIFEST)
    assert len(entries) == 450 and [e.order for e in entries] == list(range(1, 451))
    for entry in entries:
        launcher.check_entry(entry, POLICY)
    steps: dict[str, int] = {}
    for entry in entries:
        steps[entry.step] = steps.get(entry.step, 0) + 1
    assert steps == {
        "smoke": 1,
        "reference": 3,
        "coin": 361,
        "coin_full_window": 48,
        "portfolio": 19,
        "portfolio_signal_level": 18,
    }
    assert sum(1 for e in entries if e.condition is not None) == 12
    assert {e.hypothesis_id for e in entries} == {"H1", "H3-dev", "H4-dev"}
    assert entries[0].step == "smoke" and entries[4].strategy == "bos_choch", "the smoke run, then BOS/CHoCH first"


PHASE3 = ROOT / "docs" / "e71" / "run_manifest_phase3.json"


def test_the_phase_3_manifest_is_the_addendums_table() -> None:
    """``docs/e71/addendum_1_phase3_candidates.md`` section 4: 46 variants, 468 per-coin runs and 12 book runs."""
    spec = importlib.util.spec_from_file_location("e71_build_phase3", ROOT / "docs/e71/build_run_manifest_phase3.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert PHASE3.read_text(encoding="utf-8") == builder.render()
    entries = launcher.load_manifest(PHASE3)
    for entry in entries:
        launcher.check_entry(entry, POLICY)
        argv = _argv(entry)
        assert launcher.module_of(argv) == launcher.OVERLAY_MODULE and not set(launcher.NEVER_PASSED) & set(argv)
    assert {e.hypothesis_id for e in entries} == {"E71"} and len(entries) == 480
    runs: dict[str, int] = {}
    variants: dict[str, set[tuple[str, str, str]]] = {}
    for entry in entries:
        name = str(entry.overlay_name)
        runs[name] = runs.get(name, 0) + 1
        variants.setdefault(name, set()).add((entry.strategy, entry.variant, entry.overlay_label))
    assert runs == {"vol_scaled": 144, "loss_limit": 108, "regime_gate": 72, "loss_brake": 144, "book_brake": 12}
    assert {name: len(v) for name, v in variants.items()} == {
        "vol_scaled": 12,
        "loss_limit": 9,
        "regime_gate": 4,
        "loss_brake": 12,
        "book_brake": 9,
    }
    assert sum(len(v) for v in variants.values()) == 46, "N of line 9 of the acceptance rule"
    coins = {Path(str(e.symbols_file)).stem for e in entries if e.step == "overlay"}
    phase1 = {
        Path(str(e.symbols_file)).stem
        for e in launcher.load_manifest(launcher.DEFAULT_MANIFEST)
        if e.tier in ("large", "mid", "small")
    }
    assert coins == phase1 and len(coins) == 9, "the nine voting coins of Phase 1 and no stress coin"
    assert {(e.window, e.envelope) for e in entries if e.step == "overlay"} == {("w2009", "sig")}
    assert {(e.window, e.envelope) for e in entries if e.step == "overlay_book"} == {("w2002", "asis")}
    # an overlay run has a base among the Phase-1 runs: the same strategy, coin, window, envelope and costs
    base_ids = {e.trial_id for e in launcher.load_manifest(launcher.DEFAULT_MANIFEST)}
    for entry in entries:
        tag = entry.strategy if entry.variant == "default" else f"{entry.strategy}.{entry.variant}"
        where = "u237" if entry.step == "overlay_book" else Path(str(entry.symbols_file)).stem
        kind = "port" if entry.step == "overlay_book" else "coin"
        base = f"e71-p1-{kind}-{tag}-{where}-{entry.window}-{entry.envelope}-{entry.costs[0]}x"
        assert base in base_ids, f"{entry.trial_id} has no Phase-1 base {base}"


def test_no_command_line_carries_a_split_or_an_unlock() -> None:
    for entry in launcher.load_manifest(launcher.DEFAULT_MANIFEST):
        argv = _argv(entry)
        assert not set(launcher.NEVER_PASSED) & set(argv), entry.trial_id
        assert argv[argv.index("--start") + 1] == entry.start and argv[argv.index("--end") + 1] == entry.end
        assert argv[argv.index("--data-dir") + 1] == "/d" and argv[argv.index("--registry") + 1] == "/r/trials.db"
        assert argv[argv.index("--trial-id") + 1] == entry.trial_id
        assert ("--symbols-file" in argv) != ("--symbol" in argv)


def test_the_command_line_of_a_per_coin_entry() -> None:
    by_id = {e.trial_id: e for e in launcher.load_manifest(launcher.DEFAULT_MANIFEST)}
    entry = by_id["e71-p1-coin-bos_choch.leg_following-ETHUSDT-w2009-sig-2x"]
    assert _argv(entry, "x-r2") == [
        "--strategy",
        "bos_choch",
        "--variant",
        "leg_following",
        "--symbols-file",
        "docs/e71/coins/ETHUSDT.txt",
        "--start",
        "2020-09-01",
        "--end",
        "2023-01-31T23:59:59.999Z",
        "--warmup-bars",
        "8760",
        "--costs",
        "2.0",
        "--risk-config",
        "config/risk/e71_signal_level.yaml",
        "--execution-config",
        "config/execution/e71_signal_level.yaml",
        "--hypothesis-id",
        "H1",
        "--purpose",
        "e71-cost-sensitivity",
        "--trial-id",
        "x-r2",
        "--data-dir",
        "/d",
        "--registry",
        "/r/trials.db",
        "--artifacts-dir",
        "/a",
    ]


def test_the_command_lines_of_a_portfolio_entry_and_of_the_single_symbol_reference() -> None:
    by_id = {e.trial_id: e for e in launcher.load_manifest(launcher.DEFAULT_MANIFEST)}
    portfolio = _argv(by_id["e71-p1-port-rank_momentum-u237-w2002-asis-1x"])
    assert portfolio[:4] == ["--strategy", "rank_momentum", "--symbols-file", "config/universe_screen.json"]
    assert "--variant" not in portfolio and "--exchange-step-sizes" in portfolio
    assert portfolio[portfolio.index("--hypothesis-id") + 1] == "H4-dev"
    assert portfolio[portfolio.index("--risk-config") + 1] == "config/risk/h3.yaml"
    single = _argv(by_id["e71-p1-ref-bos_choch.leg_following-BTCUSDT-2021Q1"])
    assert single[single.index("--symbol") + 1] == "BTCUSDT" and "--symbols-file" not in single
    assert "--exchange-step-sizes" not in single


# --------------------------------------------------------------------------------------
# what may run
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "says"),
    [
        ("2020-09-01", "2023-02-01", "reads the holdout"),  # a bare date is 00:00: one bar of the holdout
        ("2023-02-01", "2024-01-31T23:59:59.999Z", "reads the holdout"),
        ("2020-01-31", "2021-01-01", "inside the train split"),
        ("2023-06-01", "2024-02-01", "inside the train split"),  # one bar of the validation split
        ("2024-03-01", "2024-04-01", "inside the train split"),
        ("2025-06-01", "2025-07-01", "inside the train split"),  # the test split
        ("2021-01-01", "2021-01-01", "is empty"),
        ("2021-01-01", "soon", "cannot parse"),
    ],
)
def test_a_window_outside_the_exploration_window_is_refused(start: str, end: str, says: str) -> None:
    with pytest.raises(LauncherError, match=says):
        POLICY.check(start, end)
    with pytest.raises(LauncherError, match=says):
        launcher.check_entry(_entry(start=start, end=end), POLICY)


def test_the_holdout_opens_only_inside_the_train_split() -> None:
    POLICY.check("2020-02-01", launcher.EXPLORATION_END)
    OPEN.check("2023-02-01", "2024-01-31T23:59:59.999Z")
    with pytest.raises(LauncherError, match="inside the train split"):
        OPEN.check("2023-02-01", "2024-02-01")
    assert POLICY.train_start_ms == 1_580_515_200_000 and POLICY.train_end_ms == 1_706_745_599_999


@pytest.mark.parametrize("family_id", ["H2", "H3", "H4", "H5", "H5-dev", "HX", "h1", ""])
def test_only_the_four_ids_of_the_protocol_run(family_id: str) -> None:
    with pytest.raises(LauncherError, match="is not one of H1, H3-dev, H4-dev, E71|non-empty"):
        launcher.check_entry(_entry(hypothesis_id=family_id), POLICY)
    assert launcher.ADMITTED_IDS == ("H1", "H3-dev", "H4-dev", "E71")


@pytest.mark.parametrize(
    ("strategy", "variant", "own", "others"),
    [
        ("buy_hold", "default", ("H1",), ("H3-dev", "H4-dev", "E71")),
        ("bos_choch", "leg_following", ("H1",), ("H3-dev", "H4-dev", "E71")),
        ("rank_carry", "default", ("H3-dev",), ("H1", "H4-dev", "E71")),
        ("market_ew", "default", ("H3-dev",), ("H1", "H4-dev", "E71")),
        ("rank_momentum", "default", ("H4-dev",), ("H1", "H3-dev", "E71")),
        ("flat", "default", ("H1", "H3-dev"), ("H4-dev", "E71")),
    ],
)
def test_a_catalog_strategy_runs_under_its_own_familys_id_and_no_other(
    strategy: str, variant: str, own: tuple[str, ...], others: tuple[str, ...]
) -> None:
    """Section 3.2 as a check: a strategy that nothing wraps is never filed under another family's id or under E71.

    Moved at E-76: the last assertion compared the launcher's ids with the whole catalog; family H7's two strategies
    joined the catalog after E-71, and the launcher checks an entry against the catalog as E-71 ran it
    (``e71_strategy_ids``, which leaves out ``ADDED_AFTER_E71``), so it compares with that. An entry naming an H7
    strategy is still refused as before E-76 (``tests/test_lowvol_strategies.py::TestE71ToolsStillRefuseThem``)."""
    for family_id in own:
        launcher.check_entry(_entry(strategy=strategy, variant=variant, hypothesis_id=family_id), POLICY)
    for family_id in others:
        with pytest.raises(LauncherError, match="nothing is relabelled under another id"):
            launcher.check_entry(_entry(strategy=strategy, variant=variant, hypothesis_id=family_id), POLICY)
    assert set(launcher.FAMILY_IDS) | set(launcher.TSM_STRATEGY_CLASSES) == {
        s.split("/")[0] for s in launcher.e71_strategy_ids()
    }, "every strategy of E-71's catalog has its id here, or is refused as H5"
    assert {s.split("/")[0] for s in launcher.strategy_ids()} - {
        s.split("/")[0] for s in launcher.e71_strategy_ids()
    } == set(launcher.ADDED_AFTER_E71), "the rest of the catalog came after E-71"


def _overlay(name: str, params: dict[str, str], **changes: object) -> Entry:
    changes.setdefault("hypothesis_id", "E71")
    return _entry(overlay={"name": name, "params": params}, **changes)


def test_an_overlay_entry_runs_the_overlay_runner_under_e71() -> None:
    entry = _overlay("vol_scaled", {"sigma_target": "0.60"}, strategy="bos_choch", variant="leg_following")
    launcher.check_entry(entry, POLICY)
    argv = _argv(entry)
    assert argv[:8] == [
        "--strategy",
        "bos_choch",
        "--variant",
        "leg_following",
        "--overlay",
        "vol_scaled",
        "--overlay-param",
        "sigma_target=0.60",
    ]
    assert launcher.module_of(argv) == "cts.research.e71_overlay_run"
    assert launcher.module_of(_argv(_entry())) == "cts.backtest"
    assert entry.overlay_label == "vol_scaled:0.60" and _entry().overlay_label == ""
    gate = _overlay("regime_gate", {})
    launcher.check_entry(gate, POLICY)
    assert "--overlay-param" not in _argv(gate) and gate.overlay_label == "regime_gate"
    book = _overlay("book_brake", {"theta": "0.075"}, strategy="market_ew", symbols_file="config/universe_screen.json")
    launcher.check_entry(book, POLICY)
    assert not set(launcher.NEVER_PASSED) & set(_argv(book))


@pytest.mark.parametrize(
    ("name", "params", "changes", "says"),
    [
        ("vol_scaled", {"sigma_target": "0.60"}, {"hypothesis_id": "H1"}, "registers under E71"),
        ("vol_scaled", {"sigma_target": "0.60"}, {"strategy": "tsm_12_1", "variant": "long_short"}, "H5 in substance"),
        ("loss_limit", {"limit": "0.10"}, {}, "one trade"),  # the default entry is buy_hold
        ("vol_scaled", {}, {}, "takes exactly"),
        ("regime_gate", {"x": "1"}, {}, "takes exactly"),
        ("trailing_stop", {}, {}, "unknown overlay"),
        ("book_brake", {"theta": "0.075"}, {}, "wraps a book"),
        ("vol_scaled", {"sigma_target": "0.60"}, {"strategy": "market_ew"}, "wraps a single-symbol strategy"),
        ("regime_gate", {}, {"strategy": "naive_tsm"}, "closed family H5"),
        ("regime_gate", {}, {"harness": "single", "symbol": "BTCUSDT", "symbols_file": None}, "symbol-set harness"),
        ("regime_gate", {}, {"end": "2023-02-01"}, "reads the holdout"),
    ],
)
def test_an_overlay_entry_outside_the_addendum_is_refused(
    name: str, params: dict[str, str], changes: dict[str, object], says: str
) -> None:
    with pytest.raises(LauncherError, match=says):
        launcher.check_entry(_overlay(name, params, **changes), POLICY)


@pytest.mark.parametrize("strategy", ["tsm_vol_scaled", "tsm_vol_scaled_banded", "naive_tsm"])
@pytest.mark.parametrize("family_id", ["H1", "H3-dev", "H4-dev", "E71"])
def test_a_strategy_of_the_closed_family_is_refused_under_every_id(strategy: str, family_id: str) -> None:
    entry = _entry(strategy=strategy, hypothesis_id=family_id, symbols_file="config/universe_screen.json")
    with pytest.raises(LauncherError, match="closed family H5"):
        launcher.check_entry(entry, POLICY)


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"strategy": "bos_choch", "variant": "default"}, "not in the strategy catalog"),
        ({"strategy": "nothing"}, "not in the strategy catalog"),
        ({"risk_config": "config/risk/absent.yaml"}, "not a file of the checkout"),
        ({"execution_config": str(ROOT / "config/execution/phase1.yaml")}, "not a file of the checkout"),
        ({"symbols_file": None}, "names a symbols file"),
        ({"symbol": "BTCUSDT"}, "names a symbols file"),
        ({"harness": "single"}, "names a symbol and no symbols file"),
        ({"harness": "other"}, "harness"),
        ({"costs": "0"}, "must be positive"),
        ({"costs": "twice"}, "not a number"),
        ({"warmup_bars": -1}, "warmup_bars"),
        ({"trial_id": "a b"}, "trial id"),
        ({"trial_id": "../x"}, "trial id"),
    ],
)
def test_a_malformed_entry_is_refused(changes: dict[str, object], says: str) -> None:
    with pytest.raises(LauncherError, match=says):
        launcher.check_entry(_entry(**changes), POLICY)


def test_a_manifest_with_a_repeated_id_is_refused(tmp_path: Path) -> None:
    raw = json.loads(launcher.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    raw["runs"] = [raw["runs"][0], {**raw["runs"][1], "trial_id": raw["runs"][0]["trial_id"]}]
    path = tmp_path / "m.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(LauncherError, match="duplicate trial_id"):
        launcher.load_manifest(path)
    with pytest.raises(LauncherError, match="not in the manifest"):
        launcher.select(launcher.load_manifest(launcher.DEFAULT_MANIFEST), steps=["coins"], only=[])


# --------------------------------------------------------------------------------------
# earlier attempts
# --------------------------------------------------------------------------------------


def _plan(attempts: Sequence[tuple[str, str]], *, taken: Sequence[str] = (), **kwargs: object) -> launcher.Plan:
    kwargs.setdefault("condition", lambda entry: True)
    return launcher.plan_entry(_entry(), attempts, taken=lambda t: t in taken, **kwargs)  # type: ignore[arg-type]


def test_the_plan_of_an_entry_follows_its_earlier_attempts() -> None:
    assert _plan([]) == launcher.Plan(_entry(), "run", "t-1")
    assert _plan([("t-1", "completed")]).action == "done"
    assert _plan([("t-1", "interrupted"), ("t-1-r2", "completed")]).trial_id == "t-1-r2"
    # a killed attempt keeps its row: the id is not reused
    again = _plan([("t-1", "interrupted")], taken=["t-1"])
    assert (again.action, again.trial_id) == ("run", "t-1-r2")
    assert _plan([("t-1", "killed")], taken=["t-1", "t-1-r2"]).trial_id == "t-1-r3"
    assert _plan([("t-1", "killed"), ("t-1-r2", "interrupted")], taken=["t-1", "t-1-r2"]).action == "exhausted"
    # a run that ended failed is not repeated unless asked
    assert _plan([("t-1", "failed")], taken=["t-1"]).action == "failed"
    retried = _plan([("t-1", "failed")], taken=["t-1"], retry_failed=True)
    assert (retried.action, retried.trial_id) == ("run", "t-1-r2")
    # a refusal by a guard is a result
    assert _plan([("t-1", "refused")]).action == "refused"
    # a bad input registered nothing: the same id is free
    assert _plan([("t-1", "bad_input")]) == launcher.Plan(_entry(), "run", "t-1")


def test_a_conditional_entry_waits_for_the_trial_it_names() -> None:
    assert _plan([], condition=lambda entry: None).action == "waiting"
    assert _plan([], condition=lambda entry: False).action == "condition_not_met"
    assert _plan([], condition=lambda entry: True).action == "run"
    assert launcher.condition_records({"halts": 1, "stopped": False, "risk_flatten_decisions": 0})
    assert launcher.condition_records({"halts": 0, "stopped": True, "risk_flatten_decisions": 0})
    assert launcher.condition_records({"halts": 0, "stopped": False, "risk_flatten_decisions": 2})
    assert not launcher.condition_records({"halts": 0, "stopped": False, "risk_flatten_decisions": 0, "halted": False})


def test_the_log_gives_every_attempt_its_outcome(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    assert launcher.read_log(log) == [] and launcher.attempts_by_entry([]) == {}
    for record in (
        {"event": "start", "trial_id": "a", "base_trial_id": "a"},
        {"event": "end", "trial_id": "a", "base_trial_id": "a", "outcome": "killed"},
        {"event": "start", "trial_id": "a-r2", "base_trial_id": "a"},
        {"event": "end", "trial_id": "a-r2", "base_trial_id": "a", "outcome": "completed"},
        {"event": "compressed", "trial_id": "a-r2", "base_trial_id": "a", "files": 2},
        {"event": "start", "trial_id": "b", "base_trial_id": "b"},
    ):
        launcher.append_log(log, record)
    assert launcher.attempts_by_entry(launcher.read_log(log)) == {
        "a": [("a", "killed"), ("a-r2", "completed")],
        "b": [("b", "interrupted")],
    }


def test_the_registry_is_asked_without_being_written(tmp_path: Path) -> None:
    path = tmp_path / "trials.db"
    assert not launcher.registry_has(path, "x") and not path.exists()
    sqlite3.connect(path).close()
    assert not launcher.registry_has(path, "x"), "a registry without its table holds nothing"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE trials (trial_id TEXT)")
    con.execute("INSERT INTO trials VALUES ('x')")
    con.commit()
    con.close()
    before = path.read_bytes()
    assert launcher.registry_has(path, "x") and not launcher.registry_has(path, "x-r2")
    assert path.read_bytes() == before


# --------------------------------------------------------------------------------------
# the places
# --------------------------------------------------------------------------------------


def test_nothing_is_written_inside_the_data_store_or_from_the_main_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CTS_DATA_DIR", raising=False)
    data, scratch, checkout = tmp_path / "data", tmp_path / "scratch", tmp_path / "checkout"
    for place in (data, scratch, checkout):
        place.mkdir()
    ok = {"data_dir": data, "registry": scratch / "trials.db", "artifacts_dir": scratch / "artifacts"}
    monkeypatch.setattr(launcher, "main_worktree", lambda root=checkout: tmp_path / "main")
    launcher.check_places(**ok, root=checkout)
    for changes, says in (
        ({"registry": data / "trials.db"}, "inside the data store"),
        ({"artifacts_dir": data / "x" / "artifacts"}, "inside the data store"),
        ({"data_dir": tmp_path / "absent"}, "not a directory"),
        ({"registry": tmp_path / "main" / "state" / "trials.db"}, "main checkout's state/trials.db"),
        ({"registry": checkout / "state" / "trials.db"}, "inside the run checkout"),
        ({"artifacts_dir": checkout / "artifacts"}, "inside the run checkout"),
    ):
        with pytest.raises(LauncherError, match=says):
            launcher.check_places(**{**ok, **changes}, root=checkout)
    with pytest.raises(LauncherError, match="no run starts from the main checkout"):
        launcher.check_places(**ok, root=tmp_path / "main")
    monkeypatch.setenv("CTS_DATA_DIR", str(data))
    with pytest.raises(LauncherError, match="CTS_DATA_DIR is set"):
        launcher.check_places(**ok, root=checkout)


def test_the_main_checkout_is_the_first_worktree_of_the_repository() -> None:
    main = launcher.main_worktree()
    assert main is not None and (main / ".git").exists()
    sha, _dirty = launcher.head()
    assert len(sha) == 40
    assert launcher.is_committed(ROOT / "docs" / "E71_PROTOCOL.md")
    assert not launcher.is_committed(ROOT / "docs" / "e71" / "absent.md")


def test_the_script_is_the_command_line_of_the_module() -> None:
    spec = importlib.util.spec_from_file_location("e71_script_run", ROOT / "scripts" / "experiments" / "e71_run.py")
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    assert loaded.main is launcher.main


# --------------------------------------------------------------------------------------
# compression
# --------------------------------------------------------------------------------------


def test_a_compressed_file_reads_back_to_the_same_bytes(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    big = "close_time_ms,equity_usd\n" + "".join(f"{i},{1000 + i}.5\n" for i in range(2000))
    (run / "per_bar.csv").write_text(big, encoding="utf-8")
    (run / "fills.jsonl").write_text('{"a":1}\n' * 1000, encoding="utf-8")
    (run / "liquidations.jsonl").write_text("", encoding="utf-8")
    (run / "metrics.json").write_text(json.dumps({"x": "y" * 9000}), encoding="utf-8")
    (run / "state").mkdir()
    record = launcher.compress_run(run)
    assert sorted(record) == ["fills.jsonl", "per_bar.csv"]
    assert sorted(p.name for p in run.iterdir()) == [
        "compressed.json",
        "fills.jsonl.gz",
        "liquidations.jsonl",
        "metrics.json",
        "per_bar.csv.gz",
        "state",
    ]
    assert record["per_bar.csv"]["sha256"] == hashlib.sha256(big.encode()).hexdigest()
    assert record["per_bar.csv"]["bytes"] == len(big.encode())
    with open_artifact_text(run / "per_bar.csv") as fh:
        assert fh.read() == big
    assert json.loads((run / "compressed.json").read_text(encoding="utf-8")) == record
    first = (run / "per_bar.csv.gz").read_bytes()
    assert launcher.compress_run(run) == record, "a second call finds nothing to do"
    assert (run / "per_bar.csv.gz").read_bytes() == first


def test_a_gz_left_beside_its_plain_file_is_written_again(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    text = "x\n" * 5000
    (run / "equity.csv").write_text(text, encoding="utf-8")
    (run / "equity.csv.gz").write_bytes(b"half a file")
    launcher.compress_run(run)
    assert not (run / "equity.csv").exists()
    assert gzip.decompress((run / "equity.csv.gz").read_bytes()).decode() == text


# --------------------------------------------------------------------------------------
# the loop, with a scripted child
# --------------------------------------------------------------------------------------


class _Child:
    """Stands in for ``python -m cts.backtest``: writes a run directory and returns the scripted exit code."""

    def __init__(self, artifacts: Path, codes: dict[str, int] | None = None, metrics: dict[str, object] | None = None):
        self.artifacts = artifacts
        self.codes = codes or {}
        self.metrics = metrics or {"halts": 0, "stopped": False, "risk_flatten_decisions": 0}
        self.calls: list[str] = []

    def __call__(self, argv: Sequence[str], stdout: Path, stderr: Path) -> int:
        trial_id = argv[argv.index("--trial-id") + 1]
        self.calls.append(trial_id)
        code = self.codes.get(trial_id, 0)
        if code == -9:
            raise KeyboardInterrupt
        if code in (0, 1):  # a registered run leaves its directory
            run = self.artifacts / "runs" / trial_id
            run.mkdir(parents=True)
            if code == 0:
                (run / "metrics.json").write_text(json.dumps(self.metrics), encoding="utf-8")
                (run / "equity.csv").write_text("close_time_ms,equity_usd\n" + "1,2\n" * 2000, encoding="utf-8")
        return code


def _loop(tmp_path: Path, entries: Sequence[Entry], child: _Child, **kwargs: object) -> launcher.Summary:
    said: list[str] = []
    kwargs.setdefault("say", said.append)
    return launcher.run_entries(
        entries,
        policy=POLICY,
        data_dir=tmp_path / "data",
        registry=tmp_path / "trials.db",
        artifacts_dir=tmp_path / "artifacts",
        execute=child,
        git_sha="0" * 40,
        **kwargs,  # type: ignore[arg-type]
    )


def _three() -> list[Entry]:
    return [_entry(order=i, trial_id=f"t-{i}") for i in (1, 2, 3)]


def test_entries_run_in_order_once_and_are_compressed(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts")
    first = _loop(tmp_path, _three(), child)
    assert child.calls == ["t-1", "t-2", "t-3"] and first.ran == ["t-1", "t-2", "t-3"] and first.exit_code == 0
    run = tmp_path / "artifacts" / "runs" / "t-2"
    assert (run / "equity.csv.gz").is_file() and not (run / "equity.csv").exists()
    events = [(r["event"], r["trial_id"]) for r in launcher.read_log(tmp_path / "artifacts" / launcher.LOG_NAME)]
    assert events[:3] == [("start", "t-1"), ("end", "t-1"), ("compressed", "t-1")] and len(events) == 9
    again = _loop(tmp_path, _three(), child)
    assert child.calls == ["t-1", "t-2", "t-3"], "nothing runs twice"
    assert again.ran == [] and again.done_before == ["t-1", "t-2", "t-3"] and again.exit_code == 0


def test_the_smoke_and_reference_runs_stay_uncompressed(tmp_path: Path) -> None:
    entries = [_entry(order=1, trial_id="s", step="smoke"), _entry(order=2, trial_id="r", step="reference")]
    _loop(tmp_path, entries, _Child(tmp_path / "artifacts"))
    for trial_id in ("s", "r"):
        assert (tmp_path / "artifacts" / "runs" / trial_id / "equity.csv").is_file()


def test_a_refusal_is_recorded_and_the_rest_go_on(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts", {"t-2": 3})
    summary = _loop(tmp_path, _three(), child)
    assert summary.ran == ["t-1", "t-3"] and summary.refused == ["t-2"] and summary.exit_code == 0
    again = _loop(tmp_path, _three(), child)
    assert child.calls == ["t-1", "t-2", "t-3"], "a refused entry is not tried again"
    assert again.refused == ["t-2"] and again.exit_code == 0


def test_a_failed_run_is_not_repeated_unless_asked(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts", {"t-1": 1})
    summary = _loop(tmp_path, _three(), child)
    assert summary.not_completed == ["t-1"] and summary.ran == ["t-2", "t-3"] and summary.exit_code == 1
    assert _loop(tmp_path, _three(), child).not_completed == ["t-1"] and child.calls == ["t-1", "t-2", "t-3"]
    retried = _loop(tmp_path, _three(), child, retry_failed=True)
    assert child.calls[-1] == "t-1-r2" and retried.ran == ["t-1"] and retried.exit_code == 0


def test_three_attempts_in_a_row_that_do_not_complete_stop_the_launcher(tmp_path: Path) -> None:
    entries = [_entry(order=i, trial_id=f"t-{i}") for i in range(1, 6)]
    child = _Child(tmp_path / "artifacts", {f"t-{i}": 2 for i in range(1, 6)})
    summary = _loop(tmp_path, entries, child)
    assert child.calls == ["t-1", "t-2", "t-3"] and summary.stopped.startswith("3 attempts in a row")
    assert summary.exit_code == 1


def test_an_interrupted_run_is_repeated_under_a_new_id(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts", {"t-2": -9})
    with pytest.raises(KeyboardInterrupt):
        _loop(tmp_path, _three(), child)
    log = launcher.read_log(tmp_path / "artifacts" / launcher.LOG_NAME)
    assert log[-1]["event"] == "end" and log[-1]["outcome"] == "killed" and log[-1]["trial_id"] == "t-2"
    # the killed attempt had registered its row
    con = sqlite3.connect(tmp_path / "trials.db")
    con.execute("CREATE TABLE trials (trial_id TEXT)")
    con.execute("INSERT INTO trials VALUES ('t-2')")
    con.commit()
    con.close()
    summary = _loop(tmp_path, _three(), child)
    assert child.calls == ["t-1", "t-2", "t-2-r2", "t-3"] and summary.ran == ["t-2", "t-3"]
    assert (tmp_path / "artifacts" / "runs" / "t-2-r2" / "metrics.json").is_file()


def test_no_run_starts_below_the_disk_floor(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts")
    summary = _loop(tmp_path, _three(), child, min_free_bytes=3_000_000_000, free_bytes=lambda path: 2_999_999_999)
    assert child.calls == [] and summary.exit_code == launcher.EXIT_DISK and summary.stopped.startswith("disk")
    assert not (tmp_path / "artifacts" / launcher.LOG_NAME).exists()


def test_a_run_is_terminated_when_the_volume_runs_out_of_space() -> None:
    floor = 1_500_000_000
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    started = time.monotonic()
    code = launcher.watched_wait(sleeper, kill_below_bytes=floor, free=lambda: floor - 1, poll_seconds=0.05)
    assert code == -signal.SIGTERM and time.monotonic() - started < 60, "terminated, not waited for"
    # with space to spare the child ends on its own and its exit code is the CLI's
    refusal = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3); raise SystemExit(3)"])
    assert launcher.watched_wait(refusal, kill_below_bytes=floor, free=lambda: floor, poll_seconds=0.05) == 3
    # and a floor of zero watches nothing
    quick = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    assert launcher.watched_wait(quick, kill_below_bytes=0, free=lambda: 0, poll_seconds=0.05) == 0


def test_a_run_killed_for_space_stops_the_launcher_at_the_floor(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts", {"t-1": -signal.SIGTERM})
    space = iter([5_000_000_000, 1_000_000_000, 1_000_000_000])
    summary = _loop(tmp_path, _three(), child, min_free_bytes=3_000_000_000, free_bytes=lambda path: next(space))
    assert child.calls == ["t-1"] and summary.not_completed == ["t-1"]
    assert summary.stopped.startswith("disk") and summary.exit_code == launcher.EXIT_DISK
    log = launcher.read_log(tmp_path / "artifacts" / launcher.LOG_NAME)
    assert [(r["event"], r.get("outcome")) for r in log] == [("start", None), ("end", "killed")]


def test_a_dry_run_runs_and_writes_nothing(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts")
    said: list[str] = []
    summary = _loop(tmp_path, _three(), child, dry_run=True, say=said.append)
    assert child.calls == [] and not (tmp_path / "artifacts").exists() and summary.ran == ["t-1", "t-2", "t-3"]
    assert len(said) == 3 and "python -m cts.backtest --strategy buy_hold" in said[0]


def test_a_bad_entry_stops_the_loop_before_the_first_run(tmp_path: Path) -> None:
    child = _Child(tmp_path / "artifacts")
    entries = [*_three(), _entry(order=4, trial_id="t-4", end="2023-02-01")]
    with pytest.raises(LauncherError, match="reads the holdout"):
        _loop(tmp_path, entries, child)
    assert child.calls == []


def test_a_conditional_entry_runs_only_when_its_trial_records_a_halt(tmp_path: Path) -> None:
    condition = {"if_trial": "t-1", "records": "a halt"}
    entries = [_entry(order=1, trial_id="t-1"), _entry(order=2, trial_id="t-2", condition=condition)]
    alone = _loop(tmp_path / "a", entries[1:], _Child(tmp_path / "a" / "artifacts"))
    assert alone.waiting == ["t-2"] and alone.exit_code == 1
    calm = _Child(tmp_path / "b" / "artifacts")
    summary = _loop(tmp_path / "b", entries, calm)
    assert calm.calls == ["t-1"] and summary.condition_not_met == ["t-2"] and summary.exit_code == 0
    halted = _Child(tmp_path / "c" / "artifacts", metrics={"halts": 2, "stopped": False, "risk_flatten_decisions": 0})
    assert _loop(tmp_path / "c", entries, halted).ran == ["t-1", "t-2"] and halted.calls == ["t-1", "t-2"]


# --------------------------------------------------------------------------------------
# end to end on a fixture store
# --------------------------------------------------------------------------------------


def test_a_per_coin_entry_runs_the_set_harness_of_the_cli_under_e71(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """January 2024 lies inside the train split and, for E-71, inside the holdout: the window is admitted here by a
    policy with the holdout open, on synthetic bars."""
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("CTS_DATA_DIR", raising=False)
    _write_store(tmp_path, ("BTCUSDT",))
    entry = _entry(
        trial_id="e71-test-buy_hold-BTCUSDT",
        hypothesis_id="H1",
        start="2024-01-01",
        end="2024-01-02T23:59:59.999Z",
        warmup_bars=0,
        risk_config="config/risk/e71_signal_level.yaml",
        execution_config="config/execution/e71_signal_level.yaml",
    )
    calls: list[list[str]] = []

    def in_process(argv: Sequence[str], stdout: Path, stderr: Path) -> int:
        calls.append(list(argv))
        return cli.main([*argv, "--quiet"])

    def run() -> launcher.Summary:
        return launcher.run_entries(
            [entry],
            policy=OPEN,
            data_dir=tmp_path / "data",
            registry=tmp_path / "scratch" / "trials.db",
            artifacts_dir=tmp_path / "scratch" / "artifacts",
            execute=in_process,
            git_sha="0" * 40,
            say=lambda line: None,
        )

    with pytest.raises(LauncherError, match="reads the holdout"):
        launcher.check_entry(entry, POLICY)
    (tmp_path / "scratch").mkdir()
    summary = run()
    assert summary.ran == [entry.trial_id] and summary.exit_code == 0, capsys.readouterr().err
    run_dir = tmp_path / "scratch" / "artifacts" / "runs" / entry.trial_id
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    assert (
        metrics["run_kind"] == "symbol_set" and metrics["symbols"] == ["BTCUSDT"] and metrics["status"] == "completed"
    )
    assert metrics["fills"] >= 1 and metrics["initial_equity_usd"] == "100000"
    trial = json.loads((run_dir / "trial.json").read_text(encoding="utf-8"))
    assert trial["hypothesis_id"] == "H1" and trial["split"] == "train" and trial["reads_validation"] is False
    with TrialRegistry(tmp_path / "scratch" / "trials.db") as registry:
        row = registry.get(entry.trial_id)
        assert row is not None and row.status == "completed" and registry.count_all() == 88
    # the large files were gzipped and the analytics read the run as they read a plain one
    assert (run_dir / "per_bar.csv.gz").is_file() and not (run_dir / "per_bar.csv").exists()
    loaded = RunArtifacts.load(run_dir)
    assert loaded.bars == 48 and len(loaded.per_bar) == 48 and len(loaded.fills) == metrics["fills"]
    assert float(loaded.equity[-1]) == pytest.approx(float(metrics["final_equity_usd"]))
    assert np.all(np.diff(loaded.close_times) == 3_600_000)
    assert launcher.registry_has(tmp_path / "scratch" / "trials.db", entry.trial_id)
    assert run().done_before == [entry.trial_id] and len(calls) == 1
