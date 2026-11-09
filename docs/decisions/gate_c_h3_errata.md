# Errata to `docs/decisions/gate_c_h3.md` (Gate C of family H3)

`docs/decisions/gate_c_h3.md` is the record of the decision of 2026-11-03 and **is not edited**. **The decision stands —
FAIL for both variants, H3a at E4 and E7, H3b at E6 and E7 — and so does every number of the gate**: no file of
`docs/decisions/gate_c_h3_evidence/` changes, rule R1's count was 87 at the gate and is 88 today, and the test split
stays locked. This file records, dated, the statements of the record that are wrong as written: the recorded text, what
is the case, the effect, and where the same statement is repeated. Files that are frozen or are records of their own
date are listed there and not edited. Line numbers are those of the files on main at `4daf0e9`, the commit E-59 started
from.

Who found what, and when. `docs/decisions/h6_proposal.md` §1 item 5 (2026-11-07) flagged §4's closing line about the
burn-in grid as a slip. `docs/decisions/program_closure.md` §9 (E-58, 2026-11-08) recorded it as item 3, added item 7
(§5's "same edge" sentence) and left an erratum to the user. On 2026-11-09 the user said «ادامه بده» ("continue") after
the orchestrator session had listed this erratum as the first open item (relayed by the orchestrator session), and the
orchestrator's re-read of the record for it found that item 3 was more than wording: the step was missing from the
campaign, not only misdescribed. Task E-59 wrote this file and errata E6 of `docs/HYPOTHESIS_H3_ERRATA.md`, checking
each statement against the committed sources; nothing was run, no market data was read and no registry was touched.

## G1 — 2026-11-09 — §4's closing paragraph: the campaign order of §9 was not kept, and the burn-in grid was never run

**Recorded text (§4, the closing paragraph, lines 113–115).**

> The campaign order of §9 was kept: E0 → the two decision runs → E2 → E1 → E3 → E8 → E9 → baselines and cost re-runs →
> E4 → E5 → the decision-window grid of the one qualifying variant → E6 → (no inverted run) → E7 → the gate. The burn-in
> grid (E6 kill only, train-only, not counted) was run before the freeze (`docs/HYPOTHESIS_H3_calibration/campaign_e46.txt`).

**What is the case.** Both sentences are wrong as written.

* **The burn-in grid was not run before the freeze, or at any time.** The freeze sheet decided it: "Leave as §9 says;
  nothing is spent before the freeze" (`docs/decisions/h3_freeze.md` C14, line 166; "C14 — nothing spent", line 337).
  The frozen document records it: "the burn-in grid was not spent, sheet item C14" (`docs/HYPOTHESIS_H3.md` §13 item 2,
  lines 1218–1219), and so does `docs/BACKTEST_PROTOCOL.md` §10.7 (line 938). The file the sentence cites shows the
  opposite of what it is cited for: E6 is **SKIPPED** for both variants in
  `docs/HYPOTHESIS_H3_calibration/campaign_e46.txt` (lines 173 and 202; "skipped" in the table of lines 56–57 and in
  the gate lines 240 and 263). No row file holds such a run: the 34 rows of `config/registered_trials_h3_dev.json` have
  the purposes calibration 24, preflight 5, cost_sensitivity 4 and baseline 1, none `plateau`; the 19 `plateau` rows of
  `config/registered_trials_h3_decision_2026-11-03.json` all read validation; and the runner's export of the program
  registry at the campaign's end (`gate_c_h3_evidence/registry_export.json.gz`, 123 rows) has no train-only `plateau`
  row under `H3` or `H3-dev`.
* **The order of §9 was not kept.** §9's binding order has a step between E5 and the decision-window grid that the
  sentence's sequence leaves out: "E5 (regimes, years) → the burn-in grid (E6 kill only) → the decision-window grid of
  one variant" (`docs/HYPOTHESIS_H3.md` §9, lines 1006–1009; §2, lines 246–249: "First on the **burn-in**"; §8, line
  708: "on the burn-in grid (kill only) and on the decision-window grid"). The campaign did not run it: after E5 the
  runner went on, in the same process, to H3b's decision-window grid (first row `h3r2-grid-h3b-l1n20q20`,
  2026-11-01T21:02:21Z). The 19 grid trials were therefore spent out of order, which §9 itself calls "a protocol
  violation recorded in the errata and still counted". That record, with the cause as the code at `5627a20` shows it
  and the reasoning on the verdict and the count, is **errata E6 of `docs/HYPOTHESIS_H3_ERRATA.md`**. The rest of the
  sentence's sequence is the order of `cts/research/campaign_h3.py::H3Campaign.execute` at that commit.

**Effect.** None on the decision or on any number of the gate. FAIL for both variants holds whether or not a burn-in
grid would have fired: E6 on the burn-in is a kill only; H3a was killed at E4, before the step; H3b is killed at E6 on
the burn-in in one branch and at E6 on the decision window, as recorded, in the other, and its T8 fails on its decision
run in both. The 19 trials stay in the registry and count (rule R1 has no exclusions): 87 at the gate, 88 today. What
changes is the description of the campaign: it contained one protocol violation under §9's own sentence, which the
record states as an order kept and which its §6 does not list. Whether the burn-in grid would have fired, and so
whether the 19 trials and their 18 Sharpes would exist, is not known and is not computed; the grid is not run now
(errata E6 gives the reasons).

**Other statements of the record that depend on it.**

* The opening paragraph (lines 12–13): "what deviated during the campaign is in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and
  E5 and in section 6 below". Incomplete: errata E6 as well.
* §4, the E6 row (line 108): it evaluates E6 on the decision-window grid, correctly; §8's rule also names the burn-in
  grid, on which E6 was never evaluated.
* §6, "Deviations from the plan text, incidents and operational record" (lines 169–225): none of its eight items is
  the missing step. Item 5 (lines 210–215) explains which decision-window grids §2 spends and does not mention the
  same paragraph's "First on the **burn-in**".
* §7, the first bullet (lines 229–231): "a kill fired at E4 (H3a) and at E6 (H3b)" stands in both branches; in the one
  where the burn-in grid fires, E6 fires on the burn-in and no decision-window grid exists.
* §1 (lines 33–43) lists the campaign's 47 validation-reading rows and no burn-in row. That is correct, since none
  exists; the section is silent on the step.

**Where the same statement is repeated.**

* *That §9's order was kept.* `docs/BACKTEST_PROTOCOL.md` §7 (lines 279–280) describes the H3 campaign as the runner "in
  the order of `docs/HYPOTHESIS_H3.md` §9"; E-59 added a sentence there. The module docstring of
  `cts/research/campaign_h3.py` states "The plan (§9, binding order)" as E5 followed by the 18-point grid of a
  surviving variant, with no burn-in step; it is code and is not changed by E-59. `docs/HYPOTHESIS_H3_ERRATA.md` E4
  reports the first dry run as "the plan matched §9", and E5 quotes §9's order with the burn-in step and then describes
  the grid's spending without it; both entries stay as written, and E6 is the correction. Frozen, listed only:
  `docs/HYPOTHESIS_H3.md` §13 (the E-46 row: "the campaign runner for section 9's order with the H3 grid … on the
  burn-in and the decision window").
* *That the burn-in grid was run.* No other file says so. `docs/decisions/h6_proposal.md` §1 item 5 (lines 88–91) and
  `docs/decisions/program_closure.md` §9 item 3 (lines 211–214) state the contrary and flag the line as a slip of
  wording; the proposal's parenthetical and the closing record's item stay as their text, and the closing record's
  E-59 block points here. `docs/decisions/h4_freeze.md` (line 287) has it right: "the H3 burn-in grid not spent before
  H3's freeze".
* *That the campaign's deviations are errata E4 and E5.* `README.md` (the paragraph "Outcome (2026-11-03)": "the
  campaign's two incidents in `docs/HYPOTHESIS_H3_ERRATA.md` E4 and E5") and `docs/BACKTEST_PROTOCOL.md` §7 (line 284);
  E-59 added one sentence to each.

## G2 — 2026-11-09 — §5's "same edge" sentence: three of the four cliffs are on `top_n` 30 → 40, one is on the lookback axis

**Recorded text (§5, the paragraph under the grid table, lines 148–149).**

> The cliffs all sit on the same edge: at every lookback the step from `top_n` 30 to 40 drops the Sharpe by 31–37 % of
> the maximum, and the 1-day row is the weakest throughout.

**What is the case (`docs/decisions/gate_c_h3_evidence/E6.json`, `values.cliffs` and `values.grid_sharpes` of the
`rank_carry_buffered` result; the grid maximum is 1.9025641801514745 at 7/30/20).** The four cliffs, as `lookback /
top_n / entry quantile %`, with the file's digits:

| Cliff | Axis | Net Sharpe, from → to | Drop, as a fraction of the grid maximum |
|---|---|---|---:|
| 1/30/20 → 3/30/20 | **lookback**, 1 → 3 days (the 1-day point is the lower one) | 1.2023 → 1.8441 | 0.3373297926059778 |
| 1/30/30 → 1/40/30 | `top_n` 30 → 40 | 1.2906 → 0.6232 | 0.35075954716005175 |
| 3/30/20 → 3/40/20 | `top_n` 30 → 40 | 1.8441 → 1.1506 | 0.3645102261770887 |
| 7/30/20 → 7/40/20 | `top_n` 30 → 40 | 1.9026 → 1.3051 | 0.3140171086614382 |

Three of the four sit on the `top_n` 30 → 40 edge, one at each lookback and at one of the two quantiles each: the 1-day
row at 30 %, the 3-day and 7-day rows at 20 %. The "31–37 %" of the sentence is the range of those three. The fourth,
33.7 %, is on the lookback axis. Of the six `top_n` 30 → 40 steps of the grid, the other three are below the 30 %
level, computed from `values.grid_sharpes`: 1/30/20 → 1/40/20 **18.6 %** (0.18627…), 3/30/30 → 3/40/30 **23.8 %**
(0.23768…) and 7/30/30 → 7/40/30 **21.4 %** (0.21437…). So the step from `top_n` 30 to 40 does not drop the Sharpe by
31–37 % "at every lookback" without qualification: it does so at one quantile per lookback. Of the grid's 33 adjacent
pairs (12 along the lookback, 12 along `top_n`, 9 along the quantile), these four are the only ones above 0.30. The
sentence's last clause is right: the 1-day row is the lowest of its column at all six columns. The record's own §4 E6
row (line 108) lists the four cliffs correctly, the lookback one first.

**Effect.** None on any value, kill or verdict. E6 fires on any cliff above 30 % of the grid maximum, the plateau score
is 0.690 and the largest drop 36.5 %, as recorded, and T7 fails on both counts. Only the description of where the
cliffs lie was too tidy.

**Other statements of the record that depend on it.** §7, the third bullet (lines 240–241): "its parameter surface has a
cliff at `top_n` 30 → 40 at every lookback (T7)". True as one such cliff at each lookback, at one of the two quantiles,
and silent on the lookback-axis cliff. The opening paragraph ("four adjacent cliffs", line 7) and §5's T7 row (line
127) are correct.

**Where the same statement is repeated.** `docs/decisions/h6_proposal.md` §1 item 6 (line 133): "H3b's decision-window
cliffs sat on the same 30 → 40 step"; §2 (line 178): "H3b's cliffs on `top_n` 30 → 40 at every lookback show thin names
change a result (`gate_c_h3.md` §5)"; §5 (line 285): "with H3b's `top_n` cliff known". These are the proposal's text
and stay; read them as three of the four cliffs. `docs/decisions/program_closure.md` §5 (line 106) has it right ("four
cliffs, three of them on `top_n` 30 → 40"), and its §9 item 7 (lines 220–221) flagged the sentence.
`docs/HYPOTHESIS_H3_ERRATA.md` E5 ("KILL: four cliffs"), `gate_c_h3_evidence/summary.md` and `gate_stdout.txt` ("4
cliff(s)") are correct. No frozen document repeats the sentence: `docs/HYPOTHESIS_H4.md` cites `gate_c_h3.md` §5 for
the determinism check of the grid's centre point and for rule R2's spread only.
