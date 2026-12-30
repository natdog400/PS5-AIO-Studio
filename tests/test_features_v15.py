"""Tests for payload notes, saved-payload start, HEN auto-detect, nexHEN options/plugins and hex view."""

import hashlib
import http.client
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import unittest
import urllib.error
from unittest import mock

from ps5link import ftpclient, guidemeta, hens, hexview, linkcheck, nexhen, payloadmeta, payloads, services, settings, store


class FakeFTP:
    def __init__(self, files=None, folders=None):
        self.files = dict(files or {})
        self.folders = dict(folders or {})
        self.writes = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read_text(self, path, missing_ok=False, limit=512 * 1024):
        if path not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("550 %s: no such file." % path)
        data = self.files[path]
        return (data.decode("utf-8", "replace") if isinstance(data, bytes) else data)[:limit]

    def write_text(self, path, text, ensure_parent=False):
        self.files[path] = text
        self.writes.append(path)

    def listdir(self, path):
        if path not in self.folders:
            raise ftpclient.FTPError("550 %s: no such folder." % path)
        return list(self.folders[path])

    def download_bytes(self, path, limit=512 * 1024):
        if path not in self.files:
            raise ftpclient.FTPError("550 %s: no such file." % path)
        data = self.files[path]
        if isinstance(data, str):
            data = data.encode("utf-8")
        return data[:limit]


class HexViewTest(unittest.TestCase):
    def test_rows_and_text_show_offsets_hex_and_ascii(self):
        data = b"ELF\x00hello!"
        rows = hexview.rows(data, base=16)
        self.assertEqual(rows[0]["offset"], 16)
        self.assertEqual(rows[0]["hex"], "45 4c 46 00 68 65 6c 6c 6f 21")
        self.assertEqual(rows[0]["ascii"], "ELF.hello!")
        text = hexview.text(b"AB")
        self.assertIn("00000000  41 42", text)
        self.assertIn("|AB|", text)
        self.assertEqual(hexview.rows(b""), [])


class PayloadMetaTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="payload_meta_test_")
        self.old_data = settings.DATA_DIR
        settings.DATA_DIR = self.work

    def tearDown(self):
        settings.DATA_DIR = self.old_data
        shutil.rmtree(self.work, ignore_errors=True)

    def test_tags_favorite_last_sent_and_remove(self):
        meta = payloadmeta.update("a.elf", tags="game, tool, Game, , #Tag with spaces  ", favorite=True)
        self.assertEqual(meta["tags"], ["game", "tool", "Tag with spaces"])
        self.assertTrue(meta["favorite"])
        files = payloadmeta.annotate([{"name": "a.elf"}, {"name": "b.elf"}])
        self.assertEqual(files[0]["tags"], ["game", "tool", "Tag with spaces"])
        self.assertTrue(files[0]["favorite"])
        self.assertEqual(files[1]["tags"], [])
        self.assertFalse(files[1]["favorite"])
        sent = payloadmeta.mark_sent("a.elf")
        self.assertTrue(len(sent["last_sent"]) >= 10)
        self.assertEqual(payloadmeta.annotate([{"name": "a.elf"}])[0]["last_sent"], sent["last_sent"])
        payloadmeta.update("a.elf", favorite=False)
        self.assertFalse(payloadmeta.annotate([{"name": "a.elf"}])[0]["favorite"])
        payloadmeta.remove("a.elf")
        self.assertEqual(payloadmeta.annotate([{"name": "a.elf"}])[0]["tags"], [])
        self.assertEqual(payloadmeta.annotate([{"name": "a.elf"}])[0]["last_sent"], "")

    def test_tag_limits_and_bad_name(self):
        tags = payloadmeta._clean_tags(["t%d" % i for i in range(20)])
        self.assertEqual(len(tags), payloadmeta.MAX_TAGS)
        long_tag = payloadmeta._clean_tags(["x" * 80])[0]
        self.assertEqual(len(long_tag), payloadmeta.MAX_TAG_LEN)
        with self.assertRaises(ValueError):
            payloadmeta.update("", favorite=True)


class NexhenOptionsTest(unittest.TestCase):
    def make_ftp(self):
        text = (
            "; top comment\n[services]\nftpsrv = true\nshsrv = true ; keep comment?\n\n"
            "[overlay]\nenable = false\n; overlay comment\nfps = false\ncustom.key = keep\n\n"
            "[general]\nfan.target = 0\n"
        )
        return FakeFTP(files={nexhen.CONFIG_INI: text})

    def test_get_options_uses_docs_defaults(self):
        ftp = self.make_ftp()
        with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            data = nexhen.get_options({"host": "192.0.2.18"})
        opts = data["options"]
        self.assertTrue(opts["overlay"]["frame_time"])
        self.assertFalse(opts["overlay"]["enable"])
        self.assertEqual(opts["text_size"], 1)
        self.assertEqual(opts["fan_target"], 0)
        self.assertEqual(opts["datetime"], {"source": 0, "auto": 0})

    def test_save_options_keeps_comments_and_unknown_keys(self):
        ftp = self.make_ftp()
        with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            res = nexhen.save_options({"host": "192.0.2.18"}, {
                "overlay": {"enable": True, "fps": True},
                "temperatures": {"cpu": True, "soc": False, "fahrenheit": False},
                "position": {"bottom": True, "center": True, "right": False},
                "text_size": 2,
                "fan_target": 70,
                "general": {"mounts.external": True},
                "datetime": {"source": 1, "auto": 1},
            })
        new_text = ftp.files[nexhen.CONFIG_INI]
        self.assertIn("; top comment", new_text)
        self.assertIn("; overlay comment", new_text)
        self.assertIn("custom.key = keep", new_text)
        self.assertIn("enable = true", new_text)
        self.assertIn("fan.target = 70", new_text)
        self.assertIn("[overlay.temperatures]", new_text)
        self.assertIn("cpu = true", new_text)
        self.assertIn("bottom = true", new_text)
        self.assertIn("center = true", new_text)
        self.assertIn("mounts.external = true", new_text)
        self.assertIn("datetime.source = 1", new_text)
        self.assertTrue(res["ok"])
        self.assertTrue(res["options"]["overlay"]["enable"])
        self.assertEqual(res["options"]["fan_target"], 70)
        self.assertEqual(res["options"]["text_size"], 2)
        self.assertEqual(res["options"]["position"], {"bottom": True, "center": True, "right": False})

    def test_options_keep_live_values_91_and_cheat_source_2(self):
        ftp = FakeFTP(files={nexhen.CONFIG_INI: "[general]\nfan.target = 91\ncheats.source = 2\n"})
        with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            opts = nexhen.get_options({"host": "192.0.2.18"})["options"]
            self.assertEqual(opts["fan_target"], 91)
            self.assertEqual(opts["cheats_source"], 2)
            res = nexhen.save_options({"host": "192.0.2.18"}, {"fan_target": 91, "cheats_source": 2})
        self.assertFalse(res["changed"])
        self.assertEqual(ftp.writes, [])

    def test_save_options_rejects_bad_values(self):
        cases = [
            {"fan_target": 101},
            {"fan_target": -1},
            {"cheats_source": 3},
            {"text_size": 3},
            {"overlay": {"enable": "maybe"}},
            {"position": {"center": True, "right": True}},
            {"bogus": True},
            {"datetime": {"bogus": 1}},
            {},
        ]
        for body in cases:
            ftp = self.make_ftp()
            with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
                with self.assertRaises(nexhen.NexhenError):
                    nexhen.save_options({"host": "192.0.2.18"}, body)
            self.assertEqual(ftp.writes, [])


class NexhenPluginsTest(unittest.TestCase):
    def make_ftp(self):
        files = {
            nexhen.PLUGINS_INI: "; my plugins\n[DEFAULT]\n/data/nexHEN/plugins/a.prx?autoload\n[CUSA00001]\n/data/nexHEN/plugins/b.elf\n",
        }
        folders = {
            nexhen.PLUGINS_DIR: [
                {"name": "a.prx", "path": "/data/nexHEN/plugins/a.prx", "dir": False, "size": 10},
                {"name": "b.elf", "path": "/data/nexHEN/plugins/b.elf", "dir": False, "size": 20},
                {"name": "notes.txt", "path": "/data/nexHEN/plugins/notes.txt", "dir": False, "size": 5},
            ],
        }
        return FakeFTP(files=files, folders=folders)

    def test_list_plugins_reads_rules_and_files(self):
        ftp = self.make_ftp()
        with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            data = nexhen.list_plugins({"host": "192.0.2.18"})
        self.assertEqual([f["name"] for f in data["files"]], ["a.prx", "b.elf"])
        self.assertEqual(len(data["entries"]), 2)
        self.assertEqual(data["entries"][0], {
            "section": "DEFAULT", "path": "/data/nexHEN/plugins/a.prx", "name": "a.prx",
            "autoload": True, "present": True,
        })
        self.assertEqual(data["entries"][1]["section"], "CUSA00001")
        self.assertFalse(data["entries"][1]["autoload"])

    def test_save_plugins_groups_sections_and_dedupes(self):
        ftp = self.make_ftp()
        with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            res = nexhen.save_plugins({"host": "192.0.2.18"}, [
                {"section": "default", "path": "/data/nexHEN/plugins/a.prx", "autoload": True},
                {"section": "CUSA00001", "path": "/data/nexHEN/plugins/b.elf", "autoload": False},
                {"section": "DEFAULT", "path": "/data/nexHEN/plugins/a.prx", "autoload": False},
            ])
        self.assertEqual(len(res["entries"]), 2)
        text = ftp.files[nexhen.PLUGINS_INI]
        self.assertIn("; my plugins", text)
        self.assertIn("[DEFAULT]\n/data/nexHEN/plugins/a.prx?autoload", text)
        self.assertIn("[CUSA00001]\n/data/nexHEN/plugins/b.elf", text)

    def test_bad_plugin_rules_are_refused(self):
        bad = [
            [{"section": "bad section", "path": "/data/nexHEN/plugins/a.prx"}],
            [{"section": "DEFAULT", "path": "relative/a.prx"}],
            [{"section": "DEFAULT", "path": "/data/nexHEN/plugins/../a.prx"}],
            [{"section": "DEFAULT", "path": "/data/nexHEN/plugins/a.txt"}],
            [{"section": "DEFAULT", "path": "C:\\a.prx"}],
            "nope",
        ]
        for entries in bad:
            ftp = self.make_ftp()
            with mock.patch.object(nexhen.ftpclient, "PS5FTP", lambda *a, **k: ftp):
                with self.assertRaises(nexhen.NexhenError):
                    nexhen.save_plugins({"host": "192.0.2.18"}, entries)
            self.assertEqual(ftp.writes, [])


class PayloadStartTest(unittest.TestCase):
    def test_start_saved_reads_from_nexhen_payloads_and_sends(self):
        ftp = FakeFTP(
            files={"/data/nexHEN/payloads/tool.elf": b"\x7fELFdata"},
            folders={"/data/nexHEN/payloads": [
                {"name": "tool.elf", "path": "/data/nexHEN/payloads/tool.elf", "dir": False, "size": 8},
                {"name": "other.txt", "path": "/data/nexHEN/payloads/other.txt", "dir": False, "size": 2},
            ]},
        )
        sent = []
        with mock.patch.object(payloads.ftpclient, "PS5FTP", lambda *a, **k: ftp), \
                mock.patch.object(payloads, "send", lambda cfg, data: sent.append(data)):
            out = payloads.start_saved({"host": "192.0.2.18"}, "tool.elf")
        self.assertEqual(out["name"], "tool.elf")
        self.assertEqual(out["size"], 8)
        self.assertEqual(sent, [b"\x7fELFdata"])

    def test_start_saved_refuses_bad_names_missing_and_large(self):
        ftp = FakeFTP(folders={"/data/nexHEN/payloads": [
            {"name": "big.elf", "path": "/data/nexHEN/payloads/big.elf", "dir": False,
             "size": payloads.REMOTE_MAX_BYTES + 1},
        ]})
        for name in ("../x.elf", "a/b.elf", "", "tool.txt"):
            with self.assertRaises(payloads.PayloadError):
                payloads.start_saved({"host": "192.0.2.18"}, name)
        with mock.patch.object(payloads.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            with self.assertRaises(payloads.PayloadError):
                payloads.start_saved({"host": "192.0.2.18"}, "missing.elf")
            with self.assertRaises(payloads.PayloadError):
                payloads.start_saved({"host": "192.0.2.18"}, "big.elf")


class HensTest(unittest.TestCase):
    def test_running_hen_ids(self):
        self.assertEqual(hens.running_hen_ids(["nexHEN", "kstuff-ng"]), ["nexhen"])
        self.assertEqual(hens.running_hen_ids(["etaHEN"]), ["etahen"])
        self.assertEqual(hens.running_hen_ids(["OnionHEN"]), ["onionhen"])
        self.assertEqual(hens.running_hen_ids(["kstuff"]), [])

    def test_detect_reads_processes_and_configs(self):
        ftp = FakeFTP(files={
            "/data/nexHEN/config.ini": "[services]\n",
            "/data/etaHEN/config.ini": "[Settings]\n",
        })
        with mock.patch.object(services, "detect_payloads", return_value={
            "ok": True, "error": "", "payloads": [], "hen": ["etaHEN"], "kstuff": [],
        }), mock.patch.object(hens.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            data = hens.detect({"host": "192.0.2.18"})
        by_id = {h["id"]: h for h in data["detected"]}
        self.assertEqual(data["running_ids"], ["etahen"])
        self.assertTrue(by_id["etahen"]["running"])
        self.assertFalse(by_id["etahen"]["supported"])
        self.assertTrue(by_id["nexhen"]["config"])
        self.assertFalse(by_id["nexhen"]["running"])
        self.assertTrue(by_id["nexhen"]["supported"])
        self.assertEqual(by_id["onionhen"]["config"], False)
        self.assertEqual(data["supported"], ["nexhen"])

    def test_detect_handles_shell_and_ftp_errors(self):
        class BadFTP:
            def __enter__(self):
                raise ftpclient.FTPError("Cannot reach FTP.")

            def __exit__(self, exc_type, exc, tb):
                return False

        with mock.patch.object(services, "detect_payloads", return_value={
            "ok": False, "error": "shell off", "payloads": [], "hen": [], "kstuff": [],
        }), mock.patch.object(hens.ftpclient, "PS5FTP", lambda *a, **k: BadFTP()):
            data = hens.detect({"host": ""})
        self.assertFalse(data["shell_ok"])
        self.assertIn("shell off", data["shell_error"])
        self.assertIn("Cannot reach FTP", data["ftp_error"])
        self.assertIsNone(data["detected"][0]["config"])

    def test_detect_reports_restart_ready_from_the_pc_library(self):
        ftp = FakeFTP(files={"/data/nexHEN/config.ini": "[services]\n"})
        payloads_ok = {"ok": True, "error": "", "payloads": [], "hen": ["nexHEN"], "kstuff": []}
        with mock.patch.object(services, "detect_payloads", return_value=payloads_ok), \
                mock.patch.object(hens.ftpclient, "PS5FTP", lambda *a, **k: ftp):
            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch.object(hens.settings, "LIB_DIR", tmp):
                    missing = hens.detect({"host": "192.0.2.18"})
                self.assertEqual(missing["restart_file"], "nexHEN-PS5.elf")
                self.assertFalse(missing["restart_ready"])
                # A folder with the same name is not a payload file.
                os.mkdir(os.path.join(tmp, "nexHEN-PS5.elf"))
                with mock.patch.object(hens.settings, "LIB_DIR", tmp):
                    folder = hens.detect({"host": "192.0.2.18"})
                self.assertFalse(folder["restart_ready"])
                os.rmdir(os.path.join(tmp, "nexHEN-PS5.elf"))
                # A different letter case still counts.
                with open(os.path.join(tmp, "nexhen-ps5.ELF"), "wb") as f:
                    f.write(b"\x7fELF")
                with mock.patch.object(hens.settings, "LIB_DIR", tmp):
                    found = hens.detect({"host": "192.0.2.18"})
                self.assertTrue(found["restart_ready"])
                self.assertEqual(found["restart_file"], "nexHEN-PS5.elf")

    def test_active_offender_only_for_other_hen(self):
        with mock.patch.object(services, "detect_payloads", return_value={
            "ok": True, "hen": ["etaHEN"],
        }):
            self.assertEqual(hens.active_offender({"host": "192.0.2.18"}), "etaHEN")
        with mock.patch.object(services, "detect_payloads", return_value={
            "ok": True, "hen": ["nexHEN"],
        }):
            self.assertEqual(hens.active_offender({"host": "192.0.2.18"}), "")
        with mock.patch.object(services, "detect_payloads", return_value={
            "ok": False, "hen": [],
        }):
            self.assertEqual(hens.active_offender({"host": "192.0.2.18"}), "")

    def test_restart_nexhen_sends_library_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "nexHEN-PS5.elf"), "wb") as f:
                f.write(b"\x7fELFnexhen")
            sent = []
            with mock.patch.object(services, "detect_payloads", return_value={
                    "ok": True, "hen": ["nexHEN"], "payloads": [], "kstuff": []}), \
                    mock.patch.object(hens.settings, "LIB_DIR", tmp), \
                    mock.patch.object(hens.payloads, "send", lambda cfg, data: sent.append(data)):
                out = hens.restart({"host": "192.0.2.18"})
        self.assertEqual(out["hen"], "nexhen")
        self.assertEqual(out["name"], "nexHEN-PS5.elf")
        self.assertEqual(out["size"], len(b"\x7fELFnexhen"))
        self.assertEqual(sent, [b"\x7fELFnexhen"])
        self.assertIn("30 seconds", out["message"])

    def test_restart_refuses_other_hens_no_hen_shell_off_and_missing_file(self):
        with mock.patch.object(services, "detect_payloads", return_value={"ok": True, "hen": ["etaHEN"]}):
            with self.assertRaises(hens.HensError) as ctx:
                hens.restart({"host": "192.0.2.18"})
            self.assertIn("etaHEN", str(ctx.exception))
            self.assertIn("Only nexHEN", str(ctx.exception))
        with mock.patch.object(services, "detect_payloads", return_value={"ok": True, "hen": ["nexHEN", "etaHEN"]}):
            with self.assertRaises(hens.HensError) as ctx:
                hens.restart({"host": "192.0.2.18"})
            self.assertIn("running alone", str(ctx.exception))
        with mock.patch.object(services, "detect_payloads", return_value={"ok": True, "hen": []}):
            with self.assertRaises(hens.HensError) as ctx:
                hens.restart({"host": "192.0.2.18"})
            self.assertIn("No running HEN", str(ctx.exception))
        with mock.patch.object(services, "detect_payloads", return_value={"ok": False, "error": "shell off", "hen": []}):
            with self.assertRaises(hens.HensError) as ctx:
                hens.restart({"host": "192.0.2.18"})
            self.assertIn("shell off", str(ctx.exception))
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(services, "detect_payloads", return_value={"ok": True, "hen": ["nexHEN"]}), \
                mock.patch.object(hens.settings, "LIB_DIR", tmp):
            with self.assertRaises(hens.HensError) as ctx:
                hens.restart({"host": "192.0.2.18"})
            self.assertIn("nexHEN-PS5.elf", str(ctx.exception))

    def test_nexhen_write_guard_refuses_when_other_hen_runs(self):
        import app
        fake = object()
        with mock.patch.object(app.hens, "active_offender", return_value="etaHEN"):
            with self.assertRaises(app.ApiError) as ctx:
                app.Handler._nexhen_write_guard(fake, {"host": "192.0.2.18"})
            self.assertEqual(ctx.exception.code, 409)
            self.assertIn("etaHEN", str(ctx.exception))
        with mock.patch.object(app.hens, "active_offender", return_value=""):
            self.assertIsNone(app.Handler._nexhen_write_guard(fake, {"host": "192.0.2.18"}))


class StoreBatchTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="store_batch_test_")
        self.old_data = settings.DATA_DIR
        self.old_custom = store.CUSTOM_CATALOG_PATH
        self.old_catalog = store.CATALOG_PATH
        settings.DATA_DIR = self.work
        store.CUSTOM_CATALOG_PATH = os.path.join(self.work, "custom_catalog.json")
        store.CATALOG_PATH = os.path.join(self.work, "catalog.json")
        with open(store.CATALOG_PATH, "w", encoding="utf-8") as f:
            json.dump({"items": [{"id": "builtin-demo", "name": "Built in", "repo": "owner/builtin"}]}, f)

    def tearDown(self):
        settings.DATA_DIR = self.old_data
        store.CUSTOM_CATALOG_PATH = self.old_custom
        store.CATALOG_PATH = self.old_catalog
        shutil.rmtree(self.work, ignore_errors=True)

    def test_export_import_roundtrip_and_replace(self):
        item = store.save_custom_item({
            "name": "My Tool", "repo": "https://github.com/Owner/Tool", "asset": r"\.elf$",
            "install_dir": "/data/nexHEN/payloads", "description": "hello",
        })
        self.assertEqual(item["id"], "my-tool")
        exported = store.export_custom_items()
        self.assertEqual(exported["version"], 1)
        self.assertEqual(exported["items"][0]["repo"], "Owner/Tool")
        os.remove(store.CUSTOM_CATALOG_PATH)
        result = store.import_custom_items(exported)
        self.assertEqual((result["imported"], result["updated"], result["skipped"]), (1, 0, 0))
        self.assertEqual(store.export_custom_items()["items"][0]["name"], "My Tool")
        changed = {"version": 1, "items": [dict(exported["items"][0], description="changed")]}
        skipped = store.import_custom_items(changed, replace=False)
        self.assertEqual(skipped["skipped"], 1)
        self.assertEqual(store.export_custom_items()["items"][0]["description"], "hello")
        updated = store.import_custom_items(changed, replace=True)
        self.assertEqual(updated["updated"], 1)
        self.assertEqual(store.export_custom_items()["items"][0]["description"], "changed")

    def test_import_single_item_errors_and_builtin_protection(self):
        result = store.import_custom_items({"id": "shared-one", "name": "Shared", "repo": "owner/shared"})
        self.assertEqual(result["imported"], 1)
        self.assertEqual(store.export_custom_items()["items"][0]["id"], "shared-one")
        bad = store.import_custom_items({"items": [
            {"id": "builtin-demo", "name": "Fake builtin", "repo": "owner/fake"},
            {"name": "Bad repo", "repo": "not a repo"},
            {"name": "No repo"},
            "not an object",
            {"name": "Good", "repo": "owner/good"},
        ]})
        self.assertEqual(result["imported"], 1)
        self.assertEqual(bad["imported"], 1)
        self.assertEqual(len(bad["errors"]), 4)
        self.assertEqual(len(store.export_custom_items()["items"]), 2)
        with self.assertRaises(store.StoreError):
            store.import_custom_items({"nope": 1})

    def test_parse_release_keeps_notes_and_digest(self):
        item = {"id": "demo", "repo": "owner/demo", "asset": r"\.elf$"}
        entry = store._parse_release(item, {
            "tag_name": "v1.0", "name": "One", "body": "## Changes\n- Faster\n",
            "assets": [{
                "name": "demo.elf", "browser_download_url": "https://example.com/demo.elf",
                "size": 12, "digest": "sha256:" + "b" * 64,
            }],
        })
        self.assertEqual(entry["notes"], "## Changes\n- Faster")
        self.assertEqual(entry["asset"]["notes"], "## Changes\n- Faster")
        self.assertEqual(entry["asset"]["sha256"], "b" * 64)
        plain = store._parse_release(item, {
            "tag_name": "v0.9", "assets": [{"name": "demo.elf", "browser_download_url": "https://example.com/demo.elf"}],
        })
        self.assertEqual(plain["notes"], "")
        self.assertEqual(plain["asset"]["notes"], "")
        self.assertNotIn("sha256", plain["asset"])

    def test_pinned_checksum_mismatch_keeps_existing_local_copy(self):
        import app
        base = os.path.join(self.work, "dirs")
        os.makedirs(base)
        names = ("TMP_DIR", "LIB_DIR", "CACHE_DIR", "APPS_DIR", "BACKUP_DIR", "AUTOLOADER_DIR", "DUMPS_DIR", "LOGS_DIR", "SAVES_DIR")
        old = {name: getattr(settings, name) for name in names}
        for name in names:
            setattr(settings, name, os.path.join(base, name.lower()))

        class FakeHandler:
            def remove_quietly(self, path):
                try:
                    os.remove(path)
                except OSError:
                    pass

        def download(data):
            def run(rel, tmp):
                with open(tmp, "wb") as f:
                    f.write(data)
            return run

        item = {"id": "demo", "name": "Demo", "repo": "o/r", "asset": r"\.elf$", "kind": "elf", "install_dir": "/data/nexHEN/payloads"}
        bad_release = {"tag": "v1.0", "name": "demo.elf", "url": "https://example.com/demo.elf", "size": 3, "sha256": "a" * 64}
        saved = os.path.join(settings.LIB_DIR, "demo.elf")
        try:
            os.makedirs(settings.LIB_DIR, exist_ok=True)
            with open(saved, "wb") as f:
                f.write(b"old local copy")
            with mock.patch.object(store, "get_item", return_value=item), \
                    mock.patch.object(store, "latest_release", return_value=bad_release), \
                    mock.patch.object(store, "download_asset", side_effect=download(b"bad")), \
                    mock.patch.object(app.history, "add"):
                with self.assertRaises(app.ApiError) as ctx:
                    app.Handler.store_install(FakeHandler(), "demo", mode="library")
            self.assertEqual(ctx.exception.code, 502)
            self.assertIn("SHA-256", str(ctx.exception))
            with open(saved, "rb") as f:
                self.assertEqual(f.read(), b"old local copy")
            self.assertEqual(os.listdir(settings.TMP_DIR), [])

            good = b"good"
            good_release = dict(bad_release, sha256=hashlib.sha256(good).hexdigest())
            with mock.patch.object(store, "get_item", return_value=item), \
                    mock.patch.object(store, "latest_release", return_value=good_release), \
                    mock.patch.object(store, "download_asset", side_effect=download(good)), \
                    mock.patch.object(app.history, "add"):
                result = app.Handler.store_install(FakeHandler(), "demo", mode="library")
            self.assertTrue(result["verified"])
            with open(saved, "rb") as f:
                self.assertEqual(f.read(), good)
            self.assertEqual(os.listdir(settings.TMP_DIR), [])
        finally:
            for name, value in old.items():
                setattr(settings, name, value)


class StoreUiTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is needed for the Store UI test")
    def test_store_busy_state_disables_buttons_and_blocks_second_install(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "store_ui_test.mjs")
        proc = subprocess.run(["node", script], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, (proc.stderr or "") + (proc.stdout or ""))


class GuideMetaTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="guide_meta_test_")
        self.old_data = settings.DATA_DIR
        settings.DATA_DIR = self.work

    def tearDown(self):
        settings.DATA_DIR = self.old_data
        shutil.rmtree(self.work, ignore_errors=True)

    def test_pin_unpin_annotate_and_bad_id(self):
        items = [{"id": "nexhen", "name": "nexHEN"}, {"id": "wobkot", "name": "Wobkot"}]
        guidemeta.annotate(items)
        self.assertFalse(items[0]["favorite"])
        self.assertFalse(items[1]["favorite"])
        self.assertEqual(guidemeta.set_favorite("nexhen", True), {"id": "nexhen", "favorite": True})
        fresh = [{"id": "nexhen"}, {"id": "wobkot"}]
        guidemeta.annotate(fresh)
        self.assertTrue(fresh[0]["favorite"])
        self.assertFalse(fresh[1]["favorite"])
        with open(os.path.join(self.work, "guide_meta.json"), "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["favorites"], ["nexhen"])
        guidemeta.set_favorite("nexhen", False)
        guidemeta.annotate(fresh)
        self.assertFalse(fresh[0]["favorite"])
        with self.assertRaises(ValueError):
            guidemeta.set_favorite("../bad", True)
        with self.assertRaises(ValueError):
            guidemeta.set_favorite("", True)


class LinkCheckTest(unittest.TestCase):
    class FakeResponse:
        def __init__(self, status):
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def getcode(self):
            return self.status

    def test_check_url_ok_sends_small_range_request(self):
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen["url"] = req.full_url
            seen["headers"] = {key.lower(): value for key, value in req.header_items()}
            seen["timeout"] = timeout
            return self.FakeResponse(206)

        with mock.patch.object(linkcheck.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = linkcheck.check_url("https://example.com/guide", timeout=3)
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["status"], 206)
        self.assertEqual(seen["headers"].get("range"), "bytes=0-1023")
        self.assertTrue(seen["headers"].get("user-agent", "").startswith("PS5AIOStudio/"))
        self.assertEqual(seen["timeout"], 3)

    def test_check_url_statuses_and_errors(self):
        for code, state in ((404, "broken"), (500, "broken"), (403, "blocked"), (429, "blocked")):
            err = urllib.error.HTTPError("https://example.com/x", code, "error", {}, None)
            with mock.patch.object(linkcheck.urllib.request, "urlopen", side_effect=err):
                result = linkcheck.check_url("https://example.com/x")
            self.assertEqual(result["state"], state)
            self.assertEqual(result["status"], code)
        with mock.patch.object(linkcheck.urllib.request, "urlopen", side_effect=urllib.error.URLError("timed out")):
            result = linkcheck.check_url("https://example.com/slow")
        self.assertEqual(result["state"], "broken")
        self.assertIn("timed out", result["error"])
        cert_error = urllib.error.URLError(ssl.SSLCertVerificationError("certificate verify failed"))
        with mock.patch.object(linkcheck.urllib.request, "urlopen", side_effect=cert_error):
            result = linkcheck.check_url("https://example.com/cert")
        self.assertEqual(result["state"], "blocked")
        self.assertIn("certificate", result["error"])
        self.assertEqual(linkcheck.check_url("ftp://example.com/file")["state"], "broken")
        with mock.patch.object(
            linkcheck.urllib.request, "urlopen", side_effect=http.client.BadStatusLine("NOT-HTTP GARBAGE")
        ):
            result = linkcheck.check_url("http://example.com/garbage")
        self.assertEqual(result["state"], "broken")
        self.assertEqual(result["status"], 0)
        self.assertTrue(result["error"])

    def test_check_urls_removes_duplicates_and_counts(self):
        calls = []

        def fake(url, timeout=linkcheck.TIMEOUT):
            calls.append(url)
            broken = "bad" in url
            return {"url": url, "state": "broken" if broken else "ok", "status": 404 if broken else 200, "error": ""}

        with mock.patch.object(linkcheck, "check_url", side_effect=fake):
            data = linkcheck.check_urls(["https://a.test", "https://a.test", "https://bad.test", " ", "https://b.test"])
        self.assertEqual(sorted(calls), ["https://a.test", "https://b.test", "https://bad.test"])
        self.assertEqual(data["checked"], 3)
        self.assertEqual(data["counts"], {"ok": 2, "blocked": 0, "broken": 1})
        self.assertEqual(set(data["results"]), {"https://a.test", "https://bad.test", "https://b.test"})

    def test_check_urls_keeps_going_when_one_check_raises(self):
        def fake(url, timeout=linkcheck.TIMEOUT):
            if "boom" in url:
                raise RuntimeError("unexpected failure")
            return {"url": url, "state": "ok", "status": 200, "error": ""}

        with mock.patch.object(linkcheck, "check_url", side_effect=fake):
            data = linkcheck.check_urls(["https://boom.test", "https://good.test"])
        self.assertEqual(data["checked"], 2)
        self.assertEqual(data["counts"], {"ok": 1, "blocked": 0, "broken": 1})
        self.assertEqual(data["results"]["https://boom.test"]["state"], "broken")
        self.assertIn("unexpected failure", data["results"]["https://boom.test"]["error"])


if __name__ == "__main__":
    unittest.main()
