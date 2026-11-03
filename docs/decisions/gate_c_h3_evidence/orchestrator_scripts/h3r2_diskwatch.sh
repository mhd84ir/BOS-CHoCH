#!/bin/bash
# Watcher for the h3r2 decision campaign. Samples every INTERVAL seconds; on the first tick and whenever a new
# registry row appears (the previous run finished) it compresses finished runs' audit logs (h3r2_gzip_audits.sh,
# the user's 2026-11-01 decision). Exits so the orchestrator is woken: 0 process gone, 2 RSS over LIMIT_MB,
# 3 check-in after MAXSEC, 5 free disk under MIN_FREE_MIB (pause with kill -STOP).
LOG=${1:?sample log path}; MIN_FREE_MIB=${2:-4096}; LIMIT_MB=${3:-4096}; MAXSEC=${4:-10800}; INTERVAL=${5:-30}
R=/Users/mhd84.ir/Desktop/github/indicator
S=$(cd "$(dirname "$0")" && pwd)
PAT='^/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python -u scripts/experiments/run_h3_campaign.py'
start=$(date +%s); last_rows=""
while :; do
  now=$(date -u +%H:%M:%SZ); el=$(( $(date +%s) - start ))
  pid=$(pgrep -f "$PAT" | head -n1)
  if [ -z "$pid" ]; then echo "$now +${el}s PROCESS GONE" | tee -a "$LOG"; exit 0; fi
  rss_mb=$(( $(ps -o rss= -p "$pid" | tr -d ' ') / 1024 ))
  rows=$(sqlite3 "$R/state/trials.db" "select count(*) from trials where trial_id like 'h3r2-%';" 2>/dev/null)
  running=$(sqlite3 "$R/state/trials.db" "select group_concat(trial_id) from trials where status='running';" 2>/dev/null)
  if [ -n "$rows" ] && [ "$rows" != "$last_rows" ]; then
    echo "$now NEW ROW count=$rows running=$running" >> "$LOG"; last_rows=$rows
    "$S/h3r2_gzip_audits.sh" 2>&1 | grep -v '^skip' | sed "s/^/$now gzip: /" >> "$LOG"
  fi
  free_mib=$(df -k "$R" | awk 'NR==2{print int($4/1024)}')
  swap=$(sysctl -n vm.swapusage | awk '{print $6}')
  echo "$now +${el}s rss=${rss_mb}MB rows=${rows} running=${running} free=${free_mib}MiB swap=${swap}" >> "$LOG"
  if [ "$free_mib" -lt "$MIN_FREE_MIB" ]; then echo "$now DISK LOW free=${free_mib}MiB < ${MIN_FREE_MIB}MiB running=$running rows=$rows" | tee -a "$LOG"; exit 5; fi
  if [ "$rss_mb" -gt "$LIMIT_MB" ]; then echo "$now ALERT rss ${rss_mb}MB > ${LIMIT_MB}MB running=$running" | tee -a "$LOG"; exit 2; fi
  if [ "$el" -ge "$MAXSEC" ]; then echo "$now CHECK-IN after ${el}s: rows=$rows running=$running free=${free_mib}MiB rss=${rss_mb}MB" | tee -a "$LOG"; exit 3; fi
  sleep "$INTERVAL"
done
