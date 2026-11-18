# E-71 Phase 2: the defect register

**State on 2026-11-12, later the same day: the five class-I entries are fixed; the class-II entries and S14 are
proven and unchanged, and their effect is not measured yet.** Every entry below was found by reading the code and
was proven by a test of the correct behaviour that failed on the code of `c61f549`
(`tests/test_e71_defects.py`). No market data was read for any of it. The fixes waited for the 409 per-coin
baselines of Phase 1, which ran on the unfixed code (`docs/E71_PROTOCOL.md` sections 9.2 and 10.2). Six proofs are
still decorated `xfail(strict=True)` (`pytest --runxfail tests/test_e71_defects.py` shows them fail): S1, S2, S3
(two), S4 and S14.

**State on 2026-11-13: the effect of the open entries is measured** on the per-coin baselines of Phase 1, and is the
last section of this file ("The measured effect"). Nothing is changed in the code: S1, S2, S3, S4 and S14 wait for
the owner's decision.

**How the fixes were made** (`changing-pinned-behaviour`): a logging probe wrapped the five code paths and the whole
suite ran once on the unfixed code (1770 passed, 5 skipped, 12 xfailed). Outside `tests/test_e71_defects.py` no test
reached a gap settlement, a set-up failure after registration, a listing error in the command, or an intent that is
not a market order; 24 tests reached the single-symbol command path, 22 of them with a registry record equal to the
committed file's. The prediction was therefore: no existing test moves, and the six class-I proofs pass. The table
of what was and what is now is `docs/BACKTEST_PROTOCOL.md` §13.

Two classes, as the owner's task prompt defines them:

* **Class I** — a fix cannot move a recorded number. It may be made by the `changing-pinned-behaviour` skill.
* **Class II** — a fix could move a recorded number. It is not made. Its effect will be measured on E-71's train
  baselines from a probe commit in a detached scratch checkout, and the owner decides.

"Recorded" means the rows of `config/registered_trials_*.json` and `config/historical_trials.json` and the numbers of
`docs/decisions/`. What those rows hold was read from the committed files: every row on one symbol is BTCUSDT, every
other row is the 237-symbol set, no row has status `running`, and no row has a rejection reason `exception` or
`risk_engine_exception_this_bar`.

## Summary

| # | What | Class | Why that class |
|---|---|---|---|
| S2 | The abnormal-volatility limit cannot act in the first 744 in-window bars of any run | II | 21 of 37 recorded H1 rows and almost every set row record `abnormal_volatility` rejections; whether one would have fallen in a window's first 31 days cannot be known without the data |
| S3 | `max_leverage` ignores what was approved at the same close: two symbols opening together exceed it, and a reversal's opening leg is cut by the position being closed | II | H1's `leg_following` reverses directly and every losing run is below its starting equity; 6 recorded set rows record `leverage_limit` rejections |
| S4 | A risk flatten is asked for once; if its order does not fill, the position stays open | II | 25 of 37 H1 rows record flattens and the validation split holds one zero-volume bar; set rows hold halts and thin coins |
| S1 | An exit above the participation cap fills in full and is logged as a partial fill | II (known) | most set rows are flagged `capacity_limited`; the counters are recorded numbers. Already listed in `docs/BACKTEST_PROTOCOL.md` under "Found and not changed … for the user's decision" |
| S8 | The single-symbol harness never charges a settlement inside a kline gap | I | every recorded single-symbol row is BTCUSDT, whose klines have no gap from 2020-02-01 to 2026-10-14 (`docs/DATA_NOTES.md` §2.1) |
| S12 | An error while a run is set up, after its trial is registered, leaves the row `running` | I | no recorded row is `running`; only the status of a run that never started its loop changes |
| S13 | The single-symbol CLI path rejects every order of a coin outside the committed five-row registry and ends completed and flat | I | every recorded single-symbol row is BTCUSDT, for which the registry the CLI loaded is the committed file |
| — | A window past a symbol's delisting leaves the single-symbol CLI path as a traceback (exit 1), not exit 2 | I | an input that crashes today |
| S14 | After an exception on one intent the engine rejects every later intent of that close, exits included | owner (corrected, see below) | no recorded row shows an engine exception, but the behaviour is what `docs/RISK_POLICY.md` §5 states, and a fix would make the engine refuse less |
| S18 | A limit order is approved and fills at the market price beyond its limit | I | no strategy or allocator emits one |

The three that weaken risk control and bear on how recorded results are read are S2, S3 and S4.

## The class-II entries

### S2 — the volatility limit is cold for the first 31 days of every run

* **Code.** `cts/risk/engine.py` `_update_volatility` is reached only from `_on_close`. Both harnesses call the
  engine only for in-window bars: `cts/backtest/harness.py` (`if in_window: actions = engine.on_bar(book, market)`)
  and `cts/backtest/portfolio.py` (`if in_window: actions = engine.on_close(...)`). The limit needs 24 bars of
  returns and 720 values of their volatility: 744 bars, all of them in-window.
* **Against.** The harness's own module text: "Warm-up bars (before `start_ms`) feed the structure engine, the regime
  detector, the strategy and the risk engine's volatility state". `docs/RISK_POLICY.md` §2 says "inactive until the
  baseline window is full" and does not say that the warm-up is not counted.
* **Proof.** `test_s2_the_volatility_limit_is_warm_at_the_start_of_the_window`: 800 calm warm-up bars, then 30
  in-window bars fifteen times as volatile, then an entry.
  `AssertionError: an entry after 30 bars at fifteen times the usual volatility was approved=True with reasons ()`
* **What a fix would do.** Feed the warm-up bars to the volatility state (no halt, no order). From bar 745 of a
  window on the state is what it is today, so a recorded run changes only if the limit would have acted in its
  first 744 bars.
* **Bearing on E-71.** Every as-is baseline of Phase 1 runs without this limit for its first 31 days: until
  2 October 2020 on the per-coin window and until 3 March 2020 on the full window (so the limit is warm by the
  crash of 12 March 2020).

### S3 — the leverage cap looks at the filled book only

* **Code.** `cts/risk/engine.py` `_evaluate`: `leverage_headroom = p.max_leverage * equity - book.gross_notional_usd()`.
  Orders approved earlier at the same close fill at the next open and are not in the book. The position cap a few
  lines above does discount an opposite position (`same_direction`); this check does not.
* **Against.** `docs/RISK_POLICY.md` §2: `max_leverage` is "gross notional / equity", 1.0.
* **Proof, two symbols.** `test_s3_two_symbols_opening_at_one_close_stay_inside_the_leverage_cap`: two coins,
  buy-and-hold, 1,000 USD each on 1,200 USD.
  `AssertionError: gross notional reached 1.669 of equity under a leverage cap of 1.0`
* **Proof, a reversal.** `test_s3_a_reversal_opens_the_full_unit_when_the_account_can_carry_it`: a short of
  1,000 USD loses 10 %, then the rule reverses; the opening leg is evaluated while the short is still in the book.
  `AssertionError: the long of the reversal was approved for 799.84 USD of 1000 with reasons ('reduced:leverage_limit',); equity at that close was 1900.35 USD`
* **What it means for recorded H1 results.** Under `config/risk/phase1.yaml` (1,000 USD on 2,000 USD, leverage 1.0)
  the headroom of a reversal is `equity − notional of the position being closed`, both at that close. With `E0` the
  equity before the trade being closed and `p` that trade's result, this is `E0 − 1,000` after a long and
  `E0 − 1,000 + 2p` after a short (a short's notional grows when it loses). So once the account is below its start
  every reversal out of a long opens less than the unit, and a reversal out of a losing short opens less by twice
  that loss, as in the proof (2,000 − 1,000 − 2 × 100 = 800). `leg_following` reverses directly at almost every
  signal, so its position size shrinks as a run loses. The single-symbol `metrics.json` does not count these
  reductions (only the set metrics have `approved_reductions`), so the recorded rows do not show how often it
  happened. Entries from flat are not affected.
* **What a fix would have to decide.** Whether an exit approved at the same close counts as done (it always fills
  unless the bar has no volume or an invalid range, and then the opening order is rejected too), and whether
  openings approved at the same close count against the headroom. That is a rule, not a correction, which is one
  more reason it is the owner's.
* **Bearing on E-71.** The signal-level envelope (100,000 USD of equity) is not touched by either form. The as-is
  per-coin runs are, in the reversal form; the set metrics of those runs count the reductions, so Phase 1 reports
  them.

### S4 — a flatten that does not fill is not asked for again

* **Code.** `cts/risk/engine.py` `_on_close` sets `flatten` only at the close at which a halt, a stop or a daily-loss
  breach begins; both harnesses build the flatten intents only when `actions.flatten_all` is set. The simulator
  rejects every order queued for an open with zero quote volume (`cts/execution/sim.py` `on_bar_open`,
  `zero_volume_bar`), exits included.
* **Against.** `docs/RISK_POLICY.md` §2: the action of the daily-loss limit and of the drawdown halt is "flatten".
  `docs/BACKTEST_PROTOCOL.md` §3 describes how a strategy's own exit is sent again after a zero-volume bar; nothing
  sends a flatten again, because the strategy's target still equals the position.
* **Proof.** `test_s4_a_flatten_rejected_at_a_zero_volume_open_is_asked_for_again`: a long loses 8 % in one day, the
  bar after the breach has no volume.
  `AssertionError: 18 closes after the daily-loss breach the position is still 9.99800039; flatten decisions made: 1`
* **How often.** Rare on a liquid coin, less rare on a thin one or near a delisting. Under a permanent halt
  (`phase1.yaml`) a position left open this way stays open to the end of the run while the engine reports `halted`.

### S1 — an exit above the cap is logged as a partial fill (known)

* **Code.** `cts/execution/sim.py` `on_bar_open`: a reduce-only order's quantity comes from `_reduce_only_quantity`,
  which closes the whole position whatever the cap; the excess is then `requested − cap`.
* **Proof.** `test_s1_an_exit_that_filled_in_full_is_not_logged_as_capacity_limited`.
  `AssertionError: nothing was left unfilled, yet rejected_excess=1, capacity_limited=True, logged as rejected: ['99.90000000000'] USD`
* **Money.** None: the fill is the same. What is wrong is the record: `rejected_excess`, `capacity_limited`,
  `rejected_excess.jsonl` and the OMS status of the order. Whether an exit *should* be capped is a modelling
  question and is not claimed here.
* **Bearing on E-71.** The evaluation will report, per run, how many of its excess records are exits that filled in
  full.

## The class-I entries (fixed)

Each proof is a plain test now and pins the fixed behaviour; the last column is what it showed before the fix.

| # | Proof | The failing output before the fix |
|---|---|---|
| S8 | `test_s8_single_symbol_charges_a_settlement_inside_a_kline_gap` (fixed point: the set harness charges it) | `7 settlements charged on a position that lived through 8; the one at 1704124800005 (inside the gap) is among the charged: False` |
| S12 | `test_s12_single_symbol_set_up_failure_completes_the_row_failed`, `test_s12_symbol_set_set_up_failure_completes_the_row_failed` | `the row of a run that never started its loop says 'running'` |
| S13 | `test_s13_single_symbol_cli_trades_a_coin_of_the_registry_it_was_given` (fixed point: the set path trades the coin) | `buy-and-hold of a listed coin ended with 0 fills and rejections {'unknown_symbol': 48}` |
| — | `test_single_symbol_cli_reports_a_window_past_the_delisting_as_a_bad_input` (fixed point: the set path clips the window) | `SymbolNotListedError: AAAUSDT: requested [2024-01-01T00:00:00.000Z, 2024-01-02T23:59:59.999Z] is outside the listed window …` |
| S18 | `test_s18_an_order_type_the_venue_cannot_honour_is_refused` | `a buy limited to 40000 was approved and filled at 50010.000000` |

S13 is why every per-coin run of E-71 goes through the symbol-set harness (`docs/E71_PROTOCOL.md` section 4.3): the
protocol stated it as a suspicion from reading the code, and the test confirms it.

## S14 — two sentences of the policy against each other (for the owner; corrected on 2026-11-12)

This register first listed S14 as class I. That was a reading of half the policy, and it is corrected here before
any fix was made.

* **Code.** `cts/risk/engine.py` `evaluate`: after an exception on one intent, every later intent of that close is
  answered `risk_engine_exception_this_bar`, a reduce-only exit included.
* **For the behaviour.** `docs/RISK_POLICY.md` §5: "Any exception inside `evaluate` rejects the intent and every
  further intent of that bar (plan D.4)". `tests/test_risk_bypass.py::test_risk_exception_fails_closed` pins it.
* **Against it.** §4 of the same document: reduce-only exits "are never blocked … every uncertainty resolves to *no
  new exposure*, never to *no exit*".
* **Proof of the conflict.** `test_s14_an_exit_is_approved_at_a_close_at_which_another_intent_raised`:
  `the exit of an open position was rejected with ('risk_engine_exception_this_bar',)`. The exit would evaluate
  without touching the line that raised.
* **Why it is the owner's.** Letting exits through after an exception makes the engine refuse less than it does
  today, and which of the two sentences wins is a rule of the risk policy, not a correction. No recorded row shows
  an engine exception, so neither choice moves a recorded number. Nothing is changed.

## Assumptions the documents state, pinned and not counted as defects

* **S5** — the participation cap is 0.1 % of the quote volume of the bar the order fills in. It limits a fill and
  enters no decision (`docs/BACKTEST_PROTOCOL.md` §2).
* **S6** — a fill whose slippage would leave the bar's range is clamped to the range; at a bar that opened at its
  high a buy pays no slippage at all (§2: about 6 % of fills on the validation split).
* **S9** — the engine refuses an entry without any funding rate and has no rule for a rate that is old. Under
  `h3.yaml` the delisting window covers a coin whose funding stops; under `phase1.yaml` nothing does. Stated in no
  document; pinned as it is.
* **S11** — a position open at the last close pays no exit. The evaluation reports the amount beside every run.

Dismissed without a test: **S7** (liquidation is checked at the mark close only; at the 1× leverage cap a
liquidation needs a move near 100 % inside one bar), **S10** (the stale-bar check has nothing to fire on with one
symbol), **S16** (no exchange lot size without `--exchange-step-sizes`: `docs/RISK_POLICY.md` §8, off by default so
that earlier runs reproduce). Noted and not pursued: the analytics annualise with 8,760 periods and map a fill to
its bar by one hour whatever `--interval` says, while the store holds 1 h data only; and the CLI's default risk and
execution files are `phase1.yaml` for a portfolio strategy too.

## The measured effect (added 2026-11-13)

Measured by `scripts/experiments/e71_defect_effects.py` (`cts/research/e71_defect_effects.py`); the numbers are in
`docs/e71/evidence/phase2/` and in sections 14 and 15 of `docs/e71/evidence/tables.md`. Everything is on the train
split, on the per-coin runs of Phase 1 (2020-09-01 to 2023-01-31, and 2020-02-01 for BTCUSDT and ETHUSDT). It says
what these defects did to E-71's own baselines. It does not say what a fix would do to a recorded H1, H3 or H4
number: that needs the recorded run made again on patched code, which is the owner's to ask for.

**From the baselines as they ran** (`baselines.json`, 409 runs, no code changed):

* **S1.** Signal level: 2,023 excess records in 78 of 204 runs, of which 1,268 are entries the participation cap
  really cut and **755 are exits that filled in full** and were logged as cut (191,843 USD of notional logged as
  rejected that was in fact traded). As it stands: 839 records, 585 entries and 254 exits. No money is involved; a
  reader of `rejected_excess` or `capacity_limited` overstates how binding the cap was by about a third.
* **S3.** The engine reduced an opening order for the leverage limit 48 times, all in `bos_choch/leg_following` as
  it stands (14 of its 34 runs), the one strategy that reverses directly. No other strategy and no signal-level run
  has a reduction.
* **S4.** 192 runs record 1,402 flatten requests (a halt, a stop or a daily-loss breach). After none of them was the
  position still open at the next close. The defect did not occur on these coins in this window; it needs a
  zero-volume open right after a breach, and stays a possibility on thinner data.

**From two probes** (a patch each, committed only in a detached scratch checkout and never merged; the patch files
are `s2_probe.patch` and `s3_probe.patch` beside this file; every probe run is paired with the Phase-1 run of the
same entry on the unpatched code):

| Probe | Patch | Runs | Changed | What changed |
|---|---|---:|---:|---|
| S2 (commit `f6b70a7`) | the warm-up bars feed the volatility state of the set harness | 30: `leg_following` and `buy_hold` as they stand, 1×, on the 15 coins | 2 | `buy_hold` on BTCUSDT (net +63.8 % → +62.7 %, drawdown 15.1 % → 15.2 %) and on ETHUSDT (−10.6 % → −10.2 %, first halt 8 hours earlier). In both the warm limit rejected a re-entry for 24 closes in the first week of September 2020. No `leg_following` run changed |
| S3 (commit `3381399`) | the opening leg of a reversal is not charged for the position its own closing leg closes at that close | 15: `leg_following` as it stands, 1× | 3 | BTCUSDT (+18.17 % → +18.16 %), ZECUSDT (−10.2 % → −10.3 %, first halt a day earlier), DASHUSDT (−3.9 % → −3.2 %, 56 → 62 fills, first halt 15 days later). Two more runs lose their one reduction and keep their equity to the cent: the reduced order was cancelled by the halt of the same close |

**Reading.** On these baselines the two defects move a result by about a percentage point of equity at most, in
either direction, and they move when a run halts. They do not change what Phase 1 says about any strategy. They are
still defects of the risk envelope: the volatility limit is absent for the first 31 days of every run, and the
leverage cap shrinks a losing reversal. The S3 patch is one possible rule (an exit approved at the same close counts
as done) and not the only one; the two-symbol form of S3 (two openings at one close) is not patched and not
measured, because no per-coin run can show it.

**One departure from the protocol's wording.** Section 10.2 says a probe runs "under `E71`". The launcher admits a
catalog strategy under its own family's id and no other, so that nothing is relabelled; the probe runs are therefore
filed under `H1`, the id of their twins, with the purpose `e71-probe-…`, in the scratch registry only, and each row
carries the probe commit.

**Note added on 2026-11-13, after the holdout was reported: S3 and H2's calibration record.**
`docs/HYPOTHESIS_H2.md` §12 was left unread until the holdout had been reported (protocol section 1) and was read
then. Two things in it bear on S3 as this register states it.

* **The reversal form was on record before E-71.** §12.4 item 1 ("Reversal legs were resized by the leverage cap in
  H1") found it in H2's calibration of October 2026: at 1,000 USD on 2,000 USD the cap reduced the opening leg of
  153 of the 263 trades of `leg_following` on BTCUSDT (median 853 USD, minimum 179 USD). This register adds the
  failing tests, the two-symbol form, the counts on E-71's baselines and the patch. It did not discover the
  reversal form, and the S3 entry above should be read so.
* **The "Reading" above holds for E-71's baselines and not beyond them.** "About a percentage point of equity at
  most" is small because the permanent halt ends an as-is run before the resizing can add up. H2's calibration had
  no halt, and its four years of `leg_following` on BTCUSDT ended at +69 USD on a 1,000 USD unit. E-71's
  signal-level runs of the same rule, coin and years (100,000 USD of equity, so the cap cannot bind) sum to
  +1,086 USD over the same trades (262 against 263), while `bos_entry_choch_exit`, which E-71's baselines never
  show with a reduced leg, agrees with H2's record within 4 USD (+230 against +233). E-71 did not run the pair
  that would attribute the whole gap to S3. The comparison is `docs/E71_REPORT.md` section 6.7; it was not planned
  in the protocol and decides nothing.

**Note added on 2026-11-16: the owner's decision on S3.** Asked which open entry to take first, the owner chose S3
and, of the three ways laid out (an opt-in rule, leaving it, a fix by default), the first: "رفع انتخابی" ("the opt-in
fix"). Nothing above this note changes: S3 is still what every committed risk file does, and its two proofs in
`tests/test_e71_defects.py` stay `xfail(strict=True)` for that reason.

* **The rule.** A risk file may set `leverage_counts_same_close_orders: true` (`docs/RISK_POLICY.md` §2).
  `max_leverage` is then evaluated on the filled book plus every opening order already approved at that close, less
  a position of the intent's own symbol that a reduce-only order approved at that close closes in full. This is the
  S3 probe's rule for the reversal (an exit approved at the same close counts as done) and, for the two-symbol form
  that the probe left out, the count of what was approved.
* **What it does not do.** It credits a full exit to its own symbol only and credits no partial exit. A book that
  sells one symbol to buy another at one close is therefore decided as before; a symbol being reversed counts twice
  for the other symbols at that close. Both err toward refusing. It does not touch S2, S4, S1 or S14.
* **What was checked.** On built data, `tests/test_e71_same_close_leverage.py`: unset, the engine, the policy
  snapshot, `config.json`, the saved state and the audit line are what they were; set, the two scenarios of the
  proofs come out right through both harnesses, and a reversal whose exit cannot fill does not open either. On real
  bars, the twelve runs of `docs/e71/run_manifest_s3_identity.json` made from a checkout that holds the rule,
  against their originals (`docs/e71/evidence/rerun/s3_identity.json`).
* **What was not done.** No risk file that sets the key is committed and no run was made with the key set on real
  bars: the size of the rule's effect on a run without a halt is still the unplanned comparison of the note above,
  not a measurement. Measuring it needs a new risk file and runs that are in no committed manifest, which is the
  owner's to ask for.

**Note added on 2026-11-16: the effect of the rule, measured.** The owner asked for it ("بله، اندازه بگیر", "yes,
measure it"). The note above was true when written; since then one risk file sets the key, the measuring twin
`config/risk/e71_signal_level_same_close.yaml`, and 40 runs were made with and without it at 1,000 USD on 2,000 USD
under a risk file without a halt (`docs/e71/addendum_6_s3_effect.md`; `docs/e71/evidence/s3_effect/`; the report's
section 13).

* **Planned, 36 runs, 2020-09-01 → 2023-01-31, the nine voting coins.** The control, `bos_entry_choch_exit`, is
  identical off and on, on all nine coins, as fixed beforehand. For `leg_following` the pooled paired Sharpe
  difference on − off is +0.04 [−0.19, +0.30]: it cannot be told from zero. Per coin the rule is worth between
  −238 USD and +575 USD on the 1,000 USD unit. Where the account stays near or above its start the rule removes
  every reduction and the run equals the 100,000 USD run to the dollar; where the account loses, reductions remain,
  because that is the cap itself.
* **Post hoc, 4 runs, from 2020-02-01, BTCUSDT and ETHUSDT** (added after the first reading and marked so). On
  BTCUSDT S3 is the difference between −158 USD and +671 USD over three years, with 169 opening legs reduced; on
  ETHUSDT it is nothing. So the comparison with H2's calibration record in the note of 2026-11-13 pointed the right
  way for the three years these runs cover.
* **What it means for S3.** Its effect depends on the path: nothing while an account is at or above its start, large
  when a winning stretch follows an early loss, and negative when the losses go on. It is not small in general and
  it is not one-sided. What it did to a recorded number is still unknown: that needs the recorded run made again.

**Note added on 2026-11-17: the owner's decision on S4.** Shown three ways (an opt-in rule, leaving it, a fix by
default), the owner chose the first: "رفع انتخابی" ("the opt-in fix"). Nothing in the S4 entry above changes: it is
still what every risk file a recorded run reads does, and its proof in `tests/test_e71_defects.py` stays
`xfail(strict=True)` for that reason.

* **The rule.** A risk file may set `flatten_until_flat: true` (`docs/RISK_POLICY.md` §2). While a halt, a stop or
  the day's daily-loss breach holds and a position is open, the engine reports the flatten as outstanding at every
  close, and the harness sends one more reduce-only exit for each open position that has no order waiting. It only
  ever adds exits.
* **Why not by default.** A fix by default changes a run only if a flatten was left unfilled in it. For E-71's runs
  that is known not to have happened (below). For the recorded runs on validation data it cannot be shown from
  here, and a number that might move is not moved.
* **Whether it happened.** Not in any run of E-71. Per coin: 1,402 flatten requests in 192 runs, none left a
  position open (`docs/e71/evidence/phase2/baselines.json`). On the whole universe, which that file does not cover:
  53 runs, 10 of which record a risk flatten, 6,994 flatten decisions, none left a position open
  (`docs/e71/evidence/phase2/s4_books.json`, by the `books` command of `cts/research/e71_defect_effects.py`).
* **What was checked.** On built data, `tests/test_e71_flatten_until_flat.py`: unset, the engine never reports an
  outstanding flatten and both harnesses leave the position open as the proof records; set, the proof's scenario
  ends flat one bar after the second ask, through both harnesses; an exit still queued behind a gap in a symbol's
  bars is not doubled, and that run is the same with the key and without it. On real bars, the twelve runs of
  `docs/e71/run_manifest_s4_identity.json` made from a checkout that holds the rule are identical to their
  originals, and the two committed rows they repeat are reproduced (`docs/e71/evidence/rerun/s4_identity.json`).
* **What was not done.** No risk file sets the key and no run on real bars used it: there is no case in E-71's runs
  for it to act on, so its effect is shown on built bars only. S1, S2 and S14 are untouched.

**Note added on 2026-11-17: the owner's decision on S2.** Shown three ways (an opt-in rule, leaving it, a fix by
default), the owner chose the first: "رفع انتخابی" ("the opt-in fix"). Nothing in the S2 entry above changes: it is
still what every risk file a recorded run reads does, and its proof in `tests/test_e71_defects.py` stays
`xfail(strict=True)` for that reason.

* **The rule.** A risk file may set `volatility_state_from_warmup: true` (`docs/RISK_POLICY.md` §2). Both harnesses
  then hand every warm-up close to `RiskEngine.observe_warmup`, which updates the volatility state and nothing
  else: no day, no peak, no breach, no audit line. With a warm-up of at least 744 bars the limit is warm at the
  first in-window close. It is the probe's patch (`s2_probe.patch`) as a rule, in both harnesses instead of one.
* **Why not by default.** Unlike S4, this one is known to move real runs. The probe, which warmed the limit in the
  symbol-set harness, changed 2 of 30 runs as the system stands (`buy_hold` on BTCUSDT, +63.8 % → +62.7 %, and on
  ETHUSDT, −10.6 % → −10.2 %, with its first halt 8 hours earlier) and refused 48 more entries (148 against 100),
  all in the first week of September 2020 (`docs/e71/evidence/phase2/probe_s2.json`). A recorded run changes
  wherever the limit would have acted in its first 744 in-window bars, and that cannot be ruled out for the runs on
  validation data.
* **What was checked.** On built data, `tests/test_e71_volatility_warmup.py`: unset, neither harness hands the
  engine a warm-up bar, the engine refuses one, and the proof's entry is approved as the proof records; set, 743
  bars leave the limit cold and the 744th warms it, nothing but the volatility state moves, the proof's entry is
  refused `abnormal_volatility` through the single-symbol harness and a one-coin set's first entry likewise through
  the other; on calm bars the run decides the same with the key and without it. On real bars, the twelve runs of
  `docs/e71/run_manifest_s2_identity.json` made from a checkout that holds the rule are identical to their
  originals, and the two committed rows they repeat are reproduced (`docs/e71/evidence/rerun/s2_identity.json`).
* **What was not done.** No risk file sets the key and no run on real bars used it. The measured effect is the
  probe's, made with the patch and not with the key; that the two agree on real bars (the same 30 runs with the
  key, held against the probe's) was offered to the owner and not asked for. S1 and S14 are untouched.

**Note added on 2026-11-18: the owner's decision on S14.** Shown three ways (an opt-in rule, leaving it, a fix by
default), the owner chose the first: "رفع انتخابی" ("the opt-in fix"). Nothing in the S14 entry above changes: it is
still what every risk file a recorded run reads does, and its proof in `tests/test_e71_defects.py` stays
`xfail(strict=True)` for that reason.

* **The rule.** A risk file may set `exits_decided_after_exception: true` (`docs/RISK_POLICY.md` §2). A reduce-only
  intent that arrives after an exception of its close is then evaluated as any exit is (§4 of that document):
  approved when it reduces a position on the right side, cut to that position, rejected with its own exception when
  its own evaluation raises. An intent that opens or increases exposure is answered
  `risk_engine_exception_this_bar` as before. It only ever adds exits, keeps no state and changes neither harness.
* **Why not by default.** Which of §4 and §5 wins is a rule of the policy, and a change by default makes the engine
  approve what it rejects today. It would change a run only if an exit followed an exception at one close. For
  E-71's runs and for 265 of the 275 committed rows that is known not to have happened (below). For the other 10 it
  cannot be shown from the committed files, and a number that might move is not moved.
* **Whether it happened.** Nowhere it can be read (`docs/e71/evidence/phase2/s14_exceptions.json`, by the
  `exceptions` command of `cts/research/e71_defect_effects.py`). An exception is a rejected decision whose first
  reason begins `exception:`, and every intent then answered unevaluated has the reason
  `risk_engine_exception_this_bar`; a run's metrics count its rejected decisions by that first reason. In the 1,672
  runs of E-71: 5,211,119 risk decisions, 4,607,455 rejected, under 15 reasons that sum to that figure, none of them
  either of the two. Every trial the launcher started has a completed run, and every entry of the eleven manifests
  is accounted for (1,627 completed, 12 conditional entries that did not run; 45 more runs are the two probes'). Of the
  275 committed trial rows, 265 carry their run's rejection counts and none shows an exception. Ten carry none and
  are silent: the eight historical probes of H1, whose rows hold a short summary, and two H3 rows of runs that were
  killed and have no result.
* **Where it can bite.** At a close both harnesses decide the engine's flatten or volatility cut first, then (the
  symbol-set harness) the delisting-window closes, then the strategy's intents, and a portfolio source sends every
  exit before every opening. So an exit stands behind an exception only when an earlier exit of that close raised
  or, for per-symbol rules on a set of coins, when an earlier coin's intent did. The worst case is a flatten: as the
  default stands the exits of the coins after the one that raised are rejected with it, and nothing asks again (S4).
  On built bars (a two-coin daily-loss flatten whose first exit cannot be evaluated): as it stands both coins stay
  open through the breach; with this key the second coin is flat at the next open; with `flatten_until_flat` alone
  both are flat one bar later; with both keys each is flat as early as it can be.
* **What was checked.** On built data, `tests/test_e71_exits_after_exception.py`: unset and with the key set to
  false the exit of the proof is rejected, as the proof records; set, it is approved, an opening on either side is
  still refused and one order is minted; an exit that raises is rejected with its own exception; a reduce-only
  intent with no position or on the wrong side is rejected for that; the saved state has the keys it had; a run in
  which nothing raises decides the same with the key and without it, through both harnesses. On real bars, the
  twelve runs of `docs/e71/run_manifest_s14_identity.json` made from a checkout that holds the rule are identical to
  their originals, and the two committed rows they repeat are reproduced
  (`docs/e71/evidence/rerun/s14_identity.json`).
* **A correction.** When S14 was laid out for the owner on 2026-11-18, the session said that 57 of the 275
  committed rows carry no rejection reasons (8 of H1, 48 decision rows of H3 and 1 of H4), and gave that as a reason
  against a fix by default. The count read a row's `metrics` field only; the decision rows carry their metrics as
  `metrics_json`. The count is 10, as above, so the figure was wrong by 47 rows in the direction of the session's
  own recommendation. The owner's choice was made on the wrong figure. The corrected one was put to the owner the
  same day, in the session's messages and in section 17 of the report; whether it changes the choice is the owner's
  to say, and until then the rule stands as chosen.
* **What was not done.** No risk file sets the key and no run on real bars used it: no run has a case for it to act
  on, so its effect is shown on built bars only. The ten silent rows were not looked into further: the artifacts of
  runs on validation data are not read here. S1 is untouched.

**Added later on 2026-11-18: the owner's answer on the corrected count.** The note above left one thing open: the
owner had chosen on the wrong figure. Shown the right one (10 silent rows, not 57; a fix by default known not to move
265 of the 275 rows) and asked whether the opt-in rule should stay, with a fix by default as the other answer, the
owner said: "بماند" ("let it stay"). The rule stands as chosen, now on the right figure. Nothing else changes.

**Note added on 2026-11-18: the owner's decision on S1.** Shown three ways (leaving it and stating it where a reader
looks, an opt-in key of the execution file, a fix by default), the owner chose the first: "نگه دار" ("keep it"). The
S1 entry above stands and its proof in `tests/test_e71_defects.py` stays `xfail(strict=True)`: the behaviour is known
and kept.

* **What is kept.** A reduce-only exit fills in full whatever the participation cap, and is logged as if the part
  above the cap had been rejected: a record in `rejected_excess.jsonl`, one more in `rejected_excess`, the flag
  `capacity_limited`, an order that ends partially filled and cancelled. The fill is the same either way.
* **Why.** No money is involved. The right split is already read from a run's own files
  (`cts.analytics.evaluation.excess_breakdown`: a record whose order's fill is reduce-only is an exit that filled in
  full). And a fix by default would change the capacity counters of recorded rows on a rerun (below).
* **The counts** (`docs/e71/evidence/phase2/s1_capacity.json`, by the `capacity` command of
  `cts/research/e71_defect_effects.py`, which reads committed files only). In the Phase-1 runs of E-71, the exits
  that filled in full are 254 of 839 excess records per coin as the system stands (30 %), 755 of 2,023 per coin at
  signal level (37 %) and 859 of 2,869 on the 19 books as they stand (30 %); the first two are the figures of "The
  measured effect" above, the third had not been counted. Of the 275 committed trial rows, 265 carry the flag and
  195 of those are `capacity_limited`, with 50,715 excess records between them; 33 of the 195 are rows of
  validation-reading runs (32 decision rows of H3 and the decision row of H4). A row holds the count and nothing by
  which an exit could be told from an entry, so how many of the 50,715 are exits is not known.
* **How large the exemption itself is.** The notional those exit records report as rejected was traded above the
  cap: 1.1 % of what the 19 books traded (4.7 % in the run where the share is largest), 2.1 % per coin as the system
  stands and 1.2 % per coin at signal level. That is the simulator filling exits beyond its own liquidity limit.
  Whether an exit should be capped is a modelling question whose answer would move money; it was named to the owner
  and is not proposed.
* **What changed.** Text and tests only. `docs/BACKTEST_PROTOCOL.md` §2 now says, beside the row that describes the
  cap, that an exit is the exception and how its records are told apart; §13 records the decision.
  `tests/test_e71_exit_excess_decision.py` pins the kept behaviour on the proof's scenario, the reading that tells
  the records apart, and the counts above against the evidence.
* **What was not done.** No key, no change to the simulator, no run. The records of the recorded rows were not
  split: that needs the artifacts of the recorded runs, which for 33 flagged rows are of runs on validation data.

**State on 2026-11-18: every entry of this register is decided.** S8, S12, S13, the delisting traceback and S18
were fixed on 2026-11-12. S3, S4, S2 and S14 are opt-in keys of the risk file, unset in every risk file a recorded
run reads, so each is still open by default and its proof still fails as expected. S1 is kept. The six proofs
decorated `xfail(strict=True)` are the same six.

**Added on 2026-11-18: the probe commits are tagged.** The two probe commits of "The measured effect", `f6b70a7`
(S2) and `3381399` (S3), are on no branch. On the owner's word («بساز», "make them") they carry the local tags
`e71-probe-s2` and `e71-probe-s3`. The tags are in the local repository only and are not pushed; the patches beside
this file remain the committed record of both probes.

**Added later on 2026-11-18: the tags are pushed.** On the owner's word («انجام بده این دو کار رو هم», "do these two
things too") `e71-probe-s2` (at `f6b70a7`) and `e71-probe-s3` (at `3381399`) were pushed to `origin`, so a clone now
has both probe commits. Each tag was made again on the same commit before the push, because its message said it was
not pushed. The note above is of its time (`docs/E71_REPORT.md`, section 25).
