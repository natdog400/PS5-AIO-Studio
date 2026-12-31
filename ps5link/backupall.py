"""One-press full backup: trophies, saves, settings, game list and PC sizes.

The job runs these steps in order on one background thread:

  1. trophies - `trophies.backup` copies every trophy folder to the PC.
  2. saves    - `savebulk.start(refresh=True)` backs up every save on the PS5.
  3. settings - writes a settings export JSON like Settings > Export.
  4. games    - writes a list of game dumps on the PS5 and on the PC.
  5. summary  - sums the backup folders on the PC.

Every step is read-only on the PS5. A failed step records its error, marks the
rest of the steps as skipped, and stops the job. The job can be cancelled; the
saves step is stopped through the bulk save job.
"""

import copy
import json
import os
import tempfile
import threading
import time

from ps5link import dumper, savebulk, settings, trophies

NO_HOST_MESSAGE = "No PS5 address is set. Open Settings and enter the IP address of your console."
LOCK_MESSAGE = "A full backup is already running. Wait for it to end or cancel it first."
CANCELLED_MESSAGE = "Full backup cancelled."

STEPS = (
    ("trophies", "Trophy backups"),
    ("saves", "Save backups"),
    ("settings", "Settings file"),
    ("games", "Game list"),
    ("summary", "PC backup sizes"),
)

_lock = threading.Lock()
_thread = None


class BackupAllError(Exception):
    pass


class _Cancelled(Exception):
    pass


def _empty_job():
    return {
        "active": False, "state": "idle", "step": "",
        "steps": [
            {"key": key, "label": label, "state": "pending", "message": ""}
            for key, label in STEPS
        ],
        "started": 0, "finished": 0, "ok": False, "error": "",
        "summary": {
            "trophies": None, "saves": None, "settingsFile": "",
            "gamesCount": 0, "totalBytes": 0,
        },
        "message": "",
    }


_job = _empty_job()
_cancel = {"flag": False}


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024.0
    return "%.1f GB" % value


def _now_text(ts=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts or time.time()))


def status():
    with _lock:
        return copy.deepcopy(_job)


def _set_job(**values):
    with _lock:
        _job.update(values)


def _set_step(key, state, message=""):
    with _lock:
        for step in _job["steps"]:
            if step["key"] == key:
                step["state"] = state
                step["message"] = str(message or "")[:400]
        if state == "running":
            _job["step"] = key


def _skip_pending(message):
    with _lock:
        for step in _job["steps"]:
            if step["state"] in ("pending", "running"):
                step["state"] = "skipped"
                step["message"] = str(message or "")[:400]
        _job["step"] = ""


def _cancelled():
    with _lock:
        return bool(_cancel["flag"])


def _check_cancel():
    if _cancelled():
        raise _Cancelled()


def _backup_root():
    return os.path.join(settings.BACKUP_DIR)


def _data_dir():
    return settings.DATA_DIR


def _rel_data(path):
    try:
        rel = os.path.relpath(path, _data_dir())
    except ValueError:
        return path
    return rel.replace(os.sep, "/")


def _write_json(folder, name, payload):
    """Write a JSON file into folder with a .part rename. Returns the full path."""
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, name)
    fd, part = tempfile.mkstemp(dir=folder, prefix="." + name + ".", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return target


def _dir_stats(folder):
    files = size = 0
    if not folder or not os.path.isdir(folder):
        return files, size
    for current, _dirs, names in os.walk(folder):
        for name in names:
            path = os.path.join(current, name)
            try:
                size += os.path.getsize(path)
                files += 1
            except OSError:
                pass
    return files, size


def _step_trophies(cfg):
    result = trophies.backup(cfg) or {}
    failed = list(result.get("failed") or [])
    if failed:
        raise BackupAllError(str(result.get("message") or "Trophy backup failed.")[:300])
    info = {
        "folders": len(result.get("folders") or []),
        "files": int(result.get("files") or 0),
        "bytes": int(result.get("bytes") or 0),
    }
    with _lock:
        _job["summary"]["trophies"] = info
    message = str(result.get("message") or "Trophy backups checked.")
    return message


def _step_saves(cfg):
    savebulk.start(cfg, refresh=True)
    while True:
        job = savebulk.job_status()
        if _cancelled():
            savebulk.cancel()
            raise _Cancelled()
        if not job.get("active"):
            break
        time.sleep(0.2)
    failed = list(job.get("failed") or [])
    state = str(job.get("state") or "")
    message = str(job.get("message") or "")
    if state != "done" or failed:
        raise BackupAllError(message or str(job.get("error") or "Save backup failed.")[:300])
    info = {
        "saves": int(job.get("done") or 0),
        "skipped": int(job.get("skipped") or 0),
        "files": int(job.get("filesDone") or 0),
        "bytes": int(job.get("bytesDone") or 0),
        "failed": 0,
    }
    with _lock:
        _job["summary"]["saves"] = info
    return message or "Save backups copied to this PC."


def _step_settings(stamp):
    payload = settings.export_settings()
    folder = os.path.join(_backup_root(), "settings")
    path = _write_json(folder, "settings-%s.json" % stamp, payload)
    rel = _rel_data(path)
    with _lock:
        _job["summary"]["settingsFile"] = rel
    return "Saved the settings file %s (no GitHub token inside)." % os.path.basename(path)


def _step_games(cfg):
    pc_items = dumper.list_pc_dumps() or []
    console_items, error = dumper.scan_dumps(cfg)
    if error:
        raise BackupAllError("Cannot list the game dumps on the PS5: %s" % str(error)[:250])
    console = []
    for item in console_items or []:
        if not isinstance(item, dict):
            continue
        console.append({
            "titleId": str(item.get("titleId") or ""),
            "title": str(item.get("title") or item.get("folder") or "")[:160],
            "folder": str(item.get("folder") or ""),
            "bytes": int(item.get("bytes") or 0),
            "state": str(item.get("state") or ""),
        })
    pc = []
    for item in pc_items:
        if not isinstance(item, dict):
            continue
        pc.append({
            "titleId": str(item.get("titleId") or ""),
            "title": str(item.get("infoTitle") or item.get("folder") or "")[:160],
            "folder": str(item.get("folder") or ""),
            "bytes": int(item.get("bytes") or 0),
        })
    payload = {
        "kind": "ps5-aio-studio-game-list",
        "version": 1,
        "app": "PS5-AIO-Studio",
        "time": _now_text(),
        "console": console,
        "pc": pc,
    }
    folder = os.path.join(_backup_root(), "game-lists")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    _write_json(folder, "games-%s.json" % stamp, payload)
    count = len(console) + len(pc)
    with _lock:
        _job["summary"]["gamesCount"] = count
    return "Wrote the game list (%d on the PS5, %d on this PC)." % (len(console), len(pc))


def _step_summary():
    folders = {
        "saves": settings.SAVES_DIR,
        "trophies": os.path.join(_backup_root(), "trophies"),
        "settings": os.path.join(_backup_root(), "settings"),
        "dumps": settings.DUMPS_DIR,
    }
    total = 0
    for folder in folders.values():
        _files, size = _dir_stats(folder)
        total += size
    with _lock:
        _job["summary"]["totalBytes"] = total
    return "This PC holds %s of backups and dumps." % _fmt(total)


def _worker(cfg):
    global _thread
    stamp = time.strftime("%Y%m%d-%H%M%S")
    current = {"key": ""}
    try:
        for key, _label in STEPS:
            _check_cancel()
            current["key"] = key
            _set_step(key, "running", "")
            if key == "trophies":
                message = _step_trophies(cfg)
            elif key == "saves":
                message = _step_saves(cfg)
            elif key == "settings":
                message = _step_settings(stamp)
            elif key == "games":
                message = _step_games(cfg)
            else:
                message = _step_summary()
            _set_step(key, "done", message)
        summary = status()["summary"]
        message = "Full backup finished. %d trophy file(s), %d save(s), %d game(s) in the list; %s on this PC." % (
            int((summary.get("trophies") or {}).get("files") or 0),
            int((summary.get("saves") or {}).get("saves") or 0),
            int(summary.get("gamesCount") or 0),
            _fmt(summary.get("totalBytes") or 0),
        )
        _set_job(active=False, state="done", ok=True, error="", message=message,
                 step="", finished=time.time())
    except _Cancelled:
        _skip_pending("Full backup cancelled.")
        _set_job(active=False, state="cancelled", ok=False, error="",
                 message=CANCELLED_MESSAGE, step="", finished=time.time())
    except Exception as exc:
        text = str(exc) or exc.__class__.__name__
        if current["key"]:
            _set_step(current["key"], "error", text)
        _skip_pending("Stopped after the earlier step failed.")
        _set_job(active=False, state="error", ok=False, error=text[:400],
                 message="Full backup stopped: %s" % text[:300], step="", finished=time.time())
    finally:
        with _lock:
            _thread = None


def start(cfg):
    """Start one full backup job. Returns {"ok": True, "job": status()}."""
    global _thread
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise BackupAllError(NO_HOST_MESSAGE)
    with _lock:
        if _job["active"]:
            raise BackupAllError(LOCK_MESSAGE)
        _job.clear()
        _job.update(_empty_job())
        _job.update({
            "active": True, "state": "running", "step": "", "started": time.time(),
            "message": "Starting the full backup...",
        })
        _cancel["flag"] = False
    running = status()
    thread = threading.Thread(target=_worker, args=(cfg,), name="full-backup", daemon=True)
    thread.start()
    return {"ok": True, "job": running}


def cancel():
    """Ask the running full backup to stop. Returns True when one was active."""
    with _lock:
        if not _job["active"]:
            return False
        _cancel["flag"] = True
        step = _job["step"]
    if step == "saves":
        savebulk.cancel()
    return True


def reset():
    """Clear the job state (tests)."""
    global _thread
    with _lock:
        _job.clear()
        _job.update(_empty_job())
        _cancel["flag"] = False
        _thread = None
