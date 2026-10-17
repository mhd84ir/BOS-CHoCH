"""Tear sheet rendering (plan task E-19): markdown and PNG from a synthetic run's artifacts."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import numpy as np

from cts.analytics.cost_sensitivity import CostPoint, evaluate_cost_sensitivity
from cts.analytics.run_analysis import analyze_path
from cts.analytics.tearsheet import render_markdown, write_tearsheet
from cts.validation.dsr import deflated_sharpe_ratio
from tests.harness_helpers import run_synthetic
from tests.synthetic import random_walk_bars


def test_tearsheet_markdown_and_png(tmp_path: Path) -> None:
    bars = random_walk_bars(500, seed=17, vol=0.006, volume=Decimal("5000"))
    bt, _ = run_synthetic(tmp_path, bars, trial_id="ts")
    analysis = analyze_path(bt.out_dir, reps=200, seed=1)
    assert analysis.sharpe_ci is not None and analysis.drawdown is not None and analysis.acf is not None
    assert analysis.metrics.bars == 500 and analysis.returns.shape == (500,) and analysis.gross_returns.shape == (500,)
    assert np.all(analysis.gross_returns.cumsum()[-1:] >= analysis.returns.cumsum()[-1:] - 1e-9)
    cost = evaluate_cost_sensitivity(
        {m: CostPoint(m, s) for m, s in zip((0.5, 1.0, 2.0, 3.0), (1.1, 1.0, 0.6, 0.1), strict=True)}
    )
    dsr = deflated_sharpe_ratio(analysis.returns, n_trials=12, var_trial_sharpes_period=1.0 / 8760)
    md_path, png_path = write_tearsheet(
        analysis, tmp_path / "out", title="synthetic H1a", cost=cost, dsr=dsr, extra_sections={"Notes": "hello"}
    )
    md = md_path.read_text()
    assert png_path.is_file() and png_path.stat().st_size > 10_000
    for heading in ("## Headline", "## Bootstrap intervals", "## Deflated Sharpe ratio", "## Cost sensitivity"):
        assert heading in md
    assert "## By direction" in md and "## By regime" in md and "## Autocorrelation diagnostic" in md
    assert "## By symbol" not in md and "## By strategy" not in md, "single symbol and strategy: no extra tables"
    assert "## Notes" in md and "hello" in md and f"![tear sheet]({png_path.name})" in md
    assert "| **reported** (" in md and "trials counted (registry, no exclusions) | 12 |" in md
    plain = render_markdown(analysis, title="x")
    assert "## Deflated Sharpe ratio" not in plain and "## Cost sensitivity" not in plain
    d = analysis.to_dict()
    assert d["trial_id"] == "ts" and d["metrics"]["bars"] == 500 and d["sharpe_ci"]["reps"] == 200


def test_analysis_without_bootstrap_on_a_flat_run(tmp_path: Path) -> None:
    bars = random_walk_bars(60, seed=3, volume=Decimal("5000"))
    bt, _ = run_synthetic(tmp_path, bars, strategy="flat", variant="default", trial_id="flat")
    analysis = analyze_path(bt.out_dir, bootstrap=False)
    assert analysis.sharpe_ci is None and analysis.drawdown is None and analysis.metrics.sharpe_naive == 0.0
    md, png = write_tearsheet(analysis, tmp_path / "out", title="flat")
    assert "_bootstrap not computed_" in md.read_text() and png.is_file()
