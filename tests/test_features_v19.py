import json
import os
import posixpath
import shutil
import tempfile
import time
import unittest
from unittest import mock

from ps5link import appusb, ftpclient, settings, shell

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

PARAM = {
    "contentVersion": "01.060.000",
    "localizedParameters": {"en-US": {"titleName": "Demo App"}},
}
DF = (
    "Filesystem      Size  Used Avail Capacity  Mounted on\n"
    "/dev/da1s1       57.9G 587.1M 57.3G     0%  /mnt/usb0\n"
    "/system_data     8.0G  1.0G   7.0G      12%  /data\n"
)


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.on_upload = None
        self.fail_upload = None
        self.fail_rename = None

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data):
        path = posixpath.normpath(path)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return out

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def rename(self, src, dst):
        src, dst = posixpath.normpath(src), posixpath.normpath(dst)
        if self.fail_rename and self.fail_rename(src, dst):
            raise ftpclient.FTPError("PS5 FTP error: 550 rename failed for %s" % dst)
        if src not in self.dirs and src not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such item: %s" % src)
        if dst in self.dirs or dst in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 target exists: %s" % dst)
        if posixpath.dirname(dst) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no parent folder for %s" % dst)
        if src in self.dirs:
            for folder in list(self.dirs):
                if folder == src or folder.startswith(src + "/"):
                    self.dirs.discard(folder)
                    self.dirs.add(dst + folder[len(src):])
            for name in list(self.files):
                if name.startswith(src + "/"):
                    data = self.files.pop(name)
                    self.files[dst + name[len(src):]] = data
        else:
            self.files[dst] = self.files.pop(src)

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if is_dir:
            if path not in self.dirs:
                raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
            if any(p.startswith(path + "/") for p in self.files) or any(
                d != path and d.startswith(path + "/") for d in self.dirs
            ):
                raise ftpclient.FTPError("PS5 FTP error: 550 folder is not empty")
            self.dirs.discard(path)
        else:
            if path not in self.files:
                raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % path)
            self.files.pop(path)

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(self.files[remote])

    def upload(self, local, remote, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if self.fail_upload and self.fail_upload(remote):
            raise ftpclient.FTPError("PS5 FTP error: 552 upload failed for %s" % remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder for %s" % remote)
        with open(local, "rb") as f:
            self.files[remote] = f.read()
        if self.on_upload:
            self.on_upload(remote)

    def remote_size(self, remote):
        remote = posixpath.normpath(remote)
        return len(self.files[remote]) if remote in self.files else None

    def read_text(self, remote, missing_ok=False, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        return self.files[remote][:limit].decode("utf-8", "replace")

    def write_text(self, remote, text, ensure_parent=False):
        self.add_file(remote, text)

    def download_bytes(self, remote, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        return self.files[remote][:limit]

    def write_bytes(self, remote, data, atomic=True):
        self.add_file(remote, data)


def wait_job(timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        st = appusb.job_status()
        if not st["active"] and st["state"] not in ("idle", "running"):
            return st
        time.sleep(0.01)
    raise AssertionError("App USB job did not finish in time: %r" % appusb.job_status())


def add_app(ftp, root, files, param=None):
    files = dict(files)
    files.setdefault("eboot.bin", b"eboot-bytes")
    files.setdefault("sce_sys/param.json", json.dumps(param or PARAM).encode("utf-8"))
    for rel, data in files.items():
        ftp.add_file(posixpath.join(root, rel), data)


class AppUsbTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-appusb-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.ftp = FakeFTP()
        self.ftp.add_dir("/mnt/usb0")
        self.df = DF
        self.patches = [
            mock.patch.object(ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(settings, "TMP_DIR", os.path.join(self.temp, "tmp")),
            mock.patch.object(appusb.shell, "run", side_effect=self._run_shell),
            mock.patch.object(appusb.shell, "list_processes", side_effect=shell.ShellError("shsrv off")),
        ]
        os.makedirs(os.path.join(self.temp, "tmp"), exist_ok=True)
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        with appusb._job_lock:
            appusb._job.update({
                "active": False, "action": "", "state": "idle", "phase": "", "message": "", "error": "",
                "appId": "", "mount": "", "filesDone": 0, "totalFiles": 0, "bytesDone": 0,
                "totalBytes": 0, "started": 0, "finished": 0, "cancel": False,
            })

    def _run_shell(self, cfg, command, timeout=10.0):
        if command == "df":
            if isinstance(self.df, Exception):
                raise self.df
            return self.df
        raise shell.ShellError("unexpected command " + command)

    def usb_files(self, prefix="/mnt/usb0/ps5-aio-studio/"):
        return {k: v for k, v in self.ftp.files.items() if k.startswith(prefix)}

    def test_overview_lists_installed_and_usb_backups(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"e"})
        self.ftp.add_dir("/data/homebrew/notes")
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"e"})
        meta = {
            "appId": "PPSA99000", "title": "Demo App", "version": "v1.60",
            "files": 2, "bytes": 1234, "backedUp": "2026-12-24 10:00",
        }
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/apps/PPSA99000" + appusb.META_SUFFIX, json.dumps(meta))
        data = appusb.overview(CFG)
        self.assertEqual([d["mount"] for d in data["drives"]], ["/mnt/usb0"])
        self.assertEqual([a["appId"] for a in data["installed"]], ["PPSA99000"])
        self.assertEqual(data["installed"][0]["title"], "Demo App")
        self.assertEqual(data["installed"][0]["version"], "v1.60")
        self.assertEqual(len(data["backups"]), 1)
        b = data["backups"][0]
        self.assertEqual((b["appId"], b["mount"], b["files"], b["bytes"]), ("PPSA99000", "/mnt/usb0", 2, 1234))
        self.assertTrue(b["hasInfo"])
        self.assertEqual(b["backedUp"], "2026-12-24 10:00")

    def test_overview_mount_filter_and_no_host(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"e"})
        data = appusb.overview(CFG, "/mnt/usb0")
        self.assertEqual(len(data["backups"]), 1)
        with self.assertRaises(appusb.AppUsbError):
            appusb.overview({"host": ""})
        with self.assertRaises(appusb.AppUsbError):
            appusb.overview(CFG, "/mnt/usb9")

    def test_backup_to_usb_writes_files_and_info_file(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {
            "eboot.bin": b"eboot-bytes-123",
            "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
            "data/level1.bin": b"x" * 500,
        })
        self.ftp.add_dir("/mnt/usb0/other")
        job = appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "ppsa99000"})
        self.assertTrue(job["active"])
        st = wait_job()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual((st["filesDone"], st["totalFiles"]), (3, 3))
        base = "/mnt/usb0/ps5-aio-studio/apps/PPSA99000/"
        self.assertEqual(self.ftp.files[base + "eboot.bin"], b"eboot-bytes-123")
        self.assertEqual(self.ftp.files[base + "data/level1.bin"], b"x" * 500)
        self.assertIn("Demo App", appusb._read_meta(self.ftp, "/mnt/usb0", "PPSA99000")["title"])
        meta = json.loads(self.ftp.files["/mnt/usb0/ps5-aio-studio/apps/PPSA99000" + appusb.META_SUFFIX])
        self.assertEqual((meta["files"], meta["bytes"]), (3, 15 + len(json.dumps(PARAM)) + 500))
        self.assertEqual(meta["version"], "v1.60")
        # No staging folder left, no temp files left, console folder unchanged.
        self.assertFalse(any("/apps-staging" in k for k in self.ftp.dirs))
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"eboot-bytes-123")

    def test_backup_existing_needs_replace(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"new-eboot", "extra.bin": b"new-extra"})
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"old-eboot", "old.bin": b"old"})
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("already on /mnt/usb0", st["message"])
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5-aio-studio/apps/PPSA99000/old.bin"], b"old")

        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000", "replace": True})
        st = wait_job()
        self.assertEqual(st["state"], "done", st)
        base = "/mnt/usb0/ps5-aio-studio/apps/PPSA99000/"
        self.assertEqual(self.ftp.files[base + "eboot.bin"], b"new-eboot")
        self.assertEqual(self.ftp.files[base + "extra.bin"], b"new-extra")
        self.assertNotIn(base + "old.bin", self.ftp.files)
        self.assertFalse(any("/apps-old-" in k for k in self.ftp.dirs))
        self.assertFalse(any("/apps-old-" in k for k in self.ftp.files))

    def test_backup_free_space_and_missing_folder(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"x" * 100})
        self.df = (
            "Filesystem Size Used Avail Capacity Mounted on\n"
            "/dev/da1s1 1.0M 1.0M 0.0B 100% /mnt/usb0\n"
        )
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("Not enough free space", st["message"])
        self.assertEqual(self.usb_files(), {})

        self.df = DF
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA12345"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("was not found", st["message"])

    def test_backup_refuses_folder_that_is_not_an_app(self):
        self.ftp.add_file("/data/homebrew/PPSA99000/readme.txt", b"hello")
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("not a PS5 app folder", st["message"])
        self.assertEqual(self.usb_files(), {})

    def test_backup_upload_failure_cleans_staging(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {
            "eboot.bin": b"e", "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
            "big.bin": b"b" * 100,
        })
        self.ftp.fail_upload = lambda remote: remote.endswith("/big.bin")
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("Upload of big.bin failed", st["message"])
        self.assertFalse(any("apps-staging" in d for d in self.ftp.dirs))
        self.assertEqual(self.usb_files(), {})
        self.assertNotIn("/mnt/usb0/ps5-aio-studio/apps/PPSA99000/eboot.bin", self.ftp.files)

    def test_backup_cancel_cleans_staging(self):
        add_app(self.ftp, "/data/homebrew/PPSA99000", {
            "eboot.bin": b"e", "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
            "a.bin": b"a", "b.bin": b"b",
        })
        seen = []

        def on_upload(remote):
            seen.append(remote)
            if len(seen) == 1:
                appusb.cancel_job()

        self.ftp.on_upload = on_upload
        appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "cancelled", st)
        self.assertIn("not changed", st["message"])
        self.assertFalse(any("apps-staging" in d for d in self.ftp.dirs))
        self.assertEqual(self.usb_files(), {})
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_bad_backup_and_restore_inputs(self):
        cases = [
            (appusb.start_backup, {"host": ""}, {"mount": "/mnt/usb0", "appId": "PPSA99000"}),
            (appusb.start_backup, CFG, {"mount": "/mnt/usb9", "appId": "PPSA99000"}),
            (appusb.start_backup, CFG, {"mount": "/mnt/usb0", "appId": "../escape"}),
            (appusb.start_backup, CFG, {"mount": "/mnt/usb0", "appId": "homebrew"}),
            (appusb.start_restore, CFG, {"mount": "/mnt/usb0", "appId": "PPSA9900"}),
            (appusb.start_restore, CFG, {"mount": "/mnt/usb0", "appId": ""}),
        ]
        for func, cfg, body in cases:
            with self.subTest(func=func.__name__, body=body):
                with self.assertRaises(appusb.AppUsbError):
                    func(cfg, body)

    def test_restore_swaps_existing_app_and_keeps_old_folder(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {
            "eboot.bin": b"restored-eboot",
            "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
            "data/new.bin": b"new-data",
        })
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"old-eboot", "old-only.bin": b"old"})
        self.ftp.add_file("/data/ps5-aio-studio-backup/PPSA99000/stale.bin", b"stale")
        usb_before = dict(self.usb_files())
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "done", st)
        self.assertIn("Restored PPSA99000", st["message"])
        self.assertIn("/data/ps5-aio-studio-backup/PPSA99000", st["message"])
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"restored-eboot")
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/data/new.bin"], b"new-data")
        self.assertNotIn("/data/homebrew/PPSA99000/old-only.bin", self.ftp.files)
        self.assertEqual(self.ftp.files["/data/ps5-aio-studio-backup/PPSA99000/eboot.bin"], b"old-eboot")
        self.assertEqual(self.ftp.files["/data/ps5-aio-studio-backup/PPSA99000/old-only.bin"], b"old")
        self.assertNotIn("/data/ps5-aio-studio-backup/PPSA99000/stale.bin", self.ftp.files)
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))
        self.assertEqual(self.usb_files(), usb_before)
        self.assertEqual(os.listdir(os.path.join(self.temp, "tmp")), [])

    def test_restore_installs_into_empty_console(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"fresh"})
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"fresh")
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-backup") for d in self.ftp.dirs))

    def test_restore_refuses_backup_without_eboot(self):
        self.ftp.add_file("/mnt/usb0/ps5-aio-studio/apps/PPSA99000/readme.txt", b"nope")
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("not a PS5 app folder", st["message"])
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))

    def test_restore_refuses_running_app(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"restored"})
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"old"})
        procs = [{"pid": 5, "cmd": "eboot.bin", "app_id": "200a", "title_id": "PPSA99000"}]
        with mock.patch.object(appusb.shell, "list_processes", return_value=procs):
            appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
            st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("Close PPSA99000", st["message"])
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"old")
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))

    def test_restore_swap_failure_puts_the_old_folder_back(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {"eboot.bin": b"restored"})
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"old", "keep.bin": b"keep"})
        self.ftp.fail_rename = lambda src, dst: "/ps5-aio-studio-staging/" in src and dst == "/data/homebrew/PPSA99000"
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertIn("old app folder was put back", st["message"])
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"old")
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/keep.bin"], b"keep")
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-backup") for d in self.ftp.dirs))

    def test_restore_upload_failure_leaves_console_unchanged(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {
            "eboot.bin": b"restored", "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
        })
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"old"})
        self.ftp.fail_upload = lambda remote: "/data/ps5-aio-studio-staging/" in remote and remote.endswith("eboot.bin")
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "error")
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"old")
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))

    def test_restore_cancel_cleans_staging(self):
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {
            "eboot.bin": b"restored", "sce_sys/param.json": json.dumps(PARAM).encode("utf-8"),
            "x.bin": b"x",
        })
        add_app(self.ftp, "/data/homebrew/PPSA99000", {"eboot.bin": b"old"})
        seen = []

        def on_upload(remote):
            seen.append(remote)
            if len(seen) == 1:
                appusb.cancel_job()

        self.ftp.on_upload = on_upload
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "cancelled", st)
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99000/eboot.bin"], b"old")
        self.assertFalse(any(d.startswith("/data/ps5-aio-studio-staging") for d in self.ftp.dirs))
        self.assertFalse(any("appusb-" in x for x in os.listdir(os.path.join(self.temp, "tmp"))))

    def test_restore_refreshes_existing_registered_metadata_only(self):
        param_new = dict(PARAM, contentVersion="01.073.000")
        add_app(self.ftp, "/mnt/usb0/ps5-aio-studio/apps/PPSA99000", {
            "eboot.bin": b"e",
            "sce_sys/param.json": json.dumps(param_new).encode("utf-8"),
            "sce_sys/icon0.png": b"new-icon",
            "sce_sys/other.png": b"new-other",
        })
        self.ftp.add_file("/user/appmeta/PPSA99000/param.json", b"old-meta-param")
        self.ftp.add_file("/user/appmeta/PPSA99000/icon0.png", b"old-meta-icon")
        self.ftp.add_file("/user/app/PPSA99000/sce_sys/param.json", b"old-app-param")
        self.ftp.add_file("/user/app/PPSA99000/icon0.png", b"old-app-icon")
        appusb.start_restore(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
        st = wait_job()
        self.assertEqual(st["state"], "done", st)
        self.assertIn("Refreshed 4 app metadata files", st["message"])
        self.assertEqual(self.ftp.files["/user/appmeta/PPSA99000/param.json"], json.dumps(param_new).encode("utf-8"))
        self.assertEqual(self.ftp.files["/user/appmeta/PPSA99000/icon0.png"], b"new-icon")
        self.assertEqual(self.ftp.files["/user/app/PPSA99000/sce_sys/param.json"], json.dumps(param_new).encode("utf-8"))
        self.assertEqual(self.ftp.files["/user/app/PPSA99000/icon0.png"], b"new-icon")
        self.assertNotIn("/user/appmeta/PPSA99000/other.png", self.ftp.files)

    def test_job_lock_and_idle_cancel(self):
        self.assertFalse(appusb.cancel_job())
        self.assertFalse(appusb.job_status()["active"])
        with appusb._job_lock:
            appusb._job["active"] = True
        try:
            with self.assertRaises(appusb.AppUsbError) as ctx:
                appusb.start_backup(CFG, {"mount": "/mnt/usb0", "appId": "PPSA99000"})
            self.assertIn("already running", str(ctx.exception))
        finally:
            with appusb._job_lock:
                appusb._job["active"] = False


if __name__ == "__main__":
    unittest.main()
