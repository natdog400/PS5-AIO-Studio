"""Back up all PS5 saves to this PC in one background job.

Reads the save folders under /user/home/<user>/savedata_prospero (PS5) and
savedata (PS4) over FTP, copies each one to the same place the single-save
backup uses (data/saves/<user>/<platform>/<title ID>) with its metadata file,
and reports progress. A save that is already backed up is skipped unless
refresh is True. The job never writes to the PS5.
"""

import json
import os
import posixpath
import shutil
import threading
import time
import uuid

from . import ftpclient, saves, settings

LOCK_MESSAGE = "A save backup job is already running."
NO_HOST_MESSAGE = "No PS5 address is set. Open Settings and enter the IP address of your PS5."
CANCELLED_MESSAGE = "Backup cancelled. The saves already saved stay on this PC. Nothing on the PS5 was changed."


class SaveBulkError(Exception):
    pass


class _Cancelled(Exception):
    pass


_job_lock = threading.Lock()
_job = {
    "active": False, "state": "idle", "message": "", "error": "", "current": None,
    "total": 0, "done": 0, "skipped": 0, "failed": [],
    "filesDone": 0, "filesTotal": 0, "bytesDone": 0, "bytesTotal": 0,
    "started": 0, "finished": 0, "cancel": False, "refresh": False,
}


def _empty_job():
    return {
        "active": False, "state": "idle", "message": "", "error": "", "current": None,
        "total": 0, "done": 0, "skipped": 0, "failed": [],
        "filesDone": 0, "filesTotal": 0, "bytesDone": 0, "bytesTotal": 0,
        "started": 0, "finished": 0, "cancel": False, "refresh": False,
    }


def job_status():
    with _job_lock:
        out = dict(_job)
        out["current"] = dict(_job["current"]) if _job["current"] else None
        out["failed"] = [dict(item) for item in _job["failed"]]
        return out


def _set_job(**values):
    with _job_lock:
        _job.update(values)


def cancel():
    with _job_lock:
        if not _job["active"]:
            return False
        _job["cancel"] = True
    return True


def _cancelled():
    with _job_lock:
        return bool(_job["cancel"])


# -- discovery ----------------------------------------------------------------

def _discover(client):
    """List every save folder on the PS5 from an open FTP connection."""
    try:
        users = client.listdir(saves.HOME_ROOT)
    except ftpclient.FTPError as exc:
        raise SaveBulkError(str(exc)) from exc
    out = []
    for entry in users:
        if not entry.get("dir"):
            continue
        user = str(entry.get("name") or "")
        if not user or not saves.USER_RE.match(user):
            continue
        for platform, sub in saves.PLATFORMS:
            base = posixpath.join(saves.HOME_ROOT, user, sub)
            try:
                titles = client.listdir(base)
            except ftpclient.FTPError:
                continue
            for item in titles:
                title_id = str(item.get("name") or "")
                if item.get("dir") and saves.TITLE_RE.match(title_id):
                    out.append({"user": user, "platform": platform, "titleId": title_id})
    out.sort(key=lambda item: (item["titleId"], item["platform"], item["user"]))
    return out


def _has_backup(user, platform, title_id):
    """True when a backup folder on this PC holds at least one save file."""
    folder = saves._backup_dir(user, platform, title_id)
    if not os.path.isdir(folder):
        return False
    for current, _dirs, names in os.walk(folder):
        for name in names:
            if current == folder and name in saves.META_NAMES:
                continue
            return True
    return False


# -- filing helpers -----------------------------------------------------------

def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _safe_name(entry):
    name = str(entry.get("name") or "")
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise SaveBulkError("The save folder has an unsafe file name.")
    return name


def _count_remote(client, remote):
    """Count every file and byte under a save folder. No cap."""
    files, size = 0, 0
    stack = [remote]
    while stack:
        path = stack.pop()
        for entry in client.listdir(path):
            if entry.get("dir"):
                stack.append(entry["path"])
            else:
                _safe_name(entry)
                files += 1
                size += int(entry.get("size") or 0)
    return files, size


def _count_local(folder):
    files, size = 0, 0
    for current, _dirs, names in os.walk(folder):
        for name in names:
            if current == folder and name in saves.META_NAMES:
                continue
            files += 1
            try:
                size += os.path.getsize(os.path.join(current, name))
            except OSError:
                pass
    return files, size


def _download_tree(client, remote, local):
    """Copy one save folder from the PS5 into a temp folder. Raises _Cancelled."""
    os.makedirs(local, exist_ok=True)
    for entry in sorted(client.listdir(remote), key=lambda item: str(item.get("name") or "")):
        if _cancelled():
            raise _Cancelled()
        name = _safe_name(entry)
        target = os.path.join(local, name)
        if entry.get("dir"):
            _download_tree(client, entry["path"], target)
        else:
            part = target + ".part"
            client.download(entry["path"], part)
            if _cancelled():
                try:
                    os.remove(part)
                except OSError:
                    pass
                raise _Cancelled()
            os.replace(part, target)
            with _job_lock:
                _job["filesDone"] += 1
                _job["bytesDone"] += int(entry.get("size") or 0)


def _backup_one(cfg, save):
    """Download one save to a temp folder, then swap it into data/saves."""
    user, platform, title_id = save["user"], save["platform"], save["titleId"]
    remote = saves._remote_base(user, platform, title_id)
    work = os.path.join(settings.TMP_DIR, "savebulk-" + uuid.uuid4().hex)
    try:
        os.makedirs(work, exist_ok=False)
        with ftpclient.PS5FTP(cfg) as client:
            total_files, total_bytes = _count_remote(client, remote)
            with _job_lock:
                _job["filesTotal"] += total_files
                _job["bytesTotal"] += total_bytes
            _download_tree(client, remote, work)
        files, size = _count_local(work)
        meta = {
            "user": user,
            "platform": platform,
            "titleId": title_id,
            "files": files,
            "size": size,
            "backedUp": time.strftime("%Y-%m-%d %H:%M"),
            "source": remote,
        }
        with open(os.path.join(work, saves.META_NAME), "w", encoding="utf-8") as handle:
            json.dump(meta, handle, indent=2)
        dest = saves._backup_dir(user, platform, title_id)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        old = dest + ".old-" + uuid.uuid4().hex[:6]
        had_old = os.path.isdir(dest)
        if had_old:
            os.replace(dest, old)
        try:
            os.replace(work, dest)
        except OSError:
            if had_old and not os.path.isdir(dest):
                os.replace(old, dest)
            raise
        if had_old:
            shutil.rmtree(old, ignore_errors=True)
        return files, size
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


# -- worker -------------------------------------------------------------------

def _fail_all(done, skipped, failed, files_saved, bytes_saved):
    """Build the final message and set the job to done or error."""
    message = "Saved %d save(s) (%d files, %s) to this PC." % (done, files_saved, _fmt(bytes_saved))
    if skipped:
        message += " %d already had a backup." % skipped
    if failed:
        names = "; ".join(
            "%s %s: %s" % (item["titleId"], "PS5" if item["platform"] == "ps5" else "PS4", item["error"])
            for item in failed[:3]
        )
        if len(failed) > 3:
            names += "; and %d more" % (len(failed) - 3)
        message += " %d save(s) failed: %s." % (len(failed), names)
    if done == 0 and failed:
        _set_job(
            active=False, state="error", error=message, message=message,
            current=None, filesDone=0, bytesDone=0, finished=time.time(),
        )
        return
    _set_job(
        active=False, state="done", error="", message=message,
        current=None, filesDone=files_saved, bytesDone=bytes_saved, finished=time.time(),
    )


def _worker(cfg, refresh, ids):
    failed = []
    done = 0
    skipped = 0
    files_saved = 0
    bytes_saved = 0
    try:
        try:
            with ftpclient.PS5FTP(cfg) as client:
                found = _discover(client)
        except Exception as exc:
            _set_job(active=False, state="error", error=str(exc), message=str(exc), current=None, finished=time.time())
            return
        selected = found
        if ids is not None:
            wanted = {(item["user"], item["platform"], item["titleId"]): item for item in ids}
            selected = [s for s in found if (s["user"], s["platform"], s["titleId"]) in wanted]
            seen = {(s["user"], s["platform"], s["titleId"]) for s in selected}
            for key in sorted(wanted):
                if key not in seen:
                    item = wanted[key]
                    failed.append({
                        "user": item["user"], "platform": item["platform"], "titleId": item["titleId"],
                        "error": "Save folder was not found on the PS5.",
                    })
        _set_job(total=len(selected), failed=list(failed))
        if not selected:
            if failed:
                _fail_all(0, 0, failed, 0, 0)
            else:
                _set_job(
                    active=False, state="done", error="",
                    message="No saves were found under /user/home on the PS5.",
                    current=None, finished=time.time(),
                )
            return
        for index, save in enumerate(selected, 1):
            if _cancelled():
                raise _Cancelled()
            if not refresh and _has_backup(save["user"], save["platform"], save["titleId"]):
                with _job_lock:
                    _job["skipped"] += 1
                skipped += 1
                continue
            label = "%s %s" % (save["titleId"], "PS5" if save["platform"] == "ps5" else "PS4")
            _set_job(current=dict(save), message="Saving %s (%d of %d)..." % (label, index, len(selected)))
            with _job_lock:
                mark = (_job["filesDone"], _job["filesTotal"], _job["bytesDone"], _job["bytesTotal"])
            try:
                files, size = _backup_one(cfg, save)
            except _Cancelled:
                raise
            except Exception as exc:
                with _job_lock:
                    _job["failed"].append({
                        "user": save["user"], "platform": save["platform"], "titleId": save["titleId"],
                        "error": str(exc),
                    })
                    _job["filesDone"], _job["filesTotal"], _job["bytesDone"], _job["bytesTotal"] = mark
                continue
            done += 1
            files_saved += files
            bytes_saved += size
            with _job_lock:
                _job["done"] += 1
        _fail_all(done, skipped, job_status()["failed"], files_saved, bytes_saved)
    except _Cancelled:
        _set_job(
            active=False, state="cancelled", error="", message=CANCELLED_MESSAGE,
            current=None, finished=time.time(),
        )
    except Exception as exc:  # keep the job status readable for the page
        _set_job(active=False, state="error", error=str(exc), message=str(exc), current=None, finished=time.time())


# -- public start -------------------------------------------------------------

def _clean_ids(ids):
    if ids is None:
        return None
    if not isinstance(ids, (list, tuple)) or not ids:
        raise SaveBulkError("Pick at least one save to back up.")
    out = []
    seen = set()
    for item in ids:
        if not isinstance(item, dict):
            raise SaveBulkError("The save list is not valid.")
        try:
            user, platform, title_id = saves._check_parts(
                item.get("user"), item.get("platform"), item.get("titleId")
            )
        except saves.SavesError as exc:
            raise SaveBulkError(str(exc)) from exc
        key = (user, platform, title_id)
        if key in seen:
            continue
        seen.add(key)
        out.append({"user": user, "platform": platform, "titleId": title_id})
    return out


def start(cfg, refresh=False, ids=None):
    """Start the backup job. Returns {"ok": True, "job": job_status()}."""
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise SaveBulkError(NO_HOST_MESSAGE)
    clean_ids = _clean_ids(ids)
    with _job_lock:
        if _job["active"]:
            raise SaveBulkError(LOCK_MESSAGE)
        _job.clear()
        _job.update(_empty_job())
        _job.update({
            "active": True, "state": "running", "message": "Looking for saves on the PS5...",
            "started": time.time(), "refresh": bool(refresh),
        })
    thread = threading.Thread(
        target=_worker, args=(cfg, bool(refresh), clean_ids), name="save-bulk", daemon=True
    )
    thread.start()
    return {"ok": True, "job": job_status()}
