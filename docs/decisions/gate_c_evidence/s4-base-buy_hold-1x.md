# Tear sheet — base-buy_hold-1x

Trial `s4-base-buy_hold-1x` · artifacts `artifacts/runs/s4-base-buy_hold-1x` · strategy `buy_hold/default` · cost multiplier 1×

## Headline (hourly simple returns on equity, annualised with 8,760 periods)

| metric | value |
|---|---|
| bars (hours) | 11664 |
| window | 2024-02-01T00:59:59.999Z → 2025-05-31T23:59:59.999Z |
| initial / final equity (USD) | 2,000.00 / 2,194.55 |
| net PnL (USD) / net return | 194.55 / 9.73% |
| gross price PnL (USD) / gross return | 279.52 / 13.98% |
| annualised return (geometric, 8,760 periods) | 7.22% |
| Sharpe naive / Lo-adjusted (8,760 periods) | 0.595 / 0.486 |
| gross (zero-cost) Sharpe | 0.615 |
| Sortino / Calmar | 0.834 / 0.470 |
| max drawdown (USD / fraction) | 398.16 / 15.36% |
| fees / slippage / funding (USD) | 4.91 / 2.43 / 77.63 |
| fees / slippage / funding as share of gross PnL | 1.8% / 0.9% / 27.8% |
| closed trades (long / short) | 6 (6 / 0) |
| win rate / profit factor | 33.3% / 1.651 |
| average win / average loss (USD) | 246.68 / -74.70 |
| expectancy per trade (USD / fraction of notional) | 32.42 / 3.242% |
| average bars held | 611.3 |
| turnover (× initial equity) / per year | 6.14 / 4.61 |
| exposure (long / short) / capital utilisation | 31.4% (31.4% / 0.0%) / 14.6% |
| worst hour / worst day | -1.87% / -4.05% (2024-03-05) |
| 1 % VaR / 1 % ES of hourly returns | -0.444% / -0.727% |
| funding settlements in position / paying | 457 / 443 (97%) |
| structure events / halted | 263 / True |

## Bootstrap intervals (stationary bootstrap, E-19 block rules)

| interval | block length | lower | upper | width |
|---|---:|---:|---:|---:|
| automatic (Politis–White 1.0 → selected 16, minimum 16) | 16 | -1.252 | 2.403 | 3.655 |
| fixed | 24 | -1.220 | 2.423 | 3.642 |
| fixed | 168 | -1.377 | 2.616 | 3.993 |
| **reported** (automatic) | 16 | **-1.252** | **2.403** | 3.655 |

Sharpe point estimate 0.595; 2000 replications, seed 20261017, 95% percentile intervals.

Max-drawdown bootstrap (USD, block 16): observed 398.16, p50 357.46, **p95 708.92** (35.4% of capital), p99 885.79.

## By direction

| direction | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| flat | 7996 | 68.6% | -3.94 | -2.523 | 0.0% | -0.04% |
| long | 3668 | 31.4% | 198.48 | 1.078 | 51.0% | -1.87% |
| **total** | 11664 | 100.0% | 194.55 | | | |

## By regime (label in force at the previous close)

| regime | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| UNKNOWN | 11664 | 100.0% | 194.55 | 0.595 | 16.0% | -1.87% |
| **total** | 11664 | 100.0% | 194.55 | | | |

## Autocorrelation diagnostic (to 7 days)

| lag | ACF returns | ACF squared returns |
|---:|---:|---:|
| 1 | +0.001 | +0.267 |
| 2 | -0.006 | +0.134 |
| 4 | +0.005 | +0.124 |
| 8 | +0.011 | +0.139 |
| 24 | -0.019 | +0.094 |
| 48 | -0.022 | +0.060 |
| 168 | +0.025 | +0.082 |

Ljung–Box Q(24) = 94.2, Q(168) = 556.8 on 11664 returns.

![tear sheet](s4-base-buy_hold-1x.png)
