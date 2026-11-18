"""E-71 Phase 5: render the tables of ``docs/E71_REPORT.md`` from the committed evidence files::

    .venv/bin/python scripts/experiments/e71_report_tables.py --help

The command line of :mod:`cts.research.e71_report`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_report import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
