# Saathi Pal — PocketPal-style edition

A copy of the full Saathi Pal app — **frontend and backend** — reorganized
the PocketPal way (separate UI folder + server folder) and **rebranded**:
crimson Saathi accent on deep navy, new title/favicon, edition docs. The
original app in the repo root is **unchanged**; this folder is a parallel
copy you can modify freely.

> Built from this project's own PocketPal-style code (drawer navigation,
> grouped Settings cards, stats bars, model catalog, in-app engine). The
> PocketPal name/trademark belongs to its owner; this edition is not
> affiliated with PocketPal — it just borrows the layout style, like the
> root app already did.

## Layout

```
saathi-pal-pocketpal/
├── frontend/            ← the UI (split out of the old single file)
│   ├── index.html       page shell (chat, pals, models, settings…)
│   ├── styles.css       crimson-on-navy Saathi theme
│   ├── app.js           all UI logic (same API calls as before)
│   └── logo.png         app icon / favicon
├── backend/             ← the server (copy of repo-root app.py)
│   ├── server.py        stdlib server + API (+ built-in page fallback)
│   ├── models_catalog.py / download_models.py / buddy_commands.py
│   ├── voice.py / language.py / nepali_date.py
│   ├── kbdata/          offline knowledge packs (greetings/math/facts)
│   ├── assets/          logos + Plus hero image
│   └── models/          downloaded GGUF models land here
├── start.sh / start.bat run the backend (serves ../frontend at /static/)
├── setup.sh             optional PC setup (model + engine, in backend/)
└── test_pocketpal_edition.py
```

The backend is functionally identical to the root app — same API
(`/api/status`, `/api/models`, chat, pals, knowledge, settings…), same
bundled-engine lookup (`backend/bin/<platform>/`), same offline instant
mode. Only the page *serving* changed: pages now come from
`frontend/index.html`, and `styles.css` / `app.js` / `logo.png` are served
from `/static/`. If the frontend folder is missing, the server falls back
to the built-in copy of the page kept inside `server.py`.

## Downloads (ready-built)

Rebuilt automatically on every push and published to the rolling
`edition-latest` release:

- [PocketPal-style edition APK](https://github.com/loginsilent1/argon-omega/releases/download/edition-latest/saathi-pal-pocketpal.apk) (Android, arm64) — same app id + signing key as the original Saathi Pal APK, so it installs as an update/replacement.
- [PocketPal-style edition PC zip](https://github.com/loginsilent1/argon-omega/releases/download/edition-latest/saathi-pal-pocketpal-pc.zip) (Windows/Linux/macOS, engine bundled under `backend/bin/<platform>/`).

## Run

```bash
./start.sh            # Linux/macOS — http://127.0.0.1:8080
start.bat             # Windows
# or directly:
cd backend && python3 server.py
```

No pip packages are needed for the backend itself (Python 3.9+ stdlib
only). Downloaded GGUF models run in-process via `llama-cpp-python` when
installed, or through a `llama-server` binary in `backend/bin/<platform>/`
— exactly like the root app. Models download from the in-app Models page.

## Tests

```bash
python3 test_pocketpal_edition.py
```

Checks the frontend/backend split, the rebrand, and that the backend
serves `/static/`.
