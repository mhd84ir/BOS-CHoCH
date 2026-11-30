# The closing record of the family search (E-58, 2026-11-08)

**Status: DECIDED (E-58, 2026-11-08).** On 2026-11-08 the user answered item 1 of `docs/decisions/h6_proposal.md` §7
("Spend validation-reading trials on a sixth family at all?") with **«توقف، E-58»** ("stop, E-58"), in reply to the
orchestrator session's question «برای برنامه کدام مسیر را انتخاب می‌کنید؟» ("which path do you choose for the
program?"), relayed and recorded by the orchestrator session. **The search stops and the platform stays**: no sixth
family is pre-registered, no `docs/HYPOTHESIS_H6.md` is drafted, no validation-reading trial is spent, **rule R1's count
stays 88**, and **the test split stays locked**. Items 2–7 of the proposal's §7 are moot, as its item 1 said they would
be. This record is the program's result, written as section 3.1 of the proposal outlines it. It applies a decision and
measures nothing: for it no code under `cts/` or `scripts/` changed, nothing was run, no market data was read and no
registry was touched.

| Item | Value |
|---|---|
| Decision | the proposal's §7 item 1, "stop" (section 1); main at `1794f20`, the merge of the proposal (PR #34) |
| Families | five: H1 FAIL (Gate C), H2 withdrawn, H3 FAIL (E4 / E6 / E7), H4 FAIL (E8), H5 closed before its freeze (E6 on the burn-in) (section 2) |
| Rule R1's count | **88** validation-reading trials: H1 39, H3 48, H4 1, H5 0; **275** rows across all splits (section 3) |
| Test split | 2025-06-01T00:00:00.000Z → 2026-10-15T23:59:59.999Z (`config/splits.json`), never opened; `config/test_split_opened.json` never written (section 4) |
| Live and paper paths | none built; `Settings.live_trading_enabled` defaults to False (section 4) |
| Pre-registered after H5 | nothing: no H6 document, no `config/preregistration_h6.json`, no row under `H5` or any `H6*` id |
| Evidence | committed files, cited where used; the disk facts of section 8 were measured on 2026-11-08 and are in no committed file |
| Open | E-57 (post-H5 hygiene, reserved by the proposal's §4) has not been started; section 9 lists what it would find |

## 1. The decision

| Date | Decision | Source |
|---|---|---|
| 2026-11-07 | The proposal written for the user's decision: recommended stop, with this record (E-58); in outline, H6 (betting against volatility) if the user preferred to spend | `docs/decisions/h6_proposal.md`, merged as PR #34 |
| 2026-11-08 | **§7 item 1: «توقف، E-58»** ("stop, E-58"), in reply to «برای برنامه کدام مسیر را انتخاب می‌کنید؟» ("which path do you choose for the program?"), relayed and recorded by the orchestrator session | the proposal's status block |

The item as the proposal worded its recommendation:

> *(Recommended: stop, and write the closing record of section 3.1, E-58. Items 2–7 are then moot and are recorded as
> moot.)*

Items 2–7 (which family, the budget shape, the scale, the baselines, what INCONCLUSIVE unlocks, the primary
configuration's principle) were never decided; item 1 makes them moot. Section 3.2's H6 outline stays as the
proposal's text and governs nothing; the E-58 to E-60 plan of its §4 for the "yes" case does not start.

## 2. The record

| Family | Outcome, and where it was decided | Date | Validation-reading trials (rule R1) | Train-only rows in the bootstrap | Record | Decision window read |
|---|---|---|---:|---:|---|---|
| **H1** BOS/CHoCH on BTCUSDT 1 h | **FAIL**, both variants killed at **E1** (27 / 26 closed trades against 100); no baseline passed | 2026-10-17 | **39**: 37 at its gate (8 probes, 29 campaign runs), then the 2026-10-23 audit's un-halted buy-and-hold (`config/registered_trials_h1_audit.json`) and `probe-h1-val`, one validation day on 2026-10-24 (`config/registered_trials_orchestrator_probes_2026-10-24.json`) | 0 | `docs/decisions/gate_c.md` | its validation split 2024-02-01 → 2025-05-31, BTCUSDT only: the last 16 months of the later families' window |
| **H2** BOS/CHoCH under a calibrated envelope | **withdrawn before its freeze**, by the user, on its train-split calibration and H1's result | 2026-10-18 | **0** | 0 (its 8 train-only calibration runs, `bos_choch_closure.md` §1, are in no bootstrap file) | `docs/HYPOTHESIS_H2.md` status line; `docs/decisions/bos_choch_closure.md` | no: "no validation bar was read for H2" |
| **H3** carry, `rank_carry` / `rank_carry_buffered`, 237 symbols | **FAIL**: H3a at **E4** and **E7**, H3b at **E6** and **E7** | 2026-11-03 | **48**: the 47 `h3r2` rows and the first attempt `h3-h3a-1x`, killed for memory (`docs/HYPOTHESIS_H3_ERRATA.md` E4) | 35 `H3-dev` (34 and `probe-h3dev-train`) | `docs/decisions/gate_c_h3.md` | yes, all of 2021-02-01 → 2025-05-31, by 47 runs |
| **H4** cross-sectional momentum, `rank_momentum` | **FAIL**: **E8** on the one decision run; H4b had been killed by E6 on the burn-in before the freeze (`docs/decisions/h4_freeze.md` A2) | 2026-11-04 (gate run 2026-11-06) | **1**: `h4-h4a-1x` | 83 `H4-dev` | `docs/decisions/gate_c_h4.md` | yes, by one run |
| **H5** time-series momentum per symbol | **closed before its freeze**, a FAIL under its §11: **E6 on the burn-in grid** for both variants | 2026-11-07 | **0** | 69 `H5-dev` | `docs/decisions/gate_c_h5.md` | no |

The slots left under each family's ceiling stay unused: H3's 32 of 80, H4's 59 of 60, H5's 60 of 60 (`gate_c_h3.md`
§1, `gate_c_h4.md` §7, `gate_c_h5.md` §6). No family's thresholds were loosened and no grid was used to pick a point;
the bootstrap verifies each frozen document's SHA-256 against its record (`config/preregistration.json`, `_h3.json`,
`_h4.json`) on every import.

## 3. The count

**Rule R1, in the program's words.** `docs/BACKTEST_PROTOCOL.md` §6: "**R1 — the count never resets.** `N` =
`count_all()`, the number of validation-reading trials in the registry **across all hypothesis families**, with no
exclusions, at the moment the gate is evaluated […]. Opening a new family never lowers the penalty." §5: "The deflated
Sharpe ratio does **not** use the family's own count: its `N` is `count_all()`, the number of validation-reading trials
of **every** family (rule R1, §6), so that opening a new family never lowers the multiple-testing penalty." The rule's
origin is `docs/HYPOTHESIS.md` §9, which does not name it: "DSR (T2) uses the full count with no exclusions, and the
conditional rule in T2 is decided by the final count at the time the gate is evaluated." The name and the program-wide
reading date from H3 (`docs/HYPOTHESIS_H3.md` §8, "Rule R1 — the deflation count never resets"; protocol §6, "R1 and R2
apply from the next family on").

* **`N` = 88** = 39 (H1) + 48 (H3) + 1 (H4) + 0 (H5), the split of `h6_proposal.md` §1 item 1 and of a fresh
  `bootstrap_registry`. **275 rows across all splits** = 88 + 35 `H3-dev` + 83 `H4-dev` + 69 `H5-dev`
  (`docs/BACKTEST_PROTOCOL.md` §5). Pre-registration records: H1, H3 and H4. `tests/test_program_closure.py` pins both
  counts and the absence of any `H5` or `H6*` row.
* **The count does not reset with this closure.** A later family starts at 88. T2's threshold is 0.05 while `N` ≤ 100,
  so **twelve validation-reading trials are left at p < 0.05 and the thirteenth takes the count to 101 and T2 to 0.01**;
  there T2 needs a net Sharpe of 2.39 / 2.71 / 3.66 at a full-window spread of 0.50 / 0.63 (realised) / 1.00, and T1
  needs 0.94 on the 37,944-hour window (`docs/decisions/h6_proposal_evidence/power_dsr_h6.txt` (A); h6_proposal §1
  item 2). Stopping spends none of the twelve.

## 4. What stays locked

* **The test split.** 2025-06-01T00:00:00.000Z → 2026-10-15T23:59:59.999Z, "confirmation only; opened exactly once for
  one configuration" (`config/splits.json`), by the single-opening rule of `docs/HYPOTHESIS.md` §6. No family passed
  its validation criteria, so it has not been opened for any. `cts/backtest/splits.py::check_test_unlock` refuses any
  window that intersects it unless `unlock_test` is set and the governing family's document exists **and is frozen**;
  the loader (`cts/data/loader.py::SilverStore.require_unlocked`) and both harnesses call it before reading or
  registering. The program-wide marker **`config/test_split_opened.json` has never been written**
  (`docs/BACKTEST_PROTOCOL.md` §5). After 2026-10-15 lies data nobody has read (section 7).
* **The live path.** `cts/config/settings.py`: `Settings.live_trading_enabled` defaults to **False** and is "one of the
  three independent live gates planned for the live path (plan K.1, E-31)". The other two exist only as plans: the same
  docstring says "the approval file and the CLI confirmation are not built", and `.env.example` calls them "the signed
  approval file and the CLI confirmation […] planned, not implemented". Nothing in `cts` reads the flag, and no exchange
  client or order path exists: `cts/execution/` holds `book.py`, `oms.py` and `sim.py`, the simulated exchange, and the
  `ccxt_adapter` that `oms.py`'s docstring names "later" does not exist. So the proposals' "three live-disable points"
  are one boolean, False by default, and two planned gates; what keeps the program off any exchange is that no live
  path was ever built.
* **No paper-trading path was built.** Option A of `docs/HYPOTHESIS_H3.md` §11 and `docs/HYPOTHESIS_H4.md` §11 (paper
  trading at the research scale for 12 months, test split locked, no live path) was unlocked only by an INCONCLUSIVE
  with T1 passing, which no family reached; H5's Option A was never decided (`gate_c_h5.md` §6). No paper runner
  exists in `cts/`.

## 5. What was established, as diagnostics and nothing more

On the decision window 2021-02-01 → 2025-05-31 (37,944 hours, standard error about 0.48 on an annualised Sharpe) unless
stated, 1× costs, the pre-registered readings; each figure is a diagnostic of a closed family and recommends nothing.

| Variant | Net Sharpe | T1 (95 % CI) | T2 | What else failed | Source |
|---|---:|---|---|---|---|
| H3b `rank_carry_buffered` | **1.844** | [0.864, 2.888]: passes | p = **0.285** at `N` = 87: fails | **T7**: plateau 0.690, the largest cliff **36.5 %** (four cliffs, three of them on `top_n` 30 → 40); **T8**: BEAR_LOW_VOL **−2.92**. T6 passed: difference CI against `naive_carry` [0.313, 2.593] | `gate_c_h3.md` §3–§5 |
| H3a `rank_carry` | **1.457** | [0.500, 2.475]: passes | p = **0.547** at `N` = 78: fails | **T6 / E4**: difference CI against `naive_carry` **[−0.070, 2.172]** | the same |
| H4a `rank_momentum` | **0.702** (gross 0.991) | [−0.253, 1.665]: fails | not evaluated | **E8**: TRBUSDT, AXSUSDT, SOLUSDT 1,084.85 of **1,615.79 USD**, **67.1 %**, on a book of 81.5 effective names; T8: BEAR_HIGH_VOL −3.85 | `gate_c_h4.md` §3–§5 |
| H1a / H1b (validation split, 11,664 hours) | 0.153 / 0.275 (buy-and-hold 0.595) | [−1.557, 1.844] / [−1.492, 1.959]: fail | p = 1.000 at 37 trials: fails | E1 (27 / 26 closed trades) | `gate_c.md` §3–§5 |

**No baseline passed the gate in any family**: H1's five (`gate_c.md`); H3's five, every T1 interval including 0
(`gate_c_h3.md` §7); H4 adopted H3's rows and never ran its twin `naive_momentum` (`gate_c_h4.md` §7); H5's three
never ran on the decision window (`gate_c_h5.md` §6). No baseline inherits the protocol.

**What is not claimed.** Not that any family has an edge: H3b's 1.84 is distinguishable from zero and not from the best
of 87 tries, and its surface and regimes failed; H4a's net came from three names. Not that none has: each record applies
a rule to a construction, and a kill says the construction failed that rule, not that the source of return is absent.
**H5's question, "does per-name trend exist on this universe after 2021?", stays unasked**, and so does every candidate
of the proposal's §2 (betting against volatility, illiquidity, BTC leads alts, regime and term structure, reversal, the
taker-buy share, positioning, new-listing drift, seasonality): none was run on any window. Derivatives of H3's, H4's or
H5's results are post hoc on the windows they read and are not offered (`gate_c_h4.md` §7, `gate_c_h5.md` §6).

## 6. The methods record

What five families taught about the program's own rules, kept for whoever designs the next one (h6_proposal §1, §2).

1. **E8 is a level test.** Its denominator is the net PnL and its numerator the dispersion of per-name outcomes, so for
   a diversified book with a small net it acts as a Sharpe test: H4a had 81.5 effective names and three of them were
   67.1 % of +1,615.79 USD; H3b, at +4,796.43 USD, passed with 41.3 %. A book of three names or fewer fires it by
   construction. Its level cannot be loosened (`cts/validation/gate.py::looser_than_h1`). (h6_proposal §1 item 4.)
2. **E6 is a level test as well, and on the burn-in it has ended three variants before any read of the decision window.**
   A cliff is measured against 30 % of the grid's own maximum and a grid with no positive point fires outright
   (`cts/research/experiments.py::e6_plateau`). The record: H4a's burn-in grid passed (plateau 0.806, largest drop
   22.9 %); H4b fired (one cliff, 30.4 %; `h4_freeze.md` A2); H5a (plateau 0.598, six cliffs, largest 88.3 %) and H5b
   (six cliffs, largest 65.6 %) fired (`gate_c_h5.md` §2); H3b fired on the decision window after 19 grid trials
   (`gate_c_h3.md` §1, §4). **Synthetic, not a result of any family** (`h6_proposal_evidence/grid_kill_simulation.txt`,
   40,000 simulations per cell, the noise correlation an assumption anchored on the recorded grids' adjacent
   differences): on a flat true surface, where every firing is a false kill, a true net Sharpe of 1.0 fires E6 on the
   12-month burn-in **89.0 % to 63.5 %** of the time on H5's 3 × 3 × 2 shape (first-axis ρ 0.71 to 0.93) and 85.7 % to
   55.9 % on a 5 × 3 grid at a ×√2 step (A); the chain P(no E6 on the burn-in) × P(T1) × P(T7 on the window's grid),
   an upper bound with E2, E3, E5, E8, E9, T2, T6, T8 and T10 left out, is 1.3 – 9.9 % and 1.8 – 14.2 % at a true
   Sharpe of 1.0 (D). This is not a finding that H4b or H5 had an edge, and it reopens neither.
3. **The grid-resolution lesson.** Every H5 cliff sat on the 7 → 14-day step. On the signal alone, on the burn-in,
   70.8 % of the universe names keep their side between 7 and 14 days under H5's sign rule, 75.6 % between 14 and 28,
   78 to 82 % at a ×1.4 step (`burnin_facts.txt` (6c), train-only). With no noise, a true linear fall along an axis must
   be 60 % to fire E6 on three points and 81 % on five (`grid_kill_simulation.txt` (C)): **a finer grid is a weaker
   kill, and the trade between false kills and power is chosen before a freeze, with each axis's step recorded by what
   neighbours share on the signal, never after a run** (h6_proposal §1 item 6).
4. **The turnover arithmetic and its check.** The Sharpe cost of turnover alone is about 43.8 % × q × f / 5 %, for the
   share q of each leg replaced per decision and the ex-ante scale factor f (`burnin_facts.txt` (3)). Its floor is
   close to what the burn-in campaigns recorded: 0.32 for H3a against a gross − net gap of 5.150 − 4.820 = 0.33 on
   2020H2 (`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`), 0.21 for H4a against 2.936 − 2.709 = 0.23 on twelve
   months (`docs/HYPOTHESIS_H4_calibration/campaign_e52.txt`); both are train-only. On it the 1-day reversal (q 0.781,
   drag 0.88) is priced out and the 7-day form (q 0.300, drag 0.33) is not (h6_proposal §2).
5. **The facts of `docs/decisions/h6_proposal_evidence/`**, each with its command: `power_dsr_h6.txt` is the gate's
   arithmetic, from committed registry rows and no run; `grid_kill_simulation.txt` is synthetic; **`burnin_facts.txt`
   is train-only**: partitions 2020-01 → 2021-01 only (585 kline partitions of 237 symbols, last bar close
   2021-01-31T23:59:59.999Z), trailing cross-sections, no forward return, no PnL, no Sharpe. Among them: BTCUSDT in the
   low-σ̂ leg on 99.4 % of 156 full-universe decisions; H3's short leg holding 1.22 of the 6 high-σ̂ names against 1.18
   by chance; Spearman ρ(σ̂, funding) −0.068; BTC +254 % over the burn-in. None is evidence about any window's edge.
6. **E6 on the burn-in was not changed.** As the proposal's §6 says, the code checks kill levels and not where E6 runs;
   leaving the burn-in grid out of a later document would be a loosening made after seeing the rule act; any change to
   it is a program-level decision to take before any family is drawn, not after, and H4b and H5 stay closed either way.

## 7. What would reopen the search

Only a new proposal, for the user's decision, with these rules stated in it before anything is drafted:

* **`N` resumes at 88** (rule R1, section 3), with the twelve slots at p < 0.05 and T2 at 0.01 from the thirteenth.
* **Every record above is disclosed** in the new document's provenance, as H5's §0 disclosed H4 and the proposal's §5
  disclosed what its designer had seen: the decision window has been read by H1 (its last 16 months), H3 and H4, and the
  burn-in by 35 `H3-dev`, 83 `H4-dev` and 69 `H5-dev` rows.
* **A mechanism or data the proposal's §2 survey did not have**: positioning, once it has a burn-in and a window of its
  own (the `metrics` files start 2020-09 for BTCUSDT and 2021-12 for ETHUSDT and SOLUSDT, `h5_proposal.md` §2, and are
  not in the store); or **the data after 2026-10-15, a window nobody has read, which grows by a year a year**.
* **The closed documents are not reopened.** H1 to H5 stay as recorded; a new family gets a new document
  (`docs/HYPOTHESIS_<F>.md` under the family map of `docs/BACKTEST_PROTOCOL.md` §5), its own ceiling and a new freeze.
  The test split's rule (`docs/HYPOTHESIS.md` §6) is unchanged.

## 8. Keeping the platform

Nothing is deleted by this record. **Any deletion is the user's decision, file by file; this record recommends none.**
The sizes below were measured on 2026-11-08 (`du -sh`, `ls -l`, `git`) and are in no committed file.

| What | Where | State on 2026-11-08 |
|---|---|---|
| The suite, the harness, the registry bootstrap | `tests/`; `cts/backtest/`; `cts/validation/registry.py::bootstrap_registry` | runnable; a fresh bootstrap gives 88 / 275 (section 3) |
| The research store and its manifest | `data/` (bronze, raw, silver) and `state/manifest.db` of the main checkout | **2.5 GB**; not committed |
| The program registry | `state/trials.db` of the main checkout | not touched by this task; it takes the 69 `H5-dev` rows at its next bootstrap (`gate_c_h5.md` §4 item 3) |
| H3's 47 run directories and outputs | `.claude/worktrees/h3-decision-run2/artifacts/` | **8.7 GB**: 32 GB at `gate_c_h3.md` §6 item 4, after the audit compression it records (25.72 → 2.07 GB) and the per-bar compression that followed (26.93 → 2.25 GB) |
| H4's run directory and outputs | `.claude/worktrees/h4-decision-run1/artifacts/` | **219 MB**, of which `runs/h4-h4a-1x` 190 MB (`gate_c_h4.md` §6 item 3: "about 0.1 GB"); the twenty adopted H3 directories there are symbolic links |
| H5's run directories (E-55's 6.6 GB, E-54's smoke runs) | the E-55 and E-54 worktrees | **no longer exist**: deleted with their worktrees on 2026-11-07, when the three H5 sessions were archived on the user's word, as `gate_c_h5.md` §4 item 5 anticipated; a re-run from `903440e` reproduces them, and the 69 rows are committed in `config/registered_trials_h5_dev.json` |
| The two H5 scratch registries, copied before that | `state/scratch_e54_trials.db` (11.6 MB), `state/scratch_e55_trials.db` (23.4 MB), main checkout | gitignored |
| Tags | `h3-frozen`, `h4-frozen` | exist |
| Merged branches | `origin/claude/*` on GitHub | 28 remain (the orchestrator's tooling cannot delete remote branches) |

## 9. Known slips and leftovers, recorded not fixed

The proposal's §4 reserves E-57 for a post-H5 hygiene task, which the user has not started. None of these files is
edited by E-58.

1. **H5's CLOSED status is prose only.** `document_status(docs/HYPOTHESIS_H5.md)` is `STATUS_DRAFT`, so a
   validation-reading `H5` or `H5-dev` trial is refused and a train-only one is still admitted
   (`tests/test_h5_preregistration.py::test_the_closed_document_still_refuses_a_validation_read`,
   `::test_the_guard_refuses_a_validation_read_and_admits_a_train_only_trial`). Nothing but the record stops one.
2. **Stale "freeze" wording about H5.** `scripts/experiments/run_h3_campaign.py`'s module docstring (line 15): "H5's
   document is to name `config/risk/h5.yaml` and `config/execution/h5_research.yaml`"; and
   `docs/HYPOTHESIS_H5_calibration/export_rows_e55.py` lines 12 and 32, with the `note` of `registry_rows_e55.json`
   (line 7): the rows are "imported into the program registry at the H5 freeze, E-56". There was no freeze; E-56
   built `config/registered_trials_h5_dev.json`, which every bootstrap imports.
3. **`docs/decisions/gate_c_h3.md` §4's closing line** says H3's burn-in grid "was run before the freeze". It was not:
   `docs/decisions/h3_freeze.md` C14 ("nothing is spent before the freeze"), E6 `SKIPPED` for both variants in
   `docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`, and none of the 34 rows of `config/registered_trials_h3_dev.json`
   has purpose `plateau`. Flagged by the proposal (§1 item 5); an erratum is the user's call.
4. **`README.md`'s portfolio-strategy paragraph** still calls H4 "**frozen at E-53**, no decision-window run yet"; H4's
   decision run and gate are of 2026-11-04 (`gate_c_h4.md`).
5. **The proposal's list of stages left out of its chain** (§1 item 5 and the recommendation: "E2, E3, E5, E8, E9, T6,
   T8 and T10") omits T2, which `grid_kill_simulation.txt` (D) lists; the figures are the file's and unchanged.
6. **The proposal's §3.1 retention figures** (32 GB for H3, 6.6 GB for E-55) are superseded by section 8.
7. **`docs/decisions/gate_c_h3.md` §5** says H3b's cliffs "all sit on the same edge", `top_n` 30 → 40; its own §4 E6
   row lists one of the four, 1/30/20 → 3/30/20 (33.7 %), on the lookback axis.

**E-57 (2026-11-08).** The hygiene task the proposal's §4 reserved, on main `ed72ad4` (branch
`claude/e57-hygiene-51d13d`); it supersedes the summary table's "Open" row and this section's opening sentence, which
stay as the record of E-58. **Fixed:** item 1 — `cts/backtest/splits.py` reads the CLOSED status line
(`STATUS_CLOSED`); `guard_family_may_register` refuses **every** trial under `H5` and `H5-dev`, train-only included
(`ClosedFamilyError`, naming `docs/decisions/gate_c_h5.md`), the campaign runner refuses the family's dry run and run
before anything is planned, and `check_test_unlock` says closed, not draft. The document still parses and keeps its
ceiling (`trial_ceiling_for` does not take the withdrawn branch), it is not edited, and the bootstrap still restores
the 69 `H5-dev` rows: a fresh registry counts 88 / 275. The two tests item 1 cites keep their names and now pin the
CLOSED reading; what a draft H5 admits is pinned on a draft copy (`tests/h5_helpers.py`). Item 2's runner line, the
module docstring of `scripts/experiments/run_h3_campaign.py`. Item 4, `README.md`'s H4 clause (the decision run is of
2026-11-04; `gate_c_h4.md` records the gate as run on 2026-11-06). **Stay as recorded:** item 2's
`docs/HYPOTHESIS_H5_calibration/export_rows_e55.py` and the `note` of `registry_rows_e55.json`, the record of what E-55
produced (a re-run of the script must still reproduce the JSON's `note`); items 3 and 7, an erratum to `gate_c_h3.md`
being the user's call; items 5 and 6, the proposal's text. No guard refuses new trials under H1 to H4: that would be a
program-level decision for the user, not hygiene.

**E-59 (2026-11-09).** Items 3 and 7 now have their errata, written on the user's word of 2026-11-09 («ادامه بده»,
"continue", relayed by the orchestrator session): `docs/decisions/gate_c_h3_errata.md` (G1 for item 3, G2 for item 7)
and errata E6 of `docs/HYPOTHESIS_H3_ERRATA.md`. `gate_c_h3.md` itself is not edited. **Item 3 was more than wording.**
The burn-in grid is a step of H3's binding campaign order (`docs/HYPOTHESIS_H3.md` §9: "the burn-in grid (E6 kill only)
→ the decision-window grid of one variant"), and it was never run: H3b's 19 decision-window grid trials were spent
without it, which §9 itself calls "a protocol violation recorded in the errata and still counted", while the gate
record says the order "was kept". Errata E6 is that record, with the cause as the runner's code at `5627a20` shows it.
**Nothing above this block changes.** H3 is FAIL for both variants in every branch: E6 on the burn-in is a kill only,
H3a fell at E4 before the step, and H3b's T8 fails on its decision run whatever a burn-in grid would have shown. The 19
trials count, rule R1's count stays 88 with 275 rows on a fresh registry, the test split stays locked and the closure
of section 1 stands; section 6 item 2's "H3b fired on the decision window after 19 grid trials" is what happened. The
burn-in grid is not run now: it can no longer do its job, and a run under a decided family would be the user's
decision. Item 7's sentence is corrected in G2 (three of the four cliffs on `top_n` 30 → 40, one on the lookback axis),
as section 5 already reads. The proposal's parenthetical (its §1 item 5) stays as its text.
`tests/test_h3_gate_errata.py` pins the two errata and the facts they rest on.

**E-60 (2026-11-09).** The program-level decision the E-57 block left to the user is taken, and its lock is built. On
2026-11-09 the orchestrator session asked «بعد از این errata، قفل سراسری برای ثبت trial تازه زیر H1 تا H4 ساخته شود؟»
("after this errata, should a program-wide lock on registering new trials under H1 to H4 be built?") and the user
answered **«بله، بساز»** ("yes, build it"), relayed and recorded by the orchestrator session. (The number E-60 was
pencilled by `docs/decisions/h6_proposal.md` §4 for H6's freeze and campaign on its "yes" path, which did not start,
section 1; it is used here for this task.) **What the lock refuses.** A family whose record is decided registers no
new trial whose window reads the validation split: `cts/backtest/splits.py::guard_decided_family`, applied last by
`guard_family_may_register`, raises `DecidedFamilyError` under `H1`, `H3`, `H3-dev`, `H4` and `H4-dev` before a row is
registered, in both harnesses (`python -m cts.backtest` exits 3). The key is the family of the hypothesis id and the
family the governing document declares in §8.1, so a copy of a document, a test double or another family's document
does not lift it. `scripts/experiments/run_h3_campaign.py` refuses a campaign whose window reads the validation split,
its dry run included, before anything is loaded or planned (exit 2), and `scripts/experiments/run_e1_to_e7.py`, H1's
campaign on the validation split, is refused whole. H2 and H5 were refused before, every trial, by their documents'
own status (WITHDRAWN; CLOSED, the E-57 block), and are unchanged. **What it does not refuse.** Train-only trials under
H1, H3 and H4 stay admitted, an asymmetry with H5 that is deliberate: H5 was closed before any freeze and its document
governs nothing, while H1, H3 and H4 are frozen, decided records under whose ids the platform's own engineering tests
run train-only. The orchestrator session measured both shapes on main, with a scratch probe raising inside the
guard: refusing every trial under the real documents of H1, H3 and H4 breaks 129 tests and errors 86 more across 27
files; refusing validation-reading trials alone breaks 17 tests in 8 files. Those are also the trials rule R1
counts, the ones that would spend the twelve slots of section 3 and can never be uncounted, and no new one can change
a decided verdict. The train-only lane is the platform's: it is no licence for a new research run under a decided
family, which stays the user's decision, as the E-59 block says of H3's burn-in grid. **Where "decided" is read
from.** `config/family_decisions.json`, new: H1, H3 and H4, each FAIL, with the date and the record of section 2's
table. The documents cannot carry it: they are frozen, and H3's and H4's bytes are pinned by hash. The file is read
from the checkout the code runs in; no flag or environment variable turns it off, a word other than FAIL in it is an
error, and a file that cannot be read refuses as a decision does. `tests/test_decided_families.py` pins each entry
against section 2's table, each gate record's `**Decision: FAIL` line and the document's frozen status, and pins that
the table's other two rows are bound by their documents' own status. **The test split.** `check_test_unlock` refuses
a decided family before the hash rule (`LockedTestSplitError`), in the loader and in both harnesses: section 4's "No
family passed its validation criteria, so it has not been opened for any", made binding. It is the same decision, not
a new rule; section 4's sentence that the function refuses "unless `unlock_test` is set and the governing family's
document exists **and is frozen**" stays as written and has this one more condition. **Superseded, and what stays.**
The E-57 block's sentence "No guard refuses new trials under H1 to H4: that would be a program-level decision for the
user, not hygiene." is superseded by this block and stays as written. **Nothing above this block changes.** No
threshold, kill level, ceiling or count moved: `trial_ceiling_for` returns what it returned, `bootstrap_registry`
restores the committed rows without passing through any guard, so a fresh registry counts 88 / 275, and
`scripts/acceptance_gate.py` re-prints a recorded gate without registering anything. The tests that used a validation
read or the test split under H1, H3 or H4 for their mechanics, 53 in 15 files, now pin the refusal and run the
mechanics under an undecided test family `HX` or on the runner as it ran before the decisions
(`tests/decided_helpers.py`), each with its reason in place.

**E-61 (2026-11-09).** A gap as old as E-47 is closed: a trial that reads the validation split now needs a frozen
governing document. Until this task `cts/backtest/splits.py::guard_family_may_register` refused such a trial under a
draft and said of the rest, in its docstring: "A frozen document of an undecided family, a document without a §8.1 block
(test doubles) and a family without a document are not restricted here." So an id that names no family of the program —
`HX`, which the family map resolves to a `docs/HYPOTHESIS_HX.md` that does not exist — registered a trial whose window
reads the validation split, one that rule R1 counts (section 3), under no pre-registration and no ceiling, while a draft
document refused the same read. E-60 used that id as the suite's lane and its hand-over flagged it; the orchestrator
session found it while verifying E-60 and proposed this task, and **the user started it on 2026-11-09: closing the gap
is their decision**. **It was never used in the record.** Every row a fresh registry restores is under `H1`, `H3`,
`H3-dev`, `H4`, `H4-dev` or `H5-dev`, ids whose documents exist, and the 88 validation-reading rows are under H1, H3 and
H4, whose documents are frozen; the program registry of the main checkout, read and not written on 2026-11-09, holds 207
rows under the first five of those ids and no other. **The rule.** A trial whose window reads the validation split is
registered only under a frozen governing document: the guard raises `UnfrozenPreregistrationError`, as it does for a
draft, when the document has no §8.1 block, when it does not exist, and when it is frozen but declares another family
than the id's and so gives the id no ceiling; the message names the case and what a new family needs, its own document,
frozen (the freeze sets `registered_utc`, records the hash and tags the commit). A read of validation data under no
pre-registration is the limiting case of the draft refusal, "a validation read under an unfrozen pre-registration would
be an unregistered selection", not an exception to it. Both harnesses refuse before a row is registered and `python -m
cts.backtest` exits 3; the campaign runners parse their document before they plan and already refused one that is
missing or has no block. The order is withdrawn, closed, not frozen, decided, another family's, so the refusals of H2
and H5 and of H1, H3 and H4 read as they did. The third case, another family's document, is this task's addition to the
two its brief named, for the reason E-60 gave for its document key. **What it leaves open.** Train-only trials, under
every status that admitted them: the platform's tests and engineering runs live there and rule R1 never counts them; as
the E-60 block says of the decided families, that lane is no licence for a new research run. No hash is asked of a
validation read: the hash rule stays the test-split unlock's (section 4). The guard reads a document's text, not its
contents: a §8.1 block with a family and a date that the parser refuses passes it and has no ceiling, which takes
writing such a block on purpose where an id without a document took nothing (pinned as open). **Recorded, not fixed:**
`check_test_unlock` still passes a document without a §8.1 block at Stage ≤ 4
(`tests/test_families.py::TestDraftLock::test_a_document_without_a_block_is_not_a_draft_and_h1_no_longer_unlocks`), so
section 4's "exists **and is frozen**" holds against a draft and a missing document and not against a block-less file,
under which a window in the test split alone reads no validation data and is not refused by this rule either. Closing
that is a decision of the same kind as this one, and the user's. **The measure.** Before anything was moved the whole
suite was run at E-60's tip with a probe that logged every call of the guard and refused nothing: 11 tests reached it
through a harness with a validation read under no document, all under `HX`, ten of them registering 39 such trials on
throwaway registries; a twelfth is skipped without the data store, and four more pinned the admission, or its order, at
the guard itself. Those 16 tests in 8 files now run under the test family's frozen copy, or pin the refusal where the
admission was their point, each with its reason in place (`tests/decided_helpers.py`,
`tests/test_validation_needs_a_frozen_document.py`). **Nothing above this block changes.** No threshold, kill level,
ceiling or count moved; the bootstrap passes through no guard and a fresh registry counts 88 / 275. The E-60 block's
"run the mechanics under an undecided test family `HX`" stays as written and now means: under its frozen copy.

**E-61, the test-split unlock (2026-11-10).** The item the block above records as "Recorded, not fixed" is closed, as
one more commit of E-61. The task session found it: a throwaway run of a window inside the test split alone, under `HX`
with `unlock_test` set and a one-line file as its document, ran, was registered and wrote the single-opening marker (on
a scratch path). The user answered **"Yes, close it"** to the session's question on 2026-11-09, and the orchestrator
session directed the fix on the texts' own wording: `docs/BACKTEST_PROTOCOL.md` §5 and section 4 above say the document
must exist **and be frozen**, while `check_test_unlock` refused only a missing, closed, withdrawn or draft one, so a
file without a §8.1 block passed, and the harnesses pass no `require_hash`. The user reviews it with the PR. **The
rule.** `check_test_unlock` refuses a document without a §8.1 block in a sentence of its own (`LockedTestSplitError`),
after the missing, closed and draft refusals, which read as they did, and before the decided check and the hash rule; a
status the function does not know is refused the same way. When the caller gives the hypothesis id, as both harnesses
do, a frozen document that declares another family than the id's is refused too, after the decided check, as the
registration guard refuses it for a validation read. The loader passes no id and is unchanged: it binds by the document
alone, which `python -m cts.backtest` resolves from the id for it, and the marker it writes names the family of the
record it was given (its default is H1's), as before. No hash is asked of a Stage ≤ 4 unlock: the hash rule stays Stage
5's. **The measure.** With the first condition in and nothing moved, the whole suite failed in four tests that unlocked
with a block-less file or pinned that it did:
`tests/test_splits.py::TestUnlockRule::test_family_aware_unlock_with_another_document_and_record` (E-38's one-line `#
family HX` with a record of its hash, which passed Stage 5 too),
`tests/test_families.py::TestDraftLock::test_a_document_without_a_block_is_not_a_draft_and_h1_no_longer_unlocks` (the
test the block above cites: its name stays and its last clause now pins the refusal), and two of E-60's in
`tests/test_decided_families.py::TestTheTestSplit` that showed the id binding on a test double, shown now on a frozen
undecided copy. The second condition moved none. Each has its reason in place, and `TestTheTestSplitUnlock` of
`tests/test_validation_needs_a_frozen_document.py` pins every status, both conditions, the loader, both harnesses, the
test family's frozen copy still opening the split once on a scratch marker, and the program's marker never written.
Section 4's "exists **and is frozen**" is now exact for a block-less file as well. **Nothing above this block changes.**
The E-61 block stays as written; its "Recorded, not fixed" is superseded here. A §8.1 block the parser refuses still
reads as frozen to both functions (the E-61 block's open item, pinned as open), and the hash rule of Stage 5 is what
stops it at the unlock.

**E-62 (2026-11-10).** The two items the E-61 blocks above pin as open are closed, both in the family guards of
`cts/backtest/splits.py`, and both are tightenings. **What was open, and since when.** (1) "Frozen" was read from a
document's text alone. Since E-47 (`document_status`, 2026-10-23) a document is frozen when its §8.1 `registered_utc` is
not a draft marker; E-61 made that the condition of a validation read and of the test-split unlock, and nothing asked
whether the parser (`cts/validation/hypothesis_doc.py`) accepts the block. A block with a family and a date and nothing
else passed `guard_family_may_register` for a validation read, gave the id no ceiling, and passed `check_test_unlock` at
Stage ≤ 4. (2) Since E-38 (2026-10-18) the single-opening marker named the `hypothesis_family` of the record the unlock
was given, not the family of the document that unlocked. The loader passes no id and its default record is H1's, so a
frozen document of one family could write a marker that names another, in the one file of the program that is written
once and never again. The E-61 session found both. The E-61 blocks record them: "a §8.1 block with a family and a date
that the parser refuses passes it and has no ceiling" (pinned as open, in both blocks), and "the marker it writes names
the family of the record it was given (its default is H1's), as before" (pinned as it stood in
`tests/test_validation_needs_a_frozen_document.py`). **The user's word.** On 2026-11-10 the user said **«ادامه بده»**
("continue") in the orchestrator session, after the orchestrator had reported these two items as open with the user;
the user reviews the result with the PR. **Neither was used in the record.** `config/test_split_opened.json` has never
been written, and the 88 validation-reading rows a fresh registry restores are under H1, H3 and H4, whose documents the
parser accepts. **Rule 1: frozen means parsed.** A validation-reading trial is registered, and the test split is
unlocked, only under a document the parser accepts as the family's pre-registration: its §8.1 block parses (valid YAML,
every required key with its type), carries an integer `trial_budget.ceiling`, and is frozen and of the id's family to
the parser as it is to the text. The last two differ when a key is written twice: the text reader takes the first
`registered_utc` and the first `hypothesis_family`, YAML the last. `guard_family_may_register` asks the parser last,
after withdrawn, closed, not frozen, decided and another family's, which read as they did, and raises
`UnfrozenPreregistrationError` quoting what the parser said; both harnesses refuse before a row is registered and
`python -m cts.backtest` exits 3. `check_test_unlock` asks it after every earlier refusal and before the hash rule, with
or without an id and at either stage (`LockedTestSplitError`), in the loader's path and in both harnesses'. Without an
id the document is judged as the family it declares, and a frozen block that declares none, which the loader's path
passed, is refused. **Where the check lives.** `splits.py` reads text and stays below the parser, which imports it: it
imports nothing from above, at the top or inside a function. The parser's function,
`hypothesis_doc.preregistration_refusal`, is handed down when `hypothesis_doc` is imported
(`splits.install_preregistration_check`). Both harnesses import the parser for the ceiling and the loader now imports
it for this; a process in which it was never imported is refused, since nothing is admitted on a document nobody
parsed, and a second, different check cannot be installed in the parser's place. **Rule 2: the marker names the family
whose document unlocked.** `OpeningRecord.hypothesis_id` is the family the unlocking document declares in §8.1. A
record that names another family than the document's is refused before anything is written and before the hash rule,
with or without an id (`LockedTestSplitError`): such a record, carrying the document's hash, passed Stage 5 and put
its own family in the marker. The marker's fields and `read_test_split_opening` are unchanged; no marker exists, so no
old file had to stay readable. **The measures**, on main `76e8e16` before anything was moved. (a) What the parser
refuses: of 25 blocks that read as frozen to the text, the two-line block of the open item and 24 made from the frozen
copy of H1's, the parser refuses 17 outright (a required key missing or of the wrong type, invalid YAML), and
`trial_ceiling_for` returned `None` for each; two parse and have no integer ceiling, and `trial_ceiling_for` raises
`HypothesisDocumentError` for them; two repeat `registered_utc` and are drafts to the parser, with the ceiling 150; two
repeat `hypothesis_family` and are another family's to the parser (one of them H3's, a decided family the text-level
decision check did not see), with no ceiling; the last two drop an optional key and are accepted, then and now. The
guard admitted a validation read under all 25 and the Stage ≤ 4 unlock passed all 25. In a harness, a validation-dated
run under `HX` with a block of each of three kinds (no `trial_budget`, a second `registered_utc`, a second
`hypothesis_family: H3`) completed and was registered, 88 → 89 on a throwaway registry; under a block without the
ceiling it failed at the registration, with no row. (b) Who used it: the whole suite (1349 passed, 5 skipped) under a
probe that logged every call reaching the end of the guard or of the unlock and every registration through a harness,
and refused nothing. Of 89 guard calls that reached the family comparison with a validation read, 65 were admitted, 64
under a document the parser accepts and one under the two-line block; of 79 unlock calls that passed every refusal
before the hash rule, two were under that block; all three are the E-61 test that pins the item as open. Of 262
registrations through a harness, 52 of them reading validation, none was a validation read under a block the parser
refuses: no test registered a trial through the gap. For the marker: 67 of the 79 unlock calls had a record of the
document's family, six had no record or one that names no family, and six had a record of another family, always the
default, H1's, beside a document of `HX`, in five tests; four of those six passed Stage ≤ 4 and wrote a scratch marker
naming H1, and two were refused at Stage 5 by the hash rule. (c) With both refusals in and nothing moved, the whole
suite failed in exactly those five tests:
`tests/test_validation_needs_a_frozen_document.py::TestTheGuard::test_what_the_rule_does_not_check` (the pin of item 1;
its name stays and it now pins the refusal), `::TestTheTestSplitUnlock::test_every_status` and
`::test_another_familys_document_does_not_unlock_under_an_id` (the pin of item 2, through the loader),
`tests/test_families.py::TestDraftLock`'s
`::test_a_draft_h3_cannot_unlock_the_test_split_and_the_decided_frozen_one_cannot_either`
and `tests/test_splits.py::TestUnlockRule::test_family_aware_unlock_with_another_document_and_record` (E-38's "the H1
record does not vouch for the HX document", refused by the hash rule until now and by the record's family first
since). Each has its "Moved at E-62" reason in place: the refusal pinned where the admission was the point, the
mechanics run with the test family's own record. `tests/test_frozen_means_parsed.py` pins both rules at every entry
point. **What it leaves open.** Train-only trials, under every status that admitted them, a block the parser refuses
included: the parser is not asked of them. One old failure stays as it was found: a block whose `trial_budget.ceiling`
is not an integer raises `HypothesisDocumentError` when a harness reads the ceiling, before a row is registered,
train-only too, and `python -m cts.backtest` does not catch that error (pinned at the harness, not changed). The parser
judges a block's shape, not its sense: the keys and their types, not that `registered_utc` is a date or what a
threshold says. No hash is asked of a validation read or of a Stage ≤ 4 unlock: the hash rule stays Stage 5's. A
record that is missing or names no family is not refused at Stage ≤ 4, and the marker then carries no record hash, or
that record's (pinned as open). **Nothing above this block changes.** The E-61 blocks stay as written; their "pinned
as open" and "names the family of the record it was given (its default is H1's), as before" are superseded here.
Section 4's "exists **and is frozen**" stays as written and now means frozen to the text and accepted by the parser.
No threshold, kill level, ceiling or count moved: `trial_ceiling_for` returns what it returned, the bootstrap passes
through no guard and a fresh registry counts 88 / 275.

**E-65 (2026-11-11).** A fallback as old as the harnesses is narrowed to what it was written for, in both harnesses,
and it is a tightening. **What was open, and since when.** Both harnesses read a run's mark-price klines and funding
after its klines and fall back when a read fails: no mark bar for any bar, or no settlement. The single-symbol harness
(`cts/backtest/harness.py::load_market_data`) caught **any** `Exception` at both reads since E-17 (`622ab2c`,
2026-10-16); the symbol-set loader (`cts/backtest/dataset.py::load_market_data_set`) caught any `DataIntegrityError` at
both since E-43 (`7134bd2`, 2026-10-22). The loader raises that error for three things: no silver file of the dataset
for the symbol ("no silver data for …"), rows that break strict ordering or uniqueness, and a null price or amount.
The fallback was meant for the first alone, as the comments at both call sites and the `mark_missing` rule of
`docs/BACKTEST_PROTOCOL.md` §9.2 say, and the set loader's own kline read, a few lines above, already re-raised every
other `DataIntegrityError`. So a damaged or mis-ordered mark or funding file gave a run without marks or without
funding instead of a refusal; the single-symbol harness swallowed every other failure of the two reads as well (a
null price, `ColumnError` since E-49; a null funding rate, `decimal.InvalidOperation`), which the set loader let
through: the null rate since E-43, the null price since E-49 (`2edfd49`, 2026-10-31) built its bars by
`BarColumns.from_frame`. The test-split lock was not
bypassed: the kline read of the same window comes first and raises it. **Who found it.** The quality audit of
2026-11-10, finding Q1 (`docs/QUALITY_AUDIT.md` §2.2, remaining work item 1). **The owner's word.** On 2026-11-11 the
orchestrator asked **«کار بعدی، بستن خواندن funding و mark روی فایل خراب، شروع شود؟»** ("shall the next task, closing
the funding and mark reads on a corrupt file, start?") and the owner answered **«بله، شروع کن»** ("yes, start"),
relayed by the orchestrator session; the owner reviews the result with the PR. **The rule.** A mark-price or funding
read that fails for any reason other than "this dataset does not exist for this symbol" refuses the run, in both
harnesses. The fallback is taken only for the loader's "no silver data" error, recognised as the set loader's kline
read recognises it (`"no silver data" in str(exc)`); every other `DataIntegrityError` and every other exception
propagates, in the single-symbol harness too: the measures below found no other failure that was a legitimate "no
data", and an existing dataset with no file in the window already gives an empty frame and falls back without an
exception, as before. The refusal is the refusal of a damaged kline file at the same place: the same exception
(`DataIntegrityError` for the order, `ColumnError` for a null price; a null funding rate raises
`decimal.InvalidOperation` from `funding_from_frame`, as it already did in the set loader), raised while the market
data is loaded, before the harness is built, so before the trial is registered: no row, no run directory, no marker.
`python -m cts.backtest` catches none of these errors, for a kline file as for a mark or funding file: the exception
leaves `main` after the registry has been bootstrapped, and the process exits 1 with its traceback. What did not
change: a missing mark dataset still gives no mark bar (the set's quality summary counts every bar without one, and
the risk engine approves no entry without a mark price, `mark_price_unknown`), and a missing funding dataset still
gives no settlement. `tests/test_fail_closed_reads.py` pins both harnesses, both datasets, both kinds of damage, the
fallback, the order against registration and the CLI; 21 of its 37 tests fail on main. **The measures**, on main
`573b18b` before anything was changed. (a) The suite: the whole suite, serially, under a probe that wrapped the four
reads, logged every exception they raised and refused nothing (1417 passed, 5 skipped). 226 reads (the single-symbol
harness 13 mark and 13 funding, the set loader 100 and 100); 24 failures, every one "no silver data" (the single-symbol
harness 4 mark and 4 funding, in three tests of `tests/test_harness_failure_paths.py`; the set loader 9 mark and 7
funding, in five tests); nothing else was swallowed. The prediction was that no existing test would fail, and none
did: no pin of the behaviour moved. Appending this block moves one pin of the record, E-62's "the block is the
record's last" in `tests/test_frozen_means_parsed.py`, which now pins that the E-62 block ends where it ended, with
its "Moved at E-65" reason. (b) The program's data store, read only, through the loader as the harnesses read it (no
`CTS_DATA_DIR`; a stat of every file and directory under the store, before and after, identical): the 237 symbols of
the union, 1 h, from 2019-10-24 00:00, the earliest warm-up start of the 283 committed trial rows, to 2025-05-31
23:59:59.999, the end of the validation split, clipped to each listed window. Mark klines: 236 read, 0 "no silver
data", 0 other errors; funding: 236 read, 0 "no silver data", 0 other errors (6,162,439 mark bars, 863,030
settlements); LITUSDT lists on 2025-12-23, after the window. (c) The recorded runs: of the 275 trials a fresh registry
restores, 237 (every set run of H3, H4 and H5, decision and development, the H1 audit run and `probe-h3dev-train`)
reproduce their recorded `data_manifest_hash` on those files, so they read exactly the files of (b). The other 38 are
BTCUSDT runs of 2026-10-15 to 2026-10-23 (the 29 H1 campaign rows `s4-*`, the eight probes recorded before the
registry existed, and `probe-h1-val`) whose files have changed since they ran (`data_manifest_hash` is as E-17
wrote it). A swallowed failure is all or nothing: it leaves the run with no mark bar at all or no settlement at all.
Every one of the 38 that traded recorded fills, which the risk engine refuses without a mark price (since E-15,
before the first of them), and funding (171 to 486 settlements and `mark_missing` 0 for the `s4-*` rows that held a
position, a non-zero `funding_usd` for each of the eight probes); the four `flat` rows and `probe-h1-val` made no
decision. **No recorded run can have continued on a swallowed failure of either read.** **What it leaves open.** The
CLI's exit code for a damaged file is the interpreter's 1, the code a run that completes with status `failed` also
returns, with a traceback rather than a `refused:` or `error:` line; a null funding rate is refused with
`decimal.InvalidOperation`, whose message names no file. Both are the kline path's behaviour, kept, not invented. The
recognition is by the message's words, as the kline read's was. Q2's duplication of the data loading between the two
harnesses stays. **Nothing above this block changes.** No threshold, kill level, ceiling or count moved, no result of
a recorded run changes, and a fresh registry counts 88 / 275.

**E-67 (2026-11-11).** The command line reports a damaged data file and an unusable trial ceiling as the bad inputs
they are; the refusals themselves do not move. **What was open, and since when.** Two blocks above pin it as left
open. The E-65 block (2026-11-11): a damaged kline, mark or funding file is refused before the trial is registered, but
`python -m cts.backtest` caught none of the exceptions, so the process exited 1 with a traceback, the code a run that
ends with status `failed` also gives; and a null funding rate was refused with `decimal.InvalidOperation`, whose
message names no file. The CLI had never caught the loader's errors for a kline file, and the mark and funding reads
raise them since E-65. The E-62 block (2026-11-10): a governing document whose `trial_budget.ceiling` is not an integer
raises `HypothesisDocumentError` when a harness reads the ceiling, before a row is registered, train-only too, and the
CLI did not catch that error either, a failure that block calls as old as the ceiling. **Who recorded it.** The E-62
and E-65 sessions, in those blocks; the orchestrator named it the remaining task of substance. **The owner's word.**
On 2026-11-11 the owner said **«ادامه بده»** ("continue") after the orchestrator had named this as the remaining task of
substance ("the CLI's clean message and exit code on a damaged file and an invalid ceiling"), relayed by the
orchestrator session; the owner reviews the result with the PR. **The rule.** (1) `python -m cts.backtest`
(`cts/backtest/__main__.py`) catches `DataIntegrityError` (a kline, mark or funding file whose rows break strict
ordering or uniqueness, and a null funding rate), `ColumnError` (a null price in a kline or mark file) and
`HypothesisDocumentError` (a governing document whose ceiling is not an integer) with the other bad inputs: one line
`error: <the message>` on stderr, nothing on stdout, **exit code 2**, no traceback. It catches those types by name and
no broad `Exception`. Exit codes 0 (the run completed), 1 (a run that fails: its row is completed `failed` and its
exception leaves `main`, so the interpreter exits 1 with the traceback) and 3 (`refused:` by a family guard, the
test-split lock or the registry) mean what they meant. (2) A null funding rate is refused where the rate is parsed,
`cts/backtest/harness.py::funding_from_frame`, which both harnesses call, with the loader's error for damaged data:
`DataIntegrityError` reading `<symbol> fundingRate: <n> rows hold a null funding_rate (first at <funding_time_ms>)`,
in place of `decimal.InvalidOperation`. Nothing catches `InvalidOperation` for it; the CLI's one
`except InvalidOperation` parses `--costs` and `--forced-close-slippage` and is left alone. (3) Nothing else about
these refusals changes. They come where they came: while the market data is loaded, before the harness is built, or
when the harness reads the ceiling, before it registers the row. So there is no row, no run directory and no marker.
The harnesses' Python API still raises, with the same exception types except the null rate's. On the test fixtures
the CLI prints `error: BTCUSDT klines 1h: 1 rows break strict ordering/uniqueness on open_time_ms (first at
1704085200000)`, the same with `markPriceKlines 1h`, `error: BTCUSDT fundingRate: 1 rows break strict
ordering/uniqueness on funding_time_ms (first at 1704211200005)`, `error: BTCUSDT fundingRate: 1 rows hold a null
funding_rate (first at 1704211200005)`, `error: close: null price/amount in silver row` for a null price in either
kline dataset, and `error: 8.1 block: 'ceiling' must be an integer`; a symbol set names its damaged symbol.
`tests/test_cli_bad_data.py` pins both paths of the CLI (one symbol, a symbol set) for both kinds of damage in all
three datasets, the process (exit 2, one line), the ceiling, the null rate at both harnesses' loaders, and exit codes
0, 1 and 3 (the code and 27 of these tests are `35b5e3f`; the 28th, which checks the moved pins' reasons, is
`7d4d0e3`); 22 of its 28 tests fail on main. **The measures**, on main `040792b` before anything was changed.
(a) The suite: the whole suite, serially, under a probe that wrapped the CLI's `main`, `funding_from_frame` and
`trial_ceiling_for` at both harnesses and every `python -m cts.backtest` subprocess, logged and refused nothing (1459
passed, 5 skipped). `main` was called 48 times: 15 returned 0, 4 returned 2, 23 returned 3, and 6 let one of these
errors escape (3 `DataIntegrityError`, 2 `ColumnError`, 1 `InvalidOperation`); 3 subprocesses exited 1 with the
`DataIntegrityError` traceback; `funding_from_frame` raised `InvalidOperation` 5 times; the ceiling raised
`HypothesisDocumentError` twice, at the harness API alone, in E-62's
`TestBothHarnesses::test_a_train_only_trial_does_what_it_did[no-ceiling]`, which stays as it is: no test reached the
CLI with that error. The prediction was that 13 tests of `tests/test_fail_closed_reads.py` would move (the four
null-rate cases of both harnesses, the six damage cases of `TestTheCli` and its three process cases) and that no test
of E-62 would. After the change exactly those 13 failed (1473 passed). Each moved with its "Moved at E-67" reason
(`7d4d0e3`), and the two CLI tests were renamed, since no record or hand-over cites them. Appending this block moves
one pin of the record, E-65's "the block is the record's last" in `tests/test_fail_closed_reads.py`, which now pins
that the E-65 block ends where it ended, with its "Moved at E-67" reason. (b) The scripts.
`scripts/experiments/run_h3_campaign.py` and `scripts/experiments/run_e1_to_e7.py` do not call the CLI's `main`: they
run trials through the harness API and catch errors themselves. Both catch `DataIntegrityError` (`refused: …`, exit
2), so a null funding rate, a traceback there before, now reaches them as that refusal. Neither catches `ColumnError`,
so a null price in a kline or mark file still ends either with a traceback and exit 1. `run_h3_campaign.py` catches
`HypothesisDocumentError` and `run_e1_to_e7.py` does not. `scripts/acceptance_gate.py` reads no market data and
registers no trial; it already reports a `HypothesisDocumentError` of the document it reads as `refused: …`, exit 2.
None of the three was changed. **What it leaves open.** The CLI catches by type, not by phase: the same three types
raised inside a run, after its row is registered, would also print `error: …` and return 2, as a `HarnessError` there
already does; none is known to be raised there (the loop reads no file, and the ceiling is read before the row). The
null-price line names neither the symbol nor the dataset, and the ceiling's line does not name the document; both
messages are kept as they were. The campaign runners' handling of `ColumnError` is as stated in (b). **Nothing above
this block changes.** The E-62 and E-65 sentences that describe the old behaviour stay as written and are superseded
here. No threshold, kill level, ceiling or count moved, no result of a recorded run changes,
and a fresh registry counts 88 / 275.

**E-68 (2026-11-11).** H1's gate record has an erratum for three image links of its evidence; nothing in the record or
its evidence is edited. **What was wrong, and since when.** Since the gate's commit `08db87f` (2026-10-17), three
tear sheets of `docs/decisions/gate_c_evidence/` end with a link to a PNG of their own name that the directory does not
hold: `s4-base-buy_hold-1x.md` line 75, `s4-base-donchian_20_55-1x.md` line 76 and `s4-base-tsm_12_1_long_short-1x.md`
line 75. No commit in the history ever held the three; the directory holds two images, `s4-h1a-1x.png` and
`s4-h1b-1x.png`, which the tear sheets of H1a and H1b link. **Who found it.** The quality audit of 2026-11-10, finding
D4 of `docs/QUALITY_AUDIT.md` (remaining work item 10), by a link check over every tracked `.md`; it left the erratum
to the owner. **The owner's word.** On 2026-11-11 the owner said **«کار های باقی مانده را انجام بده تا تمام شود»** ("do
the remaining tasks until it is finished") after the orchestrator had listed this erratum as one of the two items
left, relayed by the orchestrator session; the owner reviews the result with the PR. **What was written.**
`docs/decisions/gate_c_errata.md`, entry G1, in the form of `gate_c_h3_errata.md`: the three links quoted with file and
line, what is the case (the history, the directory's 21 files, why the runner wrote the links, that the evidence holds
five of the campaign's seven 1× tear sheets, those of the flat and the long/flat baselines in neither form), what only
the images showed (the four panels of `render_png`: the paths of equity and drawdown, the return histogram, the
autocorrelation to 168 lags) and that every number of the three is in their markdown, why the images cannot be
produced again (the evidence keeps no per-bar series, the run directories are not in the main checkout, and a rerun
of H1 on validation is refused since E-60 and would be three new validation-reading trials), the statements that
depend on it (`gate_c.md` line 21, "tear sheets") and where the same statement is repeated (the commit message of
`08db87f`; `docs/BACKTEST_PROTOCOL.md` §6 and §7 describe what the code writes, which is so;
`status_audit_2026-10-23.md` line 17 cites the two images that exist; `docs/QUALITY_AUDIT.md` D4 gives line 75 for all
three, and the donchian link is at line 76). `tests/test_gate_c_errata.py` pins the erratum, the links where they
stand, the directory as G1 describes it, the facts it rests on and the protected files' hashes (11 tests in `161868f`;
this block's pins are the next commit's). Nothing was run, no image was made, no market data was read and no registry
was written. **The effect.** None on the decision or on any number: FAIL for both H1 variants, killed at E1, on 37
validation-reading trials of H1 at the gate; no kill, gate test or count reads an image. `docs/QUALITY_AUDIT.md` marks
D4 and item 10 done. Appending this block moves one pin of the record, E-67's "the block is the record's last" in
`tests/test_cli_bad_data.py`, which now pins that the E-67 block ends where it ended, with its "Moved at E-68" reason.
**Nothing above this block changes.** `gate_c.md` and its evidence directory stay as committed. No threshold, kill
level, ceiling or count moved, the test split stays locked, and a fresh registry counts 88 / 275.

**E-69 (2026-11-11).** The test-split unlock needs the record of the document's own family; a tightening, in
`cts/backtest/splits.py::check_test_unlock`. **What was open, and since when.** The E-62 block above ends its "What it
leaves open" with: "A record that is missing or names no family is not refused at Stage ≤ 4, and the marker then
carries no record hash, or that record's (pinned as open)." No record was asked of a Stage ≤ 4 unlock since E-38
(2026-10-18); since E-62 (2026-11-10) a record of another family is refused, through `_record_family`, which returned
no family for a record that is missing, unreadable or names none and so let it pass. The single-opening marker, the
one file of the program that is written once and never again, could therefore be written on a record that is not the
family's. **Who recorded it.** The E-62 session, in that block; the orchestrator listed it with E-68's erratum as the
two items left that only the owner could decide. **The owner's word.** On 2026-11-11 the owner said **«کار های باقی
مانده را انجام بده تا تمام شود»** ("do the remaining tasks until it is finished") after the orchestrator had listed
them, relayed by the orchestrator session; the owner reviews the result with the PR. **It was not used in the
record.** `config/test_split_opened.json` has never been written. **The rule.** `check_test_unlock` refuses a record
that does not exist, cannot be read (not a file, not UTF-8, not JSON, not a JSON object) or names no family (its
`hypothesis_family` missing or empty), as it refuses a record of another family: at the same place, after every
earlier refusal, which keep their order and their messages word for word, and before the hash rule; at both stages,
with or without a hypothesis id, before anything is written (`LockedTestSplitError`, "… with the pre-registration
record <path>: it does not exist" / "cannot be read (<the error>)" / "is not a JSON object" / "names no family (its
hypothesis_family is missing or empty), and the single opening is recorded under the family whose document unlocks,
with that family's own record (E-69)"). The record given must exist and name the family the unlocking document
declares. A record that is not UTF-8, whose `UnicodeDecodeError` escaped the unlock until now, is refused as
unreadable. The marker's fields are unchanged; it names the document's family and carries the hash of the family's
own record. **The callers.** The loader's default record is H1's: beside any other family's document it is refused as
another family's, as since E-62, and H1's own document is refused earlier, as decided. Both harnesses, and the CLI
and the H3 campaign through them, take the family map's record for the run's id when none is given:
`config/preregistration.json`, `_h3.json` and `_h4.json` name their families (and the three are refused earlier, as
decided); for an id without a record, `HX` in the tests, the map gives `config/preregistration_hx.json`, which does not
exist, and such a run is now refused before its trial is registered. A call with no `record_path` takes H1's and is
refused as another family's, as before. **The measures**, on main `0b03fe9` in a detached scratch checkout, before
anything was changed: the whole suite, serially, under a probe that wrapped `check_test_unlock` in every module that
holds it, `_record_family` and `record_test_split_opening`, logged and refused nothing (1491 passed, 5 skipped). 152
unlock calls reached the record check: 83 with the record of the document's family (80 passed, 3 refused at Stage 5
by the hash rule; 33 wrote a scratch marker, every one naming `HX`); 57 with another family's (all refused by E-62's
rule, none wrote); 6 with a record that did not exist (5 passed, of which 3 wrote a scratch marker with no record hash
and 2 were harness guards whose write is deferred, whose trials the registry's ceiling then refused; 1 was refused at
Stage 5 by the hash rule's "unreadable"); 6 with a record that names no family (3 passed and wrote a scratch marker
carrying that record's hash; 3 were refused at Stage 5 by the hash rule); none with a record that cannot be read. All
39 markers were scratch files under pytest's temporary directories. The 12 calls of the last two kinds came from five
tests, the prediction: `tests/test_frozen_means_parsed.py::TestTheMarker::test_the_marker_names_the_family_the_document_declares`,
`tests/test_harness_failure_paths.py::TestRefusedRegistrationLeavesNoMarker::test_single_symbol_family_ceiling` and
`::test_symbol_set_duplicate_trial_id_and_ceiling`, `tests/test_splits.py::TestUnlockRule::test_hash_mismatch_raises`
and `TestLoaderLock::test_unlock_without_document_or_with_hash_mismatch_stays_locked`. With the rule in and nothing
moved (`ee45aa1`), the suite failed in exactly those five (1515 passed, 5 failed, 5 skipped). Each moved with its
"Moved at E-69" reason and its name kept (`820911e`): the marker test pins the two refusals, the two ceiling tests
hand over the ceiling copy's own record so that the ceiling is still what refuses, and the hash-rule tests give their
records the document's family. A first run of the probe failed one test through a fault of the probe's own (its
wrapper of `record_test_split_opening` required the marker argument); fixed, the run passed and logged the same 152
calls. `tests/test_unlock_needs_the_familys_record.py` pins the rule (nine kinds of bad record at both stages, with and
without an id, with and without the deferred write, no marker written; before the hash rule; the earlier refusals
first; the loader, both harnesses and a call with no record; the family's own record opening the split once on a
scratch marker that names `HX` and carries its hash; the program's marker absent; 88 / 275), and the five reasons.
`docs/BACKTEST_PROTOCOL.md` §5 has a dated paragraph, and the docstrings of `check_test_unlock`, `OpeningRecord`,
`_record_family`, the module and the single-symbol harness's guard say the rule. Appending this block moves one pin of
the record, E-68's "the block is the record's last" in `tests/test_gate_c_errata.py`, which now pins that the E-68
block ends where it ended, with its "Moved at E-69" reason. **What it leaves open.** The hash rule stays Stage 5's: at
Stage ≤ 4 the family's own record is not asked for a hash, so a record that names the family and has no valid hash,
or another document's hash, still unlocks there, and the marker carries that hash, or none (pinned in
`test_what_the_hash_rule_still_leaves_to_stage_5`). A record is the family's by its `hypothesis_family` alone; its
`document` field is not compared with the document that unlocks. **Nothing above this block changes.** The E-62 block
stays as written; its "A record that is missing or names no family is not refused at Stage ≤ 4" and the protocol's
"a record that is missing or names no family is not" are superseded here. No threshold, kill level, ceiling or count
moved, the test split stays locked, and a fresh registry counts 88 / 275.

**E-70 (2026-11-11).** The kept outputs of the H3 and H4 decision campaigns are deleted, on the owner's word, and the
merged work branches on GitHub with them; this block records it, and nothing above it is edited. **What existed, and
where the records cite it.** Two detached worktrees kept the uncommitted run outputs of the two campaigns:
`.claude/worktrees/h3-decision-run2` (HEAD `5627a20`) and `.claude/worktrees/h4-decision-run1` (HEAD `b67f780`). The
records that say so, each of its date: `docs/decisions/gate_c_h3.md` line 18 (the code row: "a clean detached worktree
(`.claude/worktrees/h3-decision-run2`") and §6 item 4 (lines 201–202: "The 47 run directories (per-bar tables, trades,
fills, `metrics.json`, the compressed audits; 32 GB) stay on the machine under
`.claude/worktrees/h3-decision-run2/artifacts/runs/` and are not committed"); `docs/decisions/gate_c_h4.md` line 18
(the code row, "`.claude/worktrees/h4-decision-run1`") and §6 item 3 (lines 121–123: "The run directory (fills, funding,
decisions, allocations, equity, `metrics.json`, the compressed tables; about 0.1 GB) stays on the machine under
`.claude/worktrees/h4-decision-run1/artifacts/runs/` and is not committed"); `docs/decisions/h4_freeze.md` D5 (lines
351–363: the 47 directories "not committed", and the decision "(i) — keep the `h3-decision-run2` worktree and its
artifacts until the H4 campaign has ended"); `docs/HYPOTHESIS_H4.md` §5, line 589 (the adoption loads the adopted
runs' artifacts from "`.claude/worktrees/h3-decision-run2/artifacts/runs/`, kept on the machine until the H4 campaign
has ended, sheet D5"); and section 8 of this record, its two rows "H3's 47 run directories and outputs" (8.7 GB) and
"H4's run directory and outputs" (219 MB), measured on 2026-11-08. The same paths are written into committed files
that are evidence or rows, and stay as they are: the campaign logs, `gate_stdout.txt` and the orchestrator scripts of
`gate_c_h3_evidence/` and `gate_c_h4_evidence/`, `gate_c_h4_evidence/h4_analysis_h4a-1x.json` (its `artifacts`),
`config/registered_trials_h4_decision_2026-11-04.json` (the H4 row's absolute `artifacts_dir`) and
`docs/HYPOTHESIS_H4_calibration/dry_run_e53.txt` (line 5); the H3 rows name `artifacts/runs/…`, relative. None of these
files is edited: each sentence describes the state of its date. **The owner's word.** On 2026-11-11 the orchestrator
asked the owner «دو پوشهٔ اجرای H3 و H4 (۸٫۹ گیگابایت، غیرقابل بازتولید) برای همیشه حذف شوند؟» ("shall the two run
directories of H3 and H4, 8.9 GB, not reproducible, be deleted for good?"), and the owner answered **«بله، حذف کن»**
("yes, delete"), relayed and recorded by the orchestrator session. **What was deleted, and by whom.** The orchestrator
session removed both worktrees with `git worktree remove --force` on 2026-11-11, and with them their uncommitted
`artifacts/`: 903 files, 9,345,848,617 bytes, under `h3-decision-run2` (the 47 run directories, `experiments_h3/` and
the campaign's logs), and 34 files, 227,736,836 bytes, plus 20 symbolic links (the twenty adopted H3 directories)
under `h4-decision-run1`. E-70 found both paths gone and neither in `git worktree list`. Nothing committed was
touched: the evidence directories of the gate records, the registered-trials files and the tags `h3-frozen` and
`h4-frozen` are as they were. **The manifest.** Before deleting, the orchestrator wrote a manifest of every file:
`docs/decisions/run_directories_deleted_2026-11-11.tsv`, committed unchanged (`a249691`; 957 rows after two header
lines, 155,147 bytes, sha256 `1d57489bb0ded0a43d8657fdf6bd4e1d4f514046ec235e3d22b2544d2f3e04b5`), with each file's
SHA-256, size and path, and each link's target; `tests/test_run_directories_deleted.py` pins it. It preserves names,
sizes and hashes, so a copy that turns up elsewhere can be checked against it; it preserves **no content**. **What this
means from now on.** The raw per-run outputs behind `gate_c_h3.md` and `gate_c_h4.md` no longer exist on the machine:
the per-bar tables, trades, fills, funding, decisions, allocations and equity series, the compressed audit logs, each
run's `metrics.json` and OMS store, and the campaigns' output directories as the runners wrote them. What is committed
is the evidence under `docs/decisions/gate_c_h3_evidence/` and `docs/decisions/gate_c_h4_evidence/` (the E-results,
gate inputs and reports, summaries, registry exports and logs) and the registered rows, with the metrics they carry.
Every number the two gate records state is in those files. What can no longer be re-derived is anything else: a
statistic over a run's hourly series that the evidence does not hold, a bar-by-bar check of a fill, a funding payment,
a halt or a drawdown path, a bootstrap or a regime split recomputed from the series, and a fresh adoption of the
twenty H3 baseline runs. Nor can the directories be produced again: a validation-reading trial under H3 or H4 is
refused since E-60, both families being decided. The paths named in the committed logs, in the H4 row's
`artifacts_dir` and in `h4_analysis_h4a-1x.json` now point to nothing. **The merged branches.** On 2026-11-11 the owner
also deleted, themselves, the 42 merged `origin/claude/*` branches on GitHub with `git push origin --delete`, each an
ancestor of `origin/main`, as the orchestrator reports; section 8's row "28 remain (the orchestrator's tooling cannot
delete remote branches)" stays as written of 2026-11-08 and is superseded for the state of today. When this block was
written, `git ls-remote --heads origin` listed `main` (at `2c8e3d8`, the merge of PR #49), `claude/quality-dependabot`
(the branch of that PR, merged after the deletion) and two `dependabot/github_actions/*` branches. **Left as it is.**
`.claude/skills/running-on-real-data/SKILL.md` (its "Kept decision runs" row, line 34) still names the two directories
as kept; E-70 does not edit the guidance, and `CLAUDE.md` does not name them. **Nothing above this block changes.**
No record, evidence file, row, threshold, ceiling or count moved, the test split stays locked,
and a fresh registry counts 88 / 275.

**E-71 (2026-11-18).** An evaluation of the whole system as it stands, a defect hunt and loss-control work, on the
train split only, on the owner's task prompt of 2026-11-11; this block records what it changed, and nothing above it
is edited. **Why the block is of this date.** The task prompt closed this directory to the task ("**Protected files**
(rule 1 of `CLAUDE.md`) are never edited: the hypothesis documents, every existing file under `config/` and
`docs/decisions/`, and `bos_choch.pine`. New work goes into new files."), so the record of E-71 was kept outside it:
`docs/E71_REPORT.md` (whose departure 8 and whose section 10, item 6, say that no block was appended),
`docs/BACKTEST_PROTOCOL.md` §13, `docs/RISK_POLICY.md` §2 and `docs/e71/defects/README.md`. On 2026-11-18 the task
session asked the owner «بلوک E-71 به سند اضافه شود؟» ("shall the E-71 block be added to the record?"), having said
that this needs the limit lifted for this one file and for an appended block only, and the owner answered
**«اضافه کن»** ("add it"), to the task session directly. **What E-71 was.** `docs/E71_PROTOCOL.md` and six addenda
under `docs/e71/` fixed the questions, the coins, the windows, the acceptance rule and the holdout before the runs
they govern; `docs/E71_REPORT.md` is the report (sections 1 to 11 of 2026-11-13, addenda in sections 12 to 20).
1,672 runs were made, every one on the train split (exploration 2020-02-01 → 2023-01-31; a holdout, 2023-02-01 →
2024-01-31, opened once), from clean detached checkouts, into a scratch registry and a scratch artifacts directory.
No validation or test bar was read, `--unlock-test` was never passed, no validation-reading trial was registered and
nothing was added to `config/registered_trials_*.json`. **What it found, as description and nothing more.** On nine
coins chosen by a rule that reads no price, no strategy has a pooled Sharpe ratio that can be told from zero; the two
BOS/CHoCH variants are at −0.40 and −0.39 on the exploration window and at −1.22 and −1.64 on the holdout. Of 18
loss-control candidates (46 variants, every one counted) none passes the acceptance rule fixed beforehand. No verdict
of this record moves: H1, H3 and H4 stay FAIL, H2 withdrawn and H5 closed, and nothing is proposed for adoption or
for a validation read. Section 7 says what would reopen the search, and E-71 is not that. **What changed in the code
by default.** Ten defects were proven, each by a test that failed on `c61f549`. Five cannot move a recorded number
and were fixed on 2026-11-12 (`fa37747`, recorded in `e83d1f8`; the table is `docs/BACKTEST_PROTOCOL.md` §13): the
single-symbol harness charges a settlement that falls inside a kline gap (S8); an error while a run is set up, after
its trial is registered, completes the row `failed` instead of leaving it `running` (S12); the single-symbol command
gives the harness the registry it loaded, so a coin outside `config/symbol_registry.csv` no longer has every order
rejected in a run that ends `completed` and flat (S13); a single-symbol window outside the symbol's listing ends in
one `error:` line and exit 2 instead of a traceback; and the risk engine refuses an opening intent whose order type
is not `market`, `order_type_not_executed` (S18). **What changed only for a risk file that asks for it.** The other
five could move a recorded number or are a rule of the risk policy, so none was fixed by default; each was put to the
owner with its reproducer and its measured effect. For four the owner chose **«رفع انتخابی»** ("the opt-in fix"): an
optional boolean of the risk file, which no risk file a recorded run reads sets and which appears in no policy
snapshot, `config.json` or audit line unless it is set. `leverage_counts_same_close_orders` (S3, 2026-11-16):
`max_leverage` counts the opening orders already approved at the same close, and a reversal's opening leg is not
charged for the position its own closing leg closes. `flatten_until_flat` (S4, 2026-11-17): a risk flatten whose
order did not fill is asked for again while its breach holds. `volatility_state_from_warmup` (S2, 2026-11-17): the
warm-up bars feed the abnormal-volatility state, so the limit can act in a run's first 744 in-window bars.
`exits_decided_after_exception` (S14, 2026-11-18): a reduce-only exit that arrives after an exception of its close
is decided by `docs/RISK_POLICY.md` §4 instead of being rejected with every other intent of that close. As every
recorded configuration stands the four behaviours are what they were, and their proofs in
`tests/test_e71_defects.py` are still `xfail(strict=True)`. **What is kept.** Two things were put to the owner and
kept as they are, each with **«نگه دار»** ("keep it"): the permanent drawdown halt of `config/risk/phase1.yaml`
(2026-11-17), and the fifth defect, that a reduce-only exit above the participation cap fills in full and is logged
as cut (S1, 2026-11-18; no money is involved, and `docs/BACKTEST_PROTOCOL.md` §2 now states it). **Files added under
`config/`.** Four, each a new file with its own hash and none read by a recorded run:
`config/risk/e71_signal_level.yaml`, `config/risk/e71_h3_signal_level.yaml`,
`config/execution/e71_signal_level.yaml` and `config/risk/e71_signal_level_same_close.yaml` (a measuring twin, the one
risk file that sets an opt-in key). No existing file under `config/` or `docs/decisions/` was edited before this
block, and nothing was deleted. **The checks that nothing recorded moved.** Ninety-seven runs made again from a fresh
checkout at `80d663e` are identical to their originals file by file, and after each of the four opt-in rules twelve
runs were made again from a checkout that holds the rule: 12 of 12 identical each time
(`docs/e71/evidence/rerun/`). In all five checks the two reruns that repeat a committed row
(`e46-calibration-rank_carry-burnin-2020H2-h3limits` and `e51-rank_momentum-burnin`) equal that row in its four
input hashes and every metric it holds. The suite went from 1534 passed, 5 skipped on `c61f549` to 1893 passed, 5
skipped, 6 xfailed on `1867f8e`, the tip before this block; the six are the proofs of S1, S2, S3 (two), S4 and S14.
**A slip of the task, recorded.** Laying S14 out for the owner, the session said that 57 of the 275 committed trial
rows carry no rejection counts. It had read a row's `metrics` field and not `metrics_json`, where the decision rows
keep theirs; the count is 10. The owner had chosen on the wrong figure and, shown the right one, answered
**«بماند»** ("let it stay") (`docs/E71_REPORT.md` sections 17 and 18). **What it leaves open.** The four defaults
above. The three strategies of the closed family H5 were not run (the guard refuses them), and volatility scaling
or a band on `tsm_12_1` was left out as H5 in substance. E-71's rows under the id `H1` on coins other than BTCUSDT
exist in the scratch registry and in the evidence export only. Two observations on the train split (both BOS/CHoCH
variants do better when acted on late; volatility-scaled sizing kept its sign on the holdout, on a rule that lost
there with and without it) are observations among many and not hypotheses. The scratch data (`artifacts/e71/`,
4.1 GB, and `state/e71/` in the task's worktree) is uncommitted and kept. The branch `claude/e71-system-evaluation`
is not pushed; a PR and its merge are the owner's. Appending this block moves one pin of the record, E-70's "the
block is the record's last" in `tests/test_run_directories_deleted.py`, which now pins that the E-70 block ends
where it ended, with its "Moved at E-71" reason; `tests/test_e71_closing_record.py` pins this block. **Nothing above
this block changes.** No record, evidence file, row, threshold, ceiling or count moved, the test split stays locked,
and a fresh registry counts 88 / 275.

**E-71 (2026-11-19).** What became of E-71 after its block of 2026-11-18, recorded on the owner's word; nothing above
this block is edited. **What that block says, and what is so now.** It says "The branch `claude/e71-system-evaluation`
is not pushed; a PR and its merge are the owner's" and "The scratch data (`artifacts/e71/`, 4.1 GB, and `state/e71/`
in the task's worktree) is uncommitted and kept". Both were so on its date. Since then the branch was pushed and
merged, and the scratch data was deleted, each on the owner's word. On 2026-11-19 the task session asked the owner
«بلوک پایانی E-71 به سند بسته شدن برنامه اضافه شود؟» ("shall the closing block of E-71 be added to the closing record
of the program?"), having said that the file is protected, that the block would be appended and that the text above
it would not be touched, and the owner answered **«اضافه کن»** ("add it"), to the task session directly. **The pushes
and the merges.** The task prompt said "No push, no PR, no merge", and `CLAUDE.md` says that a task session never
pushes and never opens a PR. Three times, asked by name, the owner answered **«push و PR»** ("push and a PR"); each
time the task session pushed its branch and opened the PR, and the owner merged it on GitHub, all three on
2026-11-18: PR #53 (the 69 commits to `0acea2c`), merged as `67f2132`; PR #54 (`E-71 (70)` and `(71)`: the guidance,
and the record of the first merge), merged as `4a82504`; PR #55 (`E-71 (72)` to `(74)`: the record of the scratch data
and of its deletion), merged as `a0c8bd0`. The task session merged nothing. A general permission the owner gave
(«اجازه کارایی که میخوای رو بهت میدم», "I give you permission for the things you want to do") was used for local work
only and was not taken as leave to push, to merge or to delete. The orchestrator's independent verification
(`CLAUDE.md`, "How work flows") was made for none of the three PRs, and the body of each says so. **GitHub's CI did
not run.** Since 2026-11-16 at the latest no GitHub Actions job of the repository starts: the runs of the three PRs
and of main after each merge, like the scheduled dependency audit of 2026-11-16, ended `failure` in two seconds with
no step, each annotated "The job was not started because recent account payments have failed or your spending limit
needs to be increased". The last run with steps is main's of 2026-11-11, on `c61f549`. The red mark on main is this
and not a failed check. Told so, the owner wrote «من نمیتونم مشکل پرداخت رو حل کنم پس روش وای نسا و ادامه بده» ("I
cannot solve the payment problem, so do not wait on it and continue"). In the CI's place its four checks were run by
the task session from a clean detached checkout, which holds the committed files and nothing else: of main `67f2132`
(1898 passed, 5 skipped, 6 xfailed) and of `da70f57`, whose tree is the tree of main `a0c8bd0` (1904 passed, 5
skipped, 6 xfailed), with `ruff check`, the format check and `mypy` clean both times. That is not the CI (the Mac's
shared environment and not one built from the lock, three workers, macOS), and it is the task session's own check.
`CLAUDE.md` and the `verifying-a-change` skill now say that the CI does not run and how to verify meanwhile. **The
probe tags.** The two probe commits, which are on no branch, carry the tags `e71-probe-s2` (at `f6b70a7`) and
`e71-probe-s3` (at `3381399`). They were pushed on 2026-11-18 on the owner's **«انجام بده این دو کار رو هم»** ("do
these two things too"), and the remote lists them beside `h3-frozen` and `h4-frozen`. **The scratch data is
deleted.** That sentence did not say what to do with the scratch data, so the session deleted nothing and asked
«داده موقت E-71 (۴٫۱ گیگابایت) برای همیشه حذف شود؟» ("shall the scratch data of E-71 (4.1 GB) be deleted for good?"),
saying what would go and that it cannot be undone short of making the runs again; the owner answered
**«بله، حذف کن»** ("yes, delete"). First a committed command (`scripts/experiments/e71_scratch_manifest.py`) wrote
`docs/e71/evidence/scratch_deleted/`, and that was committed: a manifest of every file (35,780 files, 4,376,111,773
bytes, 1,672 run directories; the SHA-256, size and path of each and, for each of the 11,100 gzip files, the SHA-256
of its content; the manifest's own SHA-256 is `be5b60f5a7803900c090c2637199559f914f8a126bac0d43b8cf04182fe288b3`), the
88 rows of the scratch registry that no earlier export held, and the 264 later lines of the launcher's log. Then, on
2026-11-18, `artifacts/e71/` and `state/e71/` of the task's worktree were removed. No committed file was deleted, and
the evidence under `docs/e71/evidence/` was not touched. **How this differs from the deletion of E-70.** The run
directories of H3 and H4 cannot be made again, because a validation-reading trial under a decided family is refused.
E-71's runs can: every one is on the train split, under an id the guards admit, from a committed manifest, in about
twenty machine hours on the owner's Mac. What is gone is the means to recompute E-71's committed evidence without
making those runs; a run made again is compared with its original by the manifest's content hashes. All 1,672 rows of
the deleted registry were completed runs on the train split with `reads_validation` 0, and E-71's rows under the id
`H1` on coins other than BTCUSDT now exist in the committed exports only. **What it changed in the code.** One module
and its command (`cts/research/e71_scratch.py`), which read and never delete. No file that a run executes changed
after the block of 2026-11-18. The suite went from 1893 passed, 5 skipped, 6 xfailed on `1867f8e` to 1904 passed, 5
skipped, 6 xfailed on `da70f57` (the 4 tests of that block, 1 of the tags' record and 6 of the scratch record); the
six expected failures are the same six proofs. **What it leaves open.** GitHub's CI, until the account's billing is
settled. The orchestrator's verification of E-71's three PRs. The task's worktree and its merged branch, local and
remote, are not removed. Everything else the block of 2026-11-18 left open stays as that block says. The record of
all this, with its checks, is `docs/E71_REPORT.md` sections 23 to 26. Appending this block moves one pin of the
record, "the block is the record's last" in `tests/test_e71_closing_record.py`, which now pins that the block of
2026-11-18 ends where it ended, with its "Moved at E-71 (2026-11-19)" reason;
`tests/test_e71_closing_record_after.py` pins this block. **Nothing above this block changes.** No record, evidence
file, row, threshold, ceiling or count moved, the test split stays locked, and a fresh registry counts 88 / 275.

**E-72 (2026-11-21).** The data after the test split are protected in code: a window that ends after the test split's
end is refused at every entry point, under every family and id. **What was open, and since when.** The test split ends
at 2026-10-15T23:59:59.999Z (`config/splits.json`), and a window after it overlaps no split. A harness recorded such a
window as split `none` with `reads_validation` false, so rule R1 did not count it; the loader's lock asked the unlock
rule only of a span that touches the test split, so it did not see it; and the family guards admitted it as they
admit every train-only trial, under an id with no document and under the decided ids H1, H3 and H4 alike (only H2 and
H5 refused it, by their documents' status). That was so since the splits were fixed, and it mattered since 2026-10-18,
when the union's 1 h backfill took the daily files of 2026-10-01 to 10-17, so that the store holds the bars of
2026-10-16 and 10-17, read by no strategy; `docs/DATA_NOTES.md` §5 lists a re-run of the 2026-10 backfill that would
fetch 2026-10-16 to 10-31. Nothing used the path: every row of a fresh registry ends before 2025-06-01. **Who found
it.** The proposal session, in `docs/decisions/h7_proposal.md` (2026-11-20, §1 items 6 and 7), which recommended the
guard whatever the answer to its item 1 (§5.1 item 1, §8 item 2); `tests/test_h7_proposal.py` pinned the gap as open.
**The owner's word.** On 2026-11-20 the owner answered the proposal's item 1 ("Open H7 at all?") with **«نه، توقف»**
("no, stop"), recorded at the end of the proposal. The orchestrator session then asked **«نگهبان داده‌های بعد از ۱۵
اکتبر ۲۰۲۶ ساخته شود؟»** ("shall the guard on data after 2026-10-15 be built?"), and on 2026-11-21 (UTC, about
03:15) the owner answered **«بله، بساز»** ("yes, build it"); relayed and recorded by the orchestrator session, which
numbered the task E-72. **The rule.** A window that ends after the test split's end is refused
(`ForwardDataError`, a `LockedTestSplitError`, its message naming the window and the boundary and ending "… a family
that wants forward data needs its own task to declare a forward window in its document, with a parser rule and its
count under rule R1"). The boundary is read from `config/splits.json` at every check
(`cts/backtest/splits.py::forward_boundary_ms`, `require_before_forward`) and is written nowhere in the code; the
splits a caller was given, a test's or the command line's `--splits`, do not move it. A window that ends at the
boundary itself passes. **Where it holds.** The loader (`SilverStore.require_unlocked`, through which every read of
klines, mark klines and funding and the symbol-set loader pass) refuses it after the lock's own checks; a window that
also touches the test split runs every check of the unlock first, so each of its refusals reads as it did, but writes
no marker. Both harnesses refuse a run whose window, or whose data's last bar, reaches past the boundary
(`_guard_forward`, after `_guard_family` and `_guard_test_split` and before the trial is registered: no row, no
marker). `python -m cts.backtest` refuses it once every other input has been read and before the store, the trial
registry or any data file is opened: exit 3, one line `refused: the window … ends after the test split's end (…,
config/splits.json): …`. `scripts/backfill.py` refuses a month whose last day is after the boundary before anything is
fetched, for every symbol and dataset (`refuse_forward_months`; the command exits 3 with one line `refused: the
backfill month …`): the 2026-10 monthly files, which hold 2026-10-16 to 10-31, the default `--end` (the current month)
and the re-run that `docs/DATA_NOTES.md` §5 lists are refused, and the last month a backfill may name is 2026-09.
`cts/data/binance_vision.py::download` refuses any single file whose period ends after the boundary, before it is
fetched, read from the cache or recorded in the manifest. **The exception the proposal named is not built.** Its §5.1
item 1 allowed a window "unless a frozen, undecided document governs it and declares a forward window that starts at
or after its freeze". H7 was not opened, and no document format declares a forward window (the §8.1 parser has no
such field), so the guard admits no window after the boundary under any id, a frozen undecided document unlocking the
test split included. A family that wants forward data needs its own task to add that declaration, its parser rule and
its count under rule R1, and the proposal's §3.2 rule binds until then. **The measures**, on `2cfdb31` before anything
was changed: the whole suite with three workers under a probe that wrapped `SilverStore.require_unlocked`, both
harnesses' `_guard_test_split` (the run's window and its data's last bar) and `cts.data.binance_vision.download`,
logged and refused nothing (1935 passed, 5 skipped, 6 xfailed; a first run failed one docstring test through the
probe's own wrapper, which had lost the docstring, and was run again with it kept). Nine loader calls in two tests and
two harness runs in one reached past the boundary; no symbol-set run, no run whose data alone did, and no download.
The prediction was two tests: `tests/test_h7_proposal.py::TestTheForwardGap::test_the_lock_sees_it_only_when_the_span_reaches_back_into_the_test_split`
and `tests/test_harness_failure_paths.py::TestRefusedRegistrationLeavesNoMarker::test_run_from_store_whose_warmup_alone_reads_the_test_split`.
With the rule in and nothing moved (`ffff675`), the suite failed in exactly those two (1958 passed, 2 failed, 5
skipped, 6 xfailed). Each moved with its "Moved at E-72" reason and its name kept (`80da24b`): the first pins that the
loader refuses both forward windows and that the lock's refusal comes first for a span that reaches back into the
test split, the second that the warm-up-only run is refused by the loader and by the harness, with no row and no
marker. `tests/test_forward_data_guard.py` pins the rule at every entry point (the boundary and its source; the
loader, refusing before any file is touched and writing no marker; both harnesses under `HY`, H1, H3, H4, H7 and
H7-dev, H2 and H5 refusing first by their documents, the test family's frozen document admitting nothing; the command
line's exit 3, its line, nothing written and `--splits` not moving the boundary; the backfill's months, its exit 3,
no fetch and `download`; 88 / 275 with every committed row admitted) and the two reasons. `docs/BACKTEST_PROTOCOL.md`
§5 and `docs/DATA_NOTES.md` §5 have added sentences, and the proposal a dated block of its own at its end. Appending
this block moves one pin of the record, "the block is the record's last" of the E-71 block of 2026-11-19 in
`tests/test_e71_closing_record_after.py`, which now pins that the block ends where it ended, with its "Moved at E-72"
reason. **What it leaves open.** The store's bars of 2026-10-16 and 10-17 stay where they are, and the quality report
that counted them stays as committed (`docs/DATA_NOTES.md` §8); the loader now refuses them. The 2026-10 funding of
2026-10-01 to 10-15, which `docs/DATA_NOTES.md` §5 wanted before the test split is opened at Stage 5, exists on
Vision only in the monthly file that also holds 2026-10-16 to 10-31, so the backfill cannot fetch it: a task that
needs it decides how. Code that reads the store's files without the loader is not guarded:
`scripts/funding_intervals.py` and `scripts/aggregate_quality_report.py` read silver Parquet directly, and the listing
and `exchangeInfo` fetches (`scripts/build_symbol_registry.py`, `cts/data/vision_listing.py`,
`cts/data/exchange_info.py`) are no dated window; the proposal's §3.2 rule (no listing or `exchangeInfo` snapshot, no
statistic on a bar after 2026-10-15) still binds them. Within each entry point every earlier refusal keeps its words
and its place; across them the loader is reached first, so a forward window under H2 through `run_from_store` or the
command line is now refused as forward data and no longer as withdrawn. The harnesses' deferred opening, by a store's
read whose warm-up alone touched the test split, has no window left to serve; its code is kept. **Nothing above this
block changes.** No record, evidence file, row, threshold, kill level, ceiling or count moved, the test split stays
locked, and a fresh registry counts 88 / 275.

**E-73 (2026-11-21).** The forward-data guard of E-72 now also holds at the code that reads the store's files without
the loader. **What was open, since when and who found it.** The E-72 block above left it open on 2026-11-21: "Code
that reads the store's files without the loader is not guarded", naming `scripts/funding_intervals.py` and
`scripts/aggregate_quality_report.py`. The owner merged PR #57 at 10:51:10 UTC on 2026-11-21 (main `fbb3aea`); the
orchestrator session then proposed this task, to close that gap by refusing more and never less, as a proposal card
in the app, and the owner started it from that card (the task session was created at 11:00:34 UTC on 2026-11-21).
The owner wrote no words for this task: starting it from the card is the owner's act, and «بله، بساز» ("yes, build
it") was the owner's word for E-72's guard, not for this task. The orchestrator session assigned the number E-73. A
search of `cts/` and `scripts/` for every direct read of a store file found two more readers: `cts/data/universe_screen.py`
and `cts.backtest.harness.data_manifest_hash`. **Each reader is decided.** The universe screen reads `klines/1d` silver
itself, and its window is a parameter: an end month of 2026-10 or later listed and read the month files that hold bars
after 2026-10-15, and its `ScreenError` saw only bars past the window it was given. Now the window
(`symbol_measures`), the end month (`daily_silver_paths`) and a read's end (`load_daily_quote_volume`) are refused
before any file is listed or read, and `scripts/build_universe_screen.py` exits 3 with one line `refused: …` before
the universe file is read; the last end month a screen may name is 2026-09, and the committed screen's window ends
in 2025-05. `scripts/funding_intervals.py` reads every silver funding month of a symbol: a month whose last day is
after the boundary is refused by its directory's name, for every symbol before any file is read, and the command
exits 3 and writes nothing. The committed `docs/funding_intervals.json` (2026-10-18) ends every symbol on or before
2026-09-30, so the refusal changes nothing it records. `scripts/aggregate_quality_report.py` reads each dataset's
first and last bar from silver and sums the backfill reports' month statistics: a month past the boundary that a
report or the set report names, or whose silver or bronze directory exists, is refused by its name before any silver
file is read, and the command exits 3 and writes nothing. The committed `docs/data_quality_report_universe.json`
(2026-10-18) was built from a backfill that reached 2026-10 and counts the store's bars of 2026-10-16 and 10-17
(`docs/DATA_NOTES.md` §8), so a re-run of it is refused; **the committed file is not touched and no statistic in it
changes.** A reader that counted up to the boundary and dropped the later days would change those statistics, so it
is not built: that is the owner's call. `data_manifest_hash` hashes silver month files' bytes: a window past the
boundary is refused before any file is opened, and every caller reaches it after the loader has admitted the same
window, so no admitted run meets this refusal. The rest are stated and pinned as they are: the loader's own
`SilverStore.scan` is reached only by `klines` and `funding`, after their guard; `read_zip_csv` reads only the ZIPs
that `download` (E-72) fetched or verified, in `scripts/backfill.py` after its months are refused. Every refusal is
`ForwardDataError` through `require_before_forward`, with E-72's words, and every earlier refusal keeps its words and
its place. **The measures**, on `fbb3aea` before anything was changed: the whole suite with three workers under a
probe that wrapped the six readers' functions, logged and refused nothing (1965 passed, 5 skipped, 6 xfailed; the
wrappers made 98 calls on the readers' own tests). One call would have been refused, and the prediction was one test:
`tests/test_universe_screen.py::TestMeasure::test_guards`, which read with an end of the year 2286. With the rule in
and nothing moved (`3486b49`), the suite failed in exactly that one (1983 passed, 1 failed, 5 skipped, 6 xfailed). It
moved with its "Moved at E-73" reason and its name kept (`6586623`): it pins the same "not 1d" refusal with an end
inside the file's month. `tests/test_direct_readers_forward_guard.py` pins each reader's refusal, its message, that
nothing is read or written before it, the commands' exit 3 and their one line, that the committed facts end before
the boundary and that the committed report is refused as a set report and still counts the two days, and an
inventory of every module of `cts/` and `scripts/` that reads the store's files without the loader's window: a new
one fails it until it is decided. `docs/BACKTEST_PROTOCOL.md` §5 and `docs/DATA_NOTES.md` §5, §7, §8 and §9 have
added sentences. Appending this block moves no pin above it; the E-72 test's "the block is the record's last" still
passed, because every block ends with the same sentence, and was no longer true, so it now pins that the E-72 block
ends where it ended, with its "Moved at E-73" reason, and its block reader stops at this block. **What it leaves
open.** The universe screen does not ask the test-split lock: a window that ends in 2025-06 to 2026-09 reads bars of
the test split without an unlock. No committed screen did (its window ends in 2025-05), and closing it is a task of its
own. An admitted window that ends in 2026-10, on or before the boundary, still hashes the whole 2026-10 month file,
whose bytes include the bars of 2026-10-16 and 10-17; no bar's value enters any result through it, the test split is
locked, and changing it would move a recorded hash. The listing and `exchangeInfo` fetches are no dated window, and
the proposal's §3.2 rule still binds them. **Nothing above this block changes.** No record, evidence file, row,
threshold, kill level, ceiling or count moved, the test split stays locked, and a fresh registry counts 88 / 275.

**E-74 (2026-11-21).** The universe screen now asks the test-split lock. **What was open, since when and who found
it.** The E-73 block above left it open on 2026-11-21: "The universe screen does not ask the test-split lock".
`cts/data/universe_screen.py` reads `klines/1d` silver itself, without the loader, and its window is a parameter; since
E-73 it refused only a window that ends after the test split's end, so a window that ended in 2025-06 to 2026-09 read
test-split daily bars without an unlock, and the module's sentence that it asserts the screen never reads the test
split was not enforced. The screen selects the symbols strategies trade, so such a read is look-ahead into the test
split. **How the task started.** After PR #58 (E-73) was opened, the orchestrator session proposed this task as a
proposal card in the app, and the owner started it from that card (the task session was created at 15:47:59 UTC on
2026-11-21). The owner wrote no words for this task: starting it from the card is the owner's act. «بله، بساز» ("yes,
build it") was the owner's word for E-72's guard, and «push و PR» ("push and PR") and «بله، برسان» ("yes, bring it
over") were about E-73's branch and the main checkout, not about this task. The orchestrator session assigned the
number E-74. The owner merged PR #58 at 15:59:43 UTC as main `8965767`, whose tree is the task's base `82d77b7` byte
for byte. **The rule.** A screen window (`symbol_measures`), an end month (`daily_silver_paths`) or a read's end
(`load_daily_quote_volume`) that touches the test split of the committed `config/splits.json` is refused with
`LockedTestSplitError` before any file is listed or read, by the loader's rule: `require_outside_test_split` asks
`check_test_unlock` with no unlock and no marker, so the lock refuses it every time, and a lock that admitted the
screen would be refused all the same. The refusal names the span, the test split and the reason, and quotes the lock's
own words. `scripts/build_universe_screen.py` refuses such a window before the universe file is read and exits 3 with
one line `refused: …`; the last end month a screen may name is 2025-05, its default. The screen has no unlock and the
command no `--unlock-test`: a screen is not a trial, and the single opening belongs to a registered trial of a frozen,
undecided family. Every earlier refusal keeps its words and its place: the parameters' own, then E-73's forward
refusal, which a window past the boundary meets first, then the lock, then the screen's refusals after a read. **The
committed screen did not read the test split.** `config/universe_screen.json`, in both of its committed versions
(`6b73916` and `0856657`, 2026-10-18), has the window 2020-02 → 2025-05, its last month-end list is 2025-05 and its last first day in the daily top
is 2025-05-19, and its daily backfill ran to 2025-05 (`docs/DATA_NOTES.md` Part II); the screen's `ScreenError`
refused any bar past the window it was given. No erratum is needed. **Each direct reader is decided for the test
split.** The seven modules of E-73's inventory: the loader is the lock itself; the universe screen is closed here;
`scripts/backfill.py` and `cts.data.binance_vision` are the ingestion, and `scripts/funding_intervals.py` and
`scripts/aggregate_quality_report.py` write data facts, and these four read every month by recorded design: E-42 was
"data only: no strategy, no backtest, nothing read from the validation or test split by any strategy code"
(`docs/DATA_NOTES.md` Part II, with the union's backfill to 2026-10 and the facts of §8 and §9), and
`docs/decisions/h7_proposal.md` §3.1 records that the test split was touched by the ingestion and its committed quality
counts and funding-interval facts, and read by no strategy. No module of `cts/` or `scripts/` reads what those two
scripts write, so they are no strategy input, and they stay as they are. `data_manifest_hash` hashes silver files'
bytes, and both of its callers reach the loader's lock over the same window first; the test split starts on a month, so
a window the lock admits without an unlock hashes no test-split month. **The measures**, on `82d77b7` before anything
was changed: the whole suite with three workers under a probe that wrapped `require_before_forward` in the screen
module and the command and logged, refusing nothing, every call that passed it with a span touching the test split
(1988 passed, 5 skipped, 6 xfailed). It logged 6 calls in 4 tests, all of
`tests/test_direct_readers_forward_guard.py::TestTheUniverseScreen`, the 4 predicted before it ran. With the rule in and
nothing moved (`9ceb0a8`), the suite failed in those 4 and in a fifth that a probe of calls could not see:
`tests/test_decided_families.py::TestWhatDoesNotPassThroughTheLock::test_the_lock_is_reached_from_the_registering_paths_only`,
a static pin of the modules that name a guard, which the screen now does (5 failed, 2001 passed, 5 skipped, 6 xfailed).
A search of every test that reads source and names `check_test_unlock` or the screen's files found no other. The five
moved with their "Moved at E-74" reasons and their names kept (`b2b9dd5`). `tests/test_universe_screen_test_split_lock.py`
pins the lock at each entry point and at the command, the forward refusal first, that the lock is asked and fails
closed, that no marker is written, that the command has no `--unlock-test`, the committed screen's window, and each
reader's decision. `docs/BACKTEST_PROTOCOL.md` §5 and `docs/DATA_NOTES.md` §7 have added sentences. Appending this
block moves no pin above it; the E-73 test's "the block is the record's last" still passed, because every block ends
with the same sentence, and was no longer true, so it now pins that the E-73 block ends where it ended, with its
"Moved at E-74" reason, and its block reader stops at this block. **What it leaves open.** The lock's words that the
screen quotes end "pass --unlock-test (unlock_test=True) deliberately", which the screen's own words before them say it
does not have; an unlock for a screen is not built, and would be the owner's call. The ingestion and the two data-fact
scripts still read test-split months by design, and a re-run of them would read them again. **Nothing above this block
changes.** No record, evidence file, row, threshold, kill level, ceiling or count moved, the test split stays locked,
and a fresh registry counts 88 / 275.

**E-75 (2026-11-25).** The family search reopens for H7 alone, on forward data, and for the first time the program
admits something an earlier guard refused: a window after the test split's end, under a frozen document that declares
it. **What was open, and since when.** E-72's block above said of the guard it built that "A family that wants forward
data needs its own task to add that declaration, its parser rule and its count under rule R1" (2026-11-21), and
`docs/decisions/h7_proposal.md` §5.1 item 1 had named that exception on 2026-11-20: "unless a frozen, undecided
document governs it and declares a forward window that starts at or after its freeze". **The owner's words.** On
2026-11-25 (UTC), to the orchestrator session, which relayed and recorded them: asked whether the system had reached
the maturity for trading, and told no (no family passed, the test split was never opened, there is no exchange client
or order path), the owner wrote **«یکاری کن که اوکی بشه»** ("do something so that it becomes OK"); told that no change
can make a failed strategy pass, that the only honest route is the H7 proposal, and that opening H7 needs an exception
to E-72's guard for H7's frozen document only, the owner answered **«H7 را باز کن»** ("open H7"), item 1 of the
proposal's §8, which the owner had answered «نه، توقف» ("no, stop") on 2026-11-20; then, to items 3 to 6, each the
proposal's recommendation: **«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)"), **«ضد نوسان،
β-خنثی (پیشنهادی)»** ("against volatility, β-neutral (recommended)"), **«پنجره‌ی ۳٫۵ ساله (پیشنهادی)»** ("the 3.5-year
window (recommended)") and **«معامله‌ی کوچک بعد از R24 (پیشنهادی)»** ("small trading after R24 (recommended)"). The
questions, the answers and what each means are recorded in the proposal's block of 2026-11-25, which is appended
after its blocks of 2026-11-20 and 2026-11-21 and changes nothing above it. The orchestrator session started this task
on those answers and assigned the number E-75; the owner wrote nothing else for it. **The search reopens under §7's
rule, for H7 only.** A new proposal (`docs/decisions/h7_proposal.md`, for the owner's decision on 2026-11-20), `N`
resumed at 88, every record disclosed (the proposal's §6, and H7's document when it is written), and data the earlier
survey did not have: the data after 2026-10-15, which nobody has read. H1 to H5 stay as recorded: H1, H3 and H4 FAIL,
H2 withdrawn, H5 closed, and every guard on their ids refuses as before. No other family is opened. H7 has no document,
record or trial yet: rule R1's count stays 88, a fresh registry counts 88 / 275, and the test split stays locked.
**The declaration and its parser rule.** A §8.1 block may declare `forward_window` with a quoted `start` and `end`
written as `format_utc` writes a timestamp (`cts/validation/hypothesis_doc.py::ForwardWindow`): exactly those two
keys; `start` a 00:00 UTC strictly after the test split's end, read from `config/splits.json` at each parse; `end` the
last millisecond of a UTC day, after `start`; and, once the document is frozen, `start` not before its
`registered_utc`, so that nothing the window holds can have been seen when the configuration was frozen. A draft may
declare one and admits nothing. A declaration that breaks the rule makes the whole §8.1 block unparseable, so the
document gets no ceiling, no validation read, no unlock and no forward read: it fails closed, and a key that is
present is never ignored. A block without the key parses exactly as before: the five hypothesis documents parse to
the same fields, byte for byte in their `repr`, as at the base `42660b6`. The parser hands its reading down to
`cts/backtest/splits.py` as it hands its check (`install_forward_window_reader`); without it nothing is admitted.
**The one admission.** `require_before_forward` admits a span past the test split's end only for a caller that names
the trial it reads for (`ForwardTrial`: the two harnesses' `_guard_forward`, `python -m cts.backtest`, and the loader
and `data_manifest_hash` inside a harness's run from a store, which declares its trial around the loading of its data,
`declare_forward_trial`), and only when all of these hold: the trial's governing document would admit a validation
read under its id (frozen, not withdrawn or closed, undecided, declaring the id's family, and parsed: the refusals of
E-47 to E-62, asked through `guard_family_may_register`); it declares a forward window; the trial runs under the
family's own id (`H7`, not `H7-dev`: the registry counts a ceiling per id, and the `-dev` ids are the train-only
development lane); its window lies inside the forward window; and everything it reads, warm-up included, lies after
the test split's end and not after its window (the harnesses check the window, the data's last bar and the whole data;
the command checks the window and the window with its `--warmup-bars`; the loader checks each read). Every other case
is refused with E-72's words, word for word and in its place. A declared forward window that does not admit a trial
refuses with its own words, naming the window and the reason, ending "(E-75; …)"; no document declares one, so no
such refusal can happen today. **The count.** Such a trial is registered before it runs, with the counting flag
`reads_validation` set and the split `forward`, so `count_all()`, rule R1's `N`, counts it as a validation read and the
family's ceiling bounds it; a refused trial leaves no row. **What stays refused.** `scripts/backfill.py`,
`cts.data.binance_vision.download`, the universe screen, `scripts/funding_intervals.py` and
`scripts/aggregate_quality_report.py` name no trial and refuse a forward span as before, whatever is declared around
them: forward ingestion is a later task (the proposal's §5.1 item 4). `data_manifest_hash`, one of E-73's direct
readers, admits only inside a harness's run from a store, under the trial the loader admitted, for the same window
(E-74 decided it as reached only after the loader's lock admitted that window); outside such a run it is refused as
before, and E-73's pins of it are unchanged. The test-split lock does not change: item 3 is forward only, with no
unlock. **The first admission.** Every guard change before this one only refused more ("refuse more, never less").
This rule admits what E-72's guard refused, on the owner's **«H7 را باز کن»** ("open H7") and **«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only
(recommended)"), and it admits only under a frozen document that declares a forward window. None exists until H7's
freeze, so today it admits nothing: no document in the repository declares one, and every id, H1 to H7 and their
`-dev` ids, is refused with E-72's words. **The measures.** A logging probe that refused nothing wrapped
`require_before_forward` at every module that imports it and the §8.1 parser, and ran the whole suite on a clean
checkout of the base `42660b6` (three workers: 2010 passed, 5 skipped, 6 xfailed). It logged 78 calls past the boundary
in 33 tests of five files, every one a refusal that a test pins, none under a document that declares a forward
window (39 under no document the caller held, 39 under one that declares none), and no parsed block with the key. The
prediction, written before it ran, was that the rule changes no existing outcome: no runtime failure, and no
source-reading pin if the call sites the pins read (`data_manifest_hash(store, …)`, `store.require_unlocked(…)`, the
loader's two scans, the guards' callers, `splits.py`'s imports) stay as they are. With the rule in and nothing moved
(`df5e264`), the suite gave 2052 passed, 5 skipped, 6 xfailed, exit 0: the base's 2010 and the 42
new tests, none failing. **Moved pins.** None for the rule. The pins whose words said H7 was not opened
are reworded with their reasons (`660325a`): the ids "the never-opened H7" of `tests/test_forward_data_guard.py` (H7 is
opened and still has no document, so its forward runs keep E-72's refusal), and in `tests/test_h7_proposal.py` the
family guard's pin and "nothing is pre-registered for H7" (still true: E-75 writes no document, record or
configuration; whoever writes `docs/HYPOTHESIS_H7.md` moves it). Appending this block and the proposal's moves no pin above
them; two pins that read to the end of a record still passed and were no longer true, so each now pins that its
block ends where it ended, with its "Moved at E-75" reason: E-74's "the block is the record's last"
(`tests/test_universe_screen_test_split_lock.py`) and the reader of E-72's block of the proposal
(`tests/test_forward_data_guard.py`). `tests/test_forward_window_declaration.py` pins the parser rule,
every refusal kept and the one admission at each entry point (the two harnesses, both runs from a store, the command),
the count, the ceiling, the readers that stay refused inside a declared run, and the inert state. **What it leaves
open.** The test-split lock does not know item 3: a frozen, undecided document that declares a forward window could
still unlock the test split, as any such document can; item 3 binds H7 by its document (its `test_split_rule`) and by
this record, not yet by the code, and the test pins it as open. A trial that the registry refuses at registration (its
ceiling reached) has read its data from the store before the refusal, as a run that unlocks the test split does
(E-38); nothing is computed on them. E-72's refusal keeps its words, "a family that wants forward data needs its own
task to declare a forward window in its document", which is now done for the format and still to do for H7's document.
H7's document, the E6 grid on the development window, the freeze by 2027-01-31, forward ingestion, the paper runner,
the tracking check and everything before small live are later tasks (the proposal's §5.1 items 2 to 12), and the venue
precondition (§5.1 item 7) is the owner's. **Nothing above this block changes.** No record, evidence file, row,
threshold, kill level, ceiling or count moved, the test split stays locked, and a fresh registry counts 88 / 275.

**E-77 (2026-11-30).** A document that declares a forward window now decides on forward data only, in code: it unlocks
no test split and admits no validation read. **What was open, since when and who found it.** The owner's item 3 for H7,
**«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)", 2026-11-25; E-75's block above and the proposal's
block of that date), is that H7 decides on data after the test split's end only, with the test split kept locked. E-75
built the forward window and left the rest of item 3 to H7's document and to the records: its block above says that "the
test-split lock does not know item 3: a frozen, undecided document that declares a forward window could still unlock the
test split", and its test pinned that as open
(`test_a_document_that_declares_a_forward_window_could_still_unlock_the_test_split`). Such a document also still
admitted a trial that reads the validation split, which E-75 did not name: the proposal's design has no validation read
for H7: the rows it adds to rule R1's count are all forward ones, the paper trial and the replays that take `N` from 88
to 99 at the gate (the proposal's section 4). E-75 named the first; the orchestrator session's brief for this task named
the second. Both were open from E-75 (2026-11-25) until this block. **The owner's words.** The orchestrator session
started this task and assigned its number on the owner's **«ادامه بده»** ("continue") of 2026-11-25, after the owner had
merged PRs #60 (E-75) and #61 (E-76) and had been shown the H7 plan with this step in it; relayed and recorded by the
orchestrator session. The rule itself is item 3's, which the owner chose on 2026-11-25; the owner wrote nothing else for
E-77. **What changed.** `cts/backtest/splits.py::check_test_unlock` refuses to unlock the test split under a document
whose §8.1 block declares a `forward_window` (`LockedTestSplitError`), as its last refusal: after every earlier one and
after the Stage 5 hash rule, so each of those reads as it did, and before the single-opening marker is written or a
deferred opening passes; with or without an id and at both stages, so at every path that unlocks, all of which ask this
function: both harnesses before a trial is registered, the loader, and `python -m cts.backtest --unlock-test` (exit 3).
`guard_family_may_register` refuses a trial that reads the validation split under such a document
(`ForwardOnlyFamilyError`, a kind of `UnfrozenPreregistrationError`, so the command exits 3 as for the other family
refusals), as its last refusal, after the parser's (E-62), under the family's own id and its `-dev` id alike. Each
message names its case, the window, the owner's item 3 words with their gloss and "E-77". Both fail closed: the window
is read through the parser's reader (`forward_only_refusal`), and a process without it, or a reading that fails, refuses
as a declared window does. **What stays admitted.** Train-only trials under such a document, under both ids: H7's
development grid runs under `H7-dev` on the train split (the proposal's E6 on the development window 2020-08-01 →
2024-01-31). E-75's one admission is unchanged: `governing_forward_window` asks every refusal of the guard but this one,
which the forward window itself makes, so a forward trial is admitted, registered and counted under rule R1 as before,
and its refusals keep their words. A document that declares no forward window, every document in the repository today,
unlocks and admits as before, so nothing that was admitted is refused today. **The measures.** A logging probe that
refused nothing wrapped `check_test_unlock` and `guard_family_may_register` in their module before any test imported
them and ran the whole suite on the base `1642804` (three workers: 2135 passed, 5 skipped, 6 xfailed, exit 0). It logged
1,128 calls: of the 97 unlocks that pass today, one is under a document that declares a forward window (the open pin);
of the 151 validation reads that pass today, 71 are, every one asked by `governing_forward_window` in 13 tests of
`tests/test_forward_window_declaration.py`, which the rule keeps admitted; no reader was missing or failed. The
prediction, written before it ran and before any code: the open pin fails at runtime, and so does one source-reading
pin, "forward" not in `check_test_unlock`'s body; nothing else. With the rule in and nothing moved (`8c45142`), the
suite gave 2 failed, 2152 passed, 5 skipped, 6 xfailed (the base's 2135, less those two, and 19 new tests): the two
failures were those two, and nothing else. **Moved pins.** In `tests/test_forward_window_declaration.py` (`33da02d`),
each with its "Moved at E-77" reason and its name kept (E-75's hand-over cites the first):
`test_a_document_that_declares_a_forward_window_could_still_unlock_the_test_split` now pins the refusal, and
`test_the_test_split_lock_does_not_change` now pins that the lock asks item 3 once, after the hash rule and before the
marker, and that a run whose window touches the test split still meets its first refusal. Appending this block moves one
more: E-75's "the block is the record's last", which still passed, because every block ends with the same sentence, and
was no longer true; it now pins that the E-75 block ends where it ended, and its reader stops at this block.
`tests/test_forward_only_lock.py` pins both refusals at every entry point, every earlier refusal kept, the train-only
lane under both ids, the forward admission, the fail-closed cases, the messages and this block. **What it leaves open.**
E-75's block keeps its words as of their date: its "the test-split lock does not change" and the first item it leaves
open describe E-75, and this block closes that item. The code decides by the `forward_window` key alone and reads no
`test_split_rule`: no document format now admits both a forward window and a test-split opening or a validation read, so
a family that wants both (path B of the proposal's section 3.3, which the owner did not choose) needs its own task. H7's
document, which declares its window and its `test_split_rule`, is E-78's; until it is frozen no document declares a
forward window, so the two refusals refuse nothing that is run today. The expected count that E-75 wrote into
`CLAUDE.md` and the `verifying-a-change` skill (2057) was its own tip's and left out E-76's 78 tests: main `1642804`
gave 2135, and both now give the count after this task. **Nothing above this block changes.** No record, evidence file,
row, threshold, kill level, ceiling or count moved, the test split stays locked, and a fresh registry counts 88 / 275.
