"""Back up an installed PS5 app folder to a USB drive and restore it back.

Folder apps live in /data/homebrew/<TITLEID> on the PS5 (ShadowMountPlus scan
folder). Both the console folders and the USB drive are reached over FTP on the
PS5, so each file goes through this PC in a temp folder under data/tmp and is
size-checked on the target.

USB layout:   /mnt/usbN/ps5-aio-studio/apps/<TITLEID>/...  (the app folder)
              /mnt/usbN/ps5-aio-studio/apps/<TITLEID>.ps5-aio-studio-app.json
Console:      /data/homebrew/<TITLEID>                installed folder app
              /data/ps5-aio-studio-staging/<token>/   staging during restore
              /data/ps5-aio-studio-backup/<TITLEID>    old folder kept on restore

Restore is a safe swap: the backup is copied to a staging folder and checked
(file count and bytes), the old app folder is moved to the backup folder, then
the staged folder is renamed into place. If anything fails, the old folder is
put back. No file is deleted on the console or the USB drive except our own
staging folders after a cancel or error, the older backup copy on the USB drive
that a confirmed Replace overwrites, and the previous /data/ps5-aio-studio-backup
copy for the same app that the restore swap replaces (one rollback copy per app,
the same rule as the Store safe update).
"""

import json
import os
import posixpath
import re
import shutil
import threading
import time
import uuid

from . import ftpclient, settings, shell, store, usbcopy

HOMEBREW_ROOT = "/data/homebrew"
STAGING_ROOT = "/data/ps5-aio-studio-staging"
BACKUP_ROOT = "/data/ps5-aio-studio-backup"
META_SUFFIX = ".ps5-aio-studio-app.json"
APP_RE = re.compile(r"^[A-Z]{4}\d{5}$")
REQUIRED_FILES = ("eboot.bin", "sce_sys/param.json")


class AppUsbError(Exception):
    pass


class _Cancelled(Exception):
    pass


def _fmt(size):
    return usbcopy._fmt(size)


def _check_host(cfg):
    if not str((cfg or {}).get("host") or "").strip():
        raise AppUsbError("No PS5 address is set. Open Settings and enter the IP address of your console.")


def _check_mount(mount):
    mount = str(mount or "").strip()
    if not usbcopy.MOUNT_RE.match(mount):
        raise AppUsbError("Pick a USB drive on the PS5 (usb0 to usb7).")
    return mount


def _check_app_id(app_id):
    app_id = str(app_id or "").strip().upper()
    if not APP_RE.match(app_id):
        raise AppUsbError("Pick an app folder with a title ID like PPSA01234.")
    return app_id


def _param(client, folder):
    try:
        text = client.read_text(posixpath.join(folder, "sce_sys", "param.json"), missing_ok=True)
    except ftpclient.FTPError:
        return "", ""
    if not text:
        return "", ""
    return store.read_param_version(text)


def _meta_path(mount, app_id):
    return posixpath.join(mount, usbcopy.USB_ROOT, "apps", app_id + META_SUFFIX)


def _read_meta(client, mount, app_id):
    try:
        text = client.read_text(_meta_path(mount, app_id), missing_ok=True, limit=65536)
    except ftpclient.FTPError:
        return {}
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_meta(client, mount, app_id, meta):
    client.write_text(_meta_path(mount, app_id), json.dumps(meta, indent=2), ensure_parent=True)


def _tree_entries(client, root):
    """Return [{path, rel, size}] for every file under root. Checks names and count."""
    out = []
    stack = [(root, "")]
    while stack:
        path, rel = stack.pop()
        for entry in client.listdir(path):
            name = str(entry.get("name") or "")
            if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
                raise AppUsbError("The folder %s has a file name that cannot be copied: %r" % (path, name[:80]))
            child_rel = posixpath.join(rel, name) if rel else name
            if entry.get("dir"):
                stack.append((entry["path"], child_rel))
            else:
                out.append({"path": entry["path"], "rel": child_rel, "size": int(entry.get("size") or 0)})
    out.sort(key=lambda item: item["rel"].lower())
    return out


def _has_required(files):
    rels = {item["rel"] for item in files}
    return [name for name in REQUIRED_FILES if name not in rels]


def _remove_tree(client, root):
    """Remove our own staging or replaced backup folder. Best effort, never raises."""
    try:
        entries = client.listdir(root)
    except ftpclient.FTPError:
        return
    for entry in entries:
        if entry.get("dir"):
            _remove_tree(client, entry["path"])
        else:
            try:
                client.delete(entry["path"])
            except ftpclient.FTPError:
                pass
    try:
        client.delete(root, is_dir=True)
    except ftpclient.FTPError:
        pass


def _remove_empty_folder(client, folder):
    """Remove a folder only when it is empty (for example our staging root)."""
    try:
        client.delete(folder, is_dir=True)
    except ftpclient.FTPError:
        pass


def _cleanup_remote(cfg, root, empty_parents=()):
    try:
        with ftpclient.PS5FTP(cfg) as client:
            _remove_tree(client, root)
            for folder in empty_parents:
                _remove_empty_folder(client, folder)
    except Exception:
        pass


def _free_bytes(cfg, mount):
    try:
        info = usbcopy.parse_df(shell.run(cfg, "df")).get(mount)
        return int(info["avail"]) if info else None
    except Exception:
        return None


def _refresh_registered_metadata(client, app_id, remote):
    """Refresh the console's registered app metadata copies after a restore.

    Same safe rule as the Store safe update: only files that already exist in
    /user/appmeta/<id>, /user/app/<id>/sce_sys or /user/app/<id>/icon0.png are
    replaced, and only param.json, param.sfo and image/audio files up to 8 MB.
    Returns the number of files written.
    """
    meta_dir = posixpath.join("/user/appmeta", app_id)
    app_dir = posixpath.join("/user/app", app_id)
    app_sce_sys = posixpath.join(app_dir, "sce_sys")
    src_sce_sys = posixpath.join(remote, "sce_sys")

    def files_in(folder):
        try:
            return {e["name"].lower(): e for e in client.listdir(folder) if not e.get("dir")}
        except ftpclient.FTPError:
            return None

    meta_files = files_in(meta_dir)
    app_files = files_in(app_dir)
    app_sce_files = files_in(app_sce_sys)
    src_files = files_in(src_sce_sys)
    if not meta_files or not app_files or not app_sce_files or not src_files:
        return 0
    targets = []
    for low, entry in src_files.items():
        if low in ("param.json", "param.sfo") or low.endswith((".png", ".dds", ".at9")):
            if low in meta_files:
                targets.append((low, meta_files[low]["path"]))
            if low in app_sce_files:
                targets.append((low, app_sce_files[low]["path"]))
    if "icon0.png" in src_files and "icon0.png" in app_files:
        targets.append(("icon0.png", app_files["icon0.png"]["path"]))
    written = 0
    for low, target in targets:
        entry = src_files.get(low)
        if entry is None or int(entry.get("size") or 0) > 8 * 1024 * 1024:
            continue
        try:
            data = client.download_bytes(entry["path"], limit=8 * 1024 * 1024)
            client.write_bytes(target, data, atomic=True)
            written += 1
        except (ftpclient.FTPError, AttributeError):
            continue
    return written


# -- job state -----------------------------------------------------------------

_job_lock = threading.Lock()
_job = {
    "active": False, "action": "", "state": "idle", "phase": "", "message": "", "error": "",
    "appId": "", "mount": "", "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
    "started": 0, "finished": 0, "cancel": False,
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


def _is_cancelled():
    with _job_lock:
        return bool(_job["cancel"])


def _copy_file(client, src_path, dst_path, size, work):
    local = os.path.join(work, uuid.uuid4().hex + ".part")
    try:
        try:
            client.download(src_path, local)
        except ftpclient.FTPError as exc:
            raise AppUsbError("Download of %s failed: %s" % (posixpath.basename(src_path), exc)) from exc
        if os.path.getsize(local) != size:
            raise AppUsbError(
                "The download of %s did not have the expected size (%d of %d bytes)."
                % (posixpath.basename(src_path), os.path.getsize(local), size)
            )
        try:
            client.upload(local, dst_path, ensure_parent=True)
        except ftpclient.FTPError as exc:
            raise AppUsbError("Upload of %s failed: %s" % (posixpath.basename(src_path), exc)) from exc
        got = client.remote_size(dst_path)
        if got is not None and got != size:
            raise AppUsbError(
                "The copy of %s has the wrong size on the target (%d bytes, expected %d)."
                % (posixpath.basename(src_path), got, size)
            )
    finally:
        try:
            os.remove(local)
        except OSError:
            pass
    with _job_lock:
        _job["filesDone"] += 1
        _job["bytesDone"] += size


# -- overview ------------------------------------------------------------------

def overview(cfg, mount=None):
    """List USB drives, installed app folders on the PS5 and app backups on USB."""
    _check_host(cfg)
    mount = _check_mount(mount) if mount else ""
    drives = usbcopy.list_drives(cfg).get("drives") or []
    installed, backups = [], []
    with ftpclient.PS5FTP(cfg) as client:
        try:
            entries = client.listdir(HOMEBREW_ROOT)
        except ftpclient.FTPError:
            entries = []
        for entry in entries:
            if not entry.get("dir") or not APP_RE.match(entry["name"]):
                continue
            raw, title = _param(client, entry["path"])
            installed.append({
                "appId": entry["name"], "path": entry["path"],
                "title": title or entry["name"],
                "version": store.version_label(raw) if raw else "",
            })
        mounts = [mount] if mount else [d["mount"] for d in drives]
        for one in mounts:
            apps_root = posixpath.join(one, usbcopy.USB_ROOT, "apps")
            try:
                entries = client.listdir(apps_root)
            except ftpclient.FTPError:
                continue
            for entry in entries:
                if not entry.get("dir") or not APP_RE.match(entry["name"]):
                    continue
                meta = _read_meta(client, one, entry["name"])
                backups.append({
                    "appId": entry["name"], "mount": one, "path": entry["path"],
                    "title": str(meta.get("title") or entry["name"]),
                    "version": str(meta.get("version") or ""),
                    "files": int(meta.get("files") or 0),
                    "bytes": int(meta.get("bytes") or 0),
                    "backedUp": str(meta.get("backedUp") or ""),
                    "hasInfo": bool(meta),
                })
    installed.sort(key=lambda item: item["appId"])
    backups.sort(key=lambda item: (item["mount"], item["appId"]))
    return {"drives": drives, "installed": installed, "backups": backups, "job": job_status()}


# -- backup worker -------------------------------------------------------------

def _backup_worker(cfg, mount, app_id, replace):
    token = uuid.uuid4().hex[:10]
    source = posixpath.join(HOMEBREW_ROOT, app_id)
    apps_root = posixpath.join(mount, usbcopy.USB_ROOT, "apps")
    final = posixpath.join(apps_root, app_id)
    stage_root = posixpath.join(mount, usbcopy.USB_ROOT, "apps-staging", token)
    stage = posixpath.join(stage_root, app_id)
    old = posixpath.join(mount, usbcopy.USB_ROOT, "apps-old-" + token)
    work = os.path.join(settings.TMP_DIR, "appusb-" + token)
    os.makedirs(work, exist_ok=True)
    swapped = False
    renamed = False

    def finish(**values):
        shutil.rmtree(work, ignore_errors=True)
        _set_job(**values)

    try:
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(mount)
            except ftpclient.FTPError as exc:
                raise AppUsbError("The USB drive %s is not mounted on the PS5 now." % mount) from exc
            try:
                client.listdir(source)
            except ftpclient.FTPError as exc:
                raise AppUsbError("The app folder %s was not found on the PS5." % source) from exc
            files = _tree_entries(client, source)
            if not files:
                raise AppUsbError("The app folder %s is empty. Nothing was copied." % source)
            missing = _has_required(files)
            if missing:
                raise AppUsbError(
                    "The folder %s is not a PS5 app folder (no %s). Nothing was copied."
                    % (source, ", ".join(missing))
                )
            total_bytes = sum(item["size"] for item in files)
            _set_job(phase="copying", totalFiles=len(files), totalBytes=total_bytes,
                     message="Checking free space on %s..." % mount)
            free = _free_bytes(cfg, mount)
            if free is not None and free < total_bytes:
                raise AppUsbError(
                    "Not enough free space on %s: %s free, the app needs %s. Nothing was copied."
                    % (mount, _fmt(free), _fmt(total_bytes))
                )
            try:
                target_entries = client.listdir(apps_root)
            except ftpclient.FTPError:
                target_entries = []
            target_exists = any(e.get("dir") and e["name"] == app_id for e in target_entries)
            if target_exists and not replace:
                raise AppUsbError(
                    "A backup of %s is already on %s. Tick Replace to replace it, or pick another drive."
                    % (app_id, mount)
                )
            client.makedirs(apps_root)
            client.makedirs(stage)
            for item in files:
                if _is_cancelled():
                    raise _Cancelled()
                _set_job(message="Copying " + item["rel"])
                _copy_file(client, item["path"], posixpath.join(stage, item["rel"]), item["size"], work)
            _set_job(phase="checking", message="Checking the copy on the USB drive...")
            staged = _tree_entries(client, stage)
            if len(staged) != len(files) or sum(i["size"] for i in staged) != total_bytes:
                raise AppUsbError(
                    "The copy on the USB drive does not match the app folder (%d of %d files, %s of %s bytes). "
                    "The older backup (if any) was not changed."
                    % (len(staged), len(files), sum(i["size"] for i in staged), total_bytes)
                )
            if target_exists and replace:
                client.rename(final, old)
                swapped = True
            try:
                client.rename(stage, final)
            except ftpclient.FTPError as exc:
                if swapped:
                    try:
                        client.rename(old, final)
                    except ftpclient.FTPError:
                        pass
                    swapped = False
                raise AppUsbError(
                    "The new backup could not be moved into place on the USB drive. The older backup was kept. %s" % exc
                ) from exc
            renamed = True
            raw, title = _param(client, final)
            meta = {
                "appId": app_id, "title": title or app_id,
                "version": store.version_label(raw) if raw else "",
                "files": len(files), "bytes": total_bytes,
                "backedUp": time.strftime("%Y-%m-%d %H:%M"),
                "source": source,
            }
            try:
                _write_meta(client, mount, app_id, meta)
            except ftpclient.FTPError:
                pass
            if swapped:
                _remove_tree(client, old)
                swapped = False
            _remove_tree(client, stage_root)
            _remove_empty_folder(client, posixpath.dirname(stage_root))
        message = "Backed up %s to %s (%d files, %s)." % (app_id, final, len(files), _fmt(total_bytes))
        if target_exists and replace:
            message = "Replaced the backup of %s on %s (%d files, %s)." % (app_id, mount, len(files), _fmt(total_bytes))
        finish(active=False, state="done", phase="done", message=message, finished=time.time())
    except _Cancelled:
        _cleanup_remote(cfg, stage_root, [posixpath.dirname(stage_root)])
        finish(active=False, state="cancelled",
               message="Backup cancelled. The app folder on the PS5 and any older USB backup were not changed.",
               finished=time.time())
    except Exception as exc:
        if not renamed:
            _cleanup_remote(cfg, stage_root, [posixpath.dirname(stage_root)])
        if swapped:
            _cleanup_remote(cfg, old)
        finish(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())
    finally:
        shutil.rmtree(work, ignore_errors=True)


# -- restore worker ------------------------------------------------------------

def _ensure_not_running(cfg, app_id):
    """Refuse a restore while the app runs on the PS5 (only checkable when shsrv is on)."""
    try:
        procs = shell.list_processes(cfg)
    except shell.ShellError:
        return
    needle = app_id.lower()
    for row in procs:
        text = " ".join(str(row.get(key) or "") for key in ("app_id", "title_id", "cmd")).lower()
        if needle in text:
            raise AppUsbError(
                "Close %s on the PS5 first, then press Restore again. No file was changed." % app_id
            )


def _restore_worker(cfg, mount, app_id):
    token = uuid.uuid4().hex[:10]
    src_root = posixpath.join(mount, usbcopy.USB_ROOT, "apps", app_id)
    stage_root = posixpath.join(STAGING_ROOT, token)
    stage = posixpath.join(stage_root, app_id)
    target = posixpath.join(HOMEBREW_ROOT, app_id)
    backup = posixpath.join(BACKUP_ROOT, app_id)
    work = os.path.join(settings.TMP_DIR, "appusb-" + token)
    os.makedirs(work, exist_ok=True)

    def finish(**values):
        shutil.rmtree(work, ignore_errors=True)
        _set_job(**values)

    try:
        _ensure_not_running(cfg, app_id)
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(mount)
            except ftpclient.FTPError as exc:
                raise AppUsbError("The USB drive %s is not mounted on the PS5 now." % mount) from exc
            try:
                client.listdir(src_root)
            except ftpclient.FTPError as exc:
                raise AppUsbError("No app backup was found for %s on %s." % (app_id, mount)) from exc
            files = _tree_entries(client, src_root)
            if not files:
                raise AppUsbError("The app backup for %s on %s is empty. Nothing was restored." % (app_id, mount))
            missing = _has_required(files)
            if missing:
                raise AppUsbError(
                    "The backup on the USB drive is not a PS5 app folder (no %s). Nothing was restored."
                    % ", ".join(missing)
                )
            total_bytes = sum(item["size"] for item in files)
            _set_job(phase="copying", totalFiles=len(files), totalBytes=total_bytes,
                     message="Copying %s from %s to the PS5..." % (app_id, mount))
            try:
                free = usbcopy.parse_df(shell.run(cfg, "df")).get("/data")
                data_avail = int(free["avail"]) if free else None
            except Exception:
                data_avail = None
            if data_avail is not None and data_avail < total_bytes:
                raise AppUsbError(
                    "Not enough free space on /data on the PS5: %s free, the app needs %s. Nothing was restored."
                    % (_fmt(data_avail), _fmt(total_bytes))
                )
            client.makedirs(HOMEBREW_ROOT)
            client.makedirs(stage)
            for item in files:
                if _is_cancelled():
                    raise _Cancelled()
                _set_job(message="Restoring " + item["rel"])
                _copy_file(client, item["path"], posixpath.join(stage, item["rel"]), item["size"], work)
            _set_job(phase="checking", message="Checking the staged copy on the PS5...")
            staged = _tree_entries(client, stage)
            staged_bytes = sum(i["size"] for i in staged)
            if len(staged) != len(files) or staged_bytes != total_bytes:
                raise AppUsbError(
                    "The restored files on the PS5 did not match the USB backup (%d of %d files, %s of %s bytes). "
                    "Nothing was changed." % (len(staged), len(files), staged_bytes, total_bytes)
                )
            _set_job(phase="replacing", message="Putting the app folder in place...")
            try:
                existing = any(e.get("dir") and e["name"] == app_id for e in client.listdir(HOMEBREW_ROOT))
            except ftpclient.FTPError:
                existing = False
            moved_old = False
            if existing:
                client.makedirs(BACKUP_ROOT)
                try:
                    if any(e["name"] == app_id for e in client.listdir(BACKUP_ROOT)):
                        _remove_tree(client, backup)
                except ftpclient.FTPError:
                    pass
                try:
                    client.rename(target, backup)
                except ftpclient.FTPError as exc:
                    raise AppUsbError(
                        "The old app folder could not be moved to %s. Nothing was changed. %s" % (BACKUP_ROOT, exc)
                    ) from exc
                moved_old = True
            try:
                client.rename(stage, target)
            except ftpclient.FTPError as exc:
                if moved_old:
                    try:
                        client.rename(backup, target)
                        _remove_empty_folder(client, BACKUP_ROOT)
                    except ftpclient.FTPError:
                        pass
                    moved_old = False
                raise AppUsbError(
                    "The restored files could not be moved into place. The old app folder was put back. %s" % exc
                ) from exc
            _remove_tree(client, stage_root)
            _remove_empty_folder(client, STAGING_ROOT)
            refreshed = _refresh_registered_metadata(client, app_id, target)
            raw, title = _param(client, target)
        message = "Restored %s to %s on the PS5 (%d files, %s)." % (app_id, target, len(files), _fmt(total_bytes))
        if moved_old:
            message += " The old app folder is kept at %s." % backup
        if refreshed:
            message += " Refreshed %d app metadata files." % refreshed
        message += " Close and open the app again on the PS5 (restart the PS5 if it still shows the old version)."
        finish(active=False, state="done", phase="done", message=message, finished=time.time())
    except _Cancelled:
        _cleanup_remote(cfg, stage_root, [STAGING_ROOT])
        finish(active=False, state="cancelled", message="Restore cancelled. Nothing on the PS5 was changed.",
               finished=time.time())
    except Exception as exc:
        _cleanup_remote(cfg, stage_root, [STAGING_ROOT])
        finish(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())
    finally:
        shutil.rmtree(work, ignore_errors=True)


# -- start ---------------------------------------------------------------------

def _start(action, cfg, mount, app_id, worker):
    with _job_lock:
        if _job["active"]:
            raise AppUsbError("An app backup or restore job is already running. Wait for it to finish.")
        _job.update({
            "active": True, "action": action, "state": "running", "phase": "starting", "message": "Starting...",
            "error": "", "appId": app_id, "mount": mount, "filesDone": 0, "totalFiles": 0,
            "bytesDone": 0, "totalBytes": 0, "started": time.time(), "finished": 0, "cancel": False,
        })

    def run():
        try:
            worker()
        except Exception as exc:  # keep the job state clean on a bug
            _set_job(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())

    threading.Thread(target=run, daemon=True, name="appusb-" + action).start()
    return job_status()


def start_backup(cfg, body):
    _check_host(cfg)
    mount = _check_mount((body or {}).get("mount"))
    app_id = _check_app_id((body or {}).get("appId"))
    replace = bool((body or {}).get("replace"))
    return _start("backup", cfg, mount, app_id, lambda: _backup_worker(cfg, mount, app_id, replace))


def start_restore(cfg, body):
    _check_host(cfg)
    mount = _check_mount((body or {}).get("mount"))
    app_id = _check_app_id((body or {}).get("appId"))
    return _start("restore", cfg, mount, app_id, lambda: _restore_worker(cfg, mount, app_id))
