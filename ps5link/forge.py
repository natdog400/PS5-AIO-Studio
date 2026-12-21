"""Convert game dumps saved on this PC with the PS5 Dump Forge command-line tool.

The tool is downloaded from the PS5 Dump Forge GitHub release on first use and kept
in data/tools. One conversion runs at a time in a background thread; the JSON
progress lines of the tool are turned into a status the web page shows as a bar.
"""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__, dumper, settings

CLI_REPO = "quer3q/ps5-dump-forge"
LATEST_URL = "https://api.github.com/repos/%s/releases/latest" % CLI_REPO
USER_AGENT = "ProsperoStudio/" + __version__
TOOLS_DIR = os.path.join(settings.DATA_DIR, "tools")
MIN_FREE = 1024 * 1024 * 1024  # ask for at least 1 GB free on the dump drive
LOG_TAIL = 12

FORMATS = {
    "pkg": {"label": "FPKG (.pkg)", "ext": ".pkg", "kraken": True},
    "ffpkg": {"label": "FFPKG (.ffpkg)", "ext": ".ffpkg", "kraken": False},
    "exfat": {"label": "exFAT (.exfat)", "ext": ".exfat", "kraken": False},
}

STAGE_LABELS = {
    "preflight": "Checking the tool and files",
    "plan": "Planning the file list",
    "check": "Checking the dump",
    "compress": "Compressing the game data",
    "compress-assets": "Compressing the game assets",
    "pack": "Packing the files",
    "sign": "Signing the files",
    "write": "Writing the output file",
    "verify": "Checking the output file",
    "finalize": "Finishing the output file",
    "hash": "Hashing the files",
    "copy": "Copying the files",
    "done": "Done",
}


class ForgeError(Exception):
    def __init__(self, message, status=400, exists=False):
        super().__init__(message)
        self.status = status
        self.exists = exists


class _Cancelled(Exception):
    pass


_lock = threading.Lock()
_cancel = threading.Event()
_proc = {"p": None}
_state = {
    "active": False, "state": "idle", "message": "", "error": "",
    "folder": "", "title": "", "format": "", "formatLabel": "",
    "output": "", "outputName": "", "outputBytes": 0,
    "stage": "", "stageLabel": "", "stageDone": 0, "stageTotal": 0,
    "done": 0, "total": 0, "speed": 0.0, "eta": None,
    "cliVersion": "", "startedAt": 0.0, "finishedAt": 0.0, "log": [],
}


def _fmt_size(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _cli_path():
    name = "ps5-dump-forge-cli.exe" if os.name == "nt" else "ps5-dump-forge-cli"
    return os.path.join(TOOLS_DIR, name)


def _meta_path():
    return os.path.join(TOOLS_DIR, "ps5-dump-forge-cli.json")


def _flag_os():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _flag_arch():
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    return "x86-64"


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _download(url, dest=None):
    """Download url to dest (or return the bytes when dest is None)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            if dest is None:
                return resp.read()
            with open(dest, "wb") as out:
                while True:
                    if _cancel.is_set():
                        raise _Cancelled()
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            return b""
    except urllib.error.HTTPError as exc:
        raise ForgeError("GitHub answered HTTP %d for the PS5 Dump Forge download." % exc.code) from exc
    except (OSError, ValueError) as exc:
        raise ForgeError("Cannot download the PS5 Dump Forge tool. [%s]" % exc) from exc


def _pick_asset(assets):
    """Pick the command-line tool asset for this PC from a release asset list."""
    suffix = "-%s-%s" % (_flag_os(), _flag_arch())
    exe = ".exe" if os.name == "nt" else ""
    for asset in assets or []:
        name = str(asset.get("name") or "")
        low = name.lower()
        if low.startswith("ps5-dump-forge-cli-") and low.endswith(suffix + exe):
            return asset
    return None


def ensure_cli(note=None):
    """Return the path of the PS5 Dump Forge CLI, downloading it on first use."""
    path = _cli_path()
    if os.path.isfile(path) and os.path.getsize(path) > 1024 * 1024:
        return path
    os.makedirs(TOOLS_DIR, exist_ok=True)
    if note:
        note("Getting the PS5 Dump Forge tool from GitHub...")
    req = urllib.request.Request(
        LATEST_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            release = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise ForgeError("GitHub is limiting requests right now. Wait a few minutes and try again.") from exc
        raise ForgeError("Cannot get the PS5 Dump Forge release from GitHub (HTTP %d)." % exc.code) from exc
    except (OSError, ValueError) as exc:
        raise ForgeError("Cannot get the PS5 Dump Forge release from GitHub. [%s]" % exc) from exc
    if not isinstance(release, dict):
        raise ForgeError("GitHub did not return a PS5 Dump Forge release.")
    assets = release.get("assets") or []
    asset = _pick_asset(assets)
    if asset is None:
        raise ForgeError(
            "The PS5 Dump Forge release has no PC tool for this system (%s %s)."
            % (_flag_os(), _flag_arch())
        )
    name = str(asset.get("name") or "")
    size = int(asset.get("size") or 0)
    if note:
        note("Downloading %s%s..." % (name, (" (%s)" % _fmt_size(size)) if size else ""))
    tmp = path + ".part"
    try:
        _download(str(asset.get("browser_download_url") or ""), tmp)
        if size and os.path.getsize(tmp) != size:
            raise ForgeError("The PS5 Dump Forge download is not complete. Try again.")
        sums_asset = next(
            (a for a in assets if str(a.get("name") or "") == "SHA256SUMS"), None
        )
        if sums_asset:
            if note:
                note("Checking the PS5 Dump Forge file...")
            text = _download(str(sums_asset.get("browser_download_url") or "")).decode("utf-8", "replace")
            expected = ""
            for line in text.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[-1].lstrip("*") == name:
                    expected = parts[0].lower()
                    break
            if expected and _sha256_file(tmp) != expected:
                raise ForgeError("The PS5 Dump Forge download failed its SHA-256 check. Try again.")
        os.replace(tmp, path)
        if os.name != "nt":
            try:
                os.chmod(path, 0o755)
            except OSError:
                pass
        try:
            with open(_meta_path(), "w", encoding="utf-8") as f:
                json.dump({"version": str(release.get("tag_name") or ""), "asset": name}, f)
        except OSError:
            pass
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    if note:
        note("PS5 Dump Forge %s is ready." % str(release.get("tag_name") or ""))
    return path


def _cli_version():
    try:
        with open(_meta_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return str(data.get("version") or "")
    except (OSError, ValueError):
        return ""


def _load_title(folder):
    try:
        with open(os.path.join(settings.DUMPS_DIR, folder + ".dump-info.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("title"):
            return str(data["title"])
    except (OSError, ValueError):
        pass
    return folder


def _stage_label(stage):
    text = str(stage or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low in STAGE_LABELS:
        return STAGE_LABELS[low]
    return low.replace("_", " ").replace("-", " ").capitalize()


def status():
    with _lock:
        snap = dict(_state)
        snap["log"] = list(_state["log"])
    state = snap["state"]
    snap["active"] = state in ("preparing", "running")
    total = int(snap.get("total") or 0)
    done = int(snap.get("done") or 0)
    snap["percent"] = round(min(100.0, done * 100.0 / total), 1) if total > 0 else 0.0
    speed = float(snap.get("speed") or 0)
    now = time.time()
    if snap["active"] and state == "running" and snap.get("startedAt"):
        if speed <= 0 and done > 0:
            elapsed = max(0.2, now - float(snap["startedAt"]))
            speed = done / elapsed
        snap["speed"] = speed
        snap["eta"] = int(max(0, total - done) / speed) if (speed > 1 and total > done) else None
    else:
        snap["speed"] = 0.0
        snap["eta"] = None
    out = str(snap.get("output") or "")
    snap["outputExists"] = bool(out and os.path.isfile(out))
    if snap["outputExists"]:
        try:
            snap["outputBytes"] = os.path.getsize(out)
        except OSError:
            pass
    snap["cliReady"] = os.path.isfile(_cli_path())
    snap["cliVersion"] = snap.get("cliVersion") or _cli_version()
    snap["formats"] = [
        {"id": key, "label": FORMATS[key]["label"]} for key in ("pkg", "ffpkg", "exfat")
    ]
    return snap


def _terminate(proc):
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    except Exception:
        pass


def _cleanup_output(out_path):
    out_dir = os.path.dirname(out_path)
    base = os.path.basename(out_path)
    try:
        names = os.listdir(out_dir)
    except OSError:
        return
    for name in names:
        if name == base or (name.startswith(base + ".") and name.endswith(".part")):
            try:
                os.remove(os.path.join(out_dir, name))
            except OSError:
                pass


def _note(message, append=True):
    text = str(message or "").strip()[:300]
    if not text:
        return
    with _lock:
        _state["message"] = text
        if append:
            tail = list(_state["log"])
            tail.append(text)
            _state["log"] = tail[-LOG_TAIL:]


def _worker(folder_path, folder, fmt, out_path):
    work_path = out_path
    try:
        if _cancel.is_set():
            raise _Cancelled()
        cli = ensure_cli(_note)
        if _cancel.is_set():
            raise _Cancelled()
        with _lock:
            _state.update(state="running", stage="", stageLabel="", done=0, total=0,
                          stageDone=0, stageTotal=0, speed=0.0, eta=None)
        # Replace an existing file only after the new build succeeds. Build into a
        # temporary name first and swap it in at the end, so a failed or cancelled
        # conversion keeps the old package as it was.
        if os.path.exists(out_path):
            root, ext = os.path.splitext(out_path)
            work_path = root + ".forge-new" + ext
            try:
                if os.path.exists(work_path):
                    os.remove(work_path)
            except OSError as exc:
                raise ForgeError("Cannot replace %s. [%s]" % (os.path.basename(out_path), exc)) from exc
        free = shutil.disk_usage(settings.DUMPS_DIR).free
        if free < MIN_FREE:
            raise ForgeError(
                "This PC has less than %s free on the drive with data/dumps. Free some space first."
                % _fmt_size(MIN_FREE)
            )
        cmd = [cli, "convert", folder_path, "--to", fmt]
        if FORMATS[fmt].get("kraken"):
            cmd += ["--kraken", "fast"]
        cmd += ["-o", work_path]
        with _lock:
            _state.update(
                startedAt=time.time(), state="running",
                message="Starting the %s build..." % FORMATS[fmt]["label"],
            )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, cwd=folder_path, creationflags=flags,
            )
        except OSError as exc:
            raise ForgeError("Cannot start the PS5 Dump Forge tool. [%s]" % exc) from exc
        with _lock:
            _proc["p"] = proc
        last_err = ""
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            if line.startswith("{"):
                try:
                    evt = json.loads(line)
                except ValueError:
                    evt = None
                if isinstance(evt, dict) and evt.get("kind") == "progress":
                    stage = str(evt.get("stage") or "")
                    label = _stage_label(stage)
                    done = int(evt.get("done") or 0)
                    total = int(evt.get("total") or 0)
                    speed = float(evt.get("bytes_per_s") or 0)
                    with _lock:
                        _state.update(
                            stage=stage, stageLabel=label,
                            stageDone=int(evt.get("stage_done") or 0),
                            stageTotal=int(evt.get("stage_total") or 0),
                            done=done, total=total, speed=speed,
                            message=(label + "...") if label else "Working...",
                        )
                    continue
                if isinstance(evt, dict):
                    kind = str(evt.get("kind") or "")
                    text = str(evt.get("message") or evt.get("error") or "")
                    if kind == "error" and text:
                        last_err = text[:300]
                    if text:
                        _note(text, append=(kind != "progress"))
                    continue
            low = line.lower()
            if any(word in low for word in ("error", "failed", "cannot", "refused", "panic", "fatal")):
                last_err = line[:300]
            _note(line)
        rc = proc.wait()
        with _lock:
            _proc["p"] = None
        if _cancel.is_set():
            raise _Cancelled()
        if rc != 0 or not os.path.isfile(work_path):
            with _lock:
                tail = [x for x in _state["log"] if x]
            detail = last_err or (tail[-1] if tail else "") or ("exit code %s" % rc)
            raise ForgeError(
                "PS5 Dump Forge could not build the %s. %s" % (FORMATS[fmt]["label"], detail)
            )
        if work_path != out_path:
            try:
                os.replace(work_path, out_path)
            except OSError as exc:
                raise ForgeError("Cannot replace %s. [%s]" % (os.path.basename(out_path), exc)) from exc
        size = os.path.getsize(out_path)
        with _lock:
            _state.update(
                state="done", finishedAt=time.time(), stage="done", stageLabel="Done",
                percent=100.0, done=size, total=size, speed=0.0, eta=None,
                outputBytes=size, message="",
            )
        _note(
            "%s saved to data/dumps/%s (%s)."
            % (FORMATS[fmt]["label"], os.path.basename(out_path), _fmt_size(size)),
            append=True,
        )
    except _Cancelled:
        with _lock:
            proc = _proc.get("p")
        _terminate(proc)
        _cleanup_output(work_path)
        kept = work_path != out_path and os.path.isfile(out_path)
        with _lock:
            _state.update(
                state="cancelled", finishedAt=time.time(), speed=0.0, eta=None,
                message="Conversion cancelled. The unfinished output file was removed."
                + (" The old file is unchanged." if kept else ""),
            )
    except ForgeError as exc:
        _cleanup_output(work_path)
        with _lock:
            _state.update(
                state="error", finishedAt=time.time(), error=str(exc), message=str(exc),
                speed=0.0, eta=None,
            )
    except Exception as exc:
        with _lock:
            proc = _proc.get("p")
        _terminate(proc)
        _cleanup_output(work_path)
        with _lock:
            _state.update(
                state="error", finishedAt=time.time(), speed=0.0, eta=None,
                error="Conversion stopped: %s" % exc, message="Conversion stopped: %s" % exc,
            )
    finally:
        with _lock:
            _state["active"] = False
            _proc["p"] = None


def start(folder="", fmt="pkg", overwrite=False):
    settings.ensure_dirs()
    try:
        name = dumper.safe_folder(str(folder or "").strip())
        path = dumper.local_dump_dir(name)
    except dumper.DumperError as exc:
        raise ForgeError(str(exc)) from exc
    if not os.path.isdir(path):
        raise ForgeError("The dump folder %s is not on this PC." % name)
    if not (os.path.isfile(os.path.join(path, "eboot.bin"))
            and os.path.isfile(os.path.join(path, "sce_sys", "param.json"))):
        raise ForgeError(
            "Pick a game dump folder with eboot.bin and sce_sys/param.json. "
            "DLC folders cannot be converted on their own."
        )
    fmt = str(fmt or "pkg").strip().lower()
    if fmt not in FORMATS:
        raise ForgeError("Pick FPKG (.pkg), FFPKG (.ffpkg) or exFAT (.exfat).")
    out_path = os.path.join(settings.DUMPS_DIR, name + FORMATS[fmt]["ext"])
    with _lock:
        if _state["active"]:
            raise ForgeError("A conversion is already running. Wait for it to finish or press Stop.")
        if os.path.exists(out_path) and not overwrite:
            raise ForgeError(
                "%s already exists on this PC. Replace it or remove it first."
                % os.path.basename(out_path),
                status=409, exists=True,
            )
        _cancel.clear()
        _proc["p"] = None
        _state.update(
            active=True, state="preparing",
            message="Getting the PS5 Dump Forge tool...", error="",
            folder=name, title=_load_title(name), format=fmt,
            formatLabel=FORMATS[fmt]["label"],
            output=out_path, outputName=os.path.basename(out_path), outputBytes=0,
            stage="", stageLabel="", stageDone=0, stageTotal=0,
            done=0, total=0, speed=0.0, eta=None,
            cliVersion=_cli_version(), startedAt=0.0, finishedAt=0.0, log=[],
        )
    thread = threading.Thread(
        target=_worker, args=(path, name, fmt, out_path),
        daemon=True, name="forge-convert",
    )
    thread.start()
    return status()


def cancel():
    with _lock:
        active = _state["active"]
        if active:
            _cancel.set()
            _state["message"] = "Stopping the conversion..."
            proc = _proc.get("p")
        else:
            proc = None
    if proc is not None:
        _terminate(proc)
    return status()
