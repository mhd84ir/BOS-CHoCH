"""E-71 Phase 4: the clean rerun (``docs/e71/run_manifest_rerun.json``, ``cts/research/e71_rerun.py``).

The manifest is pinned to its builder and every entry to its original: the same run in every field the launcher
passes on, under another trial id. The comparison is pinned on three runs of the synthetic store made through the
launcher: a run, the same run again (identical) and the run at twice the costs (not identical).
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from cts.research import e71_launcher as launcher
from cts.research import e71_report as report
from cts.research import e71_rerun as rerun
from tests.test_e71_phase3 import SIG, WINDOW, _run
from tests.test_e71_runner import ROOT, _argv, _entry
from tests.test_fail_closed_reads import _write_store

POLICY = launcher.WindowPolicy.load()
ORIGINAL, AGAIN, OTHER = "e71-p1-coin-buy_hold-BTCUSDT-w-sig-1x", "e71-rr-p1-again", "e71-rr-p1-other"
NOT_COPIED = ("trial_id", "order", "step", "original")


def test_the_committed_rerun_manifest_is_what_its_builder_builds_and_every_entry_is_its_original() -> None:
    spec = importlib.util.spec_from_file_location("e71_build_rerun", ROOT / "docs/e71/build_run_manifest_rerun.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert rerun.RERUN_MANIFEST.read_text(encoding="utf-8") == builder.render()
    raw = json.loads(rerun.RERUN_MANIFEST.read_text(encoding="utf-8"))
    assert raw["counts"] == {"total": 97, "rerun": 90, "rerun_book": 4, "rerun_reference": 3}
    originals: dict[str, dict[str, object]] = {}
    for path in builder.MANIFESTS.values():
        originals.update({r["trial_id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["runs"]})
    for run in raw["runs"]:
        original = originals[run["original"]]
        assert run["trial_id"] == "e71-rr-" + run["original"][len("e71-") :] and run["trial_id"] not in originals
        assert {k: v for k, v in run.items() if k not in NOT_COPIED} == {
            k: v for k, v in original.items() if k not in NOT_COPIED
        }
    entries = launcher.load_manifest(rerun.RERUN_MANIFEST)
    by_id = {e.trial_id: e for e in entries}
    for run in raw["runs"]:
        entry = by_id[run["trial_id"]]
        launcher.check_entry(entry, POLICY)
        # the command line of a rerun is its original's but for the trial id
        earlier = launcher.Entry.from_mapping(originals[run["original"]])
        assert _argv(entry, "x") == _argv(earlier, "x")
    books = [e for e in entries if e.step == "rerun_book"]
    assert entries[-4:] == books and {e.strategy for e in books} == {
        "market_ew",
        "rank_carry_buffered",
        "rank_momentum",
    }
    assert sum(1 for e in entries if e.overlay_name == "vol_scaled") == 18
    assert sum(1 for e in entries if e.overlay_name == "lagged") == 9
    assert sum(1 for e in entries if e.envelope == "asis" and e.step == "rerun") == 9
    # the identity references of section 9.3 come first; two of them repeat a committed row, which is found
    references = [e for e in entries if e.step == "rerun_reference"]
    assert entries[:3] == references and {e.harness for e in references} == {"single", "set"}
    repeated = [e.reproduces for e in references if e.reproduces is not None]
    assert repeated == ["e46-calibration-rank_carry-burnin-2020H2-h3limits", "e51-rank_momentum-burnin"]
    for trial_id in repeated:
        assert rerun.recorded_row(trial_id)["status"] == "completed"
    with pytest.raises(KeyError, match="not a row of"):
        rerun.recorded_row("e71-no-such-row")


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("e71-rerun")
    _write_store(tmp, ("BTCUSDT",))
    scratch = tmp / "scratch"
    scratch.mkdir()
    common = {"symbols_file": "docs/e71/coins/BTCUSDT.txt", "tier": "large", **WINDOW, **SIG}
    entries = [
        _entry(order=1, trial_id=ORIGINAL, costs="1.0", **common),
        _entry(order=2, trial_id=AGAIN, costs="1.0", **common),
        _entry(order=3, trial_id=OTHER, costs="2.0", **common),
    ]
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", entries)
    assert len(summary.ran) == 3 and summary.exit_code == 0
    return scratch / "artifacts"


def _dir(artifacts: Path, trial_id: str) -> Path:
    attempts = launcher.attempts_by_entry(launcher.read_log(artifacts / launcher.LOG_NAME))
    found = launcher.completed_run_dir(trial_id, attempts, artifacts)
    assert found is not None
    return found


def test_a_run_made_again_is_identical_and_one_at_other_costs_is_not(artifacts: Path, tmp_path: Path) -> None:
    original, again, other = (_dir(artifacts, t) for t in (ORIGINAL, AGAIN, OTHER))
    assert rerun.compare_runs(original, again) == []
    problems = rerun.compare_runs(original, other)
    assert "equity.csv: differs" in problems and "metrics.json: differs" in problems
    assert "trial.json: differs beyond the fields that name the run" in problems
    # a file the launcher gzipped is read through its content: unpacked on one side, it is still the same file
    unpacked = tmp_path / "unpacked"
    shutil.copytree(again, unpacked)
    packed = unpacked / "equity.csv.gz"
    assert packed.is_file() and not (unpacked / "equity.csv").exists(), "the launcher gzipped the equity series"
    (unpacked / "equity.csv").write_bytes(gzip.decompress(packed.read_bytes()))
    packed.unlink()
    assert (original / "equity.csv.gz").is_file() and rerun.compare_runs(original, unpacked) == []
    (unpacked / "funding.jsonl").unlink(missing_ok=True)
    (unpacked / "funding.jsonl.gz").unlink(missing_ok=True)
    assert rerun.compare_runs(original, unpacked) == ["funding.jsonl: present on one side only"]


def test_the_checkout_a_run_was_made_from_is_not_a_difference(artifacts: Path, tmp_path: Path) -> None:
    original, again = _dir(artifacts, ORIGINAL), _dir(artifacts, AGAIN)
    moved = {"a": tmp_path / "a", "b": tmp_path / "b"}
    for name, source in (("a", original), ("b", again)):
        shutil.copytree(source, moved[name])
        config = json.loads((moved[name] / "config.json").read_text(encoding="utf-8"))
        config["universe_source"] = f"/checkouts/{name}/config/universe_screen.json"
        (moved[name] / "config.json").write_text(json.dumps(config), encoding="utf-8")
    assert rerun.compare_runs(moved["a"], moved["b"]) == ["config.json: differs"]
    assert rerun.compare_runs(moved["a"], moved["b"], ["/checkouts/a", "/checkouts/b"]) == []


def test_a_rerun_that_repeats_a_committed_row_is_held_against_that_row(artifacts: Path) -> None:
    original, again, other = (_dir(artifacts, t) for t in (ORIGINAL, AGAIN, OTHER))
    trial = json.loads((original / "trial.json").read_text(encoding="utf-8"))
    metrics = json.loads((original / "metrics.json").read_text(encoding="utf-8"))
    row = {**{key: trial[key] for key in rerun.RECORDED_HASHES}, "metrics": metrics}
    assert rerun.compare_with_recorded(again, row) == []
    assert "metrics.net_pnl_usd: differs" in rerun.compare_with_recorded(other, row)
    # a metric the row holds and the run does not is a difference; a metric only the run has is not
    more = {**row, "metrics": {**metrics, "gone": 1}}
    assert rerun.compare_with_recorded(again, more) == ["metrics.gone: not in the run"]
    fewer = {**row, "metrics": {k: v for k, v in metrics.items() if k != "net_pnl_usd"}}
    assert rerun.compare_with_recorded(again, fewer) == []
    other_data = {**row, "data_manifest_hash": "0" * 64}
    assert rerun.compare_with_recorded(again, other_data) == ["data_manifest_hash: differs"]

    attempts = launcher.attempts_by_entry(launcher.read_log(artifacts / launcher.LOG_NAME))

    def run_dir(trial_id: str) -> Path | None:
        return launcher.completed_run_dir(trial_id, attempts, artifacts)

    reference = {"original": ORIGINAL, "step": "rerun_reference", "reproduces": "the-row"}
    manifest = {
        "runs": [
            {"trial_id": AGAIN, **reference},
            {"trial_id": OTHER, **reference},
            {"trial_id": "e71-rr-never-ran", **reference},
            {"trial_id": AGAIN, "original": ORIGINAL, "step": "rerun"},
        ]
    }
    asked: list[str] = []

    def recorded(trial_id: str) -> dict[str, object]:
        asked.append(trial_id)
        return row

    document = rerun.compare_manifest(manifest, run_dir, recorded=recorded)
    assert [p.get("recorded") for p in document["pairs"]] == ["identical", "differs", "missing", None]
    assert document["recorded_counts"] == {"identical": 1, "differs": 1, "missing": 1}
    assert asked == ["the-row", "the-row"] and document["pairs"][0]["recorded_problems"] == []
    assert document["counts"] == {"identical": 2, "differs": 1, "missing": 1}


def test_the_report_table_names_the_committed_row_and_what_differs(tmp_path: Path) -> None:
    pair = {"original": "a", "rerun": "b", "step": "rerun_reference", "verdict": "identical", "problems": []}
    pair.update({"original_git_sha": "1" * 40, "rerun_git_sha": "2" * 40, "reproduces": "row"})
    held = {**pair, "recorded": "differs", "recorded_problems": ["metrics.fills: differs"]}
    (tmp_path / "rerun").mkdir()
    (tmp_path / "rerun" / "rerun.json").write_text(json.dumps({"pairs": [held]}), encoding="utf-8")
    lines = report.rerun_table(tmp_path)
    assert "| rerun_reference | identical | 1111111 | 2222222 | 1 |" in lines
    assert "| `b` | `row` | differs; metrics.fills: differs |" in lines
    plain = {k: v for k, v in pair.items() if k != "reproduces"}
    (tmp_path / "rerun" / "rerun.json").write_text(json.dumps({"pairs": [plain]}), encoding="utf-8")
    assert not any("committed row" in line for line in report.rerun_table(tmp_path))


def test_every_pair_of_the_manifest_gets_a_verdict(artifacts: Path, tmp_path: Path) -> None:
    def manifest(*pairs: tuple[str, str]) -> Path:
        path = tmp_path / "manifest.json"
        runs = [{"trial_id": new, "original": old, "step": "rerun"} for new, old in pairs]
        path.write_text(json.dumps({"runs": runs}), encoding="utf-8")
        return path

    out = tmp_path / "out" / "rerun.json"
    argv = ["--artifacts-dir", str(artifacts), "--out", str(out), "--manifest"]
    assert rerun.main([*argv, str(manifest((AGAIN, ORIGINAL)))]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["counts"] == {"identical": 1}
    (pair,) = document["pairs"]
    assert pair["original"] == ORIGINAL and pair["rerun"] == AGAIN and pair["problems"] == []
    assert pair["original_git_sha"] == pair["rerun_git_sha"] and len(pair["rerun_git_sha"]) >= 40
    mixed = manifest((AGAIN, ORIGINAL), (OTHER, ORIGINAL), ("e71-rr-never-ran", ORIGINAL))
    assert rerun.main([*argv, str(mixed)]) == 1
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["counts"] == {"identical": 1, "differs": 1, "missing": 1}
    assert document["pairs"][2]["not_complete"] == ["e71-rr-never-ran"]
    assert rerun.main([*argv, str(tmp_path / "none.json")]) == 2
