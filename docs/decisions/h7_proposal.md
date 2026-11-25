# Proposal — a seventh family decided on unread data, ending in paper and small live trading, or none (2026-11-20)

**Status: for the owner's decision (section 8). Nothing here is pre-registered: no `docs/HYPOTHESIS_H7.md`, no
`config/preregistration_h7.json`, no trial; rule R1's count is 88, a fresh registry counts 88 / 275, and the test split
is locked.** It was written after E-71 (`docs/E71_REPORT.md`, merged as PRs #53 to #56) and follows
`docs/decisions/h6_proposal.md` (2026-11-07), whose item 1 the owner answered «توقف، E-58» ("stop, E-58"). The closing
record says how the search may reopen (`docs/decisions/program_closure.md` §7): only by a new proposal, with `N`
resumed at 88, every record disclosed, and a mechanism or data the earlier survey did not have, such as "the data after
2026-10-15, a window nobody has read, which grows by a year a year". This is that proposal. Every number below is
measured (source named) or a labelled assumption. **Nothing is a backtest result of a candidate: no family offered here
has been run on any window.** The evidence is `docs/decisions/h7_proposal_evidence/power_forward_h7.txt`, written by
the script beside it with the command on its first line: the gate's own arithmetic (`cts/validation/dsr.py`), the E6
machinery of `docs/decisions/h6_proposal_evidence/grid_kill_simulation.py` imported from its file, and simulations of
the proposed stages. It reads the committed registry rows and nothing else: no run, no market data.

**Recommendation in one paragraph.** **Do not open H7 now: stop, as the record stands**, for three reasons. First,
**no data nobody has read can tell a realistic strategy from noise within a time the owner can use.** On twelve months
the standard error of an annualised Sharpe ratio is 1.0, so T1 alone needs a measured 1.96; a true net Sharpe of 1 is
told from zero with even odds after 3.8 years of unread data and with four chances in five after 7.8 years; the
program's whole gate (T1, T2 at `N` ≥ 89, T11) needs 17 years at that Sharpe with even odds (with the registry's
spread for T2, no length is enough), and on 36 months a true Sharpe of 1 clears it with probability 0.4 to 0.7 %
(evidence (C), (D)). Second, **no candidate has evidence worth that wait**: five families gave no result that survived
its gate, E-71 found no strategy whose pooled Sharpe can be told from zero and no loss-control rule that passed, and its
two observations are train-split observations among many (section 2). Third, **live trading before a PASS would be a
departure from the program's design**, a paid experiment with a capped loss and not a finding (section 5.3). Stopping
costs nothing that waiting does not give back: forward data accumulate at one year a year for whoever freezes a
configuration later, and the test split stays locked. **One thing is recommended either way: protect the forward data
in code** (section 5.1 item 1). Today a window after 2026-10-15 belongs to no split: a trial on it is admitted as a
train-only trial is, under an id with no document or a decided one, and rule R1 does not count it. **If the owner
prefers to go on**, the family is **H7, betting against volatility, β-balanced (H6's outline, section 4), decided
on forward data only with the test split kept locked**: one configuration, `N` = 99 at its gate, paper trading from
2027-02-01 at the earliest, and **small live trading no earlier than 2029-02, and only if T1 passes on 24 months of
forward data**. That happens with probability 29 % at a true Sharpe of 1, 2.4 % at a true Sharpe of 0, and 11 to 22 %
at a Sharpe of 1 once the pre-freeze fragility kill is counted. The live book would be about 10,000 USD of equity with a
hard stop. **A PASS before 2030 is not a realistic outcome.**

---

## 1. What binds a seventh family

1. **The count.** Rule R1's `N` is **88** (H1 39, H3 48, H4 1, H5 0) and never resets (`docs/BACKTEST_PROTOCOL.md` §6;
   `program_closure.md` §3). T2's threshold is 0.05 while `N` ≤ 100 and 0.01 above it. The registry's 47
   full-window rows give rule R2's spread, sd **0.627** a year, and H3b's hourly returns give the moments (skew −0.13,
   kurtosis 15.8). `power_forward_h7.txt` (0) reads these exactly as `power_dsr_h6.py` did, and reproduces its
   requirements on the decision window (2.35 at `N` = 89 and 2.38 at 100, (B), as `power_dsr_h6.txt` (A) has them).
2. **R2's `V` has no value on a new window.** `V` is the variance of the full-window Sharpes of the committed rows that
   span the family's decision window. No row spans the test split or any window after it, and the gate refuses T2
   under the fallback scope (`cts/validation/gate.py`; `h6_proposal.md` §1 item 3). A forward family's document must
   therefore fix `V` before any read. Two readings are printed throughout: the registry's spread (sd 0.627), and the
   spread unskilled trials would have on the window itself (sd = its standard error). **With the registry's `V` the
   expected maximum of 99 unskilled trials is 1.58 whatever the window's length, so a true Sharpe below about 1.6
   does not clear T2 with even odds on any length of data** (evidence (B), (D)).
3. **E6 and E8 are level tests** (`program_closure.md` §6 items 1 and 2). On a flat true surface, E6 on the 12-month
   burn-in fires 56 to 86 % of the time at a true Sharpe of 1 on a 5 × 3 grid (`grid_kill_simulation.txt` (A),
   reproduced within 0.5 points in `power_forward_h7.txt` (E)). The record says E6 before the freeze is not to be
   dropped: "any change to it is a program-level decision to take before any family is drawn". This proposal is that
   point, and section 4 proposes a longer pre-freeze window, not a weaker rule.
4. **The closed documents are not reopened** (`program_closure.md` §7). H1 to H5 stay as recorded and their ids are
   locked by the guards (decided: H1, H3, H4; withdrawn H2; closed H5).
5. **The live path does not exist.** `Settings.live_trading_enabled` defaults to False and nothing reads it. No
   exchange client and no order path exist (`cts/execution/` holds `book.py`, `oms.py` and `sim.py`). The approval file
   and the CLI confirmation of the three planned live gates are not built, and `ccxt` is not a dependency
   (`pyproject.toml`). Option A of H3 and H4 (12 months of paper trading after an INCONCLUSIVE with T1 passing) was
   never reached, so no paper runner exists either (`program_closure.md` §4).
6. **Nothing in the code protects the data after the test split.** `config/splits.json` ends at
   2026-10-15T23:59:59.999Z. A window after it overlaps no split (`Splits.overlapping` returns nothing), so a harness
   records it as split `none` with `reads_validation` false: rule R1 does not count it, the test-split lock
   (`SilverStore.require_unlocked`, which asks `check_test_unlock` only of a span that touches the test split) does
   not see it, and `guard_family_may_register` admits it as it admits every train-only trial: under a draft, under an
   id with no document, and under the decided ids H1, H3 and H4 (E-60 admits their train-only trials); only H2 and H5
   refuse it, by their documents' status. `tests/test_h7_proposal.py` pins this as open. Nothing has used that path:
   every row a fresh registry restores ends before 2025-06-01.
7. **The store already holds two days of the forward data, and the record names a step that would fetch more.** On
   2026-10-18 the union's 1 h backfill took the daily files of 2026-10-01 … 10-17 for 188 active symbols, so the last
   bar of each is 2026-10-17 23:00. Its quality report counts flags over those bars with all others
   (`docs/DATA_NOTES.md` §8, `docs/data_quality_report_universe.json`). No strategy read them. `docs/DATA_NOTES.md` §5
   lists the follow-up "Re-run the backfill after 2026-11-01 so that 2026-10 funding (and the 2026-10 monthly files)
   exist". Run now, that would fetch and quality-check 2026-10-16 → 10-31. **It must not be run before a freeze, or
   before the owner decides that the forward option is given up** (section 3.2).
8. **The designer's forecasts ran ahead of the system twice** (`h6_proposal.md` §1 item 9). Read every "rough odds"
   below with that in mind.

---

## 2. Candidate mechanisms, their economic reason and the data each needs

"In the store" means the 237-symbol union's 1 h klines, mark klines and funding to 2026-09 (funding) and 2026-10-17
(klines). "Forward" means the same files after the freeze, fetched only after it.

| Candidate | Economic reason | Data it needs | What has already been read | Verdict for a forward family |
|---|---|---|---|---|
| **Betting against volatility, β-balanced** (H6's outline: long the lowest 30-day σ̂ quintile, short the highest, Σwβ = 0) | a low-risk / lottery premium: demand for high-volatility tokens bids them above their risk-adjusted value *(assumption; no literature reviewed, as `h6_proposal.md` §5 said)* | 1 h klines of the union, in the store to 2026-10-17; forward 1 h klines and funding; BTC's daily closes for β; no new dataset | no σ̂ ranking past 2021-01-31; on the burn-in, BTC in the low leg on 99.4 % of decisions, β 0.84 and 1.37, long share 58.6 %, f 0.142, turnover q 0.058 (`h6_proposal_evidence/burnin_facts.txt` (2), (3)). **Its main objection in H6 was the known path of the decision window** (BTC's share rising after 2022, public knowledge): on forward data nobody knows the path | **the candidate, if the owner goes on.** The cheapest book surveyed, nothing new in the store, the one objection forward data remove |
| **Positioning** (open interest, long/short ratios) | crowded leveraged positions unwind in cascades | Vision's `metrics` files, not in the store (a data task); they start 2020-09 for BTCUSDT and 2021-12 for most names (`h5_proposal.md` §2) | nothing: the program has never opened the files | **second.** On forward data the missing-burn-in objection is half removed: development on 2022-01 → 2024-01 (two years of the train split) and the decision forward. It costs a data task first, and the sign of the signal is an argument |
| **Order flow, the taker-buy share** (7-day share of taker-buy quote volume) | persistent aggressive demand | the silver klines' `taker_buy_quote_volume`, in the store, not on the loader's `Bar` | no strategy has read it; on the burn-in its top leg overlaps the 21-1 winners (2.76 of 6 names, chance 1.18) | **third**, as in `h6_proposal.md`: its mechanism gives no sign, and half of it is momentum |
| **BOS/CHoCH acted on late** (E-71's first observation) | the first hours after a break of structure give part of it back (stops taken, liquidity provided) *(assumption)* | 1 h klines of nine coins, in the store; forward klines | **E-71 Phase 4, train split only.** At lags of 1, 2, 4, 8 and 24 bars, `leg_following` moved from −0.39 to −0.27, −0.07, +0.10, −0.32 and +0.49, and `bos_entry_choch_exit` from −0.40 to −0.30, −0.14, −0.00, −0.12 and +0.41. Ten differences were read without a correction and the pattern is not monotone: "a **flag**, not a finding" (`E71_REPORT.md` §6.1, departure 9) | **not offered.** Any lag chosen now is chosen from that table, so it is post hoc. The two best cells (+0.49 and +0.41 at 24 bars) are the largest of the ten, and the rule lost in both periods (§9) |
| **Volatility-scaled entry size** (E-71's second observation) | size an entry by recent volatility so that a loss in a turbulent month weighs less | none new | **E-71 Phase 3 and the holdout, train split only.** On `bos_entry_choch_exit` the pooled Sharpe went from −0.40 to +0.07 (+0.47 [+0.08, +0.88]), failing the multiplicity line (p = 0.54). On the holdout year it was −1.22 → −0.92 and, on `leg_following`, −1.64 → −1.33: "consistent", and still a losing rule (`E71_REPORT.md` §5.3, §7.1) | **not a source of return.** It makes a losing rule lose less. The proposed book already sizes by volatility at the book level (σ_target 5 %, H3 §3.2) |
| **Funding carry, H3b exactly as frozen** (`rank_carry_buffered`) | leveraged longs pay a premium to the shorts | in the store; forward funding (monthly files only on Vision; the public REST endpoint for paper trading) | everything: 1.844 on the decision window, T2 p = 0.285, **E6 fired on the window's grid (a 36.5 % cliff) and T7 and T8 failed** (`gate_c_h3.md`); E-71's holdout year 1.62 [−0.37, 3.67], mostly funding (`E71_REPORT.md` §7.2) | **not offered.** Its fragility kill has already fired, so taking it forward means leaving out the kill that ended it: a loosening made after seeing the rule act (`program_closure.md` §6 item 6). And "H3b … is not re-offered under a new name" (`h6_proposal.md` §2) |
| **H4a or H5 forward** | momentum | in the store | H4a: E8 fired; H5: E6 on the burn-in, whose grid is read | **not offered**, for the same reason |
| **Stop** | none claimed | none | — | **recommended** |

---

## 3. Which unread data would decide it, and how long that takes

### 3.1 What is unread, exactly

| Data | Read by a strategy? | What has touched it |
|---|---|---|
| **Test split** 2025-06-01 → 2026-10-15, 502 days | no; the lock refuses any span that touches it, warm-up included (`cts/backtest/dataset.py`), and `config/test_split_opened.json` was never written | the ingestion: BTCUSDT on 2026-10-15 and the union on 2026-10-18, with their quality counts committed (flags per year, a 24-bar mark gap on 2026-06-29; `docs/DATA_NOTES.md` §2, §8). The funding-interval changes of 2025-12 and 2026-01 are committed in `docs/funding_intervals.json` (a switch to 1 h funding often follows funding at its cap *(assumption)*: a hint of stress for a carry book, less for a volatility book). Listing facts to 2026-10-18 (`DATA_NOTES.md` §6). **The designer, a language model whose training data runs to about mid-2026, knows much of the market's public path over it, and the owner lived through it** |
| **2026-10-16 → 2026-10-17** | no | ingested with the union and counted in its quality report (section 1 item 7) |
| **After 2026-10-17 23:00** | no | nothing in the program; the designer's training data ends before it. The owner sees the market as it happens, which cannot be avoided and cannot steer a configuration frozen before it |

### 3.2 The rule that keeps the forward data clean (to be written into the document, and binding before it)

* **No session fetches, opens or computes anything on a bar after 2026-10-15 before the freeze.** That means no backfill
  month after 2026-09 (not DATA_NOTES §5's re-run either), no daily file after 2026-10-17, no new listing or
  `exchangeInfo` snapshot, no price lookup, no statistic. Section 5.1 item 1 makes the code refuse it as well.
* **The forward window starts at the first 00:00 UTC on or after its earliest clean start, after the freeze tag.** The
  warm-up holds only bars after 2026-10-15, because the lock refuses a warm-up inside the test split. The universe and
  volatility rules need about 100 days (`docs/HYPOTHESIS_H3.md` §6), so the earliest start is **2027-02-01**, on
  108 days of warm-up, and the latest freeze for that start is 2027-01-31 (`power_forward_h7.txt` (H)). The frozen
  code reads the warm-up after the freeze.
* **Nothing frozen changes after the freeze.** The code, the configuration files, the risk and execution files, the
  readings and the dates stay as they are. A change ends that configuration's trial, which stays counted, and a new
  configuration's clock starts at its own freeze. Fixing the paper runner (not the strategy) changes no reading,
  because every reading is the harness's replay of the forward bars (section 4).
* **Readings happen on fixed dates only** (R12, R24, R36). The paper trader's P&L is visible every day, because paper
  trading cannot run blind. Seeing it decides nothing, and only the stops of the frozen risk file act on it.

### 3.3 The test split, or forward data only

| | The test split, read once at the freeze (path B) | Forward data only (path A) |
|---|---|---|
| Length now | 502 days, se **0.85**; T1 needs 1.67 | grows by a year a year; 12 months se **1.00**, T1 1.96; 24 months 0.71, 1.39; 36 months 0.58, 1.13 |
| Who has seen it | the ingestion's counts, the funding-interval facts, the listing; the designer's knowledge to about mid-2026; the owner | nobody, if section 3.2 holds |
| What it costs | **the program's only opening**, which `docs/HYPOTHESIS.md` §6 keeps for confirming a configuration that passed its validation criteria. Using it to decide a new family changes its role, a program-level decision. Its rows take `N` to **104** (section 4), so T2 is at 0.01 | calendar time only |
| What it buys | small live at the earliest at **R12 (2028-02)**, on T1 over 2.4 years: 33.7 % at a true Sharpe of 1 and 2.5 % at 0, against path A's 29.0 % and 2.4 % at R24 (`power_forward_h7.txt` (F)). That is twelve months sooner at about the same standard | a clean decision, and the test split kept for a later family |

**Proposed: forward only.** The test split stays locked. Spending the one opening buys a year and the same odds, on data
the designer partly knows.

### 3.4 How long a decision needs (`power_forward_h7.txt` (A), (C), (D))

| True net Sharpe | Years of unread data for T1 to pass with even odds | … with probability 80 % | … for the whole gate (T1, T2 with `V` of the window, T11; `N` = 99) with even odds | P(the gate passes on 36 months, `V` of the window) |
|---:|---:|---:|---:|---:|
| 0.5 | 15.4 | 31.4 | 69.6 | 0.0 % |
| 1.0 | **3.8** | 7.8 | 17.4 | **0.7 %** |
| 1.5 | 1.7 | 3.5 | 7.7 | 5.7 % |
| 2.0 | 1.0 | 2.0 | 4.4 | 23.8 % |
| 3.0 | 0.4 | 0.9 | 1.9 | 84.6 % |

**With 12 months the standard error of an annualised Sharpe is about 1** (`√(8760 / 8760)`; iid, as H1's bootstrap
widths confirmed). One year of data tells a strategy from noise only if its Sharpe is near 2 or above. On 36 months the
gate needs a measured **2.41** (T2 with the window's `V`; **2.54** with the registry's). For comparison only, and
**not offered**: counting the forward rows alone (`N` = 10, a loosening of R1) would still need 1.86 to 1.94 on 36
months ((B)). **The barrier is the length of the data, not the count.**

---

## 4. Family H7 in outline, if the owner goes on

**Why the id is H7.** `h6_proposal.md` gave "H6" to one design: betting against volatility on the decision window
2021-02-01 → 2025-05-31, with its own budget and kills (its §3.2). The owner answered "stop" to it, and the closing
record says of that outline that it "stays as the proposal's text and governs nothing". Reusing the id for a design
decided on other data, with other stages and another count, would make every "H6" in the records mean two things. Two
sets of tests point the same way. `tests/test_program_closure.py` pins that no `docs/HYPOTHESIS_H6*` and no
`config/*h6*` exists, as part of "nothing pre-registered after H5". `tests/test_decided_families.py` and
`tests/test_validation_needs_a_frozen_document.py` use `H6` and `H6-dev` as stand-ins for an id with no document. H7
appears in no file. H6 keeps its number as the declined outline, as H2 keeps its number withdrawn. H7's primary is the
mechanism the H6 outline named, and its document would say so.

| Element | Proposed rule (fixed in `docs/HYPOTHESIS_H7.md` before the freeze; *(assumption)* = a design choice stated there) |
|---|---|
| Universe, signal, legs, weights | H6's outline unchanged (`h6_proposal.md` §3.2): the 237-symbol union's causal daily universe (`top_n` 30, `min_history_days` 60), the 30-day realised volatility of daily closes, 6 + 6 legs, β-balanced on a 30-day trailing β to BTCUSDT (H7a). **One configuration only**: the dollar-neutral form is not taken forward, because each configuration on the window adds to `N` and to the readings' multiplicity |
| Sizing, costs, scale | σ_target 5 %, the allocator's basket estimator, the 00:00–01:00 UTC decision and the 01:00 fill, taker 0.04 %, 2 bp slippage, funding at every settlement; **10,000 USD with `config/execution/h3_research.yaml` and `config/risk/h3.yaml` unchanged**. On the burn-in that is about 139 USD per long name and 98 per short name. The smallest exchange minimum is 5 USDT, and BTCUSDT's is 50 (`DATA_NOTES.md` §6). A smaller book would need its own dust measurement before the freeze |
| Fragility, before the freeze | **E6 on a development window of the train split**, 2020-08-01 → 2024-01-31 (3.5 years, se 0.53): the 15-point grid of `h6_proposal.md` §3.2 (`lookback_days` {15, 21, 30, 42, 60} × `top_n` {24, 30, 36}), train-only and not counted, kill only. On a flat surface a true Sharpe of 1 fires it **24 to 62 %** of the time, against 56 to 86 % on the 12-month burn-in; a true Sharpe of 0 fires it 87 to 98 % of the time (`power_forward_h7.txt` (E)). The kill levels are unchanged; the window is longer. This replaces the burn-in grid and is put to the owner as the program-level choice section 1 item 3 describes. The window's path is known (H3 and H4 read 2021-02 → 2024-01 for other signals), which matters for a kill and not for a decision |
| The decision window | forward only, **2027-02-01 onward** (section 3.2); the test split stays locked |
| Readings (each the harness's replay of the forward bars, from a clean detached checkout of the frozen tag) | **R12** (2028-02): FAIL if the 12-month net Sharpe ≤ 0. **R24** (2029-02): FAIL unless T1 passes on 24 months (measured > 1.39) and the 2× and 3× cost replays stay positive; a pass is the earliest point at which small live may start. **R36** (2030-02): the gate, T1, T2 and T11 at `N` = 99 with T2's `V` fixed in the document as the stricter of its two readings (needs 2.54), T6 against the twin. PASS or FAIL |
| Baselines | the twin `naive_lowvol` (H6's) and the references `market_ew` and `btc_buy_hold`, replayed on the same forward bars at the final reading |
| The count | **`N` resumes at 88.** Rows that read forward data count as validation reads do (section 5.1 item 1), each replay included: the paper trial (1), R12's replay (1), R24's at 1×, 2× and 3× costs (3) and R36's six (those three, the twin and the two references) give **`N` = 99 at the gate**, under 100, so T2 is at 0.05. On path B the paper trial, the test split's six, R12's three and R24's six give **104**, and T2 is at 0.01. The proposed ceiling is **20 rows that read forward or test data (`N` ≤ 108)**, leaving slack for a crashed run, as H3's two were |
| What a FAIL does | closes H7. The forward data stay available to a later family from its own freeze |

**What the stages do to a family whose true net Sharpe is known** (`power_forward_h7.txt` (F); an upper bound: the cost
re-runs, T6, the tracking rule and every operational stop are left out):

| Probability, path A | true Sharpe 0 | 0.5 | 1.0 | 1.5 | 2.0 | 3.0 |
|---|---:|---:|---:|---:|---:|---:|
| continues at R12 | 50.0 % | 69.2 % | 84.0 % | 93.3 % | 97.7 % | 99.9 % |
| **small live may start at R24** | **2.4 %** | 10.4 % | **29.0 %** | 56.0 % | 80.3 % | 98.8 % |
| the same, with E6 on the development window first | 0.1 – 0.3 % | 1.3 – 4.4 % | **11.0 – 22.0 %** | 37.7 – 53.0 % | 70.8 – 79.7 % | 98.0 – 98.8 % |
| PASS at R36 (T2 with the registry's `V`, as proposed; with the window's: 0.7 % at 1.0, 23.7 % at 2.0) | 0.0 % | 0.0 % | **0.4 %** | 3.6 % | 17.6 % | 79.1 % |

---

## 5. The paper-trading stage and small live trading

### 5.1 The engineering that does not exist today (a list of work, not code; each item a task with its own tests)

*Before the freeze, needed on either path:*

1. **The forward-data guard** (needed even if the owner stops; a few days). A window that ends after 2026-10-15 is
   refused by the loader, both harnesses and `scripts/backfill.py` unless a frozen, undecided document governs it and
   declares a forward window that starts at or after its freeze. Such a trial is counted by rule R1 as a validation
   read is. The store's bars of 2026-10-16 and 10-17 are treated the same way. It only refuses more: every row of a
   fresh registry ends before 2025-06-01, so 88 / 275 do not move. `config/splits.json` is protected, so the boundary
   is read from it (the test split's end), not written into it. The existing tests are measured first, with a logging
   probe that refuses nothing (`changing-pinned-behaviour` skill), because some may use dates after 2026-10-15.

*Before the freeze, if the owner goes on:*

2. **The H7 strategy code**: `cts/strategies/lowvol.py` (H7a and `naive_lowvol` on `RankedLegsStrategy` and
   `RealisedVolatility`, the causal β), its configuration files, the runner's `H7_SPEC`, and causality, determinism and
   golden tests, as `h6_proposal.md` §4 scoped for its E-58 (one session).
3. **The document, the development grid and the freeze**: `docs/HYPOTHESIS_H7.md` with H4's structure. It contains the
   provenance of section 6 and the rules of sections 3.2 and 4, with the R12, R24 and R36 readings, `V`, the count and
   the ceiling written in its §8.1 block. Then the 15-point E6 grid on the development window (train-only, under
   `H7-dev`; a 4.3-year run of 237 symbols took 37 to 106 minutes on the 8 GB Mac, so about 9 to 27 hours of
   compute), the envelope pre-flight, the freeze sheet, the tag and `config/preregistration_h7.json` (two sessions).
   If E6 fires, H7 closes here at no counted trial, as H5 did.
4. **Forward ingestion**: a mode of the backfill that fetches only after the freeze tag, the daily kline and mark files
   (Vision publishes them the next day) and the monthly funding files (Vision publishes no daily funding), with the
   integrity checks fixed in the document. A reading waits for its month's funding file (one session).

*During the first year (path A), so that tracking can be measured:*

5. **The paper runner**: a process that, at each decision hour, builds the frozen strategy's targets through the same
   strategy, risk engine and OMS code. It fills on `SimulatedExchange` at the next open with the cost model, from
   public data only (GET-only REST for klines and funding, as `cts/data` does today), and writes every fill, settlement
   and decision to the paper trial. It persists its state so that a restart resumes, fails closed on a data gap or a
   clock fault, follows a delisting window as the backtest does, and alerts the owner. **It needs an always-on host**:
   the owner's Mac sleeps on battery, as it did during the union's backfill (`DATA_NOTES.md` §8). Two to three sessions.
6. **The tracking check**: the paper trial against the harness's replay of the same bars, at most 2 bp of equity a day
   on average (H3 §11's figure). Failing it is an engineering failure, not a verdict, and it keeps small live from
   starting.

*Before small live (only after R24 passes, and on the owner's word):*

7. **A venue precondition only the owner can settle**: whether they may open and trade a Binance USDⓈ-M account where
   they live (the venue's terms, its identity checks, and any sanctions or local law that apply). This proposal cannot
   check it. If the answer is no, paper trading is the end point on this venue.
8. **An exchange client and an order path**: the `ccxt_adapter` that `cts/execution/oms.py` names "later", or a signed
   REST client. Either is a dependency or security decision to propose first (rule 6). It needs idempotent client
   order ids, rate limits, partial fills and rejects, the step and minimum-notional rules, the one-way position mode
   and the margin mode, and the funding settlement record.
9. **Reconciliation**: venue snapshots against the book, fail-closed, never auto-correcting; the caller halts
   (`oms.py`'s docstring, plan D.4).
10. **The three live gates, built**: the boolean (it exists), a signed approval file and a CLI confirmation (planned,
    not built: `.env.example`). Also a kill switch that flattens and stops, which the owner can work by hand and the
    risk engine can trigger.
11. **Credentials, handled only by the owner.** The owner creates the API key on the exchange: trade-only, withdrawals
    disabled, IP whitelist, on a sub-account that holds only the trading capital. The owner writes it into `.env` on
    the host (gitignored), where the code reads it as a `SecretStr` (`cts/config/settings.py`). No session sees,
    prints, logs, reads or commits the key, and none enters it anywhere.
12. **A month on the venue's testnet** with the full order path, before any real order.

### 5.2 The rules of the paper stage, fixed in advance

Duration: **24 months before any live order** (path A). Paper trading starts with the forward window, or as soon as item
5 runs. The readings never depend on it, because they are the harness's replay. Kills: R12 and R24 as in section 4; a
configuration change (section 3.2); the frozen risk file's own stops, which act in the replay as in every run. Neither a
pass nor a kill can come from looking at the paper P&L between the reading dates.

### 5.3 Small live, and what it is

* **What it is.** The program's design admits live trading only after a PASS. In H3 and H4 an INCONCLUSIVE unlocked
  paper trading with "no live path". **Small live after R24 is a departure from that design and the owner's decision
  alone.** It is a paid experiment: it measures real fills and costs against the model, and it says little about the
  edge that the forward replay does not already say.
* **Size and loss.** The research scale, about **10,000 USD** of equity, holds about 1,400 USD of gross positions at
  σ_target 5 %. At a true Sharpe of 0 the mean year is 0 and nineteen years in twenty end above −8.2 % (about
  −820 USD). A permanent stop at **10 %** of the starting equity (operator-only resume, which is a new decision) is
  reached in 3.4 % of years and caps the year near −10 %. At twice the design's volatility
  the stop is reached in 29.7 % of years (`power_forward_h7.txt` (G), normal and fat-tailed daily returns alike).
  **The larger risk is not the strategy: the whole deposit sits with the venue**, whose failure or a frozen account
  loses it whatever the book does.
* **Its own rules.** Twelve months, the stop above, reconciliation breaks halting it, and live fills tracked against the
  replay. It ends at R36. A PASS lets the owner consider a larger size, as a new decision; a FAIL ends it.

---

## 6. Provenance: what has been seen, and the honest prior

**What the designer knows**, to be disclosed in H7's §0 as `h6_proposal.md` §5 disclosed its own. The whole record of
`program_closure.md` (H1 to H5, every grid, year, regime and E8 name, the decision window read by H1, H3 and H4, the
burn-in by 187 development rows). E-71's 1,672 train-split runs: the per-coin and book results 2020-02 → 2024-01, the
holdout year, the lag table and the volatility-scaling cells of section 2 (`E71_REPORT.md`). H6's burn-in facts for this
very signal (`burnin_facts.txt`, 2020-01 → 2021-01, no forward return). The test split's integrity counts and listing
facts (section 3.1). **A language model's general knowledge of the market's public path to about mid-2026**, which
covers the decision window and much of the test split and none of the forward window. **No σ̂ ranking, β or volatility
statistic of any name after 2021-01-31 has been computed by anything in the program**, this proposal included.

**The honest prior.** (a) The low-risk premium is documented in equities and contested in crypto *(assumption; not
reviewed)*. (b) After five families the program's own reading is that carry showed the strongest result and did not
survive its gate, momentum's spread sat in three names, and nothing else was read. (c) E6 before the freeze comes first
(section 4). (d) Six names a side have dispersed outcomes, E8's disguise. (e) A short leg of high-volatility alts pays
funding when they are crowded long and gains from collapses (E3, E9). (f) Costs are not the risk (q 0.058). (g) **The
designer's judgement, stated as such, with section 1 item 8 behind it:**

| Outcome if H7 runs | When it is known | Cost | Rough odds |
|---|---|---|---|
| E6 fires on the development window; closed at no counted trial | 2027-01 | items 1 to 3, about 9 to 27 h of compute | about one in two |
| FAIL at R12 or at R24 (T1 on 24 months not passed) | 2028-02 or 2029-02 | also items 4 to 6, and two to three years of the paper runner's upkeep | about two in five |
| R24 passes, small live starts, FAIL at R36 | 2030-02 | also items 7 to 12, and the live loss (section 5.3) | about one in twenty |
| PASS at R36 | 2030-02 | the same | well under one in a hundred |

**The case against stopping, stated fairly.** Freezing now costs a few sessions, and every year without a frozen
configuration is a year of clean data unused. The program has never asked a question on data nobody could have known,
and H7 would be the first. Paper trading teaches what no backtest can (fills, outages, the host, the owner's own
discipline), and the live stage is capped. **Why the recommendation still falls on stopping:** the clean data come back
to whoever freezes later (only their start date moves), the question H7 asks is answered at a true Sharpe of 1 with
odds near one in four at best by 2029, and the live end point, the reason for asking, would rest on a T1 that a
zero-edge book passes one time in forty.

---

## 7. What this proposal does not decide

Real capital and the owner's risk tolerance. Whether the venue may serve the owner (section 5.1 item 7). Any change to
the program's thresholds, kill levels or rule R1 (none is proposed, and the comparison row with `N` = 10 is labelled
not offered). Whether the test split is ever opened (section 3.3 proposes not). The task numbers, which are the
orchestrator's to assign (E-71 was the last used). The literature on any mechanism, which the prior declines to assert.
Positioning's data task, offered second and not costed here beyond "one data task".

---

## 8. Decisions needed from the owner

1. **Open H7 at all?** *(Recommended: no. The record stands: H1, H3 and H4 FAIL, H2 withdrawn, H5 closed, `N` = 88, the
   test split locked. Items 3 to 6 are then moot.)*
2. **The forward-data guard (section 5.1 item 1), whatever item 1's answer?** *(Recommended: yes. It only refuses more,
   moves no count, and keeps the program's one renewable source of clean data from being read by accident. Until it is
   built, no session runs a backfill that fetches anything after 2026-10-15, `DATA_NOTES.md` §5's re-run included.)*
3. **If yes to item 1: forward data only, or the test split too?** *(Recommended: forward only. The test split's single
   opening stays for confirming a configuration that passed, as `docs/HYPOTHESIS.md` §6 has it.)*
4. **If yes: which mechanism?** *(Recommended: betting against volatility, β-balanced, one configuration (section 4).
   Alternatives: positioning, after a data task; the taker-buy share.)*
5. **If yes: the pre-freeze fragility rule.** E6 on the 3.5-year development window instead of the 12-month burn-in,
   kill levels unchanged. *(Recommended: yes, as a program-level choice made before the family is drawn, never after a
   run.)*
6. **If yes: the end point.** Small live after R24 with T1 passing, at the research scale with a 10 % permanent stop
   (recommended *if* the owner wants a live end point at all); or paper trading as the end point; or small live after
   R12 (not recommended: half of all zero-edge books continue at R12).

Item 1 decides everything except item 2. On "no", the only task this proposal leads to is item 2's guard, if the owner
wants it. On "yes", items 3 to 6 must be in the document before the freeze or not at all, and the freeze must come by
2027-01-31 for the window to start on 2027-02-01.

---

**Item 1 decided (2026-11-20).** On 2026-11-20 (UTC) the owner answered item 1 of section 8 ("Open H7 at all?") with
**«نه، توقف»** ("no, stop"), to the orchestrator session; relayed and recorded by the orchestrator session. **H7 is not
opened**: no `docs/HYPOTHESIS_H7.md` is drafted, no `config/preregistration_h7.json` is written and no trial is
registered under `H7` or `H7-dev`. Rule R1's count stays **88**, a fresh registry counts **88 / 275**, and the test
split stays locked. The program's record stands as `docs/decisions/program_closure.md` states it. Items 3 to 6 of
section 8 are moot, as item 1 said they would be. **Item 2, the forward-data guard of section 5.1 item 1, is not decided**: the
owner has not answered it, and nothing is built. Until it is decided or built, no session fetches, opens or reads a bar
after 2026-10-15, the re-run of the 2026-10 backfill that `docs/DATA_NOTES.md` §5 lists included (section 3.2). The
status line at the top of this file is of its date. Nothing above this block changes: `tests/test_h7_proposal.py` pins
the text above it by its SHA-256.

**Item 2 decided and built (2026-11-21, E-72).** The orchestrator session asked **«نگهبان داده‌های بعد از ۱۵ اکتبر
۲۰۲۶ ساخته شود؟»** ("shall the guard on data after 2026-10-15 be built?"), and on 2026-11-21 (UTC) the owner answered
**«بله، بساز»** ("yes, build it"); relayed and recorded by the orchestrator session. **Item 2 is decided, and the guard
of section 5.1 item 1 is built at E-72.** A window that ends after the test split's end (read from
`config/splits.json`, 2026-10-15T23:59:59.999Z) is refused by the loader, by both harnesses before a trial is
registered, by `python -m cts.backtest` (exit 3) and by `scripts/backfill.py` (exit 3; the 2026-10 monthly files and
the re-run that `docs/DATA_NOTES.md` §5 lists included), and `cts.data.binance_vision.download` fetches no file past
it. The exception that section 5.1 item 1 allowed, a frozen, undecided document that declares a forward window, is not
built: H7 was not opened and no document format declares one, so the guard refuses such a window under every id; a
family that wants forward data needs its own task to add the declaration, its parser rule and its count under rule
R1. The record is the dated E-72 block of `docs/decisions/program_closure.md` §9, and the tests are
`tests/test_forward_data_guard.py`; the pin of section 1 item 6 that `tests/test_h7_proposal.py` held as open is
moved, with its reason. Rule R1's count stays **88**, a fresh registry counts **88 / 275**, and the test split stays
locked. The block of 2026-11-20 above is of its date. Nothing above this block changes.

**Items 1, 3, 4, 5 and 6 decided, and H7 opened (2026-11-25, E-75).** All of what follows happened on 2026-11-25 (UTC,
the orchestrator session's clock), in the orchestrator session, which relayed and recorded it. The owner asked
**«خب الان سیستم به اون بلوغ برای معامله رسیده؟»** ("so has the system now reached the maturity for trading?"). The
orchestrator session answered no: no family passed, the test split was never opened, and there is no exchange client
or order path. The owner wrote **«یکاری کن که اوکی بشه»** ("do something so that it becomes OK"). The orchestrator
session answered that no change can make a failed strategy pass, that the only honest route is this proposal, and that
opening H7 needs an exception to E-72's guard, for H7's frozen document only, and asked whether to reopen H7 as the
route to trading. **Item 1.** The owner answered **«H7 را باز کن»** ("open H7"). The block of 2026-11-20 above, the
owner's «نه، توقف» ("no, stop") to the same item, stays as of its date. The orchestrator session then asked items 3 to
6 as multiple-choice questions, each listing this proposal's recommendation first, marked «پیشنهادی» ("recommended"),
and the owner chose: **item 3**, «H7 روی کدام داده تصمیم بگیرد؟» ("on which data does H7 decide?"):
**«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)"), so the test split stays locked; **item 4**,
«کدام سازوکار؟ (فقط یک پیکربندی قفل می‌شود)» ("which mechanism? (only one configuration is frozen)"):
**«ضد نوسان، β-خنثی (پیشنهادی)»** ("against volatility, β-neutral (recommended)"), that is betting against volatility,
β-balanced, one configuration (section 4); **item 5**, «آزمون شکنندگی پیش از قفل (E6) روی کدام پنجره؟» ("on which
window is the pre-freeze fragility test (E6)?"): **«پنجره‌ی ۳٫۵ ساله (پیشنهادی)»** ("the 3.5-year window
(recommended)"), that is E6 on the development window 2020-08-01 → 2024-01-31 with the kill levels unchanged; **item
6**, «نقطه‌ی پایان H7 چه باشد؟» ("what is H7's end point?"): **«معامله‌ی کوچک بعد از R24 (پیشنهادی)»** ("small trading
after R24 (recommended)"), that is small live trading after R24 only if T1 passes on 24 months, at about 10,000 USD
with a 10 % permanent stop. The option's text told the owner that it also requires them to be legally able to hold a
Binance futures account where they live, which only the owner can settle (section 5.1 item 7); this answer does not
settle it. The orchestrator session started task E-75 on these answers and assigned its number; the owner wrote
nothing else for it. **H7 is opened.** **What that does not do yet.** No `docs/HYPOTHESIS_H7.md` is drafted, no
`config/preregistration_h7.json` is written, and no trial is registered under `H7` or `H7-dev`. Rule R1's count stays
**88**, a fresh registry counts **88 / 275**, and the test split stays locked. **The date.** The freeze must come by
2027-01-31 for the forward window to start on 2027-02-01 (sections 3.2 and 8). **Section 3.2's rule binds from now**:
no session fetches, opens or computes anything on a bar after 2026-10-15 before the freeze, which means no backfill
month after 2026-09 (`docs/DATA_NOTES.md` §5's re-run included), no daily file after 2026-10-17, no new listing or
`exchangeInfo` snapshot, no price lookup and no statistic; the forward window starts at the first 00:00 UTC on or
after its earliest clean start, after the freeze tag, with a warm-up of bars after 2026-10-15 only; nothing frozen
changes after the freeze; and readings happen on fixed dates only. **What E-75 builds.** The exception that section
5.1 item 1 allowed and the block of 2026-11-21 left unbuilt: a frozen document may declare a forward window in its
§8.1 block, and a trial under it is admitted past the test split's end and counted under rule R1 as a validation read
is (the E-75 block of `docs/decisions/program_closure.md` §9). No document declares one until H7's freeze, so today
it admits nothing. The status line at the top of this file and the blocks above are of their dates.
Nothing above this block changes.
