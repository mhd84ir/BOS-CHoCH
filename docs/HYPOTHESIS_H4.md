# Pre-registration — hypothesis family H4 (cross-sectional price momentum across Binance USDⓈ-M perpetuals)

**Status: DRAFT skeleton (E-52a, 2026-11-04) — NOT FROZEN.** `registered_utc` is **unset** in section 8.1
(`"DRAFT"`); no `config/preregistration_h4.json` exists; no tag; no decision-window run has been made and no bar of the
validation split (2024-02-01 →) or the test split (2025-06-01 →) has been read by any H4 strategy, universe or signal.
This file carries H3's headings (`docs/HYPOTHESIS_H3.md` §0–§13) with one-line placeholders and a **complete
machine-readable block in section 8.1**: the prose of sections 0–13 is written by task E-52b from the burn-in record
of `docs/HYPOTHESIS_H4_calibration/` (E-52a; nothing there is evidence of anything); the freeze is task E-53. The
block binds the tooling now: `cts/validation/families.py` resolves `H4` and `H4-dev` to this file; the draft lock
(`cts/backtest/splits.py::guard_family_may_register`) admits train-only `H4-dev` trials and refuses any validation-
reading H4 trial before the freeze; the ceiling of section 9 (60) binds from the first run; the family-aware campaign
runner (`cts/research/campaign_h3.py`, `scripts/experiments/run_h3_campaign.py --hypothesis-id H4-dev`) takes its
variants, baselines, grid, E3 reading and campaign order from here. Every value of 8.1 is the proposal's a-priori
design (`docs/decisions/h4_proposal.md` §3; items 1–2 of its §7 accepted by the user on 2026-11-03, items 3–7 proceed
as recommended and are confirmed in writing on the freeze sheet before anything is frozen); nothing is tuned on data,
and the burn-in window 2020-02-01 → 2021-01-31 (train data only) is the only data this family has looked at.

**Decisions pending the user (the freeze sheet, `docs/decisions/h4_freeze.md`, to be written by E-53; proposal §7
items 3–7):** the budget shape (two variants, one decision-window grid, ≤ 2 inverted); adopting H3's five baseline
rows and adding the `naive_momentum` twin; σ_target carried over at 5 % with its known mechanical consequence at the
research scale (section 3.2, section 12); what INCONCLUSIVE unlocks (Option A); the primary configuration's principle
(the 21-1 signal, quintile legs, the 20/40 buffer, the grid axes of section 2); the `naive_momentum` convention (E-51
design choice 6: `naive_carry`'s `± 1 / n`, not equal-gross legs).

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds), H.3–H.5 (risk limits, the H.4
calibration procedure, fail-safe behaviour), J (kill experiments), K.1/K.3 (paper trading, operator tiers). Evidence
references: `docs/decisions/h4_proposal.md` (the design this document fixes; §5 the provenance to disclose in section
0), `docs/decisions/gate_c_h3.md` (H3's FAIL, 2026-11-03, and what the decision window has shown), `docs/HYPOTHESIS_H3.md`
(the infrastructure, envelope, costs, windows and restatements this family inherits unchanged), `docs/BACKTEST_PROTOCOL.md`
§5–§7 and §9–§10, `docs/DATA_NOTES.md` §6–§10, section 12 of this document (the burn-in calibration record of
`docs/HYPOTHESIS_H4_calibration/`).

---

## 0. Scope and provenance (read this first)

DRAFT skeleton (E-52a); text written in E-52b (the question, H0, the provenance of proposal §5 — what the decision
window has already shown to H3 and H1 — and the honest prior; `N` = 87 at the draft, rule R1).

---

## 1. Hypothesis family, instruments, data

DRAFT skeleton (E-52a); text written in E-52b.

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

DRAFT skeleton (E-52a); text written in E-52b (H3 §1.1 unchanged: causal daily top-30 by trailing-30-day median quote volume).

### 1.2 The signal (`cts/strategies/momentum.py::trailing_return`, `params.signal`)

DRAFT skeleton (E-52a); text written in E-52b (the 21-1 close-to-close return on the causal daily close series; the decision day never enters the signal; a frozen placeholder day is an observation, `docs/BACKTEST_PROTOCOL.md` §10.1).

### 1.3 The legs — H4a `rank_momentum` and H4b `rank_momentum_buffered` (`params.legs`)

DRAFT skeleton (E-52a); text written in E-52b (long the top quintile, short the bottom; H3a's leg rule on the negated signal; the 20/40 buffer for H4b).

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

DRAFT skeleton (E-52a); text written in E-52b (H3 §1.4 unchanged).

### 1.5 Closed symbol-trade (used by every count in this document)

DRAFT skeleton (E-52a); text written in E-52b (H3 §1.5 unchanged).

---

## 2. Parameters: primary configuration and the exact grid

DRAFT skeleton (E-52a); text written in E-52b (primary `lookback_days 21`, `skip_days 1`, `top_n 30`, quantile 0.20 / exit 0.20 (H4a) 0.40 (H4b); grid `lookback {7, 14, 28} × top_n {20, 30, 40} × quantile {20 %, 30 %}` = 18 per variant, `skip_days` fixed at 1, H4b exit `min(2 × entry, 0.5)`; note for E-52b: the primary lookback 21 is **not** a grid point).

---

## 3. Sizing: the volatility target, the research scale, minimum notionals and rebalance deltas

DRAFT skeleton (E-52a); text written in E-52b.

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

DRAFT skeleton (E-52a); text written in E-52b (H3 §3.1 unchanged).

### 3.2 σ_target = 5 % annualised, carried over from H3 §3.2 (proposal §7 item 5; pending the freeze sheet)

DRAFT skeleton (E-52a); text written in E-52b (state the mechanical consequence measured in section 12: the scale factor near 0.125 and the share of orders skipped as dust at the research scale).

### 3.3 The research scale — 10,000 USD (H3's research setting, carried over)

DRAFT skeleton (E-52a); text written in E-52b.

### 3.4 Rebalance deltas below the minimum: skipped, recorded, and the drift that implies

DRAFT skeleton (E-52a); text written in E-52b.

### 3.5 The capacity ceiling (participation cap, as `docs/BACKTEST_PROTOCOL.md` §4 does for BTC)

DRAFT skeleton (E-52a); text written in E-52b.

---

## 4. Regime definitions

DRAFT skeleton (E-52a); text written in E-52b (H3 §4 unchanged: the BTC classifier, the funding regime, the calendar years).

### 4.1 Market regime: the H1 §4 BTC classifier (E-12b), unchanged

DRAFT skeleton (E-52a); text written in E-52b.

### 4.2 Funding regime (H3 §4.2, unchanged; computed from the run's own decision records by the E-46 analytics)

DRAFT skeleton (E-52a); text written in E-52b (the statistic is the universe median of the funding signal per day, which an H4 run does not record — E-52b states how the funding regime of an H4 run is labelled, or that T8's second family reads it from the `rank_carry`-style signal recomputed by the analytics).

### 4.3 Calendar-year slices (E5)

DRAFT skeleton (E-52a); text written in E-52b.

---

## 5. Baselines (the five H3 baseline rows adopted, plus the `naive_momentum` twin; same harness, same universe rule, same costs, same window, same envelope)

DRAFT skeleton (E-52a); text written in E-52b (proposal §7 item 4: `flat`, `market_ew`, `market_vol_targeted`, `naive_carry`, `btc_buy_hold` adopted from the H3 decision campaign `h3r2-base-*` at every cost level, nothing new read; `naive_momentum` is one new baseline trial at 1× plus three cost re-runs; T6 compares against `market_ew` and `naive_momentum`).

---

## 6. Decision window, burn-in, splits and the test-split rule

DRAFT skeleton (E-52a); text written in E-52b (H3 §6 unchanged: burn-in 2020-02-01 → 2021-01-31 calibration only; decision window 2021-02-01 → 2025-05-31, 37,944 hours, warm-up 8,760 bars; the test split locked; the draft lock in code).

---

## 7. Risk envelope (H3's `config/risk/h3.yaml`, carried over unchanged; proposal §7 item 5)

DRAFT skeleton (E-52a); text written in E-52b (every calibration run of section 12 ran under the complete `h3.yaml`; H3's `h3_dev.yaml` stage does not recur).

### 7.1 Drawdown halt with resume, permanent stop, daily loss (the H2 design, `docs/HYPOTHESIS_H2.md` §7.2)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.2 Per-asset, order, gross and minimum-order limits (in `h3.yaml`)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.3 Net-exposure drift cap (E-45)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.4 Correlated-exposure factor (E-45)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.5 Liquidity cap per order (E-45)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.6 The delisting rule (E-43's forced close; the E-45 delisting window; renames)

DRAFT skeleton (E-52a); text written in E-52b.

### 7.7 What the calibration runs actually ran under

DRAFT skeleton (E-52a); text written in E-52b (`config/risk/h3.yaml` for every run; the envelope's actions counted in section 12).

---

## 8. Frozen acceptance thresholds, kill experiments and registered diagnostics (plan G.6, J)

DRAFT skeleton (E-52a); text written in E-52b (T1–T13 and the restatements of T4, T6, T8, T9 exactly H3's with T6's baselines `market_ew` and `naive_momentum`; **E3 under H1's reading** — funding paid > 50 % of gross PnL, or structurally paying: net paid > 0 and paying at ≥ 50 % of the in-position settlements — not H3's "net funding received > 0", which does not apply to a book that does not claim to collect carry; E8 and E9 as H3's).

### What these thresholds can and cannot detect on this window (power statement, a priori; `N` = 87 at the draft, > 100 at every gate evaluation that follows a grid)

DRAFT skeleton (E-52a); text written in E-52b (proposal §1 item 2: T2 at 0.01 needs a net Sharpe of about 2.4–2.75; the realistic positive outcome is INCONCLUSIVE with T1 passing).

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate refuses this family if any H1 criterion or kill level is looser; a test asserts the strategy YAMLs equal `primary_params` and `config/risk/h3.yaml` equals `h4.envelope`)

```yaml
hypothesis_family: H4
registered_utc: "DRAFT"
instrument: Binance USDT-margined perpetuals, causal daily top-30 by trailing-30-day median quote volume (section 1.1; H3's universe unchanged)
decision_split: train+validation
decision_window: {start: "2021-02-01T00:00:00.000Z", end: "2025-05-31T23:59:59.999Z", hours: 37944, days: 1581}
burn_in_window: {start: "2020-02-01T00:00:00.000Z", end: "2021-01-31T23:59:59.999Z", role: calibration_only, warmup_bars: 2400}
decision_timeframe: 1h
decision_frequency: daily
alternative_timeframes: []
primary_params:
  decision_hour_utc: 0
  signal_lookback_days: 21
  signal_skip_days: 1
  universe_top_n: 30
  universe_trailing_days: 30
  universe_min_history_days: 60
  universe_min_window_obs: 20
  entry_quantile: 0.2
  exit_quantile_h4a: 0.2
  exit_quantile_h4b: 0.4
  gross_fraction: 1.0
  sigma_target_annual: 0.05
  vol_lookback_days: 30
  warmup_gross_fraction: 0
  annualisation_days: 365
  min_notional_default_usd: 5
grid:
  lookback_days: [7, 14, 28]
  universe_top_n: [20, 30, 40]
  leg_quantile_pct: [20, 30]
grid_fixed: {signal_skip_days: 1, h4b_exit_quantile: min_2x_entry_0.5, primary_lookback_is_a_grid_point: false}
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
  baseline_superiority: [market_ew, naive_momentum]
  sharpe_difference_ci_excludes_zero_vs: naive_momentum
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
    statistic: universe_median_signal_per_day
    trailing_days: 365
    min_observations: 250
    labels: [HIGH_FUNDING, LOW_FUNDING]
  calendar_years: [2021, 2022, 2023, 2024, 2025]
trial_budget:
  e0_sanity: 0
  variants_at_defaults: 2
  baselines: 1
  baselines_adopted: 5
  cost_sensitivity_reruns_max: 9
  cost_sensitivity_reruns_detail: {decision_runs: 6, naive_momentum: 3, adopted_baselines: 0}
  inverted_signal_max: 2
  regime_gated_variants_max: 0
  timeframe_trials_max: 0
  grid_points_per_variant: 18
  grid_total: 36
  grid_split: burn_in_then_decision_window
  grid_decision_window_variants_first: 1
  grid_decision_window_variants_max: 1
  planned_total: 12
  planned_total_with_one_grid: 30
  maximum: 32
  ceiling: 60
  count_all_at_draft: 87
  n_at_gate: {without_grid: 99, with_one_grid: 117, maximum: 119}
  t2_threshold_at_gate: 0.01
test_split_rule: once_single_configuration_higher_validation_dsr
h4:
  strategies: {h4a: rank_momentum, h4b: rank_momentum_buffered}
  config_files:
    h4a: config/strategies/rank_momentum.yaml
    h4b: config/strategies/rank_momentum_buffered.yaml
    baselines: [config/strategies/flat.yaml, config/strategies/market_ew.yaml, config/strategies/market_vol_targeted.yaml, config/strategies/naive_carry.yaml, config/strategies/btc_buy_hold.yaml, config/strategies/naive_momentum.yaml]
    execution: config/execution/h3_research.yaml
    risk: config/risk/h3.yaml
  execution_flags: {exchange_step_sizes: true}
  universe: {rule: causal_daily_top_n, measure: trailing_30d_median_daily_quote_volume_as_of_d_minus_1, kinds: [perpetual], tie_rule: symbol_name, source: docs/HYPOTHESIS_H3.md_section_1.1_unchanged}
  signal: {definition: close_to_close_return_over_lookback_completed_days_ending_skip_days_before_decision_day, formula: "C(d - 1 - skip) / C(d - 1 - skip - lookback) - 1", lookback_days: 21, skip_days: 1, series: causal_daily_close_of_each_completed_utc_day, missing_day: not_ranked_recorded_no_signal, decision_day_in_signal: never, placeholder_day: observation_of_the_frozen_close}
  legs: {leg_size: floor_q_times_ranked_n, weights: dollar_neutral_half_over_leg_size, long_leg: top_quantile_highest_return, short_leg: bottom_quantile_lowest_return, rule: rank_carry_on_the_negated_signal, both_empty_when_either_empty: true, h4b_membership: strategy_state}
  sizing: {gross_target: equity_x_gross_fraction_x_min_1_sigma_target_over_sigma_hat, sigma_hat: unit_gross_basket_returns_between_decisions, warmup_rule: no_exposure, rebalance_threshold_usd: max_exchange_minimum_10, min_notional_source: config/symbol_universe.csv}
  sigma_target: {value: 0.05, source: carried_over_from_docs/HYPOTHESIS_H3.md_section_3.2, status: proposal_section_7_item_5_pending_freeze_sheet}
  research_scale_usd: {value: 10000, status: carried_over_from_h3_decided_by_user_2026-10-28, kind: research_setting_not_capital_allocation}
  baseline_sizing: {market_ew: full_gross_no_vol_target, market_vol_targeted: vol_target_0.05, naive_carry: vol_target_0.05, naive_momentum: vol_target_0.05, btc_buy_hold: fixed_fraction_0.10, flat: none}
  baselines_adopted:
    from_family: H3
    record: config/registered_trials_h3_decision_2026-11-03.json
    trial_prefix: h3r2-base
    strategies: [flat, market_ew, market_vol_targeted, naive_carry, btc_buy_hold]
    cost_multipliers: [0.5, 1.0, 2.0, 3.0]
    mechanism: run_h3_campaign.py_adopt_label_equals_trial_id
    new_reads: 0
  baselines_new: {naive_momentum: {trials: 4, cost_multipliers: [1.0, 0.5, 2.0, 3.0], convention: naive_carry_plus_minus_one_over_n_not_dollar_neutral}}
  t6_comparison_set: [market_ew, naive_momentum]
  diagnostic_ci_baseline: market_ew
  e0_hand_check_baseline: btc_buy_hold
  envelope_source: {file: config/risk/h3.yaml, carried_over_from: H3, status: proposal_section_7_item_5_pending_freeze_sheet, dev_stage: none}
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
  e3_reading:
    reading: h1
    rule_a: funding_paid_share_of_gross_pnl_gt_e3_funding_share_of_gross_pnl_max
    rule_b: net_funding_paid_gt_0_and_paying_at_ge_e3_paying_settlement_share_min_of_in_position_settlements
    h3_restatement_applies: false
    reason: a_momentum_book_does_not_claim_to_collect_carry
  decomposition: {reference: docs/decisions/status_audit_2026-10-23_evidence/attribution.py, implementation: cts/analytics/h3.py, ties_to_metrics: cent}
  evaluation_rules:
    dsr_trial_count_scope: all_families_validation_reading
    dsr_variance_scope: full_decision_window_trials_all_families
    dsr_variance_fallback: all_validation_reading_trials_with_sharpe_never_a_pass
    expectancy_definition: ratio_of_sums
    e3_reading: h1
    campaign_order: [E0, decision_runs, E2, E1, E3, E8, E9, baselines, cost_reruns, E4, E5, grid_burn_in, grid_decision_window_one_variant, E6, inverted, E7, gate]
  decisions_pending_user:
    record: docs/decisions/h4_freeze.md
    status: pending
    accepted_2026-11-03: {spend_validation_reading_trials_on_a_fourth_family: proposal_7_1, family: proposal_7_2_cross_sectional_momentum}
    pending: {budget_shape: proposal_7_3, adopt_h3_baselines_and_add_twin: proposal_7_4, sigma_target: proposal_7_5, inconclusive_unlock: proposal_7_6_option_a, primary_configuration_principle: proposal_7_7, naive_momentum_convention: e51_design_choice_6}
  warmup_bars: {decision_window_runs: 8760, calibration_runs: 2400}
```

---

## 9. Enumerated trial budget and campaign order

DRAFT skeleton (E-52a); text written in E-52b (the table of 8.1 `trial_budget`: 2 decision runs, the twin at 1× + 3 cost re-runs, 6 cost re-runs of the decision runs, the 18-point decision-window grid of one variant, ≤ 2 inverted = 32 at most; `N` starts at **87** and crosses 100 inside any campaign that includes the grid, so **T2 is evaluated at 0.01** at the gate; ceiling 60; campaign order E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines (adopted) and cost re-runs → E4 → E5 → the burn-in grid (E6 kill only) → the decision-window grid of one variant → E6/T7 → inverted → E7 → the gate).

---

## 10. What is deliberately *not* decided here

DRAFT skeleton (E-52a); text written in E-52b.

---

## 11. Interpretation of outcomes

DRAFT skeleton (E-52a); text written in E-52b (Option A carried over from H3 §11 as recommended, proposal §7 item 6; confirmed on the freeze sheet).

---

## 12. Calibration record (burn-in only; written before the freeze; part of the frozen text)

DRAFT skeleton (E-52a); text written in E-52b from `docs/HYPOTHESIS_H4_calibration/` (`run_calibration.sh`, `summary_table.py`, `outputs_e52.txt`, `campaign_e52.txt`, `registry_rows_e52.json`, `registry_rows_e52_campaign.json`); **no number there is evidence of anything** — six months of train data, standard error about 1.4 on an annualised Sharpe.

### 12.1 The eleven runs (`summary_table.py`)

DRAFT skeleton (E-52a); text written in E-52b (2020-08-01 → 2021-01-31, warm-up 2,400, `config/risk/h3.yaml` for every run: `rank_momentum` at 1×, 2×, σ 3 %, σ 8 %; `rank_momentum_buffered` at 1×, 2×; `naive_momentum`, `market_ew`, `market_vol_targeted`, `naive_carry`, `btc_buy_hold` at 1×).

### 12.2 What the primary runs show (`cts/analytics/h3.py`; the burn-in mechanics cited in sections 1–8)

DRAFT skeleton (E-52a); text written in E-52b (leg sizes, `no_signal` counts, turnover, the scale factor and the dust skips at σ 5 %, the funding paid and received, E0's identity).

### 12.3 The envelope pre-flight (section 7; every run under the complete `config/risk/h3.yaml`)

DRAFT skeleton (E-52a); text written in E-52b (every action of a 7.1–7.6 limit counted on the primary runs).

### 12.4 The a-priori numbers (`N` = 87; `docs/HYPOTHESIS_H3_calibration/power_dsr_h3.py` at H4's counts)

DRAFT skeleton (E-52a); text written in E-52b.

### 12.5 Facts found during calibration (recorded for the freeze)

DRAFT skeleton (E-52a); text written in E-52b (σ_target and the dust skips first).

---

## 13. Engineering prerequisites and the freeze checklist

DRAFT skeleton (E-52a); text written in E-52b (E-51 strategies merged; E-52a this skeleton, the family-aware runner, the burn-in record; E-52b the prose; E-53 the freeze sheet, `registered_utc`, `config/preregistration_h4.json`, the import of the `H4-dev` rows, the tag).
