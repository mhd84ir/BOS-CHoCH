# Decision — the BOS/CHoCH line is closed (2026-10-18)

**Decision (the user, 2026-10-18):** no further hypothesis family built on the BOS/CHoCH structure
rule is pre-registered or run. Family H1 stands as a failed hypothesis (`docs/decisions/gate_c.md`);
the H2 draft (`docs/HYPOTHESIS_H2.md`) is withdrawn before its freeze and kept as the record of its
design and of the train-split calibration that motivated this decision. The test split stays locked
and has never been opened. The next step is a new family on a different source of return
(`docs/decisions/next_family_proposal.md`).

## 1. Evidence

| Window | Rule | What was measured | Result |
|---|---|---|---|
| validation 2024-02 → 2025-05 (16 months), H1 campaign, 37 registered trials | H1a / H1b at the Phase-1 envelope (1,000 USD unit on 2,000 USD, 15 % permanent halt) | the pre-registered gate | **FAIL** both variants: 27 / 26 closed trades (T4 ≥ 100), net Sharpe 0.15 / 0.28 vs buy-and-hold 0.60 (T6), CIs [−1.56, 1.84] / [−1.49, 1.96] (T1), DSR p = 1.0 (T2), drawdown p95 36 % / 33 % of capital (T9); every non-flat run halted between 2024-05 and 2024-08 |
| train 2020-02 → 2024-01 (4 years), H2 calibration, 8 train-only runs, no validation bar read | the same rule at 1h with every discretionary limit disabled | the rule's own profile per unit of notional | net Sharpe 0.19 / 0.25 with CIs [−0.73, 1.13] / [−0.70, 1.23]; maximum drawdown 111 % / 130 % of the unit; 66 / 55 closed trades per year (73–87 projected on the validation split); costs 72 % / 38 % of gross PnL; buy-and-hold 0.55 and Donchian 20/55 0.87 on the same window |
| train, 30m and 15m | the same rule at finer bars | trade count and sign of the gross Sharpe | enough trades (164–371 projected) but negative before costs at 30m (−0.50 / −0.31) and flat before costs at 15m (−0.08 / −0.05) with costs at 2.0–2.6 × gross PnL |

Two independent windows show the same picture: a small positive edge at 1h that is not
distinguishable from zero, below passive long exposure and below a plain breakout rule, with a
drawdown profile that confines the position to about 10 % of capital under the pre-registered 25 %
budget. The H1 halt explains the *shape* of the validation result (flat for most of the split); it
does not explain the absence of edge, which the unconstrained train runs reproduce.

## 2. What the envelope question answered without spending validation trials

The H2 sizing rule, applied to the train calibration, gives a 200 USD unit (10 % of capital): at
that size the halt would not have fired on the train split and the T9 budget would just hold. At
the H1 size the same paths draw down 55 % and 65 % of capital. So the H1 envelope was wrong for
this rule by a factor of five in size, and the rule remains unattractive at the right size. That is
the finding; it cost eight train-only trials and no validation trial.

## 3. Power, stated plainly

On the 11,664-hour validation split the standard error of an annualised Sharpe is about 0.87, so
the pre-registered criteria T1, T2 and T11 require a net Sharpe above roughly 1.7, 2.5 and 2.1
respectively. No realistic single-asset rule passes them on sixteen months of hourly data. This was
already true for H1 and would have been true for H2; it is the main design input for the next
family (breadth and calendar time, `docs/decisions/next_family_proposal.md` §1).

## 4. What is kept

The platform (data layer, silver store, structure engine at Pine parity, strategy and allocator
interfaces, the fail-closed risk engine and approval ledger, the fill simulator, the trial registry,
the statistics and the gate), the protocol documents, the locked splits and the untouched test
split, and the registry count: every validation-reading trial of H1 (37) keeps counting in the
deflation of every later family (H2 draft §8, rule R1).

## 5. Open items carried forward

1. The 37 H1 trials exist only in `docs/decisions/gate_c_evidence/registry_export.json` (the
   Stage 4 registry was deleted with its worktree); they must be restored into the project registry
   before any new family's first validation-reading run (H2 draft §13, E-36).
2. Two analytics facts (H2 draft §12.4): the 1× leverage cap resized the opening leg of every
   reversal in H1 (median 853 USD instead of 1,000), and the per-trade expectancy statistic is a
   mean of ratios; both to be fixed in the analytics before the next family's E2.
3. The DSR variance rule (R2: full-window trials only) and the family-independent count (R1)
   should become the program's rules, pre-registered in the next family's document.
4. The train split has now been examined for this rule and its baselines; for any later family it
   is disclosed as seen (buy-and-hold and Donchian 20/55 on 2020-02 → 2024-01 are known).

## 6. Not decided here

Whether the structure engine is used for anything else (the Pine indicator keeps its own value as
a charting tool and the Python port keeps its parity tests); whether BTC trend-following baselines
are promoted to a family of their own (the proposal recommends against it as the main line, for
reasons of power and of having looked at them).
