#!/bin/zsh
# E-52a burn-in calibration runs of family H4 (docs/HYPOTHESIS_H4.md §12.1; the analogue of
# docs/HYPOTHESIS_H3_calibration/run_calibration.sh). Run from the checkout whose code runs (CODE, a clean detached
# checkout of the branch), with the artifacts, the registry and the logs directed into the E-52a worktree.
# Every run: the §12 calibration window 2020-08-01 → 2021-01-31T23:59:59.999Z (train only; **no bar after 2021-01-31
# is read** — the draft lock stops a validation read, the window end here stops a train-only read of 2021–2024),
# the 237-symbol union of config/universe_screen.json, warm-up 2,400 bars, execution config/execution/h3_research.yaml
# (10,000 USD), risk **config/risk/h3.yaml for every run** (H4 carries H3's frozen envelope; H3's h3_dev.yaml stage
# does not recur), the exchange step sizes off (as H3's §12 references; the campaign runner turns them on for a
# decision-window campaign from §8.1 execution_flags), registered as hypothesis H4-dev / purpose calibration with a
# fixed trial id. The shared data store is read, never written.
# Usage: CODE=<checkout> PY=<python> DATA=<data> ARTIFACTS=<abs> REGISTRY=<abs> OUT=<abs> zsh run_calibration.sh [lane]
set -u
CODE=${CODE:-.}
PY=${PY:-/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python}
DATA=${DATA:-/Users/mhd84.ir/Desktop/github/indicator/data}
PREFIX=${PREFIX:-e52-calibration}
OUT=${OUT:-docs/HYPOTHESIS_H4_calibration/runs}
ARTIFACTS=${ARTIFACTS:-artifacts}
REGISTRY=${REGISTRY:-state/trials.db}
CONFIGS=${CONFIGS:-docs/HYPOTHESIS_H4_calibration/configs}
mkdir -p "$OUT"
export PYTHONPATH=$CODE
cd "$CODE" || exit 1
END=2021-01-31T23:59:59.999Z
COMMON=(--symbols-file config/universe_screen.json --start 2020-08-01 --end "$END" --warmup-bars 2400
        --execution-config config/execution/h3_research.yaml --risk-config config/risk/h3.yaml --data-dir "$DATA"
        --hypothesis-id H4-dev --purpose calibration --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY")

run() {  # run <trial-suffix> <strategy-or-yaml> [extra args...]
  local id="$PREFIX-$1"; shift
  local strategy="$1"; shift
  if [[ -f "$ARTIFACTS/runs/$id/metrics.json" ]]; then echo "skip $id (exists)"; return; fi
  echo "=== $id ($(date -u +%Y-%m-%dT%H:%M:%SZ)) code=$CODE"
  /usr/bin/time -l "$PY" -m cts.backtest --strategy "$strategy" "${COMMON[@]}" --trial-id "$id" "$@" \
    > "$OUT/$id.log" 2> "$OUT/$id.time" || echo "FAILED $id"
  grep -E "real|maximum resident" "$OUT/$id.time"
}

lane=${1:-all}
if [[ $lane == 1 || $lane == all ]]; then
  run rank_momentum-burnin-2020H2-1x rank_momentum
  run rank_momentum-burnin-2020H2-2x rank_momentum --costs 2.0
  run rank_momentum-burnin-2020H2-sigma03 "$CONFIGS/rank_momentum_sigma03.yaml"
  run rank_momentum-burnin-2020H2-sigma08 "$CONFIGS/rank_momentum_sigma08.yaml"
  run naive_momentum-burnin-2020H2-1x naive_momentum
  run market_ew-burnin-2020H2-1x market_ew
fi
if [[ $lane == 2 || $lane == all ]]; then
  run rank_momentum_buffered-burnin-2020H2-1x rank_momentum_buffered
  run rank_momentum_buffered-burnin-2020H2-2x rank_momentum_buffered --costs 2.0
  run market_vol_targeted-burnin-2020H2-1x market_vol_targeted
  run naive_carry-burnin-2020H2-1x naive_carry
  run btc_buy_hold-burnin-2020H2-1x btc_buy_hold
fi
echo "done lane $lane"
