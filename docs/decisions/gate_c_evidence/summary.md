# Kill experiments E0–E7 — summary

Split `validation` (2024-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z), BTCUSDT 1h, warm-up 8760 bars, costs at 1× unless stated; bootstrap 2000 replications, seed 20261017.
Registry: 37 validation-reading trials of H1 (0 executed in this campaign, 29 reused).

## Decision per variant

| variant | first kill | E1 | E2 | E3 | E4 | E5 | E6 | E7 |
|---|---|---|---|---|---|---|---|---|
| H1a `leg_following` | E1 | **KILL** | **KILL** | pass | **KILL** | n/e | skipped | **KILL** |
| H1b `bos_entry_choch_exit` | E1 | **KILL** | pass | pass | **KILL** | n/e | skipped | **KILL** |

E0 harness sanity: **PASS** — gap_fraction_of_capital = 2.274e-16; fills = 12; funding_events = 457; funding_paid_usd = 77.6297

## Headline metrics of the 1× runs

| run | trial | Sharpe | Lo Sharpe | gross Sharpe | net return | max DD | closed trades | fees | funding | halted |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| base-buy_hold-1x | `s4-base-buy_hold-1x` | 0.595 | 0.4858 | 0.615 | 9.73% | 15.36% | 6 | 4.91 | 77.63 | True |
| base-donchian_20_55-1x | `s4-base-donchian_20_55-1x` | 0.093 | 0.0861 | 0.119 | 0.57% | 15.07% | 6 | 4.95 | 47.42 | True |
| base-flat-1x | `s4-base-flat-1x` | 0.000 | 0 | 0.000 | 0.00% | 0.00% | 0 | 0.00 | 0.00 | False |
| base-tsm_12_1_long_flat-1x | `s4-base-tsm_12_1_long_flat-1x` | -0.711 | -0.8840 | -0.675 | -10.15% | 16.23% | 8 | 6.34 | 39.01 | True |
| base-tsm_12_1_long_short-1x | `s4-base-tsm_12_1_long_short-1x` | -0.711 | -0.8840 | -0.675 | -10.15% | 16.23% | 8 | 6.34 | 39.01 | True |
| h1a-1x | `s4-h1a-1x` | 0.153 | 0.1419 | 0.244 | 1.55% | 15.19% | 27 | 21.74 | 24.56 | True |
| h1b-1x | `s4-h1b-1x` | 0.275 | 0.2584 | 0.364 | 3.68% | 15.08% | 26 | 20.94 | 22.92 | True |

## Experiments

### E0 — Infrastructure sanity (buy-and-hold hand check): **PASS**

Kill criterion: PnL mismatch > 0.01 % of capital, or funding ≠ Σ rate × notional, or look-ahead tests red

| value | |
|---|---|
| trial_id | s4-e0-buy_hold |
| final_equity_usd | 2194.5463 |
| hand_calculated_equity_usd | 2194.5463 |
| gap_fraction_of_capital | 2.274e-16 |
| fills | 12 |
| funding_events | 457 |
| funding_paid_usd | 77.6297 |
| funding_quality_flags | [ok] |
| lookahead_tests | tests/test_lookahead.py, tests/test_determinism.py (CI) |

Trials: `s4-e0-buy_hold`

### E1 (H1a) — Signal frequency: **KILL**

Kill criterion: fewer than 100 closed trades on the validation split

- KILL: 27 closed trades < 100

- note: HYPOTHESIS.md §3: 4h then 15m may be attempted once each (one trial per attempt), else 'underpowered'

| value | |
|---|---|
| closed_trades | 27 |
| structure_events | 263 |
| events_per_year | 197.5206 |
| trades_per_year | 20.2778 |
| fills | 54 |
| halted | True |

Trials: `s4-h1a-1x`

### E2 (H1a) — Cost domination: **KILL**

Kill criterion: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or expectancy per trade < 0.12 % round trip

- KILL: expectancy 0.1142% of notional < round-trip cost 0.12%

| value | |
|---|---|
| net_sharpe | 0.1533 |
| gross_sharpe | 0.2443 |
| gross_minus_net | 0.0910 |
| expectancy_fraction_of_notional | 0.0011 |
| expectancy_usd | 1.1477 |
| round_trip_cost_fraction | 0.0012 |
| fees_usd | 21.7375 |
| slippage_usd | 10.8431 |
| costs_share_of_gross | 0.3697 |
| turnover_per_year | 20.4069 |

Trials: `s4-h1a-1x`

### E3 (H1a) — Funding drag: **PASS**

Kill criterion: funding > 50 % of gross PnL, or structurally on the paying side

| value | |
|---|---|
| funding_usd | 24.5593 |
| gross_pnl_usd | 88.1268 |
| funding_share_of_gross | 0.2787 |
| settlements_in_position | 485 |
| paying_settlements | 242 |
| paying_share | 0.4990 |
| long_fraction | 0.1559 |
| short_fraction | 0.1768 |

Trials: `s4-h1a-1x`

### E4 (H1a) — Baseline superiority: **KILL**

Kill criterion: not above donchian_20_55 and buy_hold on net Sharpe, or diff CI vs Donchian includes 0

- KILL: net Sharpe 0.153 not above buy_hold (0.595)
- KILL: Sharpe-difference CI vs donchian [-1.811, 2.037] includes 0

| value | |
|---|---|
| sharpe | 0.1533 |
| baseline_sharpes | buy_hold: 0.5950, flat: 0, tsm_12_1_long_short: -0.7108, tsm_12_1_long_flat: -0.7108, donchian_20_55: 0.0935 |
| sharpe_difference_ci_vs_donchian | [-1.8110, 2.0375] |
| sharpe_difference_point | 0.0598 |
| baseline_trial_ids | buy_hold: s4-base-buy_hold-1x, flat: s4-base-flat-1x, tsm_12_1_long_short: s4-base-tsm_12_1_long_short-1x, tsm_12_1_long_flat: s4-base-tsm_12_1_long_flat-1x, donchian_20_55: s4-base-donchian_20_55-1x |

Trials: `s4-h1a-1x`, `s4-base-buy_hold-1x`, `s4-base-flat-1x`, `s4-base-tsm_12_1_long_short-1x`, `s4-base-tsm_12_1_long_flat-1x`, `s4-base-donchian_20_55-1x`

### E5 (H1a) — Regime dependence: **NOT_EVALUABLE**

Kill criterion: positive in only one regime and below −0.5 in another

- note: E5 needs the E-12b regime classifier (HYPOTHESIS.md §4); not built in Stage 4

| value | |
|---|---|
| unknown_share | 1.0000 |
| regime_labels | E-12a stub: every bar UNKNOWN |

Trials: `s4-h1a-1x`

### E6 (H1a) — Parameter fragility (27-point grid): **SKIPPED**

Kill criterion: plateau score < 0.6 or any cliff > 30 %

| value | |
|---|---|
| reason | E1–E5 did not all pass: the 27 grid trials are not spent |

Trials: 

### E7 (H1a) — Statistical significance: **KILL**

Kill criterion: T1 CI lower bound ≤ 0, or T2 DSR p ≥ threshold, or T10 inverted profitable, or T11 too short

- KILL: T1: CI lower bound -1.557 ≤ 0
- KILL: T2: DSR p-value 1.0000 ≥ 0.05 with 37 registered trials
- KILL: T10: inverted-signal run not available
- KILL: T11: minimum backtest length 1,735,786 h > actual 11664 h

| value | |
|---|---|
| sharpe_ci | [-1.5571, 1.8436] |
| sharpe_ci_block | automatic: 1.0000, minimum: 16, selected: 16 |
| sharpe_ci_reported_from | automatic |
| dsr | (14 entries, see E7.json) |
| registry_count | 37 |
| registered_sharpes | 37 |
| inverted | None |
| min_backtest_length_hours | 1.736e+06 |
| actual_hours | 11664 |

Trials: `s4-h1a-1x`

### E1 (H1b) — Signal frequency: **KILL**

Kill criterion: fewer than 100 closed trades on the validation split

- KILL: 26 closed trades < 100

- note: HYPOTHESIS.md §3: 4h then 15m may be attempted once each (one trial per attempt), else 'underpowered'

| value | |
|---|---|
| closed_trades | 26 |
| structure_events | 263 |
| events_per_year | 197.5206 |
| trades_per_year | 19.5267 |
| fills | 52 |
| halted | True |

Trials: `s4-h1b-1x`

### E2 (H1b) — Cost domination: **PASS**

Kill criterion: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or expectancy per trade < 0.12 % round trip

| value | |
|---|---|
| net_sharpe | 0.2749 |
| gross_sharpe | 0.3635 |
| gross_minus_net | 0.0887 |
| expectancy_fraction_of_notional | 0.0028 |
| expectancy_usd | 2.8284 |
| round_trip_cost_fraction | 0.0012 |
| fees_usd | 20.9381 |
| slippage_usd | 10.2989 |
| costs_share_of_gross | 0.2446 |
| turnover_per_year | 19.6564 |

Trials: `s4-h1b-1x`

### E3 (H1b) — Funding drag: **PASS**

Kill criterion: funding > 50 % of gross PnL, or structurally on the paying side

| value | |
|---|---|
| funding_usd | 22.9233 |
| gross_pnl_usd | 127.6981 |
| funding_share_of_gross | 0.1795 |
| settlements_in_position | 417 |
| paying_settlements | 203 |
| paying_share | 0.4868 |
| long_fraction | 0.1332 |
| short_fraction | 0.1545 |

Trials: `s4-h1b-1x`

### E4 (H1b) — Baseline superiority: **KILL**

Kill criterion: not above donchian_20_55 and buy_hold on net Sharpe, or diff CI vs Donchian includes 0

- KILL: net Sharpe 0.275 not above buy_hold (0.595)
- KILL: Sharpe-difference CI vs donchian [-1.786, 2.206] includes 0

| value | |
|---|---|
| sharpe | 0.2749 |
| baseline_sharpes | buy_hold: 0.5950, flat: 0, tsm_12_1_long_short: -0.7108, tsm_12_1_long_flat: -0.7108, donchian_20_55: 0.0935 |
| sharpe_difference_ci_vs_donchian | [-1.7864, 2.2058] |
| sharpe_difference_point | 0.1814 |
| baseline_trial_ids | buy_hold: s4-base-buy_hold-1x, flat: s4-base-flat-1x, tsm_12_1_long_short: s4-base-tsm_12_1_long_short-1x, tsm_12_1_long_flat: s4-base-tsm_12_1_long_flat-1x, donchian_20_55: s4-base-donchian_20_55-1x |

Trials: `s4-h1b-1x`, `s4-base-buy_hold-1x`, `s4-base-flat-1x`, `s4-base-tsm_12_1_long_short-1x`, `s4-base-tsm_12_1_long_flat-1x`, `s4-base-donchian_20_55-1x`

### E5 (H1b) — Regime dependence: **NOT_EVALUABLE**

Kill criterion: positive in only one regime and below −0.5 in another

- note: E5 needs the E-12b regime classifier (HYPOTHESIS.md §4); not built in Stage 4

| value | |
|---|---|
| unknown_share | 1.0000 |
| regime_labels | E-12a stub: every bar UNKNOWN |

Trials: `s4-h1b-1x`

### E6 (H1b) — Parameter fragility (27-point grid): **SKIPPED**

Kill criterion: plateau score < 0.6 or any cliff > 30 %

| value | |
|---|---|
| reason | E1–E5 did not all pass: the 27 grid trials are not spent |

Trials: 

### E7 (H1b) — Statistical significance: **KILL**

Kill criterion: T1 CI lower bound ≤ 0, or T2 DSR p ≥ threshold, or T10 inverted profitable, or T11 too short

- KILL: T1: CI lower bound -1.492 ≤ 0
- KILL: T2: DSR p-value 1.0000 ≥ 0.05 with 37 registered trials
- KILL: T10: inverted-signal run not available
- KILL: T11: minimum backtest length 540,193 h > actual 11664 h

| value | |
|---|---|
| sharpe_ci | [-1.4925, 1.9586] |
| sharpe_ci_block | automatic: 1.0000, minimum: 16, selected: 16 |
| sharpe_ci_reported_from | automatic |
| dsr | (14 entries, see E7.json) |
| registry_count | 37 |
| registered_sharpes | 37 |
| inverted | None |
| min_backtest_length_hours | 5.402e+05 |
| actual_hours | 11664 |

Trials: `s4-h1b-1x`
