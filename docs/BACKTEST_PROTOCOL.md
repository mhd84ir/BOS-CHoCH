# Backtest protocol — Phase 1 (Stages 0–4)

Status: **Stage 4 version** (plan task E-22). This document describes the simulation rules, the
trial accounting, the statistics and the acceptance procedure **as implemented** in `cts/`
through the Gate C decision. Walk-forward, purged CV/CPCV, PBO over selections and the
test-split opening belong to Stage 5 and are only referenced here. The pre-registered quantities
(hypotheses, parameters, costs, thresholds, trial budget) live in the frozen
`docs/HYPOTHESIS.md`; deviations from its letter are dated in `docs/HYPOTHESIS_ERRATA.md`.

Related: `docs/RISK_POLICY.md` (limits in force during every run), `docs/DATA_NOTES.md` (data
provenance and quality), `docs/PINE_PARITY.md` (structure engine), `docs/decisions/gate_c.md`
(the Gate C decision).

## 1. Event order inside one bar (plan D.3, G.1)

For every decision bar *t* the harness (`cts/backtest/harness.py`) runs, in this order:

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

Warm-up bars before the window (default 8,760 = 365 days at 1 h, clamped to the symbol's
listing) feed the structure engine, the regime detector, the strategy and the risk engine's
volatility state; they never trade and are absent from the equity and per-bar logs.

## 2. Simulation rules (plan G.1) as implemented

| Aspect | Rule as implemented |
|---|---|
| Decision time | close of bar *t* (`close_time_ms`) |
| Market order fill | open of bar *t+1*: buy `open × (1 + s)`, sell `open × (1 − s)`, `s` = 2 bp × cost multiplier. **Fill-within-range invariant:** the price must lie in bar *t+1*'s `[low, high]`; when the slippage alone would push it past the bar's extreme (the bar opened at its high or low; measured on the validation split: 663 buy-side and 710 sell-side bars of 11,664, ≈ 6 %), the price is clamped to that extreme, the fill is flagged `slippage_clamped` and counted (`slippage_clamped_fills`). Any other out-of-range fill is `SimulationError`. A fill bar flagged `invalid_ohlc` rejects the order |
| Limit / stop orders | not in Phase 1 (E-26) |
| Fees | taker 0.04 % × cost multiplier on every fill, quantised to 1e-8 USD; maker 0.02 % unused; liquidation fills pay the provisional liquidation fee instead |
| Slippage cost | recorded per fill as `slippage_usd = |fill price − bar open| × quantity` so that the zero-cost (gross) equity curve can be rebuilt without a second run (§5) |
| Funding | at every settlement instant in the funding dataset, for the position open at that instant: `payment = signed_notional × rate` (long pays when the rate is positive), notional at the mark price **known at the settlement instant** (the close of the most recent mark bar that ended at or before it, at most one interval old), falling back to the previous kline close with `quality_flag = mark_missing` (`docs/HYPOTHESIS_ERRATA.md` E1). No pro-rating. The cost multiplier never scales funding |
| Leverage and margin | 1× by construction (risk engine); the liquidation check runs every bar anyway: equity at the bar's mark close at or below `maintenance_margin_rate × gross notional` liquidates every position at the mark with `liquidation_fee_rate`; equity at or below zero is `BankruptError` and fails the trial |
| Partial fills | an order fills in full when its notional is at most `participation_cap` (0.1 %) of the fill bar's quote volume; above the cap it fills up to the cap and the excess is rejected and logged (`rejected_excess.jsonl`); the trial is flagged `capacity_limited` |
| Quantities | rounded **down** to `quantity_step` (1e-8); a quantity that rounds to zero rejects the order. A reduce-only order never flips the position |
| Concurrent positions | one net position per symbol; the allocator opens only from flat, exits with reduce-only intents, and sends a reversal as close-then-open (two fills at the same open, in that order) |
| Restrictions | bars flagged non-`ok` cannot open new exposure (risk engine); symbols outside their listed window are untradeable; zero-volume fill bars: §3 |
| Cash flows | fees and funding reduce cash immediately; realized PnL on reducing fills; compounding is a config flag, off in Phase 1 (unit notional 1,000 USD on 2,000 USD of capital) |
| Identity | `equity − initial = realized + unrealized − fees − funding` asserted within 1e-9 on every bar |
| Risk limits | the Phase 1 set of `config/risk/phase1.yaml` is in force in every registered run (HYPOTHESIS.md §7); the daily-loss flatten and the 15 % drawdown halt are part of the evaluated system, never worked around |

## 3. Zero-volume fill bars

When the bar after a decision has zero quote volume (flag `zero_volume`; one such bar exists in
the validation split, 2024-10-28 20:00 UTC), the participation cap is zero and **every order
queued for that open is rejected** with reason `zero_volume_bar`, reduce-only exits included.
The allocator compares the strategy's target with the position at every close, so at the close
of the zero-volume bar it re-emits the same intent; the risk engine lets a reduce-only exit
through regardless of the bar's flag (an opening intent waits for the next `ok` bar), and the
retried order fills at the following open. `tests/test_harness.py::test_exit_refused_on_zero_volume_bar_is_retried`
proves the sequence.

## 4. Capacity ceiling implied by the participation cap

On the validation split the hourly quote volume of BTCUSDT has a median of 5.1e8 USD and a 1st
percentile of 1.0e8 USD, so the 0.1 % cap allows about 5.1e5 USD per order in a typical hour
and about 1.0e5 USD in the thinnest hours. With the 1,000 USD unit notional the cap never binds
(`capacity_limited` is false in every Stage 3 and Stage 4 run); the unit could grow by two
orders of magnitude before the thinnest validation hours start to clip orders. This is the
Phase 1 next-bar-open model only; impact beyond the 2 bp allowance is not modelled (plan L-18,
E-26).

## 5. Trials and the registry (plan E-18; HYPOTHESIS.md §9)

Every backtest is a **trial**. The harness registers it in `state/trials.db` (SQLite, WAL)
**before** the first bar is processed and completes the row afterwards (status, error, the
run-level metrics; the E-19 statistics are added by the experiment runner). The row carries
`trial_id`, `created_utc`, `hypothesis_id`, `strategy`, `variant`, `params_json`, `config_hash`
(strategy YAML), `risk_config_hash`, `execution_config_hash`, `data_manifest_hash` (SHA-256 over
the silver files read), `git_sha` (`-dirty` when the tree had uncommitted changes), `symbol`,
`interval`, `split`, `reads_validation`, the window, `warmup_bars`, `cost_multiplier`, `purpose`
and notes. `artifacts/runs/<trial_id>/trial.json` mirrors the row; the registry is the record.

Counting rule: a trial whose window intersects the validation split increments the count of its
hypothesis family **whatever its purpose or status** (a crashed run read the data too), with no
exclusions. When the family's pre-registered ceiling (150 for H1, read from HYPOTHESIS.md §8.1) is
reached, the registry refuses the next validation-reading trial; continuing requires a new
pre-registration. The deflated Sharpe ratio does **not** use the family's own count: its `N` is
`count_all()`, the number of validation-reading trials of **every** family (rule R1, §6), so that
opening a new family never lowers the multiple-testing penalty.

The registry is bootstrapped with `config/preregistration.json` (the SHA-256 of the frozen
hypothesis document, verified against the file on every import), with
`config/historical_trials.json`: the eight runs that read validation data before the registry
existed (purpose `probe`), recorded from their `trial.json` files so that the count is complete
from the first run that ever read validation data, and with every `config/registered_trials_*.json`:
the rows of finished campaigns, restored because a registry file lives in a worktree and dies with
it. `config/registered_trials_h1.json` holds the 37 validation-reading H1 trials (the eight probes
plus the 29 Stage 4 campaign runs, every field as exported to
`docs/decisions/gate_c_evidence/registry_export.json`, metrics and `notes.window_utc` included); a
fresh registry therefore starts at 37 and the import is idempotent (task E-36). Automated tests
exercise the harness on fixture data (including one committed month of validation data) against
throwaway registries under `tmp`; they evaluate no configuration and record no number that could
inform a selection, so they are not trials. The CLI default registry is `state/trials.db`;
`--registry` overrides it.

Trial ids of the Stage 4 campaign are deterministic (`s4-<label>`), so re-running the campaign
reuses completed trials instead of spending new ones; a crashed trial keeps its row and the
retry gets a new id (`-r2`, …).

**Test-split lock (plan E-10; E-38).** The loader and the harness refuse any window that
intersects the test split unless `unlock_test` is set and the governing family's hypothesis
document exists; `check_test_unlock(unlock_test, hypothesis_path, record_path=…)` takes that
family's document and pre-registration record (defaults: H1's), and with `require_hash=True`
(Stage 5) the document's SHA-256 must equal the recorded one. The test split is opened **once,
program-wide** (HYPOTHESIS.md §6): the first unlock that passes writes
`config/test_split_opened.json` with the family, the document and record hashes, the commit, the
UTC time and the opening token (the trial id, declared by the harness for every read of the
opening run), and while that marker exists every further unlock attempt by any family is refused.
The marker is committed with the opening; it has never been written.

## 6. Statistics (plan G.5; HYPOTHESIS.md §8 preamble) as implemented in E-19

* **Returns.** Hourly simple returns of the equity curve, `r_t = E_t / E_{t−1} − 1` with
  `E_0 = initial equity`, annualised with 8,760 periods. "Sharpe" is the naive annualised Sharpe
  (mean / sample standard deviation × √8760, zero excess rate); a constant curve has Sharpe 0.
* **Lo (2002) Sharpe.** `sharpe_per_period × η(q)`, `η(q) = q / √(q + 2 Σ (q − k) ρ_k)`, with the
  autocorrelations truncated at 168 lags (7 days) and at `n / 10` lags; on short samples the
  denominator can turn non-positive and the adjustment is reported as undefined (`nan`), never
  silently replaced.
* **Gross (zero-cost) Sharpe.** Fees and the recorded slippage are added back to the realised
  equity path (funding stays). This keeps the fill path of the 1× run; at 0× the risk limits
  would have triggered at slightly different instants, so it is an add-back, not a re-run.
* **Trades.** The closed-trade definition of HYPOTHESIS.md §1.3, reconstructed from the fill
  log in log order (a reversal's two same-instant fills keep their order): a trade opens when the
  position leaves zero and closes when it returns to zero; a fill that crosses zero closes one
  trade and opens the next. Per-trade PnL = price PnL − fees − funding settled while the trade
  was open (a settlement at instant *T* belongs to the trade with `open < T ≤ close`, because a
  settlement at a bar open is charged before that bar's fills). Profit factor, win rate, average
  win/loss, expectancy (USD and as a fraction of entry notional), bars held.
* **Other metrics.** Sortino (downside deviation = RMS of negative returns), Calmar on the
  geometric annualised return, max drawdown (the initial equity counts as the first peak),
  turnover (traded notional / initial equity, also per year), exposure and capital utilisation,
  worst hour / worst UTC day, 1 % VaR and ES of hourly returns, fees / slippage / funding as
  shares of the gross price PnL, the share of in-position settlements at which the position
  pays funding.
* **Bootstrap.** Politis–Romano stationary bootstrap (`arch`) with the Politis–White automatic
  block length. The selected block is logged with every interval and is **at least 2 × the
  settlement interval in bars** (16 at 1 h); every interval is also computed with fixed 24- and
  168-bar blocks, and the widest of the three is reported when the automatic interval is more
  than 20 % narrower than the 168-bar one. Percentile intervals, 2,000 replications, seed
  recorded (20261017 in the Stage 4 campaign). Return-level by default; trade-level optional.
  The Sharpe-difference interval versus a baseline resamples both series on the same indices.
  The max-drawdown distribution resamples hourly PnL in USD (additive under the fixed unit) and
  reports its 95th percentile as a fraction of the 2,000 USD capital (T9).
* **Deflated Sharpe ratio** (Bailey & López de Prado), with the program's two deflation rules:
  * **R1 — the count never resets.** `N` = `count_all()`, the number of validation-reading trials in
    the registry **across all hypothesis families**, with no exclusions, at the moment the gate is
    evaluated (37 before any family after H1 runs). Opening a new family never lowers the penalty.
  * **R2 — the variance comes from comparable trials.** `V` = the sample variance of the annualised
    naive Sharpes of the validation-reading trials, across families, whose `notes.window_utc` equals
    the family's **full decision window** (for H1 the validation split of `config/splits.json`),
    converted to hourly units (`/ 8760`). Trials on shorter windows count in `N` but not in `V`: a
    one-month Sharpe has a sampling standard error about 3.5 times that of a 16-month one and would
    measure window length, not the dispersion of what was tried. When fewer than two full-window
    trials exist, `V` falls back to all validation-reading trials with a recorded Sharpe.
  * Skewness and non-excess kurtosis of the hourly returns; `p = 1 − DSR`; threshold 0.05 when `N`
    is ≤ 100, 0.01 above (T2). The minimum backtest length (years → hours) uses the same `N` and the
    observed annual Sharpe (T11); it is infinite for a non-positive Sharpe. The gate inputs and the
    gate report record `n_trials_scope`, `variance_scope` and the trial ids behind `V`.
  * **History.** The H1 Gate C evaluation (`docs/decisions/gate_c.md`) used the earlier rule — the
    family's own count and all 37 Sharpes, the eight one-month probes included; it is not recomputed
    here (its §3 already records the sensitivity with the 30 full-window Sharpes: p = 0.83 / 0.80,
    T2 failing either way). R1 and R2 apply from the next family on.
* **Stratification.** From the per-bar log: by the direction of the position held at the bar's
  close, by the regime label **in force at the previous close** (causal; the first bar uses its
  own label), by symbol and by strategy; stratum PnLs sum to the total PnL (asserted). T8 uses
  the regime strata with `UNKNOWN` excluded; with the E-12a stub every bar is `UNKNOWN`, so T8
  and E5 are *not evaluable* until E-12b exists.
* **Cost sensitivity.** Separate registered runs at 0.5×, 1×, 2× and 3×; rule T5 on their
  Sharpes.
* **Tear sheet.** `cts/analytics/tearsheet.py`: markdown and PNG per run (equity net and gross,
  drawdown, return histogram, ACF to 168 lags; tables by direction and regime, by symbol and
  strategy when more than one exists; the cost table and the DSR when supplied).

## 7. Kill experiments and the acceptance gate (plan J, E-20, E-21)

`scripts/experiments/run_e1_to_e7.py` executes the campaign on the validation split in the
order E0 → base runs → E1–E5 → (E6, T10 run) → E7 per variant, writing
`artifacts/experiments/E*.json`, `gate_inputs_<variant>.json`, `runs.json`, `summary.md`,
`registry_export.json` and tear sheets. The planned base campaign is 29 trials: E0 (buy-and-hold
sanity, `purpose = sanity`), H1a and H1b at 1× (`research`), the five baselines at 1×
(`baseline`), and 0.5×/2×/3× re-runs of those seven (`cost_sensitivity`, 21). The 27-point grid
of a variant (`plateau`, E6) and its inverted-signal run (`inverted_signal`, T10) are spent only
when the variant passed E1–E5, because each is a registered trial; a variant that is already
killed does not consume them. E0 must pass before anything else is believed.

Kill criteria are the frozen ones of HYPOTHESIS.md §8 (where plan J states a looser kill level
than the acceptance threshold, both are recorded and both hold). Two implementation readings
are fixed here: in E3 "structurally on the paying side" means net funding paid > 0 **and** the
position pays at ≥ 50 % of the settlements it is held through; in E6 the "5×5 neighbourhood" of
the primary configuration on a 3×3×3 grid is the whole grid, so the plateau score is the mean
over the 27 Sharpes divided by their maximum and a cliff is an adjacent-point drop larger than
30 % of that maximum.

`scripts/acceptance_gate.py` reads the thresholds from HYPOTHESIS.md §8.1 and refuses to run if
they differ from its own constants (`cts/validation/gate.py`; `tests/test_gate.py` asserts the
equality), refuses to run if any run directory under `artifacts/runs/` lacks a registry row,
evaluates T1–T11 per variant (T3 not applicable on the pre-registered-defaults path; T12/T13
deferred to Gate D and the single test-split opening), prints PASS/FAIL with every failing or
unevaluated criterion and writes `artifacts/gate_report.json`. A criterion without an input is
`not_evaluated` and blocks a PASS. Gate C = E0–E7 all passed and PASS for the primary
configuration of at least one variant; the written decision is `docs/decisions/gate_c.md`.

## 8. Reproducibility (plan G.7)

`uv.lock` pins every dependency. Every run writes `artifacts/runs/<trial_id>/` with
`config.json` (strategy, risk and execution configuration with their hashes), `equity.csv`,
`per_bar.csv` (with the bar close), `fills.jsonl` (with slippage), `decisions.jsonl`,
`structure_events.jsonl`, `funding.jsonl`, `rejected_excess.jsonl`, `liquidations.jsonl`,
`metrics.json`, `audit.jsonl` and the per-run approval and OMS databases; the result files are
deterministic (two runs on the same inputs are byte-identical, `tests/test_determinism.py`), the
trial record carries the wall-clock timestamps. All randomness is confined to the post-hoc
statistics and its seed is recorded with every interval. A `replay` command that re-runs a
trial from its stored configuration and asserts identical output is Stage 5 work.
