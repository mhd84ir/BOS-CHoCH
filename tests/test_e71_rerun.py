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
    assert raw["counts"] == {"total": 94, "rerun": 90, "rerun_book": 4}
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
