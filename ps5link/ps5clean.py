"""Find and remove leftover files that PS5-AIO-Studio made on the PS5.

Over FTP the app keeps a few folders on the console:

  /data/ps5-aio-studio-staging          staging folders left by a stopped store update
  /data/ps5-aio-studio-backup           old app copies kept by store updates
  /data/homebrew/ps5-app-dumper/dumps   game dump folders made by the App Dumper
  /data/homebrew/ps5-app-dumper/*.part  partial payload downloads

A failed or stopped update can leave a staging folder behind, and a game dump
stays on the console until it is removed. The Files page deletes only empty
folders, so this helper lists these leftovers, shows their size, and removes
only the items the user selects after a preview.

Nothing outside the four allowlisted locations is listed or deleted. At delete
time every path must match a fresh preview candidate. Links are never followed:
only folders reported as folders are walked, and every other entry is removed
as a file (FTP DELE removes the link itself, not its target).
"""

import json
import posixpath
import threading
import time

from . import ftpclient

STAGING_ROOT = "/data/ps5-aio-studio-staging"
BACKUP_ROOT = "/data/ps5-aio-studio-backup"
DUMPER_ROOT = "/data/homebrew/ps5-app-dumper"
DUMPS_ROOT = "/data/homebrew/ps5-app-dumper/dumps"
ALLOWED_ROOTS = (STAGING_ROOT, BACKUP_ROOT, DUMPS_ROOT, DUMPER_ROOT)

MAX_ENTRIES = 20000
MAX_DEPTH = 16
MAX_ERRORS = 50
JOB_ACTIVE = ("starting", "running")

SAFE_NOTE = (
    "Only these PS5 folders can be listed and removed: /data/ps5-aio-studio-staging, "
    "/data/ps5-aio-studio-backup, /data/homebrew/ps5-app-dumper/dumps (game dumps) and "
    "/data/homebrew/ps5-app-dumper/*.part files. Nothing else is touched. A link is never "
    "followed; FTP DELE removes only the link."
)


class CleanError(Exception):
    pass


_job_lock = threading.Lock()
_job = {
    "state": "idle", "total": 0, "done": 0, "path": "", "files": 0, "bytes": 0,
    "freedBytes": 0, "errors": [], "started": 0.0, "finished": 0.0,
    "message": "", "error": "",
}
_thread = None


def _now_text(ts=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts or time.time()))


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024.0
    return "%d B" % int(size or 0)


def _under(path, root):
    return path == root or path.startswith(root + "/")


def _missing(exc):
    """True when FTP says the path is not there. Other 550 errors are real failures."""
    text = str(exc or "").lower()
    if "ps5 ftp error: 550" not in text:
        return False
    return any(word in text for word in ("no such", "not found", "not exist", "does not exist"))


def _reply_error(exc):
    text = str(exc or "")
    return any(("PS5 FTP error: " + code) in text for code in ("450", "451", "452", "550", "552", "553"))


def _list(client, path, errors):
    """listdir that returns None for a missing folder and records other errors."""
    try:
        return client.listdir(path)
    except ftpclient.FTPError as exc:
        if _missing(exc):
            return None
        if len(errors) < MAX_ERRORS:
            errors.append("%s: %s" % (path, exc))
        return None


def _stats(client, path, budget, capped, depth=0):
    """Count files and bytes under path without following links."""
    files = total = 0
    if depth > MAX_DEPTH:
        capped[0] = True
        return 0, 0
    try:
        entries = client.listdir(path)
    except ftpclient.FTPError:
        return 0, 0
    for entry in entries:
        if budget[0] <= 0:
            capped[0] = True
            return files, total
        budget[0] -= 1
        if entry.get("dir"):
            got_files, got_bytes = _stats(client, entry["path"], budget, capped, depth + 1)
            files += got_files
            total += got_bytes
        else:
            files += 1
            total += int(entry.get("size") or 0)
    return files, total


def _contains_eboot(client, folder):
    """True when a dump folder holds eboot.bin near its top (2 levels)."""
    def walk(path, depth):
        try:
            entries = client.listdir(path)
        except ftpclient.FTPError:
            return False
        for entry in entries:
            if entry.get("dir"):
                if depth < 2 and walk(entry["path"], depth + 1):
                    return True
            elif entry.get("name", "").lower() == "eboot.bin":
                return True
        return False

    return walk(folder, 0)


def _info_bytes(client, info_path):
    """Bytes of a dump folder from its .dump-info.json (no walk). None when unreadable."""
    reader = getattr(client, "read_text", None)
    if not reader:
        return None
    try:
        text = reader(info_path, missing_ok=True)
    except Exception:
        return None
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    try:
        total = int(data.get("bytes") or 0)
    except (TypeError, ValueError):
        return None
    return total if total > 0 else None


def _count_files_capped(client, path, seconds, budget, capped, depth=0):
    """Count files under path for at most `seconds` without following links."""
    deadline = time.monotonic() + seconds
    files = 0
    if depth > MAX_DEPTH:
        capped[0] = True
        return 0
    stack = [path]
    while stack:
        if time.monotonic() > deadline or budget[0] <= 0:
            capped[0] = True
            return files
        current = stack.pop()
        try:
            entries = client.listdir(current)
        except ftpclient.FTPError:
            continue
        for entry in entries:
            budget[0] -= 1
            if entry.get("dir"):
                stack.append(entry["path"])
            else:
                files += 1
    return files


def _entry_size(entries, name):
    low = name.lower()
    for entry in entries or []:
        if not entry.get("dir") and entry.get("name", "").lower() == low:
            return int(entry.get("size") or 0)
    return 0


def _candidate(client, path, kind, label, reason, budget, capped, extras=None, extra_bytes=0,
               entries=None, single=None):
    """Build one preview candidate. single is the size when path is one file."""
    path = ftpclient.norm(path)
    if kind == "staging-root":
        files, total = 0, 0
    elif single is not None:
        files, total = 1, int(single or 0)
    elif kind in ("dump-info", "part"):
        files, total = 1, _entry_size(entries, posixpath.basename(path))
    else:
        files, total = _stats(client, path, budget, capped)
        files += len(extras or [])
        total += int(extra_bytes or 0)
    return {
        "path": path, "kind": kind, "label": label, "files": files, "bytes": total,
        "empty": files == 0, "reason": reason, "extras": list(extras or []),
    }


def _preview_with(client):
    errors = []
    candidates = []
    seen = set()
    budget = [MAX_ENTRIES]
    capped = [False]

    def add(cand):
        if cand["path"] in seen:
            return
        seen.add(cand["path"])
        candidates.append(cand)

    # Leftover staging folders (or the empty staging root itself).
    entries = _list(client, STAGING_ROOT, errors)
    if entries is not None:
        if not entries:
            add(_candidate(
                client, STAGING_ROOT, "staging-root", "Empty staging folder",
                "The store update staging root is empty. It is safe to remove.",
                budget, capped,
            ))
        else:
            for entry in entries:
                add(_candidate(
                    client, entry["path"], "staging", "Leftover staging folder: %s" % entry["name"],
                    "Staging folder left by a stopped or failed store update.",
                    budget, capped, single=entry.get("size") if not entry.get("dir") else None,
                ))

    # Old app copies kept by store updates.
    entries = _list(client, BACKUP_ROOT, errors)
    if entries is not None:
        for entry in entries:
            add(_candidate(
                client, entry["path"], "backup", "Old app copy: %s" % entry["name"],
                "Old app copy kept by a store update. Delete it when the new app works.",
                budget, capped, single=entry.get("size") if not entry.get("dir") else None,
            ))

    # Game dump folders made by the App Dumper, with their info file.
    entries = _list(client, DUMPS_ROOT, errors)
    if entries is not None:
        info_by_low = {}
        for entry in entries:
            if not entry.get("dir") and entry["name"].lower().endswith(".dump-info.json"):
                info_by_low[entry["name"].lower()] = entry
        used_info = set()
        for entry in entries:
            if not entry.get("dir"):
                continue
            info_name = (entry["name"] + ".dump-info.json").lower()
            info_entry = info_by_low.get(info_name)
            has_info = info_entry is not None
            if not has_info and not _contains_eboot(client, entry["path"]):
                continue
            extras = [info_entry["path"]] if has_info else []
            extra_bytes = int(info_entry.get("size") or 0) if has_info else 0
            if has_info:
                used_info.add(info_name)
                reason = "Game dump folder with its .dump-info.json file."
            else:
                reason = "Game dump folder (it holds eboot.bin)."
            info_bytes = _info_bytes(client, info_entry["path"]) if has_info else None
            if info_bytes is not None:
                # A big dump has tens of thousands of files. Take the size from the
                # info file and count files for at most a few seconds.
                files = _count_files_capped(client, entry["path"], 5.0, budget, capped)
                files += len(extras)
                cand = _candidate(
                    client, entry["path"], "dump", "Game dump: %s" % entry["name"], reason,
                    budget, capped, extras=extras, extra_bytes=extra_bytes, single=0,
                )
                cand["files"] = files
                cand["bytes"] = info_bytes + extra_bytes
                cand["empty"] = False
                cand["filesPartial"] = bool(capped[0])
                cand["sizeFromInfo"] = True
                add(cand)
            else:
                add(_candidate(
                    client, entry["path"], "dump", "Game dump: %s" % entry["name"], reason,
                    budget, capped, extras=extras, extra_bytes=extra_bytes,
                ))
        for low, info_entry in sorted(info_by_low.items()):
            if low in used_info:
                continue
            add(_candidate(
                client, info_entry["path"], "dump-info", "Dump info file: %s" % info_entry["name"],
                "Info file left by the App Dumper without its dump folder.",
                budget, capped, entries=entries, single=info_entry.get("size"),
            ))

    # Partial payload downloads directly in the App Dumper folder.
    entries = _list(client, DUMPER_ROOT, errors)
    if entries is not None:
        for entry in entries:
            if entry.get("dir") or not entry["name"].lower().endswith(".part"):
                continue
            add(_candidate(
                client, entry["path"], "part", "Partial download: %s" % entry["name"],
                "Partial file left by a stopped App Dumper payload download.",
                budget, capped, entries=entries, single=entry.get("size"),
            ))

    total_files = sum(c["files"] for c in candidates)
    total_bytes = sum(c["bytes"] for c in candidates)
    return {
        "ok": True,
        "candidates": candidates,
        "totalFiles": total_files,
        "totalBytes": total_bytes,
        "safeNote": SAFE_NOTE,
        "capped": bool(capped[0]),
        "errors": errors,
    }


def preview(cfg):
    """List leftover app files on the PS5. It reads only; nothing is deleted."""
    with ftpclient.PS5FTP(cfg) as client:
        return _preview_with(client)


def _clean_ids(paths):
    out = []
    for raw in paths or []:
        text = str(raw or "").strip()
        if not text:
            continue
        norm = ftpclient.norm(text)
        if norm not in out:
            out.append(norm)
    return out


# -- job state ------------------------------------------------------------------

def _job_running(state):
    return state in JOB_ACTIVE


def _set_job(**values):
    with _job_lock:
        _job.update(values)


def status():
    with _job_lock:
        snap = dict(_job)
        snap["errors"] = list(_job["errors"])
    snap["active"] = _job_running(snap["state"])
    return snap


def reset():
    """Forget the last job (tests)."""
    with _job_lock:
        _job.update({
            "state": "idle", "total": 0, "done": 0, "path": "", "files": 0, "bytes": 0,
            "freedBytes": 0, "errors": [], "started": 0.0, "finished": 0.0,
            "message": "", "error": "",
        })


def _add_error(errors, text):
    if len(errors) < MAX_ERRORS:
        errors.append(text)


def _delete_file(client, path, size, counter, errors):
    try:
        client.delete(path)
    except ftpclient.FTPError as exc:
        if _missing(exc):
            return True
        _add_error(errors, "%s: %s" % (path, exc))
        return False
    counter["files"] += 1
    counter["bytes"] += int(size or 0)
    return True


def _remove_tree(client, path, counter, errors, depth=0):
    """Remove a folder and its contents. Returns True when nothing is left."""
    if depth > MAX_DEPTH:
        _add_error(errors, "%s: the folder is nested too deep." % path)
        return False
    try:
        entries = client.listdir(path)
    except ftpclient.FTPError as exc:
        if _missing(exc):
            return True
        _add_error(errors, "%s: %s" % (path, exc))
        return False
    ok = True
    for entry in entries:
        if entry.get("dir"):
            if not _remove_tree(client, entry["path"], counter, errors, depth + 1):
                ok = False
        else:
            if not _delete_file(client, entry["path"], entry.get("size"), counter, errors):
                ok = False
    try:
        client.delete(path, is_dir=True)
    except ftpclient.FTPError as exc:
        if not _missing(exc):
            _add_error(errors, "%s: %s" % (path, exc))
            ok = False
    return ok


def _remove_candidate(client, cand, counter, errors):
    path = cand["path"]
    for extra in cand.get("extras") or []:
        if not _under(ftpclient.norm(extra), DUMPS_ROOT):
            continue
        size = 0
        try:
            parent = posixpath.dirname(extra)
            for entry in client.listdir(parent):
                if entry["path"] == extra:
                    size = int(entry.get("size") or 0)
                    break
        except ftpclient.FTPError:
            pass
        _delete_file(client, extra, size, counter, errors)
    if cand["kind"] == "staging-root":
        try:
            client.delete(path, is_dir=True)
        except ftpclient.FTPError as exc:
            if not _missing(exc):
                _add_error(errors, "%s: %s" % (path, exc))
        return
    if cand["kind"] == "dump-info" or cand["kind"] == "part":
        size = 0
        try:
            for entry in client.listdir(posixpath.dirname(path)):
                if entry["path"] == path:
                    size = int(entry.get("size") or 0)
                    break
        except ftpclient.FTPError:
            pass
        _delete_file(client, path, size, counter, errors)
        return
    _remove_tree(client, path, counter, errors)


def _worker(cfg, selected):
    counter = {"files": 0, "bytes": 0}
    errors = []
    try:
        with ftpclient.PS5FTP(cfg) as client:
            for index, cand in enumerate(selected):
                _set_job(path=cand["path"], message="Removing %s" % cand["path"])
                _remove_candidate(client, cand, counter, errors)
                with _job_lock:
                    _job["done"] = index + 1
                    _job["files"] = counter["files"]
                    _job["bytes"] = counter["bytes"]
                    _job["freedBytes"] = counter["bytes"]
                    if errors:
                        _job["errors"] = list(errors[:MAX_ERRORS])
        message = "Removed %d item%s, %d file%s (%s freed)." % (
            len(selected), "" if len(selected) == 1 else "s",
            counter["files"], "" if counter["files"] == 1 else "s", _fmt(counter["bytes"]),
        )
        if errors:
            message += " %d path%s could not be removed." % (len(errors), "" if len(errors) == 1 else "s")
        _set_job(state="done", path="", finished=time.time(), message=message, errors=list(errors[:MAX_ERRORS]))
    except Exception as exc:
        text = str(exc) or exc.__class__.__name__
        _set_job(
            state="error", path="", finished=time.time(), error=text,
            message="The cleanup stopped: %s" % text,
            files=counter["files"], bytes=counter["bytes"], freedBytes=counter["bytes"],
            errors=list(errors[:MAX_ERRORS]),
        )


def start(cfg, paths, confirm=False):
    """Remove the selected preview candidates as a background job."""
    global _thread
    if not confirm:
        raise CleanError("Set confirm to true to remove the selected items. Nothing was deleted.")
    wanted = _clean_ids(paths if isinstance(paths, (list, tuple)) else [])
    if not wanted:
        raise CleanError("Pick at least one leftover item to remove.")
    for path in wanted:
        if path == "/" or not any(_under(path, root) for root in ALLOWED_ROOTS):
            raise CleanError("%s is not in a PS5-AIO-Studio folder. Only leftover app folders can be removed here." % path)
    fresh = preview(cfg)
    by_path = {c["path"]: c for c in fresh["candidates"]}
    rejected = [p for p in wanted if p not in by_path]
    if rejected:
        raise CleanError(
            "These paths are not leftover items in a fresh preview, so nothing was deleted: %s" % ", ".join(rejected[:5])
        )
    selected = [c for c in fresh["candidates"] if c["path"] in wanted]
    with _job_lock:
        if _job_running(_job["state"]):
            raise CleanError("A cleanup job is already running. Wait for it to finish.")
        _job.update({
            "state": "starting", "total": len(selected), "done": 0, "path": "",
            "files": 0, "bytes": 0, "freedBytes": 0, "errors": [],
            "started": time.time(), "finished": 0.0,
            "message": "Starting the cleanup...", "error": "",
        })
    _thread = threading.Thread(target=_worker, args=(dict(cfg or {}), selected), daemon=True, name="ps5clean")
    _thread.start()
    return {"ok": True, "job": status()}
