# E-71: the holdout shortlist

Committed on 2026-11-13, before any E-71 run has read a bar after 2023-01-31. This is the document
`docs/E71_PROTOCOL.md` section 12.1 requires: with it committed, the launcher admits the holdout window
(`--holdout`), and it does so for the runs of `docs/e71/run_manifest_holdout.json` and for no others.

The holdout is **2023-02-01 → 2024-01-31**, the last twelve months of the train split. It is opened **once**.

## 1. How the cells were chosen

Nobody chose them. The acceptance rule of section 11.2 passed none of the 18 candidates
(`docs/e71/evidence/phase3/acceptance.json`, V of line 9 computed from all 46 variants). The cells are what the
rule of `docs/e71/addendum_5_holdout_selection.md` gives on that table: the eligible cells (evaluated, a positive
Sharpe difference at 1× and at 2×, line 2 held and, per coin, line 1 held), ordered by the fewest failed lines and
then by the larger Sharpe ratio of the difference series, and the first three of them. The rule is code
(`cts.research.e71_holdout.shortlist`); `docs/e71/build_run_manifest_holdout.py` applies it and a test pins that
the manifest's cells are its output.

The addendum was written before any book overlay had run and with the per-coin table in view, and it said then
which per-coin cells the rule gave. Four cells are eligible; the fourth (`regime_gate` on `buy_hold`, five failed
lines) is left out by the limit of three. No book cell is eligible: the book brake never acted on the two hedged
books (their equity never fell 5 % inside 30 days), and on `market_ew` it fails line 2.

## 2. The cells

Each cell is an overlay at its primary value on one base strategy, read **pooled over the nine voting coins**
(BTCUSDT, ETHUSDT, LINKUSDT, ATOMUSDT, ZECUSDT, ETCUSDT, ZILUSDT, DASHUSDT, IOTAUSDT), at signal level
(`config/risk/e71_signal_level.yaml`, `config/execution/e71_signal_level.yaml`), at 1× and 2× costs. The base of a
cell is the same strategy without the overlay, run on the same coins, window, envelope and costs **on the holdout**.

| # | Cell | Parameter | Exploration: Sharpe base → overlay | Difference 1× [95 %] | 2× | Failed lines |
|---|---|---|---|---|---|---|
| 1 | `vol_scaled:0.60` on `bos_choch/bos_entry_choch_exit` | volatility target 0.60 a year | −0.40 → +0.07 | +0.47 [+0.08, +0.88] | +0.46 | 9 |
| 2 | `vol_scaled:0.60` on `bos_choch/leg_following` | volatility target 0.60 a year | −0.39 → −0.07 | +0.31 [−0.07, +0.69] | +0.30 | 3, 4, 9 |
| 3 | `regime_gate` on `donchian_20_55/long_short` | none | +0.29 → +0.33 | +0.04 [−0.04, +0.13] | +0.04 | 3, 4, 5, 9 |

The overlays are those of `docs/e71/addendum_1_phase3_candidates.md` (O1 and O3) with nothing changed. The
exploration figures are on 2020-09-01 → 2023-01-31 and are copied into the manifest (`cells`), so that the reading
is held against them.

**Every one of these cells failed section 11.2 and stays failed whatever the holdout shows.** Cell 1 failed only
line 9: its difference is not larger than the largest of 46 unrelated differences is expected to be (p = 0.54).

## 3. The statistic and the readings

Fixed by section 12.1 and by addendum 5 section 3; nothing is decided here.

* **The statistic** is the paired difference: the annualised Sharpe ratio of the pooled overlay series minus that of
  the pooled base series, where a pooled series is the equal-weight mean over the nine coins of the hourly return
  per unit of notional. At 1× it carries the 95 % interval of line 3 (the paired stationary bootstrap of
  `cts/research/e71_acceptance.py`, default repetitions and seed); at 2× its sign is reported. Line 4 (risk against
  the base scaled to the overlay's exposure) is computed on the holdout as it was in exploration.
* **contradicted** — the interval at 1× lies wholly below 0, **or** the overlay's maximum drawdown is deeper than
  the base's own, or its worst calendar month is worse than the base's own (neither scaled).
* **consistent** — not contradicted, the difference at 1× is positive and line 4 holds.
* **uninformative** — anything else. Contradicted is decided first.
* A cell with a run that did not complete gets no reading (`incomplete`) and is reported so.

Twelve months give a Sharpe ratio a standard error near 1. `consistent` means "not contradicted" and nothing more;
three cells are read and no correction is applied because no reading is a test a cell can pass. The readings are
reported whatever they show.

## 4. Described, not tested

A base's own result on these twelve months is not new evidence: the program's decision campaigns read them, and
the designer had seen aggregates of them before the protocol was written (protocol section 1: the net result of
calendar 2023 of the two carry books and of the momentum book). It is reported as description:

* the six per-coin strategy-variants on the nine voting coins, under both envelopes, at 1× and 2× (216 runs; the
  bases of the three cells are 54 of them);
* `market_ew`, `rank_carry_buffered` and `rank_momentum` on the 237-symbol set as the system stands
  (`config/risk/h3.yaml`), at 1× and 2× (6 runs).

The six coins of the stress set ended before the holdout and have no run.

## 5. The runs

`docs/e71/run_manifest_holdout.json`: **276 runs** (216 `coin`, 54 `overlay`, 6 `portfolio`), each an entry of an
earlier manifest moved to the holdout window with nothing else changed, under a new trial id (`e71-ho-…`, window
`wh`). Every run starts fresh on 2023-02-01 with its warm-up taken from the exploration window (8,760 bars per
coin, 2,400 for a book): a run continued from 2020 would arrive halted or stopped. Each run registers under the id
its twin had (`H1`, `H3-dev`, `H4-dev`, `E71`), in the scratch registry. No run reads a bar after 2024-01-31.

## 6. What had been seen when this was committed

* Every exploration result of E-71: the Phase-1 tables, the Phase-3 table of all 18 candidates, the per-coin
  controls of Phase 4, the book controls except the book lag (its eight runs were running; no book cell is
  shortlisted, so that control bears on no cell).
* Of the holdout window: what protocol section 1 lists and nothing since. `docs/HYPOTHESIS_H2.md` §12 is still
  unread. No E-71 run on a window that reaches past 2023-01-31 existed: the launcher refused such a window until
  this file was committed.

## 7. Order

The protocol opens the holdout "after the steps above". When this is committed the per-coin lag, the random-entry
control, the leave-one-out tables and four independent reviews are done and committed. Two steps remain and both
come **before** the first holdout run: the eight book lag runs are read, and the clean rerun
(`docs/e71/run_manifest_rerun.json`, 97 runs) is made from a fresh detached checkout at the commit of this file
and compared byte for byte. The holdout runs are then made from that same checkout. If the rerun is not identical
the holdout stays closed until the difference is understood.

Reading: `scripts/experiments/e71_evaluate.py --manifest docs/e71/run_manifest_holdout.json --out
docs/e71/evidence/holdout` for the description and `scripts/experiments/e71_holdout.py --artifacts-dir A --out
docs/e71/evidence/holdout` for the three cells.
