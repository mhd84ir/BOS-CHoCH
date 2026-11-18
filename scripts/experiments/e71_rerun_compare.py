"""E-71 Phase 4: compare the clean rerun with its originals, byte for byte::

    .venv/bin/python scripts/experiments/e71_rerun_compare.py --help

The command line of :mod:`cts.research.e71_rerun`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_rerun import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
