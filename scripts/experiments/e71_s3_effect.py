"""E-71: the measured effect of the opt-in S3 rule (``docs/e71/addendum_6_s3_effect.md``)::

    .venv/bin/python scripts/experiments/e71_s3_effect.py --help

The command line of :mod:`cts.research.e71_s3_effect`, where everything is described and tested.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cts.research.e71_s3_effect import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
