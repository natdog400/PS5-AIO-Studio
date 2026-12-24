"""Homebrew catalog and GitHub release downloads for the Store."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from . import __version__, settings

CATALOG_PATH = os.path.join(settings.ROOT, "catalog.json")
RESOURCES_PATH = os.path.join(settings.ROOT, "resources.json")
CUSTOM_CATALOG_PATH = os.path.join(settings.DATA_DIR, "custom_catalog.json")
PAYLOAD_REPOS_PATH = os.path.join(settings.ROOT, "payload_repos.json")
CUSTOM_REPOS_PATH = os.path.join(settings.DATA_DIR, "payload_repos.json")
CATEGORIES = (
    "Store", "Jailbreak", "HEN", "Manager", "Server", "Tool",
    "Emulator", "Game", "Game port", "Media", "AI",
)
ITEM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
APP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,20}$")
DEFAULT_INSTALL_DIR = {"app": "/data/homebrew", "elf": "/data/nexHEN/payloads"}
RELEASES_URL = "https://api.github.com/repos/{repo}/releases?per_page=30"
FEED_URL = "https://github.com/{repo}/releases.atom"
ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
USER_AGENT = "PS5AIOStudio/" + __version__
CACHE_MAX_AGE = 30 * 60
PS5_CATALOG_URL = "https://prosperostore.net/catalog/v1.json"
PS5_CATALOG_TTL = 6 * 60 * 60
REMOTE_CATEGORIES = {
    "store": "Store", "emulators": "Emulator", "homebrew-games": "Game",
    "pc-ports": "Game port", "console-ports": "Game port",
    "utilities": "Tool", "tools": "Tool", "showcases": "Tool",
    "video": "Media", "music": "Media", "streaming": "Media", "ai": "AI",
}
_remote_items_cache = {"time": 0.0, "items": []}

_cache_lock = threading.RLock()
_key_locks = {}
_key_locks_guard = threading.Lock()
_repo_lock = threading.Lock()
_repo_cache = {}


class StoreError(Exception):
    pass


MAX_APP_FILES = 2000000
MAX_APP_BYTES = 1024 * 1024 * 1024 * 1024  # 1 TB unpacked


def is_app(item):
    """True for native PS5 app ZIPs (kind: 'app'); False for ELF payloads and installers."""
    return str(item.get("kind") or "").lower() == "app"


def parse_version(text):
    """Turn 'v1.72' or '01.072.000' into (1, 72) or (1, 72, 0). Empty tuple when not a version."""
    raw = str(text or "").strip()
    if raw[:1] in ("v", "V"):
        raw = raw[1:]
    if not re.match(r"^\d+(\.\d+)*$", raw):
        return ()
    return tuple(int(part) for part in raw.split("."))


def compare_versions(a, b):
    """Return -1, 0 or 1. Missing parts count as 0, so 1.60 equals 1.60.0."""
    pa, pb = parse_version(a), parse_version(b)
    if not pa or not pb:
        return 0
    size = max(len(pa), len(pb))
    pa = pa + (0,) * (size - len(pa))
    pb = pb + (0,) * (size - len(pb))
    return (pa > pb) - (pa < pb)


def version_label(text):
    """Short label for a version: '01.060.000' and 'v1.60' both become 'v1.60'."""
    parts = list(parse_version(text))
    if not parts:
        return str(text or "").strip()
    while len(parts) > 2 and parts[-1] == 0:
        parts.pop()
    return "v" + ".".join(str(part) for part in parts)


def tag_content_version(tag):
    """Padrino Store's build stamps contentVersion 01.<run:03d>.000 for release tag v1.<run>."""
    parts = parse_version(tag)
    if len(parts) != 2 or parts[0] != 1 or parts[1] > 999:
        return ""
    return "01.%03d.000" % parts[1]


def read_param_version(text):
    """Return (contentVersion, titleName) from a PS5 sce_sys/param.json text."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    version = str(data.get("contentVersion") or "").strip()
    name = ""
    localized = data.get("localizedParameters")
    if isinstance(localized, dict):
        entry = localized.get("en-US")
        if not isinstance(entry, dict):
            entry = localized.get(str(localized.get("defaultLanguage") or ""))
        if isinstance(entry, dict):
            name = str(entry.get("titleName") or "")
    return version, name


def extract_zip(zip_path, dest_dir, max_files=MAX_APP_FILES, max_bytes=MAX_APP_BYTES):
    """Unpack a release .zip into dest_dir. Refuse unsafe paths, links and very large archives."""
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise StoreError("The release file is not a valid .zip archive.") from exc
    root = os.path.realpath(dest_dir)
    os.makedirs(root, exist_ok=True)
    count = 0
    total = 0
    with archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            if not name or name.endswith("/"):
                continue
            parts = [p for p in name.split("/") if p not in ("", ".")]
            if not parts or name.startswith("/") or ".." in parts or ":" in parts[0]:
                raise StoreError("The .zip file has an unsafe path: %s" % name[:120])
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise StoreError("The .zip file contains a symbolic link. It was not installed.")
            count += 1
            total += int(info.file_size or 0)
            if count > max_files:
                raise StoreError("The .zip file has more than %d files. It was not installed." % max_files)
            if total > max_bytes:
                raise StoreError("The .zip file is larger than 1 TB unpacked. It was not installed.")
            target = os.path.realpath(os.path.join(root, *parts))
            if target != root and not target.startswith(root + os.sep):
                raise StoreError("The .zip file has an unsafe path: %s" % name[:120])
            os.makedirs(os.path.dirname(target), exist_ok=True)
            try:
                with archive.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 256 * 1024)
            except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
                raise StoreError("Cannot unpack the .zip file: %s" % exc) from exc
    return count


def find_app_folder(extract_dir, app_id=None):
    """Return (path, name) for the PS5 app folder (with eboot.bin and sce_sys) inside extract_dir."""
    root = os.path.realpath(extract_dir)
    candidates = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__MACOSX")
        rel = os.path.relpath(current, root)
        depth = 0 if rel == "." else len(rel.replace("\\", "/").split("/"))
        if depth > 3:
            dirs[:] = []
            continue
        if "eboot.bin" in files and os.path.isdir(os.path.join(current, "sce_sys")):
            candidates.append((depth, current))
            dirs[:] = []
    if not candidates:
        raise StoreError("The .zip file does not contain a PS5 app (eboot.bin and sce_sys are missing).")
    wanted = str(app_id or "").strip()
    for _depth, path in sorted(candidates, key=lambda c: (c[0], c[1].lower())):
        name = os.path.basename(path)
        if wanted and name == wanted:
            return path, name
    _depth, path = sorted(candidates, key=lambda c: (c[0], c[1].lower()))[0]
    name = os.path.basename(path)
    if os.path.realpath(path) == root:
        name = wanted
    if not name:
        raise StoreError("The .zip file does not contain a PS5 app folder.")
    return path, name


def _read_custom_items_raw(strict=False):
    try:
        with open(CUSTOM_CATALOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        if strict:
            raise StoreError(
                "data/custom_catalog.json cannot be read. Fix or remove the file. [%s]" % exc
            ) from exc
        return []
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        if strict:
            raise StoreError("data/custom_catalog.json has no items list. Fix or remove the file.")
        return []
    out = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id") or not item.get("repo"):
            continue
        clean = {key: value for key, value in item.items() if key != "custom"}
        out.append(clean)
    return out


def _write_custom_items(items):
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=settings.DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": items}, f, indent=2)
        os.replace(tmp, CUSTOM_CATALOG_PATH)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _read_builtin_items():
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise StoreError("Cannot read catalog.json.") from exc
    except ValueError as exc:
        raise StoreError("catalog.json is not valid JSON.") from exc
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [
        item for item in items
        if isinstance(item, dict) and item.get("id") and item.get("repo")
    ]


def numeric_version(text):
    """Leading number parts of a version: 'v1.72-beta' gives (1, 72). Empty tuple when none."""
    match = re.match(r"^[vV]?(\d+(?:\.\d+)*)", str(text or "").strip())
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def loose_compare(a, b):
    """Compare the number parts of two versions, also when they have a suffix like -beta."""
    pa, pb = numeric_version(a), numeric_version(b)
    if not pa or not pb:
        return 0
    size = max(len(pa), len(pb))
    pa = pa + (0,) * (size - len(pa))
    pb = pb + (0,) * (size - len(pb))
    return (pa > pb) - (pa < pb)


def _ps5_catalog_path():
    settings.ensure_dirs()
    return os.path.join(settings.CACHE_DIR, "ps5_catalog.json")


def _read_ps5_catalog_cache():
    try:
        with open(_ps5_catalog_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("apps"), list):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _fetch_ps5_catalog():
    """Apps from the PS5 Homebrew Catalog (prosperostore.net), cached for 6 hours."""
    settings.ensure_dirs()
    cached = _read_ps5_catalog_cache()
    now = time.time()
    if cached and now - float(cached.get("time") or 0) < PS5_CATALOG_TTL:
        return cached["apps"]
    req = urllib.request.Request(
        PS5_CATALOG_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            data = json.load(res)
    except (urllib.error.URLError, OSError, ValueError):
        return cached.get("apps") or []
    apps = data.get("apps") if isinstance(data, dict) else None
    if not isinstance(apps, list):
        return cached.get("apps") or []
    try:
        tmp = _ps5_catalog_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"time": now, "apps": apps}, f)
        os.replace(tmp, _ps5_catalog_path())
    except OSError:
        pass
    return apps


def _remote_catalog_items(refresh=False):
    """Native PS5 apps from the PS5 Homebrew Catalog as Store items.

    Each item carries its own release file (URL, version and SHA-256), so install and
    update checks for these apps do not use the GitHub API.
    """
    if not refresh and _remote_items_cache["items"] and time.time() - _remote_items_cache["time"] < 60:
        return _remote_items_cache["items"]
    if refresh:
        try:
            os.remove(_ps5_catalog_path())
        except OSError:
            pass
    out = []
    for app in _fetch_ps5_catalog():
        if not isinstance(app, dict):
            continue
        if str(app.get("format") or "zip").lower() != "zip":
            continue  # this Store installs app ZIP folders only
        titleid = str(app.get("titleid") or "").strip()
        name = str(app.get("name") or "").strip()
        url = str(app.get("artifact_url") or "").strip()
        if not titleid or not name or not url.startswith("https://"):
            continue
        if not APP_ID_RE.match(titleid):
            continue
        version = str(app.get("version") or "").strip() or "latest"
        repo = str(app.get("source_repo") or "").strip()
        repo = re.sub(r"^https?://(www\.)?github\.com/", "", repo, flags=re.IGNORECASE).strip("/")
        category = REMOTE_CATEGORIES.get(str(app.get("category") or "").strip().lower(), "Tool")
        asset = urllib.parse.unquote(url.split("/releases/download/")[-1].split("/")[-1].split("?")[0])
        sha = str(app.get("sha256") or "").strip().lower()
        out.append({
            "id": "psc-" + _slug(titleid),
            "name": name[:80],
            "author": str(app.get("author") or "").strip()[:80] or "PS5 Homebrew Catalog",
            "category": category,
            "description": str(app.get("description") or "").strip()[:500],
            "repo": repo,
            "kind": "app",
            "app_id": titleid,
            "install_dir": "/data/homebrew",
            "direct": {
                "version": version,
                "name": asset,
                "url": url,
                "sha256": sha if re.match(r"^[0-9a-f]{64}$", sha) else "",
                "published": str(app.get("updated") or "")[:10],
            },
            "page": str(app.get("page") or "").strip(),
            "remote": True,
            "source": "PS5 Homebrew Catalog",
        })
    out.sort(key=lambda item: item["name"].lower())
    _remote_items_cache["time"] = time.time()
    _remote_items_cache["items"] = out
    return out


def load_catalog():
    """Built-in catalog items, custom items saved on this PC and the PS5 Homebrew Catalog."""
    builtin = _read_builtin_items()
    custom = [dict(item, custom=True) for item in _read_custom_items_raw()]
    merged = list(builtin)
    if custom:
        custom_by_id = {item["id"]: item for item in custom}
        merged = [custom_by_id.pop(item["id"], item) for item in builtin]
        merged.extend(custom_by_id.values())
    used_ids = {item["id"] for item in merged}
    used_apps = {
        str(item.get("app_id") or "").strip().lower()
        for item in merged if is_app(item)
    }
    for item in _remote_catalog_items():
        app_key = str(item.get("app_id") or "").strip().lower()
        if item["id"] in used_ids or app_key in used_apps:
            continue
        merged.append(item)
        used_ids.add(item["id"])
        used_apps.add(app_key)
    used_repos = {
        str(item.get("repo") or "").strip().lower()
        for item in merged if item.get("repo")
    }
    try:
        from . import remotecatalog
        github_items = remotecatalog.items("store")
    except Exception:
        github_items = []
    for item in github_items:
        app_key = str(item.get("app_id") or "").strip().lower()
        repo_key = str(item.get("repo") or "").strip().lower()
        if item["id"] in used_ids or (app_key and app_key in used_apps) or (repo_key and repo_key in used_repos):
            continue
        merged.append(item)
        used_ids.add(item["id"])
        if app_key:
            used_apps.add(app_key)
        if repo_key:
            used_repos.add(repo_key)
    return merged


def normalize_repo(value):
    """Accept owner/name or a full github.com URL and return owner/name."""
    text = str(value or "").strip()
    text = re.sub(r"^https?://(www\.)?github\.com/", "", text, flags=re.IGNORECASE)
    text = text.strip("/")
    if text.lower().endswith(".git"):
        text = text[:-4]
    if text.count("/") != 1 or not REPO_RE.match(text):
        raise StoreError("Enter a GitHub repository as owner/name, for example itsPLK/ps5-payload-manager.")
    return text


def _slug(value):
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return (text[:48].strip("-") or "custom-item")


def _validate_custom_item(raw, edit_id=""):
    name = str(raw.get("name") or "").strip()
    if not name or len(name) > 80:
        raise StoreError("Enter a name (80 characters or fewer).")
    repo = normalize_repo(raw.get("repo"))
    kind = "app" if str(raw.get("kind") or "").lower() == "app" else "elf"
    category = str(raw.get("category") or "Tool").strip()
    if category not in CATEGORIES:
        category = "Tool"
    asset = str(raw.get("asset") or "").strip() or (r"\.zip$" if kind == "app" else r"\.(elf|bin)$")
    if len(asset) > 200:
        raise StoreError("The release file match is too long.")
    try:
        re.compile(asset)
    except re.error as exc:
        raise StoreError("The release file match is not a valid regular expression: %s" % exc) from exc
    install_dir = str(raw.get("install_dir") or "").strip() or DEFAULT_INSTALL_DIR[kind]
    if not install_dir.startswith("/") or ".." in install_dir or "\\" in install_dir or "\x00" in install_dir:
        raise StoreError("The install folder must be an absolute PS5 path, for example /data/nexHEN/payloads.")
    app_id = str(raw.get("app_id") or "").strip()
    if kind == "app" and app_id and not APP_ID_RE.match(app_id):
        raise StoreError("The app title ID can only have letters, numbers, _ and - (for example PPSA99000).")
    explicit_id = str(raw.get("id") or "").strip().lower()
    item_id = explicit_id or edit_id or _slug(name)
    if not ITEM_ID_RE.match(item_id):
        raise StoreError("The item id can only have lowercase letters, numbers and - (2 to 49 characters).")
    item = {
        "id": item_id,
        "name": name,
        "author": str(raw.get("author") or "").strip()[:80] or "Unknown",
        "category": category,
        "description": str(raw.get("description") or "").strip()[:600],
        "repo": repo,
        "asset": asset,
        "install_dir": install_dir,
    }
    if kind == "app":
        item["kind"] = "app"
        if app_id:
            item["app_id"] = app_id
    return item


def save_custom_item(raw):
    """Add or update a custom Store item stored in data/custom_catalog.json."""
    if not isinstance(raw, dict):
        raise StoreError("Invalid store item.")
    edit_id = str(raw.get("edit_id") or "").strip().lower()
    custom = _read_custom_items_raw(strict=True)
    custom_ids = {item["id"] for item in custom}
    if edit_id and edit_id not in custom_ids:
        raise StoreError("That custom item no longer exists.")
    item = _validate_custom_item(raw, edit_id)
    if item["id"] in {builtin["id"] for builtin in _read_builtin_items()}:
        raise StoreError("The id %s is used by a built-in item. Use another name." % item["id"])
    if item["id"] in custom_ids and item["id"] != edit_id:
        raise StoreError("Another custom item already uses the id %s." % item["id"])
    kept = [entry for entry in custom if entry["id"] not in (edit_id, item["id"])]
    kept.append(item)
    _write_custom_items(kept)
    return dict(item, custom=True)


def delete_custom_item(item_id):
    wanted = str(item_id or "").strip()
    custom = _read_custom_items_raw(strict=True)
    kept = [item for item in custom if item["id"] != wanted]
    if len(kept) == len(custom):
        raise StoreError("That item is not a custom store item.")
    _write_custom_items(kept)
    return {"ok": True, "id": wanted}


def export_custom_items():
    """Custom Store items as a JSON file other PS5-AIO-Studio users can import."""
    return {"version": 1, "items": _read_custom_items_raw(strict=True)}


def import_custom_items(raw, replace=False):
    """Validate and add custom items from an export file or one shared item."""
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        incoming = raw["items"]
    elif isinstance(raw, dict) and raw.get("repo"):
        incoming = [raw]
    else:
        raise StoreError(
            "The import file has no items list. Export custom items from the Store to get the right format."
        )
    if len(incoming) > 500:
        raise StoreError("Too many items in one import (500 at most).")
    custom = _read_custom_items_raw(strict=True)
    by_id = {item["id"]: item for item in custom}
    builtin_ids = {item["id"] for item in _read_builtin_items()}
    imported = updated = skipped = 0
    errors = []
    changed = False
    for index, entry in enumerate(incoming):
        label = "Item %d" % (index + 1)
        if not isinstance(entry, dict):
            errors.append(label + ": not an item object.")
            continue
        label = str(entry.get("name") or entry.get("id") or label).strip()[:60] or label
        try:
            item = _validate_custom_item(entry)
        except StoreError as exc:
            errors.append(label + ": " + str(exc))
            continue
        if item["id"] in builtin_ids:
            errors.append(label + ": the id %s is used by a built-in item." % item["id"])
            continue
        if item["id"] in by_id:
            if not replace or by_id[item["id"]] == item:
                skipped += 1
                continue
            by_id[item["id"]] = item
            updated += 1
        else:
            by_id[item["id"]] = item
            imported += 1
        changed = True
    if changed:
        _write_custom_items(list(by_id.values()))
    return {
        "ok": True, "imported": imported, "updated": updated,
        "skipped": skipped, "errors": errors,
    }


def probe_repo(repo):
    """List the newest GitHub releases and their files so a custom item is easy to set up."""
    repo = normalize_repo(repo)
    data = _get_json(RELEASES_URL.format(repo=repo))
    if not isinstance(data, list):
        raise StoreError("GitHub sent an unexpected answer.")
    releases = []
    for raw in data[:12]:
        if not isinstance(raw, dict) or raw.get("draft"):
            continue
        assets = []
        for asset in raw.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            assets.append({"name": str(asset.get("name") or ""), "size": int(asset.get("size") or 0)})
        releases.append({
            "tag": str(raw.get("tag_name") or ""),
            "name": str(raw.get("name") or raw.get("tag_name") or ""),
            "prerelease": bool(raw.get("prerelease")),
            "published": str(raw.get("published_at") or ""),
            "assets": assets,
        })
    return {"ok": True, "repo": repo, "releases": releases}


def load_resources():
    """Return the homebrew guide entries from resources.json."""
    try:
        with open(RESOURCES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise StoreError("Cannot read resources.json.") from exc
    except ValueError as exc:
        raise StoreError("resources.json is not valid JSON.") from exc
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if not item.get("name") or not (url.startswith("https://") or url.startswith("http://")):
            continue
        out.append(item)
    seen_ids = {str(item.get("id") or "") for item in out}
    seen_urls = {str(item.get("url") or "").strip().lower() for item in out}
    try:
        from . import remotecatalog
        github_items = remotecatalog.items("guides")
    except Exception:
        github_items = []
    for item in github_items:
        url_key = str(item.get("url") or "").strip().lower()
        if item.get("id") in seen_ids or url_key in seen_urls:
            continue
        out.append(item)
        seen_ids.add(item.get("id"))
        seen_urls.add(url_key)
    return out


def get_item(item_id):
    for item in load_catalog():
        if item.get("id") == item_id:
            return item
    raise StoreError("Unknown store item.")


def _cache_path():
    settings.ensure_dirs()
    return os.path.join(settings.CACHE_DIR, "releases.json")


def _read_cache():
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_cache(cache):
    try:
        with open(_cache_path(), "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
    except OSError:
        pass


def _github_token():
    try:
        return str(settings.load().get("github_token") or "").strip()
    except Exception:
        return ""


def _get_json(url):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    token = _github_token()
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.load(res)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise StoreError("This project was not found on GitHub.") from exc
        if exc.code == 403:
            raise StoreError(
                "GitHub is limiting requests right now. Wait a few minutes and try again, "
                "or add a GitHub token in Settings."
            ) from exc
        if exc.code == 401:
            raise StoreError("GitHub did not accept the token in Settings. Check or clear it.") from exc
        raise StoreError("GitHub returned error %s." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise StoreError("Cannot reach GitHub. Check your internet connection. [%s]" % exc) from exc


def _parse_release(item, data):
    """Return {tag, label, published, prerelease, asset} for one GitHub release."""
    pattern = re.compile(item.get("asset") or r"\.elf$", re.IGNORECASE)
    asset = None
    for candidate in data.get("assets") or []:
        if pattern.search(str(candidate.get("name", ""))):
            asset = candidate
            break
    notes = str(data.get("body") or "").strip()[:4000]
    entry = {
        "tag": str(data.get("tag_name") or ""),
        "label": str(data.get("name") or data.get("tag_name") or ""),
        "published": str(data.get("published_at") or data.get("created_at") or ""),
        "prerelease": bool(data.get("prerelease")),
        "notes": notes,
        "asset": None,
    }
    url = str((asset or {}).get("browser_download_url") or "")
    if asset is not None and url:
        release = {
            "tag": entry["tag"],
            "name": str(asset.get("name") or "payload.elf"),
            "url": url,
            "size": int(asset.get("size") or 0),
            "prerelease": entry["prerelease"],
            "published": entry["published"],
            "notes": notes,
        }
        digest = str(asset.get("digest") or "")
        if digest.lower().startswith("sha256:"):
            release["sha256"] = digest[7:].strip().lower()
        entry["asset"] = release
    return entry


def _cache_get(key):
    with _cache_lock:
        entry = _read_cache().get(key)
    if (
        isinstance(entry, dict)
        and isinstance(entry.get("latest"), dict)
        and isinstance(entry.get("releases"), list)
        and isinstance(entry.get("time"), (int, float))
    ):
        return entry
    return None


def _cache_put(key, record):
    with _cache_lock:
        cache = _read_cache()
        cache[key] = record
        # Drop entries from older versions of the cache file.
        cache = {
            name: value for name, value in cache.items()
            if isinstance(value, dict) and isinstance(value.get("releases"), list)
        }
        _write_cache(cache)


def _feed_cache_path():
    settings.ensure_dirs()
    return os.path.join(settings.CACHE_DIR, "release_feeds.json")


def _feed_cache_get(repo):
    with _cache_lock:
        try:
            with open(_feed_cache_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
    entry = data.get(repo.lower()) if isinstance(data, dict) else None
    if isinstance(entry, dict) and isinstance(entry.get("time"), (int, float)) and entry.get("tag"):
        return entry
    return None


def _feed_cache_put(repo, record):
    with _cache_lock:
        path = _feed_cache_path()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data = {
            name: value for name, value in data.items()
            if isinstance(value, dict) and isinstance(value.get("time"), (int, float))
        }
        data[repo.lower()] = record
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except OSError:
            pass


def _fetch_feed(repo):
    """Newest release tag from the GitHub release Atom feed (not a GitHub API call)."""
    req = urllib.request.Request(
        FEED_URL.format(repo=repo),
        headers={"User-Agent": USER_AGENT, "Accept": "application/atom+xml"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            text = res.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise StoreError("This project was not found on GitHub.") from exc
        if exc.code in (403, 429):
            raise StoreError("GitHub is limiting requests right now. Wait a few minutes and try again.") from exc
        raise StoreError("GitHub returned error %s." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise StoreError("Cannot reach GitHub. Check your internet connection. [%s]" % exc) from exc
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise StoreError("GitHub sent an unexpected release feed.") from exc
    for entry in root.findall("a:entry", ATOM_NS):
        link = ""
        for node in entry.findall("a:link", ATOM_NS):
            href = node.get("href") or ""
            if node.get("rel") == "alternate" and "/releases/tag/" in href:
                link = href
                break
        if not link:
            continue
        tag = urllib.parse.unquote(link.split("/releases/tag/", 1)[1])
        updated = (entry.findtext("a:updated", "", ATOM_NS) or "").strip()[:10]
        if tag:
            return {"tag": tag, "published": updated}
    raise StoreError("This project has no releases on GitHub.")


def feed_latest(item, refresh=False):
    """Newest release tag for an item from the GitHub release feed, cached for 30 minutes."""
    repo = item["repo"]
    key = repo.lower()
    cached = _feed_cache_get(key)
    if not refresh and cached is not None and time.time() - cached["time"] < CACHE_MAX_AGE:
        return cached
    with _key_lock("feed|" + key):
        cached = _feed_cache_get(key)
        if not refresh and cached is not None and time.time() - cached["time"] < CACHE_MAX_AGE:
            return cached
        data = _fetch_feed(repo)
        record = {"time": time.time(), "tag": data["tag"], "published": data.get("published") or ""}
        _feed_cache_put(key, record)
        return record


def _key_lock(key):
    with _key_locks_guard:
        lock = _key_locks.get(key)
        if lock is None:
            lock = _key_locks[key] = threading.Lock()
        return lock


def _releases_for(item, refresh=False):
    """Return {time, latest, releases} for a store item. Cached for 30 minutes.

    latest is the newest release file of a stable release (or of the newest
    pre-release when the project has no stable release with a file).
    releases lists every published release that has a matching file, newest first.
    """
    key = "%s|%s" % (item["repo"], item.get("asset", ""))
    cached = _cache_get(key)
    if not refresh and cached is not None and time.time() - cached["time"] < CACHE_MAX_AGE:
        return cached
    with _key_lock(key):
        cached = _cache_get(key)
        if not refresh and cached is not None and time.time() - cached["time"] < CACHE_MAX_AGE:
            return cached
        data = _get_json(RELEASES_URL.format(repo=item["repo"]))
        if not isinstance(data, list):
            raise StoreError("GitHub sent an unexpected answer.")
        releases = []
        seen = set()
        for raw in data[:30]:
            if not isinstance(raw, dict) or raw.get("draft"):
                continue
            entry = _parse_release(item, raw)
            if not entry["tag"] or entry["tag"] in seen:
                continue
            seen.add(entry["tag"])
            releases.append(entry)
        latest = None
        for entry in releases:
            if entry["asset"] and not entry["prerelease"]:
                latest = entry["asset"]
                break
        latest_stable = latest
        if latest is None:
            for entry in releases:
                if entry["asset"]:
                    latest = entry["asset"]
                    break
        if latest is None:
            newest = releases[0]["tag"] if releases else ""
            raise StoreError(
                "No release file matches %s in %s %s."
                % (item.get("asset"), item["repo"], newest)
            )
        latest_any = next((entry["asset"] for entry in releases if entry["asset"]), None)
        record = {
            "time": time.time(), "latest": latest, "latest_stable": latest_stable,
            "latest_any": latest_any or latest, "releases": releases,
        }
        _cache_put(key, record)
        return record


def _want_beta(allow_beta=None):
    if allow_beta is not None:
        return bool(allow_beta)
    try:
        return bool(settings.load().get("store_betas"))
    except Exception:
        return False


def pick_latest(record, allow_beta=False):
    """Newest release file from a cached record. With allow_beta, pre-releases count too."""
    if not isinstance(record, dict):
        return None
    any_rel = record.get("latest_any") or record.get("latest")
    stable = record.get("latest_stable")
    if stable is None:
        for entry in record.get("releases") or []:
            if isinstance(entry, dict) and entry.get("asset") and not entry.get("prerelease"):
                stable = entry["asset"]
                break
    if any_rel is None:
        for entry in record.get("releases") or []:
            if isinstance(entry, dict) and entry.get("asset"):
                any_rel = entry["asset"]
                break
    picked = any_rel if allow_beta else stable
    if picked is None:
        picked = any_rel or stable
    return dict(picked) if picked else None


def pick_latest_tag(releases, allow_beta=False):
    """Tag the Store picks now from a newest-first release list (same rule as pick_latest)."""
    rows = [entry for entry in (releases or []) if isinstance(entry, dict) and entry.get("tag")]
    if not rows:
        return ""
    if allow_beta:
        return rows[0]["tag"]
    for entry in rows:
        if not entry.get("prerelease"):
            return entry["tag"]
    return rows[0]["tag"]


def _direct_release(item):
    """The release file listed in the PS5 Homebrew Catalog (no GitHub API call)."""
    direct = item.get("direct") if isinstance(item.get("direct"), dict) else {}
    name = str(direct.get("name") or "").strip()
    url = str(direct.get("url") or "").strip()
    if not name or not url:
        raise StoreError("This catalog item has no download file.")
    version = str(direct.get("version") or "").strip() or "latest"
    return {
        "tag": version, "label": version, "name": name, "url": url, "size": 0,
        "prerelease": False, "published": str(direct.get("published") or ""),
        "sha256": str(direct.get("sha256") or "").strip().lower(),
        "notes": str(direct.get("notes") or "").strip()[:4000],
    }


def latest_release(item, refresh=False, allow_beta=None):
    """Return {tag, name, url, size, ...} for the newest release file that matches item['asset'].

    A pre-release is picked only when the Store beta switch is on, or when the project
    has no stable release with a file.
    """
    if item.get("direct"):
        return _direct_release(item)
    picked = pick_latest(_releases_for(item, refresh), _want_beta(allow_beta))
    if picked is None:
        raise StoreError("This project has no release file yet.")
    return picked


_FEED_PRERELEASE_RE = re.compile(
    r"[-._](alpha|beta|rc|pre|preview|dev|nightly|canary|snapshot|experimental|test)", re.IGNORECASE
)


def _feed_tag_is_prerelease(tag):
    """True when a release tag looks like a pre-release (the Atom feed has no flag for it)."""
    return bool(_FEED_PRERELEASE_RE.search(str(tag or "")))


def latest_release_light(item, refresh=False, allow_beta=None):
    """Newest release tag for Store cards and checks, without one GitHub API call per item.

    Order: PS5 Homebrew Catalog file, fresh saved GitHub API result, GitHub release feed,
    stale saved result. The GitHub API is called only when the feed and the saved results
    give nothing.
    """
    if item.get("direct"):
        return _direct_release(item)
    beta = _want_beta(allow_beta)
    key = "%s|%s" % (item["repo"], item.get("asset", ""))
    cached = _cache_get(key)
    fresh = cached is not None and time.time() - cached["time"] < CACHE_MAX_AGE
    if fresh and not refresh:
        picked = pick_latest(cached, beta)
        if picked is not None:
            return dict(picked, saved=True)
    feed = None
    try:
        feed = feed_latest(item, refresh=refresh)
    except StoreError:
        feed = None
    if feed and feed.get("tag"):
        saved_rel = pick_latest(cached, beta) if cached is not None else None
        if saved_rel and saved_rel.get("tag") == feed["tag"]:
            return dict(saved_rel, saved=True)
        if not beta and _feed_tag_is_prerelease(feed["tag"]):
            # The Atom feed also shows pre-releases. Read the real list so the newest
            # stable file is picked while the beta switch is off.
            picked = pick_latest(_releases_for(item, refresh), beta)
            if picked is not None:
                return picked
        return {
            "tag": feed["tag"], "label": feed["tag"], "name": "", "url": "", "size": 0,
            "prerelease": False, "published": feed.get("published") or "", "feed": True,
        }
    if cached is not None:
        picked = pick_latest(cached, beta)
        if picked is not None:
            return dict(picked, saved=True, stale=True)
    picked = pick_latest(_releases_for(item, refresh), beta)
    if picked is None:
        raise StoreError("This project has no release file yet.")
    return picked


def list_releases(item, refresh=False):
    """Return every published release file that matches item['asset'], newest first."""
    if item.get("direct"):
        return [_direct_release(item)]
    return [dict(entry["asset"]) for entry in _releases_for(item, refresh)["releases"] if entry["asset"]]


def get_release(item, tag=None):
    """Return the release file for one tag (for older versions), or the latest file when tag is empty."""
    wanted = str(tag or "").strip()
    if item.get("direct"):
        release = _direct_release(item)
        if not wanted or wanted == release["tag"]:
            return release
        raise StoreError(
            "%s lists one version (%s) in the PS5 Homebrew Catalog."
            % (item.get("name") or item["id"], release["tag"])
        )
    if not wanted:
        return latest_release(item)
    record = _releases_for(item, False)
    for entry in record["releases"]:
        if entry["tag"] == wanted and entry["asset"]:
            return dict(entry["asset"])
    # The tag may be older than the cached list: read the list again once.
    record = _releases_for(item, True)
    for entry in record["releases"]:
        if entry["tag"] == wanted and entry["asset"]:
            return dict(entry["asset"])
    raise StoreError(
        "The release %s has no installable file for %s." % (wanted, item.get("name") or item["id"])
    )


def download_asset(release, dest_path):
    req = urllib.request.Request(release["url"], headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=60) as res, open(dest_path, "wb") as out:
            while True:
                chunk = res.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
    except urllib.error.HTTPError as exc:
        raise StoreError("Download failed with error %s." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise StoreError("Download failed. Check your internet connection. [%s]" % exc) from exc
    if not os.path.exists(dest_path) or os.path.getsize(dest_path) == 0:
        raise StoreError("Download failed: the file is empty.")
    expected = str(release.get("sha256") or "").lower()
    if expected and digest.hexdigest() != expected:
        try:
            os.remove(dest_path)
        except OSError:
            pass
        raise StoreError(
            "The downloaded file does not match the SHA-256 that GitHub lists for this release. "
            "The file was removed. Try again later or get the file from the GitHub page."
        )


# -- payload repositories ----------------------------------------------------

def _read_builtin_repos():
    try:
        with open(PAYLOAD_REPOS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise StoreError("Cannot read payload_repos.json. [%s]" % exc) from exc
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [
        item for item in items
        if isinstance(item, dict) and item.get("id") and item.get("repo")
    ]


def _read_custom_repos_raw(strict=False):
    try:
        with open(CUSTOM_REPOS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        if strict:
            raise StoreError("data/payload_repos.json cannot be read. Fix or remove the file. [%s]" % exc) from exc
        return []
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        if strict:
            raise StoreError("data/payload_repos.json has no items list. Fix or remove the file.")
        return []
    out = []
    for item in items:
        if not isinstance(item, dict) or not item.get("repo"):
            continue
        clean = {key: value for key, value in item.items() if key != "custom"}
        out.append(clean)
    return out


def _write_custom_repos(items):
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=settings.DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": items}, f, indent=2)
        os.replace(tmp, CUSTOM_REPOS_PATH)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load_payload_repos():
    """Built-in payload repositories plus the custom ones saved on this PC."""
    builtin = []
    seen = set()
    for item in _read_builtin_repos():
        try:
            repo = normalize_repo(item.get("repo"))
        except StoreError:
            continue
        if repo.lower() in seen:
            continue
        seen.add(repo.lower())
        builtin.append({
            "id": str(item.get("id") or _slug(repo)),
            "name": str(item.get("name") or repo),
            "repo": repo,
            "description": str(item.get("description") or ""),
            "custom": False,
        })
    custom = []
    for item in _read_custom_repos_raw():
        try:
            repo = normalize_repo(item.get("repo"))
        except StoreError:
            continue
        if repo.lower() in seen:
            continue
        seen.add(repo.lower())
        custom.append({
            "id": str(item.get("id") or ("custom-" + _slug(repo))),
            "name": str(item.get("name") or repo),
            "repo": repo,
            "description": str(item.get("description") or ""),
            "custom": True,
        })
    return builtin + custom


def save_custom_repo(raw):
    if not isinstance(raw, dict):
        raise StoreError("The repository data is not valid.")
    repo = normalize_repo(raw.get("repo"))
    if any(item["repo"].lower() == repo.lower() for item in load_payload_repos()):
        raise StoreError("That repository is already in the payload repository list.")
    name = str(raw.get("name") or "").strip()[:80] or repo.split("/", 1)[1]
    description = str(raw.get("description") or "").strip()[:300]
    custom = _read_custom_repos_raw(strict=True)
    used = {item.get("id") for item in load_payload_repos()}
    base = "custom-" + _slug(repo)
    item_id = base
    bump = 1
    while item_id in used:
        bump += 1
        item_id = "%s-%d" % (base, bump)
    item = {"id": item_id, "name": name, "repo": repo, "description": description}
    custom.append(item)
    _write_custom_repos(custom)
    return dict(item, custom=True)


def delete_custom_repo(repo):
    wanted = normalize_repo(repo).lower()
    custom = _read_custom_repos_raw(strict=True)
    kept = [item for item in custom if str(item.get("repo") or "").lower() != wanted]
    if len(kept) == len(custom):
        raise StoreError("That repository is not a custom repository.")
    _write_custom_repos(kept)
    return {"ok": True, "repo": wanted}


def _copy_releases(releases):
    return [dict(rel, assets=[dict(asset) for asset in rel.get("assets") or []]) for rel in releases]


def repo_releases(repo, refresh=False):
    """Every GitHub release of a repository with its files (name, size, url, sha256)."""
    repo = normalize_repo(repo)
    with _repo_lock:
        cached = _repo_cache.get(repo)
    if not refresh and cached is not None and time.time() - cached["time"] < 600:
        return _copy_releases(cached["releases"])
    data = _get_json(RELEASES_URL.format(repo=repo))
    if not isinstance(data, list):
        raise StoreError("GitHub sent an unexpected answer.")
    releases = []
    for raw in data[:20]:
        if not isinstance(raw, dict) or raw.get("draft"):
            continue
        assets = []
        for asset in raw.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if not name or not url:
                continue
            digest = str(asset.get("digest") or "")
            assets.append({
                "name": name,
                "size": int(asset.get("size") or 0),
                "url": url,
                "sha256": digest[7:].strip().lower() if digest.lower().startswith("sha256:") else "",
            })
        if not assets:
            continue
        releases.append({
            "tag": str(raw.get("tag_name") or ""),
            "name": str(raw.get("name") or raw.get("tag_name") or ""),
            "prerelease": bool(raw.get("prerelease")),
            "published": str(raw.get("published_at") or ""),
            "assets": assets,
        })
    with _repo_lock:
        _repo_cache[repo] = {"time": time.time(), "releases": releases}
    return _copy_releases(releases)


# -- install history for rollback --------------------------------------------

STORE_HISTORY_PATH = os.path.join(settings.DATA_DIR, "store_installs.json")
_store_history_lock = threading.Lock()
STORE_HISTORY_MAX = 200
STORE_HISTORY_PER_ITEM = 4


def _read_install_history():
    try:
        with open(STORE_HISTORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, dict) and entry.get("id")]


def _write_install_history(items):
    settings.ensure_dirs()
    folder = os.path.dirname(STORE_HISTORY_PATH)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(items[:STORE_HISTORY_MAX], f, indent=2)
        os.replace(tmp, STORE_HISTORY_PATH)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def record_install(item_id, entry):
    """Keep the last PS5 installs of a Store item (tag, file and old copy) for rollback."""
    item_id = str(item_id or "").strip()
    if not item_id or not isinstance(entry, dict):
        return None
    record = dict(entry)
    record["id"] = item_id
    record.setdefault("time", time.strftime("%Y-%m-%d %H:%M:%S"))
    with _store_history_lock:
        items = _read_install_history()
        items.insert(0, record)
        kept = []
        counts = {}
        for row in items:
            key = row.get("id")
            counts[key] = counts.get(key, 0) + 1
            if counts[key] <= STORE_HISTORY_PER_ITEM:
                kept.append(row)
            if len(kept) >= STORE_HISTORY_MAX:
                break
        try:
            _write_install_history(kept)
        except OSError:
            pass
    return record


def list_installs(item_id=""):
    """PS5 install records for one item (or all), newest first."""
    wanted = str(item_id or "").strip()
    with _store_history_lock:
        items = _read_install_history()
    if wanted:
        items = [row for row in items if row.get("id") == wanted]
    return items


def get_install_record(item_id, backup_name):
    """Install record that owns one old copy in data/backups, or None."""
    name = str(backup_name or "").strip()
    if not name:
        return None
    for row in list_installs(item_id):
        if row.get("backup") == name:
            return row
    return None


def find_repo_asset(repo, tag, asset_name):
    """Return one file of one release of a repository."""
    wanted_tag = str(tag or "").strip()
    wanted_name = str(asset_name or "").strip()
    if not wanted_name:
        raise StoreError("Pick a release file first.")
    releases = repo_releases(repo, refresh=True)
    release = next((rel for rel in releases if rel["tag"] == wanted_tag), None)
    if release is None:
        raise StoreError("That release is not on GitHub now.")
    asset = next((item for item in release["assets"] if item["name"] == wanted_name), None)
    if asset is None:
        raise StoreError("That release file is not on GitHub now.")
    return dict(asset, tag=release["tag"], prerelease=release["prerelease"], published=release["published"])
