"""Tests for the staging-folder cleanup after a Store app update."""

import posixpath
import unittest

import app as app_module
from ps5link import ftpclient


class FakeClient:
    """PS5FTP stand-in: folders and files in memory, plus delete records."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.deleted = []
        self.fail_root_delete = False

    def add_file(self, path):
        path = posixpath.normpath(path)
        self.makedirs(posixpath.dirname(path))
        self.files[path] = b"x"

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
        for name in sorted(self.files):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": 1, "path": name})
        return out

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if is_dir:
            if path in ("/data/ps5-aio-studio-staging", "/data/ps5-aio-studio-backup") and self.fail_root_delete:
                raise ftpclient.FTPError("PS5 FTP error: 550 Directory not empty")
            if path not in self.dirs:
                raise ftpclient.FTPError("PS5 FTP error: 550 No such directory")
            if any(posixpath.dirname(d) == path and d != path for d in self.dirs) or any(
                posixpath.dirname(f) == path for f in self.files
            ):
                raise ftpclient.FTPError("PS5 FTP error: 550 Directory not empty")
            self.dirs.discard(path)
            self.deleted.append(path)
            return
        self.files.pop(path)
        self.deleted.append(path)


class StoreUpdateCleanupTest(unittest.TestCase):
    def setUp(self):
        self.handler = app_module.Handler.__new__(app_module.Handler)
        self.client = FakeClient()

    def test_stage_folder_and_empty_staging_root_are_removed(self):
        token = "/data/ps5-aio-studio-staging/abc123"
        self.client.add_file(token + "/PPSA99059/eboot.bin")
        self.client.add_file(token + "/PPSA99059/sce_sys/param.json")

        left = self.handler._ftp_remove_stage(self.client, token)

        self.assertEqual(left, [])
        self.assertFalse(any("/ps5-aio-studio-staging" in d for d in self.client.dirs))
        self.assertEqual(self.client.files, {})

    def test_staging_root_stays_when_another_stage_folder_is_there(self):
        token = "/data/ps5-aio-studio-staging/abc123"
        self.client.add_file(token + "/PPSA99059/eboot.bin")
        self.client.add_file("/data/ps5-aio-studio-staging/other/PPSA11111/eboot.bin")

        left = self.handler._ftp_remove_stage(self.client, token)

        self.assertEqual(left, [])
        self.assertIn("/data/ps5-aio-studio-staging", self.client.dirs)
        self.assertNotIn("/data/ps5-aio-studio-staging/abc123", self.client.dirs)
        self.assertIn("/data/ps5-aio-studio-staging/other/PPSA11111/eboot.bin", self.client.files)

    def test_non_empty_root_error_is_ignored(self):
        token = "/data/ps5-aio-studio-staging/abc123"
        self.client.add_file(token + "/PPSA99059/eboot.bin")
        self.client.fail_root_delete = True
        left = self.handler._ftp_remove_stage(self.client, token)
        self.assertEqual(left, [])
        self.assertIn("/data/ps5-aio-studio-staging", self.client.dirs)
        self.assertNotIn("/data/ps5-aio-studio-staging/abc123", self.client.dirs)

    def test_removed_backup_reports_leftover_paths(self):
        backup = "/data/ps5-aio-studio-backup/PPSA99059"
        self.client.add_file(backup + "/eboot.bin")
        left = self.handler._ftp_remove_tree(self.client, backup)
        self.assertEqual(left, [])
        self.assertNotIn(backup + "/eboot.bin", self.client.files)
        self.assertTrue(self.handler._ftp_remove_tree(self.client, "/data/ps5-aio-studio-backup/nope") == [])


if __name__ == "__main__":
    unittest.main()
