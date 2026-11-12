"""E-71: one run of a catalog strategy under an overlay (``docs/e71/addendum_1_phase3_candidates.md``)::

    .venv/bin/python scripts/experiments/e71_overlay_run.py --help

The command line of :mod:`cts.research.e71_overlay_run`, where everything is described and tested. The launcher
(``scripts/experiments/e71_run.py``) starts it for every entry of a manifest that names an overlay.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_overlay_run import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
