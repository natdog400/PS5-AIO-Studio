import os
import posixpath
import shutil
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, settings, trophies

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    """PS5FTP stand-in with folders and files in memory. Read-only."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.fail_download = None
        self.short_download = None
        self.writes = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data, modified="2026-12-20 10:00:00"):
        path = posixpath.normpath(path)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.makedirs(posixpath.dirname(path))
        self.files[path] = (data, modified)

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
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder, "modified": ""})
        for name, (data, modified) in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name, "modified": modified})
        return out

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if self.fail_download and self.fail_download(remote):
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        data = self.files[remote][0]
        if self.short_download and self.short_download(remote):
            data = data[: max(0, len(data) - 1)]
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as handle:
            handle.write(data)


def add_tree(ftp):
    ftp.add_dir("/user/home")
    ftp.add_file("/user/home/1000/trophy2/NPWR00001_00/trophy00.dat", b"x" * 100, "2026-12-20 10:00:00")
    ftp.add_file("/user/home/1000/trophy2/NPWR00001_00/tropusr.dat", b"y" * 50, "2026-12-21 11:30:00")
    ftp.add_file("/user/home/1000/trophy2/NPWR00001_00/sce_sys/icon0.png", b"z" * 25, "2026-12-19 09:00:00")
    ftp.add_file("/user/home/1000/trophy/NPWR00002_00/TROPCONF.SFM", b"ps4", "2026-12-18 08:00:00")
    ftp.add_file("/user/home/1000/trophy/NPWR00002_00/sce_sys/icon0.png", b"i", "2026-12-18 08:00:00")
    # user 2000 has a home folder but no trophy roots
    ftp.add_file("/user/home/2000/savedata_prospero/PPSA00001/sdimg", b"save")
    # not a valid user name
    ftp.add_file("/user/home/bad user/trophy2/NPWR00003_00/trophy00.dat", b"nope")
    # a file, not a folder, inside the trophy root
    ftp.add_file("/user/home/1000/trophy2/notes.txt", b"skip me")


class TrophiesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-trophies-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.backup_dir = os.path.join(self.temp, "backups")
        self.ftp = FakeFTP()
        add_tree(self.ftp)
        patches = [
            mock.patch.object(settings, "BACKUP_DIR", self.backup_dir),
            mock.patch.object(ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def local(self, *parts):
        return os.path.join(self.backup_dir, "trophies", *parts)

    def test_scan_lists_ps5_and_ps4_folders(self):
        res = trophies.scan(CFG)
        self.assertTrue(res["ok"])
        self.assertEqual([(u["user"], u["platform"]) for u in res["users"]], [("1000", "ps5"), ("1000", "ps4")])
        ps5 = res["users"][0]
        self.assertEqual(ps5["root"], "/user/home/1000/trophy2")
        self.assertEqual(len(ps5["trophies"]), 1)
        item = ps5["trophies"][0]
        self.assertEqual(item["id"], "NPWR00001_00")
        self.assertEqual(item["files"], 3)
        self.assertEqual(item["size"], 175)
        self.assertEqual(item["modified"], "2026-12-21 11:30:00")
        self.assertEqual(ps5["size"], 175)
        ps4 = res["users"][1]
        self.assertEqual(ps4["root"], "/user/home/1000/trophy")
        self.assertEqual(ps4["trophies"][0]["files"], 2)
        self.assertEqual(ps4["trophies"][0]["size"], 4)
        self.assertEqual(ps4["trophies"][0]["modified"], "2026-12-18 08:00:00")

    def test_scan_uses_folder_modified_when_present(self):
        self.ftp.files["/user/home/1000/trophy2/NPWR00001_00/trophy00.dat"] = (b"x" * 100, "2026-12-01 00:00:00")
        self.ftp.files["/user/home/1000/trophy2/NPWR00001_00/tropusr.dat"] = (b"y" * 50, "2026-12-02 00:00:00")
        self.ftp.files["/user/home/1000/trophy2/NPWR00001_00/sce_sys/icon0.png"] = (b"z" * 25, "2026-12-03 00:00:00")
        with mock.patch.object(trophies, "_discover", wraps=trophies._discover):
            res = trophies.scan(CFG)
        self.assertEqual(res["users"][0]["trophies"][0]["modified"], "2026-12-03 00:00:00")

    def test_scan_no_trophy_roots_returns_no_users(self):
        self.ftp.files.clear()
        self.ftp.dirs = {"/", "/user/home", "/user/home/1000", "/user/home/1000/savedata"}
        self.assertEqual(trophies.scan(CFG), {"ok": True, "users": []})

    def test_scan_missing_home_raises(self):
        self.ftp.dirs = {"/"}
        with self.assertRaises(trophies.TrophiesError) as ctx:
            trophies.scan(CFG)
        self.assertIn("/user/home", str(ctx.exception))

    def test_scan_without_host_raises(self):
        with self.assertRaises(trophies.TrophiesError):
            trophies.scan({"host": ""})
        with self.assertRaises(trophies.TrophiesError):
            trophies.backup({"host": "  "})

    def test_backup_copies_everything_then_skips_on_second_run(self):
        before = dict(self.ftp.files)
        res = trophies.backup(CFG)
        self.assertTrue(res["ok"])
        self.assertEqual(res["copied"], 5)
        self.assertEqual(res["skipped"], 0)
        self.assertEqual(res["failed"], [])
        self.assertEqual(res["files"], 5)
        self.assertEqual(res["bytes"], 179)
        self.assertEqual(len(res["folders"]), 2)
        self.assertTrue(all(f["created"] for f in res["folders"]))
        self.assertEqual(res["message"], "Backed up 2 trophy folders (5 files, 179 B) to this PC.")
        self.assertEqual(self.ftp.files, before)  # nothing on the PS5 changed
        with open(self.local("1000", "ps5", "NPWR00001_00", "sce_sys", "icon0.png"), "rb") as handle:
            self.assertEqual(handle.read(), b"z" * 25)
        with open(self.local("1000", "ps4", "NPWR00002_00", "TROPCONF.SFM"), "rb") as handle:
            self.assertEqual(handle.read(), b"ps4")
        self.assertFalse(os.path.exists(self.local("1000", "ps5", "notes.txt")))
        self.assertFalse(os.path.exists(self.local("2000")))

        again = trophies.backup(CFG)
        self.assertEqual(again["copied"], 0)
        self.assertEqual(again["skipped"], 5)
        self.assertEqual(again["files"], 5)
        self.assertFalse(any(f["created"] for f in again["folders"]))
        self.assertIn("already up to date", again["message"])

        # one changed file on the PS5 is copied again, the others are skipped
        self.ftp.files["/user/home/1000/trophy2/NPWR00001_00/trophy00.dat"] = (b"n" * 120, "2026-12-22 00:00:00")
        third = trophies.backup(CFG)
        self.assertEqual(third["copied"], 1)
        self.assertEqual(third["skipped"], 4)
        self.assertIn("Backed up 2 trophy folders (5 files, 199 B) to this PC.", third["message"])
        self.assertIn("4 file(s) were already up to date.", third["message"])
        with open(self.local("1000", "ps5", "NPWR00001_00", "trophy00.dat"), "rb") as handle:
            self.assertEqual(handle.read(), b"n" * 120)

    def test_size_mismatch_fails_and_leaves_no_part_and_keeps_old_copy(self):
        trophies.backup(CFG)
        target = self.local("1000", "ps5", "NPWR00001_00", "trophy00.dat")
        self.ftp.on_short = True
        self.ftp.short_download = lambda remote: remote.endswith("trophy00.dat")
        self.ftp.files["/user/home/1000/trophy2/NPWR00001_00/trophy00.dat"] = (b"q" * 30, "2026-12-22 00:00:00")
        res = trophies.backup(CFG)
        self.assertEqual(res["copied"], 0)
        self.assertEqual(res["skipped"], 4)
        self.assertEqual(len(res["failed"]), 1)
        fail = res["failed"][0]
        self.assertEqual((fail["user"], fail["platform"], fail["id"], fail["file"]), ("1000", "ps5", "NPWR00001_00", "trophy00.dat"))
        self.assertIn("Size check failed", fail["error"])
        self.assertIn("1 file(s) failed", res["message"])
        for current, _dirs, names in os.walk(self.local()):
            for name in names:
                self.assertFalse(name.endswith(".part"), os.path.join(current, name))
        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"x" * 100)  # old PC copy stays

    def test_download_error_is_reported_without_part_file(self):
        self.ftp.fail_download = lambda remote: remote.endswith("tropusr.dat")
        res = trophies.backup(CFG)
        self.assertEqual(res["copied"], 4)
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(res["failed"][0]["file"], "tropusr.dat")
        folder = self.local("1000", "ps5", "NPWR00001_00")
        self.assertTrue(os.path.isfile(os.path.join(folder, "trophy00.dat")))
        self.assertFalse(os.path.exists(os.path.join(folder, "tropusr.dat")))
        self.assertFalse(os.path.exists(os.path.join(folder, "tropusr.dat.part")))

    def test_backup_filters_by_user_and_platform(self):
        res = trophies.backup(CFG, user="1000", platform="ps4")
        self.assertEqual(res["copied"], 2)
        self.assertEqual([(f["user"], f["platform"], f["id"]) for f in res["folders"]], [("1000", "ps4", "NPWR00002_00")])
        self.assertFalse(os.path.exists(self.local("1000", "ps5")))
        none = trophies.backup(CFG, user="2000")
        self.assertEqual(none["folders"], [])
        self.assertEqual(none["message"], "No trophy folders were found on the PS5.")

    def test_backup_refuses_bad_filters(self):
        with self.assertRaises(trophies.TrophiesError):
            trophies.backup(CFG, user="../x")
        with self.assertRaises(trophies.TrophiesError):
            trophies.backup(CFG, platform="ps3")

    def test_backup_with_no_trophies(self):
        self.ftp.files.clear()
        self.ftp.dirs = {"/", "/user/home", "/user/home/1000", "/user/home/1000/savedata"}
        res = trophies.backup(CFG)
        self.assertEqual(res["copied"], 0)
        self.assertEqual(res["folders"], [])
        self.assertEqual(res["message"], "No trophy folders were found on the PS5.")

    def test_backups_lists_pc_copies(self):
        self.assertEqual(trophies.backups(), {"ok": True, "folders": []})
        trophies.backup(CFG)
        listing = trophies.backups()
        self.assertTrue(listing["ok"])
        self.assertEqual([(f["user"], f["platform"], f["id"]) for f in listing["folders"]],
                         [("1000", "ps5", "NPWR00001_00"), ("1000", "ps4", "NPWR00002_00")])
        first = listing["folders"][0]
        self.assertEqual(first["files"], 3)
        self.assertEqual(first["size"], 175)
        self.assertEqual(first["path"], self.local("1000", "ps5", "NPWR00001_00"))

    def test_delete_backup_removes_only_the_pc_copy(self):
        trophies.backup(CFG)
        before = dict(self.ftp.files)
        res = trophies.delete_backup("1000", "ps5", "NPWR00001_00")
        self.assertTrue(res["ok"])
        self.assertIn("NPWR00001_00", res["message"])
        self.assertIn("The PS5 was not changed.", res["message"])
        self.assertFalse(os.path.exists(self.local("1000", "ps5", "NPWR00001_00")))
        self.assertTrue(os.path.isdir(self.local("1000", "ps4", "NPWR00002_00")))
        self.assertEqual(self.ftp.files, before)
        with self.assertRaises(trophies.TrophiesError):
            trophies.delete_backup("1000", "ps5", "NPWR00001_00")

    def test_delete_backup_refuses_bad_names(self):
        trophies.backup(CFG)
        for args in (("..", "ps5", "NPWR00001_00"), ("1000", "ps5", ".."), ("1000/../1000", "ps5", "x"),
                     ("1000", "ps3", "NPWR00001_00"), ("1000", "ps5", "a/b"), ("", "ps5", "x")):
            with self.assertRaises(trophies.TrophiesError):
                trophies.delete_backup(*args)
        self.assertTrue(os.path.isfile(self.local("1000", "ps5", "NPWR00001_00", "trophy00.dat")))


if __name__ == "__main__":
    unittest.main()
