"""E-71 Phase 4: the one reading of the holdout (``docs/E71_PROTOCOL.md`` section 12.1)::

    .venv/bin/python scripts/experiments/e71_holdout.py --help

The command line of :mod:`cts.research.e71_holdout`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_holdout import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
