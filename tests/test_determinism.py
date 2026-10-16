"""Two runs with the same inputs are byte-identical (plan G.2, E-17; matrix row "Reproducibility")."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from cts.backtest.result import RESULT_FILES
from tests.harness_helpers import run_synthetic
from tests.synthetic import random_walk_bars


def test_determinism(tmp_path: Path) -> None:
    bars = random_walk_bars(400, seed=17, vol=0.006, volume=Decimal("5000"))
    bt_a, res_a = run_synthetic(tmp_path / "a", bars, trial_id="run-a")
    bt_b, res_b = run_synthetic(tmp_path / "b", bars, trial_id="run-b")
    assert res_a.status == res_b.status == "completed" and res_a.fills
    for name in RESULT_FILES:
        a = (bt_a.out_dir / name).read_bytes()
        b = (bt_b.out_dir / name).read_bytes()
        assert a == b, f"{name} differs between two identical runs"
        if name not in ("rejected_excess.jsonl", "liquidations.jsonl"):
            assert a, f"{name} is empty"
    audit_a = [json.loads(ln) for ln in (bt_a.out_dir / "audit.jsonl").read_text().splitlines()]
    audit_b = [json.loads(ln) for ln in (bt_b.out_dir / "audit.jsonl").read_text().splitlines()]
    for ra, rb in zip(audit_a, audit_b, strict=True):
        ra.pop("session_id")
        rb.pop("session_id")
        assert ra == rb
    trial_a = json.loads((bt_a.out_dir / "trial.json").read_text())
    trial_b = json.loads((bt_b.out_dir / "trial.json").read_text())
    for key in ("trial_id", "created_utc", "updated_utc", "artifacts_dir", "seq", "registry", "notes", "notes_json"):
        trial_a.pop(key)
        trial_b.pop(key)
    assert trial_a == trial_b
