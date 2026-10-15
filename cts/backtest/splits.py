"""Data splits with a locked test partition (plan task E-10, G.3; docs/HYPOTHESIS.md §6).

``config/splits.json`` fixes the UTC boundaries of the train, validation and
test partitions; they are contiguous, ordered and end-inclusive. The
validation split is the decision split; the test split is opened exactly
once, for exactly one configuration, by the rule pre-registered in
``docs/HYPOTHESIS.md``.

Two lock stages (plan E-10):

* **Stage ≤ 4** (now): any read that intersects the test split must pass
  ``unlock_test=True`` **and** ``docs/HYPOTHESIS.md`` must exist.
* **Stage 5** (prerequisite of E-23, before the test split is actually
  opened): additionally the SHA-256 of the committed ``docs/HYPOTHESIS.md``
  must equal the hash recorded at pre-registration
  (``config/preregistration.json``, later also the trial registry), and the
  test partition lives in ``data/silver_test/``. :func:`check_test_unlock`
  already implements the hash rule behind ``require_hash=True``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cts.core.time import format_utc, parse_utc

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_SPLITS_PATH: Final[Path] = ROOT / "config" / "splits.json"
DEFAULT_HYPOTHESIS_PATH: Final[Path] = ROOT / "docs" / "HYPOTHESIS.md"
DEFAULT_PREREGISTRATION_PATH: Final[Path] = ROOT / "config" / "preregistration.json"
SPLIT_NAMES: Final[tuple[str, str, str]] = ("train", "validation", "test")


class SplitsError(ValueError):
    """``config/splits.json`` is malformed or not contiguous."""


class LockedTestSplitError(PermissionError):
    """A read touched the test split without the pre-registered unlock conditions."""


@dataclass(frozen=True, slots=True)
class Split:
    name: str
    start_ms: int
    end_ms: int
    role: str = ""

    def __post_init__(self) -> None:
        if self.name not in SPLIT_NAMES:
            raise SplitsError(f"unknown split {self.name!r}")
        if self.end_ms <= self.start_ms:
            raise SplitsError(f"{self.name}: end must be after start")

    def contains(self, ts_ms: int) -> bool:
        return self.start_ms <= ts_ms <= self.end_ms

    def overlaps(self, start_ms: int, end_ms: int) -> bool:
        return start_ms <= self.end_ms and end_ms >= self.start_ms

    @property
    def start_utc(self) -> str:
        return format_utc(self.start_ms)

    @property
    def end_utc(self) -> str:
        return format_utc(self.end_ms)


@dataclass(frozen=True, slots=True)
class Splits:
    symbol: str
    interval: str
    train: Split
    validation: Split
    test: Split
    source_path: Path | None = None

    def __post_init__(self) -> None:
        if self.train.end_ms + 1 != self.validation.start_ms:
            raise SplitsError("train and validation must be contiguous (validation.start == train.end + 1 ms)")
        if self.validation.end_ms + 1 != self.test.start_ms:
            raise SplitsError("validation and test must be contiguous (test.start == validation.end + 1 ms)")

    @classmethod
    def load(cls, path: str | Path = DEFAULT_SPLITS_PATH) -> Splits:
        p = Path(path)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SplitsError(f"cannot read {p}: {exc}") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("splits"), dict):
            raise SplitsError(f"{p}: expected an object with a 'splits' mapping")
        parts: dict[str, Split] = {}
        for name in SPLIT_NAMES:
            spec = raw["splits"].get(name)
            if not isinstance(spec, dict) or "start" not in spec or "end" not in spec:
                raise SplitsError(f"{p}: split {name!r} needs 'start' and 'end'")
            parts[name] = Split(
                name, parse_utc(str(spec["start"])), parse_utc(str(spec["end"])), str(spec.get("role", ""))
            )
        return cls(
            symbol=str(raw.get("symbol", "")),
            interval=str(raw.get("interval", "")),
            train=parts["train"],
            validation=parts["validation"],
            test=parts["test"],
            source_path=p,
        )

    def get(self, name: str) -> Split:
        if name not in SPLIT_NAMES:
            raise SplitsError(f"unknown split {name!r}; one of {SPLIT_NAMES}")
        split: Split = getattr(self, name)
        return split

    @property
    def all(self) -> tuple[Split, Split, Split]:
        return self.train, self.validation, self.test

    def overlapping(self, start_ms: int, end_ms: int) -> tuple[str, ...]:
        return tuple(s.name for s in self.all if s.overlaps(start_ms, end_ms))

    def touches_test(self, start_ms: int, end_ms: int) -> bool:
        return self.test.overlaps(start_ms, end_ms)


# --------------------------------------------------------------------------------------
# pre-registration hash and the unlock rule
# --------------------------------------------------------------------------------------


def hypothesis_sha256(path: str | Path = DEFAULT_HYPOTHESIS_PATH) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def recorded_hypothesis_sha256(record_path: str | Path = DEFAULT_PREREGISTRATION_PATH) -> str:
    try:
        record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LockedTestSplitError(f"pre-registration record unreadable: {record_path}: {exc}") from exc
    digest = record.get("sha256") if isinstance(record, dict) else None
    if not isinstance(digest, str) or len(digest) != 64:
        raise LockedTestSplitError(f"pre-registration record {record_path} has no valid sha256")
    return digest.lower()


def check_test_unlock(
    unlock_test: bool,
    hypothesis_path: str | Path = DEFAULT_HYPOTHESIS_PATH,
    *,
    require_hash: bool = False,
    record_path: str | Path = DEFAULT_PREREGISTRATION_PATH,
) -> None:
    """Raise :class:`LockedTestSplitError` unless the test split may be read.

    Stage ≤ 4: ``unlock_test`` must be set and the hypothesis document must exist.
    Stage 5 (``require_hash=True``): the document's SHA-256 must also equal the recorded one.
    """
    if not unlock_test:
        raise LockedTestSplitError(
            "the test split is locked (plan E-10 / HYPOTHESIS.md §6): it is opened once, for one configuration; "
            "pass --unlock-test (unlock_test=True) deliberately"
        )
    hp = Path(hypothesis_path)
    if not hp.is_file():
        raise LockedTestSplitError(f"the test split cannot be unlocked without the pre-registration document {hp}")
    if require_hash:
        actual, expected = hypothesis_sha256(hp), recorded_hypothesis_sha256(record_path)
        if actual != expected:
            raise LockedTestSplitError(
                f"{hp} (sha256 {actual[:12]}…) differs from the pre-registered hash ({expected[:12]}…); "
                "the hypothesis document was edited after registration"
            )


__all__ = [
    "DEFAULT_HYPOTHESIS_PATH",
    "DEFAULT_PREREGISTRATION_PATH",
    "DEFAULT_SPLITS_PATH",
    "SPLIT_NAMES",
    "Split",
    "Splits",
    "SplitsError",
    "LockedTestSplitError",
    "check_test_unlock",
    "hypothesis_sha256",
    "recorded_hypothesis_sha256",
]
