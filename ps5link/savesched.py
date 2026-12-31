"""Scheduled save backups to this PC.

Runs the existing "back up all saves" job (ps5link/savebulk.py) on a timer:
copies every PS5 and PS4 save for every console user to
data/saves/<user>/<platform>/<title ID> and never writes to the PS5.
The schedule state is kept in data/save-schedule.json, so it survives an
app restart and starts again on the next status read.
"""

import json
import os
import threading
import time

from . import savebulk, settings

STATE_NAME = "save-schedule.json"
DEFAULT_HOURS = 24
MIN_HOURS = 1
MAX_HOURS = 168
NO_HOST_MESSAGE = "No PS5 address is set. Open Settings and enter the IP address of your PS5."
SKIP_MESSAGE = "Skipped: another save backup job is running."
# Retry delay in seconds when the scheduled run found another backup job busy.
BUSY_RETRY = 60
# Keep this many failure/missed/recovered alerts in the state file (newest last).
ALERTS_MAX = 20


class SaveSchedError(Exception):
    pass


def _default_state():
    return {
        "enabled": False,
        "everyHours": DEFAULT_HOURS,
        "lastRun": 0,
        "lastRunText": "",
        "lastResult": "",
        "nextRun": 0,
        "error": "",
        "copied": 0,
        "files": 0,
        "bytes": 0,
        "saves": 0,
        "skipped": 0,
        "failed": 0,
        "message": "",
        "alerts": [],
    }


_lock = threading.RLock()
_state = _default_state()
_loaded = False
_event = None
_thread = None
_job = {"running": False}


def _state_path():
    return os.path.join(settings.DATA_DIR, STATE_NAME)


def _now_text(ts=None):
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _fmt_hours(hours):
    return str(int(hours)) if float(hours).is_integer() else str(hours)


def _load_state_locked():
    """Read data/save-schedule.json once. Bad or missing files give defaults."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    base = _default_state()
    try:
        with open(_state_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        raw = None
    if isinstance(raw, dict):
        numbers = ("lastRun", "nextRun", "copied", "files", "bytes", "saves", "skipped", "failed")
        for key in base:
            if key not in raw:
                continue
            value = raw[key]
            if key == "enabled":
                if isinstance(value, bool):
                    base[key] = value
            elif key == "everyHours":
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    hours = float(value)
                    if MIN_HOURS <= hours <= MAX_HOURS:
                        base[key] = int(hours) if hours.is_integer() else hours
            elif key in numbers:
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    base[key] = int(value) if key != "lastRun" else float(value)
            elif isinstance(value, str):
                base[key] = value
        alerts = []
        if isinstance(raw.get("alerts"), list):
            for item in raw["alerts"]:
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("kind") or "").strip().lower()
                if kind not in ("failed", "missed", "recovered"):
                    continue
                alerts.append({
                    "time": str(item.get("time") or "")[:40],
                    "kind": kind,
                    "message": str(item.get("message") or "")[:300],
                })
        base["alerts"] = alerts[-ALERTS_MAX:]
        if not base["enabled"]:
            base["nextRun"] = 0
    _state.clear()
    _state.update(base)


def _save_state_locked():
    """Write the schedule state with temp + rename; write errors are ignored."""
    path = _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(dict(_state), handle, indent=2)
        os.replace(temp, path)
    except OSError:
        pass


def _clean_hours(value):
    if value is None or value == "":
        return DEFAULT_HOURS
    if isinstance(value, bool):
        raise SaveSchedError("everyHours must be a number from 1 to 168.")
    try:
        hours = float(value)
    except (TypeError, ValueError):
        raise SaveSchedError("everyHours must be a number from 1 to 168.")
    if hours != hours or hours in (float("inf"), float("-inf")):
        raise SaveSchedError("everyHours must be a number from 1 to 168.")
    if hours < MIN_HOURS or hours > MAX_HOURS:
        raise SaveSchedError("everyHours must be a number from 1 to 168.")
    return int(hours) if hours.is_integer() else round(hours, 2)


def _spawn(ev):
    global _thread
    thread = threading.Thread(target=_worker, args=(ev,), name="save-schedule", daemon=True)
    _thread = thread
    thread.start()
    return thread


def _backup_all(cfg):
    """Run one full save backup through savebulk and wait for it to finish."""
    if savebulk.job_status().get("active"):
        return {"state": "skipped", "message": SKIP_MESSAGE}
    savebulk.start(cfg, refresh=True)
    while True:
        job = savebulk.job_status()
        if not job.get("active"):
            break
        time.sleep(0.2)
    result = {
        "state": "ok",
        "message": str(job.get("message") or ""),
        "error": "",
        "copied": int(job.get("done") or 0),
        "files": int(job.get("filesDone") or 0),
        "bytes": int(job.get("bytesDone") or 0),
        "saves": int(job.get("total") or 0),
        "skipped": int(job.get("skipped") or 0),
        "failed": len(job.get("failed") or []),
    }
    if str(job.get("state") or "") != "done":
        error = str(job.get("error") or job.get("message") or "The save backup failed.")
        result.update(state="error", error=error, message=error)
    return result


def _append_alert_locked(kind, message, ts=None):
    """Add one alert to the state list and keep only the newest ALERTS_MAX."""
    alerts = _state.setdefault("alerts", [])
    alerts.append({
        "time": _now_text(ts or time.time()),
        "kind": str(kind),
        "message": str(message or "")[:300],
    })
    del alerts[:-ALERTS_MAX]


def _record_result(result):
    now = time.time()
    state = str(result.get("state") or "error")
    with _lock:
        _state["lastRun"] = now
        _state["lastRunText"] = _now_text(now)
        if state == "skipped":
            _state["lastResult"] = "skipped"
            _state["message"] = str(result.get("message") or SKIP_MESSAGE)
            _state["error"] = ""
        else:
            _state["lastResult"] = "ok" if state == "ok" else "error"
            _state["error"] = str(result.get("error") or "") if state != "ok" else ""
            _state["message"] = str(result.get("message") or "")
            for key in ("copied", "files", "bytes", "saves", "skipped", "failed"):
                try:
                    _state[key] = int(result.get(key) or 0)
                except (TypeError, ValueError):
                    _state[key] = 0
        if state == "skipped":
            pass
        elif _state["lastResult"] == "ok":
            alerts = _state.get("alerts") or []
            if alerts and alerts[-1].get("kind") == "failed":
                _append_alert_locked(
                    "recovered",
                    "The scheduled save backup works again. " + (_state["message"] or "A backup was saved."),
                )
        else:
            _append_alert_locked(
                "failed",
                _state["error"] or _state["message"] or "The scheduled save backup failed.",
            )
        _save_state_locked()


def _run_once():
    with _lock:
        if _job["running"]:
            return False
        _job["running"] = True
        cfg = settings.load()
    try:
        if savebulk.job_status().get("active"):
            result = {"state": "skipped", "message": SKIP_MESSAGE}
        else:
            result = _backup_all(cfg)
        if not isinstance(result, dict):
            result = {"state": "error", "error": "The save backup gave no result.", "message": "The save backup gave no result."}
    except Exception as exc:  # the schedule must stay alive after a failed run
        result = {"state": "error", "error": str(exc), "message": str(exc)}
    try:
        _record_result(result)
    finally:
        with _lock:
            _job["running"] = False
    return True


def _worker(ev):
    while not ev.is_set():
        with _lock:
            due = float(_state.get("nextRun") or 0)
        wait = due - time.time()
        if wait > 0:
            ev.wait(min(wait, 1.0))
            continue
        if ev.is_set():
            break
        ran = _run_once()
        with _lock:
            if ev.is_set() or not _state.get("enabled"):
                break
            if ran:
                every = float(_state.get("everyHours") or DEFAULT_HOURS)
                _state["nextRun"] = time.time() + every * 3600
            else:
                # A backup was already running (for example a manual bulk backup).
                # Try again soon instead of skipping this tick for a whole period.
                _state["nextRun"] = time.time() + BUSY_RETRY
            _save_state_locked()


def _check_missed_locked():
    """Record a 'missed' alert when the next run is overdue by more than one interval."""
    if not _state.get("enabled"):
        return
    now = time.time()
    due = float(_state.get("nextRun") or 0)
    if not due or due > now:
        return
    every = float(_state.get("everyHours") or DEFAULT_HOURS)
    if (now - due) <= every * 3600:
        return
    message = (
        "Missed: the scheduled save backup was due at %s and did not run while the app was "
        "closed. It will run now." % _now_text(due)
    )
    alerts = _state.get("alerts") or []
    if alerts and alerts[-1].get("kind") == "missed" and alerts[-1].get("message") == message:
        return
    _append_alert_locked("missed", message)
    _save_state_locked()


def _maybe_resume():
    """After an app restart, start the saved schedule again when it is on."""
    with _lock:
        _load_state_locked()
        if not _state.get("enabled"):
            return
        if _event is not None and not _event.is_set() and _thread is not None and _thread.is_alive():
            return
        if _job["running"]:
            return
        cfg = settings.load()
        if not str(cfg.get("host") or "").strip():
            if _state.get("error") != NO_HOST_MESSAGE:
                _state["error"] = NO_HOST_MESSAGE
                _save_state_locked()
            return
        _check_missed_locked()
        ev = threading.Event()
        globals()["_event"] = ev
        _spawn(ev)


def status():
    """Return {"ok": True, "job": {...}} for the schedule and its last run."""
    with _lock:
        _load_state_locked()
    _maybe_resume()
    with _lock:
        job = {
            "enabled": bool(_state["enabled"]),
            "everyHours": _state["everyHours"],
            "running": bool(_job["running"]),
            "lastRun": _state["lastRun"],
            "lastRunText": _state["lastRunText"],
            "lastResult": _state["lastResult"],
            "nextRun": _state["nextRun"],
            "nextRunText": _now_text(_state["nextRun"]),
            "error": _state["error"],
            "copied": _state["copied"],
            "files": _state["files"],
            "bytes": _state["bytes"],
            "saves": _state["saves"],
            "skipped": _state["skipped"],
            "failed": _state["failed"],
            "message": _state["message"],
            "alerts": [dict(item) for item in _state.get("alerts") or []],
            "file": STATE_NAME,
            "dir": settings.SAVES_DIR,
        }
    return {"ok": True, "job": job}


def start(every_hours=None):
    """Start or replace the schedule. The first backup runs at once."""
    hours = _clean_hours(every_hours)
    with _lock:
        _load_state_locked()
        cfg = settings.load()
        if not str(cfg.get("host") or "").strip():
            raise SaveSchedError(NO_HOST_MESSAGE)
        old = _event
        if old is not None:
            old.set()
        ev = threading.Event()
        globals()["_event"] = ev
        _state["enabled"] = True
        _state["everyHours"] = hours
        _state["error"] = ""
        _state["nextRun"] = time.time()
        _save_state_locked()
        _spawn(ev)
    return status()


def stop():
    """Stop the schedule. A backup that is running now finishes by itself."""
    with _lock:
        _load_state_locked()
        _state["enabled"] = False
        _state["nextRun"] = 0
        old = _event
        if old is not None:
            old.set()
        globals()["_event"] = None
        _save_state_locked()
    return status()


def reset():
    """Clear in-memory state (for tests)."""
    global _loaded, _thread
    with _lock:
        old = _event
        if old is not None:
            old.set()
        globals()["_event"] = None
        thread = _thread
        _thread = None
        _job["running"] = False
        _state.clear()
        _state.update(_default_state())
        _loaded = False
    if thread is not None and thread is not threading.current_thread():
        try:
            thread.join(timeout=2.0)
        except RuntimeError:
            pass
