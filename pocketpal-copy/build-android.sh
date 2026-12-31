#!/usr/bin/env bash
# Build the Saathi Pal (PocketPal-copy) Android APK.
# React Native expects android/ beside package.json — copy the native
# backend projects back into frontend/ first (idempotent).
set -e
cd "$(dirname "$0")"
[ -d frontend/android ] || cp -r backend/android frontend/android
[ -d frontend/ios ] || cp -r backend/ios frontend/ios
cd frontend
yarn install
yarn build:android
echo "APK: frontend/android/app/build/outputs/apk/prodDebug/"
