#!/usr/bin/env python3
"""PS5-AIO-Studio - a PC-side manager for a jailbroken PS5.

Run:  python app.py
Then open http://127.0.0.1:8765/ in a browser.
"""

import argparse
import json
import mimetypes
import os
import posixpath
import re
import shutil
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ps5link import (
    __version__, appupdate, appusb, autoloader, cheats, cleanup, console, debugger, dlcemu, dumpcheck, dumpcompare, dumper, elnino, firmware, ftpclient, guidemeta, hello, henconfig, hens,
    history, klog, linkcheck, livecheats, media, monitor, nexhen, patches, payloads, pkg, playtime, ports, remotecatalog, savebulk, saves, savesched, selfupdate, selftest, services,
    settings, shell, shellwatch, snapshots, store, telemetry, trophies, usbcopy,
)
from ps5link.routefiles import FilesMixin
from ps5link.routedump import DumpMixin
from ps5link.routelive import LiveMixin
from ps5link.routestore import StoreMixin
from ps5link.routebackupall import BackupAllMixin
from ps5link.routebackupcheck import BackupCheckMixin
from ps5link.routebugreport import BugReportMixin
from ps5link.routeclean import CleanMixin
from ps5link.routestorage import StorageMixin
from ps5link.webutil import ApiError, lib_files, safe_name

ROOT = settings.ROOT
WEB_DIR = os.path.join(ROOT, "web")

WEB_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
}

class StudioServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR lets a second program bind a port that is already in use.
    allow_reuse_address = os.name != "nt"


API_ERRORS = (
    ftpclient.FTPError, payloads.PayloadError, pkg.PkgError, store.StoreError,
    shell.ShellError, nexhen.NexhenError, hens.HensError, autoloader.AutoloaderError, dumper.DumperError,
    saves.SavesError, media.MediaError, monitor.MonitorError, dumpcheck.DumpCheckError,
    services.ServiceError, snapshots.SnapshotError, appupdate.AppUpdateError,
    usbcopy.UsbCopyError, dumpcompare.DumpCompareError, remotecatalog.RemoteCatalogError,
    appusb.AppUsbError, hello.HelloError, cheats.CheatsError, elnino.ElninoError,
    firmware.FirmwareError, patches.PatchesError, henconfig.HenConfigError, dlcemu.DlcemuError,
    ports.PortsError, savebulk.SaveBulkError, savesched.SaveSchedError, debugger.DebuggerError, livecheats.LiveCheatsError,
    trophies.TrophiesError, playtime.PlaytimeError, telemetry.TelemetryError,
    selfupdate.SelfUpdateError, shellwatch.ShellwatchError,
)


class Handler(FilesMixin, StoreMixin, LiveMixin, DumpMixin, BackupAllMixin, BackupCheckMixin, BugReportMixin, CleanMixin, StorageMixin, BaseHTTPRequestHandler):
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
            if route == "/api/shellwatch":
                return self.send_json(200, shellwatch.status())
            if route == "/api/shellwatch/file":
                return self.api_shellwatch_file(query)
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
            if route == "/api/saves/schedule":
                return self.send_json(200, savesched.status())
            if route == "/api/saves/schedule/job":
                return self.send_json(200, savesched.status())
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
            if route == "/api/autoloader/oneclick":
                return self.send_json(200, autoloader.oneclick_status())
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
            if route == "/api/bugreport":
                return self.api_bugreport()
            if route == "/api/bugreport.txt":
                return self.api_bugreport_download()
            if route == "/api/storage/overview":
                return self.api_storage_overview(query)
            if route == "/api/cleanup/preview":
                return self.api_cleanup_preview()
            if route == "/api/cleanup/job":
                return self.api_cleanup_job()
            if route == "/api/backup-all/job":
                return self.api_backup_all_job()
            if route == "/api/backups/verify":
                return self.api_backupcheck_job()
            if route == "/api/updates/apply/job":
                return self.api_updates_apply_job()
            if route == "/api/media/backup/job":
                return self.api_media_backup_job()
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
            if route == "/api/saves/schedule/start":
                body = self.read_json()
                return self.send_json(200, savesched.start(body.get("everyHours")))
            if route == "/api/saves/schedule/stop":
                return self.send_json(200, savesched.stop())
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
            if route == "/api/shellwatch/start":
                body = self.read_json()
                return self.send_json(200, shellwatch.start(settings.load(), body.get("interval")))
            if route == "/api/shellwatch/stop":
                return self.send_json(200, shellwatch.stop())
            if route == "/api/shellwatch/leak":
                body = self.read_json()
                if body.get("confirm") is not True:
                    raise ApiError(400, "The leak test needs confirm: true in the request.")
                return self.send_json(200, shellwatch.leak_test(settings.load(), body.get("count", 10)))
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
            if route == "/api/autoloader/oneclick":
                return self.send_json(200, autoloader.oneclick_start())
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
            if route == "/api/shellwatch/restart":
                body = self.read_json()
                return self.send_json(200, shellwatch.restart_now(settings.load(), bool(body.get("confirm"))))
            if route == "/api/saves/delete-ps5":
                return self.api_save_delete_ps5()
            if route == "/api/media/backup/start":
                return self.api_media_backup_start()
            if route == "/api/media/backup/cancel":
                return self.api_media_backup_cancel()
            if route == "/api/backup-all/start":
                return self.api_backup_all_start()
            if route == "/api/backup-all/cancel":
                return self.api_backup_all_cancel()
            if route == "/api/backups/verify/start":
                return self.api_backupcheck_start()
            if route == "/api/cleanup/start":
                return self.api_cleanup_start()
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
    # After a self-update, the new .exe closes old launcher windows and opens its own launcher.
    try:
        import launcher

        launcher.replace_old_launcher(args.port)
    except Exception:
        pass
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
