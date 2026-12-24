"""Remove temp files and .part files left by a closed or crashed app.

The app deletes its temp files when an operation ends or is stopped. A closed
window, a crash or a power loss can leave them behind. Before the server takes
requests on the next start it removes:
- everything in data/tmp (work folders and resumable upload files),
- *.part files in data/payloads, data/dumps and data/cache,
- hidden .ps5aio-*.part files in data/usb (partial copies from a USB drive).
Only files inside the app data folder are touched. A link is removed, never
followed. A missing or locked file never stops the start.
"""

import os
import shutil

from . import settings


def _inside(child, parent):
    try:
        child = os.path.abspath(child)
        parent = os.path.abspath(parent)
        return os.path.commonpath([child, parent]) == parent and child != parent
    except (OSError, ValueError):
        return False


def _tree_stats(path):
    files = total = 0
    for current, _dirs, names in os.walk(path):
        for name in names:
            full = os.path.join(current, name)
            if os.path.islink(full):
                files += 1
                continue
            try:
                total += os.path.getsize(full)
            except OSError:
                pass
            files += 1
    return files, total


def _remove_path(path):
    """Delete one file, link or folder. Return (files, bytes) removed."""
    if os.path.islink(path):
        try:
            if os.path.isdir(path):
                os.rmdir(path)
            else:
                os.remove(path)
        except OSError:
            return 0, 0
        return 1, 0
    if os.path.isfile(path):
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        try:
            os.remove(path)
        except OSError:
            return 0, 0
        return 1, size
    if not os.path.isdir(path):
        return 0, 0
    before = _tree_stats(path)
    shutil.rmtree(path, ignore_errors=True)
    after = _tree_stats(path) if os.path.exists(path) else (0, 0)
    return before[0] - after[0], before[1] - after[1]


def _clean_tmp(root):
    files = total = 0
    try:
        names = os.listdir(root)
    except OSError:
        return 0, 0
    for name in names:
        got_files, got_bytes = _remove_path(os.path.join(root, name))
        files += got_files
        total += got_bytes
    return files, total


def _clean_suffix(root, suffix=".part", prefix=""):
    files = total = 0
    for current, _dirs, names in os.walk(root):
        for name in names:
            low = name.lower()
            if not low.endswith(suffix):
                continue
            if prefix and not low.startswith(prefix):
                continue
            got_files, got_bytes = _remove_path(os.path.join(current, name))
            files += got_files
            total += got_bytes
    return files, total


def clean_local():
    """Remove leftover temp and .part files. Return {'files': n, 'bytes': n}."""
    data_dir = os.path.abspath(settings.DATA_DIR)
    files = total = 0

    def add(pair):
        nonlocal files, total
        files += pair[0]
        total += pair[1]

    tmp_dir = os.path.abspath(settings.TMP_DIR)
    if _inside(tmp_dir, data_dir):
        add(_clean_tmp(tmp_dir))
    for folder in (settings.LIB_DIR, settings.DUMPS_DIR, settings.CACHE_DIR):
        path = os.path.abspath(folder)
        if _inside(path, data_dir):
            add(_clean_suffix(path, ".part"))
    usb_dir = os.path.join(data_dir, "usb")
    if _inside(usb_dir, data_dir):
        add(_clean_suffix(usb_dir, ".part", ".ps5aio-"))
    return {"files": files, "bytes": total}
