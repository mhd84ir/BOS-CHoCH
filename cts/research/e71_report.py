"""E-71 Phase 5: the tables of ``docs/E71_REPORT.md``, rendered from the committed evidence files::

    .venv/bin/python scripts/experiments/e71_report_tables.py            # rewrite docs/e71/evidence/tables.md
    .venv/bin/python scripts/experiments/e71_report_tables.py --check    # exit 1 when the committed file differs

Every number of the report's tables is copied by this module from a file under ``docs/e71/evidence/`` (each a
deterministic function of the run artifacts, written by the phase's own analysis) and from nowhere else: it reads
no artifact, no registry and no market data, computes nothing but medians and counts over rows, and chooses
nothing. A section whose source file does not exist says so instead of leaving a gap. Each table names its source,
and each source row carries the trial ids it was computed from, so a number is traced table → evidence file → run.

The units: a signal-level per-coin series is per unit of notional (1,000 USD), so its "return" is a sum of unit
returns and its drawdown is in units; an as-is run and every book is read on its equity. Sharpe ratios are
annualised from hourly returns with 8,760 periods; an interval is the 95 % stationary-bootstrap interval of the
evidence file.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from cts.research.e71_launcher import ROOT

EVIDENCE: Final[Path] = ROOT / "docs" / "e71" / "evidence"
OUT: Final[Path] = EVIDENCE / "tables.md"
PRIMARY_WINDOW: Final[str] = "w2009"
BOOK_WINDOW: Final[str] = "w2002"
HOLDOUT_WINDOW: Final[str] = "wh"
VOTING_TIERS: Final[tuple[str, ...]] = ("large", "mid", "small")
STRESS_TIER: Final[str] = "stress"
MISSING: Final[str] = "—"

#: a row of an evidence file: parsed JSON or a CSV record
Row = Mapping[str, Any]


def num(value: object, digits: int = 2, *, signed: bool = False) -> str:
    """A number of an evidence file as the tables print it; a missing or empty value is a dash."""
    if value is None or value == "" or isinstance(value, bool):
        return MISSING
    try:
        number = float(str(value))
    except ValueError:
        return str(value)
    if number != number:  # NaN
        return MISSING
    return f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"


def pct(value: object, digits: int = 1) -> str:
    text = num(value, digits + 2)
    return text if text == MISSING else f"{100 * float(str(value)):+.{digits}f} %"


def table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _get(mapping: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(mapping, Mapping):
            return None
        mapping = mapping.get(key)
    return mapping


def _between(low: object, high: object, *, word: str = ", ") -> str:
    return f"{num(low, signed=True)}{word}{num(high, signed=True)}"


def _period(block: Any) -> str:
    """A worst day, week or month of an evidence file: its value and its label."""
    return f"{num(_get(block, 'value'), signed=True)} ({_get(block, 'label')})"


def _without(block: Any, key: str) -> str:
    """A month or symbol of an attribution with the Sharpe ratio the book has without it."""
    return f"{_get(block, key)} (without: {num(_get(block, 'sharpe_without'), signed=True)})"


def _name(row: Row) -> str:
    variant = str(row.get("variant", ""))
    return str(row["strategy"]) if variant in ("", "default") else f"{row['strategy']}/{variant}"


def _median(values: Sequence[float]) -> str:
    return num(statistics.median(values)) if values else MISSING


def _floats(rows: Sequence[Row], key: str) -> list[float]:
    return [float(str(r[key])) for r in rows if r.get(key) not in (None, "")]


# --------------------------------------------------------------------------------------
# Phase 1
# --------------------------------------------------------------------------------------


def _pooled_rows(rows: Sequence[Row]) -> list[str]:
    """The pooled series of each strategy, one row per cost multiplier."""
    return table(
        (
            "strategy",
            "costs",
            "coins",
            "Sharpe",
            "95 % interval",
            "return / yr",
            "volatility / yr",
            "max drawdown",
            "worst month",
        ),
        (
            (
                _name(r),
                f"{float(str(r['costs'])):g}×",
                f"{len(r['coins'])}{'' if r['complete'] else ' (incomplete)'}",
                num(_get(r, "series", "sharpe_naive"), signed=True),
                f"[{_between(_get(r, 'bootstrap', 'sharpe', 'lower'), _get(r, 'bootstrap', 'sharpe', 'upper'))}]",
                pct(_get(r, "series", "annualized_return")),
                pct(_get(r, "series", "annualized_volatility")).lstrip("+"),
                num(_get(r, "series", "drawdown", "depth")),
                _period(_get(r, "series", "worst_month")),
            )
            for r in rows
        ),
    )


def pooled_tables(evidence: Path) -> list[str]:
    path = evidence / "phase1" / "pooled.json"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    rows = [r for r in read_json(path) if isinstance(r, Mapping)]
    primary = [r for r in rows if r["window"] == PRIMARY_WINDOW and r["selection"] == "all"]
    primary.sort(key=lambda r: (_name(r), str(r["costs"])))
    out = [
        "Source: `phase1/pooled.json` (selection `all`, window `w2009`: 2020-09-01 to 2023-01-31). The pooled series",
        "is the equal-weight mean of the nine voting coins' unit-notional returns.",
        "",
    ]
    out += _pooled_rows(primary)
    for block, title in (("by_year", "By calendar year"), ("by_regime", "By BTC regime")):
        once = [r for r in primary if str(r["costs"]) == "1.0"]
        labels: list[str] = []
        for r in once:
            for item in r[block]:
                if item["label"] not in labels:
                    labels.append(str(item["label"]))
        out += ["", f"{title}, 1× costs: annualised mean return of the pooled series per unit (share of the bars).", ""]
        out += table(
            ("strategy", *labels),
            (
                (
                    _name(r),
                    *(
                        next(
                            (
                                f"{pct(i['annualized_mean_return'])} ({100 * float(i['share_of_bars']):.0f} %)"
                                for i in r[block]
                                if i["label"] == label
                            ),
                            MISSING,
                        )
                        for label in labels
                    ),
                )
                for r in once
            ),
        )
    return out


def cross_coin_table(evidence: Path) -> list[str]:
    path = evidence / "phase1" / "cross_coin.csv"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    rows = [r for r in read_csv(path) if r["window"] == PRIMARY_WINDOW and r["costs"] == "1.0"]
    rows.sort(key=lambda r: (r["envelope"] != "sig", _name(r)))
    out = ["Source: `phase1/cross_coin.csv` (window `w2009`, 1× costs, the nine voting coins, one run per coin).", ""]
    out += table(
        (
            "envelope",
            "strategy",
            "coins",
            "Sharpe median",
            "min",
            "max",
            "coins > 0",
            "net return median",
            "min",
            "max",
            "drawdown median",
            "max",
        ),
        (
            (
                "signal level" if r["envelope"] == "sig" else "as it stands",
                _name(r),
                r["coins"],
                num(r["sharpe_median"], signed=True),
                num(r["sharpe_min"], signed=True),
                num(r["sharpe_max"], signed=True),
                r["sharpe_positive"],
                num(r["net_return_median"], signed=True),
                num(r["net_return_min"], signed=True),
                num(r["net_return_max"], signed=True),
                num(r["drawdown_median"]),
                num(r["drawdown_max"]),
            )
            for r in rows
        ),
    )
    return out


def _runs(evidence: Path) -> list[dict[str, str]] | None:
    path = evidence / "phase1" / "runs.csv"
    return read_csv(path) if path.is_file() else None


def as_is_table(evidence: Path) -> list[str]:
    runs = _runs(evidence)
    if runs is None:
        return ["Not available: `phase1/runs.csv` does not exist."]
    out = [
        "Source: `phase1/runs.csv` (step `coin`, envelope `asis`: `config/risk/phase1.yaml`, 2,000 USD of equity and a",
        "1,000 USD unit, window `w2009`). A run is counted as halted when it records a drawdown halt or a stop.",
        "",
    ]
    return out + _as_is_rows(runs)


def _as_is_rows(runs: Sequence[Mapping[str, str]]) -> list[str]:
    """The per-coin runs as the system stands, one row per coin set, strategy and cost multiplier."""
    groups: dict[tuple[str, str, str], list[Mapping[str, str]]] = {}
    for r in runs:
        if r["step"] == "coin" and r["envelope"] == "asis" and r["tier"] in (*VOTING_TIERS, STRESS_TIER):
            set_name = "stress" if r["tier"] == STRESS_TIER else "voting"
            groups.setdefault((set_name, _name(r), r["costs"]), []).append(r)
    return table(
        (
            "coins",
            "strategy",
            "costs",
            "runs",
            "halted",
            "net return median",
            "min",
            "max",
            "max drawdown median",
            "share of closes halted, median",
        ),
        (
            (
                set_name,
                name,
                f"{float(costs):g}×",
                str(len(rows)),
                str(sum(1 for r in rows if float(r["halts"] or 0) > 0 or float(r["stops"] or 0) > 0)),
                pct(statistics.median(_floats(rows, "net_return"))),
                pct(min(_floats(rows, "net_return"))),
                pct(max(_floats(rows, "net_return"))),
                pct(statistics.median(_floats(rows, "max_drawdown"))).lstrip("+"),
                _median(_floats(rows, "halted_share")),
            )
            for (set_name, name, costs), rows in sorted(
                groups.items(), key=lambda kv: (kv[0][0] != "voting", kv[0][1:])
            )
        ),
    )


def stress_table(evidence: Path) -> list[str]:
    runs = _runs(evidence)
    if runs is None:
        return ["Not available: `phase1/runs.csv` does not exist."]
    rows = [r for r in runs if r["step"] == "coin" and r["envelope"] == "sig" and r["tier"] == STRESS_TIER]
    rows = [r for r in rows if r["costs"] == "1.0"]
    rows.sort(key=lambda r: (r["symbol"], _name(r)))
    out = [
        "Source: `phase1/runs.csv` (step `coin`, envelope `sig`, tier `stress`, 1× costs): the six coins whose funding",
        "ended by January 2023. They are reported and do not vote. Returns are per unit of notional.",
        "",
    ]
    out += table(
        ("coin", "strategy", "bars", "net return", "Sharpe", "max drawdown", "worst month"),
        (
            (
                r["symbol"],
                _name(r),
                r["bars"],
                num(r["net_return"], signed=True),
                num(r["sharpe"], signed=True),
                num(r["max_drawdown"]),
                f"{num(r['worst_month_return'], signed=True)} ({r['worst_month']})",
            )
            for r in rows
        ),
    )
    return out


def full_window_table(evidence: Path) -> list[str]:
    runs = _runs(evidence)
    if runs is None:
        return ["Not available: `phase1/runs.csv` does not exist."]
    rows = [r for r in runs if r["step"] == "coin_full_window" and r["costs"] == "1.0"]
    rows.sort(key=lambda r: (r["symbol"], _name(r), r["envelope"] != "sig"))
    out = [
        "Source: `phase1/runs.csv` (step `coin_full_window`, 1× costs): BTCUSDT and ETHUSDT from 2020-02-01 to",
        "2023-01-31, so that March 2020 is inside the window. A signal-level row is per unit of notional (its return",
        "and drawdown are in units); an as-is row is on the equity of `config/risk/phase1.yaml`.",
        "",
    ]
    out += table(
        (
            "coin",
            "strategy",
            "envelope",
            "net return",
            "Sharpe",
            "95 % interval",
            "max drawdown",
            "worst month",
            "first halt (UTC)",
        ),
        (
            (
                r["symbol"],
                _name(r),
                "as it stands" if r["envelope"] == "asis" else "signal level",
                num(r["net_return"], signed=True),
                num(r["sharpe"], signed=True),
                f"[{num(r['sharpe_ci_lower'], signed=True)}, {num(r['sharpe_ci_upper'], signed=True)}]",
                num(r["max_drawdown"]),
                f"{num(r['worst_month_return'], signed=True)} ({r['worst_month']})",
                r["first_halt_utc"] or MISSING,
            )
            for r in rows
        ),
    )
    return out


def _book_rows(rows: Sequence[Row]) -> list[str]:
    """A book run per row, read on its equity."""
    return table(
        (
            "envelope",
            "strategy",
            "costs",
            "net return",
            "return / yr",
            "volatility / yr",
            "Sharpe",
            "95 % interval",
            "max drawdown",
            "worst month",
            "turnover / yr",
            "gross mean",
            "halts",
            "stops",
            "closes halted",
        ),
        (
            (
                "as it stands" if r["envelope"] == "asis" else "signal level",
                _name(r),
                f"{float(r['costs']):g}×",
                pct(r["net_return"]),
                pct(r["annualized_return"]),
                pct(r["annualized_volatility"]).lstrip("+"),
                num(r["sharpe"], signed=True),
                f"[{num(r['sharpe_ci_lower'], signed=True)}, {num(r['sharpe_ci_upper'], signed=True)}]",
                pct(r["max_drawdown"]).lstrip("+"),
                f"{pct(r['worst_month_return'])} ({r['worst_month']})",
                num(r["turnover_per_year"], 1),
                num(r["gross_exposure_mean"]),
                num(r["halts"], 0),
                num(r["stops"], 0),
                num(r["halted_share"]),
            )
            for r in rows
        ),
    )


def portfolio_table(evidence: Path) -> list[str]:
    runs = _runs(evidence)
    if runs is None:
        return ["Not available: `phase1/runs.csv` does not exist."]
    rows = [r for r in runs if r["step"] in ("portfolio", "portfolio_signal_level")]
    if not rows:
        return ["Not available: `phase1/runs.csv` holds no portfolio run."]
    rows.sort(key=lambda r: (r["envelope"] != "asis", r["costs"], int(r["order"])))
    out = [
        "Source: `phase1/runs.csv` (steps `portfolio` and `portfolio_signal_level`): the 237-symbol set with the",
        "causal daily universe, 2020-02-01 to 2023-01-31, read on equity. `as it stands` is `config/risk/h3.yaml`.",
        "",
    ]
    out += _book_rows(rows)
    out += ["", "What the net result is made of, over the starting equity (a positive funding figure was paid):", ""]
    out += table(
        ("envelope", "strategy", "costs", "net", "price moves", "slippage", "fees", "funding"),
        (
            (
                "as it stands" if r["envelope"] == "asis" else "signal level",
                _name(r),
                f"{float(r['costs']):g}×",
                pct(r["net_return"]),
                pct(r["price_of_capital"]),
                pct(r["slippage_of_capital"]).lstrip("+"),
                pct(r["fees_of_capital"]).lstrip("+"),
                pct(r["funding_of_capital"]),
            )
            for r in rows
        ),
    )
    return out + _book_years(evidence, rows)


def _book_years(evidence: Path, rows: Sequence[Row]) -> list[str]:
    by_year_path = evidence / "phase1" / "by_year.csv"
    out: list[str] = []
    if by_year_path.is_file():
        ids = {r["trial_id"] for r in rows if r["costs"] == "1.0"}
        yearly = [r for r in read_csv(by_year_path) if r["trial_id"] in ids]
        years = sorted({r["label"] for r in yearly})
        cell = {
            (r["trial_id"], r["label"]): f"{pct(r['total_return'])} ({num(r['sharpe'], signed=True)})" for r in yearly
        }
        out += [
            "",
            "Source: `phase1/by_year.csv`. By calendar year at 1× costs: the return of the year on equity and, in",
            "brackets, the Sharpe ratio of its hours.",
            "",
        ]
        out += table(
            ("envelope", "strategy", *years),
            (
                (
                    "as it stands" if r["envelope"] == "asis" else "signal level",
                    _name(r),
                    *(cell.get((r["trial_id"], year), MISSING) for year in years),
                )
                for r in rows
                if r["costs"] == "1.0"
            ),
        )
    return out


# --------------------------------------------------------------------------------------
# Phase 3
# --------------------------------------------------------------------------------------


def _lines_failed(candidate: Row) -> str:
    failed = candidate.get("failed_lines") or []
    return " ".join(str(line).split("_")[0] for line in failed) if failed else "none"


def acceptance_table(evidence: Path) -> list[str]:
    path = evidence / "phase3" / "acceptance.json"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    document = read_json(path)
    assert isinstance(document, Mapping)
    out = [
        f"Source: `phase3/acceptance.json`. N = {document['n_variants']} variants; V is computed from "
        f"{document['variants_in_v']} of them. `better` is line 1, `years` line 2, the difference and its interval",
        "line 3, the drawdown columns line 4 (the base, the overlay, and the base scaled to the overlay's exposure),",
        "`timing` line 5's share of shifts, `p` line 9's deflated p-value. For a book the series is the book's own.",
        "",
    ]
    rows: list[Sequence[str]] = []
    for c in document["candidates"]:
        name = f"{c['overlay']} on {_name(c)}"
        if c["verdict"] not in ("pass", "fail"):
            rows.append((c["kind"], name, str(c.get("primary", "")), str(c["verdict"]), *([MISSING] * 10)))
            continue
        lines = c["lines"]
        breadth = lines.get("1_breadth")
        rows.append(
            (
                c["kind"],
                name,
                str(c["primary"]),
                str(c["verdict"]),
                _lines_failed(c),
                MISSING if breadth is None else f"{len(breadth['better'])}/{len(breadth['evaluable'])}",
                str(lines["2_years"]["positive"]),
                f"{num(c['pooled_sharpe_base'], signed=True)} → {num(c['pooled_sharpe_overlay'], signed=True)}",
                f"{num(lines['3_size']['difference_1x'], signed=True)} "
                f"[{num(lines['3_size']['lower_1x'], signed=True)}, {num(lines['3_size']['upper_1x'], signed=True)}]",
                num(lines["3_size"]["difference_2x"], signed=True),
                f"{num(lines['4_risk']['base_drawdown'])} → {num(lines['4_risk']['overlay_drawdown'])} "
                f"({num(lines['4_risk']['matched_drawdown'])})",
                num(lines["5_timing"]["share_at_least"], 3),
                num(lines["8_turnover"]["ratio"]),
                num(lines["9_deflation"][f"p_value_n_{document['n_variants']}"]),
            )
        )
    out += table(
        (
            "kind",
            "candidate",
            "value",
            "verdict",
            "lines failed",
            "better",
            "years",
            "Sharpe base → overlay",
            "difference 1× [95 %]",
            "2×",
            "drawdown base → overlay (matched)",
            "timing",
            "turnover ratio",
            "p",
        ),
        rows,
    )
    return out


# --------------------------------------------------------------------------------------
# Phase 4
# --------------------------------------------------------------------------------------


def _controls(evidence: Path) -> Mapping[str, object] | None:
    path = evidence / "phase4" / "controls.json"
    document = read_json(path) if path.is_file() else None
    return document if isinstance(document, Mapping) else None


def lag_table(evidence: Path, key: str = "lagged") -> list[str]:
    controls = _controls(evidence)
    rows = None if controls is None else controls.get(key)
    if not isinstance(rows, list) or not rows:
        return [f"Not available: `phase4/controls.json` holds no `{key}` table."]
    lags = sorted({int(lag) for r in rows for lag in (r.get("sharpe_by_lag") or {})})
    out = [
        f"Source: `phase4/controls.json`, table `{key}`. Each cell is the Sharpe ratio with the decision acted on k",
        "bars late and, in brackets, the paired 95 % interval of its difference to k = 0. A lag run is a control and",
        "is carried nowhere.",
        "",
    ]
    body: list[Sequence[str]] = []
    for r in rows:
        if r.get("verdict") == "incomplete":
            body.append((_name(r), "incomplete", *([MISSING] * (len(lags) + 1))))
            continue
        cells = []
        for lag in lags:
            sharpe = (r["sharpe_by_lag"] or {}).get(str(lag))
            interval = _get(r, "difference_to_unlagged", str(lag), "interval")
            text = num(sharpe, signed=True)
            if interval is not None:
                text += f" [{_between(_get(interval, 'lower'), _get(interval, 'upper'))}]"
            cells.append(text)
        improves = r.get("improves_when_lagged") or []
        body.append(
            (
                _name(r),
                "yes" if r.get("needs_first_bar") else "no",
                ", ".join(str(k) for k in sorted(int(k) for k in improves)) or "none",
                *cells,
            )
        )
    out += table(("strategy", "needs the first bar", "better when late at k =", *(f"k = {lag}" for lag in lags)), body)
    return out


def leave_one_out_table(evidence: Path) -> list[str]:
    controls = _controls(evidence)
    rows = None if controls is None else controls.get("leave_one_out")
    if not isinstance(rows, list) or not rows:
        return ["Not available: `phase4/controls.json` holds no `leave_one_out` table."]
    out = [
        "Source: `phase4/controls.json`, table `leave_one_out`: the pooled Sharpe ratio without each coin and without",
        "each calendar month.",
        "",
    ]

    def extreme(values: Mapping[str, float], pick: Callable[..., str]) -> str:
        key = pick(values, key=lambda k: values[k])
        return f"{num(values[key], signed=True)} ({key})"

    out += table(
        (
            "strategy",
            "costs",
            "Sharpe",
            "lowest without a coin",
            "highest without a coin",
            "lowest without a month",
            "highest without a month",
            "sign kept: coin",
            "month",
        ),
        (
            (
                _name(r),
                f"{float(str(r['costs'])):g}×",
                num(r["sharpe"], signed=True),
                extreme(r["without_coin"], min),
                extreme(r["without_coin"], max),
                extreme(r["without_month"], min),
                extreme(r["without_month"], max),
                "yes" if r["sign_kept_without_any_coin"] else "no",
                "yes" if r["sign_kept_without_any_month"] else "no",
            )
            for r in rows
        ),
    )
    return out


def shift_null_table(evidence: Path) -> list[str]:
    controls = _controls(evidence)
    rows = None if controls is None else controls.get("shift_null")
    if controls is None or not isinstance(rows, list) or not rows:
        return ["Not available: `phase4/controls.json` holds no `shift_null` table."]
    replay = controls.get("replay") or []
    assert isinstance(replay, list)
    outside = [r for r in replay if r.get("verdict") != "within"]
    validated = bool(controls.get("replay_validated"))
    out = [
        "Source: `phase4/controls.json`, tables `shift_null` and `replay`. The share of the circular shifts (every",
        f"offset from {controls.get('min_shift')} hours) whose pooled Sharpe ratio is at least the realised one.",
        "",
        f"**Engine cross-check: {'validated' if validated else 'not validated'}** — {len(replay) - len(outside)} of "
        f"{len(replay)} replay runs are within the bounds of addendum 3"
        + ("." if validated else "; by that addendum the shares below are reported and not read."),
        "",
    ]
    out += table(
        (
            "strategy",
            "costs",
            "realised Sharpe",
            "null mean",
            "null 5 % to 95 %",
            "share at least",
            "ties to the engine",
            "reading",
        ),
        (
            (
                _name(r),
                f"{float(str(r['costs'])):g}×",
                num(r.get("realised_sharpe"), signed=True),
                num(r.get("null_mean"), signed=True),
                _between(_get(r, "null_quantiles", "0.05"), _get(r, "null_quantiles", "0.95"), word=" to "),
                num(r.get("share_at_least"), 3),
                "yes" if r.get("tied") else "no",
                str(r.get("verdict")),
            )
            for r in rows
        ),
    )
    if replay:
        out += ["", "The replay runs (the engine on a moved path against the calculation at the same shift):", ""]
        out += table(
            ("coin", "shift (bars)", "engine Sharpe", "calculation", "gap", "ties on its own path", "verdict"),
            (
                (
                    str(r["symbol"]),
                    str(r["shift"]),
                    num(r["engine_sharpe"], signed=True),
                    num(r["shifted_sharpe"], signed=True),
                    num(r["sharpe_gap"], 3, signed=True),
                    "yes" if _get(r, "own_tie", "tied") else "no",
                    str(r["verdict"]),
                )
                for r in replay
            ),
        )
    return out


def book_shift_table(evidence: Path) -> list[str]:
    controls = _controls(evidence)
    rows = None if controls is None else controls.get("book_shift_null")
    if not isinstance(rows, list) or not rows:
        return ["Not available: `phase4/controls.json` holds no `book_shift_null` table."]
    out = [
        "Source: `phase4/controls.json`, table `book_shift_null` (addendum 4): the book's weight matrix moved against",
        "the returns by whole days. `unmet` is the share of the gross held that lies on a bar its symbol does not",
        "have, as the book ran and on average over the shifts; the larger the second, the more the comparison",
        "favours the real book.",
        "",
    ]
    out += table(
        (
            "book",
            "costs",
            "realised Sharpe",
            "null mean",
            "null 5 % to 95 %",
            "shifts",
            "share at least",
            "ties",
            "unmet: realised",
            "under a shift",
            "reading",
        ),
        (
            (
                _name(r),
                MISSING if r.get("costs") is None else f"{float(str(r['costs'])):g}×",
                num(r.get("realised_sharpe"), signed=True),
                num(r.get("null_mean"), signed=True),
                _between(_get(r, "null_quantiles", "0.05"), _get(r, "null_quantiles", "0.95"), word=" to "),
                str(r.get("shifts", MISSING)),
                num(r.get("share_at_least"), 3),
                MISSING if r.get("tied") is None else ("yes" if r.get("tied") else "no"),
                num(_get(r, "unmet_share", "realised"), 3),
                num(_get(r, "unmet_share", "null_mean"), 3),
                str(r.get("verdict")),
            )
            for r in rows
        ),
    )
    if any(isinstance(r.get("with_own_rates"), Mapping) for r in rows):
        out += [
            "",
            "The same control with the settlement rates the book's own run logged put before the reference book's.",
            "This form is not the addendum's: it was added after the first reading of the table above (the",
            "addendum's dated note says why) and is reported beside it, not in its place.",
            "",
        ]
        out += table(
            (
                "book",
                "costs",
                "engine Sharpe",
                "realised Sharpe",
                "null mean",
                "null 5 % to 95 %",
                "share at least",
                "ties",
                "reading",
            ),
            (
                (
                    _name(r),
                    MISSING if r.get("costs") is None else f"{float(str(r['costs'])):g}×",
                    num(_get(own, "engine_sharpe"), signed=True),
                    num(_get(own, "realised_sharpe"), signed=True),
                    num(_get(own, "null_mean"), signed=True),
                    _between(_get(own, "null_quantiles", "0.05"), _get(own, "null_quantiles", "0.95"), word=" to "),
                    num(_get(own, "share_at_least"), 3),
                    MISSING if _get(own, "tied") is None else ("yes" if _get(own, "tied") else "no"),
                    str(_get(own, "verdict")),
                )
                for r in rows
                for own in [r.get("with_own_rates")]
                if isinstance(own, Mapping)
            ),
        )
    return out


def book_attribution_table(evidence: Path) -> list[str]:
    controls = _controls(evidence)
    rows = None if controls is None else controls.get("book_attribution")
    if not isinstance(rows, list) or not rows:
        return ["Not available: `phase4/controls.json` holds no `book_attribution` table."]
    out = ["Source: `phase4/controls.json`, table `book_attribution`: the symbols and months that carry a book.", ""]
    body: list[Sequence[str]] = []
    for r in rows:
        if r.get("verdict") == "incomplete":
            body.append((_name(r), "incomplete", *([MISSING] * 5)))
            continue
        top = r.get("top_symbols") or []
        body.append(
            (
                _name(r),
                num(r.get("sharpe"), signed=True),
                "; ".join(
                    f"{s['symbol']} {num(s.get('share'), signed=True)} ({num(s['sharpe_without'], signed=True)})"
                    for s in top
                ),
                _without(r.get("best_month"), "month"),
                _without(r.get("worst_month"), "month"),
                num(r.get("attribution_gap_usd"), 4),
                str(r.get("verdict")),
            )
        )
    out += table(
        (
            "book",
            "Sharpe",
            "largest symbols: share of the result (Sharpe without)",
            "best month",
            "worst month",
            "attribution gap, USD",
            "reading",
        ),
        body,
    )
    return out


# --------------------------------------------------------------------------------------
# the holdout and the probes
# --------------------------------------------------------------------------------------


def holdout_table(evidence: Path) -> list[str]:
    path = evidence / "holdout" / "holdout.json"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    document = read_json(path)
    assert isinstance(document, Mapping)
    out = [
        "Source: `holdout/holdout.json` (2023-02-01 to 2024-01-31, opened once). The paired difference is the only",
        "inferential statistic; `consistent` means not contradicted.",
        "",
    ]
    out += table(
        (
            "kind",
            "cell",
            "exploration difference",
            "holdout Sharpe base → overlay",
            "difference 1× [95 %]",
            "2×",
            "exposure ratio",
            "drawdown base → overlay (matched)",
            "worst month base → overlay",
            "reading",
        ),
        (
            (
                str(c["kind"]),
                f"{c['overlay']} on {_name(c)}",
                num(c.get("exploration_difference"), signed=True),
                f"{num(c.get('sharpe_base'), signed=True)} → {num(c.get('sharpe_overlay'), signed=True)}",
                f"{num(_get(c, 'size', 'difference_1x'), signed=True)} "
                f"[{num(_get(c, 'size', 'lower_1x'), signed=True)}, {num(_get(c, 'size', 'upper_1x'), signed=True)}]",
                num(_get(c, "size", "difference_2x"), signed=True),
                num(_get(c, "risk", "k")),
                f"{num(_get(c, 'risk', 'base_drawdown'))} → {num(_get(c, 'risk', 'overlay_drawdown'))} "
                f"({num(_get(c, 'risk', 'matched_drawdown'))})",
                f"{num(_get(c, 'risk', 'base_worst_month', 'value'), signed=True)} → "
                f"{num(_get(c, 'risk', 'overlay_worst_month', 'value'), signed=True)}",
                str(c["reading"]),
            )
            for c in document["cells"]
        ),
    )
    return out


def holdout_description_tables(evidence: Path) -> list[str]:
    pooled_path, runs_path = evidence / "holdout" / "pooled.json", evidence / "holdout" / "runs.csv"
    if not pooled_path.is_file() or not runs_path.is_file():
        return ["Not available: `holdout/pooled.json` and `holdout/runs.csv` do not exist."]
    pooled = [r for r in read_json(pooled_path) if isinstance(r, Mapping)]
    pooled = [r for r in pooled if r["window"] == HOLDOUT_WINDOW and r["selection"] == "all"]
    pooled.sort(key=lambda r: (_name(r), str(r["costs"])))
    runs = read_csv(runs_path)
    out = [
        "Description and not a test: the program had read these months before E-71 (protocol section 1). Every run",
        "starts fresh on 2023-02-01.",
        "",
        "Source: `holdout/pooled.json` (selection `all`, window `wh`: 2023-02-01 to 2024-01-31): each strategy without",
        "an overlay, at signal level, pooled over the nine voting coins, per unit of notional.",
        "",
    ]
    out += _pooled_rows(pooled)
    out += [
        "",
        "Source: `holdout/runs.csv` (step `coin`, envelope `asis`): the same strategies as the system stands",
        "(`config/risk/phase1.yaml`).",
        "",
    ]
    out += _as_is_rows(runs)
    out += [
        "",
        "Source: `holdout/runs.csv` (step `portfolio`): the books as the system stands (`config/risk/h3.yaml`).",
        "",
    ]
    books = [r for r in runs if r["step"] == "portfolio"]
    books.sort(key=lambda r: (r["costs"], int(r["order"])))
    return out + _book_rows(books)


def defect_baseline_tables(evidence: Path) -> list[str]:
    path = evidence / "phase2" / "baselines.json"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    document = read_json(path)
    flattens = document["s4_flattens"]
    out = [
        f"Source: `phase2/baselines.json`: what the {document['runs']} per-coin runs of Phase 1 show, with no code",
        "changed. S1, the participation cap: entries it cut, and exits that filled in full and were logged as cut.",
        "",
    ]
    out += table(
        (
            "envelope",
            "runs",
            "runs with records",
            "records",
            "entries cut",
            "exits logged as cut",
            "USD logged on exits",
        ),
        (
            (
                "signal level" if r["envelope"] == "sig" else "as it stands",
                str(r["runs"]),
                str(r["runs_with_records"]),
                str(r["records"]),
                str(r["entries_cut"]),
                str(r["exits_filled_in_full"]),
                num(r["usd_logged_as_rejected_on_exits"], 0),
            )
            for r in document["s1_excess_records"]
        ),
    )
    out += ["", "S3, the leverage limit: opening orders the engine reduced.", ""]
    out += table(
        ("envelope", "strategy", "runs", "runs with a reduction", "reductions", "fills"),
        (
            (
                "signal level" if r["envelope"] == "sig" else "as it stands",
                str(r["strategy"]),
                str(r["runs"]),
                str(r["runs_with_reductions"]),
                str(r["reductions"]),
                str(r["fills"]),
            )
            for r in document["s3_leverage_reductions"]
        ),
    )
    out += [
        "",
        f"S4, a flatten that does not fill: {flattens['runs_with_a_flatten_request']} runs record "
        f"{flattens['flatten_requests']} flatten requests (a halt, a stop or a daily-loss breach); in "
        f"{flattens['runs_with_a_flatten_not_filled']} of them the position was still open at the next close.",
    ]
    return out


def probe_tables(evidence: Path) -> list[str]:
    paths = sorted((evidence / "phase2").glob("probe_*.json")) if (evidence / "phase2").is_dir() else []
    if not paths:
        return ["Not available: `phase2/` holds no probe comparison."]
    out: list[str] = []
    for path in paths:
        document = read_json(path)
        assert isinstance(document, Mapping)
        pairs = document["pairs"]
        changed = [p for p in pairs if not p["identical"]]
        out += [
            f"Source: `phase2/{path.name}` (probe `{document['probe']}`): {len(pairs)} pairs of a Phase-1 run and the "
            f"same run on the probe commit, {len(changed)} of them changed"
            + (f"; not complete: {len(document['missing_runs'])} runs." if document.get("missing_runs") else "."),
            "",
        ]
        out += table(
            (
                "coin",
                "strategy",
                "first difference (UTC)",
                "net return",
                "max drawdown",
                "Sharpe",
                "fills",
                "first halt (UTC)",
            ),
            (
                (
                    str(p["symbol"]),
                    str(p["strategy"]),
                    str(p["first_difference_utc"]),
                    f"{pct(p['net_return'][0])} → {pct(p['net_return'][1])}",
                    f"{pct(p['max_drawdown'][0]).lstrip('+')} → {pct(p['max_drawdown'][1]).lstrip('+')}",
                    f"{num(p['sharpe'][0], signed=True)} → {num(p['sharpe'][1], signed=True)}",
                    f"{p['fills'][0]} → {p['fills'][1]}",
                    f"{p['first_halt_utc'][0]} → {p['first_halt_utc'][1]}",
                )
                for p in changed
            ),
        )
        out.append("")
    return out[:-1]


def rerun_table(evidence: Path) -> list[str]:
    path = evidence / "rerun" / "rerun.json"
    if not path.is_file():
        return [f"Not available: `{path.relative_to(evidence)}` does not exist."]
    document = read_json(path)
    pairs = document["pairs"]
    groups: dict[tuple[str, str, str, str], int] = {}
    for p in pairs:
        commits = (str(p.get("original_git_sha"))[:7], str(p.get("rerun_git_sha"))[:7])
        key = (str(p["step"]), str(p["verdict"]), *commits)
        groups[key] = groups.get(key, 0) + 1
    out = [
        f"Source: `rerun/rerun.json`: {len(pairs)} runs made again from a fresh checkout and compared with their",
        "originals file by file (the result files byte for byte; the audit and the trial record without the fields",
        "that name the run).",
        "",
    ]
    out += table(
        ("step", "verdict", "original made at", "rerun made at", "pairs"),
        ((step, verdict, old, new, str(count)) for (step, verdict, old, new), count in sorted(groups.items())),
    )
    for p in pairs:
        if p["verdict"] != "identical":
            what = "; ".join(p.get("problems") or p.get("not_complete") or [])
            out += ["", f"* `{p['rerun']}` against `{p['original']}`: {p['verdict']} ({what})"]
    recorded = [p for p in pairs if "recorded" in p]
    if recorded:
        out += [
            "",
            "A rerun that repeats a committed row of `config/registered_trials_*.json`, held against that row (the",
            "four hashes of its inputs and every metric the row holds):",
            "",
        ]
        out += table(
            ("rerun", "committed row", "verdict"),
            (
                (
                    f"`{p['rerun']}`",
                    f"`{p['reproduces']}`",
                    str(p["recorded"]) + "".join(f"; {problem}" for problem in p.get("recorded_problems") or ()),
                )
                for p in recorded
            ),
        )
    return out


SECTIONS: Final[tuple[tuple[str, Callable[[Path], list[str]]], ...]] = (
    ("1. Per-coin strategies, signal level, pooled over the nine voting coins", pooled_tables),
    ("2. Per-coin strategies across the coins", cross_coin_table),
    ("3. Per-coin strategies as the system stands", as_is_table),
    ("4. The stress set", stress_table),
    ("5. The books", portfolio_table),
    ("6. Phase 3: the acceptance rule", acceptance_table),
    ("7. Phase 4: the signal acted on late", lag_table),
    ("8. Phase 4: no single coin or month", leave_one_out_table),
    ("9. Phase 4: random entries at the same exposure", shift_null_table),
    ("10. Phase 4: the books' decisions acted on late", lambda evidence: lag_table(evidence, "book_lagged")),
    ("11. Phase 4: the books' weights moved against the returns", book_shift_table),
    ("12. Phase 4: no single symbol or month of a book", book_attribution_table),
    ("13. The holdout", holdout_table),
    ("14. Phase 2: what the baselines show of the open defects", defect_baseline_tables),
    ("15. Phase 2: the open defects patched in a probe", probe_tables),
    ("16. The clean rerun", rerun_table),
    ("17. BTCUSDT and ETHUSDT on the whole window", full_window_table),
    ("18. The holdout: the strategies without an overlay", holdout_description_tables),
)


def render(evidence: Path = EVIDENCE) -> str:
    lines = [
        "# E-71: the tables",
        "",
        "Written by `scripts/experiments/e71_report_tables.py` from the files of this directory and from nothing else",
        "(`cts/research/e71_report.py` says how). Do not edit: rebuild it. `docs/E71_REPORT.md` reads these tables.",
    ]
    for title, section in SECTIONS:
        lines += ["", f"## {title}", "", *section(evidence)]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="e71_report_tables", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--evidence", type=Path, default=EVIDENCE)
    parser.add_argument("--out", type=Path, default=None, help="default: tables.md in the evidence directory")
    parser.add_argument("--check", action="store_true", help="compare with the existing file instead of writing it")
    args = parser.parse_args(argv)
    out = args.out if args.out is not None else args.evidence / OUT.name
    text = render(args.evidence)
    if args.check:
        if not out.is_file() or out.read_text(encoding="utf-8") != text:
            print(f"{out} differs from what the evidence gives", file=sys.stderr)
            return 1
        print(f"{out} is what the evidence gives")
        return 0
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}: {len(text.splitlines())} lines")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
