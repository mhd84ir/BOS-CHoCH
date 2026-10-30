# Errata to docs/HYPOTHESIS_H3.md (family H3)

`docs/HYPOTHESIS_H3.md` is frozen (E-48, 2026-10-28): its SHA-256 is recorded in `config/preregistration_h3.json`
and checked by the test-split unlock, by the registry's bootstrap and by `tests/test_h3_preregistration.py`.
Sections 1–12 are never edited. This file records, dated, every place where the implementation deliberately
deviates from the letter of the pre-registered text, why, and the measured size of the effect, and every
disclosure the freeze sheet (`docs/decisions/h3_freeze.md`) asked to be carried here. None of these entries
changes a hypothesis, a parameter, a threshold, a timeframe, a regime definition or a selection rule; a change
of any pre-registered quantity would instead be a new family with its own document (HYPOTHESIS.md, "Change
control"). The E-45 pre-flight under the complete `config/risk/h3.yaml` recorded zero actions of every §7.1–§7.6
limit on the burn-in (section 12.3's successor paragraph, `docs/HYPOTHESIS_H3_calibration/preflight_e45.txt`),
so no limit action is listed here. The file was created at the freeze with the three entries below and nothing
else.

## E1 — 2026-10-28 — The rename instants were fixed by reading validation-period kline files outside any trial (sheet item D2)

**Pre-registered text (§0, §6).** "The burn-in window is the only data this document has looked at"; "no bar of
the validation split (2024-02-01 →) … has been read by anything of family H3" (the header of the draft).

**What happened (E-46, 2026-10-26; `docs/BACKTEST_PROTOCOL.md` §10.7 E-46 item 10; `config/symbol_registry.csv`
`source` column).** To fix the exact effective instants of the three renames of §7.6 (`EOSUSDT → AUSDT`,
`MATICUSDT → POLUSDT`, `FRONTUSDT → (none)`), the E-46 session read the silver 1h kline files of `EOSUSDT`,
`MATICUSDT` and `FRONTUSDT` for the months 2024-08 … 2025-05 — validation-period months — outside any trial,
through polars directly and not through the harness or the loader, using the `close_time_ms` and `volume`
columns only, to find each old name's last positive-volume bar (2025-05-21, 2024-09-04 and 2024-08-23). No price
path was read or used; no run, decision, statistic or registry row saw these files; the new names' instants
(`AUSDT`, `POLUSDT`) come from the committed universe file.

**Reason.** The rename history of the registry needs the instant at which an old name stops trading, and Vision
carries no rename notice; the instant is a timestamp, not a return.

**Measured effect.** None on any run: the derived listed windows of the three rows equal the ones
`cts/data/universe_registry.py` derives (a test pins it), so no set run reads other data and the old name is still
force-closed from the data (`data_ends`). The read is disclosed here because §0's provenance sentence is about
every read of the validation period, not only about runs.

## E2 — 2026-10-28 — The `TRADIFI_PERPETUAL` exclusion of §1.1 was absent from the code while the calibration ran (sheet item D5)

**Pre-registered text (§1, "Instruments"; §1.1 item 1; §13 item 5).** "`TRADIFI_PERPETUAL` contracts (stock and
commodity perpetuals listed from 2025-12, none inside the decision window) … are excluded by rule"; "the universe
rule excludes the kind by name (`cts/data/symbol_universe.py`)".

**What happened (found by the orchestrator on 2026-10-26 while running the §13 checks).** Nothing in the code read
the `contract_type` field: `cts/data/symbol_universe.py` classified a row's kind from the name suffix only
(`perpetual` / `settled`), so the 212 stock and commodity perpetuals of `config/symbol_universe.csv` were
`kind = perpetual`, and the universe rule of `cts/portfolio/universe.py` admits every perpetual with 60 days of
history, 20 observations and a positive median. The exclusion was a rule of the document, not of the code, during
every calibration run of §12, the E-45 pre-flight and the E-46 campaign.

**Implemented at the freeze (E-48, option (iii) of the sheet).** `cts/data/symbol_universe.py` classifies a row
whose exchangeInfo `contract_type` is `TRADIFI_PERPETUAL` as the kind `tradfi_perpetual` by that field (the
committed file of 2026-10-18 writes `perpetual` in the `kind` column; the reader classifies it by the field
anyway), `SymbolUniverse.symbols()` leaves the kind out by default, and
`cts/data/universe_registry.py::registry_from_universe` refuses such a symbol before any data is loaded, naming
§1.1. Tests on the committed file: 212 such rows, none admitted by `symbols()`, by the 237-symbol union of
`config/universe_screen.json` or by the registry derivation (`tests/test_symbol_universe.py`); a fixture row
exercises the build, the CSV round trip in both shapes and the refusal.

**Measured effect.** None on any run made before the freeze: every `TRADIFI_PERPETUAL` row has its first kline
and funding month in 2025-12 or later and an onboard date after 2025-05-31, so no burn-in run, no pre-flight, no
campaign run and no decision-window run could contain one; `config/universe_screen.json` is unchanged. The
exclusion matters for the test split (2025-06-01 → 2026-10-15), where 179 of them would otherwise pass the 60-day
history rule inside the split; the frozen text and the code now agree before any test-split run exists.

## E3 — 2026-10-28 — A single-symbol probe of the family guard read two decision-window days under the `H3-dev` id before the freeze (sheet item D6)

**Pre-registered text (§0).** "The burn-in window is the only data this document has looked at; the decision
window has been looked at by nothing of H3." (The frozen §0 makes the sentence exact; this entry is the record.)

**What happened (the orchestrator, 2026-10-24; registry rows created 2026-10-23T20:31Z; preserved in the main
checkout's `state/orchestrator_probes_2026-10-24.json`, registered at the freeze in
`config/registered_trials_orchestrator_probes_2026-10-24.json`).** While verifying E-47's family wiring against a
scratch registry, the orchestrator ran `probe-h3dev-train`: `buy_hold` on `BTCUSDT` alone, `--hypothesis-id
H3-dev`, window 2021-03-01 → 2021-03-02 — two days of H1's train split that lie inside H3's decision window
(2021-02-01 → 2025-05-31) — warm-up 8,760 bars, one fill, net +46.53 USD, `reads_validation = 0`, together with
its companion `probe-h1-val` (`flat`, `BTCUSDT`, one validation day 2024-03-01 under `H1`, which rule R1 counts:
the program-wide count is 39 at the freeze, not 38). No carry logic, no universe, no signal and no H3 strategy
ran, so no information about H3 came out of the probe; but the sentence of §0, to the letter, was not true of
a run that carried the `H3-dev` id.

**Reason.** The probe confirmed that a train-only `H3-dev` trial is admitted by the family guard
(`guard_family_may_register`) while a validation-reading one is refused; it tested the guard, not the family.

**Measured effect.** None on any H3 quantity: a buy-and-hold of BTCUSDT over 48 hours reads no funding
cross-section and ranks nothing. The row is in the program registry as a train-only `H3-dev` trial outside rule
R1's count (§13 item 2: every `H3` / `H3-dev` row has `reads_validation = 0`, this one included).
