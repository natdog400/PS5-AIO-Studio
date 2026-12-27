"""Checks for folder upload on the Files page (nested paths and parent folders)."""
import os
import tempfile
import unittest
from unittest import mock

import app
from ps5link import ftpclient, settings


class FakeFTP:
    """Records upload calls and refuses a missing parent folder, like a real server."""

    def __init__(self, dirs):
        self.dirs = set(dirs)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def upload(self, local_path, remote_path, ensure_parent=False, progress=None, should_cancel=None):
        parent = os.path.dirname(remote_path) or "/"
        if ensure_parent:
            parts = parent.strip("/").split("/")
            for i in range(1, len(parts) + 1):
                self.dirs.add("/" + "/".join(parts[:i]))
        if parent not in self.dirs:
            raise ftpclient.FTPError("550 no folder")
        with open(local_path, "rb") as f:
            data = f.read()
        self.calls.append((remote_path, data, ensure_parent))


class FakeHandler:
    def __init__(self, payload=b"data"):
        self.payload = payload
        self.sent = None

    def read_raw(self, dest_path):
        with open(dest_path, "wb") as f:
            f.write(self.payload)
        return len(self.payload)

    def remove_quietly(self, path):
        if os.path.exists(path):
            os.remove(path)

    def send_json(self, code, data):
        self.sent = (code, data)


class FolderUploadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="folder_upload_test_")
        self.old_tmp = settings.TMP_DIR
        settings.TMP_DIR = self.tmp

    def tearDown(self):
        settings.TMP_DIR = self.old_tmp
        for name in os.listdir(self.tmp):
            os.remove(os.path.join(self.tmp, name))
        os.rmdir(self.tmp)

    def test_upload_creates_missing_parent_folders(self):
        fake = FakeFTP({"/data/homebrew"})
        handler = FakeHandler(b"eboot bytes")
        with mock.patch.object(settings, "ensure_dirs"), \
                mock.patch.object(settings, "load", return_value={"host": "192.0.2.18"}), \
                mock.patch.object(ftpclient, "PS5FTP", return_value=fake):
            app.Handler.api_file_upload(handler, "/data/homebrew/MyHomebrew/sce_sys/eboot.bin")
        self.assertTrue(fake.calls[0][2], "upload must ask for parent folders")
        self.assertEqual(fake.calls[0][0], "/data/homebrew/MyHomebrew/sce_sys/eboot.bin")
        self.assertIn("/data/homebrew/MyHomebrew/sce_sys", fake.dirs)
        self.assertEqual(handler.sent[0], 200)
        self.assertEqual(handler.sent[1]["size"], len(b"eboot bytes"))
        self.assertEqual(os.listdir(self.tmp), [])


if __name__ == "__main__":
    unittest.main()
