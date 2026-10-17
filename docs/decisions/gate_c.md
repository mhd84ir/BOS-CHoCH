# Gate C decision — hypothesis family H1 (BOS/CHoCH on BTCUSDT 1h)

**Decision: FAIL for both pre-registered variants.** `acceptance_gate.py` prints FAIL for
`leg_following` (H1a) and for `bos_entry_choch_exit` (H1b); the kill sequence stops both at E1.
Under `docs/HYPOTHESIS.md` §11 this is a valid negative result: the structure rule, as
pre-registered and run with the frozen Phase 1 risk limits, shows no defensible edge on the
validation split, and no baseline passes the same gate either. Nothing in Stage 5 (E-23
onward) is unlocked. The test split stays locked (§6: neither variant passed validation, so it
is not opened for H1).

| Item | Value |
|---|---|
| Date of the campaign | 2026-10-17 (UTC), registry rows `s4-*` created 00:14–00:27 |
| Code | commit `b3bb9ca` (E-21); the trials record `b3bb9ca…-dirty` because `docs/BACKTEST_PROTOCOL.md` was still uncommitted (committed next as `bac702c`; no code differed) |
| Data | silver layer backfilled 2026-10-17 in this checkout, `data_manifest_hash` `f93d5dc6…` for the full-window runs |
| Split | validation, 2024-02-01 00:00 → 2025-05-31 23:59:59.999 UTC, 11,664 hourly bars, 8,760 warm-up bars |
| Costs | 1× = taker 0.04 %, slippage 2 bp; re-runs at 0.5×, 2×, 3×; funding at every settlement |
| Risk limits | `config/risk/phase1.yaml`, unchanged (HYPOTHESIS.md §7) |
| Bootstrap | stationary, 2,000 replications, seed 20261017, automatic block 1.0 → selected 16 (minimum 2 × 8 h), cross-checked at 24 and 168 bars |
| Registry | **37 validation-reading trials of H1** (8 historical probes + 29 campaign runs), ceiling 150; count used by T2 with no exclusions |
| Evidence | `docs/decisions/gate_c_evidence/` (summary, E0–E7 JSON, gate inputs, gate report, registry export, tear sheets) |

## 1. Trials spent

| Purpose | Count | Trials |
|---|---:|---|
| probe (before the registry existed; `config/historical_trials.json`) | 8 | orchestrator probes 2024-02 (buy_hold, H1b) ×2 each after the Stage 3 review, the full-split H1b probe, the Stage 3 session's three March 2025 integration probes |
| sanity (E0) | 1 | `s4-e0-buy_hold` |
| research (decision runs) | 2 | `s4-h1a-1x`, `s4-h1b-1x` |
| baseline | 5 | `s4-base-{buy_hold,flat,tsm_12_1_long_short,tsm_12_1_long_flat,donchian_20_55}-1x` |
| cost_sensitivity | 21 | the seven above at 0.5×, 2×, 3× |
| plateau (E6 grid) | 0 | not spent: no variant passed E1–E5 |
| inverted_signal (T10) | 0 | not spent: no variant passed E1–E5 |
| **Total** | **37** | planned base campaign 29 (§9 budgets 68 + ≤ 21 cost re-runs; the grid's 54 and the inverted runs were not needed) |

The registry refuses the 151st validation-reading trial; 113 remain under the H1 ceiling.

## 2. E0 — harness sanity: PASS

Buy-and-hold on the harness (`s4-e0-buy_hold`): final equity 2,194.55 USD equals the hand
calculation from the fill log (price change − fees − funding) to 2.3e-16 of capital (limit
0.01 %); every one of the 457 funding payments equals `rate × notional` at the mark known at the
settlement; all funding events `ok` (no `mark_missing`); look-ahead, determinism and PnL-identity
tests green in CI (490 tests). 12 fills: the 3 % daily-loss limit flattened the position five
times with re-entry the next UTC day, and the 15 % drawdown halt flattened it for good on
2024-07-05.

## 3. Headline numbers of the 1× decision and baseline runs

Hourly simple returns on equity, 8,760 periods, 2,000 USD capital, 1,000 USD unit.

| Run | Sharpe | Lo Sharpe | zero-cost Sharpe | net return | max DD | closed trades | fees / slippage / funding (USD) | exposure | halted (date) |
|---|---:|---:|---:|---:|---:|---:|---|---:|---|
| H1a `leg_following` | 0.153 | 0.142 | 0.244 | +1.55 % | 15.19 % | 27 | 21.74 / 10.84 / 24.56 | 33.3 % | 2024-07-13 |
| H1b `bos_entry_choch_exit` | 0.275 | 0.258 | 0.364 | +3.68 % | 15.08 % | 26 | 20.94 / 10.30 / 22.92 | 28.8 % | 2024-08-14 |
| buy_hold | 0.595 | 0.486 | 0.615 | +9.73 % | 15.36 % | 6 | 4.91 / 2.43 / 77.63 | 31.4 % | 2024-07-05 |
| donchian_20_55 | 0.093 | 0.086 | 0.119 | +0.57 % | 15.07 % | 6 | 4.95 / 2.47 / 47.42 | 15.6 % | 2024-07-06 |
| tsm_12_1 long_short | −0.711 | −0.884 | −0.675 | −10.15 % | 16.23 % | 8 | 6.34 / 3.17 / 39.01 | 11.8 % | 2024-05-01 |
| tsm_12_1 long_flat | −0.711 | −0.884 | −0.675 | −10.15 % | 16.23 % | 8 | 6.34 / 3.17 / 39.01 | 11.8 % | 2024-05-01 |
| flat | 0.000 | 0 | 0.000 | 0 | 0 | 0 | 0 / 0 / 0 | 0 % | – |

Facts behind the table:

* **The 15 % drawdown halt dominated the split.** BTCUSDT fell about 27 % from its March 2024
  high to early August 2024 (first validation close 42,460, maximum 111,756, minimum 41,970, last
  104,545). A 1,000 USD unit on 2,000 USD of capital reaches a 15 % equity drawdown after a 30 %
  adverse move, so every non-flat run was halted between 2024-05-01 and 2024-08-14 and stayed
  flat for 60–81 % of the window (a backtest has no operator to resume). BTC itself rose 146 %
  over the split; buy-and-hold on the harness made 9.7 %. These are results of *rule + frozen
  limits*, which is the system H1 pre-registered (§7); the halt was evaluated, not worked around.
* The two TSM variants are identical because the 12-1 signal was positive at every month end of
  the window: `long_flat` never had a reason to differ from `long_short`.
* Buy-and-hold's six "closed trades" and Donchian's six are daily-loss flattens with next-day
  re-entries, not signals.
* The 3× cost re-run of H1a is the only decision/baseline run that ends below its starting
  equity (−0.03 %); all cost re-runs hit the same halt within a day of their 1× run.

## 4. Kill experiments E1–E7

| Experiment (kill criterion) | H1a `leg_following` | H1b `bos_entry_choch_exit` |
|---|---|---|
| **E1** fewer than 100 closed trades | **KILL** — 27 closed trades (263 structure events, 20.3 trades/year, halted after 5.4 months) | **KILL** — 26 closed trades (263 events, 19.5 trades/year) |
| **E2** net Sharpe ≤ 0, or gross − net > 0.5, or expectancy < 0.12 % round trip | **KILL** — net 0.153, gross 0.244 (gap 0.091 ok), **expectancy 0.114 % of notional < 0.12 %** | pass — net 0.275, gross 0.364 (gap 0.089), expectancy 0.283 % |
| **E3** funding > 50 % of gross PnL, or structurally paying | pass — funding 27.9 % of gross PnL; pays at 49.9 % of in-position settlements; long 15.6 % / short 17.7 % of bars | pass — 18.0 %; pays at 48.7 %; long 13.3 % / short 15.4 % |
| **E4** not above donchian_20_55 and buy_hold, or diff CI vs Donchian includes 0 | **KILL** — 0.153 is not above buy_hold 0.595; diff CI vs Donchian [−1.811, 2.037] includes 0 (point +0.060) | **KILL** — 0.275 is not above buy_hold 0.595; diff CI [−1.786, 2.206] includes 0 (point +0.181) |
| **E5** positive in one regime only and below −0.5 in another | **not evaluable** — E-12a stub labels every bar `UNKNOWN`; E-12b was not built because no variant reached E5 alive | not evaluable (same) |
| **E6** plateau < 0.6 or any cliff > 30 % | skipped — grid not spent (E1–E5 not all passed) | skipped |
| **E7** T1, T2, T10, T11 | **KILL** — T1 CI [−1.557, 1.844]; T2 p = 1.000 (37 trials); T10 not run; T11 MinBTL 1,735,786 h ≫ 11,664 h | **KILL** — T1 CI [−1.492, 1.959]; T2 p = 1.000; T10 not run; T11 MinBTL 540,193 h |

## 5. Acceptance criteria against the frozen thresholds (`gate_report.json`)

| # | Criterion | Frozen threshold | H1a value → result | H1b value → result |
|---|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | [−1.557, 1.844] → **FAIL** | [−1.492, 1.959] → **FAIL** |
| T2 | DSR p-value, full registry count | < 0.05 (count 37 ≤ 100) | 1.000 → **FAIL** | 1.000 → **FAIL** |
| T3 | PBO (CSCV) | < 0.30 where a selection is made | not applicable (defaults path) | not applicable |
| T4 | closed trades in validation | ≥ 100 | 27 → **FAIL** | 26 → **FAIL** |
| T5 | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 | — | 0.5× 0.160 / 1× 0.153 / 2× 0.103 / 3× 0.066 → pass | 0.267 / 0.275 / 0.260 / 0.245 → pass |
| T6 | net Sharpe above donchian_20_55 and buy_hold; diff CI vs Donchian excludes 0 | — | 0.153 vs 0.093 / 0.595; CI [−1.811, 2.037] → **FAIL** | 0.275 vs 0.093 / 0.595; CI [−1.786, 2.206] → **FAIL** |
| T7 | plateau score, cliffs | > 0.8; no drop > 30 % | not evaluated (grid not spent) → blocks | not evaluated → blocks |
| T8 | regime slices | ≥ 3 of 5 regimes ≥ 0, none < −0.5 | not evaluated (no E-12b labels) → blocks | not evaluated → blocks |
| T9 | max-drawdown bootstrap p95 | < 25 % of capital | 35.7 % (p95 715 USD; observed 304) → **FAIL** | 33.4 % (p95 668 USD; observed 368) → **FAIL** |
| T10 | inverted-signal sanity | inverted CI lower bound ≤ 0 | not evaluated (run not spent) → blocks | not evaluated → blocks |
| T11 | minimum backtest length | ≤ 11,664 h | 1,735,786 h → **FAIL** | 540,193 h → **FAIL** |
| T12 | walk-forward | Gate D | deferred | deferred |
| T13 | test split | opened once | deferred (not opened: §6) | deferred |

A criterion without an input blocks a PASS (fail closed), so T7, T8 and T10 would have had to be
produced for a PASS; they were not needed to establish the FAIL, which T1, T2, T4, T6, T9 and T11
each establish on their own.

**On T2.** The deflation uses the variance of the 37 annualised Sharpes recorded in the registry
for H1 (every validation-reading trial, the eight probes included): the one-month probes carry
Sharpes of −4.8 to +9.7, so the variance is 1.1e-3 per hour and the expected maximum Sharpe of 37
unskilled trials is 6.8 (annual), far above the observed 0.15 and 0.27; the DSR is 0 to machine
precision. That is the conservative consequence of counting every run with no exclusions, as
pre-registered. For information only (not a gate input): with the variance of the 30 full-window
Sharpes alone the expected maximum is 0.99 and the p-values are 0.83 (H1a) and 0.80 (H1b); the
probabilistic Sharpe against zero is 0.57 and 0.62. T2 fails under every reading.

## 6. Deviations from the plan text and interpretations fixed in this stage

1. **Eight historical probes, not three.** The orchestrator named three probe runs; the trial
   records of five orchestrator runs (the two post-review re-probes included) and of the Stage 3
   session's three March 2025 integration probes were found and all eight were registered with
   `purpose = probe`, because §9 counts every run that read validation data with no exclusions.
2. **Gross Sharpe (E2)** is the 1× fill path with fees and the recorded slippage added back,
   not a 0× run (which would have cost two more trials and a slightly different halt path).
3. **E3 "structurally on the paying side"** is implemented as net funding paid > 0 and paying at
   ≥ 50 % of in-position settlements; **E6 "5×5 neighbourhood"** on the 3×3×3 grid is the whole
   grid (mean / max of the 27 Sharpes; cliff = adjacent drop > 30 % of the maximum). Neither was
   decisive.
4. **E5 / T8 not evaluable.** The pre-registered regime classifier (E-12b) was scheduled "only
   before E5, if E1–E4 pass"; no variant did, so it was not built and E5 is reported as not
   evaluable rather than passed.
5. **Grid and inverted runs not spent** (plan J: a killed variant stops the roadmap). T7 and T10
   are therefore `not_evaluated`; they block a PASS by construction and change nothing here.
6. **Timeframe alternatives (§3) not attempted.** E1 failed for both variants at 1 h; §3 permits
   4 h and then 15 m, once per variant. A 4 h bar produces fewer structure events than 1 h, so it
   cannot cure a trade-count failure, and 15 m data is not in the silver layer (a backfill of
   15 m klines and mark klines would be needed). Both are left as a user decision; the registry
   has room for the four trials.
7. The campaign trials carry `git_sha b3bb9ca…-dirty` (an uncommitted documentation file).
8. Attribution artefact in the direction tables: the bar in which a position is closed shows the
   exit fee, slippage and the open-to-exit move under `flat` (the position held at that close).

## 7. What this means and what comes next (HYPOTHESIS.md §11)

* H1 is a **failed hypothesis** on the validation split under the pre-registered system. The
  thresholds are not loosened; the grid is not used to pick a better point; the test split is
  not opened.
* **No baseline inherits the protocol**: buy_hold (Sharpe 0.595, halted) and Donchian (0.093,
  halted) would fail T1, T4 and T9 themselves; both TSM variants are negative.
* The result is as much about the Phase 1 risk envelope as about the rule: a 15 % drawdown halt
  on a 50 %-exposed unit ends every strategy in a 30 % BTC correction and leaves 60–81 % of the
  split untraded. Re-examining that envelope is plan H.4 / E-27 work, which the plan gates
  behind a PASS; changing it for H1 would be a new family with a new pre-registration.
* Open to the user: (a) attempt the §3 timeframe alternatives for H1 (two to four trials; 15 m
  needs a data backfill), (b) pre-register a new family (for example the structure rule with a
  recalibrated risk envelope, or without the drawdown halt in the backtest), or (c) stop.
