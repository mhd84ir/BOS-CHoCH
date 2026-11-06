#!/bin/zsh
# E-55 burn-in calibration runs of family H5 (docs/HYPOTHESIS_H5.md §12.1; the analogue of
# docs/HYPOTHESIS_H4_calibration/run_calibration.sh). Run from the checkout whose code runs (CODE, a clean detached
# checkout of the branch), with the artifacts, the registry and the logs directed into the E-55 worktree.
# Every run: the §12 calibration window 2020-07-01 → 2020-12-31T23:59:59.999Z ("2020H2": train only; **no bar after
# 2021-01-31 is read** — the draft lock stops a validation read, the window end here stops a train-only read of
# 2021–2024), the 237-symbol union of config/universe_screen.json, warm-up 2,400 bars, execution
# config/execution/h5_research.yaml (100,000 USD), risk config/risk/h5.yaml for every run, the exchange step sizes off (as
# every burn-in run of H3 and H4; the campaign runner turns them on for a decision-window campaign from §8.1
# execution_flags), registered as hypothesis H5-dev / purpose calibration with a fixed trial id, sequentially (two runs
# on a fresh registry race at bootstrap). The shared data store is read, never written.
# Usage: CODE=<checkout> PY=<python> DATA=<data> ARTIFACTS=<abs> REGISTRY=<abs> OUT=<abs> zsh run_calibration.sh
set -u
CODE=${CODE:-.}
PY=${PY:-/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python}
DATA=${DATA:-/Users/mhd84.ir/Desktop/github/indicator/data}
PREFIX=${PREFIX:-e55-calibration}
OUT=${OUT:-docs/HYPOTHESIS_H5_calibration/runs}
ARTIFACTS=${ARTIFACTS:-artifacts}
REGISTRY=${REGISTRY:-state/trials.db}
CONFIGS=${CONFIGS:-docs/HYPOTHESIS_H5_calibration/configs}
mkdir -p "$OUT"
export PYTHONPATH=$CODE
cd "$CODE" || exit 1
END=2020-12-31T23:59:59.999Z
COMMON=(--symbols-file config/universe_screen.json --start 2020-07-01 --end "$END" --warmup-bars 2400
        --execution-config config/execution/h5_research.yaml --risk-config config/risk/h5.yaml --data-dir "$DATA"
        --hypothesis-id H5-dev --purpose calibration --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY")

run() {  # run <trial-suffix> <strategy-or-yaml> [extra args...]
  local id="$PREFIX-$1"; shift
  local strategy="$1"; shift
  if [[ -f "$ARTIFACTS/runs/$id/metrics.json" ]]; then echo "skip $id (exists)"; return; fi
  echo "=== $id ($(date -u +%Y-%m-%dT%H:%M:%SZ)) code=$CODE"
  /usr/bin/time -l "$PY" -m cts.backtest --strategy "$strategy" "${COMMON[@]}" --trial-id "$id" "$@" \
    > "$OUT/$id.log" 2> "$OUT/$id.time" || echo "FAILED $id"
  grep -E "real|maximum resident" "$OUT/$id.time"
}

run tsm_vol_scaled-burnin-2020H2-1x tsm_vol_scaled
run tsm_vol_scaled-burnin-2020H2-2x tsm_vol_scaled --costs 2.0
run tsm_vol_scaled-burnin-2020H2-sigma03 "$CONFIGS/tsm_vol_scaled_sigma03.yaml"
run tsm_vol_scaled-burnin-2020H2-sigma08 "$CONFIGS/tsm_vol_scaled_sigma08.yaml"
run tsm_vol_scaled_banded-burnin-2020H2-1x tsm_vol_scaled_banded
run tsm_vol_scaled_banded-burnin-2020H2-2x tsm_vol_scaled_banded --costs 2.0
run naive_tsm-burnin-2020H2-1x naive_tsm
run market_vol_targeted-burnin-2020H2-1x market_vol_targeted
run btc_buy_hold-burnin-2020H2-1x btc_buy_hold
echo "done"
