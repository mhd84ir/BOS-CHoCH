# Tear sheet — H1b bos_entry_choch_exit h1b-1x

Trial `s4-h1b-1x` · artifacts `artifacts/runs/s4-h1b-1x` · strategy `bos_choch/bos_entry_choch_exit` · cost multiplier 1×

## Headline (hourly simple returns on equity, annualised with 8,760 periods)

| metric | value |
|---|---|
| bars (hours) | 11664 |
| window | 2024-02-01T00:59:59.999Z → 2025-05-31T23:59:59.999Z |
| initial / final equity (USD) | 2,000.00 / 2,073.54 |
| net PnL (USD) / net return | 73.54 / 3.68% |
| gross price PnL (USD) / gross return | 127.70 / 6.38% |
| annualised return (geometric, 8,760 periods) | 2.75% |
| Sharpe naive / Lo-adjusted (8,760 periods) | 0.275 / 0.258 |
| gross (zero-cost) Sharpe | 0.364 |
| Sortino / Calmar | 0.395 / 0.182 |
| max drawdown (USD / fraction) | 368.36 / 15.08% |
| fees / slippage / funding (USD) | 20.94 / 10.30 / 22.92 |
| fees / slippage / funding as share of gross PnL | 16.4% / 8.1% / 18.0% |
| closed trades (long / short) | 26 (14 / 12) |
| win rate / profit factor | 30.8% / 1.158 |
| average win / average loss (USD) | 67.51 / -25.92 |
| expectancy per trade (USD / fraction of notional) | 2.83 / 0.283% |
| average bars held | 129.1 |
| turnover (× initial equity) / per year | 26.17 / 19.66 |
| exposure (long / short) / capital utilisation | 28.8% (13.3% / 15.4%) / 12.9% |
| worst hour / worst day | -1.66% / -3.54% (2024-03-05) |
| 1 % VaR / 1 % ES of hourly returns | -0.431% / -0.701% |
| funding settlements in position / paying | 417 / 203 (49%) |
| structure events / halted | 263 / True |

## Bootstrap intervals (stationary bootstrap, E-19 block rules)

| interval | block length | lower | upper | width |
|---|---:|---:|---:|---:|
| automatic (Politis–White 1.0 → selected 16, minimum 16) | 16 | -1.492 | 1.959 | 3.451 |
| fixed | 24 | -1.411 | 1.910 | 3.322 |
| fixed | 168 | -1.320 | 2.046 | 3.366 |
| **reported** (automatic) | 16 | **-1.492** | **1.959** | 3.451 |

Sharpe point estimate 0.275; 2000 replications, seed 20261017, 95% percentile intervals.

Max-drawdown bootstrap (USD, block 16): observed 368.36, p50 347.70, **p95 668.42** (33.4% of capital), p99 842.16.

## By direction

| direction | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| flat | 8308 | 71.2% | -15.87 | -5.228 | 0.0% | -0.03% |
| long | 1554 | 13.3% | 189.86 | 2.383 | 50.4% | -1.57% |
| short | 1802 | 15.4% | -100.46 | -0.755 | 48.6% | -1.66% |
| **total** | 11664 | 100.0% | 73.54 | | | |

## By regime (label in force at the previous close)

| regime | bars | share | PnL (USD) | Sharpe | hit rate | worst bar |
|---|---:|---:|---:|---:|---:|---:|
| UNKNOWN | 11664 | 100.0% | 73.54 | 0.275 | 14.2% | -1.66% |
| **total** | 11664 | 100.0% | 73.54 | | | |

## Autocorrelation diagnostic (to 7 days)

| lag | ACF returns | ACF squared returns |
|---:|---:|---:|
| 1 | +0.003 | +0.318 |
| 2 | -0.032 | +0.165 |
| 4 | +0.022 | +0.141 |
| 8 | -0.022 | +0.138 |
| 24 | -0.008 | +0.129 |
| 48 | -0.018 | +0.056 |
| 168 | -0.007 | +0.039 |

Ljung–Box Q(24) = 109.6, Q(168) = 454.6 on 11664 returns.

![tear sheet](s4-h1b-1x.png)
