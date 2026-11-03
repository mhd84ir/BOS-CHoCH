#!/bin/bash
# Watchdog for the h3r2 decision campaign: samples the campaign process every INTERVAL seconds and exits when
# something needs the orchestrator — RSS over the limit, the first trial finished, the process gone, or the
# check-in time reached. It reads only; it never signals the process.
R=/Users/mhd84.ir/Desktop/github/indicator
W=$R/.claude/worktrees/h3-decision-run2
LOG=${1:?sample log path}; LIMIT_MB=${2:-4096}; MAXSEC=${3:-10800}; INTERVAL=${4:-60}; TRIAL=${5:-h3r2-h3a-1x}
PAT="^$R/.venv/bin/python -u scripts/experiments/run_h3_campaign.py"
start=$(date +%s); seen_running=0
while true; do
  now=$(date -u +%H:%M:%SZ); el=$(( $(date +%s) - start ))
  pid=$(pgrep -f "$PAT" | head -1)
  if [ -z "$pid" ]; then echo "$now +${el}s PROCESS GONE" >> "$LOG"; exit 0; fi
  rss_mb=$(( $(ps -o rss= -p "$pid" | tr -d ' ') / 1024 ))
  swap=$(sysctl -n vm.swapusage | sed -E 's/total = ([0-9.]+)M +used = ([0-9.]+)M.*/\2\/\1 MB/')
  free=$(df -h "$R" | tail -1 | awk '{print $4}')
  audit="$W/artifacts/runs/$TRIAL/audit.jsonl"
  if [ -f "$audit" ]; then
    lines=$(wc -l < "$audit" | tr -d ' ')
    last=$(tail -c 4000 "$audit" | grep -oE '20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z' | tail -1)
  else lines=0; last=-; fi
  status=$(sqlite3 -readonly "$R/state/trials.db" "select status from trials where trial_id='$TRIAL'" 2>/dev/null)
  nrows=$(sqlite3 -readonly "$R/state/trials.db" "select count(*) from trials where trial_id like 'h3r2-%'" 2>/dev/null)
  echo "$now +${el}s pid=$pid rss=${rss_mb}MB swap=$swap disk=$free audit_lines=$lines last=$last $TRIAL=$status h3r2_rows=$nrows" >> "$LOG"
  [ "$status" = "running" ] && seen_running=1
  if [ "$rss_mb" -gt "$LIMIT_MB" ]; then echo "$now ALERT rss ${rss_mb}MB > ${LIMIT_MB}MB" >> "$LOG"; exit 2; fi
  if [ "$seen_running" = 1 ] && [ -n "$status" ] && [ "$status" != "running" ]; then echo "$now TRIAL $TRIAL finished: $status" >> "$LOG"; exit 4; fi
  if [ "$el" -ge "$MAXSEC" ]; then echo "$now CHECK-IN after ${el}s" >> "$LOG"; exit 3; fi
  sleep "$INTERVAL"
done
