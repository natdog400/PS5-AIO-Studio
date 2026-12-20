#!/bin/sh
# Prospero Studio Launcher - start the launcher window on macOS or Linux.
cd "$(dirname "$0")" || exit 1
exec python3 launcher.py "$@"
