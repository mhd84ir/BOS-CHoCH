# Errata to docs/HYPOTHESIS_H3.md (family H3)

`docs/HYPOTHESIS_H3.md` is frozen (E-48, 2026-10-28): its SHA-256 is recorded in `config/preregistration_h3.json`
and checked by the test-split unlock, by the registry's bootstrap and by `tests/test_h3_preregistration.py`.
Sections 1–12 are never edited. This file records, dated, every place where the implementation deliberately
deviates from the letter of the pre-registered text, why, and the measured size of the effect, and every
disclosure the freeze sheet (`docs/decisions/h3_freeze.md`) asked to be carried here. None of these entries
changes a hypothesis, a parameter, a threshold, a timeframe, a regime definition or a selection rule; a change
of any pre-registered quantity would instead be a new family with its own document (HYPOTHESIS.md, "Change
control"). The E-45 pre-flight under the complete `config/risk/h3.yaml` recorded zero actions of every §7.1–§7.6
limit on the burn-in (section 12.3's successor paragraph, `docs/HYPOTHESIS_H3_calibration/preflight_e45.txt`),
so no limit action is listed here. The file was created at the freeze with the three entries E1–E3 below and nothing
else; every later entry is dated and added by its own commit.

## E1 — 2026-10-28 — The rename instants were fixed by reading validation-period kline files outside any trial (sheet item D2)

**Pre-registered text (§0, §6).** "The burn-in window is the only data this document has looked at"; "no bar of
the validation split (2024-02-01 →) … has been read by anything of family H3" (the header of the draft).

**What happened (E-46, 2026-10-26; `docs/BACKTEST_PROTOCOL.md` §10.7 E-46 item 10; `config/symbol_registry.csv`
`source` column).** To fix the exact effective instants of the three renames of §7.6 (`EOSUSDT → AUSDT`,
`MATICUSDT → POLUSDT`, `FRONTUSDT → (none)`), the E-46 session read the silver 1h kline files of `EOSUSDT`,
`MATICUSDT` and `FRONTUSDT` for the months 2024-08 … 2025-05 — validation-period months — outside any trial,
through polars directly and not through the harness or the loader, using the `close_time_ms` and `volume`
columns only, to find each old name's last positive-volume bar (2025-05-21, 2024-09-04 and 2024-08-23). No price
path was read or used; no run, decision, statistic or registry row saw these files; the new names' instants
(`AUSDT`, `POLUSDT`) come from the committed universe file.

**Reason.** The rename history of the registry needs the instant at which an old name stops trading, and Vision
carries no rename notice; the instant is a timestamp, not a return.

**Measured effect.** None on any run: the derived listed windows of the three rows equal the ones
`cts/data/universe_registry.py` derives (a test pins it), so no set run reads other data and the old name is still
force-closed from the data (`data_ends`). The read is disclosed here because §0's provenance sentence is about
every read of the validation period, not only about runs.

## E2 — 2026-10-28 — The `TRADIFI_PERPETUAL` exclusion of §1.1 was absent from the code while the calibration ran (sheet item D5)

**Pre-registered text (§1, "Instruments"; §1.1 item 1; §13 item 5).** "`TRADIFI_PERPETUAL` contracts (stock and
commodity perpetuals listed from 2025-12, none inside the decision window) … are excluded by rule"; "the universe
rule excludes the kind by name (`cts/data/symbol_universe.py`)".

**What happened (found by the orchestrator on 2026-10-26 while running the §13 checks).** Nothing in the code read
the `contract_type` field: `cts/data/symbol_universe.py` classified a row's kind from the name suffix only
(`perpetual` / `settled`), so the 212 stock and commodity perpetuals of `config/symbol_universe.csv` were
`kind = perpetual`, and the universe rule of `cts/portfolio/universe.py` admits every perpetual with 60 days of
history, 20 observations and a positive median. The exclusion was a rule of the document, not of the code, during
every calibration run of §12, the E-45 pre-flight and the E-46 campaign.

**Implemented at the freeze (E-48, option (iii) of the sheet).** `cts/data/symbol_universe.py` classifies a row
whose exchangeInfo `contract_type` is `TRADIFI_PERPETUAL` as the kind `tradfi_perpetual` by that field (the
committed file of 2026-10-18 writes `perpetual` in the `kind` column; the reader classifies it by the field
anyway), `SymbolUniverse.symbols()` leaves the kind out by default, and
`cts/data/universe_registry.py::registry_from_universe` refuses such a symbol before any data is loaded, naming
§1.1. Tests on the committed file: 212 such rows, none admitted by `symbols()`, by the 237-symbol union of
`config/universe_screen.json` or by the registry derivation (`tests/test_symbol_universe.py`); a fixture row
exercises the build, the CSV round trip in both shapes and the refusal.

**Measured effect.** None on any run made before the freeze: every `TRADIFI_PERPETUAL` row has its first kline
and funding month in 2025-12 or later and an onboard date after 2025-05-31, so no burn-in run, no pre-flight, no
campaign run and no decision-window run could contain one; `config/universe_screen.json` is unchanged. The
exclusion matters for the test split (2025-06-01 → 2026-10-15), where 179 of them would otherwise pass the 60-day
history rule inside the split; the frozen text and the code now agree before any test-split run exists.

## E3 — 2026-10-28 — A single-symbol probe of the family guard read two decision-window days under the `H3-dev` id before the freeze (sheet item D6)

**Pre-registered text (§0).** "The burn-in window is the only data this document has looked at; the decision
window has been looked at by nothing of H3." (The frozen §0 makes the sentence exact; this entry is the record.)

**What happened (the orchestrator, 2026-10-24; registry rows created 2026-10-23T20:31Z; preserved in the main
checkout's `state/orchestrator_probes_2026-10-24.json`, registered at the freeze in
`config/registered_trials_orchestrator_probes_2026-10-24.json`).** While verifying E-47's family wiring against a
scratch registry, the orchestrator ran `probe-h3dev-train`: `buy_hold` on `BTCUSDT` alone, `--hypothesis-id
H3-dev`, window 2021-03-01 → 2021-03-02 — two days of H1's train split that lie inside H3's decision window
(2021-02-01 → 2025-05-31) — warm-up 8,760 bars, one fill, net +46.53 USD, `reads_validation = 0`, together with
its companion `probe-h1-val` (`flat`, `BTCUSDT`, one validation day 2024-03-01 under `H1`, which rule R1 counts:
the program-wide count is 39 at the freeze, not 38). No carry logic, no universe, no signal and no H3 strategy
ran, so no information about H3 came out of the probe; but the sentence of §0, to the letter, was not true of
a run that carried the `H3-dev` id.

**Reason.** The probe confirmed that a train-only `H3-dev` trial is admitted by the family guard
(`guard_family_may_register`) while a validation-reading one is refused; it tested the guard, not the family.

**Measured effect.** None on any H3 quantity: a buy-and-hold of BTCUSDT over 48 hours reads no funding
cross-section and ranks nothing. The row is in the program registry as a train-only `H3-dev` trial outside rule
R1's count (§13 item 2: every `H3` / `H3-dev` row has `reads_validation = 0`, this one included).

## E4 — 2026-10-30 — The first decision-window trial, `h3-h3a-1x`, was killed by the orchestrator at 36.6 % of the window for memory; it counts under rule R1 and produced no reading

**Pre-registered text (§8 rule R1; §9).** "`N` for T2 and T11 is `count_all()` … **39** before any H3 decision-window
run … Every decision-window trial of section 9 adds one." §9: "H3a and H3b at the primary configuration, 1× | 2 |
first; E0, E2, E1, E3, E8 and E9 are evaluated on these two runs before anything else is spent"; "Planned total
without a grid | 30 | `N` at the gate: 39 + 30 = 69 ≤ 100 → T2 at 0.05"; "Hard ceiling for H3, all purposes
included | 80 | … the 14 of slack are for crashed runs and retries, which count".

**What happened (the orchestrator, 2026-10-30; registry row `h3-h3a-1x`, created 2026-10-30T17:27:28Z, closed
2026-10-30T19:56:02Z).** On the user's word, the first decision-window campaign was started from a clean checkout of
the tag `h3-frozen` (a detached git worktree at `62728a0`, the main checkout's interpreter, `PYTHONPATH` set to the
worktree) against the program registry and the program data store: `scripts/experiments/run_h3_campaign.py --window
decision --hypothesis-id H3 --risk-config config/risk/h3.yaml --registry <main>/state/trials.db --data-dir
<main>/data`, `--dry-run` first (the plan matched §9: 2 decision runs, 5 baselines, ≤ 21 cost re-runs, 36 grid and 2
inverted runs conditional on survival; nothing written), then for real. The runner reported family H3 on 237 symbols,
the §8.1 decision window, warm-up 8,760 bars, exchange step sizes on from §8.1 `execution_flags` (219 symbols with a
step), `count_all` 39, H3 0 of 80, and registered the first run, `h3-h3a-1x` (`rank_carry`, default parameters, 1×
costs, `reads_validation = 1`, split `train+validation`, `git_sha` `62728a0`), which made the program-wide count 40.

The simulation advanced to the bar closing **2022-09-02T00:59:59.999Z** — 578 of the window's 1,581 decision days
(36.6 %), all of them inside H1's train split, seventeen months before the validation split begins (2024-02-01) — and
stopped advancing at about 18:25Z: the process's physical footprint had reached **14.2 GB on the 8 GB machine**, swap
was exhausted (9.4 of 10 GB), free disk had fallen from 16 to 12 GiB and the process sat in page wait. The
orchestrator paused it (`SIGSTOP`, 18:29:18Z) to stop the swap growth, diagnosed the cause from the code at the tag,
reported, and on the user's decision ("stop it") killed it (`SIGKILL`, 19:55:06Z, exit 137). A signal does not reach
the harness's failure path (`cts/backtest/harness.py` marks a row `failed` only from `except Exception`), so the row
was left `running` and the orchestrator closed it with `TrialRegistry.complete("h3-h3a-1x", "failed", error=…)`; the
`error` column carries the times, the memory figures, the last audited bar and the statement that nothing was read.

**What was and was not read.** At the tag, `cts/backtest/dataset.py::load_market_data_set` reads every symbol's
klines, mark bars and funding for the **whole** run window into memory before the first bar is simulated (it calls
`require_unlocked(warm_start, end_ms)` and loads each symbol's window in one pass) — the validation months 2024-02 →
2025-05 included, as for every decision-window trial, which is why such a trial carries `reads_validation = 1` from
its registration. The simulation consumed bars up to 2022-09-02 only. **No result file, metric, statistic, Sharpe,
drawdown, trade list, `per_bar.csv`, plot or summary was produced, and nothing was read by anybody**: the only
outputs are the partial `artifacts/runs/h3-h3a-1x/audit.jsonl` of the campaign worktree (97,316,411 bytes, 10,046
lines, last `ts_ms` 1662080399999), the OMS and approvals databases of the same run directory and a three-line
stdout log; the orchestrator looked at the last audit line's keys and timestamp, at the file sizes and at the table
names of the two databases, at nothing else, and reports no number from them here.

**Cause (code, not data or configuration).** The harness holds every symbol's bars for the whole window as tuples of
`Bar` objects (six `Decimal` fields each) plus per-symbol mark-bar dictionaries and funding tuples, and appends one
`PerBarRow` per symbol-bar to `result.per_bar`, consumed only after the loop (`cts/backtest/portfolio.py`,
`cts/backtest/harness.py`). The decision window has 37,944 hours against the burn-in's 4,416 for the same symbol
union, about 8.6 times as many; the burn-in calibration, the E-45 pre-flight and the E-46 campaign never exercised
this scale, and neither did the `--dry-run`, which loads no data. The fix is an engineering change of the harness's
memory model (task E-49) with no change to any pre-registered quantity, rule or output: `docs/HYPOTHESIS_H3.md` stays
byte-identical and `config/preregistration_h3.json` keeps verifying.

**Reason the trial stays in the registry.** Rule R1 has no exclusions, and §9 names crashed runs and retries as what
the ceiling's slack is for, "which count". The row is kept with status `failed` and is never removed or renamed; the
re-run of the same pre-registered configuration is a new trial under a new id (`trial_id` is unique).

**Measured effect.** On the gates: `N` is **40** before the first completed decision run instead of 39, so §9's
arithmetic reads 40 + 30 = **70** ≤ 100 (T2 stays at 0.05), 88 with the first grid (≤ 100), 106 with the second
(> 100 → T2 at 0.01, which §9 already pre-registered at 105). H3 has spent 1 of its 80; the slack for crashed runs
and retries is 13. The T2 / T11 thresholds at N = 40 are not recomputed here: the step from 38 to 39 at the freeze
moved them in the second decimal only (`power_dsr_h3_e48.txt`), 39 → 40 is a step of the same size, and the gate reads
`N` from `count_all()` at evaluation time in any case. On H3's content: none — no quantity of H3's performance exists
from this trial, so the two decision runs, when they complete, remain the first reading of E0, E2, E1, E3, E8 and E9,
as §9 orders. On the record: the failed row must exist in every fresh registry, not only in this machine's
`state/trials.db`, or rule R1's count would depend on the checkout; it is therefore exported as stored (every registry
field, the error text included) to `config/registered_trials_h3_decision_2026-10-30.json`, imported at bootstrap like
every `config/registered_trials_*.json`, so that a fresh registry's `count_all()` is 40 (75 rows across all splits);
`docs/BACKTEST_PROTOCOL.md` §5 and the tests that pin the bootstrap count move with it.

## E5 — 2026-11-02 — The tenth grid trial, `h3r2-grid-h3b-l3n30q30`, was killed with the orchestrator's session when the desktop app was restarted, at 33.4 % of its window; it counts under rule R1 and produced no reading

**Pre-registered text (§9; §2).** "Decision-window grid, 18 points, for the first qualifying variant (section 2) | ≤ 18
| only after E1–E5, E8, E9 passed; `N` = 87 → T2 at 0.05"; "Hard ceiling for H3, all purposes included | 80 | … the 14
of slack are for crashed runs and retries, which count". §2: the grid "is a fragility measurement and never a
selection". §9's campaign order: "… E5 (regimes, years) → the burn-in grid (E6 kill only) → the decision-window grid of
one variant → E6/T7 → inverted runs (T10) → E7 (T1, T2, T11) → the gate".

**What happened (the orchestrator, 2026-11-02; registry row `h3r2-grid-h3b-l3n30q30`, created 2026-11-02T20:57:41Z,
closed 2026-11-02T21:19:41Z).** The second decision-window campaign (errata E4 records the first attempt) had been
running since 2026-10-31T13:49Z from a clean detached checkout of `main` at `5627a20` (the merge of E-50) against the
program registry and the program data store, with the trial prefix `h3r2`: the 28 base trials of §9 completed by
2026-11-01T19:17Z, H3a failed E4 and H3b passed E1–E5, E8 and E9, so the runner spent the 18-point grid of H3b (§2: the
grid of the first qualifying variant) from 2026-11-01T21:02Z. Nine grid points had completed when the Claude desktop
app was restarted at about **21:11Z on 2026-11-02**. The campaign process was a child of the Claude Code session that
had launched it and was killed with that session's process tree (the launcher's Bash task returned exit 144; the
harness did not fail, the orchestrator did not decide anything, and the user had restarted the app to free the 8 GB
machine's memory). The tenth grid trial, `h3r2-grid-h3b-l3n30q30` (`rank_carry_buffered`, lookback 3 days, `top_n` 30,
entry quantile 30 %, exit 50 %, 1× costs, `reads_validation = 1`), had reached the bar closing
**2022-07-13T19:59:59.999Z** — day 528 of the window's 1,581 decision days (33.4 %), inside H1's train split, nineteen
months before the validation split begins — with 12,484 audit lines written (last `ts_ms` 1657673999999). A signal does
not reach the harness's failure path (`cts/backtest/harness.py` marks a row `failed` only from `except Exception`), so
the row was left `running`; on the user's word ("ادامه بده") the orchestrator closed it with
`TrialRegistry.complete("h3r2-grid-h3b-l3n30q30", "failed", error=…)` at 21:19:41Z — the `error` column carries the time,
the cause, the last bar, the audit count, the statement that nothing was read, the count under R1, the retry's id and
this entry — and relaunched the campaign at the same second with the same arguments and the same prefix from the same
checkout, this time in its own process session (`nohup` + `setsid`, parent `launchd`) so that no restart of the app or
of the session can reach it. The runner's `--dry-run` before the relaunch reported "28 base trials (0 new, 0 adopted)",
the 37 completed trials reused, 36 grid and 2 inverted trials still conditional, `count_all` 78
(`docs/decisions/gate_c_h3_evidence/campaign_logs/dry_run_resume_2026-11-02.txt`). For real, it re-derived E0–E5, E8 and
E9 from the reused artifacts with identical values, registered the retry **`h3r2-grid-h3b-l3n30q30-r2`** at 21:57:48Z
(the same `params_json` and `config_hash` as the crashed row; completed 23:03:43Z, net Sharpe 1.432), ran the eight
remaining grid points, evaluated E6 (KILL: four cliffs) and E7 (KILL: T2), spent no inverted run and finished at
2026-11-03T06:48:53Z with `count_all` 87 (`docs/decisions/gate_c_h3.md`).

**What was and was not read.** The crashed trial read the same data as every decision-window trial (the whole run
window is loaded before the first bar, validation months included, which is why it carries `reads_validation = 1`) and
produced no `metrics.json`, no statistic and no gate input; nothing of it entered `E6.json`, whose 18 points are the
17 other grid rows and the retry. The orchestrator looked at the run directory's file sizes, at the last `per_bar.csv`
row's close time and at the last audit line's timestamp, and reports no number from them.

**Cause (operational, not code, data or configuration).** The campaign had been started as a background command of
the Claude Code session (under `caffeinate -i`), which makes it a descendant of the session's process; the app's
restart ended that tree. No harness, runner or configuration file was involved, and no fix to the code follows from it;
the operational rule that follows is that a long campaign is launched in its own process session, detached from the
session that starts it, as the relaunch was. The same restart could not have changed a simulated quantity: the
simulation is deterministic and wall-clock-free, and the retry reproduces the crashed trial's configuration exactly.

**Reason the trial stays in the registry.** Rule R1 has no exclusions, and §9 names crashed runs and retries as what
the ceiling's slack is for, "which count". The row is kept with status `failed`, never removed or renamed; the retry
is a new trial under a new id (`trial_id` is unique).

**Measured effect.** On the gates: `N` at H3b's E7 and at the gate is **87** — §9's own figure for "the first grid" (39
+ 30 + 18), reached because the two crashed trials (E4's and this one) stand where the two unspent inverted runs would
have stood; T2's threshold stayed at 0.05 (≤ 100). H3a's E7 was evaluated at the relaunch's re-analysis with `N` = 78
(the rows that existed then), as `docs/decisions/gate_c_h3.md` §5 explains; a larger `N` could only raise its p-value.
H3 has spent 48 of its 80 validation-reading trials; the slack for crashed runs and retries is now 32, unused. On H3's
content: none — no quantity of the crashed trial exists, and the retry's Sharpe is a grid point like the other 17. On
the record: the failed row, the retry and the 45 other rows of the campaign are exported as stored (every registry
column, nothing stripped) to `config/registered_trials_h3_decision_2026-11-03.json`, imported at bootstrap like every
`config/registered_trials_*.json`, so that a fresh registry's `count_all()` is 87 (122 rows across all splits) and
rule R1's count does not depend on the checkout; `docs/BACKTEST_PROTOCOL.md` §5 and the tests that pin the bootstrap
count move with it. The evidence of this entry is `docs/decisions/gate_c_h3_evidence/campaign_logs/` (both stdout logs,
both dry runs, the watcher event timeline) and the row's `error` column.
