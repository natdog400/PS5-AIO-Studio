"""Optional extra Store and Guides catalogs hosted on GitHub.

The app keeps built-in items in catalog.json and resources.json. This module adds
items from two JSON files in the app repository, so new items can arrive without an
app update. Answers are cached on this PC for six hours. A missing or broken online
file never blocks the Store or the Guides page.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request

from . import __version__, settings, store

RAW_BASE = "https://raw.githubusercontent.com/natdog400/PS5-AIO-Studio/main/catalogs/"
URLS = {"store": RAW_BASE + "store.json", "guides": RAW_BASE + "guides.json"}
FORMAT = "ps5-aio-studio-catalog"
TTL = 6 * 60 * 60
MAX_BYTES = 512 * 1024
MAX_ITEMS = 100
TIMEOUT = 8
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
GUIDE_CATEGORIES = {"Jailbreak", "HEN", "Manager", "Server", "Store", "Tool", "App", "Guide"}


class RemoteCatalogError(Exception):
    pass


def _cache_path(kind):
    return os.path.join(settings.CACHE_DIR, "github_%s_catalog.json" % kind)


def _read_cache(kind):
    try:
        with open(_cache_path(kind), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"time": 0.0, "items": []}
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return {"time": 0.0, "items": []}
    try:
        stamp = float(data.get("time") or 0)
    except (TypeError, ValueError):
        stamp = 0.0
    return {"time": stamp, "items": data["items"]}


def _write_cache(kind, items):
    os.makedirs(settings.CACHE_DIR, exist_ok=True)
    path = _cache_path(kind)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"time": time.time(), "items": items}, f)
        os.replace(tmp, path)
    except OSError:
        pass


def _text(value, limit):
    return str(value or "").strip()[:limit]


def _store_item(raw):
    if not isinstance(raw, dict):
        return None
    item_id = str(raw.get("id") or "").strip()
    name = _text(raw.get("name"), 80)
    if not ID_RE.match(item_id) or not name:
        return None
    try:
        repo = store.normalize_repo(raw.get("repo"))
    except Exception:
        return None
    if not store.REPO_RE.match(repo):
        return None
    category = _text(raw.get("category"), 40) or "Tool"
    if category not in store.CATEGORIES:
        return None
    kind = _text(raw.get("kind"), 10).lower() or "elf"
    if kind not in ("elf", "app"):
        return None
    out = {
        "id": item_id,
        "name": name,
        "author": _text(raw.get("author"), 80) or repo.split("/")[0],
        "category": category,
        "description": _text(raw.get("description"), 500),
        "repo": repo,
        "kind": kind,
        "install_dir": "/data/homebrew" if kind == "app" else "/data/nexHEN/payloads",
    }
    asset = str(raw.get("asset") or "").strip()
    if asset:
        if len(asset) > 200:
            return None
        try:
            re.compile(asset)
        except re.error:
            return None
        out["asset"] = asset
    if kind == "app":
        app_id = str(raw.get("app_id") or "").strip()
        if not store.APP_ID_RE.match(app_id):
            return None
        out["app_id"] = app_id
    image_pattern = str(raw.get("image_pattern") or "").strip()
    if image_pattern:
        out["image_pattern"] = image_pattern[:200]
    out["remote"] = True
    out["source"] = "GitHub catalog"
    return out


def _guide_item(raw):
    if not isinstance(raw, dict):
        return None
    item_id = str(raw.get("id") or "").strip()
    name = _text(raw.get("name"), 100)
    url = str(raw.get("url") or "").strip()
    if not ID_RE.match(item_id) or not name or len(url) > 500:
        return None
    if not (url.startswith("https://") or url.startswith("http://")):
        return None
    category = _text(raw.get("category"), 40) or "Guide"
    if category not in GUIDE_CATEGORIES:
        category = "Guide"
    out = {
        "id": item_id,
        "name": name,
        "category": category,
        "author": _text(raw.get("author"), 80) or "Community",
        "description": _text(raw.get("description"), 500),
        "how": _text(raw.get("how"), 800),
        "url": url,
        "remote": True,
        "source": "GitHub catalog",
    }
    store_id = str(raw.get("store") or "").strip()
    if store.ITEM_ID_RE.match(store_id):
        out["store"] = store_id
    return out


def _validate(kind, raw_items):
    if not isinstance(raw_items, list):
        raise RemoteCatalogError("The online catalog has no item list.")
    if len(raw_items) > MAX_ITEMS:
        raise RemoteCatalogError("The online catalog has too many items.")
    out, seen = [], set()
    for raw in raw_items:
        item = _store_item(raw) if kind == "store" else _guide_item(raw)
        if not item or item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def _download(kind):
    req = urllib.request.Request(
        URLS[kind],
        headers={"User-Agent": "PS5AIOStudio/" + __version__, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            raw = res.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RemoteCatalogError(
            "GitHub has no online %s catalog file right now (HTTP %s)." % (kind, exc.code)
        )
    except (urllib.error.URLError, OSError):
        raise RemoteCatalogError(
            "Cannot reach GitHub for the online %s catalog. Check the internet connection on this PC." % kind
        )
    if len(raw) > MAX_BYTES:
        raise RemoteCatalogError("The online catalog from GitHub is too large.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise RemoteCatalogError("The online catalog from GitHub is not valid JSON.")
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("kind") != kind:
        raise RemoteCatalogError("The online catalog from GitHub has the wrong format.")
    return _validate(kind, data.get("items"))


def refresh(kind):
    """Ask GitHub for the newest catalog file and save it. Raises RemoteCatalogError on failure."""
    kind = str(kind or "").strip().lower()
    if kind not in URLS:
        raise RemoteCatalogError("Pick Store or Guides for the online catalog.")
    items = _download(kind)
    _write_cache(kind, items)
    return {
        "kind": kind,
        "count": len(items),
        "message": "GitHub online %s catalog checked: %d item%s." % (kind, len(items), "" if len(items) == 1 else "s"),
    }


def items(kind):
    """Items from the online catalog, from the cache when fresh. Never raises."""
    kind = str(kind or "").strip().lower()
    if kind not in URLS:
        return []
    cached = _read_cache(kind)
    if cached["items"] and time.time() - cached["time"] < TTL:
        return cached["items"]
    try:
        fresh = _download(kind)
    except RemoteCatalogError:
        return cached["items"]
    _write_cache(kind, fresh)
    return fresh


def status(kind):
    kind = str(kind or "").strip().lower()
    if kind not in URLS:
        raise RemoteCatalogError("Pick Store or Guides for the online catalog.")
    cached = _read_cache(kind)
    if cached["items"]:
        message = "%d online catalog item(s) are saved on this PC." % len(cached["items"])
    else:
        message = "No online catalog items are saved on this PC yet."
    return {"kind": kind, "count": len(cached["items"]), "cached": bool(cached["items"]), "message": message}
