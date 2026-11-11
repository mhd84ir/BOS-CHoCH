"""E-71: evaluate the finished runs of a manifest and write the evidence tables (``docs/E71_PROTOCOL.md`` section 8)::

    .venv/bin/python scripts/experiments/e71_evaluate.py --help
    .venv/bin/python scripts/experiments/e71_evaluate.py --artifacts-dir A --registry R --out docs/e71/evidence/phase1

The command line of :mod:`cts.research.e71_evidence`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_evidence import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
