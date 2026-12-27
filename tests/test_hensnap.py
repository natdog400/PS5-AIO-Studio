"""Tests for etaHEN and OnionHEN config snapshots (added to snapshots.py)."""

import hashlib
import os
import shutil
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, settings, snapshots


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


class HenSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio-hensnap-")
        self.old_backup = settings.BACKUP_DIR
        settings.BACKUP_DIR = self.work
        self.cfg = {"host": "192.0.2.10"}
        self.fake = FakeFTP(files={})

    def tearDown(self):
        settings.BACKUP_DIR = self.old_backup
        shutil.rmtree(self.work, ignore_errors=True)

    def _patch_ftp(self):
        return mock.patch.object(snapshots.ftpclient, "PS5FTP", side_effect=lambda cfg: self.fake)

    def test_etahen_save_list_restore_delete(self):
        self.fake.files["/data/etaHEN/config.ini"] = "FTP = 1\nKlog = 0\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg, hen="etahen")
            self.assertEqual(snap["hen"], "etahen")
            self.assertEqual(snap["label"], "etaHEN")
            self.assertEqual(sorted(snap["files"]), ["config.ini"])
            self.assertEqual(snap["paths"]["config.ini"], "/data/etaHEN/config.ini")
            self.assertEqual(
                snap["files"]["config.ini"]["sha256"],
                hashlib.sha256("FTP = 1\nKlog = 0\n".encode()).hexdigest(),
            )
            saved_file = os.path.join(self.work, "etahen", snap["id"], "config.ini")
            self.assertTrue(os.path.isfile(saved_file))
            listed = snapshots.list_snapshots("etahen")
            self.assertEqual([s["id"] for s in listed], [snap["id"]])
            self.assertEqual(listed[0]["hen"], "etahen")
            self.assertEqual(listed[0]["label"], "etaHEN")
            # The nexHEN list is a different folder.
            self.assertEqual(snapshots.list_snapshots(), [])
            self.fake.files["/data/etaHEN/config.ini"] = "FTP = 0\nKlog = 0\n"
            self.fake.writes.clear()
            result = snapshots.restore_snapshot(self.cfg, snap["id"], hen="etahen")
            self.assertEqual(result["restored"], ["config.ini"])
            self.assertEqual(result["hen"], "etahen")
            self.assertEqual(result["label"], "etaHEN")
            self.assertEqual(self.fake.files["/data/etaHEN/config.ini"], "FTP = 1\nKlog = 0\n")
            self.assertEqual(self.fake.writes, ["/data/etaHEN/config.ini"])
            after = snapshots.list_snapshots("etahen")
            self.assertEqual(len(after), 2)
            before_snap = next(s for s in after if s["id"] == result["before"])
            self.assertEqual(before_snap["note"], "before restore of " + snap["id"])
            self.assertTrue(os.path.isfile(os.path.join(self.work, "etahen", result["before"], "config.ini")))
            snapshots.delete_snapshot(snap["id"], hen="etahen")
            self.assertEqual([s["id"] for s in snapshots.list_snapshots("etahen")], [result["before"]])

    def test_onionhen_alt_path_is_read_and_restored_to_same_path(self):
        alt = "/user/data/OnionHEN/config.ini"
        self.fake.files[alt] = "[toolbox]\nlanguage=system\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg, hen="onionhen")
            self.assertEqual(snap["hen"], "onionhen")
            self.assertEqual(snap["paths"]["config.ini"], alt)
            self.assertEqual(snap["missing"], [])
            self.assertTrue(os.path.isfile(os.path.join(self.work, "onionhen", snap["id"], "config.ini")))
            del self.fake.files[alt]
            self.fake.writes.clear()
            result = snapshots.restore_snapshot(self.cfg, snap["id"], hen="onionhen")
            self.assertEqual(result["restored"], ["config.ini"])
            self.assertEqual(result["before"], "")
            self.assertEqual(self.fake.writes, [alt])
            self.assertEqual(self.fake.files[alt], "[toolbox]\nlanguage=system\n")
            # The restore did not make an empty safety snapshot.
            self.assertEqual(len(snapshots.list_snapshots("onionhen")), 1)

    def test_onionhen_uses_primary_path_when_it_exists(self):
        self.fake.files["/data/OnionHEN/config.ini"] = "[toolbox]\nlanguage=en\n"
        self.fake.files["/data/onionHEN/config.ini"] = "[toolbox]\nlanguage=de\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg, hen="onionhen")
        self.assertEqual(snap["paths"]["config.ini"], "/data/OnionHEN/config.ini")

    def test_missing_files_error_names_hen_and_paths(self):
        with self._patch_ftp():
            with self.assertRaises(snapshots.SnapshotError) as ctx:
                snapshots.save_snapshot(self.cfg, hen="etahen")
            msg = str(ctx.exception)
            self.assertIn("etaHEN", msg)
            self.assertIn("/data/etaHEN/config.ini", msg)
            with self.assertRaises(snapshots.SnapshotError) as ctx2:
                snapshots.save_snapshot(self.cfg, hen="onionhen")
            msg2 = str(ctx2.exception)
            self.assertIn("OnionHEN", msg2)
            self.assertIn("/data/OnionHEN/config.ini", msg2)
            self.assertIn("/user/data/OnionHEN/config.ini", msg2)

    def test_unknown_hen_is_refused(self):
        self.fake.files["/data/etaHEN/config.ini"] = "FTP = 1\n"
        with self._patch_ftp():
            for call in (
                lambda: snapshots.save_snapshot(self.cfg, hen="goldhen"),
                lambda: snapshots.list_snapshots("goldhen"),
                lambda: snapshots.delete_snapshot("20260101-000000", hen="goldhen"),
                lambda: snapshots.restore_snapshot(self.cfg, "20260101-000000", hen="goldhen"),
            ):
                with self.assertRaises(snapshots.SnapshotError) as ctx:
                    call()
                self.assertIn("Unknown HEN", str(ctx.exception))
        self.assertEqual(self.fake.writes, [])

    def test_nexhen_default_behaviour_is_unchanged(self):
        self.fake.files["/data/nexHEN/config.ini"] = "[general]\nfan.target=91\n"
        self.fake.files["/data/nexHEN/plugins.ini"] = "; empty\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg)
            self.assertEqual(snap["hen"], "nexhen")
            self.assertEqual(sorted(snap["files"]), ["config.ini", "plugins.ini"])
            self.assertTrue(os.path.isfile(os.path.join(self.work, "nexhen", snap["id"], "config.ini")))
            listed = snapshots.list_snapshots()
            self.assertEqual(listed[0]["hen"], "nexhen")
            self.assertEqual(listed[0]["label"], "nexHEN")
            self.fake.files["/data/nexHEN/config.ini"] = "changed\n"
            result = snapshots.restore_snapshot(self.cfg, snap["id"])
            self.assertEqual(result["restored"], ["config.ini", "plugins.ini"])
            self.assertEqual(self.fake.files["/data/nexHEN/config.ini"], "[general]\nfan.target=91\n")
            self.assertEqual(sorted(self.fake.writes), ["/data/nexHEN/config.ini", "/data/nexHEN/plugins.ini"])

    def test_damaged_snapshot_is_refused_without_writes(self):
        self.fake.files["/data/etaHEN/config.ini"] = "FTP = 1\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg, hen="etahen")
            with open(os.path.join(self.work, "etahen", snap["id"], "config.ini"), "w", encoding="utf-8") as f:
                f.write("changed on disk")
            self.fake.writes.clear()
            with self.assertRaises(snapshots.SnapshotError) as ctx:
                snapshots.restore_snapshot(self.cfg, snap["id"], hen="etahen")
            self.assertIn("damaged", str(ctx.exception))
        self.assertEqual(self.fake.writes, [])

    def test_snapshot_id_is_scoped_to_its_hen(self):
        self.fake.files["/data/etaHEN/config.ini"] = "FTP = 1\n"
        self.fake.files["/data/OnionHEN/config.ini"] = "[toolbox]\nlanguage=system\n"
        with self._patch_ftp():
            snap = snapshots.save_snapshot(self.cfg, hen="etahen")
            with self.assertRaises(snapshots.SnapshotError) as ctx:
                snapshots.restore_snapshot(self.cfg, snap["id"], hen="onionhen")
            self.assertIn("not on this PC", str(ctx.exception))
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.delete_snapshot(snap["id"], hen="onionhen")
        self.assertEqual(len(snapshots.list_snapshots("etahen")), 1)
        self.assertEqual(snapshots.list_snapshots("onionhen"), [])

    def test_bad_snapshot_name_and_missing_host(self):
        with self._patch_ftp():
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.save_snapshot({"host": ""}, hen="etahen")
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.delete_snapshot("../outside", hen="etahen")
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.delete_snapshot("nope", hen="etahen")
            with self.assertRaises(snapshots.SnapshotError):
                snapshots.delete_snapshot("20260101-000000", hen="etahen")


if __name__ == "__main__":
    unittest.main()
