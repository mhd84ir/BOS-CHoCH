# Data notes — BTCUSDT USDⓈ-M perpetual, Binance Vision bulk data

Record of what the ingestion (plan task E-09, F.2–F.4) found in the real data, every deviation from
the plan's data design, and the pre-E0 mark-versus-close comparison that plan G.1 and E-09 require
before any strategy result is believed. Numbers come from `docs/data_quality_report.json`
(written by `scripts/backfill.py`) and `docs/mark_vs_close_validation.json`
(written by `scripts/mark_vs_close.py`). Backfill run: 2026-10-15T21:01:14Z with `today = 2026-10-15`.

Reproduce (from the repository root; the second command reads the validation split only):

```bash
uv run python scripts/backfill.py --symbol BTCUSDT --start 2020-02 --end 2026-10 --dataset klines:1h --dataset markPriceKlines:1h --dataset fundingRate --report docs/data_quality_report.json
```

```bash
uv run python scripts/mark_vs_close.py --split validation --json docs/mark_vs_close_validation.json
```

## 1. What was ingested

| Dataset | Source files | Months | Silver rows | Data-manifest hash (F.4 item 9) |
|---|---|---|---:|---|
| `klines/1h` | 94 ZIPs ok, 1 missing (the 2026-10 monthly file does not exist yet; 2026-10 comes from 14 daily files, 10-01 … 10-14) | 2020-02 → 2026-10 | 58752 | `d51042c50733d3c9…` |
| `markPriceKlines/1h` | 94 ZIPs ok, 1 missing (same 2026-10 situation) | 2020-02 → 2026-10 | 58536 | `d0f90b6a36b395de…` |
| `fundingRate` | 80 ZIPs ok, 1 missing (**2026-10 has no monthly file yet and Vision publishes no daily funding files**) | 2020-02 → 2026-09 | 7302 settlements | `d2e902474910759f…` |

Every ZIP was verified against its published `.CHECKSUM` before extraction; the manifest
(`state/manifest.db`, gitignored) holds URL, size, sha256, time, status and attempts per file.
Storage: raw ZIPs 6.4 MB, bronze Parquet 6.7 MB, silver Parquet 6.7 MB (zstd), all under the gitignored `data/`.

Layout facts verified on the live site (2026-10-15): monthly files exist for BTCUSDT from 2020-01 for
all three datasets; files from 2020 have **no header row**, recent ones do (detected per file);
timestamps are milliseconds throughout (the futures datasets did not switch to microseconds; bronze
still checks); mark-price files reuse the 12-column kline layout with zero volume and `count` equal
to the number of mark samples in the hour (≈ 3,600); funding `calc_time` carries millisecond jitter
after the nominal hour; a missing object answers HTTP 404 with an XML body.

## 2. Quality flags (F.4 items 3–7): rows are retained, never dropped or edited

### 2.1 `klines/1h`

| year | bars | gap_before | missing bars | flash_wick | zero_volume | invalid_ohlc | duplicate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 8040 | 0 | 0 | 44 | 0 | 0 | 0 |
| 2021 | 8760 | 0 | 0 | 48 | 0 | 0 | 0 |
| 2022 | 8760 | 0 | 0 | 13 | 0 | 0 | 0 |
| 2023 | 8760 | 0 | 0 | 7 | 0 | 0 | 0 |
| 2024 | 8784 | 0 | 0 | 12 | 1 | 0 | 0 |
| 2025 | 8760 | 0 | 0 | 2 | 0 | 0 | 0 |
| 2026 | 6888 | 0 | 0 | 2 | 0 | 0 | 0 |

* **Completeness.** 58752 bars is exactly the number of hours from 2020-02-01 00:00 to
  2026-10-14 23:00 UTC: no gap, no duplicate, no invalid OHLC anywhere.
* **`flash_wick` (128 bars, 0.22 %).** A wick beyond the body larger than 3 % of the close.
  They cluster in the high-volatility months of the train split: 2020-03: 3.9 % (29 bars), 2021-01: 1.7 % (13 bars), 2021-05: 2.3 % (17 bars).
  2020-03 is the COVID crash month, 2021-01 and 2021-05 the bull-run blow-off and the May-2021
  crash. These are genuine extreme hours, not data errors: the same hours carry large traded volume
  and the mark-price klines show the same wicks (section 2.2). Rule D.4 applies (no new exposure may
  be opened on a flagged bar); nothing is interpolated or clipped.
* **`zero_volume` (1 bar).** 2024-10-28 20:00 UTC: no trades, open = high = low = close = 69,566.10,
  zero quote volume. This lies in the **validation** split. The cause was not verified (it is
  consistent with an exchange-side pause; the surrounding hours are normal). It is one bar out of
  11664 in the validation split; it stays in the stream, flagged, and no new exposure can be
  opened on it.
* **Months above the 1 % threshold of F.4 item 8:** 2020-03, 2021-01, 2021-05 — all in the train split, all
  explained above. **No validation month exceeds 1 %**: the largest validation-month flagged share is
  0.40 % (2024-03); the validation split has 9 `flash_wick` and
  1 `zero_volume` bars out of 11664.

### 2.2 `markPriceKlines/1h`

| year | bars | gap_before | missing bars | flash_wick | zero_volume | invalid_ohlc | duplicate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 8040 | 0 | 0 | 30 | 0 | 0 | 0 |
| 2021 | 8640 | 2 | 120 | 39 | 0 | 0 | 0 |
| 2022 | 8712 | 2 | 48 | 6 | 0 | 0 | 0 |
| 2023 | 8736 | 1 | 24 | 4 | 0 | 0 | 0 |
| 2024 | 8784 | 0 | 0 | 9 | 0 | 0 | 0 |
| 2025 | 8760 | 0 | 0 | 2 | 0 | 0 | 0 |
| 2026 | 6864 | 1 | 24 | 1 | 0 | 0 | 0 |

* **Six whole UTC days are absent from the monthly files** (6 gaps, 216 bars):
  2021-07-01, 2021-07-24 … 2021-07-27, 2022-07-31, 2022-10-02, 2023-02-24 and 2026-06-29. The daily
  files for every one of these days *do* exist on Vision (checked 2026-10-16), so the gaps can be
  filled by extending the backfill to fall back to daily files for any month whose monthly file is
  short; this is a follow-up, not done here. **None of the gaps lies in the validation split**; the
  2026-06-29 gap lies in the test split (24 bars, 3 settlements), where the simulator's
  `mark_missing` fallback (G.1) would apply.
* `zero_volume` is not evaluated for mark-price klines (they carry no volume by construction).
* The `flash_wick` months match the kline ones (2020-03, 2021-01, 2021-05), confirming that
  the extreme kline wicks are market moves, not bad prints. Largest validation-month flagged share:
  0.29 % (2024-02); 7 flagged bars out of 11664 in validation.

### 2.3 `fundingRate`

| year | settlements |
|---|---:|
| 2020 | 1005 |
| 2021 | 1095 |
| 2022 | 1095 |
| 2023 | 1095 |
| 2024 | 1098 |
| 2025 | 1095 |
| 2026 | 819 |

* 7302 settlements, **strictly every 8 hours** (00:00, 08:00, 16:00 UTC) from 2020-02-01 to
  2026-09-30 16:00; `funding_interval_hours` is 8 in every row; no duplicate, no missing rate, no
  interval anomaly. The schedule is read from the data (F.4 item 7) and the loader exposes it as a
  `FundingSchedule`; nothing assumes 8 h.
* Observed instants carry up to 47 ms of jitter after the nominal hour (`jitter_ms` column;
  `nominal_funding_time_ms` rounds to the minute). The simulator must match settlements to bars by
  bar window, not by equality with the bar open.
* **Gap: the running month.** Vision publishes funding monthly only, so the last two weeks of the
  test split (2026-10-01 … 10-15) have klines and mark klines but no funding until the 2026-10 file
  appears in November. The test split is locked anyway (E-10); opening it (Stage 5) requires a
  re-run of the backfill, which changes the data-manifest hash recorded with the trial, as intended.

## 3. Pre-E0 comparison: mark price versus kline close at every validation settlement

Plan G.1 values funding notional and the liquidation check at the 1h mark-price kline of the
settlement bar and falls back to the kline close with `quality_flag = mark_missing`. On the
**validation split** (2024-02-01 → 2025-05-31):

| Quantity | Value |
|---|---:|
| Settlements | 1458 |
| Settlements without a kline bar / without a mark bar | 0 / 0 |
| Settlements falling on a flagged kline | 0 |
| Settlement instant offset inside its bar | 0 … 15 ms |
| Mark **open** of the settlement bar vs kline **close** of the previous bar (the fallback): median abs / p95 abs / p99 abs / max abs | 0.151 / 1.756 / 2.765 / 4.933 bp |
| … mean / sd (signed) | 0.077 / 0.776 bp |
| Mark close vs kline close of the settlement bar: median abs / p95 abs / p99 abs / max abs | 0.283 / 2.106 / 3.29 / 5.532 bp |
| Settlement bars whose mark high/low lies outside the kline high/low | 182 of 1458 (12.5 %) |
| Largest mark-open vs previous-close differences | 2024-03-16T00:00Z 4.93 bp; 2025-01-20T08:00Z 4.66 bp; 2025-02-25T08:00Z 4.16 bp; 2024-03-06T08:00Z 3.89 bp; 2024-08-06T00:00Z 3.86 bp |

Conclusions recorded before E0:

1. The mark price is available at **every** validation settlement; the `mark_missing` fallback never
   triggers on the decision split, so validation results do not depend on it.
2. Where the fallback would be used (test split gap of 2026-06-29, or a future data defect), the
   kline close differs from the mark by at most ≈ 5 bp on any validation settlement (p99 ≈ 2.765 bp).
   With funding rates of order 1 bp per settlement, valuing the notional at the close instead of the
   mark changes a funding payment by ~5 × 10⁻⁴ of itself, i.e. about 5 × 10⁻⁸ of notional: immaterial
   for Phase 1 at 1× leverage. The liquidation check is irrelevant at 1× (plan G.1) and must use
   1-minute mark klines before any leverage above 1× (plan L-8, E-26).
3. The mark price is an index-anchored price, so it legitimately moves outside the traded hourly
   range in 12 % of settlement bars by a few bp; the fill simulator must never use the
   mark as a traded price, only for funding notional and margin.

## 4. Deviations from the plan's data design (all deliberate)

| Plan text | What was built | Why |
|---|---|---|
| F.3 silver amounts `DECIMAL(18,8)` | prices `DECIMAL(18,8)`, amounts (`volume`, `quote_volume`, taker volumes) `DECIMAL(28,8)` | hourly BTCUSDT quote volume already has 10 integer digits (4.84 × 10⁹ USDT on 2025-03-02 15:00); 18/8 would overflow on busier hours |
| one `quality_flag` | `quality_flag` (primary, precedence `invalid_ohlc` > `duplicate` > `gap_before` > `flash_wick` > `zero_volume`) **and** `quality_flags` (every flag, `\|`-joined) plus `missing_bars_before` | the `Bar` contract needs one flag; the report needs all of them; the gap size is useful downstream |
| `zero_volume` flag on every kline dataset | not evaluated for `markPriceKlines` | mark-price files have no volume by construction |
| mark price at every settlement | 216 bars (six whole days, none in validation) absent from the monthly mark files | Vision's monthly files; daily files exist and can fill them (follow-up) |
| funding "to the current month" | 2026-10 absent until its monthly file is published | Vision has no daily funding files |
| E-01 dependency list | `pyyaml` (E-08 YAML configs) and `certifi` (TLS: the uv-managed CPython has no system CA bundle) added | required to run at all |

## 5. Follow-ups noted, not done

* Fill the six mark-price day gaps from Vision's daily files (extend `scripts/backfill.py` to fall
  back to daily files whenever a monthly file is short, not only for the running month).
* Re-run the backfill after 2026-11-01 so that 2026-10 funding (and the 2026-10 monthly files)
  exist before the test split is opened (Stage 5).
* `scripts/mark_vs_close.py` currently supports 1h only; extend if the E1 timeframe rule moves H1 to 4h or 15m.
