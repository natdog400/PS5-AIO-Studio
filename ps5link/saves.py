"""Save data backup and restore over FTP.

PS5 saves live in /user/home/<user id>/savedata_prospero/<title id> and PS4
saves in /user/home/<user id>/savedata/<title id> (paths from psdevwiki and
earthonion/garlic-savemgr). On the PS5 the files are encrypted; a raw copy
over FTP can still be backed up and put back on the same console. For a
decrypted view or export, Garlic SaveMgr runs on the console (port 8082).
"""

import json
import os
import posixpath
import re
import shutil
import threading
import time
import uuid

from . import ftpclient, savedb, settings

HOME_ROOT = "/user/home"
PLATFORMS = (("ps5", "savedata_prospero"), ("ps4", "savedata"))
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
META_NAME = "ps5-aio-studio-save.json"
OLD_META_NAME = "prospero-save.json"
META_NAMES = (META_NAME, OLD_META_NAME)


class SavesError(Exception):
    pass


def _check_parts(user, platform, title_id):
    user = str(user or "").strip()
    platform = str(platform or "").strip().lower()
    title_id = str(title_id or "").strip()
    if not user or user in (".", "..") or not USER_RE.match(user):
        raise SavesError("The console user is not valid.")
    if platform not in ("ps5", "ps4"):
        raise SavesError("The save platform is not valid.")
    if not title_id or not TITLE_RE.match(title_id):
        raise SavesError("The save title ID is not valid.")
    return user, platform, title_id


def _remote_base(user, platform, title_id):
    sub = "savedata_prospero" if platform == "ps5" else "savedata"
    return posixpath.join(HOME_ROOT, user, sub, title_id)


def _backup_dir(user, platform, title_id):
    user, platform, title_id = _check_parts(user, platform, title_id)
    return os.path.join(settings.SAVES_DIR, user, platform, title_id)


def _tree_stats(client, remote, max_entries=4000):
    files = 0
    size = 0
    stack = [remote]
    seen = 0
    while stack and seen < max_entries:
        path = stack.pop()
        try:
            entries = client.listdir(path)
        except ftpclient.FTPError:
            continue
        for entry in entries:
            seen += 1
            if entry["dir"]:
                stack.append(entry["path"])
            else:
                files += 1
                size += int(entry.get("size") or 0)
            if seen >= max_entries:
                break
    return files, size


def _read_meta(folder):
    for name in META_NAMES:
        try:
            with open(os.path.join(folder, name), "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            continue
    return {}


def list_backups():
    """Return the save backups on this PC."""
    settings.ensure_dirs()
    out = []
    root = settings.SAVES_DIR
    if not os.path.isdir(root):
        return out
    for user in sorted(os.listdir(root), key=str.lower):
        user_dir = os.path.join(root, user)
        if not os.path.isdir(user_dir):
            continue
        for platform in sorted(os.listdir(user_dir), key=str.lower):
            plat_dir = os.path.join(user_dir, platform)
            if not os.path.isdir(plat_dir):
                continue
            for title_id in sorted(os.listdir(plat_dir), key=str.lower):
                folder = os.path.join(plat_dir, title_id)
                if not os.path.isdir(folder):
                    continue
                meta = _read_meta(folder)
                files, size = 0, 0
                for current, _dirs, names in os.walk(folder):
                    for name in names:
                        if name in META_NAMES and current == folder:
                            continue
                        files += 1
                        try:
                            size += os.path.getsize(os.path.join(current, name))
                        except OSError:
                            pass
                out.append({
                    "user": str(meta.get("user") or user),
                    "platform": str(meta.get("platform") or platform),
                    "titleId": str(meta.get("titleId") or title_id),
                    "files": int(meta.get("files") or files),
                    "size": int(meta.get("size") or size),
                    "backedUp": str(meta.get("backedUp") or ""),
                })
    out.sort(key=lambda item: (item["titleId"], item["platform"], item["user"]))
    return out


def list_saves(cfg, with_stats=True):
    """List save folders on the PS5. Returns {"saves": [...], "backups": [...]}."""
    settings.ensure_dirs()
    backups = {(_check_parts(b["user"], b["platform"], b["titleId"])): b for b in list_backups()}
    rows = []
    with ftpclient.PS5FTP(cfg) as client:
        try:
            users = [e for e in client.listdir(HOME_ROOT) if e["dir"] and USER_RE.match(e["name"])]
        except ftpclient.FTPError as exc:
            raise SavesError(str(exc)) from exc
        for user_entry in users:
            user = user_entry["name"]
            for platform, sub in PLATFORMS:
                base = posixpath.join(HOME_ROOT, user, sub)
                try:
                    entries = client.listdir(base)
                except ftpclient.FTPError:
                    continue
                for entry in entries:
                    if not entry["dir"] or not TITLE_RE.match(entry["name"]):
                        continue
                    title_id = entry["name"]
                    files, size = _tree_stats(client, entry["path"]) if with_stats else (0, 0)
                    backup = backups.get((user, platform, title_id))
                    rows.append({
                        "user": user,
                        "platform": platform,
                        "titleId": title_id,
                        "path": entry["path"],
                        "files": files,
                        "size": size,
                        "modified": entry.get("modified") or "",
                        "hasBackup": backup is not None,
                        "backup": backup or None,
                    })
    rows.sort(key=lambda item: (item["titleId"], item["platform"], item["user"]))
    return {"saves": rows, "backups": list_backups()}


# -- background backup / restore job -----------------------------------------

class _Cancelled(Exception):
    pass


_job_lock = threading.Lock()
_job = {
    "active": False, "action": "", "state": "idle", "message": "", "error": "",
    "user": "", "platform": "", "titleId": "", "filesDone": 0, "totalFiles": 0,
    "bytesDone": 0, "totalBytes": 0, "started": 0, "finished": 0, "cancel": False,
    "restartHint": "",
}


def job_status():
    with _job_lock:
        return dict(_job)


def cancel_job():
    with _job_lock:
        if not _job["active"]:
            return False
        _job["cancel"] = True
    return True


def _set_job(**values):
    with _job_lock:
        _job.update(values)


def _count_remote(client, remote, job):
    files, size = 0, 0
    stack = [remote]
    while stack:
        path = stack.pop()
        entries = client.listdir(path)
        for entry in entries:
            if entry["dir"]:
                stack.append(entry["path"])
            else:
                files += 1
                size += int(entry.get("size") or 0)
    return files, size


def _count_local(folder):
    files, size = 0, 0
    for current, _dirs, names in os.walk(folder):
        for name in names:
            if name in META_NAMES and current == folder:
                continue
            files += 1
            try:
                size += os.path.getsize(os.path.join(current, name))
            except OSError:
                pass
    return files, size


def _chmod_quiet(client, path, mode):
    """Match the permissions of the console's own save folders when FTP allows it."""
    try:
        client.chmod(path, mode)
    except ftpclient.FTPError:
        pass


def _download_tree(client, remote, local, job):
    os.makedirs(local, exist_ok=True)
    for entry in client.listdir(remote):
        if job["cancel"]:
            raise _Cancelled()
        target = os.path.join(local, entry["name"])
        if entry["dir"]:
            _download_tree(client, entry["path"], target, job)
        else:
            part = target + ".part"
            client.download(entry["path"], part)
            os.replace(part, target)
            with _job_lock:
                _job["filesDone"] += 1
                _job["bytesDone"] += int(entry.get("size") or 0)


def _verify_restored(client, remote, uploaded):
    """Return the relative paths of uploaded files that are missing or have a wrong size."""
    if not uploaded:
        return []
    seen = {}
    stack = [remote]
    try:
        while stack:
            path = stack.pop()
            for entry in client.listdir(path):
                if entry.get("dir"):
                    stack.append(entry["path"])
                else:
                    seen[posixpath.relpath(entry["path"], remote)] = int(entry.get("size") or -1)
    except ftpclient.FTPError as exc:
        raise SavesError("The restored files could not be checked on the PS5: %s" % exc) from exc
    return sorted(rel for rel, size in uploaded.items() if seen.get(rel) != size)


def _backup_worker(cfg, user, platform, title_id):
    remote = _remote_base(user, platform, title_id)
    work = os.path.join(settings.TMP_DIR, uuid.uuid4().hex)
    try:
        with ftpclient.PS5FTP(cfg) as client:
            total_files, total_bytes = _count_remote(client, remote, _job)
            _set_job(totalFiles=total_files, totalBytes=total_bytes, message="Reading files from the PS5...")
            _download_tree(client, remote, work, _job)
        files, size = _count_local(work)
        meta = {
            "user": user, "platform": platform, "titleId": title_id,
            "files": files, "size": size,
            "backedUp": time.strftime("%Y-%m-%d %H:%M"),
            "source": remote,
        }
        with open(os.path.join(work, META_NAME), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        dest = _backup_dir(user, platform, title_id)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        old = dest + ".old-" + uuid.uuid4().hex[:6]
        if os.path.isdir(dest):
            os.replace(dest, old)
        os.replace(work, dest)
        shutil.rmtree(old, ignore_errors=True)
        _set_job(
            active=False, state="done", message="Saved %s %s (%d files, %s) to this PC." % (
                title_id, "PS5" if platform == "ps5" else "PS4", files, _fmt(size)
            ),
            filesDone=files, totalFiles=files, bytesDone=size, totalBytes=size,
            finished=time.time(),
        )
    except _Cancelled:
        shutil.rmtree(work, ignore_errors=True)
        _set_job(active=False, state="cancelled", message="Backup cancelled. Nothing on the PS5 was changed.", finished=time.time())
    except Exception as exc:  # keep the job status readable for the page
        shutil.rmtree(work, ignore_errors=True)
        _set_job(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())


def _restore_worker(cfg, user, platform, title_id):
    dest = _backup_dir(user, platform, title_id)
    remote = _remote_base(user, platform, title_id)
    if not os.path.isdir(dest):
        _set_job(active=False, state="error", error="The backup was not found on this PC.", message="The backup was not found on this PC.")
        return
    try:
        total_files, total_bytes = _count_local(dest)
        _set_job(totalFiles=total_files, totalBytes=total_bytes, message="Writing files to the PS5...")
        with ftpclient.PS5FTP(cfg) as client:
            pre_backup = ""
            try:
                existing = client.listdir(remote)
            except ftpclient.FTPError:
                existing = []
            if existing:
                _set_job(message="Saving a copy of the current PS5 save on this PC first...")
                stamp = time.strftime("%Y%m%d-%H%M%S")
                base_pre = os.path.join(settings.BACKUP_DIR, "saves", user, platform)
                pre_backup = os.path.join(base_pre, "%s-pre-restore-%s" % (title_id, stamp))
                bump = 1
                while os.path.isdir(pre_backup):
                    bump += 1
                    pre_backup = os.path.join(base_pre, "%s-pre-restore-%s-%d" % (title_id, stamp, bump))
                os.makedirs(pre_backup, exist_ok=True)
                try:
                    _download_tree(client, remote, pre_backup, {"cancel": _job["cancel"]})
                except ftpclient.FTPError:
                    shutil.rmtree(pre_backup, ignore_errors=True)
                    pre_backup = ""
                _set_job(message="Writing files to the PS5...")
            client.makedirs(remote)
            _chmod_quiet(client, remote, 0o700)
            uploaded = {}
            stack = [(dest, remote)]
            while stack:
                local_dir, remote_dir = stack.pop()
                for name in sorted(os.listdir(local_dir)):
                    full = os.path.join(local_dir, name)
                    if local_dir == dest and name in META_NAMES:
                        continue
                    target = posixpath.join(remote_dir, name)
                    if os.path.isdir(full):
                        client.makedirs(target)
                        _chmod_quiet(client, target, 0o700)
                        stack.append((full, target))
                    elif os.path.isfile(full):
                        if _job["cancel"]:
                            raise _Cancelled()
                        client.upload(full, target)
                        _chmod_quiet(client, target, 0o600)
                        size = os.path.getsize(full)
                        uploaded[posixpath.relpath(target, remote)] = size
                        with _job_lock:
                            _job["filesDone"] += 1
                            _job["bytesDone"] += size
            # Check that every restored file is on the PS5 with the backup size.
            _set_job(message="Checking the restored files on the PS5...")
            bad = _verify_restored(client, remote, uploaded)
            if bad:
                sample = ", ".join(bad[:5])
                _set_job(
                    active=False, state="error",
                    error="%d file(s) on the PS5 do not match the backup size: %s" % (len(bad), sample),
                    message="Restore finished, but %d file(s) on the PS5 do not match the backup size: %s" % (len(bad), sample),
                    finished=time.time(),
                )
                return
            restart_hint = "Restart the PS5 if the restored save does not show or load in the game yet."
            # Put the save back into the console's save list (savedata.db).
            _set_job(message="Updating the PS5 save list (savedata.db)...")
            repair_note = ""
            try:
                rep = savedb.repair(client, user, platform, title_id, dest)
                if rep.get("added") or rep.get("updated"):
                    repair_note = (
                        " The PS5 save list was updated (%d added, %d updated; savedata.db copy kept at %s)."
                        " Restart the PS5 if the save does not show or load in the game yet."
                        % (len(rep.get("added") or []), len(rep.get("updated") or []), rep.get("backup") or "")
                    )
                elif rep.get("skipped"):
                    repair_note = " " + rep["skipped"]
            except Exception as exc:  # the files are on the PS5; only the list update failed
                repair_note = " The PS5 save list was not updated: %s" % exc
        message = "Restored %s %s (%d files) to the PS5; every file matched the backup size." % (
            title_id, "PS5" if platform == "ps5" else "PS4", total_files
        )
        message += repair_note
        if restart_hint not in message:
            message += " " + restart_hint
        if pre_backup:
            message += " The save that was on the console is kept at %s." % pre_backup.replace("\\", "/")
        _set_job(
            active=False, state="done", message=message, restartHint=restart_hint,
            filesDone=total_files, totalFiles=total_files, bytesDone=total_bytes, totalBytes=total_bytes,
            finished=time.time(),
        )
    except _Cancelled:
        _set_job(active=False, state="cancelled", message="Restore cancelled. Some files may already be on the PS5.", finished=time.time())
    except Exception as exc:
        _set_job(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _start(cfg, action, user, platform, title_id):
    user, platform, title_id = _check_parts(user, platform, title_id)
    with _job_lock:
        if _job["active"]:
            raise SavesError("A save backup or restore is already running. Wait for it to finish.")
        _job.update({
            "active": True, "action": action, "state": "running", "message": "Starting...",
            "error": "", "user": user, "platform": platform, "titleId": title_id,
            "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
            "started": time.time(), "finished": 0, "cancel": False, "restartHint": "",
        })
    target = _backup_worker if action == "backup" else _restore_worker
    thread = threading.Thread(target=target, args=(cfg, user, platform, title_id), name="save-" + action, daemon=True)
    thread.start()
    return job_status()


def start_backup(cfg, user, platform, title_id):
    return _start(cfg, "backup", user, platform, title_id)


def start_restore(cfg, user, platform, title_id):
    user, platform, title_id = _check_parts(user, platform, title_id)
    if not os.path.isdir(_backup_dir(user, platform, title_id)):
        raise SavesError("No backup of %s is on this PC yet. Press Back up to PC first." % title_id)
    return _start(cfg, "restore", user, platform, title_id)


def _child_under(root, path):
    """Normalize `path` and refuse anything outside `root`."""
    root = ftpclient.norm(root)
    path = ftpclient.norm(path)
    if root != "/" and path != root and not path.startswith(root.rstrip("/") + "/"):
        raise SavesError("Refusing to change a path outside the save folder.")
    return path


def _delete_tree(client, remote, depth=0):
    """Delete the files and subfolders under `remote` (not `remote` itself)."""
    if depth > 32:
        raise SavesError("The save folder is nested too deeply to remove safely.")
    files, size = 0, 0
    for entry in client.listdir(remote):
        name = str(entry.get("name") or "")
        if not name or name in (".", "..") or "/" in name or "\\" in name:
            raise SavesError("The save folder has an unsafe file name: %r" % name[:80])
        path = _child_under(remote, posixpath.join(remote, name))
        if entry.get("dir"):
            count, total = _delete_tree(client, path, depth + 1)
            client.delete(path, is_dir=True)
            files += count
            size += total
        else:
            client.delete(path, is_dir=False)
            files += 1
            size += int(entry.get("size") or 0)
    return files, size


def _fresh_backup(cfg, user, platform, title_id):
    """Back up the save to the PC now (blocking). Return (files, size, backup_dir)."""
    remote = _remote_base(user, platform, title_id)
    work = os.path.join(settings.TMP_DIR, uuid.uuid4().hex)
    counter = {"cancel": False, "filesDone": 0, "bytesDone": 0}
    try:
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(remote)
            except ftpclient.FTPError as exc:
                raise SavesError("The save folder was not found on the PS5 (%s). Nothing was deleted." % exc) from exc
            _download_tree(client, remote, work, counter)
        files, size = _count_local(work)
        if not files:
            raise SavesError("The save folder on the PS5 has no files. Nothing was deleted.")
        meta = {
            "user": user, "platform": platform, "titleId": title_id,
            "files": files, "size": size,
            "backedUp": time.strftime("%Y-%m-%d %H:%M"),
            "source": remote,
        }
        with open(os.path.join(work, META_NAME), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        dest = _backup_dir(user, platform, title_id)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        old = dest + ".old-" + uuid.uuid4().hex[:6]
        if os.path.isdir(dest):
            os.replace(dest, old)
        os.replace(work, dest)
        shutil.rmtree(old, ignore_errors=True)
        return files, size, dest
    except SavesError:
        shutil.rmtree(work, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise SavesError("The save could not be backed up to this PC: %s. Nothing was deleted." % exc) from exc


def delete_ps5(cfg, user, platform, title_id, confirm=False):
    """Delete one save on the PS5 after keeping a fresh backup on this PC.

    The backup is made first and checked; when it fails, nothing on the PS5 changes.
    Then the save folder is removed over FTP and the savedata.db row(s) for the title
    are removed when the database can be updated safely (PS5 saves only).
    """
    user, platform, title_id = _check_parts(user, platform, title_id)
    if not confirm:
        raise SavesError("Set confirm to true to delete a save on the PS5. This cannot be undone.")
    with _job_lock:
        if _job["active"]:
            raise SavesError("A save backup or restore is already running. Wait for it to finish.")
    settings.ensure_dirs()
    backup_files, backup_bytes, backup_dir = _fresh_backup(cfg, user, platform, title_id)
    remote = _remote_base(user, platform, title_id)
    db_updated = False
    db_note = ""
    try:
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(remote)
            except ftpclient.FTPError as exc:
                raise SavesError("The save folder was not found on the PS5. The fresh backup is on this PC.") from exc
            remote_files, remote_bytes = _delete_tree(client, remote)
            client.delete(remote, is_dir=True)
            try:
                rep = savedb.remove(client, user, platform, title_id)
                if rep.get("removed"):
                    db_updated = True
                    db_note = (
                        " The PS5 save list was updated (%d row(s) removed; savedata.db copy kept at %s)."
                        % (len(rep.get("removed") or []), (rep.get("backup") or "").replace("\\", "/"))
                    )
                elif rep.get("skipped"):
                    db_note = " " + str(rep["skipped"])
            except Exception as exc:  # the files are gone and backed up; only the list update failed
                db_note = " The PS5 save list was not updated: %s" % exc
    except SavesError:
        raise
    except Exception as exc:
        raise SavesError(
            "The save folder was not fully removed: %s. The fresh backup on this PC is kept." % exc
        ) from exc
    message = "Deleted %s %s on the PS5 (%d files, %s). A fresh backup is on this PC (%d files, %s)." % (
        title_id, "PS5" if platform == "ps5" else "PS4", remote_files, _fmt(remote_bytes),
        backup_files, _fmt(backup_bytes),
    )
    message += db_note
    return {
        "ok": True, "user": user, "platform": platform, "titleId": title_id,
        "backupFiles": backup_files, "backupBytes": backup_bytes,
        "remoteFiles": remote_files, "remoteBytes": remote_bytes,
        "dbUpdated": db_updated, "dbNote": db_note.strip(),
        "backupDir": backup_dir, "message": message,
    }


def delete_backup(user, platform, title_id):
    folder = _backup_dir(user, platform, title_id)
    if not os.path.isdir(folder):
        return True
    with _job_lock:
        if _job["active"] and _job["user"] == user and _job["platform"] == platform and _job["titleId"] == title_id:
            raise SavesError("That save is being copied right now. Wait for it to finish.")
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        raise SavesError("Cannot remove the save backup folder on this PC: %s" % exc) from exc
    # clean up empty parent folders
    for path in (os.path.dirname(folder), os.path.dirname(os.path.dirname(folder))):
        try:
            if os.path.isdir(path) and not os.listdir(path):
                os.rmdir(path)
        except OSError:
            pass
    return True


def backup_files(user, platform, title_id):
    folder = _backup_dir(user, platform, title_id)
    if not os.path.isdir(folder):
        raise SavesError("That save backup is not on this PC.")
    files = []
    for current, _dirs, names in os.walk(folder):
        for name in sorted(names):
            full = os.path.join(current, name)
            rel = os.path.relpath(full, folder).replace("\\", "/")
            if rel in META_NAMES or rel.startswith(META_NAMES[0] + ".") or rel.startswith(META_NAMES[1] + "."):
                continue
            try:
                size = os.path.getsize(full)
                modified = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(full)))
            except OSError:
                continue
            files.append({"name": rel, "size": size, "modified": modified})
            if len(files) >= 500:
                break
        if len(files) >= 500:
            break
    files.sort(key=lambda item: item["name"].lower())
    return {"user": user, "platform": platform, "titleId": title_id, "files": files[:500], "meta": _read_meta(folder)}
