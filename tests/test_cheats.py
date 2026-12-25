import json
import os
import posixpath
import tempfile
import unittest
from unittest import mock

from ps5link import cheats, ftpclient, settings

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}

INDEX_LINES = {
    "etahen/json": "PPSA01284_03.000.005.json=Returnal\nCUSA01234_01.04.json=Old Game\n",
    "etahen/shn": "PPSA05555_01.000.000.shn=SHN Game\n",
    "etahen/mc4": "CUSA05555_01.05.mc4=MC4 Game\n",
    "goldhen/json": "CUSA09999_01.20.json=Gold Game\n",
    "onionhen/json": "PPSA01284_03.000.005_c25bb643.json=Returnal\nPPSA07777_02.000.000.json=Other Game\n",
    "onionhen/shn": "CUSA07777_01.00.shn=Other Old Game\n",
    "onionhen/mc4": "CUSA08888_01.00.mc4=Other MC4 Game\n",
}

JSON_CHEAT = {
    "name": "Returnal",
    "id": "PPSA01284",
    "version": "03.000.005",
    "process": "eboot.bin",
    "credits": ["Someone"],
    "mods": [
        {"name": "Infinite Health", "description": "Never lose health", "memory": []},
        {"name": "Max Money", "memory": []},
    ],
}
SHN_CHEAT = (
    '<Trainer Game="SHN Game" Moder="SHN Modder" Process="eboot.bin">'
    '<Cheat Text="Infinite Health" Description="Never lose health"><Cheatline>'
    "<Offset>1234</Offset><ValueOn>00</ValueOn><ValueOff>01</ValueOff>"
    "</Cheatline></Cheat></Trainer>"
)


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.fail_upload = None
        self.corrupt_reads = set()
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
        with open(local, "rb") as f:
            self.files[remote] = f.read()

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        self.downloaded.append(remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(self.files[remote])

    def remote_size(self, remote):
        remote = posixpath.normpath(remote)
        return len(self.files[remote]) if remote in self.files else None

    def read_text(self, remote, missing_ok=False, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        return self.files[remote][:limit].decode("utf-8", "replace")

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


def detect(running=("nexhen",), configs=("nexhen",), conflict=False):
    detected = []
    for hid in ("nexhen", "etahen", "onionhen"):
        detected.append({"id": hid, "label": hid, "config": hid in configs, "running": hid in running})
    running_ids = list(running)
    return {
        "ok": True, "running": [hid + " daemon" for hid in running_ids], "running_ids": running_ids,
        "detected": detected, "supported": ["nexhen"], "shell_ok": True, "shell_error": "",
        "ftp_error": "" if configs or running_ids else "no FTP",
        "conflict": conflict,
    }


class CheatsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for key, name in (("DATA_DIR", "data"), ("BACKUP_DIR", "data/backups")):
            p = mock.patch.object(settings, key, os.path.join(self.tmp.name, name.replace("/", os.sep)))
            p.start()
            self.addCleanup(p.stop)
        self.ftp = FakeFTP()
        p = mock.patch.object(cheats.ftpclient, "PS5FTP", lambda cfg, timeout=10: self.ftp)
        p.start()
        self.addCleanup(p.stop)
        self.hen = detect()
        p = mock.patch.object(cheats.hens, "detect", lambda cfg: self.hen)
        p.start()
        self.addCleanup(p.stop)
        self.local_files = {}
        self.fetch_calls = []

        def fake_http(url, limit=cheats.INDEX_MAX_BYTES, timeout=cheats.HTTP_TIMEOUT):
            self.fetch_calls.append(url)
            for key, data in self.local_files.items():
                if url.endswith("/" + key):
                    return data
            raise cheats.CheatsError("GitHub answered HTTP 404 for %s." % url)

        p = mock.patch.object(cheats, "_http_get", fake_http)
        p.start()
        self.addCleanup(p.stop)

    def patch_index(self, lines=None):
        lines = INDEX_LINES if lines is None else lines

        self.text_calls = []

        def fake_text(url):
            self.text_calls.append(url)
            for key, text in lines.items():
                source, fmt = key.split("/")
                if url == cheats._index_url(cheats.SOURCE_BY_ID[source], fmt):
                    return text
            return ""

        p = mock.patch.object(cheats, "_fetch_text", fake_text)
        p.start()
        self.addCleanup(p.stop)


class IndexTests(CheatsBase):
    def test_parse_index_reads_name_title_version_and_skips_bad_names(self):
        text = (
            "PPSA01284_03.000.005_c25bb643.json=Returnal\r\n"
            "CUSA01234_01.04.json=Old Game\n"
            "# comment without separator\n"
            "bad_name.json=No Title\n"
            "CUSA50688_01.02_.json=Odd Name\n"
            "CUSA41303_01.40 .shn=Space Name\n"
            "CUSA01234_01.04.shn=Wrong format\n"
        )
        rows = cheats.parse_index(text, "onionhen", "json")
        self.assertEqual([r["file"] for r in rows], [
            "PPSA01284_03.000.005_c25bb643.json", "CUSA01234_01.04.json",
        ])
        first = rows[0]
        self.assertEqual(first["titleId"], "PPSA01284")
        self.assertEqual(first["version"], "03.000.005")
        self.assertEqual(first["extra"], "c25bb643")
        self.assertEqual(first["game"], "Returnal")
        self.assertEqual(first["sourceName"], "OnionHEN")
        self.assertEqual(rows[1]["extra"], "")
        with self.assertRaises(cheats.CheatsError):
            cheats.parse_index("x", "unknown", "json")

    def test_load_index_fetches_all_nine_lists_and_caches(self):
        self.patch_index()
        data = cheats.load_index()
        self.assertFalse(data["cached"])
        self.assertEqual(data["errors"], [])
        self.assertEqual(len(self.text_calls), 9)
        self.assertEqual(len(data["entries"]), 9)
        self.assertEqual(data["entries"], sorted(
            data["entries"],
            key=lambda item: (item["game"].lower(), item["titleId"], item["source"], item["format"], item["file"]),
        ))
        self.assertTrue(os.path.isfile(cheats.index_path()))
        again = cheats.load_index()
        self.assertTrue(again["cached"])
        self.assertEqual(len(self.text_calls), 9)
        refreshed = cheats.load_index(refresh=True)
        self.assertFalse(refreshed["cached"])
        self.assertEqual(len(self.text_calls), 18)

    def test_one_failed_list_is_reported_and_the_others_load(self):
        self.patch_index()
        real = cheats._fetch_text

        def flaky(url):
            if url.endswith("/shn.txt") and "PS5_Cheats" in url:
                raise cheats.CheatsError("GitHub answered HTTP 500.")
            return real(url)

        with mock.patch.object(cheats, "_fetch_text", flaky):
            data = cheats.load_index(refresh=True)
        self.assertEqual(len(data["entries"]), 8)
        self.assertEqual(len(data["errors"]), 1)
        self.assertIn("etaHEN shn list", data["errors"][0])

    def test_offline_without_cache_is_an_error_and_with_cache_is_stale(self):
        with mock.patch.object(cheats, "_fetch_text", side_effect=cheats.CheatsError("offline")):
            with self.assertRaises(cheats.CheatsError) as ctx:
                cheats.load_index()
            self.assertIn("Could not reach the cheat lists", str(ctx.exception))
            self.patch_index()
            cheats.load_index()
        with mock.patch.object(cheats, "_fetch_text", side_effect=cheats.CheatsError("offline")):
            data = cheats.load_index(refresh=True)
        self.assertTrue(data["stale"])
        self.assertTrue(data["cached"])
        self.assertEqual(len(data["entries"]), 9)
        self.assertEqual(len(data["errors"]), 9)

    def test_bad_cache_file_is_ignored(self):
        os.makedirs(os.path.dirname(cheats.index_path()), exist_ok=True)
        with open(cheats.index_path(), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.patch_index()
        data = cheats.load_index()
        self.assertEqual(len(data["entries"]), 9)

    def test_find_entry_validates_the_key(self):
        self.patch_index()
        cheats.load_index()
        entry = cheats.find_entry("onionhen", "json", "PPSA01284_03.000.005_c25bb643.json")
        self.assertEqual(entry["titleId"], "PPSA01284")
        for args in (
            ("onionhen", "json", "../../etc/passwd"),
            ("onionhen", "exe", "PPSA01284_03.000.005_c25bb643.json"),
            ("nope", "json", "PPSA01284_03.000.005_c25bb643.json"),
            ("onionhen", "json", "PPSA09999_01.000.000.json"),
        ):
            with self.assertRaises(cheats.CheatsError):
                cheats.find_entry(*args)


class VersionTests(unittest.TestCase):
    def test_version_parts_match_nexhen(self):
        self.assertEqual(cheats.version_parts("01.004.000"), [1, 4, 0])
        self.assertEqual(cheats.version_parts("1.026.000"), [1, 26, 0])
        self.assertEqual(cheats.version_parts("01.01"), [1, 1])
        self.assertEqual(cheats.version_parts(""), [])
        self.assertEqual(cheats.version_parts("01.04b"), [1, 4])

    def test_version_state(self):
        self.assertEqual(cheats.version_state("", "03.000.005"), "any")
        self.assertEqual(cheats.version_state("03.000.005", "3.000.005"), "match")
        self.assertEqual(cheats.version_state("01.004", "01.004.000"), "other")
        self.assertEqual(cheats.version_state("01.05", "01.04"), "other")
        self.assertEqual(cheats.version_state("01.04", ""), "unknown")


class HenTargetTests(CheatsBase):
    def test_running_hen_is_used(self):
        self.hen = detect(running=("etahen",), configs=("nexhen", "etahen"))
        info = cheats.detect_hen(CFG)
        self.assertEqual(info["id"], "etahen")
        self.assertEqual(info["how"], "process")
        self.assertFalse(info["conflict"])

    def test_single_config_is_used_when_shsrv_is_off(self):
        self.hen = detect(running=(), configs=("nexhen",))
        info = cheats.detect_hen(CFG)
        self.assertEqual(info["id"], "nexhen")
        self.assertEqual(info["how"], "config")

    def test_no_hen_found(self):
        self.hen = detect(running=(), configs=())
        info = cheats.detect_hen(CFG)
        self.assertEqual(info["id"], "")
        self.assertEqual(info["root"], "")

    def test_two_running_hens_is_a_conflict(self):
        self.hen = detect(running=("nexhen", "onionhen"), configs=("nexhen", "onionhen"))
        info = cheats.detect_hen(CFG)
        self.assertTrue(info["conflict"])
        self.assertEqual(info["id"], "")

    def test_remote_paths_for_each_hen(self):
        entry = cheats.parse_index("PPSA01284_03.000.005.json=Returnal", "etahen", "json")[0]
        self.assertEqual(cheats.remote_path("nexhen", entry), "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json")
        self.assertEqual(cheats.remote_path("etahen", entry), "/data/etaHEN/cheats/json/PPSA01284_03.000.005.json")
        self.assertEqual(cheats.remote_path("onionhen", entry), "/data/OnionHEN/cheats/PPSA01284_03.000.005.json")
        onion = cheats.parse_index("PPSA01284_03.000.005.json=Returnal", "onionhen", "json")[0]
        self.assertEqual(cheats.remote_path("nexhen", onion), "/data/nexHEN/cheats/OnionHEN/PPSA01284_03.000.005.json")
        with self.assertRaises(cheats.CheatsError):
            cheats.remote_path("goldhen", entry)
        bad = dict(entry, file="../evil.json")
        with self.assertRaises(cheats.CheatsError):
            cheats.remote_path("nexhen", bad)

    def test_steps_for_each_hen(self):
        self.assertIn("nexHEN Toolbox", " ".join(cheats.steps("nexhen", "PPSA01284", "03.000.005")))
        self.assertIn("PPSA01284 03.000.005", cheats.steps("nexhen", "PPSA01284", "03.000.005")[0])
        self.assertIn("etaHEN Toolbox", " ".join(cheats.steps("etahen")))
        self.assertIn("OnionHEN", " ".join(cheats.steps("onionhen")))
        self.assertIn("No known HEN", cheats.steps("")[0])


class ContextTests(CheatsBase):
    def setUp(self):
        super().setUp()
        self.ftp.add_file("/user/appmeta/PPSA01284/param.json", json.dumps({
            "contentVersion": "03.000.005",
            "localizedParameters": {"en-US": {"titleName": "Returnal"}},
        }))
        self.ftp.add_file("/user/appmeta/CUSA03817/param.json", json.dumps({
            "contentVersion": "01.00", "localizedParameters": {"en-US": {"titleName": "Tales"}},
        }))
        self.ftp.add_file("/user/app/PPSA09999/sce_sys/param.json", json.dumps({
            "contentVersion": "01.010.000", "localizedParameters": {"en-US": {"titleName": "Fallback Game"}},
        }))
        self.ftp.add_file("/user/appmeta/PPSA09999/param.json", "{broken")
        self.ftp.add_file("/user/appmeta/notatitle/param.json", "{}")
        p = mock.patch.object(cheats, "_dumper_library", lambda cfg: {
            "titles": [
                {"titleId": "PPSA01284", "title": "Returnal", "version": "03.000.005", "isPs4": False, "isRunning": True},
                {"titleId": "CUSA03817", "title": "Tales", "isPs4": True, "isRunning": False},
                {"titleId": "PPSA07777", "title": "Only In Dumper", "version": "02.000.000", "isRunning": False},
            ]
        })
        p.start()
        self.addCleanup(p.stop)

    def test_context_reads_titles_versions_and_the_running_game(self):
        data = cheats.context(CFG)
        self.assertTrue(data["ok"])
        self.assertEqual(data["hen"]["id"], "nexhen")
        self.assertEqual(data["hen"]["root"], "/data/nexHEN/cheats")
        self.assertEqual([g["titleId"] for g in data["running"]], ["PPSA01284"])
        self.assertEqual(data["running"][0]["version"], "03.000.005")
        by_id = {row["titleId"]: row for row in data["titles"]}
        self.assertEqual(by_id["PPSA01284"]["title"], "Returnal")
        self.assertEqual(by_id["PPSA01284"]["version"], "03.000.005")
        self.assertTrue(by_id["PPSA01284"]["isRunning"])
        self.assertEqual(by_id["CUSA03817"]["version"], "01.00")
        self.assertTrue(by_id["CUSA03817"]["isPs4"])
        self.assertEqual(by_id["PPSA09999"]["title"], "Fallback Game")
        self.assertEqual(by_id["PPSA09999"]["version"], "01.010.000")
        self.assertEqual(by_id["PPSA07777"]["title"], "Only In Dumper")
        self.assertEqual(by_id["PPSA07777"]["version"], "02.000.000")
        self.assertNotIn("notatitle", by_id)
        self.assertEqual(data["titles"][0]["titleId"], "PPSA01284")
        self.assertTrue(data["steps"])
        self.assertEqual(data["notes"], [])

    def test_context_without_dumper_says_so(self):
        with mock.patch.object(cheats, "_dumper_library", lambda cfg: None):
            data = cheats.context(CFG)
        self.assertEqual(data["running"], [])
        self.assertTrue(any("App Dumper is off" in line for line in data["notes"]))
        self.assertTrue(all(not row["isRunning"] for row in data["titles"]))

    def test_context_with_no_hen_explains_it(self):
        self.hen = detect(running=(), configs=())
        data = cheats.context(CFG)
        self.assertEqual(data["hen"]["id"], "")
        self.assertTrue(any("No known HEN" in line for line in data["notes"]))


class InfoAndLocalTests(CheatsBase):
    def entry(self, source="etahen", fmt="json", file="PPSA01284_03.000.005.json"):
        return cheats.find_entry(source, fmt, file)

    def setUp(self):
        super().setUp()
        self.patch_index()
        cheats.load_index()
        self.local_files.update({
            "json/PPSA01284_03.000.005.json": json.dumps(JSON_CHEAT).encode("utf-8"),
            "shn/PPSA05555_01.000.000.shn": SHN_CHEAT.encode("utf-8"),
            "mc4/CUSA05555_01.05.mc4": b"\x00encrypted-bytes",
        })

    def test_json_info(self):
        info = cheats.info(self.entry())
        self.assertFalse(info["locked"])
        self.assertEqual(info["game"], "Returnal")
        self.assertEqual(info["titleId"], "PPSA01284")
        self.assertEqual(info["version"], "03.000.005")
        self.assertEqual(info["process"], "eboot.bin")
        self.assertEqual(info["credits"], ["Someone"])
        self.assertEqual([m["name"] for m in info["mods"]], ["Infinite Health", "Max Money"])
        self.assertEqual(info["mods"][0]["description"], "Never lose health")
        self.assertTrue(os.path.isfile(os.path.join(settings.DATA_DIR, "cheats", "files", "etahen", "PPSA01284_03.000.005.json")))

    def test_shn_info(self):
        info = cheats.info(self.entry("etahen", "shn", "PPSA05555_01.000.000.shn"))
        self.assertFalse(info["locked"])
        self.assertEqual(info["game"], "SHN Game")
        self.assertEqual(info["credits"], ["SHN Modder"])
        self.assertEqual(info["mods"], [{"name": "Infinite Health", "description": "Never lose health"}])

    def test_mc4_info_is_locked(self):
        info = cheats.info(self.entry("etahen", "mc4", "CUSA05555_01.05.mc4"))
        self.assertTrue(info["locked"])
        self.assertEqual(info["mods"], [])
        self.assertIn("encrypted", info["message"])

    def test_broken_json_and_xml_give_clear_errors(self):
        self.local_files["json/PPSA01284_03.000.005.json"] = b"{not json"
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.info(self.entry())
        self.assertIn("not valid JSON", str(ctx.exception))
        self.local_files["shn/PPSA05555_01.000.000.shn"] = b"<Trainer"
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.info(self.entry("etahen", "shn", "PPSA05555_01.000.000.shn"))
        self.assertIn("not valid XML", str(ctx.exception))

    def test_download_falls_back_to_the_cdn_mirror(self):
        real_http = cheats._http_get

        def only_cdn(url, limit=cheats.INDEX_MAX_BYTES, timeout=cheats.HTTP_TIMEOUT):
            if "raw.githubusercontent.com" in url:
                raise cheats.CheatsError("GitHub answered HTTP 404.")
            return real_http(url, limit, timeout)

        with mock.patch.object(cheats, "_http_get", only_cdn):
            info = cheats.info(self.entry())
        self.assertEqual(info["game"], "Returnal")
        self.assertTrue(any("cdn.jsdelivr.net" in url for url in self.fetch_calls))

    def test_download_error_names_the_file(self):
        self.local_files.clear()
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.info(self.entry())
        self.assertIn("Could not download PPSA01284_03.000.005.json", str(ctx.exception))


class SendTests(CheatsBase):
    def setUp(self):
        super().setUp()
        self.patch_index()
        self.local_files.update({
            "json/PPSA01284_03.000.005.json": json.dumps(JSON_CHEAT).encode("utf-8"),
            "json/PPSA01284_03.000.005_c25bb643.json": json.dumps(JSON_CHEAT).encode("utf-8"),
            "json/CUSA09999_01.20.json": json.dumps({
                "name": "Gold Game", "id": "CUSA09999", "version": "01.20", "mods": [],
            }).encode("utf-8"),
        })

    def send_files(self, files=None, **kwargs):
        files = files if files is not None else [{
            "source": "etahen", "format": "json", "file": "PPSA01284_03.000.005.json",
        }]
        kwargs.setdefault("title_id", "PPSA01284")
        kwargs.setdefault("installed_version", "03.000.005")
        return cheats.send(CFG, files, **kwargs)

    def test_send_downloads_uploads_and_verifies_to_nexhen(self):
        res = self.send_files()
        remote = "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json"
        self.assertEqual(len(res["sent"]), 1)
        item = res["sent"][0]
        self.assertEqual(item["remote"], remote)
        self.assertEqual(item["size"], len(self.ftp.files[remote]))
        self.assertEqual(item["backup"], "")
        self.assertFalse(item["replaced"])
        self.assertEqual(self.ftp.files[remote], json.dumps(JSON_CHEAT).encode("utf-8"))
        self.assertEqual(res["hen"]["id"], "nexhen")
        self.assertEqual(res["hen"]["root"], "/data/nexHEN/cheats")
        self.assertEqual(res["titleId"], "PPSA01284")
        self.assertEqual(res["version"], "03.000.005")
        self.assertIn("Sent 1 cheat file for Returnal (PPSA01284 03.000.005)", res["message"])
        self.assertIn("/data/nexHEN/cheats", res["message"])
        self.assertEqual(res["steps"], cheats.steps("nexhen", "PPSA01284", "03.000.005"))
        self.assertTrue(os.path.isfile(os.path.join(settings.DATA_DIR, "cheats", "files", "etahen", "PPSA01284_03.000.005.json")))

    def test_send_refuses_other_version_until_force_is_on(self):
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files(installed_version="01.000.000")
        self.assertIn("for game version 03.000.005", str(ctx.exception))
        self.assertIn("installed version is 01.000.000", str(ctx.exception))
        self.assertEqual(self.ftp.files, {})
        res = self.send_files(installed_version="01.000.000", force=True)
        self.assertEqual(len(res["sent"]), 1)

    def test_send_refuses_unknown_version_until_force_is_on(self):
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files(installed_version="")
        self.assertIn("is not known", str(ctx.exception))
        self.assertEqual(self.ftp.files, {})
        res = self.send_files(installed_version="", force=True)
        self.assertEqual(len(res["sent"]), 1)

    def test_send_replaces_and_backs_up_the_old_file_first(self):
        remote = "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json"
        self.ftp.add_file(remote, b"old cheat bytes")
        res = self.send_files()
        item = res["sent"][0]
        self.assertTrue(item["replaced"])
        self.assertTrue(item["backup"].startswith("backups/cheats/"))
        self.assertIn("-etahen-PPSA01284_03.000.005.json", item["backup"])
        with open(os.path.join(settings.DATA_DIR, item["backup"].replace("/", os.sep)), "rb") as f:
            self.assertEqual(f.read(), b"old cheat bytes")
        self.assertNotEqual(self.ftp.files[remote], b"old cheat bytes")

    def test_bad_read_back_rolls_back_to_the_old_file(self):
        remote = "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json"
        self.ftp.add_file(remote, b"old cheat bytes")
        self.ftp.corrupt_reads.add(remote)
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files()
        self.assertIn("does not match", str(ctx.exception))
        self.assertEqual(self.ftp.files[remote], b"old cheat bytes")

    def test_upload_failure_removes_the_new_file_or_restores_the_old_one(self):
        self.ftp.fail_upload = lambda remote: remote.startswith("/data/nexHEN")
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files()
        self.assertIn("Could not send PPSA01284_03.000.005.json", str(ctx.exception))
        self.assertFalse(any(path.startswith("/data/nexHEN") for path in self.ftp.files))
        remote = "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json"
        self.ftp.add_file(remote, b"old cheat bytes")
        with self.assertRaises(cheats.CheatsError):
            self.send_files()
        self.assertEqual(self.ftp.files[remote], b"old cheat bytes")

    def test_send_to_etahen_and_onionhen_paths(self):
        self.hen = detect(running=("etahen",), configs=("etahen",))
        res = self.send_files()
        self.assertEqual(res["sent"][0]["remote"], "/data/etaHEN/cheats/json/PPSA01284_03.000.005.json")
        self.assertIn("/data/etaHEN/cheats/json/PPSA01284_03.000.005.json", self.ftp.files)
        self.assertTrue(any("etaHEN Toolbox" in line for line in res["steps"]))
        self.hen = detect(running=("onionhen",), configs=("onionhen",))
        files = [{"source": "onionhen", "format": "json", "file": "PPSA01284_03.000.005_c25bb643.json"}]
        res = self.send_files(files)
        self.assertEqual(res["sent"][0]["remote"], "/data/OnionHEN/cheats/PPSA01284_03.000.005_c25bb643.json")
        self.assertIn("/data/OnionHEN/cheats/PPSA01284_03.000.005_c25bb643.json", self.ftp.files)

    def test_send_refuses_without_a_hen_or_with_two_hens(self):
        self.hen = detect(running=(), configs=())
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files()
        self.assertIn("No known HEN", str(ctx.exception))
        self.hen = detect(running=("nexhen", "etahen"), configs=("nexhen", "etahen"))
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files()
        self.assertIn("More than one HEN", str(ctx.exception))
        self.assertEqual(self.ftp.files, {})

    def test_send_validates_input(self):
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.send(CFG, [])
        self.assertIn("Pick at least one", str(ctx.exception))
        with self.assertRaises(cheats.CheatsError):
            cheats.send(CFG, [{"source": "etahen", "format": "json", "file": "x.json"}] * 21)
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files([{"source": "etahen", "format": "json", "file": "missing.json"}])
        self.assertIn("not in the cheat list", str(ctx.exception))
        with self.assertRaises(cheats.CheatsError) as ctx:
            self.send_files(title_id="CUSA09999")
        self.assertIn("not for CUSA09999", str(ctx.exception))
        files = [{"source": "goldhen", "format": "json", "file": "CUSA09999_01.20.json"}]
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.send(CFG, files, title_id="bad", installed_version="01.20")
        self.assertIn("not valid", str(ctx.exception))


class Ps5FilesTests(CheatsBase):
    def test_list_and_remove_files_on_ps5(self):
        self.ftp.add_file("/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json", b"cheat-a")
        self.ftp.add_file("/data/nexHEN/cheats/GoldHEN/CUSA09999_01.20.json", b"cheat-b")
        self.ftp.add_file("/data/nexHEN/config.ini", b"[general]\n")
        data = cheats.list_ps5(CFG)
        self.assertEqual(data["error"], "")
        self.assertEqual(data["root"], "/data/nexHEN/cheats")
        self.assertEqual([item["name"] for item in data["files"]], [
            "PPSA01284_03.000.005.json", "CUSA09999_01.20.json",
        ])
        self.assertEqual(data["total"], 2)
        self.assertFalse(data["truncated"])
        res = cheats.remove(CFG, "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json")
        self.assertIn("Removed PPSA01284_03.000.005.json", res["message"])
        self.assertNotIn("/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json", self.ftp.files)
        self.assertTrue(res["backup"].startswith("backups/cheats/"))
        with open(os.path.join(settings.DATA_DIR, res["backup"].replace("/", os.sep)), "rb") as f:
            self.assertEqual(f.read(), b"cheat-a")

    def test_missing_cheat_folder_lists_empty(self):
        data = cheats.list_ps5(CFG)
        self.assertEqual(data["files"], [])
        self.assertEqual(data["total"], 0)
        self.assertFalse(data["truncated"])
        self.assertEqual(data["error"], "")

    def test_large_cheat_folder_reports_the_total_and_truncation(self):
        for index in range(5):
            self.ftp.add_file("/data/nexHEN/cheats/CUSA0000%d_01.00.json" % index, b"cheat")
        self.ftp.add_file("/data/nexHEN/cheats/OnionHEN/CUSA00009_01.00.json", b"cheat")
        with mock.patch.object(cheats, "MAX_LIST_FILES", 3):
            data = cheats.list_ps5(CFG)
        self.assertEqual(len(data["files"]), 3)
        self.assertEqual(data["total"], 6)
        self.assertTrue(data["truncated"])
        self.assertIn("/data/nexHEN/cheats/OnionHEN/CUSA00009_01.00.json", [item["path"] for item in data["files"]])

    def test_remove_refuses_paths_outside_the_cheat_folder_and_bad_names(self):
        self.ftp.add_file("/data/nexHEN/config.ini", b"[general]\n")
        self.ftp.add_file("/data/nexHEN/cheats/readme.txt", b"x")
        for path in (
            "/data/nexHEN/config.ini",
            "/data/nexHEN/cheats/../config.ini",
            "/data/nexHEN/cheats/readme.txt",
            "/data/nexHEN/cheats/",
            "",
        ):
            with self.assertRaises(cheats.CheatsError):
                cheats.remove(CFG, path)
        self.assertIn("/data/nexHEN/config.ini", self.ftp.files)
        with self.assertRaises(cheats.CheatsError) as ctx:
            cheats.remove(CFG, "/data/nexHEN/cheats/etaHEN/missing.json")
        self.assertIn("not in the cheats folder", str(ctx.exception))

    def test_list_without_hen_reports_it(self):
        self.hen = detect(running=(), configs=())
        data = cheats.list_ps5(CFG)
        self.assertEqual(data["files"], [])
        self.assertIn("No known HEN", data["error"])


if __name__ == "__main__":
    unittest.main()
