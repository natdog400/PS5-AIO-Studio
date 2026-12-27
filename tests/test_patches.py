import hashlib
import io
import json
import os
import posixpath
import tempfile
import time
import unittest
import zipfile
from unittest import mock

from ps5link import ftpclient, patches, settings

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}
GAME_PATH = "/data/OnionHEN/patches/xml/PPSA05389.xml"
PPS_PATH = "/data/user/patches/xml_prospero/PPSA05389.xml"

PATCH_XML = """<?xml version="1.0" encoding="utf-8"?>
<Patch>
  <TitleID>
    <ID>PPSA05389</ID>
    <ID>PPSA05684</ID>
  </TitleID>
  <Metadata Title="Uncharted 4" Name="Debug Menu" Author="illusion" PatchVer="1" AppVer="01.000.000" AppElf="eboot.bin">
    <PatchList>
      <Line Type="bytes" Address="0x00001000" Value="9090"/>
    </PatchList>
  </Metadata>
  <Metadata Title="Uncharted 4" Name="Second Patch" Author="illusion" PatchVer="2" AppVer="01.004.000" AppElf="eboot.bin">
    <PatchList>
      <Line Type="bytes" Address="0x00002000" Value="9090"/>
      <Line Type="bytes" Address="0x00002004" Value="9090"/>
    </PatchList>
  </Metadata>
</Patch>
"""

MASK_XML = """<?xml version="1.0" encoding="utf-8"?>
<Patch>
  <TitleID><ID>PPSA38500</ID></TitleID>
  <Metadata Title="GTA VI" Name="Unlock FPS" AppVer="mask" AppElf="eboot.bin">
    <PatchList><Line Type="bytes" Address="0x1000" Value="90"/></PatchList>
  </Metadata>
</Patch>
"""


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.corrupt_reads = set()
        self.fail_upload = None
        self.downloaded = []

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

    def upload(self, local, remote, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if self.fail_upload and self.fail_upload(remote):
            raise ftpclient.FTPError("PS5 FTP error: 552 upload failed for %s" % remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder for %s" % remote)
        with open(local, "rb") as handle:
            self.files[remote] = handle.read()

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        self.downloaded.append(remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as handle:
            handle.write(self.files[remote])

    def remote_size(self, remote):
        remote = posixpath.normpath(remote)
        return len(self.files[remote]) if remote in self.files else None

    def download_bytes(self, remote, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        data = self.files[remote]
        if remote in self.corrupt_reads:
            data = b"X" + data[1:]
        return data[:limit]

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if is_dir:
            self.dirs.discard(path)
            return
        if path not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % path)
        self.files.pop(path)


class PatchesBase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for key, value in (
            ("DATA_DIR", self.temp.name),
            ("BACKUP_DIR", os.path.join(self.temp.name, "backups")),
            ("LIB_DIR", os.path.join(self.temp.name, "payloads")),
            ("TMP_DIR", os.path.join(self.temp.name, "tmp")),
        ):
            patch = mock.patch.object(settings, key, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(settings, "ensure_dirs", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.ftp = FakeFTP()
        patch = mock.patch.object(patches.ftpclient, "PS5FTP", lambda cfg, timeout=8: self.ftp)
        patch.start()
        self.addCleanup(patch.stop)

    def use_fetchers(self, game=None, vi=None):
        fetchers = {}
        if game is not None:
            fetchers["ps-game-patch"] = game
        if vi is not None:
            fetchers["vi-patch"] = vi
        patch = mock.patch.object(patches, "FETCHERS", fetchers)
        patch.start()
        self.addCleanup(patch.stop)


def good_game():
    return {"release": "1796900448", "sha256": "a" * 64,
            "files": {"PPSA05389.xml": PATCH_XML.encode("utf-8"), "PPSA05684.xml": PATCH_XML.encode("utf-8")}}


def good_vi():
    return {"release": "main", "sha256": "b" * 64, "files": {"PPSA38500.xml": MASK_XML.encode("utf-8")}}


class ParseTests(unittest.TestCase):
    def test_parse_patch_xml(self):
        parsed = patches.parse_patch_xml(PATCH_XML, "PPSA05389.xml")
        self.assertEqual(parsed["titleIds"], ["PPSA05389", "PPSA05684"])
        self.assertEqual(parsed["versions"], ["01.000.000", "01.004.000"])
        self.assertEqual(len(parsed["patches"]), 2)
        first, second = parsed["patches"]
        self.assertEqual(first["name"], "Debug Menu")
        self.assertEqual(first["lines"], 1)
        self.assertEqual(second["lines"], 2)
        self.assertEqual(second["patchVer"], "2")
        mask = patches.parse_patch_xml(MASK_XML, "PPSA38500.xml")
        self.assertEqual(mask["versions"], ["mask"])

    def test_bad_xml_is_refused(self):
        cases = [
            ("<Patch><TitleID><ID>PPSA05389</ID></TitleID>", "not valid XML"),
            ("<Other><TitleID><ID>PPSA05389</ID></TitleID></Other>", "root tag"),
            ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY y "z">]><Patch/>', "document type"),
            ("<Patch><TitleID></TitleID><Metadata Name='a'/></Patch>", "no title ID"),
            ("<Patch><TitleID><ID>PPSA05389</ID></TitleID></Patch>", "no patches"),
            (b"\xff\xfe\x00bad", "UTF-8"),
        ]
        for text, message in cases:
            with self.assertRaises(patches.PatchesError, msg=str(text)[:40]) as ctx:
                patches.parse_patch_xml(text, "PPSA05389.xml")
            self.assertIn(message, str(ctx.exception))

    def test_version_state(self):
        self.assertEqual(patches.version_state([], "01.000.000"), "any")
        self.assertEqual(patches.version_state(["mask"], "01.000.000"), "any")
        self.assertEqual(patches.version_state(["01.000.000", "01.004.000"], "01.004.000"), "match")
        self.assertEqual(patches.version_state(["01.000.000"], "01.005.000"), "other")
        self.assertEqual(patches.version_state(["01.000.000"], ""), "unknown")


class IndexTests(PatchesBase):
    def test_load_index_merges_both_sources_and_saves_files(self):
        self.use_fetchers(lambda: good_game(), lambda: good_vi())
        data = patches.load_index(refresh=True)
        self.assertTrue(data["ok"])
        self.assertFalse(data["cached"])
        files = sorted(e["file"] for e in data["entries"])
        self.assertEqual(files, ["PPSA05389.xml", "PPSA05684.xml", "PPSA38500.xml"])
        entry = next(e for e in data["entries"] if e["file"] == "PPSA38500.xml")
        self.assertEqual(entry["source"], "vi-patch")
        self.assertEqual(entry["sourceName"], "VI-Patch")
        self.assertEqual(entry["versions"], ["mask"])
        self.assertEqual(entry["patches"][0]["name"], "Unlock FPS")
        self.assertTrue(os.path.isfile(os.path.join(self.temp.name, "patches", "xml", "ps-game-patch", "PPSA05389.xml")))
        self.assertTrue(os.path.isfile(os.path.join(self.temp.name, "patches", "xml", "vi-patch", "PPSA38500.xml")))
        second = patches.load_index()
        self.assertTrue(second["cached"])
        self.assertEqual(len(second["entries"]), 3)

    def test_cache_is_used_without_network(self):
        self.use_fetchers(lambda: good_game(), lambda: good_vi())
        patches.load_index(refresh=True)

        def fail():
            raise patches.PatchesError("offline")

        with mock.patch.object(patches, "FETCHERS", {"ps-game-patch": fail, "vi-patch": fail}):
            data = patches.load_index()
        self.assertTrue(data["cached"])
        self.assertEqual(len(data["entries"]), 3)

    def test_one_failed_source_keeps_its_saved_rows(self):
        self.use_fetchers(lambda: good_game(), lambda: good_vi())
        patches.load_index(refresh=True)

        def fail():
            raise patches.PatchesError("GitHub answered HTTP 500")

        with mock.patch.object(patches, "FETCHERS", {"ps-game-patch": fail, "vi-patch": lambda: good_vi()}):
            data = patches.load_index(refresh=True)
        self.assertFalse(data["cached"])
        files = sorted(e["file"] for e in data["entries"])
        self.assertEqual(files, ["PPSA05389.xml", "PPSA05684.xml", "PPSA38500.xml"])
        self.assertTrue(any("PS-Game-Patch" in error and "500" in error for error in data["errors"]))

    def test_stale_cache_when_both_sources_fail(self):
        self.use_fetchers(lambda: good_game(), lambda: good_vi())
        patches.load_index(refresh=True)
        path = patches.index_path()
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        raw["time"] = time.time() - patches.INDEX_TTL - 10
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(raw, handle)

        def fail():
            raise patches.PatchesError("offline")

        with mock.patch.object(patches, "FETCHERS", {"ps-game-patch": fail, "vi-patch": fail}):
            data = patches.load_index(refresh=True)
        self.assertTrue(data["cached"])
        self.assertTrue(data["stale"])
        self.assertEqual(len(data["entries"]), 3)

    def test_no_cache_and_no_network_raises(self):
        def fail():
            raise patches.PatchesError("offline")
        with mock.patch.object(patches, "FETCHERS", {"ps-game-patch": fail, "vi-patch": fail}):
            with self.assertRaises(patches.PatchesError) as ctx:
                patches.load_index(refresh=True)
        self.assertIn("Could not reach the patch lists", str(ctx.exception))

    def test_fetch_game_patch_reads_the_zip_and_checks_the_hash(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("patches/xml_prospero/PPSA05389.xml", PATCH_XML)
            archive.writestr("patches/xml/CUSA02557.xml", "<Patch/>")
            archive.writestr("patches/xml_prospero/../../evil.xml", "<Patch/>")
            archive.writestr("patches/xml_prospero/notes.txt", "x")
        blob = buf.getvalue()
        digest = hashlib.sha256(blob).hexdigest()
        release = {"tag_name": "1796900448", "assets": [
            {"name": "other.zip", "browser_download_url": "https://example.invalid/other.zip"},
            {"name": "patch1.zip", "browser_download_url": "https://example.invalid/patch1.zip", "digest": "sha256:" + digest},
        ]}
        gets = []

        def fake_get(url, limit, timeout=15, accept="*/*"):
            gets.append(url)
            return blob

        with mock.patch.object(patches, "_github_json", lambda url: release), \
                mock.patch.object(patches, "_http_get", fake_get):
            res = patches._fetch_game_patch()
            self.assertEqual(sorted(res["files"]), ["PPSA05389.xml"])
            self.assertEqual(res["sha256"], digest)
            self.assertEqual(res["release"], "1796900448")
            # The saved zip is used again when its SHA-256 still matches.
            again = patches._fetch_game_patch()
        self.assertEqual(again["sha256"], digest)
        self.assertEqual(len(gets), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.temp.name, "patches", "patch1.zip")))

    def test_fetch_game_patch_refuses_a_bad_hash_and_a_missing_asset(self):
        release = {"tag_name": "1", "assets": [
            {"name": "patch1.zip", "browser_download_url": "https://example.invalid/patch1.zip", "digest": "sha256:" + "0" * 64},
        ]}
        with mock.patch.object(patches, "_github_json", lambda url: release), \
                mock.patch.object(patches, "_http_get", lambda url, limit, timeout=15, accept="*/*": b"not the zip"):
            with self.assertRaises(patches.PatchesError) as ctx:
                patches._fetch_game_patch()
        self.assertIn("SHA-256", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.temp.name, "patches", "patch1.zip")))
        with mock.patch.object(patches, "_github_json", lambda url: {"tag_name": "1", "assets": []}):
            with self.assertRaises(patches.PatchesError) as ctx2:
                patches._fetch_game_patch()
        self.assertIn("patch1.zip", str(ctx2.exception))

    def test_fetch_game_patch_refuses_a_zip_without_ps5_files(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("patches/xml/CUSA02557.xml", "<Patch/>")
        blob = buf.getvalue()
        release = {"tag_name": "1", "assets": [
            {"name": "patch1.zip", "browser_download_url": "https://example.invalid/patch1.zip",
             "digest": "sha256:" + hashlib.sha256(blob).hexdigest()},
        ]}
        with mock.patch.object(patches, "_github_json", lambda url: release), \
                mock.patch.object(patches, "_http_get", lambda url, limit, timeout=15, accept="*/*": blob):
            with self.assertRaises(patches.PatchesError) as ctx:
                patches._fetch_game_patch()
        self.assertIn("no PS5 XML files", str(ctx.exception))


class SendTests(PatchesBase):
    def setUp(self):
        super().setUp()
        self.use_fetchers(lambda: good_game(), lambda: good_vi())
        patches.load_index(refresh=True)

    def test_send_defaults_to_onionhen_and_creates_the_folder(self):
        res = patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389", "01.000.000")
        self.assertTrue(res["ok"])
        sent = res["sent"]
        self.assertEqual(sent["remote"], GAME_PATH)
        self.assertEqual(sent["target"], "onionhen")
        self.assertEqual(sent["how"], "default")
        self.assertFalse(sent["replaced"])
        self.assertEqual(sent["sha256"], hashlib.sha256(PATCH_XML.encode()).hexdigest())
        self.assertEqual(sent["patches"], ["Debug Menu", "Second Patch"])
        self.assertEqual(self.ftp.files[GAME_PATH], PATCH_XML.encode("utf-8"))
        self.assertIn("OnionHEN", res["message"])
        self.assertIn("is made now", res["message"])
        self.assertEqual(len(res["steps"]), 3)
        self.assertIn("OnionHEN", res["steps"][0])

    def test_send_uses_ps_patch_system_when_its_folder_exists(self):
        self.ftp.makedirs("/data/user/patches/xml_prospero")
        res = patches.send(CFG, "vi-patch", "PPSA38500.xml", "PPSA38500", "01.002.001", target="auto")
        sent = res["sent"]
        self.assertEqual(sent["target"], "ps-patch-system")
        self.assertEqual(sent["how"], "found")
        self.assertEqual(sent["remote"], "/data/user/patches/xml_prospero/PPSA38500.xml")
        self.assertIn("PS Patch System", res["steps"][0])
        self.assertNotIn(GAME_PATH, self.ftp.files)

    def test_explicit_target_and_existing_onionhen_folder(self):
        self.ftp.makedirs("/data/user/patches/xml_prospero")
        self.ftp.makedirs("/data/OnionHEN/patches/xml")
        auto = patches.send(CFG, "ps-game-patch", "PPSA05684.xml", "PPSA05684")
        self.assertEqual(auto["sent"]["target"], "onionhen")
        self.assertEqual(auto["sent"]["how"], "found")
        picked = patches.send(CFG, "vi-patch", "PPSA38500.xml", "PPSA38500", target="ps-patch-system")
        self.assertEqual(picked["sent"]["target"], "ps-patch-system")
        self.assertEqual(picked["sent"]["how"], "picked")

    def test_replace_keeps_a_backup_of_the_old_file(self):
        self.ftp.add_file(GAME_PATH, b"<old/>")
        res = patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389", "01.000.000")
        sent = res["sent"]
        self.assertTrue(sent["replaced"])
        self.assertTrue(sent["backup"].startswith("backups/patches/"))
        with open(os.path.join(self.temp.name, sent["backup"].replace("/", os.sep)), "rb") as handle:
            self.assertEqual(handle.read(), b"<old/>")
        self.assertEqual(self.ftp.files[GAME_PATH], PATCH_XML.encode("utf-8"))
        self.assertIn("old file is saved", res["message"])

    def test_readback_mismatch_restores_the_old_file_or_removes_the_new_one(self):
        self.ftp.corrupt_reads.add(GAME_PATH)
        with self.assertRaises(patches.PatchesError) as ctx:
            patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389")
        self.assertIn("does not match", str(ctx.exception))
        self.assertNotIn(GAME_PATH, self.ftp.files)
        self.ftp.add_file(GAME_PATH, b"<old/>")
        with self.assertRaises(patches.PatchesError):
            patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389")
        self.assertEqual(self.ftp.files[GAME_PATH], b"<old/>")

    def test_send_rejects_bad_input(self):
        with self.assertRaises(patches.PatchesError) as ctx:
            patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389", target="other")
        self.assertIn("OnionHEN", str(ctx.exception))
        with self.assertRaises(patches.PatchesError) as ctx2:
            patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "CUSA00001")
        self.assertIn("Pick a PS5 game", str(ctx2.exception))
        with self.assertRaises(patches.PatchesError) as ctx3:
            patches.send(CFG, "ps-game-patch", "../PPSA05389.xml", "PPSA05389")
        self.assertIn("file name is not valid", str(ctx3.exception))
        with self.assertRaises(patches.PatchesError) as ctx4:
            patches.send(CFG, "ps-game-patch", "PPSA99999.xml", "PPSA99999")
        self.assertIn("not in the patch list", str(ctx4.exception))
        with self.assertRaises(patches.PatchesError) as ctx5:
            patches.send(CFG, "vi-patch", "PPSA38500.xml", "PPSA05389")
        self.assertIn("not for PPSA05389", str(ctx5.exception))
        self.assertNotIn(GAME_PATH, self.ftp.files)

    def test_missing_saved_file_asks_for_refresh(self):
        os.remove(os.path.join(self.temp.name, "patches", "xml", "ps-game-patch", "PPSA05389.xml"))
        with self.assertRaises(patches.PatchesError) as ctx:
            patches.send(CFG, "ps-game-patch", "PPSA05389.xml", "PPSA05389")
        self.assertIn("Press Refresh list", str(ctx.exception))


class ListAndRemoveTests(PatchesBase):
    def test_list_ps5_shows_both_folders(self):
        self.ftp.add_file(GAME_PATH, PATCH_XML)
        self.ftp.add_file("/data/OnionHEN/patches/xml/readme.txt", "x")
        self.ftp.add_file(PPS_PATH, MASK_XML)
        data = patches.list_ps5(CFG)
        self.assertTrue(data["ok"])
        self.assertEqual(data["error"], "")
        by_id = {t["id"]: t for t in data["targets"]}
        self.assertTrue(by_id["onionhen"]["exists"])
        self.assertTrue(by_id["ps-patch-system"]["exists"])
        self.assertEqual([f["name"] for f in by_id["onionhen"]["files"]], ["PPSA05389.xml"])
        self.assertEqual([f["name"] for f in by_id["ps-patch-system"]["files"]], ["PPSA05389.xml"])
        self.assertEqual(sorted(f["path"] for f in data["files"]), sorted([GAME_PATH, PPS_PATH]))

    def test_list_ps5_with_no_patch_folders(self):
        data = patches.list_ps5(CFG)
        self.assertEqual(data["files"], [])
        self.assertEqual([t["exists"] for t in data["targets"]], [False, False])

    def test_remove_saves_a_backup_first(self):
        self.ftp.add_file(GAME_PATH, PATCH_XML)
        res = patches.remove(CFG, GAME_PATH)
        self.assertTrue(res["ok"])
        self.assertNotIn(GAME_PATH, self.ftp.files)
        self.assertTrue(res["backup"].startswith("backups/patches/"))
        with open(os.path.join(self.temp.name, res["backup"].replace("/", os.sep)), "rb") as handle:
            self.assertEqual(handle.read(), PATCH_XML.encode("utf-8"))
        self.assertIn("data/backups/patches", res["message"])

    def test_remove_rejects_other_paths_and_missing_files(self):
        for path in ("/data/OnionHEN/cheats/a.xml", "/data/OnionHEN/patches/xml/../x.xml",
                     "/data/user/patches/xml_prospero/bad.txt", "/etc/passwd"):
            with self.assertRaises(patches.PatchesError, msg=path):
                patches.remove(CFG, path)
        with self.assertRaises(patches.PatchesError) as ctx:
            patches.remove(CFG, GAME_PATH)
        self.assertIn("not in", str(ctx.exception))


class ContextTests(PatchesBase):
    def test_context_keeps_only_ps5_titles_and_marks_the_running_game(self):
        library = {"titles": [
            {"titleId": "PPSA05389", "title": "Uncharted 4", "version": "01.004.000", "isRunning": True},
            {"titleId": "PPSA38500", "title": "GTA VI", "version": "01.002.001", "isRunning": False},
            {"titleId": "CUSA02557", "title": "PS4 Game", "version": "01.00", "isPs4": True},
        ]}
        with mock.patch.object(patches.cheats, "_read_titles", lambda client: {
            "PPSA05389": {"titleId": "PPSA05389", "title": "", "version": ""},
            "PPSA01340": {"titleId": "PPSA01340", "title": "Game", "version": "01.000.000"},
        }), mock.patch.object(patches.cheats, "_dumper_library", lambda cfg: library):
            ctx = patches.context(CFG)
        ids = [t["titleId"] for t in ctx["titles"]]
        self.assertEqual(ids, ["PPSA05389", "PPSA01340", "PPSA38500"])
        self.assertNotIn("CUSA02557", ids)
        first = ctx["titles"][0]
        self.assertEqual(first["title"], "Uncharted 4")
        self.assertEqual(first["version"], "01.004.000")
        self.assertTrue(first["isRunning"])
        self.assertEqual(ctx["running"][0]["titleId"], "PPSA05389")

    def test_context_without_dumper_or_ftp(self):
        def fail(cfg):
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder")
        with mock.patch.object(patches.cheats, "_read_titles", fail), \
                mock.patch.object(patches.cheats, "_dumper_library", lambda cfg: None):
            ctx = patches.context(CFG)
        self.assertEqual(ctx["titles"], [])
        self.assertFalse(ctx["dumperOnline"])
        self.assertTrue(any("PS5 FTP" in note for note in ctx["notes"]))
        self.assertTrue(any("App Dumper" in note for note in ctx["notes"]))


if __name__ == "__main__":
    unittest.main()
