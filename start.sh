#!/usr/bin/env sh
# Serves the API and the built interface on http://127.0.0.1:8000
cd "$(dirname "$0")/backend"
[ -x .venv/bin/python ] || { echo "Run ./setup.sh first."; exit 1; }
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
