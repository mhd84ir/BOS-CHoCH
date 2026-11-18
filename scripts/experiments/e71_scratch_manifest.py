"""E-71: write what is kept of the scratch data before it is deleted::

    .venv/bin/python scripts/experiments/e71_scratch_manifest.py --help

The command line of :mod:`cts.research.e71_scratch`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_scratch import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
