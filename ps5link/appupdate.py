"""Check GitHub Releases for a newer PS5-AIO-Studio app version. Read-only."""

import json
import urllib.error
import urllib.request

from . import __version__, store

REPO = "natdog400/PS5-AIO-Studio"
API_URL = "https://api.github.com/repos/%s/releases/latest" % REPO


class AppUpdateError(Exception):
    pass


def check_release(data):
    """Build the update result from a GitHub release JSON object."""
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
    return {
        "ok": True,
        "current": __version__,
        "latest": latest,
        "tag": tag,
        "name": str(data.get("name") or tag)[:120],
        "url": str(data.get("html_url") or ""),
        "published": str(data.get("published_at") or ""),
        "notes": str(data.get("body") or "")[:2000],
        "update_available": bool(newer),
    }


def latest_release(timeout=8):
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
    return check_release(data)
