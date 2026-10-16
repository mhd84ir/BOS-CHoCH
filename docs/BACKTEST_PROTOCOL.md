# Backtest protocol — Phase 1 simulation rules as implemented (Stage 3)

Status: **Stage 3 interim version.** Plan task E-22 completes this document (walk-forward,
purging and the statistics of G.4–G.5 belong to Stages 4–5). Everything below describes the code
in `cts/execution/sim.py`, `cts/execution/book.py` and `cts/backtest/harness.py` as it stands,
against the rules of plan G.1; the cost values are the pre-registered ones of
`docs/HYPOTHESIS.md` §1, loaded from `config/execution/phase1.yaml` and hashed into every trial.

## 1. Event order inside one bar (plan D.3, G.1)

For every decision bar *t* the harness runs, in this order:

1. Settlements whose nominal instant is the **open** of bar *t* (the data carries millisecond
   jitter) are applied to the position carried into the bar, **before** the bar's fills.
2. The orders decided at the close of *t−1* fill at the open of bar *t* (never earlier).
3. Settlements later inside bar *t* (none in the BTCUSDT data, which settles on the hour) are
   applied to the post-fill position.
4. The book is marked at the kline close; the liquidation check runs against the bar's mark
   close; the PnL identity and the venue/book reconciliation are asserted.
5. The structure signal, the regime label, the risk engine's per-bar update, the strategy's
   target, the allocator's intents, the risk decisions and the OMS submissions happen at the
   close of *t*; the resulting orders wait for the open of *t+1*.

## 2. Rules (plan G.1) and how each is implemented

| Aspect | Rule as implemented |
|---|---|
| Decision time | close of bar *t* (`close_time_ms`) |
| Market order fill | open of bar *t+1*: buy `open × (1 + s)`, sell `open × (1 − s)`, `s` = 2 bp × cost multiplier. **Fill-within-range invariant:** the price must lie in bar *t+1*'s `[low, high]`; when the slippage alone would push it past the bar's extreme (the bar opened at its high or low; measured on the validation split: 663 buy-side and 710 sell-side bars of 11,664, ≈ 6 %), the price is clamped to that extreme, the fill is flagged `slippage_clamped` and counted (`slippage_clamped_fills`). Any other out-of-range fill is `SimulationError`. A fill bar flagged `invalid_ohlc` rejects the order instead of filling it |
| Limit / stop orders | not in Phase 1 (E-26) |
| Fees | taker 0.04 % × cost multiplier on every fill, quantised to 1e-8 USD; maker 0.02 % unused; liquidation fills pay the provisional liquidation fee instead |
| Funding | at every settlement instant in the funding dataset, for the position open at that instant: `payment = signed_notional × rate` (long pays when the rate is positive), notional at the mark price **known at the settlement instant** (the close of the most recent mark bar that ended at or before it, at most one interval old), falling back to the previous kline close with `quality_flag = mark_missing` (see `docs/HYPOTHESIS_ERRATA.md` E1). No pro-rating. The cost multiplier never scales funding |
| Leverage and margin | 1× by construction (risk engine); the liquidation check runs every bar anyway: equity at the bar's mark close at or below `maintenance_margin_rate × gross notional` liquidates every position at the mark with `liquidation_fee_rate`; equity at or below zero is `BankruptError` and fails the trial |
| Partial fills | an order fills in full when its notional is at most `participation_cap` (0.1 %) of the fill bar's quote volume; above the cap it fills up to the cap and the excess is rejected and logged (`rejected_excess.jsonl`, both amounts recorded); the trial is flagged `capacity_limited` |
| Quantities | rounded **down** to `quantity_step` (1e-8); a quantity that rounds to zero rejects the order. A reduce-only order never flips the position: a request sized to the whole position at the decision close closes it exactly; a smaller one closes that part |
| Concurrent positions | one net position per symbol; the allocator opens only from flat, exits with reduce-only intents, and sends a reversal as close-then-open |
| Restrictions | bars flagged non-`ok` cannot open new exposure (risk engine); symbols outside their listed window are untradeable; **zero-volume fill bars: see §3** |
| Cash flows | fees and funding reduce cash immediately; realized PnL on reducing fills; compounding is a config flag, off in Phase 1 |
| Identity | `equity − initial = realized + unrealized − fees − funding` asserted within 1e-9 on every bar |

## 3. Zero-volume fill bars

When the bar after a decision has zero quote volume (flag `zero_volume`; one such bar exists in
the validation split, 2024-10-28 20:00 UTC), the participation cap is zero and **every order
queued for that open is rejected** with reason `zero_volume_bar`, reduce-only exits included: no
trade printed in that hour, so no fill is assumed. Nothing is lost: the allocator compares the
strategy's target with the position at every close, so at the close of the zero-volume bar it
re-emits the same intent; the risk engine lets a reduce-only exit through regardless of the
bar's flag (an opening intent waits for the next `ok` bar), and the retried order fills at the
following open. The rejected order stays in the OMS log as `REJECTED`, and the retry is a new
approval with its own nonce. `tests/test_harness.py::test_exit_refused_on_zero_volume_bar_is_retried`
proves the sequence.

## 4. Capacity ceiling implied by the participation cap (plan E-22 item)

On the validation split the hourly quote volume of BTCUSDT has a median of 5.1e8 USD and a 1st
percentile of 1.0e8 USD, so the 0.1 % cap allows about 5.1e5 USD per order in a typical hour
and about 1.0e5 USD in the thinnest hours. With the 1,000 USD unit notional the cap never binds
(`capacity_limited` is false in every Stage 3 run); the unit could grow by two orders of
magnitude before the thinnest validation hours start to clip orders. This is the Phase 1
next-bar-open model only; impact beyond the 2 bp allowance is not modelled (plan L-18, E-26).

## 5. Reproducibility (plan G.7)

Every run writes `artifacts/runs/<trial_id>/` with the configuration and its hashes, the equity
curve, the per-bar log, fills, decisions, structure events, funding events, metrics and the risk
audit trail; the result files are deterministic (two runs on the same inputs are byte-identical,
`tests/test_determinism.py`). The trial record (`trial.json`) is written before the run and
completed after it; it moves into the SQLite registry with E-18.
