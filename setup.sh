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

echo "installing the in-process AI engine (llama-cpp-python)..."
if python3 -c "import llama_cpp" >/dev/null 2>&1; then
  echo "found: llama_cpp (in-process engine ready)"
else
  python3 -m pip install -q llama-cpp-python 2>/dev/null \
    || echo "note: llama-cpp-python install failed (it may need network + a C++ compiler/CMake). You can retry later inside the app: Models > Install AI engine — or put a llama-server binary in ./bin/."
fi

if command -v llama-server >/dev/null 2>&1; then
  echo "llama-server found: $(command -v llama-server)"
else
  echo "note: no llama-server binary in PATH (not needed when llama-cpp-python"
  echo "      installed above). Instant mode runs until an engine is present."
fi
echo "start with:  python3 app.py   ->  http://127.0.0.1:8080"
