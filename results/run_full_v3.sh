#!/bin/sh
cd "$(dirname "$0")/.."
PY=${PY:-.venv/bin/python}
export OLLAMA_URL=${OLLAMA_URL:-http://localhost:11435}
$PY experiments.py --brains full+think+commit --scenarios dev test --seeds 0 1
$PY experiments.py --brains full+think --scenarios dev --seeds 0
