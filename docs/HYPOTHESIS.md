# Pre-registration — hypothesis family H1 (BOS/CHoCH market structure on BTCUSDT perpetuals)

**Status: PRE-REGISTERED AND FROZEN.** Registered 2026-10-15 (UTC), before any bar of the
validation or test split had been loaded by any strategy, feature, regime label or statistic
(plan task E-22). The SHA-256 of this file is recorded in `config/preregistration.json` and,
once the trial registry exists (E-18), in the registry; the test-split unlock (E-10) and the
acceptance gate (E-20) check against it.

**Change control.** Sections 1–11 are never edited after registration. A correction, a new
threshold, a new parameter, a new timeframe, a new regime definition or a new selection rule is
a *new hypothesis family* with its own document (`docs/HYPOTHESIS_<family>.md`), its own hash
and its own trial count; this file stays as the record of what was promised for H1. Thresholds
may never be loosened for H1 (plan G.6); a family that cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), E-12b (regimes), G.3 (splits and the test-set rule),
G.5 (statistics), G.6 (thresholds), J (kill experiments and trial budget).

---

## 1. Hypothesis family, instrument, data

| Item | Pre-registered value |
|---|---|
| Family id | `H1` |
| Instrument | Binance USDⓈ-M perpetual future `BTCUSDT` (linear, USDT-margined, contract multiplier 1) |
| Decision data | 1h klines (`futures/um`, Binance Vision bulk data, checksummed) |
| Funding data | `fundingRate` dataset: settlement instants (`calc_time`) and rates read from the data; the schedule is never assumed |
| Mark data | 1h `markPriceKlines`: funding notional and the liquidation check use the mark close of the settlement bar; bars without a mark kline fall back to the kline close and are flagged `mark_missing` |
| Structure engine | `simulator/engine.py` at Pine parity (E-03a, E-04, E-05a), `max_swings = 200` |
| Sizing | fixed unit notional 1,000 USD per position; one net position per symbol; no pyramiding; no compounding; leverage ≤ 1× by construction; initial equity (allocated capital) 2,000 USD |
| Costs (base, 1×) | taker fee 0.04 % per fill (maker 0.02 %, unused in Phase 1); slippage 2 bp per fill (buy at `open × (1 + s)`, sell at `open × (1 − s)`); funding at every settlement for the position open at that instant (`payment = signed_notional × rate`, long pays when rate > 0). The cost multiplier scales fee and slippage, not funding. The base fee is configuration to be verified against the exchange before Gate C; a correction re-runs the family, it never changes the ratios in section 8 |
| Fill model | market orders only; decision at the close of bar *t*, fill at the open of bar *t+1*; fill price must lie within bar *t+1*'s `[low, high]` |

**Null hypothesis H0.** Net of fees, slippage and funding, the structure rule has no edge on
BTCUSDT 1h: its Sharpe ratio is not distinguishable from zero, and it does not exceed a plain
Donchian breakout or passive long exposure.

### 1.1 H1a — `leg_following`

Target position is a function of the structure leg state of the engine:

| Leg state after the bar close | Target direction |
|---|---|
| `LEG_AFTER_BOS_PLUS`, `LEG_AFTER_CHOCH_PLUS` | long (+1 unit) |
| `LEG_AFTER_BOS_MINUS`, `LEG_AFTER_CHOCH_MINUS` | short (−1 unit) |
| `LEG_NONE` | flat (0) |

### 1.2 H1b — `bos_entry_choch_exit`

Target direction changes only on these events; every other bar keeps the current target:

| Event at bar close | Target direction afterwards |
|---|---|
| `BOS+` | long |
| `CHoCH-` | flat |
| `BOS-` | short |
| `CHoCH+` | flat |

Flat is a first-class state. Neither variant reads zones or `ZONE_VIOLATED` events (zone
ablations are Gate D work, E8). Strength is always 1.0. A target of `long` while short (or the
reverse) is a reversal: one closing fill and one opening fill, in that order, both at the next
bar open.

### 1.3 Closed-trade definition (used by every count in this document)

A trade opens when the position goes from 0 to non-zero and closes when it returns to 0. A
reversal closes one trade and opens the next. "Closed trades in the validation split" counts
closing fills whose fill time lies inside the validation split.

---

## 2. Parameters: primary configuration and the exact grid

**Primary configuration (the only configuration whose result decides the hypothesis):** the
Pine defaults `left_bars = 3, right_bars = 3, min_bars = 5, max_swings = 200`.

**Plateau grid (fragility analysis only, E6).** The full Cartesian product
`left_bars ∈ {2, 3, 4} × right_bars ∈ {2, 3, 4} × min_bars ∈ {3, 5, 7}`, 27 points, each run
once per variant and each registered as a trial. Written out as `(left, right, min_bars)`:

| `left_bars` | grid points |
|---|---|
| 2 | (2,2,3) (2,2,5) (2,2,7) (2,3,3) (2,3,5) (2,3,7) (2,4,3) (2,4,5) (2,4,7) |
| 3 | (3,2,3) (3,2,5) (3,2,7) (3,3,3) **(3,3,5)** (3,3,7) (3,4,3) (3,4,5) (3,4,7) |
| 4 | (4,2,3) (4,2,5) (4,2,7) (4,3,3) (4,3,5) (4,3,7) (4,4,3) (4,4,5) (4,4,7) |

`max_swings` stays 200 at every grid point. **The grid is never used to choose a
configuration.** Moving to a grid point because it looked better is a selection, is not allowed
inside H1, and would require a new family with PBO applied to the selection (plan G.4, J E6).

---

## 3. Timeframe rule

- The single decision timeframe is **1h**.
- Pre-registered alternatives: **4h** and **15m**. They may be attempted only if E1 fails at 1h
  (fewer than 100 closed trades on the validation split for the variant in question), each at
  most once per variant, in the order 4h then 15m, with the primary configuration only.
- Every alternative attempted counts as one trial for that variant (at most 4 trials in total).
  If a variant moves to another timeframe, every later experiment for that variant runs at that
  timeframe and the plateau grid is run there (still 27 trials for that variant).
- No other timeframe is permitted in H1. Bar counts in sections 4 and 5 are stated for 1h and
  are rescaled by the interval ratio (24 bars per day at 1h, 6 at 4h, 96 at 15m); the
  day-denominated definitions are the pre-registered quantities.

---

## 4. Regime definitions (E-12b, pre-registered, not tuned)

Exactly five regimes plus `UNKNOWN`: `BULL_HIGH_VOL`, `BULL_LOW_VOL`, `BEAR_HIGH_VOL`,
`BEAR_LOW_VOL`, `SIDEWAYS`. Every quantity below is computed at the close of bar *t* from bars
≤ *t* only (filtered, never smoothed, never recomputed with later data).

| Component | Definition |
|---|---|
| Trend ratio | `r_t = SMA_50(close) / SMA_200(close)` over the 50 and 200 most recent 1h bars, inclusive of *t* |
| Trend label | `BULL` if `r_t > 1.05`; `BEAR` if `r_t < 0.95`; `SIDEWAYS` if `0.95 ≤ r_t ≤ 1.05` |
| Realized volatility | `RV30_t` = sample standard deviation of the 720 most recent hourly log returns of close (30 days) × √8760 |
| Volatility percentile | fraction of the 2,160 most recent `RV30` values (90 days, inclusive of *t*) that are ≤ `RV30_t` |
| Volatility label | `HIGH_VOL` if the percentile ≥ 0.50; `LOW_VOL` otherwise |
| Combination | `SIDEWAYS` is volatility-agnostic; otherwise `<trend>_<vol>` |
| Hysteresis | the trend label changes only after the raw label has been on the new side for 2 consecutive bar closes |
| Minimum dwell | a regime label, once assigned, is held for at least 24 bars; a change is applied at the first bar at or after dwell expiry on which the hysteresis-confirmed conditions still call for it |
| Warm-up | `UNKNOWN` until SMA_200, the 720-return RV30 and its 2,160-value history all exist: 2,880 bars of data after the first bar used |
| Gaps | windows count bars actually present; no interpolation and no reset on `gap_before` |

These are conventional long-horizon definitions chosen before any validation run. Any change
is a new family. **Regime-gated variants (section 9 budgets two):** the gate is `no new
exposure while the regime is SIDEWAYS or UNKNOWN`; exits follow the variant's normal rules.
This is the only gating rule allowed in H1 (breakout rules are expected a priori to fail in
chop, plan C.1); it is applied to H1a and/or H1b only if E5 calls for it.

---

## 5. Baselines (five registered trials, same harness, same costs, same split)

| id | Rule (all decisions at a 1h close, fills at the next open) |
|---|---|
| `buy_hold` | long one unit from the first bar of the split to the last; pays funding and fees |
| `flat` | no exposure; zero return by construction (sanity yardstick; its Sharpe is 0) |
| `tsm_12_1_long_short` | at the last 1h close of each UTC calendar month: sign of the return from the close 12 months earlier to the close 1 month earlier (12-1, skipping the latest month); long if > 0, short if < 0, held for the next calendar month |
| `tsm_12_1_long_flat` | as above, but flat instead of short |
| `donchian_20_55` | interpreted here as the Turtle "System 2" pair: enter long on a close above the highest high of the previous 55 days (1,320 bars, excluding the current bar), exit to flat on a close below the lowest low of the previous 20 days (480 bars); mirror for shorts; an opposite entry while in a position is a reversal |

Lookback for indicators, TSM history and the regime warm-up may use bars **before** the split
start (the train split is used as history only; nothing is fitted). Volatility matching to
20 % annualized (plan G.5) is applied ex post to each equity curve for return and drawdown
comparisons; Sharpe is scale-invariant, so Sharpe comparisons use the unscaled series. The
G.5 list also names a volatility-targeted buy-and-hold; it is not one of the five budgeted
baselines, and if it is ever run on the harness it is registered and counted like any trial.

---

## 6. Splits and the test-split rule (G.3, E-10)

Chronological 60/20/20 on BTCUSDT 1h, boundaries in `config/splits.json` (UTC, end-inclusive):

| Split | From | To | Role in H1 |
|---|---|---|---|
| train | 2020-02-01 00:00:00.000 | 2024-01-31 23:59:59.999 | history/lookback only; no parameter is fitted |
| validation | 2024-02-01 00:00:00.000 | 2025-05-31 23:59:59.999 | the **decision** split; every criterion in section 8 is evaluated here |
| test | 2025-06-01 00:00:00.000 | 2026-10-15 23:59:59.999 | confirmation only, opened once |

**Single-opening rule.** The test split is opened **exactly once, for exactly one
configuration, and never again**, after code, parameters, risk limits and this document are
frozen under a git tag. The configuration is chosen by this rule and no other: *the H1 variant
(H1a or H1b, primary configuration, at the timeframe fixed by section 3) with the higher
validation DSR among those that passed every validation criterion of section 8*. If neither
variant passed, the test split is not opened for H1. If the chosen configuration is rejected on
the test split, the test split is not reopened for any fallback: a baseline that becomes the
candidate afterwards is judged on validation, walk-forward and paper trading only, and new
out-of-sample evidence accrues from data after the freeze date. Test thresholds are looser than
validation thresholds and are confirmation, not a second optimization target (section 8).

Mechanics: Stage ≤ 4, the loader refuses any range intersecting the test split unless
`--unlock-test` is passed **and** this file exists; Stage 5, the test partition lives in
`data/silver_test/` and the unlock additionally requires the committed hash of this file to
equal the hash recorded at pre-registration.

---

## 7. Phase 1 risk limits in force during every registered run

The provisional H.3 Phase-1 limits, recorded in `config/risk/phase1.yaml` and hashed into
every trial, are part of the evaluated system and are not tuned per trial: `max_position_notional_usd`
5,000 (5 × unit), `max_order_notional_usd` 1,000, `min_order_notional_usd` 100,
`max_leverage` 1.0, `max_daily_loss_pct` 3.0, `drawdown_halt_pct` 15.0,
`max_funding_rate_abs` 0.003 per settlement, `max_realized_vol_multiple` 3.0,
`stale_bar_intervals` 2. Calibration (H.4) happens after Gate C and its runs are registered
with `purpose = calibration`.

---

## 8. Frozen acceptance thresholds (plan G.6)

All criteria are evaluated on the **validation split, net of costs at 1×**, on hourly simple
returns of the unit-notional equity curve, annualized with 8,760 periods. "Sharpe" in a
threshold means the naive annualized Sharpe ratio; the Lo (2002) autocorrelation-adjusted
Sharpe is reported alongside, and the bootstrap carries the dependence structure (stationary
bootstrap, automatic block length ≥ 2 × settlement interval in bars, cross-checked against
fixed 24- and 168-bar blocks as in E-19).

| # | Criterion | Frozen value |
|---|---|---|
| T1 | Bootstrap 95 % CI for Sharpe, lower bound | > 0 |
| T2 | Deflated Sharpe ratio p-value, using the **full registry count of H1 with no exclusions** | < 0.05 if the final registered count of H1 is ≤ 100; < 0.01 if it is > 100 |
| T3 | PBO (CSCV, S = 16), computed wherever a configuration is *selected* among several (never for the pre-registered-defaults path) | < 0.30 |
| T4 | Closed trades in the validation split | ≥ 100 |
| T5 | Cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×) **and** Sharpe(3×) > 0 |
| T6 | Baseline superiority | net Sharpe above `donchian_20_55` **and** above `buy_hold`; the bootstrap 95 % CI of the Sharpe difference versus `donchian_20_55` excludes 0 |
| T7 | Plateau score (5×5 neighbourhood mean / max over the 27-point grid of the variant) | > 0.8, and no cliff: no drop larger than 30 % of the neighbourhood maximum between adjacent grid points |
| T8 | Regime slices (section 4 labels; bars labelled `UNKNOWN` excluded) | Sharpe ≥ 0 in at least 3 of the 5 regimes, none below −0.5 |
| T9 | Max-drawdown bootstrap 95th percentile | below 25 % of the allocated capital, i.e. below 500 USD on the 2,000 USD / 1,000 USD-unit setup |
| T10 | Inverted-signal sanity (G.2) | the direction-inverted variant's bootstrap 95 % CI for Sharpe must **not** have a lower bound > 0 |
| T11 | Minimum backtest length (Bailey–López de Prado) | ≤ the actual validation length in hours |
| T12 | Walk-forward (Gate D, after Gate C) | SD/mean of window Sharpe < 0.5; corr(window index, Sharpe) > −0.3; ≥ 60 % of windows with positive Sharpe |
| T13 | Test split (opened once, section 6) | net Sharpe > 0 **and** above both passive baselines `buy_hold` and `flat` on the test period |

Kill experiments E0–E7 (plan J) apply these values; where J states a looser kill level than
G.6 both are recorded and both hold: E6 kills at plateau score < 0.6 or any cliff, while
acceptance (T7) needs > 0.8; E2 kills at net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or
per-trade expectancy below the round-trip cost (0.12 % of notional at 1×); E3 kills if funding
consumes more than 50 % of gross PnL or exposure is structurally on the paying side; E4 kills on
T6; E5 kills if the strategy is positive in only one regime and below −0.5 in another; E7 is
T1, T2, T10, T11. E0 (harness sanity: buy-and-hold PnL within 0.01 % of a hand calculation,
funding paid equal to Σ rate × notional) must pass before any strategy result is believed.

Gate C = E0–E7 all passed and `acceptance_gate.py` prints PASS for the primary configuration of
at least one variant.

### 8.1 Machine-readable copy (parsed by `cts/validation/gate.py`, E-20; a test asserts equality with the gate's constants)

```yaml
hypothesis_family: H1
registered_utc: "2026-10-15"
instrument: BTCUSDT
decision_split: validation
decision_timeframe: 1h
alternative_timeframes: [4h, 15m]
primary_params: {left_bars: 3, right_bars: 3, min_bars: 5, max_swings: 200}
grid:
  left_bars: [2, 3, 4]
  right_bars: [2, 3, 4]
  min_bars: [3, 5, 7]
unit_notional_usd: 1000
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
  grid_points_per_variant: 27
  grid_total: 54
  baselines: 5
  timeframe_trials_max: 4
  regime_gated_variants_max: 2
  planned_total: 68
  ceiling: 150
test_split_rule: once_single_configuration_higher_validation_dsr
```

---

## 9. Enumerated trial budget

| Item | Count | Notes |
|---|---:|---|
| E0 harness sanity (`buy_hold` hand-check run) | 1 | registered with `purpose = sanity` |
| H1a and H1b at the primary configuration | 2 | the decision runs |
| Plateau grid, 27 points × 2 variants | 54 | fragility only (E6) |
| Baselines (section 5) | 5 | |
| Alternative timeframes, ≤ 2 per variant | ≤ 4 | only if E1 fails at 1h |
| Regime-gated variants (section 4 rule) | ≤ 2 | only if E5 calls for it |
| **Planned total** | **68** | |
| Cost-sensitivity re-runs at 0.5×, 2×, 3× of the 7 decision/baseline runs | ≤ 21 | `purpose = cost_sensitivity`; registered and counted |
| Post-Gate-C calibration runs (H.4) | as needed | `purpose = calibration`; registered and counted |
| **Hard ceiling for H1, all purposes included** | **150** | |

Every run that reads the validation split is logged in the registry **before** it starts and
increments the H1 count; DSR (T2) uses the full count with no exclusions, and the conditional
rule in T2 is decided by the final count at the time the gate is evaluated. When the ceiling is
reached no further configuration is evaluated under H1; continuing requires a new family and a
new pre-registration. Walk-forward, PBO and ablation runs after Gate C are registered and
counted the same way.

---

## 10. What is deliberately *not* decided here

The base fee level (configuration, verified before Gate C, section 1); the calibrated risk
limits (H.4, after Gate C); whether ETHUSDT is added (only after Gate C and only if its 30-day
rolling correlation with BTCUSDT is not persistently above 0.9); any later family (volatility
overlay, mean reversion, funding carry, cross-sectional, ML), each of which needs its own
pre-registration.

---

## 11. Interpretation of outcomes

A negative result is a valid outcome of H1. If H1 fails and a baseline passes the same gates on
validation, that baseline becomes the primary candidate and inherits the full protocol; its
evaluations are already in the registry, so the trial count stays honest. Stop expanding the
family search once two mechanistically different strategies pass acceptance.
