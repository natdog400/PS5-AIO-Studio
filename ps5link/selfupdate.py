"""Self-update for the Windows .exe: download the release exe next to this app and restart.

A newer build goes into the same folder as the running .exe. The user starts the
update from Settings. The app checks the SHA-256 from GitHub, starts the new .exe
with the same port, stops its server and exits. Nothing installs by itself.
"""

import hashlib
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__, appupdate

CHUNK = 256 * 1024
ACTIVE = ("checking", "downloading", "verifying", "restarting")

_lock = threading.Lock()
_job = {
    "state": "idle", "received": 0, "total": 0, "percent": 0,
    "message": "", "path": "", "error": "",
}


class SelfUpdateError(Exception):
    pass


def current_exe():
    """Path of the running .exe, or '' when the app runs from Python source."""
    if not getattr(sys, "frozen", False):
        return ""
    return sys.executable


def status():
    with _lock:
        return dict(_job)


def _set(**values):
    with _lock:
        _job.update(values)


def reset_job():
    _set(state="idle", received=0, total=0, percent=0, message="", path="", error="")


def target_path(exe_path, asset_name):
    """Where the downloaded exe goes: next to the running exe.

    When the name is the name of the running exe (same version rebuild), use
    '<name>-new.exe' so Windows can keep the running file open.
    """
    folder = os.path.dirname(os.path.abspath(exe_path))
    name = os.path.basename(str(asset_name or ""))
    if len(name) <= 4 or not name.lower().endswith(".exe"):
        raise SelfUpdateError("The release file is not a Windows .exe.")
    path = os.path.join(folder, name)
    if os.path.normcase(path) == os.path.normcase(os.path.abspath(exe_path)):
        stem = name[:-4]
        path = os.path.join(folder, stem + "-new.exe")
        count = 2
        while os.path.exists(path):
            path = os.path.join(folder, stem + "-new%d.exe" % count)
            count += 1
    return path


def download(url, dest, sha256, size, progress=None, opener=None, timeout=30):
    """Download url to dest.part, check size and SHA-256, then move it to dest."""
    if not url:
        raise SelfUpdateError("The release has no download link for the .exe.")
    want = str(sha256 or "").lower()
    if len(want) != 64:
        raise SelfUpdateError("GitHub did not show a SHA-256 for the release .exe. The update stopped.")
    part = dest + ".part"
    digest = hashlib.sha256()
    got = 0
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PS5AIOStudio/" + __version__})
        with open_url(req, timeout=timeout) as res, open(part, "wb") as out:
            while True:
                block = res.read(CHUNK)
                if not block:
                    break
                out.write(block)
                digest.update(block)
                got += len(block)
                if progress:
                    progress(got, int(size or 0))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        _remove(part)
        reason = getattr(exc, "reason", exc)
        raise SelfUpdateError("Cannot download the new app: %s" % (str(reason)[:160] or "no answer"))
    if size and got != int(size):
        _remove(part)
        raise SelfUpdateError("The download is %d bytes, but GitHub says %d bytes. The update stopped." % (got, int(size)))
    if digest.hexdigest() != want:
        _remove(part)
        raise SelfUpdateError("The downloaded app has a different SHA-256. It was removed and not started.")
    os.replace(part, dest)
    return dest


def _remove(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def launch(new_exe, args, env=None):
    """Start the new exe on its own (it keeps running when this app exits)."""
    if not os.path.exists(new_exe):
        raise SelfUpdateError("The downloaded app file is not there.")
    child_env = dict(os.environ if env is None else env)
    # A one-file .exe must unpack its own copy of the bundled files.
    child_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    kwargs = {
        "cwd": os.path.dirname(os.path.abspath(new_exe)),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": child_env,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    try:
        return subprocess.Popen([new_exe] + list(args), **kwargs)
    except OSError as exc:
        raise SelfUpdateError("Cannot start the new app: %s" % exc)


def wait_ready(port, timeout=25, host="127.0.0.1"):
    """Wait until an app server answers /api/config on this port. True when it does."""
    deadline = time.time() + max(1, float(timeout))
    url = "http://%s:%d/api/config" % (host, int(port))
    while time.time() < deadline:
        try:
            req = urllib.request.Request(url, headers={"X-Studio": "1"})
            with urllib.request.urlopen(req, timeout=1.5) as res:
                res.read(1024)
            return True
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(0.5)
    return False


def start(restart_args, restart_fn, exe_path=None, check_fn=None, download_fn=None, restart=True):
    """Start the update job in the background and return the job state.

    restart_fn(new_exe, args) starts the new exe and stops this app.

    With restart=True the worker is not a daemon thread. The server runs in the main
    thread: after restart_fn stops it, the main thread ends. A daemon worker would be
    killed there, before it can wait for the new exe or start the old exe again.
    """
    exe = current_exe() if exe_path is None else exe_path
    if not exe:
        raise SelfUpdateError(
            "Self-update works only for the Windows .exe app. Download the release from GitHub instead."
        )
    with _lock:
        if _job["state"] in ACTIVE:
            return dict(_job)
        _job.update({
            "state": "checking", "received": 0, "total": 0, "percent": 0,
            "message": "Asking GitHub Releases for the newest app...", "path": "", "error": "",
        })
    worker = threading.Thread(
        target=_worker,
        args=(exe, list(restart_args or []), restart_fn, check_fn, download_fn, restart),
        name="ps5-self-update",
        daemon=not restart,
    )
    worker.start()
    return status()


def _worker(exe, args, restart_fn, check_fn, download_fn, restart):
    try:
        # The download always asks GitHub again: a saved check can point to an
        # asset that was replaced on the release.
        release = check_fn() if check_fn else appupdate.latest_release(refresh=True)
        if not release.get("update_available"):
            raise SelfUpdateError("You have the newest version of the app.")
        asset = release.get("asset") or {}
        dest = target_path(exe, asset.get("name") or "")
        total = int(asset.get("size") or 0)
        _set(state="downloading", total=total, percent=0, message="Downloading %s..." % asset.get("name"))

        def progress(got, size):
            _set(received=got, total=size or total, percent=min(100, int(got * 100 / size)) if size else 0)

        (download_fn or download)(asset.get("url"), dest, asset.get("sha256"), asset.get("size"), progress)
        _set(
            state="verifying", percent=100, received=total, total=total, path=dest,
            message="Downloaded %s. The SHA-256 matches." % os.path.basename(dest),
        )
        if not restart:
            _set(state="done", message="Saved %s next to this app." % dest)
            return
        _set(state="restarting", message="Starting the new app...")
        restart_fn(dest, args)
    except SelfUpdateError as exc:
        _set(state="error", error=str(exc), message=str(exc))
    except appupdate.AppUpdateError as exc:
        _set(state="error", error=str(exc), message=str(exc))
    except Exception as exc:
        text = "Unexpected update error: %s" % exc
        _set(state="error", error=text, message=text)
