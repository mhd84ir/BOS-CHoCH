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

## 9. Symbol sets (task E-43; `docs/decisions/next_family_proposal.md` §6)

Status: **E-43 version** (2026-10-22). Family H3 trades a cross-section of USDT perpetuals, so the
harness runs a *symbol set* through one portfolio book: `cts/backtest/portfolio.py`
(`PortfolioRunSpec`, `PortfolioBacktest`, `run_set_from_store`), its data layer
`cts/backtest/dataset.py` (`MarketDataSet`) and the CLI (`python -m cts.backtest --symbol A
--symbol B …` or `--symbols-file config/universe_screen.json`). Everything of §1–§8 stays in
force; this section records only what a set adds. One `--symbol` still runs the single-symbol
harness of §1, unchanged byte for byte.

### 9.1 Data of a set

* **Registry rows.** `config/symbol_registry.csv` keeps its hand-checked rows (`BTCUSDT`,
  `ETHUSDT`). Every other symbol of a set gets its listed window at run time from
  `config/symbol_universe.csv` (`cts/data/universe_registry.py`): `listed_from` is the
  `exchangeInfo` onboard date when the snapshot has the symbol, else the first instant of the
  earliest month with any Vision file; `delisted_after` is `None` for an `active` row and the last
  instant of the last **funding** month for an `ended` one (kline files are not a delisting
  marker: Vision publishes zero-volume placeholder bars for months after a delisting,
  `docs/DATA_NOTES.md` §8, §10); the contract multiplier follows the `1000…` / `1M…` naming
  (informational: the accounting is `price × quantity` in USDT); rename history stays empty
  (renames are visible only as klines stopping while funding continues, DATA_NOTES §10). The
  committed rows win, unknown symbols and settled histories are refused, nothing is written back
  to the registry file, and the audit lines of a run list only the symbols of that run's registry.
* **Listing-span clipping.** Each symbol's request is `[max(start − warm-up, listed_from),
  min(end, delisted_after)]`, read through the same `SilverStore` (registry guard and the test-split
  lock of §5 per symbol, `tests/test_dataset.py`). A symbol listed after the window start or
  delisted before its end simply has fewer bars; a symbol without a bar inside the window stays in
  the set (it counts in the hash and the quality summary) but has no market data and is never
  traded.
* **Placeholder tails.** For a symbol the registry marks as ended, the loaded bar stream is cut
  after its **last bar with positive volume**; the dropped count is recorded. Active symbols are
  not cut (an untraded hour of a thin name is a market with no trades).
* **Hashes.** The per-symbol hash is the single-symbol `data_manifest_hash` over
  `[start − warm-up, end]` (months without a file contribute nothing, so clamping changes nothing);
  the set hash is `data_set_manifest_hash` over them (E-42 item 4, keyed by symbol). It covers every
  silver month file of klines, mark klines and funding in that span for every symbol of the set —
  placeholder months included, since they are files a run could read — not the rows kept.
  `trial.json` carries both (`data_manifest_hash` = the set hash; `notes.per_symbol_data_manifest_hash`).
* **Quality summary** (`data_quality.json`): per symbol the listed window, the clipped request, bars
  loaded and in window, flag counts, missing bars inside the stream and the longest gap, bars
  without a mark bar, settlements and the observed funding intervals in hours (1/2/4/8 h episodes,
  DATA_NOTES §9), placeholder bars dropped, months of the span without a silver file per dataset,
  and whether the symbol starts after the window start or ends before the set's last close.

### 9.2 Event order at one close of the set

One loop over the **union of the bar close times** of the set, aligned on `close_time_ms`
(`MarketDataSet.iter_closes`). At every close *t*:

1. For every symbol with a bar closing at *t*, in sorted symbol order: the settlements due since
   the symbol's previous processed bar — those whose nominal instant is this bar's open and any that
   fell inside a gap of this symbol's bars — applied to the position carried into the bar, **before**
   its fills, at the mark known at the settlement instant (§2 "Funding", ERRATA E1; a settlement
   older than one interval after the last mark bar falls back to the last kline close flagged
   `mark_missing`); then the fills of that symbol's orders decided at earlier closes, at this bar's
   open, within its range and its own participation cap; then settlements later inside the bar;
   then the book is marked at the kline close and the liquidation check runs for that symbol at its
   mark close against the account's equity (the maintenance margin of that symbol's position only,
   as in §2; cross-margin aggregation is E-45).
2. The PnL identity across symbols and the venue/book reconciliation are asserted once.
3. **Forced closes** (§9.3).
4. The risk engine's per-close update **once** on the portfolio equity (`RiskEngine.on_close`:
   UTC-day roll, reference and all-time peaks, daily-loss and drawdown checks, then the realized-
   volatility state of every symbol that closed; a halved cap per symbol whose limit is active), then
   its flatten (every open position, each through its own symbol's market state) or reduce intents.
5. The decision source sees the `CloseView` (the bars that closed, each symbol's structure signal and
   regime label, every position, the equity, the latest bar of every symbol, the ended symbols) and
   answers per symbol; one risk decision per intent in sorted symbol order (the per-symbol limits,
   and the leverage limit on the portfolio's gross notional, as in `docs/RISK_POLICY.md`); the OMS
   queues every approved order for its symbol's next bar.
6. One per-bar row per symbol that closed (its position, the portfolio equity, its close) and one
   equity point for the portfolio.

A symbol without a bar at *t* (gap, not yet listed, delisted) is skipped for that close with its
position carried and marked at its latest mark; the stale-bar rule of the risk engine refuses new
exposure in it while its last bar is older than `stale_bar_intervals`, reduce-only exits pass.
Warm-up closes feed the structure engines, the regime detectors, the strategies and the risk
engine's volatility state, trade nothing and are absent from the logs.

The decision source of this stage is `PerSymbolStrategies`: one single-symbol strategy instance
per symbol (any of the catalog, e.g. `buy_hold` or `bos_choch` on every symbol) through the Phase-1
allocator, one net position per symbol. `cts/strategies/portfolio.py` fixes the seam for E-44:
`PortfolioStrategy.on_close(view) → {symbol: target weight}`; the allocator that turns weights into
intents (reduce-only first), volatility targeting, the rank buffer and minimum-notional handling do
not exist yet.

### 9.3 The forced-close rule (delisting, rename, trailing hole)

A symbol whose **last loaded bar closes before the set's last close** has its data end inside the
run. At that close, after its own bar is processed and before the risk engine runs, the venue
closes any open position of the symbol at the **close of that bar** at `close × (1 ∓ m × s)`,
`m = 2` (`--forced-close-slippage`), clamped to the bar's range (`slippage_clamped` when it is), with
the taker fee; every order of the symbol still queued is cancelled (`symbol_ended:<reason>`); an
audit line `kind = forced_close` and a row in `forced_closes.jsonl` record it (the fill carries
`strategy_id = forced_close`, `reduce_only = true`); the symbol accepts no further intent. The reason
is `delisted` when the registry has a delisting instant and `data_ends` otherwise (a renamed
contract whose klines stop while funding continues, or a trailing hole in an active symbol — the
harness cannot carry a position past the end of its knowledge, and cannot tell the two apart from
the data). Because the loader has cut the placeholder tail, this is the symbol's last *traded* bar,
never a placeholder (DATA_NOTES §8). It is a venue event like a liquidation, not an order: the
exchange settles the positions of a contract it delists, the delisting is announced days ahead, and
the doubled slippage stands for the thin last session. `tests/test_portfolio_harness.py::TestForcedClose`
pins the price, the fee, the cancellation, the audit line and the absence of later decisions.

Not covered here: a delist-and-relist gap (`BNXUSDT`, `ICPUSDT`, `TLMUSDT`, DATA_NOTES §8) is a gap
whose bars resume, so a position is carried through it under the rule above; the delisting window
of E-45 is where that becomes a rule.

### 9.4 Trial record and artifacts

The registry row is the one of §5 with `symbol` = the symbols joined by `+` (sets of more than
eight symbols: `set[N]`, the list in the notes), `data_manifest_hash` = the set hash,
`reads_validation` from the window, the ceiling from the governing document, and notes carrying
`run_kind = symbol_set`, `symbols`, `symbol_count`, `symbols_with_bars`, `universe_source`,
`screen_rule_id` (the `rule_id` of a `universe_screen.json` given to `--symbols-file`),
`data_set_manifest_hash`, `per_symbol_data_manifest_hash` and the forced-close multiplier. The
test-split lock is the single-symbol one: the loader refuses any symbol whose clipped request
touches the split and the harness guard runs `check_test_unlock` with the family's document and
record (the trial id as the opening token).

`artifacts/runs/<trial_id>/` holds the files of §8 — `equity.csv` is the portfolio curve,
`per_bar.csv` has one row per symbol and close, `fills.jsonl`, `funding.jsonl` and `decisions.jsonl`
carry the symbol column — plus `forced_closes.jsonl`, `data_quality.json` and `metrics.json` in the
portfolio layout (`closes`, `symbol_bars`, the totals of §8's metrics, `forced_closes`,
`symbols_ended`, and `per_symbol` with bars, exposure, fills, closed trades, decisions, funding
events and the attribution realized / fees / funding / unrealized / net from the book). A set of one
symbol writes byte-identical `equity.csv`, `per_bar.csv`, `fills.jsonl`, `funding.jsonl`,
`decisions.jsonl`, `structure_events.jsonl` and audit lines to the single-symbol harness
(`tests/test_portfolio_harness.py::TestGoldenSingleSymbol`); only `metrics.json` and `config.json`
have the set layout. Two set runs on the same inputs are byte-identical, and shifting one symbol's
bars after an instant changes nothing before it (`TestDeterminismAndLookAhead`).

### 9.5 Deferred

* **E-44** — `PortfolioStrategy` implementations, the weight allocator (reduce-only first),
  volatility targeting, the rank buffer, minimum-notional handling, the causal daily universe from
  `cts.data.universe_screen.causal_daily_top`.
* **E-45** — per-asset, gross and net notional limits, the correlated-exposure factor, the liquidity
  cap, the delisting window (including relist gaps), cross-margin maintenance aggregation in the
  liquidation check, the halt-with-resume semantics on the portfolio.
* **E-46** — portfolio turnover, per-leg and per-symbol attribution in the analytics, funding
  received versus paid, the rename history of the registry.

### 9.6 Measured (2026-10-22, this Mac, Python 3.13, real train data)

Integration trials `e43-integration-buy_hold-5sym-2021Q1` and `…-r2` (`purpose = integration`,
`hypothesis_id = H3-dev`, train-only, `reads_validation = false`; `r2` is the record whose data
hashes match the final backfill pass — a cached pass re-ingests the silver files with a new
`ingested_utc` stamp and changes every hash, which is why the first row's hashes are stale; the two
runs' equity, fills, per-bar, funding and decision files are byte-identical): `buy_hold` on `ADAUSDT`,
`ATOMUSDT`, `AVAXUSDT`, `AXSUSDT`, `BTCUSDT`, window 2021-02-01 → 2021-04-01 with the default
8,760-bar warm-up (`AXSUSDT` and `AVAXUSDT` clipped to their listings: 3,161 and 4,553 bars loaded
against 10,176 for the others).

| phase | measured |
|---|---|
| whole CLI run (`/usr/bin/time -l`: imports, registry bootstrap with the 37 H1 rows, hashing, loading, loop, artifacts) | 9.3 s wall, 7.9 s user, **269 MB** maximum resident set (`r2`: 8.1 s, 311 MB) |
| `load_market_data_set` (5 symbols, 38,109 bars, 4,763 settlements, set hash over 15 silver datasets) | 1.3 s |
| structure engines + loop + artifacts, 1,416 closes / 7,080 symbol-bars, 6,176 risk decisions, 86 fills | 3.8 s (`buy_hold`); 3.1 s with `bos_choch/leg_following` (114 fills) |
| artifacts | 14 MB (12 MB of them `audit.jsonl` and `decisions.jsonl`: one decision per symbol and close under Phase-1 limits) |

So the loop costs about 0.5 ms per symbol-bar plus about 0.4 ms per risk decision; a 237-symbol
run over the 2021-02 → 2025-05 decision window (≈ 7.5 M symbol-bars) is on the order of an hour
of loop time plus the per-symbol structure engines, not minutes — acceptable for E-44's
development runs, and the first thing to measure again once the portfolio allocator replaces
one decision per symbol and close. The Phase-1 limits (1,000 USD unit on 2,000 USD, 1× leverage,
3 % daily loss, 15 % drawdown halt) are single-symbol sized: five buy-and-holds fill two of them,
hit the daily-loss flatten repeatedly and the drawdown halt after a month, which is what the
registered record shows (6,090 rejected decisions, 43 closed trades, `halted = true`); the
portfolio limits are E-45's.
