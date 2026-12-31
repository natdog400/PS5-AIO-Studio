"""Tests for the manual shsrv restart, status restart fields and stall alert log (no real PS5)."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from ps5link import settings, shell, shellwatch

CFG = {"host": "192.0.2.10", "sh_port": 2323, "klog_port": 3232}


def rows(*items):
    out = []
    for pid, state, cmd in items:
        out.append({"pid": pid, "state": state, "cmd": cmd, "mem_mb": 0.1, "size_mb": 0.1,
                    "app_id": "0", "title_id": ""})
    return out


class WatchV119Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        shellwatch.reset()
        self.addCleanup(shellwatch.reset)
        self.shell_error = None
        self.rows = rows((10, "S", "shsrv.elf"), (11, "Z", "sh"))

        def fake_processes(cfg):
            if self.shell_error:
                raise shell.ShellError(self.shell_error)
            return [dict(r) for r in self.rows]

        patcher = mock.patch.object(shellwatch.shell, "list_processes", side_effect=fake_processes)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.sent = []
        self.send_error = None

        def fake_send(cfg, data):
            self.sent.append((dict(cfg), data))
            if self.send_error:
                raise Exception(self.send_error)

        patcher = mock.patch.object(shellwatch.payloads, "send", side_effect=fake_send)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.klog_state = {"last": 0, "lines": []}
        patcher = mock.patch.object(shellwatch.klog.reader, "ensure", lambda cfg: {})
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(shellwatch.klog.reader, "status", lambda since=0: dict(self.klog_state))
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_shsrv(self, name="shsrv-ps5.elf", data=b"ELF-srv"):
        folder = os.path.join(self.data, "payloads")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def log_records(self, name):
        path = os.path.join(self.data, "logs", name)
        with open(path, "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def wait_for(self, check, timeout=3.0, why="the condition"):
        end = time.time() + timeout
        while time.time() < end:
            if check():
                return
            time.sleep(0.01)
        self.fail("The shell watch did not reach %s in time." % why)


class RestartNowTests(WatchV119Base):
    def test_needs_confirm_and_a_host(self):
        with self.assertRaises(shellwatch.ShellwatchError):
            shellwatch.restart_now({"host": ""}, True)
        with self.assertRaises(shellwatch.ShellwatchError):
            shellwatch.restart_now(CFG, False)
        with self.assertRaises(shellwatch.ShellwatchError):
            shellwatch.restart_now(CFG)
        self.assertEqual(self.sent, [])

    def test_no_payload_sends_nothing_and_does_not_use_cooldown(self):
        res = shellwatch.restart_now(CFG, True)
        self.assertFalse(res["attempted"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["file"], "")
        self.assertIn("No shsrv payload", res["message"])
        self.assertEqual(self.sent, [])
        self.assertEqual(shellwatch._restart_state["lastAttempt"], 0.0)

    def test_send_ok_records_a_manual_restart_in_a_new_log(self):
        self.make_shsrv("SHsrv-PS5.elf", b"ELF-manual")
        res = shellwatch.restart_now(CFG, True)
        self.assertTrue(res["attempted"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["file"], "SHsrv-PS5.elf")
        self.assertIn("Sent SHsrv-PS5.elf", res["message"])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][1], b"ELF-manual")
        self.assertTrue(res["logFile"].startswith(shellwatch.LOG_PREFIX))
        recs = self.log_records(res["logFile"])
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["kind"], "restart")
        self.assertTrue(recs[0]["manual"])
        self.assertTrue(recs[0]["ok"])
        job = shellwatch.status()["job"]
        self.assertEqual(job["restarts"], 1)
        self.assertTrue(job["lastRestart"]["manual"])

    def test_cooldown_blocks_a_second_manual_restart(self):
        self.make_shsrv()
        with mock.patch.object(shellwatch, "RESTART_COOLDOWN", 600):
            first = shellwatch.restart_now(CFG, True)
            second = shellwatch.restart_now(CFG, True)
        self.assertTrue(first["attempted"])
        self.assertTrue(first["ok"])
        self.assertFalse(second["attempted"])
        self.assertFalse(second["ok"])
        self.assertIn("less than 600 s ago", second["message"])
        self.assertIn("Nothing was sent", second["message"])
        self.assertEqual(second["logFile"], "")
        self.assertEqual(len(self.sent), 1)

    def test_manual_send_error_is_reported(self):
        self.make_shsrv()
        self.send_error = "Cannot send the payload."
        with mock.patch.object(shellwatch, "RESTART_COOLDOWN", 600):
            res = shellwatch.restart_now(CFG, True)
        self.assertTrue(res["attempted"])
        self.assertFalse(res["ok"])
        self.assertIn("Could not send shsrv-ps5.elf", res["message"])

    def test_manual_restart_while_watch_runs_goes_into_the_watch_log(self):
        self.make_shsrv()
        started = shellwatch.start(CFG, 300)
        self.wait_for(lambda: (shellwatch.status()["job"].get("samples") or 0) >= 1, why="a sample")
        res = shellwatch.restart_now(CFG, True)
        shellwatch.stop()
        self.assertEqual(res["logFile"], started["job"]["file"])
        kinds = [r["kind"] for r in self.log_records(res["logFile"])]
        self.assertIn("restart", kinds)


class StatusRestartFieldsTests(WatchV119Base):
    def test_status_shows_the_local_payload(self):
        s = shellwatch.status()
        self.assertFalse(s["canRestart"])
        self.assertEqual(s["restartFile"], "")
        self.make_shsrv("shsrv-v0.20.elf")
        s = shellwatch.status()
        self.assertTrue(s["canRestart"])
        self.assertEqual(s["restartFile"], "shsrv-v0.20.elf")


class StallAlertTests(WatchV119Base):
    def test_failed_sample_keeps_klog_hits_and_the_watch_continues(self):
        shellwatch._last_klog["seq"] = 0
        self.klog_state = {"last": 1, "lines": [
            {"n": 1, "t": "12:00:00", "text": "kern.ipc.maxpipekva exceeded"},
        ]}
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        started = shellwatch.start(dict(CFG, shellwatch_auto_restart=False), 15)
        self.wait_for(lambda: (shellwatch.status()["job"].get("alertCount") or 0) >= 1, why="the stall alert")
        job = shellwatch.status()["job"]
        self.assertTrue(job["active"])
        alert = job["lastAlert"]
        self.assertEqual(alert["kind"], "alert")
        self.assertIn("maxpipekva", alert["klog"][0])
        self.assertIsNone(alert["restart"])
        self.assertIsNotNone(shellwatch._thread)
        self.assertTrue(shellwatch._thread.is_alive())
        self.shell_error = None
        out = shellwatch.stop()
        self.assertEqual(out["job"]["errors"], 1)
        self.assertFalse(out["job"]["last"]["ok"])
        recs = self.log_records(started["job"]["file"])
        kinds = [r["kind"] for r in recs]
        self.assertEqual(kinds[:2], ["sample", "alert"])
        self.assertEqual(kinds.count("sample"), 1)


if __name__ == "__main__":
    unittest.main()
