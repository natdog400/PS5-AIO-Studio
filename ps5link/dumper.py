"""PS5 App Dumper client, dump listing and copy to this PC.

Talks to the PS5 App Dumper payload (EchoStretch/ps5-app-dumper) over its web
API on port 8081-8090: installed titles, destinations, starting a dump and
watching it. Dumps stay on the PS5 (USB drive or console storage); this module
copies a dump folder to the PC over FTP in a background job.

API notes (taken from the v2.10 source of EchoStretch/ps5-app-dumper):
- GET  /api/status, /api/devices, /api/library, /api/dumps?token=...
- POST /api/dump            app=<dir>&target=<mount>&overwrite=0|1
- POST /api/queue/start     target=<mount>&q0=<id>[,<id>*...]&replace=0|1
- POST /api/abort, /api/queue/skip, /api/queue/clear
- POST requests need the access token as form field "token" unless the code
  is turned off. The token is in config.ini on the PS5 (access_token), and a
  6-digit access_code can be traded for it with POST /api/whb/unlock.
"""

import concurrent.futures
import ftplib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import ftpclient, history, settings

USER_AGENT = "PS5AIOStudio/0.4"
DEFAULT_PORT = 8081
PORT_COUNT = 10            # 8081 to 8090, as the payload walks up
PROBE_TIMEOUT = 0.9
CALL_TIMEOUT = 8.0
FSELF_TIMEOUT = 300.0   # turning a big game folder's executables into FSELF files

MAX_COPY_DEPTH = 32
MIN_FREE_SPACE = 512 * 1024 * 1024  # keep this much free on the PC drive

TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
MOUNT_RE = re.compile(r"^/(?:data|mnt/(?:usb[0-7]|ext[0-1]))$")
# Game dump folders: PPSA01234-app0, CUSA01234-patch0, optionally with _Title behind.
GAME_FOLDER_RE = re.compile(r"^(?:PPSA|CUSA)\d{5}(?:-(?:app0|patch0))?(?:_[A-Za-z0-9_.()&+!'\-]{1,60})?$")
INFO_SUFFIX = ".dump-info.json"
DUMP_SUBDIR = "homebrew/ps5-app-dumper/dumps"
PLAY_SUBDIR = "homebrew"   # ShadowMountPlus scans this folder for game folders

FTP_ROOTS = ("/data/" + DUMP_SUBDIR,) + tuple(
    "/mnt/usb%d/%s" % (i, DUMP_SUBDIR) for i in range(8)
) + tuple(
    "/mnt/ext%d/%s" % (i, DUMP_SUBDIR) for i in range(2)
)


class DumperError(Exception):
    """A problem talking to the App Dumper or copying a dump."""

    def __init__(self, message, status=None, body=None, code=None):
        super().__init__(message)
        self.status = status
        self.body = body if isinstance(body, dict) else {}
        self.code = code


# ---------------------------------------------------------------------------
#  HTTP to the App Dumper
# ---------------------------------------------------------------------------

def _hostpart(host):
    host = str(host or "").strip()
    if ":" in host and not host.startswith("["):
        return "[%s]" % host
    return host


def _reason(exc):
    text = getattr(exc, "reason", None) or exc
    return str(text) or exc.__class__.__name__


def _http(host, port, method, path, params=None, timeout=CALL_TIMEOUT):
    """Call one App Dumper route. Returns parsed JSON; raises DumperError."""
    pairs = {k: v for k, v in (params or {}).items() if v is not None}
    query = ""
    body = None
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if method == "GET":
        if pairs:
            query = "?" + urllib.parse.urlencode(pairs)
    else:
        body = urllib.parse.urlencode(pairs).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    url = "http://%s:%d%s%s" % (_hostpart(host), int(port), path, query)
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        data = {}
        try:
            raw_err = exc.read(256 * 1024)
            parsed = json.loads(raw_err.decode("utf-8"))
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            pass
        message = str(data.get("error") or ("The App Dumper answered with error %s." % exc.code))
        raise DumperError(message, status=exc.code, body=data) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise DumperError(
            "Cannot reach the App Dumper at %s:%s. [%s]" % (host, port, _reason(exc)),
            code="offline",
        ) from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise DumperError("The App Dumper sent an answer that is not JSON.", code="offline") from exc
    if not isinstance(parsed, dict):
        raise DumperError("The App Dumper sent an unexpected answer.", code="offline")
    return parsed


_port_lock = threading.Lock()
_ports = {}


def cached_port(host):
    with _port_lock:
        return _ports.get(str(host or "").strip())


def forget_port(host):
    with _port_lock:
        _ports.pop(str(host or "").strip(), None)


def _remember_port(host, port):
    with _port_lock:
        _ports[str(host or "").strip()] = int(port)


def _looks_like_status(data):
    return (
        isinstance(data, dict)
        and isinstance(data.get("job"), dict)
        and isinstance(data.get("queue"), dict)
    )


def _probe(host, port, timeout=PROBE_TIMEOUT):
    try:
        data = _http(host, port, "GET", "/api/status", {"since": 0}, timeout=timeout)
    except DumperError:
        return None
    return data if _looks_like_status(data) else None


def find(host, hint=None, timeout=PROBE_TIMEOUT):
    """Return the TCP port of the App Dumper web UI, or None when it is off."""
    host = str(host or "").strip()
    if not host:
        return None
    first = []
    if hint not in (None, ""):
        try:
            hint_port = int(hint)
        except (TypeError, ValueError):
            hint_port = 0
        if 1 <= hint_port <= 65535:
            first.append(hint_port)
    cached = cached_port(host)
    if cached and cached not in first:
        first.append(cached)
    for port in first:
        if _probe(host, port, timeout):
            _remember_port(host, port)
            return port
        if port == cached:
            forget_port(host)
    rest = [p for p in range(DEFAULT_PORT, DEFAULT_PORT + PORT_COUNT) if p not in first]
    if not rest:
        return None
    found = None
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(rest))
    try:
        futures = {pool.submit(_probe, host, port, timeout): port for port in rest}
        for future in concurrent.futures.as_completed(futures):
            try:
                data = future.result()
            except Exception:
                data = None
            if data and found is None:
                found = futures[future]
                for other in futures:
                    other.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if found is not None:
        _remember_port(host, found)
        return found
    forget_port(host)
    return None


def get_status(host, port, since=0):
    try:
        since = max(0, int(since or 0))
    except (TypeError, ValueError):
        since = 0
    return _http(host, port, "GET", "/api/status", {"since": since})


def get_devices(host, port):
    return _http(host, port, "GET", "/api/devices")


def get_library(host, port):
    return _http(host, port, "GET", "/api/library")


def get_dumps(host, port, token=""):
    return _http(host, port, "GET", "/api/dumps", {"token": token} if token else None)


def access_state(host, port, token=""):
    return _http(host, port, "GET", "/api/whb/access", {"token": token} if token else None)


def unlock(host, port, code):
    return _http(host, port, "POST", "/api/whb/unlock", {"code": str(code)})


def show_code(host, port):
    return _http(host, port, "POST", "/api/whb/access/show", {})


def fetch_icon(host, port, title):
    """Return the PNG icon bytes for an installed title, or None."""
    title = str(title or "").strip()
    if not TITLE_RE.match(title):
        return None
    url = "http://%s:%d/api/libicon?%s" % (
        _hostpart(host), int(port), urllib.parse.urlencode({"title": title}),
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=3.0) as res:
            if res.status != 200:
                return None
            data = res.read(2 * 1024 * 1024)
    except Exception:
        return None
    return data or None


# ---------------------------------------------------------------------------
#  Access token handling
# ---------------------------------------------------------------------------

_session_lock = threading.Lock()
_tokens = {}


def _session_key(host, port):
    return (str(host or "").strip(), int(port))


def remember_token(host, port, token):
    with _session_lock:
        _tokens[_session_key(host, port)] = str(token or "")


def forget_token(host, port):
    with _session_lock:
        _tokens.pop(_session_key(host, port), None)


def parse_ini(text):
    """Read simple key = value lines from a config.ini."""
    out = {}
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line[0] in ";#[" or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def _read_config(ftp_cfg, config_path):
    path = str(config_path or "").strip()
    if not path.startswith("/"):
        path = "/data/homebrew/ps5-app-dumper/config.ini"
    try:
        with ftpclient.PS5FTP(ftp_cfg) as client:
            text = client.read_text(path, missing_ok=True, limit=64 * 1024)
    except ftpclient.FTPError:
        return {}
    if not text:
        return {}
    return parse_ini(text)


def ensure_token(host, port, ftp_cfg, force=False):
    """Return the token for POST requests ('' when no access code is required).

    When the dumper asks for its code, the token is read from its config.ini on
    the PS5 over FTP; without a stored token, the stored access code is traded
    for one. Without either, DumperError(code="needs_code") asks the user.
    """
    key = _session_key(host, port)
    with _session_lock:
        cached = _tokens.get(key)
    if cached is not None and not force:
        return cached

    state = access_state(host, port)
    if state.get("trusted") or state.get("unlocked"):
        remember_token(host, port, "")
        return ""

    config_path = None
    try:
        config_path = get_devices(host, port).get("configPath")
    except DumperError:
        config_path = None
    ini = _read_config(ftp_cfg, config_path)

    token = str(ini.get("access_token") or "").strip()
    if token:
        try:
            check = access_state(host, port, token)
        except DumperError:
            check = {}
        if check.get("unlocked") or check.get("trusted"):
            remember_token(host, port, token)
            return token

    code = str(ini.get("access_code") or "").strip()
    if re.fullmatch(r"\d{6}", code):
        try:
            result = unlock(host, port, code)
        except DumperError as exc:
            if exc.status in (401, 429):
                raise DumperError(
                    "The App Dumper did not accept the access code in its config.ini. "
                    "Enter the 6-digit code shown on the PS5 screen. [%s]" % exc,
                    code="needs_code",
                ) from exc
            raise
        issued = str(result.get("token") or "")
        if issued:
            remember_token(host, port, issued)
            return issued

    raise DumperError(
        "The App Dumper asks for its 6-digit access code. Look at the PS5 screen "
        "(or press Show code on TV) and enter the code here.",
        code="needs_code",
    )


def unlock_with_code(host, port, code):
    """Trade a 6-digit access code for a token and keep it for this session."""
    code = str(code or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        raise DumperError("Enter the 6-digit access code shown on the PS5 screen.")
    try:
        result = unlock(host, port, code)
    except DumperError as exc:
        if exc.status == 401:
            raise DumperError("The access code was not correct. Check the code on the PS5 screen.") from exc
        if exc.status == 429:
            raise DumperError(str(exc)) from exc
        raise
    token = str(result.get("token") or "")
    if not token:
        raise DumperError("The App Dumper did not send an access token.")
    remember_token(host, port, token)
    return token


def _post(host, port, ftp_cfg, path, params, timeout=CALL_TIMEOUT):
    token = ensure_token(host, port, ftp_cfg)
    try:
        return _http(host, port, "POST", path, dict(params, token=token), timeout=timeout)
    except DumperError as exc:
        if exc.status not in (401, 403):
            raise
    # The payload was restarted or its code changed: drop the cached token and
    # get a fresh one once. When that needs the user's code, forget the token so
    # the page asks for it.
    forget_token(host, port)
    try:
        token = ensure_token(host, port, ftp_cfg, force=True)
        return _http(host, port, "POST", path, dict(params, token=token), timeout=timeout)
    except DumperError:
        forget_token(host, port)
        raise


# ---------------------------------------------------------------------------
#  Dump commands
# ---------------------------------------------------------------------------

def start_dump(host, port, ftp_cfg, app_dir, target, overwrite=False):
    """Dump the running title directly (POST /api/dump)."""
    return _post(host, port, ftp_cfg, "/api/dump", {
        "app": app_dir, "target": target, "overwrite": "1" if overwrite else "0",
    })


def start_dlc_dump(host, port, ftp_cfg, app_dir, target, names=None, overwrite=False):
    """Dump only the DLC of the running title (POST /api/dump with only=dlc and d0, d1, ...)."""
    params = {
        "app": app_dir, "target": target, "only": "dlc",
        "overwrite": "1" if overwrite else "0",
    }
    picked = [str(name or "").strip() for name in (names or []) if str(name or "").strip()]
    for index, name in enumerate(picked[:32]):
        params["d%d" % index] = name
    return _post(host, port, ftp_cfg, "/api/dump", params)


def launch_title(host, port, ftp_cfg, title_id, force=True):
    """Start an installed title through App Dumper (POST /api/launch)."""
    params = {"title": str(title_id or "").strip().upper()}
    if force:
        params["force"] = "1"
    return _post(host, port, ftp_cfg, "/api/launch", params)


def fself_dump(host, port, ftp_cfg, mount, dir_name, folder):
    """Turn the plain ELF files of a dump on the PS5 into FSELF files.

    POST /api/dumps/fself (App Dumper 2.10): ShadowMountPlus starts a game from
    its folder only when its executables are FSELF files. A dump made with the
    FSELF option off (the default) keeps plain ELF files; the App Dumper then
    saves the plain copies under <folder>/decrypted/ and sets "fself": 1 in the
    dump info.
    """
    return _post(host, port, ftp_cfg, "/api/dumps/fself", {
        "mount": safe_mount(mount),
        "dir": safe_rel(dir_name),
        "folder": safe_folder(folder),
    }, timeout=FSELF_TIMEOUT)


def start_queue(host, port, ftp_cfg, title_ids, disc_ids, target, replace=False):
    """Start one or more titles: the queue launches each title, waits, dumps it."""
    ids = [str(t or "").strip() for t in title_ids if str(t or "").strip()]
    if not ids:
        raise DumperError("Pick at least one title to dump.")
    for title in ids:
        if not TITLE_RE.match(title):
            raise DumperError("The title ID %s is not valid." % title)
    discs = set(disc_ids or ())
    pieces = []
    current = ""
    for title in ids:
        token = title + ("*" if title in discs else "")
        add = ("," + token) if current else token
        if current and len(current) + len(add) > 100:
            pieces.append(current)
            current = token
        else:
            current += add
    if current:
        pieces.append(current)
    if len(pieces) > 16:
        raise DumperError("Too many titles for one queue. Pick fewer titles.")
    params = {"target": target, "replace": "1" if replace else "0"}
    for index, piece in enumerate(pieces):
        params["q%d" % index] = piece
    return _post(host, port, ftp_cfg, "/api/queue/start", params)


def abort(host, port, ftp_cfg):
    return _post(host, port, ftp_cfg, "/api/abort", {})


def queue_skip(host, port, ftp_cfg):
    return _post(host, port, ftp_cfg, "/api/queue/skip", {})


def queue_clear(host, port, ftp_cfg):
    return _post(host, port, ftp_cfg, "/api/queue/clear", {})


# ---------------------------------------------------------------------------
#  Dump paths
# ---------------------------------------------------------------------------

def safe_folder(name):
    text = str(name or "")
    if (
        not text or text in (".", "..") or len(text) > 200 or text.startswith(".")
        or any(ch in text for ch in "/\\\x00") or ":" in text
    ):
        raise DumperError("The dump folder name is not valid.")
    return text


def safe_rel(rel):
    text = str(rel or "").replace("\\", "/").strip("/")
    if not text:
        return ""
    parts = text.split("/")
    if len(parts) > 16 or any(not p or p in (".", "..") or "\x00" in p or ":" in p for p in parts):
        raise DumperError("The dump folder path on the PS5 is not valid.")
    return "/".join(parts)


def safe_mount(mount):
    text = str(mount or "").strip().rstrip("/")
    if not MOUNT_RE.match(text):
        raise DumperError("The dump location on the PS5 is not valid.")
    return text


def is_dlc_folder(name):
    """True for a DLC dump folder name, as the App Dumper writes it.

    Format: <region>-<TITLEID>_00-<LABEL>-ac, for example
    EP9000-PPSA01521_00-BURNINGSHORESPS5-ac. Same rules as
    dump_is_dlc_folder_name() in ps5-app-dumper's dump_store.c.
    """
    text = str(name or "")
    if not 22 <= len(text) <= 90 or not text.endswith("-ac"):
        return False
    if text[6] != "-" or text[7:11] not in ("PPSA", "CUSA") or text[16:20] != "_00-":
        return False
    return re.fullmatch(r"[A-Za-z0-9_-]+", text) is not None


def is_game_folder(name):
    return GAME_FOLDER_RE.match(str(name or "")) is not None


def is_dump_folder(name):
    return is_dlc_folder(name) or is_game_folder(name)


def folder_title_id(name):
    """Return the game title ID a dump folder belongs to, or '' for other names."""
    text = str(name or "")
    if is_dlc_folder(text):
        return text[7:16]
    if is_game_folder(text) and TITLE_RE.match(text[:9]):
        return text[:9]
    return ""


def upload_remote(mount, folder):
    """Remote path on the PS5 for a dump folder copied back from this PC.

    Game folders go to <mount>/homebrew/<folder>, where ShadowMountPlus scans
    (one folder per title ID). DLC folders go to the dumper's own dumps folder,
    out of those scan paths.
    """
    mount = safe_mount(mount)
    folder = safe_folder(folder)
    sub = DUMP_SUBDIR if is_dlc_folder(folder) else PLAY_SUBDIR
    return posixpath.join(mount, sub, folder)


def remote_path(mount, rel, folder):
    mount = safe_mount(mount)
    rel = safe_rel(rel)
    folder = safe_folder(folder)
    remote = ftpclient.norm(posixpath.join(mount, rel, folder) if rel else posixpath.join(mount, folder))
    if not remote.startswith(mount + "/"):
        raise DumperError("The dump folder path on the PS5 is not valid.")
    return remote


# ---------------------------------------------------------------------------
#  Copy jobs (PS5 to PC and PC to PS5)
# ---------------------------------------------------------------------------

class _CopyCancelled(Exception):
    pass


MAX_COPY_FOLDERS = 1024

_copy_lock = threading.Lock()
_copy = {
    "state": "idle", "direction": "", "folder": "", "title": "", "folders": [],
    "mount": "", "remote": "", "local": "",
    "totalBytes": 0, "copiedBytes": 0, "totalFiles": 0, "filesDone": 0, "skippedFiles": 0,
    "currentFile": "", "message": "", "error": "", "verified": False,
    "startedAt": 0.0, "finishedAt": 0.0,
}
_copy_cancel = threading.Event()


def _copy_set(**values):
    with _copy_lock:
        _copy.update(values)


def _copy_folder_set(index, **values):
    with _copy_lock:
        if 0 <= index < len(_copy["folders"]):
            _copy["folders"][index].update(values)


def _copy_add(nbytes):
    with _copy_lock:
        _copy["copiedBytes"] += int(nbytes)


def copy_status():
    with _copy_lock:
        snap = dict(_copy)
        snap["folders"] = [dict(item) for item in _copy["folders"]]
    snap["active"] = snap["state"] in ("starting", "planning", "running")
    snap["folderCount"] = len(snap["folders"])
    if snap["state"] == "running" and snap["startedAt"]:
        elapsed = max(0.2, time.time() - snap["startedAt"])
        speed = snap["copiedBytes"] / elapsed
        snap["speed"] = speed
        remaining = max(0, snap["totalBytes"] - snap["copiedBytes"])
        snap["eta"] = int(remaining / speed) if speed > 1 else None
    else:
        snap["speed"] = 0.0
        snap["eta"] = None
    # Progress aliases for the UI: done = files and bytes handled (copied or skipped
    # as already on this PC), percent of totalBytes.
    snap["doneFiles"] = int(snap.get("filesDone") or 0)
    snap["doneBytes"] = int(snap.get("copiedBytes") or 0)
    total_bytes = int(snap.get("totalBytes") or 0)
    if total_bytes > 0 and snap["state"] in ("running", "done"):
        snap["percent"] = max(0, min(100, int(100 * snap["doneBytes"] / total_bytes)))
    else:
        snap["percent"] = 0
    return snap


def cancel_copy():
    with _copy_lock:
        active = _copy["state"] in ("starting", "planning", "running")
    if active:
        _copy_cancel.set()
    return copy_status()


def _folders_label(folders):
    """'1 folder', '2 folders (game + 1 DLC)', ... for progress and done messages."""
    total = len(folders)
    dlc = sum(1 for item in folders if item.get("kind") == "dlc")
    game = total - dlc
    if total == 1:
        return "1 DLC folder" if dlc else "1 folder"
    if dlc and game:
        return "%d folders (%s + %d DLC)" % (total, "game" if game == 1 else "%d game" % game, dlc)
    if dlc:
        return "%d DLC folders" % total
    return "%d folders" % total


def _info_remote(remote):
    """Remote path of the dump-info file that sits next to a dump folder."""
    return posixpath.join(posixpath.dirname(remote), posixpath.basename(remote) + INFO_SUFFIX)


def _local_info_path(folder):
    return os.path.join(settings.DUMPS_DIR, folder + INFO_SUFFIX)


def _local_info(folder):
    try:
        with open(_local_info_path(folder), "r", encoding="utf-8") as f:
            raw = f.read(64 * 1024)
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _safe_part(name):
    text = str(name or "")
    if not text or text in (".", "..") or "/" in text or "\\" in text or "\x00" in text or ":" in text:
        raise DumperError("The dump has a file name that cannot be saved on this PC: %r" % text[:80])
    return text


def _plan_tree(client, remote):
    """List the whole remote dump first: ([dir rel paths], [(remote, rel, size)])."""
    dirs = []
    files = []

    def walk(rdir, rel, depth):
        if depth > MAX_COPY_DEPTH:
            raise DumperError("The dump folder is nested more than %d levels deep." % MAX_COPY_DEPTH)
        for entry in client.listdir(rdir):
            name = _safe_part(entry["name"])
            child = (rel + "/" + name) if rel else name
            if entry["dir"]:
                dirs.append(child)
                walk(entry["path"], child, depth + 1)
            else:
                files.append((entry["path"], child, int(entry.get("size") or 0)))

    walk(remote, "", 0)
    return dirs, files


def _plan_local_tree(local):
    """List a dump folder on this PC: ([dir rel paths], [(full path, rel, size)])."""
    dirs = []
    files = []
    root = os.path.abspath(local)

    def walk(current, rel, depth):
        if depth > MAX_COPY_DEPTH:
            raise DumperError("The folder is nested more than %d levels deep." % MAX_COPY_DEPTH)
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name.lower())
        except OSError as exc:
            raise DumperError("Cannot read the folder %s. [%s]" % (current, exc)) from exc
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                name = _safe_part(entry.name)
                if name.endswith(".part"):
                    continue
                child = (rel + "/" + name) if rel else name
                if entry.is_dir(follow_symlinks=False):
                    dirs.append(child)
                    walk(entry.path, child, depth + 1)
                elif entry.is_file(follow_symlinks=False):
                    files.append((entry.path, child, int(entry.stat(follow_symlinks=False).st_size)))
            except OSError:
                continue

    walk(root, "", 0)
    return dirs, files


def _dir_stats(path):
    total = 0
    count = 0
    for current, dirs, files in os.walk(path):
        dirs.sort()
        for name in files:
            if name.endswith(".part"):
                continue
            full = os.path.join(current, name)
            try:
                if os.path.islink(full):
                    continue
                total += os.path.getsize(full)
                count += 1
            except OSError:
                continue
    return {
        "bytes": total,
        "files": count,
        "hasEboot": os.path.isfile(os.path.join(path, "eboot.bin")),
        "hasSceSys": os.path.isdir(os.path.join(path, "sce_sys")),
    }


class _UploadReader:
    """File wrapper for storbinary: counts bytes and stops when the copy is cancelled."""

    def __init__(self, handle):
        self.handle = handle

    def read(self, size=-1):
        if _copy_cancel.is_set():
            raise _CopyCancelled()
        chunk = self.handle.read(size)
        if chunk:
            _copy_add(len(chunk))
        return chunk


def _remote_size_map(client, remote):
    """Map every file below a remote folder to its size, or {} when it is not there."""
    try:
        entries = client.listdir(remote)
    except ftpclient.FTPError:
        return {}
    sizes = {}

    def walk(rdir, rel, depth):
        if depth > MAX_COPY_DEPTH:
            raise DumperError("The folder on the PS5 is nested more than %d levels deep." % MAX_COPY_DEPTH)
        for entry in client.listdir(rdir):
            name = str(entry.get("name") or "")
            child = (rel + "/" + name) if rel else name
            if entry.get("dir"):
                walk(entry["path"], child, depth + 1)
            else:
                sizes[child] = int(entry.get("size") or 0)

    walk(remote, "", 0)
    return sizes


def remote_dir_exists(client, remote):
    """True when a folder exists on the PS5 (over FTP)."""
    try:
        client.listdir(remote)
        return True
    except ftpclient.FTPError:
        return False


def restore_targets_ftp(ftp_cfg):
    """Find drives on the PS5 over FTP when the App Dumper is off (no free space known)."""
    host = str((ftp_cfg or {}).get("host") or "").strip()
    if not host:
        raise ftpclient.FTPError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    mounts = ["/data"] + ["/mnt/usb%d" % i for i in range(8)] + ["/mnt/ext%d" % i for i in range(2)]
    found = []
    with ftpclient.PS5FTP(ftp_cfg) as client:
        for mount in mounts:
            try:
                entries = client.listdir(mount)
            except ftpclient.FTPError:
                continue
            if mount != "/data" and not entries:
                # An empty /mnt/usbN or /mnt/extN folder is not a mounted drive.
                continue
            found.append({
                "mount": mount, "internal": mount == "/data", "writable": True,
                "freeBytes": 0, "totalBytes": 0,
            })
    return found


def _download_file(client, remote, part_path, expected):
    target = ftpclient.norm(remote)

    with open(part_path, "wb") as out:
        def on_data(chunk):
            if _copy_cancel.is_set():
                raise _CopyCancelled()
            out.write(chunk)
            _copy_add(len(chunk))

        try:
            client.ftp.retrbinary("RETR " + target, on_data, blocksize=256 * 1024)
        except _CopyCancelled:
            raise
        except ftplib.all_errors as exc:
            raise ftpclient.FTPError("PS5 FTP error: %s" % (str(exc) or exc.__class__.__name__)) from exc

    got = os.path.getsize(part_path)
    if expected > 0 and got != expected:
        raise ftpclient.FTPError(
            "The file %s came from the PS5 with %s bytes instead of %s." % (
                posixpath.basename(target), got, expected,
            )
        )
    return got


def _copy_worker(ftp_cfg, items, title):
    """Copy dump folders (game and DLC) from the PS5 to data/dumps on this PC."""
    part = {"path": None}
    try:
        if _copy_cancel.is_set():
            raise _CopyCancelled()
        with ftpclient.PS5FTP(ftp_cfg) as client:
            _copy_set(state="planning", message="Reading the folder list from the PS5...")
            plans = []
            total_bytes = 0
            total_files = 0
            for index, item in enumerate(items):
                if _copy_cancel.is_set():
                    raise _CopyCancelled()
                _copy_folder_set(index, state="planning")
                dirs, files = _plan_tree(client, item["remote"])
                if not files:
                    raise DumperError("The dump folder %s on the PS5 has no files." % item["folder"])
                item["bytes"] = sum(entry[2] for entry in files)
                plans.append((dirs, files))
                total_bytes += item["bytes"]
                total_files += len(files)
                _copy_folder_set(index, bytes=item["bytes"], files=len(files))
            _copy_set(
                state="running", totalBytes=total_bytes, totalFiles=total_files,
                startedAt=time.time(), filesDone=0, copiedBytes=0,
                message="Copying %s from the PS5 to this PC..." % _folders_label(items),
            )
            for index, item in enumerate(items):
                dirs, files = plans[index]
                local = item["local"]
                _copy_folder_set(index, state="copying")
                try:
                    os.makedirs(local, exist_ok=True)
                except OSError as exc:
                    raise DumperError("Cannot make the folder %s on this PC. [%s]" % (local, exc)) from exc
                for rel_dir in dirs:
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    target_dir = os.path.join(local, *rel_dir.split("/"))
                    try:
                        os.makedirs(target_dir, exist_ok=True)
                    except OSError as exc:
                        raise DumperError("Cannot make the folder %s on this PC. [%s]" % (target_dir, exc)) from exc

                for remote_file, rel, size in files:
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    _copy_set(currentFile=rel)
                    target_file = os.path.join(local, *rel.split("/"))
                    if os.path.isfile(target_file):
                        try:
                            same = os.path.getsize(target_file) == size
                        except OSError:
                            same = False
                        if same:
                            with _copy_lock:
                                _copy["copiedBytes"] += size
                                _copy["filesDone"] += 1
                                _copy["skippedFiles"] += 1
                            continue
                    try:
                        os.makedirs(os.path.dirname(target_file), exist_ok=True)
                    except OSError as exc:
                        raise DumperError("Cannot make the folder for %s on this PC. [%s]" % (rel, exc)) from exc
                    part["path"] = target_file + ".part"
                    _download_file(client, remote_file, part["path"], size)
                    try:
                        os.replace(part["path"], target_file)
                    except OSError as exc:
                        raise DumperError("Cannot save %s on this PC. [%s]" % (target_file, exc)) from exc
                    part["path"] = None
                    with _copy_lock:
                        _copy["filesDone"] += 1
                _copy_folder_set(index, state="done")

            _copy_set(message="Checking the copied file sizes...")
            missing = 0
            for index, item in enumerate(items):
                _dirs, files = plans[index]
                local = item["local"]
                for _remote_file, rel, size in files:
                    target_file = os.path.join(local, *rel.split("/"))
                    try:
                        if os.path.getsize(target_file) != size:
                            missing += 1
                    except OSError:
                        missing += 1
            if missing:
                raise ftpclient.FTPError("%d files on this PC do not match the sizes on the PS5." % missing)

            # Keep the dumper's <folder>.dump-info.json next to the folder so the
            # copy can go back to the PS5 with its title, state and settings.
            info_note = ""
            for item in items:
                if _copy_cancel.is_set():
                    raise _CopyCancelled()
                try:
                    text = client.read_text(_info_remote(item["remote"]), missing_ok=True, limit=64 * 1024)
                except ftpclient.FTPError:
                    text = None
                if text:
                    try:
                        tmp = _local_info_path(item["folder"]) + ".part"
                        with open(tmp, "w", encoding="utf-8") as f:
                            f.write(text)
                        os.replace(tmp, _local_info_path(item["folder"]))
                    except OSError:
                        info_note = " The info file of a folder could not be saved."

        with _copy_lock:
            skipped_total = int(_copy.get("skippedFiles") or 0)
        resume_note = ""
        if skipped_total:
            resume_note = " Resumed: %d file%s already on this PC %s kept." % (
                skipped_total, "" if skipped_total == 1 else "s", "was" if skipped_total == 1 else "were",
            )
        _copy_set(
            state="done", finishedAt=time.time(), verified=True, currentFile="",
            message="Copied %d files (%s) from %s to this PC. The sizes match the files on the PS5.%s%s" % (
                total_files, _fmt_size(total_bytes), _folders_label(items), resume_note, info_note,
            ),
        )
        message = "Saved the PS5 dump %s to this PC (%s, %s)." % (
            title or items[0]["folder"], _folders_label(items), _fmt_size(total_bytes),
        )
        history.add("dump", title or items[0]["folder"], target=items[0]["remote"], size=total_bytes, message=message)
        invalidate_pc_cache()
    except _CopyCancelled:
        _copy_set(
            state="cancelled", finishedAt=time.time(), currentFile="",
            message="Copy cancelled. Files already saved on this PC stay; press Save to PC again to continue.",
        )
        invalidate_pc_cache()
    except Exception as exc:
        _copy_set(
            state="error", finishedAt=time.time(), error=str(exc), currentFile="",
            message="The copy stopped: %s" % exc,
        )
        invalidate_pc_cache()
    finally:
        if part["path"]:
            try:
                os.remove(part["path"])
            except OSError:
                pass


def _upload_worker(ftp_cfg, items, title):
    """Copy dump folders from data/dumps on this PC back to the PS5.

    Files on the PS5 with the same size as the PC file are kept (resume). Other
    files are replaced, and files on the PS5 that are not in the PC folder are
    removed, so the folder on the PS5 matches the copy on this PC.
    """
    try:
        if _copy_cancel.is_set():
            raise _CopyCancelled()
        with ftpclient.PS5FTP(ftp_cfg) as client:
            _copy_set(state="planning", message="Reading the dump folders on this PC...")
            plans = []
            total_bytes = 0
            total_files = 0
            for index, item in enumerate(items):
                if _copy_cancel.is_set():
                    raise _CopyCancelled()
                _copy_folder_set(index, state="planning")
                dirs, files = _plan_local_tree(item["local"])
                if not files:
                    raise DumperError("The dump folder %s on this PC has no files." % item["folder"])
                size = sum(entry[2] for entry in files)
                info_text = None
                info_path = _local_info_path(item["folder"])
                if os.path.isfile(info_path):
                    try:
                        if os.path.getsize(info_path) <= 64 * 1024:
                            with open(info_path, "r", encoding="utf-8") as f:
                                info_text = f.read()
                    except OSError:
                        info_text = None
                plans.append({"dirs": dirs, "files": files, "info": info_text})
                total_bytes += size
                total_files += len(files)
                _copy_folder_set(index, bytes=size, files=len(files))
            _copy_set(
                state="running", totalBytes=total_bytes, totalFiles=total_files,
                startedAt=time.time(), filesDone=0, copiedBytes=0,
                message="Copying %s to the PS5..." % _folders_label(items),
            )
            notes = []
            for index, item in enumerate(items):
                plan = plans[index]
                remote = item["remote"]
                _copy_folder_set(index, state="copying")
                if _copy_cancel.is_set():
                    raise _CopyCancelled()
                _copy_set(message="Checking the files of %s already on the PS5..." % item["folder"])
                existing = _remote_size_map(client, remote)
                # Remove .part files left by an earlier cancelled upload.
                for rel in [key for key in existing if key.endswith(".part")]:
                    try:
                        client.delete(posixpath.join(remote, *rel.split("/")))
                    except ftpclient.FTPError:
                        pass
                    existing.pop(rel, None)
                # Files on the PS5 that are not in this copy are left from an older copy:
                # remove them, so the folder matches the copy on this PC.
                wanted = {rel for _full, rel, _size in plan["files"]}
                for rel in sorted(existing):
                    if rel in wanted:
                        continue
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    client.delete(posixpath.join(remote, *rel.split("/")))
                    existing.pop(rel, None)
                _copy_set(message="Copying %s to the PS5..." % _folders_label(items))
                try:
                    client.makedirs(remote)
                except ftpclient.FTPError as exc:
                    raise DumperError("Cannot make the folder %s on the PS5. %s" % (remote, exc)) from exc
                for rel_dir in plan["dirs"]:
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    try:
                        client.makedirs(posixpath.join(remote, *rel_dir.split("/")))
                    except ftpclient.FTPError as exc:
                        raise DumperError("Cannot make the folder %s on the PS5. %s" % (rel_dir, exc)) from exc
                for full, rel, size in plan["files"]:
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    _copy_set(currentFile=rel)
                    if existing.get(rel) == size:
                        with _copy_lock:
                            _copy["copiedBytes"] += size
                            _copy["filesDone"] += 1
                            _copy["skippedFiles"] += 1
                        continue
                    target = posixpath.join(remote, *rel.split("/"))
                    if rel in existing:
                        try:
                            client.delete(target)
                        except ftpclient.FTPError as exc:
                            raise ftpclient.FTPError("Cannot replace %s on the PS5. %s" % (rel, exc)) from exc
                    part_remote = target + ".part"
                    try:
                        with open(full, "rb") as local_file:
                            client.ftp.storbinary(
                                "STOR " + part_remote, _UploadReader(local_file), blocksize=256 * 1024,
                            )
                    except _CopyCancelled:
                        raise
                    except ftplib.all_errors as exc:
                        raise ftpclient.FTPError("PS5 FTP error: %s" % (str(exc) or exc.__class__.__name__)) from exc
                    try:
                        client.rename(part_remote, target)
                    except ftpclient.FTPError as exc:
                        raise ftpclient.FTPError("Cannot save %s on the PS5. %s" % (rel, exc)) from exc
                    with _copy_lock:
                        _copy["filesDone"] += 1
                if plan["info"] is not None:
                    try:
                        info_remote = _info_remote(remote)
                        client.makedirs(posixpath.dirname(info_remote))
                        client.write_text(info_remote, plan["info"])
                    except ftpclient.FTPError:
                        notes.append("%s.dump-info.json was not uploaded" % item["folder"])
                _copy_folder_set(index, state="done")

            _copy_set(message="Checking the copied file sizes on the PS5...")
            missing = 0
            for index, item in enumerate(items):
                plan = plans[index]
                remote_sizes = _remote_size_map(client, item["remote"])
                folder_missing = 0
                for _full, rel, size in plan["files"]:
                    if remote_sizes.get(rel) != size:
                        folder_missing += 1
                missing += folder_missing
                _copy_folder_set(index, state="done" if not folder_missing else "error")
            if missing:
                raise ftpclient.FTPError("%d files on the PS5 do not match the sizes on this PC." % missing)

            # ShadowMountPlus starts a game from its folder only when its executables
            # are FSELF files. A dump made with the FSELF option off keeps plain ELF
            # files, so the App Dumper turns them into FSELF files now (POST
            # /api/dumps/fself, the same as its FSELF button). This needs the App
            # Dumper on; without it the files are still copied, with a note.
            game_items = [item for item in items if item.get("kind") == "game"]
            fself_files = 0
            if game_items:
                _copy_set(message="Making the game files start from their folder...")
                host = str((ftp_cfg or {}).get("host") or "").strip()
                port = find(host, cached_port(host)) if host else None
                if not port:
                    notes.append(
                        "The App Dumper is off, so the game files were left as plain ELF files. Start App "
                        "Dumper, then press Copy to PS5 again to turn them into FSELF files"
                    )
                for item in game_items:
                    if _copy_cancel.is_set():
                        raise _CopyCancelled()
                    if not port:
                        break
                    dir_name = posixpath.dirname(item["remote"])[len(item["mount"]):].strip("/")
                    _copy_set(message="Turning the files of %s into FSELF files..." % item["folder"])
                    try:
                        result = fself_dump(host, port, ftp_cfg, item["mount"], dir_name, item["folder"])
                    except DumperError as exc:
                        if exc.status in (404, 405):
                            reason = "this App Dumper version has no FSELF option; update the App Dumper"
                        else:
                            reason = str(exc)
                        notes.append(
                            "%s was not turned into FSELF files (%s). "
                            "Press Copy to PS5 again later, or press FSELF on its Dumps page in the App Dumper"
                            % (item["folder"], reason)
                        )
                        continue
                    try:
                        converted = max(0, int(result.get("converted") or 0))
                    except (TypeError, ValueError):
                        converted = 0
                    fself_files += converted
                if fself_files:
                    notes.append(
                        "%d file%s in the game folder %s became FSELF file%s"
                        % (fself_files, "" if fself_files == 1 else "s", game_items[0]["folder"],
                           "" if fself_files == 1 else "s")
                    )
            note = (" " + "; ".join(notes) + ".") if notes else ""

        _copy_set(
            state="done", finishedAt=time.time(), verified=True, currentFile="",
            message="Copied %d files (%s) from %s to the PS5. The sizes match the files on this PC.%s" % (
                total_files, _fmt_size(total_bytes), _folders_label(items), note,
            ),
        )
        message = "Copied the dump %s to the PS5 (%s, %s).%s" % (
            title or items[0]["folder"], _folders_label(items), _fmt_size(total_bytes), note,
        )
        history.add(
            "restore", title or items[0]["folder"], target=items[0].get("mount") or items[0]["remote"],
            size=total_bytes, message=message,
        )
    except _CopyCancelled:
        _copy_set(
            state="cancelled", finishedAt=time.time(), currentFile="",
            message="Copy cancelled. Files already on the PS5 stay; press Copy to PS5 again to continue.",
        )
    except Exception as exc:
        _copy_set(
            state="error", finishedAt=time.time(), error=str(exc), currentFile="",
            message="The copy to the PS5 stopped: %s" % exc,
        )


def _fmt_size(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024.0
    return "%d B" % size


def start_copy(ftp_cfg, items, title=""):
    """Start copying dump folders (game and its DLC) from the PS5 to data/dumps/<folder>.

    items: [{mount, dir, folder, title, kind, bytes}], as returned by api_games() or scan_dumps().
    """
    if not isinstance(items, list) or not items:
        raise DumperError("Pick a dump to copy.")
    if len(items) > MAX_COPY_FOLDERS:
        raise DumperError("Too many folders for one copy. Pick fewer folders.")
    cfg = ftp_cfg or {}
    if not str(cfg.get("host") or "").strip():
        raise DumperError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    settings.ensure_dirs()
    real_root = os.path.realpath(settings.DUMPS_DIR)
    clean = []
    seen = set()
    for raw in items:
        if not isinstance(raw, dict):
            raise DumperError("The dump list is not valid.")
        mount = safe_mount(raw.get("mount"))
        rel = safe_rel(raw.get("dir") or "")
        folder = safe_folder(raw.get("folder"))
        remote = remote_path(mount, rel, folder)
        key = (mount, rel, folder)
        if key in seen:
            continue
        seen.add(key)
        local = os.path.join(settings.DUMPS_DIR, folder)
        real_local = os.path.realpath(local)
        if os.path.dirname(real_local) != real_root:
            raise DumperError("The dump folder name is not valid.")
        if os.path.exists(local) and not os.path.isdir(local):
            raise DumperError("A file with the name %s is in the dumps folder on this PC." % folder)
        try:
            expected = max(0, int(raw.get("bytes") or 0))
        except (TypeError, ValueError):
            expected = 0
        kind = "dlc" if is_dlc_folder(folder) else "game"
        clean.append({
            "mount": mount, "dir": rel, "folder": folder, "remote": remote, "local": local,
            "kind": kind, "title": str(raw.get("title") or folder), "bytes": expected,
        })
    if not clean:
        raise DumperError("Pick a dump to copy.")

    # Expected size is a hint only (copies resume and skip equal files); reserve
    # 512 MB for other work on this PC.
    needed = 0
    for item in clean:
        local_bytes = 0
        if os.path.isdir(item["local"]):
            try:
                local_bytes = _dir_stats(item["local"])["bytes"]
            except OSError:
                local_bytes = 0
        if item["bytes"] > 0:
            needed += max(0, item["bytes"] - local_bytes)
    try:
        free = shutil.disk_usage(settings.DUMPS_DIR).free
    except OSError:
        free = None
    if free is not None and needed > 0 and free < needed + MIN_FREE_SPACE:
        raise DumperError(
            "This PC does not have enough free disk space for this dump. %s is needed and %s is free."
            % (_fmt_size(needed), _fmt_size(free))
        )

    primary = clean[0]
    worker_args = (dict(cfg), clean, str(title or primary["title"] or primary["folder"]))
    # Check and reserve the single copy slot in one lock section so two quick
    # requests cannot start two workers on the same job state.
    with _copy_lock:
        if _copy["state"] in ("starting", "planning", "running"):
            raise DumperError(
                "A copy is already running (%s). Wait for it to finish or cancel it first."
                % (_copy["folder"] or "a dump")
            )
        _copy_cancel.clear()
        _copy.update({
            "state": "starting", "direction": "download", "folder": primary["folder"],
            "title": worker_args[2],
            "folders": [
                {"folder": item["folder"], "remote": item["remote"], "title": item["title"],
                 "kind": item["kind"], "bytes": item["bytes"], "files": 0, "state": "waiting",
                 "verified": False}
                for item in clean
            ],
            "mount": primary["mount"], "remote": primary["remote"], "local": primary["local"],
            "totalBytes": sum(item["bytes"] for item in clean), "copiedBytes": 0,
            "totalFiles": 0, "filesDone": 0, "skippedFiles": 0, "currentFile": "",
            "message": "Starting the copy...", "error": "", "verified": False,
            "startedAt": 0.0, "finishedAt": 0.0,
        })
    worker = threading.Thread(
        target=_copy_worker, args=worker_args, name="ps5-dump-copy", daemon=True,
    )
    try:
        worker.start()
    except Exception as exc:
        _copy_set(state="error", error=str(exc), message="The copy could not start: %s" % exc)
        raise DumperError("The copy could not start. [%s]" % exc) from exc
    return copy_status()


def start_upload(ftp_cfg, items, title="", mount="", overwrite=False):
    """Start copying dump folders from data/dumps on this PC back to the PS5.

    Game folders go to <mount>/homebrew/<folder> (where ShadowMountPlus scans for
    play-ready games). DLC folders go to <mount>/homebrew/ps5-app-dumper/dumps/<folder>
    so they stay out of the game scan paths.

    items: [{folder, title, kind}].
    """
    if not isinstance(items, list) or not items:
        raise DumperError("Pick a dump to copy to the PS5.")
    if len(items) > MAX_COPY_FOLDERS:
        raise DumperError("Too many folders for one copy. Pick fewer folders.")
    cfg = ftp_cfg or {}
    if not str(cfg.get("host") or "").strip():
        raise DumperError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    mount = safe_mount(mount)
    settings.ensure_dirs()
    real_root = os.path.realpath(settings.DUMPS_DIR)
    clean = []
    seen = set()
    for raw in items:
        if not isinstance(raw, dict):
            raise DumperError("The dump list is not valid.")
        folder = safe_folder(raw.get("folder"))
        if not is_dump_folder(folder):
            raise DumperError("%s is not a game or DLC dump folder." % folder)
        if folder in seen:
            continue
        seen.add(folder)
        local = os.path.realpath(os.path.join(real_root, folder))
        if os.path.dirname(local) != real_root or not os.path.isdir(local):
            raise DumperError("The dump folder %s is not on this PC." % folder)
        kind = "dlc" if is_dlc_folder(folder) else "game"
        remote = upload_remote(mount, folder)
        clean.append({
            "folder": folder, "kind": kind, "local": local, "remote": remote,
            "title": str(raw.get("title") or folder), "mount": mount,
        })
    if not clean:
        raise DumperError("Pick a dump to copy to the PS5.")

    primary = clean[0]
    # overwrite is accepted for the API; the copy always keeps same-size files on the PS5.
    worker_args = (dict(cfg), clean, str(title or primary["title"] or primary["folder"]))
    with _copy_lock:
        if _copy["state"] in ("starting", "planning", "running"):
            raise DumperError(
                "A copy is already running (%s). Wait for it to finish or cancel it first."
                % (_copy["folder"] or "a dump")
            )
        _copy_cancel.clear()
        _copy.update({
            "state": "starting", "direction": "upload", "folder": primary["folder"],
            "title": worker_args[2],
            "folders": [
                {"folder": item["folder"], "remote": item["remote"], "title": item["title"],
                 "kind": item["kind"], "bytes": 0, "files": 0, "state": "waiting",
                 "verified": False}
                for item in clean
            ],
            "mount": mount, "remote": primary["remote"], "local": primary["local"],
            "totalBytes": 0, "copiedBytes": 0, "totalFiles": 0, "filesDone": 0,
            "skippedFiles": 0, "currentFile": "", "message": "Starting the copy...",
            "error": "", "verified": False, "startedAt": 0.0, "finishedAt": 0.0,
        })
    worker = threading.Thread(
        target=_upload_worker, args=worker_args, name="ps5-dump-upload", daemon=True,
    )
    try:
        worker.start()
    except Exception as exc:
        _copy_set(state="error", error=str(exc), message="The copy could not start: %s" % exc)
        raise DumperError("The copy could not start. [%s]" % exc) from exc
    return copy_status()


# ---------------------------------------------------------------------------
#  Dumps on this PC
# ---------------------------------------------------------------------------

_pc_lock = threading.Lock()
_pc_cache = {"time": 0.0, "items": []}


def invalidate_pc_cache():
    with _pc_lock:
        _pc_cache["time"] = 0.0


def local_dump_dir(folder=""):
    """Return the checked local folder path for a dump folder name ('' = root)."""
    settings.ensure_dirs()
    root = os.path.realpath(settings.DUMPS_DIR)
    if not folder:
        return root
    name = safe_folder(folder)
    path = os.path.realpath(os.path.join(root, name))
    if os.path.dirname(path) != root:
        raise DumperError("The dump folder name is not valid.")
    return path


def list_pc_dumps(force=False):
    """List the dump folders saved in data/dumps with size and file count."""
    settings.ensure_dirs()
    now = time.time()
    copy = copy_status()
    with _pc_lock:
        fresh = _pc_cache["time"] > 0 and now - _pc_cache["time"] < 20.0
        # While a copy writes into data/dumps, do not walk the growing folder
        # on every poll: the list is refreshed when the copy ends.
        if not force and (fresh or (copy["active"] and _pc_cache["time"] > 0)):
            return [dict(item) for item in _pc_cache["items"]]
    items = []
    try:
        entries = sorted(os.scandir(settings.DUMPS_DIR), key=lambda e: e.name.lower())
    except OSError:
        entries = []
    for entry in entries:
        try:
            if not entry.is_dir(follow_symlinks=False) or entry.name.startswith("."):
                continue
            stats = _dir_stats(entry.path)
            modified = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.stat(follow_symlinks=False).st_mtime))
        except OSError:
            continue
        name = entry.name
        dlc = is_dlc_folder(name)
        game = (not dlc) and is_game_folder(name)
        info = _local_info(name)
        items.append({
            "folder": name,
            "path": os.path.join(settings.DUMPS_DIR, name),
            "bytes": stats["bytes"],
            "files": stats["files"],
            "modified": modified,
            "hasEboot": stats["hasEboot"],
            "isDump": stats["hasEboot"] or stats["hasSceSys"],
            "copying": bool(copy["active"] and any(f.get("folder") == name for f in copy.get("folders") or [])),
            "isDlc": dlc,
            "kind": "dlc" if dlc else ("game" if game else "other"),
            "valid": dlc or game,
            "titleId": folder_title_id(name),
            "infoTitle": str(info.get("title") or "")[:120],
            "hasInfo": os.path.isfile(_local_info_path(name)),
        })
    with _pc_lock:
        _pc_cache["time"] = now
        _pc_cache["items"] = [dict(item) for item in items]
    return items


def delete_pc_dump(folder):
    """Remove one dump folder (and its dump-info file) from data/dumps."""
    name = safe_folder(folder)
    path = local_dump_dir(name)
    if path == os.path.realpath(settings.DUMPS_DIR):
        raise DumperError("Pick a dump folder to remove.")
    if not os.path.isdir(path):
        raise DumperError("The dump folder %s is not on this PC." % name)
    status = copy_status()
    if status["active"] and any(item.get("folder") == name for item in status.get("folders") or []):
        raise DumperError("This dump is being copied right now. Cancel the copy first.")
    try:
        shutil.rmtree(path)
    except OSError as exc:
        raise DumperError("Cannot remove %s on this PC. [%s]" % (path, exc)) from exc
    try:
        os.remove(_local_info_path(name))
    except OSError:
        pass
    invalidate_pc_cache()
    return True


def open_folder(folder=""):
    """Open data/dumps (or one dump in it) in the file manager of this PC."""
    path = local_dump_dir(folder)
    if not os.path.isdir(path):
        raise DumperError("That folder is not on this PC.")
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606 - opens the folder the user picked
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError as exc:
        raise DumperError("Cannot open the folder. [%s]" % exc) from exc
    return True


# ---------------------------------------------------------------------------
#  Dumps found over FTP (when the App Dumper payload is not running)
# ---------------------------------------------------------------------------

_scan_lock = threading.Lock()
_scan_cache = {"key": "", "time": 0.0, "dumps": [], "error": ""}

def _parse_info(text):
    text = str(text or "")
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    out = {}
    for key in ("state", "title", "titleId", "folder"):
        match = re.search(r'"%s"\s*:\s*"([^"]*)"' % key, text)
        if match:
            out[key] = match.group(1)
    match = re.search(r'"bytes"\s*:\s*(\d+)', text)
    if match:
        out["bytes"] = int(match.group(1))
    return out


def _read_info(client, parent, folder):
    path = posixpath.join(parent, folder + INFO_SUFFIX)
    try:
        text = client.read_text(path, missing_ok=True, limit=16 * 1024)
    except ftpclient.FTPError:
        return None
    if not text:
        return None
    return _parse_info(text)


def _scan_ftp(ftp_cfg):
    dumps = []
    seen = set()
    with ftpclient.PS5FTP(ftp_cfg) as client:
        for root in FTP_ROOTS:
            try:
                entries = client.listdir(root)
            except ftpclient.FTPError:
                continue
            parts = root.strip("/").split("/")
            mount = "/data" if parts[0] == "data" else "/" + "/".join(parts[:2])
            rel = "/".join(parts[1:] if parts[0] == "data" else parts[2:])
            for entry in entries:
                if not entry["dir"]:
                    continue
                folder = entry["name"]
                if folder.startswith(".") or "/" in folder or "\\" in folder:
                    continue
                # The payload writes <folder>.dump-info.json next to the folder, in the dumps dir.
                info = _read_info(client, root, folder)
                dlc = is_dlc_folder(folder)
                game = (not dlc) and is_game_folder(folder)
                if info is None and not (dlc or game):
                    continue
                if entry["path"] in seen:
                    continue
                seen.add(entry["path"])
                title_id = str(info.get("titleId") or info.get("title_id") or "") if info else ""
                if not TITLE_RE.match(title_id):
                    title_id = folder_title_id(folder)
                state = str(info.get("state") or "") if info else ""
                try:
                    size = int(info.get("bytes") or 0) if info else 0
                except (TypeError, ValueError):
                    size = 0
                dumps.append({
                    "mount": mount, "dir": rel, "folder": folder,
                    "titleId": title_id, "title": str((info or {}).get("title") or title_id or folder),
                    "state": state, "internal": mount == "/data", "inUse": False,
                    "bytes": size, "remote": entry["path"], "source": "ftp",
                    "isDlc": dlc, "kind": "dlc" if dlc else "game",
                    "onPc": os.path.isdir(os.path.join(settings.DUMPS_DIR, folder)),
                })
    dumps.sort(key=lambda item: (item["internal"], item["folder"].lower()))
    return dumps


def scan_dumps(ftp_cfg, force=False):
    """Find dump folders on the PS5 over FTP. Returns (dumps, error_text)."""
    host = str((ftp_cfg or {}).get("host") or "").strip()
    if not host:
        return [], "No PS5 address is set."
    key = "%s:%s" % (host, (ftp_cfg or {}).get("ftp_port") or 2121)
    with _scan_lock:
        if not force and _scan_cache["key"] == key and time.time() - _scan_cache["time"] < 20.0:
            return [dict(item) for item in _scan_cache["dumps"]], _scan_cache["error"]
    try:
        dumps = _scan_ftp(ftp_cfg)
        error = ""
    except ftpclient.FTPError as exc:
        dumps, error = [], str(exc)
    with _scan_lock:
        _scan_cache.update({"key": key, "time": time.time(), "dumps": [dict(d) for d in dumps], "error": error})
    return dumps, error
