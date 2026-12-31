"""Tests for the v1.19 release fix: a local file read error is not shown as a PS5 FTP error."""

import os
import tempfile
import unittest

from ps5link import ftpclient


class UploadLocalErrorTests(unittest.TestCase):
    def client(self):
        obj = object.__new__(ftpclient.PS5FTP)
        obj.ftp = None
        return obj

    def test_missing_local_file_is_reported_as_a_pc_file_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "not-there.bin")
            with self.assertRaises(ftpclient.FTPError) as ctx:
                self.client().upload(missing, "/data/ps5-aio-studio-staging/x/not-there.bin")
        text = str(ctx.exception)
        self.assertIn("Cannot read the local file not-there.bin on this PC", text)
        self.assertNotIn("PS5 FTP error", text)


if __name__ == "__main__":
    unittest.main()
