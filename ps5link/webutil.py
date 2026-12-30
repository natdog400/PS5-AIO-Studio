"""Shared helpers and constants for the web route handler groups.

The HTTP handler in app.py and the route mixins in ps5link/route*.py use these
names. app.py imports them back, so `app.ApiError` and the helpers stay
available where older code or tests expect them.
"""

import os
import re
import shutil
import threading
import time

from ps5link import payloadmeta, settings

TITLE_ID_RE = re.compile(r"^[A-Z]{4}\d{5}$")
UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{16,64}$")
ARCHIVE_EXTS = (".zip", ".7z", ".rar")
UPLOAD_CHUNK_MAX = 16 * 1024 * 1024
_backup_delete_lock = threading.Lock()

IMAGE_PREVIEW_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}
TEXT_PREVIEW_EXTS = {
    ".txt", ".ini", ".json", ".log", ".md", ".cfg", ".conf", ".xml", ".yml", ".yaml",
    ".csv", ".js", ".html", ".css", ".sh", ".bat", ".ps1", ".nfo", ".toml",
}


class ApiError(Exception):
    def __init__(self, code, message, extra=None):
        super().__init__(message)
        self.code = code
        self.extra = extra or {}


def safe_name(name):
    text = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not text or text in (".", "..") or "\x00" in text:
        raise ApiError(400, "Invalid file name.")
    return text


def safe_pkg_name(name):
    text = safe_name(name)
    if text.startswith(".") or len(text) > 200 or not text.lower().endswith(".pkg"):
        raise ApiError(400, "Pick a file whose name ends in .pkg.")
    return text


def format_size(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def lib_files():
    settings.ensure_dirs()
    files = []
    for name in os.listdir(settings.LIB_DIR):
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            continue
        stat = os.stat(path)
        files.append({
            "name": name,
            "size": stat.st_size,
            "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
        })
    files.sort(key=lambda item: item["name"].lower())
    payloadmeta.annotate(files)
    return files


def disk_free():
    try:
        return shutil.disk_usage(settings.DUMPS_DIR).free
    except OSError:
        return 0
