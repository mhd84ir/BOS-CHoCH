"""E-71 Phase 2: the measured effect of the open defects (``cts/research/e71_defect_effects.py``).

The counts are pinned on built evidence rows; the two readings that need runs (a flatten that did not fill, a probe
run against its twin) on three runs of the synthetic store made through the launcher: a buy-and-hold run, the same
run again (a probe that changes nothing) and the run at twice the costs (a probe that changes something).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cts.analytics.artifacts import RunArtifacts
from cts.research import e71_defect_effects as effects
from tests.test_e71_phase3 import SIG, WINDOW, _run
from tests.test_e71_runner import ROOT, _entry
from tests.test_fail_closed_reads import _write_store

TWIN, SAME, OTHER = "e71-p1-coin-buy_hold-BTCUSDT-w-sig-1x", "e71-p2-same-BTCUSDT", "e71-p2-other-BTCUSDT"


def _evaluation(envelope: str, variant: str, *, records: int, entries: int, exits: int, reduced: int) -> dict:
    return {
        "trial_id": f"t-{envelope}-{variant}-{records}",
        "entry": {"step": "coin", "envelope": envelope, "strategy": "bos_choch", "variant": variant, "symbol": "X"},
        "excess": {
            "records": records,
            "entries_cut": entries,
            "exits_filled_in_full": exits,
            "notional_logged_as_rejected_on_exits_usd": 10.5 * exits,
        },
        "counts": {"approved_reductions": {"leverage_limit": reduced} if reduced else {}, "fills": 100},
        "risk": {"halt_times_ms": [], "stop_times_ms": [], "daily_loss_times_ms": []},
    }


def test_the_counts_of_the_baselines_are_sums_over_their_rows() -> None:
    rows = [
        _evaluation("sig", "leg_following", records=5, entries=3, exits=2, reduced=0),
        _evaluation("sig", "leg_following", records=0, entries=0, exits=0, reduced=0),
        _evaluation("asis", "leg_following", records=4, entries=1, exits=3, reduced=6),
        _evaluation("asis", "leg_following", records=0, entries=0, exits=0, reduced=0),
        _evaluation("asis", "bos_entry_choch_exit", records=1, entries=1, exits=0, reduced=2),
        {**_evaluation("asis", "x", records=9, entries=9, exits=9, reduced=9), "entry": {"step": "portfolio"}},
    ]
    document = effects.baselines(rows, lambda trial_id: None)
    assert document["runs"] == 5, "a book is not a per-coin run"
    assert document["s1_excess_records"] == [
        {
            "envelope": "asis",
            "runs": 3,
            "runs_with_records": 2,
            "records": 5,
            "entries_cut": 2,
            "exits_filled_in_full": 3,
            "usd_logged_as_rejected_on_exits": 31.5,
        },
        {
            "envelope": "sig",
            "runs": 2,
            "runs_with_records": 1,
            "records": 5,
            "entries_cut": 3,
            "exits_filled_in_full": 2,
            "usd_logged_as_rejected_on_exits": 21.0,
        },
    ]
    assert document["s3_leverage_reductions"] == [
        {
            "envelope": "asis",
            "strategy": "bos_choch/bos_entry_choch_exit",
            "runs": 1,
            "runs_with_reductions": 1,
            "reductions": 2,
            "fills": 100,
        },
        {
            "envelope": "asis",
            "strategy": "bos_choch/leg_following",
            "runs": 2,
            "runs_with_reductions": 1,
            "reductions": 6,
            "fills": 200,
        },
        {
            "envelope": "sig",
            "strategy": "bos_choch/leg_following",
            "runs": 2,
            "runs_with_reductions": 0,
            "reductions": 0,
            "fills": 200,
        },
    ]
    assert document["s4_flattens"] == {
        "runs_with_a_flatten_request": 0,
        "flatten_requests": 0,
        "runs_with_a_flatten_not_filled": 0,
        "not_filled": [],
    }


def test_a_flatten_is_not_filled_when_the_position_is_still_open_at_the_next_close() -> None:
    closes = [10, 20, 30, 40, 50]
    quantity = [0.0, 2.0, 2.0, 0.0, 0.0]
    assert effects.unfilled_flattens(closes, quantity, [20]) == [20], "asked at 20, still held at 30"
    assert effects.unfilled_flattens(closes, quantity, [30]) == [], "asked at 30, flat at 40"
    assert effects.unfilled_flattens(closes, quantity, [10, 40]) == [], "nothing was held when it was asked"
    assert effects.unfilled_flattens(closes, [0.0, 2.0, 2.0, 2.0, 2.0], [50]) == [], "no close after the last one"
    assert effects.unfilled_flattens(closes, quantity, [25]) == [], "not a close of the run"
    assert effects.unfilled_flattens(closes, [0.0, 2.0, -2.0, 0.0, 0.0], [20]) == [20], "reversed is not flat"


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("e71-defect-effects")
    _write_store(tmp, ("BTCUSDT",))
    scratch = tmp / "scratch"
    scratch.mkdir()
    common = {"symbols_file": "docs/e71/coins/BTCUSDT.txt", "tier": "large", **WINDOW, **SIG}
    entries = [
        _entry(order=1, trial_id=TWIN, costs="1.0", **common),
        _entry(order=2, trial_id=SAME, costs="1.0", **common),
        _entry(order=3, trial_id=OTHER, costs="2.0", **common),
    ]
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        patch.delenv("CTS_DATA_DIR", raising=False)
        summary = _run(scratch, tmp / "data", entries)
    assert len(summary.ran) == 3 and summary.exit_code == 0
    return scratch / "artifacts"


def _manifest(*pairs: tuple[str, str]) -> dict[str, object]:
    return {
        "probe": "test",
        "runs": [
            {
                "trial_id": probe,
                "twin": twin,
                "strategy": "buy_hold",
                "variant": "default",
                "symbols_file": "docs/e71/coins/BTCUSDT.txt",
            }
            for probe, twin in pairs
        ],
    }


def test_a_probe_run_is_compared_with_its_twin(artifacts: Path, tmp_path: Path) -> None:
    run_dir = effects._run_dir(artifacts)
    document = effects.compare_probe(_manifest((SAME, TWIN), (OTHER, TWIN), ("e71-p2-never-ran", TWIN)), run_dir)
    assert document["probe"] == "test" and document["changed"] == 1
    assert document["missing_runs"] == ["e71-p2-never-ran"]
    same, other = document["pairs"]  # type: ignore[misc]
    assert same["identical"] is True and same["first_difference_utc"] is None
    assert same["net_return"][0] == same["net_return"][1] and same["fills"] == [1, 1]
    assert (same["symbol"], same["strategy"], same["twin"], same["probe"]) == ("BTCUSDT", "buy_hold", TWIN, SAME)
    # twice the costs: the first fill already costs more, so the two series part at the first close after it
    assert other["identical"] is False and other["first_difference_utc"].startswith("2024-01-01T")
    assert other["net_return"][1] < other["net_return"][0] and other["first_halt_utc"] == [None, None]
    out = tmp_path / "probe.json"
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_manifest((OTHER, TWIN))), encoding="utf-8")
    argv = ["probe", "--probe-manifest", str(manifest_path), "--artifacts-dir", str(artifacts), "--out", str(out)]
    assert effects.main(argv) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["changed"] == 1 and written["pairs"][0]["probe"] == OTHER


def test_the_baselines_read_a_flatten_from_the_run_itself(artifacts: Path, tmp_path: Path) -> None:
    run_dir = effects._run_dir(artifacts)
    path = run_dir(TWIN)
    assert path is not None
    run = RunArtifacts.load(path, lazy=True)
    closes = run.close_times.tolist()
    run.release()
    # buy-and-hold is flat at its first close and holds from the second on: a flatten "asked" at the fifth close
    # was not filled, one asked at the first had nothing to fill
    evaluation = _evaluation("sig", "default", records=0, entries=0, exits=0, reduced=0)
    evaluation["trial_id"] = TWIN
    evaluation["entry"] = {**evaluation["entry"], "strategy": "buy_hold", "symbol": "BTCUSDT"}
    evaluation["risk"] = {"halt_times_ms": [closes[4]], "stop_times_ms": [], "daily_loss_times_ms": [closes[0]]}
    flattens = effects.baselines([evaluation], run_dir)["s4_flattens"]
    assert isinstance(flattens, dict)
    assert flattens["runs_with_a_flatten_request"] == 1 and flattens["flatten_requests"] == 2
    assert flattens["runs_with_a_flatten_not_filled"] == 1
    (found,) = flattens["not_filled"]
    assert found["trial_id"] == TWIN and found["requests"] == 2 and len(found["not_filled_utc"]) == 1
    with pytest.raises(effects.EffectError, match="not in the artifacts directory"):
        effects.baselines([{**evaluation, "trial_id": "e71-never-ran"}], run_dir)
    evaluation_file = tmp_path / "evaluation.jsonl"
    evaluation_file.write_text(json.dumps(evaluation) + "\n", encoding="utf-8")
    out = tmp_path / "phase2" / "baselines.json"
    argv = ["baselines", "--evaluation", str(evaluation_file), "--artifacts-dir", str(artifacts), "--out", str(out)]
    assert effects.main(argv) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["s4_flattens"]["runs_with_a_flatten_not_filled"] == 1
    assert (
        effects.main(["baselines", "--evaluation", str(tmp_path / "none.jsonl"), "--artifacts-dir", str(artifacts)])
        == 2
    )


def test_the_probe_commits_are_named_with_their_tags_and_their_patches_are_committed() -> None:
    """The two probes were made by commits that are on no branch. Since 2026-11-18 two local tags keep them, on the
    owner's word («بساز», "make them"). A local tag cannot be pinned by a test (a clone does not have it), so this
    pins what is committed: each probe's patch and evidence, and that the defect register and section 21 of the
    report name each commit with its tag and say that the tags are not pushed."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    section = flat("E71_REPORT.md").split("## 21. Addendum, 2026-11-18: two local tags for the probe commits")[1]
    note = flat("e71", "defects", "README.md").split("**Added on 2026-11-18: the probe commits are tagged.**")[1]
    for name, sha in (("s2", "f6b70a7"), ("s3", "3381399")):
        patch = f"docs/e71/defects/{name}_probe.patch"
        evidence = f"docs/e71/evidence/phase2/probe_{name}.json"
        assert (ROOT / patch).is_file() and (ROOT / evidence).is_file()
        assert f"| `e71-probe-{name}` | `{sha}` |" in section and f"| `{patch}` | `{evidence}` |" in section
        assert f"`{sha}` ({name.upper()})" in note and f"`e71-probe-{name}`" in note
    assert '«بساز» ("make them")' in section and '«بساز», "make them"' in note
    assert "They are not pushed" in section and "are not pushed" in note
    assert "Section 21, the same day: two local tags keep the two probe commits." in flat("E71_REPORT.md")
