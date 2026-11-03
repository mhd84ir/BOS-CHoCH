#!/bin/bash
# Compress the audit log of every COMPLETED h3r2 run in place, losslessly: gzip -6 -k, verify the
# decompressed SHA-256 against the original's, then remove the original. Skips rows not 'completed' and any
# audit.jsonl the campaign process still holds open. Appends one line per file to artifacts/AUDIT_GZIP_LOG.txt.
set -u
R=/Users/mhd84.ir/Desktop/github/indicator
W=$R/.claude/worktrees/h3-decision-run2
MANIFEST=$W/artifacts/AUDIT_GZIP_LOG.txt
PID_PAT='^/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python -u scripts/experiments/run_h3_campaign.py'
if [ ! -f "$MANIFEST" ]; then
  printf '%s\n' "# h3r2 decision campaign: audit.jsonl of completed runs compressed in place after the run (disk pressure, user's decision 2026-11-01)." \
    "# audit.jsonl is written only by cts/risk/audit.py during its run; nothing in cts/analytics, cts/validation/gate.py or" \
    "# cts/research/campaign_h3.py reads or lists it (checked at 5627a20). Each line: UTC time, trial, original bytes and SHA-256," \
    "# compressed bytes, and 'verified' when gunzip -c reproduced the SHA-256 before the original was removed." >> "$MANIFEST"
fi
for d in "$W"/artifacts/runs/h3r2-*/; do
  d=${d%/}; t=$(basename "$d"); f=$d/audit.jsonl
  [ -f "$f" ] || continue
  status=$(sqlite3 "$R/state/trials.db" "select status from trials where trial_id='$t';" 2>/dev/null)
  [ "$status" = "completed" ] || { echo "skip $t status=${status:-?}"; continue; }
  pid=$(pgrep -f "$PID_PAT" | head -n1)
  if [ -n "$pid" ] && lsof -p "$pid" 2>/dev/null | grep -qF "$f"; then echo "skip $t: audit.jsonl still open"; continue; fi
  size=$(stat -f %z "$f"); sha=$(shasum -a 256 "$f" | cut -d' ' -f1); t0=$(date +%s)
  if gzip -6 -k "$f"; then
    gsize=$(stat -f %z "$f.gz"); vsha=$(gunzip -c "$f.gz" | shasum -a 256 | cut -d' ' -f1)
    if [ "$vsha" = "$sha" ]; then rm "$f"; ok=verified; else ok="MISMATCH original kept"; fi
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $t audit.jsonl bytes=$size sha256=$sha -> audit.jsonl.gz bytes=$gsize gzip-6 $(( $(date +%s)-t0 ))s $ok" | tee -a "$MANIFEST"
  else
    rm -f "$f.gz"; echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $t gzip FAILED, original kept" | tee -a "$MANIFEST"
  fi
done
df -k "$R" | awk 'NR==2{printf "free=%.2f GiB\n",$4/1048576}'
