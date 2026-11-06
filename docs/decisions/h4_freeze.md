# Decision sheet — the H4 freeze (E-53) — DECIDED (2026-11-04)

**Status: DECIDED — decisions recorded 2026-11-04 (the user: all as recommended, items A1–A7, B, C and D answered below); executed at the freeze (E-53; "Executed" at the end of this sheet).** This sheet lists every decision the freeze of `docs/HYPOTHESIS_H4.md` waits on,
with the facts on record, the options, the document's working text where it names one, and a recommendation. It was
drafted by the E-52b session from the record of `docs/HYPOTHESIS_H4_calibration/` (E-52a, train-only) and the proposal
(`docs/decisions/h4_proposal.md`; items 1–2 of its §7 accepted by the user on 2026-11-03, items 3–7 "as recommended,
to be confirmed here"). The user fills in each `Decision:` line (and a reason where it helps). Once the sheet is
filled, the freeze session (E-53) copies the chosen texts into the document, sets `registered_utc`, writes
`config/preregistration_h4.json`, imports the train-only rows of Part D, tags `h4-frozen`, and after that point sections
1–12 of the document are never edited (§13 checklist item 7). Nothing here is a backtest result of the decision window,
which no H4 run has read; every number is from a burn-in run and is evidence of nothing.

**How to read the defaults.** The seven items of Part A must be decided *in writing* — §13 checklist item 6 does not
accept silence, although the document carries a working text for each. For the interpretation items (Parts B and C)
"confirm" means the implemented reading becomes the frozen text; "amend" means the user states the reading they want,
and the freeze session changes the code or the wording accordingly (a value change before the freeze is allowed, but it
re-opens the calibration rationale of the section it touches, which is then re-stated, and may re-make burn-in runs).

**Evidence index.** `docs/HYPOTHESIS_H4.md` §0, §2, §3.2, §3.3, §4.2, §5, §7.4, §8 (power statement), §9, §11, §12, §13;
`docs/decisions/h4_proposal.md` §1, §5, §7; `docs/decisions/gate_c_h3.md` §3, §5, §7; `docs/HYPOTHESIS_H4_calibration/outputs_e52.txt`,
`campaign_e52.txt`, `gate_report_e52_burnin.json`, `byte_identity_e52.txt`, `registry_rows_e52.json`,
`registry_rows_e52_campaign.json`, `power_dsr_h4_e52b.txt`; the E-51 and E-52a hand-over notes (outside the repository).

---

## Part A — the decisions §13 item 6 requires in writing (in order of importance)

### A1. σ_target and the research scale, with the envelope they imply (§3.2, §3.3, §7; proposal §7 item 5)

- **Working text of the document:** σ_target **5 %** carried over from H3 §3.2 (the derivation from the 15 % halt and
  the 25 % T9 budget over the 4.33-year window gives 5.75 % / 5.43 % → 5 % for any signal; `power_dsr_h4_e52b.txt` (A));
  research scale **10,000 USD** (H3's, decided by the user on 2026-10-28 as a research setting); `config/risk/h3.yaml`
  complete and unchanged.
- **The fact the burn-in found (`outputs_e52.txt`):** the momentum basket is more volatile than the carry basket (σ̂
  0.434 against 0.299 on the same six months), so the same target holds it at a scale factor of **0.126** — a leg name
  of about **105 USD**, two thirds of the carry book's 158 — and **35 % of the attempted orders are dust** below the
  exchange minimum (875 of 2,533; 9 % more refused below 10 USD). At σ 3 % the share is 45 %; at σ 8 % it is 25 %, at a
  gross of up to 42 % of equity, with 18 scale-downs of the §7.4 factor and 12 daily-loss flattens on six months, and
  8 % lies **outside both a-priori bounds** (expected maximum drawdown 20.9 % > 15 %, p95 36.9 % > 25 %). The drift the
  dust implies is bounded by §3.4 (at most 10 USD per name per day, 9.5 % of a 105 USD position) and §7.3 (post-exit
  net drift at most 10 % of equity; maximum 8.92 % on the twelve-month campaign, 0 trims) and recorded in every run.
- **The envelope under the momentum book:** the **correlated-exposure factor of §7.4 acted** — 6 scale-downs on each
  primary run over six months, BTC-equivalent exposure up to 11.3 % (H4a) / 13.5 % (H4b) against the 10 % cap — where
  H3's pre-flight had none; every other limit is as far from acting as it was for carry (§12.3). A scale-down keeps the
  weights and reduces the gross; the ex-post β of the book to BTC is ≈ 0 (+0.002).
- **Options:** (i) **keep 5 %, 10,000 USD and the envelope** with the dust share and the §7.4 actions stated in the
  frozen text (the document's working text); (ii) σ_target 8 % — halves the dust at the price of a target outside the
  bounds that fixed H3's and of an envelope that acts more (a different risk budget; `sigma_target_annual` changes in
  the three H4 YAMLs and in `market_vol_targeted.yaml` / `naive_carry.yaml` if the baselines are to stay at the same
  target, which touches H3's frozen files — so in practice the adopted baselines would no longer share H4's target);
  (iii) a larger research scale (raises every per-name notional in proportion; the effect on the dust share is not
  measured; changes `max_position_notional_usd` / `max_order_notional_usd` of `config/risk/h3.yaml`, hence the
  envelope file, its hash and the comparability with the adopted H3 rows); (iv) σ_target 3 % (45 % dust; not a
  candidate).
- **Consequence of changing anything here:** the affected calibration runs and the burn-in campaign are re-made
  (about 11 runs of a minute each; the campaign about 15 h of compute), §3, §7 and §12 re-written, the YAML hashes
  change; the adopted H3 baseline rows (Part A3) stay valid only under the unchanged envelope and target.
- **Recommendation:** **(i)**, as proposal §7 item 5 recommends: a different σ_target is a different risk budget, not a
  different hypothesis; the dust is a research-scale artefact that the records carry and the drift cap bounds; the
  §7.4 actions are the envelope doing what it was calibrated to do, recorded on every decision.

**Decision:** **(i)** — σ_target 5 %, the 10,000 USD research scale and `config/risk/h3.yaml` unchanged; the dust share (35 % at the research scale) and the §7.4 scale-downs are stated in the frozen text of §3.2, §7 and §12. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A2. The budget shape, and what the burn-in grid already decided for H4b (§2, §9; proposal §7 item 3)

- **Working text of the document:** two variants at the primary configuration, the twin at 1× with three cost re-runs,
  six cost re-runs of the decision runs, one 18-point decision-window grid for the first qualifying variant, at most
  two inverted runs: **12 without a grid, 30 with one, 32 at most**; `N` at the gate 99 / 117 / 119; ceiling 60.
- **The fact the burn-in found (`campaign_e52.txt` E6, §2, §12.2):** the burn-in grid of this family **has been run** by
  E-52a exactly as §9 prescribes (`run_h3_campaign.py --window burn_in --hypothesis-id H4-dev --grid always`, a clean
  checkout, the §8.1 burn-in window, the complete envelope, the §2 axes, train-only, not counted). **H4a passes E6 on
  it** (plateau 0.806, largest adjacent drop 22.9 %, no cliff). **H4b fires E6 on it**: one cliff of **30.4 %** of the
  grid maximum, from (14, 20, 20) at 2.58 to (28, 20, 20) at 1.77 against the maximum 2.67 (plateau 0.884). H3's §2
  text, carried over, says a cliff on the burn-in grid kills the variant (E6 on the burn-in is a kill only). A re-run
  of the grid at the same axes, code, configuration and data reproduces the files byte for byte
  (`byte_identity_e52.txt`, `docs/BACKTEST_PROTOCOL.md` §11.7), so the result is known in advance of any
  decision-window trial.
- **Options:** (i) **the rule stands**: H4b is killed on the burn-in and spends no validation-reading trial; the budget
  is one variant plus the twin, **27 at most** (1 + 1 + 6 + 18 + 1; `N` ≤ 114), §9's first row has one entry, and H4b's
  burn-in kill is recorded in §9 and §12 as the family's first pre-registered kill; (ii) **change the grid axes before
  the freeze** (Part A5, for example `{14, 21, 28}`), re-run the burn-in grid as calibration (36 train-only trials,
  about 12 h of compute), and let the new grid say whether H4b survives — with two variants the budget stays 32 at most;
  (iii) read the E-52a grid as development only and re-run the §9 burn-in grid at its step of the campaign order, after
  H4b's decision-window trials — which spends up to four validation-reading trials (the decision run and its three
  re-runs) on a variant whose burn-in grid is known to kill it; (iv) one variant (H4a) from the start on the proposal's
  one-variant arithmetic (≤ 23 without the twin, 27 with it), independently of the grid. Staying at or below `N` = 100
  (one variant, a 9-point grid, no inverted run, 13 trials, zero slack) is possible on paper and not recommended: one
  crash moves the threshold anyway.
- **What each option leaves for the next family:** `N` after an INCONCLUSIVE of 114 (i, iv), 119 (ii), 119 (iii); after
  an early FAIL 88 (i, iv) or 89 (ii, iii).
- **Recommendation:** **(i)**. The rule is H3's frozen text applied as written; the grid was run as §9 prescribes;
  nothing was tuned; spending H4b's trials under (iii) buys nothing the burn-in has not already said, and (ii) is a
  change of the grid made after seeing the burn-in grid, which Part A5 recommends against for that reason.

**Decision:** **(i)** — the rule stands: H4b fires E6 on the burn-in grid (one cliff of 30.4 %) and spends no validation-reading trial; the campaign is one variant (H4a) plus the `naive_momentum` twin, at most 27 trials, `N` ≤ 114; H4b's burn-in kill is recorded in §9 and §12 as the family's first pre-registered kill. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A3. Adopting H3's five baseline rows, and the `naive_momentum` twin with its convention (§5; proposal §7 item 4; E-51 design choice 6)

- **Working text of the document:** the twenty rows `h3r2-base-{flat,market_ew,market_vol_targeted,naive_carry,btc_buy_hold}-{0.5x,1x,2x,3x}`
  of `config/registered_trials_h3_decision_2026-11-03.json` are **adopted** (`run_h3_campaign.py --adopt …`; the same
  universe, window, envelope, costs, flags and data; `new_reads 0`; E0's hand check on `btc_buy_hold` already passed on
  the adopted row, `docs/decisions/gate_c_h3.md` §2); `naive_momentum` is **added** as one trial at 1× plus three cost
  re-runs; T6 compares with `market_ew` and `naive_momentum`, the difference CI against the twin.
- **Facts:** the adopted rows were made at `5627a20`; every code change since carries a byte-identity check of the H3
  campaign (E-51, E-52a; E-52c pending), and §13 item 1 requires the chain unbroken through the tag. Their numbers are
  disclosed in §0 (`market_ew` Sharpe 0.500 and stopped in April 2021, `market_vol_targeted` 0.109, `naive_carry` 0.422,
  `btc_buy_hold` 0.285; every T1 interval includes 0). The adopt mechanism loads the adopted run's artifacts from the
  campaign's artifacts directory (Part D5). The twin keeps `naive_carry`'s conventions to the letter (`cts/strategies/momentum.py`):
  equal weights ±1/n over the names with a non-zero 21-1 return, **not dollar-neutral**; on the burn-in it held 17.6 long
  and 11.8 short names, its σ̂ was 0.647 (closer to the market's than to the ranked book's), 65 % of its orders were
  dust, and it made +2.69 % (Sharpe 0.92) against H4a's +6.81 % (`outputs_e52.txt`). It differs from H4a in two things
  (no ranking; a net direction); a dollar-neutral twin would differ in one.
- **Options:** (i) **adopt the five rows and add the twin with the ±1/n convention** (the document's working text);
  (ii) adopt the five rows and add a **dollar-neutral twin** (legs of equal gross; a three-line change in
  `NaiveMomentumStrategy._decide` plus one test, E-51 hand-over item 1; the twin's five burn-in rows are re-made and §5,
  §12 re-stated; `naive_carry.yaml` and H3 untouched); (iii) adopt the five rows and **no twin** — T6 against `market_ew`
  and `market_vol_targeted`, the difference CI against one of them (a restatement of §8.1 `baseline_superiority` and
  `sharpe_difference_ci_excludes_zero_vs` and of the campaign spec; 4 trials saved; the ranking itself is then not
  what T6 isolates); (iv) re-run the five baselines under H4 (20 validation-reading trials for identical files; `N`
  rises by 20 for every later family; not recommended).
- **Recommendation:** **(i)**: the twin is "the sign rule without the ranking", as `naive_carry` was for H3 and as
  proposal §3 describes it ("equal weights, no ranking"); its net direction is part of what the ranked book is required
  to beat, stated in §5; the record already holds it. (ii) is the cleaner isolation of the ranking and is a cheap
  change if the user prefers it; it is not recommended only because it departs from the H3 twin's design after the
  twin's burn-in rows exist.

**Decision:** **(i)** — the twenty `h3r2-base-*` rows adopted, nothing new read; `naive_momentum` added with `naive_carry`'s ±1/n convention (one trial at 1× plus three cost re-runs); T6 against `market_ew` and `naive_momentum`, the difference CI against the twin. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A4. What an INCONCLUSIVE outcome unlocks (§11; proposal §7 item 6; an amendment to plan K.1)

- **Options:** **Option A** — an INCONCLUSIVE outcome *with T1 passing* unlocks paper trading at the research scale of
  the INCONCLUSIVE variant with the higher decision-window DSR, for a pre-registered minimum of 12 months, with the
  reading fixed in §11 (paper net Sharpe > 0 and tracking error against the backtest replay within 2 bp per day of
  equity on average; a pass makes the paper period the confirmation evidence in place of the test split, which stays
  locked; a fail closes the family; no live path) — H3's rule, decided by the user on 2026-10-28 (`docs/decisions/h3_freeze.md`
  A2). **Option B** — INCONCLUSIVE closes the family (H1 §11 / H2 §11).
- **Working text of the document:** Option A, as recommended.
- **Evidence (§8's power statement, `power_dsr_h4_e52b.txt`):** with `N` above 100 at every gate evaluation that can
  PASS, T2 at 0.01 needs a net annualised Sharpe of about **2.4** (if the full-window trials disperse with sd 0.5) to
  **2.75** (at the realised sd 0.63 of the 46 H3 decision-window rows); T1 needs ≈ 0.94, T11 ≈ 1.2. H3b's 1.84 — the best
  decision-window result the program has produced — fails T2 at any of these counts. The band between 0.94 and 2.4 is
  the INCONCLUSIVE band, and proposal §5's prior puts most of the probability there if the effect exists at all: Option A
  is the only path on which the family's most likely good outcome produces evidence.
- **What Option A requires before any paper period:** the paper adapter path (plan E-28) carrying the E-45 sources
  (`risk_flatten`, `risk_reduce`, `delisting_window`, the drift trims) and the §7.4 beta scale-downs exactly as the
  backtest does; a paper trial of purpose `paper` in the program registry; the three live-disable points untouched.
  None of this is built; choosing A commits to building it only if the outcome is INCONCLUSIVE-with-T1 (the same
  commitment H3's A2 made; H3 did not reach it).
- **Recommendation:** **Option A**, as for H3.

**Decision (A or B):** **Option A**, as for H3 (`docs/decisions/h3_freeze.md` A2): an INCONCLUSIVE outcome with T1 passing unlocks paper trading at the research scale for a pre-registered minimum of 12 months, the test split locked, no live path; the paper path is built only if that outcome occurs. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A5. The primary configuration's principle and the grid axes (§1.2, §1.3, §2; proposal §7 item 7)

- **Working text of the document:** the 21-1 signal (`lookback_days 21`, `skip_days 1`), quintile legs (`entry_quantile`
  0.20), the daily decision at the 00:00–01:00 close, the 20 % / 40 % buffer for H4b, σ_target 5 % — the proposal's §3,
  fixed a priori and justified in §1–§2; the grid `lookback {7, 14, 28} × top_n {20, 30, 40} × quantile {20 %, 30 %}`,
  `skip_days` fixed, 18 points per variant.
- **The fact to decide knowingly:** **the primary lookback 21 is not a grid point** (§8.1 `grid_fixed.primary_lookback_is_a_grid_point: false`;
  H3's grid contained its primary, 3 ∈ {1, 3, 7}). Consequences (§2): T7's plateau and cliffs are measured on a
  neighbourhood that does not contain the configuration being judged; no grid point reproduces the primary run, so the
  determinism check H3's campaign got for free is unavailable; the burn-in grid of E-52a was run on these axes, and its
  result for H4b (Part A2) is a result on these axes.
- **Options:** (i) **keep the axes as proposed** (the document's working text); (ii) change the lookback axis to contain
  the primary (for example `{14, 21, 28}`) before the freeze and re-run the burn-in grid as calibration (36 train-only
  trials; §2, §9 and §12.2 re-written; H4b's burn-in E6 re-evaluated on the new axes); (iii) a different primary (the
  proposal's alternatives: 28-1, or a weekly decision day instead of the buffer) — a new calibration of §12 and a
  different family in all but name.
- **Recommendation:** **(i)**. The axes were fixed in the proposal before any run; changing them now — after the burn-in
  grid has been seen, with H4b's cliff on the 28-day lookback in view — would be a change of the fragility measurement
  informed by the measurement, which is the appearance the program avoids even where the burn-in decides nothing. The
  price is stated in §2 and is accepted: the plateau is measured around the primary and not at it.

**Decision:** **(i)** — the 21-1 signal, quintile legs, the daily decision, the 20 % / 40 % buffer for H4b and the grid axes `{7, 14, 28} × {20, 30, 40} × {20 %, 30 %}` as proposed; the primary lookback 21 is not a grid point, accepted knowingly and stated in §2 (the plateau is measured around the primary, not at it). — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A6. The funding regime of T8 for a momentum run — the mechanism E-52c delivers (§4.2; §8.1 `regime.funding_regime`)

- **The problem (E-52a; §12.5 item 7):** the E-46 analytics label the funding regime from the carry strategy's
  `signal_per_day` record; an H4 run records `trailing_return` and no funding signal, so every decision is `UNKNOWN`
  whatever the window, T8's funding family is `not_evaluated`, E5 is `not_evaluable`, and a PASS is blocked
  mechanically (H3's freeze item C8).
- **The mechanism the document states (§4.2, the sentences marked "(E-52c)", aligned with that session's hand-over;
  branch `claude/t8-funding-regime`, `af323bf`, no PR yet):** the statistic is the **universe median of the 3-day
  realised funding rate per day** (H3 §1.2's quantity at a lookback of 3 days fixed in code,
  `FUNDING_REGIME_LOOKBACK_DAYS`, read from no configuration file and independent of H4's parameters and of the grid)
  over the day's universe names with a settlement in the window, which each of the three momentum strategies records
  under `funding_per_day` in `allocations.jsonl` at every decision close (name order; computed from the causal
  `view.funding` accessor, so nothing settled after the close can enter it; the value enters no weight);
  `cts/analytics/regimes.py::funding_regime` reads `signal_per_day` where a record has it and `funding_per_day`
  otherwise and writes which (`median_key`) in the H4 analysis output only; against the trailing 364-day median with
  ≥ 250 observations, exactly H3's definition and causality. A carry run and a momentum run on the same data carry
  identical `m_d` and labels (tested on the fixture; the real six-month run `t8-rank_momentum-burnin-2020H2-1x` equals
  the reference `rank_carry` run on all 284 decisions, `funding_regime_t8.txt`); the H3 analysis JSON is unchanged and
  the H3 campaign byte-identical (`byte_identity_t8.txt`); 959 tests passed at `af323bf`.
- **The count fact (`funding_regime_t8.txt`):** the six-month calibration window with the 2,400-bar warm-up has 224
  universe days in all, so no funding label exists for either family on it (223 trailing observations at the last
  decision < 250); the first in-window label needs ≥ 250 universe days of warm-up — about 335 behind 2021-02-01 with the
  decision window's 8,760-bar warm-up (H3 §4.2's figure); on the §8.1 burn-in window the 250th universe day falls
  around early November 2020 (E-52c's estimate). A burn-in reading of E5/T8's funding family is therefore possible only
  on the last weeks of the §8.1 window and is not in the record.
- **Options:** (i) **confirm** the statistic and the mechanism (the document's working text) — the §8.1 block's
  `funding_regime` keys stay as H3's; the key `statistic: universe_median_signal_per_day` is proposed to be renamed at
  the freeze to name the 3-day funding rate (Part B6), or kept with §4.2 stating the meaning; (ii) **drop the funding
  family from T8 and E5 for H4** (a restatement: `funding_regime_nonnegative_min_count` and `funding_regime_sharpe_floor`
  leave §8.1, the campaign spec changes; H4's T8 would then be H1's rule only, not looser than H1 but less demanding
  than H3's, and the two families would not be read on the same regimes).
- **Recommendation:** **(i)**: the regime is a property of the universe, not of the signal, and the program's two
  portfolio families should be stratified on the same regimes.

**Decision:** **(i)** — the statistic and the mechanism confirmed: the universe median of the 3-day realised funding rate per day, recorded by the momentum strategies under `funding_per_day` at every decision close (branch `claude/t8-funding-regime`, merged in PR #23 on 2026-11-04), read by `regimes.py` where a record has no `signal_per_day`; H3's definition and causality unchanged. The §8.1 key is renamed at the freeze (B6). — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

### A7. Spend validation-reading trials on H4 at all — the confirmation, with the facts in front (§0's prior; §8's power statement; §9's budget; rule R1)

- **What was accepted on 2026-11-03 (proposal §7 items 1–2):** spend validation-reading trials on a fourth family;
  cross-sectional momentum. This item is the written confirmation §13 item 6 asks for once the document, the power
  statement and the burn-in record exist — as `docs/decisions/h3_freeze.md` A4 was for H3.
- **Options:** (i) **proceed**: freeze and run the §9 campaign in the shape decided in A2 (27 or 32 validation-reading
  trials at most; `N` from 87 to 114 or 119 after a full campaign, 88 or 89 after an early FAIL; T2 at 0.01 at every
  evaluable gate); (ii) **stop here**: H4 stays a draft, nothing is spent, the family is closed without a decision-window
  run (the burn-in record stays on record as calibration; the 83 train-only rows are imported or not, Part D); (iii)
  **defer**: no freeze now, the sheet stays open.
- **The prior (§0):** the realistic positive outcome is an INCONCLUSIVE with T1 passing and the paper path of A4, not a
  PASS; a PASS needs about 2.4 to 2.75 net on 4.3 years. **What the burn-in showed mechanically (§12; decides nothing):**
  H4a +6.81 % on six months at 12 % gross with three names 74 % of its net on twelve months (E8 would fire), the T6
  difference CI against the twin including 0 (E4), T2's p-value 0.13 on twelve months at `N` = 87; H4b killed at E1
  (317 symbol-trades on twelve months), E4, E6 (the burn-in grid, A2), E7 and E8. Nothing here is evidence for or
  against the rule on the decision window.
- **What a decision-window trial costs the program:** under rule R1 every validation-reading trial raises `N` for every
  later family, permanently; the threshold is already 0.01 for H4 and stays there for everything after it.

**Decision (proceed / stop / defer):** **proceed** — freeze and run the §9 campaign in the shape of A2 (at most 27 validation-reading trials; `N` from 87 to at most 114 after a full campaign, 88 after an early FAIL; T2 at 0.01 at every evaluable gate), with the prior of §0 and the power statement of §8 read and accepted. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

**Reason (optional):**

---

## Part B — the H4-specific interpretations to confirm or amend (`docs/HYPOTHESIS_H4.md` §2, §4.2, §8, §9, §12)

| # | Item | Implemented or written reading | Decision |
|---|---|---|---|
| B1 | E3's reading (§8; `cts/research/experiments.py::e3_funding_h1_reading`; §8.1 `e3_reading`) | **H1's two rules** — (a) funding paid > 50 % of gross PnL (when the book paid on net); (b) net funding paid > 0 and paying at ≥ 50 % of the in-position settlements — with `e3_paying_settlement_share_min 0.5` written explicitly; H3's restatement (net funding received > 0; price consumption ≤ 50 %) not applied, because a momentum book does not claim to collect carry. The gate and the campaign spec refuse H3's two keys in an H4 block. Burn-in: both books received on net (+120 / +96 USD on twelve months), paying at 42 % / 43 % of settlements | |
| B2 | The full-book rule of T4 / E1 (§1.5) | "exactly `k` per leg" for H4a and "at least `k` per leg" for H4b, read from the strategy class (`strategy_is_buffered`, E-52a), with `k` the designed leg size (6 at `N = 30`); the count under each day's own `k` reported alongside (burn-in: 156 / 240 of 366 with `k = 6`, 330 / 330 under the day's own) | |
| B3 | The diagnostic labels for a momentum book (§8) | "long-leg price, not carry" is the expected description of a momentum book and changes nothing; the one-sided names are "single-name directional bets" and are never read as "the long leg is a reversal of sold-off names" (mechanical for a long-only book, meaningless for a momentum book); the analytics still print the reversal label for the long-only baselines | |
| B4 | The E-52a burn-in grid is the family's burn-in grid of §9 (§2, §12.2; ties to A2) | run from a clean checkout on the §8.1 window with the §2 axes under the complete envelope, train-only; its E6 result stands for each variant unless the axes change (A5) | |
| B5 | Cosmetic wordings in the machine output (`campaign_e52.txt`, `gate_report_e52_burnin.json`; `docs/decisions/gate_c_h3.md` §6 item 6) | E6's title "27-point grid" (`e6_plateau`, H1's wording; the grid has 18 points) and E4's kill reason "vs donchian" (`e4_baselines`; the comparator is the document's twin). Options: accept them as H3's gate did, or reword at the freeze (a code change in `cts/research/experiments.py` with a byte-identity check of the H3 campaign, since the strings appear in its outputs) | |
| B6 | The §8.1 key `regime.funding_regime.statistic: universe_median_signal_per_day` (§4.2; A6) | H3's key, kept by E-52a so that `pre.funding_regime == h3.funding_regime` holds; for H4 the statistic is the 3-day funding rate per day, not the family's signal. Options: rename at the freeze to `universe_median_funding_rate_per_day_3d` (or add `signal_lookback_days: 3`), updating the equality test; or keep the key with §4.2 stating the meaning (the parser does not read the key's value) | |
| B7 | The calibration window inside the §8.1 burn-in window (§6, §12; H3's C13 again) | the eleven calibration runs use 2020-08-01 → 2021-01-31 with a 2,400-bar warm-up inside the §8.1 `burn_in_window` (2020-02-01 →), which the campaign uses as `--window burn_in`; the key stays | |
| B8 | The nominal count 99 of §8.1 `n_at_gate.without_grid` (§9) | T2 is read for a surviving variant only after the grid and the inverted runs, at `N` ≥ 118; a count of 99 ends only in a FAIL; `t2_threshold_at_gate 0.01` is the reading | |
| B9 | The YAML headers of the three H4 strategy files | still say "PLACEHOLDER" / "DRAFT" (E-51); reworded at the freeze to "fixed by `docs/HYPOTHESIS_H4.md`" without changing a value (the `config_hash` hashes the mapping, not the comments; §12's hashes must be unchanged) | |
| B10 | The participation cap on the twelve-month burn-in (§3.5) | 11.7 % of H4a's traded notional clipped on the §8.1 window (the thin first half of 2020), 15 clips on the six months from August; `capacity_limited` is a registered output and the decision window's volumes are 10 to 30 × larger; no change to the fill model | |

---

## Part C — the H3 freeze interpretations that bind H4 unchanged (`docs/decisions/h3_freeze.md` B1–B6, C1–C14; `docs/BACKTEST_PROTOCOL.md` §10.7)

The envelope, the analytics and the harness are H3's; every reading the user confirmed at H3's freeze applies to an H4
run as implemented, and the document cites each where it matters. One decision line covers them all unless the user
names an exception:

| # | H3 item | Reading (confirmed 2026-10-28) | Where H4 relies on it |
|---|---|---|---|
| C1 | B1 per-asset cap | `min(1500 USD, 15 % × current equity)`, halved under the abnormal-volatility limit | §7.2 (0 reductions on the burn-in) |
| C2 | B2 net-drift cap | the post-exit net; full closes smallest first; the partial cut on overshoot; passive longs exempt by `hedged_book` | §7.3 (maxima 8.92 % / 5.39 %, 0 trims) |
| C3 | B3 correlated-exposure factor | pairs at consecutive decisions; β = 1 below 20 pairs and on a flat reference; the σ-targeted gross scaled, weights unchanged | §7.4 (**acts**: 6 scale-downs per primary on six months) |
| C4 | B4 liquidity cap | opening intents only; the §1.1 measure as of `d − 1`; no measure → refused | §7.5 (0 actions) |
| C5 | B5 delisting window | trigger (a) needs a known settlement; evaluated every close; the forced close stays the rule at the last bar | §7.6 (`LENDUSDT`, no window opened) |
| C6 | B6 exchange step sizes | decision-window runs pass the flag; burn-in references as run | §3.3, §8.1 `execution_flags` |
| C7 | A3 / C1 T9 | reading (a) under both quantities, (b) a diagnostic; the drawdown bootstrap on the outcomes between consecutive closes | §8 (burn-in 6.49 % / 5.82 %) |
| C8 | C2 full-book days | the designed `k` of the pre-registered universe | §1.5, B2 |
| C9 | C3 funding regime window | `(d − 365, d − 1]`, "the 364 calendar days d − 364 … d − 1" | §4.2 |
| C10 | C4, C5, C6, C7, C8 | the flat-with-fills bar long; closed symbol-trades below the quantity resolution flat; E8 only when net > 0 and E9's second rule only with a forced close; E0 (b) as the campaign checks it; E5 `not_evaluable` blocks a PASS | §1.5, §8 |
| C11 | C9 rule R2 | the fallback is never a PASS — unreachable for H4 while the H3 rows exist | §8 |
| C12 | C10 renames | `config/symbol_registry.csv`'s three rows; the old name force-closed from the data | §7.6 |
| C13 | C11 inverted run | `params.invert_direction` flips every weight; id `+inverted` | §8 T10 (burn-in: −3.10 / −2.80) |
| C14 | C12, C13, C14 | the audit snapshot; the two burn-in windows; the H3 burn-in grid not spent before H3's freeze (H4's **was** run, B4) | §6, §12 |

**Decision (confirm all / amend, naming the item):** **confirm all C1–C14** — every H3 freeze reading binds H4 unchanged. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

---

## Part D — program-level disclosures and registry decisions

### D1. The two pre-draft E-51 integration runs (2026-11-03)

- **What they were:** `e51-rank_momentum-burnin` and `e51-rank_momentum_buffered-burnin`, `--hypothesis-id H4-dev`,
  `purpose integration`, code `9291a6a` (the second `-dirty`: uncommitted documentation files), **`config/risk/h3_dev.yaml`**
  (`63ac4d0b…`), window 2020-08-01 → 2021-01-31T23:59:59.999Z, warm-up 2,400, `reads_validation = 0`, the shared store
  read only — made before any H4 document existed, so the family guard did not restrict `H4-dev` (E-51 hand-over item
  5: a train-only read of 2021–2024 would have registered without complaint); the window end was kept by discipline.
  Their registry rows are in the E-51 worktree's `state/trials.db` (gitignored, `.claude/worktrees/e51-momentum`); copies
  of `trial.json`, `metrics.json`, `config.json`, `data_quality.json` and `forced_closes.jsonl` are next to the E-51
  hand-over note outside the repository. Disclosed in §0 and §6 of the document.
- **Options:** (i) **register them** in the program registry at the freeze as train-only `H4-dev` rows outside rule R1's
  count (exported from the E-51 worktree's registry into `config/registered_trials_h4_dev.json` with the 81 of D2), as
  `probe-h3dev-train` was for H3 (D6); (ii) record them in this sheet and the document only.
- **Recommendation:** register them (the complete development history, as H3's D3 chose).

**Decision:** **(i)** — register the two pre-draft E-51 runs at the freeze as train-only `H4-dev` rows outside rule R1's count, exported from the E-51 worktree's registry into `config/registered_trials_h4_dev.json` with the rows of D2. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D2. Importing the 81 train-only E-52a rows into the program registry at the freeze

- **What exists:** the eleven calibration rows of §12.1 (`docs/HYPOTHESIS_H4_calibration/registry_rows_e52.json`) and
  the 70 campaign rows of §12.2 (`registry_rows_e52_campaign.json`), every one `H4-dev`, `reads_validation = 0`, window
  end 2021-01-31T23:59:59.999Z, `completed`, outside rule R1's count; E-45's stripping convention (metrics without the
  `per_symbol` block; the run directories in the E-52a worktree keep it). §13 item 2 requires every `H4` / `H4-dev` row
  of a fresh registry to be train-only and names these.
- **Options:** (i) **import all 81** (plus D1's two: 83); (ii) import the eleven calibration rows only; (iii) import
  nothing before the first decision-window trial and keep the exports as the record.
- **Recommendation:** (i), as H3's D3 chose.

**Decision:** **(i)** — import all 81 E-52a rows plus D1's two (83) at the freeze, every one `H4-dev`, `reads_validation = 0`, window end 2021-01-31T23:59:59.999Z. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D3. The E-52a campaign's operational pause (2026-11-04, §12)

- **What happened:** the orchestrator paused the campaign process with `SIGSTOP` at 11:52Z under the 4 GiB free-disk
  rule; the E-52a session, resuming from a usage-limit pause and unaware of it, sent `SIGCONT` at 11:53Z and `SIGSTOP`
  again at 11:55Z on reading the orchestrator's message; two grid trials completed and a third started in those two
  minutes; the orchestrator resumed the process once free disk was above 8 GiB; it ran to completion (70 of 70). No
  simulated quantity depends on wall-clock; the pauses show only in the rows' timestamps. Disclosed in §12.
- **Options:** (i) §12's paragraph suffices; (ii) an entry in `docs/HYPOTHESIS_H4_ERRATA.md` at its creation.
- **Recommendation:** (i): no deviation from any pre-registered text occurred (the document was a skeleton); the record
  is in §12 and in the hand-over.

**Decision:** **(i)** — §12's paragraph suffices; no errata file is created for it. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D4. Where the decision-window campaign runs

- The program registry is `state/trials.db` of the main checkout (bootstrapped at 87 validation-reading rows plus the
  H1, H3 and, after the freeze, H4 records and the train-only row files). The campaign
  (`scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H4 --adopt base-flat-1x=h3r2-base-flat-1x …`
  for the twenty adopted rows, the exchange step sizes on from §8.1) runs from a clean checkout of the tagged commit, in
  its own process session (`nohup`, `setsid`; H3's errata E5), with the lid open and the charger connected, with the
  4 GiB free-disk pause rule and the audit-log compression of the H3 campaign, one lane after the first run has
  bootstrapped the registry; every trial's git SHA must be the tag's. **Decision needed only if the user wants it
  elsewhere** (another machine, a worktree, the cloud).

**Decision (if any):** none — the campaign runs as described: on this machine, from a clean detached checkout of the tagged commit, in its own process session, against the main checkout's program registry and data store, with the 4 GiB pause rule and the rolling compression of finished runs' logs; the orchestrator launches it on the user's word after a `--dry-run`. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D5. The H3 artifacts the adoption needs

- **What exists:** the 47 run directories of the H3 decision campaign under
  `.claude/worktrees/h3-decision-run2/artifacts/runs/` (32 GB; audits gzipped; `docs/decisions/gate_c_h3.md` §6), not
  committed. The runner's `--adopt` loads `runs/<trial_id>` of the adopted label under the campaign's `--artifacts-dir`,
  so the twenty `h3r2-base-*` directories must be reachable there (the worktree's artifacts directory as the campaign's,
  or the twenty directories copied or linked into the campaign's).
- **Options:** (i) keep the `h3-decision-run2` worktree and its artifacts until the H4 campaign has ended and point the
  campaign at them; (ii) copy the twenty baseline directories (about 0.6 GB each before compression) into the H4
  campaign's artifacts directory and free the rest.
- **Recommendation:** (i); the orchestrator decides the disk arithmetic.

**Decision:** **(i)** — keep the `h3-decision-run2` worktree and its artifacts until the H4 campaign has ended and point the campaign's `--artifacts-dir` at a directory in which the twenty `h3r2-base-*` run directories are reachable. **Orchestrator's finding (2026-11-04):** the `per_bar.csv` of all 47 H3 campaign runs was gzip-compressed with SHA-256 verification on 2026-11-04 (`PER_BAR_GZIP_LOG.txt`; 26.9 GB → 2.25 GB) and `cts/analytics/artifacts.py` reads plain files only, so the adopted rows' analyses would fail to load as things stand; the freeze task (E-53) therefore either teaches `RunArtifacts` to read `per_bar.csv.gz` / `audit.jsonl.gz` transparently when the plain file is absent (same content; a test and the byte-identity check of the H3 campaign) — the orchestrator's preference, since it also lets the H4 campaign compress as it goes — or the twenty files are decompressed before the campaign (about 11 GB). — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D6. The E-52a worktree's uncommitted run directories (4.0 GB)

- The eleven calibration and 70 campaign run directories behind `outputs_e52.txt` stay in `.claude/worktrees/e52a-h4-draft/artifacts/`
  (the 37 grid / inverted runs' `per_bar.csv` and `audit.jsonl` gzipped by the disk-guard sidecar). The committed record
  (the two export files, `outputs_e52.txt`, `campaign_e52.txt`, the gate report, the logs) is what the document cites;
  the directories are the evidence behind it.
- **Options:** (i) keep them until the freeze has imported D2's rows and the orchestrator has verified §12 against them;
  (ii) delete them now, the exports being the record.
- **Recommendation:** (i).

**Decision:** **(i)** — keep the E-52a run directories until the freeze has imported D2's rows and the orchestrator has verified §12 against them; then they may be removed on the user's word. — the user, 2026-11-04 ("همه طبق توصیه" — all as recommended — relayed and recorded by the orchestrator).

### D7. The two assertions of `tests/test_h4_preregistration.py` that pin the skeleton state

- **What they are:** `test_the_header_and_the_headings_are_h3s` asserts that the status line starts with
  "**Status: DRAFT skeleton (E-52a" and that every section and sub-section carries the placeholder "DRAFT skeleton
  (E-52a); text written in E-52b" (counted exactly); `test_the_family_block_names_the_strategies_baselines_and_pending_decisions`
  asserts that `docs/decisions/h4_freeze.md` does **not** exist. Both are true of the skeleton and false of the written
  document and this sheet.
- **What was done:** on the orchestrator's decision (2026-11-04), E-52b changed exactly those two assertions on its
  branch, in a commit of their own and touching nothing else in `tests/`: the header check now asserts a status line
  starting with "**Status: DRAFT (" with "NOT FROZEN"; the placeholder check asserts that no "DRAFT skeleton (E-52a);
  text written in E-52b" placeholder remains (the heading structure, 14 sections and 27 sub-sections, still asserted);
  the sheet check asserts that `docs/decisions/h4_freeze.md` exists and that its status line starts with "**Status:
  DRAFT". Both H4 test files are green (30 tests). At the freeze the status assertion becomes "FROZEN" and the sheet
  assertion "DECIDED", as `tests/test_h3_preregistration.py` asserts for H3.

**Decision:** none needed (applied); the freeze session updates the two assertions once more when it sets `registered_utc`.

---

## Part E — what the freeze session does once this sheet is filled (no decisions; the checklist of §13)

1. Copies the decisions of Part A into the document: §3.2 and §3.3 (A1: the pending block replaced by the decision; if
   the value changed, the calibration runs re-made and §12 re-written), §9 and §2 (A2: the budget's first row and the
   paragraph on H4b's burn-in E6 as decided; the axes as decided in A5, with the burn-in grid re-run if they changed), §5
   (A3), §11 (A4: the chosen option's text replaces the block), §4.2 (A6: the "(E-52c)" sentences aligned with the
   merged mechanism, the marks removed), §0 (A7: the decision to spend trials with the prior stated); §8.1
   `decisions_pending_user` becomes the record of the decisions and their date; `sigma_target.status`,
   `envelope_source.status` and `research_scale_usd.status` updated.
2. Confirms or amends Parts B and C in the document's wording and, where amended, in the code with its tests and a
   byte-identity check of the H3 campaign; applies B6 and B9 as decided; records D7's test change.
3. Verifies the §13 checklist items 1–5 on `main` (E-52c merged; CI green; the frozen H1 and H3 files byte-identical to
   `13d2041`; the byte-identity chain of the H3 campaign unbroken; a fresh registry at 87 with every `H4` / `H4-dev` row
   train-only and ending 2021-01-31T23:59:59.999Z; the three-place agreement of §2, §3, §5, §7 with the §8.1 block and
   the YAML files; `load_thresholds(require_match=True)` and `family_spec_for`; the pre-flight record of §12.3; no
   `TRADIFI_PERPETUAL` listing inside the decision window).
4. Builds `config/registered_trials_h4_dev.json` (D1, D2: the two E-51 rows exported from the E-51 worktree's registry,
   the 81 E-52a rows from the two export files), sets `registered_utc`, computes the SHA-256 of the committed file, writes
   `config/preregistration_h4.json` with the commit, imports both into a fresh registry (`import_preregistration`),
   creates `docs/HYPOTHESIS_H4_ERRATA.md` only if D3 or an amendment asks for an entry, runs `check_test_unlock` with
   `require_hash=True` on a scratch marker only, re-runs `power_dsr_h4.py` if `N` moved, tags `h4-frozen` after the merge.
5. Opens the PR on the user's word; after the merge the first decision-window trial is the §9 decision run(s), with E0,
   E2, E1, E3, E8 and E9 evaluated on them before anything else is spent; the campaign as D4.

---

## Checks run by the drafting session (E-52b, 2026-11-04; branch `claude/e52b-h4-prose` on `main` `13d2041`)

| Check | Result |
|---|---|
| the §8.1 block of `docs/HYPOTHESIS_H4.md` | byte-identical to E-52a's (`registered_utc` `"DRAFT"`, every value unchanged); `load_preregistered` parses it; `document_status` is `draft` |
| the heading structure | 14 `##` headings 0–13 and 27 `###` headings, H3's; no "DRAFT skeleton (E-52a); text written in E-52b" placeholder left |
| `tests/test_h4_preregistration.py`, `tests/test_campaign_h4.py` | 30 passed, after the two-assertion change of D7 (made in its own commit on the orchestrator's decision); `ruff check` and `ruff format --check` clean on the changed test |
| `docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py` | `ruff check` and `ruff format --check` clean; its output `power_dsr_h4_e52b.txt` reproduces the proposal's §1 table and the H3 document's figures at `N` = 72 and 119 exactly; reads committed files only |
| frozen and off-limits files | `git diff 13d2041 -- docs/HYPOTHESIS_H3.md docs/HYPOTHESIS.md docs/BACKTEST_PROTOCOL.md cts config docs/decisions/gate_c*.md docs/HYPOTHESIS_H3_ERRATA.md` empty on the branch; in `tests/` only the two assertions of D7 |

*Drafted by the E-52b session on 2026-11-04 from the merged state of `main` (`13d2041`, E-52a in) and the proposal.
Every number above is quoted from the documents and evidence files named in the index; none is new analysis; no run
was made and no data read.*

---

## Executed (the E-53 session, 2026-11-04; branch `claude/intelligent-albattani-fbb85f` on `main` `7064fc3`)

One line per item: what was done and the commit that did it. Every change to `docs/HYPOTHESIS_H4.md` is in `1904732`, `0edde41`
(§8.1 only), `3e14964`, `9973bfb` (one sentence of §5), `ce185e9` and `fb4f44d`; the record that pins `fb4f44d` is `402f953`;
nothing in the document changes after it. Nothing here read the decision window: the only runs are the H3 byte-identity campaigns (train-only, scratch registry).

- **A1 — executed `3e14964`:** §3.2's and §7's pending blocks replaced by the decision, §3.3 follows; §8.1 `sigma_target`,
  `research_scale_usd`, `envelope_source` `status: decided_by_user_2026-11-04`; nothing re-made.
- **A2 — executed `1904732` (runner, §8.1), `3e14964` (prose):** `H4_SPEC.variants` and §8.1 `h4.strategies` name H4a alone,
  `family_spec_for` refuses an `h4b` entry; `trial_budget` 1 variant, 8 / 26 / 27, `n_at_gate` 95 / 113 / 114, ceiling 60;
  `grid_total 36` left as the record of the burn-in grid (§9 says so); `FamilySpec.summary_notes` states the burn-in kill in the
  campaign's summary, recomputed nowhere; §2, §9, §12.5 item 4 record the family's first pre-registered kill;
  `config_files.h4b`, `primary_params.exit_quantile_h4b` and the YAML kept. §8's power statement at N = 95 / 113 / 114
  (`power_dsr_h4.py`, `power_dsr_h4_e53.txt`; E-52b's lines unchanged).
- **A3 — executed `3e14964`:** §5's pending block replaced; the adopted labels resolve (`tests/test_campaign_h4.py`,
  `dry_run_e53.txt`).
- **A4 — executed `3e14964`:** §11 Option A in force; Option B recorded as not chosen.
- **A5 — executed `3e14964`:** §2 states the axes kept knowingly.
- **A6 — executed `3e14964`:** §4.2 without the "(E-52c)" marks, PR #23 named; the mechanism itself merged earlier.
- **A7 — executed `3e14964`:** §0's prior paragraph carries the decision to proceed; §13 item 6.
- **Part B:** the table's Decision column carries no per-row entry; the status line above ("all as recommended, items A1–A7, B, C
  and D") is what was executed. B1–B4, B7, B8, B10 confirmed as worded (`docs/BACKTEST_PROTOCOL.md` §10.7, `27b8175`, §2, §9 where
  the document names them, `3e14964`). **B5**, the one row that names options without a recommendation, was taken as **accept**: the
  wordings "27-point grid" and "vs donchian" stay in the machine output, as H3's gate accepted them; no code changed for it (§12.2).
  **B6 — executed `0edde41`:** `statistic: universe_median_funding_rate_per_day_3d` with `signal_lookback_days: 3`; the parser
  reads neither (tested). **B9 — executed `8ebb62e`:** the three headers reworded, the three `config_hash` values computed before
  and after and identical (`35c82254…`, `4fc7cf79…`, `84fd6255…`), and `bebdeed` moves E-51's assertion on the headers.
- **Part C — confirmed whole** (`27b8175`, one line in the protocol §10.7); nothing changed.
- **D1, D2 — executed `867660e`:** `config/registered_trials_h4_dev.json`, 83 rows; a fresh registry: `count_all()` 87, 205 rows
  across all splits, `H4-dev` 0 / 83, idempotent; builder `build_registered_trials_e53.py`.
- **D3 — nothing to do:** §12's paragraph suffices; no errata file.
- **D4 — nothing to do here:** the campaign is the orchestrator's, after the tag; `dry_run_e53.txt` is the rehearsal on a copy.
- **D5 — executed `6309a77`:** `RunArtifacts`, `PerBarTable`, `read_jsonl` and the excess reader of `cts/analytics/h3.py` read
  `<name>.gz` when the plain file is absent (`cts/backtest/result.py::open_artifact_text`, `artifact_file_exists`), the plain file
  wins, a truncated `.gz` is an error; the analysis of a gzipped fixture run is byte-identical (`tests/test_run_artifacts_gz.py`);
  read-only smoke on the H3 campaign: `h3r2-base-flat-1x` loads its 5,652,096 rows from the `.gz`, all 47 directories have one.
- **D6 — nothing to do here:** the E-52a directories stay until the orchestrator has verified §12.
- **D7 — executed `fb4f44d`:** FROZEN / DECIDED, the pre-freeze lock's tests on a draft copy of the document.
- **Part E — executed:** steps 1–2 above; step 3 in `ce185e9` (§13's Done lines) with `4fe49a8` (the byte identity, the suite); step
  4 in `fb4f44d` (`registered_utc` 2026-11-04T21:54:49Z) and `402f953` (`config/preregistration_h4.json`, SHA-256
  `f5641c3da0598fc6fc895a9b1ba019df191878423da749321da7fe1899cc0b8e` of the document at `fb4f44d`; imported at bootstrap;
  `check_test_unlock(require_hash=True)` on a scratch marker only; `N` did not move, so `power_dsr_h4.py` needs no further run); the
  tag `h4-frozen` and step 5 are the orchestrator's after the merge.
- **Not on this sheet, found while rehearsing the campaign — executed `9973bfb`:** `H3Campaign.analyze` wrote back to every run it
  analysed, adopted rows included, and `update_metrics` moves `updated_utc`, so analysing one `h3r2-base-*` row made every later
  `bootstrap_registry` of the program registry refuse with "registered with different content" (shown on a scratch copy of the
  registry; it would have stopped a resume after a crash, every CLI run and the next family). The runner now reads an adopted row
  of another family and leaves it as stored (`other_family_rows`); a row of the campaign's own family still takes the statistics;
  unreachable for H3, which adopts from no family; §5 says so; the fix is in the code the byte identity compared.
- **A departure from the brief to review:** `402f953` changes three assertions of `tests/test_h3_preregistration.py`, which the
  brief wanted untouched, because the record's existence falsifies them whatever else is done: each pinned H3 as the one family
  frozen after H1 (`preregistration_record_files() == [H3_RECORD]`, the import list `["H1", "H3"]`, its length 2). They now assert
  H3's record first, H1 and H3 first in the import order, the idempotence; no assertion about H3 itself changes, `fb4f44d` leaves the
  file untouched, and §13 item 1 says so.
- **Checks at the record's commit:** `ruff check .`, `ruff format --check .`, `mypy` clean; the whole suite 974 passed, 3 skipped.
  `git diff 9973bfb -- cts scripts` empty, so `byte_identity_e53.txt` covers the code being frozen. A first pass of the freeze
  commits, made before `9973bfb`, was discarded unpublished; its record named another SHA and nothing refers to it.
- **After the merge (2026-11-04; verified from a fresh clone of `main`):** PR #26 merged as `b67f780` (2026-11-04T22:46:59Z); CI on
  `main` green (run 54, 22:47–22:52Z). The tag `h4-frozen` is made: annotated, on the record's commit `402f953`, tagger date
  2026-11-04T22:47:58Z, pushed to `origin` (`git cat-file -p h4-frozen`; `402f953` is an ancestor of `main`). Re-verified on `b67f780`
  from a clone without a data store: the SHA-256 of `docs/HYPOTHESIS_H4.md` equals the record's
  `f5641c3da0598fc6fc895a9b1ba019df191878423da749321da7fe1899cc0b8e` and the file is unchanged since `fb4f44d`; the frozen H1 and H3
  files of §13 item 1 byte-identical to `13d2041`; `git diff 9973bfb -- cts scripts` empty; `ruff check .`, `ruff format --check .`,
  `mypy` clean; the whole suite **972 passed, 5 skipped** — the five skips are the tests that read `data/silver`, absent in that
  clone (`tests/test_bar_columns.py`, `test_daily_universe.py`, `test_harness.py`, `test_structure_feature.py` ×2); with the shared
  store they are the 974 / 3 of the line above. **Step 5 — the decision-window campaign (D4) — not started:** it runs on the
  orchestrator's machine, from a clean detached checkout of `h4-frozen`, against the main checkout's program registry and data
  store, with the twenty `h3r2-base-*` run directories reachable under `--artifacts-dir` (D5), `--dry-run` first and then on the
  user's word; no H4 row has read the decision window (`count_all` 87, `H4` 0 of 60). D6's directories stay until §12 is verified
  against them.
