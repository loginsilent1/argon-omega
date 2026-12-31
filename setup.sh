#!/usr/bin/env bash
# Argon Lite Chat — PC setup (Linux/macOS). Phone users: setup_phone.sh
#   bash setup.sh            # phone-sized model (0.5B) — works everywhere
#   bash setup.sh --ram 4096 # best model for 4 GB-class RAM
set -eu
cd "$(dirname "$0")"
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 not found. Install Python 3.9+ first."; exit 1; }

RAM_ARG=""
if [ "${1:-}" = "--ram" ] && [ -n "${2:-}" ]; then RAM_ARG="--ram-mb $2"; fi

python3 download_models.py $RAM_ARG --list || true
python3 download_models.py $RAM_ARG

if command -v llama-server >/dev/null 2>&1; then
  echo "llama-server found: $(command -v llama-server)"
else
  echo "note: llama-server not in PATH. Install llama.cpp (see README.md) and put"
  echo "      the 'llama-server' binary in PATH or in ./bin/ — the chatbot runs in"
  echo "      instant mode (greetings/math/facts) until then."
fi
echo "start with:  python3 app.py   ->  http://127.0.0.1:8080"
