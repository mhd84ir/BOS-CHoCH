# E-71: the effect of the opt-in S3 rule

Source: `s3_effect.json` (`docs/e71/addendum_6_s3_effect.md`). Every run is at 1,000 USD on 2,000 USD under a
risk file without a halt, at 1× costs, on the window given with its strategy. `off` is the leverage cap as it
stands, `on` the same file with `leverage_counts_same_close_orders: true`, `uncapped` the Phase-1
signal-level run (100,000 USD: the cap cannot bind). USD figures are net results on the 1,000 USD unit.

## bos_choch/leg_following, 2020-09-01 to 2023-01-31

| coin | net off | net on | on − off | uncapped | reduced by the leverage limit, off → on | fills, off → on | max drawdown, off → on | final equity, off → on | identical |
|---|---:|---:|---:|---:|---|---|---|---|---|
| BTCUSDT | +1,047 | +1,060 | +13 | +1,060 | 9 → 0 | 345 → 345 | 755 → 755 | 3,047 → 3,060 | no |
| ETHUSDT | +408 | +417 | +8 | +417 | 4 → 0 | 369 → 369 | 1,090 → 1,090 | 2,408 → 2,417 | no |
| LINKUSDT | -1,047 | -1,242 | -195 | -1,186 | 158 → 28 | 449 → 449 | 2,112 → 2,302 | 953 → 758 | no |
| ATOMUSDT | -1,903 | -1,900 | +3 | -2,986 | 89 → 36 | 262 → 184 | 2,327 → 2,324 | 97 → 100 | no |
| ZECUSDT | -1,743 | -1,910 | -167 | -3,590 | 196 → 122 | 447 → 330 | 1,917 → 2,079 | 257 → 90 | no |
| ETCUSDT | +1,229 | +1,804 | +575 | +1,804 | 13 → 0 | 249 → 249 | 1,339 → 2,015 | 3,229 → 3,804 | no |
| ZILUSDT | -1,226 | -999 | +227 | +257 | 174 → 162 | 419 → 419 | 2,074 → 2,083 | 774 → 1,001 | no |
| DASHUSDT | +589 | +673 | +84 | +673 | 5 → 0 | 395 → 395 | 2,364 → 2,280 | 2,589 → 2,673 | no |
| IOTAUSDT | -1,665 | -1,903 | -238 | -2,213 | 206 → 161 | 493 → 456 | 2,693 → 2,951 | 335 → 97 | no |

Pooled over 9 coins, per unit of notional (0 of them identical off and on):

| | off | on | uncapped |
|---|---:|---:|---:|
| Sharpe | -0.38 | -0.33 | -0.39 |
| net result, units | -0.48 | -0.44 | -0.64 |
| max drawdown, units | 0.95 | 0.94 | 1.13 |

Paired Sharpe difference on − off: +0.04 [-0.19, +0.30] (95 %, the one interval read).

## bos_choch/bos_entry_choch_exit, 2020-09-01 to 2023-01-31

| coin | net off | net on | on − off | uncapped | reduced by the leverage limit, off → on | fills, off → on | max drawdown, off → on | final equity, off → on | identical |
|---|---:|---:|---:|---:|---|---|---|---|---|
| BTCUSDT | +181 | +181 | +0 | +181 | 0 → 0 | 291 → 291 | 853 → 853 | 2,181 → 2,181 | yes |
| ETHUSDT | +203 | +203 | +0 | +203 | 0 → 0 | 283 → 283 | 1,167 → 1,167 | 2,203 → 2,203 | yes |
| LINKUSDT | -1,640 | -1,640 | +0 | -1,572 | 122 → 122 | 347 → 347 | 2,293 → 2,293 | 360 → 360 | yes |
| ATOMUSDT | -1,412 | -1,412 | +0 | -1,158 | 99 → 99 | 318 → 318 | 2,075 → 2,075 | 588 → 588 | yes |
| ZECUSDT | -1,735 | -1,735 | +0 | -1,942 | 99 → 99 | 331 → 331 | 2,246 → 2,246 | 265 → 265 | yes |
| ETCUSDT | +2,331 | +2,331 | +0 | +2,331 | 0 → 0 | 195 → 195 | 2,021 → 2,021 | 4,331 → 4,331 | yes |
| ZILUSDT | -1,391 | -1,391 | +0 | -1,025 | 138 → 138 | 339 → 339 | 2,045 → 2,045 | 609 → 609 | yes |
| DASHUSDT | +70 | +70 | +0 | +70 | 0 → 0 | 309 → 309 | 1,737 → 1,737 | 2,070 → 2,070 | yes |
| IOTAUSDT | -1,864 | -1,864 | +0 | -2,129 | 140 → 140 | 378 → 378 | 2,861 → 2,861 | 136 → 136 | yes |

Pooled over 9 coins, per unit of notional (9 of them identical off and on):

| | off | on | uncapped |
|---|---:|---:|---:|
| Sharpe | -0.50 | -0.50 | -0.40 |
| net result, units | -0.58 | -0.58 | -0.56 |
| max drawdown, units | 0.96 | 0.96 | 1.05 |

Sharpe difference on − off: +0.00 (the control; no interval).
