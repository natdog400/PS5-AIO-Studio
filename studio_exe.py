#!/usr/bin/env python3
"""Entry point for the Windows one-file app (PS5-AIO-Studio.exe).

Built with PyInstaller by build_windows.py. It opens the launcher window.
The launcher starts the server with the same .exe and the hidden --run-app flag.
"""

import app  # noqa: F401 - bundled for the --run-app server mode
import launcher

if __name__ == "__main__":
    raise SystemExit(launcher.main())
