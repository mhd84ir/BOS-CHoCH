# E-71 addendum 4: the Phase-4 controls of the books

Written on 2026-11-12, after the per-coin baselines of Phase 1 completed (409 runs, none evaluated yet) and before
any portfolio run of E-71 exists. `docs/E71_PROTOCOL.md` section 12 names the controls of a book in two half
sentences ("for a book the decision hour moves by 1, 2, 4 and 8 hours"; "for a book the daily weight matrix is
shifted by 30 days or more") and one line ("the per-symbol attribution and the largest month for a book"). This
addendum fixes what they mean, the runs they need and how each is read. It changes no rule of the protocol and of
addenda 1 to 3.

**What had been seen when this was written.** Of E-71's own runs: what addendum 3 lists, and the operational
counters of the 409 per-coin runs (status, fill counts, rejection reasons, the number of closes of each coin, which
as-is runs ended halted). No return, drawdown or Sharpe ratio of any of them. Of the books: nothing of E-71; the
recorded results of the same strategies that the protocol's section 1 discloses as seen.

## 1. The books

The **primaries** are `rank_carry_buffered` and `rank_momentum` (protocol section 11.1), as-is envelope
(`config/risk/h3.yaml`, `config/execution/h3_research.yaml`, exchange step sizes), window `w2002`, the 237-symbol
set. `market_ew` is put through the two calculations of sections 3 and 4 as the reference row: a book that selects
nothing. A book overlay that Phase 3 leaves standing gets the same controls on its own runs.

No control ranks a book or carries it anywhere. H3 and H4 are decided; these controls say how much of a reported
train number of their strategies can be told apart from chance, from one symbol and one month, and from the hour a
decision is acted on.

## 2. The decision acted on late

* **What moves.** The base strategy decides when it decides and on what it knows then. The control hands its target
  weights to the allocator 1, 2, 4 or 8 closes later; the allocator sizes them with the equity and the prices of
  that later close. Nothing of the strategy is recomputed at the later hour. This is the book form of the per-coin
  `lagged` control: the same decision, acted on late.
* **Runs.** The two primaries at the four lags, 1× costs: 8 runs under `E71`, through the overlay runner, each
  beside the Phase-1 run of its book (the same window, envelope and costs).
* **Read.** `S_k`, the annualised Sharpe ratio of the book's hourly equity returns at lag `k` (`S_0` the Phase-1
  run), and for each lag the paired stationary-bootstrap interval of `S_k − S_0` (2,000 replications, seed
  20261017). Flags as in addendum 3: `needs_first_bar` (`S_0 > 0` and `S_1 ≤ S_0 / 2`) and `improves_when_lagged`
  (the lags with `S_k > S_0`, each with its interval).
* A lag run is a control: never a variant of the acceptance rule, never carried forward.

## 3. The weight matrix moved against the returns

* **The calculation.** From a book run's artifacts: `X[i, t]`, the position symbol `i` held during bar `t` valued
  at the close before the bar, over the equity before the bar; `r[i, t]`, the symbol's close-to-close return (0
  where it has no bar); `c[t]`, the fees and the slippage of the fills of bar `t` over the equity before it; and the
  settlement rates `f[i, t]`. The book's return of bar `t` is `Σ X[i, t] · r[i, t] − c[t] − Σ X[i, t−1] · f[i, t]`.
  At a shift of `τ` bars the same `X` and `c` meet `r[i, t + τ]` and `f[i, t + τ]`, rotated end to start. The run's
  exposure, turnover and costs are kept exactly; only what the weights met is moved.
* **Shifts.** Whole days, from 30 days to the series length minus 30 days, so the hour of the day of every decision
  stays what it was.
* **The settlement rates** are read from the funding events of the signal-level `market_ew` run of the same window
  and costs, which holds every name of the universe; a rate that run did not log is taken as 0.
* **The tie.** At zero shift the calculation is compared with the book's own equity returns, with addendum 3's two
  bounds (a Sharpe gap of at most 0.02, a correlation of at least 0.999). A book that does not tie is reported `not
  tied` and its share is not read.
* **Reading.** The share of the shifts whose Sharpe ratio is at least the unshifted one; `timing` at 0.05 or below,
  `not distinguishable` above. Two limits are stated with the number. The names change over the window (the
  screen of `config/universe_screen.json` lists 3 names in March 2020, 24 in May 2020 and 40 from November 2020 on,
  237 different symbols over all the months of the file), so a weight moved to another date can sit on a symbol that has no bar there, not
  yet listed or already gone, and earns nothing: a shifted book is thinner than the real one, which favours the real
  one. And the shifts are not independent draws. A small share is therefore weak evidence of timing, and a large
  one is strong evidence of none.

## 4. No single symbol or month

From the per-symbol attribution of `cts/research/e71_book_rule.py` (it must reproduce every bar's change of equity
within one cent): for each primary and for `market_ew`, the five symbols with the largest absolute share of the net
result and their shares, the Sharpe ratio with each of those five left out, the calendar month with the largest
result and the Sharpe ratio without it, and the month with the smallest and the Sharpe ratio without it. Flagged: a
book whose Sharpe ratio changes sign when one symbol, or one month, is left out.

## 5. Where the numbers come from

`scripts/experiments/e71_phase4.py` reads the completed attempts the launcher's log names and adds three tables to
`controls.json`: `book_lagged`, `book_shift_null` and `book_attribution`. A row whose runs are not all complete says
`incomplete` and names them.

**Added 2026-11-13, before any portfolio run of E-71 was evaluated.** A subagent that was given the code of the book
controls and this addendum, and no result, reviewed them and reported no defect. Its question about the thinner
shifted books is answered with a number: the `book_shift_null` table also reports `unmet_share`, the share of the
gross the book held that lies on a bar its symbol does not have, as the book ran (`realised`) and on average over
the shifts (`null_mean`). It describes the first limit of section 3 and changes no reading: a shifted book keeps the
real book's costs whole while that share of its weights earns nothing, so the larger `null_mean` is, the weaker a
small share of shifts is as evidence of timing.

**Added 2026-11-13, after the first reading of the `book_shift_null` and `book_attribution` tables on the Phase-1
books, and before any book overlay or book lag run was read** (the twelve overlay runs were in progress; none had
been opened). Two things were found, and they are told apart here because one is a correction of the measuring code
and the other is not.

1. *A correction.* The per-symbol attribution left the equity of `rank_carry_buffered` and `rank_momentum` by up to
   1.09 USD at a bar (the bound is one cent), on seven days only, summing to nothing: 2022-02-26 to 2022-03-01 and
   2022-04-01 to 2022-04-03, the two holes in the klines of 45 symbols that `docs/DATA_NOTES.md` lists. The engine
   takes a settlement that falls in a hole of a symbol's klines from the equity at that symbol's first bar after the
   hole; `cts/research/e71_book_rule.py` booked it at the close of the book that holds its nominal instant. The
   attribution now books it where the engine charges it and reproduces every bar of both books to 2e-12 USD. The
   rate matrix of section 3 places such a settlement the same way. `tests/test_e71_book_controls.py` has the case
   (two coins, a hole in one, a settlement inside it). The one-cent bound stays as it was.
2. *Not a correction: the reference book does not cover the carry book.* Section 3 takes the settlement rates from
   the signal-level `market_ew` run. For `rank_momentum` the calculation ties (1.77 against the engine's 1.76). For
   `rank_carry_buffered` it does not (2.39 against 2.77): that run did not hold, at every settlement, every name the
   carry book held, and funding is where a carry book earns. By section 3 the book is `not tied` and its share is
   not read, and that stays the reading of the control as it was fixed. Beside it, and labelled as added afterwards,
   the table carries the same control with the rates the book's own run logged put before the reference book's
   (`with_own_rates`). It is a description, read with that label; no verdict of this addendum is replaced by it.
