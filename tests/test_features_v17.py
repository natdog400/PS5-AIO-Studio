import os
import posixpath
import shutil
import tempfile
import time
import unittest
from unittest import mock

from ps5link import ftpclient, settings, usbcopy

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.chunk = 8
        self.on_data = None
        self.on_upload = None
        self.fail_upload = None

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

    def download(self, remote, local, progress=None, should_cancel=None):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("550 no file")
        os.makedirs(os.path.dirname(local), exist_ok=True)
        data = self.files[remote]
        with open(local, "wb") as f:
            for start in range(0, len(data), self.chunk):
                if should_cancel and should_cancel():
                    raise ftpclient.FTPCancelled("The copy was cancelled.")
                piece = data[start:start + self.chunk]
                f.write(piece)
                if progress:
                    progress(len(piece))
                if self.on_data:
                    self.on_data("download", remote, start + len(piece))

    def upload(self, local, remote, ensure_parent=False, progress=None, should_cancel=None):
        remote = posixpath.normpath(remote)
        if self.fail_upload and self.fail_upload(remote):
            raise ftpclient.FTPError("550 upload failed")
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("550 no folder")
        out = b""
        with open(local, "rb") as f:
            while True:
                if should_cancel and should_cancel():
                    raise ftpclient.FTPCancelled("The copy was cancelled.")
                piece = f.read(self.chunk)
                if not piece:
                    break
                out += piece
                if progress:
                    progress(len(piece))
                if self.on_data:
                    self.on_data("upload", remote, len(out))
        self.files[remote] = out
        if self.on_upload:
            self.on_upload(remote)

    def rename(self, src, dst):
        src, dst = posixpath.normpath(src), posixpath.normpath(dst)
        if src not in self.files:
            raise ftpclient.FTPError("550 no file")
        if dst in self.files or dst in self.dirs:
            raise ftpclient.FTPError("550 target exists")
        self.files[dst] = self.files.pop(src)

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if path in self.files:
            self.files.pop(path)
        elif is_dir and path in self.dirs:
            self.dirs.discard(path)
        else:
            raise ftpclient.FTPError("550 no file")


def wait_usb_job(timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        st = usbcopy.job_status()
        if not st["active"] and st["state"] not in ("idle", "running", "starting"):
            return st
        time.sleep(0.01)
    raise AssertionError("USB copy job did not finish in time: %r" % usbcopy.job_status())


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
            mock.patch.object(usbcopy.shell, "run", side_effect=RuntimeError("shsrv off")),
            mock.patch.object(usbcopy.settings, "ensure_dirs", lambda: [os.makedirs(p, exist_ok=True) for p in (
                self.temp, os.path.join(self.temp, "tmp"), os.path.join(self.temp, "payloads"))]),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        usbcopy._cancel.clear()
        with usbcopy._job_lock:
            usbcopy._job.update({
                "state": "idle", "direction": "", "kind": "", "mount": "", "target": "",
                "message": "", "error": "", "currentFile": "", "filesDone": 0, "totalFiles": 0,
                "bytesDone": 0, "totalBytes": 0, "started": 0.0, "finished": 0.0, "cancel": False,
            })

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
        self.assertEqual(data["space_error"], "")

    def test_list_drives_without_shsrv(self):
        self.ftp.add_file("/mnt/usb0/readme.txt", b"hi")
        self.ftp.add_dir("/mnt/usb1")
        self.ftp.add_dir("/mnt/usb2")
        with mock.patch.object(usbcopy.shell, "run", side_effect=RuntimeError("shsrv off")):
            data = usbcopy.list_drives(CFG)
        self.assertFalse(data["shsrv"])
        self.assertEqual([d["mount"] for d in data["drives"]], ["/mnt/usb0"])
        self.assertFalse(data["drives"][0]["space_known"])
        self.assertEqual(data["drives"][0]["free"], 0)
        self.assertIn("shsrv", data["space_error"])
        self.assertIn("did not answer", data["space_error"])

    def test_list_drives_hides_empty_mounts_when_space_is_unknown(self):
        for mount in ("/mnt/usb0", "/mnt/usb1", "/mnt/usb7"):
            self.ftp.add_dir(mount)
        with mock.patch.object(usbcopy.shell, "run", side_effect=usbcopy.shell.ShellError("no answer")):
            data = usbcopy.list_drives(CFG)
        self.assertFalse(data["shsrv"])
        self.assertEqual(data["drives"], [])
        self.assertIn("did not answer", data["space_error"])

    def test_list_drives_space_error_when_df_is_empty(self):
        self.ftp.add_dir("/mnt/usb0")
        with mock.patch.object(usbcopy.shell, "run", return_value="garbage\n"):
            data = usbcopy.list_drives(CFG)
        self.assertFalse(data["shsrv"])
        self.assertEqual(data["drives"], [])
        self.assertIn("gave no free-space data", data["space_error"])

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


    def test_job_copies_to_usb_and_tracks_progress(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"a" * 20)
        self.ftp.add_file("/data/nexHEN/payloads/b.elf", b"b" * 12)
        job = usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertTrue(job["active"])
        st = wait_usb_job()
        self.assertEqual(st["state"], "done", st)
        self.assertFalse(st["active"])
        self.assertEqual(st["filesDone"], 2)
        self.assertEqual(st["totalFiles"], 2)
        self.assertEqual(st["bytesDone"], 32)
        self.assertEqual(st["totalBytes"], 32)
        self.assertEqual(st["currentFile"], "")
        self.assertIn("Copied 2 files (32 B)", st["message"])
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/a.elf"], b"a" * 20)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/b.elf"], b"b" * 12)
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/a.elf.part", self.ftp.files)
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_job_copies_from_usb_to_pc(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/one.elf", b"1" * 30)
        usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        st = wait_usb_job()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["filesDone"], 1)
        self.assertEqual(st["bytesDone"], 30)
        self.assertEqual(st["target"], "data/usb/usb0/payloads")
        with open(os.path.join(self.temp, "usb", "usb0", "payloads", "one.elf"), "rb") as f:
            self.assertEqual(f.read(), b"1" * 30)
        self.assertEqual(os.listdir(os.path.join(self.temp, "usb", "usb0", "payloads")), ["one.elf"])
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_copy_removes_old_part_files_on_usb(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/old.elf.part", b"old")
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/sub/stale.bin.part", b"stale")
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/keep.elf", b"k" * 4)
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/old.elf.part", self.ftp.files)
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/sub/stale.bin.part", self.ftp.files)
        self.assertEqual([c["name"] for c in res["copied"]], ["keep.elf"])
        self.assertEqual(os.listdir(os.path.join(self.temp, "usb", "usb0", "payloads")), ["keep.elf"])

    def test_job_stop_mid_file_removes_part_file(self):
        self.ftp.add_dir("/mnt/usb0")
        data = b"x" * 64
        self.ftp.add_file("/data/nexHEN/payloads/big.elf", data)
        self.ftp.chunk = 8
        stopped = []

        def on_data(phase, remote, done):
            if phase == "upload" and done >= 8 and not stopped:
                stopped.append(True)
                self.assertTrue(usbcopy.cancel_job())

        self.ftp.on_data = on_data
        usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        st = wait_usb_job()
        self.assertEqual(st["state"], "cancelled", st)
        self.assertFalse(st["active"])
        self.assertIn("cancelled", st["message"].lower())
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/big.elf", self.ftp.files)
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/big.elf.part", self.ftp.files)
        self.assertEqual(self.ftp.files["/data/nexHEN/payloads/big.elf"], data)
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_job_error_when_drive_is_not_mounted(self):
        usbcopy.start_copy(CFG, {"mount": "/mnt/usb7", "direction": "to_usb", "kind": "payloads"})
        st = wait_usb_job()
        self.assertEqual(st["state"], "error", st)
        self.assertIn("not mounted", st["message"])
        self.assertFalse(st["active"])

    def test_copy_skips_same_size_files_and_resumes(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"a" * 20)
        self.ftp.add_file("/data/nexHEN/payloads/b.elf", b"b" * 12)
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(res["files"], 2)
        self.assertEqual(res["skipped"], [])
        # Second run: both files are already there with the same size.
        res2 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(res2["files"], 0)
        self.assertEqual(res2["bytes"], 0)
        self.assertEqual(sorted(s["name"] for s in res2["skipped"]), ["a.elf", "b.elf"])
        self.assertEqual(
            res2["message"],
            "All 2 files were already on the USB drive in /mnt/usb0/ps5-aio-studio/payloads. Nothing was copied.",
        )
        # A file with a different size is copied again; the same-size file stays skipped.
        self.ftp.add_file("/data/nexHEN/payloads/b.elf", b"b" * 10)
        self.ftp.add_file("/data/nexHEN/payloads/c.elf", b"c" * 5)
        res3 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(sorted(c["name"] for c in res3["copied"]), ["b.elf", "c.elf"])
        self.assertEqual([s["name"] for s in res3["skipped"]], ["a.elf"])
        self.assertEqual(res3["bytes"], 15)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/b.elf"], b"b" * 10)
        self.assertIn("Skipped 1 file", res3["message"])

    def test_job_copy_resumes_and_skips_same_size_files(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"a" * 20)
        usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        first = wait_usb_job()
        self.assertEqual(first["state"], "done", first)
        self.assertEqual(first["filesDone"], 1)
        usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        second = wait_usb_job()
        self.assertEqual(second["state"], "done", second)
        self.assertEqual(second["filesDone"], 0)
        self.assertEqual(
            second["message"],
            "The file was already on the USB drive in /mnt/usb0/ps5-aio-studio/payloads. Nothing was copied.",
        )

    def test_copy_from_usb_skips_same_size_local_files(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/one.elf", b"1" * 30)
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertEqual(res["files"], 1)
        res2 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertEqual(res2["files"], 0)
        self.assertEqual([s["name"] for s in res2["skipped"]], ["one.elf"])
        self.assertEqual(
            res2["message"],
            "The file was already in data/usb/usb0/payloads on this PC. Nothing was copied.",
        )
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/one.elf", b"1" * 12)
        res3 = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertEqual(res3["files"], 1)
        with open(os.path.join(self.temp, "usb", "usb0", "payloads", "one.elf"), "rb") as f:
            self.assertEqual(f.read(), b"1" * 12)

    def test_copy_checks_free_space_on_usb_drive(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"a" * 20)
        df = (
            "Filesystem Size Used Avail Capacity Mounted on\n"
            "/dev/da1s1 57.9G 587.1M 0.0B 100% /mnt/usb0\n"
        )
        with mock.patch.object(usbcopy.shell, "run", return_value=df):
            with self.assertRaises(usbcopy.UsbCopyError) as ctx:
                usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertIn("Not enough free space on /mnt/usb0", str(ctx.exception))
        self.assertIn("Nothing was copied", str(ctx.exception))
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads/a.elf", self.ftp.files)
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/payloads", self.ftp.dirs)

    def test_copy_checks_free_space_on_pc(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/one.elf", b"1" * 30)
        with mock.patch.object(usbcopy.shutil, "disk_usage", return_value=mock.Mock(free=5)):
            with self.assertRaises(usbcopy.UsbCopyError) as ctx:
                usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertIn("Not enough free space on this PC", str(ctx.exception))
        self.assertIn("Nothing was copied", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.temp, "usb")))

    def test_copy_unknown_free_space_does_not_block(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"a" * 20)
        with mock.patch.object(usbcopy.shell, "run", side_effect=RuntimeError("no answer")):
            res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(res["files"], 1)

    def test_job_refuses_second_job_and_bad_input(self):
        self.assertFalse(usbcopy.cancel_job())
        with usbcopy._job_lock:
            usbcopy._job["state"] = "running"
        try:
            with self.assertRaises(usbcopy.UsbCopyError) as ctx:
                usbcopy.start_copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
            self.assertIn("already running", str(ctx.exception))
        finally:
            with usbcopy._job_lock:
                usbcopy._job["state"] = "idle"
        with self.assertRaises(usbcopy.UsbCopyError):
            usbcopy.start_copy(CFG, {"mount": "/mnt/usb9", "direction": "to_usb", "kind": "payloads"})


if __name__ == "__main__":
    unittest.main()
