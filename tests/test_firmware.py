import os
import tempfile
import unittest
from unittest import mock

from ps5link import firmware, settings, shell

CFG = {"host": "192.0.2.10", "sh_port": 2323}

BANNER = (
    "Welcome to shsrv.elf running on pid 1234\n"
    "Model:   CFI-1216A\n"
    "S/N:     F123456789\n"
    "S/W:     13.400.001\n"
    "SoC temp: 55 C\n"
    "CPU temp: 60 C\n"
    "CPU freq: 3500 MHz\n"
    "Type 'help' for a list of commands\n"
    "\n"
)


class FakeSocket:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.sent = b""
        self.closed = False

    def settimeout(self, value):
        pass

    def recv(self, size):
        if self.chunks:
            return self.chunks.pop(0)
        raise TimeoutError("no more data")

    def sendall(self, data):
        self.sent += data

    def close(self):
        self.closed = True


class ParseTests(unittest.TestCase):
    def test_parse_version_formats(self):
        self.assertEqual(firmware.parse_version("13.400.001")["version"], "13.40")
        self.assertEqual(firmware.parse_version("13.400.001")["full"], "13.40.001")
        self.assertEqual(firmware.parse_version("13.40")["version"], "13.40")
        self.assertEqual(firmware.parse_version("11.600.005")["version"], "11.60")
        self.assertEqual(firmware.parse_version("013.040.000")["version"], "13.40")
        self.assertEqual(firmware.parse_version("14.420.001")["version"], "14.42")
        self.assertEqual(firmware.parse_version("14.02")["version"], "14.02")
        self.assertIsNone(firmware.parse_version("no version here"))
        self.assertIsNone(firmware.parse_version(""))

    def test_parse_banner_reads_model_serial_and_sw(self):
        info = firmware.parse_banner(BANNER)
        self.assertEqual(info["software"], "13.400.001")
        self.assertEqual(info["model"], "CFI-1216A")
        self.assertEqual(info["serial"], "F123456789")
        self.assertEqual(firmware.parse_banner("empty")["software"], "")


class JailbreakPickTests(unittest.TestCase):
    def pick(self, version):
        return firmware.jailbreak_for(version)

    def test_webkit_range(self):
        for version in ("7.00", "10.01", "10.20", "11.60", "12.00", "13.40", "13.60"):
            jb = self.pick(version)
            self.assertEqual(jb["id"], "webkit", version)
            self.assertIn("WebKit Autoloader", jb["name"])
            self.assertIn("Relapse", jb["note"])
            self.assertIn("kstuff-ng", jb["kstuff"])
            self.assertTrue(jb["tools"] and all(t["url"].startswith("https://") for t in jb["tools"]))
        self.assertIn("7.00 to 10.01", self.pick("10.01")["note"])
        self.assertIn("10.20 to 11.60", self.pick("11.00")["note"])
        self.assertIn("12.00 to 13.60", self.pick("13.40")["note"])

    def test_pinky_range(self):
        for version in ("1.00", "4.50", "5.50"):
            jb = self.pick(version)
            self.assertEqual(jb["id"], "webkit-pinky", version)
            self.assertIn("UMTX", jb["chain"])

    def test_y2jb_range(self):
        for version in ("6.00", "6.20", "6.50"):
            jb = self.pick(version)
            self.assertEqual(jb["id"], "y2jb", version)
            self.assertIn("YouTube", jb["name"])
            self.assertIn("Y2JB", jb["chain"])

    def test_elnino_range(self):
        for version in firmware.ELNINO_FIRMWARES:
            jb = self.pick(version)
            self.assertEqual(jb["id"], "elnino", version)
            self.assertIn("ElNino", jb["name"])
            self.assertIn("14", jb["note"])
            self.assertIn("ElKerninoStuff", jb["kstuff"])
            self.assertIn("nexHEN", jb["hen"])
            names = [t["name"] for t in jb["tools"]]
            self.assertIn("ElNino", names)
            self.assertIn("ElKerninoStuff", names)
            self.assertIn("nexHEN", names)

    def test_kraken_option_on_14_00_and_14_10_only(self):
        for version in ("14.00", "14.10"):
            jb = self.pick(version)
            self.assertTrue(jb["options"], version)
            self.assertIn("Kraken", jb["options"][0]["name"])
            self.assertIn("AniketosHEN", jb["hen"])
            self.assertTrue(any(t["name"] == "Kraken (Inkjet)" for t in jb["tools"]))
        for version in ("14.20", "14.22", "14.23", "14.40", "14.42"):
            jb = self.pick(version)
            self.assertEqual(jb["options"], [], version)
            self.assertNotIn("AniketosHEN", jb["hen"])

    def test_no_public_chain(self):
        for version in ("5.51", "6.60", "6.99"):
            self.assertEqual(self.pick(version)["id"], "none", version)
        self.assertIn("Y2JB", self.pick("6.60")["note"])
        self.assertEqual(self.pick("14.01")["id"], "none")
        self.assertIn("ElNino covers", self.pick("14.01")["note"])
        self.assertEqual(self.pick("14.50")["id"], "none")
        self.assertIn("newer", self.pick("14.50")["note"])
        self.assertEqual(self.pick("0.99")["id"], "unknown")
        self.assertEqual(self.pick("nonsense")["tools"], [])


class DetectTests(unittest.TestCase):
    def test_shsrv_banner_is_the_first_source(self):
        with mock.patch.object(firmware.shell, "banner", lambda cfg: BANNER), \
                mock.patch.object(firmware.monitor, "read", lambda cfg: {"online": True, "info": {"firmware": "13.40", "model": "CFI"}}):
            res = firmware.detect(CFG)
        self.assertEqual(res["version"], "13.40")
        self.assertEqual(res["full"], "13.40.001")
        self.assertEqual(res["source"], "shsrv")
        self.assertEqual(res["model"], "CFI-1216A")
        self.assertEqual(res["serial"], "F123456789")
        self.assertEqual(res["jailbreak"]["id"], "webkit")
        self.assertEqual(res["notes"], [])

    def test_ps5_exporter_is_the_fallback(self):
        def fail(cfg):
            raise shell.ShellError("shsrv is off")
        with mock.patch.object(firmware.shell, "banner", fail), \
                mock.patch.object(firmware.monitor, "read", lambda cfg: {"online": True, "info": {"firmware": "14.42", "model": "PS5 Pro"}}):
            res = firmware.detect(CFG)
        self.assertEqual(res["version"], "14.42")
        self.assertEqual(res["source"], "ps5-exporter")
        self.assertEqual(res["model"], "PS5 Pro")
        self.assertEqual(res["jailbreak"]["id"], "elnino")
        self.assertTrue(any("ps5-exporter" in note for note in res["notes"]))

    def test_a_different_version_from_the_exporter_is_noted(self):
        with mock.patch.object(firmware.shell, "banner", lambda cfg: BANNER), \
                mock.patch.object(firmware.monitor, "read", lambda cfg: {"online": True, "info": {"firmware": "13.41"}}):
            res = firmware.detect(CFG)
        self.assertEqual(res["version"], "13.40")
        self.assertTrue(any("13.41" in note for note in res["notes"]))

    def test_error_when_neither_source_answers(self):
        def fail(cfg):
            raise shell.ShellError("shsrv is off")
        with mock.patch.object(firmware.shell, "banner", fail), \
                mock.patch.object(firmware.monitor, "read", lambda cfg: {"online": False, "error": "offline"}):
            with self.assertRaises(firmware.FirmwareError) as ctx:
                firmware.detect(CFG)
        self.assertIn("Could not read the firmware version", str(ctx.exception))

    def test_banner_without_sw_line(self):
        with mock.patch.object(firmware.shell, "banner", lambda cfg: "Welcome to shsrv\nType 'help' for a list of commands"), \
                mock.patch.object(firmware.monitor, "read", lambda cfg: {"online": True, "info": {"systemVersion": "14.200.001"}}):
            res = firmware.detect(CFG)
        self.assertEqual(res["source"], "ps5-exporter")
        self.assertEqual(res["version"], "14.20")
        self.assertTrue(any("S/W" in note for note in res["notes"]))


class BannerReaderTests(unittest.TestCase):
    def test_banner_reads_until_the_prompt_and_strips_telnet(self):
        iac_will = bytes([shell.IAC, shell.WILL, 1])
        sock = FakeSocket([
            b"Welcome to shsrv\r\n" + iac_will + b"Model:   CFI-1216A\r\n",
            b"S/W:     13.400.001" + b"\r\n/$ ",
        ])
        with mock.patch.object(shell.socket, "create_connection", lambda *a, **k: sock):
            text = shell.banner(CFG, timeout=1.0)
        self.assertIn("S/W:     13.400.001", text)
        self.assertNotIn("Welcome to shsrv", "")
        self.assertEqual(firmware.parse_banner(text)["software"], "13.400.001")
        self.assertEqual(sock.sent, bytes([shell.IAC, shell.DONT, 1]))
        self.assertTrue(sock.closed)

    def test_banner_does_not_send_a_command(self):
        sock = FakeSocket([b"Model: X\r\nS/W: 14.420.001\r\n/$ "])
        with mock.patch.object(shell.socket, "create_connection", lambda *a, **k: sock):
            shell.banner(CFG, timeout=1.0)
        self.assertEqual(sock.sent, b"")


class SettingsToggleTests(unittest.TestCase):
    def test_autoload_package_is_a_saved_bool_setting(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(settings, "DATA_DIR", tmp.name), \
                mock.patch.object(settings, "CONFIG_PATH", os.path.join(tmp.name, "config.json")), \
                mock.patch.object(settings, "ensure_dirs", lambda: None):
            self.assertTrue(settings.load()["autoload_package"])
            saved = settings.save({"autoload_package": False})
            self.assertFalse(saved["autoload_package"])
            self.assertFalse(settings.load()["autoload_package"])
            self.assertFalse(settings.export_settings()["settings"]["autoload_package"])
            settings.save({"autoload_package": "on"})
            self.assertTrue(settings.load()["autoload_package"])


if __name__ == "__main__":
    unittest.main()
