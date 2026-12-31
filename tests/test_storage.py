import os
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, settings, shell, storage

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

DF_TEXT = (
    "Filesystem      Size  Used Avail Capacity  Mounted on\n"
    "/dev/da1s1       57.9G 587.1M 57.3G     0%  /mnt/usb0\n"
    "/dev/da0s1        8.0G  1.5G  6.5G    19%  /data\n"
)
DF_NO_DATA = (
    "Filesystem      Size  Used Avail Capacity  Mounted on\n"
    "/dev/da1s1       57.9G 587.1M 57.3G     0%  /mnt/usb0\n"
)


def entry(name, path, is_dir=False, size=0):
    return {"name": name, "path": path, "dir": is_dir, "size": size}


def make_tree():
    return {
        "/data": [
            entry("alpha", "/data/alpha", True),
            entry("beta", "/data/beta", True),
            entry("note.txt", "/data/note.txt", False, 120),
        ],
        "/data/alpha": [
            entry("one.bin", "/data/alpha/one.bin", False, 1000),
            entry("two.bin", "/data/alpha/two.bin", False, 2000),
        ],
        "/data/beta": [
            entry("sub", "/data/beta/sub", True),
            entry("top.bin", "/data/beta/top.bin", False, 500),
        ],
        "/data/beta/sub": [
            entry("deep.bin", "/data/beta/sub/deep.bin", False, 700),
        ],
    }


class FakeFTP:
    def __init__(self, tree, error=""):
        self.tree = tree
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def listdir(self, path):
        if self.error:
            raise ftpclient.FTPError(self.error)
        if path not in self.tree:
            raise ftpclient.FTPError("550 No such directory")
        return list(self.tree[path])


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.dirs = {
            "DATA_DIR": root,
            "BACKUP_DIR": os.path.join(root, "backups"),
            "SAVES_DIR": os.path.join(root, "saves"),
            "DUMPS_DIR": os.path.join(root, "dumps"),
            "LOGS_DIR": os.path.join(root, "logs"),
        }
        for patcher in (
            mock.patch.object(settings, "DATA_DIR", self.dirs["DATA_DIR"]),
            mock.patch.object(settings, "BACKUP_DIR", self.dirs["BACKUP_DIR"]),
            mock.patch.object(settings, "SAVES_DIR", self.dirs["SAVES_DIR"]),
            mock.patch.object(settings, "DUMPS_DIR", self.dirs["DUMPS_DIR"]),
            mock.patch.object(settings, "LOGS_DIR", self.dirs["LOGS_DIR"]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        storage.reset_cache()
        self.addCleanup(storage.reset_cache)
        self.run_mock = mock.patch.object(storage.shell, "run", return_value=DF_TEXT)
        self.shell_run = self.run_mock.start()
        self.addCleanup(self.run_mock.stop)
        self.tree = make_tree()
        self.ftp_patch = mock.patch.object(storage.ftpclient, "PS5FTP", side_effect=lambda cfg: FakeFTP(self.tree))
        self.ftp_patch.start()
        self.addCleanup(self.ftp_patch.stop)

    def _write(self, rel, size):
        path = os.path.join(self.tmp.name, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x" * size)

    def test_data_df_row_is_parsed(self):
        row = storage._parse_data_df(DF_TEXT)
        self.assertEqual(row["total"], int(8.0 * 1024 ** 3))
        self.assertEqual(row["used"], int(1.5 * 1024 ** 3))
        self.assertEqual(row["avail"], int(6.5 * 1024 ** 3))
        self.assertIsNone(storage._parse_data_df(DF_NO_DATA))
        self.assertIsNone(storage._parse_data_df(""))

    def test_console_space_from_df(self):
        out = storage.overview(CFG)
        con = out["console"]
        self.assertTrue(con["reachable"])
        self.assertEqual(con["source"], "df")
        self.assertEqual(con["freeBytes"], int(6.5 * 1024 ** 3))
        self.assertEqual(con["totalBytes"], int(8.0 * 1024 ** 3))
        self.assertEqual(con["usedBytes"], int(1.5 * 1024 ** 3))
        self.assertEqual(con["error"], "")
        self.shell_run.assert_called_once_with(CFG, "df")

    def test_shsrv_failure_keeps_ftp_parts(self):
        self.shell_run.side_effect = shell.ShellError("connection refused")
        out = storage.overview(CFG)
        con = out["console"]
        self.assertFalse(con["reachable"])
        self.assertEqual(con["source"], "")
        self.assertEqual(con["freeBytes"], 0)
        self.assertIn("shsrv", con["error"])
        self.assertEqual(out["ps5FoldersError"], "")
        paths = [f["path"] for f in out["ps5Folders"]]
        self.assertEqual(paths, ["/data/alpha", "/data/beta", "/data/note.txt"])

    def test_missing_data_row_is_clear_error(self):
        self.shell_run.return_value = DF_NO_DATA
        out = storage.overview(CFG)
        self.assertFalse(out["console"]["reachable"])
        self.assertIn("/data", out["console"]["error"])
        self.assertEqual(out["console"]["source"], "")

    def test_ps5_folders_measured_and_sorted(self):
        out = storage.overview(CFG)
        folders = {f["path"]: f for f in out["ps5Folders"]}
        self.assertEqual(folders["/data/alpha"]["files"], 2)
        self.assertEqual(folders["/data/alpha"]["bytes"], 3000)
        self.assertEqual(folders["/data/alpha"]["note"], "measured")
        self.assertEqual(folders["/data/beta"]["files"], 2)
        self.assertEqual(folders["/data/beta"]["bytes"], 1200)
        self.assertEqual(folders["/data/note.txt"]["files"], 1)
        self.assertEqual(folders["/data/note.txt"]["bytes"], 120)
        self.assertEqual(folders["/data/note.txt"]["note"], "file")
        self.assertEqual([f["path"] for f in out["ps5Folders"]], ["/data/alpha", "/data/beta", "/data/note.txt"])
        self.assertFalse(out["ps5FoldersTruncated"])
        self.assertEqual(out["ps5FoldersError"], "")

    def test_folder_caps(self):
        self.tree["/data"] = [entry("d%03d" % i, "/data/d%03d" % i, True) for i in range(450)]
        for i in range(storage.SIZE_LIMIT):
            self.tree["/data/d%03d" % i] = [entry("f.bin", "/data/d%03d/f.bin" % i, False, 10)]
        out = storage.overview(CFG)
        self.assertEqual(len(out["ps5Folders"]), 450)
        measured = [f for f in out["ps5Folders"] if f["note"] == "measured"]
        rest = [f for f in out["ps5Folders"] if f["note"] == "not measured"]
        self.assertEqual(len(measured), storage.SIZE_LIMIT)
        self.assertEqual(len(rest), 450 - storage.SIZE_LIMIT)
        self.assertIsNone(rest[0]["bytes"])
        self.assertTrue(all(f["bytes"] == 10 for f in measured))

        self.tree["/data"] = [entry("e%03d" % i, "/data/e%03d" % i, True) for i in range(520)]
        storage.reset_cache()
        out = storage.overview(CFG)
        self.assertTrue(out["ps5FoldersTruncated"])
        self.assertEqual(len(out["ps5Folders"]), storage.FOLDER_CAP)

    def test_unreadable_folder_is_marked_capped(self):
        self.tree["/data"] = [entry("locked", "/data/locked", True)]
        out = storage.overview(CFG)
        self.assertEqual(out["ps5Folders"][0]["note"], "size capped")
        self.assertEqual(out["ps5Folders"][0]["bytes"], 0)

    def test_ftp_error_is_reported(self):
        self.tree = {}
        out = storage.overview(CFG)
        self.assertEqual(out["ps5Folders"], [])
        self.assertIn("/data", out["ps5FoldersError"])
        self.assertTrue(out["console"]["reachable"])

    def test_pc_sizes_and_backup_total(self):
        self._write("backups/app.bin", 100)
        self._write("backups/trophies/t1.bin", 40)
        self._write("saves/u/ps5/s1.bin", 200)
        self._write("dumps/d1/f1.bin", 500)
        self._write("dumps/d1/f2.bin", 300)
        self._write("logs/watch.jsonl", 20)
        out = storage.overview(CFG)
        pc = out["pc"]
        self.assertEqual(pc["backupsBytes"], 140)
        self.assertEqual(pc["trophiesBytes"], 40)
        self.assertEqual(pc["savesBytes"], 200)
        self.assertEqual(pc["dumpsBytes"], 800)
        self.assertEqual(pc["logsBytes"], 20)
        self.assertEqual(pc["totalPcBackupsBytes"], 140 + 200 + 800)
        self.assertEqual(out["totalPcBackupsBytes"], 1140)
        self.assertEqual(pc["dataBytes"], 100 + 40 + 200 + 500 + 300 + 20)
        self.assertFalse(pc["partial"])
        self.assertGreater(pc["diskTotalBytes"], 0)
        self.assertEqual(pc["freeBytes"], pc["diskFreeBytes"])
        self.assertEqual(pc["totalBytes"], pc["diskTotalBytes"])

    def test_pc_walk_time_cap_sets_partial(self):
        self._write("dumps/a.bin", 10)
        calls = {"n": 0}
        real_monotonic = storage.time.monotonic

        def fake_monotonic():
            calls["n"] += 1
            return real_monotonic() + (10.0 if calls["n"] > 1 else 0.0)

        with mock.patch.object(storage.time, "monotonic", side_effect=fake_monotonic):
            pc = storage._pc_sizes()
        self.assertTrue(pc["partial"])

    def test_cache_and_refresh(self):
        first = storage.overview(CFG)
        self.assertFalse(first["cached"])
        second = storage.overview(CFG)
        self.assertTrue(second["cached"])
        self.assertEqual(self.shell_run.call_count, 1)
        third = storage.overview(CFG, refresh=True)
        self.assertFalse(third["cached"])
        self.assertEqual(self.shell_run.call_count, 2)

    def test_cache_is_per_console(self):
        storage.overview(CFG)
        other = dict(CFG, host="192.0.2.20")
        out = storage.overview(other)
        self.assertFalse(out["cached"])
        self.assertEqual(self.shell_run.call_count, 2)

    def test_cache_expires(self):
        real_monotonic = storage.time.monotonic
        now = {"v": real_monotonic()}
        with mock.patch.object(storage.time, "monotonic", side_effect=lambda: now["v"]):
            storage.overview(CFG)
            now["v"] += storage.CACHE_SECONDS + 1
            out = storage.overview(CFG)
        self.assertFalse(out["cached"])
        self.assertEqual(self.shell_run.call_count, 2)

    def test_no_host_raises(self):
        with self.assertRaises(storage.StorageError):
            storage.overview({"host": ""})
        with self.assertRaises(storage.StorageError):
            storage.overview({})

    def test_overview_has_no_write_calls(self):
        out = storage.overview(CFG)
        self.assertTrue(out["ok"])
        self.assertRegex(out["time"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
