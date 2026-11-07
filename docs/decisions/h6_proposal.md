# Proposal — a sixth family after H5, or the end of the family search (2026-11-07)

**Status: item 1 of section 7 DECIDED by the user on 2026-11-08: stop («توقف، E-58», "stop, E-58"); items 2–7 are moot.
The closing record is `docs/decisions/program_closure.md` (E-58). Nothing here is pre-registered; no H6 task starts.**
It was written the day H5 was closed (`docs/decisions/gate_c_h5.md`, 2026-11-07) and follows
`docs/decisions/h5_proposal.md` (2026-11-06), `docs/decisions/h4_proposal.md` (2026-11-03) and
`docs/decisions/next_family_proposal.md` (2026-10-18). Every number below is measured (source named) or a labelled
assumption; **nothing is a backtest result of a candidate: no family offered here has been run on any window.** The
measurements are of three kinds, all in `docs/decisions/h6_proposal_evidence/` with their commands: the gate's
arithmetic (`power_dsr_h6.txt`), a synthetic simulation of the gate's grid rules (`grid_kill_simulation.txt`) and
trailing cross-sections on the burn-in (`burnin_facts.txt`: partitions 2020-01 → 2021-01 only, no forward return, no
PnL, no Sharpe).

**Recommendation in one paragraph.** **Stop the family search here and write the program's closing record (section 3.1;
E-58)**, as the program's result and not as its failure. Three things point the same way. First, the survey of section 2
finds no candidate with an argued mechanism, an unread signal and a form this store and window can test: each is priced
out by costs, needs data the window cannot support, is a derivative of what was already read, or has a path the designer
already knows. The best of them, betting against volatility, is on the burn-in a book long BTC on 99.4 % of decisions
against high-volatility alts, whose path over the window is public; the one signal nobody has read, the taker-buy share,
gets no sign from its mechanism and overlaps H4's winners. Second, **the kill that has now ended three variants before
any read of the decision window is in large part a test of a twelve-month level and of the noise between neighbours**:
on a synthetic flat surface a family with a true net Sharpe of 1 fires E6 on the burn-in **64 to 89 %** of the time on
H5's grid shape and 56 to 86 % on the finer one section 1 proposes, so the likeliest outcome of a sixth family is
another closure that, like H5's, says nothing about the decision window. Third, what lies beyond that kill is small: a
true Sharpe of 1 reaches the paper-trading path at most **2 to 14 %** of the time before E2, E3, E5, E8, E9, T6, T8 and
T10 are counted, and a PASS at about 2.7 has a power of 6 % at a true Sharpe of 2 (section 1). Stopping is also the
reversible choice: `N` stays 88, the twelve trials left at p < 0.05 are unspent, the test split stays locked, and a
later proposal can pick all of it up; spent trials do not come back. **If the user prefers to spend, the family is H6,
betting against volatility, β-balanced, on H3's universe, files and scale, with the stricter funding kill (section 3.2):
at most 29 trials, `N` ≤ 117, and about three chances in four of closing on the burn-in at a cost of zero trials.**
Anything built from H3's, H4's or H5's grids is post hoc and is not offered.

---

## 1. What five families taught that binds any sixth

1. **The count, and where it crosses 100.** Rule R1's `N` is **88** (H1's 39, H3's 48, H4's 1, H5's 0;
   `docs/decisions/gate_c_h5.md` §1, §6) and never resets. T2's threshold is 0.05 while `N ≤ 100` and 0.01 above, so
   **the thirteenth validation-reading trial of the next family takes the count to 101 and T2 to 0.01**. Staying at or
   below 100 is still not a design option: one variant's decision run and three cost re-runs (4), a twin with three
   re-runs (4) and one inverted run (1) leave 3 of the 12 slots for the grid T7 needs, and H3's two crashed trials are
   the record of what a slack of zero means (`docs/decisions/gate_c_h3.md` §6). Every outcome other than a kill is
   judged at 0.01.
2. **The requirement and the power, recomputed at `N` = 88 and at this proposal's budgets.** On the 37,944-hour decision
   window, se 0.48, with the moments of H3b's hourly returns (skew −0.13, kurtosis 15.8), the gate's own functions;
   `h6_proposal_evidence/power_dsr_h6.txt` (A), extending `docs/HYPOTHESIS_H5_calibration/power_dsr_h5.py`, whose table
   it reproduces in (D):

   | `N` at the gate | threshold | spread of full-window Sharpes (sd) 0.50 | **0.63 (realised, 47 rows)** | 1.00 | T11 |
   |---:|---:|---:|---:|---:|---:|
   | 88 (no new trial) | 0.05 | 2.03 | 2.35 | 3.28 | 1.19 |
   | 100 (12 trials) | 0.05 | 2.06 | 2.38 | 3.32 | 1.22 |
   | **101 (the 13th trial)** | **0.01** | **2.39** | **2.71** | **3.66** | 1.22 |
   | 112 (one variant, section 3.2) | 0.01 | 2.41 | 2.73 | 3.69 | 1.23 |
   | 117 (two variants, section 3.2) | 0.01 | 2.41 | 2.74 | 3.71 | 1.24 |
   | 125 (the same at a new scale, three new baselines) | 0.01 | 2.43 | 2.76 | 3.73 | 1.25 |

   T1 needs a net Sharpe above **0.94**. The power of the measured Sharpe to clear each hurdle, iid se, realised sd
   (`power_dsr_h6.txt` (B); arithmetic about the gate, nothing about a candidate):

   | P(clears the hurdle) at a true net Sharpe of | 0.5 | 1.0 | 1.5 | 2.0 | 2.5 | 3.0 |
   |---|---:|---:|---:|---:|---:|---:|
   | T1 (0.94), the floor of the INCONCLUSIVE band | 17.9 % | 54.8 % | 87.7 % | 98.6 % | 99.9 % | 100 % |
   | T2 at `N` = 101 (2.71) | 0.0 % | 0.0 % | 0.6 % | 7.0 % | 33.1 % | 72.7 % |
   | T2 at `N` = 117 (2.74) | 0.0 % | 0.0 % | 0.5 % | 6.1 % | 30.7 % | 70.4 % |

   In five families two variants have been inside the band by the number (H3a 1.46, H3b 1.84), neither reached
   INCONCLUSIVE (E4; E6 and T8) and none has been above it. (The fifth proposal named H3b alone.)
3. **Rule R2's variance is the registry's.** `V` is the sample variance of the full-window Sharpes of every committed
   validation-reading row: **47 rows**, sd **0.627**, from 0.00 (`h3r2-base-flat-1x`) to 1.99 (`h3r2-h3b-0.5x`)
   (`power_dsr_h6.txt`). H5 added none. A family on another decision window can use none of the 47: `V` would be its own
   rows, and the gate refuses T2 under the fallback scope (`docs/BACKTEST_PROTOCOL.md` §6; `cts/validation/gate.py`).
4. **E8 is a Sharpe test in disguise for a diversified book** (`docs/decisions/h5_proposal.md` §1 item 4, unchanged).
   H4a's book had 81.5 effective names and three names were 67.1 % of its net of +1,616 USD; H3b, at +4,796 USD, passed.
   Its level cannot be loosened (`cts/validation/gate.py::looser_than_h1`). A book of three names or fewer fires it by
   construction: `top3 / net` is 1.
5. **E6 on the burn-in has now acted twice before any read of the decision window, and it is a level test as well.** The
   record of every grid the program has run:

   | Grid | Plateau score (kill below 0.6) | Largest adjacent drop, % of the maximum (kill above 30 %) | Outcome | Source |
   |---|---:|---:|---|---|
   | H4a, burn-in | 0.806 | 22.9 %, no cliff | passes | `docs/decisions/h4_freeze.md` A2 |
   | H4b, burn-in | 0.884 | **30.4 %**, one cliff | killed, no trial spent | the same |
   | H5a, burn-in | **0.598** | **88.3 %**, six cliffs | killed, no trial spent | `docs/decisions/gate_c_h5.md` §2 |
   | H5b, burn-in | 0.703 | **65.6 %**, six cliffs | killed, no trial spent | the same |
   | H3b, decision window | 0.690 | **36.5 %**, four cliffs | killed at E6 on the window, 19 grid trials spent | `docs/decisions/gate_c_h3.md` §1, §4, §5 |

   Three of the four variants whose burn-in grid was run were killed by it. (H3's burn-in grid was never spent:
   `docs/decisions/h3_freeze.md` C14, E6 skipped in `docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`, no `plateau` row
   in `config/registered_trials_h3_dev.json`. The closing line of `docs/decisions/gate_c_h3.md` §4 says it was run; that
   line is a slip, flagged here and left for whoever may edit that file.)

   **Why it fires so often.** A cliff is measured against 30 % of the grid's own maximum, on twelve months whose
   standard error per run is about 1.0, and a grid with no positive point fires outright
   (`cts/research/experiments.py::e6_plateau`). So the rule, like E8, has the realised level in its denominator.
   `grid_kill_simulation.txt` (A) puts a known true Sharpe on a **flat** surface, where every firing is a false kill;
   the noise correlation is an assumption, anchored on the size of the recorded grids' adjacent differences (section (0)
   of that file: about 0.97 on the other axes) and left open on the lookback axis at 0.71 (iid signals at a 2× step) to
   0.93 (the recorded steps of H4's grids):

   | P(E6 fires on the 12-month burn-in), flat surface, first-axis ρ low to high | true SR 0.5 | 1.0 | 1.5 | 2.0 | 3.0 |
   |---|---:|---:|---:|---:|---:|
   | H5's shape: 3 × 3 × 2, a 2× lookback step | 95 – 79 % | **89 – 64 %** | 79 – 45 % | 67 – 28 % | 40 – 7 % |
   | The same span in finer steps: 5 × 3, a ×√2 step | 94 – 74 % | 86 – 56 % | 74 – 37 % | 58 – 20 % | 27 – 4 % |

   The chain to the paper-trading path, on the same flat surface and treating the stages as independent (that file's
   (D), an upper bound: E2, E3, E5, E8, E9, T6, T8 and T10 are left out), P(no E6 on the burn-in) × P(T1) × P(T7 on the
   decision-window grid): **at a true Sharpe of 1.0, 1.3 – 9.9 % on H5's shape and 1.8 – 14.2 % on the finer one; at
   1.5, 9 – 38 % and 12 – 48 %; at 2.0, 24 – 67 % and 32 – 76 %.** **This is not a finding that H4b or H5 had an edge,
   and it reopens neither:** the flat surface is an assumption, a real difference between neighbours is what the rule
   exists to catch, no test of the difference between adjacent runs has been made, and the user has decided twice that
   the rule stands.
6. **The design lesson for a sixth family's grid axes, to be applied before its freeze and never after a run.** Every H5
   cliff sat on the 7 → 14-day step, which is a fact about the grid's resolution and the E6 measure as much as about the
   family; how much of each cannot be told from a grid that was never designed to tell it. What can be measured, on the
   signal alone (`burnin_facts.txt` (6c)):
   * **A 2× step moves a lot of the book.** Between 7 and 14 days **70.8 %** of the universe names keep their side under
     H5's sign rule, between 14 and 28 days 75.6 %; at a step of about ×1.4 the figure is 78 to 82 %. So the rule
     compared books differing in a quarter to a third of their names. The two 2× steps are close, and the cliffs fell on
     only one, so the step's size does not explain the kill by itself.
   * **So: fix each axis's step by what neighbours share on the signal, before any run**, and record the figure in the
     document. Keep the span, refine the steps (5 points at ×√2 over the same 4×, instead of 3 at ×2), and put the
     primary on the grid at its centre, as H3 did and H4 and H5 did not (`docs/decisions/gate_c_h3.md` §5,
     `docs/HYPOTHESIS_H5.md` §2).
   * **A finer grid is a weaker kill and must be chosen as one.** With no noise a true linear fall along the axis has to
     be 81 % to fire E6 on five points against 60 % on three (`grid_kill_simulation.txt` (C): the plateau rule against
     the cliff rule). On a true fall of one half spread along the axis, at a maximum of 2, the firing rate falls from 65
     % to 45 %. A real fall of one half on one step still fires on either grid. The false-kill gain in the table above
     is modest; the lost power is real. A sixth family may take that trade before it runs. It may not re-take it
     afterwards, and it is not a repair for H5.
   * **Steps that move the book are real and are not engineered away.** On the volatility signal `top_n` 24 → 30 shares
     99.5 % of the legs, 30 → 36 only 62.9 % and 30 → 40 only 56.2 % (`(6c)`): the names ranked below 30 displace much
     of the legs, on a burn-in where few such names existed. H3b's decision-window cliffs sat on the same 30 → 40 step,
     which the designer knows (section 5).
   * **None of H5's burn-in Sharpes is used to pick anything here**: no parameter, lookback or variant. Only the size of
     the recorded adjacent differences enters, to anchor the simulation's noise. A family built from that grid (a 14-day
     lookback, a banded variant chosen for its 2.2) is post hoc on the burn-in, defeats the E6 rule and is not offered
     (`docs/decisions/gate_c_h5.md` §6).
7. **The adoption guard prices a new scale.** A baseline row is adopted only under identical risk and execution files
   (`cts/research/campaign_h3.py::_adoption_mismatches`; E-54's finding, kept by the user on 2026-11-06,
   `docs/decisions/h5_freeze.md` A3), so **a new scale means new baseline trials** (12 for H5's three). A family on H3's
   files adopts H3's rows at no read, as H4 did, and pays only for its twin (4).
8. **A directional vol-targeted book needs a larger scale, and H5's burn-in showed what that buys.** At 100,000 USD its
   dust was 25.3 % / 8.2 % of attempted orders and the participation cap rejected 16.3 % / 22.4 % of the traded notional
   (`docs/decisions/gate_c_h5.md` §3). A hedged 12-name book stays near H3's and H4's sizes at 10,000 USD (section 3.2).
9. **The designer's forecasts have run ahead of the system twice.** The fourth proposal called an INCONCLUSIVE the
   realistic positive outcome; E8 ended H4 after one trial. The fifth predicted "a kill after the two decision runs"
   (`docs/decisions/h5_proposal.md`, its recommendation and §5 (g)); **the kill came before any trial**, and no decision
   run was reached. The question it asked stays unasked (`docs/decisions/gate_c_h5.md` §6). Read section 5's odds with
   that record in mind.
10. **The infrastructure is proven and costs little to keep.** A full-window run of 237 symbols takes 37–106 min on the
    8 GB machine (`docs/decisions/h5_proposal.md` §1 item 6); H5's whole burn-in campaign of 58 rows took 10,315 s
    (`docs/decisions/gate_c_h5.md`); the campaign discipline is recorded (`docs/decisions/gate_c_h4.md` §6). Compute is
    not what limits the program.
11. **The decision window has been read by three families, and the burn-in by three as well.** H1 read its last 16
    months as its decision split and BTC's rules on the train split before them
    (`docs/decisions/next_family_proposal.md` §1); H3 and H4 read all of it, including per-name funding ranks and 21-1
    ranks; H5 read none of it. The burn-in has been read by 34 `H3-dev`, 83 `H4-dev` and 69 `H5-dev` train-only rows
    (`docs/BACKTEST_PROTOCOL.md` §5), so a sixth family's E6 on the burn-in runs on a year whose shape is known: BTC
    +254 % (`burnin_facts.txt` (7)), `market_vol_targeted` 2.09 at H5's scale
    (`docs/HYPOTHESIS_H5_calibration/campaign_e55.txt`). Section 5 lists what bears on each candidate.

---

## 2. Candidate families after H5

In this table `(n)` names section (n) of `h6_proposal_evidence/burnin_facts.txt`. `q` is the share of each leg replaced
per decision and the drag is the Sharpe cost of that turnover alone, 43.8 % × q × f / 5 %, at the book's ex-ante scale
factor f (`burnin_facts.txt` (3); E2 kills at a gross − net gap above 0.5). The floor is close to what was recorded:
0.32 for H3a against 5.150 − 4.820 = 0.33 on 2020H2 (`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`), 0.21 for H4a
against 2.936 − 2.709 = 0.23 on twelve months (`docs/HYPOTHESIS_H4_calibration/campaign_e52.txt`). Burn-in figures are
one rally year, 156 full-universe decisions from 2020-08-29, and **are evidence about no candidate's edge**.

| Family | Source of return | Information already read from the decision window | Engineering on top of what exists | Verdict |
|---|---|---|---|---|
| **Time-series momentum per symbol** (H5) | trend per name | none from H5: "does per-name trend exist after 2021?" stays unasked. H4a's cross-sectional 21-1 and H1's BTC rules are known (`docs/decisions/h5_proposal.md` §5); H5's burn-in grid is read | none: the code exists | **closed** (`docs/decisions/gate_c_h5.md`). The same signal again, on any grid chosen after that one, is the sheet's A2 (iii) moved outside the family (`docs/decisions/h5_freeze.md`) and is not offered |
| **Betting against volatility** (long the lowest-30-day-σ̂ quintile, short the highest, 6 + 6, daily decision) | a low-risk / lottery premium | **no per-name σ̂ ranking exists past 2021-01-31.** What bears on its legs is known: (i) the legs are BTC and majors against alts: on the burn-in BTCUSDT is in the low-σ̂ leg on **99.4 %** of decisions, ETC 66 %, BNB 63 %, ETH 37 %, the high leg CRV 51 %, SUSHI 40 %, OMG 38 % (`burnin_facts.txt` (2)), and the alts-against-BTC path of the window is known: `market_ew` +39.7 % in twelve weeks of 2021 then stopped, `btc_buy_hold` 0.285, `market_vol_targeted` negative in 2022 and 2025 (`docs/decisions/gate_c_h3.md` §3), plus BTC's rising share from 2022 by public knowledge; (ii) E8's names on the window, TRB, SOL, AVAX, AXS and BNB, are known large outcomes, and whichever of them a short leg held it would have fought (`gate_c_h3.md` §4, `gate_c_h4.md` §4); (iii) the forced closes, LUNA's among them, collapses a short leg gains from (E9); (iv) the regime and year tables of H3 and H4a (BEAR_HIGH_VOL −3.85 for H4a) | one `RankedLegsStrategy` subclass on the existing `cts/strategies/tsm.py::RealisedVolatility`, a β-balanced weight rule, a twin, `H6_SPEC`; no data; no scale change | **the candidate if item 1 of section 7 is yes.** The fifth proposal's premise is **not supported on the burn-in**: H3's short leg holds 1.22 of the 6 high-σ̂ names against 1.18 by chance, Spearman ρ(σ̂, funding) −0.068, and the book pays funding, 5.9 % of unit gross per year at the trailing rates (`(1)`). One rally year does not settle the window, so the stricter funding kill stays. q 0.058, drag 0.05: the cheapest book surveyed. The dollar-neutral form carries Σwβ −0.264 on a year BTC rose 254 %, so β-balancing is the primary. **The prior is contaminated by the known path (section 5), and that is the main reason it is not recommended over stopping** |
| **Illiquidity / volume premium** (long the low-volume names, short the high-volume ones) | payment for thin markets | the volume rank was computed at every decision as the universe rule, never as a signal; H3b's cliffs on `top_n` 30 → 40 at every lookback show thin names change a result (`gate_c_h3.md` §5); BTC and majors against alts, the known path reversed | inside the top 30: one class. Beyond rank 40: a new 1 h backfill (the union stops there, `docs/DATA_NOTES.md` §7; 492 perpetuals have bars up to 2025-05, 237 are in the store) and a new universe rule | **not offered.** Inside a liquid top 30 nothing thin is left to be paid for, and the book is partly the volatility book's mirror (the 6 highest-volume names hold 1.94 of the low-σ̂ leg, chance 1.20, `(4)`). Outside it the participation cap binds: 555 USD per fill for ranks 25–30 against 14,833 for the top 6 on the burn-in, and rank 40's median day was 3.7 M USDT in 2020-10 |
| **BTC leads alts** (hold the alts on the sign of BTC's last hour or day) | slow diffusion of market moves | BTC's path, hourly, in every run; no cross-lag statistic has been computed by anything, this proposal included | hourly decisions on a portfolio strategy (today one decision a day, `PortfolioStrategyBase.is_decision_close`), the allocator and logs at 24× the rate | **not offered on cost arithmetic.** Hourly: a flip on about half the bars is 526 % of gross per year, a drag of about 10 at f 0.1, and the next alt hour would need a slope of 0.13 on BTC's last hour (`(5)`). The mechanism is believed to live in minutes *(assumption; not reviewed)*, and the store holds 1 h bars. Daily: 21.9 % of gross per year, a drag of 0.49 at H5a's f, a slope of 0.023, and at that horizon it is a one-day market trend rule, a derivative of what H5 read on the burn-in |
| **Volatility regime, term structure, volatility risk premium** | (a) lower exposure when volatility is high; (b) a gate on an existing rule; (c) basis or option premia | (a) **is** `market_vol_targeted`, Sharpe 0.109 on the window, known; (b) the regime tables of H3a, H3b and H4a are known, so gating them is post hoc (`docs/HYPOTHESIS_H5.md` §4.1 calls a gate a new family); (c) nothing | (a) none; (b) one gate; (c) a backfill of delivery contracts (52 in the listing, not in the store, `docs/DATA_NOTES.md` §6) or an options vendor outside Vision | **not offered.** (a) is already read and is a benchmark; (b) is a derivative; (c) on delivery contracts is about two names, and E8 fires by construction on three or fewer, and basis is funding's cousin, so H3 bears on it. Options data is not in the store |
| **Short-horizon reversal** (long last week's or last day's losers, short the winners) | liquidity provision | none from a reversal statistic on the window. H4's and H5's 7-day burn-in rows are read, and H4a's 21-1 result is the same axis | one class | **not offered, but the fifth proposal's arithmetic is corrected.** "E2 is certain" assumed full replacement every day (q 1). Measured: the **1-day form** q 0.781, drag **0.88**: E2 fires. The **7-day form** q 0.300, drag **0.33**: not priced out, needing a gross Sharpe near 1.3 to clear T1. No mechanism beyond liquidity provision has been argued for it, and the choice of 7 days would not be clean of the rows above |
| **Order flow: the taker-buy share** (rank on the 7-day share of taker-buy quote volume) | persistent aggressive demand | **nothing: no strategy has read the column** (`taker_buy_quote_volume`, in silver, not on the loader's `Bar`). H4's result bears through overlap: on the burn-in the top leg shares 2.76 of 6 names with the 21-1 winners and 2.73 with the 7-day winners, chance 1.18, ρ +0.32; ρ −0.30 with funding (`(6b)`) | a daily taker series next to `daily_close` (E-51's pattern, with a byte-identity test), one class, a twin | **third, not recommended.** The only signal nobody can have read, with a path nobody can guess, in the store today: q 0.160, drag 0.24 for the 7-day form (the 1-day form, 0.88, is priced out). But nearly half its top leg is recent winners, so it is partly H4 at a shorter horizon; and the mechanism does not give the sign, since pressure can continue or revert, so the pre-registered sign would be an argument and T10 the only check. Published evidence is at minutes to hours *(assumption; not reviewed)* |
| **Positioning / crowding** (open interest, long-short ratios) | liquidation cascades, crowded books | none from these files, whose content the program has not inspected | a data task before any strategy (`docs/decisions/h5_proposal.md` §2) | **not now, for a stronger reason than last time.** The `metrics` files start 2020-09 for BTCUSDT and 2021-12 for ETHUSDT and SOLUSDT (measured on 2026-11-06, h5_proposal §2). So **no burn-in exists for a universe-wide family** and E6 cannot act before the window, unless 2022 is cut off as one: 2022-01 → 2025-05 is 3.42 years, T1 1.06, T2 2.85 at `N` = 101; 2023-01 → 2025-05 is 2.42 years, T1 1.26, T2 3.09 (`power_dsr_h6.txt` (C)). Rule R2 has no comparable row for either window, and the window would be picked with 2022's bear known |
| **New-listing drift** (short a perpetual over its first weeks, hedged) | supply overhang on newly listed tokens | **the first 60 days of every name were never traded** (`min_history_days 60`); the public narrative of 2023–2025's low-float listings is known to the designer, which is a read by other means | a backfill of about 255 more perpetuals (the union selects on later volume, so the store as it stands is selected on the outcome; `docs/DATA_NOTES.md` §7, §8, about one hour), a new universe rule by age, one class | **not now.** T4's 500 closed symbol-trades cannot be met at one trade per listing (perpetuals with funding files rise from 87 to 468 over the window, `docs/DATA_NOTES.md` §6), so it would be restated down towards H1's 100. Few names at a time, per-name outcomes highly dispersed: E8. The short side pays when funding is negative, as it often is on new listings *(assumption)*: E3. The burn-in is a rally with few listings, so E6 would fire for reasons unrelated to the drift |
| **Seasonality** (hour of day, day of week, around funding settlements) | flow patterns | no hour-of-day statistic has been computed; the decision hour is one fixed value in every family | intraday decisions | **not offered on cost arithmetic**: one round trip a day is 43.8 % of gross per year, a drag of 1.3 at f 0.15, and picking the hour is a selection over 24 |
| **Derivatives of H3, H4 or H5** (carry with momentum, position caps, a narrower universe, another lookback or buffer; a 14-day TSM, a banded book) | funding or price continuation | **all of it**: grids, regimes, years and E8's names on the window for H3 and H4; the whole burn-in grid for H5 | small | **not offered**: post-hoc families, which disclosure cannot make honest (`gate_c_h4.md` §7, `gate_c_h5.md` §6). H3b, the program's best result, is not re-offered under a new name |
| BTC-only rules, mean reversion in regimes, machine-learned rules | — | BTC's trend rules are known (H1: TSM −0.71, Donchian 0.09, buy-and-hold 0.60 on 2024-02 → 2025-05) | — | as in the three earlier proposals: later, if at all. Machine-learned rules would make the trial count a fiction |
| **Stop the family search** | none claimed | not applicable | one closing document (section 3.1) | **recommended.** A reasonable result of a discipline that worked: five families tested or closed, no threshold loosened, the test split unopened, `N` = 88 |

---

## 3. The recommended path and the alternative

### 3.1 The stopping record (recommended; E-58)

`docs/decisions/program_closure.md`, one document, no code and no run. What it would contain:

| Section | Content |
|---|---|
| Decision | the user's words and date; that the search stops and the platform stays |
| The record | one row per family: H1 FAIL (Gate C), H2 withdrawn, H3 FAIL (E4 / E6 / E7), H4 FAIL (E8), H5 closed before the freeze (E6 on the burn-in); trials spent; the record file; whether the decision window was read |
| The count | `N` = 88 and its split, 275 rows across all splits (`docs/BACKTEST_PROTOCOL.md` §5), that it never resets, the twelve slots left at p < 0.05 |
| What stays locked | the test split 2025-06-01 → 2026-10-15 is unopened and `config/test_split_opened.json` was never written; the three live-disable points stand; no paper path was built |
| What was established, as diagnostics and nothing more | H3b's 1.84, its T1 passing and T2 failing (p = 0.285 at `N` = 87), T7 and T8 failing; H4a's 0.70 and its three names; that no baseline passed the gate. **What is not claimed:** that any family has an edge, or that none has: H5's question and every candidate of section 2 stay unasked |
| The methods record | E8 and E6 as level tests (section 1, items 4 and 5); the grid-resolution lesson (item 6); the turnover arithmetic and its check (section 2); the facts of `h6_proposal_evidence/`, labelled train-only |
| What would reopen the search | a new proposal, with these rules stated in advance: `N` resumes at 88; every record above is disclosed; a mechanism or data the survey of section 2 did not have (positioning once it has a burn-in and a window of its own; **the data after 2026-10-15, a window nobody has read, which grows by a year a year**) |
| Keeping the platform | that the suite, the registry bootstrap and the harness stay runnable; the store's location and manifest; the retention of the run directories (32 GB for H3, 6.6 GB for E-55, in worktrees: `gate_c_h3.md` §6, `gate_c_h5.md` §4), any deletion being the user's decision, file by file |

### 3.2 Family H6 in outline, if item 1 of section 7 is yes

The proposed primary design, to be written into `docs/HYPOTHESIS_H6.md` with H4's structure. Values marked
*(assumption)* are design choices fixed before any run and justified in the document; values marked *(calibrate)* are
measured on the **burn-in only** (`H6-dev`, train-only, not counted); nothing is ever tuned on the decision window.

| Element | Proposed pre-registered rule |
|---|---|
| Universe, data, window, splits | **unchanged from H3 and H4**: the 237-symbol set, the causal daily universe (`top_n` 30), the decision window 2021-02-01 → 2025-05-31 with the 8,760-bar warm-up, the burn-in 2020-02 → 2021-01, the test split locked. No backfill |
| Signal | per universe symbol, the **trailing 30-day realised volatility of daily closes**, `cts/strategies/tsm.py::RealisedVolatility` *(assumption: H5's code, fixed before any volatility-ranked run read anything; 30 days, the lookback the basket estimator uses)*; a missing day means no signal |
| Legs | long the lowest quintile, short the highest, equal weight inside a leg, no buffer (`RankedLegsStrategy`, 6 + 6 at `top_n` 30): q 0.058 leaves a buffer nothing to save (`burnin_facts.txt` (3)) |
| Weights (H6a `lowvol_beta_balanced`, the primary) | the two legs scaled so that Σwβ = 0 on trailing β, unit gross: the long leg's share is β̄_high / (β̄_low + β̄_high). β is the slope on BTCUSDT over the trailing 30 daily returns, at least 20 pairs, else 1, computed causally from `view.daily_close` *(assumption: the allocator's parameters; a low-risk premium is a claim about risk-adjusted return, not a short-market bet)*. On the burn-in: β 0.84 and 1.37, long share 58.6 %, target net +0.171 of gross, ex-ante f 0.142 (`(2)`) |
| Weights (H6b `lowvol_dollar_neutral`) | ± ½ / 6, H4a's rule on the volatility signal. Σwβ −0.264 on the burn-in (range −1.053 … 0.257), ex-ante f 0.099; absolute Σwβ × f mean 3.0 %, above the 10 % cap of §7.4 on 2.6 % of decisions. Expected to fare badly on a burn-in where BTC rose 254 %: the designer's judgement, stated before any run |
| Sizing, costs, fills | unchanged: σ_target 5 % (H3 §3.2), the allocator's `BasketVolEstimator`, the 00:00–01:00 UTC close, fills at the 01:00 open, participation cap, taker 0.04 %, 2 bp slippage, funding at every settlement; multipliers 0.5 / 1 / 2 / 3 |
| Research scale, envelope | **10,000 USD, `config/execution/h3_research.yaml` and `config/risk/h3.yaml` unchanged** (hedged books: §7.3 and §7.4 apply). About 82 USD per name for H6b and about 139 long / 98 short for H6a, computed from the ex-ante f, which ran 17 % high on H4a's legs (0.147 against the recorded 0.126, `(7)`), against 105 for H4a; BTC's 50 USDT minimum clears, and BTC is in the long leg nearly always *(calibrate: dust and clips measured on the burn-in; nothing tuned)* |
| Baselines | the five H3 rows adopted, as H4 did (the guard passes on identical files; no new read); for T6 the twin **`naive_lowvol`** *(assumption: long below the median σ̂, short above it, equal weights, no quantile)*, 1× and three re-runs, 4 trials; T6 = net Sharpe above `market_ew` and the twin, the difference CI against the twin excludes 0 |
| Grid (fragility only) | `volatility.lookback_days {15, 21, 30, 42, 60} × universe.top_n {24, 30, 36}` = **15 points, the primary (30, 30) at the centre**, the quantile 20 % and the basket estimator's 30 days fixed *(assumption: section 1 item 6: neighbours on the lookback axis share 82–88 % of the legs on the signal alone, `(6c)`; the 30 → 36 step, at 62.9 %, is kept and stated)*. Burn-in first (30 train-only trials, E6 kill only), then the decision window for the first qualifying variant only; never a selection. Stated as a weaker kill than a 3-point axis (section 1) |
| Thresholds | the thirteen values unchanged; H3's restatements of T4, T6, T8, T9; rules R1 and R2. T4 is unlikely to bind: 12 names × q 0.058 × 1,581 days ≈ 1,100 closed symbol-trades, on burn-in turnover |
| E3 | **H1's reading, which cannot be loosened**, and a family-specific kill stricter than it, as the fifth proposal named: **funding received > 50 % of gross PnL kills**, so that a pass cannot be carry in disguise. On the burn-in the book pays rather than receives, so H1's rule (b) is the likelier of the two there; on the window neither is known |
| Kill order | H4's: E0 (the funding identity; the adopted `btc_buy_hold` hand check stands) → the two decision runs → E2 → E1 → E3 → **E8** → **E9** → the twin and the re-runs → E4 → E5 → the decision-window grid of one variant → E6 → inverted → E7 → the gate. E9 matters here: a short leg gains from names that collapse and are forced closed |
| Trial budget (validation-reading) | decision runs 2; cost re-runs 6; twin 4; grid 15; inverted ≤ 2: **27 to 29, `N` at the gate 115 to 117**, T2 at 0.01 (`power_dsr_h6.txt` (A)). One variant: 1 + 3 + 4 + 15 + 1 = 24, `N` = 112. Ceiling 60. A kill after the two decision runs costs 2, `N` = 90; E6 on the burn-in for both costs 0, `N` = 88 |
| What INCONCLUSIVE unlocks | Option A from H3 §11 and H4 §11 (paper trading at the research scale, 12 months, test split locked, no live path) *(section 7 item 6)* |

---

## 4. Data and engineering, and the E-task plan

**Data.** Nothing new on either path. The silver layer holds the 1 h klines, mark klines and funding of the 237-symbol
union (`docs/DATA_NOTES.md` §8); the store has no index or premium klines, no `metrics` and no delivery contracts
(`cts/data/binance_vision.py`). The test partition is untouched.

**Engineering. Task numbers continue from E-58; E-57 is reserved for a post-H5 hygiene task the orchestrator proposes
separately.**

*If item 1 is "stop":*

| Task | Scope | Size |
|---|---|---|
| **E-58 the closing record** | `docs/decisions/program_closure.md` as section 3.1; a README line and a `docs/BACKTEST_PROTOCOL.md` §7 line; a test that pins the status and `count_all()` 88, as `tests/test_h5_preregistration.py` pins H5's record | one session, no compute, no data read |

*If item 1 is "yes", the shape used for H5:*

| Task | Scope | Size |
|---|---|---|
| **E-58 `lowvol` strategies** | `cts/strategies/lowvol.py`: H6a, H6b and `naive_lowvol` on `RankedLegsStrategy` and `RealisedVolatility`, a causal β from `DailyCloseKnown`; `config/strategies/lowvol_*.yaml`, `naive_lowvol.yaml`; the runner's `H6_SPEC` (variants, the twin, `adopt_from_families=("H3",)`, prefix `h6`, `experiments_h6/`, a two-axis grid, the family-specific funding kill); causality, determinism and golden tests | one session |
| **E-59 the H6 document and its calibration** | `docs/HYPOTHESIS_H6.md` with H4's structure (§0 provenance incl. section 5 below, §2 the grid and its overlap figures, §8 the thresholds and the funding kill, §9 the budget with `N` = 88, §11 Option A, §12 the burn-in record), the calibration and the burn-in grid (30 train-only rows, under `H6-dev`), the envelope pre-flight; `power_dsr_h6.py` moved to `docs/HYPOTHESIS_H6_calibration/`. **The burn-in grid is the first real gate: if E6 fires for both, the family closes here as H5 did** | one to two sessions, about 3 h of burn-in compute (H5's 58 rows took 10,315 s) |
| **E-60 freeze and campaign** | the freeze sheet (as `docs/decisions/h4_freeze.md`), the tag, the `--dry-run` on a copy of the program registry, the campaign from a clean detached checkout in its own process session, the gate, `docs/decisions/gate_c_h6.md` | two runs, 1–4 h, before the first kill; 29 runs, 18–51 h of compute if every kill is passed |

Nothing touches live trading; the three live-disable points stay.

---

## 5. Provenance: what has already been seen, and the honest prior

**What the designer knows, stated so that the user can see what could have leaked into this choice, and to be disclosed
in any H6's §0 as H5's §0 disclosed H4.**

- **The market's path on the window**, from the baselines and from public knowledge: the 2021 rally and May crash, the
  2022 bear with LUNA and FTX, the 2023–2024 chop with early-2024's rally, the 2025 decline to April. **BTC's share of
  the market rose from 2022 into 2025, by public knowledge, not measured here.** For a low-volatility book this is the
  leak that matters: the long leg was BTC on 99.4 % of burn-in decisions, so the designer can guess the book's sign on
  most of the window from general knowledge, and a good decision-window result would be hard to tell from that guess. It
  did not choose the family (the fifth proposal named it before this reading) and sets no parameter, but it does inflate
  the prior.
- **The program's own reads:** H3a, H3b and H4a on the whole window, their years, regimes, grids and E8 names
  (`gate_c_h3.md` §3–§5, `gate_c_h4.md` §3–§5); the baselines' rows; H1 on 2024-02 → 2025-05 (`gate_c.md`); the runs'
  per-name volatility passed through the abnormal-volatility limit on the window, as refusals and never as a ranking.
- **No per-name σ̂ ranking and no taker-share statistic exists on any bar after 2021-01-31T23:59:59.999Z.** The H5 code
  computed σ̂ on the burn-in only; the volatility rank of a name has been computed by nothing but `burnin_facts.py`.
- **What this proposal read on the burn-in** (`burnin_facts.txt`): the rank relations, legs, β, ex-ante f and turnover
  of section 2, on 156 full-universe decisions, with no forward return, so **it has no estimate of any candidate's
  return on any window**. Those facts did shape this document: the carry-overlap measurement raised the volatility
  family's standing, the BTC-share measurement lowered it, and the β measurement chose H6a as its primary. They are
  disclosed for that reason.
- **The burn-in's shape is known** (section 1 item 11), including H4's and H5's grids. E6 on the burn-in is not a blind
  test of anything a designer reads the records of. The grid axes of section 3.2 were chosen from overlap on the signal
  alone, with H3b's `top_n` cliff known, and the axis was not moved to avoid it.

**The honest prior.** (a) The low-risk anomaly is among the better documented in equities and is contested in crypto;
its leverage-constraint rationale is weak where perpetuals give cheap leverage on BTC *(assumption; the program has not
reviewed the literature and will not cite it as evidence)*. (b) The program's own reading after five families: carry
showed the strongest result and did not survive; momentum's spread sat in three names; nothing else has been read. (c)
**E6 on the burn-in comes first and is in large part a test of level and noise** (section 1): at a true Sharpe of 1 it
fires 56 to 86 % of the time on the finer grid, more at a lower Sharpe, and a book against alts in a year that rallied
has a reason to read low there. (d) **E8**: six names a side, the outcomes dispersed, the same disguise as H4a's. (e)
**E3 and E9**: the book paid funding on the burn-in, and a short leg's gains from LUNA-like collapses are what E9 reads.
(f) Costs are not the risk: q 0.058. (g) **The designer's judgement, stated as such and not as a measurement, and with
the record of section 1 item 9 behind it:**

| Outcome if a sixth family runs (H6) | Cost | Rough odds |
|---|---|---:|
| Both variants fire E6 on the burn-in; closed before the freeze; the question stays unasked, as H5's did | E-58, E-59, about 3 h; 0 trials; `N` = 88 | about three in four |
| A kill after the decision runs (E2, E1, E3, E8, E9) or a FAIL at T1 | also E-60; 1–2 trials; `N` 89–90 | about one in five |
| A later kill or FAIL (E4, E5, E6 / T7 on the window's grid, E7's other tests, T8, T10) | up to 29 trials; `N` up to 117, T2 at 0.01 for any later family | about one in twenty-five |
| INCONCLUSIVE with T1 passing: the 12-month paper-trading path | up to 29 trials, then a paper path to build | about one in a hundred |
| PASS at about 2.7 | | not realistic, well under one in a thousand |

**The case against stopping, stated fairly.** A closure at zero trials costs little; the user accepted the same bet on
2026-11-06 on the cheap-kill understanding; a stop leaves "does a low-risk premium exist here?" unasked; and the same
designer who misjudged the last two families is now judging this one. **The reason the recommendation still falls on
stopping:** the bet was accepted to learn something about the decision window, H5 showed the cheap kill can arrive
without any such learning, and the arithmetic above says that is the likeliest outcome again. The user should spend the
sessions only if the question is worth them at about one chance in four of the first decision run even being reached.

---

## 6. What this proposal does not decide

Real capital and the user's risk tolerance (plan L.15; research settings only); the live path (none exists; Option A is
paper trading); whether the locked test split is ever used for anything but a passing family, which it does not
recommend (the rule of `docs/HYPOTHESIS.md` §6 stands); any change to the universe rule, the costs, the thresholds or
the kill levels (the gate refuses looser ones; stricter ones are a family's own choice, as the funding kill is). **Any
change to E6 on the burn-in:** section 1 measures the rule and does not recommend changing it. The code checks kill
levels and not where E6 runs, so a later family's document could leave the burn-in grid out, and that would be a
loosening made after seeing the rule act twice; if the user ever wants to reconsider it, that is a program-level
decision to take before any family is drawn, and H4b and H5 stay closed either way. Also not decided: the retention of
the run directories, and the literature review the prior declines to assert.

---

## 7. Decisions needed from the user before any task starts (E-58 waits on item 1)

1. **Spend validation-reading trials on a sixth family at all?** Stopping is a first-class option and keeps the record
   as it stands: H1 FAIL, H2 withdrawn, H3 FAIL, H4 FAIL, H5 closed before the freeze, `N` = 88, the test split locked.
   Going on means E-58 to E-60 with the odds of section 5 (g): most likely a closure at zero trials that says nothing
   about the window, a PASS not realistic, and T2 at 0.01 from the thirteenth trial, requiring 2.39 / 2.71 / 3.66 net.
   *(Recommended: stop, and write the closing record of section 3.1, E-58. Items 2–7 are then moot and are recorded as
   moot.)*
2. **Which family, if yes.** Betting against volatility with the stricter funding kill, or the 7-day taker-buy share
   (unread, with the sign an argument and half its top leg recent winners), or the 7-day reversal (not priced out, with
   no argued mechanism). Illiquidity, lead-lag, regime and term-structure rules, seasonality and every derivative of H3,
   H4 or H5 are not offered; positioning and new-listing drift need a data task first (section 2). *(Recommended if yes:
   betting against volatility: the cheapest book, nothing new in the store, the premise that held it back not visible on
   the burn-in, its contaminated prior disclosed.)*
3. **Budget shape.** Two variants + a 15-point grid for one of them + ≤ 2 inverted (27–29 new trials, `N` ≤ 117), or one
   variant (24, `N` = 112), or the same with H3's 18-point shape (`N` ≤ 120). *(Recommended if yes: two variants: H6a
   and H6b differ in what they claim, the second costs 4 trials only if it survives, and the decision between them is
   made by the kills, never by a reading. The 15-point grid with the weaker-kill statement of section 1 item 6.)*
4. **Scale and envelope.** Stay at 10,000 USD with `config/execution/h3_research.yaml` and `config/risk/h3.yaml`, or
   raise the scale with a new risk file as H5 did. *(Recommended if yes: stay: a hedged 12-name book holds about H4a's
   size per name, the envelope barely binds on the burn-in, and the guard then lets H3's rows stand. Raising costs 8
   more trials, `N` ≤ 125.)*
5. **Baselines.** Adopt H3's five rows and run the twin (4 trials); or run all at the family's own files (12 trials,
   nothing adopted). *(Recommended if yes: adopt, as H4 did; nothing new is read and T6's real comparison is the twin.)*
6. **What INCONCLUSIVE unlocks.** Option A (paper trading at the research scale, 12 months, test split locked, no live
   path) carried over from H3 §11 and H4 §11, or Option B (INCONCLUSIVE closes the family). *(Recommended if yes: A, as
   decided twice; it is the only path on which the family's most likely good outcome produces evidence, and forward data
   would clean what section 5 says the window cannot.)*
7. **The primary configuration's principle.** The 30-day σ̂ (H5's code), the 20 % quantile, β-balancing as primary, the
   funding kill and the grid of section 3.2, each axis's step recorded with its overlap on the signal: fixed in the
   document before any run and justified there, never tuned on the decision window. *(Recommended as written if yes;
   alternatives the user may prefer: a 60-day σ̂, or the dollar-neutral form as primary. H3's 3 × 3 × 2 grid shape is
   the stricter choice on a smooth fall and the costlier one in false kills.)*

Item 1 decides everything. On "stop", E-58 is the closing record and nothing else starts. On "yes", items 2–5 decide
whether E-58 starts; items 6–7 can wait until E-59's draft, but every one of them must be in the document before the
freeze or not at all.
