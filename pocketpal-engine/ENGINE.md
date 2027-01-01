# PocketPal engine (copied into Saathi Pal)

The files in `arm64-v8a/` are the AI engine **copied out of the PocketPal
1.25.1 APK** (`PocketPal 1.25.1.apk+`, split bundle — taken from
`split_config.arm64_v8a.apk`, `lib/arm64-v8a/`):

| File | What it is |
|---|---|
| `librnllama.so` (12.6 MB) | PocketPal's llama.cpp build (the `rn-llama` native core): full GGUF inference engine, statically linked with ggml CPU backends. Exports the standard llama.cpp C API (`llama_model_load_from_file`, `llama_decode`, samplers, `mtmd_*` vision, …). This is the baseline arm64-v8a build, so it runs on any arm64 phone. |
| `libc++_shared.so` (1.3 MB) | Standard Android NDK C++ runtime that `librnllama.so` needs. |

PocketPal also ships CPU-tuned variants (`_v8_2_dotprod_i8mm`, `_hexagon_opencl`, …);
we deliberately copy only the universal baseline build.

## How Saathi Pal uses it

- **APK**: CI copies `librnllama.so` into the APK twice — as
  `lib/arm64-v8a/libllama.so` (native lib dir, next to `libc++_shared.so`)
  and as `assets/chaquo/python/pocketpal/libllama.so`. At runtime
  `_find_libllama_dirs()` in `app.py` checks the `pocketpal/` folder
  **first** (after verifying the library loads and exports the core
  llama.cpp symbols), points `LLAMA_CPP_LIB_PATH` at it, and the bundled
  `llama-cpp-python` bindings drive PocketPal's engine in-process —
  PocketPal-style, no install step. If the PocketPal library cannot be
  used, loading falls back to the llama-cpp-python wheel library.
  Opt out with `ARGON_NO_POCKETPAL_ENGINE=1`.
- **PC zip**: both zips (`saathi-pal-pc.zip`, edition zip) now also carry
  this `pocketpal-engine/` folder. Note these are **Android arm64**
  libraries — on a PC they don't run; the PC zip's actual engine remains
  the bundled per-platform `llama-server` under `bin/` (or
  `backend/bin/`). The folder is included so the exact PocketPal engine
  travels with every package and can be inspected/reused on-device.

## Refresh from the native PocketPal build (task #52)

CI's `build-apk` job now runs **after** `build-pocketpal-native`
(`needs:`) and, before bundling, downloads the just-published
`saathi-pal-native.apk` from the `edition-latest` release and copies
its `lib/arm64-v8a/librnllama.so` + `libc++_shared.so` over the files
in `arm64-v8a/` above. So every Saathi Pal APK/zip ships the exact
engine library from the current native PocketPal build. The committed
copies in git (PocketPal 1.25.1 release builds) remain as fallback if
the download/extraction fails, and stay the source of truth for local
runs. Note the native APK is a **debug-variant** build
(`assembleProdDebug`), so its `librnllama.so` is compiled without
release optimizations — functionally identical (same llama.rn/llama.cpp
version, same exported C API) but slower than PocketPal's official
release build.

## Provenance / licensing

Extracted from PocketPal 1.25.1 for this personal sideload project at the
project owner's request. Underlying llama.cpp and rn-llama are MIT-licensed
open source. PocketPal trademark/branding belongs to its owner; this app
is not affiliated with PocketPal.
