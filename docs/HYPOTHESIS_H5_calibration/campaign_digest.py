"""E-55: the values behind the kills of the burn-in campaign (``artifacts/experiments_h5/E*.json``), in one text section
of ``campaign_e55.txt``, so that every number docs/HYPOTHESIS_H5.md §8 and §12.2 quote is in a committed file. Mechanics
only.

Run from the repository root::

    .venv/bin/python docs/HYPOTHESIS_H5_calibration/campaign_digest.py artifacts/experiments_h5
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def results(root: Path, name: str) -> list[dict[str, Any]]:
    data = json.loads((root / f"{name}.json").read_text(encoding="utf-8"))
    rows = data["results"] if isinstance(data, dict) else data
    return [r for r in rows if isinstance(r, dict)]


def show(value: object, depth: int = 0) -> None:
    pad = "  " * depth
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, dict | list) and v and len(json.dumps(v, default=str)) > 150:
                print(f"{pad}{k}:")
                show(v, depth + 1)
            else:
                print(f"{pad}{k}: {json.dumps(v, default=str)}")
    elif isinstance(value, list):
        for item in value:
            print(f"{pad}- {json.dumps(item, default=str)}")
    else:
        print(f"{pad}{value}")


def main(argv: list[str]) -> int:
    root = Path(argv[0])
    for name in ("E1", "E2", "E3", "E8", "E9", "E0", "E4", "E5", "E6", "E7"):
        for r in results(root, name):
            print(f"\n### {r.get('id')} · {r.get('variant', '')} · {r.get('status')}")
            for reason in r.get("kill_reasons") or []:
                print(f"kill: {reason}")
            values = dict(r.get("values") or {})
            deflation = values.get("deflation")
            if isinstance(deflation, dict):  # the 47 ids of rule R2's V are in the gate report
                values["deflation"] = {k: v for k, v in deflation.items() if k != "variance_trial_ids"}
            show(values)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
