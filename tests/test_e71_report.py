"""E-71 Phase 5: the report's tables (``cts/research/e71_report.py``) are what the committed evidence gives.

``docs/e71/evidence/tables.md`` is rendered from the evidence files and from nothing else. The first test is the
link between a number of the report and its run: the committed tables are what the committed evidence renders to,
so an evidence file cannot change without the tables, nor a table be edited by hand.
"""

from __future__ import annotations

import json
from pathlib import Path

from cts.research import e71_report as report


def test_the_committed_tables_are_what_the_committed_evidence_gives() -> None:
    assert report.OUT.read_text(encoding="utf-8") == report.render()
    assert report.main(["--check"]) == 0


def test_a_number_is_printed_as_the_evidence_holds_it() -> None:
    assert report.num(0.28545) == "0.29" and report.num(-0.3896, signed=True) == "-0.39"
    assert report.num("0.043", 3) == "0.043" and report.num(12, 0) == "12"
    assert report.num(None) == report.num("") == report.num(float("nan")) == report.MISSING
    assert report.num(True) == report.MISSING, "a flag is not a number"
    assert report.num("2021-03") == "2021-03", "a label passes through"
    assert report.pct(0.359) == "+35.9 %" and report.pct("-0.152") == "-15.2 %" and report.pct(None) == report.MISSING
    assert report.table(("a", "b"), [("1", "2")]) == ["| a | b |", "|---|---|", "| 1 | 2 |"]


def test_a_section_without_its_source_says_so_and_holds_no_table(tmp_path: Path) -> None:
    text = report.render(tmp_path)
    assert text.count("Not available") == len(report.SECTIONS) and "|" not in text
    for title, _ in report.SECTIONS:
        assert f"## {title}" in text
    out = tmp_path / "tables.md"
    assert report.main(["--evidence", str(tmp_path), "--check"]) == 1, "nothing is written yet"
    assert report.main(["--evidence", str(tmp_path)]) == 0 and out.read_text(encoding="utf-8") == text
    assert report.main(["--evidence", str(tmp_path), "--check"]) == 0
    out.write_text(text.replace("Not available", "Available"), encoding="utf-8")
    assert report.main(["--evidence", str(tmp_path), "--check"]) == 1, "an edited table is seen"


def test_a_row_of_a_table_is_its_evidence_row(tmp_path: Path) -> None:
    (tmp_path / "phase4").mkdir()
    lagged = {
        "strategy": "donchian_20_55",
        "variant": "long_short",
        "verdict": "computed",
        "needs_first_bar": False,
        "improves_when_lagged": [4, 1],
        "sharpe_by_lag": {"0": 0.2854, "1": 0.2989, "4": 0.32},
        "difference_to_unlagged": {
            "1": {"interval": {"lower": -0.1225, "upper": 0.1479}, "sharpe_difference": 0.0134},
            "4": {"interval": {"lower": -0.0661, "upper": 0.1364}, "sharpe_difference": 0.0345},
        },
    }
    book = {
        "strategy": "rank_momentum",
        "variant": "default",
        "costs": "1.0",
        "verdict": "not distinguishable",
        "realised_sharpe": 0.41,
        "null_mean": 0.1,
        "null_quantiles": {"0.05": -0.5, "0.5": 0.1, "0.95": 0.7},
        "shifts": 1036,
        "share_at_least": 0.2104,
        "tied": True,
        "unmet_share": {"realised": 0.0012, "null_mean": 0.31},
    }
    controls = {"lagged": [lagged, {"strategy": "tsm_12_1", "variant": "long_flat", "verdict": "incomplete"}]}
    controls["book_shift_null"] = [book]
    (tmp_path / "phase4" / "controls.json").write_text(json.dumps(controls), encoding="utf-8")
    lines = report.lag_table(tmp_path)
    assert "| strategy | needs the first bar | better when late at k = | k = 0 | k = 1 | k = 4 |" in lines
    assert "| donchian_20_55/long_short | no | 1, 4 | +0.29 | +0.30 [-0.12, +0.15] | +0.32 [-0.07, +0.14] |" in lines
    assert "| tsm_12_1/long_flat | incomplete | — | — | — | — |" in lines
    assert report.lag_table(tmp_path, "book_lagged") == [
        "Not available: `phase4/controls.json` holds no `book_lagged` table."
    ]
    assert (
        "| rank_momentum | 1× | +0.41 | +0.10 | -0.50 to +0.70 | 1036 | 0.210 | yes | 0.001 | 0.310 "
        "| not distinguishable |"
    ) in report.book_shift_table(tmp_path)
    (tmp_path / "holdout").mkdir()
    cell = {
        "kind": "coin",
        "overlay": "vol_scaled:0.60",
        "strategy": "bos_choch",
        "variant": "bos_entry_choch_exit",
        "exploration_difference": 0.4711,
        "sharpe_base": -0.2,
        "sharpe_overlay": 0.1,
        "size": {"difference_1x": 0.3, "lower_1x": -0.4, "upper_1x": 1.0, "difference_2x": 0.29},
        "risk": {
            "k": 0.62,
            "base_drawdown": 0.5,
            "overlay_drawdown": 0.2,
            "matched_drawdown": 0.31,
            "base_worst_month": {"value": -0.2},
            "overlay_worst_month": {"value": -0.05},
        },
        "reading": "consistent",
    }
    incomplete = {**{k: cell[k] for k in ("kind", "overlay", "strategy")}, "variant": "leg_following"}
    incomplete.update({"exploration_difference": 0.315, "reading": "incomplete"})
    (tmp_path / "holdout" / "holdout.json").write_text(json.dumps({"cells": [cell, incomplete]}), encoding="utf-8")
    lines = report.holdout_table(tmp_path)
    assert (
        "| coin | vol_scaled:0.60 on bos_choch/bos_entry_choch_exit | +0.47 | -0.20 → +0.10 | +0.30 [-0.40, +1.00] "
        "| +0.29 | 0.62 | 0.50 → 0.20 (0.31) | -0.20 → -0.05 | consistent |"
    ) in lines
    assert lines[-1].endswith("| incomplete |") and lines[-1].count(report.MISSING) >= 8
