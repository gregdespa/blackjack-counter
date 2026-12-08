#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up --build -d
for i in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${BJLAB_PORT:-8000}/health" >/dev/null 2>&1; then echo "backend healthy"; break; fi; sleep 2
done
echo "Extension folder: $(pwd)/extension/dist"
[[ "$(uname -s)" == "Darwin" ]] && open "chrome://extensions" 2>/dev/null || true
