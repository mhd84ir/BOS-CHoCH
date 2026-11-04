# Pre-registration — hypothesis family H4 (cross-sectional price momentum across Binance USDⓈ-M perpetuals)

**Status: FROZEN (E-53, 2026-11-04).** `registered_utc` is set in section 8.1; the SHA-256 of this committed file and its
commit are recorded in `config/preregistration_h4.json`, which the registry imports at bootstrap next to H1's and H3's
records, and the tag `h4-frozen` marks the record's commit after the merge. The user's written decisions are
`docs/decisions/h4_freeze.md` (answered on 2026-11-04). No decision-window run has been made at the freeze and no bar of
the validation split (2024-02-01 →) or the test split (2025-06-01 →) has been read by any H4 strategy, universe or
signal. Every number in this document is either fixed a priori with its reasoning, carried over from `docs/HYPOTHESIS_H3.md`
with the section that carries it named, or measured on the burn-in window 2020-02-01 → 2021-01-31 (train data only) by the
runs of section 12, whose scripts, captured outputs and registry rows are in `docs/HYPOTHESIS_H4_calibration/` (E-52a);
**no number measured there is evidence of anything**. The document governs H4 runs (`cts/validation/families.py`:
`--hypothesis-id H4` and `H4-dev` resolve to this file, its ceiling of section 9 binds from the first run) and, since the
freeze, admits validation-reading trials under `H4`; the test split stays locked (section 6). The family-aware campaign
runner (`cts/research/campaign_h3.py`, `scripts/experiments/run_h3_campaign.py --hypothesis-id H4`) takes its variants, baselines, grid, E3 reading and
campaign order from here. Every value of section 8.1 is the proposal's a-priori design (`docs/decisions/h4_proposal.md`
§3: items 1–2 of its §7 accepted by the user on 2026-11-03, items 3–7 decided on 2026-11-04); nothing is tuned on
data, and the burn-in window is the only data this family has looked at.

**The user's decisions (the freeze sheet `docs/decisions/h4_freeze.md`, drafted by E-52b, answered on 2026-11-04 "all as
recommended"; proposal §7 items 3–7 and what the burn-in found):** σ_target carried over at 5 %, the 10,000 USD research
scale and `config/risk/h3.yaml` unchanged, with the measured consequence stated (section 3.2, section 3.3, section 7;
sheet A1); the rule stands on the burn-in grid, so H4b is killed before any decision-window trial and the campaign is
H4a and the twin, 27 trials at most (section 2, section 9; A2); H3's twenty baseline rows adopted and the
`naive_momentum` twin added with its ±1/n convention (section 5; A3); Option A for an INCONCLUSIVE outcome (section 11;
A4); the primary configuration's principle and the grid axes kept, the primary lookback 21 being off the grid knowingly
(section 2; A5); the mechanism by which the funding regime of section 4.2 is labelled for a momentum run (A6); and, with
the power statement and the burn-in facts in front of the user, the confirmation that validation-reading trials are
spent on H4 (section 0's prior, section 9's budget; A7).

**At the freeze (section 13 has the checklist; every item was green on 2026-11-04):** the funding regime of section 4.2 computed for a momentum run, with
H3's analytics byte-identical, is merged (PR #23); the user has answered the sheet; `registered_utc` is set, the SHA-256 of
the committed file is recorded in `config/preregistration_h4.json`, the registry imports it next to H1's and H3's
records, the 83 train-only `H4-dev` rows of section 0 are imported into the program registry, and the tag `h4-frozen`
follows the merge. Only now may the first decision-window run be registered. Sections 1–12 are never edited after the
freeze; implementation deviations go to `docs/HYPOTHESIS_H4_ERRATA.md` (created at the first such deviation: the sheet
asks for no entry at the freeze, D3), dated and measured, as `docs/HYPOTHESIS_H3_ERRATA.md` does for H3. Thresholds are never loosened for H4 (plan
G.6; `cts/validation/gate.py::looser_than_h1` refuses this file if any H1 criterion or kill level is looser); a family
that cannot meet them is a failed hypothesis.

Plan references: C.2 (hypotheses), G.3 (splits), G.5 (statistics), G.6 (thresholds), H.3–H.5 (risk limits, the H.4
calibration procedure, fail-safe behaviour), J (kill experiments), K.1/K.3 (paper trading, operator tiers). Evidence
references: `docs/decisions/h4_proposal.md` (the design this document fixes; its §1 the arithmetic of the count, its §5 the
provenance disclosed in section 0, its §7 the decisions), `docs/decisions/gate_c_h3.md` (H3's FAIL on 2026-11-03 and what
the decision window has shown; `docs/decisions/gate_c_h3_evidence/`), `docs/decisions/gate_c.md` (H1's FAIL; what the
validation split inside this window showed on BTC), `docs/HYPOTHESIS_H3.md` (the universe, harness, envelope, costs,
windows, thresholds and restatements this family inherits unchanged; its §12 the calibration of what is carried over),
`docs/BACKTEST_PROTOCOL.md` §5–§7 and §9–§11 (the harness as implemented; §10.1 the daily close series, §10.3 the three H4
strategies, §10.7 the E-52a record), `docs/DATA_NOTES.md` §6–§10 (the universe, the screen, delistings, placeholders,
funding intervals), section 12 of this document (the burn-in calibration record of `docs/HYPOTHESIS_H4_calibration/`),
`docs/decisions/h4_freeze.md` (the user's decisions at the freeze), the E-51 and E-52a hand-over notes (outside the
repository).

---

## 0. Scope and provenance (read this first)

**What H4 asks.** Across the liquid Binance USDⓈ-M perpetuals, do the names that rose the most over the past three
weeks keep rising relative to the names that fell the most — after fees, slippage and the funding each side pays or
receives? Each day the rule ranks the day's 30-name universe by its close-to-close return over the 21 completed days
that end one day before the decision day (the "21-1" signal of section 1.2), goes long the top quintile and short the
bottom quintile, dollar-neutral, sized to a volatility target, rebalanced daily. The return source is price
continuation across names, inferred from bars; funding is a cost the book pays or a by-product it collects, never the
claim. H4 is H3 with the signal replaced and the legs' sign reversed and nothing else changed (`docs/decisions/h4_proposal.md`
§3; `docs/BACKTEST_PROTOCOL.md` §10.3): the universe rule, the harness, the sizing, the research scale, the envelope,
the costs, the decision window, the thresholds and their restatements are H3's, each cited below to the section of
`docs/HYPOTHESIS_H3.md` that fixed it.

**Null hypothesis H0.** Net of fees, slippage and funding, the ranked momentum book has no edge on the decision
window: its Sharpe ratio is not distinguishable from zero, and it does not exceed passive exposure to the same universe
(`market_ew`) or the unranked sign rule on the same signal (`naive_momentum`).

**What this document fixes and why it is long.** Two things are new — the signal (section 1.2) and the direction of
the legs (section 1.3) — and everything else is inherited. The document is long because the inheritance is stated item
by item together with what the burn-in measured under it for a momentum book (the sizing's consequence at the research
scale, section 3.2; the envelope's actions, section 7; the activity and concentration counts, sections 1.5 and 8),
because the family is designed after the decision window has been read by two earlier families and the provenance has
to be disclosed exactly (below), because the deflation count starts at 87 and the power statement of section 8 is
therefore different from H3's, and because every decision the proposal left to the user (§7 items 3–7) is written here
with the burn-in facts that bear on it and what the user decided on 2026-11-04 (`docs/decisions/h4_freeze.md`).

**Provenance disclosure.** H4 is the fourth family of the program and the second portfolio family on H3's
infrastructure (`docs/decisions/next_family_proposal.md` §2 named cross-sectional momentum "the second family on the
same infrastructure" on 2026-10-18, before any H3 decision-window run existed; `docs/decisions/h4_proposal.md` was
written on 2026-11-03, the day H3 was closed). It is not a post-hoc family in the sense H2 was — no trailing-return
rank of any name has been computed on the decision window by anything in the program, and no validation bar has been
read by anything H4-shaped — but it is designed after H3's campaign read the whole decision window and after H1's
campaign read the validation split inside it, and the designer knows what they showed. What has been seen that bears
on a momentum rule, disclosed here as H3's §0 disclosed H1 (proposal §5; `docs/decisions/gate_c_h3.md` §3, §4, §7;
`docs/decisions/gate_c.md` §3):

1. **The passive baselines of this universe on the decision window, under this envelope.** `market_ew` (the
   equal-weight long of the daily universe at full gross) made +39.7 % in twelve weeks of early 2021, was flattened by
   the 3 % daily-loss limit on 25 days, halted by the 15 % rule four times and **permanently stopped by the 25 % rule on
   2021-04-23**, so its Sharpe 0.500 is twelve weeks of the alt rally followed by a flat book for four years;
   `market_vol_targeted` (the same weights at σ_target 5 %) made +1.85 % over the window (Sharpe 0.109) with 2022 and
   2025 negative and was never halted; `naive_carry` 0.422; `btc_buy_hold` 0.285. The T1 interval of every one of them
   includes 0. A dollar-neutral momentum book does not inherit the market's direction, but it inherits the 2022 bear
   and the 2025 drawdown as regimes and calendar years, and T8 and E5 will read them. These five rows are adopted as
   H4's baselines (section 5), so their numbers are known to the family before its first run.
2. **The registered label "the long leg is a reversal of sold-off names" on the H3 baselines' reports is mechanical
   for a long-only book** — it fires on three or more names held on one side for ≥ 90 % of their bars, which every name
   of a long-only book is — and carries no information about price reversal on the window. For a momentum book the
   long leg is recent winners by construction, so section 8 reads the one-sided-names diagnostic as "single-name
   directional bets" only and never as that label.
3. **H1's record on BTC alone, 2024-02 → 2025-05 (inside this window):** time-series momentum 12-1 Sharpe −0.71, Donchian
   20/55 0.09, buy-and-hold 0.60, every variant halted by the Phase-1 envelope. Trend on BTC was absent in that span;
   cross-sectional momentum across 30 alts is a different statistic, but the prior for a trend family on this window is
   not improved by what is known.
4. **H3's calendar years** (2022 flat, 2025 negative for both carry variants; H3b below −0.5 in `BEAR_LOW_VOL`) are a
   statement about carry, not about momentum; they are disclosed because the designer knows them.

Two consequences are pre-registered so that none of this can be hidden. **First**, rule R1's count for H4 starts at the
program-wide **87** validation-reading trials (39 at the H3 freeze, the failed first attempt of `docs/HYPOTHESIS_H3_ERRATA.md`
E4, the 47 rows of the H3 decision campaign; `docs/decisions/gate_c_h3.md` §1) and crosses 100 inside any campaign that
includes a grid, so **T2 is evaluated at p < 0.01 at every gate evaluation that can end in anything but a FAIL**
(section 8, section 9): on this window that is a net annualised Sharpe of about **2.4** if the full-window trials'
spread stays near 0.5 and **2.75** at the realised spread of 0.63 (section 8's power statement; `power_dsr_h4_e52b.txt`).
**Second**, every run made while designing H4 is train-only (`reads_validation = 0`), registered under `H4-dev` with its
hashes, and imported into the program registry at the freeze (`docs/decisions/h4_freeze.md` Part D): the two E-51
integration runs of 2026-11-03 (`e51-rank_momentum-burnin`, `e51-rank_momentum_buffered-burnin`; code `9291a6a`,
`config/risk/h3_dev.yaml`, 2020-08-01 → 2021-01-31T23:59:59.999Z, warm-up 2,400 bars; registered in the E-51 worktree's
registry, exported from it into `config/registered_trials_h4_dev.json`, `purpose = integration`; sheet D1) and the 81
rows of E-52a (the eleven calibration runs of section 12.1 and the 70 trials of the burn-in campaign of section 12.2,
`docs/HYPOTHESIS_H4_calibration/registry_rows_e52.json` and `registry_rows_e52_campaign.json`; every row `H4-dev`,
`reads_validation = 0`, window end 2021-01-31T23:59:59.999Z, `count_all` 87 before and after). The burn-in window is
the only data this document has looked at; no H4 strategy, universe or signal has read a bar after
2021-01-31T23:59:59.999Z, and from E-52a until the freeze the draft lock of section 6 refused a validation read in code
(`tests/test_h4_preregistration.py`).

**What the burn-in already shows, stated before any decision-window run (section 12).** On six months of 2020 with the
values fixed below, H4a makes +6.81 % on 10,000 USD at a gross exposure of 12 % of equity (the carried-over σ_target
holds the momentum basket, whose unit-gross volatility is 0.43, at a scale factor of 0.126 — section 3.2); the long leg's
net is +1,030 USD (price +1,053) and the short leg's −350 (price −418); the book received funding on net (+83 USD, 12 %
of net); the realised drawdown is 4.0 %; 35 % of the attempted orders were dust below the exchange minimum; the
correlated-exposure factor of section 7.4 scaled the book down six times. On the twelve-month burn-in campaign, three
names (VET, ADA, LINK) are **74 % of H4a's net and 76 % of H4b's**, which would fail the pre-registered E8 kill of section
8 were it the decision window; the Sharpe-difference interval against the twin includes 0 (E4); the funding family of T8
was not labelled on that campaign, which predates the mechanism of section 4.2; and H4b's burn-in grid has **one cliff of
30.4 % of the grid maximum**, which under section 2's rule is a kill of H4b on the burn-in (section 2, section 9, section
12.5 item 4; the user confirmed the rule on the sheet, A2). Six months with a standard error of about 1.4 on an annualised Sharpe, or twelve with about 1.0, carry no
information about edge, and nothing in the campaign's kills or passes is read as evidence.

**The honest prior** (proposal §5). (a) Published evidence on cross-sectional crypto momentum is strongest for 2017–2020
and contested afterwards — an assumption; the program has not reviewed the literature and does not cite it as evidence.
On a window that starts in 2021 the prior for a net Sharpe above 2.4 is low, and if the effect exists at all most of the
probability sits in the INCONCLUSIVE band between T1's 0.94 and T2's requirement (section 8). (b) Costs: the 21-day
signal turns the book over 20 times a year on the burn-in against H3a's 42 on the decision window
(`campaign_e52.txt` E2; `docs/decisions/gate_c_h3.md` §3), so E2 is less likely to be the first kill than it was for H3.
(c) Funding: a momentum book pays carry structurally when its winners carry positive funding; E3 is evaluated under H1's
reading (section 8) and is a genuine risk for H4. On the burn-in the book *received* on net (+83 USD on six months, +120
on twelve, paying at 42 % of its in-position settlements) — mechanics of a period whose funding levels were not the
decision window's. (d) Concentration: momentum legs hold the names that moved most, so E8 is a real kill for H4, not a
formality; the burn-in's 74 % says how real. (e) A FAIL at E2, E1 or E3 after the one decision run costs 1 trial and
leaves `N` = 88 for whatever comes next; a full campaign that ends INCONCLUSIVE costs 26 or 27 and leaves `N` at 113 or
114. **With this prior stated, the user accepted on 2026-11-03 to spend validation-reading trials on a fourth family and
chose cross-sectional momentum (proposal §7 items 1–2), and on 2026-11-04, with the power statement and section 12 in
front of them, confirmed it in writing: proceed** (`docs/decisions/h4_freeze.md` A7), as H3's was
(`docs/decisions/h3_freeze.md` A4): at most 27 validation-reading trials, `N` from 87 to at most 114 after a full
campaign and 88 after an early FAIL, T2 at 0.01 at every evaluable gate; the decision run first, with E0, E2, E1, E3, E8
and E9 evaluated on it before anything else is spent, accepting that every decision-window trial raises rule R1's count
permanently.

---

## 1. Hypothesis family, instruments, data

| Item | Pre-registered value |
|---|---|
| Family id | `H4`; development runs before the freeze carry `H4-dev` (same governing document, same ceiling, train-only by policy and, since E-52a, by the lock of section 6; section 13 verifies it) |
| Instruments | **unchanged from `docs/HYPOTHESIS_H3.md` §1 "Instruments"**: Binance USDⓈ-M, USDT-margined, linear perpetual futures; the causal daily universe of section 1.1 chosen from `config/universe_screen.json`'s 237-symbol union (a data-loading superset, never the universe); `TRADIFI_PERPETUAL` contracts excluded by their `contract_type` field (`cts/data/symbol_universe.py`, H3's freeze item D5) and the settled pseudo-symbols by name; no backfill is needed — the silver layer holds the 1h klines of every symbol of the union for 2020-01 → 2025-05 |
| Decision data | 1h klines (`futures/um`, Binance Vision bulk data, checksummed) per symbol, aligned on close time through one portfolio book (`docs/BACKTEST_PROTOCOL.md` §9), and the **causal daily close series** derived from them — the close of the last 1h bar of each completed UTC day, bound to every close so that nothing later is reachable (`view.daily_close`, E-51, `docs/BACKTEST_PROTOCOL.md` §10.1) |
| Funding data | `fundingRate` per symbol with its declared interval, read for the settlements the book pays or receives (every settlement at the mark, as H3 §1) and for the funding regime of section 4.2; **never for the signal** |
| Mark data | 1h `markPriceKlines`: funding notional and the liquidation check use the mark known at the settlement instant; bars without one fall back to the kline close flagged `mark_missing` (H3 §1, unchanged) |
| Sizing | **unchanged from H3 §1 and §3**: no fixed unit; target weights × a gross target = equity × min(1, σ_target / σ̂_t), σ_target 5 % annualised carried over (section 3.2); gross never above 1 × equity; one net position per symbol; no pyramiding; research scale 10,000 USD (section 3.3) |
| Costs (base, 1×) | **unchanged**: taker 0.04 % per fill, slippage 2 bp per fill, funding at every settlement for the position open at that instant at the mark known then; the cost multiplier scales fee and slippage, never funding; `config/execution/h3_research.yaml`; multipliers 0.5 / 1 / 2 / 3 |
| Fill model | **unchanged**: market orders; decision at the close of the 00:00–01:00 UTC bar (section 1.4), fill at the 01:00 open within its `[low, high]`; participation cap 0.1 % of the fill bar's quote volume per symbol, the excess rejected and recorded; forced close at a symbol's last traded bar at 2× slippage (section 7.6); exchange step sizes passed by every decision-window run (section 3.3) |
| Risk envelope | `config/risk/h3.yaml`, **carried over complete and unchanged** (section 7; hash `50a66f00…` in every H4 trial); no development stage: every run of section 12 ran under it |
| Decision frequency | once per UTC day, at the decision close; positions are held between decisions |

### 1.1 The universe (`cts/portfolio/universe.py`, `params.universe` of the strategy YAMLs)

**Unchanged from `docs/HYPOTHESIS_H3.md` §1.1**, which carries the definition, the five candidacy conditions and the
reasoning: on decision day `d` the universe is the top **N = 30** candidates ranked by the median daily quote volume
(USDT) over the trailing 30 calendar days as of `d − 1`, ties by symbol name; a candidate is a perpetual whose data has
not ended, with a completed daily observation on `d − 1`, at least **60** completed daily observations through `d − 1`,
and at least **20** observations with a strictly positive median in the window. Values: `top_n 30`, `trailing_days 30`,
`min_history_days 60`, `min_window_obs 20` — the `universe` block of `config/strategies/rank_momentum.yaml`,
`rank_momentum_buffered.yaml` and `naive_momentum.yaml` is copied verbatim from `rank_carry.yaml` (a test compares the
blocks, `tests/test_h4_preregistration.py`), so the H4 universe on any day equals the H3 universe on that day. The
depth check of H3 §1.1 holds for H4 by construction (the same rule on the same data manifest `ed341e95…`: 75 candidates
for the 30 places on 2021-01-31, 25 names on 2020-08-01, the decision window never starts thin); on the six-month
calibration runs of section 12.1 the universe had 25 to 30 names, mean 29.5 (`outputs_e52.txt` (B)).

Two momentum-specific remarks. A universe symbol can lack a signal (section 1.2) while it is a candidate by volume —
its daily close must be observed on exactly the two days the signal reads — but the universe's 60-day history minimum
dominates the signal's need for 23 completed days, so this is rare: on the burn-in it happened on **0 symbol-days** for
every ranked run over 184 decision days (`outputs_e52.txt` (B), `no_signal`). And a relisted contract's first life or a
symbol without funding data, which H3's signal could not rank, is ranked by H4 whenever its closes exist; the funding it
pays or receives is settled as for any position.

### 1.2 The signal (`cts/strategies/momentum.py::trailing_return`, `params.signal`)

For a universe symbol on decision day `d`, with `C(k)` the close of the last 1h bar of the **completed** UTC day `k`
(the causal daily close series of `docs/BACKTEST_PROTOCOL.md` §10.1: at the 00:00–01:00 close the latest observation is
`d − 1`), the signal is the **close-to-close return over the trailing `lookback_days` completed days ending
`skip_days` days before `d − 1`**:

`signal = C(d − 1 − skip) / C(d − 1 − skip − lookback) − 1`,

at the pre-registered values **`lookback_days 21`, `skip_days 1`** (the classic "21-1"): `C(d − 2) / C(d − 23) − 1`. Both
closes must be observed on exactly those days — a day without a bar is not an observation and is never interpolated —
and a start close of zero gives no signal; a symbol with no signal is not ranked and is recorded per decision
(`no_signal` in `allocations.jsonl`); the legs are drawn from the ranked names only (section 1.3). The decision day
itself never enters the signal whatever `decision_hour_utc` is (at hour 23 `C(d)` would be known and the rule would
still read `C(d − 2)`): the most recent completed day `d − 1` is the skipped day. A day of zero-volume placeholder bars
inside a live history (an exchange outage; the loader cuts a delisted symbol's placeholder tail, `docs/BACKTEST_PROTOCOL.md`
§9.3) is an observation of its frozen close, as it is an observation of zero for the universe rule (§10.1), so a 21-1
return across such a day is defined and may be distorted by it — stated, not special-cased (E-51 hand-over item 6).
`Decimal` arithmetic throughout; the record carries `trailing_return` per ranked name and `signal_window` (the two days
read, the same for every name of the decision). The signal parameters are integers (a `ConfigError` otherwise).

Why 21-1: proposal §3's value, chosen a priori inside the literature's one-to-four-week band, with the most recent day
skipped to keep the one-day reversal out of the signal — the convention of every cross-sectional momentum definition
since Jegadeesh and Titman, which this document adopts as a convention and not as evidence. The grid of section 2 covers
7, 14 and 28 days as a fragility measurement only; **the primary lookback 21 is not one of its points** (section 2).

Burn-in (section 12): `no_signal` was empty on every decision day of every ranked run (0 symbol-days over 184 days;
`naive_momentum` recorded 1 symbol-day, a return of exactly zero, which its sign rule treats as no signal); the signal
needs 23 completed days where the universe rule needs 60, and no universe name had a hole on `d − 2` or `d − 23` in the
span. Inside the decision window the two exchange-wide kline holes of 2022 (`docs/DATA_NOTES.md` §8) are days without
an observation: a name whose `d − 2` or `d − 23` falls on such a day has no signal on that decision and is recorded.

### 1.3 The legs — H4a `rank_momentum` and H4b `rank_momentum_buffered` (`params.legs`)

The ranked universe of `n` names gives a leg size `k = ⌊q × n⌉` with **q = 0.20** (`entry_quantile`; `k = 6` for `n = 30`,
5 for 25, 4 for 20). **H4a goes long the top `k` (the highest returns) and shorts the bottom `k` (the lowest).** Equal
dollar weight within a leg, legs of equal gross: weights `+½ / k` per long and `−½ / k` per short, so the weights sum to
zero (dollar-neutral) and their absolute sum to one. **When either leg would be empty, both are** (`k = 0` below five
ranked names). A name qualifying for both legs is dropped from both (fail closed; impossible for `q ≤ 0.5`). Formally
this is H3a's leg rule applied to the **negated** signal (`cts/strategies/carry.py::RankedLegsStrategy`, factored out in
E-51; `short_highest = False` for momentum): the lowest return is ranked first and shorted, the highest is longed, and
ties resolve by symbol name exactly as carry's do (a test pins `momentum.ranked(s) == carry.ranked({k: −v})`).

**H4b** keeps H4a's signal, universe and weights and adds the rank buffer of H3b (`docs/HYPOTHESIS_H3.md` §1.3): a name
**enters** a leg when it is inside the top or bottom **20 %** (`entry_quantile 0.20`) and **leaves** it only when it is
outside the top or bottom **40 %** (`exit_quantile 0.40`), ranks measured in the day's ranked universe; a name that drops
out of the universe or whose data ends leaves its leg. Membership is strategy state (`state_dict`, checkpointed). The
configuration requires `entry < exit ≤ 0.5` for H4b and `exit = entry` for H4a. The buffer exists to cut turnover
(proposal §3): on the six-month burn-in it cut the turnover from 5.0 % to 3.3 % of equity per day and the names changing
legs per decision from 4.22 to 2.32, at the price of 8.1 / 8.4 names per leg (5 to 12) instead of 5.85, and of 215
closed symbol-trades instead of 382 on six months (317 instead of 568 on twelve; `outputs_e52.txt` (B),
`campaign_e52.txt` E1) — the activity count T4 restates (section 1.5) is what the buffer trades against. **H4b fired E6 on
the burn-in grid and spends no validation-reading trial** (section 2, section 9; sheet A2): this paragraph, section 8.1
`config_files.h4b`, `primary_params.exit_quantile_h4b` and `config/strategies/rank_momentum_buffered.yaml` stay as the
frozen record of the killed variant, and every burn-in number of H4b below is that record.

Why 20 %: proposal §3's quintile, for the reason H3 §1.3 gives — six names per leg are enough for the book to be a
basket rather than a bet on two names, and few enough that the signal's extremes drive it; 30 % is a grid point, never
a selection. Why the direction: momentum longs the winners; H3's carry shorted the top of its ranking because the top
*paid*; the sign reversal is the whole difference between the two leg rules, and the inverted-signal run of T10 (short
the winners, long the losers) is the sanity check that the direction is not an artefact.

### 1.4 Decision time and fills (`params.decision_hour_utc 0`)

**Unchanged from `docs/HYPOTHESIS_H3.md` §1.4:** every strategy decides at the **close of the 00:00–01:00 UTC bar** and
answers "hold" at every other close; the fills happen at the **01:00 open**. The reasons H3 gives (the 00:00 settlement
is known on every schedule; the daily series of `d − 1` are complete; the fill is an hour away from a settlement; the hour
is liquid) hold for H4; for the signal itself the hour is immaterial — `C(d − 2)` was complete a full day before any
decision close of `d`, and section 1.2 says the decision day never enters the signal at any hour — so the decision hour
matters for the fills and for the funding the book pays at the 00:00 settlement it holds through. The decision hour is a
single pre-registered value; no other hour is run inside H4.

### 1.5 Closed symbol-trade (used by every count in this document)

**Unchanged from `docs/HYPOTHESIS_H3.md` §1.5:** per symbol, in the portfolio book, a trade opens when the symbol's
position leaves zero and closes when it returns to zero; a reversal (never produced by H4a/H4b, which close a side before
they open the other; possible for `naive_momentum`) closes one trade and opens the next; a forced close of section 7.6
closes the trade. "Closed symbol-trades in the decision window" counts closing fills whose fill time lies inside the
window. **Per-trade expectancy (E2) is the ratio of sums**: Σ net PnL of the closed symbol-trades ÷ Σ their entry
notionals (`cts/analytics/decomposition.py::expectancy_ratio_of_sums`); the mean of per-trade ratios is reported
alongside and is not the criterion.

A **decision day with a full book** is a decision at which both legs hold their full size — exactly `k` names per leg for
H4a, at least `k` per leg for H4b, with `k` the designed leg size of the pre-registered universe (6 at `N = 30`, `q = 0.20`;
H3's freeze item C2); since E-52a the rule is read from the strategy class, not from the strategy's name
(`cts.strategies.catalog.strategy_is_buffered`, E-51 hand-over item 3), and the count under each day's own `k` is
reported alongside. Burn-in: 382 (H4a) and 215 (H4b) closed symbol-trades on the six months of section 12.1; on the
twelve-month campaign of section 12.2, 568 and 317 closed symbol-trades and 156 / 240 full-book days of 366 (330 / 330
under each day's own `k`; the first months of 2020 have a universe below 30), with expectancy as a ratio of sums
+1.38 % / +2.23 % of entry notional against the 1× round-trip cost of 0.12 % (`campaign_e52.txt` E1, E2). Twelve months
of burn-in put H4b below T4's 500 symbol-trades, a count that scales with the window; the decision window is 4.3 years.

---

## 2. Parameters: primary configuration and the exact grid

**Primary configuration (the only configuration whose result decides the hypothesis):**
`lookback_days 21`, `skip_days 1`, `top_n 30`, `entry_quantile 0.20`, `exit_quantile 0.20` (H4a) / `0.40` (H4b),
`decision_hour_utc 0`, `sigma_target_annual 0.05`, `vol lookback_days 30`, `warmup_gross_fraction 0`,
`gross_fraction 1.0`, `min_notional_default_usd 5`, as in `config/strategies/rank_momentum.yaml` and
`rank_momentum_buffered.yaml` (a test asserts the YAML values equal section 8.1 `primary_params`; the YAML headers were
reworded at the freeze to name this document without changing a value — the `config_hash` hashes the mapping, not the
comments, and the hashes of section 12 stand; sheet B9). H4b's values are the frozen record of the variant the burn-in
grid killed (below); the primary configuration the campaign runs is H4a's.

**Fragility grid (E6, T7; never used to choose a configuration).** The Cartesian product
`lookback_days ∈ {7, 14, 28} × top_n ∈ {20, 30, 40} × entry quantile ∈ {20 %, 30 %}` = **18 points per variant**,
`skip_days` fixed at 1 (H4b's exit quantile at a grid point is `min(2 × entry, 0.5)`, i.e. 0.40 at the 20 % points and
0.50 at the 30 % points, as for H3b; the runner derives the rule from the strategy class, `docs/BACKTEST_PROTOCOL.md` §7).
Written out as `(lookback, N, q)`:

| lookback | grid points |
|---|---|
| 7 | (7,20,20) (7,20,30) (7,30,20) (7,30,30) (7,40,20) (7,40,30) |
| 14 | (14,20,20) (14,20,30) (14,30,20) (14,30,30) (14,40,20) (14,40,30) |
| 28 | (28,20,20) (28,20,30) (28,30,20) (28,30,30) (28,40,20) (28,40,30) |

**The primary lookback 21 is not a grid point** (section 8.1 `grid_fixed.primary_lookback_is_a_grid_point: false`;
E-52a design choice 4). The axes are proposal §3's — "{7, 14, 28}" around the 21-1 signal — and H3's grid, by contrast,
contained its primary (3 ∈ {1, 3, 7}). Three consequences are stated so that the choice is made knowingly: the plateau
score and the cliffs of T7 are measured on a neighbourhood that does not contain the configuration being judged, which
is a fragility measurement in a strict sense (the primary's own Sharpe does not enter the mean or the maximum); no grid
point reproduces the primary run, so the determinism check the H3 campaign got for free (its centre point equal to the
decision run to the last digit, `docs/decisions/gate_c_h3.md` §5) is unavailable; and the burn-in grid of E-52a was run
on these axes (section 12.2). **The user kept the axes on 2026-11-04, knowingly** (`docs/decisions/h4_freeze.md` A5,
item 7 of proposal §7): the plateau is measured around the primary and not at it. The axes were fixed in the proposal
before any run; changing them after the burn-in grid had been seen, with H4b's cliff on the 28-day lookback in view,
would have been a change of the fragility measurement informed by the measurement. Nothing seen on the decision window
informed that choice, since nothing has been.

**Where the grid runs (section 9).** First on the **burn-in** (36 train-only trials, not counted): a cliff there — an
adjacent-point drop larger than 30 % of the grid's maximum net Sharpe, or a plateau score below 0.6 — kills the variant
(E6 on the burn-in is a kill only; the burn-in cannot pass T7). **The burn-in grid of this family has been run** (E-52a,
section 12.2: `run_h3_campaign.py --window burn_in --hypothesis-id H4-dev --grid always` from a clean checkout of
`7cc6c1c`, the section 8.1 burn-in window 2020-02-01 → 2021-01-31, every run under the complete envelope, train-only):
**H4a passes E6 on it** (plateau score 0.806, largest adjacent drop 22.9 % of the maximum, no cliff); **H4b fires E6 on
it** (one cliff: from (14, 20, 20) to (28, 20, 20) the net Sharpe falls by 30.4 % of the grid maximum; plateau score
0.884). A re-run of the burn-in grid at the same axes, code, configuration and data reproduces these files byte for byte
(`docs/BACKTEST_PROTOCOL.md` §11.7, `byte_identity_e52.txt`), so the result is known: **under this section's rule H4b is
killed on the burn-in before any decision-window trial is spent on it.** The user confirmed on 2026-11-04 that the rule
stands and that this grid is the family's burn-in grid of section 9 (sheet A2, B4): H4b spends no validation-reading
trial and H4a alone proceeds; section 9 and section 12.5 record it. Then on the **decision window** for H4a once it has
passed E1–E5, E8 and E9, 18 counted trials, from which T7 is evaluated; the plateau score is the mean over the
18 Sharpes divided by their maximum (the whole grid is the neighbourhood, as `docs/BACKTEST_PROTOCOL.md` §7 reads H1's
27-point grid); a cliff is an adjacent-point drop larger than 30 % of that maximum, adjacency along one axis. Moving to
a grid point because it looked better is a selection, is not allowed inside H4, and would require a new family with PBO
applied to the selection.

---
## 3. Sizing: the volatility target, the research scale, minimum notionals and rebalance deltas

Everything in this section is H3's (`docs/HYPOTHESIS_H3.md` §3), carried over with the YAML blocks copied verbatim
(`sizing` of the three H4 YAMLs equals `rank_carry.yaml`'s; tested). What is new is what the same rule does to a
momentum basket, which the burn-in measured and which this section states next to each inherited value.

### 3.1 The gross target (`cts/portfolio/weights.py`, `params.sizing`)

**Unchanged from `docs/HYPOTHESIS_H3.md` §3.1.** At every decision: **gross target = equity × gross_fraction × f**,
`gross_fraction = 1.0` and **`f = min(1, σ_target / σ̂_t)`**; `σ̂_t` is the trailing realised volatility, annualised with
√365, of the **unit-gross basket** the weights describe — for H4a/H4b the equal-weight long-short basket of the ranked
legs, for `naive_momentum` its signed basket — over its last **30 returns between consecutive decisions**, appended at
each decision as `Σ w_prev × (p_now / p_prev − 1)` at the latest closes the view knows. Target notional per symbol =
weight × gross target. **Warm-up rule: no exposure while `σ̂_t` is not warm** (`warmup_gross_fraction 0`); the warm-up
of section 6 makes the estimate warm before the first in-window decision (2020-07-22 on the burn-in runs with the
2,400-bar warm-up; every in-window decision warm, E-51 hand-over). The reasons H3 gives (the basket's volatility rather
than the equity's; 30 decisions; no floor fraction) are unchanged.

What the burn-in shows that is specific to momentum: the unit-gross basket of recent winners against recent losers is
more volatile than the carry basket on the same universe — **σ̂ 0.434** annualised on average for H4a against 0.299 for
H3a on the same six months (`outputs_e52.txt` (A); `docs/HYPOTHESIS_H3.md` §12.1), 0.374 for H4b against 0.257 — so the
same target gives a smaller factor: **`f` 0.126** (H4a) and 0.148 (H4b) on average against 0.187 / 0.215 for the carry
books, and a gross exposure of **12.3 %** of equity on average (maximum 27.3 %) against 18.3 %. Section 3.2 states what
follows from that at the research scale.

### 3.2 σ_target = 5 % annualised, carried over from H3 §3.2 (proposal §7 item 5; decided by the user on 2026-11-04)

> **Decided by the user on 2026-11-04 (`docs/decisions/h4_freeze.md` A1, option (i)): σ_target 5 %**, H3's, the value of
> the strategy YAMLs and of every run in section 12, carried over unchanged with the 10,000 USD research scale of section
> 3.3 and the envelope of section 7. The decision was made with the consequence measured below in view: 35 % of the
> attempted orders at the research scale are dust.

**Why 5 % is the a-priori value for H4 as it was for H3.** `docs/HYPOTHESIS_H3.md` §3.2 derives σ_target from two
bounds that depend on the decision window (4.332 years), the 15 % halt and the 25 % T9 budget and on nothing about the
signal: the expected maximum drawdown of a driftless path at the halt level gives σ ≤ 5.75 %, the T9 budget at the 95th
percentile σ ≤ 5.43 %, and the smaller floored to the 0.5 % step gives **5.0 %**. The derivation reproduces for H4 with
the same seed and factors (`power_dsr_h4_e52b.txt` (A): mean factor 1.223, p95 2.214, p99 2.768; at 5 % the expected
maximum drawdown over the window is 13.0 %, p95 23.0 %, p99 28.8 %, and the 15 % halt is a 1.44 σ√T event). A
"recalibration on H4's burn-in basket" (proposal §7 item 5's alternative) would mean choosing σ to hit a gross or a dust
target, which is a different principle from the bounds; the proposal recommends against it because a different σ_target
is a different risk budget, not a different hypothesis, and because the two families' envelopes stay comparable only if
the target is the same.

**The measured consequence at the research scale (section 12.1, `outputs_e52.txt` (A), (B) and the σ_target
sensitivity block; six months of 2020, `rank_momentum` at 1× under the complete envelope).** Because the momentum
basket's σ̂ is 0.43, the carried-over target holds the book at a scale factor near **0.125**, and at 10,000 USD that
puts a leg name at about **105 USD** (section 3.3) — close enough to the exchange minimums that a large share of the
daily rebalance deltas is dust:

| `rank_momentum` at | `f` mean | gross mean / max | attempted orders · **dust skips (share)** · refused < 10 USD (share) | β scale-downs (7.4) · daily-loss flattens (7.1) · participation clips | net return · max DD |
|---|---:|---|---|---|---|
| σ_target 3 % (sensitivity, `configs/rank_momentum_sigma03.yaml`) | 0.075 | 7.3 % / 16.2 % | 2,528 · **1,142 (45 %)** · 230 (9 %) | 0 · 0 · 4 | +4.00 % · 2.39 % |
| **σ_target 5 % (carried over; the primary)** | **0.126** | **12.3 % / 27.3 %** | **2,533 · 875 (35 %) · 239 (9 %)** | **6 · 0 · 15** | **+6.81 % · 4.01 %** |
| σ_target 8 % (sensitivity, `configs/rank_momentum_sigma08.yaml`) | 0.201 | 19.1 % / 42.0 % | 2,533 · **642 (25 %)** · 184 (7 %) | 18 · 12 · 32 | +12.71 % · 4.71 % |
| H4b `rank_momentum_buffered` at 5 % | 0.148 | 14.5 % / 30.4 % | 3,252 · 1,236 (38 %) · 303 (9 %) | 6 · 0 · 6 | +5.85 % · 3.56 % |

("attempted orders" = the allocator's intents plus the deltas it skipped as dust; a skipped delta never becomes an
intent, section 3.4.) The sensitivity runs show what the target does to the book, not which target is best: 3 % drives
45 % of the attempted orders below the exchange minimum; 8 % halves the dust share to 25 % at the price of a gross that
reaches 42 % of equity, of the correlated-exposure factor acting three times as often (18 scale-downs), of twelve
daily-loss flattens on six months, and of a target that lies **outside both a-priori bounds** (at 8 % the expected
maximum drawdown over the window is 20.9 %, above the 15 % halt, and the p95 is 36.9 %, above the 25 % budget;
`power_dsr_h4_e52b.txt` (A)). The drift the dust implies is bounded by section 3.4 and section 7.3 and recorded in
every run. On the twelve-month burn-in campaign the drawdown bootstrap of T9 (section 8) gives **6.49 % (a1) / 5.82 %
(a2)** of capital for H4a and 6.34 % / 5.76 % for H4b against the 25 % budget, with observed drawdowns of 3.99 % and
3.56 % and no halt (`gate_report_e52_burnin.json`, `t9`). **5 % is fixed by the bounds, and 3 % and 8 % are not
pre-registered alternatives**; the user carried the value over with the dust share stated here (sheet A1), and neither
changed it before the freeze nor acted on the dust through the research scale (section 3.3). The dust is a research-scale
artefact that the records carry and the drift cap of section 7.3 bounds.

### 3.3 The research scale — 10,000 USD (H3's research setting, carried over)

The scale is H3's, decided by the user on 2026-10-28 as a research setting and not a capital allocation
(`docs/decisions/h3_freeze.md` A1; `config/execution/h3_research.yaml`, `initial_equity_usd`; plan L.15 stays open:
real capital, if it ever comes, will be smaller). Every run of section 12 used it. The arithmetic at the momentum
basket's measured factor (`power_dsr_h4_e52b.txt` (B)): at `f` = 0.126 and six names per leg a position is **105 USD**
= 21 × the 5 USDT minimum notional of an alt perpetual, 5.2 × the 20 USDT of ETH/LTC/LINK/BCH/ETC and **2.1 × the 50 USDT
of BTCUSDT**; at five names 126 USD, at four (the grid's `N = 20`) 158 USD; at the full factor 833 USD. Against H3's 158
USD per name at its typical factor of 0.19, H4's positions are two thirds of the carry book's, which is the whole
reason section 3.2's dust share is 35 % where H3's was 656 skips of about 1,738 fills' worth of intents. The source of the
minimums is `config/symbol_universe.csv` `min_notional` with the 5 USDT default for the 32 ended symbols without a
snapshot value (`min_notional_default_usd 5`), exactly as H3 §3.3.

What the scale does not buy (H3 §3.3): quantities are rounded down to the exchange step size — **decision-window runs
pass the real step sizes** (`--exchange-step-sizes`; section 8.1 `h4.execution_flags`, carried over from H3's freeze
decision B6; the campaign runner turns the flag on for a validation-reading window and leaves it off on the burn-in, so
the references of section 12 reproduce as run) — and the participation cap already clips thin names at this scale in
2020 liquidity (section 3.5). The scale is the other lever on the dust of section 3.2: a larger research scale raises
every per-name notional in proportion, but its effect on the dust share is not measured, and it changes the USD values
of section 7.2 (`max_position_notional_usd 1500` and `max_order_notional_usd 1500` are 15 % of 10,000), hence
`config/risk/h3.yaml` and its hash — a different envelope file, which proposal §7 item 5 recommends against. The user
kept the scale on 2026-11-04 (sheet A1, option (i): a research setting, not a capital allocation).

### 3.4 Rebalance deltas below the minimum: skipped, recorded, and the drift that implies

**Unchanged from `docs/HYPOTHESIS_H3.md` §3.4:** an opening or increasing intent, or a partial reduction, below the
symbol's exchange minimum is **skipped and recorded** (`allocations.jsonl` `skipped`, reason `below_min_notional`); a
full close is never skipped; the risk engine refuses any order below **`min_order_notional_usd` = 10 USD**; the
pre-registered **rebalance threshold is `max(exchange minimum, 10 USD)` per order**, with no relative band. Consequence
at the momentum book's factor: the book drifts from its targets by at most 10 USD per name per day — **9.5 % of a 105 USD
position** at `f` = 0.126 (`power_dsr_h4_e52b.txt` (B)), 1.2 % of an 833 USD one at the full factor — and the drift is
carried in the records and bounded in aggregate by section 7.3. Burn-in (`outputs_e52.txt` (B)): on the six months H4a
skipped **875** deltas as dust (35 % of its 2,533 attempted orders) and the engine refused 239 below 10 USD (9 %); H4b
1,236 (38 %) and 303 (9 %); on the twelve-month campaign 1,139 skips totalling 5,539 USD for H4a and 1,636 totalling
8,879 USD for H4b (`gate_report_e52_burnin.json`, `envelope`); nothing below a minimum was ever filled. The daily
turnover of **5.0 % of equity (H4a) and 3.3 % (H4b)** — half of H3's 9.9 % / 7.3 % — is what the decision window's E2
measures.

### 3.5 The capacity ceiling (participation cap, as `docs/BACKTEST_PROTOCOL.md` §4 does for BTC)

**Unchanged from `docs/HYPOTHESIS_H3.md` §3.5**, whose measurement is of the universe and not of the signal and so
applies to H4 as it stands: an order fills in full only up to 0.1 % of the fill bar's quote volume; on the burn-in the
cap allows about 857 USD per order on a typical name and 27 USD on the thinnest name's 1st-percentile hour; the
decision window's 30th-ranked name trades 10 to 30 × more, so the same rule allows a scale of the order of 10⁵ USD there
(an estimate, not a measurement). H4's orders at `f` 0.126 are smaller than H3's, so the typical order sits further from
the cap; the thin names clip anyway: on the six months of section 12.1 **15 clips** (H4a) and 6 (H4b), and on the
twelve-month campaign, which runs through the thin first half of 2020 (3 to 25 candidates until August), **171 clips
with 23,685 USD clipped, 11.7 % of the traded notional** for H4a and 99 clips, 9,544 USD, 7.0 % for H4b
(`gate_report_e52_burnin.json`, `envelope`; `capacity_limited` is true for every momentum run). The cap is part of the
fill model, not a criterion: the gate reads `capacity_limited` and the clipped notional as a diagnostic, and the
liquidity cap of section 7.5 is the risk-layer rule. Impact beyond the 2 bp allowance is not modelled (plan L-18).

---

## 4. Regime definitions

H3's three regime families (`docs/HYPOTHESIS_H3.md` §4), unchanged in definition; what changes for H4 is how the funding
regime of section 4.2 is obtained for a run that does not record a funding signal.

### 4.1 Market regime: the H1 §4 BTC classifier (E-12b), unchanged

Five regimes plus `UNKNOWN` from BTCUSDT 1h (SMA 50 / SMA 200 trend ratio with 1.05 / 0.95 bands, 30-day realised
volatility ranked over 90 days, 2-bar hysteresis, 24-bar dwell, 2,880-bar warm-up, no interpolation), exactly as
`docs/HYPOTHESIS.md` §4 and `docs/HYPOTHESIS_H3.md` §4.1; the label in force at the previous close of **BTCUSDT** is the
portfolio's market regime for the bar. The classifier exists (E-46, `cts/features/regime.py`) and stratified H3's
decision runs (`docs/decisions/gate_c_h3.md` §4); on the twelve-month burn-in campaign it labelled 75.7 % of the bars
(the campaign's 2,400-bar warm-up is shorter than the classifier's 2,880, so the first weeks are `UNKNOWN`; with the
8,760-bar warm-up of a decision-window run every in-window bar is labelled; `campaign_e52.txt` E5). No regime-gated
variant is pre-registered for H4 (a dollar-neutral momentum book has no a-priori reason to stand aside in any regime;
H1's gate rule was a breakout rule's).

### 4.2 Funding regime (H3 §4.2, unchanged in definition; computed for a momentum run from `funding_per_day`)

At every decision close, the **universe median of the realised funding rate per day over the trailing 3 days** — the
statistic of `docs/HYPOTHESIS_H3.md` §1.2, `Σ_i rate_i / Σ_i interval_i` over the settlements of `(c − 3 d, c]` with the
interval convention of that section — over the day's universe names that have a settlement in the window, `m_d`, is
the day's funding level. The funding regime of decision day `d` is **`HIGH_FUNDING`** when `m_d` is above the **median of
`m` over the 364 calendar days `d − 364 … d − 1`** (the interval `(d − 365, d − 1]` as implemented; `docs/decisions/h3_freeze.md`
C3) and **`LOW_FUNDING`** otherwise; `UNKNOWN` while fewer than **250** daily observations exist in that window. The
label of decision `d` is in force for the bars from `d`'s fills to the next decision (causal: it uses only decisions at
or before the close that produced it). **The 3-day lookback is a fixed constant of the regime definition**, H3's signal
lookback, independent of H4's parameters and of the grid of section 2: the regime measures whether carry on the
universe was rich or thin relative to the past year, the same quantity H3 was stratified on, so that T8's funding
family reads the two families on the same regimes. For an H3 run the statistic equals the universe median of its own
`signal_per_day` record, which is how E-46 computed it.

**How an H4 run obtains `m_d`** (confirmed by the user on 2026-11-04, sheet A6). A momentum strategy has no funding signal and records nothing a carry record
calls `signal_per_day`; the quantity the regime measures is a property of the universe, not of the strategy's signal.
So at every decision close each of `rank_momentum`, `rank_momentum_buffered` and `naive_momentum` records, under
`funding_per_day` in `allocations.jsonl`, the realised funding rate per day of H3 §1.2 (`Σ rate_i / Σ interval_i`,
intervals in days, over the settlements known at the close whose instant lies in `(close − 3 d, close]`) for every name
of the day's universe with a settlement in that window (name order; a name without one has no entry; a day whose
universe has no such name is not an observation), and `m_d` is the median of those values. The lookback is **3 days —
H3 §4.2's own definition through H3 §1.2's frozen value — fixed in code (`cts/strategies/momentum.py::FUNDING_REGIME_LOOKBACK_DAYS`),
read from no configuration file and independent of every H4 parameter**: `signal.lookback_days` of this document is the
price signal's and does not enter it. The quantity is exactly the one a `rank_carry` run records over the same names,
so a carry run and a momentum run on the same data and universe carry identical `m_d` series and identical labels (a
test pins it on the fixture; on the six-month calibration window the real run `t8-rank_momentum-burnin-2020H2-1x` and
the reference `rank_carry` run carry the same value sets, `m_d` and labels on all 284 decisions,
`docs/HYPOTHESIS_H4_calibration/funding_regime_t8.txt`); the analytics (`cts/analytics/regimes.py::funding_regime`) read
`signal_per_day` where a record has it and `funding_per_day` otherwise, and say which (`median_key`, written in the
analysis output of an H4 run only; the H3 analysis JSON is unchanged and the H3 campaign byte-identical,
`byte_identity_t8.txt`). **Causality.** `funding_per_day` is computed from `view.funding`, the per-symbol
accessor bound to the decision close, through which a settlement after the close is unreachable by construction, so
decision `d`'s value — and its label, which uses only decisions at or before `d` — cannot depend on anything settled
after `d`'s close (a test changes the rate of a settlement eight hours after a decision close and checks that every
record through that decision is byte-identical and that the next day's value moves); the warm-up decisions of a run
(`in_window = false`) supply the trailing year, as for H3; the recorded value enters no weight — the momentum book is
unchanged by it. (Merged in PR #23 on 2026-11-04, section 13; `docs/BACKTEST_PROTOCOL.md` §10.3, §10.7. Section 8.1
names the statistic `universe_median_funding_rate_per_day_3d` with `signal_lookback_days: 3` beside it, sheet B6: H3's key
said `universe_median_signal_per_day`, and for a momentum run this quantity is not the family's signal; the parser reads
neither, and the trailing window, the minimum and the labels equal H3's, tested.)

Burn-in: the regime was `UNKNOWN` at every decision of every `H4-dev` run of section 12, for two reasons stated apart.
When the burn-in campaign ran, an H4 run recorded no funding quantity at all, so the E-46 analytics could label nothing
whatever the window: the campaign's E5 is `not_evaluable` on its funding family ("0 labelled regime(s)",
`campaign_e52.txt`), which would have blocked a PASS mechanically (H3's freeze item C8) — the structural reason for the
mechanism above (section 12.5 item 7). And the count rule binds on the calibration window with or without the record:
with the 2,400-bar warm-up the six-month window has **224 universe days** in all (the first 60 warm-up days have an empty
universe), so fewer than 250 trailing observations exist at any decision — the real run
`t8-rank_momentum-burnin-2020H2-1x` on it has 0 labelled days and 223 observations at the last
decision, exactly as H3's runs on the same calendar had (`docs/BACKTEST_PROTOCOL.md` §10.7 E-46 item 3). The first
in-window label needs at least 250 universe days of warm-up behind it: the decision window's 8,760-bar warm-up gives
2021-02-01 about 335 (H3 §4.2's figure), so every in-window day of a decision-window run is labelled; on the section 8.1
burn-in window the 250th universe day falls around early November 2020 (that session's estimate), so a burn-in reading of the
funding family would label only the last weeks of that window and none of the six-month runs. T8 and E5 use both
regime families (section 8); the calendar years of section 4.3 need neither.

### 4.3 Calendar-year slices (E5)

**Unchanged from `docs/HYPOTHESIS_H3.md` §4.3:** the net PnL and the net Sharpe of the decision window are reported per
calendar year — 2021 (from 02-01), 2022, 2023, 2024, 2025 (to 05-31) — and E5 kills a result whose net PnL is positive in
fewer than two of the five (section 8). The provenance of section 0 applies: the designer knows which of these years
were good and bad for carry and for the passive long of the universe. The burn-in has the pair 2020 / 2021 only
(January 2021 being 744 bars): H4a +1,240 / +194 USD, H4b +1,134 / +112 (`campaign_e52.txt` E5) — a count of two
positive "years" that says nothing about the rule.

---

## 5. Baselines (the five H3 baseline rows adopted, plus the `naive_momentum` twin; same harness, same universe rule, same costs, same window, same envelope)

> **Decided by the user on 2026-11-04 (`docs/decisions/h4_freeze.md` A3, option (i)):** the twenty H3 baseline rows are
> **adopted**, nothing new read, and `naive_momentum` is **added** as one new baseline trial at 1× with its three cost
> re-runs, keeping `naive_carry`'s ±1/n convention (E-51 design choice 6); T6 compares with `market_ew` and
> `naive_momentum`, the difference CI against the twin. Not chosen: re-running the five baselines (20 trials), no twin
> (T6 against `market_ew` and `market_vol_targeted`), a dollar-neutral twin.

| id | Rule (decision at the close of section 1.4; fills at the next open) | Sizing under the H3 envelope | Source of the rows |
|---|---|---|---|
| `flat` | no exposure; Sharpe 0 by construction (the yardstick) | — | adopted: `h3r2-base-flat-{0.5x,1x,2x,3x}` |
| `market_ew` | equal-weight long of the day's universe (section 1.1), rebalanced daily | **full gross**: gross = 1 × equity, no volatility target — passive exposure to the universe, which the envelope halts, resumes and, on the decision window, **permanently stopped on 2021-04-23** (section 0) | adopted: `h3r2-base-market_ew-*` |
| `market_vol_targeted` | the same weights through the volatility target of section 3 (σ̂ of the equal-weight long basket) | σ_target 5 %, lookback 30, warm-up fraction 0: the comparable-risk passive exposure, the one that survived the envelope on the decision window (Sharpe 0.109) | adopted: `h3r2-base-market_vol_targeted-*` |
| `naive_carry` | short every universe name whose last known settlement rate is positive, long every one whose rate is negative, equal weights `∓1/n`, no ranking, not dollar-neutral (H3's twin) | through the same volatility target as the ranked books | adopted: `h3r2-base-naive_carry-*` |
| `btc_buy_hold` | long BTCUSDT from its first in-window bar, never rebalanced | **a fixed 10 % of equity at entry** (`sizing.gross_fraction 0.10`; H3 §5 explains the fraction and the daily-loss flattens it still takes) | adopted: `h3r2-base-btc_buy_hold-*`; E0's hand check on it is already done (`docs/decisions/gate_c_h3.md` §2: 10,596.33 USD to 0.0 of capital) and is cited, not redone |
| **`naive_momentum`** (new) | **the sign of the 21-1 signal of section 1.2 on every universe name with a signal: long every name whose trailing return is positive, short every name whose return is negative, equal weights `± 1 / n` over the `n` signalled names, no ranking, not dollar-neutral** (a return of exactly zero is no signal; `naive_carry`'s conventions kept to the letter, `cts/strategies/momentum.py::NaiveMomentumStrategy`) | through the same volatility target as H4a (σ̂ of its signed basket), so that the comparison with H4a isolates the ranking; `universe` and `sizing` copied verbatim from `naive_carry.yaml` | **one new trial at 1× plus its three cost re-runs** (section 9) |

**Why the five rows are adopted and why that reads nothing new.** The rows `h3r2-base-{flat,market_ew,market_vol_targeted,naive_carry,btc_buy_hold}-{0.5x,1x,2x,3x}`
of `config/registered_trials_h3_decision_2026-11-03.json` (20 of the 87 validation-reading trials of rule R1) were made
from a clean checkout of `5627a20` on the section 8.1 decision window with the 8,760-bar warm-up, the causal universe of
section 1.1, `config/risk/h3.yaml` (`50a66f00…`), `config/execution/h3_research.yaml` at the four multipliers, the
exchange step sizes on and the program data store (`6a65117b…`) — every input an H4 decision run uses, since the
baselines have no signal of the family. Re-running them would register 20 more validation-reading trials under rule R1
for files the harness reproduces byte for byte: every change to `cts/` since `5627a20` (E-51, E-52a, the funding regime
of PR #23, E-53) carries a byte-identity check of the H3 campaign's outputs
(`docs/HYPOTHESIS_H4_calibration/byte_identity_e52.txt`, `byte_identity_t8.txt`, `byte_identity_e53.txt`;
`docs/BACKTEST_PROTOCOL.md` §11.7), and the freeze checklist of section 13 requires that chain to be unbroken through the
H4 tag. The mechanism is the campaign runner's `--adopt` (`run_h3_campaign.py --adopt base-flat-1x=h3r2-base-flat-1x …`,
section 8.1 `h4.baselines_adopted.mechanism`; a label may adopt a completed row of family H3 with the same strategy,
costs and window, `cts/research/campaign_h3.py` `adopt_from_families`), which loads the adopted run's artifacts
(`.claude/worktrees/h3-decision-run2/artifacts/runs/`, kept on the machine until the H4 campaign has ended, sheet D5; its
`per_bar.csv` and `audit.jsonl` gzipped, which `RunArtifacts` reads transparently since the freeze, same content, tested;
`docs/decisions/gate_c_h3.md` §6) under the campaign's artifacts directory; `new_reads: 0`. The adopted rows stay exactly
as committed: the runner reads them and never writes to a row of another family (the bootstrap restores those rows from
their file and refuses one whose content differs; tested). What the adopted rows showed is disclosed in section 0 and
known to the family before its first run; that is the price of adopting them, and it is paid in the open.

**T6 for H4** compares the net Sharpe with **`market_ew`** (passive exposure to the universe) and with **`naive_momentum`**
(the mechanistic twin without the ranking) and requires the bootstrap 95 % CI of the Sharpe difference versus
`naive_momentum` to exclude 0; the CI versus `market_ew` is a registered diagnostic (section 8; section 8.1
`t6_comparison_set`, `diagnostic_ci_baseline`). `market_vol_targeted` and `naive_carry` stay in the campaign as the
comparable-risk passive exposure and as the record of what carry did on the same window, and are not T6 comparators.

**The twin's convention, stated** (E-51 design choice 6; sheet A3). `naive_momentum` is `naive_carry`'s rule on
the momentum signal and keeps its two conventions: equal weights `± 1 / n` over the signalled names, **not
dollar-neutral** — the book is net long when more names rose than fell. On the six-month burn-in it held 17.6 names long
and 11.8 short on average (1 to 30 long, 0 to 29 short), its signed basket's σ̂ was 0.647 (closer to the market's 0.90
than to the ranked book's 0.43), its factor 0.085 and its gross 8.2 % of equity; it made +2.69 % (Sharpe 0.92) with 3,943
dust skips of 6,026 attempted orders (65 %), and it is not a full-book strategy for T4 (`outputs_e52.txt` (A), (B)). The
alternative the sheet named is a dollar-neutral twin (legs of equal gross; a three-line change in
`NaiveMomentumStrategy._decide` plus one test, E-51 hand-over), which would differ from H4a in the ranking alone but
would no longer be the "sign rule without the ranking" that `naive_carry` was for H3 and that proposal §3 describes
("equal weights, no ranking"); the user kept the convention, with its consequence named: on a window where most names
rose, the twin's return carries the universe's direction, which is part of what the ranked book is required to beat.

Lookbacks (the universe history, the signal's 23 days, the volatility estimator, the regime warm-ups) may use bars
before the window start; nothing is fitted. Volatility matching to 20 % annualised is applied ex post to each equity
curve for return and drawdown comparisons; Sharpe is scale-invariant and the T6 comparisons use the unscaled series.
The limits of section 7.3–7.4 that exist to keep a *hedged* book hedged are, by their definition, satisfied by the
passive long baselines (their target net is their gross) and are not applied to them (`hedged_book = False` for
`market_ew`, `market_vol_targeted`, `btc_buy_hold`, `flat`; `True` for H4a, H4b, `naive_momentum`, `naive_carry`);
everything else of section 7 applies to every run.

---

## 6. Decision window, burn-in, splits and the test-split rule

**Unchanged from `docs/HYPOTHESIS_H3.md` §6**, the family's windows being H3's (section 8.1 `decision_window`,
`burn_in_window`; a test asserts the equality):

| Window | From | To | Role in H4 |
|---|---|---|---|
| burn-in | 2020-02-01 00:00:00.000 (data starts 2020-01) | 2021-01-31 23:59:59.999 | **calibration only** (section 12): the signal and sizing mechanics, the envelope pre-flight under the complete file, the burn-in campaign and its grid. Train data. Not part of the decision window; **nothing seen on it decides anything** except where a kill of section 8 is pre-registered to act on it (E6 on the burn-in grid, section 2), and no run of this document has a window end later than 2021-01-31T23:59:59.999Z. The eleven calibration runs of section 12.1 use 2020-08-01 → 2021-01-31 inside it with a 2,400-bar warm-up (H3's freeze item C13: `run_h3_campaign.py --window burn_in` takes the section 8.1 window, `--start/--end` the calibration one) |
| **decision window** | **2021-02-01 00:00:00.000** | **2025-05-31 23:59:59.999** | the **decision** window: every criterion of section 8 is evaluated here and only here; 37,944 hours, 1,581 decision days; it spans the train split (to 2024-01-31) and the whole validation split (2024-02-01 → 2025-05-31) of `config/splits.json`, so every decision-window trial is validation-reading and counts (rule R1). What has been seen on it by H3 and H1 is section 0's disclosure |
| test | 2025-06-01 00:00:00.000 | 2026-10-15 23:59:59.999 | confirmation only, opened once program-wide; **locked** |

**Warm-up.** Decision-window runs use the harness default of **8,760 bars** (365 days before 2021-02-01, from
2020-02-01): it covers the 60-day universe history, the signal's 23 completed days, the 30 decisions of the volatility
estimator, the 2,880 bars of the BTC classifier and the 365-day trailing median of the funding regime. The decisions
are identical for any warm-up of at least 100 days (the burn-in runs used 2,400 bars; section 12), because nothing
before the 60-day history and the 30 basket returns reaches a decision; the regime labels of section 4 need the full
warm-up to be present from the first in-window day.

**Single-opening rule (program-wide; `docs/BACKTEST_PROTOCOL.md` §5, E-38).** The test split is opened exactly once, for
exactly one configuration, by whichever family first passes its validation criteria; after that opening no family opens
it again (`config/test_split_opened.json`; H3 did not open it, `docs/decisions/gate_c_h3.md`). Within H4 the candidate
under the H1 rule is the one variant of the campaign, H4a at the primary configuration, if it passed every criterion of
section 8 (H4b being killed on the burn-in, section 9). If it did not, the test split is not opened for H4. On the test
split T13 applies (section 8). Mechanics: the loader and the harness refuse any window touching the split unless
`--unlock-test` is passed **and** this document exists **and is frozen** (`registered_utc` set; a draft cannot unlock,
`cts/backtest/splits.py::document_is_draft`, tested for this file) and, at Stage 5, its hash equals
`config/preregistration_h4.json`.

**The split lock of every H4 run before the freeze — enforced in code, not only by policy.** While this document was a
draft (`registered_utc` unset), both harnesses refused, before registration, any trial under `H4` or `H4-dev` whose
window intersects the validation split (`cts/backtest/splits.py::guard_family_may_register`,
`UnfrozenPreregistrationError`, named after the document and the freeze; `tests/test_h4_preregistration.py` runs a
fixture inside the validation split against a draft copy of this file and asserts that no row and no run directory is
written); train-only windows were admitted. E-51 found that the guard did not restrict `H4-dev` while no document existed (a train-only read
of 2021–2024 would have registered without complaint, E-51 hand-over item 5); the E-52a skeleton closed it, and both
E-51 runs end 2021-01-31T23:59:59.999Z by the window-end discipline. So no window end later than 2024-01-31T23:59:59.999Z
was possible before the freeze, and for calibration none later than 2021-01-31T23:59:59.999Z by this document's rule;
the freeze checklist still asserts that every one of the 83 `H4-dev` rows has `reads_validation = 0` and that window
end. A withdrawn family's document governs nothing and the harnesses refuse every trial under it (`WithdrawnFamilyError`).

---
## 7. Risk envelope (H3's `config/risk/h3.yaml`, carried over unchanged; proposal §7 item 5)

> **Decided by the user on 2026-11-04 (`docs/decisions/h4_freeze.md` A1, option (i), with σ_target).** The envelope is
> H3's complete file, carried over unchanged. What is new is that one of its limits — the correlated-exposure factor of
> section 7.4 — **acted on the momentum book on the burn-in**, which the user confirmed as a stated fact, not as a reason
> to change a value: the envelope doing what it was calibrated to do, recorded on every decision.

Every value below is pre-registered in `docs/HYPOTHESIS_H3.md` §7, hashed into every H4 trial through
`config/risk/h3.yaml` (hash `50a66f00…`; the file equals the `h4.envelope` block of section 8.1, which equals H3's
`h3.envelope` block — both tested), and never tuned per trial. The loader accepts the nine Phase-1 keys, the two
resumable-halt keys and the eight Phase-2 keys of sections 7.2–7.6 (`cts/config/loader.py` `PHASE2_RISK_LIMIT_KEYS`;
`docs/RISK_POLICY.md` §8); **`config/risk/h3.yaml` is complete** and never changes after H3's freeze. The readings E-45
fixed where H3's §7 left room were confirmed by the user at H3's freeze (`docs/decisions/h3_freeze.md` B1–B5) and bind
H4 unchanged. Decision-window runs pass the exchange step sizes (section 3.3); the burn-in references of section 12 ran
without them. **No development stage recurs for H4**: `config/risk/h3_dev.yaml` was used by the two E-51 integration
runs before this document existed and by nothing in section 12; every calibration and campaign run of E-52a ran under
the complete file, so the pre-flight H2 §7.4 and H3 §12.3 asked for is every run of section 12 (section 7.7, section
12.3).

**Calibration procedure (plan H.4, as applied here).** H3 §7 calibrated each limit for this universe at this research
scale from its a-priori quantity (the fractions of equity the weights imply at the full factor) and the burn-in maximum
under the primary configuration, with a safety factor of at least 1.2, and pre-flighted the file. For H4 the a-priori
quantities are identical — the same `N`, the same quantile, the same weights `± ½ / k`, the same σ_target — so steps (1)
and (3) of H.4 give the same values, and what remains is step (2) and (4) for a momentum book: measure each limit's
quantity under the complete file on the burn-in and count every action (section 12.3). The file is not changed for
H4: proposal §7 item 5 recommends carrying it over because a different envelope is a different family, and this
document records where it acts rather than moving it.

### 7.1 Drawdown halt with resume, permanent stop, daily loss (the H2 design, `docs/HYPOTHESIS_H2.md` §7.2)

| Element | Pre-registered rule (H3 §7.1) | Value in `h3.yaml` |
|---|---|---|
| Halt trigger | equity drawdown ≥ **15 %** from the reference peak (the running maximum since the run start or the last resume), evaluated at every close on the portfolio equity | `drawdown_halt_pct 15.0` |
| On halt | flatten every position with reduce-only intents at the next open; state `HALTED`; `halt_until = halt close + 48 h`; no opening or increasing intent while halted; reduce-only exits pass | `drawdown_halt_cooldown_hours 48` |
| Resume | at the first close at or after `halt_until` the state returns to active and the reference peak is reset to the equity at that close; the strategy's next decision may re-enter | (E-33 semantics) |
| Permanent stop | equity drawdown ≥ **25 %** from the all-time peak (never reset): flatten, `STOPPED`, no resume in a backtest; operator-only in paper/live (plan H.5) | `drawdown_stop_pct 25.0` |
| Daily loss | ≥ **3 %** of start-of-day equity: flatten, no new exposure until the next UTC day | `max_daily_loss_pct 3.0` |

Values and why: H3 §7.1 (15 % and 25 % are H1's halt and the T9 budget; the 48 h cooldown is the plan's operator-review
window; under the null the halt is a 1.44 σ√T event at σ_target 5 % and the stop a 2.40 σ√T one, section 3.2). Burn-in
(`outputs_e52.txt` (A), (B); `campaign_e52.txt`): **no halt, no resume, no stop and no daily-loss flatten for any momentum
run** on the six months at σ_target 5 % and 3 %, nor on the twelve-month campaign (`halts 0`, `resumes 0`, `stopped
false` for H4a and H4b); the σ 8 % sensitivity took twelve daily-loss flattens on six months (section 3.2). `market_ew`
at full gross under the complete file was **halted once, resumed after 48 h and then permanently stopped** on the six
months (−11.08 %, drawdown 25.07 %; 3,930 of its 4,090 refusals are `stopped`) and stopped again on the twelve-month
campaign (drawdown 26.0 %) — the fate it met on the decision window (section 0): the passive full-gross long of this
universe has not survived this envelope on any window the program has run it. `btc_buy_hold` took 8 daily-loss
refusals and one flatten on the six months (its notional drifts with the price; H3 §12.5 item 2).

### 7.2 Per-asset, order, gross and minimum-order limits (in `h3.yaml`)

| Limit | Rule (H3 §7.2) | Value | H4 on the burn-in (section 12.3) |
|---|---|---|---|
| per-asset cap | position notional of one symbol ≤ **15 % of equity**; the cap in force is the smaller of the fixed value at the research scale and the fraction of current equity (B1), halved while the abnormal-volatility limit is active; an opening intent above it is reduced and recorded | `max_position_notional_usd 1500`, `per_asset_fraction_of_equity 0.15` | a-priori 1/12 of equity per name at the full factor for `N = 30` (8.3 %), 1/8 for the grid's `N = 20` (12.5 %), as H3; at the momentum book's factor of 0.126 a name is 1.05 % of equity by construction (section 3.3), far below the cap; **0 reductions** on every momentum run (no `reduced` refusal; `outputs_e52.txt` (B)) |
| order cap | one order ≤ the per-asset cap | `max_order_notional_usd 1500` | a leg name enters in one fill; 0 reductions |
| gross cap | Σ \|position notional\| ≤ **1 × equity** | `max_leverage 1.0` | Phase-1 rule; 0 reductions (the gross reached 27 % of equity at most, 42 % at σ 8 %) |
| minimum order | order ≥ **10 USD** | `min_order_notional_usd 10` | section 3.4: 239 refusals (H4a) / 303 (H4b) on the six months |
| funding cap | no opening of same-direction exposure at a settlement rate above **0.3 %** | `max_funding_rate_abs 0.003` | **0 refusals** for H4a and H4b on the burn-in (the long leg of a momentum book can meet it when a winner's rate sits at the cap; it did not here); 1 + 1 for `naive_momentum`, 4 for `market_ew` |
| abnormal volatility | no new exposure while the 24-bar realised volatility exceeds **3 ×** its causal 720-bar baseline | `max_realized_vol_multiple 3.0` | 18 refusals (H4a), 21 (H4b) on the six months |
| stale bars | no new exposure while the symbol's last bar is older than **2** intervals | `stale_bar_intervals 2` | unchanged; the delisting window of 7.6 builds on it |

(`bar_flagged` refusals, the flash-wick rule of the fill model: 31 for H4a and 31 for H4b on the six months.)

### 7.3 Net-exposure drift cap (E-45)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.3 and its freeze reading (B2).** With the strategy's **target net** Σ of its
target weights × the gross target (0 for H4a/H4b, +gross for the passive longs, Σw × gross for `naive_momentum` and
`naive_carry`): at every decision, after the intents are planned, **|post-exit net − target net| ≤ 10 % of equity** —
the post-exit net being the net the book carries once the plan's reduce-only exits have filled and before its opening
intents — and on a breach the heavier leg's smallest post-exit positions are closed in full, smallest first, until the
bound holds, a position whose full close would overshoot being cut by exactly the excess; a planned increase of a
trimmed name is dropped; nothing is opened. Why: a dollar-neutral book is neutral only at the instant of rebalance;
between decisions the legs drift with their prices, and the skipped dust deltas of section 3.4 — a larger share for the
momentum book than for carry — add to it. Burn-in (`outputs_e52.txt` (B); `gate_report_e52_burnin.json`, `envelope`):
**0 breaches and 0 trims** on every momentum run over the six months and the twelve; the maximum of the post-exit net
drift reached **8.92 % of equity (H4a) and 5.39 % (H4b)** on the twelve-month campaign against the 10 % cap — within 1.1×
of acting, as H3's 9.17 % was — so the limit **will act on some decision-window days**, and every action is recorded
(`allocations.jsonl` `net_drift.trims`, `metrics.json` `net_drift_breaches` / `net_drift_trims`). For the passive long
baselines the drift is zero by definition and the rule never acts. Key in `h3.yaml`: `net_drift_fraction_of_equity_max 0.10`.

### 7.4 Correlated-exposure factor (E-45)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.4 and its freeze reading (B3).** At every decision, with β_i the OLS slope
of symbol *i*'s daily return (between decision closes) on BTCUSDT's over the trailing **30 decisions** (β_i = 1 below 20
pairs or on a flat reference: fail closed; a pair exists only when both closed at two consecutive decisions), the book's
**BTC-equivalent exposure** is `|Σ_i w_i β_i| × gross`, the gross being the σ-targeted gross target of section 3. Rule:
**≤ 10 % of equity**; on breach the gross is scaled down to meet it (`gross = cap / |Σ wβ|`; the weights, hence the
dollar neutrality, are unchanged). Why 10 %: the size of the `btc_buy_hold` baseline, the passive exposure the rule is
supposed to beat; the book may not quietly become it.

**The limit acts on the momentum book.** On the six months of section 12.1 it scaled the gross down **6 times on each
primary run** (6 breaches / 6 scale-downs for H4a and for H4b; the BTC-equivalent exposure reached **11.3 %** of equity
for H4a and **13.5 %** for H4b against the 10 % cap), 18 times at σ 8 % (18.1 %), never at σ 3 % (6.8 %); 19 times for the
twin (15.4 %) and 21 for `naive_carry` (22.0 %); `market_vol_targeted` breached 18 times and was not scaled (passive,
exempt) (`outputs_e52.txt` (B)). H3's pre-flight on the same six months had **0** scale-downs with a maximum of 9.91 %
(`docs/HYPOTHESIS_H3.md` §12.3): a basket long recent winners and short recent losers carries a non-zero `Σ wᵢ βᵢ`
whenever the two legs' 30-decision betas to BTC differ, which the burn-in shows they do, while its ex-post daily β to
BTC is as small as carry's (+0.002, R² 0.001, for H4a on the twelve months; +0.001 for H4b; to the equal-weight universe
−0.003 / −0.002; `gate_report_e52_burnin.json`, `beta`) — the per-decision 30-pair betas are not the ex-post β ≈ 0, as
H3 §7.4 already says. The rule therefore **will act on some decision-window days** of an H4 run, more often than it
did for H3; every scale-down is recorded (`allocations.jsonl` `beta_exposure`, `metrics.json` `beta_breaches` /
`beta_scale_downs`) and the gate reads the count as a registered output (section 8). The value is unchanged (sheet A1,
C3): a scale-down keeps the weights, so it changes how much of the book is held, not what the book is. Keys in
`h3.yaml`: `btc_equivalent_exposure_fraction_max 0.10`, `beta_lookback_decisions 30`, `beta_min_pairs 20`.

### 7.5 Liquidity cap per order (E-45)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.5 and its freeze reading (B4):** an opening or increasing intent's notional
≤ **0.5 % of the symbol's trailing-30-day median daily quote volume** as of `d − 1` (the universe measure of section
1.1); an intent above it is reduced and recorded, one with no measure is refused (`liquidity_measure_unknown`).
H3's measurement applies to the same universe (the cap binds at a scale of the order of 10⁶ USD on the thinnest 2020
names; order / median daily volume at most 3.7 × 10⁻⁵ at this scale); the momentum book's orders are smaller than the
carry book's. **0 reductions and 0 refusals** under this rule on every run of section 12 (no `reduced:liquidity_cap` or
`liquidity_measure_unknown` among the refusal reasons, `outputs_e52.txt` (B)). Key in `h3.yaml`:
`liquidity_cap_fraction_of_median_daily_volume 0.005`.

### 7.6 The delisting rule (E-43's forced close; the E-45 delisting window; renames)

**Unchanged from `docs/HYPOTHESIS_H3.md` §7.6**, which states the rule, its non-causal component and the causal
delisting window in full: a symbol whose loaded bar stream ends inside the run is closed by the venue at its **last
traded bar** at `close × (1 ∓ 2 × s)` (twice the modelled slippage), the taker fee charged, a `forced_close` audit line
and a `forced_closes.jsonl` row written (`delisted` when the registry has a delisting instant, `data_ends` otherwise), no
further intent accepted, the name leaving its leg at the next decision; the harness closes it there because it *knows*
no later bar exists (an ex-post fact, stated honestly); the causal **delisting window** (E-45) limits *new* exposure
from the first close at which the last settlement is older than 2 × its declared interval, or the last 24 hourly bars
all have zero volume, or the last bar is stale, and closes a held position reduce-only at the next open; the registered
sensitivity E9 quantifies the forced closes and kills on their contribution (section 8). Renames (`EOSUSDT → AUSDT`
2025-05, `MATICUSDT → POLUSDT` 2024-09, `FRONTUSDT` 2024-08; `config/symbol_registry.csv`): the old name is closed as
`data_ends` at its last traded bar and the new name enters the universe by the ordinary rule after 60 days of its own
history; no position is carried across a rename. All three fall inside the decision window and the analytics link an
old and a new name side by side (`delisting_sensitivity`; `renames_in_run` is recorded on every burn-in campaign run).

For a momentum book the rule matters on the short leg: a name whose data is about to end is, as a rule, a recent loser.
**Burn-in count (section 12):** `LENDUSDT` (reason `delisted`, closed at its last traded bar 2020-10-09 23:59:59.999 UTC,
the LEND → AAVE migration; 528 placeholder bars cut) was held **short** by every momentum run of section 12.1 at that
bar — one forced close each for H4a, H4b, the twin and the sensitivity runs (`outputs_e52.txt` (A)) — and its whole net
on the twelve-month campaign is **+19.67 USD for H4a (1.4 % of |net|; the forced fill's own trade +9.11) and +15.75 USD for
H4b (1.3 %)**, far below E9's 25 %; the delisting window opened on no run (`delisting_window_entries 0`; the same
timing as H3 §12.3 found: the last settlement was 8 h old at the last traded bar). Keys in `h3.yaml`:
`delisting_missing_settlement_intervals 2`, `delisting_zero_volume_bars 24`, `stale_bar_intervals 2`.

### 7.7 What the calibration runs actually ran under

Every run of section 12 — the eleven calibration runs of 12.1 and the 70 trials of the burn-in campaign of 12.2 — ran
under **`config/risk/h3.yaml` complete** (`50a66f00…`; every key of 7.1–7.6 explicit) and
`config/execution/h3_research.yaml` (`27776295…` at 1×, `7cfc9cd7…` at 2×; the campaign's 0.5× and 3× files at their
hashes), with the exchange step sizes **off** (the references stay as run; a decision-window run passes the flag,
section 3.3). There is no `h3_dev.yaml` run in the record: H3's two-stage calibration (development file, then pre-flight
under the complete file) does not recur, so the pre-flight is the record itself, and section 12.3 counts every action
of a 7.1–7.6 limit on every run. The limits that acted in the H4a run at 1× on the six months: 239 refusals below the
10 USD minimum, 31 on flagged bars, 18 for abnormal volatility, 15 participation-cap clips, **6 scale-downs of the
correlated-exposure factor**; 0 halts, 0 resumes, 0 stops, 0 daily-loss flattens, 0 per-asset or leverage reductions,
0 funding-cap refusals, 0 net-drift trims, 0 liquidity reductions, 0 delisting-window entries, 1 forced close
(`LENDUSDT`). H4b at 1×: 303 / 31 / 21 / 6 / 6 and the same zeros. The two E-51 integration runs ran under
`config/risk/h3_dev.yaml` (`63ac4d0b…`) before this document existed; they are disclosed in section 0 and are not part
of the record of section 12.

---
## 8. Frozen acceptance thresholds, kill experiments and registered diagnostics (plan G.6, J)

All criteria are evaluated on the **decision window, net of costs at 1×**, on **hourly simple returns of the
portfolio equity curve** `r_t = E_t / E_{t−1} − 1`, annualised with 8,760 periods; "Sharpe" means the naive annualised
Sharpe, the Lo (2002) Sharpe is reported alongside, and the stationary bootstrap (block ≥ 2 × the settlement interval
in bars = 16, cross-checked at 24 and 168, 2,000 replications, seed 20261017) carries the dependence — exactly
`docs/HYPOTHESIS_H3.md` §8. The thirteen criteria keep H1's values; the four restatements for a portfolio (T4, T6, T9,
T8's second family) are H3's, each at least as demanding as H1's, with **T6's comparators and T13's baselines named
for H4** (`market_ew` and `naive_momentum`; `market_ew` and `flat`). `cts/validation/gate.py` refuses a non-H1
document that is looser on any H1 criterion or kill level (`looser_than_h1`; `tests/test_h4_preregistration.py` asserts
it for this file and that every other threshold equals H3's).

| # | Criterion | Frozen value | Restatement for H4 and why it is not looser |
|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | as H1 |
| T2 | deflated Sharpe p-value, trial count by rule R1, variance by rule R2 | < 0.05 if the final program-wide count is ≤ 100; **< 0.01 if > 100** | as H1; the count starts at 87 (below), so **every H4 gate evaluation that can end in anything but a FAIL is at 0.01** |
| T3 | PBO (CSCV, S = 16), where a configuration is *selected* | < 0.30 | not applicable on the pre-registered-defaults path (the grid is never a selection); applies if a grid is ever used to choose, which section 2 forbids |
| T4 | activity | **≥ 100 decision days with a full book (section 1.5) AND ≥ 500 closed symbol-trades** in the decision window | H3's restatement (five times H1's count on the rule's own unit); the buffered variant's full book is "at least `k` per leg", read from the class. Burn-in: 156 / 568 (H4a) and 240 / 317 (H4b) on twelve months — the second count scales with the window |
| T5 | cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×) and Sharpe(3×) > 0 | as H1 |
| T6 | baseline superiority | net Sharpe above **`market_ew`** and above **`naive_momentum`**; the bootstrap 95 % CI of the Sharpe difference versus **`naive_momentum`** excludes 0 | H3's restatement with H4's comparators: the passive exposure to the same universe and the mechanistic twin without the ranking; the CI is against the twin, as H1's was against Donchian and H3's against `naive_carry`, so that the ranking itself is what must be distinguishable. The CI versus `market_ew` is reported as a diagnostic |
| T7 | plateau score over the 18-point decision-window grid of the variant | > 0.8, no adjacent drop > 30 % of the grid maximum | as H1 on H4's grid (section 2; the primary is not a grid point, stated there) |
| T8 | regime slices (`UNKNOWN` excluded) | market regimes: Sharpe ≥ 0 in ≥ 3 of 5, none below −0.5; **and** funding regimes: Sharpe ≥ −0.5 in both and ≥ 0 in at least one | H3's restatement: H1's rule on the BTC classifier plus the funding family of section 4.2, strictly more demanding; the funding family is evaluable for a momentum run through the `funding_per_day` record (section 4.2) and blocks a PASS where it is not |
| T9 | max-drawdown bootstrap 95th percentile | **below 25 % of capital under both readings of the paragraph below** | H3's restatement: H1's USD reading *and* the returns reading |
| T10 | inverted-signal sanity | the direction-inverted variant's CI lower bound must not be > 0 | as H1 (short the top quantile, long the bottom; `params.invert_direction`, H3's freeze item C11) |
| T11 | minimum backtest length (Bailey–López de Prado) with R1's `N` | ≤ 37,944 h (the decision window) | as H1 |
| T12 | walk-forward (Gate D) | SD/mean of window Sharpe < 0.5; corr(window index, Sharpe) > −0.3; ≥ 60 % of windows positive | as H1; the windows are the five calendar years of section 4.3 |
| T13 | test split (opened once, section 6) | net Sharpe > 0 **and** above **`market_ew`** and **`flat`** on the test period | H3's restatement (the passive exposure of the universe replaces BTC's) |

**Rule R1 — the deflation count never resets.** `N` for T2 and T11 is `count_all()`, the number of validation-reading
trials in the registry across all families at the moment the gate is evaluated: **87** before any H4 decision-window
run — the 39 at the H3 freeze (`docs/HYPOTHESIS_H3.md` §8), the failed first attempt of the H3 campaign
(`docs/HYPOTHESIS_H3_ERRATA.md` E4, `config/registered_trials_h3_decision_2026-10-30.json`) and the 47 rows of the H3
decision campaign (`config/registered_trials_h3_decision_2026-11-03.json`; `docs/decisions/gate_c_h3.md` §1) — and
section 8.1 `count_all_at_draft` records it. Every decision-window trial of section 9 adds one, crashed runs and retries
included; the 83 train-only `H4-dev` rows of section 0 never enter it (`tests/test_h4_preregistration.py`).

**Rule R2 — the variance comes from comparable trials.** `V` is the sample variance of the annualised naive Sharpes of
the validation-reading trials, across families, whose window is H4's **full decision window**. Unlike H3, which had no
such trial before its own decision runs and pre-registered a fallback, **H4 has `V` from its first gate evaluation**:
the 46 completed H3 decision-window rows share the window (the 47th, the crashed grid trial, records no Sharpe), and
their realised spread is **sd 0.63 per year** (from 0.00 for `flat` to 1.99 for the best 0.5× re-run;
`power_dsr_h4_e52b.txt` (C), computed from the committed row file; `docs/decisions/gate_c_h3.md` §5 reports the same
0.63 at H3b's E7). Every H4 decision-window trial joins the set and moves `V` — the decision run and its re-runs, the
twin, the grid points; a grid of 18 points around a Sharpe near 2.5 would raise it — and the gate inputs
record the trial ids behind the `V` they used (`variance_trial_ids`). The fallback of H3 §8 (all validation-reading
Sharpes, never a PASS) is retained in the evaluation rules for completeness (section 8.1 `dsr_variance_fallback`) and
cannot be reached for H4 while the H3 rows exist.

**Kill experiments and their levels (plan J; H3's nine kept, E3 read as H1 does).** Where J states a looser kill level
than the acceptance threshold, both are recorded and both hold.

| Kill | Rule | Level |
|---|---|---|
| E0 harness sanity | (a) the adopted `btc_buy_hold` row's net PnL within 0.01 % of a hand calculation from the kline closes and the funding rows — **already passed on the row H4 adopts** (`docs/decisions/gate_c_h3.md` §2: 10,596.33 USD to 0.0 of capital, 4,742 funding events) and cited; (b) the funding received and paid of the **H4a decision run** tie to Σ rate × notional-at-the-mark per settlement on BTCUSDT, ETHUSDT and the alt with the most settlements in a leg, two settlements per symbol recomputed by hand from the raw funding file and the mark close; (c) the price / funding / fee reconstruction of the decomposition ties to `metrics.json` to the cent. Spends no trial of its own. Must pass before anything else is believed. Burn-in: (b) and (c) pass on every run of section 12 (0 identity mismatches over 6,372 settlements for H4a at 1×; `outputs_e52.txt` (C)) | — |
| E1 | T4 restated | < 100 full-book days or < 500 closed symbol-trades |
| E2 cost domination (**first after the decision runs**; a daily rule's turnover is its main risk, though half of carry's for this signal, section 3.4) | net Sharpe ≤ 0; or gross − net Sharpe > 0.5 (gross = fees and recorded slippage added back, funding kept); or expectancy as a ratio of sums below the 1× round-trip cost | `e2_gross_minus_net_sharpe_max 0.5`; `e2_expectancy_ratio_of_sums_min 0.0012` (0.12 % of entry notional) |
| **E3 under H1's reading** (`docs/HYPOTHESIS.md` §8; `docs/BACKTEST_PROTOCOL.md` §7; `cts/research/experiments.py::e3_funding_h1_reading`) | **(a)** funding paid consumes more than 50 % of the gross PnL (evaluated when the book paid on net); or **(b)** structurally on the paying side: net funding paid > 0 **and** paying at ≥ 50 % of the in-position settlements. **H3's restatement does not apply** — "net funding received > 0" and "the price PnL consumes no more than half of the net funding" test whether a carry book collected carry, and a momentum book does not claim to; its risk is the opposite one, that it pays carry structurally because its long leg holds the winners that carry positive funding (proposal §5). The two H1 rules are what that risk needs; section 8.1 carries them as `e3_funding_share_of_gross_pnl_max` and `e3_paying_settlement_share_min` (H1's constant, written explicitly) and omits H3's two keys, which the gate and the campaign runner check (`family_spec_for`) | `e3_funding_share_of_gross_pnl_max 0.5`; `e3_paying_settlement_share_min 0.5` |
| E4 | T6 | — |
| E5 regimes | positive in only one market regime and below −0.5 in another (H1); or positive in only one funding regime and below −0.5 in the other; or **net PnL positive in only one of the five calendar years** (section 4.3) | `e5_min_positive_calendar_years 2` |
| E6 plateau | plateau score < 0.6 or any cliff, on the burn-in grid (kill only; **already evaluated for both variants**, section 2) and on the decision-window grid | `e6_plateau_score_min 0.6` |
| E7 | T1, T2, T10, T11 | — |
| **E8 concentration** (H3 §8; audit item 3) | precondition: net PnL > 0. Rank the per-symbol nets (price + funding − fees) in **descending algebraic order**; the "top three" are the three largest; `top3 = Σ` of those three. Kill if **`top3 / net > 0.5`**, or if **`net − top3 ≤ 0`**. For a momentum book this is the kill proposal §5 names as real: the legs hold the names that moved most, and on the twelve-month burn-in three names (VET, ADA, LINK) were 74 % of H4a's net and 76 % of H4b's (section 12.2) | `e8_top3_share_of_net_pnl_max 0.5`; `e8_net_pnl_without_top3_min 0.0` |
| **E9 delisting dependence** (H3 §8; audit item 4) | `contribution = Σ` of the forced-closed names' per-symbol nets, **signed**; `share = contribution / \|net\|`. Kill if **`share > 0.25`**, or if **`net − contribution ≤ 0`**. A negative contribution never fires the share rule. For a momentum book the forced-closed names are, as a rule, shorts (section 7.6); the burn-in's one forced close contributed +1.4 % / +1.3 % | `e9_net_pnl_without_forced_closed_min 0.0`; `e9_forced_closed_share_of_net_max 0.25` |

**Registered diagnostics (computed outputs of the E-46 analytics, carried into the gate inputs' notes by the campaign
runner; interpretation pre-stated, never post hoc).** The analytics are H3's (`cts/analytics/h3.py::analyze_h3_run`:
`decomposition`, `concentration`, `delisting`, `t9`, `funding_regime`, `calendar`, `envelope`, `beta`), applied to an
H4 run unchanged except where this section says how a reading differs for a momentum book; the burn-in outputs are
`docs/HYPOTHESIS_H4_calibration/outputs_e52.txt`, `campaign_e52.txt` and `gate_report_e52_burnin.json`.

*T9 semantics.* **Unchanged from `docs/HYPOTHESIS_H3.md` §8 and its freeze decision (A3 / C1):** T9 measures reading (a),
the bootstrap 95th percentile of the maximum drawdown of resampled paths of the rule's hourly outcome with no halt in
the paths, under both quantities — (a1) hourly **USD PnL** resampled and summed from the initial equity, as a fraction
of the initial equity; (a2) hourly **returns on equity** resampled and compounded, as a fraction of the running peak —
and **both must be below 25 %**; reading (b), the observed maximum drawdown of the halted path with the halts, resumes
and stops, is a diagnostic; a gap between (a1) and (a2) beyond 5 points of capital is reported as "drift-dependent";
the drawdown bootstrap resamples the outcomes between consecutive closes of the window, the Sharpes keep the protocol's
series with `E₀` = the initial equity. Burn-in (twelve-month campaign; `gate_report_e52_burnin.json` `t9`): H4a (a1)
**6.49 %**, (a2) **5.82 %**, (b) 3.99 % with 0 halts; H4b 6.34 % / 5.76 % / 3.56 %; block 16, cross-checks at 24 and 168
within 0.7 points; not drift-dependent.

*Per-leg and funding-versus-price decomposition.* Defined exactly as H3 §8 (the reference reconstruction
`docs/decisions/status_audit_2026-10-23_evidence/attribution.py`, implemented in `cts/analytics/decomposition.py`):
per symbol and bar, price PnL from the position carried and the bar's fills, the leg of a bar the sign of the position
after its fills, funding per settlement signed by the position, fees by the leg of the fill's bar; registered outputs
for each leg and in total: price, funding (received and paid separately), fees, net, the funding share of net, and the
sums must tie to `metrics.json` to the cent, which every run of section 12 does. **Pre-stated interpretation for a
momentum book:** the label "long-leg price, not carry" (funding share of net below 25 % and the long leg's price PnL
more than half of net) is **the expected description of a momentum book**, not a finding — both variants carry it on
the burn-in (funding 8 % of net) and will carry it on any decision-window result that passes E3; a PASS is reported
with it, and the label changes nothing. The quantities E3 reads are registered next to it: funding paid, funding
received, the paid share of gross PnL, the share of in-position settlements at which the book paid (burn-in: paid
187.72 USD against 307.93 received over twelve months for H4a, paying at 41.7 % of 9,144 in-position settlements; H4b
232.70 / 329.04, 42.7 % of 13,257; `campaign_e52.txt` E3).

*Concentration.* E8 is the kill; the diagnostics are H3's: the per-symbol net table (top 8, bottom 5); the Herfindahl
index of |net| by symbol and its inverse (effective names; burn-in 17.4 for H4a, 19.5 for H4b on twelve months;
pre-stated interpretation: below 10 is "concentrated"); and the **one-sided names** (held on one side for ≥ 90 % of
their held bars and contributing ≥ 10 % of |net|), each a "single-name directional bet". **For H4 the one-sided names
are never read as "the long leg is a reversal of sold-off names"** — that label, which H3 §8 registered for a carry
book, is mechanical for a long-only book (section 0 item 2) and meaningless for a momentum book whose long leg is
winners by construction; the analytics still print it for the long-only baselines, where it carries no information
(`campaign_e52.txt`, the `market_ew` row), and it is not among the labels of a momentum run (burn-in: `one_sided` empty
for both variants).

*Delisting sensitivity.* As H3 §8: the forced closes with symbol, reason and instant, their fills' PnL, the forced-closed
names' per-symbol nets, their signed sum (E9's `contribution`), its share of |net| and the net without them; the rename
pairs of the run. Pre-stated interpretation: a positive share above the E9 level is "delisting-dependent" and fires the
kill; a negative contribution fires nothing; a PASS carries the share in its label.

*Other registered outputs.* The funding-regime labels per decision day (section 4.2) and the per-year
table (section 4.3); `capacity_limited`, the clipped notional and its share of the traded notional (section 3.5; 11.7 %
on the twelve-month burn-in for H4a, a number to watch on the decision window); the net-drift and BTC-equivalent
exposure series of section 7.3–7.4 with the number of decisions at which each limit acted (**the scale-down count is
expected to be non-zero for H4**, section 7.4); the dust skips and their total (section 3.4); the halts, resumes and
stops; the ex-post β of the daily portfolio return to BTC and to the equal-weight universe, per leg and in total.

### What these thresholds can and cannot detect on this window (power statement, a priori; `N` = 87 at the freeze, > 100 at every gate evaluation that follows a grid)

The decision window has 37,944 hourly bars (4.33 years). The standard error of an annualised Sharpe on it is about
√(8,760 / 37,944) ≈ **0.48** (iid approximation; H1's and H3's bootstrap widths were consistent with it). Before any H4
decision-window run, recomputed from `cts/validation/dsr.py` with rule R2's realised `V` and H3b's decision-window
moments (skew −0.13, kurtosis 15.8 as `sample_moments` reports it; the normal case differs in the second decimal) —
`docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py`, `power_dsr_h4_e53.txt` (E-52b's `power_dsr_h4_e52b.txt` with the
decided budget's counts added, every other line unchanged); the H3 document's figures at N = 72 and 119 are reproduced
exactly as the check, and so is proposal §1's table:

| Criterion | Net annualised Sharpe the variant needs on the decision window |
|---|---|
| T1 (CI lower bound > 0) | above ≈ **0.94** |
| T2 at **N = 87** (no new trial; p < 0.05) | ≈ 2.03 if the full-window spread is sd 0.50, **≈ 2.36 at the realised sd 0.63**, 3.28 at sd 1.00 |
| T2 at **N = 95** (87 + the 8 trials of a campaign without a grid; p < 0.05) | 2.05 / **2.38** / 3.31 — a count no gate evaluation that can PASS ever sees, since T7 needs the grid |
| T2 at **N = 101** (the first count above 100; **p < 0.01**) | 2.39 / **2.72** / 3.66 |
| T2 at **N = 113** (87 + 26, one grid; p < 0.01) | 2.41 / **2.74** / 3.70 |
| T2 at **N = 114** (87 + the maximum of section 9; p < 0.01) | 2.41 / **2.74** / 3.70 |
| T2 at N = 135 (for reference; p < 0.01) | 2.44 / 2.78 / 3.76 |
| T11 (MinBTL ≤ 37,944 h) | above ≈ **1.19** at N = 87, 1.21 at 95, 1.24 at 113 and 114 |
| no deflation at all (PSR against 0) | above 0.79 |

The expected maximum Sharpe of `N` unskilled trials at the realised spread is 1.57 at N = 87 and 1.63 at N = 114; H3b's
1.84, the best decision-window result the program has produced, failed T2 at N = 87 (p = 0.285) and would fail it at
every count above. T2 is therefore the tallest hurdle under any count, and higher for H4 than it was for H3: **a PASS
needs a net Sharpe of about 2.4 to 2.75 on 4.3 years** unless the H4 trials themselves disperse less than the H3 rows
did (they move `V` too, rule R2). A true Sharpe between 0.94 and that requirement passes T1 and, above ≈ 1.2, T11, and
fails T2 with high probability — the INCONCLUSIVE band of section 11, which is where section 0's prior puts most of
the probability if the effect exists at all. The burn-in's point estimates (2.6 for H4a and 2.4 for H4b on six months,
standard error ≈ 1.4; 2.7 and 2.5 on twelve, standard error ≈ 1.0; the burn-in campaign's own E7 found T2 p = 0.13 and
0.18 at N = 87 against the twelve-month runs, `campaign_e52.txt`) are not evidence about any of these.

### 8.1 Machine-readable copy (parsed by `cts/validation/hypothesis_doc.py`; the gate refuses this family if any H1 criterion or kill level is looser; a test asserts the strategy YAMLs equal `primary_params` and `config/risk/h3.yaml` equals `h4.envelope`)

```yaml
hypothesis_family: H4
registered_utc: "2026-11-04T21:54:49Z"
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
  universe_top_n: 30
  universe_trailing_days: 30
  universe_min_history_days: 60
  universe_min_window_obs: 20
  entry_quantile: 0.2
  exit_quantile_h4a: 0.2
  exit_quantile_h4b: 0.4
  gross_fraction: 1.0
  sigma_target_annual: 0.05
  vol_lookback_days: 30
  warmup_gross_fraction: 0
  annualisation_days: 365
  min_notional_default_usd: 5
grid:
  lookback_days: [7, 14, 28]
  universe_top_n: [20, 30, 40]
  leg_quantile_pct: [20, 30]
grid_fixed: {signal_skip_days: 1, h4b_exit_quantile: min_2x_entry_0.5, primary_lookback_is_a_grid_point: false}
unit_notional_usd: null
initial_equity_usd: 10000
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
  baseline_superiority: [market_ew, naive_momentum]
  sharpe_difference_ci_excludes_zero_vs: naive_momentum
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
  test_split_above_baselines: [market_ew, flat]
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
  variants_at_defaults: 1
  baselines: 1
  baselines_adopted: 5
  cost_sensitivity_reruns_max: 6
  cost_sensitivity_reruns_detail: {decision_runs: 3, naive_momentum: 3, adopted_baselines: 0}
  inverted_signal_max: 1
  regime_gated_variants_max: 0
  timeframe_trials_max: 0
  grid_points_per_variant: 18
  grid_total: 36
  grid_split: burn_in_then_decision_window
  grid_decision_window_variants_first: 1
  grid_decision_window_variants_max: 1
  planned_total: 8
  planned_total_with_one_grid: 26
  maximum: 27
  ceiling: 60
  count_all_at_draft: 87
  n_at_gate: {without_grid: 95, with_one_grid: 113, maximum: 114}
  t2_threshold_at_gate: 0.01
test_split_rule: once_single_configuration_higher_validation_dsr
h4:
  strategies: {h4a: rank_momentum}
  config_files:
    h4a: config/strategies/rank_momentum.yaml
    h4b: config/strategies/rank_momentum_buffered.yaml
    baselines: [config/strategies/flat.yaml, config/strategies/market_ew.yaml, config/strategies/market_vol_targeted.yaml, config/strategies/naive_carry.yaml, config/strategies/btc_buy_hold.yaml, config/strategies/naive_momentum.yaml]
    execution: config/execution/h3_research.yaml
    risk: config/risk/h3.yaml
  execution_flags: {exchange_step_sizes: true}
  universe: {rule: causal_daily_top_n, measure: trailing_30d_median_daily_quote_volume_as_of_d_minus_1, kinds: [perpetual], tie_rule: symbol_name, source: docs/HYPOTHESIS_H3.md_section_1.1_unchanged}
  signal: {definition: close_to_close_return_over_lookback_completed_days_ending_skip_days_before_decision_day, formula: "C(d - 1 - skip) / C(d - 1 - skip - lookback) - 1", lookback_days: 21, skip_days: 1, series: causal_daily_close_of_each_completed_utc_day, missing_day: not_ranked_recorded_no_signal, decision_day_in_signal: never, placeholder_day: observation_of_the_frozen_close}
  legs: {leg_size: floor_q_times_ranked_n, weights: dollar_neutral_half_over_leg_size, long_leg: top_quantile_highest_return, short_leg: bottom_quantile_lowest_return, rule: rank_carry_on_the_negated_signal, both_empty_when_either_empty: true, h4b_membership: strategy_state}
  sizing: {gross_target: equity_x_gross_fraction_x_min_1_sigma_target_over_sigma_hat, sigma_hat: unit_gross_basket_returns_between_decisions, warmup_rule: no_exposure, rebalance_threshold_usd: max_exchange_minimum_10, min_notional_source: config/symbol_universe.csv}
  sigma_target: {value: 0.05, source: carried_over_from_docs/HYPOTHESIS_H3.md_section_3.2, status: decided_by_user_2026-11-04}
  research_scale_usd: {value: 10000, status: decided_by_user_2026-11-04, source: carried_over_from_h3_decided_by_user_2026-10-28, kind: research_setting_not_capital_allocation}
  baseline_sizing: {market_ew: full_gross_no_vol_target, market_vol_targeted: vol_target_0.05, naive_carry: vol_target_0.05, naive_momentum: vol_target_0.05, btc_buy_hold: fixed_fraction_0.10, flat: none}
  baselines_adopted:
    from_family: H3
    record: config/registered_trials_h3_decision_2026-11-03.json
    trial_prefix: h3r2-base
    strategies: [flat, market_ew, market_vol_targeted, naive_carry, btc_buy_hold]
    cost_multipliers: [0.5, 1.0, 2.0, 3.0]
    mechanism: run_h3_campaign.py_adopt_label_equals_trial_id
    new_reads: 0
  baselines_new: {naive_momentum: {trials: 4, cost_multipliers: [1.0, 0.5, 2.0, 3.0], convention: naive_carry_plus_minus_one_over_n_not_dollar_neutral}}
  t6_comparison_set: [market_ew, naive_momentum]
  diagnostic_ci_baseline: market_ew
  e0_hand_check_baseline: btc_buy_hold
  envelope_source: {file: config/risk/h3.yaml, carried_over_from: H3, status: decided_by_user_2026-11-04, dev_stage: none}
  envelope:
    max_position_notional_usd: 1500
    max_order_notional_usd: 1500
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
    reason: a_momentum_book_does_not_claim_to_collect_carry
  decomposition: {reference: docs/decisions/status_audit_2026-10-23_evidence/attribution.py, implementation: cts/analytics/h3.py, ties_to_metrics: cent}
  evaluation_rules:
    dsr_trial_count_scope: all_families_validation_reading
    dsr_variance_scope: full_decision_window_trials_all_families
    dsr_variance_fallback: all_validation_reading_trials_with_sharpe_never_a_pass
    expectancy_definition: ratio_of_sums
    e3_reading: h1
    campaign_order: [E0, decision_runs, E2, E1, E3, E8, E9, baselines, cost_reruns, E4, E5, grid_burn_in, grid_decision_window_one_variant, E6, inverted, E7, gate]
  decisions_pending_user:
    decided_utc: "2026-11-04"
    record: docs/decisions/h4_freeze.md
    accepted_2026-11-03: {spend_validation_reading_trials_on_a_fourth_family: proposal_7_1, family: proposal_7_2_cross_sectional_momentum}
    decided: {sigma_target_scale_envelope: keep_0.05_10000_h3_yaml, budget_shape: h4a_and_twin_27_at_most_h4b_killed_on_the_burn_in_grid, adopt_h3_baselines_and_add_twin: twenty_rows_adopted_twin_added, naive_momentum_convention: plus_minus_one_over_n_not_dollar_neutral, inconclusive_unlock: option_a_paper_12m, primary_configuration_principle: keep_primary_and_grid_axes_primary_off_grid, funding_regime_mechanism: universe_median_funding_rate_per_day_3d, spend_validation_reading_trials: proceed}
  warmup_bars: {decision_window_runs: 8760, calibration_runs: 2400}
```

---

## 9. Enumerated trial budget and campaign order

> **Decided by the user on 2026-11-04 (`docs/decisions/h4_freeze.md` A2, option (i); item 3 of proposal §7).** The rule
> stands: H4b fired E6 on the burn-in grid and spends no validation-reading trial, so the campaign is one variant, H4a,
> plus the `naive_momentum` twin, one decision-window grid and at most one inverted run: **27 trials at most**, `N` ≤ 114.

**Validation-reading trials (every decision-window run; counted in `N` under R1 and against the H4 ceiling; section
8.1 `trial_budget`):**

| Item | Count | Spent when |
|---|---:|---|
| H4a at the primary configuration, 1× | 1 | first; **E0, E2, E1, E3, E8 and E9 are evaluated on this run before anything else is spent** (E0's hand check on `btc_buy_hold` is already done on the adopted row, section 8) |
| Baselines adopted from H3 (section 5): `flat`, `market_ew`, `market_vol_targeted`, `naive_carry`, `btc_buy_hold` at 0.5×, 1×, 2×, 3× | 0 (20 rows adopted) | with the baselines step; **no new read** (`baselines_adopted 5`, `new_reads 0`) |
| `naive_momentum` (the twin), 1× | 1 | only if H4a survives E1–E3, E8, E9 (`baselines 1`) |
| Cost-sensitivity re-runs at 0.5×, 2×, 3× of the decision run and of the twin | ≤ 6 | with the baselines (`cost_sensitivity_reruns_max 6`: 3 + 3; 0 for the adopted rows, whose re-runs exist) |
| **Planned total without a grid** | **8** | `N` at the gate: 87 + 8 = **95** ≤ 100 → T2 at 0.05 — a count only a FAIL can end at (a PASS or an INCONCLUSIVE needs T7, hence the grid) |
| Decision-window grid, 18 points, for H4a (section 2) | ≤ 18 | only after E1–E5, E8, E9 passed; the burn-in grid did not kill H4a; `N` = 113 > 100 → **T2 at 0.01 for every H4 gate evaluation that follows** |
| Inverted-signal run (T10) | ≤ 1 | if H4a reached E7 alive (`inverted_signal_max 1`) |
| **Planned total with one grid** | **26** | `N` = 113 |
| **Maximum** | **27** | `N` = 114 (`grid_decision_window_variants_max 1`; `grid_total 36` in section 8.1 records the burn-in grid as run on the two variants, train-only, of which this budget spends none) |
| **Hard ceiling for H4, all purposes included** | **60** | the registry refuses the 61st validation-reading H4 trial (`trial_budget.ceiling`; `cts/validation/hypothesis_doc.py::trial_ceiling_for`, which binds from the first run, draft or not); the 33 of slack are for crashed runs and retries, which count |

**Why T2 is at 0.01 for H4 and the count 95 is only nominal.** The campaign order below evaluates E7 after the grid and
the inverted run, so the count at which T2 is first read for a surviving variant is 87 + 8 + 18 + 1 = 114 — above 100
whatever the shape of the campaign; and a variant killed before the grid is never read on T2 (sheet B8). Section 8.1
records `n_at_gate` as 95 / 113 / 114 and `t2_threshold_at_gate 0.01`; a campaign that tried to stay at or below 100 (a
9-point grid, no inverted run: 13 trials, zero slack) is possible on paper and not recommended (proposal §7 item 3: one
crash moves the threshold anyway). An early FAIL at E2, E1 or E3 costs H4 one validation-reading trial and leaves `N` = 88
for every later family; an INCONCLUSIVE after a full campaign leaves 113 or 114.

**What the burn-in grid already decided: the family's first pre-registered kill (section 2, section 12.2; sheet A2,
B4).** The burn-in grid of this family has been run: H4a passes E6 on it, H4b fires it (one cliff of 30.4 % of the grid
maximum, from (14, 20, 20) at 2.58 to (28, 20, 20) at 1.77 against the maximum 2.67). Under section 2's rule — a cliff on
the burn-in grid kills the variant — H4b spends no validation-reading trial: the budget is one variant plus the twin,
**1 + 1 + 6 + 18 + 1 = 27 at most** (`N` ≤ 114), and the first row of the table above has one entry. The user confirmed
that reading on 2026-11-04: the rule was pre-registered in H3's text, the grid was run exactly as this section prescribes
from a clean checkout under the frozen envelope, and a re-run reproduces it byte for byte. Not chosen: changing the axes
before the freeze and re-running the burn-in grid (a change of the grid made after seeing it, section 2), and reading the
E-52a grid as development only, which would have spent up to four validation-reading trials on a variant whose burn-in
grid is already known to kill it. The kill is recorded, not recomputed: section 8.1 `strategies` and the campaign plan
name H4a alone (`H4_SPEC`, cross-checked by `family_spec_for`), the campaign's summary states this kill in its wording,
and `config_files.h4b`, `primary_params.exit_quantile_h4b` and the YAML stay the frozen record.

**Train-only trials (registered, `reads_validation = 0`, not counted in `N` or against the ceiling):** the two E-51
integration runs, the eleven calibration runs of section 12.1 and the 70 trials of the burn-in campaign of section 12.2
(made; the 36 burn-in grid points among them), every one of them imported at the freeze
(`config/registered_trials_h4_dev.json`; section 0; sheet D1, D2); any further `H4-dev` development run, which is in the registry before
it starts, like any trial, and ends no later than 2021-01-31T23:59:59.999Z.

**Campaign order (binding; section 8.1 `campaign_order`, H3's; a run spent out of order is a protocol violation
recorded in the errata and still counted):** E0 → the decision run of H4a → E2 → E1 → E3 → E8 → E9 → baselines (adopted)
and the twin with its cost re-runs, the decision run's cost re-runs → E4 (T6) → E5 (regimes, years) → the burn-in grid
(E6 kill only; already evaluated, section 2) → the decision-window grid of H4a → E6/T7 → the inverted run (T10) → E7 (T1, T2, T11) → the gate (`scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H4.md
--hypothesis-id H4`). The runner executes this order from the document (`scripts/experiments/run_h3_campaign.py
--window decision --hypothesis-id H4 --adopt …`, `--dry-run` first; `docs/BACKTEST_PROTOCOL.md` §7), from a clean
checkout of the tagged commit, in its own process session, against the program registry of the main checkout, with
the 4 GiB free-disk pause rule and the audit-log compression of the H3 campaign (`docs/decisions/gate_c_h3.md` §6; sheet
D4). A full-window run of 237 symbols took 37 to 106 minutes on this machine in the H3 campaign and wrote about 0.6 GB;
the 27 runs at most are about 25 hours of computation. What INCONCLUSIVE means and unlocks is section 11.

---

## 10. What is deliberately *not* decided here

The base fee level (configuration, 0.04 % taker, verified against the exchange before the gate, as H1 §10; a
correction re-runs the family and never changes a ratio of section 8); real capital and the user's risk tolerance (plan
L.15; 10,000 USD and 25 % are research settings, section 3.3); any change to the signal (the lookback, the skip, a
volatility-scaled or a rank-transformed return), the universe rule, the quantiles, the volatility target, the regime
definitions, the baselines or the envelope (each a new family); time-series momentum per symbol (the credible
alternative proposal §2 did not recommend first); a carry derivative or a combination of carry and momentum (not
offered: every such family would be designed on the data it is judged on, proposal §2); whether a fifth family follows
H4; the literature review that section 0's prior declines to assert; impact beyond the 2 bp allowance (plan L-18);
whether the carried-over envelope is right for real capital (it is calibrated for the research scale on H3's burn-in
and measured on H4's; H.4 after a PASS recalibrates from the accepted curve); the paper path of section 11, built only
if the outcome that needs it occurs.

---

## 11. Interpretation of outcomes

Three outcomes are possible for each variant, decided by `scripts/acceptance_gate.py` with this document and recorded
in `docs/decisions/gate_c_h4.md`:

- **PASS** — every criterion required at Gate C passes (T1, T2, T4–T11; T7 from the decision-window grid; T8 on both
  regime families; T3 not applicable on the defaults path) and no kill of section 8 fired. Gate C is passed for H4;
  Stage 5 is unlocked for the passing configuration; the test split is opened once under section 6. A PASS carries the
  labels of the registered diagnostics ("long-leg price, not carry" is expected and uninformative for this family,
  section 8; "delisting-dependent" is impossible, E9 would have killed).
- **INCONCLUSIVE** — T4, T5, T6, T7, T8, T9 and T10 pass, every kill of section 8 is passed (E8 and E9 included), the net
  Sharpe is positive, but at least one of the power-limited criteria T1, T2, T11 fails. This is a valid negative-by-power
  result: the window cannot establish the edge at the pre-registered confidence — and section 8's power statement says
  it is the realistic positive outcome of this family (T2 at 0.01 needs about 2.4 to 2.75). Nothing in sections 1–10 is
  revisited. What it unlocks is the block below.
- **FAIL** — any other outcome (a kill at E1–E9, including E6 on the burn-in grid, or T4–T10 failing). H4 is closed.

As in H1 §11 and H3 §11, if H4 fails and a baseline *under the H3 envelope* passes the same gates on the decision
window, that baseline becomes the primary candidate and inherits the protocol; the adopted baselines have already been
evaluated against H3's gate and none passed it (`docs/decisions/gate_c_h3.md` §7: every T1 interval includes 0), and the
twin's trials are registered when they are run. Stop expanding the family search once two mechanistically different
strategies pass acceptance.

> **What INCONCLUSIVE unlocks — decided by the user on 2026-11-04 (`docs/decisions/h4_freeze.md` A4; item 6 of proposal
> §7): Option A, in force, carried over from `docs/HYPOTHESIS_H3.md` §11 as the user decided it for H3 on 2026-10-28**
> (`docs/decisions/h3_freeze.md` A2; an amendment to plan K.1). An INCONCLUSIVE outcome **with T1 passing** (bootstrap CI
> above zero on 4.3 years) unlocks **paper trading at the research scale** of the INCONCLUSIVE variant, H4a being the one
> variant of the campaign (section 9), as a pre-registered way to accumulate genuinely
> out-of-sample evidence: the same harness in paper mode on live data at 10,000 USD notional, the frozen configuration,
> envelope and costs, every fill and settlement recorded as a trial of purpose `paper`, for a pre-registered minimum of
> **12 months** before any reading; the test split stays locked (the paper period is after it); **no live path** (the
> three live-disable points stay). Its pre-registered reading: after the 12 months, net Sharpe of the paper period > 0
> and its tracking error against the backtest replay of the same period (same data, same code) within 2 bp per day of
> equity on average; a pass makes the paper period the family's confirmation evidence in place of the test split, which
> stays locked; a fail closes the family. The paper period is one trial of the family for the registry and does not
> read the validation split. The paper path (plan E-28, carrying the E-45 sources `risk_flatten`, `risk_reduce`,
> `delisting_window`, the drift trims and the beta scale-downs exactly as the backtest does) is built only if that
> outcome occurs; no live path exists. Why A for H4 in particular (proposal §7 item 6): with T2 at 0.01 it is the only
> path on which the family's most likely good outcome produces evidence.
>
> *Option B (the previous rule, H1 §11 / H2 §11: INCONCLUSIVE closes the family) was not chosen; section 8.1
> `decisions_pending_user` records the decision.*

---
## 12. Calibration record (burn-in only; written before the freeze; part of the frozen text)

All runs were made by the E-52a session (2026-11-04) in the worktree `.claude/worktrees/e52a-h4-draft` (branch
`claude/e52a-h4-draft` on `main` `72f3cb3`, merged as PR #22, `13d2041`): the eleven calibration runs of 12.1 from a
clean detached checkout of the branch at **`e385b87`** (`git_sha e385b87d…` in every row, clean tree), the burn-in
campaign of 12.2 and the two byte-identity campaigns from a clean detached checkout of **`7cc6c1c`** (`7cc6c1cf…`; no
code changed after it on the branch); Python 3.13 (the main checkout's `.venv`), this Mac. Data: the shared research
store, read only, the 237-symbol union of `config/universe_screen.json`; data-manifest hash **`ed341e95…`** — the same
bars as E-44's, the audit's and `docs/HYPOTHESIS_H3.md` §12's (82 symbols with bars in the span, 528 placeholder bars
cut from `LENDUSDT`, every one of the 82 on the 8 h schedule). Calibration window **2020-08-01 00:00:00.000 →
2021-01-31 23:59:59.999 UTC** for the eleven runs (4,416 closes, 184 decision days; split label `train`,
`reads_validation = 0`), warm-up **2,400 bars** — inside the section 8.1 `burn_in_window`, whose key stays (H3's freeze
item C13; `run_h3_campaign.py --window burn_in` takes the section 8.1 window, `--start/--end` this one); the campaign
on the section 8.1 window **2020-02-01 → 2021-01-31** (8,784 hours, 366 decision days; the universe is thin before
August 2020), warm-up 2,400. Execution **`config/execution/h3_research.yaml`** (10,000 USD; hash `27776295…` at 1×,
`7cfc9cd7…` at 2×; the campaign's 0.5× and 3× files at theirs). Risk **`config/risk/h3.yaml`** (`50a66f00…`) for every
run — no development file. Strategy hashes: `rank_momentum` `35c82254…`, `rank_momentum_buffered` `4fc7cf79…`,
`naive_momentum` `84fd6255…` (the same `config_hash` as the E-51 integration runs: the YAMLs are unchanged since E-51),
`market_ew` `0cd00fcd…`, `market_vol_targeted` `4610b700…`, `naive_carry` `77a398ca…`, `btc_buy_hold` `6b813c81…` (H3
§12's hashes: the same files), the two sensitivity variants `4ca0a2f2…` (σ 3 %) and `2808791e…` (σ 8 %) under
`docs/HYPOTHESIS_H4_calibration/configs/`. Registry: the worktree's `state/trials.db`, bootstrapped at **87**
validation-reading rows, plus the 81 `H4-dev` rows (`purpose = calibration` for the eleven; `research`, `baseline`,
`cost_sensitivity`, `plateau`, `inverted_signal` for the 70), exported with their hashes to
`docs/HYPOTHESIS_H4_calibration/registry_rows_e52.json` and `registry_rows_e52_campaign.json` (E-45's stripping
convention: the metrics without the `per_symbol` block, which the run directories keep); `count_all()` stayed 87. Every
number in this section is in `outputs_e52.txt` (produced by `summary_table.py` from the run directories),
`campaign_e52.txt` (the runner's stdout, its `summary.md` and `scripts/acceptance_gate.py` on the burn-in gate inputs)
and `gate_report_e52_burnin.json`; the calibration runs were made by `run_calibration.sh` (the captured CLI output and
`/usr/bin/time -l` of each are under `runs/`: wall 40 to 72 s, peak memory 296 to 336 MB); the campaign took 53,453 s of
wall-clock (below) for 6,781 s of CPU at 429 MB maximum resident set. The H3 campaign is byte-identical across the E-52a
code change (`byte_identity_e52.txt`: the §12 six-month H3 campaign from a clean checkout of `main` `72f3cb3` and of
`7cc6c1c`, all 28 output files and all 13 run directories identical). The run directories (`artifacts/runs/e52-*`,
4.0 GB) and the experiment outputs stay in the E-52a worktree and are not committed. **No run read a bar after
2021-01-31T23:59:59.999Z.**

**Operational record of the campaign (disclosed; sheet Part D).** The campaign process was paused with `SIGSTOP` by the
orchestrator at 11:52Z on 2026-11-04 under the program's 4 GiB free-disk rule; the E-52a session, unaware of it on
resuming from a usage-limit pause, sent `SIGCONT` at 11:53Z and, on reading the orchestrator's message, `SIGSTOP` again
at 11:55Z; in those two minutes `grid-h4b-l14n20q30` and `grid-h4b-l14n20q20` completed and `grid-h4b-l14n30q20`
started; the orchestrator resumed the process once free disk was back above 8 GiB, and it ran to completion (70 of 70
`completed`, 0 failed). The process sat stopped for about 14 h inside the 53,453 s. No simulated quantity depends on
wall-clock (the harness has no wall-clock dependence, `docs/decisions/gate_c_h3.md` §6 item 3); the pauses show only in
the rows' `created_utc` / `updated_utc` stamps.

### 12.1 The eleven runs (`summary_table.py`)

| trial id (`e52-calibration-…`) | strategy / costs / risk | net return | Sharpe net | max DD | fills · closed symbol-trades · forced | funding received / paid · fees | `f` mean · σ̂ mean · gross mean / max | skipped · refused · halts |
|---|---|---:|---:|---:|---|---|---|---|
| `rank_momentum-burnin-2020H2-1x` (**primary**) | rank_momentum / 1× / h3 | +6.81 % | 2.64 | 4.01 % | 1,371 · 382 · 1 | 194 / 111 · 37 | 0.126 · 0.434 · 0.123 / 0.273 | 875 · 288 · 0 |
| `rank_momentum-burnin-2020H2-2x` | rank_momentum / 2× / h3 | +6.23 % | 2.42 | 4.03 % | 1,371 · 382 · 1 | 194 / 111 · 74 | 0.126 · 0.434 · 0.123 / 0.273 | 878 · 285 · 0 |
| `rank_momentum-burnin-2020H2-sigma03` (sensitivity) | rank_momentum σ 3 % / 1× / h3 | +4.00 % | 2.61 | 2.39 % | 1,111 · 377 · 1 | 115 / 66 · 22 | 0.075 · 0.434 · 0.073 / 0.162 | 1,142 · 276 · 0 |
| `rank_momentum-burnin-2020H2-sigma08` (sensitivity) | rank_momentum σ 8 % / 1× / h3 | +12.71 % | 3.20 | 4.71 % | 1,666 · 394 · 1 | 306 / 176 · 62 | 0.201 · 0.434 · 0.191 / 0.420 | 642 · 238 · 0 |
| `rank_momentum_buffered-burnin-2020H2-1x` (**primary**) | rank_momentum_buffered / 1× / h3 | +5.85 % | 2.38 | 3.56 % | 1,662 · 215 · 1 | 208 / 130 · 24 | 0.148 · 0.374 · 0.145 / 0.304 | 1,236 · 355 · 0 |
| `rank_momentum_buffered-burnin-2020H2-2x` | rank_momentum_buffered / 2× / h3 | +5.48 % | 2.24 | 3.58 % | 1,660 · 215 · 1 | 208 / 130 · 49 | 0.148 · 0.374 · 0.145 / 0.304 | 1,237 · 356 · 0 |
| `naive_momentum-burnin-2020H2-1x` | naive_momentum / 1× / h3 | +2.69 % | 0.92 | 3.21 % | 1,649 · 608 · 1 | 64 / 127 · 16 | 0.085 · 0.647 · 0.082 / 0.175 | 3,943 · 435 · 0 |
| `market_ew-burnin-2020H2-1x` | market_ew / 1× / h3 | −11.08 % | −0.49 | 25.07 % | 1,609 · 596 · 0 | 66 / 521 · 172 | 1.000 · (0.897) · 0.198 / 1.002 | 317 · 4,090 · 1 |
| `market_vol_targeted-burnin-2020H2-1x` | market_vol_targeted / 1× / h3 | +5.29 % | 1.78 | 3.17 % | 414 · 58 · 1 | 25 / 115 · 2 | 0.060 · 0.903 · 0.059 / 0.127 | 4,728 · 336 · 0 |
| `naive_carry-burnin-2020H2-1x` | naive_carry / 1× / h3 | −3.24 % | −1.05 | 4.72 % | 1,435 · 469 · 1 | 153 / 8 · 12 | 0.075 · 0.749 · 0.071 / 0.162 | 4,081 · 309 · 0 |
| `btc_buy_hold-burnin-2020H2-1x` | btc_buy_hold / 1× / h3 | +9.23 % | 1.98 | 6.74 % | 19 · 1 · 0 | 3 / 183 · 2 | 0.100 · — · 0.099 / 0.205 | 0 · 8 · 0 |

(`refused` = risk-engine rejections; `market_ew`'s 3,930 of 4,090 are `stopped` and 60 `halted` after its halt, resume
and permanent stop under the complete file; `btc_buy_hold`'s 8 are daily-loss refusals. The three H3 baselines
reproduce `docs/HYPOTHESIS_H3.md` §12.1 to the digit where the file changed nothing for them — `market_vol_targeted`
+5.29 % / 1.78 / 3.17 % — and differ where it did: `market_ew` is stopped here where it stayed halted under
`h3_dev.yaml`; `naive_carry` −3.24 % against −3.35 %, under the net-drift and correlated-exposure limits it did not have;
`btc_buy_hold` +9.23 % / 1.98 / 6.74 % with 19 fills and 8 daily-loss refusals against +16.15 % / 2.56 / 8.01 % with 3
fills — a difference of the complete file's limits on a fixed-fraction position that the E-52a scripts did not analyse
and that does not matter for H4, whose `btc_buy_hold` row is adopted from the decision window, not re-run.)
**These equity curves are not evidence of anything**: six months, a train window, with the standard error of an
annualised Sharpe at about 1.4; they are recorded because the registry records every run and because the mechanics
below are what this document had to measure.

### 12.2 What the primary runs show (`cts/analytics/h3.py`; the burn-in mechanics cited in sections 1–8)

| quantity (H4a `rank_momentum` 1× on the six months unless stated; "campaign" = the twelve-month burn-in campaign of `campaign_e52.txt`) | value |
|---|---|
| reconstruction tie-out, E0 (c) (`outputs_e52.txt` (C)) | ties to `metrics.json` to the cent on all eleven runs; funding identity `payment = position × mark × rate` at every settlement: 0 mismatches over 6,372 settlements (H4a), 9,033 (H4b), 15,784 (the twin); E0 passes on both campaign decision runs and on the `btc_buy_hold` hand check |
| by leg (C) | long: price +1,052.52, funding received 80.46 / paid 86.47, **net +1,030.32**; short: price −417.96, funding received 113.66 / paid 24.37, **net −349.55**; net funding received **+83.29**, **12.2 % of net**; E3 consumption 0 (the price PnL is positive). H4b: long +941.18 (price +978.97), short −356.14 (price −447.74), net funding +78.19, 13.4 %. Campaign (twelve months): H4a net 1,434.26 USD, net funding +120.22 (8.4 % of net; the long leg paid 158.10 and received 129.82, the short leg paid 29.61 and received 178.12); H4b 1,245.98, +96.33 (7.7 %) |
| E3 under H1's reading (campaign E3) | H4a: funding paid 187.72 USD against 307.93 received over twelve months (net received, so rule (a) cannot fire), paying at **41.7 %** of 9,144 in-position settlements (rule (b) needs ≥ 50 % with net paid > 0): pass; H4b 232.70 / 329.04, 42.7 % of 13,257: pass |
| concentration (campaign E8) | top 3 **VET / ADA / LINK = 73.9 % of net** (H4a; without them +373.87 of 1,434.26); HHI → **17.4 effective names**; no one-sided name. H4b: **75.5 %**, without +305.44 of 1,245.98, 19.5 effective names. On six months: not computed by `summary_table.py` |
| beta (campaign) | daily portfolio return vs BTC +0.002 (R² 0.001), vs the equal-weight universe −0.003 (R² 0.002); long leg vs the universe −0.010 (R² 0.024), short leg +0.001; H4b +0.001 / −0.002 |
| universe and signal (B) | size 25 → 30 (mean 29.5); designed `k` 5 / 6; names per leg 5.85 / 5.85 (5–6); **`no_signal` 0 symbol-days on 0 days** for every ranked run (the twin: 1 symbol-day, a zero return); H4b 8.13 / 8.38 names per leg (5–12) |
| dust and limits (B) | **875 dust skips of 2,533 attempted orders (35 %)**; refusals 239 below 10 USD (9 %), 18 abnormal volatility, 31 flagged bar; **15 participation-cap clips**; **6 breaches / 6 scale-downs of the correlated-exposure factor** (BTC-equivalent exposure max 11.3 %); 0 net-drift trims / breaches; 0 delisting-window entries; 0 halts / resumes / stops / daily-loss flattens. H4b: 1,236 (38 %) · 303 (9 %) · 21 · 31; 6 clips; 6 / 6 (13.5 %). Campaign (twelve months): dust 1,139 skips / 5,539 USD (H4a), 1,636 / 8,879 USD (H4b); clips 171 (23,685 USD, 11.7 % of traded) / 99 (9,544 USD, 7.0 %); post-exit net drift max 8.92 % / 5.39 % |
| sizing (A, B) | `f` 0.126 mean; σ̂ 0.434 mean; gross exposure 0.123 mean / 0.273 max; **turnover 5.04 % of equity per day**; 4.22 names entering or leaving the legs per decision. H4b: `f` 0.148, σ̂ 0.374, gross 0.145 / 0.304, turnover 3.31 %, 2.32 names. Campaign: 20.2 (H4a) / 13.6 (H4b) book-turns per year |
| forced closes (A; campaign E9) | 1 in every momentum run: `LENDUSDT`, `delisted`, 2020-10-09 23:59:59.999 UTC, held short; campaign contribution +19.67 USD (1.4 % of \|net\|; the forced fill's trade +9.11) for H4a, +15.75 (1.3 %) for H4b; renames in the run (MATIC → POL, EOS → A) recorded |
| returns, drawdown, T9 (A; campaign) | +6.81 %; Sharpe 2.64; observed max drawdown 4.01 %. Campaign: Sharpe **2.709 net / 2.936 gross** (gap 0.227), +14.34 %, drawdown 3.99 %; T9 (a1) **6.49 %** (p50 3.56, p99 8.12), (a2) **5.82 %** (p50 3.26, p99 7.25), (b) 3.99 % with 0 halts; blocks 24 / 168 within 0.7 points; not drift-dependent. H4b: 2.38 on six months; campaign 2.496 / 2.658 (gap 0.162), +12.46 %, 3.56 %; T9 6.34 % / 5.76 % / 3.56 % |
| E2 and T5 (A; campaign E2) | 2×: Sharpe 2.42 against 2.64 at 1× (ratio 0.92), fees 74 against 37; H4b 2.24 / 2.38 (0.94). Campaign: 1× 2.709, 2× 2.460, 3× 2.231 (0.91 / 0.82); H4b 2.496 / 2.328 / 2.183; expectancy as a ratio of sums **1.38 %** (H4a) / 2.23 % (H4b) of entry notional against 0.12 % (the mean of ratios 2.35 % / 3.39 % alongside); fees 80.83 + slippage 39.13 USD on twelve months (H4a) |
| T4 restated (campaign E1) | H4a: **156 full-book days of 366** (`exactly_k_per_leg`, `k = 6`; 330 under each day's own `k` — the first months have a universe below 30), **568 closed symbol-trades**, 2,165 fills; H4b: 240 (`at_least_k_per_leg`), **317** (< 500 on twelve months), 2,688 fills |
| the grid (campaign E6; section 2) | H4a: plateau score **0.806**, largest adjacent drop **22.9 %** of the maximum, no cliff, best point (28, 40, 20) at 3.06; H4b: plateau score **0.884**, **one cliff of 30.4 %** from (14, 20, 20) at 2.58 to (28, 20, 20) at 1.77 against the maximum 2.67 at (14, 30, 20) — E6 fires on the burn-in. The 36 Sharpes are below |
| inverted runs (campaign; T10) | `inv-h4a` Sharpe −3.10 (CI lower bound −5.13), `inv-h4b` −2.80 (−4.87): T10 passes for both |
| calendar years and regimes (campaign E5) | 2020 +1,240 / 2021 (January) +194 USD (H4a), +1,134 / +112 (H4b); market regimes labelled on 75.7 % of the bars (section 4.1), the E5 kill rule not firing for either variant while T8's market acceptance rule would fail (H4a `BULL_LOW_VOL` −4.41 over 4.5 % of the bars, 4 of 5 ≥ 0; H4b `BEAR_LOW_VOL` −0.96 and `BULL_LOW_VOL` −3.97, 3 of 5); funding family **not evaluable** (0 labelled regimes; section 4.2) |
| T11 (campaign) | MinBTL 7,350 h (H4a) / 8,654 h (H4b) ≤ 8,784 h |
| baselines (A; campaign) | `market_ew`: halted (2020-09), resumed after 48 h and **permanently stopped** on the six months (−11.08 %, drawdown 25.07 %, 84 % of its refusals `stopped`), stopped again on the campaign (+1.66 %, Sharpe 0.257, drawdown 26.0 %); `market_vol_targeted` +5.29 % / 1.78 (campaign 1.987), β-exempt; `naive_carry` −3.24 % / −1.05 (campaign −1.231), 21 β scale-downs; `naive_momentum` +2.69 % / 0.92 (campaign 0.893), 17.6 long / 11.8 short names, 65 % dust, 19 β scale-downs; `btc_buy_hold` +9.23 % / 1.98 (campaign 1.407), 8 daily-loss refusals, 1 flatten |

The burn-in grid, net Sharpe at the 18 points `lookback / top_n / entry quantile` of section 2 (the twelve-month
window; H4b's exit quantile `min(2 × entry, 0.5)`; `campaign_e52.txt` E6, `registry_rows_e52_campaign.json`):

| H4a `rank_momentum` | 20 / 20 % | 20 / 30 % | 30 / 20 % | 30 / 30 % | 40 / 20 % | 40 / 30 % |
|---|---:|---:|---:|---:|---:|---:|
| 7 days | 2.095 | 2.147 | 2.268 | 2.550 | 2.451 | 2.361 |
| 14 days | 2.375 | 2.671 | 2.615 | 2.615 | 2.360 | 2.460 |
| 28 days | 2.266 | 2.188 | 2.896 | 2.530 | **3.062** (maximum) | 2.505 |

| H4b `rank_momentum_buffered` | 20 / 20 % | 20 / 30 % | 30 / 20 % | 30 / 30 % | 40 / 20 % | 40 / 30 % |
|---|---:|---:|---:|---:|---:|---:|
| 7 days | 1.870 | 2.102 | 2.348 | 2.304 | 2.549 | 2.375 |
| 14 days | **2.585** (cliff from) | 2.536 | **2.670** (maximum) | 2.544 | 2.508 | 2.256 |
| 28 days | **1.773** (cliff to: −30.4 %) | 1.914 | 2.559 | 2.564 | 2.489 | 2.533 |

The primary configuration (21, 30, 20) is at no point of either table (section 2). Under section 2's rule the grid is
a fragility measurement and never a selection: that H4a's maximum sits at (28, 40, 20) or H4b's at (14, 30, 20) changes
nothing and may not be used to move inside H4.

**The kills of the burn-in campaign, as mechanics (`campaign_e52.txt`; the runner with `--spend-after-early-kill
--grid always --inverted always` so that every stage ran although both variants were killed; nothing decided).** H4a:
first kill **E4** (the Sharpe-difference CI versus the twin **[−0.39, 3.82]** includes 0, on the point 2.709 against
`market_ew` 0.257 and `naive_momentum` 0.893; diagnostic CI versus `market_ew` [−0.32, 4.96]); **E8** (73.9 %); **E7**
(T2 p = 0.13 at `N` = 87 with `V` from the 46 H3 rows, under rule R2's full-window scope); E0, E1, E2, E3, E6 and E9
pass; E5 not evaluable. H4b: first kill **E1** (317 closed symbol-trades); **E4** ([−0.65, 3.68]); **E6** (the cliff);
**E7** (p = 0.18); **E8** (75.5 %); E0, E2, E3, E9 pass; E5 not evaluable. T1 passes for both ([0.53, 4.72]; [0.35,
4.57]), T5, T9, T10 and T11 pass, T7 passes for H4a (0.806) and fails for H4b, T8 is not evaluated; the gate on these
train-only inputs prints FAIL for both (`gate_report_e52_burnin.json`), as any gate on a twelve-month burn-in with `N`
= 87 would. Two cosmetic wordings inherited from H1's functions appear in the machine output, as they did in
`docs/decisions/gate_c_h3.md` §6 item 6: E6's title "27-point grid" (`e6_plateau`; the grid has 18 points, which the
record states) and E4's kill reason "vs donchian" (`e4_baselines`; the comparator is the document's `naive_momentum`,
which the gate's T6 line prints). Neither changes a value; they are accepted at the freeze as H3's gate accepted them
(sheet B5), and the H4 campaign's output carries them too.

### 12.3 The envelope pre-flight (section 7; every run under the complete `config/risk/h3.yaml`)

There is no reference under a development file to compare with: every run of 12.1 and 12.2 ran under the complete
`h3.yaml` (`50a66f00…`, every key of 7.1–7.6), so the pre-flight H2 §7.4 and H3 §12.3 asked for is the record itself,
and this subsection counts every action of a 7.1–7.6 limit on the primary runs (`outputs_e52.txt` (B);
`gate_report_e52_burnin.json`, `envelope`):

| limit | H4a `rank_momentum` 1× (six months) | H4b `rank_momentum_buffered` 1× (six months) | twelve-month campaign maxima (H4a / H4b) |
|---|---|---|---|
| 7.1 halts · resumes · stops · daily-loss flattens | 0 · 0 · 0 · 0 | 0 · 0 · 0 · 0 | 0 / 0 everywhere |
| 7.2 per-asset or order reductions · leverage reductions · funding-cap refusals · abnormal-volatility refusals · minimum-order refusals | 0 · 0 · 0 · 18 · 239 | 0 · 0 · 0 · 21 · 303 | — |
| 7.3 net-drift breaches · trims (post-exit reading) | 0 · 0 | 0 · 0 | drift max **8.92 %** / 5.39 % of equity against 10 % |
| 7.4 BTC-equivalent breaches · scale-downs | **6 · 6** (max 11.3 % of equity) | **6 · 6** (max 13.5 %) | 11.3 % / 13.5 % |
| 7.5 liquidity reductions · refusals | 0 · 0 | 0 · 0 | — |
| 7.6 delisting-window entries · reduce-only closes · forced closes | 0 · 0 · 1 (`LENDUSDT`) | 0 · 0 · 1 | contribution +1.4 % / +1.3 % of \|net\| |
| fill model: participation-cap clips | 15 | 6 | 171 (11.7 % of traded) / 99 (7.0 %) |

Against H3's pre-flight on the same six months (`docs/HYPOTHESIS_H3.md` §12.3: every count zero; net drift 9.17 %,
BTC-equivalent 9.91 %) the one difference is the correlated-exposure factor, which acts on a momentum book (section
7.4); every other limit is as far from acting as it was for carry, and the net-drift cap is as close. The exchange step
sizes were not measured for H4 (H3's −22.71 USD on its burn-in run is the reference; decision-window runs pass the
flag, section 3.3).

### 12.4 The a-priori numbers (`N` = 87; `docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py`)

Section 3.2 (the σ_target bounds carried over), 3.3 (the scale arithmetic at the measured factor) and the power
statement of section 8 are the script's (A), (B), (C) at `N` = 87 / 99 / 100 / 101 / 117 / 119 / 135, captured in
`power_dsr_h4_e52b.txt` (E-52b, from `main` `13d2041`), and at the decided budget's 95 / 113 / 114 as well in
`power_dsr_h4_e53.txt` (E-53; every other line of the output unchanged); the Monte Carlo of the drawdown factors uses 20,000 daily-step
paths with seed 20261017 and reproduces H3's factors; the DSR requirements use `cts/validation/dsr.py` with H3b's
decision-window moments read from `docs/decisions/gate_c_h3_evidence/E7.json` (skew −0.13, kurtosis 15.8) and a
normal, and differ by at most 0.01 between the two; rule R2's realised `V` is computed from
`config/registered_trials_h3_decision_2026-11-03.json` (46 rows, sd 0.63). The script reads no run and no market data.
The proposal's §1 table and the H3 document's figures at `N` = 72 and 119 are reproduced exactly (the check).

### 12.5 Facts found during calibration (recorded for the freeze)

1. **σ_target and the dust.** At H3's 5 % the momentum basket (σ̂ 0.43) runs at a scale factor of **0.126**, a leg name
   is about 105 USD, and **35 % of the attempted orders are dust** below the exchange minimum (45 % at 3 %, 25 % at 8 %;
   8 % lies outside both a-priori bounds). Carrying 5 % over is a choice with this known mechanical consequence,
   made by the user with it in view (section 3.2; proposal §7 item 5; sheet A1).
2. **The correlated-exposure factor acts on the momentum book**: 6 scale-downs on each primary run over six months
   (BTC-equivalent exposure 11.3 % / 13.5 % against the 10 % cap), where H3's pre-flight had none; it will act on the
   decision window and every action is recorded (section 7.4; sheet A1, with the envelope).
3. **The primary lookback 21 is not a grid point** of {7, 14, 28}; the consequences are in section 2 (proposal §7 item
   7; sheet A5).
4. **The burn-in grid fires E6 for H4b** (one cliff of 30.4 % of the maximum, (14, 20, 20) → (28, 20, 20)) and passes for
   H4a (0.806; 22.9 %). Under section 2's rule H4b is killed on the burn-in before any decision-window trial, the
   family's first pre-registered kill, confirmed by the user (section 9; proposal §7 item 3; sheet A2).
5. **The twin keeps `naive_carry`'s convention** (±1/n over the signalled names, not dollar-neutral): 17.6 long / 11.8
   short names on the burn-in, σ̂ 0.65, 65 % dust (section 5; proposal §7 item 4; sheet A3).
6. **`market_ew` under the complete envelope is halted, resumed and permanently stopped** on six months of 2020 as it
   was on the decision window; the passive full-gross long of this universe does not survive this envelope on any
   window the program has run (sections 0, 5, 7.1).
7. **T8's funding family was not evaluable for a momentum run** with the E-46 analytics (no funding quantity in the
   record; every decision `UNKNOWN` whatever the window), which would have blocked a PASS mechanically; PR #23 makes
   every momentum strategy record `funding_per_day` at the fixed 3-day
   lookback and the analytics label from it, with H3 byte-identical (`byte_identity_t8.txt`); on the six-month
   calibration window the regime stays `UNKNOWN` for the count reason alone (224 universe days < 250,
   `funding_regime_t8.txt`), with the 8,760-bar warm-up it is labelled from 2021-02-01 (section 4.2; sheet A6).
8. **E3 under H1's reading**: on the burn-in the book *received* net funding (+83 USD on six months, +120 on twelve) and
   paid at 42 % of its in-position settlements; both rules are far from firing on 2020's funding, which says nothing
   about 2021–2025's (section 8).
9. **Concentration**: three names are 74 % / 76 % of net on twelve months (17.4 / 19.5 effective names) — E8 would fire;
   recorded as the mechanics proposal §5 anticipated, not as a prediction.
10. **The participation cap clipped 11.7 % of H4a's traded notional** on the twelve-month window (the thin first half of
    2020; 15 clips on the six months from August): `capacity_limited` is a registered output and a number to watch.
11. **E0 ties on every run**, baselines included, with 0 funding-identity mismatches; the E-46 analytics read an H4 run
    unchanged apart from the full-book rule (E-52a) and the funding regime (PR #23).
12. **`LENDUSDT`** is force-closed from a short in every momentum run (+1.4 % of |net| on twelve months); the delisting
    window never opened (the same timing H3 §12.3 found).
13. **The burn-in campaign's E7** (T2 p = 0.13 / 0.18 at `N` = 87) is the E7 arithmetic on twelve months of train data
    with rule R2's `V` from the H3 rows, run because `--spend-after-early-kill` ran every stage; it is not evidence and
    not a decision-window number.
14. **The campaign's operational pause** (above) changed no simulated quantity; it is disclosed because the record of
    every campaign is.

---

## 13. Engineering prerequisites and the freeze checklist

Nothing below changes H1 or H3 behaviour: `docs/HYPOTHESIS.md`, `docs/HYPOTHESIS_H3.md`, `config/preregistration.json`,
`config/preregistration_h3.json`, `config/risk/phase1.yaml`, `config/risk/h3.yaml`, the H3 strategy YAMLs, every
`config/registered_trials_*.json` and every H1 and H3 artifact hash stay byte-identical, and the H1 and H3 tests keep
passing, unchanged apart from the pins item 1 of the checklist names; every code change on the H3 path carries a
byte-identity check of the H3 campaign (`docs/BACKTEST_PROTOCOL.md` §11.7; `byte_identity_e52.txt`, `byte_identity_t8.txt`,
`byte_identity_e53.txt`). Task numbers continue the plan's E-series.

| Task | Change | Done when |
|---|---|---|
| **E-51 the momentum strategies** — **done 2026-11-03** (branch `claude/e51-momentum`, merged as PR #19, `72f3cb3`) | `cts/strategies/portfolio.py` (the causal daily close series, `view.daily_close`), `cts/strategies/carry.py` (`RankedLegsStrategy` factored out of `RankCarryStrategy`, carry unchanged), `cts/strategies/momentum.py` (`rank_momentum`, `rank_momentum_buffered`, `naive_momentum`, `MomentumSignal`, `trailing_return`), the three YAMLs with the proposal's placeholders, `docs/BACKTEST_PROTOCOL.md` §10.1 and §10.3 | tests on fixtures: the legs re-derived from raw bars on every decision day, causality on the bars alone, determinism, a golden run, the catalog (912 passed at the merge); the two train-only integration runs disclosed in section 0 |
| **E-52a the draft skeleton, the family-aware runner, the burn-in record** — **done 2026-11-04** (branch `claude/e52a-h4-draft`, merged as PR #22, `13d2041`) | this document as a skeleton with the complete section 8.1 block; `cts/research/campaign_h3.py` (`FamilySpec`, `family_spec_for`, cross-family adoption, the H4 labels and E3 reading), `cts/research/experiments.py::e3_funding_h1_reading`, `cts/analytics/decomposition.py` (the full-book rule from the class), `cts/validation/gate.py` (`"inf"` read back), `scripts/experiments/run_h3_campaign.py` (defaults from the id's family); `docs/HYPOTHESIS_H4_calibration/` (the eleven runs, the campaign, the byte identity); `docs/BACKTEST_PROTOCOL.md` §7, §10.7 | `tests/test_h4_preregistration.py` (17), `tests/test_campaign_h4.py` (13); the full suite 944 passed at the merge; the H3 campaign byte-identical |
| **E-52b the prose of this document and the draft of the freeze sheet** — **done 2026-11-04** (branch `claude/e52b-h4-prose`, merged as PR #24) | sections 0–13 written from the record, no placeholder left, the section 8.1 block byte-identical to E-52a's; `docs/decisions/h4_freeze.md` drafted (the decisions with their facts, options and recommendations; nothing decided); `docs/HYPOTHESIS_H4_calibration/power_dsr_h4.py` and `power_dsr_h4_e52b.txt`; no code, no data read, no run | `tests/test_h4_preregistration.py` and `tests/test_campaign_h4.py` green (30 tests), the two assertions of the former that pinned the skeleton state — every section carrying the E-52a placeholder, and `docs/decisions/h4_freeze.md` not existing — changed on this branch in a commit of their own, on the orchestrator's decision of 2026-11-04, to assert the written document (a status line starting "DRAFT (", no placeholder left, the heading structure unchanged) and the existing sheet with its DRAFT status; nothing else in `tests/` touched; `ruff` on the script and the test |
| **E-52c the funding regime for a momentum run** — **done 2026-11-04** (branch `claude/t8-funding-regime`, merged as PR #23) | `cts/strategies/momentum.py` (`FUNDING_REGIME_LOOKBACK_DAYS = 3`, `universe_funding_per_day`, the `funding_per_day` record of the three momentum strategies at every decision), `cts/analytics/regimes.py` (`MEDIAN_KEYS`: `signal_per_day` first, `funding_per_day` otherwise; `median_key` in the H4 analysis output only); `docs/HYPOTHESIS_H4_calibration/funding_regime_t8.txt` (the real-run record), `funding_regime_counts.py`, `byte_identity_t8.txt`; `docs/BACKTEST_PROTOCOL.md` §10.3, §10.7; section 4.2 of this document states the mechanism | `tests/test_funding_regime_h4.py` (14) and `tests/test_campaign_h4.py` (+1): a carry run and a momentum run on the same fixture carry identical `m_d` and labels, the causality test, both labels on the 272-day fixture; the full suite 959 passed at `af323bf`; the H3 campaign byte-identical; the burn-in campaign's E5 no longer `not_evaluable` for the structural reason (the count reason remains on the six-month window, section 4.2) |
| **E-53 the freeze** — **implemented 2026-11-04** (branch `claude/intelligent-albattani-fbb85f` on `7064fc3`; every edit of this document traces to an item of the sheet) | the user's written decisions in `docs/decisions/h4_freeze.md` copied into sections 0, 2, 3.2, 3.3, 4.2, 5, 7, 9 and 11, the pending blocks replaced, nothing re-made since σ_target, the scale and the grid axes stand; the plan of H4a and the twin in the runner (`H4_SPEC.variants`, section 8.1 `strategies`, `trial_budget`; sheet A2); `<name>.gz` read transparently where the plain file of a run is absent (`cts/backtest/result.py::open_artifact_text`, `RunArtifacts`; D5); an adopted row of another family left as stored (`H3Campaign.other_family_rows`, found at the freeze: the bootstrap refuses a restored row that differs); the section 8.1 key of the funding regime renamed (B6); the YAML headers reworded without changing a value (B9); `registered_utc` set; `config/preregistration_h4.json` with the SHA-256 and the commit, imported by the registry at bootstrap; `config/registered_trials_h4_dev.json` with the 83 train-only rows (D1, D2; `build_registered_trials_e53.py`); the power statement at the decided counts (`power_dsr_h4_e53.txt`; `N` at the freeze did not move, 87); no errata file, the sheet asking for no entry (D3); `docs/BACKTEST_PROTOCOL.md` §5, §7, §8, §10, §10.7; README; the `--dry-run` of the campaign on a copy of the program registry (`dry_run_e53.txt`); tag `h4-frozen` on the record's commit after the merge, the orchestrator's | the checklist below is green, each item naming its evidence |

**Freeze checklist (all true before the first decision-window H4 trial):**

1. E-52c merged to `main`; CI green; the H1 and H3 tests unchanged and green; `git diff` of the frozen H1 and H3 files
   (`docs/HYPOTHESIS.md`, `docs/HYPOTHESIS_H3.md`, `config/preregistration*.json`, `config/risk/phase1.yaml`,
   `config/risk/h3.yaml`, `config/registered_trials_*.json`, the H3 strategy YAMLs) against `main` at `13d2041` empty;
   the chain of byte-identity checks of the H3 campaign unbroken from `5627a20` (the adopted rows' code) through the
   commit to be tagged. — **Done:** the mechanism merged as PR #23 (`1674a19`). On the freeze branch at `4fe49a8`,
   the CI commands run locally: `ruff check .`, `ruff format --check .`, `mypy` clean, the whole suite **971 passed, 3 skipped** with
   `CTS_DATA_DIR` the shared store (read only); the CI workflow itself runs on the pull request. `git diff main --
   docs/HYPOTHESIS.md docs/HYPOTHESIS_H3.md config/preregistration.json config/preregistration_h3.json
   config/registered_trials_h1*.json config/registered_trials_h3_*.json config/risk/` empty, and with them the
   orchestrator's probes file, `docs/HYPOTHESIS_H2.md`, both errata files, `docs/decisions/gate_c*.md`, the H3 strategy
   YAMLs and `config/execution/`; those files on `main` `7064fc3` equal `13d2041`'s. The tests: the bootstrap's new rows
   move the pins of `tests/test_registry.py` and `tests/test_harness.py` that count every row across all splits (122 →
   205; `count_all()` stays 87), and the record of this family moves the three assertions of
   `tests/test_h3_preregistration.py` that said H3 is the one family frozen after H1 (the record's commit; they now
   assert H3's record first, H1 and H3 first in the import order, the idempotence); no assertion about H3 itself changes.
   The chain: `byte_identity_e52.txt`, `byte_identity_t8.txt` and `byte_identity_e53.txt`, the last one the H3 campaign
   from a clean checkout of `main` `7064fc3` and of `9973bfb`, the code commit of this freeze: 28 campaign files and 13 run
   directories identical; `git diff 9973bfb -- cts scripts` stays empty through the record's commit.
2. `count_all()` on a fresh registry equals **87** and every row with `hypothesis_id` `H4` or `H4-dev` has
   `reads_validation = 0` and a window end no later than 2021-01-31T23:59:59.999Z: the 83 development rows of
   `config/registered_trials_h4_dev.json` (the two E-51 integration runs; the eleven calibration runs of section 12.1
   with their hashes; the 70 trials of the burn-in campaign of section 12.2) and no other. — **Done:**
   `tests/test_h4_preregistration.py` on a fresh bootstrap: `count_all()` 87, 205 rows across all splits (122 + 83),
   `count("H4-dev")` 0 and 83 across the splits, no row under `H4`, every `H4-dev` row completed, train-only and ending
   2021-01-31T23:59:59.999Z, E-45's stripping applied; bootstrapping twice adds nothing.
3. The values of sections 2, 3, 5 and 7 agree in three places each: the prose, the 8.1 block, and the YAML files named
   in `h4.config_files` (`tests/test_h4_preregistration.py`); `load_thresholds(docs/HYPOTHESIS_H4.md, require_match=True)`
   passes (not looser than H1 on any criterion or kill level); `family_spec_for` accepts the block
   (`tests/test_campaign_h4.py`); the H3 strategy YAMLs equal H3's `primary_params` still. — **Done:** both test files on
   this text; `load_thresholds(docs/HYPOTHESIS_H4.md, require_match=True)` returns family H4 with 18 grid points,
   `family_spec_for` returns the variant `h4a: rank_momentum`, the six baselines and adoption from H3, run by hand as well;
   the H3 YAMLs byte-identical to `main` (item 1), `tests/test_h3_preregistration.py` on them.
4. The pre-flight: every run of section 12 under the complete `config/risk/h3.yaml` with every action of a 7.1–7.6
   limit counted (section 12.3) — **Done in E-52a** (section 12.3's table; `outputs_e52.txt`). The user kept σ_target, the
   research scale, the envelope and the grid axes (sheet A1, A5), so nothing is re-made: `config/risk/h3.yaml` is
   byte-identical (item 1) and its hash `50a66f00…` is the one every run of section 12 carries.
5. No `TRADIFI_PERPETUAL` row of `config/symbol_universe.csv` has a listing inside the decision window (H3's freeze item
   5; the universe loader excludes the kind by its `contract_type` field since E-48, `tests/test_symbol_universe.py`). —
   **Done:** H3's check re-run on the file: 212 rows, the earliest onboard date 2025-12-11, none at or before
   2025-05-31T23:59:59.999Z, none in `symbols()` (`tests/test_h3_preregistration.py`, `tests/test_symbol_universe.py`).
6. The user has read section 0, section 8's power statement and section 12 and has decided, in writing in
   `docs/decisions/h4_freeze.md`: σ_target and the research scale (3.2, 3.3); the budget shape and the reading of H4b's
   burn-in E6 (2, 9); the baselines' adoption and the twin's convention (5); what INCONCLUSIVE unlocks (11, Option A or
   B); the primary configuration's principle and the grid axes (2); the T8 mechanism of E-52c (4.2); the disclosures
   and registry decisions of the sheet's Part D; and to spend validation-reading trials on H4 with the prior of section
   0 stated — nothing is frozen on silence. — **Done:** `docs/decisions/h4_freeze.md`, answered on 2026-11-04 ("all as
   recommended", recorded by the orchestrator): A1 (i) keep 5 %, the scale and the envelope; A2 (i) the rule stands, 27
   trials at most; A3 (i) adopt and add the twin; A4 Option A; A5 (i) keep the axes; A6 (i) the mechanism; A7 proceed;
   Part C confirmed whole; D1 and D2 register the 83 rows, D3 no errata entry, D4 the campaign as described, D5 the
   artifacts kept, D6 the run directories kept.
7. `registered_utc` set; SHA-256 of the committed file recorded in `config/preregistration_h4.json` with the commit; the
   registry's `import_preregistration` accepts it; tag `h4-frozen`; `check_test_unlock` with this document and record
   passes `require_hash=True` on a scratch marker (and is not run against the real one). After this point sections 1–12
   are never edited. — **Done at the freeze:** `registered_utc` in section 8.1 of this commit;
   `config/preregistration_h4.json` written in the commit that follows it, naming this commit and the SHA-256 of this
   file; `tests/test_h4_preregistration.py` pins the SHA-256 to the file, imports the record into a fresh registry (H1, H3,
   H4; idempotent; an edited document refused) and runs `check_test_unlock(require_hash=True)` against a scratch marker;
   the tag `h4-frozen` is made on the record's commit after the merge (`git tag -a h4-frozen <commit>`).
8. The YAML headers of `config/strategies/rank_momentum.yaml`, `rank_momentum_buffered.yaml` and `naive_momentum.yaml`
   reworded as fixed by this document, their `config_hash` unchanged (`35c82254…`, `4fc7cf79…`, `84fd6255…`, the
   hashes of section 12). — **Done:** computed before and after the rewording, identical;
   `tests/test_h4_preregistration.py` pins them against `outputs_e52.txt`.
9. The two skeleton assertions of `tests/test_h4_preregistration.py` (section 13, E-52b row) assert the written
   document and the existing sheet — **done on the E-52b branch**; at the freeze the status assertion becomes
   "FROZEN" and the sheet assertion "DECIDED", as `tests/test_h3_preregistration.py` asserts for H3; the H4 tests green
   on the frozen file. — **Done in this commit**, the draft lock's tests moved to a draft copy of this file as E-48 did
   for H3.
