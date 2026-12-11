#!/usr/bin/env bash
# Local dev launcher (Mac / Linux laptop). Pi deployment uses systemd instead.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d ".venv" ]; then
  echo "No .venv found. Run: python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

# Make sure Ollama is reachable
if ! curl -s --max-time 2 http://localhost:11434/api/version >/dev/null; then
  echo "Ollama is not running on localhost:11434."
  echo "Start it with: brew services start ollama  (Mac)  or  systemctl --user start ollama  (Linux)"
  exit 1
fi

export PYTHONPATH="$(pwd)"
exec .venv/bin/python -m app.main
