#!/bin/zsh
# E-45 pre-flight runs (docs/HYPOTHESIS_H3.md §12.3's successor paragraph; freeze checklist item 4). Run from the
# repository root. Every run: the burn-in window 2020-08-01 → 2021-01-31T23:59:59.999Z (train only; no bar after
# 2021-01-31 is read), the 237-symbol union, warm-up 2,400 bars, execution config/execution/h3_research.yaml
# (10,000 USD), registered as hypothesis H3-dev / purpose preflight with a fixed trial id. Lanes 1 and 2 run the
# reference (config/risk/h3_dev.yaml, as E-47's §12.1 runs) and the pre-flight under the complete config/risk/h3.yaml
# for H3a and H3b; lane 3 repeats the H3a pre-flight with the exchange step sizes switched on (--exchange-step-sizes,
# off by default so that the reference reproduces E-47's final equity to the digit).
# Usage: PY=/path/to/python DATA=/path/to/data zsh docs/HYPOTHESIS_H3_calibration/run_preflight_e45.sh [lane]
set -u
PY=${PY:-.venv/bin/python}
DATA=${DATA:-data}
OUT=docs/HYPOTHESIS_H3_calibration/runs
mkdir -p "$OUT"
END=2021-01-31T23:59:59.999Z
COMMON=(--symbols-file config/universe_screen.json --start 2020-08-01 --end "$END" --warmup-bars 2400
        --execution-config config/execution/h3_research.yaml --data-dir "$DATA" --hypothesis-id H3-dev
        --purpose preflight)

run() {  # run <trial-suffix> <strategy> [extra args...]
  local id="e45-preflight-$1"; shift
  local strategy="$1"; shift
  if [[ -f "artifacts/runs/$id/metrics.json" ]]; then echo "skip $id (exists)"; return; fi
  echo "=== $id ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  /usr/bin/time -l "$PY" -m cts.backtest --strategy "$strategy" "${COMMON[@]}" --trial-id "$id" "$@" \
    > "$OUT/$id.log" 2> "$OUT/$id.time" || echo "FAILED $id"
  tail -n 3 "$OUT/$id.time"
}

lane=${1:-all}
if [[ $lane == 1 || $lane == all ]]; then
  run rank_carry-burnin-2020H2-h3dev rank_carry --risk-config config/risk/h3_dev.yaml
  run rank_carry-burnin-2020H2-h3 rank_carry --risk-config config/risk/h3.yaml
fi
if [[ $lane == 2 || $lane == all ]]; then
  run rank_carry_buffered-burnin-2020H2-h3dev rank_carry_buffered --risk-config config/risk/h3_dev.yaml
  run rank_carry_buffered-burnin-2020H2-h3 rank_carry_buffered --risk-config config/risk/h3.yaml
fi
if [[ $lane == 3 || $lane == all ]]; then
  run rank_carry-burnin-2020H2-h3-steps rank_carry --risk-config config/risk/h3.yaml --exchange-step-sizes
fi
echo "done lane $lane"
