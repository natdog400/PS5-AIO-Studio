"""Game patch XML files for PS5 games: find them by title ID and send them to the PS5.

Patch files use the PS-Game-Patch format:

    <Patch>
      <TitleID><ID>PPSA...</ID></TitleID>
      <Metadata Name="..." AppVer="01.000.000" AppElf="eboot.bin">
        <PatchList><Line Type="bytes" Address="0x..." Value="..."/></PatchList>
      </Metadata>
    </Patch>

Sources:
  - illusionyy/PS-Game-Patch: release patch1.zip, folder patches/xml_prospero
  - ZiZc3/VI-Patch: src/PPSA38500.xml

On the PS5:
  OnionHEN         /data/OnionHEN/patches/xml/<TITLE_ID>.xml
  PS Patch System  /data/user/patches/xml_prospero/<TITLE_ID>.xml

The XML file carries its own AppVer rules. The HEN checks the game version
before it applies a line. The app shows the versions named in the file so the
user can pick the right one.
"""

import hashlib
import io
import json
import os
import posixpath
import re
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile

from . import __version__, cheats, ftpclient, settings

USER_AGENT = "PS5AIOStudio/" + __version__
REPO_GAME_PATCH = "illusionyy/PS-Game-Patch"
GAME_PATCH_RELEASE_API = "https://api.github.com/repos/%s/releases/latest" % REPO_GAME_PATCH
VI_PATCH_REPO = "ZiZc3/VI-Patch"
VI_PATCH_URL = "https://raw.githubusercontent.com/%s/main/src/PPSA38500.xml" % VI_PATCH_REPO
INDEX_TTL = 6 * 60 * 60
MAX_PATCH_BYTES = 2 * 1024 * 1024
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_INDEX_BYTES = 1024 * 1024
HTTP_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 90

XML_RE = re.compile(r"^[A-Z]{4}\d{5}\.xml\Z", re.I)
GAME_PATCH_PREFIX = "patches/xml_prospero/"

SOURCES = (
    {"id": "ps-game-patch", "name": "PS-Game-Patch", "repo": REPO_GAME_PATCH,
     "url": "https://github.com/" + REPO_GAME_PATCH,
     "note": "patch1.zip, patches/xml_prospero"},
    {"id": "vi-patch", "name": "VI-Patch", "repo": VI_PATCH_REPO,
     "url": "https://github.com/" + VI_PATCH_REPO,
     "note": "src/PPSA38500.xml"},
)
SOURCE_BY_ID = {item["id"]: item for item in SOURCES}

TARGETS = {
    "onionhen": {"id": "onionhen", "label": "OnionHEN", "root": "/data/OnionHEN/patches/xml"},
    "ps-patch-system": {"id": "ps-patch-system", "label": "PS Patch System", "root": "/data/user/patches/xml_prospero"},
}
TARGET_ORDER = ("onionhen", "ps-patch-system")


class PatchesError(Exception):
    pass


# -- small helpers -----------------------------------------------------------

def _short(url):
    return str(url or "").split("://", 1)[-1][:120]


def _http_get(url, limit, timeout=HTTP_TIMEOUT, accept="application/json, text/plain, */*"):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = res.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise PatchesError("GitHub answered HTTP %s for %s." % (exc.code, _short(url))) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise PatchesError("Cannot reach GitHub (%s). [%s]" % (_short(url), reason)) from exc
    if len(data) > limit:
        raise PatchesError("%s is larger than %d KB." % (_short(url), limit // 1024))
    return data


def _patches_dir():
    return os.path.join(settings.DATA_DIR, "patches")


def index_path():
    return os.path.join(_patches_dir(), "index.json")


def _xml_cache_path(source, name):
    return os.path.join(_patches_dir(), "xml", source, name)


def _write_zip(path, data):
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
        raise PatchesError("Could not save patch1.zip on this PC: %s" % exc) from exc


def _write_cached_xml(source, name, data):
    path = _xml_cache_path(source, name)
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
        raise PatchesError("Could not save %s on this PC: %s" % (name, exc)) from exc


def sources():
    return [
        {"id": item["id"], "name": item["name"], "repo": item["repo"], "url": item["url"], "note": item["note"]}
        for item in SOURCES
    ]


# -- XML parsing -------------------------------------------------------------

def parse_patch_xml(data, name=""):
    """Read title IDs, metadata names and AppVer values from one patch XML file."""
    label = name or "The patch file"
    if isinstance(data, bytes):
        if len(data) > MAX_PATCH_BYTES:
            raise PatchesError("%s is larger than %d KB." % (label, MAX_PATCH_BYTES // 1024))
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise PatchesError("%s is not UTF-8 text." % label) from exc
    else:
        text = str(data or "").lstrip("\ufeff")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise PatchesError("%s has an XML document type, which is not allowed." % label)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise PatchesError("%s is not valid XML: %s" % (label, exc)) from exc
    if str(root.tag) != "Patch":
        raise PatchesError("%s is not a Patch XML file (root tag %s)." % (label, root.tag))
    ids = []
    for node in root.findall("TitleID/ID"):
        tid = (node.text or "").strip().upper()
        if cheats.TITLE_RE.match(tid) and tid not in ids:
            ids.append(tid)
    metas = []
    for node in root.findall("Metadata"):
        appver = (node.get("AppVer") or "").strip()
        versions = [part.strip() for part in re.split(r"[,;]", appver) if part.strip()]
        metas.append({
            "name": (node.get("Name") or "").strip()[:120],
            "title": (node.get("Title") or "").strip()[:120],
            "author": (node.get("Author") or "").strip()[:80],
            "patchVer": (node.get("PatchVer") or "").strip()[:20],
            "appVer": versions,
            "note": (node.get("Note") or "").strip()[:300],
            "lines": len(node.findall("PatchList/Line")),
        })
    if not ids:
        raise PatchesError("%s has no title ID." % label)
    if not metas:
        raise PatchesError("%s has no patches." % label)
    versions = sorted({v for item in metas for v in item["appVer"] if v})
    return {"titleIds": ids, "patches": metas, "versions": versions}


# -- sources -----------------------------------------------------------------

def _github_json(url):
    data = _http_get(url, MAX_INDEX_BYTES, HTTP_TIMEOUT, accept="application/vnd.github+json")
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except ValueError as exc:
        raise PatchesError("GitHub sent an answer that is not JSON.") from exc


def _fetch_game_patch():
    """Get patch1.zip (reuse the saved copy when its SHA-256 still matches the release)."""
    rel = _github_json(GAME_PATCH_RELEASE_API)
    if not isinstance(rel, dict):
        raise PatchesError("GitHub sent an unexpected answer for the PS-Game-Patch release.")
    asset = next(
        (a for a in (rel.get("assets") or []) if str(a.get("name") or "") == "patch1.zip"), None
    )
    if not asset or not asset.get("browser_download_url"):
        raise PatchesError("The PS-Game-Patch release has no patch1.zip file.")
    expected = str(asset.get("digest") or "").lower().replace("sha256:", "").strip()
    zip_path = os.path.join(_patches_dir(), "patch1.zip")
    data = None
    try:
        if os.path.isfile(zip_path) and 0 < os.path.getsize(zip_path) <= MAX_ZIP_BYTES:
            with open(zip_path, "rb") as handle:
                saved = handle.read()
            if not expected or hashlib.sha256(saved).hexdigest() == expected:
                data = saved
    except OSError:
        data = None
    if data is None:
        data = _http_get(asset["browser_download_url"], MAX_ZIP_BYTES, DOWNLOAD_TIMEOUT)
        actual = hashlib.sha256(data).hexdigest()
        if expected and actual != expected:
            raise PatchesError("patch1.zip does not match the SHA-256 from GitHub. It was not used. Try again later.")
        _write_zip(zip_path, data)
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                name = info.filename
                if not name.startswith(GAME_PATCH_PREFIX) or not name.lower().endswith(".xml"):
                    continue
                base = posixpath.basename(name)
                stem, ext = posixpath.splitext(base)
                base = stem.upper() + ext.lower()
                if not XML_RE.match(base) or info.file_size > MAX_PATCH_BYTES:
                    continue
                files[base] = archive.read(info)
    except zipfile.BadZipFile as exc:
        raise PatchesError("patch1.zip from GitHub is not a valid zip file.") from exc
    if not files:
        raise PatchesError("patch1.zip has no PS5 XML files in %s." % GAME_PATCH_PREFIX)
    return {
        "release": str(rel.get("tag_name") or ""), "sha256": hashlib.sha256(data).hexdigest(),
        "files": files,
    }


def _fetch_vi_patch():
    data = _http_get(VI_PATCH_URL, MAX_PATCH_BYTES, 30)
    return {"release": "main", "sha256": hashlib.sha256(data).hexdigest(), "files": {"PPSA38500.xml": data}}


FETCHERS = {"ps-game-patch": _fetch_game_patch, "vi-patch": _fetch_vi_patch}


def _entry(source, name, parsed, data):
    src = SOURCE_BY_ID[source]
    return {
        "source": source, "sourceName": src["name"], "file": name,
        "titleIds": parsed["titleIds"], "versions": parsed["versions"],
        "patches": parsed["patches"], "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "url": src["url"],
    }


def _valid_entry(entry):
    if not isinstance(entry, dict):
        return False
    if entry.get("source") not in SOURCE_BY_ID or not XML_RE.match(str(entry.get("file") or "")):
        return False
    if not isinstance(entry.get("titleIds"), list) or not entry["titleIds"]:
        return False
    if not isinstance(entry.get("patches"), list) or not isinstance(entry.get("versions"), list):
        return False
    return all(isinstance(tid, str) and cheats.TITLE_RE.match(tid) for tid in entry["titleIds"])


# -- index -------------------------------------------------------------------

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
    os.makedirs(_patches_dir(), exist_ok=True)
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
    """Return the merged patch index. Reads GitHub when the cache is old or refresh is on."""
    cached = _read_index_cache()
    if cached and not refresh and time.time() - cached["time"] < INDEX_TTL:
        return {"ok": True, "entries": cached["entries"], "time": cached["time"],
                "cached": True, "stale": False, "errors": []}
    fresh = {}
    errors = []
    for source in ("ps-game-patch", "vi-patch"):
        try:
            result = FETCHERS[source]()
        except PatchesError as exc:
            errors.append("%s: %s" % (SOURCE_BY_ID[source]["name"], exc))
            continue
        except Exception as exc:  # keep the other source when one fails
            errors.append("%s: %s" % (SOURCE_BY_ID[source]["name"], exc))
            continue
        rows = []
        for name, data in sorted(result["files"].items()):
            try:
                parsed = parse_patch_xml(data, name)
            except PatchesError as exc:
                errors.append("%s: %s" % (SOURCE_BY_ID[source]["name"], exc))
                continue
            _write_cached_xml(source, name, data)
            rows.append(_entry(source, name, parsed, data))
        if rows:
            fresh[source] = rows
    entries = []
    for source in ("ps-game-patch", "vi-patch"):
        if source in fresh:
            entries.extend(fresh[source])
        elif cached:
            # Keep the saved rows of a source that failed now, so its titles do not vanish.
            kept = [entry for entry in cached["entries"] if entry["source"] == source]
            entries.extend(kept)
            if kept and not any(error.startswith(SOURCE_BY_ID[source]["name"] + ":") for error in errors):
                errors.append("%s: the list could not be read now, saved rows are shown." % SOURCE_BY_ID[source]["name"])
    if fresh:
        entries.sort(key=lambda item: (item["file"], item["source"]))
        stamp = time.time()
        _write_index_cache(stamp, entries)
        return {"ok": True, "entries": entries, "time": stamp, "cached": False,
                "stale": False, "errors": errors}
    if cached:
        return {"ok": True, "entries": cached["entries"], "time": cached["time"],
                "cached": True, "stale": True, "errors": errors}
    detail = (" " + errors[0]) if errors else ""
    raise PatchesError(
        "Could not reach the patch lists on GitHub. Check the internet connection on this PC, then "
        "press Refresh list." + detail
    )


def ensure_local(entry):
    """Return the path of the saved XML file for one index entry."""
    source = entry.get("source")
    name = entry.get("file")
    if source not in SOURCE_BY_ID or not XML_RE.match(str(name or "")):
        raise PatchesError("The patch file name is not valid.")
    path = _xml_cache_path(source, name)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if not 0 < size <= MAX_PATCH_BYTES:
        raise PatchesError(
            "The patch file %s is not saved on this PC now. Press Refresh list, then try again." % name
        )
    return path


# -- versions ----------------------------------------------------------------

def version_state(versions, installed_version):
    """How a patch file fits the installed game version.

    'any'     the file has AppVer "mask" or no AppVer at all
    'match'   the installed version is one of the AppVer values
    'other'   the file has AppVer values for other game versions
    'unknown' the installed version is not known
    """
    values = [str(v).strip() for v in (versions or []) if str(v).strip()]
    if not values:
        return "any"
    if any(v.lower() == "mask" for v in values):
        return "any"
    if not str(installed_version or "").strip():
        return "unknown"
    have = cheats.version_parts(installed_version)
    for value in values:
        if cheats.version_parts(value) == have:
            return "match"
    return "other"


# -- PS5 side: installed games -----------------------------------------------

def context(cfg):
    """Installed PS5 games with versions, and the running game."""
    notes = []
    titles = {}
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            titles = cheats._read_titles(client)
    except ftpclient.FTPError as exc:
        notes.append("PS5 FTP: %s" % exc)
    library = cheats._dumper_library(cfg)
    running = []
    if library:
        for item in library.get("titles") or []:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("titleId") or "").strip().upper()
            if not cheats.TITLE_RE.match(tid):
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
        notes.append("The App Dumper is off, so the app cannot see which game is running. Pick the game below.")
    keep = {}
    for tid, row in titles.items():
        if not tid.startswith("PPSA"):
            continue  # the patch folders are for PS5 titles (PPSA...)
        row["isPs4"] = False
        row.setdefault("isRunning", False)
        if not row["title"]:
            row["title"] = tid
        keep[tid] = row
    order = sorted(keep.values(), key=lambda row: (not row["isRunning"], row["title"].lower(), row["titleId"]))
    return {"ok": True, "titles": order, "running": running, "dumperOnline": bool(library), "notes": notes}


# -- PS5 side: patch folders -------------------------------------------------

def _dir_exists(client, path):
    try:
        client.listdir(path)
        return True
    except ftpclient.FTPError:
        return False


def _choose_target(client, target):
    """Return (target meta, how). Auto: OnionHEN folder, then PS Patch System folder, then OnionHEN."""
    if target in TARGETS:
        return TARGETS[target], "picked"
    if _dir_exists(client, TARGETS["onionhen"]["root"]):
        return TARGETS["onionhen"], "found"
    if _dir_exists(client, TARGETS["ps-patch-system"]["root"]):
        return TARGETS["ps-patch-system"], "found"
    return TARGETS["onionhen"], "default"


def steps(target_id, title_id="", file_name=""):
    """Exact steps to turn a sent patch file on in the HEN on the PS5."""
    game = (" for %s" % title_id) if title_id else ""
    if target_id == "ps-patch-system":
        return [
            "Start the game%s, or close it and start it again. PS Patch System reads /data/user/patches/xml_prospero when a game starts." % game,
            "Open the PS Patch System menu on the PS5 and pick the patch entries you want for %s." % (title_id or "the game"),
            "Only one patch file is used for a title ID. Send a new file to replace the old one on the PS5.",
        ]
    return [
        "Start the game%s, or keep it running. OnionHEN reads /data/OnionHEN/patches/xml by itself." % game,
        "Open the OnionHEN patches menu on the PS5 and turn the patch entries on or off.",
        "OnionHEN checks the AppVer value first. If the file has no patch for the installed game version, nothing is applied.",
    ]


def _backup_path(stamp, target_id, title_id):
    return os.path.join(settings.BACKUP_DIR, "patches", "%s-%s-%s.xml" % (stamp, target_id, title_id))


def send(cfg, source, file, title_id, installed_version="", target="auto"):
    """Copy one patch XML file to the PS5 patch folder of the chosen HEN."""
    source = str(source or "").strip()
    file = str(file or "").strip()
    title_id = str(title_id or "").strip().upper()
    installed_version = str(installed_version or "").strip()
    target = str(target or "auto").strip().lower() or "auto"
    if target not in ("auto",) + TARGET_ORDER:
        raise PatchesError("Pick OnionHEN, PS Patch System or Auto for the patch folder.")
    if source not in SOURCE_BY_ID or not XML_RE.match(file):
        raise PatchesError("The patch file name is not valid.")
    if not cheats.TITLE_RE.match(title_id) or not title_id.startswith("PPSA"):
        raise PatchesError("Pick a PS5 game first. The title ID %s is not valid." % title_id[:20])
    data = load_index()
    entry = next(
        (item for item in data["entries"] if item["source"] == source and item["file"] == file), None
    )
    if not entry:
        raise PatchesError("The patch file %s is not in the patch list. Press Refresh list and try again." % file[:80])
    if title_id not in entry["titleIds"]:
        raise PatchesError(
            "%s is a patch file for %s, not for %s." % (file, ", ".join(entry["titleIds"][:4]), title_id)
        )
    local = ensure_local(entry)
    try:
        with open(local, "rb") as handle:
            data = handle.read(MAX_PATCH_BYTES + 1)
    except OSError as exc:
        raise PatchesError("Could not read the saved patch file %s on this PC: %s" % (file, exc)) from exc
    if not data or len(data) > MAX_PATCH_BYTES:
        raise PatchesError("The patch file %s is empty or too large." % file)
    parsed = parse_patch_xml(data, file)
    if title_id not in parsed["titleIds"]:
        raise PatchesError("%s has no data for %s." % (file, title_id))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with ftpclient.PS5FTP(cfg, timeout=30) as client:
        chosen, how = _choose_target(client, target)
        remote = chosen["root"] + "/" + title_id + ".xml"
        backup = ""
        old_size = client.remote_size(remote)
        if old_size is not None:
            bpath = _backup_path(stamp, chosen["id"], title_id)
            os.makedirs(os.path.dirname(bpath), exist_ok=True)
            try:
                client.download(remote, bpath)
            except ftpclient.FTPError as exc:
                raise PatchesError(
                    "Could not keep a copy of the old %s.xml before replacing it: %s" % (title_id, exc)
                ) from exc
            if os.path.getsize(bpath) != old_size:
                raise PatchesError(
                    "The copy of the old %s.xml saved on this PC does not match its size on the PS5. Nothing was sent."
                    % title_id
                )
            backup = os.path.relpath(bpath, settings.DATA_DIR).replace("\\", "/")
        try:
            client.upload(local, remote, ensure_parent=True)
            size = client.remote_size(remote)
            if size != len(data):
                raise PatchesError("The file size on the PS5 does not match after the upload.")
            back = client.download_bytes(remote, limit=len(data) + 1)
            if hashlib.sha256(back).digest() != hashlib.sha256(data).digest():
                raise PatchesError("The file read back from the PS5 does not match the patch file.")
        except Exception as exc:
            # Leave the console as it was: put the old file back, or remove the new one.
            try:
                if backup:
                    client.upload(os.path.join(settings.DATA_DIR, backup), remote)
                else:
                    client.delete(remote)
            except Exception:
                pass
            if isinstance(exc, PatchesError):
                raise
            raise PatchesError("Could not send %s to the PS5: %s" % (file, exc)) from exc
    if how == "found":
        where = "The %s folder was found on the PS5." % chosen["root"]
    elif how == "default":
        where = "No patch folder was found, so OnionHEN was used and %s is made now." % chosen["root"]
    else:
        where = ""
    names = [item.get("name") or "" for item in entry.get("patches") or []][:4]
    message = "Sent %s for %s to %s on the PS5 (%d patch%s in the file)." % (
        file, title_id, chosen["root"], len(entry.get("patches") or []),
        "" if len(entry.get("patches") or []) == 1 else "es",
    )
    if where:
        message += " " + where
    if backup:
        message += " The old file is saved on this PC in data/backups/patches."
    return {
        "ok": True,
        "sent": {
            "source": source, "sourceName": SOURCE_BY_ID[source]["name"], "file": file,
            "titleId": title_id, "version": installed_version, "versions": entry.get("versions") or [],
            "remote": remote, "target": chosen["id"], "targetLabel": chosen["label"], "how": how,
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "backup": backup, "replaced": bool(backup),
            "patches": names,
        },
        "titleId": title_id,
        "version": installed_version,
        "message": message,
        "steps": steps(chosen["id"], title_id, file),
    }


def list_ps5(cfg):
    """List the patch XML files in both PS5 patch folders."""
    out = {"ok": True, "files": [], "targets": [], "error": ""}
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            for target_id in TARGET_ORDER:
                meta = TARGETS[target_id]
                item = {"id": meta["id"], "label": meta["label"], "root": meta["root"], "exists": False, "files": []}
                try:
                    entries = client.listdir(meta["root"])
                except ftpclient.FTPError:
                    entries = []
                else:
                    item["exists"] = True
                    for entry in entries:
                        if entry.get("dir"):
                            continue
                        name = entry.get("name") or ""
                        if not name.lower().endswith(".xml"):
                            continue
                        item["files"].append({
                            "name": name, "path": entry["path"], "size": int(entry.get("size") or 0),
                            "modified": entry.get("modified") or "",
                            "target": meta["id"], "targetLabel": meta["label"],
                        })
                out["targets"].append(item)
                out["files"].extend(item["files"])
    except ftpclient.FTPError as exc:
        out["error"] = str(exc)
    out["files"].sort(key=lambda row: row["path"].lower())
    return out


def remove(cfg, path):
    """Remove one patch XML file from a PS5 patch folder. A PC copy is saved first."""
    target = ftpclient.norm(str(path or ""))
    meta = None
    for target_id in TARGET_ORDER:
        root = TARGETS[target_id]["root"].rstrip("/") + "/"
        if target.startswith(root):
            meta = TARGETS[target_id]
            break
    if not meta:
        raise PatchesError(
            "Only patch files inside /data/OnionHEN/patches/xml or /data/user/patches/xml_prospero can be removed."
        )
    name = posixpath.basename(target)
    if not XML_RE.match(name) or ".." in str(path or ""):
        raise PatchesError("Only patch XML files (.xml with a title ID name) can be removed.")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = ""
    with ftpclient.PS5FTP(cfg, timeout=20) as client:
        size = client.remote_size(target)
        if size is None:
            raise PatchesError("%s is not in %s on the PS5." % (name, meta["root"]))
        if 0 < size <= MAX_PATCH_BYTES:
            bpath = os.path.join(
                settings.BACKUP_DIR, "patches", "%s-ps5-%s-%s" % (stamp, meta["id"], name)
            )
            os.makedirs(os.path.dirname(bpath), exist_ok=True)
            client.download(target, bpath)
            backup = os.path.relpath(bpath, settings.DATA_DIR).replace("\\", "/")
        client.delete(target)
    tail = " A copy stays on this PC in data/backups/patches." if backup else ""
    return {
        "ok": True, "message": "Removed %s from %s on the PS5.%s" % (name, meta["root"], tail),
        "backup": backup,
    }
