"""PS5 screenshots and video clips over FTP.

Captures live in /user/av_contents/photo and /user/av_contents/video as
<app>/<title id>/<xx>/<file> (paths from ps5-captures and Porkfolio).

The capture backup job saves every capture to data/backups/media/<stamp>/ with
the same folder layout, checks each file size and writes an index.json with
the size and SHA-256 of every saved file.
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import threading
import time

from . import ftpclient, mediapreview, settings

CAPTURE_ROOTS = (("photo", "/user/av_contents/photo"), ("video", "/user/av_contents/video"))
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
VIDEO_EXTS = tuple(mediapreview.VIDEO_TYPES)
SKIP_EXTS = (".meta", ".dat", ".ext")
TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
MAX_VISIT = 4000


class MediaError(Exception):
    pass


def _walk(client, root, kind, out, visited):
    stack = [(root, 0, "")]
    while stack:
        path, depth, rel = stack.pop()
        if depth > 6 or visited[0] > MAX_VISIT:
            continue
        try:
            entries = client.listdir(path)
        except ftpclient.FTPError:
            continue
        for entry in entries:
            visited[0] += 1
            if visited[0] > MAX_VISIT:
                break
            name = entry["name"]
            if entry["dir"]:
                if name.startswith("."):
                    continue
                stack.append((entry["path"], depth + 1, (rel + "/" + name).strip("/")))
                continue
            low = name.lower()
            if any(low.endswith(ext) for ext in SKIP_EXTS) or name.startswith("."):
                continue
            ext = posixpath.splitext(low)[1]
            title_id = ""
            for part in rel.split("/"):
                if TITLE_RE.match(part):
                    title_id = part
                    break
            out.append({
                "name": name,
                "path": entry["path"],
                "kind": kind,
                "size": int(entry.get("size") or 0),
                "modified": entry.get("modified") or "",
                "folder": rel,
                "ext": ext,
                "titleId": title_id,
                "previewable": ext in IMAGE_EXTS,
                "playable": ext in VIDEO_EXTS,
                "hdr": ext in mediapreview.JXR_EXTS,
            })


def _find_captures(client, kind="all"):
    kind = str(kind or "all").strip().lower()
    if kind not in ("all", "photo", "video"):
        kind = "all"
    found = []
    visited = [0]
    for root_kind, root in CAPTURE_ROOTS:
        if kind != "all" and kind != root_kind:
            continue
        _walk(client, root, root_kind, found, visited)
    found.sort(key=lambda item: (item["modified"], item["name"]), reverse=True)
    return found


def list_captures(cfg, kind="all", limit=600):
    try:
        with ftpclient.PS5FTP(cfg) as client:
            found = _find_captures(client, kind)
    except ftpclient.FTPError as exc:
        raise MediaError(str(exc)) from exc
    total = len(found)
    return {
        "items": found[:limit],
        "total": total,
        "truncated": total > limit,
        "counts": {
            "photo": sum(1 for item in found if item["kind"] == "photo"),
            "video": sum(1 for item in found if item["kind"] == "video"),
        },
    }


def delete_capture(cfg, path):
    target = ftpclient.norm(path)
    if not any(target.startswith(root.rstrip("/") + "/") for _kind, root in CAPTURE_ROOTS):
        raise MediaError("Only screenshots and video clips in /user/av_contents can be deleted here.")
    if target.endswith("/"):
        raise MediaError("Pick a capture file.")
    with ftpclient.PS5FTP(cfg) as client:
        client.delete(target, is_dir=False)
    return True


# -- backup all captures to the PC ---------------------------------------------

_root_lock = threading.Lock()
_backup_cancel = threading.Event()
_backup_job = {
    "state": "idle", "kind": "", "folder": "", "relFolder": "", "message": "", "error": "",
    "currentFile": "", "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
    "started": 0.0, "finished": 0.0, "result": None, "failures": [],
}


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % (size or 0)


def _backup_running(state):
    return state in ("starting", "running")


def _set_backup(**values):
    with _root_lock:
        _backup_job.update(values)


def _add_backup_bytes(count):
    with _root_lock:
        _backup_job["bytesDone"] += int(count)


def _backup_cancelled():
    return _backup_cancel.is_set()


def backup_job_status():
    with _root_lock:
        snap = dict(_backup_job)
    snap["failures"] = list(snap.get("failures") or [])
    snap["active"] = _backup_running(snap["state"])
    if snap["state"] == "running" and snap["started"]:
        elapsed = max(0.2, time.time() - snap["started"])
        speed = snap["bytesDone"] / elapsed
        snap["speed"] = speed
        remaining = max(0, snap["totalBytes"] - snap["bytesDone"])
        snap["eta"] = int(remaining / speed) if speed > 1 else None
    else:
        snap["speed"] = 0.0
        snap["eta"] = None
    return snap


def cancel_backup():
    with _root_lock:
        if not _backup_running(_backup_job["state"]):
            return False
    _backup_cancel.set()
    return True


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _remove_file(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _rel_folder(folder):
    try:
        rel = os.path.relpath(folder, settings.DATA_DIR)
    except ValueError:
        rel = folder
    return rel.replace(os.sep, "/")


def _write_index(folder, kind, saved, failures):
    if not folder or not os.path.isdir(folder):
        return ""
    path = os.path.join(folder, "index.json")
    data = {
        "kind": kind,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "folder": _rel_folder(folder),
        "files": saved,
        "failed": failures,
        "filesCount": len(saved),
        "bytes": sum(int(item.get("size") or 0) for item in saved),
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        return ""
    return path


def _finish_message(saved, failures, folder):
    where = "data/" + _rel_folder(folder) if folder else "data/backups/media"
    total_bytes = sum(int(item.get("size") or 0) for item in saved)
    if failures:
        return "Backed up %d of %d capture%s (%s) to %s. %d file%s failed." % (
            len(saved), len(saved) + len(failures), "" if len(saved) + len(failures) == 1 else "s",
            _fmt(total_bytes), where, len(failures), "" if len(failures) == 1 else "s",
        )
    return "Backed up %d capture%s (%s) to %s." % (
        len(saved), "" if len(saved) == 1 else "s", _fmt(total_bytes), where
    )


def _backup_worker(cfg, kind):
    saved, failures = [], []
    folder = ""
    try:
        if _backup_cancelled():
            raise _CancelledBackup()
        settings.ensure_dirs()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = os.path.join(settings.BACKUP_DIR, "media")
        folder = os.path.join(base, stamp)
        suffix = 2
        while os.path.exists(folder):
            folder = os.path.join(base, "%s-%d" % (stamp, suffix))
            suffix += 1
        os.makedirs(folder, exist_ok=True)
        _set_backup(state="running", folder=folder, relFolder=_rel_folder(folder),
                    message="Reading the captures on the PS5...")
        with ftpclient.PS5FTP(cfg) as client:
            items = _find_captures(client, kind)
            if not items:
                try:
                    os.rmdir(folder)
                except OSError:
                    pass
                raise MediaError("No screenshots or video clips were found on the PS5.")
            total_bytes = sum(int(item.get("size") or 0) for item in items)
            try:
                free = shutil.disk_usage(settings.DATA_DIR).free
            except OSError:
                free = None
            if free is not None and free < total_bytes:
                raise MediaError(
                    "Not enough free space on this PC: %s free, the backup needs %s. Nothing was copied."
                    % (_fmt(free), _fmt(total_bytes))
                )
            _set_backup(totalFiles=len(items), totalBytes=total_bytes, bytesDone=0,
                        message="Backing up %d capture%s (%s)..." % (
                            len(items), "" if len(items) == 1 else "s", _fmt(total_bytes)))
            for item in items:
                if _backup_cancelled():
                    raise _CancelledBackup()
                remote = item["path"]
                rel = remote
                prefix = "/user/av_contents/"
                if rel.startswith(prefix):
                    rel = rel[len(prefix):]
                else:
                    rel = posixpath.join(item.get("kind") or "photo", item.get("name") or "file")
                rel = rel.lstrip("/")
                local = os.path.join(folder, rel.replace("/", os.sep))
                _set_backup(currentFile=rel)
                os.makedirs(os.path.dirname(local), exist_ok=True)
                part = local + ".part"
                try:
                    client.download(remote, part, progress=_add_backup_bytes,
                                    should_cancel=_backup_cancelled)
                except ftpclient.FTPCancelled:
                    _remove_file(part)
                    raise _CancelledBackup()
                except ftpclient.FTPError as exc:
                    _remove_file(part)
                    failures.append({"name": rel, "error": str(exc) or "download failed"})
                    _set_backup(filesDone=len(saved) + len(failures), failures=list(failures))
                    continue
                size = int(item.get("size") or 0)
                if not os.path.isfile(part) or os.path.getsize(part) != size:
                    _remove_file(part)
                    failures.append({"name": rel, "error": "wrong size after download"})
                    _set_backup(filesDone=len(saved) + len(failures), failures=list(failures))
                    continue
                os.replace(part, local)
                saved.append({
                    "name": posixpath.basename(rel), "saved": rel, "remote": remote,
                    "size": size, "sha256": _sha256_file(local),
                })
                _set_backup(filesDone=len(saved) + len(failures), bytesDone=sum(
                    int(entry.get("size") or 0) for entry in saved))
        _write_index(folder, kind, saved, failures)
        total_bytes = sum(int(item.get("size") or 0) for item in saved)
        result = {
            "ok": not failures, "files": len(saved), "bytes": total_bytes,
            "failed": len(failures), "folder": folder, "relFolder": _rel_folder(folder),
            "message": _finish_message(saved, failures, folder),
        }
        _set_backup(
            state="done", currentFile="", filesDone=len(saved) + len(failures),
            totalFiles=len(saved) + len(failures), bytesDone=total_bytes,
            totalBytes=total_bytes, message=result["message"], error="",
            failures=list(failures), result=result, finished=time.time(),
        )
    except _CancelledBackup:
        _write_index(folder, kind, saved, failures)
        _set_backup(
            state="cancelled", currentFile="", failures=list(failures),
            filesDone=len(saved) + len(failures), finished=time.time(),
            message="Backup cancelled. %d file%s already saved stay in %s." % (
                len(saved), "" if len(saved) == 1 else "s",
                folder or "the backup folder"),
        )
    except Exception as exc:
        if saved:
            _write_index(folder, kind, saved, failures)
        if folder and os.path.isdir(folder) and not os.listdir(folder):
            try:
                os.rmdir(folder)
            except OSError:
                pass
        _set_backup(
            state="error", error=str(exc), message="The capture backup stopped: %s" % exc,
            currentFile="", failures=list(failures), finished=time.time(),
        )


class _CancelledBackup(Exception):
    pass


def start_backup(cfg, kind="all"):
    """Back up every screenshot and clip to data/backups/media/ as a background job."""
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise MediaError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    kind = str(kind or "all").strip().lower()
    if kind not in ("all", "photo", "video"):
        kind = "all"
    with _root_lock:
        if _backup_running(_backup_job["state"]):
            raise MediaError("A capture backup is already running. Wait for it to finish or press Stop first.")
        _backup_cancel.clear()
        _backup_job.update({
            "state": "starting", "kind": kind, "folder": "", "relFolder": "",
            "message": "Starting the capture backup...", "error": "", "currentFile": "",
            "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
            "started": time.time(), "finished": 0.0, "result": None, "failures": [],
        })
    threading.Thread(target=_backup_worker, args=(cfg, kind), daemon=True, name="mediabackup").start()
    return backup_job_status()
