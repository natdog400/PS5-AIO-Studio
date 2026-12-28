"""Tests for the shsrv probe guards: no bare connect to port 2323.

On nexHEN every bare TCP connect to the shell server starts a `sh` process on the
PS5. Many of these can fill the PS5 pipe memory and stop shsrv from answering.
"""
import unittest
from unittest import mock

from ps5link import console, discover, shell

CFG = {"host": "192.0.2.10", "sh_port": 2323, "ftp_port": 2121, "elf_port": 9021,
       "pkg_port": 9090, "klog_port": 3232}


class FakeSock:
    def __init__(self):
        self.closed = False

    def settimeout(self, value):
        pass

    def sendall(self, data):
        pass

    def close(self):
        self.closed = True


class ShellStatusCacheTest(unittest.TestCase):
    def setUp(self):
        shell.reset_status()
        self.addCleanup(shell.reset_status)

    def test_status_is_unknown_before_any_real_call(self):
        seen = shell.status(CFG)
        self.assertIsNone(seen["up"])
        self.assertFalse(seen["known"])

    def test_run_success_and_error_are_remembered_per_address(self):
        with mock.patch.object(shell.socket, "create_connection", return_value=FakeSock()), \
                mock.patch.object(shell, "_read_until_prompt", side_effect=["/ $ ", "PID USER"]):
            self.assertEqual(shell.run(CFG, "ps"), "PID USER")
        self.assertTrue(shell.status(CFG)["up"])
        self.assertTrue(shell.status(CFG)["known"])
        self.assertIsNone(shell.status(dict(CFG, host="192.0.2.11"))["up"])

        with mock.patch.object(shell.socket, "create_connection", return_value=FakeSock()), \
                mock.patch.object(shell, "_read_until_prompt", side_effect=shell.ShellError("did not answer in time")):
            with self.assertRaises(shell.ShellError):
                shell.run(CFG, "ps")
        seen = shell.status(CFG)
        self.assertFalse(seen["up"])
        self.assertIn("did not answer", seen["error"])

    def test_banner_also_updates_the_status(self):
        with mock.patch.object(shell.socket, "create_connection", return_value=FakeSock()), \
                mock.patch.object(shell, "_read_until_prompt", return_value="Welcome to shsrv"):
            self.assertEqual(shell.banner(CFG), "Welcome to shsrv")
        self.assertTrue(shell.status(CFG)["up"])


class ConsoleProbeTest(unittest.TestCase):
    def setUp(self):
        shell.reset_status()
        self.addCleanup(shell.reset_status)

    def test_probe_never_bare_connects_to_the_shell_port(self):
        opened = []
        with mock.patch.object(console, "port_open", side_effect=lambda host, port, timeout=0.8: opened.append(int(port)) or True):
            res = console.probe(CFG)
        self.assertNotIn(2323, opened)
        sh = next(s for s in res["services"] if s["id"] == "sh")
        self.assertFalse(sh["up"])
        self.assertFalse(sh["checked"])

    def test_probe_uses_the_last_real_shell_answer(self):
        with mock.patch.object(shell, "status", return_value={"up": True, "known": True, "age": 2, "error": ""}), \
                mock.patch.object(console, "port_open", return_value=True):
            res = console.probe(CFG)
        sh = next(s for s in res["services"] if s["id"] == "sh")
        self.assertTrue(sh["up"])
        self.assertTrue(sh["checked"])
        self.assertEqual([s["id"] for s in res["services"]], ["ftp", "elf", "installer", "sh", "klog", "web"])


class DiscoverPortsTest(unittest.TestCase):
    def test_default_ports_do_not_include_the_shell_port(self):
        ports = [p[2] for p in discover.DEFAULT_PORTS]
        self.assertNotIn(2323, ports)
        self.assertIn(2121, ports)


if __name__ == "__main__":
    unittest.main()
