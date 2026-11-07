# Gate C decision — hypothesis family H5 (`tsm_vol_scaled` / `tsm_vol_scaled_banded` on the 237-symbol USDT-M perpetual set, 1 h): closed before the freeze

**Decision: H5 is closed before the freeze (the user, 2026-11-07; `docs/decisions/h5_freeze.md` A2, option (i)).** Both
pre-registered variants fire **E6 on the burn-in grid** under the document's §2 and §8 reading, the reading that killed
H4b on 2026-11-04 (`docs/decisions/h4_freeze.md` A2): H5a with a plateau score of **0.598** (< 0.6) and **six cliffs**,
the largest **88.3 %** of the grid maximum 1.935; H5b with **six cliffs**, the largest **65.6 %** of the grid maximum
2.213 (plateau 0.703). So **no variant qualifies for a decision-window run; no validation-reading trial was spent; rule
R1's count stays 88; the document was never frozen** (`registered_utc` stays unset, no `config/preregistration_h5.json`,
no tag, no decision-window run, no gate on a decision window). Under `docs/HYPOTHESIS_H5.md` §11 this is a **FAIL** ("a
kill at E1–E9, including E6 on the burn-in grid"; "The variant is closed, and the family when both variants are"): Stage
5 and the paper-trading path of §11 are not unlocked, and the test split stays locked. **This record applies a rule. It
is not a measurement of whether the family has an edge: no H5 strategy, universe or signal has read a bar of the
decision window (2021-02-01 → 2025-05-31) or of the test split.**

| Item | Value |
|---|---|
| Burn-in campaign | 2026-11-06T21:39:14Z (first row) → 2026-11-07T00:24:59Z (last row closed), E-55, trial prefix `e55-campaign`; 58 registry rows, all `completed`, under `H5-dev`; 10,315 s of wall-clock, 8,654 s of CPU, 541 MB maximum resident set (`docs/HYPOTHESIS_H5.md` §12) |
| Code | commit `903440e`, a clean detached checkout (every row's `git_sha` is `903440ef…` without `-dirty`), the main checkout's interpreter (Python 3.13.16, `macOS-27.2-arm64`) |
| Command | `scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H5-dev --trial-prefix e55-campaign --risk-config config/risk/h5.yaml --execution-config config/execution/h5_research.yaml --spend-after-early-kill --grid always --inverted always` with the data, registry and artifacts directories (`docs/HYPOTHESIS_H5_calibration/run_campaign.sh`) |
| Data | the shared research store, read only, the 237-symbol union; `data_manifest_hash` `e55175ae…` for every one of the 58 rows |
| Window | the §8.1 burn-in window 2020-02-01T00:00:00.000Z → 2021-01-31T23:59:59.999Z: 8,784 hourly bars, 366 decision days, split `train`, `reads_validation = 0`, warm-up 2,400 bars, exchange step sizes off |
| Grid | §2: `signal.lookback_days {7, 14, 28} × universe.top_n {20, 30, 40} × volatility.lookback_days {30, 60}`, 18 points per variant, 36 train-only trials; skip day, band and basket estimator fixed; the primary (21, 30, 30) is not a grid point |
| Universe, costs, envelope | H3's universe rule and costs; `config/execution/h5_research.yaml` (100,000 USD research scale, `bae6186d…` at 1×); `config/risk/h5.yaml` (`e6e5d76f…`, H3's file with the two USD caps at 15,000) for every row |
| Strategy configs | `tsm_vol_scaled` `8e14c198…`, `tsm_vol_scaled_banded` `01a8e892…` (the §12 hashes; the grid points carry their own) |
| Registry | **88 validation-reading trials of every family, before and after** (rule R1); H5 has spent **0 of its 60**; no row under `H5`; 69 train-only rows under `H5-dev`, counted nowhere |
| Evidence | `docs/HYPOTHESIS_H5.md` §2, §8, §11, §12; `docs/decisions/h5_freeze.md` A2; `docs/HYPOTHESIS_H5_calibration/`: `campaign_e55.txt` (the runner's stdout, its `summary.md`, the gate on the train-only inputs, the values behind every kill), `gate_report_e55_burnin.json`, `outputs_e55.txt`, `funding_regime_e55.txt`, `power_dsr_h5_e55.txt`, `registry_rows_e55.json`, `e54_smoke_runs.txt` |
| Bootstrap file | `config/registered_trials_h5_dev.json`: the 69 train-only rows with E-45's stripping, built by `docs/HYPOTHESIS_H5_calibration/build_registered_trials_e56.py`, imported at bootstrap like every `config/registered_trials_*.json`; a fresh registry's `count_all()` stays 88 and `count_all(all_splits=True)` rises from 206 to 275 |

## 1. Trials spent

| Purpose | Count | Trials |
|---|---:|---|
| **validation-reading** (rule R1, and against H5's ceiling of 60) | **0** | none; no row exists under `H5` |
| train-only, E-55's calibration (`calibration`) | 9 | `e55-calibration-*` (§12.1), 2020-07-01 → 2020-12-31 |
| train-only, E-55's burn-in campaign | 58 | `e55-campaign-*` (§12.2): 2 `research`, 3 `baseline`, 15 `cost_sensitivity`, 36 `plateau` (the burn-in grid), 2 `inverted_signal` |
| train-only, E-54's smoke runs (`integration`) | 2 | `e54-tsm_vol_scaled-smoke`, `e54-tsm_vol_scaled_banded-smoke`, 2020-08-01 → 2020-10-31, code `5381ca3` (`e54_smoke_runs.txt`), restored from a copy of the E-54 worktree's scratch registry |
| **Total under `H5-dev`, train-only** | **69** | 67 + 2, every one `reads_validation = 0`, `completed`, window end no later than 2021-01-31T23:59:59.999Z; **counted nowhere** |

Rule R1's count is **88** (H1's 39, H3's 48, H4's 1). §9 planned 20 trials without a grid, 38 with one and 40 at most (`N`
108 / 126 / 128); the closure leaves `N` at 88.

## 2. The burn-in grid and E6: both variants fire

**The rule as pre-registered.** `docs/HYPOTHESIS_H5.md` §2: on the burn-in, a cliff (an adjacent-point drop larger than 30
% of the grid's maximum net Sharpe) or a plateau score below 0.6 kills the variant; E6 on the burn-in is a kill only, and
the burn-in cannot pass T7. §8's E6 row and §8.1's `e6_plateau_score_min 0.6` say the same. The plateau score is the mean
over the 18 Sharpes divided by their maximum; adjacency is along one axis. The rule is H3's frozen text carried over by
H4's and H5's documents (H3 §2, H4 §2). The grid was run as §9 prescribes, on §2's axes, which proposal §3 fixed before
any run; nothing was tuned (`docs/decisions/h5_freeze.md` A2).

Net Sharpe, twelve months, 1× (`docs/HYPOTHESIS_H5_calibration/campaign_e55.txt` E6; `docs/HYPOTHESIS_H5.md` §12.2; the
sheet's A2). Columns are `universe.top_n` / `volatility.lookback_days`; **bold** is the grid maximum:

| net Sharpe | 20 / 30 | 20 / 60 | 30 / 30 | 30 / 60 | 40 / 30 | 40 / 60 |
|---|---:|---:|---:|---:|---:|---:|
| H5a `tsm_vol_scaled`, 7 days | 0.194 | 0.226 | 0.312 | 0.343 | 0.272 | 0.322 |
| H5a, 14 days | 1.778 | **1.935** | 1.712 | 1.784 | 1.703 | 1.762 |
| H5a, 28 days | 1.567 | 1.723 | 1.307 | 1.480 | 1.136 | 1.275 |
| H5b `tsm_vol_scaled_banded`, 7 days | 0.538 | 0.493 | 0.855 | 0.743 | 0.889 | 0.893 |
| H5b, 14 days | 1.598 | 1.875 | 2.054 | 2.194 | 1.958 | 2.134 |
| H5b, 28 days | **2.213** | 2.150 | 1.997 | 2.021 | 1.666 | 1.734 |

| | H5a | H5b |
|---|---|---|
| Grid maximum, at (lookback, `top_n`, volatility) | 1.935, at (14, 20, 60) | 2.213, at (28, 20, 30) |
| Plateau score (kill below 0.6) | **0.598 → fires** | 0.703 |
| Cliffs (kill above 30 % of the maximum) | **six → fires** | **six → fires** |
| The six cliffs, each 7 → 14 days, at (`top_n`, volatility) 20/30, 20/60, 30/30, 30/60, 40/30, 40/60 | 81.9 %, **88.3 %**, 72.3 %, 74.5 %, 74.0 %, 74.5 % | 47.9 %, 62.5 %, 54.2 %, **65.6 %**, 48.3 %, 56.1 % |
| Largest step 14 → 28 days | 29.3 %, (14, 40, 30) → (28, 40, 30) | 27.8 %, (14, 20, 30) → (28, 20, 30) |
| Largest step along `top_n` · along the volatility lookback | 13.5 % · 8.9 % | 20.6 % · 12.5 % |

**Where the cliffs fall.** Every cliff of both variants is one of the six steps of the first axis between the 7-day and the
14-day lookback. No other step of either grid exceeds 30 %. The plateau scores, the cliff count and each drop above were
recomputed for this record from the 36 Sharpes printed in `campaign_e55.txt` and agree with the runner's values.

**The reading.** §2's rule makes no distinction by axis, by distance from the primary or by size: a cliff on the burn-in
grid kills the variant. H4b was killed by the same words on 2026-11-04, with one cliff of 30.4 % on the 14 → 28 step
(`docs/decisions/h4_freeze.md` A2). The sheet's A2 stated three facts that bear on the reading, none of them a reason by
itself, and they stay on the record: the cliffs lie on the far end of the axis from the primary, while H4b's lay across
its primary; the rule is relative to the grid's maximum, so at a maximum near 2 the line is 0.6 of Sharpe, on twelve
months whose standard error per run is about 1.0, and no test of the difference between adjacent runs has been made; and
§2's rule draws no such distinctions. **A re-run at the same axes, code, configuration and data reproduces the grid**
(sheet A2; the campaign's byte-identity method is `docs/BACKTEST_PROTOCOL.md` §11.7), so the result is known in advance of
any decision-window trial; no re-run was made for this record and none is needed.

**On the machine output.** `campaign_e55.txt`'s summary names E3 as each variant's first kill, because the development
flags ran every stage in the campaign order, and E6's title reads "27-point grid", a cosmetic wording inherited from H1's
functions (the grid has 18 points). **Only E6 is pre-registered to act on the burn-in** (§0, §6, §12.2).

## 3. The other burn-in facts (train-only; not evidence about the decision window)

**Every line of this section is a train-only fact about 2020-02 → 2021-01 at this family's mechanics. None is evidence
about the decision window, none decided anything, and a kill named here fired as mechanics only.** Twelve-month campaign
at 1× unless stated, about 1.0 of standard error on an annualised Sharpe (§12.2, `campaign_e55.txt`, `outputs_e55.txt`,
`gate_report_e55_burnin.json`).

| Train-only fact | H5a `tsm_vol_scaled` | H5b `tsm_vol_scaled_banded` |
|---|---|---|
| Net return · net Sharpe · max DD | +5.72 % · 1.120 · 3.55 % | +8.89 % · 1.783 · 2.87 % |
| **E3** rule (b), H1's reading: net funding paid · paying share of the in-position settlements | 1,013.53 USD · **60.3 %** of 24,582: fires | 880.01 USD · **66.7 %** of 14,720: fires |
| The two legs' net funding: **the long leg pays, the short leg receives** | long −1,491.36, short +477.82 USD | long −1,155.53, short +275.52 USD |
| **E4**: against `market_vol_targeted` **2.093** and `naive_tsm` **1.033**; the Sharpe-difference CI against the twin | below the passive book, above the twin; [−0.232, 0.409]: fires | below the passive book, above the twin; [0.118, 1.438]: fires |
| **E8**: the top three's share of net | BTC, ETH, ADA **41.7 %**: passes | BTC, ADA, WAVES **32.8 %**: passes |
| **T9**: (a1) USD PnL additive · (a2) returns compounded · observed; halts | 7.42 % · 6.95 % · 3.55 %; 0: passes | 5.62 % · 5.30 % · 2.87 %; 0: passes |
| Per-name target notional, median · BTC · ETH | 300.32 · 559.45 · 343.99 USD, BTC and ETH never below their minimums | 398.79 · 664.04 · 509.24 USD, likewise |
| Dust: skipped below the exchange minimum, share of attempted orders | **25.3 %** (2,301 of 9,094) | **8.2 %** (470 of 5,747) |
| The participation cap: rejected, share of the traded notional | 127,609 USD, **16.3 %** | 241,956 USD, **22.4 %** |
| Turnover per day of the initial equity · book-turns per year · gross mean | **2.14 %** · 7.82 · 7.9 % | **2.94 %** · 10.75 · 5.9 %: **the plain band raises turnover** on a smaller book, with 38.9 % of the signalled name-decisions banded |
| The funding identity (payment = position × mark × rate); E0 | 0 mismatches over 24,582 settlements; ties to the cent | 0 mismatches over 14,720 settlements; ties to the cent |
| The rest of the gate on these inputs | E5 fires (the funding rule, on 12 `LOW_FUNDING` decisions), E7 fires (T1, T2, T11), T7 and T8 fail; E0, E1, E2, E8, E9, T4, T5, T9, T10 pass; prints FAIL | E5 and E7 fire (T2, T11), T7 and T8 fail; the same passes; prints FAIL, as any gate on a twelve-month burn-in with `N` = 88 would |

* **The warm-up fact.** A warm book at a window's start needs (60 + 31) × 24 = **2,184** warm-up bars: 60 days of history
  for the universe and 31 closes for the volatility (`e54_smoke_runs.txt` note 1; §12). The 2,400 of the burn-in clear
  that, but the store starts in 2020-01, so the campaign holds 31 days before its window: the first universe forms in
  March 2020, the first warm decision is 2020-03-31, and the universe stands at 30 from 2020-08-29.
* **The pre-flight's actions (§12.3; twelve months, H5a / H5b).** No halt, resume, stop or daily-loss flatten on any H5
  strategy run, and no per-asset, order, leverage or liquidity reduction; `btc_buy_hold` exercised the rules (2 risk
  flattens, 26 risk-reduce decisions). Exercised: funding-cap refusals 9 / 5, abnormal-volatility refusals 35 / 39,
  minimum-order refusals 692 / 113, participation clips 576 / 782, one forced close each (`LENDUSDT`, +0.6 % / −0.06 % of
  |net|). Recorded and not applied by design (`hedged_book = False`): net drift up to 7.9 % / 7.5 % of equity,
  BTC-equivalent exposure above 10 % on 41 / 36 decisions, up to 27.9 % / 18.0 %. The delisting window did not fire.

## 4. Operational record

1. **Nothing was run for this record.** E-56 read the committed files of E-54 and E-55, built the bootstrap file and wrote
   text; it ran no backtest and read no market data.
2. **The calibration and the campaign ran from a clean detached checkout of `903440e`** (`git diff 903440e -- cts scripts
   config` empty through E-55's text, §12), with the artifacts and the registry directed into the E-55 worktree. The Mac
   slept during two calibration runs (§12); no simulated quantity depends on wall-clock.
3. **Scratch registries, not the program's.** E-55's rows were written to `.claude/worktrees/e55-h5-document-ebff66/state/trials.db`,
   bootstrapped at 88, and exported to `registry_rows_e55.json`; E-54's two to
   `.claude/worktrees/e54-tsm-458cb0/state/trials.db` (208 rows, 88 validation-reading), which still existed at the
   closure and was read through a copy. `count_all()` stayed 88 in both. The main checkout's `state/trials.db` was not
   touched; it takes the 69 rows at its next bootstrap.
4. **No decision-window or test-split read.** Every one of the 69 rows has `reads_validation = 0` and a window end no later
   than 2021-01-31T23:59:59.999Z (`tests/test_h5_preregistration.py`). The document still parses as a draft, so both
   harnesses go on refusing a validation-reading trial under `H5` and `H5-dev` before registration (§6).
5. **The artifacts are not committed.** The run directories (`artifacts/runs/e55-*`, 6.6 GB) and `artifacts/experiments_h5/`
   stay in the E-55 worktree, and `artifacts/runs/e54-*` in the E-54 worktree, until those worktrees are removed (the
   sheet's D5). After that the record is the committed files above, and a re-run from `903440e` reproduces the run
   directories.
6. **No errata file.** `docs/HYPOTHESIS_H5_ERRATA.md` is for deviations after a freeze, and there was no freeze.

## 5. The user's decisions

| Date | Decision | Source |
|---|---|---|
| 2026-11-06 | Items 1–5 of the proposal's §7 ("yes, as recommended"): spend validation-reading trials on a fifth family on the cheap-kill understanding of §5 (g); time-series momentum per symbol; two variants; the 100,000 USD research scale with `config/risk/h5.yaml`; the baselines | `docs/decisions/h5_proposal.md` status block, §7; `docs/decisions/h5_freeze.md` A1, A2 |
| 2026-11-06 | The baseline decision, on E-54's finding that the adoption guard refuses another family's rows under H5's files: **keep the guard and run H5's baselines at the H5 scale**, three baselines, nothing adopted | `docs/HYPOTHESIS_H5.md` header, §5; `docs/decisions/h5_freeze.md` A3 |
| 2026-11-07 | **Sheet A2, option (i): «قاعده بماند، ببند»** ("the rule stands — close it"), relayed and recorded by the orchestrator session | `docs/decisions/h5_freeze.md` A2 |

The option as the sheet worded it:

> **(i) The rule stands.** Both variants are killed on the burn-in and spend no validation-reading trial. **H5 closes
> with `N` = 88**, its record the document, §12 and `docs/decisions/gate_c_h5.md` as a FAIL at E6 on the burn-in; T2's
> threshold for any later family stays 0.05 until the count passes 100. E-56 is then a closure and not a campaign (Part
> E). The trial budget is not spent, the proposal's cheap-kill understanding of §5 (g) is met at a cost of zero, and the
> question "does per-name trend exist on this universe after 2021?" stays unasked.

Items 6 and 7 of the proposal's §7 were never decided, and neither were the sheet's A4–A8 and Parts B–E; A2 makes them
moot. Restoring the train-only rows of Part D is a step of the closure itself (Part E), not a further decision.

## 6. What this means and what comes next (`docs/HYPOTHESIS_H5.md` §11)

* **H5 is a failed hypothesis in the sense §11 defines, at E6 on the burn-in, before any read of the decision window.**
  The thresholds are not loosened, the test split is not opened and no paper-trading period is started.
* **Nothing is known about the decision window from H5.** "Does per-name trend exist on this universe after 2021?" stays
  unasked. The kill says this family's construction is fragile to its lookback under the pre-registered measure on the
  burn-in; it does not say the family has no edge, and the Sharpes of §2 and §3 are not evidence that it has one.
* **No baseline inherits the protocol.** §11's inheritance reads a baseline's result on the decision window, and H5's three
  baselines were never run there; their burn-in rows decide nothing.
* **The two pending blocks of the document are moot:** Option A (§11, what INCONCLUSIVE unlocks) and the primary
  configuration's principle (§2) were never decided. No outcome of H5 can reach either, and their text stays as the
  draft's record.
* **The program after five families:** H1 FAIL (Gate C), H2 withdrawn, H3 FAIL (E4 / E6 / E7), H4 FAIL (E8), **H5 closed
  before the freeze at E6 on the burn-in**. Rule R1's count is **88**. It is program-wide and never resets, so a later
  family starts there and **T2's threshold stays 0.05 until the count passes 100**: its thirteenth validation-reading
  trial takes the count to 101 and T2 to 0.01. E6 on the burn-in has now acted twice, on H4b and on both variants of H5.
* **H5's burn-in grid has now been read: a family built from it (a 14-day lookback, a banded variant chosen for its 2.2)
  is a post-hoc family on the burn-in that defeats the E6 rule and is not offered**, as `docs/decisions/gate_c_h4.md` §7
  said of anything derived from H3's or H4's decision-window results. The sheet's A2 (iii), the same move inside the
  family, was not taken.
* **Open to the user:** pre-register a sixth family on a different mechanism, or stop the family search here and keep the
  program's record as it stands. H5's 60 slots stay unused.
