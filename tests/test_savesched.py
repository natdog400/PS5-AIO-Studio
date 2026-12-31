"""Tests for scheduled save backups (no real PS5)."""
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from ps5link import savebulk, savesched, settings

CFG = {"host": "192.0.2.10"}
# The real function, before FakeBackupBase replaces it with a fake.
_real_backup_all = savesched._backup_all
OK_RESULT = {
    "state": "ok", "message": "Saved 2 save(s) (5 files, 1.0 KB) to this PC.",
    "error": "", "copied": 2, "files": 5, "bytes": 1024,
    "saves": 2, "skipped": 0, "failed": 0,
}


def wait_for(predicate, timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(settings, "SAVES_DIR", os.path.join(self.data, "saves"))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(settings, "load", lambda: dict(CFG))
        patcher.start()
        self.addCleanup(patcher.stop)
        savesched.reset()
        self.addCleanup(savesched.reset)

    def state_file(self):
        return os.path.join(self.data, "save-schedule.json")

    def read_json(self):
        with open(self.state_file(), "r", encoding="utf-8") as handle:
            return json.load(handle)


class FakeBackupBase(Base):
    """Replaces the backup run with a fake, so no FTP or PS5 is needed."""

    def setUp(self):
        super().setUp()
        self.runs = []
        self.result = dict(OK_RESULT)

        def fake_backup(cfg):
            self.runs.append(dict(cfg))
            result = self.result
            if callable(result):
                result = result(cfg)
            return dict(result)

        patcher = mock.patch.object(savesched, "_backup_all", side_effect=fake_backup)
        patcher.start()
        self.addCleanup(patcher.stop)


class StartAndStopTests(FakeBackupBase):
    def test_start_runs_the_first_backup_and_sets_next_run(self):
        before = time.time()
        result = savesched.start(6)
        self.assertTrue(result["ok"])
        job = result["job"]
        self.assertTrue(job["enabled"])
        self.assertEqual(job["everyHours"], 6)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        job = savesched.status()["job"]
        self.assertFalse(job["running"])
        self.assertEqual(self.runs, [dict(CFG)])
        self.assertEqual(job["copied"], 2)
        self.assertEqual(job["files"], 5)
        self.assertEqual(job["bytes"], 1024)
        self.assertEqual(job["saves"], 2)
        self.assertEqual(job["error"], "")
        self.assertGreater(job["lastRun"], before)
        self.assertIn("Saved 2 save(s)", job["message"])
        self.assertGreater(job["nextRun"], time.time() + 5 * 3600)
        self.assertTrue(job["nextRunText"])
        time.sleep(0.3)
        self.assertEqual(len(self.runs), 1)
        savesched.stop()

    def test_default_hours_is_24(self):
        result = savesched.start()
        self.assertEqual(result["job"]["everyHours"], 24)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        savesched.stop()

    def test_every_hours_validation(self):
        for bad in (0, -1, 169, 1000, "abc", True, False, float("nan"), float("inf")):
            with self.assertRaises(savesched.SaveSchedError) as ctx:
                savesched.start(bad)
            self.assertIn("1 to 168", str(ctx.exception))
        self.assertEqual(self.runs, [])
        self.assertFalse(savesched.status()["job"]["enabled"])
        self.assertEqual(savesched.start(1)["job"]["everyHours"], 1)
        self.assertTrue(wait_for(lambda: len(self.runs) >= 1))
        savesched.stop()
        self.assertEqual(savesched.start(168)["job"]["everyHours"], 168)
        self.assertTrue(wait_for(lambda: len(self.runs) >= 2))
        savesched.stop()

    def test_start_needs_a_ps5_address(self):
        with mock.patch.object(settings, "load", lambda: {"host": "  "}):
            with self.assertRaises(savesched.SaveSchedError) as ctx:
                savesched.start(12)
        self.assertIn("No PS5 address", str(ctx.exception))
        self.assertEqual(self.runs, [])
        self.assertFalse(savesched.status()["job"]["enabled"])

    def test_stop_turns_the_schedule_off(self):
        savesched.start(3)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        result = savesched.stop()
        job = result["job"]
        self.assertFalse(job["enabled"])
        self.assertEqual(job["nextRun"], 0)
        self.assertEqual(job["nextRunText"], "")
        self.assertEqual(job["lastResult"], "ok")
        self.assertEqual(job["copied"], 2)
        count = len(self.runs)
        time.sleep(0.3)
        self.assertEqual(len(self.runs), count)
        stored = self.read_json()
        self.assertFalse(stored["enabled"])
        self.assertEqual(stored["nextRun"], 0)

    def test_status_fields(self):
        job = savesched.status()["job"]
        for key in ("enabled", "everyHours", "running", "lastRun", "lastResult", "nextRun",
                    "error", "copied", "files", "bytes", "saves"):
            self.assertIn(key, job)
        self.assertFalse(job["enabled"])
        self.assertFalse(job["running"])
        self.assertEqual(job["everyHours"], 24)
        self.assertEqual(job["lastResult"], "")


class StateTests(FakeBackupBase):
    def test_state_is_saved_and_read_again(self):
        savesched.start(12)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        savesched.stop()
        stored = self.read_json()
        self.assertEqual(stored["everyHours"], 12)
        self.assertEqual(stored["copied"], 2)
        self.assertEqual(stored["files"], 5)
        self.assertEqual(stored["bytes"], 1024)
        self.assertEqual(stored["saves"], 2)
        self.assertEqual(stored["lastResult"], "ok")
        self.assertTrue(stored["lastRunText"])
        self.assertFalse(os.path.exists(self.state_file() + ".tmp"))

        # Simulate an app restart: memory is cleared, the file stays.
        savesched.reset()
        job = savesched.status()["job"]
        self.assertFalse(job["enabled"])
        self.assertEqual(job["everyHours"], 12)
        self.assertEqual(job["copied"], 2)
        self.assertEqual(job["files"], 5)
        self.assertEqual(job["bytes"], 1024)
        self.assertEqual(job["saves"], 2)
        self.assertEqual(job["lastResult"], "ok")
        time.sleep(0.2)
        self.assertEqual(len(self.runs), 1)

    def test_enabled_schedule_resumes_after_reload(self):
        savesched.start(2)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        # Keep it enabled, but store a future next run so the resume waits.
        stored = self.read_json()
        self.assertTrue(stored["enabled"])
        stored["nextRun"] = time.time() + 3600
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump(stored, handle)
        # Drop the live thread only, as if the app had closed.
        savesched._event.set()
        savesched._thread.join(timeout=2.0)
        savesched._thread = None
        savesched._event = None
        count = len(self.runs)
        job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        self.assertEqual(job["everyHours"], 2)
        self.assertIsNotNone(savesched._thread)
        self.assertTrue(savesched._thread.is_alive())
        time.sleep(0.3)
        self.assertEqual(len(self.runs), count)
        savesched.stop()

    def test_enabled_schedule_without_host_records_error(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 8, "nextRun": time.time() + 60}, handle)
        with mock.patch.object(settings, "load", lambda: {"host": ""}):
            job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        self.assertIn("No PS5 address", job["error"])
        self.assertIsNone(savesched._event)
        self.assertEqual(self.runs, [])

    def test_bad_state_file_uses_defaults(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        job = savesched.status()["job"]
        self.assertFalse(job["enabled"])
        self.assertEqual(job["everyHours"], 24)
        self.assertEqual(job["lastRun"], 0)

    def test_bad_every_hours_in_file_is_ignored(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": False, "everyHours": 999}, handle)
        self.assertEqual(savesched.status()["job"]["everyHours"], 24)

    def test_state_float_next_run_is_read(self):
        due = time.time() + 600.5
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 5, "nextRun": due, "lastRun": 1234.5}, handle)
        job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        self.assertEqual(job["everyHours"], 5)
        self.assertAlmostEqual(job["lastRun"], 1234.5, places=1)
        self.assertGreater(job["nextRun"], time.time() + 500)
        savesched.stop()

    def test_state_write_error_is_ignored(self):
        savesched.status()
        with savesched._lock:
            savesched._state["everyHours"] = 5
            with mock.patch.object(savesched.os, "replace", side_effect=OSError("no write")):
                savesched._save_state_locked()
        self.assertEqual(savesched.status()["job"]["everyHours"], 5)


class ConcurrencyTests(FakeBackupBase):
    def test_one_backup_at_a_time_when_the_schedule_is_replaced(self):
        release = threading.Event()
        entered = threading.Event()

        def slow(_cfg):
            entered.set()
            release.wait(4.0)
            return dict(OK_RESULT)

        self.addCleanup(release.set)
        self.result = slow
        savesched.start(4)
        self.assertTrue(entered.wait(2.0))
        self.assertTrue(savesched.status()["job"]["running"])
        # Replace the schedule while the first run is still busy.
        savesched.start(6)
        time.sleep(0.3)
        self.assertEqual(len(self.runs), 1)
        release.set()
        self.assertTrue(wait_for(lambda: not savesched.status()["job"]["running"]))
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        self.assertEqual(len(self.runs), 1)
        job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        self.assertEqual(job["everyHours"], 6)
        # The replaced schedule found the first backup busy, so it retries soon.
        self.assertGreater(job["nextRun"], time.time())
        self.assertLess(job["nextRun"], time.time() + savesched.BUSY_RETRY + 5)
        savesched.stop()

    def test_skips_a_tick_while_savebulk_is_busy(self):
        busy = {"active": True, "state": "running"}
        with mock.patch.object(savebulk, "job_status", side_effect=lambda: dict(busy)):
            savesched.start(1)
            self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "skipped"))
        job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        self.assertEqual(job["error"], "")
        self.assertEqual(job["copied"], 0)
        self.assertIn("another save backup", job["message"])
        self.assertGreater(job["nextRun"], time.time() + 3000)
        self.assertEqual(self.runs, [])
        savesched.stop()


class ErrorTests(FakeBackupBase):
    def test_error_is_recorded_and_the_schedule_stays_alive(self):
        calls = {"n": 0}

        def flaky(_cfg):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("FTP login failed")
            return dict(OK_RESULT)

        self.result = flaky
        savesched.start(1)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "error"))
        job = savesched.status()["job"]
        self.assertEqual(job["error"], "FTP login failed")
        self.assertTrue(job["enabled"])
        self.assertFalse(job["running"])
        self.assertGreater(job["nextRun"], time.time())
        self.assertTrue(savesched._thread.is_alive())

        # Make the next tick due now; the schedule must try again and recover.
        with savesched._lock:
            savesched._state["nextRun"] = 0
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        job = savesched.status()["job"]
        self.assertEqual(job["error"], "")
        self.assertEqual(job["copied"], 2)
        self.assertEqual(calls["n"], 2)
        self.assertTrue(job["enabled"])
        savesched.stop()

    def test_backup_error_result_is_recorded(self):
        self.result = {"state": "error", "error": "The PS5 did not answer.", "message": "The PS5 did not answer.",
                       "copied": 0, "files": 0, "bytes": 0, "saves": 0}
        savesched.start(5)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "error"))
        job = savesched.status()["job"]
        self.assertEqual(job["error"], "The PS5 did not answer.")
        self.assertEqual(job["copied"], 0)
        self.assertTrue(job["enabled"])
        savesched.stop()


class BackupAllTests(FakeBackupBase):
    def test_backup_all_skips_while_savebulk_is_busy(self):
        with mock.patch.object(savebulk, "job_status", return_value={"active": True, "state": "running"}), \
                mock.patch.object(savebulk, "start") as start:
            result = _real_backup_all(dict(CFG))
        self.assertEqual(result["state"], "skipped")
        self.assertIn("another save backup", result["message"])
        start.assert_not_called()

    def test_backup_all_runs_savebulk_with_refresh_and_maps_fields(self):
        events = []
        statuses = [
            {"active": False, "state": "idle"},
            {"active": True, "state": "running"},
            {"active": False, "state": "done", "done": 3, "total": 4, "skipped": 0, "failed": [],
             "filesDone": 9, "bytesDone": 2048, "message": "Saved 3 save(s) (9 files, 2.0 KB) to this PC.",
             "error": ""},
        ]

        def fake_start(cfg, refresh=False, ids=None):
            events.append((dict(cfg), refresh, ids))
            return {"ok": True, "job": {"active": True}}

        with mock.patch.object(savebulk, "job_status", side_effect=lambda: dict(statuses.pop(0))), \
                mock.patch.object(savebulk, "start", side_effect=fake_start):
            result = _real_backup_all(dict(CFG))
        self.assertEqual(events, [(dict(CFG), True, None)])
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["copied"], 3)
        self.assertEqual(result["saves"], 4)
        self.assertEqual(result["files"], 9)
        self.assertEqual(result["bytes"], 2048)
        self.assertEqual(result["error"], "")
        self.assertIn("Saved 3 save(s)", result["message"])

    def test_backup_all_maps_a_failed_savebulk_job(self):
        statuses = [
            {"active": False, "state": "idle"},
            {"active": False, "state": "error", "done": 0, "total": 0, "skipped": 0, "failed": [],
             "filesDone": 0, "bytesDone": 0, "message": "Login refused", "error": "Login refused"},
        ]
        with mock.patch.object(savebulk, "job_status", side_effect=lambda: dict(statuses.pop(0))), \
                mock.patch.object(savebulk, "start", return_value={"ok": True}):
            result = _real_backup_all(dict(CFG))
        self.assertEqual(result["state"], "error")
        self.assertEqual(result["error"], "Login refused")
        self.assertEqual(result["copied"], 0)


class AlertTests(FakeBackupBase):
    def test_failed_run_adds_a_failed_alert(self):
        self.result = {"state": "error", "error": "FTP login failed", "message": "FTP login failed"}
        savesched.start(5)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "error"))
        job = savesched.status()["job"]
        alerts = job["alerts"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "failed")
        self.assertIn("FTP login failed", alerts[0]["message"])
        self.assertTrue(alerts[0]["time"])
        self.assertEqual(self.read_json()["alerts"], alerts)
        savesched.stop()

    def test_success_after_failure_adds_a_recovered_alert(self):
        calls = {"n": 0}

        def flaky(_cfg):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"state": "error", "error": "The PS5 did not answer.", "message": "The PS5 did not answer."}
            return dict(OK_RESULT)

        self.result = flaky
        savesched.start(1)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "error"))
        with savesched._lock:
            savesched._state["nextRun"] = 0
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        alerts = savesched.status()["job"]["alerts"]
        self.assertEqual([a["kind"] for a in alerts], ["failed", "recovered"])
        self.assertIn("works again", alerts[-1]["message"])
        self.assertEqual(self.read_json()["alerts"], alerts)
        savesched.stop()

    def test_missed_run_is_detected_on_resume(self):
        due = time.time() - 3 * 3600
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 2, "nextRun": due}, handle)
        job = savesched.status()["job"]
        self.assertTrue(job["enabled"])
        alerts = job["alerts"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "missed")
        self.assertIn("Missed", alerts[0]["message"])
        self.assertIn("did not run while the app was closed", alerts[0]["message"])
        self.assertEqual(self.read_json()["alerts"], alerts)
        # The overdue run starts at once and succeeds; missed is not 'recovered' by itself.
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        self.assertEqual([a["kind"] for a in savesched.status()["job"]["alerts"]], ["missed"])
        savesched.stop()

    def test_missed_then_failed_adds_a_failed_alert(self):
        self.result = {"state": "error", "error": "The PS5 is off.", "message": "The PS5 is off."}
        due = time.time() - 5 * 3600
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 2, "nextRun": due}, handle)
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "error"))
        kinds = [a["kind"] for a in savesched.status()["job"]["alerts"]]
        self.assertEqual(kinds, ["missed", "failed"])
        savesched.stop()

    def test_resume_within_one_interval_is_not_missed(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 2, "nextRun": time.time() - 60}, handle)
        job = savesched.status()["job"]
        self.assertEqual(job["alerts"], [])
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        self.assertEqual(savesched.status()["job"]["alerts"], [])
        savesched.stop()

    def test_future_next_run_is_not_missed(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 2, "nextRun": time.time() + 3600}, handle)
        job = savesched.status()["job"]
        self.assertEqual(job["alerts"], [])
        savesched.stop()

    def test_old_state_file_without_alerts_loads(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": False, "everyHours": 6, "lastResult": "ok", "files": 3}, handle)
        job = savesched.status()["job"]
        self.assertEqual(job["alerts"], [])
        self.assertEqual(job["everyHours"], 6)
        self.assertEqual(job["files"], 3)

    def test_bad_alerts_in_state_file_are_ignored(self):
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": False, "alerts": [
                "text", {"kind": "other", "message": "x"}, {"kind": "failed"},
                {"kind": "missed", "time": "2026-12-30 10:00:00", "message": "late"},
            ]}, handle)
        alerts = savesched.status()["job"]["alerts"]
        self.assertEqual(len(alerts), 2)
        self.assertEqual(alerts[0], {"time": "", "kind": "failed", "message": ""})
        self.assertEqual(alerts[1]["kind"], "missed")

    def test_alerts_are_capped_at_twenty(self):
        for index in range(25):
            savesched._record_result({"state": "error", "error": "fail %d" % index, "message": "fail %d" % index})
        alerts = savesched.status()["job"]["alerts"]
        self.assertEqual(len(alerts), savesched.ALERTS_MAX)
        self.assertEqual(len(alerts), 20)
        self.assertEqual(alerts[0]["message"], "fail 5")
        self.assertEqual(alerts[-1]["message"], "fail 24")
        self.assertEqual(len(self.read_json()["alerts"]), 20)

    def test_skipped_run_adds_no_alert(self):
        savesched._record_result({"state": "skipped", "message": "Skipped: busy."})
        self.assertEqual(savesched.status()["job"]["alerts"], [])

    def test_missed_alert_is_not_added_twice_on_repeated_status_calls(self):
        due = time.time() - 4 * 3600
        with open(self.state_file(), "w", encoding="utf-8") as handle:
            json.dump({"enabled": True, "everyHours": 2, "nextRun": due}, handle)
        savesched.status()
        savesched.status()
        self.assertTrue(wait_for(lambda: savesched.status()["job"]["lastResult"] == "ok"))
        kinds = [a["kind"] for a in savesched.status()["job"]["alerts"]]
        self.assertEqual(kinds, ["missed"])
        savesched.stop()


if __name__ == "__main__":
    unittest.main()
