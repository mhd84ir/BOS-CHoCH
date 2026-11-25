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

**The re-run is refused past the boundary (E-72, 2026-11-21).** Since E-72 `scripts/backfill.py` refuses any month
whose last day is after the test split's end (`config/splits.json`, 2026-10-15) before anything is fetched, and exits 3
with one line `refused: …`; `cts.data.binance_vision.download` refuses any file past it. The re-run of the second
item above would request the 2026-10 monthly files, which hold 2026-10-16 to 10-31, so it is refused, and the last
month a backfill may name is 2026-09. The 2026-10 funding of 2026-10-01 to 10-15 exists on Vision only in that monthly
file: a task that needs it before Stage 5 decides how. The bars of 2026-10-16 and 10-17 already in the store (§8)
stay there, and the loader refuses them (`docs/decisions/program_closure.md` §9, the E-72 block).

**The direct readers refuse it too (E-73, 2026-11-21).** The scripts that read the store's files without the loader
refuse the same boundary before any file is read: `scripts/build_universe_screen.py` a window whose end month is
after 2026-09 (§7), `scripts/aggregate_quality_report.py` a month past it that a backfill report names or whose
silver or bronze directory exists (§8), and `scripts/funding_intervals.py` a funding month past it (§9); each exits 3
with one line `refused: …` and writes nothing (`docs/decisions/program_closure.md` §9, the E-73 block).

**The backfill stays refused after H7's opening (E-75, 2026-11-25).** Since E-75 a frozen document may declare a
forward window, and the loader admits bars after 2026-10-15 to a trial run under it alone. H7's warm-up, 2026-10-16 →
2027-01-31 (`docs/decisions/h7_proposal.md` §3.2), would hold the bars of 2026-10-16 and 10-17 already in the store
(§8), which the proposal's §5.1 item 1 treats as forward data like the rest. The backfill and `cts.data.binance_vision.download` still refuse every month and file past the boundary, so
nothing after it is fetched until a forward-ingestion task after H7's freeze (§5.1 item 4), and the proposal's §3.2
rule binds from 2026-11-25: no session fetches anything after 2026-10-15 before the freeze, the re-run of the second
item above included (`docs/decisions/program_closure.md` §9, the E-75 block).

---

# Part II — the H3 universe: point-in-time symbols and multi-symbol data (E-42)

Record of task E-42 of `docs/decisions/next_family_proposal.md` §6 (data only: no strategy, no
backtest, nothing read from the validation or test split by any strategy code). Listing date
**2026-10-18**; every number below is measured from the files named next to it. Reproduce (from the
repository root; the listing pages are cached under `data/raw/listing/2026-10-18/` so the first
command is offline once that cache exists, and `tests/fixtures/listing/` is a miniature of it):

```bash
uv run python scripts/build_symbol_registry.py --listing-date 2026-10-18 --workers 8
```

```bash
uv run python scripts/backfill.py --symbols-file config/symbol_universe.csv --dataset klines:1d --start 2020-01 --end 2025-05 --today 2026-10-18 --workers 8 --report-dir artifacts/backfill_1d --report artifacts/backfill_1d.json
```

```bash
uv run python scripts/build_universe_screen.py --start 2020-02 --end 2025-05
```

```bash
uv run python scripts/backfill.py --symbols-file config/universe_screen.json --dataset klines:1h --dataset markPriceKlines:1h --dataset fundingRate --start 2020-01 --end 2026-10 --today 2026-10-18 --workers 16 --retries 5 --report-dir artifacts/backfill_1h --report artifacts/backfill_1h.json
```

```bash
uv run python scripts/aggregate_quality_report.py --report-dir artifacts/backfill_1h --set-report artifacts/backfill_1h.json --symbols-file config/universe_screen.json --out docs/data_quality_report_universe.json
```

```bash
uv run python scripts/funding_intervals.py --symbols-file config/universe_screen.json --out docs/funding_intervals.json
```

## 6. Symbol universe from the Vision bucket listing (`config/symbol_universe.csv`)

**Source.** The bulk-data site is an S3 bucket with a public listing endpoint,
`https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=…&max-keys=1000[&marker=…][&delimiter=/]`
(`cts/data/vision_listing.py`). Three listings were paged on 2026-10-18 (1,104 pages in all, each
cached by its query so a re-run is offline and a cache directory is a fixture): every key under
`data/futures/um/monthly/fundingRate/` (46 pages, 45,984 keys, 988 symbols), the symbol index under
`data/futures/um/monthly/klines/` (delimiter listing, 2 pages, 1,056 symbols) and, per symbol, the keys
under `data/futures/um/monthly/klines/<SYMBOL>/1h/` (1,056 pages). Marker paging behaves as the S3
documentation says: a truncated key listing carries no `NextMarker` and continues after its last key;
a delimiter listing carries one. A listing page costs about 1.5 s per fresh TLS handshake from this
host and about 0.4 s over a kept-alive connection, which is why both the listing and the data
fetchers keep one connection per worker thread.

**What a row is.** One row per USDT-quoted symbol that has at least one monthly `klines/1h` or
`fundingRate` file: 918 rows = 901 perpetuals + 17 *settled histories* (`<NAME>SETTLED` /
`<NAME>_SETTLED`, the archived data of an earlier contract whose name Vision reused). Excluded and
counted in the file header: 52 delivery contracts (`BTCUSDT_210326`-style), 41 BUSD-, 40 USDC-,
3 USD1-, 2 U- and 1 BTC-quoted contracts. Per row: first/last month and month count of `klines/1h`
and `fundingRate` files, `status`, `klines_after_funding`, and the `fapi/v1/exchangeInfo` columns
(`exchange_status`, `contract_type`, `onboard_date_ms`, `min_notional`, `step_size`, `tick_size`),
empty for the 32 symbols that are no longer in that snapshot.

**Status rule (funding, not klines).** `active` when the last `fundingRate` file month is at least the
month before the listing date (monthly files for month *M* appear early in *M*+1), `ended`
otherwise: **743 active, 175 ended**. The rule uses funding because Vision keeps publishing 1h
kline files after a contract is delisted, filled with placeholder bars — flat price equal to the
settlement price, zero volume, zero trades — measured on `FTTUSDT` (funding ends 2025-06, kline
files to 2026-09, every 2025-07 … 2026-09 bar at 1.59 with volume 0), `BNXUSDT` (same, at 2.00) and
`SRMUSDT` (its last kline month 2024-05 is 656 zero-volume bars). 131 ended perpetuals carry such
placeholder months (`klines_after_funding`, up to 15). The funding files stop at the last settlement,
and the exchange agrees: of the 901 perpetuals, 736 are `TRADING` with funding in 2026-09, 128 are
`SETTLING` with funding ended, 29 are absent from exchangeInfo with funding ended, 4 are `SETTLING`
with funding still in 2026-09 (delisting in progress), 1 is `PENDING_TRADING`, and 3 are absent from
exchangeInfo although their funding files continue (the renames below). `klines_1h_last_month` is
therefore not a delisting instant; the per-symbol `last_utc` of the quality report (§8) and the last
funding settlement are.

**Proposal §4 reproduced exactly.** Counting perpetual rows whose funding files span the month:

| month | 2020-02 | 2020-07 | 2021-01 | 2021-07 | 2022-01 | 2022-07 | 2023-01 | 2023-07 | 2024-01 | 2024-07 | 2025-01 | 2025-05 | 2026-09 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| USDT perpetuals with a funding file | 23 | 37 | 87 | 117 | 138 | 141 | 157 | 203 | 260 | 294 | 393 | 468 | 743 |

901 USDT-quoted symbols with funding files; 151 of them have no funding file after 2026-07; 1,056
symbols have 1h klines; `SRMUSDT` funding 2020-09 → 2024-07 and klines 2020-09 → 2024-05. All as
stated in the proposal (the depth table is also pinned by `tests/test_symbol_universe.py`).

**Settled histories and the funding they lack.** 14 of the 17 settled rows are single-month tails
(the final month of a delisted contract, archived when the name was reused, e.g. `CTKUSDTSETTLED`
2025-04). Three are real histories: `BNXUSDTSETTLED` klines 2022-04 → 2023-02, `ICPUSDT_SETTLED`
2022-01 → 2022-09, `TLMUSDTSETTLED` 2022-01 → 2023-03. **None of the 17 has a funding file**, and the
live names' funding starts only at the relisting (`BNXUSDT` 2023-02 although its klines start
2022-04; `ICPUSDT` 2022-09 vs 2021-05; `TLMUSDT` 2023-03 vs 2021-07). The funding history of those
three contracts' first life (about a year each) does not exist on Vision; two more symbols miss a
single month at the start (`QTUMUSDT` klines 2020-02, funding 2020-03; `JUPUSDT` 2024-01 vs 2024-02).
A carry signal cannot be formed for those months; the H3 universe rule has to treat a symbol
without funding data as absent on that day.

**Renames where detectable.** The listing shows a rename as klines that stop while funding
continues under the old name and the old name is absent from exchangeInfo: `EOSUSDT` (klines to
2025-05, funding to 2026-09), `MATICUSDT` (klines to 2024-09) and `FRONTUSDT` (klines to 2024-09).
The new names are not derivable from the listing alone (dozens of contracts list in the same
month); from the public token rebrands they are `AUSDT` (klines from 2025-05) and `POLUSDT` (from
2024-09), and no successor contract was found for `FRONTUSDT`. The exact instants are the last
non-placeholder bar of the old name and the first bar of the new one, read from the 1h silver data
of the union (§8). The rename history column of `config/symbol_registry.csv` stays empty in E-42; E-43
fills it from those instants when it derives the registry for the union.

**`exchangeInfo` snapshot (E-42 item 6; `data/raw/listing/2026-10-18/exchangeInfo.json`).** 927
symbols on 2026-10-18 (`serverTime` 1792137674760): 525 USDT `PERPETUAL` `TRADING`, 132 `SETTLING`,
1 `PENDING_TRADING`, 220 `TRADIFI_PERPETUAL` (stock and commodity perpetuals quoted in USDT, listed
from 2025-12; 212 of them are in the universe file with their contract type, none inside the
decision window), plus USDC, USD1, U and BTC quotes and four quarterly contracts. `MIN_NOTIONAL` is
**5 USDT** for 863 of the 869 perpetuals in the snapshot, 20 USDT for `BCHUSDT`, `ETCUSDT`,
`ETHUSDT`, `LINKUSDT`, `LTCUSDT`, and 50 USDT for `BTCUSDT`; `LOT_SIZE.stepSize` is 1 for 494, 0.01 for
228, 0.1 for 128 and 0.001 for 19 symbols. At the proposal's research scale (10,000 USD, twelve
positions of about 830 USD each) every minimum notional clears by a factor above 16; the binding
constraint is the step size on low-priced names, which E-44 handles in the allocator. `ETHUSDT`'s
minimum notional is 20 USDT today, not 5 — `config/symbol_registry.csv` records only the onboard
dates, which the universe file reproduces (`BTCUSDT` 1567965300000, `ETHUSDT` 1574840700000; pinned by
a test).

## 7. The E-42 volume screen (`config/universe_screen.json`) — a data-selection rule, not a pre-registered parameter

Purpose: choose which symbols get the full 1h backfill, as a superset of any daily top-*N* universe
the H3 pre-registration (E-47) may fix. It is labelled as such in the file (`rule_id`) and nothing
in E-43 … E-47 may read it as the universe rule. **Perpetuals only**: settled histories
(`kind = settled`, no funding data) are never candidates (`params.kinds = ["perpetual"]`).

**Not causal — a backfill superset, never the trading universe of a month.** The month-end list of
month *M* ranks on the last day of *M* with a trailing window that *includes* that day (polars
`rolling(period="30d")` is right-closed). So `months[M]` must not be used as the universe traded in
*M*; the file says so in its `causality` key. It is a superset nonetheless: a causal top-*n* on any
day *d* (measure through *d* − 1) is contained in the screen's daily top-40 of day *d* − 1 with the
same measure for *n* ≤ 40, and that daily pass feeds `union` (tested on fixture data with
`cts.data.universe_screen.causal_daily_top`, the per-day rule the harness has to apply).
`months_causal[M]`, the ranking on the last day of *M* − 1, is the causal month view and is
available from the second month of the window.

Rule (`cts/data/universe_screen.py`): per symbol and UTC day *d*, the measure is the **median daily
quote volume (USDT) over the trailing 30 calendar days (d − 30 d, d]**, defined when at least 20
daily bars fall in that window; a symbol is a *candidate* on *d* when it has a daily bar on *d*, at
least 60 daily bars up to and including *d* (the proposal's "from its 60th day of data") and a
strictly positive measure (placeholder bars after a delisting are not a market). For every month
2020-02 … 2025-05 the screen records the top 40 candidates by the measure on the month's last day
(point in time: only data up to that day); because a daily rule can pick a symbol between two
month-ends, it also records every symbol that was in the daily top 40 on any day of the window
(`daily_extra`), and `union` is the union of both. Data: Binance Vision `klines/1d` monthly files
(one small file per symbol-month, 2020-01 → 2025-05 for every universe symbol, clipped to each
symbol's listing span; the screen reads the 901 perpetual rows), silver layer, rows flagged
`duplicate` dropped. Only files up to 2025-05 are
read, so the test split (2025-06-01 →) is never touched; the module asserts it.

**Daily data behind it.** `klines/1d` monthly files for all 918 universe symbols, 2020-01 → 2025-05
(clipped per symbol to its listing span): 500 symbols have daily bars inside the window (492 of the
901 perpetuals the screen reads; the rest listed after 2025-05), 352,452 daily bars, 2,085 s of wall
time on 8 worker threads, no failed file; the only months without a daily file are inside the two
settled histories (`BNXUSDTSETTLED` 2022-09 … 2023-01, `TLMUSDTSETTLED` 2022-03 and 2022-09 …
2023-01), which have 1h files for those months but no funding at all. Full per-symbol reports:
`artifacts/backfill_1d/<SYMBOL>.json` (gitignored, regenerated by the command above).

**Result (`config/universe_screen.json`).** Candidates per month (perpetuals with ≥ 60 daily bars and
a positive 30-day median on the month's last day):

| month | 2020-02 | 2020-08 | 2021-02 | 2021-08 | 2022-02 | 2022-08 | 2023-02 | 2023-08 | 2024-02 | 2024-08 | 2025-02 | 2025-05 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| candidates | 3 | 31 | 80 | 116 | 87 | 139 | 145 | 188 | 243 | 262 | 336 | 380 |

Vision's futures history starts in 2020-01 for every symbol, so in 2020-02 only `BTCUSDT`, `ETHUSDT`
and `BCHUSDT` have 60 daily bars; the count reaches 30 in 2020-08, 40 in 2020-10 and 80 in 2021-02 —
the proposal's burn-in check ("at least 30 candidates from 2021-02") holds with margin, and the
first eight months of the burn-in are thinner than a 30-name universe (the universe rule has to
accept fewer names there or the burn-in has to start later; a decision for E-47, recorded here).
The 40th-ranked median daily quote volume is 3.7 M USDT in 2020-10, 66 M in 2021-02, 108 M in
2022-01, 69 M in 2023-01, 97 M in 2024-01 and 112 M in 2025-05; the first-ranked is `BTCUSDT`
(12.4 B in 2021-02, 10.4 B in 2023-01) except in 2025-05, where `ETHUSDT` leads with 18.1 B.

**Union: 237 symbols** = 202 that appear in at least one month-end top 40 + 35 `daily_extra` that
were in the daily top 40 only between month-ends (listed in the file). Only `BTCUSDT` and `ETHUSDT`
are in all 64 month-end tables; 15 symbols are in 48 or more, 110 in 6 or fewer (the churn of the
alt-coin tail is the main reason the union is 2.4 × the proposal's "on the order of 100" estimate).
By status: 188 active (this includes `MATICUSDT` and `EOSUSDT`, whose funding files continue
under the old name after the rename), 49 ended (delisted, e.g. `SRMUSDT`, `LUNAUSDT`, `FTMUSDT`,
`WAVESUSDT`, `OMGUSDT`, `BNXUSDT`). An earlier build of the screen that still read settled rows
had `ICPUSDT_SETTLED` in one 2022-03 list; perpetuals-only removed it and nothing else (the 2022-03
list gained `DYDXUSDT`, already in the union).
Five union symbols have 1h klines before their first funding file (`BNXUSDT`, `ICPUSDT`, `TLMUSDT`
by 10–19 months; `QTUMUSDT`, `JUPUSDT` by one), see §6.

Since E-73 (2026-11-21) the screen refuses a window whose end month is after 2026-09 before any file is listed or
read (`ForwardDataError`; the command exits 3). It does not ask the test-split lock: a window that ends in 2025-06 to
2026-09 would read test-split bars, and the committed screen's window ends in 2025-05.

Since E-74 (2026-11-21) the screen asks the test-split lock as well: a window, an end month or a read's end that
touches the test split is refused before any file is listed or read (`LockedTestSplitError`, by the loader's rule with
no unlock; the command exits 3), so the last end month a screen may name is 2025-05 and the sentence above that the
module asserts it now holds. Both committed versions of the screen have the window 2020-02 → 2025-05.

## 8. 1h backfill of the union (`docs/data_quality_report_universe.json`)

**Run.** `klines/1h`, `markPriceKlines/1h` and `fundingRate` for the 237 union symbols (perpetuals
only), every month the listing has (2020-01 → 2026-09 monthly files) plus, for the 188 active
symbols, 2026-10 from the daily files of 10-01 … 10-17 for klines and mark klines (no daily funding
files exist; the 2026-10 funding request is a 404), on 16 worker threads sharing one manifest.
36,194 monthly ZIPs and 6,340 daily ZIPs were fetched and verified against their
`.CHECKSUM`; 633 monthly requests answered 404 (the 564 not-yet-published 2026-10 monthly files of
active symbols, `LITUSDT`'s five funding months, and the kline months after the rename of
`EOSUSDT`, `FRONTUSDT`, `MATICUSDT`), 52 daily requests answered 404 (the October klines of those
three renamed names, whose mark klines and funding still publish under the old name, and
`GRTUSDT` 2026-10-05). Wall time: the first pass took 13,116 s of process time (3.6 h) but 7.6 h of
clock time because the Mac entered "maintenance sleep" on battery during it; each wake-up produced
a burst of DNS failures that left 1,526 files `failed` (recorded in the manifest, nothing written).
A second pass over the same command (`--retries 5`) re-verified the cached files and fetched the
1,526 missing ones in **208 s**; two further cached passes (perpetuals-only union, then the
running month's daily files for active symbols) took 95 s and 525 s; after them, **no
file failed and no symbol raised**. On a healthy link the run moves 11–12 files/s with 16 workers,
i.e. about one hour for the union. Disk (`data/`, gitignored, this worktree):

| layer | union, 1h + mark + funding | all of `data/` (also 918 symbols of daily klines, listing cache) |
|---|---:|---:|
| raw ZIPs | 593 MB | 973 MB |
| bronze Parquet | 802 MB | 986 MB |
| silver Parquet | 825 MB | 991 MB |
| total | | **2.9 GB** (+ 24 MB `state/`, 38 MB `artifacts/` reports) |

**Set-level data manifest.** `data_set_manifest_hash` of the run:
`714f9fb57f5d99fcc2dca2a03f8381b2683bebff747cdccc171d452cf307ba27` (SHA-256 over the sorted
`symbol\tper-symbol-hash` lines; the per-symbol hashes are in `artifacts/backfill_1h.json` and the
harness recomputes the same kind of hash from the silver files it reads,
`cts.backtest.harness.data_set_manifest_hash`). Re-running the backfill after 2026-11-01 changes it,
as intended (the 2026-10 monthly files and the 2026-10 funding will then exist).

**What the union holds** (`docs/data_quality_report_universe.json`, per symbol and dataset: rows,
flag totals, gaps, coverage, first/last instant, sizes):

| | klines/1h | markPriceKlines/1h | fundingRate |
|---|---:|---:|---:|
| rows (bars / settlements) | 8,860,610 | 8,902,610 | 1,289,521 |
| `invalid_ohlc` / `duplicate` | 0 / 0 | 0 / 0 | `invalid_rate` 0 / `duplicate` 0 |
| `gap_before` bars (missing bars inside months) | 99 (7,461) | 675 (21,040) | `interval_anomaly` 142 |
| `flash_wick` | 106,598 | 88,035 | |
| `zero_volume` | 425,490 (215 symbols) | not evaluated | |

First bars: 78 symbols start in 2020, 45 in 2021, 17 in 2022, 44 in 2023, 42 in 2024, 11 in 2025;
the last bar of every active symbol is 2026-10-17 23:00 (daily files), the last settlement
2026-09-30 16:00 (no 2026-10 funding until its monthly file appears, as in §2.3). The mark series
has more bars than the klines because the three renamed names (`EOSUSDT`, `FRONTUSDT`,
`MATICUSDT`) keep publishing mark klines and funding under the old name after their klines stop.

* **Two exchange-wide holes in the monthly kline files, inside the decision window.** 45 symbols
  miss 2022-02-26 00:00 → 2022-02-28 23:00 (72 bars, `gap_before` on 2022-03-01 00:00) and 46 miss
  2022-04-01 and 04-02 (48 bars, `gap_before` on 2022-04-03 00:00): `FILUSDT`, `HBARUSDT`,
  `IMXUSDT`, `GRTUSDT`, `LUNAUSDT`, `LITUSDT`, `FTMUSDT`, `FLOWUSDT`, `GTCUSDT`, … (the full list is
  `symbols_with_gaps` in the report). `BTCUSDT` and `ETHUSDT` are complete over the same days, so this
  is a defect of Vision's monthly files for a subset of symbols, not an exchange outage. They are
  never interpolated; the fail-closed rule (no new exposure on a flagged bar) and the time-based
  signal window handle them, and the daily-file fallback for short monthly files (follow-up of §5)
  would fill them if Vision's daily files cover those days (not checked).
* **Delist-and-relist gaps** (one symbol each, hundreds of bars, the same episodes as §6):
  `BNXUSDT` 518 bars before 2023-02-22 14:00 (plus three 1–3-day gaps in 2022), `TLMUSDT` 708 bars
  before 2023-03-30 12:00, `ICPUSDT` 626 bars before 2022-09-27 02:00, `LITUSDT` 17 bars before
  2025-12-23 17:00, `GRTUSDT` 24 bars for 2026-10-05 (its daily kline file is absent) — and
  `LITUSDT` has **no funding file for 2025-07 … 2025-11** (delisted 2025-06,
  relisted 2025-12; the only missing months of any dataset in the union). The relisted contract's
  funding starts at the relisting; the first life's funding does not exist (§6).
* **Mark-price day gaps, exchange-wide.** 675 `gap_before` bars / 21,040 missing mark bars over 235
  symbols are whole UTC days absent from the monthly mark files — the same six days found for
  `BTCUSDT` in §2.2 (2021-07-01, 2021-07-24 … 27, 2022-07-31, 2022-10-02, 2023-02-24, 2026-06-29),
  for every symbol listed at the time (`ETHUSDT` is affected on 2022-10-02, 2023-02-24 and
  2026-06-29). One symbol's mark klines start later than its klines: `BNXUSDT`, by four days
  (2022-04-05 vs 2022-04-01 03:00). At every other symbol the mark series starts with the klines.
  (The settled history `ICPUSDT_SETTLED`, dropped from the screen, has no mark files for 2022-01 …
  2022-08 and no funding at all.)
* **Zero-volume bars: 425,490 over 215 symbols.** Mostly the post-delisting placeholder tails
  (`WAVESUSDT` 20,199 hours, `AGIXUSDT` and `OCEANUSDT` 19,862, `KLAYUSDT` 17,007, `UNFIUSDT`
  16,815, … — delisted names whose files ran to 2026-09 at a frozen price) plus genuinely untraded
  hours in small names. The placeholder bars are flagged, kept and never a market: the registry
  derived for E-43 must end each delisted symbol at its last funding settlement or last traded bar
  (`last_utc` of the funding dataset and the last `volume > 0` bar), not at the end of the kline
  files.
* **Most flagged klines** (flagged share, `zero_volume` and `flash_wick` dominating): `COCOSUSDT`
  80 %, `VIDTUSDT` 71 %, `AGIXUSDT` 63 %, `AI16ZUSDT` 53 %, `NEIROETHUSDT` 52 %, `UXLINKUSDT` 51 %,
  `AMBUSDT` 47 %, `SRMUSDT` 43 %, `KLAYUSDT` 39 %, `OCEANUSDT` 39 %, `WAVESUSDT` 39 %, `UNFIUSDT`
  36 %. Lowest coverage of the listed span: `LENDUSDT` 72 % (the LEND → AAVE
  migration, 2020-10), `FRONTUSDT` 90 %, `LUNAUSDT` 90 % (May 2022). `flash_wick` at the 3 % rule is
  common on hourly bars of small names (106,598 bars, 1.2 %); the per-symbol flagged shares are the
  input for any liquidity or quality filter E-44/E-45 may add.
* Funding: no duplicate, no missing rate; the 142 `interval_anomaly` flags are the instants where
  the settlement spacing does not match the declared interval — the interval changes of §9.

Since E-73 (2026-11-21) `scripts/aggregate_quality_report.py` refuses a month whose last day is after 2026-10-15
(2026-10 and later) that a backfill report names or whose silver or bronze directory exists, so the report above,
which counts the bars of 2026-10-16 and 10-17, cannot be regenerated from its backfill; it stays as it was committed
on 2026-10-18.

## 9. Funding-interval facts (`docs/funding_intervals.json`)

**Measured from the silver funding of the 237 union symbols (all have funding files):** 1,289,521
settlements. The declared `funding_interval_hours` column is never null in
these files. **Funding intervals are per symbol and change over time**, which makes the proposal's
"several symbols moved to 4-hour funding" an understatement:

| declared interval | symbols with the value at some point | symbols with only this value |
|---|---:|---:|
| 8 h | 178 | 124 (`BTCUSDT`, `ETHUSDT`, `DOGEUSDT`, … the majors and most pre-2024 listings) |
| 4 h | 112 | 54 (listed on a 4-hour schedule, 2024 → 2025) |
| 2 h | 8 | 0 |
| 1 h | 37 | 0 |

109 symbols change interval at least once (29 twice, 14 once, up to ten times) *(2026-11-06: the 109 is
`symbols_with_interval_changes` of `docs/funding_intervals.json`, which also lists observed-spacing entries; by declared
changes 59 symbols change — 14 once, 29 twice, 16 three to ten times — and 50 of the 109 have no declared change, their
only entry an equal-value observed `4.0→4.0`, i.e. no change)*; 29 of them change
inside the decision window (before 2025-06), the earliest on 2021-11-11; 30 are plain 8 h → 4 h
moves (first `SOLUSDT` 2022-11-09, last `ONEUSDT` 2026-09-22) and 37 symbols have episodes of
1-hour funding (47 switches to 1 h), all since 2025-05-06 (`LAYERUSDT`), with the observed spacing
agreeing. The
pattern of `SOLUSDT` in the FTX week — 8 h → 4 h on 2022-11-09 20:00, → 2 h on 11-10 04:00, back to
8 h on 11-18 16:00 — is the exchange shortening the interval while the rate sits at its cap. For
103 symbols the declared value and the observed spacing disagree at some instants (the change
instants themselves and 98 symbols with runs shorter than three settlements, the 142
`interval_anomaly` flags). Consequences for H3: the signal window must be time-based (as the
proposal says), the per-settlement accounting must read the interval from the data (it does,
`FundingSchedule`), and a mean of realised rates over a window has to be a time-weighted or
per-settlement quantity defined in `HYPOTHESIS_H3.md` with the 1-hour episodes in mind.

Per symbol (declared values, change instants, observed spacing between nominal settlements; the
full record including unchanged symbols is `docs/funding_intervals.json`):

| symbol | settlements | first | last | declared interval (h) | declared change(s) | observed spacing (h) | observed change(s) |
|---|---:|---|---|---|---|---|---|
| 1000BONKUSDT | 6259 | 2023-11-22 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| 1000RATSUSDT | 6121 | 2023-12-15 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| 1000SATSUSDT | 6139 | 2023-12-12 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| 1000XECUSDT | 5930 | 2021-09-17 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-07-13T09:00Z; 1→4 @ 2026-07-23T00:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-07-13T09:00Z; 1.0→4.0 @ 2026-07-23T04:00Z |
| 1MBABYDOGEUSDT | 4466 | 2024-09-16 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ACTUSDT | 4129 | 2024-11-11 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| AEVOUSDT | 5587 | 2024-03-13 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| AIXBTUSDT | 3894 | 2024-12-20 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ALCHUSDT | 3788 | 2025-01-07 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ALICEUSDT | 6780 | 2021-03-15 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-02-28T01:00Z; 1→4 @ 2026-03-03T08:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-02-28T01:00Z; 1.0→4.0 @ 2026-03-03T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| AMBUSDT | 4285 | 2023-03-30 | 2025-06-19 | 4, 8 | 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z |
| ANKRUSDT | 6844 | 2021-01-25 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-03-18T09:00Z; 1→4 @ 2026-03-20T04:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-03-18T09:00Z; 1.0→4.0 @ 2026-03-20T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| API3USDT | 8889 | 2022-02-21 | 2026-09-30 | 1, 4, 8 | 8→4 @ 2023-10-12T12:00Z; 4→1 @ 2025-08-19T13:00Z; 1→4 @ 2025-09-21T08:00Z | 1.0, 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→1.0 @ 2025-08-19T13:00Z; 1.0→4.0 @ 2025-09-21T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ARCUSDT | 3727 | 2025-01-17 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ARKUSDT | 5158 | 2023-09-19 | 2026-09-30 | 1, 4, 8 | 8→4 @ 2025-02-17T16:00Z; 4→1 @ 2026-02-01T17:00Z; 1→4 @ 2026-02-02T12:00Z; 4→1 @ 2026-09-14T05:00Z; 1→4 @ 2026-09-17T00:00Z; 4→1 @ 2026-09-30T21:00Z | 1.0, 4.0, 8.0 | 8.0→4.0 @ 2025-02-17T20:00Z; 4.0→1.0 @ 2026-02-01T17:00Z; 1.0→4.0 @ 2026-02-02T16:00Z; 4.0→4.0 @ 2026-06-24T12:00Z; 4.0→1.0 @ 2026-09-14T05:00Z; 1.0→4.0 @ 2026-09-17T04:00Z; 4.0→1.0 @ 2026-09-30T21:00Z |
| AUCTIONUSDT | 6183 | 2023-12-15 | 2026-09-30 | 1, 4 | 4→1 @ 2026-01-25T17:00Z; 1→4 @ 2026-01-29T04:00Z | 1.0, 4.0 | 4.0→1.0 @ 2026-01-25T17:00Z; 1.0→4.0 @ 2026-01-29T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| AXSUSDT | 7346 | 2020-11-20 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-01-17T17:00Z; 1→4 @ 2026-01-26T08:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-01-17T17:00Z; 1.0→4.0 @ 2026-01-26T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| BBUSDT | 5221 | 2024-05-13 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| BERAUSDT | 3607 | 2025-02-06 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| BIGTIMEUSDT | 6505 | 2023-10-12 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| BLURUSDT | 4347 | 2023-04-27 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-04-01T09:00Z; 1→4 @ 2026-04-03T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-04-01T09:00Z; 1.0→4.0 @ 2026-04-04T00:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| BLZUSDT | 7133 | 2020-09-16 | 2025-06-19 | 4, 8 | 8→4 @ 2023-08-14T12:00Z; 4→8 @ 2023-08-31T16:00Z; 8→4 @ 2023-09-05T20:00Z; 4→8 @ 2023-09-13T16:00Z; 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-08-14T12:00Z; 4.0→8.0 @ 2023-08-31T16:00Z; 8.0→4.0 @ 2023-09-05T20:00Z; 4.0→8.0 @ 2023-09-13T16:00Z; 8.0→4.0 @ 2023-10-12T12:00Z |
| BNXUSDT | 2998 | 2023-02-01 | 2025-06-19 | 4, 8 | 8→4 @ 2025-02-09T16:00Z | 4.0, 8.0 | 8.0→4.0 @ 2025-02-09T20:00Z |
| BOMEUSDT | 5571 | 2024-03-16 | 2026-09-30 | 4, 8 | 8→4 @ 2024-03-16T16:00Z | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| CAKEUSDT | 6379 | 2023-11-02 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| COTIUSDT | 6914 | 2021-03-10 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-07-28T01:00Z; 1→4 @ 2026-08-31T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-07-28T01:00Z; 1.0→4.0 @ 2026-09-01T00:00Z |
| COWUSDT | 4159 | 2024-11-06 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| DOGSUSDT | 4591 | 2024-08-26 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ENAUSDT | 5467 | 2024-04-02 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ENJUSDT | 7437 | 2020-09-29 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-03-18T09:00Z; 1→4 @ 2026-03-23T16:00Z; 4→1 @ 2026-04-08T17:00Z; 1→4 @ 2026-04-18T12:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-03-18T09:00Z; 1.0→4.0 @ 2026-03-23T20:00Z; 4.0→1.0 @ 2026-04-08T17:00Z; 1.0→4.0 @ 2026-04-18T16:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ETHFIUSDT | 5557 | 2024-03-18 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| FARTCOINUSDT | 3894 | 2024-12-20 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| FLMUSDT | 8483 | 2020-09-29 | 2025-11-21 | 2, 4, 8 | 8→2 @ 2023-09-05T20:00Z; 2→8 @ 2023-09-09T00:00Z; 8→4 @ 2023-10-12T12:00Z; 4→2 @ 2025-04-25T08:00Z; 2→4 @ 2025-07-18T16:00Z | 2.0, 4.0, 8.0 | 8.0→2.0 @ 2023-09-05T22:00Z; 2.0→8.0 @ 2023-09-09T00:00Z; 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→2.0 @ 2025-04-25T10:00Z; 2.0→4.0 @ 2025-07-18T20:00Z |
| FLOWUSDT | 6285 | 2022-02-09 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-12-27T17:00Z; 1→4 @ 2026-01-17T08:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-27T17:00Z; 1.0→4.0 @ 2026-01-17T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| GMTUSDT | 5866 | 2022-03-14 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-01-09T17:00Z; 1→4 @ 2026-01-14T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-01-09T17:00Z; 1.0→4.0 @ 2026-01-14T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| GOATUSDT | 4237 | 2024-10-24 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| HNTUSDT | 4266 | 2020-09-28 | 2024-08-15 | 4, 8 | 8→4 @ 2022-12-21T20:00Z; 4→8 @ 2022-12-26T08:00Z | 4.0, 8.0 | 8.0→4.0 @ 2022-12-21T20:00Z; 4.0→8.0 @ 2022-12-26T16:00Z |
| ICXUSDT | 7052 | 2020-09-14 | 2026-08-26 | 1, 4, 8 | 8→1 @ 2026-03-11T09:00Z; 1→4 @ 2026-03-13T04:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-03-11T09:00Z; 1.0→4.0 @ 2026-03-13T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| IDUSDT | 4307 | 2023-03-23 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-05-29T17:00Z; 1→4 @ 2026-06-02T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-05-29T17:00Z; 1.0→4.0 @ 2026-06-02T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| IMXUSDT | 8331 | 2022-02-11 | 2026-09-30 | 4, 8 | 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| IOSTUSDT | 7407 | 2020-02-21 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-09-10T01:00Z; 1→4 @ 2026-09-15T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-09-10T01:00Z; 1.0→4.0 @ 2026-09-16T00:00Z |
| IOUSDT | 5047 | 2024-06-11 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| JTOUSDT | 6164 | 2023-12-08 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| JUPUSDT | 5836 | 2024-02-01 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| KAITOUSDT | 3523 | 2025-02-20 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| KAVAUSDT | 8489 | 2020-07-28 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-11-09T09:00Z; 1→4 @ 2025-12-20T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-11-09T09:00Z; 1.0→4.0 @ 2025-12-21T00:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| LAYERUSDT | 5694 | 2025-02-11 | 2026-09-30 | 1, 2, 4 | 4→2 @ 2025-02-12T06:00Z; 2→4 @ 2025-02-17T08:00Z; 4→1 @ 2025-05-06T09:00Z; 1→4 @ 2025-07-18T16:00Z; 4→1 @ 2025-11-22T17:00Z; 1→4 @ 2026-01-02T16:00Z; 4→1 @ 2026-05-10T09:00Z; 1→4 @ 2026-05-12T04:00Z | 1.0, 2.0, 4.0 | 4.0→2.0 @ 2025-02-12T06:00Z; 2.0→4.0 @ 2025-02-17T12:00Z; 4.0→1.0 @ 2025-05-06T09:00Z; 1.0→4.0 @ 2025-07-18T20:00Z; 4.0→1.0 @ 2025-11-22T17:00Z; 1.0→4.0 @ 2026-01-02T16:00Z; 4.0→1.0 @ 2026-05-10T09:00Z; 1.0→4.0 @ 2026-05-12T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| LITUSDT | 6433 | 2021-02-18 | 2026-09-30 | 4, 8 | 8→4 @ 2025-12-23T20:00Z | 4.0, 8.0 | 8.0→4.0 @ 2025-12-24T00:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| LPTUSDT | 9519 | 2021-11-11 | 2026-09-30 | 1, 4, 8 | 8→4 @ 2023-08-13T12:00Z; 4→8 @ 2023-08-21T16:00Z; 8→4 @ 2023-10-12T12:00Z; 4→1 @ 2025-05-30T09:00Z; 1→4 @ 2025-07-18T16:00Z | 1.0, 4.0, 8.0 | 8.0→4.0 @ 2023-08-13T12:00Z; 4.0→8.0 @ 2023-08-21T16:00Z; 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→1.0 @ 2025-05-30T09:00Z; 1.0→4.0 @ 2025-07-18T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| LRCUSDT | 6662 | 2020-10-19 | 2026-03-24 | 1, 4, 8 | 8→1 @ 2025-12-11T01:00Z; 1→4 @ 2026-01-02T16:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-11T01:00Z; 1.0→4.0 @ 2026-01-02T16:00Z |
| LUNA2USDT | 5892 | 2022-09-10 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-12-05T17:00Z; 1→4 @ 2026-01-05T08:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-05T17:00Z; 1.0→4.0 @ 2026-01-05T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| MAGICUSDT | 5620 | 2023-01-23 | 2026-09-30 | 4, 8 | 8→4 @ 2025-04-21T20:00Z | 4.0, 8.0 | 8.0→4.0 @ 2025-04-21T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| MANTAUSDT | 5917 | 2024-01-18 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| MASKUSDT | 7777 | 2021-08-26 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-06-07T01:00Z; 1→4 @ 2025-07-18T16:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-06-07T01:00Z; 1.0→4.0 @ 2025-07-18T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| MEMEUSDT | 6373 | 2023-11-03 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| MEWUSDT | 5011 | 2024-06-17 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| MOODENGUSDT | 4232 | 2024-10-25 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| MOVEUSDT | 3997 | 2024-12-09 | 2026-09-30 | 1, 4 | 4→1 @ 2026-02-12T13:00Z; 1→4 @ 2026-02-14T12:00Z | 1.0, 4.0 | 4.0→1.0 @ 2026-02-12T13:00Z; 1.0→4.0 @ 2026-02-14T16:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| MTLUSDT | 6197 | 2021-03-30 | 2026-09-30 | 1, 4, 8 | 8→4 @ 2023-06-07T20:00Z; 4→8 @ 2023-06-09T00:00Z; 8→1 @ 2026-09-13T09:00Z; 1→4 @ 2026-09-19T12:00Z | 1.0, 4.0, 8.0 | 8.0→4.0 @ 2023-06-07T20:00Z; 4.0→8.0 @ 2023-06-09T00:00Z; 8.0→1.0 @ 2026-09-13T09:00Z; 1.0→4.0 @ 2026-09-19T16:00Z |
| MUBARAKUSDT | 3373 | 2025-03-17 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| NEIROUSDT | 4466 | 2024-09-16 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| NOTUSDT | 5203 | 2024-05-16 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| OGNUSDT | 6679 | 2021-04-01 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-03-12T01:00Z; 1→4 @ 2026-03-14T12:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-03-12T01:00Z; 1.0→4.0 @ 2026-03-14T16:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| OMGUSDT | 5448 | 2020-07-01 | 2025-06-19 | 2, 8 | 8→2 @ 2021-11-11T14:00Z; 2→8 @ 2021-11-12T08:00Z | 2.0, 8.0 | 8.0→2.0 @ 2021-11-11T16:00Z; 2.0→8.0 @ 2021-11-12T08:00Z |
| OMUSDT | 4623 | 2024-02-13 | 2026-02-23 | 1, 4, 8 | 8→4 @ 2024-02-13T16:00Z; 4→1 @ 2026-02-13T13:00Z | 1.0, 4.0 | 4.0→1.0 @ 2026-02-13T13:00Z |
| ONDOUSDT | 5905 | 2024-01-20 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ONEUSDT | 6294 | 2021-03-18 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-09-18T01:00Z; 1→4 @ 2026-09-22T12:00Z; 4→1 @ 2026-09-25T01:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-09-18T01:00Z; 1.0→4.0 @ 2026-09-22T16:00Z; 4.0→1.0 @ 2026-09-25T01:00Z |
| ONGUSDT | 6645 | 2023-11-27 | 2026-09-30 | 1, 4 | 4→1 @ 2026-08-21T01:00Z; 1→4 @ 2026-08-25T08:00Z; 4→1 @ 2026-08-26T21:00Z; 1→4 @ 2026-09-14T20:00Z | 1.0, 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z; 4.0→1.0 @ 2026-08-21T01:00Z; 1.0→4.0 @ 2026-08-25T12:00Z; 4.0→1.0 @ 2026-08-26T21:00Z; 1.0→4.0 @ 2026-09-15T00:00Z |
| ONTUSDT | 8574 | 2020-02-11 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-12-27T17:00Z; 1→4 @ 2026-01-02T20:00Z; 4→1 @ 2026-03-24T13:00Z; 1→4 @ 2026-04-13T16:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-27T17:00Z; 1.0→4.0 @ 2026-01-03T00:00Z; 4.0→1.0 @ 2026-03-24T13:00Z; 1.0→4.0 @ 2026-04-13T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ORCAUSDT | 4997 | 2024-12-06 | 2026-09-30 | 1, 2, 4 | 4→2 @ 2025-03-21T10:00Z; 2→4 @ 2025-03-24T08:00Z; 4→2 @ 2025-04-12T08:00Z; 2→4 @ 2025-04-16T12:00Z; 4→1 @ 2025-11-27T09:00Z; 1→4 @ 2026-01-02T16:00Z; 4→1 @ 2026-02-17T05:00Z; 1→4 @ 2026-02-25T00:00Z; 4→1 @ 2026-04-26T09:00Z; 1→4 @ 2026-05-06T20:00Z | 1.0, 2.0, 4.0 | 4.0→2.0 @ 2025-03-21T10:00Z; 2.0→4.0 @ 2025-03-24T12:00Z; 4.0→2.0 @ 2025-04-12T10:00Z; 2.0→4.0 @ 2025-04-16T16:00Z; 4.0→1.0 @ 2025-11-27T09:00Z; 1.0→4.0 @ 2026-01-02T16:00Z; 4.0→1.0 @ 2026-02-17T05:00Z; 1.0→4.0 @ 2026-02-25T00:00Z; 4.0→1.0 @ 2026-04-26T09:00Z; 1.0→4.0 @ 2026-05-06T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ORDIUSDT | 6349 | 2023-11-07 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| PENGUUSDT | 3913 | 2024-12-17 | 2026-09-30 | 4, 8 | 8→4 @ 2024-12-17T20:00Z | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| PERPUSDT | 5295 | 2023-03-03 | 2025-11-21 | 4, 8 | 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z |
| PNUTUSDT | 4129 | 2024-11-11 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| POLYXUSDT | 6531 | 2023-10-24 | 2026-09-30 | 1, 4, 8 | 8→4 @ 2023-10-25T04:00Z; 4→1 @ 2025-12-31T05:00Z; 1→4 @ 2026-01-05T20:00Z | 1.0, 4.0 | 4.0→1.0 @ 2025-12-31T05:00Z; 1.0→4.0 @ 2026-01-05T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| POPCATUSDT | 4615 | 2024-08-22 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| PYTHUSDT | 6259 | 2023-11-22 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| RAREUSDT | 4657 | 2024-08-15 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| REEFUSDT | 5473 | 2021-02-22 | 2025-06-19 | 4, 8 | 8→4 @ 2024-10-16T08:00Z | 4.0, 8.0 | 8.0→4.0 @ 2024-10-16T12:00Z |
| RVNUSDT | 8357 | 2021-02-23 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-06-05T17:00Z; 1→4 @ 2025-07-18T16:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-06-05T17:00Z; 1.0→4.0 @ 2025-07-18T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| SAGAUSDT | 5428 | 2024-04-09 | 2026-09-30 | 4, 8 | 8→4 @ 2024-04-09T12:00Z | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| SOLUSDT | 6700 | 2020-09-13 | 2026-09-30 | 2, 4, 8 | 8→4 @ 2022-11-09T20:00Z; 4→2 @ 2022-11-10T04:00Z; 2→8 @ 2022-11-18T16:00Z | 2.0, 4.0, 8.0 | 8.0→4.0 @ 2022-11-09T20:00Z; 4.0→2.0 @ 2022-11-10T06:00Z; 2.0→8.0 @ 2022-11-18T16:00Z |
| STGUSDT | 4864 | 2022-08-25 | 2026-09-24 | 1, 4, 8 | 8→1 @ 2026-06-13T09:00Z; 1→4 @ 2026-06-18T00:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-06-13T09:00Z; 1.0→4.0 @ 2026-06-18T04:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| STMXUSDT | 6519 | 2021-03-22 | 2025-06-19 | 2, 4, 8 | 8→2 @ 2023-07-23T10:00Z; 2→8 @ 2023-07-25T16:00Z; 8→4 @ 2023-10-12T12:00Z | 2.0, 4.0, 8.0 | 8.0→2.0 @ 2023-07-23T10:00Z; 2.0→8.0 @ 2023-07-26T00:00Z; 8.0→4.0 @ 2023-10-12T12:00Z |
| STORJUSDT | 7368 | 2020-09-15 | 2026-08-26 | 1, 4, 8 | 8→1 @ 2025-12-28T01:00Z; 1→4 @ 2026-01-04T12:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-28T01:00Z; 1.0→4.0 @ 2026-01-04T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| SUSDT | 3734 | 2025-01-16 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| SWARMSUSDT | 3787 | 2025-01-07 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| TAOUSDT | 5413 | 2024-04-11 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| TIAUSDT | 6390 | 2023-10-31 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| TLMUSDT | 4589 | 2023-03-01 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-03-02T01:00Z; 1→4 @ 2026-03-03T04:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-03-02T01:00Z; 1.0→4.0 @ 2026-03-03T08:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| TONUSDT | 5064 | 2024-03-01 | 2026-06-23 | 4, 8 | 8→4 @ 2024-03-01T16:00Z | 4.0 | — |
| TRBUSDT | 9909 | 2020-09-03 | 2026-09-30 | 4, 8 | 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| TRUMPUSDT | 3721 | 2025-01-18 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| TURBOUSDT | 5119 | 2024-05-30 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| UMAUSDT | 6676 | 2023-05-09 | 2026-09-30 | 4, 8 | 8→4 @ 2024-01-20T00:00Z | 4.0, 8.0 | 8.0→4.0 @ 2024-01-20T04:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| UNFIUSDT | 6647 | 2021-02-01 | 2025-06-19 | 4, 8 | 8→4 @ 2023-10-12T12:00Z | 4.0, 8.0 | 8.0→4.0 @ 2023-10-12T12:00Z |
| USUALUSDT | 3907 | 2024-12-18 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| VANAUSDT | 3919 | 2024-12-16 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| VIDTUSDT | 2227 | 2024-08-23 | 2025-06-19 | 2, 4, 8 | 8→4 @ 2024-08-23T12:00Z; 4→2 @ 2025-04-09T10:00Z | 2.0, 4.0 | 4.0→2.0 @ 2025-04-09T10:00Z |
| VIRTUALUSDT | 3955 | 2024-12-10 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| WIFUSDT | 5917 | 2024-01-18 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| WUSDT | 5461 | 2024-04-03 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| XAIUSDT | 5971 | 2024-01-09 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| XTZUSDT | 8643 | 2020-02-04 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-07-20T09:00Z; 1→4 @ 2025-07-22T12:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-07-20T09:00Z; 1.0→4.0 @ 2025-07-22T16:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| YGGUSDT | 6722 | 2023-08-04 | 2026-09-30 | 2, 4, 8 | 8→2 @ 2023-08-07T14:00Z; 2→8 @ 2023-08-08T16:00Z; 8→4 @ 2023-10-12T12:00Z | 2.0, 4.0, 8.0 | 8.0→2.0 @ 2023-08-07T16:00Z; 2.0→8.0 @ 2023-08-09T00:00Z; 8.0→4.0 @ 2023-10-12T12:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ZEREBROUSDT | 3817 | 2025-01-02 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ZILUSDT | 7778 | 2020-06-17 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2026-02-02T17:00Z; 1→4 @ 2026-02-12T04:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2026-02-02T17:00Z; 1.0→4.0 @ 2026-02-12T04:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |
| ZROUSDT | 4993 | 2024-06-20 | 2026-09-30 | 4 | — | 4.0 | 4.0→4.0 @ 2026-06-24T12:00Z |
| ZRXUSDT | 7824 | 2020-06-24 | 2026-09-30 | 1, 4, 8 | 8→1 @ 2025-12-30T09:00Z; 1→4 @ 2026-01-06T20:00Z | 1.0, 4.0, 8.0 | 8.0→1.0 @ 2025-12-30T09:00Z; 1.0→4.0 @ 2026-01-06T20:00Z; 4.0→4.0 @ 2026-06-24T12:00Z |

Since E-73 (2026-11-21) `scripts/funding_intervals.py` refuses a funding month whose last day is after 2026-10-15,
by its directory's name and before any file is read. Every symbol above ends on or before 2026-09-30, so the facts
are unchanged by it.

## 10. Known gaps, and what the measurements say about proposal §4

**Known gaps in the E-42 data, in one place.**

1. Vision's futures history starts 2020-01 for every symbol: the burn-in year has 3 … 25 candidates
   until 2020-08 (§7).
2. Two exchange-wide holes in the monthly kline files of 45–46 symbols (2022-02-26 … 28 and
   2022-04-01 … 02) and the six exchange-wide mark-price day holes (§8).
3. No funding for the first life of relisted contracts (`BNXUSDT` 2022-04 → 2023-02, `ICPUSDT`
   2021-05 → 2022-09, `TLMUSDT` 2021-07 → 2023-03) and none for any settled history (which is why
   settled rows are excluded from the screen); `LITUSDT` has no funding 2025-07 … 2025-11; `QTUMUSDT`
   and `JUPUSDT` miss their first month (§6, §8).
4. Post-delisting kline placeholders (zero volume, frozen price) for 131 ended symbols; the
   delisting instant must come from the funding data or the last traded bar (§6, §8).
5. Renames are visible only as klines that stop while funding continues (`EOSUSDT` → `AUSDT`,
   `MATICUSDT` → `POLUSDT`, `FRONTUSDT` → ?); `config/symbol_registry.csv` still has no rename
   history (§6). *(2026-11-06: since E-46 the file carries the three renames, `EOSUSDT->AUSDT`,
   `MATICUSDT->POLUSDT` and `FRONTUSDT->(none)`, with the windows `cts/data/universe_registry.py` derives;
   `docs/BACKTEST_PROTOCOL.md` §10.7.)*
6. The running month (2026-10) has klines and mark klines from daily files but no funding, as in
   §2.3; a symbol-set run clips every symbol to its listing span except active ones, which stay
   open-ended so the daily fallback applies.
7. `exchangeInfo` is a snapshot: 32 ended symbols have no `min_notional` / `step_size` (§6).

**Where the measurements differ from proposal §4.** Everything the proposal states as measured is
reproduced (symbol counts, the depth table, the delisted examples). The estimates differ:

* *"a universe screen … limits the 1h backfill to … on the order of 100 symbols, a few hours, and a
  few gigabytes"*: the top-40 screen's union is **237 symbols** (churn of the alt-coin tail: 110
  symbols are in a month-end top 40 for six months or fewer), the data is 0.8 GB of silver for the
  union (2.8 GB with the daily screen data), and the backfill is about an hour on a healthy link.
* *"about 20 MB and a few minutes per symbol"*: the per-symbol cost scales with the listing span;
  the union averages 3.4 MB of silver per symbol because most symbols have far less than BTC's
  81 months.
* *"the data carries `funding_interval_hours`"* (§3): true, and the intervals change per symbol
  with 1-hour and 2-hour episodes; a 3-day window holds 9, 18, 36 or 72 settlements depending on
  the symbol and the date (§9).
* *"a top-30 universe is well defined from 2021-01 onwards and thin before it"*: confirmed, and
  sharper — 30 candidates exist from 2020-08, 40 from 2020-10, 80 in 2021-02 (§7).
* *"a position in a symbol whose data ends is closed at the last available bar"*: the last
  available kline bar is a placeholder months after the delisting; the rule must use the last
  funding settlement or the last traded bar (§8).
