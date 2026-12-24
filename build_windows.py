#!/usr/bin/env python3
"""Build the Windows one-file app: dist/PS5-AIO-Studio-v<version>.exe

Needs PyInstaller (pip install pyinstaller). The app itself needs no packages.
Run on Windows:  python build_windows.py
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from ps5link import __version__  # noqa: E402

NAME = "PS5-AIO-Studio"

VERSION_FILE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers=(%(v4)s), prodvers=(%(v4)s), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'PS5-AIO-Studio'),
      StringStruct('FileDescription', 'PS5-AIO-Studio - PS5 homebrew manager'),
      StringStruct('FileVersion', '%(ver)s'),
      StringStruct('InternalName', 'PS5AIOStudio'),
      StringStruct('OriginalFilename', 'PS5-AIO-Studio.exe'),
      StringStruct('ProductName', 'PS5-AIO-Studio'),
      StringStruct('ProductVersion', '%(ver)s')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def version_parts():
    parts = []
    for text in str(__version__).split("."):
        digits = "".join(ch for ch in text if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 4:
        parts.append(0)
    return parts[:4]


def main():
    if os.name != "nt":
        print("Run this on Windows. It builds the Windows .exe release file.")
        return 1
    icon = os.path.join(ROOT, "assets", "ps5-aio-studio.ico")
    if not os.path.exists(icon):
        print("Missing %s" % icon)
        return 1
    build_dir = os.path.join(ROOT, "build")
    os.makedirs(build_dir, exist_ok=True)
    ver_file = os.path.join(build_dir, "version_info.txt")
    with open(ver_file, "w", encoding="utf-8") as f:
        f.write(VERSION_FILE % {"v4": ", ".join(str(p) for p in version_parts()), "ver": __version__})
    def data(src, dest):
        return os.path.join(ROOT, src) + os.pathsep + dest

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--icon", os.path.join(ROOT, "assets", "ps5-aio-studio.ico"),
        "--version-file", ver_file,
        "--add-data", data("web", "web"),
        "--add-data", data("catalog.json", "."),
        "--add-data", data("resources.json", "."),
        "--add-data", data("payload_repos.json", "."),
        "--add-data", data("assets", "assets"),
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", build_dir,
        "--specpath", build_dir,
        os.path.join(ROOT, "studio_exe.py"),
    ]
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print("PyInstaller failed with code %d." % result.returncode)
        return result.returncode
    built = os.path.join(ROOT, "dist", NAME + ".exe")
    out = os.path.join(ROOT, "dist", "PS5-AIO-Studio-v%s.exe" % __version__)
    if not os.path.exists(built):
        print("PyInstaller did not make %s" % built)
        return 1
    if os.path.exists(out):
        os.remove(out)
    os.replace(built, out)
    print("Built %s (%.1f MB)" % (out, os.path.getsize(out) / (1024 * 1024)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
