# CLAUDE.md

Read this before working here. It holds rules and commands. The history lives in `docs/decisions/` and `git log`.

## What this is

- `bos_choch.pine`: a TradingView BOS/CHoCH indicator. `simulator/` is its Python port (Persian README section, Persian
  comments).
- `cts/`: a research platform for Binance USDⓈ-M perpetual futures, run under strict pre-registration. A hypothesis
  family is a frozen document (`docs/HYPOTHESIS*.md`) whose bytes are pinned by SHA-256. Every backtest is a trial
  registered in `state/trials.db`. Trials that read the validation split are counted (rule R1, `N` = 88, never reset).
  The test split is locked.
- State: the family search was **closed** (`docs/decisions/program_closure.md`) and reopened on 2026-11-25 for H7
  alone (E-75, below). H1, H3 and H4 are FAIL (decided in
  `config/family_decisions.json`), H2 was withdrawn and H5 closed before its freeze. The code refuses new
  validation-reading trials under them. No live or paper trading exists: no exchange client and no order path. Nothing
  reads `CTS_LIVE_TRADING_ENABLED`, which defaults to false.
- A seventh family, H7 on data after the test split, was proposed and declined on 2026-11-20 («نه، توقف», "no, stop";
  `docs/decisions/h7_proposal.md`), and opened on 2026-11-25 («H7 را باز کن», "open H7"): forward data only with the
  test split kept locked, betting against volatility β-balanced, E6 on the 3.5-year development window, small live
  only after R24 (the proposal's block of 2026-11-25). H7 has no document, record or trial yet; its freeze must come by
  2027-01-31 for its forward window to start on 2027-02-01, and the proposal's §3.2 rule binds now: nothing after
  2026-10-15 is fetched, opened or computed before the freeze. Since E-72 (2026-11-21) no window, run or fetch may
  reach past the test split's end (2026-10-15, read from `config/splits.json`): the loader, both harnesses,
  `python -m cts.backtest` (exit 3) and `scripts/backfill.py` (exit 3) refuse it under every id (the E-72 block of
  `docs/decisions/program_closure.md` §9; `tests/test_forward_data_guard.py`). Since E-75 (2026-11-25) one case is
  admitted, the program's first rule that admits what an earlier guard refused: a frozen, undecided, parsed document
  may declare `forward_window` in its §8.1 block (`cts/validation/hypothesis_doc.py`), and a trial under the family's
  own id whose window lies inside it, with everything it reads after the boundary, is admitted by both harnesses, the
  command and the loader inside a harness's run from a store, and counted under rule R1 (split `forward`). No document
  declares one until H7's freeze, so today nothing is admitted (the E-75 block;
  `tests/test_forward_window_declaration.py`). Since E-73 (2026-11-21) the code that reads the store's files without
  the loader refuses it too: the universe screen (`scripts/build_universe_screen.py`,
  exit 3), `scripts/funding_intervals.py` and `scripts/aggregate_quality_report.py` (exit 3, a month past it by its
  name) and `data_manifest_hash` (the E-73 block; `tests/test_direct_readers_forward_guard.py`, whose inventory a new
  direct reader of the store fails until it is decided). Since E-74 (2026-11-21) the universe screen also asks the
  test-split lock: a window that touches the test split is refused before any file is read, and
  `scripts/build_universe_screen.py` exits 3, so its last end month is 2025-05 (the E-74 block;
  `tests/test_universe_screen_test_split_lock.py`, which also records each direct reader's decision for the test split).
  After E-75 the backfill, `download` and these direct readers still refuse a forward span whatever is declared, except
  `data_manifest_hash` inside a harness's run from a store, for the window the loader admitted. Since E-77
  (2026-11-30) a document that declares a forward window decides on forward data only, as item 3 says: it never
  unlocks the test split, and no trial that reads the validation split is registered under it, under the family's own
  id or its `-dev` id (`ForwardOnlyFamilyError`, exit 3); train-only trials stay admitted under both ids, and the
  forward admission is unchanged (the E-77 block; `tests/test_forward_only_lock.py`).
- E-71 (2026-11-11 to 2026-11-18) evaluated the whole system on the train split only: no strategy and no loss-control
  candidate passed, no verdict changed and nothing is proposed for adoption (`docs/E71_REPORT.md`; the two dated E-71
  blocks of `docs/decisions/program_closure.md` §9). It fixed five defects and left five behaviours as they are by
  default (rule 8). Its scratch runs were deleted on the owner's word after a manifest of every file was committed
  (`docs/e71/evidence/scratch_deleted/`), so recomputing its evidence needs the runs made again.
- The owner writes in Persian. Code, tests, records and commit messages are in English. Records quote the owner's
  Persian words with an English gloss.

## Commands

The project uses uv and Python 3.13 (`.python-version`, `requires-python ==3.13.*`). CI runs
`uv sync --frozen --all-extras`, then `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and
`uv run pytest -q -n auto --dist loadfile` (`.github/workflows/ci.yml`). A second workflow, `audit.yml`, runs an
informational `pip-audit` of the lock: weekly, and on PRs that change the lock; it never blocks a PR.

**GitHub's CI does not run at present.** Since 2026-11-16 at the latest every Actions job of this repository ends
`failure` in two seconds with no step ("The job was not started because recent account payments have failed or your
spending limit needs to be increased"), and the owner cannot fix that for now. A red mark on a PR or on main is
therefore not a failed check. Do not wait for CI: run the four checks below on a clean detached checkout of the commit
(`verifying-a-change` skill, section 6). Main `67f2132`, the merge of E-71 (PR #53), was verified that way.

The owner's Mac has **no `uv`**. Use the main checkout's environment from any worktree, and never install into it,
because every worktree shares it:

```bash
PY=/Users/mhd84.ir/Desktop/github/indicator/.venv/bin
$PY/python -c "import cts; print(cts.__file__)"         # once: must be this checkout's cts/
$PY/python -m pytest -q -p no:cacheprovider -n 3 --dist loadfile   # whole suite, 2–3 min here: background, one at a time
$PY/python -m pytest -q -p no:cacheprovider              # the same suite serially, 5–14 min: a second look at a failure
$PY/python -m pytest -q -p no:cacheprovider tests/test_settings.py::test_no_env_means_live_disabled_and_no_credentials   # one test
$PY/ruff check .
$PY/ruff format --check .
$PY/python -m mypy                                       # [tool.mypy] files = cts, simulator, scripts (what CI checks)
```

- Expected: main's count as the last merged task's hand-over note gives it (**2158 passed, 5 skipped, 6 xfailed** when
  this line was written, 2026-11-30, at the last commit of E-77; main `1642804`, the merge of E-75 and E-76, gave 2135.
  E-75 wrote 2057 here, its own tip's count, which left out E-76's 78 tests). The five skips are real-data tests that need the data store;
  never set `CTS_DATA_DIR` to make them run. The six expected failures are deliberate proofs (rule 8). A change that
  adds tests raises the passed count, and no count may drop.
- The suite runs in parallel with `pytest-xdist` (E-64). `--dist loadfile` keeps each test file, with its
  module-scoped fixtures, in one worker. Every parallel run measured at E-64 (2, 3 and 4 workers) decided exactly what
  the serial run decided, test by test. `-n` is never in `addopts`, so a single test or a debugging run stays serial
  unless you ask. Three workers is the fastest setting this 8 GB Mac sustains: four were slower and swapped hardest.
  Only one suite runs at a time, parallel or not. If a test fails in a parallel run, run it again serially (that file,
  or the whole suite without `-n`) before you call it a finding, and report both results. An environment built from a
  lock older than E-64 has no `pytest-xdist`: there `-n` fails with "unrecognized arguments: -n", so run serially.
- `mypy cts scripts` checks 115 files and leaves out `simulator/`, so plain `mypy` (121 files) is the CI's check.
  `tests/` is not type-checked.
- CLIs: `python -m cts.backtest`, `scripts/*.py` and `scripts/experiments/*.py`. Each has `--help`, and the scripts add
  the repository root to `sys.path` themselves. `python -m simulator.run --fixture tests/fixtures/simple_bos_plus.csv`
  writes to `output/`, which is gitignored.

## Architecture (`cts/`)

The pipeline is data → features → strategies → portfolio → risk → OMS → execution. Every exchange between layers is a
frozen contract of `cts/core/types.py`.

| Package | What lives there |
|---|---|
| `core` | contracts (`Bar`, `Signal`, `OrderIntent`, `ApprovedOrder`, `Fill`), bar and funding time arithmetic |
| `config` | `settings.py` (env `CTS_*`, secrets as `SecretStr`), `loader.py` (YAML → frozen dataclasses with `config_hash`) |
| `data` | Binance Vision ingestion: checksummed raw ZIPs → bronze → silver Parquet; symbol registry and universe; GET-only public endpoints |
| `features` | causal structure signals (they wrap `simulator.engine`) and the regime classifier |
| `strategies` | H1 `bos_choch`, the baselines, the portfolio strategies of H3 `carry`, H4 `momentum` and H5 `tsm`, and `catalog.py` |
| `portfolio` | the Phase-1 allocator, the causal daily universe and the weights allocator |
| `risk` | `engine.py`, the **only** minter of `ApprovedOrder` (single-use nonces in `ledger.py`), the policy and the audit; four opt-in booleans of the risk file (rule 8) |
| `execution` | the OMS, position accounting and the bar-driven fill simulator. Simulation only |
| `backtest` | `harness.py` (one symbol), `portfolio.py` (symbol set), `splits.py` (**the family guards and the test-split lock**), the CLI `__main__.py` |
| `validation` | `registry.py` (trial registry, `bootstrap_registry`), `families.py` (id → document and record), `hypothesis_doc.py` (the §8.1 parser), the gate, the bootstrap and the deflated Sharpe ratio |
| `analytics`, `research` | metrics, decomposition, regimes, tear sheets; the kill experiments and the campaign runner `campaign_h3.py`; E-71's evaluation (`analytics/evaluation.py`), its launcher for train-split runs from a committed manifest (`research/e71_launcher.py`, `scripts/experiments/e71_run.py`) and its evidence tools (`research/e71_*.py`) |

`tests/test_import_boundaries.py` enforces the boundary: `cts/strategies` and `cts/portfolio` must never import
`cts.risk.engine`, `cts.execution` or `ccxt`.

## Rules

1. **Never edit, reformat, rename or move a protected file.** These are `docs/HYPOTHESIS.md`, `docs/HYPOTHESIS_H2.md`
   … `_H5.md`, `docs/HYPOTHESIS_ERRATA.md`, `docs/HYPOTHESIS_H3_ERRATA.md`, every existing file under `config/` and
   under `docs/decisions/`, and `bos_choch.pine`. Tests pin many of them by hash, so one whitespace change fails the
   suite and breaks a frozen record. The `docs/HYPOTHESIS_*_calibration/` directories are records of their date: leave
   them as they are.
2. **Records are append-only.** A record gets a new dated block at its end (for example `**E-62 (2026-11-10).**` at
   the end of `program_closure.md` §9). Tests pin the text above that block by hash. A wrong record gets an errata
   file (`docs/decisions/<record>_errata.md`, or an entry in `docs/HYPOTHESIS_<F>_ERRATA.md`) and the record itself is
   never corrected.
3. **No behaviour change without a task.** A behaviour change means a change to numerics, thresholds, counts, guards,
   CLI exit codes or printed text. Results are reproduced byte for byte. A guard only ever refuses more, never less.
   The one exception on record is E-75's forward window, on the owner's «H7 را باز کن» ("open H7") of 2026-11-25:
   it admits a window past the test split's end only under a frozen document that declares it (the E-75 block).
4. **Phrase pins.** `README.md`, `docs/BACKTEST_PROTOCOL.md` and other docs are pinned by phrase. You may add text to
   them, but leave a pinned sentence as it is. Never edit an existing test assertion to make your change pass, unless
   the task is to move that pin (see the `changing-pinned-behaviour` skill). The README's `--hypothesis-id` values are
   pinned to `{H3, H3-dev, H4, H4-dev}`.
5. **Never write** `config/test_split_opened.json`, the main checkout's `state/trials.db`, or the shared data store
   `/Users/mhd84.ir/Desktop/github/indicator/data`. Never set `CTS_DATA_DIR`. Run nothing on real data unless the task
   says so. `data/`, `state/`, `artifacts/`, `output/` and `.env*` stay untracked. Never touch `.claude/worktrees/`
   (other sessions' checkouts).
6. **Dependencies and CI.** Never change `pyproject.toml` dependencies, `uv.lock`, `.github/` or the ruff and mypy rule
   sets as a side effect. Propose such a change instead.
7. **Tests that need a validation read or a test-split unlock** use the undecided family `HX` through
   `tests/decided_helpers.py` (`undecided_family`, `undecided_document`, the `hx_governed` fixture). Never use the
   default id `H1`, which is decided. The bare `HX` with no document is for train-only runs.
8. **Known behaviours kept by default (E-71).** Six tests of `tests/test_e71_defects.py` are `xfail(strict=True)`
   proofs of behaviours the owner decided to keep by default (S1, S2, S3 twice, S4, S14; `docs/e71/defects/README.md`).
   Never make one pass: that is a behaviour change that could move a recorded number. Four of them have an opt-in
   boolean of the risk file (`leverage_counts_same_close_orders`, `flatten_until_flat`,
   `volatility_state_from_warmup`, `exits_decided_after_exception`; `docs/RISK_POLICY.md` §2). No risk file a recorded
   run reads sets one. Set one only in a new risk file, never in an existing one (rule 1).

## How work flows

- One task is one branch (`claude/<name>`) in its own worktree, numbered `E-NN` (E-71 was the last one used when this
  was written, 2026-11-18: check `git log`). The orchestrator session assigns the number, and a task starts on the
  owner's word.
- Commits: `E-NN (k): <path or subject> — <what and why>`, small, one concern each, with the attribution trailer. A
  guard change is usually three commits: (1) code plus new tests, (2) the moved pins, each with a `Moved at E-NN`
  reason, (3) the dated record block, the protocol and README sentences, and their pins.
- Verify before you report: the whole suite, ruff, the format check and mypy (`verifying-a-change` skill). Then write a
  hand-over note in the side-session notes folder the brief names.
- A task session never pushes and never opens a PR. The orchestrator verifies the branch on its own. The owner decides
  on a PR and its merge, which lands as a merge commit (`Merge pull request #NN`).

Project skills live in `.claude/skills/`: `verifying-a-change`, `preregistration-rules`, `changing-pinned-behaviour`,
`task-commits-and-records` and `running-on-real-data`.
