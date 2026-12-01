#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[SETUP] Creating isolated .venv..."
  python3 -m venv .venv
fi

PY=".venv/bin/python"
if ! "$PY" -c "import PyQt6.QtCore, PyQt6.QtWebEngineWidgets, psutil, PIL, requests, rich" >/dev/null 2>&1; then
  echo "[SETUP] Installing KeevGO dependencies..."
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r requirements.txt
fi

exec "$PY" gui_pyqt/app.py
