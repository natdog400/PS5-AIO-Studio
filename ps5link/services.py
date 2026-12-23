"""Companion payload services on the PS5: probes, ShadowMountPlus API, nanoDNS, plugins.

Every network service uses only plain HTTP on the ports the payloads use by
default (from each project's README or source):

  ShadowMountPlus  HTTP/JSON API v1   port 10101  (POST /api/v1/...)
  Elf Arsenal      web UI             port 6969
  Payload Manager  web dashboard      port 8084
  ezRemote Server  package stream     port 6701
  PS5-Suite        web UI             port 17382
  Web file manager web UI             port 8888
  Y2JB payload API HTTP API           port 47291
  Garlic SaveMgr   web UI             port 8082
  ps5-exporter     Prometheus metrics port 9100

ShadowMountPlus has no login. The page shows that note before it opens links.
The client never calls the uninstall or delete routes.
"""

import json
import os
import posixpath
import re
import socket
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import __version__, ftpclient, pkg, settings, shell

SM_PORT = 10101
SM_TIMEOUT = 4.0
TITLE_ID_RE = re.compile(r"^[A-Z]{4}\d{5}$")
NANODNS_DIR = "/data/nanodns"
NANODNS_INI = NANODNS_DIR + "/nanodns.ini"
NANODNS_LOG = NANODNS_DIR + "/nanodns.log"
NANODNS_MAX_BYTES = 128 * 1024
PLUGIN_ROOTS = ("/data/etaHEN/plugins", "/data/etaHEN/game_plugins")
NEXHEN_PKGS_DIR = "/data/nexHEN/pkgs"

# Default nanoDNS config, copied from the nanoDNS README (drakmor/nanoDNS).
NANODNS_TEMPLATE = """[general]
log=/data/nanodns/nanodns.log
debug=0
quiet=0
bind=127.0.0.1
bind6=::1

[upstream]
server=1.1.1.1
server=8.8.8.8
timeout_ms=1500

[overrides]
*.playstation.com=0.0.0.0
*.playstation.net=0.0.0.0
playstation.com=0.0.0.0
playstation.net=0.0.0.0

[exceptions]
feature.api.playstation.com
post.net.playstation.net
"""

COMPANION_SERVICES = (
    {"id": "shadowmountplus", "name": "ShadowMountPlus API", "port": SM_PORT,
     "note": "Mount library API and web page. No login."},
    {"id": "elfarsenal", "name": "Elf Arsenal", "port": 6969,
     "note": "All-in-one stack: kstuff-lite, ShadowMountPlus, cheats, saves, fan and nanoDNS."},
    {"id": "payloadmanager", "name": "Payload Manager", "port": 8084,
     "note": "Web dashboard to start and manage payloads."},
    {"id": "ezremote", "name": "ezRemote Server", "port": 6701,
     "note": "Streams packages into the console installer."},
    {"id": "ps5suite", "name": "PS5-Suite web UI", "port": 17382,
     "note": "On-console dashboard from PS5-Suite."},
    {"id": "webfiles", "name": "Web file manager", "port": 8888,
     "note": "Browser file manager on the console."},
    {"id": "y2jb", "name": "Y2JB payload API", "port": 47291,
     "note": "Y2JB Autoloader payload API. No login."},
    {"id": "garlic", "name": "Garlic SaveMgr", "port": 8082,
     "note": "Save manager web page."},
    {"id": "exporter", "name": "ps5-exporter", "port": 9100,
     "note": "Metrics for the Monitor page."},
)

# Process names (as they show in shsrv `ps`) for the running payload list.
PAYLOAD_NAMES = (
    ("nexhen", "nexHEN", "hen", r"nexhen"),
    ("etahen", "etaHEN", "hen", r"etahen"),
    ("onionhen", "OnionHEN", "hen", r"onion[-_]?hen"),
    ("kstuff", "kstuff", "kernel", r"kstuff"),
    ("shadowmountplus", "ShadowMountPlus", "tool", r"shadowmount"),
    ("nanodns", "nanoDNS", "tool", r"nanodns"),
    ("elfarsenal", "Elf Arsenal", "tool", r"elf[-_]?arsenal"),
    ("payloadmanager", "Payload Manager", "manager", r"(pldmgr|payload[-_ ]?manager)"),
    ("ezremote", "ezRemote", "tool", r"ezremote"),
    ("kraken", "Kraken Mount", "tool", r"kraken"),
    ("exporter", "ps5-exporter", "tool", r"ps5[-_]?exporter"),
    ("appdumper", "PS5 App Dumper", "tool", r"(ps5[-_]?app[-_]?dumper|app[-_]?dumper)"),
    ("garlic", "Garlic SaveMgr", "tool", r"garlic"),
    ("ps5suite", "PS5-Suite", "tool", r"ps5[-_]?suite"),
    ("y2jb", "Y2JB", "tool", r"y2jb"),
    ("ftpsrv", "ftpsrv", "service", r"ftpsrv"),
    ("elfldr", "elfldr", "service", r"elfldr"),
    ("shsrv", "shsrv", "service", r"shsrv"),
    ("klogsrv", "klogsrv", "service", r"klogsrv"),
    ("websrv", "websrv", "service", r"websrv"),
)


class ServiceError(Exception):
    pass


def _host(cfg):
    host = str((cfg or {}).get("host") or "").strip()
    if not host:
        raise ServiceError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    return host


def _user_agent():
    return "ProsperoStudio/" + __version__


# -- companion service probes ------------------------------------------------

def _tcp_open(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def _http_get(url, timeout=1.5, limit=65536):
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, res.read(limit)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(limit)
        except Exception:
            body = b""
        return exc.code, body


def probe_companions(cfg, targets=None):
    """Probe the known companion ports in parallel. Returns a list of dicts.

    Slots: id, name, port, up, version, url, note, http (status or 0), error.
    """
    host = _host(cfg)
    entries = list(COMPANION_SERVICES if targets is None else targets)

    def probe(entry):
        port = int(entry["port"])
        row = {
            "id": entry["id"], "name": entry["name"], "port": port, "up": False,
            "version": "", "url": "", "http": 0, "note": entry.get("note") or "", "error": "",
        }
        if not _tcp_open(host, port):
            return row
        if entry["id"] == "shadowmountplus":
            try:
                info = sm_version(dict(cfg or {}, sm_port=port))
            except ServiceError as exc:
                row["error"] = "Port is open, but the ShadowMountPlus API did not answer. [%s]" % exc
                return row
            row["up"] = True
            row["url"] = "http://%s:%d/" % (host, port)
            row["version"] = info.get("version") or ""
            return row
        path = "/metrics" if entry["id"] == "exporter" else "/"
        try:
            status, _body = _http_get("http://%s:%d%s" % (host, port, path))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            row["error"] = "Port is open, but it did not answer HTTP. [%s]" % exc
            return row
        row["up"] = True
        row["http"] = int(status)
        row["url"] = "http://%s:%d/" % (host, port)
        return row

    if not entries:
        return []
    workers = min(12, len(entries))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(probe, entries))


# -- running payloads (shsrv `ps`) -------------------------------------------

def identify_payloads(rows):
    """Group process rows by payload name. Returns [ {id, label, role, pids, cmds} ]."""
    found = {}
    order = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cmd = str(row.get("cmd") or "").strip()
        base = cmd.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if not base:
            continue
        for pid, label, role, pattern in PAYLOAD_NAMES:
            if not re.search(pattern, base):
                continue
            key = pid
            if pid == "kstuff":
                if "lite" in base:
                    label = "kstuff-lite"
                    key = "kstuff-lite"
                elif "-ng" in base or "_ng" in base:
                    label = "kstuff-ng"
                    key = "kstuff-ng"
            if key not in found:
                found[key] = {"id": key, "label": label, "role": role, "pids": [], "cmds": []}
                order.append(key)
            item = found[key]
            try:
                item["pids"].append(int(row.get("pid") or 0))
            except (TypeError, ValueError):
                pass
            if cmd not in item["cmds"]:
                item["cmds"].append(cmd[:120])
            break
    return [found[pid] for pid in order]


def detect_payloads(cfg):
    """Read the shell process list and identify HEN, kstuff and companion payloads."""
    out = {"ok": False, "error": "", "payloads": [], "hen": [], "kstuff": []}
    try:
        rows = shell.list_processes(cfg)
    except shell.ShellError as exc:
        out["error"] = str(exc)
        return out
    payloads = identify_payloads(rows)
    out["ok"] = True
    out["payloads"] = payloads
    out["hen"] = [p["label"] for p in payloads if p["role"] == "hen"]
    out["kstuff"] = [p["label"] for p in payloads if p["role"] == "kernel"]
    return out


# -- ShadowMountPlus HTTP/JSON API v1 ----------------------------------------

def sm_request(cfg, route, payload=None, timeout=SM_TIMEOUT):
    host = _host(cfg)
    port = int((cfg or {}).get("sm_port") or SM_PORT)
    body = json.dumps(payload if payload is not None else {}).encode("utf-8")
    req = urllib.request.Request(
        "http://%s:%d%s" % (host, port, route), data=body, method="POST",
        headers={
            "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": _user_agent(),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(65536)
        except Exception:
            raw = b""
        detail = ""
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(data, dict):
                detail = str(data.get("error") or data.get("message") or "")
        except ValueError:
            detail = raw.decode("utf-8", "replace").strip()[:160]
        raise ServiceError(
            "ShadowMountPlus answered with error %s%s." % (exc.code, (": " + detail) if detail else "")
        ) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ServiceError(
            "Cannot reach ShadowMountPlus at %s:%d. Check that ShadowMountPlus is on and its API "
            "is enabled (port 10101, allow_lan_access for network access). [%s]" % (host, port, exc)
        ) from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ServiceError("The service at %s:%d is not ShadowMountPlus (it sent no JSON)." % (host, port)) from exc
    if not isinstance(data, dict):
        raise ServiceError("ShadowMountPlus sent an unexpected answer.")
    status = data.get("status", 0)
    if status not in (0, None):
        raise ServiceError(str(data.get("error") or "ShadowMountPlus error %s" % status))
    return data


def _check_title_id(title_id):
    text = str(title_id or "").strip().upper()
    if not TITLE_ID_RE.match(text):
        raise ServiceError("Enter a title ID like PPSA12345.")
    return text


def sm_version(cfg):
    data = sm_request(cfg, "/api/v1/version", {})
    return {"api_version": data.get("api_version"), "version": str(data.get("shadowmount_version") or "")}


def _normalize_game(raw):
    if not isinstance(raw, dict):
        return None
    title_id = str(raw.get("title_id") or "").strip().upper()
    source_type = str(raw.get("source_type") or "").strip().lower()
    mounted = bool(raw.get("mounted"))
    available = bool(raw.get("source_available", True))
    return {
        "title_id": title_id,
        "name": str(raw.get("title_name") or raw.get("name") or title_id or "Unknown title"),
        "version": str(raw.get("version") or ""),
        "platform": str(raw.get("platform") or ""),
        "source_type": source_type,
        "image_type": str(raw.get("image_type") or ""),
        "path": str(raw.get("path") or ""),
        "mounted": mounted,
        "installed": bool(raw.get("installed")),
        "source_available": available,
        "can_mount": bool(raw.get("can_mount", source_type in ("folder", "image")))
        and source_type in ("folder", "image") and available and not mounted,
        "can_unmount": mounted and bool(raw.get("managed", True)),
    }


def sm_games(cfg):
    data = sm_request(cfg, "/api/v1/games", {})
    rows = []
    for raw in data.get("games") or []:
        row = _normalize_game(raw)
        if row and row["title_id"]:
            rows.append(row)
    rows.sort(key=lambda item: (item["name"].lower(), item["title_id"]))
    return {"count": len(rows), "games": rows}


def sm_images(cfg):
    data = sm_request(cfg, "/api/v1/images", {})
    rows = [raw for raw in (data.get("images") or []) if isinstance(raw, dict)]
    return {"count": len(rows), "mounted": sum(1 for raw in rows if raw.get("mounted"))}


def sm_storage(cfg):
    data = sm_request(cfg, "/api/v1/storage", {})
    raw_rows = data.get("mounts") if isinstance(data.get("mounts"), list) else []
    mounts = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        mounts.append({
            "source": str(raw.get("source") or ""),
            "mount_point": str(raw.get("mount_point") or ""),
            "filesystem": str(raw.get("filesystem") or ""),
            "total_bytes": int(raw.get("total_bytes") or 0),
            "free_bytes": int(raw.get("free_bytes") or 0),
            "available_bytes": int(raw.get("available_bytes") or raw.get("free_bytes") or 0),
            "read_only": bool(raw.get("read_only")),
            "remote": bool(raw.get("remote")),
        })
    return {"mounts": mounts}


def sm_settings(cfg):
    data = sm_request(cfg, "/api/v1/settings", {})
    out = {key: data.get(key) for key in ("fakelib_default_mode", "allow_lan_access") if key in data}
    paths = data.get("scan_paths")
    out["scan_paths"] = [str(item) for item in paths] if isinstance(paths, list) else []
    return out


def sm_scan(cfg):
    return sm_request(cfg, "/api/v1/scan", {"reset_attempts": False})


def sm_mount(cfg, title_id, mode=""):
    title_id = _check_title_id(title_id)
    payload = {"title_id": title_id}
    mode = str(mode or "").strip().lower()
    if mode:
        if mode not in ("ro", "rw", "r/o", "r/w"):
            raise ServiceError("Mount mode must be ro or rw.")
        payload["mode"] = mode
    return sm_request(cfg, "/api/v1/games/mount", payload)


def sm_unmount(cfg, title_id):
    title_id = _check_title_id(title_id)
    return sm_request(cfg, "/api/v1/games/unmount", {"title_id": title_id})


def sm_log(cfg, kind="debug", max_bytes=131072):
    route = "/api/v1/kernel-log" if str(kind).lower() == "kernel" else "/api/v1/debug-log"
    data = sm_request(cfg, route, {"max_bytes": int(max_bytes)})
    value = data.get("log")
    return value if isinstance(value, str) else json.dumps(data, indent=2)[:max_bytes]


def sm_packages(cfg, path, offset=0, timeout=SM_TIMEOUT):
    return sm_request(cfg, "/api/v1/packages", {"path": path, "offset": int(offset)}, timeout=timeout)


def sm_overview(cfg):
    """One snapshot for the Services page. Never raises for an offline API."""
    out = {
        "ok": True, "up": False, "error": "", "version": "", "api_version": None,
        "games": [], "game_count": 0, "mounted_count": 0,
        "image_count": 0, "images_mounted": 0,
        "storage": [], "settings": {}, "scan_paths": [], "errors": [],
    }
    try:
        version = sm_version(cfg)
    except ServiceError as exc:
        out["error"] = str(exc)
        return out
    out["up"] = True
    out["version"] = version["version"]
    out["api_version"] = version["api_version"]
    try:
        games = sm_games(cfg)
        out["games"] = games["games"]
        out["game_count"] = games["count"]
        out["mounted_count"] = sum(1 for row in out["games"] if row["mounted"])
    except ServiceError as exc:
        out["errors"].append(str(exc))
    try:
        images = sm_images(cfg)
        out["image_count"] = images["count"]
        out["images_mounted"] = images["mounted"]
    except ServiceError as exc:
        out["errors"].append(str(exc))
    try:
        out["storage"] = sm_storage(cfg)["mounts"]
    except ServiceError as exc:
        out["errors"].append(str(exc))
    try:
        out["settings"] = sm_settings(cfg)
        out["scan_paths"] = out["settings"].get("scan_paths") or []
    except ServiceError as exc:
        out["errors"].append(str(exc))
    return out


# -- nanoDNS -----------------------------------------------------------------

def summarize_nanodns(text):
    """Small summary of the nanoDNS ini: bind, upstreams, rule counts."""
    out = {"general": {}, "upstreams": [], "timeout_ms": "", "overrides": 0, "exceptions": 0}
    section = ""
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section == "exceptions":
            out["exceptions"] += 1
            continue
        if "=" not in line:
            continue
        key, _sep, value = line.partition("=")
        key = key.strip().lower()
        value = value.strip()
        if section == "general":
            if key in ("log", "debug", "quiet", "bind", "bind6"):
                out["general"][key] = value
        elif section == "upstream":
            if key == "server" and value:
                out["upstreams"].append(value)
            elif key == "timeout_ms":
                out["timeout_ms"] = value
        elif section == "overrides":
            out["overrides"] += 1
    return out


def _tail_text(text, limit=8000):
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[-limit:]


def nanodns_read(cfg):
    host = _host(cfg)
    with ftpclient.PS5FTP(cfg, timeout=6) as client:
        existing = client.read_text(NANODNS_INI, missing_ok=True, limit=NANODNS_MAX_BYTES)
        try:
            log = client.read_text(NANODNS_LOG, missing_ok=True, limit=256 * 1024) or ""
        except ftpclient.FTPError:
            log = ""
    exists = existing is not None
    text = existing if exists else NANODNS_TEMPLATE
    return {
        "ok": True, "host": host, "exists": exists, "path": NANODNS_INI,
        "log_path": NANODNS_LOG, "text": text, "summary": summarize_nanodns(text),
        "log": _tail_text(log), "log_lines": len(log.splitlines()) if log else 0,
    }


def nanodns_save(cfg, text):
    host = _host(cfg)
    if not isinstance(text, str):
        raise ServiceError("The nanoDNS file text is missing.")
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(raw.encode("utf-8")) > NANODNS_MAX_BYTES:
        raise ServiceError("The nanoDNS file is larger than 128 KB. It was not saved.")
    if "\x00" in raw:
        raise ServiceError("The nanoDNS file has a NUL character. It was not saved.")
    sections = [line.strip() for line in raw.splitlines() if line.strip().startswith("[") and line.strip().endswith("]")]
    if not sections:
        raise ServiceError("The file has no [section] header (for example [general]). Add one and save again.")
    settings.ensure_dirs()
    backup = ""
    with ftpclient.PS5FTP(cfg, timeout=8) as client:
        old = client.read_text(NANODNS_INI, missing_ok=True, limit=NANODNS_MAX_BYTES)
        if old is not None:
            folder = os.path.join(settings.BACKUP_DIR, "nanodns")
            os.makedirs(folder, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            path = os.path.join(folder, "%s-nanodns.ini" % stamp)
            bump = 1
            while os.path.exists(path):
                bump += 1
                path = os.path.join(folder, "%s-%d-nanodns.ini" % (stamp, bump))
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(old)
            backup = path
        client.write_text(NANODNS_INI, raw if raw.endswith("\n") else raw + "\n", ensure_parent=True)
    message = "Saved %s on %s. Restart nanoDNS on the PS5 (or reload HEN) to apply it." % (NANODNS_INI, host)
    if backup:
        message += " The old file is kept at data/backups/nanodns/%s." % os.path.basename(backup)
    return {
        "ok": True, "message": message, "backup": backup, "path": NANODNS_INI,
        "text": raw if raw.endswith("\n") else raw + "\n",
        "summary": summarize_nanodns(raw),
    }


# -- etaHEN / OnionHEN plugins -----------------------------------------------

def _plugin_files(entries):
    out = []
    for entry in entries or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        if entry["name"] in (".", ".."):
            continue
        out.append({
            "name": entry["name"], "path": entry.get("path") or posixpath.join("", entry["name"]),
            "dir": bool(entry.get("dir")), "size": int(entry.get("size") or 0),
        })
    out.sort(key=lambda item: (not item["dir"], item["name"].lower()))
    return out


def _list_or_none(client, path):
    try:
        return client.listdir(path)
    except ftpclient.FTPError:
        return None


def plugins_list(cfg):
    host = _host(cfg)
    plugins_root, game_root = PLUGIN_ROOTS
    with ftpclient.PS5FTP(cfg, timeout=6) as client:
        main = _list_or_none(client, plugins_root)
        game = _list_or_none(client, game_root)
        folders = []
        for entry in _plugin_files(game):
            if not entry["dir"]:
                continue
            files = _plugin_files(_list_or_none(client, entry["path"]))
            folders.append({"name": entry["name"], "path": entry["path"], "files": files})
    main_files = []
    for entry in _plugin_files(main):
        item = dict(entry)
        if not item["path"] or not item["path"].startswith("/"):
            item["path"] = posixpath.join(plugins_root, item["name"])
        main_files.append(item)
    for folder in folders:
        for item in folder["files"]:
            if not item["path"] or not item["path"].startswith("/"):
                item["path"] = posixpath.join(folder["path"], item["name"])
    return {
        "ok": True, "host": host,
        "plugins_path": plugins_root, "plugins_exists": main is not None, "plugins": main_files,
        "game_path": game_root, "game_exists": game is not None, "game_plugins": folders,
    }


def _safe_plugin_path(path):
    raw = str(path or "").strip()
    if not raw or "\x00" in raw or ".." in raw.split("/") or "\\" in raw:
        raise ServiceError("That plugin path is not valid.")
    target = ftpclient.norm(raw)
    for root in PLUGIN_ROOTS:
        if target.startswith(root + "/") and len(target) > len(root) + 1:
            return target
    raise ServiceError("Only files under %s or %s can be removed here." % (PLUGIN_ROOTS[0], PLUGIN_ROOTS[1]))


def _delete_remote_tree(client, path, depth=0):
    if depth > 8:
        raise ServiceError("The plugin folder is too deep to remove here. Use the Files page.")
    entries = client.listdir(path)
    for entry in entries:
        if entry["dir"]:
            _delete_remote_tree(client, entry["path"], depth + 1)
        else:
            client.delete(entry["path"])
    client.delete(path, is_dir=True)


def plugin_delete(cfg, path):
    host = _host(cfg)
    target = _safe_plugin_path(path)
    with ftpclient.PS5FTP(cfg, timeout=8) as client:
        try:
            entries = client.listdir(target)
        except ftpclient.FTPError:
            entries = None
        if entries is not None:
            _delete_remote_tree(client, target)
        else:
            client.delete(target)
    return {"ok": True, "message": "Removed %s from %s on the PS5." % (posixpath.basename(target), host)}


# -- PKG installer queue preflight -------------------------------------------

def _pkg_kind_map(cfg):
    """Map package file names in /data/nexHEN/pkgs to ShadowMountPlus metadata."""
    try:
        data = sm_packages(cfg, NEXHEN_PKGS_DIR, 0, timeout=2.5)
    except ServiceError:
        return {}
    entries = data.get("entries")
    if not isinstance(entries, list):
        return {}
    out = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            name = posixpath.basename(str(entry.get("path") or ""))
        kind = str(entry.get("kind") or "").strip().lower()
        if not name or kind not in ("base", "patch", "dlc"):
            continue
        out[name.lower()] = {
            "kind": kind,
            "title_id": str(entry.get("title_id") or "").strip().upper(),
            "title_name": str(entry.get("title_name") or "").strip(),
            "installed": bool(entry.get("installed")),
            "base_installed": bool(entry.get("base_installed")),
        }
    return out


def pkg_queue_check(cfg):
    """Check nexHEN's active queue: duplicates, total size and base -> patch -> DLC order."""
    state = pkg.get_state(cfg)
    active_states = ("uploading", "waiting", "paused", "installing")
    raw_items = [item for item in (state.get("items") or []) if isinstance(item, dict)]
    active = []
    for item in raw_items:
        if str(item.get("state") or "") not in active_states:
            continue
        active.append(item)

    def sort_key(item):
        try:
            return int(item.get("id") or 0)
        except (TypeError, ValueError):
            return 0

    def name_of(item):
        base = posixpath.basename(str(item.get("target") or ""))
        return base or str(item.get("label") or "package.pkg")

    active.sort(key=sort_key)
    warnings = []
    notes = []
    names = [name_of(item) for item in active]
    seen = set()
    for name in names:
        low = name.lower()
        if low in seen:
            warnings.append("%s is in the queue more than once." % name)
        seen.add(low)
    total = 0
    for item in active:
        try:
            total += int(item.get("size") or 0)
        except (TypeError, ValueError):
            pass
    kinds = _pkg_kind_map(cfg)
    rows = []
    base_seen = set()
    warned = set()
    for item in active:
        name = name_of(item)
        meta = kinds.get(name.lower()) or {}
        kind = meta.get("kind") or ""
        row = {"id": item.get("id"), "name": name, "state": item.get("state"), "kind": kind,
               "title_id": meta.get("title_id") or ""}
        rows.append(row)
        if not kind:
            continue
        title = meta.get("title_id") or ""
        if kind == "base":
            if title:
                base_seen.add(title)
        elif title and title not in base_seen and title not in warned:
            if not meta.get("base_installed") and not meta.get("installed"):
                label = "patch/update" if kind == "patch" else "DLC"
                warnings.append(
                    "%s is a %s for %s and is queued before its base game. Remove it and add the "
                    "base game first." % (name, label, title)
                )
                warned.add(title)
    if active:
        notes.append("%d active item%s in nexHEN's queue." % (len(active), "" if len(active) == 1 else "s"))
    else:
        notes.append("nexHEN's queue has no active item now.")
    if total:
        notes.append("The files in the queue have a reported size of %d bytes." % total)
    if kinds:
        order_note = "Package kinds (base, patch, DLC) were checked with ShadowMountPlus."
    else:
        order_note = (
            "ShadowMountPlus API was not reachable, so package kinds (base, patch, DLC) were not checked. "
            "Keep ShadowMountPlus on to check the order."
        )
    return {
        "ok": True, "active": len(active), "total_bytes": total, "items": rows,
        "warnings": warnings, "notes": notes, "order_checked": bool(kinds), "order_note": order_note,
    }
