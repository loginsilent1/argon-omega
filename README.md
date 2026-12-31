# Saathi Pal — offline AI chatbot

A **100% offline local-AI chatbot** — one job, done fast. It runs on a
**1 GB RAM phone** (Android/Termux) and on any PC, from the same code, with
**zero pip dependencies** (Python standard library only).

> **Saathi Pal** (साथी) means *friend/companion* in Nepali — the app formerly
> called Argon Lite, renamed to its own unique name, now **Saathi Pal**
> (your pal). Internal env vars (`ARGON_*`) kept their names.

> This branch (`arena/408de1bf-argon-omega`) is the lite rewrite. The full
> Argon-Omega studio (IDE, image/video, security lab…) is untouched on
> `master` if you ever want it back.

## PocketPal-style edition (separate folder)

[`saathi-pal-pocketpal/`](saathi-pal-pocketpal/) is a copy of the whole
app — frontend and backend — split into `frontend/` (HTML/CSS/JS) and
`backend/` (Python server), rebranded with a crimson Saathi theme.
The root app above is unchanged; run the edition with
`saathi-pal-pocketpal/start.sh` (or `start.bat`).

Engine problems? Open **Models → Diagnose engine** — it runs live probes (bundled binary, in-process import, server log) and shows the exact error. **Restart engine** retries the load.

Ready-built downloads (rebuilt automatically on every push):
[PocketPal-style edition APK](https://github.com/loginsilent1/argon-omega/releases/download/edition-latest/saathi-pal-pocketpal.apk) · [PocketPal-style edition PC zip](https://github.com/loginsilent1/argon-omega/releases/download/edition-latest/saathi-pal-pocketpal-pc.zip) · [Native PocketPal APK (real PocketPal build)](https://github.com/loginsilent1/argon-omega/releases/download/edition-latest/saathi-pal-native.apk)
(same app id + signing key as the original APK, so it installs as an update).

## Quick start

### Phone (Android / Termux) — 1 GB RAM friendly
1. Install **Termux** (F-Droid/GitHub build), open it, then:
   ```bash
   pkg install -y git python
   git clone https://github.com/loginsilent1/argon-omega.git
   cd argon-omega && git checkout arena/408de1bf-argon-omega
   bash setup_phone.sh        # detects RAM, downloads the ~400 MB phone model
   ```
2. Run `python3 app.py`, open <http://127.0.0.1:8080> in the phone browser
   (or `http://<phone-ip>:8080` from a PC on the same Wi-Fi).
   The AI runs **PocketPal-style on the phone**: the same native
   **llama.cpp** library PocketPal embeds in its app, loaded **in-process**
   via `llama-cpp-python` (installed by `setup_phone.sh`) — the model
   loads into the app's own process, no separate server binary. If that
   isn't available, Saathi Pal automatically falls back to the
   `llama-server` binary (same engine as a subprocess), then instant
   mode. Settings shows the active **AI engine**; force the server-binary
   path with `ARGON_ENGINE=server`.

### PC (Windows / Linux / macOS)
```powershell
setup.bat                  # Windows      (or: bash setup.sh)
python3 download_models.py --list
python3 app.py             # http://127.0.0.1:8080
```

### Android APK (phone app)

`android/` contains a small Kotlin shell app that embeds this same
Python app via Chaquopy: it starts the Saathi Pal server inside the APK
(on `127.0.0.1:18080`, chats/models in the app's private storage) and
shows it full-screen in a WebView. GitHub Actions builds it on every
push to this branch (`.github/workflows/build-apk.yml`) — download
`saathi-pal.apk` from the rolling `android-latest` release (on the phone,
download the **.apk**, not the PC zip), or build locally with
`cd android && gradle assembleDebug` (needs JDK 17 + Android SDK 34).

Every APK is signed with the stable key in `android/signing/`, so new
builds install **over** the old app like a normal update. (Builds from
before 2026-12-31 were signed with one-off CI debug keys — if Android
says it can't install an update, uninstall Saathi Pal once, install the
fresh APK, and updates will work in place from then on.)

The APK **bundles the llama.cpp engine** (`llama-cpp-python` via
Chaquopy's pip block, Python 3.13 — see `android/app/build.gradle`), so
downloaded GGUF models run **in-process on the phone**, PocketPal-style,
with no separate server binary. If the engine ever fails to load, the
app falls back to **instant mode** (greetings, math, facts, memory,
pals, chat history — the full UI). The Termux setup above remains the
lightweight alternative.

## Model download setup

| Choice | Model | Download | Device RAM | Notes |
|---|---|---|---|---|
| `--phone` *(default)* | Qwen2.5 0.5B Q4_K_M | ~400 MB | **1 GB** | recommended starting point |
| `--model phone-plus` | Qwen2.5 1.5B Q4_K_M | ~1.0 GB | 2 GB | smarter replies |
| `--model gemma-1b` | Gemma 3 1B Q4_K_M | ~0.8 GB | 2 GB | strong English |
| `--model pc` / `--ram-mb 4096` | Qwen2.5 3B Q4_K_M | ~1.9 GB | 4 GB | PC |
| `--model lfm25-350m` | LFM2.5 350M Q4_K_M | ~220 MB | **1 GB** | Liquid AI tiny hybrid; fastest here, great for extraction/structured replies |
| `--model qwen35-08b` | Qwen3.5 0.8B Q4_K_M | ~580 MB | 2 GB | newest small Qwen; smarter than the 0.5B |
| `--model lfm25-vl-450m` | LFM2.5-VL 450M Q4_K_M | ~230 MB | **1 GB** | vision-language tiny model — photo chat works out of the box (mmproj projector included in the download) |

**No engine install:** the PC zip bundles a ready llama.cpp engine for
Windows/Linux/macOS (`bin/<platform>/llama-server`, found automatically)
and the Android APK bundles the engine in-process — unzip/open and chat,
PocketPal-style. (`pip install llama-cpp-python` remains only as a manual
fallback for Termux/source setups.)

The full in-app catalog (24 models) mirrors PocketPal 1.25.1's own picks —
Qwen3.5, Gemma 4, LiquidAI LFM2.5/LFM3-VL, SmolVLM, Ternary Bonsai, Phi-4-mini,
Ministral, Granite, Tiny Aya and more — including **vision (VL) models** whose
download also fetches the mmproj projector, so photo chat works immediately.
Any other GGUF repo can be browsed and downloaded too: Models → ＋ FAB →
**Browse Hugging Face** (search → pick a file → Download), all on-device.

In the app: **🧠 Models** (opened from Settings) detects your RAM and marks
the best fit ("✓ recommended for this device"; larger models are labelled
"for higher-RAM devices"), downloads with one tap, and can also **upload
your own `.gguf`** file — uploaded models appear in the list ready to use.
The pill at the top-right shows the current model, or **Choose model** when
none is downloaded; tapping it opens the Models section.

```bash
python3 download_models.py                 # phone model (auto-resumes)
python3 download_models.py --ram-mb 2048   # best fit for 2 GB
python3 download_models.py --list          # catalog + installed state
python3 download_models.py --mirror https://hf-mirror.com   # if huggingface.co is blocked
```
You can also download/select models from the in-app **🧠 Models** panel.
Downloads go to `models/` (git-ignored), resume via `.part` files, and are
renamed atomically — an interrupted download never corrupts the model file.

You also need the **AI engine** (llama.cpp). Preferred, PocketPal-style: the
**`llama-cpp-python`** package runs the engine in-process — the setup
scripts install it (`pip install llama-cpp-python`), and if a model is
downloaded but no engine is present yet, the Models page shows an
**Install AI engine** button that does the same one-tap pip install.
Alternative: the **`llama-server`** binary from
[llama.cpp](https://github.com/ggml-org/llama.cpp) — put it in `PATH`, in
`./bin/`, or set `ARGON_LLAMA_BIN`. **Without any engine, the chatbot
still runs** in instant mode (below).

## How it stays fast on 1 GB RAM

- **Python server ≈ 20 MB RAM** — stdlib only, no frameworks, no Pillow.
- **Reflex-first routing:** greetings/smalltalk, pure math (`17*24+9`,
  `15% of 240`), simple facts (capitals…) and false-premise corrections are
  answered **without booting llama-server at all**. (The old app cold-booted
  a 4B model just to answer "hello" — ~51 s TTFT.)
- **Anti-sycophancy:** *"nepal is richest country in world yes"* and
  *"…poorest…"* both get a factual **"No"** with the measure-dependent facts
  (US by nominal GDP; Luxembourg/Singapore/Qatar per capita), via a
  deterministic premise check — plus a system prompt that forbids agreeing
  with false premises. Model replies are **never cached**, so a wrong answer
  can't be replayed forever as a "fact".
- **Phone-sized inference:** one llama-server slot, 1024-token context,
  q8_0 KV cache, ≤4 threads, last-4-turns history truncated to 800 chars,
  256-token replies. The server boots lazily on the first real question and
  stays loaded (no swap-per-message).
- **Honest fallbacks:** with no model downloaded the bot says so and points
  at the download button instead of faking answers.

## Layout: sidebar, sections, usage

A **left sidebar** (permanent on desktop, drawer via ☰ on phones) holds:

- **＋ New chat**, a small 🔍 search icon (opens a see-through popup in the
  middle of the screen; type to filter the history behind it, Enter opens
  the first match), and the **history list** (below),
- pinned at the bottom: a collapsible **📊 Device info & usage** section
  (tap the header to open it downward over the RAM/storage/model rows; the
  open/closed choice is remembered) — server RAM (app RSS),
  **real device RAM** (used / total, with bar; from `/proc/meminfo` on
  Linux/Android, `GlobalMemoryStatusEx` on Windows, `vm_stat` on macOS),
  **real device storage** (ROM/SSD used / total for the disk this app lives
  on, with bar), active model, chat counts, uptime — plus a PocketPal-style
  drawer nav (Chat, Pals, Models, Benchmark, Settings, Saathi Pal Plus,
  App Info) above the history groups. Personal Intelligence is embedded
  in Settings too (and its URL works directly). Settings
  additionally breaks down this app's own footprint on storage (models
  folder, chat database, knowledge packs).
- **Floating dialogs**: browser `alert`/`confirm`/`prompt` are replaced by
  one centered floating dialog — Yes/No (red Yes for destructive actions
  like delete) for confirmations, a text field for rename, Esc/backdrop
  counts as No. Toasts (bottom) stay as-is for quick feedback.
- **SVG icon set**: every icon in the app — drawer (Chat, Pals, Models,
  Benchmark, Settings, Plus, App Info), header (menu, new chat, more),
  composer (+, Think, mic, hands-free voice, send/stop), page headings,
  chat/message menus, model cards — is a clean stroke SVG drawn in
  `currentColor`. No emoji icons anywhere.
- **Random welcome suggestions**: every new chat's "Offline AI chat"
  welcome shows 5 suggestion chips picked at random from a 20-prompt
  pool (Hello, 17*24+9, Capital of Nepal?, photosynthesis, remember
  that I am learning Python, time now, jokes, Nepal/Gandaki facts,
  formulas, translations, a haiku...) — different every time, instead
  of the same fixed five. A pal's own suggested prompts are shuffled
  too, and pal chats with no greeting/prompts stay blank.
- **Sidebar "All chats" section**: the drawer ends with an **All chats**
  section — the **＋ New chat** button sits at the top of the chat list
  with an inline **Search chats** field right under it (filters the list
  live as you type, Enter opens the first match, Esc clears). The old
  search overlay popup is gone.
- **Settings page** (PocketPal-style grouped cards): Model Initialization
  (device selection, context size, advanced/reload), Memory (`--mlock`,
  `--no-mmap`, `--repack` toggles applied at next model launch), Model
  Loading (auto-offload on background, auto-navigate to chat on download),
  App (language, text-to-speech, voice input, spoken language, hands-free
  voice), Speech recognition (browser engine — nothing to download),
  Internet Search (browser commands, no key), API Settings (Hugging Face
  token for gated downloads, kept on-device), Local API server (serve the
  loaded model via OpenAI-compatible `/v1/chat/completions` + `/v1/models`,
  optional loopback-only and bearer-key gates), Export Options (all chats
  as one JSON backup), plus the Device & usage breakdown, plus links to
  **App Info** and **Benchmark**.
- **App Info page** (`/info`): app name/version (tap to copy), model
  engine + loaded model, knowledge-pack size, Support-the-Project
  links (GitHub star / issues), Tour (replay the welcome), and
  open-source notices (llama.cpp MIT, model licenses).
- **Pals page + sheets** (`/pals`, from Settings or the **Pal:** button
  above the chat box): PocketPal-style personas — name, personality, plus **Knowledge files**
  (attach PDF/Word/txt/markdown documents to a pal; the excerpts relevant
  to your question join its context in chat — on-device retrieval)
  (system prompt), greeting message, suggested prompts (shown as chat
  chips), colour, and **talents** (HTML preview rendered in a sandboxed
  frame, math/date-time instant answers, web-search links, and reading a
  web page by URL — fetched on-device, private/loopback addresses
  blocked). A built-in **Pip** pal is seeded on first run; “No Pal” is
  plain Saathi Pal. The active pal rides along with every chat message.
- **Generation Settings sheet** (per pal, or global from Settings):
  PocketPal-style sampler controls — N Predict (Unlimited/Custom),
  include-thinking, temperature, top-k/p, min-p, XTC, typical-p, repeat/
  frequency/presence penalties, mirostat, seed — mapped onto the
  llama-server request; plus a global Jinja toggle (applies at next
  model load). Reset menu: Global Defaults (the values in effect before
  Pals existed), System Defaults (PocketPal factory values), or Clear
  Pal Settings (back to inheriting the global ones).
- **Chat header + input bar (PocketPal-style)**: the header shows the chat
  title with the active model under it, a compose button (new chat), and a
  ⋮ menu — Generation settings, Model › (switch model), Duplicate chat
  history, Rename, Delete, Export/Import › (this chat, all chats, or
  import a Saathi Pal export JSON). The input bar holds ＋ (choose model),
  send, the **Pal:** picker (a tabbed Pals/Models sheet; new pals are
  created from the Pals page), a **Think**
  toggle (reasoning shown in a collapsible “Thinking” box and kept in
  context, or stripped), a photo-attach button for vision models, mic, and a hands-free voice toggle.
- **Models page (PocketPal-style)**: Ready to Use / Available to Download
  sections with cards (▲ Offload / Use / ⬇ Download, ⚙ generation
  settings, 🗑 delete or ✕ hide, ⇅ details), a filter menu (Hugging Face
  Models, Downloaded Models, Group by Model Type, Reset Models List) and a
  ＋ FAB (upload .gguf, browse Hugging Face in-app — search any repo and download a file, projector included for VL models, download the recommended one).
- **Benchmark page** (`/benchmark`): device info (cores, RAM, storage,
  browser/OS) and a one-click test that runs a short generation on the
  chosen model and records prompt-processing tok/s, token-generation
  tok/s, total time and app memory (RSS) — saved on-device, newest
  first, clearable. Advanced Settings sizes the prompt (PP tokens), caps
  generation (TG tokens) and repeats the run (Rep); result cards show the
  benchmark/model config and peak memory like PocketPal's.
- **Saathi Pal Plus page** (`/plus`, from the drawer): PocketPal-style
  support page — hero image, Hands-free voice / Local API server rows
  (✓ Ready, live on/off status, tap to open Settings), optional support
  amounts with a Get Plus CTA, Restore, and Open source. Everything is
  already unlocked free; the amounts are an optional way to support the
  project.

Every section is a **real URL**, like a normal website — clicking navigates,
refreshing keeps you there, and the browser back button works:

| URL | Section |
|---|---|
| `/` (home) and `/chat` | 💬 Chat |
| `/chat/<id>` | a specific conversation (sidebar chat links point here) |
| `/personal` | 👤 Personal Intelligence |
| `/models` | 🧠 Models |
| `/settings` | ⚙️ Settings |
| `/info` | ℹ️ App Info (from Settings) |
| `/benchmark` | 📊 Benchmark (from Settings) |
| `/pals` | 👥 Pals (from Settings / chat Pal button) |

Section switches are **in-place** (History API): the URL changes and the
section swaps instantly — the page does not reload and the sidebar
history is not refetched (it loads once at startup; sending only bumps
the cached entry). Refreshing still works because the server serves
each URL, and back/forward navigate without reloading.

## Chat history

Conversations are saved **on the device** in `chat_history.db` (SQLite,
ignored by git; override with `ARGON_HISTORY_DB`). The sidebar lists chats
grouped by date — **Pinned**, **Today**, **Yesterday**, **Previous 7 days**,
**Older** — title auto-set from your first message; tap one to reopen it
exactly as it was, use its ⋮ menu to pin/rename/copy/mark read/delete, or
**＋ New chat** to start fresh. The history list has a slim scrollbar.
The browser remembers your last open chat. Continuing a conversation
sends its last 4 exchanges to the model as context (truncated, phone-RAM
friendly). API: `GET/POST /api/chats`, `GET/DELETE /api/chats/<id>`,
`DELETE /api/chats` (clear all); `/api/chat` and `/api/chat/stream`
accept an optional `chat_id`.

## Personal Intelligence 👤

For what the bot knows about you — stored only in the same on-device
database. Available as its own page (`/personal`) **and embedded right
inside Settings** (both copies stay in sync, same API):

- **In Settings too:** the same profile + memories controls live inside
  the Settings page — save your name/about, add or delete facts, or
  forget everything, without leaving Settings.
- **Profile:** your name + a free-text "about you", editable in the section.
- **Memories:** add/delete remembered facts there, or just say in chat:
  `remember that I …`, `my name is …`, `what do you remember?`,
  `forget that …`, `forget everything`. Greetings answer with your name,
  and the facts are injected into the model prompt as private context.
- API: `GET /api/personal`, `POST /api/personal/profile`,
  `POST /api/personal/memories`, `DELETE /api/personal/memories/<id>`,
  `POST /api/personal/clear`.

## Voice, commands & message actions 🎤

- **Voice input:** 🎤 button in the composer — zero download, PocketPal-style
  hands-free voice mode (listen → send → speak reply → listen again). In the
  Android app this uses the phone's built-in speech recognizer and TTS voices
  via a native bridge (WebViews have no SpeechRecognition API); in a PC
  browser it uses Chrome/Edge speech recognition + speech synthesis.
- **Voice output:** 🔊 Read aloud on every reply, plus an *auto-speak* toggle in
  Settings (browser speech synthesis). Buddy's PC voice models
  (Vosk/Whisper/Piper) are separate downloads not bundled in its repo; the
  browser's built-in voices give the same feature on a 1 GB phone. Buddy's
  stdlib `voice.py` (WAV helpers) and `language.py` (EN/Nepali detection)
  are in the repo for future server-side use.
- **Buddy commands** (`buddy_commands.py`, ported from
  `loginsilent1/buddy`): `open youtube`, `play lofi on youtube`,
  `search …`, `maps pokhara`, `wikipedia everest`, `flip a coin`,
  `roll 3 dice`, `joke`, `quote`, `password 20`, `time in kathmandu`,
  `what time is it` — answered instantly, and links are tappable.
- **Message actions** — borderless icon buttons under every message, tinted
  to blend into the bubble background (they brighten on hover/tap).
  On Saathi's replies: ⧉ Copy · 🔊 Read aloud · live speed stats
  (ms/token · tokens/sec · TTFT ms — shown for model replies, TTFT for
  instant ones; saved with the message) stay on screen, then ⋯; the menu
  holds ↻ Regenerate › (expands to pick the model to redo with — the prompt
  is not duplicated) · ⚑ Report content (flags the reply on this device) ·
  ⎇ Branch chat · 🗑 Delete.
  On your own messages: just ⧉ Copy · ✏️ Edit prompt (rewrites the prompt,
  drops later turns, and resends) — same minimal row style as replies.
  Typing-box
  icons (mic, send) match the composer background — no colors anywhere.
- **Sidebar chat ⋮ menu** on every history row: 📌 Pin/Unpin · ✏️ Rename ·
  ⧉ Copy chat · ✉️/👁 Mark as unread/read · 🗑 Delete. Pinned chats stay on
  top; opening a chat marks it read (unread shows a blue dot).
- **Sidebar slider:** the ☰ button in the header opens/closes the sidebar
  on desktop too (your choice is remembered), not just the mobile drawer.

## Offline knowledge base 📚 (from Buddy)

Copied from [`loginsilent1/buddy`](https://github.com/loginsilent1/buddy)
and answered instantly — no model boot, no internet:

- **Countries** (~200): capital, currency, population, area, calling code,
  languages, border count — try `capital of japan`, `population of france`.
- **Nepal**: 7 provinces with headquarters, all 77 districts, district →
  province lookups — `which province is chitwan in`, `districts in gandaki`.
- **Cities** (34k): `where is pokhara`, `population of pokhara`.
- **Units**: metric/imperial/data/time — including Nepali `ropani`, `aana`,
  `kattha`, `bigha`, `dharni` — `convert 72 fahrenheit to celsius`,
  `1 ropani to sqm`.
- **Nepali phrases**: `how do you say hello in nepali`, `what does namaste mean`.
- **Formulas & constants**: `formula for area of a circle`, `value of pi`.
- **Nepali dates** (`nepali_date.py`, BS 2000–2090 table): `what is the
  nepali date today`, `2026-12-27 in nepali date`, `days until nepali new year`.

The data lives in `kbdata/*.json.gz` (36,126 facts, ~525 KB; sources:
mledoze/countries ODbL, World Bank population, exact unit factors, Nepal's
official province/district list — see `kbdata/index.json`) and is loaded
lazily, only when a matching question is asked. Anything outside these
topics still falls through to the downloaded model. Buddy's Android app,
voice/PC-control features were intentionally **not** copied — this lite
project stays chatbot-only and phone-RAM sized. The sidebar logo
(`/assets/buddy-logo-*.png`) also comes from Buddy.

## QA

```bash
python3 -m unittest test_chatbot -v    # routing, premise, catalog, downloader, HTTP+RAM smoke
```
Tests patch the llama boot to *fail if attempted* for instant prompts, verify
the premise corrections, exercise resumable download against a local HTTP
server, and launch the real server to check the API + its memory footprint.

## Files (that's all of them)

| File | Purpose |
|---|---|
| `app.py` | chatbot server + mobile web UI (stdlib only) |
| `kbdata/` | offline knowledge packs from Buddy (~525 KB gzipped) |
| `nepali_date.py` | Bikram Sambat date conversion (from Buddy) |
| `assets/` | Buddy logo (sidebar brand + favicon) |
| `models_catalog.py` | tiny-model catalog, RAM-fit rules, RAM detection |
| `buddy_commands.py` | Buddy-style web commands (open/search/dice/coin/…) |
| `voice.py` / `language.py` | Buddy stdlib helpers (WAV handling, EN/NE detection) |
| `download_models.py` | resumable model downloader (CLI + in-app) |
| `setup_phone.sh` / `setup.sh` / `setup.bat` | one-shot phone/PC setup |
| `start.sh` / `start.bat` | run the chatbot |
| `test_chatbot.py` | QA test-suite |

Config via env: `ARGON_PORT` (8080), `ARGON_HOST` (0.0.0.0), `ARGON_MODEL`,
`ARGON_LLAMA_BIN`, `ARGON_MODELS_DIR`, `ARGON_CTX` (1024), and optional
`ARGON_TOKEN` (if set, POSTs need header `X-Argon-Token` — recommended if
you expose port 8080 beyond your own device).
