---
name: preregistration-rules
description: The pre-registration discipline of this repository. It covers what is frozen and pinned by hash, what is append-only, the errata form for a wrong record, which pins move when a record is added, and "refuse more, never less". Use it before you touch any file under docs/, config/ or docs/decisions/, any hypothesis family (H1–H5, HX), the trial registry, the test-split lock or a decision record. Also use it when someone asks to "fix", "correct" or "update" a record or a hypothesis document, even when the change looks like a typo.
---

# Pre-registration rules

The program's results are honest only if nothing decided is changed afterwards. A frozen document's SHA-256 sits in
its record and is checked on every import of the registry bootstrap. Several tests pin a record's bytes, or the bytes
above its last dated block. A whitespace change is enough to break that evidence. Never "tidy" these files.

## What is frozen (never edit, reformat, rename or move)

- `docs/HYPOTHESIS.md` (H1), `docs/HYPOTHESIS_H2.md` (WITHDRAWN), `_H3.md`, `_H4.md` (frozen; tags `h3-frozen` and
  `h4-frozen`), `_H5.md` (CLOSED). Their records are `config/preregistration.json`, `config/preregistration_h3.json`
  and `config/preregistration_h4.json`.
- `docs/HYPOTHESIS_ERRATA.md`, `docs/HYPOTHESIS_H3_ERRATA.md`: errata files. Their existing entries are pinned. A new
  entry is appended only by a task that is about errata.
- Every existing file under `config/`: splits, records, the restored trial rows `registered_trials_*.json`,
  `family_decisions.json`, the risk, execution and strategy YAML (hashed into every trial), and the symbol files.
- Every existing file under `docs/decisions/`: gate records, freeze sheets, proposals, the closing record, and their
  `_evidence/` directories.
- `bos_choch.pine`, and the `docs/HYPOTHESIS_*_calibration/` directories (records of their date; E-57 left
  `export_rows_e55.py` "as recorded").
- `config/test_split_opened.json` must never be written. It does not exist, and only `--unlock-test` under a frozen,
  undecided family could create it.

## Append-only records

A record changes only by a new **dated block at its end**. Example: the blocks `**E-57 (2026-11-08).**` …
`**E-62 (2026-11-10).**` at the end of `docs/decisions/program_closure.md` §9. Each block says what was open and
since when, who found it, the owner's words (Persian, with an English gloss) and date, what changed, where the check
lives and what it leaves open. It ends with "nothing above it changes". Tests pin the text **above** the new block by
SHA-256 (for example `CLOSURE_BEFORE_E61_UNLOCK_SHA256`). So a later block appended after the last one moves no pin,
and any edit above it does.

## A record that is wrong

Never correct it in place. Write an errata file next to it, `docs/decisions/<record>_errata.md` (for example
`gate_c_h3_errata.md`, entries G1 and G2), or an entry in the family's `docs/HYPOTHESIS_<F>_ERRATA.md` (E1…E6). Each
entry is dated and has these parts: **Recorded text** (section and line numbers, quoted), **What is the case** (with
sources), **Effect** (on the verdict and the counts), **Other statements of the record that depend on it**, and
**Where the same statement is repeated**. Files that repeat the claim and are frozen are listed, not edited. Pin the
errata in a test (see `tests/test_h3_gate_errata.py`, which pins three hashes). Whether to write an erratum at all is
the owner's call.

## The counts and the guards

- Rule R1: `N = count_all()` validation-reading trials across all families, **88**, never reset. A fresh
  `bootstrap_registry` gives **88 / 275** rows. A change that moves either number is a behaviour change.
- Guards live in `cts/backtest/splits.py` (`guard_family_may_register`, `check_test_unlock`). Decided families
  (`config/family_decisions.json`: H1, H3, H4 FAIL) refuse validation reads and the unlock. H2 (withdrawn) and H5
  (closed) refuse by their document's status. A validation read needs a frozen document that the parser accepts and
  that declares the id's family.
- **Refuse more, never less.** A guard change may only add refusals. Keep every earlier refusal message word for word
  and in its order. Never loosen `FAMILY_DECISIONS`, edit `family_decisions.json` or reset a count.

## Which pins move when a record is added

A new record file can falsify pins in the previous family's tests. One example is the exact list
`preregistration_record_files() == [...]` and the family import list in `tests/test_h4_preregistration.py` (E-53).
Search the tests for the list or count you change (`git grep -n "registered_trials_\|preregistration_record_files"
tests`). Move each pin with a `Moved at E-NN` reason (see the `changing-pinned-behaviour` skill). A brief that says
"the previous family's tests stay untouched" needs that exception stated.

## Worked example (E-59, H3 gate errata)

`docs/decisions/gate_c_h3.md` §4 said the burn-in grid "was run before the freeze". It was never run. E-59 did not
edit the gate record. It wrote `docs/decisions/gate_c_h3_errata.md` (G1: the recorded text at lines 113–115, what is
the case, the effect, where it is repeated) and errata **E6** of `docs/HYPOTHESIS_H3_ERRATA.md`. It appended a dated
**E-59 (2026-11-09)** block to `program_closure.md` §9 with the owner's «ادامه بده» ("continue"), and pinned it all in
`tests/test_h3_gate_errata.py`. The verdict (FAIL) and the counts (88 / 275) were unchanged, and the record says so.
