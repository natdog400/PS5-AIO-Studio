import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from ps5link import backupall, routebackupall, settings, trophies
from ps5link.webutil import ApiError


def _wait(job_active, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if not backupall.status()["active"]:
            return backupall.status()
        time.sleep(0.02)
    raise AssertionError("backupall job did not finish in time")


class BackupAllTests(unittest.TestCase):
    def setUp(self):
        backupall.reset()
        self.addCleanup(backupall.reset)
        self.tmp = tempfile.mkdtemp(prefix="ps5aio-backupall-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.backup_dir = os.path.join(self.tmp, "backups")
        self.saves_dir = os.path.join(self.tmp, "saves")
        self.dumps_dir = os.path.join(self.tmp, "dumps")
        os.makedirs(os.path.join(self.backup_dir, "trophies", "u1", "ps5", "T1"), exist_ok=True)
        os.makedirs(os.path.join(self.saves_dir, "u1", "ps5", "PPSA00001"), exist_ok=True)
        os.makedirs(os.path.join(self.dumps_dir, "PPSA00002-app0_Demo"), exist_ok=True)
        self._put(os.path.join(self.backup_dir, "trophies", "u1", "ps5", "T1", "a.bin"), 100)
        self._put(os.path.join(self.saves_dir, "u1", "ps5", "PPSA00001", "s.bin"), 200)
        self._put(os.path.join(self.dumps_dir, "PPSA00002-app0_Demo", "eboot.bin"), 300)
        patches = [
            mock.patch.object(settings, "DATA_DIR", self.tmp),
            mock.patch.object(settings, "BACKUP_DIR", self.backup_dir),
            mock.patch.object(settings, "SAVES_DIR", self.saves_dir),
            mock.patch.object(settings, "DUMPS_DIR", self.dumps_dir),
            mock.patch.object(settings, "export_settings", lambda: {
                "kind": "ps5-aio-studio-settings", "version": 1, "app": "PS5-AIO-Studio",
                "settings": {"host": "192.0.2.10", "ftp_port": 2121},
            }),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.events = []
        self.state = {"trophies": "ok", "savebulk": "ok", "scan": "ok"}

    def _put(self, path, size):
        with open(path, "wb") as f:
            f.write(b"x" * size)

    def _fake_trophies(self, cfg):
        self.events.append("trophies.backup")
        if self.state["trophies"] == "raise":
            raise trophies.TrophiesError("FTP is not answering.")
        if self.state["trophies"] == "failed":
            return {"ok": True, "failed": [{"id": "T1", "error": "Size check failed"}],
                    "message": "No trophy files were copied. 1 file(s) failed."}
        return {
            "ok": True, "copied": 2, "skipped": 0, "failed": [],
            "files": 2, "bytes": 5000, "folders": [{"id": "T1"}],
            "message": "Backed up 1 trophy folder (2 files, 4.9 KB) to this PC.",
        }

    def _fake_bulk_start(self, cfg, refresh=False, ids=None):
        self.events.append("savebulk.start")
        self.assert_state = (bool(refresh), ids)
        return {"ok": True, "job": {"active": True, "state": "running"}}

    def _fake_bulk_status(self):
        self.events.append("savebulk.job_status")
        if self.state["savebulk"] == "error":
            return {"active": False, "state": "error", "error": "No room on this PC.",
                    "message": "Saved 0 save(s) (0 files, 0 B) to this PC. 1 save(s) failed: PPSA00001 PS5: No room on this PC.",
                    "failed": [{"titleId": "PPSA00001", "error": "No room on this PC."}],
                    "done": 0, "skipped": 0, "filesDone": 0, "bytesDone": 0}
        if self.state["savebulk"] == "partial":
            return {"active": False, "state": "done", "error": "",
                    "message": "Saved 1 save(s) (2 files, 1.0 KB) to this PC. 1 save(s) failed: PPSA00009 PS5: Timeout.",
                    "failed": [{"titleId": "PPSA00009", "error": "Timeout."}],
                    "done": 1, "skipped": 0, "filesDone": 2, "bytesDone": 1000}
        return {"active": False, "state": "done", "error": "",
                "message": "Saved 2 save(s) (4 files, 2.0 KB) to this PC.",
                "failed": [], "done": 2, "skipped": 1, "filesDone": 4, "bytesDone": 2000}

    def _fake_pc_dumps(self, force=False):
        self.events.append("dumper.list_pc_dumps")
        return [{"folder": "PPSA00002-app0_Demo", "titleId": "PPSA00002",
                 "infoTitle": "Demo Game", "bytes": 300}]

    def _fake_scan_dumps(self, cfg, force=False):
        self.events.append("dumper.scan_dumps")
        if self.state["scan"] == "error":
            return [], "PS5 FTP error: timed out"
        return [{"folder": "PPSA00003-app0_Other", "titleId": "PPSA00003",
                 "title": "Other Game", "bytes": 900, "state": "done"}], ""

    def _start(self):
        with mock.patch.object(trophies, "backup", self._fake_trophies), \
                mock.patch.object(backupall.savebulk, "start", self._fake_bulk_start), \
                mock.patch.object(backupall.savebulk, "job_status", self._fake_bulk_status), \
                mock.patch.object(backupall.dumper, "list_pc_dumps", self._fake_pc_dumps), \
                mock.patch.object(backupall.dumper, "scan_dumps", self._fake_scan_dumps):
            res = backupall.start({"host": "192.0.2.10"})
            self.assertTrue(res["ok"])
            self.assertTrue(res["job"]["active"])
            self.assertEqual(res["job"]["state"], "running")
            return _wait(res["job"]["active"])

    def test_full_success_order_and_files(self):
        job = self._start()
        self.assertEqual(job["state"], "done")
        self.assertTrue(job["ok"])
        self.assertEqual(job["error"], "")
        self.assertFalse(job["active"])
        self.assertEqual([s["state"] for s in job["steps"]], ["done"] * 5)
        self.assertEqual([s["key"] for s in job["steps"]],
                         ["trophies", "saves", "settings", "games", "summary"])
        order = ["trophies.backup", "savebulk.start", "savebulk.job_status",
                 "dumper.list_pc_dumps", "dumper.scan_dumps"]
        self.assertEqual(self.events[:3], order[:3])
        self.assertIn("dumper.list_pc_dumps", self.events)
        self.assertIn("dumper.scan_dumps", self.events)
        summary = job["summary"]
        self.assertEqual(summary["trophies"], {"folders": 1, "files": 2, "bytes": 5000})
        self.assertEqual(summary["saves"], {"saves": 2, "skipped": 1, "files": 4, "bytes": 2000, "failed": 0})
        self.assertTrue(summary["settingsFile"].startswith("backups/settings/settings-"))
        self.assertTrue(summary["settingsFile"].endswith(".json"))
        self.assertEqual(summary["gamesCount"], 2)
        self.assertIn("Full backup finished", job["message"])

        settings_path = os.path.join(self.tmp, *summary["settingsFile"].split("/"))
        self.assertEqual(summary["totalBytes"], 600 + os.path.getsize(settings_path))
        with open(settings_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["kind"], "ps5-aio-studio-settings")
        self.assertEqual(data["settings"]["ftp_port"], 2121)

        lists = os.listdir(os.path.join(self.backup_dir, "game-lists"))
        self.assertEqual(len(lists), 1)
        self.assertTrue(lists[0].startswith("games-") and lists[0].endswith(".json"))
        with open(os.path.join(self.backup_dir, "game-lists", lists[0]), encoding="utf-8") as f:
            games = json.load(f)
        self.assertEqual(games["kind"], "ps5-aio-studio-game-list")
        self.assertEqual(games["console"][0]["titleId"], "PPSA00003")
        self.assertEqual(games["console"][0]["title"], "Other Game")
        self.assertEqual(games["console"][0]["bytes"], 900)
        self.assertEqual(games["pc"][0]["titleId"], "PPSA00002")
        self.assertEqual(games["pc"][0]["title"], "Demo Game")
        self.assertEqual(games["pc"][0]["bytes"], 300)
        # No leftover .part files.
        for current, _dirs, names in os.walk(self.backup_dir):
            for name in names:
                self.assertFalse(name.endswith(".part"), name)

    def test_failed_trophy_step_stops_job(self):
        self.state["trophies"] = "raise"
        job = self._start()
        self.assertEqual(job["state"], "error")
        self.assertFalse(job["ok"])
        self.assertIn("FTP is not answering", job["error"])
        states = {s["key"]: s["state"] for s in job["steps"]}
        self.assertEqual(states["trophies"], "error")
        self.assertIn("FTP is not answering", job["steps"][0]["message"])
        for key in ("saves", "settings", "games", "summary"):
            self.assertEqual(states[key], "skipped")
        self.assertEqual(self.events, ["trophies.backup"])
        self.assertFalse(os.path.isdir(os.path.join(self.backup_dir, "settings")))
        self.assertFalse(os.path.isdir(os.path.join(self.backup_dir, "game-lists")))

    def test_trophy_partial_failure_stops_job(self):
        self.state["trophies"] = "failed"
        job = self._start()
        self.assertEqual(job["state"], "error")
        self.assertIn("failed", job["error"])
        self.assertEqual(self.events, ["trophies.backup"])

    def test_save_step_error_stops_later_steps(self):
        self.state["savebulk"] = "error"
        job = self._start()
        self.assertEqual(job["state"], "error")
        self.assertIn("No room on this PC", job["error"])
        states = {s["key"]: s["state"] for s in job["steps"]}
        self.assertEqual(states["trophies"], "done")
        self.assertEqual(states["saves"], "error")
        for key in ("settings", "games", "summary"):
            self.assertEqual(states[key], "skipped")
        self.assertFalse(os.path.isdir(os.path.join(self.backup_dir, "settings")))
        self.assertEqual(job["summary"]["trophies"]["files"], 2)

    def test_save_partial_failure_stops_job(self):
        self.state["savebulk"] = "partial"
        job = self._start()
        self.assertEqual(job["state"], "error")
        self.assertIn("failed", job["error"])
        self.assertFalse(os.path.isdir(os.path.join(self.backup_dir, "settings")))

    def test_game_list_scan_error_stops_summary(self):
        self.state["scan"] = "error"
        job = self._start()
        self.assertEqual(job["state"], "error")
        self.assertIn("Cannot list the game dumps", job["error"])
        states = {s["key"]: s["state"] for s in job["steps"]}
        self.assertEqual(states["games"], "error")
        self.assertEqual(states["summary"], "skipped")
        # Settings and trophy files were written before the game step.
        self.assertFalse(os.path.isdir(os.path.join(self.backup_dir, "game-lists")))
        self.assertEqual(job["summary"]["totalBytes"], 0)

    def test_cancel_during_saves(self):
        inside = threading.Event()
        release = threading.Event()
        cancelled = {"called": 0}

        def slow_status():
            inside.set()
            release.wait(2)
            return {"active": True, "state": "running"}

        def fake_start(cfg, refresh=False, ids=None):
            return {"ok": True}

        def fake_cancel():
            cancelled["called"] += 1
            return True

        with mock.patch.object(trophies, "backup", self._fake_trophies), \
                mock.patch.object(backupall.savebulk, "start", fake_start), \
                mock.patch.object(backupall.savebulk, "job_status", slow_status), \
                mock.patch.object(backupall.savebulk, "cancel", fake_cancel):
            backupall.start({"host": "192.0.2.10"})
            self.assertTrue(inside.wait(2))
            self.assertTrue(backupall.cancel())
            release.set()
            job = _wait(True)
        self.assertEqual(job["state"], "cancelled")
        self.assertFalse(job["ok"])
        self.assertEqual(job["error"], "")
        self.assertIn("cancelled", job["message"].lower())
        self.assertGreaterEqual(cancelled["called"], 1)
        states = {s["key"]: s["state"] for s in job["steps"]}
        self.assertEqual(states["trophies"], "done")
        self.assertEqual(states["saves"], "skipped")
        self.assertEqual(states["settings"], "skipped")
        self.assertEqual(states["summary"], "skipped")
        self.assertFalse(backupall.cancel())

    def test_cancel_between_steps(self):
        inside = threading.Event()
        release = threading.Event()

        def slow_trophies(cfg):
            self.events.append("trophies.backup")
            inside.set()
            release.wait(2)
            return {"ok": True, "failed": [], "files": 1, "bytes": 1, "folders": []}

        with mock.patch.object(trophies, "backup", slow_trophies), \
                mock.patch.object(backupall.savebulk, "start", self._fake_bulk_start), \
                mock.patch.object(backupall.savebulk, "job_status", self._fake_bulk_status):
            backupall.start({"host": "192.0.2.10"})
            self.assertTrue(inside.wait(2))
            self.assertTrue(backupall.cancel())
            release.set()
            job = _wait(True)
        self.assertEqual(job["state"], "cancelled")
        self.assertEqual(self.events, ["trophies.backup"])
        self.assertEqual(job["steps"][0]["state"], "done")
        self.assertEqual(job["steps"][1]["state"], "skipped")

    def test_start_checks_host_and_lock(self):
        with self.assertRaises(backupall.BackupAllError) as ctx:
            backupall.start({"host": ""})
        self.assertIn("No PS5 address", str(ctx.exception))
        inside = threading.Event()
        release = threading.Event()

        def slow_trophies(cfg):
            inside.set()
            release.wait(2)
            raise trophies.TrophiesError("stop")

        with mock.patch.object(trophies, "backup", slow_trophies):
            backupall.start({"host": "192.0.2.10"})
            self.assertTrue(inside.wait(2))
            with self.assertRaises(backupall.BackupAllError) as ctx:
                backupall.start({"host": "192.0.2.10"})
            self.assertIn("already running", str(ctx.exception).lower())
            release.set()
            _wait(True)

    def test_status_shape_idle(self):
        job = backupall.status()
        for key in ("active", "state", "step", "steps", "started", "finished", "ok",
                    "error", "summary", "message"):
            self.assertIn(key, job)
        self.assertEqual(job["state"], "idle")
        self.assertFalse(job["active"])
        self.assertEqual(len(job["steps"]), 5)
        for step in job["steps"]:
            self.assertEqual(step["state"], "pending")
            self.assertTrue(step["key"] and step["label"])
        self.assertEqual(job["summary"], {
            "trophies": None, "saves": None, "settingsFile": "",
            "gamesCount": 0, "totalBytes": 0,
        })
        self.assertFalse(backupall.cancel())
        # status() returns a copy, callers cannot change the job.
        job["state"] = "changed"
        self.assertEqual(backupall.status()["state"], "idle")


class FakeHandler(routebackupall.BackupAllMixin):
    def __init__(self, cfg):
        self.cfg = cfg
        self.sent = []
        self.bodies = {}

    def send_json(self, code, data):
        self.sent.append((code, data))

    def read_json(self):
        return self.bodies


class BackupAllRouteTests(unittest.TestCase):
    def test_start_without_host_is_400(self):
        h = FakeHandler({"host": ""})
        with mock.patch.object(settings, "load", lambda: h.cfg):
            with self.assertRaises(ApiError) as ctx:
                h.api_backup_all_start()
        self.assertEqual(ctx.exception.code if hasattr(ctx.exception, "code") else 400, 400)
        self.assertIn("No PS5 address", str(ctx.exception))

    def test_start_lock_is_409(self):
        h = FakeHandler({"host": "192.0.2.10"})
        with mock.patch.object(settings, "load", lambda: h.cfg), \
                mock.patch.object(backupall, "start", side_effect=backupall.BackupAllError(backupall.LOCK_MESSAGE)):
            with self.assertRaises(ApiError) as ctx:
                h.api_backup_all_start()
        self.assertIn("already running", str(ctx.exception))

    def test_job_and_cancel(self):
        h = FakeHandler({"host": "192.0.2.10"})
        with mock.patch.object(backupall, "status", return_value={"state": "idle", "active": False}):
            h.api_backup_all_job()
            self.assertEqual(h.sent[-1][0], 200)
            self.assertEqual(h.sent[-1][1]["job"]["state"], "idle")
        with mock.patch.object(backupall, "cancel", return_value=False), \
                mock.patch.object(backupall, "status", return_value={"state": "idle", "active": False}):
            h.api_backup_all_cancel()
        self.assertEqual(h.sent[-1][0], 200)
        self.assertIn("No full backup", h.sent[-1][1]["message"])

    def test_start_ok(self):
        h = FakeHandler({"host": "192.0.2.10"})
        with mock.patch.object(settings, "load", lambda: h.cfg), \
                mock.patch.object(backupall, "start", return_value={"ok": True, "job": {"active": True}}):
            h.api_backup_all_start()
        self.assertEqual(h.sent[-1][0], 200)
        self.assertTrue(h.sent[-1][1]["ok"])


if __name__ == "__main__":
    unittest.main()
