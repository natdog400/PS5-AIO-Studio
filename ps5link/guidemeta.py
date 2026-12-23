"""Local pins for guide entries, kept in data/guide_meta.json on this PC.

The guide list and the PS5 are not changed.
"""

import json
import os
import re
import tempfile
import threading

from . import settings

GUIDE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_lock = threading.Lock()


def _path():
    return os.path.join(settings.DATA_DIR, "guide_meta.json")


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return set()
    if not isinstance(raw, dict):
        return set()
    favorites = raw.get("favorites")
    if not isinstance(favorites, list):
        return set()
    return {
        str(guide_id).strip().lower() for guide_id in favorites
        if isinstance(guide_id, str) and GUIDE_ID_RE.match(guide_id.strip().lower())
    }


def _save(pinned):
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=settings.DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "favorites": sorted(pinned)}, f, indent=2)
        os.replace(tmp, _path())
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def annotate(items):
    """Add a favorite flag to each guide entry from the local pins file."""
    pinned = _load()
    for item in items or []:
        if isinstance(item, dict) and item.get("id"):
            item["favorite"] = item["id"] in pinned
    return items


def set_favorite(guide_id, favorite):
    """Pin or unpin one guide on this PC. Returns {id, favorite}."""
    gid = str(guide_id or "").strip().lower()
    if not gid or not GUIDE_ID_RE.match(gid):
        raise ValueError("The guide id is missing or not valid.")
    with _lock:
        pinned = _load()
        if favorite:
            pinned.add(gid)
        else:
            pinned.discard(gid)
        _save(pinned)
        return {"id": gid, "favorite": bool(favorite)}
