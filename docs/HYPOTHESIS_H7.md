# Pre-registration — hypothesis family H7 (betting against volatility, β-balanced, across Binance USDⓈ-M perpetuals, decided on forward data)

**Status: DRAFT (E-78, 2026-11-30); not frozen.** `registered_utc` is `"DRAFT"` in section 8.1; no
`config/preregistration_h7.json` exists, no tag has been made and no freeze sheet has been written. No trial has been
registered under `H7` or `H7-dev`, rule R1's count is **88**, a fresh registry counts **88 / 275**, and the test split is
locked. The document governs H7 runs as a draft (`cts/validation/families.py`: `--hypothesis-id H7` and `H7-dev` resolve
to this file, and its ceiling of section 9 binds from the first validation-reading trial under `H7`). **As a draft it
admits no validation read and no forward read**: the family guard refuses a validation-reading trial under a document that
is not frozen (`cts/backtest/splits.py::guard_family_may_register`), and the forward window that section 8.1 declares
governs nothing until the document is frozen and parses (`cts/validation/hypothesis_doc.py::ForwardWindow`: "A draft may
declare one; it admits nothing until it is frozen and parses"), so every window past the test split's end keeps E-72's
refusal word for word. What a draft admits is train-only work under `H7-dev`: the development grid of section 2, a kill
and nothing else. Every number below is taken from `docs/decisions/h7_proposal.md` (the design this document fixes), its
evidence `docs/decisions/h7_proposal_evidence/power_forward_h7.txt`, the code (`cts/strategies/lowvol.py`,
`cts/research/campaign_h7.py`, `cts/research/experiments.py`, `cts/validation/gate.py`, the configuration files), or a
document this one carries a value over from, with the section named. **Where those sources do not settle a point, this
draft does not settle it either: section 12 lists each such point as a question for the owner**, and section 8.1 marks it
`pending_owner`. **No number in this document is a result of any H7 strategy on any window**: no H7 rule has been run.

**The owner's decisions to date** (all relayed and recorded by the orchestrator session in the dated blocks of
`docs/decisions/h7_proposal.md`; quoted in section 0.2): on 2026-11-20 «نه، توقف» ("no, stop") to item 1; on 2026-11-21
«بله، بساز» ("yes, build it") to item 2, the forward-data guard (E-72); on 2026-11-25 «H7 را باز کن» ("open H7") to item
1 and the proposal's recommendation on items 3 to 6: forward data only with the test split locked; betting against
volatility, β-balanced, one configuration; E6 on the 3.5-year development window with the kill levels unchanged; small
live trading after R24 only if T1 passes on 24 months, at about 10,000 USD with a 10 % permanent stop.

**At the freeze (section 13 has the checklist), which must come by 2027-01-31 for the forward window to start on
2027-02-01** (proposal §3.2, §8): the development grid of section 2 has run and E6 has not fired; the owner has answered
the freeze sheet, including section 12; `registered_utc` is set, the SHA-256 of the committed file is recorded in
`config/preregistration_h7.json`, the registry imports it next to the earlier families' records, the train-only `H7-dev`
rows are imported, and the tag `h7-frozen` follows the merge. Only then may a trial under `H7` read a bar after
2026-10-15. **If E6 fires on the development grid, H7 closes there at no counted trial, as H5 did** (proposal §5.1 item
3). Sections 1–12 are never edited after the freeze; deviations go to `docs/HYPOTHESIS_H7_ERRATA.md`, dated and
measured. Thresholds are never loosened for H7 (plan G.6; `cts/validation/gate.py::looser_than_h1` refuses this file if
any H1 criterion or kill level is looser); a family that cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds), H.3–H.5 (risk limits), J (kill
experiments), K.1/K.3 (paper trading, operator tiers). Evidence references: `docs/decisions/h7_proposal.md` (this
family's design, its §3.2 the forward-data rule, its §4 the outline, its §5 the paper and live stages, its §6 the
provenance, its §8 and dated blocks the owner's decisions), `docs/decisions/h7_proposal_evidence/power_forward_h7.txt`
(the arithmetic), `docs/decisions/h6_proposal.md` §3.2 (the outline of the universe, signal, legs, weights and grid that
H7 takes unchanged) and §5 (its provenance), `docs/decisions/program_closure.md` §3, §6 and §7 (the count, the methods
record and the rules for reopening the search), `docs/HYPOTHESIS_H3.md` and `docs/HYPOTHESIS_H4.md` (the universe,
harness, envelope, costs, thresholds and restatements carried over; H4 the structure of this document),
`docs/HYPOTHESIS_H5.md` (the volatility signal's code and the warm-up arithmetic), `docs/BACKTEST_PROTOCOL.md` §5–§7.

---

## 0. Scope and provenance (read this first)

### 0.1 What this family is, and why its id is H7

Family H7 asks whether a book **long the lowest-volatility names and short the highest-volatility names of the causal
daily universe, balanced so that its trailing β to BTCUSDT is zero**, earns a positive net return on data that nobody had
seen when it was frozen. The mechanism is a low-risk or lottery premium: demand for high-volatility tokens bids them
above their risk-adjusted value *(the proposal's assumption; no literature reviewed, as `h6_proposal.md` §5 said)*. The
design is the outline `docs/decisions/h6_proposal.md` §3.2 drew for "H6", which `h7_proposal.md` §4 takes unchanged for
the universe, signal, legs and weights, with **one configuration only** (H7a `lowvol_beta_balanced`): the dollar-neutral
form is not taken forward, "because each configuration on the window adds to `N` and to the readings' multiplicity".

Why the id is H7 (`h7_proposal.md` §4): the owner answered "stop" to the H6 outline, and the closing record says it
"stays as the proposal's text and governs nothing"; reusing the id for a design decided on other data, with other stages
and another count, would make every "H6" in the records mean two things. H6 keeps its number as the declined outline,
as H2 keeps its number withdrawn; `tests/test_program_closure.py` pins that no `docs/HYPOTHESIS_H6*` exists.

**What is new against every earlier family is the data, not the mechanism**: H7 is decided on bars after 2026-10-15,
which no strategy, statistic or session of the program has read (section 6). The closing record admits a reopening on
exactly that ground: "the data after 2026-10-15, a window nobody has read, which grows by a year a year"
(`docs/decisions/program_closure.md` §7).

### 0.2 The owner's words

Quoted from the dated blocks of `docs/decisions/h7_proposal.md`, each relayed and recorded by the orchestrator session:

- **2026-11-20, item 1 ("Open H7 at all?")**: **«نه، توقف»** ("no, stop"). That block stays as of its date.
- **2026-11-21, item 2 (the forward-data guard)**: asked «نگهبان داده‌های بعد از ۱۵ اکتبر ۲۰۲۶ ساخته شود؟» ("shall the
  guard on data after 2026-10-15 be built?"), the owner answered **«بله، بساز»** ("yes, build it"); E-72 built it.
- **2026-11-25.** The owner asked **«خب الان سیستم به اون بلوغ برای معامله رسیده؟»** ("so has the system now reached the
  maturity for trading?"); the orchestrator session answered no. The owner wrote **«یکاری کن که اوکی بشه»** ("do
  something so that it becomes OK"); the orchestrator session answered that no change can make a failed strategy pass,
  that the only honest route is the proposal, and that opening H7 needs an exception to E-72's guard, for H7's frozen
  document only. **Item 1**: **«H7 را باز کن»** ("open H7"). **Item 3**, «H7 روی کدام داده تصمیم بگیرد؟» ("on which data
  does H7 decide?"): **«فقط داده‌ی آینده (پیشنهادی)»** ("forward data only (recommended)"), so the test split stays
  locked. **Item 4**, «کدام سازوکار؟ (فقط یک پیکربندی قفل می‌شود)» ("which mechanism? (only one configuration is
  frozen)"): **«ضد نوسان، β-خنثی (پیشنهادی)»** ("against volatility, β-neutral (recommended)"). **Item 5**, «آزمون
  شکنندگی پیش از قفل (E6) روی کدام پنجره؟» ("on which window is the pre-freeze fragility test (E6)?"): **«پنجره‌ی ۳٫۵
  ساله (پیشنهادی)»** ("the 3.5-year window (recommended)"), that is E6 on the development window 2020-08-01 → 2024-01-31
  with the kill levels unchanged. **Item 6**, «نقطه‌ی پایان H7 چه باشد؟» ("what is H7's end point?"): **«معامله‌ی کوچک
  بعد از R24 (پیشنهادی)»** ("small trading after R24 (recommended)"), that is small live trading after R24 only if T1
  passes on 24 months, at about 10,000 USD with a 10 % permanent stop. The option's text told the owner that it also
  requires them to be legally able to hold a Binance futures account where they live, which only the owner can settle
  (proposal §5.1 item 7); **this answer does not settle it** (section 10.3).

The owner wrote nothing else for E-75, and this draft (E-78) was started by the orchestrator session on the owner's
«ادامه بده» ("continue") of 2026-11-25, after PRs #60 and #61 were merged.

### 0.3 What the designer knows (proposal §6, disclosed as `program_closure.md` §7 requires)

- **The whole record of `docs/decisions/program_closure.md`**: H1 to H5, every grid, year, regime and E8 name; the
  decision window 2021-02-01 → 2025-05-31 read by H1 (its last 16 months, the validation split), H3 and H4; the burn-in
  2020-02 → 2021-01 read by 35 `H3-dev`, 83 `H4-dev` and 69 `H5-dev` rows. Rule R1's 88 validation-reading trials are
  39 (H1) + 48 (H3) + 1 (H4) + 0 (H5) (`program_closure.md` §3).
- **E-71's 1,672 train-split runs** (`docs/E71_REPORT.md`): the per-coin and book results 2020-02 → 2024-01, the holdout
  year, the lag table and the volatility-scaling cells (`h7_proposal.md` §2). The development window of section 2
  (2020-08-01 → 2024-01-31) lies inside what E-71 and the H3 and H4 decision runs read for other signals: **its path is
  known**, "which matters for a kill and not for a decision" (proposal §4).
- **H6's burn-in facts for this very signal** (`docs/decisions/h6_proposal_evidence/burnin_facts.txt`, 2020-01 →
  2021-01, train-only, no forward return): BTCUSDT in the low-σ̂ leg on 99.4 % of 156 full-universe decisions; the legs'
  mean β 0.84 (low) and 1.37 (high); the long leg's share 58.6 %; ex-ante f 0.142; turnover q 0.058 (`(2)`, `(3)`).
  **No σ̂ ranking, β or volatility statistic of any name after 2021-01-31 has been computed by anything in the program**,
  the proposal and this draft included.
- **The test split's integrity counts and listing facts** (proposal §3.1): the ingestion of BTCUSDT on 2026-10-15 and of
  the union on 2026-10-18 with their quality counts (`docs/DATA_NOTES.md` §2, §8), the funding-interval changes of
  2025-12 and 2026-01 (`docs/funding_intervals.json`), the listings to 2026-10-18 (`DATA_NOTES.md` §6). The store also
  holds the union's bars of 2026-10-16 and 10-17, ingested and counted in its quality report, read by no strategy
  (proposal §1 item 7).
- **A language model's general knowledge of the market's public path to about mid-2026**, the designer's: it covers the
  decision window and much of the test split, and **none of the forward window**. The owner sees the market as it happens,
  which cannot be avoided and cannot steer a configuration frozen before it (proposal §3.1).
- **The designer's forecasts ran ahead of the system twice** (`h6_proposal.md` §1 item 9); read every "rough odds" below
  with that in mind.

### 0.4 The honest prior (proposal §6, unchanged)

(a) The low-risk premium is documented in equities and contested in crypto *(assumption; not reviewed)*. (b) After five
families the program's own reading is that carry showed the strongest result and did not survive its gate, momentum's
spread sat in three names, and nothing else was read. (c) E6 before the freeze comes first (section 2). (d) Six names a
side have dispersed outcomes, E8's disguise. (e) A short leg of high-volatility alts pays funding when they are crowded
long and gains from collapses (E3, E9). (f) Costs are not the risk (q 0.058). (g) **The designer's judgement, stated as
such**:

| Outcome if H7 runs | When it is known | Cost | Rough odds |
|---|---|---|---|
| E6 fires on the development window; closed at no counted trial | 2027-01 | proposal §5.1 items 1 to 3, about 9 to 27 h of compute | about one in two |
| FAIL at R12 or at R24 (T1 on 24 months not passed) | 2028-02 or 2029-02 | also items 4 to 6, and two to three years of the paper runner's upkeep | about two in five |
| R24 passes, small live starts, FAIL at R36 | 2030-02 | also items 7 to 12, and the live loss (section 10.2) | about one in twenty |
| PASS at R36 | 2030-02 | the same | well under one in a hundred |

**What the stages do to a family whose true net Sharpe is known** (`power_forward_h7.txt` (F); an upper bound: the cost
replays, T6, the tracking rule and every operational stop are left out):

| Probability | true Sharpe 0 | 0.5 | 1.0 | 1.5 | 2.0 | 3.0 |
|---|---:|---:|---:|---:|---:|---:|
| continues at R12 | 50.0 % | 69.2 % | 84.0 % | 93.3 % | 97.7 % | 99.9 % |
| small live may start at R24 | 2.4 % | 10.4 % | 29.0 % | 56.0 % | 80.3 % | 98.8 % |
| the same, with E6 on the development window first (first-axis ρ 0.84 to 0.96) | 0.1 – 0.3 % | 1.3 – 4.4 % | 11.0 – 22.0 % | 37.7 – 53.0 % | 70.8 – 79.7 % | 98.0 – 98.8 % |
| PASS at R36 (T2 with the registry's `V`, section 8.3) | 0.0 % | 0.0 % | 0.4 % | 3.6 % | 17.6 % | 79.1 % |

The proposal recommended not opening H7 ("**A PASS before 2030 is not a realistic outcome.**", its opening paragraph);
the owner opened it on 2026-11-25 with that recommendation in front of them. This draft records both.

---

## 1. Hypothesis family, instruments, data

**Instruments and data.** Binance USDⓈ-M perpetuals of the 237-symbol union (`config/universe_screen.json`), 1 h klines,
mark klines and funding from the silver store, through the symbol-set harness (`cts/backtest/portfolio.py`) exactly as
families H3 to H5 ran: decision at the close of the 00:00–01:00 UTC bar, fills at the 01:00 open, funding at every
settlement. **No new dataset**: the forward readings read the same files for the forward window, fetched only after the
freeze (section 6).

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

H3's causal daily universe, unchanged (`h6_proposal.md` §3.2, which `h7_proposal.md` §4 keeps): on decision day `d`, the
`top_n` 30 candidates with the highest trailing-30-day median daily quote volume as of `d − 1`, a candidate from its 60th
day of data, at least 20 observations inside the trailing window, ties by symbol name (`docs/HYPOTHESIS_H3.md` §1.1;
`config/strategies/lowvol_beta_balanced.yaml`: `top_n 30`, `trailing_days 30`, `min_history_days 60`,
`min_window_obs 20`).

### 1.2 The signal (`cts/strategies/tsm.py::RealisedVolatility`, `params.volatility`)

Per universe symbol, **the annualised sample standard deviation of the trailing 30 daily close-to-close returns ending at
day `d − 1`** (31 closes), from `view.daily_close`: H5's volatility code, unchanged, fixed before any volatility-ranked run
read anything (`h6_proposal.md` §3.2; `cts/strategies/lowvol.py`). `volatility.lookback_days 30`,
`annualisation_days 365`. A missing day in the window means no signal, as do a close that is not positive and returns that
do not vary at all; a name without a signal is not ranked and is recorded under `no_signal` (`lowvol.py`'s docstring). A
missing day removes a name for 31 decisions, as it did for H5 (E-76's hand-over; `docs/HYPOTHESIS_H5.md` §12.5).

### 1.3 The legs and the weights — H7a `lowvol_beta_balanced` (`params.legs`, `params.beta`)

The ranked universe, highest σ̂ first, gives the legs through `cts/strategies/carry.py::RankedLegsStrategy`: **short the
highest quantile, long the lowest** (`legs.entry_quantile 0.2` = `exit_quantile`: no buffer), equal weight inside a leg.
`leg_size` truncates, so the legs are **6 + 6 at `top_n` 30** when every universe name has a signal (4 + 4 at 24, 7 + 7
at 36; E-76's hand-over). The legs are then scaled so that **Σ wᵢ βᵢ = 0 at unit gross**: with β̄_low the mean β of the
long (low-σ̂) leg and β̄_high that of the short leg, the long leg's share of the gross is `β̄_high / (β̄_low + β̄_high)`
and the short leg's `β̄_low / (β̄_low + β̄_high)`, each spread equally over its names
(`cts/strategies/lowvol.py::beta_balanced_weights`). On H6's burn-in facts this is a long share of 58.6 % and a target net
of +0.171 of gross (`h6_proposal.md` §3.2).

**β (`cts/strategies/lowvol.py::TrailingBeta`).** Per leg name, the OLS slope of its daily close-to-close returns on
BTCUSDT's (`beta.reference_symbol`) over the trailing `beta.lookback_days` 30 daily returns ending at day `d − 1`, from
`view.daily_close`: the allocator's arithmetic (`cts/portfolio/weights.py::BetaEstimator`) on daily closes. With fewer than
`beta.min_pairs` 20 pairs, β is 1.

**The choices E-76 fixed where the outline was open, restated here as the code states them (`lowvol.py`'s docstring,
items 1 to 6):**

1. **β's window is fixed at 30 returns** and does not follow `volatility.lookback_days`: the development grid moves the
   signal's lookback, and β is the hedge, not the signal. Its window is the closes of days `d − 31 … d − 1`.
2. **A pair** is a day `t` of that window on which the name and the reference both closed on `t − 1` and `t`
   (consecutive calendar days, positive closes): no pair spans a gap, as in the allocator.
3. **β is also 1 when the reference's returns over the pairs do not vary**, and when the name or the reference has no
   daily series in the view: **with BTCUSDT missing every β is 1**, both leg means are 1 and the book is dollar-neutral
   (½ / ½).
4. **When β̄_low and β̄_high are not of the same sign** (or either is zero), no book holds both legs on their own sides
   with Σ wβ = 0 at unit gross: **the decision is flat** (no weights; fail closed), recorded as `beta_balanced` false
   with the legs under `unheld_legs`. Two negative means give positive shares and are held, by the formula.
5. **β is computed for the leg names only**, and recorded with its pair count; a name whose β fell back to 1 is listed
   under `beta_fallback`.
6. The strategy records `funding_per_day` (`cts/strategies/momentum.py::funding_regime_record`), so that T8's funding
   family and E5 read an H7 run as they read an H4 one; it enters no weight.

Both H7a and its twin declare themselves hedged books, so §7.3 and §7.4 of the H3 envelope apply to them, as the outline
says ("hedged books: §7.3 and §7.4 apply"); H7a's designed net is the target net the drift cap measures from.

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

H3's, unchanged: the decision at the close of the 00:00–01:00 UTC bar (`decision_hour_utc 0`), fills at the 01:00 open,
`None` at every other close (`lowvol.py`; `docs/HYPOTHESIS_H3.md` §1.4).

### 1.5 The twin `naive_lowvol` (baseline for T6; `config/strategies/naive_lowvol.yaml`)

No quantile, no β: every universe name with a σ̂ **below the median σ̂** of the day's signalled names is long, every one
**above** it is short, each at `± 1 / n` over the `n` held names (`naive_carry`'s convention); a name exactly at the
median is held on neither side and recorded under `at_median`. It is sized through the same volatility target as H7a, so
that the comparison isolates the quantile legs and the β balance (`h6_proposal.md` §3.2; `lowvol.py`).

---

## 2. Parameters: the one configuration and the development grid

**The configuration taken forward is the primary, and only the primary**: `config/strategies/lowvol_beta_balanced.yaml`,
variant `default`, unchanged (`volatility.lookback_days 30`, `universe.top_n 30`, quantile 0.2, β 30 / 20 / BTCUSDT,
σ_target 5 %, the basket estimator's 30 days). Its canonical-JSON SHA-256 is the trial's `config_hash`; section 8.1
`primary_params` repeats its values, and a change to any of them is a new configuration (proposal §3.2: "A change ends
that configuration's trial, which stays counted, and a new configuration's clock starts at its own freeze").

**The development grid (E6 before the freeze; a kill only, never a selection).** The owner chose on 2026-11-25 to run
E6 before the freeze on **a development window of the train split, 2020-08-01 → 2024-01-31** (3.50 years, se 0.534;
`power_forward_h7.txt` (E)), instead of the 12-month burn-in, **with the kill levels unchanged** (proposal §4,
"Fragility, before the freeze"; §8 item 5). The grid is the outline's: **`volatility.lookback_days` {15, 21, 30, 42, 60}
× `universe.top_n` {24, 30, 36} = 15 points, the primary (30, 30) at the centre**, with the leg quantile 20 %, the basket
estimator's 30 days and β's 30 returns and 20 pairs fixed (`h6_proposal.md` §3.2; `cts/research/campaign_h7.py::H7_DEV_SPEC`).
Neighbours on the lookback axis share 82–88 % of the legs on the signal alone; the 30 → 36 step of `top_n`, at 62.9 %, is
kept and stated (`h6_proposal.md` §3.2, from `burnin_facts.txt` (6c)).

- **What runs.** Each point is H7a at 1× costs with the two keys moved and nothing else
  (`cts/research/campaign_h3.py::request_strategy_config`, so the centre's configuration hash is the committed YAML's),
  under the id **`H7-dev`**, labels `grid-h7a-l<lookback>n<top_n>`, trial ids `h7dev-<label>`, on the development window
  2020-08-01T00:00:00.000Z → 2024-01-31T23:59:59.999Z (the train split's last millisecond). **Train-only, not counted by
  rule R1** and not against the ceiling (`cts/validation/registry.py::TrialRegistry.register` counts validation-reading
  trials only). The runner is `scripts/experiments/run_h7_dev_grid.py` (section 13); it refuses a window or a warm-up
  that is not wholly inside the train split before anything is spent.
- **Warm-up.** Every point runs on the same **2,400 bars** (100 days, from 2020-04-23T00:00:00.000Z), H3's, H4's and H5's
  calibration convention (`docs/HYPOTHESIS_H4.md` §8.1 `burn_in_window.warmup_bars`, `docs/HYPOTHESIS_H5.md` §6), which
  covers the largest need of the grid. By H5 §6's arithmetic (the harness holds no bar before the warm-up's start, so the
  universe's 60-day history rule gives the first universe 60 days in, and the basket estimator needs 30 returns between
  decisions on top of it), a warm book at the window's start needs `(max(60, lookback + 1, 31) + 31) × 24` bars: **2,184
  for every point up to lookback 42 and 2,208 at lookback 60**. The runner computes each point's need and refuses a
  warm-up below it.
- **The rule (E6 as the program defines it, kill levels unchanged).** On the fifteen net Sharpes at 1× (the harness's
  naive annualised Sharpe of the hourly equity returns, `cts/analytics/run_analysis.py::analyze_run`, 8,760 periods):
  **E6 fires if no point has a positive Sharpe, or the plateau score — the mean of the fifteen over their maximum — is
  below `e6_plateau_score_min` 0.6, or any cliff exists: two points adjacent on an axis whose Sharpes differ by more than
  `plateau_max_cliff_drop` 0.30 of the grid's maximum** (`cts/research/experiments.py::plateau` and `::e6_plateau`; the
  levels are H1's, `docs/HYPOTHESIS.md` §8.1 `kill_levels.e6_plateau_score_min` and `thresholds.plateau_max_cliff_drop`,
  the gate's `KILL_LEVELS` and `GATE_CONSTANTS` in `cts/validation/gate.py`; `docs/decisions/program_closure.md` §6 item
  2 records that "a cliff is measured against 30 % of the grid's own maximum and a grid with no positive point fires
  outright"). The leg quantile is the grid key's third coordinate, a single value, so the plateau steps along the
  lookback and `top_n` axes only (`campaign_h7.py`'s docstring). T7 (plateau score > 0.8) is an acceptance criterion of a
  decision-window grid and is **not** evaluated here: the runner prints what `e6_plateau` reports under `t7_passed`, and
  it decides nothing.
- **What it decides.** If E6 fires, **H7 closes before the freeze at no counted trial**, as H5 did (proposal §5.1 item 3,
  §6). If it does not fire, the primary is frozen as it is: **the grid never selects** — the best point, wherever it is,
  is recorded and not taken forward.
- **What a kill here means.** On a flat true surface E6 on this window fires **24 to 62 %** of the time at a true Sharpe
  of 1 and 87 to 98 % at a true Sharpe of 0 (first-axis ρ 0.96 to 0.84; `power_forward_h7.txt` (E)), against 56 to 86 %
  at a Sharpe of 1 on the 12-month burn-in: a longer window, not a weaker rule (proposal §4). Every firing on a flat
  surface is a false kill; the record says so in advance, and H5's closure is the precedent that the rule stands
  (`program_closure.md` §6 items 2 and 6).

---

## 3. Sizing, costs and scale (proposal §4)

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

H3 §3's rule, unchanged: gross at full scale = equity × `gross_fraction` 1.0 × min(1, σ_target / σ̂), with σ̂ the
trailing realised volatility of the unit-gross basket's daily returns over 30 days (the allocator's
`BasketVolEstimator`), and **no exposure while σ̂ is not warm** (`warmup_gross_fraction 0`). **σ_target 5 %**, carried
over from `docs/HYPOTHESIS_H3.md` §3.2 (proposal §4).

### 3.2 Costs

`config/execution/h3_research.yaml`, unchanged: **taker 0.04 %** per fill, **2 bp slippage** per leg, the participation
cap 0.1 % of the next bar's quote volume, a forced close at twice the slippage, **funding at every settlement**. The
readings replay the forward window at 1×, 2× and 3× costs (section 8); the cost multiplier scales the fee and slippage
rates, never funding.

### 3.3 The research scale — 10,000 USD, which is also the small-live scale

**10,000 USD of equity, with `config/execution/h3_research.yaml` and `config/risk/h3.yaml` unchanged** (proposal §4). On
H6's burn-in facts that is about **139 USD per long name and 98 per short name**; the smallest exchange minimum is 5 USDT,
and BTCUSDT's is 50 (`docs/DATA_NOTES.md` §6), so every leg name clears it. "A smaller book would need its own dust
measurement before the freeze" (proposal §4); none is proposed. At σ_target 5 % the book holds about **1,400 USD of gross
positions** (proposal §5.3). The scale is a research setting and, for the small-live stage only, the owner's chosen size
(section 10.2); it is not a capital allocation beyond that.

### 3.4 Rebalance deltas and capacity

H3 §3.4 and §3.5, unchanged: deltas below `min_order_notional_usd` 10 are skipped and recorded; an opening order is
capped at 0.5 % of the symbol's trailing-30-day median daily quote volume (`config/risk/h3.yaml`). The turnover on H6's
burn-in was q 0.058 of each leg per decision (`burnin_facts.txt` (3)): costs are not this book's risk (section 0.4 (f)).

---

## 4. Regime definitions

Carried over unchanged as **definitions** (section 8.1 `regime`): the H1 §4 BTC classifier (E-12b) for the market regime
and H3 §4.2's funding regime computed from `funding_per_day`, as H4 §4.1 and §4.2 define them. **Whether T8 and E5 are
evaluated at the readings is not settled by the proposal** (section 12, Q1). Two facts bear on it: the classifier's
warm-up is 2,880 bars (120 days; `regime.warmup_bars`), longer than the 2,592 bars (108 days) of warm-up the forward
window has (section 6), so its labels would be `UNKNOWN` for about the window's first twelve days; and the forward window
holds eleven months of 2027, the whole of 2028 and 2029, and January 2030.

---

## 5. Baselines (proposal §4)

Three, **replayed on the same forward bars at the final reading** R36, under the same harness, universe rule, costs and
envelope, each one trial (section 9):

| Baseline | Configuration | Role (proposal §4) |
|---|---|---|
| `naive_lowvol` | `config/strategies/naive_lowvol.yaml` (section 1.5) | **the twin, for T6** ("T6 against the twin", R36) |
| `market_ew` | `config/strategies/market_ew.yaml` (H3's) | a reference: the passive exposure to the same universe |
| `btc_buy_hold` | `config/strategies/btc_buy_hold.yaml` (H3's) | a reference |

Nothing is adopted from another family: no committed row spans the forward window. How T6 reads them, and what the two
references decide beyond being reported, are open (section 12, Q3 and Q4).

---

## 6. Windows, splits and the forward-data rule

| Window | Span | Role |
|---|---|---|
| train | 2020-02-01 → 2024-01-31 | the development grid of section 2 (train-only, `H7-dev`) |
| development window | **2020-08-01 → 2024-01-31** (1,279 days, 3.50 years) | E6 before the freeze, kill only |
| validation | 2024-02-01 → 2025-05-31 | **not read by H7** |
| test | 2025-06-01 → 2026-10-15 | **locked; not read by H7** (owner's item 3: forward data only) |
| forward warm-up | **2026-10-16 → 2027-01-31** (108 days, 2,592 bars) | read after the freeze only, by the readings and the paper trial |
| **forward window** | **2027-02-01 → 2030-01-31** (1,096 days, 26,304 hours) | **H7's decision window**: R12, R24, R36 (section 8) |

Splits are `config/splits.json`'s; the forward window belongs to no split there, and the boundary, the test split's end
2026-10-15T23:59:59.999Z, is read from that file (E-72; E-75). **The test split stays locked**: its single opening stays
for confirming a configuration that passed its validation criteria, as `docs/HYPOTHESIS.md` §6 has it (proposal §3.3,
§8 item 3). Section 8.1 declares the forward window (`forward_window`, E-75's key): once this document is frozen and
parses, a trial under `H7` whose window lies inside it, with everything it reads after the test split's end and not after
its window, is admitted by both harnesses, `python -m cts.backtest` and the loader inside a harness's run, and counted by
rule R1 (split `forward`; the E-75 block of `docs/decisions/program_closure.md` §9). Until then it admits nothing.

**The calendar** (`power_forward_h7.txt` (H)). With the test split locked, a forward run's warm-up can hold no bar before
2026-10-16; H3's universe and volatility rules need about 100 days of it (`docs/HYPOTHESIS_H3.md` §6), so the earliest
clean start is **2027-02-01**, on 108 days of warm-up, and **the latest freeze for that start is 2027-01-31**. Each reading
falls a few days after its date, when Vision has published the month's funding file: **R12 2028-02-01, R24 2029-02-01,
R36 2030-02-01**.

### 6.1 The rule that keeps the forward data clean (proposal §3.2; binding since 2026-11-25 and in this document)

* **No session fetches, opens or computes anything on a bar after 2026-10-15 before the freeze.** That means no backfill
  month after 2026-09 (not `docs/DATA_NOTES.md` §5's re-run either), no daily file after 2026-10-17, no new listing or
  `exchangeInfo` snapshot, no price lookup, no statistic. The code refuses it as well (E-72, E-73, E-74).
* **The forward window starts at the first 00:00 UTC on or after its earliest clean start, after the freeze tag.** The
  warm-up holds only bars after 2026-10-15, because the lock refuses a warm-up inside the test split. The earliest start
  is **2027-02-01**, on 108 days of warm-up, and the latest freeze for that start is 2027-01-31. The frozen code reads the
  warm-up after the freeze.
* **Nothing frozen changes after the freeze.** The code, the configuration files, the risk and execution files, the
  readings and the dates stay as they are. A change ends that configuration's trial, which stays counted, and a new
  configuration's clock starts at its own freeze. Fixing the paper runner (not the strategy) changes no reading, because
  every reading is the harness's replay of the forward bars.
* **Readings happen on fixed dates only** (R12, R24, R36). The paper trader's P&L is visible every day, because paper
  trading cannot run blind. Seeing it decides nothing, and only the stops of the frozen risk file act on it.

---

## 7. Risk envelope (`config/risk/h3.yaml`, carried over unchanged; proposal §4)

H3's envelope, unchanged, as H4 carried it (`docs/HYPOTHESIS_H4.md` §7, which describes each limit): the drawdown halt
at 15 % from the reference peak with a 48-hour cooldown and a resume, **the permanent stop at 25 % from the all-time
peak**, the 3 % daily loss, the per-asset cap of 15 % of equity and 1,500 USD, gross ≤ 1 × equity, the net-drift cap
(10 % of equity) and the correlated-exposure factor (|Σ wβ| × gross ≤ 10 % of equity) of a hedged book, the liquidity cap
of 0.5 % of median daily volume, and the delisting window with E-43's forced close. Section 8.1 `h7.envelope` repeats the
file's values. **For the small-live stage the proposal adds a permanent stop at 10 % of the starting equity** (section
10.2), which `config/risk/h3.yaml` does not hold; how it is carried (a new risk file, never an edit of `h3.yaml`, rule 1
of `CLAUDE.md`) is a task of section 13. The E-71 opt-in keys of the risk file (`docs/RISK_POLICY.md` §2) are not set.

---

## 8. The readings, the thresholds, T2's V and the kills (plan G.6, J)

Every reading is **the harness's replay of the forward bars, from a clean detached checkout of the frozen tag**, from
2027-02-01 with the warm-up of section 6, under `H7`, registered before it starts with the counting flag set and split
`forward` (proposal §4; E-75). Hourly simple returns of the portfolio equity, 8,760 periods a year, the stationary
bootstrap of `docs/HYPOTHESIS_H3.md` §8 (block 16, 2,000 replications, seed 20261017). Standard errors below are the iid
approximation the evidence uses (`power_forward_h7.txt` (A)).

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate refuses this family if any H1 criterion or kill level is looser; a test asserts the strategy YAML equals `primary_params` and `config/risk/h3.yaml` equals `h7.envelope`)

```yaml
hypothesis_family: H7
registered_utc: "DRAFT"
forward_window:
  start: "2027-02-01T00:00:00.000Z"
  end: "2030-01-31T23:59:59.999Z"
instrument: Binance USDT-margined perpetuals, causal daily top-30 by trailing-30-day median quote volume (section 1.1; H3's universe unchanged)
decision_split: forward
decision_window: {start: "2027-02-01T00:00:00.000Z", end: "2030-01-31T23:59:59.999Z", hours: 26304, days: 1096}
decision_timeframe: 1h
decision_frequency: daily
alternative_timeframes: []
primary_params:
  decision_hour_utc: 0
  volatility_lookback_days: 30
  volatility_annualisation_days: 365
  beta_lookback_days: 30
  beta_min_pairs: 20
  beta_reference_symbol: BTCUSDT
  universe_top_n: 30
  universe_trailing_days: 30
  universe_min_history_days: 60
  universe_min_window_obs: 20
  entry_quantile: 0.2
  exit_quantile: 0.2
  gross_fraction: 1.0
  sigma_target_annual: 0.05
  vol_lookback_days: 30
  warmup_gross_fraction: 0
  annualisation_days: 365
  min_notional_default_usd: 5
grid:
  volatility_lookback_days: [15, 21, 30, 42, 60]
  universe_top_n: [24, 30, 36]
  leg_quantile_pct: [20]
grid_fixed: {role: development_window_e6_kill_only, never_a_selection: true, basket_vol_lookback_days: 30, beta_lookback_days: 30, beta_min_pairs: 20, primary_is_the_centre: true}
unit_notional_usd: null
initial_equity_usd: 10000
costs:
  taker_fee: 0.0004
  maker_fee: 0.0002
  slippage: 0.0002
  multipliers: [1.0, 2.0, 3.0]
  forced_close_slippage_multiplier: 2
  participation_cap: 0.001
annualization_periods: 8760
thresholds:
  sharpe_ci_lower_bound_gt: 0.0
  dsr_p_value_lt_when_count_le_100: 0.05
  dsr_p_value_lt_when_count_gt_100: 0.01
  pbo_lt: 0.30
  min_closed_trades: 500
  min_full_book_decision_days: 100
  cost_sharpe_2x_over_1x_ge: 0.5
  cost_sharpe_3x_gt: 0.0
  baseline_superiority: [market_ew, naive_lowvol]
  sharpe_difference_ci_excludes_zero_vs: naive_lowvol
  plateau_score_gt: 0.8
  plateau_max_cliff_drop: 0.30
  regime_sharpe_nonnegative_min_count: 3
  regime_sharpe_floor: -0.5
  funding_regime_nonnegative_min_count: 1
  funding_regime_sharpe_floor: -0.5
  max_drawdown_p95_lt_fraction_of_capital: 0.25
  max_drawdown_p95_readings: [usd_pnl_additive, returns_on_equity_compounded]
  inverted_signal_ci_lower_bound_must_not_exceed: 0.0
  walk_forward_sd_over_mean_lt: 0.5
  walk_forward_decay_corr_gt: -0.3
  walk_forward_positive_window_fraction_ge: 0.60
  test_split_sharpe_gt: 0.0
  test_split_above_baselines: [market_ew, flat]
kill_levels:
  e2_gross_minus_net_sharpe_max: 0.5
  e2_expectancy_ratio_of_sums_min: 0.0012
  e3_funding_share_of_gross_pnl_max: 0.5
  e3_paying_settlement_share_min: 0.5
  e5_min_positive_calendar_years: 2
  e6_plateau_score_min: 0.6
  e8_top3_share_of_net_pnl_max: 0.5
  e8_net_pnl_without_top3_min: 0.0
  e9_net_pnl_without_forced_closed_min: 0.0
  e9_forced_closed_share_of_net_max: 0.25
regime:
  sma_fast: 50
  sma_slow: 200
  bull_above: 1.05
  bear_below: 0.95
  rv_window_bars: 720
  rv_rank_window_bars: 2160
  high_vol_percentile: 0.50
  hysteresis_bars: 2
  min_dwell_bars: 24
  warmup_bars: 2880
  gate_rule: none
  market_regime_symbol: BTCUSDT
  funding_regime:
    statistic: universe_median_funding_rate_per_day_3d
    signal_lookback_days: 3
    trailing_days: 365
    min_observations: 250
    labels: [HIGH_FUNDING, LOW_FUNDING]
  calendar_years: [2027, 2028, 2029, 2030]
trial_budget:
  count_all_at_draft: 88
  forward_reading_rows: {paper_trial: 1, r12: 1, r24: 3, r36: 6}
  planned_total: 11
  ceiling: 20
  n_at_gate: 99
  n_at_ceiling: 108
  t2_threshold_at_gate: 0.05
  counted_rows: reads_forward_data_split_forward
  development_grid_rows: {count: 15, hypothesis_id: H7-dev, reads_validation: false, counted_by_r1: false}
test_split_rule: locked_never_read_by_h7
h7:
  strategies: {h7a: lowvol_beta_balanced}
  one_configuration_only: true
  not_taken_forward: lowvol_dollar_neutral
  config_files:
    h7a: config/strategies/lowvol_beta_balanced.yaml
    baselines: [config/strategies/naive_lowvol.yaml, config/strategies/market_ew.yaml, config/strategies/btc_buy_hold.yaml]
    execution: config/execution/h3_research.yaml
    risk: config/risk/h3.yaml
  universe: {rule: causal_daily_top_n, measure: trailing_30d_median_daily_quote_volume_as_of_d_minus_1, kinds: [perpetual], tie_rule: symbol_name, source: docs/HYPOTHESIS_H3.md_section_1.1_unchanged}
  signal: {definition: sample_sd_of_daily_close_to_close_returns_times_sqrt_annualisation, implementation: cts/strategies/tsm.py_RealisedVolatility, lookback_days: 30, closes_read: 31, last_day_read: d_minus_1, annualisation_days: 365, missing_day: no_signal_recorded, decision_day_in_estimator: never}
  legs: {short: highest_quantile, long: lowest_quantile, entry_quantile: 0.2, exit_quantile: 0.2, buffer: none, within_leg: equal_weight, leg_size: truncates, legs_at_top_n_30: 6}
  weights: {rule: beta_balanced_sum_w_beta_zero_at_unit_gross, long_share: beta_high_over_beta_low_plus_beta_high, opposite_sign_means: flat_recorded_unheld_legs, hedged_book: true}
  beta: {estimator: ols_slope_on_reference_daily_returns, reference_symbol: BTCUSDT, lookback_returns: 30, min_pairs: 20, below_min_pairs: 1, flat_reference: 1, reference_missing: every_beta_1, pairs_span_no_gap: true, computed_for: leg_names_only, follows_signal_lookback: false}
  twin: {strategy: naive_lowvol, rule: below_median_long_above_median_short_plus_minus_one_over_n, at_median: held_on_neither_side}
  sizing: {gross_target: equity_x_gross_fraction_x_min_1_sigma_target_over_sigma_hat, sigma_hat: unit_gross_basket_returns_between_decisions, warmup_rule: no_exposure, sigma_target: 0.05, sigma_target_source: docs/HYPOTHESIS_H3.md_section_3.2, rebalance_threshold_usd: 10}
  research_scale_usd: {value: 10000, source: h7_proposal.md_section_4, kind: research_setting_and_the_small_live_size}
  envelope_source: {file: config/risk/h3.yaml, status: carried_over_unchanged, source: h7_proposal.md_section_4}
  envelope:
    max_position_notional_usd: 1500
    max_order_notional_usd: 1500
    min_order_notional_usd: 10
    max_leverage: 1.0
    max_daily_loss_pct: 3.0
    drawdown_halt_pct: 15.0
    drawdown_halt_cooldown_hours: 48
    drawdown_stop_pct: 25.0
    max_funding_rate_abs: 0.003
    max_realized_vol_multiple: 3.0
    stale_bar_intervals: 2
    per_asset_fraction_of_equity: 0.15
    net_drift_fraction_of_equity_max: 0.10
    btc_equivalent_exposure_fraction_max: 0.10
    beta_lookback_decisions: 30
    beta_min_pairs: 20
    liquidity_cap_fraction_of_median_daily_volume: 0.005
    delisting_missing_settlement_intervals: 2
    delisting_zero_volume_bars: 24
  execution_flags: {exchange_step_sizes: true, source: carried_over_from_docs/HYPOTHESIS_H4.md_section_8.1, status: pending_owner_q7}
  development_grid:
    hypothesis_id: H7-dev
    strategy: lowvol_beta_balanced
    window: {start: "2020-08-01T00:00:00.000Z", end: "2024-01-31T23:59:59.999Z", split: train, days: 1279}
    axes: {volatility_lookback_days: [15, 21, 30, 42, 60], universe_top_n: [24, 30, 36]}
    primary: [30, 30]
    cost_multiplier: 1.0
    warmup_bars: 2400
    warmup_need_bars: "(max(universe_min_history_days, lookback + 1, beta_lookback + 1) + basket_lookback + 1) x 24"
    trial_prefix: h7dev
    exchange_step_sizes: false
    rule: e6_kill_only
    e6: {no_positive_point: kill, plateau_score_below: e6_plateau_score_min, cliff_above_fraction_of_grid_maximum: plateau_max_cliff_drop, implementation: cts/research/experiments.py_e6_plateau}
    t7_on_this_grid: not_evaluated
    a_kill_means: h7_closes_before_the_freeze_at_no_counted_trial
    runner: scripts/experiments/run_h7_dev_grid.py
  forward_runs:
    hypothesis_id: H7
    split: forward
    reads_validation_flag: true
    window_start: "2027-02-01T00:00:00.000Z"
    warmup_start: "2026-10-16T00:00:00.000Z"
    warmup_bars: 2592
    from: clean_detached_checkout_of_the_frozen_tag
    readings_are_replays: true
  readings:
    r12:
      date: "2028-02-01"
      window: {start: "2027-02-01T00:00:00.000Z", end: "2028-01-31T23:59:59.999Z", days: 365}
      rows: [h7a_1x]
      fail_if: net_sharpe_12m_le_0
    r24:
      date: "2029-02-01"
      window: {start: "2027-02-01T00:00:00.000Z", end: "2029-01-31T23:59:59.999Z", days: 731}
      rows: [h7a_1x, h7a_2x, h7a_3x]
      fail_unless: [t1_passes_on_24_months, replays_2x_and_3x_stay_positive]
      t1_needs_about: 1.39
      a_pass_is: the_earliest_point_at_which_small_live_may_start
    r36:
      date: "2030-02-01"
      window: {start: "2027-02-01T00:00:00.000Z", end: "2030-01-31T23:59:59.999Z", days: 1096}
      rows: [h7a_1x, h7a_2x, h7a_3x, naive_lowvol_1x, market_ew_1x, btc_buy_hold_1x]
      the_gate: [T1, T2, T11, T6]
      n: 99
      t2_needs_about: 2.54
      outcome: [PASS, FAIL]
    criteria_and_kills_not_named_by_the_proposal: pending_owner_q1
  t2_variance:
    fixed_in_this_document: true
    reading: registry
    rule: the_stricter_of_the_two_readings_at_r36s_length
    sd_annual: 0.6267
    v_annual: 0.3928
    rows: 47
    rows_span: {start: "2021-02-01T00:00:00.000Z", end: "2025-05-31T23:59:59.999Z"}
    source: docs/decisions/h7_proposal_evidence/power_forward_h7.txt_(0)_and_(B)
    needs_at_n_99: {registry: 2.54, window: 2.41}
    needs_at_n_108: {registry: 2.95, window: 2.82}
  e3_reading: pending_owner_q5
  baselines:
    naive_lowvol: {role: twin_for_t6, trials: 1, reading: r36}
    market_ew: {role: reference, trials: 1, reading: r36}
    btc_buy_hold: {role: reference, trials: 1, reading: r36}
  baselines_adopted_from_other_families: none
  paper_stage:
    starts: with_the_forward_window_or_as_soon_as_the_paper_runner_runs
    months_before_any_live_order: 24
    trial: one_counted_forward_row
    readings_depend_on_it: false
    tracking_check_max_bp_of_equity_per_day: 2
    kills: [r12, r24, a_configuration_change, the_frozen_risk_files_own_stops]
  small_live:
    starts_no_earlier_than: r24_pass
    requires: [r24_pass, the_owners_word, venue_precondition_settled_by_the_owner, proposal_5_1_items_7_to_12_built]
    equity_usd_about: 10000
    permanent_stop_fraction_of_starting_equity: 0.10
    months: 12
    ends_at: r36
    is: a_departure_from_the_programs_design_and_the_owners_decision_alone
  what_a_fail_does: closes_h7_the_forward_data_stay_available_to_a_later_family_from_its_own_freeze
  owner_decisions:
    record: docs/decisions/h7_proposal.md
    decided_2026-11-25: {item_1: open_h7, item_3: forward_data_only, item_4: against_volatility_beta_balanced_one_configuration, item_5: e6_on_the_development_window_kill_levels_unchanged, item_6: small_live_after_r24_if_t1_passes_on_24_months}
    pending_owner: [q1, q2, q3, q4, q5, q6, q7, q8, q9]
```

### 8.2 The three readings (proposal §4)

| Reading | Window (from 2027-02-01) | Rows | Rule |
|---|---|---|---|
| **R12** (2028-02) | 12 months, to 2028-01-31 (365 days; se ≈ 1.00) | H7a at 1× | **FAIL if the 12-month net Sharpe ≤ 0** |
| **R24** (2029-02) | 24 months, to 2029-01-31 (731 days; se ≈ 0.71) | H7a at 1×, 2×, 3× | **FAIL unless T1 passes on 24 months (measured > 1.39) and the 2× and 3× cost replays stay positive**; a pass is the earliest point at which small live may start (section 10) |
| **R36** (2030-02) | 36 months, to 2030-01-31 (1,096 days; se ≈ 0.58) | H7a at 1×, 2×, 3×; `naive_lowvol`, `market_ew`, `btc_buy_hold` at 1× | **the gate: T1, T2 and T11 at `N` = 99 with T2's `V` fixed as section 8.3 says (needs 2.54), T6 against the twin. PASS or FAIL** |

T1 is the bootstrap 95 % interval of the net Sharpe with a lower bound above 0 (`thresholds.sharpe_ci_lower_bound_gt`);
"measured > 1.39" is the iid approximation of what that needs on 24 months (`power_forward_h7.txt` (A), 1.96 × se). T11
is the minimum backtest length of Bailey and López de Prado with R1's `N`, which must not exceed the window (about 1.46 of
measured Sharpe on 36 months at `N` = 99, (A)). On 36 months T2 with the window's own spread would need 2.41
(`power_forward_h7.txt` (B)); with the registry's, as fixed here, 2.54. **A reading is decided only on its date**: nothing
between the dates, the paper P&L included, decides anything (section 6.1).

**What the proposal does not settle about the readings** is listed in section 12: which of the thirteen criteria and
which kills apply beyond the ones named above (Q1), what "stay positive" measures at R24 (Q2), T6's comparators (Q3), the
references' roles (Q4) and E3's reading (Q5). Section 8.1 carries every threshold and kill level of H3 and H4 **unchanged
as values**, so that the gate's never-looser check (`cts/validation/gate.py::looser_than_h1`) can read this document; that
a value is in the block does not decide that it is evaluated.

### 8.3 T2's V, fixed in this document (proposal §1 item 2, §4)

Rule R2's `V` is the variance of the full-window Sharpes of the committed rows that span the family's decision window. **No
row spans the forward window**, and the gate refuses T2 under the fallback scope (`cts/validation/gate.py`;
`h6_proposal.md` §1 item 3), so a forward family's document must fix `V` before any read. The evidence prints two readings
throughout: **the registry's spread**, sd **0.627** a year (the 47 committed rows that span 2021-02-01 → 2025-05-31 with a
Sharpe; `power_forward_h7.txt` (0), as `power_forward_h7.py::registry_inputs` reads them: sd 0.6267, `V` 0.3928 a year),
and **the spread unskilled trials would have on the window itself** (sd = its standard error).

**`V` is fixed as the stricter of the two, the registry's: sd 0.6267 a year, `V` = 0.3928** (per hour, 0.3928 / 8,760,
as `power_forward_h7.py` passes it to `cts/validation/dsr.py`). At R36's length it is the stricter at every count from the
gate's 99 to the ceiling's 108: it needs **2.54 against 2.41** at `N` = 99 and 2.95 against 2.82 at `N` = 108
(`power_forward_h7.txt` (B), forward 36 months). It does not move as trials are added, unlike rule R2's `V` for a family
decided on a read window. With it, "the expected maximum of 99 unskilled trials is 1.58 whatever the window's length, so a
true Sharpe below about 1.6 does not clear T2 with even odds on any length of data" (proposal §1 item 2).

### 8.4 The count (rule R1; proposal §4)

**`N` resumes at 88** (`program_closure.md` §3; `trial_budget.count_all_at_draft`). Rows that read forward data count as
validation reads do, each replay included (E-75: such a trial is registered with the counting flag set and split
`forward`, so `count_all()` counts it and the family's ceiling bounds it). The paper trial (1), R12's replay (1), R24's at
1×, 2× and 3× costs (3) and R36's six give **`N` = 99 at the gate**, under 100, so T2 is at 0.05. **The ceiling is 20 rows
that read forward data (`N` ≤ 108)**, leaving slack for a crashed run, as H3's two were (`trial_budget.ceiling`, which the
registry enforces under `H7`; `cts/validation/hypothesis_doc.py::trial_ceiling_for`). **T2's threshold follows the count
at the gate**: a crashed run that takes `N` above 100 puts T2 at 0.01 (`thresholds.dsr_p_value_lt_when_count_gt_100`),
where the registry's `V` needs 2.94 to 2.95 on 36 months ((B), `N` 104 and 108). The fifteen development-grid rows under
`H7-dev` are train-only and never enter `N`.

### 8.5 E6 before the freeze, and the program's kill levels

E6's rule and levels are section 2's, from `cts/research/experiments.py::e6_plateau` with H1's levels
(`e6_plateau_score_min` 0.6, `plateau_max_cliff_drop` 0.30), unchanged. The other kills of plan J (E0 to E9) and their
levels are carried in section 8.1 as H3 and H4 carry them; which of them are evaluated at the forward readings is Q1 of
section 12.

---

## 9. The trial budget and the order

| Item | Rows | Counted by R1 | When |
|---|---:|---|---|
| The development grid of section 2 (`H7-dev`, train-only) | 15 | no | before the freeze, by 2027-01-31; a kill closes H7 here |
| The paper trial (`H7`, forward) | 1 | yes | from 2027-02-01, or as soon as the paper runner runs |
| R12's replay | 1 | yes | 2028-02 |
| R24's replays at 1×, 2×, 3× | 3 | yes | 2029-02 |
| R36's replays at 1×, 2×, 3×, the twin and the two references | 6 | yes | 2030-02 |
| **Planned forward rows / `N` at the gate** | **11 / 99** | | T2 at 0.05 |
| **Ceiling** | **20 / 108** | | the registry refuses the 21st validation-reading `H7` row |

**The order (binding).** The development grid and E6 → the freeze (by 2027-01-31) → forward ingestion after the freeze
tag (proposal §5.1 item 4) → the paper trial from 2027-02-01 → R12 → R24 → (small live, section 10) → R36. A FAIL at any
reading closes H7; a reading is made once, on its date, from a clean detached checkout of the frozen tag. **The
development grid's runner** (`scripts/experiments/run_h7_dev_grid.py`): `--dry-run` first, which plans the fifteen points
and reads no market data; then the real run, from a clean detached checkout, against a registry path given explicitly
(never the main checkout's `state/trials.db`) and an artifacts directory in the run's worktree (the
`running-on-real-data` skill). A 4.3-year run of 237 symbols took 37 to 106 minutes on the 8 GB Mac, so the grid is
about 9 to 27 hours of compute (proposal §5.1 item 3). A run that does not complete keeps its row and is retried under a
new id (`-r2`), as H3's campaign runner does; E6 is evaluated on fifteen completed points only.

---

## 10. The paper stage and the small-live end point (proposal §5.2, §5.3)

### 10.1 The paper stage, fixed in advance (proposal §5.2)

Duration: **24 months before any live order**. Paper trading starts with the forward window, or as soon as the paper
runner runs. **The readings never depend on it**, because they are the harness's replay. Kills: R12 and R24 as in section
8; a configuration change (section 6.1); the frozen risk file's own stops, which act in the replay as in every run.
Neither a pass nor a kill can come from looking at the paper P&L between the reading dates. The paper runner (proposal §5.1
item 5) builds the frozen strategy's targets at each decision hour through the same strategy, risk engine and OMS code,
fills on `SimulatedExchange` at the next open with the cost model, from public data only, writes every fill, settlement
and decision to the paper trial, persists its state, fails closed on a data gap or a clock fault, and needs an always-on
host. The tracking check (item 6): the paper trial against the harness's replay of the same bars, at most **2 bp of
equity a day** on average (H3 §11's figure); failing it is an engineering failure, not a verdict, and it keeps small live
from starting.

### 10.2 Small live, and what it is (proposal §5.3)

* **What it is.** The program's design admits live trading only after a PASS; in H3 and H4 an INCONCLUSIVE unlocked
  paper trading with "no live path". **Small live after R24 is a departure from that design and the owner's decision
  alone.** It is a paid experiment: it measures real fills and costs against the model, and it says little about the
  edge that the forward replay does not already say.
* **When.** No earlier than R24 (2029-02), **only if R24 passes** (T1 on 24 months and the cost replays), and on the
  owner's word (proposal §5.1, "Before small live (only after R24 passes, and on the owner's word)").
* **Size and loss.** About **10,000 USD** of equity, about 1,400 USD of gross positions at σ_target 5 %. At a true Sharpe
  of 0 the mean year is 0 and nineteen years in twenty end above −8.2 % (about −820 USD). **A permanent stop at 10 % of
  the starting equity** (operator-only resume, which is a new decision) is reached in 3.4 % of years and caps the year
  near −10 %; at twice the design's volatility the stop is reached in 29.7 % of years (`power_forward_h7.txt` (G), normal
  and fat-tailed daily returns alike). **The larger risk is not the strategy: the whole deposit sits with the venue**,
  whose failure or a frozen account loses it whatever the book does.
* **Its own rules.** Twelve months, the stop above, reconciliation breaks halting it, and live fills tracked against the
  replay. It ends at R36. A PASS lets the owner consider a larger size, as a new decision; a FAIL ends it.

### 10.3 The venue precondition, which only the owner can settle (proposal §5.1 item 7)

Whether the owner may open and trade a Binance USDⓈ-M account where they live (the venue's terms, its identity checks,
and any sanctions or local law that apply). Neither the proposal nor this document can check it, and the owner's answer
to item 6 on 2026-11-25 does not settle it. **If the answer is no, paper trading is the end point on this venue.** The
rest of the live path does not exist today (proposal §5.1 items 8 to 12: an exchange client and order path, a dependency
or security decision to propose first; reconciliation; the three live gates built; credentials handled only by the owner,
trade-only with withdrawals disabled, on a sub-account, never seen by a session; a month on the venue's testnet).

---

## 11. Interpretation of outcomes

- **E6 fires on the development grid** → H7 closes before the freeze, at no counted trial (`N` stays 88), recorded as
  H5's closure was. The question stays unasked; the forward data stay available to a later family from its own freeze.
- **FAIL at R12** (12-month net Sharpe ≤ 0) or **at R24** (T1 on 24 months not passed, or a cost replay not positive) →
  H7 closes; the paper stage ends with it.
- **R24 passes** → small live **may** start, on the owner's word and with the venue precondition settled (section 10).
  It is not a finding: a zero-edge book passes R24 2.4 % of the time (`power_forward_h7.txt` (F)).
- **R36: PASS** (every criterion the gate evaluates passes and no kill fired) → H7 is the program's first family to pass.
  Whether the test split's single opening is then used to confirm it, as `docs/HYPOTHESIS.md` §6 keeps it for, is a new
  decision of the owner's. **R36: FAIL** → H7 closes; small live, if it started, ends.
- **What a FAIL does** in every case: closes H7. "The forward data stay available to a later family from its own freeze"
  (proposal §4).

---

## 12. Open questions for the owner (not decided here)

The proposal, its evidence and the code do not settle these. Each is marked `pending_owner` in section 8.1 and belongs on
the freeze sheet; **none may be answered after a forward bar is read**.

- **Q1. Which criteria and kills the readings evaluate beyond those the proposal names.** The proposal names: R12, the
  12-month net Sharpe > 0; R24, T1 and the 2× and 3× replays; R36, T1, T2, T11 and T6. It does not say whether R36 (or
  R24) also evaluates T4 (activity: ≥ 100 full-book days and ≥ 500 closed symbol-trades), T5 as written (Sharpe(2×) ≥
  0.5 × Sharpe(1×) and Sharpe(3×) > 0), T8 (market and funding regimes; the classifier's warm-up is longer than the
  forward warm-up, section 4), T9 (the drawdown bootstrap), T10 (the inverted signal, which needs one more counted row) and
  T12 (walk-forward over calendar years, with eleven months of 2027 and one of 2030), nor which kills of plan J apply at
  any reading (E0's funding identity, E2 costs, E3 funding, E5 regimes and years, E8 concentration, E9 delisting). T3
  (PBO) and T7 (a decision-window grid) have no selection or grid to read; T13 reads the test split, which H7 never reads.
- **Q2. What "the 2× and 3× cost replays stay positive" measures at R24**: the net Sharpe of each replay > 0 (T5's 3×
  rule, applied at 2× as well), the net PnL > 0, or T5 as written.
- **Q3. T6's comparators at R36.** The proposal says "T6 against the twin". This draft carries H3's and H4's restatement
  with H7's comparators (net Sharpe above `market_ew` **and** above `naive_lowvol`; the bootstrap interval of the Sharpe
  difference against `naive_lowvol` excludes 0; section 8.1 `baseline_superiority`), which is the stricter reading and the
  one the outline gave (`h6_proposal.md` §3.2). The owner may keep it or narrow it to the twin before the freeze.
- **Q4. What the two references decide.** `market_ew` and `btc_buy_hold` are replayed at R36 "as references". In H3 to H5
  `btc_buy_hold` carried E0's hand check of the harness and `market_ew` T6's passive comparator; for H7 the proposal says
  neither.
- **Q5. E3's reading.** The H6 outline named H1's reading of E3 and a family kill, "funding received > 50 % of gross PnL
  kills, so that a pass cannot be carry in disguise" (`h6_proposal.md` §3.2, "E3"); the H7 proposal does not mention E3.
- **Q6. The development grid's procedure where a point does not complete.** The runner follows H3's campaign runner (a
  failed run keeps its row and is retried under `-r2`; a guard's refusal stops the grid, exit 2; E6 only on fifteen
  completed points), and runs every point on 2,400 bars of warm-up (section 2). Both are carried over, not new; the owner
  may confirm them on the sheet.
- **Q7. The exchange step sizes.** H3's freeze (decision B6) turned them on for decision-window runs, and H4 and H5
  carried that; this draft carries it for the forward readings (`h7.execution_flags`) and keeps them off on the
  development grid, as every burn-in grid ran. The proposal says neither.
- **Q8. The paper trial as a registered row.** The proposal counts it as one forward-reading row; how a trial whose
  window grows each day is registered, and what it records if the paper runner is not built by 2027-02-01, is not
  settled (the readings do not depend on it).
- **Q9. The venue precondition** (section 10.3): only the owner can settle it, and nothing live is built until it is.

---

## 13. Engineering prerequisites and the freeze checklist

**Before the freeze, by 2027-01-31** (proposal §5.1 items 1 to 3):

1. The forward-data guard and the forward-window declaration: **built** (E-72, E-73, E-74, E-75).
2. The H7 strategy code, its configuration files and the development grid's spec: **built** (E-76:
   `cts/strategies/lowvol.py`, `config/strategies/lowvol_beta_balanced.yaml`, `naive_lowvol.yaml`,
   `cts/research/campaign_h7.py::H7_DEV_SPEC`).
3. **This document**, drafted (E-78), with **the development grid's runner** (`scripts/experiments/run_h7_dev_grid.py`
   over `cts/research/campaign_h7.py`, E-78): a dry run that plans the fifteen points and reads no market data, and a real
   path through `run_set_from_store` that evaluates E6 as section 2 says. **Not run on real data.**
4. **The development grid on real data** (`H7-dev`, train-only; about 9 to 27 hours): the next task. E6 fires → H7
   closes; E6 passes → the freeze.
5. **The gate's reading of a fixed `V`** (section 8.3): `cts/validation/gate.py` computes `V` from the committed rows that
   span the family's decision window and refuses T2 under the fallback scope; it has no way yet to read the `V` this
   document fixes. A task before R36, and before the freeze if the owner wants the reading tested first.
6. **The test-split lock and a forward-window document**: E-75 left pinned as open that a document declaring a forward
   window could still unlock the test split; a parallel task (E-77) closes it. H7's item 3 is forward data only.
7. **The envelope pre-flight, the freeze sheet** (section 12's questions), `registered_utc`, the SHA-256 in
   `config/preregistration_h7.json`, the registry's import of the record and of the `H7-dev` rows, and the tag
   `h7-frozen` (proposal §5.1 item 3).

**After the freeze** (proposal §5.1 items 4 to 12): forward ingestion that fetches only after the freeze tag, with the
integrity checks fixed before it (item 4; a reading waits for its month's funding file); the paper runner and its
always-on host (item 5); the tracking check (item 6); and, only after R24 passes and on the owner's word, the venue
precondition (item 7), an exchange client and order path (item 8, a dependency or security decision proposed first,
`CLAUDE.md` rule 6), reconciliation (item 9), the three live gates (item 10), the owner's credentials (item 11), a month on
the testnet (item 12), and the small-live stage's 10 % permanent stop in a new risk file (section 7).
