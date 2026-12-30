"""Game Dump API handlers (moved out of app.py)."""

import os

from ps5link import dumpcheck, dumpcompare, dumper, forge, ftpclient, settings

from ps5link.webutil import TITLE_ID_RE, ApiError, format_size, disk_free


class DumpMixin:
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
