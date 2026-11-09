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
else; every later entry is dated and added by its own commit. *Added 2026-11-09 (task E-59 — the number
`docs/decisions/h6_proposal.md` §4 pencilled for H6's document on its "yes" path, which did not start):* entry E6 was
found after the gate (`docs/decisions/gate_c_h3.md`, 2026-11-03) and is not a deliberate deviation; it records a step
of §9's binding order that was not run, which §9 itself sends to this file, and the statements of the gate record that
it corrects are in `docs/decisions/gate_c_h3_errata.md`.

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

## E6 — 2026-11-09 — The burn-in grid of §9's binding order was never run; the 19 decision-window grid trials of H3b were spent without it, out of order; they count under rule R1 and no verdict changes

**Pre-registered text (§2; §8; §9).** §2: "**Where the grid runs (section 9).** First on the **burn-in** (36 train-only
trials, not counted): a cliff there — an adjacent-point drop larger than 30 % of the grid's maximum net Sharpe, or a
plateau score below 0.6 — kills the variant (E6 on the burn-in is a kill only; six months cannot pass T7). Then on the
**decision window** for a variant that has passed E1–E5, E8 and E9, 18 counted trials, from which T7 is evaluated". §8,
the kill table: "E6 plateau | plateau score < 0.6 or any cliff, on the burn-in grid (kill only) and on the
decision-window grid". §9, the train-only trials: "the burn-in grid (36, before any decision-window grid)". §9, the
order: "**Campaign order (binding; a run spent out of order is a protocol violation recorded in the errata and still
counted):** E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost re-runs → E4 (T6) → E5 (regimes,
years) → the burn-in grid (E6 kill only) → the decision-window grid of one variant → E6/T7 → inverted runs (T10) → E7
(T1, T2, T11) → the gate."

**What happened (found by the orchestrator on 2026-11-09, six days after the gate, on re-reading the gate record for its
errata; every statement here was checked against the committed sources by the E-59 session).** The step "the burn-in
grid (E6 kill only)" was not run: not before the freeze, not between E5 and the decision-window grid, and not since.
Before the freeze it was left for its place in the order — the freeze sheet's C14 (`docs/decisions/h3_freeze.md`) decided
"Leave as §9 says; nothing is spent before the freeze", §13 item 2 of the document records "the burn-in grid was not
spent, sheet item C14", and the E-46 burn-in campaign shows E6 **SKIPPED** for both variants
(`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`). The decision-window campaign of 2026-10-31 → 2026-11-03 (errata E5;
`docs/decisions/gate_c_h3.md`) then ran `scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H3 …
--trial-prefix h3r2` from `5627a20`: the 28 base trials, E0–E5, E8 and E9 and, H3a having failed E4 and H3b having
passed E1–E5, E8 and E9, straight on in the same process to the 18-point decision-window grid of H3b, whose first row
`h3r2-grid-h3b-l1n20q20` was created at 2026-11-01T21:02:21Z. No burn-in grid stood between them. The campaign's 19
grid rows (the 18 points, the retry among them, and the crashed `h3r2-grid-h3b-l3n30q30` of errata E5) all have purpose
`plateau` and `reads_validation = 1`; no row of purpose `plateau` with `reads_validation = 0` exists under `H3` or
`H3-dev` in a committed row file (`config/registered_trials_h3_dev.json`: 34 rows — calibration 24, preflight 5,
cost_sensitivity 4, baseline 1; `config/registered_trials_h3_decision_2026-11-03.json`: 47 rows, 19 of them `plateau`)
or in the runner's export of the program registry at the campaign's end
(`docs/decisions/gate_c_h3_evidence/registry_export.json.gz`, 123 rows). Under §9's own sentence the 19 decision-window
grid trials are runs "spent out of order" — ahead of a step that had not been run — which is "a protocol violation
recorded in the errata and still counted". This entry is that record. The gate record did not carry it: its §4 closes
with "The campaign order of §9 was kept" and with "The burn-in grid (E6 kill only, train-only, not counted) was run
before the freeze", and its §6 lists no such deviation. Neither sentence is true of the campaign; both are corrected in
`docs/decisions/gate_c_h3_errata.md` (G1), the record itself staying as written.

**What was and was not read.** Of the burn-in grid: nothing. Its runs do not exist, so no burn-in grid Sharpe, plateau
score or cliff of H3 has been computed or seen by anyone, and whether the kill E6 would have fired there for H3b is not
known. Of the decision-window grid: the 18 net Sharpes of `rank_carry_buffered` over 2021-02-01 → 2025-05-31, their
plateau score 0.690 and their four cliffs (`docs/decisions/gate_c_h3_evidence/E6.json`; `gate_c_h3.md` §4, §5). Had the
burn-in grid been run and fired, none of these 18 numbers would exist; had it been run and not fired, they would exist
exactly as they are. They were read, and later records quote them or rest on them; those records are listed here and
not edited: `gate_c_h3.md` §4, §5 and §7; `docs/HYPOTHESIS_H4.md` §2 (H3's grid "contained its primary", and the
determinism check of its centre point) and §8 (rule R2's spread, "sd 0.63 per year" over "the 46 completed H3
decision-window rows", 18 of which are these grid rows); `docs/decisions/h5_proposal.md` §2 ("the grids, the regimes,
the calendar years and E8's names are known on the window"); `docs/decisions/h6_proposal.md` §1 items 3, 5 and 6, §2 and
§5 ("with H3b's `top_n` cliff known"); `docs/decisions/program_closure.md` §5 and §6 item 2.

**Cause (the runner's plan and the invocations that were made; nothing beyond them is asserted).** At the campaign's
commit `5627a20` a campaign has one window: `scripts/experiments/run_h3_campaign.py` takes it from `--window burn_in` /
`decision` (or `--start` / `--end`), and every run of the invocation, the grid included, is on that window
(`cts/research/campaign_h3.py::H3Campaign.grid_requests`). `H3Campaign.execute` passes from E5 to the grid inside one
loop — `do_grid = cfg.run_grid == "always" or (cfg.run_grid == "auto" and survived)` — and, when that holds, registers
and runs the variant's 18 points on the campaign's own window and evaluates E6 on them; no line of it runs a grid on
another window, and the module docstring's "The plan (§9, binding order)" goes from E5 to "the 18-point grid of §2
for a surviving variant" with no burn-in step. So `--window decision` with the default `--grid auto` plans and
spends the decision-window grid of a variant that passed E1–E5, E8 and E9, and nothing on the burn-in; the dry runs of
2026-10-31 and 2026-11-02 list "36 grid and 2 inverted trials conditional on survival" on the decision window
(`docs/decisions/gate_c_h3_evidence/campaign_logs/`). A burn-in grid needs an invocation of its own, `--window burn_in
--grid always`: `always`, because under `auto` a variant killed on the burn-in window itself gets no grid, and on the
six calibration months both variants fire E1 and E8, which is why `campaign_e46.txt` shows E6 skipped and why C14 notes
that "the runner spends it under `--grid always`". For H3 no such invocation was made. C14 left the grid for its place
in §9's order, and nothing in the committed record shows it being scheduled there: errata E4 reports the first dry run
as "the plan matched §9", and the gate record states the order as kept. No change to the code follows from this entry:
the family is decided, and the two later families ran their burn-in grids before their freezes (`docs/HYPOTHESIS_H4.md`
§2 and §9, `docs/HYPOTHESIS_H5.md` §2).

**Reason the trials stay in the registry.** Rule R1 has no exclusions, and §9's sentence says of a run spent out of
order that it is "still counted". The 19 rows are kept as stored (18 `completed`, 1 `failed`); none is removed, renamed
or relabelled, and a fresh registry's `count_all()` stays 88 (275 rows across all splits).

**Why the burn-in grid is not run now.** Its only job in §9 was to stop a variant before decision-window grid trials
are spent on it. Those trials are spent, and H3 is decided and closed (§11). A run now could not restore the order and
could change no verdict; it would be a new train-only read under a decided family. Whether to make one is the user's
decision, and the orchestrator does not recommend it (2026-11-09).

**Measured effect.** On the verdict: **FAIL for both variants stands in every branch.** E6 on the burn-in is a kill only
(§2), so the missing step could have stopped H3b earlier and could have passed nothing. H3a was killed at E4 on the base
trials, a stage §9 places before the burn-in grid. For H3b, if the burn-in grid had not fired, the campaign goes on as
it ran — the burn-in trials are train-only and uncounted and the simulation is deterministic — to the same 18 grid
points with the same Sharpes, the same E6 kill on the decision-window grid and the same E7 (the nineteenth row is the
crash of errata E5, an accident of the wall clock, not of the order); if it had fired, H3b is killed at E6 on the
burn-in before any decision-window grid trial, which §11 reads as a FAIL ("a kill at E1–E9"). Independently of both,
H3b's T8 fails on its decision run alone (`BEAR_LOW_VOL` −2.92 against the floor −0.5;
`docs/decisions/gate_c_h3_evidence/gate_stdout.txt`), a run §9 places first, and §11 makes "T4–T10 failing" a FAIL and
requires T8 for an INCONCLUSIVE: neither a PASS nor an INCONCLUSIVE was reachable for H3b in either branch. What cannot
be said: whether the burn-in grid would have fired, which was not run and is not computed here; hence on which window
H3b's E6 would have fired first, whether T7 would have been evaluated at all, and what T2's p-values would have been
without the grid rows in `N` and in rule R2's `V` (H3b's 0.285 at `N` = 87 with `V` from 46 rows and H3a's 0.547 at `N`
= 78 with `V` from 37 both include grid rows; without them `N` is 68). The FAIL needs none of the three. On the count:
nothing is removed. In the branch where the burn-in grid fires, at most these 19 trials would not have been spent — `N`
would be 68 at H3's gate and 69 today in place of 87 and 88, with 31 trials left at T2's 0.05 in place of 12; in the
other branch the grid is spent as it was. The count is not adjusted in either, and the direction is conservative: a
larger `N` raises T2's hurdle and brings its 0.01 threshold nearer for every later test, and the 18 grid Sharpes sit in
rule R2's `V`, where they raise the realised spread from sd 0.613 (the 28 base rows) to 0.633 (the 46 completed rows of
`config/registered_trials_h3_decision_2026-11-03.json`). H4's document was frozen on `N` = 87 and on that spread
(`docs/HYPOTHESIS_H4.md` §0, §8); no gate after H3's has evaluated T2 (H4a stopped at E8, `docs/decisions/gate_c_h4.md`
§5), so no verdict has used either figure. On H3's content: none in the branch where the burn-in grid does not fire; in
the other, the 18 Sharpes, the plateau score, the four cliffs and T7's value would not exist and the record would read
E6 on the burn-in. The grid was "never used to choose a configuration" (§2) and has chosen none. On the record: this
entry and `docs/decisions/gate_c_h3_errata.md` are the correction; `docs/decisions/h6_proposal.md` §1 item 5 and
`docs/decisions/program_closure.md` §9 item 3 had flagged the second of the gate record's two sentences as a slip of
wording, and the closing record's E-59 block now points here. `docs/HYPOTHESIS_H3.md` is not edited and
`config/preregistration_h3.json` keeps verifying; §13 item 2's "the burn-in grid was not spent" was true at the freeze
and has stayed true.
