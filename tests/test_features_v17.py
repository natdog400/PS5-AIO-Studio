import os
import posixpath
import shutil
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, settings, usbcopy

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data):
        self.makedirs(posixpath.dirname(path))
        self.files[posixpath.normpath(path)] = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("550 no such folder")
        entries = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                entries.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                entries.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return entries

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("550 no file")
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(self.files[remote])

    def upload(self, local, remote, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("550 no folder")
        with open(local, "rb") as f:
            self.files[remote] = f.read()


class UsbCopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-usb-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.ftp = FakeFTP()
        self.patches = [
            mock.patch.object(usbcopy.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(usbcopy.settings, "DATA_DIR", self.temp),
            mock.patch.object(usbcopy.settings, "TMP_DIR", os.path.join(self.temp, "tmp")),
            mock.patch.object(usbcopy.settings, "LIB_DIR", os.path.join(self.temp, "payloads")),
            mock.patch.object(usbcopy.settings, "ensure_dirs", lambda: [os.makedirs(p, exist_ok=True) for p in (
                self.temp, os.path.join(self.temp, "tmp"), os.path.join(self.temp, "payloads"))]),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_parse_df_reads_usb_free_space(self):
        text = (
            "Filesystem      Size  Used Avail Capacity  Mounted on\n"
            "/dev/da1s1       57.9G 587.1M 57.3G     0%  /mnt/usb0\n"
            "/system_data     8.0G  278.2M 7.1G      3%  /data\n"
            "/dev/da2s1       1.0K  1.0K   0.0B    100%  /another\n"
        )
        got = usbcopy.parse_df(text)
        self.assertEqual(set(got), {"/mnt/usb0", "/data"})
        self.assertEqual(got["/mnt/usb0"]["avail"], int(57.3 * 1024 ** 3))
        self.assertEqual(got["/mnt/usb0"]["total"], int(57.9 * 1024 ** 3))
        self.assertEqual(got["/data"]["avail"], int(7.1 * 1024 ** 3))
        self.assertEqual(usbcopy.parse_df("garbage\n"), {})

    def test_list_drives_shows_usb0_with_space(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_dir("/mnt/usb1")
        self.ftp.add_file("/mnt/usb0/readme.txt", b"hi")
        df = (
            "Filesystem Size Used Avail Capacity Mounted on\n"
            "/dev/da1s1 57.9G 587.1M 57.3G 0% /mnt/usb0\n"
        )
        with mock.patch.object(usbcopy.shell, "run", return_value=df):
            data = usbcopy.list_drives(CFG)
        self.assertTrue(data["shsrv"])
        self.assertEqual([d["mount"] for d in data["drives"]], ["/mnt/usb0"])
        usb0 = data["drives"][0]
        self.assertTrue(usb0["space_known"])
        self.assertEqual(usb0["free"], int(57.3 * 1024 ** 3))
        self.assertEqual(usb0["name"], "usb0")

    def test_list_drives_without_shsrv(self):
        self.ftp.add_dir("/mnt/usb0")
        with mock.patch.object(usbcopy.shell, "run", side_effect=RuntimeError("shsrv off")):
            data = usbcopy.list_drives(CFG)
        self.assertFalse(data["shsrv"])
        self.assertEqual([d["mount"] for d in data["drives"]], ["/mnt/usb0"])
        self.assertFalse(data["drives"][0]["space_known"])
        self.assertEqual(data["drives"][0]["free"], 0)

    def test_copy_ps5_payloads_to_usb_and_back(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/ps5-exporter.elf", b"elf-bytes-1")
        self.ftp.add_file("/data/nexHEN/payloads/note.txt", b"hello")
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(res["files"], 2)
        self.assertEqual(res["bytes"], 16)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/ps5-exporter.elf"], b"elf-bytes-1")
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/note.txt"], b"hello")
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])
        res2 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertEqual(res2["files"], 2)
        self.assertEqual(res2["target"], "data/usb/usb0/payloads")
        with open(os.path.join(self.temp, "usb", "usb0", "payloads", "ps5-exporter.elf"), "rb") as f:
            self.assertEqual(f.read(), b"elf-bytes-1")
        self.assertIn("/mnt/usb0/ps5-aio-studio/payloads/note.txt", self.ftp.files)
        self.assertIn("/data/nexHEN/payloads/ps5-exporter.elf", self.ftp.files)

    def test_copy_pc_payload_library_to_usb(self):
        self.ftp.add_dir("/mnt/usb0")
        lib = os.path.join(self.temp, "payloads")
        os.makedirs(lib)
        with open(os.path.join(lib, "tiny.elf"), "wb") as f:
            f.write(b"pc-elf")
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "pc_payloads"})
        self.assertEqual(res["files"], 1)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/tiny.elf"], b"pc-elf")

    def test_copy_save_folder_to_usb(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/user/home/abc123/savedata_prospero/PPSA01234/sce_sd/save.dat", b"save-data")
        res = usbcopy.copy(CFG, {
            "mount": "/mnt/usb0", "direction": "to_usb", "kind": "saves",
            "user": "abc123", "platform": "ps5", "titleId": "PPSA01234",
        })
        self.assertEqual(res["files"], 1)
        key = "/mnt/usb0/ps5-aio-studio/saves/abc123/ps5/PPSA01234/sce_sd/save.dat"
        self.assertEqual(self.ftp.files[key], b"save-data")
        res2 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "saves"})
        self.assertEqual(res2["files"], 1)
        with open(os.path.join(self.temp, "usb", "usb0", "saves", "abc123", "ps5", "PPSA01234", "sce_sd", "save.dat"), "rb") as f:
            self.assertEqual(f.read(), b"save-data")

    def test_large_files_are_copied(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/small.elf", b"1234")
        self.ftp.add_file("/data/nexHEN/payloads/big.elf", b"123456789")
        self.assertFalse(hasattr(usbcopy, "MAX_FILE"))
        self.assertFalse(hasattr(usbcopy, "MAX_TOTAL"))
        self.assertFalse(hasattr(usbcopy, "MAX_FILES"))
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(sorted(c["name"] for c in res["copied"]), ["big.elf", "small.elf"])
        self.assertEqual(res["bytes"], 13)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/big.elf"], b"123456789")
        self.assertNotIn("Skipped", res["message"])

    def test_bad_inputs_are_rejected(self):
        self.ftp.add_dir("/mnt/usb0")
        cases = [
            ({"host": ""}, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"}),
            (CFG, {"mount": "/mnt/usb9", "direction": "to_usb", "kind": "payloads"}),
            (CFG, {"mount": "/mnt/usb7", "direction": "to_usb", "kind": "payloads"}),
            (CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "unknown"}),
            (CFG, {"mount": "/mnt/usb0", "direction": "sideways", "kind": "payloads"}),
            (CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "unknown"}),
            (CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "saves", "user": "../x", "titleId": "PPSA01234"}),
            (CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "saves", "user": "abc", "titleId": "bad"}),
        ]
        for cfg, body in cases:
            with self.subTest(body=body):
                with self.assertRaises(usbcopy.UsbCopyError):
                    usbcopy.copy(cfg, body)

    def test_empty_folder_and_missing_usb_message(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_dir("/data/nexHEN/payloads")
        with self.assertRaises(usbcopy.UsbCopyError) as ctx:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertIn("No files", str(ctx.exception))
        with self.assertRaises(usbcopy.UsbCopyError) as ctx2:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertIn("No files", str(ctx2.exception))
        self.ftp.add_dir("/mnt/usb0/ps5-aio-studio/payloads")
        with self.assertRaises(usbcopy.UsbCopyError) as ctx2b:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertIn("No files", str(ctx2b.exception))
        self.ftp.dirs.discard("/mnt/usb0")
        with self.assertRaises(usbcopy.UsbCopyError) as ctx3:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertIn("not mounted", str(ctx3.exception))


if __name__ == "__main__":
    unittest.main()
