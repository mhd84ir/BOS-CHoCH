#!/bin/bash
# H4 decision campaign (prefix h4-): compress per_bar.csv and audit.jsonl of every COMPLETED h4-* run in place,
# losslessly: gzip -6 -k, verify the decompressed SHA-256 against the original's, then remove the original. Since the
# freeze (PR #26, cts/backtest/result.py::open_artifact_text) every reader opens <name>.gz when the plain file is
# absent, so a completed run can be compressed at any time; a row not 'completed', a file the campaign still holds open,
# and the adopted h3r2-base-* directories (symlinks, not matched by the glob) are skipped. One line per file to
# artifacts/RUN_GZIP_LOG.txt.
set -u
R=/Users/mhd84.ir/Desktop/github/indicator
W=$R/.claude/worktrees/h4-decision-run1
MANIFEST=$W/artifacts/RUN_GZIP_LOG.txt
PID_PAT='^/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python -u scripts/experiments/run_h3_campaign.py'
if [ ! -f "$MANIFEST" ]; then
  printf '%s\n' "# h4 decision campaign: per_bar.csv and audit.jsonl of completed h4-* runs compressed in place after the run (the sheet's D4," \
    "# rolling compression; readers open <name>.gz transparently since the H4 freeze, PR #26). Each line: UTC time, trial, file, original" \
    "# bytes and SHA-256, compressed bytes, and 'verified' when gunzip -c reproduced the SHA-256 before the original was removed." >> "$MANIFEST"
fi
for d in "$W"/artifacts/runs/h4-*/; do
  d=${d%/}; t=$(basename "$d")
  [ -L "$d" ] && continue
  status=$(sqlite3 "$R/state/trials.db" "select status from trials where trial_id='$t';" 2>/dev/null)
  [ "$status" = "completed" ] || { echo "skip $t status=${status:-?}"; continue; }
  pid=$(pgrep -f "$PID_PAT" | head -n1)
  for name in per_bar.csv audit.jsonl; do
    f=$d/$name; [ -f "$f" ] || continue
    if [ -n "$pid" ] && lsof -p "$pid" 2>/dev/null | grep -qF "$f"; then echo "skip $t: $name still open"; continue; fi
    size=$(stat -f %z "$f"); sha=$(shasum -a 256 "$f" | cut -d' ' -f1); t0=$(date +%s)
    if gzip -6 -k "$f"; then
      gsize=$(stat -f %z "$f.gz"); vsha=$(gunzip -c "$f.gz" | shasum -a 256 | cut -d' ' -f1)
      if [ "$vsha" = "$sha" ]; then rm "$f"; ok=verified; else rm -f "$f.gz"; ok="MISMATCH original kept, gz removed"; fi
      echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $t $name bytes=$size sha256=$sha -> $name.gz bytes=$gsize gzip-6 $(( $(date +%s)-t0 ))s $ok" | tee -a "$MANIFEST"
    else
      rm -f "$f.gz"; echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $t $name gzip FAILED, original kept" | tee -a "$MANIFEST"
    fi
  done
done
df -k "$R" | awk 'NR==2{printf "free=%.2f GiB\n",$4/1048576}'
