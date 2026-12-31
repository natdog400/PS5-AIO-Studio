"""Tests for the shell server watch and the leak test (no real PS5)."""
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


class FakeSock:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        shellwatch.reset()
        self.addCleanup(shellwatch.reset)
        self.rows = rows((10, "S", "shsrv.elf"), (11, "Z", "sh"), (12, "Z", "sh"), (13, "R", "/data/ps5-exporter.elf"))
        self.shell_error = None
        self.calls = 0

        def fake_processes(cfg):
            self.calls += 1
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

    def log_path(self, name):
        return os.path.join(self.data, "logs", name)

    def lines(self, name):
        with open(self.log_path(name), "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def wait_samples(self, count=1, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            if (shellwatch.status()["job"].get("samples") or 0) >= count:
                return
            time.sleep(0.01)
        self.fail("The shell watch did not take a sample in time.")

    def wait_for(self, check, timeout=3.0, why="the condition"):
        end = time.time() + timeout
        while time.time() < end:
            if check():
                return
            time.sleep(0.01)
        self.fail("The shell watch did not reach %s in time." % why)

    def make_shsrv(self, name="shsrv-ps5.elf", data=b"ELF-srv"):
        folder = os.path.join(self.data, "payloads")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        return path


class StartStopTests(Base):
    def test_start_and_leak_test_need_a_host(self):
        with self.assertRaises(shellwatch.ShellwatchError):
            shellwatch.start({"host": ""})
        with self.assertRaises(shellwatch.ShellwatchError):
            shellwatch.leak_test({"host": ""})

    def test_start_takes_samples_writes_the_log_and_stops(self):
        res = shellwatch.start(CFG, 15)
        self.assertTrue(res["job"]["active"])
        name = res["job"]["file"]
        self.assertTrue(name.startswith(shellwatch.LOG_PREFIX))
        self.assertTrue(name.endswith(".jsonl"))
        self.wait_samples(1)
        out = shellwatch.stop()
        self.assertFalse(out["job"]["active"])
        self.assertIn("stopped", out["job"]["message"])
        records = self.lines(name)
        self.assertGreaterEqual(len(records), 1)
        first = records[0]
        self.assertEqual(first["kind"], "sample")
        self.assertTrue(first["ok"])
        self.assertEqual(first["processes"], 4)
        self.assertEqual(first["shCount"], 2)
        self.assertEqual(first["sh"], ["11:Z", "12:Z"])
        self.assertEqual(first["shsrvCount"], 1)
        self.assertIn("shCount", shellwatch.status()["records"][0])

    def test_interval_is_clamped_and_second_start_keeps_one_thread(self):
        res = shellwatch.start(CFG, 1)
        self.assertEqual(res["job"]["interval"], shellwatch.MIN_INTERVAL)
        again = shellwatch.start(CFG, 300)
        self.assertEqual(again["job"]["file"], res["job"]["file"])
        self.assertEqual(again["job"]["interval"], shellwatch.MIN_INTERVAL)
        shellwatch.stop()
        res = shellwatch.start(CFG, 99999)
        self.assertEqual(res["job"]["interval"], shellwatch.MAX_INTERVAL)
        shellwatch.stop()

    def test_a_failed_shell_call_is_logged_with_the_error(self):
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        res = shellwatch.start(CFG, 15)
        self.wait_samples(1)
        out = shellwatch.stop()
        self.assertEqual(out["job"]["errors"], 1)
        self.assertIn("did not answer", out["job"]["error"])
        rec = self.lines(res["job"]["file"])[0]
        self.assertFalse(rec["ok"])
        self.assertIn("did not answer", rec["error"])
        self.assertEqual(rec["shCount"], 0)


class SampleTests(Base):
    def test_sample_logs_only_new_kernel_lines_about_the_cause(self):
        shellwatch._last_klog["seq"] = 4
        self.klog_state = {"last": 9, "lines": [
            {"n": 5, "t": "12:00:00", "text": "normal line"},
            {"n": 6, "t": "12:00:01", "text": "kern.ipc.maxpipekva exceeded; see tuning(7)"},
            {"n": 7, "t": "12:00:02", "text": "[sh] TELNET_EV_DATA: Cannot allocate memory"},
            {"n": 8, "t": "12:00:03", "text": "<118>[shsrv.elf] serve_sh: calling elfldr_spawn"},
            {"n": 9, "t": "12:00:04", "text": "<118>[shsrv.elf] serve_sh: elfldr_spawn failed: no memory"},
        ]}
        rec = shellwatch.sample(CFG)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["klog"], [
            "[12:00:01] kern.ipc.maxpipekva exceeded; see tuning(7)",
            "[12:00:02] [sh] TELNET_EV_DATA: Cannot allocate memory",
            "[12:00:04] <118>[shsrv.elf] serve_sh: elfldr_spawn failed: no memory",
        ])
        self.assertEqual(shellwatch._last_klog["seq"], 9)
        self.klog_state = {"last": 9, "lines": []}
        rec2 = shellwatch.sample(CFG)
        self.assertEqual(rec2["klog"], [])

    def test_klog_hits_collected_between_samples_go_into_the_next_record(self):
        shellwatch._last_klog["seq"] = 0
        self.klog_state = {"last": 1, "lines": [
            {"n": 1, "t": "12:00:00", "text": "kern.ipc.maxpipekva exceeded"},
        ]}
        shellwatch._collect_klog()
        self.klog_state = {"last": 2, "lines": [
            {"n": 2, "t": "12:00:05", "text": "[sh] TELNET_EV_DATA: Cannot allocate memory"},
        ]}
        rec = shellwatch.sample(CFG)
        self.assertEqual(rec["klog"], [
            "[12:00:00] kern.ipc.maxpipekva exceeded",
            "[12:00:05] [sh] TELNET_EV_DATA: Cannot allocate memory",
        ])
        self.klog_state = {"last": 2, "lines": []}
        self.assertEqual(shellwatch.sample(CFG)["klog"], [])


class LeakTestTests(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(shellwatch.time, "sleep", lambda s: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_leak_test_reports_new_sh_processes(self):
        self.rows = rows((11, "Z", "sh"))
        after = rows((11, "Z", "sh"), (21, "Z", "sh"), (22, "Z", "sh"))
        self.rows = after
        # First call sees one sh (baseline), second call sees three.
        self.side_effect_rows = [rows((11, "Z", "sh")), after]
        connections = []

        def fake_processes(cfg):
            self.calls += 1
            return [dict(r) for r in self.side_effect_rows.pop(0)]

        with mock.patch.object(shellwatch.shell, "list_processes", side_effect=fake_processes), \
                mock.patch.object(shellwatch.socket, "create_connection", side_effect=lambda addr, timeout=None: connections.append(addr) or FakeSock()) as conn:
            res = shellwatch.leak_test(CFG, 3)
        self.assertTrue(res["ok"])
        self.assertEqual(res["connects"], 3)
        self.assertEqual(len(connections), 3)
        self.assertEqual(connections[0], ("192.0.2.10", 2323))
        self.assertEqual(res["beforeSh"], 1)
        self.assertEqual(res["afterSh"], 3)
        self.assertEqual(res["delta"], 2)
        self.assertIn("2 new sh process", res["message"])
        self.assertTrue(res["file"].startswith(shellwatch.LOG_PREFIX + "leak-"))
        stored = self.lines(res["file"])
        self.assertEqual(stored[0]["kind"], "leak")
        self.assertEqual(stored[0]["delta"], 2)
        self.assertEqual(shellwatch.status()["job"]["file"], res["file"])

    def test_leak_test_when_the_shell_stops_answering(self):
        self.side_effect_rows = [rows((11, "Z", "sh")), shell.ShellError("The shell server at 192.0.2.10:2323 did not answer in time.")]

        def fake_processes(cfg):
            self.calls += 1
            item = self.side_effect_rows.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with mock.patch.object(shellwatch.shell, "list_processes", side_effect=fake_processes), \
                mock.patch.object(shellwatch.socket, "create_connection", return_value=FakeSock()):
            res = shellwatch.leak_test(CFG, 2)
        self.assertFalse(res["ok"])
        self.assertIsNone(res["afterSh"])
        self.assertIsNone(res["delta"])
        self.assertIn("did not answer", res["error"])
        self.assertIn("That is the stall", res["message"])

    def test_leak_test_makes_no_connect_when_the_baseline_fails(self):
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        with mock.patch.object(shellwatch.socket, "create_connection") as conn:
            res = shellwatch.leak_test(CFG, 5)
        self.assertFalse(res["ok"])
        self.assertEqual(res["connects"], 0)
        conn.assert_not_called()
        self.assertIsNone(res["beforeSh"])
        self.assertIn("did not answer", res["message"] or res["error"])

    def test_leak_test_count_is_clamped(self):
        self.side_effect_rows = [rows((11, "Z", "sh")), rows((11, "Z", "sh"))]
        with mock.patch.object(shellwatch.shell, "list_processes", side_effect=lambda cfg: self.side_effect_rows.pop(0)), \
                mock.patch.object(shellwatch.socket, "create_connection", return_value=FakeSock()) as conn:
            res = shellwatch.leak_test(CFG, 100)
        self.assertEqual(res["connects"], 30)
        self.assertEqual(conn.call_count, 30)
        self.assertIn("No new sh process", res["message"])

    def test_leak_test_record_goes_into_the_running_watch_log(self):
        with mock.patch.object(shellwatch.shell, "list_processes", return_value=rows((11, "Z", "sh"))), \
                mock.patch.object(shellwatch.socket, "create_connection", return_value=FakeSock()):
            started = shellwatch.start(CFG, 300)
            self.wait_samples(1)
            res = shellwatch.leak_test(CFG, 2)
            shellwatch.stop()
        self.assertEqual(res["file"], started["job"]["file"])
        kinds = [r["kind"] for r in self.lines(started["job"]["file"])]
        self.assertIn("leak", kinds)
        self.assertIn("leak", [r.get("kind") for r in shellwatch.status()["records"]])


def rec(kind="sample", ok=True, sh_count=1, shsrv_count=1, klog=None, **more):
    out = {
        "kind": kind, "time": more.pop("time", "2026-12-29 21:00:00"), "ok": ok, "ms": 200,
        "error": more.pop("error", ""), "processes": more.pop("processes", 94),
        "shCount": sh_count, "sh": more.pop("sh", ["%d:SLEEP" % (100 + sh_count)]),
        "shsrvCount": shsrv_count, "klog": list(klog or []),
    }
    out.update(more)
    return out


class SummaryTests(Base):
    def test_summarize_empty_records(self):
        s = shellwatch.summarize([])
        self.assertEqual(s["samples"], 0)
        self.assertEqual(s["ok"], 0)
        self.assertEqual(s["errors"], 0)
        self.assertEqual(s["leaks"], 0)
        self.assertEqual(s["firstTime"], "")
        self.assertEqual(s["lastTime"], "")
        self.assertIsNone(s["firstFailure"])
        self.assertEqual(s["shCount"], {"first": None, "last": None, "max": None})
        self.assertFalse(s["shGrew"])
        self.assertFalse(s["shsrvChanged"])
        self.assertEqual(s["klogHits"], 0)
        self.assertEqual(s["klogKeywords"], [])
        self.assertIn("No samples yet", s["verdict"])
        self.assertEqual(s["alerts"], 0)
        self.assertEqual(s["restarts"], 0)
        self.assertEqual(set(s), {
            "samples", "ok", "errors", "leaks", "alerts", "restarts", "firstTime", "lastTime", "firstFailure",
            "shCount", "shGrew", "shsrvChanged", "klogHits", "klogKeywords", "verdict",
        })

    def test_summarize_all_ok(self):
        records = [
            rec(time="2026-12-29 21:00:00", sh_count=1),
            rec(time="2026-12-29 21:01:00", sh_count=1),
            rec(time="2026-12-29 21:02:00", sh_count=1),
        ]
        s = shellwatch.summarize(records)
        self.assertEqual((s["samples"], s["ok"], s["errors"]), (3, 3, 0))
        self.assertEqual(s["firstTime"], "2026-12-29 21:00:00")
        self.assertEqual(s["lastTime"], "2026-12-29 21:02:00")
        self.assertIsNone(s["firstFailure"])
        self.assertEqual(s["shCount"]["max"], 1)
        self.assertFalse(s["shGrew"])
        self.assertFalse(s["shsrvChanged"])
        self.assertIn("All 3 sample(s) answered.", s["verdict"])
        self.assertIn("stayed at 1", s["verdict"])

    def test_summarize_one_failure_after_many_ok_samples(self):
        records = [rec(time="2026-12-29 21:0%d:00" % i, sh_count=1) for i in range(5)]
        records.append(rec(
            time="2026-12-29 21:05:00", ok=False, sh_count=2, shsrv_count=1,
            error="The shell server at 192.0.2.10:2323 did not answer in time.",
            sh=["101:SLEEP", "133:SLEEP"],
            klog=["[12:05:01] kern.ipc.maxpipekva exceeded; see tuning(7)"],
        ))
        s = shellwatch.summarize(records)
        self.assertEqual((s["samples"], s["ok"], s["errors"]), (6, 5, 1))
        f = s["firstFailure"]
        self.assertEqual(f["time"], "2026-12-29 21:05:00")
        self.assertIn("did not answer", f["error"])
        self.assertEqual(f["shCount"], 2)
        self.assertEqual(f["processes"], 94)
        self.assertEqual(f["sh"], ["101:SLEEP", "133:SLEEP"])
        self.assertEqual(f["klog"], ["[12:05:01] kern.ipc.maxpipekva exceeded; see tuning(7)"])
        self.assertEqual(s["shCount"], {"first": 1, "last": 2, "max": 2})
        self.assertTrue(s["shGrew"])
        self.assertIn("1 of 6 sample(s) failed", s["verdict"])
        self.assertIn("2026-12-29 21:05:00", s["verdict"])
        self.assertIn("grew from 1 to 2 (max 2)", s["verdict"])
        self.assertIn("1 kernel log hit(s)", s["verdict"])
        self.assertIn("still failing at the last sample", s["verdict"])

    def test_summarize_recovery_after_a_failure(self):
        records = [rec(time="21:00:00"), rec(time="21:01:00", ok=False, error="timeout"), rec(time="21:02:00")]
        s = shellwatch.summarize(records)
        self.assertEqual(s["errors"], 1)
        self.assertIn("answered again at the last sample", s["verdict"])

    def test_summarize_growing_sh_count(self):
        records = [rec(sh_count=n) for n in (1, 2, 3, 3)]
        s = shellwatch.summarize(records)
        self.assertTrue(s["shGrew"])
        self.assertEqual(s["shCount"], {"first": 1, "last": 3, "max": 3})
        self.assertIn("grew from 1 to 3 (max 3)", s["verdict"])

    def test_summarize_sh_count_that_drops_or_returns(self):
        records = [rec(sh_count=n) for n in (3, 1)]
        s = shellwatch.summarize(records)
        self.assertFalse(s["shGrew"])
        self.assertEqual(s["shCount"]["max"], 3)
        self.assertIn("went from 3 to 1", s["verdict"])
        records = [rec(sh_count=n) for n in (1, 4, 1)]
        s = shellwatch.summarize(records)
        self.assertFalse(s["shGrew"])
        self.assertEqual(s["shCount"]["max"], 4)

    def test_summarize_shsrv_count_change_and_klog_hits(self):
        records = [
            rec(shsrv_count=1, klog=[
                "[12:00:01] kern.ipc.maxpipekva exceeded; see tuning(7)",
                "[12:00:02] [sh] TELNET_EV_DATA: Cannot allocate memory",
            ]),
            rec(shsrv_count=0, klog=[
                "[12:00:01] kern.ipc.maxpipekva exceeded; see tuning(7)",
                "[12:00:05] <118>[shsrv.elf] serve_sh: elfldr_spawn failed: no memory",
            ]),
        ]
        s = shellwatch.summarize(records)
        self.assertTrue(s["shsrvChanged"])
        self.assertEqual(s["klogHits"], 4)
        self.assertEqual(s["klogKeywords"], [
            "maxpipekva", "cannot allocate memory", "telnet_ev_data", "failed",
        ])
        self.assertIn("The shsrv count changed.", s["verdict"])
        self.assertIn("4 kernel log hit(s)", s["verdict"])

    def test_summarize_ignores_leak_records(self):
        records = [
            rec(time="21:00:00", sh_count=1),
            {"kind": "leak", "time": "21:00:30", "ok": True, "connects": 10, "beforeSh": 1,
             "afterSh": 1, "delta": 0, "klog": []},
            rec(time="21:01:00", sh_count=1),
        ]
        s = shellwatch.summarize(records)
        self.assertEqual((s["samples"], s["ok"], s["errors"], s["leaks"]), (2, 2, 0, 1))
        self.assertEqual(s["firstTime"], "21:00:00")
        self.assertEqual(s["lastTime"], "21:01:00")
        self.assertIn("All 2 sample(s) answered.", s["verdict"])
        only_leak = shellwatch.summarize([{"kind": "leak", "ok": True}])
        self.assertEqual((only_leak["samples"], only_leak["leaks"]), (0, 1))
        self.assertIn("No samples yet", only_leak["verdict"])

    def test_status_includes_summary_and_keeps_other_keys(self):
        s = shellwatch.status()
        self.assertEqual(set(s.keys()) - {"ok", "job", "records", "summary", "limits", "canRestart", "restartFile"}, set())
        self.assertFalse(s["canRestart"])
        self.assertEqual(s["restartFile"], "")
        self.assertIn("summary", s)
        self.assertEqual(s["summary"]["samples"], 0)
        self.assertEqual(s["summary"]["verdict"], shellwatch.summarize([])["verdict"])


class AlertRestartTests(Base):
    def test_failed_sample_records_alert_without_auto_restart(self):
        self.make_shsrv()
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        cfg = dict(CFG, shellwatch_auto_restart=False)
        res = shellwatch.start(cfg, 15)
        self.wait_for(lambda: (shellwatch.status()["job"].get("alertCount") or 0) >= 1, why="the stall alert")
        out = shellwatch.stop()
        job = out["job"]
        self.assertFalse(job["autoRestart"])
        self.assertEqual(job["alertCount"], 1)
        self.assertIn("did not answer", job["lastAlert"]["error"])
        self.assertEqual(job["lastAlert"]["kind"], "alert")
        self.assertIsNone(job["lastAlert"]["restart"])
        self.assertEqual(job["restarts"], 0)
        self.assertIsNone(job["lastRestart"])
        self.assertEqual(self.sent, [])
        kinds = [r["kind"] for r in self.lines(res["job"]["file"])]
        self.assertEqual(kinds[:2], ["sample", "alert"])
        self.assertNotIn("restart", kinds)
        s = shellwatch.status()["summary"]
        self.assertEqual((s["alerts"], s["restarts"], s["samples"], s["errors"]), (1, 0, 1, 1))
        self.assertIn("1 stall alert(s) and 0 shsrv restart(s)", s["verdict"])

    def test_auto_restart_sends_once_and_sets_last_restart(self):
        self.make_shsrv("SHsrv-PS5.ELF", b"ELF-restart")
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        cfg = dict(CFG, shellwatch_auto_restart=True)
        res = shellwatch.start(cfg, 15)
        self.assertTrue(res["job"]["autoRestart"])
        self.wait_for(lambda: (shellwatch.status()["job"].get("restarts") or 0) >= 1, why="the shsrv restart")
        out = shellwatch.stop()
        job = out["job"]
        self.assertEqual(len(self.sent), 1)
        sent_cfg, sent_data = self.sent[0]
        self.assertEqual(sent_data, b"ELF-restart")
        self.assertEqual(sent_cfg.get("elf_port"), None)  # payloads.send keeps its default port 9021
        self.assertEqual(job["restarts"], 1)
        self.assertTrue(job["lastRestart"]["ok"])
        self.assertEqual(job["lastRestart"]["file"], "SHsrv-PS5.ELF")
        self.assertIn("Sent SHsrv-PS5.ELF", job["lastRestart"]["message"])
        self.assertTrue(job["lastAlert"]["restart"]["ok"])
        self.assertIn("Sent SHsrv-PS5.ELF", job["lastAlert"]["restart"]["message"])
        kinds = [r["kind"] for r in self.lines(res["job"]["file"])]
        self.assertEqual(kinds[:3], ["sample", "alert", "restart"])
        stored = {"sample": [], "alert": [], "restart": []}
        for r in shellwatch.status()["records"]:
            if r["kind"] in stored:
                stored[r["kind"]].append(r)
        self.assertTrue(stored["restart"][0]["ok"])
        self.assertEqual(shellwatch.status()["summary"]["restarts"], 1)

    def test_cooldown_blocks_a_second_restart(self):
        self.make_shsrv()
        with mock.patch.object(shellwatch, "RESTART_COOLDOWN", 600):
            first = shellwatch._try_restart(CFG, {"restart": None})
            second = shellwatch._try_restart(CFG, {"restart": None})
        self.assertIsNotNone(first)
        self.assertTrue(first["ok"])
        self.assertIsNone(second)
        self.assertEqual(len(self.sent), 1)

    def test_missing_local_shsrv_payload_records_a_clear_alert(self):
        self.shell_error = "The shell server at 192.0.2.10:2323 did not answer in time."
        cfg = dict(CFG, shellwatch_auto_restart=True)
        res = shellwatch.start(cfg, 15)
        self.wait_for(lambda: (shellwatch.status()["job"].get("alertCount") or 0) >= 1, why="the stall alert")
        out = shellwatch.stop()
        job = out["job"]
        self.assertEqual(self.sent, [])
        self.assertEqual(job["restarts"], 0)
        self.assertIsNone(job["lastRestart"])
        note = job["lastAlert"]["restart"]
        self.assertFalse(note["ok"])
        self.assertFalse(note["attempted"])
        self.assertIn("No local shsrv payload", note["message"])
        self.assertIn("Nothing was sent", note["message"])
        recs = self.lines(res["job"]["file"])
        self.assertEqual([r["kind"] for r in recs[:3]], ["sample", "alert", "restart"])
        self.assertFalse(recs[2]["attempted"])
        self.assertIn("No shsrv payload", recs[2]["message"])
        self.assertIn("Nothing was sent", recs[2]["message"])

    def test_send_error_is_recorded(self):
        self.make_shsrv()
        self.send_error = "Cannot send the payload to 192.0.2.10:9021."
        with mock.patch.object(shellwatch, "RESTART_COOLDOWN", 600):
            res = shellwatch._try_restart(CFG, {"restart": None})
        self.assertTrue(res["attempted"])
        self.assertFalse(res["ok"])
        self.assertIn("Could not send shsrv-ps5.elf", res["message"])

    def test_start_resets_alert_and_restart_state(self):
        self.make_shsrv()
        self.shell_error = "timeout"
        cfg = dict(CFG, shellwatch_auto_restart=True)
        shellwatch.start(cfg, 15)
        self.wait_for(lambda: (shellwatch.status()["job"].get("restarts") or 0) >= 1, why="the shsrv restart")
        shellwatch.stop()
        self.assertEqual(shellwatch._restart_state["lastAttempt"], 0.0)
        self.shell_error = None
        res = shellwatch.start(CFG, 300)
        job = res["job"]
        self.assertEqual(job["alerts"], [])
        self.assertIsNone(job["lastAlert"])
        self.assertEqual(job["alertCount"], 0)
        self.assertEqual(job["restarts"], 0)
        self.assertIsNone(job["lastRestart"])
        self.assertFalse(job["autoRestart"])
        self.assertEqual(shellwatch._restart_state["lastAttempt"], 0.0)
        self.wait_samples(1)
        shellwatch.stop()

    def test_status_job_has_alert_and_restart_fields(self):
        job = shellwatch.status()["job"]
        for key in ("autoRestart", "alerts", "lastAlert", "alertCount", "restarts", "lastRestart"):
            self.assertIn(key, job)
        self.assertEqual(job["autoRestart"], False)
        self.assertEqual(job["alerts"], [])
        self.assertEqual(job["alertCount"], 0)
        self.assertEqual(job["restarts"], 0)


class SettingsFlagTests(Base):
    def test_auto_restart_flag_loads_and_saves(self):
        self.assertFalse(settings.DEFAULTS["shellwatch_auto_restart"])
        self.assertIn("shellwatch_auto_restart", settings.BOOL_KEYS)
        path = os.path.join(self.data, "config.json")
        with mock.patch.object(settings, "CONFIG_PATH", path):
            self.assertFalse(settings.load()["shellwatch_auto_restart"])
            saved = settings.save({"shellwatch_auto_restart": "on"})
            self.assertTrue(saved["shellwatch_auto_restart"])
            self.assertTrue(settings.load()["shellwatch_auto_restart"])
            saved = settings.save({"shellwatch_auto_restart": False})
            self.assertFalse(settings.load()["shellwatch_auto_restart"])


if __name__ == "__main__":
    unittest.main()
