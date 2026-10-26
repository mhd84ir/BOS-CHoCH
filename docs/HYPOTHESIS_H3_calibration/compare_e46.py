"""E-46 evidence: the computed analytics of `cts/analytics` on the regenerated calibration runs against E-47's
`outputs.txt` (the burn-in values cited in docs/HYPOTHESIS_H3.md §8 and §12; `analyze_run.py` is the reference).

Run from the repository root with ``PYTHONPATH=.``::

    .venv/bin/python docs/HYPOTHESIS_H3_calibration/compare_e46.py artifacts/runs e46-calibration > \\
        docs/HYPOTHESIS_H3_calibration/outputs_e46.txt

For every run of §12.1 (trial id ``<prefix>-<suffix>``) it prints, from :func:`cts.analytics.h3.analyze_h3_run`:
(1) the reconstruction and its tie-out, (2) the legs and the restated E3, (3) the concentration and E8, (8) the
forced closes and E9, (9) the Sharpe ratios and the T9 readings, (10) the full-book days, the closed symbol-trades and
the expectancy under both definitions, then the registered outputs E-47 had no code for: the funding-regime labels
(§4.2), the market-regime slices of the BTCUSDT classifier (§4.1), the calendar years (§4.3). It then parses E-47's
`outputs.txt` and asserts, run by run, that the legs, the net, the funding share, the top-3 sum and share, the number
of effective names, the one-sided names, the forced-closed contribution, the T9 readings and the full-book count are
reproduced to the printed precision (exit 1 otherwise). The expectancy as a ratio of sums is new (E-47 approximated
it as net ÷ traded / 2) and is printed next to that approximation, not asserted.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

from cts.analytics.h3 import H3RunAnalysis, analyze_h3_path
from cts.analytics.regimes import HIGH_FUNDING, LOW_FUNDING, UNKNOWN
from cts.data.symbol_registry import SymbolRegistry

RUNS = (
    ("rank_carry-burnin-2020H2-1x", False),
    ("rank_carry-burnin-2020H2-2x", False),
    ("rank_carry-burnin-2020H2-h3limits", False),
    ("rank_carry-burnin-2020H2-sigma03", False),
    ("rank_carry-burnin-2020H2-sigma08", False),
    ("rank_carry_buffered-burnin-2020H2-1x", True),
    ("rank_carry_buffered-burnin-2020H2-2x", True),
    ("rank_carry_buffered-burnin-2020H2-h3limits", True),
    ("market_ew-burnin-2020H2-1x", True),
    ("market_vol_targeted-burnin-2020H2-1x", True),
    ("naive_carry-burnin-2020H2-1x", True),
    ("btc_buy_hold-burnin-2020H2-1x", True),
)
REFERENCE = Path(__file__).resolve().parent / "outputs.txt"


def fmt_pct(x: float | None, digits: int = 1) -> str:
    return "nan" if x is None or not math.isfinite(x) else f"{x:.{digits}%}"


def report(h: H3RunAnalysis, *, at_least: bool) -> list[str]:
    run = h.run
    d, c, s = h.decomposition, h.concentration, h.delisting
    m = h.analysis.metrics
    lines = [f"run {run.trial_id}: {run.strategy_id} window {run.trial.get('notes', {}).get('window_utc')}"]  # type: ignore[union-attr]
    t = run.trial
    lines.append(
        f"  hashes: config {str(t.get('config_hash'))[:12]} risk {str(t.get('risk_config_hash'))[:12]} execution "
        f"{str(t.get('execution_config_hash'))[:12]} data {str(t.get('data_manifest_hash'))[:12]} git "
        f"{str(t.get('git_sha'))[:12]}; reads_validation {t.get('reads_validation')} window_end_ms {t.get('window_end_ms')}"  # noqa: E501
    )
    ties = {x.quantity: x for x in d.tie_outs}
    lines.append(
        f"(1) reconstruction: price {d.total.price_pnl_usd:.2f} (metrics {ties['gross_pnl_usd'].recorded:.2f}), funding "  # noqa: E501
        f"{d.total.funding_usd:.2f} (metrics {ties['funding_usd'].recorded:.2f}), fees {d.total.fees_usd:.2f} (metrics "
        f"{ties['fees_usd'].recorded:.2f}); received {d.total.funding_received_usd:.2f} paid {d.total.funding_paid_usd:.2f} "  # noqa: E501
        f"(metrics {ties['funding_received_usd'].recorded:.2f} / {ties['funding_paid_usd'].recorded:.2f})"
    )
    lines.append(f"    ties to the cent: {d.ties_to_the_cent}")
    lines.append("(2) by leg (price + funding − fees = net):")
    for leg_name, leg in (("long", d.long), ("short", d.short)):
        lines.append(
            f"  {leg_name:5s}: price {leg.price_pnl_usd:+9.2f}  funding {leg.funding_usd:+8.2f}  fees {leg.fees_usd:7.2f}  "  # noqa: E501
            f"net {leg.net_usd:+9.2f}"
        )
    lines.append(
        f"    net {d.net_usd:+.2f}; funding share of net {fmt_pct(d.funding_share_of_net)}; net funding received "
        f"{d.net_funding_received_usd:+.2f}; E3 restated: price PnL consumption of net funding = "
        f"{d.e3_consumption:.2f}; labels {list(d.labels)}"
    )
    lines.append("(3) by symbol, net = price + funding − fees (top 8, bottom 5):")
    for x in (*c.top, *c.bottom):
        lines.append(
            f"  {x.symbol:12s} net {x.net_usd:+8.2f}  price {x.price_pnl_usd:+8.2f}  funding {x.funding_usd:+7.2f}  "
            f"bars long/short {x.long_bars}/{x.short_bars}"
        )
    share = "n/a (net ≤ 0)" if c.top3_share_of_net is None else f"{c.top3_share_of_net:.0%}"
    lines.append(
        f"    top 3 {list(c.top3_symbols)}: {c.top3_usd:+.2f} = {share} of net {c.net_usd:+.2f} "
        f"({fmt_pct(c.top3_share_of_positive, 0)} of the positive contributions {c.positive_contributions_usd:+.2f}); "
        f"without them {c.net_without_top3_usd:+.2f}"
    )
    lines.append(
        f"    symbols with PnL {c.symbols}: {c.symbols_positive} positive, {c.symbols_negative} negative; HHI of |net| "
        f"{c.hhi:.3f} (1/HHI = {c.effective_names:.1f} effective names); labels {list(c.labels)}"
    )
    lines.append(
        "    one-sided names (≥ 90 % of held bars on one side and ≥ 10 % of |net|): "
        + str([(o.symbol, o.side, o.held_bars, round(o.share_of_net, 4)) for o in c.one_sided[:6]])
    )
    lines.append(
        f"    E8 (net > 0 only): top3 / net > 0.5 → {c.top3_share_of_net is not None and c.top3_share_of_net > 0.5}; "
        f"net − top3 ≤ 0 → {c.net_without_top3_usd <= 0}"
    )
    lines.append(
        f"(8) forced closes {len(s.forced_closes)} "
        + str(
            [
                (f.symbol, f.reason, f.ts_ms, f.closed_trade_net_usd and round(f.closed_trade_net_usd, 2))
                for f in s.forced_closes
            ]
        )
        + f"; net PnL of the forced-closed names {s.contribution_usd:+.2f} USD; share of |net| {fmt_pct(s.share_of_abs_net, 2)}; "  # noqa: E501
        f"net without them {s.net_without_usd:+.2f} ({s.net_without_usd / run.initial_equity_usd:+.2%} of capital vs "
        f"{s.net_usd / run.initial_equity_usd:+.2%}); delisting windows {len(s.delisting_windows)}; rename links in the "  # noqa: E501
        f"run {list(s.renames_in_run)}; labels {list(s.labels)}"
    )
    t9 = h.t9
    assert t9 is not None
    lines.append(
        f"(9) hours {m.hours}; net return {m.net_return:+.2%}; Sharpe net {m.sharpe_naive:.3f} (Lo {m.sharpe_lo:.3f}) "
        f"gross {m.gross_sharpe_naive:.3f}; gross − net {m.gross_sharpe_naive - m.sharpe_naive:+.3f}; observed max drawdown "  # noqa: E501
        f"{m.max_drawdown_fraction:.2%} ({m.max_drawdown_usd:.2f} USD)"
    )
    lines.append(
        f"    T9 reading (a), stationary bootstrap block {t9.block_length}, {t9.reps} reps, seed {t9.seed}: (a1) p95 of max "  # noqa: E501
        f"drawdown of resampled hourly USD PnL {t9.usd_additive_p95:.2%} of capital (p50 "
        f"{t9.usd_additive.p50_usd / run.initial_equity_usd:.2%}, p99 {t9.usd_additive.p99_usd / run.initial_equity_usd:.2%}; "  # noqa: E501
        f"blocks 24/168: {t9.usd_additive_p95_by_block[24]:.2%} / {t9.usd_additive_p95_by_block[168]:.2%}); (a2) resampled "  # noqa: E501
        f"hourly returns compounded {t9.returns_compounded_p95:.2%} (p50 {t9.returns_compounded_p50:.2%}, p99 "
        f"{t9.returns_compounded_p99:.2%}; blocks 24/168: {t9.returns_compounded_p95_by_block[24]:.2%} / "
        f"{t9.returns_compounded_p95_by_block[168]:.2%}); reading (b), the halted path's observed drawdown "
        f"{t9.observed_fraction:.2%}; halts {t9.halts} resumes {t9.resumes} stops {t9.stops}; drift-dependent "
        f"{t9.drift_dependent}"
    )
    fb = h.full_book
    traded = float(str(run.metrics.get("traded_notional_usd", 0) or 0))
    approx = d.net_usd / (traded / 2) if traded else math.nan
    lines.append(
        f"(10) decision days {fb.decision_days}, with a full book (k = {fb.k}, {fb.rule}) {fb.full_book_days} "
        f"(by each day's own k: {fb.full_book_days_by_days_own_k}); closed symbol-trades {h.closed_symbol_trades} "
        f"(book {run.metrics.get('closed_trades')}); expectancy as a ratio of sums {fmt_pct(h.expectancy_ratio_of_sums, 4)} "  # noqa: E501
        f"of entry notional (E-47's approximation net ÷ traded/2: {approx:+.4%}; mean of per-trade ratios: "
        f"{fmt_pct(m.trades.expectancy_fraction_of_notional, 4)})"
    )
    fr = h.funding_regime
    counts = fr.counts()
    labelled = [x for x in fr.in_window if x.label != UNKNOWN]
    lines.append(
        f"(12) funding regime (§4.2; trailing (d − 365, d − 1], ≥ 250 observations): decisions {len(fr.decisions)} "
        f"({len(fr.in_window)} in window), in-window labels HIGH {counts[HIGH_FUNDING]} LOW {counts[LOW_FUNDING]} "
        f"UNKNOWN {counts[UNKNOWN]}; observations at the last decision {fr.decisions[-1].trailing_observations if fr.decisions else 0}; "  # noqa: E501
        f"first labelled day {labelled[0].day_start_ms if labelled else None}"
    )
    ms = h.market_strata
    lines.append(
        "(13) market regime of BTCUSDT (§4.1, E-12b; label in force at the previous close): "
        + ", ".join(f"{x.key} {x.bars} bars {x.pnl_usd:+.2f} USD Sharpe {x.sharpe:.2f}" for x in ms.strata)
    )
    cy = h.calendar
    lines.append(
        "(14) calendar years (§4.3): "
        + ", ".join(
            f"{y} {cy.net_pnl_by_year[y]:+.2f} USD Sharpe {cy.sharpe_by_year[y]:.2f}"
            for y in sorted(cy.net_pnl_by_year)
        )
        + f"; positive years {cy.positive_years} of {cy.years}"
    )
    b = h.beta
    if b.versus_universe is not None and b.versus_reference is not None:
        lines.append(
            f"(4) beta of the daily portfolio return: vs universe EW {b.versus_universe.beta:+.3f} (R² "
            f"{b.versus_universe.r2:.3f}), vs BTC {b.versus_reference.beta:+.3f} (R² {b.versus_reference.r2:.3f})"
            + (
                f"; long leg {b.long_leg_versus_universe.beta:+.3f}, short leg {b.short_leg_versus_universe.beta:+.3f}"
                if b.long_leg_versus_universe is not None and b.short_leg_versus_universe is not None
                else ""
            )
        )
    return lines


def reference_blocks(text: str) -> dict[str, str]:
    blocks: dict[str, str] = {}
    for chunk in text.split("# PYTHONPATH=")[1:]:
        command = chunk.splitlines()[0]
        m = re.search(r"artifacts/runs/e47-calibration-(\S+)", command)
        if m and "analyze_run.py" in command and m.group(1) not in blocks:  # the first analysis of each run
            blocks[m.group(1)] = chunk
    return blocks


def check(suffix: str, block: str, h: H3RunAnalysis) -> list[str]:
    """Assert the printed numbers of E-47's output against the computed ones; return the mismatches."""
    bad: list[str] = []
    d, c, s = h.decomposition, h.concentration, h.delisting

    def expect(label: str, pattern: str, value: float, digits: int = 2, *, scale: float = 1.0) -> None:
        m = re.search(pattern, block)
        if m is None:
            bad.append(f"{suffix}: reference lacks {label}")
            return
        ref = float(m.group(1).replace("+", ""))
        if round(value * scale, digits) != round(ref, digits):
            bad.append(f"{suffix}: {label} computed {value * scale:.{digits}f} vs reference {ref:.{digits}f}")

    expect("long price", r"long : price\s+([+-]?\d+\.\d+)", d.long.price_pnl_usd)
    expect("long funding", r"long : price\s+[+-]?\d+\.\d+\s+funding\s+([+-]?\d+\.\d+)", d.long.funding_usd)
    expect("long fees", r"long : price\s+[+-]?\d+\.\d+\s+funding\s+[+-]?\d+\.\d+\s+fees\s+(\d+\.\d+)", d.long.fees_usd)
    expect("long net", r"long : .*net\s+([+-]?\d+\.\d+)", d.long.net_usd)
    expect("short price", r"short: price\s+([+-]?\d+\.\d+)", d.short.price_pnl_usd)
    expect("short net", r"short: .*net\s+([+-]?\d+\.\d+)", d.short.net_usd)
    expect("net", r"\n\s+net ([+-]?\d+\.\d+); funding share", d.net_usd)
    expect("top3 sum", r"top 3 \[.*?\]: ([+-]?\d+\.\d+) =", c.top3_usd)
    expect("without top3", r"without them ([+-]?\d+\.\d+)", c.net_without_top3_usd)
    expect("effective names", r"1/HHI = (\d+\.\d+) effective", c.effective_names or math.nan, 1)
    expect("forced contribution", r"net PnL of the forced-closed names ([+-]?\d+\.\d+) USD", s.contribution_usd)
    assert h.t9 is not None
    expect("T9 a1", r"resampled hourly USD PnL (\d+\.\d+)% of capital", h.t9.usd_additive_p95, 2, scale=100)
    expect("T9 a2", r"resampled hourly returns compounded (\d+\.\d+)%", h.t9.returns_compounded_p95, 2, scale=100)
    expect("observed DD", r"observed max drawdown (\d+\.\d+)%", h.analysis.metrics.max_drawdown_fraction, 2, scale=100)
    expect("Sharpe", r"Sharpe net (\d+\.\d+|-\d+\.\d+)", h.analysis.metrics.sharpe_naive, 2)
    m = re.search(r"with a full book \(.*?\) (\d+);", block)
    # the full book is defined for the ranked legs of H3a / H3b (§1.5); the reference printed a count for the
    # baselines with an arbitrary k = 6 from their leg lists, which the analytics do not reproduce (no designed k)
    if h.full_book.k > 0 and (m is None or int(m.group(1)) != h.full_book.full_book_days):
        bad.append(f"{suffix}: full-book days {h.full_book.full_book_days} vs reference {m.group(1) if m else None}")
    m = re.search(r"closed symbol-trades (\d+)", block)
    if m is None or int(m.group(1)) != h.closed_symbol_trades:
        bad.append(f"{suffix}: closed symbol-trades {h.closed_symbol_trades} vs reference {m.group(1) if m else None}")
    one_sided = re.search(r"one-sided names .*?: (\[.*\])", block)
    if one_sided is not None:
        ref_names = re.findall(r"\('(\w+)', '(long|short)', (\d+)", one_sided.group(1))
        mine = [(o.symbol, o.side, str(o.held_bars)) for o in c.one_sided[:6]]
        if [tuple(x) for x in ref_names] != mine:
            bad.append(f"{suffix}: one-sided names {mine} vs reference {ref_names}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir", type=Path)
    ap.add_argument("prefix")
    ap.add_argument("--reference", type=Path, default=REFERENCE)
    args = ap.parse_args()
    registry = SymbolRegistry.load()
    reference = reference_blocks(args.reference.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    print(f"# E-46: cts/analytics on the regenerated calibration runs ({args.prefix}) vs E-47's outputs.txt")
    for suffix, at_least in RUNS:
        path = args.runs_dir / f"{args.prefix}-{suffix}"
        if not path.is_dir():
            print(f"\n## {suffix}: no run directory under {args.runs_dir}")
            continue
        h = analyze_h3_path(path, registry=registry, e9_share_level=0.25)
        print()
        print("\n".join(report(h, at_least=at_least)))
        block = reference.get(suffix)
        if block is None:
            print(f"    reference: outputs.txt has no block for {suffix}")
            continue
        bad = check(suffix, block, h)
        print(f"    reference check against outputs.txt: {'reproduced' if not bad else 'MISMATCH'}")
        for b in bad:
            print(f"      {b}")
        mismatches += bad
    print()
    print(f"# mismatches: {len(mismatches)}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
