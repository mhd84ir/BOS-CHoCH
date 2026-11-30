"""Data splits with a locked test partition (plan task E-10, G.3; docs/HYPOTHESIS.md §6).

``config/splits.json`` fixes the UTC boundaries of the train, validation and
test partitions; they are contiguous, ordered and end-inclusive. The
validation split is the decision split; the test split is opened exactly
once, for exactly one configuration, by the rule pre-registered in
``docs/HYPOTHESIS.md``.

Two lock stages (plan E-10):

* **Stage ≤ 4** (now): any read that intersects the test split must pass
  ``unlock_test=True`` **and** the governing family's hypothesis document must
  exist (``docs/HYPOTHESIS.md`` for H1; :func:`check_test_unlock` takes the
  document and the pre-registration record as parameters, task E-38) and be
  frozen: not a draft (E-47), not closed (E-57), not a file without a §8.1
  block, which is no pre-registration at all (E-61), and not a block that only
  reads as frozen: the parser must accept it as the family's pre-registration
  (E-62).
* **Stage 5** (prerequisite of E-23, before the test split is actually
  opened): additionally the SHA-256 of the committed document must equal the
  hash recorded at pre-registration (``config/preregistration.json`` for H1,
  later also the trial registry), and the test partition lives in
  ``data/silver_test/``. :func:`check_test_unlock` already implements the hash
  rule behind ``require_hash=True``.

Program-wide single opening (HYPOTHESIS.md §6; task E-38): the test split is
opened exactly once, for exactly one configuration, by whichever family first
passes its validation criteria. The first unlock that passes writes the marker
``config/test_split_opened.json`` (family, document hash, record hash, commit,
UTC time and the opening token, normally the trial id declared with
:func:`declare_test_split_opening`); while the marker exists every unlock attempt that
does not carry that same token is refused, whatever the family. The family the
marker names is the one the unlocking document declares, and a record that names
another family is refused before anything is written (E-62); since E-69 so is a record
that is missing, cannot be read or names no family: the unlock needs the record of the
document's own family. The marker is
meant to be committed with the opening. A harness run writes it only once its
trial is registered (its guards before registration and the store's reads inside
the run pass the same checks but defer the write), so a trial the registry
refuses does not consume the opening.

Decided families (task E-60, 2026-11-09): ``config/family_decisions.json`` mirrors the table of
``docs/decisions/program_closure.md`` §2 for H1, H3 and H4, each with its decision (FAIL), the date and the record. A
frozen document cannot carry its family's outcome (H3's and H4's bytes are pinned by hash), so the decision is read
from that file: a trial bound by a decided family registers no new validation read (:func:`guard_decided_family`,
:class:`DecidedFamilyError`) and the family never unlocks the test split (:func:`check_test_unlock`). Train-only
trials are not refused by a decision: H1, H3 and H4 are frozen, decided records under which the platform's train-only
engineering lane stays open, where H5's document was closed before any freeze and governs nothing at all (E-57). H2
and H5 are not in the file: their documents say WITHDRAWN and CLOSED themselves, the stricter rule.

No validation read without a frozen governing document (task E-61, 2026-11-09): a trial whose window reads the
validation split is registered only under a document that is frozen and declares the family of the trial's
hypothesis id (:func:`guard_family_may_register`, :class:`UnfrozenPreregistrationError`). A draft refused such a
trial since E-47; a document without a §8.1 block, a family without a document and another family's document refuse
it since E-61, so an id that names no family of the program (``docs/HYPOTHESIS_<F>.md`` does not exist) can no
longer spend a trial of rule R1's count under no pre-registration and no ceiling. Train-only trials are not touched.
The test-split unlock has the same limiting case and the same answer: a file without a §8.1 block does not unlock
(:func:`check_test_unlock`), as a draft never did and a missing document never could.

Frozen means parsed (task E-62, 2026-11-10): the statuses above are read from the document's text, and until E-62
"frozen" was nothing more than a ``registered_utc`` that is not a draft marker. A §8.1 block with a family and a date
that the parser refuses read as frozen, admitted a validation read under no ceiling and unlocked the test split at
Stage ≤ 4. Now both functions also ask the parser, last, after every refusal they already made: the block must parse,
carry its trial ceiling, be frozen to the parser too and declare to it the family the text declares
(:func:`parser_refusal`). This module still reads text only and imports nothing from above: the parser
(``cts.validation.hypothesis_doc``) hands its check down when it is imported (:func:`install_preregistration_check`),
and a process in which it never was refuses, since nothing is admitted on a document nobody parsed. Train-only
trials are not touched.

No forward data (task E-72, 2026-11-21): a window that ends after the test split's end belongs to no split. Until
E-72 it was admitted as a train-only trial is, under an id with no document and under the decided ids alike, and rule
R1 did not count it (``docs/decisions/h7_proposal.md`` §1 item 6). Now it is refused everywhere a window is read, run
or fetched: by the loader, by both harnesses before a trial is registered, by ``python -m cts.backtest`` and by
``scripts/backfill.py`` with ``cts.data.binance_vision.download`` (:func:`require_before_forward`,
:class:`ForwardDataError`). The boundary is the test split's end in ``config/splits.json``, read at each check
(:func:`forward_boundary_ms`), whatever splits a caller was given. The refusal is unconditional: no id, document or
flag admits a forward window, because no document format declares one; a family that wants forward data needs its own
task to add that declaration, its parser rule and its count under rule R1. It comes after every refusal each entry
point already made, so each of those reads as it did.

One admission (task E-75, 2026-11-25): the owner opened H7 on forward data only (``docs/decisions/h7_proposal.md``,
the block of 2026-11-25). A frozen document may now declare a ``forward_window`` in its §8.1 block, and the parser
reads it (``cts.validation.hypothesis_doc``, which hands its reading down as it hands its check,
:func:`install_forward_window_reader`). :func:`require_before_forward` admits a span past the test split's end only for
a caller that names the trial it reads for (:class:`ForwardTrial`: the two harnesses, ``python -m cts.backtest``, and
the loader inside a harness's run from a store, :func:`declare_forward_trial`), and only when that trial's governing
document would admit a validation read under its id (frozen, undecided, the id's family, parsed: E-47 to E-62), it
declares a forward window, the trial's window lies inside it and the span, warm-up included, lies after the test
split's end and not after the trial's window (:func:`governing_forward_window`). The harnesses register such a trial
with the counting flag set, so rule R1 counts it as a validation read and the family's ceiling bounds it. Every other
case is refused as E-72 refused it, with its words; the fetchers and the direct readers of the store name no trial and
are refused whatever is declared. No document declares a forward window until H7's freeze, so today nothing is
admitted.

Forward data only (task E-77, 2026-11-30): the owner's item 3 for H7, "forward data only (recommended)"
(``docs/decisions/h7_proposal.md``, the block of 2026-11-25), is that H7 decides on data after the test split's end
only and that the test split stays locked. E-75 bound it by H7's document and the record alone: a document that
declares a forward window could still unlock the test split, and it admitted a validation read. Now it does neither.
:func:`check_test_unlock` refuses to unlock the test split under such a document, and :func:`guard_family_may_register`
refuses a trial that reads the validation split under it, under the family's own id and its ``-dev`` id alike
(:class:`ForwardOnlyFamilyError`). Each is the last refusal its function makes, so every earlier one reads as it did,
and each fails closed: a document whose forward window cannot be read is refused as one that declares one
(:func:`forward_only_refusal`). Train-only trials stay admitted under such a document, so its development lane runs,
and the one forward admission of E-75 asks every refusal of the guard but this one, which the forward window itself
makes (:func:`governing_forward_window`). No document declares a forward window until H7's freeze, so today nothing
that was admitted is refused.
"""

from __future__ import annotations

import contextvars
import datetime as dt
import hashlib
import json
import re
import subprocess
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

from cts.core.time import format_utc, parse_utc

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_SPLITS_PATH: Final[Path] = ROOT / "config" / "splits.json"
DEFAULT_HYPOTHESIS_PATH: Final[Path] = ROOT / "docs" / "HYPOTHESIS.md"
DEFAULT_PREREGISTRATION_PATH: Final[Path] = ROOT / "config" / "preregistration.json"
#: The single-opening marker; resolved at call time so that tests can point it elsewhere (tests/conftest.py).
DEFAULT_TEST_SPLIT_OPENED_PATH: Path = ROOT / "config" / "test_split_opened.json"
#: The decisions of the program's families (E-60), read from the checkout the code runs in; no flag turns it off.
DEFAULT_FAMILY_DECISIONS_PATH: Final[Path] = ROOT / "config" / "family_decisions.json"
SPLIT_NAMES: Final[tuple[str, str, str]] = ("train", "validation", "test")


class SplitsError(ValueError):
    """``config/splits.json`` is malformed or not contiguous."""


class LockedTestSplitError(PermissionError):
    """A read touched the test split without the pre-registered unlock conditions."""


class ForwardDataError(LockedTestSplitError):
    """A window, a run or a fetch reaches past the test split's end: data after it belong to no split (E-72)."""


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
# the forward-data boundary (E-72)
# --------------------------------------------------------------------------------------

#: What every E-72 refusal ends with: the rule, and what a family that wants forward data needs first.
_NO_FORWARD_DATA: Final[str] = (
    "a bar after it belongs to no split, and no window that reaches past it is read, run, registered or fetched, under "
    "any family or id (E-72; docs/decisions/h7_proposal.md §5.1 item 1); a family that wants forward data needs its "
    "own task to declare a forward window in its document, with a parser rule and its count under rule R1"
)


def forward_boundary_ms(splits_path: str | Path = DEFAULT_SPLITS_PATH) -> int:
    """The last millisecond that a read, a run or a fetch may reach (E-72): the end of the test split.

    It is read from ``config/splits.json`` at every call and written nowhere in the code. The splits a caller was
    given (a test's, the command line's ``--splits``) do not move it: the boundary is the committed file's. A file
    that cannot be read raises :class:`SplitsError`, so nothing passes without it.
    """
    return Splits.load(splits_path).test.end_ms


def reaches_forward(end_ms: int) -> bool:
    """Whether a window that ends at ``end_ms`` reaches past the test split's end (:func:`forward_boundary_ms`)."""
    return end_ms > forward_boundary_ms()


def require_before_forward(
    start_ms: int, end_ms: int, *, what: str = "window", trial_id: str = "", trial: ForwardTrial | None = None
) -> None:
    """Raise :class:`ForwardDataError` when ``[start_ms, end_ms]`` ends after the test split's end (E-72).

    A window that ends at the boundary itself passes. Without ``trial`` no id, document or flag is asked: the refusal
    is unconditional, as E-72 made it. ``what`` names the thing refused (a window, a run's data, a backfill month, a
    Vision file) and ``trial_id`` the harness's trial.

    Since E-75 a caller that reads for a trial names it (``trial``: the two harnesses, ``python -m cts.backtest`` and
    the loader inside a run from a store); the fetchers and the direct readers of the store never do. The span is then
    admitted when the trial's governing document declares a forward window that governs it
    (:func:`governing_forward_window`), the trial runs under the family's own id (``H7``, not ``H7-dev``: the
    registry counts a ceiling per id, and the ``-dev`` ids are the train-only development lane), the trial's window
    lies inside that forward window, and ``[start_ms, end_ms]`` begins after the test split's end and ends at or before
    the trial's window end. A document that declares none (every document today) leaves E-72's refusal word for word;
    a declared window that does not admit the trial or the span refuses with a message that names it (E-75).
    """
    boundary = forward_boundary_ms()
    if end_ms <= boundary:
        return
    label = f"trial {trial_id!r} is refused: " if trial_id else ""
    head = (
        f"{label}the {what} {format_utc(start_ms)} → {format_utc(end_ms)} ends after the test split's end "
        f"({format_utc(boundary)}, config/splits.json)"
    )
    declared = governing_forward_window(trial) if trial is not None else None
    if trial is None or declared is None:
        raise ForwardDataError(f"{head}: {_NO_FORWARD_DATA}")
    forward_start, forward_end = declared
    family = _family_of_id(trial.hypothesis_id)
    if trial.hypothesis_id != family:
        reason = f"the trial's id {trial.hypothesis_id!r} is not the family's own id {family!r}"
    elif trial.start_ms < forward_start or trial.end_ms > forward_end:
        reason = (
            f"the trial's window {format_utc(trial.start_ms)} → {format_utc(trial.end_ms)} does not lie inside the "
            "forward window"
        )
    elif start_ms <= boundary:
        reason = (
            "it does not begin after the test split's end, and a forward trial reads nothing up to it, warm-up included"
        )
    elif end_ms > trial.end_ms:
        reason = f"it ends after the trial's window, which ends {format_utc(trial.end_ms)}"
    else:
        return
    raise ForwardDataError(
        f"{head}, and the forward window that {trial.hypothesis_path} declares for family {family} "
        f"({format_utc(forward_start)} → {format_utc(forward_end)}) does not admit it: {reason} (E-75; a forward "
        "trial runs under its family's own id, its window lies inside its document's forward window, and all it reads "
        "lies after the test split's end and not after the trial's window)"
    )


# --------------------------------------------------------------------------------------
# the one admission past the boundary: a frozen document's forward window (task E-75)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForwardTrial:
    """The trial a read past the test split's end is made for (E-75): the hypothesis id it is registered and counted
    under, its governing document, and its window ``[start_ms, end_ms]`` (end-inclusive, the warm-up before it)."""

    hypothesis_id: str
    hypothesis_path: Path
    start_ms: int
    end_ms: int


#: The parser's reading of a document's forward window (E-75): ``(start_ms, end_ms)``, or ``None`` when its §8.1
#: block declares none; it raises when the block does not parse.
ForwardWindowReader = Callable[[Path], tuple[int, int] | None]
_FORWARD_WINDOW_READER: ForwardWindowReader | None = None


def install_forward_window_reader(reader: ForwardWindowReader) -> None:
    """Hand this module the parser's reading of a ``forward_window`` (E-75), as :func:`install_preregistration_check`
    hands it the parser's check; ``cts.validation.hypothesis_doc`` installs both when imported. Until it has, no
    document declares a forward window here, and nothing past the test split's end is admitted. Installed once: a
    second, different reader is an error (the same function installed again, a module reload, is accepted)."""
    global _FORWARD_WINDOW_READER
    current = _FORWARD_WINDOW_READER
    if current is not None and _qualified_name(current) != _qualified_name(reader):
        raise RuntimeError(
            f"the forward-window reader is already installed ({_qualified_name(current)}); "
            f"{_qualified_name(reader)} cannot replace it (E-75)"
        )
    _FORWARD_WINDOW_READER = reader


def governing_forward_window(trial: ForwardTrial) -> tuple[int, int] | None:
    """The forward window ``(start_ms, end_ms)`` that governs ``trial``, or ``None`` when its document admits nothing
    past the test split's end (E-75).

    A document admits a forward read only where it would admit a validation read under the trial's id: frozen, not
    withdrawn or closed, not decided, declaring the id's family, and parsed as that family's pre-registration
    (:func:`guard_family_may_register` with ``reads_validation=True``: E-47, E-57, E-60, E-61, E-62). Then the parser
    must read a ``forward_window`` from its §8.1 block that starts after the test split's end. Fail closed: a refusal
    of the guard, a document that cannot be read or parsed, no reader installed, all give ``None``.

    Since E-77 the guard refuses that validation read itself, last, because the document declares a forward window
    (:class:`ForwardOnlyFamilyError`): the one refusal that the window a forward read needs makes. It is the only one
    not asked here; every refusal before it still gives ``None``.
    """
    reader = _FORWARD_WINDOW_READER
    if reader is None:
        return None
    try:
        guard_family_may_register(trial.hypothesis_id, trial.hypothesis_path, reads_validation=True)
    except ForwardOnlyFamilyError:
        pass  # E-77: the guard's last refusal, so every earlier one passed; the window is read below
    except (OSError, ValueError):  # the guard's refusals are PermissionErrors
        return None
    try:
        declared = reader(Path(trial.hypothesis_path))
    except (OSError, ValueError):  # a parse error is a ValueError
        return None
    if declared is None or declared[0] <= forward_boundary_ms() or declared[1] < declared[0]:
        return None
    return declared


_FORWARD_TRIAL: contextvars.ContextVar[ForwardTrial | None] = contextvars.ContextVar("cts_forward_trial", default=None)


@contextmanager
def declare_forward_trial(trial: ForwardTrial) -> Iterator[None]:
    """Declare the trial that the store's reads inside are made for (E-75).

    The two harnesses' runs from a store declare it around the loading of the run's data, so that the loader and the
    manifest hash ask :func:`require_before_forward` on its behalf (:func:`declared_forward_trial`) and admit a span
    past the test split's end only as the harness itself would. A read outside such a block names no trial and is
    refused as E-72 refused it.
    """
    reset = _FORWARD_TRIAL.set(trial)
    try:
        yield
    finally:
        _FORWARD_TRIAL.reset(reset)


def declared_forward_trial() -> ForwardTrial | None:
    """The trial declared with :func:`declare_forward_trial` around the current read, or ``None``."""
    return _FORWARD_TRIAL.get()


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


_REGISTERED_UTC_RE = re.compile(r"^###\s+8\.1\b.*?```yaml\s*\n(?P<block>.*?)\n```", re.MULTILINE | re.DOTALL)
_REGISTERED_LINE_RE = re.compile(r"^registered_utc:\s*(?P<value>.*?)\s*$", re.MULTILINE)
#: ``registered_utc`` values of a draft (kept in step with ``cts.validation.hypothesis_doc.DRAFT_MARKERS``).
_DRAFT_VALUES = frozenset({"", "DRAFT", "draft", "UNSET", "unset", "null", "~"})


_STATUS_LINE_RE = re.compile(r"^\*\*Status:(?P<text>[^\n]*)", re.MULTILINE)
_STATUS_KEY_RE = re.compile(r"^status:\s*(?P<value>.*?)\s*$", re.MULTILINE)
STATUS_FROZEN: Final[str] = "frozen"
STATUS_DRAFT: Final[str] = "draft"
STATUS_WITHDRAWN: Final[str] = "withdrawn"
STATUS_CLOSED: Final[str] = "closed"
STATUS_UNKNOWN: Final[str] = "unknown"
STATUS_MISSING: Final[str] = "missing"


class WithdrawnFamilyError(PermissionError):
    """The family's document is withdrawn: it governs nothing and no trial may be registered under the family."""


class ClosedFamilyError(PermissionError):
    """The family's document is closed (its record decided): it governs no new trial under the family (E-57)."""


class UnfrozenPreregistrationError(PermissionError):
    """A validation-reading trial was attempted under no frozen pre-registration of its family: the governing
    document is a draft (E-47), or has no §8.1 block, does not exist or is another family's (E-61), or reads as
    frozen and is not a pre-registration the parser accepts (E-62)."""


class DecidedFamilyError(PermissionError):
    """A validation-reading trial was attempted under a family whose record is decided (E-60)."""


class ForwardOnlyFamilyError(UnfrozenPreregistrationError):
    """A validation-reading trial was attempted under a frozen pre-registration that declares a forward window (E-77):
    such a family decides on data after the test split's end only, and no validation read is pre-registered under it.
    A kind of :class:`UnfrozenPreregistrationError`, so every caller that refuses a validation read under no
    pre-registration that admits one refuses this one the same way (``python -m cts.backtest`` exits 3)."""


class FamilyDecisionsError(ValueError):
    """``config/family_decisions.json`` is missing or malformed."""


def document_status(path: str | Path) -> str:
    """``frozen`` / ``draft`` / ``withdrawn`` / ``closed`` / ``unknown`` / ``missing`` from the document's text alone.

    *withdrawn*: the status line of the header (``**Status: WITHDRAWN …``, docs/HYPOTHESIS_H2.md) or a
    ``status: WITHDRAWN`` key in the §8.1 block; *closed* (E-57): the status line of the header opens with ``CLOSED``
    (``**Status: CLOSED BEFORE THE FREEZE …``, docs/HYPOTHESIS_H5.md) or the §8.1 block has a ``status: CLOSED`` key;
    *frozen*: the §8.1 ``registered_utc`` carries a value that is not a draft marker; *draft*: the block exists and
    ``registered_utc`` is unset or a draft marker; *unknown*: no §8.1 block (test doubles); *missing*: no such file.
    The status line is read before ``registered_utc``, so a closed document is closed whether or not it was frozen.
    Text only, no YAML parser (the parser lives above this module). So *frozen* here is what the text says and no
    more: whether the block is a pre-registration the parser accepts is :func:`parser_refusal`'s question,
    which :func:`guard_family_may_register` and :func:`check_test_unlock` ask after this one (E-62).
    """
    p = Path(path)
    if not p.is_file():
        return STATUS_MISSING
    text = p.read_text(encoding="utf-8")
    head = _STATUS_LINE_RE.search(text[:4000])
    if head is not None and "WITHDRAWN" in head.group("text").upper():
        return STATUS_WITHDRAWN
    if head is not None and head.group("text").strip().upper().startswith("CLOSED"):
        return STATUS_CLOSED
    block = _REGISTERED_UTC_RE.search(text)
    if block is None:
        return STATUS_UNKNOWN
    key = _STATUS_KEY_RE.search(block.group("block"))
    value = key.group("value").strip().strip("'\"").upper() if key is not None else ""
    if value == "WITHDRAWN":
        return STATUS_WITHDRAWN
    if value == "CLOSED":
        return STATUS_CLOSED
    line = _REGISTERED_LINE_RE.search(block.group("block"))
    if line is None:
        return STATUS_DRAFT
    value = line.group("value").strip().strip("'\"").strip()
    return STATUS_DRAFT if value in _DRAFT_VALUES else STATUS_FROZEN


def document_is_draft(path: str | Path) -> bool:
    """True when the document's §8.1 block exists and its ``registered_utc`` is unset or a draft marker.

    A document without a §8.1 block (test doubles) is not called a draft here; the parser refuses it elsewhere,
    and since E-61 it does not unlock the test split either (:func:`check_test_unlock` asks for a frozen document).
    A withdrawn or a closed document is a draft too for the unlock rule (it never unlocks); :func:`document_status`
    tells them apart.
    """
    return document_status(path) in (STATUS_DRAFT, STATUS_WITHDRAWN, STATUS_CLOSED)


def _closing_record(hypothesis_id: str) -> str:
    """Where a family's closing record lives, ``docs/decisions/gate_c_<f>.md`` (``H5-dev`` → ``gate_c_h5.md``)."""
    return f"docs/decisions/gate_c_{hypothesis_id.strip().split('-', 1)[0].lower()}.md"


# --------------------------------------------------------------------------------------
# the decided families (task E-60)
# --------------------------------------------------------------------------------------

#: The decisions the file may carry: FAIL alone (docs/decisions/program_closure.md §2; a withdrawn or closed family
#: says so in its own document). A listed family is refused its validation reads and the test split, and any other
#: word in the file is an error, never a way through.
FAMILY_DECISIONS: Final[tuple[str, ...]] = ("FAIL",)
_FAMILY_KEY_RE = re.compile(r"^hypothesis_family:\s*(?P<value>.*?)\s*$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class FamilyDecision:
    """One entry of ``config/family_decisions.json``: a family, its decision, the date and the files that record it."""

    family: str
    decision: str
    date: str
    record: str
    document: str


def load_family_decisions(path: str | Path | None = None) -> dict[str, FamilyDecision]:
    """The decided families by family id, upper-cased (``config/family_decisions.json`` of this checkout; E-60).

    ``path`` exists for the unit tests of the reader; the guards read the committed file. A missing or malformed
    file is an error here and a refusal in the guards: nothing is admitted on decisions that cannot be read.
    """
    p = Path(path) if path is not None else DEFAULT_FAMILY_DECISIONS_PATH
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FamilyDecisionsError(f"cannot read {p}: {exc}") from exc
    families = raw.get("families") if isinstance(raw, dict) else None
    if not isinstance(families, dict) or not families:
        raise FamilyDecisionsError(f"{p}: expected an object with a non-empty 'families' mapping")
    decisions: dict[str, FamilyDecision] = {}
    for family, spec in families.items():
        if not isinstance(family, str) or not family or family != family.strip() or "-" in family:
            raise FamilyDecisionsError(f"{p}: {family!r} is not a family id (H3, not H3-dev)")
        if not isinstance(spec, dict):
            raise FamilyDecisionsError(f"{p}: family {family!r} needs an object")
        fields = [spec.get(key) for key in ("decision", "date", "record", "document")]
        if not all(isinstance(value, str) and value for value in fields):
            raise FamilyDecisionsError(f"{p}: family {family!r} needs 'decision', 'date', 'record' and 'document'")
        decision, date, record, document = (str(value) for value in fields)
        if decision not in FAMILY_DECISIONS:
            raise FamilyDecisionsError(f"{p}: family {family!r} has decision {decision!r}; one of {FAMILY_DECISIONS}")
        try:
            dt.date.fromisoformat(date)
        except ValueError as exc:
            raise FamilyDecisionsError(f"{p}: family {family!r} has date {date!r}, not a UTC date") from exc
        if family.upper() in decisions:
            raise FamilyDecisionsError(f"{p}: family {family!r} is listed twice")
        decisions[family.upper()] = FamilyDecision(family, decision, date, record, document)
    return decisions


def declared_family(path: str | Path) -> str | None:
    """The ``hypothesis_family`` a document declares in its §8.1 block, or ``None`` (no file, no block, no key).

    Text only, like :func:`document_status`. A copy of a family's document still declares that family.
    """
    p = Path(path)
    if not p.is_file():
        return None
    block = _REGISTERED_UTC_RE.search(p.read_text(encoding="utf-8"))
    key = _FAMILY_KEY_RE.search(block.group("block")) if block is not None else None
    value = key.group("value").strip().strip("'\"").strip() if key is not None else ""
    return value or None


def _family_of_id(hypothesis_id: str) -> str:
    """``H3-dev`` → ``H3`` (as :func:`cts.validation.families.family_of`, which lives above this module)."""
    return hypothesis_id.strip().split("-", 1)[0]


def family_decision(
    hypothesis_id: str | None, hypothesis_path: str | Path | None = None, *, decisions_path: str | Path | None = None
) -> FamilyDecision | None:
    """The recorded decision that binds a trial, or ``None`` when no decided family is involved (E-60).

    Two keys, either of which binds. The **family of the hypothesis id** (``H3-dev`` → ``H3``, compared without
    regard to case): the id is what the registry counts under, so pointing a run at a copy of the document, at a
    test double or at another family's document does not lift the decision. And the **family the governing document
    declares** in §8.1 (``hypothesis_family``): a decided family's document, or a copy of it, governs no validation
    read under some other id either. :class:`FamilyDecisionsError` when the decisions cannot be read.
    """
    decisions = load_family_decisions(decisions_path)
    if hypothesis_id is not None:
        by_id = decisions.get(_family_of_id(hypothesis_id).upper())
        if by_id is not None:
            return by_id
    declared = declared_family(hypothesis_path) if hypothesis_path is not None else None
    return decisions.get(declared.upper()) if declared is not None else None


def guard_decided_family(
    hypothesis_id: str,
    hypothesis_path: str | Path | None = None,
    *,
    reads_validation: bool,
    trial_id: str = "",
    decisions_path: str | Path | None = None,
) -> None:
    """Refuse a new validation-reading trial bound by a decided family (task E-60; docs/BACKTEST_PROTOCOL.md §5).

    A family whose record is decided (``config/family_decisions.json``, the table of
    ``docs/decisions/program_closure.md`` §2) admits no new trial whose window reads the validation split: those
    are the trials rule R1 counts, they can never be uncounted, and no new one can change a decided family's
    verdict. **Train-only trials stay admitted** here, and this is the asymmetry with a closed document (E-57): H5
    was closed before any freeze and its document governs nothing, while H1, H3 and H4 are frozen, decided records
    under whose ids the platform's own engineering tests run train-only. Which decision binds a trial:
    :func:`family_decision`. Decisions that cannot be read refuse every validation-reading trial.

    ``decisions_path`` exists for the unit tests of this function; :func:`guard_family_may_register` and
    :func:`check_test_unlock` always read the committed file.
    """
    if not reads_validation:
        return
    label = f"trial {trial_id!r} " if trial_id else ""
    try:
        decided = family_decision(hypothesis_id, hypothesis_path, decisions_path=decisions_path)
    except FamilyDecisionsError as exc:
        raise DecidedFamilyError(
            f"{label}under family {hypothesis_id!r} is refused: the families' decisions cannot be read ({exc}); "
            "no trial that reads the validation split is registered without them (E-60)"
        ) from exc
    if decided is None:
        return
    by_id = decided.family.upper() == _family_of_id(hypothesis_id).upper()
    subject = (
        f"family {decided.family} is" if by_id else f"{hypothesis_path} is the document of family {decided.family},"
    )
    raise DecidedFamilyError(
        f"{label}under family {hypothesis_id!r} is refused: {subject} decided {decided.decision} ({decided.date}; "
        f"its record: {decided.record}) and admits no new trial that reads the validation split (E-60); train-only "
        "trials remain allowed; a new question needs a new family with its own document "
        "(docs/decisions/program_closure.md §7)"
    )


# --------------------------------------------------------------------------------------
# frozen means parsed (task E-62)
# --------------------------------------------------------------------------------------

#: The parser's word on a document as the frozen pre-registration of a family: ``None`` when it accepts it, else why
#: not, in one clause. ``(document, family)``; the family is the one this module read from the text.
PreregistrationCheck = Callable[[Path, str], str | None]
_PREREGISTRATION_CHECK: PreregistrationCheck | None = None


def _qualified_name(check: Callable[..., object]) -> str:
    return f"{getattr(check, '__module__', '?')}.{getattr(check, '__qualname__', repr(check))}"


def install_preregistration_check(check: PreregistrationCheck) -> None:
    """Hand this module the parser's check (task E-62). ``cts.validation.hypothesis_doc`` calls it when imported.

    This module reads a document's text and sits below the parser, which imports it; so the parser is not imported
    here, at the top or inside a function, and hands its check down instead. Until it has, :func:`parser_refusal`
    refuses every document. The check is installed once: a second, different one is an error, so that no caller
    can put a weaker check in the parser's place (the same function installed again, a module reload, is accepted).
    """
    global _PREREGISTRATION_CHECK
    current = _PREREGISTRATION_CHECK
    if current is not None and _qualified_name(current) != _qualified_name(check):
        raise RuntimeError(
            f"the pre-registration check is already installed ({_qualified_name(current)}); "
            f"{_qualified_name(check)} cannot replace it (E-62)"
        )
    _PREREGISTRATION_CHECK = check


def parser_refusal(path: str | Path, family: str | None) -> str | None:
    """Why the parser does not accept ``path`` as the frozen pre-registration of ``family``, or ``None`` (E-62).

    ``family`` is what this module read from the document's text (:func:`declared_family`, equal to the family of
    the hypothesis id where the caller knows it). The parser's answer is ``cts.validation.hypothesis_doc.
    preregistration_refusal``'s: the block must parse, carry an integer trial ceiling, be frozen to the parser as it
    is to the text, and declare ``family`` to the parser as it does to the text. A document whose text declares no
    family is refused here, and so is every document while no parser is installed: the callers refuse on any reason
    this function gives, so a process that never imported the parser admits no validation read and unlocks nothing.
    """
    if family is None:
        return "its §8.1 block declares no hypothesis_family"
    check = _PREREGISTRATION_CHECK
    if check is None:
        return (
            "no parser has read it: cts.validation.hypothesis_doc, which installs the parser's check on import, was "
            "not imported in this process"
        )
    return check(Path(path), family)


#: What every E-62 refusal of a validation read ends with.
_NEEDS_A_PARSED_DOCUMENT: Final[str] = (
    "no validation-reading trial under a document that only reads as frozen (E-62); the family's document must "
    "parse as its pre-registration, frozen and with its trial ceiling; train-only windows are allowed"
)

#: What every E-61 refusal ends with: the rule, and what a new family needs before its first validation read.
_NEEDS_A_FROZEN_DOCUMENT: Final[str] = (
    "no validation-reading trial without a frozen governing document (E-61); a new family needs its own document, "
    "frozen (the freeze sets registered_utc, records the hash in the family's preregistration record and tags the "
    "commit); train-only windows are allowed"
)


# --------------------------------------------------------------------------------------
# forward data only (task E-77)
# --------------------------------------------------------------------------------------

#: The owner's words that every E-77 refusal quotes: item 3 of ``docs/decisions/h7_proposal.md`` §8, answered on
#: 2026-11-25 and recorded in the proposal's block of that date (``\u200c`` is the zero-width non-joiner of the record).
_FORWARD_DATA_ONLY: Final[str] = (
    'the owner\'s item 3 of 2026-11-25, «فقط داده\u200cی آینده (پیشنهادی)» ("forward data only (recommended)"), '
    "docs/decisions/h7_proposal.md"
)


def forward_only_refusal(path: str | Path) -> str | None:
    """Why ``path`` is a forward-only pre-registration (E-77), in one clause, or ``None`` when its §8.1 block declares
    no forward window to the parser.

    A document that declares a forward window decides on data after the test split's end only: it unlocks no test
    split (:func:`check_test_unlock`) and admits no validation read (:func:`guard_family_may_register`). Both ask this
    last, of a document the parser has accepted, so its block parses. Fail closed: with no reader installed
    (:func:`install_forward_window_reader`), or a reading that fails, nothing shows that the document declares none,
    and the clause says so.
    """
    reader = _FORWARD_WINDOW_READER
    if reader is None:
        return (
            "no parser has read whether it declares a forward window (cts.validation.hypothesis_doc, which installs "
            "the reading on import, was not imported in this process)"
        )
    try:
        declared = reader(Path(path))
    except (OSError, ValueError) as exc:
        return (
            f"whether it declares a forward window cannot be read ({type(exc).__name__}: {' '.join(str(exc).split())})"
        )
    if declared is None:
        return None
    return f"it declares a forward window ({format_utc(declared[0])} → {format_utc(declared[1])})"


def guard_family_may_register(
    hypothesis_id: str, hypothesis_path: str | Path, *, reads_validation: bool, trial_id: str = ""
) -> None:
    """The family-level refusals before a trial is registered (task E-47, E-57, E-60, E-61, E-62;
    docs/BACKTEST_PROTOCOL.md §5).

    A **withdrawn** document governs nothing: no trial at all may be registered under its family. A **closed**
    document (E-57: the family's record is decided, docs/HYPOTHESIS_H5.md) still parses as the record but governs no
    new trial: none at all, train-only included, may be registered under its family. A **draft** document (not
    frozen) admits train-only trials and refuses any trial whose window reads the validation split, because a
    validation read under an unfrozen pre-registration would be an unregistered selection. A **decided** family
    (E-60: H1, H3 and H4, whose frozen documents cannot say so; ``config/family_decisions.json``) refuses any trial
    whose window reads the validation split and admits train-only trials (:func:`guard_decided_family`, by the family
    of the id and by the family the document declares).

    Since E-61 a trial whose window reads the validation split is registered only under a **frozen governing
    document**: the draft refusal is the general rule, and a read of validation data under no pre-registration at all
    is its limiting case, not an exception to it. So a document **without a §8.1 block** (a test double) and a family
    **without a document** (an id that names no family of the program) refuse such a trial as a draft does, and so
    does a frozen document that declares **another family** than the id's: it governs nothing under this id (no
    ceiling, :func:`cts.validation.hypothesis_doc.trial_ceiling_for`). All three raise
    :class:`UnfrozenPreregistrationError`, whose message names the case. The order is withdrawn, closed, not frozen,
    decided, another family's, so every earlier refusal reads as it did. **Train-only trials are admitted as before**
    under a draft, a block-less, a missing or a foreign document: the platform's tests and engineering runs live
    there, and rule R1 never counts them. Only a frozen document of an undecided family that declares the id's
    family admits a validation read; its ceiling is then the registry's to enforce.

    Since E-62 "frozen" is not the text's word alone. Everything above reads the document's text
    (:func:`document_status`, :func:`declared_family`), and a §8.1 block with a family and a date passed it whether
    or not it was a pre-registration: a block the parser refuses gave the id no ceiling, a block without an integer
    ``trial_budget.ceiling`` failed at the registration itself, and a block that repeats a key is one thing to the
    text (the first ``registered_utc``, the first ``hypothesis_family``) and another to the parser (the last). So
    the last question of a validation read is the parser's (:func:`parser_refusal`): the block must parse,
    carry its ceiling, be frozen and declare the id's family to the parser too, or the trial is refused
    (:class:`UnfrozenPreregistrationError`, naming what the parser said). It comes after every refusal above, so each
    of those reads as it did, and it is not asked of a train-only trial.

    Since E-77 a document that declares a **forward window** admits no validation read either: its family decides on
    data after the test split's end only (the owner's item 3 for H7, "forward data only (recommended)"), and no
    validation read is pre-registered under it. The trial is refused (:class:`ForwardOnlyFamilyError`, naming the
    window) under the family's own id and its ``-dev`` id alike, as the very last question, after the parser's, so
    every refusal above reads as it did; a document whose forward window cannot be read is refused the same way
    (:func:`forward_only_refusal`). Train-only trials under such a document stay admitted: that is the development
    lane. The forward reads it admits are :func:`require_before_forward`'s, which the harnesses ask with a window that
    reads no validation data.
    """
    status = document_status(hypothesis_path)
    label = f"trial {trial_id!r} " if trial_id else ""
    if status == STATUS_WITHDRAWN:
        raise WithdrawnFamilyError(
            f"{label}under family {hypothesis_id!r} is refused: {hypothesis_path} is WITHDRAWN and governs nothing; "
            "no trial may be registered under a withdrawn family (a new family needs its own document)"
        )
    if status == STATUS_CLOSED:
        raise ClosedFamilyError(
            f"{label}under family {hypothesis_id!r} is refused: {hypothesis_path} is CLOSED (its record: "
            f"{_closing_record(hypothesis_id)}) and governs no new trial; no trial may be registered under a closed "
            "family, train-only included (E-57; a new family needs its own document)"
        )
    if status == STATUS_DRAFT and reads_validation:
        raise UnfrozenPreregistrationError(
            f"{label}under family {hypothesis_id!r} reads the validation split but {hypothesis_path} is a DRAFT "
            "(its §8.1 registered_utc is not set): no validation-reading trial before the freeze (the freeze sets "
            "registered_utc, records the hash in the family's preregistration record and tags the commit); "
            "train-only windows are allowed"
        )
    if reads_validation and status != STATUS_FROZEN:
        # no pre-registration at all (E-61); any status this function does not know is refused the same way
        found = {
            STATUS_UNKNOWN: f"{hypothesis_path} has no §8.1 block and is not a pre-registration",
            STATUS_MISSING: f"its governing document {hypothesis_path} does not exist",
        }.get(status, f"{hypothesis_path} is not frozen (status {status!r})")
        raise UnfrozenPreregistrationError(
            f"{label}under family {hypothesis_id!r} reads the validation split but {found}: {_NEEDS_A_FROZEN_DOCUMENT}"
        )
    guard_decided_family(hypothesis_id, hypothesis_path, reads_validation=reads_validation, trial_id=trial_id)
    if reads_validation:
        # frozen and undecided, but whose? a document governs the family it declares and no other (E-61): compared
        # as trial_ceiling_for compares, so the document that admits the read is the one whose ceiling counts it
        family, declared = _family_of_id(hypothesis_id), declared_family(hypothesis_path)
        if declared != family:
            whose = f"family {declared}" if declared is not None else "no family"
            raise UnfrozenPreregistrationError(
                f"{label}under family {hypothesis_id!r} reads the validation split but {hypothesis_path} declares "
                f"{whose} and does not govern {family}: {_NEEDS_A_FROZEN_DOCUMENT}"
            )
        # frozen, undecided and the id's own, to the text; and to the parser? (E-62)
        reason = parser_refusal(hypothesis_path, family)
        if reason is not None:
            raise UnfrozenPreregistrationError(
                f"{label}under family {hypothesis_id!r} reads the validation split but {hypothesis_path} reads as "
                f"frozen and the parser does not accept it as the pre-registration of family {family} ({reason}): "
                f"{_NEEDS_A_PARSED_DOCUMENT}"
            )
        # frozen, undecided, the id's own and parsed; and forward only? (E-77)
        forward_only = forward_only_refusal(hypothesis_path)
        if forward_only is not None:
            raise ForwardOnlyFamilyError(
                f"{label}under family {hypothesis_id!r} reads the validation split but {hypothesis_path} is a "
                f"forward-only pre-registration: {forward_only}, and a family that declares one decides on data after "
                f"the test split's end only and reads no validation split (E-77; {_FORWARD_DATA_ONLY}); train-only "
                "windows are allowed"
            )


def git_sha(cwd: Path = ROOT) -> str:
    """``HEAD`` of the repository (``-dirty`` when the tree has uncommitted changes); ``unknown`` without git."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True, text=True, timeout=10, check=False
        )
        sha = out.stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=cwd, capture_output=True, text=True, timeout=10, check=False
        )
        if out.returncode == 0 and sha:
            return sha + ("-dirty" if dirty.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


# --------------------------------------------------------------------------------------
# the program-wide single opening (task E-38)
# --------------------------------------------------------------------------------------

_OPENING_TOKEN: contextvars.ContextVar[str | None] = contextvars.ContextVar("cts_test_split_opening", default=None)


@dataclass(slots=True)
class _DeferredOpening:
    """A declared opening whose marker waits for the trial's registration (the harness's runs from a store)."""

    token: str
    #: an unlock of this opening passed inside the block without writing the marker (``write_marker=False``)
    unlocked: bool = False


_DEFERRED_OPENING: contextvars.ContextVar[_DeferredOpening | None] = contextvars.ContextVar(
    "cts_test_split_deferred_opening", default=None
)


@contextmanager
def declare_test_split_opening(token: str, *, defer_marker: bool = False) -> Iterator[None]:
    """Declare that the code inside performs the single test-split opening ``token`` (normally the trial id).

    Every :func:`check_test_unlock` call inside the block carries the token: the first passing call
    writes the marker with it and the later calls of the same opening (bars, mark bars, funding, the
    harness's own guard) pass because they present the same token. The registry refuses a second
    trial with the same id, so the token cannot be reused by accident.

    ``defer_marker=True`` (the harness's runs from a store): the store's reads inside the block pass or are refused
    exactly as above but leave the marker unwritten (:func:`opening_marker_deferred`); the harness records the opening
    once its trial is registered, so a trial the registry refuses (the family ceiling, a duplicate id) does not
    consume the program's one opening.
    """
    if not token:
        raise ValueError("an opening token is required")
    reset = _OPENING_TOKEN.set(token)
    reset_deferred = _DEFERRED_OPENING.set(_DeferredOpening(token) if defer_marker else None)
    try:
        yield
    finally:
        _DEFERRED_OPENING.reset(reset_deferred)
        _OPENING_TOKEN.reset(reset)


def current_opening_token() -> str | None:
    return _OPENING_TOKEN.get()


def opening_marker_deferred() -> bool:
    """Whether the declared opening leaves its marker to the trial's registration (``defer_marker=True``)."""
    deferred = _DEFERRED_OPENING.get()
    return deferred is not None and deferred.token == current_opening_token()


def deferred_unlock_passed(token: str) -> bool:
    """Whether an unlock of the deferred opening ``token`` passed inside its block without writing the marker."""
    deferred = _DEFERRED_OPENING.get()
    return deferred is not None and deferred.token == token and deferred.unlocked


@dataclass(frozen=True, slots=True)
class OpeningRecord:
    """What ``config/test_split_opened.json`` records about the one opening of the test split.

    ``hypothesis_id`` is the family the unlocking document declares in §8.1 (``H3`` for a run under ``H3-dev``).
    Until E-62 it was the ``hypothesis_family`` of the record the unlock was given, whose default is H1's; the
    field's name and the file's format are unchanged. ``record_sha256`` is the hash the record beside the document
    carries: the family's own record, since E-69 the only one that unlocks (another family's is refused since E-62,
    one that is missing, unreadable or names no family since E-69). It is ``None`` when that record has no valid
    hash, which a Stage ≤ 4 unlock does not ask (the hash rule is Stage 5's).
    """

    hypothesis_id: str
    document: str
    document_sha256: str
    record_sha256: str | None
    commit: str
    opened_utc: str
    opening_token: str | None
    note: str = (
        "The test split was opened here, once, program-wide (HYPOTHESIS.md §6; plan E-10 / E-38). While this file "
        "exists every further unlock attempt by any family is refused; commit it with the opening."
    )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> OpeningRecord:
        token = data.get("opening_token")
        record_sha = data.get("record_sha256")
        return cls(
            hypothesis_id=str(data.get("hypothesis_id", "unknown")),
            document=str(data.get("document", "")),
            document_sha256=str(data.get("document_sha256", "")),
            record_sha256=None if record_sha is None else str(record_sha),
            commit=str(data.get("commit", "")),
            opened_utc=str(data.get("opened_utc", "")),
            opening_token=None if token is None else str(token),
            note=str(data.get("note", "")),
        )


def read_test_split_opening(marker_path: str | Path | None = None) -> OpeningRecord | None:
    """The recorded opening, or ``None`` when the marker does not exist (an unreadable marker counts as locked)."""
    p = Path(marker_path) if marker_path is not None else DEFAULT_TEST_SPLIT_OPENED_PATH
    if not p.is_file():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LockedTestSplitError(f"the single-opening marker {p} is unreadable: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise LockedTestSplitError(f"the single-opening marker {p} is not a JSON object")
    return OpeningRecord.from_mapping({str(k): v for k, v in raw.items()})


def record_test_split_opening(opening: OpeningRecord, marker_path: str | Path | None = None) -> Path:
    """Write the marker; refuse when one exists (the test split is opened once, program-wide)."""
    p = Path(marker_path) if marker_path is not None else DEFAULT_TEST_SPLIT_OPENED_PATH
    existing = read_test_split_opening(p)
    if existing is not None:
        raise LockedTestSplitError(
            f"the test split was opened once already ({existing.hypothesis_id}, trial {existing.opening_token}, "
            f"{existing.opened_utc}; {p}); the program-wide single-opening rule forbids a second opening"
        )
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(opening.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return p


def _record_family(record_path: str | Path) -> tuple[str | None, str | None, str | None]:
    """``(hypothesis_family, sha256, problem)`` of a pre-registration record, tolerant of a missing or draft record.

    The family is ``None`` when the record is missing, unreadable or names none, and ``problem`` then says which, as
    :func:`check_test_unlock` quotes it: such a record belongs to no family, and since E-69 it unlocks nothing, as a
    record of another family has not since E-62. ``problem`` is ``None`` when the record names a family. A file that
    is not UTF-8 counts as unreadable (until E-69 its ``UnicodeDecodeError`` escaped the unlock).
    """
    try:
        raw = json.loads(Path(record_path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, None, "does not exist"
    except (OSError, ValueError) as exc:  # ValueError: invalid JSON, and bytes that are not UTF-8
        return None, None, f"cannot be read ({type(exc).__name__}: {exc})"
    if not isinstance(raw, Mapping):
        return None, None, "is not a JSON object"
    family = str(raw.get("hypothesis_family") or "").strip() or None
    sha = raw.get("sha256")
    digest = str(sha).lower() if isinstance(sha, str) and len(sha) == 64 else None
    if family is None:
        return None, digest, "names no family (its hypothesis_family is missing or empty)"
    return family, digest, None


def check_test_unlock(
    unlock_test: bool,
    hypothesis_path: str | Path = DEFAULT_HYPOTHESIS_PATH,
    *,
    require_hash: bool = False,
    record_path: str | Path = DEFAULT_PREREGISTRATION_PATH,
    marker_path: str | Path | None = None,
    opening_token: str | None = None,
    write_marker: bool = True,
    hypothesis_id: str | None = None,
) -> None:
    """Raise :class:`LockedTestSplitError` unless the test split may be read.

    ``hypothesis_path`` / ``record_path`` are the governing family's document and pre-registration
    record (defaults: H1). Stage ≤ 4: ``unlock_test`` must be set and the document must exist and be frozen: a
    draft (E-47), a closed document (E-57) and, since E-61, a file without a §8.1 block are refused.
    Stage 5 (``require_hash=True``): the document's SHA-256 must also equal the recorded one.
    Program-wide single opening: while the marker exists, only an attempt carrying the recorded
    opening token (``opening_token`` or the token declared with :func:`declare_test_split_opening`) passes;
    the first passing unlock writes the marker. ``write_marker=False`` runs every check but leaves the marker
    unwritten: the harness's guards before registration, which record the opening only once the trial is
    registered (a trial refused at registration must not consume the opening).

    A decided family never unlocks (E-60; ``docs/decisions/program_closure.md`` §4): the test split opens for the
    family that first passes its validation criteria, and a family decided FAIL passed none. The family is the one
    the document declares in §8.1 and, when the caller knows it (the harnesses), the one of ``hypothesis_id``
    (:func:`family_decision`); the refusal comes before the hash rule. With ``hypothesis_id`` given, the document
    must also declare that id's family (E-61): another family's frozen document unlocks nothing under it. The loader
    passes no id and binds by the document alone, which the CLI resolves from the id for it.

    Since E-62, two more refusals, after all of the above and before the hash rule. The document must be a
    pre-registration **the parser accepts** for the family it declares (:func:`parser_refusal`): a §8.1
    block that only reads as frozen unlocks nothing, with or without an id, at either stage, whatever record stands
    beside it. And the **record must not be another family's**: a ``record_path`` whose ``hypothesis_family`` is not
    the document's is refused before anything is written, so the loader, which passes no id and whose default record
    is H1's, cannot open the split for one family on another's record. The marker then names **the family the
    document declares**, not the record's.

    Since E-69 the record must be **the document's family's own**: a ``record_path`` that does not exist, cannot be
    read (not a file, not UTF-8, not JSON, not a JSON object) or names no family is refused as a record of another
    family is, at the same place (after every earlier refusal, before the hash rule), at both stages, with or without
    an id, before anything is written. A harness run under an id whose record is missing (the family map's default,
    ``config/preregistration_<f>.json``, for a family without one) is refused before its trial is registered. The hash
    rule stays Stage 5's: at Stage ≤ 4 the family's own record is not asked for a hash, so one without a valid hash,
    or with another document's, still unlocks and the marker carries that record's hash, or ``None``.

    Since E-77 a document that declares a **forward window** never unlocks the test split: its family decides on data
    after the test split's end only, with the test split kept locked (the owner's item 3 for H7, "forward data only
    (recommended)"). The refusal is the last, after every refusal above and the Stage 5 hash rule, so each of those
    reads as it did, and before anything is written; with or without an id, at both stages, so at every path that
    unlocks (both harnesses, the loader, ``python -m cts.backtest --unlock-test``). A document whose forward window
    cannot be read is refused the same way (:func:`forward_only_refusal`).
    """
    if not unlock_test:
        raise LockedTestSplitError(
            "the test split is locked (plan E-10 / HYPOTHESIS.md §6): it is opened once, for one configuration; "
            "pass --unlock-test (unlock_test=True) deliberately"
        )
    marker = Path(marker_path) if marker_path is not None else DEFAULT_TEST_SPLIT_OPENED_PATH
    token = opening_token if opening_token is not None else current_opening_token()
    existing = read_test_split_opening(marker)
    if existing is not None and (token is None or existing.opening_token != token):
        raise LockedTestSplitError(
            f"the test split was opened once already ({existing.hypothesis_id}, trial {existing.opening_token}, "
            f"{existing.opened_utc}; {marker}); the program-wide single-opening rule forbids a second opening"
        )
    hp = Path(hypothesis_path)
    if not hp.is_file():
        raise LockedTestSplitError(f"the test split cannot be unlocked without the pre-registration document {hp}")
    if document_status(hp) == STATUS_CLOSED:
        raise LockedTestSplitError(
            f"{hp} is CLOSED (its record decided): a closed pre-registration cannot unlock the test split (E-57)"
        )
    if document_is_draft(hp):
        raise LockedTestSplitError(
            f"{hp} is a draft (its §8.1 registered_utc is not set): an unfrozen pre-registration cannot unlock "
            "the test split (E-47; the freeze sets registered_utc and records the hash)"
        )
    if document_status(hp) != STATUS_FROZEN:
        # no §8.1 block: no pre-registration at all, the limiting case of the draft (E-61); any status this function
        # does not know is refused the same way
        raise LockedTestSplitError(
            f"{hp} has no §8.1 block and is not a pre-registration: only a frozen pre-registration can unlock the "
            "test split (E-61; a new family needs its own document, frozen: the freeze sets registered_utc and "
            "records the hash)"
        )
    try:
        decided = family_decision(hypothesis_id, hp)
    except FamilyDecisionsError as exc:
        raise LockedTestSplitError(
            f"the families' decisions cannot be read ({exc}): the test split stays locked without them (E-60)"
        ) from exc
    if decided is not None:
        raise LockedTestSplitError(
            f"the test split cannot be unlocked for family {decided.family} ({hp}): it is decided {decided.decision} "
            f"({decided.date}; its record: {decided.record}), and a family that passed no validation never opens the "
            "test split (E-60; docs/decisions/program_closure.md §4)"
        )
    if hypothesis_id is not None:
        # the caller knows the family (both harnesses): the document must be that family's own (E-61), compared as
        # the registration guard compares; the loader passes no id and binds by the document it was given
        family, declared = _family_of_id(hypothesis_id), declared_family(hp)
        if declared != family:
            whose = f"family {declared}" if declared is not None else "no family"
            raise LockedTestSplitError(
                f"the test split cannot be unlocked for family {family} with {hp}: it declares {whose} and does not "
                "govern that family; only the family's own frozen pre-registration can unlock the test split (E-61)"
            )
    # frozen, undecided and the id's own, to the text; and to the parser? (E-62) With an id the declared family is
    # the id's, checked above; without one (the loader) the document is judged as the family it declares
    document_family = declared_family(hp)
    reason = parser_refusal(hp, document_family)
    if document_family is None or reason is not None:
        whose = f"family {document_family}" if document_family is not None else "a family"
        raise LockedTestSplitError(
            f"{hp} reads as frozen and the parser does not accept it as the pre-registration of {whose} ({reason}): "
            "only a frozen pre-registration that parses can unlock the test split (E-62)"
        )
    # the record beside it must be the document's family's own: not another family's (E-62), and not one that is
    # missing, unreadable or names no family (E-69); the opening is recorded under the document's family
    record_family, record_sha, record_problem = _record_family(record_path)
    if record_family is not None and record_family != document_family:
        raise LockedTestSplitError(
            f"the test split cannot be unlocked for family {document_family} ({hp}) with the pre-registration record "
            f"{record_path}: it is the record of family {record_family}, and the single opening is recorded under "
            "the family whose document unlocks, with that family's own record (E-62)"
        )
    if record_family is None:
        raise LockedTestSplitError(
            f"the test split cannot be unlocked for family {document_family} ({hp}) with the pre-registration record "
            f"{record_path}: it {record_problem}, and the single opening is recorded under the family whose document "
            "unlocks, with that family's own record (E-69)"
        )
    actual = hypothesis_sha256(hp)
    if require_hash:
        expected = recorded_hypothesis_sha256(record_path)
        if actual != expected:
            raise LockedTestSplitError(
                f"{hp} (sha256 {actual[:12]}…) differs from the pre-registered hash ({expected[:12]}…); "
                "the hypothesis document was edited after registration"
            )
    # every refusal above passed; and forward only? (E-77) Before the marker is written or the deferred opening passes
    forward_only = forward_only_refusal(hp)
    if forward_only is not None:
        raise LockedTestSplitError(
            f"the test split cannot be unlocked for family {document_family} with {hp}: {forward_only}, and a family "
            "that declares one decides on data after the test split's end only, with the test split kept locked "
            f"(E-77; {_FORWARD_DATA_ONLY})"
        )
    if existing is None and not write_marker:
        deferred = _DEFERRED_OPENING.get()
        if deferred is not None and deferred.token == token:
            deferred.unlocked = True
        return
    if existing is None:
        record_test_split_opening(
            OpeningRecord(
                hypothesis_id=document_family,
                document=str(hp.relative_to(ROOT)) if hp.is_relative_to(ROOT) else str(hp),
                document_sha256=actual,
                record_sha256=record_sha,
                commit=git_sha(),
                opened_utc=dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                opening_token=token,
            ),
            marker,
        )


__all__ = [
    "DEFAULT_FAMILY_DECISIONS_PATH",
    "DEFAULT_HYPOTHESIS_PATH",
    "DEFAULT_PREREGISTRATION_PATH",
    "DEFAULT_SPLITS_PATH",
    "DEFAULT_TEST_SPLIT_OPENED_PATH",
    "FAMILY_DECISIONS",
    "ForwardDataError",
    "ForwardTrial",
    "ForwardWindowReader",
    "SPLIT_NAMES",
    "Split",
    "Splits",
    "SplitsError",
    "LockedTestSplitError",
    "OpeningRecord",
    "PreregistrationCheck",
    "STATUS_CLOSED",
    "STATUS_DRAFT",
    "STATUS_FROZEN",
    "STATUS_MISSING",
    "STATUS_UNKNOWN",
    "STATUS_WITHDRAWN",
    "ClosedFamilyError",
    "DecidedFamilyError",
    "FamilyDecision",
    "FamilyDecisionsError",
    "ForwardOnlyFamilyError",
    "UnfrozenPreregistrationError",
    "WithdrawnFamilyError",
    "check_test_unlock",
    "current_opening_token",
    "declare_forward_trial",
    "declared_family",
    "declared_forward_trial",
    "deferred_unlock_passed",
    "document_is_draft",
    "document_status",
    "family_decision",
    "forward_boundary_ms",
    "forward_only_refusal",
    "guard_decided_family",
    "guard_family_may_register",
    "git_sha",
    "governing_forward_window",
    "hypothesis_sha256",
    "install_forward_window_reader",
    "install_preregistration_check",
    "load_family_decisions",
    "opening_marker_deferred",
    "parser_refusal",
    "reaches_forward",
    "read_test_split_opening",
    "record_test_split_opening",
    "recorded_hypothesis_sha256",
    "require_before_forward",
    "declare_test_split_opening",
]
