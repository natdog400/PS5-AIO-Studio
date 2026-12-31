"""Tests for v1.19 long-job progress and resume: Store update progress and dump copy resume."""

import ftplib
import os
import posixpath
import shutil
import tempfile
import time
import unittest
import zipfile
from unittest import mock

import app as app_module
from ps5link import dumper, ftpclient, settings
from ps5link import routestore
from ps5link.routestore import StoreMixin

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class StoreFakeFTP:
    """PS5FTP stand-in for the app ZIP upload: dirs and files in memory."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.uploads = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def add_file(self, path, data=b"x"):
        path = posixpath.normpath(path)
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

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
                data = self.files[name]
                out.append({"name": posixpath.basename(name), "dir": False,
                            "size": len(data), "path": name})
        return out

    def upload(self, local_path, remote_path, ensure_parent=False, progress=None):
        target = posixpath.normpath(remote_path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(target))
        data = b""
        with open(local_path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                data += chunk
                if progress:
                    progress(len(chunk))
        self.files[target] = data
        self.uploads.append(target)

    def read_text(self, remote_path, missing_ok=False, limit=512 * 1024):
        path = posixpath.normpath(remote_path)
        if path not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % path)
        return self.files[path][:limit].decode("utf-8", "replace")

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if is_dir:
            if path not in self.dirs:
                raise ftpclient.FTPError("PS5 FTP error: 550 No such directory")
            if any(posixpath.dirname(d) == path and d != path for d in self.dirs) or any(
                posixpath.dirname(f) == path for f in self.files
            ):
                raise ftpclient.FTPError("PS5 FTP error: 550 Directory not empty")
            self.dirs.discard(path)
            return
        if path not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % path)
        self.files.pop(path)

    def rename(self, src, dst):
        src, dst = posixpath.normpath(src), posixpath.normpath(dst)
        if src not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % src)
        prefix = src + "/"
        for folder in sorted(list(self.dirs)):
            if folder == src:
                self.dirs.discard(folder)
                self.dirs.add(dst)
                self.makedirs(posixpath.dirname(dst))
            elif folder.startswith(prefix):
                self.dirs.discard(folder)
                self.dirs.add(dst + "/" + folder[len(prefix):])
                self.makedirs(posixpath.dirname(dst + "/" + folder[len(prefix):]))
        for name in sorted(list(self.files)):
            if name.startswith(prefix):
                data = self.files.pop(name)
                new = dst + "/" + name[len(prefix):]
                self.makedirs(posixpath.dirname(new))
                self.files[new] = data


def make_app_zip(base, app_id, files):
    path = os.path.join(base, "app.zip")
    with zipfile.ZipFile(path, "w") as zf:
        for rel, data in files.items():
            zf.writestr("%s/%s" % (app_id, rel), data)
    return path


class StoreUpdateProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-v119-store-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.ftp = StoreFakeFTP()
        routestore.update_job_reset()
        self.addCleanup(routestore.update_job_reset)
        patches = [
            mock.patch.object(routestore.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(routestore.settings, "TMP_DIR", self.temp),
            mock.patch.object(routestore.shell, "list_processes", return_value=[]),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.handler = app_module.Handler.__new__(app_module.Handler)
        self.files = {
            "eboot.bin": b"\x7fELF" + b"0" * 120,
            "sce_sys/param.json": b"{}",
            "sce_sys/icon0.png": b"PNG" + b"1" * 40,
        }
        self.total_bytes = sum(len(v) for v in self.files.values())

    def test_new_install_reports_upload_progress(self):
        zip_path = make_app_zip(self.temp, "PPSA99059", self.files)
        item = {"name": "Demo", "app_id": "PPSA99059", "install_dir": "/data/homebrew"}
        calls = []

        def progress(done, total, sent, total_bytes):
            calls.append((done, total, sent, total_bytes))

        app_id, steps, info = self.handler.install_app_zip(item, zip_path, CFG, progress=progress)

        self.assertEqual(app_id, "PPSA99059")
        self.assertFalse(info["updated"])
        self.assertEqual(calls[0], (0, 3, 0, self.total_bytes))
        self.assertEqual(calls[-1], (3, 3, self.total_bytes, self.total_bytes))
        self.assertEqual([c[0] for c in calls], sorted(c[0] for c in calls))
        self.assertIn("/data/homebrew/PPSA99059/eboot.bin", self.ftp.files)
        self.assertTrue(any("installed to /data/homebrew/PPSA99059" in s for s in steps))

    def test_update_reports_progress_and_still_cleans_the_staging_root(self):
        self.ftp.add_file("/data/homebrew/PPSA99059/eboot.bin", b"old")
        zip_path = make_app_zip(self.temp, "PPSA99059", self.files)
        item = {"name": "Demo", "app_id": "PPSA99059", "install_dir": "/data/homebrew"}
        calls = []

        def progress(done, total, sent, total_bytes):
            calls.append((done, total, sent, total_bytes))

        app_id, steps, info = self.handler.install_app_zip(item, zip_path, CFG, progress=progress)

        self.assertTrue(info["updated"])
        self.assertEqual(calls[-1], (3, 3, self.total_bytes, self.total_bytes))
        self.assertEqual(self.ftp.files["/data/homebrew/PPSA99059/eboot.bin"], self.files["eboot.bin"])
        self.assertIn("/data/ps5-aio-studio-backup/PPSA99059/eboot.bin", self.ftp.files)
        self.assertNotIn("/data/ps5-aio-studio-staging", self.ftp.dirs)

    def test_updates_apply_job_shows_progress_and_last_result(self):
        items = [
            {"key": "ps5:demo", "scope": "ps5", "id": "demo", "name": "Demo", "kind": "app"},
        ]
        seen = {}

        def fake_install(self_handler, item_id, mode="library", tag=None, progress=None):
            self.assertEqual(mode, "ps5")
            self.assertTrue(callable(progress))
            progress(2, 4, 200, 400)
            seen.update(routestore.update_job_status())
            return {"message": "Demo updated."}

        class FakeHandler(StoreMixin):
            def read_json(self):
                return {"keys": ["ps5:demo"]}

            def send_json(self, code, data):
                self.code = code
                self.data = data
                return data

        handler = FakeHandler()
        with mock.patch.object(routestore.settings, "load", return_value=CFG), \
                mock.patch.object(StoreMixin, "collect_updates", return_value=items), \
                mock.patch.object(StoreMixin, "store_install", fake_install):
            StoreMixin.api_updates_apply(handler)

        self.assertEqual(handler.code, 200)
        self.assertEqual(handler.data["updated"], 1)
        self.assertEqual(handler.data["failed"], 0)
        self.assertTrue(seen["active"])
        self.assertEqual(seen["state"], "running")
        self.assertEqual(seen["item"], "Demo")
        self.assertEqual((seen["done"], seen["total"], seen["bytes"], seen["totalBytes"]), (2, 4, 200, 400))
        self.assertEqual(seen["percent"], 50)
        self.assertIn("Demo", seen["message"])
        job = routestore.update_job_status()
        self.assertFalse(job["active"])
        self.assertEqual(job["state"], "done")
        self.assertTrue(job["ok"])
        self.assertEqual(job["finished"] > 0, True)
        self.assertEqual(job["updated"], 1)
        self.assertEqual(job["items"][0]["state"], "done")
        self.assertIn("Updated 1 of 1 item.", job["message"])
        self.assertEqual(job["items"][0]["message"], "Demo updated.")

    def test_updates_apply_job_records_an_error(self):
        items = [
            {"key": "ps5:demo", "scope": "ps5", "id": "demo", "name": "Demo", "kind": "app"},
        ]

        def fake_install(self_handler, item_id, mode="library", tag=None, progress=None):
            raise RuntimeError("upload broke")

        class FakeHandler(StoreMixin):
            def read_json(self):
                return {}

            def send_json(self, code, data):
                self.code = code
                self.data = data
                return data

        handler = FakeHandler()
        with mock.patch.object(routestore.settings, "load", return_value=CFG), \
                mock.patch.object(StoreMixin, "collect_updates", return_value=items), \
                mock.patch.object(StoreMixin, "store_install", fake_install):
            StoreMixin.api_updates_apply(handler)

        self.assertEqual(handler.data["failed"], 1)
        job = routestore.update_job_status()
        self.assertFalse(job["active"])
        self.assertEqual(job["state"], "error")
        self.assertFalse(job["ok"])
        self.assertIn("upload broke", job["message"])
        self.assertEqual(job["items"][0]["state"], "error")

        # The job endpoint answers through the same mixin method.
        class JobHandler:
            def send_json(self, code, data):
                self.code, self.data = code, data
                return data

        jh = JobHandler()
        StoreMixin.api_updates_apply_job(jh)
        self.assertEqual(jh.data["job"]["state"], "error")


class DownloadFakeFTP:
    """PS5FTP stand-in for the dump copy-to-PC worker."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.downloads = []
        self.ftp = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def add_file(self, path, data):
        path = posixpath.normpath(path)
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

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
                data = self.files[name]
                out.append({"name": posixpath.basename(name), "dir": False,
                            "size": len(data), "path": name})
        return out

    def retrbinary(self, cmd, callback, blocksize=8192, rest=None):
        if not cmd.startswith("RETR "):
            raise ftplib.error_perm("500 unexpected command")
        target = posixpath.normpath(cmd[5:])
        if target not in self.files:
            raise ftplib.error_perm("550 no such file")
        data = self.files[target]
        self.downloads.append(target)
        for start in range(0, len(data), blocksize):
            callback(data[start:start + blocksize])

    def read_text(self, path, missing_ok=False, limit=65536):
        path = posixpath.normpath(path)
        if path not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("550 no such file: %s" % path)
        return self.files[path][:limit].decode("utf-8", "replace")


def wait_copy(timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        st = dumper.copy_status()
        if st["state"] not in ("starting", "planning", "running"):
            return st
        time.sleep(0.01)
    raise AssertionError("copy did not finish in time: %r" % dumper.copy_status())


class CopyProgressResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-v119-copy-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.dumps = os.path.join(self.temp, "dumps")
        os.makedirs(self.dumps, exist_ok=True)
        self.ftp = DownloadFakeFTP()
        self.history = []
        patches = [
            mock.patch.object(dumper.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(dumper.settings, "DUMPS_DIR", self.dumps),
            mock.patch.object(dumper.settings, "ensure_dirs", lambda: None),
            mock.patch.object(dumper.history, "add", side_effect=lambda *a, **k: self.history.append((a, k))),
            mock.patch.object(dumper, "invalidate_pc_cache", lambda: None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with dumper._copy_lock:
            dumper._copy.update({
                "state": "idle", "direction": "", "folder": "", "title": "", "folders": [],
                "mount": "", "remote": "", "local": "", "totalBytes": 0, "copiedBytes": 0,
                "totalFiles": 0, "filesDone": 0, "skippedFiles": 0, "currentFile": "",
                "message": "", "error": "", "verified": False, "startedAt": 0.0, "finishedAt": 0.0,
            })
        dumper._copy_cancel.clear()

    def test_resume_skips_equal_files_and_reports_progress(self):
        folder = "PPSA12345-app0_Demo"
        remote = "/data/homebrew/ps5-app-dumper/dumps/" + folder
        eboot = b"\x7fELF" + b"0" * 60
        sfo = b"SFO"
        self.ftp.add_file(remote + "/eboot.bin", eboot)
        self.ftp.add_file(remote + "/sce_sys/param.sfo", sfo)
        local = os.path.join(self.dumps, folder)
        os.makedirs(os.path.join(local, "sce_sys"))
        with open(os.path.join(local, "eboot.bin"), "wb") as f:
            f.write(eboot)  # same size: kept from an earlier copy (resume)
        with open(os.path.join(local, "eboot.bin.part"), "wb") as f:
            f.write(b"leftover")

        st = dumper.start_copy(CFG, [{
            "mount": "/data", "dir": "homebrew/ps5-app-dumper/dumps", "folder": folder,
            "title": "Demo", "kind": "game", "bytes": len(eboot) + len(sfo),
        }])
        self.assertIn(st["state"], ("starting", "running"))
        st = wait_copy()

        self.assertEqual(st["state"], "done", st)
        self.assertTrue(st["verified"])
        self.assertEqual(st["totalFiles"], 2)
        self.assertEqual(st["filesDone"], 2)
        self.assertEqual(st["doneFiles"], 2)
        self.assertEqual(st["skippedFiles"], 1)
        self.assertEqual(st["totalBytes"], len(eboot) + len(sfo))
        self.assertEqual(st["doneBytes"], len(eboot) + len(sfo))
        self.assertEqual(st["copiedBytes"], st["doneBytes"])
        self.assertEqual(st["percent"], 100)
        self.assertEqual(st["currentFile"], "")
        self.assertIn("Resumed: 1 file already on this PC was kept.", st["message"])
        self.assertIn("The sizes match the files on the PS5.", st["message"])
        self.assertEqual(self.ftp.downloads, [remote + "/sce_sys/param.sfo"])
        with open(os.path.join(local, "sce_sys", "param.sfo"), "rb") as f:
            self.assertEqual(f.read(), sfo)
        with open(os.path.join(local, "eboot.bin"), "rb") as f:
            self.assertEqual(f.read(), eboot)

    def test_copy_checks_sizes_at_the_end_and_fails_on_a_bad_file(self):
        folder = "PPSA12345-app0_Bad"
        remote = "/data/homebrew/ps5-app-dumper/dumps/" + folder
        self.ftp.add_file(remote + "/eboot.bin", b"\x7fELF" + b"0" * 60)
        local = os.path.join(self.dumps, folder)
        os.makedirs(local)
        # Shrink the saved file right after the download; the final size check must fail.
        original_replace = os.replace

        def bad_replace(src, dst):
            original_replace(src, dst)
            with open(dst, "wb") as f:
                f.write(b"x")  # final size check must catch this

        with mock.patch.object(dumper.os, "replace", side_effect=bad_replace):
            dumper.start_copy(CFG, [{
                "mount": "/data", "dir": "homebrew/ps5-app-dumper/dumps", "folder": folder,
                "title": "Bad", "kind": "game", "bytes": 65,
            }])
            st = wait_copy()
        self.assertEqual(st["state"], "error", st)
        self.assertFalse(st["verified"])
        self.assertIn("do not match the sizes on the PS5", st["message"])

    def test_status_has_the_progress_keys_before_any_copy(self):
        st = dumper.copy_status()
        for key in ("totalFiles", "doneFiles", "totalBytes", "doneBytes", "speed", "currentFile",
                    "filesDone", "copiedBytes", "skippedFiles", "percent"):
            self.assertIn(key, st)
        self.assertEqual(st["doneFiles"], 0)
        self.assertEqual(st["doneBytes"], 0)


if __name__ == "__main__":
    unittest.main()
