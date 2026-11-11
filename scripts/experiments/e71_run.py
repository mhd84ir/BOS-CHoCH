"""E-71: run the entries of a committed run manifest, one process at a time (``docs/E71_PROTOCOL.md`` section 9.1)::

    .venv/bin/python scripts/experiments/e71_run.py --help
    .venv/bin/python scripts/experiments/e71_run.py --dry-run --data-dir D --registry R --artifacts-dir A

The command line of :mod:`cts.research.e71_launcher`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_launcher import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
