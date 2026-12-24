"""Local tests for the PS5 save list repair (ps5link/savedb.py).

These tests need no PS5 and no network. They run savedb.repair against a small
fake FTP client and copies of a real console savedata.db. The account ID and
user ID in that database are replaced with fixed test values
(tests/fixtures/savedata.sql).

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ps5link import ftpclient, savedb, settings  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "savedata.sql")
USER = "testuser"
TITLE = "PPSA21783"
OTHER_TITLE = "PPSA38500"
GAME_NAME = "Test Game"
ACCOUNT_ID = 1111111111111111111
USER_ID = 123456789
DB_REMOTE = savedb.db_remote_path(USER, "ps5")
SAVE_REMOTE = "/user/home/%s/savedata_prospero/%s" % (USER, TITLE)
MTIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.00Z$")


class FakeFTP:
    """Just the FTP calls that savedb.repair makes. Nothing leaves this process."""

    def __init__(self):
        self.files = {}
        self.folders = {}
        self.texts = {}
        self.uploads = []
        self.modes = {}
        self.deleted = []

    def listdir(self, path):
        if path not in self.folders:
            raise ftpclient.FTPError("550 %s: no such folder." % path)
        return self.folders[path]

    def read_text(self, path, missing_ok=False, limit=512 * 1024):
        if path not in self.texts:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        return self.texts[path]

    def download_bytes(self, path, limit=512 * 1024):
        if path not in self.files:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        return self.files[path][:limit]

    def upload(self, local_path, remote_path, ensure_parent=False):
        with open(local_path, "rb") as f:
            self.files[remote_path] = f.read()
        self.uploads.append(remote_path)

    def chmod(self, path, mode):
        self.modes[path] = mode

    def delete(self, path, is_dir=False):
        if path not in self.files:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        del self.files[path]
        self.deleted.append(path)


class SavedbTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="savedb_test_")
        self._tmp = (settings.TMP_DIR, settings.BACKUP_DIR)
        settings.TMP_DIR = os.path.join(self.work, "tmp")
        settings.BACKUP_DIR = os.path.join(self.work, "backups")
        os.makedirs(settings.TMP_DIR)
        os.makedirs(settings.BACKUP_DIR)

    def tearDown(self):
        settings.TMP_DIR, settings.BACKUP_DIR = self._tmp
        shutil.rmtree(self.work, ignore_errors=True)

    # --- helpers -----------------------------------------------------------

    def run_script(self, db, script):
        # One transaction: each statement committed on its own is slow on Windows.
        db.executescript("BEGIN;\n" + script + "\nCOMMIT;")

    def make_db(self, extra_sql=""):
        """Build a savedata.db from the sanitized real console copy plus extra SQL."""
        path = os.path.join(self.work, "make.db")
        if os.path.exists(path):
            os.remove(path)
        db = sqlite3.connect(path)
        with open(FIXTURE, encoding="utf-8") as f:
            script = f.read()
        self.run_script(db, script + "\n" + extra_sql)
        db.close()
        with open(path, "rb") as f:
            return f.read()

    def read_rows(self, raw):
        """Return (rows of savedata ordered by id, integrity_check result)."""
        path = os.path.join(self.work, "read.db")
        with open(path, "wb") as f:
            f.write(raw)
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute("SELECT * FROM savedata ORDER BY id")]
        check = db.execute("PRAGMA integrity_check").fetchone()[0]
        db.close()
        os.remove(path)
        return rows, check

    def make_client(self, raw):
        ftp = FakeFTP()
        ftp.texts["/user/appmeta/%s/param.json" % TITLE] = json.dumps({
            "contentVersion": "01.000.000",
            "localizedParameters": {"en-US": {"titleName": GAME_NAME}},
        })
        ftp.files[DB_REMOTE] = raw
        return ftp

    def write_sdimg(self, folder, dir_name, blocks, header_blocks=None, header_block_size=savedb.SDIMG_BLOCK_BYTES):
        """Write an sdimg_ file of `blocks` 64 KiB blocks with a header like the console's."""
        head = bytearray(64)
        struct.pack_into("<I", head, savedb.SDIMG_BLOCK_SIZE_OFFSET, header_block_size)
        struct.pack_into("<I", head, savedb.SDIMG_BLOCK_COUNT_OFFSET,
                         blocks if header_blocks is None else header_blocks)
        path = os.path.join(folder, "sdimg_" + dir_name)
        with open(path, "wb") as f:
            f.write(head)
            f.truncate(blocks * savedb.SDIMG_BLOCK_BYTES)
        return path

    def make_backup(self, saves):
        """saves: list of (dir_name, blocks, header_blocks or None). Return the folder."""
        folder = os.path.join(self.work, "backup")
        os.makedirs(folder, exist_ok=True)
        for dir_name, blocks, header_blocks in saves:
            self.write_sdimg(folder, dir_name, blocks, header_blocks=header_blocks)
        return folder

    def seed_row(self, dir_name, blocks, free_blocks, size_kib, system_blocks,
                 account_id=ACCOUNT_ID, user_id=USER_ID):
        cols = ["title_id", "dir_name", "main_title", "mtime", "game_title_id",
                "blocks", "free_blocks", "size_kib", "system_blocks", "account_id", "user_id"]
        vals = [TITLE, dir_name, "Saved Data", "2026-12-22T18:00:00.00Z", TITLE,
                blocks, free_blocks, size_kib, system_blocks, account_id, user_id]
        sql = "INSERT INTO savedata (%s) VALUES (%s);" % (
            ", ".join(cols),
            ", ".join("'%s'" % v if isinstance(v, str) else str(v) for v in vals),
        )
        return sql

    def rows_for_title(self, rows, title=TITLE):
        return [row for row in rows if row["title_id"] == title]

    # --- tests -------------------------------------------------------------

    def test_adds_missing_rows_and_writes_the_database_in_place(self):
        raw = self.make_db()
        ftp = self.make_client(raw)
        ftp.files[DB_REMOTE + "-corrupt"] = b""
        folder = self.make_backup([
            ("FFTTICDATASYSTEM", 3, None),
            ("FFTTICDATAENHANCED", 8, None),
            ("FFTTICDATAAUTOENHANCED", 5, None),
        ])
        # Side files like the console folder has: the repair must skip them.
        self.write_sdimg(folder, "sce_bu_FFTTICDATASYSTEM", 3)
        with open(os.path.join(folder, "ps5-aio-studio-save.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with open(os.path.join(folder, "sdimg_sce_sdmemory.bin"), "wb") as f:
            f.write(b"x" * 10)
        ftp.folders[SAVE_REMOTE] = [
            {"name": "sdimg_FFTTICDATASYSTEM", "dir": False, "size": 3 * 65536},
            {"name": "sdimg_FFTTICDATAENHANCED", "dir": False, "size": 8 * 65536},
            {"name": "sdimg_FFTTICDATAAUTOENHANCED", "dir": False, "size": 5 * 65536},
        ]

        res = savedb.repair(ftp, USER, "ps5", TITLE, folder)

        added = ["FFTTICDATAAUTOENHANCED", "FFTTICDATAENHANCED", "FFTTICDATASYSTEM"]
        self.assertEqual(res["added"], added)
        self.assertEqual(res["updated"], [])
        self.assertEqual(res["skipped"], "")
        self.assertEqual(ftp.uploads, [DB_REMOTE])
        self.assertEqual(ftp.modes[DB_REMOTE], 0o644)
        self.assertEqual(ftp.deleted, [DB_REMOTE + "-corrupt"])

        # The old database is copied to data/backups/savedata/<user>/ps5/ first.
        self.assertTrue(os.path.isfile(res["backup"]))
        self.assertTrue(res["backup"].startswith(
            os.path.join(settings.BACKUP_DIR, "savedata", USER, "ps5") + os.sep))
        with open(res["backup"], "rb") as f:
            self.assertEqual(f.read(), raw)

        rows, check = self.read_rows(ftp.files[DB_REMOTE])
        self.assertEqual(check, "ok")
        new_rows = self.rows_for_title(rows)
        self.assertEqual(sorted(row["dir_name"] for row in new_rows), added)
        expected = {"FFTTICDATASYSTEM": (3, 3 * 64), "FFTTICDATAENHANCED": (8, 8 * 64),
                    "FFTTICDATAAUTOENHANCED": (5, 5 * 64)}
        for row in new_rows:
            blocks, size_kib = expected[row["dir_name"]]
            self.assertEqual(row["blocks"], blocks)
            self.assertEqual(row["size_kib"], size_kib)
            self.assertEqual(row["free_blocks"], 0)
            self.assertEqual(row["system_blocks"], 0)
            self.assertEqual(row["account_id"], ACCOUNT_ID)
            self.assertEqual(row["user_id"], USER_ID)
            self.assertEqual(row["main_title"], GAME_NAME)
            self.assertEqual(row["game_title_id"], TITLE)
            self.assertEqual(row["is_broken"], 0)
            self.assertRegex(row["mtime"], MTIME_RE)

        # Every other game's row is the same as before.
        before, _check = self.read_rows(raw)
        self.assertEqual([r for r in rows if r["title_id"] != TITLE],
                         [r for r in before if r["title_id"] != TITLE])

    def test_keeps_an_existing_good_row(self):
        raw = self.make_db(self.seed_row("FFTTICDATAENHANCED", 8, 11, 8 * 64, 7))
        ftp = self.make_client(raw)
        folder = self.make_backup([("FFTTICDATAENHANCED", 8, None)])
        ftp.folders[SAVE_REMOTE] = [
            {"name": "sdimg_FFTTICDATAENHANCED", "dir": False, "size": 8 * 65536},
        ]

        res = savedb.repair(ftp, USER, "ps5", TITLE, folder)

        self.assertEqual(res["added"], [])
        self.assertEqual(res["updated"], ["FFTTICDATAENHANCED"])
        rows, check = self.read_rows(ftp.files[DB_REMOTE])
        self.assertEqual(check, "ok")
        mine = self.rows_for_title(rows)
        self.assertEqual(len(mine), 1)
        row = mine[0]
        self.assertEqual((row["blocks"], row["size_kib"]), (8, 8 * 64))
        self.assertEqual(row["free_blocks"], 11)
        self.assertEqual(row["system_blocks"], 7)
        self.assertEqual(row["main_title"], GAME_NAME)
        self.assertEqual((row["account_id"], row["user_id"]), (ACCOUNT_ID, USER_ID))

    def test_fixes_bad_sizes_and_adds_the_missing_row(self):
        extra = (
            self.seed_row("FFTTICDATAENHANCED", 1, 9, 1, 4, account_id=0, user_id=0)
            + self.seed_row("FFTTICDATASYSTEM", 99, 2, 9999, 3)
        )
        raw = self.make_db(extra)
        ftp = self.make_client(raw)
        folder = self.make_backup([
            ("FFTTICDATAENHANCED", 8, None),
            # The console reports 6 blocks, the PC file header says 4 blocks.
            ("FFTTICDATASYSTEM", 4, None),
            # Header count does not match the file size, so the blocks come from the file size.
            ("FFTTICDATAAUTOENHANCED", 5, 9),
        ])
        ftp.folders[SAVE_REMOTE] = [
            {"name": "sdimg_FFTTICDATAENHANCED", "dir": False, "size": 8 * 65536},
            {"name": "sdimg_FFTTICDATASYSTEM", "dir": False, "size": 6 * 65536},
            {"name": "sdimg_FFTTICDATAAUTOENHANCED", "dir": False, "size": 5 * 65536},
        ]

        res = savedb.repair(ftp, USER, "ps5", TITLE, folder)

        self.assertEqual(res["added"], ["FFTTICDATAAUTOENHANCED"])
        self.assertEqual(res["updated"], ["FFTTICDATAENHANCED", "FFTTICDATASYSTEM"])
        self.assertEqual(ftp.uploads, [DB_REMOTE])
        rows, check = self.read_rows(ftp.files[DB_REMOTE])
        self.assertEqual(check, "ok")
        mine = {row["dir_name"]: row for row in self.rows_for_title(rows)}
        self.assertEqual(len(mine), 3)
        enhanced = mine["FFTTICDATAENHANCED"]
        self.assertEqual((enhanced["blocks"], enhanced["size_kib"]), (8, 8 * 64))
        self.assertEqual((enhanced["free_blocks"], enhanced["system_blocks"]), (9, 4))
        self.assertEqual((enhanced["account_id"], enhanced["user_id"]), (ACCOUNT_ID, USER_ID))
        system = mine["FFTTICDATASYSTEM"]
        self.assertEqual((system["blocks"], system["size_kib"]), (4, 6 * 64))
        self.assertEqual((system["free_blocks"], system["system_blocks"]), (2, 3))
        auto = mine["FFTTICDATAAUTOENHANCED"]
        self.assertEqual((auto["blocks"], auto["size_kib"]), (5, 5 * 64))
        self.assertEqual(auto["free_blocks"], 0)

    def test_integrity_check_blocks_the_write(self):
        # A damaged spare table (broken index) stands for any damage that does not
        # stop the savedata write itself. The integrity check must catch it and the
        # console database must stay untouched.
        raw = self.make_db(
            "CREATE TABLE other(x);"
            "INSERT INTO other VALUES (1), (2), (3);"
            "CREATE INDEX other_idx ON other(x);"
        )
        path = os.path.join(self.work, "damaged.db")
        with open(path, "wb") as f:
            f.write(raw)
        db = sqlite3.connect(path)
        root = db.execute("SELECT rootpage FROM sqlite_master WHERE name = 'other_idx'").fetchone()[0]
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.close()
        with open(path, "rb") as f:
            damaged = bytearray(f.read())
        start = (root - 1) * page_size
        damaged[start + 8:start + 16] = b"\x00" * 8
        damaged = bytes(damaged)
        _rows, check_before = self.read_rows(damaged)
        self.assertNotEqual(check_before, "ok")

        ftp = self.make_client(damaged)
        ftp.files[DB_REMOTE + "-corrupt"] = b""
        folder = self.make_backup([("FFTTICDATASYSTEM", 3, None)])

        with self.assertRaises(savedb.SavedbError) as ctx:
            savedb.repair(ftp, USER, "ps5", TITLE, folder)

        self.assertIn("integrity check", str(ctx.exception))
        self.assertEqual(ftp.uploads, [])
        self.assertEqual(ftp.modes, {})
        self.assertEqual(ftp.deleted, [])
        self.assertEqual(ftp.files[DB_REMOTE], damaged)
        self.assertIn(DB_REMOTE + "-corrupt", ftp.files)

    def test_refuses_a_file_that_is_not_a_database(self):
        ftp = self.make_client(b"this is not an SQLite database")
        folder = self.make_backup([("FFTTICDATASYSTEM", 3, None)])

        with self.assertRaises(savedb.SavedbError) as ctx:
            savedb.repair(ftp, USER, "ps5", TITLE, folder)

        self.assertIn("not an SQLite database", str(ctx.exception))
        self.assertEqual(ftp.uploads, [])

    def test_refuses_a_database_with_no_owner_row(self):
        raw = self.make_db("DELETE FROM savedata;")
        ftp = self.make_client(raw)
        folder = self.make_backup([("FFTTICDATASYSTEM", 3, None)])

        with self.assertRaises(savedb.SavedbError) as ctx:
            savedb.repair(ftp, USER, "ps5", TITLE, folder)

        self.assertIn("no rows", str(ctx.exception))
        self.assertEqual(ftp.uploads, [])
        self.assertEqual(ftp.files[DB_REMOTE], raw)

    def test_skips_ps4_saves(self):
        ftp = self.make_client(self.make_db())
        folder = self.make_backup([("FFTTICDATASYSTEM", 3, None)])

        res = savedb.repair(ftp, USER, "ps4", TITLE, folder)

        self.assertTrue(res["skipped"])
        self.assertEqual(res["added"], [])
        self.assertEqual(ftp.uploads, [])


if __name__ == "__main__":
    unittest.main()
