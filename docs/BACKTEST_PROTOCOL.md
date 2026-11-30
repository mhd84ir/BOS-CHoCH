# Backtest protocol — Phase 1 (Stages 0–4)

Status: **Stage 4 version** (plan task E-22). This document describes the simulation rules, the
trial accounting, the statistics and the acceptance procedure **as implemented** in `cts/`
through the Gate C decision. Walk-forward, purged CV/CPCV, PBO over selections and the
test-split opening belong to Stage 5 and are only referenced here. The pre-registered quantities
(hypotheses, parameters, costs, thresholds, trial budget) live in the frozen
`docs/HYPOTHESIS.md`; deviations from its letter are dated in `docs/HYPOTHESIS_ERRATA.md`.

Related: `docs/RISK_POLICY.md` (limits in force during every run), `docs/DATA_NOTES.md` (data
provenance and quality), `docs/PINE_PARITY.md` (structure engine), `docs/decisions/gate_c.md`
(the Gate C decision).

## 1. Event order inside one bar (plan D.3, G.1)

For every decision bar *t* the harness (`cts/backtest/harness.py`) runs, in this order:

1. Settlements whose nominal instant is the **open** of bar *t* (the data carries millisecond
   jitter) are applied to the position carried into the bar, **before** the bar's fills.
2. The orders decided at the close of *t−1* fill at the open of bar *t* (never earlier).
3. Settlements later inside bar *t* (none in the BTCUSDT data, which settles on the hour) are
   applied to the post-fill position.
4. The book is marked at the kline close; the liquidation check runs against the bar's mark
   close; the PnL identity and the venue/book reconciliation are asserted.
5. The structure signal, the regime label, the risk engine's per-bar update, the strategy's
   target, the allocator's intents, the risk decisions and the OMS submissions happen at the
   close of *t*; the resulting orders wait for the open of *t+1*.

Warm-up bars before the window (default 8,760 = 365 days at 1 h, clamped to the symbol's
listing) feed the structure engine, the regime detector, the strategy and the risk engine's
volatility state; they never trade and are absent from the equity and per-bar logs.

## 2. Simulation rules (plan G.1) as implemented

| Aspect | Rule as implemented |
|---|---|
| Decision time | close of bar *t* (`close_time_ms`) |
| Market order fill | open of bar *t+1*: buy `open × (1 + s)`, sell `open × (1 − s)`, `s` = 2 bp × cost multiplier. **Fill-within-range invariant:** the price must lie in bar *t+1*'s `[low, high]`; when the slippage alone would push it past the bar's extreme (the bar opened at its high or low; measured on the validation split: 663 buy-side and 710 sell-side bars of 11,664, ≈ 6 %), the price is clamped to that extreme, the fill is flagged `slippage_clamped` and counted (`slippage_clamped_fills`). Any other out-of-range fill is `SimulationError`. A fill bar flagged `invalid_ohlc` rejects the order |
| Limit / stop orders | not in Phase 1 (E-26) |
| Fees | taker 0.04 % × cost multiplier on every fill, quantised to 1e-8 USD; maker 0.02 % unused; liquidation fills pay the provisional liquidation fee instead |
| Slippage cost | recorded per fill as `slippage_usd = |fill price − bar open| × quantity` so that the zero-cost (gross) equity curve can be rebuilt without a second run (§5) |
| Funding | at every settlement instant in the funding dataset, for the position open at that instant: `payment = signed_notional × rate` (long pays when the rate is positive), notional at the mark price **known at the settlement instant** (the close of the most recent mark bar that ended at or before it, at most one interval old), falling back to the previous kline close with `quality_flag = mark_missing` (`docs/HYPOTHESIS_ERRATA.md` E1). No pro-rating. The cost multiplier never scales funding |
| Leverage and margin | 1× by construction (risk engine); the liquidation check runs every bar anyway: equity at the bar's mark close at or below `maintenance_margin_rate × gross notional` liquidates every position at the mark with `liquidation_fee_rate`; equity at or below zero is `BankruptError` and fails the trial |
| Partial fills | an order fills in full when its notional is at most `participation_cap` (0.1 %) of the fill bar's quote volume; above the cap it fills up to the cap and the excess is rejected and logged (`rejected_excess.jsonl`); the trial is flagged `capacity_limited` |
| Quantities | rounded **down** to `quantity_step` (1e-8); a quantity that rounds to zero rejects the order. A reduce-only order never flips the position |
| Concurrent positions | one net position per symbol; the allocator opens only from flat, exits with reduce-only intents, and sends a reversal as close-then-open (two fills at the same open, in that order) |
| Restrictions | bars flagged non-`ok` cannot open new exposure (risk engine); symbols outside their listed window are untradeable; zero-volume fill bars: §3 |
| Cash flows | fees and funding reduce cash immediately; realized PnL on reducing fills; compounding is a config flag, off in Phase 1 (unit notional 1,000 USD on 2,000 USD of capital) |
| Identity | `equity − initial = realized + unrealized − fees − funding` asserted within 1e-9 on every bar |
| Risk limits | the Phase 1 set of `config/risk/phase1.yaml` is in force in every registered run (HYPOTHESIS.md §7); the daily-loss flatten and the 15 % drawdown halt are part of the evaluated system, never worked around |

**A reduce-only exit and the participation cap (kept as it is at E-71; the user's decision of 2026-11-18).** The
"Partial fills" row above holds for an order that opens or increases a position. A reduce-only exit is the
exception: it fills in full whatever the cap, and it is nevertheless logged as if the part above the cap had been
rejected (a record in `rejected_excess.jsonl`, one more in `rejected_excess`, the flag `capacity_limited`, and an
order that ends partially filled and cancelled). No money is involved: the fill is the same. So `rejected_excess` and
`capacity_limited` count exits that were not cut and overstate how often the cap bound; in the Phase-1 runs of E-71
about a third of the records are such exits (`docs/e71/evidence/phase2/s1_capacity.json`). The two kinds are told
apart from a run's own files: a record whose order's fill is `reduce_only` in `fills.jsonl` is an exit that filled
in full (`cts.analytics.evaluation.excess_breakdown`). This is defect S1 of `docs/e71/defects/README.md`; §13 records
the decision. A bar without volume is another matter: there every order is rejected, exits included (§3).

## 3. Zero-volume fill bars

When the bar after a decision has zero quote volume (flag `zero_volume`; one such bar exists in
the validation split, 2024-10-28 20:00 UTC), the participation cap is zero and **every order
queued for that open is rejected** with reason `zero_volume_bar`, reduce-only exits included.
The allocator compares the strategy's target with the position at every close, so at the close
of the zero-volume bar it re-emits the same intent; the risk engine lets a reduce-only exit
through regardless of the bar's flag (an opening intent waits for the next `ok` bar), and the
retried order fills at the following open. `tests/test_harness.py::test_exit_refused_on_zero_volume_bar_is_retried`
proves the sequence.

## 4. Capacity ceiling implied by the participation cap

On the validation split the hourly quote volume of BTCUSDT has a median of 5.1e8 USD and a 1st
percentile of 1.0e8 USD, so the 0.1 % cap allows about 5.1e5 USD per order in a typical hour
and about 1.0e5 USD in the thinnest hours. With the 1,000 USD unit notional the cap never binds
(`capacity_limited` is false in every Stage 3 and Stage 4 run); the unit could grow by two
orders of magnitude before the thinnest validation hours start to clip orders. This is the
Phase 1 next-bar-open model only; impact beyond the 2 bp allowance is not modelled (plan L-18,
E-26).

## 5. Trials and the registry (plan E-18; HYPOTHESIS.md §9)

Every backtest is a **trial**. The harness registers it in `state/trials.db` (SQLite, WAL)
**before** the first bar is processed and completes the row afterwards (status, error, the
run-level metrics; the E-19 statistics are added by the experiment runner). The row carries
`trial_id`, `created_utc`, `hypothesis_id`, `strategy`, `variant`, `params_json`, `config_hash`
(strategy YAML), `risk_config_hash`, `execution_config_hash`, `data_manifest_hash` (SHA-256 over
the silver files read), `git_sha` (`-dirty` when the tree had uncommitted changes), `symbol`,
`interval`, `split`, `reads_validation`, the window, `warmup_bars`, `cost_multiplier`, `purpose`
and notes. `artifacts/runs/<trial_id>/trial.json` mirrors the row; the registry is the record.

Counting rule: a trial whose window intersects the validation split increments the count of its
hypothesis family **whatever its purpose or status** (a crashed run read the data too), with no
exclusions. When the family's pre-registered ceiling (150 for H1, read from HYPOTHESIS.md §8.1; **80 for
H3**, read from `docs/HYPOTHESIS_H3.md` §8.1) is reached, the registry refuses the next validation-reading
trial; continuing requires a new pre-registration. The deflated Sharpe ratio does **not** use the family's
own count: its `N` is `count_all()`, the number of validation-reading trials of **every** family (rule R1,
§6), so that opening a new family never lowers the multiple-testing penalty. *(2026-11-06: H4's ceiling is **60**,
read from `docs/HYPOTHESIS_H4.md` §8.1 since its freeze, E-53.)*

**The governing document of a family (task E-47; `cts/validation/families.py`).** A run never names its own
pre-registration: the family of its `hypothesis_id` — the part before the first `-`, so `H3-dev` belongs to
`H3` — fixes the document and the record by a map: `H1` → `docs/HYPOTHESIS.md` and
`config/preregistration.json`; any other family `<F>` → `docs/HYPOTHESIS_<F>.md` and
`config/preregistration_<f>.json`. The CLI resolves both from `--hypothesis-id` and hands them to the data
store (the test-split lock of the reads) and to the harness (the lock of the run window, and the ceiling:
`trial_ceiling_for` reads `trial_budget.ceiling` from the document whose `hypothesis_family` is the id's
family; a missing or foreign document means no ceiling). A development id is ceilinged by the family's
document, but the registry counts per id (`H3-dev`'s validation-reading count is its own). **Document
status** (`cts/backtest/splits.py::document_status`, read from the text): *frozen* when the §8.1
`registered_utc` carries a date (H1); *draft* when it is unset or `DRAFT` (`docs/HYPOTHESIS_H3.md` until its
freeze on 2026-10-28, E-48; since then `config/preregistration_h3.json` records its SHA-256 and the bootstrap imports
it next to H1's record); *withdrawn* when the header's status line says `WITHDRAWN` or §8.1 carries `status: WITHDRAWN`
(`docs/HYPOTHESIS_H2.md`); *unknown* without a §8.1 block (test doubles). Both harnesses call
`guard_family_may_register` before the test-split guard and before registration: a **withdrawn** family's
document governs nothing (no ceiling, `trial_ceiling_for` returns `None`) and **no trial at all** may be
registered under the family (`WithdrawnFamilyError`); a **draft** family admits train-only trials and refuses
any trial whose window intersects the validation split (`UnfrozenPreregistrationError`, naming the document
and the freeze) — the pre-freeze lock is code, not policy. Since E-61 (2026-11-09) the draft is one case of a
general rule: a trial whose window reads the validation split is registered **only under a frozen governing
document**. A document without a §8.1 block (*unknown*), a family **without a document** (an id the map resolves
to no file, such as a made-up `--hypothesis-id`) and a frozen document that declares another family than the id's
refuse it with the same error, naming the case and what a new family needs (its own document, frozen): a validation
read under no pre-registration is the limiting case of one under an unfrozen pre-registration, not an exception to
it. Train-only trials are admitted under all of these as before, and a frozen document of an undecided family that
declares the id's family is not restricted here. A draft also **cannot unlock the test split**
(`check_test_unlock`), and since E-61 neither can a document without a §8.1 block, nor, under a hypothesis id,
another family's document. Since E-62 (2026-11-10) **frozen means parsed**. Every status above is read from the
document's text, and a §8.1 block with a family and a date read as *frozen* whether or not it was a pre-registration:
a block the parser refuses gave the id no ceiling, and a key written twice is the first one to the text reader and
the last one to YAML. The guard and the unlock now ask the parser last
(`cts/validation/hypothesis_doc.py::preregistration_refusal`, handed down to `splits.py` when the parser is imported,
because `splits.py` reads text and stays below the parser; a process in which the parser was never imported is
refused): the block must parse, carry an integer `trial_budget.ceiling`, and be frozen and of the id's family to the
parser as it is to the text. A block that fails any of these registers **no validation-reading trial**
(`UnfrozenPreregistrationError`, quoting what the parser said) and **unlocks nothing**, with or without a hypothesis
id and at either stage; every earlier refusal comes first and reads as it did, and train-only trials are not asked.
So "a frozen document of an undecided family that declares the id's family is not restricted here" now means one the
parser accepts. Since E-57 a
document is *closed* when its header's status line opens with `CLOSED` or §8.1 carries `status: CLOSED`
(`docs/HYPOTHESIS_H5.md`): it still parses and keeps its ceiling, but, like a withdrawn one, it governs no new trial
(`ClosedFamilyError`, train-only included, naming the family's record `docs/decisions/gate_c_<f>.md`) and never
unlocks the test split. Since E-60 (2026-11-09) a frozen document is not enough when its family is *decided*:
`config/family_decisions.json` lists H1, H3 and H4, each FAIL with its date and gate record, mirrored from the table of
`docs/decisions/program_closure.md` §2, because a frozen document cannot say what its record decided (H3's and H4's
bytes are pinned by hash). A decided family registers **no new trial whose window reads the validation split**
(`guard_decided_family`, applied last by `guard_family_may_register`; `DecidedFamilyError`, naming the decision, its
date and the record): those are the trials rule R1 counts, and no new one can change a decided verdict. The key is the
family of the hypothesis id and the family the governing document declares in §8.1, so a copy of a document, a test
double or another family's document does not lift it; the file is the checkout's own, no flag or environment variable
turns it off, and a file that cannot be read refuses as a decision does. **Train-only trials stay admitted**, which is
the asymmetry with H5: H5 was closed before any freeze and its document governs nothing, while H1, H3 and H4 are
frozen, decided records under whose ids the platform's own engineering tests run train-only. A decided family also
**never unlocks the test split** (`check_test_unlock`, before the hash rule): it passed no validation. The ceilings
are unchanged and the bootstrap passes through no guard. The CLI reports these refusals as `refused:` with exit code
3, like the lock; the campaign runners refuse a withdrawn or closed family's campaign, and a decided family's campaign
on a window that reads the validation split, its dry run included, before anything is planned (exit 2). The parser
(`cts/validation/hypothesis_doc.py`) accepts a family without a fixed `unit_notional_usd` (a portfolio sized
by a volatility target) and a grid with any axes; what it returns for H1 is unchanged. The gate
(`cts/validation/gate.py::load_thresholds`) requires the H1 document to equal its constants and any other
family's document to be **at least as demanding** on every H1 criterion and kill level (`looser_than_h1`);
extra criteria and kills are allowed.

**The CLI's exit codes (E-67, 2026-11-11).** `python -m cts.backtest` returns 0 when the run completes; 2, with one
line `error: …` on stderr, for a bad input, which since E-67 includes a damaged kline, mark or funding file (rows that
break strict ordering or uniqueness, a null price, a null funding rate) and a governing document whose
`trial_budget.ceiling` is not an integer, each refused before the trial is registered, with no traceback; 3, with
`refused: …`, for a family guard, the test-split lock or the registry; and a run that fails after its row is
registered leaves `main` as its exception, so the process exits 1 with the traceback (`docs/decisions/program_closure.md`
§9, E-67; `tests/test_cli_bad_data.py`).

The registry is bootstrapped with `config/preregistration.json` (the SHA-256 of the frozen
hypothesis document, verified against the file on every import), with
`config/historical_trials.json`: the eight runs that read validation data before the registry
existed (purpose `probe`), recorded from their `trial.json` files so that the count is complete
from the first run that ever read validation data, and with every `config/registered_trials_*.json`:
the rows of finished campaigns, restored because a registry file lives in a worktree and dies with
it. `config/registered_trials_h1.json` holds the 37 validation-reading H1 trials (the eight probes
plus the 29 Stage 4 campaign runs, every field as exported to
`docs/decisions/gate_c_evidence/registry_export.json`, metrics and `notes.window_utc` included);
`config/registered_trials_h1_audit.json` holds the one further validation-reading trial of the
2026-10-23 status audit (`docs/decisions/status_audit_2026-10-23.md` item 2: buy-and-hold on the
validation split with the drawdown halt and the daily-loss limit disabled, the benchmark without the
envelope); `config/registered_trials_orchestrator_probes_2026-10-24.json` holds the orchestrator's two CLI probes of
the E-47 family guards, registered at the H3 freeze (E-48, `docs/decisions/h3_freeze.md` D1 and D6): `probe-h1-val`,
one validation-split day (2024-03-01) under H1 with `flat` on BTCUSDT, which counts, and `probe-h3dev-train`, two
train-split days under `H3-dev` with `buy_hold` on BTCUSDT, which does not; `config/registered_trials_h3_dev.json`
holds the 34 train-only `H3-dev` rows of the H3 development history (the E-47 calibration, the E-45 pre-flight, the
E-46 regenerated calibration and burn-in campaign; sheet item D3), none of which counts;
`config/registered_trials_h3_decision_2026-10-30.json` holds the failed first decision-window trial of H3,
`h3-h3a-1x`, killed by the orchestrator at 36.6 % of the window for memory on 2026-10-30, exported as stored and
counted under rule R1 (`docs/HYPOTHESIS_H3_ERRATA.md` E4); `config/registered_trials_h3_decision_2026-11-03.json` holds
the 47 validation-reading trials of H3's decision-window campaign of 2026-10-31 → 2026-11-03 (prefix `h3r2`: the 28
base trials, the 18-point grid of H3b, the grid point killed at the desktop app's restart and its retry — 46 `completed`,
1 `failed`, every one counted; `docs/HYPOTHESIS_H3_ERRATA.md` E5), exported as stored with nothing stripped, the
campaign whose gate is `docs/decisions/gate_c_h3.md` (FAIL for both variants). A fresh registry therefore starts at
**87** validation-reading trials (rule R1's `N`: 39 at the H3 freeze, the failed first trial and the 47 of the campaign)
and, since the H4 freeze, **205 rows across all splits**: the 122 above and the 83 train-only `H4-dev` rows of
`config/registered_trials_h4_dev.json` (`docs/decisions/h4_freeze.md` D1, D2; the two E-51 integration runs and the 81 of
E-52a, E-45's stripping convention, outside the count). `config/preregistration_h4.json` is imported next to H1's and
H3's records and verified against `docs/HYPOTHESIS_H4.md`. `config/registered_trials_h4_decision_2026-11-04.json` holds
the one validation-reading trial of H4's decision-window campaign (`h4-h4a-1x`, `rank_momentum` at 1×, killed at E8 on
the first run so that §9 spent nothing further; `docs/decisions/gate_c_h4.md`, FAIL), exported as stored and counted
under rule R1: a fresh registry therefore starts at **88** validation-reading trials and **206 rows across all splits**
since Gate C of H4 (2026-11-04). `config/registered_trials_h5_dev.json` holds the 69 train-only `H5-dev` rows of family
H5, which closed before its freeze on 2026-11-07 with no validation-reading trial (`docs/decisions/gate_c_h5.md`; the two
E-54 smoke runs and the 67 of E-55, E-45's stripping convention, outside the count): a fresh registry therefore holds
**88** validation-reading trials and **275 rows across all splits**, no row under `H5`, and no
`config/preregistration_h5.json` exists, the document never having been frozen. The import is idempotent (task E-36).
Automated tests
exercise the harness on fixture data (including one committed month of validation data) against
throwaway registries under `tmp`; they evaluate no configuration and record no number that could
inform a selection, so they are not trials. The CLI default registry is `state/trials.db`;
`--registry` overrides it.

Trial ids of the Stage 4 campaign are deterministic (`s4-<label>`), so re-running the campaign
reuses completed trials instead of spending new ones; a crashed trial keeps its row and the
retry gets a new id (`-r2`, …).

**Test-split lock (plan E-10; E-38; E-47).** The loader and the harness refuse any window that
intersects the test split unless `unlock_test` is set and the governing family's hypothesis
document exists **and is frozen** (its §8.1 `registered_utc` set; a draft is refused, and since E-61 so is a
file without a §8.1 block, which is no pre-registration at all; with the hypothesis id known, as both harnesses
give it, the document must also declare that id's family);
`check_test_unlock(unlock_test, hypothesis_path, record_path=…)` takes that family's document and
pre-registration record (resolved from the hypothesis id by the map above; defaults: H1's), and with
`require_hash=True` (Stage 5) the document's SHA-256 must equal the recorded one. The test split is opened **once,
program-wide** (HYPOTHESIS.md §6): the first unlock that passes writes
`config/test_split_opened.json` with the family, the document and record hashes, the commit, the
UTC time and the opening token (the trial id, declared by the harness for every read of the
opening run), and while that marker exists every further unlock attempt by any family is refused.
The marker is committed with the opening; it has never been written. Since E-60 a frozen document whose family is
decided (H1, H3, H4) is refused as well, before the hash rule, by the loader and by both harnesses. Since E-62 the
document must also be a pre-registration the parser accepts (above), and the marker names **the family the unlocking
document declares**. Until then it named the family of the record the unlock was given, whose default is H1's, so
the loader, which passes no id, could open the split under one family's document and record the opening under
another. A record that names **another family than the document's is refused** before anything is written, before
the hash rule, with or without an id; a record that is missing or names no family is not (no record is asked of a
Stage ≤ 4 unlock: the hash rule stays Stage 5's). The marker's fields are unchanged.

**The record must be the family's own (E-69, 2026-11-11).** Since E-69 `check_test_unlock` refuses a record that is
missing, cannot be read (not a file, not UTF-8, not JSON, not a JSON object) or names no family, as it refuses a
record of another family: at the same place, after every earlier refusal and before the hash rule, at both stages,
with or without a hypothesis id, before anything is written (`LockedTestSplitError`, its message ending "(E-69)").
The sentence above that such a record "is not" refused is superseded. The loader and both harnesses refuse it before
a trial is registered; a harness given no record takes the family map's record for its id, so a run under a family
that has none is refused. The hash rule stays Stage 5's: at Stage ≤ 4 the family's own record is not asked for a
hash, and the marker then carries that record's hash, or none.

**No forward data (E-72, 2026-11-21).** A window that ends after the test split's end belongs to no split, and since
E-72 it is refused everywhere a window is read, run or fetched, under every family and id and with or without
`--unlock-test` (`ForwardDataError`, a `LockedTestSplitError`, its message ending "(E-72; …) …"). The boundary is the
test split's end in `config/splits.json`, read at every check; `--splits` and a caller's own splits do not move it.
The loader refuses such a window after the lock's own checks, and one that also touches the test split writes no
marker. Both harnesses refuse a run whose window, or whose data's last bar, reaches past the boundary, after every
earlier refusal and before the trial is registered. `python -m cts.backtest` refuses it with exit 3 and one line
`refused: the window … ends after the test split's end (…, config/splits.json): …`, before the store, the registry or
any data file is opened. `scripts/backfill.py` refuses a month whose last day is after the boundary before anything
is fetched (exit 3), so the 2026-10 monthly files and the current month are refused, and
`cts.data.binance_vision.download` fetches no file past it. No document format declares a forward window, so none is
admitted: a family that wants forward data needs its own task to add that declaration, its parser rule and its count
under rule R1. Until E-72 such a window was admitted as a train-only trial and not counted
(`docs/decisions/h7_proposal.md` §1 item 6); no row of a fresh registry reaches it, so 88 / 275 did not move.

**No forward data at the direct readers (E-73, 2026-11-21).** The code that reads the store's files without the
loader refuses the same boundary, before any file is read: the universe screen (`cts/data/universe_screen.py`) refuses
a window, an end month or a read that ends after it, and `scripts/build_universe_screen.py` exits 3, so the last end
month a screen may name is 2026-09; `scripts/funding_intervals.py` and `scripts/aggregate_quality_report.py` refuse a
month past it by its name (a silver or bronze month directory, or a month a backfill report names) and exit 3 with one
line `refused: …`, writing nothing; `data_manifest_hash` refuses a window past it before any file is opened. A re-run
of the committed `docs/data_quality_report_universe.json`, whose backfill reached 2026-10, is therefore refused, and
the committed file stays as it is. `tests/test_direct_readers_forward_guard.py` keeps an inventory of every module that
reads the store's files without the loader's window, so a new one has to be decided.

**The universe screen asks the test-split lock (E-74, 2026-11-21).** The screen selects the symbols strategies trade,
so a test-split bar it read would be look-ahead into the test split. A screen window, an end month or a read's end
that touches the test split is refused with `LockedTestSplitError` before any file is listed or read, by the loader's
rule (`check_test_unlock`, asked with no unlock, so it refuses every time), after E-73's forward refusal, and
`scripts/build_universe_screen.py` exits 3 with one line `refused: …`; the last end month a screen may name is 2025-05,
and the screen has no unlock. The committed screen's window ends in 2025-05. The ingestion and the data-fact scripts
read every month by recorded design (`docs/DATA_NOTES.md` Part II) and are no strategy input;
`tests/test_universe_screen_test_split_lock.py` pins each direct reader's decision.

**One forward window (E-75, 2026-11-25).** The owner opened H7 on forward data only, with the test split kept locked
(`docs/decisions/h7_proposal.md`, the block of 2026-11-25). A frozen document may declare `forward_window` in its §8.1
block: a quoted `start` at 00:00 UTC strictly after the test split's end and not before the document's
`registered_utc`, and a quoted `end` at the last millisecond of a UTC day after it, written as `2027-02-01T00:00:00.000Z`;
a declaration that breaks the rule makes the block unparseable, so the document governs nothing. A window past the
test split's end is then admitted only for a trial whose governing document would admit a validation read under its
id (frozen, undecided, the id's family, parsed), declares a forward window, and is run under the family's own id (not
`-dev`), with its window inside the forward window and everything it reads, warm-up included, after the test split's
end and not after its window: by both harnesses before the trial is registered, by `python -m cts.backtest` (the window
with its `--warmup-bars`), and by the loader and the manifest hash inside a harness's run from a store. Such a trial is
registered with `reads_validation` set and the split `forward`, so rule R1 counts it as a validation read and the
family's ceiling bounds it. Every other case is refused with E-72's words; a declared window that does not admit a
trial refuses with its own, ending "(E-75; …)". The backfill, `download` and the direct readers refuse as before, and
the test-split lock is unchanged. No document declares a forward window until H7's freeze, so today nothing is
admitted and a fresh registry still counts 88 / 275.

**Forward data only (E-77, 2026-11-30).** A document that declares a forward window decides on data after the test
split's end only, as the owner chose for H7 ("forward data only (recommended)", item 3 of
`docs/decisions/h7_proposal.md` §8): it never unlocks the test split, and no trial that reads the validation split is
registered under it, under the family's own id or its `-dev` id. Each is the last refusal of its guard
(`check_test_unlock` after the Stage 5 hash rule and before the marker is written, `guard_family_may_register` after the
parser), so every earlier refusal reads as it did, and each refuses as well when the window cannot be read. Train-only
trials under such a document stay admitted, so its development lane runs, and so does the one forward admission of E-75.
No document declares a forward window until H7's freeze, so nothing admitted before is refused today.

## 6. Statistics (plan G.5; HYPOTHESIS.md §8 preamble) as implemented in E-19

* **Returns.** Hourly simple returns of the equity curve, `r_t = E_t / E_{t−1} − 1` with
  `E_0 = initial equity`, annualised with 8,760 periods. "Sharpe" is the naive annualised Sharpe
  (mean / sample standard deviation × √8760, zero excess rate); a constant curve has Sharpe 0.
* **Lo (2002) Sharpe.** `sharpe_per_period × η(q)`, `η(q) = q / √(q + 2 Σ (q − k) ρ_k)`, with the
  autocorrelations truncated at 168 lags (7 days) and at `n / 10` lags; on short samples the
  denominator can turn non-positive and the adjustment is reported as undefined (`nan`), never
  silently replaced.
* **Gross (zero-cost) Sharpe.** Fees and the recorded slippage are added back to the realised
  equity path (funding stays). This keeps the fill path of the 1× run; at 0× the risk limits
  would have triggered at slightly different instants, so it is an add-back, not a re-run.
* **Trades.** The closed-trade definition of HYPOTHESIS.md §1.3, reconstructed from the fill
  log in log order (a reversal's two same-instant fills keep their order): a trade opens when the
  position leaves zero and closes when it returns to zero; a fill that crosses zero closes one
  trade and opens the next. Per-trade PnL = price PnL − fees − funding settled while the trade
  was open (a settlement at instant *T* belongs to the trade with `open < T ≤ close`, because a
  settlement at a bar open is charged before that bar's fills). Profit factor, win rate, average
  win/loss, expectancy (USD and as a fraction of entry notional), bars held.
* **Other metrics.** Sortino (downside deviation = RMS of negative returns), Calmar on the
  geometric annualised return, max drawdown (the initial equity counts as the first peak),
  turnover (traded notional / initial equity, also per year), exposure and capital utilisation,
  worst hour / worst UTC day, 1 % VaR and ES of hourly returns, fees / slippage / funding as
  shares of the gross price PnL, the share of in-position settlements at which the position
  pays funding.
* **Bootstrap.** Politis–Romano stationary bootstrap (`arch`) with the Politis–White automatic
  block length. The selected block is logged with every interval and is **at least 2 × the
  settlement interval in bars** (16 at 1 h); every interval is also computed with fixed 24- and
  168-bar blocks, and the widest of the three is reported when the automatic interval is more
  than 20 % narrower than the 168-bar one. Percentile intervals, 2,000 replications, seed
  recorded (20261017 in the Stage 4 campaign). Return-level by default; trade-level optional.
  The Sharpe-difference interval versus a baseline resamples both series on the same indices.
  The max-drawdown distribution resamples hourly PnL in USD (additive under the fixed unit) and
  reports its 95th percentile as a fraction of the 2,000 USD capital (T9).
* **Deflated Sharpe ratio** (Bailey & López de Prado), with the program's two deflation rules:
  * **R1 — the count never resets.** `N` = `count_all()`, the number of validation-reading trials in
    the registry **across all hypothesis families**, with no exclusions, at the moment the gate is
    evaluated (37 before any family after H1 runs). Opening a new family never lowers the penalty.
  * **R2 — the variance comes from comparable trials.** `V` = the sample variance of the annualised
    naive Sharpes of the validation-reading trials, across families, whose `notes.window_utc` equals
    the family's **full decision window** (for H1 the validation split of `config/splits.json`),
    converted to hourly units (`/ 8760`). Trials on shorter windows count in `N` but not in `V`: a
    one-month Sharpe has a sampling standard error about 3.5 times that of a 16-month one and would
    measure window length, not the dispersion of what was tried. When fewer than two full-window
    trials exist, `V` falls back to all validation-reading trials with a recorded Sharpe.
  * Skewness and non-excess kurtosis of the hourly returns; `p = 1 − DSR`; threshold 0.05 when `N`
    is ≤ 100, 0.01 above (T2). The minimum backtest length (years → hours) uses the same `N` and the
    observed annual Sharpe (T11); it is infinite for a non-positive Sharpe. The gate inputs and the
    gate report record `n_trials_scope`, `variance_scope` and the trial ids behind `V`.
  * **History.** The H1 Gate C evaluation (`docs/decisions/gate_c.md`) used the earlier rule — the
    family's own count and all 37 Sharpes, the eight one-month probes included; it is not recomputed
    here (its §3 already records the sensitivity with the 30 full-window Sharpes: p = 0.83 / 0.80,
    T2 failing either way). R1 and R2 apply from the next family on.
* **Stratification.** From the per-bar log: by the direction of the position held at the bar's
  close, by the regime label **in force at the previous close** (causal; the first bar uses its
  own label), by symbol and by strategy; stratum PnLs sum to the total PnL (asserted). T8 uses
  the regime strata with `UNKNOWN` excluded; with the E-12a stub every bar was `UNKNOWN`, so T8
  and E5 were *not evaluable* until E-12b existed — E-46 built it (`cts/features/regime.py`, HYPOTHESIS.md §4
  exactly; the label changes nothing but the `regime` column of `per_bar.csv`, demonstrated by
  `tests/test_regime.py`). For a symbol set the label in force at the previous close of the reference symbol
  (`BTCUSDT`) is the portfolio's regime for the bar (`cts/analytics/regimes.py`).
* **Cost sensitivity.** Separate registered runs at 0.5×, 1×, 2× and 3×; rule T5 on their
  Sharpes.
* **Tear sheet.** `cts/analytics/tearsheet.py`: markdown and PNG per run (equity net and gross,
  drawdown, return histogram, ACF to 168 lags; tables by direction and regime, by symbol and
  strategy when more than one exists; the cost table and the DSR when supplied).

## 7. Kill experiments and the acceptance gate (plan J, E-20, E-21)

`scripts/experiments/run_e1_to_e7.py` executes the campaign on the validation split in the
order E0 → base runs → E1–E5 → (E6, T10 run) → E7 per variant, writing
`artifacts/experiments/E*.json`, `gate_inputs_<variant>.json`, `runs.json`, `summary.md`,
`registry_export.json` and tear sheets. The planned base campaign is 29 trials: E0 (buy-and-hold
sanity, `purpose = sanity`), H1a and H1b at 1× (`research`), the five baselines at 1×
(`baseline`), and 0.5×/2×/3× re-runs of those seven (`cost_sensitivity`, 21). The 27-point grid
of a variant (`plateau`, E6) and its inverted-signal run (`inverted_signal`, T10) are spent only
when the variant passed E1–E5, because each is a registered trial; a variant that is already
killed does not consume them. E0 must pass before anything else is believed.

Kill criteria are the frozen ones of HYPOTHESIS.md §8 (where plan J states a looser kill level
than the acceptance threshold, both are recorded and both hold). Two implementation readings
are fixed here: in E3 "structurally on the paying side" means net funding paid > 0 **and** the
position pays at ≥ 50 % of the settlements it is held through; in E6 the "5×5 neighbourhood" of
the primary configuration on a 3×3×3 grid is the whole grid, so the plateau score is the mean
over the 27 Sharpes divided by their maximum and a cliff is an adjacent-point drop larger than
30 % of that maximum.

`scripts/acceptance_gate.py` reads the thresholds from HYPOTHESIS.md §8.1 and refuses to run if
they differ from its own constants (`cts/validation/gate.py`; `tests/test_gate.py` asserts the
equality), refuses to run if any run directory under `artifacts/runs/` lacks a registry row,
evaluates T1–T11 per variant (T3 not applicable on the pre-registered-defaults path; T12/T13
deferred to Gate D and the single test-split opening), prints PASS/FAIL with every failing or
unevaluated criterion and writes `artifacts/gate_report.json`. A criterion without an input is
`not_evaluated` and blocks a PASS. Gate C = E0–E7 all passed and PASS for the primary
configuration of at least one variant; the written decision is `docs/decisions/gate_c.md`.

For family H3 the campaign is `scripts/experiments/run_h3_campaign.py` (E-46, E-50; `cts/research/campaign_h3.py`) in
the order of `docs/HYPOTHESIS_H3.md` §9, with its restatements and its kill experiments E0–E9, and the same gate run with
`--hypothesis docs/HYPOTHESIS_H3.md --hypothesis-id H3`. The decision-window campaign ran 2026-10-31 → 2026-11-03 from
a clean checkout of `5627a20` (47 trials, prefix `h3r2`); the written decision is `docs/decisions/gate_c_h3.md` — **FAIL
for both variants** (H3a at E4 and E7, H3b at E6 and E7; `N` = 87) — with the evidence in
`docs/decisions/gate_c_h3_evidence/` and the campaign's incidents in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5. Since
E-59 (2026-11-09) errata E6 records that one step of that order, "the burn-in grid (E6 kill only)", was never run, so
that H3b's 19 decision-window grid trials were spent out of order, and `docs/decisions/gate_c_h3_errata.md` corrects
the statements of the gate record that say otherwise; the verdict, `N` and every number of the gate stand.

**The runner is family-aware since E-52a (2026-11-04).** Everything that was an H3 constant of `cts/research/campaign_h3.py`
is a `FamilySpec` resolved from the document's `hypothesis_family` and cross-checked against the document's own §8.1
block (`family_spec_for`): the variants and their labels (H3a/H3b; H4a alone since the H4 freeze, below), the baselines, the baseline of E0's hand
check (`btc_buy_hold`) and of the diagnostic CI (`market_ew`), T6's comparison set (the document's `thresholds`), the
grid builder (the same override keys for both families, `exit = min(2 × entry, 0.5)` for a strategy whose class says it
is buffered — `cts.strategies.catalog.strategy_is_buffered`, which the full-book rule of the analytics uses too), the
inverted request (`params.invert_direction`, honoured by every portfolio strategy), the E3 reading (H3's restatement for
H3; H1's two rules for H4, `e3_funding_h1_reading`, because a momentum book does not claim to collect carry), the output
directory `experiments_<family>` and the summary's wording. `scripts/experiments/run_h3_campaign.py --hypothesis-id
H4-dev` therefore resolves `docs/HYPOTHESIS_H4.md`, the prefix `h4`, the document's risk and execution files and
`artifacts/experiments_h4/` without further flags; the H3 campaign's outputs are byte-identical to E-46/E-50's
(`docs/HYPOTHESIS_H4_calibration/byte_identity_e52.txt`, the E-50 method of §11.7). An H4 plan may adopt H3's baseline
rows (`--adopt base-flat-1x=h3r2-base-flat-1x`, …; `docs/HYPOTHESIS_H4.md` §5): the same strategy, costs and window,
no new read; since E-53 the runner analyses such a row without writing to it (`H3Campaign.other_family_rows`), because the
bootstrap restores it from its committed file and refuses a row whose content differs, `updated_utc` included. The gate inputs read a non-finite float the campaign wrote as a string (`"inf"`, T11's minimum backtest
length for a variant whose Sharpe is not positive) back as a float; before E-52a that crashed `acceptance_gate.py`.
**The H4 decision campaign (2026-11-04; `docs/decisions/gate_c_h4.md`):** run from a clean checkout of `b67f780` (the
merge of the freeze) with the twenty H3 baseline rows adopted; the one decision run `h4-h4a-1x` passed E0, E2, E1, E3
and E9 and fired **E8** (the three largest per-symbol nets 67.1 % of the net PnL), so §9 spent nothing further and Gate C
is **FAIL** after one validation-reading trial; rule R1's count is 88. Evidence `docs/decisions/gate_c_h4_evidence/`.

**The H4 freeze (E-53, `docs/decisions/h4_freeze.md` A2):** H4b fired E6 on the family's burn-in grid and spends no
validation-reading trial, so §8.1 `h4.strategies` and `H4_SPEC.variants` name H4a alone and the plan is one decision run,
the twin at 1×, three re-runs of each, the 18-point grid and at most one inverted run, **27 trials at most** with the twenty
H3 rows adopted; the kill is not recomputed: `FamilySpec.summary_notes` states it in the campaign's summary, and an
`h4b` entry back in the document is refused by `family_spec_for`. H3's spec and outputs are untouched
(`docs/HYPOTHESIS_H4_calibration/byte_identity_e53.txt`).

**Family H5 in the runner (E-54, E-55; `docs/HYPOTHESIS_H5.md`, closed before its freeze, below).** `H5_SPEC`: the two variants `tsm_vol_scaled` and
`tsm_vol_scaled_banded`; three baselines, `btc_buy_hold` (E0's hand check on the family's own row), `market_vol_targeted` (T6's
passive comparison and the diagnostic CI) and `naive_tsm` (T6's difference CI), all run at the family's 100,000 USD scale at
1× and the three cost re-runs; **nothing adopted** (`adopt_from_families` is empty: the adoption guard compares a row's risk
and execution hashes with the campaign's, the user kept it on 2026-11-06, and a `--adopt` of another family's row is refused);
the grid's third axis is the per-name volatility lookback (`grid_third_axis`, labels `grid-h5a-l28n40v60`), the basket
estimator's lookback and the band staying at the YAML's values; E3 under H1's reading. The base plan is 2 + 6 + 12 = 20 trials
before any grid. **E8 on a directional book:** the rule is H3's and its level cannot be loosened, and proposal §1 item 4 explains
why it is the family's likely first kill: its denominator is the net, its numerator the dispersion of per-name outcomes, so
for a diversified book with a small net E8 acts as a Sharpe test (`docs/HYPOTHESIS_H5.md` §8).

**The closure of H5 (E-56, 2026-11-07; `docs/decisions/gate_c_h5.md`):** the burn-in grid fired E6 for both variants (H5a
plateau 0.598 and six cliffs, H5b six cliffs, every cliff on the 7 → 14-day step) and the user decided that the rule
stands (`docs/decisions/h5_freeze.md` A2, option (i)). No validation-reading trial was spent, `N` stays 88, and the
document was never frozen, so the code still reads it as a draft and a validation-reading `H5` or `H5-dev` trial is
refused. Since E-57 (2026-11-08) the code reads the document's CLOSED status line (§5), and no trial at all, train-only
included, is registered under `H5` or `H5-dev`. **The E6-on-the-burn-in precedent has now been applied twice**: to H4b,
which left H4a to run, and to both variants of H5, which left the family nothing to run. **The program after five
families:** H1 FAIL, H2 withdrawn, H3 FAIL (E4 / E6 / E7), H4 FAIL (E8), H5 closed before the freeze at E6 on the
burn-in; rule R1's count is 88, so T2's threshold for a later family stays 0.05 until the count passes 100.

**The closure of the program (E-58, 2026-11-08; `docs/decisions/program_closure.md`):** the user answered
`docs/decisions/h6_proposal.md` §7 item 1 with «توقف، E-58» ("stop, E-58"), so the family search stops and no sixth
family is pre-registered; items 2–7 are moot. No kill level, threshold or rule of this section changed, and E6 on the
burn-in stands as written: any change to it is a program-level decision to take before a family is drawn. A fresh
registry holds **88** validation-reading trials (H1 39, H3 48, H4 1, H5 0) and **275 rows across all splits** (§5);
rule R1's count never resets, so a later proposal starts at 88, with twelve trials left at T2's 0.05 and the thirteenth
taking it to 0.01. The test split stays locked and its single-opening marker unwritten (§5); no paper or live path
exists. Since E-60 (2026-11-09) the decisions of H1, H3 and H4 are binding in code as H5's closure is: no new
validation-reading trial is registered under them and none of them unlocks the test split, train-only trials staying
admitted (§5; `config/family_decisions.json`), so `scripts/experiments/run_e1_to_e7.py` and a decision-window
`run_h3_campaign.py` are refused and the commands of this section stand as the record of how the runs were made.

## 8. Reproducibility (plan G.7)

`uv.lock` pins every dependency. Every run writes `artifacts/runs/<trial_id>/` with
`config.json` (strategy, risk and execution configuration with their hashes), `equity.csv`,
`per_bar.csv` (with the bar close; a finished run's `per_bar.csv`, `equity.csv` and `*.jsonl` may be gzipped, and
`cts/backtest/result.py::open_artifact_text` reads `<name>.gz` when the plain file is absent, the same content, the plain
file winning when both exist; the H3 decision campaign's directories rely on it, sheet D5 of the H4 freeze), `fills.jsonl`
(with slippage), `decisions.jsonl`,
`structure_events.jsonl`, `funding.jsonl`, `rejected_excess.jsonl`, `liquidations.jsonl`,
`metrics.json`, `audit.jsonl` and the per-run approval and OMS databases; the result files are
deterministic (two runs on the same inputs are byte-identical, `tests/test_determinism.py`), the
trial record carries the wall-clock timestamps. All randomness is confined to the post-hoc
statistics and its seed is recorded with every interval. A `replay` command that re-runs a
trial from its stored configuration and asserts identical output is Stage 5 work.

## 9. Symbol sets (task E-43; `docs/decisions/next_family_proposal.md` §6)

Status: **E-43 version** (2026-10-22). Family H3 trades a cross-section of USDT perpetuals, so the
harness runs a *symbol set* through one portfolio book: `cts/backtest/portfolio.py`
(`PortfolioRunSpec`, `PortfolioBacktest`, `run_set_from_store`), its data layer
`cts/backtest/dataset.py` (`MarketDataSet`) and the CLI (`python -m cts.backtest --symbol A
--symbol B …` or `--symbols-file config/universe_screen.json`). Everything of §1–§8 stays in
force; this section records only what a set adds. One `--symbol` still runs the single-symbol
harness of §1, unchanged byte for byte.

### 9.1 Data of a set

* **Registry rows.** `config/symbol_registry.csv` keeps its hand-checked rows (`BTCUSDT`,
  `ETHUSDT`). Every other symbol of a set gets its listed window at run time from
  `config/symbol_universe.csv` (`cts/data/universe_registry.py`): `listed_from` is the
  `exchangeInfo` onboard date when the snapshot has the symbol, else the first instant of the
  earliest month with any Vision file; `delisted_after` is `None` for an `active` row and the last
  instant of the last **funding** month for an `ended` one (kline files are not a delisting
  marker: Vision publishes zero-volume placeholder bars for months after a delisting,
  `docs/DATA_NOTES.md` §8, §10); the contract multiplier follows the `1000…` / `1M…` naming
  (informational: the accounting is `price × quantity` in USDT); rename history stays empty
  (renames are visible only as klines stopping while funding continues, DATA_NOTES §10). The
  committed rows win, unknown symbols and settled histories are refused, nothing is written back
  to the registry file, and the audit lines of a run list only the symbols of that run's registry.
* **Listing-span clipping.** Each symbol's request is `[max(start − warm-up, listed_from),
  min(end, delisted_after)]`, read through the same `SilverStore` (registry guard and the test-split
  lock of §5 per symbol, `tests/test_dataset.py`). A symbol listed after the window start or
  delisted before its end simply has fewer bars; a symbol without a bar inside the window stays in
  the set (it counts in the hash and the quality summary) but has no market data and is never
  traded.
* **Placeholder tails.** For a symbol the registry marks as ended, the loaded bar stream is cut
  after its **last bar with positive volume**; the dropped count is recorded. Active symbols are
  not cut (an untraded hour of a thin name is a market with no trades).
* **Hashes.** The per-symbol hash is the single-symbol `data_manifest_hash` over
  `[start − warm-up, end]` (months without a file contribute nothing, so clamping changes nothing);
  the set hash is `data_set_manifest_hash` over them (E-42 item 4, keyed by symbol). It covers every
  silver month file of klines, mark klines and funding in that span for every symbol of the set —
  placeholder months included, since they are files a run could read — not the rows kept.
  `trial.json` carries both (`data_manifest_hash` = the set hash; `notes.per_symbol_data_manifest_hash`).
* **Quality summary** (`data_quality.json`): per symbol the listed window, the clipped request, bars
  loaded and in window, flag counts, missing bars inside the stream and the longest gap, bars
  without a mark bar, settlements and the observed funding intervals in hours (1/2/4/8 h episodes,
  DATA_NOTES §9), placeholder bars dropped, months of the span without a silver file per dataset,
  and whether the symbol starts after the window start or ends before the set's last close.
* **Mark and funding reads (E-65, 2026-11-11).** In both harnesses a symbol without a mark-price dataset still has no
  mark bar (every bar counts without one, the `mark_missing` fallback of §2 and §9.2 applies, and the risk engine
  approves no entry without a mark price), and a symbol without a funding dataset still has no settlement; that is the
  only failure of the two reads that falls back. A mark or
  funding file whose rows break strict ordering or uniqueness, or that holds a null price or rate, **refuses the run**
  as a damaged kline file does: the same exception, before the trial is registered, and `python -m cts.backtest` exits
  1 with the traceback (`docs/decisions/program_closure.md` §9, E-65; `tests/test_fail_closed_reads.py`).
* **The CLI on a damaged file (E-67, 2026-11-11).** Since E-67 `python -m cts.backtest` reports such a file, a null
  funding rate included, as a bad input: one line `error: …` and exit 2, in place of the traceback and exit 1 above
  (§5). A null funding rate is now the loader's `DataIntegrityError`, naming the symbol, the dataset and the first
  settlement.

### 9.2 Event order at one close of the set

One loop over the **union of the bar close times** of the set, aligned on `close_time_ms`
(`MarketDataSet.iter_closes`). At every close *t*:

1. For every symbol with a bar closing at *t*, in sorted symbol order: the settlements due since
   the symbol's previous processed bar — those whose nominal instant is this bar's open and any that
   fell inside a gap of this symbol's bars — applied to the position carried into the bar, **before**
   its fills, at the mark known at the settlement instant (§2 "Funding", ERRATA E1; a settlement
   older than one interval after the last mark bar falls back to the last kline close flagged
   `mark_missing`); then the fills of that symbol's orders decided at earlier closes, at this bar's
   open, within its range and its own participation cap; then settlements later inside the bar;
   then the book is marked at the kline close. Once every symbol of the close is marked, the
   **cross-margin liquidation check** runs once for the whole account (E-45,
   `SimulatedExchange.check_liquidation`): the maintenance margin is the sum over every open position
   at its mark — the mark close of the symbols that closed at *t*, the latest known mark of the others
   — and is compared with the account's equity at those marks; a breach liquidates every position at
   its mark with the penalty fee, one fill per symbol, and the event keeps every symbol's inputs
   (`legs` in `liquidations.jsonl`). With one position this is the per-symbol rule of §2 to the digit
   (the single-symbol harness still runs that rule inside `on_bar_close`; the goldens of
   `tests/test_portfolio_harness.py::TestGoldenSingleSymbol` pin the equality).
2. The PnL identity across symbols and the venue/book reconciliation are asserted once.
3. **Forced closes** (§9.3).
4. The risk engine's per-close update **once** on the portfolio equity (`RiskEngine.on_close`:
   UTC-day roll, reference and all-time peaks, daily-loss and drawdown checks, then the realized-
   volatility state of every symbol that closed; a halved cap per symbol whose limit is active), then
   its flatten (every open position, each through its own symbol's market state) or reduce intents.
   Then, when the risk YAML sets the delisting-window keys (E-45, `docs/HYPOTHESIS_H3.md` §7.6,
   `docs/RISK_POLICY.md` §8), the **causal delisting window** of every symbol seen so far is updated
   from what is known at *t* — its last settlement older than `delisting_missing_settlement_intervals`
   × its declared funding interval, its last `delisting_zero_volume_bars` bars all without quote
   volume, or its last bar older than `stale_bar_intervals` intervals — every entry and exit is
   recorded with its trigger (`delisting_windows.jsonl`, an audit line), an entering symbol's queued
   orders are cancelled, and a position held inside the window is closed by a reduce-only market
   intent at the next available open at the normal slippage (source `delisting_window`; asked again
   while it stays open with nothing queued, e.g. after a zero-volume fill bar rejected the fill). The
   window ends when none of the three triggers holds (a settlement and a traded bar reappeared).
5. The decision source sees the `CloseView` (the bars that closed, each symbol's structure signal and
   regime label, every position, the equity, the latest bar of every symbol, the ended symbols) and
   answers per symbol; one risk decision per intent in sorted symbol order (the per-symbol limits,
   and the leverage limit on the portfolio's gross notional, as in `docs/RISK_POLICY.md`); the OMS
   queues every approved order for its symbol's next bar.
6. One per-bar row per symbol that closed (its position, the portfolio equity, its close) and one
   equity point for the portfolio.

A symbol without a bar at *t* (gap, not yet listed, delisted) is skipped for that close with its
position carried and marked at its latest mark; the stale-bar rule of the risk engine refuses new
exposure in it while its last bar is older than `stale_bar_intervals`, reduce-only exits pass.
Warm-up closes feed the structure engines, the regime detectors, the strategies and the risk
engine's volatility state, trade nothing and are absent from the logs.

The decision source of this stage is `PerSymbolStrategies`: one single-symbol strategy instance
per symbol (any of the catalog, e.g. `buy_hold` or `bos_choch` on every symbol) through the Phase-1
allocator, one net position per symbol. `cts/strategies/portfolio.py` fixes the seam for E-44:
`PortfolioStrategy.on_close(view) → {symbol: target weight}`; the allocator that turns weights into
intents (reduce-only first), volatility targeting, the rank buffer and minimum-notional handling do
not exist yet.

### 9.3 The forced-close rule (delisting, rename, trailing hole)

A symbol whose **last loaded bar closes before the set's last close** has its data end inside the
run. At that close, after its own bar is processed and before the risk engine runs, the venue
closes any open position of the symbol at the **close of that bar** at `close × (1 ∓ m × s)`,
`m = 2` (`--forced-close-slippage`), clamped to the bar's range (`slippage_clamped` when it is), with
the taker fee; every order of the symbol still queued is cancelled (`symbol_ended:<reason>`); an
audit line `kind = forced_close` and a row in `forced_closes.jsonl` record it (the fill carries
`strategy_id = forced_close`, `reduce_only = true`); the symbol accepts no further intent. The reason
is `delisted` when the registry has a delisting instant and `data_ends` otherwise (a renamed
contract whose klines stop while funding continues, or a trailing hole in an active symbol — the
harness cannot carry a position past the end of its knowledge, and cannot tell the two apart from
the data). Because the loader has cut the placeholder tail, this is the symbol's last *traded* bar,
never a placeholder (DATA_NOTES §8). It is a venue event like a liquidation, not an order: the
exchange settles the positions of a contract it delists, the delisting is announced days ahead, and
the doubled slippage stands for the thin last session. `tests/test_portfolio_harness.py::TestForcedClose`
pins the price, the fee, the cancellation, the audit line and the absence of later decisions.

A delist-and-relist gap (`BNXUSDT`, `ICPUSDT`, `TLMUSDT`, DATA_NOTES §8) is a gap whose bars resume,
so the rule above never fires for it. Under the E-45 delisting window (§9.2 step 4; only when the risk
YAML sets its keys, as `config/risk/h3.yaml` does) the position is closed by a reduce-only intent
queued two intervals into the gap and filled at the first open after it; without the keys (H1,
`h3_dev.yaml`) a per-symbol source carries the position through the gap as before, and a portfolio
strategy closes the name at its next daily decision because the universe rule has excluded it (E-44).

### 9.4 Trial record and artifacts

The registry row is the one of §5 with `symbol` = the symbols joined by `+` (sets of more than
eight symbols: `set[N]`, the list in the notes), `data_manifest_hash` = the set hash,
`reads_validation` from the window, the ceiling from the governing document, and notes carrying
`run_kind = symbol_set`, `symbols`, `symbol_count`, `symbols_with_bars`, `universe_source`,
`screen_rule_id` (the `rule_id` of a `universe_screen.json` given to `--symbols-file`),
`data_set_manifest_hash`, `per_symbol_data_manifest_hash` and the forced-close multiplier. The
test-split lock is the single-symbol one: the loader refuses any symbol whose clipped request
touches the split and the harness guard runs `check_test_unlock` with the family's document and
record (the trial id as the opening token).

`artifacts/runs/<trial_id>/` holds the files of §8 — `equity.csv` is the portfolio curve,
`per_bar.csv` has one row per symbol and close, `fills.jsonl`, `funding.jsonl` and `decisions.jsonl`
carry the symbol column — plus `forced_closes.jsonl`, `data_quality.json` and `metrics.json` in the
portfolio layout (`closes`, `symbol_bars`, the totals of §8's metrics, `forced_closes`,
`symbols_ended`, and `per_symbol` with bars, exposure, fills, closed trades, decisions, funding
events and the attribution realized / fees / funding / unrealized / net from the book). A set of one
symbol writes byte-identical `equity.csv`, `per_bar.csv`, `fills.jsonl`, `funding.jsonl`,
`decisions.jsonl`, `structure_events.jsonl` and audit lines to the single-symbol harness
(`tests/test_portfolio_harness.py::TestGoldenSingleSymbol`); only `metrics.json` and `config.json`
have the set layout. Two set runs on the same inputs are byte-identical, and shifting one symbol's
bars after an instant changes nothing before it (`TestDeterminismAndLookAhead`).

### 9.5 Deferred

* **E-44** — `PortfolioStrategy` implementations, the weight allocator (reduce-only first),
  volatility targeting, the rank buffer, minimum-notional handling, the causal daily universe from
  `cts.data.universe_screen.causal_daily_top`.
* **E-45** — done (2026-10-25): the Phase-2 limits of `docs/HYPOTHESIS_H3.md` §7 (§10.7 below;
  `docs/RISK_POLICY.md` §8), the cross-margin check of §9.2 step 1, the delisting window of §9.2
  step 4 and §9.3, the exchange step sizes (`--exchange-step-sizes`).
* **E-46** — done (2026-10-26, §10.7): the per-leg and per-symbol attribution, funding received versus paid, the
  rename history of the registry (`config/symbol_registry.csv`), the symbol-set reader of `cts/analytics/artifacts.py`.

### 9.6 Measured (2026-10-22, this Mac, Python 3.13, real train data)

Integration trials `e43-integration-buy_hold-5sym-2021Q1` and `…-r2` (`purpose = integration`,
`hypothesis_id = H3-dev`, train-only, `reads_validation = false`; `r2` is the record whose data
hashes match the final backfill pass — a cached pass re-ingests the silver files with a new
`ingested_utc` stamp and changes every hash, which is why the first row's hashes are stale; the two
runs' equity, fills, per-bar, funding and decision files are byte-identical): `buy_hold` on `ADAUSDT`,
`ATOMUSDT`, `AVAXUSDT`, `AXSUSDT`, `BTCUSDT`, window 2021-02-01 → 2021-04-01 with the default
8,760-bar warm-up (`AXSUSDT` and `AVAXUSDT` clipped to their listings: 3,161 and 4,553 bars loaded
against 10,176 for the others).

| phase | measured |
|---|---|
| whole CLI run (`/usr/bin/time -l`: imports, registry bootstrap with the 37 H1 rows, hashing, loading, loop, artifacts) | 9.3 s wall, 7.9 s user, **269 MB** maximum resident set (`r2`: 8.1 s, 311 MB) |
| `load_market_data_set` (5 symbols, 38,109 bars, 4,763 settlements, set hash over 15 silver datasets) | 1.3 s |
| structure engines + loop + artifacts, 1,416 closes / 7,080 symbol-bars, 6,176 risk decisions, 86 fills | 3.8 s (`buy_hold`); 3.1 s with `bos_choch/leg_following` (114 fills) |
| artifacts | 14 MB (12 MB of them `audit.jsonl` and `decisions.jsonl`: one decision per symbol and close under Phase-1 limits) |

So the loop costs about 0.5 ms per symbol-bar plus about 0.4 ms per risk decision; a 237-symbol
run over the 2021-02 → 2025-05 decision window (≈ 7.5 M symbol-bars) is on the order of an hour
of loop time plus the per-symbol structure engines, not minutes — acceptable for E-44's
development runs, and the first thing to measure again once the portfolio allocator replaces
one decision per symbol and close. The Phase-1 limits (1,000 USD unit on 2,000 USD, 1× leverage,
3 % daily loss, 15 % drawdown halt) are single-symbol sized: five buy-and-holds fill two of them,
hit the daily-loss flatten repeatedly and the drawdown halt after a month, which is what the
registered record shows (6,090 rejected decisions, 43 closed trades, `halted = true`); the
portfolio limits are E-45's.

## 10. Portfolio strategies, the weights allocator and the causal universe (task E-44; proposal §6)

Status: **E-44 version** (2026-10-23). Family H3 is a cross-sectional rule: one decision per day
over a universe of perpetuals, sized as a basket. This section records what E-44 added on top of
the symbol-set harness of §9 — the strategy interface and its data, the causal daily universe,
the H3 strategies and their baselines, the allocator that turns weights into intents — and what
remains for E-45/E-46/E-47. **Every parameter value in this stage is configuration with the
proposal's placeholder values** (`config/strategies/*.yaml`, each file says so); nothing was tuned
on data, and the pre-registration E-47 fixes the values. §1–§9 stay in force; one `--symbol` still
runs the single-symbol harness unchanged (`tests/test_portfolio_harness.py::TestGoldenSingleSymbol`).
**E-51 (2026-11-03)** added the causal daily close series to §10.1 and the three strategies of family
H4 to §10.3 on this infrastructure, unchanged otherwise. **E-52a (2026-11-04)** wrote `docs/HYPOTHESIS_H4.md` as a
DRAFT skeleton whose §8.1 block binds the family's tooling (the draft lock now refuses a validation-reading `H4-dev`
trial), made the campaign runner family-aware (§7) and recorded the H4 burn-in calibration and campaign under
`docs/HYPOTHESIS_H4_calibration/` (§10.7); the prose of the document is E-52b's, the freeze E-53's. **2026-11-04**
(branch `claude/t8-funding-regime`): the momentum strategies record the universe's `funding_per_day` so that the
funding regime of H3 §4.2 is computable for an H4 run (§10.3, §10.7); H3's outputs are byte-identical
(`docs/HYPOTHESIS_H4_calibration/byte_identity_t8.txt`). **E-53 (2026-11-04)** froze `docs/HYPOTHESIS_H4.md` (§7, §10.7).

### 10.1 What a portfolio strategy sees (`cts/strategies/portfolio.py`)

The `CloseView` of §9.2 gained two per-symbol series in E-44 and a third in E-51, each **bound to the
close** so that nothing later is reachable, and each refused by the view's validation when bound after
the close:

* `view.funding[symbol]` — the funding settlements known at the close: `last()`, `since(start)`
  (a trailing time-based window `(start, close]`) and `all()`, each settlement as
  `(time_ms, rate, interval_ms)`. The interval is the period the settlement's rate applies to: the
  observed spacing since the previous settlement, capped at the interval the data declares for it
  (`funding_interval_hours`, DATA_NOTES §9; a hole in the files covers at most the declared
  interval, a shortened schedule is read from the spacing); the first settlement of a history takes
  the declared interval, else 8 h. The loaders now read the declared column into
  `MarketData.funding_interval_hours` (in-memory fixtures leave it empty).
* `view.daily_quote_volume[symbol]` — the causal daily quote-volume series: the **sum of the 1h
  bars' `quote_volume` per UTC day** with the bar count, **completed days only** (a day is complete
  when its last instant is at or before the close, so at the 00:00–01:00 close the latest observation
  is yesterday). Days without a bar are not observations; a day of zero-volume placeholder bars is
  an observation of zero. The research store has no daily klines for the union, which is why the
  harness derives the series from the bars it loaded; on the real train data the derived universe
  equals the E-42 screen's causal month lists in rank order (`tests/test_daily_universe.py`).
* `view.daily_close[symbol]` (E-51, the price series of family H4) — the causal daily close series:
  the **close of the last 1h bar of each UTC day**, on the same calendar of **completed days** as the
  volume series (at the 00:00–01:00 close the latest observation is yesterday's close), one `Decimal`
  per symbol-day and nothing per bar (the memory model of §11). `close_on(day)` answers the close of
  exactly that completed day or `None`: days without a bar are not observations and are never
  interpolated; a day of zero-volume placeholder bars inside a live history (an exchange outage; the
  loader has cut a delisted symbol's tail, §9.3) is an observation of its frozen close, as it is an
  observation of zero volume for the universe rule. The harness builds it in the same transient pass
  over each symbol's bars as the volume series (`DailyCloseHistory` / `DailyCloseKnown` /
  `DailyCloseAtClose`); views built without it (E-43 call sites, the single-symbol harness) carry an
  empty accessor and are unchanged.

`PortfolioStrategy.on_close(view)` returns **target weights** — signed fractions of equity at full
scale, absolute sum at most 1, a weight of zero or an absent symbol meaning flat — or **`None`** to
hold what the book has (no intents at that close). Causality is tested through the harness: what
the view exposes at every close equals what the data knows at that instant (settlements, completed
days, the last completed day's close), and flipping every settlement after an instant, or permuting
a symbol's bars after it, changes no decision, fill, equity point or allocation before it — for the
carry strategies and, on the bars alone, for the momentum strategies (`tests/test_portfolio_view.py`,
`tests/test_portfolio_strategy_runs.py`).

### 10.2 The causal daily universe (`cts/portfolio/universe.py`)

On decision day `d` the universe is the top `N` candidates (placeholder 30) by the **trailing
30-day median daily quote volume as of `d − 1`** (`[d − 30, d − 1]`, right-closed on the ranking
day). A candidate is a perpetual (settled histories never; the kind is read from the name as
`config/symbol_universe.csv` does), whose data has not ended (`view.ended`), with an observation on
`d − 1`, at least 60 completed days of history through `d − 1`, at least 20 observations in the
window and a strictly positive median; ties by symbol name. These are the semantics of
`cts.data.universe_screen.causal_daily_top` on the E-42 screen's ranking, tested equal on fixture
data for every day and every `N`, and every symbol the rule ever selects lies inside the screen's
union (fixture and real data). Because the history counts come from the loaded bars, a run's
warm-up must cover at least the 60-day minimum (the 2,400-bar warm-up of the integration runs,
100 days, also warms the volatility target) for the universe to be exact at the window start.

### 10.3 The strategies (`cts/strategies/carry.py`, `cts/strategies/momentum.py`, `cts/strategies/tsm.py`; catalog names in `strategy_ids()`)

Every strategy decides at the **decision close** — the close of the hourly bar that opened at
`decision_hour_utc` (placeholder 0: the 00:00–01:00 UTC bar, so the 00:00 settlement is known and
the fills happen at the 01:00 open, §1) — and answers `None` at every other close: positions are
held between daily decisions, there are no intraday changes. The quantile legs, the rank buffer, the
dollar-neutral weights, the decision record and the leg state of every ranked strategy live once in
`RankedLegsStrategy` (`carry.py`, factored out in E-51): a subclass supplies its signal and says which
end of the ranking it shorts.

* **`rank_carry` (H3a).** Signal per universe symbol: the **realised funding rate per day** over
  the trailing `signal.lookback_days` (placeholder 3) — `Σ rate_i / Σ interval_i` over the
  settlements known at the close whose instant lies in `(close − lookback, close]`, intervals in
  days. This is the time-weighted mean of each settlement's per-day-equivalent rate, so a 4 h
  symbol paying 0.01 % six times a day and an 8 h symbol paying 0.02 % three times a day compare
  by what they pay per day, across schedule changes inside the window. (The brief's "time-weighted
  mean realised funding rate" is read as this per-day rate; a mean of per-settlement rates weighted
  by their intervals would not be comparable across schedules. E-47 fixes the definition.) A
  symbol without a settlement in the window has no signal and is not ranked (recorded). The ranked
  universe, highest funding first, ties by name, gives the legs: **short the top quantile, long the
  bottom quantile** (`legs.entry_quantile`, placeholder 0.2; leg size `⌊q × n⌉` over the `n`
  ranked names, 6 of 30), equal dollar weight within a leg, legs of equal gross (`∓ ½ / n_leg`):
  the weights sum to zero and their absolute sum to one. When either leg would be empty, both are.
* **`rank_carry_buffered` (H3b).** As H3a with the rank buffer: a name enters a leg inside the
  top/bottom `entry_quantile` (0.2) and leaves only outside the top/bottom `exit_quantile`
  (0.4), ranks measured in the day's ranked universe; a name that drops out of the universe or
  whose data ends leaves its leg; the configuration requires `entry < exit ≤ 0.5` (H3a requires
  `exit = entry`). Membership is strategy state (`state_dict`).
* **Baselines (proposal §3).** `market_ew`: equal-weight long of the day's universe, rebalanced
  daily, gross = equity (no volatility target). `market_vol_targeted`: the same weights with the
  volatility target of 10.4 switched on in its YAML. `naive_carry`: short every universe name whose
  last known settlement rate is positive, long every one whose rate is negative, equal weights, no
  ranking, not dollar-neutral, sized through the same volatility target as `rank_carry` so the
  comparison isolates the ranking. `btc_buy_hold` and `flat`: the single-symbol baselines wrapped
  into portfolio strategies (`SingleSymbolPortfolioStrategy`: the inner `buy_hold` / `flat` of the
  catalog on `params.symbol`, a weight of +1 / −1 / nothing whenever its target changes or while
  the book is not at the target inside the window, so a buy-and-hold trades once and `flat` never;
  `flat.yaml` is the untouched H1 file). On a set run the CLI routes every name of the portfolio
  catalog through the weights allocator (`cts.strategies.catalog.is_portfolio_strategy`).

Family H4 (task E-51, `cts/strategies/momentum.py`; the values of `docs/decisions/h4_proposal.md` §3, **fixed by
`docs/HYPOTHESIS_H4.md`, frozen at E-53 with its record `config/preregistration_h4.json`; ceiling 60; H4b was killed on the
burn-in grid and spends no validation-reading trial, its YAML the frozen record**; the universe, sizing, interval and
decision hour of the three YAMLs are H3's, copied verbatim):

* **`rank_momentum` (H4a).** Signal per universe symbol: the **close-to-close return over the
  trailing `signal.lookback_days` completed UTC days ending `signal.skip_days` days before the
  decision day** — with `d` the decision day and `C(k)` the close of the last 1h bar of completed
  day `k` (`view.daily_close`), `C(d − 1 − skip) / C(d − 1 − skip − lookback) − 1`; at the
  placeholders 21 and 1 (the classic "21-1": the most recent completed day `d − 1` is skipped),
  `C(d − 2) / C(d − 23) − 1`. Both closes must be observed on exactly those days; a symbol with
  either day missing has no signal, is not ranked and is recorded under `no_signal` (nothing is
  interpolated); the decision day itself never enters the signal, whatever the decision hour;
  `Decimal` arithmetic. The legs are `rank_carry`'s with the sign reversed: **long the top quantile,
  short the bottom quantile** (`legs.entry_quantile` 0.2, `⌊q × n⌉` over the `n` ranked names, 6 of
  30), equal dollar weight within a leg, legs of equal gross (`± ½ / n_leg`), dollar-neutral —
  formally carry's leg rule on the negated signal (the lowest return is ranked first and shorted), so
  ties resolve by name exactly as carry's do. The record carries `trailing_return` per ranked name and
  `signal_window` (the two days read), beside the leg entries carry records, and — since 2026-11-04, for the
  funding regime of `docs/HYPOTHESIS_H3.md` §4.2 that family H4 keeps for T8's second family of slices and for
  E5 — `funding_per_day`: the realised funding rate per day of H3 §1.2 (`funding_rate_per_day` over
  `view.funding`, causal by construction) for every name of the day's universe with a settlement in the window,
  at the **fixed 3-day lookback** of §4.2 (`FUNDING_REGIME_LOOKBACK_DAYS`: not a parameter of H4, read from
  no YAML), name → `str(Decimal)` in name order — the quantity carry's `signal_per_day` holds over the same
  names, so `cts/analytics/regimes.py::funding_regime` labels a momentum run and a carry run on the same data
  alike (it reads `signal_per_day` where a record has it and `funding_per_day` otherwise). It enters no weight.
* **`rank_momentum_buffered` (H4b).** H4a with `rank_carry_buffered`'s rank buffer: a name enters a
  leg inside the top/bottom `entry_quantile` (0.2) and leaves only outside the top/bottom
  `exit_quantile` (0.4); the same configuration rules and the same leg state as H3b.
* **`naive_momentum`** (the mechanistic twin, proposal §3). `naive_carry`'s conventions on the
  momentum signal, kept to the letter: no ranking, long every universe name whose trailing return is
  positive, short every one whose return is negative, equal weights `± 1 / n` over the `n` names
  with a non-zero signal, **not dollar-neutral** (a return of exactly zero is no signal, as a zero
  rate is for `naive_carry`); sized through the same volatility target as `rank_momentum` so the
  comparison isolates the ranking; its record carries `funding_per_day` as the ranked strategies' do. All three
  declare `hedged_book = True` (§10.4's E-45 limits apply), as `naive_carry` does.
* **`tsm_vol_scaled` (H5a, `cts/strategies/tsm.py`, E-54; `docs/HYPOTHESIS_H5.md` §1.2–§1.3, closed before its freeze).** Every universe name
  with a signal and a volatility on the side of its own 21-1 return (`MomentumSignal`, H4a's), with the weight `sign(rᵢ) / σ̂ᵢ`
  normalised to unit gross; `σ̂ᵢ` (`RealisedVolatility`) is the sample standard deviation of the trailing `volatility.lookback_days`
  daily close-to-close returns ending at `d − 1` × √365 (31 closes at 30; a missing day or a zero variance means no volatility;
  nothing interpolated). The book is directional: `hedged_book = False`, so §10.4's net-drift and BTC-equivalent limits are
  recorded and not applied. The record carries `signalled`, `held_long`, `held_short`, `no_signal`, `no_volatility` beside
  `trailing_return`, `volatility` and `funding_per_day`.
* **`tsm_vol_scaled_banded` (H5b).** H5a with a no-trade band, a plain threshold without hysteresis or state: a name is held
  long only while `zᵢ = rᵢ / (σ̂ᵢ √(lookback / 365)) ≥ +band.z` (0.5), short only while `zᵢ ≤ −band.z`, else flat and counted
  under `banded`.
* **`naive_tsm`** (H5's mechanistic twin). `naive_momentum`'s rule exactly on an unhedged book (`hedged_book = False`): the sign of
  the same return, `± 1 / n`, the same basket volatility target; it differs from H5a in the per-name volatility scaling alone.
  The three declare `full_book_rule = "all_signalled"` (`cts/analytics/decomposition.py`): a day on which every signalled name is
  held or banded; T4's count also asks for the day's universe at `top_n` and a warm basket estimator
  (`docs/HYPOTHESIS_H5.md` §1.5), and the rule alone is reported beside it.

### 10.4 The weights allocator (`cts/portfolio/weights.py`)

* **Gross target** `= equity × gross_fraction × f`, `gross_fraction ≤ 1` (placeholder 1: the
  Phase-1 leverage rule, which the risk engine enforces anyway — nothing here bypasses it) and
  `f = min(1, σ_target / σ̂_t)` when the volatility target is on and warm. `σ̂_t` is the trailing
  realised volatility, annualised with √365, of the **unit-gross basket** the weights describe
  (the equal-weight long-short basket of H3, the equal-weight long basket of
  `market_vol_targeted`) over its last `lookback_days` (placeholder 30) returns between consecutive
  decisions: at each decision the return of the previous decision's basket,
  `Σ w_prev × (p_now / p_prev − 1)` at the latest closes the view knows, is appended; a decision
  with no basket records no return. `σ_target` placeholder 5 % annualised (proposal §3: to be
  derived in E-47 from the drawdown bound). **While `σ̂_t` is not warm the factor is
  `warmup_gross_fraction`, placeholder 0: no exposure.** Why: a volatility target without an
  estimate is a guess, every uncertainty of this platform resolves to *no new exposure* (plan
  H.5), and the warm-up bars exist precisely so that the estimate is warm at the first in-window
  decision (30 daily returns need 30 decisions with a non-empty basket, hence a universe, hence
  60 days of history: a 100-day warm-up covers it). The decision record carries `σ̂_t`, the
  factor and the gross target.
* **Targets and intents.** Target notional per symbol `= weight × gross target`; the desired
  change is the difference to the current signed exposure (quantity × latest close). A change of
  side closes the position (reduce-only) and opens the new one; a smaller target of the same side
  is a reduce-only cut; a larger one an increase by exactly the difference (never beyond the
  target: no pyramiding); a symbol absent from the weights is closed; one net position per symbol.
* **Ordering.** Every reduce-only intent first, in symbol order, then every opening or increasing
  intent, in symbol order — across symbols: the source hands the harness the order
  (`OrderedDecisions.intent_order`), which puts the intents to the risk engine in it and queues
  the approved orders in it, so the venue fills the exits before the entries at the next open.
  (The per-symbol source of §9 is unchanged: symbol by symbol.)
* **Minimum notional.** An opening or increasing intent, or a partial reduction, below the
  symbol's exchange minimum (`config/symbol_universe.csv` `min_notional`, passed by the CLI as
  `PortfolioRunSpec.min_notional_usd`, else `sizing.min_notional_default_usd` = 5 USDT) is
  **skipped and recorded** in the decision record (`skipped`, with the reason and the minimum); a
  full close is never skipped. Weights naming a symbol without a price, or an ended symbol, are
  skipped with their reason too. The Phase-1 risk minimum (`min_order_notional_usd`) remains the
  engine's own check.
* **The risk engine still decides.** Every intent goes through `RiskEngine.evaluate` in order.
  `config/risk/phase1.yaml` (unchanged, sized for one symbol on 2,000 USD) binds a portfolio at
  the 10,000 USD scale in two places: `max_order_notional_usd` (1,000) refuses any single leg above
  it (`btc_buy_hold`'s one order, or a leg of a basket of few names at full scale — the test
  fixture's 2,500 USD legs), and `min_order_notional_usd` (100) refuses the **daily rebalance
  deltas** below it, so the book drifts from its targets (750 of 2,133 intents in the burn-in run
  of 10.8; the ~155 USD legs themselves passed). For the development runs `config/risk/h3_dev.yaml`
  changes only those two bounds (5,000 and 10) and keeps every other limit; it is labelled not
  calibrated and not for any decision-window run — the Phase-2 limits of E-45 replace it.

### 10.5 What the set loop does differently with a portfolio strategy

The loop of §9.2 is the same; step 5 takes the intents in the source's order (above) and a
symbol with intents but no bar at the close (a gap) is decided against its latest bar, where the
stale-bar rule lets only reduce-only exits pass; the per-bar label of every symbol with a bar is
the direction of its held target weight. The decision records are written as
`allocations.jsonl` (one line per decision, warm-up included with `in_window = false`: equity,
gross target, factor, `σ̂`, weights, targets, the intents in order, the skips, and the
strategy's diagnostics — universe, candidates, exclusions, ranked count, legs, per-day signals,
settlements in the window). `metrics.json` adds `funding_paid_usd` / `funding_received_usd`,
`window_days`, `traded_notional_per_day_usd`, `turnover_per_day`, the mean and maximum gross
exposure fraction (Σ |quantity × close| / equity over the closes) and an `allocation` block
(decision days, mean names per leg, mean factor, mean gross-target fraction, mean `σ̂`, warm
decisions, intents, skips). `config.json` records `portfolio_strategy` and the per-symbol
minimum notionals. The research scale is the execution config's `initial_equity_usd`:
`config/execution/h3_research.yaml` is `phase1.yaml` with 10,000 USD — a scale at which twelve
positions clear the per-symbol minimum notional (proposal §3, §7 item 3), not a capital
allocation (plan L.15 stays open).

The book's identity check (`PortfolioState.assert_identity`) compares the per-position totals with
the book totals within its 10⁻⁹ tolerance instead of exactly: a position that was increased
carries a volume-weighted entry price with the full 28 digits of the Decimal context, so two sums
of rounded realized-PnL terms in different orders differ in the last digit (10⁻²⁶ USD observed);
the single-symbol harness, which never adds to a position, is unaffected.

### 10.6 Configuration: fixed by the H3 pre-registration draft (E-47)

`config/strategies/rank_carry.yaml`, `rank_carry_buffered.yaml`, `market_ew.yaml`,
`market_vol_targeted.yaml`, `naive_carry.yaml`, `btc_buy_hold.yaml` carry the values **fixed by
`docs/HYPOTHESIS_H3.md`** (a DRAFT until its freeze; the values are the proposal's a-priori design, checked
and not fitted on the burn-in); their canonical-JSON hash is the trial's `config_hash` and
`tests/test_h3_preregistration.py` asserts they equal the document's §8.1 `primary_params`. What E-47
decided, with the section of the document that holds the reasoning: the signal is the per-day rate of 10.3
with the interval convention of 10.1 (§1.2); lookback 3 days, `N` 30, quantile 20 %, the buffer 20 % / 40 %
(§1.1–§1.3); `σ_target` **5 %** derived from the 15 % halt and the 25 % T9 budget over the 4.33-year window
(§3.2); the warm-up rule stays *no exposure* (§3.1); the decision hour stays the 00:00–01:00 close (§1.4);
the minimum-notional source is `config/symbol_universe.csv` with a 5 USDT default for the 32 ended symbols
without a snapshot value (§3.3); the rebalance threshold is `max(exchange minimum, 10 USD)` with no relative
band (§3.4); the forced close of 9.3 stays the backtest's delisting rule, its non-causal component is stated,
E-45's causal delisting window limits new exposure and a registered sensitivity (E9) quantifies the forced
closes (§7.6); the baselines' sizing: `market_ew` at full gross, `market_vol_targeted` and `naive_carry`
through the same volatility target, `btc_buy_hold` at a fixed 10 % of equity (§5). The research scale of
10,000 USD (confirmed as a research setting, not a capital allocation) and what an INCONCLUSIVE outcome unlocks
(Option A: a 12-month paper-trading period when T1 passes, no live path) were **decided by the user in writing on
2026-10-28** (`docs/decisions/h3_freeze.md` A1, A2; §3.3, §11 of the document carry the texts). The envelope is the
complete `config/risk/h3.yaml` (every key of §7.1–§7.6, E-45); `h3_dev.yaml` is for development only. The twelve
burn-in calibration runs behind every number are in `docs/HYPOTHESIS_H3_calibration/` (§12). **The document was
frozen on 2026-10-28 (E-48):** `registered_utc` set, the SHA-256 of the committed file in `config/preregistration_h3.json`,
imported by the registry at bootstrap; `docs/HYPOTHESIS_H3_ERRATA.md` holds the three disclosures of the freeze sheet.
What remains is the first decision-window run — the two §9 decision runs under `H3`, with E0, E2, E1, E3, E8 and E9
evaluated on them before anything else is spent. *(2026-11-06: done — the campaign ran 2026-10-31 → 2026-11-03 and
Gate C failed for both variants, §7; `docs/decisions/gate_c_h3.md`.)*

### 10.7 Deferred

* **E-45 — done (2026-10-25).** The Phase-2 limits of `docs/HYPOTHESIS_H3.md` §7.2–§7.6 as eight
  optional keys of the risk YAML (`cts/config/loader.py` `PHASE2_RISK_LIMIT_KEYS`; every one explicit in
  `config/risk/h3.yaml`, which equals the document's §8.1 `h3.envelope`; none in `phase1.yaml`, whose
  hash and behaviour are unchanged), the halt with resume and the stop verified on the portfolio loop,
  the cross-margin liquidation check (§9.2 step 1) and the exchange step sizes. Where each limit is
  applied and what it records: `docs/RISK_POLICY.md` §8. The interpretations E-45 fixed where §7 left
  room, for the freeze (E-48) to confirm or amend — none bends a pre-registered value:
  1. *§7.2 per-asset cap:* the cap in force is `min(max_position_notional_usd, per_asset_fraction_of_equity ×
     current equity)` (the fixed USD value stays a ceiling at any scale; the fraction binds when equity
     falls), halved as before while the symbol's abnormal-volatility limit is active. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B1).**
  2. *§7.3 "actual net, after the intents are planned":* the **post-exit net** — the net the book
     carries once the plan's reduce-only intents have filled and before any opening intent, which the
     risk engine may refuse (fail closed) — measured against the target net `Σ targets`. The trim
     replaces, on the heavier leg, the plan's intents for its smallest post-exit positions by full
     reduce-only closes (smallest first) until the bound holds; a position whose full close would
     overshoot past the bound on the other side (post-exit exposure > |drift| + cap) is cut by exactly
     the excess |drift| − cap instead (floored at the symbol's exchange minimum so that no dust order is
     asked; the remainder stays above 2 × cap), which restores the bound and ends the trim — a trim is
     applied only while it reduces |drift|, so the loop never cascades through the leg and never leaves
     the book one-sided (the orchestrator's verification found the cascade; fixed before the PR, with no
     effect on the pre-flight artifacts since both runs recorded 0 breaches); a planned increase of a
     trimmed name is dropped; nothing is opened. Exemption: the strategy's `hedged_book` declaration (`False` for
     `market_ew`, `market_vol_targeted`, `btc_buy_hold`, `flat`; a strategy that declares nothing is
     hedged), never a name list; the record still carries the measurement for an exempt strategy. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B2).**
     The post-exit reading and the trim rule are the frozen text; §7.3 of the document carries the burn-in maxima
     under this reading (9.17 % / 6.41 % of equity against the 10 % cap, unchanged) next to the current-net 3.0 % /
     3.2 %, and states that the limit will act on some decision-window days with every action recorded.
  3. *§7.4 betas:* a return pair exists only when the symbol and `BTCUSDT` both closed at two
     consecutive decisions (no pair spans a gap); `β = 1` below `beta_min_pairs` pairs **and** when the
     reference did not move over the window; the gross the rule bounds and scales is the **σ-targeted
     gross target of §3** (equity × gross fraction × the volatility factor, i.e. the exposure the book
     actually carries after the volatility sizing, not equity × gross fraction), and the scale-down is
     `gross = cap / |Σ wβ|` of that gross with the weights unchanged. With no pairs at all every β is 1, so a dollar-neutral book's `Σ wβ` is 0 and the limit
     cannot bind — the fail-closed value protects a one-sided book, not a hedged one (stated, not
     changed). The per-decision `Σ wβ`, the betas, the pair counts and the fail-closed names are in
     `allocations.jsonl` for every strategy (E-46 reads them). **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B3).** §7.4 of the
     document carries the per-decision maxima (|Σ wβ| 0.374 / 0.393; BTC-equivalent exposure 9.91 % / 8.71 % of
     equity against the 10 % cap, unchanged) next to the ex-post β ≈ 0 and states that the limit will act on some
     decision-window days.
  4. *§7.5 liquidity cap:* applied by the risk engine to opening or increasing intents only (reduce-only
     exits bypass every limit, `docs/RISK_POLICY.md` §4); the measure is the universe measure of §1.1 as
     of `d − 1` computed by the harness with the strategy's `params.universe` (defaults for a strategy
     without one); an intent with **no measure** (history below the minimum, no observation on `d − 1`)
     is refused `liquidity_measure_unknown` (fail closed), one above the cap is reduced
     `reduced:liquidity_cap`. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B4).**
  5. *§7.6 window:* trigger (a) needs a known settlement (a new listing without one is not in the
     window; the universe rule excludes it anyway) and uses the interval the data declares for the last
     settlement (the observed-capped one when the data declares none); the window is evaluated at
     every close of the set from the warm-up on; a held position's close is asked again at each close
     while it stays open with nothing queued (a zero-volume fill bar rejects a fill); the window exits
     when all three triggers clear. The forced close of §9.3 stays the rule at the last traded bar. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B5).**
  6. *Step sizes* are **opt-in** (`--exchange-step-sizes`), not the default: the universe file gives
     `LOT_SIZE.stepSize` 1 for 132 of the 237 union symbols, so rounding changes nearly every fill
     quantity, and the reference runs could not otherwise reproduce E-47's final equity to the digit.
     **Decided at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` B6): decision-window H3 runs pass the
     flag.** §8.1 `h3.execution_flags.exchange_step_sizes: true` records it and the campaign runner reads it from
     there (`cts/research/campaign_h3.py::exchange_step_sizes_default`: on for a validation-reading campaign, off on
     the burn-in; `run_h3_campaign.py --exchange-step-sizes / --no-exchange-step-sizes` overrides and is recorded);
     the burn-in references of §12 stay as run (flag off), as §12 says.
* **E-46 — done (2026-10-26).** The analytics of `docs/HYPOTHESIS_H3.md` §8 as computed outputs
  (`cts/analytics/decomposition.py`, `regimes.py`, `h3.py`, `cts/validation/bootstrap.py::max_drawdown_readings`),
  the E-12b BTC regime classifier (`cts/features/regime.py`, §6 above), the H3 gate inputs and restatements
  (`cts/validation/gate.py`; `scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H3.md --hypothesis-id H3`),
  the H3 kills (`cts/research/experiments.py`) and the symbol-set campaign runner in §9's order
  (`cts/research/campaign_h3.py`; `scripts/experiments/run_h3_campaign.py`, `--dry-run`), the rename history of
  the registry. Evidence on the regenerated calibration runs: `docs/HYPOTHESIS_H3_calibration/outputs_e46.txt`
  (0 mismatches against E-47's `outputs.txt`), `registry_rows_e46.json`, `campaign_e46.txt`. The interpretations
  E-46 fixed where §8 and §4 left room, for the freeze (E-48) to confirm or amend — none bends a value:
  1. *T9's series:* the bootstrap resamples the outcomes **between consecutive closes of the window**
     (`np.diff(equity)`, `np.diff(equity) / equity[:-1]`: 4,415 observations on the burn-in), as the calibration
     reference did when §8's burn-in values were made; the outcome from the initial equity to the first close is
     identically zero for an H3 run and the stationary bootstrap's draws depend on the series length, so the
     document's 3.78 % / 3.43 % reproduce only on that series. The Sharpe ratios and their intervals (T1, T2,
     T6) keep the protocol's series with `E_0` = the initial equity (§6); the two Sharpes differ in the third
     decimal (4.821 vs 4.820 on the burn-in). **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` A3 / C1).** The T9 paragraph of §8
     states both series.
  2. *Full-book decision days (§1.5, T4):* "their full size" is the **designed** leg size `k = ⌊q × N⌉` of the
     pre-registered universe (6 at `N = 30`, `q = 0.20`), not each day's own `⌊q × ranked⌉`: this is how the
     reference counted the burn-in's 156 / 179 (a day with a universe thinner than `N` has no full book); the
     count under each day's own `k` is reported alongside (184 / 184 on the burn-in). The decision window never
     starts thin (§1.1), so the two readings agree there; a baseline without ranked legs has no full book.
     **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C2).**
  3. *The funding regime's window (§4.2):* implemented as the interval the document writes, `(d − 365, d − 1]`,
     which holds the 364 calendar days `d − 364 … d − 1`; the phrase "the trailing 365 calendar days" differs by
     one day. On the burn-in (2,400-bar warm-up) the regime is `UNKNOWN` throughout: 223 observations exist at
     the last decision, below the 250 of §4.2 — reported, not interpreted; with the decision window's 8,760-bar
     warm-up the first in-window day is labelled as §4.2 expects. **Decided at the freeze (2026-10-28,
     `docs/decisions/h3_freeze.md` C3): the interval `(d − 365, d − 1]` stays as implemented and §4.2's phrase now
     reads "the 364 calendar days d − 364 … d − 1"; the code is unchanged.**
  4. *The leg of a bar that starts and ends flat with fills inside it* (impossible for H3a / H3b, which close and
     open a side at different decisions) is counted long, as the reference reconstruction did. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C4).**
  5. *Closed symbol-trades:* one trade reconstruction per symbol (§1.5); a position below half the fills' quantity
     resolution (`QUANTITY_EPSILON` 5e-9) is flat, so float residues of 8-decimal quantities open no phantom trade
     (the pooled count equals the book's 477 / 344; a fixed unit never showed this). **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C5).**
  6. *E9 without a forced close:* a run without one has contribution 0 and fires nothing; `net − contribution ≤ 0`
     is evaluated only when a forced close exists. *E8* is evaluated only when net > 0, as §8 states.
     **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C6).**
  7. *E0 (b):* the campaign checks `payment = position × mark × rate` at every settlement of the decision runs and
     names the three symbols of §8 with their settlement counts; the recomputation of two settlements per symbol
     from the raw funding file stays the operator's step. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C7).**
  8. *E5 with an unlabelled family* (every bar `UNKNOWN`, or fewer than two funding labels): the rule is
     `not_evaluable`, which blocks a PASS through the gate's kill rows; a fired rule kills whatever the other
     families say. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C8).**
  9. *Rule R2 on the burn-in:* no validation-reading trial spans H3's decision window, so T2's variance falls back
     to the registered Sharpes (37 with a Sharpe among the 38 rows then registered) and the gate marks T2 as never
     a PASS (`variance_scope`), as §8 pre-registers. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C9).** At the freeze rule R1's
     count is 39 (`probe-h1-val`, D1); the fallback's 37 Sharpes are unchanged (the probe records none).
  10. *Renames (§7.6):* `config/symbol_registry.csv` carries `EOSUSDT → AUSDT` (effective at `AUSDT`'s
      `onboardDate`), `MATICUSDT → POLUSDT` and `FRONTUSDT → (none)` (effective at its last traded bar) with the
      windows exactly as `cts/data/universe_registry.py` derives them, so no set run reads other data and the old
      name is still force-closed from the data (`data_ends`); the old names' last traded bars were read from the
      silver klines' timestamps and volumes outside any trial (2025-05-21, 2024-09-04, 2024-08-23) and the new
      names (outside the 237-symbol union) from the committed universe file. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C10).**
      The read of validation-period kline files is also disclosed in `docs/HYPOTHESIS_H3_ERRATA.md` (sheet item D2).
  11. *The inverted-signal run (T10) of a portfolio strategy:* `params.invert_direction` flips every weight of
      the decision (long the top quantile, short the bottom), strategy id `+inverted`. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C11).**
  12. *The committed registry's audit snapshot:* an H1 rerun's `audit.jsonl` policy snapshot now lists five
      registry names instead of two; no registered artifact or hash changes. **Confirmed at the freeze (2026-10-28, `docs/decisions/h3_freeze.md` C12).**
  Also decided at the freeze (`docs/decisions/h3_freeze.md`): **C13** — §12 of the document states that the
  calibration runs' window 2020-08-01 → 2021-01-31 (2,400-bar warm-up) lies inside the §8.1 `burn_in_window`, whose
  key stays (`run_h3_campaign.py --window burn_in` takes the §8.1 window, `--start/--end` the §12 one); **C14** —
  the E6 burn-in grid (36 train-only trials) is not spent before the freeze, as §9 says.
* **E-47** — done as a draft (10.6, `docs/HYPOTHESIS_H3.md`).
* **E-48 — done (2026-10-28).** The freeze: the user's written decisions (`docs/decisions/h3_freeze.md`, every item
  executed), the last edit of sections 1–12, `registered_utc` set, `config/preregistration_h3.json` (the SHA-256 of
  the committed document and its commit) imported by the registry at bootstrap, `docs/HYPOTHESIS_H3_ERRATA.md` with
  the three disclosures of the sheet (D2, D5, D6), the two bootstrap files of §5 (rule R1's count 39), the
  `TRADIFI_PERPETUAL` exclusion in the universe loader (D5), the step-size default of the campaign runner (B6); the
  tag `h3-frozen` is made on the record's commit after the merge. Only then the first decision-window run.
* **First decision-window campaign — attempted 2026-10-30, stopped.** From a clean checkout of the tag `h3-frozen`
  against the program registry (`--dry-run` first, then the real run), the first trial `h3-h3a-1x` reached 36.6 % of
  the window and stalled at a 14.2 GB footprint on the 8 GB machine; the orchestrator paused it and, on the user's
  decision, killed it and closed the row as `failed`. It counts under rule R1 (`N` = 40; the row is restored at
  bootstrap from `config/registered_trials_h3_decision_2026-10-30.json`) and produced no reading
  (`docs/HYPOTHESIS_H3_ERRATA.md` E4). The harness's memory model is task **E-49**; the campaign is re-run after it,
  from a clean checkout of the fix commit, under a new trial prefix, on the user's word.
* **E-52a — done (2026-11-04; family H4, train-only).** `docs/HYPOTHESIS_H4.md` as a DRAFT skeleton (H3's headings
  with one-line placeholders; a complete §8.1 block: H3's windows, thresholds, regimes, costs and envelope, T6 against
  `market_ew` and `naive_momentum`, E3 under H1's reading, the grid `lookback {7, 14, 28} × top_n {20, 30, 40} ×
  quantile {20 %, 30 %}`, the budget from `N` = 87 with the ceiling 60; `registered_utc` unset, no record file); the
  family-aware campaign runner (§7); `full_book_decision_days` reads a buffered book from the strategy class (E-51's
  item 3). The burn-in record under `docs/HYPOTHESIS_H4_calibration/`: eleven calibration runs on 2020-08-01 →
  2021-01-31 under `config/risk/h3.yaml` (`run_calibration.sh`, `summary_table.py` → `outputs_e52.txt`,
  `registry_rows_e52.json`) and the §8.1 burn-in campaign (`run_h3_campaign.py --window burn_in --hypothesis-id H4-dev
  --spend-after-early-kill --grid always --inverted always` → `campaign_e52.txt`, `registry_rows_e52_campaign.json`,
  `gate_report_e52_burnin.json`), every row `H4-dev`, `reads_validation = 0`, window end ≤ 2021-01-31T23:59:59.999Z;
  **no number there is evidence of anything** (six months to a year of train data). Facts for the freeze sheet are in
  the E-52a hand-over and in `docs/HYPOTHESIS_H4.md` §12's placeholders: at H3's σ_target of 5 % the unit-gross
  momentum basket (σ̂ ≈ 0.43) runs at a scale factor near 0.125, and about a third of the attempted orders are dust
  below the exchange minimum; the §7.4 correlated-exposure factor acted on the burn-in (6 scale-downs for H4a, the
  BTC-equivalent exposure reaching 11.3 % against the 10 % cap); `market_ew` under the complete `h3.yaml` is halted,
  resumed and permanently stopped on the six months. The §8.1 burn-in window (2020-02-01 →) differs from the §12
  calibration window (2020-08-01 →) exactly as for H3 (`--window burn_in` vs `--start/--end`, `docs/decisions/h3_freeze.md` C13).
* **The funding regime of an H4 run — done (2026-11-04; branch `claude/t8-funding-regime`, code commit `c37f303`).**
  `docs/HYPOTHESIS_H3.md` §4.2, which family H4 keeps for T8's second family of slices and for E5, labels a decision day
  from the universe median `m_d` of the per-day funding signal in the decision record (`signal_per_day`;
  `cts/analytics/regimes.py::funding_regime`). A momentum run records `trailing_return` and no funding signal, so on
  E-52a's burn-in campaign every H4 decision was `UNKNOWN` whatever the window, E5 `not_evaluable` ("funding regimes:
  0 labelled regime(s)") and the gate's T8 `not_evaluated`, which blocks a PASS mechanically. The regime's quantity is
  the universe's, not the signal's: `rank_momentum`, `rank_momentum_buffered` and `naive_momentum`
  (`cts/strategies/momentum.py`) now record at every decision, under `funding_per_day` (name → `str(Decimal)`, name
  order), the realised funding rate per day of §1.2 (`cts/strategies/carry.py::funding_rate_per_day` over
  `view.funding`, causal by construction) for every name of the day's universe with a settlement in the **fixed 3-day
  window of §4.2** (`FUNDING_REGIME_LOOKBACK_DAYS`: not a parameter of H4, read from no YAML; it enters no weight);
  `funding_regime` reads `signal_per_day` where a record has it (H3, unchanged) and `funding_per_day` otherwise
  (`MEDIAN_KEYS`), and its output says so on that path only (`median_key: funding_per_day`; an H3 run's
  `funding_regime` dict keeps E-46's five keys). `cts/strategies/carry.py`'s records are untouched. The alternative —
  recomputing `m_d` in the analytics from the data store's funding files — was rejected: it would put the data directory
  inside the analysis and need a second causal implementation of the same quantity. Tests
  (`tests/test_funding_regime_h4.py`, `tests/test_campaign_h4.py`): a momentum run and a carry run on the same fixture
  carry the same Decimal strings over the same names and label every decision alike; a settlement changed eight hours
  after a decision close leaves every record through that decision identical and moves the next day's value; a 272-day
  fixture is `UNKNOWN` exactly while fewer than 250 observations exist, carries both labels under the document's rule,
  and E5's funding rule and T8's second family evaluate on it; on the 110-day campaign fixture both families stay
  unlabelled for the 250-observation minimum alone. **H3 byte identity holds** (the E-50 method,
  `docs/HYPOTHESIS_H4_calibration/byte_identity_t8.txt`): the §12 six-month campaign from a clean checkout of main
  `13d2041` and of `c37f303` against the same scratch registry and data — all 28 campaign output files and all 13 run
  directories identical. One train-only `rank_momentum` run on the §12 calibration window from the clean checkout
  (`H4-dev`, `purpose integration`, window end 2021-01-31T23:59:59.999Z; `funding_regime_t8.txt`): 284 decisions, 224
  with an observation (the first 60 warm-up days have an empty universe), `funding_per_day` for every universe name on
  every decision, **no label for the count alone** (223 trailing observations at the last decision < 250; bars in force
  `UNKNOWN` 4,416 of 4,416) — and the reference `rank_carry` run of the same window carries the same value sets, `m_d`
  series and labels on all 284 decisions. Mechanics only, evidence of nothing. Facts for the freeze sheet: the §12
  calibration window cannot label a funding regime for either family; the first in-window label needs 250 universe days
  of warm-up behind it (H3 §4.2's "68 % of the year"); the lookback of the regime is §1.2's 3 days, fixed, whatever
  `signal.lookback_days` of the H4 document says. The H4 document's §4.2 text (E-52b) states how an H4 run's `m_d` is
  obtained, the fixed lookback and the causality argument; the sentences are in the session's hand-over note.
* **E-53 — done (2026-11-04; the H4 freeze, nothing read).** The user's decisions of `docs/decisions/h4_freeze.md` copied
  into `docs/HYPOTHESIS_H4.md`; the interpretations **B1–B10 and C1–C14 confirmed at the freeze** as the sheet words them
  (B5 accepted: the wordings "27-point grid" and "vs donchian" stay in the machine output, as for H3's gate; B6: §8.1 names
  the statistic `universe_median_funding_rate_per_day_3d`; B9: the three YAML headers reworded, their `config_hash`
  unchanged); the plan of §7 at 27 trials; the transparent `.gz` reads of §8 (D5); the 83 train-only rows of §5 (D1, D2);
  `config/preregistration_h4.json`. The H3 campaign stays byte-identical (`byte_identity_e53.txt`, the method of §11.7). The
  tag `h4-frozen` and the campaign (`--dry-run` first, `dry_run_e53.txt` on a copy of the program registry) follow the merge.

### 10.8 Measured (2026-10-23, this Mac, Python 3.13, real train data; `purpose = integration`, `hypothesis_id = H3-dev`)

Five set runs over the **237-symbol union** (`--symbols-file config/universe_screen.json`) on the
burn-in window 2020-08-01 → 2021-01-31 (train only, `reads_validation = false`), warm-up 2,400 bars
(100 days: 60 for the universe history, then 30 daily basket returns for `σ̂`, warm on 2020-07-22),
execution `config/execution/h3_research.yaml` (10,000 USD), risk `config/risk/h3_dev.yaml` except
the last row. Data: 82 symbols have bars in the span (349,017 bars with the warm-up, 43,627
settlements, 528 placeholder bars cut from `LENDUSDT`, whose data ends in 2020-10 — the LEND → AAVE
migration — and which was closed by the venue while it sat in a leg in two of the runs); all 82 were
on the 8 h schedule in this period, so the 4 h / 8 h comparability of the signal is exercised by
the fixtures, not by these runs. Universe: 25 names on 2020-08-01 (25 candidates), 30 once the
candidates exceed 30 (75 on 2021-01-31); 184 decision days. Registry: 42 rows (37 H1 validation
trials, unchanged; 5 H3-dev, train-only). Set hash `ed341e95…`, git `0e1da323`.

| run (trial id `e44-integration-<strategy>-burnin-2020H2`) | wall / max RSS | names long / short (mean) | factor `f` (mean) · `σ̂` (mean, annual) | fills (reduce-only intents / opens) | skipped < min notional · rejected | traded / day · turnover / day · gross exposure mean / max | funding paid / received · fees |
|---|---|---|---|---|---|---|---|
| `rank_carry` | 150 s / 974 MB | 5.85 / 5.85 | 0.187 · 0.299 | 1,738 (934 / 1,039) | 656 · 235 (172 < 10 USD, 39 flagged bar, 24 abnormal volatility) | 987 USD · 0.099 · 0.183 / 0.400 | 77.49 / 442.70 · 72.65 |
| `rank_carry_buffered` | 130 s / 937 MB | 7.63 / 8.40 | 0.215 · 0.257 | 2,202 incl. 1 forced (1,215 / 1,254) | 824 · 268 (210 / 36 / 22) | 728 USD · 0.073 · 0.212 / 0.463 | 102.28 / 452.35 · 53.60 |
| `market_ew` | 120 s / 936 MB | 29.46 / 0 | 1.0 · (0.897, not applied) | 1,159 (190 / 5,005) | 226 · 4,451 (4,380 `halted`, 47 < 10 USD, 10 flagged, 9 abnormal volatility, 4 funding too high for a long, 1 reduced by the leverage limit) | 1,730 USD · 0.173 · 0.149 / 1.002 | 497.10 / 25.67 · 127.35 |
| `naive_carry` | 104 s / 977 MB | 2.97 / 26.14 | 0.075 · 0.749 | 1,283 incl. 1 forced (739 / 861) | 4,224 · 318 (293 / 20 / 5) | 164 USD · 0.016 · 0.075 / 0.162 | 8.47 / 157.54 · 12.08 |
| `rank_carry` under `phase1.yaml` (`…-phase1limits`) | 117 s / 883 MB | 5.85 / 5.85 | 0.187 · 0.299 | 1,317 (815 / 1,318) | 496 · 816 (750 < 100 USD, 42 flagged, 24 abnormal volatility) | 921 USD · 0.092 · 0.174 / 0.375 | 74.29 / 421.86 · 67.75 |

What the mechanics show, and only that: the volatility target holds the gross of the carry books
at 11–39 % of equity (`σ̂` 0.13–0.47 against a 5 % target), which is why the per-name legs are
~150 USD and why every day leaves dust deltas below the 5 USDT exchange minimum (skipped and
recorded) and between 5 and 10 USD (refused by `h3_dev`); the buffer (`exit_quantile` 0.4) holds
7–8 names per leg instead of 6 and cuts the traded notional per day by a quarter; `naive_carry` is
net short 26 of 29 names in a period of positive funding, so its basket volatility is the
market's and its gross 7.5 %; `market_ew` at full gross hit the Phase-1 15 % drawdown halt
(permanent without a cooldown) in the September 2020 alt drawdown and spent the rest of the window
refused (`halted`); the participation cap bound on thin names (31 / 19 / 87 / 0 / 29 excess
rejections); the forced-close rule of §9.3 closed a leg member whose data ended. The whole CLI run
of 237 symbols over 4,416 closes costs about two minutes and under 1 GB, i.e. ≈ 0.35 ms per
symbol-bar plus the daily decisions — the 237-symbol decision window of 2021-02 → 2025-05 is on the
order of an hour, as §9.6 projected. **The equity curves of these runs (+15.8 %, +13.6 %, +0.8 %,
−3.3 %, +15.2 %) are not evidence of anything**: a six-month burn-in window with placeholder
parameters, development risk limits and no pre-registration; they are recorded because the trial
registry records every run.

## 11. Memory of a set run (task E-49)

### 11.1 The failure and its cause

The first decision-window campaign (2026-10-30, `run_h3_campaign.py --window decision --hypothesis-id H3`
from a clean checkout of `h3-frozen`: 237 symbols, 2021-02-01 → 2025-05-31, warm-up 8,760 bars, about
6.2 million symbol-bars with as many mark bars) was stopped when its first run, `h3-h3a-1x`, reached a
physical footprint of 14.2 GB after 36 % of the window in 58 minutes (17 of them the data load), with
swap full (9.4 of 10 GB) on this 8 GB machine. The six-month burn-in runs of E-46 (82 symbols with bars,
350,000 symbol-bars) had fit in under 1 GB (§10.8). The cause was the harness's memory model, not the
strategy: `load_market_data_set` held every bar of every symbol for the whole window as a
:class:`~cts.core.types.Bar` (a 120-byte object with six 120-byte `Decimal` fields, two timestamps and two
strings), the mark bars once more, plus a `{open_time: Bar}` dictionary and a derived `{close_time: Bar}`
dictionary and tuple of close times per symbol — **1,852 bytes per symbol-bar measured** (data load of 16
symbols over 2020-02 → 2024-01: 181,736 bars, +337 MB) — and the loop appended a `PerBarRow` (three more
Decimals) per symbol-bar to `result.per_bar`, consumed only at the end by the metrics and the
`per_bar.csv` writer. 6.2 million symbol-bars × (1,852 + ~450) bytes is about 14 GB before the structure
series' tuples of close times.

### 11.2 What changed (commit named in `docs/HYPOTHESIS_H3_calibration/e49_memory.txt`)

* **Columnar market data** (`cts/backtest/columns.py`). `BarColumns` holds one symbol's bars as arrays:
  `int64` coefficients with one exponent per Decimal column — the Parquet column's own physical integers
  and its scale (`Series.to_physical()`; the silver layer stores `Decimal(precision, scale=8)`) — `int64`
  open times, the close time as a constant offset (an array only where a row deviates), `int32` trade
  counts and one byte per quality flag: **61 bytes per bar**. A `Bar` is built when the loop reaches it
  (`Decimal(coefficient).scaleb(exponent)`: the same number with the same exponent, so `format(value, "f")`
  and the exponent of every product are unchanged) and never retained. The whole frame is validated once at
  load exactly as the `Bar` constructor validates each row (`is_sane` on the coefficients, the flag literal,
  the time order), raising the constructor's own error for the first offending row. A stream built from
  existing `Bar` objects — the in-memory fixtures of the tests — keeps those objects behind the same
  interface, identity included. `MarkBars` replaces the two mark dictionaries with a `searchsorted` view
  over the mark columns. Nine union symbols' kline volume coefficients exceed `int64` at scale 8
  (`1000PEPEUSDT`, `1000SATSUSDT`, `1MBABYDOGEUSDT`, `BOMEUSDT`, `DENTUSDT`, `DOGSUSDT`, `LEVERUSDT`,
  `NEIROUSDT`, `SPELLUSDT`; up to 2.5 × 10¹² units an hour): that one column keeps the Polars Decimals.
  `MarketData` holds the columns (`columns`, `marks`), `mark_for` / `mark_known_at` search the arrays, the
  settlement times are cached once; the set loader, the quality summary, the placeholder-tail clip and the
  union of closes read the arrays; `iter_closes` builds each bar once.
* **Streamed per-bar rows** (`cts/backtest/result.py`). `PerBarLog` writes each row to `per_bar.csv` as
  the loop produces it (the same `csv.writer` settings and `dec_text` cells as the end-of-run writer) and
  feeds `PerBarSummary`: rows, first and last close, long and short bars; per symbol the bar count, first
  and last close, long and short bars and the closed trades by the sign-change rule; the gross notional
  Σ |quantity × close| per close, added in row order from zero. `compute_metrics` and
  `compute_portfolio_metrics` read the summary (a result built by hand from rows is summarised from them);
  `result.per_bar` stays **empty unless `keep_per_bar=True`** (`Backtest`, `PortfolioBacktest`,
  `run_from_store`, `run_set_from_store`; the tests that read the rows pass it, the CLI and the campaign
  runner do not).
* The set harness builds the structure series and the daily-volume series of a symbol from one transient
  list of its bars, dropped before the next symbol; `StructureSeries.close_times` is an `array("q")`
  (8 bytes per bar) instead of a tuple of ints; the forced-close rule compares the bar's close time with
  the symbol's last close instead of object identity; the warm-up count reads the open-time array.
* Unchanged: the loop order over closes and symbols, every Decimal operation and its order, rounding and
  formatting, the simulator, the risk engine, the strategies and the allocator, the registry, the CLI and
  its arguments (`README.md`'s commands run as before).

### 11.3 Byte identity

`docs/HYPOTHESIS_H3_calibration/e49_compare.py` compares two runs file by file. The reference runs were
made from a clean detached checkout of `main` (5681810), the candidates from this branch, in the same
worktree against the same data store and registry (`e49_runs.sh`): the single-symbol harness
(`bos_choch/leg_following` on BTCUSDT, 2021-02-01 → 2021-04-01), the two primary burn-in configurations
(`rank_carry` and `rank_carry_buffered`, 1×, `config/risk/h3_dev.yaml`, 237 symbols, warm-up 2,400) and
the E-46 campaign runner on the burn-in (`--dry-run`, and the whole `--spend-after-early-kill` campaign).
`equity.csv`, `per_bar.csv`, `fills.jsonl`, `decisions.jsonl`, `structure_events.jsonl`, `funding.jsonl`,
`rejected_excess.jsonl`, `liquidations.jsonl`, `forced_closes.jsonl`, `allocations.jsonl`,
`delisting_windows.jsonl` and `metrics.json` are byte-identical; `config.json` and `data_quality.json` are
identical once the absolute path of the universe file inside the checkout that ran (`universe_source`) is
normalised; `audit.jsonl` is identical line by line beyond `session_id` (the trial id) and `git_sha`;
`trial.json` beyond the trial id, the paths, the registry sequence number, the stamps, the git SHA and the
platform strings. The twelve E-47 calibration runs regenerated with this code reproduce
`docs/HYPOTHESIS_H3_calibration/outputs.txt` through `compare_e46.py` (`e49_memory.txt` §3 has every
command and result).

### 11.4 Measured (this Mac, 8 GB, Python 3.13; `/usr/bin/time -l` maximum resident set of the whole CLI)

| run | before (main 5681810) | after (E-49) |
|---|---|---|
| `bos_choch/leg_following`, BTCUSDT, 2021-02-01 → 2021-04-01, warm-up 8,760 | 3.9 s · 218 MB | 2.6 s · 204 MB |
| burn-in `rank_carry` 1× (237 symbols, 349,776 symbol-bars, 4,416 closes) | 114 s · 964 MB | 75 s · 259 MB |
| burn-in `rank_carry_buffered` 1× | 121 s · 960 MB | 81 s · 253 MB |
| data load alone, 16 symbols, 2020-02-01 → 2024-01-31, warm-up 8,760 (181,736 symbol-bars) | 7.4 s · +337 MB (1,852 B per symbol-bar) | 1.8 s · +115 MB (the fixed overhead of Polars and NumPy dominates at this size) |
| data load alone, the 237-symbol set over the same window (189 with bars, 3,786,636 kline + 3,806,911 mark bars, 483,437 settlements) | not run: projected 7.2 GB | 129 s · 298 MB max RSS (936 MB peak footprint: Polars' transient decode buffers, see below); the 7.6 million bars' arrays are 463 MB, the funding tuples ~100 MB |

| the largest train-only set run the splits allow: `rank_carry` 1×, 237 symbols (189 with bars), 2020-02-01 → 2024-01-31T23:59:59.999Z, warm-up 8,760, `config/risk/h3.yaml`, `--exchange-step-sizes` (3,781,255 symbol-bars in the window, 35,064 closes, 13,349 fills) | not run: projected 9–10 GB (data 7.2 GB + rows) | **2,098 s (35 min) · 552 MB max RSS · 1,214 MB peak footprint**, run alone; a first run of the same configuration under heavy contention took 8,158 s wall (2,531 s user) at 542 MB · 1,180 MB and produced byte-identical files |

The arrays themselves cost 61 bytes per kline bar and 61 per mark bar (`BarColumns.nbytes`), the
funding about 200 bytes per settlement as tuples of `(int, Decimal)` shared with the strategies'
`FundingHistory`; the structure series 8 bytes per bar plus its sparse signals. The "peak memory
footprint" of a load is higher than its resident set because Polars decodes each symbol's month files in
parallel and frees the buffers; the resident set is what stays. **Projection to the decision window**
(6,211,091 kline bars, 6,221,728 mark bars, 867,404 settlements): the data-dependent part of the
footprint scales with the bars, 1.64× the longest train-only window — about 760 MB of arrays, 170 MB of
funding tuples, 50 MB of structure close times — on top of the ~250 MB a 237-symbol process costs before any
data (the burn-in run's footprint), so **about 1.0 GB resident and 1.8–2.0 GB peak footprint**, a third of
the 8 GB and no swap of the harness's own making, against 14.2 GB plus swap before. `per_bar.csv` and
`audit.jsonl` grow to about 600 MB each on disk and are never held in memory. The wall time scales the same
way: about 1 hour for one decision-window trial at the 0.55 ms per symbol-bar of the longest run (the
burn-in runs cost 0.21 ms per symbol-bar; the difference is the daily decisions of a fuller book and the
machine's other tenants, which held 5–7 GB of swap during every measurement here).

### 11.5 How to read a result that was produced this way

Nothing in the artifacts says whether the run streamed its rows: the files are the same bytes. In code,
`result.per_bar_summary` carries what the metrics were computed from, and `result.per_bar` is the row list
only when the caller asked for it. The analytics (`cts/analytics`) read `per_bar.csv` from disk and are
unaffected.

### 11.6 Not fixed by E-49: what the campaign runner keeps in memory

The campaign runner (`cts/research/campaign_h3.py`) loads every finished trial's artifacts
(`RunArtifacts.load`: `per_bar.csv` as a list of `PerBarRecord` objects, the fills, the funding events)
and keeps them for the whole campaign in `self.runs` and, through `RunAnalysis.run`, in `self.analyses`.
Measured on the E-49 burn-in campaign (§8.1 window, 13 trials, 393,014 per-bar rows for `h3a-1x`): loading
one run's artifacts costs about 1 KB per per-bar row at its peak and keeps about 400 bytes per row (a
96-byte record, three floats, four strings), so the campaign process ends at **1.85 GB resident / 3.2 GB
peak footprint** although each harness run needs 260 MB. A decision-window trial writes about 4.7 million
in-window rows: ~2 GB kept per trial, the 28 base trials of the §9 decision plan ≈ 55 GB — the decision
campaign would exhaust this machine at its third or fourth trial even with the harness fixed. Remedy (a separate task; it changes no
result file): keep the run directories, load `RunArtifacts` on demand in `analyze` / the E0 hand check and
release them after use, or make the analytics' per-bar table columnar as the harness now is. Until then,
run the decision window one trial at a time (`python -m cts.backtest`, which fits) and adopt the finished
trials into the campaign (`--adopt LABEL=TRIAL_ID`, which still loads every adopted run). **Fixed by E-50, §11.7.**

### 11.7 Fixed by E-50: the campaign runner reads a trial's artifacts on demand and releases them

Two changes in `cts/analytics/artifacts.py` and one in `cts/research/campaign_h3.py`; no value, file, metric,
p-value, kill decision, registry field or gate changes (evidence in
`docs/HYPOTHESIS_H3_calibration/e50_runner_memory.txt`, the commits named there).

* **The per-bar table as columns.** `PerBarTable` holds `per_bar.csv` as arrays — `int64` close times, `float64`
  quantities, equities and closes, and one `int32` code per row for each of the four text columns (symbol,
  strategy, regime, target direction) with the distinct strings kept once — **48 bytes per row** against about 410
  kept and about 1 KB while parsing as a list of `PerBarRecord` objects — and builds the `PerBarRecord` when a
  consumer reaches it, never retaining it. Every cell is parsed exactly as the list reader parsed it (`int(text)`,
  `float(text)`, a missing or empty `close_usd` is `nan`), so the record a consumer sees is field for field the one
  the list held; the table is a `Sequence` of records (`len`, indexing, slicing, iteration, equality with any
  sequence of records) and `by_symbol()` yields one view per symbol **in the order the symbols first appear, each
  in file order** — what `per_bar_by_symbol()` returned as lists, in the same order, so that every sequential sum
  of the decomposition (`leg_fees`, the daily leg price) adds the same terms in the same order. The analytics
  (`decompose`, `market_beta`, the regimes, `exposure`, `stratify`) are unchanged: they iterate, index and group as
  before.
* **Runs read on demand and released.** `RunArtifacts.load(path)` reads the whole directory as it always did;
  `RunArtifacts.load(path, lazy=True)` reads `metrics.json`, `config.json`, `trial.json` and `equity.csv` and parses
  the per-bar table, the fills, the funding events, the decision records (`allocations.jsonl`), the forced closes
  and the delisting windows on first access (the `per_bar.csv` / `equity.csv` consistency checks run then, with the
  same errors). `release()` drops those collections from a run read from a directory — a later access re-reads the
  files — and leaves a run built from records in memory alone; `loaded` says whether any of them is in memory;
  `replace()` copies a run with attributes changed (what `dataclasses.replace` did while it was a dataclass).
* **The campaign runner** loads every run lazily (`adopt`, the reuse of a completed trial, the run it just made),
  computes each `H3RunAnalysis` from the fully loaded run exactly as before and releases the run right after
  (`analyze`); what E0's funding identity and E1's fill count re-read is released again after the early kills, the E0
  hand check on `btc_buy_hold` releases its run, and `execute()` releases every run at both of its exits. What stays
  in `runs` and `analyses` for the whole campaign is the summary: the `H3RunAnalysis` (metrics, Sharpe interval,
  strata, the trades, the decomposition, concentration and delisting records, the regimes, T9, the beta, the
  envelope), the equity arrays, `metrics.json`, `config.json` and `trial.json`. `--dry-run` and `plan()` no longer
  parse any completed trial's per-bar table.

**Byte identity.** `e49_compare.py campaign` on the §8.1 burn-in campaign and on the §12 six-month campaign, each run twice in this
session against the same registry and data store — once from a clean detached checkout of `main` (ba1bfdf), once from this
branch — reports every one of the 28 output files identical (`E0.json` … `E9.json`, both `gate_inputs_*.json`, the 13
`h3_analysis_<label>.json`, `runs.json`, `summary.md`, and `registry_export.json`'s campaign rows beyond the stamps, paths,
sequence and git SHA), with the trial prefix and the artifacts root normalised; `e49_compare.py run` reports all 26 run
directories identical to the reference's and to E-49's. Against E-49's own campaign directories (made in a registry that
counted 39 validation-reading trials; this one counts 40 since the E4 errata's trial is imported at bootstrap) 24 of the 28
files are identical and `E7.json`, the two `gate_inputs_*.json` and `summary.md` differ only in N = 39 → 40 and what follows
from it (the T2 p-values, `expected_max_sharpe`, `min_backtest_length_hours`, `trial_count`, `count_all`) — the `main`
reference shows exactly the same four differences, so they are the registry's, not the code's. The `--dry-run` output is
identical to E-49's once the prefix and `count_all` are normalised. `summary.md` of the §12 campaign carries the numbers of
`campaign_e46.txt` (Sharpe 4.820 / 4.215, the kills at E1 and E8, the baselines). Evidence:
`docs/HYPOTHESIS_H3_calibration/e50_runner_memory.txt` §5.

**Measured** (this Mac, 8 GB, Python 3.13; `/usr/bin/time -l` of the whole CLI; "before" = a clean detached checkout
of `main` at ba1bfdf, the merge of E-49, run in this session against the same registry and data store):

| campaign | before (main ba1bfdf) | after (E-50) |
|---|---|---|
| §8.1 burn-in window, `--window burn_in` (2020-02-01 → 2021-01-31, warm-up 2,400, `h3_dev.yaml`, `--no-baseline-cost-reruns --spend-after-early-kill`, 13 trials, 393,014 per-bar rows for `h3a-1x`) | 1,279 s · **1,839 MB max RSS · 3,159 MB peak footprint** (E-49 measured the same code at 1,268 s · 1,849 MB · 3,193 MB) | 1,098 s · **406 MB max RSS · 509 MB peak footprint** — one harness run of this window costs 253–259 MB alone (§11.4) |
| §12 six-month window (`e49_runs.sh campaign12`: 2020-08-01 → 2021-01-31T23:59:59.999Z, warm-up 2,400, the same flags, 13 trials, 283,224 per-bar rows for `h3a-1x`) | 750 s · **1,889 MB max RSS · 2,413 MB peak footprint** (E-49: 941 s · 1,503 MB · 2,428 MB) | 747 s · **375 MB max RSS · 484 MB peak footprint** |

One run's artifacts (`docs/HYPOTHESIS_H3_calibration/e50_measure_load.py` on E-49's reference runs; `tracemalloc` for
what Python keeps, `/usr/bin/time -l` for the process):

| run | the per-bar table as columns (E-50) | the record list (before) | one lazy load → H3 analysis (2,000 replications) → release |
|---|---|---|---|
| burn-in `h3a-1x`, 393,014 rows | 0.7 s · 18.9 MB of arrays (48 B per row); a full iteration 0.3 s | 1.3 s · 161 MB kept (410 B per row) · +343 MB at the parse's peak; the process 605 MB max RSS | 6.4 s; +83 MB traced at the analysis's peak, **+3 MB kept** after the release; the process 358 MB max RSS / 300 MB peak footprint |
| the longest train-only set run (§11.4), 3,781,255 rows | 6.2 s · 181.5 MB of arrays; a full iteration 2.7 s; the process 408 MB max RSS | not run (projected ~1.5 GB kept, ~3.3 GB at the peak) | 47 s; +740 MB traced at the analysis's peak (the decomposition's per-row PnL lists and `market_beta`'s close dictionary, freed when it returns), **+7 MB kept**; the process 853 MB max RSS / 1,157 MB peak footprint |

**Projection to the decision window** (about 4.7 million in-window per-bar rows per trial, 1.25× the longest
train-only run): the table of one trial about 225 MB, the analysis's transient about 0.9–1.1 GB while it runs and
nothing but the summary afterwards, so a campaign's footprint is the harness's — about 1 GB resident, 1.8–2.0 GB
peak during the data load (§11.4) — plus one analysis's transient while it runs, **about 2–2.5 GB at the peak and
independent of the number of finished trials**, against ~2 GB more per finished trial before. The analysis of one
decision-window trial takes about a minute of the hour the trial itself takes.

**How to read a result that was produced this way.** Nothing in the artifacts or the campaign outputs says whether
the runner read a trial's files once or several times: the files are the same bytes, and every analysis is computed
from a fully loaded run. In code, `RunArtifacts.load` without `lazy` is the eager reader of E-46 to E-49;
`run.loaded` tells whether the collections are in memory; `run.per_bar` is a `PerBarTable` for a run read from a
directory and the list a hand-built run was given.

---

## 12. Post-freeze hardening (2026-11-06; branch `claude/tender-turing-yb1anr`, after the tag `h4-frozen`)

An audit of the code the H4 decision-window campaign will run found failure paths and missing guards that can spend or
corrupt validation-reading trials. The fixes below only refuse earlier on wrong input or record a failure where the code
recorded success; on every correctly configured path no run directory, campaign output, registry row, gate input or gate
report changes (each item has a test in the file named, which fails on `515bdb3` and passes here). **None of this code is
the tag's.** `docs/decisions/h4_freeze.md` D4 runs the campaign from a clean checkout of `h4-frozen`; using this code for
an H4 trial instead is the user's decision and needs, first, the §11.7 byte-identity check of the H3 campaign against
`h4-frozen` on the program's data store and a dated line in the freeze record.

| Item | Was | Now | Test |
|---|---|---|---|
| interrupted run (Ctrl-C, `SystemExit`) | the harness's `except Exception` missed it: the truncated run was written and its row marked `completed`, and the campaign runner would reuse it as a finished trial | `except BaseException`: the row is `failed` (`KeyboardInterrupt: `) and the retry gets `-r2` | `tests/test_harness_failure_paths.py` |
| artifact write fails (full disk) in the harness's `finally` | the row stayed `running` forever, the stores open | the trial fails (`artifact write failed: …`), the stores close, the row is completed, the loop's own exception is never replaced; the state dump is best effort | same |
| the test split's single-opening marker | written by the first passing unlock, before registration: a trial refused at registration (ceiling, duplicate id) consumed the program's one opening | every check still runs before registration; the marker is written once the trial is registered | same |
| a completed row under a planned id | reused by id alone; a completed row without artifacts under `--artifacts-dir` was silently re-spent as `-r2` | reused only if family, window, strategy, costs, configuration hash and warm-up match; a completed row without artifacts is refused | `tests/test_campaign_guards.py` |
| `--adopt` | strategy, costs, window, family | also warm-up, risk and execution configuration hashes and the symbol set (the twenty `h3r2-base-*` rows pass against H4's configuration) | same |
| validation-reading window | `--grid always`, `--inverted always` accepted; `--spend-after-early-kill` refused only after the decision run; `--reps/--seed` unchecked; a missing `--adopt` spent a validation-reading baseline trial | all refused before any trial (and in `--dry-run`), as is a label of §8.1 `baselines_adopted` (`new_reads: 0`) left unadopted | same |
| E0's funding identity on the decision run | a kill was recorded but stopped nothing | stops the campaign, as E0's hand check on the baseline does | same |
| the statistics written to registry rows | also to rows restored from `config/registered_trials_*.json`, after which every bootstrap of that registry refuses | not to restored rows, nor rewritten unchanged | same |
| paired bootstraps (T6, the diagnostic CI) | aligned by position after a length check | the two series must be on the same closes | same |
| `run_h3_campaign.py` | an `ArtifactsError` / `DecompositionError` ended in a traceback | `refused: …`, exit 2 | same |
| `acceptance_gate.py` | `--hypothesis` defaulted to H1's document whatever `--hypothesis-id`; `--experiments-dir` to H1's; any `gate_inputs_*.json` was evaluated; the shared default report was overwritten by any family | the document and directory follow the id's family; another family's document or inputs, or a variant the document does not name, are refused; the default report is not overwritten when it records another `hypothesis_id` | `tests/test_acceptance_gate_cli.py` |

**Running from the tag (D4) without these fixes.** The operator's mitigations for the same hazards: run under
`nohup`/`setsid` and never interrupt a run with Ctrl-C (if it happens, complete the row `failed` with
`TrialRegistry.complete` before resuming); keep the free-disk rule of `docs/decisions/gate_c_h3.md` §6 (a full disk in the
artifact write leaves the row `running`; close it the same way); pass all twenty `--adopt base-<b>-<m>x=h3r2-base-<b>-<m>x`
flags and compare the `--dry-run` listing with `docs/HYPOTHESIS_H4_calibration/dry_run_e53.txt` line by line before the
real run (a missing flag shows as `[baseline: new]`); pass none of `--grid always`, `--inverted always`,
`--spend-after-early-kill`, `--reps`, `--seed`; point `--artifacts-dir` at the directory that holds the adopted runs; and
run the gate with `--hypothesis docs/HYPOTHESIS_H4.md --hypothesis-id H4 --experiments-dir <artifacts>/experiments_h4
--report <artifacts>/gate_report_h4.json`.

**Found and not changed (changing them would change outputs, or they are frozen design; for the user's decision):**
`summary.md`'s "first kill" column orders by experiment id, not by
§9's order; E4's and E6's wording is H1's ("vs donchian", "27-point grid"; accepted at the freeze, sheet B5); the basket
volatility estimator of `cts/portfolio/weights.py` omits a name that left the basket and is not held; a universe name
whose funding is not yet known is ranked into a leg the engine then refuses to open; a reduce-only order ignores the
participation cap and is recorded as a partial fill; `OmsStore.orders()` scans every order at every close (an estimated 10–20
minutes per decision-window trial). Each is a proposal requiring the §11.7 check.

---

## 13. Defects fixed at E-71 (2026-11-12; branch `claude/e71-system-evaluation`)

E-71's defect hunt (`docs/e71/defects/README.md`) proved each item below with a test of the correct behaviour that
failed on the code of `c61f549`. A fix was made only where it cannot move a recorded number: every recorded
single-symbol row is BTCUSDT, whose klines have no gap and whose registry row is the committed file's; no recorded row
is `running`; no strategy or allocator emits a limit order. Before the change a logging probe over the whole suite
found no test outside `tests/test_e71_defects.py` that reaches a changed line with another outcome (24 tests reach the
single-symbol command path, 22 of them with the committed registry record and the other two the proofs themselves).
The 409 per-coin baselines of E-71 ran on the unfixed code; all of them go through the symbol-set path, where these
fixes change one thing only, the status of a run that fails while it is set up.

| Item | Was | Now | Test |
|---|---|---|---|
| a settlement inside a kline gap, single-symbol harness (S8) | never charged: the harness asked only for the settlements inside each bar it held | charged at the first bar after the gap, before its fills, on the position carried through the gap, as §9.2 does for a set | `tests/test_e71_defects.py` |
| an error while a run is set up, after its trial is registered, in both harnesses (S12) | the row stayed `running` | the row is completed `failed` with the error; the exception propagates as before | same |
| `python -m cts.backtest --symbol <coin>` for a coin outside `config/symbol_registry.csv` (S13) | the harness fell back to the committed registry: every order was rejected `unknown_symbol` and the run ended `completed` and flat | the harness gets the registry the command loaded (`--symbol-registry`, or the universe file's row), as on the symbol-set path | same |
| a single-symbol window outside the symbol's listing | `SymbolNotListedError` left the command as a traceback, exit 1 | one `error:` line, exit 2, nothing registered | same |
| an opening intent whose order type is not `market` (S18) | approved; the simulator filled it as a market order beyond its limit | refused by the risk engine, `order_type_not_executed` (`docs/RISK_POLICY.md` §5); a reduce-only intent is decided as before | same |

**Found and not changed at E-71 (each could move a recorded number or is a rule of the risk policy; for the user's
decision, each with its failing test in the same file):** the abnormal-volatility limit is not fed by warm-up bars and
cannot act in a run's first 744 in-window bars (S2); `max_leverage` does not count what was approved at the same close
(S3); a risk flatten whose order does not fill is not asked for again (S4); an exception inside `evaluate` also rejects
the exits of that close, where `docs/RISK_POLICY.md` §4 and §5 say different things (S14); and the reduce-only order
above the participation cap that §12 already lists (S1).

**S3 since 2026-11-16: an opt-in rule, by the user's decision ("رفع انتخابی", "the opt-in fix").** The default is as
the paragraph above says and stays so: (S3) is still open for every committed risk file, and its two proofs in
`tests/test_e71_defects.py` still fail as expected. A risk file may now set `leverage_counts_same_close_orders: true`
(`docs/RISK_POLICY.md` §2): `max_leverage` is then evaluated on the filled book plus the opening orders already
approved at that close, and the opening leg of a reversal is not charged for the position its own closing leg closes
in full. No committed risk file sets the key, so no hash, no `config.json`, no audit line and no recorded result
moved. That was checked twice: on built data by `tests/test_e71_same_close_leverage.py`, and on real bars by twelve
runs of the Phase-1 manifest made again from a checkout that holds the rule
(`docs/e71/run_manifest_s3_identity.json`, compared in `docs/e71/evidence/rerun/s3_identity.json`): the three
identity references of §9.3 of the E-71 protocol, two of which repeat a committed row, and `bos_choch/leg_following`
as the system stands on the nine voting coins, the runs in which the leverage limit reduced orders.

**The rule's effect, measured (`docs/e71/addendum_6_s3_effect.md`, on the user's word of the same day).** The paragraph
above was true when it was written. Since then one risk file sets the key: `config/risk/e71_signal_level_same_close.yaml`,
the measuring twin of `config/risk/e71_signal_level.yaml`, value for value the same file plus the key. No recorded run
reads either. The two `bos_choch` variants run on the nine voting coins under each, at 1,000 USD on 2,000 USD without a
halt (`docs/e71/run_manifest_s3_effect.json`, 36 runs on 2020-09-01 → 2023-01-31), and `cts/research/e71_s3_effect.py`
reads them beside the Phase-1 signal-level run of the same strategy and coin. Result
(`docs/e71/evidence/s3_effect/`; `docs/E71_REPORT.md` section 13): the control is identical with and without the key
on all nine coins; for `leg_following` the pooled Sharpe difference is +0.04 [−0.19, +0.30] and the per-coin effect
runs from −238 USD to +575 USD on the 1,000 USD unit; in four runs added after that reading (post hoc), BTCUSDT from
2020-02-01 ends at −158 USD without the key and +671 USD with it. The effect of (S3) depends on the path of the
account: it is not small in general and not one-sided.

**S4 since 2026-11-17: an opt-in rule, by the user's decision ("رفع انتخابی", "the opt-in fix").** The default is as
the "found and not changed" paragraph says and stays so: (S4) is still open for every risk file a recorded run reads,
and its proof in `tests/test_e71_defects.py` still fails as expected. A risk file may now set `flatten_until_flat: true`
(`docs/RISK_POLICY.md` §2): a flatten whose order did not fill is then asked for again at every later close at which
its breach still holds and a position is open with no order waiting. It only ever adds exits. No risk file sets the
key, so no hash, no `config.json`, no audit line and no recorded result moved; that was checked on built data by
`tests/test_e71_flatten_until_flat.py` and on real bars by the twelve runs of `docs/e71/run_manifest_s4_identity.json`
made from a checkout that holds the rule (`docs/e71/evidence/rerun/s4_identity.json`). The case itself did not occur
in a run of E-71: no flatten was left unfilled in the 192 per-coin runs that record one
(`docs/e71/evidence/phase2/baselines.json`) or in the 10 of 53 runs on the whole universe that record one
(`docs/e71/evidence/phase2/s4_books.json`, 6,994 flatten decisions). So the rule has no measured effect on these
runs; what it changes is shown on built bars only.

**S2 since 2026-11-17: an opt-in rule, by the user's decision ("رفع انتخابی", "the opt-in fix").** The default is as
the "found and not changed" paragraph says and stays so: (S2) is still open for every risk file a recorded run reads,
and its proof in `tests/test_e71_defects.py` still fails as expected. A risk file may now set
`volatility_state_from_warmup: true` (`docs/RISK_POLICY.md` §2): both harnesses then hand every warm-up close to the
engine's volatility state, and to nothing else of the engine, so the abnormal-volatility limit is warm at the first
in-window close when the warm-up is at least 744 bars long. That is what the module text of `cts/backtest/harness.py`
says the warm-up does. No risk file sets the key, so no hash, no `config.json`, no audit line and no
recorded result moved; that was checked on built data by `tests/test_e71_volatility_warmup.py` and on real bars by
the twelve runs of `docs/e71/run_manifest_s2_identity.json` made from a checkout that holds the rule
(`docs/e71/evidence/rerun/s2_identity.json`). A fix by default was not made because it would move real runs: the
probe of the defect register (`docs/e71/evidence/phase2/probe_s2.json`), which warmed the limit in the symbol-set
harness, changed 2 of 30 runs as the system stands and refused 48 more entries. No run was made with the key itself.

**S14 since 2026-11-18: an opt-in rule, by the user's decision ("رفع انتخابی", "the opt-in fix").** The default is as
the "found and not changed" paragraph says and stays so: (S14) is still open for every risk file a recorded run reads,
and its proof in `tests/test_e71_defects.py` still fails as expected. A risk file may now set
`exits_decided_after_exception: true` (`docs/RISK_POLICY.md` §2): a reduce-only intent that arrives after an exception
of its close is then decided by §4 of that document instead of being rejected with every other intent of the close,
and an intent that opens or increases exposure is rejected as before. It only ever adds exits. No risk file sets the
key, so no hash, no `config.json`, no audit line and no recorded result moved; that was checked on built data by
`tests/test_e71_exits_after_exception.py` and on real bars by the twelve runs of
`docs/e71/run_manifest_s14_identity.json` made from a checkout that holds the rule
(`docs/e71/evidence/rerun/s14_identity.json`). The case itself did not occur wherever it can be read
(`docs/e71/evidence/phase2/s14_exceptions.json`): none of the 1,672 runs of E-71 records an engine exception among
its 4,607,455 rejected decisions, and none of the 265 committed trial rows that carry their rejection counts does.
The other 10 of the 275 committed rows carry no such counts and say nothing either way. So the rule has no measured
effect; what it changes is shown on built bars only.

**S1 since 2026-11-18: kept as it is, by the user's decision ("نگه دار", "keep it").** (S1) stays open and its proof
in `tests/test_e71_defects.py` still fails as expected: a reduce-only exit above the participation cap fills in full
and is logged as cut. No code changed. The rule is now stated where the cap is described (§2), with the way to tell
the records apart. Why it is kept: no money is involved; the right split is already read from a run's own files
(`cts.analytics.evaluation.excess_breakdown`); and a fix by default would change the capacity counters of recorded
rows on a rerun. Of the 265 committed trial rows that carry the flag, 195 are `capacity_limited`, with 50,715 excess
records between them, 33 of them rows of validation-reading runs, and a row holds the count and nothing by which an
exit could be told from an entry (`docs/e71/evidence/phase2/s1_capacity.json`). In the Phase-1 runs of E-71 the exits
are 254 of 839 records per coin as the system stands, 755 of 2,023 per coin at signal level and 859 of 2,869 on the
19 books as they stand. An opt-in key of the execution file was the other way offered and was not chosen. With this,
every entry of the "found and not changed" paragraph above is decided: (S2), (S3), (S4) and (S14) are opt-in rules,
unset in every risk file a recorded run reads, and (S1) is kept.

**The closing record since 2026-11-18.** When this section was written, E-71 appended nothing to the program's
closing record, whose directory the task's limits closed. On the user's word of 2026-11-18 («اضافه کن», "add it")
the fixes and the decisions above are now also in the dated E-71 block of `docs/decisions/program_closure.md` §9,
appended after E-70's with nothing above it changed.

**The closing record since 2026-11-19.** What became of E-71 after that block is in a second dated block of E-71 in
`docs/decisions/program_closure.md` §9, appended on the user's word («اضافه کن», "add it") with nothing above it
changed: the three pull requests and their merges, GitHub's CI that did not run and the checks made in its place, the
two probe tags, and the deletion of the task's scratch data after a manifest of every file of it was committed
(`docs/e71/evidence/scratch_deleted/`). No code that a run executes changed for it.
