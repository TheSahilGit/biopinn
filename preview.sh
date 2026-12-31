#!/usr/bin/env bash
# Try the site on this computer before publishing: builds docs/ and serves it at http://127.0.0.1:8000/
# Ctrl+C stops it. Another port:  PORT=8001 ./preview.sh
cd "$(dirname "$0")" && python3 build.py && exec python3 -m http.server "${PORT:-8000}" --bind 127.0.0.1 --directory docs
