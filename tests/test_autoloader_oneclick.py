"""Tests for the one-press jailbreak host watch (no real host tool, ports or PS5)."""
import contextlib
import os
import tempfile
import unittest
from unittest import mock

from ps5link import autoloader

STARTUP = (
    "\n   PS5 WEBKIT AUTOLOADER v0.9.0\n"
    "[+] Spoofing manuals.playstation.net -> 192.168.1.50\n"
    "DeprecationWarning: ssl.TLSVersion.TLSv1 is deprecated\n"
    "  ctx.minimum_version = ssl.TLSVersion.TLSv1\n"
    "[+] Serving embedded in-memory bundle\n"
    "[+] DNS on UDP 53\n[+] HTTPS on TCP 443 (self-signed)\n"
    "[+] Set the PS5 DNS to 192.168.1.50\n"
    "[+] Waiting for the PS5. Open Settings -> User's Guide when ready.\n"
)


class OneclickTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        patcher = mock.patch.object(autoloader, "HOST_LOG", os.path.join(self.dir, "host.log"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.reset()
        self.addCleanup(self.reset)
        self.host = {"running": True, "exit": None, "downloaded": True, "lan_ip": "192.168.1.50"}
        self.ports = {53: False, 443: False}
        self.elf_open = False
        self.elf_calls = 0
        self.ps5 = ""
        self.elf_port = 9021

    def reset(self):
        autoloader._oneclick.update({"offset": None, "active": False, "called": False})
        autoloader._reset_finish_cache()

    def env(self):
        """Patch the host, PC ports, ELF loader answer and settings for one status call."""

        def elf_answers(host, port):
            self.elf_calls += 1
            return self.elf_open

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(autoloader, "host_status", side_effect=self.host_status))
        stack.enter_context(mock.patch.object(autoloader, "_pc_port_open", side_effect=lambda p: self.ports.get(int(p), False)))
        stack.enter_context(mock.patch.object(autoloader, "_elf_answers", side_effect=elf_answers))
        stack.enter_context(mock.patch.object(
            autoloader.settings, "load", return_value={"host": self.ps5, "elf_port": self.elf_port}
        ))
        return stack

    def host_status(self, **changes):
        data = {
            "ok": True, "running": self.host["running"], "exit": self.host["exit"],
            "tool": "webkit-autoloader-host_v0.9.0.py", "downloaded": self.host["downloaded"],
            "external": False, "lan_ip": self.host["lan_ip"], "log": "",
        }
        data.update(changes)
        return data

    def write_log(self, text, mode="a"):
        with open(autoloader.HOST_LOG, mode, encoding="utf-8") as f:
            f.write(text)

    def call_start(self, write_startup=True):
        def fake_start():
            if write_startup:
                self.write_log(STARTUP)
            return self.host_status()

        with self.env(), mock.patch.object(autoloader, "host_start", side_effect=fake_start):
            return autoloader.oneclick_start()

    def call_status(self):
        with self.env():
            return autoloader.oneclick_status()

    def preflight(self, state):
        return {item["key"]: item for item in state["preflight"]}

    def test_start_needs_the_host_tool(self):
        with mock.patch.object(autoloader, "_find_host_tool", return_value=None):
            with self.assertRaises(autoloader.AutoloaderError) as ctx:
                autoloader.oneclick_start()
        self.assertEqual(str(ctx.exception), "Download the host tool first.")
        self.assertIsNone(autoloader._oneclick["offset"])
        self.assertFalse(autoloader._oneclick["active"])

    def test_start_ignores_old_lines_and_shows_waiting(self):
        self.write_log("old run\nPS5 is talking to us (DNS).\n", mode="w")
        state = self.call_start()
        self.assertTrue(state["ok"])
        self.assertTrue(state["running"])
        self.assertTrue(state["waiting"])
        self.assertFalse(state["called_in"])
        self.assertEqual(state["log"], "")
        self.assertEqual(state["lan_ip"], "192.168.1.50")
        self.assertIn("Set the PS5 DNS to 192.168.1.50", state["dns_note"])
        self.assertIn("Waiting for your PS5", state["message"])
        self.assertEqual([s["done"] for s in state["steps"]], [True, False, False])
        self.assertEqual(len(state["steps"]), 3)
        self.assertNotIn("192.168.1.50", state["message"])

    def test_new_console_line_sets_called_in(self):
        self.call_start()
        self.write_log("\nPS5 is talking to us (DNS).\nOn the PS5: Settings -> User's Guide\n")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertTrue(state["waiting"])
        self.assertEqual(state["message"], "Your PS5 called in. The jailbreak chain is starting on the TV.")
        self.assertIn("PS5 is talking to us", state["log"])
        self.assertEqual([s["done"] for s in state["steps"]], [True, True, True])

    def test_any_host_call_in_line_counts(self):
        lines = (
            "PS5 is talking to us (DNS).",
            "HTTPS request received.",
            "User's Guide document served.",
            "[TLS ] handshake ok from 192.168.1.30: TLSv1.3 TLS_AES_256_GCM_SHA384",
            "[HTTP] GET /document/en/ps5/index.html -> 200  UA: Mozilla/5.0",
        )
        for line in lines:
            with self.subTest(line=line):
                self.reset()
                self.call_start()
                self.write_log(line + "\n")
                self.assertTrue(self.call_status()["called_in"])

    def test_warnings_and_errors_are_not_called_in(self):
        self.call_start()
        self.write_log(
            "DeprecationWarning: ssl.TLSVersion.TLSv1 is deprecated\n"
            "OSError: [WinError 10048] only one usage of each socket address\n"
            "Traceback (most recent call last):\n"
        )
        state = self.call_status()
        self.assertFalse(state["called_in"])
        self.assertTrue(state["waiting"])
        self.assertIn("DeprecationWarning", state["log"])

    def test_status_without_start_does_not_count_old_lines(self):
        self.write_log("PS5 is talking to us (DNS).\n", mode="w")
        state = self.call_status()
        self.assertFalse(state["called_in"])
        self.assertFalse(state["waiting"])
        self.assertEqual(state["log"], "")
        self.assertIn("Press Start", state["message"])
        self.assertEqual([s["done"] for s in state["steps"]], [True, False, False])

    def test_stopped_host_resets_and_new_start_ignores_old_call_in(self):
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        self.assertTrue(self.call_status()["called_in"])
        self.host.update({"running": False, "exit": 0})
        state = self.call_status()
        self.assertFalse(state["running"])
        self.assertFalse(state["waiting"])
        self.assertFalse(state["called_in"])
        self.assertIsNone(autoloader._oneclick["offset"])
        self.assertIn("exit code 0", state["message"])
        self.assertFalse(state["steps"][0]["done"])
        self.host.update({"running": True, "exit": None})
        state = self.call_start()
        self.assertTrue(state["waiting"])
        self.assertFalse(state["called_in"])
        self.assertEqual(state["log"], "")

    def test_host_that_exits_at_start_reports_exit_code(self):
        self.host.update({"running": False, "exit": 1})

        def fake_start():
            self.write_log(STARTUP)
            return self.host_status()

        with mock.patch.object(autoloader, "host_start", side_effect=fake_start), \
                mock.patch.object(autoloader, "host_status", side_effect=self.host_status):
            state = autoloader.oneclick_start()
        self.assertFalse(state["running"])
        self.assertFalse(state["waiting"])
        self.assertFalse(state["called_in"])
        self.assertIn("exit code 1", state["message"])

    def test_no_host_tool_downloaded_message(self):
        self.host.update({"running": False, "exit": None, "downloaded": False})
        state = self.call_status()
        self.assertEqual(state["message"], "No host tool is downloaded yet. Press Host tool (.py) first, then press Start again.")
        self.assertFalse(state["steps"][0]["done"])

    def test_no_lan_address_gives_clear_note(self):
        self.host["lan_ip"] = ""
        with mock.patch.object(autoloader, "lan_ip", return_value=""):
            state = self.call_start()
        self.assertEqual(state["lan_ip"], "")
        self.assertIn("No LAN address was found", state["dns_note"])
        self.assertIn("Waiting for your PS5", state["message"])

    def test_truncated_log_file_counts_new_lines(self):
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n", mode="w")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertIn("PS5 is talking to us", state["log"])

    def test_missing_log_file_does_not_crash(self):
        self.call_start()
        os.remove(autoloader.HOST_LOG)
        state = self.call_status()
        self.assertTrue(state["ok"])
        self.assertEqual(state["log"], "")
        self.assertFalse(state["called_in"])

    def test_called_in_is_kept_when_the_log_grows(self):
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        self.assertTrue(self.call_status()["called_in"])
        self.write_log("asset line\n" * (autoloader.ONECLICK_TAIL // 5))
        state = self.call_status()
        self.assertNotIn("PS5 is talking to us", state["log"])
        self.assertTrue(state["called_in"])
        self.assertTrue(state["steps"][2]["done"])
        self.host.update({"running": False, "exit": 0})
        self.assertFalse(self.call_status()["called_in"])
        self.assertFalse(autoloader._oneclick["called"])

    def test_start_failure_clears_the_old_watch(self):
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        self.assertTrue(self.call_status()["called_in"])
        with mock.patch.object(autoloader, "host_start", side_effect=autoloader.AutoloaderError("Cannot start the host tool: denied")):
            with self.assertRaises(autoloader.AutoloaderError):
                autoloader.oneclick_start()
        self.assertIsNone(autoloader._oneclick["offset"])
        self.assertFalse(autoloader._oneclick["active"])
        self.assertFalse(autoloader._oneclick["called"])

    def test_log_tail_is_limited(self):
        self.call_start()
        self.write_log("x" * (autoloader.ONECLICK_TAIL + 500) + "\nPS5 is talking to us (DNS).\n")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertLessEqual(len(state["log"]), autoloader.ONECLICK_TAIL)
        self.assertTrue(state["log"].endswith("PS5 is talking to us (DNS)."))

    # -- preflight checks --------------------------------------------------

    def test_preflight_ready_when_tool_runs_ports_open_and_ps5_set(self):
        self.ports = {53: True, 443: True}
        self.ps5 = "192.168.1.30"
        state = self.call_start()
        items = self.preflight(state)
        self.assertEqual(set(items), {"tool", "running", "port53", "port443", "ps5"})
        self.assertTrue(all(item["ok"] for item in items.values()))
        self.assertTrue(state["ready"])
        for item in items.values():
            self.assertTrue(item["label"])
            self.assertTrue(item["detail"])
        self.assertIn("DNS", items["port53"]["label"])
        self.assertIn("HTTPS", items["port443"]["label"])

    def test_preflight_missing_host_tool(self):
        self.ports = {53: True, 443: True}
        self.ps5 = "192.168.1.30"
        self.host.update({"running": False, "exit": None, "downloaded": False})
        state = self.call_status()
        items = self.preflight(state)
        self.assertFalse(items["tool"]["ok"])
        self.assertIn("Download the host tool first", items["tool"]["detail"])
        self.assertFalse(items["running"]["ok"])
        self.assertFalse(state["ready"])

    def test_preflight_host_not_running(self):
        self.host.update({"running": False, "exit": None})
        state = self.call_status()
        items = self.preflight(state)
        self.assertTrue(items["tool"]["ok"])
        self.assertFalse(items["running"]["ok"])
        self.assertFalse(items["port53"]["ok"])
        self.assertFalse(items["port443"]["ok"])
        self.assertIn("Start the host tool", items["port53"]["detail"])
        self.assertFalse(state["ready"])

    def test_preflight_ports_closed_while_running(self):
        self.ports = {53: False, 443: True}
        self.ps5 = "192.168.1.30"
        state = self.call_start()
        items = self.preflight(state)
        self.assertTrue(items["running"]["ok"])
        self.assertFalse(items["port53"]["ok"])
        self.assertIn("does not report port 53", items["port53"]["detail"])
        self.assertTrue(items["port443"]["ok"])
        self.assertFalse(state["ready"])

    def test_preflight_no_ps5_address(self):
        self.ports = {53: True, 443: True}
        self.ps5 = ""
        state = self.call_start()
        items = self.preflight(state)
        self.assertFalse(items["ps5"]["ok"])
        self.assertIn("Settings", items["ps5"]["detail"])
        self.assertFalse(state["ready"])
        self.assertTrue(items["port53"]["ok"])

    def test_preflight_ignores_a_stale_host_log_when_host_is_stopped(self):
        self.ports = {53: True, 443: True}
        self.ps5 = "192.168.1.30"
        self.host.update({"running": False, "exit": 0})
        state = self.call_status()
        items = self.preflight(state)
        self.assertFalse(items["port53"]["ok"])
        self.assertFalse(items["port443"]["ok"])
        self.assertIn("Start the host tool", items["port53"]["detail"])

    def test_preflight_survives_settings_error(self):
        def broken():
            raise OSError("no config")

        with self.env(), mock.patch.object(autoloader.settings, "load", side_effect=broken):
            state = autoloader.oneclick_status()
        self.assertTrue(state["ok"])
        self.assertFalse(self.preflight(state)["ps5"]["ok"])
        self.assertEqual(state["console_port"], 9021)

    # -- call-in detection and PC port check ------------------------------

    def test_tls_failed_line_is_not_called_in(self):
        self.assertFalse(autoloader._called_in("[TLS ] handshake FAILED from 127.0.0.1 -> SSLEOFError"))
        self.assertTrue(autoloader._called_in(
            "[TLS ] handshake ok from 192.168.1.30: TLSv1.3 TLS_AES_256_GCM_SHA384"
        ))

    def test_pc_port_check_reads_the_host_listening_lines(self):
        self.assertFalse(autoloader._pc_port_open(53))
        self.assertFalse(autoloader._pc_port_open(443))
        with open(autoloader.HOST_LOG, "w", encoding="utf-8") as f:
            f.write("\x1b[32m[+] DNS on UDP 53\x1b[0m\n[+] HTTPS on TCP 443 (self-signed)\n")
        self.assertTrue(autoloader._pc_port_open(53))
        self.assertTrue(autoloader._pc_port_open(443))
        self.assertFalse(autoloader._pc_port_open(4430))

    # -- finish check (PS5 ELF loader) ------------------------------------

    def test_finish_check_skipped_before_called_in(self):
        self.ps5 = "192.168.1.30"
        self.elf_open = True
        self.ports = {53: True, 443: True}
        state = self.call_start()
        self.assertFalse(state["called_in"])
        self.assertEqual(self.elf_calls, 0)
        self.assertFalse(state["console_ready"])
        self.assertEqual(state["finish_message"], "")
        self.assertEqual(state["console_port"], 9021)

    def test_finish_check_ready_when_elf_loader_answers(self):
        self.ps5 = "192.168.1.30"
        self.elf_open = True
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertTrue(state["console_ready"])
        self.assertEqual(state["finish_message"], "Jailbreak finished: the PS5 answers on the ELF loader.")
        self.assertEqual(self.elf_calls, 1)

    def test_finish_check_not_ready_when_port_refused(self):
        self.ps5 = "192.168.1.30"
        self.elf_port = 9030
        self.elf_open = False
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertFalse(state["console_ready"])
        self.assertEqual(state["finish_message"], "Jailbreak chain is still running on the TV.")
        self.assertEqual(state["console_port"], 9030)

    def test_finish_check_without_ps5_address_is_not_ready(self):
        self.ps5 = ""
        self.elf_open = True
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        state = self.call_status()
        self.assertTrue(state["called_in"])
        self.assertFalse(state["console_ready"])
        self.assertEqual(self.elf_calls, 0)

    def test_finish_check_is_throttled(self):
        self.ps5 = "192.168.1.30"
        self.elf_open = True
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        first = self.call_status()
        self.assertTrue(first["console_ready"])
        second = self.call_status()
        self.assertTrue(second["console_ready"])
        self.assertEqual(self.elf_calls, 1)
        # After the cache window the port is checked again.
        autoloader._console_cache["time"] -= autoloader.ONECLICK_FINISH_EVERY + 1
        self.elf_open = False
        third = self.call_status()
        self.assertFalse(third["console_ready"])
        self.assertEqual(self.elf_calls, 2)
        self.assertEqual(third["finish_message"], "Jailbreak chain is still running on the TV.")

    def test_finish_check_restarts_for_a_new_start(self):
        self.ps5 = "192.168.1.30"
        self.elf_open = True
        self.call_start()
        self.write_log("PS5 is talking to us (DNS).\n")
        self.assertTrue(self.call_status()["console_ready"])
        self.host.update({"running": False, "exit": 0})
        self.assertFalse(self.call_status()["called_in"])
        self.assertEqual(autoloader._console_cache["key"], "")
        self.host.update({"running": True, "exit": None})
        state = self.call_start()
        self.assertFalse(state["called_in"])
        self.assertFalse(state["console_ready"])
        self.write_log("PS5 is talking to us (DNS).\n")
        state = self.call_status()
        self.assertTrue(state["console_ready"])
        self.assertEqual(self.elf_calls, 2)


if __name__ == "__main__":
    unittest.main()
