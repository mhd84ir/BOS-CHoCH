# Pre-registration — hypothesis family H5 (time-series momentum per symbol across Binance USDⓈ-M perpetuals)

**Status: CLOSED BEFORE THE FREEZE (E-56, 2026-11-07).** This document was **never frozen**: `registered_utc` stays
unset in section 8.1, no `config/preregistration_h5.json` exists and no tag was made. The reading of sections 2 and 8 was
applied to the burn-in grid of section 12.2: **both variants fire E6** (H5a plateau score 0.598 and six cliffs, H5b six
cliffs, every cliff on the 7 → 14-day step), so no variant qualifies for a decision-window run. On **2026-11-07** the
user decided the sheet's A2, option (i): the rule stands and the family closes (`docs/decisions/h5_freeze.md`). The
record is **`docs/decisions/gate_c_h5.md`**: a FAIL under section 11 at E6 on the burn-in, no validation-reading trial
spent, rule R1's count still 88, the train-only `H5-dev` rows in `config/registered_trials_h5_dev.json`. The two pending
blocks (section 2, the primary configuration's principle; section 11, Option A) were never decided and are moot. **Every
paragraph and section below is the draft's text as E-55 left it, kept as the record: where it speaks of a freeze to come,
of the sheet as unanswered or of a budget that stands, this paragraph supersedes it.** No decision-window run has been
made and no bar of the validation split (2024-02-01 →) or the test split (2025-06-01 →) has been read by any H5 strategy,
universe or signal. Every number in this document is either fixed a priori with its reasoning, carried over from
`docs/HYPOTHESIS_H3.md` or `docs/HYPOTHESIS_H4.md` with the section that carries it named, or measured on the burn-in
window 2020-02-01 → 2021-01-31 (train data only) by the runs of section 12, whose scripts, captured outputs and registry
rows are in `docs/HYPOTHESIS_H5_calibration/`; **no number measured there is evidence of anything**. The document governs
H5 runs (`cts/validation/families.py`: `--hypothesis-id H5` and `H5-dev` resolve to this file, its ceiling of section 9
binds from the first run) and, never having been frozen, still reads as a draft to the code and refuses
validation-reading trials under both ids (section 6). The family-aware campaign runner (`cts/research/campaign_h3.py`,
`scripts/experiments/run_h3_campaign.py --hypothesis-id H5`) takes its variants, baselines, grid, E3 reading and campaign
order from here.

**The user's decisions to date.** On **2026-11-06** the user accepted items 1–5 of `docs/decisions/h5_proposal.md` §7
("yes, as recommended"): to spend validation-reading trials on a fifth family on the cheap-kill understanding of
proposal §5 (g); time-series momentum per symbol; two variants; the 100,000 USD research scale with
`config/risk/h5.yaml`; and the baselines. On the same day, on E-54's finding that the runner's adoption guard refuses
another family's rows under H5's files, the user decided to **keep the guard and run H5's baselines at the H5 scale**:
three baselines, nothing adopted (section 5). Items 6 (what INCONCLUSIVE unlocks) and 7 (the primary configuration's
principle) proceed as recommended and are confirmed on the sheet `docs/decisions/h5_freeze.md` before anything is
frozen.

**What this draft does not decide, and the fact that must be read first.** The burn-in grid of section 2, run as section
9 prescribes, **fires E6 for both variants** (section 12.2). Under section 2's rule a cliff on the burn-in grid kills a
variant before any decision-window trial is spent on it, so read literally the rule leaves the family no variant to run.
That consequence is the user's to take or not (`docs/decisions/h5_freeze.md` A2, H4b's precedent); nothing in this draft
acts on it, and the budget of section 9 stands as decided on 2026-11-06 until the sheet is answered.

**At the freeze (section 13 has the checklist):** the user has answered the sheet; the pending blocks (section 11, and
whatever A2 changes) are replaced; `registered_utc` is set, the SHA-256 of the committed file is recorded in
`config/preregistration_h5.json`, the registry imports it next to the earlier families' records, the train-only `H5-dev`
rows of section 0 are imported into the program registry, and the tag `h5-frozen` follows the merge. Only then may the
first decision-window run be registered. Sections 1–12 are never edited after the freeze; implementation deviations go
to `docs/HYPOTHESIS_H5_ERRATA.md`, dated and measured. Thresholds are never loosened for H5 (plan G.6;
`cts/validation/gate.py::looser_than_h1` refuses this file if any H1 criterion or kill level is looser); a family that
cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds), H.3–H.5 (risk limits, the H.4
calibration procedure, fail-safe behaviour), J (kill experiments), K.1/K.3 (paper trading, operator tiers). Evidence
references: `docs/decisions/h5_proposal.md` (the design this document fixes; its §1 the arithmetic of the count, its §5
the provenance disclosed in section 0, its §7 the decisions), `docs/decisions/gate_c_h4.md` (H4's FAIL on 2026-11-04 and
what its one run showed), `docs/decisions/gate_c_h3.md` (H3's FAIL on 2026-11-03), `docs/decisions/gate_c.md` (H1's
FAIL), `docs/HYPOTHESIS_H4.md` (the signal, the funding regime for a run without a carry record, the document's
structure), `docs/HYPOTHESIS_H3.md` (the universe, harness, envelope, costs, windows, thresholds and restatements this
family inherits; its §12 the calibration of what is carried over), `docs/BACKTEST_PROTOCOL.md` §5–§7 and §9–§11 (the
harness as implemented; §10.1 the daily close series, §10.3 the three H5 strategies), `docs/DATA_NOTES.md` §6–§10,
section 12 of this document, `docs/decisions/h5_freeze.md`.

---

## 0. Scope and provenance (read this first)

**What H5 asks.** On each liquid Binance USDⓈ-M perpetual, does a name's own return over the past three weeks say which
way that name will go next — after fees, slippage and the funding each side pays or receives? Each day the rule takes
the day's 30-name universe, goes long every name whose close-to-close return over the 21 completed days ending one day
before the decision day is positive and short every name whose return is negative (the "21-1" signal of
`docs/HYPOTHESIS_H4.md` §1.2, read here per name instead of across names), weights each name inversely to its own
trailing 30-day realised volatility, sizes the unit-gross basket to a volatility target and rebalances daily. The return
source is price continuation per name; funding is a cost the book pays or a by-product it collects, never the claim.
**The book is directional**: nothing forces the longs and the shorts to offset, and the net exposure is whatever the
names' signs add up to. Everything not named in section 1.2 and 1.3 is H3's or H4's, each cited to the section that
fixed it.

**Null hypothesis H0.** Net of fees, slippage and funding, the per-name trend book has no edge on the decision window:
its Sharpe ratio is not distinguishable from zero, and it does not exceed the comparable-risk passive directional
exposure to the same universe (`market_vol_targeted`) or the sign rule on the same signal without the per-name
volatility scaling (`naive_tsm`).

**What this document fixes and why it is long.** Three things are new — the per-name volatility and the signed
inverse-volatility weights (sections 1.2–1.3), a book the hedged-book limits do not apply to (section 1.3, section 7),
and a research scale at which that book can be held (section 3.3). The rest is inherited, and the document is long
because the inheritance is stated together with what the burn-in measured under it for a directional book; because the
family is designed after the whole decision window has been read by earlier families and the provenance has to be
disclosed exactly (below); because the deflation count starts at 88 and every evaluable gate is at p < 0.01; and because
the decisions the proposal left open are written here with the burn-in facts that bear on them.

**Provenance disclosure.** H5 is the fifth family of the program and the third on H3's infrastructure
(`docs/decisions/next_family_proposal.md` §2 of 2026-10-18 and `docs/decisions/h4_proposal.md` §2 of 2026-11-03 both
named time-series momentum per symbol as the credible alternative, before the H4 result existed;
`docs/decisions/h5_proposal.md` was written on 2026-11-06). It is designed after H1, H3 and H4 read the decision window,
and the designer knows what they showed. What bears on a per-name trend rule, item by item (proposal §5):

1. **The signal itself has been ranked on the window.** H4a computed every universe name's 21-1 trailing return at every
   decision close of the window and traded its cross-sectional quintiles: Sharpe **0.702**, +16.16 %, maximum drawdown
   9.69 %, 3,602 closed symbol-trades, net funding **received** +567 USD (received 1,336.67, paid 769.29), killed at E8
   by TRBUSDT, AXSUSDT and SOLUSDT (67.1 % of net), regimes BEAR_HIGH_VOL −3.85, BEAR_LOW_VOL 2.34, BULL_HIGH_VOL −0.49,
   BULL_LOW_VOL 3.05, SIDEWAYS 0.81 (`docs/decisions/gate_c_h4.md` §3–§5). That is a statement about *relative* ranks:
   the top quintile beat the bottom quintile weakly and the spread sat in three names. The designer knows it and is
   choosing a rule that uses the same signal's sign per name; the choice was pre-named before H4 ran and is not made
   because of the H4 result.
2. **BTC's own trend rules are known on the last 16 months of the window** (H1, 2024-02 → 2025-05,
   `docs/decisions/gate_c.md`): time-series momentum 12-1 Sharpe −0.71, Donchian 20/55 0.09, buy-and-hold 0.60. Trend on
   BTC was absent in that span.
3. **The directional vol-targeted long book made nothing.** `market_vol_targeted` on the window at 10,000 USD: Sharpe
   0.109, +1.85 %, negative in 2022 and 2025; the unscaled long book made +39.7 % in twelve weeks of early 2021 and was
   permanently stopped by the envelope in April 2021 (`docs/decisions/gate_c_h3.md` §3). A trend book that is long
   whenever the market trends up *is* the first of these in rallies; its value, if any, is in being short in 2022-type
   stretches and flat or mixed elsewhere.
4. **The market's path on the window is known** — from the baselines and from public knowledge: the 2021 rally and May
   crash, the 2022 bear with its two collapses, the 2023–2024 chop with a rally in early 2024, the 2025 decline to
   April. Where a trend rule would have profited (2022) and where it would have been whipsawed (2023–2024) can be
   guessed in advance. This knowledge does not improve the prior, is not used to set any parameter, and did not choose
   the family.
5. **H3's regimes and years** (carry loses in `BEAR_LOW_VOL`; 2022 flat, 2025 negative for both carry variants) are
   statements about carry, disclosed because the designer knows them.
6. **What E-54's smoke runs measured** (`docs/HYPOTHESIS_H5_calibration/e54_smoke_runs.txt`, train-only, 92 days of
   2020, mechanics only, nothing tuned on them): the book is executable at the scale (median name 267 USD for H5a, 370
   for H5b; BTCUSDT and ETHUSDT never below their minimums); dust 22.0 % / 8.0 % of attempted orders; the participation
   cap rejected 13.0 % / 15.3 % of the traded notional on 2020's thin names; the plain band raised turnover (2.96 %
   against 2.48 % a day); the `all_signalled` full-book rule had no bite (92 of 92); a warm book needs at least 2,184
   warm-up bars. These facts shaped section 1.5's rule and section 6's warm-up and nothing else.
7. **No per-name time-series statistic of the signal has been computed on the decision window by anything in the
   program**: neither the sign's hit rate nor the return conditional on the sign, nor any H5 weight, on any bar after
   2021-01-31T23:59:59.999Z.

Two consequences are pre-registered so that none of this can be hidden. **First**, rule R1's count for H5 starts at the
program-wide **88** validation-reading trials (H1's 39, H3's 48, H4's 1; `docs/decisions/gate_c_h3.md` §1,
`docs/decisions/gate_c_h4.md` §1) and crosses 100 as soon as the baselines are spent, so **T2 is evaluated at p < 0.01
at every gate evaluation that can end in anything but a kill** (section 8, section 9): on this window a net annualised
Sharpe of about **2.4** if the full-window trials' spread is 0.5 and **2.75** at the realised spread of 0.63 (section
8's power statement; `power_dsr_h5_e55.txt`). **Second**, every run made while designing H5 is train-only
(`reads_validation = 0`), registered under `H5-dev` with its hashes and imported into the program registry at the
freeze: the two E-54 smoke runs of 2026-11-06 (`e54-tsm_vol_scaled-smoke`, `e54-tsm_vol_scaled_banded-smoke`, in the
E-54 worktree's registry) and the 67 rows of E-55 (the nine calibration runs of section 12.1 and the 58 trials of the
burn-in campaign of section 12.2, `docs/HYPOTHESIS_H5_calibration/registry_rows_e55.json`; `count_all` 88 before and
after). The burn-in window is the only data this document has looked at, and since the first commit of this draft the
lock of section 6 refuses a validation read in code.

**What the burn-in already shows, stated before any decision-window run (section 12).** On six months of 2020 with the
values fixed below (2020-07-01 → 2020-12-31), H5a makes +3.81 % on 100,000 USD at a gross exposure of 10.8 % of equity
(the carried-over σ_target holds the signed basket, whose unit-gross volatility is 0.51, at a scale factor of 0.112),
with a median name of 327 USD; 22 % of the attempted orders were dust; the participation cap rejected 14.4 % of the
traded notional. On the twelve-month burn-in campaign both variants **pay funding structurally**: H5a paid 1,013.53 USD
net, at 60.3 % of its in-position settlements, and H5b 880.01, at 66.7 %, so **E3's rule (b) would fire on both** were
it the decision window; the long leg pays and the short leg receives (section 8). Three names (BTC, ETH, ADA) are 41.7 %
of H5a's net and (BTC, ADA, WAVES) 32.8 % of H5b's: E8 passes, on nets of 5,718 and 8,888 USD. Neither variant beats
`market_vol_targeted`'s 2.09 on this window (1.12 and 1.78), and the Sharpe-difference interval against the twin
includes 0 for H5a (E4). **Both variants fire E6 on the burn-in grid** (section 12.2): H5a with a plateau score of 0.598
and six cliffs, H5b with six cliffs, all between the 7-day and the 14-day lookback. Six months with a standard error of
about 1.4 on an annualised Sharpe, or twelve with about 1.0, carry no information about edge, and nothing in the
campaign's kills or passes is read as evidence; **only E6 on the burn-in grid is pre-registered to act on the burn-in,
and what follows from it is the sheet's A2**.

**The honest prior** (proposal §5). (a) Published evidence on time-series momentum in crypto is strongest for 2013–2020
and thinner afterwards — an assumption; the program has not reviewed the literature and will not cite it as evidence.
(b) The program's own trend reading on BTC is negative. (c) A directional book inherits the market's drawdowns in
proportion to its gross: at σ_target 5 % the expected maximum drawdown of a driftless path over the window is 13.0 %
against the 15 % halt (p95 23.0 %; section 3.2), but a 30-day volatility estimate lags a crash (May 2021) and the
daily-loss rule will fire on the worst days; the envelope reads this, T9 counts it. (d) **E8**: a 30-name
inverse-volatility book disperses per-name PnL better than six-name legs, but if the net is small three names will
exceed half of it (section 8). (e) **E3**: longs in rallies pay funding; H4's book received net funding only because its
short leg was in the names paying the most; the burn-in fires E3's rule (b) for both variants. (f) Costs are not the
first risk: on the burn-in E2 passes for both, the gap between gross and net Sharpe is 0.09 and 0.13. (g) **The
designer's judgement, stated as such and not as a measurement:** the most likely outcome of the two decision runs is a
kill at E3 or E8 or a FAIL at T1 (a net Sharpe below 0.94), at a cost of two trials and about three hours of compute; an
INCONCLUSIVE with T1 passing — the paper-trading path — is unlikely (well under one in five); a PASS at 2.4 to 2.75 is
not realistic for this family or, on the record of four families, for any family the program can build on this data.
**With this prior stated the user accepted on 2026-11-06 to spend validation-reading trials on a fifth family on the
cheap-kill understanding; the written confirmation with section 12 in front of the user is the sheet's A8, and the
burn-in grid's result bears on it (A2).**

---

## 1. Hypothesis family, instruments, data

| Item | Pre-registered value |
|---|---|
| Family id | `H5`; development runs before the freeze carry `H5-dev` (same governing document, same ceiling, train-only by policy and by the lock of section 6) |
| Instruments | **unchanged from `docs/HYPOTHESIS_H3.md` §1 "Instruments"**: Binance USDⓈ-M, USDT-margined, linear perpetual futures; the causal daily universe of section 1.1 chosen from `config/universe_screen.json`'s 237-symbol union (a data-loading superset, never the universe); `TRADIFI_PERPETUAL` contracts excluded by their `contract_type` field and the settled pseudo-symbols by name; no backfill is needed |
| Decision data | 1h klines per symbol, aligned on close time through one portfolio book (`docs/BACKTEST_PROTOCOL.md` §9), and the **causal daily close series** derived from them (`view.daily_close`, E-51, `docs/BACKTEST_PROTOCOL.md` §10.1), which carries both the signal and the per-name volatility |
| Funding data | `fundingRate` per symbol with its declared interval, read for the settlements the book pays or receives and for the funding regime of section 4.2; **never for the signal or the weights** |
| Mark data | 1h `markPriceKlines`: funding notional and the liquidation check use the mark known at the settlement instant; bars without one fall back to the kline close flagged `mark_missing` (H3 §1, unchanged) |
| Sizing | **unchanged from H3 §1 and §3**: no fixed unit; target weights × a gross target = equity × min(1, σ_target / σ̂_t), σ_target 5 % annualised carried over (section 3.2); gross never above 1 × equity; one net position per symbol; no pyramiding; research scale **100,000 USD** (section 3.3) |
| Costs (base, 1×) | **unchanged**: taker 0.04 % per fill, slippage 2 bp per fill, funding at every settlement for the position open at that instant at the mark known then; the cost multiplier scales fee and slippage, never funding; `config/execution/h5_research.yaml` (H3's file with `initial_equity_usd` alone changed; tested); multipliers 0.5 / 1 / 2 / 3 |
| Fill model | **unchanged**: market orders; decision at the close of the 00:00–01:00 UTC bar (section 1.4), fill at the 01:00 open within its `[low, high]`; participation cap 0.1 % of the fill bar's quote volume per symbol, the excess rejected and recorded; forced close at a symbol's last traded bar at 2× slippage (section 7.6); exchange step sizes passed by every decision-window run (section 3.3) |
| Risk envelope | `config/risk/h5.yaml`: `config/risk/h3.yaml` with the two USD caps at 15 % of the research scale, every other key H3's (section 7; hash `e6e5d76f…` in every H5 trial; tested); no development stage: every run of section 12 ran under it |
| Decision frequency | once per UTC day, at the decision close; positions are held between decisions |

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

**Unchanged from `docs/HYPOTHESIS_H3.md` §1.1**, which carries the definition, the five candidacy conditions and the
reasoning: on decision day `d` the universe is the top **N = 30** candidates ranked by the median daily quote volume
(USDT) over the trailing 30 calendar days as of `d − 1`, ties by symbol name; values `top_n 30`, `trailing_days 30`,
`min_history_days 60`, `min_window_obs 20`, the `universe` block of the three H5 YAMLs equal to `rank_carry.yaml`'s
(tested), so the H5 universe on any day equals the H3 and H4 universe on that day. On the six-month calibration window
the universe has 24 to 30 names, mean 28.5, and stands at 30 from 2020-08-29; on the twelve-month window it is empty
until March 2020 and 0 to 30, mean 23.1 (`outputs_e55.txt` (B), (D)). The decision window never starts thin (H3 §1.1).

A universe symbol can lack a signal or a volatility (section 1.2) while it is a candidate by volume, but the universe's
60-day history minimum dominates the signal's 23 completed days and the volatility's 31, so this is rare on the burn-in:
on the twelve-month window **2 `no_signal` name-days** and **0 `no_volatility` name-days** for H5a, H5b and the twin
(`outputs_e55.txt` (B)). **Inside the decision window the missing-day rule of section 1.2 reaches further than H4's
did.** The two holes of 2022 in the monthly kline files (`docs/DATA_NOTES.md` §8: 45 symbols of the union miss
2022-02-26 → 02-28, 46 miss 2022-04-01 → 04-02; `BTCUSDT` and `ETHUSDT` are complete) are days without an observation.
For H4 they removed a name from the ranking only on the decisions whose `d − 2` or `d − 23` fell on them; for H5 every
one of the 31 closes must be observed, so **a universe name among those symbols has no volatility on every decision from
2022-02-27 to 03-31 and from 04-02 to 05-03, 65 decisions of 1,581**: it is flat, recorded under `no_volatility`, and
those days fail `all_signalled`, so T4 does not count them. How many universe names that is has not been measured and
will not be before the freeze (it would read the window's universe); the rule is E-54's and is the fail-closed one, and
the sheet asks for it knowingly (Part B).

### 1.2 The signal and the per-name volatility (`cts/strategies/momentum.py::MomentumSignal`, `cts/strategies/tsm.py::RealisedVolatility`)

**The signal is H4's, unchanged (`docs/HYPOTHESIS_H4.md` §1.2):** for a universe symbol on decision day `d`, with `C(k)`
the close of the last 1h bar of the completed UTC day `k`, `r = C(d − 1 − skip) / C(d − 1 − skip − lookback) − 1` at
**`lookback_days 21`, `skip_days 1`**, i.e. `C(d − 2) / C(d − 23) − 1`. Both closes must be observed on exactly those
days; a start close of zero gives no signal; **a return of exactly zero is no signal** (`naive_carry`'s convention, kept
by `naive_momentum`); the decision day never enters the signal; a day of zero-volume placeholder bars inside a live
history is an observation of its frozen close. Why 21-1: H4 §1.2's reasoning, and for this family one more: the code was
fixed before any momentum run read the window (proposal §3).

**The per-name volatility.** `σ̂ᵢ` is the annualised realised volatility of the trailing **`volatility.lookback_days` =
30** completed daily close-to-close returns ending at `d − 1`: the **sample standard deviation of the 30 returns between
the 31 closes of the consecutive calendar days `d − 31 … d − 1`, × √365** (`realised_volatility`, the arithmetic of the
allocator's `BasketVolEstimator`, its own pure function because that class stays untouched for the earlier families'
byte identity). **A missing day means no volatility** (every day of the window must be observed, nothing is
interpolated, the name is recorded under `no_volatility` and is flat). **A series without variance means no weight**, as
does a close that is not positive (the inverse weight is undefined). The most recent completed day `d − 1`, which the
signal skips, **is** read here; the decision day never is; nothing after the decision close is reachable through
`view.daily_close` (tested with the causality test of `tests/test_tsm_strategies.py`). A frozen close counts as an
observation, as for the signal: a zero return in the window, which lowers `σ̂ᵢ` and raises the weight until it rolls
out; stated, not special-cased. Why 30 days: the lookback the basket estimator already uses (proposal §3); the grid of
section 2 measures 30 and 60 as a fragility axis only.

### 1.3 The directional book — H5a `tsm_vol_scaled` and H5b `tsm_vol_scaled_banded` (`params.signal`, `params.volatility`, `params.band`)

**H5a.** Every universe name with a non-zero signal and a volatility is held on the side of its own return: **wᵢ =
sign(rᵢ) / σ̂ᵢ**, normalised to **unit gross** (`Σ|wᵢ| = 1`), the basket then sized by the allocator's volatility target
(section 3.1). `hedged_book = False`. No leg size, no quantile, no rank: a name's side depends on its own return alone,
and its weight on its own volatility and on the others' only through the normalisation. On the six months of section
12.1 the book holds 16.59 names long and 11.88 short on average, with the longs from 1 to 30 and the shorts from 0 to
29; the net of the unit-gross weights averages **+0.179** and runs from −0.943 to +1.000, and on 21 of 184 decisions the
book has no short at all (`outputs_e55.txt` (B), (D)). The inverted run of T10 is `params.invert_direction`: every
weight flipped.

**H5b** keeps H5a's signal, universe and weights among the held names and adds a **no-trade band**: with **zᵢ = rᵢ /
(σ̂ᵢ × √(21 / 365))**, the return in units of its own horizon's volatility, a name is long only while `zᵢ ≥ +0.5`, short
only while `zᵢ ≤ −0.5` (both inclusive), else flat and counted under `banded`. **It is a plain threshold, as
pre-registered: no hysteresis, no state** (`params.band.z 0.5`; the root uses `signal.lookback_days` and
`volatility.annualisation_days`). The proposal called it the analogue of H3b's and H4b's rank buffers; **it is the
analogue for the book's size and not for its turnover, and the burn-in's fact is recorded here and acted on by nobody:**
a name near ±0.5 enters and leaves, so **H5b's turnover is higher than H5a's on a smaller book** — on twelve months 2.94
% against 2.14 % of the initial equity per day and 10.75 against 7.82 book-turns per year, on gross 5.9 % against 7.9 %,
fees 431.10 against 313.86 USD; on six months 4.11 % against 3.23 % (`outputs_e55.txt` (B), `campaign_e55.txt` E2). The
band keeps 38.9 % of the signalled name-decisions flat (0 % to 87.5 % per decision, median 36.7 %), so whole positions
enter and leave rather than deltas, which is why H5b's dust is 8.2 % against H5a's 25.3 %. Whether the user wants to
hear this before the freeze is the sheet's A7; the band is run as written.

**What the envelope applies to this book, and what it does not.** It applies: the **gross cap** of 1 × equity, the
**per-asset cap** of 15 % (with the halving while the abnormal-volatility limit is active), the order cap, the **3 %
daily-loss limit**, the **15 % drawdown halt with its 48-hour resume**, the **25 % permanent stop**, the funding cap,
the abnormal-volatility and stale-bar limits, the **liquidity cap** of section 7.5 and the **delisting rule** of section
7.6. It does not apply, **by E-45's design and not by a change for this family**: the **net-exposure drift cap of
section 7.3 and the BTC-equivalent cap of section 7.4, which exist to keep a *hedged* book hedged**
(`docs/RISK_POLICY.md` §8); a directional book's target net is what it is. The two quantities are still computed and
**recorded** at every decision (`allocations.jsonl` `net_drift`, `beta_exposure`, with `applies: false`). **Recorded, on
the burn-in: the BTC-equivalent exposure is above 10 % of equity on 38 of 184 decisions for H5a (maximum 27.9 %, largest
|Σ wᵢβᵢ| 1.649) and on 37 for H5b (17.9 %, 1.742) on six months, on 41 and 36 of 366 on twelve (E-54's smoke runs: 18
and 15 of 92); no scale-down, no trim; a hedged book would have been scaled on every one of those days**
(`outputs_e55.txt` (B), (D)). The ex-post daily β of the book to BTC is +0.020 (R² 0.114) for H5a and +0.022 (R² 0.157)
for H5b on twelve months, and +0.019 / +0.022 to the equal-weight universe (`gate_report_e55_burnin.json`, `beta`). The
price of the exemption is section 0's item (c): the book's market exposure is bounded only by σ_target, the gross cap
and the drawdown limits.

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

**Unchanged from `docs/HYPOTHESIS_H3.md` §1.4 and `docs/HYPOTHESIS_H4.md` §1.4:** every strategy decides at the **close
of the 00:00–01:00 UTC bar** and answers "hold" at every other close; the fills happen at the **01:00 open**. The
decision hour is a single pre-registered value; no other hour is run inside H5.

### 1.5 Closed symbol-trade and the full-book day (used by every count in this document)

**A closed symbol-trade is unchanged from `docs/HYPOTHESIS_H3.md` §1.5:** per symbol, in the portfolio book, a trade
opens when the symbol's position leaves zero and closes when it returns to zero; a reversal, which is ordinary for H5a,
H5b and the twin, whose names change sides, closes one trade and opens the next; a forced close of section 7.6 closes
the trade. **Per-trade expectancy (E2) is the ratio of sums**
(`cts/analytics/decomposition.py::expectancy_ratio_of_sums`).

**The full-book day of T4 is restated for a directional book, as one rule, in code
(`cts/analytics/decomposition.py::full_book_decision_days`).** A directional book has no legs of a designed size, so
H3's and H4's "exactly `k` per leg" has no meaning. The class declares **`all_signalled`** (`full_book_rule`): at least
one universe name has a non-zero signal and every such name is held (H5a, `naive_tsm`) or held or inside the band (H5b);
a signalled name without a volatility fails it, and a record without the counts fails it. **That rule alone has no
bite**: 92 of 92 on E-54's smoke window, including 20 flat days and a universe of 25, and 184 of 184 on the six months.
So **a decision day counts toward T4 when (i) `all_signalled` holds, (ii) the day's universe stands at the designed
`top_n` and (iii) the basket estimator is warm** (`vol_warm`: a day without exposure is not a full book). Why these two
conditions and not another: (ii) is what H3's and H4's designed-`k` rule did in fact require (a day whose universe was
thinner than `N` had no full book; `docs/decisions/h3_freeze.md` C2), so the three portfolio families count the same
days, and (iii) is the plain meaning of a book that is on; neither looks at what the book held, so neither can be moved
by the signal. The rule alone stays reported beside T4's count (`full_book_days_by_days_own_k`, E1's
`full_book_decision_days_by_days_own_k`). **What T4 then asks is ≥ 100 such days and ≥ 500 closed symbol-trades in the
decision window.** Burn-in: on the six months 125 of 184 (the rule alone 184), 612 closed symbol-trades for H5a and 517
for H5b; on twelve months **156 of 366** for all three signed books (the rule alone 337), **862** (H5a and the twin) and
**795** (H5b) closed symbol-trades, expectancy as a ratio of sums +1.04 % and +1.85 % of entry notional against the 1×
round-trip cost of 0.12 % (`outputs_e55.txt` (B), `campaign_e55.txt` E1, E2). Both counts are well above T4's levels on
4.3 years in view: **T4 is unlikely to bind for this family, and this document says so rather than leaving the
impression that it does.**

---

## 2. Parameters: primary configuration and the exact grid

> **DECISION PENDING: user — recommended: the primary configuration's principle as written below (item 7 of proposal
> §7): the 21-1 signal (H4's code, fixed before any momentum run), the 30-day per-name volatility, inverse-volatility
> weights, the ±0.5 band of H5b and the grid axes, fixed in this document before any run and never tuned on the decision
> window; confirmed on `docs/decisions/h5_freeze.md` A5 and A7 before the freeze.** The alternatives the proposal names
> are a 28-1 signal and a weekly decision day instead of the band. Whichever the user chooses replaces this block at the
> freeze (E-56), and section 8.1 `decisions_pending_user` records it.

**Primary configuration (the only configuration whose result decides the hypothesis), every value of the three YAMLs**
(`config/strategies/tsm_vol_scaled.yaml`, `tsm_vol_scaled_banded.yaml`, `naive_tsm.yaml`; a test asserts they equal
section 8.1 `primary_params`): `interval 1h`, `decision_hour_utc 0`; `signal.lookback_days 21`, `signal.skip_days 1`;
`volatility.lookback_days 30`, `volatility.annualisation_days 365` (H5a, H5b); `band.z 0.5` (H5b); `universe.top_n 30`,
`universe.trailing_days 30`, `universe.min_history_days 60`, `universe.min_window_obs 20`; `sizing.gross_fraction 1.0`,
`sizing.vol_target.enabled true`, `sizing.vol_target.sigma_target_annual 0.05`, `sizing.vol_target.lookback_days 30`,
`sizing.vol_target.warmup_gross_fraction 0`, `sizing.vol_target.annualisation_days 365`,
`sizing.min_notional_default_usd 5`. Hashes `8e14c198…`, `01a8e892…`, `27dffe26…` (section 12,
`tests/test_h5_configs.py`).

**Fragility grid (E6, T7; never used to choose a configuration).** The Cartesian product `signal.lookback_days ∈ {7, 14,
28} × universe.top_n ∈ {20, 30, 40} × volatility.lookback_days ∈ {30, 60}` = **18 points per variant** (the runner's
`grid_third_axis = volatility_lookback`, labels `grid-h5a-l28n40v60`), with `signal.skip_days` 1, H5b's `band.z` 0.5 and
the **basket estimator's `sizing.vol_target.lookback_days` 30 fixed at every point**: the third axis moves the name's
weight only, not the book's size rule. Written out as `(lookback, N, volatility)`:

| lookback | grid points |
|---|---|
| 7 | (7,20,30) (7,20,60) (7,30,30) (7,30,60) (7,40,30) (7,40,60) |
| 14 | (14,20,30) (14,20,60) (14,30,30) (14,30,60) (14,40,30) (14,40,60) |
| 28 | (28,20,30) (28,20,60) (28,30,30) (28,30,60) (28,40,30) (28,40,60) |

**The primary point (21, 30, 30) is not a grid point: its `top_n` and its volatility lookback lie on their axes, its
signal lookback does not** (section 8.1 `grid_fixed.primary_lookback_is_a_grid_point: false`), as H4's primary lookback
did not (`docs/decisions/h4_freeze.md` A5). The consequences H4 §2 states hold here: the plateau score and the cliffs of
T7 are measured on a neighbourhood that does not contain the configuration being judged, and no grid point reproduces
the primary run. The axes are proposal §3's, fixed before any run; the sheet's A5 asks for them in writing.

**Where the grid runs (section 9).** First on the **burn-in** (36 train-only trials, not counted): a cliff there — an
adjacent-point drop larger than 30 % of the grid's maximum net Sharpe, or a plateau score below 0.6 — kills the variant
(E6 on the burn-in is a kill only; the burn-in cannot pass T7; H3 §2, H4 §2). **The burn-in grid of this family has been
run** (E-55, section 12.2: `run_h3_campaign.py --window burn_in --hypothesis-id H5-dev --grid always` from a clean
checkout of `903440e`, the section 8.1 burn-in window, under the complete envelope, train-only): **H5a fires E6 on it**
(plateau score 0.598 < 0.6, and six cliffs, the largest 88.3 % of the grid maximum 1.93); **H5b fires E6 on it**
(plateau score 0.703, and six cliffs, the largest 65.6 % of the grid maximum 2.21). **Every cliff of both variants lies
on the same step of the first axis, between the 7-day and the 14-day lookback**; between 14 and 28 days, the two points
either side of the primary, no adjacent drop exceeds 30 %. Section 2's rule makes no distinction by axis or by distance
from the primary: read as written, **both variants are killed on the burn-in before any decision-window trial is spent,
and the family spends nothing**. **This draft records the fact and decides nothing; the consequence is the sheet's A2**,
as H4b's was (`docs/decisions/h4_freeze.md` A2). Then, if a variant stands, on the **decision window** for the first
variant that passes E1–E5, E8, E9: 18 counted trials, from which T7 is evaluated; the plateau score is the mean over the
18 Sharpes divided by their maximum, a cliff an adjacent-point drop larger than 30 % of that maximum, adjacency along
one axis. Moving to a grid point because it looked better is a selection, is not allowed inside H5, and would require a
new family with PBO applied to the selection.

---

## 3. Sizing: the volatility target, the research scale, minimum notionals and rebalance deltas

The rule is H3's (`docs/HYPOTHESIS_H3.md` §3), carried over with the YAML blocks copied verbatim (`sizing` of the three
H5 YAMLs equals `rank_carry.yaml`'s; tested). What is new is the scale, and what the same rule does to a directional
basket, which the burn-in measured and which this section states next to each inherited value.

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

**Unchanged from `docs/HYPOTHESIS_H3.md` §3.1.** At every decision: **gross target = equity × gross_fraction × f**,
`gross_fraction = 1.0` and **`f = min(1, σ_target / σ̂_t)`**; `σ̂_t` is the trailing realised volatility, annualised
with √365, of the **unit-gross basket** the weights describe — for H5a and H5b the signed inverse-volatility basket, for
`naive_tsm` its equal-weight signed basket — over its last **30 returns between consecutive decisions**. Target notional
per symbol = weight × gross target. **Warm-up rule: no exposure while `σ̂_t` is not warm** (`warmup_gross_fraction 0`);
the warm-up of section 6 makes the estimate warm before the first in-window decision on the six-month runs. The basket
estimator is not the per-name estimator of section 1.2, though both look back 30: this one measures the book, that one
sets a name's share of it, and the grid moves only that one.

What the burn-in shows that is specific to a directional book (`outputs_e55.txt` (A)): on the six months the signed
basket's **σ̂ is 0.514** for H5a, 0.623 for H5b (concentrated by the band) and 0.561 for the twin, against 0.775 for the
long basket of `market_vol_targeted` and 0.434 for H4a's hedged basket on its own six months (`docs/HYPOTHESIS_H4.md`
§3.1); so **`f` is 0.112** (H5a) and 0.087 (H5b), against 0.100 and 0.070, and the gross exposure **10.8 %** of equity
on average (maximum 23.1 %) for H5a, 8.2 % (14.9 %) for H5b. The proposal's 5.9 % and 196 USD per name were
`market_vol_targeted`'s row on the decision window, another book on another span; they are not contradicted, they were
an estimate, and these figures replace them for what follows.

### 3.2 σ_target = 5 % annualised, carried over from H3 §3.2 (decided by the user on 2026-11-06)

> **Decided by the user on 2026-11-06 (`docs/decisions/h5_proposal.md` §3, accepted with §7 items 1–5; recorded on
> `docs/decisions/h5_freeze.md` A1): σ_target 5 %**, H3's and H4's, the value of the strategy YAMLs and of every run of
> section 12. It depends on the window, the halt and the T9 budget, not on the signal or the book's direction.

**The derivation, restated and reproduced.** `docs/HYPOTHESIS_H3.md` §3.2 derives σ_target from two bounds that depend
on the decision window (4.332 years), the 15 % halt and the 25 % T9 budget and on nothing about the signal: the expected
maximum drawdown of a driftless path at the halt level gives σ ≤ 5.75 %, the T9 budget at the 95th percentile σ ≤ 5.43
%, and the smaller floored to the 0.5 % step gives **5.0 %**. It reproduces for H5 with the same seed and factors
(`power_dsr_h5_e55.txt` (A): mean factor 1.223, p95 2.214, p99 2.768; at 5 % the expected maximum drawdown over the
window is **13.04 %, p95 23.04 %, p99 28.80 %**, and the 15 % halt is a 1.44 σ√T event). The derivation's premise is the
book's realised volatility and not the signal's content; a directional book is the case where its daily-step Gaussian
path is least comfortable, since the basket's σ̂ lags a crash (section 0, item (c)), and T9 reads that on the decision
window.

**The measured consequence (section 12.1, `outputs_e55.txt` (A), (B), (D), (E); six months, H5a at 1× under the complete
envelope):**

| at | `f` mean | gross mean / max | attempted orders · **dust skips (share)** · refused < 10 USD (share) | BTC-equivalent above 10 % of equity (recorded) | participation clips (rejected share of traded) | net return · max DD |
|---|---:|---|---|---:|---|---|
| H5a σ_target 3 % (sensitivity, `configs/tsm_vol_scaled_sigma03.yaml`) | 0.067 | 6.6 % / 13.8 % | 5,850 · **1,889 (32 %)** · 583 (10 %) | 10 | 180 (6.4 %) | +2.27 % · 2.15 % |
| **H5a σ_target 5 % (carried over; the primary)** | **0.112** | **10.8 % / 23.1 %** | **5,850 · 1,296 (22 %) · 420 (7 %)** | **38** | **345 (14.4 %)** | **+3.81 % · 3.55 %** |
| H5a σ_target 8 % (sensitivity, `configs/tsm_vol_scaled_sigma08.yaml`) | 0.179 | 16.9 % / 37.3 % | 5,850 · **890 (15 %)** · 223 (4 %) | 74 | 572 (25.5 %) | +6.13 % · 5.64 % |
| H5b at 5 % | 0.087 | 8.2 % / 14.9 % | 3,674 · 263 (7 %) · 72 (2 %) | 37 | 366 (14.3 %) | +5.39 % · 2.88 % |

The sensitivity runs show what the target does to the book, not which target is best: 8 % halves the dust at the price
of a target **outside both a-priori bounds** (expected maximum drawdown 20.87 % above the 15 % halt, p95 36.86 % above
the 25 % budget) and of a capacity clip of a quarter of the traded notional; 3 % drives a third of the orders below the
minimum. **5 % is fixed by the bounds, and 3 % and 8 % are not pre-registered alternatives.** On the twelve-month
burn-in campaign the drawdown bootstrap of T9 gives **7.42 % (a1) / 6.95 % (a2)** of capital for H5a and 5.62 % / 5.30 %
for H5b against the 25 % budget, with observed drawdowns of 3.55 % and 2.87 % and no halt
(`gate_report_e55_burnin.json`, `t9`).

### 3.3 The research scale — 100,000 USD (decided by the user on 2026-11-06)

**The scale is a research setting, not a capital allocation** (proposal §7 item 4; `config/execution/h5_research.yaml`,
`initial_equity_usd`; plan L.15 stays open: real capital, if it ever comes, will be smaller). Why it had to move: at
10,000 USD a 30-name directional book is dust (proposal §1 item 5). The comparability cost is that H5's USD figures are
not H3's and H4's; every fraction-of-equity rule is identical.

**The arithmetic, measured on the burn-in** (`outputs_e55.txt` (D); warm decisions; the allocator's target notionals):

| over | variant | per-name target USD: median (p10 – p90), max | BTCUSDT median · below its 50 USDT minimum | ETHUSDT median · below its 20 USDT minimum | the 10 USD threshold as a share of the median name | dust skips · USD in total |
|---|---|---|---|---|---:|---|
| six months | H5a | **326.71** (178.97 – 751.82), 1,845.01 | 635.90 · 0 of 184 | 415.80 · 0 of 184 | 3.06 % | 1,296 (22.2 %) · 8,941 |
| six months | H5b | **434.69** (225.34 – 921.94), 2,412.25 | 753.81 · 0 of 121 | 565.58 · 0 of 112 | 2.30 % | 263 (7.2 %) · 1,964 |
| twelve months | H5a | **300.32** (173.22 – 668.84), 1,851.63 | 559.45 · 0 of 307 | 343.99 · 0 of 307 | 3.33 % | 2,301 (25.3 %) · 15,149 |
| twelve months | H5b | **398.79** (214.81 – 890.36), 2,558.76 | 664.04 · 0 of 187 | 509.24 · 0 of 199 | 2.51 % | 470 (8.2 %) · 3,511 |

Against the mean of `f × equity / n` (`power_dsr_h5_e55.txt` (B): 373 USD at `f` 0.112 and 30 names, 448 at 25, 560 at
20; 3,333 at the full factor): the inverse-volatility weights make the median name smaller than the mean and the names
with the lowest volatility the largest, so **BTC is held at about twice the median** and never near its minimum. A
median name is 65 × the 5 USDT minimum of an alt, 16 × the 20 USDT of ETH/LTC/LINK/BCH/ETC and 6.5 × the 50 USDT of BTC
(six months). The source of the minimums is `config/symbol_universe.csv` `min_notional`, with the 5 USDT default for
symbols without a snapshot value, exactly as H3 §3.3.

**The USD values of `config/risk/h5.yaml`:** `max_position_notional_usd 15000` and `max_order_notional_usd 15000`, 15 %
of the scale, the same fractions as H3's 1,500 of 10,000 (section 7.2). What the scale does not buy (H3 §3.3):
quantities are rounded down to the exchange step size — **decision-window runs pass the real step sizes**
(`--exchange-step-sizes`; section 8.1 `h5.execution_flags`; the campaign runner turns the flag on for a
validation-reading window and leaves it off on the burn-in, so the references of section 12 ran without them) — and the
participation cap binds harder as the scale grows (section 3.5).

### 3.4 Rebalance deltas below the minimum: skipped, recorded, and the drift that implies

**Unchanged from `docs/HYPOTHESIS_H3.md` §3.4:** an opening or increasing intent, or a partial reduction, below the
symbol's exchange minimum is **skipped and recorded** (`allocations.jsonl` `skipped`, reason `below_min_notional`); a
full close is never skipped; the risk engine refuses any order below **`min_order_notional_usd` = 10 USD**; the
pre-registered **rebalance threshold is `max(exchange minimum, 10 USD)` per order**, with no relative band. Consequence:
the book drifts from its targets by at most 10 USD per name per day, **3.06 % of the median H5a name** on six months
(the table above), 0.30 % of a name at the full factor (`power_dsr_h5_e55.txt` (B)). There is no aggregate bound on the
drift for this book: section 7.3 does not apply, and its quantity is recorded (below). Burn-in (`outputs_e55.txt` (B)):
on the six months H5a skipped **1,296** deltas as dust (22 % of its 5,850 attempted orders) and the engine refused 420
below 10 USD (7 %); H5b 263 (7 %) and 72 (2 %); on twelve months 2,301 (25 %) and 692 (8 %), 470 (8 %) and 113 (2 %);
E-54's smoke record found every skipped order a delta on a name already held and no whole new position skipped. The
daily turnover of **3.23 % of the initial equity (H5a) and 4.11 % (H5b)** on six months, 2.14 % and 2.94 % on twelve, is
what the decision window's E2 measures.

### 3.5 The capacity ceiling (participation cap, measured at this scale on the whole burn-in)

**A fact, not a criterion.** The rule is H3 §3.5's: an order fills in full only up to 0.1 % of the fill bar's quote
volume, the excess rejected and recorded; impact beyond the 2 bp allowance is not modelled (plan L-18). H3 §3.5
estimated that the decision window's 30th-ranked name trades 10 to 30 × more than the burn-in's, so that the same rule
allows a scale of the order of 10⁵ USD there: an estimate, not a measurement, and this family's scale sits at it. On the
burn-in, whose names are thin, **the participation cap binds** (`outputs_e55.txt` (D); `capacity_limited` is true for
every run but `btc_buy_hold`):

| run (1×) | twelve months: clips · rejected USD · **share of the traded notional** | six months: clips · share |
|---|---|---|
| H5a `tsm_vol_scaled` | 576 · 127,609 · **16.3 %** | 345 · 14.4 % |
| H5b `tsm_vol_scaled_banded` | 782 · 241,956 · **22.4 %** | 366 · 14.3 % |
| `naive_tsm` | 519 · 96,235 · 14.1 % | 303 · 11.6 % |
| `market_vol_targeted` | 66 · 6,053 · 5.4 % | 49 · 8.3 % |
| `btc_buy_hold` | 0 | 0 |

For comparison, H4a's 171 clips and 11.7 % at 10,000 USD on the same twelve months (`docs/HYPOTHESIS_H4.md` §3.5). The
cap is part of the fill model: a clipped order simply holds less than its target until the next decision, so the
burn-in's books are smaller than their targets on the thin names, and the gate reads `capacity_limited` and the clipped
notional as a diagnostic. The liquidity cap of section 7.5 is the risk-layer rule, and it never acted.

---

## 4. Regime definitions

H3's three regime families (`docs/HYPOTHESIS_H3.md` §4), unchanged in definition; the funding regime is obtained for a
run without a carry record exactly as H4 does it.

### 4.1 Market regime: the H1 §4 BTC classifier (E-12b), unchanged

Five regimes plus `UNKNOWN` from BTCUSDT 1h, exactly as `docs/HYPOTHESIS.md` §4, `docs/HYPOTHESIS_H3.md` §4.1 and
`docs/HYPOTHESIS_H4.md` §4.1; the label in force at the previous close of **BTCUSDT** is the portfolio's market regime
for the bar. On the twelve-month burn-in campaign it labels 75.7 % of the bars (the classifier's 2,880-bar warm-up
against a data start in 2020-01; with the 8,760-bar warm-up of a decision-window run every in-window bar is labelled;
`campaign_e55.txt` E5). No regime-gated variant is pre-registered for H5, although a directional book has an a-priori
reason to care about the market regime: gating it would be a second signal, hence a new family.

### 4.2 Funding regime (H3 §4.2, unchanged in definition; computed from `funding_per_day` as for H4)

**Unchanged from `docs/HYPOTHESIS_H3.md` §4.2 and `docs/HYPOTHESIS_H4.md` §4.2**, including H4's mechanism: at every
decision close each of H5a, H5b and `naive_tsm` records under `funding_per_day` the realised funding rate per day over
the settlements of the trailing **3 days** for every universe name with a settlement in that window
(`cts/strategies/momentum.py::funding_regime_record`, `FUNDING_REGIME_LOOKBACK_DAYS`, fixed in code, read from no
configuration file and independent of every H5 parameter), `m_d` is the median of those values, and the regime of
decision `d` is **`HIGH_FUNDING`** when `m_d` is above the median of `m` over the 364 calendar days before `d` and
**`LOW_FUNDING`** otherwise, `UNKNOWN` while fewer than **250** daily observations exist. The statistic is a property of
the universe, so an H5 run, an H4 run and an H3 run on the same data carry the same labels; it enters no weight.
`cts/analytics/regimes.py::funding_regime` reads `funding_per_day` for these runs (`median_key funding_per_day`,
`funding_regime_e55.txt`).

**Counts on the burn-in (T8's funding family; `funding_regime_e55.txt`).** On the six-month window **no label exists**:
224 universe days in all, 0 labelled decisions. On the twelve-month campaign the first label falls on **2020-11-06**
(`LOW_FUNDING`, at 250 trailing observations) and the window ends with **75 `HIGH_FUNDING`, 12 `LOW_FUNDING` and 279
`UNKNOWN` decisions** (1,799 / 288 / 6,697 bars in force of 8,784), the same for H5a, H5b and the twin. With the
8,760-bar warm-up every in-window day of a decision-window run is labelled (H3 §4.2). So T8's funding family and E5's
funding rule are **evaluable** on the burn-in campaign, on 87 decisions that end in a rally: they print H5a
`HIGH_FUNDING` 2.49 and `LOW_FUNDING` −4.88, H5b 3.91 and −1.33, and E5's funding rule fires for both on twelve days of
`LOW_FUNDING` (`campaign_e55.txt` E5). Mechanics; nothing is read from it.

### 4.3 Calendar-year slices (E5)

**Unchanged from `docs/HYPOTHESIS_H3.md` §4.3:** the net PnL and the net Sharpe of the decision window are reported per
calendar year — 2021 (from 02-01), 2022, 2023, 2024, 2025 (to 05-31) — and E5 kills a result whose net PnL is positive
in fewer than two of the five (section 8). The provenance of section 0 applies. The burn-in has the pair 2020 / 2021
only (January 2021 being 744 bars): H5a +4,185 / +1,533 USD, H5b +6,004 / +2,884 (`campaign_e55.txt` E5) — a count of
two positive "years" that says nothing about the rule.

---

## 5. Baselines (three, all run at the H5 scale; nothing adopted; same harness, same universe rule, same costs, same window, same envelope)

> **Decided by the user on 2026-11-06 (recorded on `docs/decisions/h5_freeze.md` A3):** the runner's adoption guard
> stays; no row of another family is adopted; H5's baselines are three, all run at the H5 scale at 1× and the three cost
> re-runs (12 trials). This replaces proposal §3's "five H3 rows adopted as diagnostics", which the guard refuses.

| id | Rule (decision at the close of section 1.4; fills at the next open) | Sizing under the H5 envelope | Role |
|---|---|---|---|
| `btc_buy_hold` | long BTCUSDT from its first in-window bar, never rebalanced | **a fixed 10 % of equity at entry** (`sizing.gross_fraction 0.10`; H3 §5 explains the fraction and the daily-loss flattens it still takes): 10,000 USD at this scale | E0's hand check on the family's own row, and the concentrated single-name reference |
| `market_vol_targeted` | equal-weight long of the day's universe (section 1.1), rebalanced daily, through the volatility target of section 3 (σ̂ of the equal-weight long basket) | σ_target 5 %, lookback 30, warm-up fraction 0 | **the comparable-risk passive directional exposure**: T6's passive comparison and the diagnostic CI |
| `naive_tsm` | **the sign of the 21-1 signal of section 1.2 on every universe name with a signal: long every name whose trailing return is positive, short every name whose return is negative, equal weights `± 1 / n` over the `n` signalled names, no volatility scaling, not dollar-neutral** (`naive_momentum`'s rule exactly, on an unhedged book, `cts/strategies/tsm.py::NaiveTsmStrategy`) | through the same volatility target as H5a (σ̂ of its signed basket) | **the mechanistic twin**: T6's difference CI, so that the per-name volatility scaling is what must be distinguishable |

**Why nothing is adopted.** `H3Campaign.adopt` requires an adopted row's risk and execution hashes to equal the
campaign's (the hardening of 2026-11-05), so a row of H3 made under `h3.yaml` (`50a66f00…`) and `h3_research.yaml`
(`27776295…`) cannot stand under `h5.yaml` (`e6e5d76f…`) and `h5_research.yaml` (`bae6186d…`). E-54 found it and did not
weaken the guard; the user kept the guard on 2026-11-06 and chose to run the baselines at the H5 scale. In code:
`H5_SPEC.adopt_from_families` is empty, so a `--adopt` of another family's row is refused whatever the row recorded
(`tests/test_campaign_h5.py`), and section 8.1 carries no `baselines_adopted` block, so the runner's
`adoption_refusal()` has nothing to wait for. The cost is 12 validation-reading trials where proposal §3 had 8, `N` ≤
128 where it had 124.

**Why these three.** `flat`, `market_ew` and `naive_carry` are **not baselines of H5**: `flat`'s Sharpe is 0 by
definition, which T1 and T13 already say, and its H3 rows sit in rule R2's variance; `market_ew` is H3's unscaled long
basket, which the envelope stopped on 2021-04-23 (`docs/decisions/gate_c_h3.md` §3) and which no diagnostic of H5 needs;
`naive_carry` is H3's twin. What they showed on the window stays disclosed in section 0. `market_vol_targeted` replaces
`market_ew` in T6 and in the diagnostic CI for a reason of its own: at 10,000 USD its row holds 20 USD per name and
cannot hold BTC at all (proposal §1 item 5), and at this scale it is a book.

**T6 for H5** compares the net Sharpe with **`market_vol_targeted`** and with **`naive_tsm`** and requires the bootstrap
95 % CI of the Sharpe difference versus `naive_tsm` to exclude 0; the CI versus `market_vol_targeted` is a registered
diagnostic (section 8; section 8.1 `t6_comparison_set`, `diagnostic_ci_baseline`). `btc_buy_hold` is reported and is not
a T6 comparator. T13's baselines (section 8) are `market_vol_targeted` and `flat`, `flat` being the yardstick at Sharpe
0 with no run behind it.

**The twin's convention, stated.** `naive_tsm` keeps `naive_carry`'s and `naive_momentum`'s two conventions: equal
weights `± 1 / n` over the signalled names, net direction free. It differs from H5a in the per-name volatility scaling
alone, since H5a is unhedged too: on the same signal and the same universe the only difference between them is `1 / σ̂ᵢ`
against `1`. That is a cleaner isolation than H4's twin had (H4a was ranked and dollar-neutral, its twin neither). It is
also a low bar in one respect and a high one in another: the twin takes more single-name risk per dollar in the most
volatile names, and on the burn-in (section 12.2) its basket's σ̂ is 0.561 against H5a's 0.514.

Lookbacks (the universe history, the signal's 23 days, the per-name volatility's 31 closes, the basket estimator, the
regime warm-ups) may use bars before the window start; nothing is fitted. Volatility matching to 20 % annualised is
applied ex post to each equity curve for return and drawdown comparisons; Sharpe is scale-invariant and the T6
comparisons use the unscaled series. The limits of sections 7.3–7.4 exist to keep a *hedged* book hedged and are applied
to none of this family's runs (`hedged_book = False` for H5a, H5b and all three baselines); everything else of section 7
applies to every run.

---

## 6. Decision window, burn-in, splits and the test-split rule

**Unchanged from `docs/HYPOTHESIS_H3.md` §6 and `docs/HYPOTHESIS_H4.md` §6**, the family's windows being theirs (section
8.1 `decision_window`, `burn_in_window`; a test asserts the equality):

| Window | From | To | Role in H5 |
|---|---|---|---|
| burn-in | 2020-02-01 00:00:00.000 (data starts 2020-01) | 2021-01-31 23:59:59.999 | **calibration only** (section 12): the signal, volatility and sizing mechanics, the envelope pre-flight under the complete file, the burn-in campaign and its grid. Train data. Not part of the decision window; **nothing seen on it decides anything** except where a kill of section 8 is pre-registered to act on it (E6 on the burn-in grid, section 2), and no run of this document has a window end later than 2021-01-31T23:59:59.999Z. The nine calibration runs of section 12.1 use 2020-07-01 → 2020-12-31 inside it with a 2,400-bar warm-up (`--start/--end`; `run_h3_campaign.py --window burn_in` takes the section 8.1 window) |
| **decision window** | **2021-02-01 00:00:00.000** | **2025-05-31 23:59:59.999** | the **decision** window: every criterion of section 8 is evaluated here and only here; 37,944 hours, 1,581 decision days; it spans the train split (to 2024-01-31) and the whole validation split (2024-02-01 → 2025-05-31) of `config/splits.json`, so every decision-window trial is validation-reading and counts (rule R1). What has been seen on it by H1, H3 and H4 is section 0's disclosure |
| test | 2025-06-01 00:00:00.000 | 2026-10-15 23:59:59.999 | confirmation only, opened once program-wide; **locked** |

**Warm-up.** Decision-window runs use the harness default of **8,760 bars** (365 days before 2021-02-01, from
2020-02-01): it covers the 60-day universe history, the signal's 23 completed days, the per-name volatility's 31 closes,
the 30 decisions of the basket estimator, the 2,880 bars of the BTC classifier and the 365-day trailing median of the
funding regime. Calibration runs use **2,400 bars**. Why 2,400 and not less: the harness holds no bar before the
warm-up's start, so the universe's 60-day history rule gives the first universe only 60 days in, and the basket
estimator needs 30 returns between decisions on top of it — **(60 + 31) × 24 = 2,184 bars** for a warm book at the
window's start. E-54's smoke runs used 1,680 bars and had no exposure on the first 20 of their 92 days
(`e54_smoke_runs.txt` note (1)); 2,400, the H3 and H4 convention, is enough. The regime labels of section 4 need the
full warm-up to be present from the first in-window day.

**Single-opening rule (program-wide; `docs/BACKTEST_PROTOCOL.md` §5, E-38).** The test split is opened exactly once, for
exactly one configuration, by whichever family first passes its validation criteria; after that opening no family opens
it again (`config/test_split_opened.json`; neither H3 nor H4 opened it, `docs/decisions/gate_c_h3.md`,
`docs/decisions/gate_c_h4.md`). Within H5 the candidate under the H1 rule is the primary configuration of the variant
with the higher decision-window DSR among those that passed every criterion of section 8. If neither did, the test split
is not opened for H5. On the test split T13 applies (section 8). Mechanics: the loader and the harness refuse any window
touching the split unless `--unlock-test` is passed **and** this document exists **and is frozen** (`registered_utc`
set; a draft cannot unlock, `cts/backtest/splits.py::document_is_draft`, tested for this file) and, at Stage 5, its hash
equals `config/preregistration_h5.json`.

**The split lock of every H5 run before the freeze — enforced in code, not only by policy.** While this document is a
draft (`registered_utc` unset), both harnesses refuse, before registration, any trial under `H5` or `H5-dev` whose
window intersects the validation split (`cts/backtest/splits.py::guard_family_may_register`,
`UnfrozenPreregistrationError`, named after the document and the freeze; `tests/test_h5_preregistration.py` runs a
fixture inside the validation split against this file and asserts that no row and no run directory is written);
train-only windows are admitted, under `H5-dev` and, as for H4's draft, under `H5`. E-54's hand-over found the same gap
E-51 had: while no document existed, the guard did not restrict `H5-dev` and a train-only read of 2021–2024 would have
registered without complaint; this draft closes it (commit `633fdad`), and both E-54 runs end 2020-10-31T23:59:59.999Z
by the window-end discipline. So no window end later than 2024-01-31T23:59:59.999Z is possible before the freeze, and
for calibration none later than 2021-01-31T23:59:59.999Z by this document's rule; the freeze checklist asserts that
every `H5-dev` row has `reads_validation = 0` and that window end.

---

## 7. Risk envelope (`config/risk/h5.yaml`: H3's file with the two USD caps at 15 % of the research scale)

> **Decided by the user on 2026-11-06 (proposal §7 item 4; recorded on `docs/decisions/h5_freeze.md` A1).**
> `config/risk/h5.yaml` is `config/risk/h3.yaml` with `max_position_notional_usd` and `max_order_notional_usd` at
> 15,000, the same 15 % of the research scale; every other key is byte-for-value H3's (`tests/test_h5_configs.py`). A
> different envelope file is what a different scale requires, and the guard of section 5 is why the baselines run under
> it too.

Every value below is pre-registered in `docs/HYPOTHESIS_H3.md` §7, restated in `docs/HYPOTHESIS_H4.md` §7, hashed into
every H5 trial through `config/risk/h5.yaml` (hash `e6e5d76f…`; the file equals the `h5.envelope` block of section 8.1,
tested), and never tuned per trial. The readings E-45 fixed where H3's §7 left room were confirmed by the user at H3's
freeze (`docs/decisions/h3_freeze.md` B1–B5) and bind H5 unchanged. Decision-window runs pass the exchange step sizes
(section 3.3); the burn-in references of section 12 ran without them. **No development stage**: every calibration and
campaign run ran under the complete file, so the pre-flight H2 §7.4 and H3 §12.3 asked for is every run of section 12
(section 7.7, section 12.3).

**Calibration procedure (plan H.4, as applied here).** H3 §7 calibrated each limit for its universe from an a-priori
quantity and a burn-in maximum, with a safety factor of at least 1.2, and pre-flighted the file. For H5 the limits are
fractions of equity, unchanged; the a-priori quantity that differs is what a name holds, which section 7.2 states; what
remains is steps (2) and (4) for a directional book: measure each limit's quantity under the complete file on the
burn-in and count every action (section 12.3). The file does not move a limit: a different envelope is a different
family, and this document records where it acts.

### 7.1 Drawdown halt with resume, permanent stop, daily loss (the H2 design, `docs/HYPOTHESIS_H2.md` §7.2)

| Element | Pre-registered rule (H3 §7.1) | Value in `h5.yaml` |
|---|---|---|
| Halt trigger | equity drawdown ≥ **15 %** from the reference peak (the running maximum since the run start or the last resume), evaluated at every close on the portfolio equity | `drawdown_halt_pct 15.0` |
| On halt | flatten every position with reduce-only intents at the next open; state `HALTED`; `halt_until = halt close + 48 h`; no opening or increasing intent while halted; reduce-only exits pass | `drawdown_halt_cooldown_hours 48` |
| Resume | at the first close at or after `halt_until` the state returns to active and the reference peak is reset to the equity at that close; the strategy's next decision may re-enter | (E-33 semantics) |
| Permanent stop | equity drawdown ≥ **25 %** from the all-time peak (never reset): flatten, `STOPPED`, no resume in a backtest; operator-only in paper/live (plan H.5) | `drawdown_stop_pct 25.0` |
| Daily loss | ≥ **3 %** of start-of-day equity: flatten, no new exposure until the next UTC day | `max_daily_loss_pct 3.0` |

Values and why: H3 §7.1 (15 % and 25 % are H1's halt and the T9 budget; under the null the halt is a 1.44 σ√T event at
σ_target 5 %, section 3.2). **Directional books meet these limits in a way a hedged book did not**, and the proposal
says so (§5 (c)). Burn-in (`outputs_e55.txt` (B)): **no halt, no resume, no stop and no daily-loss flatten for H5a, H5b,
the twin or `market_vol_targeted`** on the six months, at σ 3 %, 5 % and 8 %, or on the twelve; so **these four limits
are recorded as not fired on any H5 strategy run of the burn-in**, a fact about one year of train data. `btc_buy_hold`
took **2 risk flattens** and 8 daily-loss refusals on the twelve months (its 10 % notional drifts with the price; H3
§12.5 item 2).

### 7.2 Per-asset, order, gross and minimum-order limits (in `h5.yaml`)

| Limit | Rule (H3 §7.2) | Value | H5 on the burn-in (section 12.3) |
|---|---|---|---|
| per-asset cap | position notional of one symbol ≤ **15 % of equity**; the cap in force is the smaller of the fixed value at the research scale and the fraction of current equity (B1), halved while the abnormal-volatility limit is active; an opening intent above it is reduced and recorded | `max_position_notional_usd 15000`, `per_asset_fraction_of_equity 0.15` | a name's weight is `(1/σ̂ᵢ)/Σ(1/σ̂ⱼ)`, so the largest names are the least volatile; at the measured factor the largest target is **1,851.63 USD** (1.9 % of equity) on twelve months for H5a, **2,558.76 USD** (2.6 %) for H5b; **0 reductions** for H5a, H5b, the twin and `market_vol_targeted`; `btc_buy_hold` took **13** `risk_reduce` decisions on the six months and 26 on the twelve (`outputs_e55.txt` (B); a fixed-fraction position whose notional grows with the price; E-55's scripts do not analyse which of the cap's two forms acted) |
| order cap | one order ≤ the per-asset cap | `max_order_notional_usd 15000` | a name enters in one fill; 0 reductions |
| gross cap | Σ \|position notional\| ≤ **1 × equity** | `max_leverage 1.0` | Phase-1 rule; 0 reductions (the gross reached 23.1 % of equity at most, 37.3 % at σ 8 %) |
| minimum order | order ≥ **10 USD** | `min_order_notional_usd 10` | section 3.4: 420 refusals (H5a) / 72 (H5b) on the six months, 692 / 113 on the twelve |
| funding cap | no opening of same-direction exposure at a settlement rate above **0.3 %** | `max_funding_rate_abs 0.003` | **acts on a trend book in both directions**: on six months 4 + 4 refusals for H5a (`funding_rate_too_high_for_long`, `funding_rate_too_negative_for_short`), 2 + 1 for H5b; on twelve 4 + 5 and 4 + 1 |
| abnormal volatility | no new exposure while the 24-bar realised volatility exceeds **3 ×** its causal 720-bar baseline | `max_realized_vol_multiple 3.0` | 21 refusals (H5a), 18 (H5b) on the six months; 35 and 39 on the twelve |
| stale bars | no new exposure while the symbol's last bar is older than **2** intervals | `stale_bar_intervals 2` | unchanged; the delisting window of 7.6 builds on it |

(`bar_flagged` refusals, the flash-wick rule of the fill model: 25 for H5a and 18 for H5b on the six months, 49 and 42
on the twelve.)

### 7.3 Net-exposure drift cap (E-45): hedged books only, not applied to H5's books

**The rule is `docs/HYPOTHESIS_H3.md` §7.3's and does not apply here: `hedged_book = False` for H5a, H5b and all three
baselines**, by E-45's design (`docs/RISK_POLICY.md` §8), not by a change for this family;
`net_drift_fraction_of_equity_max 0.10` stays in the file because the file is H3's with two values changed. The quantity
is computed and recorded at every decision (`allocations.jsonl` `net_drift`, `applies: false`), with the strategy's
target net as its reference: **no trim, on any run**; the drift reached 8.8 % of equity on the six months for H5a and
9.8 % for H5b, 7.9 % and 7.5 % on the twelve, and at the σ 8 % sensitivity 14.2 % with five recorded breaches that
nothing acted on (`outputs_e55.txt` (B), (D)). So the book's distance from its own target net is bounded by nothing but
the daily rebalance.

### 7.4 Correlated-exposure factor (E-45): hedged books only, recorded and not applied to H5's books

**The rule is `docs/HYPOTHESIS_H3.md` §7.4's and does not apply here, for the same reason.** The `BTC-equivalent
exposure` `|Σ wᵢβᵢ| × gross` is computed from the same 30-decision betas and **recorded** (`allocations.jsonl`
`beta_exposure`, `applies: false`; `metrics.json` `allocation.beta_breaches`, the count of decisions above 10 % of
equity; `beta_scale_downs` is 0 by construction). **It is above 10 % of equity on 38 of 184 decisions for H5a (maximum
27.9 %) and 37 for H5b (17.9 %) on the six months, 41 and 36 of 366 on the twelve (27.9 %, 18.0 %), 74 at σ 8 % (44.7
%), 10 at σ 3 % (16.8 %)**; 38 for the twin (27.4 %) and 44 for `market_vol_targeted` (17.9 %, largest |Σ wβ| 2.124)
(`outputs_e55.txt` (B)). That is what an unhedged book is, and section 1.3 says what bounds it. Keys in `h5.yaml`:
`btc_equivalent_exposure_fraction_max 0.10`, `beta_lookback_decisions 30`, `beta_min_pairs 20`.

### 7.5 Liquidity cap per order (E-45)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.5 and its freeze reading (B4):** an opening or increasing intent's notional
≤ **0.5 % of the symbol's trailing-30-day median daily quote volume** as of `d − 1`; an intent above it is reduced and
recorded, one with no measure is refused (`liquidity_measure_unknown`). H3 measured the cap's reach at a scale of the
order of 10⁶ USD on the thinnest 2020 names; **0 reductions and 0 refusals** under this rule for H5a, H5b, the twin and
`market_vol_targeted` on every run of section 12 (`outputs_e55.txt` (B)). `btc_buy_hold`, which decides at every close,
has 694 `liquidity_measure_unknown` refusals on the twelve months, none on the six (its re-entry attempts before a
measure exists; not analysed by E-55's scripts, and not a limit acting on a book). Key in `h5.yaml`:
`liquidity_cap_fraction_of_median_daily_volume 0.005`.

### 7.6 The delisting rule (E-43's forced close; the E-45 delisting window; renames)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.6**, which states the rule, its non-causal component and the causal
delisting window in full; the sensitivity E9 quantifies the forced closes and kills on their contribution (section 8).
Keys in `h5.yaml`: `delisting_missing_settlement_intervals 2`, `delisting_zero_volume_bars 24`, `stale_bar_intervals 2`.
**Burn-in count:** `LENDUSDT` (reason `delisted`, closed at its last traded bar 2020-10-09 23:59:59.999 UTC) is the
**one forced close** of every signed and passive run, on the six months and the twelve; on the twelve-month campaign H5a
and H5b held it **short** at that bar and its whole net is **+33.29 USD for H5a (0.6 % of |net|; the forced fill's own
trade +11.98) and −5.45 USD for H5b (−0.06 %)**, far below E9's 25 %; the delisting window opened on no run
(`delisting_window_entries 0`) (`outputs_e55.txt` (B), `campaign_e55.txt` E9). The renames in the run (`MATICUSDT →
POLUSDT`, `EOSUSDT → AUSDT`) are recorded and fall outside it.

### 7.7 What the calibration runs actually ran under

Every run of section 12 — the nine calibration runs of 12.1 and the 58 trials of the burn-in campaign of 12.2 — ran
under **`config/risk/h5.yaml` complete** (`e6e5d76f…`; every key of 7.1–7.6 explicit) and
`config/execution/h5_research.yaml` (`bae6186d…` at 1×, `0ddc581a…` at 2×; the campaign's 0.5× and 3× files at theirs),
with the exchange step sizes **off** (a decision-window run passes the flag, section 3.3), so the pre-flight is the
record itself. The limits that acted in the H5a run at 1× on the six months: 420 refusals below the 10 USD minimum, 25
on flagged bars, 21 for abnormal volatility, 8 funding-cap refusals, 345 participation-cap clips, 1 forced close
(`LENDUSDT`); and 0 halts, 0 resumes, 0 stops, 0 daily-loss flattens, 0 per-asset or leverage reductions, 0 liquidity
reductions, 0 delisting-window entries. H5b at 1×: 72 / 18 / 18 / 3 / 366 / 1 and the same zeros. The two E-54 smoke
runs ran under the same two files on 2020-08-01 → 2020-10-31 at a 1,680-bar warm-up; they are disclosed in section 0 and
are not part of the record of section 12.

---

## 8. Frozen acceptance thresholds, kill experiments and registered diagnostics (plan G.6, J)

All criteria are evaluated on the **decision window, net of costs at 1×**, on **hourly simple returns of the portfolio
equity curve** `r_t = E_t / E_{t−1} − 1`, annualised with 8,760 periods; "Sharpe" means the naive annualised Sharpe, the
Lo (2002) Sharpe is reported alongside, and the stationary bootstrap (block ≥ 2 × the settlement interval in bars = 16,
cross-checked at 24 and 168, 2,000 replications, seed 20261017) carries the dependence — exactly `docs/HYPOTHESIS_H3.md`
§8 and `docs/HYPOTHESIS_H4.md` §8. The thirteen criteria keep H1's values; the restatements for a portfolio are H3's,
each at least as demanding as H1's, with **T4's full book restated for a directional book and T6's comparators and T13's
baselines named for H5**. `cts/validation/gate.py` refuses a non-H1 document that is looser on any H1 criterion or kill
level (`looser_than_h1`; `tests/test_h5_preregistration.py` asserts it for this file and that every other threshold and
kill level equals H4's).

| # | Criterion | Frozen value | Restatement for H5 and why it is not looser |
|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | as H1 |
| T2 | deflated Sharpe p-value, trial count by rule R1, variance by rule R2 | < 0.05 if the final program-wide count is ≤ 100; **< 0.01 if > 100** | as H1; the count starts at 88 and stands at 108 once the baselines are spent, so **every H5 gate evaluation that can end in anything but a kill is at 0.01** |
| T3 | PBO (CSCV, S = 16), where a configuration is *selected* | < 0.30 | not applicable on the pre-registered-defaults path (the grid is never a selection) |
| T4 | activity | **≥ 100 decision days with a full book (section 1.5: `all_signalled`, the universe at `top_n`, a warm basket estimator) AND ≥ 500 closed symbol-trades** in the decision window | H3's restatement, with the full-book day restated for a book without legs; five times H1's count on the rule's own unit. Burn-in: 156 / 862 (H5a), 156 / 795 (H5b) on twelve months, already above both levels |
| T5 | cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 | as H1 |
| T6 | baseline superiority | net Sharpe above **`market_vol_targeted`** and above **`naive_tsm`**; the bootstrap 95 % CI of the Sharpe difference versus **`naive_tsm`** excludes 0 | H3's restatement with H5's comparators (section 5): the comparable-risk passive directional exposure and the mechanistic twin without the volatility scaling; the CI against the twin, so that the scaling itself must be distinguishable. The CI versus `market_vol_targeted` is reported as a diagnostic |
| T7 | plateau score over the 18-point decision-window grid of the variant | > 0.8, no adjacent drop > 30 % of the grid maximum | as H1 on H5's grid (section 2; the primary is not a grid point, stated there) |
| T8 | regime slices (`UNKNOWN` excluded) | market regimes: Sharpe ≥ 0 in ≥ 3 of 5, none below −0.5; **and** funding regimes: Sharpe ≥ −0.5 in both and ≥ 0 in at least one | H3's restatement: H1's rule on the BTC classifier plus the funding family of section 4.2, strictly more demanding |
| T9 | max-drawdown bootstrap 95th percentile | **below 25 % of capital under both readings of the paragraph below** | H3's restatement: H1's USD reading *and* the returns reading |
| T10 | inverted-signal sanity | the direction-inverted variant's CI lower bound must not be > 0 | as H1 (every weight flipped; `params.invert_direction`) |
| T11 | minimum backtest length (Bailey–López de Prado) with R1's `N` | ≤ 37,944 h (the decision window) | as H1 |
| T12 | walk-forward (Gate D) | SD/mean of window Sharpe < 0.5; corr(window index, Sharpe) > −0.3; ≥ 60 % of windows positive | as H1; the windows are the five calendar years of section 4.3 |
| T13 | test split (opened once, section 6) | net Sharpe > 0 **and** above **`market_vol_targeted`** and **`flat`** on the test period | H3's restatement with the family's passive exposure in place of `market_ew`; `flat` stands at Sharpe 0 by definition and needs no run (section 5). An interpretation for the sheet (Part B) |

**Rule R1 — the deflation count never resets.** `N` for T2 and T11 is `count_all()`, the number of validation-reading
trials in the registry across all families at the moment the gate is evaluated: **88** before any H5 decision-window run
— H1's 39, H3's 48 (the failed first attempt and the 47 rows of its campaign) and H4's 1 — and section 8.1
`count_all_at_draft` records it. Every decision-window trial of section 9 adds one, crashed runs and retries included;
the train-only `H5-dev` rows never enter it (`tests/test_h5_preregistration.py`: a fresh registry counts 88 and has no
H5 row).

**Rule R2 — the variance comes from comparable trials.** `V` is the sample variance of the annualised naive Sharpes of
the validation-reading trials, across families, whose window is H5's **full decision window**: **47 rows** today (H3's
46 completed and `h4-h4a-1x`), sd **0.627 per year**, from 0.00 (`h3r2-base-flat-1x`) to 1.99 (`h3r2-h3b-0.5x`)
(`power_dsr_h5_e55.txt` (C)). H5's rows join it as they complete and move it. The fallback of H3 §8 (never a PASS) is
retained in the evaluation rules and cannot be reached while those rows exist.

**Kill experiments and their levels (plan J; H3's nine kept, E3 read as H1 does, as for H4).** Where J states a looser
kill level than the acceptance threshold, both are recorded and both hold.

| Kill | Rule | Level |
|---|---|---|
| E0 harness sanity | (a) the **family's own** `btc_buy_hold` row's net PnL within 0.01 % of a hand calculation from the kline closes and the funding rows (no row is adopted, so H3's hand check is not cited; spent with the baselines, so a kill of both variants before them does not reach it); (b) the funding received and paid of the **decision runs** tie to Σ rate × notional-at-the-mark per settlement on BTCUSDT, ETHUSDT and the alt with the most in-position settlements, two settlements per symbol recomputed by hand from the raw funding file and the mark close; (c) the price / funding / fee reconstruction ties to `metrics.json` to the cent. Spends no trial of its own. Burn-in: (a) gap 0.0 of capital on `e55-campaign-base-btc_buy_hold-1x`; (b)'s identity and (c) on every run of section 12 (0 mismatches over 24,582 settlements for H5a and 14,720 for H5b on twelve months) | — |
| E1 | T4 restated | < 100 full-book days or < 500 closed symbol-trades |
| E2 cost domination (**first after the decision runs**) | net Sharpe ≤ 0; or gross − net Sharpe > 0.5 (gross = fees and recorded slippage added back, funding kept); or expectancy as a ratio of sums below the 1× round-trip cost. Burn-in: gross − net 0.089 (H5a), 0.128 (H5b); ratio of sums 1.04 %, 1.85 % | `e2_gross_minus_net_sharpe_max 0.5`; `e2_expectancy_ratio_of_sums_min 0.0012` |
| **E3 under H1's reading** (`docs/HYPOTHESIS.md` §8; `cts/research/experiments.py::e3_funding_h1_reading`) | **(a)** funding paid consumes more than 50 % of the gross PnL; or **(b)** structurally on the paying side: net funding paid > 0 **and** paying at ≥ 50 % of the in-position settlements. **This reading cannot be loosened**, and H3's restatement does not apply: a trend book does not claim to collect carry. See below | `e3_funding_share_of_gross_pnl_max 0.5`; `e3_paying_settlement_share_min 0.5` |
| E4 | T6 | — |
| E5 regimes | positive in only one market regime and below −0.5 in another (H1); or positive in only one funding regime and below −0.5 in the other; or **net PnL positive in only one of the five calendar years** (section 4.3) | `e5_min_positive_calendar_years 2` |
| E6 plateau | plateau score < 0.6 or any cliff, on the burn-in grid (kill only; **already run, both variants fire**, section 2) and on the decision-window grid | `e6_plateau_score_min 0.6` |
| E7 | T1, T2, T10, T11 | — |
| **E8 concentration** (H3 §8) | precondition: net PnL > 0. Rank the per-symbol nets (price + funding − fees) in **descending algebraic order**; `top3 = Σ` of the three largest. Kill if **`top3 / net > 0.5`**, or if **`net − top3 ≤ 0`**. See below | `e8_top3_share_of_net_pnl_max 0.5`; `e8_net_pnl_without_top3_min 0.0` |
| **E9 delisting dependence** (H3 §8) | `contribution = Σ` of the forced-closed names' per-symbol nets, **signed**; `share = contribution / \|net\|`. Kill if **`share > 0.25`**, or if **`net − contribution ≤ 0`**. Burn-in +0.6 % / −0.06 % (section 7.6) | `e9_net_pnl_without_forced_closed_min 0.0`; `e9_forced_closed_share_of_net_max 0.25` |

**E3 for a trend book.** The proposal's reasoning: a trend book is long in rallies, when funding is most positive, and
short in sell-offs, when it is most negative, so it would pay carry on both sides by construction, and **the burn-in
must show how much. It shows this (`campaign_e55.txt` E3; twelve months at 1×):** H5a paid 1,926.51 USD and received
912.97, **net paid 1,013.53 USD, paying at 60.3 % of 24,582 in-position settlements**, against gross PnL 7,197.72 (paid
share 14.1 %, so rule (a) is far from firing); H5b paid 1,598.11 and received 718.10, **net paid 880.01 USD, paying at
66.7 % of 14,720**, gross 10,408.97 (8.5 %). **Rule (b) fires for both**, and E3 is the first kill of both on this
campaign. **The burn-in does not show it paying on both sides:** the long leg paid 1,491.36 USD net and the **short leg
received** 477.82 net for H5a (1,155.53 and 275.52 for H5b), since 2020's funding was mostly positive and a short
collects it. How the sides split in a window with a real bear is what the decision run would measure, and H4a's
whole-window record (paying at 47.1 %, net received, `docs/decisions/gate_c_h4.md` §3) is about a hedged book. E3
precedes E8 in the kill order, so **on this evidence E3 is at least as likely a first kill as E8**; nothing here says it
will be, since one year of 2020 funding is not the decision window's. The label "long-leg price, not carry" is the
expected description of this book (both variants carry it on the burn-in) and is uninformative, as for H4.

**E8 is a Sharpe test in disguise for a diversified book, which is why proposal §1 item 4 names it this family's likely
first kill.** E8 kills when the top three names' signed nets exceed 50 % of the book's net. H4a's book was not
concentrated in any portfolio sense (HHI 0.012, 81.5 effective names) yet three names were 67.1 % of its net, because
the net was small: +1,616 USD on 10,000 over 4.3 years, Sharpe 0.70, against per-name contributions of several hundred
USD each (`docs/decisions/gate_c_h4.md` §4); H3b, with +4,796 USD and Sharpe 1.84, passed. The ratio's denominator is
the net; its numerator is the dispersion of per-name outcomes, which no sane design can make small. **The level cannot
be loosened** (the gate refuses a family whose kill level is looser than H1's), so unless the net is large relative to
its best three names, in practice a Sharpe well above 1, the first decision run ends the variant at E8. On the
twelve-month burn-in E8 passes: BTC, ETH and ADA are **41.7 %** of H5a's net of 5,718.20 USD (2,384.25; 31.7 effective
names; 29 names positive, 24 negative; no one-sided name), BTC, ADA and WAVES **32.8 %** of H5b's 8,888.13 (2,910.94;
22.7 effective names; 33 and 20). These are nets of one year that ended in a rally, and they do not carry over.

**Registered diagnostics (computed outputs of the E-46 analytics, carried into the gate inputs' notes by the campaign
runner; interpretation pre-stated, never post hoc).** The analytics are H3's (`cts/analytics/h3.py::analyze_h3_run`),
applied to an H5 run unchanged except where this section says how a reading differs.

*T9 semantics.* **Unchanged from `docs/HYPOTHESIS_H3.md` §8 and its freeze decision (A3 / C1):** the bootstrap 95th
percentile of the maximum drawdown of resampled paths with no halt in the paths, under (a1) hourly USD PnL as a fraction
of the initial equity and (a2) hourly returns on equity compounded, **both below 25 %**; the observed drawdown of the
halted path is a diagnostic. Burn-in (twelve-month campaign; `gate_report_e55_burnin.json` `t9`): H5a (a1) **7.42 %**,
(a2) **6.95 %**, observed 3.55 % with 0 halts; H5b 5.62 % / 5.30 % / 2.87 %; blocks 24 and 168 within 1.6 points; not
drift-dependent.

*Per-leg and funding-versus-price decomposition.* Defined exactly as H3 §8; for a directional book "the long leg" is the
book's long positions on a bar, a different object from a designed leg. The sums tie to `metrics.json` to the cent on
every run of section 12.

*Concentration and one-sided names.* E8 is the kill; the diagnostics are H3's. **For H5 the one-sided names are never
read as "the long leg is a reversal of sold-off names"**, the label H3 §8 registered for a carry book
(`docs/HYPOTHESIS_H4.md` §8 gives the reason, and a trend book's long positions are recent winners by construction).
Burn-in: `one_sided` empty for both variants.

*Delisting sensitivity.* As H3 §8. *Other registered outputs.* The funding-regime labels per decision day (section 4.2)
and the per-year table (section 4.3); `capacity_limited`, the clipped notional and its share of the traded notional
(section 3.5); the net-drift and BTC-equivalent series with the number of decisions above their levels (**recorded, not
applied**, sections 7.3–7.4); the dust skips and their total (section 3.4); the band share of H5b (section 1.3); the
halts, resumes and stops; the ex-post β of the daily return to BTC and to the equal-weight universe.

### What these thresholds can and cannot detect on this window (power statement, a priori; `N` = 88 at the draft, > 100 at every gate evaluation that can end in anything but a kill)

The decision window has 37,944 hourly bars (4.33 years). The standard error of an annualised Sharpe on it is about
√(8,760 / 37,944) ≈ **0.48** (iid approximation). Before any H5 decision-window run, recomputed from
`cts/validation/dsr.py` with rule R2's realised `V` and H3b's decision-window moments (skew −0.13, kurtosis 15.8 as
`sample_moments` reports it; the normal case differs in the second decimal) —
`docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py`, `power_dsr_h5_e55.txt` (C); the proposal's §1 table is reproduced
exactly as the check:

| Criterion | Net annualised Sharpe the variant needs on the decision window (spread of the full-window Sharpes: sd 0.50 / **realised 0.63** / 1.00) |
|---|---|
| T1 (CI lower bound > 0) | above ≈ **0.94** |
| T2 at **N = 88** (no new trial; p < 0.05) | 2.03 / **2.35** / 3.28, a count no gate evaluation of H5 that survives the first kills ever sees |
| T2 at **N = 90** (a kill after the two decision runs; p < 0.05) | 2.04 / **2.36** / 3.29, the same remark |
| T2 at **N = 100** (p < 0.05) | 2.06 / **2.38** / 3.32 |
| T2 at **N = 101** (the first count above 100; **p < 0.01**) | 2.39 / **2.71** / 3.66 |
| T2 at **N = 123** (one variant, 35 trials; p < 0.01) | 2.42 / **2.75** / 3.73 |
| T2 at **N = 126** (two variants, one grid; p < 0.01) | 2.43 / **2.76** / 3.73 |
| T2 at **N = 128** (88 + the maximum of section 9; p < 0.01) | 2.43 / **2.76** / 3.74 |
| T11 (MinBTL ≤ 37,944 h) | above ≈ **1.19** at N = 88, 1.22 at 101, 1.25 at 123 and 126, 1.26 at 128 |
| no deflation at all (PSR against 0) | above 0.79 |

The expected maximum Sharpe of `N` unskilled trials at the realised spread is 1.56 at N = 88 and 1.64 at N = 128; H3b's
1.84, the best decision-window result the program has produced, failed T2 at N = 87. **T2 is at 0.01 for every non-kill
outcome, and a PASS needs a net Sharpe of about 2.4 to 2.75 on 4.3 years**, unless H5's own trials disperse less than
the earlier rows (they move `V`). A true Sharpe between 0.94 and that requirement passes T1 and, above ≈ 1.2, T11, and
fails T2 with high probability: **the INCONCLUSIVE band of section 11, 0.94 to about 2.7**, which in four families one
variant has been inside (H3b) and none above. Before T2 can matter a variant must pass **E3** and **E8**, which for this
family are the tests that matter first: E8 is in practice a requirement that the net be large against three names, hence
a Sharpe well above 1 (above), and E3 kills a book that pays funding at half its settlements, which both variants do on
the burn-in. The burn-in's point estimates (1.12 and 1.78 on twelve months, standard error ≈ 1.0; 1.30 and 1.88 on six,
≈ 1.4; E7's T2 p = 0.67 and 0.41 at N = 88, `campaign_e55.txt`) are not evidence about any of these.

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
    status: moot_closed_before_the_freeze_2026-11-07
    accepted_2026-11-06: {spend_validation_reading_trials_on_a_fifth_family: proposal_7_1, family: proposal_7_2_time_series_momentum_per_symbol, budget_shape: proposal_7_3_two_variants, research_scale_and_envelope: proposal_7_4_100000_h5_yaml, baselines: three_at_the_h5_scale_no_adoption}
    pending: {inconclusive_unlock: proposal_7_6_option_a, primary_configuration_principle: proposal_7_7}
  warmup_bars: {decision_window_runs: 8760, calibration_runs: 2400}
```

---

## 9. Enumerated trial budget and campaign order

> **Decided by the user on 2026-11-06 (proposal §7 item 3 and the baseline decision of the same day; recorded on
> `docs/decisions/h5_freeze.md` A2, A3):** two variants, three baselines at the H5 scale at 1× and the three cost
> re-runs, one decision-window grid and at most two inverted runs: **40 trials at most**, `N` ≤ 128. What the burn-in
> grid found is below and goes to the sheet; this draft does not act on it.

**Validation-reading trials (every decision-window run; counted in `N` under R1 and against the H5 ceiling; section 8.1
`trial_budget`):**

| Item | Count | Spent when |
|---|---:|---|
| H5a and H5b at the primary configuration, 1× | 2 | first; **E0 (b, c), E2, E1, E3, E8 and E9 are evaluated on these two runs before anything else is spent** |
| Baselines at the H5 scale (section 5): `btc_buy_hold`, `market_vol_targeted`, `naive_tsm`, 1× | 3 | only if at least one variant survives E2, E1, E3, E8, E9 |
| Their cost re-runs at 0.5×, 2×, 3× | 9 | with the baselines |
| The decision runs' cost re-runs at 0.5×, 2×, 3× | 6 | with the baselines (`cost_sensitivity_reruns_max 15`: 6 + 9) |
| **Planned total without a grid** | **20** | `N` at the gate: 88 + 20 = **108** > 100 → T2 at 0.01 already |
| Decision-window grid, 18 points, for the first variant that passes E1–E5, E8, E9 (section 2) | ≤ 18 | only after those kills; `N` = 126 |
| Inverted-signal runs (T10) | ≤ 2 | for a variant that reached E7 alive (`inverted_signal_max 2`) |
| **Planned total with one grid** | **38** | `N` = 126 |
| **Maximum** | **40** | `N` = 128 (`grid_decision_window_variants_max 1`; `grid_total 36` in section 8.1 records the burn-in grid, train-only, of which this budget spends none) |
| **One variant only** (if the sheet's A2 names one) | **35** | 1 + 3 + 12 + 18 + 1; `N` = 123 (`one_variant_maximum`) |
| **Hard ceiling for H5, all purposes included** | **60** | the registry refuses the 61st validation-reading H5 trial (`trial_budget.ceiling`; `cts/validation/hypothesis_doc.py::trial_ceiling_for`, which binds from the first run, draft or not); the 20 of slack are for crashed runs and retries, which count |

**Where `N` stands and why T2 is at 0.01.** `count_all()` is **88** on a fresh registry today (H1's 39, H3's 48, H4's 1;
`config/registered_trials_*.json`, `tests/test_h5_preregistration.py`). A kill of both variants at E2, E1, E3, E8 or E9
costs **2** trials and leaves `N` = 90, and T2 is never read. Any outcome that gets past those kills spends the
baselines and the re-runs and stands at 108 before the grid, so **T2 is at p < 0.01 at every gate evaluation of H5 that
can end in anything but a kill**; proposal §1 item 1 says why staying at or below 100 is not a design option. The spend
of a later family starts from whatever this leaves.

**What the burn-in grid found (section 2, section 12.2).** **H5a fires E6** (plateau score 0.598, six cliffs, the
largest 88.3 % of the grid maximum) and **H5b fires E6** (plateau score 0.703, six cliffs, the largest 65.6 %), every
cliff on the step between the 7-day and the 14-day lookback. Under section 2's rule a cliff on the burn-in grid kills a
variant before any decision-window trial is spent on it. **This draft records the fact and decides nothing:** the budget
table above stands as the user's decision of 2026-11-06 until the sheet's A2 is answered, as H4b's precedent requires
(`docs/decisions/h4_freeze.md` A2).

**Train-only trials (registered, `reads_validation = 0`, not counted in `N` or against the ceiling):** the two E-54
smoke runs (`e54-tsm_vol_scaled-smoke`, `e54-tsm_vol_scaled_banded-smoke`), the nine calibration runs of section 12.1
and the 58 trials of the burn-in campaign of section 12.2 (the 36 burn-in grid points among them), every one of them
imported at the freeze (`config/registered_trials_h5_dev.json`; section 13), and any further `H5-dev` development run,
which is in the registry before it starts, like any trial, and ends no later than 2021-01-31T23:59:59.999Z.

**Campaign order (binding; section 8.1 `campaign_order`, H3's and H4's; a run spent out of order is a protocol violation
recorded in the errata and still counted):** E0 (b, c) on the decision runs → the two decision runs → E2 → E1 → E3 → E8
→ E9 → the three baselines and every cost re-run, with E0 (a), the hand check on the family's own `btc_buy_hold` row →
E4 (T6) → E5 (regimes, years) → the burn-in grid (E6 kill only; already run, section 12.2) → the decision-window grid of
one variant → E6 / T7 → the inverted run (T10) → E7 (T1, T2, T11) → the gate (`scripts/acceptance_gate.py --hypothesis
docs/HYPOTHESIS_H5.md --hypothesis-id H5`). The runner executes this order from the document
(`scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H5`, `--dry-run` first; no `--adopt`;
`docs/BACKTEST_PROTOCOL.md` §7), from a clean checkout of the tagged commit, in its own process session, against the
program registry of the main checkout, with the 4 GiB free-disk pause rule and the audit-log compression of the earlier
campaigns (`docs/decisions/gate_c_h3.md` §6, `docs/decisions/gate_c_h4.md` §6). A full-window run of 237 symbols took 37
to 106 minutes on this machine and wrote about 0.6 GB: the two decision runs are 2 to 4 hours of compute before the
first kill, and the 40 runs at most are about 30 to 45 hours (proposal §4). What INCONCLUSIVE means and unlocks is
section 11.

---

## 10. What is deliberately *not* decided here

The base fee level (configuration, 0.04 % taker, verified against the exchange before the gate, as H1 §10; a correction
re-runs the family and never changes a ratio of section 8); real capital and the user's risk tolerance (plan L.15;
100,000 USD and 25 % are research settings, section 3.3: a scale at which the book is executable, not an allocation);
any change to the signal, the per-name volatility, the band, the universe rule, the volatility target, the regime
definitions, the baselines or the envelope (each a new family); a no-trade rule with hysteresis (the burn-in's turnover
fact about the plain band is recorded in section 1.3 and acted on by nobody here); a weekly decision day or a 28-1
signal (the alternatives proposal §7 item 7 names; the sheet's A5 and A7 take the principle, not a tuning); betting
against volatility, positioning data and every derivative of H3 or H4 (proposal §2); whether any family follows H5; the
literature review that section 0's prior declines to assert; impact beyond the 2 bp allowance (plan L-18); whether this
envelope is right for real capital (H.4 after a PASS recalibrates from the accepted curve); the paper path of section
11, built only if the outcome that needs it occurs.

---

## 11. Interpretation of outcomes

Three outcomes are possible for each variant, decided by `scripts/acceptance_gate.py` with this document and recorded in
`docs/decisions/gate_c_h5.md`:

- **PASS** — every criterion required at Gate C passes (T1, T2, T4–T11; T7 from the decision-window grid; T8 on both
  regime families; T3 not applicable on the defaults path) and no kill of section 8 fired. Gate C is passed for H5;
  Stage 5 is unlocked for the passing configuration; the test split is opened once under section 6. A PASS carries the
  labels of the registered diagnostics (section 8; "delisting-dependent" is impossible, E9 would have killed).
- **INCONCLUSIVE** — T4, T5, T6, T7, T8, T9 and T10 pass, every kill of section 8 is passed (E8 and E9 included), the
  net Sharpe is positive, but at least one of the power-limited criteria T1, T2, T11 fails. This is a valid
  negative-by-power result: the window cannot establish the edge at the pre-registered confidence — and section 8's
  power statement says it is the realistic positive outcome of this family (T2 at 0.01 needs about 2.4 to 2.75). Nothing
  in sections 1–10 is revisited. What it unlocks is the block below.
- **FAIL** — any other outcome (a kill at E1–E9, including E6 on the burn-in grid, or T4–T10 failing). The variant is
  closed, and the family when both variants are.

**Between the two variants.** Each variant is judged on its own; the grid and the inverted run are spent on the first
that passes E1–E5, E8, E9 in the plan's order, never on the better of the two by a reading. If both are INCONCLUSIVE,
the block below says which is carried; if one passes, the test split is opened for that one under section 6.

As in H1 §11, H3 §11 and H4 §11, if H5 fails and a baseline *under this envelope* passes the same gates on the decision
window, that baseline becomes the primary candidate and inherits the protocol. Unlike H4, whose adopted baselines had
already been evaluated against H3's gate, H5's three baselines are new trials at a new scale. Stop expanding the family
search once two mechanistically different strategies pass acceptance.

> **DECISION PENDING: user — recommended: Option A carried over from `docs/HYPOTHESIS_H4.md` §11 and
> `docs/HYPOTHESIS_H3.md` §11 as the user decided it twice (2026-10-28, `docs/decisions/h3_freeze.md` A2; 2026-11-04,
> `docs/decisions/h4_freeze.md` A4); item 6 of proposal §7, confirmed on `docs/decisions/h5_freeze.md` A4 before the
> freeze.** An INCONCLUSIVE outcome **with T1 passing** (bootstrap CI above zero on 4.3 years) unlocks **paper trading
> at the research scale** of the INCONCLUSIVE variant with the higher decision-window DSR, as a pre-registered way to
> accumulate genuinely out-of-sample evidence: the same harness in paper mode on live data at 100,000 USD notional, the
> frozen configuration, envelope and costs, every fill and settlement recorded as a trial of purpose `paper`, for a
> pre-registered minimum of **12 months** before any reading; the test split stays locked (the paper period is after
> it); **no live path** (the three live-disable points stay). Its pre-registered reading: after the 12 months, net
> Sharpe of the paper period > 0 and its tracking error against the backtest replay of the same period (same data, same
> code) within 2 bp per day of equity on average; a pass makes the paper period the family's confirmation evidence in
> place of the test split, which stays locked; a fail closes the family. The paper period is one trial of the family for
> the registry and does not read the validation split. The paper path (plan E-28, carrying the E-45 sources
> `risk_flatten`, `risk_reduce` and `delisting_window` exactly as the backtest does; the drift trims and the beta
> scale-downs do not arise, H5's books being unhedged) is built only if that outcome occurs; no live path exists. Why A
> for H5 in particular (proposal §7 item 6): it is the only path on which the family's most likely good outcome produces
> evidence.
>
> *Option B (H1 §11 / H2 §11: INCONCLUSIVE closes the family) is the alternative the sheet names; whichever the user
> chooses replaces this block at the freeze (E-56), and section 8.1 `decisions_pending_user` records it.*

---

## 12. Calibration record (burn-in only; written before the freeze; part of the frozen text)

All runs were made by the E-55 session (2026-11-06 → 2026-11-07 UTC) in the worktree
`.claude/worktrees/e55-h5-document-ebff66` (branch `claude/e55-h5-document-ebff66` on `main` `30b5355`), from a clean
detached checkout of **`903440e`** (`git_sha 903440ef…` in every row, clean tree); `git diff 903440e -- cts scripts
config` is empty through this text. Python 3.13 (the main checkout's `.venv`), this Mac. Data: the shared research
store, read only, the 237-symbol union of `config/universe_screen.json`; data-manifest hash **`ff40aa4b…`** on the
calibration window, **`e55175ae…`** on the campaign's. Calibration window **2020-07-01 00:00:00.000 → 2020-12-31
23:59:59.999 UTC** ("2020H2", 4,416 closes, 184 decision days; split label `train`, `reads_validation = 0`), warm-up
**2,400 bars**; the campaign on the section 8.1 window **2020-02-01 → 2021-01-31** (8,784 hours, 366 decision days),
warm-up 2,400, of which the data holds 31 days before the window (the store starts in 2020-01): the first universe forms
in March 2020, the first warm decision is 2020-03-31, and the universe stands at 30 from 2020-08-29. Execution
**`config/execution/h5_research.yaml`** (100,000 USD; `bae6186d…` at 1×, `0ddc581a…` at 2×; the campaign's 0.5× and 3×
files at theirs). Risk **`config/risk/h5.yaml`** (`e6e5d76f…`) for every run. Strategy hashes: `tsm_vol_scaled`
`8e14c198…`, `tsm_vol_scaled_banded` `01a8e892…`, `naive_tsm` `27dffe26…` (`tests/test_h5_configs.py`),
`market_vol_targeted` `4610b700…`, `btc_buy_hold` `6b813c81…` (H3's and H4's), the two sensitivity variants `381afa75…`
(σ 3 %) and `45cdb830…` (σ 8 %) under `docs/HYPOTHESIS_H5_calibration/configs/`. Registry: the worktree's
`state/trials.db`, bootstrapped at **88** validation-reading rows, plus the 67 `H5-dev` rows (`purpose = calibration`
for the nine; `research`, `baseline`, `cost_sensitivity`, `plateau`, `inverted_signal` for the 58), exported to
`docs/HYPOTHESIS_H5_calibration/registry_rows_e55.json` (E-45's stripping convention); `count_all()` stayed 88. Every
number in this section is in `outputs_e55.txt` (produced by `summary_table.py` from the run directories),
`campaign_e55.txt` (the runner's stdout, its `summary.md`, `scripts/acceptance_gate.py` on the burn-in gate inputs and
`campaign_digest.py`'s values behind the kills), `gate_report_e55_burnin.json`, `funding_regime_e55.txt` and
`power_dsr_h5_e55.txt`; the calibration runs were made by `run_calibration.sh` and the campaign by `run_campaign.sh`
(the captured CLI output and `/usr/bin/time -l` of each calibration run are under `runs/`: 44 to 131 s of CPU, peak
memory 174 to 282 MB; the campaign took 10,315 s of wall-clock for 8,654 s of CPU at 541 MB maximum resident set, 0
swaps). The run directories (`artifacts/runs/e55-*`, 6.6 GB) and the experiment outputs stay in the E-55 worktree and
are not committed. **No run read a bar after 2021-01-31T23:59:59.999Z.**

**Operational record (disclosed).** The Mac slept during two calibration runs: `market_vol_targeted` shows 10,972 s of
wall-clock for 126 s of CPU and `btc_buy_hold` 3,392 s for 44 s (`runs/*.time`). No simulated quantity depends on
wall-clock (the harness has no wall-clock dependence, `docs/decisions/gate_c_h3.md` §6 item 3).

### 12.1 The nine runs (`summary_table.py`)

| trial id (`e55-calibration-…`) | strategy / costs | net return | Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | `f` mean · σ̂ mean · gross mean / max | skipped · refused · halts | band share | BTC-equivalent > 10 % (decisions) |
|---|---|---:|---:|---:|---|---|---|---|---:|---:|
| `tsm_vol_scaled-burnin-2020H2-1x` (**primary**) | H5a / 1× | +3.81 % | 1.30 | 3.55 % | 4,081 · 612 · 1 | 660 / 1,351 · 237 | 0.112 · 0.514 · 0.108 / 0.231 | 1,296 · 474 · 0 | — | 38 |
| `tsm_vol_scaled-burnin-2020H2-2x` | H5a / 2× | +3.46 % | 1.18 | 3.66 % | 4,081 · 612 · 1 | 659 / 1,349 · 474 | 0.112 · 0.514 · 0.108 / 0.231 | 1,297 · 473 · 0 | — | 38 |
| `tsm_vol_scaled-burnin-2020H2-sigma03` (sensitivity) | H5a σ 3 % / 1× | +2.27 % | 1.28 | 2.15 % | 3,332 · 612 · 1 | 396 / 806 · 143 | 0.067 · 0.514 · 0.066 / 0.138 | 1,889 · 630 · 0 | — | 10 |
| `tsm_vol_scaled-burnin-2020H2-sigma08` (sensitivity) | H5a σ 8 % / 1× | +6.13 % | 1.31 | 5.64 % | 4,678 · 612 · 1 | 1,052 / 2,175 · 370 | 0.179 · 0.514 · 0.169 / 0.373 | 890 · 283 · 0 | — | 74 |
| `tsm_vol_scaled_banded-burnin-2020H2-1x` (**primary**) | H5b / 1× | +5.39 % | 1.88 | 2.88 % | 3,301 · 517 · 1 | 542 / 1,075 · 303 | 0.087 · 0.623 · 0.082 / 0.149 | 263 · 111 · 0 | 39.7 % | 37 |
| `tsm_vol_scaled_banded-burnin-2020H2-2x` | H5b / 2× | +4.93 % | 1.73 | 3.05 % | 3,301 · 517 · 1 | 541 / 1,073 · 604 | 0.087 · 0.623 · 0.082 / 0.149 | 263 · 111 · 0 | 39.7 % | 37 |
| `naive_tsm-burnin-2020H2-1x` | twin / 1× | +3.29 % | 1.13 | 3.61 % | 4,013 · 612 · 1 | 633 / 1,304 · 204 | 0.100 · 0.561 · 0.098 / 0.188 | 1,399 · 439 · 0 | — | 38 |
| `market_vol_targeted-burnin-2020H2-1x` | passive / 1× | +5.94 % | 2.03 | 3.19 % | 2,551 · 43 · 1 | 272 / 1,173 · 33 | 0.070 · 0.775 · 0.070 / 0.132 | 2,118 · 614 · 0 | — | 44 |
| `btc_buy_hold-burnin-2020H2-1x` | BTC / 1× | +11.56 % | 4.06 | 1.89 % | 14 · 0 · 0 | 28 / 1,018 · 6 | 0.100 · — · 0.088 / 0.149 | 0 · 0 · 0 | — | 0 |

(`refused` = risk-engine rejections, section 7.2. Turnover per day of the initial equity: 3.23 %, 3.22 %, 1.95 %, 5.03
%, 4.11 %, 4.11 %, 2.77 %, 0.45 %, 0.09 %.) **These equity curves are not evidence of anything**: six months, a train
window, with the standard error of an annualised Sharpe at about 1.4; they are recorded because the registry records
every run and because the mechanics are what this document had to measure.

### 12.2 What the primary runs show (`cts/analytics/h3.py`; the burn-in mechanics cited in sections 1–8)

| quantity (twelve-month campaign at 1× unless stated; `campaign_e55.txt`, `outputs_e55.txt`, `gate_report_e55_burnin.json`) | H5a `tsm_vol_scaled` | H5b `tsm_vol_scaled_banded` |
|---|---|---|
| net return · Sharpe net / gross · Lo Sharpe · max DD | +5.72 % · 1.120 / 1.209 · 1.572 · 3.55 % | +8.89 % · 1.783 / 1.911 · 2.566 · 2.87 % |
| `f` over the warm decisions · gross mean / max · σ̂ mean | 0.0975 · 0.0791 / 0.2311 · 0.633 | 0.0768 · 0.0592 / 0.1488 · 0.726 |
| per-name target USD, median · BTC median · ETH median (section 3.3) | 300.32 · 559.45 · 343.99 | 398.79 · 664.04 · 509.24 |
| dust skips (share) · refused < 10 USD (share) · dust USD | 2,301 (25.3 %) · 692 (8 %) · 15,149 | 470 (8.2 %) · 113 (2 %) · 3,511 |
| participation clips · rejected USD · share of traded (section 3.5) | 576 · 127,609 · 16.3 % | 782 · 241,956 · 22.4 % |
| turnover per day · book-turns per year · fees + slippage USD | 2.14 % · 7.82 · 313.86 + 152.14 | 2.94 % · 10.75 · 431.10 + 209.73 |
| band share of the signalled name-decisions | — | 38.9 % |
| names long / short mean · net of the unit-gross weights, mean | 14.75 / 8.34 · +0.199 | 9.92 / 4.19 · +0.297 |
| decisions with no short · no long, of 337 with a book | 58 · 32 | 138 · 43 |
| E0 (b, c): tie-out · identity mismatches · settlements | ties · 0 · 24,582 | ties · 0 · 14,720 |
| by leg: long net (price; funding received / paid) | +10,917.11 (+12,576.17; 298.03 / 1,789.39) | +11,128.03 (+12,557.98; 377.55 / 1,533.08) |
| by leg: short net (price; funding received / paid) | −5,198.91 (−5,530.59; 614.94 / 137.12) | −2,239.90 (−2,358.74; 340.55 / 65.03) |
| funding received / paid · net paid (share of gross) | 912.97 / 1,926.51 · 1,013.53 (14.1 %) | 718.10 / 1,598.11 · 880.01 (8.5 %) |
| **E3's paying share of the in-position settlements; E3** | **60.3 %** of 24,582; **fires, rule (b)** | **66.7 %** of 14,720; **fires, rule (b)** |
| **E8: top three · share of net · net without them; effective names** | BTC, ETH, ADA · **41.7 %** · 3,333.95; 31.7; **passes** | BTC, ADA, WAVES · **32.8 %** · 5,977.19; 22.7; **passes** |
| E9: forced close · contribution (share of \|net\|) | `LENDUSDT` · +33.29 (+0.6 %); passes | `LENDUSDT` · −5.45 (−0.06 %); passes |
| E1 / T4: full-book days (the rule alone) of 366 · closed symbol-trades · fills | 156 (337) · 862 · 6,009; passes | 156 (337) · 795 · 5,079; passes |
| E2: gross − net · expectancy, ratio of sums | 0.089 · 1.04 %; passes | 0.128 · 1.85 %; passes |
| E4 / T6: Sharpe vs `market_vol_targeted` 2.093, `naive_tsm` 1.033; CI vs the twin; diagnostic CI vs the passive | **below the passive**, above the twin; [−0.232, 0.409]; [−2.909, 0.935]; **fires** | **below the passive**, above the twin; [0.118, 1.438]; [−2.112, 1.349]; **fires** |
| E5 and T8: market regimes (75.7 % labelled) | BEAR_HIGH_VOL 11.67, BEAR_LOW_VOL 21.48 (0.4 % of the bars), BULL_HIGH_VOL 4.84, BULL_LOW_VOL −2.15, SIDEWAYS 0.11 | 13.45, 18.81, 7.19, −1.87, 0.46 |
| E5 and T8: funding regimes (75 HIGH, 12 LOW, 279 UNKNOWN decisions) · E5 | HIGH 2.49, LOW −4.88; **fires** on the funding rule | HIGH 3.91, LOW −1.33; **fires** on the funding rule |
| calendar "years" 2020 / 2021 (January) | +4,185 / +1,533 USD | +6,004 / +2,884 USD |
| T1 (CI) · T2 p at `N` = 88 · T11 MinBTL | [−0.641, 2.958] · 0.667 · 43,147 h | [0.024, 3.653] · 0.413 · 17,018 h |
| T5: 0.5× · 1× · 2× · 3× Sharpe | 1.165 · 1.120 · 1.031 · 0.942; passes | 1.847 · 1.783 · 1.655 · 1.528; passes |
| T9: (a1) · (a2) · observed; halts | 7.42 % · 6.95 % · 3.55 %; 0 | 5.62 % · 5.30 % · 2.87 %; 0 |
| T10: inverted Sharpe (CI) | −1.285 ([−3.129, 0.492]); passes | −2.041 ([−3.917, −0.275]); passes |
| ex-post daily β to BTC (R²) · to the universe (R²) | +0.020 (0.114) · +0.019 (0.132) | +0.022 (0.157) · +0.022 (0.212) |
| **E6 on the burn-in grid (below)** | plateau **0.598**, six cliffs, largest **88.3 %** of the maximum; **fires** | plateau 0.703, six cliffs, largest **65.6 %** of the maximum; **fires** |

The three baselines on the same window, 1× Sharpe (0.5× / 2× / 3×), `registry_rows_e55.json`: `market_vol_targeted`
**2.093** (2.099 / 2.080 / 2.067), +10.64 %, 3.18 %, `f` 0.0647 over warm decisions, 3,414 dust skips of 8,292 (41.2 %),
58 closed symbol-trades; `naive_tsm` **1.033** (1.072 / 0.955 / 0.877), +5.23 %, 3.61 %, 2,456 of 9,094 (27.0 %), 862;
`btc_buy_hold` **1.407** (1.410 / 1.403 / 1.398), +11.12 %, 6.66 %, 31 fills, 2 closed trades, 2 risk flattens, 26
risk-reduce decisions, E0 (a) gap 0.0 of capital (final equity 111,115.33 USD, 1,004 funding events). A long book in a
year that ended in a rally has done what a long book does; **nothing here compares a variant with a benchmark on the
decision window**.

**The burn-in grid** (net Sharpe at the 18 points `lookback / top_n / volatility lookback`, twelve months,
`campaign_e55.txt` E6; band and basket estimator fixed):

| H5a `tsm_vol_scaled` | 20 / 30 | 20 / 60 | 30 / 30 | 30 / 60 | 40 / 30 | 40 / 60 |
|---|---:|---:|---:|---:|---:|---:|
| 7 days | 0.194 | 0.226 | 0.312 | 0.343 | 0.272 | 0.322 |
| 14 days | 1.778 | **1.935** (maximum) | 1.712 | 1.784 | 1.703 | 1.762 |
| 28 days | 1.567 | 1.723 | 1.307 | 1.480 | 1.136 | 1.275 |

| H5b `tsm_vol_scaled_banded` | 20 / 30 | 20 / 60 | 30 / 30 | 30 / 60 | 40 / 30 | 40 / 60 |
|---|---:|---:|---:|---:|---:|---:|
| 7 days | 0.538 | 0.493 | 0.855 | 0.743 | 0.889 | 0.893 |
| 14 days | 1.598 | 1.875 | 2.054 | 2.194 | 1.958 | 2.134 |
| 28 days | **2.213** (maximum) | 2.150 | 1.997 | 2.021 | 1.666 | 1.734 |

**E6 fires for both variants, and the six cliffs of each are the six steps of the first axis between 7 and 14 days:**
for H5a 81.9 %, 88.3 %, 72.3 %, 74.5 %, 74.0 %, 74.5 % of the maximum 1.935, plateau score 0.598 below E6's 0.6; for H5b
47.9 %, 62.5 %, 54.2 %, 65.6 %, 48.3 %, 56.1 % of the maximum 2.213, plateau score 0.703. On the other steps nothing
exceeds 30 %: between 14 and 28 days the largest is 29.3 % (H5a, (14, 40, 30) → (28, 40, 30)) and 27.8 % (H5b, (14, 20,
30) → (28, 20, 30)); along `top_n` and the volatility lookback 13.5 % and 20.6 %. The primary (21, 30, 30) is at no
point of either table. Three facts bear on the reading and are stated, not used: **the rule is relative to the grid's
maximum**, so at a maximum near 2 the 30 % line is 0.6 of Sharpe, against a standard error of about 1.0 on twelve
months, and the 7-day lookback's Sharpes are near 0.3 and 0.7 on a window where the 14- and 28-day ones are near 1.7 and
2.0; **the cliffs are on the axis's far end from the primary**, and H4b's cliff, which killed it, was on the 14 → 28
step, across the primary; and **section 2's rule makes no distinction** by axis, by distance from the primary or by how
much of the maximum: "a cliff there kills the variant". Under the rule as written, as H4b's precedent read it
(`docs/decisions/h4_freeze.md` A2), **both variants are killed on the burn-in before any decision-window trial, and H5
spends nothing, leaving `N` at 88.** That is the sheet's A2 to decide, with the alternatives named there; nothing in
this document has acted on it.

**The other kills of the burn-in campaign, as mechanics (`campaign_e55.txt`; the runner with `--spend-after-early-kill
--grid always --inverted always`, so that every stage ran although both variants were killed; only E6 is pre-registered
to act on the burn-in).** First kill of both variants: **E3** (rule (b)). Both also fire **E4** (below
`market_vol_targeted`; for H5a the CI against the twin includes 0, for H5b it excludes it), **E5** (the funding rule, on
12 `LOW_FUNDING` decisions) and **E7** (T2 for both, T11 for both, T1 for H5a). E0, E1, E2, E8 and E9 pass for both. T4,
T5, T9 and T10 pass; T7 fails for both, T8 for both (market-regime rule). The gate on these train-only inputs prints
FAIL for both (`gate_report_e55_burnin.json`), as any gate on a twelve-month burn-in with `N` = 88 would. Two cosmetic
wordings inherited from H1's functions appear in the machine output as they did for H3 and H4 (`docs/HYPOTHESIS_H4.md`
§12.2): E6's title "27-point grid" (the grid has 18 points) and E4's "vs donchian" (the comparator is `naive_tsm`).
Neither changes a value.

### 12.3 The envelope pre-flight (section 7; every run under the complete `config/risk/h5.yaml`)

There is no reference under a development file to compare with: every run of 12.1 and 12.2 ran under the complete
`h5.yaml`, so the pre-flight is the record itself, and this subsection counts every action of a 7.1–7.6 limit on the
primary runs, **each limit exercised or recorded as not fired** (`outputs_e55.txt` (B), (D);
`gate_report_e55_burnin.json`, `envelope`):

| limit | H5a 1× (six months) | H5b 1× (six months) | twelve-month campaign (H5a / H5b) | status |
|---|---|---|---|---|
| 7.1 halts · resumes · stops · daily-loss flattens | 0 · 0 · 0 · 0 | 0 · 0 · 0 · 0 | 0 / 0 everywhere | **not fired** on any H5 strategy run, σ 8 % included; `btc_buy_hold` 2 risk flattens on twelve months, the rule exercised there |
| 7.2 per-asset or order reductions · leverage reductions | 0 · 0 | 0 · 0 | 0 / 0 | **not fired** on the books; `btc_buy_hold` 13 and 26 risk-reduce decisions |
| 7.2 funding-cap refusals · abnormal-volatility refusals · minimum-order refusals | 8 · 21 · 420 | 3 · 18 · 72 | 9 · 35 · 692 / 5 · 39 · 113 | **exercised** |
| 7.3 net-drift breaches · trims | recorded 0 · not applied | recorded 0 · not applied | drift max 7.9 % / 7.5 % of equity, recorded | **not applied by design** (`hedged_book = False`); σ 8 % 5 recorded breaches, 14.2 % |
| 7.4 BTC-equivalent above 10 % · scale-downs | recorded **38** · not applied (max 27.9 %) | recorded **37** · not applied (17.9 %) | 41 / 36 (27.9 % / 18.0 %) | **not applied by design**, recorded |
| 7.5 liquidity reductions · refusals | 0 · 0 | 0 · 0 | 0 / 0 | **not fired** on the books |
| 7.6 delisting-window entries · reduce-only closes · forced closes | 0 · 0 · 1 (`LENDUSDT`) | 0 · 0 · 1 | 0 · 0 · 1 each; contribution +0.6 % / −0.06 % of \|net\| | forced close **exercised**, delisting window **not fired** (the same timing H3 §12.3 found) |
| fill model: participation-cap clips | 345 (14.4 % of traded) | 366 (14.3 %) | 576 (16.3 %) / 782 (22.4 %) | **exercised**: binding on 2020's thin names |

The exchange step sizes were not measured for H5 (H3's −22.71 USD at 10,000 USD on its burn-in run is the reference;
decision-window runs pass the flag, section 3.3).

### 12.4 The a-priori numbers (`N` = 88; `docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py`)

Section 3.2 (the σ_target bounds carried over), 3.3 (the scale arithmetic at the measured factors) and the power
statement of section 8 are the script's (A), (B), (C) at `N` = 88 / 90 / 100 / 101 / 108 / 123 / 126 / 128, captured in
`power_dsr_h5_e55.txt`; the proposal's copy of the script stays in `docs/decisions/h5_proposal_evidence/` as its
evidence, and the proposal's §1 table is reproduced exactly at its own counts. The Monte Carlo of the drawdown factors
uses 20,000 daily-step paths with seed 20261017 and reproduces H3's and H4's factors; the DSR requirements use
`cts/validation/dsr.py` with H3b's decision-window moments read from `docs/decisions/gate_c_h3_evidence/E7.json` and a
normal, and differ by at most 0.01 between the two; rule R2's realised `V` is computed from the committed row files (47
rows, sd 0.627). The script reads no run and no market data; its factors `f` are copied from `outputs_e55.txt` (A).

### 12.5 Facts found during calibration (recorded for the freeze)

1. **E6 fires on the burn-in grid for both variants** (section 2, 12.2), on the 7 → 14-day step alone: read as written,
   section 2's rule kills both before any decision-window trial and the family spends nothing (`N` stays 88). The
   sheet's A2.
2. **E3's rule (b) fires for both variants on the twelve months** (paying at 60.3 % and 66.7 %), first in the kill
   order; the long leg pays and the short leg receives, which is not the "both sides" of the proposal's reasoning
   (section 8). E3 is not pre-registered to act on the burn-in; it is a fact for A8.
3. **E8 passes on the burn-in** (41.7 %, 32.8 %), unlike H4's 73.9 % and 75.5 %; proposal §1 item 4 still governs the
   decision window.
4. **The plain band raises turnover on a smaller book**: 2.94 % against 2.14 % a day, 10.75 against 7.82 book-turns,
   with 38.9 % of the signalled name-decisions banded; H3b's and H4b's rank buffers cut turnover. Implemented as
   pre-registered; the sheet's A7.
5. **The `all_signalled` rule alone has no bite** (184 of 184; 337 of 366), so T4's count adds the universe at `top_n`
   and a warm estimator (125 of 184; 156 of 366); T4 is unlikely to bind (section 1.5; A6).
6. **The scale works and capacity binds**: median name 327 / 300 USD (H5a), BTC and ETH never below their minimums, dust
   22–25 % (H5a) and 7–8 % (H5b); the participation cap rejects 14–22 % of the traded notional on the burn-in; the
   liquidity cap never acts (sections 3.3, 3.5).
7. **The BTC-equivalent exposure is above 10 % of equity on 38 and 37 of 184 decisions** (41 and 36 of 366), up to 27.9
   %, recorded and not applied, by design (sections 1.3, 7.4).
8. **No drawdown, daily-loss or halt limit fired on any H5 strategy run of the burn-in**, σ 8 % included: the book's
   drawdown risk is untested by this year and T9's bootstrap is the a-priori reading (section 7.1).
9. **T8's funding regime**: no label on the six months (224 universe days < 250), 87 labelled decisions on the twelve,
   first on 2020-11-06 (section 4.2). **E5's funding rule fires on 12 `LOW_FUNDING` days**: a small sample, recorded.
10. **`market_vol_targeted` at the H5 scale is a book**: 234 USD per name on twelve months, BTC 239 USD; at 10,000 USD
    it was 20 USD (proposal §1 item 5). It is also, on this year, the comparison neither variant beats (2.093).
11. **The primary point (21, 30, 30) is not on the grid** in its signal lookback (section 2; A5).
12. **The missing-day rule's reach on the decision window**: 45 and 46 symbols of the union lose their volatility for 65
    decisions in spring 2022 (section 1.1); on the burn-in `no_volatility` is 0 name-days. A rule stated knowingly
    (sheet Part B).
13. **The Mac slept during two calibration runs**; no simulated quantity depends on wall-clock (above).
14. **E0 ties on every run**, with 0 funding-identity mismatches; E0 (a) on the family's own `btc_buy_hold` row at the
    H5 scale has a gap of 0.0 of capital, and on the decision window it is spent only with the baselines.

---

## 13. Engineering prerequisites and the freeze checklist

Nothing below changes H1's, H3's or H4's behaviour: `docs/HYPOTHESIS.md`, `docs/HYPOTHESIS_H2.md`,
`docs/HYPOTHESIS_H3.md`, `docs/HYPOTHESIS_H4.md`, every `config/preregistration*.json` and
`config/registered_trials_*.json`, `config/risk/phase1.yaml`, `config/risk/h3.yaml`,
`config/execution/h3_research.yaml`, the errata files and every H1, H3 and H4 artifact hash stay byte-identical, and
their tests keep passing. Task numbers continue the plan's E-series.

| Task | Change | Done when |
|---|---|---|
| **E-54 the strategies** — **done 2026-11-06** (branch `claude/e54-tsm-458cb0`, merged as PR #31, `30b5355`) | `cts/strategies/tsm.py` (`tsm_vol_scaled`, `tsm_vol_scaled_banded`, `naive_tsm`, `RealisedVolatility`), `config/strategies/tsm_vol_scaled*.yaml`, `naive_tsm.yaml`, `config/execution/h5_research.yaml`, `config/risk/h5.yaml`, `H5_SPEC` with `grid_third_axis` and `adoptable_baselines`, the `all_signalled` rule, two smoke runs (`e54_smoke_runs.txt`) | `tests/test_tsm_strategies.py`, `tests/test_h5_configs.py`, `tests/test_campaign_h5.py`; the whole suite 1169 passed, 5 skipped at the merge |
| **E-55 this draft and its calibration** — **done 2026-11-06** (branch `claude/e55-h5-document-ebff66`) | the baseline decision in the runner (`H5_BASELINES`, no adoption, the diagnostic CI against `market_vol_targeted`); T4's full-book count in `cts/analytics/decomposition.py`; this document, no placeholder left, with the §8.1 block; `tests/test_h5_preregistration.py`; `docs/HYPOTHESIS_H5_calibration/` (the nine runs, the twelve-month campaign with the 36-point burn-in grid, the pre-flight, the funding-regime counts, `power_dsr_h5.py`, `registry_rows_e55.json`); `docs/decisions/h5_freeze.md` drafted (nothing decided that the user had not decided); `docs/BACKTEST_PROTOCOL.md` §5, §7, §10.3; README | the tests green on this text; every number of this document in a committed output file |
| **E-56 the freeze and the campaign** — **not executed**: the draft's plan, superseded by the closure in the next row | the user's answers of `docs/decisions/h5_freeze.md` copied into sections 0, 2, 9, 11 and 8.1 `decisions_pending_user` (the pending blocks replaced); `registered_utc` set; `config/preregistration_h5.json` with the SHA-256 and the commit, imported by the registry at bootstrap; `config/registered_trials_h5_dev.json` with every train-only `H5-dev` row (the two E-54 rows exported from the E-54 worktree's registry, the rest from `registry_rows_e55.json`; E-45's stripping; built as `docs/HYPOTHESIS_H4_calibration/build_registered_trials_e53.py` did); the `--dry-run` of the campaign on a copy of the program registry; tag `h5-frozen` on the record's commit after the merge; `docs/BACKTEST_PROTOCOL.md` and README; then the campaign from a clean detached checkout of the tag, the gate and `docs/decisions/gate_c_h5.md` | the checklist below is green, each item naming its evidence |
| **E-56 the closure** — **done 2026-11-07** (branch `claude/e56-h5-closure-141924`) | the user's decision of 2026-11-07 (`docs/decisions/h5_freeze.md` A2, option (i)): both variants killed at E6 on the burn-in grid, nothing frozen, no campaign; `docs/decisions/gate_c_h5.md`; this document's status paragraph, this row and section 8.1 `decisions_pending_user.status`, with `registered_utc` unset and every other section left as the draft's record; `config/registered_trials_h5_dev.json` (the 69 train-only `H5-dev` rows, built by `docs/HYPOTHESIS_H5_calibration/build_registered_trials_e56.py`); the sheet DECIDED; `docs/BACKTEST_PROTOCOL.md` §5, §7; README. The checklist below was never run | `tests/test_h5_preregistration.py`: a fresh registry's `count_all()` 88, `count_all(all_splits=True)` 275, no row under `H5`, no record file; the document still parses and a validation-reading `H5` trial is still refused |

**Freeze checklist (all true before the first decision-window H5 trial):**

1. E-55 merged to `main`; CI green; the H1, H3 and H4 tests green, unchanged apart from the pins item 2's new rows and
   the new record move (the previous family's pins of the record list and of the rows across all splits, as E-53 moved
   H3's; `tests/test_h4_preregistration.py` pins `[H3, H4]` and `["H1", "H3", "H4"]`, `tests/test_registry.py` and
   `tests/test_harness.py` count every row across all splits); `git diff` of the frozen files named above against `main`
   at the E-55 merge empty.
2. `count_all()` on a fresh registry equals **88** and every row with `hypothesis_id` `H5` or `H5-dev` has
   `reads_validation = 0` and a window end no later than 2021-01-31T23:59:59.999Z: the rows of
   `config/registered_trials_h5_dev.json` and no other. (The freeze session reads the program registry's real row count:
   a fresh registry and the program's have differed by one before, `docs/HYPOTHESIS_H4.md` §13 item 2.)
3. The values of sections 2, 3, 5 and 7 agree in three places each: the prose, the 8.1 block, and the YAML files named
   in `h5.config_files` (`tests/test_h5_preregistration.py`); `load_thresholds(docs/HYPOTHESIS_H5.md,
   require_match=True)` passes; `family_spec_for` accepts the block; the H3 and H4 strategy YAMLs equal their documents'
   `primary_params` still.
4. The pre-flight: every run of section 12 under the complete `config/risk/h5.yaml` with every action of a 7.1–7.6 limit
   counted (section 12.3). The file's hash `e6e5d76f…` is the one every run of section 12 carries; if the sheet changes
   it, the runs are re-made.
5. No `TRADIFI_PERPETUAL` row of `config/symbol_universe.csv` has a listing inside the decision window (H3's freeze item
   5; the loader excludes the kind by its `contract_type` field, `tests/test_symbol_universe.py`).
6. The user has read section 0, section 8's power statement and section 12 and has answered, in writing in
   `docs/decisions/h5_freeze.md`: A1 and A3 recorded as decided on 2026-11-06; A2 the budget shape with what the burn-in
   grid found; A4 Option A or B; A5 the grid axes; A6 T4's full-book rule; A7 the band; A8 the confirmation to spend
   validation-reading trials with the prior of section 0 stated — nothing is frozen on silence.
7. `registered_utc` set; SHA-256 of the committed file recorded in `config/preregistration_h5.json` with the commit; the
   registry's `import_preregistration` accepts it; tag `h5-frozen`; `check_test_unlock` with this document and record
   passes `require_hash=True` on a scratch marker (and is not run against the real one). After this point sections 1–12
   are never edited; implementation deviations go to `docs/HYPOTHESIS_H5_ERRATA.md`.
8. The YAML headers of `config/strategies/tsm_vol_scaled.yaml`, `tsm_vol_scaled_banded.yaml`, `naive_tsm.yaml`,
   `config/risk/h5.yaml` and `config/execution/h5_research.yaml` reworded as fixed by this document, their hashes
   unchanged (`tests/test_h5_configs.py` pins them).
9. The status assertions of `tests/test_h5_preregistration.py` become "FROZEN" / "DECIDED" and the draft lock's tests
   move to a draft copy of this file, as E-48 and E-53 did for H3 and H4.
10. `docs/BACKTEST_PROTOCOL.md` and the README state the frozen family; the `--dry-run` on a copy of the program
    registry lists 20 new base trials, 36 grid and 2 inverted conditional, 0 adopted, `count_all` 88.
