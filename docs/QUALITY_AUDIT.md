# Quality audit (2026-11-10)

This is a professional-quality pass over the repository at main `b7d900f` (PR #40, E-62), on branch
`claude/quality-audit-skills-037c40`. The owner asked for it, and the orchestrator session briefed it. It changes no
behaviour: no numerics, thresholds, counts, guards, exit codes or printed text, no dependency, no protected file and
no existing assertion. Nothing was run on real data, no registry or data store was written, and nothing was installed
into the project's environment. Every finding below gives the file and line and the check that established it.
Anything that would change behaviour is listed as remaining work (section 5) and is not committed.

Sections 1 to 5 are the task session's (commits `1db7ad5` to `d8d533a`, which touch no CI file and no lint rule).
Section 6 is the orchestrator session's: on the owner's word it ran the dependency vulnerability audit, widened the
ruff rule sets, added an informational audit workflow, and tested the project settings file that section 5 drafts.

## 1. What the project is

- **Two things in one repository.** `bos_choch.pine` is a TradingView indicator (Break of Structure / Change of
  Character). `simulator/` is its Pine-faithful Python port, with a CLI that writes charts to `output/`. Its README
  section and code comments are in Persian. `cts/` is a research platform that asked whether that rule, and then four
  further families, has a defensible edge on Binance USDⓈ-M perpetual futures after realistic costs.
- **How it works.** Pipeline: Binance Vision files → bronze → silver Parquet → features → strategies → portfolio →
  risk (the only minter of orders) → OMS → a bar-driven fill simulator. Every backtest is a trial registered in a
  SQLite registry before its first bar. Every trial that reads the validation split counts (rule R1, `N` = 88, never
  reset). Hypotheses are pre-registered documents whose bytes are pinned by SHA-256, and the test split is locked.
- **State.** The family search is closed (`docs/decisions/program_closure.md`): H1, H3 and H4 FAIL, H2 withdrawn, H5
  closed before its freeze. Since E-57 to E-62 the code refuses new validation reads under them. No live or paper
  trading exists.
- **Who uses it and how work flows.** There is one owner, who writes in Persian and decides. An orchestrator Claude
  session plans, numbers tasks `E-NN`, verifies branches independently and opens PRs on the owner's word. Task
  sessions work one task per branch in a worktree, commit `E-NN (k): …`, never push, and leave hand-over notes. Records
  are append-only with dated blocks, and errata go in separate files. About 1,420 tests pin behaviour, documents and
  hashes. CI (one workflow) runs lint, format, types and the suite on every PR and on main.

## 2. Findings

**Critical:** none. I found no committed secret, no way to place a live order and no broken guard (2.1). Nothing was
reported to the orchestrator early.

### 2.1 Security

| # | Rank | Finding | Where | How verified | Status |
|---|---|---|---|---|---|
| S1 | — (sound) | **No live-order path.** No module imports `ccxt` (`grep` over `cts/`, `scripts/`, `simulator/`: only the test that forbids it). `cts/execution/` holds only the OMS, the book and the simulator. Network code is `urllib` GET only, to `data.binance.vision` and the public `fapi/v1/exchangeInfo`, which refuses any other URL (`cts/data/exchange_info.py:65`). `live_trading_enabled` defaults to `False` and nothing reads it (`cts/config/settings.py:37`; `tests/test_settings.py`, `tests/test_program_closure.py:186`). Strategies cannot import the risk engine, execution or ccxt (`tests/test_import_boundaries.py`). | as cited | read and grep | nothing to fix |
| S2 | — (sound) | **No secret in the tree or the history.** `.env*` is ignored except `.env.example`, which holds empty credentials. The credentials are `SecretStr` and redacted in `safe_dict`. | `.gitignore:8-9`, `.env.example` | `git grep` for key, token and private-key patterns. `git log --all -p -G "API_(KEY\|SECRET)=."` finds only a test fixture value (`from-file`). No `.env`, `.pem` or `.key` was ever added. | nothing to fix |
| S3 | — (sound) | **Input handling.** YAML is read with `yaml.safe_load` (`cts/config/loader.py:44`, `cts/validation/hypothesis_doc.py:57`). SQL is parameterised; the f-strings interpolate only fixed clauses (`cts/validation/registry.py:467,493`). Vision ZIPs are checksummed and read in memory with exactly one CSV member, and nothing is extracted to disk (`cts/data/binance_vision.py:625`). `subprocess` is used only for `git rev-parse` / `git status` with list arguments (`cts/backtest/splits.py:601`). | as cited | read | nothing to fix |
| S4 | important | **`ccxt` is a declared runtime dependency that nothing imports.** It brings `aiohttp`, `cryptography`, `coincurve`, `orjson` and others into every environment and CI run: attack surface and update churn for no use. `structlog` is declared and unused too. | `pyproject.toml:14,17` | `grep -rlE "^\s*(import\|from) (ccxt\|structlog)"` over `cts scripts simulator`: none | **fixed** in `1dc43d0` (E-63): both removed, with the 15 packages only they needed |
| S5 | nice-to-have | Actions are pinned by tag, not by commit SHA (`actions/checkout@v4`, `astral-sh/setup-uv@v6`). The workflow's `permissions: contents: read` is already minimal. | `.github/workflows/ci.yml:23,26` | read | remaining (5, item 7) |
| S6 | important | **Two locked dependencies have known vulnerabilities** (found by the orchestrator, section 6): `pillow` 12.3.0 has 39 advisories, fixed in 13.0.0, and `certifi` 2026.7.22 has 2, fixed in 2026.10.18. Exposure here is low: `pillow` arrives only through `matplotlib`, which writes the tear-sheet PNGs, and nothing in the tree opens an image it did not write; `certifi` is the CA bundle of the GET-only downloads. | `uv.lock` (`pillow`, `certifi`) | `pip-audit` 2.10.1 on the 79 distributions of the shared environment, 2026-11-10: "Found 41 known vulnerabilities in 2 packages" | **fixed** in `1dc43d0` (E-63): `pillow` 13.0.0, `certifi` 2026.10.23; `pip-audit` 2.10.1 on the new lock: "No known vulnerabilities found" |

### 2.2 Code quality

| # | Rank | Finding | Where | How verified | Status |
|---|---|---|---|---|---|
| Q1 | important | **Funding and mark data fail open.** The single-symbol harness catches *any* exception when it reads mark klines or funding and continues with none (`except Exception`). The set loader catches `DataIntegrityError`, which covers a corrupt or mis-ordered file as well as a missing one. A damaged funding file therefore gives a run with zero funding instead of a refusal. The test-split lock is **not** bypassed: the kline read for the same window comes first and raises the lock (`cts/data/loader.py:80`). | `cts/backtest/harness.py:267,271`; `cts/backtest/dataset.py:468,473` | read; the lock order checked in `loader.py` | **fixed** in `9a3e55a` (E-65): only "no silver data" falls back, every other failure refuses the run before registration; the suite's probe found 24 fallbacks, all a missing dataset, and the program's store reads clean for all 237 symbols over the recorded windows (section 5, item 1) |
| Q2 | nice-to-have | **Large modules and two parallel harnesses.** `cts/research/experiments.py` has 1,521 lines, `cts/backtest/portfolio.py` 1,496, `cts/research/campaign_h3.py` 1,406, `cts/backtest/harness.py` 935 and `splits.py` 950. The single-symbol and set harnesses repeat the event loop, the registration and the data loading. Q1's two different exception scopes come from that duplication. A restructure would have to prove byte identity on every recorded run, which costs more than it returns now that the search is closed. | as cited | `wc -l` | recommended only (5, item 9) |
| Q3 | nice-to-have | **Misleading names.** `campaign_h3.py` and `run_h3_campaign.py` run H3, H4 and H5. Renaming them would move pins, the README's commands and the records' citations. Leave the names. | `cts/research/campaign_h3.py`, `scripts/experiments/run_h3_campaign.py` | read | not changed, by design |
| Q4 | nice-to-have | **Stale or missing package docstrings.** `cts/backtest` said the harness "arrives with E-17", and `cts/research` named only E0–E7. Six packages had empty `__init__.py`. | `cts/*/__init__.py` | read | **fixed** in `0233cbb` |
| Q5 | nice-to-have | **Typing.** `mypy --strict` is clean on 93 files, with 12 `type: ignore`, each scoped to one error code (mostly `arg-type` on `**kwargs` construction). `tests/` is not type-checked: `mypy tests` stops at "Duplicate module named make_fixtures" (`tests/fixtures/vision/` and `tests/fixtures/listing/`). | `pyproject.toml [tool.mypy]` | ran `mypy`, `mypy tests` | remaining (5, item 8) |
| Q6 | nice-to-have | **Logging.** Only `cts/execution/oms.py` uses `logging`. The CLIs print their results, which their tests pin. That is adequate for research CLIs. Removing the unused `structlog` (S4) is the only change worth making. | as cited | grep | see S4 |
| Q7 | pitfall | **A docstring can fail the suite.** `tests/test_decided_families.py:739` scans every `.py` under `cts/` and `scripts/` for calls of the guards, with comments stripped but docstrings kept. A docstring in a new file that says `check_test_unlock(` fails that test. | as cited | read | recorded here and in the skills |

### 2.3 Testing and reliability

| # | Rank | Finding | Where | How verified | Status |
|---|---|---|---|---|---|
| T1 | important | **The suite is slow, and a few fixtures dominate.** On this Mac: 1,417 passed, 5 skipped in 814 s (`--durations=40`). The 40 slowest phases take 473 s (58 %). The module-scoped campaign fixtures of `test_campaign_h5.py` (77 s), `test_campaign_h4.py` (41 s) and `test_tsm_strategies.py` (40 s) alone take 158 s. CI takes 6–8 minutes per run (the last six runs: 5 m 43 s to 7 m 56 s). | `tests/test_campaign_h5.py:421`, `tests/test_campaign_h4.py:342`, `tests/test_tsm_strategies.py:85,280,424,429` | baseline run, `gh run list` | **fixed** in `3cea07b` and `cdfeba5` (E-64): `pytest-xdist`, `--dist loadfile`; locally 327–410 s serial, 116–170 s with 3 workers, every outcome identical (section 5, item 3) |
| T2 | important | **Local Hypothesis runs are not deterministic.** `tests/conftest.py` said "deterministic database-free runs so CI and local results agree". That holds only with `CI` set, where Hypothesis's CI defaults apply (derandomized, no database). Locally the profile inherits random examples and the `.hypothesis/` database. Checked with Hypothesis 6.169.3 by loading the profile with and without `CI=true`. No result of the program depends on it, but a local run can draw an example that CI never does. | `tests/conftest.py:1-26` | probe in the scratchpad | docstring **fixed** in `ba743c9`. Making local runs derandomized is a test-setting change (5, item 5) |
| T3 | — (sound) | **No machine or order dependence found.** No test path names this Mac. The only environment read is `CTS_DATA_DIR`, for the five real-data tests, which skip without it. The test-split marker is redirected for every test (`tests/conftest.py`, autouse). After a full run, the worktree has no `state/`, `artifacts/`, `data/` or `output/`, only the ignored `.hypothesis/`. | `tests/test_bar_columns.py:41`, `tests/test_daily_universe.py:190` | grep; `git status --ignored` after the run | nothing to fix |
| T4 | nice-to-have | **What runs nowhere.** The five real-data tests run neither in CI nor in a default local run, so nothing checks them routinely. There is no coverage measurement, so untested code is invisible (section 4). | as cited | baseline run | remaining (5, item 4) |
| T5 | nice-to-have | A stale test docstring: `tests/test_import_boundaries.py` said `cts/strategies` would be created by E-13. | `tests/test_import_boundaries.py:11-13` | read | **fixed** in `ba743c9` |

### 2.4 Documentation and developer experience

| # | Rank | Finding | Where | How verified | Status |
|---|---|---|---|---|---|
| D1 | important | **No project guide for sessions.** Nothing in the tree stated the rules that the history and the memory directory carry: protected files, append-only records, the `HX` test family, the shared `.venv` and the commit shape. | — | read the tree and the memory directory | **fixed**: `CLAUDE.md` (`1db7ad5`), five skills (`ff48481`) |
| D2 | important | **Setup assumes `uv`.** There is no `requirements.txt` and no word on running without uv, which is the case on the owner's Mac. | `README.md` Setup | read; ran every CLI with the shared `.venv` | **fixed** in `b410507` (one paragraph; no pinned sentence touched) |
| D3 | — (sound) | **Every CLI's `--help` works**, from the root and from another directory, without `PYTHONPATH`: the ten scripts add the root to `sys.path`. `python -m cts.backtest --help` and `python -m simulator.run --help` work from the root. | `scripts/` | ran all twelve | nothing to fix |
| D4 | nice-to-have | **Three broken image links** in protected evidence files. `s4-base-buy_hold-1x.png`, `s4-base-donchian_20_55-1x.png` and `s4-base-tsm_12_1_long_short-1x.png` were never committed (`git log --all` has none). Only the two H1 PNGs exist. | `docs/decisions/gate_c_evidence/s4-base-*.md:75` | link check over every tracked `.md` | **recorded** in E-68 (2026-11-11): erratum G1 of `docs/decisions/gate_c_errata.md`, the evidence not edited; the donchian link is at line 76, the other two at line 75 (5, item 10) |
| D5 | nice-to-have | **Where a newcomer gets lost.** The README is mostly the program's dated history; the platform's purpose and commands come only after the Persian indicator guide. `docs/BACKTEST_PROTOCOL.md` has 1,341 lines and is pinned by phrase. `CLAUDE.md` now gives the short path. Restructuring the README would move pins. | `README.md`, `docs/BACKTEST_PROTOCOL.md` | read; pins in five test files | not changed |

### 2.5 Repository hygiene

| # | Rank | Finding | Where | How verified | Status |
|---|---|---|---|---|---|
| H1 | important | **`.DS_Store` was not ignored.** It shows as untracked in the main checkout's root, `config/`, `cts/` and `tests/`, so one `git add .` would commit it. | `.gitignore` | `git status --short` in the main checkout | **fixed** in `14169d1` |
| H2 | — (sound) | No tracked cache, bytecode or editor file. `data/`, `state/`, `artifacts/`, `output/`, `.env*`, caches and `/.claude/worktrees/` are ignored. `.claude/skills/` is tracked. | `.gitignore` | `git ls-files`, `git check-ignore -v` | nothing to fix |
| H3 | — (sound) | **`simulator/` is tracked and documented.** It has six modules, the README's Persian "Local Simulator" section, `docs/PINE_PARITY.md` and six test files. `cts/features/structure.py` imports its engine. `yfinance` is an optional extra used only by `simulator/run.py --symbol`. | `simulator/`, `pyproject.toml:25-27` | `git ls-files`, grep | nothing to fix |
| H4 | nice-to-have | `pytest` and `hypothesis` are runtime dependencies, not `dev` group ones. | `pyproject.toml:19-20` | read | **fixed** in `1dc43d0` (E-63), with S4 |

### 2.6 CI

The one workflow, `.github/workflows/ci.yml`, runs on pushes to main, on pull requests and by hand. It installs
Python from `.python-version`, checks that `uv.lock` matches `pyproject.toml`, syncs the locked environment with all
extras, and runs `ruff check`, `ruff format --check`, `mypy` (the configured files: `cts`, `simulator`, `scripts`) and
`pytest -q`. It has a 20-minute timeout, read-only permissions and cancels superseded PR runs. **It does not:** audit
dependencies for known vulnerabilities, measure coverage, run tests in parallel, type-check `tests/`, or run the five
real-data tests. Note that `mypy cts scripts`, the command in several briefs, checks 87 files and leaves out
`simulator/`. CI's plain `mypy` checks 93. `CLAUDE.md` gives the latter.

### 2.7 Persian content

Persian text appears in the README's first half (the indicator and simulator guide, 941 Arabic-script characters
with 16 zero-width non-joiners), in `bos_choch.pine`'s comments, and in `simulator/engine.py`, `html_report.py`
(the chart's labels) and `run.py`. It also appears as **quoted owner's words** in six records under `docs/decisions/`,
in `docs/BACKTEST_PROTOCOL.md`, in `docs/HYPOTHESIS_H3_ERRATA.md` and in five test files that pin those quotations. The
script is consistent: Persian ی and ک throughout, and no Arabic ي or ك in any file (counted over every tracked
file). Every quotation carries an English gloss. The split is deliberate and consistent: the indicator's user-facing
text is Persian, and the platform's code, records and commits are English.

### 2.8 Areas of a generic audit that do not apply

The repository has no web UI, no service and no public site. **Visual design, accessibility, SEO and responsive
layout do not apply**, so I report no findings for them. The one rendered page, the simulator's local `chart.html`,
is a debugging aid opened from disk. There are no users other than the owner, so there is also no authentication,
session or multi-tenant concern.

## 3. Fixed on this branch

| Commit | What |
|---|---|
| `1db7ad5` | `CLAUDE.md`: what the project is, the commands, the map of `cts/`, the rules, and the task flow (D1) |
| `ff48481` | `.claude/skills/`: `verifying-a-change`, `preregistration-rules`, `changing-pinned-behaviour`, `task-commits-and-records`, `running-on-real-data` (D1) |
| `0233cbb` | package docstrings of `cts/` (Q4) |
| `14169d1` | `.gitignore`: `.DS_Store` (H1) |
| `ba743c9` | the docstrings of `tests/conftest.py` and `tests/test_import_boundaries.py` (T2, T5) |
| `b410507` | `README.md` Setup: running without uv, and the pointer to `CLAUDE.md` (D2) |

## 4. Tooling: what would earn its keep

Recommendations only. Nothing was installed.

1. **Parallel tests, `pytest-xdist`. Recommended.** Mature (pytest-dev). It directly answers T1. Use `--dist
   loadfile`, so that each module-scoped campaign fixture is built once in one worker. Use `-n 4` on the CI runner and
   `-n 2` on this 8 GB Mac. Before adopting it, run the suite once with it in a scratch environment and check that the
   counts and every byte-identity test are unchanged. The suite looks safe for it: every registry and marker is
   per-test (T3). Cost: one dev dependency and one CI flag. Expect the CI run to fall from 6–8 min to about 3. The
   skew is the limit: one fixture takes 77 s.
2. **Dependency vulnerability audit, `pip-audit` (PyPA), as a CI step or a weekly job. Recommended.** The lock has 83
   packages, including network and crypto libraries. Run it on `uv export --frozen` output so that it audits exactly
   the lock. Removing `ccxt` (S4) shrinks what it has to watch. Cost: one job, and occasional advisories to triage.
3. **Coverage, `coverage.py` / `pytest-cov`. Recommended once, then optional.** A single measured run would show
   untested code (T4) at no ongoing cost. A coverage gate in CI would invite tests written for the number, and this
   suite is built around pins and behaviour. Measure, do not gate.
4. **Pre-commit hooks. Not recommended now.** CI already runs ruff and the format check, sessions run them by hand
   (`verifying-a-change`), and the main risk here is editing a protected file. A hook would need maintaining on a
   machine without uv. A small local check that `git diff --cached --name-only` touches no protected path would be the
   useful hook, if one is ever wanted.
5. **Stricter ruff rule sets. Measured, not recommended wholesale.** On this tree (ruff 0.17.0, `--statistics`),
   `RET`, `PIE`, `TID`, `A`, `G` and `LOG` report **0** findings, so adding them to `select` changes no file and only
   guards new code. Every other set reports findings: `C4` 16, `PERF` 16, `PTH` 34, `ISC` 36, `SIM` 49, `TC` 250,
   `T20` 381, `RUF` 1,004, `PL` 1,158, `PT` 1,891, `S` 5,081. Their fixes touch pinned or byte-compared code, so they
   are not worth it. `S` (bandit) would mostly flag the `urllib` calls that
   already carry reasoned `noqa: S310`. `D` (pydocstyle) would fight the house style. `SIM` and `RET` would churn
   working code whose bytes some reviews compare. If anything, consider `PT` (pytest style) for new tests only.
6. **A type-checker language server, `pyright` / `basedpyright`. Optional, editor-side only.** `mypy --strict` is the
   gate and is clean. A second checker in CI would overlap and disagree on edge cases. Fixing the `tests/` mypy error
   (Q5) with `explicit_package_bases`, or renaming one `make_fixtures.py`, gives more for less.

## 5. Remaining work, in priority order

Items marked **(owner)** need the owner's decision. Each item is one task with its own number.

1. **(owner) Q1: make funding and mark reads fail closed on integrity errors** in both harnesses. Keep "no dataset at
   all → fall back with `mark_missing`" (`docs/BACKTEST_PROTOCOL.md` §9.2), and refuse a corrupt file. This is a behaviour change. Measure first with a probe over the suite and the recorded runs
   (`changing-pinned-behaviour`).
   **Done in `9a3e55a` (E-65, 2026-11-11).** Both harnesses fall back only on the loader's "no silver data" error,
   recognised as the set loader's kline read recognises it; a mis-ordered or duplicated file and a null price or
   rate refuse the run with the damaged kline file's exception, before the trial is registered (the CLI exits 1 with
   the traceback, as for a damaged kline file). Measured first: under a probe that refused nothing the whole suite
   made 226 mark and funding reads with 24 failures, every one "no silver data", so no existing test moved (1417 + 37
   new = 1454 passed, 5 skipped). On the program's data store, read only, all 237 symbols over 2019-10-24 →
   2025-05-31 (the earliest recorded warm-up to the end of validation) read without an error for both datasets, 237
   of the 275 recorded trials reproduce their `data_manifest_hash` on those files, and the other 38 record fills and
   funding that a swallowed failure would have removed, or made no decision: no recorded run can have rested on the
   fallback (`docs/decisions/program_closure.md` §9, E-65). The duplication of the data loading (Q2) stays.
2. **(owner) S6, S4, H4: one dependency task.** Raise `pillow` to 13.0.0 or later and `certifi` to 2026.10.18 or
   later (S6; `uv lock --upgrade-package pillow --upgrade-package certifi`, nothing else moved), **remove the unused
   `ccxt` and `structlog` dependencies**, and move `pytest` and `hypothesis` to the `dev` group. This edits
   `pyproject.toml` and `uv.lock` and needs uv, which this Mac does not have. Afterwards the whole suite must give the
   same counts and every byte-identity test must pass, and the shared `.venv` has to be rebuilt from the new lock. The
   import-boundary test keeps forbidding `ccxt` either way. Stage 5 (live) would add it back on purpose. Until this is
   done the weekly run of the audit workflow (section 6) is red.
   **Done in `1dc43d0` (E-63, 2026-11-10).** The lock went from 83 to 66 packages: `pillow` 12.3.0 → 13.0.0,
   `certifi` 2026.7.22 → 2026.10.23, `ccxt`, `structlog` and the 15 packages only they needed removed, no other
   version moved. An environment built from the new lock gives the suite's counts of main (1417 passed, 5 skipped)
   and a clean ruff, format check and mypy. A scratch probe rendered the tear-sheet scenario of
   `tests/test_tearsheet.py` with both locks: every file of the run directory, the markdown and the PNG are
   byte-identical, except `trial.json`, which differs between two runs of the same lock too. `pip-audit` 2.10.1 on
   the new lock finds no known vulnerability, so the weekly run of the audit workflow is no longer red from these two
   packages once this lands. The shared `.venv` is still to be rebuilt from the new lock after the merge.
3. **(owner) T1: adopt `pytest-xdist`** (section 4 item 1), after one scratch run proves identical counts. This is a
   CI change and a dependency.
   **Done in `3cea07b` and `cdfeba5` (E-64, 2026-11-11).** `pytest-xdist` 3.8.0 is in the `dev` group. The re-lock
   added it and `execnet` 2.1.2 and moved nothing else (66 → 68 packages). The same commit raised the `certifi` floor
   to `>=2026.10.18`, the fix version of S6, and the locked `certifi` stays 2026.10.23. CI's test step is now
   `uv run pytest -q -n auto --dist loadfile`, and every other step is as it was. `-n` is not in `addopts`, so a
   single test or a debugging run stays serial. Measured on this Mac (8 GB, 8 cores), one run at a time, in one
   environment built from main's lock and then synced to the new one, which only added the two packages:

   | Run | Wall time | Pages swapped out during the run (per minute; `vm_stat`) | Outcome against the serial run |
   |---|---|---|---|
   | serial (the reference, before E-64 (1)'s lock was synced) | 410 s | 340,156 (49,778) | 1,422 ids: 1417 passed, 5 skipped |
   | `-n 2 --dist loadfile` | 196 s | 242,428 (74,212) | identical |
   | `-n 3 --dist loadfile` | 143 s | 90,092 (38,067) | identical |
   | `-n 4 --dist loadfile` | 152 s | 348,020 (138,286) | identical |
   | `-n 3`, repeat 1 | 158 s | 220,220 (84,160) | identical |
   | `-n 3`, repeat 2 | 116 s | 17,220 (8,984) | identical |
   | `-n 3`, repeat 3 | 140 s | 133,356 (57,563) | identical |
   | `-n 3`, on the branch tip | 170 s | 373,604 (131,860) | identical |
   | serial, on the tip, right after | 327 s | 202,168 (37,095) | identical |

   The Mac swapped during every run, the serial one included. It swaps about 9,300 pages a minute at rest, because of
   the other applications open, so the times vary from run to run. Four workers were slower than three and swapped
   hardest, so the local command is `-n 3 --dist loadfile`. On the tip, run back to back, it took 170 s against 327 s
   serially; across all the runs it was 1.9 to 3.5 times faster.
   "Identical" means the same set of test ids, the same outcome for each, the same skip reason for each of the five
   skips, the same totals and no warning in any run. Each run had its own junit report, compared test by test with the
   serial one. The serial run's 87 test files hold 360 s of test time, and the longest file
   (`tests/test_campaign_h4.py`) takes 39 s, so on this Mac memory limits the worker count, not the skew.

   Shared state, read before the runs. There are no session-scoped fixtures, and the module-scoped ones are built once
   per file, in the file's worker. The autouse fixture of `tests/conftest.py` and `hx_governed` resolve to each
   test's own temporary directory, and every xdist worker has its own base temporary directory. No test writes into
   the checkout: after every run `git status --short` was clean, and the only ignored directory a run left was
   `.hypothesis/`. That example database is
   shared by the workers of a local run. With `loadfile` each Hypothesis test runs in exactly one worker, so no two
   processes write the same key, and in CI the `CI` variable turns the database off. No test needed a fix. The CI
   time of the parallel step is for the orchestrator to add from the PR's run.
4. **Done on 2026-11-11 (section 7):** one coverage measurement. The item read: **Section 4 item 3: take one coverage measurement.** (Item 2, `pip-audit` in CI, is done: section 6.)
5. **Done in E-66 (2026-11-11):** the `cts` profile is derandomized and database-free everywhere, with
   `HYPOTHESIS_PROFILE=cts-explore` for the profile as it was (`tests/test_hypothesis_profile.py`). The item read:
   **T2: derandomize local Hypothesis runs** (`derandomize=True`, `database=None` in the `cts` profile), so that local
   and CI runs draw the same examples. This is a test-setting change: run the suite once before and after.
6. **Measured on 2026-11-11 (section 8):** the real-data tests ran once and passed. The item read: **Run the five real-data tests on a schedule** against the data store (`CTS_DATA_DIR` set by the owner or the
   orchestrator, read-only), so that they are not silently skipped forever.
7. **Done in E-66 (2026-11-11):** both workflows use `actions/checkout` at `11d5960` (v4.4.0) and
   `astral-sh/setup-uv` at `d0cc045` (v6.8.0), with the version in a comment. Since 2026-11-11 `.github/dependabot.yml` keeps them current, on the owner's word: GitHub Actions only, monthly, at
   most two open pull requests; the Python dependencies are not watched, because `uv.lock` moves only in a task of
   its own. The item read: **S5: pin the two actions by commit SHA** (a CI change).
8. **Measured on 2026-11-11 (section 8):** type-checking `tests/`. The item read: **Q5: make `tests/` type-checkable** (`explicit_package_bases`, or rename one `make_fixtures.py`). Then decide
   whether CI checks it.
9. **Q2: no restructuring of the harnesses** while the search is closed. If a later family reopens work, share the
   data-loading function between the two harnesses first, since Q1 came from that split.
10. **Done in E-68 (2026-11-11):** the erratum is written, `docs/decisions/gate_c_errata.md` (G1), on the owner's
    «کار های باقی مانده را انجام بده تا تمام شود» ("do the remaining tasks until it is finished"); the evidence files
    and `gate_c.md` are not edited, the effect on the verdict and the counts is none, and no image is made: the
    committed evidence keeps no per-bar series, the run directories are gone, and a rerun of H1 on validation is
    refused. The item read: **D4: the three missing tear-sheet PNGs** are in protected evidence files. Recording
    them in an errata entry is the owner's call. Regenerating them would need the H1 runs' artifacts.
11. **Three changes drafted by the task session and not applied by it.** The orchestrator's addenda of 2026-11-10
    asked for them on a relayed widening of the mandate. Each changes permission settings or project config, so the
    task session left each for the owner's own word. The orchestrator session, which had that word, then acted on
    them (section 6): the ruff sets and the audit workflow are applied, and the settings file was tested and is
    **not** committed, because its rules had no effect. The drafts, as the task session wrote them:
    - **A project `.claude/settings.json` that denies edits to the files no task may change.** It is a guardrail
      against accidents, not a guarantee: a shell command can still write a file, and the hash pins stay the real
      check. Path rules use `Edit(…)`, which covers every file-writing tool, and `Read(…)`. In a project settings file a
      leading `/` anchors the path to the project root. Confirm that semantic in a fresh session before committing,
      by trying an Edit of one denied file. The draft lists files explicitly, never as globs, so that a new
      `config/registered_trials_*.json` or a new record under `docs/decisions/` stays writable. It leaves out
      `program_closure.md`, the errata files and `config/family_decisions.json`, which tasks append to:
      `Edit(/docs/HYPOTHESIS.md)`, `Edit(/docs/HYPOTHESIS_H2.md)` … `Edit(/docs/HYPOTHESIS_H5.md)` (frozen,
      withdrawn or closed; hashes in `config/preregistration*.json`); `Edit(/config/preregistration.json)`, `_h3.json`
      and `_h4.json` (the records); `Edit(/config/splits.json)` (the locked test split);
      `Edit(/config/historical_trials.json)` and the nine existing `Edit(/config/registered_trials_….json)` files
      (restored at every bootstrap); `Edit(/bos_choch.pine)`; `Edit(/docs/decisions/gate_c.md)`, `gate_c_h3.md`,
      `gate_c_h4.md`, `gate_c_h5.md`, `h3_freeze.md`, `h4_freeze.md` and `h5_freeze.md` (decided records); and
      `Read(/.env)`. A deny rule has no exception, so `Read(/.env.*)` would also block `.env.example`: list
      `.env.local` and the like by name instead. Keep `.claude/settings.local.json` untracked (add it to
      `.gitignore` with the file).
    - **An informational CI job `pip-audit`** on `uv export --frozen --no-hashes` output, run with `uvx pip-audit`, so
      that neither `pyproject.toml` nor `uv.lock` changes. Give it `continue-on-error: true`, its own job (not a step
      of `checks`), `permissions: contents: read`, and a schedule as well as PRs, because advisories appear without a
      code change. It can only be proven on the PR's own CI run.
    - **`RET`, `PIE`, `TID`, `A`, `G` and `LOG` added to `[tool.ruff.lint] select`.** There are 0 findings today
      (point 5 of section 4), and nothing in the tree changes.
12. Hygiene outside the repository (owner): 28 merged `origin/claude/*` branches remain
    (`docs/decisions/program_closure.md` §8), and the `.DS_Store` files in the main checkout can be deleted locally.

## 6. Added by the orchestrator session on the owner's word (2026-11-10)

During this pass the owner told the orchestrator **«هرکاری لازم هست رو اجازشو داری بکنی»** ("you have permission to
do whatever is necessary"). The orchestrator read it as covering the low-risk, reversible steps of this pass
(tooling, CI, lint strictness, project settings) and not the research rules: no protected file, no behaviour, no
dependency version and nothing deleted. On that word it did four things.

1. **The dependency vulnerability audit that section 4 recommends, run once** (finding S6). `pip-audit` 2.10.1 was
   installed into a throwaway virtual environment outside the repository and pointed at the 79 distributions of the
   shared environment, which it only read. Result: 41 known vulnerabilities in 2 packages, `pillow` 12.3.0 (39, fixed
   in 13.0.0) and `certifi` 2026.7.22 (2, fixed in 2026.10.18). Nothing was upgraded: that is a lock change (section
   5, item 2).
2. **`RET`, `PIE`, `TID`, `A`, `G` and `LOG` added to `[tool.ruff.lint] select`** in `pyproject.toml`. `ruff check .`
   reports no finding with them, so no other file changed; the dependency tables and `uv.lock` are untouched.
3. **`.github/workflows/audit.yml`: an informational `pip-audit` of the locked dependencies.** It exports `uv.lock`
   (`uv export --frozen --all-extras --no-hashes`) and audits it with an ephemeral, pinned `pip-audit`: weekly, by
   hand, and on pull requests that change `uv.lock`, `pyproject.toml` or the workflow itself. It is not a required
   check. On a pull request the audit step may fail without failing the job (`continue-on-error` at the step), so the
   check stays green and the findings are in the job summary. The weekly run fails while an advisory is open, which is
   the signal. `ci.yml` is unchanged. Its first run, on the pull request that lands this file (PR #41, head
   `0af185f`), exported the lock and reported the same 41 advisories in the same two packages as the local run. That
   run also showed that `continue-on-error` at the job leaves a red check on the pull request, which is why it sits at
   the step.
4. **The project settings file of section 5, item 11, tested and not committed.** A candidate
   `.claude/settings.json` was committed on a throwaway branch: 30 `Edit(/…)` deny rules (the list of item 11 plus
   `config/risk/phase1.yaml`, `config/risk/h3.yaml` and `config/execution/h3_research.yaml`), `Read(/.env)`, and one
   rule in the bare relative form. A fresh session was started in a worktree cut from that branch. Every operation
   the rules should have refused succeeded, in both path forms: an Edit of `docs/HYPOTHESIS.md`, a Write over
   `config/splits.json`, a Read of a dummy `.env`. A shell append to a frozen file was not blocked either. The session
   restored its tree and committed nothing. Why the rules had no effect was not established (the likeliest cause is
   that a desktop-app worktree session did not load the project's settings file), so the file would be a guardrail
   that guards nothing, and it is left out. The hash pins of the suite, locally and in CI, remain the check on the
   frozen files.

The orchestrator also corrected two statements in the task session's files after reading them against the repository:
merged remote branches stay on origin (`program_closure.md` §8), and the owner's local time is UTC+03:30.

## 7. One coverage measurement (2026-11-11)

Section 4, item 3, asked for a single measured run and no gate. It was taken by the orchestrator session on main
`c2d0366`, on a clean detached checkout: the whole suite once, serially, under `coverage` 7.17.2 with branch coverage
(`coverage run --branch --source=cts,simulator,scripts -m pytest -q`; 1459 passed, 5 skipped, 922 s under the
tracer). The tool was installed into a scratch directory and put on `PYTHONPATH`; the project's environment, the
lock and CI are unchanged, and nothing here is enforced.

| Scope | Statements | Lines covered | Branches covered |
|---|---|---|---|
| **All of `cts/`, `simulator/`, `scripts/`** | 14,279 | **93.9 %** | **85.1 %** (92.0 % combined) |
| `cts/analytics` | 1,907 | 96.0 % | 86.1 % |
| `cts/backtest` | 2,382 | 94.4 % | 85.1 % |
| `cts/config` | 235 | 96.6 % | 91.4 % |
| `cts/core` | 417 | 97.6 % | 91.3 % |
| `cts/data` | 1,511 | 94.0 % | 87.2 % |
| `cts/execution` | 779 | 96.3 % | 85.6 % |
| `cts/features` | 307 | 98.0 % | 95.1 % |
| `cts/portfolio` | 688 | 96.9 % | 91.7 % |
| `cts/research` | 1,282 | 93.6 % | 83.3 % |
| `cts/risk` | 799 | 96.5 % | 90.5 % |
| `cts/strategies` | 1,188 | 96.0 % | 88.2 % |
| `cts/validation` | 1,236 | 96.4 % | 86.7 % |
| `scripts` | 1,045 | 83.1 % | 69.0 % |
| `simulator` | 503 | 77.1 % | 72.7 % |

The least covered files with at least 40 statements: `scripts/max_swings_diff.py` (0 %, 67 statements: no test
imports it), `simulator/run.py` (40.2 %: the legacy CLI's `--symbol` path needs the optional `yfinance`),
`scripts/experiments/run_e1_to_e7.py` (45.5 %: H1's campaign, refused whole since E-60, so most of it can no longer
run), `scripts/build_symbol_registry.py` (75.0 %), `cts/risk/audit.py` (76.9 %), `cts/data/exchange_info.py` (79.8 %:
the network call itself is not exercised), `scripts/mark_vs_close.py` (84.1 %), `cts/data/vision_listing.py`
(84.9 %), `cts/backtest/__main__.py` (85.5 %). 27 of the 93 files have no missed line.

How to read it. The platform's own packages are each above 93 % of lines; what is thin is the two legacy or one-off
entry points and the code that talks to the network. The figures undercount in one way: a CLI that a test starts as
a separate process is not traced (only in-process calls of `main([...])` are). They are a map of where an untested
line may hide, not a target: a coverage gate would invite tests written for the number, and this suite is built
around pins and behaviour. Nothing was changed on the strength of these numbers.

## 8. Two more measurements (2026-11-11)

Taken by the orchestrator session on main `dd6cdec`, read-only: no code, test, lock or CI change, and no trial
registered outside the tests' temporary registries.

**The five real-data tests (section 5, item 6) ran once, and passed.** They split in two kinds. Two read the store
that `CTS_DATA_DIR` names (`tests/test_bar_columns.py`, `tests/test_daily_universe.py`): with the variable pointing at
the program's data store, the parallel suite on a clean detached checkout gave 1493 passed, 3 skipped instead of 1491
and 5. The other three look for `data/silver` inside the checkout itself (`tests/test_harness.py`, two in
`tests/test_structure_feature.py`), so they skip in every worktree and detached checkout and run only in the main
checkout, where the store lives: there the two files gave 31 passed and no skip. The store was the same before and
after (161,949 files, the same size, no file modified), and in the main checkout neither `state/trials.db` nor
anything under `state/` or `artifacts/` was written. So all five pass on today's data. They still run nowhere
routinely: CI has no data store, and a task session's worktree has neither `CTS_DATA_DIR` nor `data/`. Running them is
a manual step for the orchestrator after a change to the loaders, the bar columns or the structure features.

**What type-checking `tests/` would cost (section 5, item 8).** `mypy tests --explicit-package-bases` (the flag
removes the "Duplicate module named make_fixtures" stop) checks 103 files and reports **356 errors in 55 files** under
the project's strict settings. That is a refactoring of the tests, not a configuration change, and it is not started:
the suite's value here is in what it pins, and the code under `cts/`, `simulator/` and `scripts/` is already strict
and clean (93 files).

