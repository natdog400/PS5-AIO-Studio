"""Tests for nexHEN config snapshots, app update check, settings file, meta fallback and send log."""

import json
import os
import shutil
import tempfile
import unittest
import urllib.error
from unittest import mock

import app as app_module
from ps5link import appupdate, ftpclient, saves, settings, snapshots, store


class FakeFTP:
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
        data = self.files[path]
        text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
        return text[:limit]

    def write_text(self, path, text, ensure_parent=False):
        self.files[path] = text
        self.writes.append(path)

    def listdir(self, path):
        if path not in self.folders:
            raise ftpclient.FTPError("550 %s: no such folder." % path)
        return list(self.folders[path])


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio-snap-")
        self.old_backup = settings.BACKUP_DIR
        settings.BACKUP_DIR = self.work
        self.cfg = {"host": "192.0.2.10"}
        self.files = {
            "/data/nexHEN/config.ini": "[general]\nfan.target=91\n",
            "/data/nexHEN/payloads.ini": "[payloads]\nps5-exporter.elf=1\n",
            "/data/nexHEN/plugins.ini": "; empty\n",
        }
        self.fake = FakeFTP(files=self.files)

    def tearDown(self):
        settings.BACKUP_DIR = self.old_backup
        shutil.rmtree(self.work, ignore_errors=True)

    def _patch_ftp(self):
        return mock.patch.object(snapshots.ftpclient, "PS5FTP", side_effect=lambda cfg: self.fake)

    def test_save_list_restore_and_delete(self):
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg)
            self.assertEqual(sorted(snap["files"]), ["config.ini", "payloads.ini", "plugins.ini"])
            self.assertEqual(snap["files"]["config.ini"]["sha256"], __import__("hashlib").sha256(self.files["/data/nexHEN/config.ini"].encode()).hexdigest())
            listed = snapshots.list_snapshots()
            self.assertEqual([s["id"] for s in listed], [snap["id"]])
            self.fake.files["/data/nexHEN/config.ini"] = "[general]\nfan.target=30\n"
            self.fake.writes.clear()
            result = snapshots.restore_snapshot(self.cfg, snap["id"])
            self.assertEqual(result["restored"], ["config.ini", "payloads.ini", "plugins.ini"])
            self.assertEqual(self.fake.files["/data/nexHEN/config.ini"], self.files["/data/nexHEN/config.ini"])
            self.assertEqual(sorted(self.fake.writes), [
                "/data/nexHEN/config.ini", "/data/nexHEN/payloads.ini", "/data/nexHEN/plugins.ini",
            ])
            after = snapshots.list_snapshots()
            self.assertEqual(len(after), 2)
            before_snap = next(s for s in after if s["id"] == result["before"])
            self.assertEqual(before_snap["note"], "before restore of " + snap["id"])
            self.assertTrue(os.path.isfile(os.path.join(self.work, "nexhen", result["before"], "config.ini")))
            snapshots.delete_snapshot(snap["id"])
            self.assertEqual(len(snapshots.list_snapshots()), 1)

    def test_snapshot_checks_and_safety(self):
        with self._patch_ftp():
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.save_snapshot({"host": ""})
            empty = FakeFTP(files={})
            with mock.patch.object(snapshots.ftpclient, "PS5FTP", side_effect=lambda cfg: empty):
                with self.assertRaises(snapshots.SnapshotError):
                    snapshots.save_snapshot(self.cfg)
            snap = snapshots.save_snapshot(self.cfg)
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.restore_snapshot(self.cfg, "../outside")
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.delete_snapshot("nope")
            with open(os.path.join(self.work, "nexhen", snap["id"], "config.ini"), "w", encoding="utf-8") as f:
                f.write("changed")
            with self.assertRaises(snapshots.SnapshotError) as ctx:
                snapshots.restore_snapshot(self.cfg, snap["id"])
            self.assertIn("damaged", str(ctx.exception))
            self.assertEqual(self.fake.writes, [])


class AppUpdateTest(unittest.TestCase):
    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, limit=-1):
            return self.payload

    def test_release_result(self):
        newer = appupdate.check_release({"tag_name": "v99.0", "name": "PS5-AIO-Studio v99.0", "html_url": "https://example.test/r", "body": "notes"})
        self.assertTrue(newer["update_available"])
        self.assertEqual(newer["latest"], "99.0")
        self.assertEqual(newer["current"], app_module.__version__)
        self.assertEqual(newer["url"], "https://example.test/r")
        older = appupdate.check_release({"tag_name": "v1.0"})
        self.assertFalse(older["update_available"])
        self.assertFalse(older["rebuilt"])
        self.assertIn("/natdog400/PS5-AIO-Studio/releases/latest", appupdate.API_URL)

    def test_same_version_with_a_different_exe_is_a_rebuilt_release(self):
        ver = app_module.__version__
        tag = "v" + ver
        release = {
            "tag_name": tag,
            "html_url": "https://example.test/r",
            "assets": [{"name": "PS5-AIO-Studio-%s.exe" % tag, "digest": "sha256:" + "b" * 64}],
        }
        with mock.patch.object(appupdate, "local_exe_sha256", return_value="a" * 64):
            res = appupdate.check_release(release)
        self.assertTrue(res["update_available"])
        self.assertTrue(res["rebuilt"])
        with mock.patch.object(appupdate, "local_exe_sha256", return_value="b" * 64):
            same = appupdate.check_release(release)
        self.assertFalse(same["update_available"])
        self.assertFalse(same["rebuilt"])
        # Running from Python source has no local .exe to compare.
        with mock.patch.object(appupdate, "local_exe_sha256", return_value=""):
            dev = appupdate.check_release(release)
        self.assertFalse(dev["update_available"])
        # A release with no exe asset or no digest is not treated as rebuilt.
        with mock.patch.object(appupdate, "local_exe_sha256", return_value="a" * 64):
            self.assertFalse(appupdate.check_release({"tag_name": tag})["update_available"])
            plain = {"tag_name": tag, "assets": [{"name": "PS5-AIO-Studio-%s.exe" % tag}]}
            self.assertFalse(appupdate.check_release(plain)["update_available"])

    def test_latest_release_reads_github_and_handles_errors(self):
        appupdate.clear_cache()
        payload = json.dumps({"tag_name": "v99.1", "name": "New", "html_url": "https://example.test/new"}).encode()
        with mock.patch.object(appupdate.urllib.request, "urlopen", return_value=self.FakeResponse(payload)):
            res = appupdate.latest_release()
        self.assertTrue(res["update_available"])
        self.assertEqual(res["tag"], "v99.1")
        with mock.patch.object(appupdate.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(appupdate.AppUpdateError) as ctx:
                appupdate.latest_release(refresh=True)
        self.assertIn("Cannot reach GitHub", str(ctx.exception))
        appupdate.clear_cache()


class SettingsFileTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio-settings-")
        self.old = (settings.DATA_DIR, settings.CONFIG_PATH)
        settings.DATA_DIR = self.work
        settings.CONFIG_PATH = os.path.join(self.work, "config.json")
        settings.ensure_dirs()

    def tearDown(self):
        settings.DATA_DIR, settings.CONFIG_PATH = self.old
        shutil.rmtree(self.work, ignore_errors=True)

    def test_export_leaves_token_out_and_import_keeps_it(self):
        settings.save({
            "host": "192.0.2.10", "ftp_port": 2121, "elf_port": 9021, "pkg_port": 9090,
            "sh_port": 2323, "klog_port": 3232, "ftp_user": "u", "ftp_pass": "p",
            "github_token": "secret-token", "store_betas": True,
            "consoles": [{"name": "Living room", "host": "192.0.2.10"}],
        })
        exported = settings.export_settings()
        self.assertEqual(exported["kind"], "ps5-aio-studio-settings")
        self.assertNotIn("github_token", exported["settings"])
        self.assertEqual(exported["settings"]["host"], "192.0.2.10")
        self.assertTrue(exported["settings"]["store_betas"])
        exported["settings"]["host"] = "192.0.2.20"
        exported["settings"]["store_betas"] = False
        parsed = json.loads(json.dumps(exported))
        saved = settings.import_settings(parsed)
        self.assertEqual(saved["host"], "192.0.2.20")
        self.assertFalse(saved["store_betas"])
        self.assertEqual(saved["github_token"], "secret-token")
        self.assertEqual(saved["consoles"], [{"name": "Living room", "host": "192.0.2.10"}])
        with self.assertRaises(ValueError):
            settings.import_settings({"kind": "other", "version": 1, "settings": {}})
        bad = json.loads(json.dumps(exported))
        bad["settings"]["ftp_port"] = 99999
        with self.assertRaises(ValueError):
            settings.import_settings(bad)


class SavesMetaFallbackTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio-saves-")
        self.old = settings.SAVES_DIR
        settings.SAVES_DIR = self.work

    def tearDown(self):
        settings.SAVES_DIR = self.old
        shutil.rmtree(self.work, ignore_errors=True)

    def test_old_meta_file_is_read_and_not_counted(self):
        folder = os.path.join(self.work, "1000", "ps5", "PPSA21783")
        os.makedirs(folder)
        with open(os.path.join(folder, "prospero-save.json"), "w", encoding="utf-8") as f:
            json.dump({"user": "1000", "platform": "ps5", "titleId": "PPSA21783", "files": 1, "size": 10, "backedUp": "2026-01-01 10:00"}, f)
        with open(os.path.join(folder, "sdimg"), "wb") as f:
            f.write(b"0123456789")
        rows = saves.list_backups()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["titleId"], "PPSA21783")
        self.assertEqual(rows[0]["files"], 1)
        self.assertEqual(rows[0]["backedUp"], "2026-01-01 10:00")
        info = saves.backup_files("1000", "ps5", "PPSA21783")
        self.assertEqual([item["name"] for item in info["files"]], ["sdimg"])
        self.assertEqual(info["meta"]["user"], "1000")


class PayloadLogTest(unittest.TestCase):
    class FakeReader:
        def __init__(self, lines=None, fail=False):
            self.lines = lines or []
            self.fail = fail
            self.ensured = 0

        def ensure(self, cfg):
            self.ensured += 1
            if self.fail:
                raise OSError("no klog")

        def status(self, since):
            return {"lines": [{"text": text} for text in self.lines]}

    def test_log_tail_returns_last_lines(self):
        reader = self.FakeReader(["one", "two", "three"])
        with mock.patch.object(app_module.klog, "reader", reader):
            lines = app_module.Handler._payload_log_tail(None, {"host": "192.0.2.10"}, wait=0, limit=2)
        self.assertEqual(lines, ["two", "three"])
        self.assertEqual(reader.ensured, 1)
        with mock.patch.object(app_module.klog, "reader", reader):
            self.assertEqual(app_module.Handler._payload_log_tail(None, {"host": ""}, wait=0), [])
        self.assertEqual(reader.ensured, 1)
        failing = self.FakeReader(fail=True)
        with mock.patch.object(app_module.klog, "reader", failing):
            self.assertEqual(app_module.Handler._payload_log_tail(None, {"host": "192.0.2.10"}, wait=0), [])


class BackupRootsTest(unittest.TestCase):
    def test_old_backup_folder_is_listed_and_new_folder_wins(self):
        handler = app_module.Handler.__new__(app_module.Handler)
        handler._ftp_tree_stats = lambda client, path: (1, 100)
        handler._remote_param_version = lambda client, path: ("01.060.000", "Padrino Store")
        old_entry = {"name": "PPSA99059", "dir": True, "path": "/data/prospero-studio-backup/PPSA99059"}
        old_only = {"name": "PPSA11111", "dir": True, "path": "/data/prospero-studio-backup/PPSA11111"}
        new_entry = {"name": "PPSA99059", "dir": True, "path": "/data/ps5-aio-studio-backup/PPSA99059"}
        fake = FakeFTP(folders={
            "/data/prospero-studio-backup": [old_entry, old_only],
            "/data/ps5-aio-studio-backup": [new_entry],
        })
        found = app_module.Handler._store_backups(handler, fake)
        self.assertEqual(found["root"], "/data/ps5-aio-studio-backup")
        paths = {item["name"]: item["path"] for item in found["backups"]}
        self.assertEqual(paths["PPSA99059"], "/data/ps5-aio-studio-backup/PPSA99059")
        self.assertEqual(paths["PPSA11111"], "/data/prospero-studio-backup/PPSA11111")
        self.assertEqual(found["total_size"], 200)


if __name__ == "__main__":
    unittest.main()
