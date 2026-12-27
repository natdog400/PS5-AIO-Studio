import os
import posixpath
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, henconfig, settings

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

ETAHEN = """; etaHEN settings
[Settings]
libhijacker_cheats = 0
PS5Debug = 0
FTP = 1
discord_rpc = 0
toolbox_auto_start = 1
Allow_data_in_sandbox = 1
DPI = 0
DPI_v2 = 0
Klog = 0
ALLOW_FTP_DEV_ACCESS = 0
StartOption = 0
Rest_Mode_Delay_Seconds = 0
Kstuff_shortcut_opt = 0
SomeFutureKey = 42
"""

ONION = """# OnionHEN configuration
[meta]
# schema_version identifies this config format.
schema_version=1

[toolbox]
# language controls the Toolbox UI language.
language=system

[startup]
open_after_load=none
show_thanks=true

[display]
force_120hz=false

[pkg]
search_paths=/data/OnionHEN/pkgs
quick_paths=/data/OnionHEN/pkgs,/data/pkg,/data,/data/downloads

[cooling]
fan_control=automatic
temperature_threshold_celsius=77

[overlay]
show_fps=true
"""


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}

    def add_file(self, path, data):
        path = posixpath.normpath(path)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return out

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def write_text(self, remote, text, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder for %s" % remote)
        self.files[remote] = str(text).encode("utf-8")

    def read_text(self, remote, missing_ok=False, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        return self.files[remote][:limit].decode("utf-8", "replace")


class TamperFTP(FakeFTP):
    """Read-back after the first write returns a different file."""

    def __init__(self):
        super().__init__()
        self.writes = 0

    def write_text(self, remote, text, ensure_parent=False):
        self.writes += 1
        super().write_text(remote, text, ensure_parent=ensure_parent)

    def read_text(self, remote, missing_ok=False, limit=512 * 1024):
        text = super().read_text(remote, missing_ok, limit)
        if text is not None and self.writes == 1:
            return text + "# tampered\n"
        return text


class BadFTP:
    def __enter__(self):
        raise ftpclient.FTPError("Cannot use the FTP server at 192.0.2.10:2121. Check the PS5 is on.")

    def __exit__(self, *exc):
        return False


def text_of(ftp, path):
    return ftp.files[posixpath.normpath(path)].decode("utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.backup_dir = os.path.join(self.temp.name, "backups")
        for key, value in (("DATA_DIR", self.temp.name), ("BACKUP_DIR", self.backup_dir)):
            patch = mock.patch.object(settings, key, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(settings, "ensure_dirs", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.ftp = self.make_ftp()
        self.patch_ftp(self.ftp)

    def make_ftp(self):
        return FakeFTP()

    def patch_ftp(self, ftp):
        patch = mock.patch.object(henconfig.ftpclient, "PS5FTP", lambda cfg, timeout=8: ftp)
        patch.start()
        self.addCleanup(patch.stop)

    def backups(self):
        folder = os.path.join(self.backup_dir, "henconfig")
        if not os.path.isdir(folder):
            return []
        return sorted(os.listdir(folder))


class EtahenTests(Base):
    def setUp(self):
        super().setUp()
        self.ftp.add_file("/data/etaHEN/config.ini", ETAHEN)

    def test_read_parses_known_and_unknown_keys(self):
        result = henconfig.read(CFG, "etahen")
        self.assertTrue(result["ok"])
        self.assertEqual(result["hen"], "etahen")
        self.assertEqual(result["path"], "/data/etaHEN/config.ini")
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(len(rows), 14)
        self.assertNotIn("; etaHEN settings", rows)
        self.assertEqual(rows["FTP"]["value"], "true")
        self.assertEqual(rows["FTP"]["kind"], "bool")
        self.assertEqual(rows["FTP"]["label"], "FTP server (port 1337)")
        self.assertTrue(rows["FTP"]["known"])
        self.assertEqual(rows["Klog"]["value"], "false")
        self.assertEqual(rows["StartOption"]["kind"], "choice")
        self.assertEqual([c["value"] for c in rows["StartOption"]["choices"]], ["0", "1", "2", "3", "4"])
        self.assertEqual(rows["StartOption"]["choices"][3]["label"], "Toolbox")
        self.assertEqual(rows["Rest_Mode_Delay_Seconds"]["kind"], "number")
        self.assertEqual(rows["Rest_Mode_Delay_Seconds"]["min"], 0)
        self.assertEqual(rows["Rest_Mode_Delay_Seconds"]["max"], 300)
        self.assertEqual(rows["SomeFutureKey"]["kind"], "number")
        self.assertFalse(rows["SomeFutureKey"]["known"])
        self.assertEqual(rows["SomeFutureKey"]["value"], "42")

    def test_save_one_key_changes_only_that_line_and_keeps_backup(self):
        result = henconfig.save(CFG, "etahen", {"FTP": False})
        self.assertTrue(result["ok"])
        self.assertEqual(result["saved"], 1)
        new_text = text_of(self.ftp, "/data/etaHEN/config.ini")
        expected = ETAHEN.replace("FTP = 1\n", "FTP = 0\n")
        self.assertEqual(new_text, expected)
        self.assertIn("; etaHEN settings", new_text)
        names = self.backups()
        self.assertEqual(len(names), 1)
        with open(os.path.join(self.backup_dir, "henconfig", names[0]), "r", encoding="utf-8", newline="") as f:
            self.assertEqual(f.read(), ETAHEN)
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(rows["FTP"]["value"], "false")
        self.assertEqual(result["path"], "/data/etaHEN/config.ini")
        self.assertIn("Saved 1 setting", result["message"])

    def test_save_start_option_and_number(self):
        result = henconfig.save(CFG, "etahen", {"StartOption": "3", "Rest_Mode_Delay_Seconds": 15})
        self.assertEqual(result["saved"], 2)
        text = text_of(self.ftp, "/data/etaHEN/config.ini")
        self.assertIn("StartOption = 3\n", text)
        self.assertIn("Rest_Mode_Delay_Seconds = 15\n", text)
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(rows["StartOption"]["value"], "3")
        self.assertEqual(rows["Rest_Mode_Delay_Seconds"]["value"], "15")

    def test_save_rejects_unknown_key_and_bad_values(self):
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.save(CFG, "etahen", {"NoSuchKey": True})
        self.assertIn("has no setting named NoSuchKey", str(ctx.exception))
        for changes, needle in (
            ({"FTP": "maybe"}, "true or false"),
            ({"StartOption": "9"}, "must be one of"),
            ({"Rest_Mode_Delay_Seconds": "abc"}, "whole number"),
            ({"Rest_Mode_Delay_Seconds": 900}, "between 0 and 300"),
        ):
            with self.assertRaises(henconfig.HenConfigError) as ctx:
                henconfig.save(CFG, "etahen", changes)
            self.assertIn(needle, str(ctx.exception))
        self.assertEqual(text_of(self.ftp, "/data/etaHEN/config.ini"), ETAHEN)
        self.assertEqual(self.backups(), [])

    def test_read_without_section_and_with_dotted_keys(self):
        self.ftp.add_file("/data/etaHEN/config.ini", "FTP = 1\nKlog = 0\n")
        rows = {row["key"]: row for row in henconfig.read(CFG, "etahen")["rows"]}
        self.assertEqual(rows["FTP"]["value"], "true")
        self.assertEqual(rows["Klog"]["value"], "false")
        result = henconfig.save(CFG, "etahen", {"Klog": True})
        self.assertEqual(text_of(self.ftp, "/data/etaHEN/config.ini"), "FTP = 1\nKlog = 1\n")
        self.assertEqual(result["saved"], 1)

        self.ftp.add_file("/data/etaHEN/config.ini", "Settings.FTP = 1\r\nSettings.Klog = 0")
        rows = {row["key"]: row for row in henconfig.read(CFG, "etahen")["rows"]}
        self.assertEqual(rows["FTP"]["value"], "true")
        henconfig.save(CFG, "etahen", {"FTP": False})
        self.assertEqual(text_of(self.ftp, "/data/etaHEN/config.ini"), "Settings.FTP = 0\r\nSettings.Klog = 0")

    def test_crlf_and_no_trailing_newline_are_kept(self):
        raw = "FTP = 1\r\nKlog = 0"
        self.ftp.add_file("/data/etaHEN/config.ini", raw)
        henconfig.save(CFG, "etahen", {"FTP": False})
        self.assertEqual(text_of(self.ftp, "/data/etaHEN/config.ini"), "FTP = 0\r\nKlog = 0")
        self.assertEqual(self.ftp.files["/data/etaHEN/config.ini"], b"FTP = 0\r\nKlog = 0")
        self.assertEqual(self.ftp.files["/data/etaHEN/config.ini"].count(b"\r\n"), 1)

    def test_no_changes_returns_without_write_or_backup(self):
        result = henconfig.save(CFG, "etahen", {"FTP": True})
        self.assertTrue(result["ok"])
        self.assertEqual(result["saved"], 0)
        self.assertFalse(result["changed"])
        self.assertEqual(text_of(self.ftp, "/data/etaHEN/config.ini"), ETAHEN)
        self.assertEqual(self.backups(), [])
        result = henconfig.save(CFG, "etahen", {})
        self.assertEqual(result["saved"], 0)

    def test_read_missing_file_error(self):
        self.ftp.files.clear()
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.read(CFG, "etahen")
        self.assertIn("/data/etaHEN/config.ini", str(ctx.exception))
        self.assertIn("etaHEN", str(ctx.exception))

    def test_bad_hen_id(self):
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.read(CFG, "goldhen")
        self.assertIn("Unknown HEN", str(ctx.exception))

    def test_save_rolls_back_on_readback_mismatch(self):
        tamper = TamperFTP()
        tamper.add_file("/data/etaHEN/config.ini", ETAHEN)
        self.patch_ftp(tamper)
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.save(CFG, "etahen", {"FTP": False})
        self.assertIn("do not match", str(ctx.exception))
        self.assertIn("put back", str(ctx.exception))
        self.assertEqual(text_of(tamper, "/data/etaHEN/config.ini"), ETAHEN)

    def test_ftp_error_is_wrapped(self):
        self.patch_ftp(BadFTP())
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.read(CFG, "etahen")
        self.assertIn("Cannot use the FTP server", str(ctx.exception))


class OnionhenTests(Base):
    def setUp(self):
        super().setUp()
        self.ftp.add_file("/data/OnionHEN/config.ini", ONION)

    def test_read_parses_sections_and_known_rows(self):
        result = henconfig.read(CFG, "onionhen")
        self.assertEqual(result["path"], "/data/OnionHEN/config.ini")
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(rows["meta.schema_version"]["kind"], "text")
        lang = rows["toolbox.language"]
        self.assertEqual(lang["kind"], "choice")
        self.assertEqual(lang["value"], "system")
        self.assertEqual(lang["section"], "toolbox")
        self.assertIn("pt-BR", [c["value"] for c in lang["choices"]])
        self.assertEqual(lang["choices"][0], {"value": "system", "label": "system"})
        self.assertEqual(rows["startup.show_thanks"]["kind"], "bool")
        self.assertEqual(rows["startup.show_thanks"]["value"], "true")
        self.assertEqual(rows["display.force_120hz"]["value"], "false")
        self.assertEqual(rows["pkg.search_paths"]["kind"], "text")
        self.assertEqual(rows["pkg.search_paths"]["value"], "/data/OnionHEN/pkgs")
        self.assertEqual(rows["cooling.temperature_threshold_celsius"]["kind"], "number")
        self.assertEqual(rows["cooling.temperature_threshold_celsius"]["max"], 100)
        self.assertEqual(rows["overlay.show_fps"]["value"], "true")

    def test_save_edits_only_changed_lines(self):
        result = henconfig.save(CFG, "onionhen", {
            "toolbox.language": "de",
            "startup.show_thanks": False,
            "display.force_120hz": True,
            "pkg.search_paths": "/data/pkgs",
        })
        self.assertEqual(result["saved"], 4)
        text = text_of(self.ftp, "/data/OnionHEN/config.ini")
        expected = (ONION
                    .replace("language=system", "language=de")
                    .replace("show_thanks=true", "show_thanks=false")
                    .replace("force_120hz=false", "force_120hz=true")
                    .replace("search_paths=/data/OnionHEN/pkgs\n", "search_paths=/data/pkgs\n"))
        self.assertEqual(text, expected)
        self.assertIn("# language controls the Toolbox UI language.", text)
        self.assertEqual(len(self.backups()), 1)
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(rows["startup.show_thanks"]["value"], "false")
        self.assertIn("OnionHEN", result["message"])

    def test_save_rejects_bad_values_and_unknown_keys(self):
        for changes, needle in (
            ({"toolbox.language": "xx"}, "must be one of"),
            ({"startup.show_thanks": "maybe"}, "true or false"),
            ({"toolbox.nope": "1"}, "has no setting named toolbox.nope"),
            ({"language": "de"}, "section.key"),
            ({"cooling.temperature_threshold_celsius": 101}, "between 0 and 100"),
        ):
            with self.assertRaises(henconfig.HenConfigError) as ctx:
                henconfig.save(CFG, "onionhen", changes)
            self.assertIn(needle, str(ctx.exception))
        self.assertEqual(text_of(self.ftp, "/data/OnionHEN/config.ini"), ONION)
        self.assertEqual(self.backups(), [])

    def test_alt_path_fallback(self):
        self.ftp.files.clear()
        alt = "/user/data/OnionHEN/config.ini"
        self.ftp.add_file(alt, ONION)
        result = henconfig.read(CFG, "onionhen")
        self.assertEqual(result["path"], alt)
        saved = henconfig.save(CFG, "onionhen", {"toolbox.language": "fr"})
        self.assertEqual(saved["path"], alt)
        self.assertIn("language=fr", text_of(self.ftp, alt))
        self.assertNotIn("/data/OnionHEN/config.ini", self.ftp.files)

    def test_missing_all_paths(self):
        self.ftp.files.clear()
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.read(CFG, "onionhen")
        message = str(ctx.exception)
        self.assertIn("OnionHEN", message)
        self.assertIn("/data/OnionHEN/config.ini", message)

    def test_crlf_no_trailing_newline_and_unknown_keys(self):
        raw = "[toolbox]\r\nlanguage=system\r\n[future]\r\nnew_key=nope"
        self.ftp.add_file("/data/OnionHEN/config.ini", raw)
        rows = {row["key"]: row for row in henconfig.read(CFG, "onionhen")["rows"]}
        self.assertEqual(rows["future.new_key"]["kind"], "text")
        self.assertFalse(rows["future.new_key"]["known"])
        henconfig.save(CFG, "onionhen", {"toolbox.language": "en", "future.new_key": "yes"})
        self.assertEqual(text_of(self.ftp, "/data/OnionHEN/config.ini"), raw.replace("language=system", "language=en").replace("new_key=nope", "new_key=yes"))

    def test_top_level_dotted_key(self):
        self.ftp.add_file("/data/OnionHEN/config.ini", "logging.level=debug\n")
        rows = {row["key"]: row for row in henconfig.read(CFG, "onionhen")["rows"]}
        self.assertEqual(rows["logging.level"]["kind"], "choice")
        self.assertEqual(rows["logging.level"]["value"], "debug")
        henconfig.save(CFG, "onionhen", {"logging.level": "warn"})
        self.assertEqual(text_of(self.ftp, "/data/OnionHEN/config.ini"), "logging.level=warn\n")


class PluginTests(Base):
    def test_etahen_plugins_and_game_plugins(self):
        self.ftp.add_file("/data/etaHEN/plugins/ptcheat.sprx", b"x" * 10)
        self.ftp.add_file("/data/etaHEN/game_plugins/top.elf", b"y" * 5)
        self.ftp.add_file("/data/etaHEN/game_plugins/PPSA00001/game.prx", b"z" * 7)
        result = henconfig.plugins(CFG, "etahen")
        self.assertTrue(result["ok"])
        folders = {item["path"]: item for item in result["folders"]}
        main = folders["/data/etaHEN/plugins"]
        self.assertTrue(main["exists"])
        self.assertEqual([(f["name"], f["size"], f["folder"]) for f in main["files"]],
                         [("ptcheat.sprx", 10, "/data/etaHEN/plugins")])
        games = folders["/data/etaHEN/game_plugins"]
        self.assertEqual(games["subfolders"][0]["name"], "PPSA00001")
        names = sorted((f["name"], f["folder"]) for f in games["files"])
        self.assertIn(("top.elf", "/data/etaHEN/game_plugins"), names)
        self.assertIn(("game.prx", "/data/etaHEN/game_plugins/PPSA00001"), names)
        self.assertEqual(len(result["files"]), 3)

    def test_missing_plugin_folder_is_reported(self):
        result = henconfig.plugins(CFG, "etahen")
        self.assertEqual([item["exists"] for item in result["folders"]], [False, False])
        self.assertEqual(result["files"], [])

    def test_onionhen_plugins_lists_main_folder(self):
        self.ftp.add_file("/data/OnionHEN/plugins/FTPS00001.elf", b"f" * 3)
        result = henconfig.plugins(CFG, "onionhen")
        self.assertEqual(len(result["folders"]), 1)
        folder = result["folders"][0]
        self.assertEqual(folder["path"], "/data/OnionHEN/plugins")
        self.assertTrue(folder["exists"])
        self.assertEqual(folder["files"][0]["name"], "FTPS00001.elf")
        self.assertEqual(folder["files"][0]["size"], 3)

    def test_plugins_bad_hen_and_ftp_error(self):
        with self.assertRaises(henconfig.HenConfigError):
            henconfig.plugins(CFG, "onion")
        self.patch_ftp(BadFTP())
        with self.assertRaises(henconfig.HenConfigError) as ctx:
            henconfig.plugins(CFG, "etahen")
        self.assertIn("Cannot use the FTP server", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
