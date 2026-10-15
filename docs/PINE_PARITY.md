# Pine ↔ Python parity record

`bos_choch.pine` (Pine v5) is the specification of the BOS/CHoCH structure logic;
`simulator/engine.py` is its batch Python port. This file records every parity
check that has been run against the port, with the command that reproduces it,
so that a later change can be judged against the same evidence. Plan references:
section B.4 (audit verdicts, signal timing contract) and tasks E-03a, E-04,
E-05a, E-05b.

## 1. Properties held by construction (audited line by line, plan B.4)

| Property | Pine | Python |
|---|---|---|
| Per-bar order | zone violations (line 239) → CHoCH- → CHoCH+ → BOS+ → BOS- | same order inside `BosChochEngine.run` (pinned by `tests/test_engine_causal.py::test_zone_violation_order_matches_pine`) |
| At most one structure event per bar | after CHoCH- the new protect level is the max high of the range (≥ close), so CHoCH+ cannot fire on the same bar, and a bear leg disables BOS+; mirror for the other side | same |
| Break condition | strict: `close > level` / `close < level`; a close exactly at the level never fires | same |
| Range scans | inclusive `[x1, x2]`, first extreme wins on ties (`f_range_extreme`) | `_range_extreme`, same tie rule |
| BOS eligibility | `bar_index >= pivotBar + rightBars + minBars` | `eligible_offset = right_bars + min_bars` |
| Pivot lag | pivot at `p` known at `p + rightBars` (`ta.pivothigh`) | `pivots.py`, same |
| Rescan fallback | keep the current active pivot when no higher/lower qualifying pivot exists after a BOS | `_rescan_active_swings`, same |
| `lastBosHigh` / `lastBosLow` | never reset | never reset (intentional, do not "fix") |
| Zone candle | demand = lowest-low candle of the range, supply = highest-high candle | `_zone_candle`, same |
| Zone violation | checked every bar for zones with `bar_index > eventBar`, demand broken by `low < level`, supply by `high > level`, at most once | `_check_zone_violations`, same, run before the event checks of the same bar |
| `maxSwings` default | 200 (`input.int(200, minval=50, maxval=2000)`, line 11) | `EngineConfig.max_swings = 200` since E-03a (was 2000) |

## 2. Deliberate deviations

| Area | Pine | Python | Reason |
|---|---|---|---|
| Zone bookkeeping limits | HISTORICAL mode trims the zone arrays to `maxZones` (200) oldest-first; PRESENT mode clears every zone when a new one is added (`f_add_zone`) | every zone is tracked until it is violated; nothing is trimmed or cleared | Pine's limits exist for its drawing budget (trimmed or cleared zones simply stop being checked). The port reports the superset so that violation records never depend on display settings. |
| `showZones` | zones optional | always tracked | display-only switch |
| Where the violation is recorded | the zone's array entry is flagged and its label deleted | the creating event gets `violated=True`, `violated_at_bar=v`, and a `ZONE_VIOLATED` record is appended to `SimulationResult.zone_events` at bar `v` | explicit, timestamped violation events for downstream consumers (plan B.4 timing contract) |
| Input validation | none | `_validate_input` rejects NaN/inf, `high < low`, `close ∉ [low, high]`, missing or non-numeric `high`/`low`/`close` | fail closed (plan D.4); `open` is not read by either implementation |
| Drawings, PRESENT/HISTORICAL mode, colours | present | absent | display only |

## 3. E-05a — `max_swings` 200 vs 2000 on the test fixtures

Command (from the repository root, any cwd works):

```bash
uv run python scripts/max_swings_diff.py --strict
```

Run on 2026-10-15 against the engine at commit `7e5f8f5` (E-03a), defaults
`left=3 right=3 min_bars=5`:

| file | rows | pivot highs | pivot lows | events @200 | events @2000 | differing | verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| tests/fixtures/bos_chain.csv | 120 | 9 | 6 | 7 | 7 | 0 | IDENTICAL |
| tests/fixtures/no_false_bos.csv | 60 | 0 | 0 | 0 | 0 | 0 | IDENTICAL |
| tests/fixtures/simple_bos_plus.csv | 65 | 4 | 4 | 2 | 2 | 0 | IDENTICAL |

Total: 0 differing events out of 9 (0.00%). Structure events, zone fields and
zone-violation records are all identical ("fully identical" in the script's
JSON output). The same holds for `--a 50 --b 2000` (Pine's `minval`).

Interpretation: the cap can only change an outcome when more than `max_swings`
pivots have formed since the current leg origin (`_pick_high`/`_pick_low`
ignore pivots at or before the origin). The fixtures contain at most 9 pivot
highs and 6 pivot lows in total, so neither cap can bind; the result is the
expected one and it **confirms the default of 200** (the old Python default of
2000 was a Python-only deviation from Pine). This check cannot exercise the cap
itself; that is E-05b on BTCUSDT 1h 2021 (highest pivot density), where the
default stays 200 unless the diff exceeds 2% of events.

## 4. E-04 — golden files: independent check of the first two events

`tests/test_golden.py` compares `bar, type, line_y, x1, x2, leg_before,
leg_after, protect_level, active_high_bar, active_low_bar` of every engine
event with `tests/fixtures/<name>_expected.json` (floats within 1e-8). On
2026-10-15 all three golden files passed against the E-03a engine **without
regeneration**. `no_false_bos` has no events in either.

The golden files are regression baselines, not an oracle, so the first two
events of each event-bearing fixture were re-derived from the raw CSV using
only the Pine rules (pivot = strict extreme over 3 bars each side, confirmed
3 bars later; from `LEG_NONE` the active pivot is the latest confirmed one;
BOS needs `bar >= pivot + 3 + 5` and a close strictly beyond the pivot;
protect level = extreme of the inclusive range; CHoCH- fires on the first
close strictly below the protect level unless a higher pivot is broken
first). A reader can repeat the check with the CSV and a calculator.

**simple_bos_plus.csv** — pivot highs (bar, price): (20, 102.5), (35, 103.7),
(42, 102.95), (50, 100.62); pivot lows: (10, 94.8), (24, 99.33), (36, 100.95),
(49, 98.6).

| # | Derivation | Golden |
|---|---|---|
| 1 | Pivot high 102.5 at bar 20 is confirmed at bar 23 and eligible from bar 28. The first close above 102.5 at or after 28 is bar 33 (close 103.2). BOS+ at 33, x1 = 20, line 102.5. Protect level = min low over [20, 33] = 99.33 at bar 24 (demand zone bar 24). | BOS+ bar 33, x1 20, line_y 102.5, protect 99.33, active_high_bar 20 ✓ |
| 2 | After the BOS+ only a pivot high above 102.5 could give another BOS+: 103.7 at bar 35 (confirmed 38, eligible 43) is never closed above before bar 49. The first close below 99.33 is bar 49 (close 98.85). CHoCH- at 49, x1 = 24, line 99.33. New protect level = max high over [24, 49] = 103.7 (bar 35, supply zone). | CHoCH- bar 49, x1 24, line_y 99.33, protect 103.7 ✓ |

**bos_chain.csv** — pivot highs: (20, 201.62), (24, 202.3), (28, 202.42),
(42, 205.72), (65, 199.5), (74, 197.32), (83, 200.02), (88, 201.42),
(101, 199.4); pivot lows: (12, 195.5), (32, 201.78), (61, 197.83),
(78, 195.8), (87, 194.95), (96, 197.9).

| # | Derivation | Golden |
|---|---|---|
| 1 | The active high moves to each newer pivot as it is confirmed (20 → 24 at bar 27 → 28 at bar 31); none is closed above while active and eligible until bar 36: 202.42 (bar 28) is eligible from 36 and close[36] = 203.5 > 202.42. BOS+ at 36, x1 = 28, line 202.42. Protect level = min low over [28, 36] = 201.78 at bar 32. | BOS+ bar 36, x1 28, line_y 202.42, protect 201.78, active_high_bar 28 ✓ |
| 2 | The only higher pivot, 205.72 at bar 42, is eligible from bar 50 and close[50] = 201.0 does not exceed it. close[50] = 201.0 < 201.78 is the first close below the protect level. CHoCH- at 50, x1 = 32, line 201.78. New protect level = max high over [32, 50] = 205.72 (bar 42). | CHoCH- bar 50, x1 32, line_y 201.78, protect 205.72 ✓ |

Fixture repair performed in the same task: 26 of the 120 rows of
`bos_chain.csv` had `open` outside `[low, high]`; each was clamped to the
nearer of the row's own `low`/`high` and no other cell changed. The engine
never reads `open`, and `tests/test_fixtures_valid.py` replays the 26
original values and asserts identical events, zone events, final leg and
final protect level; it also asserts that any `open` column (below `low`,
above `high`, or absent) leaves every fixture's output unchanged.

## 5. E-05b — parity on real data

Pending; depends on data ingestion (E-09). Run
`uv run python scripts/max_swings_diff.py data/<btcusdt_1h_2021>.csv --json docs/max_swings_diff_btcusdt_2021.json`
and record the table here. A TradingView comparison on `BINANCE:BTCUSDT.P`
is only possible if a plan with chart-data export is available (plan L-19).
