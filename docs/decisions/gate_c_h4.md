# Gate C decision — hypothesis family H4 (`rank_momentum` on the 237-symbol USDT-M perpetual set, 1 h)

**Decision: FAIL.** The decision run of the one pre-registered variant, `h4-h4a-1x` (`rank_momentum`, the primary
configuration, 1× costs), passed E0, E2, E1, E3 and E9 and **fired E8 (concentration)**: the three largest per-symbol
nets — TRBUSDT, AXSUSDT, SOLUSDT — are **67.1 % of the net PnL**, above the pre-registered 50 % level. Under
`docs/HYPOTHESIS_H4.md` §9's order a kill on the decision run spends nothing further: no baseline re-run, no cost re-run,
no grid, no inverted run. `scripts/acceptance_gate.py --hypothesis docs/HYPOTHESIS_H4.md --hypothesis-id H4` prints FAIL
and exits 1 (`gate_c_h4_evidence/gate_stdout.txt`, `gate_report.json`): T1 and T8 fail on the run as well. Under §11 this
is a **FAIL**: H4 is closed after **one validation-reading trial**, Stage 5 and the paper-trading path of §11 are not
unlocked, and the test split stays locked. The second variant, H4b `rank_momentum_buffered`, had been killed on the
family's burn-in grid before the freeze (`docs/decisions/h4_freeze.md` A2; §9) and spent nothing. Nothing in
`docs/HYPOTHESIS_H4.md` was edited: the document is byte-identical to its freeze (`config/preregistration_h4.json`); no
errata entry was needed (section 6).

| Item | Value |
|---|---|
| Campaign | 2026-11-04T22:57:31Z (launch) → 23:45:47Z (the one row closed); trial prefix `h4`; 1 registry row, `completed`; the gate was run by the orchestrator on 2026-11-06 |
| Code | commit `b67f780` (the merge of the H4 freeze, PR #26; the frozen document at `fb4f44d`, its record at `402f953`, tag `h4-frozen`), a clean detached worktree (`.claude/worktrees/h4-decision-run1`; the row's `git_sha` is `b67f780…` without `-dirty`), the main checkout's interpreter (Python 3.13.16, `macOS-27.2-arm64`), `PYTHONPATH` set to the worktree |
| Command | `scripts/experiments/run_h3_campaign.py --window decision --hypothesis-id H4 --registry <main>/state/trials.db --data-dir <main>/data --artifacts-dir <worktree>/artifacts` with the twenty `--adopt base-<b>-<m>x=h3r2-base-<b>-<m>x` arguments (`campaign_logs/dry_run_2026-11-04.txt` first, then `campaign_stdout_2026-11-04.txt`), launched in its own process session (H3's errata E5) |
| Data | the program data store of the main checkout, `data_manifest_hash` `6a65117b…` (the H3 decision campaign's) |
| Window | the §8.1 decision window 2021-02-01T00:00:00.000Z → 2025-05-31T23:59:59.999Z: 37,944 hourly bars, 1,581 decision days, split `train+validation`, `reads_validation = 1`, warm-up 8,760 bars |
| Universe, costs, envelope | H3's unchanged (§1.1, §3, §7): the 237-symbol set, `top_n 30`; `config/execution/h3_research.yaml` at 1× (`27776295…`), exchange step sizes on; `config/risk/h3.yaml` (`50a66f00…`); strategy config `35c82254…` |
| Baselines | the twenty H3 rows `h3r2-base-*` adopted (`docs/HYPOTHESIS_H4.md` §5; no new read); the `naive_momentum` twin was never spent (§9: baselines only for a survivor of E1–E3, E8, E9) |
| Bootstrap | stationary, 2,000 replications, seed 20261017, block 16 (automatic 2.1 → the minimum 16) |
| Registry | **88 validation-reading trials of every family after the campaign** (rule R1: 87 before it, this row); H4 has spent **1 of its 60** |
| Evidence | `docs/decisions/gate_c_h4_evidence/`: `summary.md`, `E0.json`, `E1.json`, `E2.json`, `E3.json`, `E8.json`, `E9.json`, `gate_inputs_rank_momentum.json`, `gate_report.json`, `gate_stdout.txt`, `runs.json`, `h4_analysis_h4a-1x.json`, the runner's registry export (`registry_export.json.gz`, 206 rows), the campaign's stdout and dry-run logs, the compression log and the orchestrator's watcher scripts and event timeline (`campaign_logs/`, `orchestrator_scripts/`), and the export script of the bootstrap file |
| Bootstrap file | `config/registered_trials_h4_decision_2026-11-04.json`: the row as stored (nothing stripped), imported at bootstrap like every `config/registered_trials_*.json`, so that a fresh registry's `count_all()` is 88 |

## 1. Trials spent

| Purpose | Count | Trials |
|---|---:|---|
| research (decision run) | 1 | `h4-h4a-1x` |
| baseline | 0 | the twenty H3 rows adopted spend nothing; the `naive_momentum` twin was not reached (§9: spent only for a survivor of E1–E3, E8, E9) |
| cost_sensitivity, plateau, inverted_signal | 0 | not reached |
| **Total of this campaign** | **1** | |
| **H4, all purposes** | **1 of 60** | H4b spent nothing (killed on the burn-in grid before the freeze, sheet A2) |

Rule R1's count is **88**. §9 planned 8 trials without a grid and 27 with one for this path (N 95 / 113 / 114); the
early kill left `N` at 88 for whatever follows, and T2's threshold for every later family stays at 0.05 until the count
passes 100.

## 2. E0 — harness sanity: PASS

The funding identity of the decision run: two settlements per named symbol recomputed from the raw funding file
(BTCUSDT, ETHUSDT and the alt with the most in-position settlements), **0 mismatches over 64,102 settlements**; the
decomposition ties to `metrics.json` to the cent (`E0.json`). The hand check on `btc_buy_hold` had passed on the adopted
row `h3r2-base-btc_buy_hold-1x` (`docs/decisions/gate_c_h3.md` §2). The look-ahead, determinism and PnL-identity tests
are the CI suite of `b67f780`.

## 3. Headline numbers of the decision run (`h4-h4a-1x`, 1×)

Hourly simple returns on the portfolio equity curve, 37,944 periods, 10,000 USD research scale.

| Sharpe (net) | gross Sharpe | 95 % CI (T1) | net return | max DD | closed symbol-trades | full-book days | fills | fees / slippage (USD) | funding received / paid (USD) | price PnL (USD) | net PnL (USD) |
|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|
| **0.702** | 0.991 | **[−0.253, 1.665]** | +16.16 % | 9.69 % | 3,602 | 1,574 of 1,581 | 13,042 | 460.84 / 225.24 | 1,336.67 / 769.29 | +1,509.25 | +1,615.79 |

Net funding received +567.38 USD (35.1 % of the net; the book paid at 47.1 % of the settlements it was held through,
below E3's 50 %); turnover 26.6 book-turns per year; expectancy as a ratio of sums 0.29 % of entry notional against a
1× round trip of 0.12 %. Net PnL by calendar year: 2021 +717, 2022 +265, 2023 +262, 2024 +109, 2025 (five months)
+263 USD (Sharpe 1.66 / 0.56 / 0.45 / 0.20 / 1.09). The envelope never halted or stopped the book; the §7.4
BTC-equivalent factor reached 21.3 % against its 10 % cap (scale-downs recorded), the net-drift cap's maximum 6.5 %.

## 4. Kill experiments (`docs/HYPOTHESIS_H4.md` §8; `summary.md`)

| Experiment (kill criterion) | H4a `rank_momentum` |
|---|---|
| **E0** harness sanity | pass — 0 funding-identity mismatches over 64,102 settlements; the decomposition ties to the cent |
| **E2** net Sharpe ≤ 0, or gross − net > 0.5, or expectancy (ratio of sums) below the round-trip cost | pass — net 0.702, gross 0.991 (gap 0.288), expectancy 0.29 % vs 0.12 % |
| **E1** < 100 full-book decision days or < 500 closed symbol-trades | pass — 1,574 full-book days (rule `exactly_k_per_leg`, k = 6), 3,602 closed symbol-trades |
| **E3** (H1's reading) funding paid > 50 % of gross PnL, or net funding paid > 0 and paying at ≥ 50 % of settlements | pass — the book received net funding (+567.38 USD; received 1,336.67, paid 769.29); paying share 47.1 % |
| **E8** top-3 per-symbol nets > 50 % of net, or net − top3 ≤ 0 | **KILL** — top three TRBUSDT, AXSUSDT, SOLUSDT = 1,084.85 of 1,615.79 USD, **67.1 %**; net without them +530.95 USD; HHI 0.012, 81.5 effective names, 92 symbols positive / 96 negative |
| **E9** forced-closed names' signed contribution > 25 % of \|net\|, or net − contribution ≤ 0 | pass — contribution −20.43 USD (−1.3 %); one forced close (BNXUSDT) |
| **E4, E5, E6, E7** | not reached: §9 spends the baselines, the cost re-runs, the grid and the inverted run only for a variant that survives E1–E3, E8 and E9 |

The campaign order of §9 was kept: E0 → the decision run → E2 → E1 → E3 → E8 → E9 → stop at the kill.

## 5. Acceptance criteria against the frozen thresholds (`gate_report.json`)

| # | Criterion | Frozen threshold | Value → result |
|---|---|---|---|
| T1 | bootstrap 95 % CI for Sharpe, lower bound | > 0 | [−0.253, 1.665] → **FAIL** |
| T2 | DSR p-value | < 0.05 (N = 88 ≤ 100) | not evaluated (E7 not reached) → blocks |
| T3 | PBO | not applicable on the defaults path | not applicable |
| T4 | full-book decision days and closed symbol-trades | ≥ 100 and ≥ 500 | 1,574 / 3,602 → pass |
| T5 | cost sensitivity | Sharpe(2×) ≥ 0.5 × Sharpe(1×), Sharpe(3×) > 0 | not evaluated (cost re-runs not spent) → blocks |
| T6 | baseline superiority vs `market_ew` and `naive_momentum` | — | not evaluated (the twin not spent) → blocks |
| T7 | plateau over the 18-point grid | > 0.8; no cliff > 30 % | not evaluated (grid not spent) → blocks |
| T8 | regime slices, market **and** funding families | ≥ 3 of 5 market regimes ≥ 0, none < −0.5; funding regimes both ≥ −0.5, one ≥ 0 | market BEAR_HIGH_VOL **−3.85**, BEAR_LOW_VOL 2.34, BULL_HIGH_VOL **−0.49**, BULL_LOW_VOL 3.05, SIDEWAYS 0.81; funding HIGH 0.88, LOW 0.56 → **FAIL** (market rule: a regime below −0.5) |
| T9 | max-drawdown bootstrap p95, both readings | < 25 % of capital | 16.67 % (USD PnL additive), 14.16 % (returns compounded) → pass |
| T10 | inverted-signal sanity | — | not evaluated (not spent) → blocks |
| T11 | minimum backtest length | ≤ 37,944 h | not evaluated (E7 not reached) → blocks |
| T12, T13 | walk-forward; test split | Gate D; opened once | deferred |

The kill at E8 ends the campaign on its own; T1 and T8 fail on the run as well. **The funding family of T8 was
evaluated** for the first time on a momentum run — every in-window day labelled (`HIGH_FUNDING` 16,249 bars in force,
`LOW_FUNDING` 21,695, `UNKNOWN` 0; `median_key funding_per_day`), the mechanism of the sheet's A6 working as the freeze
described it (`docs/HYPOTHESIS_H4.md` §4.2).

**On E8.** The pre-registered reading (§8, audit item 3): a result in which three names carry more than half of the
net is a bet on those names, not on the cross-sectional rule. The burn-in had shown the same shape on six months of 2020
(the top three names 73.9 % of H4a's net on the twelve-month campaign, `docs/HYPOTHESIS_H4_calibration/campaign_e52.txt`;
§12.2 recorded it as the family's main risk) and the decision window confirmed it on 4.3 years with other names
(TRB, AXS, SOL). The book was not concentrated by position (HHI 0.012, 81.5 effective names): the concentration is in
the outcomes, not in the holdings — a few large winners among 188 names traded.

## 6. Deviations from the plan text, incidents and operational record

1. **None in the pre-registered procedure.** The campaign ran from a clean checkout of the tagged freeze, in §9's order,
   with the adoption of the twenty H3 baseline rows exactly as §5 and the sheet's A3 pre-registered (their rows were
   read and never written to; `cts/research/campaign_h3.py`, the freeze's commit `9973bfb`). No pause, no crash, no
   restart: 48 minutes of wall-clock from launch to the last row (`campaign_logs/watcher_events.txt`). No errata entry
   is needed and `docs/HYPOTHESIS_H4_ERRATA.md` is not created.
2. **The adopted rows' artifacts.** The twenty `h3r2-base-*` run directories were linked into the campaign's
   `artifacts/runs/` from the H3 campaign's directory; their `per_bar.csv` and `audit.jsonl` are gzip-compressed
   (`docs/decisions/gate_c_h3.md` §6 item 4) and were read through the transparent `.gz` reading of the freeze
   (`cts/backtest/result.py::open_artifact_text`, sheet D5) — no file of theirs was changed (the adoption `new_reads 0`).
3. **The decision run's files compressed after the campaign.** `per_bar.csv` (587,307,483 bytes) and `audit.jsonl`
   (525,243,085 bytes) of `h4-h4a-1x` were gzipped on 2026-11-06 after the campaign and the gate were complete, each
   verified by SHA-256 before the original was removed (`campaign_logs/RUN_GZIP_LOG.txt`). The run directory (fills,
   funding, decisions, allocations, equity, `metrics.json`, the compressed tables; about 0.1 GB) stays on the machine
   under `.claude/worktrees/h4-decision-run1/artifacts/runs/` and is not committed.
4. **Labels in the machine output.** `summary.md`'s header line reads "28 base trials (8 new, 20 adopted)" — the plan,
   of which one trial ran; the gate's T2 line prints "count 88" with `not evaluated`, since E7 was not reached.
5. **The gate was run after the campaign** by the orchestrator (2026-11-06) from the campaign's checkout against the
   program registry with `require_consistency` on (every run directory under the campaign's artifacts has a registry
   row; the twenty adopted directories are H3's rows).

## 7. What this means and what comes next (`docs/HYPOTHESIS_H4.md` §11)

* H4 is a **failed hypothesis** on the decision window under the pre-registered system: the kill of E8 fired on the
  first and only run. The thresholds are not loosened; no baseline is run post hoc; the test split is not opened; no
  paper-trading period is started (Option A needed an INCONCLUSIVE with T7 and T10 passing).
* **No baseline inherits the protocol.** The adopted H3 baselines' T1 intervals all include 0 (`docs/decisions/gate_c_h3.md`
  §7); the `naive_momentum` twin was never run on the decision window and no comparison with it exists.
* **What the one run did establish**, as pre-registered diagnostics and nothing more: the momentum book traded enough
  (T4), paid less in costs than its gross (E2) and collected rather than paid funding on net (E3), stayed inside the
  envelope (T9, max DD 9.7 %), did not lean on delistings (E9), and lost in both high-volatility regimes (T8) — and its
  net PnL came from three names (E8), as the burn-in had warned.
* **The program after four families:** H1 FAIL (Gate C), H2 withdrawn, H3 FAIL (E4/E6/E7), H4 FAIL (E8). Rule R1's
  count is **88**; a fifth family would start there and cross 100 inside any campaign with a grid (T2 at 0.01). Open to
  the user: pre-register a fifth family (a different mechanism; anything derived from H3's or H4's decision-window
  results is a post-hoc family on its own window and is not offered), or stop the family search here. H4 has 59
  unused slots, which stay unused.
