# PocketPal copy — frontend + backend (rebranded Saathi Pal)

A complete copy of **PocketPal's own frontend and backend source**,
rebranded to **Saathi Pal**. Upstream: [a-ghorbani/pocketpal-ai](https://github.com/a-ghorbani/pocketpal-ai)
(commit `433b645`), **MIT licensed** — see `LICENSE` (© Asghar Ghorbani).
PocketPal is built on llama.cpp / llama.rn (MIT) and used here with
attribution; PocketPal trademark belongs to its owner.

This folder is separate from our Python web edition in
[`../saathi-pal-pocketpal/`](../saathi-pal-pocketpal/) (unchanged). This
one is the real React Native app source, for building a native
PocketPal-style Saathi Pal with the full PocketPal feature set
(chat, pals/personas, model browser, voice, tools…).

## Layout — frontend vs backend

```
pocketpal-copy/
├── frontend/          ← PocketPal FRONTEND (React Native + TypeScript)
│   ├── src/           screens, components, stores (MobX), services
│   ├── assets/        images, fonts, logos
│   ├── patches/       llama.rn native patches (applied on yarn install)
│   ├── scripts/       build/postinstall scripts
│   ├── e2e/ __tests__/ jest/   tests
│   ├── App.tsx index.js app.json package.json yarn.lock
│   └── babel/metro/tsconfig…  build configs
├── backend/           ← PocketPal BACKEND (native projects)
│   ├── android/       Android app (Gradle): modules, downloads, speech
│   ├── ios/           iOS app (Xcode workspace)
│   └── fastlane/      store publishing config
├── LICENSE            upstream MIT license (verbatim)
└── build-android.sh   convenience builder (below)
```

React Native expects `android/` + `ios/` beside `package.json`, so the
split above is for browsing/diffing; the build script copies them back.

## CI-built native APK

`saathi-pal-native.apk` on the rolling `edition-latest` release is this
exact source built by GitHub Actions (Node 22 + Yarn 1.22 + JDK 21 +
Android SDK 37/NDK 27.3), signed with our stable Saathi Pal key so it
installs as an update, arm64-v8a only.

## Build (Android)

Requirements: Node.js 18+, Yarn, Android Studio (SDK + NDK).

```bash
./build-android.sh        # copies backend/android+ios into frontend/,
                          # yarn install, then gradle assembleProdDebug
# APK lands in frontend/android/app/build/outputs/apk/prodDebug/
```

Or manually: `cp -r backend/android backend/ios frontend/` then
`cd frontend && yarn install && yarn build:android`.
For iOS you additionally need Xcode on a Mac (`yarn ios`).

## Rebrand applied

- App display name → **Saathi Pal** (`app.json`, Android `app_name`)
- Package name → `saathi-pal`; Android `applicationId` → `com.saathipal.app`
  (same id + our stable signing key as the Python APKs, so a native build
  signed with our key installs as an update)
- Internal namespace/source packages and iOS bundle ids left as upstream
  (invisible; change in Xcode/Android Studio before store release)

Original PocketPal engine note: the native engine PocketPal uses
(llama.rn → llama.cpp) comes from npm dependencies at build time
(`llama.rn` in `package.json`, patched via `patches/`). Separately, our
Python APKs/zips carry the extracted PocketPal engine library — see
[`../pocketpal-engine/ENGINE.md`](../pocketpal-engine/ENGINE.md).
