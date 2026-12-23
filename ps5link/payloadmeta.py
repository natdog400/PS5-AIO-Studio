"""Local notes for payloads in data/payloads: tags, favorite and last sent.

Kept in data/payload_meta.json on this PC. The PS5 payload files are not changed.
"""

import json
import os
import re
import tempfile
import threading
import time

from . import settings

MAX_TAGS = 8
MAX_TAG_LEN = 24
_lock = threading.Lock()


def _path():
    return os.path.join(settings.DATA_DIR, "payload_meta.json")


def _clean_tags(raw):
    if isinstance(raw, str):
        raw = re.split(r"[,;\n]", raw)
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            continue
        text = re.sub(r"\s+", " ", str(item or "").strip().lstrip("#").strip())[:MAX_TAG_LEN]
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= MAX_TAGS:
            break
    return out


def _clean_item(item):
    item = item if isinstance(item, dict) else {}
    return {
        "tags": _clean_tags(item.get("tags") or []),
        "favorite": bool(item.get("favorite")),
        "last_sent": str(item.get("last_sent") or "")[:40],
    }


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for name, item in raw.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(item, dict):
            continue
        out[name] = _clean_item(item)
    return out


def _save(data):
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=settings.DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, _path())
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def annotate(files):
    """Add tags, favorite and last_sent to a list of payload file dicts."""
    meta = _load()
    for item in files or []:
        if isinstance(item, dict) and item.get("name"):
            item.update(_clean_item(meta.get(item["name"]) or {}))
    return files


def update(name, tags=None, favorite=None):
    """Change the tags and/or favorite flag of one payload. Returns its notes."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("Payload name is missing.")
    with _lock:
        data = _load()
        cur = _clean_item(data.get(name) or {})
        if tags is not None:
            cur["tags"] = _clean_tags(tags)
        if favorite is not None:
            cur["favorite"] = bool(favorite)
        data[name] = cur
        _save(data)
        return dict(cur)


def mark_sent(name):
    """Remember when this payload was last sent to the PS5."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("Payload name is missing.")
    with _lock:
        data = _load()
        cur = _clean_item(data.get(name) or {})
        cur["last_sent"] = time.strftime("%Y-%m-%d %H:%M")
        last = cur["last_sent"]
        data[name] = cur
        _save(data)
        return dict(cur, last_sent=last)


def remove(name):
    with _lock:
        data = _load()
        if name in data:
            data.pop(name)
            _save(data)
