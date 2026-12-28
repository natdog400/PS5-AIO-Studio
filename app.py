#!/usr/bin/env python3
"""PS5-AIO-Studio - a PC-side manager for a jailbroken PS5.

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
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ps5link import (
    __version__, appupdate, appusb, autoloader, cheats, cleanup, console, debugger, discover, dlcemu, dumpcheck, dumpcompare, dumper, elnino, firmware, forge, ftpclient, guidemeta, hello, henconfig, hens, hexview,
    history, klog, linkcheck, livecheats, media, mediapreview, monitor, nexhen, patches, payloadmeta, payloads, pkg, playtime, ports, remotecatalog, savebulk, saves, selfupdate, selftest, services,
    settings, shell, snapshots, store, telemetry, trophies, usbcopy,
)

ROOT = settings.ROOT
WEB_DIR = os.path.join(ROOT, "web")
TITLE_ID_RE = re.compile(r"^[A-Z]{4}\d{5}$")
UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{16,64}$")
ARCHIVE_EXTS = (".zip", ".7z", ".rar")
UPLOAD_CHUNK_MAX = 16 * 1024 * 1024
_backup_delete_lock = threading.Lock()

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
    payloadmeta.annotate(files)
    return files


API_ERRORS = (
    ftpclient.FTPError, payloads.PayloadError, pkg.PkgError, store.StoreError,
    shell.ShellError, nexhen.NexhenError, hens.HensError, autoloader.AutoloaderError, dumper.DumperError,
    saves.SavesError, media.MediaError, monitor.MonitorError, dumpcheck.DumpCheckError,
    services.ServiceError, snapshots.SnapshotError, appupdate.AppUpdateError,
    usbcopy.UsbCopyError, dumpcompare.DumpCompareError, remotecatalog.RemoteCatalogError,
    appusb.AppUsbError, hello.HelloError, cheats.CheatsError, elnino.ElninoError,
    firmware.FirmwareError, patches.PatchesError, henconfig.HenConfigError, dlcemu.DlcemuError,
    ports.PortsError, savebulk.SaveBulkError, debugger.DebuggerError, livecheats.LiveCheatsError,
    trophies.TrophiesError, playtime.PlaytimeError, telemetry.TelemetryError,
    selfupdate.SelfUpdateError,
)


def disk_free():
    try:
        return shutil.disk_usage(settings.DUMPS_DIR).free
    except OSError:
        return 0


class Handler(BaseHTTPRequestHandler):
    server_version = "PS5AIOStudio/" + __version__

    def log_message(self, fmt, *args):
        # A windowed .exe has no console, so sys.stderr is None there.
        stream = sys.stderr
        if stream is None:
            return
        try:
            stream.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))
        except (OSError, ValueError):
            pass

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

    def send_media_file(self, local_path, ctype, cache="no-store", name=None):
        """Send a local preview file. Supports one Range (bytes=) for video seeking."""
        size = os.path.getsize(local_path)
        start, end, status = 0, size - 1, 200
        rng = (self.headers.get("Range") or "").strip()
        match = re.match(r"^bytes=(\d*)-(\d*)$", rng) if rng else None
        if match and size > 0 and (match.group(1) or match.group(2)):
            try:
                if match.group(1) == "":
                    start = max(0, size - int(match.group(2)))
                else:
                    start = int(match.group(1))
                    end = int(match.group(2)) if match.group(2) else size - 1
                end = min(end, size - 1)
            except ValueError:
                start, end = 0, size - 1
            else:
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Cache-Control", cache)
        if name:
            safe = name.replace('"', "").replace("\r", "").replace("\n", "")
            self.send_header("Content-Disposition", 'inline; filename="%s"' % safe)
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(local_path, "rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = f.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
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

    def require_app_header(self):
        """GET routes that change the PS5 state need the app header too (no bare link or image)."""
        if self.headers.get("X-Studio") != "1":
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
                return self.send_json(200, dict(settings.load(), version=__version__))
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
            if route == "/api/files/hex":
                return self.api_file_hex(query)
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
            if route == "/api/store/custom/export":
                return self.send_json(200, store.export_custom_items())
            if route == "/api/store/backups":
                return self.api_store_backups()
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
            if route == "/api/hen/options":
                return self.send_json(200, nexhen.get_options(settings.load()))
            if route == "/api/hen/payloads":
                return self.send_json(200, nexhen.list_payloads(settings.load()))
            if route == "/api/hen/plugins":
                return self.send_json(200, services.plugins_list(settings.load()))
            if route == "/api/hen/plugins/nex":
                return self.send_json(200, nexhen.list_plugins(settings.load()))
            if route == "/api/hen/detect":
                return self.send_json(200, hens.detect(settings.load()))
            if route == "/api/hen/etahen":
                return self.send_json(200, henconfig.read(settings.load(), "etahen"))
            if route == "/api/hen/onionhen":
                return self.send_json(200, henconfig.read(settings.load(), "onionhen"))
            if route == "/api/hen/etahen/plugins":
                return self.send_json(200, henconfig.plugins(settings.load(), "etahen"))
            if route == "/api/hen/onionhen/plugins":
                return self.send_json(200, henconfig.plugins(settings.load(), "onionhen"))
            if route == "/api/dlcemu":
                return self.send_json(200, dlcemu.list_dlc(settings.load(), query.get("game", [""])[0]))
            if route == "/api/hen/snapshots":
                hen = str(query.get("hen", ["nexhen"])[0] or "nexhen").strip().lower()
                return self.send_json(200, {"ok": True, "hen": hen, "snapshots": snapshots.list_snapshots(hen)})
            if route == "/api/saves/bulk/job":
                return self.send_json(200, {"ok": True, "job": savebulk.job_status()})
            if route == "/api/debugger":
                return self.send_json(200, debugger.info(settings.load()))
            if route == "/api/livecheats/status":
                return self.send_json(200, livecheats.status(settings.load()))
            if route in ("/metrics", "/api/telemetry/prometheus"):
                try:
                    hours = float(query.get("hours", ["24"])[0])
                except (TypeError, ValueError):
                    hours = 24.0
                text = telemetry.prometheus(hours)
                return self.send_bytes(200, text.encode("utf-8"), "text/plain; version=0.0.4; charset=utf-8")
            if route == "/api/telemetry":
                try:
                    hours = float(query.get("hours", ["6"])[0])
                except (TypeError, ValueError):
                    hours = 6.0
                return self.send_json(200, telemetry.history(hours))
            if route == "/api/playtime":
                return self.send_json(200, playtime.status())
            if route == "/api/playtime/history":
                return self.send_json(200, playtime.history())
            if route == "/api/trophies":
                return self.send_json(200, trophies.backups())
            if route == "/api/app/update":
                return self.send_json(200, appupdate.latest_release(
                    refresh=query.get("refresh", ["0"])[0] == "1"
                ))
            if route == "/api/app/self-update":
                return self.send_json(200, {
                    "ok": True, "job": selfupdate.status(),
                    "can_self_update": bool(selfupdate.current_exe()),
                })
            if route == "/api/usb/drives":
                return self.send_json(200, {"ok": True, **usbcopy.list_drives(settings.load())})
            if route == "/api/usb/copy/job":
                return self.send_json(200, {"ok": True, "job": usbcopy.job_status()})
            if route == "/api/apps/usb":
                mount = str(query.get("mount", [""])[0] or "").strip()
                return self.send_json(200, {"ok": True, **appusb.overview(settings.load(), mount)})
            if route == "/api/apps/usb/job":
                return self.send_json(200, {"ok": True, "job": appusb.job_status()})
            if route == "/api/settings/export":
                return self.send_json(200, settings.export_settings())
            if route == "/api/services":
                return self.api_services()
            if route == "/api/shadowmount/log":
                kind = "kernel" if query.get("kind", ["debug"])[0] == "kernel" else "debug"
                return self.send_json(200, {"ok": True, "kind": kind, "text": services.sm_log(settings.load(), kind)})
            if route == "/api/nanodns":
                return self.send_json(200, services.nanodns_read(settings.load()))
            if route == "/api/store/installs":
                return self.send_json(200, {"ok": True, "items": store.list_installs(query.get("id", [""])[0])})
            if route == "/api/consoles":
                current = settings.load()
                return self.send_json(200, {
                    "ok": True, "consoles": current.get("consoles") or [], "host": current.get("host") or "",
                })
            if route == "/api/resources":
                items = guidemeta.annotate(store.load_resources())
                return self.send_json(200, {"items": items})
            if route == "/api/catalog/remote":
                return self.api_catalog_remote(query)
            if route == "/api/resources/check":
                items = store.load_resources()
                return self.send_json(200, linkcheck.check_urls([item.get("url") for item in items]))
            if route == "/api/autoloader/info":
                return self.send_json(200, autoloader.latest())
            if route == "/api/autoloader/host":
                return self.send_json(200, autoloader.host_status())
            if route == "/api/autoloader/autoload":
                return self.send_json(200, autoloader.get_autoload(settings.load()))
            if route == "/api/elnino/info":
                return self.send_json(200, elnino.info())
            if route == "/api/elnino/host":
                return self.send_json(200, elnino.host_status())
            if route == "/api/firmware":
                return self.send_json(200, firmware.detect(settings.load()))
            if route == "/api/autoloader/package":
                cfg = settings.load()
                return self.send_json(200, autoloader.package_plan(cfg, cfg.get("autoload_package", True)))
            if route == "/api/patches/index":
                result = patches.load_index(refresh=query.get("refresh", ["0"])[0] == "1")
                result["sources"] = patches.sources()
                return self.send_json(200, result)
            if route == "/api/patches/context":
                return self.send_json(200, patches.context(settings.load()))
            if route == "/api/patches/ps5":
                return self.send_json(200, patches.list_ps5(settings.load()))
            if route == "/api/selftest":
                self.require_app_header()
                return self.send_json(200, selftest.run(settings.load()))
            if route == "/api/selftest/write":
                self.require_app_header()
                return self.send_json(200, selftest.run_safe_write(settings.load()))
            if route == "/api/cheats/index":
                result = cheats.load_index(refresh=query.get("refresh", ["0"])[0] == "1")
                result["sources"] = cheats.sources()
                return self.send_json(200, result)
            if route == "/api/cheats/context":
                return self.send_json(200, cheats.context(settings.load()))
            if route == "/api/cheats/info":
                entry = cheats.find_entry(
                    query.get("source", [""])[0], query.get("format", [""])[0], query.get("file", [""])[0]
                )
                return self.send_json(200, {"ok": True, "info": cheats.info(entry)})
            if route == "/api/cheats/ps5":
                return self.send_json(200, cheats.list_ps5(settings.load()))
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
            if route == "/api/games/check":
                return self.api_games_check_status()
            if route == "/api/games/compare":
                return self.api_games_compare_status()
            if route == "/api/games/forge":
                return self.send_json(200, self.api_games_forge_status())
            if route == "/api/monitor":
                return self.api_monitor()
            if route == "/api/saves":
                return self.api_saves()
            if route == "/api/saves/job":
                return self.send_json(200, {"ok": True, "job": saves.job_status()})
            if route == "/api/saves/files":
                return self.api_save_files(query)
            if route == "/api/media":
                return self.api_media(query)
            if route == "/api/launch/titles":
                return self.api_launch_titles()
            if route == "/api/launch/icon":
                return self.api_launch_icon(query)
            if route == "/api/updates":
                return self.api_updates(query)
            if route == "/api/payload-repos":
                return self.api_payload_repos()
            if route == "/api/payload-repos/releases":
                return self.api_payload_repo_releases(query)
            if route == "/api/klog/files":
                return self.api_klog_files()
            if route == "/api/klog/file":
                return self.api_klog_file(query)
            if route == "/api/files/size":
                return self.api_file_size(query)
            if route == "/api/files/upload-status":
                return self.api_upload_status(query)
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
            if route == "/api/settings/import":
                try:
                    cfg = settings.import_settings(self.read_json())
                except ValueError as exc:
                    raise ApiError(400, str(exc))
                return self.send_json(200, cfg)
            if route == "/api/usb/copy":
                return self.send_json(200, {"ok": True, "job": usbcopy.start_copy(settings.load(), self.read_json())})
            if route == "/api/usb/copy/cancel":
                stopped = usbcopy.cancel_job()
                return self.send_json(200, {
                    "ok": True, "job": usbcopy.job_status(),
                    "message": "Stopping the copy..." if stopped else "No USB copy is running.",
                })
            if route == "/api/apps/usb/backup":
                return self.send_json(200, {"ok": True, "job": appusb.start_backup(settings.load(), self.read_json())})
            if route == "/api/apps/usb/restore":
                return self.send_json(200, {"ok": True, "job": appusb.start_restore(settings.load(), self.read_json())})
            if route == "/api/apps/usb/cancel":
                stopped = appusb.cancel_job()
                return self.send_json(200, {
                    "ok": True, "job": appusb.job_status(),
                    "message": "Stopping after the current file..." if stopped else "No app backup job is running.",
                })
            if route == "/api/ftp/find":
                return self.send_json(200, ports.find_ftp(settings.load()))
            if route == "/api/hen/snapshots/save":
                body = self.read_json()
                hen = str(body.get("hen") or "nexhen").strip().lower()
                cfg = settings.load()
                snapshot = snapshots.save_snapshot(cfg, note=str(body.get("note") or ""), hen=hen)
                return self.send_json(200, {"ok": True, "snapshot": snapshot})
            if route == "/api/hen/snapshots/restore":
                body = self.read_json()
                hen = str(body.get("hen") or "nexhen").strip().lower()
                cfg = settings.load()
                if hen == "nexhen":
                    self._nexhen_write_guard(cfg)
                result = snapshots.restore_snapshot(cfg, body.get("id"), hen=hen)
                return self.send_json(200, {"ok": True, **result})
            if route == "/api/hen/snapshots/delete":
                body = self.read_json()
                hen = str(body.get("hen") or "nexhen").strip().lower()
                return self.send_json(200, {"ok": True, **snapshots.delete_snapshot(body.get("id"), hen=hen)})
            if route == "/api/saves/bulk/start":
                body = self.read_json()
                return self.send_json(200, savebulk.start(
                    settings.load(), refresh=body.get("refresh") is True, ids=body.get("ids"),
                ))
            if route == "/api/saves/bulk/cancel":
                stopped = savebulk.cancel()
                return self.send_json(200, {
                    "ok": True, "job": savebulk.job_status(),
                    "message": "Stopping the backup..." if stopped else "No save backup job is running.",
                })
            if route == "/api/livecheats/preview":
                body = self.read_json()
                meta = livecheats.load_file(
                    str(body.get("source") or ""), str(body.get("format") or ""), str(body.get("file") or ""),
                )
                fmt = meta.get("format") or meta.get("fmt") or ""
                cheat = livecheats.parse_cheat(fmt, meta.get("text") or "", meta.get("file") or "")
                mods = [
                    {"index": i, "name": m.get("name") or "", "description": m.get("description") or "",
                     "steps": len(m.get("steps") or [])}
                    for i, m in enumerate(cheat.get("mods") or [])
                ]
                return self.send_json(200, {
                    "ok": True, "format": fmt, "file": meta.get("file") or "",
                    "name": cheat.get("name") or "", "process": cheat.get("process") or "", "mods": mods,
                })
            if route == "/api/livecheats/apply":
                body = self.read_json()
                return self.send_json(200, livecheats.apply(
                    settings.load(), str(body.get("source") or ""), str(body.get("format") or ""),
                    str(body.get("file") or ""), title_id=str(body.get("titleId") or ""),
                    mods=body.get("mods"), enable=body.get("enable") is not False,
                ))
            if route == "/api/livecheats/off":
                body = self.read_json()
                return self.send_json(200, livecheats.disable_all(settings.load(), str(body.get("titleId") or "")))
            if route == "/api/telemetry/sample":
                return self.send_json(200, telemetry.collect(settings.load()))
            if route == "/api/telemetry/clear":
                return self.send_json(200, telemetry.clear())
            if route == "/api/playtime/start":
                body = self.read_json()
                try:
                    interval = int(body.get("interval") or playtime.DEFAULT_INTERVAL)
                except (TypeError, ValueError):
                    interval = playtime.DEFAULT_INTERVAL
                return self.send_json(200, playtime.start(settings.load(), interval))
            if route == "/api/playtime/stop":
                return self.send_json(200, playtime.stop())
            if route == "/api/playtime/reset":
                body = self.read_json()
                return self.send_json(200, playtime.reset(str(body.get("key") or "")))
            if route == "/api/trophies/scan":
                return self.send_json(200, trophies.scan(settings.load()))
            if route == "/api/trophies/backup":
                body = self.read_json()
                return self.send_json(200, trophies.backup(
                    settings.load(), str(body.get("user") or ""), str(body.get("platform") or "")))
            if route == "/api/trophies/delete":
                body = self.read_json()
                return self.send_json(200, trophies.delete_backup(
                    str(body.get("user") or ""), str(body.get("platform") or ""), str(body.get("id") or "")))
            if route == "/api/hen/restart":
                return self.send_json(200, hens.restart(settings.load()))
            if route == "/api/hen/etahen":
                body = self.read_json()
                return self.send_json(200, henconfig.save(settings.load(), "etahen", body.get("changes") or {}))
            if route == "/api/hen/onionhen":
                body = self.read_json()
                return self.send_json(200, henconfig.save(settings.load(), "onionhen", body.get("changes") or {}))
            if route == "/api/dlcemu/prepare":
                body = self.read_json()
                return self.send_json(200, dlcemu.prepare(
                    str(body.get("game") or ""), body.get("dlc"), log=body.get("log") is True,
                ))
            if route == "/api/dlcemu/send":
                body = self.read_json()
                return self.send_json(200, dlcemu.setup(
                    settings.load(), str(body.get("token") or ""), str(body.get("remote") or ""),
                ))
            if route == "/api/cheats/send":
                body = self.read_json()
                result = cheats.send(
                    settings.load(), body.get("files"),
                    title_id=str(body.get("titleId") or ""),
                    installed_version=str(body.get("version") or ""),
                    force=body.get("force") is True,
                )
                for item in result.get("sent") or []:
                    history.add(
                        "cheat", item["file"], size=item["size"], sha256=item["sha256"], target=item["remote"],
                        message="Sent %s (%s) to the PS5 cheats folder for %s." % (
                            item["file"], item["sourceName"], result.get("game") or result.get("titleId")
                        ),
                    )
                return self.send_json(200, result)
            if route == "/api/cheats/delete":
                body = self.read_json()
                return self.send_json(200, cheats.remove(settings.load(), str(body.get("path") or "")))
            if route == "/api/selftest/hello":
                cfg = settings.load()
                result = hello.run_hello(cfg)
                history.add("payload", result["name"], size=result["size"], message=result["message"])
                result["log"] = self._payload_log_tail(cfg)
                return self.send_json(200, result)
            if route == "/api/payloads/upload":
                return self.api_payload_upload(
                    query.get("name", [""])[0], query.get("send", ["0"])[0] == "1"
                )
            if route == "/api/payloads/send":
                return self.api_payload_send()
            if route == "/api/payloads/start":
                return self.api_payload_start()
            if route == "/api/payloads/meta":
                return self.api_payload_meta()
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
            if route == "/api/store/custom/import":
                body = self.read_json()
                return self.send_json(200, store.import_custom_items(body, replace=bool(body.get("replace"))))
            if route == "/api/resources/favorite":
                body = self.read_json()
                guide_id = str(body.get("id") or "").strip().lower()
                if guide_id not in {item.get("id") for item in store.load_resources()}:
                    raise ApiError(404, "Unknown guide entry.")
                try:
                    saved = guidemeta.set_favorite(guide_id, bool(body.get("favorite")))
                except ValueError as exc:
                    raise ApiError(400, str(exc))
                return self.send_json(200, {"ok": True, **saved})
            if route == "/api/store/backups/delete":
                return self.api_store_backups_delete()
            if route == "/api/app/shutdown":
                self.send_json(200, {"ok": True, "message": "PS5-AIO-Studio is stopping."})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if route == "/api/app/self-update":
                body = self.read_json()
                return self.api_app_self_update(body.get("restart", True) is not False)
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
                shell.stop_process(settings.load(), pid, confirm_service=body.get("confirm") is True)
                return self.send_json(200, {"ok": True, "message": "Stop signal sent to PID %s." % int(pid)})
            if route == "/api/shell/run":
                body = self.read_json()
                output = shell.run(settings.load(), str(body.get("command") or ""))
                return self.send_json(200, {"ok": True, "output": output})
            if route == "/api/hen/config":
                body = self.read_json()
                cfg = settings.load()
                self._nexhen_write_guard(cfg)
                result = nexhen.save_services(cfg, body.get("services"))
                return self.send_json(200, result)
            if route == "/api/hen/options":
                body = self.read_json()
                cfg = settings.load()
                self._nexhen_write_guard(cfg)
                return self.send_json(200, nexhen.save_options(cfg, body))
            if route == "/api/hen/payloads":
                body = self.read_json()
                cfg = settings.load()
                self._nexhen_write_guard(cfg)
                result = nexhen.save_payloads(cfg, body.get("entries"))
                return self.send_json(200, result)
            if route == "/api/hen/plugins/nex":
                body = self.read_json()
                cfg = settings.load()
                self._nexhen_write_guard(cfg)
                return self.send_json(200, nexhen.save_plugins(cfg, body.get("entries")))
            if route == "/api/hen/plugins/delete":
                body = self.read_json()
                return self.send_json(200, services.plugin_delete(settings.load(), str(body.get("path") or "")))
            if route == "/api/shadowmount/action":
                return self.api_shadowmount_action()
            if route == "/api/nanodns/save":
                body = self.read_json()
                return self.send_json(200, services.nanodns_save(settings.load(), body.get("text")))
            if route == "/api/store/rollback":
                return self.api_store_rollback()
            if route == "/api/consoles":
                return self.api_consoles()
            if route == "/api/pkg/preflight":
                return self.send_json(200, services.pkg_queue_check(settings.load()))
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
                return self.send_json(200, autoloader.save_autoload(
                    settings.load(), body.get("entries"),
                    destination=body.get("destination") or "ps5", mount=body.get("mount") or "",
                ))
            if route == "/api/elnino/download":
                result = elnino.download()
                history.add(
                    "jailbreak", "ElNino tools", size=result.get("size"),
                    sha256=result.get("sha256"), message=result.get("message"),
                )
                return self.send_json(200, result)
            if route == "/api/elnino/host/start":
                return self.send_json(200, elnino.host_start())
            if route == "/api/elnino/host/stop":
                return self.send_json(200, elnino.host_stop())
            if route == "/api/autoloader/package":
                body = self.read_json()
                enabled = body.get("enabled")
                if not isinstance(enabled, bool):
                    raise ApiError(400, "The autoload package setting must be on or off.")
                cfg = settings.save({"autoload_package": enabled})
                result = autoloader.save_package(cfg, enabled)
                history.add("autoloader", "Autoload package", message=result.get("message"))
                return self.send_json(200, result)
            if route == "/api/patches/send":
                body = self.read_json()
                result = patches.send(
                    settings.load(),
                    str(body.get("source") or ""), str(body.get("file") or ""),
                    str(body.get("titleId") or ""),
                    installed_version=str(body.get("version") or ""),
                    target=str(body.get("target") or "auto"),
                )
                item = result.get("sent") or {}
                history.add(
                    "patch", item.get("file") or "", size=item.get("size"), sha256=item.get("sha256"),
                    target=item.get("remote"), message=result.get("message"),
                )
                return self.send_json(200, result)
            if route == "/api/patches/delete":
                body = self.read_json()
                return self.send_json(200, patches.remove(settings.load(), str(body.get("path") or "")))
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
            if route == "/api/games/dump-dlc":
                return self.api_games_dump_dlc()
            if route == "/api/games/check":
                return self.api_games_check_start()
            if route == "/api/games/check/cancel":
                return self.api_games_check_cancel()
            if route == "/api/games/compare":
                return self.api_games_compare_start()
            if route == "/api/games/compare/cancel":
                return self.api_games_compare_cancel()
            if route == "/api/games/forge/start":
                return self.api_games_forge_start()
            if route == "/api/games/forge/cancel":
                return self.api_games_forge_cancel()
            if route == "/api/monitor/fan":
                return self.api_monitor_fan()
            if route == "/api/monitor/fan/send":
                return self.api_monitor_fan_send()
            if route == "/api/saves/backup":
                return self.api_save_action("backup")
            if route == "/api/saves/restore":
                return self.api_save_action("restore")
            if route == "/api/saves/delete":
                return self.api_save_delete()
            if route == "/api/saves/cancel":
                return self.api_save_cancel()
            if route == "/api/media/delete":
                return self.api_media_delete()
            if route == "/api/launch/start":
                return self.api_launch_start()
            if route == "/api/updates/apply":
                return self.api_updates_apply()
            if route == "/api/payload-repos/custom":
                return self.api_payload_repo_add()
            if route == "/api/payload-repos/custom/delete":
                return self.api_payload_repo_delete()
            if route == "/api/payload-repos/install":
                return self.api_payload_repo_install()
            if route == "/api/klog/save":
                return self.api_klog_save()
            if route == "/api/klog/snapshot":
                return self.api_klog_snapshot()
            if route == "/api/files/upload-chunk":
                return self.api_file_upload_chunk(query)
            if route == "/api/files/upload-finish":
                return self.api_upload_finish_route()
            if route == "/api/files/upload-cancel":
                return self.api_upload_cancel()
            if route == "/api/files/extract":
                return self.api_file_extract()
            if route == "/api/files/bulk":
                return self.api_file_bulk()
            if route == "/api/files/eject":
                return self.api_files_eject()
            if route == "/api/pkg/network":
                return self.api_pkg_network()
            if route == "/api/store/network-app":
                return self.api_store_network_app()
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

    def api_app_self_update(self, restart=True):
        bind, port = self.server.server_address[0], self.server.server_address[1]
        args = ["--run-app"]
        if str(bind).strip("[]") not in ("127.0.0.1", "localhost", "::1"):
            args += ["--bind", str(bind)]
        args += ["--no-browser", "--port", str(port)]
        job = selfupdate.start(args, self._restart_for_update, restart=restart)
        return self.send_json(200, {"ok": True, "job": job, "message": "The update started."})

    def _restart_for_update(self, new_exe, args):
        """Start the downloaded exe, stop this server and exit. Runs in the update thread.

        The server is stopped first, so the new app can take the same port. Then the
        new exe is started and must answer /api/config within 25 seconds. When it does
        not, the old exe is started again so the user still has a running app.
        """
        old_exe = selfupdate.current_exe()
        port = self.server.server_address[1]
        try:
            autoloader.host_stop()
        except Exception:
            pass
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass
        try:
            selfupdate.launch(new_exe, args)
        except Exception:
            if old_exe:
                try:
                    selfupdate.launch(old_exe, args)
                except Exception:
                    pass
            threading.Timer(0.5, os._exit, [0]).start()
            return
        if selfupdate.wait_ready(port, timeout=25):
            threading.Timer(0.5, os._exit, [0]).start()
            return
        # The new exe did not answer. Start the old app again.
        if old_exe:
            try:
                selfupdate.launch(old_exe, args)
            except Exception:
                pass
        threading.Timer(0.5, os._exit, [0]).start()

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
                app_folder, steps, app_info = self.install_app_zip(item, saved_path, cfg, release)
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

    def install_app_zip(self, item, zip_path, cfg, release=None):
        """Install a PS5 app ZIP over FTP. New installs copy to /data/homebrew/<app_id>.

        Updates are safe: the new files go to a staging folder outside /data/homebrew,
        are checked (file count, eboot.bin size and param.json version), then swap in
        with an atomic rename. The old folder moves to a backup folder and is put back
        when anything fails.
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
            removed_backup = False
            refreshed_meta = 0
            extra_copy = ""
            try:
                with ftpclient.PS5FTP(cfg) as client:
                    try:
                        existing = any(e["dir"] and e["name"] == app_id for e in client.listdir(base))
                    except ftpclient.FTPError:
                        existing = False
                    if not existing:
                        count = client.upload_tree(found, remote)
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
                        count = client.upload_tree(found, staged)
                    except ftpclient.FTPError as exc:
                        self._ftp_remove_tree(client, stage_root)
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
                        self._ftp_remove_tree(client, stage_root)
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
                        self._ftp_remove_tree(client, stage_root)
                        raise ApiError(
                            502, "The new files could not be moved into place. The old version was put back. %s" % exc
                        ) from exc
                    self._ftp_remove_tree(client, stage_root)

                    new_raw, _title = self._remote_param_version(client, remote)
                    if param_required and new_raw != local_param:
                        failed = posixpath.join(self.APP_STAGING_ROOT, token + "-failed")
                        try:
                            client.rename(remote, failed)
                            client.rename(backup, remote)
                            self._ftp_remove_tree(client, failed)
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
                        self._ftp_remove_tree(client, backup)
                        removed_backup = True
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
                 if removed_backup else "kept the old version at %s for rollback" % backup),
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
        results = []
        for item in items:
            try:
                result = self.store_install(item["id"], "ps5" if item["scope"] == "ps5" else "library")
                results.append({"key": item["key"], "ok": True, "message": result.get("message") or "Updated."})
            except Exception as exc:
                results.append({"key": item["key"], "ok": False, "message": str(exc)})
        done = sum(1 for row in results if row["ok"])
        failed = len(results) - done
        message = "Updated %d of %d item%s." % (done, len(results), "" if len(results) == 1 else "s")
        if failed:
            message += " %d failed: %s" % (failed, next(row["message"] for row in results if not row["ok"]))
        return self.send_json(200, {
            "ok": True, "updated": done, "failed": failed, "results": results, "message": message,
        })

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

    def api_services(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        return self.send_json(200, {
            "ok": True, "host": cfg["host"],
            "companions": services.probe_companions(cfg),
            "shadowmount": services.sm_overview(cfg),
            "detected": services.detect_payloads(cfg),
        })

    def api_shadowmount_action(self):
        body = self.read_json()
        action = str(body.get("action") or "").strip().lower()
        cfg = settings.load()
        title_id = str(body.get("title_id") or "").strip().upper()
        mode = str(body.get("mode") or "").strip().lower()
        if action == "scan":
            services.sm_scan(cfg)
            message = "ShadowMountPlus started a full scan."
        elif action == "mount":
            services.sm_mount(cfg, title_id, mode)
            message = "Mount request sent for %s." % title_id
        elif action == "unmount":
            services.sm_unmount(cfg, title_id)
            message = "Unmount request sent for %s." % title_id
        elif action == "refresh":
            message = "ShadowMountPlus status refreshed."
        else:
            raise ApiError(400, "Unknown ShadowMountPlus action.")
        return self.send_json(200, {
            "ok": True, "message": message, "shadowmount": services.sm_overview(cfg),
        })

    def api_store_rollback(self):
        body = self.read_json()
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        item = store.get_item(str(body.get("id") or ""))
        if store.is_app(item):
            raise ApiError(
                400,
                "For an app, put the old folder back from Settings (App backups on the PS5) or install "
                "an older version with Versions. This rollback is for ELF payloads.",
            )
        backup_name = str(body.get("backup") or "").strip()
        if (
            not backup_name or backup_name in (".", "..") or "/" in backup_name
            or "\\" in backup_name or "\x00" in backup_name
        ):
            raise ApiError(400, "Pick an old copy from the list.")
        backup_path = os.path.join(settings.BACKUP_DIR, backup_name)
        if not os.path.isfile(backup_path):
            raise ApiError(404, "That old copy is not in data/backups on this PC anymore.")
        record = store.get_install_record(item["id"], backup_name)
        if record is None:
            raise ApiError(404, "That old copy is not in the install history for this item. Open Versions from the item card to see the copies kept for it.")
        asset = str(record.get("backup_asset") or record.get("asset") or "").strip()
        if not asset or asset != os.path.basename(asset) or "\x00" in asset:
            raise ApiError(400, "Cannot tell which file name to put back. Install the current version first, then try again.")
        remote = posixpath.join(ftpclient.norm(item.get("install_dir") or "/data/nexHEN/payloads"), asset)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        current_backup = ""
        with ftpclient.PS5FTP(cfg) as client:
            try:
                entries = client.listdir(posixpath.dirname(remote))
                existing = next((e for e in entries if not e["dir"] and e["name"] == asset), None)
            except ftpclient.FTPError:
                existing = None
            if existing is not None:
                candidate = os.path.join(settings.BACKUP_DIR, "%s-%s" % (stamp, asset))
                bump = 1
                while os.path.exists(candidate):
                    bump += 1
                    candidate = os.path.join(settings.BACKUP_DIR, "%s-%d-%s" % (stamp, bump, asset))
                try:
                    client.download(remote, candidate)
                    current_backup = candidate
                except ftpclient.FTPError:
                    current_backup = ""
            client.upload(backup_path, remote, ensure_parent=True)
        old_tag = str(record.get("backup_tag") or "").strip().replace(" (put back)", "")
        current_tag = str(record.get("tag") or "").strip().replace(" (put back)", "")
        label = ("the old copy " + old_tag) if old_tag else "an old copy"
        message = "%s: put %s back on the PS5 at %s." % (item["name"], label, remote)
        if current_backup:
            message += " The file that was there before is kept in data/backups/%s." % os.path.basename(current_backup)
        try:
            store.record_install(item["id"], {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"), "tag": (old_tag or "old copy") + " (put back)",
                "asset": asset, "sha256": "", "size": os.path.getsize(backup_path), "remote": remote,
                "backup": os.path.basename(current_backup) if current_backup else "",
                "backup_asset": asset if current_backup else "",
                "backup_tag": current_tag if current_backup else "", "mode": "rollback",
            })
        except OSError:
            pass
        history.add("store", item["name"], tag=old_tag or "old copy", mode="ps5", message=message)
        return self.send_json(200, {"ok": True, "message": message, "remote": remote})

    def api_consoles(self):
        body = self.read_json()
        action = str(body.get("action") or "add").strip().lower()
        cfg = settings.load()
        consoles = list(cfg.get("consoles") or [])
        if action == "add":
            host = str(body.get("host") or "").strip() or cfg.get("host") or ""
            if not host or len(host) > 255 or any(ch.isspace() for ch in host):
                raise ApiError(400, "Enter a valid PS5 IP address for the console profile.")
            if any(str(c.get("host") or "").lower() == host.lower() for c in consoles):
                raise ApiError(400, "That console is already in the list.")
            if len(consoles) >= settings.CONSOLE_MAX:
                raise ApiError(400, "You can keep up to %d console profiles." % settings.CONSOLE_MAX)
            name = str(body.get("name") or "").strip()[:40] or host
            consoles.append({"name": name, "host": host})
            cfg = settings.save(dict(cfg, consoles=consoles))
            message = "Saved the console profile %s (%s)." % (name, host)
        elif action == "remove":
            host = str(body.get("host") or "").strip().lower()
            kept = [c for c in consoles if str(c.get("host") or "").lower() != host]
            if len(kept) == len(consoles):
                raise ApiError(404, "That console profile was not found.")
            cfg = settings.save(dict(cfg, consoles=kept))
            message = "Console profile removed."
        elif action == "switch":
            host = str(body.get("host") or "").strip()
            match = next((c for c in consoles if str(c.get("host") or "").lower() == host.lower()), None)
            if match is None:
                raise ApiError(404, "That console profile was not found.")
            cfg = settings.save(dict(cfg, host=match["host"], consoles=consoles))
            message = "Now using %s (%s)." % (match["name"], match["host"])
        else:
            raise ApiError(400, "Unknown console profile action.")
        return self.send_json(200, {
            "ok": True, "message": message, "config": cfg, "consoles": cfg.get("consoles") or [],
        })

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

    def api_monitor(self):
        cfg = settings.load()
        out = {"ok": True, "monitor": monitor.read(cfg), "exporterPort": monitor.EXPORTER_PORT}
        try:
            fan = monitor.read_fan(cfg)
        except ftpclient.FTPError as exc:
            fan = {
                "ok": False, "exists": False, "path": monitor.FAN_INI,
                "config": dict(monitor.FAN_DEFAULTS), "error": str(exc),
            }
        fan["presets"] = [dict(item) for item in monitor.PRESETS]
        out["fan"] = fan
        return self.send_json(200, out)

    def api_monitor_fan(self):
        body = self.read_json()
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        raw_enable = body.get("enable", True)
        if isinstance(raw_enable, str):
            enable = raw_enable.strip().lower() not in ("0", "false", "no", "off")
        else:
            enable = True if raw_enable is None else bool(raw_enable)
        preset = str(body.get("preset") or "").strip() or None
        temperature = body.get("temperature")
        result = monitor.save_fan(cfg, temperature=temperature, enable=enable, preset=preset)
        result["presets"] = [dict(item) for item in monitor.PRESETS]
        return self.send_json(200, result)

    def api_monitor_fan_send(self):
        """Send the fan payload only when the target set in the app is on the PS5 now."""
        body = self.read_json()
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        temperature = body.get("temperature")
        if temperature is None or temperature == "":
            raise ApiError(400, "Set a fan target temperature first. The fan payload was not sent.")
        raw_enable = body.get("enable", True)
        if isinstance(raw_enable, str):
            enable = raw_enable.strip().lower() not in ("0", "false", "no", "off")
        else:
            enable = True if raw_enable is None else bool(raw_enable)
        fan = monitor.same_fan_check(cfg, temperature=temperature, enable=enable)
        try:
            out = self.store_install("ps5-fan-control", "run")
        except ApiError as exc:
            raise ApiError(exc.code, "The fan target matches the PS5, but the fan payload was not sent. %s" % exc)
        current = fan["config"]
        out["fan"] = {
            "ok": True, "exists": True, "path": fan["path"], "config": current,
            "presets": [dict(item) for item in monitor.PRESETS],
        }
        out["message"] = "Fan target matches the PS5 now (%d C, fan control %s). %s" % (
            current["target_temperature"], "on" if current["enable"] else "off",
            out.get("message", ""),
        )
        return self.send_json(200, out)

    def api_klog_status(self, query):
        klog.reader.ensure(settings.load())
        since = query.get("since", ["0"])[0]
        return self.send_json(200, klog.reader.status(since))

    def _write_log_file(self, prefix, text):
        os.makedirs(settings.LOGS_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = "%s-%s.txt" % (prefix, stamp)
        bump = 1
        while os.path.exists(os.path.join(settings.LOGS_DIR, name)):
            bump += 1
            name = "%s-%s-%d.txt" % (prefix, stamp, bump)
        path = os.path.join(settings.LOGS_DIR, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return name, path, os.path.getsize(path)

    def api_klog_save(self):
        lines = klog.reader.status(0).get("lines") or []
        if not lines:
            raise ApiError(400, "There are no log lines to save yet. Turn the PS5 on and wait for lines on the Logs page.")
        text = "\n".join("[%s] %s" % (item.get("t", ""), item.get("text", "")) for item in lines) + "\n"
        name, _path, size = self._write_log_file("klog", text)
        return self.send_json(200, {
            "ok": True, "name": name, "size": size, "lines": len(lines),
            "message": "Saved %d log lines to data/logs/%s." % (len(lines), name),
        })

    def api_klog_snapshot(self):
        cfg = settings.load()
        lines = klog.reader.status(0).get("lines") or []
        parts = [
            "PS5-AIO-Studio debug snapshot",
            "Time: %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
            "PS5: %s" % (cfg.get("host") or "(not set)"),
            "Version: %s" % __version__,
            "",
            "== Kernel log (%d lines) ==" % len(lines),
        ]
        if lines:
            parts.extend("[%s] %s" % (item.get("t", ""), item.get("text", "")) for item in lines)
        else:
            parts.append("(no kernel log lines captured)")
        for title, command in (("Processes (ps)", "ps"), ("Storage (df)", "df")):
            parts.extend(["", "== %s ==" % title])
            try:
                output = shell.run(cfg, command, timeout=8.0)
                parts.append(output.strip() or "(empty answer)")
            except shell.ShellError as exc:
                parts.append("Shell server error: %s" % exc)
        text = "\n".join(parts) + "\n"
        name, _path, size = self._write_log_file("debug", text)
        return self.send_json(200, {
            "ok": True, "name": name, "size": size, "lines": len(lines),
            "message": "Saved a debug snapshot (kernel log, processes, storage) to data/logs/%s." % name,
        })

    def api_klog_files(self):
        items = []
        if os.path.isdir(settings.LOGS_DIR):
            for name in sorted(os.listdir(settings.LOGS_DIR), reverse=True):
                if not name.startswith(("klog-", "debug-")) or not name.endswith(".txt"):
                    continue
                path = os.path.join(settings.LOGS_DIR, name)
                if not os.path.isfile(path):
                    continue
                stat = os.stat(path)
                items.append({
                    "name": name, "size": stat.st_size,
                    "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
                })
        return self.send_json(200, {"ok": True, "items": items[:100]})

    def api_klog_file(self, query):
        name = safe_name(query.get("name", [""])[0])
        if not name.startswith(("klog-", "debug-")) or not name.endswith(".txt"):
            raise ApiError(400, "Pick a saved log file.")
        path = os.path.join(settings.LOGS_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "That log file was not found in data/logs.")
        return self.send_file(path, download_name=name, ctype="text/plain; charset=utf-8")

    def api_processes(self):
        rows = shell.annotate_processes(shell.list_processes(settings.load()))
        return self.send_json(200, {"ok": True, "processes": rows})

    # -- saves, captures, launch ---------------------------------------------

    def api_saves(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        data = saves.list_saves(cfg)
        return self.send_json(200, {
            "ok": True, "saves": data["saves"], "backups": data["backups"],
            "job": saves.job_status(), "dir": settings.SAVES_DIR,
            "garlicUrl": "http://%s:8082/" % cfg["host"],
        })

    def api_save_action(self, action):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        body = self.read_json()
        user = str(body.get("user") or "").strip()
        platform = str(body.get("platform") or "").strip()
        title_id = str(body.get("titleId") or "").strip()
        if action == "backup":
            job = saves.start_backup(cfg, user, platform, title_id)
            message = "Saving %s to this PC..." % title_id
        else:
            job = saves.start_restore(cfg, user, platform, title_id)
            message = "Restoring %s to the PS5..." % title_id
        return self.send_json(200, {"ok": True, "job": job, "message": message})

    def api_save_delete(self):
        body = self.read_json()
        saves.delete_backup(
            str(body.get("user") or "").strip(), str(body.get("platform") or "").strip(),
            str(body.get("titleId") or "").strip(),
        )
        return self.send_json(200, {
            "ok": True, "message": "Save backup removed from this PC.", "backups": saves.list_backups(),
        })

    def api_save_cancel(self):
        stopped = saves.cancel_job()
        return self.send_json(200, {
            "ok": True, "job": saves.job_status(),
            "message": "Stopping after the current file..." if stopped else "No save job is running.",
        })

    def api_save_files(self, query):
        user = str(query.get("user", [""])[0] or "").strip()
        platform = str(query.get("platform", [""])[0] or "").strip()
        title_id = str(query.get("titleId", [""])[0] or "").strip()
        data = saves.backup_files(user, platform, title_id)
        out = {"ok": True}
        out.update(data)
        return self.send_json(200, out)

    def api_media(self, query):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        kind = str(query.get("kind", ["all"])[0] or "all")
        data = media.list_captures(cfg, kind)
        can_jxr = mediapreview.jxr_available()
        for item in data.get("items") or []:
            if item.get("hdr"):
                item["previewable"] = can_jxr
        out = {"ok": True}
        out.update(data)
        return self.send_json(200, out)

    def api_media_delete(self):
        body = self.read_json()
        path = str(body.get("path") or "").strip()
        if not path:
            raise ApiError(400, "Path is missing.")
        cfg = settings.load()
        media.delete_capture(cfg, path)
        return self.send_json(200, {
            "ok": True, "message": "Deleted %s on the PS5." % posixpath.basename(ftpclient.norm(path)),
        })

    def api_launch_titles(self):
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        titles = {}
        sources = []
        port = dumper.find(host, dumper.cached_port(host))
        if port:
            try:
                lib = dumper.get_library(host, port)
            except dumper.DumperError:
                lib = {}
            for entry in lib.get("titles") or []:
                if not isinstance(entry, dict):
                    continue
                tid = str(entry.get("titleId") or "").strip()
                if not TITLE_ID_RE.match(tid):
                    continue
                titles[tid] = {
                    "titleId": tid,
                    "title": str(entry.get("title") or tid),
                    "version": str(entry.get("version") or ""),
                    "isPs4": bool(entry.get("isPs4")),
                    "isRunning": bool(entry.get("isRunning")),
                    "mountedFrom": str(entry.get("mountedFrom") or ""),
                    "hasIcon": bool(entry.get("hasIcon")),
                    "source": "dumper",
                }
            if titles:
                sources.append("App Dumper")
        try:
            with ftpclient.PS5FTP(cfg) as client:
                try:
                    meta_entries = client.listdir(self.APP_META_ROOT)
                except ftpclient.FTPError:
                    meta_entries = []
                for entry in meta_entries:
                    if not entry["dir"] or not TITLE_ID_RE.match(entry["name"]):
                        continue
                    tid = entry["name"]
                    raw_version = ""
                    title_name = ""
                    try:
                        text = client.read_text(
                            posixpath.join(entry["path"], "param.json"), missing_ok=True, limit=512 * 1024
                        )
                    except ftpclient.FTPError:
                        text = None
                    if text:
                        raw_version, title_name = store.read_param_version(text)
                    if not raw_version and not title_name:
                        raw_version, title_name = self._remote_param_version(
                            client, posixpath.join(self.USER_APP_ROOT, tid)
                        )
                    existing = titles.get(tid)
                    if existing is not None:
                        if not existing["version"] and raw_version:
                            existing["version"] = store.version_label(raw_version)
                        if (not existing["title"] or existing["title"] == tid) and title_name:
                            existing["title"] = title_name
                        existing["source"] = "both"
                    else:
                        titles[tid] = {
                            "titleId": tid, "title": title_name or tid,
                            "version": store.version_label(raw_version) if raw_version else "",
                            "isPs4": tid.startswith("CUSA"), "isRunning": False, "mountedFrom": "",
                            "hasIcon": False, "source": "ftp",
                        }
            sources.append("PS5 app metadata (FTP)")
        except ftpclient.FTPError as exc:
            if not titles:
                raise ApiError(400, str(exc))
        rows = sorted(titles.values(), key=lambda item: (not item["isRunning"], str(item["title"]).lower()))
        return self.send_json(200, {
            "ok": True, "titles": rows, "sources": sources, "dumperOnline": bool(port),
        })

    def api_launch_start(self):
        body = self.read_json()
        title_id = str(body.get("titleId") or "").strip().upper()
        if not TITLE_ID_RE.match(title_id):
            raise ApiError(400, "The title ID %s is not valid." % title_id)
        cfg = settings.load()
        title = str(body.get("title") or title_id).strip()
        host = str(cfg.get("host") or "").strip()
        port = dumper.find(host, dumper.cached_port(host)) if host else None
        if port:
            try:
                dumper.launch_title(host, port, cfg, title_id)
            except dumper.DumperError as exc:
                if exc.code != "offline":
                    raise ApiError(400, str(exc) or "The App Dumper could not start %s." % title_id)
            else:
                message = "Launch request sent for %s (%s) through App Dumper. The game or app that runs now closes." % (title, title_id)
                history.add("launch", title, title_id=title_id, message=message)
                return self.send_json(200, {"ok": True, "message": message})
        # shsrv can stop answering after a PS4 launch, so it is used only for PS5 titles.
        if not title_id.startswith("PPSA"):
            raise ApiError(400, "PS4 titles launch only through App Dumper, because shsrv can stop answering after a PS4 launch. Start PS5 App Dumper on the Game Dump page and try again.")
        out = shell.run(cfg, "launch " + title_id)
        low = (out or "").lower()
        if any(word in low for word in (
            "usage:", "error", "failed", "not found", "no such", "cannot", "unable", "invalid", "denied",
        )):
            raise ApiError(400, "The shell server said: %s" % ((out or "").strip()[:240] or "launch failed"))
        message = "Launch request sent for %s (%s) through shsrv. The game that runs now closes." % (title, title_id)
        history.add("launch", title, title_id=title_id, message=message)
        return self.send_json(200, {"ok": True, "message": message})

    def api_launch_icon(self, query):
        title = str(query.get("title", [""])[0] or "").strip().upper()
        if not TITLE_ID_RE.match(title):
            raise ApiError(404, "No icon.")
        cfg = settings.load()
        host = str(cfg.get("host") or "").strip()
        port = dumper.cached_port(host) if host else None
        if port:
            data = dumper.fetch_icon(host, port, title)
            if data:
                return self.send_bytes(200, data, "image/png", cache="private, max-age=600")
        try:
            with ftpclient.PS5FTP(cfg) as client:
                for path in (
                    posixpath.join(self.APP_META_ROOT, title, "icon0.png"),
                    posixpath.join(self.USER_APP_ROOT, title, "icon0.png"),
                    posixpath.join(self.USER_APP_ROOT, title, "sce_sys", "icon0.png"),
                ):
                    try:
                        data = client.download_bytes(path, limit=2 * 1024 * 1024)
                    except ftpclient.FTPError:
                        continue
                    if data:
                        return self.send_bytes(200, data, "image/png", cache="private, max-age=600")
        except ftpclient.FTPError:
            pass
        raise ApiError(404, "No icon.")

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

    def pkg_refuse_duplicate(self, cfg, name):
        """Talk to nexHEN first, and refuse a file that is already in its queue."""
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

    def api_pkg_upload(self, name):
        name = safe_pkg_name(name)
        cfg = settings.load()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length <= 0:
            raise ApiError(400, "The package file is empty.")
        self.pkg_refuse_duplicate(cfg, name)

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

    def api_pkg_network(self):
        body = self.read_json()
        source = str(body.get("source") or "").strip()
        if not source:
            raise ApiError(400, "Enter an http(s) link or a .pkg path on a network share.")
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        is_url = source.lower().startswith(("http://", "https://"))
        if is_url:
            parsed = urllib.parse.urlsplit(source)
            name = urllib.parse.unquote(posixpath.basename(parsed.path) or "")
        else:
            name = source.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        name = safe_pkg_name(name)
        self.pkg_refuse_duplicate(cfg, name)
        settings.ensure_dirs()
        label = "the link" if is_url else source
        try:
            if is_url:
                req = urllib.request.Request(source, headers={"User-Agent": "PS5AIOStudio/" + __version__})
                try:
                    res = urllib.request.urlopen(req, timeout=30)
                except (urllib.error.URLError, OSError, ValueError) as exc:
                    raise ApiError(400, "Cannot open the link: %s" % exc)
                with res:
                    try:
                        length = int(res.headers.get("Content-Length") or 0)
                    except ValueError:
                        length = 0
                    if length > 0:
                        def chunks():
                            remaining = length
                            while remaining > 0:
                                chunk = res.read(min(512 * 1024, remaining))
                                if not chunk:
                                    raise pkg.PkgError("The download from the link stopped early.")
                                remaining -= len(chunk)
                                yield chunk
                        state = pkg.upload(cfg, name, length, chunks())
                        total = length
                    else:
                        tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".pkg")
                        try:
                            total = 0
                            with open(tmp, "wb") as out:
                                while True:
                                    chunk = res.read(512 * 1024)
                                    if not chunk:
                                        break
                                    out.write(chunk)
                                    total += len(chunk)
                            if total <= 0:
                                raise ApiError(400, "The file at the link is empty.")
                            with open(tmp, "rb") as src_file:
                                def file_chunks():
                                    while True:
                                        chunk = src_file.read(512 * 1024)
                                        if not chunk:
                                            break
                                        yield chunk
                                state = pkg.upload(cfg, name, total, file_chunks())
                        finally:
                            self.remove_quietly(tmp)
            else:
                if not os.path.isfile(source):
                    raise ApiError(400, "Cannot open %s on this PC. Check the path and that the share is connected." % source)
                total = os.path.getsize(source)
                if total <= 0:
                    raise ApiError(400, "That package file is empty.")
                with open(source, "rb") as src_file:
                    def local_chunks():
                        while True:
                            chunk = src_file.read(512 * 1024)
                            if not chunk:
                                break
                            yield chunk
                    state = pkg.upload(cfg, name, total, local_chunks())
        except OSError as exc:
            raise ApiError(400, "Cannot read %s: %s" % (label, exc))
        message = "%s (%s) from %s sent to the PS5 package installer." % (name, format_size(total), label)
        history.add("pkg", name, size=total, message=message)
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
            addcont_list = []
            for dlc in entry.get("addcont") or []:
                if isinstance(dlc, dict):
                    addcont_list.append({
                        "label": str(dlc.get("label") or ""),
                        "bytes": int(dlc.get("bytes") or 0),
                    })
                elif dlc:
                    addcont_list.append({"label": str(dlc), "bytes": 0})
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
                "addcont": len(addcont_list),
                "addcontList": addcont_list,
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

    def api_games_dump_dlc(self):
        body = self.read_json()
        title_id = str(body.get("titleId") or "").strip().upper()
        if not TITLE_ID_RE.match(title_id):
            raise ApiError(400, "The title ID %s is not valid." % title_id)
        try:
            target = dumper.safe_mount(str(body.get("target") or ""))
        except dumper.DumperError as exc:
            raise ApiError(400, str(exc) + " Pick a destination on the PS5.")
        overwrite = bool(body.get("overwrite"))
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
        raw_title = next(
            (t for t in (lib.get("titles") or []) if isinstance(t, dict) and str(t.get("titleId")) == title_id),
            None,
        )
        if raw_title is None:
            raise ApiError(400, "%s is not installed on the PS5 now." % title_id)
        display = str(raw_title.get("title") or title_id)
        if not raw_title.get("isRunning"):
            raise ApiError(400, "Start %s on the PS5 first. Dumping DLC only works on the running game." % display)
        labels = []
        for dlc in raw_title.get("addcont") or []:
            if isinstance(dlc, dict) and dlc.get("label"):
                labels.append(str(dlc["label"]))
            elif isinstance(dlc, str) and dlc:
                labels.append(dlc)
        wanted = body.get("names")
        if isinstance(wanted, list) and wanted:
            wanted_set = {str(item) for item in wanted}
            picked = [label for label in labels if label in wanted_set]
            if picked:
                labels = picked
        if not labels:
            raise ApiError(400, "%s has no DLC with content to dump." % display)
        match = next(
            (t for t in (dev.get("targets") or []) if isinstance(t, dict) and str(t.get("mount") or "") == target),
            None,
        )
        if match is None:
            raise ApiError(400, "That destination is not on the PS5 now. Pick another one.")
        if not match.get("writable"):
            raise ApiError(400, "That destination cannot be written to. Pick another one.")
        app_dir = next(
            (str(a.get("dir")) for a in (dev.get("apps") or [])
             if isinstance(a, dict) and a.get("titleId") == title_id and a.get("dir")),
            "",
        )
        if not app_dir:
            raise ApiError(400, "The App Dumper did not find the running folder for %s. Open the App Dumper page and try again." % display)
        try:
            dumper.start_dlc_dump(host, port, cfg, app_dir, target, labels, overwrite)
        except dumper.DumperError as exc:
            if exc.status == 409 and exc.body.get("exists"):
                raise ApiError(409, str(exc), extra={"exists": True})
            raise ApiError(400, str(exc))
        label = "console storage" if match.get("internal") else "the USB drive (%s)" % target
        message = "Dumping only the DLC of %s (%d DLC folder%s) to %s on the PS5." % (
            display, len(labels), "" if len(labels) == 1 else "s", label
        )
        return self.send_json(200, {"ok": True, "mode": "dlc", "message": message})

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

    def api_games_compare_status(self):
        out = {"ok": True}
        out.update(dumpcompare.status())
        return self.send_json(200, out)

    def api_games_compare_start(self):
        body = self.read_json()
        status = dumpcompare.start(settings.load(), body.get("folder"), body.get("mount") or "")
        out = {"ok": True}
        out.update(status)
        return self.send_json(200, out)

    def api_games_compare_cancel(self):
        stopped = dumpcompare.cancel()
        out = {"ok": True, "message": "Stopping the compare..." if stopped else "No compare is running."}
        out.update(dumpcompare.status())
        return self.send_json(200, out)

    def api_games_check_status(self):
        out = {"ok": True}
        out.update(dumpcheck.status())
        return self.send_json(200, out)

    def api_games_check_start(self):
        body = self.read_json()
        status = dumpcheck.start(str(body.get("folder") or "").strip())
        out = {"ok": True}
        out.update(status)
        return self.send_json(200, out)

    def api_games_check_cancel(self):
        stopped = dumpcheck.cancel()
        out = {
            "ok": True,
            "message": "Stopping the health check..." if stopped else "No health check is running.",
        }
        out.update(dumpcheck.status())
        return self.send_json(200, out)

    def api_games_forge_status(self):
        out = {"ok": True}
        out.update(forge.status())
        return out

    def api_games_forge_start(self):
        body = self.read_json()
        try:
            st = forge.start(
                str(body.get("folder") or "").strip(),
                str(body.get("format") or "pkg").strip().lower(),
                overwrite=bool(body.get("overwrite")),
            )
        except forge.ForgeError as exc:
            extra = {"exists": True} if getattr(exc, "exists", False) else None
            raise ApiError(getattr(exc, "status", 400) or 400, str(exc), extra=extra)
        return self.send_json(200, {"ok": True, "status": st, "message": st.get("message", "")})

    def api_games_forge_cancel(self):
        st = forge.cancel()
        message = "Stopping the conversion..." if st.get("active") else "No conversion is running."
        return self.send_json(200, {"ok": True, "status": st, "message": message})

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
    parser = argparse.ArgumentParser(description="PS5-AIO-Studio - a PC-side manager for a jailbroken PS5.")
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
    # The port is ours now, so no job runs here: remove temp and .part files from an earlier run.
    try:
        cleaned = cleanup.clean_local()
        removed = int(cleaned.get("files") or 0)
        if removed:
            print(
                "Removed %d temp or .part file%s left by an earlier run." % (removed, "" if removed == 1 else "s"),
                flush=True,
            )
    except Exception:
        pass
    allowed = {"127.0.0.1", "localhost", "::1"}
    bind_name = (args.bind or "").strip().lower().strip("[]")
    if bind_name and bind_name not in ("0.0.0.0", "::"):
        allowed.add(bind_name)
    server.allowed_hosts = allowed
    shown_host = "127.0.0.1" if args.bind in ("0.0.0.0", "127.0.0.1") else args.bind
    url = "http://%s:%d/" % (shown_host, args.port)
    print("PS5-AIO-Studio is running at %s" % url, flush=True)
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
