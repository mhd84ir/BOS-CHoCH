#!/bin/zsh
# Reproduces outputs.txt from the calibration artifacts (docs/HYPOTHESIS_H3.md §12). Run from the repository root:
#   PY=.venv/bin/python DATA=data zsh docs/HYPOTHESIS_H3_calibration/run_analysis.sh > docs/HYPOTHESIS_H3_calibration/outputs.txt
set -u
PY=${PY:-.venv/bin/python}
DATA=${DATA:-data}
E=docs/HYPOTHESIS_H3_calibration
export PYTHONPATH=.
for run in rank_carry-burnin-2020H2-1x rank_carry-burnin-2020H2-2x rank_carry-burnin-2020H2-h3limits \
           rank_carry-burnin-2020H2-sigma03 rank_carry-burnin-2020H2-sigma08 \
           rank_carry_buffered-burnin-2020H2-1x rank_carry_buffered-burnin-2020H2-2x rank_carry_buffered-burnin-2020H2-h3limits \
           market_ew-burnin-2020H2-1x market_vol_targeted-burnin-2020H2-1x naive_carry-burnin-2020H2-1x btc_buy_hold-burnin-2020H2-1x; do
  extra=""
  case $run in rank_carry-*) ;; *) extra="--buffered";; esac   # H3a: a full book is exactly 6 per leg; everything else: at least 6
  echo "# PYTHONPATH=. .venv/bin/python $E/analyze_run.py artifacts/runs/e47-calibration-$run $extra"
  "$PY" "$E/analyze_run.py" "artifacts/runs/e47-calibration-$run" $extra
  echo
done
echo "# PYTHONPATH=. .venv/bin/python $E/capacity.py artifacts/runs/e47-calibration-rank_carry-burnin-2020H2-1x --data-dir data"
"$PY" "$E/capacity.py" artifacts/runs/e47-calibration-rank_carry-burnin-2020H2-1x --data-dir "$DATA"
echo
echo "# PYTHONPATH=. .venv/bin/python $E/power_dsr_h3.py"
"$PY" "$E/power_dsr_h3.py"
echo
echo "# PYTHONPATH=. .venv/bin/python $E/summary_table.py --registry state/trials.db"
"$PY" "$E/summary_table.py" --registry state/trials.db
echo
echo "# byte comparison of the pre-flight runs (config/risk/h3.yaml) with the h3_dev.yaml runs"
for s in rank_carry rank_carry_buffered; do
  for f in equity.csv fills.jsonl per_bar.csv funding.jsonl; do
    if cmp -s "artifacts/runs/e47-calibration-$s-burnin-2020H2-1x/$f" "artifacts/runs/e47-calibration-$s-burnin-2020H2-h3limits/$f"; then
      echo "$s $f identical"; else echo "$s $f DIFFER"; fi
  done
done
