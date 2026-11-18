"""E-71 Phase 3: apply the acceptance rule of ``docs/E71_PROTOCOL.md`` section 11.2 to every per-coin overlay::

    .venv/bin/python scripts/experiments/e71_phase3.py --help

The command line of :mod:`cts.research.e71_phase3`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_phase3 import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
