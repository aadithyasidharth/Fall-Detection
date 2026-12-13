#!/bin/bash
# Whole pipeline on SIMULATED data: simulate -> features -> train -> export -> run firmware detector.
# With real data: put recordings in data/raw/ and skip steps 1 and 2.
set -e
cd "$(dirname "$0")/.."
export PYTHONPATH=tools

python3 tools/simulate_data.py --out data/raw --seed 1
python3 tools/simulate_data.py --out data/test_raw --seed 99 --scale 0.5
python3 tools/build_features.py --raw data/raw --out data/features.csv
python3 tools/train_fall_model.py --csv data/features.csv --header firmware/Core/Inc/fall_model.h --results results
make -s -C host test_pipeline
make -s -C host check-hal
./host/test_pipeline data/test_raw/*.csv | python3 tools/summarize_host_test.py
