# Audit of the 2026-10-23 status report (items 1–8) and corrected report

Date 2026-10-23. Main at `967ac6f` (PR #9 merged). Every number below was produced by a run or a
script in this checkout; the scripts and their raw output are in `status_audit_2026-10-23_evidence/`.
Three things were executed for this audit:

| Run | Split | Registered as | Why |
|---|---|---|---|
| `audit-rank_carry-burnin-2020H2` | train 2020-08-01 → 2021-01-31 | `H3-dev` / `attribution` | the E-44 burn-in run of `rank_carry`, reproduced on main (final equity 11,580.78362100866976920399993, identical to the E-44 record) so that its fills, per-bar rows and allocation records exist for items 3–5 |
| `audit-buy_hold-validation-nohalt` | validation | `H1` / `benchmark_no_halt` | buy-and-hold with the drawdown halt and the daily-loss limit disabled (`drawdown_halt_pct` and `max_daily_loss_pct` set to 1000; everything else `phase1.yaml`), item 2. **This is the 38th validation-reading trial**; the row exists in `state/trials.db` of this checkout and must be exported to `config/registered_trials_h1.json` |
| price-only buy-and-hold from the silver store | validation | not a trial (no strategy, no harness) | cross-check of the run above at 50 % and 100 % exposure, with and without funding |

## 1. Verdicts

| # | Item | Verdict | Number | Evidence |
|---|---|---|---|---|
| 1 | T9 drawdown p95 of 36 % / 33 % against a 15 % halt | **not a bug** | observed max drawdown 15.19 % (H1a) and 15.08 % (H1b), both reached at the close that triggered the halt, equity flat afterwards; the 35.7 % / 33.4 % are the p95 of resampled hourly PnL paths that do not re-apply the halt | `cts/validation/bootstrap.py:287–313` (`max_drawdown_distribution`: stationary bootstrap of the hourly PnL, block 16, 2,000 paths, no risk engine); `docs/decisions/gate_c_evidence/s4-h1a-1x.md`, `s4-h1b-1x.md` and the `.png` tear sheets (drawdown panel) |
| 2 | buy-and-hold benchmark under the same halt | **not a bug, but the report was incomplete** | with the Phase-1 envelope (as pre-registered for every run): Sharpe 0.595, +9.73 %, max DD 15.36 %, halted 2024-07-05, 5 daily-loss flattens. Without the envelope: Sharpe **1.21** (Lo-adjusted 1.39), **+61.8 %**, max DD **24.4 %**, 2 fills, funding paid 225 USD. Price-only cross-check: +61.8 % / 1.21 / 24.5 % with funding, +73.1 % / 1.41 / 22.3 % without; at 100 % exposure +123.7 % / 1.36 / 37.2 % | `gate_c.md` §3; trial `audit-buy_hold-validation-nohalt` (`artifacts/runs/…/metrics.json`, `equity.csv`); `status_audit_2026-10-23_evidence/benchmark_dsr.py` |
| 3 | H3 price PnL: carry or beta | **needs more data** (it is not market beta; it is concentrated and mostly in the long leg) | long leg net +1,711 (price +1,622, funding +118, fees 29); short leg net −130 (price −334, funding +247, fees 43). Beta of the daily portfolio return to the equal-weight universe −0.002 (R² 0.001), to BTC −0.006 (R² 0.006); beta-explained PnL −27 / −89 USD of +1,581. Top 3 (CRV, THETA, LINK) = +1,030 = 65 % of net; without them +551 (+5.5 % of capital). 31 of 82 symbols positive, 51 negative, median 0 | `status_audit_2026-10-23_evidence/attribution.py` on `artifacts/runs/audit-rank_carry-burnin-2020H2/` (reconstruction ties to the metrics to the cent: price 1,288.22, funding 365.21, fees 72.65) |
| 4 | survivorship in the 237-symbol list | **not a bug** | the list is a data-loading superset built 2026-10-18 from Vision daily klines (month-end top-30 by trailing 30-day median quote volume, 2020-02 → 2025-05, plus every symbol ever in the daily top-30), flagged non-causal in the file itself; 49 of the 237 are ended/delisted histories and are loaded with their real data (LENDUSDT ended 2020-10 while in a leg and was force-closed). Membership is decided per day inside the harness from data through d−1: on 2020-08-01 25 candidates (12 excluded for under 60 days of history, 45 not yet listed), 30 names from the day candidates exceed 30, 75 candidates on 2021-01-31, 53 distinct members over the window. Loading symbols that list later changes no decision (truncation probe: only a diagnostic count differs) | `config/universe_screen.json` (`causality`), `cts/portfolio/universe.py`, `allocations.jsonl` (`excluded`, `candidates`), `tests/test_daily_universe.py`, E-44 verification probes (PR #9 description) |
| 5 | dust orders below the exchange minimum | **not a bug** | 0 of 1,738 fills are below the symbol's exchange minimum; 656 intents below it were skipped by the allocator before submission (2,858 USD in total, median 2.97 USD, all recorded) and 172 more were refused by the risk engine's 10 USD development minimum. No fee and no PnL from dust; the only effect is that the book drifts from its targets by the skipped amounts | `fills.jsonl` against `config/symbol_universe.csv` `min_notional` (default 5 USDT); `allocations.jsonl` `skipped`; E-44 record (`rejected 235: 172 < 10 USD`) |
| 6 | expectancy is a mean of ratios | **bug (formula); no effect on any decision** | `expectancy_fraction_of_notional = mean(pnl_i / notional_i)`. H1a: 0.1142 % (as reported) vs ≈ 0.1140 % as a ratio of sums; H1b: 0.2828 % vs ≈ 0.2810 %. E2 killed H1a on this number (0.114 % < 0.12 %); the corrected value is below 0.12 % too, E1 had already killed both variants, and T1, T2, T4, T6, T9, T11 each fail on their own | `cts/analytics/metrics.py:343`; `cts/research/experiments.py:233–242`; `gate_c_evidence/E2.json`, `runs.json` (`traded_notional_usd`, `trades.net_pnl_usd`). The ratio of sums is approximated from aggregates (Σ entry notional ≈ traded notional / 2); the exact value needs the per-trade list, which went with the Stage 4 worktree |
| 7 | correction for 37 trials | **not a bug: the gate applies the Deflated Sharpe Ratio** | T2 used N = 37 and p = 1.0. Net Sharpe needed for DSR p < 0.05 on 11,664 hours with H1a's moments (skew 0.40, kurtosis 31.5): **8.2** with the variance of all 37 registered Sharpes (sd 3.14, inflated by one-month probes), **2.4** with the variance of the 30 full-window trials (sd 0.46, rule R2); 1.42 with no deflation (PSR alone); the bootstrap T1 half-width is 1.70. With N = 38 the numbers are 8.25 / 2.42 | `gate_c_evidence/gate_inputs_leg_following.json` (`trial_count` 37, `dsr_p_value`), `E7.json`, `cts/validation/dsr.py`; `benchmark_dsr.py` |
| 8 | final sentence of the report | **wording error** | — | replaced below by "No detectable edge above passive exposure was shown" |

## 2. Detail

**Item 1.** The risk engine evaluates the drawdown at bar closes and flattens at the next open;
the observed maximum is therefore the drawdown of the triggering close (15.19 % and 15.08 %:
0.19 and 0.08 points above the threshold, the move inside that hour), and the equity is a flat
line after it in both tear sheets. Before the triggering bar the drawdown never reached 15 %,
by construction of the halt. T9 is a different quantity: it resamples the strategy's hourly
PnL (two thirds of which are zeros from the flat periods) into 2,000 synthetic paths and reads
the 95th percentile of their maximum drawdown. Those paths have no halt in them, so T9 measures
the drawdown risk of the rule's return stream, not of the halted system. That is what the
pre-registration says ("max-drawdown bootstrap p95 < 25 % of capital") and it is the
conservative reading, but the H3 pre-registration should say explicitly which of the two it
means.

**Item 2.** The envelope was applied to every run of the campaign, baselines included, because
HYPOTHESIS.md §7 pre-registered the limits as part of the system; T6 therefore compared like
with like. The comparison the report should have shown is both: under the envelope the rule
has Sharpe 0.15 / 0.28 against buy-and-hold 0.60; without it, buy-and-hold has 1.21 and the
rule has no un-halted validation run (producing one would be a new validation-reading trial
and would not change a FAIL that T4 and T11 establish without any Sharpe). Either way the rule
is below passive exposure. The un-halted benchmark also shows what the envelope cost the
benchmark itself: 52 points of return and a 24 % drawdown that the halt capped at 15 %.

**Item 3.** The reconstruction decomposes the +1,581 USD of `rank_carry` into legs. The long
leg (the six lowest-funding names each day) made +1,622 in price and +118 in funding; the
short leg (the six highest-funding names) lost 334 in price and received 247 in funding. The
daily portfolio return has no measurable market beta (−0.002 to the equal-weight universe,
−0.006 to BTC, R² below 0.01), and neither leg has one, so this is not accidental beta. It is
concentrated: three names are 65 % of the net result, and THETA alone was held long for 2,903
of its bars with no short bar. Funding is 23 % of the net. On six months with placeholder
parameters this cannot be separated into "carry" and "cross-sectional reversal of recently
sold-off names"; the H3 pre-registration must carry the per-leg and funding-versus-price
decomposition as a registered diagnostic, and a concentration statistic, so that the decision
window answers it.

**Item 4.** Survivorship enters a cross-sectional backtest in two places: the membership rule
and the data set. The membership rule here is causal by construction (data through d−1, 60
days of history, 20 observations in the window, positive median, ended symbols excluded) and
was tested equal to the E-42 reference on every day. The data set is the superset of symbols
that ever qualified over 2020–2025, so it includes names that did not exist or were illiquid
at the start (they are excluded day by day until they qualify) and names that were later
delisted (loaded with their real histories; the forced close at the last traded bar is E-43's
rule and is the one piece still to fix in the pre-registration: a real delisting has a notice
period). What the superset cannot do is change a decision: a run cut off ten days early is
identical on the common prefix.

**Item 5.** The simulator enforces the minimum before submission (allocator skip, recorded)
and the risk engine enforces its own minimum after it; nothing below either was filled. The
cost is drift from the targets, not PnL.

**Item 6.** The formula is wrong in general (a mean of per-trade ratios over-weights small
trades) and should be the ratio of sums. For H1 the two agree to the third digit because the
trades had near-equal notionals, and no gate decision depended on it. Fix in `cts/analytics`
(E-46 scope; can be pulled forward) and recompute the tear sheets then.

**Item 7.** The multiple-testing correction is already in the gate (T2). The threshold of
"about 1.7" quoted in the report was T1 (bootstrap interval), not T2. Under rule R1 with the
probe-contaminated variance no strategy can pass T2 on this split (required 8.2); under rule
R2 (variance from full-window trials, adopted in PR #6 for the next family) the requirement is
2.4. Both are far above anything seen.

## 3. Reruns and their effect on closed conclusions

| Rerun | Needed? | Effect on closed conclusions |
|---|---|---|
| H1a / H1b on validation without the halt | no | none: the FAIL rests on T4 (27 / 26 trades) and T11 independent of the halt; a rerun would spend two validation trials |
| `s4-h1a-1x` reproduction for the exact ratio-of-sums expectancy | optional | none: both readings are below 0.12 % and E1 killed first |
| the five H3 burn-in runs | no | the mechanics stand; `rank_carry` reproduced exactly on main |
| export of trial 38 (`audit-buy_hold-validation-nohalt`) to `config/registered_trials_h1.json` | **yes, before any H3 validation run** | N for the deflation of every later family is 38, not 37 |
| expectancy formula fix and tear-sheet regeneration | yes (E-46 scope) | numbers change in the third digit; no decision |
| T9 semantics, per-leg decomposition, concentration diagnostic, delisting rule | yes, in the H3 pre-registration (E-47) | none for H1; required for H3 to be decidable |

## 4. Corrected status report

Under the protocol, nothing has been shown to be profitable. One family was tested
out-of-sample and failed. The second exists only as mechanics runs.

**H1 (BOS/CHoCH on BTCUSDT 1h), validation 2024-02 → 2025-05, 37 registered trials.**

| Run | Net Sharpe | 95 % CI | Net return | Closed trades | Max DD (path) | T9 p95 (bootstrap, no halt) | Halted |
|---|---|---|---|---|---|---|---|
| H1a | 0.15 | −1.56 to 1.84 | +1.6 % | 27 | 15.2 % | 36 % | 2024-07-13 |
| H1b | 0.28 | −1.49 to 1.96 | +3.7 % | 26 | 15.1 % | 33 % | 2024-08-14 |
| buy-and-hold, same envelope | 0.60 | −1.25 to 2.40 | +9.7 % | 6 (flattens) | 15.4 % | 35 % | 2024-07-05 |
| buy-and-hold, no envelope | 1.21 | — | +61.8 % | 0 | 24.4 % | — | no |

Both variants failed six criteria. They trade too rarely for the gate (about 20 trades a
year against 100 required), the pre-registered envelope halted every non-flat run inside a
30 % BTC correction, and the confidence intervals span both signs. The train split told the
same story with the limits disabled (Sharpe 0.19 to 0.25, drawdowns above the unit, costs 38
to 72 % of gross). No detectable edge above passive exposure was shown; the line is closed.

**H3 (cross-sectional funding carry), burn-in 2020-08 → 2021-01, train, placeholders, not
evidence.** Five mechanics runs at the 10,000 USD scale: `rank_carry` +15.8 %, buffered
+13.6 %, `rank_carry` under phase1 limits +15.2 %, `market_ew` +0.8 % (halted September
2020), `naive_carry` −3.3 %. For `rank_carry`: long leg +1,711 net, short leg −130; funding
23 % of the net; no market beta; three names 65 % of the result; gross exposure 18 % of
equity under the 5 % volatility target. On six months the standard error of an annualised
Sharpe is about 1.4, so these numbers carry no information about edge. What they do say is
what the pre-registration must decide: the signal definition, the volatility target against
the minimum notionals, the per-leg attribution, a concentration diagnostic, the delisting rule.

**Platform.** Works: deterministic byte-identical reruns, causality verified by perturbing
the future on real data, a registry that has counted every validation read (38 now), a test
split never opened, 690 passing tests, a 237-symbol store. Weak: statistical power (a passing
Sharpe on the 16-month split is 2.4 under rule R2), about an hour per decision-window run, no
per-leg attribution in the harness metrics, an uncalibrated development risk file until E-45,
the expectancy formula.
