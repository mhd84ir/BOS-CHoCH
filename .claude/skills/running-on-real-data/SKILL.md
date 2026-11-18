---
name: running-on-real-data
description: How to run anything on real market data in this repository without corrupting the evidence. It covers the clean detached checkout, the dry run first, the program registry and the shared data store, what the guards now refuse, and what is never run. Use it before any `python -m cts.backtest`, `scripts/experiments/run_h3_campaign.py`, `run_e1_to_e7.py`, `acceptance_gate.py` or `scripts/backfill.py` invocation that is not a unit test. Use it too whenever a brief says "run", "re-run", "reproduce", "campaign", "backfill" or "burn-in", or mentions `--data-dir`, `CTS_DATA_DIR` or `state/trials.db`.
---

# Running on real data

Every backtest is a **registered trial**. It is written to the registry before its first bar, and a validation read
counts under rule R1 for the rest of the program. A run you did not mean to make cannot be taken back. So the default
answer is **do not run**: a task that does not name a run makes none. These steps are for a brief that does.

## What is refused now, and stays refused

The family search is closed (`docs/decisions/program_closure.md`):

- **Validation reads under H1, H3 and H4** (decided FAIL, `config/family_decisions.json`) are refused by the harness
  (`DecidedFamilyError`) and by the campaign runner before planning (exit 2). `run_e1_to_e7.py` is refused whole.
- **Every trial under H5 and H5-dev** (closed) is refused, train-only included. **H2** is withdrawn.
- **The test split** (2025-06-01 → 2026-10-15) is locked. Never pass `--unlock-test`. `config/test_split_opened.json`
  must never exist.
- An id without a frozen, parsed document cannot read the validation split.

What still runs: **train-only** windows under `H1`, `H3-dev` and `H4-dev` (for example the burn-in 2020-08-01 →
2021-01-31), and anything on fixtures. Re-running a recorded run under a decided family is the owner's decision, not
yours.

## The shared resources

| Resource | Where | Rule |
|---|---|---|
| Data store | `/Users/mhd84.ir/Desktop/github/indicator/data` (about 2.5 GB, 237 symbols, 1 h; no daily klines) | read it with `--data-dir`; never write to it, never backfill into it, never set `CTS_DATA_DIR` |
| Program registry | `state/trials.db` of the main checkout | never written by a task unless the brief says so; use a scratch `--registry` |
| Run directories | `artifacts/runs/<trial_id>/` under `--artifacts-dir` | in your worktree or scratchpad, never in another session's |
| Decision runs of H3 and H4 | were `.claude/worktrees/h3-decision-run2/`, `h4-decision-run1/` | deleted on 2026-11-11 on the owner's word; the record is `docs/decisions/run_directories_deleted_2026-11-11.tsv` (names, sizes, hashes; no content) and `program_closure.md` §9 E-70 |

## The procedure

1. **A clean, detached checkout of the commit you run**, so that `git_sha` is not recorded `-dirty` while you edit:
   `git worktree add --detach "$SCRATCH/run-<sha>" <sha>`. Remove it afterwards.
2. **Dry run first**: `run_h3_campaign.py --dry-run …` prints every planned trial and its id and runs nothing. Check
   the window, the ids, the prefix and the count against the brief.
3. **Scratch registry and artifacts**: pass `--registry "$SCRATCH/trials.db" --artifacts-dir "$SCRATCH/artifacts"`.
   The registry is bootstrapped from the committed records on first open. A fresh one counts 88 / 275.
4. **One process first**: two runs started together on a fresh registry both bootstrap, and one fails at exit 3
   ("already registered"). Run one past registration, then run lanes in parallel.
5. **Memory**: this Mac has 8 GB. A 237-symbol burn-in run takes minutes and two at once run about 2.5 times slower.
   Never run a decision-window campaign alongside a suite.
6. **Report** every trial id you registered, its purpose, whether it read validation (it must not), and where its
   artifacts are.

## Worked example (the H4 burn-in, README)

This is a train-only run under `H4-dev`, admitted today:

```bash
python -m cts.backtest --strategy rank_momentum --symbols-file config/universe_screen.json \
  --start 2020-08-01 --end 2021-01-31T23:59:59.999Z --warmup-bars 2400 \
  --execution-config config/execution/h3_research.yaml --risk-config config/risk/h3_dev.yaml \
  --hypothesis-id H4-dev --purpose integration \
  --data-dir /Users/mhd84.ir/Desktop/github/indicator/data \
  --registry "$SCRATCH/trials.db" --artifacts-dir "$SCRATCH/artifacts"
```

The same command with `--split validation`, or under `--hypothesis-id H4`, is refused before a row is written. That is
the guard working, not a bug to work around.

## Many runs: what E-71 did (1,672 train-split runs)

E-71's launcher is `scripts/experiments/e71_run.py` (`cts/research/e71_launcher.py`). It is E-71's own: it admits the
ids `H1`, `H3-dev`, `H4-dev` and `E71` only (`E71` is an id with no document, which may run on the train split and
nowhere else). A new task copies its discipline, not its manifests:

- **A committed manifest, and nothing else.** Every run is an entry of a manifest committed before its first run
  (`docs/e71/run_manifest*.json`, each written by a `build_run_manifest*.py` beside it). `--dry-run` prints the plan.
  One process at a time, behind a lock file.
- **What it refuses before anything starts** (exit 2): a manifest that is not committed, a tree that is not clean, a
  start from the main checkout, the main checkout's `state/trials.db` as the registry, a registry or an artifacts
  directory inside the data store, `CTS_DATA_DIR` in the environment, a window outside the train split, and a strategy
  of the closed family H5. It never passes `--split`, `--splits` or `--unlock-test`. A refusal by a guard is logged,
  the entry is left out and the rest go on: nothing is retried under another id.
- **Keep the scratch registry and the artifacts in your worktree**, in its gitignored `state/` and `artifacts/`
  (`--registry <worktree>/state/<task>/trials.db --artifacts-dir <worktree>/artifacts/<task>`), and **not in the
  scratchpad**. The scratchpad is under `/private/tmp`, and macOS clears it within days: by 2026-11-16 four of
  E-71's five run checkouts were gone. Never tell the owner that something there is kept.
- **Count your own rows by their id prefix.** A scratch registry also holds the 275 bootstrap rows, 88 of them
  validation-reading. `SELECT … WHERE trial_id LIKE 'e71-%'`, never the whole table.
- **To show that a later code change moved nothing**, make a fixed set of runs again from a checkout that holds the
  change and compare them file by file with `scripts/experiments/e71_rerun_compare.py`. E-71 did it five times
  (`docs/e71/evidence/rerun/`): 97 of 97 runs identical, then 12 of 12 after each of the four opt-in rules.
- **Disk.** The launcher gzips a finished run's `*.csv` and `*.jsonl` (each verified by the SHA-256 of its content)
  and starts no run below its floor of free space (`--min-free-gb`). E-71's 1,672 run directories took 4.1 GB
  that way, for 46.8 GB of content.
- **Before run directories are deleted**, write a manifest of every file and commit it. E-71's scratch data was
  deleted on 2026-11-18 on the owner's word, asked by name, after `scripts/experiments/e71_scratch_manifest.py` had
  written `docs/e71/evidence/scratch_deleted/`: each file's SHA-256, size and path and, for a `*.gz` file, the hash
  of its content, by which a run made again is compared; the registry rows and the launcher's log lines that no
  earlier export held. Recomputing E-71's evidence now needs its runs made again (`docs/E71_REPORT.md`, section 25).
