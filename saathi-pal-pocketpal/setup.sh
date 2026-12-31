#!/usr/bin/env bash
# Saathi Pal (PocketPal-style edition) — PC setup (Linux/macOS). Phone users: setup_phone.sh
#   bash setup.sh            # phone-sized model (0.5B) — works everywhere
#   bash setup.sh --ram 4096 # best model for 4 GB-class RAM
set -eu
cd "$(dirname "$0")/backend"
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 not found. Install Python 3.9+ first."; exit 1; }

RAM_ARG=""
if [ "${1:-}" = "--ram" ] && [ -n "${2:-}" ]; then RAM_ARG="--ram-mb $2"; fi

python3 download_models.py $RAM_ARG --list || true
python3 download_models.py $RAM_ARG

if [ -x "bin/linux/llama-server" ] || [ -x "bin/macos/llama-server" ]; then
  echo "found: bundled AI engine (bin/<platform>/llama-server) — no install needed"
elif python3 -c "import llama_cpp" >/dev/null 2>&1; then
  echo "found: llama_cpp (in-process engine ready)"
else
  echo "installing the in-process AI engine (llama-cpp-python)..."
  python3 -m pip install -q llama-cpp-python 2>/dev/null \
    || echo "note: llama-cpp-python install failed (it may need network + a C++ compiler/CMake). You can retry later inside the app: Models > Install AI engine — or put a llama-server binary in ./bin/<your-platform>/ (windows/linux/macos)."
fi

if command -v llama-server >/dev/null 2>&1 || [ -x "bin/linux/llama-server" ] || [ -x "bin/macos/llama-server" ]; then
  echo "llama-server ready (in PATH or bundled under bin/)" 
else
  echo "note: no llama-server binary in PATH (not needed when llama-cpp-python"
  echo "      installed above). Instant mode runs until an engine is present."
fi
echo "start with:  ../start.sh (or: python3 server.py)   ->  http://127.0.0.1:8080"
