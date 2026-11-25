"""Trial registry: every backtest is a counted trial (plan task E-18; docs/HYPOTHESIS.md §9).

A SQLite file in WAL mode (``state/trials.db`` by default) with one row per trial. The harness
inserts the row **before** the first bar is processed (status ``running``) and completes it
afterwards (``completed`` / ``failed`` plus the metrics); a run that is refused before it
starts (locked test split, exhausted budget) leaves no row. Rows are never deleted.

Counting rule (HYPOTHESIS.md §9, plan J): every run whose window intersects the validation
split increments the count of its hypothesis family, whatever its purpose or status, with no
exclusions. :meth:`TrialRegistry.count` is that number, checked against the family's ceiling:
when it is reached, :meth:`TrialRegistry.register` refuses the next validation-reading trial
(``TrialBudgetExceededError``) and continuing requires a new pre-registration. The deflated
Sharpe ratio uses :meth:`TrialRegistry.count_all`, the validation-reading trials of **every**
family (rule R1, docs/BACKTEST_PROTOCOL.md §6): a new family never lowers the penalty.

The registry also holds the pre-registration records (``config/preregistration.json``: the
SHA-256 of the frozen H1 document; ``config/preregistration_<f>.json`` for every family frozen later —
``preregistration_h3.json`` since the H3 freeze of 2026-10-28, E-48 — each verified against its document at
every import) and the historical trials that were run before the registry existed
(``config/historical_trials.json``, ``purpose = probe``), so that the count is complete from the first run that
ever read validation data. The Stage 4 registry file was deleted
with its worktree, so the 37 validation-reading H1 trials live in
``config/registered_trials_h1.json`` (built from ``docs/decisions/gate_c_evidence/registry_export.json``)
and every ``config/registered_trials_*.json`` is imported at bootstrap too (task E-36): the 2026-10-23 audit's
benchmark (``registered_trials_h1_audit.json``), the orchestrator's two probes of 2026-10-24
(``registered_trials_orchestrator_probes_2026-10-24.json``: one validation-reading H1 day, one train-only ``H3-dev``
run) and the 34 train-only ``H3-dev`` development rows of the H3 calibration (``registered_trials_h3_dev.json``), both
written at the H3 freeze (E-48, docs/decisions/h3_freeze.md D1, D3, D6), and the failed first decision-window trial
of H3 (``registered_trials_h3_decision_2026-10-30.json``: ``h3-h3a-1x``, killed by the orchestrator for memory at
36.6 % of the window, counted under rule R1, docs/HYPOTHESIS_H3_ERRATA.md E4) and the 47 trials of H3's decision-window
campaign of 2026-10-31 → 2026-11-03 (``registered_trials_h3_decision_2026-11-03.json``: 46 completed and the grid point
killed at the desktop app's restart, errata E5; Gate C FAIL for both variants, docs/decisions/gate_c_h3.md), and the
one trial of H4's decision-window campaign of 2026-11-04 (``registered_trials_h4_decision_2026-11-04.json``:
``h4-h4a-1x``, killed at E8 on the first run; Gate C FAIL, docs/decisions/gate_c_h4.md; the 83 train-only ``H4-dev``
rows of ``registered_trials_h4_dev.json`` are outside the count), and the 69 train-only ``H5-dev`` rows of family H5,
closed before its freeze with no validation-reading trial (``registered_trials_h5_dev.json``; 2026-11-07,
docs/decisions/gate_c_h5.md), also outside the count. A fresh registry therefore starts at **88**
validation-reading trials (rule R1's ``N``: 39 at the H3 freeze, the failed first H3 trial, the 47 of H3's campaign and
H4's one) and 275 rows across all splits, and every later family is deflated against them (docs/BACKTEST_PROTOCOL.md §5,
the family-independent count).

Concurrency: each :class:`TrialRegistry` instance owns one connection; several processes or
threads may register at once (WAL mode, ``busy_timeout``, ``BEGIN IMMEDIATE`` around the
count-and-insert so the ceiling check cannot race).
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Final

from cts.backtest.splits import DEFAULT_HYPOTHESIS_PATH, DEFAULT_PREREGISTRATION_PATH, hypothesis_sha256
from cts.validation.families import H1, hypothesis_document_for

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY_PATH: Final[Path] = ROOT / "state" / "trials.db"
DEFAULT_HISTORICAL_PATH: Final[Path] = ROOT / "config" / "historical_trials.json"
DEFAULT_REGISTERED_TRIALS_GLOB: Final[str] = "registered_trials_*.json"
#: The pre-registration records of the later families (``config/preregistration_<f>.json``, written at each freeze;
#: ``config/preregistration.json`` is H1's and is imported first, task E-48 / docs/BACKTEST_PROTOCOL.md §5).
DEFAULT_PREREGISTRATION_GLOB: Final[str] = "preregistration_*.json"
DEFAULT_REGISTERED_TRIALS_H1_PATH: Final[Path] = ROOT / "config" / "registered_trials_h1.json"
MEMORY: Final[str] = ":memory:"
BUSY_TIMEOUT_MS: Final[int] = 30_000
STATUSES: Final[frozenset[str]] = frozenset({"running", "completed", "failed"})

_SCHEMA: Final[str] = """
CREATE TABLE IF NOT EXISTS trials (
    seq                   INTEGER PRIMARY KEY AUTOINCREMENT,
    trial_id              TEXT NOT NULL UNIQUE,
    created_utc           TEXT NOT NULL,
    updated_utc           TEXT,
    hypothesis_id         TEXT NOT NULL,
    strategy              TEXT NOT NULL,
    variant               TEXT NOT NULL,
    params_json           TEXT NOT NULL,
    config_hash           TEXT NOT NULL,
    risk_config_hash      TEXT NOT NULL DEFAULT '',
    execution_config_hash TEXT NOT NULL DEFAULT '',
    data_manifest_hash    TEXT NOT NULL,
    git_sha               TEXT NOT NULL,
    symbol                TEXT NOT NULL,
    interval              TEXT NOT NULL,
    split                 TEXT NOT NULL,
    reads_validation      INTEGER NOT NULL,
    window_start_ms       INTEGER,
    window_end_ms         INTEGER,
    warmup_bars           INTEGER,
    cost_multiplier       TEXT NOT NULL,
    purpose               TEXT NOT NULL,
    status                TEXT NOT NULL,
    error                 TEXT,
    metrics_json          TEXT,
    artifacts_dir         TEXT,
    python                TEXT NOT NULL DEFAULT '',
    platform              TEXT NOT NULL DEFAULT '',
    notes_json            TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS trials_family ON trials (hypothesis_id, reads_validation);
CREATE TABLE IF NOT EXISTS preregistration (
    hypothesis_id        TEXT PRIMARY KEY,
    document             TEXT NOT NULL,
    sha256               TEXT NOT NULL,
    registered_in_commit TEXT NOT NULL,
    registered_utc       TEXT NOT NULL,
    imported_utc         TEXT NOT NULL,
    source_json          TEXT NOT NULL
);
"""

_COLUMNS: Final[tuple[str, ...]] = (
    "trial_id",
    "created_utc",
    "updated_utc",
    "hypothesis_id",
    "strategy",
    "variant",
    "params_json",
    "config_hash",
    "risk_config_hash",
    "execution_config_hash",
    "data_manifest_hash",
    "git_sha",
    "symbol",
    "interval",
    "split",
    "reads_validation",
    "window_start_ms",
    "window_end_ms",
    "warmup_bars",
    "cost_multiplier",
    "purpose",
    "status",
    "error",
    "metrics_json",
    "artifacts_dir",
    "python",
    "platform",
    "notes_json",
)


class RegistryError(RuntimeError):
    """A write the registry must refuse (duplicate trial id, closed registry, inconsistent import)."""


class TrialBudgetExceededError(RegistryError):
    """The family's pre-registered trial ceiling is reached; no further configuration may be evaluated."""


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _retry_locked(action: Callable[[], object], *, total_seconds: float = BUSY_TIMEOUT_MS / 1000) -> None:
    """Run ``action``, retrying on ``database is locked`` with a growing pause for up to ``total_seconds``."""
    deadline = time.monotonic() + total_seconds
    pause = 0.005
    while True:
        try:
            action()
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(pause)
            pause = min(pause * 2, 0.25)


@dataclass(frozen=True, slots=True)
class TrialRecord:
    """One registry row. ``reads_validation`` is the counting flag of HYPOTHESIS.md §9.

    Since E-75 the harnesses also set it for a forward trial (split ``forward``: a window after the test split's end,
    admitted under its frozen document's forward window), which rule R1 counts as a validation read is.
    """

    trial_id: str
    created_utc: str
    hypothesis_id: str
    strategy: str
    variant: str
    params_json: str
    config_hash: str
    data_manifest_hash: str
    git_sha: str
    split: str
    cost_multiplier: str
    purpose: str
    status: str
    reads_validation: bool
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    risk_config_hash: str = ""
    execution_config_hash: str = ""
    window_start_ms: int | None = None
    window_end_ms: int | None = None
    warmup_bars: int | None = None
    updated_utc: str | None = None
    error: str | None = None
    metrics_json: str | None = None
    artifacts_dir: str | None = None
    python: str = ""
    platform: str = ""
    notes_json: str = "{}"
    seq: int | None = None

    def __post_init__(self) -> None:
        for name in ("trial_id", "created_utc", "hypothesis_id", "strategy", "variant", "purpose"):
            if not getattr(self, name):
                raise RegistryError(f"TrialRecord.{name} is required")
        if self.status not in STATUSES:
            raise RegistryError(f"status must be one of {sorted(STATUSES)}, got {self.status!r}")
        for name in ("params_json", "notes_json"):
            try:
                json.loads(getattr(self, name))
            except (TypeError, json.JSONDecodeError) as exc:
                raise RegistryError(f"TrialRecord.{name} must be JSON text: {exc}") from exc
        if self.metrics_json is not None:
            try:
                json.loads(self.metrics_json)
            except (TypeError, json.JSONDecodeError) as exc:
                raise RegistryError(f"TrialRecord.metrics_json must be JSON text: {exc}") from exc

    @property
    def params(self) -> Mapping[str, object]:
        loaded = json.loads(self.params_json)
        return dict(loaded) if isinstance(loaded, Mapping) else {}

    @property
    def metrics(self) -> Mapping[str, object] | None:
        if self.metrics_json is None:
            return None
        loaded = json.loads(self.metrics_json)
        return dict(loaded) if isinstance(loaded, Mapping) else None

    @property
    def notes(self) -> Mapping[str, object]:
        loaded = json.loads(self.notes_json)
        return dict(loaded) if isinstance(loaded, Mapping) else {}

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["params"] = dict(self.params)
        d["metrics"] = None if self.metrics is None else dict(self.metrics)
        d["notes"] = dict(self.notes)
        return d

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> TrialRecord:
        return cls(
            trial_id=str(row["trial_id"]),
            created_utc=str(row["created_utc"]),
            updated_utc=None if row["updated_utc"] is None else str(row["updated_utc"]),
            hypothesis_id=str(row["hypothesis_id"]),
            strategy=str(row["strategy"]),
            variant=str(row["variant"]),
            params_json=str(row["params_json"]),
            config_hash=str(row["config_hash"]),
            risk_config_hash=str(row["risk_config_hash"]),
            execution_config_hash=str(row["execution_config_hash"]),
            data_manifest_hash=str(row["data_manifest_hash"]),
            git_sha=str(row["git_sha"]),
            symbol=str(row["symbol"]),
            interval=str(row["interval"]),
            split=str(row["split"]),
            reads_validation=bool(row["reads_validation"]),
            window_start_ms=None if row["window_start_ms"] is None else int(row["window_start_ms"]),
            window_end_ms=None if row["window_end_ms"] is None else int(row["window_end_ms"]),
            warmup_bars=None if row["warmup_bars"] is None else int(row["warmup_bars"]),
            cost_multiplier=str(row["cost_multiplier"]),
            purpose=str(row["purpose"]),
            status=str(row["status"]),
            error=None if row["error"] is None else str(row["error"]),
            metrics_json=None if row["metrics_json"] is None else str(row["metrics_json"]),
            artifacts_dir=None if row["artifacts_dir"] is None else str(row["artifacts_dir"]),
            python=str(row["python"]),
            platform=str(row["platform"]),
            notes_json=str(row["notes_json"]),
            seq=int(row["seq"]),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> TrialRecord:
        """Build a record from a JSON mapping (``config/historical_trials.json``, registry exports)."""
        fields = {f for f in cls.__dataclass_fields__ if f != "seq"}
        kwargs: dict[str, object] = {}
        for key, value in data.items():
            if key in fields:
                kwargs[key] = value
        for key in ("params", "metrics", "notes"):
            if key in data and f"{key}_json" not in data:
                kwargs[f"{key}_json"] = json.dumps(data[key], sort_keys=True)
        if "metrics_json" in kwargs and kwargs["metrics_json"] is None:
            del kwargs["metrics_json"]
        return cls(**kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class PreregistrationRecord:
    hypothesis_id: str
    document: str
    sha256: str
    registered_in_commit: str
    registered_utc: str
    imported_utc: str
    source: Mapping[str, object]


class TrialRegistry:
    def __init__(self, path: str | Path = DEFAULT_REGISTRY_PATH) -> None:
        self.path: Path | None = Path(path) if str(path) != MEMORY else None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.path) if self.path is not None else MEMORY, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        # Opening a brand-new file from two writers at once: switching the journal mode and creating the
        # schema both need an exclusive lock, and SQLite returns SQLITE_BUSY *without* invoking the busy
        # handler when it suspects a deadlock, so the open sequence retries with a short backoff.
        if self.path is not None:
            _retry_locked(lambda: self._conn.execute("PRAGMA journal_mode=WAL"))
        self._conn.execute("PRAGMA synchronous=FULL")
        _retry_locked(lambda: self._conn.executescript(_SCHEMA))
        self._closed = False

    # ---- lifecycle --------------------------------------------------------------------

    def close(self) -> None:
        if not self._closed:
            self._conn.close()
            self._closed = True

    def __enter__(self) -> TrialRegistry:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _check_open(self) -> None:
        if self._closed:
            raise RegistryError("registry is closed")

    # ---- registration -----------------------------------------------------------------

    def register(self, record: TrialRecord, *, ceiling: int | None = None) -> TrialRecord:
        """Insert the trial **before** it runs.

        ``ceiling`` is the family's pre-registered maximum (HYPOTHESIS.md §9): when the record reads
        the validation split and the family already holds ``ceiling`` validation-reading trials, the
        insert is refused with :class:`TrialBudgetExceededError`. Count and insert happen in one
        immediate transaction so concurrent writers cannot both pass the check.
        """
        self._check_open()
        conn = self._conn
        conn.execute("BEGIN IMMEDIATE")
        try:
            if ceiling is not None and record.reads_validation:
                current = self._count(record.hypothesis_id)
                if current >= ceiling:
                    raise TrialBudgetExceededError(
                        f"{record.hypothesis_id}: {current} validation-reading trials registered, "
                        f"ceiling {ceiling} reached; a new pre-registration is required"
                    )
            try:
                conn.execute(
                    f"INSERT INTO trials ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})",
                    tuple(self._value(record, c) for c in _COLUMNS),
                )
            except sqlite3.IntegrityError as exc:
                raise RegistryError(f"trial {record.trial_id!r} is already registered") from exc
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        stored = self.get(record.trial_id)
        assert stored is not None
        return stored

    @staticmethod
    def _value(record: TrialRecord, column: str) -> object:
        value = getattr(record, column)
        if column == "reads_validation":
            return 1 if value else 0
        return value

    def complete(
        self, trial_id: str, status: str, *, metrics: Mapping[str, object] | None = None, error: str | None = None
    ) -> TrialRecord:
        """Finish a running trial: status ``completed`` or ``failed``, metrics JSON, error text."""
        self._check_open()
        if status not in ("completed", "failed"):
            raise RegistryError(f"complete() takes 'completed' or 'failed', got {status!r}")
        metrics_json = None if metrics is None else json.dumps(metrics, sort_keys=True, default=str, allow_nan=False)
        cur = self._conn.execute(
            "UPDATE trials SET status = ?, updated_utc = ?, metrics_json = ?, error = ? WHERE trial_id = ?",
            (status, utc_now(), metrics_json, error, trial_id),
        )
        if cur.rowcount != 1:
            raise RegistryError(f"trial {trial_id!r} is not registered")
        stored = self.get(trial_id)
        assert stored is not None
        return stored

    def update_metrics(self, trial_id: str, metrics: Mapping[str, object]) -> TrialRecord:
        """Replace the metrics JSON of a finished trial (the E-19 statistics are added after the run)."""
        self._check_open()
        cur = self._conn.execute(
            "UPDATE trials SET metrics_json = ?, updated_utc = ? WHERE trial_id = ?",
            (json.dumps(metrics, sort_keys=True, default=str, allow_nan=False), utc_now(), trial_id),
        )
        if cur.rowcount != 1:
            raise RegistryError(f"trial {trial_id!r} is not registered")
        stored = self.get(trial_id)
        assert stored is not None
        return stored

    def import_historical(self, records: Iterable[TrialRecord]) -> int:
        """Insert trials that ran before the registry existed (idempotent; a conflicting re-import raises)."""
        self._check_open()
        inserted = 0
        for record in records:
            existing = self.get(record.trial_id)
            if existing is not None:
                if replace(existing, seq=None) != replace(record, seq=None):
                    raise RegistryError(f"historical trial {record.trial_id!r} is registered with different content")
                continue
            self.register(record)
            inserted += 1
        return inserted

    # ---- reads ------------------------------------------------------------------------

    def get(self, trial_id: str) -> TrialRecord | None:
        self._check_open()
        row = self._conn.execute("SELECT * FROM trials WHERE trial_id = ?", (trial_id,)).fetchone()
        return None if row is None else TrialRecord.from_row(row)

    def _count(self, hypothesis_id: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM trials WHERE hypothesis_id = ? AND reads_validation = 1", (hypothesis_id,)
        ).fetchone()
        return int(row["n"])

    def count(self, hypothesis_id: str, *, all_splits: bool = False) -> int:
        """Trials of the family that read the validation split (HYPOTHESIS.md §9), or all of them."""
        self._check_open()
        if all_splits:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM trials WHERE hypothesis_id = ?", (hypothesis_id,)
            ).fetchone()
            return int(row["n"])
        return self._count(hypothesis_id)

    def count_all(self, *, all_splits: bool = False) -> int:
        """Validation-reading trials of **every** family: the ``N`` of the deflated Sharpe ratio (rule R1).

        Opening a new family never lowers the multiple-testing penalty, so ``N`` is this number, not
        :meth:`count` of one family. ``all_splits=True`` counts every row (train-only runs included).
        """
        self._check_open()
        where = "" if all_splits else " WHERE reads_validation = 1"
        return int(self._conn.execute(f"SELECT COUNT(*) AS n FROM trials{where}").fetchone()["n"])

    def trials(
        self,
        hypothesis_id: str | None = None,
        *,
        purpose: str | None = None,
        status: str | None = None,
        reads_validation: bool | None = None,
    ) -> list[TrialRecord]:
        self._check_open()
        clauses: list[str] = []
        args: list[object] = []
        if hypothesis_id is not None:
            clauses.append("hypothesis_id = ?")
            args.append(hypothesis_id)
        if purpose is not None:
            clauses.append("purpose = ?")
            args.append(purpose)
        if status is not None:
            clauses.append("status = ?")
            args.append(status)
        if reads_validation is not None:
            clauses.append("reads_validation = ?")
            args.append(1 if reads_validation else 0)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(f"SELECT * FROM trials{where} ORDER BY seq", tuple(args)).fetchall()
        return [TrialRecord.from_row(r) for r in rows]

    def metric_values(self, hypothesis_id: str, key: str) -> list[float]:
        """Numeric values of one metric across the family's validation-reading trials (missing ones skipped)."""
        out: list[float] = []
        for rec in self.trials(hypothesis_id, reads_validation=True):
            metrics = rec.metrics
            if metrics is None or key not in metrics or metrics[key] is None:
                continue
            try:
                out.append(float(str(metrics[key])))
            except ValueError:
                continue
        return out

    def export(self) -> list[dict[str, object]]:
        return [t.to_dict() for t in self.trials()]

    def export_json(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "exported_utc": utc_now(),
            "registry": str(self.path) if self.path is not None else MEMORY,
            "preregistration": [asdict(r) for r in self.preregistrations()],
            "trials": self.export(),
        }
        p.write_text(json.dumps(payload, sort_keys=True, indent=2, default=str) + "\n", encoding="utf-8")
        return p

    # ---- pre-registration --------------------------------------------------------------

    def import_preregistration(
        self,
        path: str | Path = DEFAULT_PREREGISTRATION_PATH,
        *,
        hypothesis_path: str | Path | None = DEFAULT_HYPOTHESIS_PATH,
    ) -> PreregistrationRecord:
        """Store ``config/preregistration.json``; refuse a hash that differs from the one already stored.

        With ``hypothesis_path`` given, the current document's SHA-256 must equal the recorded one
        (the document is frozen; an edited copy cannot be registered).
        """
        self._check_open()
        p = Path(path)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"pre-registration record unreadable: {p}: {exc}") from exc
        if not isinstance(raw, Mapping):
            raise RegistryError(f"{p}: expected a JSON object")
        family = str(raw.get("hypothesis_family", ""))
        sha = str(raw.get("sha256", "")).lower()
        if not family or len(sha) != 64:
            raise RegistryError(f"{p}: hypothesis_family and a 64-hex sha256 are required")
        if hypothesis_path is not None:
            actual = hypothesis_sha256(hypothesis_path)
            if actual != sha:
                raise RegistryError(
                    f"{hypothesis_path} (sha256 {actual[:12]}…) differs from the pre-registered hash "
                    f"({sha[:12]}…); the hypothesis document was edited after registration"
                )
        existing = self.preregistration(family)
        if existing is not None:
            if existing.sha256 != sha:
                raise RegistryError(
                    f"{family}: a different pre-registration hash is already stored ({existing.sha256[:12]}…)"
                )
            return existing
        record = PreregistrationRecord(
            hypothesis_id=family,
            document=str(raw.get("document", "")),
            sha256=sha,
            registered_in_commit=str(raw.get("registered_in_commit", "")),
            registered_utc=str(raw.get("registered_utc", "")),
            imported_utc=utc_now(),
            source=dict(raw),
        )
        self._conn.execute(
            "INSERT INTO preregistration (hypothesis_id, document, sha256, registered_in_commit, registered_utc, "
            "imported_utc, source_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                record.hypothesis_id,
                record.document,
                record.sha256,
                record.registered_in_commit,
                record.registered_utc,
                record.imported_utc,
                json.dumps(record.source, sort_keys=True),
            ),
        )
        return record

    def preregistration(self, hypothesis_id: str) -> PreregistrationRecord | None:
        self._check_open()
        row = self._conn.execute("SELECT * FROM preregistration WHERE hypothesis_id = ?", (hypothesis_id,)).fetchone()
        return None if row is None else _prereg_from_row(row)

    def preregistrations(self) -> list[PreregistrationRecord]:
        self._check_open()
        rows = self._conn.execute("SELECT * FROM preregistration ORDER BY hypothesis_id").fetchall()
        return [_prereg_from_row(r) for r in rows]


def _prereg_from_row(row: sqlite3.Row) -> PreregistrationRecord:
    source = json.loads(str(row["source_json"]))
    return PreregistrationRecord(
        hypothesis_id=str(row["hypothesis_id"]),
        document=str(row["document"]),
        sha256=str(row["sha256"]),
        registered_in_commit=str(row["registered_in_commit"]),
        registered_utc=str(row["registered_utc"]),
        imported_utc=str(row["imported_utc"]),
        source=dict(source) if isinstance(source, Mapping) else {},
    )


# --------------------------------------------------------------------------------------
# historical trials (runs made before the registry existed)
# --------------------------------------------------------------------------------------


def load_historical_trials(path: str | Path = DEFAULT_HISTORICAL_PATH) -> list[TrialRecord]:
    """Trial rows from a JSON file (``config/historical_trials.json``, ``config/registered_trials_*.json``).

    The file is either a list of rows or an object with a ``trials`` list; a row carries the
    :class:`TrialRecord` fields, with ``params`` / ``metrics`` / ``notes`` either as the stored
    ``*_json`` text or expanded (the text wins when both are present, so an export round-trips exactly).
    """
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"historical trials unreadable: {p}: {exc}") from exc
    entries: Sequence[object]
    if isinstance(raw, Mapping):
        trials = raw.get("trials")
        if not isinstance(trials, list):
            raise RegistryError(f"{p}: 'trials' must be a list")
        entries = trials
    elif isinstance(raw, list):
        entries = raw
    else:
        raise RegistryError(f"{p}: expected a list or an object with 'trials'")
    out: list[TrialRecord] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise RegistryError(f"{p}: every trial must be an object")
        out.append(TrialRecord.from_mapping({str(k): v for k, v in entry.items()}))
    return out


def registered_trial_files(config_dir: str | Path = ROOT / "config") -> list[Path]:
    """``config/registered_trials_*.json`` in name order: the trials of finished campaigns, restored at bootstrap."""
    base = Path(config_dir)
    return sorted(p for p in base.glob(DEFAULT_REGISTERED_TRIALS_GLOB) if p.is_file()) if base.is_dir() else []


def committed_trial_ids(
    *,
    historical_path: str | Path | None = DEFAULT_HISTORICAL_PATH,
    registered_trials_paths: Sequence[str | Path] | None = None,
) -> frozenset[str]:
    """The ids of the rows :func:`bootstrap_registry` restores with its defaults: the historical probes and every
    ``config/registered_trials_*.json``. The bootstrap refuses a registry whose copy of one of them differs from its
    committed file, so a writer that must leave those rows as committed (the campaign runner's statistics) skips them.
    """
    files: list[Path] = []
    if historical_path is not None and Path(historical_path).is_file():
        files.append(Path(historical_path))
    files += registered_trial_files() if registered_trials_paths is None else [Path(p) for p in registered_trials_paths]
    return frozenset(record.trial_id for file in files for record in load_historical_trials(file))


def preregistration_record_files(config_dir: str | Path = ROOT / "config") -> list[Path]:
    """``config/preregistration_<f>.json`` in name order: the records of the families frozen after H1 (E-48: H3).

    H1's ``config/preregistration.json`` is not among them (it is ``bootstrap_registry``'s ``preregistration_path``).
    """
    base = Path(config_dir)
    return sorted(p for p in base.glob(DEFAULT_PREREGISTRATION_GLOB) if p.is_file()) if base.is_dir() else []


def _record_family_name(record_path: Path) -> str:
    """``hypothesis_family`` of a pre-registration record (the import below validates the rest)."""
    try:
        raw = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"pre-registration record unreadable: {record_path}: {exc}") from exc
    family = str(raw.get("hypothesis_family", "")) if isinstance(raw, Mapping) else ""
    if not family:
        raise RegistryError(f"{record_path}: hypothesis_family is required")
    return family


def bootstrap_registry(
    path: str | Path = DEFAULT_REGISTRY_PATH,
    *,
    preregistration_path: str | Path = DEFAULT_PREREGISTRATION_PATH,
    hypothesis_path: str | Path | None = DEFAULT_HYPOTHESIS_PATH,
    historical_path: str | Path | None = DEFAULT_HISTORICAL_PATH,
    registered_trials_paths: Sequence[str | Path] | None = None,
    family_record_paths: Sequence[str | Path] | None = None,
) -> TrialRegistry:
    """Open (or create) the registry with the pre-registrations, the historical probes and the restored trials imported.

    ``preregistration_path`` is H1's record, verified against ``hypothesis_path``; ``family_record_paths`` defaults to
    every ``config/preregistration_<f>.json`` (the families frozen later, E-48: ``preregistration_h3.json``), each
    verified against its family's document (:func:`cts.validation.families.hypothesis_document_for`) — an edited
    document refuses the bootstrap. ``registered_trials_paths`` defaults to every ``config/registered_trials_*.json``
    (E-36); the historical probes are a subset of the restored H1 trials and the import is idempotent, so
    bootstrapping twice, or over a registry that already holds the rows, adds nothing and a row that
    differs from its committed record raises :class:`RegistryError`.
    """
    registry = TrialRegistry(path)
    try:
        registry.import_preregistration(preregistration_path, hypothesis_path=hypothesis_path)
        records = (
            preregistration_record_files() if family_record_paths is None else [Path(p) for p in family_record_paths]
        )
        for record in records:
            family = _record_family_name(record)
            if family == H1:
                raise RegistryError(f"{record}: family {H1} is recorded in {DEFAULT_PREREGISTRATION_PATH}, not here")
            registry.import_preregistration(record, hypothesis_path=hypothesis_document_for(family))
        if historical_path is not None and Path(historical_path).is_file():
            registry.import_historical(load_historical_trials(historical_path))
        files = (
            registered_trial_files() if registered_trials_paths is None else [Path(p) for p in registered_trials_paths]
        )
        for file in files:
            registry.import_historical(load_historical_trials(file))
    except BaseException:
        registry.close()
        raise
    return registry


__all__ = [
    "BUSY_TIMEOUT_MS",
    "DEFAULT_HISTORICAL_PATH",
    "DEFAULT_PREREGISTRATION_GLOB",
    "DEFAULT_REGISTERED_TRIALS_GLOB",
    "DEFAULT_REGISTERED_TRIALS_H1_PATH",
    "DEFAULT_REGISTRY_PATH",
    "STATUSES",
    "PreregistrationRecord",
    "RegistryError",
    "TrialBudgetExceededError",
    "TrialRecord",
    "TrialRegistry",
    "bootstrap_registry",
    "committed_trial_ids",
    "load_historical_trials",
    "preregistration_record_files",
    "registered_trial_files",
    "utc_now",
]
