# Gate C decision — hypothesis family H3 (`rank_carry` / `rank_carry_buffered` on the 237-symbol USDT-M perpetual set, 1 h)

**Decision: FAIL for both pre-registered variants.** `scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H3.md
--hypothesis-id H3` prints FAIL for `rank_carry` (H3a) and for `rank_carry_buffered` (H3b) and exits 1
(`gate_c_h3_evidence/gate_stdout.txt`, `gate_report.json`). The kill sequence of `docs/HYPOTHESIS_H3.md` §8 stops H3a
at **E4** (baseline superiority: the Sharpe-difference CI against `naive_carry` includes 0) and H3b at **E6**
(parameter fragility: four adjacent cliffs larger than 30 % of the grid maximum); **E7** (T2, the deflated Sharpe)
fails for both as well. Under §11 this is a **FAIL**, not an INCONCLUSIVE (INCONCLUSIVE requires T7 and T10 to pass):
H3 is closed, Stage 5 is not unlocked, the paper-trading path of §11 ("what INCONCLUSIVE unlocks", Option A) is **not**
unlocked, and the test split stays locked (§6: no variant passed validation). No baseline passes the same gate either
(section 7). Nothing in `docs/HYPOTHESIS_H3.md` was edited: the document stays byte-identical to its freeze
(`config/preregistration_h3.json`); what deviated during the campaign is in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5
and in section 6 below.

| Item | Value |
|---|---|
| Campaign | 2026-10-31T13:49:25Z (first row) → 2026-11-03T06:48:53Z (last row closed), trial prefix `h3r2`; 47 registry rows, 46 `completed`, 1 `failed` (section 6); the gate was run on 2026-11-03 |
| Code | commit `5627a20` (the merge of E-50), a clean detached worktree (`.claude/worktrees/h3-decision-run2`; every row's `git_sha` is `5627a20…` without `-dirty`), the main checkout's interpreter (Python 3.13.16, `macOS-27.2-arm64`), `PYTHONPATH` set to the worktree |
| Command | `scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H3 --risk-config config/risk/h3.yaml --registry <main>/state/trials.db --data-dir <main>/data --trial-prefix h3r2`, `--dry-run` first (`gate_c_h3_evidence/campaign_logs/dry_run_2026-10-31.txt`), then for real; relaunched once with the same arguments after the crash of section 6 (`dry_run_resume_2026-11-02.txt`, `campaign_stdout_resume_2026-11-02.txt`) |
| Data | the program data store of the main checkout, `data_manifest_hash` `6a65117b…` for every one of the 47 rows (the same manifest as the failed first attempt of errata E4) |
| Window | the §8.1 decision window 2021-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z: 37,944 hourly bars, 1,581 decision days, split `train+validation`, `reads_validation = 1`, warm-up 8,760 bars (from 2020-02-01) |
| Universe | the 237-symbol set (`set[237]`), the causal daily universe of §1.1, `top_n 30` at the primary configuration |
| Costs | `config/execution/h3_research.yaml` (10,000 USD research scale; exchange step sizes on from §8.1 `execution_flags`, 219 symbols with a step): 1× `27776295…`, 0.5× `17ebedcd…`, 2× `7cfc9cd7…`, 3× `3e3082f1…`; funding at every settlement at the mark |
| Risk envelope | `config/risk/h3.yaml`, hash `50a66f00…` for every row (§7; the E-45 limits); no halt, no permanent stop and no resume in either decision run (`halts 0`, `resumes 0`) |
| Strategy configs | `rank_carry` `a48e09ff…`, `rank_carry_buffered` `cba13927…` (the §12 hashes; the grid points carry their own) |
| Bootstrap | stationary, 2,000 replications, seed 20261017, block ≥ 16 bars (automatic 1.2 → 16 for H3b, 2.5 → 16 for H3a), cross-checked at 24 and 168 bars |
| Registry | **87 validation-reading trials of every family at the gate** (rule R1: 39 at the freeze, the failed first attempt of errata E4, the 47 rows of this campaign); H3 has spent **48 of its 80**; `N` is used by T2 and T11 with no exclusions |
| Evidence | `docs/decisions/gate_c_h3_evidence/`: `summary.md`, `E0.json` … `E9.json`, the two `gate_inputs_*.json`, `gate_report.json`, `gate_stdout.txt`, `runs.json`, the analyses of the two decision runs (`h3_analysis_h3a-1x.json`, `h3_analysis_h3b-1x.json`), the runner's registry export (`registry_export.json.gz`, 123 rows), the campaign's stdout and dry-run logs, the audit- and per-bar-compression logs (`AUDIT_GZIP_LOG.txt`, `PER_BAR_GZIP_LOG.txt`) and the orchestrator's watcher scripts and event timeline (`campaign_logs/`, `orchestrator_scripts/`), and the export script of the bootstrap file |
| Bootstrap file | `config/registered_trials_h3_decision_2026-11-03.json`: the 47 rows as stored (nothing stripped), imported at bootstrap like every `config/registered_trials_*.json`, so that a fresh registry's `count_all()` is 87 |

## 1. Trials spent

| Purpose | Count | Trials |
|---|---:|---|
| research (decision runs) | 2 | `h3r2-h3a-1x`, `h3r2-h3b-1x` |
| baseline | 5 | `h3r2-base-{flat,market_ew,market_vol_targeted,naive_carry,btc_buy_hold}-1x` (§5; E0's hand check runs on `btc_buy_hold`) |
| cost_sensitivity | 21 | the seven above at 0.5×, 2×, 3× |
| plateau (E6 grid of H3b) | 19 | the 18 points `h3r2-grid-h3b-l{1,3,7}n{20,30,40}q{20,30}` and the retry `…-l3n30q30-r2`; `h3r2-grid-h3b-l3n30q30` is the row killed at the desktop app's restart (section 6, errata E5) |
| plateau (E6 grid of H3a) | 0 | not spent: H3a failed E4 (§2: the grid of the first *qualifying* variant; H3a did not qualify) |
| inverted_signal (T10) | 0 | not spent for either variant: T10 is spent only for a variant that reaches E7 alive (§9), and H3b was killed at E6 |
| **Total of this campaign** | **47** | |
| H3 before this campaign | 1 | `h3-h3a-1x`, the first attempt killed for memory (errata E4; `config/registered_trials_h3_decision_2026-10-30.json`) |
| **H3, all purposes** | **48 of 80** | 32 remain under the ceiling and stay unused |

Rule R1's count at the gate is **87** = 39 (at the freeze) + 1 (E4) + 47. §9 planned 87 for a campaign with one grid
(30 base trials including two inverted runs, plus 18 grid points): the two crashed trials stand where the two unspent
inverted runs would have, so the count the gate used is the count §9 pre-registered for this path, and T2's threshold
stayed at 0.05 (≤ 100).

## 2. E0 — harness sanity: PASS

(a) `h3r2-base-btc_buy_hold-1x`: final equity **10,596.33 USD** equals the hand calculation from the kline closes and
the funding rows to 0.0 of capital (limit 0.01 %); 4,742 funding events, 539.04 USD of funding paid, 5 fills; the
funding-quality flags recorded are `ok` and `mark_missing` (the harness's recorded fallback where a settlement has no
mark bar; the hand check ties with it). (b) The funding identity of the decision runs: two settlements per named
symbol recomputed from the raw funding file (BTCUSDT, ETHUSDT and BNBUSDT, the alt with the most settlements in the
book), **0 mismatches over 86,800 settlements** of `h3r2-h3b-1x` and 63,804 of `h3r2-h3a-1x`; the decomposition of
each decision run ties to its `metrics.json` to the cent (`E0.json` `tie_outs`). The look-ahead, determinism and
PnL-identity tests are the CI suite of `5627a20`.

## 3. Headline numbers of the 1× decision and baseline runs

Hourly simple returns on the portfolio equity curve, 37,944 periods, 10,000 USD research scale, costs at 1×.

| Run | Sharpe | 95 % CI (T1) | 0.5× / 2× / 3× | net return | max DD | closed symbol-trades | full-book days | fees / slippage / net funding (USD) | funding share of net | labels (registered diagnostics) |
|---|---:|---|---|---:|---:|---:|---:|---|---:|---|
| H3b `rank_carry_buffered` | **1.844** | [0.864, 2.888] | 1.993 / 1.513 / 1.209 | +47.96 % | 5.00 % | 3,269 | 1,565 of 1,581 | 574.89 / 280.55 / +2,185.29 | 45.6 % | — |
| H3a `rank_carry` | **1.457** | [0.500, 2.475] | 1.659 / 1.069 / 0.662 | +36.29 % | 5.75 % | 4,479 | 1,445 of 1,581 | 732.52 / 358.22 / +2,216.93 | 61.1 % | — |
| `naive_carry` | 0.422 | [−0.469, 1.322] | | +8.58 % | 11.67 % | 8,508 | 0 | | 102.4 % | — |
| `market_ew` | 0.500 | [−0.485, 1.432] | | +39.70 % | 25.42 % | 737 | 0 | | −70.3 % | long-leg price, not carry; the reversal label (mechanical for a long-only book, below); **permanently stopped in April 2021** (below) |
| `market_vol_targeted` | 0.109 | [−0.779, 1.027] | | +1.85 % | 9.87 % | 743 | 0 | | −75.9 % | long-leg price, not carry; reversal of sold-off names; delisting-dependent |
| `btc_buy_hold` | 0.285 | [−0.596, 1.167] | | +5.96 % | 12.48 % | 0 | 0 | | −90.4 % | long-leg price, not carry; concentrated |
| `flat` | 0.000 | [0, 0] | | 0 | 0 | 0 | 0 | | — | — |

**Halts and stops under the envelope (added 2026-11-03; the campaign's `h3_analysis_*.json` `envelope` blocks and the
runs' audit logs).** Neither H3 variant was halted, flattened or stopped over the window. `market_ew`, the equal-weight
long of the daily universe, was flattened by the 3 % daily-loss limit on 25 days between 2021-02-06 and 2021-04-23,
halted by the 15 % drawdown rule four times — 2021-02-15 (16.0 %), 2021-02-23 (15.2 %), 2021-03-24 (17.1 %) and
2021-04-18 (18.7 %), each resumed after the 48 h cooldown — and then **permanently stopped by the 25 % rule on
2021-04-23T01:59Z** (`drawdown_stop:0.2538` from a peak equity of 18,730 USD; its last bar with a position is that
close), so its net PnL for 2022, 2023, 2024 and 2025 is exactly 0 (`E5.json`'s calendar years for the baselines; the
same at every cost level). Its Sharpe 0.500 and +39.7 % are therefore twelve weeks of the early-2021 alt rally followed by a flat book
for four years, not a passive exposure held through the window; `market_vol_targeted` (volatility-targeted to the same
σ as the H3 book) was never halted and is the passive exposure that did survive the envelope (Sharpe 0.109, +1.85 %,
negative in 2022 and 2025). `naive_carry`, `btc_buy_hold` and `flat` were never halted. The registered label "the
long leg is a reversal of sold-off names" on the two market baselines is **mechanical**: it fires on three or more names
held on one side for ≥ 90 % of their bars, which every name of a long-only book is, so on these rows it carries no
information about price reversal. None of this changes a verdict: T6 is evaluated against `naive_carry` (CI) and the
Sharpes as computed over the whole window, as §8 prescribes, and `market_ew` enters only the diagnostic comparison; it is
recorded because the headline table above would otherwise read as if the passive basket had been held for 4.3 years.

Both variants collected carry: net funding received +2,185 USD (H3b) and +2,217 USD (H3a) with a **positive** price PnL
beside it (+3,186 and +2,145 USD), so E3's consumption ratio is 0 and the book paid funding at 29 % / 27 % of the
settlements it was held through. Turnover 33.2 (H3b) / 42.3 (H3a) book-turns per year; expectancy as a ratio of sums
0.82 % / 0.41 % of entry notional against a 1× round trip of 0.12 %. Neither decision run touched the envelope's halt
or stop; the net-drift cap's maximum was 6.9 % of equity (H3b) and the BTC-equivalent factor's 17.4 %, both inside
§7.3–§7.4, with two participation-cap clips over the window.

## 4. Kill experiments E1–E9 (`docs/HYPOTHESIS_H3.md` §8; `summary.md`)

| Experiment (kill criterion) | H3a `rank_carry` | H3b `rank_carry_buffered` |
|---|---|---|
| **E1** < 100 full-book decision days or < 500 closed symbol-trades | pass — 1,445 full-book days (rule `exactly_k_per_leg`), 4,479 closed symbol-trades, 15,260 fills | pass — 1,565 full-book days (`at_least_k_per_leg`), 3,269 closed symbol-trades, 20,290 fills |
| **E2** net Sharpe ≤ 0, or gross − net > 0.5, or expectancy (ratio of sums) below the round-trip cost | pass — net 1.457, gross 1.883 (gap 0.427), expectancy 0.41 % vs 0.12 % | pass — net 1.844, gross 2.165 (gap 0.321), expectancy 0.82 % vs 0.12 % |
| **E3** net funding ≤ 0; or price consumes > 50 % of net funding; or paying > 50 % of gross / at ≥ 50 % of settlements | pass — net funding +2,216.93, consumption 0 (price PnL +2,144.51), paying share 26.9 % | pass — net funding +2,185.29, consumption 0 (price PnL +3,186.03), paying share 29.2 % |
| **E4** (T6) not above `market_ew` and `naive_carry`, or the Sharpe-difference CI vs `naive_carry` includes 0 | **KILL** — 1.457 above 0.500 and 0.422, but the difference CI vs `naive_carry` is **[−0.070, 2.172]** (point +1.035); diagnostic CI vs `market_ew` [−0.394, 2.320] | pass — 1.844 above both; difference CI vs `naive_carry` **[0.313, 2.593]** (point +1.423); diagnostic CI vs `market_ew` [−0.040, 2.707] |
| **E5** positive in only one market regime and < −0.5 in another; or the same across the funding regimes; or net PnL positive in < 2 calendar years | pass — market regimes BEAR_HIGH_VOL 2.13, BEAR_LOW_VOL −0.00, BULL_HIGH_VOL 3.30, BULL_LOW_VOL 4.54, SIDEWAYS 1.14 (82.9 % of the bars); funding HIGH 2.07 / LOW 0.93; net PnL positive in 4 of 5 years (2021 +2,141, 2022 +199, 2023 +986, 2024 +954, 2025 (5 months) −651 USD) | pass — BEAR_HIGH_VOL 2.69, **BEAR_LOW_VOL −2.92** (3.1 % of the bars), BULL_HIGH_VOL 4.35, BULL_LOW_VOL 6.60, SIDEWAYS 1.49; funding HIGH 2.54 / LOW 1.25; positive in 3 of 5 years (2021 +1,980, 2022 −30, 2023 +1,574, 2024 +1,599, 2025 −327 USD). The kill does not fire (positive in four regimes); T8's acceptance rule fails on the market family (section 5) |
| **E6** plateau score < 0.6 or any adjacent cliff > 30 % of the grid maximum (18 points, §2) | skipped — grid not spent (E1–E5, E8, E9 did not all pass) | **KILL** — plateau score **0.690** (above the kill level 0.6, below T7's 0.8), **four cliffs**: 1/30/20 → 3/30/20 33.7 %, 1/30/30 → 1/40/30 35.1 %, 3/30/20 → 3/40/20 36.5 %, 7/30/20 → 7/40/20 31.4 % (the grid's Sharpes are in section 5) |
| **E7** T1, T2, T10, T11 | **KILL** — T1 CI [0.500, 2.475] passes; **T2 p = 0.547** (N = 78); T10 not available (not reached alive); T11 MinBTL 24,622 h ≤ 37,944 h passes | **KILL** — T1 CI [0.864, 2.888] passes; **T2 p = 0.285** (N = 87); T10 not available; T11 MinBTL 15,858 h passes |
| **E8** top-3 per-symbol nets > 50 % of net, or net − top3 ≤ 0 | pass — top3 (TRB, SOL, BNB) 49.0 % of net 3,628.92 USD; net without them +1,851.73; HHI 0.013, 77 effective names, 93 symbols positive / 92 negative | pass — top3 (SOL, TRB, AVAX) 41.3 % of net 4,796.43 USD; net without them +2,817.02; HHI 0.014, 71 effective names, 96 positive / 89 negative |
| **E9** forced-closed names' signed contribution > 25 % of \|net\|, or net − contribution ≤ 0 | pass — contribution −70.29 USD (−1.9 %); forced closes BNXUSDT, LUNAUSDT, MATICUSDT; renames FRONT (delisted), MATIC → POL, EOS → A | pass — contribution −103.27 USD (−2.2 %); the same three forced closes and three renames |

The campaign order of §9 was kept: E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost re-runs →
E4 → E5 → the decision-window grid of the one qualifying variant → E6 → (no inverted run) → E7 → the gate. The burn-in
grid (E6 kill only, train-only, not counted) was run before the freeze (`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`).

## 5. Acceptance criteria against the frozen thresholds (`gate_report.json`)

| # | Criterion | Frozen threshold | H3a value → result | H3b value → result |
|---|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | [0.500, 2.475] → pass | [0.864, 2.888] → pass |
| T2 | DSR p-value, `N` by rule R1, `V` by rule R2 | < 0.05 (N ≤ 100) | **0.547** (N = 78, V from 37 full-window trials) → **FAIL** | **0.285** (N = 87, V from 46) → **FAIL** |
| T3 | PBO (CSCV, S = 16) | < 0.30 where a selection is made | not applicable (defaults path) | not applicable |
| T4 | activity: full-book decision days and closed symbol-trades | ≥ 100 and ≥ 500 | 1,445 / 4,479 → pass | 1,565 / 3,269 → pass |
| T5 | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 | — | 1.069 ≥ 0.728, 0.662 > 0 → pass | 1.513 ≥ 0.922, 1.209 > 0 → pass |
| T6 | net Sharpe above `market_ew` and `naive_carry`; difference CI vs `naive_carry` excludes 0 | — | 1.457 vs 0.500 / 0.422; CI [−0.070, 2.172] → **FAIL** | 1.844 vs 0.500 / 0.422; CI [0.313, 2.593] → pass |
| T7 | plateau score over the 18-point grid; cliffs | > 0.8; no adjacent drop > 30 % of the maximum | not evaluated (grid not spent) → blocks | score 0.690, largest drop 36.5 % → **FAIL** |
| T8 | regime slices: market (≥ 3 of 5 ≥ 0, none < −0.5) **and** funding (both ≥ −0.5, one ≥ 0) | — | market 4 of 5 ≥ 0, minimum −0.004; funding 2.07 / 0.93 → pass | market 4 of 5 ≥ 0 but **BEAR_LOW_VOL −2.92 < −0.5**; funding 2.54 / 1.25 → **FAIL** (market rule) |
| T9 | max-drawdown bootstrap 95th percentile, both readings | < 25 % of capital | 14.58 % (USD PnL additive), 10.14 % (returns compounded) → pass | 12.44 %, 8.79 % → pass |
| T10 | inverted-signal sanity | inverted CI lower bound not > 0 | not evaluated (run not spent) → blocks | not evaluated (run not spent) → blocks |
| T11 | minimum backtest length (R1's `N`) | ≤ 37,944 h | 24,622 h → pass | 15,858 h → pass |
| T12 | walk-forward | Gate D | deferred | deferred |
| T13 | test split | opened once | deferred (not opened: §6) | deferred |

A criterion without an input blocks a PASS (fail closed), so T7 (H3a) and T10 would have had to be produced for a
PASS; they were not needed to establish the FAIL, which **T2 and T6** (H3a) and **T2, T7 and T8** (H3b) each establish
on their own.

**The grid (E6 / T7; `E6.json`).** Net Sharpe of `rank_carry_buffered` at the 18 points `lookback / top_n / entry
quantile` of §2 (H3b's exit quantile `min(2 × entry, 0.5)`):

| lookback \ `top_n` / quantile | 20 / 20 % | 20 / 30 % | 30 / 20 % | 30 / 30 % | 40 / 20 % | 40 / 30 % |
|---|---:|---:|---:|---:|---:|---:|
| 1 day | 1.087 | 1.005 | 1.202 | 1.291 | 0.848 | 0.623 |
| **3 days** (primary row) | 1.421 | 1.467 | **1.844** (the primary configuration) | 1.432 | 1.151 | 0.979 |
| 7 days | 1.392 | 1.609 | **1.903** (grid maximum) | 1.747 | 1.305 | 1.339 |

Mean 1.314 / maximum 1.903 = plateau score 0.690. The cliffs all sit on the same edge: at every lookback the step from
`top_n` 30 to 40 drops the Sharpe by 31–37 % of the maximum, and the 1-day row is the weakest throughout. Under §2 the
grid is a fragility measurement and never a selection: the fact that the 7-day point is higher than the primary point
changes nothing here and may not be used to move inside H3. The grid's centre point `h3r2-grid-h3b-l3n30q20` carries
the primary configuration (the same `config_hash` as `h3r2-h3b-1x`) and reproduced its Sharpe 1.8441087… to the last
digit — a determinism check the campaign got for free.

**On T2.** Rule R2's `V` is the variance of the annualised Sharpes of the validation-reading trials whose window is
H3's full decision window; those are this campaign's own completed rows (H1's trials have a different window), 46 of
them when H3b reached E7 (every completed row but the one then running) and 37 when H3a did: sd 0.63 and 0.62 per
year. With N = 87 the expected maximum Sharpe of that many unskilled trials is **1.571** (annual) against H3b's
observed 1.844; the hourly returns have excess kurtosis 15.8 and skew −0.13, which widen the DSR's standard error, so
DSR = 0.715 and p = 0.285. For H3a, N = 78, expected maximum 1.513 against 1.457, DSR 0.453, p = 0.547. The
probabilistic Sharpe against zero is 0.99994 (H3b) and 0.9987 (H3a): the edge is distinguishable from nothing, not from
the best of 87 tries. §8 pre-registered the required Sharpe at N = 72 as 1.39 / 2.00 / 3.20 for a full-window sd of
0.25 / 0.50 / 1.00; the realised sd of 0.63 at N = 87 lies between the second and third rows, and H3b's 1.84 is below
what that row requires. The two variants carry different `N` because the runner evaluates E7 per variant at the moment
the variant reaches it (H3a at the relaunch's re-analysis, before the grid trials existed; H3b after its grid) and R1
reads `count_all()` at evaluation time; re-evaluating H3a at N = 87 could only raise its expected maximum and its
p-value, and E4 kills H3a on its own.

## 6. Deviations from the plan text, incidents and operational record

1. **The first attempt (errata E4).** `h3-h3a-1x`, started 2026-10-30 from the tag `h3-frozen`, was killed for memory
   at 36.6 % of the window; it counts (N was 40 before this campaign). E-49 and E-50 changed the harness's and the
   runner's memory model with byte-identical outputs; this campaign ran from `5627a20`, the merge of E-50, and the
   decision runs' resident set stayed under 0.9 GB.
2. **A grid trial was killed with the orchestrator's session (errata E5).** `h3r2-grid-h3b-l3n30q30` (created
   2026-11-02T20:57:41Z) died at about 21:11Z when the Claude desktop app was restarted: the campaign process was a
   child of the Claude Code session that had launched it and went with its process tree (launcher exit 144; not the
   harness, not a decision). It had reached the bar closing 2022-07-13T19:59:59.999Z (day 528 of 1,581, 33.4 %); no
   result file, metric or statistic was produced or read. On the user's word the row was closed `failed` with
   `TrialRegistry.complete` (21:19:41Z; the `error` column carries the facts) and the campaign was relaunched with the
   same arguments and prefix, this time in its own process session (`nohup`, `setsid`, parent `launchd`), from the
   same clean checkout: the runner reused the 37 completed trials, re-derived E0–E5, E8 and E9 from their artifacts
   (identical values), registered the retry `h3r2-grid-h3b-l3n30q30-r2` (same `params_json` and `config_hash`) and
   went on. The crashed row counts under rule R1 (§9: "crashed runs and retries, which count").
3. **Three pauses and the machine's sleep.** The orchestrator paused the campaign process with `SIGSTOP` whenever free
   disk fell under 4 GiB (the user's rule) and resumed it with `SIGCONT` when space was freed: 2026-10-31T21:55Z →
   2026-11-01T09:40Z, 11:03Z → 11:32Z and 19:17Z → 20:35Z (about 13.5 h in all); the 8 GB machine also slept with
   the lid closed for about 9 h on 2026-11-02 (`caffeinate -i` prevents idle sleep only). Neither changes a simulated
   quantity: the harness has no wall-clock dependence, and the pauses show only in the rows' `created_utc` /
   `updated_utc` stamps and in the 65 h of wall-clock for about 42 h of computation (`campaign_logs/watcher_events.txt`).
   The `updated_utc` of the 37 reused rows is the relaunch's re-analysis (21:20–21:57Z on 2026-11-02), which rewrote
   their statistics with identical values; their completion times are the next row's `created_utc`.
4. **Audit logs compressed after each run.** On the user's word ("gzip audits", 2026-11-01), every finished run's
   `audit.jsonl` was compressed in place with `gzip -6` once its registry row was `completed` and the campaign no longer
   held it open, after a SHA-256 of the original and a SHA-256 of the decompressed copy agreed; the original was then
   removed (`campaign_logs/AUDIT_GZIP_LOG.txt`, one line per file — 47 files, 25.72 GB → 2.07 GB;
   `orchestrator_scripts/h3r2_gzip_audits.sh`). Nothing
   in the campaign reads an audit log (`cts/risk/audit.py` writes it; `cts/analytics/artifacts.py`,
   `cts/validation/gate.py` and `cts/research/campaign_h3.py` list run directories by `metrics.json` and never open
   it), so no reading depended on the files' form. The partial log of the crashed run was compressed the same way
   after the campaign ended. The 47 run directories (per-bar tables, trades, fills, `metrics.json`, the compressed
   audits; 32 GB) stay on the machine under `.claude/worktrees/h3-decision-run2/artifacts/runs/` and are not committed.
   The per-bar tables followed on 2026-11-04, on the user's word, once the campaign, this gate and its evidence export
   were complete: the 47 `per_bar.csv` were compressed in place with `gzip -6 -k`, each original removed only after the
   SHA-256 of its decompressed copy equalled its own (`campaign_logs/PER_BAR_GZIP_LOG.txt`, one line per file with both
   hashes and sizes — 47 files, 26.93 GB → 2.25 GB, 0 mismatches). Nothing in the finished campaign reads a `per_bar.csv`
   after its run's analysis; since the H4 freeze (PR #26, `cts/backtest/result.py::open_artifact_text`, 2026-11-04) every
   reader opens `<name>.gz` when the plain file is absent, which is how the H4 campaign reads the twenty H3 baseline rows
   it adopts; `gunzip` restores each file byte for byte.
5. **The grid ran for H3b only.** The dry run lists both grids and both inverted runs as "conditional on survival";
   §2 runs the grid of the first qualifying variant and the second variant's only if the first fails T7. H3a did not
   qualify (E4), so its 18 points were never trials; H3b failed T7, but its own grid is the one §2 names, and no
   second grid exists to run. The inverted runs were not spent for either variant (§9: T10 only for a variant that
   reached E7 alive), which is why `E7.json` lists "T10: inverted-signal run not available" among the kill reasons —
   the consequence of the earlier kill, not a separate finding.
6. **Labels in the machine output.** `E6.json`'s title for H3b reads "27-point grid" (the gate's H1 wording) while its
   `grid_points` is 18, the §2 grid; `E4.json`'s kill reason reads "vs donchian" (H1's label) where the H3 restatement
   compares with `naive_carry`, as the gate's T6 line prints; `E6.json` carries the acceptance level "(acceptance T7:
   > 0.8)" in the H3b criterion text. None changes a value or a verdict.
7. **E5 / T8 for H3b.** The kill of E5 is the pre-registered one (positive in only one regime and below −0.5 in
   another) and does not fire: H3b is positive in four of the five market regimes. T8's acceptance rule ("none below
   −0.5") fails on `BEAR_LOW_VOL` (Sharpe −2.92 over the 3.1 % of the bars labelled so). Both are reported as the
   document states them.
8. **Two trial counts in one report.** `gate_stdout.txt` prints "registry count 78" for H3a and "87" for H3b (item 5
   of section 5 explains why); `summary.md` and `registry_export.json` carry the final 87.

## 7. What this means and what comes next (`docs/HYPOTHESIS_H3.md` §11)

* H3 is a **failed hypothesis** on the decision window under the pre-registered system: a kill fired at E4 (H3a) and at
  E6 (H3b), and T2 fails for both. The thresholds are not loosened; the grid is not used to pick a point; the test
  split is not opened; no paper-trading period is started (that path needed INCONCLUSIVE with T7 and T10 passing).
* **No baseline inherits the protocol.** Every baseline's T1 interval includes 0 (`naive_carry` [−0.469, 1.322],
  `market_ew` [−0.485, 1.432], `market_vol_targeted` [−0.779, 1.027], `btc_buy_hold` [−0.596, 1.167]) and the three
  non-carry baselines carry the registered label "long-leg price, not carry"; `market_ew` was permanently stopped by
  the envelope in April 2021 (section 3); none passes the same gate.
* **What the campaign did establish**, as pre-registered diagnostics and nothing more: the carry book collected carry
  on this universe (net funding received of about 2,200 USD on 10,000 with a positive price leg, E3), traded enough
  (T4), kept its drawdown inside the envelope (T9, max DD 5.0 % / 5.75 %), was not concentrated (E8) and did not lean on
  delistings (E9), and the buffered variant beat its mechanistic twin `naive_carry` with a difference interval above
  zero (T6). It did not survive the multiple-testing penalty of 87 program-wide trials (T2), its parameter surface has a
  cliff at `top_n` 30 → 40 at every lookback (T7), and it loses in the low-volatility bear regime (T8).
* **Open to the user:** (a) pre-register a new family (any change to the universe rule, the quantiles, the lookback, the
  sizing or the regime definitions is a new family with its own document; the observations above may be cited in its
  motivation as post-hoc, and its deflation starts at N = 87); (b) the second family of the proposal
  (`docs/decisions/next_family_proposal.md`, cross-sectional momentum on the same infrastructure); (c) stop. The
  registry has 32 unused H3 slots, which stay unused.
