"""Playtime tracker for the running PS5 game.

One background job watches what game runs on the PS5 and adds the time to
data/playtime.json on this PC (seconds, sessions, first and last played per
title). It reads the exporter metrics (ps5-exporter on port 9100) first and
the shsrv process list (port 2323) second. It never writes to the PS5.
"""

import json
import os
import re
import threading
import time

from . import monitor, settings, shell

class PlaytimeError(Exception):
    pass


FILE_NAME = "playtime.json"
MIN_INTERVAL = 5
MAX_INTERVAL = 3600
DEFAULT_INTERVAL = 30
# Seconds between shsrv `ps` fallback calls. On nexHEN each shell call starts a
# `sh` process on the PS5, so do not call it every tick when ps5-exporter is off.
SHSRV_EVERY = 300.0
NO_HOST_MESSAGE = "No PS5 address is set. Open Settings and enter the IP address of your PS5."
TITLE_RE = re.compile(r"^(PPSA|CUSA|NPXS)[0-9]{5}$", re.I)

# Tests replace these two functions to use a fake clock.
_now = time.time
_mono = time.monotonic

_lock = threading.RLock()
_stop = threading.Event()
_thread = None
_job = {
    "active": False, "interval": DEFAULT_INTERVAL, "started": 0, "startedText": "",
    "game": None, "elapsed": 0, "error": "", "message": "", "samples": 0, "cfg": None,
}
_session = {"game": None, "mono": 0.0, "elapsed": 0.0, "pending": 0.0}
_shsrv_last = {"time": None, "game": None, "note": ""}


def reset_shsrv_cache():
    """Forget the last shsrv fallback answer (tests and a new tracker start)."""
    with _lock:
        _shsrv_last.update({"time": None, "game": None, "note": ""})


# -- data file ----------------------------------------------------------------

def _data_file():
    return os.path.join(settings.DATA_DIR, FILE_NAME)


def _time_text(ts=None):
    value = _now() if ts is None else ts
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(value)))
    except (TypeError, ValueError, OSError):
        return time.strftime("%Y-%m-%d %H:%M:%S")


def _empty():
    return {"version": 1, "updated": "", "items": {}}


def _clean_item(key, item):
    if not isinstance(item, dict):
        return None
    name = str(item.get("name") or key)[:200]
    title_id = str(item.get("titleId") or "").strip().upper()
    try:
        seconds = max(0, int(item.get("seconds") or 0))
    except (TypeError, ValueError):
        seconds = 0
    try:
        sessions = max(0, int(item.get("sessions") or 0))
    except (TypeError, ValueError):
        sessions = 0
    return {
        "key": str(key),
        "titleId": title_id,
        "name": name,
        "seconds": seconds,
        "sessions": sessions,
        "firstPlayed": str(item.get("firstPlayed") or ""),
        "lastPlayed": str(item.get("lastPlayed") or ""),
    }


def _load():
    path = _data_file()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(raw, dict):
        return _empty()
    items = raw.get("items")
    if isinstance(items, list):  # tolerate an older list shape
        items = {str(x.get("key") or x.get("titleId") or x.get("name") or i): x
                 for i, x in enumerate(items) if isinstance(x, dict)}
    out = _empty()
    if isinstance(items, dict):
        for key, item in items.items():
            clean = _clean_item(key, item)
            if clean and str(key):
                out["items"][str(key)] = clean
    out["updated"] = str(raw.get("updated") or "")
    return out


def _save(data):
    path = _data_file()
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise PlaytimeError("Cannot make the data folder for the playtime file: %s" % exc) from exc
    data["updated"] = _time_text()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise PlaytimeError("Cannot write the playtime file: %s" % exc) from exc


def _game_key(game):
    title_id = str((game or {}).get("titleId") or "").strip().upper()
    if title_id:
        return title_id
    name = str((game or {}).get("name") or "").strip().lower()
    return name or "unknown"


def _same_game(a, b):
    if not a or not b:
        return False
    ka, kb = _game_key(a), _game_key(b)
    if ka != kb:
        return False
    pa, pb = int(a.get("pid") or 0), int(b.get("pid") or 0)
    return not (pa and pb and pa != pb)


# -- history ------------------------------------------------------------------

def add_seconds(key, name, title_id, seconds, new_session=False):
    """Add seconds to one game in the history file. Returns the stored item."""
    key = str(key or "").strip() or _game_key({"titleId": title_id, "name": name})
    whole = int(round(float(seconds or 0)))
    if seconds and whole <= 0:
        whole = 1
    if whole < 0:
        whole = 0
    now_text = _time_text()
    with _lock:
        data = _load()
        item = data["items"].get(key)
        if item is None:
            item = _clean_item(key, {"name": name or key, "titleId": title_id})
            item["firstPlayed"] = now_text
        if title_id:
            item["titleId"] = str(title_id).strip().upper()
        if name:
            item["name"] = str(name)[:200]
        item["seconds"] = int(item.get("seconds") or 0) + whole
        if new_session:
            item["sessions"] = int(item.get("sessions") or 0) + 1
        if whole or new_session:
            item["lastPlayed"] = now_text
        if not item.get("firstPlayed"):
            item["firstPlayed"] = now_text
        data["items"][key] = item
        _save(data)
        return dict(item)


def history():
    data = _load()
    items = [dict(item) for item in data["items"].values()]
    items.sort(key=lambda item: (-int(item.get("seconds") or 0), str(item.get("name") or "").lower()))
    return {
        "ok": True,
        "items": items,
        "totalSeconds": sum(int(item.get("seconds") or 0) for item in items),
        "games": len(items),
        "updated": data.get("updated") or "",
    }


def reset(key=""):
    key = str(key or "").strip()
    with _lock:
        data = _load()
        if key:
            victim = None
            for existing in data["items"]:
                item = data["items"][existing]
                if existing.lower() == key.lower() or existing.upper() == key.upper() or \
                        str(item.get("titleId") or "").upper() == key.upper():
                    victim = existing
                    break
            if victim is None:
                return {"ok": True, "items": len(data["items"]), "message": "That game has no playtime on this PC."}
            name = data["items"][victim].get("name") or victim
            del data["items"][victim]
            _save(data)
            return {"ok": True, "items": len(data["items"]), "message": "Cleared playtime for %s." % name}
        count = len(data["items"])
        data["items"] = {}
        _save(data)
        if not count:
            return {"ok": True, "items": 0, "message": "The playtime history is already empty."}
        return {"ok": True, "items": 0, "message": "Cleared playtime history for %d game%s." % (count, "" if count == 1 else "s")}


# -- finding the running game -------------------------------------------------

def _clean_title_id(value):
    text = str(value or "").strip()
    if not text or text in ("0", "-", "none", "None"):
        return ""
    return text.upper() if TITLE_RE.match(text) else text


def _from_exporter(cfg):
    """Return (game or None, online, note)."""
    try:
        data = monitor.read(cfg)
    except Exception as exc:  # never let a broken exporter stop the tracker
        return None, False, str(exc)
    if not isinstance(data, dict) or not data.get("online"):
        return None, False, str((data or {}).get("error") or "ps5-exporter did not answer.") if isinstance(data, dict) else "ps5-exporter did not answer."
    title_id = _clean_title_id(data.get("gameTitleId"))
    if title_id and (data.get("gameRunning") or title_id):
        name = title_id
        return {"titleId": title_id, "name": name, "pid": 0, "source": "exporter"}, True, ""
    return None, True, ""


def _from_shsrv(cfg):
    """Return (game or None, note)."""
    try:
        rows = shell.list_processes(cfg)
    except Exception as exc:
        return None, str(exc) or "The shell server did not answer."
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cmd = str(row.get("cmd") or "").replace("\\", "/").strip()
        base = cmd.rsplit("/", 1)[-1].lower()
        if base != "eboot.bin":
            continue
        try:
            pid = int(row.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid <= 0:
            continue
        title_id = _clean_title_id(row.get("title_id") or row.get("titleId"))
        return {"titleId": title_id, "name": title_id or "eboot.bin", "pid": pid, "source": "shsrv"}, ""
    return None, ""


def _find_game(cfg):
    """Return (game or None, sources tried, error, message)."""
    sources = ["exporter"]
    game, online, note = _from_exporter(cfg)
    if game:
        return game, sources, "", "Game running: %s (%s)." % (game["name"], game["source"])
    errors = []
    if note and not online:
        errors.append(note)
    sources.append("shsrv")
    now = _mono()
    with _lock:
        due = _shsrv_last["time"] is None or now - _shsrv_last["time"] >= SHSRV_EVERY
    if due:
        sh_game, sh_note = _from_shsrv(cfg)
        with _lock:
            _shsrv_last.update({"time": now, "game": dict(sh_game) if sh_game else None,
                                "note": sh_note})
    elif online:
        # The exporter answers and says no game runs: trust it, no shsrv call.
        sh_game, sh_note = None, ""
    else:
        # ps5-exporter is down: reuse the last shsrv answer until the next check
        # is due, so a tracked game keeps counting and no `sh` process starts
        # on the PS5 every tick.
        with _lock:
            sh_game = dict(_shsrv_last["game"]) if _shsrv_last["game"] else None
            sh_note = _shsrv_last["note"]
    if sh_game:
        return sh_game, sources, "", "Game running: %s (%s)." % (sh_game["name"], sh_game["source"])
    if sh_note and sh_note not in errors:
        errors.append(sh_note)
    if not cfg or not str((cfg or {}).get("host") or "").strip():
        return None, sources, NO_HOST_MESSAGE, NO_HOST_MESSAGE
    if len(errors) >= 2:
        return None, sources, " ".join(errors), "Cannot check the running game on the PS5."
    return None, sources, "", "No game is running on the PS5."


# -- the job ------------------------------------------------------------------

def _job_public():
    with _lock:
        job = dict(_job)
        game = dict(job["game"]) if job.get("game") else None
        tracking = bool(job["active"] and _session["game"])
        elapsed = int(_session["elapsed"]) if _session["game"] else 0
        return {
            "active": bool(job["active"]),
            "interval": int(job["interval"]),
            "started": int(job["started"] or 0),
            "startedText": job.get("startedText") or "",
            "game": game,
            "tracking": tracking,
            "elapsed": elapsed,
            "error": job.get("error") or "",
            "message": job.get("message") or "",
            "samples": int(job.get("samples") or 0),
        }


def status():
    return {"ok": True, "job": _job_public()}


def snapshot(cfg):
    game, sources, error, message = _find_game(cfg)
    with _lock:
        active = bool(_job["active"])
        cur = dict(_session["game"]) if _session["game"] else None
        elapsed = int(_session["elapsed"]) if cur else 0
    tracking = bool(active and cur)
    if cur:
        message = "Tracking %s now (%d s this session)." % (cur.get("name") or cur.get("titleId") or "the game", elapsed)
    elif game:
        message = "Game running: %s. Start the tracker to count the time." % (game.get("name") or game.get("titleId") or "the game")
    return {
        "ok": True,
        "sources": sources,
        "game": game,
        "tracking": tracking,
        "elapsed": elapsed,
        "error": error,
        "message": message,
    }


def _accumulate(mono_now):
    """Add the time since the last tick to the open session (lock held)."""
    cur = _session
    if not cur["game"]:
        cur["mono"] = mono_now
        return
    delta = max(0.0, float(mono_now) - float(cur["mono"]))
    cur["mono"] = mono_now
    if delta <= 0:
        return
    cur["elapsed"] += delta
    cur["pending"] += delta
    whole = int(cur["pending"])
    if whole > 0:
        cur["pending"] -= whole
        add_seconds(_game_key(cur["game"]), cur["game"].get("name"), cur["game"].get("titleId"), whole)


def _open_session(game, now_ts):
    cur = _session
    cur["game"] = dict(game)
    cur["mono"] = _mono()
    cur["elapsed"] = 0.0
    cur["pending"] = 0.0
    add_seconds(_game_key(game), game.get("name"), game.get("titleId"), 0, new_session=True)
    _job["game"] = dict(game)
    _job["elapsed"] = 0
    _job["message"] = "Tracking %s now." % (game.get("name") or game.get("titleId") or "the game")


def _close_session(mono_now, keep_message=""):
    cur = _session
    if cur["game"]:
        _accumulate(mono_now)
    cur["game"] = None
    cur["elapsed"] = 0.0
    cur["pending"] = 0.0
    cur["mono"] = mono_now
    _job["game"] = None
    _job["elapsed"] = 0
    if keep_message:
        _job["message"] = keep_message


def _tick():
    """One check: find the running game and move the session forward."""
    with _lock:
        cfg = _job.get("cfg")
    try:
        game, _sources, error, message = _find_game(cfg)
    except Exception as exc:  # pragma: no cover - guard for unexpected errors
        game, error, message = None, str(exc), "Cannot check the running game on the PS5."
    mono_now = _mono()
    with _lock:
        if not _job["active"]:
            return
        _job["samples"] = int(_job["samples"] or 0) + 1
        _job["error"] = error
        cur = _session
        if not game:
            _close_session(mono_now, message if error else "No game is running on the PS5. The tracker waits.")
            return
        if cur["game"] and _same_game(cur["game"], game):
            _accumulate(mono_now)
            cur["game"] = dict(game)
            cur["mono"] = mono_now
            _job["game"] = dict(game)
            _job["elapsed"] = int(cur["elapsed"])
            _job["message"] = "Tracking %s now." % (game.get("name") or game.get("titleId") or "the game")
            return
        if cur["game"]:
            _accumulate(mono_now)
        _open_session(game, _now())


def _loop():
    try:
        while not _stop.is_set():
            try:
                _tick()
            except Exception as exc:  # keep the thread alive
                with _lock:
                    _job["error"] = str(exc)
                    _job["message"] = "The playtime check failed. The tracker tries again."
            interval = int(_job.get("interval") or DEFAULT_INTERVAL)
            if _stop.wait(interval):
                break
    finally:
        with _lock:
            _close_session(_mono(), "The playtime tracker is stopped.")
            _job["active"] = False
            _job["cfg"] = None


def start(cfg, interval=DEFAULT_INTERVAL):
    """Start the background tracker. It keeps one thread only."""
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise PlaytimeError(NO_HOST_MESSAGE)
    try:
        interval = int(interval)
    except (TypeError, ValueError):
        interval = DEFAULT_INTERVAL
    interval = max(MIN_INTERVAL, min(MAX_INTERVAL, interval))
    global _thread
    with _lock:
        if _job["active"] and _thread is not None and _thread.is_alive():
            return {"ok": True, "job": _job_public()}
        _stop.clear()
        _session.update({"game": None, "mono": _mono(), "elapsed": 0.0, "pending": 0.0})
        _shsrv_last.update({"time": None, "game": None, "note": ""})
        _job.update({
            "active": True, "interval": interval, "started": int(_now()), "startedText": _time_text(),
            "game": None, "elapsed": 0, "error": "", "message": "The playtime tracker is starting.",
            "samples": 0, "cfg": cfg,
        })
        thread = threading.Thread(target=_loop, name="playtime-tracker", daemon=True)
        _thread = thread
        thread.start()
    return {"ok": True, "job": _job_public()}


def stop():
    """Stop the tracker and add the last partial seconds to the history."""
    global _thread
    with _lock:
        thread = _thread
        was_active = bool(_job["active"])
    _stop.set()
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=10.0)
    with _lock:
        if was_active and _job["active"] and (thread is None or not thread.is_alive()):
            _close_session(_mono(), "The playtime tracker is stopped.")
            _job["active"] = False
            _job["cfg"] = None
        _thread = None if _thread is None or not _thread.is_alive() else _thread
    return {"ok": True, "job": _job_public()}
