# E-71: the effect of the opt-in S3 rule (post hoc)

Source: `s3_effect.json` (`docs/e71/addendum_6_s3_effect.md`). Every run is at 1,000 USD on 2,000 USD under a
risk file without a halt, at 1× costs, on the window given with its strategy. `off` is the leverage cap as it
stands, `on` the same file with `leverage_counts_same_close_orders: true`, `uncapped` the Phase-1
signal-level run (100,000 USD: the cap cannot bind). USD figures are net results on the 1,000 USD unit.

**Post hoc** (addendum 6, section 6: added after the planned runs had been read). Read as description; the interval below is printed and not read.

## bos_choch/leg_following, 2020-02-01 to 2023-01-31

| coin | net off | net on | on − off | uncapped | reduced by the leverage limit, off → on | fills, off → on | max drawdown, off → on | final equity, off → on | identical |
|---|---:|---:|---:|---:|---|---|---|---|---|
| BTCUSDT | -158 | +671 | +829 | +671 | 169 → 0 | 429 → 429 | 1,085 → 834 | 1,842 → 2,671 | no |
| ETHUSDT | +1,514 | +1,513 | -0 | +1,513 | 1 → 0 | 445 → 445 | 1,090 → 1,090 | 3,514 → 3,513 | no |

Pooled over 2 coins, per unit of notional (0 of them identical off and on):

| | off | on | uncapped |
|---|---:|---:|---:|
| Sharpe | +0.37 | +0.56 | +0.56 |
| net result, units | +0.68 | +1.09 | +1.09 |
| max drawdown, units | 0.60 | 0.63 | 0.63 |

Paired Sharpe difference on − off: +0.18 [+0.00, +0.37] (95 %, not read: post hoc).
