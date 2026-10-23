#!/bin/zsh
# E-47 burn-in calibration runs (docs/HYPOTHESIS_H3.md §12). Run from the repository root.
# Every run: burn-in window 2020-08-01 → 2021-01-31T23:59:59.999Z (train only; no bar after 2021-01-31 is read),
# 237-symbol union, warm-up 2,400 bars, execution config/execution/h3_research.yaml (10,000 USD), risk
# config/risk/h3_dev.yaml unless stated, registered as hypothesis H3-dev / purpose calibration with a fixed trial id.
# Usage: PY=/path/to/python DATA=/path/to/data zsh docs/HYPOTHESIS_H3_calibration/run_calibration.sh [lane]
set -u
PY=${PY:-.venv/bin/python}
DATA=${DATA:-data}
OUT=docs/HYPOTHESIS_H3_calibration/runs
mkdir -p "$OUT"
END=2021-01-31T23:59:59.999Z
COMMON=(--symbols-file config/universe_screen.json --start 2020-08-01 --end "$END" --warmup-bars 2400
        --execution-config config/execution/h3_research.yaml --data-dir "$DATA" --hypothesis-id H3-dev
        --purpose calibration)

run() {  # run <trial-suffix> <strategy-or-yaml> [extra args...]
  local id="e47-calibration-$1"; shift
  local strategy="$1"; shift
  if [[ -f "artifacts/runs/$id/metrics.json" ]]; then echo "skip $id (exists)"; return; fi
  echo "=== $id ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  /usr/bin/time -l "$PY" -m cts.backtest --strategy "$strategy" "${COMMON[@]}" --trial-id "$id" "$@" \
    > "$OUT/$id.log" 2> "$OUT/$id.time" || echo "FAILED $id"
  tail -n 3 "$OUT/$id.time"
}

lane=${1:-all}
if [[ $lane == 1 || $lane == all ]]; then
  run rank_carry-burnin-2020H2-1x rank_carry --risk-config config/risk/h3_dev.yaml
  run rank_carry-burnin-2020H2-2x rank_carry --risk-config config/risk/h3_dev.yaml --costs 2.0
  run rank_carry-burnin-2020H2-sigma03 docs/HYPOTHESIS_H3_calibration/configs/rank_carry_sigma03.yaml --risk-config config/risk/h3_dev.yaml
  run rank_carry-burnin-2020H2-sigma08 docs/HYPOTHESIS_H3_calibration/configs/rank_carry_sigma08.yaml --risk-config config/risk/h3_dev.yaml
  run market_ew-burnin-2020H2-1x market_ew --risk-config config/risk/h3_dev.yaml
fi
if [[ $lane == 2 || $lane == all ]]; then
  run rank_carry_buffered-burnin-2020H2-1x rank_carry_buffered --risk-config config/risk/h3_dev.yaml
  run rank_carry_buffered-burnin-2020H2-2x rank_carry_buffered --risk-config config/risk/h3_dev.yaml --costs 2.0
  run naive_carry-burnin-2020H2-1x naive_carry --risk-config config/risk/h3_dev.yaml
  run market_vol_targeted-burnin-2020H2-1x market_vol_targeted --risk-config config/risk/h3_dev.yaml
  run btc_buy_hold-burnin-2020H2-1x btc_buy_hold --risk-config config/risk/h3_dev.yaml
fi
if [[ $lane == 3 ]]; then  # after config/risk/h3.yaml exists (the pre-flight under the draft envelope, §7.6)
  run rank_carry-burnin-2020H2-h3limits rank_carry --risk-config config/risk/h3.yaml
  run rank_carry_buffered-burnin-2020H2-h3limits rank_carry_buffered --risk-config config/risk/h3.yaml
fi
echo "done lane $lane"
