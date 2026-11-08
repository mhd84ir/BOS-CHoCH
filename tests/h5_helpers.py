"""A draft copy of docs/HYPOTHESIS_H5.md, for the tests of what a draft H5 document admits (E-57).

The document itself closed before its freeze (E-56) and its status line reads CLOSED, which the code reads since E-57
(``cts.backtest.splits.STATUS_CLOSED``): no trial at all is registered under ``H5`` or ``H5-dev`` against it. A test of
the train-only path a *draft* H5 document admits, or of the campaign runner's plan for the family, runs on a copy under
``tmp_path`` with the CLOSED status phrase removed and ``registered_utc`` set to ``DRAFT``, as
``tests/test_h4_preregistration.py`` runs H4's lock on a draft copy since H4's freeze. The real document's lock is never
weakened and the document is never edited.
"""

from __future__ import annotations

import re
from pathlib import Path

from cts.backtest.splits import ROOT, STATUS_DRAFT, document_status

H5_DOC = ROOT / "docs" / "HYPOTHESIS_H5.md"
#: the phrase of the header's status line that makes the document closed (E-56, 2026-11-07)
H5_CLOSED_STATUS = "**Status: CLOSED BEFORE THE FREEZE (E-56, 2026-11-07).**"


def draft_h5_document(root: Path, *extra: tuple[str, str]) -> Path:
    """A copy of docs/HYPOTHESIS_H5.md with ``extra`` replaced, as a draft whichever way the document stands: the CLOSED
    status phrase removed (E-57) and ``registered_utc`` set to ``DRAFT``."""
    text = H5_DOC.read_text(encoding="utf-8")
    assert text.count(H5_CLOSED_STATUS) == 1, "the real document's status line is unchanged"
    text = text.replace(H5_CLOSED_STATUS, "", 1)
    registered = re.search(r"^registered_utc: .*$", text, re.MULTILINE)
    assert registered is not None
    text = text.replace(registered.group(0), 'registered_utc: "DRAFT"')
    for old, new in extra:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    doc = root / "HYPOTHESIS_H5_draft.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(text, encoding="utf-8")
    assert document_status(doc) == STATUS_DRAFT
    return doc
