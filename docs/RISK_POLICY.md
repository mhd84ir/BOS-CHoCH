# Risk policy — Phase 1 as implemented (Stages 3–4)

Status: **Stage 4 version** (plan task E-22). Everything below describes the code in `cts/risk/`
as it stands through the Gate C decision; the limit values themselves are the provisional H.3
values frozen for family H1 in `docs/HYPOTHESIS.md` §7 and loaded from `config/risk/phase1.yaml`
(hashed into every trial as `risk_config_hash`). Calibration (plan H.4), paper/live fail-safe
behaviour, the kill switch and audit retention are Stage 5 work (E-27, E-29, E-30) and are only
pointed to here (§7). Section 3 (added 2026-10-18, task E-33) describes the optional halt-with-resume
keys; they are unset for H1 and leave `config/risk/phase1.yaml` and its hash untouched.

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

## 5. Fail-closed behaviour in a backtest

* Any exception inside `evaluate` rejects the intent and every further intent of that bar
  (plan D.4); the exception text goes into the decision's reasons and the audit line.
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
