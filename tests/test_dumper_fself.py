import ftplib
import json
import os
import posixpath
import shutil
import tempfile
import time
import unittest
from unittest import mock

from ps5link import dumper, ftpclient

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    """PS5FTP stand-in for the upload worker: directories and files in memory."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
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

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return out

    def storbinary(self, cmd, reader, blocksize=8192):
        if not cmd.startswith("STOR "):
            raise ftplib.error_perm("500 unexpected command")
        target = posixpath.normpath(cmd[5:])
        if posixpath.dirname(target) not in self.dirs:
            raise ftplib.error_perm("550 no folder")
        data = b""
        while True:
            chunk = reader.read(blocksize)
            if not chunk:
                break
            data += chunk
        self.files[target] = data

    def delete(self, path):
        path = posixpath.normpath(path)
        if path not in self.files:
            raise ftpclient.FTPError("550 no such file: %s" % path)
        self.files.pop(path)

    def rename(self, src, dst):
        src, dst = posixpath.normpath(src), posixpath.normpath(dst)
        if src not in self.files:
            raise ftpclient.FTPError("550 no such file: %s" % src)
        self.files[dst] = self.files.pop(src)

    def read_text(self, path, missing_ok=False, limit=65536):
        path = posixpath.normpath(path)
        if path not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("550 no such file: %s" % path)
        return self.files[path][:limit].decode("utf-8", "replace")

    def write_text(self, path, text, ensure_parent=False):
        path = posixpath.normpath(path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(path))
        self.files[path] = text.encode("utf-8")


def wait_upload(timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        st = dumper.copy_status()
        if st["state"] not in ("starting", "planning", "running"):
            return st
        time.sleep(0.01)
    raise AssertionError("copy to PS5 did not finish in time: %r" % dumper.copy_status())


class DumperFselfTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-fself-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.dumps = os.path.join(self.temp, "dumps")
        os.makedirs(self.dumps, exist_ok=True)
        self.ftp = FakeFTP()
        self.calls = []
        self.history = []
        self.find_port = 8081
        self.http_error = None
        self.converted = 4

        def fake_http(host, port, method, path, params=None, timeout=8.0):
            self.calls.append({
                "host": host, "port": port, "method": method, "path": path,
                "params": params, "timeout": timeout,
            })
            if self.http_error is not None:
                raise self.http_error
            return {"converted": self.converted, "skipped": 3}

        patches = [
            mock.patch.object(dumper.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
            mock.patch.object(dumper.settings, "DUMPS_DIR", self.dumps),
            mock.patch.object(dumper.settings, "ensure_dirs", lambda: None),
            mock.patch.object(dumper.history, "add", side_effect=lambda *a, **k: self.history.append((a, k))),
            mock.patch.object(dumper, "find", side_effect=lambda host, hint=None: self.find_port),
            mock.patch.object(dumper, "ensure_token", lambda *a, **k: "tok"),
            mock.patch.object(dumper, "_http", side_effect=fake_http),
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

    def make_dump(self, folder, info=True):
        base = os.path.join(self.dumps, folder)
        os.makedirs(os.path.join(base, "sce_sys"), exist_ok=True)
        with open(os.path.join(base, "eboot.bin"), "wb") as f:
            f.write(b"\x7fELF" + b"0" * 60)
        with open(os.path.join(base, "sce_sys", "param.sfo"), "wb") as f:
            f.write(b"SFO")
        if info:
            with open(os.path.join(self.dumps, folder + dumper.INFO_SUFFIX), "w", encoding="utf-8") as f:
                json.dump({"tool": "ps5-app-dumper", "state": "done",
                           "settings": {"decrypt": 1, "fself": 0}}, f)

    def test_game_copy_to_ps5_turns_the_uploaded_files_into_fself(self):
        folder = "CUSA03817-app0_Demo"
        self.make_dump(folder)
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertTrue(st["verified"])
        self.assertIn("The sizes match the files on this PC.", st["message"])
        self.assertIn("4 files in the game folder %s became FSELF files" % folder,
                      st["message"])
        self.assertIn("/data/homebrew/%s/eboot.bin" % folder, self.ftp.files)
        self.assertIn("/data/homebrew/%s/sce_sys/param.sfo" % folder, self.ftp.files)
        self.assertIn("/data/homebrew/%s.dump-info.json" % folder, self.ftp.files)
        self.assertEqual(len(self.calls), 1, self.calls)
        call = self.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["path"], "/api/dumps/fself")
        self.assertEqual(call["host"], CFG["host"])
        self.assertEqual(call["port"], 8081)
        self.assertEqual(call["timeout"], dumper.FSELF_TIMEOUT)
        self.assertEqual(call["params"], {
            "mount": "/data", "dir": "homebrew", "folder": folder, "token": "tok",
        })
        self.assertEqual(len(self.history), 1)
        self.assertIn("became FSELF files", self.history[0][1]["message"])

    def test_usb_copy_passes_the_usb_mount_and_homebrew_dir(self):
        folder = "PPSA19644-app0_Demo"
        self.make_dump(folder)
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/mnt/usb0")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertIn("/mnt/usb0/homebrew/%s/eboot.bin" % folder, self.ftp.files)
        self.assertEqual(self.calls[0]["params"]["mount"], "/mnt/usb0")
        self.assertEqual(self.calls[0]["params"]["dir"], "homebrew")

    def test_dlc_copy_does_not_run_fself(self):
        folder = "EP9000-CUSA03817_00-DEMO-ac"
        self.make_dump(folder)
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo DLC", "kind": "dlc"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertIn("/data/homebrew/ps5-app-dumper/dumps/%s/eboot.bin" % folder, self.ftp.files)
        self.assertEqual(self.calls, [])
        self.assertNotIn("FSELF", st["message"])

    def test_copy_without_app_dumper_leaves_plain_files_and_a_note(self):
        folder = "CUSA03817-app0_Demo"
        self.make_dump(folder)
        self.find_port = None
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertTrue(st["verified"])
        self.assertIn("/data/homebrew/%s/eboot.bin" % folder, self.ftp.files)
        self.assertEqual(self.calls, [])
        self.assertIn("The App Dumper is off, so the game files were left as plain ELF files", st["message"])
        self.assertIn("Start App Dumper, then press Copy to PS5 again to turn them into FSELF files", st["message"])
        self.assertIn("Start App Dumper, then press Copy to PS5 again", self.history[0][1]["message"])
        self.assertNotIn("start from its folder", st["message"])

    def test_fself_error_keeps_the_copy_done_with_a_note(self):
        folder = "CUSA03817-app0_Demo"
        self.make_dump(folder)
        self.http_error = dumper.DumperError("a dump or a move is running", status=409)
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertTrue(st["verified"])
        self.assertIn("/data/homebrew/%s/eboot.bin" % folder, self.ftp.files)
        self.assertIn("was not turned into FSELF files (a dump or a move is running)", st["message"])
        self.assertIn("Press Copy to PS5 again later, or press FSELF on its Dumps page in the App Dumper", st["message"])
        self.assertNotIn("start from its folder", st["message"])
        self.assertNotIn("became FSELF", st["message"])

    def test_old_app_dumper_gives_an_update_note(self):
        folder = "CUSA03817-app0_Demo"
        self.make_dump(folder)
        self.http_error = dumper.DumperError("The App Dumper answered with error 404.", status=404)
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertIn("this App Dumper version has no FSELF option; update the App Dumper", st["message"])

    def test_copy_with_same_sizes_skips_files_but_still_checks_fself(self):
        folder = "CUSA03817-app0_Demo"
        self.make_dump(folder)
        self.ftp.makedirs("/data/homebrew/" + folder + "/sce_sys")
        self.ftp.files["/data/homebrew/" + folder + "/eboot.bin"] = b"\x7fELF" + b"0" * 60
        self.ftp.files["/data/homebrew/" + folder + "/sce_sys/param.sfo"] = b"SFO"
        self.converted = 0
        dumper.start_upload(CFG, [{"folder": folder, "title": "Demo", "kind": "game"}], mount="/data")
        st = wait_upload()
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["skippedFiles"], 2)
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn("FSELF", st["message"])
        self.assertNotIn("became FSELF", self.history[0][1]["message"])

    def test_fself_dump_rejects_bad_names_before_any_request(self):
        with self.assertRaises(dumper.DumperError):
            dumper.fself_dump(CFG["host"], 8081, CFG, "/data", "homebrew", "../evil")
        with self.assertRaises(dumper.DumperError):
            dumper.fself_dump(CFG["host"], 8081, CFG, "/system", "homebrew", "CUSA03817-app0_Demo")
        self.assertEqual(self.calls, [])


class RestoreTargetsFtpTests(unittest.TestCase):
    def test_lists_only_open_drives_and_no_free_space(self):
        ftp = FakeFTP()
        for mount in ("/data", "/mnt/usb0", "/mnt/usb1", "/mnt/ext0"):
            ftp.makedirs(mount)
        ftp.files["/mnt/usb0/readme.txt"] = b"hi"
        with mock.patch.object(dumper.ftpclient, "PS5FTP", side_effect=lambda cfg: ftp):
            targets = dumper.restore_targets_ftp(CFG)
        self.assertEqual([t["mount"] for t in targets], ["/data", "/mnt/usb0"])
        self.assertEqual([t["internal"] for t in targets], [True, False])
        for target in targets:
            self.assertTrue(target["writable"])
            self.assertEqual(target["freeBytes"], 0)
            self.assertEqual(target["totalBytes"], 0)


if __name__ == "__main__":
    unittest.main()
