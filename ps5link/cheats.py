"""Cheat library: find cheats for a game and send them to the PS5.

Cheat files come from three public GitHub repositories:
etaHEN/PS5_Cheats, GoldHEN/GoldHEN_Cheat_Repository and
TeeKay87/HEN-Cheats-Collection (the OnionHEN source). Each repository has
index text files (json.txt, shn.txt, mc4.txt) that list every cheat file and
its game name. One merged copy is kept on this PC in data/cheats/index.json.

No cheat data is bundled with PS5-AIO-Studio. A cheat file is downloaded from
its repository only when the user asks for it, checked against the index name,
and copied over FTP to the cheat folder of the HEN that runs on the PS5:

  nexHEN   /data/nexHEN/cheats/<Source>/<file>   (etaHEN, GoldHEN, OnionHEN)
  etaHEN   /data/etaHEN/cheats/<json|shn|mc4>/<file>
  OnionHEN /data/OnionHEN/cheats/<file>

Cheat files are made for one game version. The app reads the installed
version over FTP and compares it with the version in the file name, the same
way nexHEN does. Turning cheats on and off is done in the HEN's Cheats menu
on the PS5.
"""

import concurrent.futures
import hashlib
import json
import os
import posixpath
import re
import time
import urllib.error
import uuid
import urllib.request
import xml.etree.ElementTree as ET

from . import __version__, dumper, ftpclient, hens, settings, store

USER_AGENT = "PS5AIOStudio/" + __version__
RAW_ROOT = "https://raw.githubusercontent.com/"
CDN_ROOT = "https://cdn.jsdelivr.net/gh/"
INDEX_TTL = 6 * 60 * 60
INDEX_MAX_BYTES = 1024 * 1024
MAX_CHEAT_BYTES = 4 * 1024 * 1024
MAX_SEND_FILES = 20
# The PS5 cheats folder can hold more than 10,000 files. Keep the full name list so the
# filter box finds any file; the page draws only the first 200 rows.
MAX_LIST_FILES = 50000
HTTP_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 30

SOURCES = (
    {"id": "etahen", "name": "etaHEN", "repo": "etaHEN/PS5_Cheats", "folder": ""},
    {"id": "goldhen", "name": "GoldHEN", "repo": "GoldHEN/GoldHEN_Cheat_Repository", "folder": ""},
    {"id": "onionhen", "name": "OnionHEN", "repo": "TeeKay87/HEN-Cheats-Collection", "folder": "cheats/"},
)
SOURCE_BY_ID = {item["id"]: item for item in SOURCES}
FORMATS = ("json", "shn", "mc4")

HEN_CHEATS = {
    "nexhen": {"label": "nexHEN", "root": "/data/nexHEN/cheats"},
    "etahen": {"label": "etaHEN", "root": "/data/etaHEN/cheats"},
    "onionhen": {"label": "OnionHEN", "root": "/data/OnionHEN/cheats"},
}

TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}\Z")
# TITLEID_VERSION[_PROCESS_OR_SOURCE].json|shn|mc4, for example
# PPSA01284_03.000.005_c25bb643.json or CUSA001234_01.01.shn.
FILE_RE = re.compile(r"^([A-Z]{4}\d{5})_([0-9][0-9.]*)(?:_([^/\\\x00]+?))?\.(json|shn|mc4)\Z")


class CheatsError(Exception):
    pass


# -- small helpers -----------------------------------------------------------

def _short(url):
    return str(url or "").split("://", 1)[-1][:120]


def _http_get(url, limit=INDEX_MAX_BYTES, timeout=HTTP_TIMEOUT):
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = res.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise CheatsError("GitHub answered HTTP %s for %s." % (exc.code, _short(url))) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise CheatsError("Cannot reach GitHub (%s). [%s]" % (_short(url), reason)) from exc
    if len(data) > limit:
        raise CheatsError("%s is larger than %d KB." % (_short(url), limit // 1024))
    return data


def _fetch_text(url):
    return _http_get(url, INDEX_MAX_BYTES).decode("utf-8", "replace")


def _index_url(source, fmt):
    return "%s%s/HEAD/%s%s.txt" % (RAW_ROOT, source["repo"], source["folder"], fmt)


def _file_urls(source, fmt, name):
    path = "%s%s/%s" % (source["folder"], fmt, name)
    return (
        "%s%s/HEAD/%s" % (RAW_ROOT, source["repo"], path),
        "%s%s@HEAD/%s" % (CDN_ROOT, source["repo"], path),
    )


def _cheats_dir():
    return os.path.join(settings.DATA_DIR, "cheats")


def index_path():
    return os.path.join(_cheats_dir(), "index.json")


def _valid_file(name, fmt):
    match = FILE_RE.match(str(name or ""))
    return bool(match) and match.group(4) == fmt


def sources():
    return [
        {"id": item["id"], "name": item["name"], "repo": item["repo"],
         "url": "https://github.com/" + item["repo"]}
        for item in SOURCES
    ]


# -- index -------------------------------------------------------------------

def parse_index(text, source_id, fmt):
    """Parse one index text file (name=Game Name lines) into cheat entries."""
    src = SOURCE_BY_ID.get(source_id)
    if not src or fmt not in FORMATS:
        raise CheatsError("Unknown cheat source or format.")
    out = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or "=" not in line:
            continue
        name, game = line.split("=", 1)
        name = name.strip()
        game = game.strip()
        match = FILE_RE.match(name)
        if not match or match.group(4) != fmt:
            continue
        out.append({
            "source": source_id,
            "sourceName": src["name"],
            "format": fmt,
            "file": name,
            "titleId": match.group(1),
            "version": match.group(2).rstrip("."),
            "extra": match.group(3) or "",
            "game": game[:160] or match.group(1),
        })
    return out


def _valid_entry(entry):
    if not isinstance(entry, dict):
        return False
    if entry.get("source") not in SOURCE_BY_ID or entry.get("format") not in FORMATS:
        return False
    match = FILE_RE.match(str(entry.get("file") or ""))
    if not match or match.group(4) != entry.get("format"):
        return False
    return match.group(1) == entry.get("titleId") and isinstance(entry.get("game"), str)


def _read_index_cache():
    try:
        with open(index_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
        return None
    entries = [entry for entry in raw["entries"] if _valid_entry(entry)]
    if not entries:
        return None
    try:
        stamp = float(raw.get("time") or 0)
    except (TypeError, ValueError):
        stamp = 0.0
    return {"time": stamp, "entries": entries}


def _write_index_cache(stamp, entries):
    os.makedirs(_cheats_dir(), exist_ok=True)
    path = index_path()
    tmp = path + ".%s.part" % uuid.uuid4().hex[:8]
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"time": stamp, "entries": entries}, handle, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def load_index(refresh=False):
    """Return the merged cheat index. Reads GitHub when the cache is old or refresh is on."""
    cached = _read_index_cache()
    if cached and not refresh and time.time() - cached["time"] < INDEX_TTL:
        return {"ok": True, "entries": cached["entries"], "time": cached["time"],
                "cached": True, "stale": False, "errors": []}
    jobs = [(src, fmt) for src in SOURCES for fmt in FORMATS]
    fetched = []
    errors = []
    failed = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_fetch_text, _index_url(src, fmt)): (src, fmt) for src, fmt in jobs}
        for future in concurrent.futures.as_completed(futures):
            src, fmt = futures[future]
            try:
                text = future.result()
            except CheatsError as exc:
                errors.append("%s %s list: %s" % (src["name"], fmt, exc))
                failed.add((src["id"], fmt))
                continue
            except Exception as exc:  # keep the other lists when one fails
                errors.append("%s %s list: %s" % (src["name"], fmt, exc))
                failed.add((src["id"], fmt))
                continue
            fetched.extend(parse_index(text, src["id"], fmt))
    if fetched:
        stamp = time.time()
        entries = list(fetched)
        if cached and failed:
            # Keep the saved rows of a list that failed now, so its games do not vanish.
            entries.extend(
                entry for entry in cached["entries"]
                if (entry["source"], entry["format"]) in failed
            )
        entries = sorted(
            entries,
            key=lambda item: (item["game"].lower(), item["titleId"], item["source"], item["format"], item["file"]),
        )
        _write_index_cache(stamp, entries)
        return {"ok": True, "entries": entries, "time": stamp, "cached": False,
                "stale": False, "errors": errors}
    if cached:
        result = {"ok": True, "entries": cached["entries"], "time": cached["time"],
                  "cached": True, "stale": True, "errors": errors}
        return result
    detail = (" " + errors[0]) if errors else ""
    raise CheatsError(
        "Could not reach the cheat lists on GitHub. Check the internet connection on this PC, then "
        "press Refresh list." + detail
    )


def find_entry(source, fmt, file):
    source = str(source or "").strip()
    fmt = str(fmt or "").strip()
    file = str(file or "").strip()
    if source not in SOURCE_BY_ID or fmt not in FORMATS or not _valid_file(file, fmt):
        raise CheatsError("The cheat file name is not valid.")
    data = load_index()
    key = (source, fmt, file)
    for entry in data["entries"]:
        if (entry["source"], entry["format"], entry["file"]) == key:
            return entry
    raise CheatsError("The cheat file %s is not in the cheat list. Press Refresh list and try again." % file[:80])


# -- versions ----------------------------------------------------------------

def version_parts(text):
    """Numeric version parts, the same way nexHEN reads them: '01.004.000' -> [1, 4, 0]."""
    parts = []
    value = -1
    for char in str(text or ""):
        if "0" <= char <= "9":
            value = (0 if value < 0 else value) * 10 + (ord(char) - 48)
            continue
        if value >= 0:
            parts.append(value)
        value = -1
        if char != ".":
            return parts
    if value >= 0:
        parts.append(value)
    return parts


def version_state(entry_version, installed_version):
    """How a cheat file version fits the installed game version.

    'any'     the file name has no version, so it fits every version
    'match'   the versions have the same numbers
    'other'   the file is made for another game version
    'unknown' the installed version is not known
    """
    if not str(entry_version or "").strip():
        return "any"
    if not str(installed_version or "").strip():
        return "unknown"
    return "match" if version_parts(entry_version) == version_parts(installed_version) else "other"


# -- HEN target --------------------------------------------------------------

def detect_hen(cfg):
    """Find the HEN that should get the cheat files: the running one, else the only config found."""
    detected = hens.detect(cfg)
    running = [hid for hid in (detected.get("running_ids") or []) if hid in HEN_CHEATS]
    found = [
        item["id"] for item in (detected.get("detected") or [])
        if item.get("config") and item.get("id") in HEN_CHEATS
    ]
    target = ""
    how = ""
    if len(running) == 1:
        target, how = running[0], "process"
    elif not running and len(found) == 1:
        target, how = found[0], "config"
    return {
        "id": target,
        "label": HEN_CHEATS[target]["label"] if target else "",
        "how": how,
        "root": HEN_CHEATS[target]["root"] if target else "",
        "running": running,
        "found": found,
        "conflict": len(running) > 1,
        "running_labels": detected.get("running") or [],
        "ftp_error": detected.get("ftp_error") or "",
    }


def remote_path(hen_id, entry):
    meta = HEN_CHEATS.get(hen_id)
    if not meta:
        raise CheatsError("No known HEN is selected for the cheat file.")
    src = SOURCE_BY_ID.get(entry.get("source"))
    fmt = entry.get("format")
    name = entry.get("file")
    if not src or fmt not in FORMATS or not _valid_file(name, fmt):
        raise CheatsError("The cheat file name is not valid.")
    if hen_id == "nexhen":
        # nexHEN's own cheat download uses one folder per source: etaHEN, GoldHEN, OnionHEN.
        return posixpath.join(meta["root"], src["name"], name)
    if hen_id == "etahen":
        return posixpath.join(meta["root"], fmt, name)
    # OnionHEN reads cheat files from one flat folder and ignores subfolders.
    return posixpath.join(meta["root"], name)


def steps(hen_id, title_id="", version=""):
    """Exact steps to turn a sent cheat on in the running HEN's menu on the PS5."""
    game = ""
    if title_id:
        game = " for %s%s" % (title_id, (" " + version) if version else "")
    if hen_id == "nexhen":
        return [
            "If the game%s is already running, close it and start it again. nexHEN reads the cheat list when a game starts." % game,
            "On the PS5 open the nexHEN Toolbox and pick Cheats (or press your Cheats controller shortcut).",
            "Pick the cheat file and press X on a cheat to turn it on or off.",
            "nexHEN checks the game bytes first. If a cheat does not match this game version, nexHEN does not apply it and shows a message on screen.",
        ]
    if hen_id == "etahen":
        return [
            "Start the game%s, or close it and start it again." % game,
            "On the PS5 open the etaHEN Toolbox and pick Cheats. etaHEN rebuilds its cheat list from /data/etaHEN/cheats.",
            "Press X on a cheat to turn it on or off.",
        ]
    if hen_id == "onionhen":
        return [
            "Start the game%s, or keep it running. OnionHEN reloads cheat files from /data/OnionHEN/cheats by itself." % game,
            "Open cheats with your OnionHEN controller shortcut, or press Options on the running game and pick OnionHEN Cheats.",
            "Press X on a cheat to turn it on or off.",
        ]
    return ["No known HEN is running on the PS5 now. Turn nexHEN, etaHEN or OnionHEN on, then press Refresh."]


# -- PS5 side: installed games, running game, cheat files --------------------

def _read_titles(client):
    """Read installed title IDs and content versions from the console over FTP."""
    titles = {}

    def add(tid, version, name):
        row = titles.setdefault(tid, {"titleId": tid, "title": "", "version": ""})
        if version and not row["version"]:
            row["version"] = version
        if name and (not row["title"] or row["title"] == tid):
            row["title"] = name

    try:
        entries = client.listdir("/user/appmeta")
    except ftpclient.FTPError:
        entries = []
    for entry in entries:
        if not entry.get("dir") or not TITLE_RE.match(entry.get("name") or ""):
            continue
        tid = entry["name"]
        version, name = "", ""
        try:
            text = client.read_text(posixpath.join(entry["path"], "param.json"), missing_ok=True, limit=512 * 1024)
        except ftpclient.FTPError:
            text = None
        if text:
            version, name = store.read_param_version(text)
        add(tid, version, name)
    for tid, row in list(titles.items()):
        if row["version"]:
            continue
        for folder in (
            "/user/app/%s/sce_sys" % tid,
            "/system_data/priv/appmeta/%s" % tid,
            "/system_data/priv/appmeta/external/%s" % tid,
        ):
            try:
                text = client.read_text(posixpath.join(folder, "param.json"), missing_ok=True, limit=512 * 1024)
            except ftpclient.FTPError:
                text = None
            if not text:
                continue
            version, name = store.read_param_version(text)
            if version or name:
                add(tid, version, name)
                if row["version"]:
                    break
    return titles


def _dumper_library(cfg):
    host = str((cfg or {}).get("host") or "").strip()
    if not host:
        return None
    try:
        port = dumper.find(host, dumper.cached_port(host))
    except Exception:
        port = None
    if not port:
        return None
    try:
        library = dumper.get_library(host, port)
    except Exception:
        return None
    return library if isinstance(library, dict) else None


def context(cfg):
    """The HEN that gets the files, installed games with versions, and the running game."""
    hen = detect_hen(cfg)
    notes = []
    if hen["conflict"]:
        notes.append("More than one HEN process is running. Stop the extra HEN, then press Refresh.")
    elif not hen["id"]:
        if hen["ftp_error"]:
            notes.append("PS5 FTP: %s" % hen["ftp_error"])
        notes.append("No known HEN was found on the PS5 (nexHEN, etaHEN or OnionHEN). Turn one on, then press Refresh.")
    elif hen["how"] == "config":
        notes.append("%s config was found on the PS5, but the HEN process was not seen. Check that %s is running." % (hen["label"], hen["label"]))
    titles = {}
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            titles = _read_titles(client)
    except ftpclient.FTPError as exc:
        note = "PS5 FTP: %s" % exc
        if note not in notes:
            notes.append(note)
    library = _dumper_library(cfg)
    running = []
    if library:
        for item in library.get("titles") or []:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("titleId") or "").strip().upper()
            if not TITLE_RE.match(tid):
                continue
            row = titles.setdefault(tid, {"titleId": tid, "title": "", "version": ""})
            if not row["title"] or row["title"] == tid:
                row["title"] = str(item.get("title") or tid)
            if not row["version"]:
                row["version"] = str(item.get("version") or "")
            row["isPs4"] = bool(item.get("isPs4")) or tid.startswith("CUSA")
            row["isRunning"] = bool(item.get("isRunning"))
            if row["isRunning"]:
                running.append({"titleId": tid, "title": row["title"], "version": row["version"]})
    else:
        notes.append("The App Dumper is off, so the app cannot see which game is running. Start it on the Game Dump page, or pick the game below.")
    for tid, row in titles.items():
        row.setdefault("isPs4", tid.startswith("CUSA"))
        row.setdefault("isRunning", False)
        if not row["title"]:
            row["title"] = tid
    order = sorted(titles.values(), key=lambda row: (not row["isRunning"], row["title"].lower(), row["titleId"]))
    return {
        "ok": True,
        "hen": hen,
        "titles": order,
        "running": running,
        "dumperOnline": bool(library),
        "steps": steps(hen["id"]),
        "notes": notes,
    }


def _local_path(entry):
    return os.path.join(_cheats_dir(), "files", entry["source"], entry["file"])


def ensure_local(entry):
    """Download one cheat file to data/cheats/files when it is not there yet. Returns the local path."""
    src = SOURCE_BY_ID.get(entry.get("source"))
    fmt = entry.get("format")
    name = entry.get("file")
    if not src or fmt not in FORMATS or not _valid_file(name, fmt):
        raise CheatsError("The cheat file name is not valid.")
    path = _local_path(entry)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if 0 < size <= MAX_CHEAT_BYTES:
        return path
    errors = []
    data = b""
    for url in _file_urls(src, fmt, name):
        try:
            data = _http_get(url, MAX_CHEAT_BYTES, timeout=DOWNLOAD_TIMEOUT)
        except CheatsError as exc:
            errors.append(str(exc))
            continue
        if data:
            break
    if not data:
        detail = (" " + errors[-1]) if errors else ""
        raise CheatsError("Could not download %s from GitHub.%s" % (name[:80], detail))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".%s.part" % uuid.uuid4().hex[:8]
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise CheatsError("Could not save %s on this PC: %s" % (name[:80], exc)) from exc
    return path


def info(entry):
    """Read the cheat names and descriptions from a JSON or SHN cheat file."""
    path = ensure_local(entry)
    with open(path, "rb") as handle:
        raw = handle.read(MAX_CHEAT_BYTES + 1)
    base = {
        "file": entry["file"], "source": entry["source"], "sourceName": entry.get("sourceName") or "",
        "format": entry["format"], "version": entry.get("version") or "", "titleId": entry.get("titleId") or "",
        "game": entry.get("game") or "", "locked": False, "message": "", "process": "",
        "credits": [], "mods": [],
    }
    if entry["format"] == "mc4":
        base["locked"] = True
        base["message"] = (
            "MC4 cheat files are encrypted, so the cheat names cannot be read on this PC. "
            "Send the file and turn cheats on in the Cheats menu on the PS5."
        )
        return base
    text = raw.decode("utf-8", "replace").lstrip("\ufeff")
    if entry["format"] == "json":
        try:
            root = json.loads(text)
        except ValueError as exc:
            raise CheatsError("%s is not valid JSON. The file may be broken in the cheat repository." % entry["file"]) from exc
        if not isinstance(root, dict):
            raise CheatsError("%s is not a GoldHEN cheat file." % entry["file"])
        mods = []
        for mod in root.get("mods") or []:
            if isinstance(mod, dict):
                mods.append({
                    "name": str(mod.get("name") or "")[:200],
                    "description": str(mod.get("description") or "")[:400],
                })
        credits = [str(item)[:80] for item in (root.get("credits") or []) if isinstance(item, (str, int, float))]
        base.update({
            "game": str(root.get("name") or base["game"])[:160],
            "titleId": str(root.get("id") or base["titleId"])[:16],
            "version": str(root.get("version") or base["version"])[:32],
            "process": str(root.get("process") or "")[:80],
            "credits": credits[:12],
            "mods": mods[:500],
        })
        return base
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CheatsError("%s is not valid XML. The file may be broken in the cheat repository." % entry["file"]) from exc
    if str(root.tag).lower() != "trainer":
        raise CheatsError("%s is not an SHN trainer file." % entry["file"])
    mods = []
    for node in root.findall("Cheat"):
        mods.append({
            "name": str(node.get("Text") or "")[:200],
            "description": str(node.get("Description") or "")[:400],
        })
    base.update({
        "game": str(root.get("Game") or base["game"])[:160],
        "process": str(root.get("Process") or "")[:80],
        "credits": [str(root.get("Moder"))[:80]] if root.get("Moder") else [],
        "mods": mods[:500],
    })
    return base


def _walk_cheats(client, root, depth, limit=None):
    """Return (files kept, total files found). The folder can hold thousands of files."""
    if limit is None:
        limit = MAX_LIST_FILES
    out = []
    total = 0
    try:
        entries = client.listdir(root)
    except ftpclient.FTPError as exc:
        if "550" in str(exc):
            return out, total
        raise
    for item in entries:
        if item.get("dir"):
            if depth > 1:
                sub, sub_total = _walk_cheats(client, item["path"], depth - 1, max(0, limit - len(out)))
                out.extend(sub)
                total += sub_total
        else:
            total += 1
            if len(out) < limit:
                out.append({
                    "path": item["path"],
                    "name": item["name"],
                    "size": int(item.get("size") or 0),
                    "modified": item.get("modified") or "",
                })
    return out, total


def list_ps5(cfg):
    """List the cheat files in the running HEN's cheat folder."""
    hen = detect_hen(cfg)
    out = {"ok": True, "hen": hen, "root": hen["root"], "files": [], "total": 0, "truncated": False, "error": ""}
    if not hen["id"]:
        out["error"] = "No known HEN was found on the PS5. Turn nexHEN, etaHEN or OnionHEN on, then press Refresh."
        return out
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            files, total = _walk_cheats(client, hen["root"], 2)
    except ftpclient.FTPError as exc:
        out["error"] = str(exc)
        return out
    files.sort(key=lambda item: item["path"].lower())
    out["files"] = files
    out["total"] = total
    out["truncated"] = total > len(files)
    return out


def remove(cfg, path):
    """Remove one cheat file from the running HEN's cheat folder. A PC copy is saved first."""
    hen = detect_hen(cfg)
    if hen["conflict"]:
        raise CheatsError("More than one HEN process is running. Stop the extra HEN, then try again.")
    if not hen["id"]:
        raise CheatsError("No known HEN was found on the PS5 (nexHEN, etaHEN or OnionHEN). Turn it on, then try again.")
    target = ftpclient.norm(str(path or ""))
    root = hen["root"].rstrip("/") + "/"
    if not target.startswith(root):
        raise CheatsError("Only cheat files inside %s can be removed." % hen["root"])
    name = posixpath.basename(target)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in FORMATS:
        raise CheatsError("Only cheat files (.json, .shn or .mc4) can be removed.")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = ""
    with ftpclient.PS5FTP(cfg, timeout=20) as client:
        size = client.remote_size(target)
        if size is None:
            raise CheatsError("%s is not in the cheats folder on the PS5." % name)
        if 0 < size <= MAX_CHEAT_BYTES:
            bpath = os.path.join(settings.BACKUP_DIR, "cheats", "%s-ps5-%s" % (stamp, name))
            os.makedirs(os.path.dirname(bpath), exist_ok=True)
            client.download(target, bpath)
            backup = os.path.relpath(bpath, settings.DATA_DIR).replace("\\", "/")
        client.delete(target)
    tail = " A copy stays on this PC in data/backups/cheats." if backup else ""
    return {"ok": True, "message": "Removed %s from the PS5 cheats folder.%s" % (name, tail), "backup": backup}


def send(cfg, files, title_id="", installed_version="", force=False):
    """Download the chosen cheat files and copy them to the running HEN's cheat folder."""
    title_id = str(title_id or "").strip().upper()
    installed_version = str(installed_version or "").strip()
    if not isinstance(files, list) or not files:
        raise CheatsError("Pick at least one cheat file to send.")
    if len(files) > MAX_SEND_FILES:
        raise CheatsError("Send at most %d cheat files at one time." % MAX_SEND_FILES)
    if title_id and not TITLE_RE.match(title_id):
        raise CheatsError("The title ID %s is not valid." % title_id[:20])
    index = {(item["source"], item["format"], item["file"]): item for item in load_index()["entries"]}
    picked = []
    seen = set()
    for raw in files:
        if not isinstance(raw, dict):
            raise CheatsError("The cheat file list is not valid.")
        key = (str(raw.get("source") or ""), str(raw.get("format") or ""), str(raw.get("file") or ""))
        entry = index.get(key)
        if not entry:
            raise CheatsError("The cheat file %s is not in the cheat list. Press Refresh list and try again." % key[2][:80])
        if key in seen:
            continue
        seen.add(key)
        if title_id and entry["titleId"] != title_id:
            raise CheatsError("%s is a cheat file for %s, not for %s." % (entry["file"], entry["titleId"], title_id))
        state = version_state(entry["version"], installed_version)
        if state in ("other", "unknown") and not force:
            if state == "other":
                raise CheatsError(
                    "%s is for game version %s, but the installed version is %s. Pick a file for the installed "
                    "version, or tick Show and allow other versions." % (entry["file"], entry["version"], installed_version)
                )
            raise CheatsError(
                "The installed version of %s is not known. Pick the game again, or tick Show and allow other versions."
                % entry["titleId"]
            )
        picked.append(entry)
    hen = detect_hen(cfg)
    if hen["conflict"]:
        raise CheatsError("More than one HEN process is running. Stop the extra HEN, then try again.")
    if not hen["id"]:
        raise CheatsError(
            "No known HEN was found on the PS5 (nexHEN, etaHEN or OnionHEN). Turn the HEN on, then try again."
        )
    stamp = time.strftime("%Y%m%d-%H%M%S")
    sent = []
    with ftpclient.PS5FTP(cfg, timeout=30) as client:
        for entry in picked:
            local = ensure_local(entry)
            try:
                with open(local, "rb") as handle:
                    data = handle.read(MAX_CHEAT_BYTES + 1)
            except OSError as exc:
                raise CheatsError("Could not read the saved cheat file %s on this PC: %s" % (entry["file"], exc)) from exc
            if not data or len(data) > MAX_CHEAT_BYTES:
                raise CheatsError("The cheat file %s is empty or too large." % entry["file"])
            remote = remote_path(hen["id"], entry)
            backup = ""
            old_size = client.remote_size(remote)
            if old_size is not None:
                bpath = os.path.join(
                    settings.BACKUP_DIR, "cheats",
                    "%s-%s-%s" % (stamp, entry["source"], entry["file"]),
                )
                os.makedirs(os.path.dirname(bpath), exist_ok=True)
                try:
                    client.download(remote, bpath)
                except ftpclient.FTPError as exc:
                    raise CheatsError("Could not keep a copy of the old %s before replacing it: %s" % (entry["file"], exc)) from exc
                if os.path.getsize(bpath) != old_size:
                    raise CheatsError("The copy of the old %s saved on this PC does not match its size on the PS5. Nothing was sent." % entry["file"])
                backup = os.path.relpath(bpath, settings.DATA_DIR).replace("\\", "/")
            try:
                client.upload(local, remote, ensure_parent=True)
                size = client.remote_size(remote)
                if size != len(data):
                    raise CheatsError("The file size on the PS5 does not match after the upload.")
                back = client.download_bytes(remote, limit=len(data) + 1)
                if hashlib.sha256(back).digest() != hashlib.sha256(data).digest():
                    raise CheatsError("The file read back from the PS5 does not match the cheat file.")
            except Exception as exc:
                # Leave the console as it was: put the old file back, or remove the new one.
                try:
                    if backup:
                        client.upload(os.path.join(settings.DATA_DIR, backup), remote)
                    else:
                        client.delete(remote)
                except Exception:
                    pass
                if isinstance(exc, CheatsError):
                    raise
                raise CheatsError("Could not send %s to the PS5: %s" % (entry["file"], exc)) from exc
            sent.append({
                "source": entry["source"],
                "sourceName": entry["sourceName"],
                "format": entry["format"],
                "file": entry["file"],
                "titleId": entry["titleId"],
                "version": entry["version"],
                "game": entry["game"],
                "remote": remote,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "backup": backup,
                "replaced": bool(backup),
            })
    count = len(sent)
    game = picked[0]["game"]
    version_text = (" " + installed_version) if installed_version else ""
    message = "Sent %d cheat file%s for %s (%s%s) to %s on the PS5." % (
        count, "" if count == 1 else "s", game, picked[0]["titleId"], version_text,
        HEN_CHEATS[hen["id"]]["root"],
    )
    return {
        "ok": True,
        "sent": sent,
        "hen": {"id": hen["id"], "label": hen["label"], "root": HEN_CHEATS[hen["id"]]["root"], "how": hen["how"]},
        "titleId": picked[0]["titleId"],
        "version": installed_version,
        "game": game,
        "message": message,
        "steps": steps(hen["id"], picked[0]["titleId"], installed_version),
    }
