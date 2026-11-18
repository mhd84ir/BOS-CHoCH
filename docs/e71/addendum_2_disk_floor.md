# E-71 protocol, addendum 2: the free-space floor

**Written 2026-11-12, before any run, on the owner's word.** `docs/E71_PROTOCOL.md` section 9.4 says: "Until the
free space is at least **20 GB** no suite and no run is started. A portfolio run is not started below **3 GB** free
at any time." The volume had 13 GB free and the space is not the project's to free (the data store is 2.7 GB; the
rest of the volume is the owner's). The session put two options to the owner, to wait for 20 GB or to start with a
lower floor and a kill switch, and the owner answered:

> «با ۱۳ گیگ شروع کن» ("start with 13 GB")

This addendum replaces the two sentences quoted above and nothing else. No rule about data, ids, coins, costs,
metrics, acceptance or the holdout is touched, and nothing here depends on a result: none exists.

## The floor from now on

| What | Rule |
|---|---|
| The whole test suite | not started below **8 GB** free; run **serially** (one process, no `-n`), under a watchdog that terminates it when the free space falls below **4 GB** |
| A per-coin run (one symbol) | not started below **8 GB** free |
| A run on the 237-symbol union (the two burn-in references and every book run) | not started below **10 GB** free |
| Any run while it runs | terminated by the launcher when the free space falls below **1.5 GB** (`--kill-below-gb`); a terminated run is logged as killed and repeated under a new id |
| When a floor stops the work | the session stops and reports. It deletes nothing and frees nothing |

Free space is read with `shutil.disk_usage` on the artifacts volume and is stated in decimal gigabytes (10⁹ bytes),
as the launcher computes it.

## Why 20 GB was written and what is known now

The 20 GB of section 9.4 was a margin set after the baseline suite ran the volume to zero from 9.2 GB with three
workers. Measured since: one suite run leaves about 1.8 GB of temporary files, which pytest rotates (it keeps the
last three runs); the rest of what that run consumed was swap, which the machine allocates on the same volume and
which three parallel workers on 8 GB of memory drive up. A serial run holds one process. A per-coin run writes a few
megabytes and its large files are gzipped when it ends. A run on the union writes 0.5 to 0.8 GB before compression,
by the measurements of `docs/BACKTEST_PROTOCOL.md` §11.

## What this risks, as told to the owner

If another program fills the volume while a run is in progress, the run is terminated and repeated; the registry
keeps both rows. The free space on this machine moves by gigabytes without the project writing anything (it was
12.9 GB an hour before this was written and 11.2 GB when it was), so a floor can stop the work at any point. That
is the floor working.
