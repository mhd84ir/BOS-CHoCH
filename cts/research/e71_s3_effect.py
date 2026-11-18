"""E-71: the measured effect of the opt-in S3 rule (``docs/e71/addendum_6_s3_effect.md``), from the artifacts::

    .venv/bin/python scripts/experiments/e71_s3_effect.py --artifacts-dir A --out docs/e71/evidence/s3_effect

``leverage_counts_same_close_orders`` (``docs/RISK_POLICY.md`` §2) lets the opening leg of a reversal be the full
unit. The manifest (``docs/e71/run_manifest_s3_effect.json``) runs each strategy on each voting coin twice at
1,000 USD on 2,000 USD under a risk file without a halt: **off** (the leverage cap as it stands) and **on** (the same
file plus the key). Every entry names the Phase-1 signal-level run of the same strategy and coin as its **uncapped**
reference (100,000 USD: the cap cannot bind), and an on entry names its off twin.

This module runs nothing. It reads the completed attempt of every run the launcher's log names and reports what the
addendum fixed before the runs:

* **per run**: the net result and the final equity in USD, the maximum drawdown in USD, the fills, the traded
  notional, the orders the leverage limit reduced and rejected, the orders rejected for an equity at or below zero or
  cut below the minimum order, and the liquidations (``metrics.json`` of the run);
* **per coin**: on − off in USD, and whether the two runs' series are identical;
* **pooled** over the coins (the equal-weight mean of the hourly result per unit of notional): the Sharpe ratio, the
  net result per unit and the maximum drawdown per unit of off, on and uncapped. For the rule's subject,
  ``bos_choch/leg_following``, the paired Sharpe difference on − off carries the 95 % interval of line 3 of the
  acceptance rule (:func:`cts.research.e71_acceptance.line_3_size`). That is the one interval the addendum reads;
  the control's difference is reported without one.

A strategy whose runs are not all complete is listed ``incomplete`` with what is missing; nothing is estimated from a
part. Written to ``--out``: ``s3_effect.json`` (everything), ``s3_effect.csv`` (one row per strategy and coin) and
``s3_effect.md`` (the tables, for the report).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np

from cts.analytics import evaluation as ev
from cts.analytics.artifacts import FloatArray
from cts.analytics.metrics import annualized_sharpe
from cts.research import e71_acceptance as acc
from cts.research.e71_launcher import (
    LOG_NAME,
    ROOT,
    Entry,
    LauncherError,
    attempts_by_entry,
    completed_run_dir,
    read_log,
)
from cts.research.e71_phase3 import Phase3Error, build_pairs
from cts.validation.bootstrap import DEFAULT_REPS, DEFAULT_SEED

MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest_s3_effect.json"
ON: Final[str] = "s3on"
OFF: Final[str] = "s3off"
#: the rule's subject (addendum 6, section 3): the one interval is read for it
SUBJECT: Final[tuple[str, str]] = ("bos_choch", "leg_following")
COMPLETE: Final[str] = "complete"
INCOMPLETE: Final[str] = "incomplete"
RunDir = Callable[[str], Path | None]

#: (the column, the table of ``metrics.json``, its key): the engine's counts the addendum asks for
COUNTS: Final[tuple[tuple[str, str, str], ...]] = (
    ("leverage_reductions", "approved_reductions", "leverage_limit"),
    ("leverage_rejections", "rejection_reasons", "leverage_limit"),
    ("non_positive_equity_rejections", "rejection_reasons", "non_positive_equity"),
    ("below_minimum_rejections", "rejection_reasons", "reduced_below_min_order_notional"),
)


class S3EffectError(RuntimeError):
    """The manifest or the artifacts do not allow the measurement."""


def run_facts(run_dir: Path) -> dict[str, object]:
    """What ``metrics.json`` of one run says, as the addendum lists it."""
    try:
        metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise S3EffectError(f"cannot read the metrics of {run_dir.name}: {exc}") from exc

    def number(key: str) -> float:
        try:
            return float(str(metrics[key]))
        except (KeyError, ValueError) as exc:
            raise S3EffectError(f"{run_dir.name}: no number {key!r} in its metrics") from exc

    facts: dict[str, object] = {
        "net_pnl_usd": number("net_pnl_usd"),
        "final_equity_usd": number("final_equity_usd"),
        "max_drawdown_usd": number("max_drawdown_usd"),
        "fills": int(number("fills")),
        "traded_notional_usd": number("traded_notional_usd"),
        "liquidations": int(number("liquidations")),
    }
    for column, table, key in COUNTS:
        counts = metrics.get(table)
        facts[column] = int(counts.get(key, 0)) if isinstance(counts, Mapping) else 0
    return facts


def _stats(series: FloatArray, times: ev.IntArray) -> dict[str, float]:
    return {
        "sharpe": annualized_sharpe(series),
        "net_per_unit": float(series.sum()),
        "max_drawdown_per_unit": ev.drawdown_span(series, times, additive=True).depth,
    }


def _required(raw: Mapping[str, Any], trial_id: str, key: str) -> str:
    value = raw[trial_id].get(key)
    if not isinstance(value, str) or not value:
        raise S3EffectError(f"{trial_id}: the manifest names no {key!r} run for it")
    return value


def measure(
    manifest: Mapping[str, Any],
    run_dir: RunDir,
    *,
    subject: tuple[str, str] = SUBJECT,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
) -> dict[str, object]:
    """Every strategy of the manifest: its coins off, on and uncapped, per coin and pooled. ``subject`` is the
    strategy and variant whose pooled difference carries the interval."""
    runs = manifest.get("runs")
    if not isinstance(runs, list) or not runs:
        raise S3EffectError("the manifest has no runs")
    raw = {str(r["trial_id"]): r for r in runs}
    entries = [Entry.from_mapping(r) for r in runs]
    cells: list[dict[str, object]] = []
    for strategy, variant in dict.fromkeys((e.strategy, e.variant) for e in entries):
        on = [e for e in entries if (e.strategy, e.variant) == (strategy, variant) and e.envelope == ON]
        off = [e for e in entries if (e.strategy, e.variant) == (strategy, variant) and e.envelope == OFF]
        if not on or sorted(_required(raw, e.trial_id, "off") for e in on) != sorted(e.trial_id for e in off):
            raise S3EffectError(f"{strategy}/{variant}: the on runs do not name the off runs of the manifest, one each")
        windows = {(e.start, e.end) for e in (*on, *off)}
        if len(windows) != 1:
            raise S3EffectError(f"{strategy}/{variant}: its runs are not on one window: {sorted(windows)}")
        ((start, end),) = windows
        cell: dict[str, object] = {
            "strategy": strategy,
            "variant": variant,
            "subject": (strategy, variant) == subject,
            "window": {"start": start, "end": end},
        }
        pairs, missing = build_pairs(on, run_dir, base_of=lambda e: _required(raw, e.trial_id, "off"))
        references, lacking = build_pairs(on, run_dir, base_of=lambda e: _required(raw, e.trial_id, "uncapped"))
        if missing or lacking:
            cells.append({**cell, "status": INCOMPLETE, "missing_runs": sorted({*missing, *lacking})})
            continue
        per_coin: list[dict[str, object]] = []
        for entry, pair, reference in zip(on, pairs, references, strict=True):
            sides = {}
            for side, trial_id in (("off", _required(raw, entry.trial_id, "off")), ("on", entry.trial_id)):
                directory = run_dir(trial_id)
                assert directory is not None  # build_pairs found it
                sides[side] = {"trial_id": trial_id, **run_facts(directory)}
            per_coin.append(
                {
                    "symbol": pair.symbol,
                    "off": sides["off"],
                    "on": sides["on"],
                    "on_minus_off_usd": float(str(sides["on"]["net_pnl_usd"]))
                    - float(str(sides["off"]["net_pnl_usd"])),
                    "identical": bool(np.array_equal(pair.base, pair.overlay)),
                    "sharpe_off": annualized_sharpe(pair.base),
                    "sharpe_on": annualized_sharpe(pair.overlay),
                    "uncapped": {
                        "trial_id": _required(raw, entry.trial_id, "uncapped"),
                        "net_per_unit": float(reference.base.sum()),
                        "sharpe": annualized_sharpe(reference.base),
                    },
                }
            )
        pooled, pooled_reference = acc.pool(pairs), acc.pool(references)
        times = pooled.close_times
        cell.update(
            {
                "status": COMPLETE,
                "coins": [p.symbol for p in pairs],
                "bars": int(times.shape[0]),
                "identical_coins": sum(1 for row in per_coin if row["identical"]),
                "per_coin": per_coin,
                "pooled": {
                    "off": _stats(pooled.base_series, times),
                    "on": _stats(pooled.overlay_series, times),
                    "uncapped": _stats(pooled_reference.base_series, pooled_reference.close_times),
                },
            }
        )
        if cell["subject"]:
            size = acc.line_3_size(pooled, None, reps=reps, seed=seed)
            cell["difference"] = {
                "on_minus_off": size["difference_1x"],
                "lower": size["lower_1x"],
                "upper": size["upper_1x"],
                "block_length": size["block_length"],
            }
        else:
            cell["difference"] = {"on_minus_off": acc.sharpe_difference(pooled.overlay_series, pooled.base_series)}
        cells.append(cell)
    post_hoc = manifest.get("post_hoc")
    return {"post_hoc": post_hoc if isinstance(post_hoc, str) and post_hoc else None, "cells": cells}


# --------------------------------------------------------------------------------------
# the tables
# --------------------------------------------------------------------------------------


def _usd(value: object) -> str:
    return f"{float(str(value)):+,.0f}"


def render(document: Mapping[str, Any]) -> str:
    """The tables of the measurement as Markdown (``s3_effect.md``)."""
    post_hoc = document.get("post_hoc")
    lines = [
        "# E-71: the effect of the opt-in S3 rule" + (" (post hoc)" if post_hoc else ""),
        "",
        "Source: `s3_effect.json` (`docs/e71/addendum_6_s3_effect.md`). Every run is at 1,000 USD on 2,000 USD under a",
        "risk file without a halt, at 1× costs, on the window given with its strategy. `off` is the leverage cap as it",
        "stands, `on` the same file with `leverage_counts_same_close_orders: true`, `uncapped` the Phase-1",
        "signal-level run (100,000 USD: the cap cannot bind). USD figures are net results on the 1,000 USD unit.",
    ]
    if post_hoc:
        lines += ["", f"**Post hoc** ({post_hoc}). Read as description; the interval below is printed and not read."]
    for cell in document["cells"]:
        window = cell["window"]
        lines += ["", f"## {cell['strategy']}/{cell['variant']}, {window['start'][:10]} to {window['end'][:10]}", ""]
        if cell["status"] != COMPLETE:
            lines.append(f"Incomplete: {', '.join(cell['missing_runs'])} did not complete.")
            continue
        lines += [
            "| coin | net off | net on | on − off | uncapped | reduced by the leverage limit, off → on "
            "| fills, off → on | max drawdown, off → on | final equity, off → on | identical |",
            "|---|---:|---:|---:|---:|---|---|---|---|---|",
        ]
        for row in cell["per_coin"]:
            off, on = row["off"], row["on"]
            lines.append(
                f"| {row['symbol']} | {_usd(off['net_pnl_usd'])} | {_usd(on['net_pnl_usd'])} "
                f"| {_usd(row['on_minus_off_usd'])} | {_usd(1000.0 * row['uncapped']['net_per_unit'])} "
                f"| {off['leverage_reductions']} → {on['leverage_reductions']} | {off['fills']} → {on['fills']} "
                f"| {float(off['max_drawdown_usd']):,.0f} → {float(on['max_drawdown_usd']):,.0f} "
                f"| {float(off['final_equity_usd']):,.0f} → {float(on['final_equity_usd']):,.0f} "
                f"| {'yes' if row['identical'] else 'no'} |"
            )
        pooled, difference = cell["pooled"], cell["difference"]
        lines += [
            "",
            f"Pooled over {len(cell['coins'])} coins, per unit of notional ({cell['identical_coins']} of them "
            "identical off and on):",
            "",
            "| | off | on | uncapped |",
            "|---|---:|---:|---:|",
            "| Sharpe | " + " | ".join(f"{pooled[k]['sharpe']:+.2f}" for k in ("off", "on", "uncapped")) + " |",
            "| net result, units | "
            + " | ".join(f"{pooled[k]['net_per_unit']:+.2f}" for k in ("off", "on", "uncapped"))
            + " |",
            "| max drawdown, units | "
            + " | ".join(f"{pooled[k]['max_drawdown_per_unit']:.2f}" for k in ("off", "on", "uncapped"))
            + " |",
            "",
        ]
        if "lower" in difference:
            note = "not read: post hoc" if post_hoc else "the one interval read"
            lines.append(
                f"Paired Sharpe difference on − off: {difference['on_minus_off']:+.2f} "
                f"[{difference['lower']:+.2f}, {difference['upper']:+.2f}] (95 %, {note})."
            )
        else:
            lines.append(f"Sharpe difference on − off: {difference['on_minus_off']:+.2f} (the control; no interval).")
    return "\n".join(lines) + "\n"


CSV_COLUMNS: Final[tuple[str, ...]] = (
    "strategy",
    "variant",
    "symbol",
    "identical",
    "on_minus_off_usd",
    "sharpe_off",
    "sharpe_on",
    "uncapped_net_per_unit",
    *(f"{side}_{key}" for side in ("off", "on") for key in ("net_pnl_usd", "final_equity_usd", "max_drawdown_usd")),
    *(f"{side}_{key}" for side in ("off", "on") for key in ("fills", "traded_notional_usd", "liquidations")),
    *(f"{side}_{column}" for side in ("off", "on") for column, _, _ in COUNTS),
)


def write(document: Mapping[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "s3_effect.json").write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (out_dir / "s3_effect.md").write_text(render(document), encoding="utf-8")
    with (out_dir / "s3_effect.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for cell in document["cells"]:
            for row in cell.get("per_coin", ()):
                flat = {
                    "strategy": cell["strategy"],
                    "variant": cell["variant"],
                    "uncapped_net_per_unit": row["uncapped"]["net_per_unit"],
                    **{k: v for k, v in row.items() if k not in ("off", "on", "uncapped")},
                }
                for side in ("off", "on"):
                    flat.update({f"{side}_{k}": v for k, v in row[side].items()})
                writer.writerow(flat)


def analyse(
    manifest_path: Path,
    *,
    artifacts_dir: Path,
    out_dir: Path,
    reps: int = DEFAULT_REPS,
    seed: int = DEFAULT_SEED,
    say: Callable[[str], None] = print,
) -> dict[str, object]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise S3EffectError(f"cannot read the manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise S3EffectError(f"{manifest_path}: expected an object")
    attempts = attempts_by_entry(read_log(artifacts_dir / LOG_NAME))
    document = measure(
        manifest, lambda trial_id: completed_run_dir(trial_id, attempts, artifacts_dir), reps=reps, seed=seed
    )
    write(document, out_dir)
    statuses: dict[str, int] = {}
    for cell in document["cells"]:  # type: ignore[attr-defined]
        statuses[str(cell["status"])] = statuses.get(str(cell["status"]), 0) + 1
        say(f"{cell['strategy']}/{cell['variant']}: {cell['status']}")
    return {"strategies": len(document["cells"]), "statuses": statuses}  # type: ignore[arg-type]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_s3_effect", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=MANIFEST)
    p.add_argument("--artifacts-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--reps", type=int, default=DEFAULT_REPS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = analyse(
            args.manifest, artifacts_dir=args.artifacts_dir.resolve(), out_dir=args.out, reps=args.reps, seed=args.seed
        )
    except (S3EffectError, Phase3Error, LauncherError, acc.AcceptanceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
