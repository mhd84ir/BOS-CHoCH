"""E-71: the table the owner's decision on the permanent halt was taken on (``docs/E71_REPORT.md`` section 14).

No run was made for that decision. The table sets, per coin, the Phase-1 run as the system stands
(``config/risk/phase1.yaml`` with its three stops) beside the unhalted run of the S3-effect measurement, and both are
committed evidence. This test rebuilds the table from the two files and holds the report against it: every row, the
two sums of each variant, the count of coins on which the stops are better, and what they cost on the coins that went
on to win.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "docs" / "e71" / "evidence"
EQUITY_USD = 2000.0
VOTING = ("large", "mid", "small")


def _usd(value: float) -> str:
    return f"{value:+,.0f}".replace("-", "−")


def _rows(variant: str) -> list[dict[str, object]]:
    """Per coin: the as-is result in USD and its first halt, the unhalted result and its final equity."""
    with (EVIDENCE / "phase1" / "runs.csv").open(encoding="utf-8", newline="") as fh:
        as_is = {
            row["symbol"]: row
            for row in csv.DictReader(fh)
            if (row["strategy"], row["variant"]) == ("bos_choch", variant)
            and (row["envelope"], row["window"], row["costs"]) == ("asis", "w2009", "1.0")
            and row["tier"] in VOTING
        }
    effect = json.loads((EVIDENCE / "s3_effect" / "s3_effect.json").read_text(encoding="utf-8"))
    (cell,) = [c for c in effect["cells"] if c["variant"] == variant]
    assert cell["window"] == {"start": "2020-09-01", "end": "2023-01-31T23:59:59.999Z"} and len(as_is) == 9
    return [
        {
            "symbol": row["symbol"],
            "with": float(as_is[row["symbol"]]["net_return"]) * EQUITY_USD,
            "first_halt": as_is[row["symbol"]]["first_halt_utc"],
            "without": float(row["off"]["net_pnl_usd"]),
            "final_equity": float(row["off"]["final_equity_usd"]),
        }
        for row in cell["per_coin"]
    ]


def test_the_table_of_the_halt_decision_is_the_committed_evidence() -> None:
    text = " ".join((ROOT / "docs" / "E71_REPORT.md").read_text(encoding="utf-8").split())
    section = text.split("## 14. Addendum, 2026-11-17: the owner's decision on the permanent halt")[1]
    assert '"نگه دار" ("keep it")' in section and "no run was made for this decision" in section
    subject = _rows("leg_following")
    for row in subject:
        assert row["first_halt"], "every as-is run of the table records its halt"
        line = (
            f"| {row['symbol']} | {_usd(row['with'])} | {row['first_halt']} | {_usd(row['without'])} "
            f"| {row['final_equity']:,.0f} |"
        )
        assert line in section, line
    with_stops, without = sum(r["with"] for r in subject), sum(r["without"] for r in subject)
    assert f"| **Nine accounts** | **{_usd(with_stops)}** | | **{_usd(without)}** | |" in section
    better = [r for r in subject if r["with"] > r["without"]]
    forgone = sum(r["without"] - r["with"] for r in subject if r["without"] > r["with"])
    assert len(better) == 6 and "The stops are better on six coins of nine" in section
    assert f"{forgone:,.0f} USD that the unhalted accounts made" in section
    assert [r["symbol"] for r in subject if r not in better] == ["BTCUSDT", "ETCUSDT", "DASHUSDT"]
    lost = sorted(1.0 - r["final_equity"] / EQUITY_USD for r in subject if r["final_equity"] < EQUITY_USD)
    assert len(lost) == 5 and f"loses {100 * lost[0]:.0f} % to {100 * lost[-1]:.0f} % of its 2,000 USD" in section
    halts = sorted(str(r["first_halt"]) for r in subject)
    assert f"the first halt falls between {halts[0]} and {halts[-1]}" in section
    control = _rows("bos_entry_choch_exit")
    assert (
        f"{_usd(sum(r['with'] for r in control))} USD with the stops and "
        f"{_usd(sum(r['without'] for r in control))} USD without them" in section
    )
    assert sum(1 for r in control if r["with"] > r["without"]) == 5 and "better on five coins of nine" in section
