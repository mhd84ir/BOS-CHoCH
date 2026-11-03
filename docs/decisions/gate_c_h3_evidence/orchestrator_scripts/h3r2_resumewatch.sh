#!/bin/bash
# Read-only watcher for the PAUSED h3r2 campaign (pid 13112 under SIGSTOP). Exits: 0 process gone,
# 6 free disk at or above RESUME_MIB (resume with kill -CONT), 3 check-in after MAXSEC.
LOG=${1:?log}; RESUME_MIB=${2:-8192}; MAXSEC=${3:-10800}; INTERVAL=${4:-30}
R=/Users/mhd84.ir/Desktop/github/indicator
PAT='^/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python -u scripts/experiments/run_h3_campaign.py'
start=$(date +%s)
while :; do
  now=$(date -u +%H:%M:%SZ); el=$(( $(date +%s) - start ))
  pid=$(pgrep -f "$PAT" | head -n1)
  if [ -z "$pid" ]; then echo "$now +${el}s PROCESS GONE" | tee -a "$LOG"; exit 0; fi
  stat=$(ps -o stat= -p "$pid" | tr -d ' ')
  free_mib=$(df -k "$R" | awk 'NR==2{print int($4/1024)}')
  swap=$(sysctl -n vm.swapusage | awk '{print $6}')
  echo "$now +${el}s stat=$stat free=${free_mib}MiB swap=$swap" >> "$LOG"
  if [ "$free_mib" -ge "$RESUME_MIB" ]; then echo "$now SPACE FREED free=${free_mib}MiB >= ${RESUME_MIB}MiB stat=$stat" | tee -a "$LOG"; exit 6; fi
  if [ "$el" -ge "$MAXSEC" ]; then echo "$now CHECK-IN after ${el}s: stat=$stat free=${free_mib}MiB" | tee -a "$LOG"; exit 3; fi
  sleep "$INTERVAL"
done
