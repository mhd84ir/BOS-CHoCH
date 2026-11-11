# Errata to `docs/decisions/gate_c.md` (Gate C of family H1)

`docs/decisions/gate_c.md` is the record of the decision of 2026-10-17 and **is not edited**, and neither is any file
of its evidence directory, `docs/decisions/gate_c_evidence/`. **The decision stands — FAIL for both variants, H1a
`leg_following` and H1b `bos_entry_choch_exit`, both killed at E1 — and so does every number of the gate**: rule R1's
count was 37 validation-reading trials of H1 at the gate and is 88 across the program today, and the test split stays
locked. This file records, dated, the statements of the record that are wrong as written: the recorded text, what is
the case, the effect, and where the same statement is repeated. Files that are frozen or are records of their own date
are listed there and not edited. Line numbers are those of the files on main at `0b03fe9`, the commit E-68 started
from.

Who found what, and when. The quality audit of 2026-11-10 (`docs/QUALITY_AUDIT.md`, finding D4, from a link check over
every tracked `.md`; remaining work item 10) found three image links in the evidence that point to no file, and left
the erratum to the owner. On 2026-11-11 the owner said «کار های باقی مانده را انجام بده تا تمام شود» ("do the
remaining tasks until it is finished") after the orchestrator session had listed this erratum as one of the two items
left (relayed by the orchestrator session). Task E-68 wrote this file, checking each statement against the committed
sources and the history; nothing was run, no image was produced, no market data was read and no registry was written.

## G1 — 2026-11-11 — three tear sheets of the evidence link a PNG that was never committed

**Recorded text (the last line of three tear sheets of `docs/decisions/gate_c_evidence/`).**

> `s4-base-buy_hold-1x.md`, line 75: `![tear sheet](s4-base-buy_hold-1x.png)`
>
> `s4-base-donchian_20_55-1x.md`, line 76: `![tear sheet](s4-base-donchian_20_55-1x.png)`
>
> `s4-base-tsm_12_1_long_short-1x.md`, line 75: `![tear sheet](s4-base-tsm_12_1_long_short-1x.png)`

Each link says that the image of its tear sheet lies beside it. The record's evidence row (`gate_c.md`, line 21) lists
the directory's contents as "summary, E0–E7 JSON, gate inputs, gate report, registry export, tear sheets".

**What is the case.** The three images are not in the tree and never were.

* **Never committed.** `git log --all` over each of the three paths, and over any path ending in its file name, lists
  no commit. The directory was added in one commit, `08db87f` ("Gate C decision: FAIL for both H1 variants", 2026-10-17,
  22 files), and has not changed since: it holds 21 files, of which two are images, `s4-h1a-1x.png` (114,764 bytes) and
  `s4-h1b-1x.png` (113,003 bytes), the only two PNGs in the repository's history. The tear sheets of H1a and H1b link
  them, at line 76 of `s4-h1a-1x.md` and of `s4-h1b-1x.md`, and those two links resolve. No ignore rule kept the three
  out: the `.gitignore` of `08db87f` ignores `/output/` and `/artifacts/`, not the evidence directory or `*.png`. So
  the three were not copied into the evidence when it was assembled.
* **Why the links exist.** `cts/analytics/tearsheet.py::write_tearsheet` writes the PNG of a run (`render_png`) and then
  the markdown, whose last line links that PNG by name (`png_name=png.name`). `scripts/experiments/run_e1_to_e7.py`
  wrote one such pair for each 1× run into `<artifacts-dir>/experiments/tearsheets/` (lines 79 and 129–137): the seven
  1× runs of `gate_c.md` §3, H1a, H1b and the five baselines. The evidence holds five of the seven markdown files and
  two of the seven images. The tear sheets of `s4-base-flat-1x` and `s4-base-tsm_12_1_long_flat-1x` were not copied in
  either form, and no file links them; their headline numbers are in `gate_c.md` §3 and in `summary.md` (lines 21–22),
  so nothing that is linked is missing for them.
* **What the image held, and what the markdown holds without it.** `render_png` draws four panels from the run's
  per-bar series: the equity net and gross, the drawdown as a fraction of the peak, the histogram of hourly simple
  returns, and the autocorrelation to 168 lags. Every number of the three tear sheets is in their markdown, complete:
  the headline table (final equity, net and gross PnL, Sharpe naive, Lo-adjusted and gross, Sortino, Calmar, the
  maximum drawdown, costs, trades, exposure, worst hour and day, VaR and ES, funding), the bootstrap intervals and the
  drawdown bootstrap, the tables by direction and by regime, the autocorrelation at seven lags and the Ljung–Box
  statistics. What only the image showed is the shape of the paths: when the equity rose and fell and how the drawdown
  reached the 15 % halt. The halt dates of the three runs are in `gate_c.md` §3 (2024-07-05, 2024-07-06 and
  2024-05-01).
* **Could they still be produced.** Not from what is committed. The evidence keeps each run's aggregated metrics
  (`runs.json`, 29 entries with `cost_multiplier`, `metrics`, `reused`, `strategy_id` and `trial_id`) and no per-bar
  series, so the panels cannot be redrawn from it. The run directories the tear sheets name (`artifacts/runs/s4-base-…`)
  are not in the main checkout: on 2026-11-11 its `artifacts/runs/` held two directories,
  `audit-buy_hold-validation-nohalt` and `audit-rank_carry-burnin-2020H2`, and it had no `experiments/tearsheets/`.
  Running the three baselines again would read H1's validation split, which the family guards refuse since E-60 (H1 is
  decided FAIL in `config/family_decisions.json`), and would be three new validation-reading trials under rule R1 if it
  were not refused. E-68 runs nothing, and no image is made.

**Effect.** None on the decision or on any number of the gate or of the record. No kill, gate test or count reads a
tear sheet's image: the kills read the E1–E7 results (`E*.json`), the gate reads `gate_inputs_*.json` and writes
`gate_report.json`, and the numbers of `gate_c.md` §2–§3 are those of `summary.md` and the markdown tear sheets, which
are complete. FAIL for both variants stands; the 37 H1 trials of the gate stay in the registry and count (rule R1 has no
exclusions), and a fresh registry counts 88 / 275. What changes is the description of the evidence: three of its
five tear sheets link an image the directory does not hold, and the directory holds five of the campaign's seven 1×
tear sheets.

**Other statements of the record that depend on it.**

* `gate_c.md`, the evidence row (line 21): "tear sheets". True of the five markdown files and the two images that are
  there; read it as those, without the three images and without the tear sheets of the flat and the long/flat
  baselines.
* No other statement of `gate_c.md` cites a tear sheet or an image: its §2–§3 numbers come from the summary and the
  markdown, which are complete.

**Where the same statement is repeated.**

* *That the evidence holds the tear sheets.* The commit message of `08db87f` ("evidence copies under
  docs/decisions/gate_c_evidence/ (summary, E0-E7 JSON, gate inputs and report, registry export, tear sheets)"); a
  commit, listed only. `docs/BACKTEST_PROTOCOL.md` §6 (line 296: the tear sheet is "markdown and PNG per run") and §7
  (lines 302–305: the runner writes "tear sheets") describe what the code writes into a run's artifacts, which is so;
  they say nothing of the evidence copy.
* *That an image exists for a tear sheet of the evidence.* `docs/decisions/status_audit_2026-10-23.md` (line 17) cites
  "`s4-h1a-1x.md`, `s4-h1b-1x.md` and the `.png` tear sheets (drawdown panel)": those two images exist, and the
  statement is right. A record of its date, listed only.
* *Where the broken links are.* `docs/QUALITY_AUDIT.md` D4 gives the place as `s4-base-*.md:75`. That is the line of
  two of the three; the link of `s4-base-donchian_20_55-1x.md` is at line 76, the file's last, as G1 quotes it.
