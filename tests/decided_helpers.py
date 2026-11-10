"""Where the suite runs what a decided family no longer admits (E-60, 2026-11-09).

Since E-60 the families whose record is decided (``config/family_decisions.json``: H1, H3 and H4, FAIL) register no
new trial that reads the validation split and never unlock the test split, whatever document a run is given; H2 and
H5 were refused before, by their documents' own status. Two lanes keep the tests that used those paths for their
mechanics, and neither weakens a real family's lock or edits a document; what each family refuses is pinned in
``tests/test_decided_families.py``.

**The undecided test family ``HX``.** A test whose subject is the mechanics and not the family (the CLI's plumbing, a
harness run on a validation-dated fixture, the ceiling, the single-opening marker, the hash rule) runs under ``HX``,
an id that names no family of the program: the family map resolves it to ``docs/HYPOTHESIS_HX.md``, which does not
exist, so it has no document, no ceiling and no decision. **Since E-61 (2026-11-09) the bare id is no lane for a
validation read**: a trial whose window reads the validation split is registered only under a frozen governing
document, so ``HX`` with no document is refused such a trial as a draft is (``UnfrozenPreregistrationError``;
``tests/test_validation_needs_a_frozen_document.py``), and it remains a lane for train-only runs alone. A test that
needs a validation read, a ceiling or a frozen pre-registration that may unlock takes a copy of a frozen document
under ``tmp_path`` that declares ``hypothesis_family: HX``, with its own record (:func:`undecided_family`), and hands
it to the harness (``hypothesis_path``). Where the document cannot be handed over, because the code under test
resolves it from the id (the CLI, H1's campaign class), the test makes the family map resolve ``HX`` to that copy
(:func:`govern_undecided_family`, the ``hx_governed`` fixture of ``tests/conftest.py``): what the map would return
had a family ``HX`` been written and frozen under ``docs/``. Only the map's answer for the test family is replaced;
the guard is the code's own and judges the copy as it judges any document. **Since E-62 (2026-11-10) the copy must
be one the parser accepts**, which a copy of a real frozen document is, and a test that unlocks the test split hands
over the copy's own record with it (``record_path`` / ``preregistration_path``): the default record is H1's, and a
record of another family than the document's is refused (``tests/test_frozen_means_parsed.py``).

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
    ROOT,
    STATUS_FROZEN,
    declared_family,
    document_status,
    family_decision,
    hypothesis_sha256,
)
from cts.validation import families, hypothesis_doc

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


def govern_undecided_family(
    monkeypatch: pytest.MonkeyPatch, root: Path, source: Path = DEFAULT_HYPOTHESIS_PATH, *extra: tuple[str, str]
) -> tuple[Path, Path]:
    """Make the family map resolve the test family to :func:`undecided_family`'s frozen copy under ``root``, and
    return ``(document, record)``: for code that takes the governing document from the hypothesis id and offers no
    way to hand one over (``python -m cts.backtest``, ``cts.research.experiments.Campaign``).

    Since E-61 a validation read needs a frozen governing document, and ``docs/HYPOTHESIS_HX.md`` does not exist
    (nor may a test write it). The map's two lookups are replaced for ids of family ``HX`` alone (``HX``,
    ``HX-dev``), through ``cts.validation.families.governing_paths`` and the ceiling's default; every other id
    resolves as it always does, and no guard is stubbed.
    """
    document, record = undecided_family(root, source, *extra)
    document_for, record_for = families.hypothesis_document_for, families.preregistration_record_for

    def hypothesis_document_for(hypothesis_id: str, root: Path = ROOT) -> Path:
        return document if families.family_of(hypothesis_id) == UNDECIDED_ID else document_for(hypothesis_id, root)

    def preregistration_record_for(hypothesis_id: str, root: Path = ROOT) -> Path:
        return record if families.family_of(hypothesis_id) == UNDECIDED_ID else record_for(hypothesis_id, root)

    monkeypatch.setattr(families, "hypothesis_document_for", hypothesis_document_for)
    monkeypatch.setattr(families, "preregistration_record_for", preregistration_record_for)
    monkeypatch.setattr(hypothesis_doc, "hypothesis_document_for", hypothesis_document_for)
    governing = families.governing_paths(UNDECIDED_ID)
    assert (governing.family, governing.document, governing.record) == (UNDECIDED_ID, document, record)
    assert families.governing_paths("H3-dev").document == ROOT / "docs" / "HYPOTHESIS_H3.md", "no other id moves"
    return document, record


def runner_before_the_decisions(monkeypatch: pytest.MonkeyPatch, runner: ModuleType) -> None:
    """Stub the campaign runner's pre-plan check of the decided family (``runner.guard_decided_family``), so that a
    recorded dry run or a refusal of the campaign's own guards on a decision window can still be reproduced. Nothing
    else is stubbed: ``cts.backtest.splits.guard_family_may_register``, which both harnesses call before a trial is
    registered, refuses as it does everywhere."""
    assert callable(runner.guard_decided_family)
    monkeypatch.setattr(runner, "guard_decided_family", lambda *args, **kwargs: None)
