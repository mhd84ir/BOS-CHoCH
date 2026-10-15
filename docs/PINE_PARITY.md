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

Pending (added by E-04).

## 5. E-05b — parity on real data

Pending; depends on data ingestion (E-09). Run
`uv run python scripts/max_swings_diff.py data/<btcusdt_1h_2021>.csv --json docs/max_swings_diff_btcusdt_2021.json`
and record the table here. A TradingView comparison on `BINANCE:BTCUSDT.P`
is only possible if a plan with chart-data export is available (plan L-19).
