# E-71 Phase 2: the defect register

**State on 2026-11-12, later the same day: the five class-I entries are fixed; the class-II entries and S14 are
proven and unchanged, and their effect is not measured yet.** Every entry below was found by reading the code and
was proven by a test of the correct behaviour that failed on the code of `c61f549`
(`tests/test_e71_defects.py`). No market data was read for any of it. The fixes waited for the 409 per-coin
baselines of Phase 1, which ran on the unfixed code (`docs/E71_PROTOCOL.md` sections 9.2 and 10.2). Six proofs are
still decorated `xfail(strict=True)` (`pytest --runxfail tests/test_e71_defects.py` shows them fail): S1, S2, S3
(two), S4 and S14.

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
