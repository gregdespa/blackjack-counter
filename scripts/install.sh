#!/usr/bin/env bash
# Prerequisite check + first build. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== Blackjack Vision Lab: environment =="
echo "OS:        $(uname -sm)"
if [[ "$(uname -s)" == "Darwin" ]]; then
  echo "macOS:     $(sw_vers -productVersion)   CPU: $(sysctl -n machdep.cpu.brand_string)   cores: $(sysctl -n hw.ncpu)   RAM: $(( $(sysctl -n hw.memsize) / 1073741824 )) GB"
  CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
  [[ -x "$CHROME" ]] && echo "Chrome:    $("$CHROME" --version)" || echo "Chrome:    not found in /Applications (needs >= 114 for the Side Panel API)"
else
  echo "cores:     $(nproc)   RAM: $(free -g | awk '/Mem:/{print $2}') GB"
fi
command -v docker >/dev/null || { echo "ERROR: docker not found. Install Docker Desktop (Apple Silicon build for M-series Macs)."; exit 1; }
echo "Docker:    $(docker --version)   arch: $(docker info --format '{{.Architecture}}' 2>/dev/null || echo 'daemon not running')"
docker compose version >/dev/null || { echo "ERROR: docker compose v2 required"; exit 1; }
[[ -f .env ]] || { cp .env.example .env; echo "created .env"; }
mkdir -p extension/dist
docker compose build
echo "Done. Next: make start   then load $(pwd)/extension/dist in chrome://extensions"
echo "WebGPU: open chrome://gpu in Chrome and look for 'WebGPU: Hardware accelerated' (not used by the current build)."
