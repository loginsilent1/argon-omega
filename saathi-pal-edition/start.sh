#!/usr/bin/env bash
cd "$(dirname "$0")/backend"
exec python3 server.py
