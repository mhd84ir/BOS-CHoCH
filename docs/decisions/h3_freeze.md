# Decision sheet — the H3 freeze (E-48) — DRAFT for the user (2026-10-26)

**Status: DECIDED — the user answered every item on 2026-10-28 (question by question, to the orchestrator, who entered the answers below with the user's permission); the freeze session (E-48) executes Part E from this sheet.** This sheet lists every decision the freeze of `docs/HYPOTHESIS_H3.md`
waits on, with the options, the document's default where it names one, and the evidence on record. The user fills
in each `Decision:` line (and a reason where it helps). Once the sheet is filled, the E-48 session copies the chosen
texts into the document, sets `registered_utc`, writes `config/preregistration_h3.json`, creates
`docs/HYPOTHESIS_H3_ERRATA.md`, tags `h3-frozen`, and after that point sections 1–12 of the document are never
edited (§13 checklist item 7). Nothing here is a backtest result of the decision window, which no H3 run has read.

**How to read the defaults.** Four items (Part A) must be decided *in writing* — §13 checklist item 6 does not
accept silence, although §11 names a default for item A2. For the interpretation items (Parts B and C) "confirm"
means the implemented reading becomes the frozen text; "amend" means the user states the reading they want, and
the freeze session changes the code or the wording accordingly (a value change before the freeze is allowed, but it
re-opens the calibration rationale of the section it touches, which is then re-stated).

**Evidence index.** `docs/HYPOTHESIS_H3.md` §0, §3.3, §8 (power statement, T9 semantics), §11, §12, §13;
`docs/BACKTEST_PROTOCOL.md` §10.7 (the E-45 items 1–6 and the E-46 items 1–12);
`docs/HYPOTHESIS_H3_calibration/outputs.txt`, `outputs_e46.txt`, `preflight_e45.txt`, `campaign_e46.txt`,
`gate_report_e46_burnin.json`; the hand-over notes of E-45 and E-46 (outside the repository); the orchestrator's
probe rows in `state/orchestrator_probes_2026-10-24.json` (gitignored, local).

---

## Part A — the four decisions §13 item 6 requires in writing

### A1. The research scale (§3.3; `config/execution/h3_research.yaml` `initial_equity_usd`)

- **Options:** (i) **10,000 USD**, the working assumption of every run in §12, the E-45 pre-flight and the E-46
  campaign; (ii) another value.
- **Default named by the document:** none — the value is explicitly "DECISION PENDING: user"; 10,000 USD is the
  assumption, not a default.
- **Evidence:** at 10,000 USD twelve positions at the full factor are 833 USD per name (167× the 5 USDT minimum of an
  alt perpetual, 42× the 20 USDT of ETH/LTC/LINK/BCH/ETC, 17× the 50 USDT of BTCUSDT); at the burn-in's typical
  factor 0.19 they are 158 USD, still 32× / 8× / 3.2× the minimums. Every day leaves dust deltas below the exchange
  minimum (skipped and recorded) and between 5 and 10 USD (refused by the 10 USD minimum order). The participation
  cap clipped 31 orders on the thinnest 2020 names at this scale (§12.5 item 4); the decision window's volumes are
  an order of magnitude larger. The exchange step sizes cost −22.71 USD (−0.2 % of capital) on the burn-in H3a
  run (`preflight_e45.txt`).
- **Consequence of changing it:** every USD value of §7 that is "the value at the research scale" changes with it
  (`max_position_notional_usd 1500`, `max_order_notional_usd 1500`; the fractions do not), so `config/risk/h3.yaml`
  and its hash change; the twelve calibration runs of §12 (≈ 2 h), the E-45 pre-flight (5 runs) and the E-46
  campaign (5 runs) are re-made and their evidence files regenerated. Nothing in §1–§11 changes otherwise.

**Decision:** **10,000 USD** confirmed as the research scale. The user notes that real capital, if it ever comes, will be smaller than this; the scale is a research setting and not a capital allocation (plan L.15 stays open), and nothing is re-run.

**Reason (optional):** 

### A2. What an INCONCLUSIVE outcome unlocks (§11; proposal §7 item 4; an amendment to plan K.1)

- **Options:** **Option A** — an INCONCLUSIVE outcome *with T1 passing* unlocks paper trading at the research scale
  of the INCONCLUSIVE variant with the higher decision-window DSR, for a pre-registered minimum of 12 months, with
  the reading fixed in §11 (paper net Sharpe > 0 and tracking error against the backtest replay within 2 bp per day
  of equity on average; a pass makes the paper period the confirmation evidence in place of the test split, which
  stays locked; a fail closes the family; no live path). **Option B** — INCONCLUSIVE closes the family (the current
  rule, H1 §11 / H2 §11).
- **Default named by the document:** **Option B** if nothing is written before the freeze.
- **Evidence:** the power statement of §8 — with a standard error of about 0.48 on the decision window, T1 needs a
  net Sharpe above ≈ 0.94, T11 above ≈ 1.16, and T2 about 1.99 at N = 71 if the H3 full-window trials disperse with
  sd 0.5 (1.39 at sd 0.25, 3.20 at sd 1.0). A true Sharpe near 1 therefore passes T1 but not T2: INCONCLUSIVE is the
  outcome the pre-registered power makes likely for a real but modest edge, which is what Option A exists for.
- **What Option A would require before any paper period:** the paper/live adapter path (plan E-28) must carry the
  E-45 sources (`risk_flatten`, `risk_reduce`, `delisting_window`, the drift trims) exactly as the backtest does —
  the E-45 hand-over note lists this as not done; a paper trial of purpose `paper` registered in the program
  registry; the three live-disable points untouched. None of this is built; choosing A commits to building it only
  if the outcome is INCONCLUSIVE-with-T1.
- **Consequence:** the chosen option's text replaces the §11 block at the freeze.

**Decision (A or B):** **Option A.** An INCONCLUSIVE outcome with T1 passing unlocks the 12-month paper-trading period at the research scale under the reading fixed in §11; the paper path (plan E-28, carrying the E-45 sources) is built only if that outcome occurs; no live path.

**Reason (optional):** 

### A3. The T9 reading (§8 "T9 semantics"; contest it or confirm it)

- **What is pre-registered now:** T9 measures reading **(a)**, the bootstrap 95th percentile of the maximum drawdown
  of resampled paths of the rule's hourly outcome **with no halt in the paths**, required under **both** quantities
  (a1) hourly USD PnL resampled and summed from the initial equity, as a fraction of the initial equity (H1's
  quantity), and (a2) hourly returns on equity resampled and compounded, as a fraction of the running peak; both
  must be below 25 %. Reading **(b)**, the observed drawdown of the halted path with the halts / resumes / stops, is a
  diagnostic, not the criterion. A gap between (a1) and (a2) beyond 5 points is reported as "drift-dependent".
- **The E-46 reading of the series (BACKTEST_PROTOCOL §10.7 E-46 item 1):** the bootstrap resamples the outcomes
  between consecutive closes of the window (4,415 observations on the burn-in), as the calibration reference did
  when §8's burn-in values were made; the Sharpe ratios keep the protocol's series with `E_0` = the initial equity
  (the two Sharpes differ in the third decimal, 4.821 vs 4.820). The document's burn-in values reproduce only on
  that series.
- **Evidence:** burn-in H3a (a1) 3.78 %, (a2) 3.43 %, (b) 2.23 % with 0 halts; H3b 4.09 % / 3.72 % / 2.62 %
  (`outputs_e46.txt`, reproduced by E-46 with block 16 and the 24 / 168 cross-checks, 2,000 replications, seed
  20261017). The σ_target derivation of §3.2 used the same Monte Carlo factors (p95 factor 2.214 σ√T ≤ 25 %).
- **Options:** (i) confirm reading (a) under both quantities and the E-46 series; (ii) contest: state the reading
  wanted (for example (a1) only, or (b) as the criterion), which changes `max_drawdown_p95_readings` in §8.1 and
  the gate's T9 evaluation before the freeze.

**Decision (confirm / contest, and if contested, the reading):** **Confirmed** — reading (a) under both quantities (a1) and (a2), both below 25 %; (b) a diagnostic; the E-46 series (outcomes between consecutive closes) for the drawdown bootstrap.

**Reason (optional):** 

### A4. Spend validation-reading trials on H3 at all (§0's prior; §9's budget; rule R1)

- **Options:** (i) **proceed**: freeze and run the §9 campaign (30 planned validation-reading trials, the 18-point
  grid only for a variant that passed E1–E5, E8 and E9, maximum 66, ceiling 80; N goes from 38 to 68, 86 with the
  grid); (ii) **stop here**: H3 stays a draft, nothing is spent, the family is closed without a decision-window run
  (the burn-in evidence stays on record as calibration); (iii) **defer**: no freeze now, the sheet stays open.
- **Default named by the document:** none; §13 item 6 asks for the decision "despite the prior stated in section 0".
- **The prior (§0):** on six months of 2020 H3a makes +15.8 % on 10,000 USD at a gross exposure of 18 % of equity,
  of which 77 % is the long leg's price PnL and 23 % funding; three names (CRV, THETA, LINK) are 65 % of the result;
  no measurable market beta; a realised drawdown of 2.2 %. Six months carry no information about edge (standard
  error ≈ 1.4 on an annualised Sharpe), and the concentration would fail E8 were it the decision window. "Whether
  the long leg's price PnL is carry or a reversal of recently sold-off names is exactly what the decision window
  has to answer."
- **What the burn-in campaign showed mechanically (E-46, `campaign_e46.txt`; train-only, decides nothing):** both
  variants killed at E1 (477 / 344 closed symbol-trades < 500 on six months — a count that scales with the window)
  and at E8 (top 3 = 65.2 % / 61.0 % of net > 50 %); E0, E2 (ratio of sums 1.66 % / 2.15 % ≥ 0.12 %), E3 (net
  funding received +365 / +350 USD) and E9 (0 / −13.17 USD) passed; T6 above `market_ew` (0.209) and `naive_carry`
  (−1.058) with the difference CI versus `naive_carry` excluding 0; the funding regime UNKNOWN throughout (223 of
  the 250 observations under the 2,400-bar warm-up); labels: H3a "long-leg price, not carry" (funding 23.1 % of
  net), H3b none (25.7 %).
- **What a decision-window trial costs the program:** under rule R1 every validation-reading trial raises `N` for
  every later family, permanently (T2's threshold tightens from 0.05 to 0.01 past 100 trials); 30 trials take N
  from 38 to 68.

**Decision (proceed / stop / defer):** **Proceed** — freeze H3 and run the §9 campaign: the two decision runs first, with E0, E2, E1, E3, E8 and E9 evaluated on them before anything else is spent; the user accepts that every decision-window trial raises rule R1's count permanently.

**Reason (optional):** 

---

## Part B — the E-45 interpretations of §7 to confirm or amend (BACKTEST_PROTOCOL §10.7, E-45 items 1–6; `docs/RISK_POLICY.md` §8)

Each is implemented and tested; the burn-in pre-flight under the complete `config/risk/h3.yaml` is byte-identical
to the reference runs with every §7.1–§7.6 action count zero (`preflight_e45.txt`). "Confirm" freezes the reading;
"amend" states the change.

| # | Item | Implemented reading | Evidence worth the decision | Decision |
|---|---|---|---|---|
| B1 | §7.2 per-asset cap | the cap in force is `min(max_position_notional_usd, per_asset_fraction_of_equity × current equity)`, halved while the abnormal-volatility limit is active | binds only when equity falls below the scale or grows past 1.2× (20 names) / 1.8× (30 names) at the full factor | **Confirm.** |
| B2 | §7.3 net-drift cap: which net, which trim | "actual net after the intents are planned" = the **post-exit net** (after the plan's exits, before its opens); on a breach the heavier leg's smallest post-exit positions are closed in full, smallest first, until the bound holds; a position whose full close would overshoot past the bound is cut by exactly the excess (floored at the exchange minimum) and the trim stops; a planned increase of a trimmed name is dropped; passive baselines exempt by the `hedged_book` declaration | **burn-in maximum under this reading 9.17 % (H3a) / 6.41 % (H3b) of equity against the 10 % cap**, where §7.3 quotes 3.0 % / 3.2 % for the *current* net (a different quantity): the limit came within 1.1× of acting and will act on some decision-window days; every action is recorded. Options: confirm and add the post-exit maxima to §7.3's text; or amend the reading (current net), which the burn-in says never comes near the cap; or change the value (allowed before the freeze; re-opens §7.3's calibration paragraph) | **Confirm the post-exit reading and the trim rule (full closes smallest first, the partial cut on overshoot); the 10 % value is unchanged; §7.3's text gains the burn-in maxima under this reading (9.17 % / 6.41 % of equity) next to the 3.0 % / 3.2 % of the current net, and states that the limit will act on some decision-window days, every action recorded.** |
| B3 | §7.4 correlated-exposure factor | a return pair exists only when the symbol and BTCUSDT both closed at two consecutive decisions; β = 1 below 20 pairs **and** on a flat reference; the gross the rule bounds and scales is the **σ-targeted** gross of §3 (the exposure actually carried); scale-down `gross = cap / \|Σ wβ\|`, weights unchanged; with no pairs at all every β is 1 and a dollar-neutral book's Σ wβ is 0 (stated, not changed) | **burn-in maximum of the BTC-equivalent exposure 9.91 % (H3a) / 8.71 % (H3b) of equity against the 10 % cap** (\|Σ wβ\| 0.374 / 0.393): the per-decision 30-pair betas are far from the ex-post β ≈ 0 that §7.4 cites; the limit will act on some decision-window days | **Confirm; §7.4's text gains the per-decision maxima (\|Σ wβ\| 0.374 / 0.393; BTC-equivalent exposure 9.91 % / 8.71 % of equity) next to the ex-post β ≈ 0, and states that the limit will act on some decision-window days.** |
| B4 | §7.5 liquidity cap | applied to opening or increasing intents only (reduce-only exits bypass every limit); the measure is the universe measure of §1.1 as of d−1; an intent with no measure is refused (`liquidity_measure_unknown`), one above the cap is reduced | binds at a scale of the order of 10⁶ USD on the thinnest 2020 names; 0 actions on the burn-in | **Confirm.** |
| B5 | §7.6 delisting window | trigger (a) needs a known settlement and uses the data's declared interval; evaluated at every close from the warm-up on; a held position's reduce-only close is asked again at each close while it stays open; the window exits when all three triggers clear; the forced close of E-43 stays the rule at the last traded bar | `LENDUSDT` (H3b): no window opened before the forced close (its last settlement was 8 h old at the last traded bar; the next lies after it), so the forced close was the operative rule and the H3b result is unchanged | **Confirm.** |
| B6 | exchange step sizes | **opt-in** (`--exchange-step-sizes`), off by default so that the reference runs reproduce; 219 of the 237 union symbols have a `LOT_SIZE.stepSize` (132 at 1, 66 at 0.1), 18 keep the default | the H3a burn-in run with the flag: final equity −22.71 USD (−0.2 % of capital), 1,732 fills, 177 below-minimum refusals instead of 172, no other count changed. **Decision: do decision-window H3 runs pass the flag?** E-45 recommends yes; if yes, it is recorded in §8.1 (`h3.config_files` / notes) and the campaign runner passes it | **Yes: decision-window H3 runs pass `--exchange-step-sizes`; recorded in §8.1 and passed by the campaign runner; the burn-in references stay as run (flag off), as §12 records.** |

Also to be done by the freeze session on this part, no decision needed unless the user objects: §7's introductory
paragraph still describes the pre-E-45 loader ("the loader accepts today the nine Phase-1 keys…"; "its key is added
to `h3.yaml` when it is implemented") and is brought up to date; §12.3's first paragraph keeps quoting the
eleven-key file's hash (`a7179837…`), which is historically correct for those runs, with the complete file's hash
(`50a66f00…`) already in the successor paragraph.

---

## Part C — the E-46 interpretations of §4 and §8 to confirm or amend (BACKTEST_PROTOCOL §10.7, E-46 items 1–12)

| # | Item | Implemented reading | Decision |
|---|---|---|---|
| C1 | T9's series | see A3: outcomes between consecutive closes for the drawdown bootstrap; the protocol's series (E₀ = initial equity) for the Sharpes | **Confirmed with A3.** |
| C2 | full-book decision days (§1.5, T4) | "their full size" is the designed leg size `k = ⌊q × N⌉` of the pre-registered universe (6 at N = 30, q = 0.20), as the reference counted the burn-in's 156 / 179; the count under each day's own `k` is reported alongside (184 / 184) | **Confirm.** |
| C3 | the funding regime's trailing window (§4.2) | implemented as the interval the document writes, `(d − 365, d − 1]`, which holds 364 calendar days; the phrase "the trailing 365 calendar days" differs by one day. Options: keep the interval and fix the phrase, or make the interval `[d − 365, d − 1]` | **Keep the interval `(d − 365, d − 1]` as implemented; fix the phrase in §4.2 to "the 364 calendar days d − 364 … d − 1".** |
| C4 | a bar that starts and ends flat with fills inside it | counted long, as the reference did (impossible for H3a / H3b) | **Confirm.** |
| C5 | closed symbol-trades below the quantity resolution | a position below half the fills' quantity resolution (`QUANTITY_EPSILON` 5e-9) is flat, so float residues open no phantom trade (the pooled count equals the book's 477 / 344) | **Confirm.** |
| C6 | E8 / E9 preconditions | E8 evaluated only when net > 0; E9's `net − contribution ≤ 0` evaluated only when a forced close exists; a run without one fires nothing | **Confirm.** |
| C7 | E0 (b) | the campaign checks `payment = position × mark × rate` at every settlement and names the three symbols; the recomputation of two settlements per symbol from the raw funding file stays the operator's manual step | **Confirm.** |
| C8 | E5 with an unlabelled family | `not_evaluable`, which blocks a PASS through the gate's kill rows; a fired rule kills whatever the other families say | **Confirm.** |
| C9 | rule R2 on the burn-in | no validation-reading trial spans the decision window, so T2's variance falls back to the 38 registered Sharpes and the gate marks T2 as never a PASS (`variance_scope`), as §8 pre-registers | **Confirm.** |
| C10 | renames (§7.6) | `config/symbol_registry.csv` carries `EOSUSDT → AUSDT` (effective at AUSDT's `onboardDate`), `MATICUSDT → POLUSDT`, `FRONTUSDT → (none)` (effective at its last traded bar); the derived windows are unchanged, so no set run reads other data and the old name is still force-closed from the data | **Confirm.** |
| C11 | the inverted-signal run (T10) of a portfolio strategy | `params.invert_direction` flips every weight of the decision (long the top quantile, short the bottom), strategy id `+inverted`; the YAML hashes are unchanged | **Confirm.** |
| C12 | the committed registry's audit snapshot | an H1 rerun's `audit.jsonl` policy snapshot lists five registry names instead of two; no registered artifact or hash changes | **Confirm.** |
| C13 | the "burn-in" window's two meanings | §8.1 `burn_in_window` starts 2020-02-01 (the data available for calibration), while every §12 run used 2020-08-01 → 2021-01-31 with a 2,400-bar warm-up; `run_h3_campaign.py --window burn_in` takes the §8.1 window, `--start/--end` the §12 one. Decision: state in §12 that the calibration window is 2020-08-01 → 2021-01-31 within the §8.1 data window, or change the §8.1 key | **State in §12 that the calibration runs' window is 2020-08-01 → 2021-01-31 (2,400-bar warm-up) inside the §8.1 `burn_in_window`; the §8.1 key stays.** |
| C14 | the E6 burn-in grid (36 train-only trials) | not spent: §9 spends it only for a variant that passed E1–E5, E8, E9, and E1 cannot pass on six months; the runner spends it under `--grid always`. Decision: leave as §9 says (default), or spend it as calibration before the freeze (train-only; it does not touch N) | **Leave as §9 says; nothing is spent before the freeze.** |

---

## Part D — program-level disclosures and registry decisions

### D1. The orchestrator's validation-reading probe of 2026-10-24 (`probe-h1-val`)

- **What it was:** a one-day CLI probe under H1 (`flat`, BTCUSDT, 2024-03-01, one validation day) made against a
  scratch registry while verifying E-47's family wiring; it read one validation-split day and is not in the program
  registry. Its rows are preserved in `state/orchestrator_probes_2026-10-24.json`.
- **Options:** (i) **register it** in the program registry as a validation-reading H1 probe (consistent with rule R1,
  "every validation-reading run counts, no exclusions"; N becomes **39** and §8's "38" is updated at the freeze);
  (ii) leave it out, recorded only in this sheet and the errata as a disclosed exception.
- **Orchestrator's recommendation:** register it.

**Decision:** **Register it** in the program registry as a validation-reading H1 probe; rule R1's count becomes **39** and the document's "38" (§0, §8, §9, §8.1) is updated at the freeze; no threshold changes.

### D2. The rename-instant reads of validation-period kline files (E-46, BACKTEST_PROTOCOL §10.7 item 10)

- **What happened:** to fix the exact effective instants of the three renames, the E-46 session read the silver 1h
  kline files of `EOSUSDT`, `MATICUSDT` and `FRONTUSDT` for the months 2024-08 … 2025-05 — validation-period months
  — outside any trial, using timestamps and volumes only (the last positive-volume bar: 2025-05-21, 2024-09-04,
  2024-08-23); no price path was used and no registry row exists for it. It is recorded in §10.7 item 10 and in the
  CSV's `source` column.
- **Options:** (i) an entry in `docs/HYPOTHESIS_H3_ERRATA.md` at its creation; (ii) the existing records suffice.

**Decision:** **An entry in `docs/HYPOTHESIS_H3_ERRATA.md`** at its creation, in addition to BACKTEST_PROTOCOL §10.7 item 10 and the CSV's `source` column.

### D3. Importing the train-only H3-dev rows into the program registry at the freeze

- **What exists:** the twelve calibration rows of §12.1 (`registry_rows.json`, E-47), the five E-45 pre-flight rows
  (`registry_rows_e45_preflight.json`), the twelve regenerated calibration rows and the five campaign rows of E-46
  (`registry_rows_e46.json`, `registry_rows_e46_campaign.json`) — 34 rows, all `H3-dev`, `reads_validation = 0`,
  window end 2021-01-31T23:59:59.999Z, outside rule R1's count. §13 item 2 requires that every H3 / H3-dev row of the
  registry has `reads_validation = 0` and names the calibration runs with their hashes.
- **Options:** (i) import all 34 (the complete development history); (ii) import the twelve of §12.1 and the five
  pre-flight rows (the ones the document cites); (iii) import nothing before the first decision-window trial and
  keep the exports as the record.

**Decision:** **Import all 34 rows** (the complete development history), each with `reads_validation = 0`, outside rule R1's count.

### D4. Where the decision-window campaign runs

- The program registry is `state/trials.db` of the main checkout (bootstrapped at 38 validation-reading rows plus
  `config/preregistration_h3.json` once it exists). The campaign (`scripts/experiments/run_h3_campaign.py --window
  decision --hypothesis-id H3 --risk-config config/risk/h3.yaml`, with or without `--exchange-step-sizes` per B6)
  runs from a clean checkout of the tagged commit, one lane after the first run has bootstrapped the registry, and
  every trial's git SHA must be the tag's. **Decision needed only if the user wants it elsewhere** (another machine,
  a worktree, the cloud).

**Decision (if any):** none — the campaign runs from the main checkout's program registry as described.

### D5. The `TRADIFI_PERPETUAL` exclusion exists in the document, not in the code (found 2026-10-26 while running the §13 checks)

- **What the document says:** §1.1 item 1, "it is a perpetual (not a settled history, not a delivery contract;
  `TRADIFI_PERPETUAL` excluded as above)"; §13 item 5, "the universe rule excludes the kind by name
  (`cts/data/symbol_universe.py`)".
- **What the code does:** nothing reads `contract_type`. The 212 stock and commodity perpetuals of
  `config/symbol_universe.csv` are `kind = perpetual` (the kind is classified from the name suffix), and the
  universe rule admits every `perpetual` with 60 days of history, 20 observations and a positive median.
- **Why it does not matter for the decision window and does matter later:** every `TRADIFI_PERPETUAL` row lists
  from 2025-12 onward, after the decision window ends (2025-05-31), so no decision-window run can contain one and no
  burn-in run or evidence file changes. The **test split (2025-06-01 → 2026-10-15)** is another matter: 179 of them
  have klines from 2026-08 or earlier and would pass the 60-day history rule inside the split, so the T13 run as the
  code stands would rank AAPLUSDT, AMZNUSDT and their like in the carry book — the opposite of what §1.1 says.
- **Options:** (i) **implement the exclusion before the freeze** (recommended): the universe loader or the rule
  refuses `contract_type = TRADIFI_PERPETUAL` by that field, with a test on the real universe file and a fixture
  row; no run changes (verified by the listing dates), the frozen text then matches the code; (ii) leave the code and
  amend §1.1 / §13 to say the exclusion is by listing date (true for the decision window only) and add the filter in
  the errata before any test-split run; (iii) both: implement now and record in the errata that it was absent while
  the calibration ran (it had no effect).
- **Orchestrator's recommendation:** (iii) — the code change is a few lines and a test, and the record stays honest.

**Decision:** **Option (iii)** — implement the `contract_type = TRADIFI_PERPETUAL` exclusion with a test before the freeze, and record in the errata that it was absent while the calibration ran and had no effect.

### D6. The orchestrator's second probe of 2026-10-24 (`probe-h3dev-train`; found while preparing the E-48 brief)

- **What it was:** the companion of D1's probe, made to confirm that a train-only `H3-dev` trial is admitted by the
  family guard: `buy_hold` on BTCUSDT alone, `--hypothesis-id H3-dev`, window 2021-03-01 → 2021-03-02 (two days of
  H1's train split, which lie **inside H3's decision window** 2021-02-01 → 2025-05-31), warm-up 8,760 bars, one fill,
  net +46.53 USD, on a scratch registry; `reads_validation = 0`. No carry logic, no universe, no H3 strategy ran, so
  no information about H3 came out of it; but §0's sentence "the decision window has been looked at by nothing of
  H3" is, to the letter, not true of this probe, which carried the H3-dev id. Rows in
  `state/orchestrator_probes_2026-10-24.json`.

**Decision (2026-10-28):** **Register it** as a train-only `H3-dev` row (outside rule R1's count) **and** record it in
`docs/HYPOTHESIS_H3_ERRATA.md`: a single-symbol `buy_hold` probe of the family guard read two decision-window days
before the freeze, without any H3 information; §0's sentence is made exact.

---

## Part E — what the freeze session does once this sheet is filled (no decisions; the checklist of §13)

1. Copies the decisions of Part A into the document: §3.3 (the scale, the pending block removed), §11 (the chosen
   option's text replaces the block), §8 (T9 as confirmed or amended), §0 / §9 (the decision to spend trials; N = 38
   or 39 per D1).
2. Confirms or amends Parts B and C in the document's wording and, where amended, in the code with its tests; moves
   each confirmed interpretation from BACKTEST_PROTOCOL §10.7 into the document's text or the errata, as the user
   prefers; brings §7's introductory paragraph up to date; records B6's answer in §8.1.
3. Verifies the §13 checklist items 1–5 on `main` (CI green, H1 tests unchanged, the frozen H1 files byte-identical
   to `b465873`, a fresh registry at the agreed N with every H3 / H3-dev row train-only, the three-place agreement of
   §2, §3, §5, §7 with the §8.1 block and the YAML files, `load_thresholds(require_match=True)`, the pre-flight
   paragraph, no `TRADIFI_PERPETUAL` listing inside the decision window).
4. Sets `registered_utc`, computes the SHA-256 of the committed file, writes `config/preregistration_h3.json` with
   the commit, imports it into the registry (`import_preregistration`), imports the rows of D3, creates
   `docs/HYPOTHESIS_H3_ERRATA.md` (empty, or with D2's entry), runs `check_test_unlock` with `require_hash=True` on
   a scratch marker only, tags `h3-frozen`.
5. Opens the PR on the user's word; after the merge the first decision-window trial is the two §9 decision runs,
   and E0, E2, E1, E3, E8 and E9 are evaluated on them before anything else is spent.

---

## Pre-freeze checks already run by the orchestrator (2026-10-26, `main` at `f512823`; the mechanical items 1–5 of the §13 checklist)

| § 13 item | Check | Result |
|---|---|---|
| 1 | E-45 and E-46 merged; CI on `main` | merged as `193725c` (PR #12) and `f512823` (PR #13); the CI workflow is `completed / success` on `f512823`, `193725c` and `4d860ea` |
| 1 | H1 tests unchanged and green | the full suite on `f512823`: 847 passed; ruff, ruff format and CI mypy (90 files) clean |
| 1 | the five frozen H1 files against `main` at `b465873` | `docs/HYPOTHESIS.md`, `config/preregistration.json`, `config/risk/phase1.yaml`, `config/registered_trials_h1.json`, `config/registered_trials_h1_audit.json` byte-identical; `docs/HYPOTHESIS_H2.md` and `bos_choch.pine` identical to `4d860ea` as well |
| 2 | `count_all()` on a fresh registry | 38 (`bootstrap_registry` on a scratch path; 38 across all splits; no `H3` / `H3-dev` row in a fresh registry; the 34 exported development rows of D3 are all `reads_validation = 0`, window end 2021-01-31T23:59:59.999Z) |
| 3 | three-place agreement and the not-looser rule | `tests/test_h3_preregistration.py` passes in the suite; `load_thresholds(docs/HYPOTHESIS_H3.md, require_match=True)` loads (family H3); `document_status` = draft, `registered_utc` = DRAFT, ceiling 80 |
| 4 | the pre-flight paragraph | present after §12.3 (line ~1087): two pre-flights under the complete `h3.yaml`, every §7.1–§7.6 action counted, all zero |
| 5 | no `TRADIFI_PERPETUAL` listing inside the decision window; "the universe rule excludes the kind by name" | **First half true, second half not in code.** 212 rows of `config/symbol_universe.csv` carry the contract type; every one has its first kline month in 2025-12 or later and none has an onboard date inside 2021-02-01 → 2025-05-31, so the decision window cannot contain one. But no code path mentions the contract type: the rows are `kind = perpetual`, `cts/data/symbol_universe.py` classifies by name suffix only (`perpetual` / `settled`), `scripts/build_universe_screen.py` and `cts/portfolio/universe.py` filter on that kind, and nothing reads `contract_type`. §1.1 ("`TRADIFI_PERPETUAL` excluded as above") is therefore a rule of the document, not of the code — see **D5** |

Items 6 (this sheet) and 7 (the freeze itself) are the open ones.

*Drafted by the orchestrator session on 2026-10-26 from the merged state of `main` (`f512823`, E-45 and E-46 in).
Every number above is quoted from the documents and evidence files named in the index; none is new analysis.*

---

## Executed (the E-48 session, 2026-10-28; branch `claude/e48-h3-freeze-b823f8` on `main` `f512823`)

One line per item: what was done and the commit that did it. Every change to `docs/HYPOTHESIS_H3.md` is in commit
`89ff601` (E-48 (7)); the record that pins that commit is `62728a0` (E-48 (8)); nothing in the document changes after it.

- **A1 — executed `89ff601`:** §3.3's pending block replaced by the decision (10,000 USD confirmed, a research setting,
  not a capital allocation, plan L.15 open, nothing re-run); the heading loses "DECISION PENDING"; §10 follows;
  §8.1 `research_scale_usd.status` = `decided_by_user_2026-10-28`.
- **A2 — executed `89ff601`:** §11's pending block replaced by Option A in force (the 12-month paper period when T1
  passes, its pre-registered reading, the paper path of plan E-28 built only if that outcome occurs, no live path);
  Option B recorded as not chosen; §8.1 `decisions_pending_user` is the record of the four decisions and their date.
- **A3 — executed `89ff601`:** §8's T9 paragraph states the series (the drawdown bootstrap on the outcomes between
  consecutive closes, the Sharpes on the protocol's series) and the confirmation.
- **A4 — executed `89ff601`:** §0's prior paragraph carries the decision to spend the §9 trials with the prior stated;
  §13 item 6 marked done with this sheet.
- **B1, B4, B5 — executed `ab0d86b`:** confirmed in one line each in `docs/BACKTEST_PROTOCOL.md` §10.7 (E-45 items 1,
  4, 5); the document's §7 introductory paragraph brought up to date in `89ff601` (the loader accepts the Phase-2
  keys; `h3.yaml` complete, hash `50a66f00…`; §12.3's first paragraph keeps `a7179837…`).
- **B2 — executed `89ff601` (+ `ab0d86b`):** §7.3 gains the post-exit reading, the trim rule (full closes smallest
  first, the partial cut on overshoot), the burn-in maxima 9.17 % / 6.41 % next to the current-net 3.0 % / 3.2 %, and
  that the limit will act on some decision-window days with every action recorded; the 10 % value unchanged.
- **B3 — executed `89ff601` (+ `ab0d86b`):** §7.4 gains the per-decision maxima (|Σ wβ| 0.374 / 0.393; BTC-equivalent
  exposure 9.91 % / 8.71 %) next to the ex-post β ≈ 0, the implemented reading and the same sentence about acting;
  value unchanged.
- **B6 — executed `b8fcf50` (code) and `89ff601` (document):** §8.1 `h3.execution_flags: {exchange_step_sizes: true}`;
  §3.3, §7 and §12.3 say decision-window runs pass the flag and the burn-in references stay as run;
  `cts/research/campaign_h3.py` / `scripts/experiments/run_h3_campaign.py` turn it on by default for a
  validation-reading window from that key (`--no-exchange-step-sizes` overrides, recorded), tested;
  `docs/RISK_POLICY.md` §8 and README follow (`ab0d86b`).
- **C1 — executed with A3** (`89ff601`; protocol item 1 confirmed in `ab0d86b`).
- **C2, C4, C5, C6, C7, C8, C10, C11, C12 — executed `ab0d86b`:** confirmed in one line each in
  `docs/BACKTEST_PROTOCOL.md` §10.7 (E-46 items 2, 4, 5, 6, 7, 8, 10, 11, 12); C10 also points at the errata entry (D2).
- **C3 — executed `89ff601`:** §4.2's phrase is "the 364 calendar days d − 364 … d − 1"; the interval
  `(d − 365, d − 1]` and the code unchanged; the protocol item records the decision (`ab0d86b`).
- **C9 — executed `ab0d86b`:** confirmed; the protocol item notes the count at the freeze (39) and that the fallback's
  37 Sharpes are unchanged (`probe-h1-val` records none); §8's rule R2 paragraph carries 7.6 at N = 39 / 8.4 at N = 72
  (`89ff601`).
- **C13 — executed `89ff601`:** §12 states that the calibration runs' window 2020-08-01 → 2021-01-31 (2,400-bar warm-up)
  lies inside the §8.1 `burn_in_window`, whose key stays.
- **C14 — nothing spent** (recorded in the protocol, `ab0d86b`, and in §13 item 2, `89ff601`).
- **D1 — executed `cf94be0` (registry), `94eebcb` (power), `ab0d86b` (protocol), `89ff601` (document):**
  `config/registered_trials_orchestrator_probes_2026-10-24.json` carries `probe-h1-val`; rule R1's count is 39 in §0,
  §8 (rule R1, the T2 row, rule R2's fallback), §9's table (69 / 87 / 105; N = 41 after an early FAIL), the power
  statement (N = 39 / 72 / 119 recomputed: `power_dsr_h3_e48.txt`), §8.1 `count_all_at_freeze`, §13 item 2, the
  protocol §5, and the tests that assert the count (`test_registry`, `test_harness`, `test_cli_symbol_sets`,
  `test_experiments`; `test_splits` and `test_universe_screen` assert bar and candidate counts, unchanged).
- **D2 — executed `600191b`:** `docs/HYPOTHESIS_H3_ERRATA.md` entry E1 (the rename-instant reads of validation-period
  kline files, timestamps and volumes only, no price path, no effect on any run).
- **D3 — executed `cf94be0`:** `config/registered_trials_h3_dev.json`, the 34 train-only rows from the four exports with
  E-45's stripping convention; a fresh registry: `count_all()` 39, 74 rows across all splits (39 + 34 + 1), no
  `H3` / `H3-dev` row reading validation (tested); builder `build_registered_trials_e48.py`.
- **D4 — nothing to do** (the campaign runs from the main checkout's program registry; the post-merge procedure is in
  the hand-over note and below).
- **D5 — executed `390db5e` (code), `600191b` (errata E2), `89ff601` (§1 Instruments pointer, §13 item 5):**
  `cts/data/symbol_universe.py` classifies a `TRADIFI_PERPETUAL` row as the kind `tradfi_perpetual` by the field,
  `registry_from_universe` refuses it; tests on the real file (212 rows, none admitted, none in the union, first
  klines ≥ 2025-12) and a fixture row; `config/universe_screen.json` unchanged.
- **D6 — executed `cf94be0` (the row), `600191b` (errata E3), `89ff601` (§0's sentence made exact):**
  `probe-h3dev-train` registered as a train-only `H3-dev` row outside rule R1's count.
- **Part E — executed:** steps 1–2 in `89ff601` / `ab0d86b` / `b8fcf50` / `390db5e`; step 3 verified on this branch
  (frozen H1 files byte-identical to `b465873`, `docs/HYPOTHESIS_H2.md` and `bos_choch.pine` to `4d860ea`,
  `docs/HYPOTHESIS_ERRATA.md` untouched; `load_thresholds(require_match=True)` loads the frozen document;
  `document_status` = frozen; a fresh registry at 39 with 35 train-only `H3-dev` rows); step 4 in `89ff601`
  (`registered_utc` 2026-10-28T00:09:16Z) and `62728a0` (`config/preregistration_h3.json`, SHA-256
  `b26f0299f32de13abaf32cd946202b9a9a6c73c10b60f04d9608bd36a176f62b` of the document at `89ff601`; imported at
  bootstrap; `check_test_unlock(require_hash=True)` passes on a scratch marker in `tests/test_h3_preregistration.py`,
  never against `config/test_split_opened.json`; the errata created with D2, D5, D6); the tag `h3-frozen` is the
  orchestrator's after the merge: `git tag -a h3-frozen 62728a0 -m "H3 pre-registration frozen 2026-10-28 (E-48)"`
  (the repository has no tag today; H1 was never tagged); step 5 is the orchestrator's (the PR on the user's word;
  then one idempotent bootstrap of the main checkout's `state/trials.db` imports the two row files and the H3 record:
  verified on a copy, 39 validation-reading rows, 75 rows across all splits with the audit's own train-only row,
  pre-registrations H1 and H3).
