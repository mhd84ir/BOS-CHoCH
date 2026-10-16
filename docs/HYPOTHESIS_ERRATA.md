# Errata to docs/HYPOTHESIS.md (family H1)

`docs/HYPOTHESIS.md` is frozen: its SHA-256 is recorded in `config/preregistration.json` and
checked by the test-split unlock and by `tests/test_splits.py`. Nothing in it is ever edited.
This file records, dated, every place where the implementation deliberately deviates from the
letter of the pre-registered text, why, and the measured size of the effect. None of these
entries changes a hypothesis, a parameter, a threshold, a timeframe, a regime definition or a
selection rule; each is a correction of an implementation detail that the pre-registered text
got causally wrong or left ambiguous. A change of any pre-registered quantity would instead be a
new family with its own document (HYPOTHESIS.md, "Change control").

## E1 — 2026-10-17 — Funding notional is valued at the mark price known at the settlement instant

**Pre-registered text (§1, "Mark data" and "Costs" rows).** "funding notional and the liquidation
check use the mark close of the settlement bar; bars without a mark kline fall back to the kline
close and are flagged `mark_missing`" and "`payment = signed_notional × rate`".

**Implemented (`cts/execution/sim.py::SimulatedExchange.on_settlements`, review item 1 of the
Stage 3 verification).** The notional of a settlement at instant *T* is valued at the close of
the most recent mark bar that **ended at or before *T*** (for the 00:00 / 08:00 / 16:00
settlements, which fall a few milliseconds after a bar open, that is the previous bar's mark
close, known at *T* − 1 ms). When no such mark bar exists within one interval, the previous
kline close is used and the funding event carries `quality_flag = mark_missing`; when there is
no previous kline either (first bar of a run), the bar's open is used with the same flag. The
liquidation check still uses the settlement bar's own mark close, which is known at the bar
close where the check runs.

**Reason.** The mark close of the settlement bar is the price up to one hour *after* the
settlement; charging funding on a notional that is not known at *T* is a look-ahead inside the
accounting and would let the position's value at the close influence a payment that the
exchange fixed at the open.

**Measured effect (validation split, 1,458 settlements, `data/silver` as backfilled
2026-10-16).** The absolute difference between the settlement bar's mark close and the previous
bar's mark close: median 24.8 bp, p95 105.6 bp, p99 188.5 bp, max 490.5 bp. With the validation
funding rates (|rate| median 8.5e-5, p99 5.7e-4) the change in one payment is a median
**2.1e-7 of notional** (p99 1.1e-5 of notional); on the 1,000 USD unit that is a median
0.0002 USD per payment, about 0.1 USD over the whole split. The fallback itself (previous kline
close versus previous mark close) differs by a median 0.33 bp (p99 3.9 bp, max 7.9 bp), i.e. an
effect of order 1e-9 of notional per payment; `docs/mark_vs_close_validation.json` records that
every validation settlement has a mark bar, so the fallback never triggers on the decision split.

**Also fixed in the same change (review item 2).** A settlement whose nominal instant is a bar's
open is applied to the position carried into that bar, *before* the fills of that bar: an order
decided at the 07:59:59.999 close and filled at 08:00:00.000 does not pay the 08:00 settlement
(the exchange charges positions held at the funding timestamp; the fill executes after it).
Settlements later inside a bar (none in the BTCUSDT data, which settles on the hour) are applied
after the bar's fills.
