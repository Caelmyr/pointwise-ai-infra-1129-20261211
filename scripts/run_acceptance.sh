#!/usr/bin/env bash
# Reproduce the ReelBench calibration delivery task with the real CLI/HTTP.
# Runs the standard-library unittest suite (including targeted regression
# tests) and the end-to-end CLI+HTTP acceptance driver.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/src"
export PYTHONDONTWRITEBYTECODE=1
mkdir -p task-runs

{
  echo "=================================================================="
  echo " ReelBench targeted unittest suite ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  echo " command: PYTHONPATH=src python3 -m unittest discover -s tests -v"
  echo "=================================================================="
  python3 -m unittest discover -s tests -v

  echo
  echo "=================================================================="
  echo " ReelBench real CLI + HTTP acceptance rerun"
  echo " command: PYTHONPATH=src python3 scripts/acceptance.py"
  echo "=================================================================="
  python3 scripts/acceptance.py
} 2>&1 | tee task-runs/run.log
