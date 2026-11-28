#!/usr/bin/env sh
# One-time setup for macOS and Linux.
set -e
cd "$(dirname "$0")"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is required."; exit 1; }
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
[ -f backend/.env ] || cp backend/.env.example backend/.env
(cd frontend && npm ci && npm run build)
echo
echo "Setup complete. Add one or more AI keys to backend/.env, then run ./start.sh"
