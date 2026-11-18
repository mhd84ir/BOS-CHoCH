# Risk policy — Phase 1 as implemented (Stages 3–4)

Status: **Stage 4 version** (plan task E-22). Everything below describes the code in `cts/risk/`
as it stands through the Gate C decision; the limit values themselves are the provisional H.3
values frozen for family H1 in `docs/HYPOTHESIS.md` §7 and loaded from `config/risk/phase1.yaml`
(hashed into every trial as `risk_config_hash`). Calibration (plan H.4), paper/live fail-safe
behaviour, the kill switch and audit retention are Stage 5 work (E-27, E-29, E-30) and are only
pointed to here (§7). Section 3 (added 2026-10-18, task E-33) describes the optional halt-with-resume
keys; they are unset for H1 and leave `config/risk/phase1.yaml` and its hash untouched. Section 8 (added
2026-10-25, task E-45) describes the eight optional Phase-2 keys of family H3's envelope
(`config/risk/h3.yaml`, `docs/HYPOTHESIS_H3.md` §7); they too are unset for H1.

## 1. Position in the architecture

`cts/risk` is the only package that can turn an `OrderIntent` into an `ApprovedOrder`
(`RiskEngine.evaluate`, plan H.1). Every mint writes a single-use nonce to the persisted
`ApprovalLedger` (SQLite), the OMS consumes it exactly once, and the adapters accept only orders
the OMS consumed. Strategies and the allocator cannot import `cts.risk.engine`, `cts.execution`
or `ccxt` (`tests/test_import_boundaries.py`).

## 2. Limits in force (plan H.3, Phase 1)

| Limit (config key) | Value | Applies to | Behaviour on breach |
|---|---:|---|---|
| `max_position_notional_usd` | 5,000 | opening / increasing | reduce to the remaining headroom; reject if zero |
| `max_order_notional_usd` | 1,000 | opening / increasing | reject |
| `min_order_notional_usd` | 100 | opening / increasing | reject |
| `max_leverage` (gross notional / equity) | 1.0 | opening / increasing | reduce to the headroom; reject if zero or below the minimum |
| `leverage_counts_same_close_orders` (optional boolean; unset in every risk file a recorded run reads) | — | opening / increasing | when `true`, `max_leverage` is evaluated on the book as the orders already approved at the same close will leave it (below) |
| `flatten_until_flat` (optional boolean; unset in every risk file a recorded run reads) | — | a flatten | when `true`, a flatten that did not fill is asked for again at every close at which its breach still holds (below) |
| `volatility_state_from_warmup` (optional boolean; unset in every risk file a recorded run reads) | — | the abnormal-volatility limit | when `true`, the warm-up bars feed the limit's state, so it is warm at the first in-window close (below) |
| `exits_decided_after_exception` (optional boolean; unset in every risk file a recorded run reads) | — | a reduce-only exit after an engine exception | when `true`, an exit that arrives after an exception of the same close is decided by §4 instead of being rejected with every other intent of that close (below) |
| `max_daily_loss_pct` of start-of-day equity | 3.0 % | every bar | flatten; no new exposure until the next UTC day |
| `drawdown_halt_pct` from the reference peak (§3) | 15.0 % | every bar | flatten; `HALTED` for the rest of the run when no cooldown is set (phase1.yaml; no operator in a backtest), otherwise until the cooldown ends (§3) |
| `drawdown_halt_cooldown_hours` (optional; unset in phase1.yaml) | — | a halt | resume at the first bar close ≥ halt close + cooldown, reference peak reset to the equity at that close (§3) |
| `drawdown_stop_pct` from the all-time peak (optional; unset in phase1.yaml) | — | every bar | flatten; `STOPPED` for the rest of a backtest, no resume (§3) |
| `max_funding_rate_abs` (last settled rate) | 0.003 | opening same-direction exposure | reject |
| `max_realized_vol_multiple` (24-bar realized vol ÷ baseline) | 3.0 | every bar | position cap halved, no new exposure; cleared after two consecutive bars below 2.0× |
| `stale_bar_intervals` | 2 | opening / increasing | reject when the decision bar is older than two intervals |
| symbol registry window (E-09b) | — | opening / increasing | reject before listing and after delisting |
| bar `quality_flag != ok` (plan D.4) | — | opening / increasing | reject |
| missing mark price or missing last funding rate (plan H.5) | — | opening / increasing | reject |

The abnormal-volatility baseline is **causal** in Phase 1: the trailing mean of the 24-bar
realized-volatility series over the previous 720 bars (the plan's "validation-period mean"
would be a look-ahead inside the validation run). A calibrated constant can be supplied through
`RiskPolicy.realized_vol_baseline` once H.4 has run (E-27). The limit is inactive until the
baseline window is full; the audit line records `vol_limit_warm`.

**`max_leverage` and the orders of one close (optional key, E-71; the owner's decision of 2026-11-16).**
An approved order fills at the next open, so the book the cap is checked against does not yet hold
what was approved earlier at the same close. As every committed risk file stands, two openings at
one close can therefore pass the cap together, and the opening leg of a reversal is reduced by the
position its own closing leg is about to close (defect S3 of `docs/e71/defects/README.md`; the
reversal form was first recorded in `docs/HYPOTHESIS_H2.md` §12.4). A fix by default would move
recorded numbers, so the rule is a key that a risk file sets for itself:
`leverage_counts_same_close_orders: true` evaluates the cap on the filled book **plus every opening
order already approved at that close, less a position of the intent's own symbol that a reduce-only
order approved at that close closes in full**. Three things about it are deliberate. A full exit is
credited to its own symbol only, so the rule never approves more for one symbol because another is
being sold; a symbol that is being reversed then counts twice for the other symbols at that close,
which errs toward refusing. A partial exit is not credited. And if the exit cannot fill (a bar
without volume) the opening order queued for the same open is rejected with it, so the credit never
leaves the book above the cap. The key is unset in every risk file a recorded run reads: their
hashes, their `config.json`, their audit lines and every recorded result are unchanged, and a file
that sets it is a new file with its own hash (`tests/test_e71_same_close_leverage.py`). One file
sets it: `config/risk/e71_signal_level_same_close.yaml`, the measuring twin of
`config/risk/e71_signal_level.yaml`, which exists to measure what the rule does
(`docs/e71/addendum_6_s3_effect.md`) and is not an envelope for any decision.

**A flatten that lasts until the book is flat (optional key, E-71; the owner's decision of 2026-11-17).**
The daily-loss limit, the drawdown halt and the stop ask for a flatten once, at the close at which
the breach begins. The exit fills at the next open; when that bar has no volume the venue rejects
every order queued for it (`docs/BACKTEST_PROTOCOL.md` §3), and as every risk file a recorded run
reads stands, nothing asks again: the position stays open while the engine reports the halt (defect
S4 of `docs/e71/defects/README.md`). `flatten_until_flat: true` makes the claim last: **at every
later close at which the breach still holds and a position is open, the engine reports the flatten
as outstanding, and the harness sends a reduce-only exit for each open position that has no order
waiting.** An exit that is still queued behind a gap in a symbol's bars is not doubled. The claim
ends when the breach does (the next UTC day for the daily-loss limit, the end of the cooldown for a
halt that resumes) and never for a permanent halt or a stop. The rule only ever adds exits. The key
is unset in every risk file a recorded run reads, so nothing recorded moved
(`tests/test_e71_flatten_until_flat.py`). No file sets it yet: the case did not occur in a run of
E-71, so there was nothing to measure with it.

**The abnormal-volatility limit and the warm-up (optional key, E-71; the owner's decision of
2026-11-17).** The limit needs 24 bars of returns and 720 values of their volatility: 744 bars. As
every risk file a recorded run reads stands, the harnesses give the engine in-window bars only, so
in the first 744 in-window bars of a run (31 days at 1h) the limit cannot act, whatever the warm-up
held (defect S2 of `docs/e71/defects/README.md`). `volatility_state_from_warmup: true` hands every
warm-up close to the engine's volatility state, **and to nothing else of the engine**: before the
window begins no UTC day rolls, no equity peak moves, no breach is checked and no audit line is
written. The limit is then warm at the first in-window close when the warm-up is at least 744 bars
long; a shorter warm-up leaves it cold for the remainder. The key is unset in every risk file a
recorded run reads, so nothing recorded moved (`tests/test_e71_volatility_warmup.py`). Unlike the
flatten rule above, this one does move real runs: the probe of the defect register changed 2 of 30.
No file sets it yet.

**An exit after an engine exception (optional key, E-71; the owner's decision of 2026-11-18).** §5
says an exception inside `evaluate` rejects the intent and every further intent of that bar, and §4
says a reduce-only exit is never blocked. As every risk file a recorded run reads stands, §5 wins:
after an exception on one intent, every later intent of that close is answered
`risk_engine_exception_this_bar`, for every symbol of the close, an exit included, although an exit
returns before any exposure limit is read (defect S14 of `docs/e71/defects/README.md`).
`exits_decided_after_exception: true` lets §4 decide the exits of such a close: **a reduce-only
intent that arrives after the exception is evaluated as any exit is**, approved when it reduces a
position on the right side, cut to that position, and rejected with its own exception when its own
evaluation raises. An intent that opens or increases exposure is rejected as before, so the rule
only ever adds exits. It keeps no state and changes neither harness. The key is unset in every risk
file a recorded run reads, so nothing recorded moved (`tests/test_e71_exits_after_exception.py`).
No run of E-71 records an engine exception, and no committed trial row that carries its rejection
counts does (`docs/e71/evidence/phase2/s14_exceptions.json`), so the rule has no measured effect:
what it changes is shown on built bars only. No file sets it yet.

## 3. Drawdown halt with resume and the permanent stop (optional keys, task E-33)

Two optional keys of the risk YAML change what a drawdown halt means. Neither is set in
`config/risk/phase1.yaml`, so family H1 keeps the permanent halt of §2 and the file's hash is
unchanged (`tests/test_risk_resumable_halt.py` pins it to the `risk_config_hash` of every H1 trial).
A family that wants the semantics below sets both keys in its own hashed risk file; the loader
refuses a cooldown below one hour and a stop level at or below the halt level.

* **Reference peak.** The halt is measured from the running maximum of equity since the run start
  *or since the last resume*. Without a cooldown this is the rolling peak of §2 and nothing changes.
* **`drawdown_halt_cooldown_hours` (int ≥ 1).** On a halt the engine flattens (reduce-only intents
  through `evaluate`, source `risk_flatten`), enters `HALTED`, rejects every opening or increasing
  intent with reason `halted:drawdown_halt:<dd>` and records `halt_until = halt bar close + cooldown`.
  At the first bar close at or after `halt_until` the state returns to active and the reference peak
  is reset to the equity at that close (without the reset the engine would re-halt at once). Nothing
  else is reset: the daily-loss state, the volatility block, the loss streak and the all-time peak
  continue. The strategy's target at that close may open a position at the next bar open under the
  normal rules; a second halt needs a fresh drawdown of `drawdown_halt_pct` from the new reference
  peak.
* **`drawdown_stop_pct` (> `drawdown_halt_pct`).** A drawdown of this size from the **all-time
  peak** of the run (never reset) flattens and puts the engine in `STOPPED`: every opening intent is
  rejected with `stopped:drawdown_stop:<dd>` and there is no resume in a backtest, whatever the
  cooldown. When one bar close crosses both levels the stop wins and no halt is counted.
* **Reduce-only exits pass in every state** (§4).
* **Backtest only.** The automatic resume exists because a backtest has no operator. In paper/live
  a halt requests operator confirmation with the automatic backstop and a resume follows operator
  review (plan H.5, K.3); the stop is operator-only there. Every resume writes an audit line
  (`reasons` contains `drawdown_halt_resumed`; the record carries `resume` with the previous and the
  new reference peak, `halt_until_ms` and the note that the resume is automatic only in a backtest);
  halts and stops write the usual `risk_action` line with the reason.
* **Observability.** `RiskEngine.halt_until_ms`, `stopped`, `stop_reason`, `halts`, `resumes` and
  `all_time_peak_equity`; `RiskActions.stopped` / `resumed`; the run metrics `stopped`, `halts` and
  `resumes` next to `halted`; `config.json` lists the two keys only when the YAML sets them, so a
  Phase 1 run's configuration record is unchanged.

## 4. Reduce-only exits are never blocked

A `reduce_only` intent is approved as soon as it reduces an existing position on the correct
side; it is capped at that position's notional valued at the decision close. It deliberately
bypasses `min_order_notional_usd` and every limit in the table above, including the daily-loss
and drawdown halts, the stop, the volatility block, stale bars, flagged bars and the delisting window
(plan H.5: every uncertainty resolves to *no new exposure*, never to *no exit*; a winning position
could otherwise never be closed under `max_order_notional_usd`). The exchange's own minimum
notional for a closing order is a venue constraint that the ccxt adapter enforces from E-28 on
(it queries `exchangeInfo`); the simulator rounds quantities down to `quantity_step` and rejects
a fill whose quantity rounds to zero.

One case stands against this section's title, and E-71 left it as it is by default: an exit that
arrives after an exception of the same close is rejected with every other intent of that close
(§5). A risk file that sets `exits_decided_after_exception: true` has such an exit decided by this
section instead (§2).

## 5. Fail-closed behaviour in a backtest

* Any exception inside `evaluate` rejects the intent and every further intent of that bar
  (plan D.4); the exception text goes into the decision's reasons and the audit line. "Every
  further intent" includes a reduce-only exit, whatever §4 says, unless the risk file sets
  `exits_decided_after_exception: true` (§2, task E-71): then an exit of that close is decided by
  §4, and an intent that opens or increases exposure is still rejected.
* An opening or increasing intent whose order type is not `market` is rejected `order_type_not_executed`
  (task E-71): nothing after the engine executes another type, and a limit order would otherwise fill at the
  market price beyond its limit. A reduce-only intent is decided by §4 whatever its type, and is executed as
  the market order the simulator makes of it.
* A daily-loss breach and a drawdown halt both ask the harness to flatten; the harness turns that
  into reduce-only intents that go back through `evaluate` and are recorded with source
  `risk_flatten`. Position cuts while the volatility limit is active use source `risk_reduce`.
* Every `evaluate` call and every risk action is one JSONL line in the run's `audit.jsonl`
  (intent, decision, reasons, limit snapshot, portfolio state, session id, git SHA); the file is
  only ever opened for appending.

## 6. State

`RiskEngine.state_dict()` / `load_state()` carry the UTC day, start-of-day equity, reference peak,
all-time peak, `halt_until`, loss streak, breach flags, halt and stop reasons, the halt and resume
counts, the per-symbol close window and realized-volatility
history, the volatility flags and the nonce sequence; a state saved under another policy hash is
refused. Persisting it every bar is E-29 (`state/risk.db`).

## 7. What the Stage 4 experiments showed about the limits (docs/decisions/gate_c.md)

The limits are **part of the evaluated system** (HYPOTHESIS.md §7): every registered run of the
Stage 4 campaign ran with them in force and nothing was worked around. Two of them dominated the
validation split (2024-02-01 → 2025-05-31):

* `drawdown_halt_pct` 15 % of the rolling equity peak, on 2,000 USD of capital with a fixed
  1,000 USD unit, equals a 30 % adverse move of the position. BTCUSDT fell about 27 % from its
  March 2024 high into early August 2024, so **every non-flat run was halted**: buy-and-hold
  on 2024-07-05, Donchian 20/55 on 2024-07-06, TSM 12-1 on 2024-05-01, H1a on 2024-07-13, H1b on
  2024-08-14; each then stayed flat for 60–81 % of the window (a backtest has no operator to
  resume). Validation results are therefore results of *rule + limits*, and a limit calibrated
  for a 1,000 USD unit on 2,000 USD of capital is a question for E-27, not something to loosen
  for H1 (plan G.6).
* `max_daily_loss_pct` 3 % of start-of-day equity flattened positions 2–7 times per run with
  re-entry the next UTC day; buy-and-hold's six "closed trades" on the split are those flattens.
* `max_realized_vol_multiple` 3.0 blocked new exposure on 29 bars per run (the same bars for
  every strategy, as the causal baseline is a function of the data only) and `stale_bar_intervals`,
  the funding-rate cap, the symbol window and the quality-flag rule never rejected anything.

Plan H.4 (calibration from the accepted strategy's unconstrained equity curve, registered as
`purpose = calibration`) is unlocked only by a Gate C PASS; Gate C failed for H1, so no limit has
been recalibrated and `config/risk/phase1.yaml` is unchanged.

## 8. Phase 2 — the H3 envelope (task E-45; `config/risk/h3.yaml`; `docs/HYPOTHESIS_H3.md` §7)

Eight optional keys of the risk YAML (`cts/config/loader.py` `PHASE2_RISK_LIMIT_KEYS`) add the limits of
`docs/HYPOTHESIS_H3.md` §7.2–§7.6. A limit exists only while its key is set; `config/risk/phase1.yaml` sets
none, so family H1's engine, allocator, loop, hash and audit lines behave exactly as before (the audit
snapshot lists the keys as `null`). The values below are the pre-registered ones of the draft (hashed into
every H3 trial through `h3.yaml`, which a test holds equal to the document's §8.1 block); the three `beta_*`
keys and the two `delisting_*` keys must be set together. Every action of a limit is recorded, never silent.

| Limit (key, value in `h3.yaml`) | Applied by | Behaviour | Recorded |
|---|---|---|---|
| per-asset cap as a fraction of current equity — `per_asset_fraction_of_equity 0.15` (§7.2) | risk engine (`position_cap_usd`) | the cap in force is `min(max_position_notional_usd, fraction × equity)`, halved while the symbol's volatility limit is active; an opening intent above the headroom is **reduced** (`reduced:position_limit`), one with no headroom rejected (`position_limit`) | the decision's reasons; `metrics.approved_reductions.position_limit`; the audit snapshot's `position_cap_usd` |
| net-drift cap — `net_drift_fraction_of_equity_max 0.10` (§7.3) | weights allocator (`WeightsAllocator._net_drift_trim`), hedged books only | after the plan: `\|post-exit net − target net\| ≤ fraction × equity`, the post-exit net being the net the book carries once the plan's reduce-only intents have filled and before any opening intent (which the engine may refuse); on a breach the heavier leg's smallest post-exit positions are closed in full, smallest first, replacing their planned intents, until the bound holds; a position whose full close would overshoot past the bound on the other side (post-exit exposure > \|drift\| + cap) is cut by exactly the excess \|drift\| − cap instead (floored at the symbol's exchange minimum), which restores the bound and ends the trim — a trim is applied only while it reduces \|drift\|, never cascading through the leg; nothing is opened | `allocations.jsonl` `net_drift` (target, current and post-exit net, cap, drift before/after, `trims`), `metrics.allocation.net_drift_trims` / `net_drift_breaches` / `net_drift_fraction_max` |
| correlated-exposure factor — `btc_equivalent_exposure_fraction_max 0.10`, `beta_lookback_decisions 30`, `beta_min_pairs 20` (§7.4) | weights allocator (`BetaEstimator`, `_beta_scale`), hedged books only | `βᵢ` = OLS slope of symbol *i*'s return between consecutive decision closes on `BTCUSDT`'s over the trailing 30 pairs (a pair only when both closed at both decisions; `β = 1` below 20 pairs or on a flat reference: fail closed); `\|Σ wᵢ βᵢ\| × gross ≤ fraction × equity` with `gross` the **σ-targeted gross target of §3** (equity × gross fraction × the volatility factor — the exposure the book carries after the volatility sizing, not equity × gross fraction), else that gross target is scaled down to `cap / \|Σ wᵢ βᵢ\|` and the weights are unchanged | `allocations.jsonl` `beta_exposure` (`sum_w_beta`, BTC-equivalent, cap, `scaled`, betas, pairs, fail-closed names; present for every strategy), `metrics.allocation.beta_scale_downs` / `beta_breaches` / `sum_w_beta_abs_max` / `btc_equivalent_fraction_max` |
| liquidity cap per order — `liquidity_cap_fraction_of_median_daily_volume 0.005` (§7.5) | risk engine, from `MarketState.median_daily_quote_volume_usd` (the harness computes the universe measure of §1.1 as of `d − 1`) | an opening or increasing intent above `fraction × measure` is **reduced** (`reduced:liquidity_cap`), never refused while within the cap; no measure → `liquidity_measure_unknown`, a zero measure → `liquidity_cap_zero` (fail closed); reduce-only exits are exempt (§4) | the decision's reasons; `metrics.approved_reductions.liquidity_cap`; the audit line's `market.median_daily_quote_volume_usd` |
| delisting window — `delisting_missing_settlement_intervals 2`, `delisting_zero_volume_bars 24`, with `stale_bar_intervals 2` (§7.6) | harness (`cts/risk/delisting.py` `DelistingWindowMonitor`, loop step 4b) and risk engine (`MarketState.delisting_window`) | a symbol enters at the first close at which its last known settlement is older than 2 × its declared interval, or its last 24 bars have zero quote volume, or its last bar is older than 2 intervals; inside: opening intents rejected `delisting_window:<trigger>`, the strategy's universe excludes the name, the allocator plans nothing for it, its queued orders are cancelled at the entry and a held position is closed by a reduce-only market intent at the next available open at the normal slippage (source `delisting_window`); the window ends when all three clear | `delisting_windows.jsonl` (every entry and exit with its triggers, the position, the cancelled orders), audit lines `kind: delisting_window`, `metrics.delisting_window_*` (entries, exits, triggers, asks, filled closes, symbols) |

**Why these places.** The engine is the only minter of orders, so a per-order rule that needs only the intent,
the book and the symbol's market state (the per-asset fraction, the liquidity cap, the window gate) is its;
the two limits measured against the *targets* of a decision (the net-drift cap, the BTC-equivalent exposure)
live in the weights allocator, which alone knows them, and the allocator never sees the engine or the venue
(`tests/test_import_boundaries.py`); the window's observations (settlements, bars, volumes known at a close)
are the data layer's, so the harness feeds a pure monitor and hands the engine the trigger. Nothing here
bypasses the engine: every reduce-only trim or window close is an intent that goes through `evaluate`.

*(2026-11-06.)* The values above are no longer a draft's: `docs/HYPOTHESIS_H3.md` was frozen on 2026-10-28 (E-48) and
`docs/HYPOTHESIS_H4.md` (frozen 2026-11-04, E-53) carries `config/risk/h3.yaml` over unchanged (its §7); H4's three
strategies `rank_momentum`, `rank_momentum_buffered` and `naive_momentum` declare `hedged_book = True`.

**The exemption of the passive long baselines** (`docs/HYPOTHESIS_H3.md` §5) is a declaration of the strategy
class — `PortfolioStrategy.hedged_book`, `True` for `rank_carry`, `rank_carry_buffered` and `naive_carry`,
`False` for `market_ew`, `market_vol_targeted`, `btc_buy_hold` and `flat` — never a name list; a strategy
that declares nothing is treated as hedged (fail closed: the limits apply). It exempts a book from §7.3 and
§7.4 only; every other limit applies to every run. The exempt strategies' records still carry the
measurements (`applies: false`).

**Halt, resume, stop and the daily-loss rule on the portfolio** (§7.1) are E-33's semantics of §3 on the
set loop's single `on_close` per close: a halt flattens every position through `risk_flatten` intents at
the next opens, the cooldown rejects every opening intent (`halted:`) and passes reduce-only ones, the
resume resets the reference peak to the equity at that close and the strategy's next daily decision
re-enters through the allocator, the stop is permanent, and the daily-loss flatten blocks new exposure
until the next UTC day (`tests/test_phase2_halt_portfolio.py`).

**Cross-margin maintenance aggregation** (`cts/execution/sim.py` `check_liquidation`): the set harness
marks every symbol of a close first and then runs one check over the whole USDT account — the maintenance
margin is `Σ maintenance_margin_rate × |quantity| × mark` over every open position (the mark close of the
symbols that closed, the latest known mark of the others) and is compared with the equity at those marks;
a breach liquidates every position at its mark with the penalty fee. With one position the rule is the
Phase-1 per-symbol check to the digit; the single-symbol harness still runs that check inside
`on_bar_close`. The event keeps every symbol's inputs (`legs`).

**Exchange step sizes.** The simulator rounds fill quantities down to the symbol's `LOT_SIZE.stepSize`
(`config/symbol_universe.csv` `step_size`) when the CLI is run with `--exchange-step-sizes`; symbols without an
exchangeInfo row (49 rows of the universe file, 18 of the 237-symbol union) keep the execution config's
`quantity_step`. `config.json` records the per-symbol steps and the default. The CLI flag is off by default so that
earlier runs reproduce; **decision-window H3 runs pass it** (the freeze decision B6 of `docs/decisions/h3_freeze.md`,
2026-10-28, recorded in `docs/HYPOTHESIS_H3.md` §8.1 `h3.execution_flags`): the campaign runner
`scripts/experiments/run_h3_campaign.py` turns it on by default for a validation-reading window from that key and
leaves it off on the burn-in (`docs/BACKTEST_PROTOCOL.md` §10.7).

**State.** The allocator's `state_dict` carries the beta estimator (previous closes, the pair windows), the
trim and scale-down counts and the declaration; the monitor's carries the open windows with their triggers
and entry instants; both refuse a state saved under other parameters. `RiskPolicy.snapshot()` and the
policy hash carry the eight keys; the trial's `risk_config_hash` is the YAML's.

**Measured on the burn-in** (the E-45 pre-flight, `docs/HYPOTHESIS_H3.md` §12.3's successor paragraph,
`docs/HYPOTHESIS_H3_calibration/preflight_e45.txt`): the complete `h3.yaml` reproduces the `h3_dev.yaml`
reference runs of the two primary configurations except where a §7.3–§7.6 limit acted, and every such
action is counted there.
