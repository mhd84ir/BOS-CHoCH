# Pre-registration draft — hypothesis family H2 (BOS/CHoCH market structure on BTCUSDT perpetuals under a calibrated risk envelope)

**Status: WITHDRAWN BEFORE FREEZE (2026-10-18). Never frozen; no validation bar was read for H2.**
The user decided on 2026-10-18, on the evidence of section 0 and section 12 of this draft together
with `docs/decisions/gate_c.md`, to close the BOS/CHoCH line rather than spend validation trials
on it (`docs/decisions/bos_choch_closure.md`). This file is kept unchanged below this notice as
the record of the design and of the train-split calibration; nothing in it governs any trial, no
`config/preregistration_h2.json` exists, and no code implements the H2 envelope. The analytics
facts of section 12.4 and the registry-restoration need of section 13 (E-36) remain open items
for whichever family comes next. `docs/HYPOTHESIS.md` (family H1) is untouched.

---

**Change control after the freeze.** Sections 1–12 are never edited. Implementation deviations go
to `docs/HYPOTHESIS_H2_ERRATA.md`, dated and measured, exactly as `docs/HYPOTHESIS_ERRATA.md` does
for H1. Thresholds are never loosened for H2; a family that cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds and their
calibration logic), H.3–H.5 (risk limits, calibration procedure, fail-safe behaviour), J (kill
experiments), K.3 (operator review tiers). Evidence references: `docs/decisions/gate_c.md` and
`docs/decisions/gate_c_evidence/` (the H1 campaign), section 12 of this document (the H2
calibration runs).

---

## 0. Scope and provenance (read this first)

**What H2 asks.** H1 failed Gate C with every non-flat run halted by the Phase-1 drawdown rule
between 2024-05-01 and 2024-08-14 and left flat for 60–81 % of the validation split
(`docs/decisions/gate_c.md` §3). H2 asks the one question that result leaves open: *does the
BOS/CHoCH rule, unchanged, show an edge on the validation split when the risk envelope is sized to
the rule's own drawdown profile and a drawdown halt pauses instead of ending the run?*

**What H2 changes — and nothing else.** (1) The position size: a fixed unit calibrated on the
train split by the rule in section 7 (200 USD on 2,000 USD of capital; H1 used 1,000 USD).
(2) The drawdown halt: 15 % from a reference peak, with a 48-hour cooldown and an automatic
resume, plus a permanent stop at the 25 % risk budget (H1 halted permanently at 15 %). Every
other element — instrument, data, structure engine, variants, primary parameters, grid, regime
definitions, baselines, splits, costs, fill model, statistics, the thirteen thresholds and their
values — is identical to H1 and is restated below only where the restatement is needed to make
this document self-contained.

**Provenance disclosure.** H2 is a *post-hoc* family: its existence and its design are informed by
the H1 validation outcome. Two consequences are pre-registered here so that this cannot be hidden
in the statistics: the deflated-Sharpe trial count for H2 includes every validation-reading trial
of every family (section 8, rule R1), and every run made while designing H2 is listed with its
hashes in section 12. The sizing calibration and the timeframe screen used **train-split data
only**; no validation bar was read for H2 before this document is frozen (the H2 rows of the
registry at freeze time must all carry `reads_validation = 0`; the freeze checklist verifies it).

**What the calibration already shows (section 12), stated before any validation run.** On the
four-year train split, with every discretionary limit disabled, the rule at 1 h has a net
annualised Sharpe of 0.19 (H2a) and 0.25 (H2b) with bootstrap 95 % intervals that include zero,
a maximum drawdown of 111–130 % of its unit notional, and 55–66 closed trades per year, which
projects to 73–87 trades on the 11,664-hour validation split (threshold T4 needs 100). At 30 m
the rule has enough trades but is negative *before* costs (gross Sharpe −0.50 and −0.31); at 15 m
it is flat before costs (−0.08 and −0.05) and fees plus slippage come to 2.0–2.6 times its gross PnL. On the
same train window buy-and-hold has a Sharpe of 0.55 and Donchian 20/55 of 0.87. The honest prior
for H2 is therefore: E1 (trade count) is more likely than not to kill both variants at 1 h, and a
variant that survives E1 is unlikely to clear T6 (baseline superiority). H2 is pre-registered
anyway because the validation split, not the train split, is the decision split, and because the
cheap kills come first (section 9): a FAIL costs at most three validation-reading trials.

---

## 1. Hypothesis family, instrument, data

| Item | Pre-registered value |
|---|---|
| Family id | `H2` |
| Instrument | Binance USDⓈ-M perpetual future `BTCUSDT` (linear, USDT-margined, contract multiplier 1) — as H1 |
| Decision data | 1h klines (`futures/um`, Binance Vision bulk data, checksummed) — as H1 |
| Funding data | `fundingRate` dataset; settlement instants and rates read from the data — as H1 |
| Mark data | 1h `markPriceKlines`; funding notional valued at the mark known at the settlement instant (H1 erratum E1 applies to H2 from the start); liquidation check at the settlement bar's mark close; `mark_missing` fallback as H1 |
| Structure engine | `simulator/engine.py` at Pine parity, `max_swings = 200` — as H1 |
| **Sizing** | **fixed unit notional 200 USD per position** (section 7); one net position per symbol; no pyramiding; no compounding; leverage ≤ 1× by construction; initial equity (allocated capital) 2,000 USD |
| Costs (base, 1×) | taker 0.04 % per fill, slippage 2 bp per fill, funding at every settlement; the cost multiplier scales fee and slippage, not funding — as H1 |
| Fill model | market orders; decision at the close of bar *t*, fill at the open of bar *t+1* within `[low, high]`; participation cap 0.1 % of the fill bar's quote volume — as H1 |
| **Risk envelope** | `config/risk/h2.yaml` (section 7), hashed into every trial |

**Null hypothesis H0 (unchanged from H1).** Net of fees, slippage and funding, the structure rule
has no edge on BTCUSDT 1h: its Sharpe ratio is not distinguishable from zero, and it does not
exceed a plain Donchian breakout or passive long exposure.

### 1.1 H2a — `leg_following` and 1.2 H2b — `bos_entry_choch_exit`

Identical to H1a and H1b (`docs/HYPOTHESIS.md` §1.1–1.2): H2a targets long after `BOS+`/`CHoCH+`
legs, short after `BOS−`/`CHoCH−` legs, flat in `LEG_NONE`; H2b goes long on `BOS+`, flat on
`CHoCH−`, short on `BOS−`, flat on `CHoCH+`, holding the target between events. Flat is a
first-class state; neither variant reads zones; strength is 1.0; a reversal is one closing fill
then one opening fill at the next bar open. The strategy code (`cts/strategies/bos_choch.py`) is
not changed for H2; only the configured unit differs.

### 1.3 Closed-trade definition

As H1 §1.3: a trade opens when the position goes from 0 to non-zero and closes when it returns
to 0; a reversal closes one trade and opens the next; "closed trades in the validation split"
counts closing fills whose fill time lies inside the split. **Per-trade expectancy** (used by E2)
is the ratio of sums: Σ net PnL of the closed trades ÷ (number of closed trades × unit notional).
The mean of per-trade ratios is reported alongside but is not the criterion (the H1 analytics used
the mean of ratios over each trade's own entry notional; section 12.4 records why that is
misleading when reversal legs are resized by the leverage cap).

---

## 2. Parameters: primary configuration and the exact grid

Identical to H1 §2: primary configuration `left_bars = 3, right_bars = 3, min_bars = 5,
max_swings = 200`; plateau grid `{2,3,4} × {2,3,4} × {3,5,7}`, 27 points per variant, fragility
only, never used to choose a configuration. **Difference:** in H2 the grid is run on the **train
split** (section 8, rule R3), so it does not consume validation-reading trials.

---

## 3. Timeframe rule

- The decision timeframe is **1h**, fixed before the freeze by the train-split screen in section
  12.3: of the three timeframes considered (1h, 30m, 15m), 1h is the only one at which the rule is
  not negative *gross of costs* over the train split. 30m has enough trades for T4 but loses money
  before costs; 15m is flat before costs and its costs exceed its gross PnL twice over. 4h was not run: a coarser bar produces fewer
  structure events and cannot cure a trade-count failure.
- **No alternative timeframe is pre-registered for H2.** If E1 fails at 1h, the variant is killed;
  it is not re-run at another timeframe inside H2.
- The screen is a selection made on the train split (six train-only runs, section 12.3). It is
  disclosed here and counted nowhere else; it touched no validation data.

---

## 4. Regime definitions

Identical to H1 §4 (five regimes plus `UNKNOWN`; SMA 50/200 trend ratio with 1.05/0.95 bands;
30-day realized volatility ranked over 90 days; 2-bar hysteresis; 24-bar dwell; 2,880-bar
warm-up; no interpolation). The classifier (plan E-12b) was never built for H1 because no variant
reached E5; **for H2 it must exist before E5 is evaluated**, and E5/T8 are reported "not evaluable"
(blocking a PASS) if it does not. The regime-gated variants allowed by H1 §4 (no new exposure in
`SIDEWAYS`/`UNKNOWN`) are allowed in H2 under the same rule and budget (≤ 2 trials, only if E5
calls for them).

---

## 5. Baselines

The same five registered trials as H1 §5 — `buy_hold`, `flat`, `tsm_12_1_long_short`,
`tsm_12_1_long_flat`, `donchian_20_55` — run on the same harness, same costs, same split, **under
the H2 envelope and the H2 unit** (the envelope is part of the evaluated system, so the baselines
must face the same one). Volatility matching to 20 % annualized is applied ex post for return and
drawdown comparisons; Sharpe comparisons use the unscaled series.

---

## 6. Splits and the test-split rule

Boundaries exactly as `config/splits.json` and H1 §6 (train 2020-02-01 → 2024-01-31; validation
2024-02-01 → 2025-05-31; test 2025-06-01 → 2026-10-15; UTC, end-inclusive).

| Split | Role in H2 |
|---|---|
| train | **calibration and screening** (sections 7, 12): sizing, timeframe screen, the plateau grid (R3). Because the train split has now been examined for this rule and its baselines (section 12), it is **not** available to H2 — or to any later BOS/CHoCH family — as a confirmation or extension window |
| validation | the **decision** split; every criterion in section 8 is evaluated here and only here |
| test | confirmation only, opened once program-wide |

**Single-opening rule (program-wide).** The test split is opened exactly once, for exactly one
configuration, by whichever family first passes its validation criteria; after that opening no
family — H1, H2 or later — opens it again. Within H2 the candidate is chosen by the H1 rule: the
variant (H2a or H2b, primary configuration) with the higher validation DSR among those that passed
every validation criterion of section 8. If neither passes, the test split is not opened for H2.
Mechanics: the loader refuses any range intersecting the test split unless `--unlock-test` is
passed **and** the governing family's document hash equals its recorded pre-registration hash
(the unlock must be parameterised by family: section 13, E-38).

---

## 7. Risk envelope (the change this family makes)

Every value below lives in `config/risk/h2.yaml`, is hashed into every H2 trial, and is not tuned
per trial. The two H1 limits that are *changed* are the unit and the halt semantics; the two limits
that are *added* are the cooldown and the permanent stop; everything else is carried over at its
H1 value.

### 7.1 Sizing rule (calibrated on the train split, deterministic)

Let the calibration runs be H2a and H2b at the primary configuration, 1h, on the full train split,
at a 1,000 USD unit, 1× costs, with every discretionary limit disabled (daily loss, drawdown halt,
funding cap and volatility multiple set so that they cannot bind; leverage 1×, the per-order caps
and the exchange minimum remain), as recorded in section 12.1. Define, per 1 USD of unit notional:

- `D_obs` = the larger of the two variants' observed maximum drawdown (USD) ÷ 1,000;
- `P95` = the larger of the two variants' bootstrap 95th percentile of maximum drawdown ÷ 1,000
  (stationary bootstrap of hourly PnL, 2,000 replications, seed 20261017, block length ≥ 2 ×
  settlement interval = 16 bars, as `cts/validation/bootstrap.py`).

The unit fraction of capital is
`f = floor( min( h / D_obs , b / P95 , 0.5 ) / 0.025 ) × 0.025`, with `h = 0.15` (the drawdown
halt, section 7.2) and `b = 0.25` (the T9 risk budget, section 8), and the unit is
`f × 2,000 USD`. The cap 0.5 is the H1 fraction (H2 never sizes larger than H1); the step 0.025
rounds the unit down to a multiple of 50 USD; the family is **infeasible at this capital and is
not frozen** if `f < 0.10` (a 200 USD unit is twice the 100 USD minimum order notional, so a
reduce-only exit after a partial fill stays executable).

The H.4 safety factor of 1.2 on the halt is not applied: the halt in H2 is resumable (7.2) and the
pre-flight check of 7.4 is the guard against a halt that distorts the strategy. With the section 12
numbers (`D_obs = 1.3033`, `P95 = 2.3272`, both from H2b): `h / D_obs = 0.1151`,
`b / P95 = 0.1074`, `f = 0.100`, **unit = 200 USD**. The binding constraint is the T9 budget: a
larger unit could not satisfy T9 on data like the train split even with no halt at all. At this
unit the train-split maximum drawdown is 11.1 % (H2a) and 13.0 % (H2b) of capital — below the
15 % halt — and the bootstrap p95 is 22.2 % and 23.3 % — below the 25 % budget, with little room.

### 7.2 Drawdown halt with resume (replaces H1's permanent halt)

| Element | Pre-registered rule |
|---|---|
| Halt trigger | equity drawdown ≥ 15 % from the **reference peak**, evaluated at every bar close (as H1); the reference peak starts at the run's initial equity and is the running maximum of equity since the run start or since the last resume |
| On halt | flatten every position with reduce-only intents at the next bar open (as H1); state `HALTED`; `halt_until = halt bar close + 48 h`; no opening or increasing intent is approved while halted; reduce-only exits always pass |
| Resume | at the first bar close at or after `halt_until`, the state returns to active **and the reference peak is reset to the equity at that bar close** (without the reset the engine would re-halt immediately). Nothing else is reset: the daily-loss state, the volatility block and the all-time peak continue. The strategy's target at that close may open a position at the next bar open under the normal rules |
| Permanent stop | equity drawdown ≥ 25 % from the **all-time peak** of the run (never reset): flatten, state `STOPPED`, no resume in a backtest; in paper/live, operator-only, as plan H.5 |
| Cooldown value | 48 hours, interval-independent. Rationale (labelled assumption, not a measured optimum): it is the plan's own operator-review window — the K.3 *Reduce* tier restores size "after 48 h stable" — and it spans two full UTC days so that at least one daily-loss cycle completes before re-entry. No sensitivity run on the cooldown is budgeted; at the calibrated unit the halt needs a drawdown 50 % deeper than anything on the four-year train split, so it is tail protection, not a routine feature |
| Stop value | 25 % = the T9 risk budget (plan G.6: "below the risk budget set in H, provisional 25 % of allocated capital"). A run that realises its full budget has failed T9 in realised terms; continuing would only collect data |
| Live/paper | as plan H.5: a halt requests operator confirmation with the automatic backstop; resume after review; the 48-hour automatic resume applies **only** in backtests (there is no operator), and this is recorded in the audit line of every resume |

### 7.3 Limits carried over unchanged from H1 (`config/risk/phase1.yaml` values)

`max_daily_loss_pct` 3.0 (flatten; no new exposure until the next UTC day), `max_leverage` 1.0,
`min_order_notional_usd` 100, `max_funding_rate_abs` 0.003 per settlement,
`max_realized_vol_multiple` 3.0 with the causal 720-bar baseline, `stale_bar_intervals` 2, the
symbol registry window. Scaled with the unit: `max_order_notional_usd` = 200 (= unit),
`max_position_notional_usd` = 1,000 (= 5 × unit, the H1 ratio). At the H2 unit the daily-loss
rule did not bind once on the train split (the worst UTC day of either variant was 1.7 % of
capital against the 3 % limit), and the leverage cap no longer resizes the opening leg of a
reversal (section 12.4).

### 7.4 Pre-flight before the freeze (plan H.4 step 3, on the train split)

Before this document is frozen the implementation runs H2a and H2b on the train split **with the
full H2 envelope** (two train-only trials, purpose `preflight`) and compares them with the
unconstrained calibration runs of 12.1 rescaled to the 200 USD unit. Required: constrained net
Sharpe ≥ 0.9 × unconstrained for each variant, and fewer than 5 % of opening intents rejected or
reduced by a limit. If a variant fails this check the unit is reduced by one step (0.025) and the
check repeated, at most twice; if it still fails, H2 is not frozen. The outcome is recorded in
section 12.5 at freeze time (the only part of sections 1–12 written after this draft).

---

## 8. Frozen acceptance thresholds (plan G.6) — identical values, three pre-registered evaluation rules

All criteria are evaluated on the **validation split, net of costs at 1×**, on hourly simple
returns of the unit-notional equity curve, annualized with 8,760 periods; Sharpe means the naive
annualized Sharpe, the Lo-adjusted Sharpe is reported alongside, and the stationary bootstrap
carries the dependence structure (block ≥ 2 × settlement interval, cross-checked at 24 and 168
bars). The thirteen criteria and their frozen values are **exactly** those of H1 §8 (the gate's
constants in `cts/validation/gate.py` are reused unchanged; the machine-readable block in 8.1 must
equal them, and the E-20 test asserts it):

| # | Criterion | Frozen value (as H1) |
|---|---|---|
| T1 | Bootstrap 95 % CI for Sharpe, lower bound | > 0 |
| T2 | Deflated Sharpe ratio p-value, trial count per **rule R1** | < 0.05 if the count is ≤ 100; < 0.01 if > 100 |
| T3 | PBO (CSCV, S = 16), only where a selection is made | < 0.30 |
| T4 | Closed trades in the validation split | ≥ 100 |
| T5 | Cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 |
| T6 | Baseline superiority | net Sharpe above `donchian_20_55` and above `buy_hold`; the Sharpe-difference CI vs `donchian_20_55` excludes 0 |
| T7 | Plateau score over the 27-point grid, per **rule R3** | > 0.8, no cliff > 30 % |
| T8 | Regime slices | Sharpe ≥ 0 in ≥ 3 of 5 regimes, none below −0.5 |
| T9 | Max-drawdown bootstrap 95th percentile | below 25 % of capital, i.e. below 500 USD |
| T10 | Inverted-signal sanity | inverted variant's CI lower bound must not be > 0 |
| T11 | Minimum backtest length | ≤ the validation length in hours |
| T12 | Walk-forward (Gate D) | SD/mean < 0.5; decay corr > −0.3; ≥ 60 % windows positive |
| T13 | Test split (opened once) | net Sharpe > 0 and above `buy_hold` and `flat` |

Kill experiments E0–E7 and their levels are as H1 §8 (E2: net Sharpe ≤ 0, or gross − net > 0.5, or
expectancy below the 0.12 % round-trip cost; E3: funding > 50 % of gross PnL or structurally
paying; E6: plateau < 0.6 or any cliff; E7: T1, T2, T10, T11), with E2's expectancy defined as the
ratio of sums (section 1.3).

**Rule R1 — the deflation count never resets.** `N` for T2 is the number of validation-reading
trials in the registry **across all hypothesis families** (H1, H2 and any later family), with no
exclusions, at the moment the gate is evaluated; opening a new family therefore never lowers the
multiple-testing penalty. At the time of writing `N = 37` before any H2 run.

**Rule R2 — the trial-Sharpe variance is estimated from comparable trials.** `V` for T2 is the
sample variance of the annualised naive Sharpes of the validation-reading trials (all families)
**whose window is the whole validation split**; trials on shorter windows count in `N` but not in
`V`, because a one-month Sharpe has a sampling standard error about 3.5 times that of a 16-month
Sharpe and its inclusion measures window length, not the dispersion of what was tried. (H1 used
all 37 Sharpes: the eight probes ranged from −4.8 to +9.7, the expected maximum of 37 unskilled
trials came out at 6.8, and no strategy could have passed T2; with the 30 full-window Sharpes the
expected maximum is 0.99.) If fewer than two full-window trials exist, `V` falls back to all
validation-reading trials.

**Rule R3 — the plateau grid runs on the train split.** The 54 grid points (27 per variant) are
registered trials with `reads_validation = 0`; T7 and E6 are computed from them. Reasons: the
four-year window gives a less noisy plateau estimate than the sixteen-month one, the grid is a
fragility measurement and never a selection, and keeping the grid off the validation split keeps
`N` under 100 so that the T2 rule stays at 0.05 (rule R1 makes the grid's 54 validation trials cost
every later family too). A grid point is never promoted to the primary configuration.

### What these thresholds can and cannot detect on this split (power statement, a priori)

The validation split has 11,664 hourly bars (1.33 years). The standard error of an annualised
Sharpe estimate on it is about √(8,760 / 11,664) ≈ 0.87 (iid approximation; the bootstrap intervals
of the H1 campaign were ±1.7 wide, consistent with this). Therefore, before any H2 run:

| Criterion | Net annualised Sharpe the variant needs on the validation split |
|---|---|
| T1 (CI lower bound > 0) | above ≈ 1.7 |
| T2 at `N ≈ 70` with `V` from the full-window trials (expected maximum ≈ 1.1) | above ≈ 2.5 |
| T11 (MinBTL ≤ 11,664 h at `N ≈ 70`) | above ≈ 2.1 |
| T6 (above `buy_hold`, which had 0.60 in H1 when halted and would be unhalted at the H2 unit) | above whatever passive long exposure delivers over the split |

For scale: buy-and-hold BTC had a Sharpe of 0.55 on the train split and 0.60 (halted) on
validation; the rule itself had 0.19–0.25 on train. **A realistic edge cannot pass T1, T2 and
T11 on sixteen months of hourly data; only an exceptional one can.** This is a property of the
split length, not of the envelope, and it applied to H1 equally. H2 keeps the values unchanged
because the plan forbids loosening and because the alternative — a longer decision window — is
not available to this rule: the train split has been examined (section 12) and the test split is
opened once. Section 11 defines the outcome *INCONCLUSIVE* for the case where only these
power-limited criteria fail.

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate test asserts `thresholds` and `kill_levels` equal the gate's constants)

```yaml
hypothesis_family: H2
registered_utc: "DRAFT"
instrument: BTCUSDT
decision_split: validation
decision_timeframe: 1h
alternative_timeframes: []
primary_params: {left_bars: 3, right_bars: 3, min_bars: 5, max_swings: 200}
grid:
  left_bars: [2, 3, 4]
  right_bars: [2, 3, 4]
  min_bars: [3, 5, 7]
unit_notional_usd: 200
initial_equity_usd: 2000
costs:
  taker_fee: 0.0004
  maker_fee: 0.0002
  slippage: 0.0002
  multipliers: [0.5, 1.0, 2.0, 3.0]
annualization_periods: 8760
thresholds:
  sharpe_ci_lower_bound_gt: 0.0
  dsr_p_value_lt_when_count_le_100: 0.05
  dsr_p_value_lt_when_count_gt_100: 0.01
  pbo_lt: 0.30
  min_closed_trades: 100
  cost_sharpe_2x_over_1x_ge: 0.5
  cost_sharpe_3x_gt: 0.0
  baseline_superiority: [donchian_20_55, buy_hold]
  sharpe_difference_ci_excludes_zero_vs: donchian_20_55
  plateau_score_gt: 0.8
  plateau_max_cliff_drop: 0.30
  regime_sharpe_nonnegative_min_count: 3
  regime_sharpe_floor: -0.5
  max_drawdown_p95_lt_fraction_of_capital: 0.25
  inverted_signal_ci_lower_bound_must_not_exceed: 0.0
  walk_forward_sd_over_mean_lt: 0.5
  walk_forward_decay_corr_gt: -0.3
  walk_forward_positive_window_fraction_ge: 0.60
  test_split_sharpe_gt: 0.0
  test_split_above_baselines: [buy_hold, flat]
kill_levels:
  e2_gross_minus_net_sharpe_max: 0.5
  e3_funding_share_of_gross_pnl_max: 0.5
  e6_plateau_score_min: 0.6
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
  gate_rule: no_new_exposure_in_sideways_or_unknown
trial_budget:
  e0_sanity: 1
  variants_at_defaults: 2
  baselines: 5
  cost_sensitivity_reruns_max: 21
  inverted_signal_max: 2
  regime_gated_variants_max: 2
  timeframe_trials_max: 0
  grid_points_per_variant: 27
  grid_total: 54
  grid_split: train
  planned_total: 33
  ceiling: 66
test_split_rule: once_single_configuration_higher_validation_dsr
h2:
  envelope_config: config/risk/h2.yaml
  sizing_rule:
    calibration_split: train
    calibration_interval: 1h
    calibration_unit_usd: 1000
    halt_fraction: 0.15
    budget_fraction: 0.25
    fraction_cap: 0.5
    fraction_step: 0.025
    fraction_floor: 0.10
    d_obs_per_unit: 1.3033
    p95_per_unit: 2.3272
    unit_fraction: 0.100
    unit_notional_usd: 200
  drawdown_halt:
    halt_pct: 15.0
    reference_peak: since_run_start_or_last_resume
    cooldown_hours: 48
    reset_reference_peak_on_resume: true
    automatic_resume_in_backtest_only: true
  drawdown_stop:
    stop_pct: 25.0
    reference_peak: all_time
    resume: never
  unchanged_limits: {max_daily_loss_pct: 3.0, max_leverage: 1.0, min_order_notional_usd: 100, max_funding_rate_abs: 0.003, max_realized_vol_multiple: 3.0, stale_bar_intervals: 2}
  scaled_limits: {max_order_notional_usd: 200, max_position_notional_usd: 1000}
  evaluation_rules:
    dsr_trial_count_scope: all_families_validation_reading
    dsr_variance_scope: full_validation_window_trials_all_families
    plateau_split: train
    expectancy_definition: ratio_of_sums_over_unit
    campaign_order: [E0, decision_runs, E1, E2, E3, baselines, cost_reruns, E4, E5, grid_on_train, inverted, E7, gate]
  preflight:
    split: train
    constrained_over_unconstrained_sharpe_min: 0.9
    max_fraction_of_opening_intents_limited: 0.05
    unit_step_down_max: 2
```

---

## 9. Enumerated trial budget and campaign order

**Validation-reading trials (count toward the H2 ceiling and toward `N` under R1):**

| Item | Count | Spent when |
|---|---:|---|
| E0 harness sanity (`buy_hold` hand check under the H2 envelope) | 1 | first |
| H2a and H2b at the primary configuration, 1× | 2 | second; **E1, E2, E3 are evaluated on these before anything else is spent** |
| Baselines (section 5), 1× | 5 | only if at least one variant survives E1–E3 |
| Cost-sensitivity re-runs at 0.5×, 2×, 3× of the 7 decision/baseline runs | ≤ 21 | with the baselines |
| Inverted-signal runs (T10) | ≤ 2 | only for a variant that reached E7 |
| Regime-gated variants | ≤ 2 | only if E5 calls for them |
| **Maximum** | **33** | |
| **Hard ceiling for H2** (twice the maximum) | **66** | the registry refuses the 67th |

**Train-only trials (registered, `reads_validation = 0`, not counted in `N` or in the ceiling):**
the calibration and screening runs of section 12 (eight, already made), the pre-flight runs of 7.4
(2–6), the plateau grid (54, only for a variant that reached E6). Every one of them is in the
registry before it starts, like any trial.

A FAIL at E1 therefore costs H2 three validation-reading trials and leaves `N = 40`. The order is
binding: a run spent out of order is a protocol violation recorded in the errata file and still
counted.

---

## 10. What is deliberately *not* decided here

The base fee level (configuration, verified before the gate, as H1 §10); real capital and the
user's risk tolerance (plan L.15; 2,000 USD and 25 % remain research settings); whether a
volatility-targeted size (plan H.3 `target_vol_annualized`, E9) replaces the fixed unit — that is a
third family, not an H2 option; any change to the structure rule, its parameters, the regime
definitions or the baselines (each a new family); ETHUSDT (only after a Gate C pass).

---

## 11. Interpretation of outcomes

Three outcomes are possible for each variant, decided by `acceptance_gate.py` and recorded in
`docs/decisions/gate_c_h2.md`:

- **PASS** — every criterion required at Gate C passes (T1, T2, T4–T11 with T7 from the train grid
  and T3 not applicable on the defaults path). Gate C is passed for H2; Stage 5 is unlocked for the
  passing configuration; the test split is opened once at E11 under section 6.
- **INCONCLUSIVE** — T4, T5, T6, T7, T8, T9 and T10 pass, the net Sharpe is positive, but at least
  one of the power-limited criteria T1, T2, T11 fails. This is a valid negative-by-power result:
  the data cannot establish the edge at the pre-registered confidence. Nothing is unlocked and the
  thresholds are not revisited. Pre-registered follow-up: none inside H2. Out-of-sample evidence can
  only accrue from data after the freeze date (the test split stays locked); a decision to collect
  it through paper trading would require a new pre-registration with its own gate.
- **FAIL** — any other outcome (a kill at E1–E6, or T4–T10 failing). H2 is closed. Under the
  section 0 prior this is the expected outcome at E1.

As in H1 §11, if H2 fails and a baseline *under the H2 envelope* passes the same gates on
validation, that baseline becomes the primary candidate and inherits the protocol; its trials are
already registered. Section 0 records that on the train split neither baseline passes T1 either
(buy-and-hold CI [−0.45, 1.44]; Donchian [−0.08, 1.78]).

---

## 12. Calibration record (train split only; written before the freeze; part of the frozen text)

All runs: commit `a845ecd` (`main` after PR #4; the harness records `-dirty` because an untracked
`.DS_Store` was present; no tracked file differed), data backfilled 2026-10-17 into this checkout
from Binance Vision (1h: identical row counts and quality report to `docs/data_quality_report.json`;
`data_manifest_hash` `547cc4e4e8d4…`, which differs from the Stage 4 campaign's `f93d5dc6…` only
through the ingestion timestamps of the manifest), scratch registry and artifacts outside the repo,
risk configuration `risk_unconstrained_train.yaml` (hash `1be997202915…`: every discretionary limit
set to a value that cannot bind — daily loss 1,000 %, halt 1,000 %, funding cap 1.0, volatility
multiple 10⁶ — leverage 1.0, order cap 1,000, position cap 5,000, minimum 100 retained), unit
1,000 USD, capital 2,000 USD, 1× costs, warm-up clamped to the first available bar (the train split
starts with the data). Bootstrap: stationary, 2,000 replications, seed 20261017, block 16.

### 12.1 1h calibration runs

| run | trial id | bars | net Sharpe (Lo) | bootstrap 95 % CI | net PnL (USD) | max DD / unit | p95 DD / unit | closed trades | per year | projected per 11,664 h | holding h median / p95 | daily loss / unit p95 / p99 / max | costs share of gross | funding share |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|
| H2a `leg_following` | `h2cal-h2a` | 35,064 | 0.186 (0.187) | [−0.73, 1.13] | +69.0 | 110.7 % | 221.6 % | 263 | 65.7 | 87 | 73 / 392 | 5.46 % / 8.27 % / 11.03 % | 72.3 % | 8.0 % |
| H2b `bos_entry_choch_exit` | `h2cal-h2b` | 35,064 | 0.248 (0.231) | [−0.70, 1.23] | +233.3 | 130.3 % | 232.7 % | 220 | 55.0 | 73 | 49 / 401 | 5.88 % / 9.30 % / 17.31 % | 38.1 % | 28.3 % |
| `buy_hold` | `h2cal-buy_hold` | 35,064 | 0.547 (0.535) | [−0.45, 1.44] | +1,224.7 | 602.0 % ¹ | 982.2 % ¹ | 0 | 0 | 0 | – | 29.17 % / 45.17 % / 76.26 % | 0.0 % | 65.3 % |
| `donchian_20_55` | `h2cal-donchian` | 35,064 | 0.874 (0.884) | [−0.08, 1.78] | +2,441.5 | 142.1 % | 338.2 % | 20 | 5.0 | 7 | 920 / 3,096 | 10.94 % / 27.84 % / 43.93 % | 0.7 % | 30.0 % |

¹ Buy-and-hold holds a fixed *quantity* (0.1064 BTC bought at 9,396 USD), so its notional drifted to
about 7,300 USD at the 2021 peak and its drawdown is measured in USD on that drifted notional; it
is shown for the asset's own drawdown profile, not as a sizing input.

Facts behind the table: 733 structure events on the train split (183 per year; the validation
split had 197 per year); H2a is in a position 99.9 % of the time and H2b 74 %; costs (fees plus
slippage) consumed 72 % of H2a's gross PnL and 38 % of H2b's; H2b paid 197 USD of funding over
four years on a 1,000 USD unit, H2a 28 USD; both variants' worst UTC day was a loss of 11 % (H2a)
and 17 % (H2b) of the unit.

### 12.2 Sizing derivation (section 7.1 applied)

`D_obs = 1.3033` (H2b observed), `P95 = 2.3272` (H2b bootstrap); `h / D_obs = 0.1151`;
`b / P95 = 0.1074`; `min(0.1151, 0.1074, 0.5) = 0.1074`; floored to the 0.025 step: `f = 0.100`;
**unit = 200 USD**. At this unit (linear rescaling of the unconstrained paths, exact because the
unit is fixed and nothing compounds): H2a max drawdown 11.1 % of capital, bootstrap p95 22.2 %;
H2b 13.0 % and 23.3 %; daily-loss breaches of the 3 % rule: 0 for both (p99 daily loss 0.83 % and
0.93 % of capital, worst day 1.1 % and 1.7 %). For comparison the same paths at the H1 unit of
1,000 USD would have drawn down 55 % and 65 % of capital, with a 15 % permanent halt reached in the
first year.

### 12.3 Timeframe screen (section 3)

Same envelope, unit and costs; train split; warm-up one calendar year of bars at each interval
(clamped to the data start); bootstrap not run (the trade count and the sign of the gross Sharpe
decide the screen). Projected trades = trades per year × 11,664 / 8,760.

| run | trial id | bars | net Sharpe (gross of fees and slippage) | closed trades | per year | projected per validation window | expectancy (ratio of sums, / unit) | max DD / unit | costs share of gross | holding h median | exposure |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| H2a @ 1h | `h2cal-h2a` | 35,064 | 0.186 (0.277) | 263 | 65.7 | 87 | +0.0094 % | 111 % | 72 % | 73 | 100 % |
| H2b @ 1h | `h2cal-h2b` | 35,064 | 0.248 (0.336) | 220 | 55.0 | 73 | +0.1091 % | 130 % | 38 % | 49 | 74 % |
| H2a @ 30m | `h2cal-h2a-30m` | 70,128 | −0.810 (−0.503) | 622 | 155.4 | 207 | −0.2596 % | 224 % | 46 % | 33 | 100 % |
| H2b @ 30m | `h2cal-h2b-30m` | 70,128 | −0.528 (−0.306) | 494 | 123.4 | 164 | −0.2993 % | 196 % | 60 % | 21 | 68 % |
| H2a @ 15m | `h2cal-h2a-15m` | 140,256 | −0.509 (−0.082) | 1,116 | 278.8 | 371 | −0.1304 % | 187 % | 203 % | 17 | 99 % |
| H2b @ 15m | `h2cal-h2b-15m` | 140,256 | −0.512 (−0.053) | 899 | 224.6 | 299 | −0.1540 % | 178 % | 257 % | 11 | 72 % |

Decision: **1h**. 30m and 15m provide the trade count T4 asks for, but at 30m the rule is
negative before any cost is charged and at 15m it is flat before costs with fees and slippage at
2.0–2.6 times its gross PnL; pre-registering either would spend validation trials on a
configuration the train split already rejects. The config hash of the 30m and 15m rows equals the
1h one because the strategy file is identical; the interval is recorded in the trial row, and the
data-manifest hash differs because each interval's dataset was backfilled separately
(`f9c6f47b4640…` for 30m, `2a438c2648c7…` for 15m). 1h is kept with its known trade-count shortfall
(section 0), which E1 will test on the decision split.

Trial records of section 12 (12-character prefixes; full values in the registry rows and `trial.json`
files): `h2cal-h2a` config `92259504e69b`, `h2cal-h2b` `790529ab6553`, `h2cal-buy_hold`
`d077f664973d`, `h2cal-donchian` `4f0c7c5aab9d`; risk config `1be997202915` for all; git
`a845ecd85d45` for all; data manifest `547cc4e4e8d4` (1h), `f9c6f47b4640` (30m), `2a438c2648c7`
(15m). The eight runs are train-only (`reads_validation = 0`) and are imported into the project
registry under E-36 so that the H2 row set is complete before the freeze.

### 12.4 Two implementation facts found during calibration (both to be fixed before the freeze, section 13)

1. **Reversal legs were resized by the leverage cap in H1.** The opening leg of a reversal is
   evaluated by the risk engine while the closing leg has not yet filled, so at a 1,000 USD unit
   on 2,000 USD of equity the 1× leverage cap reduced the opening leg to the headroom (median
   853 USD, minimum 179 USD over the H2a train run; 153 of 263 trades below 900 USD). H1's
   "fixed unit" was therefore not fixed for reversals. At the H2 unit the cap has 1,600 USD of
   headroom and never binds, so H2 needs no engine change for this; it is recorded so that the H1
   figures are read correctly (E-22 documentation item).
2. **The per-trade expectancy statistic is a mean of ratios.** `trade_stats` divides each trade's
   PnL by its own entry notional and averages; with the resized reversal legs this gave H2a an
   "expectancy" of +0.383 % of notional on a run whose closed trades summed to +24.7 USD over 263
   trades (+0.009 % per trade of the unit). H2 defines expectancy as the ratio of sums (1.3) and the
   analytics must report both. For H1a on validation the two definitions agree to the third decimal
   (0.114 % vs 0.115 %), so the H1 Gate C E2 verdict is unaffected.

### 12.5 Pre-flight result (7.4) — to be filled in at freeze time

_Not yet run: requires the H2 engine (section 13). The freeze checklist refuses a freeze with this
subsection empty._

---

## 13. Engineering prerequisites and the freeze checklist

Nothing below changes H1 behaviour: `config/risk/phase1.yaml`, `docs/HYPOTHESIS.md`,
`config/preregistration.json` and every H1 artifact hash stay byte-identical, and the H1 tests
keep passing unchanged. Task numbers continue the plan's E-series.

| Task | Change | Done when |
|---|---|---|
| **E-33 resumable halt** | `cts/config/loader.py`: two *optional* limit keys `drawdown_halt_cooldown_hours` (int ≥ 1) and `drawdown_stop_pct` (> `drawdown_halt_pct`), absent ⇒ H1 semantics; `cts/risk/policy.py` exposes them; `cts/risk/engine.py` implements 7.2 (reference peak, `halt_until`, resume with peak reset, all-time peak, `STOPPED`, audit lines for halt/resume/stop, `state_dict`/`load_state` round-trip); the harness's `risk_flatten` path unchanged | tests: halt → cooldown rejects opening intents and passes reduce-only → resume at the first close ≥ `halt_until` with the peak reset → a second halt needs a fresh 15 %; stop at 25 % from the all-time peak with no resume; `phase1.yaml` behaviour identical to before (existing halt tests untouched); determinism and state round-trip; H1 artifact replay unchanged |
| **E-34 H2 configuration** | `config/risk/h2.yaml` (7.1–7.3 values, every key explicit) and `config/strategies/bos_choch_h2.yaml` (unit 200); the campaign takes the unit from the hypothesis document's `unit_notional_usd` and overrides every run's `params.unit_notional_usd`, baselines included | a test asserts the YAML values equal the 8.1 `h2` block and that `unit_notional_usd` appears in exactly one place per run config |
| **E-35 second pre-registration record** | `config/preregistration_h2.json` (same schema as H1's); `bootstrap_registry` imports every `config/preregistration*.json`; `trial_ceiling_for` resolves the ceiling from the document that governs the family; `--hypothesis` / `--hypothesis-id` consistency enforced (a run under `H2` must cite the H2 document) | registry tests for two families; H1's record and hash untouched |
| **E-36 H1 trials restored into the registry** | the Stage 4 registry (`state/trials.db` of the deleted worktree) is gone; the 37 H1 validation-reading trials exist only in `docs/decisions/gate_c_evidence/registry_export.json`. Commit `config/registered_trials_h1.json` built from that export and import it at bootstrap like `config/historical_trials.json`, so that `count_all()` is 37 before the first H2 run | a test asserts the import yields 37 validation-reading H1 trials with the exported hashes; R1 reads `count_all()` |
| **E-37 evaluation rules R1–R3 and E2** | `cts/research/experiments.py`: `N` from `count_all()`, `V` from full-window trials across families (window read from the trial notes), plateau on train, campaign order of 8.1, expectancy as ratio of sums (`cts/analytics/metrics.py` reports both); variant labels from the document (`H2a`/`H2b`) | the gate-input JSON records `n_trials_scope`, `variance_scope`, the trials used for `V`, and both expectancies |
| **E-38 family-aware test lock** | `check_test_unlock(hypothesis_path, record_path)` parameterised by the governing family; the program-wide single-opening rule enforced by a committed `config/test_split_opened.json` written at the first opening and refused thereafter | tests: unlock with H2's document and record; refused after the marker exists |
| **E-39 regime classifier (plan E-12b)** | the H1 §4 definitions, unchanged, as `RegimeDetector`; required before E5 | the E-12b tests of the plan (causality, hysteresis, dwell, warm-up) green |
| **E-40 documentation** | `docs/BACKTEST_PROTOCOL.md` and `docs/RISK_POLICY.md` gain H2 sections (resume semantics, R1–R3, the reversal-resizing fact of 12.4); `docs/HYPOTHESIS_H2_ERRATA.md` created empty; README research section updated | docs reviewed against the code as in plan I |
| **E-41 pre-flight and freeze** | run 7.4 on the train split; fill 12.5; set `registered_utc`; record the SHA-256 in `config/preregistration_h2.json`; import into the registry; tag `h2-frozen` | the checklist below is green |

**Freeze checklist (all true before the first validation-reading H2 trial):**

1. E-33 … E-40 merged to `main`; CI green; H1 tests unchanged and green.
2. `count_all()` on a fresh registry equals 37 and every row with `hypothesis_id = H2` has
   `reads_validation = 0` (the eight calibration runs of section 12, imported with their hashes,
   plus the pre-flight runs).
3. Section 12.5 filled from the pre-flight; the unit in 7.1, 8.1 and `config/risk/h2.yaml` agree.
4. `load_thresholds(docs/HYPOTHESIS_H2.md, require_match=True)` passes (identical thresholds).
5. `registered_utc` set; SHA-256 of the committed file recorded in `config/preregistration_h2.json`
   with the commit; tag `h2-frozen`; after this point sections 1–12 are never edited.
6. The user has read section 0 and section 12 and has decided, in writing in
   `docs/decisions/h2_freeze.md`, to spend validation trials on H2 despite the prior stated there.
