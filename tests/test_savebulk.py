import json
import os
import posixpath
import shutil
import tempfile
import time
import unittest
from unittest import mock

from ps5link import ftpclient, savebulk, saves, settings

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    """PS5FTP stand-in with folders and files in memory."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.on_download = None
        self.fail_download = None
        self.connections = 0

    def __enter__(self):
        self.connections += 1
        return self

    def __exit__(self, *exc):
        return False

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data):
        path = posixpath.normpath(path)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return out

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if self.fail_download and self.fail_download(remote):
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as handle:
            handle.write(self.files[remote])
        if self.on_download:
            self.on_download(remote)


def wait_job(started=None, timeout=6.0):
    # started may be the dict from savebulk.start(...); the job is already running.
    end = time.time() + timeout
    while time.time() < end:
        status = savebulk.job_status()
        if not status["active"] and status["state"] not in ("idle", "running"):
            return status
        time.sleep(0.01)
    raise AssertionError("Save bulk job did not finish in time: %r" % savebulk.job_status())


def add_save_tree(ftp, extra=True):
    ftp.add_dir("/user/home")
    ftp.add_file("/user/home/1000/savedata_prospero/PPSA21783/sdimg", b"0123456789")
    ftp.add_file("/user/home/1000/savedata_prospero/PPSA21783/sce_sys/param.bin", b"12345")
    ftp.add_file("/user/home/1000/savedata/CUSA12345/savedata0", b"abc")
    ftp.add_file("/user/home/2000/savedata_prospero/PPSA21783/sdimg", b"wxyz")
    if extra:
        ftp.add_file("/user/home/1000/savedata_prospero/notes/readme.txt", b"not a save")
        ftp.add_file("/user/home/bad user/savedata_prospero/PPSA11111/x", b"bad user")
        ftp.add_file("/user/home/1000/other/PPSA11111/x", b"not a save platform")


class SaveBulkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-savebulk-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.saves_dir = os.path.join(self.temp, "saves")
        self.tmp_dir = os.path.join(self.temp, "tmp")
        os.makedirs(self.tmp_dir)
        self.ftp = FakeFTP()
        add_save_tree(self.ftp)
        patches = [
            mock.patch.object(settings, "SAVES_DIR", self.saves_dir),
            mock.patch.object(settings, "TMP_DIR", self.tmp_dir),
            mock.patch.object(ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with savebulk._job_lock:
            savebulk._job.clear()
            savebulk._job.update(savebulk._empty_job())

    def backup_path(self, user, platform, title_id):
        return os.path.join(self.saves_dir, user, platform, title_id)

    def read_bytes(self, *parts):
        with open(os.path.join(*parts), "rb") as handle:
            return handle.read()

    def test_backup_all_writes_files_and_meta_then_skips_existing(self):
        before = dict(self.ftp.files)
        started = savebulk.start(CFG)
        self.assertTrue(started["ok"])
        self.assertTrue(started["job"]["active"])
        self.assertEqual(started["job"]["state"], "running")
        status = wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"], status["skipped"]), (3, 3, 0))
        self.assertEqual(status["failed"], [])
        self.assertEqual((status["filesDone"], status["filesTotal"]), (4, 4))
        self.assertEqual((status["bytesDone"], status["bytesTotal"]), (22, 22))
        self.assertIsNone(status["current"])
        self.assertIn("Saved 3 save(s) (4 files, 22 B) to this PC.", status["message"])
        # Files and the metadata file are in the same place as the single-save backup.
        folder = self.backup_path("1000", "ps5", "PPSA21783")
        self.assertEqual(self.read_bytes(folder, "sdimg"), b"0123456789")
        self.assertEqual(self.read_bytes(folder, "sce_sys", "param.bin"), b"12345")
        self.assertEqual(self.read_bytes(self.backup_path("1000", "ps4", "CUSA12345"), "savedata0"), b"abc")
        self.assertEqual(self.read_bytes(self.backup_path("2000", "ps5", "PPSA21783"), "sdimg"), b"wxyz")
        with open(os.path.join(folder, saves.META_NAME), "r", encoding="utf-8") as handle:
            meta = json.load(handle)
        self.assertEqual(meta["user"], "1000")
        self.assertEqual(meta["platform"], "ps5")
        self.assertEqual(meta["titleId"], "PPSA21783")
        self.assertEqual((meta["files"], meta["size"]), (2, 15))
        self.assertEqual(meta["source"], "/user/home/1000/savedata_prospero/PPSA21783")
        self.assertTrue(meta["backedUp"])
        # Not-a-save folders were ignored; no temp files left; console unchanged.
        self.assertFalse(os.path.exists(self.backup_path("1000", "ps5", "PPSA11111")))
        self.assertFalse(os.path.exists(os.path.join(self.saves_dir, "bad user")))
        self.assertEqual(os.listdir(self.tmp_dir), [])
        self.assertEqual(self.ftp.files, before)
        self.assertFalse(any(name.endswith(".part") for _root, _dirs, names in os.walk(self.saves_dir) for name in names))
        # Second run without refresh skips everything.
        self.ftp.add_file("/user/home/1000/savedata_prospero/PPSA21783/extra.bin", b"new")
        savebulk.start(CFG)
        status = wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"], status["skipped"]), (3, 0, 3))
        self.assertEqual(status["failed"], [])
        self.assertIn("already had a backup", status["message"])
        self.assertNotIn("Saved 3", status["message"])
        self.assertFalse(os.path.exists(os.path.join(folder, "extra.bin")))
        self.assertEqual(self.read_bytes(folder, "sdimg"), b"0123456789")

    def test_refresh_recopies_all_saves(self):
        wait_job(savebulk.start(CFG))
        folder = self.backup_path("1000", "ps5", "PPSA21783")
        self.ftp.add_file("/user/home/1000/savedata_prospero/PPSA21783/sdimg", b"NEW-DATA-12")
        self.ftp.add_file("/user/home/1000/savedata_prospero/PPSA21783/extra.bin", b"extra")
        status = wait_job(savebulk.start(CFG, refresh=True))
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"], status["skipped"]), (3, 3, 0))
        self.assertEqual(self.read_bytes(folder, "sdimg"), b"NEW-DATA-12")
        self.assertEqual(self.read_bytes(folder, "extra.bin"), b"extra")
        self.assertFalse(any(".old-" in name for name in os.listdir(os.path.join(self.saves_dir, "1000", "ps5"))))
        with open(os.path.join(folder, saves.META_NAME), "r", encoding="utf-8") as handle:
            meta = json.load(handle)
        self.assertEqual((meta["files"], meta["size"]), (3, 21))

    def test_ids_filter_and_missing_id(self):
        ids = [
            {"user": "1000", "platform": "ps5", "titleId": "PPSA21783"},
            {"user": "1000", "platform": "ps5", "titleId": "PPSA99999"},
        ]
        status = wait_job(savebulk.start(CFG, ids=ids))
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"], status["skipped"]), (1, 1, 0))
        self.assertEqual(len(status["failed"]), 1)
        failed = status["failed"][0]
        self.assertEqual((failed["user"], failed["platform"], failed["titleId"]), ("1000", "ps5", "PPSA99999"))
        self.assertIn("not found", failed["error"])
        self.assertIn("1 save(s) failed", status["message"])
        self.assertTrue(os.path.isdir(self.backup_path("1000", "ps5", "PPSA21783")))
        self.assertFalse(os.path.exists(self.backup_path("1000", "ps4", "CUSA12345")))
        self.assertFalse(os.path.exists(self.backup_path("2000", "ps5", "PPSA21783")))

    def test_all_ids_missing_is_an_error(self):
        ids = [{"user": "1000", "platform": "ps5", "titleId": "PPSA99999"}]
        status = wait_job(savebulk.start(CFG, ids=ids))
        self.assertEqual(status["state"], "error", status)
        self.assertEqual((status["total"], status["done"]), (0, 0))
        self.assertEqual(len(status["failed"]), 1)
        self.assertIn("not found", status["error"])
        self.assertFalse(os.path.exists(self.saves_dir))

    def test_cancel_mid_run_keeps_finished_saves(self):
        def on_download(remote):
            if remote == "/user/home/2000/savedata_prospero/PPSA21783/sdimg":
                savebulk.cancel()

        self.ftp.on_download = on_download
        self.assertFalse(savebulk.cancel())
        status = wait_job(savebulk.start(CFG))
        self.assertEqual(status["state"], "cancelled", status)
        self.assertIn("cancelled", status["message"])
        self.assertIn("Nothing on the PS5 was changed", status["message"])
        self.assertTrue(os.path.isfile(os.path.join(self.backup_path("1000", "ps4", "CUSA12345"), "savedata0")))
        self.assertTrue(os.path.isfile(os.path.join(self.backup_path("1000", "ps5", "PPSA21783"), "sdimg")))
        self.assertFalse(os.path.exists(self.backup_path("2000", "ps5", "PPSA21783")))
        self.assertEqual(os.listdir(self.tmp_dir), [])
        self.assertFalse(any(name.endswith(".part") for _root, _dirs, names in os.walk(self.saves_dir) for name in names))
        self.assertFalse(savebulk.job_status()["active"])

    def test_one_bad_save_lands_in_failed_and_others_finish(self):
        self.ftp.fail_download = lambda remote: "/2000/" in remote
        status = wait_job(savebulk.start(CFG))
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"]), (3, 2))
        self.assertEqual(len(status["failed"]), 1)
        failed = status["failed"][0]
        self.assertEqual((failed["user"], failed["platform"], failed["titleId"]), ("2000", "ps5", "PPSA21783"))
        self.assertIn("550", failed["error"])
        self.assertIn("Saved 2 save(s) (3 files, 18 B) to this PC.", status["message"])
        self.assertIn("1 save(s) failed", status["message"])
        self.assertEqual((status["filesDone"], status["filesTotal"]), (3, 3))
        self.assertEqual((status["bytesDone"], status["bytesTotal"]), (18, 18))
        self.assertTrue(os.path.isdir(self.backup_path("1000", "ps5", "PPSA21783")))
        self.assertFalse(os.path.exists(self.backup_path("2000", "ps5", "PPSA21783")))
        self.assertEqual(os.listdir(self.tmp_dir), [])
        self.assertEqual(savebulk.job_status()["failed"][0]["titleId"], "PPSA21783")

    def test_no_saves_on_the_ps5(self):
        self.ftp = FakeFTP()
        self.ftp.add_dir("/user/home/1000/savedata_prospero")
        status = wait_job(savebulk.start(CFG))
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["total"], status["done"], status["skipped"], status["failed"]), (0, 0, 0, []))
        self.assertIn("No saves were found", status["message"])

    def test_ftp_error_on_discovery_sets_error(self):
        self.ftp.dirs = {"/"}  # /user/home is missing
        status = wait_job(savebulk.start(CFG))
        self.assertEqual(status["state"], "error", status)
        self.assertIn("550", status["error"])
        self.assertIn("550", status["message"])
        self.assertFalse(status["active"])

    def test_second_start_refused_and_bad_input(self):
        with savebulk._job_lock:
            savebulk._job["active"] = True
        try:
            with self.assertRaises(savebulk.SaveBulkError) as ctx:
                savebulk.start(CFG)
            self.assertIn("already running", str(ctx.exception))
        finally:
            with savebulk._job_lock:
                savebulk._job["active"] = False
        with self.assertRaises(savebulk.SaveBulkError) as ctx:
            savebulk.start({"host": ""})
        self.assertIn("No PS5 address is set", str(ctx.exception))
        with self.assertRaises(savebulk.SaveBulkError):
            savebulk.start(CFG, ids=[])
        with self.assertRaises(savebulk.SaveBulkError):
            savebulk.start(CFG, ids=[{"user": "../escape", "platform": "ps5", "titleId": "PPSA21783"}])
        with self.assertRaises(savebulk.SaveBulkError):
            savebulk.start(CFG, ids=[{"user": "1000", "platform": "xbox", "titleId": "PPSA21783"}])
        with self.assertRaises(savebulk.SaveBulkError):
            savebulk.start(CFG, ids="nope")
        self.assertFalse(savebulk.job_status()["active"])
        self.assertEqual(savebulk.job_status()["state"], "idle")

    def test_job_status_copies_nested_values(self):
        with savebulk._job_lock:
            savebulk._job.update({
                "active": True, "state": "running", "current": {"user": "1000", "platform": "ps5", "titleId": "PPSA21783"},
                "failed": [{"user": "1000", "platform": "ps5", "titleId": "PPSA99999", "error": "x"}],
            })
        snap = savebulk.job_status()
        snap["current"]["titleId"] = "CHANGED"
        snap["failed"][0]["error"] = "CHANGED"
        snap["failed"].append({})
        fresh = savebulk.job_status()
        self.assertEqual(fresh["current"]["titleId"], "PPSA21783")
        self.assertEqual(len(fresh["failed"]), 1)
        self.assertEqual(fresh["failed"][0]["error"], "x")

    def test_empty_backup_folder_is_not_treated_as_a_backup(self):
        empty = self.backup_path("1000", "ps5", "PPSA21783")
        os.makedirs(empty)
        status = wait_job(savebulk.start(CFG))
        self.assertEqual(status["state"], "done", status)
        self.assertEqual((status["done"], status["skipped"]), (3, 0))
        self.assertEqual(self.read_bytes(empty, "sdimg"), b"0123456789")


if __name__ == "__main__":
    unittest.main()
