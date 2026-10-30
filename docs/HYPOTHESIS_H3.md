# Pre-registration — hypothesis family H3 (cross-sectional funding-rate carry across Binance USDⓈ-M perpetuals)

**Status: FROZEN (E-48, 2026-10-28).** `registered_utc` is set in section 8.1; the SHA-256 of this committed file
and its commit are recorded in `config/preregistration_h3.json`, which the registry imports at bootstrap next to H1's
record, and the tag `h3-frozen` marks the record's commit after the merge. The user's written decisions are
`docs/decisions/h3_freeze.md` (answered item by item on 2026-10-28); the disclosures that sheet asked for are in
`docs/HYPOTHESIS_H3_ERRATA.md`. No decision-window run has been made at the freeze, and no bar of the validation split
(2024-02-01 →) or the test split (2025-06-01 →) has been read by any H3 strategy, universe or signal — the two reads
the errata disclose are the rename instants taken from validation-period kline timestamps and volumes (E-46) and a
single-symbol `buy_hold` probe of the family guard on two decision-window days of the train split under the `H3-dev`
id (2026-10-24). Every number in this document is either fixed a priori with its reasoning, or measured on the
burn-in window 2020-02-01 → 2021-01-31 (train data only) by the runs of section 12, whose scripts, captured outputs
and registry rows are in `docs/HYPOTHESIS_H3_calibration/`. The document governs H3 runs (`cts/validation/families.py`:
`--hypothesis-id H3` and `H3-dev` resolve to this file, its ceiling binds) and, since the freeze, admits
validation-reading trials under `H3`; the test split stays locked (section 6).

**At the freeze (section 13 has the checklist; every item was green on 2026-10-28):** E-45 (the Phase-2 limits of
section 7) and E-46 (the analytics of section 8: per-leg attribution, funding paid and received per symbol, the
concentration and delisting sensitivities as computed outputs, the funding regime, the BTC regime classifier,
expectancy as a ratio of sums) are merged; the user decided, in writing, the research scale (section 3.3), what an
INCONCLUSIVE outcome unlocks (section 11), the T9 reading of section 8 and to spend validation-reading trials on H3
despite the prior of section 0; `registered_utc` is set, the SHA-256 of the committed file is recorded in
`config/preregistration_h3.json`, the registry imports it and the tag `h3-frozen` follows the merge. Only now may the
first decision-window run be registered. Sections 1–12 are never edited after the freeze; implementation deviations
go to `docs/HYPOTHESIS_H3_ERRATA.md` (created at the freeze with the three disclosures of the sheet), dated and
measured, as `docs/HYPOTHESIS_ERRATA.md` does for H1. Thresholds are never loosened for H3 (plan G.6); a family that
cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds), H.3–H.5 (risk limits, the
H.4 calibration procedure, fail-safe behaviour), J (kill experiments), K.1/K.3 (paper trading, operator tiers).
Evidence references: `docs/decisions/next_family_proposal.md` (the accepted direction and decision window; §3 is
the design this document fixes), `docs/decisions/status_audit_2026-10-23.md` (the four things this document had
to settle: the T9 reading, the registered decomposition, the concentration diagnostic, the delisting rule),
`docs/BACKTEST_PROTOCOL.md` §5–§6 and §9–§10 (the harness as implemented), `docs/DATA_NOTES.md` §6–§10 (the
universe, the screen, delistings, placeholders, funding intervals), section 12 of this document (the burn-in
calibration), `docs/decisions/h3_freeze.md` (the user's decisions at the freeze, 2026-10-28; its last table holds
the orchestrator's verification of checklist items 1–5), `docs/HYPOTHESIS_H3_ERRATA.md` (the disclosures).

---

## 0. Scope and provenance (read this first)

**What H3 asks.** Across the liquid Binance USDⓈ-M perpetuals, is the funding a perpetual pays or receives a
return that persists *after* its own price risk, fees and slippage? Each day the rule shorts the names whose
realised funding over the last three days was the highest and goes long the names whose funding was the lowest,
dollar-neutral, sized to a volatility target, rebalanced daily. The return source is a payment stream the data
records at every settlement, not a price pattern inferred from bars; the risk is the price PnL of the basket.

**Null hypothesis H0.** Net of fees, slippage and funding, the ranked carry book has no edge on the decision
window: its Sharpe ratio is not distinguishable from zero, and it does not exceed passive exposure to the same
universe (`market_ew`) or the unranked carry rule (`naive_carry`).

**What this document fixes and why it is long.** H1 fixed one instrument, one unit and one signal. H3 has a
universe rule, a cross-sectional signal, two legs, a volatility target, a research scale, a portfolio risk
envelope, a delisting rule and a decomposition of its PnL, and the status audit of 2026-10-23 found that four of
these could not be left to post-hoc reading. Every value marked *(calibrate)* or *(assumption)* in proposal §3 is
fixed below with the value, the reasoning and the place it lives in code or configuration, and every
implementation choice E-44 left to this document (`docs/BACKTEST_PROTOCOL.md` §10.6; the E-44 hand-over's
"deviations" list) is decided here.

**Provenance disclosure.** H3 is the third family of the program and the first portfolio family. It is not a
post-hoc family in the sense H2 was (no validation bar has been read by anything H3-shaped), but it is designed
after H1's failure and after the 2026-10-23 audit, both of which inform what is registered as a diagnostic and as
a kill. Two consequences are pre-registered so that this cannot be hidden: the deflated-Sharpe trial count for H3
starts at the program-wide count of **39** validation-reading trials (rule R1, section 8: the 38 of the draft plus
the orchestrator's one-day validation probe of 2026-10-24, registered at the freeze, `docs/decisions/h3_freeze.md`
D1) and every run made while designing H3 — the five E-44 integration runs, the audit's attribution run, the twelve
calibration runs of section 12, the E-45 pre-flight and the E-46 campaign — is train-only (`reads_validation = 0`),
registered under `H3-dev`, and listed with its hashes (the 34 development rows are in the program registry since the
freeze, `config/registered_trials_h3_dev.json`, sheet item D3). The burn-in window is the only data this document
has looked at; the decision window has been looked at by no H3 strategy, universe or signal — the one run that
carried the `H3-dev` id inside it is a single-symbol `buy_hold` probe of the family guard on two train-split days
(2021-03-01 → 2021-03-02, BTCUSDT alone, made by the orchestrator on 2026-10-24), which produced no information about
H3 and is registered as a train-only row and disclosed in `docs/HYPOTHESIS_H3_ERRATA.md` (sheet item D6).

**What the burn-in already shows, stated before any decision-window run (section 12).** On six months of 2020
with the values fixed below, H3a makes +15.8 % on 10,000 USD at a gross exposure of 18 % of equity, of which
77 % is price PnL of the long leg and 23 % is funding; three names (CRV, THETA, LINK) are 65 % of the result;
the book has no measurable market beta (R² < 0.01); the realised drawdown is 2.2 %. Six months with a standard
error of about 1.4 on an annualised Sharpe carry no information about edge, and the concentration would fail the
pre-registered E8 kill of section 8 were it the decision window. The honest prior is therefore: the mechanism
(funding received, price PnL of the short leg negative in a rising market) is visible; whether the long leg's
price PnL is carry or a reversal of recently sold-off names is exactly what the decision window, with the
registered decomposition and the concentration kill, has to answer; and the power statement of section 8 says
a true annualised Sharpe near 1 passes T1 but not T2. **With this prior stated, the user decided on 2026-10-28 to
spend the validation-reading trials of section 9 on H3** (`docs/decisions/h3_freeze.md` A4): the two decision runs
first, with E0, E2, E1, E3, E8 and E9 evaluated on them before anything else is spent, accepting that every
decision-window trial raises rule R1's count permanently.

---

## 1. Hypothesis family, instruments, data

| Item | Pre-registered value |
|---|---|
| Family id | `H3`; development runs before the freeze carry `H3-dev` (same governing document, same ceiling, train-only by policy; section 13 verifies it) |
| Instruments | Binance USDⓈ-M, USDT-margined, linear perpetual futures (`contract_type = PERPETUAL`); the causal daily universe of section 1.1 chosen from `config/universe_screen.json`'s 237-symbol union, which is a data-loading superset and never the universe (`docs/DATA_NOTES.md` §7). `TRADIFI_PERPETUAL` contracts (stock and commodity perpetuals listed from 2025-12, none inside the decision window) and the 17 settled pseudo-symbols (`…SETTLED`, `…_SETTLED`; no funding data) are excluded by rule: the universe takes perpetuals only, read from the symbol name as `config/symbol_universe.csv` does (`cts/portfolio/universe.py`) and, since the freeze, by the file's `contract_type` field as well — `cts/data/symbol_universe.py` classifies a `TRADIFI_PERPETUAL` row as the kind `tradfi_perpetual`, which the universe loader refuses before any data is loaded (sheet item D5; absent from the code while the calibration ran, with no effect on any run, `docs/HYPOTHESIS_H3_ERRATA.md` E2) — and the freeze checklist asserts that no `TRADIFI_PERPETUAL` row of the universe file lies inside the decision window |
| Decision data | 1h klines (`futures/um`, Binance Vision bulk data, checksummed) per symbol, aligned on close time through one portfolio book (`docs/BACKTEST_PROTOCOL.md` §9) |
| Funding data | `fundingRate` per symbol: settlement instants, rates and the declared `funding_interval_hours`; the schedule is never assumed, the interval of a settlement is read from the data (section 1.2) |
| Mark data | 1h `markPriceKlines`: funding notional and the liquidation check use the mark known at the settlement instant; bars without one fall back to the kline close flagged `mark_missing` (H1 erratum E1 applies from the start) |
| Sizing | no fixed unit: target weights × a gross target = equity × min(1, σ_target / σ̂_t), σ_target 5 % annualised (section 3); gross never above 1 × equity; one net position per symbol; no pyramiding; research scale 10,000 USD (section 3.3) |
| Costs (base, 1×) | taker 0.04 % per fill, slippage 2 bp per fill (buy at `open × (1 + s)`, sell at `open × (1 − s)`), funding at every settlement for the position open at that instant at the mark known then (`payment = signed_notional × rate`); the cost multiplier scales fee and slippage, never funding; `config/execution/h3_research.yaml` |
| Fill model | market orders; decision at the close of bar *t* (the 00:00–01:00 UTC bar, section 1.4), fill at the open of bar *t+1* within its `[low, high]`; participation cap 0.1 % of the fill bar's quote volume per symbol, the excess rejected and recorded; forced close at a symbol's last traded bar at 2× slippage (section 7.6) |
| Risk envelope | `config/risk/h3.yaml` (section 7), hashed into every trial; the Phase-2 limits that need engine code are specified in section 7 and implemented by E-45 before the freeze |
| Decision frequency | once per UTC day, at the decision close; positions are held between decisions |

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

On decision day `d` the universe is the top **N = 30** candidates ranked by the **median daily quote volume
(USDT) over the trailing 30 calendar days as of `d − 1`** (the window `[d − 30, d − 1]`, right-closed on the
ranking day), ties by symbol name. A symbol is a candidate on `d` when all of the following hold, each evaluated
from data known at the decision close:

1. it is a perpetual (not a settled history, not a delivery contract; `TRADIFI_PERPETUAL` excluded as above);
2. its data has not ended (no forced close of section 7.6 has happened; `view.ended`);
3. it has a completed daily observation on `d − 1` (the daily quote volume is the sum of the 1h bars' quote
   volume per UTC day, completed days only; a day without a bar is not an observation; a day of zero-volume
   placeholder bars is an observation of zero);
4. it has at least **60** completed daily observations through `d − 1` (proposal §3: a candidate from its 60th
   day of data);
5. the trailing window holds at least **20** observations and their median is strictly positive.

Values: `top_n 30`, `trailing_days 30`, `min_history_days 60`, `min_window_obs 20`. Why these: 30 is the
proposal's breadth (a 6-name leg at a 20 % quantile, and 30 candidates exist from 2020-08 on, 80 from 2021-02,
`docs/DATA_NOTES.md` §7); the 30-day median is the E-42 screen's measure, robust to one-day spikes; 60 days of
history and 20 observations are the screen's own candidacy rule so that the harness's universe equals the
screen's causal lists exactly (tested on real data, `tests/test_daily_universe.py`). When fewer than `N`
candidates exist the universe is all of them (25 names on 2020-08-01 in the burn-in; never inside the decision
window). **Burn-in check (E-44 deviation 11, proposal §3):** on 2021-01-31, the last decision day of the burn-in,
the rule has **75 candidates** for the 30 places, and 30 from the first day candidates exceed 30 (`analyze_run.py`
output (5), section 12); the decision window never starts thin. A symbol without funding data (the first life of
relisted contracts, `docs/DATA_NOTES.md` §6) can be a candidate by volume but has no signal and is not ranked
(section 1.2), so it is never in a leg.

Why a causal daily rule rather than the screen's month-end lists: the screen ranks with a window that includes
the ranking day and is a backfill superset (`config/universe_screen.json` `causality`); the harness recomputes
the membership every day from bars through `d − 1`, and loading symbols that list later changes no decision
(`docs/decisions/status_audit_2026-10-23.md` item 4). A run's warm-up must cover the 60-day history
(section 6: 8,760 bars on the decision window, 2,400 on the burn-in).

### 1.2 The signal (`cts/strategies/carry.py::funding_rate_per_day`, `params.signal`)

For a universe symbol at the decision close `c`, the signal is the **realised funding rate per day** over the
trailing **3 days**:

`signal = Σ_i rate_i / Σ_i interval_i`, over the settlements `i` known at the close whose instant lies in
`(c − 3 d, c]`, with `interval_i` in days.

`interval_i` is the period settlement `i`'s rate applied to: the **observed spacing** since the previous
settlement, **capped at the interval the data declares** for it (`funding_interval_hours`, `docs/DATA_NOTES.md`
§9: a hole in the files covers at most the declared interval, a shortened schedule is read from the spacing); the
first settlement of a history takes the declared interval, else 8 h (`docs/BACKTEST_PROTOCOL.md` §10.1). This is
the time-weighted mean of each settlement's per-day-equivalent rate: a 4 h symbol paying 0.01 % six times a day
and an 8 h symbol paying 0.02 % three times a day both pay 0.06 % per day and rank equally; a mean of
per-settlement rates would rank the 4 h symbol at half its carry. The 1 h and 2 h episodes of `docs/DATA_NOTES.md`
§9 (an exchange shortening the schedule while the rate sits at its cap; 37 symbols since 2025-05, SOLUSDT in
the FTX week of 2022-11) need no special case: their settlements enter with their observed one- or two-hour
intervals, so the signal is what the symbol paid per day over the window, whatever the schedule. The 3-day
lookback holds 9 settlements on 8 h, 18 on 4 h, 36 on 2 h and 72 on 1 h; a window of 1 day (the grid's shortest)
holds 3 on 8 h.

A universe symbol **without a settlement in the window** has no signal, is not ranked, and is recorded per
decision (`no_signal` in `allocations.jsonl`); the legs are drawn from the ranked names only (section 1.3). On
the burn-in this happened on no decision day (`analyze_run.py` output (5): 0 names over 184 days); inside the decision
window it can happen in the two exchange-wide kline holes of 2022 (`docs/DATA_NOTES.md` §8) only if the funding
files have the same holes, and for a relisted contract's first life.

**Comparability across schedules is exercised by fixtures only.** All 82 symbols with bars in the burn-in were
on the 8 h schedule (`docs/BACKTEST_PROTOCOL.md` §10.8); `tests/carry_fixtures.py` and
`tests/test_carry_strategies.py` hold the 4 h / 8 h case. The first 8 h → 4 h move inside the decision window is
SOLUSDT on 2022-11-09, and 29 symbols change interval before 2025-06 (`docs/funding_intervals.json`).

Why 3 days: proposal §3's value, chosen a priori as the shortest window that averages over a full day on every
schedule and over the 8 h schedule's three daily settlements three times, so that one capped settlement does
not decide the rank. The grid of section 2 covers 1 and 7 days as a fragility measurement only.

### 1.3 The legs — H3a `rank_carry` and H3b `rank_carry_buffered` (`params.legs`)

The ranked universe, highest funding first, ties by name, of `n` names gives a leg size `k = ⌊q × n⌉` with
**q = 0.20** (`entry_quantile`; `k = 6` for `n = 30`, 5 for 25, 4 for 20). **H3a shorts the top `k` and goes
long the bottom `k`.** Equal dollar weight within a leg, legs of equal gross: weights `−½ / k` per short and
`+½ / k` per long, so the weights sum to zero (dollar-neutral) and their absolute sum to one. **When either leg
would be empty, both are** (dollar neutrality cannot hold with one leg; `k = 0` below five ranked names). A name
qualifying for both legs is dropped from both (fail closed; impossible for `q ≤ 0.5`).

**H3b** keeps H3a's signal, universe and weights and adds the rank buffer: a name **enters** a leg when it is
inside the top or bottom **20 %** (`entry_quantile 0.20`) and **leaves** it only when it is outside the top or
bottom **40 %** (`exit_quantile 0.40`), ranks measured in the day's ranked universe; a name that drops out of
the universe or whose data ends leaves its leg. Membership is strategy state (`state_dict`, checkpointed). The
configuration requires `entry < exit ≤ 0.5` for H3b and `exit = entry` for H3a. The buffer exists to halve
turnover (proposal §3): on the burn-in it cut the traded notional per day by 26 % (987 → 728 USD) and the leg
changes per decision from 5.4 to 3.8 names at the price of 7.6 / 8.4 names per leg instead of 5.85 (section 12).

Why 20 %: proposal §3's quintile — six names per leg are enough for the book to be a basket rather than a bet
on two names, and few enough that the signal's extremes drive it; 30 % is a grid point, never a selection.

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

Every strategy decides at the **close of the 00:00–01:00 UTC bar** (`decision_hour_utc 0`) and answers "hold"
at every other close; the fills happen at the **01:00 open**. Why this hour: 00:00 UTC is a settlement instant
on every schedule the exchange has used (8 h: 00/08/16; 4 h: 00/04/…; 2 h and 1 h likewise), so the decision
sees the day's first settlement and the previous day's complete settlements; the daily quote-volume series of
section 1.1 is complete for `d − 1` at this close; the fill is one hour after the settlement, outside the
minutes around a settlement where the mark and the last price are known to dislocate (an assumption about
microstructure, not measured here); and the hour is a liquid one for the Asian session. The decision hour is a
single pre-registered value; no other hour is run inside H3.

### 1.5 Closed symbol-trade (used by every count in this document)

Per symbol, in the portfolio book: a trade opens when the symbol's position leaves zero and closes when it
returns to zero; a reversal (never produced by H3a/H3b, which close before they open the other side; possible
for `naive_carry`) closes one trade and opens the next; a forced close of section 7.6 closes the trade. "Closed
symbol-trades in the decision window" counts closing fills whose fill time lies inside the window. Per-trade
PnL as `docs/BACKTEST_PROTOCOL.md` §6. **Per-trade expectancy (E2) is the ratio of sums**: Σ net PnL of the
closed symbol-trades ÷ Σ their entry notionals; the mean of per-trade ratios of `cts/analytics/metrics.py`
(`expectancy_fraction_of_notional`, a mean of ratios, audit item 6) is reported alongside and is not the
criterion. E-46 implements the ratio of sums from the per-trade list; until then section 12 approximates it as
net PnL ÷ (traded notional / 2). (E-46: `cts/analytics/metrics.py` `TradeStats.expectancy_ratio_of_sums` and
`cts/analytics/decomposition.py::expectancy_ratio_of_sums`; the burn-in values next to the approximation in
`docs/HYPOTHESIS_H3_calibration/outputs_e46.txt` (10).)

A **decision day with a full book** is a decision at which both legs hold their full size: exactly `k` names
per leg for H3a, at least `k` per leg for H3b (`analyze_run.py` output (10)).

---

## 2. Parameters: primary configuration and the exact grid

**Primary configuration (the only configuration whose result decides the hypothesis):**
`lookback_days 3`, `top_n 30`, `entry_quantile 0.20`, `exit_quantile 0.20` (H3a) / `0.40` (H3b),
`decision_hour_utc 0`, `sigma_target_annual 0.05`, `vol lookback_days 30`, `warmup_gross_fraction 0`,
`gross_fraction 1.0`, `min_notional_default_usd 5`, as in `config/strategies/rank_carry.yaml` and
`rank_carry_buffered.yaml` (a test asserts the YAML values equal section 8.1).

**Fragility grid (E6, T7; never used to choose a configuration).** The Cartesian product
`lookback_days ∈ {1, 3, 7} × top_n ∈ {20, 30, 40} × entry quantile ∈ {20 %, 30 %}` = **18 points per variant**
(H3b's exit quantile at a grid point is `min(2 × entry, 0.5)`, i.e. 0.40 at the 20 % points and 0.50 at the 30 %
points, since the configuration requires `exit ≤ 0.5`). Written out as `(lookback, N, q)`:

| lookback | grid points |
|---|---|
| 1 | (1,20,20) (1,20,30) (1,30,20) (1,30,30) (1,40,20) (1,40,30) |
| 3 | (3,20,20) (3,20,30) **(3,30,20)** (3,30,30) (3,40,20) (3,40,30) |
| 7 | (7,20,20) (7,20,30) (7,30,20) (7,30,30) (7,40,20) (7,40,30) |

**Where the grid runs (section 9).** First on the **burn-in** (36 train-only trials, not counted): a cliff there
— an adjacent-point drop larger than 30 % of the grid's maximum net Sharpe, or a plateau score below 0.6 — kills
the variant (E6 on the burn-in is a kill only; six months cannot pass T7). Then on the **decision window** for a
variant that has passed E1–E5, E8 and E9, 18 counted trials, from which T7 is evaluated; if both variants
qualify, the grid of the variant with the higher net Sharpe at its decision run is run first, and the second
variant's grid only if the first fails T7 (section 9 explains the count). The plateau score is the mean over the
18 Sharpes divided by their maximum (the whole grid is the neighbourhood, as `docs/BACKTEST_PROTOCOL.md` §7 reads
H1's 27-point grid); a cliff is an adjacent-point drop larger than 30 % of that maximum, adjacency along one axis.
Moving to a grid point because it looked better is a selection, is not allowed inside H3, and would require a
new family with PBO applied to the selection.

---

## 3. Sizing: the volatility target, the research scale, minimum notionals and rebalance deltas

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

At every decision: **gross target = equity × gross_fraction × f**, `gross_fraction = 1.0` (the Phase-1
leverage rule, which the risk engine enforces anyway) and **`f = min(1, σ_target / σ̂_t)`**. `σ̂_t` is the
trailing realised volatility, annualised with √365, of the **unit-gross basket** the weights describe — the
equal-weight long-short basket of H3, the equal-weight long basket of `market_vol_targeted`, the signed basket
of `naive_carry` — over its last **30 returns between consecutive decisions**: at each decision the return of
the previous decision's basket, `Σ w_prev × (p_now / p_prev − 1)` at the latest closes the view knows, is
appended; a decision with no basket records no return; a symbol without a price at either end contributes
nothing. Target notional per symbol = weight × gross target. Why the basket's volatility rather than the
equity's: the equity curve already carries `f`, so its volatility would be the target by construction; the
basket's volatility is the quantity the target has to divide. Why 30 decisions: one month of daily
observations, the shortest window at which the estimate's standard error (≈ 13 %) is below the day-to-day
variation of the factor it produces, and the value proposal §3 names.

**Warm-up rule: no exposure while `σ̂_t` is not warm** (`warmup_gross_fraction 0`). Thirty basket returns need
thirty decisions with a non-empty basket, hence a universe, hence 60 days of history: the warm-up of section 6
makes the estimate warm before the first in-window decision (2020-07-22 for the burn-in runs; warm at every
in-window decision, 184 of 184, section 12). Why not a floor fraction: a volatility target without an estimate
is a guess, and every uncertainty of this platform resolves to *no new exposure* (plan H.5); inside the window
the estimate is always warm, so the rule has no effect on the decision runs and only protects a mis-configured
one.

### 3.2 σ_target = 5 % annualised, derived from the two drawdown bounds

Proposal §3: the largest value for which the expected maximum drawdown bound over the window stays under the
15 % halt. The decision window is 1,581 days = 37,944 hours = **4.332 years** (`T`). For a driftless path with
annual volatility σ, the expected maximum drawdown over `T` is `√(π/2) σ √T = 1.2533 σ √T` (continuous time;
20,000 simulated daily-step paths give 1.223), its 95th percentile is **2.214 σ √T** and its 99th 2.768 σ √T
(`power_dsr_h3.py` (A), seed 20261017). Two bounds follow:

* **expected-drawdown bound at the halt level:** `1.2533 σ √T ≤ 0.15` → σ ≤ **5.75 %** (the expected maximum
  drawdown over the window stays under the 15 % halt level; the halt itself is the 1.44 σ√T event stated below);
* **budget bound (T9, 25 % of capital at the 95th percentile):** `2.214 σ √T ≤ 0.25` → σ ≤ **5.43 %**.

The smaller, floored to the 0.5 % step (the H2 convention of a fixed step so that the derivation cannot land on
a tuned decimal), gives **σ_target = 5.0 %**. At 5 %: expected maximum drawdown 13.0 %, p95 23.0 %, p99 28.8 %
over the window; the 15 % halt is a 1.44 σ√T event, i.e. the halt is expected to trigger with a probability of
the order of one in three over 4.3 years under the null — which is why the halt is resumable (section 7.1).
The T9 budget bound binds, not the expected-drawdown bound. Nothing in the derivation uses burn-in data; the burn-in checks it:

| burn-in run (section 12) | σ_target | realised annualised volatility of hourly returns | observed max drawdown | T9 p95 (USD / returns) |
|---|---:|---:|---:|---|
| H3a `rank_carry` | 3 % | 3.7 % | 1.44 % | 2.22 % / 2.11 % |
| H3a `rank_carry` (primary) | **5 %** | **6.1 %** | **2.23 %** | **3.78 % / 3.43 %** |
| H3a `rank_carry` | 8 % | 9.7 % | 3.50 % | 6.30 % / 5.45 % |
| H3b `rank_carry_buffered` | 5 % | 6.1 % | 2.62 % | 4.09 % / 3.72 % |

The realised volatility runs about 20 % above the target (the 30-day estimator lags; the burn-in's σ̂ ranged
0.13–0.47), the drawdowns scale with it, and over six months nothing approached the halt. The sensitivity runs
show what the target does to the book, not which target is best: 3 % drives the fill sizes into the dust
(median fill 67 USD, 897 skips), 8 % raises the participation-cap rejections from 31 to 96 and the largest
single-name exposure to 6.5 % of equity. **5 % is fixed by the bounds, and 3 % and 8 % are not pre-registered
alternatives.**

### 3.3 The research scale — 10,000 USD (proposal §7 item 3; decided by the user on 2026-10-28)

> **Decided by the user on 2026-10-28 (`docs/decisions/h3_freeze.md` A1): the research scale is 10,000 USD**
> (`config/execution/h3_research.yaml`, `initial_equity_usd`) — the working assumption of this document and of every
> run in section 12, confirmed. It is a research setting, not a capital allocation: real capital, if it ever comes,
> will be smaller than this (plan L.15 stays open). Nothing is re-run.

The arithmetic that justifies it (`power_dsr_h3.py` (B)): twelve positions at the full factor are
10,000 / 12 = **833 USD** per name, 167 × the 5 USDT minimum notional of an alt perpetual, 42 × the 20 USDT of
ETH/LTC/LINK/BCH/ETC and 17 × the 50 USDT of BTCUSDT; at the burn-in's typical factor of 0.19 they are
**158 USD**, still 32 × / 8 × / 3.2 × the minimums. The source of the minimums is `config/symbol_universe.csv`
`min_notional` (the `exchangeInfo` snapshot of 2026-10-18, 5 USDT for 863 of 869 perpetuals, 20 for five, 50 for
BTCUSDT; `docs/DATA_NOTES.md` §6), passed per symbol to the allocator by the CLI. **The 32 ended symbols without a
snapshot value take the default of 5 USDT** (`min_notional_default_usd 5`, `docs/DATA_NOTES.md` §10 item 7): the
modal value, and every one of those 32 is an alt that was delisted before 2026, for which no larger minimum is
documented; a larger default would skip more deltas and drift the book further, which is the only effect of
the minimum in a backtest (no fill below any minimum is ever simulated).

What the scale does not buy: a quantity is rounded down to the exchange step size (1e-8 in the research
configuration; the real step sizes of `docs/DATA_NOTES.md` §6, `LOT_SIZE.stepSize` per symbol, are passed by every
decision-window run — `--exchange-step-sizes`, decided by the user on 2026-10-28, `docs/decisions/h3_freeze.md` B6,
recorded in section 8.1 `h3.execution_flags`; the burn-in runs of section 12 ran without them, and section 12.3
measures what they cost: −22.71 USD on the H3a burn-in), and the participation cap of section 8 already clips thin
names at this scale in 2020 liquidity (section 3.5).

### 3.4 Rebalance deltas below the minimum: skipped, recorded, and the drift that implies

At every decision the allocator compares the target notional with the current one. An opening or increasing
intent, or a *partial* reduction, below the symbol's exchange minimum is **skipped and recorded**
(`allocations.jsonl` `skipped`, reason `below_min_notional`); a full close is never skipped (a position must stay
closable). The risk engine then refuses any order below **`min_order_notional_usd` = 10 USD** (2 × the 5 USDT
alt minimum, the same ratio as phase1's 100 = 2 × BTC's 50; `config/risk/h3.yaml`). So the pre-registered
**rebalance threshold is `max(exchange minimum, 10 USD)` per order**; no relative band (a fraction of the
target) is pre-registered, because it would be a new parameter tuned to nothing. Consequence: the book drifts
from its targets by at most 10 USD per name per day — 6.3 % of a 158 USD position at the typical factor, 1.2 %
of an 833 USD one at the full factor — and the drift is carried in the records. On the burn-in H3a skipped 656
intents (2,857 USD in total, median 2.97 USD) and the engine refused 172 (`analyze_run.py` output (6)); nothing below a
minimum was ever filled (audit item 5). The daily turnover of 9.9 % of equity (H3a) and 7.3 % (H3b) is what the
decision window's E2 test measures.

### 3.5 The capacity ceiling (participation cap, as `docs/BACKTEST_PROTOCOL.md` §4 does for BTC)

An order fills in full only up to 0.1 % of the fill bar's quote volume; the excess is rejected and recorded and
the trial is flagged `capacity_limited`. On the burn-in (`capacity.py`): the 53 names that were ever in the
universe had a median fill-bar (01:00 UTC) quote volume of 856,690 USD for the median name (211,774 for the
thinnest, 120 M for BTC), so the cap allows about **857 USD** per order on a typical name and **27 USD** on the
thinnest name's 1st-percentile hour; the run's orders had a median of 108 USD, a p95 of 286 and a maximum of
363, and **31 of 1,738 fills were clipped** (1,874 USD of 182,000 traded, 1.0 %). The research scale is
therefore already at the edge of the cap on the thinnest names in 2020 liquidity, and could grow by about 3 ×
before the median name's median hour clipped a p95 order; in the decision window the 30th-ranked name's median
daily volume is 10–30 × larger (3.7 M USDT in 2020-10, 66 M in 2021-02, about 100 M from 2022 on,
`docs/DATA_NOTES.md` §7), so the same rule allows a scale of the order of 10⁵ USD there (an estimate from those
ratios, not a measurement). The cap is part of the fill model, not a criterion: the gate reads
`capacity_limited` and the rejected notional as a diagnostic, and the liquidity cap of section 7.5 is the
risk-layer rule that scales with the symbol. Impact beyond the 2 bp allowance is not modelled (plan L-18).

---

## 4. Regime definitions

### 4.1 Market regime: the H1 §4 BTC classifier (E-12b), unchanged

Five regimes plus `UNKNOWN` from BTCUSDT 1h (SMA 50 / SMA 200 trend ratio with 1.05 / 0.95 bands, 30-day realised
volatility ranked over 90 days, 2-bar hysteresis, 24-bar dwell, 2,880-bar warm-up, no interpolation), exactly
as `docs/HYPOTHESIS.md` §4; the label in force at the previous close of **BTCUSDT** is the portfolio's market
regime for the bar (`docs/BACKTEST_PROTOCOL.md` §6 stratification). The classifier is still the E-12a stub
(`cts/features/regime.py` returns `UNKNOWN`); **it must exist before E5 is evaluated** (section 13), and T8 is
"not evaluable" (blocking a PASS) without it. No regime-gated variant is pre-registered for H3 (H1's gate rule
is a breakout rule's; a carry book has no a-priori reason to stand aside in `SIDEWAYS`).

### 4.2 Funding regime (new; causal; computed from the run's own decision records by E-46)

At every decision close, the **universe median of the per-day signal** of section 1.2 over the day's ranked
names, `m_d`, is the day's funding level. The funding regime of decision day `d` is **`HIGH_FUNDING`** when
`m_d` is above the **median of `m` over the 364 calendar days `d − 364 … d − 1`** (the interval `(d − 365, d − 1]`,
as implemented; the phrase fixed at the freeze, `docs/decisions/h3_freeze.md` C3) and **`LOW_FUNDING`** otherwise;
`UNKNOWN` while fewer than **250** daily observations exist in that window. The label of decision `d` is in force for
the bars from `d`'s fills to the next decision (causal: it uses only decisions at or before the close that produced
it). Why this definition: proposal §3's "median universe funding above / below its trailing
one-year median"; the per-day signal is the quantity the rule ranks on, so the regime measures whether carry
was rich or thin relative to the past year without a fixed level that would be tuned; 250 observations (68 % of
the year) let the first in-window day (2021-02-01, with ~335 universe days behind it from 2020-03) be labelled.
The warm-up decisions of a run are in `allocations.jsonl` with `in_window = false`, which is where E-46 reads the
trailing year from. T8 and E5 use both regime families (section 8). (E-46: `cts/analytics/regimes.py::funding_regime`,
output `funding_regime` of `cts/analytics/h3.py::analyze_h3_run` — the label per decision day and `labels_in_force`
per close; `docs/BACKTEST_PROTOCOL.md` §10.7 records the one-day reading of the window's bounds.)

### 4.3 Calendar-year slices (E5)

The net PnL and the net Sharpe of the decision window are reported per calendar year: 2021 (from 02-01), 2022,
2023, 2024, 2025 (to 05-31). Proposal §5: "a result driven by 2021 alone should not pass E5/T8"; E5 kills on it
(section 8).

---

## 5. Baselines (five registered trials, same harness, same universe rule, same costs, same window, same envelope)

| id | Rule (decision at the 01:00 close of section 1.4 unless stated; fills at the next open) | Sizing under the H3 envelope |
|---|---|---|
| `flat` | no exposure; Sharpe 0 by construction (the yardstick) | — |
| `market_ew` | equal-weight long of the day's universe (section 1.1), rebalanced daily | **full gross**: gross = 1 × equity, no volatility target (`sizing.gross_fraction 1.0`, `vol_target.enabled false`) — passive exposure to the universe, which the 15 % halt of section 7.1 halts and resumes as the market does (on the burn-in it halted once, 2020-09, under the non-resumable development file; under `h3.yaml` it resumes after 48 h) |
| `market_vol_targeted` | the same weights through the volatility target of section 3 (σ̂ of the equal-weight long basket) | σ_target 5 %, lookback 30, warm-up fraction 0: the comparable-risk passive exposure |
| `naive_carry` | short every universe name whose **last known settlement rate** is positive, long every one whose rate is negative, equal weights `∓1/n`, no ranking, **not dollar-neutral** | through the same volatility target as H3a (σ̂ of its signed basket), so that the comparison with H3a isolates the ranking; on the burn-in it was net short 26 of 29 names and its basket volatility was the market's (section 12) |
| `btc_buy_hold` | long BTCUSDT from its first in-window bar, never rebalanced | **a fixed 10 % of equity at entry** (`sizing.gross_fraction 0.10`: one order of 1,000 USD at the research scale, the H1 unit; no volatility target), so that the baseline is a true buy-and-hold the envelope does not halt: BTC's worst drawdown of the window (≈ 77 %, 2021-11 → 2022-11) is 7.7 % of equity at this fraction. Phase1's 1,000 USD order cap would refuse a 10,000 USD order; the H3 envelope's per-asset cap (1,500 USD, section 7.2) admits this one. The daily-loss rule still flattens it on a day when BTC's move exceeds 3 % of equity ÷ the drifted notional (once on the burn-in, 2021-01-11, with the notional at 2,924 USD after BTC tripled; re-entry at 10 % of equity the next day; H1's buy-and-hold had five such flattens on validation) — the envelope is part of the system and the Sharpe comparison uses the series as it is |

Lookbacks (the universe history, the volatility estimator, the regime warm-ups) may use bars before the window
start; nothing is fitted. Volatility matching to 20 % annualised is applied ex post to each equity curve for
return and drawdown comparisons; Sharpe is scale-invariant and the T6 comparisons use the unscaled series. The
limits of section 7.3–7.4 that exist to keep a *hedged* book hedged (the net-drift cap and the correlated-exposure
factor) are, by their definition, satisfied by the passive long baselines (their target net is their gross) and
are not applied to them; everything else of section 7 applies to every run.

---

## 6. Decision window, burn-in, splits and the test-split rule

| Window | From | To | Role in H3 |
|---|---|---|---|
| burn-in | 2020-02-01 00:00:00.000 (data starts 2020-01) | 2021-01-31 23:59:59.999 | **calibration only** (section 12): the universe depth check, the signal and sizing mechanics, the envelope pre-flight, the burn-in grid. Train data. Not part of the decision window; **nothing seen on it decides anything**, and no run of this document has a window end later than 2021-01-31T23:59:59.999Z |
| **decision window** | **2021-02-01 00:00:00.000** | **2025-05-31 23:59:59.999** | the **decision** window (proposal §7 item 2, accepted 2026-10-18): every criterion of section 8 is evaluated here and only here; 37,944 hours, 1,581 decision days; it spans the train split (to 2024-01-31) and the whole validation split (2024-02-01 → 2025-05-31) of `config/splits.json`, so every decision-window trial is validation-reading and counts (rule R1) |
| test | 2025-06-01 00:00:00.000 | 2026-10-15 23:59:59.999 | confirmation only, opened once program-wide; **locked** |

Why the window can move for H3 and what has been seen on it: `docs/decisions/next_family_proposal.md` §1
(the H1 rule, buy-and-hold, Donchian and the TSM baselines on BTCUSDT have been seen on 2020-02 → 2025-05;
nothing cross-sectional and no funding signal). The year before the window is the burn-in because the
perpetual universe was thin then (3 … 25 candidates until 2020-08, `docs/DATA_NOTES.md` §7) and because the
volatility target and the limits need a window outside the decision window (plan H.4).

**Warm-up.** Decision-window runs use the harness default of **8,760 bars** (365 days before 2021-02-01,
from 2020-02-01, the start of Vision's futures history): it covers the 60-day universe history, the 30 decisions
of the volatility estimator, the 2,880 bars of the BTC classifier and the 365-day trailing median of the
funding regime. The decisions are identical for any warm-up of at least 100 days (the burn-in runs used 2,400
bars; section 12), because nothing before the 60-day history and the 30 basket returns reaches a decision.

**Single-opening rule (program-wide; `docs/BACKTEST_PROTOCOL.md` §5, E-38).** The test split is opened exactly
once, for exactly one configuration, by whichever family first passes its validation criteria; after that
opening no family opens it again (`config/test_split_opened.json`). Within H3 the candidate is chosen by the
H1 rule: the variant (H3a or H3b, primary configuration) with the higher decision-window DSR among those that
passed every criterion of section 8. If neither passes, the test split is not opened for H3. On the test split
T13 applies (section 8). Mechanics: the loader and the harness refuse any window touching the split unless
`--unlock-test` is passed **and** this document exists **and is frozen** (`registered_utc` set; a draft cannot
unlock, `cts/backtest/splits.py::document_is_draft`) and, at Stage 5, its hash equals
`config/preregistration_h3.json`.

**The split lock of every H3 run before the freeze — enforced in code, not only by policy.** While this
document is a draft (`registered_utc` unset), both harnesses refuse, before registration, any trial under `H3`
or `H3-dev` whose window intersects the validation split (`cts/backtest/splits.py::guard_family_may_register`,
`UnfrozenPreregistrationError`, named after the document and the freeze); train-only windows are admitted. So
no window end later than 2024-01-31T23:59:59.999Z is possible before the freeze, and for calibration none later
than 2021-01-31T23:59:59.999Z by this document's rule; the freeze checklist still asserts that every `H3-dev`
row has `reads_validation = 0`. A withdrawn family's document (`docs/HYPOTHESIS_H2.md`) governs nothing and the
harnesses refuse every trial under it (`WithdrawnFamilyError`).

---

## 7. Risk envelope (the specification E-45 implements; `config/risk/h3.yaml` for the keys the loader accepts)

Every value below is pre-registered here, hashed into every H3 trial through `config/risk/h3.yaml`, and never
tuned per trial. The loader accepts the nine Phase-1 keys, the two resumable-halt keys (`cts/config/loader.py`;
`docs/RISK_POLICY.md` §3, E-33) and, since E-45, the eight Phase-2 keys of sections 7.2–7.6
(`PHASE2_RISK_LIMIT_KEYS`; `docs/RISK_POLICY.md` §8): **`config/risk/h3.yaml` is complete** — every key of 7.1–7.6 is
explicit in it, the file equals the `h3.envelope` block of section 8.1 (tested), its hash is `50a66f00…` (the
eleven-key file of the section 12 runs was `a7179837…`, section 12.3) and it never changes after the freeze. Sections
7.3–7.6 were E-45's specification; each is implemented and tested, and the readings E-45 fixed where this section left
room were **confirmed by the user at the freeze** (`docs/decisions/h3_freeze.md` B1–B5; `docs/BACKTEST_PROTOCOL.md`
§10.7 lists them). Decision-window runs pass the exchange step sizes (`--exchange-step-sizes`; B6, section 8.1
`h3.execution_flags`, read by the campaign runner); the burn-in references of section 12 ran without them.
`config/risk/h3_dev.yaml` (development: phase1 with the two order bounds opened) is **not for any decision-window
run**; `config/risk/phase1.yaml` is H1's and untouched.

**Calibration procedure (plan H.4, as applied here).** For each limit: (1) state the quantity it bounds and the
a-priori value from the design (the fractions of equity the weights imply at the full factor); (2) measure the
quantity's maximum on the burn-in under the primary configuration with the limit absent or non-binding
(`h3_dev.yaml`, section 12); (3) set the limit at the a-priori value with a safety factor of at least 1.2 over
the burn-in maximum (the H2 convention), rounded to a round number; (4) re-run the burn-in under the file
(**pre-flight**, section 12.3) and require that nothing changes that the limit was not meant to change. The
H.4 unlock "only by a Gate C PASS" of `docs/RISK_POLICY.md` §7 concerned recalibrating H1's limits from H1's
accepted curve; H3's envelope is calibrated before its freeze on train data, as H2's was, which is what plan
H.4's "calibration window outside the decision window" requires.

### 7.1 Drawdown halt with resume, permanent stop, daily loss (the H2 design, `docs/HYPOTHESIS_H2.md` §7.2)

| Element | Pre-registered rule | Value in `h3.yaml` |
|---|---|---|
| Halt trigger | equity drawdown ≥ **15 %** from the reference peak (the running maximum of equity since the run start or the last resume), evaluated at every close on the portfolio equity | `drawdown_halt_pct 15.0` |
| On halt | flatten every position with reduce-only intents at the next open; state `HALTED`; `halt_until = halt close + 48 h`; no opening or increasing intent while halted; reduce-only exits pass | `drawdown_halt_cooldown_hours 48` |
| Resume | at the first close at or after `halt_until` the state returns to active and the reference peak is reset to the equity at that close; the strategy's next decision may re-enter | (E-33 semantics) |
| Permanent stop | equity drawdown ≥ **25 %** from the all-time peak (never reset): flatten, `STOPPED`, no resume in a backtest; operator-only in paper/live (plan H.5) | `drawdown_stop_pct 25.0` |
| Daily loss | ≥ **3 %** of start-of-day equity: flatten, no new exposure until the next UTC day | `max_daily_loss_pct 3.0` |

Values and why: 15 % and 25 % are H1's halt and the T9 budget (never loosened); the 48 h cooldown is the plan's
operator-review window (K.3) and spans two UTC days so that a daily-loss cycle completes before re-entry; at
σ_target 5 % the daily-loss rule is a 10 σ day for the carry book (daily σ ≈ 0.26 %) and never fired on the
burn-in (0 of 184 days; it fired once for `btc_buy_hold`, section 5). Under the null the halt is a 1.44 σ√T event
(section 3.2) and the stop a 2.40 σ√T one. Burn-in: no halt, no stop for any carry run; `market_ew` at full
gross halted once (2020-09, −15.04 %) under the development file and stayed halted (no cooldown there), which
the H3 file's resume changes.

### 7.2 Per-asset, order, gross and minimum-order limits (in `h3.yaml`)

| Limit | Rule | Value | Derivation (H.4) |
|---|---|---|---|
| per-asset cap | position notional of one symbol ≤ **15 % of equity** | `max_position_notional_usd 1500` and `per_asset_fraction_of_equity 0.15` (E-45: the cap in force is the smaller of the fixed value at the research scale and the fraction of current equity) | a-priori: a full-factor leg name is 1/12 of equity for `N = 30` (8.3 %), 1/8 for the grid's `N = 20` (12.5 %); 15 % covers both with 1.2× over the latter; burn-in maximum 4.06 % of equity (H3a), 4.31 % (H3b), 6.45 % at σ 8 % — 3.7× below the cap. Until E-45 the USD value binds only if equity grows past 1.8× (30 names) or 1.2× (20 names) at the full factor; an opening intent above it is **reduced** to the cap (`reduced:position_limit`), recorded |
| order cap | one order ≤ the per-asset cap | `max_order_notional_usd 1500` | a leg name enters in one fill; `btc_buy_hold`'s 1,000 USD entry passes |
| gross cap | Σ \|position notional\| ≤ **1 × equity** | `max_leverage 1.0` | Phase-1 rule, unchanged; an opening intent past it is reduced (`reduced:leverage_limit`) |
| minimum order | order ≥ **10 USD** | `min_order_notional_usd 10` | section 3.4 |
| funding cap | no opening of same-direction exposure at a settlement rate above **0.3 %** | `max_funding_rate_abs 0.003` | unchanged; it protects the long leg against paying an extreme rate and never binds the short leg (burn-in: 0 refusals for the carry runs, 4 for `market_ew`) |
| abnormal volatility | no new exposure while the 24-bar realised volatility exceeds **3 ×** its causal 720-bar baseline | `max_realized_vol_multiple 3.0` | unchanged; 24 refusals on the burn-in (1.2 % of intents) |
| stale bars | no new exposure while the symbol's last bar is older than **2** intervals | `stale_bar_intervals 2` | unchanged; the delisting window of 7.6 builds on it |

### 7.3 Net-exposure drift cap (E-45)

Let the strategy's **target net** be Σ of its target weights × the gross target (0 for H3a/H3b, +gross for
`market_ew` and `market_vol_targeted` and `btc_buy_hold`, Σw × gross for `naive_carry`). At every decision,
after the intents are planned: **|actual net − target net| ≤ 10 % of equity**; on breach the allocator adds
reduce-only intents on the larger leg until the bound holds (closing the smallest positions of that leg first,
never opening). Why: a dollar-neutral book is neutral only at the instant of rebalance; between decisions the
legs drift with their prices, and skipped dust deltas (section 3.4) add to it; the cap bounds the market risk
the book can carry through a day. H.4: burn-in maximum |net| / equity **3.0 %** (H3a; mean 0.4 %), 3.2 % (H3b),
6.2 % at σ 8 %; the a-priori worst case is a 20 % relative move between the legs at the full gross (10 %); 10 %
is the a-priori value, 3.3× the burn-in maximum. **The quantity the implemented rule reads is the post-exit net** —
the net the book carries after the plan's reduce-only exits have filled and before its opening intents (which the
engine may refuse) — and under this reading the burn-in maximum is **9.17 % of equity (H3a) / 6.41 % (H3b)** against
the 10 % cap, a different quantity from the current-net 3.0 % / 3.2 % above (section 12.3's successor paragraph). On a
breach the heavier leg's smallest post-exit positions are closed in full, smallest first, until the bound holds; a
position whose full close would overshoot the bound is cut by exactly the excess (floored at the exchange minimum)
and the trim stops; a planned increase of a trimmed name is dropped; nothing is opened. The limit therefore **will act
on some decision-window days**, and every action is recorded (`allocations.jsonl` `net_drift.trims`, `metrics.json`
`net_drift_breaches` / `net_drift_trims`). Reading, trim rule and the unchanged 10 % value were confirmed by the user
on 2026-10-28 (`docs/decisions/h3_freeze.md` B2). For the passive long baselines the drift is zero by definition
(their target net is their gross) and the rule never acts; `naive_carry`'s target net is its own signed sum.
Key in `h3.yaml`: `net_drift_fraction_of_equity_max 0.10` (E-45; `docs/RISK_POLICY.md` §8).

### 7.4 Correlated-exposure factor (E-45)

At every decision, with β_i the OLS slope of symbol *i*'s daily return (between decision closes) on BTCUSDT's
over the trailing **30 decisions** (β_i = 1 when fewer than 20 pairs exist: fail closed), the book's
**BTC-equivalent exposure** is `|Σ_i w_i β_i| × gross`. Rule: **≤ 10 % of equity**; on breach the gross target
is scaled down to meet it (the weights, hence the dollar neutrality, are unchanged). Why: a dollar-neutral
basket of alts carries "alt beta" (proposal §5) when the long leg's betas exceed the short leg's; 10 % of equity
in BTC-equivalent exposure is the size of the `btc_buy_hold` baseline, the passive exposure the rule is supposed
to beat, and the book may not quietly become it. H.4: the burn-in's ex-post regression of the daily portfolio
return on BTC's gives β = −0.006 (R² 0.006) for H3a and −0.007 for H3b, and per leg |β| ≤ 0.010; the
per-decision series of `Σ w_i β_i` is an E-46 output (section 13; `allocations.jsonl` `beta_exposure.sum_w_beta`,
summarised by `cts/analytics/h3.py::envelope_summary`). **The per-decision 30-pair betas are not the ex-post
β ≈ 0:** on the burn-in the per-decision |Σ wᵢ βᵢ| reached **0.374 (H3a) / 0.393 (H3b)** and the BTC-equivalent
exposure **9.91 % / 8.71 % of equity** against the 10 % cap (section 12.3's successor paragraph), so the limit **will
act on some decision-window days**; every scale-down is recorded (`allocations.jsonl` `beta_exposure`, `metrics.json`
`beta_breaches` / `beta_scale_downs`). As implemented: a return pair exists only when the symbol and BTCUSDT both
closed at two consecutive decisions; β = 1 below 20 pairs and on a flat reference; the gross the rule bounds and
scales is the σ-targeted gross target of section 3 (the exposure actually carried); the scale-down is
`gross = cap / |Σ wβ|` with the weights unchanged; with no pairs at all every β is 1 and a dollar-neutral book's
Σ wβ is 0, so the fail-closed value protects a one-sided book, not a hedged one. Reading and the unchanged 10 % value
were confirmed by the user on 2026-10-28 (`docs/decisions/h3_freeze.md` B3). The rule applies to the hedged books
(H3a, H3b, `naive_carry`); for the passive long baselines the BTC-equivalent exposure *is* the baseline (section 5).
Keys in `h3.yaml`:
`btc_equivalent_exposure_fraction_max 0.10`, `beta_lookback_decisions 30`, `beta_min_pairs 20` (E-45).

### 7.5 Liquidity cap per order (E-45)

An order's notional ≤ **0.5 % of the symbol's trailing-30-day median daily quote volume** as of `d − 1` (the
universe measure of section 1.1, known at the close); an intent above it is reduced to the cap and recorded.
Why: the participation cap (0.1 % of one bar) is the fill model's; this is the risk layer's rule that an order
may not be a visible share of a day's trading. H.4: burn-in maximum order / median daily volume
**3.7 × 10⁻⁵** (median 1.4 × 10⁻⁶; `capacity.py`), 135× below the cap; the cap binds at a scale of the order of
10⁶ USD on the thinnest universe names of 2020 and is the liquidity statement of section 3.5 as a limit. Key in
`h3.yaml`: `liquidity_cap_fraction_of_median_daily_volume 0.005` (E-45; applied by the risk engine to opening intents).

### 7.6 The delisting rule (audit item 4; E-43's forced close; the E-45 delisting window; renames)

**What the H3 runs do (as implemented, `docs/BACKTEST_PROTOCOL.md` §9.3).** For a symbol whose loaded bar
stream ends inside the run — the loader cuts a delisted symbol's placeholder tail after its last bar with
positive volume (`docs/DATA_NOTES.md` §8: 131 ended symbols carry zero-volume placeholder months), so the end is
its **last traded bar** — the venue closes any open position at that bar's close at `close × (1 ∓ 2 × s)`
(`--forced-close-slippage 2`, twice the modelled slippage, clamped to the bar's range), charges the taker fee,
cancels every queued order, records a `forced_close` audit line and a row in `forced_closes.jsonl` (reason
`delisted` when the registry has a delisting instant, `data_ends` otherwise), and accepts no further intent for
the symbol; the strategy sees `view.ended` and the name leaves its leg at the next decision. The 2× slippage is a
labelled assumption for the thin last session.

**Its non-causal component, stated honestly.** The harness closes the position at the last traded bar because
it *knows* that no later bar exists — an ex-post fact. Vision carries no delisting notices; the delisting instant
of the registry is the last funding month's end (`config/symbol_universe.csv` `status ended`,
`docs/DATA_NOTES.md` §6), also ex post. A real delisting is announced days ahead (Binance's practice, an
assumption; the notice period is not in the data) and the contract settles at a published price: the backtest
holds the position to the last traded bar (pessimistic in timing: it cannot exit on the announcement) and
exits at that bar's close with doubled slippage (optimistic only if the last session's liquidity was worse than
2 bp × 2 allows). The rule cannot be made causal from this data; what can be pre-registered is (i) a causal
window that limits *new* exposure before the data ends, (ii) a registered sensitivity that quantifies what the
forced closes contributed, and (iii) a kill on that contribution (section 8, E9).

**The causal delisting window (E-45).** A symbol enters the **delisting window** at the first close at which
any of the following holds, all from data known at that close: (a) its last known settlement is older than
**2 × its declared funding interval** (16 h on the 8 h schedule; a missing settlement is the earliest signal a
delisting leaves in this data, since the funding files stop at the last settlement while kline files continue);
(b) its last **24** hourly bars all have zero quote volume (a placeholder tail or an untraded day); (c) its last
bar is older than `stale_bar_intervals` (2) intervals (the existing stale-bar rule). In the window: no opening
or increasing intent (the universe rule already excludes it: no observation on `d − 1` or a zero median), and
the position is closed by a reduce-only market intent at the next available open at the normal slippage; the
name leaves its leg. The window ends when a settlement and a traded bar reappear (a delist-and-relist gap,
`BNXUSDT`, `ICPUSDT`, `TLMUSDT`, `docs/DATA_NOTES.md` §8: the relisted contract re-qualifies by the universe
rule after 60 days of its own history; no position is carried through a gap once E-45 exists — E-43 carries it,
which E-45 changes and `docs/HYPOTHESIS_H3_ERRATA.md` records if a run ever hits it). In a backtest on this data
the window can fire before the forced close only through (b) or (c), since the loader has cut the placeholder
tail; the forced close stays the operative rule for the last bar. Keys in `h3.yaml`:
`delisting_missing_settlement_intervals 2`, `delisting_zero_volume_bars 24` and the existing `stale_bar_intervals 2`
(E-45; `cts/risk/delisting.py`, `delisting_windows.jsonl`).

**Renames** (`docs/DATA_NOTES.md` §6: `EOSUSDT` → `AUSDT` 2025-05, `MATICUSDT` → `POLUSDT` 2024-09, `FRONTUSDT`
2024-09): the old name's klines stop while its funding continues, so the old name is closed as `data_ends` at
its last traded bar and the new name enters the universe by the ordinary rule after 60 days of its own history;
no position is carried across a rename. `MATICUSDT`'s rename falls inside the decision window. The rename
history column of the registry stays empty (E-46). (E-46 filled it: `config/symbol_registry.csv` rows `EOSUSDT`,
`MATICUSDT`, `FRONTUSDT`; the delisting report of `cts/analytics/decomposition.py::delisting_sensitivity` links an
old and a new name side by side.)

**Burn-in count (section 12):** H3a had **0** forced closes; H3b, `naive_carry` and `market_vol_targeted` had
**1** each — `LENDUSDT`, reason `delisted`, closed at its last traded bar 2020-10-09 23:59:59 UTC (the LEND → AAVE
migration; 528 placeholder bars cut), with a net contribution of −13.17 USD to H3b (−1.0 % of its net; without
it +13.75 % instead of +13.62 %).

### 7.7 What the calibration runs actually ran under

Every run of section 12 ran under `config/risk/h3_dev.yaml` (phase1 with `max_order_notional_usd 5000` and
`min_order_notional_usd 10`, the permanent 15 % halt without cooldown or stop) except the two pre-flight runs,
which ran under `config/risk/h3.yaml` as written in 7.1–7.2 and reproduced the `h3_dev.yaml` runs **byte for
byte** in `equity.csv`, `fills.jsonl`, `per_bar.csv` and `funding.jsonl` (`outputs.txt`, last block): the
per-asset cap of 1,500 USD, the order cap, the cooldown and the stop changed nothing on the burn-in, as a
calibrated envelope should. The limits that did act in the H3a run: 172 refusals below the 10 USD minimum, 39 on
flagged bars (`flash_wick`), 24 for abnormal volatility, 31 participation-cap clips; 0 halts, 0 daily-loss
flattens, 0 funding-cap refusals. The Phase-2 limits of 7.3–7.6 did not exist in any run.

---

## 8. Frozen acceptance thresholds, kill experiments and registered diagnostics (plan G.6, J)

All criteria are evaluated on the **decision window, net of costs at 1×**, on **hourly simple returns of the
portfolio equity curve** `r_t = E_t / E_{t−1} − 1`, annualised with 8,760 periods; "Sharpe" means the naive
annualised Sharpe, the Lo (2002) Sharpe is reported alongside, and the stationary bootstrap (block ≥ 2 × the
settlement interval in bars = 16, cross-checked at 24 and 168, 2,000 replications, seed 20261017) carries the
dependence. The thirteen criteria keep H1's values; four are **restated for a portfolio** (T4, T6, T9, T8's
second family) and each restatement is at least as demanding, as the table says. `cts/validation/gate.py`
refuses a non-H1 document that is looser on any H1 criterion or kill level (`looser_than_h1`; a test asserts it
for this file).

| # | Criterion | Frozen value | Restatement for H3 and why it is not looser |
|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | as H1 |
| T2 | deflated Sharpe p-value, trial count by rule R1, variance by rule R2 | < 0.05 if the final program-wide count is ≤ 100; < 0.01 if > 100 | as H1; the count starts at 39 (below) |
| T3 | PBO (CSCV, S = 16), where a configuration is *selected* | < 0.30 | not applicable on the pre-registered-defaults path (the grid is never a selection); applies if the grid of a second variant is ever used to choose, which section 2 forbids |
| T4 | activity | **≥ 100 decision days with a full book (section 1.5) AND ≥ 500 closed symbol-trades** in the decision window | H1: ≥ 100 closed trades on one instrument over 1.3 years. The statistical unit of a daily cross-sectional rule is the decision day, and a full book is the rule as designed, so the first part is H1's count applied to the rule's own unit over the same minimum; the second is five times H1's count. Burn-in: 156 full-book days and 477 symbol-trades in six months (H3a), 179 and 344 (H3b) |
| T5 | cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 | as H1 |
| T6 | baseline superiority | net Sharpe above **`market_ew`** and above **`naive_carry`**; the bootstrap 95 % CI of the Sharpe difference versus **`naive_carry`** excludes 0 | H1: above `donchian_20_55` and `buy_hold`, CI vs `donchian_20_55`. The passive exposure to the same universe and the mechanistic twin without the ranking are H3's equivalents of passive long and the plain breakout; the CI is against the twin, as H1's was against Donchian, so that the ranking itself is what must be distinguishable. The CI versus `market_ew` is reported as a diagnostic |
| T7 | plateau score over the 18-point decision-window grid of the variant | > 0.8, no adjacent drop > 30 % of the grid maximum | as H1 on H3's grid (section 2) |
| T8 | regime slices (`UNKNOWN` excluded) | market regimes: Sharpe ≥ 0 in ≥ 3 of 5, none below −0.5; **and** funding regimes: Sharpe ≥ −0.5 in both and ≥ 0 in at least one | H1's rule on the BTC classifier, plus a second family of slices: strictly more demanding |
| T9 | max-drawdown bootstrap 95th percentile | **below 25 % of capital under both readings of the paragraph below** | H1: p95 of resampled hourly USD PnL below 500 USD of 2,000. H3 requires the USD reading (H1's) *and* the returns reading, so it cannot be looser |
| T10 | inverted-signal sanity | the direction-inverted variant's CI lower bound must not be > 0 | as H1 (long the top quantile, short the bottom) |
| T11 | minimum backtest length (Bailey–López de Prado) with R1's `N` | ≤ 37,944 h (the decision window) | as H1 |
| T12 | walk-forward (Gate D) | SD/mean of window Sharpe < 0.5; corr(window index, Sharpe) > −0.3; ≥ 60 % of windows positive | as H1; the windows are the five calendar years of section 4.3 |
| T13 | test split (opened once, section 6) | net Sharpe > 0 **and** above **`market_ew`** and **`flat`** on the test period | H1: above `buy_hold` and `flat`; the passive exposure of H3's universe replaces BTC's |

**Rule R1 — the deflation count never resets.** `N` for T2 and T11 is `count_all()`, the number of
validation-reading trials in the registry across all families at the moment the gate is evaluated: **39**
before any H3 decision-window run (37 H1 trials of the Stage 4 campaign and probes, the 2026-10-23 audit's
un-halted benchmark, `config/registered_trials_h1*.json`, and the orchestrator's one-day validation probe of
2026-10-24, `probe-h1-val`, `config/registered_trials_orchestrator_probes_2026-10-24.json`, registered at the freeze
— `docs/decisions/h3_freeze.md` D1). Every decision-window trial of section 9 adds one.

**Rule R2 — the variance comes from comparable trials.** `V` is the sample variance of the annualised naive
Sharpes of the validation-reading trials, across families, whose window is H3's **full decision window**. No
such trial exists before the first H3 decision run, so `V` falls back to all validation-reading trials with a
Sharpe — the 37 registered Sharpes, sd 3.14, inflated by H1's one-month probes (the 39th trial, `probe-h1-val`,
records none) — under which the Sharpe T2 would require on 37,944 hours is **7.6 at N = 39** and 8.4 at N = 72
(`power_dsr_h3.py` (C), `power_dsr_h3_e48.txt`): numerically, the
fallback makes T2 unpassable, and it is never the rule the gate uses, because by the time the gate is evaluated
the two decision runs, the five baselines and their cost re-runs (28 full-window trials) exist and `V` is their
variance. The document therefore pre-registers what that means: with an H3 full-window sd of 0.25 / 0.50 / 1.00
the required Sharpe at N = 72 is 1.39 / 2.00 / 3.20 (p < 0.05) and at N = 119 (p < 0.01) 1.77 / 2.41 / 3.71. The
fallback is recorded in the gate inputs' `variance_scope` if it is ever what the gate saw, and such a gate result
is not a PASS.

**Kill experiments and their levels (plan J; H1's three levels kept, five added).** Where J states a looser kill
level than the acceptance threshold, both are recorded and both hold.

| Kill | Rule | Level |
|---|---|---|
| E0 harness sanity | (a) the `btc_buy_hold` baseline's net PnL within 0.01 % of a hand calculation from the kline closes and the funding rows; (b) the funding received and paid of the H3a decision run tie to Σ rate × notional-at-the-mark per settlement on three symbols (BTCUSDT, ETHUSDT and the alt with the most settlements in a leg), and two settlements per symbol are recomputed by hand from the raw funding file and the mark close; (c) the price / funding / fee reconstruction of `analyze_run.py` (1) ties to `metrics.json` to the cent. Evaluated on runs already budgeted; spends no trial of its own. Must pass before anything else is believed | — |
| E1 | T4 restated | < 100 full-book days or < 500 closed symbol-trades |
| E2 cost domination (**first after the decision runs**, proposal §3: turnover is the main risk of a daily rule) | net Sharpe ≤ 0; or gross − net Sharpe > 0.5 (gross = fees and recorded slippage added back, funding kept); or expectancy as a ratio of sums below the 1× round-trip cost | `e2_gross_minus_net_sharpe_max 0.5`; `e2_expectancy_ratio_of_sums_min 0.0012` (0.12 % of entry notional) |
| E3 restated | **(i)** net funding received (received − paid over the window) ≤ 0: the carry book did not collect carry; **(ii)** the price PnL of the basket consumes more than 50 % of the net funding received: `max(0, −price PnL) / net funding > 0.5`; **(iii)** H1's reading stays in force: funding paid > 50 % of gross PnL, or the position pays at ≥ 50 % of the in-position settlements. The formula of (ii) is the proposal's "price PnL must not consume more than 50 % of funding received" made exact: a book whose funding income is eaten by its own price drift is not a carry book | `e3_net_funding_received_min 0.0`; `e3_price_consumption_of_net_funding_max 0.5`; `e3_funding_share_of_gross_pnl_max 0.5` |
| E4 | T6 | — |
| E5 regimes | positive in only one market regime and below −0.5 in another (H1); or positive in only one funding regime and below −0.5 in the other; or **net PnL positive in only one of the five calendar years** (section 4.3) | `e5_min_positive_calendar_years 2` |
| E6 plateau | plateau score < 0.6 or any cliff, on the burn-in grid (kill only) and on the decision-window grid | `e6_plateau_score_min 0.6` |
| E7 | T1, T2, T10, T11 | — |
| **E8 concentration** (new, audit item 3) | precondition: net PnL > 0 (otherwise E2 has already killed). Rank the per-symbol nets (price + funding − fees, section 8's decomposition) in **descending algebraic order**; the "top three" are the three largest; `top3 = Σ` of those three. Kill if **`top3 / net > 0.5`**, or if **`net − top3 ≤ 0`**. `analyze_run.py` output (3) is the reference computation | `e8_top3_share_of_net_pnl_max 0.5`; `e8_net_pnl_without_top3_min 0.0` |
| **E9 delisting dependence** (new, audit item 4) | `contribution = Σ` of the forced-closed names' per-symbol nets, **signed** (their whole net, not only the forced fill); `share = contribution / \|net\|`. Kill if **`share > 0.25`** (a positive dependence: the result leans on names whose exit price is ex post), or if **`net − contribution ≤ 0`**. A negative contribution never fires the share rule (losing on a delisted name is not a dependence). `analyze_run.py` output (8) is the reference computation | `e9_net_pnl_without_forced_closed_min 0.0`; `e9_forced_closed_share_of_net_max 0.25` |

**Registered diagnostics (computed outputs of E-46, in the gate inputs' notes; interpretation pre-stated, never
post hoc).** (E-46: `cts/analytics/h3.py::analyze_h3_run` — `decomposition`, `concentration`, `delisting`, `t9`,
`funding_regime`, `calendar`, `envelope` — carried into the gate inputs' `notes` by `cts/research/campaign_h3.py`;
the burn-in outputs in `docs/HYPOTHESIS_H3_calibration/outputs_e46.txt`.)

*T9 semantics (audit item 1).* T9 measures **reading (a): the bootstrap 95th percentile of the maximum drawdown
of resampled paths of the rule's hourly outcome with no halt in the paths** — H1's reading and the conservative
one: it is the drawdown risk of the return stream, not of the halted system. Because an H3 book is sized from
the current equity (the allocator sizes from `view.equity_usd`; there is no fixed unit under which hourly USD
PnL is additive), the resampled quantity is stated under both readings and **both must be below 25 %**:
(a1) hourly **USD PnL** `E_t − E_{t−1}` resampled and summed from the initial equity, p95 of the maximum
drawdown as a fraction of the initial equity (`max_drawdown_distribution`, H1's quantity); (a2) hourly **returns
on equity** resampled and compounded from the initial equity, p95 of the maximum drawdown as a fraction of the
running peak (the quantity the volatility target makes stationary). **Reading (b), the observed maximum drawdown
of the halted path, is reported with the number of halts, resumes and stops** as a diagnostic: a path that was
halted has an observed drawdown of about 15 % by construction, and the count says how often the envelope acted.
Burn-in (section 12, H3a): (a1) **3.78 %**, (a2) **3.43 %**, (b) **2.23 %** with 0 halts; H3b 4.09 % / 3.72 % /
2.62 %. A difference between (a1) and (a2) beyond 5 points of capital is reported as "drift-dependent". The
drawdown bootstrap resamples the **outcomes between consecutive closes of the window** (`np.diff(equity)` and
`np.diff(equity) / equity[:-1]`: 4,415 observations on the burn-in; E-46 interpretation 1,
`docs/BACKTEST_PROTOCOL.md` §10.7), the series on which the burn-in values above reproduce; the Sharpe ratios of T1,
T2 and T6 use the protocol's series with E₀ = the initial equity (`docs/BACKTEST_PROTOCOL.md` §6; the two Sharpes
differ in the third decimal, 4.821 vs 4.820 on the burn-in). Reading (a) under both quantities, (b) as a diagnostic
and this series were **confirmed by the user on 2026-10-28** (`docs/decisions/h3_freeze.md` A3).

*Per-leg and funding-versus-price decomposition (audit item 3).* Defined exactly as the reference
reconstruction `docs/decisions/status_audit_2026-10-23_evidence/attribution.py`, generalised in
`docs/HYPOTHESIS_H3_calibration/analyze_run.py` outputs (1)–(2): per symbol and bar, **price PnL**
`= q_prev × (c_t − c_prev) + Σ_fills s_f × qty_f × (c_t − p_f)` (position carried into the bar times the close
change, plus each of the bar's fills from its price to the close; `s_f = +1` buy, `−1` sell); the **leg of a
bar** is the sign of the position after its fills (a bar that ends flat belongs to the side it held before);
**funding** per settlement is signed by the position at the settlement (positive = received), per leg by that
sign; **fees** per fill by the leg of the fill's bar. Registered outputs: for each leg and in total, price,
funding (received and paid separately), fees and **net = price + funding − fees**; the **funding share of net**
`= net funding / net`; the E3 consumption ratio; and the sums must **tie to `metrics.json` to the cent**
(`gross_pnl_usd`, `funding_usd`, `fees_usd`, `funding_received_usd`, `funding_paid_usd`), which the twelve
burn-in runs do. Burn-in H3a: long leg net **+1,710.66** (price +1,621.98, funding +118.06, fees 29.38), short leg
**−129.88** (price −333.76, funding +247.15, fees 43.27); funding **23.1 %** of net; consumption 0 (the price PnL
is positive); beta of the daily portfolio return to the equal-weight universe **−0.002** (R² 0.001) and to BTC
**−0.006** (R² 0.006), per leg |β| ≤ 0.010. Pre-stated interpretation: a result whose funding share of net is
below 25 % *and* whose long leg's price PnL is more than half of net is "long-leg price, not carry" and is
reported as such alongside a PASS — it does not change the gate, it changes what the result is called.

*Concentration (audit item 3).* E8 is the kill (the per-symbol nets ranked in descending algebraic order, the
three largest summed, evaluated only when net > 0; `analyze_run.py` output (3) is the reference); the diagnostics
are: the per-symbol net table (top 8, bottom 5);
the Herfindahl index of |net| by symbol and its inverse (effective names; burn-in 21.8 for H3a, 25.7 for H3b;
pre-stated interpretation: below 10 is "concentrated"); and the **one-sided names**: a symbol held on one side
for ≥ 90 % of its held bars and contributing ≥ 10 % of |net| is a "single-name directional bet" (burn-in H3a:
THETA long 2,903 bars, 24 % of net; SUSHI long 744 bars, 11 %; ETH short 1,392 bars, −13 %). Three or more such
names on the long side is reported as "the long leg is a reversal of sold-off names" next to the decomposition's
label; a diagnostic, not a kill.

*Delisting sensitivity (audit item 4).* The count of forced closes with symbol, reason and instant, their fills'
PnL, the per-symbol net of the forced-closed names, their signed sum (E9's `contribution`), its share of |net|
and the net without them (`analyze_run.py` output (8) is the reference). Pre-stated interpretation: a positive
share above the E9 level is "delisting-dependent" and fires the kill; a negative contribution is reported and
fires nothing; a PASS carries the share in its label.

*Other registered outputs.* The funding-regime labels per decision day and the per-year table (section 4);
`capacity_limited`, the clipped notional and its share (section 3.5); the net-drift and BTC-equivalent exposure
series of section 7.3–7.4 with the number of decisions at which each limit acted; the dust skips and their total;
the halts, resumes and stops.

### What these thresholds can and cannot detect on this window (power statement, a priori; `power_dsr_h3.py` (C))

The decision window has 37,944 hourly bars (4.33 years). The standard error of an annualised Sharpe on it is
about √(8,760 / 37,944) ≈ **0.48** (iid approximation; H1's bootstrap widths on 11,664 bars were consistent with
this). Before any H3 decision-window run, recomputed from `cts/validation/dsr.py`, not copied from the proposal
(at the freeze with N = 39, `docs/HYPOTHESIS_H3_calibration/power_dsr_h3_e48.txt`; E-47's run at 38 / 71 / 118 is the
(C) block of `outputs.txt`):

| Criterion | Net annualised Sharpe the variant needs on the decision window |
|---|---|
| T1 (CI lower bound > 0) | above ≈ **0.94** |
| T2 at N = 72 (39 + the 33 trials of a campaign without a grid) with `V` from the H3 full-window trials | ≈ 1.39 if their sd is 0.25, **≈ 2.00 if 0.50**, 3.20 if 1.00 (with H1's full-window sd 0.46 the figure is 1.90); at N = 119 (> 100, p < 0.01) 1.77 / 2.41 / 3.71 |
| T11 (MinBTL ≤ 37,944 h) | above ≈ **1.16** at N = 72 (1.05 at 39, 1.25 at 119) |
| no deflation at all (PSR against 0) | above 0.79 |

T2 stays the tallest hurdle under any count: a PASS needs a net Sharpe near 2 unless the H3 trials disperse
little; a true Sharpe of 1 passes T1 and T11 and fails T2 with high probability, which section 11 names
INCONCLUSIVE. The burn-in's point estimates (4.8 for H3a, 4.2 for H3b on six months, standard error ≈ 1.4)
are not evidence about any of these.

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate refuses this family if any H1 criterion or kill level is looser; a test asserts the strategy YAMLs equal `primary_params` and `config/risk/h3.yaml` equals `h3.envelope`)

```yaml
hypothesis_family: H3
registered_utc: "2026-10-28T00:09:16Z"
instrument: Binance USDT-margined perpetuals, causal daily top-30 by trailing-30-day median quote volume (section 1.1)
decision_split: train+validation
decision_window: {start: "2021-02-01T00:00:00.000Z", end: "2025-05-31T23:59:59.999Z", hours: 37944, days: 1581}
burn_in_window: {start: "2020-02-01T00:00:00.000Z", end: "2021-01-31T23:59:59.999Z", role: calibration_only}
decision_timeframe: 1h
decision_frequency: daily
alternative_timeframes: []
primary_params:
  decision_hour_utc: 0
  signal_lookback_days: 3
  universe_top_n: 30
  universe_trailing_days: 30
  universe_min_history_days: 60
  universe_min_window_obs: 20
  entry_quantile: 0.2
  exit_quantile_h3a: 0.2
  exit_quantile_h3b: 0.4
  gross_fraction: 1.0
  sigma_target_annual: 0.05
  vol_lookback_days: 30
  warmup_gross_fraction: 0
  annualisation_days: 365
  min_notional_default_usd: 5
grid:
  lookback_days: [1, 3, 7]
  universe_top_n: [20, 30, 40]
  leg_quantile_pct: [20, 30]
unit_notional_usd: null
initial_equity_usd: 10000
costs:
  taker_fee: 0.0004
  maker_fee: 0.0002
  slippage: 0.0002
  multipliers: [0.5, 1.0, 2.0, 3.0]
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
  baseline_superiority: [market_ew, naive_carry]
  sharpe_difference_ci_excludes_zero_vs: naive_carry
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
  e3_net_funding_received_min: 0.0
  e3_price_consumption_of_net_funding_max: 0.5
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
    statistic: universe_median_signal_per_day
    trailing_days: 365
    min_observations: 250
    labels: [HIGH_FUNDING, LOW_FUNDING]
  calendar_years: [2021, 2022, 2023, 2024, 2025]
trial_budget:
  e0_sanity: 0
  variants_at_defaults: 2
  baselines: 5
  cost_sensitivity_reruns_max: 21
  inverted_signal_max: 2
  regime_gated_variants_max: 0
  timeframe_trials_max: 0
  grid_points_per_variant: 18
  grid_total: 36
  grid_split: burn_in_then_decision_window
  grid_decision_window_variants_first: 1
  planned_total: 30
  planned_total_with_one_grid: 48
  maximum: 66
  ceiling: 80
  count_all_at_freeze: 39
test_split_rule: once_single_configuration_higher_validation_dsr
h3:
  strategies: {h3a: rank_carry, h3b: rank_carry_buffered}
  config_files:
    h3a: config/strategies/rank_carry.yaml
    h3b: config/strategies/rank_carry_buffered.yaml
    baselines: [config/strategies/flat.yaml, config/strategies/market_ew.yaml, config/strategies/market_vol_targeted.yaml, config/strategies/naive_carry.yaml, config/strategies/btc_buy_hold.yaml]
    execution: config/execution/h3_research.yaml
    risk: config/risk/h3.yaml
  execution_flags: {exchange_step_sizes: true}
  universe: {rule: causal_daily_top_n, measure: trailing_30d_median_daily_quote_volume_as_of_d_minus_1, kinds: [perpetual], tie_rule: symbol_name, candidates_on_2021_01_31: 75}
  signal: {definition: sum_rate_over_sum_interval_days, window: "(close - lookback, close]", interval_rule: observed_spacing_capped_at_declared, first_settlement_interval_hours_default: 8, no_settlement_in_window: not_ranked_recorded}
  legs: {leg_size: floor_q_times_ranked_n, weights: dollar_neutral_half_over_leg_size, both_empty_when_either_empty: true, h3b_membership: strategy_state}
  sizing: {gross_target: equity_x_gross_fraction_x_min_1_sigma_target_over_sigma_hat, sigma_hat: unit_gross_basket_returns_between_decisions, warmup_rule: no_exposure, rebalance_threshold_usd: max_exchange_minimum_10, min_notional_source: config/symbol_universe.csv}
  sigma_target_derivation:
    window_years: 4.332
    halt_fraction: 0.15
    budget_fraction: 0.25
    expected_mdd_factor: 1.2533
    p95_mdd_factor: 2.214
    sigma_halt_bound: 0.0575
    sigma_budget_bound: 0.0543
    step: 0.005
    sigma_target: 0.05
  research_scale_usd: {value: 10000, status: decided_by_user_2026-10-28, kind: research_setting_not_capital_allocation}
  baseline_sizing: {market_ew: full_gross_no_vol_target, market_vol_targeted: vol_target_0.05, naive_carry: vol_target_0.05, btc_buy_hold: fixed_fraction_0.10, flat: none}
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
  envelope_e45:
    per_asset_fraction_of_equity: 0.15
    net_drift_fraction_of_equity_max: 0.10
    btc_equivalent_exposure_fraction_max: 0.10
    beta_lookback_decisions: 30
    beta_min_pairs: 20
    liquidity_cap_fraction_of_median_daily_volume: 0.005
    delisting_window: {missing_settlement_intervals: 2, zero_volume_bars: 24, stale_bar_intervals: 2, action: no_new_exposure_then_reduce_only_close}
    hedged_book_only_limits: [net_drift, btc_equivalent_exposure]
  delisting_rule: {backtest: forced_close_at_last_traded_bar_2x_slippage, non_causal_component: knowledge_that_no_later_bar_exists, rename: close_old_name_as_data_ends_new_name_by_universe_rule, sensitivity: E9}
  t9: {criterion_reading: bootstrap_no_halt, quantities: [usd_pnl_additive, returns_on_equity_compounded], both_below: 0.25, diagnostic_reading: halted_path_observed_drawdown_with_halt_counts, block_length: 16, reps: 2000, seed: 20261017}
  decomposition: {reference: docs/decisions/status_audit_2026-10-23_evidence/attribution.py, script: docs/HYPOTHESIS_H3_calibration/analyze_run.py, ties_to_metrics: cent}
  evaluation_rules:
    dsr_trial_count_scope: all_families_validation_reading
    dsr_variance_scope: full_decision_window_trials_all_families
    dsr_variance_fallback: all_validation_reading_trials_with_sharpe_never_a_pass
    expectancy_definition: ratio_of_sums
    campaign_order: [E0, decision_runs, E2, E1, E3, E8, E9, baselines, cost_reruns, E4, E5, grid_burn_in, grid_decision_window_one_variant, E6, inverted, E7, gate]
  decisions_pending_user:
    decided_utc: "2026-10-28"
    record: docs/decisions/h3_freeze.md
    decided: {research_scale: 10000, inconclusive_unlock: option_a_paper_12m, t9_reading: a_both_quantities, spend_validation_reading_trials: proceed}
  warmup_bars: {decision_window_runs: 8760, calibration_runs: 2400}
```

---

## 9. Enumerated trial budget and campaign order

**Validation-reading trials (every decision-window run; counted in `N` under R1 and against the H3 ceiling):**

| Item | Count | Spent when |
|---|---:|---|
| H3a and H3b at the primary configuration, 1× | 2 | first; **E0, E2, E1, E3, E8 and E9 are evaluated on these two runs before anything else is spent** |
| Baselines (section 5), 1× | 5 | only if at least one variant survives E1–E3, E8, E9; E0's hand check runs on `btc_buy_hold` |
| Cost-sensitivity re-runs at 0.5×, 2×, 3× of the 7 decision / baseline runs | ≤ 21 | with the baselines |
| Inverted-signal runs (T10) | ≤ 2 | only for a variant that reached E7 |
| **Planned total without a grid** | **30** | `N` at the gate: 39 + 30 = 69 ≤ 100 → T2 at 0.05 |
| Decision-window grid, 18 points, for the first qualifying variant (section 2) | ≤ 18 | only after E1–E5, E8, E9 passed; `N` = 87 → T2 at 0.05 |
| Decision-window grid for the second variant | ≤ 18 | only if the first variant failed T7; `N` = 105 > 100 → **T2 at 0.01 for every H3 gate evaluation** |
| **Maximum** | **66** | |
| **Hard ceiling for H3, all purposes included** | **80** | the registry refuses the 81st validation-reading H3 trial (`trial_budget.ceiling`; `cts/validation/hypothesis_doc.py::trial_ceiling_for`); the 14 of slack are for crashed runs and retries, which count |

**Train-only trials (registered, `reads_validation = 0`, not counted in `N` or against the ceiling):** the twelve
calibration runs of section 12 (made), the burn-in grid (36, before any decision-window grid), the pre-flight
under the frozen envelope (2, at the freeze), and E-45/E-46 development runs under `H3-dev`. Every one is in the
registry before it starts, like any trial.

**Campaign order (binding; a run spent out of order is a protocol violation recorded in the errata and still
counted):** E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost re-runs → E4 (T6) →
E5 (regimes, years) → the burn-in grid (E6 kill only) → the decision-window grid of one variant → E6/T7 →
inverted runs (T10) → E7 (T1, T2, T11) → the gate. A FAIL at E2 or E1 costs H3 two validation-reading trials and
leaves `N = 41` for every later family. What INCONCLUSIVE means and unlocks is section 11.

---

## 10. What is deliberately *not* decided here

The base fee level (configuration, 0.04 % taker, verified against the exchange before the gate, as H1 §10; a
correction re-runs the family and never changes a ratio of section 8); real capital and the user's risk
tolerance (plan L.15; 10,000 USD and 25 % are research settings — the scale was confirmed by the user on
2026-10-28 as a research setting, not a capital allocation, section 3.3); any change to the signal, the universe rule, the quantiles, the volatility target, the regime
definitions or the baselines (each a new family); cross-sectional momentum on the same universe (the second
family on this infrastructure, proposal §2); the exact exchange step sizes per symbol (an E-45 refinement of the
fill model; `docs/DATA_NOTES.md` §6); impact beyond the 2 bp allowance (plan L-18); whether the calibrated
envelope of section 7 is right for real capital (it is calibrated for the research scale on the burn-in; H.4
after a PASS recalibrates from the accepted curve).

---

## 11. Interpretation of outcomes

Three outcomes are possible for each variant, decided by `scripts/acceptance_gate.py` with this document and
recorded in `docs/decisions/gate_c_h3.md`:

- **PASS** — every criterion required at Gate C passes (T1, T2, T4–T11; T7 from the decision-window grid; T3 not
  applicable on the defaults path) and no kill of section 8 fired. Gate C is passed for H3; Stage 5 is unlocked
  for the passing configuration; the test split is opened once under section 6. A PASS carries the labels of the
  registered diagnostics ("long-leg price, not carry"; "delisting-dependent" is impossible, E9 would have killed).
- **INCONCLUSIVE** — T4, T5, T6, T7, T8, T9 and T10 pass, every kill of section 8 is passed (E8 and E9 included),
  the net Sharpe is positive, but at least one of the power-limited criteria T1, T2, T11 fails. This is a valid
  negative-by-power result: the window cannot establish the edge at the pre-registered confidence. Nothing in
  sections 1–10 is revisited. What it unlocks is the block below.
- **FAIL** — any other outcome (a kill at E1–E9, or T4–T10 failing). H3 is closed.

As in H1 §11, if H3 fails and a baseline *under the H3 envelope* passes the same gates on the decision window,
that baseline becomes the primary candidate and inherits the protocol; its trials are already registered. Stop
expanding the family search once two mechanistically different strategies pass acceptance.

> **What INCONCLUSIVE unlocks — decided by the user on 2026-10-28 (`docs/decisions/h3_freeze.md` A2): Option A,
> in force** (proposal §7 item 4; an amendment to plan K.1). An INCONCLUSIVE outcome **with T1 passing** (bootstrap CI
> above zero on 4.3 years) unlocks **paper trading at the research scale** of the INCONCLUSIVE variant with the higher
> decision-window DSR, as a pre-registered way to accumulate genuinely out-of-sample evidence: the same harness in
> paper mode on live data at 10,000 USD notional, the frozen configuration, envelope and costs, every fill and
> settlement recorded as a trial of purpose `paper`, for a pre-registered minimum of **12 months** before any reading;
> the test split stays locked (the paper period is after it); **no live path** (the three live-disable points stay).
> Its pre-registered reading: after the 12 months, net Sharpe of the paper period > 0 and its tracking error against
> the backtest replay of the same period (same data, same code) within 2 bp per day of equity on average; a pass makes
> the paper period the family's confirmation evidence in place of the test split, which stays locked; a fail closes
> the family. The paper period is one trial of the family for the registry and does not read the validation split.
> The paper path (plan E-28, carrying the E-45 sources `risk_flatten`, `risk_reduce`, `delisting_window` and the
> drift trims exactly as the backtest does) is built only if that outcome occurs; no live path exists.
>
> *Option B (the previous rule, H1 §11 / H2 §11: INCONCLUSIVE closes the family) was not chosen.*

---

## 12. Calibration record (burn-in only; written before the freeze; part of the frozen text)

All runs: worktree branch `claude/e47-h3-prereg-7a4129` at commit **`ccefa73b`** (main `b465873` plus the
calibration scaffolding; `git_sha` in every row is `ccefa73be2ed…`, clean tree), Python 3.13, this Mac. Data:
the shared research store, read only, the 237-symbol union of `config/universe_screen.json`; set data-manifest
hash **`ed341e95…`** (identical to E-44's and the audit's; 82 symbols have bars in the span, 43,627 settlements,
528 placeholder bars cut from `LENDUSDT`; every one of the 82 on the 8 h schedule). Window **2020-08-01
00:00:00.000 → 2021-01-31 23:59:59.999 UTC** for every run (4,416 closes, 184 decision days; split label `train`,
`reads_validation = 0`), warm-up **2,400 bars** (100 days: the universe is exact and σ̂ warm on 2020-07-22). This
calibration window lies inside the `burn_in_window` of section 8.1 (2020-02-01 → 2021-01-31, the data available for
calibration), whose key stays; `run_h3_campaign.py --window burn_in` takes the section 8.1 window, `--start/--end`
this one (`docs/decisions/h3_freeze.md` C13). Execution **`config/execution/h3_research.yaml`** (10,000 USD; hash `27776295…` at 1×, `7cfc9cd7…` at 2×).
Risk **`config/risk/h3_dev.yaml`** (`63ac4d0b…`) except the two pre-flight runs under **`config/risk/h3.yaml`**
(`a7179837…`). Strategy hashes: `rank_carry` `a48e09ff…`, `rank_carry_buffered` `cba13927…`, `market_ew`
`0cd00fcd…`, `market_vol_targeted` `4610b700…`, `naive_carry` `77a398ca…`, `btc_buy_hold` `6b813c81…`, the two
sensitivity variants `f70b0291…` (σ 3 %) and `30deaa4e…` (σ 8 %) under `docs/HYPOTHESIS_H3_calibration/configs/`.
Registry: the worktree's `state/trials.db`, bootstrapped at **38** validation-reading rows, plus the twelve
`H3-dev` rows below (`purpose = calibration`), exported with their hashes to
`docs/HYPOTHESIS_H3_calibration/registry_rows.json`; `count_all()` stayed 38. Every number in this section is in
`docs/HYPOTHESIS_H3_calibration/outputs.txt`, produced by `run_analysis.sh` from the scripts named in each
subsection; the runs themselves were made by `run_calibration.sh` (the captured CLI output and `/usr/bin/time -l`
of each run are under `runs/`). Wall time per run 66–211 s, peak memory 0.81–1.02 GB. **No run read a bar after
2021-01-31T23:59:59.999Z.**

### 12.1 The twelve runs (`summary_table.py`)

| trial id (`e47-calibration-…`) | strategy / costs / risk | net return | Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | `f` mean · σ̂ mean · gross mean / max | skipped · refused · halts |
|---|---|---:|---:|---:|---|---|---|---|
| `rank_carry-burnin-2020H2-1x` (**primary**) | rank_carry / 1× / h3_dev | +15.81 % | 4.82 | 2.23 % | 1,738 · 477 · 0 | 443 / 77 · 73 | 0.187 · 0.299 · 0.183 / 0.400 | 656 · 235 · 0 |
| `rank_carry-burnin-2020H2-2x` | rank_carry / 2× / h3_dev | +14.65 % | 4.49 | 2.27 % | 1,737 · 477 · 0 | 440 / 77 · 145 | 0.187 · 0.299 · 0.183 / 0.400 | 660 · 232 · 0 |
| `rank_carry-burnin-2020H2-h3limits` (pre-flight) | rank_carry / 1× / **h3** | +15.81 % | 4.82 | 2.23 % | 1,738 · 477 · 0 | 443 / 77 · 73 | 0.187 · 0.299 · 0.183 / 0.400 | 656 · 235 · 0 |
| `rank_carry-burnin-2020H2-sigma03` (sensitivity) | rank_carry σ 3 % / 1× / h3_dev | +9.05 % | 4.72 | 1.44 % | 1,466 · 477 · 0 | 259 / 45 · 42 | 0.112 · 0.299 · 0.110 / 0.240 | 897 · 266 · 0 |
| `rank_carry-burnin-2020H2-sigma08` (sensitivity) | rank_carry σ 8 % / 1× / h3_dev | +26.11 % | 4.79 | 3.50 % | 1,968 · 477 · 0 | 735 / 127 · 121 | 0.299 · 0.299 · 0.291 / 0.609 | 457 · 204 · 0 |
| `rank_carry_buffered-burnin-2020H2-1x` (**primary**) | rank_carry_buffered / 1× / h3_dev | +13.62 % | 4.22 | 2.62 % | 2,202 · 344 · 1 | 452 / 102 · 54 | 0.215 · 0.257 · 0.212 / 0.463 | 824 · 268 · 0 |
| `rank_carry_buffered-burnin-2020H2-2x` | rank_carry_buffered / 2× / h3_dev | +12.78 % | 3.97 | 2.65 % | 2,202 · 344 · 1 | 450 / 102 · 107 | 0.215 · 0.257 · 0.212 / 0.463 | 825 · 267 · 0 |
| `rank_carry_buffered-burnin-2020H2-h3limits` (pre-flight) | rank_carry_buffered / 1× / **h3** | +13.62 % | 4.22 | 2.62 % | 2,202 · 344 · 1 | 452 / 102 · 54 | 0.215 · 0.257 · 0.212 / 0.463 | 824 · 268 · 0 |
| `market_ew-burnin-2020H2-1x` | market_ew / 1× / h3_dev | +0.77 % | 0.21 | 15.08 % | 1,159 · 416 · 0 | 26 / 497 · 127 | 1.000 · (0.897) · 0.149 / 1.002 | 226 · 4,451 · 1 |
| `market_vol_targeted-burnin-2020H2-1x` | market_vol_targeted / 1× / h3_dev | +5.29 % | 1.78 | 3.17 % | 414 · 58 · 1 | 25 / 115 · 2 | 0.060 · 0.903 · 0.059 / 0.127 | 4,728 · 336 · 0 |
| `naive_carry-burnin-2020H2-1x` | naive_carry / 1× / h3_dev | −3.35 % | −1.06 | 4.76 % | 1,283 · 469 · 1 | 158 / 8 · 12 | 0.075 · 0.749 · 0.075 / 0.162 | 4,224 · 318 · 0 |
| `btc_buy_hold-burnin-2020H2-1x` | btc_buy_hold / 1× / h3_dev | +16.15 % | 2.56 | 8.01 % | 3 · 1 · 0 | 4 / 249 · 2 | 0.100 · — · 0.129 / 0.295 | 0 · 17 · 0 |

(`refused` = risk-engine rejections; `market_ew`'s 4,380 of 4,451 are `halted` after its 2020-09 drawdown halt.)
**These equity curves are not evidence of anything**: six months, a train window, with the standard error of an
annualised Sharpe at about 1.4; they are recorded because the registry records every run and because the
mechanics below are what this document had to calibrate.

### 12.2 What the primary runs show (`analyze_run.py`; the burn-in values cited in sections 1–8)

| quantity (H3a `rank_carry` 1× unless stated) | value |
|---|---|
| reconstruction tie-out (1) | price 1,288.22, funding +365.21 (received 442.70, paid 77.49), fees 72.65 = `metrics.json` to the cent; the same for all twelve runs |
| by leg (2) | long: price +1,621.98, funding +118.06, fees 29.38, **net +1,710.66**; short: price −333.76, funding +247.15, fees 43.27, **net −129.88**; funding 23.1 % of net; E3 consumption 0 |
| H3b by leg | long net +1,752.13 (price +1,693.18, funding +81.78), short −390.37 (price −627.90, funding +268.29); funding 25.7 % of net |
| concentration (3) | top 3 CRV / THETA / LINK = +1,030.27 = **65 %** of net (39 % of the +2,648 of positive contributions); without them +550.52; 31 of 82 symbols positive; HHI 0.046 → 21.8 effective names; one-sided: THETA long 2,903 bars (24 % of net), SUSHI long 744 (11 %), ETH short 1,392 (−13 %). H3b: 61 %, without +531.46, 25.7 effective names, THETA 20 % |
| beta (4) | daily return vs equal-weight universe −0.002 (R² 0.001), vs BTC −0.006 (R² 0.006); legs \|β\| ≤ 0.010; H3b −0.005 / −0.007 |
| universe (5) | size 25 → 30 (mean 29.5); candidates 25 on 2020-08-01, **75 on 2021-01-31**; 53 distinct members; ranked 25–30; 0 names without a settlement in the window; first-day exclusions: 12 under 60 days of history, 45 not yet observed |
| dust and limits (6) | 656 skips below the exchange minimum (2,857.50 USD, median 2.97, max 47.96); refusals 172 below 10 USD, 39 flagged bar, 24 abnormal volatility; 31 participation-cap clips (1,873.99 USD) |
| sizing (7) | `f` 0.107 / 0.187 / 0.387 (min / mean / max); σ̂ 0.129 / 0.299 / 0.466; gross exposure 0.183 mean, 0.400 max; net exposure mean +0.10 %, range −2.31 % … +2.96 %, mean \|net\| 0.37 %; largest single name 4.06 % of equity (16.9 % of gross); fills median 108 USD, p95 286, max 363; traded 987 USD per day, turnover 9.9 % of equity per day; leg changes 5.4 names per decision (max 14). H3b: `f` 0.215 mean, gross 0.212 / 0.463, net range −3.18 % … +1.82 %, largest name 4.31 %, fills median 30, traded 728 per day, turnover 7.3 %, leg changes 3.8 (max 9) |
| forced closes (8) | H3a 0; H3b 1 (`LENDUSDT`, `delisted`, 2020-10-09 23:59:59 UTC; net −13.17 USD; without it +13.75 % vs +13.62 %) |
| returns, drawdown, T9 (9) | +15.81 %; Sharpe 4.82 (Lo 4.55), gross 5.15, gross − net 0.33; observed max drawdown 2.23 % (257.69 USD); annualised volatility 6.1 %; T9 (a1) 3.78 % (p50 2.26, p99 4.67), (a2) 3.43 % (p50 2.07, p99 4.26), (b) 2.23 %, 0 halts; hourly skew 0.34, kurtosis 12.4. H3b: Sharpe 4.22 (Lo 3.71), gross 4.46; DD 2.62 %; T9 4.09 / 3.72 / 2.62 |
| E2 at 2× (9) | H3a 2×: Sharpe 4.49, gross 5.15, gross − net 0.66, fees 144.58; the 2× / 1× ratio 0.93 (T5 needs ≥ 0.5). H3b 2×: 3.97, gross 4.46, gross − net 0.49 |
| T4 restated (10) | H3a: 156 full-book days of 184 (the universe was 25 names in August), 477 closed symbol-trades (946 per year); expectancy ≈ +1.74 % of entry notional (ratio of sums approximated as net ÷ traded/2). H3b: 179 and 344 (683 per year); +2.03 % |
| months (11) | H3a: Aug +382, Sep +46, Oct +231, Nov +417, Dec +408, Jan +97 (all positive; six months is not five years) |
| baselines | `market_ew`: halted 2020-09 at −15.04 %, flat after (84 % of hours zero), funding paid 497; `market_vol_targeted`: β 0.056 to the universe (R² 0.92), funding paid 115; `naive_carry`: net short 26 of 29 names, β −0.055 (R² 0.82), price −471.70 against net funding +149.07 → **E3 consumption 3.16, a kill** — the unranked sign rule was a market short; `btc_buy_hold`: one 1,000 USD entry, one daily-loss flatten (2021-01-11, notional 2,924), one re-entry, funding paid 249 |
| capacity (`capacity.py`) | section 3.5: 53 members; median name's median fill bar 856,690 USD, thinnest p01 bars 27,029 (IOTA) … 39,718 (ZIL); cap 857 / 27 USD; orders median 108, p95 286, max 363; 31 clips; ×3 before the median name's median bar clips a p95 order; order / median daily volume max 3.7 × 10⁻⁵ |

### 12.3 The envelope pre-flight (section 7, H.4 step 4)

Under `config/risk/h3.yaml` (7.1–7.2, hash `a7179837…`) both primary runs reproduce their `h3_dev.yaml` twins
**byte for byte** in `equity.csv`, `fills.jsonl`, `per_bar.csv` and `funding.jsonl` (`outputs.txt`, last block):
no limit of the file acted differently (the 1,500 USD caps are 3.7× above the largest position, the cooldown and
stop never engaged). This is the pre-flight H2 §7.4 asked for, passed with zero difference rather than within a
tolerance. The Phase-2 limits of 7.3–7.6 are specified from the burn-in maxima measured above and will be
pre-flighted again, under the complete file, at the freeze (section 13).

**The E-45 pre-flight under the complete file (2026-10-25; `run_preflight_e45.sh`, `preflight_e45.py`,
`preflight_e45.txt`, `registry_rows_e45_preflight.json`; freeze checklist item 4).** Five train-only `H3-dev` trials
of purpose `preflight` on the burn-in (2020-08-01 → 2021-01-31T23:59:59.999Z, warm-up 2,400 bars,
`h3_research.yaml` `27776295…`, data set hash `ed341e95…`, `reads_validation = 0` for every row, `count_all()` still
38). The references `e45-preflight-rank_carry-burnin-2020H2-h3dev` and `e45-preflight-rank_carry_buffered-burnin-2020H2-h3dev`
under `h3_dev.yaml` (`63ac4d0b…`) reproduce 12.1's primary runs on every headline metric — final equity
11,580.78362100866976920399993 (H3a) and 11,361.75894256008449059199989 (H3b) to the digit, 1,738 / 2,202 fills,
477 / 344 closed symbol-trades, 235 / 268 refusals by the same reasons, 0 / 1 forced closes — so the E-45 code
changed nothing for a file without the Phase-2 keys. The pre-flights `e45-preflight-rank_carry-burnin-2020H2-h3`
and `e45-preflight-rank_carry_buffered-burnin-2020H2-h3` under the complete `h3.yaml` (every key of 7.1–7.6, hash
`50a66f00…`) are **byte-identical** to their references in `equity.csv`, `fills.jsonl`, `per_bar.csv`,
`funding.jsonl`, `decisions.jsonl` and `forced_closes.jsonl`. Every action of a 7.1–7.6 limit is counted and every
count is **zero** in both runs: per-asset reductions 0, liquidity reductions 0 and refusals 0, net-drift breaches 0
and trims 0, BTC-equivalent breaches 0 and scale-downs 0, delisting-window entries 0 (asks 0, closes 0), halts 0,
resumes 0, stops 0, daily-loss flattens 0, liquidations 0. The maxima the limits measured, under the readings
`docs/BACKTEST_PROTOCOL.md` §10.7 records: the post-exit net drift of 7.3 reached **9.17 %** of equity (H3a) and
6.41 % (H3b) against the 10 % cap — the 3.0 % / 3.2 % quoted in 7.3 are the current-net maxima, a different
quantity; the per-decision |Σ wᵢ βᵢ| of 7.4 reached 0.374 (H3a) and 0.393 (H3b) and the BTC-equivalent exposure
**9.91 %** of equity (H3a) and 8.71 % (H3b) against the 10 % cap — the per-decision 30-pair betas are not the
ex-post β ≈ 0 of 7.4. Both limits therefore came within 1.1× of acting on the burn-in and will act on some
decision-window days; every such action is recorded (`allocations.jsonl`, `metrics.json`). `LENDUSDT` (H3b): the
window did **not** open before the forced close — at its last traded bar's close (2020-10-09 23:59:59.999) the last
known settlement is 16:00, 8 h old (trigger (a) needs more than 16 h), none of its bars before the end has zero
volume (trigger (b)) and the bar is fresh (trigger (c)); the next settlement (2020-10-10 00:00:00.005) lies after the
last bar, so the forced close at the last traded bar was the operative rule, as 7.6 says, and the H3b result is
unchanged. A fifth run, `e45-preflight-rank_carry-burnin-2020H2-h3-steps` (the H3a pre-flight with
`--exchange-step-sizes`: `LOT_SIZE.stepSize` for 219 of the 237 union symbols, the default for the 18 without an
exchangeInfo row), shows what the exchange step sizes cost at the research scale: final equity 11,558.07 (−22.71 USD,
−0.2 % of capital), 1,732 fills (410 with an integer quantity), 177 refusals below the 10 USD minimum (172), no
other change of any count. Decision-window runs pass the flag (decided by the user on 2026-10-28,
`docs/decisions/h3_freeze.md` B6; section 8.1 `h3.execution_flags`; the campaign runner turns it on for a
validation-reading window and leaves it off otherwise); the burn-in references of this section were run without it
and stay as run, so they reproduce.

### 12.4 The a-priori numbers (`power_dsr_h3.py`)

Section 3.2 (σ_target), 3.3 (scale arithmetic) and the power statement of section 8 are the script's (A), (B),
(C) — the (C) block at the freeze's count (N = 39 / 72 / 119) is `power_dsr_h3_e48.txt`, E-47's at 38 / 71 / 118 is in
`outputs.txt`; the Monte Carlo of the drawdown factors uses 20,000 daily-step paths with seed 20261017, the DSR
requirements use `cts/validation/dsr.py` with the burn-in's hourly moments (skew 0.34, kurtosis 12.4) and a
normal, and differ by at most 0.01 between the two.

### 12.5 Facts found during calibration (recorded for the freeze)

1. The reconstruction of section 8 ties to `metrics.json` to the cent on all twelve runs, baselines included;
   E-46 can implement it from the existing records (`per_bar.csv` with the close, `fills.jsonl`, `funding.jsonl`).
2. A fixed-fraction buy-and-hold is not immune to the daily-loss rule: its notional drifts with the price
   (section 5); the H3 envelope keeps the rule and the baseline is read with it, as H1 did.
3. `naive_carry` under the same volatility target is a market short in a period of positive funding (26 of 29
   names short); its E3 consumption of 3.16 is what the restated E3 is for.
4. The research scale sits at the participation cap on the thinnest 2020 names (31 clips); the decision window's
   volumes are an order of magnitude larger, and `capacity_limited` is a registered output either way.
5. `market_ew` at full gross under a non-resumable halt spends four of six months flat; the resumable halt of
   7.1 is required for the passive baseline to be a baseline over 4.3 years.

---

## 13. Engineering prerequisites and the freeze checklist

Nothing below changes H1 behaviour: `docs/HYPOTHESIS.md`, `config/preregistration.json`, `config/risk/phase1.yaml`,
`config/registered_trials_h1*.json` and every H1 artifact hash stay byte-identical, and the H1 tests keep
passing unchanged. Task numbers continue the plan's E-series.

| Task | Change | Done when |
|---|---|---|
| **E-45 Phase-2 limits** — **implemented 2026-10-25** (branch `claude/e45-phase2-limits-d33f2f`; the pre-flight is the paragraph after 12.3; `docs/RISK_POLICY.md` §8; `docs/BACKTEST_PROTOCOL.md` §10.7 lists the interpretations the freeze confirms or amends) | `cts/risk/*`, `cts/portfolio/weights.py`, `cts/config/loader.py`: the per-asset cap as a fraction of current equity (7.2); the net-drift cap (7.3); the correlated-exposure factor with causal per-symbol betas (7.4); the liquidity cap per order (7.5); the delisting window (7.6) including the relist-gap close; the halt-with-resume and the stop on the portfolio equity (7.1, E-33's engine on the set loop); cross-margin maintenance aggregation in the liquidation check; the exchange step sizes per symbol; every new key explicit in `config/risk/h3.yaml` | tests: each limit acts on a fixture exactly as 7.1–7.6 say (the drift trim closes the larger leg's smallest positions; the beta scale-down keeps the weights; the liquidity cap reduces, never refuses, a within-cap intent; the delisting window fires on a missing settlement, a zero-volume day and a stale bar, and closes reduce-only); the passive long baselines are exempt from 7.3–7.4 and nothing else; `phase1.yaml` behaviour identical; the burn-in pre-flight under the complete file reproduces 12.1's primary runs except where a 7.3–7.6 limit acted, each such action listed in `docs/HYPOTHESIS_H3_ERRATA.md` with its count |
| **E-46 analytics** — **implemented 2026-10-26** (branch `claude/e46-h3-analytics-4d1d78`; the evidence is `docs/HYPOTHESIS_H3_calibration/outputs_e46.txt`, `registry_rows_e46.json`, `campaign_e46.txt`; `docs/BACKTEST_PROTOCOL.md` §10.7 lists the interpretations the freeze confirms or amends) | `cts/analytics/*`, `cts/research/experiments.py`, `cts/research/campaign_h3.py`, `cts/features/regime.py`: the per-leg and per-symbol decomposition of section 8 as computed outputs tying to `metrics.json`; funding received and paid per symbol; expectancy as a ratio of sums (`cts/analytics/metrics.py:343` stays reported as the mean of ratios, labelled); the concentration statistics and E8; the delisting sensitivity and E9; the funding regime of 4.2 from `allocations.jsonl` and the calendar-year slices of 4.3 with E5's three rules; **the E-12b BTC regime classifier (plan E-39; `cts/features/regime.py` is the E-12a stub)**; T9 under both readings with the halt counts; the T6 difference CI versus `naive_carry` and the diagnostic one versus `market_ew`; the gate inputs for H3 (`n_trials_scope`, `variance_scope`, the trial ids behind `V`, the diagnostic labels); the campaign runner for section 9's order with the H3 grid (18 points, `exit = min(2 × entry, 0.5)` for H3b) on the burn-in and the decision window; the rename history of the registry | tests on fixtures for every output; the decomposition of the twelve calibration runs reproduces `outputs.txt` to the cent; `scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H3.md --hypothesis-id H3` evaluates a fixture campaign with the restated T4, T6, T8, T9 and the new kills, refusing a looser document |
| **E-47 (this document; done in this draft)** | `docs/HYPOTHESIS_H3.md`; the family map `cts/validation/families.py` (H3 and H3-dev → this document; the ceiling 80 binds; a draft cannot unlock the test split); the parser accepts a family without a fixed unit and a generic grid; the gate's not-looser check; the strategy YAMLs carry the values of section 2 and 5; `config/risk/h3.yaml` for the accepted keys; the calibration evidence | the tests of `tests/test_families.py` and `tests/test_h3_preregistration.py` |
| **E-48 freeze** — **implemented 2026-10-28** (branch `claude/e48-h3-freeze-b823f8`; every edit of this document traces to an item of the sheet) | the user's written decisions (sections 0, 3.3, 8 and 11; the interpretations B1–B6 and C1–C14; the disclosures and registry decisions D1–D6) in `docs/decisions/h3_freeze.md`; `registered_utc` set; `config/preregistration_h3.json` with the SHA-256 and the commit, imported by the registry at bootstrap; `docs/HYPOTHESIS_H3_ERRATA.md` created with the three entries of the freeze sheet (D2, D5, D6); the bootstrap files `config/registered_trials_orchestrator_probes_2026-10-24.json` and `config/registered_trials_h3_dev.json` (D1, D3, D6); the `TRADIFI_PERPETUAL` exclusion in the universe loader (D5); the step-size default of the campaign runner (B6); the power statement at N = 39 (`power_dsr_h3_e48.txt`); tag `h3-frozen` on the record's commit after the merge | the checklist below is green, each item naming its evidence |

**Freeze checklist (all true before the first decision-window H3 trial):**

1. E-45 and E-46 merged to `main`; CI green; H1 tests unchanged and green; `git diff` of the five frozen H1 files
   against `main` at `b465873` empty. — **Done:** verified by the orchestrator on `main` at `f512823` (2026-10-26;
   the last table of `docs/decisions/h3_freeze.md`), re-verified on the freeze branch.
2. `count_all()` on a fresh registry equals **39** (38 plus `probe-h1-val`, sheet item D1) and every row with
   `hypothesis_id` `H3` or `H3-dev` has `reads_validation = 0` (the 34 development rows of
   `config/registered_trials_h3_dev.json` — the twelve calibration runs of section 12 with their hashes, the E-45
   pre-flight of item 4, the E-46 regenerated calibration and campaign — and `probe-h3dev-train`; the burn-in grid was
   not spent, sheet item C14). — **Done:** the orchestrator's table in `docs/decisions/h3_freeze.md` (38 at
   `f512823`); `tests/test_registry.py` at the freeze (39; 35 train-only `H3-dev` rows, none reading validation).
3. The values of section 2, 3, 5 and 7 agree in three places each: the prose, the 8.1 block, and the YAML files
   named in `h3.config_files` (`tests/test_h3_preregistration.py`); `load_thresholds(docs/HYPOTHESIS_H3.md,
   require_match=True)` passes (not looser than H1 on any criterion or kill level). — **Done:** the orchestrator's
   table in `docs/decisions/h3_freeze.md`; `tests/test_h3_preregistration.py` on the frozen document.
4. The pre-flight under the complete `config/risk/h3.yaml` (every E-45 key) on the burn-in, two train-only trials,
   recorded in section 12.3's successor paragraph, with every action of a 7.3–7.6 limit counted. — **Done:** section
   12.3's successor paragraph (2026-10-25, every count zero); the orchestrator's table in `docs/decisions/h3_freeze.md`.
5. No `TRADIFI_PERPETUAL` row of `config/symbol_universe.csv` has a listing inside the decision window — **done:**
   the orchestrator's table in `docs/decisions/h3_freeze.md`, `tests/test_h3_preregistration.py`; the universe loader
   excludes the kind by its `contract_type` field (`cts/data/symbol_universe.py`, `cts/data/universe_registry.py`) —
   **done at the freeze** (sheet item D5; `tests/test_symbol_universe.py` on the 212 rows of the file; the exclusion
   was absent while the calibration ran, with no effect on any run, `docs/HYPOTHESIS_H3_ERRATA.md` E2).
6. The user has read section 0, section 8's power statement and section 12 and has decided, in writing in
   `docs/decisions/h3_freeze.md`: the research scale (3.3), what INCONCLUSIVE unlocks (11, Option A or B), the
   T9 reading of section 8 if they contest it, and to spend validation-reading trials on H3 despite the prior
   stated in section 0. — **Done:** `docs/decisions/h3_freeze.md`, every item answered on 2026-10-28 (A1 the scale,
   A2 Option A, A3 the T9 reading confirmed, A4 proceed).
7. `registered_utc` set; SHA-256 of the committed file recorded in `config/preregistration_h3.json` with the
   commit; the registry's `import_preregistration` accepts it; tag `h3-frozen`; `check_test_unlock` with this
   document and record passes `require_hash=True` on a scratch marker (and is not run against the real one).
   After this point sections 1–12 are never edited. — **Done at the freeze:** `registered_utc` in section 8.1 of this
   commit; `config/preregistration_h3.json` written in the commit that follows it, naming this commit and the SHA-256
   of this file; `tests/test_h3_preregistration.py` pins the SHA-256 to the file, imports the record into a fresh
   registry and runs `check_test_unlock(require_hash=True)` against a scratch marker; the tag `h3-frozen` is made on
   the record's commit after the merge (`git tag -a h3-frozen <commit>`).
