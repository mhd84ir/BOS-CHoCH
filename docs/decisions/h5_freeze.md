# Decision sheet — the H5 freeze (E-56) — DECIDED: closed before the freeze (2026-11-07)

**Status: DECIDED (closure), E-56, 2026-11-07.** The user decided A2 on 2026-11-07, option (i): the rule stands, both
variants are killed on the burn-in, and H5 closes with `N` = 88 and nothing frozen (`docs/decisions/gate_c_h5.md`). A1 and
A3 stay as recorded on 2026-11-06. A4–A8 and Parts B–E are moot by A2, each with one line. Everything else below is the
sheet as E-55 drafted it, kept as the record.

**As drafted (E-55, 2026-11-06): nothing here is decided that the user had not decided.** This sheet lists every
decision the freeze of `docs/HYPOTHESIS_H5.md` waits on, with the facts on record, the options, the document's working
text where it names one, and a recommendation. It was drafted by the E-55 session from the record of
`docs/HYPOTHESIS_H5_calibration/` (train-only) and the proposal (`docs/decisions/h5_proposal.md`; items 1–5 of its §7
accepted by the user on 2026-11-06, items 6–7 "as recommended, confirmed at the freeze"). The user fills in each
`Decision:` line. Once the sheet is filled, the freeze session (E-56) copies the chosen texts into the document, and, if
a variant stands, sets `registered_utc`, writes `config/preregistration_h5.json`, imports the train-only rows of Part D,
tags `h5-frozen` and runs the campaign. Nothing here is a backtest result of the decision window, which no H5 run has
read; every number is from a burn-in run and is evidence of nothing.

**Read A2 first.** **The burn-in grid fires E6 for both variants.** Under `docs/HYPOTHESIS_H5.md` §2's rule, a cliff on
the burn-in grid kills a variant before any decision-window trial is spent on it; read as written the family has no
variant left, spends nothing, and `N` stays 88. Every other item below is moot if the user takes that reading, and they
are filled in on the document only if a variant stands.

**How to read the defaults.** Part A must be decided *in writing*: the document's §13 item 6 does not accept silence.
For the interpretation items (Parts B and C) "confirm" means the implemented reading becomes the frozen text; "amend"
means the user states the reading they want, and the freeze session changes the code or the wording accordingly (a value
change before the freeze is allowed, but it re-opens the calibration rationale of the section it touches and may re-make
burn-in runs).

**Evidence index.** `docs/HYPOTHESIS_H5.md` §0, §1.3, §1.5, §2, §3, §5, §7, §8 (power statement), §9, §11, §12, §13;
`docs/decisions/h5_proposal.md` §1, §5, §7; `docs/decisions/h4_freeze.md` A2, A5 (the precedents);
`docs/HYPOTHESIS_H5_calibration/outputs_e55.txt`, `campaign_e55.txt`, `gate_report_e55_burnin.json`,
`funding_regime_e55.txt`, `power_dsr_h5_e55.txt`, `registry_rows_e55.json`, `e54_smoke_runs.txt`.

---

## Part A — the decisions §13 item 6 requires in writing (in order of importance)

### A1. σ_target, the research scale and the envelope (§3.2, §3.3, §7) — DECIDED 2026-11-06, recorded

- **Decided:** σ_target **5 %** carried over by H3 §3.2's derivation (it depends on the window, the halt and the T9
  budget, not on the signal or the book's direction; 5.75 % / 5.43 % → 5 %; `power_dsr_h5_e55.txt` (A)); research scale
  **100,000 USD**; `config/risk/h5.yaml` = `h3.yaml` with the two USD caps at 15,000 (proposal §7 item 4; §3).
- **The measured consequence, for the record (`outputs_e55.txt`):** `f` 0.112 and gross 10.8 % of equity on six months,
  median name 327 USD (300 on twelve months), BTC 636 USD and ETH 416 USD, never below their minimums; dust 22 % (H5a),
  7 % (H5b); the participation cap rejects **14.4 % / 14.3 % of the traded notional on six months and 16.3 % / 22.4 % on
  twelve**, on 2020's thin names; the liquidity cap never acts; no halt, stop or daily-loss flatten on any H5 strategy
  run. The BTC-equivalent exposure is above 10 % of equity on 38 / 37 of 184 decisions (up to 27.9 %), recorded and not
  applied by E-45's design.

**Decision:** recorded as the user's of 2026-11-06. Change anything? (no / state):

### A2. The budget shape, and what the burn-in grid found (§2, §9, §12.2; proposal §7 item 3) — THE DECISION THAT MATTERS

- **Decided on 2026-11-06:** two variants, the three baselines at the H5 scale, one 18-point decision-window grid for
  the first qualifying variant, at most two inverted runs: **20 without a grid, 38 with one, 40 at most**; `N` at the
  gate 108 / 126 / 128; one variant 35, `N` = 123; ceiling 60. The recommendation then was "two variants, unless one
  fires E6".
- **The fact the burn-in found (`campaign_e55.txt` E6, §12.2):** the grid was run exactly as §9 prescribes
  (`run_h3_campaign.py --window burn_in --hypothesis-id H5-dev --grid always`, a clean checkout of `903440e`, the §8.1
  burn-in window, the complete envelope, the §2 axes, train-only, not counted). **H5a fires E6**: plateau score
  **0.598** (< 0.6) and **six cliffs**, the largest **88.3 %** of the grid maximum 1.935. **H5b fires E6**: plateau
  score 0.703 and **six cliffs**, the largest **65.6 %** of the grid maximum 2.213.

| net Sharpe, twelve months | (N, volatility lookback) 20 / 30 | 20 / 60 | 30 / 30 | 30 / 60 | 40 / 30 | 40 / 60 |
|---|---:|---:|---:|---:|---:|---:|
| H5a, 7 days | 0.194 | 0.226 | 0.312 | 0.343 | 0.272 | 0.322 |
| H5a, 14 days | 1.778 | 1.935 | 1.712 | 1.784 | 1.703 | 1.762 |
| H5a, 28 days | 1.567 | 1.723 | 1.307 | 1.480 | 1.136 | 1.275 |
| H5b, 7 days | 0.538 | 0.493 | 0.855 | 0.743 | 0.889 | 0.893 |
| H5b, 14 days | 1.598 | 1.875 | 2.054 | 2.194 | 1.958 | 2.134 |
| H5b, 28 days | 2.213 | 2.150 | 1.997 | 2.021 | 1.666 | 1.734 |

- **Three facts that bear on the reading, none of them a reason by itself.** (1) Every cliff of both variants is one of
  the six steps between the 7-day and the 14-day lookback; between 14 and 28 days, the points either side of the primary
  21, the largest drop is 29.3 % (H5a) and 27.8 % (H5b), and along the other two axes 13.5 % and 20.6 %. H4b's cliff was
  on the 14 → 28 step, across its primary. (2) The rule is relative to the grid's maximum: at a maximum near 2 the line
  is 0.6 of Sharpe, on twelve months whose standard error per run is about 1.0; adjacent runs share most of their bars,
  so their difference is less noisy than that, and no test of it has been made. (3) §2's rule makes no distinction by
  axis, by distance from the primary or by size: "a cliff there kills the variant". A re-run at the same axes, code,
  configuration and data reproduces the grid, so the result is known in advance of any decision-window trial.
- **Options:**
  - **(i) The rule stands.** Both variants are killed on the burn-in and spend no validation-reading trial. **H5 closes
    with `N` = 88**, its record the document, §12 and `docs/decisions/gate_c_h5.md` as a FAIL at E6 on the burn-in; T2's
    threshold for any later family stays 0.05 until the count passes 100. E-56 is then a closure and not a campaign
    (Part E). The trial budget is not spent, the proposal's cheap-kill understanding of §5 (g) is met at a cost of zero,
    and the question "does per-name trend exist on this universe after 2021?" stays unasked.
  - **(ii) Read this grid as development only and run the campaign anyway**, the decision runs and every stage that
    survives, up to 40 trials, `N` ≤ 128 (or 35 with one variant). It spends validation-reading trials on two variants
    whose burn-in grid is known to fire the kill, and it sets aside for H5 a reading H4b was held to. If chosen, §2's
    paragraph is restated and the reason recorded, and the first run is two trials, `N` = 90, with E3 next in the kill
    order (A8).
  - **(iii) Change the grid's axes before the freeze** (for example lookback `{14, 21, 28}`, which would also put the
    primary on the grid, A5) and re-run the burn-in grid as calibration (36 train-only trials, about two thirds of this
    campaign's 2.9 h of compute). **This is a change of the fragility measurement informed by the measurement**,
    removing exactly the step that fired, and it is what `docs/decisions/h4_freeze.md` A5 recommended against for that
    reason. Not recommended.
  - (iv) One variant from the start is no longer an answer: both fired.
- **What each option leaves for the next family:** `N` 88 under (i); 90 to 128 under (ii); under (iii) as the new grid
  decides.
- **Recommendation:** **(i)**, by the precedent and the rule as written: the rule is H3's frozen text carried over, the
  grid was run as §9 prescribes, nothing was tuned, and H4b was killed by the same words with one cliff of 30.4 %.
  **This recommendation applies a rule; it is not a judgement that the family has no edge, which nothing here
  measures.** It is the user's decision and this draft has not acted on it: the document's budget stands as decided on
  2026-11-06 until this line is filled.

**Decision:** **(i)** — the rule stands: both variants are killed on the burn-in and spend no validation-reading trial; H5 closes with `N` = 88, its record `docs/decisions/gate_c_h5.md`; nothing is frozen. — the user, 2026-11-07 («قاعده بماند، ببند» — "the rule stands, close it" — relayed and recorded by the orchestrator).

**Reason (optional):**

### A3. The baselines (§5) — DECIDED 2026-11-06, recorded

- **Decided:** the adoption guard stays; no row of another family is adopted; H5's baselines are three, all run at the
  H5 scale at 1× and the three cost re-runs (12 trials): `btc_buy_hold` (E0's hand check and the concentrated
  single-name reference), `market_vol_targeted` (the comparable-risk passive directional exposure; T6's passive
  comparison and the diagnostic CI) and `naive_tsm` (the mechanistic twin; T6's difference CI). `flat`, `market_ew` and
  `naive_carry` are not baselines of H5. Implemented: `H5_BASELINES`, `adopt_from_families=()`, §8.1 without a
  `baselines_adopted` block; a `--adopt` of an H3 row is refused (`tests/test_campaign_h5.py`). The twin keeps
  `naive_carry`'s ±1/n convention, unhedged, and differs from H5a in the volatility scaling alone.
- **For the record (`outputs_e55.txt`, twelve months):** `market_vol_targeted` 2.093, `naive_tsm` 1.033, `btc_buy_hold`
  1.407; 234 USD per name for the passive book. On this year neither variant is above the passive book (1.120, 1.783):
  E4 fires for both. The burn-in decides nothing about T6.

**Decision:** recorded as the user's of 2026-11-06. Change anything? (no / state):

### A4. What an INCONCLUSIVE outcome unlocks (§11; proposal §7 item 6) — moot under A2 (i)

- **Options:** **Option A** — an INCONCLUSIVE outcome *with T1 passing* unlocks paper trading at the research scale of
  the INCONCLUSIVE variant with the higher decision-window DSR, for a pre-registered minimum of 12 months, with the
  reading fixed in §11 (paper net Sharpe > 0 and tracking error within 2 bp per day of equity on average; a pass makes
  the paper period the confirmation evidence in place of the test split, which stays locked; a fail closes the family;
  no live path) — decided by the user for H3 on 2026-10-28 and for H4 on 2026-11-04. **Option B** — INCONCLUSIVE closes
  the family (H1 §11 / H2 §11).
- **Working text of the document:** Option A, in a pending block.
- **Evidence (§8's power statement):** T2 at 0.01 needs about 2.4 to 2.75; T1 needs ≈ 0.94; T11 ≈ 1.2; the INCONCLUSIVE
  band is 0.94 to about 2.7. The paper path (plan E-28) is built only if that outcome occurs, at 100,000 USD notional.
- **Recommendation:** **Option A**, as decided twice: it is the only path on which the family's most likely good outcome
  produces evidence.

**Decision (A / B):** moot by A2 (2026-11-07): no H5 outcome can be INCONCLUSIVE, and neither option was chosen.

### A5. The primary configuration's principle and the grid axes (§1.2, §1.3, §2; proposal §7 item 7) — moot under A2 (i)

- **Working text of the document:** the 21-1 signal (H4's code), the 30-day per-name volatility (31 closes, sample sd,
  √365; a missing day means no volatility), inverse-volatility weights, unit gross, the daily decision at the
  00:00–01:00 close, the ±0.5 band for H5b, σ_target 5 %; the grid `signal.lookback_days {7, 14, 28} × universe.top_n
  {20, 30, 40} × volatility.lookback_days {30, 60}` = 18 points per variant, the skip day, the band and the basket
  estimator fixed.
- **The fact to decide knowingly:** **the primary point (21, 30, 30) is not a grid point: its `top_n` and its volatility
  lookback lie on their axes, its signal lookback does not** (§8.1 `grid_fixed.primary_lookback_is_a_grid_point:
  false`), as for H4. T7's plateau and cliffs are measured on a neighbourhood that does not contain the configuration
  being judged, and no grid point reproduces the primary run.
- **Options:** (i) **keep the axes as proposed**; (ii) another lookback axis, which is A2 (iii) with its objection;
  (iii) the proposal's alternatives (28-1, a weekly decision day instead of the band): a new calibration and a different
  family in all but name.
- **Recommendation:** **(i)**. The axes were fixed in the proposal before any run; changing them with this grid in view
  is the objection of A2 (iii).

**Decision:** moot by A2 (2026-11-07): no freeze to confirm the principle at; the axes stand as the grid that was run.

### A6. T4's full-book rule as restated (§1.5; §8.1 `h5.full_book_rule`) — moot under A2 (i)

- **Working text (implemented, `cts/analytics/decomposition.py`):** a decision day counts toward T4 when `all_signalled`
  holds (at least one signalled name and every signalled name held or banded), **and the day's universe stands at
  `top_n`, and the basket estimator is warm**; the rule alone is reported beside it. **Why:** `all_signalled` alone had
  no bite: 92 of 92 on the smoke window (including 20 flat days and a universe of 25), 184 of 184 on six months, 337 of
  366 on twelve. The two additions reproduce what H3's and H4's designed-`k` rule did (a day thinner than `N` had no
  full book) and the plain meaning of a book that is on; neither looks at what the book held. Burn-in: 125 of 184, 156
  of 366 (H3's and H4's count on the same calendar).
- **The honest reading:** T4 is unlikely to bind for this family either way: 1,581 decision days at a universe of 30,
  less the 65 of B3; 862 and 795 closed symbol-trades on twelve months against the 500 of 4.3 years.
- **Options:** (i) **confirm**; (ii) `all_signalled` alone (E-54's rule; no bite; not recommended); (iii) a stricter
  count, for example a minimum share of the universe held, which for H5b would read the band and is not recommended.
- **Recommendation:** **(i)**.

**Decision:** moot by A2 (2026-11-07): T4 is never evaluated on a decision window for H5.

### A7. The band (§1.3; proposal §3) — moot under A2 (i)

- **Working text:** pre-registered as a **plain threshold**, ±0.5 on `z = r / (σ̂ √(21/365))`, without hysteresis or
  state, as written and accepted.
- **The burn-in's turnover fact (recorded, not acted on):** **the band raises turnover**: 2.94 % against 2.14 % of the
  initial equity per day on twelve months, 10.75 against 7.82 book-turns per year, fees 431 against 314 USD, on a gross
  of 5.9 % against 7.9 %; 4.11 % against 3.23 % on six months. 38.9 % of the signalled name-decisions are banded. A name
  near ±0.5 enters and leaves; the proposal's "analogue of H3b's and H4b's rank buffer" holds for the book's size, not
  for its turnover. The dust falls (8 % against 25 %) because whole positions move rather than deltas. E2 passes on the
  burn-in for both (gross − net 0.128 against 0.089).
- **Options:** (i) **keep the plain threshold** as pre-registered, with this stated; (ii) a band with hysteresis (enter
  at ±0.5, leave at 0, say): a new parameter chosen after seeing the burn-in's turnover, hence a measurement-informed
  change, with H5b's calibration and grid re-made; (iii) drop H5b (the budget becomes one variant, 35 trials, `N` =
  123).
- **Recommendation:** **(i)**. The band was fixed before any run and the document records what it does.

**Decision:** moot by A2 (2026-11-07): H5b is killed with the plain threshold as pre-registered; no change is made.

### A8. Spend validation-reading trials on H5 at all — the confirmation, with the facts in front (§0's prior; §8's power statement; §9's budget; rule R1)

- **What was accepted on 2026-11-06 (proposal §7 item 1):** spend validation-reading trials on a fifth family, on the
  cheap-kill understanding of §5 (g). This item is the written confirmation §13 item 6 asks for once the document, the
  power statement and the burn-in record exist.
- **The power statement at `N` = 88 (`power_dsr_h5_e55.txt`):** T2 at p < 0.01 for every non-kill outcome, a net
  annualised Sharpe of **2.39 to 2.76** (sd of the full-window Sharpes 0.50 to the realised 0.63, at `N` from 101 to
  128); T1 ≈ **0.94**; T11 ≈ **1.2** (1.19 to 1.26); the INCONCLUSIVE band 0.94 to about 2.7. **E8 is a Sharpe test in
  disguise** for a diversified book (proposal §1 item 4; H4a: 67.1 % at Sharpe 0.70, killed).
- **The proposal's honest prior (§5 (g), the designer's judgement and not a measurement):** the most likely outcome of
  the two decision runs is a kill at E8 or a FAIL at T1, at a cost of two trials and about three hours of compute; an
  INCONCLUSIVE with T1 passing is unlikely (well under one in five); a PASS at 2.4 to 2.75 is not realistic for this
  family. The user should spend the trials only if the answer to "does per-name trend exist on this universe after
  2021?" is worth two trials and a kill to them.
- **What the burn-in adds (§12; decides nothing but E6, A2):** on twelve months **E3's rule (b) fires for both
  variants** (net funding paid 1,013.53 and 880.01 USD, paying at 60.3 % and 66.7 % of the in-position settlements), and
  E3 comes before E8 in the kill order; the long leg pays and the short leg receives, which is not the "pays on both
  sides" of the proposal's reasoning and is 2020's funding, not the decision window's. E8 passes (41.7 %, 32.8 %).
  Neither variant is above the passive book (E4). T2's p-value is 0.67 and 0.41 at `N` = 88.
- **Options:** (i) **stop or close as A2 (i) says**; (ii) **proceed** in the shape A2 decides; (iii) **defer**: no
  freeze now, the sheet stays open.
- **What a decision-window trial costs the program:** under rule R1 every validation-reading trial raises `N` for every
  later family, permanently.

**Decision (close / proceed / defer):** moot by A2 (2026-11-07): closed, with no validation-reading trial spent.

**Reason (optional):**

---

## Part B — the H5-specific interpretations to confirm or amend (each moot under A2 (i), except as a record)

| # | Item | Working reading | Decision |
|---|---|---|---|
| B1 | E3 under H1's reading (§8) | H1's two rules, which cannot be loosened; H3's restatement does not apply. The burn-in: rule (b) fires for both; the short leg received net | confirm / amend |
| B2 | T13's baselines (§8; §8.1 `test_split_above_baselines`) | `market_vol_targeted` and `flat`: the family's passive exposure in place of `market_ew`; `flat` stands at Sharpe 0 with no run. A choice of this draft, the brief naming T6's set only | confirm / amend |
| B3 | **The missing-day rule's reach** (§1.1, §1.2; E-54's design choice) | every one of the 31 closes must be observed, so the 45 and 46 symbols of the 2022 file holes (`docs/DATA_NOTES.md` §8) have no volatility on 65 decisions (2022-02-27 → 03-31, 04-02 → 05-03), flat and recorded, and those days fail `all_signalled`. Fail closed, nothing interpolated. The alternative is the daily-file fallback of `docs/DATA_NOTES.md` §8 (a data task, not checked), not a looser rule | confirm / amend |
| B4 | The grid's third axis (§2) | moves the per-name volatility only; the basket estimator's 30 and the band stay fixed at every point | confirm / amend |
| B5 | E0 (a) (§8) | on the family's own `btc_buy_hold` row at the H5 scale (the burn-in's gap 0.0 of capital), spent with the baselines, so a kill of both variants before them never reaches it; (b) and (c) on the decision runs first | confirm / amend |
| B6 | Cosmetic wordings in the machine output | E6's title "27-point grid" and E4's "vs donchian", as for H3 and H4; neither changes a value | accept / fix with a byte-identity check |
| B7 | The calibration window (§12) | 2020-07-01 → 2020-12-31, one month earlier than H3's and H4's 2020-08-01 → 2021-01-31, so the §12.1 tables are not on the same six months; the universe is thinner in July 2020 (24 names at the start). The campaign's window is the same | confirm |
| B8 | The labels for a directional book (§8) | "long-leg price, not carry" is expected and uninformative; "the long leg is a reversal of sold-off names" is never read; a "leg" is the book's long or short positions on a bar | confirm / amend |
| B9 | The YAML headers (§13 item 8) | reworded at the freeze to "fixed by `docs/HYPOTHESIS_H5.md`" without changing a value, hashes pinned | confirm |
| B10 | `FullBookDays.full_book_days_by_days_own_k` | carries the rule alone for a directional book, the field's name being H3's; reported, not T4 | confirm |
| B11 | Under A2 (ii) or (iii), §8.1 | `trial_budget` and §9 restated if the shape changes; `h5.strategies` keeps what stands; a killed variant's YAML stays the record, as H4b's | as A2 says |

**Part B, decision:** moot by A2 (2026-11-07): nothing was frozen, so no reading was confirmed or amended; the table is the record of the working readings.

---

## Part C — the H3 and H4 freeze interpretations that bind H5 unchanged

`docs/decisions/h3_freeze.md` B1–B6, C1–C14 and `docs/decisions/h4_freeze.md` Part B and C where they concern the
harness, the envelope's readings, T9's semantics, the decomposition, the funding regime's mechanism (A6 of H4's sheet:
`funding_per_day` at the fixed 3-day lookback), the exchange step sizes on a decision window (B6), the bootstrap and
rule R2, carry over as the document cites them. **Decision (confirm whole / amend an item):** moot by A2 (2026-11-07):
there is no H5 campaign for them to bind.

---

## Part D — program-level disclosures and registry decisions

- **D1. The two E-54 smoke runs** (`e54-tsm_vol_scaled-smoke`, `e54-tsm_vol_scaled_banded-smoke`; train-only; their rows
  are in `.claude/worktrees/e54-tsm-458cb0/state/trials.db`, `e54_smoke_runs.txt` the record). Recommended: import them
  at the freeze with the rest, exported read only from that registry. **Decision:**
- **D2. The 67 train-only rows of E-55** (`registry_rows_e55.json`, E-45's stripping, every row `H5-dev`,
  `reads_validation = 0`, completed, window end ≤ 2021-01-31T23:59:59.999Z, `count_all` 88). Recommended: import them as
  `config/registered_trials_h5_dev.json`, also under A2 (i), since the registry records every run. **Decision:**
- **D3. The Mac slept during two calibration runs** (§12; 10,972 s and 3,392 s of wall-clock for 126 s and 44 s of CPU):
  disclosed; no entry beyond §12's paragraph. **Decision:**
- **D4. Where a decision-window campaign would run** (only if a variant stands): from a clean detached checkout of the
  tag, in its own process session, against the program registry of the main checkout, with the 4 GiB free-disk pause
  rule and audit-log compression, as `docs/decisions/gate_c_h4.md` §6. **Decision:**
- **D5. The E-55 worktree's uncommitted run directories (6.6 GB).** The disk stood at 7.4 GiB free when the campaign
  ended, above the 4 GiB pause rule and below what a decision-window campaign needs. Recommended: keep them until the
  freeze's export is verified, then remove them; the record is the committed files, and a re-run reproduces them.
  **Decision:**

**Part D, decision:** moot by A2 (2026-11-07) as decisions: the rows of D1 and D2 are in `config/registered_trials_h5_dev.json` as Part E's closure step, D3 stands as §12's disclosure, D4 has no campaign to place, and D5's directories stay until the worktrees are removed (`docs/decisions/gate_c_h5.md` §4).

---

## Part E — what the freeze session does once this sheet is filled (no decisions; the checklist of §13)

**If A2 is (i):** the document's §0, §2, §9, §11 and §8.1 `decisions_pending_user` state the closure;
`config/registered_trials_h5_dev.json` is imported (D1, D2); `docs/decisions/gate_c_h5.md` records FAIL at E6 on the
burn-in, `N` = 88, zero validation-reading trials; `docs/BACKTEST_PROTOCOL.md` and the README say so. Whether the
document is also frozen (`registered_utc`, record, tag), as H4's record of a killed variant was, is E-56's to propose;
no decision-window run exists to protect, and the test split stays locked. **If A2 is (ii) or (iii):** the checklist of
§13 in full, the `--dry-run` on a copy of the program registry, the tag `h5-frozen`, the campaign and the gate.

**Part E, under A2 (i) (2026-11-07):** the freeze's checklist is moot; E-56 did the closure's steps, in one narrower shape: the document is not frozen, and its status paragraph, §13 and §8.1 `decisions_pending_user.status` state the closure while §0, §2, §9 and §11 stay the draft's text.

---

## Checks run by the drafting session (E-55, 2026-11-06 → 07; branch `claude/e55-h5-document-ebff66`)

| Check | Result |
|---|---|
| `load_thresholds(docs/HYPOTHESIS_H5.md, require_match=True)`, `family_spec_for` | pass; the block names H5a, H5b, three baselines, nothing adopted (`tests/test_h5_preregistration.py`) |
| A fresh registry | `count_all()` 88, no `H5` or `H5-dev` row |
| The draft lock | a validation-reading `H5` or `H5-dev` trial refused before registration; a train-only one admitted |
| The burn-in record | 67 rows, all completed, `reads_validation = 0`, window end ≤ 2021-01-31T23:59:59.999Z; E0 ties on every run with 0 funding-identity mismatches |
