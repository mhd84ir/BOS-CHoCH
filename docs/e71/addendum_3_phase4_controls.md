# E-71 addendum 3: the Phase-4 controls of the Phase-1 primaries

Written on 2026-11-12, while the per-coin baselines of Phase 1 are running and before their evaluation
(`scripts/experiments/e71_evaluate.py`) has been run once. `docs/E71_PROTOCOL.md` section 12 names the controls; this
addendum fixes what the protocol left open: which runs they are applied to, the runs they need, how each is read,
and the bounds inside which the calculation of the random-entry control may be read at all. It changes no rule of
the protocol and of addenda 1 and 2.

**What had been seen when this was written.** The smoke run, the three identity references (their hashes and
metrics against the recorded rows), the launcher's progress counters, and the headline numbers of one per-coin run
that was opened to check the shape of its artifacts
(`e71-p1-coin-bos_choch.leg_following-BTCUSDT-w2009-asis-1x`: net result, drawdown, the halt, the fill count). No
signal-level result, no pooled series and no other coin had been read.

## 1. The primaries

A **primary** is a per-coin strategy of Phase 1 on the nine voting coins, primary window (`w2009`, 2020-09-01 to
2023-01-31), **signal-level envelope**, read as the pooled equal-weight series of protocol section 8.1. There are six
(`bos_choch/leg_following`, `bos_choch/bos_entry_choch_exit`, `donchian_20_55/long_short`, `tsm_12_1/long_short`,
`tsm_12_1/long_flat`, `buy_hold`), each at 1× and 2× costs. The as-is runs are not put through these controls: what
they measure is the envelope's halts, which Phase 1 reports as such. The stress set does not vote here either.

Phase 1 ranks nothing (protocol section 8.5) and neither do the controls: no primary is carried anywhere because of
what a control says. The controls say how much of a primary's reported number can be told apart from chance, from
one coin, from one month, and from the first bar after a signal.

The controls of a **book** (the decision hour moved, the daily weight matrix shifted) need the book's artifacts and
are fixed in an addendum of their own before the portfolio baselines are evaluated.

## 2. The lagged signal

* **Runs** (`docs/e71/run_manifest_phase4.json`, step `lag`): the `lagged` control of `cts/strategies/overlays.py`
  on the five primaries that have a signal, at 1, 2, 4, 8 and 24 bars, on the nine voting coins, signal-level, 1×:
  225 runs under `E71`. `buy_hold` has no signal to delay.
* **Read pooled**, never coin by coin: `S_k`, the annualised Sharpe ratio of the pooled series at lag `k` (`S_0` is
  the primary itself), and for each lag the paired stationary-bootstrap interval of `S_k − S_0` (2,000 replications,
  seed 20261017).
* **Flags.** `needs_first_bar`: `S_0 > 0` and `S_1 ≤ S_0 / 2`. `improves_when_lagged`: the lags with `S_k > S_0`,
  each with its interval, so that a point estimate inside its own noise is told from one that is not.
* A lag run is a control. It is never a variant of the acceptance rule and is never carried forward.

## 3. Random entries at the same exposure

`cts/research/e71_shift_null.py`. For each primary at each cost multiplier, every coin's position path is laid over
that coin's returns rotated by every offset from 720 hours to the series length minus 720, all coins by the same
offset; the statistic is the pooled Sharpe ratio; the result is the share of the offsets at which it is at least the
unshifted one.

* **The tie.** The calculation follows the simulator's arithmetic but has only closes: it takes a bar's open as the
  previous close, clamps no fill, and values funding at the close. At zero shift it is compared with the engine's own
  series of every coin. A coin **ties** when the two annualised Sharpe ratios differ by at most **0.02** and the two
  series correlate at least **0.999**. A primary with a coin that does not tie is reported `not tied` and its share
  is not read.
* **Reading.** `timing`: the share is at most 0.05. `not distinguishable`: anything above. `buy_hold` has no timing
  to find and is the reference row: its share shows what a path with nothing to say gives under this control.
* A share is not a p-value of the strategy: the shifts are not independent draws, and six primaries are read. It is
  reported as the share it is.

## 4. The engine cross-check of the shift calculation

The tests check the calculation against the engine to 1e-9, at zero shift and on synthetic bars rotated the same
way (`tests/test_e71_shift_null.py`, `tests/test_e71_phase4.py`). On real bars the protocol asks for about fifteen
engine runs of a seeded replay:

* **Runs** (step `replay`): the `replay` control holds the position path of
  `bos_choch/leg_following` (signal-level, 1×) on the first coin of each tier (BTCUSDT, ATOMUSDT, ZILUSDT), moved by
  five shifts drawn once (`random.Random(20261017).sample(range(720, 21192 − 720 + 1), 5)`, sorted: 1713, 4702, 6707,
  9911, 15067): 15 runs under `E71`, each through the engine on the coin's own bars.
* **Read.** For each run: the tie of the calculation on the path the run held (section 3's bounds), and the gap
  between the run's Sharpe ratio and the calculation's shifted result of its source at the same shift. Moving the
  path and rotating the returns are the same thing except at the two seams, where one trade may be cut; the gap is
  to be at most **0.10**.
* If a replay run fails either bound, section 3's shares are reported as not validated on real bars and are not
  read.

## 5. No single coin or month

For each primary at each cost multiplier: the pooled Sharpe ratio with each coin left out (nine values) and with
each calendar month of the window left out (29 values). Flagged: a primary whose pooled Sharpe ratio changes sign
when one coin, or one month, is left out.

## 6. Where the numbers come from

`scripts/experiments/e71_phase4.py --artifacts-dir A --out docs/e71/evidence/phase4` reads the completed attempts
the launcher's log names and writes `controls.json`. A row whose runs are not all complete says `incomplete` and
names them; nothing is estimated from a part.
