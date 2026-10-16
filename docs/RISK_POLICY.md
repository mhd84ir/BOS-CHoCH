# Risk policy — Phase 1 as implemented (Stage 3)

Status: **Stage 3 interim version.** Plan task E-22 completes this document (calibration procedure,
fail-safe behaviour in paper/live, audit retention). Everything below describes the code in
`cts/risk/` as it stands; the limit values themselves are the provisional H.3 values frozen for
family H1 in `docs/HYPOTHESIS.md` §7 and loaded from `config/risk/phase1.yaml`.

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
