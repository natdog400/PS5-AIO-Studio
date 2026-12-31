import hashlib
import json
import os
import posixpath
import shutil
import tempfile
import time
import unittest
from unittest import mock

from ps5link import ftpclient, media, settings, usbcopy
from ps5link.routefiles import FilesMixin
from ps5link.webutil import ApiError

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

DF_WITH_USB0 = (
    "Filesystem      Size  Used Avail Capacity  Mounted on\n"
    "/dev/da1s1       57.9G 587.1M 57.3G     0%  /mnt/usb0\n"
    "/system_data     8.0G  278.2M 7.1G      3%  /data\n"
)
DF_WITHOUT_USB = (
    "Filesystem      Size  Used Avail Capacity  Mounted on\n"
    "/system_data     8.0G  278.2M 7.1G      3%  /data\n"
)


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.chunk = 8
        self.on_data = None
        self.fail_download = None
        self.fail_mkdir = None

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data, modified=""):
        self.makedirs(posixpath.dirname(path))
        self.files[posixpath.normpath(path)] = (data, modified)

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
        for name, (data, modified) in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                entries.append({
                    "name": posixpath.basename(name), "dir": False, "size": len(data),
                    "path": name, "modified": modified,
                })
        return entries

    def makedirs(self, path):
        path = posixpath.normpath(path)
        if self.fail_mkdir and self.fail_mkdir(path):
            raise ftpclient.FTPError("550 No such file or directory")
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def download(self, remote, local, progress=None, should_cancel=None):
        remote = posixpath.normpath(remote)
        if self.fail_download and self.fail_download(remote):
            raise ftpclient.FTPError("550 download failed")
        if remote not in self.files:
            raise ftpclient.FTPError("550 no file")
        os.makedirs(os.path.dirname(local), exist_ok=True)
        data = self.files[remote][0]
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
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("550 no folder")
        with open(local, "rb") as f:
            data = f.read()
        with open(local, "rb") as f:
            self.files[remote] = (data, "")
            if progress:
                progress(len(data))

    def rename(self, src, dst):
        src, dst = posixpath.normpath(src), posixpath.normpath(dst)
        if src not in self.files:
            raise ftpclient.FTPError("550 no file")
        self.files[dst] = self.files.pop(src)

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if path in self.files:
            self.files.pop(path)
        elif is_dir and path in self.dirs:
            self.dirs.discard(path)
        else:
            raise ftpclient.FTPError("550 no file")


def wait_backup(timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        st = media.backup_job_status()
        if not st["active"] and st["state"] not in ("idle", "running", "starting"):
            return st
        time.sleep(0.01)
    raise AssertionError("Capture backup did not finish in time: %r" % media.backup_job_status())


class UsbMountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-usb-mount-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.ftp = FakeFTP()
        self.df = DF_WITH_USB0
        patches = [
            mock.patch.object(usbcopy.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(usbcopy.settings, "DATA_DIR", self.temp),
            mock.patch.object(usbcopy.settings, "TMP_DIR", os.path.join(self.temp, "tmp")),
            mock.patch.object(usbcopy.settings, "LIB_DIR", os.path.join(self.temp, "payloads")),
            mock.patch.object(usbcopy.shell, "run", side_effect=lambda cfg, cmd: self.df),
            mock.patch.object(usbcopy.settings, "ensure_dirs", lambda: [os.makedirs(p, exist_ok=True) for p in (
                self.temp, os.path.join(self.temp, "tmp"), os.path.join(self.temp, "payloads"))]),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_to_usb_stops_before_writing_when_df_has_no_usb_mount(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/shot.jpg", b"jpeg-bytes")
        self.df = DF_WITHOUT_USB
        with self.assertRaises(usbcopy.UsbCopyError) as ctx:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "screenshots"})
        self.assertIn("not mounted", str(ctx.exception))
        self.assertIn("/mnt/usb0", str(ctx.exception))
        self.assertEqual([f for f in self.ftp.files if f.startswith("/mnt/usb0")], [])
        self.assertEqual([d for d in self.ftp.dirs if d.startswith("/mnt/usb0/")], [])
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_from_usb_stops_when_df_has_no_usb_mount(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/payloads/one.elf", b"1")
        self.df = DF_WITHOUT_USB
        with self.assertRaises(usbcopy.UsbCopyError) as ctx:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "from_usb", "kind": "payloads"})
        self.assertIn("not mounted", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.temp, "usb")))

    def test_to_usb_creates_app_folders_when_mount_is_in_df(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/shot.jpg", b"jpeg-bytes")
        res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "screenshots"})
        self.assertEqual(res["files"], 1)
        key = "/mnt/usb0/ps5-aio-studio/screenshots/PPSA00001/01/shot.jpg"
        self.assertEqual(self.ftp.files[key][0], b"jpeg-bytes")

    def test_to_usb_clear_error_when_app_folder_cannot_be_created(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/shot.jpg", b"jpeg-bytes")
        self.ftp.fail_mkdir = lambda path: path.startswith("/mnt/usb0/ps5-aio-studio")
        with self.assertRaises(usbcopy.UsbCopyError) as ctx:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "screenshots"})
        self.assertIn("Cannot create the folder", str(ctx.exception))
        self.assertIn("/mnt/usb0/ps5-aio-studio/screenshots", str(ctx.exception))
        self.assertEqual([f for f in self.ftp.files if f.startswith("/mnt/usb0")], [])

    def test_mount_check_is_skipped_when_shsrv_does_not_answer(self):
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"elf")
        with mock.patch.object(usbcopy.shell, "run", side_effect=RuntimeError("shsrv off")):
            res = usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertEqual(res["files"], 1)
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/payloads/a.elf"][0], b"elf")

    def test_missing_mount_folder_still_gives_not_mounted_message(self):
        self.ftp.add_file("/data/nexHEN/payloads/a.elf", b"elf")
        with self.assertRaises(usbcopy.UsbCopyError) as ctx:
            usbcopy.copy(CFG, {"mount": "/mnt/usb0", "direction": "to_usb", "kind": "payloads"})
        self.assertIn("not mounted", str(ctx.exception))


class MediaBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-media-backup-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.ftp = FakeFTP()
        self.dirs = {
            "DATA_DIR": self.temp,
            "BACKUP_DIR": os.path.join(self.temp, "backups"),
            "TMP_DIR": os.path.join(self.temp, "tmp"),
            "LIB_DIR": os.path.join(self.temp, "payloads"),
        }
        patches = [
            mock.patch.object(media.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(media.settings, "DATA_DIR", self.temp),
            mock.patch.object(media.settings, "BACKUP_DIR", self.dirs["BACKUP_DIR"]),
            mock.patch.object(media.settings, "ensure_dirs", lambda: [
                os.makedirs(path, exist_ok=True) for path in (self.temp, self.dirs["BACKUP_DIR"])]),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        media._backup_cancel.clear()
        with media._root_lock:
            media._backup_job.update({
                "state": "idle", "kind": "", "folder": "", "relFolder": "", "message": "", "error": "",
                "currentFile": "", "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
                "started": 0.0, "finished": 0.0, "result": None, "failures": [],
            })

    def add_samples(self):
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/a.jpg", b"photo-a", "2026-01-02")
        self.ftp.add_file("/user/av_contents/photo/PPSA00002/02/b.png", b"photo-bb", "2026-01-01")
        self.ftp.add_file("/user/av_contents/video/PPSA00003/01/c.mp4", b"clip-ccc", "")

    def test_backup_all_saves_every_capture_with_index(self):
        self.add_samples()
        job = media.start_backup(CFG, "all")
        self.assertTrue(job["active"])
        st = wait_backup()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["totalFiles"], 3)
        self.assertEqual(st["filesDone"], 3)
        res = st["result"]
        self.assertTrue(res["ok"])
        self.assertEqual(res["files"], 3)
        self.assertEqual(res["bytes"], 7 + 8 + 8)
        self.assertEqual(res["failed"], 0)
        self.assertTrue(st["folder"].startswith(os.path.join(self.temp, "backups", "media")))
        self.assertTrue(st["relFolder"].startswith("backups/media/"))
        with open(os.path.join(st["folder"], "photo", "PPSA00001", "01", "a.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"photo-a")
        with open(os.path.join(st["folder"], "video", "PPSA00003", "01", "c.mp4"), "rb") as f:
            self.assertEqual(f.read(), b"clip-ccc")
        with open(os.path.join(st["folder"], "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.assertEqual(index["kind"], "all")
        self.assertEqual(index["filesCount"], 3)
        self.assertEqual(index["bytes"], 23)
        self.assertEqual(index["failed"], [])
        by_saved = {entry["saved"]: entry for entry in index["files"]}
        self.assertEqual(set(by_saved), {
            "photo/PPSA00001/01/a.jpg", "photo/PPSA00002/02/b.png", "video/PPSA00003/01/c.mp4",
        })
        for saved, entry in by_saved.items():
            path = os.path.join(st["folder"], saved.replace("/", os.sep))
            with open(path, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            self.assertEqual(entry["size"], os.path.getsize(path))
            self.assertEqual(entry["sha256"], digest)
        leftovers = [name for _root, _dirs, files in os.walk(st["folder"]) for name in files if name.endswith(".part")]
        self.assertEqual(leftovers, [])
        self.assertIn("Backed up 3 captures", st["message"])
        self.assertIn("data/backups/media/", st["message"])

    def test_backup_kind_photo_only(self):
        self.add_samples()
        media.start_backup(CFG, "photo")
        st = wait_backup()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["result"]["files"], 2)
        self.assertFalse(os.path.exists(os.path.join(st["folder"], "video")))

    def test_one_failed_file_keeps_others_and_index(self):
        self.add_samples()
        self.ftp.fail_download = lambda remote: remote.endswith("b.png")
        media.start_backup(CFG, "all")
        st = wait_backup()
        self.assertEqual(st["state"], "done", st)
        res = st["result"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["files"], 2)
        self.assertEqual(res["failed"], 1)
        self.assertEqual(st["failures"][0]["name"], "photo/PPSA00002/02/b.png")
        self.assertIn("Backed up 2 of 3 captures", st["message"])
        self.assertIn("1 file failed", st["message"])
        self.assertFalse(os.path.exists(os.path.join(st["folder"], "photo", "PPSA00002", "02", "b.png")))
        with open(os.path.join(st["folder"], "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.assertEqual(index["filesCount"], 2)
        self.assertEqual(index["failed"][0]["name"], "photo/PPSA00002/02/b.png")

    def test_cancel_mid_backup_keeps_saved_files(self):
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/z_first.jpg", b"first-photo", "2026-01-03")
        self.ftp.add_file("/user/av_contents/photo/PPSA00001/01/a_second.jpg", b"second-photo", "")

        def on_data(kind, remote, pos):
            if kind == "download" and remote.endswith("a_second.jpg"):
                media.cancel_backup()

        self.ftp.on_data = on_data
        media.start_backup(CFG, "all")
        st = wait_backup()
        self.assertEqual(st["state"], "cancelled", st)
        self.assertIn("Backup cancelled", st["message"])
        self.assertTrue(os.path.isfile(os.path.join(st["folder"], "photo", "PPSA00001", "01", "z_first.jpg")))
        second = os.path.join(st["folder"], "photo", "PPSA00001", "01", "a_second.jpg")
        self.assertFalse(os.path.exists(second))
        self.assertFalse(os.path.exists(second + ".part"))
        with open(os.path.join(st["folder"], "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.assertEqual(index["filesCount"], 1)
        self.assertEqual(index["files"][0]["saved"], "photo/PPSA00001/01/z_first.jpg")

    def test_no_captures_gives_clear_error_and_no_folder(self):
        self.ftp.add_dir("/user/av_contents/photo")
        media.start_backup(CFG, "all")
        st = wait_backup()
        self.assertEqual(st["state"], "error", st)
        self.assertIn("No screenshots or video clips", st["error"])
        base = os.path.join(self.temp, "backups", "media")
        self.assertFalse(os.path.isdir(base) and os.listdir(base))

    def test_start_checks_host_and_running_job(self):
        with self.assertRaises(media.MediaError) as ctx:
            media.start_backup({"host": ""}, "all")
        self.assertIn("No PS5 address", str(ctx.exception))
        with media._root_lock:
            media._backup_job["state"] = "running"
        with self.assertRaises(media.MediaError) as ctx2:
            media.start_backup(CFG, "all")
        self.assertIn("already running", str(ctx2.exception))
        self.assertTrue(media.cancel_backup())
        media._backup_cancel.clear()
        with media._root_lock:
            media._backup_job["state"] = "idle"
        self.assertFalse(media.cancel_backup())


class Harness(FilesMixin):
    def __init__(self, body=None):
        self.body = body or {}
        self.sent = None

    def read_json(self):
        return self.body

    def send_json(self, code, payload):
        self.sent = (code, payload)


class MediaBackupRouteTests(unittest.TestCase):
    def test_job_route_returns_status(self):
        h = Harness()
        h.api_media_backup_job()
        self.assertEqual(h.sent[0], 200)
        self.assertTrue(h.sent[1]["ok"])
        self.assertIn("state", h.sent[1]["job"])

    def test_start_route_needs_a_console_address(self):
        h = Harness({"kind": "all"})
        with mock.patch("ps5link.routefiles.settings.load", return_value={"host": ""}):
            with self.assertRaises(ApiError) as ctx:
                h.api_media_backup_start()
        self.assertEqual(ctx.exception.code, 400)
        self.assertIn("No PS5 address", str(ctx.exception))

    def test_start_route_passes_kind_and_cancel_route_reports_stop(self):
        h = Harness({"kind": "photo"})
        with mock.patch("ps5link.routefiles.settings.load", return_value={"host": "192.0.2.10"}), \
                mock.patch("ps5link.routefiles.media.start_backup",
                           return_value={"state": "starting"}) as start:
            h.api_media_backup_start()
        self.assertEqual(h.sent[0], 200)
        start.assert_called_once()
        self.assertEqual(start.call_args[0][1], "photo")
        h2 = Harness()
        with mock.patch("ps5link.routefiles.media.cancel_backup", return_value=True), \
                mock.patch("ps5link.routefiles.media.backup_job_status", return_value={"state": "running"}):
            h2.api_media_backup_cancel()
        self.assertEqual(h2.sent[0], 200)
        self.assertIn("Stopping", h2.sent[1]["message"])


if __name__ == "__main__":
    unittest.main()
