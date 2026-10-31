#!/bin/zsh
# E-49: the byte-identity reproduction set, run from a given checkout (CODE) with the artifacts, the registry and the
# logs directed elsewhere (the E-49 worktree). Every run is train-only under hypothesis H3-dev and goes through the
# registry; nothing reads the validation split. The same script runs the reference (CODE = a clean checkout of main)
# and the candidate (CODE = the E-49 branch) under different trial prefixes, and e49_compare.py diffs the files.
#   CODE=/path/to/checkout PREFIX=e49-main ARTIFACTS=/abs/artifacts/ref_main REGISTRY=/abs/state/trials.db \
#     OUT=/abs/logs zsh docs/HYPOTHESIS_H3_calibration/e49_runs.sh <btc|rc|rcb|dry|campaign|longest>
#   btc      one single-symbol harness run: bos_choch/leg_following on BTCUSDT, 2021-02-01 → 2021-04-01 (train)
#   rc, rcb  the two primary burn-in configurations (rank_carry, rank_carry_buffered; 1×, config/risk/h3_dev.yaml,
#            2020-08-01 → 2021-01-31T23:59:59.999Z, warm-up 2,400, the 237 symbols of config/universe_screen.json)
#   dry      the E-46 campaign runner on the §8.1 burn-in window with --dry-run
#   campaign the E-46 campaign runner on the §8.1 burn-in window (2020-02-01 → 2021-01-31, `--window burn_in`) with
#            --spend-after-early-kill (development only; 13 trials)
#   campaign12  the same runner on the §12 calibration window E-46 recorded in campaign_e46.txt (--start 2020-08-01
#            --end 2021-01-31T23:59:59.999Z --warmup-bars 2400; no adoption, so its 13 trials are all new)
#   longest  the largest train-only set run the splits allow: 237 symbols, 2020-02-01 → 2024-01-31T23:59:59.999Z,
#            warm-up 8,760, config/risk/h3.yaml (the footprint measurement; rank_carry 1×)
set -u
CODE=${CODE:?the checkout whose code runs}
PY=${PY:-/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python}
DATA=${DATA:-/Users/mhd84.ir/Desktop/github/indicator/data}
PREFIX=${PREFIX:?trial prefix}
ARTIFACTS=${ARTIFACTS:?artifacts dir}
REGISTRY=${REGISTRY:?trial registry}
OUT=${OUT:?log dir}
mkdir -p "$OUT"
export PYTHONPATH=$CODE
cd "$CODE" || exit 1
BURNIN_END=2021-01-31T23:59:59.999Z
BURNIN=(--symbols-file config/universe_screen.json --start 2020-08-01 --end "$BURNIN_END" --warmup-bars 2400
        --execution-config config/execution/h3_research.yaml --data-dir "$DATA" --hypothesis-id H3-dev
        --purpose calibration --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY" --risk-config config/risk/h3_dev.yaml)
LONGEST=(--symbols-file config/universe_screen.json --start 2020-02-01 --end 2024-01-31T23:59:59.999Z
         --warmup-bars 8760 --execution-config config/execution/h3_research.yaml --data-dir "$DATA"
         --hypothesis-id H3-dev --purpose integration --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY"
         --risk-config config/risk/h3.yaml --exchange-step-sizes)

run() {  # run <trial-suffix> <cts.backtest args...>
  local id="$PREFIX-$1"; shift
  if [[ -f "$ARTIFACTS/runs/$id/metrics.json" ]]; then echo "skip $id (exists)"; return; fi
  echo "=== $id ($(date -u +%Y-%m-%dT%H:%M:%SZ)) code=$CODE"
  /usr/bin/time -l "$PY" -m cts.backtest "$@" --trial-id "$id" > "$OUT/$id.log" 2> "$OUT/$id.time" || echo "FAILED $id"
  grep -E "real|maximum resident|peak memory" "$OUT/$id.time"
}

case ${1:-all} in
  btc) run btc-bos_choch-2021Q1 --strategy bos_choch --variant leg_following --symbol BTCUSDT --start 2021-02-01 \
         --end 2021-04-01 --hypothesis-id H3-dev --purpose integration --data-dir "$DATA" \
         --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY" ;;
  rc) run rank_carry-burnin-1x --strategy rank_carry "${BURNIN[@]}" ;;
  rcb) run rank_carry_buffered-burnin-1x --strategy rank_carry_buffered "${BURNIN[@]}" ;;
  longest) run rank_carry-train-2020-2024 --strategy rank_carry "${LONGEST[@]}" ;;
  dry) "$PY" scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H3-dev \
         --risk-config config/risk/h3_dev.yaml --data-dir "$DATA" --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY" \
         --trial-prefix e49-campaign --no-baseline-cost-reruns --dry-run > "$OUT/$PREFIX-campaign-dry.log" 2>&1
       echo "dry-run exit $?" ;;
  campaign) /usr/bin/time -l "$PY" scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H3-dev \
         --risk-config config/risk/h3_dev.yaml --data-dir "$DATA" --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY" \
         --trial-prefix "$PREFIX-campaign" --no-baseline-cost-reruns --spend-after-early-kill \
         --out-dir "$ARTIFACTS/experiments_h3_$PREFIX" > "$OUT/$PREFIX-campaign.log" 2> "$OUT/$PREFIX-campaign.time"
       echo "campaign exit $?"; grep -E "real|maximum resident|peak memory" "$OUT/$PREFIX-campaign.time" ;;
  campaign12) /usr/bin/time -l "$PY" scripts/experiments/run_h3_campaign.py --start 2020-08-01 \
         --end 2021-01-31T23:59:59.999Z --warmup-bars 2400 --hypothesis-id H3-dev --risk-config config/risk/h3_dev.yaml \
         --data-dir "$DATA" --artifacts-dir "$ARTIFACTS" --registry "$REGISTRY" --trial-prefix "$PREFIX-campaign12" \
         --no-baseline-cost-reruns --spend-after-early-kill --out-dir "$ARTIFACTS/experiments_h3_$PREFIX-12" \
         > "$OUT/$PREFIX-campaign12.log" 2> "$OUT/$PREFIX-campaign12.time"
       echo "campaign12 exit $?"; grep -E "real|maximum resident|peak memory" "$OUT/$PREFIX-campaign12.time" ;;
  *) echo "unknown step $1"; exit 2 ;;
esac
