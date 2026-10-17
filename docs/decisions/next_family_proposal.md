# Proposal — the next hypothesis family after the BOS/CHoCH line (2026-10-18)

**Status: direction and decision window ACCEPTED by the user on 2026-10-18 (section 7, items 1 and 2); items 3 and 4 are still open; nothing here is pre-registered** — the pre-registration is E-47, `docs/HYPOTHESIS_H3.md`, after the burn-in calibration. It follows
`docs/decisions/bos_choch_closure.md` and uses the platform, protocol and registry built for H1.
Every number below is either measured (source named) or a labelled assumption; nothing is a
backtest result of the proposed family, which has not been run anywhere.

**Recommendation in one paragraph.** Pre-register family **H3: cross-sectional funding-rate carry
across the liquid Binance USDⓈ-M perpetuals** — each day, short the perpetuals whose recent funding
is most positive and long those whose funding is most negative, dollar-neutral, volatility-targeted,
with the fail-closed risk layer extended to a portfolio. Evaluate it on a pre-registered decision
window of **2021-02-01 → 2025-05-31** (4.3 years, after a one-year burn-in used only for
calibration), with the test split (2025-06-01 → 2026-10-15) still locked and opened once
program-wide. The reasons are power (breadth and calendar time, section 1), a return source that is
observable rather than inferred from price patterns (section 3), data that exists for every symbol
including delisted ones (section 4), and an engineering path that reuses the H1 platform (section
6). Cross-sectional momentum on the same universe is the natural second family on the same
infrastructure; BTC trend-following and single-asset mean reversion are not recommended as the main
line (section 2).

---

## 1. The design constraint every next family inherits: power

Two things were learned at the cost of 37 validation trials and 8 train trials, and they apply to
any family, not only to BOS/CHoCH:

1. **Sixteen months of one hourly series cannot confirm a realistic edge.** The standard error of
   an annualised Sharpe on the 11,664-hour validation split is about 0.87, so T1 (bootstrap CI
   above zero) needs a net Sharpe above ≈ 1.7, T11 (minimum backtest length) above ≈ 2.0, and T2
   (deflated Sharpe with the registry count) above ≈ 2.5 even with the variance rule fixed (H2
   draft §8, rule R2). A single-asset rule with a true Sharpe of 1 fails all three with high
   probability. The thresholds are not the problem; the sample is.
2. **The registry count does not reset.** Every later family is deflated against all 37 H1 trials
   plus its own (rule R1). A family must therefore be designed to need few validation-reading
   trials and to be killed cheaply when it is wrong.

Two levers exist. *Calendar time* lowers the standard error; *breadth* (many instruments) raises
the Sharpe a given edge can produce, through diversification, and gives each criterion more
independent observations. Only breadth is new; the splits already contain 5.3 years.

| Decision window | Hours | se(Sharpe) | T1 needs SR > | T2 needs SR > (N = 45 … 80, variance from full-window trials) | T11 needs SR ≥ |
|---|---:|---:|---:|---|---:|
| validation only (H1 design) | 11,664 | 0.87 | 1.70 | 2.5 – 2.6 | 1.9 – 2.1 |
| **2021-02-01 → 2025-05-31 (proposed)** | 37,944 | 0.48 | 0.94 | 1.82 – 1.92 | 1.08 – 1.18 |
| 2020-02-01 → 2025-05-31 | 46,728 | 0.43 | 0.85 | 1.74 – 1.84 | 0.97 – 1.07 |

(Computed with `cts/validation/dsr.py` from the H1 registry export; iid normal approximation for
the standard error, which the H1 bootstrap widths confirmed.) T2 stays the tallest hurdle under any
window: a PASS needs a net Sharpe near 1.8 or more. That is attainable only by a diversified
portfolio strategy with a real source of return, which is the second reason for breadth. Section 7
proposes what an outcome between "killed" and "passed" should mean for the program.

**Why the decision window can move for a new family.** The H1 split roles were fixed "before any
experiment" for H1. A new family may pre-register a different decision window if the rule has not
been evaluated on it and everything seen on it is disclosed. What has been seen on 2020-02 →
2025-05 is listed in the closure record §5.4: the BOS/CHoCH rule, BTC buy-and-hold (train Sharpe
0.55; validation 0.60 while unhalted), Donchian 20/55 on BTC (train 0.87; validation 0.09 halted)
and the TSM baselines on validation. None of that is a cross-sectional funding signal. The year
2020-02 → 2021-01 is excluded from the decision window and reserved for calibration because the
perpetual universe was thin then (section 4) and because the volatility target and the risk limits
need a window outside the decision window (plan H.4). The test split is untouched.

---

## 2. Candidate families compared

| Family | Source of return | Breadth | Data on Vision | Engineering on top of H1 | Already looked at? | A-priori power on the proposed window | Verdict |
|---|---|---|---|---|---|---|---|
| **H3 cross-sectional funding carry** | funding payments, observable and mechanical; price PnL of a dollar-neutral basket is the risk | 20–30 names each day out of hundreds | funding, klines and mark klines for every USDⓈ-M perp ever listed, delisted ones included (section 4) | multi-symbol harness, portfolio allocator, Phase-2 limits (section 6) | no (no funding signal has been evaluated on any window) | best of the candidates: diversified, daily-rebalanced, 4.3 years | **recommended** |
| Cross-sectional momentum (trailing 1–4-week returns, long top / short bottom) | price continuation across names | same universe | same | same harness as H3; different signal | no | similar breadth; evidence in the literature is more contested after 2021 (assumption) | second family on the same infrastructure |
| BTC Donchian 20/55 or TSM under the calibrated envelope | time-series trend on one asset | 1 | already backfilled | small (configs, decision window, H2 envelope code) | **yes**: train 0.87 and validation 0.09 are known; choosing it now is selection after peeking and must be counted and disclosed | single series, 5 trades per year; T1 needs > 0.94 on 4.3 years and the rule's own train estimate was 0.87 with CI [−0.08, 1.78] | not as the main line; keep as a baseline inside H3 |
| Mean reversion inside causal sideways regimes on BTC (plan E12, first item) | short-horizon reversal in range-bound regimes | 1 | already backfilled | regime classifier (E-12b) plus a new strategy | no | single series on 4.3 years with an untested classifier; same power ceiling as any BTC-only rule | later, if at all |
| Volatility-targeted passive long (plan baseline) | market beta | 1 | already backfilled | small | yes (buy-and-hold is known) | a benchmark, not a hypothesis | baseline for H3 |
| Machine-learned rules | unspecified | any | any | large | — | plan J: only after everything simpler is exhausted | not now |

---

## 3. Family H3 in outline (what the pre-registration would fix)

Everything below is the proposed primary design. Values marked *(calibrate)* are set by a stated
procedure on the burn-in window before the freeze; values marked *(assumption)* are design choices
to be justified in the document and never tuned on the decision window.

| Element | Proposed pre-registered rule |
|---|---|
| Universe | Binance USDⓈ-M, USDT-margined, linear perpetuals. Point-in-time from the Vision bucket listing (section 4): a symbol is a candidate from its 60th day of 1h data until its data ends. Each rebalance day the **30 candidates with the highest trailing 30-day median daily quote volume** form the universe *(assumption: 30; the burn-in checks that at least 30 candidates exist from 2021-02)*. Delisted symbols stay in the history; a position in a symbol whose data ends is closed at the last available bar with twice the modelled slippage *(assumption, since Vision has no delisting notices)* |
| Signal | per symbol, the mean realised funding rate over the trailing **3 days** of settlements (time-based, so symbols on 4-hour funding are handled: the data carries `funding_interval_hours`), known at the 00:00 UTC settlement |
| Decision and fills | decision at the close of the 00:00–01:00 UTC bar, fills at the 01:00 open at the modelled slippage, within the bar's range, participation cap 0.1 % of the fill bar's quote volume per symbol — the H1 fill model applied per symbol |
| Portfolio (H3a, `rank_carry`) | rank the 30 by signal; **short the top 6, long the bottom 6** (quintiles); equal dollar weight within a leg; legs of equal gross, so the book is dollar-neutral; rebalanced daily |
| Portfolio (H3b, `rank_carry_buffered`) | as H3a, but a name enters a leg only when it is in the top or bottom 20 % and leaves it only when it falls outside the top or bottom 40 % (a rank buffer, to halve turnover) *(assumption; the pre-registered second variant, as H1 had two)* |
| Sizing | gross notional = equity × min(1, σ_target / σ̂_t), with σ̂_t the trailing 30-day realised volatility of the equal-weight long-short basket (causal); gross never above 1 × equity (Phase-1 leverage rule). σ_target *(calibrate)*: the largest value for which the expected maximum drawdown bound 1.25 σ √T over the 4.3-year window stays under the 15 % halt (≈ 5.8 %), checked against the burn-in realised drawdown; research capital **10,000 USD** *(assumption: a scale at which 12 positions clear the per-symbol minimum notional, to be verified against `exchangeInfo`; not a real allocation)* |
| Risk envelope | the H2 design carried over: 15 % drawdown halt with 48 h cooldown and resume, 25 % permanent stop, 3 % daily loss; **plus the plan's Phase-2 limits** (H.3): per-asset notional cap, gross and net notional caps, correlated-exposure factor, liquidity cap per order, delisting window; calibrated on the burn-in by H.4 |
| Costs | taker 0.04 % and 2 bp slippage per leg per trade; funding at every settlement per symbol at the mark known at the instant (H1 erratum E1); multipliers 0.5 / 1 / 2 / 3 |
| Baselines (5) | `flat`; `market_ew` (equal-weight long of the daily universe, same rebalancing and costs); `btc_buy_hold`; `naive_carry` (sign of the last settlement rate, equal weights, no ranking); `market_vol_targeted` |
| Grid (fragility only, on the burn-in and the decision window, counted) | lookback {1, 3, 7} days × universe {20, 30, 40} × quantile {20 %, 30 %} = 18 points per variant; never used to select |
| Regimes (T8) | the H1 §4 BTC classifier (E-12b) as the market regime, plus a funding regime (median universe funding above / below its trailing one-year median) |
| Thresholds | the thirteen H1 values unchanged, with T4 restated for a portfolio (≥ 100 rebalance days with a full book **and** ≥ 500 closed symbol-trades) and T6's baselines = `market_ew` and `naive_carry`; the deflation rules R1 and R2; expectancy as ratio of sums |
| Kill order | E0 (harness sanity: funding received equals Σ rate × notional per symbol, hand-checked on three symbols) → the two decision runs → **E2 cost domination first** (turnover is the main risk of a daily cross-sectional rule) → E3 restated: price PnL of the basket must not consume more than 50 % of funding received *(assumption)* → baselines and E4 → E5 → grid → E7 → gate |
| Trial budget | validation-reading: E0 1, decision 2, baselines 5, cost re-runs 21, grid 36, inverted 2, regime-gated ≤ 2 = ≤ 69; ceiling 100; at the gate N ≈ 37 + 69 = 106 at most, which crosses the 100 count and tightens T2 to 0.01 — so the grid is budgeted on the burn-in window first and run on the decision window only for a variant that has passed E1–E5 |

Why carry before momentum: the signal is a direct measurement of a payment stream that accrues
whether or not a price pattern repeats; its main risk (the basket's price PnL) is the thing the
platform already measures best (per-settlement funding accounting with E3); and the kill is cheap —
if costs or the basket's price drift eat the funding on the decision window, E2 and E3 say so after
two runs. The persistence of a positive carry premium in crypto perpetuals is an assumption to be
tested, not a fact asserted here.

---

## 4. Data: measured on 2026-10-18 from the public Binance Vision bucket

- Monthly `fundingRate` files exist for **988 symbols** (901 quoted in USDT) and 1h `klines` for
  1,056. The history of **delisted** perpetuals is retained: for example `SRMUSDT` has funding files
  2020-09 → 2024-07 and 1h klines 2020-09 → 2024-05; `FTTUSDT`, `LUNAUSDT`, `BTCSTUSDT`, `CVCUSDT`,
  `RAYUSDT` and `BTSUSDT` are all present. A survivorship-free universe is therefore buildable from
  the bucket listing itself (first and last file month per symbol), which becomes the point-in-time
  source for the symbol registry (E-09b already models `listed_from` / `delisted_after`).
- Universe depth by month (USDT perpetuals with a funding file in that month):

  | month | 2020-02 | 2020-07 | 2021-01 | 2021-07 | 2022-01 | 2022-07 | 2023-01 | 2023-07 | 2024-01 | 2024-07 | 2025-01 | 2025-05 | 2026-09 |
  |---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | USDT perpetuals with funding data | 23 | 37 | 87 | 117 | 138 | 141 | 157 | 203 | 260 | 294 | 393 | 468 | 743 |

  (901 USDT-quoted symbols in total, of which 151 have no file after 2026-07, i.e. were delisted or
  renamed; measured from 46 pages of the bucket listing on 2026-10-18.) A top-30 universe is well
  defined from 2021-01 onwards and thin before it, which is why the proposed decision window starts
  on 2021-02-01 and the year before is the burn-in.

- Volume: the per-symbol 1h backfill that worked for BTCUSDT (about 20 MB and a few minutes per
  symbol for klines, mark klines and funding) scales linearly; a universe screen on daily klines
  first (one small file per symbol-month) limits the 1h backfill to the symbols that were ever in
  the top 40 by volume — on the order of 100 symbols, a few hours, and a few gigabytes *(estimate)*.
- Quality: the existing silver flags (gaps, flash wicks, zero volume, duplicates, mark missing)
  apply per symbol; small perpetuals will carry more flags and the fail-closed rule (no new exposure
  on a flagged bar) already handles them.

---

## 5. Honest prior and what would kill H3 early

- Funding carry was very profitable on paper during 2021 (extreme positive funding) and much thinner
  afterwards; a 2021-02 start keeps that year in the window, so per-year slices (plan E8) and the
  funding-regime slice of T8 matter, and a result driven by 2021 alone should not pass E5/T8.
- Daily rebalancing of quintile legs turns over a large fraction of the book; at 0.06 % per leg per
  trade (fee plus slippage) the cost drag can be several percent a year of gross notional. E2 is the
  first kill for a reason; H3b's buffer exists for this.
- A dollar-neutral basket of alts is not market-neutral: it carries "alt beta" and squeezes against
  the short leg in rallies. The correlated-exposure limit and the halt-with-resume are the
  protection; T9 (25 % budget) is the criterion.
- Execution realism at research scale is fine; at real capital the participation cap binds on small
  names first, and the pre-registration must state the capacity ceiling as `BACKTEST_PROTOCOL.md`
  §4 does for BTC.

---

## 6. Engineering path (new task numbers continue the plan's E-series)

| Task | Scope | Reuses |
|---|---|---|
| **E-42 universe and data** | bucket-listing-driven point-in-time registry (first/last month, rename history where detectable), daily-kline volume screen, 1h backfill of klines + mark klines + funding for the screened set, data manifest over a symbol set | `cts/data/*`, `scripts/backfill.py`, `config/symbol_registry.csv` |
| **E-43 multi-symbol harness** | per-symbol bar streams aligned on close time; one portfolio book and equity; per-symbol funding and liquidation checks; settlement timing as today; determinism and look-ahead tests across symbols | `cts/backtest/harness.py`, `cts/execution/*` (already keyed by symbol) |
| **E-44 portfolio strategy and allocator** | `PortfolioStrategy` interface (bars of the universe → target weights), allocator from weights and a gross target to per-symbol intents (reduce-only first), volatility targeting, rank buffer, minimum-notional handling | `cts/strategies/base.py`, `cts/portfolio/allocator.py` |
| **E-45 Phase-2 risk limits** | per-asset, gross/net notional, correlated-exposure factor, liquidity cap, drawdown halt with resume and permanent stop (H2 §7.2 design), delisting window | `cts/risk/*`, plan H.3 |
| **E-46 analytics and registry** | portfolio turnover, per-leg and per-symbol attribution, funding received vs paid, rules R1/R2, expectancy as ratio of sums, restore the 37 H1 trials (H2 §13 E-36), family-aware test lock, E-12b regime classifier for T8 | `cts/analytics/*`, `cts/validation/*` |
| **E-47 pre-registration of H3** | `docs/HYPOTHESIS_H3.md` with the burn-in calibration record (σ_target, limits, universe depth, cost check, funding-interval check), `config/preregistration_h3.json`, freeze tag; only then the first decision-window run | the H1/H2 document structure and parser |

Order: E-42 → E-43 → E-44 → E-45 → E-46 → E-47. Rough effort for one developer, by the scale of
the earlier stages: comparable to Stages 2 and 3 together *(estimate, 10–15 working days)*, most of
it in E-43/E-44. Nothing here touches live trading; the three live-disable points stay.

---

## 7. Decisions needed from the user before E-47 (not before E-42)

1. **Direction.** Accept breadth — a multi-asset portfolio family — as the main line, in place of
   the plan's BTC-first sequence. (Recommended: yes; the power argument of section 1 is decisive.)
2. **Decision window.** 2021-02-01 → 2025-05-31 with 2020-02 → 2021-01 as burn-in, the test split
   unchanged and locked. (Recommended: yes; the alternative of keeping validation-only evaluation
   leaves every family underpowered.)
3. **Research scale.** 10,000 USD notional scale for H3 so that twelve positions clear per-symbol
   minimum notionals; still not a capital decision (plan L.15 remains open).
4. **What INCONCLUSIVE unlocks.** Under the current gates a family that passes every kill and T4–T10
   but misses T2 is simply closed. Proposal for the user's judgement: such an outcome with T1
   passing (CI above zero on 4.3 years) could unlock **paper trading at research scale** as a
   pre-registered way to accumulate genuinely out-of-sample evidence, with the test split still
   locked and no live path. This is an amendment to plan K.1 and must be written into
   `HYPOTHESIS_H3.md` before the freeze or not at all.

Items 1 and 2 were accepted on 2026-10-18 and E-42 started the same day; 3 and 4 can wait until E-47.
