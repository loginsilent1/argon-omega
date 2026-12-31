#!/usr/bin/env bash
# Argon Lite Chat — phone setup (Android/Termux).
# Run inside Termux:   bash setup_phone.sh
# It installs Python, downloads the 0.5B phone model (~400 MB), checks for
# llama-server, and prints the run command. It never builds anything heavy.
set -u
cd "$(dirname "$0")"

echo "== Argon Lite Chat — phone setup =="

if [ -d /data/data/com.termux ] || [ -n "${TERMUX_VERSION:-}" ]; then
  echo "Termux detected."
  if ! command -v python3 >/dev/null 2>&1; then
    echo "installing python..."
    pkg install -y python
  fi
else
  echo "note: Termux not detected — continuing (this script also works on Linux/macOS)."
  command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 not found. Install Python 3 first."; exit 1; }
fi

python3 - <<'PY'
import sys
sys.path.insert(0, ".")
try:
    from models_catalog import detect_ram_mb, recommend
    ram = detect_ram_mb()
    rec = recommend(ram)
    print(f"device RAM: {int(ram)} MB" if ram else "device RAM: undetected (assuming 1 GB phone)")
    print(f"recommended model: {rec['id']} ({rec['file']}, ~{rec['size_mb']} MB)")
    with open(".recommended_model", "w") as fh:
        fh.write(rec["file"])
except Exception as exc:
    print(f"RAM detection skipped ({exc}); defaulting to the phone model.")
PY
MODEL_FILE="$(cat .recommended_model 2>/dev/null || echo qwen2.5-0.5b-instruct-q4_k_m.gguf)"
rm -f .recommended_model

echo "downloading model ($MODEL_FILE) if needed..."
python3 download_models.py --model "$MODEL_FILE"

echo "installing the PocketPal-style in-process engine (llama-cpp-python)..."
echo "PocketPal runs llama.cpp natively inside the app; llama-cpp-python is that same native library for Python — no separate llama-server process needed."
if python3 -c "import llama_cpp" >/dev/null 2>&1; then
  echo "found: llama_cpp (in-process engine ready)"
else
  if [ -d /data/data/com.termux ] || [ -n "${TERMUX_VERSION:-}" ]; then
    pkg install -y clang cmake git >/dev/null 2>&1 || true
  fi
  python3 -m pip install -q llama-cpp-python 2>/dev/null \
    || echo "note: llama-cpp-python install failed (it compiles llama.cpp from source — needs time/RAM). Saathi Pal will fall back to the llama-server binary below, or instant mode."
fi

echo "checking llama-server..."
if command -v llama-server >/dev/null 2>&1; then
  echo "found: $(command -v llama-server)"
elif [ -x ./bin/llama-server ]; then
  echo "found: ./bin/llama-server"
else
  echo "llama-server NOT found yet. On Termux try one of:"
  echo "  pkg install llama-cpp"
  echo "if that fails, build it once (takes a while, needs ~2 GB free disk):"
  echo "  pkg install -y git cmake clang"
  echo "  git clone https://github.com/ggml-org/llama.cpp && cd llama.cpp"
  echo "  cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 --target llama-server"
  echo "  ln -s \$PWD/build/bin/llama-server ~/llama-server"
  echo "Until then the chatbot still answers greetings/math/facts instantly."
fi

echo
echo "DONE. Start the chatbot:"
echo "  python3 app.py"
echo "then open http://127.0.0.1:8080  (same phone) or http://<phone-ip>:8080 (same Wi-Fi)"
