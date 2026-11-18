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
