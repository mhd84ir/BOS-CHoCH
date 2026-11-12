# E-71 addendum 5: which cells go to the holdout, and how each is read

Written on 2026-11-13, while the portfolio baselines of Phase 1 are running. It fixes what `docs/E71_PROTOCOL.md`
section 12.1 left open: how the shortlist of "at most three overlay × base cells" is chosen when the acceptance rule
of section 11.2 passes nothing, and how the three readings are computed. It changes no rule of the protocol and of
addenda 1 to 4.

**What had been seen when this was written.** The per-coin evidence of Phases 1, 3 and 4
(`docs/e71/evidence/phase1`, `phase3/acceptance.json` with the 15 per-coin candidates, `phase4/controls.json` with
the four per-coin tables). **Not seen:** any portfolio run of E-71 (five of the nineteen baselines had finished and
none had been evaluated), any book overlay run (none had started), and any bar of the holdout. So for the per-coin
cells this rule is written with their exploration results in view, and for the three book cells it is written
blind. Section 4 says what the rule gives on the per-coin table as it stands.

## 1. Why a rule

Section 11.2 says "the rule is strict enough that nothing may pass; that is then the result". On the per-coin table
nothing passes. Section 12.1 still opens the holdout once, and the owner's task asks for it. Without a rule the
session would choose, after reading every exploration number, which cells get the one look at data that the E-71
runs have not read. The rule below takes that choice away.

## 2. The rule

A **cell** is a candidate of addendum 1 at its primary value on one base: a per-coin overlay on one strategy, read
pooled over the nine voting coins, or the book overlay on one book.

1. **Eligible.** The acceptance rule was evaluated for the cell (`pass` or `fail`; not `incomplete`, not `not
   evaluable`); its Sharpe difference is positive at 1× and at 2× (the two point estimates of line 3); it holds line
   2 (years); and a per-coin cell holds line 1 (breadth). A cell with no positive difference in exploration has
   nothing for the holdout to contradict or to be consistent with.
2. **Order.** Fewest failed lines of section 11.2 first (a cell that passes has none); among equals the larger
   Sharpe ratio of the difference series (the statistic of line 9); then by name, so that the order is total.
3. **The shortlist** is the first three eligible cells in that order: fewer when fewer are eligible, none when none
   is. With none the holdout is opened for the description of section 5 only.
4. **When.** The rule is applied to `docs/e71/evidence/phase3/acceptance.json` once every candidate has a verdict
   and V of line 9 is computed from all 46 variants, the nine book variants included. Line 9 is recomputed then, so
   a cell's count of failed lines may differ from today's. `docs/e71/build_run_manifest_holdout.py` refuses to build
   the holdout manifest before that.

The rule is code: `cts.research.e71_holdout.shortlist`, and the builder applies it and nothing else.

## 3. The readings

Section 12.1 fixed three readings. They are computed by `cts/research/e71_holdout.py` from the holdout runs of a
cell and of its base, both started fresh on 2023-02-01, with line 3's interval and line 4's comparison of the
acceptance rule:

* **contradicted** — the 95 % interval of the paired Sharpe difference at 1× lies wholly below 0, **or** the
  overlay's risk is worse than the base's own. "Worse than the base" is read without the exposure ratio: the
  overlay's maximum drawdown is deeper than the base's, or its worst calendar month is worse than the base's. (Line
  4 itself compares with the base scaled to the overlay's exposure; an overlay can fail that and still be less
  risky than its base, which is not a contradiction.)
* **consistent** — not contradicted, the difference at 1× is positive, and line 4 holds on the holdout.
* **uninformative** — anything else.

Contradicted is decided first: a cell that meets both descriptions is contradicted.

**What a reading can and cannot do.** A cell that failed section 11.2 stays failed whatever the holdout shows: the
holdout cannot promote it. Twelve months give a Sharpe ratio a standard error near 1, so `consistent` means "not
contradicted" and nothing more. Up to three cells are read and no correction is applied, because no reading is a
test a cell can pass. The readings are reported whatever they show.

## 4. What the rule gives on the per-coin table today

Disclosed, because it had been seen: four of the fifteen per-coin candidates are eligible. In order:
`vol_scaled:0.60` on `bos_choch/bos_entry_choch_exit` (one failed line, line 9), `vol_scaled:0.60` on
`bos_choch/leg_following` (three: 3, 4, 9), `regime_gate` on `donchian_20_55` (four: 3, 4, 5, 9) and `regime_gate`
on `buy_hold` (five). A book cell enters only by coming before one of these in the order of section 2, and the
recomputed line 9 can change the counts.

## 5. Described, not tested

A base's own holdout result is not new evidence (protocol section 1: the program has read these months). It is
reported as description beside the cells: the six per-coin strategy-variants on the nine voting coins under both
envelopes at 1× and 2× (the bases of the cells are among them), and `market_ew` and the two primary books as they
stand at 1× and 2×. The six coins of the stress set ended before the holdout and have no run.

## 6. Where the numbers come from

`docs/e71/build_run_manifest_holdout.py` writes `docs/e71/run_manifest_holdout.json` (the cells and every run);
`docs/e71/holdout_shortlist.md` states the cells in prose and is committed with it, which is what lets the launcher
admit the holdout window; `scripts/experiments/e71_holdout.py` reads the finished runs and writes
`docs/e71/evidence/holdout/holdout.json`.
