"""Tests for the PS5 leftover cleanup tool (preview + selected delete)."""

import posixpath
import time
import unittest
from unittest import mock

from ps5link import ftpclient, ps5clean, routeclean
from ps5link.webutil import ApiError

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    """PS5FTP stand-in: folders and files in memory, with a delete record."""

    def __init__(self):
        self.dirs = {"/"}
        self.files = {}
        self.deleted = []
        self.fail_paths = set()

    def add_dir(self, path):
        path = posixpath.normpath(path)
        current = ""
        for part in [p for p in path.split("/") if p]:
            current += "/" + part
            self.dirs.add(current)

    def add_file(self, path, size=1):
        path = posixpath.normpath(path)
        self.add_dir(posixpath.dirname(path))
        self.files[path] = int(size)

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 No such file or directory: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "path": folder, "dir": True, "size": 0})
        for name in sorted(self.files):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "path": name, "dir": False, "size": self.files[name]})
        return out

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if path in self.fail_paths:
            raise ftpclient.FTPError("PS5 FTP error: 550 Permission denied")
        if is_dir:
            if path not in self.dirs:
                raise ftpclient.FTPError("PS5 FTP error: 550 No such directory")
            if any(posixpath.dirname(d) == path and d != path for d in self.dirs) or any(
                posixpath.dirname(f) == path for f in self.files
            ):
                raise ftpclient.FTPError("PS5 FTP error: 550 Directory not empty")
            self.dirs.discard(path)
            self.deleted.append(path)
            return
        if path not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 No such file")
        self.files.pop(path)
        self.deleted.append(path)


class FakePS5FTP:
    def __init__(self, client):
        self.client = client

    def __call__(self, cfg, timeout=10):
        return self

    def __enter__(self):
        return self.client

    def __exit__(self, exc_type, exc, tb):
        return False


def make_client():
    client = FakeFTP()
    # Allowlisted leftovers.
    client.add_file("/data/ps5-aio-studio-staging/tok1/PPSA99059/eboot.bin", 100)
    client.add_file("/data/ps5-aio-studio-backup/PPSA99059/eboot.bin", 50)
    client.add_file("/data/homebrew/ps5-app-dumper/dumps/GameA/eboot.bin", 70)
    client.add_file("/data/homebrew/ps5-app-dumper/dumps/GameA/sce_sys/param.json", 30)
    client.add_file("/data/homebrew/ps5-app-dumper/dumps/GameA.dump-info.json", 20)
    client.add_file("/data/homebrew/ps5-app-dumper/old_part.bin.part", 9)
    # Things the tool must leave alone.
    client.add_file("/data/homebrew/ps5-app-dumper/dumps/NotADump/readme.txt", 5)
    client.add_file("/data/homebrew/ps5-app-dumper/ps5-app-dumper.elf", 500)
    client.add_file("/data/other-leftover/file.bin", 40)
    client.add_file("/data/homebrew/PS5-AIO-Studio.exe", 99)
    return client


class Ps5CleanTest(unittest.TestCase):
    def setUp(self):
        ps5clean.reset()
        self.addCleanup(ps5clean.reset)

    def preview(self, client):
        with mock.patch.object(ps5clean.ftpclient, "PS5FTP", FakePS5FTP(client)):
            return ps5clean.preview(CFG)

    def start(self, client, paths, confirm=True):
        with mock.patch.object(ps5clean.ftpclient, "PS5FTP", FakePS5FTP(client)):
            result = ps5clean.start(CFG, paths, confirm=confirm)
            deadline = time.time() + 5
            while ps5clean.status()["active"] and time.time() < deadline:
                time.sleep(0.01)
        return result

    def test_preview_lists_only_allowlisted_leftovers(self):
        client = make_client()
        pv = self.preview(client)
        self.assertTrue(pv["ok"])
        self.assertTrue(pv["safeNote"])
        by_path = {c["path"]: c for c in pv["candidates"]}
        self.assertEqual(set(by_path), {
            "/data/ps5-aio-studio-staging/tok1",
            "/data/ps5-aio-studio-backup/PPSA99059",
            "/data/homebrew/ps5-app-dumper/dumps/GameA",
            "/data/homebrew/ps5-app-dumper/old_part.bin.part",
        })
        self.assertEqual(by_path["/data/ps5-aio-studio-staging/tok1"]["kind"], "staging")
        self.assertEqual(by_path["/data/ps5-aio-studio-backup/PPSA99059"]["kind"], "backup")
        dump = by_path["/data/homebrew/ps5-app-dumper/dumps/GameA"]
        self.assertEqual(dump["kind"], "dump")
        self.assertEqual(dump["extras"], ["/data/homebrew/ps5-app-dumper/dumps/GameA.dump-info.json"])
        self.assertEqual((dump["files"], dump["bytes"]), (3, 120))
        self.assertEqual(pv["totalFiles"], 1 + 1 + 3 + 1)
        self.assertEqual(pv["totalBytes"], 100 + 50 + 120 + 9)
        self.assertEqual(pv["errors"], [])

    def test_empty_staging_root_is_one_candidate(self):
        client = FakeFTP()
        client.add_dir("/data/ps5-aio-studio-staging")
        pv = self.preview(client)
        self.assertEqual(len(pv["candidates"]), 1)
        cand = pv["candidates"][0]
        self.assertEqual(cand["kind"], "staging-root")
        self.assertEqual(cand["path"], "/data/ps5-aio-studio-staging")
        self.assertTrue(cand["empty"])
        self.assertEqual((cand["files"], cand["bytes"]), (0, 0))

        self.start(client, [cand["path"]])
        job = ps5clean.status()
        self.assertEqual(job["state"], "done")
        self.assertFalse(job["active"])
        self.assertNotIn("/data/ps5-aio-studio-staging", client.dirs)
        self.assertEqual(job["errors"], [])

    def test_dump_with_eboot_but_no_info_is_listed(self):
        client = FakeFTP()
        client.add_file("/data/homebrew/ps5-app-dumper/dumps/OldGame/eboot.bin", 10)
        pv = self.preview(client)
        self.assertEqual(len(pv["candidates"]), 1)
        cand = pv["candidates"][0]
        self.assertEqual(cand["kind"], "dump")
        self.assertEqual(cand["extras"], [])
        self.assertEqual(cand["bytes"], 10)

    def test_orphan_dump_info_file_is_listed(self):
        client = FakeFTP()
        client.add_file("/data/homebrew/ps5-app-dumper/dumps/gone.dump-info.json", 12)
        pv = self.preview(client)
        self.assertEqual(len(pv["candidates"]), 1)
        cand = pv["candidates"][0]
        self.assertEqual(cand["kind"], "dump-info")
        self.assertEqual((cand["files"], cand["bytes"]), (1, 12))

    def test_missing_roots_are_skipped_quietly(self):
        client = FakeFTP()
        client.add_file("/data/ps5-aio-studio-backup/OldApp/eboot.bin", 3)
        pv = self.preview(client)
        self.assertEqual([c["path"] for c in pv["candidates"]], ["/data/ps5-aio-studio-backup/OldApp"])
        self.assertEqual(pv["errors"], [])

    def test_delete_removes_only_selected_candidates(self):
        client = make_client()
        dump = "/data/homebrew/ps5-app-dumper/dumps/GameA"
        self.start(client, [dump])
        job = ps5clean.status()
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["done"], 1)
        self.assertEqual(job["total"], 1)
        self.assertEqual((job["files"], job["bytes"], job["freedBytes"]), (3, 120, 120))
        self.assertEqual(job["errors"], [])
        self.assertNotIn(dump, client.dirs)
        self.assertNotIn(dump + ".dump-info.json", client.files)
        # The other leftovers stay.
        self.assertIn("/data/ps5-aio-studio-staging/tok1/PPSA99059/eboot.bin", client.files)
        self.assertIn("/data/ps5-aio-studio-backup/PPSA99059/eboot.bin", client.files)
        self.assertIn("/data/homebrew/ps5-app-dumper/old_part.bin.part", client.files)
        # Outside files stay.
        self.assertIn("/data/other-leftover/file.bin", client.files)

    def test_delete_rejects_without_confirm_and_bad_paths(self):
        client = make_client()
        for kwargs in (
            {"paths": ["/data/homebrew/ps5-app-dumper/dumps/GameA"], "confirm": False},
            {"paths": [], "confirm": True},
            {"paths": ["/data/other-leftover"], "confirm": True},
            {"paths": ["/data/other-leftover/file.bin"], "confirm": True},
            {"paths": ["/data/homebrew/ps5-app-dumper/dumps/NotADump"], "confirm": True},
            {"paths": ["/"], "confirm": True},
            {"paths": ["/data/ps5-aio-studio-staging/tok1/../.."], "confirm": True},
        ):
            with mock.patch.object(ps5clean.ftpclient, "PS5FTP", FakePS5FTP(client)):
                with self.assertRaises(ps5clean.CleanError):
                    ps5clean.start(CFG, kwargs["paths"], confirm=kwargs["confirm"])
        self.assertEqual(client.deleted, [])
        self.assertEqual(ps5clean.status()["state"], "idle")
        self.assertIn("/data/other-leftover/file.bin", client.files)

    def test_one_bad_path_stops_the_whole_request(self):
        client = make_client()
        good = "/data/ps5-aio-studio-backup/PPSA99059"
        with mock.patch.object(ps5clean.ftpclient, "PS5FTP", FakePS5FTP(client)):
            with self.assertRaises(ps5clean.CleanError):
                ps5clean.start(CFG, [good, "/data/not-in-preview"], confirm=True)
        self.assertIn("/data/ps5-aio-studio-backup/PPSA99059/eboot.bin", client.files)

    def test_delete_error_is_recorded_and_other_items_still_go(self):
        client = make_client()
        bad_file = "/data/ps5-aio-studio-backup/PPSA99059/eboot.bin"
        client.fail_paths.add(bad_file)
        paths = [
            "/data/ps5-aio-studio-backup/PPSA99059",
            "/data/ps5-aio-studio-staging/tok1",
        ]
        self.start(client, paths)
        job = ps5clean.status()
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["done"], 2)
        self.assertEqual(job["files"], 1)
        # One error for the file and one for its folder, which cannot be removed while the file stays.
        self.assertEqual(len(job["errors"]), 2)
        self.assertIn(bad_file, job["errors"][0])
        self.assertNotIn("/data/ps5-aio-studio-staging/tok1", client.dirs)
        self.assertIn(bad_file, client.files)
        self.assertIn("/data/ps5-aio-studio-backup/PPSA99059", client.dirs)

    def test_start_rejects_second_job(self):
        with ps5clean._job_lock:
            ps5clean._job["state"] = "running"
        client = make_client()
        with mock.patch.object(ps5clean.ftpclient, "PS5FTP", FakePS5FTP(client)):
            with self.assertRaises(ps5clean.CleanError):
                ps5clean.start(CFG, ["/data/ps5-aio-studio-backup/PPSA99059"], confirm=True)


class CleanRouteTest(unittest.TestCase):
    class Handler(routeclean.CleanMixin):
        def __init__(self, body=None):
            self.body = body or {}
            self.sent = None

        def read_json(self):
            return self.body

        def send_json(self, code, payload):
            self.sent = (code, payload)
            return payload

    def setUp(self):
        ps5clean.reset()
        self.addCleanup(ps5clean.reset)

    def test_preview_route(self):
        handler = self.Handler()
        pv = {"ok": True, "candidates": [], "totalFiles": 0, "totalBytes": 0, "safeNote": "x", "errors": []}
        with mock.patch.object(routeclean.ps5clean, "preview", return_value=pv), \
                mock.patch.object(routeclean.settings, "load", return_value=CFG):
            handler.api_cleanup_preview()
        self.assertEqual(handler.sent[0], 200)
        self.assertTrue(handler.sent[1]["ok"])

    def test_start_route_needs_confirm(self):
        handler = self.Handler({"paths": ["/data/ps5-aio-studio-backup/PPSA99059"], "confirm": False})
        with mock.patch.object(routeclean.settings, "load", return_value=CFG):
            with self.assertRaises(ApiError) as ctx:
                handler.api_cleanup_start()
        self.assertEqual(ctx.exception.code, 400)

    def test_job_route(self):
        handler = self.Handler()
        handler.api_cleanup_job()
        self.assertEqual(handler.sent[0], 200)
        self.assertIn("job", handler.sent[1])


if __name__ == "__main__":
    unittest.main()
