import unittest
from unittest import mock

from ps5link import ftpclient, ports

CFG = {"host": "192.0.2.10", "ftp_port": 2121}


class FakeFTP:
    """Fake PS5FTP that succeeds on some ports and fails on others."""

    def __init__(self, cfg, timeout=5):
        self.cfg = dict(cfg)
        self.timeout = timeout

    def __enter__(self):
        if self.cfg.get("ftp_port") in FakeFTP.fail_ports:
            raise ftpclient.FTPError("PS5 FTP error: 530 Login incorrect")
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        return [{"name": "data", "path": "/data", "dir": True, "size": 0}]


FakeFTP.fail_ports = set()


def fake_ftp(fail_ports=()):
    state = {"calls": [], "fail": set(fail_ports)}

    class Client(FakeFTP):
        def __init__(self, cfg, timeout=5):
            state["calls"].append((cfg.get("ftp_port"), timeout))
            self.cfg = dict(cfg)
            self.timeout = timeout

        def __enter__(self):
            if self.cfg.get("ftp_port") in state["fail"]:
                raise ftpclient.FTPError("PS5 FTP error: 530 Login incorrect")
            return self

    return state, mock.patch.object(ports.ftpclient, "PS5FTP", Client)


class CandidateTests(unittest.TestCase):
    def test_default_order(self):
        self.assertEqual(ports.candidate_ports({}), [2121, 1337])

    def test_saved_port_comes_first(self):
        self.assertEqual(ports.candidate_ports({"ftp_port": 1337}), [1337, 2121])
        self.assertEqual(ports.candidate_ports({"ftp_port": 2021}), [2021, 2121, 1337])

    def test_bad_saved_port_is_skipped(self):
        self.assertEqual(ports.candidate_ports({"ftp_port": "nope"}), [2121, 1337])
        self.assertEqual(ports.candidate_ports({"ftp_port": 70000}), [2121, 1337])

    def test_explicit_ports_are_cleaned(self):
        self.assertEqual(ports.candidate_ports({}, [2121, "1337", 2121, 0, "x"]), [2121, 1337])
        self.assertEqual(ports.candidate_ports({}, []), [])

    def test_describe_port(self):
        self.assertIn("nexHEN", ports.describe_port(2121))
        self.assertIn("etaHEN", ports.describe_port(1337))
        self.assertIn("OnionHEN", ports.describe_port(1337))
        self.assertEqual(ports.describe_port(2021), "custom port")
        self.assertEqual(ports.describe_port("bad"), "custom port")


class FindTests(unittest.TestCase):
    def test_no_host(self):
        with self.assertRaises(ports.PortsError) as ctx:
            ports.find_ftp({"host": "", "ftp_port": 2121})
        self.assertIn("No PS5 address is set", str(ctx.exception))

    def test_finds_the_saved_port_first(self):
        state, patch = fake_ftp()
        with patch, mock.patch.object(ports.console, "port_open", lambda host, port, timeout=0.6: True):
            res = ports.find_ftp(CFG)
        self.assertTrue(res["ok"] and res["found"])
        self.assertEqual(res["port"], 2121)
        self.assertEqual([t["port"] for t in res["tried"]], [2121])
        self.assertTrue(res["tried"][0]["ok"])
        self.assertIn("2121", res["message"])
        self.assertIn("nexHEN default", res["message"])
        self.assertEqual(state["calls"], [(2121, ports.LOGIN_TIMEOUT)])

    def test_finds_1337_when_2121_is_closed(self):
        state, patch = fake_ftp()
        opened = []
        with patch, mock.patch.object(
            ports.console, "port_open", lambda host, port, timeout=0.6: opened.append((host, port, timeout)) or port == 1337
        ):
            res = ports.find_ftp(CFG)
        self.assertTrue(res["found"])
        self.assertEqual(res["port"], 1337)
        self.assertEqual([t["port"] for t in res["tried"]], [2121, 1337])
        self.assertFalse(res["tried"][0]["ok"])
        self.assertTrue(res["tried"][1]["ok"])
        self.assertIn("etaHEN", res["message"])
        self.assertEqual(opened[0], ("192.0.2.10", 2121, ports.CONNECT_TIMEOUT))
        self.assertEqual(state["calls"], [(1337, ports.LOGIN_TIMEOUT)])

    def test_port_open_but_login_fails_records_error(self):
        state, patch = fake_ftp(fail_ports=(2121,))
        with patch, mock.patch.object(ports.console, "port_open", lambda host, port, timeout=0.6: True):
            res = ports.find_ftp(CFG)
        self.assertTrue(res["found"])
        self.assertEqual(res["port"], 1337)
        first = res["tried"][0]
        self.assertEqual(first["port"], 2121)
        self.assertFalse(first["ok"])
        self.assertIn("530", first["error"])
        self.assertEqual([c[0] for c in state["calls"]], [2121, 1337])

    def test_nothing_works(self):
        _state, patch = fake_ftp()
        with patch, mock.patch.object(ports.console, "port_open", lambda host, port, timeout=0.6: False):
            res = ports.find_ftp(CFG)
        self.assertTrue(res["ok"])
        self.assertFalse(res["found"])
        self.assertEqual(res["port"], 0)
        self.assertEqual([t["port"] for t in res["tried"]], [2121, 1337])
        self.assertTrue(all(not t["ok"] for t in res["tried"]))
        for word in ("2121", "1337", "nexHEN", "etaHEN", "OnionHEN"):
            self.assertIn(word, res["message"])

    def test_explicit_ports_are_used_in_order(self):
        state, patch = fake_ftp()
        with patch, mock.patch.object(ports.console, "port_open", lambda host, port, timeout=0.6: True):
            res = ports.find_ftp(CFG, [2021, 1337])
        self.assertEqual(res["port"], 2021)
        self.assertEqual([t["port"] for t in res["tried"]], [2021])
        self.assertIn("custom port", res["message"])
        self.assertEqual(state["calls"], [(2021, ports.LOGIN_TIMEOUT)])

    def test_no_valid_ports(self):
        with mock.patch.object(ports.console, "port_open", lambda *a, **k: True):
            with self.assertRaises(ports.PortsError):
                ports.find_ftp(CFG, [])


if __name__ == "__main__":
    unittest.main()
