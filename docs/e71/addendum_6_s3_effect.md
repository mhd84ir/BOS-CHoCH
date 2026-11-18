# E-71 addendum 6: measuring the effect of the opt-in S3 rule

Written on 2026-11-16 and committed before any of its runs. It is made on the owner's word of that day ("بله، اندازه
بگیر", "yes, measure it"), given after being told what the measurement needs: a risk file that sets the key, and runs
that are in no committed manifest.

## 1. The question

`leverage_counts_same_close_orders` (`docs/RISK_POLICY.md` §2, defect S3 of `docs/e71/defects/README.md`) lets the
opening leg of a reversal be the full unit. On E-71's as-is baselines the S3 probe moved a result by under one point
of equity, because the permanent halt of `config/risk/phase1.yaml` ends a run before the resizing can add up. The one
figure for a run without a halt is an unplanned comparison with H2's calibration record (`docs/E71_REPORT.md` section
6.7): +69 USD against +1,086 USD on BTCUSDT over four years, which no pair of runs attributes.

**How much does the rule change a run that reverses directly, at the system's own sizing (1,000 USD on 2,000 USD under
`max_leverage` 1.0), when no halt ends the run?** This describes a rule of the risk engine. It tests no strategy.

## 2. The runs

36 runs: two strategies × the nine voting coins × two risk files, on the per-coin window 2020-09-01 → 2023-01-31, at
1× costs, each a Phase-1 signal-level entry with nothing changed but its risk file, its execution file, its labels
and its trial id (`e71-s3fx-…`), through the symbol-set harness, under `H1`, in the scratch registry
(`docs/e71/run_manifest_s3_effect.json`, built by `docs/e71/build_run_manifest_s3_effect.py`).

| | Risk file | Execution file | What binds |
|---|---|---|---|
| **off** | `config/risk/e71_signal_level.yaml` | `config/execution/phase1.yaml` (2,000 USD) | the leverage cap as it stands: with S3 |
| **on** | `config/risk/e71_signal_level_same_close.yaml` (new: the same file plus the key) | the same | the leverage cap with the rule |
| **uncapped** (no new run) | `config/risk/e71_signal_level.yaml` | `config/execution/e71_signal_level.yaml` (100,000 USD) | nothing: the Phase-1 signal-level run of the same strategy and coin |

* `bos_choch/leg_following` reverses directly at almost every signal: it is the rule's subject.
* `bos_choch/bos_entry_choch_exit` is the control. E-71's baselines show no order of it reduced by the leverage limit
  (`docs/e71/evidence/tables.md` section 14). **Expected, and fixed here: its on run equals its off run on every
  coin.** If one does not, that is reported with its cause.
* Off → on is what the rule does. On → uncapped is what `max_leverage` itself still does at 2,000 USD once an account
  has lost: that is the cap working, not a defect, and it is reported so that the two are not confused. Neither run
  at 2,000 USD has a halt: the off file is the envelope of H2's calibration in substance.

Every window ends on 2023-01-31: the holdout is not read again. No validation or test bar is read.

## 3. What is reported

Fixed before the runs; the analysis is code (`cts/research/e71_s3_effect.py`) with a test on a built store.

* **Per run:** the net result in USD and its final equity, the maximum drawdown in USD, the fills, the traded
  notional, the orders the leverage limit reduced, the orders it rejected, the orders rejected for an equity at or
  below zero, and the liquidations.
* **Per coin:** on − off in USD, and whether the two runs are identical.
* **Pooled over the nine coins** (the equal-weight mean of the hourly result per 1,000 USD unit, as everywhere in
  E-71): the Sharpe ratio, the net result per unit and the maximum drawdown per unit of off, on and uncapped, and
  **one interval: the paired Sharpe difference on − off of `leg_following`**, by the bootstrap of line 3 of the
  acceptance rule (stationary, default replications and seed).

## 4. What it can and cannot say

* It measures one rule of the engine on nine coins, one window, the train split. No verdict about a strategy or a
  family changes, H1 stays decided, and no recorded run is made again.
* **The sign is not predicted and neither sign is good news.** The rule changes how much is held after a loss. If the
  strategy then loses, a full unit loses more than a reduced one; if it then wins, it wins more. A positive
  difference is not an edge and a negative one is not a reason to keep S3: S3 is a wrong position size either way.
* One interval is read. The per-coin and per-run figures are description.
* The off and on runs are not the system as it stands: `config/risk/phase1.yaml` has the halt. They are a measuring
  pair, like the signal-level envelope, and nobody should run either.
* These 36 runs add to the short runs of departure 3 of the report (already above the protocol's estimate).

## 5. Order

This addendum, the twin risk file, the manifest and its builder, the analysis and their tests are committed first.
Then a dry run, then the runs from a fresh detached checkout at that commit, then the analysis into
`docs/e71/evidence/s3_effect/`, then the report (a section 13).

## 6. Added on 2026-11-16, after the 36 runs had been read: four runs from 2020-02-01 (post hoc)

Everything above this line is as it was committed before the runs. The 36 runs were read and committed as they came
out (`docs/e71/evidence/s3_effect/`, commit `E-71 (50)`). This section is written **after** that reading and what
it adds is post hoc: it was not planned, its window was chosen with the first result in view, and it is labelled so
wherever it is reported.

**Why.** On BTCUSDT from 2020-09-01 the rule is worth 13 USD. The comparison that prompted this measurement
(`docs/E71_REPORT.md` section 6.7) set +69 USD of H2's calibration against +1,086 USD of E-71's uncapped runs on
BTCUSDT over 2020-02-01 → 2024-01-31 and named S3 as the likely cause. The planned window cannot speak to that
figure: it leaves out the seven months before 2020-09-01, which hold March 2020, and S3 bites when an account is
below its start. Whether those months carry the difference is a question about a statement this report made, and
it is cheap to answer.

**What.** Four runs (`docs/e71/run_manifest_s3_effect_full_window.json`, the same builder): `bos_choch/leg_following`
on BTCUSDT and ETHUSDT from 2020-02-01 to 2023-01-31, off and on, exactly as the 36 were made. They are the Phase-1
full-window entries, the only coins E-71 ran from 2020-02-01; their uncapped references are those Phase-1 runs. The
window still ends on 2023-01-31: the fourth year of H2's record is the holdout, which is not read again, so these
runs can account for three of its four years and no more.

**How it is read.** As description: the three net results per coin (off, on, uncapped), the orders reduced, and the
difference on − off. The analysis prints an interval for two pooled coins because it is the same code; that
interval is **not read**. Nothing is decided from these runs, and they are reported beside the planned measurement,
not in its place. Results: `docs/e71/evidence/s3_effect/full_window/`.
