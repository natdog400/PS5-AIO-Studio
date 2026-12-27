import hashlib
import io
import json
import os
import posixpath
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

from ps5link import dlcemu, ftpclient

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

GAME = "PPSA01521-app0_Demo"
DLC1 = "EP9000-PPSA01521_00-DEMODLC000000001-ac"
DLC2 = "EP9000-PPSA01521_00-DEMODLC000000002-ac"
CID1 = "EP9000-PPSA01521_00-DEMODLC000000001"
CID2 = "EP9000-PPSA01521_00-DEMODLC000000002"
REMOTE_GAME = "/data/homebrew/" + GAME


# -- fakes --------------------------------------------------------------------

class FakeFTP:
    """PS5FTP stand-in: folders and files in memory."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.fail_enter = False
        self.shorten = set()
        self.rehash = set()
        self.uploads = []
        self.downloads = []

    def __enter__(self):
        if self.fail_enter:
            raise ftpclient.FTPError("PS5 FTP error: connection refused")
        return self

    def __exit__(self, *exc):
        return False

    def makedirs(self, path):
        current = ""
        for part in [p for p in posixpath.normpath(path).split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "path": folder, "dir": True, "size": 0, "modified": ""})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "path": name, "dir": False, "size": len(data), "modified": ""})
        return out

    def remote_size(self, path):
        data = self.files.get(posixpath.normpath(path))
        return None if data is None else len(data)

    def stream_sha256(self, path):
        target = posixpath.normpath(path)
        if target not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % target)
        return hashlib.sha256(self.files[target]).hexdigest()

    def download_bytes(self, path, limit=512 * 1024):
        target = posixpath.normpath(path)
        if target not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % target)
        data = self.files[target]
        self.downloads.append(target)
        return data[:limit]

    def upload(self, local_path, remote_path, ensure_parent=False, progress=None, should_cancel=None):
        target = posixpath.normpath(remote_path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(target))
        if posixpath.dirname(target) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 553 no folder for %s" % target)
        with open(local_path, "rb") as handle:
            data = handle.read()
        if target in self.shorten and data:
            data = data[:-1]
        if target in self.rehash and data:
            data = data[:-1] + bytes([data[-1] ^ 0xFF])
        self.files[target] = data
        self.uploads.append(target)

    def write_bytes(self, remote_path, data, atomic=True):
        target = posixpath.normpath(remote_path)
        if posixpath.dirname(target) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 553 no folder for %s" % target)
        self.files[target] = bytes(data)

    def delete(self, path, is_dir=False):
        target = posixpath.normpath(path)
        if is_dir:
            if target not in self.dirs or target == "/":
                raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % target)
            if any(name.startswith(target + "/") for name in self.files) or any(
                folder != target and folder.startswith(target + "/") for folder in self.dirs
            ):
                raise ftpclient.FTPError("PS5 FTP error: 550 folder is not empty: %s" % target)
            self.dirs.remove(target)
            return
        if target not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % target)
        self.files.pop(target)


def make_release(zip_bytes, name="dlc_emu_0.3.zip", digest=None, tag="0.3"):
    expected = digest if digest is not None else hashlib.sha256(zip_bytes).hexdigest()
    return {
        "tag_name": tag,
        "assets": [{
            "name": name,
            "browser_download_url": "https://example.invalid/" + name,
            "size": len(zip_bytes),
            "digest": "sha256:" + expected,
        }],
    }


def make_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for build in ("nolog", "log"):
            for module in dlcemu.MODULES:
                archive.writestr(build + "/" + module, ("%s:%s" % (build, module)).encode("utf-8"))
        archive.writestr("dlc_emu.example.ini", b"[PSAC]\n")
    return buf.getvalue()


class DlcEmuBase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="ps5-dlcemu-test-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.data = os.path.join(self.temp, "data")
        self.dumps = os.path.join(self.data, "dumps")
        self.tmp = os.path.join(self.data, "tmp")
        self.backups = os.path.join(self.data, "backups")
        self.tools = os.path.join(self.data, "tools")
        for path in (self.dumps, self.tmp, self.backups, self.tools):
            os.makedirs(path, exist_ok=True)
        self.zip_bytes = make_zip()
        self.release = make_release(self.zip_bytes)
        self.downloads = []
        self.history = []
        self.ftp = FakeFTP()
        patches = [
            mock.patch.object(dlcemu.settings, "DATA_DIR", self.data),
            mock.patch.object(dlcemu.settings, "DUMPS_DIR", self.dumps),
            mock.patch.object(dlcemu.settings, "TMP_DIR", self.tmp),
            mock.patch.object(dlcemu.settings, "BACKUP_DIR", self.backups),
            mock.patch.object(dlcemu.settings, "ensure_dirs", lambda: None),
            mock.patch.object(dlcemu.ftpclient, "PS5FTP", side_effect=lambda cfg, timeout=10: self.ftp),
            mock.patch.object(dlcemu.history, "add", side_effect=lambda *a, **k: self.history.append((a, k))),
            mock.patch.object(dlcemu, "_download_bytes", side_effect=self._fake_download),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.make_game()
        self.make_dlc1()
        self.make_dlc2()

    def _fake_download(self, url):
        self.downloads.append(url)
        return self.zip_bytes

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(data, bytes) else "w") as handle:
            handle.write(data)
        return path

    def make_game(self, folder=GAME):
        base = os.path.join(self.dumps, folder)
        self.write(os.path.join(base, "eboot.bin"), b"\x7fELF" + b"0" * 60)
        self.write(os.path.join(base, "sce_sys", "param.sfo"), b"SFO")
        self.write(os.path.join(self.dumps, folder + ".dump-info.json"), json.dumps({"title": "Demo Game"}))

    def make_dlc1(self):
        base = os.path.join(self.dumps, DLC1)
        self.write(os.path.join(base, "sce_sys", "param.json"), json.dumps({"contentId": CID1}))
        self.write(os.path.join(base, "sce_sys", "icon0.png"), b"\x89PNG")
        self.write(os.path.join(base, "data", "chunk.dat"), b"0123456789")
        # dump artifacts: must not go into addcont0
        self.write(os.path.join(base, "decrypted", "old.elf"), b"OLD")
        self.write(os.path.join(base, "entitlements.txt"), "license\n")
        self.write(os.path.join(base, "data", "extra.auth_info"), b"AUTH")

    def make_dlc2(self):
        base = os.path.join(self.dumps, DLC2)
        self.write(os.path.join(base, "sce_sys", "param.json"), json.dumps({"contentId": CID2}))
        self.write(os.path.join(base, "sce_sys", "param.sfo"), b"SFO")

    def remote_game(self):
        self.ftp.makedirs(REMOTE_GAME)
        self.ftp.makedirs(REMOTE_GAME + "/sce_sys")
        self.ftp.files[REMOTE_GAME + "/eboot.bin"] = b"\x7fELF" + b"0" * 60

    def prepare(self, folder=GAME, dlc_folders=None, **kwargs):
        return dlcemu.prepare(folder, dlc_folders=dlc_folders, release=self.release, **kwargs)


# -- scanning and Content IDs -------------------------------------------------

class ScanTests(DlcEmuBase):
    def test_pc_group_reads_content_ids_kinds_and_skips_artifacts(self):
        group = dlcemu.pc_group(GAME)
        self.assertEqual(group["titleId"], "PPSA01521")
        self.assertEqual(group["title"], "Demo Game")
        self.assertEqual([d["folder"] for d in group["dlcs"]], [DLC1, DLC2])
        first, second = group["dlcs"]
        self.assertEqual(first["contentId"], CID1)
        self.assertEqual(first["source"], "folder")
        self.assertEqual(first["kind"], "PSAC")
        self.assertTrue(first["hasFiles"])
        self.assertEqual(first["files"], 3)  # param.json, icon0.png, chunk.dat
        self.assertEqual(first["bytes"], len(json.dumps({"contentId": CID1})) + 4 + 10)
        self.assertEqual(second["contentId"], CID2)
        self.assertEqual(second["kind"], "PSAL")
        self.assertFalse(second["hasFiles"])
        self.assertEqual(group["missingIds"], [])

    def test_content_id_from_param_json_dump_info_and_entitlements(self):
        base = os.path.join(self.temp, "mystery")
        self.write(os.path.join(base, "sce_sys", "param.json"), json.dumps({"contentId": CID1}))
        self.assertEqual(dlcemu.content_id_for(base, "mystery"), (CID1, "param.json"))
        base2 = os.path.join(self.temp, "mystery2")
        os.makedirs(base2)
        self.write(base2 + ".dump-info.json", json.dumps({"content_id": CID2}))
        self.assertEqual(dlcemu.content_id_for(base2, "mystery2"), (CID2, "dump-info"))
        base3 = os.path.join(self.temp, "mystery3")
        self.write(os.path.join(base3, "entitlements.txt"), "DLC %s\n" % CID1)
        self.assertEqual(dlcemu.content_id_for(base3, "mystery3"), (CID1, "entitlements"))
        base4 = os.path.join(self.temp, "mystery4")
        self.write(os.path.join(base4, "sce_sys", "param.json"), json.dumps({"contentId": "NOT-A-CONTENT-ID"}))
        self.assertEqual(dlcemu.content_id_for(base4, "mystery4"), ("", ""))

    def test_normalize_content_id_checks_length_and_shape(self):
        self.assertEqual(dlcemu.normalize_content_id(" " + CID1.lower() + " "), CID1)
        for bad in ("", CID1[:-1], CID1 + "X", CID1.replace("PPSA", "XXXX"), "UP9000-PPSA01234_00-SHORT"):
            self.assertEqual(dlcemu.normalize_content_id(bad), "", bad)

    def test_list_dlc_pc_and_ps5_groups(self):
        remote_dlc = "EP9000-PPSA01521_00-REMOTEDLC0000001-ac"
        self.ftp.makedirs("/data/homebrew/PPSA01521-app0_Remote")
        self.ftp.makedirs("/data/homebrew/ps5-app-dumper/dumps/" + remote_dlc)
        self.ftp.makedirs("/data/homebrew/PPSA99999-app0_NoDlc")
        data = dlcemu.list_dlc(CFG)
        self.assertTrue(data["ok"])
        self.assertEqual(data["source"], "both")
        self.assertEqual(data["errors"], [])
        pc = [g for g in data["groups"] if g["source"] == "pc"]
        ps5 = [g for g in data["groups"] if g["source"] == "ps5"]
        self.assertEqual(len(pc), 1)
        self.assertEqual([d["folder"] for d in pc[0]["dlcs"]], [DLC1, DLC2])
        self.assertEqual(len(ps5), 1)
        self.assertEqual(ps5[0]["path"], "/data/homebrew/PPSA01521-app0_Remote")
        self.assertEqual(ps5[0]["dlcs"][0]["contentId"], "EP9000-PPSA01521_00-REMOTEDLC0000001")
        self.assertEqual(ps5[0]["missingIds"], [])
        only_pc = dlcemu.list_dlc(None, GAME)
        self.assertEqual(only_pc["source"], "pc")
        self.assertEqual([g["source"] for g in only_pc["groups"]], ["pc"])
        self.assertEqual(dlcemu.list_dlc(None, GAME)["groups"][0]["gameFolder"], GAME)

    def test_list_dlc_keeps_pc_list_when_ftp_fails(self):
        self.ftp.fail_enter = True
        data = dlcemu.list_dlc(CFG)
        self.assertEqual(data["source"], "pc")
        self.assertEqual(len(data["groups"]), 1)
        self.assertEqual(len(data["errors"]), 1)
        self.assertIn("FTP", data["errors"][0])

    def test_pc_group_rejects_bad_names_and_missing_folder(self):
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.pc_group("../evil")
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.pc_group("PPSA99999-app0_Missing")


# -- ini helpers and prepare --------------------------------------------------

class PrepareTests(DlcEmuBase):
    def test_prepare_stages_ini_modules_and_addcont_files_without_touching_dump(self):
        job = self.prepare()
        self.assertEqual(job["token"], dlcemu._job_root(job["token"]).rsplit(os.sep, 1)[-1])
        self.assertEqual([d["addcont"] for d in job["dlcs"]], [0, None])
        self.assertEqual([d["kind"] for d in job["dlcs"]], ["PSAC", "PSAL"])
        self.assertEqual(job["addcont"], ["addcont0"])
        ini = job["ini"]
        self.assertIn("[PSAC]\ncontent_id=%s\ndownload_status=INSTALLED\nmount_point=/app0/addcont0" % CID1, ini)
        self.assertIn("[PSAL]\ncontent_id=%s\ndownload_status=NO_EXTRA_DATA" % CID2, ini)
        self.assertLessEqual(job["iniBytes"], 32 * 1024)
        self.assertEqual(len(job["ini"].encode("utf-8")), job["iniBytes"])
        for dlc in job["dlcs"]:
            if dlc["mountPoint"]:
                self.assertLessEqual(len(dlc["mountPoint"]), 15)
        paths = [f["path"] for f in job["files"]]
        self.assertEqual(paths, [
            "addcont0/data/chunk.dat",
            "addcont0/sce_sys/icon0.png",
            "addcont0/sce_sys/param.json",
            "fakelib/libSceAppContent.sprx",
            "fakelib/libSceNpEntitlementAccess.sprx",
            "fakelib/libSceGameUpdate.sprx",
            "dlc_emu.ini",
        ])
        for excluded in ("decrypted/old.elf", "entitlements.txt", "extra.auth_info"):
            self.assertFalse(any(excluded in p for p in paths), excluded)
        stage = job["stageDir"]
        with open(os.path.join(stage, "dlc_emu.ini"), "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), ini)
        with open(os.path.join(stage, "fakelib", "libSceAppContent.sprx"), "rb") as handle:
            self.assertEqual(handle.read(), b"nolog:libSceAppContent.sprx")
        self.assertEqual(job["build"], "nolog")
        self.assertEqual(job["tool"]["version"], "0.3")
        self.assertEqual(job["tool"]["sha256"], hashlib.sha256(self.zip_bytes).hexdigest())
        self.assertEqual(job["backup"], "")
        # the PC dump itself is unchanged
        game_path = os.path.join(self.dumps, GAME)
        self.assertFalse(os.path.exists(os.path.join(game_path, "dlc_emu.ini")))
        self.assertFalse(os.path.exists(os.path.join(game_path, "addcont0")))
        self.assertFalse(os.path.exists(os.path.join(game_path, "fakelib")))
        chunk = next(f for f in job["files"] if f["path"] == "addcont0/data/chunk.dat")
        self.assertEqual(chunk["src"], os.path.join(self.dumps, DLC1, "data", "chunk.dat"))
        self.assertEqual(chunk["sha256"], hashlib.sha256(b"0123456789").hexdigest())
        self.assertTrue(os.path.isfile(os.path.join(job["stageDir"], "..", "job.json")))

    def test_prepare_skips_used_addcont_numbers_and_keeps_existing_ini_with_backup(self):
        game_path = os.path.join(self.dumps, GAME)
        os.makedirs(os.path.join(game_path, "addcont0"))
        old_ini = (
            "[PSAC]\ncontent_id=EP9000-PPSA01521_00-EXISTING00000001\n"
            "download_status=INSTALLED\nmount_point=/app0/addcont4\n"
        )
        self.write(os.path.join(game_path, "dlc_emu.ini"), old_ini)
        self.write(os.path.join(game_path, "fakelib", "libSceGameUpdate.sprx"), b"OLD-MODULE")
        job = self.prepare()
        self.assertEqual(job["dlcs"][0]["addcont"], 1)
        self.assertEqual(job["dlcs"][0]["mountPoint"], "/app0/addcont1")
        self.assertIn(old_ini.strip(), job["ini"])
        self.assertIn("mount_point=/app0/addcont1", job["ini"])
        self.assertNotIn("/app0/addcont0\n", job["ini"])
        backup_dir = os.path.join(self.backups, "dlcemu", job["token"], "local")
        with open(os.path.join(backup_dir, "dlc_emu.ini"), "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), old_ini)
        with open(os.path.join(backup_dir, "fakelib", "libSceGameUpdate.sprx"), "rb") as handle:
            self.assertEqual(handle.read(), b"OLD-MODULE")
        self.assertEqual(job["backup"], "backups/dlcemu/%s" % job["token"])
        self.assertEqual(self.downloads, ["https://example.invalid/dlc_emu_0.3.zip"])

    def test_prepare_skips_dlc_already_listed_in_ini(self):
        old_ini = "[PSAC]\ncontent_id=%s\nmount_point=/app0/addcont0\n" % CID1
        self.write(os.path.join(self.dumps, GAME, "dlc_emu.ini"), old_ini)
        job = self.prepare()
        self.assertEqual([d["contentId"] for d in job["dlcs"]], [CID2])
        self.assertEqual(job["skipped"][0]["folder"], DLC1)
        self.assertIn("already in dlc_emu.ini", job["skipped"][0]["reason"])
        self.assertEqual(job["addcont"], [])
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.prepare(dlc_folders=[DLC1])
        self.assertIn("already in dlc_emu.ini", str(ctx.exception))

    def test_prepare_refuses_missing_content_id_and_guesses_nothing(self):
        folder = "EP9000-PPSA01521_00-NOID-ac"
        self.make_game("PPSA01521-app0_Other")
        base = os.path.join(self.dumps, folder)
        self.write(os.path.join(base, "sce_sys", "param.json"), json.dumps({"titleId": "PPSA01521"}))
        self.write(os.path.join(base, "data", "chunk.dat"), b"x")
        group = dlcemu.pc_group("PPSA01521-app0_Other")
        self.assertEqual(group["missingIds"], [folder])
        missing = next(d for d in group["dlcs"] if d["folder"] == folder)
        self.assertTrue(missing["missingId"])
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.prepare("PPSA01521-app0_Other")
        self.assertIn("Content ID", str(ctx.exception))
        self.assertIn(folder, str(ctx.exception))
        self.assertEqual(self.downloads, [])

    def test_prepare_refuses_duplicate_content_ids(self):
        for suffix in ("SHORT1", "SHORT2"):
            base = os.path.join(self.dumps, "EP9000-PPSA01521_00-%s-ac" % suffix)
            self.write(os.path.join(base, "sce_sys", "param.json"),
                       json.dumps({"contentId": "EP9000-PPSA01521_00-DEMODLC000000009"}))
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.prepare()
        self.assertIn("same DLC", str(ctx.exception))

    def test_prepare_license_only_dlc_makes_psal_entry_without_files(self):
        job = self.prepare(dlc_folders=[DLC2])
        self.assertEqual(job["dlcs"][0]["kind"], "PSAL")
        self.assertEqual(job["addcont"], [])
        self.assertEqual([f["path"] for f in job["files"]], [
            "fakelib/libSceAppContent.sprx",
            "fakelib/libSceNpEntitlementAccess.sprx",
            "fakelib/libSceGameUpdate.sprx",
            "dlc_emu.ini",
        ])
        self.assertNotIn("mount_point", job["ini"])

    def test_prepare_refuses_unknown_picked_folder_and_no_dlc(self):
        with self.assertRaises(dlcemu.DlcemuError):
            self.prepare(dlc_folders=["EP9000-PPSA01521_00-UNKNOWN0000000-ac"])
        self.make_game("PPSA99999-app0_Empty")
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.prepare("PPSA99999-app0_Empty")
        self.assertIn("No DLC dump folders", str(ctx.exception))

    def test_prepare_refuses_bad_tool_digest_and_uses_cached_zip(self):
        bad = make_release(self.zip_bytes, digest="0" * 64)
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            dlcemu.prepare(GAME, release=bad)
        self.assertIn("SHA-256", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tools, "dlc_emu_0.3.zip")))
        no_asset = {"tag_name": "0.3", "assets": [{"name": "readme.txt", "browser_download_url": "x"}]}
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.prepare(GAME, release=no_asset)
        self.prepare()
        first = len(self.downloads)
        self.assertEqual(first, 2)  # the bad-digest try and the good download
        self.prepare()
        self.assertEqual(len(self.downloads), first)  # the checked zip in data/tools is reused

    def test_parse_and_build_ini_preserve_existing_entries_and_check_limit(self):
        existing = "# my list\n[PSAL]\ncontent_id=%s\ndownload_status=NO_EXTRA_DATA\n" % CID2
        sections = dlcemu.parse_ini(existing)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["section"], "PSAL")
        self.assertEqual(sections[0]["keys"]["content_id"], CID2)
        text = dlcemu.build_ini(
            [{"kind": "PSAC", "contentId": CID1, "mountPoint": "/app0/addcont0"}],
            existing, GAME,
        )
        self.assertTrue(text.startswith("# my list"))
        self.assertIn("mount_point=/app0/addcont0", text)
        self.assertEqual(len(dlcemu.parse_ini(text)), 2)
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.build_ini(
                [{"kind": "PSAL", "contentId": CID1}], "x" * (32 * 1024), GAME,
            )


# -- setup --------------------------------------------------------------------

class SetupTests(DlcEmuBase):
    def setUp(self):
        super().setUp()
        self.remote_game()
        self.job = self.prepare()

    def setup(self, **kwargs):
        kwargs.setdefault("remote_folder", REMOTE_GAME)
        kwargs.setdefault("check_running", False)
        return dlcemu.setup(CFG, kwargs.pop("job", self.job), **kwargs)

    def test_setup_uploads_checks_and_reports(self):
        result = self.setup()
        self.assertTrue(result["ok"])
        self.assertTrue(result["verified"])
        self.assertEqual(result["remote"], REMOTE_GAME)
        self.assertEqual(result["uploadedCount"], 7)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["addcont"], ["addcont0"])
        expected = {REMOTE_GAME + "/" + f["path"] for f in self.job["files"]}
        self.assertEqual(set(self.ftp.uploads), expected)
        self.assertEqual(set(result["uploaded"]), {f["path"] for f in self.job["files"]})
        self.assertEqual(self.ftp.uploads[-1], REMOTE_GAME + "/dlc_emu.ini")
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/dlc_emu.ini"].decode("utf-8"), self.job["ini"])
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/addcont0/data/chunk.dat"], b"0123456789")
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/fakelib/libSceGameUpdate.sprx"], b"nolog:libSceGameUpdate.sprx")
        self.assertNotIn(REMOTE_GAME + "/addcont0/decrypted/old.elf", self.ftp.files)
        self.assertTrue(self.ftp.files[REMOTE_GAME + "/eboot.bin"])
        self.assertEqual(result["backup"], "")
        self.assertIn("DLC set up for %s" % GAME, result["message"])
        self.assertIn("dlc_emu.ini", result["message"])
        self.assertEqual(len(result["nextSteps"]), 4)
        self.assertEqual(len(self.history), 1)
        self.assertEqual(self.history[0][0][0], "dlc")

    def test_setup_second_run_skips_equal_files(self):
        self.setup()
        uploads = len(self.ftp.uploads)
        result = self.setup()
        self.assertEqual(result["uploadedCount"], 0)
        self.assertEqual(result["skipped"], 7)
        self.assertEqual(len(self.ftp.uploads), uploads)
        self.assertEqual(result["backup"], "")

    def test_setup_buys_old_ini_and_module_backup_and_replaces_them(self):
        old_ini = b"[PSAC]\ncontent_id=OLD\n"
        old_module = b"OLD-MODULE"
        self.ftp.files[REMOTE_GAME + "/dlc_emu.ini"] = old_ini
        self.ftp.makedirs(REMOTE_GAME + "/fakelib")
        self.ftp.files[REMOTE_GAME + "/fakelib/libSceAppContent.sprx"] = old_module
        result = self.setup()
        self.assertEqual(result["uploadedCount"], 7)
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/dlc_emu.ini"].decode("utf-8"), self.job["ini"])
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/fakelib/libSceAppContent.sprx"], b"nolog:libSceAppContent.sprx")
        backup_dir = os.path.join(self.backups, "dlcemu", self.job["token"], "ps5")
        self.assertEqual(result["backup"], "backups/dlcemu/%s/ps5" % self.job["token"])
        with open(os.path.join(backup_dir, "dlc_emu.ini"), "rb") as handle:
            self.assertEqual(handle.read(), old_ini)
        with open(os.path.join(backup_dir, "fakelib", "libSceAppContent.sprx"), "rb") as handle:
            self.assertEqual(handle.read(), old_module)

    def test_setup_rolls_back_new_files_on_size_failure(self):
        self.ftp.shorten.add(REMOTE_GAME + "/fakelib/libSceGameUpdate.sprx")
        before = dict(self.ftp.files)
        before_dirs = set(self.ftp.dirs)
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.setup()
        self.assertIn("put back as they were", str(ctx.exception))
        self.assertEqual(self.ftp.files, before)
        self.assertEqual(self.ftp.dirs, before_dirs)
        self.assertNotIn(REMOTE_GAME + "/dlc_emu.ini", self.ftp.files)
        self.assertFalse(any(p.startswith(REMOTE_GAME + "/addcont0/") for p in self.ftp.files))
        self.assertEqual(len(self.history), 0)

    def test_setup_rolls_back_hash_failure_and_restores_replaced_files(self):
        old_ini = b"[PSAL]\ncontent_id=OLD\n"
        old_module = b"OLD-MODULE"
        self.ftp.files[REMOTE_GAME + "/dlc_emu.ini"] = old_ini
        self.ftp.makedirs(REMOTE_GAME + "/fakelib")
        self.ftp.files[REMOTE_GAME + "/fakelib/libSceAppContent.sprx"] = old_module
        self.ftp.rehash.add(REMOTE_GAME + "/fakelib/libSceNpEntitlementAccess.sprx")
        self.ftp.rehash.add(REMOTE_GAME + "/addcont0/data/chunk.dat")
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.setup()
        message = str(ctx.exception)
        self.assertIn("SHA-256", message)
        self.assertIn("put back as they were", message)
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/dlc_emu.ini"], old_ini)
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/fakelib/libSceAppContent.sprx"], old_module)
        self.assertNotIn(REMOTE_GAME + "/fakelib/libSceNpEntitlementAccess.sprx", self.ftp.files)
        self.assertFalse(any(p.startswith(REMOTE_GAME + "/addcont0") for p in self.ftp.files))
        self.assertFalse(any(p.startswith(REMOTE_GAME + "/addcont0") for p in self.ftp.dirs))
        self.assertIn(REMOTE_GAME + "/fakelib", self.ftp.dirs)

    def test_setup_refuses_conflicting_addcont_folder_before_any_upload(self):
        self.ftp.makedirs(REMOTE_GAME + "/addcont0")
        self.ftp.files[REMOTE_GAME + "/addcont0/other.bin"] = b"other"
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.setup()
        self.assertIn("already has addcont0 with other files", str(ctx.exception))
        self.assertEqual(self.ftp.uploads, [])
        self.assertEqual(self.ftp.files[REMOTE_GAME + "/addcont0/other.bin"], b"other")

    def test_setup_skips_identical_addcont_folder_from_earlier_run(self):
        self.setup()
        # remove only the ini and modules so the addcont folder alone is checked
        self.ftp.files.pop(REMOTE_GAME + "/dlc_emu.ini")
        for module in dlcemu.MODULES:
            self.ftp.files.pop(REMOTE_GAME + "/fakelib/" + module)
        self.ftp.uploads.clear()
        result = self.setup()
        self.assertEqual(result["uploadedCount"], 4)
        self.assertEqual(result["skipped"], 3)
        self.assertFalse(any("/addcont0/" in p for p in self.ftp.uploads))

    def test_setup_refuses_missing_remote_game_folder(self):
        self.ftp.dirs = {"/", "/data", "/data/homebrew"}
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.setup()
        self.assertIn("not on the PS5", str(ctx.exception))
        self.assertEqual(self.ftp.uploads, [])

    def test_setup_refuses_bad_remote_folders_before_ftp(self):
        for bad, game in (
            ("../evil", GAME),
            ("/data/homebrew/../etc/" + GAME, GAME),
            ("/system/homebrew/" + GAME, GAME),
            ("/data/homebrew/PPSA01521-app0_Other", GAME),
            ("/data/" + GAME, GAME),
            ("", GAME),
        ):
            with self.assertRaises(dlcemu.DlcemuError, msg=bad):
                dlcemu.safe_remote_folder(bad, game)
        self.assertEqual(dlcemu.safe_remote_folder("/mnt/usb0/homebrew/" + GAME, GAME), "/mnt/usb0/homebrew/" + GAME)
        self.assertEqual(dlcemu.safe_remote_folder("/data/homebrew/sub/" + GAME + "/", GAME), "/data/homebrew/sub/" + GAME)
        with self.assertRaises(dlcemu.DlcemuError):
            self.setup(remote_folder="../evil")
        self.assertEqual(self.ftp.uploads, [])

    def test_setup_refuses_changed_local_file_and_wrong_token(self):
        dlc_file = os.path.join(self.dumps, DLC1, "data", "chunk.dat")
        with open(dlc_file, "ab") as handle:
            handle.write(b"MORE")
        with self.assertRaises(dlcemu.DlcemuError) as ctx:
            self.setup()
        self.assertIn("changed on this PC", str(ctx.exception))
        self.assertEqual(self.ftp.uploads, [])
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.setup(CFG, "../evil", remote_folder=REMOTE_GAME, check_running=False)
        with self.assertRaises(dlcemu.DlcemuError):
            dlcemu.setup(CFG, "20260101-000000-deadbeef", remote_folder=REMOTE_GAME, check_running=False)

    def test_setup_accepts_token_and_checks_running_game(self):
        self.ftp.uploads.clear()
        result = dlcemu.setup(CFG, self.job["token"], remote_folder=REMOTE_GAME, check_running=False)
        self.assertEqual(result["uploadedCount"], 7)
        self.ftp.uploads.clear()
        with mock.patch.object(dlcemu, "running_title", return_value=True):
            with self.assertRaises(dlcemu.DlcemuError) as ctx:
                dlcemu.setup(CFG, self.job, remote_folder=REMOTE_GAME, check_running=True)
        self.assertIn("is running on the PS5", str(ctx.exception))
        self.assertEqual(self.ftp.uploads, [])
        with mock.patch.object(dlcemu, "running_title", return_value=None):
            result = dlcemu.setup(CFG, self.job, remote_folder=REMOTE_GAME, check_running=True)
        self.assertEqual(result["uploadedCount"], 0)
        self.assertEqual(result["skipped"], 7)


if __name__ == "__main__":
    unittest.main()
