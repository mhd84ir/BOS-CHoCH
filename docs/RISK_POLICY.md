# Risk policy — Phase 1 as implemented (Stages 3–4)

Status: **Stage 4 version** (plan task E-22). Everything below describes the code in `cts/risk/`
as it stands through the Gate C decision; the limit values themselves are the provisional H.3
values frozen for family H1 in `docs/HYPOTHESIS.md` §7 and loaded from `config/risk/phase1.yaml`
(hashed into every trial as `risk_config_hash`). Calibration (plan H.4), paper/live fail-safe
behaviour, the kill switch and audit retention are Stage 5 work (E-27, E-29, E-30) and are only
pointed to here (§6).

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
| `drawdown_halt_pct` from the rolling peak | 15.0 % | every bar | flatten; `HALTED` for the rest of the run (no operator in a backtest) |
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

## 3. Reduce-only exits are never blocked

A `reduce_only` intent is approved as soon as it reduces an existing position on the correct
side; it is capped at that position's notional valued at the decision close. It deliberately
bypasses `min_order_notional_usd` and every limit in the table above, including the daily-loss
and drawdown halts, the volatility block, stale bars, flagged bars and the delisting window
(plan H.5: every uncertainty resolves to *no new exposure*, never to *no exit*; a winning position
could otherwise never be closed under `max_order_notional_usd`). The exchange's own minimum
notional for a closing order is a venue constraint that the ccxt adapter enforces from E-28 on
(it queries `exchangeInfo`); the simulator rounds quantities down to `quantity_step` and rejects
a fill whose quantity rounds to zero.

## 4. Fail-closed behaviour in a backtest

* Any exception inside `evaluate` rejects the intent and every further intent of that bar
  (plan D.4); the exception text goes into the decision's reasons and the audit line.
* A daily-loss breach and a drawdown halt both ask the harness to flatten; the harness turns that
  into reduce-only intents that go back through `evaluate` and are recorded with source
  `risk_flatten`. Position cuts while the volatility limit is active use source `risk_reduce`.
* Every `evaluate` call and every risk action is one JSONL line in the run's `audit.jsonl`
  (intent, decision, reasons, limit snapshot, portfolio state, session id, git SHA); the file is
  only ever opened for appending.

## 5. State

`RiskEngine.state_dict()` / `load_state()` carry the UTC day, start-of-day equity, rolling peak,
loss streak, breach flags, halt reason, the per-symbol close window and realized-volatility
history, the volatility flags and the nonce sequence; a state saved under another policy hash is
refused. Persisting it every bar is E-29 (`state/risk.db`).

## 6. What the Stage 4 experiments showed about the limits (docs/decisions/gate_c.md)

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
