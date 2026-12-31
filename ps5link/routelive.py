"""Live console, log, save, media, launch and PKG API handlers (moved out of app.py)."""

import os
import posixpath
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request

from ps5link import (
    __version__, discover, dumper, ftpclient, history, klog, media, mediapreview, monitor, pkg, saves, services, settings, shell, shellwatch, store,
)

from ps5link.webutil import TITLE_ID_RE, ApiError, safe_name, safe_pkg_name, format_size


class LiveMixin:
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

    def api_shellwatch_file(self, query):
        name = safe_name(query.get("name", [""])[0])
        if not name.startswith(shellwatch.LOG_PREFIX) or not name.endswith(".jsonl"):
            raise ApiError(400, "Pick a saved shell watch file.")
        path = os.path.join(settings.LOGS_DIR, name)
        if not os.path.isfile(path):
            raise ApiError(404, "That shell watch file was not found in data/logs.")
        return self.send_file(path, download_name=name, ctype="text/plain; charset=utf-8")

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

    def api_save_delete_ps5(self):
        cfg = settings.load()
        if not cfg.get("host"):
            raise ApiError(400, "No PS5 address is set. Open Settings and enter the IP address of your console.")
        body = self.read_json()
        res = saves.delete_ps5(
            cfg,
            str(body.get("user") or "").strip(), str(body.get("platform") or "").strip(),
            str(body.get("titleId") or body.get("title_id") or "").strip(),
            confirm=bool(body.get("confirm")),
        )
        out = {"ok": True, "backups": saves.list_backups(), "job": saves.job_status()}
        out.update(res)
        return self.send_json(200, out)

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
