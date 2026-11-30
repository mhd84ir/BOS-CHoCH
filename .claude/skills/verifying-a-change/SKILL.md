---
name: verifying-a-change
description: How to verify a change in this repository before you report it or before a PR, with the exact commands, the expected counts and the scratch-probe method. Use it whenever you have edited anything under cts/, scripts/, simulator/, tests/ or a pinned document. Also use it when a brief says "verify", "check the branch", "run the suite" or "make sure nothing moved", and when you review another session's branch, even if nobody names this skill.
---

# Verifying a change

Results here are reproduced byte for byte, and the suite pins behaviour, documents and hashes. "Verified" means the
four checks below ran clean on the tip you report, and that you read the counts yourself. A green run of the files you
touched is not enough. The checks are cheap next to a broken frozen record found after a merge.

## 1. Use the right environment

The Mac has no `uv`. Every worktree uses the main checkout's environment, and nothing is ever installed into it.

```bash
PY=/Users/mhd84.ir/Desktop/github/indicator/.venv/bin
$PY/python -c "import cts; print(cts.__file__)"   # must print THIS worktree's cts/__init__.py
```

If the import shows another checkout, stop: you would be testing someone else's code. Run every command from the
worktree root.

## 2. The four checks

```bash
$PY/ruff check .
$PY/ruff format --check .
$PY/python -m mypy                      # the [tool.mypy] files: cts, simulator, scripts (what CI runs)
$PY/python -m pytest -q -p no:cacheprovider -n 3 --dist loadfile > "$SCRATCH/suite.txt" 2>&1; echo "exit=$?" >> "$SCRATCH/suite.txt"
```

- Run the suite **in the background**, and **never two suites at once**, parallel or not. They compete for memory and
  the Mac swaps. A background suite is lost if the desktop app quits, so check the output file and run it again.
- The suite runs in parallel with `pytest-xdist` (E-64). With three workers it takes 2–3 minutes on this 8 GB Mac
  (116–170 s at E-64, against 327–410 s serially in the same environment). Four workers were slower and swapped hardest.
  `--dist loadfile` keeps each test file, with its module-scoped fixtures, in one worker. `-n` is not in `addopts`,
  so a single file or test runs serially unless you ask.
- **Force a serial run** for a second look at a parallel failure: the same command without `-n 3 --dist loadfile`
  (5–14 minutes), or the failing file alone. Report both results. A test that fails only in parallel is a finding to
  explain, never one to retry away. An environment built from a lock older than E-64 has no `pytest-xdist`, and `-n`
  fails there with "unrecognized arguments: -n": run serially in it.
- Expected: main's count as the last merged task's hand-over note gives it (**2158 passed, 5 skipped, 6 xfailed**,
  exit 0, when this line was written, 2026-11-30, at the last commit of E-77; main `1642804`, the merge of E-75 and
  E-76, gave 2135. E-75 wrote 2057 here, its own tip's count, which left out E-76's 78 tests). The five skips are real-data
  tests that need the data store. Do not set `CTS_DATA_DIR` to make them run. The six expected failures are the
  `xfail(strict=True)` proofs of `tests/test_e71_defects.py` (S1, S2, S3 twice, S4 and S14): behaviours the owner
  keeps by default (`CLAUDE.md` rule 8). Never make one pass. Your count is that number plus the tests you added. A
  drop, a new skip, a seventh xfail, or one of the six failing because it now passes, is a finding to explain.
- `mypy cts scripts` checks 115 files and leaves out `simulator/`. Report plain `mypy` (121 files), because that is
  what CI runs.
- During development, run the relevant files first (`$PY/python -m pytest -q -p no:cacheprovider tests/test_splits.py`).
  The whole suite comes last.

## 3. Prove nothing protected moved

```bash
git diff --name-only main..HEAD
```

The list must not contain `docs/HYPOTHESIS*.md`, the two `_ERRATA.md` files, an existing file under `config/` or
`docs/decisions/`, `bos_choch.pine`, `pyproject.toml`, `uv.lock` or `.github/`, unless the task names that file. An
append-only record that the task extends (a dated block) is the one exception, and its prefix-hash pin must still pass.
Also run `git status --short`: the suite must leave the tree clean.

## 4. A scratch probe for anything the tests do not show

When you need a number the suite does not print (what a guard admits, what a run writes), use a probe script in your
scratchpad. It writes only to temporary directories and never to the program's registry or data store:

- Build registries and documents under `tempfile.mkdtemp()` or pytest's `tmp_path`. Pass the paths explicitly:
  `python -m cts.backtest`, both campaign scripts and `acceptance_gate.py` take `--registry` and `--artifacts-dir`
  (their defaults are `state/trials.db` and `artifacts/` of the current directory), and `backfill.py` takes
  `--data-dir` and `--state-dir`. A run keeps its approval ledger and OMS store under its own run directory.
- For a validation-read case, use the `HX` copies of `tests/decided_helpers.py`, never `H1` (decided).
- Count your checks and report how many ran and how many failed.

## 5. Report it

Report the tip SHA, the exact counts (`N passed, 5 skipped, 6 xfailed`), the exit code, the four checks, and what you
did *not* run (no real data, no campaign). If a check failed, quote its output. Never round a failure into "mostly
green".

## 6. When GitHub's CI does not run

Since 2026-11-16 at the latest no GitHub Actions job of this repository starts. Each run ends `failure` in about two
seconds with no step, and its annotation says: "The job was not started because recent account payments have failed or
your spending limit needs to be increased." The owner cannot fix that for now (2026-11-18: «من نمیتونم مشکل پرداخت رو
حل کنم پس روش وای نسا و ادامه بده», "I cannot solve the payment problem, so do not wait on it and continue"). So:

- **A red mark on a PR or on main is not a failed check.** Read the annotation before you call it one:
  `gh run view <run id> --json jobs` gives the job id, and
  `gh api repos/mhd84ir/indicator/check-runs/<job id>/annotations` gives the reason.
- **Do not wait for CI, and do not offer to run it again.** Run the four checks on a clean detached checkout of the
  commit in question, so that the result cannot depend on a worktree's untracked files:
  `git worktree add --detach "$SCRATCH/verify-<sha>" <sha>`. `git status --short --ignored` must be empty there before
  the checks. Run them with that directory as the working directory (the `import cts` line of section 1 must print
  that checkout), and `git status --short` must still be empty afterwards.
- **Say what that is not.** It uses the Mac's shared environment and not one built by `uv sync --frozen --all-extras`,
  it runs `-n 3` and not `-n auto`, and it runs on macOS and not on the CI's Ubuntu image.
- If a run shows real steps again, the billing was fixed and this section is out of date: say so in your report.

First use: main `67f2132` (the merge of PR #53, E-71) gave 1898 passed, 5 skipped, 6 xfailed in 375 s and the three
other checks clean (`docs/E71_REPORT.md`, section 24).

## Worked example (E-62, PR #40)

The task session ran the suite on its tip and got 1417 passed, 5 skipped. Independently, the orchestrator ran the
suite on tip `141e993`: 1417 passed, 5 skipped, exit 0, 675 s, with ruff, the format check and mypy clean. It then ran
its own probe on the branch, on temporary directories only: 64 checks of block shapes that read as frozen but that the
parser refuses, and none failed. The PR body's "Checks" section states exactly this, including that the five
real-data tests skip without `CTS_DATA_DIR`.
