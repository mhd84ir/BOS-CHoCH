"""E-71 addendum 6: the measurement of the opt-in S3 rule (``docs/e71/addendum_6_s3_effect.md``).

Two things are pinned. The manifest (``docs/e71/run_manifest_s3_effect.json``) is its builder's output, and every
entry is the Phase-1 signal-level entry of the same strategy and coin but for its risk file, its execution file and
its labels: an off run and an on run differ in the one key of the rule and in nothing else. And the analysis
(``cts/research/e71_s3_effect.py``) is run end to end on a fixture store: the launcher makes the uncapped, the off and
the on run of two coins, and the analysis pairs them by the ids the manifest names, reports each side's facts and the
pooled figures, gives the interval to the subject only, and says which run is missing instead of estimating.

What the rule does to an order is pinned in ``tests/test_e71_same_close_leverage.py``, not here.
"""

from __future__ import annotations

import csv
import dataclasses
import importlib.util
import json
from pathlib import Path

import pytest

from cts.config.loader import load_yaml
from cts.research import e71_launcher as launcher
from cts.research import e71_s3_effect as effect
from tests.test_e71_phase3 import _run
from tests.test_e71_runner import ROOT, _entry
from tests.test_fail_closed_reads import _write_store

KEY = "leverage_counts_same_close_orders"
MANIFEST = ROOT / "docs" / "e71" / "run_manifest_s3_effect.json"
CHANGED = ("trial_id", "order", "step", "envelope", "risk_config", "execution_config", "purpose", "uncapped", "off")
OFF_RISK, ON_RISK = "config/risk/e71_signal_level.yaml", "config/risk/e71_signal_level_same_close.yaml"
SMALL, LARGE = "config/execution/phase1.yaml", "config/execution/e71_signal_level.yaml"
COINS = ("BTCUSDT", "ETHUSDT")
WINDOW = {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z", "warmup_bars": 0, "window": "w", "tier": "large"}
SUBJECT = ("buy_hold", "default")  # the fixture's strategy stands in for the rule's subject


# --------------------------------------------------------------------------------------
# the committed manifest
# --------------------------------------------------------------------------------------


def test_the_manifest_is_its_builders_output_and_a_pair_differs_in_the_key_only() -> None:
    spec = importlib.util.spec_from_file_location(
        "e71_build_s3_effect", ROOT / "docs/e71/build_run_manifest_s3_effect.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert MANIFEST.read_text(encoding="utf-8") == builder.render() and MANIFEST == effect.MANIFEST
    raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert raw["counts"] == {"total": 36, "s3_effect": 36} and raw["protocol"] == "docs/e71/addendum_6_s3_effect.md"
    phase1 = {r["trial_id"]: r for r in json.loads(builder.SOURCE.read_text(encoding="utf-8"))["runs"]}
    used: set[str] = set()
    for path in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if path != MANIFEST:
            used |= {r["trial_id"] for r in json.loads(path.read_text(encoding="utf-8"))["runs"]}
    by_id = {r["trial_id"]: r for r in raw["runs"]}
    assert len(by_id) == 36 and not set(by_id) & used
    closed = launcher.WindowPolicy.load()
    assert closed.holdout_open is False
    for run, entry in zip(raw["runs"], launcher.load_manifest(MANIFEST), strict=True):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed
        uncapped = phase1[run["uncapped"]]
        assert uncapped["envelope"] == "sig" and uncapped["execution_config"] == LARGE
        assert {k: v for k, v in run.items() if k not in CHANGED} == {
            k: v for k, v in uncapped.items() if k not in CHANGED
        }, "the Phase-1 signal-level run in everything but the envelope"
        assert (entry.start, entry.end) == ("2020-09-01", "2023-01-31T23:59:59.999Z") and entry.costs == "1.0"
        assert entry.hypothesis_id == "H1" and entry.strategy == "bos_choch" and entry.harness == "set"
        assert entry.execution_config == SMALL and entry.purpose == "e71-s3-effect" and entry.step == "s3_effect"
        if entry.envelope == effect.ON:
            off = by_id[run["off"]]
            assert entry.risk_config == ON_RISK and off["risk_config"] == OFF_RISK == uncapped["risk_config"]
            assert {
                k: v for k, v in run.items() if k not in ("trial_id", "order", "envelope", "risk_config", "off")
            } == {k: v for k, v in off.items() if k not in ("trial_id", "order", "envelope", "risk_config")}, (
                "an on run is its off twin under the other risk file"
            )
        else:
            assert entry.envelope == effect.OFF and entry.risk_config == OFF_RISK and "off" not in run
    sides = [(r["variant"], r["envelope"]) for r in raw["runs"]]
    assert sides[:18] == [("leg_following", "s3off"), ("leg_following", "s3on")] * 9, "the subject first"
    assert sides[18:] == [("bos_entry_choch_exit", "s3off"), ("bos_entry_choch_exit", "s3on")] * 9
    assert len({r["symbols_file"] for r in raw["runs"]}) == 9
    on_limits, off_limits = load_yaml(ROOT / ON_RISK)["limits"], load_yaml(ROOT / OFF_RISK)["limits"]
    assert isinstance(on_limits, dict) and isinstance(off_limits, dict)
    assert {k: v for k, v in on_limits.items() if k != KEY} == dict(off_limits) and on_limits[KEY] is True
    assert effect.SUBJECT == ("bos_choch", "leg_following")
    assert "post_hoc" not in raw, "the planned manifest"


def test_the_post_hoc_manifest_is_the_subject_on_two_coins_from_2020_02() -> None:
    """Addendum 6, section 6: four runs added after the planned 36 had been read, and marked so in the file. They
    are the Phase-1 full-window entries of the subject, off and on, built by the same builder in the same way; the
    window still ends before the holdout."""
    spec = importlib.util.spec_from_file_location(
        "e71_build_s3_effect", ROOT / "docs/e71/build_run_manifest_s3_effect.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    path = ROOT / "docs" / "e71" / "run_manifest_s3_effect_full_window.json"
    assert path == builder.OUT_FULL_WINDOW and path.read_text(encoding="utf-8") == builder.render_full_window()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["counts"] == {"total": 4, "s3_effect": 4} and "after the planned runs had been read" in raw["post_hoc"]
    phase1 = {r["trial_id"]: r for r in json.loads(builder.SOURCE.read_text(encoding="utf-8"))["runs"]}
    used: set[str] = set()
    for other in sorted((ROOT / "docs" / "e71").glob("run_manifest*.json")):
        if other != path:
            used |= {r["trial_id"] for r in json.loads(other.read_text(encoding="utf-8"))["runs"]}
    by_id = {r["trial_id"]: r for r in raw["runs"]}
    assert len(by_id) == 4 and not set(by_id) & used
    closed = launcher.WindowPolicy.load()
    for run, entry in zip(raw["runs"], launcher.load_manifest(path), strict=True):
        launcher.check_entry(entry, closed)  # admitted with the holdout closed
        uncapped = phase1[run["uncapped"]]
        assert uncapped["step"] == "coin_full_window" and uncapped["envelope"] == "sig"
        assert {k: v for k, v in run.items() if k not in CHANGED} == {
            k: v for k, v in uncapped.items() if k not in CHANGED
        }
        assert (entry.start, entry.end) == ("2020-02-01", "2023-01-31T23:59:59.999Z") and entry.costs == "1.0"
        assert (entry.strategy, entry.variant) == effect.SUBJECT and entry.execution_config == SMALL
        if entry.envelope == effect.ON:
            assert entry.risk_config == ON_RISK and by_id[run["off"]]["risk_config"] == OFF_RISK
        else:
            assert entry.envelope == effect.OFF and entry.risk_config == OFF_RISK and "off" not in run
    assert [Path(r["symbols_file"]).stem for r in raw["runs"]] == ["BTCUSDT", "BTCUSDT", "ETHUSDT", "ETHUSDT"]


# --------------------------------------------------------------------------------------
# the analysis, on a fixture store
# --------------------------------------------------------------------------------------


def _fixture() -> tuple[list[launcher.Entry], dict[str, object]]:
    """Uncapped, off and on runs of ``buy_hold`` on two coins, and the manifest of the off and on runs."""
    entries: list[launcher.Entry] = []
    runs: list[dict[str, object]] = []
    for i, symbol in enumerate(COINS):
        common = {"symbols_file": f"docs/e71/coins/{symbol}.txt", **WINDOW}
        ids = {side: f"e71-fx-buy_hold-{symbol}-w-{side}-1x" for side in ("uncapped", "off", "on")}
        uncapped = _entry(
            order=3 * i + 1,
            trial_id=ids["uncapped"],
            envelope="sig",
            risk_config=OFF_RISK,
            execution_config=LARGE,
            **common,
        )
        off = _entry(
            order=3 * i + 2,
            trial_id=ids["off"],
            envelope=effect.OFF,
            risk_config=OFF_RISK,
            execution_config=SMALL,
            **common,
        )
        on = _entry(
            order=3 * i + 3,
            trial_id=ids["on"],
            envelope=effect.ON,
            risk_config=ON_RISK,
            execution_config=SMALL,
            **common,
        )
        entries += [uncapped, off, on]
        runs.append({**dataclasses.asdict(off), "uncapped": ids["uncapped"]})
        runs.append({**dataclasses.asdict(on), "uncapped": ids["uncapped"], "off": ids["off"]})
    return entries, {"runs": runs}


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("e71-s3-effect")
    _write_store(tmp, COINS)
    scratch = tmp / "scratch"
    scratch.mkdir()
    entries, manifest = _fixture()
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", entries)
    assert len(summary.ran) == 6 and summary.exit_code == 0
    (scratch / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return scratch


def _run_dir(scratch: Path) -> effect.RunDir:
    artifacts = scratch / "artifacts"
    attempts = launcher.attempts_by_entry(launcher.read_log(artifacts / launcher.LOG_NAME))
    return lambda trial_id: launcher.completed_run_dir(trial_id, attempts, artifacts)


def test_the_three_runs_of_a_coin_are_paired_and_the_subject_gets_the_interval(finished: Path) -> None:
    _, manifest = _fixture()
    document = effect.measure(manifest, _run_dir(finished), subject=SUBJECT, reps=200)
    (cell,) = document["cells"]  # type: ignore[misc]
    assert cell["status"] == effect.COMPLETE and cell["subject"] is True and cell["coins"] == list(COINS)
    assert cell["bars"] == 48 and cell["identical_coins"] == 2, "buy_hold never reverses: the rule changes nothing"
    for row, symbol in zip(cell["per_coin"], COINS, strict=True):
        off, on = row["off"], row["on"]
        assert row["symbol"] == symbol and row["identical"] is True and row["on_minus_off_usd"] == 0.0
        assert (off["trial_id"], on["trial_id"]) == (
            f"e71-fx-buy_hold-{symbol}-w-off-1x",
            f"e71-fx-buy_hold-{symbol}-w-on-1x",
        )
        assert off["fills"] == on["fills"] == 1 and off["leverage_reductions"] == on["leverage_reductions"] == 0
        assert off["final_equity_usd"] == pytest.approx(2000.0 + off["net_pnl_usd"])
        # 1,000 USD is held at either scale, so the uncapped run earns the same USD: per unit, the off run's result
        assert row["uncapped"]["net_per_unit"] == pytest.approx(off["net_pnl_usd"] / 1000.0, abs=1e-9)
        assert row["uncapped"]["trial_id"] == f"e71-fx-buy_hold-{symbol}-w-uncapped-1x"
    pooled = cell["pooled"]
    assert set(pooled) == {"off", "on", "uncapped"} and pooled["off"] == pooled["on"]
    assert set(pooled["off"]) == {"sharpe", "net_per_unit", "max_drawdown_per_unit"}
    assert pooled["off"]["net_per_unit"] == pytest.approx(
        sum(row["off"]["net_pnl_usd"] for row in cell["per_coin"]) / 2000.0, abs=1e-9
    ), "the pooled series is the equal-weight mean of the coins' results per unit"
    difference = cell["difference"]
    assert difference["on_minus_off"] == 0.0 and difference["lower"] == difference["upper"] == 0.0
    control = effect.measure(manifest, _run_dir(finished), reps=200)["cells"][0]  # type: ignore[index]
    assert control["subject"] is False and control["difference"] == {"on_minus_off": 0.0}, "no interval for a control"
    # the window is the runs' own and is printed with the strategy; a planned measurement is not marked post hoc
    assert cell["window"] == {"start": "2024-01-01", "end": "2024-01-02T23:59:59.999Z"} and document["post_hoc"] is None
    table = effect.render(document)
    assert "## buy_hold/default, 2024-01-01 to 2024-01-02" in table and "(95 %, the one interval read)" in table
    assert "post hoc" not in table.lower()


def test_a_post_hoc_manifest_is_rendered_as_one(finished: Path) -> None:
    """Runs added after a first reading carry the manifest's note into the evidence, and the interval the same code
    prints for them is marked as not read (addendum 6, section 6)."""
    _, manifest = _fixture()
    document = effect.measure({**manifest, "post_hoc": "added later"}, _run_dir(finished), subject=SUBJECT, reps=200)
    assert document["post_hoc"] == "added later"
    table = effect.render(document)
    assert table.startswith("# E-71: the effect of the opt-in S3 rule (post hoc)\n")
    assert "**Post hoc** (added later). Read as description; the interval below is printed and not read." in table
    assert "(95 %, not read: post hoc)" in table and "the one interval read" not in table


def test_a_missing_run_is_named_and_nothing_is_estimated(finished: Path) -> None:
    _, manifest = _fixture()
    found = _run_dir(finished)
    lost = "e71-fx-buy_hold-ETHUSDT-w-on-1x"
    document = effect.measure(manifest, lambda t: None if t == lost else found(t), subject=SUBJECT, reps=200)
    (cell,) = document["cells"]  # type: ignore[misc]
    assert cell["status"] == effect.INCOMPLETE and cell["missing_runs"] == [lost]
    assert "pooled" not in cell and "per_coin" not in cell
    assert "Incomplete: " + lost in effect.render(document)


def test_a_manifest_that_does_not_pair_its_runs_is_refused(finished: Path) -> None:
    _, manifest = _fixture()
    runs = [dict(r) for r in manifest["runs"]]  # type: ignore[attr-defined]
    runs[1].pop("off")
    with pytest.raises(effect.S3EffectError, match="names no 'off' run"):
        effect.measure({"runs": runs}, _run_dir(finished))
    runs = [dict(r) for r in manifest["runs"]]  # type: ignore[attr-defined]
    runs[3]["off"] = runs[1]["off"]
    with pytest.raises(effect.S3EffectError, match="do not name the off runs of the manifest"):
        effect.measure({"runs": runs}, _run_dir(finished))
    with pytest.raises(effect.S3EffectError, match="no runs"):
        effect.measure({"runs": []}, _run_dir(finished))
    runs = [dict(r) for r in manifest["runs"]]  # type: ignore[attr-defined]
    runs[1]["start"] = "2024-01-01T01:00:00Z"
    with pytest.raises(effect.S3EffectError, match="not on one window"):
        effect.measure({"runs": runs}, _run_dir(finished))


def test_the_command_writes_the_three_files(finished: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    argv = ["--manifest", str(finished / "manifest.json"), "--artifacts-dir", str(finished / "artifacts")]
    assert effect.main([*argv, "--out", str(out), "--reps", "200"]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["s3_effect.csv", "s3_effect.json", "s3_effect.md"]
    document = json.loads((out / "s3_effect.json").read_text(encoding="utf-8"))
    assert [c["status"] for c in document["cells"]] == [effect.COMPLETE]
    with (out / "s3_effect.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["symbol"] for r in rows] == list(COINS) and tuple(rows[0]) == effect.CSV_COLUMNS
    assert rows[0]["identical"] == "True" and rows[0]["off_fills"] == rows[0]["on_fills"] == "1"
    table = (out / "s3_effect.md").read_text(encoding="utf-8")
    assert "## buy_hold/default" in table and "| BTCUSDT |" in table and "(the control; no interval)" in table
    assert "Pooled over 2 coins, per unit of notional (2 of them identical off and on):" in table
    assert (
        effect.main(["--manifest", str(tmp_path / "none.json"), "--artifacts-dir", str(finished), "--out", str(out)])
        == 2
    )


# --------------------------------------------------------------------------------------
# the committed evidence and its record
# --------------------------------------------------------------------------------------

EVIDENCE = ROOT / "docs" / "e71" / "evidence" / "s3_effect"


def test_the_committed_evidence_is_what_the_report_says_it_is() -> None:
    """The tables are the renderer's output on the committed JSON, in both folders; the planned measurement is
    complete, its control identical on every coin and its one interval across zero; the post-hoc folder is marked;
    and the report and the register state the result, with the post-hoc part named as such."""
    planned = json.loads((EVIDENCE / "s3_effect.json").read_text(encoding="utf-8"))
    post_hoc = json.loads((EVIDENCE / "full_window" / "s3_effect.json").read_text(encoding="utf-8"))
    for folder, document in ((EVIDENCE, planned), (EVIDENCE / "full_window", post_hoc)):
        assert (folder / "s3_effect.md").read_text(encoding="utf-8") == effect.render(document), folder.name
        assert all(cell["status"] == effect.COMPLETE for cell in document["cells"]), folder.name
    subject, control = planned["cells"]
    assert planned["post_hoc"] is None and (subject["variant"], control["variant"]) == (
        "leg_following",
        "bos_entry_choch_exit",
    )
    assert len(subject["coins"]) == len(control["coins"]) == 9
    assert control["identical_coins"] == 9 and control["difference"] == {"on_minus_off": 0.0}, "as fixed beforehand"
    assert subject["identical_coins"] == 0 and subject["difference"]["lower"] < 0.0 < subject["difference"]["upper"]
    assert subject["window"] == control["window"] == {"start": "2020-09-01", "end": "2023-01-31T23:59:59.999Z"}
    (late,) = post_hoc["cells"]
    assert "after the planned runs had been read" in post_hoc["post_hoc"] and late["coins"] == ["BTCUSDT", "ETHUSDT"]
    assert late["window"] == {"start": "2020-02-01", "end": "2023-01-31T23:59:59.999Z"}
    for cell in (subject, control, late):
        for row in cell["per_coin"]:  # with the rule no order is refused outright for the cap, and none is liquidated
            assert (
                row["on"]["leverage_rejections"] == 0 and row["on"]["liquidations"] == row["off"]["liquidations"] == 0
            )

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    report = flat("E71_REPORT.md").split("## 13. Addendum, 2026-11-16: the effect of the S3 rule, measured")[1]
    assert '("بله، اندازه بگیر", "yes, measure it")' in report and "post hoc" in report
    assert "+0.04 [−0.19, +0.30]" in report and "identical off and on, on all nine coins" in report
    register = flat("e71", "defects", "README.md").split(
        "**Note added on 2026-11-16: the effect of the rule, measured.**"
    )[1]
    assert "+0.04 [−0.19, +0.30]" in register and "Post hoc, 4 runs" in register
