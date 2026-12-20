#!/usr/bin/env python3
"""Prospero Studio - a PC-side manager for a jailbroken PS5.

Run:  python app.py
Then open http://127.0.0.1:8765/ in a browser.
"""

import argparse
import concurrent.futures
import hashlib
import json
import mimetypes
import os
import posixpath
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ps5link import (
    __version__, autoloader, console, discover, dumper, ftpclient, history, klog, nexhen, payloads, pkg,
    selftest, settings, shell, store,
)

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT, "web")
TITLE_ID_RE = re.compile(r"^[A-Z]{4}\d{5}$")

WEB_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
}

IMAGE_PREVIEW_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}
TEXT_PREVIEW_EXTS = {
    ".txt", ".ini", ".json", ".log", ".md", ".cfg", ".conf", ".xml", ".yml", ".yaml",
    ".csv", ".js", ".html", ".css", ".sh", ".bat", ".ps1", ".nfo", ".toml",
}


class ApiError(Exception):
    def __init__(self, code, message, extra=None):
        super().__init__(message)
        self.code = code
        self.extra = extra or {}


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR lets a second program bind a port that is already in use.
    allow_reuse_address = os.name != "nt"


def safe_name(name):
    text = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not text or text in (".", "..") or "\x00" in text:
        raise ApiError(400, "Invalid file name.")
    return text


def safe_pkg_name(name):
    text = safe_name(name)
    if text.startswith(".") or len(text) > 200 or not text.lower().endswith(".pkg"):
        raise ApiError(400, "Pick a file whose name ends in .pkg.")
    return text


def format_size(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def lib_files():
    settings.ensure_dirs()
    files = []
    for name in os.listdir(settings.LIB_DIR):
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            continue
        stat = os.stat(path)
        files.append({
            "name": name,
            "size": stat.st_size,
            "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
        })
    files.sort(key=lambda item: item["name"].lower())
    return files


API_ERRORS = (
    ftpclient.FTPError, payloads.PayloadError, pkg.PkgError, store.StoreError,
    shell.ShellError, nexhen.NexhenError, autoloader.AutoloaderError, dumper.DumperError,
)


def disk_free():
    try:
        return shutil.disk_usage(settings.DUMPS_DIR).free
    except OSError:
        return 0


class Handler(BaseHTTPRequestHandler):
    server_version = "ProsperoStudio/" + __version__

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    # -- response helpers --------------------------------------------------

    def write_raw(self, data):
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.write_raw(body)

    def send_bytes(self, code, data, ctype, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.write_raw(data)

    def send_file(self, local_path, download_name=None, ctype=None):
        size = os.path.getsize(local_path)
        if ctype is None:
            ext = os.path.splitext(download_name or local_path)[1].lower()
            ctype = WEB_TYPES.get(ext) or mimetypes.guess_type(download_name or local_path)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            safe = download_name.replace('"', "").replace("\r", "").replace("\n", "")
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % safe)
        self.end_headers()
        try:
            with open(local_path, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 256 * 1024)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def serve_web(self, name):
        rel = name.replace("\\", "/").lstrip("/")
        if not rel or "/" in rel or rel in (".", ".."):
            raise ApiError(404, "Not found.")
        path = os.path.join(WEB_DIR, rel)
        if not os.path.isfile(path):
            raise ApiError(404, "Not found.")
        self.send_file(path)

    # -- request helpers ---------------------------------------------------

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length <= 0:
            return {}
        if length > 1024 * 1024:
            raise ApiError(400, "The request body is too large.")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "Invalid JSON body.")
        if not isinstance(data, dict):
            raise ApiError(400, "Invalid JSON body.")
        return data

    def read_raw(self, dest_path):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length <= 0:
            raise ApiError(400, "The upload is empty.")
        remaining = length
        with open(dest_path, "wb") as out:
            while remaining > 0:
                chunk = self.rfile.read(min(256 * 1024, remaining))
                if not chunk:
                    raise ApiError(400, "The upload was cut short.")
                out.write(chunk)
                remaining -= len(chunk)
        return length

    def remove_quietly(self, path):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    # -- GET ---------------------------------------------------------------

    def check_request(self, post=False):
        """Refuse requests that do not come from the local app page."""
        host = (self.headers.get("Host") or "").strip().lower()
        name = host
        if name.startswith("["):
            name = name.split("]", 1)[0] + "]"
        elif ":" in name:
            name = name.rsplit(":", 1)[0]
        allowed = getattr(self.server, "allowed_hosts", ("127.0.0.1", "localhost", "::1"))
        if name.strip("[]") not in allowed:
            raise ApiError(403, "This server only answers requests addressed to this PC.")
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            parts = urllib.parse.urlsplit(origin)
            origin_host = (parts.hostname or "").lower()
            if parts.scheme != "http" or origin_host not in allowed:
                raise ApiError(403, "Cross-site requests are not allowed.")
        if post and self.headers.get("X-Studio") != "1":
            raise ApiError(403, "The request is missing the app header.")

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            self.check_request()
            if route in ("/", "/index.html"):
                return self.serve_web("index.html")
            if route.startswith("/web/"):
                return self.serve_web(route[len("/web/"):])
            if route == "/api/config":
                return self.send_json(200, settings.load())
            if route == "/api/status":
                return self.send_json(200, console.probe(settings.load()))
            if route == "/api/payloads":
                return self.send_json(200, {"files": lib_files()})
            if route == "/api/payloads/download":
                name = safe_name(query.get("name", [""])[0])
                path = os.path.join(settings.LIB_DIR, name)
                if not os.path.isfile(path):
                    raise ApiError(404, "Payload not found.")
                return self.send_file(path, download_name=name)
            if route == "/api/files":
                return self.api_file_list(query.get("path", ["/"])[0])
            if route == "/api/files/download":
                return self.api_file_download(query.get("path", [""])[0])
            if route == "/api/store":
                return self.send_json(200, {"items": store.load_catalog()})
            if route == "/api/store/installed":
                return self.api_store_installed()
            if route == "/api/store/latest":
                return self.api_store_latest(query)
            if route == "/api/store/releases":
                return self.api_store_releases(query)
            if route == "/api/store/probe":
                return self.send_json(200, store.probe_repo(query.get("repo", [""])[0]))
            if route == "/api/games/restore/targets":
                return self.api_games_restore_targets()
            if route == "/api/pkg/status":
                return self.api_pkg_status()
            if route == "/api/discover":
                return self.api_discover()
            if route == "/api/klog":
                return self.api_klog_status(query)
            if route == "/api/processes":
                return self.api_processes()
            if route == "/api/hen/config":
                return self.send_json(200, nexhen.get_config(settings.load()))
            if route == "/api/hen/payloads":
                return self.send_json(200, nexhen.list_payloads(settings.load()))
            if route == "/api/resources":
                return self.send_json(200, {"items": store.load_resources()})
            if route == "/api/autoloader/info":
                return self.send_json(200, autoloader.latest())
            if route == "/api/autoloader/host":
                return self.send_json(200, autoloader.host_status())
            if route == "/api/autoloader/autoload":
                return self.send_json(200, autoloader.get_autoload(settings.load()))
            if route == "/api/selftest":
                return self.send_json(200, selftest.run(settings.load()))
            if route == "/api/history":
                return self.send_json(200, {"ok": True, "items": history.list_items()})
            if route == "/api/pkg/pick":
                return self.api_pkg_pick()
            if route == "/api/space":
                return self.send_json(200, {"ok": True, "output": shell.run(settings.load(), "df")})
            if route == "/api/files/preview":
                return self.api_file_preview(query)
            if route == "/api/files/zip":
                return self.api_file_zip(query.get("path", [""])[0])
            if route == "/api/games":
                return self.api_games(query)
            if route == "/api/games/copy":
                return self.api_games_copy_status()
            if route == "/api/games/icon":
                return self.api_games_icon(query)
            raise ApiError(404, "Not found.")
        except ApiError as exc:
            payload = {"ok": False, "error": str(exc)}
            payload.update(exc.extra)
            self.send_json(exc.code, payload)
        except API_ERRORS as exc:
            self.send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # keep the server alive on bugs
            self.send_json(500, {"ok": False, "error": "Unexpected error: %s" % exc})

    # -- POST --------------------------------------------------------------

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            self.check_request(post=True)
            if route == "/api/config":
                try:
                    cfg = settings.save(self.read_json())
                except ValueError as exc:
                    raise ApiError(400, str(exc))
                return self.send_json(200, cfg)
            if route == "/api/payloads/upload":
                return self.api_payload_upload(query.get("name", [""])[0])
            if route == "/api/payloads/send":
                return self.api_payload_send()
            if route == "/api/payloads/delete":
                return self.api_payload_delete()
            if route == "/api/files/upload":
                return self.api_file_upload(query.get("path", [""])[0])
            if route == "/api/files/mkdir":
                body = self.read_json()
                path = str(body.get("path") or "")
                if not path:
                    raise ApiError(400, "Path is missing.")
                with ftpclient.PS5FTP(settings.load()) as client:
                    client.mkdir(path)
                return self.send_json(200, {"ok": True})
            if route == "/api/files/rename":
                body = self.read_json()
                src = str(body.get("from") or "")
                dst = str(body.get("to") or "")
                if not src or not dst:
                    raise ApiError(400, "Old and new names are required.")
                with ftpclient.PS5FTP(settings.load()) as client:
                    client.rename(src, dst)
                return self.send_json(200, {"ok": True})
            if route == "/api/files/delete":
                body = self.read_json()
                path = str(body.get("path") or "")
                if not path:
                    raise ApiError(400, "Path is missing.")
                with ftpclient.PS5FTP(settings.load()) as client:
                    client.delete(path, is_dir=bool(body.get("dir")))
                return self.send_json(200, {"ok": True})
            if route == "/api/store/install":
                return self.api_store_install()
            if route == "/api/store/custom/save":
                item = store.save_custom_item(self.read_json())
                return self.send_json(200, {"ok": True, "item": item})
            if route == "/api/store/custom/delete":
                body = self.read_json()
                return self.send_json(200, store.delete_custom_item(str(body.get("id") or "")))
            if route == "/api/app/shutdown":
                self.send_json(200, {"ok": True, "message": "Prospero Studio is stopping."})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if route == "/api/pkg/upload":
                return self.api_pkg_upload(query.get("name", [""])[0])
            if route == "/api/pkg/clear":
                pkg.clear(settings.load())
                return self.send_json(200, {"ok": True})
            if route == "/api/pkg/action":
                body = self.read_json()
                pkg.action(settings.load(), str(body.get("action") or ""), body.get("id"))
                return self.send_json(200, {"ok": True})
            if route == "/api/pkg/toggle-delete":
                state = pkg.toggle_delete(settings.load())
                return self.send_json(200, {"ok": True, "deleteAfter": bool(state.get("deleteAfter"))})
            if route == "/api/pkg/add":
                body = self.read_json()
                target = str(body.get("target") or "").strip()
                pkg.add(settings.load(), target)
                name = posixpath.basename(target.rstrip("/")) or target
                message = "%s queued on the PS5." % name
                history.add("pkg", name, target=target, message=message)
                return self.send_json(200, {"ok": True, "message": message})
            if route == "/api/klog/clear":
                klog.reader.clear()
                return self.send_json(200, {"ok": True})
            if route == "/api/processes/stop":
                body = self.read_json()
                pid = body.get("pid")
                shell.kill_process(settings.load(), pid)
                return self.send_json(200, {"ok": True, "message": "Stop signal sent to PID %s." % int(pid)})
            if route == "/api/shell/run":
                body = self.read_json()
                output = shell.run(settings.load(), str(body.get("command") or ""))
                return self.send_json(200, {"ok": True, "output": output})
            if route == "/api/hen/config":
                body = self.read_json()
                result = nexhen.save_services(settings.load(), body.get("services"))
                return self.send_json(200, result)
            if route == "/api/hen/payloads":
                body = self.read_json()
                result = nexhen.save_payloads(settings.load(), body.get("entries"))
                return self.send_json(200, result)
            if route == "/api/autoloader/install":
                body = self.read_json()
                mode = str(body.get("mode") or "install")
                result = autoloader.install(settings.load(), mode)
                history.add(
                    "autoloader", result.get("asset") or "WebKit Autoloader", tag=result.get("tag"),
                    mode=mode, size=result.get("size"), sha256=result.get("sha256"),
                    message=result.get("message"),
                )
                return self.send_json(200, result)
            if route == "/api/autoloader/host/download":
                body = self.read_json()
                return self.send_json(200, autoloader.host_tool(str(body.get("kind") or "py")))
            if route == "/api/autoloader/host/start":
                return self.send_json(200, autoloader.host_start())
            if route == "/api/autoloader/host/stop":
                return self.send_json(200, autoloader.host_stop())
            if route == "/api/autoloader/autoload":
                body = self.read_json()
                return self.send_json(200, autoloader.save_autoload(settings.load(), body.get("entries")))
            if route == "/api/history/clear":
                history.clear()
                return self.send_json(200, {"ok": True})
            if route == "/api/games/start-dumper":
                return self.api_games_start_dumper()
            if route == "/api/games/unlock":
                return self.api_games_unlock()
            if route == "/api/games/show-code":
                return self.api_games_show_code()
            if route == "/api/games/dump":
                return self.api_games_dump()
            if route == "/api/games/abort":
                return self.api_games_abort()
            if route == "/api/games/queue/skip":
                return self.api_games_queue("skip")
            if route == "/api/games/queue/clear":
                return self.api_games_queue("clear")
            if route == "/api/games/copy":
                return self.api_games_copy_start()
            if route == "/api/games/copy/cancel":
                return self.api_games_copy_cancel()
            if route == "/api/games/pc/delete":
                return self.api_games_pc_delete()
            if route == "/api/games/restore":
                return self.api_games_restore()
            if route == "/api/games/open":
                return self.api_games_open()
            raise ApiError(404, "Not found.")
        except ApiError as exc:
            payload = {"ok": False, "error": str(exc)}
            payload.update(exc.extra)
            self.send_json(exc.code, payload)
        except API_ERRORS as exc:
            self.send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self.send_json(500, {"ok": False, "error": "Unexpected error: %s" % exc})

    # -- API handlers ------------------------------------------------------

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
                client.upload(tmp, remote_path)
            return self.send_json(200, {"ok": True, "path": ftpclient.norm(remote_path), "size": size})
        finally:
            self.remove_quietly(tmp)

    def api_payload_upload(self, name):
        name = safe_name(name)
        settings.ensure_dirs()
        path = os.path.join(settings.LIB_DIR, name)
        tmp = path + ".part"
        try:
            size = self.read_raw(tmp)
            os.replace(tmp, path)
        finally:
            self.remove_quietly(tmp)
        return self.send_json(200, {"ok": True, "name": name, "size": size})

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
        message = "Sent %s (%s) to the ELF loader at %s:%s." % (
            name, format_size(len(data)), cfg["host"], cfg["elf_port"]
        )
        return self.send_json(200, {"ok": True, "message": message})

    def api_payload_delete(self):
        body = self.read_json()
        name = safe_name(body.get("name") or "")
        path = os.path.join(settings.LIB_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "Payload not found in your library.")
        os.remove(path)
        return self.send_json(200, {"ok": True})

    def api_store_install(self):
        body = self.read_json()
        item_id = str(body.get("id") or "")
        mode = str(body.get("mode") or "library")
        tag = str(body.get("tag") or "").strip()
        return self.send_json(200, self.store_install(item_id, mode, tag or None))

    def store_install(self, item_id, mode="library", tag=None):
        """Download, check, install and maybe run a Store item. Returns the result."""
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
            shutil.move(tmp, saved_path)
        finally:
            self.remove_quietly(tmp)

        size = os.path.getsize(saved_path)
        digest = hashlib.sha256()
        with open(saved_path, "rb") as f:
            for chunk in iter(lambda: f.read(256 * 1024), b""):
                digest.update(chunk)
        sha256 = digest.hexdigest()
        verified = bool(release.get("sha256") and release["sha256"].lower() == sha256)

        steps = []
        cfg = None
        app_folder = None
        if mode in ("ps5", "run"):
            cfg = settings.load()
            if not cfg["host"]:
                raise ApiError(
                    400,
                    "Saved to your %s, but no PS5 address is set. Open Settings, then install again."
                    % ("app downloads" if is_app else "payload library"),
                )
            if is_app:
                app_folder, steps = self.install_app_zip(item, saved_path, cfg)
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
                                steps.append("kept the old PS5 copy in data/backups/%s" % os.path.basename(backup))
                            except ftpclient.FTPError:
                                pass  # a failed backup does not stop the install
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
        out = {
            "ok": True, "message": message, "tag": release["tag"], "asset": name,
            "size": size, "sha256": sha256, "verified": verified,
            "kind": "app" if is_app else "elf",
        }
        if app_folder:
            out["app_folder"] = app_folder
        return out

    def install_app_zip(self, item, zip_path, cfg):
        """Unpack an app ZIP and upload its app folder to /data/homebrew/<app_id> over FTP."""
        work = tempfile.mkdtemp(dir=settings.TMP_DIR)
        try:
            store.extract_zip(zip_path, work)
            found, found_name = store.find_app_folder(work, item.get("app_id"))
            app_id = str(item.get("app_id") or found_name or "").strip()
            if not app_id or not app_id[0].isalnum() or any(ch in app_id for ch in "/\\\x00"):
                raise ApiError(400, "The catalog item has no valid app id.")
            base = ftpclient.norm(item.get("install_dir") or "/data/homebrew")
            remote = posixpath.join(base, app_id)
            try:
                with ftpclient.PS5FTP(cfg) as client:
                    try:
                        existing = any(e["dir"] and e["name"] == app_id for e in client.listdir(base))
                    except ftpclient.FTPError:
                        existing = False
                    count = client.upload_tree(found, remote)
            except ftpclient.FTPError as exc:
                raise ApiError(
                    502, "Saved to your app downloads, but the install to the PS5 failed. %s" % exc
                )
            steps = [
                ("updated the files in %s on the PS5 in place (%d files, no app backup)" if existing
                 else "installed to %s on the PS5 (%d files)") % (remote, count),
                "start %s from the PS5 home screen with ShadowMountPlus on" % item["name"],
            ]
            return app_id, steps
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def api_store_installed(self):
        """Compare the store's latest release with the files on the PS5 (over FTP)."""
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        items = store.load_catalog()
        out = {}
        listings = {}
        started = time.monotonic()
        with ftpclient.PS5FTP(cfg) as client:
            for item in items:
                if time.monotonic() - started > 30.0:
                    out[item["id"]] = {"error": "GitHub did not answer in time. Press Check installed again later."}
                    continue
                try:
                    release = store.latest_release(item)
                except store.StoreError as exc:
                    out[item["id"]] = {"error": str(exc)}
                    continue
                is_app = store.is_app(item)
                folder = ftpclient.norm(
                    item.get("install_dir") or ("/data/homebrew" if is_app else "/data/nexHEN/payloads")
                )
                if is_app:
                    folder = posixpath.join(folder, str(item.get("app_id") or "").strip())
                if folder not in listings:
                    try:
                        listings[folder] = {e["name"]: e for e in client.listdir(folder) if not e["dir"]}
                    except ftpclient.FTPError:
                        listings[folder] = {}
                here = listings[folder].get("eboot.bin" if is_app else release["name"])
                entry = {
                    "kind": "app" if is_app else "elf", "tag": release["tag"], "name": release["name"],
                    "size": release["size"], "installed": here is not None, "update": False,
                }
                if here is not None:
                    remote_size = int(here.get("size") or 0)
                    entry["size_on_ps5"] = remote_size
                    if not is_app:
                        entry["update"] = bool(remote_size and release["size"] and remote_size != release["size"])
                out[item["id"]] = entry
        return self.send_json(200, {"ok": True, "items": out})

    def api_store_latest(self, query):
        """Newest release file of every Store item. GitHub answers are cached for 30 minutes."""
        refresh = query.get("refresh", ["0"])[0] == "1"
        items = store.load_catalog()
        results = {}

        def work(item):
            try:
                release = store.latest_release(item, refresh=refresh)
            except store.StoreError as exc:
                return item["id"], {"error": str(exc)}
            return item["id"], {
                "tag": release["tag"], "name": release["name"], "size": release["size"],
                "prerelease": bool(release.get("prerelease")), "published": release.get("published") or "",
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
        latest_tag = next((entry["tag"] for entry in releases if not entry.get("prerelease")), "")
        if not latest_tag and releases:
            latest_tag = releases[0]["tag"]
        out = []
        for entry in releases:
            out.append({
                "tag": entry["tag"], "name": entry["name"], "size": entry["size"],
                "prerelease": bool(entry.get("prerelease")), "published": entry.get("published") or "",
                "latest": entry["tag"] == latest_tag,
            })
        return self.send_json(200, {"ok": True, "id": item["id"], "latest": latest_tag, "releases": out})

    # -- discovery, kernel log, processes, HEN settings ---------------------

    def api_discover(self):
        cfg = settings.load()
        ports = [
            ("ftp", "FTP server", cfg["ftp_port"]),
            ("elf", "ELF loader", cfg["elf_port"]),
            ("installer", "PKG installer", cfg["pkg_port"]),
            ("sh", "Shell server", cfg["sh_port"]),
            ("klog", "Kernel log", cfg["klog_port"]),
            ("web", "Web server", 8080),
            ("pldmgr", "Payload Manager", 8084),
        ]
        unique = []
        seen = set()
        for entry in ports:
            port = int(entry[2])
            if not 1 <= port <= 65535 or port in seen:
                continue
            seen.add(port)
            unique.append((entry[0], entry[1], port))
        return self.send_json(200, discover.scan(ports=unique))

    def api_klog_status(self, query):
        klog.reader.ensure(settings.load())
        since = query.get("since", ["0"])[0]
        return self.send_json(200, klog.reader.status(since))

    def api_processes(self):
        rows = shell.list_processes(settings.load())
        return self.send_json(200, {"ok": True, "processes": rows})

    # -- PKG installer (nexHEN, HTTP on port 9090) --------------------------

    def api_pkg_status(self):
        cfg = settings.load()
        try:
            raw = pkg.get_state(cfg)
        except pkg.PkgError as exc:
            return self.send_json(200, {
                "installer": False, "items": [], "deleteAfter": False, "error": str(exc),
            })
        items = []
        for entry in raw.get("items", []):
            if not isinstance(entry, dict):
                continue
            try:
                item = {
                    "id": int(entry.get("id") or 0),
                    "label": str(entry.get("label") or ""),
                    "target": str(entry.get("target") or ""),
                    "state": str(entry.get("state") or "waiting"),
                    "sent": int(entry.get("sent") or 0),
                    "size": int(entry.get("size") or 0),
                    "pct": float(entry.get("pct") or 0),
                    "msg": str(entry.get("msg") or ""),
                }
            except (TypeError, ValueError):
                continue
            if item["state"] == "uploading" and item["size"] > 0:
                item["pct"] = item["sent"] / item["size"] * 100.0
            items.append(item)
        return self.send_json(200, {
            "installer": True,
            "items": items,
            "deleteAfter": bool(raw.get("deleteAfter")),
            "error": "",
        })

    def api_pkg_upload(self, name):
        name = safe_pkg_name(name)
        cfg = settings.load()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length <= 0:
            raise ApiError(400, "The package file is empty.")
        # Talk to nexHEN first, and refuse a file that is already in its queue.
        try:
            raw = pkg.get_state(cfg)
        except pkg.PkgError as exc:
            raise ApiError(400, str(exc))
        for entry in raw.get("items", []):
            if not isinstance(entry, dict):
                continue
            active = str(entry.get("state") or "") not in ("done", "error")
            base = posixpath.basename(str(entry.get("target") or ""))
            if active and (base == name or entry.get("label") == name):
                raise ApiError(400, "%s is still in the PS5 installer queue. Wait for it to finish." % name)

        def chunks():
            remaining = length
            while remaining > 0:
                try:
                    chunk = self.rfile.read(min(512 * 1024, remaining))
                except OSError as exc:
                    raise pkg.PkgError("The upload from your browser was cut short. [%s]" % exc)
                if not chunk:
                    raise pkg.PkgError("The upload from your browser was cut short.")
                remaining -= len(chunk)
                yield chunk

        state = pkg.upload(cfg, name, length, chunks())
        message = "%s (%s) sent to the PS5 package installer." % (name, format_size(length))
        history.add("pkg", name, size=length, message=message)
        return self.send_json(200, {"ok": True, "message": message, "state": state})

    # -- homebrew guide extras: PKG picker, file preview, folder zip ----------

    def api_pkg_pick(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        found = []
        with ftpclient.PS5FTP(cfg) as client:
            for folder in ("/data/nexHEN/pkgs", "/mnt/usb0"):
                try:
                    entries = client.listdir(folder)
                except ftpclient.FTPError:
                    continue
                for entry in entries:
                    if not entry["dir"] and entry["name"].lower().endswith(".pkg"):
                        found.append({
                            "path": entry["path"], "name": entry["name"],
                            "size": entry["size"], "folder": folder,
                        })
        found.sort(key=lambda entry: entry["name"].lower())
        return self.send_json(200, {"ok": True, "files": found[:200]})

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
                if ext in IMAGE_PREVIEW_TYPES:
                    if query.get("raw", ["0"])[0] == "1":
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

    def games_host_port(self, cfg=None):
        cfg = cfg or settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            return "", None
        return host, dumper.find(host, dumper.cached_port(host))

    def api_games(self, query):
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        scan = query.get("scan", ["0"])[0] == "1"
        out = {
            "ok": True, "host": host,
            "dumper": {
                "online": False, "port": None, "openUrl": "", "canLaunch": False,
                "needsCode": False, "error": "", "config": {}, "configPath": "",
                "configOnConsole": False,
            },
            "titles": [], "targets": [], "running": [], "dumps": [], "dumpsError": "",
            "dumpsSource": "", "ftpError": "", "consoleListed": False, "shadowMount": False,
            "job": None, "queue": None, "move": None, "busy": False,
            "log": {"lines": [], "seq": 0},
            "copy": dumper.copy_status(), "pcDumps": dumper.list_pc_dumps(),
            "freeBytes": disk_free(), "dumpsDir": settings.DUMPS_DIR,
        }
        if not host:
            return self.send_json(200, out)

        def offline_dumps():
            found, error = dumper.scan_dumps(cfg, force=scan)
            out["dumps"] = found
            out["dumpsSource"] = "ftp"
            out["ftpError"] = error or ""

        port = dumper.find(host, dumper.cached_port(host))
        if not port:
            offline_dumps()
            return self.send_json(200, out)
        out["dumper"].update({
            "online": True, "port": port, "openUrl": "http://%s:%d/" % (host, port),
        })
        try:
            st = dumper.get_status(host, port)
        except dumper.DumperError as exc:
            out["dumper"].update({"online": False, "port": None, "openUrl": "", "error": str(exc)})
            dumper.forget_port(host)
            offline_dumps()
            return self.send_json(200, out)
        job = st.get("job")
        queue = st.get("queue")
        move = st.get("move")
        out["job"] = job if isinstance(job, dict) else None
        out["queue"] = queue if isinstance(queue, dict) else None
        out["move"] = move if isinstance(move, dict) else None
        out["busy"] = bool(st.get("busy"))
        log = st.get("log")
        out["log"] = log if isinstance(log, dict) else {"lines": [], "seq": 0}

        try:
            lib = dumper.get_library(host, port)
        except dumper.DumperError as exc:
            lib = {}
            out["dumper"]["error"] = str(exc)
        try:
            dev = dumper.get_devices(host, port)
        except dumper.DumperError:
            dev = {}

        titles = []
        running = []
        for entry in lib.get("titles") or []:
            if not isinstance(entry, dict):
                continue
            tid = str(entry.get("titleId") or "").strip()
            if not tid:
                continue
            item = {
                "titleId": tid,
                "title": str(entry.get("title") or tid),
                "version": str(entry.get("version") or ""),
                "isPs4": bool(entry.get("isPs4")),
                "media": str(entry.get("media") or ""),
                "discIn": bool(entry.get("discIn")),
                "isRunning": bool(entry.get("isRunning")),
                "hasIcon": bool(entry.get("hasIcon")),
                "installed": int(entry.get("installed") or 0),
                "installing": bool(entry.get("installing")),
                "addcont": len(entry.get("addcont") or []),
                "mountedFrom": str(entry.get("mountedFrom") or ""),
            }
            if item["isRunning"]:
                running.append(tid)
            titles.append(item)
        out["titles"] = titles
        out["running"] = running
        out["dumper"]["canLaunch"] = bool(lib.get("canLaunch"))

        targets = []
        for target in dev.get("targets") or []:
            if not isinstance(target, dict):
                continue
            try:
                mount = dumper.safe_mount(str(target.get("mount") or ""))
            except dumper.DumperError:
                continue
            targets.append({
                "mount": mount,
                "fs": str(target.get("fs") or ""),
                "writable": bool(target.get("writable")),
                "internal": bool(target.get("internal")),
                "totalBytes": int(target.get("totalBytes") or 0),
                "freeBytes": int(target.get("freeBytes") or 0),
            })
        out["targets"] = targets
        if isinstance(dev.get("config"), dict):
            out["dumper"]["config"] = dev["config"]
        out["dumper"]["configPath"] = str(dev.get("configPath") or "")
        out["dumper"]["configOnConsole"] = bool(dev.get("configOnConsole"))

        token = ""
        needs_code = False
        try:
            token = dumper.ensure_token(host, port, cfg)
        except dumper.DumperError as exc:
            if exc.code == "needs_code":
                needs_code = True
            out["dumper"]["error"] = str(exc)

        # A cached token can go stale when the payload restarts or its code changes.
        # When the dumps listing does not unlock console storage (or is refused),
        # drop the token and get a fresh one once.
        raw = None
        for attempt in (0, 1):
            try:
                got = dumper.get_dumps(host, port, token)
            except dumper.DumperError as exc:
                out["dumpsError"] = str(exc)
                got = None
                refresh = exc.status in (401, 403)
            else:
                out["dumpsError"] = ""
                raw = got
                refresh = not got.get("consoleListed")
            if not refresh or attempt == 1 or needs_code:
                break
            dumper.forget_token(host, port)
            token = ""
            try:
                token = dumper.ensure_token(host, port, cfg, force=True)
            except dumper.DumperError as exc:
                if exc.code == "needs_code":
                    needs_code = True
                out["dumper"]["error"] = str(exc)
                break
        if needs_code:
            out["dumper"]["needsCode"] = True
        if raw is not None:
            out["consoleListed"] = bool(raw.get("consoleListed"))
            out["shadowMount"] = bool(raw.get("shadowMountRunning"))
            found = []
            for entry in raw.get("dumps") or []:
                if not isinstance(entry, dict):
                    continue
                try:
                    folder = dumper.safe_folder(str(entry.get("folder") or ""))
                    remote = dumper.remote_path(str(entry.get("mount") or ""), str(entry.get("dir") or ""), folder)
                except dumper.DumperError:
                    continue
                found.append({
                    "mount": str(entry.get("mount") or ""),
                    "dir": str(entry.get("dir") or ""),
                    "folder": folder,
                    "titleId": str(entry.get("titleId") or ""),
                    "title": str(entry.get("title") or folder),
                    "state": str(entry.get("state") or ""),
                    "internal": bool(entry.get("internal")),
                    "inUse": bool(entry.get("inUse")),
                    "bytes": int(entry.get("bytes") or 0),
                    "remote": remote,
                    "onPc": os.path.isdir(os.path.join(settings.DUMPS_DIR, folder)),
                    "isDlc": dumper.is_dlc_folder(folder),
                    "kind": "dlc" if dumper.is_dlc_folder(folder) else "game",
                    "source": "dumper",
                })
            out["dumps"] = found
            out["dumpsSource"] = "dumper"
        return self.send_json(200, out)

    def api_games_start_dumper(self):
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        port = dumper.find(host, dumper.cached_port(host))
        if port:
            return self.send_json(200, {
                "ok": True, "already": True,
                "message": "The App Dumper is already running on the PS5 (port %d)." % port,
            })
        out = self.store_install("ps5-app-dumper", "run")
        message = "%s The web page takes a few seconds to start." % out.get("message", "Sent the App Dumper to the PS5.")
        return self.send_json(200, {"ok": True, "message": message})

    def api_games_unlock(self):
        body = self.read_json()
        code = str(body.get("code") or "").strip()
        cfg = settings.load()
        host, port = self.games_host_port(cfg)
        if not port:
            raise ApiError(400, "The App Dumper is not running on the PS5.")
        try:
            dumper.unlock_with_code(host, port, code)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {
            "ok": True, "message": "Access code accepted. The App Dumper is unlocked for this session.",
        })

    def api_games_show_code(self):
        cfg = settings.load()
        host, port = self.games_host_port(cfg)
        if not port:
            raise ApiError(400, "The App Dumper is not running on the PS5.")
        try:
            dumper.show_code(host, port)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {
            "ok": True,
            "message": "Look at the PS5 screen: the App Dumper shows the access code there for a few seconds.",
        })

    def api_games_dump(self):
        body = self.read_json()
        raw_ids = body.get("titleIds")
        if isinstance(raw_ids, list):
            ids = [str(item or "").strip() for item in raw_ids]
        else:
            ids = [str(body.get("titleId") or "").strip()]
        ids = list(dict.fromkeys([item for item in ids if item]))
        if not ids:
            raise ApiError(400, "Pick a game to dump.")
        if len(ids) > 64:
            raise ApiError(400, "A queue holds at most 64 titles.")
        for item in ids:
            if not dumper.TITLE_RE.match(item):
                raise ApiError(400, "The title ID %s is not valid." % item)
        try:
            target = dumper.safe_mount(str(body.get("target") or ""))
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc) + " Pick a destination on the PS5.")
        overwrite = bool(body.get("overwrite"))
        launch = body.get("launch", True) is not False
        cfg = settings.load()
        host, port = self.games_host_port(cfg)
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        if not port:
            raise ApiError(400, "The App Dumper is not running on the PS5. Press Start App Dumper first.")
        try:
            lib = dumper.get_library(host, port)
            dev = dumper.get_devices(host, port)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        titles = {str(t.get("titleId")): t for t in (lib.get("titles") or []) if isinstance(t, dict)}
        unknown = [item for item in ids if item not in titles]
        if unknown:
            raise ApiError(400, "%s is not installed on the PS5 now." % unknown[0])
        for item in ids:
            mounted_from = str(titles[item].get("mountedFrom") or "").strip()
            if mounted_from:
                raise ApiError(
                    400,
                    "%s runs from a folder on the PS5 (%s), not from its installed package. "
                    "There is nothing to dump. Close ShadowMountPlus or move that dump away first."
                    % (titles[item].get("title") or item, mounted_from),
                )
        match = next(
            (t for t in (dev.get("targets") or []) if isinstance(t, dict) and str(t.get("mount") or "") == target),
            None,
        )
        if match is None:
            raise ApiError(400, "That destination is not on the PS5 now. Pick another one.")
        if not match.get("writable"):
            raise ApiError(400, "That destination cannot be written to. Pick another one.")
        label = "console storage" if match.get("internal") else "the USB drive (%s)" % target
        names = ", ".join(str(titles[item].get("title") or item) for item in ids[:3])
        if len(ids) > 3:
            names += " and %d more" % (len(ids) - 3)

        if len(ids) == 1 and titles[ids[0]].get("isRunning"):
            app_dir = next(
                (str(a.get("dir")) for a in (dev.get("apps") or [])
                 if isinstance(a, dict) and a.get("titleId") == ids[0] and a.get("dir")),
                "",
            )
            if app_dir:
                try:
                    dumper.start_dump(host, port, cfg, app_dir, target, overwrite)
                except dumper.DumperError as exc:
                    if exc.status == 409 and exc.body.get("exists"):
                        raise ApiError(409, str(exc), extra={"exists": True})
                    raise ApiError(400, str(exc))
                message = "Dumping %s to %s on the PS5." % (names, label)
                return self.send_json(200, {"ok": True, "mode": "dump", "message": message})

        if not launch:
            raise ApiError(400, "Start %s on the PS5 first, then press Dump again." % names)
        if not lib.get("canLaunch"):
            raise ApiError(
                400,
                "The App Dumper cannot start titles on this console build. Start %s on the PS5, then press Dump again."
                % names,
            )
        discs = [item for item in ids if str(titles[item].get("media") or "") == "disc"]
        try:
            dumper.start_queue(host, port, cfg, ids, discs, target, replace=overwrite)
        except dumper.DumperError as exc:
            raise ApiError(409 if exc.status == 409 else 400, str(exc))
        if len(ids) == 1:
            message = (
                "Started the dump of %s to %s. The App Dumper starts the game, waits for it to load, then dumps it."
                % (names, label)
            )
        else:
            message = (
                "Started a queue of %d titles to %s. The App Dumper starts and dumps each game in turn. "
                "Keep the PS5 on." % (len(ids), label)
            )
        return self.send_json(200, {"ok": True, "mode": "queue", "message": message})

    def api_games_abort(self):
        cfg = settings.load()
        host, port = self.games_host_port(cfg)
        if not port:
            raise ApiError(400, "The App Dumper is not running on the PS5.")
        try:
            dumper.abort(host, port, cfg)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {
            "ok": True,
            "message": "Stopping the dump. What was copied so far stays on the PS5 as an unfinished dump.",
        })

    def api_games_queue(self, action):
        cfg = settings.load()
        host, port = self.games_host_port(cfg)
        if not port:
            raise ApiError(400, "The App Dumper is not running on the PS5.")
        try:
            if action == "skip":
                dumper.queue_skip(host, port, cfg)
                return self.send_json(200, {"ok": True, "message": "Skipping the current title in the queue."})
            dumper.queue_clear(host, port, cfg)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {"ok": True, "message": "The finished queue is cleared."})

    def title_copy_items(self, cfg, title_id):
        """Return (items, source) for all finished dump folders (game + DLC) of one title on the PS5."""
        host, port = self.games_host_port(cfg)
        if port:
            raw = None
            token = ""
            try:
                token = dumper.ensure_token(host, port, cfg)
            except dumper.DumperError:
                token = ""
            try:
                raw = dumper.get_dumps(host, port, token)
                if not raw.get("consoleListed"):
                    # A new token lists dumps in console storage too.
                    dumper.forget_token(host, port)
                    token = dumper.ensure_token(host, port, cfg, force=True)
                    raw = dumper.get_dumps(host, port, token)
            except dumper.DumperError:
                raw = None
            if isinstance(raw, dict):
                items = []
                for entry in raw.get("dumps") or []:
                    if not isinstance(entry, dict):
                        continue
                    folder = str(entry.get("folder") or "")
                    if (dumper.folder_title_id(folder) or str(entry.get("titleId") or "")) != title_id:
                        continue
                    if entry.get("inUse") or str(entry.get("state") or "").lower() not in ("", "done"):
                        continue
                    try:
                        mount = dumper.safe_mount(str(entry.get("mount") or ""))
                        rel = dumper.safe_rel(str(entry.get("dir") or ""))
                        folder = dumper.safe_folder(folder)
                    except dumper.DumperError:
                        continue
                    items.append({
                        "mount": mount, "dir": rel, "folder": folder,
                        "title": str(entry.get("title") or folder),
                        "kind": "dlc" if dumper.is_dlc_folder(folder) else "game",
                        "bytes": int(entry.get("bytes") or 0),
                    })
                return items, "dumper"
        found, error = dumper.scan_dumps(cfg, force=True)
        if error and not found:
            raise ApiError(400, error)
        items = []
        for entry in found:
            folder = str(entry.get("folder") or "")
            if (dumper.folder_title_id(folder) or str(entry.get("titleId") or "")) != title_id:
                continue
            if entry.get("inUse") or str(entry.get("state") or "").lower() not in ("", "done"):
                continue
            items.append({
                "mount": str(entry.get("mount") or ""), "dir": str(entry.get("dir") or ""),
                "folder": folder, "title": str(entry.get("title") or folder),
                "kind": "dlc" if entry.get("isDlc") else "game",
                "bytes": int(entry.get("bytes") or 0),
            })
        return items, "ftp"

    def api_games_copy_start(self):
        """Save a whole title to this PC: the game folder and all its DLC dump folders."""
        body = self.read_json()
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        title_id = str(body.get("titleId") or "").strip()
        if title_id and not dumper.TITLE_RE.match(title_id):
            raise ApiError(400, "The title ID %s is not valid." % title_id)
        title = str(body.get("title") or "").strip()
        raw_folders = body.get("folders")
        if isinstance(raw_folders, list) and raw_folders:
            items = [entry for entry in raw_folders if isinstance(entry, dict)]
        elif title_id:
            items, _source = self.title_copy_items(cfg, title_id)
            if not items:
                raise ApiError(400, "No finished dump folders for this title are on the PS5 now.")
        else:
            raise ApiError(400, "Pick a game to copy.")
        if title_id:
            # One click copies the game and its DLC folders together: keep only this title.
            own = [entry for entry in items if dumper.folder_title_id(str(entry.get("folder") or "")) == title_id]
            if own:
                items = own
        if not items:
            raise ApiError(400, "Pick a game to copy.")
        if not title:
            game = next((entry for entry in items if not dumper.is_dlc_folder(str(entry.get("folder") or ""))), items[0])
            title = str(game.get("title") or game.get("folder") or title_id)
        try:
            dumper.start_copy(cfg, items, title=title)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        status = dumper.copy_status()
        dlc = sum(1 for entry in items if entry.get("kind") == "dlc" or dumper.is_dlc_folder(str(entry.get("folder") or "")))
        extra = (" with %d DLC folder%s" % (dlc, "" if dlc == 1 else "s")) if dlc else ""
        return self.send_json(200, {
            "ok": True, "copy": status,
            "message": "Copy started: %s%s. Watch the progress on this page." % (title, extra),
        })

    def api_games_restore_targets(self):
        """Drives on the PS5 that a PC dump can be copied to (App Dumper targets, or FTP mounts)."""
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        port = dumper.find(host, dumper.cached_port(host))
        if port:
            try:
                dev = dumper.get_devices(host, port)
            except dumper.DumperError:
                dev = {}
            targets = []
            for target in dev.get("targets") or []:
                if not isinstance(target, dict) or not target.get("writable"):
                    continue
                try:
                    mount = dumper.safe_mount(str(target.get("mount") or ""))
                except dumper.DumperError:
                    continue
                targets.append({
                    "mount": mount, "fs": str(target.get("fs") or ""),
                    "internal": bool(target.get("internal")),
                    "totalBytes": int(target.get("totalBytes") or 0),
                    "freeBytes": int(target.get("freeBytes") or 0),
                })
            if targets:
                return self.send_json(200, {"ok": True, "targets": targets, "source": "dumper"})
        targets = dumper.restore_targets_ftp(cfg)
        if not targets:
            raise ApiError(400, "Cannot find a drive on the PS5. Check that the PS5 is on and FTP is on in nexHEN.")
        for target in targets:
            if target["internal"]:
                target["fs"] = "internal"
            else:
                target["fs"] = "usb" if target["mount"].startswith("/mnt/usb") else "ext"
        return self.send_json(200, {"ok": True, "targets": targets, "source": "ftp"})

    def api_games_restore(self):
        """Copy a dump on this PC (the game and its DLC folders) back to the PS5."""
        body = self.read_json()
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        try:
            folder = dumper.safe_folder(str(body.get("folder") or "").strip())
            mount = dumper.safe_mount(str(body.get("mount") or ""))
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        overwrite = bool(body.get("overwrite"))
        pc = {item["folder"]: item for item in dumper.list_pc_dumps(force=True)}
        if folder not in pc:
            raise ApiError(400, "The dump folder %s is not on this PC." % folder)
        title_id = dumper.folder_title_id(folder)
        if title_id:
            # Copy the game and all its DLC folders together.
            group = [item for item in pc.values() if item.get("valid") and item.get("titleId") == title_id]
        else:
            group = [pc[folder]]
        group.sort(key=lambda item: (item.get("kind") == "dlc", item["folder"].lower()))
        title = str(body.get("title") or "").strip()
        if not title:
            game = next((item for item in group if item.get("kind") != "dlc"), group[0])
            title = str(game.get("infoTitle") or game["folder"])
        items = [
            {"folder": item["folder"], "title": str(item.get("infoTitle") or item["folder"]),
             "kind": item.get("kind") or "game"}
            for item in group
        ]
        status = dumper.copy_status()
        if status.get("active"):
            raise ApiError(
                400, "A copy is already running (%s). Wait for it to finish or cancel it first."
                % (status.get("folder") or "a dump")
            )
        # Free space is known when the App Dumper is on; FTP mounts do not report it.
        internal = mount == "/data"
        free = None
        port = dumper.find(host, dumper.cached_port(host))
        if port:
            try:
                dev = dumper.get_devices(host, port)
            except dumper.DumperError:
                dev = {}
            match = next(
                (t for t in (dev.get("targets") or []) if isinstance(t, dict) and str(t.get("mount") or "") == mount),
                None,
            )
            if match is None and dev.get("targets"):
                raise ApiError(400, "That drive is not on the PS5 now. Pick another one.")
            if match is not None:
                if not match.get("writable"):
                    raise ApiError(400, "That drive cannot be written to. Pick another one.")
                try:
                    free = int(match.get("freeBytes") or 0)
                except (TypeError, ValueError):
                    free = 0
                internal = bool(match.get("internal"))
        needed = sum(int(item.get("bytes") or 0) for item in group)
        reserve = 512 * 1024 * 1024
        if free is not None and free > 0 and needed > 0 and free < needed + reserve:
            raise ApiError(
                400,
                "The PS5 drive does not have enough free space. %s is needed and %s is free."
                % (format_size(needed), format_size(free)),
            )
        existing = []
        try:
            with ftpclient.PS5FTP(cfg) as client:
                for item in items:
                    remote = dumper.upload_remote(mount, item["folder"])
                    if dumper.remote_dir_exists(client, remote):
                        existing.append({"folder": item["folder"], "remote": remote, "kind": item["kind"]})
        except ftpclient.FTPError as exc:
            raise ApiError(400, "Cannot use the FTP server on the PS5. %s" % exc)
        if existing and not overwrite:
            names = ", ".join(entry["remote"] for entry in existing[:3])
            if len(existing) > 3:
                names += " and %d more" % (len(existing) - 3)
            raise ApiError(
                409,
                "%s already on the PS5 (%s). Press Copy to PS5 again to replace %s. "
                "Files with the same size on the PS5 are kept." % (
                    "These folders are" if len(existing) > 1 else "This folder is", names,
                    "them" if len(existing) > 1 else "it",
                ),
                extra={"exists": True, "existing": existing},
            )
        try:
            dumper.start_upload(cfg, items, title=title, mount=mount, overwrite=overwrite)
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        status = dumper.copy_status()
        count = status.get("folderCount") or len(items)
        dlc = sum(1 for item in items if item["kind"] == "dlc")
        extra = (" with %d DLC folder%s" % (dlc, "" if dlc == 1 else "s")) if dlc else ""
        return self.send_json(200, {
            "ok": True, "copy": status,
            "message": "Copy to the PS5 started: %s%s. Watch the progress on this page." % (title, extra),
            "folderCount": count,
        })

    def api_games_copy_status(self):
        return self.send_json(200, {
            "ok": True, "copy": dumper.copy_status(),
            "pcDumps": dumper.list_pc_dumps(), "freeBytes": disk_free(),
        })

    def api_games_copy_cancel(self):
        status = dumper.cancel_copy()
        message = "Stopping the copy..." if status.get("active") else "No copy is running."
        return self.send_json(200, {"ok": True, "copy": status, "message": message})

    def api_games_pc_delete(self):
        body = self.read_json()
        raw = body.get("folders")
        if isinstance(raw, list) and raw:
            folders = [str(item or "").strip() for item in raw]
        else:
            folders = [str(body.get("folder") or "").strip()]
        folders = list(dict.fromkeys([item for item in folders if item]))
        if not folders:
            raise ApiError(400, "Pick a dump folder to remove.")
        if len(folders) > dumper.MAX_COPY_FOLDERS:
            raise ApiError(400, "Too many folders for one remove.")
        done = []
        try:
            for folder in folders:
                name = dumper.safe_folder(folder)
                dumper.delete_pc_dump(name)
                done.append(name)
        except dumper.DumperError as exc:
            if done:
                raise ApiError(400, "%s (Removed before the error: %s.)" % (exc, ", ".join(done)))
            raise ApiError(400, str(exc))
        if len(done) == 1:
            message = "Removed %s from this PC." % done[0]
        else:
            message = "Removed %d dump folders from this PC." % len(done)
        return self.send_json(200, {
            "ok": True, "pcDumps": dumper.list_pc_dumps(force=True), "message": message,
        })

    def api_games_open(self):
        body = self.read_json()
        try:
            dumper.open_folder(str(body.get("folder") or ""))
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, {"ok": True})

    def api_games_icon(self, query):
        title = str(query.get("title", [""])[0] or "").strip()
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        port = dumper.cached_port(host) if host else None
        if not TITLE_ID_RE.match(title) or not port:
            raise ApiError(404, "No icon.")
        data = dumper.fetch_icon(host, port, title)
        if not data:
            raise ApiError(404, "No icon.")
        self.send_bytes(200, data, "image/png", cache="private, max-age=600")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prospero Studio - a PC-side manager for a jailbroken PS5.")
    parser.add_argument("--bind", default="127.0.0.1", help="Local address to listen on (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765, help="Local port for the web interface (default: 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the web interface in your browser.")
    args = parser.parse_args(argv)

    settings.ensure_dirs()
    try:
        server = StudioServer((args.bind, args.port), Handler)
    except OSError as exc:
        print("Cannot listen on %s:%d. %s" % (args.bind, args.port, exc), file=sys.stderr)
        print("The port may be in use. Try another port: python app.py --port 9000", file=sys.stderr)
        return 1
    allowed = {"127.0.0.1", "localhost", "::1"}
    bind_name = (args.bind or "").strip().lower().strip("[]")
    if bind_name and bind_name not in ("0.0.0.0", "::"):
        allowed.add(bind_name)
    server.allowed_hosts = allowed
    shown_host = "127.0.0.1" if args.bind in ("0.0.0.0", "127.0.0.1") else args.bind
    url = "http://%s:%d/" % (shown_host, args.port)
    print("Prospero Studio is running at %s" % url, flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        try:
            autoloader.host_stop()
        except Exception:
            pass
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
