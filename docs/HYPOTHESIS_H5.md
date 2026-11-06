# Pre-registration — hypothesis family H5 (time-series momentum per symbol across Binance USDⓈ-M perpetuals)

**Status: DRAFT (E-55, 2026-11-06).** `registered_utc` is unset in section 8.1; nothing here is frozen; no `config/preregistration_h5.json` exists; no decision-window run has been made. DRAFT skeleton (E-55): the prose of sections 0-13 is written from the calibration record of `docs/HYPOTHESIS_H5_calibration/`; the section 8.1 block is complete and is what the runner and the gate read.

---

## 0. Scope and provenance (read this first)

DRAFT skeleton (E-55).

---

## 1. Hypothesis family, instruments, data

DRAFT skeleton (E-55).

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

DRAFT skeleton (E-55).

### 1.2 The signal and the per-name volatility (`cts/strategies/momentum.py::MomentumSignal`, `cts/strategies/tsm.py::RealisedVolatility`)

DRAFT skeleton (E-55).

### 1.3 The directional book — H5a `tsm_vol_scaled` and H5b `tsm_vol_scaled_banded` (`params.signal`, `params.volatility`, `params.band`)

DRAFT skeleton (E-55).

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

DRAFT skeleton (E-55).

### 1.5 Closed symbol-trade and the full-book day (used by every count in this document)

DRAFT skeleton (E-55).

---

## 2. Parameters: primary configuration and the exact grid

DRAFT skeleton (E-55).

---

## 3. Sizing: the volatility target, the research scale, minimum notionals and rebalance deltas

DRAFT skeleton (E-55).

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

DRAFT skeleton (E-55).

### 3.2 σ_target = 5 % annualised, carried over from H3 §3.2 (decided by the user on 2026-11-06)

DRAFT skeleton (E-55).

### 3.3 The research scale — 100,000 USD (decided by the user on 2026-11-06)

DRAFT skeleton (E-55).

### 3.4 Rebalance deltas below the minimum: skipped, recorded, and the drift that implies

DRAFT skeleton (E-55).

### 3.5 The capacity ceiling (participation cap, measured at this scale on the whole burn-in)

DRAFT skeleton (E-55).

---

## 4. Regime definitions

DRAFT skeleton (E-55).

### 4.1 Market regime: the H1 §4 BTC classifier (E-12b), unchanged

DRAFT skeleton (E-55).

### 4.2 Funding regime (H3 §4.2, unchanged in definition; computed from `funding_per_day` as for H4)

DRAFT skeleton (E-55).

### 4.3 Calendar-year slices (E5)

DRAFT skeleton (E-55).

---

## 5. Baselines (three, all run at the H5 scale; nothing adopted; same harness, same universe rule, same costs, same window, same envelope)

DRAFT skeleton (E-55).

---

## 6. Decision window, burn-in, splits and the test-split rule

DRAFT skeleton (E-55).

---

## 7. Risk envelope (`config/risk/h5.yaml`: H3's file with the two USD caps at 15 % of the research scale)

DRAFT skeleton (E-55).

### 7.1 Drawdown halt with resume, permanent stop, daily loss (the H2 design, `docs/HYPOTHESIS_H2.md` §7.2)

DRAFT skeleton (E-55).

### 7.2 Per-asset, order, gross and minimum-order limits (in `h5.yaml`)

DRAFT skeleton (E-55).

### 7.3 Net-exposure drift cap (E-45): hedged books only, not applied to H5's books

DRAFT skeleton (E-55).

### 7.4 Correlated-exposure factor (E-45): hedged books only, recorded and not applied to H5's books

DRAFT skeleton (E-55).

### 7.5 Liquidity cap per order (E-45)

DRAFT skeleton (E-55).

### 7.6 The delisting rule (E-43's forced close; the E-45 delisting window; renames)

DRAFT skeleton (E-55).

### 7.7 What the calibration runs actually ran under

DRAFT skeleton (E-55).

---

## 8. Frozen acceptance thresholds, kill experiments and registered diagnostics (plan G.6, J)

DRAFT skeleton (E-55).

### What these thresholds can and cannot detect on this window (power statement, a priori; `N` = 88 at the draft, > 100 at every gate evaluation that can end in anything but a kill)

DRAFT skeleton (E-55).

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate refuses this family if any H1 criterion or kill level is looser; a test asserts the strategy YAMLs equal `primary_params` and `config/risk/h5.yaml` equals `h5.envelope`)

```yaml
hypothesis_family: H5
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
  volatility_lookback_days: 30
  volatility_annualisation_days: 365
  band_z_h5b: 0.5
  universe_top_n: 30
  universe_trailing_days: 30
  universe_min_history_days: 60
  universe_min_window_obs: 20
  gross_fraction: 1.0
  sigma_target_annual: 0.05
  vol_lookback_days: 30
  warmup_gross_fraction: 0
  annualisation_days: 365
  min_notional_default_usd: 5
grid:
  lookback_days: [7, 14, 28]
  universe_top_n: [20, 30, 40]
  volatility_lookback_days: [30, 60]
grid_fixed: {signal_skip_days: 1, band_z_h5b: 0.5, basket_vol_lookback_days: 30, primary_lookback_is_a_grid_point: false}
unit_notional_usd: null
initial_equity_usd: 100000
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
  baseline_superiority: [market_vol_targeted, naive_tsm]
  sharpe_difference_ci_excludes_zero_vs: naive_tsm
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
  test_split_above_baselines: [market_vol_targeted, flat]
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
  calendar_years: [2021, 2022, 2023, 2024, 2025]
trial_budget:
  e0_sanity: 0
  variants_at_defaults: 2
  baselines: 3
  baselines_adopted: 0
  cost_sensitivity_reruns_max: 15
  cost_sensitivity_reruns_detail: {decision_runs: 6, baselines: 9, adopted_baselines: 0}
  inverted_signal_max: 2
  regime_gated_variants_max: 0
  timeframe_trials_max: 0
  grid_points_per_variant: 18
  grid_total: 36
  grid_split: burn_in_then_decision_window
  grid_decision_window_variants_first: 1
  grid_decision_window_variants_max: 1
  planned_total: 20
  planned_total_with_one_grid: 38
  maximum: 40
  one_variant_maximum: 35
  ceiling: 60
  count_all_at_draft: 88
  n_at_gate: {after_the_two_decision_runs: 90, without_grid: 108, with_one_grid: 126, maximum: 128, one_variant_maximum: 123}
  t2_threshold_at_gate: 0.01
test_split_rule: once_single_configuration_higher_validation_dsr
h5:
  strategies: {h5a: tsm_vol_scaled, h5b: tsm_vol_scaled_banded}
  config_files:
    h5a: config/strategies/tsm_vol_scaled.yaml
    h5b: config/strategies/tsm_vol_scaled_banded.yaml
    baselines: [config/strategies/btc_buy_hold.yaml, config/strategies/market_vol_targeted.yaml, config/strategies/naive_tsm.yaml]
    execution: config/execution/h5_research.yaml
    risk: config/risk/h5.yaml
  execution_flags: {exchange_step_sizes: true}
  universe: {rule: causal_daily_top_n, measure: trailing_30d_median_daily_quote_volume_as_of_d_minus_1, kinds: [perpetual], tie_rule: symbol_name, source: docs/HYPOTHESIS_H3.md_section_1.1_unchanged}
  signal: {definition: close_to_close_return_over_lookback_completed_days_ending_skip_days_before_decision_day, formula: "C(d - 1 - skip) / C(d - 1 - skip - lookback) - 1", lookback_days: 21, skip_days: 1, series: causal_daily_close_of_each_completed_utc_day, missing_day: no_signal_recorded, zero_return: no_signal, decision_day_in_signal: never, placeholder_day: observation_of_the_frozen_close, source: docs/HYPOTHESIS_H4.md_section_1.2_unchanged}
  volatility: {definition: sample_sd_of_daily_close_to_close_returns_times_sqrt_annualisation, lookback_days: 30, closes_read: 31, last_day_read: d_minus_1, annualisation_days: 365, missing_day: no_volatility_recorded, zero_variance: no_volatility_recorded, decision_day_in_estimator: never, placeholder_day: observation_of_the_frozen_close}
  weights: {rule: sign_of_return_over_volatility_normalised_to_unit_gross, every_held_name_on_one_side: true, hedged_book: false, net_exposure: free}
  band: {variant: h5b, statistic: "z = r / (volatility x sqrt(lookback / annualisation))", long_while: z_ge_0.5, short_while: z_le_minus_0.5, else: flat_recorded_banded, hysteresis: none, state: none}
  full_book_rule: {declaration: all_signalled, t4_counts_a_day_when: [all_signalled, universe_at_top_n, basket_estimator_warm], implementation: cts/analytics/decomposition.py}
  sizing: {gross_target: equity_x_gross_fraction_x_min_1_sigma_target_over_sigma_hat, sigma_hat: unit_gross_basket_returns_between_decisions, warmup_rule: no_exposure, rebalance_threshold_usd: max_exchange_minimum_10, min_notional_source: config/symbol_universe.csv}
  sigma_target: {value: 0.05, source: carried_over_from_docs/HYPOTHESIS_H3.md_section_3.2, status: decided_by_user_2026-11-06}
  research_scale_usd: {value: 100000, status: decided_by_user_2026-11-06, kind: research_setting_not_capital_allocation}
  baseline_sizing: {btc_buy_hold: fixed_fraction_0.10, market_vol_targeted: vol_target_0.05, naive_tsm: vol_target_0.05}
  baselines_new:
    btc_buy_hold: {trials: 4, cost_multipliers: [1.0, 0.5, 2.0, 3.0], role: e0_hand_check_and_concentrated_single_name_reference}
    market_vol_targeted: {trials: 4, cost_multipliers: [1.0, 0.5, 2.0, 3.0], role: comparable_risk_passive_exposure_t6_and_diagnostic_ci}
    naive_tsm: {trials: 4, cost_multipliers: [1.0, 0.5, 2.0, 3.0], role: mechanistic_twin_t6_difference_ci, convention: naive_carry_plus_minus_one_over_n_not_dollar_neutral}
  baselines_adopted_from_other_families: none
  t6_comparison_set: [market_vol_targeted, naive_tsm]
  diagnostic_ci_baseline: market_vol_targeted
  e0_hand_check_baseline: btc_buy_hold
  envelope_source: {file: config/risk/h5.yaml, derived_from: config/risk/h3.yaml, differs_in: [max_position_notional_usd, max_order_notional_usd], status: decided_by_user_2026-11-06, dev_stage: none}
  envelope:
    max_position_notional_usd: 15000
    max_order_notional_usd: 15000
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
    reason: a_trend_book_does_not_claim_to_collect_carry_and_pays_it_on_both_sides_by_construction
  decomposition: {reference: docs/decisions/status_audit_2026-10-23_evidence/attribution.py, implementation: cts/analytics/h3.py, ties_to_metrics: cent}
  evaluation_rules:
    dsr_trial_count_scope: all_families_validation_reading
    dsr_variance_scope: full_decision_window_trials_all_families
    dsr_variance_fallback: all_validation_reading_trials_with_sharpe_never_a_pass
    expectancy_definition: ratio_of_sums
    e3_reading: h1
    campaign_order: [E0, decision_runs, E2, E1, E3, E8, E9, baselines, cost_reruns, E4, E5, grid_burn_in, grid_decision_window_one_variant, E6, inverted, E7, gate]
  decisions_pending_user:
    record: docs/decisions/h5_freeze.md
    status: pending
    accepted_2026-11-06: {spend_validation_reading_trials_on_a_fifth_family: proposal_7_1, family: proposal_7_2_time_series_momentum_per_symbol, budget_shape: proposal_7_3_two_variants, research_scale_and_envelope: proposal_7_4_100000_h5_yaml, baselines: three_at_the_h5_scale_no_adoption}
    pending: {inconclusive_unlock: proposal_7_6_option_a, primary_configuration_principle: proposal_7_7}
  warmup_bars: {decision_window_runs: 8760, calibration_runs: 2400}
```

---

## 9. Enumerated trial budget and campaign order

DRAFT skeleton (E-55).

---

## 10. What is deliberately *not* decided here

DRAFT skeleton (E-55).

---

## 11. Interpretation of outcomes

DRAFT skeleton (E-55).

---

## 12. Calibration record (burn-in only; written before the freeze; part of the frozen text)

DRAFT skeleton (E-55).

### 12.1 The nine runs (`summary_table.py`)

DRAFT skeleton (E-55).

### 12.2 What the primary runs show (`cts/analytics/h3.py`; the burn-in mechanics cited in sections 1–8)

DRAFT skeleton (E-55).

### 12.3 The envelope pre-flight (section 7; every run under the complete `config/risk/h5.yaml`)

DRAFT skeleton (E-55).

### 12.4 The a-priori numbers (`N` = 88; `docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py`)

DRAFT skeleton (E-55).

### 12.5 Facts found during calibration (recorded for the freeze)

DRAFT skeleton (E-55).

---

## 13. Engineering prerequisites and the freeze checklist

DRAFT skeleton (E-55).
