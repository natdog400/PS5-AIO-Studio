"""File, archive, preview and payload-file API handlers (moved out of app.py)."""

import json
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
import urllib.parse

from ps5link import (
    ftpclient, hens, hexview, history, klog, media, mediapreview, payloadmeta, payloads, settings, shell, store,
)

from ps5link.webutil import (
    UPLOAD_ID_RE, ARCHIVE_EXTS, UPLOAD_CHUNK_MAX, IMAGE_PREVIEW_TYPES, TEXT_PREVIEW_EXTS, ApiError, safe_name, format_size,
)


class FilesMixin:
    def api_media_backup_start(self):
        body = self.read_json()
        kind = str(body.get("kind") or "all").strip().lower() or "all"
        cfg = settings.load()
        if not str(cfg.get("host") or "").strip():
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        try:
            job = media.start_backup(cfg, kind)
        except media.MediaError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {"ok": True, "job": job})

    def api_media_backup_job(self):
        return self.send_json(200, {"ok": True, "job": media.backup_job_status()})

    def api_media_backup_cancel(self):
        stopped = media.cancel_backup()
        return self.send_json(200, {
            "ok": True, "job": media.backup_job_status(),
            "message": "Stopping the capture backup..." if stopped else "No capture backup is running.",
        })

    def api_file_list(self, path):
        with ftpclient.PS5FTP(settings.load()) as client:
            entries = client.listdir(path)
        return self.send_json(200, {"path": ftpclient.norm(path), "entries": entries})

    def api_file_download(self, path):
        if not path:
            raise ApiError(400, "Path is missing.")
        settings.ensure_dirs()
        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".bin")
        try:
            with ftpclient.PS5FTP(settings.load()) as client:
                client.download(path, tmp)
            name = safe_name(posixpath.basename(ftpclient.norm(path)))
            self.send_file(tmp, download_name=name, ctype="application/octet-stream")
        finally:
            self.remove_quietly(tmp)

    def api_file_upload(self, remote_path):
        if not remote_path:
            raise ApiError(400, "Path is missing.")
        settings.ensure_dirs()
        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".part")
        try:
            size = self.read_raw(tmp)
            with ftpclient.PS5FTP(settings.load()) as client:
                client.upload(tmp, remote_path, ensure_parent=True)
            return self.send_json(200, {"ok": True, "path": ftpclient.norm(remote_path), "size": size})
        finally:
            self.remove_quietly(tmp)

    # -- resumable uploads, archives and bulk file actions -------------------

    def _upload_paths(self, upload_id):
        if not UPLOAD_ID_RE.match(upload_id or ""):
            raise ApiError(400, "The upload id is not valid.")
        base = os.path.join(settings.TMP_DIR, "uploads")
        os.makedirs(base, exist_ok=True)
        return base, os.path.join(base, upload_id + ".part"), os.path.join(base, upload_id + ".json")

    def _upload_meta(self, meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def _save_upload_meta(self, meta_path, data):
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def _extract_archive(self, local_path, dest_dir, name_hint=""):
        low = str(name_hint or local_path or "").lower()
        if low.endswith(".zip"):
            store.extract_zip(local_path, dest_dir)
            return
        if not low.endswith((".7z", ".rar")):
            raise ApiError(400, "Unpack works for .zip, .7z and .rar files.")
        tool = shutil.which("7z") or shutil.which("7za") or shutil.which("7zz")
        args = None
        if tool:
            args = [tool, "x", "-y", "-o" + dest_dir, local_path]
        elif low.endswith(".rar"):
            unrar = shutil.which("unrar") or shutil.which("unar")
            if unrar:
                if os.path.basename(unrar).lower() == "unrar":
                    args = [unrar, "x", "-o+", "-y", local_path, dest_dir + os.sep]
                else:
                    args = [unrar, "-o", dest_dir, local_path]
        if not args:
            raise ApiError(
                400,
                "Unpacking .7z or .rar needs 7-Zip (the 7z command) on this PC. Install 7-Zip, or use a .zip file.",
            )
        try:
            proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ApiError(400, "Cannot unpack the archive with 7-Zip: %s" % exc)
        if proc.returncode != 0:
            detail = (proc.stdout or b"").decode("utf-8", "replace").strip()[:200]
            raise ApiError(400, "7-Zip could not unpack the archive. %s" % detail)
        files = 0
        total = 0
        for current, dirs, names in os.walk(dest_dir):
            for name in dirs + names:
                if os.path.islink(os.path.join(current, name)):
                    raise ApiError(400, "The archive contains a link. It was not unpacked.")
            for name in names:
                files += 1
                total += os.path.getsize(os.path.join(current, name))
                if files > ftpclient.MAX_TREE_FILES or total > 1024 * 1024 * 1024 * 1024:
                    raise ApiError(400, "The archive is larger than 2,000,000 files or 1 TB unpacked. Use a smaller archive.")

    def _unpack_and_upload(self, cfg, archive_path, target, name_hint=""):
        remote = ftpclient.norm(target)
        dest_dir = posixpath.dirname(remote) or "/"
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        try:
            self._extract_archive(archive_path, work, name_hint)
            entries = sorted(os.listdir(work))
            for name in entries:
                if os.path.islink(os.path.join(work, name)):
                    raise ApiError(400, "The archive contains a link. It was not unpacked.")
            if len(entries) == 1 and os.path.isdir(os.path.join(work, entries[0])):
                src = os.path.join(work, entries[0])
                remote_dest = posixpath.join(dest_dir, entries[0])
            else:
                stem = os.path.splitext(posixpath.basename(remote))[0]
                if not stem:
                    raise ApiError(400, "Give the archive a name with letters or numbers.")
                src = work
                remote_dest = posixpath.join(dest_dir, stem)
            with ftpclient.PS5FTP(cfg) as client:
                count = client.upload_tree(src, remote_dest)
            return {"path": remote_dest, "files": count, "unpacked": True}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _finish_upload(self, upload_id):
        _base, part, meta_path = self._upload_paths(upload_id)
        meta = self._upload_meta(meta_path)
        if meta is None or not os.path.exists(part):
            raise ApiError(404, "That upload is not on this PC now. Upload the file again.")
        target = str(meta.get("path") or "")
        total = int(meta.get("total") or 0)
        if not target:
            raise ApiError(400, "The upload has no destination path.")
        if total and os.path.getsize(part) != total:
            raise ApiError(400, "The file upload is not complete yet.")
        cfg = settings.load()
        if meta.get("unpack"):
            result = self._unpack_and_upload(cfg, part, target, str(meta.get("name") or target))
        else:
            with ftpclient.PS5FTP(cfg) as client:
                mode = client.upload_resume(part, target, ensure_parent=True)
            result = {"path": ftpclient.norm(target), "size": total, "mode": mode}
        # Keep the .part and .json files when the PS5 step fails, so Retry can finish.
        self.remove_quietly(part)
        self.remove_quietly(meta_path)
        return result

    def api_upload_status(self, query):
        upload_id = str(query.get("id", [""])[0] or "").strip().lower()
        _base, part, meta_path = self._upload_paths(upload_id)
        meta = self._upload_meta(meta_path)
        size = os.path.getsize(part) if os.path.exists(part) else 0
        if meta is None:
            return self.send_json(200, {"ok": True, "exists": os.path.exists(part), "offset": size, "complete": False, "meta": {}})
        total = int(meta.get("total") or 0)
        return self.send_json(200, {
            "ok": True, "exists": True, "offset": size, "total": total,
            "complete": bool(total and size >= total),
            "meta": {"path": meta.get("path"), "unpack": bool(meta.get("unpack"))},
        })

    def api_file_upload_chunk(self, query):
        path = str(query.get("path", [""])[0] or "").strip()
        if not path:
            raise ApiError(400, "Path is missing.")
        upload_id = str(query.get("id", [""])[0] or "").strip().lower()
        try:
            total = int(query.get("total", ["0"])[0] or 0)
            offset = int(query.get("offset", ["0"])[0] or 0)
        except ValueError:
            raise ApiError(400, "The upload offset is not valid.")
        if total <= 0 or offset < 0 or offset > total:
            raise ApiError(400, "The upload size is not valid.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length <= 0 or length > UPLOAD_CHUNK_MAX:
            raise ApiError(400, "The upload chunk is empty or too large.")
        if offset + length > total:
            raise ApiError(400, "The upload chunk is larger than the file.")
        unpack = str(query.get("unpack", ["0"])[0]) == "1"
        settings.ensure_dirs()
        target = ftpclient.norm(path)
        _base, part, meta_path = self._upload_paths(upload_id)
        meta = self._upload_meta(meta_path)
        if meta is None:
            if os.path.exists(part):
                self.remove_quietly(part)
            meta = {"path": target, "name": posixpath.basename(target), "total": total, "unpack": unpack}
            self._save_upload_meta(meta_path, meta)
        elif int(meta.get("total") or 0) != total or str(meta.get("path") or "") != target:
            raise ApiError(409, "This upload id belongs to a different file. Remove it and upload again.")
        current = os.path.getsize(part) if os.path.exists(part) else 0
        if current != offset:
            raise ApiError(409, "The upload offset is not at %d." % offset, extra={"offset": current})
        remaining = length
        try:
            with open(part, "ab") as out:
                while remaining > 0:
                    chunk = self.rfile.read(min(256 * 1024, remaining))
                    if not chunk:
                        raise ApiError(400, "The upload was cut short.")
                    out.write(chunk)
                    remaining -= len(chunk)
        except OSError as exc:
            raise ApiError(400, "Cannot save the upload on this PC: %s" % exc)
        new_offset = offset + length
        if new_offset < total:
            return self.send_json(200, {"ok": True, "done": False, "offset": new_offset, "total": total})
        result = self._finish_upload(upload_id)
        out = {"ok": True, "done": True, "offset": total, "total": total}
        out.update(result)
        return self.send_json(200, out)

    def api_upload_finish_route(self):
        body = self.read_json()
        upload_id = str(body.get("id") or "").strip().lower()
        result = self._finish_upload(upload_id)
        out = {"ok": True, "done": True}
        out.update(result)
        return self.send_json(200, out)

    def api_upload_cancel(self):
        body = self.read_json()
        upload_id = str(body.get("id") or "").strip().lower()
        _base, part, meta_path = self._upload_paths(upload_id)
        self.remove_quietly(part)
        self.remove_quietly(meta_path)
        return self.send_json(200, {"ok": True, "message": "Upload removed."})

    def api_file_extract(self):
        body = self.read_json()
        path = str(body.get("path") or "").strip()
        if not path:
            raise ApiError(400, "Pick an archive on the PS5 first.")
        remote = ftpclient.norm(path)
        low = remote.lower()
        if not low.endswith(ARCHIVE_EXTS):
            raise ApiError(400, "Unpack works for .zip, .7z and .rar files.")
        stem = os.path.splitext(posixpath.basename(remote))[0]
        if not stem:
            raise ApiError(400, "The archive name is not valid.")
        parent = posixpath.dirname(remote) or "/"
        dest = posixpath.join(parent, stem)
        cfg = settings.load()
        settings.ensure_dirs()
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        archive = os.path.join(work, "archive" + os.path.splitext(low)[1])
        extract_dir = os.path.join(work, "unpacked")
        os.makedirs(extract_dir)
        try:
            with ftpclient.PS5FTP(cfg) as client:
                try:
                    entries = client.listdir(parent)
                except ftpclient.FTPError as exc:
                    raise ApiError(404, "Cannot open the folder on the PS5. %s" % exc)
                if not any(e["name"] == posixpath.basename(remote) and not e["dir"] for e in entries):
                    raise ApiError(404, "The archive was not found on the PS5.")
                if any(e["name"] == stem and e["dir"] for e in entries):
                    raise ApiError(400, "The folder %s already exists on the PS5. Rename or remove it first." % dest)
                client.download(remote, archive)
                self._extract_archive(archive, extract_dir)
                count = client.upload_tree(extract_dir, dest)
            return self.send_json(200, {
                "ok": True, "path": dest, "files": count,
                "message": "Unpacked %s to %s on the PS5 (%d files)." % (posixpath.basename(remote), dest, count),
            })
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def api_file_size(self, query):
        path = str(query.get("path", [""])[0] or "").strip()
        if not path:
            raise ApiError(400, "Path is missing.")
        cfg = settings.load()
        remote = ftpclient.norm(path)
        files = 0
        size = 0
        visited = 0
        with ftpclient.PS5FTP(cfg) as client:
            try:
                top = client.listdir(remote)
            except ftpclient.FTPError as exc:
                raise ApiError(404, "Cannot open that folder. %s" % exc)
            stack = [remote]
            while stack and visited < ftpclient.MAX_TREE_FILES:
                current = stack.pop()
                if current == remote:
                    entries = top
                else:
                    try:
                        entries = client.listdir(current)
                    except ftpclient.FTPError:
                        continue
                for entry in entries:
                    visited += 1
                    if entry["dir"]:
                        stack.append(entry["path"])
                    else:
                        files += 1
                        size += int(entry.get("size") or 0)
                    if visited >= ftpclient.MAX_TREE_FILES:
                        break
        return self.send_json(200, {
            "ok": True, "path": remote, "files": files, "size": size,
            "sizeText": format_size(size), "truncated": visited >= ftpclient.MAX_TREE_FILES,
        })

    def api_file_bulk(self):
        body = self.read_json()
        action = str(body.get("action") or "").strip().lower()
        if action not in ("delete", "move", "copy"):
            raise ApiError(400, "Unknown file action.")
        raw_paths = body.get("paths")
        if not isinstance(raw_paths, list):
            raise ApiError(400, "Pick files or folders first.")
        paths = []
        for item in raw_paths:
            text = str(item or "").strip()
            if not text:
                continue
            norm = ftpclient.norm(text)
            if norm != "/" and norm not in paths:
                paths.append(norm)
        if not paths:
            raise ApiError(400, "Pick files or folders first.")
        if len(paths) > 10000:
            raise ApiError(400, "Pick 10,000 items or fewer for one action.")
        dest = ftpclient.norm(str(body.get("dest") or "").strip()) if body.get("dest") else ""
        blocked = []
        for path in paths:
            low = path.lower()
            if (path in ("/", "/data", "/user", "/mnt") or re.match(r"^/mnt/[^/]+$", path)
                    or any(low == p or low.startswith(p + "/") for p in (
                        "/system_data", "/system_ex", "/dev", "/proc", "/user/app", "/user/appmeta"))):
                blocked.append(path)
        if blocked:
            raise ApiError(400, "These system paths are protected and cannot be changed here: %s" % ", ".join(blocked[:3]))
        if action in ("move", "copy") and dest:
            for path in paths:
                if dest == path or dest.startswith(path + "/"):
                    raise ApiError(400, "The destination %s is inside %s. Pick a folder outside it." % (dest, path))
        cfg = settings.load()
        done = []
        failed = []
        work = None
        try:
            with ftpclient.PS5FTP(cfg) as client:
                dest_entries = None
                if action in ("move", "copy"):
                    if not dest:
                        raise ApiError(400, "Enter the folder on the PS5 for the destination.")
                    try:
                        dest_entries = client.listdir(dest)
                    except ftpclient.FTPError as exc:
                        raise ApiError(400, "The destination folder %s is not on the PS5. %s" % (dest, exc))
                for path in paths:
                    name = posixpath.basename(path)
                    parent = posixpath.dirname(path) or "/"
                    if action == "delete":
                        try:
                            parent_entries = client.listdir(parent)
                            entry = next((e for e in parent_entries if e["name"] == name), None)
                            if entry is None:
                                failed.append({"path": path, "error": "Not found."})
                                continue
                            client.delete(path, is_dir=bool(entry["dir"]))
                            done.append(path)
                        except ftpclient.FTPError as exc:
                            failed.append({"path": path, "error": str(exc)})
                        continue
                    target = posixpath.join(dest, name)
                    if target == path:
                        failed.append({"path": path, "error": "It is already in that folder."})
                        continue
                    if any(e["name"] == name for e in dest_entries):
                        failed.append({"path": path, "error": "%s already has an item named %s." % (dest, name)})
                        continue
                    try:
                        if action == "move":
                            client.rename(path, target)
                            done.append(target)
                            dest_entries.append({"name": name, "dir": True, "path": target})
                        else:
                            parent_entries = client.listdir(parent)
                            entry = next((e for e in parent_entries if e["name"] == name), None)
                            if entry is None:
                                failed.append({"path": path, "error": "Not found."})
                                continue
                            if entry["dir"]:
                                if work is None:
                                    work = tempfile.mkdtemp(dir=settings.TMP_DIR)
                                local_dir = os.path.join(work, uuid.uuid4().hex)
                                client.download_tree(path, local_dir)
                                client.upload_tree(local_dir, target)
                            else:
                                tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".part")
                                try:
                                    client.download(path, tmp)
                                    client.upload(tmp, target)
                                finally:
                                    self.remove_quietly(tmp)
                            done.append(target)
                            dest_entries.append({"name": name, "dir": bool(entry["dir"]), "path": target})
                    except ftpclient.FTPError as exc:
                        failed.append({"path": path, "error": str(exc)})
        finally:
            if work:
                shutil.rmtree(work, ignore_errors=True)
        verbs = {"delete": "Deleted", "move": "Moved", "copy": "Copied"}
        message = "%s %d item%s on the PS5." % (verbs[action], len(done), "" if len(done) == 1 else "s")
        if failed:
            message += " %d failed: %s (%s)" % (len(failed), failed[0]["path"], failed[0]["error"])
            if len(failed) > 1:
                message += " and %d more" % (len(failed) - 1)
            if not done:
                raise ApiError(400, message, extra={"done": done, "failed": failed})
        return self.send_json(200, {
            "ok": True, "action": action, "done": done, "failed": failed,
            "message": message, "dest": dest,
        })

    def api_files_eject(self):
        body = self.read_json()
        mount = str(body.get("mount") or "").strip()
        if not re.match(r"^/mnt/usb[0-7]$", mount):
            raise ApiError(400, "Pick a USB drive (usb0 to usb7). For extended storage, use the PS5 Settings menu.")
        cfg = settings.load()
        mounts = shell.run(cfg, "df")
        if mount not in (mounts or ""):
            raise ApiError(400, "The USB drive %s is not mounted on the PS5 now." % mount)
        procs = shell.run(cfg, "ps")
        if mount in (procs or ""):
            raise ApiError(400, "A process is using %s. Close games, dumps and transfers on that drive first." % mount)
        shell.run(cfg, "sync")
        out = shell.run(cfg, "umount " + mount)
        low = (out or "").lower()
        if any(word in low for word in (
            "usage:", "error", "fail", "busy", "not found", "no such", "invalid", "denied", "not permitted", "not mounted",
        )):
            raise ApiError(400, "The shell server could not eject %s: %s" % (mount, (out or "").strip()[:200] or "umount failed"))
        return self.send_json(200, {
            "ok": True, "mount": mount,
            "message": "%s is unmounted. You can unplug the USB drive now." % mount,
        })

    def api_payload_upload(self, name, send_after=False):
        name = safe_name(name)
        settings.ensure_dirs()
        path = os.path.join(settings.LIB_DIR, name)
        tmp = path + ".part"
        try:
            size = self.read_raw(tmp)
            os.replace(tmp, path)
        finally:
            self.remove_quietly(tmp)
        out = {"ok": True, "name": name, "size": size, "sent": False}
        if send_after:
            try:
                with open(path, "rb") as f:
                    data = f.read()
                cfg = settings.load()
                payloads.send(cfg, data)
                payloadmeta.mark_sent(name)
                message = "Sent %s (%s) to the ELF loader at %s:%s." % (
                    name, format_size(len(data)), cfg["host"], cfg["elf_port"]
                )
                history.add("payload", name, size=len(data), message=message)
                out["sent"] = True
                out["message"] = message
                out["log"] = self._payload_log_tail(cfg)
            except payloads.PayloadError as exc:
                out["send_error"] = str(exc)
        return self.send_json(200, out)

    def api_payload_send(self):
        body = self.read_json()
        name = safe_name(body.get("name") or "")
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "Payload not found in your library.")
        with open(path, "rb") as f:
            data = f.read()
        cfg = settings.load()
        payloads.send(cfg, data)
        payloadmeta.mark_sent(name)
        message = "Sent %s (%s) to the ELF loader at %s:%s." % (
            name, format_size(len(data)), cfg["host"], cfg["elf_port"]
        )
        history.add("payload", name, size=len(data), message=message)
        return self.send_json(200, {"ok": True, "message": message, "log": self._payload_log_tail(cfg)})

    def api_payload_start(self):
        body = self.read_json()
        name = str(body.get("name") or "").strip()
        cfg = settings.load()
        result = payloads.start_saved(cfg, name)
        message = "Started %s (%s) from /data/nexHEN/payloads on the PS5." % (
            result["name"], format_size(result["size"])
        )
        history.add("payload", result["name"], size=result["size"], path=result["path"], message=message)
        return self.send_json(200, {
            "ok": True, "name": result["name"], "size": result["size"],
            "path": result["path"], "message": message, "log": self._payload_log_tail(cfg),
        })

    def _payload_log_tail(self, cfg, wait=0.7, limit=8):
        """Last kernel log lines after a send. Empty when klogsrv is off or unreachable."""
        if not str(cfg.get("host") or "").strip():
            return []
        try:
            klog.reader.ensure(cfg)
            time.sleep(wait)
            data = klog.reader.status(0)
        except Exception:
            return []
        lines = [str(line.get("text") or "") for line in (data.get("lines") or []) if line.get("text")]
        return lines[-limit:]

    def api_payload_meta(self):
        body = self.read_json()
        name = safe_name(body.get("name") or "")
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "Payload not found in your library.")
        has_tags = "tags" in body
        has_fav = "favorite" in body
        if not has_tags and not has_fav:
            raise ApiError(400, "Send tags or a favorite flag.")
        try:
            meta = payloadmeta.update(
                name,
                tags=body.get("tags") if has_tags else None,
                favorite=bool(body.get("favorite")) if has_fav else None,
            )
        except ValueError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {"ok": True, "name": name, **meta})

    def api_payload_delete(self):
        body = self.read_json()
        name = safe_name(body.get("name") or "")
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "Payload not found in your library.")
        os.remove(path)
        payloadmeta.remove(name)
        return self.send_json(200, {"ok": True})

    def _nexhen_write_guard(self, cfg):
        offender = hens.active_offender(cfg)
        if offender:
            raise ApiError(
                409,
                "%s is running on the PS5 now. Switch to nexHEN before saving nexHEN settings." % offender,
            )

    def api_file_hex(self, query):
        path = str(query.get("path", [""])[0] or "").strip()
        if not path:
            raise ApiError(400, "Path is missing.")
        cfg = settings.load()
        remote = ftpclient.norm(path)
        base = posixpath.basename(remote)
        with ftpclient.PS5FTP(cfg) as client:
            try:
                entries = client.listdir(posixpath.dirname(remote))
            except ftpclient.FTPError as exc:
                raise ApiError(404, "Cannot open that folder on the PS5. %s" % exc)
            entry = next((e for e in entries if e["name"] == base and not e.get("dir")), None)
            if entry is None:
                raise ApiError(404, "File not found on the PS5.")
            size = int(entry.get("size") or 0)
            if size > 2 * 1024 * 1024:
                raise ApiError(400, "Hex view works for files up to 2 MB. Download this file to open it on this PC.")
            data = client.download_bytes(remote, limit=4096)
        return self.send_json(200, {
            "ok": True, "name": base, "size": size, "offset": 0, "length": len(data),
            "truncated": size > len(data), "rows": hexview.rows(data), "text": hexview.text(data),
        })

    def api_file_preview(self, query):
        path = query.get("path", [""])[0]
        if not path:
            raise ApiError(400, "Path is missing.")
        cfg = settings.load()
        remote = ftpclient.norm(path)
        base = posixpath.basename(remote)
        ext = os.path.splitext(base)[1].lower()
        settings.ensure_dirs()
        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".bin")
        try:
            with ftpclient.PS5FTP(cfg) as client:
                try:
                    entries = client.listdir(posixpath.dirname(remote))
                except ftpclient.FTPError as exc:
                    raise ApiError(404, "Cannot open that folder on the PS5. %s" % exc)
                entry = next((e for e in entries if e["name"] == base and not e["dir"]), None)
                if entry is None:
                    raise ApiError(404, "File not found on the PS5.")
                size = int(entry.get("size") or 0)
                raw = query.get("raw", ["0"])[0] == "1"
                if ext in mediapreview.JXR_EXTS:
                    if not mediapreview.jxr_available():
                        return self.send_json(200, {
                            "ok": True, "kind": "none", "name": base, "size": size,
                            "message": "HDR screenshots (.jxr) can be converted for preview only on Windows. "
                                       "Download this file to open it on this PC.",
                        })
                    url = "/api/files/preview?raw=1&path=" + urllib.parse.quote(remote, safe="")
                    if not raw:
                        return self.send_json(200, {
                            "ok": True, "kind": "image", "hdr": True, "name": base, "size": size,
                            "note": "HDR screenshot, converted to a JPEG copy on this PC for preview.",
                            "url": url,
                        })
                    try:
                        cached = mediapreview.preview_jpeg(
                            remote, size, str(entry.get("modified") or ""), lambda dst: client.download(remote, dst)
                        )
                    except ftpclient.FTPError as exc:
                        raise ApiError(400, str(exc))
                    if not cached:
                        raise ApiError(500, "The HDR screenshot could not be converted for preview. "
                                           "Download the file to open it on this PC.")
                    return self.send_media_file(
                        cached, "image/jpeg", cache="private, max-age=300", name=os.path.splitext(base)[0] + ".jpg"
                    )
                if ext in mediapreview.VIDEO_TYPES:
                    url = "/api/files/preview?raw=1&path=" + urllib.parse.quote(remote, safe="")
                    if not raw:
                        return self.send_json(200, {
                            "ok": True, "kind": "video", "name": base, "size": size,
                            "note": "Plays in the browser from a copy on this PC. Download keeps the original file.",
                            "url": url,
                        })
                    try:
                        cached = mediapreview.video_path(
                            remote, size, str(entry.get("modified") or ""), ext,
                            lambda dst: client.download(remote, dst),
                        )
                    except ftpclient.FTPError as exc:
                        raise ApiError(400, str(exc))
                    except OSError as exc:
                        raise ApiError(400, "The clip could not be copied from the PS5 for playback. %s" % exc)
                    return self.send_media_file(cached, mediapreview.VIDEO_TYPES[ext], cache="private, max-age=300", name=base)
                if ext in IMAGE_PREVIEW_TYPES:
                    if raw:
                        if size > 8 * 1024 * 1024:
                            raise ApiError(400, "The image is too large to preview (limit 8 MB).")
                        client.download(remote, tmp)
                        with open(tmp, "rb") as f:
                            data = f.read()
                        self.send_response(200)
                        self.send_header("Content-Type", IMAGE_PREVIEW_TYPES[ext])
                        self.send_header("Content-Length", str(len(data)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.write_raw(data)
                        return
                    return self.send_json(200, {
                        "ok": True, "kind": "image", "name": base, "size": size,
                        "url": "/api/files/preview?raw=1&path=" + urllib.parse.quote(remote, safe=""),
                    })
                if ext in TEXT_PREVIEW_EXTS and size <= 512 * 1024:
                    client.download(remote, tmp)
                    with open(tmp, "rb") as f:
                        text = f.read().decode("utf-8", "replace")
                    return self.send_json(200, {
                        "ok": True, "kind": "text", "name": base, "size": size, "text": text,
                    })
                message = (
                    "This text file is larger than 512 KB. Download it to read it on this PC."
                    if ext in TEXT_PREVIEW_EXTS else
                    "Preview works for text files (.txt, .ini, .json, .log, ...) and images (.png, .jpg, .gif, ...). "
                    "Download this file to open it on this PC."
                )
                return self.send_json(200, {
                    "ok": True, "kind": "none", "name": base, "size": size, "message": message,
                })
        finally:
            self.remove_quietly(tmp)

    def api_file_zip(self, path):
        if not path:
            raise ApiError(400, "Path is missing.")
        cfg = settings.load()
        remote = ftpclient.norm(path)
        if remote == "/":
            raise ApiError(400, "Open a folder below the root. The root folder is too large to zip.")
        name = safe_name(posixpath.basename(remote) or "ps5-folder")
        settings.ensure_dirs()
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        zip_path = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".zip")
        try:
            with ftpclient.PS5FTP(cfg) as client:
                parent = client.listdir(posixpath.dirname(remote))
                entry = next(
                    (e for e in parent if e["name"] == posixpath.basename(remote) and e["dir"]), None
                )
                if entry is None:
                    raise ApiError(400, "Pick a folder on the PS5 to download as a .zip.")
                client.download_tree(remote, os.path.join(work, name))
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for root, _dirs, files in os.walk(os.path.join(work, name)):
                    for filename in files:
                        full = os.path.join(root, filename)
                        arc = os.path.relpath(full, work).replace("\\", "/")
                        zf.write(full, arc)
            self.send_file(zip_path, download_name=name + ".zip", ctype="application/zip")
        finally:
            self.remove_quietly(zip_path)
            shutil.rmtree(work, ignore_errors=True)


    # -- game dumps (PS5 App Dumper + copy to this PC) ---------------------
