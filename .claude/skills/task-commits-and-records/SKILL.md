---
name: task-commits-and-records
description: The commit, branch, hand-over and PR conventions of this repository. It covers E-NN numbering, "E-NN (k): …" commit titles, the PR body's sections, the dated block in the closing record, and who pushes and who merges. Use it whenever you are about to commit, write a commit message, write a hand-over note or report, draft a PR body, or record an owner's decision. Also use it when you start a task from a brief that names an E-number.
---

# Commits, records and hand-over

The git history is part of the audit trail. A reviewer reads one commit at a time to see that nothing frozen moved, so
each commit carries one concern, and its title says the path and what changed.

## Before the first commit

- Check the worktree's base: `git merge-base --is-ancestor <the brief's base> HEAD`. Cards have cut worktrees from
  main without the previous task's tip (E-60, E-61). If the base is wrong, ask the orchestrator. Never guess.
- A task is one branch, `claude/<name>`, in its own worktree. The orchestrator assigns the number `E-NN`. E-71 is the
  last used on 2026-11-18 (`git log --format=%s | grep -o '^E-[0-9]*' | sort -u`). Proposals use their own prefix (`H6 proposal (k)`).

## Commit titles

```
E-NN (k): <path or subject> — <what changed and why, concretely>
```

- `k` counts the task's commits: 1, 2, 3. Letters split one step (`2a`, `2b`, `4a`).
- Name the file or the rule first. Then say what it does, using the record's words. Long titles are normal here; the
  body may be empty.
- If a commit is red on its own, its message says so and names the commit that turns it green.
- End every message with the attribution trailer the session was given (`Co-Authored-By: …`). Use your own model's
  name.
- Stage paths by name. Never use `git add -A` in a worktree that shares a checkout with run directories.

## The record of an owner's decision

The owner writes in Persian. Quote the exact words in «guillemets» with an English gloss in parentheses, the date (by
UTC: the owner's local time is UTC+03:30, so the local date can be one day later), and who relayed it ("relayed and recorded by the orchestrator session").
Example from `program_closure.md`: **«توقف، E-58»** ("stop, E-58"). The block goes at the end of the record (see the
`preregistration-rules` skill).

## Hand-over

When the task is done, write a note in the shared side-session notes folder the brief names, `e<NN>-<slug>.md`. It
gives the branch and worktree, the base, the commits (oldest first), the checks with counts, the moved pins as a table
(file, pin, now), the decisions you took and why, where a source contradicted the brief, and what is left open. Your
final report repeats the branch, the tip and the counts in its first lines.

## Who pushes and who merges

- A task session never pushes and never opens a PR.
- The orchestrator verifies the branch independently (its own suite and a probe), and opens the PR only on the
  owner's word.
- The owner decides the merge. PRs land as merge commits (`Merge pull request #NN from mhd84ir/claude/...`). The
  merged remote branch stays on origin (`docs/decisions/program_closure.md` §8 counts them): deleting it is the
  owner's call. The orchestrator removes the task's worktree and its merged local branch once the owner says so.
- One exception is on record, and it is not a precedent. At E-71 the owner, asked by name, told the task session
  directly to push and open the PR («push و PR», 2026-11-18; PR #53). The PR body says that the task session opened
  it and that the orchestrator's verification had not been made. A general permission (the owner's «اجازه کارایی که
  میخوای رو بهت میدم», "I give you permission for the things you want to do") was not taken as that word. For a push,
  a PR, a merge or a deletion, ask by name and act only on the answer (`docs/E71_REPORT.md`, sections 22 and 23).
- Before a worktree is removed, check what it holds that no commit holds. E-71's worktree held the task's scratch
  registry and 4.1 GB of run directories (`state/e71/`, `artifacts/e71/`) until 2026-11-18. The owner, asked by name,
  had them deleted, and a manifest of every file was committed first (`docs/e71/evidence/scratch_deleted/`, written
  by `scripts/experiments/e71_scratch_manifest.py`; `docs/E71_REPORT.md`, section 25). A deletion like that is always
  the owner's call, and the manifest always comes first.

## PR body sections (as in PR #40)

`## What this is` (one bold sentence, then the owner's word and why) → `## The rules` or `## What changed` →
`## What this PR lands` (code, tests, documents, with paths) → `## The measures` (probe numbers before the change) →
`## Found and left open, stated in the record` → `## Checks` (the suite's counts, exit code and time, on which tip and
in which session, plus ruff, format and mypy, and what the orchestrator re-ran) → the attribution line.

## Worked example (E-62)

```
E-62 (1): frozen means parsed, and the single-opening marker names the family whose document unlocked — cts/backtest/splits.py asks the parser last in guard_family_may_register … Not green alone: five earlier pins move in the next commit.
E-62 (2): the pins the two rules move — five tests in three files, each with its "Moved at E-62" reason: …
E-62 (3): the dated E-62 block appended to docs/decisions/program_closure.md §9 (…; nothing above it changes); docs/BACKTEST_PROTOCOL.md §5 …; their pins
```

The hand-over note was `e62-frozen-means-parsed.md`. The orchestrator re-ran the suite on `141e993`, and the owner
merged PR #40 as `b7d900f`.
