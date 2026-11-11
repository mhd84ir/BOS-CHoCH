# E-71 experiment protocol: full system evaluation and robustness work

**Status: WRITTEN BEFORE ANY RUN (2026-11-11).** This document fixes what task E-71 runs, on what data, under which
hypothesis ids, with which metrics and costs, and how its results will be read. It is committed before the first
run on market data. Nothing in it is a pre-registration of a hypothesis family: E-71 opens no family, reads no
validation or test bar, spends no validation-reading trial and decides nothing about H1 to H5. Its results are
train-split results, and train-split results are not proof (section 13).

| Item | Value |
|---|---|
| Task | E-71, on the owner's task prompt of 2026-11-11 ("This prompt is my word for the task and for the runs it names") |
| Branch, base | `claude/e71-system-evaluation`, cut from main `c61f549` |
| Data | train split only, `2020-02-01T00:00:00.000Z` → `2024-01-31T23:59:59.999Z` (`config/splits.json`) |
| Exploration window | `2020-02-01` → `2023-01-31T23:59:59.999Z` (Phases 1 to 3) |
| Holdout | `2023-02-01` → `2024-01-31T23:59:59.999Z`, not read before Phase 4 (section 12.1) |
| Phase-1 runs | `docs/e71/run_manifest.json`: 450 entries, 438 unconditional and 12 conditional (section 14) |
| Written by | the E-71 task session, after reading the code path data → features → strategies → portfolio → risk → OMS → execution and the records named in section 1 |
| Run state when written | nothing run on market data; no registry written; the baseline suite needs a rerun (section 9.4) |

## 1. What the designer had seen before writing this

A protocol is only as blind as its author. Before this document was written the session had read:

* `CLAUDE.md`, the five skills, `docs/decisions/program_closure.md` (whole), `docs/BACKTEST_PROTOCOL.md` (§1–§11),
  `docs/RISK_POLICY.md`, `docs/QUALITY_AUDIT.md`, `docs/HYPOTHESIS.md` (whole), `docs/DATA_NOTES.md` (§6–§8), and
  the source of the simulator, both harnesses, the risk engine, the Phase-1 allocator and the CLI.
* **Results on windows that include the exploration window or the holdout.** From `program_closure.md` §5: the net
  Sharpe of H3a, H3b and H4a on 2021-02-01 → 2025-05-31 (1.457, 1.844, 0.702), H3b's and H4a's worst regime slices
  (BEAR_LOW_VOL −2.92, BEAR_HIGH_VOL −3.85), H4a's concentration in TRBUSDT, AXSUSDT and SOLUSDT, and H1's validation
  Sharpes. From a reviewing subagent's report, which quoted `gate_c_h3.md` line 107 and `gate_c_h4.md` line 61: the
  net PnL of calendar 2023 of H3a (+986 USD), H3b (+1,574 USD) and H4a (+262 USD) on 10,000 USD. From
  `BACKTEST_PROTOCOL.md` §10.8: the equity changes of five burn-in runs on 2020-08-01 → 2021-01-31.
* **Not read:** `docs/HYPOTHESIS_H2.md` §12 (the full-train table of the BOS/CHoCH rules, `buy_hold` and
  `donchian_20_55` on BTCUSDT, which covers the holdout), the tables of the gate records beyond the lines quoted
  above, the evidence directories and the calibration outputs. They stay unread until the holdout has been opened
  and reported (section 12.1).
* General knowledge of the market in 2020 to 2023 (the direction of BTC, the LUNA collapse, the events of November
  2022) cannot be unlearned. The coin rule of section 4 is positional for that reason: it names ranks, not coins.

**What this means.** For the existing portfolio strategies and for BOS/CHoCH on BTCUSDT, neither the exploration
window nor the holdout is unseen data: the program has read them, and the designer has seen aggregates of them. Only
two things in E-71 are unseen: the per-coin runs on coins other than BTCUSDT, and the paired difference between an
overlay and its own base (section 11). The holdout's reading in section 12.1 is limited accordingly.

## 2. Limits that bind every run

These are the owner's, restated as rules the launcher enforces or the session checks.

1. Every run window lies inside the train split, and before the Phase-4 shortlist is committed it ends at or before
   `2023-01-31T23:59:59.999Z`. The launcher refuses any other window. `--split`, `--splits` and `--unlock-test` are
   never passed. A window end is always written as the last millisecond of its day: a bare date means 00:00 of that
   day, so `--end 2023-02-01` would read one holdout bar.
2. Real data is read with `--data-dir /Users/mhd84.ir/Desktop/github/indicator/data` and written nowhere.
   `CTS_DATA_DIR` is never set. The registry is a scratch file and the artifacts a scratch directory (section 9).
   The main checkout's `state/trials.db` is never opened for writing; no run starts from the main checkout.
3. A guard that refuses a run is working. The run is left out, the refusal is recorded and listed for the owner, and
   nothing is relabelled under another id (section 3.3).
4. No protected file is edited (the hypothesis documents, every existing file under `config/` and `docs/decisions/`,
   `bos_choch.pine`). New work is in new files. Recorded results reproduce byte for byte (section 9.3).
5. No live or paper trading, no exchange client, no dependency, lock or CI change, no deletion, no push.
6. One heavy process at a time on this 8 GB machine, and none while free disk space is below the floor of section 9.4.

## 3. Strategies and the id each run registers under

### 3.1 What the guards admit

`cts/backtest/splits.py::guard_family_may_register` refuses every trial under a withdrawn family (`H2`) and a closed
one (`H5`, `H5-dev`), and refuses a validation read under every id E-71 could use. A window inside the train split
is admitted under `H1`, `H3`, `H3-dev`, `H4`, `H4-dev` and under an id whose family has no document (such as `E71`,
which the family map resolves to a `docs/HYPOTHESIS_E71.md` that does not exist and must never be created).
`program_closure.md` §9 (E-60, E-61) says of this lane that it "is no licence for a new research run under a decided
family, which stays the user's decision". The owner's prompt of 2026-11-11 is that decision for the runs of this
protocol and for no others.

### 3.2 The mapping

| Runs | Id | Why |
|---|---|---|
| `bos_choch` (`leg_following`, `bos_entry_choch_exit`), `buy_hold`, `donchian_20_55`, `tsm_12_1` (`long_short`, `long_flat`), and `flat` on one coin | `H1` | the strategy and the four baselines of family H1, on its train-only lane |
| `rank_carry`, `rank_carry_buffered`, `naive_carry`, `market_ew`, `market_vol_targeted`, `btc_buy_hold`, and `flat` on the union | `H3-dev` | family H3 and its baselines, the id its train-only runs have always used |
| `rank_momentum`, `rank_momentum_buffered`, `naive_momentum` | `H4-dev` | family H4, the same |
| every new construct of Phases 3 and 4 (overlay wrappers, lagged and randomised controls) | `E71` | no family's construction; an id without a document cannot register a validation read, by the guard |

**Stated plainly:** family H1 is pre-registered for BTCUSDT under `config/risk/phase1.yaml`. A row under `H1` on
another coin, or under the signal-level envelope of section 5, is a run of H1's strategy that H1's document does not
describe. It is filed under the strategy's family so that the family's guard governs it, not because it is an H1
trial. No E-71 row is exported to `config/registered_trials_*.json`: the rows live in the scratch registry and in an
export under `docs/e71/evidence/`, so a fresh registry still counts 88 / 275.

### 3.3 Refused and excluded

* **Refused by the guard, left out:** `tsm_vol_scaled`, `tsm_vol_scaled_banded` and `naive_tsm`. Their family is
  closed, and every trial under `H5` and `H5-dev` is refused, train-only included
  (`tests/test_decided_families.py`, `tests/test_h5_preregistration.py`). They are not run under `E71` or any other
  id: that would be the relabelling the owner forbids. The refusal is cited from those pins and is not provoked on
  real data, because the set loader reads every symbol's files before the guard fires.
* **Excluded as H5 in substance:** volatility-scaled sizing and a no-trade band applied to `tsm_12_1`. Family H5 is
  per-symbol time-series momentum with inverse-volatility weights and a band (`cts/strategies/tsm.py`), closed at E6
  on its burn-in. The same overlays on `tsm_12_1` would rebuild it. The E-71 runner refuses these cells and any class
  of `TSM_STRATEGY_CLASSES`.
* **Kinship with H2, disclosed:** H2 (BOS/CHoCH under a calibrated envelope) was withdrawn after its train-split
  calibration. The signal-level runs of section 5 resemble that calibration's unconstrained runs. E-71 registers
  nothing under `H2`, calibrates no envelope for a later validation read, and does not read H2's §12 before the
  holdout is reported.

All three items are on the list for the owner's decision in the final report.

## 4. Coins

### 4.1 The rule

It reads two committed files and no price: `config/universe_screen.json` (sha256 `491be789…da0091`) and
`config/symbol_universe.csv` (sha256 `97e6a417…0f0dd3`). `docs/e71/build_run_manifest.py` applies it.

1. **Reference list:** the first causal month list of the screen with at least 30 names. That is
   `months_causal["2020-09"]`, the ranking by trailing-30-day median daily quote volume on 2020-08-31 (31 names).
   Earlier lists hold 3 to 25 names.
2. **Large:** ranks 1 to 3. **Mid:** the three ranks around the median rank (15 to 17 of 31). **Small:** the last
   three ranks (29 to 31).
3. **Stress set (delisted):** every symbol of the 237-symbol union whose `status` is `ended` and whose last funding
   month is `2023-01` or earlier, so that its life ends inside the exploration window.

| Tier | Coins (rank) |
|---|---|
| Large | BTCUSDT (1), ETHUSDT (2), LINKUSDT (3) |
| Mid | ATOMUSDT (15), ZECUSDT (16), ETCUSDT (17) |
| Small | ZILUSDT (29), DASHUSDT (30), IOTAUSDT (31) |
| Stress | BTTUSDT (2021-04 → 2022-01), BZRXUSDT (2020-09 → 2021-12), DODOUSDT (2021-02 → 2022-05), LENDUSDT (2020-07 → 2020-10), LUNAUSDT (2021-01 → 2022-05), YFIIUSDT (2020-09 → 2022-04) |

### 4.2 What the rule can and cannot support

* The nine tier coins **vote** in every acceptance rule. The six stress coins **never vote**: they are chosen by a
  later event (their delisting), so they are a diagnostic of how the system behaves when a contract dies, reported
  separately. `ended` also covers migrations and redenominations (LEND → AAVE, BTT, BZRX), which the report labels.
* The ranking day, 2020-08-31, lies inside the owner's exploration window. Volume follows price, so a coin ranked on
  that day is more likely to have risen before it. **The per-coin primary window therefore starts on 2020-09-01**
  (`w2009`): February to August 2020 is warm-up for those runs and enters no per-coin statistic. BTCUSDT and
  ETHUSDT, which lead every list of the screen from its first month, are also run on the owner's full window from
  2020-02-01 (`w2002`) and reported beside the primary runs.
* A coin is **evaluable** for a statistic only with at least 4,380 in-window bars (half a year); LENDUSDT, with about
  two months inside the window, is run and reported as mechanics only.
* Nine voting coins, all listed by mid-2020, is a thin sample of old coins. A result "on most coins" means on most
  of these nine.

### 4.3 How a coin is run

Every per-coin run goes through the **symbol-set harness with a one-symbol file** (`--symbols-file
docs/e71/coins/<SYMBOL>.txt`), BTCUSDT included. Reasons, each from reading the code and each to be proven or
dismissed by a test in Phase 2:

* The single-symbol path of the CLI gives the run no symbol registry (`cts/backtest/__main__.py:298-312`), the
  harness then loads the committed five-row registry (`cts/backtest/harness.py:602`), and the risk engine rejects
  every intent of a coin outside it as `unknown_symbol` (`cts/risk/engine.py:454-457`). Such a run would end
  `completed` and flat.
* Only the set loader clips a symbol's request to its listed window and cuts the zero-volume placeholder tail of a
  delisted one (`cts/backtest/dataset.py:413-416, 460-463`), and only the set loop charges a settlement that falls
  inside a gap of the symbol's bars (`cts/backtest/portfolio.py:1109-1118`).

On gap-free data a one-symbol set writes the same result files as the single-symbol harness
(`tests/test_portfolio_harness.py::TestGoldenSingleSymbol`). **Known limit:** the forced-close rule needs a later
close of another symbol (`portfolio.py:1143`), so in a one-symbol set a position held at a stress coin's last traded
bar is carried at that close with no exit cost. The report adds that cost as an explicit adjustment (the taker fee
and twice the slippage on the open notional) and never folds it into a run's own numbers.

## 5. Two envelopes

`config/risk/phase1.yaml` sizes a 1,000 USD position on 2,000 USD of capital and halts for the rest of a run at a
15 % drawdown: an adverse move of 30 % of the position ends the run. `docs/RISK_POLICY.md` §7 records that every
non-flat H1 run on the validation split was halted. On a window that holds March 2020, May 2021 and 2022, an as-is
run mostly measures the time to the first halt. Both readings are needed, so every per-coin run is made twice:

| Envelope | Risk file | Execution file | What it measures |
|---|---|---|---|
| `asis` | `config/risk/phase1.yaml` | `config/execution/phase1.yaml` (2,000 USD) | the system as it stands: rule plus limits |
| `sig` | `config/risk/e71_signal_level.yaml` (new) | `config/execution/e71_signal_level.yaml` (new, 100,000 USD) | the rule and its costs, without the stops |

The signal-level risk file is `phase1.yaml` with three values changed so that they cannot bind: `max_daily_loss_pct`
100, `drawdown_halt_pct` 100 and `max_realized_vol_multiple` 1,000,000. Every other key is phase1's, the
funding-rate cap and the order bounds included, and the engine's fail-closed rules (flagged bars, missing mark or
funding, listing window) are code and stay. The execution file is `phase1.yaml` with `initial_equity_usd` 100,000,
so that at 1 % of equity per position the leverage cap, the liquidation check and bankruptcy cannot act and a run's
profit and loss is additive in USD. It is a measuring scale and not a capital allocation; its content equals
`config/execution/h5_research.yaml`, so the two files share an `execution_config_hash` (`bae6186dab…` at 1×), which
is a coincidence of the same round scale and nothing else.

**Portfolio runs** use the frozen decision configuration as it stands (`config/risk/h3.yaml`,
`config/execution/h3_research.yaml`). A signal-level run under `config/risk/e71_h3_signal_level.yaml` (new:
`h3.yaml` with the same three stops made non-binding and without the cooldown and stop keys; the eight Phase-2 keys
unchanged) is made for the three passive long books always, and for a hedged book only when its as-is 1× run records
a drawdown halt, a stop or a daily-loss flatten. The rule is in the manifest as each entry's `condition`.

**Nothing of the signal-level envelope is a proposal.** It removes protection in order to measure; no number from it
describes a system anyone should run.

## 6. Costs

Base (1×): taker fee 0.04 % and slippage 2 bp on every fill, funding at every settlement on the position held at that
instant, as `docs/BACKTEST_PROTOCOL.md` §2 implements them. Every run is repeated at 2× (`--costs 2.0`), which
doubles fee and slippage and leaves funding as it is. Two assumptions of the cost model are known to be kind and are
measured in Phase 2, not assumed away: the slippage is the same 2 bp for BTCUSDT and for the smallest coin, and it is
clamped to the fill bar's range.

## 7. Portfolio runs

The symbol set is the 237-symbol union (`--symbols-file config/universe_screen.json`); the harness rebuilds the
causal daily top-30 universe from the bars it loaded, and every symbol the rule can select lies inside the union
(`docs/DATA_NOTES.md` §7), so the union looks ahead only as a superset of files to load. Flags of the frozen
decision configuration: `--warmup-bars 8760`, `--exchange-step-sizes`. Window `w2002`, costs 1× and 2×.

The store starts in January 2020, so a window that starts on 2020-02-01 has about 744 warm-up bars whatever the flag
says. The universe needs 60 days of history and the volatility target 30 daily basket returns; the candidates reach
30 names only in August 2020. The early months of every portfolio run are therefore thin or flat. Each run's first
full-book day is reported, and per-year tables say how much of 2020 a book was in the market.

## 8. Metrics and statistics

### 8.1 Return series

* **Hourly**, at every in-window close, annualised with 8,760 periods.
* `asis` per-coin runs and all portfolio runs: simple returns of equity, `E_t / E_{t−1} − 1`, the repository's
  convention.
* `sig` per-coin runs: **returns per unit of notional**, `(E_t − E_{t−1}) / 1,000 USD`, additive. Drawdowns and
  worst periods of these runs are fractions of the unit notional, and a short position can lose more than 100 %.
* **Pooled per-coin series:** the equal-weight mean of the nine voting coins' unit-notional returns, hour by hour.

### 8.2 Reported for every run

Net return; annualised return (geometric for equity returns, arithmetic for unit-notional returns) and annualised
volatility; naive Sharpe with the Lo (2002) adjusted Sharpe beside it; Sortino; maximum drawdown with its depth, its
peak-to-trough duration and its peak-to-recovery duration ("not recovered" when the window ends first); the worst
UTC day, ISO week and calendar month; turnover per year (traded notional over the capital base, or over the unit);
exposure (the share of in-window bars with a position; for a book the mean and maximum gross exposure and the mean
names per leg); the split of the result into price moves (fills priced at the bar open), slippage, fees and funding,
which must tie to the run's net PnL; fills, closed trades, rejected decisions by reason; and for an as-is run the
halts, the daily-loss flattens, the date of each and the share of the window spent halted.

The existing analytics are reused where they exist (`cts/analytics/metrics.py`, `decomposition.py`, `regimes.py`,
`stratified.py`). Annualised volatility, the worst week and month, the recovery duration, the per-label cost split
and the unit-notional series do not exist and are added in a new module with tests on fixtures before any result is
computed.

### 8.3 Breakdowns

* **By coin:** every metric per coin, the pooled series, and the cross-coin median, minimum, maximum and count of
  positive values. The stress set in its own table.
* **By year:** calendar years in UTC: 2020 (from the window start), 2021, 2022, and January 2023 marked as one
  month. Each cell states its bar count.
* **By market regime:** the BTCUSDT label of `docs/HYPOTHESIS.md` §4 in force at the previous close, for every run
  whatever its coin (the repository's rule for a set, `cts/analytics/regimes.py`), with `UNKNOWN` as its own row.

### 8.4 Confidence intervals

Stationary bootstrap as `docs/BACKTEST_PROTOCOL.md` §6 implements it (`cts/validation/bootstrap.py`): 2,000
replications, seed 20261017, the automatic block length with its floor of 16 bars and the 24- and 168-bar
cross-check, 95 % percentile intervals. Reported for the Sharpe ratio and the annualised mean return of every run
and of the pooled series, and the 95th percentile of the bootstrap maximum drawdown. A paired Sharpe difference
(`sharpe_difference_ci`) is reported wherever two series are compared. Per-year and per-regime cells carry point
estimates and their bar counts only: an interval on a cell of a few thousand bars would claim more than it knows.

### 8.5 What a baseline result is not

Phase 1 describes. It ranks nothing and selects nothing: no strategy, coin or year is carried into Phase 3 because of
its Phase-1 number. Phase 3's base strategies are fixed in section 11.1.

## 9. Execution and reproducibility

### 9.1 Where things run

* **Code:** a clean, detached checkout of the committed SHA at one fixed scratch path, moved between SHAs with
  `git checkout --detach`, so that `git_sha` is never `-dirty` and `universe_source` is the same path in every run.
* **Registry:** `state/e71/trials.db` of the E-71 worktree (gitignored), bootstrapped once by the smoke run before
  anything else starts. **Artifacts:** `artifacts/e71/` of the worktree (gitignored).
* **Launcher:** `scripts/experiments/e71_run.py`, built and tested on fixtures after the owner's go-ahead and before
  the first run. It executes entries of a committed manifest and nothing else, prints a dry run, validates every
  window against section 2 rule 1, checks the disk floor, runs one process at a time, resumes after an interruption
  (a killed run's id is not reused: it is rerun as `<id>-r2` and both rows are reported), compresses a finished
  run's large files with gzip after verifying each by hash (`cts/backtest/result.py::open_artifact_text` reads them
  back), and writes a log of every command with its exit code.
* **Trial ids** are fixed in the manifest, so every number of the report names the row and the directory it came
  from. The report lists each trial's id, purpose, git SHA, configuration hashes and `data_manifest_hash`.

### 9.2 Order

Smoke run → three identity references → per-coin runs (BOS/CHoCH first) → portfolio runs at 1×, then 2× → the
signal-level portfolio runs. The manifest's `order` field is the order.

### 9.3 Recorded results still reproduce

* `e71-p1-ref-rank_carry-burnin2020H2-h3limits` and `e71-p1-ref-rank_momentum-burnin2020H2` repeat the committed
  rows `e46-calibration-rank_carry-burnin-2020H2-h3limits` (`config/registered_trials_h3_dev.json`) and
  `e51-rank_momentum-burnin` (`config/registered_trials_h4_dev.json`). Their `data_manifest_hash` and their metrics
  must equal the committed rows'. A third reference runs the single-symbol harness as E-49's did.
* The three are run at the first E-71 SHA and again at the SHA of the report, and compared file by file with
  `docs/HYPOTHESIS_H3_calibration/e49_compare.py`.
* H1's recorded rows are all on the validation split and cannot be rerun. For a change to code they exercised, the
  argument that no recorded number moves is made from the code path and the data facts of `docs/DATA_NOTES.md`, and
  where that argument is not airtight the change is not made (section 10.2).

### 9.4 A precondition that is not met today

The baseline suite at the branch base was started with 9.2 GB of free disk and three workers and ended with **4
failed, 1,437 passed, 5 skipped and 93 errors**. All 97 are an `OSError` of pytest's temporary directory ("could not
create numbered dir", 87) or an `sqlite3.OperationalError` (`database or disk is full` 8, `disk I/O error` 2): the
volume ran out of space during the run, with 7.2 GB of swap allocated on the same volume and 3.8 GB of pytest
temporary directories, this run's 1.5 GB included. `ruff check`,
`ruff format --check` and `mypy` were clean on the same tree. This is a fault of the machine's free space, not a
finding about the code, and it is not a baseline: **a clean suite run is still owed.**

Until the free space is at least **20 GB** no suite and no run is started. A portfolio run is not started below
**3 GB** free at any time. Freeing the space is the owner's: this task deletes nothing.

## 10. Phase 2: the defect hunt

### 10.1 Scope and proof

The audit covers look-ahead, fill prices, fees, funding sign and timing, slippage, minimum sizes, leverage, margin
and liquidation, risk limits that do not bind, position accounting and data gaps. The reading done so far left about
twenty suspects (the exits that ignore the participation cap, the volatility limit that is not fed on warm-up bars,
the leverage cap that ignores same-close approvals, the one-shot flatten, the single-symbol path of section 4.3, and
others). **None is a finding yet.** Each becomes one only with a test that fails on the code as it stands
(`tests/test_e71_defects.py`), or is dismissed with the reason.

### 10.2 What is fixed and what is brought to the owner

* **A fix that changes no recorded number** may be made, by the `changing-pinned-behaviour` skill: a probe that logs
  and refuses nothing over the whole suite first, then the code with its tests, then exactly the predicted pins,
  each with a `Moved at E-71` reason. One step of that skill is not taken: the dated block is **not** appended to
  `docs/decisions/program_closure.md`, which the owner's limits for this task close. The record of each fix is in the
  E-71 report, and appending a block is on the owner's list.
* **A fix that would change a recorded number is not made.** Its effect is measured from a probe commit in a
  detached scratch checkout, never merged and never on the task branch, run under `E71` on the affected train
  baselines. The owner receives the failing test, the patch file (`docs/e71/defects/`) and the measured effect, and
  decides. These are collected and brought together; the rest of the work continues meanwhile.
* No switch is added to `SimConfig` or `RiskLimits` to carry a fix: their fields feed the hashes of every recorded
  trial.

## 11. Phase 3: improvements

### 11.1 Fixed now

* **Order of work:** stability and loss control first, return second.
* **Base strategies for the per-coin overlays:** `bos_choch/leg_following`, `bos_choch/bos_entry_choch_exit`,
  `donchian_20_55` and `buy_hold`, on the nine voting coins, signal-level envelope, primary window. `tsm_12_1` is a
  base only for overlays that section 3.3 does not exclude.
* **Base books for the portfolio overlays:** `market_ew` and the two primaries `rank_carry_buffered` and
  `rank_momentum`.
* **Configuration before code.** What the existing files already express is run through the standard CLI with a
  new configuration file and no new code: the volatility target and its lookback, the rank buffer, the per-asset
  cap, `max_leverage` below 1, the resumable halt with its cooldown and the permanent stop. The record already holds
  two such comparisons on windows that include this one (buffered against plain, volatility-targeted against
  equal-weight); they are disclosed as seen and are not counted as E-71 discoveries.
* **New code as wrappers** in new modules, outside the catalog, injected through the harness's own interfaces by a
  new runner that takes the launcher's flags: volatility-scaled entry size, a loss limit per position (decided at a
  close, exit at the next open), the regime gate that `docs/HYPOTHESIS.md` §4 pre-registered (no new exposure in
  `SIDEWAYS` or `UNKNOWN`), a graduated drawdown brake. No regime rule is built from the regime results of section 1.
* **Before any Phase-3 run** an addendum to this document is committed with, for each candidate: the idea, its
  economic reason, its parameters at round values, the two neighbouring values, and its manifest.

### 11.2 The acceptance rule

Fixed here and not loosened later. An overlay O on a base B **passes** only if every line holds; it **fails** if any
does not; it is **not evaluable** with fewer than seven evaluable coins. Sharpe ratios are of unit-notional returns
on the signal-level envelope; "pooled" is the series of section 8.1.

1. **Breadth.** Sharpe(O) > Sharpe(B) on at least 7 of the 9 voting coins. A coin is evaluable with at least 4,380
   in-window bars and base exposure on at least 10 % of them.
2. **Years.** The pooled Sharpe difference is positive in at least 2 of the 3 blocks 2020-09-01 → 2021-08-31,
   2021-09-01 → 2022-08-31 and 2022-09-01 → 2023-01-31.
3. **Size.** At 1× the lower bound of the 95 % interval of the pooled paired Sharpe difference is above 0; at 2× its
   point estimate is above 0.
4. **Risk at matched exposure.** With k the ratio of O's mean absolute exposure to B's, O's pooled maximum drawdown is
   below k times B's and O's worst pooled calendar month is better than k times B's. Cutting size alone moves both
   by k and passes neither.
5. **Timing.** O's scale path, shifted circularly against B's returns by every offset of at least 720 hours, beats
   the realised pooled Sharpe difference in at most 5 % of the shifts.
6. **Neighbours.** The pooled Sharpe difference has the same sign at both neighbouring parameter values.
7. **Concentration.** The pooled Sharpe difference stays positive with any one coin left out and with any one
   calendar month left out.
8. **Turnover.** O's turnover is at most 1.5 times B's.
9. **Deflation.** The deflated Sharpe ratio of the pooled difference series (`cts/validation/dsr.py`) has p < 0.05
   with N the count of every E-71 variant tried and V the variance of their Sharpe differences. The same figure is
   reported, not required, with N + 88 and N + 275.

A portfolio overlay is read by the same lines on the book's own return series, with the calendar years 2020, 2021
and 2022 in line 2 (January 2023 counted with 2022), the per-symbol attribution in line 7 (any one symbol left out)
and no line 1.

**The count.** Every variant that is evaluated counts, a cheap series-level prototype included, whether or not it is
reported. The manifests of Phase 3 are the count. The rule is strict enough that nothing may pass; that is then the
result.

## 12. Phase 4: trying to break it

Fixed now, run only on results that Phase 3 leaves standing and on the Phase-1 primaries:

* **Clean rerun** of every key result from a fresh detached checkout, compared byte for byte.
* **Lagged signal.** A wrapper delays a single-symbol strategy's target by 1, 2, 4, 8 and 24 bars; for a book the
  decision hour moves by 1, 2, 4 and 8 hours. Read pooled, never coin by coin. An edge that needs the first bar, or
  that improves when lagged, is flagged. Every wrapper also passes the truncation and shuffled-future tests of
  `tests/test_lookahead.py`.
* **Random entries at the same exposure.** The run's own position path is shifted circularly against the coin's
  returns by every offset of at least 720 hours: exposure, holding times and turnover are kept exactly and only the
  timing is destroyed. Fees and slippage are the run's own; funding is repriced from the settlement rates. The
  vectorised calculation must first tie to the engine's result at zero shift, and is cross-checked by about fifteen
  engine runs of a seeded replay strategy. For a book the daily weight matrix is shifted by 30 days or more.
* **No single coin or month:** leave-one-coin-out and leave-one-month-out on the pooled series; the per-symbol
  attribution and the largest month for a book.
* **Independent review** by a subagent that is given the code and the numbers and not the conclusions.

### 12.1 The holdout

* Opened **once**, after the steps above, for a shortlist committed beforehand in `docs/e71/holdout_shortlist.md`:
  at most three overlay × base cells with their parameters, coins, costs and statistic, and the Phase-1 primaries as
  description.
* Runs start fresh on 2023-02-01 with their warm-up taken from the exploration window. A run continued from 2020
  would arrive halted or stopped.
* **The only inferential statistic is the paired difference** between an overlay and its base. A base's own holdout
  result is not new evidence (section 1) and is reported as description.
* Three readings, fixed now: **consistent** (the pooled difference has the sign it had in exploration and the risk
  line 4 of section 11.2 holds), **contradicted** (the interval of the pooled Sharpe difference lies wholly below 0,
  or the risk line is worse than the base), **uninformative** (anything else).
* Twelve months give a Sharpe ratio a standard error near 1, and a paired difference about √(2(1 − ρ)) of that. A
  consistent reading means "not contradicted". It is reported whatever it shows.

## 13. What no result of E-71 can establish

Everything here is measured on the train split, which five families' development and two decision campaigns have
read. A result that survives every check above is a candidate, not a finding. A confirming test is what
`docs/decisions/program_closure.md` §7 describes: a new proposal for the owner's decision, a new frozen document
with its own ceiling, the count resumed at 88, every record disclosed, and data nobody has read, which today means
the bars after 2026-10-15. E-71 proposes none of that and promises no profit.

## 14. Counts and budget

| Step | Runs | Estimate |
|---|---:|---|
| Smoke and identity references | 4 | minutes |
| Per-coin, primary window: 6 strategy-variants × 15 coins × 2 envelopes × 2 costs, and one `flat` | 361 | 20 to 40 s each |
| Per-coin, full window: BTCUSDT and ETHUSDT | 48 | the same |
| Portfolio as it stands: 9 strategies × 2 costs, and `flat` | 19 | 20 to 25 min each |
| Portfolio signal-level: 3 passive × 2 costs; 6 hedged × 2 costs only on their condition | 6 + up to 12 | the same |

The estimates are extrapolated from the measurements of `docs/BACKTEST_PROTOCOL.md` §9.6 and §11.4, not measured
here. Phases 3 and 4 are budgeted at about 600 further short runs and a ceiling of 60 portfolio runs for the whole
task. Compressed artifacts are expected near 4.5 GB.

## 15. Where the session stops

After this document is committed, for the owner's go-ahead: nothing runs before it. After that only for a refusal
that blocks the task as a whole, a fix that would move a recorded number, anything that would need validation or
test data, a dependency change, a deletion, or a design choice that is costly to undo. The free disk space of
section 9.4 is the first such item.
