import hashlib
import json
import os
import posixpath
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

from ps5link import autoloader, dumpcompare, dumper, remotecatalog, settings, store

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeResponse:
    def __init__(self, data):
        self.data = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")

    def read(self, size=-1):
        if size is None or size < 0:
            return self.data
        return self.data[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.texts = {}
        self.makedirs("/")

    def add_dir(self, path):
        self.makedirs(path)

    def add_file(self, path, data):
        self.makedirs(posixpath.dirname(path))
        self.files[posixpath.normpath(path)] = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            from ps5link import ftpclient
            raise ftpclient.FTPError("550 no such folder: %s" % path)
        entries = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                entries.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                entries.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return entries

    def makedirs(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def upload(self, local, remote, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            from ps5link import ftpclient
            raise ftpclient.FTPError("550 no folder")
        with open(local, "rb") as f:
            self.files[remote] = f.read()

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            from ps5link import ftpclient
            raise ftpclient.FTPError("550 no file")
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(self.files[remote])

    def write_text(self, remote, text, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        self.texts[remote] = text
        self.files[remote] = text.encode("utf-8")

    def stream_sha256(self, remote_path, progress=None, should_cancel=None):
        remote = posixpath.normpath(remote_path)
        if remote not in self.files:
            from ps5link import ftpclient
            raise ftpclient.FTPError("550 no file")
        data = self.files[remote]
        if should_cancel and should_cancel():
            from ps5link import ftpclient
            raise ftpclient.FTPError("The compare was cancelled.")
        if progress:
            progress(len(data))
        return hashlib.sha256(data).hexdigest()


def wait_compare(timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        st = dumpcompare.status()
        if not st["active"] and st["state"] not in ("starting", "running"):
            return st
        time.sleep(0.02)
    raise AssertionError("compare did not finish: %s" % dumpcompare.status())


class RemoteCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="aio-catalog-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.patch = mock.patch.object(settings, "CACHE_DIR", self.temp)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def _catalog(self, kind, items):
        return {"format": remotecatalog.FORMAT, "kind": kind, "version": 1, "items": items}

    def test_refresh_store_validates_and_caches(self):
        payload = self._catalog("store", [
            {"id": "new-elf", "name": "New ELF", "author": "Dev", "category": "Tool", "description": "x",
             "repo": "https://github.com/Owner/New-ELF", "asset": "^new\\.elf$"},
            {"id": "new-app", "name": "New App", "category": "Store", "repo": "Owner/App", "kind": "app", "app_id": "PPSA12345"},
            {"id": "bad-id", "name": "Bad", "category": "Nope", "repo": "Owner/X"},
            {"id": "bad-repo", "name": "Bad", "repo": "not a repo"},
            {"id": "bad-asset", "name": "Bad", "repo": "Owner/Y", "asset": "(["},
            {"id": "new-elf", "name": "Duplicate", "repo": "Owner/Z"},
        ])
        with mock.patch.object(remotecatalog.urllib.request, "urlopen", return_value=FakeResponse(payload)):
            res = remotecatalog.refresh("store")
        self.assertEqual(res["count"], 2)
        self.assertIn("2 item", res["message"])
        items = remotecatalog.items("store")
        self.assertEqual([i["id"] for i in items], ["new-elf", "new-app"])
        self.assertEqual(items[0]["repo"], "Owner/New-ELF")
        self.assertEqual(items[0]["install_dir"], "/data/nexHEN/payloads")
        self.assertTrue(items[0]["remote"])
        self.assertEqual(items[1]["install_dir"], "/data/homebrew")
        self.assertEqual(items[1]["app_id"], "PPSA12345")
        self.assertTrue(os.path.isfile(remotecatalog._cache_path("store")))

    def test_refresh_guides_validates(self):
        payload = self._catalog("guides", [
            {"id": "guide-new", "name": "New Guide", "category": "Guide", "url": "https://example.com/new"},
            {"id": "guide-bad", "name": "Bad", "url": "ftp://example.com/file"},
            {"id": "guide-js", "name": "Bad", "url": "javascript:alert(1)"},
            {"id": "guide-cat", "name": "Odd Cat", "category": "Strange", "url": "https://example.com/cat"},
        ])
        with mock.patch.object(remotecatalog.urllib.request, "urlopen", return_value=FakeResponse(payload)):
            res = remotecatalog.refresh("guides")
        self.assertEqual(res["count"], 2)
        items = remotecatalog.items("guides")
        self.assertEqual(items[0]["category"], "Guide")
        self.assertEqual(items[1]["category"], "Guide")
        self.assertTrue(all(i["url"].startswith("https://") for i in items))

    def test_refresh_errors_and_cache_fallback(self):
        with mock.patch.object(remotecatalog.urllib.request, "urlopen",
                               side_effect=urllib.error.HTTPError("u", 404, "Not Found", {}, None)):
            with self.assertRaises(remotecatalog.RemoteCatalogError) as ctx:
                remotecatalog.refresh("store")
        self.assertIn("404", str(ctx.exception))
        with mock.patch.object(remotecatalog.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(remotecatalog.RemoteCatalogError) as ctx2:
                remotecatalog.refresh("guides")
        self.assertIn("Cannot reach GitHub", str(ctx2.exception))
        with mock.patch.object(remotecatalog.urllib.request, "urlopen",
                               return_value=FakeResponse(self._catalog("guides", [{"id": "ok-guide", "name": "OK", "url": "https://example.com"}]))):
            remotecatalog.refresh("guides")
        with mock.patch.object(remotecatalog.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            items = remotecatalog.items("guides")
        self.assertEqual([i["id"] for i in items], ["ok-guide"])
        bad = {"format": "wrong", "kind": "store", "items": []}
        with mock.patch.object(remotecatalog.urllib.request, "urlopen", return_value=FakeResponse(bad)):
            with self.assertRaises(remotecatalog.RemoteCatalogError) as ctx3:
                remotecatalog.refresh("store")
        self.assertIn("wrong format", str(ctx3.exception))
        with self.assertRaises(remotecatalog.RemoteCatalogError):
            remotecatalog.refresh("other")
        self.assertIn("online catalog", remotecatalog.status("store")["message"])

    def test_store_and_guides_merge_skip_duplicates(self):
        cat_path = os.path.join(self.temp, "catalog.json")
        res_path = os.path.join(self.temp, "resources.json")
        with open(cat_path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": [
                {"id": "existing", "name": "Existing", "category": "Tool", "repo": "Owner/Same"},
            ]}, f)
        with open(res_path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": [
                {"id": "guide-one", "name": "Guide One", "url": "https://example.com/one"},
            ]}, f)
        remote_store = [
            {"id": "existing", "name": "Dup id", "repo": "Owner/Other", "category": "Tool", "remote": True},
            {"id": "same-repo", "name": "Dup repo", "repo": "Owner/Same", "category": "Tool", "remote": True},
            {"id": "brand-new", "name": "Brand New", "repo": "Owner/New", "category": "Tool", "remote": True},
        ]
        remote_guides = [
            {"id": "guide-one", "name": "Dup id", "url": "https://example.com/other"},
            {"id": "guide-dup-url", "name": "Dup URL", "url": "https://EXAMPLE.com/one"},
            {"id": "guide-new", "name": "Guide New", "url": "https://example.com/new"},
        ]

        def fake_items(kind):
            return list(remote_store if kind == "store" else remote_guides)

        with mock.patch.object(store, "CATALOG_PATH", cat_path), \
                mock.patch.object(store, "RESOURCES_PATH", res_path), \
                mock.patch.object(store, "CUSTOM_CATALOG_PATH", os.path.join(self.temp, "custom.json")), \
                mock.patch.object(store, "_remote_catalog_items", return_value=[]), \
                mock.patch.object(remotecatalog, "items", side_effect=fake_items):
            catalog = store.load_catalog()
            guides = store.load_resources()
        self.assertEqual([i["id"] for i in catalog], ["existing", "brand-new"])
        self.assertEqual([i["id"] for i in guides], ["guide-one", "guide-new"])

    def test_shipped_catalog_files_are_valid(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "catalog.json"), "r", encoding="utf-8") as f:
            builtin = json.load(f)
        ids = {i["id"] for i in builtin["items"]}
        for new_id in ("unified-autoloader", "wamphyre-autoloader", "webkit-autoloader-x", "ftpsrv-ng", "ps5-tools"):
            self.assertIn(new_id, ids)
        for kind in ("store", "guides"):
            with open(os.path.join(root, "catalogs", kind + ".json"), "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["format"], remotecatalog.FORMAT)
            self.assertEqual(data["kind"], kind)
            items = remotecatalog._validate(kind, data["items"])
            self.assertEqual(len(items), len(data["items"]))
            self.assertGreaterEqual(len(items), 2)


class DumpCompareTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="aio-compare-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.old_dumps = settings.DUMPS_DIR
        settings.DUMPS_DIR = os.path.join(self.temp, "dumps")
        self.addCleanup(lambda: setattr(settings, "DUMPS_DIR", self.old_dumps))
        self.ftp = FakeFTP()
        self.patches = [
            mock.patch.object(dumpcompare.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        with dumpcompare._lock:
            dumpcompare._state.update({"state": "idle", "active": False, "cancel": False, "result": None})

    def local_dump(self, folder, files):
        root = os.path.join(settings.DUMPS_DIR, folder)
        for rel, data in files.items():
            path = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return root

    def remote_dump(self, root, files):
        for rel, data in files.items():
            self.ftp.add_file(posixpath.join(root, rel), data)

    def test_matching_dump_reports_all_hashes_match(self):
        folder = "CUSA12345"
        files = {"eboot.bin": b"hello-eboot", "sce_sys/param.json": b'{"title":"x"}'}
        self.local_dump(folder, files)
        self.remote_dump("/data/homebrew/" + folder, files)
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        self.assertEqual(st["state"], "done")
        r = st["result"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["matches"], 2)
        self.assertEqual(r["mismatches"], 0)
        self.assertEqual(r["ps5Path"], "/data/homebrew/CUSA12345")
        self.assertEqual(r["mount"], "/data")
        self.assertIn("all hashes match", st["message"])

    def test_differences_are_reported_per_file(self):
        folder = "CUSA12345"
        self.local_dump(folder, {
            "eboot.bin": b"hello", "sce_sys/param.json": b"{}", "only-pc.bin": b"pc",
        })
        self.remote_dump("/data/homebrew/" + folder, {
            "eboot.bin": b"world",          # same size, different hash
            "sce_sys/param.json": b"{'x':1}",  # different size
            "only-ps5.txt": b"ps5",         # extra on PS5
        })
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        r = st["result"]
        self.assertFalse(r["ok"])
        self.assertEqual(r["matches"], 0)
        self.assertEqual(r["missingOnPs5"], 1)
        self.assertEqual(r["extraOnPs5"], 1)
        self.assertEqual(r["otherMismatches"], 2)
        self.assertEqual(r["mismatches"], 4)
        kinds = {row["file"]: row["kind"] for row in r["mismatchRows"]}
        self.assertEqual(kinds["eboot.bin"], "hash")
        self.assertEqual(kinds["only-pc.bin"], "missing_on_ps5")
        self.assertEqual(kinds["only-ps5.txt"], "extra_on_ps5")
        self.assertEqual(kinds["sce_sys/param.json"], "size")
        self.assertIn("differ", st["message"])
        self.assertNotIn("4 files differ", st["message"])

    def test_dlc_folder_found_on_usb_dump_subfolder(self):
        folder = "EP9000-CUSA12345_00-TEST-ac"
        files = {"sce_sys/param.json": b"{}"}
        self.local_dump(folder, files)
        self.remote_dump("/mnt/usb1/homebrew/ps5-app-dumper/dumps/" + folder, files)
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        self.assertEqual(st["state"], "done")
        self.assertEqual(st["result"]["mount"], "/mnt/usb1")
        self.assertEqual(st["result"]["ps5Path"], "/mnt/usb1/homebrew/ps5-app-dumper/dumps/" + folder)
        self.assertTrue(st["result"]["ok"])

    def test_mount_can_be_given_and_missing_copy_is_clear(self):
        folder = "CUSA12345"
        self.local_dump(folder, {"eboot.bin": b"x"})
        self.remote_dump("/mnt/usb2/homebrew/" + folder, {"eboot.bin": b"x"})
        dumpcompare.start(CFG, folder, mount="/mnt/usb2")
        st = wait_compare()
        self.assertTrue(st["result"]["ok"])
        dumpcompare.start(CFG, folder, mount="/mnt/usb0")
        st2 = wait_compare()
        self.assertEqual(st2["state"], "error")
        self.assertIn("not found on the PS5", st2["error"])

    def test_more_than_one_copy_needs_cleanup(self):
        folder = "CUSA12345"
        self.local_dump(folder, {"eboot.bin": b"x"})
        self.remote_dump("/data/homebrew/" + folder, {"eboot.bin": b"x"})
        self.remote_dump("/mnt/usb0/homebrew/" + folder, {"eboot.bin": b"x"})
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        self.assertEqual(st["state"], "error")
        self.assertIn("more than one place", st["error"])

    def test_no_copy_on_ps5_reports_error(self):
        folder = "CUSA12345"
        self.local_dump(folder, {"eboot.bin": b"x"})
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        self.assertEqual(st["state"], "error")
        self.assertIn("was not found on the PS5", st["error"])

    def test_all_files_are_hashed_with_no_size_or_count_limit(self):
        folder = "CUSA12345"
        self.local_dump(folder, {"eboot.bin": b"12345", "other.bin": b"12345"})
        self.remote_dump("/data/homebrew/" + folder, {"eboot.bin": b"12345", "other.bin": b"12345"})
        self.assertFalse(hasattr(dumpcompare, "MAX_HASH_BYTES"))
        self.assertFalse(hasattr(dumpcompare, "MAX_FILES"))
        dumpcompare.start(CFG, folder)
        st = wait_compare()
        r = st["result"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["matches"], 2)
        self.assertEqual(r["hashSkipped"], 0)
        self.assertEqual(r["skippedRows"], [])
        self.assertIn("all hashes match", st["message"])

    def test_cancel_stops_job_without_changes(self):
        folder = "CUSA12345"
        self.local_dump(folder, {"eboot.bin": b"x" * 1000})
        self.remote_dump("/data/homebrew/" + folder, {"eboot.bin": b"x" * 1000})
        original = self.ftp.stream_sha256
        started = threading.Event()

        def slow(remote, progress=None, should_cancel=None):
            started.set()
            for _ in range(300):
                if should_cancel and should_cancel():
                    from ps5link import ftpclient
                    raise ftpclient.FTPError("The compare was cancelled.")
                time.sleep(0.01)
            return original(remote, progress, should_cancel)

        self.ftp.stream_sha256 = slow
        dumpcompare.start(CFG, folder)
        self.assertTrue(started.wait(2))
        self.assertTrue(dumpcompare.cancel())
        st = wait_compare()
        self.assertEqual(st["state"], "cancelled")
        self.assertIn("stopped", st["message"])
        self.assertFalse(dumpcompare.cancel())

    def test_start_rejects_bad_input(self):
        folder = "CUSA12345"
        with self.assertRaises(dumpcompare.DumpCompareError):
            dumpcompare.start({"host": ""}, folder)
        with self.assertRaises(dumpcompare.DumpCompareError):
            dumpcompare.start(CFG, folder)  # not on this PC
        self.local_dump(folder, {"eboot.bin": b"x"})
        with self.assertRaises(dumpcompare.DumpCompareError):
            dumpcompare.start(CFG, "../bad")
        with self.assertRaises(dumpcompare.DumpCompareError):
            dumpcompare.start(CFG, folder, mount="/mnt/usb9")


class AutoloadUsbTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="aio-autoload-")
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.lib = os.path.join(self.temp, "payloads")
        self.tmp = os.path.join(self.temp, "tmp")
        os.makedirs(self.lib)
        os.makedirs(self.tmp)
        self.patches = [
            mock.patch.object(autoloader.settings, "LIB_DIR", self.lib),
            mock.patch.object(autoloader.settings, "TMP_DIR", self.tmp),
            mock.patch.object(autoloader.settings, "ensure_dirs", lambda: None),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        with open(os.path.join(self.lib, "lib.elf"), "wb") as f:
            f.write(b"library-payload")
        self.ftp = FakeFTP()
        self.ftp.add_dir("/mnt/usb0")
        self.ftp.add_file("/data/nexHEN/payloads/ps5.elf", b"ps5-payload")
        self.ftp.add_file("/data/ps5_autoloader/fromauto.elf", b"autoload-payload")
        patch = mock.patch.object(autoloader.ftpclient, "PS5FTP", side_effect=lambda cfg: self.ftp)
        patch.start()
        self.addCleanup(patch.stop)

    def test_save_to_usb_writes_folder_payloads_and_txt(self):
        res = autoloader.save_autoload(
            CFG,
            [{"name": "lib.elf", "wait": 500}, {"name": "ps5.elf"}, {"name": "fromauto.elf"}],
            destination="usb", mount="/mnt/usb0",
        )
        self.assertEqual(res["destination"], "usb")
        self.assertEqual(res["path"], "/mnt/usb0/ps5_autoloader/autoload.txt")
        self.assertEqual(res["dir"], "/mnt/usb0/ps5_autoloader")
        self.assertEqual(sorted(res["copied"]), ["fromauto.elf", "lib.elf", "ps5.elf"])
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5_autoloader/lib.elf"], b"library-payload")
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5_autoloader/ps5.elf"], b"ps5-payload")
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5_autoloader/fromauto.elf"], b"autoload-payload")
        text = self.ftp.texts["/mnt/usb0/ps5_autoloader/autoload.txt"]
        self.assertIn("Files must be in /mnt/usb0/ps5_autoloader.", text)
        lines = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, ["lib.elf", "!500", "ps5.elf", "fromauto.elf"])
        self.assertIn("/mnt/usb0/ps5_autoloader", res["message"])
        self.assertNotIn("/data/ps5_autoloader/autoload.txt", self.ftp.texts)

    def test_same_size_is_skipped_and_changed_library_file_is_refreshed(self):
        entries = [{"name": "lib.elf"}]
        autoloader.save_autoload(CFG, entries, destination="usb", mount="/mnt/usb0")
        second = autoloader.save_autoload(CFG, entries, destination="usb", mount="/mnt/usb0")
        self.assertEqual(second["copied"], [])
        self.assertEqual(second["updated"], [])
        with open(os.path.join(self.lib, "lib.elf"), "wb") as f:
            f.write(b"library-payload-new-length")
        third = autoloader.save_autoload(CFG, entries, destination="usb", mount="/mnt/usb0")
        self.assertEqual(third["copied"], [])
        self.assertEqual(third["updated"], ["lib.elf"])
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5_autoloader/lib.elf"], b"library-payload-new-length")

    def test_empty_list_saves_to_usb_and_ps5_default_unchanged(self):
        res = autoloader.save_autoload(CFG, [], destination="usb", mount="/mnt/usb0")
        self.assertIn("saved empty", res["message"])
        self.assertEqual(res["path"], "/mnt/usb0/ps5_autoloader/autoload.txt")
        self.assertEqual(self.ftp.files["/mnt/usb0/ps5_autoloader/autoload.txt"], self.ftp.texts["/mnt/usb0/ps5_autoloader/autoload.txt"].encode())
        res2 = autoloader.save_autoload(CFG, [{"name": "lib.elf"}])
        self.assertEqual(res2["destination"], "ps5")
        self.assertEqual(res2["path"], "/data/ps5_autoloader/autoload.txt")
        self.assertIn("Files must be in /data/ps5_autoloader.", self.ftp.texts["/data/ps5_autoloader/autoload.txt"])
        self.assertEqual(self.ftp.files["/data/ps5_autoloader/lib.elf"], b"library-payload")

    def test_bad_destination_mount_and_missing_payload(self):
        with self.assertRaises(autoloader.AutoloaderError):
            autoloader.save_autoload(CFG, [], destination="other")
        with self.assertRaises(autoloader.AutoloaderError):
            autoloader.save_autoload(CFG, [], destination="usb", mount="/mnt/usb9")
        with self.assertRaises(autoloader.AutoloaderError) as ctx:
            autoloader.save_autoload(CFG, [], destination="usb", mount="/mnt/usb1")
        self.assertIn("not mounted", str(ctx.exception))
        with self.assertRaises(autoloader.AutoloaderError) as ctx2:
            autoloader.save_autoload(CFG, [{"name": "missing.elf"}], destination="usb", mount="/mnt/usb0")
        self.assertIn("Cannot find missing.elf", str(ctx2.exception))
        with self.assertRaises(autoloader.AutoloaderError):
            autoloader.save_autoload(CFG, [{"name": "../evil.elf"}], destination="usb", mount="/mnt/usb0")


if __name__ == "__main__":
    unittest.main()
