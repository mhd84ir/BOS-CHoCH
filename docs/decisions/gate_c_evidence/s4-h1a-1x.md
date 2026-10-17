# Tear sheet — H1a leg_following h1a-1x

Trial `s4-h1a-1x` · artifacts `artifacts/runs/s4-h1a-1x` · strategy `bos_choch/leg_following` · cost multiplier 1×

## Headline (hourly simple returns on equity, annualised with 8,760 periods)

| metric | value |
|---|---|
| bars (hours) | 11664 |
| window | 2024-02-01T00:59:59.999Z → 2025-05-31T23:59:59.999Z |
| initial / final equity (USD) | 2,000.00 / 2,030.99 |
| net PnL (USD) / net return | 30.99 / 1.55% |
| gross price PnL (USD) / gross return | 88.13 / 4.41% |
| annualised return (geometric, 8,760 periods) | 1.16% |
| Sharpe naive / Lo-adjusted (8,760 periods) | 0.153 / 0.142 |
| gross (zero-cost) Sharpe | 0.244 |
| Sortino / Calmar | 0.222 / 0.076 |
| max drawdown (USD / fraction) | 363.80 / 15.19% |
| fees / slippage / funding (USD) | 21.74 / 10.84 / 24.56 |
| fees / slippage / funding as share of gross PnL | 24.7% / 12.3% / 27.9% |
| closed trades (long / short) | 27 (13 / 14) |
| win rate / profit factor | 25.9% / 1.056 |
| average win / average loss (USD) | 84.05 / -27.87 |
| expectancy per trade (USD / fraction of notional) | 1.15 / 0.114% |
| average bars held | 143.7 |
| turnover (× initial equity) / per year | 27.17 / 20.41 |
| exposure (long / short) / capital utilisation | 33.3% (15.6% / 17.7%) / 15.1% |
| worst hour / worst day | -1.64% / -3.67% (2024-03-05) |
| 1 % VaR / 1 % ES of hourly returns | -0.445% / -0.685% |
| funding settlements in position / paying | 485 / 242 (50%) |
| structure events / halted | 263 / True |

## Bootstrap intervals (stationary bootstrap, E-19 block rules)

| interval | block length | lower | upper | width |
|---|---:|---:|---:|---:|
| automatic (Politis–White 1.0 → selected 16, minimum 16) | 16 | -1.557 | 1.844 | 3.401 |
| fixed | 24 | -1.507 | 1.844 | 3.351 |
| fixed | 168 | -1.441 | 1.769 | 3.211 |
| **reported** (automatic) | 16 | **-1.557** | **1.844** | 3.401 |

Sharpe point estimate 0.153; 2000 replications, seed 20261017, 95% percentile intervals.

Max-drawdown bootstrap (USD, block 16): observed 363.80, p50 358.17, **p95 714.86** (35.7% of capital), p99 910.18.

## By direction

| direction | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| flat | 7783 | 66.7% | -1.98 | -1.834 | 0.0% | -0.03% |
| long | 1819 | 15.6% | 156.55 | 1.707 | 50.6% | -1.62% |
| short | 2062 | 17.7% | -123.58 | -0.962 | 48.1% | -1.64% |
| **total** | 11664 | 100.0% | 30.99 | | | |

## By regime (label in force at the previous close)

| regime | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| UNKNOWN | 11664 | 100.0% | 30.99 | 0.153 | 16.4% | -1.64% |
| **total** | 11664 | 100.0% | 30.99 | | | |

## Autocorrelation diagnostic (to 7 days)

| lag | ACF returns | ACF squared returns |
|---:|---:|---:|
| 1 | -0.004 | +0.267 |
| 2 | -0.027 | +0.165 |
| 4 | +0.013 | +0.116 |
| 8 | -0.002 | +0.128 |
| 24 | +0.020 | +0.093 |
| 48 | -0.008 | +0.059 |
| 168 | +0.003 | +0.083 |

Ljung–Box Q(24) = 47.9, Q(168) = 533.4 on 11664 returns.

![tear sheet](s4-h1a-1x.png)
