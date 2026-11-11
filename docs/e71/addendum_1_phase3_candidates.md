# E-71 protocol, addendum 1: the Phase-3 candidates

**Status: WRITTEN BEFORE ANY E-71 RUN (2026-11-12).** `docs/E71_PROTOCOL.md` section 11.1 requires that an addendum
with every Phase-3 candidate is committed before the first Phase-3 run. This one is committed earlier than that:
before the smoke run, before any Phase-1 baseline, at a time when the free disk space allowed no run at all
(section 9.4). Its author had seen exactly what section 1 of the protocol lists and nothing else: no E-71 number
exists yet. Nothing below was chosen, tuned or dropped because of a result, and nothing below changes the protocol:
the bases are those of section 11.1, the acceptance rule is section 11.2 word for word, the excluded cells are those
of section 3.3.

What this fixes: each candidate's idea, the economic reason for it, what would show it wrong, its rule, its one
parameter at a round value with its two neighbours, the base strategies it is applied to, and the count of variants
that the deflation of line 9 uses. The run manifest of Phase 3 (`docs/e71/run_manifest_phase3.json`) is built from
this table once the wrappers exist and pass their tests, and is committed before the first Phase-3 run.

## 1. Mechanics common to every per-coin overlay

An overlay wraps one of the four base strategies of section 11.1 on one coin. At the close of bar *t* the base is
asked first, exactly as it is asked without the overlay, and the overlay may then change only two things in the
base's answer: the **size** of a new position (the signal's strength, a number in [0, 1] that multiplies the unit
notional) and the **target** (to `flat`). It uses the bars up to *t*, the coin's own regime label at *t* and the
position it holds, and nothing later. Orders fill at the open of *t* + 1 like every other order.

Three properties follow from the code and are part of the definition:

* The allocator sizes a position **when it is opened or reversed** and at no other time
  (`cts/portfolio/allocator.py`: a target equal to the held direction produces no intent). An overlay that scales
  size therefore acts at entries only; it never trims an open position.
* None of the four bases reads its own position (`cts/strategies/bos_choch.py`, `cts/strategies/baselines/`), so the
  base's sequence of targets under an overlay is the same as without it. The overlay's effect is a **scale path**
  *s_t* in [0, 1]: the overlay's notional over the base's at each close.
* A strength of zero opens nothing, while an exit or the closing half of a reversal still goes out
  (`allocator.py`, "a zero weight means no new exposure"), which is the form of gate `docs/HYPOTHESIS.md` §4
  pre-registered.

Envelope, window, coins and costs are those of the protocol: the signal-level envelope, the primary window `w2009`,
the nine voting coins, 1× and 2×. The stress coins are not run in Phase 3.

## 2. The per-coin candidates

Bases: **B1** `bos_choch/leg_following`, **B2** `bos_choch/bos_entry_choch_exit`, **B3** `donchian_20_55/long_short`,
**B4** `buy_hold`.

### O1 `vol_scaled` — size an entry by the coin's recent volatility

* **Rule.** `RV_t` is the sample standard deviation of the 720 most recent hourly log returns of the close, times
  √8760: the `RV30` of `docs/HYPOTHESIS.md` §4, on the bars actually present. A position opened at the close of *t* has
  strength `min(1, σ* / RV_t)`. Until 720 returns exist the base's signal passes unchanged.
* **Parameter.** σ* = **0.60** a year; neighbours 0.40 and 0.80. The window (720 bars) is §4's and is not varied.
* **Economic reason.** A 1,000 USD position in a coin moving 150 % a year carries two and a half times the risk of
  the same position at 60 %. Volatility is persistent, and the literature on volatility-managed portfolios
  (Moreira and Muir, 2017) finds that expected return does not rise in step with it, so taking less risk when
  recent volatility is high should raise return per unit of risk. It also makes one coin's result comparable with
  another's.
* **What would show it wrong.** If the bases earn most of their result in high-volatility stretches (a breakout
  rule may), scaling down there lowers the Sharpe ratio; line 1 and line 3 of the rule then fail. If the gain is
  only that less is held, line 4 fails.
* **Bases.** B1, B2, B3, B4. Not `tsm_12_1`: section 3.3.

### O2 `loss_limit` — leave a position that has lost a fixed fraction, and wait for a new signal

* **Rule.** With a position open, `x_t = ±(close_t / entry_price − 1)`, positive when the position gains. When
  `x_t ≤ −λ` at a close the target becomes `flat` (the exit fills at the next open). The direction that was stopped
  stays closed until the base's target has changed at least once after the stop; then the base is followed again.
* **Parameter.** λ = **0.10**; neighbours 0.05 and 0.15.
* **Economic reason.** The bases leave a position only on their own opposite event, which in a fast move can come
  many bars and many per cent later. An entry that is 10 % under water has failed as a breakout; holding it is a
  bet on mean reversion that the rule never made. The limit bounds the loss of one trade.
* **What would show it wrong.** Stops are known to cost trend rules return when price snaps back: positions are
  closed near the low and the rebound is missed. If so the pooled Sharpe difference is negative, or line 4 shows the
  worst month no better than what holding less would give.
* **Bases.** B1, B2, B3. Not B4: buy-and-hold never changes its target, so the rule would make it one trade.

### O3 `regime_gate` — no new exposure in a sideways or unknown regime

* **Rule.** The gate of `docs/HYPOTHESIS.md` §4, word for word: "no new exposure while the regime is SIDEWAYS or
  UNKNOWN; exits follow the variant's normal rules". The regime is the coin's own label at the close of *t*, by the
  definitions of that section, as the harness gives it to the strategy. While the gate is closed a new or reversed
  position has strength 0; when it opens and the base's target differs from the position, the position is opened
  then.
* **Parameter.** None: the definitions of §4 are fixed and are not varied. Line 6 of the rule (neighbours) does not
  apply to this candidate and is reported as not applicable.
* **Economic reason.** Stated in H1's own document before any run: breakout rules are expected to fail in a range,
  where a break of structure is more often noise than the start of a move.
* **What would show it wrong.** The label lags (a 200-bar average, a two-bar hysteresis, a 24-bar dwell), so the
  gate may open after the move it was waiting for; and `UNKNOWN` closes it for a coin's first 2,880 bars. No regime
  result of section 1 of the protocol was used to shape it.
* **Bases.** B1, B2, B3, B4.

### O4 `loss_brake` — take less new risk while the rule itself is losing

* **Rule.** The overlay keeps a paper record of the **base** per unit of notional and without costs:
  `p_t = p_{t−1} + d_{t−1} · (close_t / close_{t−1} − 1)`, where `d` is +1, −1 or 0 for the base's target. `D_t` is
  the fall of `p_t` from its highest value over the 2,160 most recent closes (90 days), in units of the notional. A
  position opened at the close of *t* has strength 1 when `D_t < δ`, 0.5 when `δ ≤ D_t < 2δ`, and 0 when
  `D_t ≥ 2δ`. The record is the base's, not the overlay's, so the brake releases when the base recovers or when 90
  days have passed.
* **Parameter.** δ = **0.20**; neighbours 0.15 and 0.25. The window and the two steps are not varied.
* **Economic reason.** If a rule has an edge only in some market states, its losses come in clusters, and its own
  recent result carries information about the state. Cutting new risk after a cluster of losses then removes more
  loss than gain.
* **What would show it wrong.** If the base's hourly results are close to independent over 90 days, the brake only
  holds less after bad luck and misses the recovery: the Sharpe difference is zero or negative and line 5 (timing)
  fails.
* **Bases.** B1, B2, B3, B4.

## 3. The book candidate

Bases: the three books of section 11.1 (`market_ew`, `rank_carry_buffered`, `rank_momentum`) on the 237-symbol
union, the frozen decision configuration as it stands (`config/risk/h3.yaml` with its halt, cooldown and stop),
window `w2002`.

### P1 `book_brake` — halve the book after a recent loss, before the halt

* **Rule.** `D_t = 1 − E_t / max(E)` over the 720 most recent in-window closes of the book's equity (30 days). At a
  decision of the base strategy, every target weight is multiplied by 0.5 when `D_t ≥ θ` and left as it is
  otherwise. The risk engine's own limits are unchanged and still act.
* **Parameter.** θ = **0.075**; neighbours 0.05 and 0.10. The window and the factor are not varied.
* **Economic reason.** The engine's drawdown halt is all or nothing: at 15 % it closes the whole book, pays every
  exit and every re-entry, and stays out for 48 hours whatever happens. A half step at half the distance may keep
  the book from reaching the halt and costs half as much when it is wrong.
* **What would show it wrong.** A book that falls 7.5 % in a month and then recovers pays for the brake twice:
  lower weights in the recovery and the turnover of both changes (line 8).
* **Read by** the lines of section 11.2 as that section says for a book: no line 1, calendar years in line 2, the
  per-symbol attribution in line 7.

**Not candidates.** A lower `max_leverage` and a tighter per-asset cap were listed in section 11.1 as things the
existing files can express. On reflection before any run: both mainly hold less (for a rank book with a handful of
names per leg, a 5 % cap binds on every name), which line 4 is built to discount. They are not run as candidates.
Holding a constant fraction *k* of the base is the **control** of line 4 and needs no run: its series is *k* times
the base's. The value of the engine's stops as a bundle is what Phase 1 already measures (as-is against signal-level).

## 4. The count

| Candidate | Bases | Values | Variants | Runs |
|---|---|---|---:|---:|
| O1 `vol_scaled` | B1–B4 | 0.60; 0.40, 0.80 | 12 | 4 × 9 × 2 + 8 × 9 = 144 |
| O2 `loss_limit` | B1–B3 | 0.10; 0.05, 0.15 | 9 | 3 × 9 × 2 + 6 × 9 = 108 |
| O3 `regime_gate` | B1–B4 | none | 4 | 4 × 9 × 2 = 72 |
| O4 `loss_brake` | B1–B4 | 0.20; 0.15, 0.25 | 12 | 4 × 9 × 2 + 8 × 9 = 144 |
| P1 `book_brake` | 3 books | 0.075; 0.05, 0.10 | 9 | 3 × 2 + 6 = 12 |
| **Total** | | | **46** | **468 per-coin, 12 book** |

A primary value runs at 1× and 2× (line 3 needs both); a neighbour runs at 1× only (line 6 reads a sign). **N = 46**
is the count of line 9, and every one of the 46 is reported whether it passes or not. Nothing is added to this
table after the first Phase-3 run: an idea that comes later is a new addendum with its own count, written before its
first run, and N then grows by its variants. No combination of two overlays is run.

## 5. How the lines of section 11.2 are computed for these candidates

* The **base** of a comparison is the Phase-1 signal-level run of the same strategy, coin, window and cost
  multiplier; for a book, its Phase-1 as-is run. An overlay run and its base differ in the overlay and in nothing
  else: same commit of the engine, same configuration files, same data.
* The **scale path** of an overlay run is its notional over its base's at each close (0 where the overlay is flat
  and the base is not); *k* of line 4 is the ratio of the two runs' mean gross exposure.
* **Line 5** shifts that scale path circularly against the base's own unit-notional returns, by every whole number
  of hours from 720 to the series length minus 720, and compares the Sharpe difference of each shifted series with
  the realised one. The calculation is first checked at zero shift against the overlay run itself (it must
  reproduce the run's price result; fees and slippage are the run's own).
* **Turnover** (line 8) is traded notional over the unit, per year, from the two runs' fills.

## 6. What the author expects

Stated so that it can be held against the result. The acceptance rule is strict and each candidate has a well-known
way of failing; the most likely outcome is that none of the 46 passes every line. `vol_scaled` is the candidate
with the strongest prior support; `loss_limit` is more likely to lower the Sharpe ratio than to raise it and is run
because the owner asked for loss control and its effect on the worst month is worth measuring even if it fails.
A candidate that fails the rule is reported as failed, with its numbers.
