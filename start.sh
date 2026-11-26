#!/usr/bin/env bash
# sketch2cad launcher for macOS and Linux:  bash start.sh
# First start: sets up a private Python environment (.venv) and installs the packages
# (takes a few minutes). Later starts open the app in your browser within seconds.
# Press Ctrl+C to stop the app.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/streamlit" ]; then
    echo "[sketch2cad] First start: setting up the Python environment."
    PY=""
    for cand in python3.12 python3 python; do
        if command -v "$cand" >/dev/null 2>&1 &&
           "$cand" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; then
            PY="$cand"; break
        fi
    done
    if [ -z "$PY" ]; then
        echo "[sketch2cad] Python 3.12 was not found. Install it (e.g. from https://www.python.org/downloads/"
        echo "or with your package manager) and run bash start.sh again."
        exit 1
    fi
    echo "[sketch2cad] Creating .venv with $PY ..."
    "$PY" -m venv .venv
    echo "[sketch2cad] Installing packages. This takes a few minutes the first time ..."
    .venv/bin/python -m pip install --upgrade pip --quiet
    .venv/bin/python -m pip install -r requirements.txt
    echo "[sketch2cad] Setup complete."
fi

echo "[sketch2cad] Starting... your browser will open in a moment. Press Ctrl+C to stop."
exec .venv/bin/streamlit run app.py --server.headless false
