#!/bin/zsh
# E-55 burn-in campaign of family H5 (docs/HYPOTHESIS_H5.md §12.2): the family-aware runner on the §8.1 burn-in window,
# train-only, H5-dev, from a clean detached checkout (CODE) with the artifacts and the registry directed into the E-55
# worktree. --spend-after-early-kill --grid always --inverted always are development settings, refused on a window that
# reads the validation split: every stage of §9 runs although a variant may be killed on the burn-in; the 36 grid points
# are §9's burn-in grid (E6 kill only). The exchange step sizes are off on the burn-in (the document's rule).
# Usage: CODE=<checkout> PY=<python> DATA=<data> ARTIFACTS=<abs> REGISTRY=<abs> LOGS=<abs> zsh run_campaign.sh
set -u
CODE=${CODE:-.}
PY=${PY:-/Users/mhd84.ir/Desktop/github/indicator/.venv/bin/python}
DATA=${DATA:-/Users/mhd84.ir/Desktop/github/indicator/data}
ARTIFACTS=${ARTIFACTS:-artifacts}
REGISTRY=${REGISTRY:-state/trials.db}
LOGS=${LOGS:-artifacts/logs}
mkdir -p "$LOGS"
export PYTHONPATH=$CODE
cd "$CODE" || exit 1
echo "=== campaign ($(date -u +%Y-%m-%dT%H:%M:%SZ)) code=$CODE"
/usr/bin/time -l "$PY" scripts/experiments/run_h3_campaign.py --window burn_in --hypothesis-id H5-dev \
  --trial-prefix e55-campaign --data-dir "$DATA" --registry "$REGISTRY" --artifacts-dir "$ARTIFACTS" \
  --risk-config config/risk/h5.yaml --execution-config config/execution/h5_research.yaml \
  --spend-after-early-kill --grid always --inverted always \
  > "$LOGS/e55-campaign.stdout" 2> "$LOGS/e55-campaign.time"
echo "campaign exit $?"
