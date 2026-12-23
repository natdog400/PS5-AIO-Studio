"""Local tests for the companion service helpers (ps5link/services.py) and Store helpers.

No PS5 and no internet are needed. A small local HTTP server stands in for the
ShadowMountPlus API and a fake FTP client stands in for the console.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ps5link import ftpclient, services, settings, store  # noqa: E402

GAMES = [
    {
        "title_id": "PPSA12345", "title_name": "Test Game", "version": "01.001.000",
        "platform": "ps5", "source_type": "folder", "image_type": "", "path": "/mnt/usb0/games/PPSA12345",
        "mounted": False, "installed": False, "source_available": True, "managed": True,
    },
    {
        "title_id": "PPSA99999", "title_name": "Mounted Image", "version": "01.000.000",
        "platform": "ps5", "source_type": "image", "image_type": "exfat", "path": "/mnt/usb1/game.exfat",
        "mounted": True, "installed": False, "source_available": True, "managed": True,
    },
    {
        "title_id": "CUSA00001", "title_name": "Installed PKG", "version": "01.000.000",
        "platform": "ps4", "source_type": "pkg", "image_type": "", "path": "/user/app/CUSA00001/app.pkg",
        "mounted": False, "installed": True, "source_available": True, "managed": False,
    },
]

PACKAGES = [
    {"name": "game-base.pkg", "path": "/data/nexHEN/pkgs/game-base.pkg", "kind": "base",
     "title_id": "PPSA12345", "installed": False, "base_installed": False},
    {"name": "game-patch.pkg", "path": "/data/nexHEN/pkgs/game-patch.pkg", "kind": "patch",
     "title_id": "PPSA12345", "installed": False, "base_installed": False},
]


class FakeShadowMount(BaseHTTPRequestHandler):
    routes = []
    mode = "ok"

    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = {}
        FakeShadowMount.routes.append((self.path, body))
        if FakeShadowMount.mode == "error":
            return self._send(400, {"status": 22, "error": "game is busy"})
        data = {"status": 0}
        if self.path == "/api/v1/version":
            data.update({"api_version": 1, "shadowmount_version": "1.7",
                         "capabilities": ["list_games", "mount_game", "unmount_game"]})
        elif self.path == "/api/v1/games":
            data.update({"count": len(GAMES), "games": GAMES})
        elif self.path == "/api/v1/images":
            data.update({"count": 1, "images": [{"path": "/mnt/usb1/game.exfat", "mounted": True, "size": 10}]})
        elif self.path == "/api/v1/storage":
            data.update({"mounts": [{"source": "/dev/da0", "mount_point": "/mnt/usb0", "filesystem": "exfatfs",
                                     "total_bytes": 1000, "free_bytes": 400, "available_bytes": 400,
                                     "used_bytes": 600, "read_only": False}],
                         "destinations": []})
        elif self.path == "/api/v1/settings":
            data.update({"fakelib_default_mode": "full", "allow_lan_access": True,
                         "scan_paths": ["/mnt/usb0/games"], "debug": False})
        elif self.path == "/api/v1/packages":
            entries = PACKAGES if body.get("path") == services.NEXHEN_PKGS_DIR else []
            data.update({"entries": entries, "truncated": False})
        elif self.path == "/api/v1/debug-log":
            data.update({"log": "line one\nline two"})
        elif self.path in ("/api/v1/games/mount", "/api/v1/games/unmount", "/api/v1/scan"):
            data.update({"accepted": True})
        else:
            return self._send(404, {"status": 2, "error": "not found"})
        return self._send(200, data)

    def _send(self, code, payload):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def closed_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


_SM_SERVER = None
_SM_PORT = 0


def setUpModule():
    global _SM_SERVER, _SM_PORT
    _SM_SERVER = ThreadingHTTPServer(("127.0.0.1", 0), FakeShadowMount)
    _SM_PORT = _SM_SERVER.server_address[1]
    threading.Thread(target=_SM_SERVER.serve_forever, daemon=True).start()


def tearDownModule():
    _SM_SERVER.shutdown()
    _SM_SERVER.server_close()


class FakeFTP:
    """Just the FTP calls used by the nanoDNS and plugin helpers."""

    def __init__(self, files=None, folders=None):
        self.files = dict(files or {})
        self.folders = dict(folders or {})
        self.writes = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read_text(self, path, missing_ok=False, limit=512 * 1024):
        if path not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("550 %s: no such file." % path)
        return self.files[path][:limit]

    def write_text(self, path, text, ensure_parent=False):
        self.files[path] = text
        self.writes.append(path)

    def listdir(self, path):
        if path not in self.folders:
            raise ftpclient.FTPError("550 %s: no such folder." % path)
        return list(self.folders[path])

    def delete(self, path, is_dir=False):
        if is_dir:
            if path not in self.folders:
                raise ftpclient.FTPError("550 %s: no such folder." % path)
            del self.folders[path]
        else:
            if path not in self.files:
                raise ftpclient.FTPError("550 %s: no such file." % path)
            del self.files[path]


class ShadowMountTest(unittest.TestCase):
    def setUp(self):
        FakeShadowMount.routes = []
        FakeShadowMount.mode = "ok"
        self.port = _SM_PORT
        self.cfg = {"host": "127.0.0.1", "sm_port": self.port}

    def test_overview_reads_version_games_storage_and_settings(self):
        data = services.sm_overview(self.cfg)
        self.assertTrue(data["up"])
        self.assertEqual(data["version"], "1.7")
        self.assertEqual(data["game_count"], 3)
        self.assertEqual(data["mounted_count"], 1)
        self.assertEqual(data["scan_paths"], ["/mnt/usb0/games"])
        self.assertEqual(data["storage"][0]["mount_point"], "/mnt/usb0")
        self.assertEqual(data["errors"], [])
        games = {g["title_id"]: g for g in data["games"]}
        self.assertTrue(games["PPSA12345"]["can_mount"])
        self.assertTrue(games["PPSA99999"]["can_unmount"])
        self.assertFalse(games["CUSA00001"]["can_mount"])
        self.assertEqual(games["PPSA99999"]["image_type"], "exfat")

    def test_mount_unmount_scan_and_log(self):
        services.sm_mount(self.cfg, "ppsa12345", "ro")
        services.sm_unmount(self.cfg, "PPSA12345")
        services.sm_scan(self.cfg)
        self.assertEqual(services.sm_log(self.cfg, "debug"), "line one\nline two")
        paths = [path for path, _body in FakeShadowMount.routes]
        self.assertIn("/api/v1/games/mount", paths)
        self.assertIn("/api/v1/games/unmount", paths)
        self.assertIn("/api/v1/scan", paths)
        self.assertIn("/api/v1/debug-log", paths)
        mount_body = next(body for path, body in FakeShadowMount.routes if path == "/api/v1/games/mount")
        self.assertEqual(mount_body, {"title_id": "PPSA12345", "mode": "ro"})
        with self.assertRaises(services.ServiceError):
            services.sm_mount(self.cfg, "not-a-title", "ro")
        with self.assertRaises(services.ServiceError):
            services.sm_mount(self.cfg, "PPSA12345", "bad")

    def test_api_error_becomes_service_error(self):
        FakeShadowMount.mode = "error"
        with self.assertRaises(services.ServiceError) as ctx:
            services.sm_mount(self.cfg, "PPSA12345")
        self.assertIn("game is busy", str(ctx.exception))

    def test_offline_api_reports_error_without_raising(self):
        data = services.sm_overview({"host": "127.0.0.1", "sm_port": closed_port()})
        self.assertFalse(data["up"])
        self.assertIn("ShadowMountPlus", data["error"])

    def test_probe_finds_the_shadowmount_service(self):
        targets = [
            {"id": "shadowmountplus", "name": "ShadowMountPlus API", "port": self.port, "note": ""},
            {"id": "other", "name": "Closed service", "port": closed_port(), "note": ""},
        ]
        rows = {row["id"]: row for row in services.probe_companions({"host": "127.0.0.1"}, targets=targets)}
        self.assertTrue(rows["shadowmountplus"]["up"])
        self.assertEqual(rows["shadowmountplus"]["version"], "1.7")
        self.assertTrue(rows["shadowmountplus"]["url"].startswith("http://127.0.0.1:"))
        self.assertFalse(rows["other"]["up"])


class PayloadDetectTest(unittest.TestCase):
    def test_groups_payloads_and_names_kstuff_variant(self):
        rows = [
            {"pid": 10, "cmd": "nexHEN.elf"},
            {"pid": 11, "cmd": "kstuff-lite.elf"},
            {"pid": 12, "cmd": "ShadowMountPlus.elf"},
            {"pid": 13, "cmd": "/data/nexHEN/payloads/kstuff.elf"},
            {"pid": 14, "cmd": "ftpsrv.elf"},
            {"pid": 15, "cmd": "sce_sys"},
        ]
        found = services.identify_payloads(rows)
        labels = {item["label"]: item for item in found}
        self.assertEqual(labels["nexHEN"]["role"], "hen")
        self.assertEqual(labels["kstuff-lite"]["pids"], [11])
        self.assertEqual(labels["kstuff"]["pids"], [13])
        self.assertEqual(labels["ShadowMountPlus"]["role"], "tool")
        self.assertEqual(labels["ftpsrv"]["role"], "service")
        self.assertNotIn("sce_sys", labels)


class NanoDnsTest(unittest.TestCase):
    def test_summary_counts_sections(self):
        summary = services.summarize_nanodns(services.NANODNS_TEMPLATE)
        self.assertEqual(summary["overrides"], 4)
        self.assertEqual(summary["exceptions"], 2)
        self.assertIn("1.1.1.1", summary["upstreams"])
        self.assertEqual(summary["general"]["bind"], "127.0.0.1")

    def test_read_returns_defaults_when_file_is_missing(self):
        ftp = FakeFTP()
        with mock.patch.object(services.ftpclient, "PS5FTP", lambda cfg, timeout=6: ftp):
            data = services.nanodns_read({"host": "192.0.2.18"})
        self.assertFalse(data["exists"])
        self.assertIn("[general]", data["text"])
        self.assertEqual(data["path"], "/data/nanodns/nanodns.ini")

    def test_save_backs_up_the_old_file_first(self):
        ftp = FakeFTP(files={services.NANODNS_INI: "[general]\nquiet=0\n",
                             services.NANODNS_LOG: "query a\n"})
        work = tempfile.mkdtemp(prefix="services_test_")
        old_backup = settings.BACKUP_DIR
        settings.BACKUP_DIR = work
        try:
            with mock.patch.object(services.ftpclient, "PS5FTP", lambda cfg, timeout=8: ftp):
                data = services.nanodns_read({"host": "192.0.2.18"})
                self.assertTrue(data["exists"])
                self.assertIn("query a", data["log"])
                saved = services.nanodns_save({"host": "192.0.2.18"}, "[general]\nquiet=1\n")
            self.assertTrue(saved["ok"])
            new_text = ftp.files[services.NANODNS_INI]
            self.assertIn("quiet=1", new_text)
            self.assertTrue(saved["backup"])
            with open(saved["backup"], "r", encoding="utf-8") as f:
                self.assertIn("quiet=0", f.read())
            self.assertTrue(saved["backup"].startswith(os.path.join(work, "nanodns") + os.sep))
            self.assertEqual(saved["summary"]["general"]["quiet"], "1")
        finally:
            settings.BACKUP_DIR = old_backup
            shutil.rmtree(work, ignore_errors=True)

    def test_save_refuses_bad_input(self):
        ftp = FakeFTP()
        with mock.patch.object(services.ftpclient, "PS5FTP", lambda cfg, timeout=8: ftp):
            with self.assertRaises(services.ServiceError):
                services.nanodns_save({"host": "192.0.2.18"}, "no section header")
            with self.assertRaises(services.ServiceError):
                services.nanodns_save({"host": "192.0.2.18"}, "[general]\nquiet=1\n\x00")
        self.assertEqual(ftp.writes, [])


class PluginsTest(unittest.TestCase):
    def make_ftp(self):
        files = {
            "/data/etaHEN/plugins/a.plugin": "x",
            "/data/etaHEN/game_plugins/PPSA12345/g.plugin": "yy",
        }
        folders = {
            "/data/etaHEN/plugins": [
                {"name": "a.plugin", "path": "/data/etaHEN/plugins/a.plugin", "dir": False, "size": 1},
            ],
            "/data/etaHEN/game_plugins": [
                {"name": "PPSA12345", "path": "/data/etaHEN/game_plugins/PPSA12345", "dir": True, "size": 0},
            ],
            "/data/etaHEN/game_plugins/PPSA12345": [
                {"name": "g.plugin", "path": "/data/etaHEN/game_plugins/PPSA12345/g.plugin", "dir": False, "size": 2},
            ],
        }
        return FakeFTP(files=files, folders=folders)

    def test_lists_plugins_and_game_plugins(self):
        ftp = self.make_ftp()
        with mock.patch.object(services.ftpclient, "PS5FTP", lambda cfg, timeout=6: ftp):
            data = services.plugins_list({"host": "192.0.2.18"})
        self.assertTrue(data["plugins_exists"])
        self.assertEqual(data["plugins"][0]["name"], "a.plugin")
        self.assertEqual(data["game_plugins"][0]["name"], "PPSA12345")
        self.assertEqual(data["game_plugins"][0]["files"][0]["name"], "g.plugin")

    def test_delete_file_and_folder(self):
        ftp = self.make_ftp()
        with mock.patch.object(services.ftpclient, "PS5FTP", lambda cfg, timeout=8: ftp):
            services.plugin_delete({"host": "192.0.2.18"}, "/data/etaHEN/plugins/a.plugin")
            services.plugin_delete({"host": "192.0.2.18"}, "/data/etaHEN/game_plugins/PPSA12345")
        self.assertNotIn("/data/etaHEN/plugins/a.plugin", ftp.files)
        self.assertNotIn("/data/etaHEN/game_plugins/PPSA12345/g.plugin", ftp.files)
        self.assertNotIn("/data/etaHEN/game_plugins/PPSA12345", ftp.folders)

    def test_delete_refuses_paths_outside_the_plugin_folders(self):
        for path in ("/data/etaHEN/plugins", "/data/nexHEN/config.ini", "/data/etaHEN/plugins/../x",
                     "/data/etaHEN/plugins/a/../../../etc/passwd", ""):
            with self.assertRaises(services.ServiceError):
                services.plugin_delete({"host": "192.0.2.18"}, path)


class PkgQueueTest(unittest.TestCase):
    def run_check(self, items, sm_up=True):
        cfg = {"host": "127.0.0.1", "sm_port": _SM_PORT if sm_up else closed_port()}
        state = {"deleteAfter": False, "items": items}
        with mock.patch.object(services.pkg, "get_state", return_value=state):
            return services.pkg_queue_check(cfg)

    def test_warns_when_patch_is_before_base(self):
        data = self.run_check([
            {"id": 2, "label": "game-patch.pkg", "target": "/data/nexHEN/pkgs/game-patch.pkg", "state": "installing", "size": 100},
            {"id": 3, "label": "game-base.pkg", "target": "/data/nexHEN/pkgs/game-base.pkg", "state": "waiting", "size": 500},
        ])
        self.assertTrue(data["order_checked"])
        self.assertEqual(data["active"], 2)
        self.assertEqual(data["total_bytes"], 600)
        self.assertTrue(any("queued before its base game" in w for w in data["warnings"]))
        kinds = {row["name"]: row["kind"] for row in data["items"]}
        self.assertEqual(kinds["game-patch.pkg"], "patch")

    def test_passes_base_first_and_reports_duplicates(self):
        data = self.run_check([
            {"id": 1, "label": "game-base.pkg", "target": "/data/nexHEN/pkgs/game-base.pkg", "state": "waiting", "size": 500},
            {"id": 2, "label": "game-patch.pkg", "target": "/data/nexHEN/pkgs/game-patch.pkg", "state": "waiting", "size": 100},
        ])
        self.assertEqual(data["warnings"], [])
        dup = self.run_check([
            {"id": 1, "label": "a.pkg", "target": "/data/nexHEN/pkgs/a.pkg", "state": "waiting", "size": 1},
            {"id": 2, "label": "a.pkg", "target": "/data/nexHEN/pkgs/a.pkg", "state": "waiting", "size": 1},
        ])
        self.assertTrue(any("more than once" in w for w in dup["warnings"]))

    def test_without_shadowmount_the_order_is_not_checked(self):
        data = self.run_check([
            {"id": 1, "label": "game-patch.pkg", "target": "/data/nexHEN/pkgs/game-patch.pkg", "state": "waiting", "size": 100},
        ], sm_up=False)
        self.assertFalse(data["order_checked"])
        self.assertIn("ShadowMountPlus", data["order_note"])
        self.assertEqual(data["warnings"], [])


class StoreHelpersTest(unittest.TestCase):
    def record(self):
        stable = {"tag": "v1.0", "name": "app.elf", "url": "u1", "size": 1, "prerelease": False}
        beta = {"tag": "v2.0-beta", "name": "app.elf", "url": "u2", "size": 2, "prerelease": True}
        return {
            "time": 0, "latest_stable": stable, "latest_any": beta,
            "releases": [
                {"tag": "v2.0-beta", "prerelease": True, "asset": beta},
                {"tag": "v1.0", "prerelease": False, "asset": stable},
            ],
        }

    def test_pick_latest_uses_stable_unless_beta_is_on(self):
        record = self.record()
        self.assertEqual(store.pick_latest(record, False)["tag"], "v1.0")
        self.assertEqual(store.pick_latest(record, True)["tag"], "v2.0-beta")
        item = {"id": "demo", "repo": "owner/demo", "asset": r"\.elf$"}
        with mock.patch.object(store, "_releases_for", return_value=record):
            self.assertEqual(store.latest_release(item, allow_beta=False)["tag"], "v1.0")
            self.assertEqual(store.latest_release(item, allow_beta=True)["tag"], "v2.0-beta")

    def test_pick_latest_falls_back_to_the_only_prerelease(self):
        beta = {"tag": "v0.1-beta", "name": "app.elf", "url": "u", "size": 1, "prerelease": True}
        record = {"time": 0, "latest": beta, "releases": [{"tag": "v0.1-beta", "prerelease": True, "asset": beta}]}
        self.assertEqual(store.pick_latest(record, False)["tag"], "v0.1-beta")

    def test_feed_prerelease_is_not_shown_as_latest_when_beta_is_off(self):
        item = {"id": "demo", "repo": "owner/demo", "asset": r"\.elf$"}
        record = self.record()
        feed = {"tag": "v2.0-beta", "published": "2026-12-23"}
        with mock.patch.object(store, "_cache_get", return_value=None), \
                mock.patch.object(store, "feed_latest", return_value=feed), \
                mock.patch.object(store, "_releases_for", return_value=record) as rel:
            picked = store.latest_release_light(item, allow_beta=False)
        self.assertEqual(picked["tag"], "v1.0")
        self.assertEqual(picked["name"], "app.elf")
        self.assertTrue(rel.called)
        self.assertTrue(store._feed_tag_is_prerelease("v0.9.1-pre-8736bec"))
        self.assertFalse(store._feed_tag_is_prerelease("v1.10"))
        with mock.patch.object(store, "_cache_get", return_value=None), \
                mock.patch.object(store, "feed_latest", return_value=feed):
            picked = store.latest_release_light(item, allow_beta=True)
        self.assertEqual(picked["tag"], "v2.0-beta")
        self.assertTrue(picked.get("feed"))

    def test_pick_latest_tag_follows_the_beta_switch(self):
        releases = [
            {"tag": "v2.0-beta", "prerelease": True},
            {"tag": "v1.0", "prerelease": False},
        ]
        self.assertEqual(store.pick_latest_tag(releases, False), "v1.0")
        self.assertEqual(store.pick_latest_tag(releases, True), "v2.0-beta")
        only_beta = [{"tag": "v0.1-beta", "prerelease": True}]
        self.assertEqual(store.pick_latest_tag(only_beta, False), "v0.1-beta")
        self.assertEqual(store.pick_latest_tag([], False), "")

    def test_install_history_keeps_four_newest_records_per_item(self):
        work = tempfile.mkdtemp(prefix="store_history_test_")
        old_path = store.STORE_HISTORY_PATH
        store.STORE_HISTORY_PATH = os.path.join(work, "store_installs.json")
        try:
            for index in range(6):
                store.record_install("demo", {
                    "time": "2026-12-23 10:0%d:00" % index,
                    "tag": "v%d" % index, "asset": "app.elf", "backup": "b%d.elf" % index,
                })
            store.record_install("other", {"tag": "x", "asset": "other.elf"})
            rows = store.list_installs("demo")
            self.assertEqual([row["tag"] for row in rows], ["v5", "v4", "v3", "v2"])
            self.assertEqual(len(store.list_installs()), 5)
            self.assertEqual(store.list_installs("other")[0]["tag"], "x")
            self.assertEqual(store.get_install_record("demo", "b4.elf")["tag"], "v4")
            self.assertIsNone(store.get_install_record("demo", "b1.elf"))
            self.assertIsNone(store.get_install_record("demo", "missing.elf"))
            self.assertIsNone(store.get_install_record("other", "b4.elf"))
        finally:
            store.STORE_HISTORY_PATH = old_path
            shutil.rmtree(work, ignore_errors=True)


class SettingsHelpersTest(unittest.TestCase):
    def test_clean_consoles_drops_bad_entries_and_duplicates(self):
        rows = settings.clean_consoles([
            {"name": "Living room", "host": "192.0.2.18"},
            {"name": "Same again", "host": "192.0.2.18"},
            {"name": "", "host": "192.0.2.20"},
            {"name": "Bad", "host": "192.0.2.1 2"},
            "not a dict",
            {"name": "x" * 80, "host": "192.0.2.30"},
        ])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], {"name": "Living room", "host": "192.0.2.18"})
        self.assertEqual(rows[1]["name"], "192.0.2.20")
        self.assertEqual(len(rows[2]["name"]), 40)
        self.assertEqual(settings.clean_consoles("nope"), [])


if __name__ == "__main__":
    unittest.main()
