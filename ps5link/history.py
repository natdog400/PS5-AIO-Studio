"""Recent installs and actions, saved in data/history.json."""

import json
import os
import tempfile
import threading
import time

from . import settings

MAX_ITEMS = 60
_PATH = os.path.join(settings.DATA_DIR, "history.json")
_lock = threading.Lock()


def _load():
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, dict)]


def _save(items):
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=settings.DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(items[:MAX_ITEMS], f, indent=2)
        os.replace(tmp, _PATH)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def add(kind, name, result="ok", **extra):
    """Add one history entry at the top of the list."""
    entry = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "kind": str(kind),
        "name": str(name or "")[:200],
        "result": str(result),
    }
    for key, value in extra.items():
        if value is not None:
            entry[key] = value
    with _lock:
        items = _load()
        items.insert(0, entry)
        try:
            _save(items)
        except OSError:
            pass
    return entry


def list_items():
    with _lock:
        return _load()


def clear():
    with _lock:
        _save([])
