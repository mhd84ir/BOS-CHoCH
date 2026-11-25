"""E-71: run the entries of a committed run manifest through ``python -m cts.backtest``, one process at a time::

    .venv/bin/python scripts/experiments/e71_run.py --dry-run --data-dir D --registry R --artifacts-dir A
    .venv/bin/python scripts/experiments/e71_run.py --step smoke --data-dir D --registry R --artifacts-dir A
    .venv/bin/python scripts/experiments/e71_run.py --step coin --limit 40 --data-dir D --registry R --artifacts-dir A

The launcher of ``docs/E71_PROTOCOL.md`` section 9.1 (``scripts/experiments/e71_run.py`` is its command line). It
executes entries of a manifest (``docs/e71/run_manifest.json``
and the later phases' files, each committed before its first run) and nothing else, in the manifest's ``order``:

* **What it refuses before anything starts** (exit 2): a manifest that is not committed or a tree that is not clean
  (the harness would record the commit as ``-dirty``); a start from the main checkout, the main checkout's
  ``state/trials.db`` as the registry, a registry or an artifacts directory inside the data store; ``CTS_DATA_DIR`` in
  the environment; an entry whose window does not lie inside the train split or, while ``docs/e71/holdout_shortlist.md``
  is not committed, ends after the exploration window (section 2 rule 1); an id other than ``H1``, ``H3-dev``,
  ``H4-dev`` and ``E71``; a strategy of the closed family H5 (section 3.3). ``--split``, ``--splits`` and
  ``--unlock-test`` are never passed to the CLI: the window is always ``--start`` / ``--end``.
* **One process at a time**: a lock file in the artifacts directory, and each run is a child process that has ended
  before the next begins. No run starts while the free space of the artifacts volume is below ``--min-free-gb``
  (exit 4), and a run during which it falls below ``--kill-below-gb`` is terminated, because a full volume takes
  every other process on the machine down with it.
* **A refusal by a guard is a result** (the CLI's exit 3): it is logged, the entry is left out and the rest go on.
  Nothing is retried under another id.
* **Resuming**: every attempt is logged before it starts and when it ends (``e71_launcher_log.jsonl`` in the artifacts
  directory). An entry with a completed attempt is skipped. An attempt that was killed keeps its registry row, so the
  entry is run again as ``<trial id>-r2`` and both rows stay; a run that ended ``failed`` is not repeated unless
  ``--retry-failed`` is given; three attempts in a row that end in neither a completion nor a refusal stop the launcher
  (exit 1).
* **A conditional entry** runs only when the trial its ``condition`` names is complete and records a drawdown halt, a
  stop or a daily-loss flatten.
* **Compression**: the ``*.csv`` and ``*.jsonl`` files of a finished run are gzipped, each verified by the SHA-256 of
  its content before the plain file is removed (``compressed.json`` in the run directory keeps the hashes and sizes;
  ``cts.backtest.result.open_artifact_text`` reads the files back). The smoke run and the identity references are
  left as they are, because ``docs/HYPOTHESIS_H3_calibration/e49_compare.py`` compares plain files.

Exit codes: 0, every selected entry is complete, left out by its condition or refused by a guard; 1, an entry failed,
was interrupted or ran out of attempts; 2, the launcher refused to start; 4, the free space fell below the floor.
"""

from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, Final

from cts.backtest.splits import Splits
from cts.core.time import format_utc, parse_utc
from cts.strategies.catalog import is_portfolio_strategy, strategy_ids
from cts.strategies.lowvol import LOWVOL_STRATEGY_CLASSES
from cts.strategies.overlays import (
    BOOK_BRAKE,
    BOOK_LAGGED,
    CONTROLS,
    EXCLUDED_CELLS,
    OVERLAY_PARAMETER,
    OVERLAYS,
    REPLAY,
    REPLAY_BASE,
)
from cts.strategies.tsm import TSM_STRATEGY_CLASSES

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST: Final[Path] = ROOT / "docs" / "e71" / "run_manifest.json"
HOLDOUT_SHORTLIST: Final[Path] = ROOT / "docs" / "e71" / "holdout_shortlist.md"
#: the last millisecond of the exploration window (docs/E71_PROTOCOL.md): later bars are the holdout
EXPLORATION_END: Final[str] = "2023-01-31T23:59:59.999Z"
#: the ids a run of E-71 may register under (section 3.2); every other id is refused here, before the CLI is called
ADMITTED_IDS: Final[tuple[str, ...]] = ("H1", "H3-dev", "H4-dev", "E71")
#: the id of every new construct (an overlay, a control), and of nothing else
CONSTRUCT_ID: Final[str] = "E71"
#: section 3.2: the id a catalog strategy runs under when nothing wraps it. A strategy is filed under its own
#: family's train-only lane and under no other id, so that "never relabelled" is a check and not a habit.
FAMILY_IDS: Final[Mapping[str, tuple[str, ...]]] = {
    "bos_choch": ("H1",),
    "buy_hold": ("H1",),
    "donchian_20_55": ("H1",),
    "tsm_12_1": ("H1",),
    "flat": ("H1", "H3-dev"),  # the zero yardstick of a coin (H1) and of the union (H3-dev)
    "rank_carry": ("H3-dev",),
    "rank_carry_buffered": ("H3-dev",),
    "naive_carry": ("H3-dev",),
    "market_ew": ("H3-dev",),
    "market_vol_targeted": ("H3-dev",),
    "btc_buy_hold": ("H3-dev",),
    "rank_momentum": ("H4-dev",),
    "rank_momentum_buffered": ("H4-dev",),
    "naive_momentum": ("H4-dev",),
}
#: E-76: the strategies added to the catalog after E-71 ran (family H7, ``cts.strategies.lowvol``). They are not in the
#: catalog this launcher checks an entry against (:func:`e71_strategy_ids`), so an entry naming one is refused as it was
#: before they existed, with the same words: E-71 is closed, and a new strategy is never run under its ids
ADDED_AFTER_E71: Final[frozenset[str]] = frozenset(LOWVOL_STRATEGY_CLASSES)
#: the module a child process runs: the CLI, or the overlay runner for an entry that names an overlay
CLI_MODULE: Final[str] = "cts.backtest"
OVERLAY_MODULE: Final[str] = "cts.research.e71_overlay_run"
#: never on a command line this launcher builds (section 2 rule 1)
NEVER_PASSED: Final[tuple[str, ...]] = ("--split", "--splits", "--unlock-test")
HARNESSES: Final[tuple[str, ...]] = ("set", "single")
#: steps whose run directories stay uncompressed (compared file by file with ``e49_compare.py``)
UNCOMPRESSED_STEPS: Final[frozenset[str]] = frozenset({"smoke", "reference"})
COMPRESS_SUFFIXES: Final[tuple[str, ...]] = (".csv", ".jsonl")
COMPRESS_MIN_BYTES: Final[int] = 4096
LOG_NAME: Final[str] = "e71_launcher_log.jsonl"
LOCK_NAME: Final[str] = "e71_launcher.lock"
MAX_CONSECUTIVE_FAILURES: Final[int] = 3

EXIT_DONE: Final[int] = 0
EXIT_INCOMPLETE: Final[int] = 1
EXIT_REFUSED_TO_START: Final[int] = 2
EXIT_DISK: Final[int] = 4

#: what an attempt ended as; the CLI's exit codes 0, 1, 2 and 3, and a child that left any other way
COMPLETED: Final[str] = "completed"
FAILED: Final[str] = "failed"
BAD_INPUT: Final[str] = "bad_input"
REFUSED: Final[str] = "refused"
KILLED: Final[str] = "killed"
INTERRUPTED: Final[str] = "interrupted"  # a start record without its end record: the launcher itself died
OUTCOME_OF_EXIT: Final[Mapping[int, str]] = {0: COMPLETED, 1: FAILED, 2: BAD_INPUT, 3: REFUSED}

_TRIAL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

#: runs one CLI invocation: (the arguments after ``-m cts.backtest``, the stdout file, the stderr file) → exit code
Executor = Callable[[Sequence[str], Path, Path], int]


class LauncherError(RuntimeError):
    """The launcher refuses to start, or an entry of the manifest is not one it may run."""


# --------------------------------------------------------------------------------------
# the manifest
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Entry:
    """One run of a manifest (``docs/e71/build_run_manifest.py`` writes the fields)."""

    order: int
    trial_id: str
    step: str
    harness: str
    strategy: str
    variant: str
    symbol: str | None
    symbols_file: str | None
    start: str
    end: str
    warmup_bars: int
    exchange_step_sizes: bool
    costs: str
    risk_config: str
    execution_config: str
    hypothesis_id: str
    purpose: str
    condition: Mapping[str, object] | None
    reproduces: str | None
    #: descriptions the evaluation reads; the launcher runs nothing differently for them
    window: str = ""
    envelope: str = ""
    tier: str | None = None
    #: an overlay of ``cts/strategies/overlays.py`` on the strategy: ``{"name": …, "params": {…}}`` (Phase 3)
    overlay: Mapping[str, object] | None = None
    #: ``primary`` or ``neighbour`` for an overlay value (the addendum's table); empty otherwise
    role: str = ""

    @property
    def overlay_name(self) -> str | None:
        return None if self.overlay is None else str(self.overlay.get("name", ""))

    @property
    def overlay_params(self) -> dict[str, str]:
        raw = {} if self.overlay is None else self.overlay.get("params", {})
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, Mapping) else {}

    @property
    def overlay_label(self) -> str:
        """``vol_scaled:0.60``, ``regime_gate``, or ``""`` without an overlay: what tells a variant from its base."""
        if self.overlay is None:
            return ""
        values = ",".join(self.overlay_params.values())
        return f"{self.overlay_name}:{values}" if values else str(self.overlay_name)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> Entry:
        def text(key: str) -> str:
            value = raw.get(key)
            if not isinstance(value, str) or not value:
                raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: {key!r} must be a non-empty string")
            return value

        def optional(key: str) -> str | None:
            value = raw.get(key)
            if value is not None and not isinstance(value, str):
                raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: {key!r} must be a string or null")
            return value

        def integer(key: str) -> int:
            value = raw.get(key)
            if isinstance(value, bool) or not isinstance(value, int):
                raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: {key!r} must be an integer")
            return value

        condition = raw.get("condition")
        if condition is not None and not isinstance(condition, Mapping):
            raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: 'condition' must be an object or null")
        step_sizes = raw.get("exchange_step_sizes")
        if not isinstance(step_sizes, bool):
            raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: 'exchange_step_sizes' must be true or false")
        overlay = raw.get("overlay")
        if overlay is not None and not (isinstance(overlay, Mapping) and isinstance(overlay.get("name"), str)):
            raise LauncherError(f"manifest entry {raw.get('trial_id')!r}: 'overlay' must be an object with a name")
        return cls(
            order=integer("order"),
            trial_id=text("trial_id"),
            step=text("step"),
            harness=text("harness"),
            strategy=text("strategy"),
            variant=text("variant"),
            symbol=optional("symbol"),
            symbols_file=optional("symbols_file"),
            start=text("start"),
            end=text("end"),
            warmup_bars=integer("warmup_bars"),
            exchange_step_sizes=step_sizes,
            costs=text("costs"),
            risk_config=text("risk_config"),
            execution_config=text("execution_config"),
            hypothesis_id=text("hypothesis_id"),
            purpose=text("purpose"),
            condition=condition,
            reproduces=optional("reproduces"),
            window=optional("window") or "",
            envelope=optional("envelope") or "",
            tier=optional("tier"),
            overlay=overlay,
            role=optional("role") or "",
        )


def load_manifest(path: Path) -> list[Entry]:
    """The entries of a manifest in run order; duplicate ids or orders are an error."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LauncherError(f"cannot read the manifest {path}: {exc}") from exc
    runs = raw.get("runs") if isinstance(raw, dict) else None
    if not isinstance(runs, list) or not runs:
        raise LauncherError(f"{path}: expected an object with a non-empty 'runs' list")
    entries = sorted((Entry.from_mapping(r) for r in runs), key=lambda e: e.order)
    for name, values in (("trial_id", [e.trial_id for e in entries]), ("order", [e.order for e in entries])):
        if len(set(values)) != len(values):
            raise LauncherError(f"{path}: duplicate {name} values")
    return entries


# --------------------------------------------------------------------------------------
# what may run
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WindowPolicy:
    """Section 2 rule 1: inside the train split, and inside the exploration window while the holdout is closed."""

    train_start_ms: int
    train_end_ms: int
    exploration_end_ms: int
    holdout_open: bool = False

    @classmethod
    def load(cls, *, holdout_open: bool = False) -> WindowPolicy:
        train = Splits.load().get("train")
        exploration_end_ms = parse_utc(EXPLORATION_END)
        if not train.start_ms < exploration_end_ms < train.end_ms:
            raise LauncherError("the exploration window does not lie inside the train split of config/splits.json")
        return cls(train.start_ms, train.end_ms, exploration_end_ms, holdout_open)

    @property
    def last_ms(self) -> int:
        return self.train_end_ms if self.holdout_open else self.exploration_end_ms

    def check(self, start: str, end: str) -> None:
        try:
            start_ms, end_ms = parse_utc(start), parse_utc(end)
        except ValueError as exc:
            raise LauncherError(str(exc)) from exc
        if end_ms <= start_ms:
            raise LauncherError(f"the window {start} → {end} is empty")
        if start_ms < self.train_start_ms or end_ms > self.train_end_ms:
            raise LauncherError(
                f"the window {start} → {end} does not lie inside the train split "
                f"({format_utc(self.train_start_ms)} → {format_utc(self.train_end_ms)})"
            )
        if end_ms > self.last_ms:
            raise LauncherError(
                f"the window {start} → {end} reads the holdout (after {EXPLORATION_END}), which stays closed until "
                f"{HOLDOUT_SHORTLIST.relative_to(ROOT)} is committed"
            )


def e71_strategy_ids() -> tuple[str, ...]:
    """The catalog as E-71 ran it: :func:`~cts.strategies.catalog.strategy_ids` without :data:`ADDED_AFTER_E71`."""
    return tuple(s for s in strategy_ids() if s.split("/", 1)[0] not in ADDED_AFTER_E71)


def check_entry(entry: Entry, policy: WindowPolicy, *, root: Path = ROOT) -> None:
    """Raise :class:`LauncherError` unless ``entry`` is a run this launcher may make."""
    label = f"manifest entry {entry.trial_id!r}"
    if not _TRIAL_ID.match(entry.trial_id):
        raise LauncherError(f"{label}: the trial id may hold letters, digits, '.', '_' and '-' only")
    if entry.hypothesis_id not in ADMITTED_IDS:
        raise LauncherError(f"{label}: id {entry.hypothesis_id!r} is not one of {', '.join(ADMITTED_IDS)}")
    if entry.strategy in TSM_STRATEGY_CLASSES:
        raise LauncherError(f"{label}: {entry.strategy!r} is a strategy of the closed family H5 and is never run")
    if f"{entry.strategy}/{entry.variant}" not in e71_strategy_ids():
        raise LauncherError(f"{label}: {entry.strategy}/{entry.variant} is not in the strategy catalog")
    if entry.overlay is None:
        family = FAMILY_IDS.get(entry.strategy, ())
        if entry.hypothesis_id not in family:
            raise LauncherError(
                f"{label}: {entry.strategy} runs under {' or '.join(family)}, its own family's id, "
                f"not {entry.hypothesis_id}: nothing is relabelled under another id"
            )
    else:
        if entry.hypothesis_id != CONSTRUCT_ID:
            raise LauncherError(f"{label}: an overlay run registers under {CONSTRUCT_ID}, not {entry.hypothesis_id}")
        if entry.harness != "set":
            raise LauncherError(f"{label}: an overlay runs through the symbol-set harness")
        name = entry.overlay_name
        if name in (BOOK_BRAKE, BOOK_LAGGED):
            expected: set[str] = {"theta"} if name == BOOK_BRAKE else {"bars"}
            if not is_portfolio_strategy(entry.strategy):
                raise LauncherError(f"{label}: {name} wraps a book, and {entry.strategy} is not one")
        elif name == REPLAY:
            expected = {"source", "shift"}
            if entry.strategy != REPLAY_BASE:
                raise LauncherError(f"{label}: {REPLAY} wraps {REPLAY_BASE}, not {entry.strategy}")
            source, shift = entry.overlay_params.get("source", ""), entry.overlay_params.get("shift", "")
            if not _TRIAL_ID.match(source) or not shift.isdigit():
                raise LauncherError(f"{label}: {REPLAY} takes the trial id of a run and a whole number of bars")
        elif name in OVERLAYS or name in CONTROLS:
            key = OVERLAY_PARAMETER[name]
            expected = set() if key is None else {key}
            if is_portfolio_strategy(entry.strategy):
                raise LauncherError(f"{label}: {name} wraps a single-symbol strategy, and {entry.strategy} is a book")
            if (name, entry.strategy) in EXCLUDED_CELLS:
                raise LauncherError(
                    f"{label}: {name} on {entry.strategy} is not run: {EXCLUDED_CELLS[name, entry.strategy]}"
                )
        else:
            raise LauncherError(f"{label}: unknown overlay {name!r}")
        if set(entry.overlay_params) != expected:
            raise LauncherError(f"{label}: {name} takes exactly {sorted(expected)}, got {sorted(entry.overlay_params)}")
    if entry.harness not in HARNESSES:
        raise LauncherError(f"{label}: harness {entry.harness!r} is not one of {', '.join(HARNESSES)}")
    if entry.harness == "single" and (entry.symbol is None or entry.symbols_file is not None):
        raise LauncherError(f"{label}: a single-symbol run names a symbol and no symbols file")
    if entry.harness == "set" and (entry.symbols_file is None or entry.symbol is not None):
        raise LauncherError(f"{label}: a set run names a symbols file and no symbol")
    for name in (entry.symbols_file, entry.risk_config, entry.execution_config):
        if name is not None and (Path(name).is_absolute() or not (root / name).is_file()):
            raise LauncherError(f"{label}: {name!r} is not a file of the checkout")
    try:
        costs = Decimal(entry.costs)
    except InvalidOperation as exc:
        raise LauncherError(f"{label}: costs {entry.costs!r} is not a number") from exc
    if not costs.is_finite() or costs <= 0:
        raise LauncherError(f"{label}: costs {entry.costs!r} must be positive")
    if entry.warmup_bars < 0:
        raise LauncherError(f"{label}: warmup_bars must not be negative")
    try:
        policy.check(entry.start, entry.end)
    except LauncherError as exc:
        raise LauncherError(f"{label}: {exc}") from exc


def build_argv(entry: Entry, *, data_dir: Path, registry: Path, artifacts_dir: Path, trial_id: str) -> list[str]:
    """The arguments of one attempt of ``entry`` under ``trial_id``: of ``python -m cts.backtest``, or of the overlay
    runner when the entry names an overlay (:func:`module_of`)."""
    argv = ["--strategy", entry.strategy]
    if entry.variant != "default":
        argv += ["--variant", entry.variant]
    if entry.overlay is not None:
        argv += ["--overlay", str(entry.overlay_name)]
        for key, value in sorted(entry.overlay_params.items()):
            argv += ["--overlay-param", f"{key}={value}"]
    if entry.symbols_file is not None:
        argv += ["--symbols-file", entry.symbols_file]
    if entry.symbol is not None:
        argv += ["--symbol", entry.symbol]
    argv += ["--start", entry.start, "--end", entry.end, "--warmup-bars", str(entry.warmup_bars)]
    argv += ["--costs", entry.costs]
    if entry.exchange_step_sizes:
        argv.append("--exchange-step-sizes")
    argv += ["--risk-config", entry.risk_config, "--execution-config", entry.execution_config]
    argv += ["--hypothesis-id", entry.hypothesis_id, "--purpose", entry.purpose, "--trial-id", trial_id]
    argv += ["--data-dir", str(data_dir), "--registry", str(registry), "--artifacts-dir", str(artifacts_dir)]
    forbidden = [flag for flag in NEVER_PASSED if flag in argv]
    if forbidden:
        raise LauncherError(f"manifest entry {entry.trial_id!r}: {forbidden} must never be passed")
    return argv


def module_of(argv: Sequence[str]) -> str:
    """The module that runs a command line of :func:`build_argv`."""
    return OVERLAY_MODULE if "--overlay" in argv else CLI_MODULE


# --------------------------------------------------------------------------------------
# the state of earlier attempts
# --------------------------------------------------------------------------------------


def read_log(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    out: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            if isinstance(record, dict):
                out.append(record)
    return out


def append_log(path: Path, record: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def attempts_by_entry(log: Sequence[Mapping[str, object]]) -> dict[str, list[tuple[str, str]]]:
    """Per manifest trial id, its attempts in order as ``(attempt id, outcome)``; an attempt that was started and
    never ended is ``interrupted``."""
    order: dict[str, list[str]] = {}
    outcome: dict[str, str] = {}
    for record in log:
        base, attempt = str(record.get("base_trial_id", "")), str(record.get("trial_id", ""))
        if not base or not attempt:
            continue
        if record.get("event") == "start":
            order.setdefault(base, []).append(attempt)
            outcome[attempt] = INTERRUPTED
        elif record.get("event") == "end" and attempt in outcome:
            outcome[attempt] = str(record.get("outcome", KILLED))
    return {base: [(attempt, outcome[attempt]) for attempt in attempts] for base, attempts in order.items()}


def registry_has(registry: Path, trial_id: str) -> bool:
    """Whether the trial registry holds a row of ``trial_id`` (read-only; a registry that does not exist holds none)."""
    if not registry.is_file():
        return False
    con = sqlite3.connect(f"{registry.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return con.execute("SELECT 1 FROM trials WHERE trial_id = ?", (trial_id,)).fetchone() is not None
    except sqlite3.OperationalError:  # no table yet: nothing was ever registered
        return False
    finally:
        con.close()


def next_attempt_id(base: str, taken: Callable[[str], bool]) -> str:
    """``base``, else ``base-r2``, ``base-r3`` …: the first id no earlier attempt holds."""
    if not taken(base):
        return base
    n = 2
    while taken(f"{base}-r{n}"):
        n += 1
    return f"{base}-r{n}"


def condition_records(metrics: Mapping[str, object]) -> bool:
    """A conditional entry's test on the metrics of the trial it names: a drawdown halt, a stop or a daily-loss
    flatten (``halts`` > 0, ``stopped``, or a decision of source ``risk_flatten``)."""
    return (
        int(str(metrics.get("halts", 0))) > 0
        or bool(metrics.get("stopped", False))
        or int(str(metrics.get("risk_flatten_decisions", 0))) > 0
    )


@dataclass(frozen=True, slots=True)
class Plan:
    """What the launcher does with one entry now."""

    entry: Entry
    action: str  # run | done | refused | failed | exhausted | condition_not_met | waiting
    trial_id: str | None  # the id the next attempt registers under, or the completed attempt's
    reason: str = ""


def plan_entry(
    entry: Entry,
    attempts: Sequence[tuple[str, str]],
    *,
    taken: Callable[[str], bool],
    condition: Callable[[Entry], bool | None],
    max_attempts: int = 2,
    retry_failed: bool = False,
) -> Plan:
    for attempt, outcome in attempts:
        if outcome == COMPLETED:
            return Plan(entry, "done", attempt)
    if any(outcome == REFUSED for _, outcome in attempts):
        return Plan(entry, "refused", None, "refused by a guard; left out and listed for the owner")
    met = condition(entry)
    if met is None:
        return Plan(entry, "waiting", None, "the trial its condition names is not complete")
    if not met:
        return Plan(entry, "condition_not_met", None, "the trial its condition names records no halt, stop or flatten")
    registered = [a for a in attempts if a[1] in (FAILED, KILLED, INTERRUPTED)]
    if registered and registered[-1][1] == FAILED and not retry_failed:
        return Plan(entry, "failed", None, f"{registered[-1][0]} ended failed; not repeated without --retry-failed")
    if len(registered) >= max_attempts:
        return Plan(entry, "exhausted", None, f"{len(registered)} attempts did not complete")
    return Plan(entry, "run", next_attempt_id(entry.trial_id, taken))


# --------------------------------------------------------------------------------------
# compression of a finished run
# --------------------------------------------------------------------------------------


def _sha256(stream: IO[bytes] | gzip.GzipFile) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        digest.update(block)
    return digest.hexdigest()


def compress_run(run_dir: Path, *, min_bytes: int = COMPRESS_MIN_BYTES) -> dict[str, dict[str, object]]:
    """Gzip the large ``*.csv`` and ``*.jsonl`` files of ``run_dir``; each plain file is removed only after its
    ``.gz`` has been read back and hashes to the same content. Returns ``compressed.json``'s content."""
    record_path = run_dir / "compressed.json"
    record: dict[str, dict[str, object]] = {}
    if record_path.is_file():
        record = json.loads(record_path.read_text(encoding="utf-8"))
    for path in sorted(run_dir.iterdir()):
        if not path.is_file() or path.suffix not in COMPRESS_SUFFIXES or path.stat().st_size < min_bytes:
            continue
        target = path.with_name(path.name + ".gz")
        with path.open("rb") as plain:
            digest = _sha256(plain)
        # a ``.gz`` beside its plain file is what an interrupted call left: it is written again, never trusted
        with path.open("rb") as plain, target.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed:
                shutil.copyfileobj(plain, packed, 1 << 20)
        with gzip.open(target, "rb") as packed_back:
            if _sha256(packed_back) != digest:
                raise LauncherError(f"{target} does not read back as {path.name}; the plain file is kept")
        record[path.name] = {"sha256": digest, "bytes": path.stat().st_size, "gz_bytes": target.stat().st_size}
        record_path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        path.unlink()
    return record


# --------------------------------------------------------------------------------------
# running
# --------------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=30, check=False)


def is_committed(path: Path, *, root: Path = ROOT) -> bool:
    """The file is tracked and equal to its committed content."""
    if not path.is_file():
        return False
    tracked = _git(root, "ls-files", "--error-unmatch", "--", str(path)).returncode == 0
    return tracked and not _git(root, "status", "--porcelain", "--", str(path)).stdout.strip()


def head(root: Path = ROOT) -> tuple[str, bool]:
    """``HEAD`` and whether the tree is dirty, as the harness will record it (``cts.backtest.splits.git_sha``)."""
    sha = _git(root, "rev-parse", "HEAD")
    if sha.returncode != 0 or not sha.stdout.strip():
        raise LauncherError("not a git checkout: the commit of a run could not be recorded")
    return sha.stdout.strip(), bool(_git(root, "status", "--porcelain").stdout.strip())


def main_worktree(root: Path = ROOT) -> Path | None:
    """The main checkout of this repository (the first entry of ``git worktree list``)."""
    listing = _git(root, "worktree", "list", "--porcelain")
    for line in listing.stdout.splitlines():
        if line.startswith("worktree "):
            return Path(line.removeprefix("worktree ")).resolve()
    return None


def check_places(*, data_dir: Path, registry: Path, artifacts_dir: Path, root: Path = ROOT) -> None:
    """Section 2 rule 2: nothing is written to the data store, to the main checkout or to its registry."""
    data, reg, art = data_dir.resolve(), registry.resolve(), artifacts_dir.resolve()
    if "CTS_DATA_DIR" in os.environ:
        raise LauncherError("CTS_DATA_DIR is set; E-71 reads the store with --data-dir and never sets it")
    if not data.is_dir():
        raise LauncherError(f"the data store {data} is not a directory")
    for name, place in (("registry", reg), ("artifacts directory", art)):
        if place == data or data in place.parents:
            raise LauncherError(f"the {name} {place} lies inside the data store")
    main = main_worktree(root)
    if main is not None:
        if root.resolve() == main:
            raise LauncherError("no run starts from the main checkout: use a detached checkout of the commit")
        if reg == main / "state" / "trials.db":
            raise LauncherError("the main checkout's state/trials.db is never written by E-71")
    for name, place in (("registry", reg), ("artifacts directory", art)):
        if place == root.resolve() or root.resolve() in place.parents:
            raise LauncherError(f"the {name} {place} lies inside the run checkout: it is a scratch path outside it")


def watched_wait(
    child: subprocess.Popen[bytes],
    *,
    kill_below_bytes: int,
    free: Callable[[], int],
    poll_seconds: float = 5.0,
) -> int:
    """Wait for ``child``; terminate it when the free space falls below ``kill_below_bytes`` while it runs (its exit
    code is then the signal's, which the loop reads as ``killed``). A run that fills the volume takes every other
    process on the machine down with it; a killed run is repeated under a new id."""
    while True:
        try:
            return child.wait(timeout=poll_seconds)
        except subprocess.TimeoutExpired:
            if kill_below_bytes > 0 and free() < kill_below_bytes:
                child.terminate()
                return child.wait()


def child_executor(
    python: str,
    *,
    root: Path = ROOT,
    kill_below_bytes: int = 0,
    free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free,
) -> Executor:
    """Runs ``python -m cts.backtest`` (the overlay runner for an overlay entry) in ``root`` as a child process and
    waits for it, watching the free space of the volume its output goes to (:func:`watched_wait`)."""

    def execute(argv: Sequence[str], stdout: Path, stderr: Path) -> int:
        env = {k: v for k, v in os.environ.items() if k != "CTS_DATA_DIR"}
        command = [python, "-m", module_of(argv), *argv]
        with stdout.open("w", encoding="utf-8") as out, stderr.open("w", encoding="utf-8") as err:
            child = subprocess.Popen(command, cwd=root, env=env, stdout=out, stderr=err)
            try:
                return watched_wait(child, kill_below_bytes=kill_below_bytes, free=lambda: free_bytes(stdout.parent))
            except BaseException:
                child.terminate()
                child.wait()
                raise

    return execute


def completed_run_dir(base: str, attempts: Mapping[str, Sequence[tuple[str, str]]], artifacts_dir: Path) -> Path | None:
    """The run directory of the completed attempt of the manifest trial ``base``; ``None`` when there is none."""
    for attempt, outcome in attempts.get(base, ()):
        run_dir = artifacts_dir / "runs" / attempt
        if outcome == COMPLETED and (run_dir / "metrics.json").is_file():
            return run_dir
    return None


@dataclass(slots=True)
class Summary:
    """What one launcher invocation did, by manifest trial id."""

    ran: list[str]
    done_before: list[str]
    refused: list[str]
    not_completed: list[str]  # failed, killed, interrupted, out of attempts
    condition_not_met: list[str]
    waiting: list[str]
    stopped: str = ""  # why the loop ended early ("" when it did not)

    @property
    def exit_code(self) -> int:
        if self.stopped.startswith("disk"):
            return EXIT_DISK
        return EXIT_INCOMPLETE if self.not_completed or self.waiting or self.stopped else EXIT_DONE


def run_entries(
    entries: Sequence[Entry],
    *,
    policy: WindowPolicy,
    data_dir: Path,
    registry: Path,
    artifacts_dir: Path,
    execute: Executor,
    git_sha: str,
    dry_run: bool = False,
    min_free_bytes: int = 0,
    free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free,
    max_attempts: int = 2,
    retry_failed: bool = False,
    limit: int | None = None,
    root: Path = ROOT,
    say: Callable[[str], None] = print,
) -> Summary:
    """Run ``entries`` in order (module docstring). Every entry is checked before the first one starts."""
    for entry in entries:
        check_entry(entry, policy, root=root)
    log_path = artifacts_dir / LOG_NAME
    summary = Summary([], [], [], [], [], [])
    consecutive = 0
    for entry in entries:
        attempts = attempts_by_entry(read_log(log_path))

        def condition(e: Entry, known: Mapping[str, Sequence[tuple[str, str]]] = attempts) -> bool | None:
            if e.condition is None:
                return True
            run_dir = completed_run_dir(str(e.condition.get("if_trial", "")), known, artifacts_dir)
            if run_dir is None:
                return None
            return condition_records(json.loads((run_dir / "metrics.json").read_text(encoding="utf-8")))

        plan = plan_entry(
            entry,
            attempts.get(entry.trial_id, ()),
            taken=lambda t: registry_has(registry, t) or (artifacts_dir / "runs" / t).exists(),
            condition=condition,
            max_attempts=max_attempts,
            retry_failed=retry_failed,
        )
        if plan.action != "run":
            bucket = {
                "done": summary.done_before,
                "refused": summary.refused,
                "condition_not_met": summary.condition_not_met,
                "waiting": summary.waiting,
            }.get(plan.action, summary.not_completed)
            bucket.append(entry.trial_id)
            if dry_run or plan.action != "done":
                say(f"{entry.order:>4}  {plan.action:<17}  {entry.trial_id}  {plan.reason}".rstrip())
            if plan.action == "done" and not dry_run and entry.step not in UNCOMPRESSED_STEPS:
                # an invocation that died between a run's end and its compression left plain files: finish them
                compress_run(artifacts_dir / "runs" / str(plan.trial_id))
            continue
        assert plan.trial_id is not None
        argv = build_argv(
            entry, data_dir=data_dir, registry=registry, artifacts_dir=artifacts_dir, trial_id=plan.trial_id
        )
        if dry_run:
            say(f"{entry.order:>4}  {'run':<17}  {plan.trial_id}  python -m {module_of(argv)} {' '.join(argv)}")
            summary.ran.append(entry.trial_id)
            if limit is not None and len(summary.ran) >= limit:
                break
            continue
        logs = artifacts_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        free_before = free_bytes(artifacts_dir)
        if free_before < min_free_bytes:
            summary.stopped = f"disk: {free_before / 1e9:.2f} GB free, below the floor of {min_free_bytes / 1e9:.2f} GB"
            say(summary.stopped)
            break
        stdout, stderr = logs / f"{plan.trial_id}.stdout", logs / f"{plan.trial_id}.stderr"
        common: dict[str, object] = {
            "trial_id": plan.trial_id,
            "base_trial_id": entry.trial_id,
            "order": entry.order,
            "step": entry.step,
            "git_sha": git_sha,
        }
        append_log(log_path, {**common, "event": "start", "utc": format_utc(int(time.time() * 1000)), "argv": argv})
        started = time.monotonic()
        try:
            code = execute(argv, stdout, stderr)
        except KeyboardInterrupt:
            append_log(log_path, {**common, "event": "end", "outcome": KILLED, "exit_code": None, "by": "interrupt"})
            raise
        seconds = round(time.monotonic() - started, 1)
        outcome = OUTCOME_OF_EXIT.get(code, KILLED)
        end: dict[str, object] = {**common, "event": "end", "outcome": outcome, "exit_code": code, "seconds": seconds}
        run_dir = artifacts_dir / "runs" / plan.trial_id
        if outcome == COMPLETED and not (run_dir / "metrics.json").is_file():
            outcome = end["outcome"] = FAILED
            end["note"] = "exit 0 without metrics.json"
        end["free_bytes_before"], end["free_bytes_after"] = free_before, free_bytes(artifacts_dir)
        # the end record is written before the compression, so that a death during it never repeats a finished run
        append_log(log_path, {**end, "utc": format_utc(int(time.time() * 1000))})
        if outcome == COMPLETED and entry.step not in UNCOMPRESSED_STEPS:
            compressed = compress_run(run_dir)
            append_log(
                log_path,
                {
                    **common,
                    "event": "compressed",
                    "files": len(compressed),
                    "bytes": sum(int(str(c["bytes"])) for c in compressed.values()),
                    "gz_bytes": sum(int(str(c["gz_bytes"])) for c in compressed.values()),
                },
            )
        say(f"{entry.order:>4}  {outcome:<17}  {plan.trial_id}  {seconds:.0f} s")
        if outcome == COMPLETED:
            summary.ran.append(entry.trial_id)
            consecutive = 0
        elif outcome == REFUSED:
            summary.refused.append(entry.trial_id)
            consecutive = 0
        else:
            summary.not_completed.append(entry.trial_id)
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                summary.stopped = f"{consecutive} attempts in a row did not complete"
                say(summary.stopped)
                break
        if limit is not None and len(summary.ran) + len(summary.refused) + len(summary.not_completed) >= limit:
            break
    return summary


def select(entries: Sequence[Entry], *, steps: Sequence[str], only: Sequence[str]) -> list[Entry]:
    known_steps = {e.step for e in entries}
    known_ids = {e.trial_id for e in entries}
    unknown = [s for s in steps if s not in known_steps] + [t for t in only if t not in known_ids]
    if unknown:
        raise LauncherError(f"not in the manifest: {', '.join(unknown)}")
    return [e for e in entries if (not steps or e.step in steps) and (not only or e.trial_id in only)]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="e71_run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="a committed run manifest")
    p.add_argument("--data-dir", type=Path, required=True, help="the silver store, read and never written")
    p.add_argument("--registry", type=Path, required=True, help="the scratch trial registry of E-71")
    p.add_argument("--artifacts-dir", type=Path, required=True, help="the scratch artifacts directory of E-71")
    p.add_argument("--step", action="append", default=[], help="run only this step of the manifest (repeatable)")
    p.add_argument("--only", action="append", default=[], help="run only this trial id of the manifest (repeatable)")
    p.add_argument("--limit", type=int, default=None, help="stop after this many attempts")
    p.add_argument("--dry-run", action="store_true", help="print what would run and why; run and write nothing")
    p.add_argument("--min-free-gb", type=float, default=3.0, help="no run starts below this much free space")
    p.add_argument("--kill-below-gb", type=float, default=1.5, help="a run is terminated below this much free space")
    p.add_argument("--max-attempts", type=int, default=2, help="registered attempts per entry before it is given up")
    p.add_argument("--retry-failed", action="store_true", help="repeat an entry whose last attempt ended failed")
    p.add_argument("--python", default=sys.executable, help="the interpreter of the child processes")
    p.add_argument(
        "--holdout",
        action="store_true",
        help=f"admit windows of the holdout; refused unless {HOLDOUT_SHORTLIST.relative_to(ROOT)} is committed",
    )
    return p


def _on_sigterm(signum: int, frame: object) -> None:
    """A terminated launcher must not leave its child running: leave through the same path as an interrupt."""
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        manifest = args.manifest.resolve()
        entries = select(load_manifest(manifest), steps=args.step, only=args.only)
        if args.holdout and not is_committed(HOLDOUT_SHORTLIST):
            raise LauncherError(f"--holdout needs {HOLDOUT_SHORTLIST.relative_to(ROOT)} committed first")
        policy = WindowPolicy.load(holdout_open=args.holdout)
        sha, dirty = head()
        if not args.dry_run:
            if not is_committed(manifest):
                raise LauncherError(f"{manifest} is not committed: a manifest is fixed before its first run")
            if dirty:
                raise LauncherError("the checkout has uncommitted or untracked files: runs would be recorded -dirty")
            check_places(data_dir=args.data_dir, registry=args.registry, artifacts_dir=args.artifacts_dir)
            args.artifacts_dir.mkdir(parents=True, exist_ok=True)
            args.registry.parent.mkdir(parents=True, exist_ok=True)
        lock: IO[str] | None = None
        try:
            if not args.dry_run:
                lock = (args.artifacts_dir / LOCK_NAME).open("w", encoding="utf-8")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise LauncherError("another launcher holds the lock of this artifacts directory") from exc
            summary = run_entries(
                entries,
                policy=policy,
                data_dir=args.data_dir.resolve(),
                registry=args.registry.resolve(),
                artifacts_dir=args.artifacts_dir.resolve(),
                execute=child_executor(args.python, kill_below_bytes=int(args.kill_below_gb * 1e9)),
                git_sha=sha,
                dry_run=args.dry_run,
                min_free_bytes=int(args.min_free_gb * 1e9),
                max_attempts=args.max_attempts,
                retry_failed=args.retry_failed,
                limit=args.limit,
            )
        finally:
            if lock is not None:
                lock.close()
    except LauncherError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED_TO_START
    verb = "would run" if args.dry_run else "completed now"
    print(
        f"{len(entries)} entries selected at {sha}: {len(summary.ran)} {verb}, "
        f"{len(summary.done_before)} complete before, {len(summary.refused)} refused by a guard, "
        f"{len(summary.condition_not_met)} left out by their condition, {len(summary.waiting)} waiting on a condition, "
        f"{len(summary.not_completed)} not completed"
    )
    for name, ids in (("refused by a guard", summary.refused), ("not completed", summary.not_completed)):
        for trial_id in ids:
            print(f"  {name}: {trial_id}")
    return EXIT_DONE if args.dry_run else summary.exit_code


if __name__ == "__main__":
    sys.exit(main())
