# Proposal — the fifth family after H4 (2026-11-06)

**Status: items 1–5 of section 7 ACCEPTED by the user on 2026-11-06 ("yes, as recommended": spend validation-reading
trials on a fifth family on the cheap-kill understanding of section 5 (g); time-series momentum per symbol; two variants;
the 100,000 USD research scale with `config/risk/h5.yaml`; the baselines of section 3 with `market_vol_targeted` and
`naive_tsm` run at the H5 scale). Items 6 and 7 proceed as recommended and are confirmed in writing on the freeze sheet
before anything is frozen, as H4's were (`docs/decisions/h4_freeze.md`). Nothing here is pre-registered; no document
exists yet; no decision-window run has been made; E-54 (the strategies) started on this decision.** It was written two
days after H4 was closed (`docs/decisions/gate_c_h4.md`,
2026-11-04) and follows `docs/decisions/h4_proposal.md` (2026-11-03) and `docs/decisions/next_family_proposal.md`
(2026-10-18), whose candidate tables both named *time-series momentum per symbol* as the credible alternative to the
cross-sectional families. Every number below is measured (source named) or a labelled assumption; nothing is a backtest
result of the proposed family, which has not been run anywhere.

**Recommendation in one paragraph.** The arithmetic of section 1 is harsher than it was for H4 and the user should read
it before anything else: rule R1's count is **88**, any outcome that is not a kill crosses **100** (the grid T7 needs is
required for INCONCLUSIVE as well as for PASS), so T2 is evaluated at **p < 0.01** and requires a net annualised Sharpe of
about **2.4 to 2.75**; and the one run H4 made showed that **E8 is, for a diversified book with a small net PnL, a Sharpe
test in disguise** (item 4): a fifth family with a true Sharpe below about 1 will very probably die at E8 or T1 whatever
its mechanism. If the program spends validation-reading trials on a fifth family at all — a decision this proposal does
not take for the user — pre-register **H5: time-series momentum per symbol, volatility-scaled, on H3's universe,
harness, costs and decision window**, at a **research scale of 100,000 USD** (a directional vol-targeted book is dust at
10,000 USD, item 5), with the kill plan of H3 and H4 and the expectation, stated here so that it is not a surprise, that
the most likely outcome is a kill after the two decision runs at a cost of two trials (`N` → 90). Betting against
volatility (a low-volatility family) is the second candidate and is confounded with carry on this window; short-horizon
reversal is excluded by cost arithmetic; a positioning family needs data that starts in 2021-12 for most names; anything
derived from H3's or H4's decision-window results is a post-hoc family and is not offered.

---

## 1. What four families taught that binds any fifth

1. **The count, and where it crosses 100.** Rule R1's `N` is **88** (H1's 39, H3's 48 — the failed first attempt and the 47
   rows of its campaign — and H4's 1: `docs/decisions/gate_c_h3.md` §1, `docs/decisions/gate_c_h4.md` §7;
   `cts/validation/registry.py::count_all` and `count` per family on a fresh bootstrap) and never resets. T2's
   threshold is 0.05 while `N ≤ 100` and 0.01 above. Under `docs/HYPOTHESIS_H4.md` §11 (H3 §11 is the same) an
   **INCONCLUSIVE needs T4–T10 to pass, T7 among them, and T7 is read from the decision-window grid of the qualifying
   variant** (18 trials) — so every outcome of a fifth family other than a kill or a T4–T6/T8–T10 failure reaches `N > 100`
   and is judged at 0.01. Staying at or below 100 is not a design option; it is only what a kill after the first runs
   leaves behind.
2. **The requirement, recomputed at `N` = 88.** On the 37,944-hour decision window, with the moments of H3b's hourly
   returns (skew −0.13, kurtosis 15.8; `cts/validation/dsr.py`, the gate's own functions;
   `docs/decisions/h5_proposal_evidence/power_dsr_h5.py` and its output `power_dsr_h5.txt`, reproducing
   `docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py` (C) from the committed registry files alone):

   | `N` at the gate | threshold | spread of full-window Sharpes (sd) 0.50 | **0.63 (realised, 47 rows)** | 1.00 |
   |---:|---:|---:|---:|---:|
   | 88 (no new trial) | 0.05 | 2.03 | 2.35 | 3.28 |
   | 100 | 0.05 | 2.06 | 2.38 | 3.32 |
   | 101 | **0.01** | **2.39** | **2.71** | 3.66 |
   | 120 (two variants, one grid, section 3) | 0.01 | 2.42 | 2.75 | 3.72 |

   T1 (bootstrap CI above zero) needs a net Sharpe near **0.94**; T11 needs about **1.2** at these counts and is
   satisfied by anything that passes T2. The INCONCLUSIVE band is 0.94 to about 2.7. In four families one variant has
   been inside it (H3b, 1.84) and none above it.
3. **Rule R2's variance is the registry's.** `V` is the sample variance of the full-window Sharpes of every committed
   validation-reading row that spans the window: today **47 rows** (H3's 46 and `h4-h4a-1x`), sd **0.63** per year, from
   0.00 (`flat`) to 1.99 (`h3r2-h3b-0.5x`). A fifth family's own rows enter it as they complete.
4. **E8 is a Sharpe test in disguise for a diversified book.** E8 kills when the top three names' signed nets exceed
   50 % of the book's net. H4a's book was *not* concentrated in any portfolio sense — HHI 0.012, 81.5 effective names,
   92 names positive against 96 negative — yet three names were **67.1 %** of its net, because the net
   was small: **+1,616 USD on 10,000 over 4.3 years (Sharpe 0.70)** against per-name contributions of several hundred
   USD each (`docs/decisions/gate_c_h4.md` §4). H3b, with +4,796 USD (Sharpe 1.84), passed E8. The
   ratio's denominator is the net; its numerator is the dispersion of per-name outcomes, which no sane design can make
   small. **E8's level cannot be loosened** (`docs/HYPOTHESIS_H4.md` §8.1: the gate refuses a family whose kill level is
   looser than H1's). The consequence for any fifth family: unless its net return is large relative to its best three
   names — in practice a Sharpe well above 1 — the first decision run ends it at E8, as H4's did. This is not an argument
   against E8; it is the honest statement of what the pre-registered system now does to a weak-but-real edge.
5. **A directional vol-targeted book is dust at the 10,000 USD research scale.** The one directional vol-targeted run on
   the decision window is the adopted baseline `h3r2-base-market_vol_targeted-1x` (σ_target 5 %, the equal-weight long
   basket of the daily top 30): mean gross exposure **5.9 % of equity**, maximum 17.8 % (its registry row,
   `gross_exposure_fraction_mean` / `_max`), i.e. **588 USD spread over 30 names ≈ 20 USD per name** (59 USD at the
   maximum), against exchange minimums of 50 USDT (BTCUSDT), 20 USDT (ETH, LTC, LINK, BCH, ETC) and 5 USDT (the rest) and
   the 10 USD rebalance threshold of §3.4 (H3, H4): the book cannot hold BTC or ETH and most of its deltas are skipped. The
   hedged books ran at `f` 0.126 (H4a, 105 USD per name) and about 0.19 (H3, 158 USD) and H4a still skipped **35 %** of
   its orders as dust (`docs/HYPOTHESIS_H4.md` §3.4). Any family whose book is directional, or holds more than about
   twelve names, has to raise the research scale or it is not a book (section 3; item 4 of section 7).
6. **The infrastructure is proven and the kill-first order works.** A full-window run of 237 symbols takes 37–106 min
   on the 8 GB machine (0.9 GB resident); H4's campaign cost **one trial** because E0 → the decision run → E2 → E1 → E3 →
   E8 → E9 ran before anything else was spent (`docs/decisions/gate_c_h4.md` §1, §6). The campaign discipline (own
   process session, clean detached checkout, `--dry-run` first, the pause rule, verified gzip of the run files) is
   recorded in `docs/decisions/gate_c_h4.md` §6 and `docs/decisions/h4_freeze.md` and is reused as written.
7. **The whole decision window has now been read by four families**, including the per-name 21-1 trailing returns H4
   ranked. Section 5 lists what is known that bears on each candidate; the chosen family's §0 must disclose it, as H3's
   §0 disclosed H1 and H4's §0 disclosed H3.

---

## 2. Candidate families after H4

| Family | Source of return | Information already read from the decision window | Engineering on top of H4 | Verdict |
|---|---|---|---|---|
| **H5 time-series momentum per symbol** (each universe name long or short by the sign of its own 21-1 trailing return, inverse-volatility weights, daily decision; a no-trade band in the second variant) | trend per name, long and short | the *cross-sectional* spread of this very signal is known (H4a: Sharpe 0.70, three names; section 5); its per-name *time-series* content has been computed by nothing; BTC's 12-1 TSM and Donchian are known on 2024-02 → 2025-05 (H1, negative and flat) | one strategy class (a per-name volatility estimator and signed weights over H4's `MomentumSignal`), a twin baseline, a research-scale and envelope file for the 100,000 USD scale | **the pre-named alternative of both earlier proposals; recommended if item 1 of section 7 is yes** |
| Betting against volatility (long the lowest-realised-volatility quintile, short the highest, dollar-neutral, H4a's leg logic with a volatility signal) | a low-risk / lottery premium | **confounded with carry**: the highest-volatility names of a crypto top-30 are the names with the most positive funding in rallies, so the short leg overlaps H3's short leg to an unknown degree and the program *knows* that leg's funding income on this window (H3b received 2,185 USD net); the bear years 2022 and 2025 are known and favour the short leg | the same as H5 minus the sizing change (6 + 6 names fit the 10,000 USD scale) | **second**: honest only with a kill H3 did not need — *funding received > 50 % of gross PnL kills* (stricter than H1's E3, which the gate allows) — so that a pass could not be carry in disguise; not recommended first |
| Short-horizon cross-sectional reversal (long last week's losers, short its winners) | liquidity provision | none from a reversal statistic (H4 skipped the most recent day by design, without measuring it) | the same as H5 | **not offered on cost arithmetic**: a daily-rebalanced reversal book replaces most of both legs every day; at 6 bp per side per trade that is 0.12 % of gross per day = **44 % of gross per year**, 6.6 % of equity at `f` 0.15 against a 5 % volatility target — E2 is certain |
| Positioning / crowding (open interest, long-short ratios; Binance Vision `metrics` files, whose content the program has not inspected) | liquidation cascades, crowded books | none | a data task (a new backfill, manifest and quality flags) before any strategy | **not now**: measured today on the public bucket, the `metrics` files start **2020-09-01 for BTCUSDT but 2021-12-01 for ETHUSDT and SOLUSDT**, so a universe-wide family needs a decision window of about 2022-01 → 2025-05 (3.4 years, se ≈ 0.54, T1 needs ≈ 1.06) chosen with 2022's bear known; a different window is allowed for a new family but this one would be picked with the answer half in view |
| Derivatives of H3 or H4 (carry with momentum, momentum with position caps or risk weights, a narrower universe, a different lookback or buffer) | funding or price continuation | **all of it**: the grids, the regimes, the calendar years and E8's names are known on the window | small | **not offered**: post-hoc families on their own decision window, which disclosure cannot make honest (the test split cannot be moved) |
| BTC-only rules, mean reversion in regimes, machine-learned rules | — | — | — | as in the two earlier proposals: later, if at all |

---

## 3. Family H5 in outline (what the pre-registration would fix)

Everything below is the proposed primary design, to be written into `docs/HYPOTHESIS_H5.md` with the H4 document's
structure. Values marked *(assumption)* are design choices fixed before any run and justified in the document; values
marked *(calibrate)* are set by a stated procedure on the **burn-in window only** (2020-02 → 2021-01, train-only,
`H5-dev`, not counted); nothing is ever tuned on the decision window.

| Element | Proposed pre-registered rule |
|---|---|
| Universe, data, window, splits | **unchanged from H3 and H4**: the 237-symbol set, the causal daily universe (`top_n` 30 by trailing 30-day median quote volume), the decision window 2021-02-01 → 2025-05-31 with the 8,760-bar warm-up, the burn-in 2020-02 → 2021-01, the test split locked. No backfill |
| Signal | per universe symbol, H4's **21-1 close-to-close trailing return** (`cts/strategies/momentum.py::MomentumSignal`, the last day skipped) *(assumption: the code exists and was fixed before any momentum run read the window; the literature's 1–4-week band)*, and the symbol's **trailing 30-day realised volatility of daily closes** σ̂ᵢ, causal, from the `DailyCloseKnown` the view already binds *(assumption: 30 days, the lookback the basket estimator already uses)*; a symbol without 31 completed days has no signal and no weight |
| Weights (H5a `tsm_vol_scaled`) | wᵢ = sign(rᵢ) / σ̂ᵢ over the universe, normalised to unit gross; every universe name is in the book on one side; the book is **directional** (`hedged_book = False`: §7.3 and §7.4 of the H3 envelope apply to hedged books only, by E-45's design, and are not applied); rebalanced daily at the H3 decision close |
| Weights (H5b `tsm_vol_scaled_banded`) | as H5a with a **no-trade band**: a name is held long only while zᵢ = rᵢ / (σ̂ᵢ √(21/365)) ≥ +0.5, short only while zᵢ ≤ −0.5, else flat *(assumption; the analogue of H3b's / H4b's rank buffer — the second pre-registered variant, as H3 and H4 pre-registered two)* |
| Sizing | gross = equity × min(1, σ_target / σ̂_basket), σ̂_basket the trailing 30-day realised volatility of the unit-gross signed basket (the allocator's `BasketVolEstimator`, unchanged); **σ_target 5 %, carried over**: H3 §3.2's derivation depends on the window, the halt and the T9 budget, not on the signal or the book's direction |
| Research scale | **100,000 USD** *(a research setting, not a capital allocation; plan L.15 stays open)*: at the directional book's measured factor (item 5 of section 1, mean gross 5.9 %) a name is **196 USD** (593 at the maximum), 3.9 × BTC's 50 USDT minimum and 20 × the 10 USD rebalance threshold; at 10,000 USD it is 20 USD and the family cannot be executed. `config/execution/h5_research.yaml` (`initial_equity_usd 100000`); `config/risk/h5.yaml` = `h3.yaml` with `max_position_notional_usd` and `max_order_notional_usd` at **15,000** (15 % of the scale, the same fractions as H3's), every other key byte-identical; the burn-in measures the dust share and the capacity clips at this scale *(calibrate: the pre-flight only; nothing is tuned)* |
| Decision and fills, costs | unchanged: the 00:00–01:00 UTC close, fills at the 01:00 open, participation cap, exchange step sizes on; taker 0.04 %, 2 bp slippage, funding at every settlement at the mark; multipliers 0.5 / 1 / 2 / 3 |
| Baselines | the five H3 baseline rows **adopted as diagnostics** (their scale is 10,000 USD; nothing new is read); for T6, two baselines **at the H5 scale**: **`naive_tsm`** *(assumption: the mechanistic twin — sign of the 21-1 return, equal dollar weights, no per-name volatility scaling, the same basket volatility target)* and **`market_vol_targeted` re-run at 100,000 USD** (the comparable-risk passive exposure, whose 10,000 USD row is 20 USD per name and not a benchmark): 1× plus three cost re-runs each, 8 trials; T6 = net Sharpe above both and the difference CI against `naive_tsm` excludes 0 |
| Grid (fragility only, counted on the decision window) | lookback {7, 14, 28} days × `top_n` {20, 30, 40} × volatility lookback {30, 60} days = 18 points per variant, the skip day and the band fixed; run on the burn-in first (E6 kill only) and on the decision window for the first qualifying variant only; never a selection |
| Regimes (T8) | H3's: the BTC classifier (market) and the funding regime from `funding_per_day`, as H4 computed it; the calendar years for E5 |
| Thresholds | the thirteen values unchanged; H3's restatements of T4 (≥ 100 full-book days — for a directional book "full book" is every universe name holding a signal — and ≥ 500 closed symbol-trades), T6 (with H5's baselines), T9 (both readings) and T8 kept; rules R1 and R2; expectancy as a ratio of sums |
| E3 | **H1's reading, which cannot be loosened**: funding paid > 50 % of gross PnL, or structurally paying (net funding paid > 0 and paying at ≥ 50 % of the settlements held through). A trend book is long in rallies, when funding is most positive, and short in sell-offs, when it is most negative — it pays carry on both sides by construction; the burn-in must show how much |
| Kill order | E0 (the funding identity of the H5a decision run; the adopted `btc_buy_hold` hand check stands) → the two decision runs → E2 → E1 → E3 → **E8** → E9 → E4 → E5 → the decision-window grid of one variant → E6 → inverted → E7 → the gate |
| Trial budget (validation-reading) | decision runs 2; cost re-runs of the decision runs 6; baselines at the H5 scale 8; grid 18 for one variant; inverted ≤ 2: **34 to 36 new trials**, `N` at the gate **122 to 124** → T2 at 0.01 for every H5 gate evaluation; one variant: 1 + 3 + 8 + 18 + 1 = 31, `N` = 119; ceiling for H5: 60. A kill after the two decision runs costs 2 trials and leaves `N` = 90 |
| What INCONCLUSIVE unlocks | Option A carried over from H3 §11 and H4 §11 (paper trading at the research scale for 12 months, test split locked, no live path) *(section 7 item 6)* |

---

## 4. Data and engineering

**Data.** Nothing new. The silver layer holds the 1 h klines, mark klines and funding of the 237-symbol union for
2020-01 → 2025-05 (manifest `6a65117b…`); the signal and the per-name volatility read closes the `CloseView` already
binds. The test partition is untouched.

**Engineering (task numbers continue the E-series; E-53 was the H4 freeze).**

| Task | Scope | Size |
|---|---|---|
| **E-54 `tsm_vol_scaled` strategies** | `cts/strategies/tsm.py`: a causal per-name volatility estimator over `DailyCloseKnown`, H5a and H5b as `PortfolioStrategyBase` subclasses (`hedged_book = False`) reusing `MomentumSignal` and `funding_regime_record`, `naive_tsm`; `config/strategies/tsm_vol_scaled*.yaml`, `naive_tsm.yaml`, `config/execution/h5_research.yaml`, `config/risk/h5.yaml`; the campaign runner's `H5_SPEC` (variants, the two scale-level baselines, `adopt_from_families=("H3",)`, prefix `h5`, `experiments_h5/`); causality, determinism and golden tests like `tests/test_portfolio_strategy_runs.py`; a test that `h5.yaml` differs from `h3.yaml` in exactly the two USD caps | one session (the estimator and the weights are ~120 lines; the rest is wiring and tests) |
| **E-55 the H5 document and its calibration** | `docs/HYPOTHESIS_H5.md` with H4's structure (§0 provenance incl. section 5 below, §1.3 the directional book and what the envelope does and does not apply to it, §3 the 100,000 USD scale and the dust / capacity arithmetic measured on the burn-in, §8 thresholds and the E3 reading, §9 budget with `N` = 88 stated, §11 Option A, §12 the burn-in record), the burn-in calibration runs under `H5-dev` (train-only, `reads_validation = 0`, registered), the burn-in grid (36 train-only), the envelope pre-flight under `h5.yaml`; `power_dsr_h5.py` moved from `docs/decisions/h5_proposal_evidence/` to `docs/HYPOTHESIS_H5_calibration/` and extended with the scale arithmetic; `config/preregistration_h5.json` at the freeze | one to two sessions plus ~12 h of burn-in compute |
| **E-56 freeze and campaign** | the freeze sheet (as `h4_freeze.md`), the tag, the `--dry-run` on a copy of the program registry, the campaign from a clean detached checkout in its own process session, the gate, `docs/decisions/gate_c_h5.md` | the campaign: 2 runs ≈ 2–4 h of compute before the first kill; 34–36 runs ≈ 30–45 h, 3–4 days of wall-clock on this machine if every kill is passed |

Nothing touches live trading; the three live-disable points stay.

---

## 5. Provenance: what has already been seen on the decision window, and the honest prior

**To be disclosed in H5's §0, as H4's §0 disclosed H3.** H5 is designed after four families read the whole decision
window. What that reading says that bears on a per-name trend rule:

- **The signal itself has been ranked on the window.** H4a computed every universe name's 21-1 trailing return at every
  decision close of the window and traded its cross-sectional quintiles: Sharpe 0.702, +16.16 %, max drawdown 9.69 %,
  3,602 closed symbol-trades, net funding **received** +567 USD (received 1,336.67, paid 769.29), killed at E8 by
  TRBUSDT, AXSUSDT and SOLUSDT (67.1 % of net), regimes BEAR_HIGH_VOL **−3.85**, BEAR_LOW_VOL 2.34, BULL_HIGH_VOL **−0.49**,
  BULL_LOW_VOL 3.05, SIDEWAYS 0.81 (`docs/decisions/gate_c_h4.md` §3–§5). That is a statement about *relative* ranks:
  the top quintile beat the bottom quintile weakly and the spread sat in three names. **No per-name time-series
  statistic of the signal — the sign's hit rate, the return conditional on the sign — has been computed by anything in
  the program.** The designer knows the cross-sectional result and is choosing a rule that uses the same signal's sign per
  name; the choice was pre-named before H4 ran (2026-10-18 §2, 2026-11-03 §2) and is not made because of the H4 result.
- **BTC's own trend rules are known on the last 16 months of the window** (H1, 2024-02 → 2025-05, `docs/decisions/gate_c.md`):
  time-series momentum 12-1 Sharpe −0.71, Donchian 20/55 0.09, buy-and-hold 0.60. Trend on BTC was absent in that span.
- **The directional vol-targeted long book made nothing** (`market_vol_targeted`, Sharpe 0.109, +1.85 %, negative in
  2022 and 2025); the unscaled long book made +39.7 % in twelve weeks of early 2021 and was permanently stopped by the
  envelope in April 2021 (`docs/decisions/gate_c_h3.md` §3). A TSM book that is long whenever the market trends up *is*
  the first of these in rallies; its value, if any, is in being short in 2022-type stretches and flat or mixed elsewhere.
- **The market's path on the window is known** — from the baselines and from public knowledge: the 2021 rally and May
  crash, the 2022 bear with its two collapses, the 2023–2024 chop with a rally in early 2024, the 2025 decline to April.
  Where a trend rule would have profited (2022) and where it would have been whipsawed (2023–2024) can be guessed in
  advance. This knowledge does not improve the prior, is not used to set any parameter, and did not choose the family.
- **H3's regimes and years** (carry loses in BEAR_LOW_VOL; 2022 flat, 2025 negative for both carry variants) are
  statements about carry, disclosed because the designer knows them.

**The honest prior.** (a) Published evidence on time-series momentum in crypto is strongest for 2013–2020 and thinner
afterwards *(assumption; the program has not reviewed the literature and will not cite it as evidence)*. (b) The
program's own trend reading on BTC is negative. (c) A directional book inherits the market's drawdowns in proportion to
its gross: at σ_target 5 % the expected maximum drawdown of a driftless path over the window is 13.0 % against the
15 % halt (p95 23.0 %; H3 §3.2, the same figures for H3 and H4), but a 30-day volatility estimate lags a crash (May
2021) and the daily-loss rule will fire on the worst days; the envelope reads this, T9 counts it. (d) **E8**: a 30-name inverse-volatility book disperses per-name PnL better than six-name legs, but item 4 of section
1 holds — if the net is small, three names will exceed half of it. (e) **E3**: longs in rallies pay funding; H4's book
received net funding only because its short leg was in the names paying the most. (f) Costs are not the first risk: a
21-day sign changes rarely; H4a's daily turnover of 5.0 % of equity cost 1.1 % of equity per year at 1×, and H5a's
should be lower. (g) **The designer's judgement, stated as such and not as a measurement:** the most likely outcome of
the two decision runs is a kill at E8 or a FAIL at T1 (a net Sharpe below 0.94), at a cost of two trials and about three
hours of compute; an INCONCLUSIVE with T1 passing — the paper-trading path — is unlikely (well under one in five); a PASS
at 2.4 to 2.75 is not realistic for this family or, on the record of four families, for any family the program can
build on this data. The user should spend the trials only if the answer to "does per-name trend exist on this universe
after 2021?" is worth two trials and a kill to them.

---

## 6. What this proposal does not decide

Real capital and the user's risk tolerance (plan L.15; research settings only — 100,000 USD is a scale at which the
book is executable, not an allocation); the live path (none exists; Option A is paper trading); whether any family
follows H5; any change to the universe rule, the costs, the thresholds or the kill levels (the gate refuses looser ones;
stricter ones are a family's own choice, as the volatility candidate's funding kill would be); the literature review the
prior above declines to assert.

---

## 7. Decisions needed from the user before any code is written (E-54 waits on 1–5; E-55 on all)

1. **Spend validation-reading trials on a fifth family at all?** The arithmetic of section 1: `N` crosses 100 in any
   non-kill outcome, T2 is at 0.01 and requires about 2.4–2.75 net; E8 ends a weak-but-real edge at the first run; the
   realistic outcomes are a kill after two trials (likely) or an INCONCLUSIVE with T1 and the paper-trading path
   (unlikely). The alternative is to stop the family search here and keep the program's record as it stands (H1 FAIL, H2
   withdrawn, H3 FAIL, H4 FAIL; `N` = 88), which this proposal treats as a reasonable choice and not a failure of the
   program. *(The proposal recommends proceeding only on the cheap-kill understanding of section 5 (g); it does not
   recommend spending the trials for a PASS.)*
2. **Which family.** Time-series momentum per symbol as the pre-named alternative (recommended), or betting against
   volatility with the stricter funding kill (second), or neither. Reversal, positioning and every derivative of H3 or
   H4 are not offered (section 2).
3. **Budget shape.** Two variants + 18-point grid for one of them + ≤ 2 inverted (34–36 new trials, `N` ≤ 124), or one
   variant (31, `N` = 119). *(Recommended: two variants; the band is cheap, H3 ran two and the buffer mattered there,
   H4's freeze chose one and the kill came before the question arose; the decision between them is made by the kills,
   never by a reading.)*
4. **Research scale 100,000 USD and `config/risk/h5.yaml`.** Raise the scale so that a 30-name directional book at
   σ_target 5 % holds about 196 USD per name, with the two USD caps of the envelope scaled to the same 15 % fractions and
   nothing else changed; or keep 10,000 USD and accept that the family is 20 USD per name and mostly skipped deltas.
   *(Recommended: raise; the alternative does not produce a book. The comparability cost is that H5's USD figures are not
   H3's and H4's; every fraction-of-equity rule is identical.)*
5. **Baselines.** Adopt H3's five rows as diagnostics (nothing new is read) and run `naive_tsm` and `market_vol_targeted`
   at the H5 scale for T6 (8 trials); or T6 against the adopted 10,000 USD rows only (4 trials fewer, with a passive
   benchmark that is dust). *(Recommended: the 8 trials; a T6 against a benchmark that could not hold its names is not a
   comparison.)*
6. **What INCONCLUSIVE unlocks.** Option A (paper trading at the research scale, 12 months, test split locked, no live
   path) carried over as written in H3 §11 and H4 §11, or Option B (INCONCLUSIVE closes the family). *(Recommended: A, as
   decided twice; it is the only path on which the family's most likely good outcome produces evidence.)*
7. **The primary configuration's principle.** The 21-1 signal (H4's code, fixed before any momentum run), the 30-day
   per-name volatility, inverse-volatility weights, the ±0.5 band for H5b and the grid axes of section 3 — to be fixed in
   the document before any run and justified there, never tuned on the decision window. *(Recommended as written;
   alternatives the user may prefer: 28-1, or a weekly decision day instead of the band.)*

Items 1–5 decide whether E-54 starts; items 6–7 can wait until E-55's draft, but every one of them must be in the
document before the freeze or not at all.
