"""Tests for the redacted bug report (no real PS5, no personal data)."""
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from ps5link import __version__, bugreport, routebugreport, settings, shellwatch

SECRET_IP = "203.0.113.9"
SECRET_IP6 = "2001:db8:85a3::8a2e:370:7334"
SECRET_EMAIL = "someone@example.test"
SECRET_MAC = "AA:BB:CC:DD:EE:FF"
SECRET_SERIAL = "F1234567890"  # serial-like token (must be redacted)
SECRET_TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz123456"
SECRET_PASS = "Sup3rSecretPass"
SECRET_CONSOLE = "LivingRoomPS5"
SECRET_USER = "skill"


class RedactTests(unittest.TestCase):
    def test_ipv4_and_ipv6(self):
        out = bugreport.redact("host %s and %s ok" % (SECRET_IP, SECRET_IP6))
        self.assertNotIn(SECRET_IP, out)
        self.assertNotIn("2001:db8", out)
        self.assertIn("<IP>", out)

    def test_email_mac(self):
        out = bugreport.redact("mail %s mac %s" % (SECRET_EMAIL, SECRET_MAC))
        self.assertNotIn(SECRET_EMAIL, out)
        self.assertNotIn(SECRET_MAC, out)
        self.assertIn("<EMAIL>", out)
        self.assertIn("<MAC>", out)

    def test_serials_and_tokens(self):
        text = ("Serial: %s\nuser_id=abc12345xyz\nPS5 serial: XR987654321\n"
                "token %s hex deadbeefcafebabe1234" % (SECRET_SERIAL, SECRET_TOKEN))
        out = bugreport.redact(text)
        self.assertNotIn(SECRET_SERIAL, out)
        self.assertNotIn("XR987654321", out)
        self.assertNotIn("abc12345xyz", out)
        self.assertNotIn(SECRET_TOKEN, out)
        self.assertNotIn("deadbeefcafebabe1234", out)

    def test_user_profile_paths(self):
        text = (r"data C:\Users\%s\PS5-AIO-Studio\data and /home/%s/x "
                "and /Users/%s/y and /user/home/abc123def/savedata" % (SECRET_USER, SECRET_USER, SECRET_USER))
        out = bugreport.redact(text)
        self.assertNotIn(SECRET_USER, out)
        self.assertNotIn("abc123def", out)
        self.assertIn("<USER>", out)

    def test_keeps_times_pids_versions_and_sha256(self):
        sha = "1b2a59a1414bf38873f57b20478b7f27c60bd9b46d5f5d8617f1fca7df18ab04"
        text = "15:38:12 PID 2485 sh PPSA17221 v1.18 sha %s" % sha
        self.assertEqual(bugreport.redact(text), text)

    def test_self_check_blocks_leftover_ip(self):
        # IP inside a longer token the first pass would keep is still caught.
        out = bugreport.redact("x%sx" % SECRET_IP)
        self.assertNotIn(SECRET_IP, out)


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        for target in ("DATA_DIR", "CONFIG_PATH"):
            patcher = mock.patch.object(settings, target, self.data if target == "DATA_DIR"
                                        else os.path.join(self.data, "config.json"))
            patcher.start()
            self.addCleanup(patcher.stop)
        logs = os.path.join(self.data, "logs")
        os.makedirs(logs)
        cfg = {
            "host": "192.0.2.55", "ftp_pass": SECRET_PASS, "github_token": SECRET_TOKEN,
            "consoles": [{"name": SECRET_CONSOLE, "host": "192.0.2.55"}],
            "keep_app_backup": True, "shellwatch_auto_restart": False, "sh_port": 2323,
            "ftp_user": "anonymous",
        }
        with open(os.path.join(self.data, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        lines = []
        for i in range(6):
            lines.append(json.dumps({
                "kind": "sample", "time": "2026-12-30 15:38:%02d" % (10 + i), "ok": True, "ms": 100,
                "error": "", "processes": 97, "shCount": 1, "sh": ["2485:SLEEP"], "shsrvCount": 1,
                "klog": ["flow from %s failed" % SECRET_IP] if i == 5 else [],
            }))
        with open(os.path.join(logs, "shell-watch-20261230-153811.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        klog = [
            "[22:27:00] <118>[SceShellCore] FMEM   4.1/  17.8   0.0/   0.0 shsrv.elf",
            "[22:27:01] <118>[SceShellCore] kern.ipc.maxpipekva exceeded from %s" % SECRET_IP,
            "[22:27:02] <118>[SceShellCore] shsrv.elf: cannot open pipe for %s" % SECRET_EMAIL,
        ]
        with open(os.path.join(logs, "klog-20261230-222700.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(klog) + "\n")
        patcher = mock.patch.object(shellwatch, "status", return_value={
            "ok": True,
            "job": {"active": True, "interval": 60, "samples": 6, "errors": 0,
                    "file": "shell-watch-20261230-153811.jsonl",
                    "last": {"time": "2026-12-30 15:38:15", "ok": True, "ms": 100,
                             "error": "", "processes": 97, "shCount": 1, "shsrvCount": 1}},
            "summary": {"samples": 6, "ok": 6, "errors": 0, "verdict": "All 6 sample(s) answered."},
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sections_and_no_secrets(self):
        res = bugreport.build()
        self.assertTrue(res["ok"])
        self.assertRegex(res["filename"], r"^ps5-aio-studio-bugreport-\d{8}-\d{6}\.txt$")
        text = res["text"]
        self.assertEqual(res["bytes"], len(text.encode("utf-8")))
        for part in ("App version: " + __version__, "OS: ", "Python: ",
                     "Settings (non-secret values only):", "Shell watch:",
                     "Newest watch log tail", "Kernel log problem lines",
                     "Recent kernel log hits"):
            self.assertIn(part, text)
        # Secrets never appear.
        for secret in (SECRET_IP, SECRET_IP6, SECRET_EMAIL, SECRET_PASS, SECRET_TOKEN,
                       SECRET_CONSOLE, SECRET_USER, "192.0.2.55"):
            self.assertNotIn(secret, text)
        # Useful content stays.
        self.assertIn("keep_app_backup: True", text)
        self.assertIn("Shell server port: 2323", text)
        self.assertIn("shsrv.elf: cannot open pipe", text)
        self.assertIn("All 6 sample(s) answered.", text)
        self.assertIn("<IP>", text)
        self.assertIn("<EMAIL>", text)

    def test_size_cap(self):
        big = "[22:27:03] <118>[SceShellCore] shsrv error " + ("x" * (300 * 1024))
        with open(os.path.join(self.data, "logs", "klog-20261230-222800.txt"), "w", encoding="utf-8") as f:
            f.write(big + "\n")
        res = bugreport.build()
        self.assertLessEqual(res["bytes"], bugreport.MAX_TEXT + 60)
        self.assertIn("[report cut at 200 KB]", res["text"])
        self.assertEqual(res["bytes"], len(res["text"].encode("utf-8")))

    def test_leak_file_is_not_used_as_the_newest_watch(self):
        leak = os.path.join(self.data, "logs", "shell-watch-leak-20261231-000000.jsonl")
        with open(leak, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "leak", "time": "2026-12-31 00:00:00", "beforeSh": 1,
                                "afterSh": 1, "secret": SECRET_IP}) + "\n")
        res = bugreport.build()
        self.assertIn("shell-watch-20261230-153811.jsonl", res["text"])
        self.assertNotIn(SECRET_IP, res["text"])
        self.assertNotIn("beforeSh", res["text"])

    def test_empty_logs_still_build(self):
        for name in os.listdir(os.path.join(self.data, "logs")):
            os.remove(os.path.join(self.data, "logs", name))
        res = bugreport.build()
        self.assertTrue(res["ok"])
        self.assertIn("(no watch log found)", res["text"])
        self.assertIn("(no problem lines found)", res["text"])


class RouteTests(unittest.TestCase):
    def test_api_bugreport_json(self):
        class Fake(routebugreport.BugReportMixin):
            def __init__(self):
                self.sent = None

            def send_json(self, code, payload):
                self.sent = (code, payload)

        fake = Fake()
        with mock.patch.object(bugreport, "build", return_value={
                "ok": True, "filename": "x.txt", "generated": "now", "text": "hi", "bytes": 2}):
            fake.api_bugreport()
        self.assertEqual(fake.sent[0], 200)
        self.assertEqual(fake.sent[1]["text"], "hi")

    def test_api_bugreport_download(self):
        class Fake(routebugreport.BugReportMixin):
            def __init__(self):
                self.headers_sent = []
                self.body = b""
                self.code = None

            def send_response(self, code):
                self.code = code

            def send_header(self, name, value):
                self.headers_sent.append((name, value))

            def end_headers(self):
                pass

            def write_raw(self, data):
                self.body = data

        fake = Fake()
        with mock.patch.object(bugreport, "build", return_value={
                "ok": True, "filename": "ps5-aio-studio-bugreport-20261230-120000.txt",
                "generated": "now", "text": "line one\nline two", "bytes": 17}):
            fake.api_bugreport_download()
        self.assertEqual(fake.code, 200)
        self.assertEqual(fake.body, b"line one\nline two")
        hdrs = dict(fake.headers_sent)
        self.assertEqual(hdrs.get("Content-Type"), "text/plain; charset=utf-8")
        self.assertIn("attachment", hdrs.get("Content-Disposition", ""))
        self.assertEqual(hdrs.get("Content-Length"), str(len(fake.body)))


if __name__ == "__main__":
    unittest.main()
