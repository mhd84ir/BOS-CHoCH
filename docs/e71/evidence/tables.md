# E-71: the tables

Written by `scripts/experiments/e71_report_tables.py` from the files of this directory and from nothing else
(`cts/research/e71_report.py` says how). Do not edit: rebuild it. `docs/E71_REPORT.md` reads these tables.

## 1. Per-coin strategies, signal level, pooled over the nine voting coins

Source: `phase1/pooled.json` (selection `all`, window `w2009`: 2020-09-01 to 2023-01-31). The pooled series
is the equal-weight mean of the nine voting coins' unit-notional returns.

| strategy | costs | coins | Sharpe | 95 % interval | return / yr | volatility / yr | max drawdown | worst month |
|---|---|---|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | 1× | 9 | -0.40 | [-1.65, +0.79] | -23.2 % | 57.4 % | 1.05 | -0.30 (2021-01) |
| bos_choch/bos_entry_choch_exit | 2× | 9 | -0.53 | [-1.78, +0.67] | -30.3 % | 57.4 % | 1.13 | -0.31 (2021-01) |
| bos_choch/leg_following | 1× | 9 | -0.39 | [-1.64, +0.80] | -26.5 % | 67.9 % | 1.13 | -0.30 (2021-03) |
| bos_choch/leg_following | 2× | 9 | -0.53 | [-1.78, +0.67] | -35.8 % | 67.9 % | 1.32 | -0.31 (2021-03) |
| buy_hold | 1× | 9 | -0.08 | [-1.23, +1.12] | -15.2 % | 192.4 % | 3.82 | -0.84 (2022-04) |
| buy_hold | 2× | 9 | -0.08 | [-1.23, +1.12] | -15.2 % | 192.4 % | 3.82 | -0.84 (2022-04) |
| donchian_20_55/long_short | 1× | 9 | +0.29 | [-0.91, +1.50] | +35.9 % | 125.8 % | 2.19 | -0.19 (2022-04) |
| donchian_20_55/long_short | 2× | 9 | +0.28 | [-0.92, +1.49] | +35.2 % | 125.8 % | 2.19 | -0.19 (2022-04) |
| tsm_12_1/long_flat | 1× | 9 | -0.08 | [-1.14, +1.16] | -10.4 % | 134.2 % | 2.52 | -0.41 (2022-01) |
| tsm_12_1/long_flat | 2× | 9 | -0.08 | [-1.14, +1.16] | -10.5 % | 134.2 % | 2.52 | -0.41 (2022-01) |
| tsm_12_1/long_short | 1× | 9 | -0.03 | [-1.09, +1.22] | -3.5 % | 135.8 % | 2.51 | -0.41 (2022-01) |
| tsm_12_1/long_short | 2× | 9 | -0.03 | [-1.09, +1.21] | -3.5 % | 135.7 % | 2.51 | -0.41 (2022-01) |

By calendar year, 1× costs: annualised mean return of the pooled series per unit (share of the bars).

| strategy | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | -27.1 % (14 %) | -66.8 % (41 %) | +13.8 % (41 %) | +71.5 % (4 %) |
| bos_choch/leg_following | +3.9 % (14 %) | -55.9 % (41 %) | -14.3 % (41 %) | +57.1 % (4 %) |
| buy_hold | +73.9 % (14 %) | +81.3 % (41 %) | -171.7 % (41 %) | +340.7 % (4 %) |
| donchian_20_55/long_short | +28.2 % (14 %) | +71.7 % (41 %) | +3.5 % (41 %) | +26.3 % (4 %) |
| tsm_12_1/long_flat | +0.0 % (14 %) | +22.2 % (41 %) | -47.5 % (41 %) | +0.0 % (4 %) |
| tsm_12_1/long_short | +0.0 % (14 %) | +19.6 % (41 %) | -5.5 % (41 %) | -264.8 % (4 %) |

By BTC regime, 1× costs: annualised mean return of the pooled series per unit (share of the bars).

| strategy | BEAR_HIGH_VOL | BEAR_LOW_VOL | BULL_HIGH_VOL | BULL_LOW_VOL | SIDEWAYS |
|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | -30.8 % (7 %) | -77.9 % (4 %) | +94.2 % (9 %) | +100.0 % (5 %) | -41.7 % (75 %) |
| bos_choch/leg_following | -89.4 % (7 %) | +19.3 % (4 %) | +95.1 % (9 %) | +53.6 % (5 %) | -43.4 % (75 %) |
| buy_hold | -375.3 % (7 %) | +245.1 % (4 %) | -110.5 % (9 %) | +341.1 % (5 %) | -12.5 % (75 %) |
| donchian_20_55/long_short | -149.9 % (7 %) | +182.8 % (4 %) | +12.2 % (9 %) | +138.9 % (5 %) | +39.4 % (75 %) |
| tsm_12_1/long_flat | -368.0 % (7 %) | +95.1 % (4 %) | -66.4 % (9 %) | +314.8 % (5 %) | -1.1 % (75 %) |
| tsm_12_1/long_short | -372.2 % (7 %) | +84.1 % (4 %) | -51.7 % (9 %) | +418.1 % (5 %) | +0.1 % (75 %) |

## 2. Per-coin strategies across the coins

Source: `phase1/cross_coin.csv` (window `w2009`, 1× costs, the nine voting coins, one run per coin).

| envelope | strategy | coins | Sharpe median | min | max | coins > 0 | net return median | min | max | drawdown median | max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| signal level | bos_choch/bos_entry_choch_exit | 9 | -0.37 | -0.87 | +0.67 | 4 | -1.03 | -2.13 | +2.33 | 2.26 | 3.31 |
| signal level | bos_choch/leg_following | 9 | +0.07 | -1.20 | +0.62 | 5 | +0.26 | -3.59 | +1.80 | 2.33 | 3.83 |
| signal level | buy_hold | 9 | -0.14 | -0.34 | +0.07 | 2 | -0.33 | -1.44 | +0.80 | 3.81 | 10.25 |
| signal level | donchian_20_55/long_short | 9 | +0.25 | -0.77 | +0.77 | 6 | +1.58 | -2.03 | +3.45 | 2.52 | 12.97 |
| signal level | tsm_12_1/long_flat | 9 | -0.21 | -0.34 | +0.47 | 3 | -0.48 | -1.00 | +0.94 | 2.08 | 13.67 |
| signal level | tsm_12_1/long_short | 9 | -0.04 | -0.44 | +0.73 | 4 | -0.10 | -1.79 | +1.44 | 2.33 | 13.92 |
| as it stands | bos_choch/bos_entry_choch_exit | 9 | -0.14 | -0.61 | +0.46 | 4 | -0.05 | -0.10 | +0.11 | 0.15 | 0.16 |
| as it stands | bos_choch/leg_following | 9 | +0.10 | -0.60 | +0.76 | 5 | +0.01 | -0.11 | +0.34 | 0.15 | 0.16 |
| as it stands | buy_hold | 9 | -0.42 | -1.21 | +1.33 | 4 | -0.09 | -0.14 | +0.64 | 0.15 | 0.16 |
| as it stands | donchian_20_55/long_short | 9 | -0.08 | -1.12 | +1.20 | 4 | -0.03 | -0.14 | +0.63 | 0.15 | 0.16 |
| as it stands | flat | 1 | +0.00 | +0.00 | +0.00 | 0 | +0.00 | +0.00 | +0.00 | 0.00 | 0.00 |
| as it stands | tsm_12_1/long_flat | 9 | +0.20 | -1.24 | +1.31 | 7 | +0.04 | -0.15 | +0.72 | 0.15 | 0.17 |
| as it stands | tsm_12_1/long_short | 9 | +0.12 | -1.24 | +0.79 | 6 | +0.02 | -0.15 | +0.27 | 0.15 | 0.16 |

## 3. Per-coin strategies as the system stands

Source: `phase1/runs.csv` (step `coin`, envelope `asis`: `config/risk/phase1.yaml`, 2,000 USD of equity and a
1,000 USD unit, window `w2009`). A run is counted as halted when it records a drawdown halt or a stop.

| coins | strategy | costs | runs | halted | net return median | min | max | max drawdown median | share of closes halted, median |
|---|---|---|---|---|---|---|---|---|---|
| voting | bos_choch/bos_entry_choch_exit | 1× | 9 | 9 | -4.7 % | -9.6 % | +10.6 % | 15.2 % | 0.87 |
| voting | bos_choch/bos_entry_choch_exit | 2× | 9 | 9 | -5.0 % | -10.1 % | +10.1 % | 15.2 % | 0.89 |
| voting | bos_choch/leg_following | 1× | 9 | 9 | +1.2 % | -11.3 % | +34.1 % | 15.2 % | 0.86 |
| voting | bos_choch/leg_following | 2× | 9 | 9 | -2.4 % | -11.7 % | +7.5 % | 15.2 % | 0.89 |
| voting | buy_hold | 1× | 9 | 9 | -8.9 % | -13.8 % | +63.8 % | 15.2 % | 0.86 |
| voting | buy_hold | 2× | 9 | 9 | +14.1 % | -13.7 % | +63.0 % | 15.4 % | 0.86 |
| voting | donchian_20_55/long_short | 1× | 9 | 9 | -3.1 % | -14.4 % | +63.0 % | 15.3 % | 0.86 |
| voting | donchian_20_55/long_short | 2× | 9 | 9 | -3.4 % | -13.9 % | +62.1 % | 15.3 % | 0.86 |
| voting | flat | 1× | 1 | 0 | +0.0 % | +0.0 % | +0.0 % | 0.0 % | 0.00 |
| voting | tsm_12_1/long_flat | 1× | 9 | 9 | +3.8 % | -15.4 % | +72.3 % | 15.4 % | 0.74 |
| voting | tsm_12_1/long_flat | 2× | 9 | 9 | +3.6 % | -15.2 % | +71.9 % | 15.3 % | 0.74 |
| voting | tsm_12_1/long_short | 1× | 9 | 9 | +1.7 % | -15.4 % | +27.1 % | 15.4 % | 0.77 |
| voting | tsm_12_1/long_short | 2× | 9 | 9 | +1.5 % | -15.3 % | +26.5 % | 15.3 % | 0.77 |
| stress | bos_choch/bos_entry_choch_exit | 1× | 6 | 5 | +2.9 % | -16.5 % | +26.4 % | 15.5 % | 0.93 |
| stress | bos_choch/bos_entry_choch_exit | 2× | 6 | 5 | +2.3 % | -16.7 % | +26.0 % | 15.8 % | 0.93 |
| stress | bos_choch/leg_following | 1× | 6 | 5 | +22.8 % | -10.3 % | +25.2 % | 15.3 % | 0.93 |
| stress | bos_choch/leg_following | 2× | 6 | 5 | +22.4 % | -10.5 % | +24.0 % | 15.7 % | 0.93 |
| stress | buy_hold | 1× | 6 | 6 | -12.1 % | -18.5 % | +51.1 % | 16.1 % | 0.98 |
| stress | buy_hold | 2× | 6 | 6 | -11.8 % | -18.7 % | +51.1 % | 15.9 % | 0.98 |
| stress | donchian_20_55/long_short | 1× | 6 | 5 | -11.5 % | -12.4 % | +13.8 % | 15.5 % | 0.75 |
| stress | donchian_20_55/long_short | 2× | 6 | 5 | -11.2 % | -12.1 % | +14.1 % | 15.3 % | 0.75 |
| stress | tsm_12_1/long_flat | 1× | 6 | 2 | +0.0 % | -9.6 % | +27.9 % | 7.3 % | 0.00 |
| stress | tsm_12_1/long_flat | 2× | 6 | 2 | +0.0 % | -9.6 % | +27.1 % | 7.4 % | 0.00 |
| stress | tsm_12_1/long_short | 1× | 6 | 3 | +0.0 % | -9.6 % | +27.9 % | 14.9 % | 0.03 |
| stress | tsm_12_1/long_short | 2× | 6 | 3 | +0.0 % | -9.6 % | +27.1 % | 14.9 % | 0.03 |

## 4. The stress set

Source: `phase1/runs.csv` (step `coin`, envelope `sig`, tier `stress`, 1× costs): the six coins whose funding
ended by January 2023. They are reported and do not vote. Returns are per unit of notional.

| coin | strategy | bars | net return | Sharpe | max drawdown | worst month |
|---|---|---|---|---|---|---|
| BTTUSDT | bos_choch/bos_entry_choch_exit | 6788 | -0.67 | -0.79 | 1.18 | -0.48 (2021-04) |
| BTTUSDT | bos_choch/leg_following | 6788 | -0.69 | -0.68 | 1.33 | -0.63 (2021-04) |
| BTTUSDT | buy_hold | 6788 | -0.86 | -1.37 | 0.93 | -0.36 (2021-05) |
| BTTUSDT | donchian_20_55/long_short | 6788 | -1.00 | -1.46 | 1.00 | -0.54 (2021-06) |
| BTTUSDT | tsm_12_1/long_flat | 6788 | +0.00 | +0.00 | 0.00 | +0.00 (2021-04) |
| BTTUSDT | tsm_12_1/long_short | 6788 | +0.00 | +0.00 | 0.00 | +0.00 (2021-04) |
| BZRXUSDT | bos_choch/bos_entry_choch_exit | 11279 | +0.40 | +0.22 | 1.18 | -0.51 (2021-11) |
| BZRXUSDT | bos_choch/leg_following | 11279 | -0.19 | -0.09 | 1.79 | -0.57 (2021-01) |
| BZRXUSDT | buy_hold | 11279 | -0.41 | -0.70 | 0.50 | -0.30 (2020-09) |
| BZRXUSDT | donchian_20_55/long_short | 11279 | -0.31 | -0.10 | 1.89 | -0.71 (2021-05) |
| BZRXUSDT | tsm_12_1/long_flat | 11279 | -0.21 | -0.23 | 0.94 | -0.48 (2021-11) |
| BZRXUSDT | tsm_12_1/long_short | 11279 | -0.21 | -0.23 | 0.94 | -0.48 (2021-11) |
| DODOUSDT | bos_choch/bos_entry_choch_exit | 11084 | +0.87 | +0.53 | 1.38 | -0.73 (2021-09) |
| DODOUSDT | bos_choch/leg_following | 11084 | -0.34 | -0.19 | 2.32 | -0.84 (2021-09) |
| DODOUSDT | buy_hold | 11084 | -1.15 | -1.21 | 1.53 | -0.42 (2021-02) |
| DODOUSDT | donchian_20_55/long_short | 11084 | +1.33 | +1.09 | 0.65 | -0.37 (2021-09) |
| DODOUSDT | tsm_12_1/long_flat | 11084 | +0.00 | +0.00 | 0.00 | +0.00 (2021-02) |
| DODOUSDT | tsm_12_1/long_short | 11084 | +0.69 | +1.21 | 0.56 | -0.13 (2022-03) |
| LENDUSDT | bos_choch/bos_entry_choch_exit | 936 | +0.23 | +1.45 | 0.38 | +0.05 (2020-10) |
| LENDUSDT | bos_choch/leg_following | 936 | +0.23 | +1.35 | 0.45 | +0.06 (2020-10) |
| LENDUSDT | buy_hold | 936 | -0.31 | -2.00 | 0.49 | -0.26 (2020-09) |
| LENDUSDT | donchian_20_55/long_short | 936 | +0.00 | +0.00 | 0.00 | +0.00 (2020-09) |
| LENDUSDT | tsm_12_1/long_flat | 936 | +0.00 | +0.00 | 0.00 | +0.00 (2020-09) |
| LENDUSDT | tsm_12_1/long_short | 936 | +0.00 | +0.00 | 0.00 | +0.00 (2020-09) |
| LUNAUSDT | bos_choch/bos_entry_choch_exit | 11145 | +3.21 | +1.54 | 1.24 | -0.76 (2021-09) |
| LUNAUSDT | bos_choch/leg_following | 11145 | +3.97 | +1.59 | 1.68 | -0.35 (2021-04) |
| LUNAUSDT | buy_hold | 11145 | -2.48 | -0.04 | 75.57 | -49.79 (2022-05) |
| LUNAUSDT | donchian_20_55/long_short | 11145 | +2.54 | +1.12 | 1.88 | -1.01 (2021-09) |
| LUNAUSDT | tsm_12_1/long_flat | 11145 | +0.24 | +0.26 | 1.12 | -0.99 (2022-05) |
| LUNAUSDT | tsm_12_1/long_short | 11145 | +0.24 | +0.26 | 1.12 | -0.99 (2022-05) |
| YFIIUSDT | bos_choch/bos_entry_choch_exit | 13947 | -1.54 | -0.71 | 2.80 | -1.11 (2021-09) |
| YFIIUSDT | bos_choch/leg_following | 13947 | -1.23 | -0.49 | 2.74 | -1.21 (2021-09) |
| YFIIUSDT | buy_hold | 13947 | -0.86 | -0.75 | 0.91 | -0.54 (2020-09) |
| YFIIUSDT | donchian_20_55/long_short | 13947 | -1.70 | -0.71 | 1.84 | -0.95 (2021-09) |
| YFIIUSDT | tsm_12_1/long_flat | 13947 | -0.50 | -0.79 | 0.76 | -0.17 (2021-12) |
| YFIIUSDT | tsm_12_1/long_short | 13947 | -0.50 | -0.79 | 0.76 | -0.17 (2021-12) |

## 5. The books

Source: `phase1/runs.csv` (steps `portfolio` and `portfolio_signal_level`): the 237-symbol set with the
causal daily universe, 2020-02-01 to 2023-01-31, read on equity. `as it stands` is `config/risk/h3.yaml`.

| envelope | strategy | costs | net return | return / yr | volatility / yr | Sharpe | 95 % interval | max drawdown | worst month | turnover / yr | gross mean | halts | stops | closes halted |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as it stands | market_ew | 1× | +1.6 % | +0.5 % | 25.1 % | +0.15 | [-0.89, +1.33] | 26.0 % | -22.8 % (2020-09) | 36.1 | 0.13 | 4 | 1 | 0.79 |
| as it stands | market_vol_targeted | 1× | +11.1 % | +3.6 % | 5.2 % | +0.70 | [-0.36, +1.78] | 10.4 % | -2.6 % (2022-04) | 0.8 | 0.05 | 0 | 0 | 0.00 |
| as it stands | btc_buy_hold | 1× | +6.5 % | +2.1 % | 6.7 % | +0.35 | [-0.77, +1.53] | 11.7 % | -5.6 % (2021-05) | 0.2 | 0.07 | 0 | 0 | 0.00 |
| as it stands | rank_carry | 1× | +53.7 % | +15.4 % | 4.9 % | +2.94 | [+1.73, +4.02] | 4.5 % | -1.3 % (2022-04) | 41.0 | 0.16 | 0 | 0 | 0.00 |
| as it stands | rank_carry_buffered | 1× | +51.0 % | +14.7 % | 5.0 % | +2.77 | [+1.57, +3.83] | 3.9 % | -1.5 % (2022-02) | 30.8 | 0.20 | 0 | 0 | 0.00 |
| as it stands | naive_carry | 1× | +0.1 % | +0.0 % | 4.8 % | +0.03 | [-1.04, +1.09] | 10.7 % | -2.9 % (2023-01) | 10.7 | 0.07 | 0 | 0 | 0.00 |
| as it stands | rank_momentum | 1× | +28.2 % | +8.6 % | 4.8 % | +1.76 | [+0.53, +3.03] | 4.6 % | -2.1 % (2022-05) | 24.4 | 0.13 | 0 | 0 | 0.00 |
| as it stands | rank_momentum_buffered | 1× | +25.0 % | +7.7 % | 4.7 % | +1.62 | [+0.38, +2.89] | 5.1 % | -2.2 % (2022-05) | 16.0 | 0.16 | 0 | 0 | 0.00 |
| as it stands | naive_momentum | 1× | +12.8 % | +4.1 % | 4.9 % | +0.84 | [-0.22, +1.96] | 4.6 % | -1.9 % (2022-02) | 7.3 | 0.07 | 0 | 0 | 0.00 |
| as it stands | flat | 1× | +0.0 % | +0.0 % | 0.0 % | +0.00 | [+0.00, +0.00] | 0.0 % | +0.0 % (2020-02) | 0.0 | 0.00 | 0 | 0 | 0.00 |
| as it stands | market_ew | 2× | -8.0 % | -2.7 % | 15.8 % | -0.10 | [-1.19, +0.87] | 25.2 % | -18.7 % (2020-05) | 11.1 | 0.03 | 2 | 1 | 0.91 |
| as it stands | market_vol_targeted | 2× | +11.0 % | +3.5 % | 5.2 % | +0.69 | [-0.36, +1.78] | 10.4 % | -2.6 % (2022-04) | 0.8 | 0.05 | 0 | 0 | 0.00 |
| as it stands | btc_buy_hold | 2× | +6.5 % | +2.1 % | 6.7 % | +0.35 | [-0.77, +1.53] | 11.7 % | -5.6 % (2021-05) | 0.2 | 0.07 | 0 | 0 | 0.00 |
| as it stands | rank_carry | 2× | +45.7 % | +13.4 % | 4.9 % | +2.58 | [+1.36, +3.65] | 5.0 % | -1.5 % (2022-04) | 39.9 | 0.16 | 0 | 0 | 0.00 |
| as it stands | rank_carry_buffered | 2× | +44.4 % | +13.0 % | 5.0 % | +2.47 | [+1.29, +3.54] | 4.3 % | -1.6 % (2022-02) | 30.0 | 0.20 | 0 | 0 | 0.00 |
| as it stands | naive_carry | 2× | -1.8 % | -0.6 % | 4.8 % | -0.10 | [-1.17, +0.97] | 11.0 % | -3.0 % (2023-01) | 10.6 | 0.07 | 0 | 0 | 0.00 |
| as it stands | rank_momentum | 2× | +23.0 % | +7.1 % | 4.8 % | +1.47 | [+0.24, +2.74] | 5.5 % | -2.3 % (2022-05) | 23.9 | 0.13 | 0 | 0 | 0.00 |
| as it stands | rank_momentum_buffered | 2× | +22.4 % | +7.0 % | 4.7 % | +1.47 | [+0.24, +2.73] | 5.4 % | -2.3 % (2022-05) | 15.8 | 0.16 | 0 | 0 | 0.00 |
| as it stands | naive_momentum | 2× | +11.6 % | +3.7 % | 4.9 % | +0.77 | [-0.30, +1.89] | 4.9 % | -1.9 % (2022-02) | 7.2 | 0.07 | 0 | 0 | 0.00 |
| signal level | market_ew | 1× | +632.6 % | +94.1 % | 57.5 % | +1.44 | [+0.43, +2.50] | 35.8 % | -16.8 % (2020-09) | 14.1 | 0.47 | 0 | 0 | 0.00 |
| signal level | market_vol_targeted | 1× | +11.2 % | +3.6 % | 5.2 % | +0.70 | [-0.35, +1.79] | 10.3 % | -2.5 % (2022-04) | 0.8 | 0.05 | 0 | 0 | 0.00 |
| signal level | btc_buy_hold | 1× | -4.5 % | -1.5 % | 23.3 % | +0.05 | [-1.08, +1.20] | 43.0 % | -17.5 % (2021-05) | 0.0 | 0.28 | 0 | 0 | 0.00 |
| signal level | market_ew | 2× | +630.0 % | +93.9 % | 57.5 % | +1.44 | [+0.43, +2.49] | 36.0 % | -16.9 % (2020-09) | 14.1 | 0.47 | 0 | 0 | 0.00 |
| signal level | market_vol_targeted | 2× | +11.1 % | +3.6 % | 5.2 % | +0.70 | [-0.36, +1.78] | 10.3 % | -2.6 % (2022-04) | 0.8 | 0.05 | 0 | 0 | 0.00 |
| signal level | btc_buy_hold | 2× | -4.5 % | -1.5 % | 23.3 % | +0.05 | [-1.08, +1.20] | 43.0 % | -17.5 % (2021-05) | 0.0 | 0.28 | 0 | 0 | 0.00 |

What the net result is made of, over the starting equity (a positive funding figure was paid):

| envelope | strategy | costs | net | price moves | slippage | fees | funding |
|---|---|---|---|---|---|---|---|
| as it stands | market_ew | 1× | +1.6 % | +18.1 % | 2.1 % | 4.3 % | +10.0 % |
| as it stands | market_vol_targeted | 1× | +11.1 % | +14.4 % | 0.0 % | 0.1 % | +3.1 % |
| as it stands | btc_buy_hold | 1× | +6.5 % | +12.6 % | 0.0 % | 0.0 % | +6.0 % |
| as it stands | rank_carry | 1× | +53.7 % | +45.3 % | 2.4 % | 4.9 % | -15.7 % |
| as it stands | rank_carry_buffered | 1× | +51.0 % | +41.1 % | 1.8 % | 3.7 % | -15.4 % |
| as it stands | naive_carry | 1× | +0.1 % | -3.0 % | 0.6 % | 1.3 % | -5.1 % |
| as it stands | rank_momentum | 1× | +28.2 % | +31.0 % | 1.4 % | 2.9 % | -1.6 % |
| as it stands | rank_momentum_buffered | 1× | +25.0 % | +26.6 % | 0.9 % | 1.9 % | -1.3 % |
| as it stands | naive_momentum | 1× | +12.8 % | +16.7 % | 0.4 % | 0.9 % | +2.6 % |
| as it stands | flat | 1× | +0.0 % | +0.0 % | 0.0 % | 0.0 % | -0.0 % |
| as it stands | market_ew | 2× | -8.0 % | -3.4 % | 1.3 % | 2.7 % | +0.7 % |
| as it stands | market_vol_targeted | 2× | +11.0 % | +14.4 % | 0.1 % | 0.2 % | +3.1 % |
| as it stands | btc_buy_hold | 2× | +6.5 % | +12.6 % | 0.0 % | 0.1 % | +6.0 % |
| as it stands | rank_carry | 2× | +45.7 % | +44.7 % | 4.6 % | 9.6 % | -15.3 % |
| as it stands | rank_carry_buffered | 2× | +44.4 % | +40.0 % | 3.5 % | 7.2 % | -15.0 % |
| as it stands | naive_carry | 2× | -1.8 % | -3.0 % | 1.2 % | 2.5 % | -5.1 % |
| as it stands | rank_momentum | 2× | +23.0 % | +30.0 % | 2.8 % | 5.7 % | -1.6 % |
| as it stands | rank_momentum_buffered | 2× | +22.4 % | +26.7 % | 1.8 % | 3.8 % | -1.3 % |
| as it stands | naive_momentum | 2× | +11.6 % | +16.8 % | 0.8 % | 1.7 % | +2.6 % |
| signal level | market_ew | 1× | +632.6 % | +839.5 % | 0.8 % | 1.7 % | +204.4 % |
| signal level | market_vol_targeted | 1× | +11.2 % | +14.4 % | 0.0 % | 0.1 % | +3.1 % |
| signal level | btc_buy_hold | 1× | -4.5 % | +16.9 % | 0.0 % | 0.0 % | +21.4 % |
| signal level | market_ew | 2× | +630.0 % | +838.9 % | 1.7 % | 3.4 % | +203.9 % |
| signal level | market_vol_targeted | 2× | +11.1 % | +14.5 % | 0.1 % | 0.2 % | +3.1 % |
| signal level | btc_buy_hold | 2× | -4.5 % | +16.9 % | 0.0 % | 0.0 % | +21.4 % |

Source: `phase1/by_year.csv`. By calendar year at 1× costs: the return of the year on equity and, in
brackets, the Sharpe ratio of its hours.

| envelope | strategy | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|
| as it stands | market_ew | +1.6 % (+0.27) | +0.0 % (+0.00) | +0.0 % (+0.00) | +0.0 % (+0.00) |
| as it stands | market_vol_targeted | +7.7 % (+1.70) | +7.2 % (+1.17) | -8.0 % (-1.84) | +4.6 % (+8.95) |
| as it stands | btc_buy_hold | +11.4 % (+1.98) | -0.4 % (+0.01) | -5.0 % (-1.62) | +1.1 % (+7.79) |
| as it stands | rank_carry | +20.8 % (+3.97) | +22.5 % (+4.35) | +1.5 % (+0.35) | +2.3 % (+3.72) |
| as it stands | rank_carry_buffered | +21.6 % (+4.06) | +20.5 % (+3.78) | -0.5 % (-0.09) | +3.6 % (+5.98) |
| as it stands | naive_carry | -3.7 % (-0.83) | -4.9 % (-0.91) | +12.6 % (+2.90) | -2.9 % (-5.56) |
| as it stands | rank_momentum | +12.4 % (+2.58) | +9.3 % (+1.94) | +2.8 % (+0.64) | +1.5 % (+2.79) |
| as it stands | rank_momentum_buffered | +11.2 % (+2.47) | +7.7 % (+1.60) | +2.6 % (+0.60) | +1.8 % (+3.44) |
| as it stands | naive_momentum | +2.8 % (+0.67) | +6.7 % (+1.19) | +0.4 % (+0.11) | +2.4 % (+4.76) |
| as it stands | flat | +0.0 % (+0.00) | +0.0 % (+0.00) | +0.0 % (+0.00) | +0.0 % (+0.00) |
| signal level | market_ew | +198.9 % (+1.92) | +172.1 % (+1.88) | -14.2 % (-1.24) | +5.0 % (+6.21) |
| signal level | market_vol_targeted | +7.7 % (+1.70) | +7.2 % (+1.17) | -7.9 % (-1.82) | +4.6 % (+8.95) |
| signal level | btc_buy_hold | +21.8 % (+2.50) | +1.8 % (+0.22) | -29.0 % (-1.57) | +8.4 % (+7.97) |

## 6. Phase 3: the acceptance rule

Source: `phase3/acceptance.json`. N = 46 variants; V is computed from 46 of them. `better` is line 1, `years` line 2, the difference and its interval
line 3, the drawdown columns line 4 (the base, the overlay, and the base scaled to the overlay's exposure),
`timing` line 5's share of shifts, `p` line 9's deflated p-value. For a book the series is the book's own.

| kind | candidate | value | verdict | lines failed | better | years | Sharpe base → overlay | difference 1× [95 %] | 2× | drawdown base → overlay (matched) | timing | turnover ratio | p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| coin | loss_brake on bos_choch/bos_entry_choch_exit | loss_brake:0.20 | fail | 1 3 4 5 6 9 | 4/9 | 2 | -0.40 → -0.26 | +0.14 [-0.48, +0.76] | +0.18 | 1.05 → 0.55 (0.46) | 0.569 | 0.35 | 0.79 |
| coin | loss_brake on bos_choch/leg_following | loss_brake:0.20 | fail | 1 2 3 4 5 7 9 | 1/9 | 1 | -0.39 → -0.78 | -0.39 [-1.08, +0.34] | -0.36 | 1.13 → 0.63 (0.40) | 0.993 | 0.31 | 0.90 |
| coin | loss_brake on buy_hold | loss_brake:0.20 | fail | 1 3 5 6 7 9 | 1/9 | 2 | -0.08 → -0.07 | +0.01 [-0.03, +0.04] | +0.01 | 3.82 → 3.68 (3.70) | 0.498 | 0.94 | 0.88 |
| coin | loss_brake on donchian_20_55/long_short | loss_brake:0.20 | fail | 1 3 4 5 7 9 | 2/9 | 3 | +0.29 → +0.33 | +0.04 [-0.19, +0.28] | +0.04 | 2.19 → 1.18 (1.21) | 0.381 | 0.52 | 0.97 |
| coin | loss_limit on bos_choch/bos_entry_choch_exit | loss_limit:0.10 | fail | 1 3 5 6 7 9 | 6/9 | 2 | -0.40 → -0.43 | -0.02 [-0.16, +0.12] | -0.03 | 1.05 → 0.98 (1.02) | 0.598 | 1.00 | 0.94 |
| coin | loss_limit on bos_choch/leg_following | loss_limit:0.10 | fail | 1 3 4 5 6 7 9 | 2/9 | 2 | -0.39 → -0.44 | -0.05 [-0.34, +0.28] | -0.06 | 1.13 → 1.20 (1.05) | 0.791 | 1.00 | 0.94 |
| coin | loss_limit on donchian_20_55/long_short | loss_limit:0.10 | fail | 1 3 4 5 6 7 9 | 2/9 | 2 | +0.29 → +0.16 | -0.12 [-1.11, +0.81] | -0.13 | 2.19 → 0.59 (1.07) | 0.636 | 0.97 | 0.97 |
| coin | regime_gate on bos_choch/bos_entry_choch_exit | regime_gate | fail | 1 2 3 4 5 7 9 | 3/9 | 1 | -0.40 → -0.62 | -0.22 [-0.63, +0.17] | -0.18 | 1.05 → 1.07 (0.78) | 0.820 | 0.60 | 0.99 |
| coin | regime_gate on bos_choch/leg_following | regime_gate | fail | 1 2 3 4 5 7 9 | 1/9 | 0 | -0.39 → -0.92 | -0.53 [-0.97, -0.15] | -0.49 | 1.13 → 1.66 (0.79) | 0.963 | 0.65 | 1.00 |
| coin | regime_gate on buy_hold | regime_gate | fail | 3 4 5 7 9 | 7/9 | 2 | -0.08 → -0.04 | +0.04 [-0.18, +0.29] | +0.04 | 3.82 → 6.29 (5.35) | 0.197 | 1.20 | 0.93 |
| coin | regime_gate on donchian_20_55/long_short | regime_gate | fail | 3 4 5 9 | 7/9 | 2 | +0.29 → +0.33 | +0.04 [-0.04, +0.13] | +0.04 | 2.19 → 2.23 (2.14) | 0.304 | 0.92 | 0.69 |
| coin | vol_scaled on bos_choch/bos_entry_choch_exit | vol_scaled:0.60 | fail | 9 | 8/9 | 3 | -0.40 → +0.07 | +0.47 [+0.08, +0.88] | +0.46 | 1.05 → 0.41 (0.65) | 0.043 | 0.60 | 0.54 |
| coin | vol_scaled on bos_choch/leg_following | vol_scaled:0.60 | fail | 3 4 9 | 7/9 | 3 | -0.39 → -0.07 | +0.31 [-0.07, +0.69] | +0.30 | 1.13 → 0.47 (0.69) | 0.041 | 0.60 | 0.66 |
| coin | vol_scaled on buy_hold | vol_scaled:0.60 | fail | 1 2 3 4 5 9 | 3/9 | 1 | -0.08 → -0.06 | +0.02 [-0.07, +0.12] | +0.02 | 3.82 → 3.15 (3.08) | 0.498 | 0.73 | 0.89 |
| coin | vol_scaled on donchian_20_55/long_short | vol_scaled:0.60 | fail | 1 3 5 9 | 5/9 | 2 | +0.29 → +0.39 | +0.10 [-0.16, +0.37] | +0.10 | 2.19 → 1.07 (1.43) | 0.302 | 0.68 | 0.96 |
| book | book_brake on market_ew | book_brake:0.075 | fail | 2 3 4 5 6 7 9 | — | 1 | +0.15 → +0.19 | +0.04 [-0.56, +0.62] | +0.16 | 0.26 → 0.26 (0.24) | 0.101 | 0.68 | 0.94 |
| book | book_brake on rank_carry_buffered | book_brake:0.075 | fail | 2 3 4 5 6 7 9 | — | 0 | +2.77 → +2.77 | +0.00 [+0.00, +0.00] | +0.00 | 0.04 → 0.04 (0.04) | 0.349 | 1.00 | 0.95 |
| book | book_brake on rank_momentum | book_brake:0.075 | fail | 2 3 4 5 6 7 9 | — | 0 | +1.76 → +1.76 | +0.00 [+0.00, +0.00] | +0.00 | 0.05 → 0.05 (0.05) | 0.360 | 1.00 | 0.95 |

## 7. Phase 4: the signal acted on late

Source: `phase4/controls.json`, table `lagged`. Each cell is the Sharpe ratio with the decision acted on k
bars late and, in brackets, the paired 95 % interval of its difference to k = 0. A lag run is a control and
is carried nowhere.

| strategy | needs the first bar | better when late at k = | k = 0 | k = 1 | k = 2 | k = 4 | k = 8 | k = 24 |
|---|---|---|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | no | 1, 2, 4, 8, 24 | -0.40 | -0.30 [-0.06, +0.27] | -0.14 [+0.04, +0.48] | -0.00 [+0.10, +0.72] | -0.12 [-0.12, +0.70] | +0.41 [+0.12, +1.52] |
| bos_choch/leg_following | no | 1, 2, 4, 8, 24 | -0.39 | -0.27 [-0.10, +0.34] | -0.07 [+0.03, +0.62] | +0.10 [+0.13, +0.88] | -0.32 [-0.44, +0.61] | +0.49 [-0.03, +1.76] |
| donchian_20_55/long_short | no | 1, 2, 4, 24 | +0.29 | +0.30 [-0.12, +0.15] | +0.29 [-0.07, +0.07] | +0.32 [-0.07, +0.14] | +0.22 [-0.23, +0.08] | +0.36 [-0.20, +0.35] |
| tsm_12_1/long_flat | no | 1, 2, 8 | -0.08 | -0.07 [-0.03, +0.05] | -0.08 [-0.01, +0.01] | -0.08 [-0.03, +0.02] | -0.07 [-0.01, +0.02] | -0.10 [-0.06, +0.01] |
| tsm_12_1/long_short | no | 1, 2 | -0.03 | -0.01 [-0.02, +0.05] | -0.02 [-0.02, +0.02] | -0.04 [-0.05, +0.02] | -0.03 [-0.02, +0.02] | -0.05 [-0.07, +0.01] |

## 8. Phase 4: no single coin or month

Source: `phase4/controls.json`, table `leave_one_out`: the pooled Sharpe ratio without each coin and without
each calendar month.

| strategy | costs | Sharpe | lowest without a coin | highest without a coin | lowest without a month | highest without a month | sign kept: coin | month |
|---|---|---|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | 1× | -0.40 | -0.67 (ETCUSDT) | -0.26 (IOTAUSDT) | -0.71 (2021-02) | -0.20 (2021-01) | yes | yes |
| bos_choch/bos_entry_choch_exit | 2× | -0.53 | -0.80 (ETCUSDT) | -0.38 (IOTAUSDT) | -0.84 (2021-02) | -0.33 (2021-01) | yes | yes |
| bos_choch/leg_following | 1× | -0.39 | -0.58 (ETCUSDT) | -0.16 (ZECUSDT) | -0.66 (2021-02) | -0.21 (2021-03) | yes | yes |
| bos_choch/leg_following | 2× | -0.53 | -0.72 (ETCUSDT) | -0.30 (ZECUSDT) | -0.81 (2021-02) | -0.35 (2021-03) | yes | yes |
| buy_hold | 1× | -0.08 | -0.12 (ETHUSDT) | -0.05 (LINKUSDT) | -0.23 (2021-10) | +0.10 (2022-04) | yes | no |
| buy_hold | 2× | -0.08 | -0.12 (ETHUSDT) | -0.05 (LINKUSDT) | -0.23 (2021-10) | +0.10 (2022-04) | yes | no |
| donchian_20_55/long_short | 1× | +0.29 | +0.20 (BTCUSDT) | +0.38 (LINKUSDT) | +0.14 (2021-02) | +0.36 (2021-05) | yes | yes |
| donchian_20_55/long_short | 2× | +0.28 | +0.20 (BTCUSDT) | +0.37 (LINKUSDT) | +0.14 (2021-02) | +0.36 (2021-05) | yes | yes |
| tsm_12_1/long_flat | 1× | -0.08 | -0.18 (ETCUSDT) | -0.05 (ATOMUSDT) | -0.24 (2021-04) | +0.05 (2022-01) | yes | no |
| tsm_12_1/long_flat | 2× | -0.08 | -0.18 (ETCUSDT) | -0.05 (ATOMUSDT) | -0.24 (2021-04) | +0.05 (2022-01) | yes | no |
| tsm_12_1/long_short | 1× | -0.03 | -0.08 (ETCUSDT) | +0.04 (ATOMUSDT) | -0.18 (2021-04) | +0.10 (2022-01) | no | no |
| tsm_12_1/long_short | 2× | -0.03 | -0.08 (ETCUSDT) | +0.04 (ATOMUSDT) | -0.18 (2021-04) | +0.10 (2022-01) | no | no |

## 9. Phase 4: random entries at the same exposure

Source: `phase4/controls.json`, tables `shift_null` and `replay`. The share of the circular shifts (every
offset from 720 hours) whose pooled Sharpe ratio is at least the realised one.

**Engine cross-check: not validated** — 9 of 15 replay runs are within the bounds of addendum 3; by that addendum the shares below are reported and not read.

| strategy | costs | realised Sharpe | null mean | null 5 % to 95 % | share at least | ties to the engine | reading |
|---|---|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | 1× | -0.40 | -0.35 | -1.15 to +0.50 | 0.526 | yes | not distinguishable |
| bos_choch/bos_entry_choch_exit | 2× | -0.53 | -0.47 | -1.28 to +0.37 | 0.546 | yes | not distinguishable |
| bos_choch/leg_following | 1× | -0.39 | -0.36 | -1.18 to +0.53 | 0.506 | yes | not distinguishable |
| bos_choch/leg_following | 2× | -0.53 | -0.49 | -1.33 to +0.38 | 0.523 | yes | not distinguishable |
| buy_hold | 1× | -0.08 | +0.01 | -0.10 to +0.15 | 0.728 | yes | not distinguishable |
| buy_hold | 2× | -0.08 | +0.00 | -0.10 to +0.15 | 0.728 | yes | not distinguishable |
| donchian_20_55/long_short | 1× | +0.29 | -0.14 | -0.97 to +0.72 | 0.138 | yes | not distinguishable |
| donchian_20_55/long_short | 2× | +0.28 | -0.15 | -0.98 to +0.71 | 0.136 | yes | not distinguishable |
| tsm_12_1/long_flat | 1× | -0.07 | -0.06 | -0.88 to +0.75 | 0.525 | no | not tied |
| tsm_12_1/long_flat | 2× | -0.07 | -0.07 | -0.89 to +0.75 | 0.525 | no | not tied |
| tsm_12_1/long_short | 1× | -0.02 | -0.03 | -1.05 to +0.84 | 0.499 | no | not tied |
| tsm_12_1/long_short | 2× | -0.02 | -0.03 | -1.05 to +0.84 | 0.499 | no | not tied |

The replay runs (the engine on a moved path against the calculation at the same shift):

| coin | shift (bars) | engine Sharpe | calculation | gap | ties on its own path | verdict |
|---|---|---|---|---|---|---|
| BTCUSDT | 1713 | -0.37 | -0.37 | -0.004 | yes | within |
| BTCUSDT | 4702 | +0.43 | +0.45 | -0.018 | yes | within |
| BTCUSDT | 6707 | -0.39 | -0.39 | -0.001 | yes | within |
| BTCUSDT | 9911 | -0.39 | -0.43 | +0.045 | yes | within |
| BTCUSDT | 15067 | -1.27 | -1.37 | +0.101 | yes | outside |
| ATOMUSDT | 1713 | -0.97 | -1.08 | +0.113 | yes | outside |
| ATOMUSDT | 4702 | -0.09 | -0.14 | +0.048 | yes | within |
| ATOMUSDT | 6707 | -0.50 | -0.41 | -0.091 | yes | within |
| ATOMUSDT | 9911 | -1.10 | -1.13 | +0.027 | yes | within |
| ATOMUSDT | 15067 | -0.41 | -0.42 | +0.008 | yes | within |
| ZILUSDT | 1713 | -0.59 | -0.55 | -0.039 | yes | within |
| ZILUSDT | 4702 | +0.08 | -0.03 | +0.115 | no | outside |
| ZILUSDT | 6707 | -0.59 | -0.28 | -0.308 | yes | outside |
| ZILUSDT | 9911 | +0.11 | -0.15 | +0.255 | yes | outside |
| ZILUSDT | 15067 | -0.48 | -0.58 | +0.098 | no | outside |

## 10. Phase 4: the books' decisions acted on late

Source: `phase4/controls.json`, table `book_lagged`. Each cell is the Sharpe ratio with the decision acted on k
bars late and, in brackets, the paired 95 % interval of its difference to k = 0. A lag run is a control and
is carried nowhere.

| strategy | needs the first bar | better when late at k = | k = 0 | k = 1 | k = 2 | k = 4 | k = 8 |
|---|---|---|---|---|---|---|---|
| rank_carry_buffered | no | none | +2.77 | +2.68 [-0.33, +0.16] | +2.73 [-0.29, +0.23] | +2.65 [-0.43, +0.23] | +2.42 [-0.77, +0.07] |
| rank_momentum | no | none | +1.76 | +1.67 [-0.37, +0.20] | +1.66 [-0.38, +0.19] | +1.67 [-0.41, +0.25] | +1.38 [-0.77, +0.02] |

## 11. Phase 4: the books' weights moved against the returns

Source: `phase4/controls.json`, table `book_shift_null` (addendum 4): the book's weight matrix moved against
the returns by whole days. `unmet` is the share of the gross held that lies on a bar its symbol does not
have, as the book ran and on average over the shifts; the larger the second, the more the comparison
favours the real book.

| book | costs | realised Sharpe | null mean | null 5 % to 95 % | shifts | share at least | ties | unmet: realised | under a shift | reading |
|---|---|---|---|---|---|---|---|---|---|---|
| market_ew | 1× | +0.15 | +0.10 | -0.73 to +1.17 | 1037 | 0.442 | yes | 0.000 | 0.010 | not distinguishable |
| market_ew | 2× | -0.10 | +0.02 | -0.81 to +0.86 | 1037 | 0.581 | yes | 0.000 | 0.003 | not distinguishable |
| rank_carry_buffered | 1× | +2.39 | -0.04 | -1.01 to +1.07 | 1037 | 0.000 | no | 0.001 | 0.162 | not tied |
| rank_carry_buffered | 2× | +2.09 | -0.29 | -1.23 to +0.79 | 1037 | 0.000 | no | 0.001 | 0.162 | not tied |
| rank_momentum | 1× | +1.77 | -0.37 | -1.67 to +0.64 | 1037 | 0.001 | yes | 0.003 | 0.187 | timing |
| rank_momentum | 2× | +1.48 | -0.63 | -1.93 to +0.37 | 1037 | 0.001 | yes | 0.003 | 0.187 | timing |

The same control with the settlement rates the book's own run logged put before the reference book's.
This form is not the addendum's: it was added after the first reading of the table above (the
addendum's dated note says why) and is reported beside it, not in its place.

| book | costs | engine Sharpe | realised Sharpe | null mean | null 5 % to 95 % | share at least | ties | reading |
|---|---|---|---|---|---|---|---|---|
| market_ew | 1× | +0.15 | +0.15 | +0.10 | -0.73 to +1.17 | 0.442 | yes | not distinguishable |
| market_ew | 2× | -0.10 | -0.10 | +0.02 | -0.81 to +0.86 | 0.581 | yes | not distinguishable |
| rank_carry_buffered | 1× | +2.77 | +2.77 | -0.00 | -0.96 to +1.11 | 0.000 | yes | timing |
| rank_carry_buffered | 2× | +2.47 | +2.47 | -0.25 | -1.20 to +0.83 | 0.000 | yes | timing |
| rank_momentum | 1× | +1.76 | +1.76 | -0.37 | -1.68 to +0.64 | 0.001 | yes | timing |
| rank_momentum | 2× | +1.47 | +1.47 | -0.64 | -1.95 to +0.37 | 0.001 | yes | timing |

## 12. Phase 4: no single symbol or month of a book

Source: `phase4/controls.json`, table `book_attribution`: the symbols and months that carry a book.

| book | Sharpe | largest symbols: share of the result (Sharpe without) | best month | worst month | attribution gap, USD | reading |
|---|---|---|---|---|---|---|
| market_ew | +0.15 | LINKUSDT +0.46 (+0.09); ETHUSDT +0.36 (+0.10); VETUSDT +0.31 (+0.11); ADAUSDT +0.31 (+0.11); ALGOUSDT -0.30 (+0.19) | 2020-07 (without: -0.14) | 2020-09 (without: +0.51) | 0.0000 | computed |
| market_ew | -0.10 | BTCUSDT -0.44 (-0.15); LINKUSDT -0.36 (-0.14); VETUSDT +0.27 (-0.07); ETHUSDT -0.26 (-0.14); EOSUSDT +0.25 (-0.08) | 2020-04 (without: -0.67) | 2020-05 (without: +0.36) | 0.0000 | computed |
| rank_carry_buffered | +2.77 | BNBUSDT +0.12 (+2.39); LINKUSDT +0.11 (+2.42); SOLUSDT +0.11 (+2.46); VETUSDT +0.11 (+2.50); CRVUSDT +0.08 (+2.57) | 2021-02 (without: +2.51) | 2022-02 (without: +2.93) | 0.0000 | computed |
| rank_carry_buffered | +2.47 | BNBUSDT +0.13 (+2.11); LINKUSDT +0.12 (+2.14); SOLUSDT +0.12 (+2.17); VETUSDT +0.12 (+2.20); CRVUSDT +0.09 (+2.28) | 2021-02 (without: +2.20) | 2022-02 (without: +2.63) | 0.0000 | computed |
| rank_momentum | +1.76 | VETUSDT +0.21 (+1.45); ETCUSDT +0.12 (+1.55); WAVESUSDT +0.11 (+1.57); AXSUSDT +0.11 (+1.59); LUNAUSDT +0.11 (+1.58) | 2020-12 (without: +1.52) | 2022-05 (without: +1.96) | 0.0000 | computed |
| rank_momentum | +1.47 | VETUSDT +0.25 (+1.16); WAVESUSDT +0.13 (+1.29); AXSUSDT +0.13 (+1.30); ETCUSDT +0.13 (+1.27); LUNAUSDT +0.12 (+1.29) | 2020-12 (without: +1.23) | 2022-05 (without: +1.68) | 0.0000 | computed |

## 13. The holdout

Source: `holdout/holdout.json` (2023-02-01 to 2024-01-31, opened once). The paired difference is the only
inferential statistic; `consistent` means not contradicted.

| kind | cell | exploration difference | holdout Sharpe base → overlay | difference 1× [95 %] | 2× | exposure ratio | drawdown base → overlay (matched) | worst month base → overlay | reading |
|---|---|---|---|---|---|---|---|---|---|
| coin | vol_scaled:0.60 on bos_choch/bos_entry_choch_exit | +0.47 | -1.22 → -0.92 | +0.30 [+0.03, +0.55] | +0.31 | 0.90 | 0.49 → 0.36 (0.44) | -0.10 → -0.09 | consistent |
| coin | vol_scaled:0.60 on bos_choch/leg_following | +0.31 | -1.64 → -1.33 | +0.30 [+0.01, +0.57] | +0.31 | 0.88 | 0.73 → 0.55 (0.65) | -0.11 → -0.07 | consistent |
| coin | regime_gate on donchian_20_55/long_short | +0.04 | -0.45 → -0.67 | -0.22 [-0.65, +0.19] | -0.22 | 0.88 | 0.45 → 0.51 (0.40) | -0.25 → -0.25 | contradicted |

## 14. Phase 2: what the baselines show of the open defects

Source: `phase2/baselines.json`: what the 409 per-coin runs of Phase 1 show, with no code
changed. S1, the participation cap: entries it cut, and exits that filled in full and were logged as cut.

| envelope | runs | runs with records | records | entries cut | exits logged as cut | USD logged on exits |
|---|---|---|---|---|---|---|
| as it stands | 205 | 87 | 839 | 585 | 254 | 67728 |
| signal level | 204 | 78 | 2023 | 1268 | 755 | 191843 |

S3, the leverage limit: opening orders the engine reduced.

| envelope | strategy | runs | runs with a reduction | reductions | fills |
|---|---|---|---|---|---|
| as it stands | bos_choch/bos_entry_choch_exit | 34 | 0 | 0 | 1162 |
| as it stands | bos_choch/leg_following | 34 | 14 | 48 | 1392 |
| as it stands | buy_hold | 34 | 0 | 0 | 496 |
| as it stands | donchian_20_55/long_short | 34 | 0 | 0 | 592 |
| as it stands | flat | 1 | 0 | 0 | 0 |
| as it stands | tsm_12_1/long_flat | 34 | 0 | 0 | 376 |
| as it stands | tsm_12_1/long_short | 34 | 0 | 0 | 388 |
| signal level | bos_choch/bos_entry_choch_exit | 34 | 0 | 0 | 8514 |
| signal level | bos_choch/leg_following | 34 | 0 | 0 | 10846 |
| signal level | buy_hold | 34 | 0 | 0 | 34 |
| signal level | donchian_20_55/long_short | 34 | 0 | 0 | 712 |
| signal level | tsm_12_1/long_flat | 34 | 0 | 0 | 64 |
| signal level | tsm_12_1/long_short | 34 | 0 | 0 | 100 |

S4, a flatten that does not fill: 192 runs record 1402 flatten requests (a halt, a stop or a daily-loss breach); in 0 of them the position was still open at the next close.

## 15. Phase 2: the open defects patched in a probe

Source: `phase2/probe_s2.json` (probe `s2probe`): 30 pairs of a Phase-1 run and the same run on the probe commit, 2 of them changed.

| coin | strategy | first difference (UTC) | net return | max drawdown | Sharpe | fills | first halt (UTC) |
|---|---|---|---|---|---|---|---|
| BTCUSDT | buy_hold | 2020-09-04T01:59:59.999Z | +63.8 % → +62.7 % | 15.1 % → 15.2 % | +1.33 → +1.31 | 26 → 26 | 2021-05-16T20:59:59.999Z → 2021-05-16T20:59:59.999Z |
| ETHUSDT | buy_hold | 2020-09-06T01:59:59.999Z | -10.6 % → -10.2 % | 15.4 % → 15.0 % | -0.96 → -1.19 | 10 → 10 | 2020-09-08T09:59:59.999Z → 2020-09-08T01:59:59.999Z |

Source: `phase2/probe_s3.json` (probe `s3probe`): 15 pairs of a Phase-1 run and the same run on the probe commit, 3 of them changed.

| coin | strategy | first difference (UTC) | net return | max drawdown | Sharpe | fills | first halt (UTC) |
|---|---|---|---|---|---|---|---|
| BTCUSDT | bos_choch/leg_following | 2020-09-02T07:59:59.999Z | +18.2 % → +18.2 % | 15.1 % → 15.1 % | +0.45 → +0.45 | 142 → 142 | 2021-05-25T02:59:59.999Z → 2021-05-25T02:59:59.999Z |
| ZECUSDT | bos_choch/leg_following | 2020-10-12T14:59:59.999Z | -10.1 % → -10.3 % | 15.2 % → 15.3 % | -0.54 → -0.55 | 10 → 10 | 2020-10-14T18:59:59.999Z → 2020-10-13T18:59:59.999Z |
| DASHUSDT | bos_choch/leg_following | 2020-11-03T03:59:59.999Z | -3.9 % → -3.2 % | 15.1 % → 15.2 % | -0.07 → -0.02 | 56 → 62 | 2021-01-02T00:59:59.999Z → 2021-01-17T07:59:59.999Z |

## 16. The clean rerun

Source: `rerun/rerun.json`: 97 runs made again from a fresh checkout and compared with their
originals file by file (the result files byte for byte; the audit and the trial record without the fields
that name the run).

| step | verdict | original made at | rerun made at | pairs |
|---|---|---|---|---|
| rerun | identical | 31c4350 | 80d663e | 63 |
| rerun | identical | c524c38 | 80d663e | 27 |
| rerun_book | identical | 31c4350 | 80d663e | 3 |
| rerun_book | identical | c524c38 | 80d663e | 1 |
| rerun_reference | identical | 31c4350 | 80d663e | 3 |

A rerun that repeats a committed row of `config/registered_trials_*.json`, held against that row (the
four hashes of its inputs and every metric the row holds):

| rerun | committed row | verdict |
|---|---|---|
| `e71-rr-p1-ref-rank_carry-burnin2020H2-h3limits` | `e46-calibration-rank_carry-burnin-2020H2-h3limits` | identical |
| `e71-rr-p1-ref-rank_momentum-burnin2020H2` | `e51-rank_momentum-burnin` | identical |

## 17. BTCUSDT and ETHUSDT on the whole window

Source: `phase1/runs.csv` (step `coin_full_window`, 1× costs): BTCUSDT and ETHUSDT from 2020-02-01 to
2023-01-31, so that March 2020 is inside the window. A signal-level row is per unit of notional (its return
and drawdown are in units); an as-is row is on the equity of `config/risk/phase1.yaml`.

| coin | strategy | envelope | net return | Sharpe | 95 % interval | max drawdown | worst month | first halt (UTC) |
|---|---|---|---|---|---|---|---|---|
| BTCUSDT | bos_choch/bos_entry_choch_exit | signal level | -0.09 | -0.05 | [-1.18, +1.14] | 1.30 | -0.37 (2021-01) | — |
| BTCUSDT | bos_choch/bos_entry_choch_exit | as it stands | -0.00 | +0.04 | [-1.42, +1.05] | 0.16 | -0.03 (2020-02) | 2020-03-19 |
| BTCUSDT | bos_choch/leg_following | signal level | +0.67 | +0.31 | [-0.71, +1.47] | 0.83 | -0.34 (2020-05) | — |
| BTCUSDT | bos_choch/leg_following | as it stands | -0.02 | -0.03 | [-1.26, +1.04] | 0.16 | -0.04 (2020-02) | 2020-03-19 |
| BTCUSDT | buy_hold | signal level | -0.55 | -0.07 | [-1.21, +1.06] | 6.02 | -2.31 (2021-05) | — |
| BTCUSDT | buy_hold | as it stands | -0.11 | -0.77 | [-1.79, +0.36] | 0.15 | -0.07 (2020-02) | 2020-03-12 |
| BTCUSDT | donchian_20_55/long_short | signal level | +2.79 | +0.74 | [-0.30, +1.80] | 1.28 | -0.53 (2021-04) | — |
| BTCUSDT | donchian_20_55/long_short | as it stands | +0.05 | +0.25 | [-1.08, +1.21] | 0.16 | +0.00 (2020-02) | 2020-03-19 |
| BTCUSDT | tsm_12_1/long_flat | signal level | -0.48 | -0.24 | [-1.35, +0.91] | 1.29 | -0.65 (2021-05) | — |
| BTCUSDT | tsm_12_1/long_flat | as it stands | +0.13 | +0.42 | [-0.88, +1.65] | 0.15 | -0.08 (2021-05) | 2021-05-13 |
| BTCUSDT | tsm_12_1/long_short | signal level | -0.34 | -0.16 | [-1.28, +0.95] | 1.20 | -0.65 (2021-05) | — |
| BTCUSDT | tsm_12_1/long_short | as it stands | +0.13 | +0.42 | [-0.88, +1.65] | 0.15 | -0.08 (2021-05) | 2021-05-13 |
| ETHUSDT | bos_choch/bos_entry_choch_exit | signal level | +1.62 | +0.68 | [-0.43, +1.78] | 1.17 | -0.31 (2021-09) | — |
| ETHUSDT | bos_choch/bos_entry_choch_exit | as it stands | +0.73 | +1.17 | [-0.01, +2.27] | 0.15 | -0.05 (2020-10) | 2021-02-02 |
| ETHUSDT | bos_choch/leg_following | signal level | +1.51 | +0.55 | [-0.57, +1.67] | 1.09 | -0.38 (2022-09) | — |
| ETHUSDT | bos_choch/leg_following | as it stands | +0.31 | +0.74 | [-0.52, +1.88] | 0.15 | -0.05 (2020-07) | 2020-07-10 |
| ETHUSDT | buy_hold | signal level | +2.31 | +0.07 | [-1.00, +1.19] | 22.38 | -5.52 (2022-01) | — |
| ETHUSDT | buy_hold | as it stands | +0.06 | +0.30 | [-1.05, +1.56] | 0.16 | -0.04 (2020-03) | 2020-03-11 |
| ETHUSDT | donchian_20_55/long_short | signal level | +1.87 | +0.51 | [-0.58, +1.64] | 1.48 | -0.38 (2020-09) | — |
| ETHUSDT | donchian_20_55/long_short | as it stands | -0.08 | -0.43 | [-1.37, +0.51] | 0.15 | -0.08 (2020-03) | 2020-03-22 |
| ETHUSDT | tsm_12_1/long_flat | signal level | -0.79 | -0.19 | [-1.26, +0.94] | 3.09 | -0.76 (2022-01) | — |
| ETHUSDT | tsm_12_1/long_flat | as it stands | +0.02 | +0.11 | [-1.17, +1.36] | 0.15 | -0.00 (2021-03) | 2021-03-01 |
| ETHUSDT | tsm_12_1/long_short | signal level | -1.26 | -0.29 | [-1.38, +0.80] | 3.84 | -0.76 (2022-01) | — |
| ETHUSDT | tsm_12_1/long_short | as it stands | +0.02 | +0.11 | [-1.17, +1.36] | 0.15 | -0.00 (2021-03) | 2021-03-01 |

## 18. The holdout: the strategies without an overlay

Description and not a test: the program had read these months before E-71 (protocol section 1). Every run
starts fresh on 2023-02-01.

Source: `holdout/pooled.json` (selection `all`, window `wh`: 2023-02-01 to 2024-01-31): each strategy without
an overlay, at signal level, pooled over the nine voting coins, per unit of notional.

| strategy | costs | coins | Sharpe | 95 % interval | return / yr | volatility / yr | max drawdown | worst month |
|---|---|---|---|---|---|---|---|---|
| bos_choch/bos_entry_choch_exit | 1× | 9 | -1.22 | [-3.13, +0.63] | -34.0 % | 27.8 % | 0.49 | -0.10 (2023-02) |
| bos_choch/bos_entry_choch_exit | 2× | 9 | -1.43 | [-3.36, +0.44] | -39.8 % | 27.9 % | 0.54 | -0.11 (2023-02) |
| bos_choch/bos_entry_choch_exit+vol_scaled:0.60 | 1× | 9 | -0.92 | [-2.87, +0.93] | -22.6 % | 24.6 % | 0.36 | -0.09 (2023-02) |
| bos_choch/bos_entry_choch_exit+vol_scaled:0.60 | 2× | 9 | -1.12 | [-3.09, +0.74] | -27.5 % | 24.6 % | 0.40 | -0.09 (2023-02) |
| bos_choch/leg_following | 1× | 9 | -1.64 | [-3.61, +0.30] | -53.8 % | 32.8 % | 0.73 | -0.11 (2023-11) |
| bos_choch/leg_following | 2× | 9 | -1.86 | [-3.86, +0.09] | -61.2 % | 32.9 % | 0.79 | -0.12 (2023-11) |
| bos_choch/leg_following+vol_scaled:0.60 | 1× | 9 | -1.33 | [-3.39, +0.59] | -38.0 % | 28.5 % | 0.55 | -0.07 (2023-11) |
| bos_choch/leg_following+vol_scaled:0.60 | 2× | 9 | -1.56 | [-3.63, +0.39] | -44.3 % | 28.5 % | 0.60 | -0.08 (2023-11) |
| buy_hold | 1× | 9 | +0.06 | [-1.68, +1.85] | +3.2 % | 50.6 % | 0.44 | -0.14 (2023-08) |
| buy_hold | 2× | 9 | +0.06 | [-1.68, +1.84] | +3.1 % | 50.6 % | 0.44 | -0.14 (2023-08) |
| donchian_20_55/long_short | 1× | 9 | -0.45 | [-2.28, +1.48] | -20.3 % | 44.7 % | 0.45 | -0.25 (2023-03) |
| donchian_20_55/long_short | 2× | 9 | -0.47 | [-2.29, +1.47] | -21.0 % | 44.7 % | 0.45 | -0.25 (2023-03) |
| donchian_20_55/long_short+regime_gate | 1× | 9 | -0.67 | [-2.50, +1.29] | -27.9 % | 41.6 % | 0.51 | -0.25 (2023-03) |
| donchian_20_55/long_short+regime_gate | 2× | 9 | -0.69 | [-2.52, +1.28] | -28.5 % | 41.6 % | 0.51 | -0.25 (2023-03) |
| tsm_12_1/long_flat | 1× | 9 | +0.42 | [-1.55, +2.32] | +8.0 % | 19.0 % | 0.17 | -0.04 (2024-01) |
| tsm_12_1/long_flat | 2× | 9 | +0.42 | [-1.56, +2.32] | +7.9 % | 19.0 % | 0.17 | -0.04 (2024-01) |
| tsm_12_1/long_short | 1× | 9 | +0.49 | [-1.39, +2.28] | +15.4 % | 31.4 % | 0.24 | -0.04 (2023-10) |
| tsm_12_1/long_short | 2× | 9 | +0.48 | [-1.40, +2.27] | +15.1 % | 31.4 % | 0.24 | -0.04 (2023-10) |

Source: `holdout/runs.csv` (step `coin`, envelope `asis`): the same strategies as the system stands
(`config/risk/phase1.yaml`).

| coins | strategy | costs | runs | halted | net return median | min | max | max drawdown median | share of closes halted, median |
|---|---|---|---|---|---|---|---|---|---|
| voting | bos_choch/bos_entry_choch_exit | 1× | 9 | 7 | -9.5 % | -14.5 % | +16.3 % | 15.1 % | 0.74 |
| voting | bos_choch/bos_entry_choch_exit | 2× | 9 | 7 | -10.9 % | -14.6 % | +12.2 % | 15.1 % | 0.77 |
| voting | bos_choch/leg_following | 1× | 9 | 8 | -3.1 % | -14.6 % | +24.4 % | 15.2 % | 0.86 |
| voting | bos_choch/leg_following | 2× | 9 | 9 | -4.0 % | -13.2 % | +8.3 % | 15.2 % | 0.86 |
| voting | buy_hold | 1× | 9 | 8 | -3.4 % | -11.2 % | +33.0 % | 15.2 % | 0.90 |
| voting | buy_hold | 2× | 9 | 8 | -3.5 % | -11.3 % | +32.7 % | 15.3 % | 0.90 |
| voting | donchian_20_55/long_short | 1× | 9 | 9 | -10.7 % | -12.4 % | -1.3 % | 15.3 % | 0.89 |
| voting | donchian_20_55/long_short | 2× | 9 | 9 | -10.6 % | -12.6 % | -1.7 % | 15.3 % | 0.89 |
| voting | tsm_12_1/long_flat | 1× | 9 | 2 | +0.0 % | -15.0 % | +43.3 % | 13.0 % | 0.00 |
| voting | tsm_12_1/long_flat | 2× | 9 | 2 | +0.0 % | -15.1 % | +42.9 % | 13.1 % | 0.00 |
| voting | tsm_12_1/long_short | 1× | 9 | 7 | -3.7 % | -9.1 % | +34.7 % | 15.1 % | 0.23 |
| voting | tsm_12_1/long_short | 2× | 9 | 7 | -4.1 % | -9.2 % | +35.2 % | 15.2 % | 0.23 |

Source: `holdout/runs.csv` (step `portfolio`): the books as the system stands (`config/risk/h3.yaml`).

| envelope | strategy | costs | net return | return / yr | volatility / yr | Sharpe | 95 % interval | max drawdown | worst month | turnover / yr | gross mean | halts | stops | closes halted |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as it stands | market_ew | 1× | -28.2 % | -28.2 % | 17.4 % | -1.82 | [-3.37, -0.07] | 28.4 % | -22.0 % (2023-02) | 22.8 | 0.06 | 2 | 1 | 0.93 |
| as it stands | rank_carry_buffered | 1× | +8.6 % | +8.6 % | 5.2 % | +1.62 | [-0.37, +3.67] | 4.0 % | -1.4 % (2023-12) | 31.9 | 0.25 | 0 | 0 | 0.00 |
| as it stands | rank_momentum | 1× | +1.7 % | +1.7 % | 5.7 % | +0.32 | [-1.61, +2.20] | 8.3 % | -2.8 % (2023-03) | 29.9 | 0.19 | 0 | 0 | 0.00 |
| as it stands | market_ew | 2× | -25.1 % | -25.1 % | 15.5 % | -1.78 | [-3.16, -0.34] | 25.2 % | -25.1 % (2023-02) | 19.2 | 0.05 | 1 | 1 | 0.94 |
| as it stands | rank_carry_buffered | 2× | +6.7 % | +6.7 % | 5.2 % | +1.28 | [-0.70, +3.34] | 4.4 % | -1.5 % (2023-12) | 31.6 | 0.25 | 0 | 0 | 0.00 |
| as it stands | rank_momentum | 2× | -0.2 % | -0.2 % | 5.7 % | -0.01 | [-1.94, +1.86] | 9.4 % | -2.9 % (2023-03) | 29.7 | 0.19 | 0 | 0 | 0.00 |
