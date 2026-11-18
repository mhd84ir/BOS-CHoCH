"""E-71, defect S1 kept as it is (the owner's decision of 2026-11-18: "نگه دار", "keep it").

``docs/e71/defects/README.md`` (S1): a reduce-only exit above the participation cap fills in full, and the simulator
still logs it as if the part above the cap had been rejected. No money is involved; the record is what is wrong:
``rejected_excess``, ``capacity_limited``, ``rejected_excess.jsonl`` and the order's status. The owner keeps the
behaviour and has it stated where a reader looks. This file pins:

* **the behaviour that is kept**, on the scenario of the ``xfail(strict)`` proof, and that the records of a run can
  be told apart afterwards with ``cts.analytics.evaluation.excess_breakdown``, which is what the documents point to;
* **the counts the decision was taken on** (``cts/research/e71_defect_effects.py``, ``capacity``): the split of the
  excess records of every kind of Phase-1 run, and what the committed trial rows hold of the two counters;
* the record itself.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from cts.analytics import evaluation as ev
from cts.backtest.result import excess_to_dict
from cts.core.types import Bar
from cts.research import e71_defect_effects as effects
from tests.risk_helpers import SYMBOL
from tests.synthetic import make_bar
from tests.venue_helpers import Venue, make_venue

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def venue(tmp_path: Path) -> Venue:
    return make_venue(tmp_path)


def _bar(i: int, *, quote_volume: Decimal = Decimal("500000000")) -> Bar:
    """A bar around 50,000 with a 1 % range either way (no slippage clamp) and the given quote volume."""
    price = 50_000.0
    return make_bar(i, price, price * 1.01, price * 0.99, price, volume=quote_volume / Decimal(str(price)))


# --------------------------------------------------------------------------------------
# the behaviour that is kept, and how its records are told apart
# --------------------------------------------------------------------------------------


def test_an_exit_above_the_cap_fills_in_full_and_is_logged_as_cut(venue: Venue) -> None:
    """The scenario of ``test_s1_an_exit_that_filled_in_full_is_not_logged_as_capacity_limited``, pinned as it is: a
    position of 500 USD is closed whole at an open whose cap is 400 USD, and the record says about 100 USD of it were
    rejected. An entry of 500 USD at the same kind of bar is cut to the cap. The two records look alike in
    ``rejected_excess.jsonl``; the fills tell them apart, and ``excess_breakdown`` reads them so."""
    thin = Decimal("400000")  # 0.1 % of it is 400 USD
    venue.on_bar(_bar(0))
    venue.order(_bar(0), "buy", "500")
    venue.sim.on_bar_open(_bar(1))
    venue.sim.on_bar_close(_bar(1), None)
    venue.on_bar(_bar(1))
    held = venue.book.position(SYMBOL).quantity
    venue.on_bar(_bar(2))
    venue.order(_bar(2), "sell", "1000", reduce_only=True)
    exit_fill = venue.sim.on_bar_open(_bar(3, quote_volume=thin))[0]
    assert exit_fill.quantity == held and venue.book.position(SYMBOL).is_flat, "the exit closed the whole position"
    assert exit_fill.quantity * exit_fill.price > Decimal("400"), "above the cap of that bar"
    stats = venue.sim.stats
    assert (stats.rejected_excess, stats.capacity_limited) == (1, True), "kept: logged as if it had been cut"
    venue.sim.on_bar_close(_bar(3, quote_volume=thin), None)
    venue.on_bar(_bar(3, quote_volume=thin))
    venue.order(_bar(3, quote_volume=thin), "buy", "500")
    entry_fill = venue.sim.on_bar_open(_bar(4, quote_volume=thin))[0]
    assert entry_fill.quantity * entry_fill.price <= Decimal("400"), "an entry is cut to the cap"
    assert stats.rejected_excess == 2
    fills = [
        SimpleNamespace(client_order_id=f.fill.client_order_id, reduce_only=f.reduce_only) for f in stats.fills_log
    ]
    split = ev.excess_breakdown(fills, [excess_to_dict(e) for e in stats.excess_log])  # type: ignore[arg-type]
    assert (split["records"], split["exits_filled_in_full"], split["entries_cut"]) == (2, 1, 1)
    logged = split["notional_logged_as_rejected_on_exits_usd"]
    assert isinstance(logged, float) and 99.0 < logged < 100.0, "of the exit's 500 USD, all of which traded"


# --------------------------------------------------------------------------------------
# the counts (cts/research/e71_defect_effects.py, ``capacity``)
# --------------------------------------------------------------------------------------


def _evaluation(
    trial_id: str, step: str, envelope: str, *, entries: int, exits: int, usd: float, traded: float
) -> dict:
    return {
        "trial_id": trial_id,
        "entry": {"step": step, "envelope": envelope},
        "excess": {
            "records": entries + exits,
            "entries_cut": entries,
            "exits_filled_in_full": exits,
            "notional_logged_as_rejected_on_exits_usd": usd,
        },
        "traded_notional_usd": traded,
    }


def test_the_split_is_summed_per_step_and_envelope() -> None:
    rows = [
        _evaluation("book-a", "portfolio", "asis", entries=6, exits=2, usd=30.0, traded=1000.0),
        _evaluation("book-b", "portfolio", "asis", entries=0, exits=1, usd=50.0, traded=1000.0),
        _evaluation("book-c", "portfolio", "asis", entries=3, exits=0, usd=0.0, traded=2000.0),
        _evaluation("book-d", "portfolio", "asis", entries=0, exits=0, usd=0.0, traded=0.0),
        _evaluation("coin-a", "coin", "sig", entries=0, exits=0, usd=0.0, traded=500.0),
    ]
    books, coins = effects.excess_by_step(rows)[::-1]
    assert books == {
        "step": "portfolio",
        "envelope": "asis",
        "runs": 4,
        "runs_with_records": 3,
        "runs_with_exits": 2,
        "records": 12,
        "entries_cut": 9,
        "exits_filled_in_full": 3,
        "usd_logged_as_rejected_on_exits": 80.0,
        "traded_notional_usd": 4000.0,
        "largest_share": {"trial_id": "book-b", "share": 0.05},
        "share_of_traded_notional": 0.02,
    }
    assert (coins["step"], coins["runs"], coins["records"]) == ("coin", 1, 0)
    assert coins["largest_share"] is None and coins["share_of_traded_notional"] == 0.0


def _rows_file(tmp_path: Path) -> Path:
    limited = {"capacity_limited": True, "rejected_excess": 7}
    rows = [
        {"trial_id": "as-metrics", "status": "completed", "reads_validation": False, "metrics": limited},
        {"trial_id": "as-text", "status": "completed", "reads_validation": True, "metrics_json": json.dumps(limited)},
        {
            "trial_id": "not-limited",
            "status": "completed",
            "reads_validation": True,
            "metrics": {"capacity_limited": False, "rejected_excess": 0},
        },
        {"trial_id": "short-metrics", "status": "completed", "metrics": {"net_return": 0.1}},
        {"trial_id": "no-result", "status": "failed", "metrics_json": None},
    ]
    path = tmp_path / "registered_trials_test.json"
    path.write_text(json.dumps({"trials": rows}), encoding="utf-8")
    return path


def test_a_recorded_rows_counters_are_read_from_either_field(tmp_path: Path) -> None:
    """A committed trial row holds its run's metrics as ``metrics`` or as the text ``metrics_json``. Read one way
    only, the decision rows would be missed (the miscount that the record of S14 corrects)."""
    path = _rows_file(tmp_path)
    found = effects.capacity_of_the_recorded_rows([path])
    counts = {
        "rows": 5,
        "with_the_flag": 3,
        "capacity_limited": 2,
        "rejected_excess": 14,
        "capacity_limited_reading_validation": 1,
    }
    assert {key: found[key] for key in counts} == counts and found["files"] == {path.name: counts}
    assert found["rows_without_the_flag"] == [
        {"file": path.name, "trial_id": "short-metrics", "status": "completed"},
        {"file": path.name, "trial_id": "no-result", "status": "failed"},
    ]


def test_the_command_reads_committed_files_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = _rows_file(tmp_path)
    evaluation = tmp_path / "evaluation.jsonl"
    line = _evaluation("book-a", "portfolio", "asis", entries=6, exits=2, usd=30.0, traded=1000.0)
    evaluation.write_text(json.dumps(line) + "\n", encoding="utf-8")
    out = tmp_path / "out" / "s1_capacity.json"
    argv = ["capacity", "--evaluation", str(evaluation), "--rows", str(rows), "--out", str(out)]
    assert effects.main(argv) == 0, "no artifacts directory is asked for: it reads no run"
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["runs_of_phase1"][0]["exits_filled_in_full"] == 2
    assert document["recorded_rows"]["capacity_limited"] == 2
    assert '"capacity_limited": 2' in capsys.readouterr().out
    argv[2] = str(tmp_path / "none.jsonl")
    assert effects.main(argv) == 2 and "error:" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# the committed evidence and the record
# --------------------------------------------------------------------------------------


def test_the_decision_and_the_counts_are_recorded() -> None:
    """The owner's decision of 2026-11-18 is in the protocol (where the cap is described, and in §13), the defect
    register and the report. The committed evidence is what the command gives for the committed files, and the
    documents give its figures: the three rows of the report's first table and the four of its second."""

    def flat(*parts: str) -> str:
        return " ".join((ROOT / "docs").joinpath(*parts).read_text(encoding="utf-8").split())

    phase = ROOT / "docs" / "e71" / "evidence"
    evidence = json.loads((phase / "phase2" / "s1_capacity.json").read_text(encoding="utf-8"))
    lines = (phase / "phase1" / "evaluation.jsonl").read_text(encoding="utf-8").splitlines()
    assert effects.excess_by_step([json.loads(line) for line in lines if line.strip()]) == evidence["runs_of_phase1"]
    rows = evidence["recorded_rows"]
    assert effects.capacity_of_the_recorded_rows([ROOT / "config" / name for name in rows["files"]]) == rows

    by = {(r["step"], r["envelope"]): r for r in evidence["runs_of_phase1"]}
    for row in by.values():
        assert row["records"] == row["entries_cut"] + row["exits_filled_in_full"]
    table = []
    for label, key in (
        ("Per coin, as the system stands", ("coin", "asis")),
        ("Per coin, at signal level", ("coin", "sig")),
        ("On the 19 books as they stand", ("portfolio", "asis")),
    ):
        row = by[key]
        of_records = 100 * row["exits_filled_in_full"] / row["records"]
        table.append(
            f"| {label} | {row['records']:,} | {row['exits_filled_in_full']:,} | {of_records:.0f} % "
            f"| {100 * row['share_of_traded_notional']:.1f} % |"
        )
    assert table == [
        "| Per coin, as the system stands | 839 | 254 | 30 % | 2.1 % |",
        "| Per coin, at signal level | 2,023 | 755 | 37 % | 1.2 % |",
        "| On the 19 books as they stand | 2,869 | 859 | 30 % | 1.1 % |",
    ]
    books = by[("portfolio", "asis")]
    assert books["runs"] == 19 and f"{100 * books['largest_share']['share']:.1f}" == "4.7"
    assert books["largest_share"]["trial_id"] == "e71-p1-port-market_ew-u237-w2002-asis-2x"
    # the per-coin rows are the ones "The measured effect" gave (its file adds the full-window runs, which have none)
    earlier = json.loads((phase / "phase2" / "baselines.json").read_text(encoding="utf-8"))["s1_excess_records"]
    assert {r["envelope"]: (r["records"], r["exits_filled_in_full"]) for r in earlier} == {
        "asis": (839, 254),
        "sig": (2023, 755),
    }
    counted = (rows["rows"], rows["with_the_flag"], rows["capacity_limited"], rows["rejected_excess"])
    assert counted == (275, 265, 195, 50715) and rows["capacity_limited_reading_validation"] == 33
    reading = {name: f["capacity_limited_reading_validation"] for name, f in rows["files"].items()}
    assert {name: n for name, n in reading.items() if n} == {
        "registered_trials_h3_decision_2026-11-03.json": 32,
        "registered_trials_h4_decision_2026-11-04.json": 1,
    }
    assert len(rows["rows_without_the_flag"]) == 10

    protocol = flat("BACKTEST_PROTOCOL.md")
    assert "above the cap it fills up to the cap and the excess is rejected and logged" in protocol, "the row as it was"
    beside = protocol.split("**A reduce-only exit and the participation cap (kept as it is at E-71")[1]
    beside = beside.split("## 3. Zero-volume fill bars")[0]
    assert "it fills in full whatever the cap" in beside and "No money is involved" in beside
    assert "`cts.analytics.evaluation.excess_breakdown`" in beside and "about a third of the records" in beside
    decided = protocol.split("## 13. Defects fixed at E-71")[1].split("**S1 since 2026-11-18: kept as it is")[1]
    assert '"نگه دار", "keep it"' in decided and "(S1) stays open" in decided
    assert "195 are `capacity_limited`, with 50,715 excess records" in decided and "859 of 2,869" in decided
    assert "(S2), (S3), (S4) and (S14) are opt-in rules" in decided and "(S1) is kept" in decided
    note = "**Note added on 2026-11-18: the owner's decision on S1.**"
    register = flat("e71", "defects", "README.md").split(note)[1]
    assert '"نگه دار" ("keep it")' in register and "stays `xfail(strict=True)`" in register
    assert "859 of 2,869 on the 19 books as they stand (30 %)" in register
    assert "1.1 % of what the 19 books traded (4.7 % in the run where the share is largest)" in register
    assert "**State on 2026-11-18: every entry of this register is decided.**" in register
    whole = flat("E71_REPORT.md")
    assert "Section 19, the same day: the owner decided on defect S1" in whole
    report = whole.split("## 19. Addendum, 2026-11-18: the owner's decision on S1")[1]
    assert '"نگه دار" ("keep it")' in report and all(line in report for line in table)
    assert "| Carry the flag `capacity_limited` | 265 |" in report
    assert "| Flagged | 195, with 50,715 excess records between them |" in report
    assert "| Flagged, of validation-reading runs | 33 (32 decision rows of H3, the decision row of H4) |" in report
    assert "**Item 1 of section 10 is closed.**" in report
    proof = (ROOT / "tests" / "test_e71_defects.py").read_text(encoding="utf-8")
    assert 'reason="E-71 S1: a reduce-only exit above the participation cap fills in full' in proof, "still a proof"
