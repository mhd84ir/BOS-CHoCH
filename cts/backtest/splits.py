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
  document and the pre-registration record as parameters, task E-38).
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
does not carry that same token is refused, whatever the family. The marker is
meant to be committed with the opening. A harness run writes it only once its
trial is registered (its guards before registration and the store's reads inside
the run pass the same checks but defer the write), so a trial the registry
refuses does not consume the opening.
"""

from __future__ import annotations

import contextvars
import datetime as dt
import hashlib
import json
import re
import subprocess
from collections.abc import Iterator, Mapping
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
    """A validation-reading trial was attempted under a family whose document is still a draft."""


def document_status(path: str | Path) -> str:
    """``frozen`` / ``draft`` / ``withdrawn`` / ``closed`` / ``unknown`` / ``missing`` from the document's text alone.

    *withdrawn*: the status line of the header (``**Status: WITHDRAWN …``, docs/HYPOTHESIS_H2.md) or a
    ``status: WITHDRAWN`` key in the §8.1 block; *closed* (E-57): the status line of the header opens with ``CLOSED``
    (``**Status: CLOSED BEFORE THE FREEZE …``, docs/HYPOTHESIS_H5.md) or the §8.1 block has a ``status: CLOSED`` key;
    *frozen*: the §8.1 ``registered_utc`` carries a value that is not a draft marker; *draft*: the block exists and
    ``registered_utc`` is unset or a draft marker; *unknown*: no §8.1 block (test doubles); *missing*: no such file.
    The status line is read before ``registered_utc``, so a closed document is closed whether or not it was frozen.
    Text only, no YAML parser (the parser lives above this module).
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

    A document without a §8.1 block (test doubles) is not called a draft here; the parser refuses it elsewhere.
    A withdrawn or a closed document is a draft too for the unlock rule (it never unlocks); :func:`document_status`
    tells them apart.
    """
    return document_status(path) in (STATUS_DRAFT, STATUS_WITHDRAWN, STATUS_CLOSED)


def _closing_record(hypothesis_id: str) -> str:
    """Where a family's closing record lives, ``docs/decisions/gate_c_<f>.md`` (``H5-dev`` → ``gate_c_h5.md``)."""
    return f"docs/decisions/gate_c_{hypothesis_id.strip().split('-', 1)[0].lower()}.md"


def guard_family_may_register(
    hypothesis_id: str, hypothesis_path: str | Path, *, reads_validation: bool, trial_id: str = ""
) -> None:
    """The family-level refusals before a trial is registered (task E-47, E-57; docs/BACKTEST_PROTOCOL.md §5).

    A **withdrawn** document governs nothing: no trial at all may be registered under its family. A **closed**
    document (E-57: the family's record is decided, docs/HYPOTHESIS_H5.md) still parses as the record but governs no
    new trial: none at all, train-only included, may be registered under its family. A **draft** document (not
    frozen) admits train-only trials and refuses any trial whose window reads the validation split, because a
    validation read under an unfrozen pre-registration would be an unregistered selection. A frozen document, a
    document without a §8.1 block (test doubles) and a family without a document are not restricted here.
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
    """What ``config/test_split_opened.json`` records about the one opening of the test split."""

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


def _record_family(record_path: str | Path) -> tuple[str, str | None]:
    """``(hypothesis_family, sha256)`` of a pre-registration record, tolerant of a missing or draft record."""
    try:
        raw = json.loads(Path(record_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unknown", None
    if not isinstance(raw, Mapping):
        return "unknown", None
    family = str(raw.get("hypothesis_family") or "unknown")
    sha = raw.get("sha256")
    return family, (str(sha).lower() if isinstance(sha, str) and len(sha) == 64 else None)


def check_test_unlock(
    unlock_test: bool,
    hypothesis_path: str | Path = DEFAULT_HYPOTHESIS_PATH,
    *,
    require_hash: bool = False,
    record_path: str | Path = DEFAULT_PREREGISTRATION_PATH,
    marker_path: str | Path | None = None,
    opening_token: str | None = None,
    write_marker: bool = True,
) -> None:
    """Raise :class:`LockedTestSplitError` unless the test split may be read.

    ``hypothesis_path`` / ``record_path`` are the governing family's document and pre-registration
    record (defaults: H1). Stage ≤ 4: ``unlock_test`` must be set and the document must exist.
    Stage 5 (``require_hash=True``): the document's SHA-256 must also equal the recorded one.
    Program-wide single opening: while the marker exists, only an attempt carrying the recorded
    opening token (``opening_token`` or the token declared with :func:`declare_test_split_opening`) passes;
    the first passing unlock writes the marker. ``write_marker=False`` runs every check but leaves the marker
    unwritten: the harness's guards before registration, which record the opening only once the trial is
    registered (a trial refused at registration must not consume the opening).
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
    actual = hypothesis_sha256(hp)
    if require_hash:
        expected = recorded_hypothesis_sha256(record_path)
        if actual != expected:
            raise LockedTestSplitError(
                f"{hp} (sha256 {actual[:12]}…) differs from the pre-registered hash ({expected[:12]}…); "
                "the hypothesis document was edited after registration"
            )
    if existing is None and not write_marker:
        deferred = _DEFERRED_OPENING.get()
        if deferred is not None and deferred.token == token:
            deferred.unlocked = True
        return
    if existing is None:
        family, record_sha = _record_family(record_path)
        record_test_split_opening(
            OpeningRecord(
                hypothesis_id=family,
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
    "DEFAULT_HYPOTHESIS_PATH",
    "DEFAULT_PREREGISTRATION_PATH",
    "DEFAULT_SPLITS_PATH",
    "DEFAULT_TEST_SPLIT_OPENED_PATH",
    "SPLIT_NAMES",
    "Split",
    "Splits",
    "SplitsError",
    "LockedTestSplitError",
    "OpeningRecord",
    "STATUS_CLOSED",
    "STATUS_DRAFT",
    "STATUS_FROZEN",
    "STATUS_MISSING",
    "STATUS_UNKNOWN",
    "STATUS_WITHDRAWN",
    "ClosedFamilyError",
    "UnfrozenPreregistrationError",
    "WithdrawnFamilyError",
    "check_test_unlock",
    "current_opening_token",
    "deferred_unlock_passed",
    "document_is_draft",
    "document_status",
    "guard_family_may_register",
    "git_sha",
    "hypothesis_sha256",
    "opening_marker_deferred",
    "read_test_split_opening",
    "record_test_split_opening",
    "recorded_hypothesis_sha256",
    "declare_test_split_opening",
]
