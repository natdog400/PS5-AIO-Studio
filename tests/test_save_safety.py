"""Tests for the save safety pack: delete a save on the PS5 after a fresh backup,
savedata.db row removal, delete_backup errors and restore size checks.

No PS5 and no network. A small fake FTP client keeps a file tree in memory.
Run from the project folder:
    PYTHONPATH=. python -m unittest discover -s tests -p "test_save_safety.py" -v
"""

import json
import os
import posixpath
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, savedb, saves, settings

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "savedata.sql")
CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}
USER = "testuser"
TITLE = "PPSA17221"
DB_REMOTE = savedb.db_remote_path(USER, "ps5")


class FakeFTP:
    """In-memory FTP tree for saves and savedb calls."""

    def __init__(self):
        self.children = {"/": []}
        self.files = {}
        self.texts = {}
        self.deleted = []
        self.uploaded = []
        self.fail_download = None
        self.tamper_size = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def add_file(self, path, data=b"data"):
        parts = [p for p in path.strip("/").split("/") if p]
        cur = ""
        for part in parts[:-1]:
            parent = cur or "/"
            cur = cur + "/" + part
            self.children.setdefault(parent, [])
            if part not in self.children[parent]:
                self.children[parent].append(part)
            self.children.setdefault(cur, [])
        parent = cur or "/"
        name = parts[-1]
        self.children.setdefault(parent, [])
        if name not in self.children[parent]:
            self.children[parent].append(name)
        self.files[path] = data
        return path

    def listdir(self, path):
        if path not in self.children:
            raise ftpclient.FTPError("550 %s: no such folder." % path)
        out = []
        for name in self.children[path]:
            full = posixpath.join(path, name)
            is_dir = full in self.children
            out.append({
                "name": name, "path": full, "dir": is_dir,
                "size": 0 if is_dir else len(self.files.get(full, b"")), "modified": "",
            })
        return out

    def download(self, remote, local):
        if self.fail_download and self.fail_download in remote:
            raise OSError("connection dropped")
        data = self.files[remote]
        with open(local, "wb") as f:
            f.write(data)

    def upload(self, local, remote, ensure_parent=False):
        with open(local, "rb") as f:
            data = f.read()
        if self.tamper_size:
            data = data + b"x" * self.tamper_size
        if remote not in self.files:
            parent = posixpath.dirname(remote) or "/"
            name = posixpath.basename(remote)
            if parent not in self.children:
                raise ftpclient.FTPError("550 %s: no such folder." % parent)
            if name not in self.children[parent]:
                self.children[parent].append(name)
        self.files[remote] = data
        self.uploaded.append(remote)

    def makedirs(self, path):
        parts = [p for p in path.strip("/").split("/") if p]
        cur = ""
        for part in parts:
            parent = cur or "/"
            cur = cur + "/" + part
            self.children.setdefault(parent, [])
            if part not in self.children[parent]:
                self.children[parent].append(part)
            self.children.setdefault(cur, [])

    def chmod(self, path, mode):
        pass

    def delete(self, path, is_dir=False):
        if is_dir:
            if path not in self.children:
                raise ftpclient.FTPError("550 %s: no such folder." % path)
            if self.children.get(path):
                raise ftpclient.FTPError("550 %s: folder is not empty." % path)
            self.children.pop(path, None)
            self.files.pop(path, None)
        else:
            if path not in self.files:
                raise ftpclient.FTPError("550 %s: no such file." % path)
            self.files.pop(path, None)
        parent = posixpath.dirname(path) or "/"
        name = posixpath.basename(path)
        if parent in self.children and name in self.children[parent]:
            self.children[parent].remove(name)
        self.deleted.append(path)

    def read_text(self, path, missing_ok=False, limit=512 * 1024):
        if path not in self.texts:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        return self.texts[path]

    def download_bytes(self, path, limit=512 * 1024):
        if path not in self.files:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        return self.files[path][:limit]


def make_db(path):
    db = sqlite3.connect(path)
    with open(FIXTURE, encoding="utf-8") as f:
        script = f.read()
    db.executescript("BEGIN;\n" + script + "\nCOMMIT;")
    db.close()
    with open(path, "rb") as f:
        return f.read()


def read_db_rows(raw, work):
    path = os.path.join(work, "read.db")
    with open(path, "wb") as f:
        f.write(raw)
    db = sqlite3.connect(path)
    rows = db.execute("SELECT title_id, dir_name FROM savedata ORDER BY id").fetchall()
    check = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    os.remove(path)
    return rows, check


class SaveSafetyCase(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio_save_safety_")
        self._old = (settings.SAVES_DIR, settings.TMP_DIR, settings.BACKUP_DIR)
        settings.SAVES_DIR = os.path.join(self.work, "saves")
        settings.TMP_DIR = os.path.join(self.work, "tmp")
        settings.BACKUP_DIR = os.path.join(self.work, "backups")
        for path in (settings.SAVES_DIR, settings.TMP_DIR, settings.BACKUP_DIR):
            os.makedirs(path, exist_ok=True)
        self.old_job = saves.job_status()

    def tearDown(self):
        settings.SAVES_DIR, settings.TMP_DIR, settings.BACKUP_DIR = self._old
        shutil.rmtree(self.work, ignore_errors=True)

    def client(self, ps5=True, with_db=True):
        ftp = FakeFTP()
        if ps5:
            ftp.add_file("/user/home/%s/savedata_prospero/%s/sdimg_save" % (USER, TITLE), b"A" * 64)
            ftp.add_file("/user/home/%s/savedata_prospero/%s/sdimg_save.bin" % (USER, TITLE), b"B" * 32)
            ftp.add_file("/user/home/%s/savedata_prospero/%s/meta/info.dat" % (USER, TITLE), b"C" * 10)
        else:
            ftp.add_file("/user/home/%s/savedata/%s/save.dat" % (USER, TITLE), b"D" * 20)
        if with_db:
            ftp.files[DB_REMOTE] = make_db(os.path.join(self.work, "make.db"))
        return ftp

    def patch(self, ftp):
        return mock.patch.object(saves.ftpclient, "PS5FTP", lambda cfg: ftp)


class DeletePs5Test(SaveSafetyCase):
    def test_confirm_is_required(self):
        ftp = self.client()
        with self.patch(ftp):
            with self.assertRaises(saves.SavesError) as ctx:
                saves.delete_ps5(CFG, USER, "ps5", TITLE)
        self.assertIn("confirm", str(ctx.exception).lower())
        self.assertEqual(ftp.deleted, [])
        self.assertEqual(len(ftp.files), 4)  # the database and the 3 save files stay

    def test_backup_then_delete_and_db_rows_removed(self):
        ftp = self.client()
        raw_db = ftp.files[DB_REMOTE]
        with self.patch(ftp):
            res = saves.delete_ps5(CFG, USER, "ps5", TITLE, confirm=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["dbUpdated"])
        self.assertEqual(res["remoteFiles"], 3)
        self.assertEqual(res["backupFiles"], 3)
        backup_dir = os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)
        self.assertEqual(res["backupDir"], backup_dir)
        with open(os.path.join(backup_dir, "sdimg_save"), "rb") as f:
            self.assertEqual(f.read(), b"A" * 64)
        with open(os.path.join(backup_dir, "meta", "info.dat"), "rb") as f:
            self.assertEqual(f.read(), b"C" * 10)
        with open(os.path.join(backup_dir, saves.META_NAME), encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual((meta["files"], meta["titleId"]), (3, TITLE))
        # The save folder is gone from the console.
        remote = "/user/home/%s/savedata_prospero/%s" % (USER, TITLE)
        self.assertNotIn(remote, ftp.children)
        self.assertFalse([p for p in ftp.files if p.startswith(remote + "/")])
        # Rows for the title are gone; other saves stay; the database passes the check.
        rows, check = read_db_rows(ftp.files[DB_REMOTE], self.work)
        self.assertEqual(check, "ok")
        self.assertFalse([r for r in rows if r[0] == TITLE])
        self.assertTrue([r for r in rows if r[0] == "PPSA01687"])
        # A copy of the old database is kept on the PC.
        db_backups = os.listdir(os.path.join(settings.BACKUP_DIR, "savedata", USER, "ps5"))
        self.assertEqual(len(db_backups), 1)
        self.assertIn("before-delete-%s" % TITLE, db_backups[0])
        self.assertIn("Deleted %s" % TITLE, res["message"])
        self.assertIn("fresh backup", res["message"])

    def test_failed_backup_keeps_the_ps5_save(self):
        ftp = self.client()
        ftp.fail_download = "sdimg_save"
        with self.patch(ftp):
            with self.assertRaises(saves.SavesError):
                saves.delete_ps5(CFG, USER, "ps5", TITLE, confirm=True)
        self.assertEqual(ftp.deleted, [])
        self.assertIn("/user/home/%s/savedata_prospero/%s/sdimg_save" % (USER, TITLE), ftp.files)
        self.assertFalse(os.path.isdir(os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)))

    def test_missing_save_folder_changes_nothing(self):
        ftp = FakeFTP()
        ftp.files[DB_REMOTE] = make_db(os.path.join(self.work, "make.db"))
        before = ftp.files[DB_REMOTE]
        with self.patch(ftp):
            with self.assertRaises(saves.SavesError) as ctx:
                saves.delete_ps5(CFG, USER, "ps5", TITLE, confirm=True)
        self.assertIn("not found", str(ctx.exception).lower())
        self.assertEqual(ftp.deleted, [])
        self.assertEqual(ftp.files[DB_REMOTE], before)
        self.assertFalse(os.path.isdir(os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)))

    def test_ps4_save_is_backed_up_and_deleted_without_db_change(self):
        ftp = self.client(ps5=False)
        with self.patch(ftp):
            res = saves.delete_ps5(CFG, USER, "ps4", TITLE, confirm=True)
        self.assertTrue(res["ok"])
        self.assertFalse(res["dbUpdated"])
        self.assertIn("PS5 saves only", res["dbNote"])
        self.assertEqual(res["remoteFiles"], 1)
        self.assertIn("/user/home/%s/savedata/%s/save.dat" % (USER, TITLE), ftp.deleted)
        backup_dir = os.path.join(settings.SAVES_DIR, USER, "ps4", TITLE)
        self.assertTrue(os.path.isfile(os.path.join(backup_dir, "save.dat")))

    def test_db_error_is_reported_but_the_deleted_save_is_backed_up(self):
        ftp = self.client(with_db=False)
        with self.patch(ftp):
            res = saves.delete_ps5(CFG, USER, "ps5", TITLE, confirm=True)
        self.assertTrue(res["ok"])
        self.assertFalse(res["dbUpdated"])
        self.assertIn("not updated", res["dbNote"])
        self.assertEqual(res["remoteFiles"], 3)
        backup_dir = os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)
        self.assertEqual(len([p for p in os.walk(backup_dir)][0][2]) >= 1, True)

    def test_old_backup_is_replaced_by_the_fresh_one(self):
        old = os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)
        os.makedirs(old)
        with open(os.path.join(old, "stale.bin"), "wb") as f:
            f.write(b"old")
        ftp = self.client()
        with self.patch(ftp):
            saves.delete_ps5(CFG, USER, "ps5", TITLE, confirm=True)
        self.assertFalse(os.path.exists(os.path.join(old, "stale.bin")))
        self.assertTrue(os.path.isfile(os.path.join(old, "sdimg_save")))



class SavedbRemoveTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio_savedb_remove_")
        self._old = (settings.TMP_DIR, settings.BACKUP_DIR)
        settings.TMP_DIR = os.path.join(self.work, "tmp")
        settings.BACKUP_DIR = os.path.join(self.work, "backups")
        os.makedirs(settings.TMP_DIR)
        os.makedirs(settings.BACKUP_DIR)

    def tearDown(self):
        settings.TMP_DIR, settings.BACKUP_DIR = self._old
        shutil.rmtree(self.work, ignore_errors=True)

    def test_remove_drops_only_that_title(self):
        raw = make_db(os.path.join(self.work, "make.db"))
        ftp = FakeFTP()
        ftp.files[DB_REMOTE] = raw
        res = savedb.remove(ftp, USER, "ps5", TITLE)
        self.assertEqual(sorted(res["removed"]), ["BedrockLevelInfoCache", "BedrockUserSettingsStorage", "BedrockWorld--TestWorld"])
        self.assertEqual(res["skipped"], "")
        self.assertTrue(os.path.isfile(res["backup"]))
        rows, check = read_db_rows(ftp.files[DB_REMOTE], self.work)
        self.assertEqual(check, "ok")
        self.assertFalse([r for r in rows if r[0] == TITLE])
        before, _ = read_db_rows(raw, self.work)
        self.assertEqual(len(rows), len(before) - 3)

    def test_remove_with_no_rows_skips_write(self):
        ftp = FakeFTP()
        ftp.files[DB_REMOTE] = make_db(os.path.join(self.work, "make.db"))
        before = ftp.files[DB_REMOTE]
        res = savedb.remove(ftp, USER, "ps5", "PPSA99999")
        self.assertEqual(res["removed"], [])
        self.assertIn("no rows", res["skipped"])
        self.assertEqual(ftp.uploaded, [])
        self.assertEqual(ftp.files[DB_REMOTE], before)

    def test_ps4_skip_does_not_read_the_database(self):
        ftp = FakeFTP()
        res = savedb.remove(ftp, USER, "ps4", TITLE)
        self.assertEqual(res["removed"], [])
        self.assertIn("PS5 saves only", res["skipped"])

    def test_bad_database_raises(self):
        ftp = FakeFTP()
        ftp.files[DB_REMOTE] = b"not a database"
        with self.assertRaises(savedb.SavedbError):
            savedb.remove(ftp, USER, "ps5", TITLE)


class DeleteBackupTest(SaveSafetyCase):
    def test_delete_backup_removes_folder_and_empty_parents(self):
        folder = os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)
        os.makedirs(folder)
        with open(os.path.join(folder, "sdimg_save"), "wb") as f:
            f.write(b"A")
        self.assertTrue(saves.delete_backup(USER, "ps5", TITLE))
        self.assertFalse(os.path.exists(folder))
        self.assertFalse(os.path.exists(os.path.dirname(folder)))

    def test_delete_backup_when_already_gone_is_ok(self):
        self.assertTrue(saves.delete_backup(USER, "ps5", TITLE))

    def test_delete_backup_reports_a_remove_error(self):
        folder = os.path.join(settings.SAVES_DIR, USER, "ps5", TITLE)
        os.makedirs(folder)
        with open(os.path.join(folder, "sdimg_save"), "wb") as f:
            f.write(b"A")
        with mock.patch.object(saves.shutil, "rmtree", side_effect=OSError("access denied")):
            with self.assertRaises(saves.SavesError) as ctx:
                saves.delete_backup(USER, "ps5", TITLE)
        self.assertIn("access denied", str(ctx.exception))
        self.assertTrue(os.path.isdir(folder))


class RestoreFeedbackTest(SaveSafetyCase):
    def make_backup(self):
        folder = os.path.join(settings.SAVES_DIR, USER, "ps4", TITLE)
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "save.dat"), "wb") as f:
            f.write(b"D" * 20)
        with open(os.path.join(folder, "sub", "part.bin"), "wb") as f:
            f.write(b"E" * 7)
        return folder

    def test_verify_restored_reports_bad_sizes(self):
        ftp = self.client(ps5=False)
        ftp.add_file("/user/home/%s/savedata/%s/sub/part.bin" % (USER, TITLE), b"E" * 7)
        uploaded = {"save.dat": 20, "sub/part.bin": 7}
        self.assertEqual(saves._verify_restored(ftp, "/user/home/%s/savedata/%s" % (USER, TITLE), uploaded), [])
        uploaded["save.dat"] = 21
        uploaded["sub/missing.bin"] = 1
        bad = saves._verify_restored(ftp, "/user/home/%s/savedata/%s" % (USER, TITLE), uploaded)
        self.assertEqual(bad, ["save.dat", "sub/missing.bin"])

    def test_restore_reports_size_check_and_restart_hint(self):
        self.make_backup()
        ftp = FakeFTP()  # no save folder yet: no pre-restore backup needed
        with self.patch(ftp), mock.patch.object(saves.savedb, "repair", lambda *a, **k: {"added": [], "updated": [], "skipped": ""}):
            saves._restore_worker(CFG, USER, "ps4", TITLE)
        job = saves.job_status()
        self.assertEqual(job["state"], "done", job)
        self.assertIn("matched the backup size", job["message"])
        self.assertIn("Restart the PS5", job["restartHint"])
        self.assertIn("Restart the PS5", job["message"])
        self.assertEqual(job["filesDone"], 2)
        self.assertEqual(ftp.files["/user/home/%s/savedata/%s/sub/part.bin" % (USER, TITLE)], b"E" * 7)

    def test_restore_size_mismatch_is_an_error(self):
        self.make_backup()
        ftp = FakeFTP()
        ftp.tamper_size = 5
        with self.patch(ftp), mock.patch.object(saves.savedb, "repair", lambda *a, **k: {"added": [], "updated": [], "skipped": ""}):
            saves._restore_worker(CFG, USER, "ps4", TITLE)
        job = saves.job_status()
        self.assertEqual(job["state"], "error")
        self.assertIn("do not match the backup size", job["error"])
        self.assertIn("save.dat", job["error"])


if __name__ == "__main__":
    unittest.main()
