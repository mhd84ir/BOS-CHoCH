"""E-71 Phase 2: measure the effect of the defects that were found and not changed::

    .venv/bin/python scripts/experiments/e71_defect_effects.py --help

The command line of :mod:`cts.research.e71_defect_effects`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_defect_effects import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
