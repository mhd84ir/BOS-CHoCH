# Proposal — the fourth family after H3 (2026-11-03)

**Status: items 1 and 2 of section 7 ACCEPTED by the user on 2026-11-03 ("start H4": spend validation-reading trials
on a fourth family; cross-sectional momentum). Items 3–7 proceed as recommended and are confirmed in writing on the
freeze sheet before anything is frozen, as H3's items 3 and 4 were (`docs/decisions/h3_freeze.md`). Nothing here is
pre-registered; no document exists yet; no run has been made; E-51 (the strategies) starts on this decision.** It was
written the day H3 was
closed (`docs/decisions/gate_c_h3.md`, 2026-11-03) and follows `docs/decisions/next_family_proposal.md` (2026-10-18),
whose section 2 named cross-sectional momentum "the second family on the same infrastructure".

**Recommendation in one paragraph.** If the program spends validation-reading trials on a fourth family at all — a
decision this proposal does not take for the user, section 7 item 1 — pre-register **H4: cross-sectional price
momentum on H3's universe, harness, envelope, costs and decision window**, with two consequences stated before anything
is built: (i) the deflated-Sharpe count starts at **87** and crosses **100** inside any campaign that includes a grid,
so T2 is evaluated at **p < 0.01** and requires a net annualised Sharpe of about **2.4** (if the full-window Sharpes'
spread stays near 0.5) to **2.75** (at H3's realised spread of 0.63) — H3b's 1.84, the best result the program has
produced, would fail it; (ii) therefore the realistic positive outcome of H4 is not a PASS but an **INCONCLUSIVE with
T1 passing**, which under the rule the user chose for H3 (Option A) unlocks paper trading at research scale, and the
user should decide whether that outcome is worth the trials before the family is written. The kill plan is H3's: two
decision runs first, E0 → E2 → E1 → E3 → E8 → E9 on them before anything else is spent.

---

## 1. What H3 taught that binds any next family

1. **The count.** Rule R1's `N` is 87 (39 at the H3 freeze, the failed first attempt, the 47 trials of the campaign)
   and never resets. T2's threshold is 0.05 while `N ≤ 100` and 0.01 above; a fourth family with a grid of 9 or
   more points crosses 100 (section 3), and a campaign that tries to stay at or below 100 has no slack for a single
   crash (two crashes happened in H3's campaign and both counted).
2. **The requirement, measured rather than assumed.** On the 37,944-hour decision window, with the moments of H3b's
   hourly returns (skew −0.13, excess kurtosis 15.8; the normal case differs in the second decimal):

   | `N` at the gate | threshold | spread of full-window Sharpes (sd) 0.50 | 0.63 (H3's realised) | 1.00 |
   |---:|---:|---:|---:|---:|
   | 87 (no new trial) | 0.05 | 2.03 | 2.36 | 3.28 |
   | 100 | 0.05 | 2.06 | 2.39 | 3.32 |
   | 101 | **0.01** | **2.39** | **2.72** | 3.66 |
   | 117 | 0.01 | 2.41 | 2.75 | 3.71 |
   | 135 | 0.01 | 2.44 | 2.78 | 3.76 |

   (`cts/validation/dsr.py`, the gate's own functions; the H3 document's pre-registered figures at `N` = 72 and 119
   are reproduced exactly as the check.) T1 needs a net Sharpe near 0.94 on this window; T11 is satisfied by any
   Sharpe that passes T2. The band between 0.94 and the T2 requirement is the INCONCLUSIVE band — it is wide, and H3b
   sat inside it.
3. **Rule R2's variance is now real.** `V` for every later family is the sample variance of the full-window
   Sharpes in the registry: today the 46 completed H3 rows (sd 0.63 per year, from 0.0 for `flat` to 1.90 for the
   best grid point). A family whose own rows spread more widely raises the penalty for everyone, including itself.
4. **The infrastructure is proven at decision scale.** E0 tied to the cent on both decision runs (0 funding
   mismatches over 86,800 settlements); the envelope never halted either variant; a full-window run of 237 symbols
   takes 37–106 minutes on the 8 GB machine (0.9 GB resident with E-49/E-50), writes about 0.6 GB of artifacts, and
   47 runs took 65 h of wall-clock for about 42 h of computation. A campaign must be launched in its own process
   session (errata E5), with the lid open and the charger connected, and with 4 GiB of free disk as the pause rule.
5. **The baselines under the H3 envelope are known on the decision window** (`gate_c_h3_evidence/`): `market_ew`
   (equal-weight long of the daily universe) was flattened by the daily-loss limit on 25 days between 2021-02-06 and
   2021-04-23, halted by the 15 % drawdown rule four times (February 15 and 23, March 24, April 18; resumed after 48 h
   each) and **permanently stopped by the 25 % rule on 2021-04-23** (drawdown 25.4 % from a peak equity of 18,730 USD),
   so its Sharpe 0.50 and +39.7 % are twelve weeks
   of the early-2021 alt rally followed by a flat book for four years; `market_vol_targeted` (Sharpe 0.11, negative in
   2022 and 2025) was never halted; `naive_carry` 0.42; `btc_buy_hold` 0.29. A long-only basket of these alts at full
   gross does not survive the envelope's first correction — a fact any long-biased family inherits.
6. **The decision window has been looked at**, by H3 and by H1 before it. What has been seen that bears on a
   momentum family is listed in section 5 and must be disclosed in H4's §0 exactly as H3's §0 disclosed H1.

---

## 2. Candidate families after H3

| Family | Source of return | Information already read from the decision window | Engineering on top of H3 | Verdict |
|---|---|---|---|---|
| **H4 cross-sectional momentum** (trailing 1–4-week returns across the universe, long the top quantile, short the bottom, dollar-neutral, daily decision) | price continuation across names | **none from a momentum signal**: no trailing-return rank has been computed on the window; the H3 baselines' long-only results and H1's BTC time-series results are known (section 5) | one strategy class with a new signal; everything else exists | **the pre-planned second family; recommended if item 1 of section 7 is yes** |
| A carry derivative (H3 with the grid's better point, a narrower universe, a longer lookback, carry combined with momentum) | funding | **all of it**: H3's 18-point grid, its regimes and its calendar years are known on the window; any such family is designed on the data it would be judged on | small | **not proposed**: it would be a post-hoc family on its own decision window, which the program cannot make honest by disclosure alone (the test split cannot be moved, section 6 of HYPOTHESIS_H3.md) |
| Time-series momentum per symbol on the universe (each name long or flat/short by its own trailing return, volatility-scaled) | trend per name | BTC's TSM 12-1 and Donchian were negative or flat on H1's validation split (inside this window); nothing on the other 236 names | one strategy class | a credible alternative to H4 with a worse known prior on BTC; not recommended first |
| BTC-only rules, mean reversion in regimes, machine-learned rules | — | — | — | as in the 2026-10-18 proposal: later, if at all |

---

## 3. Family H4 in outline (what the pre-registration would fix)

Everything below is the proposed primary design, to be written into `docs/HYPOTHESIS_H4.md` with the H3 document's
structure. Values marked *(assumption)* are design choices fixed before any run and justified in the document; values
marked *(calibrate)* are set by a stated procedure on the **burn-in window only** (2020-02 → 2021-01, train-only,
`H4-dev`, not counted); nothing is ever tuned on the decision window.

| Element | Proposed pre-registered rule |
|---|---|
| Universe, data, window, splits | **unchanged from H3**: the 237-symbol set, the causal daily universe (`top_n` 30 by trailing 30-day median quote volume), the decision window 2021-02-01 → 2025-05-31 with the 8,760-bar warm-up, the burn-in 2020-02 → 2021-01, the test split locked. No backfill: momentum needs closes, which the silver layer holds for every symbol of the union. |
| Signal | per universe symbol, the **close-to-close return over the trailing 21 days ending one day before the decision close** (a "21-1" rule: the most recent day is skipped to keep the one-day reversal out of the signal) *(assumption; the literature's 1–4-week band, with the skip that every cross-sectional momentum definition since Jegadeesh–Titman uses)*; computed from the hourly bars the view already exposes; a symbol without 22 completed days of data in the window has no signal and is not ranked |
| Legs (H4a `rank_momentum`) | rank the universe by signal, highest first; **long the top quantile, short the bottom quantile** (`entry_quantile` 0.2: 6 of 30), equal dollar weight within a leg, legs of equal gross, dollar-neutral, rebalanced daily at the H3 decision close — H3a's leg logic with the sign reversed (carry shorts the top) |
| Legs (H4b `rank_momentum_buffered`) | the H3b rank buffer: enter inside 20 %, leave outside 40 % *(assumption; the pre-registered second variant, as H1 and H3 had two)* |
| Sizing, research scale, envelope | **unchanged from H3**: gross = equity × min(1, σ_target / σ̂), `config/risk/h3.yaml` (the E-45 limits, the 15 % halt with resume, the 25 % stop, the 3 % daily loss), 10,000 USD; σ_target *(calibrate or carry over — section 7 item 5)* |
| Decision and fills, costs | unchanged: the 00:00–01:00 UTC close, fills at the 01:00 open, participation cap, exchange step sizes on; taker 0.04 %, 2 bp slippage, funding at every settlement at the mark; multipliers 0.5 / 1 / 2 / 3 |
| Baselines | **the five H3 baseline rows adopted** (`h3r2-base-{flat,market_ew,market_vol_targeted,naive_carry,btc_buy_hold}-{0.5x,1x,2x,3x}`: the same universe, window, envelope and costs, already validation-reading trials in the registry; the runner's `adopt` mechanism exists for runs without parameter overrides) — no new baseline trial and no new reading *(section 7 item 4)*; T6's comparison set for H4: `market_ew` (passive exposure) and **`naive_momentum`** *(assumption: the mechanistic twin — long every universe name with a positive 21-1 return, short every name with a negative one, equal weights, no ranking — one new baseline trial at 1× plus its three cost re-runs, or none if the user prefers T6 against `market_ew` and `market_vol_targeted` only)* |
| Grid (fragility only, counted on the decision window) | lookback {7, 14, 28} days × `top_n` {20, 30, 40} × quantile {20 %, 30 %} = 18 points per variant, the skip day fixed; run on the burn-in first (E6 kill only) and on the decision window for the first qualifying variant only; never a selection |
| Regimes (T8) | H3's: the BTC classifier (market) and the funding regime; the calendar years for E5 |
| Thresholds | the thirteen values unchanged, H3's restatements of T4, T6 (with H4's baselines), T9 (both readings) and T8 kept; rules R1 and R2; expectancy as a ratio of sums |
| E3 | **H1's reading, which cannot be loosened**: funding paid > 50 % of gross PnL, or structurally paying (net funding paid > 0 and paying at ≥ 50 % of the settlements held through) — a momentum book is long recent winners, which tend to carry positive funding, so it *pays* carry by construction; E3 is a genuine risk for H4 and the burn-in must show how much (section 5). H3's restatement (net funding received > 0) does not apply: H4 does not claim to collect carry |
| Kill order | E0 (harness sanity on the adopted `btc_buy_hold` row's hand check, already done, plus the funding identity of the H4a decision run) → the two decision runs → E2 → E1 → E3 → E8 → E9 → E4 → E5 → the decision-window grid of one variant → E6 → inverted → E7 → the gate |
| Trial budget (validation-reading) | decision runs 2; baselines adopted 0 (+ 4 if `naive_momentum` is added); cost re-runs of the decision runs 6; grid 18 for one variant; inverted ≤ 2: **26 to 30 new trials**, `N` at the gate **113 to 117** → **T2 at 0.01 for every H4 gate evaluation**; ceiling for H4: 60 (the slack for crashes and retries) |
| What INCONCLUSIVE unlocks | Option A carried over from H3 §11 (paper trading at research scale for 12 months, test split locked, no live path) *(section 7 item 6)* |

---

## 4. Data and engineering

**Data.** Nothing new. The silver layer of the main checkout holds the 1 h klines, mark klines and funding of the
237-symbol union for 2020-01 → 2025-05 (the H3 data manifest `6a65117b…`); the momentum signal reads closes the
`CloseView` already binds to the close. The test partition is untouched.

**Engineering (task numbers continue the E-series).**

| Task | Scope | Size |
|---|---|---|
| **E-51 `rank_momentum` strategies** | `cts/strategies/momentum.py`: the 21-1 trailing-return signal from the view's bars (causal: bars at or before the close, the last day skipped), H4a and H4b over the existing leg, buffer and weight code of `carry.py` (factor the leg logic out or subclass), `naive_momentum`; `config/strategies/rank_momentum*.yaml`; causality, determinism and golden tests like `tests/test_portfolio_strategy_runs.py`; the runner's variant table and labels | one session (the signal is ~80 lines; the rest is wiring and tests) |
| **E-52 the H4 document and its calibration** | `docs/HYPOTHESIS_H4.md` with H3's structure (§0 provenance incl. section 5 below, §2 the grid, §3 sizing, §8 thresholds and the E3 reading, §9 budget with `N` = 87 and the 0.01 threshold stated, §11 Option A, §12 the burn-in record), the twelve burn-in calibration runs under `H4-dev` (train-only, `reads_validation = 0`, registered), the burn-in grid (36 train-only), the pre-flight under the envelope; `config/preregistration_h4.json` at the freeze | one to two sessions plus ~12 h of burn-in compute |
| **E-53 freeze and campaign** | the freeze sheet (as `h3_freeze.md`), the tag, the `--dry-run`, the campaign from a clean detached checkout in its own process session, the gate, `docs/decisions/gate_c_h4.md` | the campaign: 26–30 runs ≈ 25–35 h of compute, 2–3 days of wall-clock on this machine |

Nothing touches live trading; the three live-disable points stay.

---

## 5. Provenance: what has already been seen on the decision window, and the honest prior

**To be disclosed in H4's §0, as H3's §0 disclosed H1.** H4 is designed after H3's campaign read the whole decision
window. What that reading says that bears on a momentum rule:

- The passive long-only basket of the universe (`market_ew`) made +39.7 % in twelve weeks of early 2021 and was then
  permanently stopped by the envelope (April 2021); volatility-targeted, it made 1.8 % over 4.3 years with a negative
  2022 and 2025. A dollar-neutral
  momentum book does not inherit the market's direction, but it inherits the 2022 bear and the 2025 drawdown as
  regimes, and T8/E5 will read them.
- The registered label "the long leg is a reversal of sold-off names" appears on the H3 baselines' reports. It is
  **mechanical** for a long-only book — the label fires on three or more names held on one side for ≥ 90 % of
  their bars, which every name of a long-only book is — and carries **no information about price reversal** on the
  window. No trailing-return statistic of any name has been computed on the decision window by anything in the
  program.
- H1's record on 2024-02 → 2025-05 (inside this window), on BTC alone: time-series momentum 12-1 Sharpe −0.71, Donchian
  20/55 0.09, buy-and-hold 0.60 (`docs/decisions/gate_c.md`). Trend on BTC was absent in that span; cross-sectional
  momentum across 30 alts is a different statistic, but the prior for a trend family on this window is not improved
  by what is known.
- H3's calendar years (2022 flat, 2025 negative for both carry variants) are a statement about carry, not momentum;
  they are disclosed because the designer knows them.

**The honest prior.** (a) Published evidence on cross-sectional crypto momentum is strongest for 2017–2020 and
contested afterwards *(assumption; the program has not reviewed the literature and will not cite it as evidence)*;
on a window that starts in 2021 the prior for a net Sharpe above 2.4 is low, and the prior for a Sharpe in the
INCONCLUSIVE band (0.94 to 2.4) is where most of the probability sits if the effect exists at all. (b) Costs: a 21-day
signal turns over far less than a 3-day carry signal (H3b: 33 book-turns per year, fees and slippage 8.6 % of capital
over the window), so E2 is less likely to be the first kill than it was for H3. (c) Funding: a momentum book pays
carry structurally when winners carry positive funding; if the paid share of gross exceeds 50 % or the book pays at
≥ 50 % of its settlements, E3 kills under H1's reading, and the burn-in will show whether the mechanics alone put H4
near that line. (d) Concentration: momentum legs chase the names that moved most, so E8 (top three names ≤ 50 % of net)
is a real kill for H4, not a formality. (e) A FAIL at E2/E1/E3 after the two decision runs costs 2 trials and leaves
`N` = 89 for whatever comes next; a full campaign that ends INCONCLUSIVE costs 26–30 and leaves `N` ≈ 115.

---

## 6. What this proposal does not decide

Real capital and the user's risk tolerance (plan L.15; research settings only); the live path (none exists; Option A
is paper trading); whether a fifth family follows; any change to the universe rule, the costs or the envelope (each
would be a different family); the literature review the prior above declines to assert.

---

## 7. Decisions needed from the user before any code is written (E-51 waits on 1–4; E-52 on all)

1. **Spend validation-reading trials on a fourth family at all?** The arithmetic of section 1: `N` crosses 100
   inside the campaign, T2 is at 0.01 and requires about 2.4–2.75 net; the realistic positive outcome is an
   INCONCLUSIVE with T1 passing and the paper-trading path, not a PASS. The alternative is to stop the family search
   here and keep the program's record as it stands (H1 FAIL, H2 withdrawn, H3 FAIL). *(The proposal recommends
   proceeding only if the user values the paper-trading outcome; it does not recommend spending the trials for a PASS
   that the power statement says is improbable.)*
2. **Which family.** Cross-sectional momentum as the pre-planned second family (recommended), or time-series momentum
   per symbol (credible, worse known prior), or neither. A carry derivative is not offered (section 2).
3. **Budget shape.** Two variants + 18-point grid for one of them + ≤ 2 inverted (26–30 new trials, `N` ≤ 117), or one
   variant (≤ 23, `N` ≤ 110). Staying at or below `N` = 100 (one variant, a 9-point grid, no inverted, 13 trials, zero
   slack) is possible on paper and not recommended: one crash moves the threshold anyway. *(Recommended: two variants;
   the second variant is cheap and H3 showed the buffer matters.)*
4. **Adopt H3's baseline rows** (`flat`, `market_ew`, `market_vol_targeted`, `naive_carry`, `btc_buy_hold`, all cost
   levels) as H4's baselines instead of re-running them (20 trials saved; nothing new is read), and whether to add the
   `naive_momentum` twin (4 trials) for T6. *(Recommended: adopt; add the twin.)*
5. **Envelope and sizing.** Carry `config/risk/h3.yaml` and H3's σ_target unchanged (comparability across families;
   the burn-in only confirms the pre-flight), or recalibrate σ_target by H3 §3.2's procedure on H4's burn-in basket.
   *(Recommended: carry over unchanged; a different σ_target is a different risk budget, not a different hypothesis.)*
6. **What INCONCLUSIVE unlocks.** Option A (paper trading at research scale, 12 months, test split locked, no live
   path) carried over as written in H3 §11, or Option B (INCONCLUSIVE closes the family). *(Recommended: A, as decided
   for H3; it is the only path on which H4's most likely good outcome produces evidence.)*
7. **The primary configuration's principle.** The 21-1 signal, quintile legs, daily decision, the 20/40 buffer for
   H4b and the grid axes of section 3 — to be fixed in the document before any run and justified there, never tuned
   on the decision window. *(Recommended as written; alternatives the user may prefer: 28-1, or a weekly decision
   day instead of the buffer.)*

Items 1–4 decide whether E-51 starts; items 5–7 can wait until E-52's draft, but every one of them must be in the
document before the freeze or not at all.
