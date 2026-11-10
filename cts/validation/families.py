"""Which pre-registration document and record govern a hypothesis family (task E-47; docs/BACKTEST_PROTOCOL.md §5).

The convention is a fixed map from the family id to its files, so that a run never has to name its own
governing document (and cannot name the wrong one):

* family ``H1`` → ``docs/HYPOTHESIS.md`` and ``config/preregistration.json`` (the frozen originals, unchanged);
* every other family ``<F>`` → ``docs/HYPOTHESIS_<F>.md`` and ``config/preregistration_<f>.json`` (lower-case
  file name), for example ``H3`` → ``docs/HYPOTHESIS_H3.md`` / ``config/preregistration_h3.json``.

The **family** of a hypothesis id is its part before the first ``-``: the development id ``H3-dev`` (train-only
runs made while the family's document is a draft) is governed by the H3 document exactly as ``H3`` is, so its
ceiling is H3's (the registry still counts per id, HYPOTHESIS.md §9). A family whose document does not exist has
no ceiling and cannot unlock the test split; a family whose document is a draft (``registered_utc`` not set,
:attr:`~cts.validation.hypothesis_doc.Preregistered.is_frozen` false) has a ceiling but cannot unlock the test
split either (:func:`cts.backtest.splits.check_test_unlock`). Neither registers a trial that reads the validation
split: the draft since E-47, the family without a document since E-61
(:func:`cts.backtest.splits.guard_family_may_register`), so an id that this map resolves to no file is good for
train-only runs alone. Since E-62 "frozen" is the parser's word as well as the text's: a file the map resolves to
whose §8.1 block reads as frozen and does not parse as the family's pre-registration registers no validation read
and unlocks nothing (:func:`cts.validation.hypothesis_doc.preregistration_refusal`).

The map says which document governs; it does not say whether the family may still register. A family whose record
is decided (``config/family_decisions.json``, task E-60) keeps its document, its record and its ceiling here, and
:func:`cts.backtest.splits.guard_decided_family` refuses its new validation-reading trials by the same family id.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, DEFAULT_PREREGISTRATION_PATH, ROOT

H1: Final[str] = "H1"


def family_of(hypothesis_id: str) -> str:
    """``H3-dev`` → ``H3``; ``H1`` → ``H1``. Empty or whitespace ids are refused."""
    family = hypothesis_id.strip().split("-", 1)[0]
    if not family:
        raise ValueError(f"hypothesis id {hypothesis_id!r} names no family")
    return family


def hypothesis_document_for(hypothesis_id: str, root: Path = ROOT) -> Path:
    """The document that governs ``hypothesis_id`` (it may not exist yet: the caller decides what that means)."""
    family = family_of(hypothesis_id)
    if family == H1:
        return DEFAULT_HYPOTHESIS_PATH if root == ROOT else root / "docs" / "HYPOTHESIS.md"
    return root / "docs" / f"HYPOTHESIS_{family}.md"


def preregistration_record_for(hypothesis_id: str, root: Path = ROOT) -> Path:
    """The pre-registration record (document hash) of the family; written at the freeze, absent for a draft."""
    family = family_of(hypothesis_id)
    if family == H1:
        return DEFAULT_PREREGISTRATION_PATH if root == ROOT else root / "config" / "preregistration.json"
    return root / "config" / f"preregistration_{family.lower()}.json"


@dataclass(frozen=True, slots=True)
class GoverningPaths:
    family: str
    document: Path
    record: Path


def governing_paths(hypothesis_id: str, root: Path = ROOT) -> GoverningPaths:
    return GoverningPaths(
        family=family_of(hypothesis_id),
        document=hypothesis_document_for(hypothesis_id, root),
        record=preregistration_record_for(hypothesis_id, root),
    )


__all__ = [
    "H1",
    "GoverningPaths",
    "family_of",
    "governing_paths",
    "hypothesis_document_for",
    "preregistration_record_for",
]
