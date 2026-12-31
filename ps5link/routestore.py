"""Store, update and payload-repository API handlers (moved out of app.py)."""

import hashlib
import os
import posixpath
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
import concurrent.futures
import urllib.error
import urllib.parse
import urllib.request

from ps5link import (
    __version__, ftpclient, history, payloads, remotecatalog, settings, shell, store,
)

from ps5link.webutil import _backup_delete_lock, ApiError, safe_name, format_size, lib_files

# Store update job state for GET /api/updates/apply/job. The POST stays blocking;
# the server is threaded (ThreadingHTTPServer), so the page can poll progress.
_update_lock = threading.Lock()
_update_job = {
    "state": "idle", "active": False, "item": "", "itemId": "",
    "done": 0, "total": 0, "bytes": 0, "totalBytes": 0,
    "message": "", "error": "", "ok": None,
    "started": 0.0, "finished": 0.0, "updated": 0, "failed": 0, "items": [],
}


def update_job_reset():
    """Forget the last store update job (tests or a clean start)."""
    with _update_lock:
        _update_job.update({
            "state": "idle", "active": False, "item": "", "itemId": "",
            "done": 0, "total": 0, "bytes": 0, "totalBytes": 0,
            "message": "", "error": "", "ok": None,
            "started": 0.0, "finished": 0.0, "updated": 0, "failed": 0, "items": [],
        })


def _update_set(**values):
    with _update_lock:
        _update_job.update(values)


def _update_row(index, **values):
    with _update_lock:
        if 0 <= index < len(_update_job["items"]):
            _update_job["items"][index].update(values)


def update_job_status():
    """Snapshot of the store update job with speed and eta (bytes per second)."""
    with _update_lock:
        snap = dict(_update_job)
        snap["items"] = [dict(row) for row in _update_job["items"]]
    active = snap.get("state") == "running"
    snap["active"] = active
    if active and snap.get("started"):
        elapsed = max(0.2, time.time() - float(snap["started"]))
        speed = float(snap.get("bytes") or 0) / elapsed
        snap["speed"] = speed
        remaining = max(0, int(snap.get("totalBytes") or 0) - int(snap.get("bytes") or 0))
        snap["eta"] = int(remaining / speed) if speed > 1 else None
    else:
        snap["speed"] = 0.0
        snap["eta"] = None
    total = int(snap.get("totalBytes") or 0)
    snap["percent"] = max(0, min(100, int(100 * int(snap.get("bytes") or 0) / total))) if total else 0
    return snap


class StoreMixin:
    def api_store_install(self):
        body = self.read_json()
        item_id = str(body.get("id") or "")
        mode = str(body.get("mode") or "library")
        tag = str(body.get("tag") or "").strip()
        return self.send_json(200, self.store_install(item_id, mode, tag or None))

    def store_install(self, item_id, mode="library", tag=None, progress=None):
        """Download, check, install and maybe run a Store item. Returns the result.

        progress(files_done, files_total, bytes_done, bytes_total) is called during an
        app ZIP upload to the PS5 (None when the caller does not ask for it).
        """
        if mode not in ("library", "ps5", "run"):
            raise ApiError(400, "Unknown install mode.")
        item = store.get_item(item_id)
        is_app = store.is_app(item)
        if is_app and mode == "run":
            mode = "ps5"  # native apps start from the PS5 home screen, not from the ELF loader
        # tag picks one older version; without it the newest release file is used.
        release = store.get_release(item, tag) if tag else store.latest_release(item)
        name = safe_name(release["name"])
        settings.ensure_dirs()
        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".part")
        dest_dir = settings.APPS_DIR if is_app else settings.LIB_DIR
        os.makedirs(dest_dir, exist_ok=True)
        saved_path = os.path.join(dest_dir, name)
        try:
            store.download_asset(release, tmp)
            size = os.path.getsize(tmp)
            digest = hashlib.sha256()
            with open(tmp, "rb") as f:
                for chunk in iter(lambda: f.read(256 * 1024), b""):
                    digest.update(chunk)
            sha256 = digest.hexdigest()
            pinned = str(release.get("sha256") or "").strip().lower()
            verified = bool(pinned and pinned == sha256)
            if pinned and not verified:
                raise ApiError(
                    502,
                    "SHA-256 check failed for %s. The downloaded file does not match the pinned checksum, so nothing was installed or replaced."
                    % name,
                )
            shutil.move(tmp, saved_path)
        finally:
            self.remove_quietly(tmp)

        steps = []
        cfg = None
        app_folder = None
        app_info = {}
        backup_path = ""
        backup_asset = ""
        backup_tag = ""
        if mode in ("ps5", "run"):
            cfg = settings.load()
            if not cfg["host"]:
                raise ApiError(
                    400,
                    "Saved to your %s, but no PS5 address is set. Open Settings, then install again."
                    % ("app downloads" if is_app else "payload library"),
                )
            if is_app:
                app_folder, steps, app_info = self.install_app_zip(
                    item, saved_path, cfg, release, progress=progress
                )
            else:
                remote = posixpath.join(
                    ftpclient.norm(item.get("install_dir") or "/data/nexHEN/payloads"), name
                )
                try:
                    with ftpclient.PS5FTP(cfg) as client:
                        try:
                            entries = client.listdir(posixpath.dirname(remote))
                            existing = next((e for e in entries if not e["dir"] and e["name"] == name), None)
                        except ftpclient.FTPError:
                            existing = None
                        if existing is not None:
                            try:
                                stamp = time.strftime("%Y%m%d-%H%M%S")
                                backup = os.path.join(settings.BACKUP_DIR, "%s-%s" % (stamp, name))
                                bump = 1
                                while os.path.exists(backup):
                                    bump += 1
                                    backup = os.path.join(settings.BACKUP_DIR, "%s-%d-%s" % (stamp, bump, name))
                                client.download(remote, backup)
                                backup_path = backup
                                backup_asset = name
                                prev = next((row for row in store.list_installs(item["id"]) if row.get("asset") == name), None)
                                backup_tag = str((prev or {}).get("tag") or "").replace(" (put back)", "").strip()
                                steps.append("kept the old PS5 copy in data/backups/%s" % os.path.basename(backup))
                            except ftpclient.FTPError as exc:
                                raise ApiError(
                                    502,
                                    "Saved to your payload library, but the old PS5 copy could not be backed up, "
                                    "so the install to the PS5 stopped. %s" % exc,
                                )
                        client.upload(saved_path, remote, ensure_parent=True)
                except ftpclient.FTPError as exc:
                    raise ApiError(
                        502, "Saved to your payload library, but the install to the PS5 failed. %s" % exc
                    )
                steps.append("installed to %s on the PS5" % remote)
        if mode == "run":
            with open(saved_path, "rb") as f:
                data = f.read()
            payloads.send(cfg, data)
            steps.append("sent to the ELF loader on %s:%s" % (cfg["host"], cfg["elf_port"]))
        if not steps:
            steps.append("saved to your app downloads (data/apps)" if is_app else "saved to your payload library")
        message = "%s %s: %s." % (item["name"], release["tag"], "; ".join(steps))
        history.add(
            "store", item["name"], tag=release.get("tag"), mode=mode, size=size,
            sha256=sha256, message=message,
        )
        if not is_app and mode in ("ps5", "run"):
            try:
                store.record_install(item["id"], {
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "tag": release.get("tag") or "",
                    "asset": name,
                    "sha256": sha256,
                    "size": size,
                    "remote": posixpath.join(ftpclient.norm(item.get("install_dir") or "/data/nexHEN/payloads"), name),
                    "backup": os.path.basename(backup_path) if backup_path else "",
                    "backup_asset": backup_asset if backup_path else "",
                    "backup_tag": backup_tag if backup_path else "",
                    "mode": mode,
                })
            except OSError:
                pass
        out = {
            "ok": True, "message": message, "tag": release["tag"], "asset": name,
            "size": size, "sha256": sha256, "verified": verified,
            "kind": "app" if is_app else "elf",
            "backup": os.path.basename(backup_path) if backup_path else "",
        }
        if app_folder:
            out["app_folder"] = app_folder
        if is_app:
            out["latest_version"] = store.version_label(release["tag"])
            if app_info.get("installed_version"):
                out["installed_version"] = app_info["installed_version"]
            out["update_available"] = bool(
                app_info.get("installed_version_raw")
                and store.compare_versions(release["tag"], app_info["installed_version_raw"]) > 0
            )
        return out

    APP_STAGING_ROOT = "/data/ps5-aio-studio-staging"
    APP_BACKUP_ROOT = "/data/ps5-aio-studio-backup"
    APP_BACKUP_OLD_ROOT = "/data/prospero-studio-backup"
    APP_META_ROOT = "/user/appmeta"
    USER_APP_ROOT = "/user/app"
    APP_HOMEBREW_ROOTS = (
        "/data/homebrew",
        "/mnt/usb0/homebrew", "/mnt/usb1/homebrew",
        "/mnt/ext0/homebrew", "/mnt/ext1/homebrew",
    )

    @staticmethod
    def _ftp_reply_error(exc):
        """True for an FTP reply error (for example 550). False for a lost connection or timeout."""
        text = str(exc or "")
        return any(("PS5 FTP error: " + code) in text for code in ("450", "451", "452", "550", "552", "553"))

    def _ftp_purge_tree(self, client, remote_dir):
        """Remove a remote folder tree. Returns (failed_paths, aborted).

        A reply error on one file is tried again up to three times; a connection
        error stops the walk at once so the caller can reconnect and try a new round.
        """
        target = ftpclient.norm(remote_dir)
        try:
            entries = client.listdir(target)
        except ftpclient.FTPError as exc:
            if "PS5 FTP error: 550" in str(exc):
                return [], False
            return [target], True
        failed = []
        for entry in entries:
            if entry["dir"]:
                sub_failed, aborted = self._ftp_purge_tree(client, entry["path"])
                failed.extend(sub_failed)
                if aborted:
                    return failed, True
            else:
                ok = False
                for attempt in range(3):
                    try:
                        client.delete(entry["path"])
                        ok = True
                        break
                    except ftpclient.FTPError as exc:
                        if not self._ftp_reply_error(exc):
                            failed.append(entry["path"])
                            return failed, True
                        if attempt < 2:
                            time.sleep(0.1)
                if not ok:
                    failed.append(entry["path"])
        ok = False
        for attempt in range(3):
            try:
                client.delete(target, is_dir=True)
                ok = True
                break
            except ftpclient.FTPError as exc:
                if not self._ftp_reply_error(exc):
                    failed.append(target)
                    return failed, True
                if attempt < 2:
                    time.sleep(0.1)
        if not ok:
            failed.append(target)
        return failed, False

    def _ftp_remove_tree(self, client, remote_dir):
        """Remove a remote folder tree. Returns the paths that remain."""
        failed, _aborted = self._ftp_purge_tree(client, remote_dir)
        return failed

    def _ftp_remove_empty_dir(self, client, remote_dir):
        """Remove a folder only when it is empty (for example the staging root)."""
        try:
            client.delete(remote_dir, is_dir=True)
        except ftpclient.FTPError:
            pass

    def _ftp_remove_stage(self, client, stage_root):
        """Remove one staging folder, then the staging root when it becomes empty."""
        failed = self._ftp_remove_tree(client, stage_root)
        self._ftp_remove_empty_dir(client, self.APP_STAGING_ROOT)
        return failed

    def _remote_param_version(self, client, folder):
        """Return (contentVersion, titleName) from <folder>/sce_sys/param.json on the PS5."""
        try:
            text = client.read_text(posixpath.join(folder, "sce_sys", "param.json"), missing_ok=True)
        except ftpclient.FTPError:
            return "", ""
        if not text:
            return "", ""
        return store.read_param_version(text)

    def _ensure_app_not_running(self, cfg, app_id, item):
        """Refuse an app update while the app is open on the PS5 (checked when shsrv is on)."""
        try:
            procs = shell.list_processes(cfg)
        except shell.ShellError:
            return  # the shell server is off: skip this check
        needle = app_id.lower()
        name = str((item or {}).get("name") or "").lower()
        for row in procs:
            text = " ".join(str(row.get(key) or "") for key in ("app_id", "title_id", "cmd")).lower()
            if needle in text or (name and name in text):
                raise ApiError(
                    409,
                    "Close %s on the PS5 first, then press Update again. No file was changed."
                    % ((item or {}).get("name") or app_id),
                )

    def _upload_tree_report(self, client, local_dir, remote_dir, on_progress=None):
        """Upload a folder tree file by file and report progress.

        on_progress(files_done, files_total, bytes_done, bytes_total) runs at the start
        and during each file. Uses PS5FTP.upload(progress=...) so byte counts are real;
        fake clients without upload() fall back to upload_tree.
        """
        base = ftpclient.norm(remote_dir)
        client.makedirs(base)
        entries = []
        for current, dirs, files in os.walk(local_dir):
            dirs.sort()
            files.sort()
            for filename in files:
                full = os.path.join(current, filename)
                rel = os.path.relpath(full, local_dir).replace("\\", "/")
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = 0
                entries.append((full, rel, size))
        total = len(entries)
        total_bytes = sum(entry[2] for entry in entries)
        if not hasattr(client, "upload"):
            count = client.upload_tree(local_dir, remote_dir)
            if on_progress:
                on_progress(count, total or count, total_bytes, total_bytes)
            return count
        if on_progress:
            on_progress(0, total, 0, total_bytes)
        done = 0
        sent = 0
        for full, rel, size in entries:
            target = posixpath.join(base, rel)
            parent = posixpath.dirname(target)
            if parent and parent != base:
                client.makedirs(parent)
            holder = [0]

            def on_bytes(count, _holder=holder, _done=done, _sent=sent, _size=size):
                _holder[0] += int(count)
                if on_progress:
                    on_progress(_done, total, _sent + min(_size, _holder[0]), total_bytes)

            client.upload(full, target, progress=on_bytes)
            done += 1
            sent += size
            if on_progress:
                on_progress(done, total, total_bytes if done == total else sent, total_bytes)
        return done

    def install_app_zip(self, item, zip_path, cfg, release=None, progress=None):
        """Install a PS5 app ZIP over FTP. New installs copy to /data/homebrew/<app_id>.

        Updates are safe: the new files go to a staging folder outside /data/homebrew,
        are checked (file count, eboot.bin size and param.json version), then swap in
        with an atomic rename. The old folder moves to a backup folder and is put back
        when anything fails. progress(files_done, files_total, bytes_done, bytes_total)
        reports the upload of the ZIP files to the PS5.
        """
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        try:
            store.extract_zip(zip_path, work)
            found, found_name = store.find_app_folder(work, item.get("app_id"))
            app_id = str(item.get("app_id") or found_name or "").strip()
            if not app_id or not app_id[0].isalnum() or any(ch in app_id for ch in "/\\\x00"):
                raise ApiError(400, "The catalog item has no valid app id.")
            base = ftpclient.norm(item.get("install_dir") or "/data/homebrew")
            remote = posixpath.join(base, app_id)
            param_required = bool(item.get("param_version"))
            local_param = ""
            if param_required:
                expected = store.tag_content_version((release or {}).get("tag"))
                try:
                    with open(os.path.join(found, "sce_sys", "param.json"), "r", encoding="utf-8") as f:
                        local_param, _title = store.read_param_version(f.read())
                except OSError:
                    local_param = ""
                if not expected or local_param != expected:
                    raise ApiError(
                        400,
                        "The release file does not match release %s (expected contentVersion %s, "
                        "got %s). Nothing was installed." % (
                            (release or {}).get("tag") or "?", expected or "?", local_param or "none"
                        ),
                    )
            local_count = sum(len(files) for _root, _dirs, files in os.walk(found))
            local_eboot = os.path.getsize(os.path.join(found, "eboot.bin"))

            def report(done, total, sent, total_bytes):
                if not progress:
                    return
                try:
                    progress(done, total, sent, total_bytes)
                except Exception:
                    pass
            removed_backup = False
            left_backup = []
            refreshed_meta = 0
            extra_copy = ""
            try:
                with ftpclient.PS5FTP(cfg) as client:
                    try:
                        existing = any(e["dir"] and e["name"] == app_id for e in client.listdir(base))
                    except ftpclient.FTPError:
                        existing = False
                    if not existing:
                        count = self._upload_tree_report(client, found, remote, report)
                        installed_raw, _title = self._remote_param_version(client, remote)
                        steps = [
                            "installed to %s on the PS5 (%d files)" % (remote, count),
                            "start %s from the PS5 home screen with ShadowMountPlus on" % item["name"],
                        ]
                        return app_id, steps, {
                            "installed_version_raw": installed_raw,
                            "installed_version": store.version_label(installed_raw) if installed_raw else "",
                            "updated": False,
                        }

                    self._ensure_app_not_running(cfg, app_id, item)
                    old_raw, _title = self._remote_param_version(client, remote)
                    old_label = store.version_label(old_raw) if old_raw else ""
                    token = uuid.uuid4().hex[:12]
                    stage_root = posixpath.join(self.APP_STAGING_ROOT, token)
                    staged = posixpath.join(stage_root, app_id)
                    try:
                        count = self._upload_tree_report(client, found, staged, report)
                    except ftpclient.FTPError as exc:
                        self._ftp_remove_stage(client, stage_root)
                        raise ApiError(
                            502, "Upload to the PS5 failed before any change was made: %s" % exc
                        ) from exc
                    staged_files = {e["name"]: e for e in client.listdir(staged) if not e["dir"]}
                    staged_eboot = int((staged_files.get("eboot.bin") or {}).get("size") or 0)
                    staged_raw = ""
                    if param_required:
                        staged_raw, _title = self._remote_param_version(client, staged)
                    if count != local_count or staged_eboot != local_eboot or (
                        param_required and staged_raw != local_param
                    ):
                        detail = "%d of %d files, eboot.bin %d of %d bytes" % (
                            count, local_count, staged_eboot, local_eboot
                        )
                        if param_required:
                            detail += ", version %s of %s" % (staged_raw or "none", local_param or "none")
                        if sys.stderr is not None:
                            sys.stderr.write("[store] app upload check failed: %s\n" % detail)
                        self._ftp_remove_stage(client, stage_root)
                        raise ApiError(
                            502,
                            "The upload did not match the download (%s). "
                            "No file was changed on the PS5." % detail,
                        )

                    # Swap: old folder -> backup, staged folder -> app folder. Rename is atomic.
                    backup = posixpath.join(self.APP_BACKUP_ROOT, app_id)
                    client.makedirs(self.APP_BACKUP_ROOT)
                    if any(e["name"] == app_id for e in client.listdir(self.APP_BACKUP_ROOT)):
                        self._ftp_remove_tree(client, backup)
                    client.rename(remote, backup)
                    try:
                        client.rename(staged, remote)
                    except ftpclient.FTPError as exc:
                        try:
                            client.rename(backup, remote)
                        except ftpclient.FTPError:
                            raise ApiError(
                                502,
                                "The new files could not be moved into place. The old folder is kept at %s. %s"
                                % (backup, exc),
                            ) from exc
                        self._ftp_remove_stage(client, stage_root)
                        raise ApiError(
                            502, "The new files could not be moved into place. The old version was put back. %s" % exc
                        ) from exc
                    self._ftp_remove_stage(client, stage_root)

                    new_raw, _title = self._remote_param_version(client, remote)
                    if param_required and new_raw != local_param:
                        failed = posixpath.join(self.APP_STAGING_ROOT, token + "-failed")
                        try:
                            client.rename(remote, failed)
                            client.rename(backup, remote)
                            self._ftp_remove_stage(client, failed)
                        except ftpclient.FTPError:
                            pass
                        raise ApiError(
                            502,
                            "The files on the PS5 did not match the download after the swap. "
                            "The old version was put back.",
                        )
                    refreshed_meta = self._refresh_registered_metadata(client, app_id, remote)
                    if item.get("image_pattern"):
                        try:
                            pattern = re.compile(str(item.get("image_pattern")), re.IGNORECASE)
                            extra_copy = next((
                                e["path"] for e in client.listdir(base)
                                if not e["dir"] and pattern.search(e["name"])
                            ), "")
                        except (ftpclient.FTPError, re.error):
                            extra_copy = ""
                    if not cfg.get("keep_app_backup", True):
                        left_backup = self._ftp_remove_tree(client, backup)
                        removed_backup = not left_backup
            except ftpclient.FTPError as exc:
                raise ApiError(
                    502, "Saved to your app downloads, but the install to the PS5 failed. %s" % exc
                ) from exc
            new_label = store.version_label(new_raw) if new_raw else store.version_label(release["tag"] if release else "")
            steps = [
                "updated %s from %s to %s on the PS5 (%d files)" % (
                    remote, old_label or "the old version", new_label, count
                ),
                ("removed the old version copy after the update (Keep old app backup on the PS5 is off)"
                 if removed_backup else
                 ("could not remove the old version copy at %s. Delete it from Settings > App backups on the PS5." % backup
                  if left_backup else "kept the old version at %s for rollback" % backup)),
            ]
            if refreshed_meta:
                steps.append(
                    "refreshed the PS5 app metadata copies (%d files) so the console app info shows %s"
                    % (refreshed_meta, new_label)
                )
            if extra_copy:
                steps.append(
                    "warning: another copy of this app exists at %s. The PS5 may start that copy. "
                    "Remove one copy so only the new version is used." % extra_copy
                )
            steps.append(
                "close and open %s again on the PS5 (restart the PS5 if it still shows the old version)" % item["name"]
            )
            return app_id, steps, {
                "installed_version_raw": new_raw,
                "installed_version": store.version_label(new_raw) if new_raw else new_label,
                "updated": True,
            }
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _refresh_registered_metadata(self, client, app_id, remote):
        """Sync the console's registered app metadata with a replaced app folder.

        ShadowMountPlus copies sce_sys to /user/appmeta/<title_id> and
        /user/app/<title_id>/sce_sys when it first registers a folder app, and it
        does not refresh those copies when the folder content changes. This does
        the same safe refresh as ps5upload: only files that already exist in those
        folders are replaced, and only param.json/param.sfo and image/audio files
        are copied. Returns the number of files written.
        """
        meta_dir = posixpath.join(self.APP_META_ROOT, app_id)
        app_dir = posixpath.join(self.USER_APP_ROOT, app_id)
        app_sce_sys = posixpath.join(app_dir, "sce_sys")
        src_sce_sys = posixpath.join(remote, "sce_sys")

        def files_in(folder):
            try:
                return {e["name"].lower(): e for e in client.listdir(folder) if not e["dir"]}
            except ftpclient.FTPError:
                return None

        meta_files = files_in(meta_dir)
        app_files = files_in(app_dir)
        app_sce_files = files_in(app_sce_sys)
        src_files = files_in(src_sce_sys)
        if not meta_files or not app_files or not app_sce_files or not src_files:
            return 0
        allowed_ext = (".png", ".dds", ".at9")
        targets = []
        for low, entry in src_files.items():
            if low in ("param.json", "param.sfo") or low.endswith(allowed_ext):
                if low in meta_files:
                    targets.append((entry["name"], meta_files[low]["path"]))
                if low in app_sce_files:
                    targets.append((entry["name"], app_sce_files[low]["path"]))
        if "icon0.png" in src_files and "icon0.png" in app_files:
            targets.append((src_files["icon0.png"]["name"], app_files["icon0.png"]["path"]))
        written = 0
        for name, target in targets:
            entry = src_files.get(name.lower())
            if entry is None or int(entry.get("size") or 0) > 8 * 1024 * 1024:
                continue
            try:
                data = client.download_bytes(entry["path"], limit=8 * 1024 * 1024)
                client.write_bytes(target, data, atomic=True)
                written += 1
            except ftpclient.FTPError:
                continue
        return written

    def _ftp_tree_stats(self, client, remote_dir):
        """Return (file count, total bytes) for a folder tree on the PS5."""
        files = 0
        size = 0
        stack = [remote_dir]
        while stack:
            path = stack.pop()
            try:
                entries = client.listdir(path)
            except ftpclient.FTPError:
                continue
            for entry in entries:
                if entry["dir"]:
                    stack.append(entry["path"])
                else:
                    files += 1
                    size += int(entry.get("size") or 0)
        return files, size

    def _store_backups(self, client):
        """List the old app folders kept on the PS5 for rollback (new and old folder names)."""
        backups = []
        total = 0
        seen = set()
        for root in (self.APP_BACKUP_ROOT, self.APP_BACKUP_OLD_ROOT):
            try:
                entries = client.listdir(root)
            except ftpclient.FTPError:
                entries = []
            for entry in entries:
                if not entry["dir"] or entry["name"] in seen:
                    continue
                seen.add(entry["name"])
                files, size = self._ftp_tree_stats(client, entry["path"])
                raw, title = self._remote_param_version(client, entry["path"])
                backups.append({
                    "name": entry["name"],
                    "path": entry["path"],
                    "files": files,
                    "size": size,
                    "version": store.version_label(raw) if raw else "",
                    "version_raw": raw,
                    "title": title or entry["name"],
                })
                total += size
        backups.sort(key=lambda item: item["name"].lower())
        return {"root": self.APP_BACKUP_ROOT, "backups": backups, "total_size": total}

    def api_store_backups(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        with ftpclient.PS5FTP(cfg) as client:
            data = self._store_backups(client)
        out = {"ok": True}
        out.update(data)
        return self.send_json(200, out)

    def api_store_backups_delete(self):
        if not _backup_delete_lock.acquire(blocking=False):
            raise ApiError(409, "A backup delete is already running on the PS5. Wait for it to finish.")
        try:
            return self._delete_store_backups()
        finally:
            _backup_delete_lock.release()

    def _delete_store_backups(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        body = self.read_json()
        delete_all = bool(body.get("all"))
        name = str(body.get("name") or "").strip()
        if not delete_all and (
            not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name
        ):
            raise ApiError(400, "Pick a backup to delete.")
        with ftpclient.PS5FTP(cfg) as client:
            found = self._store_backups(client)
            if delete_all:
                targets = found["backups"]
            else:
                targets = [item for item in found["backups"] if item["name"] == name]
                if not targets:
                    raise ApiError(404, "That backup was not found on the PS5.")
            target_names = {item["name"] for item in targets}
            freed = sum(item["size"] for item in targets)
            for item in targets:
                self._ftp_remove_tree(client, item["path"])
            remaining = self._store_backups(client)
        # A dropped or timed-out FTP connection can stop a round early; try again on a new one.
        for _ in range(2):
            if not any(item["name"] in target_names for item in remaining["backups"]):
                break
            with ftpclient.PS5FTP(cfg) as client:
                for item in remaining["backups"]:
                    if item["name"] in target_names:
                        self._ftp_remove_tree(client, item["path"])
                remaining = self._store_backups(client)
        if not remaining["backups"]:
            try:
                with ftpclient.PS5FTP(cfg) as client:
                    self._ftp_remove_tree(client, self.APP_BACKUP_ROOT)
                    self._ftp_remove_tree(client, self.APP_BACKUP_OLD_ROOT)
            except ftpclient.FTPError:
                pass
        left = [item for item in remaining["backups"] if item["name"] in target_names]
        if left:
            files = sum(item["files"] for item in left)
            raise ApiError(
                502,
                "The backup was only partly deleted: %d files still remain on the PS5. Press Delete again to remove them." % files,
            )
        out = {"ok": True, "deleted": len(targets), "freed": freed}
        out.update(remaining)
        return self.send_json(200, out)

    def collect_installed(self, cfg):
        """Compare the store's latest release with the files on the PS5. Returns {item id: entry}."""
        items = store.load_catalog()
        out = {}
        listings = {}
        entries_cache = {}
        params = {}
        started = time.monotonic()
        with ftpclient.PS5FTP(cfg) as client:
            def entries_of(path):
                if path not in entries_cache:
                    try:
                        entries_cache[path] = client.listdir(path)
                    except ftpclient.FTPError:
                        entries_cache[path] = []
                return entries_cache[path]

            def list_files(path):
                if path not in listings:
                    listings[path] = {e["name"]: e for e in entries_of(path) if not e["dir"]}
                return listings[path]

            def param_for(folder):
                if folder not in params:
                    raw, title = self._remote_param_version(client, folder)
                    params[folder] = (raw, title)
                return params[folder]

            for item in items:
                if not item.get("direct") and time.monotonic() - started > 30.0:
                    out[item["id"]] = {"error": "GitHub did not answer in time. Press Check installed again later."}
                    continue
                try:
                    release = store.latest_release_light(item)
                except store.StoreError as exc:
                    out[item["id"]] = {"error": str(exc)}
                    continue
                is_app = store.is_app(item)
                base = ftpclient.norm(
                    item.get("install_dir") or ("/data/homebrew" if is_app else "/data/nexHEN/payloads")
                )
                app_id = str(item.get("app_id") or "").strip()
                folder = posixpath.join(base, app_id) if is_app else base
                if is_app:
                    # One cached listing of the homebrew root: no FTP call for apps that are not there.
                    present = bool(app_id) and any(
                        e["dir"] and e["name"] == app_id for e in entries_of(base)
                    )
                    here = list_files(folder).get("eboot.bin") if present else None
                elif release.get("name"):
                    here = list_files(folder).get(release["name"])
                else:
                    # Release feed only (no file name yet): match the item file pattern.
                    here = None
                    try:
                        item_pattern = re.compile(item.get("asset") or r"\.(elf|bin)$", re.IGNORECASE)
                    except re.error:
                        item_pattern = None
                    if item_pattern is not None:
                        here = next(
                            (e for e in list_files(folder).values() if item_pattern.search(e["name"])),
                            None,
                        )
                entry = {
                    "kind": "app" if is_app else "elf", "tag": release["tag"],
                    "name": release["name"] or ("" if is_app else (here["name"] if here else "")),
                    "size": release["size"], "installed": here is not None, "update": False,
                }
                if here is not None:
                    remote_size = int(here.get("size") or 0)
                    entry["size_on_ps5"] = remote_size
                    if not is_app:
                        entry["update"] = bool(remote_size and release["size"] and remote_size != release["size"])
                if is_app:
                    entry["latest_version"] = store.version_label(release["tag"])
                    app_id = str(item.get("app_id") or "").strip()
                    pattern_text = str(item.get("image_pattern") or "")
                    try:
                        pattern = re.compile(pattern_text, re.IGNORECASE) if pattern_text else None
                    except re.error:
                        pattern = None
                    copies = []
                    if here is not None:
                        copies.append({"type": "folder", "path": folder})
                        if item.get("param_version"):
                            raw_version, _title = param_for(folder)
                            if raw_version:
                                entry["installed_version_raw"] = raw_version
                                entry["installed_version"] = store.version_label(raw_version)
                                entry["update"] = store.compare_versions(release["tag"], raw_version) > 0
                        elif item.get("remote"):
                            raw_version, _title = param_for(folder)
                            if raw_version:
                                entry["installed_version_raw"] = raw_version
                                entry["installed_version"] = store.version_label(raw_version)
                                entry["update"] = store.loose_compare(release["tag"], raw_version) > 0
                    base_image = None
                    if pattern is not None:
                        base_image = next(
                            (e for e in list_files(base).values() if pattern.search(e["name"])), None
                        )
                        if base_image is not None:
                            copies.append({"type": "image", "path": base_image["path"]})
                    seen = {c["path"] for c in copies}
                    for root in self.APP_HOMEBREW_ROOTS:
                        if root == base:
                            continue
                        other = entries_of(root)
                        if not other:
                            continue
                        if app_id and any(e["dir"] and e["name"] == app_id for e in other):
                            path = posixpath.join(root, app_id)
                            if path not in seen:
                                copies.append({"type": "folder", "path": path})
                                seen.add(path)
                        if pattern is not None:
                            for e in other:
                                if not e["dir"] and e["path"] not in seen and pattern.search(e["name"]):
                                    copies.append({"type": "image", "path": e["path"]})
                                    seen.add(e["path"])
                    if copies:
                        entry["copies"] = copies
                    if len(copies) > 1:
                        labels = [
                            ("folder " if c["type"] == "folder" else "image ") + c["path"]
                            for c in copies
                        ]
                        entry["warning"] = (
                            "Two copies found: %s. Remove one copy so the PS5 starts the version you expect."
                            % " and ".join(labels)
                        )
                    if here is None and base_image is not None:
                        entry["installed"] = True
                        entry["install_type"] = "image"
                        entry["image"] = base_image["name"]
                        entry["size_on_ps5"] = int(base_image.get("size") or 0)
                        entry["update"] = None
                        entry["note"] = (
                            "Installed from %s. The version is inside the image file. Update it in "
                            "%s on the PS5, or install the folder version here." % (base_image["name"], item["name"])
                        )
                out[item["id"]] = entry
        return out

    def api_store_installed(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        return self.send_json(200, {"ok": True, "items": self.collect_installed(cfg)})

    def collect_updates(self, cfg):
        """Installed PS5 apps and payloads with a newer release, and PC library files that differ."""
        installed = self.collect_installed(cfg)
        catalog = {item["id"]: item for item in store.load_catalog()}
        items = []
        for item_id, entry in installed.items():
            item = catalog.get(item_id)
            if item is None or entry.get("error") or entry.get("update") is not True:
                continue
            latest = entry.get("latest_version") or store.version_label(entry.get("tag") or "")
            items.append({
                "key": "ps5:" + item_id, "scope": "ps5", "id": item_id, "name": item["name"],
                "kind": "app" if store.is_app(item) else "payload",
                "current": entry.get("installed_version") or "older size",
                "latest": latest or entry.get("tag") or "newer", "tag": entry.get("tag") or "",
            })
        local = {f["name"]: f for f in lib_files()}
        started = time.monotonic()
        for item in catalog.values():
            if store.is_app(item):
                continue
            if time.monotonic() - started > 20.0:
                break
            try:
                release = store.latest_release_light(item)
            except store.StoreError:
                continue
            if not release.get("name"):
                continue
            have = local.get(release["name"])
            if have is None or not release.get("size") or int(have["size"]) == int(release["size"]):
                continue
            items.append({
                "key": "pc:" + item["id"], "scope": "pc", "id": item["id"], "name": item["name"],
                "kind": "payload", "current": "PC library (%s)" % format_size(have["size"]),
                "latest": store.version_label(release["tag"]) or release["tag"], "tag": release["tag"],
            })
        items.sort(key=lambda row: (row["scope"] != "ps5", row["name"].lower()))
        return items

    def api_updates(self, query):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        if query.get("refresh", ["0"])[0] == "1":
            for item in store.load_catalog():
                if item.get("direct"):
                    continue
                try:
                    store.feed_latest(item, refresh=True)
                except store.StoreError:
                    pass
        items = self.collect_updates(cfg)
        return self.send_json(200, {"ok": True, "items": items, "count": len(items), "time": time.time()})

    def api_updates_apply(self):
        body = self.read_json()
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        items = self.collect_updates(cfg)
        wanted = body.get("keys")
        if isinstance(wanted, list) and wanted:
            wanted_set = {str(key) for key in wanted}
            items = [item for item in items if item["key"] in wanted_set]
        if not items:
            return self.send_json(200, {
                "ok": True, "updated": 0, "failed": 0, "results": [], "message": "Nothing to update.",
            })
        rows = [
            {"key": item["key"], "name": item.get("name") or item["id"], "state": "waiting", "message": ""}
            for item in items
        ]
        with _update_lock:
            _update_job.update({
                "state": "running", "active": True, "item": "", "itemId": "",
                "done": 0, "total": 0, "bytes": 0, "totalBytes": 0,
                "message": "Starting the update...", "error": "", "ok": None,
                "started": time.time(), "finished": 0.0, "updated": 0, "failed": 0, "items": rows,
            })
        results = []
        try:
            for index, item in enumerate(items):
                name = item.get("name") or item["id"]
                _update_row(index, state="running")
                _update_set(
                    item=name, itemId=item["id"], done=0, total=0, bytes=0, totalBytes=0,
                    message="Updating %s..." % name,
                )

                def on_progress(done, total, sent, total_bytes, _name=name):
                    _update_set(
                        done=int(done), total=int(total), bytes=int(sent), totalBytes=int(total_bytes),
                        message="Uploading %s: %d of %d files..." % (_name, int(done), int(total)),
                    )

                try:
                    result = self.store_install(
                        item["id"], "ps5" if item["scope"] == "ps5" else "library",
                        progress=on_progress,
                    )
                    row_message = result.get("message") or "Updated."
                    results.append({"key": item["key"], "ok": True, "message": row_message})
                    _update_row(index, state="done", message=row_message)
                except Exception as exc:
                    row_message = str(exc)
                    results.append({"key": item["key"], "ok": False, "message": row_message})
                    _update_row(index, state="error", message=row_message)
                _update_set(
                    updated=sum(1 for row in results if row["ok"]),
                    failed=sum(1 for row in results if not row["ok"]),
                )
        except Exception as exc:
            _update_set(
                state="error", ok=False, error=str(exc), item="", itemId="",
                message="The update stopped: %s" % exc, finished=time.time(),
            )
            raise
        done = sum(1 for row in results if row["ok"])
        failed = len(results) - done
        message = "Updated %d of %d item%s." % (done, len(results), "" if len(results) == 1 else "s")
        if failed:
            message += " %d failed: %s" % (failed, next(row["message"] for row in results if not row["ok"]))
        _update_set(
            state="done" if failed == 0 else "error", ok=(failed == 0),
            error="" if failed == 0 else message, finished=time.time(),
            message=message, updated=done, failed=failed, item="", itemId="",
        )
        return self.send_json(200, {
            "ok": True, "updated": done, "failed": failed, "results": results, "message": message,
        })

    def api_updates_apply_job(self):
        """Progress of the store update started by POST /api/updates/apply (poll this)."""
        return self.send_json(200, {"ok": True, "job": update_job_status()})

    # -- payload repositories and network app install ------------------------

    def api_payload_repos(self):
        return self.send_json(200, {"ok": True, "items": store.load_payload_repos()})

    def api_payload_repo_releases(self, query):
        repo = str(query.get("repo", [""])[0] or "").strip()
        if not repo:
            raise ApiError(400, "Pick a repository first.")
        refresh = query.get("refresh", ["0"])[0] == "1"
        releases = store.repo_releases(repo, refresh=refresh)
        return self.send_json(200, {"ok": True, "repo": store.normalize_repo(repo), "releases": releases})

    def api_payload_repo_add(self):
        body = self.read_json()
        item = store.save_custom_repo(body)
        return self.send_json(200, {
            "ok": True, "item": item, "items": store.load_payload_repos(),
            "message": "Added %s to the payload repositories." % item["name"],
        })

    def api_payload_repo_delete(self):
        body = self.read_json()
        store.delete_custom_repo(str(body.get("repo") or ""))
        return self.send_json(200, {
            "ok": True, "items": store.load_payload_repos(), "message": "Repository removed from the list.",
        })

    def api_payload_repo_install(self):
        body = self.read_json()
        repo = str(body.get("repo") or "").strip()
        tag = str(body.get("tag") or "").strip()
        asset_name = str(body.get("asset") or "").strip()
        release = store.find_repo_asset(repo, tag, asset_name)
        name = safe_name(release["name"])
        if not name.lower().endswith((".elf", ".bin")):
            raise ApiError(400, "Pick an .elf or .bin payload file.")
        settings.ensure_dirs()
        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".part")
        dest = os.path.join(settings.LIB_DIR, name)
        had_old = os.path.isfile(dest)
        try:
            store.download_asset(release, tmp)
            if had_old:
                os.makedirs(settings.BACKUP_DIR, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                backup = os.path.join(settings.BACKUP_DIR, "%s-%s" % (stamp, name))
                try:
                    shutil.copy2(dest, backup)
                except OSError:
                    pass
            shutil.move(tmp, dest)
        finally:
            self.remove_quietly(tmp)
        size = os.path.getsize(dest)
        sha256 = str(release.get("sha256") or "")
        message = "%s %s (%s) downloaded to your payload library%s." % (
            name, release["tag"], format_size(size), "; old copy kept in data/backups" if had_old else ""
        )
        history.add("repo", name, tag=release["tag"], size=size, sha256=sha256, message=message)
        return self.send_json(200, {
            "ok": True, "name": name, "size": size, "tag": release["tag"],
            "sha256": sha256, "message": message,
        })

    def api_store_network_app(self):
        body = self.read_json()
        source = str(body.get("source") or "").strip()
        if not source:
            raise ApiError(400, "Enter an http(s) link or a .zip path on a network share.")
        is_url = source.lower().startswith(("http://", "https://"))
        if is_url:
            name = urllib.parse.unquote(posixpath.basename(urllib.parse.urlsplit(source).path) or "")
        else:
            name = source.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if not name.lower().endswith(".zip"):
            raise ApiError(400, "Pick a PS5 app .zip file.")
        name = safe_name(name)
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        settings.ensure_dirs()
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        zip_path = os.path.join(work, name)
        try:
            if is_url:
                req = urllib.request.Request(source, headers={"User-Agent": "PS5AIOStudio/" + __version__})
                try:
                    with urllib.request.urlopen(req, timeout=30) as res, open(zip_path, "wb") as out:
                        while True:
                            chunk = res.read(256 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                except (urllib.error.URLError, OSError, ValueError) as exc:
                    raise ApiError(400, "Cannot download the app ZIP: %s" % exc)
            else:
                if not os.path.isfile(source):
                    raise ApiError(400, "Cannot open %s on this PC. Check the path and that the share is connected." % source)
                shutil.copyfile(source, zip_path)
            size = os.path.getsize(zip_path)
            if size <= 0:
                raise ApiError(400, "The app ZIP is empty.")
            item = {"name": os.path.splitext(name)[0], "app_id": "", "install_dir": "/data/homebrew"}
            app_folder, steps, info = self.install_app_zip(item, zip_path, cfg)
            message = "%s: %s." % (name, "; ".join(steps))
            history.add("store", name, mode="ps5", size=size, message=message)
            return self.send_json(200, {
                "ok": True, "message": message, "app_folder": app_folder,
                "updated": bool(info.get("updated")), "size": size,
            })
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def api_store_latest(self, query):
        """Newest release of every Store item from saved results, release feeds and the catalog."""
        refresh = query.get("refresh", ["0"])[0] == "1"
        items = store.load_catalog()
        results = {}

        def work(item):
            try:
                release = store.latest_release_light(item, refresh=refresh)
            except store.StoreError as exc:
                return item["id"], {"error": str(exc)}
            return item["id"], {
                "tag": release["tag"], "name": release["name"], "size": release["size"],
                "prerelease": bool(release.get("prerelease")), "published": release.get("published") or "",
                "feed": bool(release.get("feed")), "saved": bool(release.get("saved")),
                "stale": bool(release.get("stale")), "sha256": str(release.get("sha256") or ""),
            }

        workers = min(8, max(1, len(items))) if items else 1
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for item_id, entry in pool.map(work, items):
                results[item_id] = entry
        checked = sum(1 for entry in results.values() if "error" not in entry)
        return self.send_json(200, {
            "ok": True, "items": results, "time": time.time(),
            "checked": checked, "failed": len(results) - checked,
        })

    def api_store_releases(self, query):
        """Every release file of one Store item, newest first, so an older version can be picked."""
        item_id = str(query.get("id", [""])[0] or "")
        refresh = query.get("refresh", ["0"])[0] == "1"
        item = store.get_item(item_id)
        releases = store.list_releases(item, refresh=refresh)
        want_beta = bool(settings.load().get("store_betas"))
        latest_tag = store.pick_latest_tag(releases, want_beta)
        out = []
        for entry in releases:
            out.append({
                "tag": entry["tag"], "name": entry["name"], "size": entry["size"],
                "prerelease": bool(entry.get("prerelease")), "published": entry.get("published") or "",
                "sha256": entry.get("sha256") or "", "notes": entry.get("notes") or "",
                "latest": entry["tag"] == latest_tag,
            })
        return self.send_json(200, {
            "ok": True, "id": item["id"], "latest": latest_tag, "betas": want_beta, "releases": out,
        })

    # -- companion services, ShadowMountPlus, nanoDNS, profiles --------------

    def api_catalog_remote(self, query):
        """Refresh the online Store or Guides catalog from GitHub, or report its cache."""
        kind = str(query.get("kind", ["store"])[0] or "").strip().lower()
        if kind not in ("store", "guides"):
            raise ApiError(400, "Pick Store or Guides for the online catalog.")
        refresh = str(query.get("refresh", ["0"])[0] or "").lower() in ("1", "true", "yes")
        if not refresh:
            return self.send_json(200, {"ok": True, **remotecatalog.status(kind)})
        result = remotecatalog.refresh(kind)
        shown = len(store.load_catalog() if kind == "store" else store.load_resources())
        result["shown"] = shown
        result["message"] = "%s %d item(s) shown in the %s now." % (
            result["message"], shown, "Store" if kind == "store" else "Guides"
        )
        return self.send_json(200, {"ok": True, **result})
