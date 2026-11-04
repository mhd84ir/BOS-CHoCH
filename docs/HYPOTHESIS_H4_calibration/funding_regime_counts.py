"""The funding regime of docs/HYPOTHESIS_H3.md §4.2 on one run's artifacts (2026-11-04: the H4 record).

Prints, for a run directory, where ``m_d`` was read from (``median_key``: carry's ``signal_per_day`` or the momentum
strategies' ``funding_per_day``), the number of decisions with an observation, the in-window counts per label, the bars
in force per label, the first labelled decision and the last decisions. Mechanics only; nothing here is evidence::

    python docs/HYPOTHESIS_H4_calibration/funding_regime_counts.py <run dir> [<run dir> ...]
"""

from __future__ import annotations

import sys
from pathlib import Path

from cts.analytics.artifacts import RunArtifacts
from cts.analytics.regimes import UNKNOWN, funding_regime
from cts.core.time import format_utc


def report(path: Path) -> str:
    run = RunArtifacts.load(path)
    fr = funding_regime(run)
    observed = [d for d in fr.decisions if d.universe_median_signal_per_day is not None]
    in_window = fr.in_window
    first = next((d for d in fr.decisions if d.label != UNKNOWN), None)
    lines = [
        f"## {run.trial_id} ({run.strategy_id}; {path})",
        f"median_key {fr.median_key}; trailing_days {fr.trailing_days}; min_observations {fr.min_observations}",
        f"decisions {len(fr.decisions)} (warm-up {len(fr.decisions) - len(in_window)}, in window {len(in_window)}); "
        f"with an observation m_d: {len(observed)}",
        f"in-window counts: {fr.counts()}",
        f"bars in force: {fr.to_dict()['bars_in_force']} of {run.bars} closes",
    ]
    if first is None:
        lines.append("first labelled decision: none (fewer than the minimum observations throughout)")
    else:
        lines.append(
            f"first labelled decision: {format_utc(first.decision_time_ms)} {first.label} "
            f"(trailing observations {first.trailing_observations}, m_d {first.universe_median_signal_per_day:.6g}, "
            f"trailing median {first.trailing_median:.6g})"
        )
    tail = [d for d in in_window if d.label != UNKNOWN][-5:]
    for d in tail:
        lines.append(
            f"  {format_utc(d.decision_time_ms)} {d.label} m_d {d.universe_median_signal_per_day:.6g} "
            f"trailing median {d.trailing_median:.6g} over {d.trailing_observations}"
        )
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    print("\n\n".join(report(Path(p)) for p in argv))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
