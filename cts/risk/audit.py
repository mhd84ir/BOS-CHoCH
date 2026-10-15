"""Append-only JSONL audit trail of every risk decision (plan task E-15, H.6).

One line per ``RiskEngine.evaluate`` call (intent, decision, reasons, limit
snapshot, portfolio state, session id, git SHA) and one per risk action taken
on a bar. The file is only ever opened for appending; there is no API that
truncates or rewrites it. ``rotate_daily=True`` (paper/live) appends to
``<stem>-<UTC date>.jsonl`` by wall-clock day; backtests keep one file per run.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from typing import IO


def _default(obj: object) -> object:
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, tuple | set | frozenset):
        return list(obj)
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"not JSON serialisable: {type(obj).__name__}")


def to_json_line(record: Mapping[str, object]) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), default=_default, allow_nan=False)


class AuditLog:
    def __init__(self, path: str | Path, *, rotate_daily: bool = False) -> None:
        self.base_path = Path(path)
        self.rotate_daily = rotate_daily
        self.base_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle: IO[str] | None = None
        self._handle_path: Path | None = None
        self._written = 0

    @property
    def written(self) -> int:
        return self._written

    def _target_path(self) -> Path:
        if not self.rotate_daily:
            return self.base_path
        day = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
        return self.base_path.with_name(f"{self.base_path.stem}-{day}{self.base_path.suffix or '.jsonl'}")

    def append(self, record: Mapping[str, object]) -> None:
        line = to_json_line(record)
        target = self._target_path()
        if self._handle is None or self._handle_path != target:
            self.close()
            self._handle = target.open("a", encoding="utf-8")
            self._handle_path = target
        self._handle.write(line + "\n")
        self._handle.flush()
        self._written += 1

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
            self._handle_path = None

    def __enter__(self) -> AuditLog:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @staticmethod
    def read(path: str | Path) -> Iterator[dict[str, object]]:
        with Path(path).open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    loaded = json.loads(line)
                    assert isinstance(loaded, dict)
                    yield loaded


__all__ = ["AuditLog", "to_json_line"]
