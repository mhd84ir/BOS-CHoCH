---
name: changing-pinned-behaviour
description: How to change a guard, a refusal, a count or any behaviour that existing tests pin in this repository. You measure first with a logging probe that refuses nothing, then move each pin with a "Moved at E-NN" reason, use the HX test family and its helpers, and follow the three-commit shape. Use it whenever a task changes cts/backtest/splits.py, the registry, the harnesses' refusals, a CLI exit code or printed text, or anything that makes existing tests fail. Use it too when you are tempted to edit an existing assertion, or when a brief says "close the gap", "tighten the guard" or "move the pins".
---

# Changing pinned behaviour

A refusal here is evidence. If a pin moves without a recorded reason, nobody can tell a deliberate rule from a broken
one later. So you predict exactly which tests a change breaks before you make it, then move only those, each with its
reason. Predicted and observed must match.

## 1. Measure before you change anything

Write a scratch pytest plugin in your scratchpad that **wraps** the function the new rule will call (logging only,
refusing nothing). Run the whole suite once with it:

```bash
PYTHONPATH="$SCRATCH" $PY/python -m pytest -q -p no:cacheprovider -p probe_e63 > "$SCRATCH/probe.txt" 2>&1
```

- Wrap the module-level function the guard calls last, or the first one after its existing refusals. Examples are
  `splits.declared_family`, `splits.hypothesis_sha256` and `TrialRegistry.register`.
- In the wrapper, log the test (`os.environ["PYTEST_CURRENT_TEST"]`), the status, the read and the caller. Read the
  caller's arguments with `sys._getframe(1).f_locals`.
- The log gives the list of tests the rule would break. Write that number down. It is the prediction you check in
  step 3.

## 2. Commit 1: the code and its new tests

Make the change in the code. Add a new test file that pins the new rule at every entry point: the guard, both
harnesses before a row is registered, the CLI's exit code, the unlock, and the loader. Keep every earlier refusal
message word for word and in its order. The rule only adds refusals. This commit is allowed to be red, and its message
says so ("Not green alone: five earlier pins move in the next commit.").

## 3. Commit 2: the moved pins

Run the suite. The failures must be exactly the predicted list. A test you did not predict means the probe missed a
path, so go back to step 1. For each failing test:

- Change it to pin the new behaviour. Add a sentence in its docstring or a comment that starts `Moved at E-NN:` and
  says what it pinned, why that is no longer true, and what it pins now.
- Keep the test's **name** when a record or hand-over cites it. Say so: "(the name stays: the E-61 hand-over cites
  it)".
- When the test used the default family (`H1`, decided) for a validation read or an unlock, move it to the undecided
  test family through `tests/decided_helpers.py`: `undecided_family(tmp_path)` or `undecided_document(...)` with
  `hypothesis_path=`, `undecided_record` for the hash rule, and the `hx_governed` fixture where the code resolves the
  document from the id (the CLI, `Campaign`). Bare `HX` (no document) is only for train-only runs. Use `HY` to pin "an
  id without a document is refused" next to a governed `HX`.
- A test that unlocks the test split passes the family's own record (`record_path=` / `preregistration_path=`).

A new test can also check that the moved tests carry their reason. `tests/test_frozen_means_parsed.py` asserts
`"Moved at E-62" in body` for each test it moved.

## 4. Commit 3: the record and the prose

Append the dated block to `docs/decisions/program_closure.md` §9, and add the sentences in
`docs/BACKTEST_PROTOCOL.md` (and in `README.md` if the owner reads it there). Add their pins, including the prefix hash
of the record above the new block. Follow the `preregistration-rules` skill for the block's content, and
`task-commits-and-records` for the commit titles.

## When the fix could move a recorded number

Then the fix is not yours to make by default (`CLAUDE.md` rules 3 and 8). E-71 proved five such defects in the risk
envelope and fixed none of them by default:

1. Prove the defect with a test that fails on the code as it stands. Keep the test as `xfail(strict=True)`, with the
   observed value in its reason (`tests/test_e71_defects.py`).
2. Measure the effect on train-split runs with a probe commit that is on no branch, and commit the patch and the
   evidence (`docs/e71/defects/`). Bring the owner the reproducer and the measured effect, and wait.
3. If the owner chooses the opt-in fix, it is an optional boolean of the risk file: its own key group in
   `cts/config/loader.py` (`OPT_IN_RISK_LIMIT_KEYS`), `None` by default, read through a property of `RiskPolicy`, and
   written to a policy snapshot, `config.json` or an audit line only when it is set. Unset must be byte-identical. Show
   that with the suite and with an identity check on real train bars (the `running-on-real-data` skill).
4. Set the key only in a new risk file, never in an existing one. The `xfail(strict=True)` proof stays as it is,
   because the default has not changed.
5. Every figure you give the owner as a reason comes from a committed command, not from a scratch script. E-71 gave
   one wrong count (57 rows for 10: it read a row's `metrics` and not its `metrics_json`) and had to go back to the
   owner with the right one (`docs/E71_REPORT.md`, sections 17 and 18).

## Pitfalls

- `splits.py` imports nothing from above it. The parser installs its check at import
  (`splits.install_preregistration_check`), and the guard fails closed without it. A new module that reaches the guard
  must import `cts.validation.hypothesis_doc`. To test "no parser", monkeypatch `splits._PREREGISTRATION_CHECK` to
  `None`.
- The marker path is redirected for every test by the autouse fixture in `tests/conftest.py`. Never write
  `config/test_split_opened.json`.
- `check_test_unlock` checks the marker before the decision, so pin an H1 refusal before any passing unlock in a test.

## Worked example (E-62, PR #40)

The rule was "frozen means parsed". The probe wrapped `splits.declared_family`, `splits.hypothesis_sha256` and
`TrialRegistry.register` and predicted 5 failures, and 5 failed. The three commits were:

- `94eecb5` **E-62 (1)**: `splits.py`, `hypothesis_doc.py`, the loader, and the new `tests/test_frozen_means_parsed.py`.
  The message says it is "not green alone".
- `f658fdc` **E-62 (2)**: five tests in three files, each with "Moved at E-62". Four moved from H1's default record to
  the family's own, and one kept its name because the E-61 hand-over cites it.
- `141e993` **E-62 (3)**: the dated E-62 block in `program_closure.md` §9, `BACKTEST_PROTOCOL.md` §5, and their pins.

E-61 did the same with a 15-predicted, 15-failed probe.
