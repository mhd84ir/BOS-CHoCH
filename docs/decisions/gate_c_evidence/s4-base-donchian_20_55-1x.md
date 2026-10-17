# Tear sheet — base-donchian_20_55-1x

Trial `s4-base-donchian_20_55-1x` · artifacts `artifacts/runs/s4-base-donchian_20_55-1x` · strategy `donchian_20_55/long_short` · cost multiplier 1×

## Headline (hourly simple returns on equity, annualised with 8,760 periods)

| metric | value |
|---|---|
| bars (hours) | 11664 |
| window | 2024-02-01T00:59:59.999Z → 2025-05-31T23:59:59.999Z |
| initial / final equity (USD) | 2,000.00 / 2,011.31 |
| net PnL (USD) / net return | 11.31 / 0.57% |
| gross price PnL (USD) / gross return | 66.15 / 3.31% |
| annualised return (geometric, 8,760 periods) | 0.42% |
| Sharpe naive / Lo-adjusted (8,760 periods) | 0.093 / 0.086 |
| gross (zero-cost) Sharpe | 0.119 |
| Sortino / Calmar | 0.130 / 0.028 |
| max drawdown (USD / fraction) | 356.79 / 15.07% |
| fees / slippage / funding (USD) | 4.95 / 2.47 / 47.42 |
| fees / slippage / funding as share of gross PnL | 7.5% / 3.7% / 71.7% |
| closed trades (long / short) | 6 (4 / 2) |
| win rate / profit factor | 33.3% / 1.042 |
| average win / average loss (USD) | 140.22 / -67.30 |
| expectancy per trade (USD / fraction of notional) | 1.87 / 0.187% |
| average bars held | 302.3 |
| turnover (× initial equity) / per year | 6.18 / 4.65 |
| exposure (long / short) / capital utilisation | 15.6% (12.1% / 3.5%) / 7.6% |
| worst hour / worst day | -2.04% / -3.78% (2024-03-05) |
| 1 % VaR / 1 % ES of hourly returns | -0.378% / -0.668% |
| funding settlements in position / paying | 226 / 180 (80%) |
| structure events / halted | 263 / True |

## Bootstrap intervals (stationary bootstrap, E-19 block rules)

| interval | block length | lower | upper | width |
|---|---:|---:|---:|---:|
| automatic (Politis–White 1.6 → selected 16, minimum 16) | 16 | -1.771 | 1.922 | 3.694 |
| fixed | 24 | -1.710 | 1.914 | 3.624 |
| fixed | 168 | -1.688 | 1.978 | 3.666 |
| **reported** (automatic) | 16 | **-1.771** | **1.922** | 3.694 |

Sharpe point estimate 0.093; 2000 replications, seed 20261017, 95% percentile intervals.

Max-drawdown bootstrap (USD, block 16): observed 356.79, p50 328.37, **p95 676.76** (33.8% of capital), p99 858.36.

## By direction

| direction | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| flat | 9850 | 84.4% | -3.74 | -2.297 | 0.0% | -0.03% |
| long | 1410 | 12.1% | 165.69 | 1.901 | 53.0% | -2.04% |
| short | 404 | 3.5% | -150.64 | -5.672 | 46.3% | -1.14% |
| **total** | 11664 | 100.0% | 11.31 | | | |

## By regime (label in force at the previous close)

| regime | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| UNKNOWN | 11664 | 100.0% | 11.31 | 0.093 | 8.0% | -2.04% |
| **total** | 11664 | 100.0% | 11.31 | | | |

## Autocorrelation diagnostic (to 7 days)

| lag | ACF returns | ACF squared returns |
|---:|---:|---:|
| 1 | +0.009 | +0.302 |
| 2 | +0.021 | +0.151 |
| 4 | -0.002 | +0.123 |
| 8 | +0.043 | +0.134 |
| 24 | -0.031 | +0.077 |
| 48 | -0.054 | +0.063 |
| 168 | +0.037 | +0.065 |

Ljung–Box Q(24) = 149.3, Q(168) = 900.0 on 11664 returns.

![tear sheet](s4-base-donchian_20_55-1x.png)
