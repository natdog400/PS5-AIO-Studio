"""Tests for the app self-update: target file, download check, restart and API route."""
import hashlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import app
from ps5link import appupdate, selfupdate, settings


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_opener(payload):
    def open_url(req, timeout=30):
        return FakeResponse(payload)
    return open_url


def wait_state(state, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if selfupdate.status()["state"] == state:
            return selfupdate.status()
        time.sleep(0.02)
    return selfupdate.status()


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="selfupdate_test_")
        self.exe = os.path.join(self.tmp, "PS5-AIO-Studio-v1.13.exe")
        with open(self.exe, "wb") as f:
            f.write(b"old exe")
        selfupdate.reset_job()

    def tearDown(self):
        end = time.time() + 2.0
        while selfupdate.status()["state"] == "downloading" and time.time() < end:
            time.sleep(0.02)
        selfupdate.reset_job()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_target_path_is_next_to_the_running_exe(self):
        path = selfupdate.target_path(self.exe, "PS5-AIO-Studio-v1.14.exe")
        self.assertEqual(path, os.path.join(self.tmp, "PS5-AIO-Studio-v1.14.exe"))
        same = selfupdate.target_path(self.exe, "PS5-AIO-Studio-v1.13.exe")
        self.assertEqual(same, os.path.join(self.tmp, "PS5-AIO-Studio-v1.13-new.exe"))
        with open(same, "wb") as f:
            f.write(b"x")
        again = selfupdate.target_path(self.exe, "PS5-AIO-Studio-v1.13.exe")
        self.assertEqual(again, os.path.join(self.tmp, "PS5-AIO-Studio-v1.13-new2.exe"))
        with self.assertRaises(selfupdate.SelfUpdateError):
            selfupdate.target_path(self.exe, "notes.txt")

    def test_download_checks_sha256_size_and_leaves_no_part_file(self):
        payload = b"new exe bytes" * 100
        sha = hashlib.sha256(payload).hexdigest()
        dest = os.path.join(self.tmp, "PS5-AIO-Studio-v1.14.exe")
        progress = []
        selfupdate.download(
            "https://example.test/app.exe", dest, sha, len(payload),
            progress=lambda got, total: progress.append((got, total)), opener=fake_opener(payload),
        )
        with open(dest, "rb") as f:
            self.assertEqual(f.read(), payload)
        self.assertEqual(progress[-1], (len(payload), len(payload)))
        self.assertFalse(os.path.exists(dest + ".part"))

        bad = os.path.join(self.tmp, "bad.exe")
        with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
            selfupdate.download("https://example.test/app.exe", bad, "0" * 64, len(payload), opener=fake_opener(payload))
        self.assertIn("SHA-256", str(ctx.exception))
        self.assertFalse(os.path.exists(bad))
        self.assertFalse(os.path.exists(bad + ".part"))

        with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
            selfupdate.download("https://example.test/app.exe", bad, sha, len(payload) + 1, opener=fake_opener(payload))
        self.assertIn("bytes", str(ctx.exception))
        self.assertFalse(os.path.exists(bad))

        with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
            selfupdate.download("https://example.test/app.exe", bad, "", len(payload), opener=fake_opener(payload))
        self.assertIn("SHA-256", str(ctx.exception))

        def boom(req, timeout=30):
            raise OSError("connection reset")

        with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
            selfupdate.download("https://example.test/app.exe", bad, sha, len(payload), opener=boom)
        self.assertIn("Cannot download", str(ctx.exception))
        self.assertFalse(os.path.exists(bad + ".part"))

    def test_start_downloads_to_exe_folder_and_restarts(self):
        payload = b"new build" * 50
        asset = {
            "name": "PS5-AIO-Studio-v1.14.exe", "url": "https://example.test/app.exe",
            "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
        }
        release = {"update_available": True, "asset": asset}
        calls = []
        done = threading.Event()

        def restart(new_exe, args):
            calls.append((new_exe, args))
            done.set()

        def download(url, dest, sha, size, progress):
            selfupdate.download(url, dest, sha, size, progress, opener=fake_opener(payload))

        job = selfupdate.start(
            ["--run-app", "--no-browser", "--port", "8765"], restart, exe_path=self.exe,
            check_fn=lambda: release, download_fn=download,
        )
        self.assertIn(job["state"], ("checking", "downloading"))
        self.assertTrue(done.wait(5))
        for _ in range(100):
            if selfupdate.status()["state"] == "restarting":
                break
            time.sleep(0.02)
        self.assertEqual(calls[0][1], ["--run-app", "--no-browser", "--port", "8765"])
        self.assertEqual(calls[0][0], os.path.join(self.tmp, "PS5-AIO-Studio-v1.14.exe"))
        with open(calls[0][0], "rb") as f:
            self.assertEqual(f.read(), payload)
        self.assertEqual(selfupdate.status()["state"], "restarting")
        self.assertEqual(selfupdate.status()["percent"], 100)
        self.assertEqual(selfupdate.status()["path"], calls[0][0])

    def test_restart_worker_is_not_daemon_so_the_restart_wait_and_fallback_can_run(self):
        # The server runs in the main thread. A daemon worker is killed when the main
        # thread ends after server.shutdown(), so the fallback never runs.
        made = []

        class FakeThread:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                made.append(self)

            def start(self):
                pass

        with mock.patch.object(selfupdate.threading, "Thread", FakeThread):
            selfupdate.start(["--run-app"], lambda *a: None, exe_path=self.exe, restart=True)
            self.assertFalse(made[-1].kwargs["daemon"])
            selfupdate.reset_job()
            selfupdate.start(["--run-app"], lambda *a: None, exe_path=self.exe, restart=False)
            self.assertTrue(made[-1].kwargs["daemon"])

    def test_start_refuses_source_runs_and_reports_errors(self):
        with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
            selfupdate.start([], lambda *a: None, exe_path="")
        self.assertIn("Windows .exe", str(ctx.exception))

        selfupdate.start([], lambda *a: None, exe_path=self.exe, check_fn=lambda: {"update_available": False})
        job = wait_state("error")
        self.assertIn("newest version", job["error"])

        # A second start after an error runs again (the error state is not active).
        selfupdate.reset_job()
        release = {"update_available": True, "asset": {
            "name": "PS5-AIO-Studio-v1.14.exe", "url": "https://example.test/app.exe", "size": 1, "sha256": "",
        }}
        selfupdate.start([], lambda *a: None, exe_path=self.exe, check_fn=lambda: release)
        job = wait_state("error")
        self.assertIn("SHA-256", job["error"])

    def test_launch_starts_new_exe_with_its_own_environment(self):
        with mock.patch.object(selfupdate.subprocess, "Popen") as popen:
            popen.return_value = object()
            selfupdate.launch(self.exe, ["--run-app", "--port", "8765"], env={"PATH": "x"})
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [self.exe, "--run-app", "--port", "8765"])
        self.assertEqual(kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertEqual(kwargs["cwd"], self.tmp)
        with mock.patch.object(selfupdate.subprocess, "Popen", side_effect=OSError("no access")):
            with self.assertRaises(selfupdate.SelfUpdateError) as ctx:
                selfupdate.launch(self.exe, [])
        self.assertIn("Cannot start the new app", str(ctx.exception))
        with self.assertRaises(selfupdate.SelfUpdateError):
            selfupdate.launch(os.path.join(self.tmp, "missing.exe"), [])


class ReleaseAssetTest(unittest.TestCase):
    def test_release_asset_carries_url_size_and_sha(self):
        data = {
            "tag_name": "v99.0",
            "assets": [
                {"name": "other.zip", "browser_download_url": "https://example.test/o.zip", "size": 1, "digest": "sha256:" + "c" * 64},
                {"name": "PS5-AIO-Studio-v99.0.exe", "browser_download_url": "https://example.test/app.exe",
                 "size": 5, "digest": "sha256:" + "d" * 64},
            ],
        }
        res = appupdate.check_release(data)
        self.assertEqual(res["asset"], {
            "name": "PS5-AIO-Studio-v99.0.exe", "url": "https://example.test/app.exe", "size": 5, "sha256": "d" * 64,
        })
        self.assertTrue(res["update_available"])
        self.assertFalse(res["self_update"])  # tests run from Python source
        no_asset = appupdate.check_release({"tag_name": "v99.0"})
        self.assertIsNone(no_asset["asset"])
        no_digest = appupdate.check_release({"tag_name": "v99.0", "assets": [{"name": "PS5-AIO-Studio-v99.0.exe"}]})
        self.assertEqual(no_digest["asset"]["sha256"], "")


class SelfUpdateRouteTest(unittest.TestCase):
    class FakeServer:
        server_address = ("127.0.0.1", 8765)

    class FakeHandler(app.Handler):
        def __init__(self, bind="127.0.0.1"):
            self.server = SelfUpdateRouteTest.FakeServer()
            self.server.server_address = (bind, 8765)
            self.sent = None

        def send_json(self, code, data):
            self.sent = (code, data)

    def test_post_builds_restart_args_from_the_server(self):
        handler = self.FakeHandler()
        with mock.patch.object(selfupdate, "start", return_value={"state": "checking"}) as start:
            app.Handler.api_app_self_update(handler, True)
        args, restart_fn = start.call_args[0]
        self.assertEqual(args, ["--run-app", "--no-browser", "--port", "8765"])
        self.assertEqual(restart_fn, handler._restart_for_update)
        self.assertEqual(handler.sent[0], 200)
        self.assertEqual(handler.sent[1]["job"], {"state": "checking"})
        self.assertEqual(start.call_args[1], {"restart": True})

        lan = self.FakeHandler("192.0.2.5")
        with mock.patch.object(selfupdate, "start", return_value={"state": "checking"}) as start:
            app.Handler.api_app_self_update(lan, False)
        self.assertEqual(start.call_args[0][0], ["--run-app", "--bind", "192.0.2.5", "--no-browser", "--port", "8765"])
        self.assertEqual(start.call_args[1], {"restart": False})

    def test_restart_launches_new_exe_and_stops_the_server(self):
        handler = self.FakeHandler()
        calls = []
        handler.server.shutdown = lambda: calls.append("shutdown")
        handler.server.server_close = lambda: calls.append("close")
        with mock.patch.object(app.autoloader, "host_stop", side_effect=lambda: calls.append("host_stop")), \
                mock.patch.object(selfupdate, "launch", side_effect=lambda exe, args: calls.append(("launch", exe, args))), \
                mock.patch.object(selfupdate, "wait_ready", side_effect=lambda port, timeout=25: calls.append(("wait", port, timeout)) or True), \
                mock.patch.object(selfupdate, "current_exe", return_value="C:/old/PS5-AIO-Studio-v1.13.exe"), \
                mock.patch.object(app.threading, "Timer") as timer:
            handler._restart_for_update("C:/new/PS5-AIO-Studio-v1.14.exe", ["--run-app", "--port", "8765"])
        # The server stops first so the new app can take the same port.
        self.assertIn("host_stop", calls)
        self.assertIn("shutdown", calls)
        self.assertIn("close", calls)
        self.assertLess(calls.index("close"), calls.index(("launch", "C:/new/PS5-AIO-Studio-v1.14.exe", ["--run-app", "--port", "8765"])))
        self.assertIn(("wait", 8765, 25), calls)
        self.assertEqual([c for c in calls if isinstance(c, tuple) and c[0] == "launch"],
                         [("launch", "C:/new/PS5-AIO-Studio-v1.14.exe", ["--run-app", "--port", "8765"])])
        self.assertEqual(timer.call_args[0][0], 0.5)
        self.assertEqual(timer.call_args[0][1], os._exit)
        self.assertEqual(timer.call_args[0][2], [0])

    def test_restart_starts_the_old_exe_again_when_the_new_one_does_not_answer(self):
        handler = self.FakeHandler()
        launched = []
        handler.server.shutdown = lambda: None
        handler.server.server_close = lambda: None
        with mock.patch.object(app.autoloader, "host_stop", lambda: None), \
                mock.patch.object(selfupdate, "launch", side_effect=lambda exe, args: launched.append(exe)), \
                mock.patch.object(selfupdate, "wait_ready", return_value=False), \
                mock.patch.object(selfupdate, "current_exe", return_value="C:/old/PS5-AIO-Studio-v1.13.exe"), \
                mock.patch.object(app.threading, "Timer") as timer:
            handler._restart_for_update("C:/new/PS5-AIO-Studio-v1.14.exe", ["--run-app", "--port", "8765"])
        self.assertEqual(launched, ["C:/new/PS5-AIO-Studio-v1.14.exe", "C:/old/PS5-AIO-Studio-v1.13.exe"])
        self.assertEqual(timer.call_args[0][1], os._exit)


class ReplaceOldLauncherTest(unittest.TestCase):
    """After a self-update the new .exe closes old launcher windows and opens its own."""

    def test_source_run_does_nothing(self):
        import launcher
        with mock.patch.object(launcher, "FROZEN", False):
            self.assertEqual(launcher.replace_old_launcher(8765), 0)

    @unittest.skipUnless(os.name == "nt", "launcher windows are Windows only")
    def test_update_closes_old_launcher_and_opens_new_one(self):
        import launcher
        mine = os.path.abspath("C:/new/PS5-AIO-Studio-v1.20.exe")
        old = os.path.abspath("C:/old/PS5-AIO-Studio-v1.19.exe")
        closed = []
        started = []
        with mock.patch.object(launcher, "FROZEN", True), \
                mock.patch.object(launcher.sys, "executable", mine), \
                mock.patch.object(launcher, "_launcher_windows", return_value=[(101, 11, old)]), \
                mock.patch.object(launcher, "_close_window", side_effect=lambda h: closed.append(h) or True), \
                mock.patch.object(launcher.subprocess, "Popen", side_effect=lambda cmd, **kw: started.append(cmd)):
            count = launcher.replace_old_launcher(8765)
        self.assertEqual(count, 1)
        self.assertEqual(closed, [101])
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0][0], mine)
        self.assertEqual(started[0][1:], ["--port", "8765"])

    @unittest.skipUnless(os.name == "nt", "launcher windows are Windows only")
    def test_new_launcher_already_open_is_kept(self):
        import launcher
        mine = os.path.abspath("C:/new/PS5-AIO-Studio-v1.20.exe")
        old = os.path.abspath("C:/old/PS5-AIO-Studio-v1.19.exe")
        closed = []
        wins = [(101, 11, old), (102, 12, mine)]
        with mock.patch.object(launcher, "FROZEN", True), \
                mock.patch.object(launcher.sys, "executable", mine), \
                mock.patch.object(launcher, "_launcher_windows", return_value=wins), \
                mock.patch.object(launcher, "_close_window", side_effect=lambda h: closed.append(h) or True), \
                mock.patch.object(launcher.subprocess, "Popen") as popen:
            count = launcher.replace_old_launcher(8765)
        self.assertEqual(count, 1)
        self.assertEqual(closed, [101])
        popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "launcher windows are Windows only")
    def test_normal_start_does_nothing(self):
        import launcher
        mine = os.path.abspath("C:/new/PS5-AIO-Studio-v1.20.exe")
        closed = []
        with mock.patch.object(launcher, "FROZEN", True), \
                mock.patch.object(launcher.sys, "executable", mine), \
                mock.patch.object(launcher, "_launcher_windows", return_value=[(102, 12, mine)]), \
                mock.patch.object(launcher, "_close_window", side_effect=lambda h: closed.append(h) or True), \
                mock.patch.object(launcher.subprocess, "Popen") as popen:
            count = launcher.replace_old_launcher(8765)
        self.assertEqual(count, 0)
        self.assertEqual(closed, [])
        popen.assert_not_called()


class AutoUpdateSettingTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="aio-autoupdate-")
        self.old = (settings.DATA_DIR, settings.CONFIG_PATH)
        settings.DATA_DIR = self.work
        settings.CONFIG_PATH = os.path.join(self.work, "config.json")
        settings.ensure_dirs()

    def tearDown(self):
        settings.DATA_DIR, settings.CONFIG_PATH = self.old
        shutil.rmtree(self.work, ignore_errors=True)

    def test_auto_update_app_defaults_off_and_round_trips(self):
        self.assertFalse(settings.load()["auto_update_app"])
        saved = settings.save({"host": "192.0.2.10", "auto_update_app": True})
        self.assertTrue(saved["auto_update_app"])
        self.assertTrue(settings.load()["auto_update_app"])
        exported = settings.export_settings()
        self.assertTrue(exported["settings"]["auto_update_app"])
        exported["settings"]["auto_update_app"] = False
        imported = settings.import_settings(json.loads(json.dumps(exported)))
        self.assertFalse(imported["auto_update_app"])
        self.assertFalse(settings.load()["auto_update_app"])


class AppUpdateCacheTest(unittest.TestCase):
    class FakeRes:
        def __init__(self, payload):
            self.payload = payload

        def read(self, n=-1):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def setUp(self):
        appupdate.clear_cache()

    def tearDown(self):
        appupdate.clear_cache()

    def test_saved_answer_is_used_until_refresh(self):
        calls = []

        def fake_urlopen(req, timeout=8):
            calls.append(req.full_url)
            return self.FakeRes({"tag_name": "v99.0", "assets": []})

        with mock.patch.object(appupdate.urllib.request, "urlopen", side_effect=fake_urlopen):
            first = appupdate.latest_release()
            second = appupdate.latest_release()
            self.assertEqual(len(calls), 1)
            third = appupdate.latest_release(refresh=True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(first["tag"], "v99.0")
        self.assertEqual(second["tag"], "v99.0")
        self.assertEqual(third["tag"], "v99.0")

    def test_error_is_not_saved(self):
        calls = []

        def fake_urlopen(req, timeout=8):
            calls.append(req.full_url)
            if len(calls) == 1:
                raise OSError("offline")
            return AppUpdateCacheTest.FakeRes({"tag_name": "v99.0", "assets": []})

        with mock.patch.object(appupdate.urllib.request, "urlopen", side_effect=fake_urlopen):
            with self.assertRaises(appupdate.AppUpdateError):
                appupdate.latest_release()
            result = appupdate.latest_release()
        self.assertEqual(result["tag"], "v99.0")
        self.assertEqual(len(calls), 2)

    def test_wait_ready_waits_for_an_answer(self):
        replies = [OSError("not yet"), self.FakeRes({})]

        def fake_urlopen(req, timeout=1.5):
            item = replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with mock.patch.object(selfupdate.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(selfupdate.time, "sleep", lambda s: None):
            self.assertTrue(selfupdate.wait_ready(8765, timeout=5))
        self.assertEqual(replies, [])


if __name__ == "__main__":
    unittest.main()
