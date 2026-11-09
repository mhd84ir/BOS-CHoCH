"""Where the suite runs what a decided family no longer admits (E-60, 2026-11-09).

Since E-60 the families whose record is decided (``config/family_decisions.json``: H1, H3 and H4, FAIL) register no
new trial that reads the validation split and never unlock the test split, whatever document a run is given; H2 and
H5 were refused before, by their documents' own status. Two lanes keep the tests that used those paths for their
mechanics, and neither weakens a real family's lock or edits a document; what each family refuses is pinned in
``tests/test_decided_families.py``.

**The undecided test family ``HX``.** A test whose subject is the mechanics and not the family (the CLI's plumbing, a
harness run on a validation-dated fixture, the ceiling, the single-opening marker, the hash rule) runs under ``HX``,
an id that names no family of the program: the family map resolves it to ``docs/HYPOTHESIS_HX.md``, which does not
exist, so nothing governs it, it has no ceiling and no decision. Where a test needs a governing document (a ceiling,
a frozen pre-registration that may unlock) it takes a copy of a frozen one under ``tmp_path`` that declares
``hypothesis_family: HX``, with its own record (:func:`undecided_family`).

**The campaign runner as it ran before the decisions.** The tests that reproduce a recorded dry run of a decision
window, or a refusal of the campaign's own guards on one, cannot move to another family: the record is H3's or H4's.
They pin the E-60 refusal first and then stub the runner's own pre-plan check
(:func:`runner_before_the_decisions`), as ``tests/test_campaign_guards.py`` already rebuilds the registry of the H4
freeze. Only that check is stubbed: a dry run and a refusal register nothing, and the harness's guard, which is what
refuses a trial, is never touched.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

import pytest

from cts.backtest.splits import (
    DEFAULT_HYPOTHESIS_PATH,
    STATUS_FROZEN,
    declared_family,
    document_status,
    family_decision,
    hypothesis_sha256,
)

#: an id of no family of the program: no document under ``docs/``, no record, no ceiling, no decision
UNDECIDED_ID = "HX"


def undecided_document(root: Path, source: Path = DEFAULT_HYPOTHESIS_PATH, *extra: tuple[str, str]) -> Path:
    """A copy of the frozen ``source`` that declares the test family: its §8.1 block (the ceiling, the thresholds,
    ``registered_utc``) with ``hypothesis_family: HX`` and each ``extra`` pair replaced once. Frozen, undecided, and
    governing only what a test hands it."""
    declared = declared_family(source)
    assert declared is not None, source
    text = source.read_text(encoding="utf-8")
    for old, new in ((f"hypothesis_family: {declared}\n", f"hypothesis_family: {UNDECIDED_ID}\n"), *extra):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    doc = root / f"HYPOTHESIS_{UNDECIDED_ID}.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(text, encoding="utf-8")
    assert document_status(doc) == STATUS_FROZEN and declared_family(doc) == UNDECIDED_ID
    assert family_decision(UNDECIDED_ID, doc) is None
    return doc


def undecided_record(document: Path) -> Path:
    """The pre-registration record of :func:`undecided_document`'s copy, next to it (the hash rule's other half)."""
    record = document.parent / f"preregistration_{UNDECIDED_ID.lower()}.json"
    payload = {"hypothesis_family": UNDECIDED_ID, "document": document.name, "sha256": hypothesis_sha256(document)}
    record.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return record


def undecided_family(root: Path, source: Path = DEFAULT_HYPOTHESIS_PATH, *extra: tuple[str, str]) -> tuple[Path, Path]:
    """``(document, record)`` of the test family under ``root``."""
    document = undecided_document(root, source, *extra)
    return document, undecided_record(document)


def runner_before_the_decisions(monkeypatch: pytest.MonkeyPatch, runner: ModuleType) -> None:
    """Stub the campaign runner's pre-plan check of the decided family (``runner.guard_decided_family``), so that a
    recorded dry run or a refusal of the campaign's own guards on a decision window can still be reproduced. Nothing
    else is stubbed: ``cts.backtest.splits.guard_family_may_register``, which both harnesses call before a trial is
    registered, refuses as it does everywhere."""
    assert callable(runner.guard_decided_family)
    monkeypatch.setattr(runner, "guard_decided_family", lambda *args, **kwargs: None)
