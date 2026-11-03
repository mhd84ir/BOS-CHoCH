# H3 campaign (docs/HYPOTHESIS_H3.md §9) — summary

Family `H3` on 237 symbols, window 2021-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z (split `train+validation`, reads_validation=True, document draft=False, exchange step sizes on), warm-up 8760 bars, costs at 1× unless stated; bootstrap 2000 replications, seed 20261017.
Registry: count_all 87 validation-reading trials of every family (rule R1); H3: 48 validation-reading, 9 executed in this campaign, 37 reused.

## Decision per variant

| variant | first kill | E0 | E1 | E2 | E3 | E4 | E5 | E6 | E7 | E8 | E9 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| H3a `rank_carry` | E4 | pass | pass | pass | pass | **KILL** | pass | skipped | **KILL** | pass | pass |
| H3b `rank_carry_buffered` | E6 | pass | pass | pass | pass | pass | pass | **KILL** | **KILL** | pass | pass |

## Headline metrics of the 1× runs

| run | trial | Sharpe | gross | net return | max DD | closed symbol-trades | full-book days | funding share of net | labels |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| base-btc_buy_hold-1x | `h3r2-base-btc_buy_hold-1x` | 0.285 | 0.286 | 5.96% | 12.48% | 0 | 0 | -0.9039 | long-leg price, not carry, concentrated |
| base-flat-1x | `h3r2-base-flat-1x` | 0.000 | 0.000 | 0.00% | 0.00% | 0 | 0 | None | — |
| base-market_ew-1x | `h3r2-base-market_ew-1x` | 0.500 | 0.540 | 39.70% | 25.42% | 737 | 0 | -0.7035 | long-leg price, not carry, the long leg is a reversal of sold-off names |
| base-market_vol_targeted-1x | `h3r2-base-market_vol_targeted-1x` | 0.109 | 0.121 | 1.85% | 9.87% | 743 | 0 | -0.7592 | long-leg price, not carry, the long leg is a reversal of sold-off names, delisting-dependent |
| base-naive_carry-1x | `h3r2-base-naive_carry-1x` | 0.422 | 0.635 | 8.58% | 11.67% | 8508 | 0 | 1.0244 | — |
| h3a-1x | `h3r2-h3a-1x` | 1.457 | 1.883 | 36.29% | 5.75% | 4479 | 1445 | 0.6109 | — |
| h3b-1x | `h3r2-h3b-1x` | 1.844 | 2.165 | 47.96% | 5.00% | 3269 | 1565 | 0.4556 | — |

## Experiments

### E0 (H3a) — Harness sanity on the decision run (decomposition tie-out, funding identity): **PASS**

Kill criterion: the reconstruction does not tie to metrics.json to the cent, or a payment ≠ position × mark × rate

Trials: `h3r2-h3a-1x`

### E2 (H3a) — Cost domination (expectancy as a ratio of sums): **PASS**

Kill criterion: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or Σ net PnL ÷ Σ entry notional of the closed symbol-trades < 0.12%

Trials: `h3r2-h3a-1x`

### E1 (H3a) — Activity (T4 restated: full-book decision days and closed symbol-trades): **PASS**

Kill criterion: < 100 full-book decision days or < 500 closed symbol-trades

Trials: `h3r2-h3a-1x`

### E3 (H3a) — Funding drag (restated: carry collected, price consumption, the paying side): **PASS**

Kill criterion: net funding received ≤ 0; or max(0, −price PnL) / net funding > 0.5; or funding paid > 50% of gross PnL or paying at ≥ 50 % of the settlements

Trials: `h3r2-h3a-1x`

### E8 (H3a) — Concentration: **PASS**

Kill criterion: when net > 0: Σ of the three largest per-symbol nets / net > 0.5, or net − Σ ≤ 0

Trials: `h3r2-h3a-1x`

### E9 (H3a) — Delisting dependence: **PASS**

Kill criterion: contribution / |net| > 0.25 for a positive contribution, or net − contribution ≤ 0

Trials: `h3r2-h3a-1x`

### E0 (H3b) — Harness sanity on the decision run (decomposition tie-out, funding identity): **PASS**

Kill criterion: the reconstruction does not tie to metrics.json to the cent, or a payment ≠ position × mark × rate

Trials: `h3r2-h3b-1x`

### E2 (H3b) — Cost domination (expectancy as a ratio of sums): **PASS**

Kill criterion: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or Σ net PnL ÷ Σ entry notional of the closed symbol-trades < 0.12%

Trials: `h3r2-h3b-1x`

### E1 (H3b) — Activity (T4 restated: full-book decision days and closed symbol-trades): **PASS**

Kill criterion: < 100 full-book decision days or < 500 closed symbol-trades

Trials: `h3r2-h3b-1x`

### E3 (H3b) — Funding drag (restated: carry collected, price consumption, the paying side): **PASS**

Kill criterion: net funding received ≤ 0; or max(0, −price PnL) / net funding > 0.5; or funding paid > 50% of gross PnL or paying at ≥ 50 % of the settlements

Trials: `h3r2-h3b-1x`

### E8 (H3b) — Concentration: **PASS**

Kill criterion: when net > 0: Σ of the three largest per-symbol nets / net > 0.5, or net − Σ ≤ 0

Trials: `h3r2-h3b-1x`

### E9 (H3b) — Delisting dependence: **PASS**

Kill criterion: contribution / |net| > 0.25 for a positive contribution, or net − contribution ≤ 0

Trials: `h3r2-h3b-1x`

### E0 — Infrastructure sanity (buy-and-hold hand check): **PASS**

Kill criterion: PnL mismatch > 0.01 % of capital, or funding ≠ Σ rate × notional, or look-ahead tests red

Trials: `h3r2-base-btc_buy_hold-1x`

### E4 (H3a) — Baseline superiority: **KILL**

Kill criterion: not above donchian_20_55 and buy_hold on net Sharpe, or diff CI vs Donchian includes 0

- KILL: Sharpe-difference CI vs donchian [-0.070, 2.172] includes 0

Trials: `h3r2-h3a-1x`, `h3r2-base-flat-1x`, `h3r2-base-market_ew-1x`, `h3r2-base-market_vol_targeted-1x`, `h3r2-base-naive_carry-1x`, `h3r2-base-btc_buy_hold-1x`

### E5 (H3a) — Regime dependence (market regimes, funding regimes, calendar years): **PASS**

Kill criterion: positive in only one market regime and below -0.5 in another; or positive in only one funding regime and below -0.5 in the other; or net PnL positive in fewer than 2 years

Trials: `h3r2-h3a-1x`

### E6 (H3a) — Parameter fragility (18-point grid): **SKIPPED**

Kill criterion: plateau score < 0.6 or any cliff > 30 %

Trials: 

### E7 (H3a) — Statistical significance: **KILL**

Kill criterion: T1 CI lower bound ≤ 0, or T2 DSR p ≥ threshold, or T10 inverted profitable, or T11 too short

- KILL: T2: DSR p-value 0.5470 ≥ 0.05 with N = 78 validation-reading trials of every family (V from 37 trials, full_decision_window_validation_trials_all_families)
- KILL: T10: inverted-signal run not available

Trials: `h3r2-h3a-1x`

### E4 (H3b) — Baseline superiority: **PASS**

Kill criterion: not above donchian_20_55 and buy_hold on net Sharpe, or diff CI vs Donchian includes 0

Trials: `h3r2-h3b-1x`, `h3r2-base-flat-1x`, `h3r2-base-market_ew-1x`, `h3r2-base-market_vol_targeted-1x`, `h3r2-base-naive_carry-1x`, `h3r2-base-btc_buy_hold-1x`

### E5 (H3b) — Regime dependence (market regimes, funding regimes, calendar years): **PASS**

Kill criterion: positive in only one market regime and below -0.5 in another; or positive in only one funding regime and below -0.5 in the other; or net PnL positive in fewer than 2 years

Trials: `h3r2-h3b-1x`

### E6 (H3b) — Parameter fragility (27-point grid): **KILL**

Kill criterion: plateau score < 0.6 or any cliff > 30 % (acceptance T7: > 0.8)

- KILL: 4 cliff(s) larger than 30% of the maximum

Trials: `h3r2-grid-h3b-l1n20q20`, `h3r2-grid-h3b-l1n20q30`, `h3r2-grid-h3b-l1n30q20`, `h3r2-grid-h3b-l1n30q30`, `h3r2-grid-h3b-l1n40q20`, `h3r2-grid-h3b-l1n40q30`, `h3r2-grid-h3b-l3n20q20`, `h3r2-grid-h3b-l3n20q30`, `h3r2-grid-h3b-l3n30q20`, `h3r2-grid-h3b-l3n30q30-r2`, `h3r2-grid-h3b-l3n40q20`, `h3r2-grid-h3b-l3n40q30`, `h3r2-grid-h3b-l7n20q20`, `h3r2-grid-h3b-l7n20q30`, `h3r2-grid-h3b-l7n30q20`, `h3r2-grid-h3b-l7n30q30`, `h3r2-grid-h3b-l7n40q20`, `h3r2-grid-h3b-l7n40q30`

### E7 (H3b) — Statistical significance: **KILL**

Kill criterion: T1 CI lower bound ≤ 0, or T2 DSR p ≥ threshold, or T10 inverted profitable, or T11 too short

- KILL: T2: DSR p-value 0.2853 ≥ 0.05 with N = 87 validation-reading trials of every family (V from 46 trials, full_decision_window_validation_trials_all_families)
- KILL: T10: inverted-signal run not available

Trials: `h3r2-h3b-1x`
