# H4 campaign (docs/HYPOTHESIS_H4.md §9) — summary

Family `H4` on 237 symbols, window 2021-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z (split `train+validation`, reads_validation=True, document draft=False, exchange step sizes on), warm-up 8760 bars, costs at 1× unless stated; bootstrap 2000 replications, seed 20261017.
Registry: count_all 88 validation-reading trials of every family (rule R1); H4: 1 validation-reading, 1 executed in this campaign, 20 reused.

## Decision per variant

| variant | first kill | E0 | E1 | E2 | E3 | E4 | E5 | E6 | E7 | E8 | E9 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| H4a `rank_momentum` | E8 | pass | pass | pass | pass | – | – | – | – | **KILL** | pass |

H4b `rank_momentum_buffered` is not in this campaign: it fired E6 on the family's burn-in grid (one cliff of 30.4 % of the grid maximum; docs/HYPOTHESIS_H4.md §9, §12.2) and spends no validation-reading trial, the family's first pre-registered kill (docs/decisions/h4_freeze.md A2).

## Headline metrics of the 1× runs

| run | trial | Sharpe | gross | net return | max DD | closed symbol-trades | full-book days | funding share of net | labels |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| h4a-1x | `h4-h4a-1x` | 0.702 | 0.991 | 16.16% | 9.69% | 3602 | 1574 | 0.3511 | — |

## Experiments

### E0 (H4a) — Harness sanity on the decision run (decomposition tie-out, funding identity): **PASS**

Kill criterion: the reconstruction does not tie to metrics.json to the cent, or a payment ≠ position × mark × rate

Trials: `h4-h4a-1x`

### E2 (H4a) — Cost domination (expectancy as a ratio of sums): **PASS**

Kill criterion: net Sharpe ≤ 0, or gross − net Sharpe > 0.5, or Σ net PnL ÷ Σ entry notional of the closed symbol-trades < 0.12%

Trials: `h4-h4a-1x`

### E1 (H4a) — Activity (T4 restated: full-book decision days and closed symbol-trades): **PASS**

Kill criterion: < 100 full-book decision days or < 500 closed symbol-trades

Trials: `h4-h4a-1x`

### E3 (H4a) — Funding drag (H1's reading: the paid share of gross PnL, the paying side): **PASS**

Kill criterion: funding paid > 50% of gross PnL, or net funding paid > 0 and paying at ≥ 50% of the in-position settlements

Trials: `h4-h4a-1x`

### E8 (H4a) — Concentration: **KILL**

Kill criterion: when net > 0: Σ of the three largest per-symbol nets / net > 0.5, or net − Σ ≤ 0

- KILL: top 3 ['TRBUSDT', 'AXSUSDT', 'SOLUSDT'] = 67.1% of net > 50%

Trials: `h4-h4a-1x`

### E9 (H4a) — Delisting dependence: **PASS**

Kill criterion: contribution / |net| > 0.25 for a positive contribution, or net − contribution ≤ 0

Trials: `h4-h4a-1x`
