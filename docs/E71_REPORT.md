# E-71 report: full system evaluation and robustness work

**Status: final, 2026-11-13.** This is the report `docs/E71_PROTOCOL.md` promises. Everything in it was measured on
the train split (2020-02-01 → 2024-01-31). No validation or test bar was read, no validation-reading trial was
spent, nothing was decided about H1 to H5, and nothing here is a promise of profit: a train-split result is a
description and, at best, a candidate (section 9).

**Addenda of 2026-11-16 (sections 12 and 13).** The owner decided on defect S3: an opt-in rule (section 12, which
also corrects one statement of section 10). The rule's effect was then measured (section 13), which turns the
unplanned comparison of section 6.7 into a measurement for three of its four years. Sections 1 to 11 are as they
were written on 2026-11-13.

**Addenda of 2026-11-17 (sections 14 to 16).** The owner decided on the permanent halt of
`config/risk/phase1.yaml`: it is kept (section 14). And on defects S4 and S2: an opt-in rule each (sections 15 and
16).

**Addendum of 2026-11-18 (section 17).** The owner decided on defect S14: an opt-in rule. The section also corrects
a count the owner was given before deciding, which was wrong in the direction of the session's own recommendation.
Section 18, later the same day: shown the corrected count, the owner let the choice stand. Section 19, the same day:
the owner decided on defect S1, which is kept as it is and stated in the protocol. With it every defect of item 1 of
section 10 is decided. Section 20, the same day: on the owner's word the dated E-71 block was appended to the
closing record of the program. Section 21, the same day: two local tags keep the two probe commits. Section 22, the
same day: what was and was not done under a general permission the owner gave. Section 23, the same day: on the
owner's word the branch is pushed and a PR is opened; nothing is merged. Section 24, the same day, after the merge:
the owner merged the PR, GitHub's CI did not run, and the same checks were made on a clean checkout of main instead.
Section 25, the same day: on the owner's word the two probe tags are pushed and the scratch data is deleted, after a
manifest of every file of it was committed. Section 26, of 2026-11-19: on the owner's word a second dated block of
E-71 was appended to the closing record, for what happened after the first.

| Item | Value |
|---|---|
| Task | E-71, on the owner's task prompt of 2026-11-11 |
| Branch, base | `claude/e71-system-evaluation`, cut from main `c61f549`; commits titled `E-71 (k)`, the evidence complete at `E-71 (44)`; never pushed |
| Rules fixed beforehand | `docs/E71_PROTOCOL.md` (committed before any run) and five addenda under `docs/e71/` |
| Data read | train split only: exploration 2020-02-01 → 2023-01-31; holdout 2023-02-01 → 2024-01-31, opened once |
| Runs | 1,584 runs on market data, every one completed, none refused by a guard; 19.5 machine hours |
| Evidence | `docs/e71/evidence/`; every table of this report is in `docs/e71/evidence/tables.md` (cited as T1 to T18) |
| Run index | `docs/e71/evidence/holdout/registry_rows.json` and `launcher_log.jsonl`: every run's id, command, commit, configuration hashes and `data_manifest_hash` |

## 1. Summary

**The system as it stands (Phase 1).**

* *One coin at a time.* On nine coins chosen by a rule that reads no price, over 2020-09-01 → 2023-01-31, no
  strategy has a pooled Sharpe ratio that can be told from zero. BOS/CHoCH, the system's own rule, has a negative
  point estimate in both variants (−0.40 and −0.39, intervals about [−1.65, +0.80]); the best baseline is the
  Donchian breakout at +0.29 [−0.91, +1.50] (T1).
* *Under its own risk file* (`config/risk/phase1.yaml`: a 1,000 USD position on 2,000 USD and a permanent halt at a
  15 % drawdown) the result of a run is mostly the time to its halt: 184 of 204 per-coin runs record the halt, all
  108 on the nine voting coins, and the median run spends 74 % to 89 % of the window halted (T3). The halt does
  bound the loss: no run lost more than 18.7 % of its equity, the collapse of LUNA included.
* *The three hedged books* (`rank_carry`, `rank_carry_buffered`, `rank_momentum`, on 237 symbols under
  `config/risk/h3.yaml`) show Sharpe ratios of 2.94, 2.77 and 1.76 with drawdowns under 5 % (T5). These are
  in-sample numbers on a window the books' own development read, for families (H3, H4) that their pre-registered
  gates decided FAIL. E-71's controls find no look-ahead in them and no dependence on one symbol or month, and they
  find that most of the result was earned in 2020 and 2021 (sections 3.3 and 6). They do not change the families'
  decision and cannot.

**Defects (Phase 2).** Ten were proven by a test that failed on the code as it stood. Five could not move a
recorded number and are fixed. Five would move one, or are a choice of rule, and wait for the owner with a
reproducer and a measured effect each (section 4). On E-71's own baselines the open ones move a result by about one
percentage point of equity at most, because the permanent halt ends those runs early. One of them (S3, the leverage
cap resizing a reversal) is far larger where no halt ends the run: an earlier record of the program shows about
1,000 USD on a 1,000 USD unit over four years of BTCUSDT (section 6.7).

**Improvements (Phase 3).** Eighteen candidates (46 variants, every one counted) were read by the acceptance rule
fixed before any of them ran. **None passes.** The nearest, volatility-scaled entry size on BOS-entry/CHoCH-exit,
passes eight of nine lines and fails the ninth: its improvement (+0.47 of Sharpe, [+0.08, +0.88]) is not larger
than the best of 46 unrelated tries is expected to be (p = 0.54). The drawdown brake for the books never acted on
the two hedged books, so it is neither credited nor blamed (section 5).

**Trying to break it (Phase 4).** Ninety-seven runs made again from a fresh checkout are identical to their
originals, and the two committed development rows that E-71 repeated are reproduced on the final code. Acting late
does not help either primary book and finds no look-ahead in them; it *helps* both BOS/CHoCH variants, which is a
flag against the rule's entry timing and not a finding. No result hangs on one coin, symbol or month. The
random-entry control did not validate on real bars and is reported, not read. Four independent reviews of the
measurement and of the rule's code left no defect standing, and a fifth found no mismatch between this report and
the evidence in the part it traced (section 6).

**The holdout** (the last year of the train split, opened once for three cells fixed in writing). Volatility
scaling on the two BOS/CHoCH variants is *consistent*: +0.30 of Sharpe on each, with intervals just above zero. The
regime gate on the breakout is *contradicted*. Consistent means "not contradicted" and nothing more: all three cells
had failed the acceptance rule and stay failed, and BOS/CHoCH lost on the holdout with and without the overlay
(−1.22 → −0.92 and −1.64 → −1.33) (section 7).

**What is better than before.** Not the returns: no change to a strategy or to a risk rule is proposed, because
none survived. What changed is correctness and measurement: five defects fixed with their tests; an evaluation
module, a launcher that enforces the data limits, the acceptance rule and the controls as tested code; a register
of the risk envelope's open defects with their measured effect; and a measured description of what the system does
on fifteen coins and nine books, with its uncertainty.

## 2. What ran, and where each number comes from

Every run was made by `scripts/experiments/e71_run.py` from a clean detached checkout of a committed SHA, one
process at a time, reading the store with `--data-dir`, writing a scratch registry (`state/e71/trials.db` of the
task's worktree) and scratch artifacts (`artifacts/e71/`). The launcher runs entries of a committed manifest and
nothing else, and refuses a window outside the train split, a window past 2023-01-31 without `--holdout`, a dirty
checkout, and a strategy of the closed family H5.

| Step | Manifest | Runs | Checkout | What |
|---|---|---:|---|---|
| Smoke, identity references | `run_manifest.json` | 1 + 3 | `31c4350` | one month of BTCUSDT; three runs that repeat earlier ones (section 6.5) |
| Per-coin baselines | `run_manifest.json` | 361 + 48 | `31c4350` | 6 strategy-variants × 15 coins × 2 envelopes × 2 costs and one `flat`; BTCUSDT and ETHUSDT again from 2020-02-01 |
| Books | `run_manifest.json` | 19 + 6 | `31c4350` | 9 books × 2 costs and `flat` as they stand; the 3 passive books without the halts |
| Defect probes | scratch manifests | 30 + 15 | `f6b70a7`, `3381399` | the S2 and S3 patches, never merged (section 4.2) |
| Per-coin overlays | `run_manifest_phase3.json` | 468 | `c524c38` | 37 variants × 9 coins, the primary values also at 2× |
| Book overlays | `run_manifest_phase3.json` | 12 | `c524c38` | the brake on 3 books at 3 values, the primary also at 2× |
| Lag and replay controls | `run_manifest_phase4.json` | 225 + 15 + 8 | `c524c38` | 5 strategy-variants × 5 lags × 9 coins; 15 replays; 2 books × 4 lags |
| Clean rerun | `run_manifest_rerun.json` | 97 | `80d663e` | 3 references, 90 per-coin runs, 4 book runs (section 6.5) |
| Holdout | `run_manifest_holdout.json` | 276 | `80d663e` | 216 per-coin, 54 overlay, 6 book runs on 2023-02-01 → 2024-01-31 |
| **Total** | | **1,584** | | |

Between `31c4350` and `c524c38` the engine (`cts/backtest`, `cts/risk`, `cts/execution`) changed only by the five
fixes of section 4.1. After `c524c38` nothing a run executes changed except the launcher: `git diff --name-only
c524c38..HEAD -- cts scripts` lists the analysis modules under `cts/research/`, their scripts, and
`cts/research/e71_launcher.py` (the holdout gate and the dry run's text).

**Twelve entries of the first manifest did not run, by their own condition:** the signal-level run of a hedged book
is made only if its as-is run records a halt, a stop or a daily-loss flatten, and none of the six did.

**Never run, by the guards** (protocol section 3.3): `tsm_vol_scaled`, `tsm_vol_scaled_banded` and `naive_tsm`
(family H5 is closed and refuses every trial), and volatility scaling or a band on `tsm_12_1` (H5 in substance).
Nothing was relabelled.

**How a number is computed.** Hourly returns annualised with 8,760 periods. A book and an as-is run are read on
equity. A signal-level per-coin run is read per unit of notional, `(E_t − E_{t−1}) / 1,000 USD`, which is additive:
a drawdown of 1.05 is 1.05 times the unit position, and a short can lose more than one unit. "Pooled" is the
equal-weight mean of the nine voting coins' unit returns, hour by hour. Intervals are 95 % stationary-bootstrap
percentile intervals (2,000 replications, seed 20261017, the block length of `docs/BACKTEST_PROTOCOL.md` §6).
Costs are a 0.04 % taker fee and 2 bp of slippage per fill and funding at every settlement; "2×" doubles fee and
slippage.

**Two envelopes.** "As it stands" is the committed risk file. "Signal level" (`config/risk/e71_signal_level.yaml`,
new) is the same file with the daily-loss limit, the drawdown halt and the volatility limit set so that they cannot
bind, on 100,000 USD so that leverage cannot bind either. It measures the rule without the stops. It is a measuring
scale and not a proposal: nobody should run it.

**The coins.** Ranks 1 to 3, 15 to 17 and 29 to 31 of the first causal volume list with 30 names (2020-08-31):
BTCUSDT, ETHUSDT, LINKUSDT; ATOMUSDT, ZECUSDT, ETCUSDT; ZILUSDT, DASHUSDT, IOTAUSDT. These nine vote. Six coins
whose contract ended inside the window (BTTUSDT, BZRXUSDT, DODOUSDT, LENDUSDT, LUNAUSDT, YFIIUSDT) are a stress set:
reported, never voting. The per-coin window starts on 2020-09-01, the day after the ranking day.

## 3. Phase 1: the system as it stands

### 3.1 One coin at a time, without the stops (T1, T2, T4)

| Strategy | Pooled Sharpe, 1× | 95 % interval | 2× | Coins above 0 | Max drawdown (units) | Worst month |
|---|---:|---|---:|---:|---:|---|
| `bos_choch/bos_entry_choch_exit` | −0.40 | [−1.65, +0.79] | −0.53 | 4 of 9 | 1.05 | −0.30 (2021-01) |
| `bos_choch/leg_following` | −0.39 | [−1.64, +0.80] | −0.53 | 5 of 9 | 1.13 | −0.30 (2021-03) |
| `buy_hold` | −0.08 | [−1.23, +1.12] | −0.08 | 2 of 9 | 3.82 | −0.84 (2022-04) |
| `donchian_20_55/long_short` | +0.29 | [−0.91, +1.50] | +0.28 | 6 of 9 | 2.19 | −0.19 (2022-04) |
| `tsm_12_1/long_flat` | −0.08 | [−1.14, +1.16] | −0.08 | 3 of 9 | 2.52 | −0.41 (2022-01) |
| `tsm_12_1/long_short` | −0.03 | [−1.09, +1.22] | −0.03 | 4 of 9 | 2.51 | −0.41 (2022-01) |

* Every interval holds zero and is about 2.4 wide. Twenty-nine months of nine correlated coins cannot separate a
  Sharpe ratio of −0.4 from one of +0.3. That is the main fact of this table, not the ordering of its rows.
* BOS/CHoCH trades often (8,514 and 10,846 fills over 34 signal-level runs, T14), so costs matter to it: doubling
  fee and slippage takes 0.13 off its Sharpe ratio and nothing off the slow baselines'.
* By year (T1): BOS/CHoCH lost in 2021 (−67 % and −56 % a year per unit) and was mixed in 2022; the breakout
  earned in 2021. By BTC regime: three quarters of the hours are `SIDEWAYS`, where both BOS/CHoCH variants lose
  about 42 % a year per unit; they earn in the two `BULL` regimes, which hold 14 % of the hours.
* No result hangs on one coin or one month for BOS/CHoCH (negative without any of them) or for the breakout
  (positive without any of them); `buy_hold` and `tsm_12_1` change sign with one month left out (T8).
* The stress set (T4) is a list of what a dying contract does to each rule and is not pooled. The extremes are
  LUNAUSDT: `buy_hold` ends at −2.48 units after a drawdown of 75.6 units (its open profit had passed 70 units
  before May 2022, and a long pays funding on the notional it has grown to), while BOS/CHoCH ends at +3.2 and +4.0
  units on the same coin.
* A position still open at the last bar pays no exit in the engine (register entry S11). The cost that would have
  been paid is reported beside every run (`unpaid_exit_cost_of_capital` in `runs.csv`); the largest is 0.3 % of the
  unit and it changes no reading.

### 3.2 One coin at a time, as the system stands (T3, T17)

`config/risk/phase1.yaml` puts 1,000 USD on 2,000 USD of equity and halts for the rest of the run at a 15 %
drawdown.

* **All 108 runs on the nine voting coins halted** (six strategy-variants, two cost levels), and 52 of 72 on the
  stress set. With the 24 whole-window runs of BTCUSDT and ETHUSDT that is 184 of 204. The median maximum drawdown
  is 15.2 % to 15.4 %, the halt itself; the median run is halted for 74 % to 89 % of its closes.
* What a run earned is therefore what it had earned when the first 30 % adverse move of its position arrived. The
  median net result over the nine coins lies between −8.9 % and +3.8 % of equity depending on the strategy, with
  single runs from −15.4 % to +72 %.
* On the whole window from 2020-02-01 (T17), every BTCUSDT strategy that held a position in March 2020 records its
  permanent halt between 12 and 19 March 2020, six weeks into a three-year window.
* The halt does what it is for. The worst of the 204 as-is runs lost 18.7 % of its equity (`buy_hold` on YFIIUSDT
  at 2×); the overshoot beyond 15 % is the move between the close that trips the halt and the open that fills the
  flatten. On LUNAUSDT the as-is `buy_hold` was halted on 2021-02-19 with +51 % and never met the collapse that
  took the same rule without the stops through a drawdown of 75 units.

**Reading.** Under this file the system is a rule plus a fuse that blows once. It bounds the loss per run and it
makes the long-run result of any rule unreadable, because the run ends early. Whether the halt should resume (as
`config/risk/h3.yaml` does for the books, with a cooldown and a final stop) is a design decision that E-71 did not
take: a halt that resumes is a different, weaker protection, and it was not among the candidates fixed in
addendum 1.

### 3.3 The books as they stand (T5)

237 symbols, the causal daily top-30 universe, `config/risk/h3.yaml`, 10,000 USD, 2020-02-01 → 2023-01-31.

| Book | Net | Sharpe 1× | 95 % interval | Sharpe 2× | Max drawdown | Worst month | 2020 | 2021 | 2022 |
|---|---:|---:|---|---:|---:|---|---:|---:|---:|
| `rank_carry` | +53.7 % | +2.94 | [+1.73, +4.02] | +2.58 | 4.5 % | −1.3 % | +20.8 % | +22.5 % | +1.5 % |
| `rank_carry_buffered` | +51.0 % | +2.77 | [+1.57, +3.83] | +2.47 | 3.9 % | −1.5 % | +21.6 % | +20.5 % | −0.5 % |
| `rank_momentum` | +28.2 % | +1.76 | [+0.53, +3.03] | +1.47 | 4.6 % | −2.1 % | +12.4 % | +9.3 % | +2.8 % |
| `rank_momentum_buffered` | +25.0 % | +1.62 | [+0.38, +2.89] | +1.47 | 5.1 % | −2.2 % | +11.2 % | +7.7 % | +2.6 % |
| `naive_momentum` | +12.8 % | +0.84 | [−0.22, +1.96] | +0.77 | 4.6 % | −1.9 % | +2.8 % | +6.7 % | +0.4 % |
| `naive_carry` | +0.1 % | +0.03 | [−1.04, +1.09] | −0.10 | 10.7 % | −2.9 % | −3.7 % | −4.9 % | +12.6 % |
| `market_vol_targeted` | +11.1 % | +0.70 | [−0.36, +1.78] | +0.69 | 10.4 % | −2.6 % | +7.7 % | +7.2 % | −8.0 % |
| `btc_buy_hold` | +6.5 % | +0.35 | [−0.77, +1.53] | +0.35 | 11.7 % | −5.6 % | +11.4 % | −0.4 % | −5.0 % |
| `market_ew` | +1.6 % | +0.15 | [−0.89, +1.33] | −0.10 | 26.0 % | −22.8 % | +1.6 % | 0 | 0 |

What must be said beside these numbers:

1. **They are not new and not out of sample.** The exploration window is inside the windows that H3's and H4's
   development and decision campaigns read. Both families are FAIL in `config/family_decisions.json`. A high
   in-sample Sharpe ratio of a rule whose family failed its pre-registered gates is what selection on this window
   looks like; it is not evidence against the gates.
2. **The result is front-loaded.** The two carry books earned about 21 % in each of 2020 and 2021 and nothing in
   2022 (+1.5 % and −0.5 %); the momentum book fell from +12.4 % to +2.8 %.
3. **The carry book's result is mostly not carry.** Of `rank_carry`'s +53.7 %, price moves are +45.3 %, funding
   received 15.7 %, and fees and slippage cost 7.3 % (T5, second table). Three quarters of what the book named for
   funding earned came from the relative price moves of what it held.
4. **The books are small.** Their mean gross exposure is 13 % to 20 % of equity. A 3.9 % drawdown on equity is a
   drawdown of roughly a fifth of the capital actually deployed.
5. **`market_ew` shows the fuse on a book, and the reference beside it is not a basket.** As it stands the
   long-only book records four halts and its final stop in 2020, ends +1.6 % and is out of the market for 79 % of
   the window. Without the halts (`config/risk/e71_h3_signal_level.yaml`) the same book ends +633 % (+199 % in
   2020, +172 % in 2021, −14 % in 2022) with a 35.8 % drawdown. That second figure is not what an equal-weight
   basket did. The file keeps `h3.yaml`'s caps of 1,500 USD per order and per position, which were sized for
   10,000 USD, and an order above the order cap is refused, not reduced. As the equity grew the book could no
   longer place its orders: in 2021 the engine approved 836 decisions in full and 333 reduced and refused 8,811 for
   the two caps, and in the whole of 2022 it approved 12 in full and 205 reduced against 10,440 refused (7 USD of
   fees in the year). The book held 15 names on average at 47 % gross, and its −14 % of 2022 is the loss of a book
   that had all but stopped rebalancing, not of the market. The pair shows that the stop cost this book the
   rise of 2020 and 2021 on this one path. It does not show what an unstopped basket would have lost in 2022, and
   it says nothing about what the stop saves when the market does not rise.
6. `btc_buy_hold` without the halts ends −4.5 %, on a position that averaged 28 % of the equity: its price result
   (+16.9 % of capital) is smaller than the funding a long paid over the window (21.4 %).

The controls of section 6.4 were run on `market_ew` and on the two primaries, `rank_carry_buffered` and
`rank_momentum`.

## 4. Phase 2: defects

The audit covered look-ahead, fill prices, fees, funding sign and timing, slippage, minimum sizes, leverage,
margin and liquidation, limits that do not bind, position accounting and data gaps. About twenty suspects were
listed in the protocol before any run. Each was either proven by a test of the correct behaviour that failed on the
code of `c61f549` (`tests/test_e71_defects.py`) or dismissed with its reason. The register is
`docs/e71/defects/README.md`; this section is its summary.

### 4.1 Fixed (a fix cannot move a recorded number)

| # | Defect | Why no recorded number can move |
|---|---|---|
| S13 | The single-symbol command rejected every order of a coin outside the committed five-row registry and ended "completed" and flat | every recorded single-symbol row is BTCUSDT |
| S8 | The single-symbol harness never charged a funding settlement that fell inside a gap of the klines | BTCUSDT's klines have no gap in the recorded windows |
| S12 | An error while a run was set up, after its trial was registered, left the row `running` for ever | no recorded row is `running` |
| — | A window past a symbol's delisting ended the single-symbol command with a traceback instead of exit 2 | an input that crashed |
| S18 | A limit order was approved and filled at the market price beyond its limit | nothing in the repository emits one |

They were made by the `changing-pinned-behaviour` method: a logging probe over the whole suite on the unfixed code
predicted that no existing test would move, and none did. The table of what was and what is now is
`docs/BACKTEST_PROTOCOL.md` §13. The fixes were made after the 409 per-coin baselines had run on the unfixed code,
and the clean rerun of section 6.5 repeats 63 of those baselines on the fixed code.

S13 is why every per-coin run of E-71 went through the symbol-set harness with a one-symbol file: before the fix,
a run of ETHUSDT through the single-symbol command would have reported a flat, "successful" backtest.

### 4.2 Open, for the owner's decision (a fix could move a recorded number, or is a choice of rule)

| # | Defect | Measured on E-71's baselines |
|---|---|---|
| S2 | The abnormal-volatility limit cannot act in the first 744 in-window bars (31 days) of any run: the warm-up bars do not feed it | patched in a probe: 2 of 30 runs change (`buy_hold` on BTCUSDT +63.8 % → +62.7 %, on ETHUSDT −10.6 % → −10.2 %) (T15) |
| S3 | The leverage cap looks at the filled book only: two symbols opening at one close can exceed it, and the opening leg of a reversal is cut by the position its own closing leg closes | 48 reduced orders, all in `leg_following` as it stands (14 of 34 runs) (T14); patched in a probe: 3 of 15 runs change, by under one point of equity (T15) |
| S4 | A risk flatten is asked for once; if its order does not fill (a zero-volume open), the position stays open while the engine reports `halted` | 1,402 flatten requests in 192 runs, none left a position open (T14): it did not occur here and stays possible on thinner data |
| S1 | An exit above the participation cap fills in full and is logged as a partial fill | no money; 755 of 2,023 signal-level excess records and 254 of 839 as-is ones are such exits (T14): the counters overstate how binding the cap was by about a third |
| S14 | After an exception on one intent the risk engine rejects every later intent of that close, exits included: `docs/RISK_POLICY.md` §5 says so and §4 says an exit is never blocked | not measurable: no run shows an engine exception |

Each has a failing test (kept as `xfail(strict=True)`, so the suite fails the day one of them starts to pass
unnoticed) and, for S2 and S3, a patch file (`docs/e71/defects/s2_probe.patch`, `s3_probe.patch`). **What E-71
measured is the effect on its own train baselines. What a fix would do to a recorded H1, H3 or H4 number is not
known**: those rows are on validation data, which this task does not read. S3's patch is one possible rule, not the
only one, and its two-symbol form is not measured because no per-coin run can show it.

**S3's reversal form was on record before E-71, and its effect is not bounded by the figure above.**
`docs/HYPOTHESIS_H2.md` §12.4, which the protocol left unread until the holdout had been reported, records it as an
implementation fact of October 2026: on 2,000 USD the cap resized the opening leg of 153 of the 263 trades of
`leg_following` on BTCUSDT. E-71 adds the failing test, the two-symbol form, the counts and a patch; it did not
discover the reversal form. On E-71's as-is baselines the effect is under one point because the permanent halt ends
a run before the resizing can add up. Where no halt ends the run it is large: section 6.7.

### 4.3 Assumptions that are stated, not defects

The participation cap is 0.1 % of the quote volume of the bar an order fills in, and limits a fill only (S5).
Slippage is the same 2 bp for BTCUSDT and for the smallest coin and is clamped to the bar's range, so a buy at a
bar that opened at its high pays none (S6). Liquidation is checked at the mark close only (S7). A position open at
the last close pays no exit (S11; reported beside each run). These are kind to small coins and to fast rules. They
were left as they are because every recorded result uses them; their size is one of the things this report does
not know (section 9).

## 5. Phase 3: improvements

### 5.1 What was tried

Fixed in `docs/e71/addendum_1_phase3_candidates.md` before any E-71 run existed: each idea with its economic
reason, one round parameter value and its two neighbours, and the bases it is applied to. Order of work: stability
and loss control first.

| Candidate | Idea | Value (neighbours) | Bases |
|---|---|---|---|
| `vol_scaled` | size an entry by the coin's recent volatility, never above the unit | target 0.60 a year (0.40, 0.80) | 4 per-coin |
| `loss_limit` | leave a position that has lost a fixed fraction and wait for a new signal | 0.10 (0.05, 0.15) | 3 per-coin |
| `regime_gate` | no new exposure in a `SIDEWAYS` or `UNKNOWN` regime, the rule `docs/HYPOTHESIS.md` §4 pre-registered | none | 4 per-coin |
| `loss_brake` | take less new risk while the rule itself is losing | 0.20 (0.15, 0.25) | 4 per-coin |
| `book_brake` | halve a book's weights after a 7.5 % fall of its equity inside 30 days | 0.075 (0.05, 0.10) | 3 books |

The per-coin bases are the two BOS/CHoCH variants, `donchian_20_55` and `buy_hold`; the books are `market_ew`,
`rank_carry_buffered` and `rank_momentum`. That is 18 candidates and **46 variants; every variant that was
evaluated is in the count**, and no other was prototyped. Each overlay is a wrapper in a new module
(`cts/strategies/overlays.py`), outside the catalog, and passes the truncation and shuffled-future look-ahead tests.

### 5.2 The rule

Section 11.2 of the protocol, fixed before any run and not loosened: an overlay passes only if all nine lines
hold — (1) better on at least 7 of 9 coins; (2) better in at least 2 of 3 years; (3) the 95 % interval of the pooled
paired Sharpe difference above zero at 1×, the difference positive at 2×; (4) drawdown and worst month better than
the base scaled to the overlay's exposure, so that cutting size alone passes nothing; (5) the overlay's scale path
shifted against the base's returns beats the real one in at most 5 % of shifts; (6) the same sign at both
neighbours; (7) positive without any one coin and any one month; (8) turnover at most 1.5 times the base's; (9) a
deflated Sharpe ratio with p < 0.05 for N = 46. The rule is code (`cts/research/e71_acceptance.py`,
`e71_book_rule.py`) with tests on built series.

### 5.3 The result (T6)

**None of the 18 passes.** All fail line 9; 17 fail line 3; 16 fail line 5.

| Candidate | Lines failed | Better on | Sharpe base → overlay | Difference 1× [95 %] | Drawdown base → overlay (base at the overlay's exposure) | p (line 9) |
|---|---|---|---|---|---|---:|
| `vol_scaled` on `bos_entry_choch_exit` | 9 | 8/9 | −0.40 → +0.07 | +0.47 [+0.08, +0.88] | 1.05 → 0.41 (0.65) | 0.54 |
| `vol_scaled` on `leg_following` | 3, 4, 9 | 7/9 | −0.39 → −0.07 | +0.31 [−0.07, +0.69] | 1.13 → 0.47 (0.69) | 0.66 |
| `regime_gate` on `donchian_20_55` | 3, 4, 5, 9 | 7/9 | +0.29 → +0.33 | +0.04 [−0.04, +0.13] | 2.19 → 2.23 (2.14) | 0.69 |
| `regime_gate` on `buy_hold` | 3, 4, 5, 7, 9 | 7/9 | −0.08 → −0.04 | +0.04 [−0.18, +0.29] | 3.82 → 6.29 (5.35) | 0.93 |
| `vol_scaled` on `donchian_20_55` | 1, 3, 5, 9 | 5/9 | +0.29 → +0.39 | +0.10 [−0.16, +0.37] | 2.19 → 1.07 (1.43) | 0.96 |
| the other ten per-coin candidates | six or seven lines each | | | none has an interval above zero | | ≥ 0.79 |
| `book_brake` on `market_ew` | 2, 3, 4, 5, 6, 7, 9 | — | +0.15 → +0.19 | +0.04 [−0.56, +0.62] | 26 % → 26 % | 0.94 |
| `book_brake` on the two hedged books | (inert) | — | unchanged to the cent | 0.00 | unchanged | 0.95 |

* **The nearest candidate.** Sizing BOS-entry/CHoCH-exit by recent volatility is better on 8 of 9 coins and in all
  three years, cuts the pooled drawdown from 1.05 to 0.41 units where cutting size alone would give 0.65, has a
  timing share of 0.043 and trades 0.60 of the base's notional. It fails line 9: the Sharpe ratio of its difference
  series is 0.89 a year, and the largest of 46 unrelated differences is expected to reach 0.96. By the rule fixed
  beforehand it fails, and that is the right reading: it was the best of 46, and the best of 46 looks like this
  about half the time when nothing is there. Note also what it improves: a rule with a pooled Sharpe ratio of
  −0.40 becomes one of +0.07. It makes a losing rule lose less.
* **The regime gate, the one overlay the first hypothesis document pre-registered, makes both BOS/CHoCH variants
  worse** (−0.39 → −0.92 with an interval wholly below zero, and −0.40 → −0.62): the rule loses in `SIDEWAYS`
  hours, but staying out of them also removes the entries that the later trend pays for.
* **The loss limit improves no base** (differences −0.02, −0.05 and −0.12, every interval across zero) **and the
  loss brake makes `leg_following` worse** (−0.39 → −0.78). Where a stop cuts the drawdown it does so by cutting
  exposure, and the return goes with it.
* **The book brake never acted on the two hedged books.** Over the 720 most recent closes their equity never fell
  by 5 %, the lowest of the three thresholds (their largest drawdowns of the whole window are 3.9 % and 4.6 %), so
  all six variants equal their base to the cent. On `market_ew`, the book that halts, it acts: the worst month goes
  from −22.8 % to −10.5 % and the turnover to 0.68 of the base, but the difference is +0.04 [−0.56, +0.62] and the
  two neighbours disagree in sign. A brake below the halt is untested for the hedged books, not rejected.
* The six inert variants enter the variance V of line 9 as exact zeros. That lowers V and so the bar a candidate
  must clear (0.96 with 46 variants; the per-coin table alone gave 1.04 over the same N): the choice favours the
  candidates, and still none passes.

**Reading.** No tested change makes the returns steadier or the losses smaller in a way that survives the rule.
Nothing is proposed for adoption.

## 6. Phase 4: trying to break it

### 6.1 The signal acted on late (T7, T10)

A wrapper delays a strategy's target by k bars. A rule with a real, fast edge gets worse when it is late; a rule
that reads the future gets much worse at k = 1.

* **Both BOS/CHoCH variants get better when they act late, at every lag** (T7): `leg_following` goes from −0.39 to
  −0.27, −0.07, +0.10, −0.32 and +0.49 at 1, 2, 4, 8 and 24 bars, `bos_entry_choch_exit` from −0.40 to −0.30, −0.14,
  −0.00, −0.12 and +0.41. The paired interval excludes zero at 2 and 4 bars for both, and at 24 bars for
  `bos_entry_choch_exit`. Entering at the first open
  after a break of structure is, on these coins, worse than entering a few hours later: the first bars after a
  break tend to give some of it back. The pattern is not monotone and ten differences were read without a
  correction, so this is a **flag**, not a finding, and nothing is carried forward from it: by addendum 3 a lag run
  is a control. It is listed for the owner as a possible future hypothesis (section 10).
* The breakout and `tsm_12_1` do not depend on their first bar (differences within ±0.1).
* **The two primary books** (T10): neither is better late at any lag and neither needs its first bar
  (`rank_carry_buffered` 2.77, then 2.68, 2.73, 2.65 and 2.42 at 1, 2, 4 and 8 bars; `rank_momentum` 1.76, then
  1.67, 1.66, 1.67 and 1.38; every interval holds zero). That is what a daily decision on slow quantities should
  show. It finds no look-ahead in the books' decision path.

### 6.2 Random entries at the same exposure (T9)

The run's own position path is moved in time against the coin's returns by every offset of at least 720 hours.
Exposure, holding times and turnover stay exactly; only the timing is destroyed.

* **The control was not validated on real bars, and by the rule fixed beforehand (addendum 3) its shares are
  reported and not read.** The calculation had to agree with the engine on fifteen replayed paths within 0.10 of
  Sharpe; 9 of 15 do. The cause was found in the artifacts: a moved path meets the engine's own entry filters and
  the participation cap on other bars (on ZILUSDT up to 208 orders below the minimum notional and 126 capped), so
  the engine does not hold the path the calculation assumes; and a fill at the first open after a hole in the
  klines is priced by the calculation at the close before the hole.
* The shares, for what an unvalidated control is worth: 0.51 to 0.55 for the two BOS/CHoCH variants (the realised
  result sits in the middle of what random timing gives), 0.14 for the breakout, 0.73 for `buy_hold`. None would
  have been read as timing had the control been valid.

### 6.3 No single coin or month (T8, T12)

Section 3.1 gives the per-coin reading. For the books (T12) the per-symbol attribution reproduces each book's
equity exactly (largest gap of a bar 0.0000 USD), and no book changes sign without its largest symbol or its best
month: `rank_carry_buffered` 2.77 becomes 2.39 without BNBUSDT (12 % of the result) and 2.51 without February 2021;
`rank_momentum` 1.76 becomes 1.45 without VETUSDT (21 %) and 1.52 without December 2020.

### 6.4 The books' weights moved against the returns (T11)

The book's daily weight matrix is moved by whole days (30 or more) against the returns, as addendum 4 fixed it.

* `market_ew`: not distinguishable from random timing (0.44 of 1,037 shifts reach the realised 0.15), as a book
  with no selection should be.
* `rank_momentum`: **timing** (0.001 of shifts reach it; the calculation gives 1.77 against the engine's 1.76).
* `rank_carry_buffered`: **not tied** — the calculation gives 2.39 against the engine's 2.77, so by the addendum its
  share is not read. A second form that uses the settlement rates the book's own run logged ties (2.77) and no
  shift reaches it. That form was added after the first table had been read, the addendum's dated note says so,
  and it is reported beside the first, not in its place.
* A limit of the control, measured after a reviewer asked: 16 % to 19 % of a shifted hedged book's gross lies on
  bars its symbols do not have and earns nothing there while its costs stay whole. That favours the real book, so
  a small share is weaker evidence than it looks.

**Reading of 6.1, 6.3 and 6.4 together.** On the exploration window the two primary books' results are not an
artefact of a peek at the future, of one symbol, of one month, or (for momentum) of exposure alone. That removes
some ways of being wrong. It does not make an in-sample result of a failed family an edge (section 3.3).

### 6.5 The clean rerun (T16)

97 runs of `docs/e71/run_manifest_rerun.json` were made again from a fresh detached checkout at `80d663e` and
compared with their originals file by file: the result files byte for byte, the audit and the trial record without
the fields that name the run.

| What was made again | First made at | Pairs | Identical |
|---|---|---:|---:|
| The three identity references | `31c4350` | 3 | 3 |
| Phase-1 per-coin runs (54 signal-level primaries, 9 `leg_following` as it stands) | `31c4350` | 63 | 63 |
| Phase-3 `vol_scaled` at 0.60 on both BOS/CHoCH variants (18), Phase-4 `leg_following` four bars late (9) | `c524c38` | 27 | 27 |
| `market_ew`, `rank_carry_buffered`, `rank_momentum` as they stand | `31c4350` | 3 | 3 |
| `book_brake` at 0.075 on `rank_momentum` | `c524c38` | 1 | 1 |

* **97 of 97 are identical.** The numbers of sections 3, 5 and 6 that these runs carry do not depend on the commit
  they were made at, and the five fixes of section 4.1, made between the first and the last, moved none of them.
* **Recorded results still reproduce.** Two of the references repeat a committed row
  (`e46-calibration-rank_carry-burnin-2020H2-h3limits` of `config/registered_trials_h3_dev.json` and
  `e51-rank_momentum-burnin` of `config/registered_trials_h4_dev.json`). Each rerun equals its row in the four
  hashes of its inputs (strategy, risk and execution configuration, data) and in every metric the row holds. The
  third reference, a BTCUSDT quarter of `leg_following` through the single-symbol command, has no committed row to
  be held against and is identical to its own first run.
* What the rerun does not cover: the other 1,114 exploration runs were made once. They share their code path with
  the runs that were repeated, and the suite pins determinism on built data, but they were not made twice.

### 6.6 Independent reviews

Four reviews were made by subagents that were given code, artifacts and numbers and not the conclusions, and a
fifth was given this report to hold against the evidence.

| Review | Given | Outcome |
|---|---|---|
| A, measurement | the evaluation code and three runs' artifacts | recomputed the cost split to the cent; reported Sharpe differences of 3e-5 to 5e-2 "from rounding" and a "sign inconsistency" in the funding column |
| B, recomputation | the same runs and two pooled series, asked to settle A's claim | all three Sharpe ratios reproduce to the last bit and both pooled series within 1e-15; A had used another variance convention. The funding column is "positive when paid" throughout, which the tables now state |
| C, code against the protocol | the overlays, the acceptance rule, the book form, the deflation and the shift calculation | no defect: every overlay reads only the bar it decides at; lines 1 to 9 match section 11.2; the units of V match the deflated Sharpe ratio's. Two questions of wording (the direction of the shift in line 5, the order of the brake's state and the base's decision), neither of which changes a number: line 5 uses every offset, in a circle |
| D, the book controls | the book controls, the book rule, the lag control and addendum 4 | no defect; its question about symbols without a bar under a shift became the measured `unmet` share of section 6.4 |
| E, this report | this report, the evidence files and the rule documents | about fifty statements of sections 1, 2, 3.1, 3.3, 5.3 and 7 traced to the JSON and CSV files: no mismatch, no overreach, no inconsistency. It did not trace sections 4 and 6 beyond spot checks and did not read the addenda |

Review C did not finish the book-control module; review D was made for that reason. Review E is thinner than it
was asked to be. The figures of sections 4, 5.3 and 6 were then compared with `tables.md` line by line by the
author; that is a second reading and not an independent one.

### 6.7 A record read after the holdout: H2's calibration on BTCUSDT

`docs/HYPOTHESIS_H2.md` §12 holds a calibration of four of the same rules on BTCUSDT over the whole train split,
without stops, made in October 2026 at commit `a845ecd` at 1,000 USD on 2,000 USD. The protocol left it unread
until the holdout had been reported. It was read then, as a check of E-71's measurement against a record E-71 had
no part in. This comparison was not planned in the protocol, and nothing is decided from it. E-71 has no single
four-year run: the figures below add its exploration run from 2020-02-01 and its holdout run, which starts fresh,
both at signal level and 1×, per 1,000 USD unit.

| Rule on BTCUSDT, 2020-02-01 → 2024-01-31 | H2 §12.1: net, closed trades | E-71: net (exploration + holdout), closed trades |
|---|---|---|
| `bos_choch/bos_entry_choch_exit` | +233 USD, 220 | +230 USD (−90 + 320), 220 |
| `donchian_20_55/long_short` | +2,442 USD, 20 | +2,568 USD (+2,786 − 219), 21 |
| `bos_choch/leg_following` | +69 USD, 263 | +1,086 USD (+671 + 415), 262 |
| `buy_hold` | +1,225 USD | not comparable: H2 holds one quantity for four years, E-71's holdout run buys a new unit in 2023 |

* **Two rules agree** within 2 % and 5 % and in their trades, across another commit, another ingestion of the data
  and a run cut in two. That is support for the measurement from outside E-71.
* **`leg_following` has the same trades and a result one sixteenth the size in H2's record.** H2 §12.4 gives the
  reason, and it is defect S3: at 1,000 USD on 2,000 USD the leverage cap resized the opening leg of 153 of the 263
  reversals (median 853 USD, minimum 179 USD). E-71's signal-level envelope has 100,000 USD of equity, so the cap
  cannot bind and every leg is the unit. E-71 did not run the pair that would attribute the whole gap (one run on
  2,000 USD without a halt, with and without the patch); the attribution rests on H2's own statement and on the
  agreement of the two rules that E-71's baselines never show reversing into a reduced leg.
* **What follows.** The effect of S3 is not small where no halt ends the run: here it is about 1,000 USD on a
  1,000 USD unit over four years. Every `leg_following` figure made at 1,000 USD on 2,000 USD carries it, H1's
  recorded ones included; H2's document says so itself ("H1's 'fixed unit' was therefore not fixed for reversals").
  E-71's signal-level figures do not carry it; its as-is figures carry 48 reduced orders in 14 runs.
* On BTCUSDT alone the uncut `leg_following` has a positive point estimate in both periods (+0.31 [−0.71, +1.47]
  over the three exploration years, +0.91 [−1.07, +2.93] on the holdout). It is one coin of nine, both intervals
  hold zero, and the nine-coin pool is negative in both periods. It is stated because BTCUSDT is the coin H1 was
  written for, and it is not a finding.

## 7. The holdout

The holdout is 2023-02-01 → 2024-01-31, the last twelve months of the train split. It was opened once, after the
rerun of section 6.5 had come back identical, for the three cells that `docs/e71/holdout_shortlist.md` fixed
beforehand: 276 runs from the checkout at `80d663e`, every one completed, none refused, each starting fresh on
2023-02-01 with its warm-up taken from the exploration window. Nobody chose the cells: they are the first three
of the rule of addendum 5 on the complete Phase-3 table, and all three had failed section 11.2.

### 7.1 The three cells (T13)

Each cell is read pooled over the nine voting coins at signal level. The only inferential statistic is the paired
Sharpe difference of overlay and base on the holdout; the readings were written before any run.

| Cell | Exploration difference | Holdout Sharpe, base → overlay | Difference 1× [95 %] | 2× | Better on | Drawdown base → overlay (base at the overlay's exposure) | Reading |
|---|---:|---|---|---:|---:|---|---|
| `vol_scaled` 0.60 on `bos_entry_choch_exit` | +0.47 | −1.22 → −0.92 | +0.30 [+0.03, +0.55] | +0.31 | 6/9 | 0.49 → 0.36 (0.44) | consistent |
| `vol_scaled` 0.60 on `leg_following` | +0.31 | −1.64 → −1.33 | +0.30 [+0.01, +0.57] | +0.31 | 6/9 | 0.73 → 0.55 (0.65) | consistent |
| `regime_gate` on `donchian_20_55` | +0.04 | −0.45 → −0.67 | −0.22 [−0.65, +0.19] | −0.22 | 2/9 | 0.45 → 0.51 (0.40) | contradicted |

* **Volatility scaling: consistent.** On twelve months that no E-71 run had read, the sign repeats on both
  BOS/CHoCH variants (+0.30 on each, against +0.47 and +0.31 in exploration), the interval lies just above zero,
  and drawdown and worst month are better than the base cut to the same exposure.
* **What "consistent" is worth.** It means "not contradicted", as the shortlist said before the runs, and no
  reading changes a verdict of section 11.2: the candidate failed the deflation line and stays failed. Four things
  limit it further. (1) The two cells are one observation, not two: the same overlay on two variants of one rule,
  on the same coins and bars. (2) **The overlay is still a losing rule**: −0.92 and −1.33 on the holdout. Both
  bases lost more here than in exploration, and an overlay that makes a losing rule lose less is not something to
  trade. (3) When the base loses, any variation of size that is unrelated to the returns also moves a Sharpe ratio
  toward zero. In exploration line 5 separated the two (the real scale path beat all but 4.3 % of the shifted ones
  for the first cell); line 5 was not part of the holdout reading fixed beforehand and was not computed on the
  holdout. (4) Three cells were read and no correction is applied, because no reading is a test a cell can pass.
* **The regime gate on the breakout: contradicted.** Worse on seven of nine coins, with a drawdown deeper than the
  base's own. With section 5.3 (the gate made both BOS/CHoCH variants worse) the one overlay that the first
  hypothesis document pre-registered has support on no base.

### 7.2 The strategies without an overlay (T18): described, not tested

A base's own result on these months is not new evidence. The program's decision campaigns read them, and the
designer had seen the 2023 net result of the two carry books and of the momentum book before the protocol was
written (protocol section 1).

| Strategy, signal level, pooled | Exploration Sharpe | Holdout Sharpe | 95 % interval | Coins above 0 | Max drawdown (units) |
|---|---:|---:|---|---:|---:|
| `bos_choch/bos_entry_choch_exit` | −0.40 | −1.22 | [−3.13, +0.63] | 2 of 9 | 0.49 |
| `bos_choch/leg_following` | −0.39 | −1.64 | [−3.61, +0.30] | 2 of 9 | 0.73 |
| `buy_hold` | −0.08 | +0.06 | [−1.68, +1.85] | 5 of 9 | 0.44 |
| `donchian_20_55/long_short` | +0.29 | −0.45 | [−2.28, +1.48] | 1 of 9 | 0.45 |
| `tsm_12_1/long_flat` | −0.08 | +0.42 | [−1.55, +2.32] | 3 of 9 | 0.17 |
| `tsm_12_1/long_short` | −0.03 | +0.49 | [−1.39, +2.28] | 6 of 9 | 0.24 |

* Every interval holds zero and is nearly four wide: one year says little about a Sharpe ratio. The ordering of
  the baselines turned over (the breakout led in exploration and is negative here; `tsm_12_1` was at zero and leads
  here), which is what noise looks like.
* **BOS/CHoCH is negative again, on seven of nine coins**, with a lower point estimate than in exploration. In
  neither period is there a sign that the rule, traded at once at the modelled costs, makes money on these coins.
* **As the system stands**, 83 of the 108 per-coin runs record the permanent halt inside the one year, and the
  median run of four of the six strategy-variants is halted for 74 % to 90 % of it.
* **The books as they stand** (237 symbols, `config/risk/h3.yaml`, 1×; 2× in T18):

| Book | Net | Sharpe | 95 % interval | Max drawdown | Price | Funding received | Fees and slippage | Exploration Sharpe |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| `rank_carry_buffered` | +8.6 % | +1.62 | [−0.37, +3.67] | 4.0 % | +3.3 % | 7.2 % | 1.9 % | +2.77 |
| `rank_momentum` | +1.7 % | +0.32 | [−1.61, +2.20] | 8.3 % | −0.8 % | 4.3 % | 1.8 % | +1.76 |
| `market_ew` | −28.2 % | −1.82 | [−3.37, −0.07] | 28.4 % | −26.6 % | −0.3 % | 1.4 % | +0.15 |

  Both hedged books are lower than in exploration and neither interval excludes zero. The momentum book's whole
  result is funding received: its price result is negative, and at 2× costs it ends at −0.2 %. The carry book's
  result is funding here (7.2 % received against +3.3 % from price), where in exploration it was mostly price.
  `market_ew`, started fresh on 2023-02-01, was halted on 14 February, resumed, was halted again and then stopped
  for good: −28.2 %, out of the market for 93 % of the year. That is the resumable halt of `h3.yaml` on a long-only
  book: two halts of 15 % with the peak reset, then the final stop at 25 % from the all-time peak. What the same
  book without the stops would have done over the rest of the year was not run.

**Reading of the holdout.** It contradicts nothing that sections 3 to 6 say and it adds no improvement. The system's
own rule lost in both periods; the one overlay that kept its sign reduces that loss and does not remove it; and the
hedged books' results, already known to the program, are lower than their in-sample figures.

## 8. Departures from the protocol

Each was recorded when it happened; none loosened a rule after a result was seen, except where it says so.

1. **Free-space floor** (addendum 2). The protocol's 20 GB floor was lowered to 8 GB (10 GB for a 237-symbol run)
   on the owner's word of 2026-11-12 ("با ۱۳ گیگ شروع کن", "start with 13 GB"), before any run.
2. **Probe runs filed under `H1`, not `E71`** (section 4.2 of the register). The protocol says a probe runs "under
   `E71`"; the launcher admits a catalog strategy only under its own family's id, so that nothing is relabelled.
   The rows are in the scratch registry only and carry the probe commit.
3. **More short runs than budgeted.** The protocol budgeted about 600 short runs after Phase 1; 1,114 were made
   (468 per-coin overlays and 240 lag and replay runs, as addenda 1 and 3 counted them before they ran; 45 probe
   runs; 91 reruns; 270 holdout runs). They cost 4.5 machine hours. The ceiling of 60 portfolio runs held: 55 book
   runs on the full window or the holdout, and the two six-month burn-in references, each made twice.
4. **The random-entry control is not validated** (section 6.2) and is reported as such, as addendum 3 required.
5. **A second form of the book shift control was added after the first was read** (section 6.4), and is labelled.
   An error in the first book attribution table (each symbol printed twice) was corrected in the renderer; the
   evidence file did not change.
6. **The holdout selection rule (addendum 5) was written with the per-coin results in view**, before any book
   overlay had run. It could not choose cells freely (it is an ordering by failed lines), but it was not blind.
7. **The rerun was made at the commit of the holdout shortlist (`80d663e`), not at the commit of this report.**
   Protocol section 9.3 says "at the SHA of the report". No file that a run executes changed after `80d663e`
   (`git diff --name-only 80d663e..HEAD -- cts simulator scripts config` lists `cts/research/e71_report.py`, the
   renderer of the tables, and nothing else), so the two are the same code; the statement is checked in section 11.
8. **No block was appended to `docs/decisions/program_closure.md`.** The owner's limits for this task close every
   existing file under `docs/decisions/`. The record of the five fixes is `docs/BACKTEST_PROTOCOL.md` §13, the
   defect register and this report.
9. **The lag flag was read at ten points without a multiplicity correction** and is called a flag for that reason.
10. **The comparison with H2's calibration record (section 6.7) was not planned.** The protocol only said when that
    record might be read. It was read after the holdout was committed and decides nothing.

## 9. What the evidence supports, and what is not known

**Supported, on the train split:**

* BOS/CHoCH as implemented, traded at once on each signal at the modelled costs, did not make money on these nine
  coins: not in 2020-09 → 2023-01 and not in the holdout year. Both intervals are wide and include zero, so "it
  loses" is not shown either; what is shown is that nothing here supports trading it.
* The as-is risk file bounds the loss of a run near 15 % to 19 % of equity and ends almost every run early, in the
  exploration window and again within the single holdout year.
* Sizing a BOS/CHoCH entry by recent volatility made both variants lose less, with a smaller drawdown than cutting
  size alone gives, in exploration and again on the holdout. It did not make either variant profitable, and it
  failed the multiplicity line of the acceptance rule.
* The engine's accounting ties: price, slippage, fees and funding sum to each run's net result, and a book's
  per-symbol attribution reproduces its equity to the cent.
* None of the tested overlays is an improvement by the rule fixed beforehand.
* The results are reproducible: 97 runs made again from a fresh checkout are identical to their originals, and the
  two committed development rows that E-71 repeated are reproduced on the final code.

**Not known:**

* **Anything out of sample.** No validation or test bar was read. The holdout is the last year of the train split
  and was read by earlier campaigns for the books (protocol section 1).
* **What the open defects did to the recorded H1, H3 and H4 results.** Measuring it needs those runs made again on
  patched code, on validation data: the owner's decision. For S3 the size is not small: section 6.7.
* **How kind the cost model is.** One slippage figure for every coin, clamped to the bar's range; a participation
  cap that exits ignore; fills at the next open with no queue and no impact. For a 1,000 USD position on a large
  coin this is likely harmless; for the small coins and for a larger account it is not measured.
* **Whether random timing explains the per-coin results**: the control that would say so did not validate.
* **Whether a drawdown brake helps the hedged books**: it never engaged.
* **March 2020 on seven of the nine coins**: the per-coin window starts in September 2020 by design.
* **Whether nine old coins stand for the market.** All nine were listed by mid-2020 and all survived the window;
  the stress set shows what the others looked like and does not vote.
* **The lag pattern of BOS/CHoCH** is one unplanned observation on training data.
* **Capacity.** Every book ran on 10,000 USD at 13 % to 20 % gross. The one book that outgrew that scale, the
  unhalted `market_ew`, was stopped from trading by the 1,500 USD order cap (section 3.3, point 5): the risk file
  does not scale with equity, and what any book would do at a larger size was not measured.
* **What an equal-weight basket without stops did.** The reference run that was meant to show it does not.

**What a confirming test would need** is what `docs/decisions/program_closure.md` §7 describes: a new proposal for
the owner's decision, a new frozen document with its own ceiling, the trial count resumed at 88, every record
disclosed, and data nobody has read, which today means bars after 2026-10-15. E-71 proposes none of that.

## 10. For the owner's decision

1. **S2, S3, S4, S1, S14** (section 4.2): fix or keep each. A fix to S2, S3 or S4 could move recorded numbers; S3
   and S14 also need a choice of rule. The reproducers are in `tests/test_e71_defects.py`, the patches for S2 and
   S3 in `docs/e71/defects/`. S3 deserves the first look: it is the one whose effect on a run without a halt is
   known to be large (section 6.7), and every `leg_following` figure at 1,000 USD on 2,000 USD carries it.
2. **The permanent halt of `config/risk/phase1.yaml`** (section 3.2): keep it as the fuse it is, or replace it by a
   resumable halt. E-71 measured what it does and tested no replacement. A related observation for the same
   decision: the order cap of the risk files is a fixed USD figure and refuses a larger order outright, so a book
   whose equity grows past its design scale stops trading (section 3.3, point 5). It is documented behaviour, not
   a defect, and it bounds what these files can be used for.
3. **The H5 strategies** (`tsm_vol_scaled`, `tsm_vol_scaled_banded`, `naive_tsm`): refused by the guard and left
   out. Volatility scaling and a band on `tsm_12_1`: excluded as H5 in substance.
4. **Kinship with H2.** The signal-level BOS/CHoCH runs resemble H2's withdrawn calibration. Nothing was
   registered under `H2`, and no envelope was calibrated for a later validation read.
5. **Rows under `H1` on coins other than BTCUSDT and under a risk file H1's document does not describe.** They are
   in the scratch registry and in the evidence export only; nothing was added to `config/registered_trials_*.json`,
   so a fresh registry still counts 88 / 275.
6. **A dated E-71 block in `docs/decisions/program_closure.md`** recording the five fixes: not written (departure
   8). The owner may want it appended.
7. **The lag flag on BOS/CHoCH** (section 6.1) and **volatility-scaled sizing** (sections 5.3 and 7.1) are the two
   observations that a future, pre-registered hypothesis could be built on. Both are train-split observations among
   many. The sizing kept its sign on the holdout, on a rule that lost there with and without it. Neither is a
   reason to trade.
8. **Scratch data kept, nothing deleted:** `artifacts/e71/` (4.1 GB, compressed) and `state/e71/` in
   the task's worktree, and the detached checkouts `e71-run` (`31c4350`), `e71-run-b` (`c524c38`), `e71-run-c`
   (`80d663e`), `e71-probe-s2` (`f6b70a7`) and `e71-probe-s3` (`3381399`) in the session's scratch directory. The
   committed evidence is enough to rebuild every table; the artifacts are needed only to recompute the evidence.

## 11. Reproduction and verification

**Rebuild the tables from the committed evidence** (reads no market data):

```bash
python scripts/experiments/e71_report_tables.py
```

**Recompute the evidence from the artifacts** (reads no market data; `A` is the artifacts directory):

```bash
python scripts/experiments/e71_evaluate.py --artifacts-dir A --registry R --out docs/e71/evidence/phase1
python scripts/experiments/e71_defect_effects.py baselines --artifacts-dir A
python scripts/experiments/e71_defect_effects.py probe --probe-manifest M --artifacts-dir A --out docs/e71/evidence/phase2/probe_s2.json
python scripts/experiments/e71_phase3.py --artifacts-dir A --out docs/e71/evidence/phase3
python scripts/experiments/e71_phase4.py --artifacts-dir A --out docs/e71/evidence/phase4
python scripts/experiments/e71_rerun_compare.py --artifacts-dir A --root C1 --root C2 --root C3
python scripts/experiments/e71_evaluate.py --manifest docs/e71/run_manifest_holdout.json --artifacts-dir A --registry R --out docs/e71/evidence/holdout
python scripts/experiments/e71_holdout.py --artifacts-dir A --out docs/e71/evidence/holdout
```

`R` is the scratch registry, `M` a probe checkout's `docs/e71/defects/probe_manifest.json`, and `C1` to `C3` the
three checkouts the runs were made from. `e71_evaluate.py` writes `registry_rows.json` and `launcher_log.jsonl` as
they are when it runs: the copy under `phase1/` is of its date, the one under `holdout/` is complete (1,584 runs,
every row on the train split with `reads_validation` 0).

**Make a run again** (reads the store; train split only; from a clean detached checkout of the commit in the
table of section 2, with a scratch registry and a scratch artifacts directory, by the `running-on-real-data` skill):

```bash
python scripts/experiments/e71_run.py --manifest docs/e71/run_manifest.json --only <trial id> --dry-run
```

Each script has `--help`. The launcher prints the exact command of every entry in a dry run.

**Verification of the branch at the commit of this report.** Run on 2026-11-13 on the tree this commit records:
the code of `02d2b0e` (`E-71 (44)`), this report and the note at the end of the defect register.

| Check | Result |
|---|---|
| The whole suite, `pytest -q -p no:cacheprovider -n 3 --dist loadfile` | **1819 passed, 5 skipped, 6 xfailed** in 147 s. Nothing failed, so no serial second look was needed |
| The same suite at the branch's base `c61f549` | 1534 passed, 5 skipped: no count dropped |
| `ruff check .` | all checks passed |
| `ruff format --check .` | 327 files already formatted |
| `mypy` | no issues found in 117 source files |
| `git status --short` after the suite | this report and the register's note, not yet committed, and nothing else |

* The five skips are the real-data tests that need the data store, as before. The six expected failures are the
  strict proofs of the five open defects of section 4.2 (S3 has two).
* The text of this report was finished after the suite had run. No test reads it; the test files that read the
  documents this commit changes or cites (`tests/test_e71_defects.py`, `test_e71_report.py`,
  `test_e71_evidence.py`) were run again on the final text: 29 passed, 6 expected failures.
* **Protected files.** Over `config/`, `docs/decisions/`, the hypothesis documents and their errata and calibration
  directories, `bos_choch.pine`, `pyproject.toml`, `uv.lock` and `.github/`, `git diff --name-status main..HEAD`
  lists three added files (`config/risk/e71_signal_level.yaml`, `config/risk/e71_h3_signal_level.yaml`,
  `config/execution/e71_signal_level.yaml`) and nothing modified. No file is deleted anywhere on the branch.
* **Existing files the branch changed:** four code files by the five fixes of section 4.1
  (`cts/backtest/__main__.py`, `cts/backtest/harness.py`, `cts/backtest/portfolio.py`, `cts/risk/engine.py`: 56
  lines added, 4 replaced) and two documents by added text only (`docs/BACKTEST_PROTOCOL.md` §13,
  `docs/RISK_POLICY.md`). Everything else is new files.
* **Data limits.** All 1,584 rows of the scratch registry have `split = train` and `reads_validation = 0`; no
  window starts before 2020-02-01 or ends after 2024-01-31; `--unlock-test` and `CTS_DATA_DIR` were never used. No
  file of the shared data store or of the main checkout's `state/` has a modification time after 2026-11-10, and
  `config/test_split_opened.json` does not exist. No file listing of the store was taken before the task, so this
  last check is by modification time and not by comparison.
* **Code after the rerun and the holdout** (departure 7 of section 8): `git diff --name-only 80d663e..HEAD -- cts
  simulator scripts config tests` lists `cts/research/e71_report.py`, the renderer of the tables, and nothing else.
* **Not pushed, no PR, nothing merged.** The branch is local.

## 12. Addendum, 2026-11-16: the owner's decision on S3, and a correction to section 10

**The decision.** Asked which item of section 10 to take first, the owner chose S3 ("نقص S3"), and of the three ways
laid out (an opt-in rule, leaving it as it is, a fix by default) the first: "رفع انتخابی" ("the opt-in fix"). A fix
by default was not on offer in earnest: it would move every `leg_following` figure made at 1,000 USD on 2,000 USD,
H2's calibration rows and four committed `market_ew` rows, none of which could then be reproduced.

**What was done** (commits `E-71 (46)` to `E-71 (48)`).

* **The rule.** A risk file may set `leverage_counts_same_close_orders: true` (`docs/RISK_POLICY.md` §2).
  `max_leverage` is then evaluated on the filled book plus every opening order already approved at that close, less
  a position of the intent's own symbol that a reduce-only order approved at that close closes in full. It closes
  both forms of S3: a reversal opens the full unit, and two openings at one close no longer pass the cap together.
* **Its limits, which are deliberate.** A full exit is credited to its own symbol only and a partial exit is not
  credited, so the rule never approves more for one symbol because another is being sold. The price is that a
  symbol being reversed counts twice for the other symbols at that close. Both err toward refusing.
* **No committed risk file sets the key, and unset nothing moved.** The engine takes the lines it took; the key is
  in no policy snapshot, so every audit line and policy hash is what it was; it is in no `config.json` and no saved
  state. Section 4.2 therefore still describes every committed configuration: S3 is open by default, and its two
  proofs in `tests/test_e71_defects.py` still fail as expected.
* **Checked on built data** (`tests/test_e71_same_close_leverage.py`, 18 tests): unset, the policy snapshot,
  `config.json`, the saved state and the audit line do not name the key; set, the two scenarios of the proofs come
  out right through both
  harnesses (1,000 USD where the reversal was cut to 800 USD; 1,000 USD and 200 USD where two openings got
  1,000 USD each); a reversal whose exit cannot fill at an open without volume does not open either, and the book
  never passes the cap; a run resumed between two intents of one close decides the second as it would have.
* **Checked on real bars: 12 of 12 identical.** Twelve runs of the Phase-1 manifest were made again from a fresh
  checkout at `96a2544`, which holds the rule (`docs/e71/run_manifest_s3_identity.json`, committed before they ran),
  and compared file by file with their originals of `31c4350` (`docs/e71/evidence/rerun/s3_identity.json`): the
  three identity references, of which the two that repeat a committed row equal that row in its four input hashes
  and in every metric it holds, and `bos_choch/leg_following` as the system stands on the nine voting coins. Those
  nine runs hold 14 orders that the leverage limit reduced, in five of them, so the lines the rule touches were
  executed and decided as before. Every window ends on 2023-01-31 or earlier: the holdout was not read again. With
  these twelve the task has made 1,596 runs, all on the train split, all completed, none refused.

**What it changes in this report.** Item 1 of section 10 is decided for S3; S2, S4, S1 and S14 still wait. No number
of sections 3 to 7 changes, because no run of E-71 used the key.

**What is still not measured.** No risk file that sets the key is committed and no run was made with it on real
bars. The size of S3 on a run without a halt is still the unplanned comparison of section 6.7, not a measurement.
Measuring it needs a new risk file and runs that are in no committed manifest: the owner's to ask for.

**Correction to section 10, item 8 (scratch data).** That item says the five detached checkouts are kept in the
session's scratch directory. The directory is under `/private/tmp`, which the operating system clears on its own.
On 2026-11-16 four of the five (`e71-run`, `e71-run-b`, `e71-probe-s2`, `e71-probe-s3`) were no longer usable
checkouts. Nobody deleted them, and nothing the evidence needs was only there: `31c4350`, `c524c38` and `80d663e`
are commits of the branch, and `artifacts/e71/` and `state/e71/` are in the task's worktree and intact (1,596 run
directories). The two probe commits, `f6b70a7` and `3381399`, are on no branch. They still exist as objects on
2026-11-16 and git will collect them in time; their patches are committed
(`docs/e71/defects/s2_probe.patch`, `s3_probe.patch`), so each probe can be rebuilt, under another commit id. The
owner may want two local tags to keep the original ids. The identity runs above were made from a new checkout,
`e71-run-d`, in the same kind of directory.

**Verification at the commit of this addendum.**

| Check | Result |
|---|---|
| Predicted before the change | no existing test moves: the new lines are unreachable unless a risk file sets the key, and none does |
| The whole suite at `E-71 (46)`, the code change with its first 16 tests | **1835 passed, 5 skipped, 6 xfailed**: the 1819 of section 11 and the 16 |
| The whole suite on the tree of this addendum's commit | **1837 passed, 5 skipped, 6 xfailed** in 176 s; nothing failed |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 329 files already formatted / no issues found in 117 source files |
| Protected files, as in section 11 | still three added files under `config/` and nothing modified; nothing deleted |

* Files changed after the report's commit `02a7589`: the five code files of the rule (`cts/risk/engine.py`,
  `cts/risk/policy.py`, `cts/config/loader.py` and the configuration record of `cts/backtest/harness.py` and
  `cts/backtest/portfolio.py`), the new test file, the identity manifest with its builder and its comparison, and
  the four documents that record the decision (`docs/RISK_POLICY.md`, `docs/BACKTEST_PROTOCOL.md` §13, the defect
  register and this report), each by added text.
* Departure 7 of section 8 said that no file a run executes changed after `80d663e`. That was true at `02a7589` and
  is no longer true of the branch: the engine now holds the rule. What stands in its place is the identity check
  above, and the 97 reruns and the 276 holdout runs were made before the change, at `80d663e`.
* **Not pushed, no PR, nothing merged.**

## 13. Addendum, 2026-11-16: the effect of the S3 rule, measured

Section 12 said that the rule's effect on a run without a halt was not measured. This section is that measurement,
made on the owner's word ("بله، اندازه بگیر", "yes, measure it") and fixed in writing before its runs
(`docs/e71/addendum_6_s3_effect.md`). Evidence: `docs/e71/evidence/s3_effect/`.

**The design.** Each run is at the system's own sizing, 1,000 USD on 2,000 USD under `max_leverage` 1.0, with a risk
file whose halts cannot fire, so that nothing ends the run before the resizing can add up.

| | Risk file | Equity | What binds |
|---|---|---:|---|
| **off** | `config/risk/e71_signal_level.yaml` | 2,000 USD | the leverage cap as it stands: with S3 |
| **on** | `config/risk/e71_signal_level_same_close.yaml` (new: the same file plus the key) | 2,000 USD | the cap with the rule |
| **uncapped** (no new run) | `config/risk/e71_signal_level.yaml` | 100,000 USD | nothing: the Phase-1 signal-level run |

Off → on is what the rule does. On → uncapped is what the cap itself still does to an account that has lost, which
is the cap working. The twin is a measuring file, like the signal-level envelope: nobody should run either.

### 13.1 The planned measurement: 36 runs, 2020-09-01 → 2023-01-31

Two strategies on the nine voting coins, off and on, at 1×. `bos_choch/leg_following` reverses directly and is the
rule's subject; `bos_choch/bos_entry_choch_exit` is the control.

* **The control came out as fixed beforehand: identical off and on, on all nine coins.** The rule acts on a direct
  reversal and on nothing else.
* **`leg_following`, per coin** (net result in USD on the 1,000 USD unit):

| Coin | Off | On | On − off | Uncapped | Orders the cap reduced, off → on | Final equity, off → on |
|---|---:|---:|---:|---:|---|---|
| BTCUSDT | +1,047 | +1,060 | +13 | +1,060 | 9 → 0 | 3,047 → 3,060 |
| ETHUSDT | +408 | +417 | +8 | +417 | 4 → 0 | 2,408 → 2,417 |
| ETCUSDT | +1,229 | +1,804 | +575 | +1,804 | 13 → 0 | 3,229 → 3,804 |
| DASHUSDT | +589 | +673 | +84 | +673 | 5 → 0 | 2,589 → 2,673 |
| LINKUSDT | −1,047 | −1,242 | −195 | −1,186 | 158 → 28 | 953 → 758 |
| ATOMUSDT | −1,903 | −1,900 | +3 | −2,986 | 89 → 36 | 97 → 100 |
| ZECUSDT | −1,743 | −1,910 | −167 | −3,590 | 196 → 122 | 257 → 90 |
| ZILUSDT | −1,226 | −999 | +227 | +257 | 174 → 162 | 774 → 1,001 |
| IOTAUSDT | −1,665 | −1,903 | −238 | −2,213 | 206 → 161 | 335 → 97 |

* **Pooled over the nine coins, per unit of notional:**

| | Off | On | Uncapped |
|---|---:|---:|---:|
| Sharpe | −0.38 | −0.33 | −0.39 |
| Net result, units | −0.48 | −0.44 | −0.64 |
| Maximum drawdown, units | 0.95 | 0.94 | 1.13 |

  **The one interval the addendum reads, the paired Sharpe difference on − off, is +0.04 [−0.19, +0.30].** On the
  pool the rule's effect cannot be told from zero. In USD it is +310 on nine units: six coins up, three down.
* **Two regimes.** On the four coins whose account stays near or above its start (the first four rows) the rule
  removes every reduction and the 2,000 USD run becomes the 100,000 USD run to the dollar. There the whole gap
  between off and uncapped was S3: 8 USD to 575 USD. On the five coins that lose, reductions remain with the rule:
  that is `max_leverage` on an account that no longer has 1,000 USD, and the rule only lets the account hold the
  full unit for longer, which helps where the next trades win (ZILUSDT) and hurts where they lose (LINKUSDT,
  ZECUSDT, IOTAUSDT).
* **A second thing the rule changes.** Without it, an account far enough under water has no headroom at all for a
  reversal's opening leg and the order is refused outright: 42 to 77 times on four coins. With the rule no order is
  refused for the cap.
* **What the unhalted pair shows about the halt.** On those five coins the account ends between 97 and 953 USD of
  its 2,000 USD without the rule, and between 90 and 1,001 USD with it. Without a halt `leg_following` loses half to
  nearly all of an account on five of nine coins. Section 3.2 called the halt of `config/risk/phase1.yaml` a fuse
  that blows once; this is what it is a fuse against.

### 13.2 Added after that reading: BTCUSDT and ETHUSDT from 2020-02-01 (post hoc)

The planned runs put the rule at 13 USD on BTCUSDT, where section 6.7 had pointed at a difference of the order of
1,000 USD over four years from 2020-02-01. The planned window leaves out the seven months that hold March 2020. Four
runs were therefore added **after the first reading** (addendum 6, section 6, written and committed before they
ran): `leg_following` on the two coins E-71 ran from 2020-02-01, off and on, to 2023-01-31. They are post hoc, read
as description, and reported beside the planned measurement, not in its place.

| Coin, 2020-02-01 → 2023-01-31 | Off | On | On − off | Uncapped | Orders the cap reduced, off → on |
|---|---:|---:|---:|---:|---|
| BTCUSDT | −158 | +671 | +829 | +671 | 169 → 0 |
| ETHUSDT | +1,514 | +1,513 | −0 | +1,513 | 1 → 0 |

* **On BTCUSDT from 2020-02-01, S3 is the difference between −158 USD and +671 USD**: 829 USD on a 1,000 USD unit
  over three years, with 169 opening legs reduced. For those three years the comparison of section 6.7 is now a
  measurement and it pointed the right way. Its fourth year is the holdout and was not run again.
* **Why the planned window shows 13 USD on the same coin.** From 2020-09-01 the BTCUSDT account is never far below
  its start. From 2020-02-01 it loses first (the seven months before September net about −390 USD uncapped), and
  every reversal after that opens less than the unit while the strategy's best stretch on this coin follows. On
  ETHUSDT the account does not fall early, and the rule changes nothing.
* The analysis prints an interval for the two pooled coins (+0.18 [+0.00, +0.37]) because it is the same code. It is
  **not read**: two coins, chosen after a result.

### 13.3 What the measurement supports, and what it does not

* **S3 is path-dependent.** It costs nothing while an account is at or above its start, a great deal when a winning
  stretch follows an early loss (BTCUSDT from 2020-02-01: 829 USD; ETCUSDT: 575 USD), and it *saves* money when the
  losses go on (up to 238 USD). Over the nine coins of the planned window it nets to an effect that cannot be told
  from zero. Section 12 and the defect register said its effect "is not bounded" by the one point of the as-is
  probe; that stands, and this is its measured range on the train split.
* **With the rule and an account above water, a run at 2,000 USD equals the run at 100,000 USD to the dollar**
  (six coin-windows of six). That is what "a fixed unit" was meant to be, and it checks the rule's implementation on
  real bars from a second side.
* **It does not make `leg_following` a better strategy.** Uncapped, the pooled Sharpe ratio is −0.39; with the rule
  at 2,000 USD it is −0.33; neither can be told from zero or from the other. A wrong position size was removed, not
  a loss.
* **It says nothing certain about a recorded number.** Every `leg_following` figure made at 1,000 USD on 2,000 USD
  carries S3 in an amount that depends on its own path. H1's validation rows would have to be made again to know,
  and H1 is decided: the guards refuse it. The possible order of magnitude is what these runs show: hundreds of USD
  on a 1,000 USD unit over two to three years, in either direction.
* Train split only, nine coins, one window and two coins on a second; no validation or test bar, and the holdout
  was not read again. No verdict about a strategy or a family changes.

### 13.4 Runs and verification

* **40 runs** (36 from a checkout at `dd69ad5`, 4 at `8eaa24d`), all completed, none refused, no window past
  2023-01-31. The task has now made 1,636 runs.
* **One correction after the first reading, to the tables and to no number.** The renderer printed the planned
  window as fixed text in its header, which was wrong for the post-hoc runs. It now takes the window from the runs
  and marks a post-hoc manifest; the evidence JSON of the planned measurement gained those two fields, and its
  figures and its CSV are what commit `E-71 (50)` holds.
* The twin risk file is the one file that sets the key. The sentences of section 12 and of the register that said
  "no committed risk file sets the key" were true when written; `docs/RISK_POLICY.md` now says "no risk file a
  recorded run reads" and names the twin.

| Check | Result |
|---|---|
| The whole suite at `E-71 (49)`, the plan and the analysis before any run | 1842 passed, 5 skipped, 6 xfailed |
| The whole suite on the tree of this section's commit | **1845 passed, 5 skipped, 6 xfailed** in 176 s; nothing failed |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 336 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/` (the three of section 11 and the twin risk file) and nothing modified; nothing deleted |

Not pushed, no PR, nothing merged.

## 14. Addendum, 2026-11-17: the owner's decision on the permanent halt

**The decision.** Item 2 of section 10 asked whether to keep the permanent halt of `config/risk/phase1.yaml` or to
replace it by a resumable one. Shown the evidence below and two ways to go (keep it; measure a resumable halt first,
18 runs, as a description), the owner chose: "نگه دار" ("keep it"). Nothing changes: no risk file is written, no
resumable envelope was measured, and no run was made for this decision. `phase1.yaml` could not have been edited in
any case: it is a protected file and the envelope of H1's record. "Replace" could only have meant a new file for
later work.

**The evidence it was taken on.** No new run: per coin, the Phase-1 run as the system stands (`phase1.yaml` with its
three stops) beside the off run of section 13 (the same limits with the stops out of reach), both at 1,000 USD on
2,000 USD, 2020-09-01 → 2023-01-31, 1× costs (`docs/e71/evidence/phase1/runs.csv`,
`docs/e71/evidence/s3_effect/s3_effect.json`). Net results in USD; `tests/test_e71_halt_decision.py` rebuilds the
table from those two files.

`bos_choch/leg_following`:

| Coin | With the stops | First halt | Without them | Final equity without them |
|---|---:|---|---:|---:|
| BTCUSDT | +363 | 2021-05-25 | +1,047 | 3,047 |
| ETHUSDT | +681 | 2021-02-07 | +408 | 2,408 |
| LINKUSDT | +24 | 2020-09-13 | −1,047 | 953 |
| ATOMUSDT | +92 | 2021-01-09 | −1,903 | 97 |
| ZECUSDT | −203 | 2020-10-14 | −1,743 | 257 |
| ETCUSDT | +144 | 2021-01-25 | +1,229 | 3,229 |
| ZILUSDT | −159 | 2020-11-24 | −1,226 | 774 |
| DASHUSDT | −79 | 2021-01-02 | +589 | 2,589 |
| IOTAUSDT | −226 | 2020-12-02 | −1,665 | 335 |
| **Nine accounts** | **+638** | | **−4,312** | |

* **With the stops the nine accounts end at +638 USD together; without them at −4,312 USD.** The stops are better on
  six coins of nine. On five of the nine the account without them loses 52 % to 95 % of its 2,000 USD.
* **What the stops cost** is on the three coins where the rule went on to win (BTCUSDT, ETCUSDT, DASHUSDT): 2,436
  USD that the unhalted accounts made and the halted ones did not. Which coins those would be is not known in
  advance.
* **Every run halts early**: the first halt falls between 2020-09-13 and 2021-05-25 in a window that ends in January
  2023. That is section 3.2's fuse, seen from its other side.
* **`bos_choch/bos_entry_choch_exit` shows the same**: −91 USD with the stops and −5,257 USD without them over the
  nine accounts; the stops are better on five coins of nine.
* The pair differs in all three stops of the file (the daily-loss limit, the drawdown halt, the volatility limit),
  so this is their effect together, not the halt's alone.

**Why "keep" is the reading of this evidence.** The halt is not what is wrong. The rule loses on most of these
coins, and no design of a halt gives a rule an edge: it only moves the result between the coins that go on to win
and those that go on to lose. For a rule whose edge is not shown, the permanent halt is the envelope that spends the
least time in the market. A different envelope belongs in the pre-registered document of a rule that is worth
protecting, with the position size decided first, as `docs/HYPOTHESIS_H2.md` §7 did (a 200 USD unit, then a halt
that resumes). The program is closed and E-71 found no such rule.

**What this does not say.** Train split, nine coins, one window, in sample. A resumable halt was not measured and is
neither better nor worse on this evidence: it is untested. The related observation of section 10, item 2 (the order
cap is a fixed USD figure and refuses a larger order) stands as documented behaviour and was not part of this
decision.

**Still open in section 10:** S1, S2, S4 and S14 of item 1, and items 3 to 8.

**Verification on the tree of this section's commit:** the whole suite, 1846 passed, 5 skipped, 6 xfailed in 160 s
(the 1845 of section 13 and the test of this table); `ruff check .` clean; `ruff format --check .`, 337 files
already formatted; `mypy`, no issues found in 119 source files. Only this report and the new test changed. Not
pushed, no PR, nothing merged.

## 15. Addendum, 2026-11-17: the owner's decision on S4

**The decision.** S4 of item 1 of section 10: a risk flatten is asked for once, and if its exit meets a bar without
volume the position stays open while the engine reports the halt. Shown three ways (an opt-in rule, leaving it, a
fix by default), the owner chose the first: "رفع انتخابی" ("the opt-in fix").

**What was done** (commits `E-71 (54)` to `E-71 (56)`).

* **The rule.** A risk file may set `flatten_until_flat: true` (`docs/RISK_POLICY.md` §2). While a halt, a stop or
  the day's daily-loss breach holds and a position is open, the engine reports the flatten as outstanding at every
  close, and the harness sends one more reduce-only exit for each open position that has no order waiting. An exit
  still queued behind a gap in a symbol's bars is not doubled. The claim ends with the breach, and never for a
  permanent halt or a stop. It only ever adds exits.
* **Unset, nothing moved.** No risk file sets the key. The engine's new flag is never set, the key is in no policy
  snapshot and no `config.json`, and section 4.2 still describes every configuration on record: S4 is open by
  default and its proof in `tests/test_e71_defects.py` still fails as expected.
* **Why not a fix by default.** It would change a run only if a flatten had been left unfilled in it. That is known
  not to have happened in E-71's runs. For the recorded runs on validation data it cannot be shown from here, and a
  number that might move is not moved.

**Whether S4 ever happened in E-71: no.** Section 4.2 gave the per-coin figure. The runs on the whole universe had
not been checked; they are now, by a command added for it (`e71_defect_effects.py books`).

| Runs | Runs that record a risk flatten | Flatten requests | Left a position open at the next close |
|---|---:|---:|---:|
| Per coin, as the system stands (`phase2/baselines.json`) | 192 | 1,402 | 0 |
| On the whole universe, 53 runs (`phase2/s4_books.json`) | 10 | 6,994 | 0 |

The first row counts the closes at which a flatten was asked, the second the flatten decisions, one per symbol
held. The ten universe runs are `market_ew` as it stands, its book-brake variants, its holdout runs and
`btc_buy_hold`: the books the envelope halts or flattens. The case needs a bar without volume right after a
breach, which is rare on a liquid coin and less rare near a delisting; `docs/BACKTEST_PROTOCOL.md` §3 records one
such bar on BTCUSDT in the whole validation split.

**Checked on built data** (`tests/test_e71_flatten_until_flat.py`, 13 tests): unset, the engine never reports an
outstanding flatten and both harnesses leave the position open, as the proof records; set, the proof's scenario is
asked again at the next close and is flat one bar later, through both harnesses; a daily-loss claim ends with the
UTC day, a halt's with its cooldown, a permanent halt's and a stop's never; an exit still queued behind a gap is not
doubled, and that run's decisions are the same with the key and without it.

**Checked on real bars: 12 of 12 identical.** The twelve runs of `docs/e71/run_manifest_s4_identity.json` (the three
identity references and `bos_choch/leg_following` as the system stands on the nine voting coins, every one of which
halts) were made from a checkout at `37a3f77`, which holds the rule, and compared with their originals of `31c4350`
(`docs/e71/evidence/rerun/s4_identity.json`). Every pair is identical and the two committed rows the references
repeat are reproduced. Every window ends on 2023-01-31 or earlier. The task has now made 1,648 runs, all on the
train split.

**What this does not say.** The rule's effect was not measured on real bars and cannot be on these runs: there is no
case for it to act on. What it changes is shown on built bars only. It says nothing about S1, S2 or S14.

**Still open in section 10:** S1, S2 and S14 of item 1, and items 3 to 8.

| Check | Result |
|---|---|
| Predicted before the change | no existing test moves: the new flag is never set unless a risk file sets the key |
| The whole suite at `E-71 (54)`, the code change with its first 9 tests | 1855 passed, 5 skipped, 6 xfailed: the 1846 of section 14 and the 9 |
| The whole suite on the tree of this section's commit | **1859 passed, 5 skipped, 6 xfailed** in 164 s; nothing failed |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 338 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/` and nothing modified, as in section 13; nothing deleted |

Not pushed, no PR, nothing merged.

## 16. Addendum, 2026-11-17: the owner's decision on S2

**The decision.** S2 of item 1 of section 10: the abnormal-volatility limit cannot act in the first 744 in-window
bars (31 days) of a run, because the harnesses feed it in-window bars only. Shown three ways (an opt-in rule,
leaving it, a fix by default), the owner chose the first: "رفع انتخابی" ("the opt-in fix").

**What was done** (commits `E-71 (57)` to `E-71 (59)`).

* **The rule.** A risk file may set `volatility_state_from_warmup: true` (`docs/RISK_POLICY.md` §2). Both harnesses
  then hand every warm-up close to the engine's volatility state, and to nothing else of the engine: before the
  window begins no day rolls, no peak moves, no breach is checked and no audit line is written. With a warm-up of at
  least 744 bars the limit is warm at the first in-window close; a shorter one leaves it cold for the remainder. It
  is the probe's patch of section 4.2 as a rule, in both harnesses instead of one.
* **Unset, nothing moved.** No risk file sets the key. Neither harness hands the engine a warm-up bar, the engine
  refuses one, the key is in no policy snapshot and no `config.json`, and section 4.2 still describes every
  configuration on record: S2 is open by default and its proof in `tests/test_e71_defects.py` still fails as
  expected.
* **Why not a fix by default.** Unlike S4, S2 happens on real bars, so a fix by default is known to move runs:

| The S2 probe, 30 runs as the system stands (T15, `phase2/probe_s2.json`) | Limit cold, as it stands | Limit warm |
|---|---:|---:|
| Entries refused for abnormal volatility, all 30 runs | 100 | 148 |
| Runs whose result changed | | 2 of 30 |
| `buy_hold` on BTCUSDT, net | +63.8 % | +62.7 % |
| `buy_hold` on ETHUSDT, net (first halt 8 hours earlier when warm) | −10.6 % | −10.2 % |

  All 48 additional refusals fall in the first week of September 2020, on those two runs; no `leg_following` run
  changed. The effect on these runs is small, and it is real. A recorded run changes wherever the limit would have
  acted in its first 744 in-window bars, which cannot be ruled out for the runs on validation data.

**Checked on built data** (`tests/test_e71_volatility_warmup.py`, 11 tests): unset and with the key set to false,
the entry of the defect proof is approved, as the proof records; set, it is refused `abnormal_volatility` through
the single-symbol harness, and the first entry of a one-coin set whose warm-up ends wild is refused through the
other; 743 warm-up bars leave the limit cold and the 744th warms it; the day, the peaks, the halts and the engine's
counters are untouched by a warm-up bar; on calm bars a run decides the same with the key and without it.

**Checked on real bars: 12 of 12 identical.** The twelve runs of `docs/e71/run_manifest_s2_identity.json` (the three
identity references and `bos_choch/leg_following` as the system stands on the nine voting coins, every one with a
warm-up of at least 744 bars) were made from a checkout at `f0cea45`, which holds the rule, and compared with their
originals of `31c4350` (`docs/e71/evidence/rerun/s2_identity.json`). Every pair is identical and the two committed
rows the references repeat are reproduced. Every window ends on 2023-01-31 or earlier. The task has now made 1,660
runs, all on the train split.

**What this does not say.** No run was made with the key on real bars. The table above is the probe's, made with a
patch of the symbol-set harness and not with the key; that the key gives the same runs is true by construction of
the code and is not shown by a run. Showing it needs a risk file that sets the key and the same 30 runs made again;
that was offered to the owner and not asked for. It says nothing about S1 or S14.

**Still open in section 10:** S1 and S14 of item 1, and items 3 to 8.

| Check | Result |
|---|---|
| Predicted before the change | one pin moves (the list of opt-in keys, which gains a third) and no other test |
| The whole suite at `E-71 (57)`, the code change with its first 9 tests | 1868 passed, 5 skipped, 6 xfailed: the 1859 of section 15 and the 9 |
| The whole suite on the tree of this section's commit | **1870 passed, 5 skipped, 6 xfailed** in 156 s; nothing failed |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 339 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/` and nothing modified, as in section 13; nothing deleted |

Not pushed, no PR, nothing merged.

## 17. Addendum, 2026-11-18: the owner's decision on S14, and a correction to what the owner was shown

**The decision.** S14 of item 1 of section 10: after an exception on one intent the risk engine rejects every later
intent of that close, for every symbol, a reduce-only exit included. `docs/RISK_POLICY.md` §5 says so and §4 says an
exit is never blocked; the code follows §5. Shown three ways (an opt-in rule, leaving it, a fix by default), the
owner chose the first: "رفع انتخابی" ("the opt-in fix").

**What was done** (commits `E-71 (60)` to `E-71 (62)`).

* **The rule.** A risk file may set `exits_decided_after_exception: true` (`docs/RISK_POLICY.md` §2). A reduce-only
  intent that arrives after an exception of its close is then evaluated as any exit is: approved when it reduces a
  position on the right side, cut to that position, and rejected with its own exception when its own evaluation
  raises. An intent that opens or increases exposure is rejected as before. It only ever adds exits. The engine
  keeps no new state and neither harness changes.
* **Unset, nothing moved.** No risk file sets the key. The engine reads it only after an exception of the same
  close, the key is in no policy snapshot and no `config.json`, and section 4.2 still describes every configuration
  on record: S14 is open by default and its proof in `tests/test_e71_defects.py` still fails as expected.
* **Why not a fix by default.** Which of the two sentences wins is a rule of the policy, and a change by default
  makes the engine approve what it rejects today. It would change a run only if an exit followed an exception at one
  close. That is known not to have happened wherever it can be read (below); for ten committed rows it cannot be
  read.

**Whether S14 ever happened: no, wherever it can be read.** Section 4.2 called it "not measurable: no run shows an
engine exception", and nothing committed stood behind the second half. It is counted now, by a command added for
it (`e71_defect_effects.py exceptions`, `docs/e71/evidence/phase2/s14_exceptions.json`). An exception inside
`evaluate` is a rejected decision whose first reason begins `exception:`, and every intent the engine then answers
unevaluated has the reason `risk_engine_exception_this_bar`; a run's metrics count its rejected decisions by that
first reason.

| Where | Read | Rejected decisions | With an engine exception |
|---|---:|---:|---:|
| The runs of E-71, every one the launcher made | 1,672 runs, 5,211,119 risk decisions | 4,607,455 | 0 |
| Committed trial rows that carry their rejection counts | 265 of 275 | | 0 |
| Committed trial rows that carry none | 10 of 275 | | not known |

The 4,607,455 rejections fall under 15 reasons that sum to that figure. Every trial the launcher started has a
completed run and every entry of the eleven manifests is accounted for (1,627 completed, 12 conditional entries that
did not run, and the 45 runs of the two probes). The ten silent rows are the eight historical probes of H1, whose
rows hold a short summary without the counts, and two H3 rows of runs that were killed and have no result.

**Where it can bite.** At a close the harnesses decide the engine's flatten or volatility cut first, then the
delisting-window closes, then the strategy's intents, and a portfolio source sends every exit before every opening.
So an exit stands behind an exception only when an earlier exit of that close raised or, for per-symbol rules on a
set of coins, when an earlier coin's intent did. The worst case is a flatten, because as the default stands nothing
asks for it again (S4). On built bars, `buy_hold` on two coins with a daily-loss breach at one close, where the exit
of the first coin cannot be evaluated:

| Risk file | First coin (its own exit raises) | Second coin |
|---|---|---|
| as every recorded run's file stands | open through the breach | open through the breach |
| `exits_decided_after_exception` | open through the breach | flat at the next open |
| `flatten_until_flat` (S4, section 15) | flat one bar later | flat one bar later |
| both keys | flat one bar later | flat at the next open |

This key does not repair an exit whose own evaluation raises; the S4 key asks for it again. The two together close
everything that can be closed as early as it can be.

**Checked on built data** (`tests/test_e71_exits_after_exception.py`, 18 tests): unset and with the key set to
false, the exit of the defect proof is rejected, as the proof records; set, it is approved, an opening on either
side is still refused and one order is minted; the next close is an ordinary close; an exit that raises is rejected
with its own exception and the exit after it is decided; a reduce-only intent with no position or on the wrong side
is rejected for that, and one above the position is cut to it; the saved state has the keys it had; the table
above, and a strategy's exit behind another coin's failed entry (decided at that close with the key, one close later
without); a run in which nothing raises decides the same with the key and without it, through both harnesses.

**Checked on real bars: 12 of 12 identical.** The twelve runs of `docs/e71/run_manifest_s14_identity.json` (the
three identity references and `bos_choch/leg_following` as the system stands on the nine voting coins) were made
from a checkout at `b5694d3`, which holds the rule, and compared with their originals of `31c4350`
(`docs/e71/evidence/rerun/s14_identity.json`). Every pair is identical and the two committed rows the references
repeat are reproduced. Every window ends on 2023-01-31 or earlier. The task has now made 1,672 runs, all on the
train split.

**A correction to what the owner was shown.** Before the owner chose, the session laid out the three ways and said
that 57 of the 275 committed rows carry no rejection reasons (8 of H1, 48 decision rows of H3 and 1 of H4), so that
a fix by default could not be shown harmless for the decision runs on validation data. That count was wrong. It read
a row's `metrics` field only, and the decision rows carry their metrics as `metrics_json`. Read both ways, 265 rows
carry the counts and 10 do not, and all 46 completed H3 decision rows and the H4 decision row are among the 265. The
error ran in the direction of the session's own recommendation, and the owner's choice was made on the wrong figure.
What the corrected figure changes: a fix by default is known not to move 265 of the 275 rows, not 218. What it does
not change: the ten silent rows, that a default change is a change of what the engine approves, and that the opt-in
rule moves nothing. The corrected figure was put to the owner the same day; whether it changes the choice is the
owner's to say, and the rule stands as chosen until then.

**What this does not say.** The rule's effect was not measured on real bars and cannot be on these runs: no run has
a case for it to act on. About the ten silent rows nothing is shown. The eight probes are single-symbol BTCUSDT
runs, where an exit can follow an exception at one close only if an earlier reduce-only intent of that close raised;
that is a reading of the code, not evidence about those runs, and their artifacts, which are of runs on validation
data, were not read. It says nothing about S1.

**Still open in section 10:** S1 of item 1, and items 3 to 8.

| Check | Result |
|---|---|
| Predicted before the change | one pin moves (the list of opt-in keys, which gains a fourth) and no other test |
| The whole suite at `E-71 (60)`, the code change with its first 14 tests | 1884 passed, 5 skipped, 6 xfailed: the 1870 of section 16 and the 14 |
| The whole suite on the tree of this section's commit | **1888 passed, 5 skipped, 6 xfailed**; nothing failed |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 340 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/` and nothing modified, as in section 13; nothing deleted |

Not pushed, no PR, nothing merged.

## 18. Addendum, later on 2026-11-18: the owner's answer on the corrected count

Section 17 left one thing open: the owner had chosen the opt-in rule for S14 on a count that was wrong (57 committed
rows without rejection counts; the count is 10). The corrected figure was put to the owner with what it changes (a
fix by default is known not to move 265 of the 275 rows, not 218) and what it does not (the ten silent rows; that a
default change is a change of what the engine approves; that the opt-in rule moves nothing), and with the session's
recommendation, unchanged, to keep the opt-in rule. Asked whether the rule should stay, with a fix by default as the
other answer, the owner said: "بماند" ("let it stay").

So the decision of section 17 stands, now made on the right figure. No code, no evidence and no run changed for this
section: it adds this record and its pin (`tests/test_e71_exits_after_exception.py`). The task has made 1,672 runs,
all on the train split.

**Still open in section 10:** S1 of item 1, and items 3 to 8.

Not pushed, no PR, nothing merged.

## 19. Addendum, 2026-11-18: the owner's decision on S1

**The decision.** S1 of item 1 of section 10: a reduce-only exit above the participation cap (0.1 % of the fill
bar's quote volume) fills in full, and the simulator still logs it as if the part above the cap had been rejected.
No money is involved; what is wrong is the record (`rejected_excess`, `capacity_limited`, `rejected_excess.jsonl`,
the order's status). Shown three ways (leaving it and stating it where a reader looks, an opt-in key of the
execution file, a fix by default), the owner chose the first: "نگه دار" ("keep it").

**What the decision was taken on** (`docs/e71/evidence/phase2/s1_capacity.json`, by a command added for it,
`e71_defect_effects.py capacity`, which reads committed files only).

| Phase-1 runs of E-71 | Excess records | Exits that filled in full | Share of the records | Their notional beside what the runs traded |
|---|---:|---:|---:|---:|
| Per coin, as the system stands | 839 | 254 | 30 % | 2.1 % |
| Per coin, at signal level | 2,023 | 755 | 37 % | 1.2 % |
| On the 19 books as they stand | 2,869 | 859 | 30 % | 1.1 % |

The first two rows are section 4.2's; the books had not been counted. A reader of `rejected_excess` or
`capacity_limited` overstates how often the cap bound by about a third. The last column is the other half of the
same fact: that much of what these runs traded was an exit filled beyond the simulator's own liquidity limit (4.7 %
in the book where the share is largest, `market_ew` at twice the costs).

| The committed trial rows (`config/registered_trials*.json`) | Rows |
|---|---:|
| All | 275 |
| Carry the flag `capacity_limited` | 265 |
| Flagged | 195, with 50,715 excess records between them |
| Flagged, of validation-reading runs | 33 (32 decision rows of H3, the decision row of H4) |

A row holds the count and nothing by which an exit could be told from an entry, so how many of the 50,715 records
are exits is not known. A fix by default would change these counters on a rerun, and with them a registered output
of H3 and H4 (`capacity_limited` with the clipped notional, `docs/HYPOTHESIS_H3.md` §8); no profit, drawdown or
Sharpe figure would move.

**Why it is kept.** No money and no risk decision depend on it; the right split is already read from a run's own
files (`cts.analytics.evaluation.excess_breakdown`, which is how the table above was made); and the other two ways
cost more than they give: a fix by default moves recorded counters, and an opt-in key would be the first optional key
of the execution file, for a counter, in a program whose family search is closed.

**What changed.** Text and tests only (commits `E-71 (64)` and `E-71 (65)`). `docs/BACKTEST_PROTOCOL.md` §2 said that
an order above the cap fills up to the cap; a paragraph beside that row now says a reduce-only exit is the
exception, that it is logged as cut all the same, and how the records are told apart. §13 of the protocol and the
defect register record the decision. `tests/test_e71_exit_excess_decision.py` (5 tests) pins the kept behaviour on
the proof's scenario, the reading that tells the records apart, and the two tables above against the evidence. The
proof in `tests/test_e71_defects.py` stays `xfail(strict=True)`: the behaviour is known and kept.

**What this does not say.** Whether an exit should be cut by the cap is a modelling question whose answer would move
money (exits that cannot fill in a thin bar would stay open). It was named to the owner and is not proposed. The
records of the recorded rows were not split: that needs the artifacts of the recorded runs, which for 33 flagged
rows are of runs on validation data. No run was made for this section; the task has made 1,672 runs, all on the
train split.

**Item 1 of section 10 is closed.** S2, S3, S4 and S14 are opt-in keys of the risk file, unset in every risk file a
recorded run reads (sections 12, 15, 16 and 17); S1 is kept (this section). **Still open in section 10:** items 3 to
8.

| Check | Result |
|---|---|
| Predicted before the change | no existing test moves: no code of the simulator changes, and text is only added |
| The whole suite on the tree of this section's commit | **1893 passed, 5 skipped, 6 xfailed**; nothing failed: the 1888 of section 17 and the 5 |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 341 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/` and nothing modified, as in section 13; nothing deleted |

Not pushed, no PR, nothing merged.

## 20. Addendum, 2026-11-18: the E-71 block of the closing record

**The decision.** Item 6 of section 10: `docs/decisions/program_closure.md` §9 holds a dated block for every task
since the closure that changed something (E-57 to E-70), and none for E-71, because the task prompt closed every
existing file under `docs/decisions/` to this task (departure 8 of section 8). Shown three ways (appending the
block, which needs that limit lifted for this one file and for an appended block only; a new file beside the
record; leaving it as it is), and asked «بلوک E-71 به سند اضافه شود؟» ("shall the E-71 block be added to the
record?"), the owner answered: «اضافه کن» ("add it").

**What was done** (commit `E-71 (66)`). The block `**E-71 (2026-11-18).**` is appended at the end of
`docs/decisions/program_closure.md` §9, after E-70's. 71 lines were added and none was changed or removed: the text
above the block is the record as E-70 left it, byte for byte, and one blank line, with SHA-256
`7a3fdd06df8aa92c87b404ce5d9547b801096bdead1b0077c0892ebb456cfaa8`, which `tests/test_e71_closing_record.py` pins.
This is the one existing file under `config/` or `docs/decisions/` that E-71 has touched, and it touched it only by
this append.

**What the block says.** Why it is of this date and on whose word; what E-71 was and that it read the train split
only; what it found, as description; the five fixes that cannot move a recorded number; the four opt-in keys with the
owner's words and dates; the two things kept; the four files added under `config/`; the five identity checks; the
slip over the count of rows (57, in fact 10) and the owner's answer; and what stays open. It ends as every block of
that section ends: nothing above it changes, the test split stays locked, and a fresh registry counts 88 / 275.

**Checked.** Before any pin was moved, the ten test files that read the closing record were run on the record with
the block appended: 316 passed, as predicted, because the block ends with the sentence the record ended with. One
pin is moved all the same, as each earlier block moved its predecessor's: E-70's "the block is the record's last" in
`tests/test_run_directories_deleted.py` now pins that the E-70 block ends where it ended, with its "Moved at E-71"
reason. `tests/test_e71_closing_record.py` (4 tests) pins the block, holds every figure it states against the
committed evidence, and checks the moved pin's reason. `docs/BACKTEST_PROTOCOL.md` §13 points to the block.

**Item 6 of section 10 is closed.** Still open there: item 8 (the scratch data, and two local tags for the probe
commits). Items 3, 4, 5 and 7 are statements for the owner to know and ask for nothing. A push, a PR and a merge are
the owner's.

| Check | Result |
|---|---|
| Predicted before the change | no existing test fails when the block is appended; one pin is moved by hand because its meaning changed |
| The whole suite on the tree of this section's commit | **1897 passed, 5 skipped, 6 xfailed**; nothing failed: the 1893 of section 19 and the 4 |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 342 files already formatted / no issues found in 119 source files |
| Protected files | four added files under `config/`; `docs/decisions/program_closure.md` appended to, on the owner's word, and not otherwise changed; nothing deleted |

Not pushed, no PR, nothing merged.

## 21. Addendum, 2026-11-18: two local tags for the probe commits

**The decision.** Section 12 said that the two probe commits are on no branch, that git will collect them in time,
and that the owner may want two local tags to keep the original ids. Asked on 2026-11-18, the owner answered:
«بساز» ("make them").

**What was done.** Two annotated tags in the local repository, each with a message that names its patch and its
evidence:

| Tag | Commit | The probe | Patch | Evidence |
|---|---|---|---|---|
| `e71-probe-s2` | `f6b70a7` | S2: the warm-up bars feed the volatility state of the set harness; 30 runs | `docs/e71/defects/s2_probe.patch` | `docs/e71/evidence/phase2/probe_s2.json` |
| `e71-probe-s3` | `3381399` | S3: a reversal's opening leg is not charged for the position its closing leg closes; 15 runs | `docs/e71/defects/s3_probe.patch` | `docs/e71/evidence/phase2/probe_s3.json` |

Both commits have `7edd809` (`E-71 (25)`) as their parent and were never merged. Checked after tagging: each tag
resolves to its commit, and the remote lists the tags `h3-frozen` and `h4-frozen` and no other.

**What this does and does not do.** The tags keep the two commits from being collected in this repository on this
machine, which every worktree of the checkout shares. They are not pushed: a clone from GitHub has neither the tags
nor the commits, and publishing them is the owner's call. A test cannot pin a local tag, so
`tests/test_e71_defect_effects.py` pins what is committed: both patches, both evidence files, and that the defect
register and this section name each commit with its tag. No file that a run executes changed for this section, and
no run was made.

**Still open in section 10:** the scratch data of item 8 (`artifacts/e71/`, 4.1 GB, and `state/e71/`, in the task's
worktree), which is kept. A push, a PR and a merge are the owner's.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit | **1898 passed, 5 skipped, 6 xfailed**; nothing failed: the 1897 of section 20 and the 1 |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 342 files already formatted / no issues found in 119 source files |
| Protected files | as in section 20; nothing deleted |

Not pushed, no PR, nothing merged.

## 22. Addendum, 2026-11-18: a general permission, and what was done under it

**The owner's words.** After the session had listed what was left to the owner alone (a push, a PR and a merge; the
scratch data; `CLAUDE.md`, which it had not touched), the owner wrote: «اجازه کارایی که میخوای رو بهت میدم» ("I give
you permission for the things you want to do"). The sentence names no action, and the task prompt says "No push, no
PR, no merge" and "No deletions". So the session used it for what is local and can be undone, and asked the owner to
name anything that is neither.

**Done under it: `CLAUDE.md` is brought up to date** (commit `E-71 (68)`). Its expected suite count (it said 1417
passed, 5 skipped; the tip of E-71 has 1898 passed, 5 skipped, 6 xfailed), the files `mypy` checks (113 and 119, for
87 and 93), the last task number, one line of state about E-71, two cells of the architecture table, and a rule 8:
the six `xfail(strict=True)` proofs of `tests/test_e71_defects.py` are never made to pass, and an opt-in key of the
risk file is set only in a new risk file. No rule that was there is changed. No test reads `CLAUDE.md`.

**Not done under it.**

* **A push and a PR.** They publish the branch, and the task prompt forbids them. The session asked the owner whether
  to push `claude/e71-system-evaluation` and open a PR, and waits for that answer.
* **A merge.** It is the owner's decision after a verification that is not this session's own
  (`CLAUDE.md`, "How work flows").
* **Deleting the scratch data.** It cannot be undone short of making 1,672 runs again, and nothing needs the space.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit | **1898 passed, 5 skipped, 6 xfailed**; nothing failed: no test was added |
| `ruff check .` / `ruff format --check .` / `mypy` | all checks passed / 342 files already formatted / no issues found in 119 source files |
| Protected files | as in section 20; nothing deleted |

Not pushed, no PR, nothing merged.

## 23. Addendum, 2026-11-18: the branch is pushed and a PR opened, on the owner's word

**The owner's words.** Section 22 ended with one question to the owner, by name: whether to push
`claude/e71-system-evaluation` and open a PR. The owner answered **«push و PR»** ("push and a PR"), to the task
session directly.

**What is done on it.** The branch is pushed to `origin` (`github.com/mhd84ir/indicator`) with this section's
commit, `E-71 (69)`, as its tip, and one pull request against `main` is opened from it. `origin/main` was fetched
first: it is `c61f549`, the branch's base, so the branch is 69 commits ahead of it and none behind. The PR's number
is not known when this is written; the PR's body names this section. This lifts the task prompt's "No push, no PR"
for this one branch and this one PR. It is also a departure from `CLAUDE.md` ("A task session never pushes and never
opens a PR"), made on the owner's word and not on the session's reading of the general permission of section 22.

**What is not done on it.**

* **A merge.** It is the owner's, and auto-merge is not enabled. The independent verification `CLAUDE.md` asks for
  before a PR ("The orchestrator verifies the branch on its own") was not made: the checks of this report are the
  task session's own, and the CI's once it has run on the PR.
* **The two local tags of section 21** are not pushed, so a clone has neither probe commit. Both patches and both
  evidence files are in the tree.
* **The scratch data** (`artifacts/e71/`, 4.1 GB, and `state/e71/`) is gitignored, is no part of the branch, stays on
  this machine and is not deleted.
* Nothing is pushed to `main` and no other branch is touched.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit | **1898 passed, 5 skipped, 6 xfailed**; nothing failed: no test was added |
| `ruff check .` / `ruff format --check .` | all checks passed / 342 files already formatted |
| `mypy` | unchanged since section 22: no file it checks was touched |
| Protected files | as in section 20; nothing deleted |

Pushed, with this section's commit as the tip; one PR open; nothing merged.

## 24. Addendum, 2026-11-18: the merge, the CI that did not run, and what stands in for it

Written after the merge, on the task's branch. Sections 1 to 23 are on main as they were merged; this section and the
commit before it (`E-71 (70)`) are not, until the owner says so.

**The merge.** The owner merged PR #53 (<https://github.com/mhd84ir/indicator/pull/53>) on GitHub at 21:39:06 UTC on
2026-11-18, forty seconds after it was opened, as the merge commit `67f2132` ("Merge pull request #53 from
mhd84ir/claude/e71-system-evaluation"). The task session did not merge and did not enable auto-merge. `git diff
0acea2c 67f2132` is empty: main's tree is the tree of `E-71 (69)`.

**GitHub's CI did not run.** The PR's run (44403553429) and main's run after the merge (44403673813) both ended
`failure` in two seconds with no step. The annotation of each job says: "The job was not started because recent
account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section
in your settings". The scheduled dependency audit of 2026-11-16 (43877537060) ended the same way, so this dates from
2026-11-16 at the latest; the last run with steps is main's of 2026-11-11, on `c61f549`. The red mark on main is this
and not a failed check. No test, lint or type check of E-71 has run on GitHub.

**The owner's words.** Told this, the owner wrote «من نمیتونم مشکل پرداخت رو حل کنم پس روش وای نسا و ادامه بده» ("I
cannot solve the payment problem, so do not wait on it and continue").

**What stands in for it.** The CI's four checks, from a detached checkout of `67f2132` in the session's scratchpad
that holds the committed files and nothing else (`git status --short --ignored` empty before the checks, `git status
--short` empty after them), with the working directory there, so that `cts` was imported from that checkout (printed
before each check):

| Check, on a clean checkout of main `67f2132` | Result |
|---|---|
| The whole suite, three workers (`-n 3 --dist loadfile`) | **1898 passed, 5 skipped, 6 xfailed** in 375 s, exit 0 |
| `ruff check .` | all checks passed |
| `ruff format --check .` | 342 files already formatted |
| `mypy` | no issues found in 119 source files |

**What it is not.** It is not the CI: it used the Mac's shared environment, the one the task was developed in, and
not one built by `uv sync --frozen --all-extras`; it ran `-n 3` and not `-n auto`; and it ran on macOS and not on the
CI's Ubuntu image. It is not the orchestrator's independent verification either: it is the task session's own, on
main instead of on the branch. What it adds to section 23's checks is that the result does not depend on anything
uncommitted in the task's worktree.

**The guidance, brought up to date** (commit `E-71 (70)`, before this section's). The owner then wrote «ادامه بده»
("continue"). It names no action, so, as with the general permission of section 22, it was used for what is local
and can be undone: the guidance that the merge had left wrong for the next session.

* `CLAUDE.md`: a paragraph under "Commands" saying that GitHub's CI does not run at present, that a red mark is
  therefore not a failed check, and to verify on a clean checkout instead. No rule is changed.
* `.claude/skills/verifying-a-change/SKILL.md`: the expected counts (it said 1417 passed, 5 skipped, and that a new
  xfail is a finding: now 1898 passed, 5 skipped, 6 xfailed, with the six named), the files `mypy` checks (113 and
  119), and a section 6 on the CI that does not run, with the clean-checkout method and what it is not.
* `.claude/skills/task-commits-and-records/SKILL.md`: the last task number; that the push and the PR of E-71 by the
  task session are an exception on the owner's word and not a precedent; and to check what a worktree holds that no
  commit holds before it is removed.
* `.claude/skills/running-on-real-data/SKILL.md`: a section on how E-71 made its runs (a committed manifest, what
  the launcher refuses, the scratch registry and artifacts kept in the worktree and not in the scratchpad, counting
  rows by their id prefix, the identity check).
* `.claude/skills/changing-pinned-behaviour/SKILL.md`: a section on a fix that could move a recorded number (the
  proof kept as `xfail(strict=True)`, the measured effect brought to the owner, the opt-in key, and that a figure
  given as a reason comes from a committed command).

No test reads `CLAUDE.md` or the skills. No file that a run executes or that `mypy` checks changed, and no run was
made.

**Not done.**

* **A second push and a second PR.** The owner's «push و PR» was for the PR that is merged. The two commits after the
  merge are on the local branch only, and the session asks the owner by name.
* **The closing record** is not appended to. Its E-71 block says "The branch `claude/e71-system-evaluation` is not
  pushed; a PR and its merge are the owner's", which is of its date; a further block is the owner's to ask for.
* **The main checkout on the Mac** is not touched: its local `main` is `c61f549` until it is pulled.
* **The two local tags** of section 21 are not pushed, and **the scratch data** is kept. The scratch data lives in
  the task's worktree and is in no commit: removing that worktree would delete it.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit | **1898 passed, 5 skipped, 6 xfailed**; nothing failed: no test was added |
| `ruff check .` / `ruff format --check .` | all checks passed / 342 files already formatted |
| `mypy` | unchanged since section 22: no file it checks was touched |
| Protected files | as in section 20; nothing deleted |

Sections 1 to 23 merged into main as `67f2132`; this section and `E-71 (70)` not pushed.

## 25. Addendum, 2026-11-18: the probe tags are pushed and the scratch data is deleted, on the owner's word

Written on the task's branch after the owner merged PR #54 (<https://github.com/mhd84ir/indicator/pull/54>), the
second push and PR, which the owner asked for with «push و PR» ("push and a PR") and which carried `E-71 (70)` and
`(71)`. Main is `4a82504` and holds sections 1 to 24.

**The owner's words.** Told that two things were left as they were (the scratch data in the task's worktree, and the
two local tags, unpublished), the owner wrote «انجام بده این دو کار رو هم» ("do these two things too"). For the tags
that names an action. For the scratch data it does not: the only thing to do with it, other than keeping it, is a
deletion that cannot be undone. So the session pushed the tags, deleted nothing, and asked «داده موقت E-71 (۴٫۱
گیگابایت) برای همیشه حذف شود؟» ("shall the scratch data of E-71 (4.1 GB) be deleted for good?"), saying what would
go, that it cannot be undone short of about twenty machine hours of runs, and what stays. The owner answered
**«بله، حذف کن»** ("yes, delete").

**The tags.** `e71-probe-s2` (at `f6b70a7`) and `e71-probe-s3` (at `3381399`) were pushed to `origin`, and nothing
else with them. Before the push each tag was made again on the same commit, because its message ended "a local tag,
not pushed"; it now ends "Tagged locally on the owner's word of 2026-11-18 to keep the commit id, and pushed to origin
later the same day on the owner's word." The remote lists four tags: these two, `h3-frozen` and `h4-frozen`. A clone
now has both probe commits. Sections 21, 23 and 24, the defect register's note of 2026-11-18 and the bodies of both
PRs say the tags are not pushed: each is of its time.

**What was written before the deletion** (commits `E-71 (72)` and `E-71 (73)`). A committed command,
`scripts/experiments/e71_scratch_manifest.py` (`cts/research/e71_scratch.py`), read the two directories and wrote
`docs/e71/evidence/scratch_deleted/`. It reads and deletes nothing.

| What the scratch data held on 2026-11-18 | Value |
|---|---|
| Files and bytes | 35,780 files, 4,376,111,773 bytes; no symbolic link |
| `artifacts/e71/` | 35,777 files, 4,343,429,789 bytes |
| `state/e71/` (the scratch registry) | 3 files, 32,681,984 bytes |
| Run directories | 1,672 run directories, one for each E-71 row of the scratch registry and none without a row |
| gzip files | 11,100, holding 46,766,155,627 bytes of content |
| `manifest.tsv` | one line per file: SHA-256, size, path and, for a `*.gz` file, the SHA-256 and size of its content; SHA-256 of the manifest `be5b60f5a7803900c090c2637199559f914f8a126bac0d43b8cf04182fe288b3` |
| `registry_rows_after_holdout.json` | the 88 rows that `docs/e71/evidence/holdout/registry_rows.json` does not hold (the 40 runs of section 13 and the four identity checks of 12); the 1,584 it holds were in the registry as exported |
| The rows | all 1,672: completed, on the train split, `reads_validation` 0 |
| `launcher_log_after_holdout.jsonl` | the 264 lines of the launcher's log after the committed copy, which was a prefix of the log byte for byte |

Three lines of the manifest (the launcher's log, one `equity.csv.gz` with the hash of its content, and `trials.db`)
and its line count were checked by hand against `shasum`, `gunzip` and `find` before it was committed.
`tests/test_e71_scratch_deleted.py` pins the record to itself and to the evidence committed before it.

**The deletion.** On 2026-11-18 at about 23:05 UTC, after `E-71 (73)` was committed, two directories of the task's
worktree (`.claude/worktrees/e71-system-evaluation`) were removed by their full paths: `artifacts/e71/` and
`state/e71/`. Checked before: no run, suite or other reader in progress. Checked after: both are gone and their empty
parents `artifacts/` and `state/` are left; the worktree's tracked files are unchanged; the main checkout's `state/`
(its `trials.db` is of 2026-11-04) and the data store are as they were; the free space of the volume went from 11 GiB
to 16 GiB. Nothing else was deleted: not the worktree, not the branch, not a committed file. With this, item 8 of
section 10 ("Scratch data kept, nothing deleted") is closed.

**What can no longer be done without making runs again.**

* **Recomputing the evidence.** The commands of section 11 that take `--artifacts-dir` or `--registry` computed the
  committed evidence from the scratch data. They now need the runs made again: the manifests under `docs/e71/` and the
  launcher still make them, on the train split only, in about twenty machine hours on this Mac for all of them (the
  first 1,584 took 19.5).
* **Comparing a run made again with its original** is done by the manifest's content hashes, for the files that hold
  results. `trial.json` and `audit.jsonl` hold fields that differ from run to run (`cts/research/e71_rerun.py` names
  them), so their hashes are not expected to repeat.
* **The files of each run** (the per-bar series, the fills, the audit lines, each run's approval ledger and order
  store) are gone. Every table and figure of this report stands on the committed evidence under
  `docs/e71/evidence/`, which was not touched.
* **The rows under the id `H1` on coins other than BTCUSDT** (section 10, item 5) now exist in the two committed
  exports only. No committed trial row was involved: a fresh registry still counts 88 / 275.

**The guidance.** Two sentences of the skills said the scratch data is kept, and now say when and how it was deleted
(`task-commits-and-records`, `running-on-real-data`). The counts of `CLAUDE.md` and of `verifying-a-change` follow the
six tests and the two source files this work added: 1904 passed, 5 skipped, 6 xfailed, and 115 and 121 files for
`mypy`. The defect register gets a dated note that the tags are pushed.

**Not done.**

* **A third push and a third PR.** These four commits (`E-71 (70)` and `(71)` are on main; `(72)`, `(73)` and this
  section's are not) are on the local branch only, and the session asks the owner by name.
* **The closing record** is not appended to. Its E-71 block says "The scratch data (`artifacts/e71/`, 4.1 GB, and
  `state/e71/` in the task's worktree) is uncommitted and kept", which is of its date. A block for this deletion, as
  E-70 has for the run directories of H3 and H4, is the owner's to ask for.
* **The worktree and the branch** of the task are not removed.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit, after the deletion | **1904 passed, 5 skipped, 6 xfailed**; nothing failed: the 1898 of section 24 and the 6 of `tests/test_e71_scratch_deleted.py` |
| `ruff check .` / `ruff format --check .` | all checks passed / 345 files already formatted |
| `mypy` | no issues found in 121 source files |
| Protected files | as in section 20; of the scratch data, two directories deleted on the owner's word; no committed file deleted |

Tags pushed; scratch data deleted; `E-71 (72)`, `(73)` and this section's commit not pushed.

## 26. Addendum, 2026-11-19: a second block of the closing record, on the owner's word

**What happened after section 25.** Asked by name, the owner answered «push و PR» ("push and a PR") a third time. The
branch was pushed (`fe22010..da70f57`) and PR #55 opened (<https://github.com/mhd84ir/indicator/pull/55>), and the
owner merged it at 23:32:31 UTC on 2026-11-18 as the merge commit `a0c8bd0`. The task session did not merge. Main
holds all 74 commits to `da70f57`, and `git diff a0c8bd0 da70f57` is empty. Because that PR adds code and GitHub's CI
does not run, the four checks were run from a clean detached checkout of `da70f57` before it was opened (`git status
--short --ignored` empty before, `git status --short` empty after, `cts` imported from that checkout):

| Check, on a clean checkout of `da70f57` | Result |
|---|---|
| The whole suite, three workers (`-n 3 --dist loadfile`) | **1904 passed, 5 skipped, 6 xfailed** in 150 s, exit 0 |
| `ruff check .` | all checks passed |
| `ruff format --check .` | 345 files already formatted |
| `mypy` | no issues found in 121 source files |

What such a run is not is in section 24: the Mac's shared environment, three workers, macOS, and the task session's
own check.

**GitHub's CI: every run since 2026-11-16.** Each was read again on 2026-11-19: its conclusion, its steps and the
annotation of its job.

| Run | Event, on | Result |
|---|---|---|
| 43877537060 | the scheduled dependency audit of 2026-11-16, on `c61f549` | `failure`, no step |
| 44403553429 | PR #53, on `0acea2c` | `failure`, no step |
| 44403673813 | the push to main, `67f2132` | `failure`, no step |
| 44414340402 | PR #54, on `fe22010` | `failure`, no step |
| 44414390465 | the push to main, `4a82504` | `failure`, no step |
| 44420353300 | PR #55, on `da70f57` | `failure`, no step |
| 44421626875 | the push to main, `a0c8bd0` | `failure`, no step |

All seven carry the same annotation: "The job was not started because recent account payments have failed or your
spending limit needs to be increased. Please check the 'Billing & plans' section in your settings". The desktop app
reported the failed check of PR #55 to the session as something to fix; nothing was changed or pushed for it, because
no check had run. The one review comment on that PR is Copilot's notice that it had no quota to review.

**The main checkout on the Mac** was fast-forwarded twice with `git pull --ff-only origin main`, clean before and
after each time: to `4a82504` on the owner's «بله، برسان» ("yes, bring it"), and to `a0c8bd0` on the owner's
«ادامه بده» ("continue"), read as the answer to the same question, which was then pending.

**The owner's words, and the block.** The session then said that the closing record still says the branch is not
pushed and the scratch data is kept, each of its date; that the file is protected; and that a dated block could be
appended with the text above it untouched. It asked «بلوک پایانی E-71 به سند بسته شدن برنامه اضافه شود؟» ("shall the
closing block of E-71 be added to the closing record of the program?"), and the owner answered **«اضافه کن»**
("add it"). The block `**E-71 (2026-11-19).**` is appended to `docs/decisions/program_closure.md` §9, after the block
of 2026-11-18: 59 lines were added and none was changed or removed. The text above the new block, with the one blank
line between, has SHA-256 `7149508c2c076a8d95a2d50476db9e3701fe8c5eda2fd7a0a5a4d4acd872b3ab`, computed from the file
before the edit and found again after it. The block records the three pushes and merges and that the orchestrator's
verification was made for none of them; that GitHub's CI did not run and what stood in for it; the two probe tags;
the deletion of the scratch data, with the figures of the committed record, and how it differs from the deletion
E-70 records (E-71's runs can be made again); the one module the code gained; and what stays open.

**The pins.** Predicted before the change: no existing test fails when the block is appended, because it ends with
the sentence the record ended with. Observed before any pin was moved: the twelve test files that read the closing
record, 337 passed and 6 xfailed. One pin is moved by hand: "the block is the record's last" in
`tests/test_e71_closing_record.py` now pins that the block of 2026-11-18 ends where it ended, and that file's reader
of the block stops where the second block begins, each with its "Moved at E-71 (2026-11-19)" reason.
`tests/test_e71_closing_record_after.py` (4 tests) pins the new block: that it is appended and the text above it has
the hash above; its sentences, the owner's words among them; its figures against the committed record of the scratch
data and against this report; the moved pin's reason; and that this section and the protocol say where the block is.
What is on GitHub (the merges, the tags, the runs) cannot be pinned by a test and is pinned as text.

**Also brought up to date.** `docs/BACKTEST_PROTOCOL.md` §13 gets a paragraph that points to the second block.
`CLAUDE.md` names both blocks, and its expected count and that of the `verifying-a-change` skill follow the four new
tests.

**Not done.**

* **A fourth push and a fourth PR.** This section's commit is on the local branch only, and the session asks the
  owner by name.
* **The task's worktree and its branch**, local and remote, are not removed. The worktree holds nothing that is not
  in git except three tool caches and two empty directories.

| Check | Result |
|---|---|
| The whole suite on the tree of this section's commit | **1908 passed, 5 skipped, 6 xfailed**; nothing failed: the 1904 of section 25 and the 4 of `tests/test_e71_closing_record_after.py` |
| `ruff check .` / `ruff format --check .` | all checks passed / 346 files already formatted |
| `mypy` | unchanged since section 25: no file it checks was touched |
| Protected files | `docs/decisions/program_closure.md` appended to on the owner's word and not otherwise changed; nothing else touched; nothing deleted |

The block is appended; this section's commit is not pushed.
