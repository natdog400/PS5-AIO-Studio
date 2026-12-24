import os
import shutil
import tempfile
import unittest
from unittest import mock

from ps5link import cleanup, settings


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="ps5-cleanup-test-")
        self.addCleanup(shutil.rmtree, self.data, ignore_errors=True)
        self.patches = [
            mock.patch.object(settings, "DATA_DIR", self.data),
            mock.patch.object(settings, "TMP_DIR", os.path.join(self.data, "tmp")),
            mock.patch.object(settings, "LIB_DIR", os.path.join(self.data, "payloads")),
            mock.patch.object(settings, "DUMPS_DIR", os.path.join(self.data, "dumps")),
            mock.patch.object(settings, "CACHE_DIR", os.path.join(self.data, "cache")),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def put(self, rel, data=b"x"):
        path = os.path.join(self.data, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def read(self, rel):
        with open(os.path.join(self.data, rel.replace("/", os.sep)), "rb") as f:
            return f.read()

    def exists(self, rel):
        return os.path.exists(os.path.join(self.data, rel.replace("/", os.sep)))

    def test_removes_leftover_temps_and_part_files(self):
        self.put("tmp/a.bin", b"1234")
        self.put("tmp/random.part", b"123")
        self.put("tmp/uploads/0123456789abcdef.part", b"123456")
        self.put("tmp/uploads/0123456789abcdef.json", b"{}")
        self.put("tmp/usb-abc123/file.elf", b"x")
        self.put("payloads/keep.elf", b"keep!")
        self.put("payloads/new.elf.part", b"1234567")
        self.put("dumps/My Game/data.bin", b"12345678")
        self.put("dumps/My Game/data.bin.part", b"123456789")
        self.put("dumps/My Game/.dump-info.json.part", b"{}")
        self.put("cache/pic.jpg", b"0123456789")
        self.put("cache/pic.jpg.abc.part", b"0123456789x")
        self.put("usb/usb0/payloads/keep.elf", b"keep-usb-elf")
        self.put("usb/usb0/payloads/.ps5aio-0123456789ab.part", b"0123456789abc")
        self.put("usb/usb0/payloads/real.part", b"real-part-file")
        self.assertEqual(cleanup.clean_local(), {"files": 10, "bytes": 58})
        self.assertEqual(os.listdir(os.path.join(self.data, "tmp")), [])
        self.assertEqual(self.read("payloads/keep.elf"), b"keep!")
        self.assertFalse(self.exists("payloads/new.elf.part"))
        self.assertEqual(self.read("dumps/My Game/data.bin"), b"12345678")
        self.assertFalse(self.exists("dumps/My Game/data.bin.part"))
        self.assertFalse(self.exists("dumps/My Game/.dump-info.json.part"))
        self.assertEqual(self.read("cache/pic.jpg"), b"0123456789")
        self.assertFalse(self.exists("cache/pic.jpg.abc.part"))
        self.assertEqual(self.read("usb/usb0/payloads/keep.elf"), b"keep-usb-elf")
        self.assertEqual(self.read("usb/usb0/payloads/real.part"), b"real-part-file")
        self.assertFalse(self.exists("usb/usb0/payloads/.ps5aio-0123456789ab.part"))
        self.assertEqual(cleanup.clean_local(), {"files": 0, "bytes": 0})

    def test_missing_folders_are_ignored(self):
        self.assertEqual(cleanup.clean_local(), {"files": 0, "bytes": 0})

    def test_folders_outside_the_data_folder_are_not_touched(self):
        outside = tempfile.mkdtemp(prefix="ps5-cleanup-outside-")
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        for name in ("a.part", "work/b.bin"):
            path = os.path.join(outside, name.replace("/", os.sep))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"x" * 5)
        with mock.patch.object(settings, "TMP_DIR", outside), mock.patch.object(settings, "LIB_DIR", outside):
            got = cleanup.clean_local()
        self.assertEqual(got, {"files": 0, "bytes": 0})
        self.assertTrue(os.path.exists(os.path.join(outside, "a.part")))
        self.assertTrue(os.path.exists(os.path.join(outside, "work", "b.bin")))

    def test_data_folder_itself_is_never_emptied(self):
        self.put("config.json", b"{}")
        self.put("tmp/x.part", b"1")
        with mock.patch.object(settings, "TMP_DIR", self.data):
            got = cleanup.clean_local()
        self.assertEqual(got, {"files": 0, "bytes": 0})
        self.assertTrue(self.exists("config.json"))
        self.assertTrue(self.exists("tmp/x.part"))


if __name__ == "__main__":
    unittest.main()
