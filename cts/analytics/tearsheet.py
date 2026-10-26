"""Tear sheet: markdown plus a PNG (plan task E-19; the per-run report of plan G.5).

Tables: headline metrics with the 8,760-period annualisation stated; the bootstrap intervals
(automatic block and the fixed 24- / 168-bar cross-checks, with the selected block length);
the max-drawdown distribution; trades; tails; the autocorrelation diagnostic to 7 days;
breakdowns by direction and by regime, and by symbol and by strategy when more than one
exists; the cost table and the deflated Sharpe ratio when the caller supplies them.

The PNG has the net and zero-cost equity curves, the drawdown, the hourly-return histogram
and the autocorrelation functions (returns and squared returns) to 168 lags.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from cts.analytics.cost_sensitivity import CostSensitivity, cost_table_markdown  # noqa: E402
from cts.analytics.run_analysis import RunAnalysis  # noqa: E402
from cts.analytics.stratified import stratification_markdown  # noqa: E402
from cts.core.time import format_utc  # noqa: E402
from cts.validation.dsr import DeflatedSharpe  # noqa: E402


def _f(value: object, spec: str = ".3f") -> str:
    if value is None:
        return "–"
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, int | float):
        return format(value, spec)
    return str(value)


def headline_table(a: RunAnalysis) -> str:
    m = a.metrics
    t = m.trades
    e = m.exposure
    tails = m.tails
    window = "–"
    if m.bars:
        window = f"{format_utc(int(a.run.close_times[0]))} → {format_utc(int(a.run.close_times[-1]))}"
    shares = (
        f"{_f(m.fees_share_of_gross, '.1%')} / {_f(m.slippage_share_of_gross, '.1%')} / "
        f"{_f(m.funding_share_of_gross, '.1%')}"
    )
    exposure_text = (
        f"{_f(e.exposure_fraction, '.1%')} ({_f(e.long_fraction, '.1%')} / {_f(e.short_fraction, '.1%')}) / "
        f"{_f(e.capital_utilization, '.1%')}"
    )
    worst = f"{_f(tails.worst_hour_return, '.2%')} / {_f(tails.worst_day_return, '.2%')} ({tails.worst_day})"
    funding_text = (
        f"{m.funding_settlements_in_position} / {m.funding_paying_settlements} ({_f(m.funding_paying_share, '.0%')})"
    )
    rows: Sequence[tuple[str, str]] = (
        ("bars (hours)", str(m.bars)),
        ("window", window),
        ("initial / final equity (USD)", f"{_f(m.initial_equity_usd, ',.2f')} / {_f(m.final_equity_usd, ',.2f')}"),
        ("net PnL (USD) / net return", f"{_f(m.net_pnl_usd, ',.2f')} / {_f(m.net_return, '.2%')}"),
        ("gross price PnL (USD) / gross return", f"{_f(m.gross_pnl_usd, ',.2f')} / {_f(m.gross_return, '.2%')}"),
        ("annualised return (geometric, 8,760 periods)", _f(m.annualized_return, ".2%")),
        ("Sharpe naive / Lo-adjusted (8,760 periods)", f"{_f(m.sharpe_naive)} / {_f(m.sharpe_lo)}"),
        ("gross (zero-cost) Sharpe", _f(m.gross_sharpe_naive)),
        ("Sortino / Calmar", f"{_f(m.sortino)} / {_f(m.calmar)}"),
        ("max drawdown (USD / fraction)", f"{_f(m.max_drawdown_usd, ',.2f')} / {_f(m.max_drawdown_fraction, '.2%')}"),
        (
            "fees / slippage / funding (USD)",
            f"{_f(m.fees_usd, ',.2f')} / {_f(m.slippage_usd, ',.2f')} / {_f(m.funding_usd, ',.2f')}",
        ),
        ("fees / slippage / funding as share of gross PnL", shares),
        ("closed trades (long / short)", f"{t.closed_trades} ({t.long_trades} / {t.short_trades})"),
        ("win rate / profit factor", f"{_f(t.win_rate, '.1%')} / {_f(t.profit_factor)}"),
        ("average win / average loss (USD)", f"{_f(t.average_win_usd, ',.2f')} / {_f(t.average_loss_usd, ',.2f')}"),
        (
            "expectancy per trade (USD / mean of per-trade ratios of notional / ratio of sums)",
            f"{_f(t.expectancy_usd, ',.2f')} / {_f(t.expectancy_fraction_of_notional, '.3%')} / "
            f"{_f(t.expectancy_ratio_of_sums, '.3%')}",
        ),
        ("average bars held", _f(t.average_bars_held, ".1f")),
        ("turnover (× initial equity) / per year", f"{_f(m.turnover, '.2f')} / {_f(m.turnover_per_year, '.2f')}"),
        ("exposure (long / short) / capital utilisation", exposure_text),
        ("worst hour / worst day", worst),
        ("1 % VaR / 1 % ES of hourly returns", f"{_f(tails.var_1pct, '.3%')} / {_f(tails.es_1pct, '.3%')}"),
        ("funding settlements in position / paying", funding_text),
        ("structure events / halted", f"{m.structure_events} / {m.halted}"),
    )
    out = ["| metric | value |", "|---|---|"]
    out.extend(f"| {k} | {v} |" for k, v in rows)
    return "\n".join(out)


def bootstrap_table(a: RunAnalysis) -> str:
    ci = a.sharpe_ci
    if ci is None:
        return "_bootstrap not computed_ (" + str(a.notes.get("bootstrap_skipped", "disabled")) + ")"
    auto = ci.automatic
    block_text = f"Politis–White {ci.block.automatic:.1f} → selected {ci.block.selected}, minimum {ci.block.minimum}"
    lines = [
        "| interval | block length | lower | upper | width |",
        "|---|---:|---:|---:|---:|",
        f"| automatic ({block_text}) | {auto.block_length} | {auto.lower:.3f} | {auto.upper:.3f} | {auto.width:.3f} |",
    ]
    for fx in ci.fixed:
        lines.append(f"| fixed | {fx.block_length} | {fx.lower:.3f} | {fx.upper:.3f} | {fx.width:.3f} |")
    rep = ci.reported
    lines.append(
        f"| **reported** ({ci.reported_from}) | {rep.block_length} | **{rep.lower:.3f}** | **{rep.upper:.3f}** | "
        f"{rep.width:.3f} |"
    )
    lines.append("")
    lines.append(
        f"Sharpe point estimate {ci.point_estimate:.3f}; {ci.reps} replications, seed {ci.seed}, "
        f"{ci.level:.0%} percentile intervals."
    )
    dd = a.drawdown
    if dd is not None:
        lines.append("")
        lines.append(
            f"Max-drawdown bootstrap (USD, block {dd.block_length}): observed {dd.observed_usd:,.2f}, "
            f"p50 {dd.p50_usd:,.2f}, **p95 {dd.p95_usd:,.2f}** ({dd.p95_fraction_of_capital:.1%} of capital), "
            f"p99 {dd.p99_usd:,.2f}."
        )
    return "\n".join(lines)


def acf_table(a: RunAnalysis) -> str:
    acf = a.acf
    if acf is None:
        return "_autocorrelation diagnostic not computed_"
    lags = [lag for lag in (1, 2, 4, 8, 24, 48, 168) if lag <= len(acf.lags)]
    lines = ["| lag | ACF returns | ACF squared returns |", "|---:|---:|---:|"]
    for lag in lags:
        r, r2 = acf.at(lag)
        lines.append(f"| {lag} | {r:+.3f} | {r2:+.3f} |")
    lines.append("")
    lines.append(
        f"Ljung–Box Q(24) = {acf.ljung_box_q_24:.1f}, Q(168) = {acf.ljung_box_q_168:.1f} on {acf.observations} returns."
    )
    return "\n".join(lines)


def dsr_table(d: DeflatedSharpe) -> str:
    verdict = "PASS" if d.passed else "FAIL"
    return "\n".join(
        [
            "| quantity | value |",
            "|---|---:|",
            f"| trials counted (registry, no exclusions) | {d.n_trials} |",
            f"| variance of trial Sharpes (per period) | {d.var_trial_sharpes_period:.3e} |",
            f"| expected max Sharpe of unskilled trials (annual) | {d.expected_max_sharpe_annual:.3f} |",
            f"| observed Sharpe (annual) | {d.sharpe_annual:.3f} |",
            f"| skew / kurtosis of hourly returns | {d.skew:.3f} / {d.kurtosis:.3f} |",
            f"| PSR vs 0 | {d.psr_vs_zero:.4f} |",
            f"| DSR | {d.dsr:.4f} |",
            f"| p-value (1 − DSR) vs threshold | {d.p_value:.4f} vs {d.threshold:g} → {verdict} |",
        ]
    )


def render_markdown(
    a: RunAnalysis,
    *,
    title: str,
    cost: CostSensitivity | None = None,
    dsr: DeflatedSharpe | None = None,
    extra_sections: Mapping[str, str] | None = None,
    png_name: str | None = None,
) -> str:
    header = (
        f"Trial `{a.trial_id}` · artifacts `{a.run.path}` · strategy `{a.run.strategy_id}` · "
        f"cost multiplier {a.run.cost_multiplier:g}×"
    )
    parts = [f"# Tear sheet — {title}", "", header, ""]
    parts += ["## Headline (hourly simple returns on equity, annualised with 8,760 periods)", "", headline_table(a), ""]
    parts += ["## Bootstrap intervals (stationary bootstrap, E-19 block rules)", "", bootstrap_table(a), ""]
    if dsr is not None:
        parts += ["## Deflated Sharpe ratio", "", dsr_table(dsr), ""]
    if cost is not None:
        parts += ["## Cost sensitivity", "", cost_table_markdown(cost), ""]
    parts += ["## By direction", "", stratification_markdown(a.strata["direction"]), ""]
    regime_md = stratification_markdown(a.strata["regime"])
    parts += ["## By regime (label in force at the previous close)", "", regime_md, ""]
    for dim in ("symbol", "strategy"):
        if len(a.strata[dim].strata) > 1:
            parts += [f"## By {dim}", "", stratification_markdown(a.strata[dim]), ""]
    parts += ["## Autocorrelation diagnostic (to 7 days)", "", acf_table(a), ""]
    for heading, body in (extra_sections or {}).items():
        parts += [f"## {heading}", "", body, ""]
    if png_name:
        parts += [f"![tear sheet]({png_name})", ""]
    return "\n".join(parts)


def render_png(a: RunAnalysis, path: Path, *, title: str) -> Path:
    run = a.run
    n = run.bars
    x = np.arange(n)
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    ax = axes[0, 0]
    if n:
        ax.plot(x, run.equity, label="net equity", lw=1.2)
        ax.plot(x, run.gross_equity, label="zero-cost equity (fees + slippage added back)", lw=1.0, alpha=0.8)
        ax.axhline(run.initial_equity_usd, color="grey", lw=0.8, ls="--")
    ax.set_title("Equity (USD)")
    ax.legend(loc="best", fontsize=8)
    ax = axes[0, 1]
    if n:
        eq = np.concatenate(([run.initial_equity_usd], run.equity))
        peaks = np.maximum.accumulate(eq)
        dd = ((peaks - eq) / peaks)[1:]
        ax.fill_between(x, -dd, 0, color="tab:red", alpha=0.5)
    ax.set_title("Drawdown (fraction of peak)")
    ax = axes[1, 0]
    if a.returns.size:
        ax.hist(a.returns, bins=80, color="tab:blue", alpha=0.8)
    ax.set_title("Hourly simple returns")
    ax = axes[1, 1]
    if a.acf is not None:
        lags = np.array(a.acf.lags)
        ax.bar(lags - 0.2, a.acf.returns_acf, width=0.4, label="returns")
        ax.bar(lags + 0.2, a.acf.squared_returns_acf, width=0.4, label="squared returns", alpha=0.7)
        band = 1.96 / math.sqrt(max(a.acf.observations, 1))
        ax.axhline(band, color="grey", lw=0.8, ls="--")
        ax.axhline(-band, color="grey", lw=0.8, ls="--")
        ax.legend(loc="best", fontsize=8)
    ax.set_title("Autocorrelation to 168 lags")
    fig.suptitle(f"{title} — {a.trial_id}")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def write_tearsheet(
    a: RunAnalysis,
    out_dir: Path,
    *,
    title: str,
    stem: str = "tearsheet",
    cost: CostSensitivity | None = None,
    dsr: DeflatedSharpe | None = None,
    extra_sections: Mapping[str, str] | None = None,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    png = render_png(a, out_dir / f"{stem}.png", title=title)
    md = out_dir / f"{stem}.md"
    md.write_text(
        render_markdown(a, title=title, cost=cost, dsr=dsr, extra_sections=extra_sections, png_name=png.name),
        encoding="utf-8",
    )
    return md, png


__all__ = [
    "acf_table",
    "bootstrap_table",
    "dsr_table",
    "headline_table",
    "render_markdown",
    "render_png",
    "write_tearsheet",
]
