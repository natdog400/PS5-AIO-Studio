"""Check GitHub Releases for a newer PS5-AIO-Studio app version. Read-only."""

import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__, store

REPO = "natdog400/PS5-AIO-Studio"
API_URL = "https://api.github.com/repos/%s/releases/latest" % REPO
# A saved answer keeps the start check from using up the GitHub API limit (60 calls
# an hour without a token). The Settings button asks again with refresh=True.
CACHE_SECONDS = 600
_cache = {"time": 0.0, "result": None}
_cache_lock = threading.Lock()


class AppUpdateError(Exception):
    pass


def local_exe_sha256():
    """SHA-256 of the running .exe, or '' when the app runs from Python source."""
    if not getattr(sys, "frozen", False):
        return ""
    try:
        digest = hashlib.sha256()
        with open(sys.executable, "rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return ""


def release_exe_asset(data, tag, latest):
    """The Windows .exe asset of a release: {name, url, size, sha256}, or None."""
    names = {"PS5-AIO-Studio-%s.exe" % tag, "PS5-AIO-Studio-v%s.exe" % latest}
    assets = data.get("assets")
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if not isinstance(asset, dict) or str(asset.get("name") or "") not in names:
            continue
        digest = str(asset.get("digest") or "")
        sha = digest[len("sha256:"):].lower() if digest.startswith("sha256:") and len(digest) == 71 else ""
        return {
            "name": str(asset.get("name") or ""),
            "url": str(asset.get("browser_download_url") or ""),
            "size": int(asset.get("size") or 0),
            "sha256": sha,
        }
    return None


def check_release(data):
    """Build the update result from a GitHub release JSON object.

    A newer version tag is an update. When the tag matches the running version, a
    different .exe digest marks a rebuilt release (same version, newer build).
    """
    if not isinstance(data, dict):
        raise AppUpdateError("GitHub did not send a release.")
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    latest = tag[1:] if tag[:1] in ("v", "V") else tag
    if not latest:
        raise AppUpdateError("GitHub did not send a version tag.")
    try:
        newer = store.compare_versions(tag, __version__) > 0
    except Exception:
        newer = False
    asset = release_exe_asset(data, tag, latest)
    rebuilt = False
    if not newer and latest == __version__ and asset and asset["sha256"]:
        local = local_exe_sha256()
        rebuilt = bool(local and local != asset["sha256"])
    return {
        "ok": True,
        "current": __version__,
        "latest": latest,
        "tag": tag,
        "name": str(data.get("name") or tag)[:120],
        "url": str(data.get("html_url") or ""),
        "published": str(data.get("published_at") or ""),
        "notes": str(data.get("body") or "")[:2000],
        "update_available": bool(newer or rebuilt),
        "rebuilt": rebuilt,
        "asset": asset,
        "self_update": bool(getattr(sys, "frozen", False)),
    }


def clear_cache():
    with _cache_lock:
        _cache["time"] = 0.0
        _cache["result"] = None


def latest_release(timeout=8, refresh=False):
    now = time.time()
    if not refresh:
        with _cache_lock:
            saved = _cache["result"]
            if saved is not None and now - _cache["time"] < CACHE_SECONDS:
                return dict(saved)
    req = urllib.request.Request(
        API_URL,
        headers={
            "User-Agent": "PS5AIOStudio/" + __version__,
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read(256 * 1024)
        data = json.loads(raw.decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise AppUpdateError("GitHub answered HTTP %d for the app release check." % int(exc.code or 0))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise AppUpdateError("Cannot reach GitHub for the app update check: %s" % (str(reason)[:160] or "no answer"))
    result = check_release(data)
    with _cache_lock:
        _cache["time"] = time.time()
        _cache["result"] = dict(result)
    return result
