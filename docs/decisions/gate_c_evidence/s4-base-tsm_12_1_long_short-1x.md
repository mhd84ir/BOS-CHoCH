# Tear sheet — base-tsm_12_1_long_short-1x

Trial `s4-base-tsm_12_1_long_short-1x` · artifacts `artifacts/runs/s4-base-tsm_12_1_long_short-1x` · strategy `tsm_12_1/long_short` · cost multiplier 1×

## Headline (hourly simple returns on equity, annualised with 8,760 periods)

| metric | value |
|---|---|
| bars (hours) | 11664 |
| window | 2024-02-01T00:59:59.999Z → 2025-05-31T23:59:59.999Z |
| initial / final equity (USD) | 2,000.00 / 1,797.04 |
| net PnL (USD) / net return | -202.96 / -10.15% |
| gross price PnL (USD) / gross return | -154.44 / -7.72% |
| annualised return (geometric, 8,760 periods) | -7.72% |
| Sharpe naive / Lo-adjusted (8,760 periods) | -0.711 / -0.884 |
| gross (zero-cost) Sharpe | -0.675 |
| Sortino / Calmar | -0.934 / -0.476 |
| max drawdown (USD / fraction) | 348.17 / 16.23% |
| fees / slippage / funding (USD) | 6.34 / 3.17 / 39.01 |
| fees / slippage / funding as share of gross PnL | 4.1% / 2.1% / 25.3% |
| closed trades (long / short) | 8 (8 / 0) |
| win rate / profit factor | 37.5% / 0.258 |
| average win / average loss (USD) | 23.57 / -54.73 |
| expectancy per trade (USD / fraction of notional) | -25.37 / -2.537% |
| average bars held | 172.8 |
| turnover (× initial equity) / per year | 7.92 / 5.95 |
| exposure (long / short) / capital utilisation | 11.8% (11.8% / 0.0%) / 6.2% |
| worst hour / worst day | -2.30% / -4.14% (2024-04-13) |
| 1 % VaR / 1 % ES of hourly returns | -0.379% / -0.686% |
| funding settlements in position / paying | 172 / 165 (96%) |
| structure events / halted | 263 / True |

## Bootstrap intervals (stationary bootstrap, E-19 block rules)

| interval | block length | lower | upper | width |
|---|---:|---:|---:|---:|
| automatic (Politis–White 3.6 → selected 16, minimum 16) | 16 | -2.456 | 1.036 | 3.491 |
| fixed | 24 | -2.463 | 1.141 | 3.604 |
| fixed | 168 | -2.208 | 0.808 | 3.016 |
| **reported** (automatic) | 16 | **-2.456** | **1.036** | 3.491 |

Sharpe point estimate -0.711; 2000 replications, seed 20261017, 95% percentile intervals.

Max-drawdown bootstrap (USD, block 16): observed 348.17, p50 389.63, **p95 751.45** (37.6% of capital), p99 892.36.

## By direction

| direction | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| flat | 10282 | 88.2% | -4.91 | -2.604 | 0.0% | -0.04% |
| long | 1382 | 11.8% | -198.05 | -2.013 | 51.5% | -2.30% |
| **total** | 11664 | 100.0% | -202.96 | | | |

## By regime (label in force at the previous close)

| regime | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| UNKNOWN | 11664 | 100.0% | -202.96 | -0.711 | 6.1% | -2.30% |
| **total** | 11664 | 100.0% | -202.96 | | | |

## Autocorrelation diagnostic (to 7 days)

| lag | ACF returns | ACF squared returns |
|---:|---:|---:|
| 1 | +0.034 | +0.229 |
| 2 | +0.031 | +0.124 |
| 4 | +0.011 | +0.090 |
| 8 | +0.008 | +0.110 |
| 24 | -0.012 | +0.068 |
| 48 | -0.011 | +0.072 |
| 168 | +0.028 | +0.065 |

Ljung–Box Q(24) = 119.4, Q(168) = 1167.2 on 11664 returns.

![tear sheet](s4-base-tsm_12_1_long_short-1x.png)
