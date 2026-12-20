#!/bin/sh
# Prospero Studio - start on macOS or Linux (same as start.cmd on Windows).
cd "$(dirname "$0")" || exit 1
exec python3 app.py "$@"
