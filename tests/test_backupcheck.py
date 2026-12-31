"""Tests for the backup health check (no real PS5, temp data folders only)."""
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from ps5link import backupcheck, routebackupcheck, settings
from ps5link.webutil import ApiError


def wait_for(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def write_tree(root, files):
    for rel, data in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)


def make_save(root, user="user1", platform="ps5", title="PPSA00001", files=None, meta=None):
    folder = os.path.join(root, user, platform, title)
    files = files if files is not None else {"big.bin": b"a" * 100, "sub/small.bin": b"b" * 10}
    write_tree(folder, files)
    if meta is None:
        meta = {
            "user": user, "platform": platform, "titleId": title,
            "files": len(files), "size": sum(len(v) for v in files.values()),
        }
    if meta is not False:
        with open(os.path.join(folder, "ps5-aio-studio-save.json"), "w", encoding="utf-8") as handle:
            json.dump(meta, handle)
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        self.saves = os.path.join(self.data, "saves")
        self.backups = os.path.join(self.data, "backups")
        self.dumps = os.path.join(self.data, "dumps")
        for name, value in (("DATA_DIR", self.data), ("SAVES_DIR", self.saves),
                            ("BACKUP_DIR", self.backups), ("DUMPS_DIR", self.dumps)):
            patcher = mock.patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        backupcheck.reset()
        self.addCleanup(backupcheck.reset)

    def run_check(self, kind="all", deep=False):
        out = backupcheck.start(kind, deep)
        self.assertTrue(out["ok"])
        self.assertTrue(wait_for(lambda: not backupcheck.status()["job"]["active"]))
        job = backupcheck.status()["job"]
        self.assertEqual(job["state"], "done", job.get("error"))
        return job

    def add_standard(self):
        make_save(self.saves)
        write_tree(os.path.join(self.backups, "trophies", "user1", "ps5", "trophy2"), {
            "t1.bin": b"x" * 5, "t2.bin": b"y" * 7,
        })
        write_tree(os.path.join(self.dumps, "PPSA00002-app0_Demo"), {
            "eboot.bin": b"e" * 20, "sce_sys/param.json": b"{}",
        })
        with open(os.path.join(self.dumps, "PPSA00002-app0_Demo.dump-info.json"), "w", encoding="utf-8") as handle:
            json.dump({"titleId": "PPSA00002", "bytes": 12345, "state": "done"}, handle)
        with open(os.path.join(self.dumps, "loose.pkg"), "wb") as handle:
            handle.write(b"pkg")


class QuickCheckTests(Base):
    def test_quick_check_all_clean(self):
        self.add_standard()
        job = self.run_check()
        self._assert_clean(job)
        res = job["result"]
        self.assertEqual(set(res), {"saves", "trophies", "dumps"})
        self.assertEqual(res["saves"]["backups"], 1)
        self.assertEqual(res["saves"]["files"], 2)
        self.assertEqual(res["saves"]["bytes"], 110)
        self.assertEqual(res["trophies"]["files"], 2)
        self.assertEqual(res["trophies"]["bytes"], 12)
        self.assertEqual(res["dumps"]["files"], 2)
        self.assertEqual(res["dumps"]["bytes"], 22)
        self.assertFalse(job["active"])
        self.assertEqual(job["percent"], 100)
        self.assertIn("all clean", job["message"])

    def _assert_clean(self, job):
        for kind, res in job["result"].items():
            self.assertTrue(res["ok"], (kind, res))
            self.assertEqual(res["missing"], 0)
            self.assertEqual(res["changed"], 0)
            self.assertEqual(res["errors"], 0)
            self.assertEqual(res["problems"], [])

    def test_save_meta_count_mismatch_is_reported(self):
        make_save(self.saves, meta={"files": 5, "size": 110})
        job = self.run_check("saves")
        res = job["result"]["saves"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"], 1)
        self.assertTrue(any("metadata says 5 files" in p for p in res["problems"]), res["problems"])
        self.assertIn("1 group(s) with problems", job["message"])

    def test_save_meta_size_mismatch_is_reported(self):
        make_save(self.saves, meta={"files": 2, "size": 999})
        res = self.run_check("saves")["result"]["saves"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"], 1)
        self.assertTrue(any("metadata says" in p for p in res["problems"]), res["problems"])

    def test_save_without_meta_is_reported(self):
        make_save(self.saves, meta=False)
        res = self.run_check("saves")["result"]["saves"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"], 1)
        self.assertTrue(any("no metadata" in p for p in res["problems"]), res["problems"])

    def test_old_meta_name_is_read(self):
        folder = make_save(self.saves, meta=False)
        with open(os.path.join(folder, "prospero-save.json"), "w", encoding="utf-8") as handle:
            json.dump({"files": 2, "size": 110}, handle)
        res = self.run_check("saves")["result"]["saves"]
        self.assertTrue(res["ok"])
        self.assertEqual(res["errors"], 0)

    def test_empty_data_folders_are_clean(self):
        job = self.run_check()
        res = job["result"]
        self.assertEqual(res["saves"]["backups"], 0)
        self.assertEqual(res["saves"]["files"], 0)
        for kind in ("saves", "trophies", "dumps"):
            self.assertTrue(res[kind]["ok"])
            self.assertEqual(res[kind]["errors"], 0)

    def test_single_kind_returns_only_that_kind(self):
        self.add_standard()
        job = self.run_check("trophies")
        self.assertEqual(set(job["result"]), {"trophies"})
        self.assertEqual(job["result"]["trophies"]["files"], 2)
        self.assertIn("trophies", job["message"])

    def test_bad_kind_is_refused(self):
        with self.assertRaises(backupcheck.BackupCheckError) as ctx:
            backupcheck.start("photos")
        self.assertIn("kind must be all, saves, trophies or dumps", str(ctx.exception))

    def test_last_result_is_saved_to_a_file(self):
        self.add_standard()
        job = self.run_check("saves")
        path = os.path.join(self.backups, "backup-check.json")
        self.assertTrue(os.path.isfile(path))
        with open(path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        self.assertEqual(stored["kind"], "saves")
        self.assertFalse(stored["deep"])
        self.assertEqual(stored["result"], job["result"])
        self.assertEqual(backupcheck.status()["last"], stored)
        self.assertEqual(backupcheck.last_result()["kind"], "saves")

    def test_no_manifest_yet_is_not_saved_by_quick_check(self):
        make_save(self.saves)
        res = self.run_check("saves")["result"]["saves"]
        self.assertFalse(res["manifestSaved"])
        self.assertFalse(res["compared"])
        self.assertFalse(os.path.exists(os.path.join(self.backups, "hash-manifest", "saves.json")))

    def test_start_while_running_is_refused(self):
        entered = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(kind):
            entered.set()
            release.wait(4.0)
            return {"root": "", "folders": [], "entries": {}, "backups": 0, "files": 0,
                    "bytes": 0, "problems": [], "errors": 0}

        with mock.patch.object(backupcheck, "_collect", side_effect=slow):
            backupcheck.start("saves")
            self.assertTrue(entered.wait(2.0))
            with self.assertRaises(backupcheck.BackupCheckError) as ctx:
                backupcheck.start("saves")
            self.assertIn("already running", str(ctx.exception))
            release.set()
            self.assertTrue(wait_for(lambda: not backupcheck.status()["job"]["active"]))


class DeepCheckTests(Base):
    def test_first_deep_check_saves_hashes(self):
        self.add_standard()
        job = self.run_check("saves", deep=True)
        res = job["result"]["saves"]
        self.assertTrue(res["ok"])
        self.assertTrue(res["manifestSaved"])
        self.assertFalse(res["compared"])
        path = os.path.join(self.backups, "hash-manifest", "saves.json")
        self.assertTrue(os.path.isfile(path))
        with open(path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest["kind"], "saves")
        entry = manifest["entries"]["user1/ps5/PPSA00001/big.bin"]
        self.assertEqual(entry["size"], 100)
        self.assertEqual(entry["sha256"], hashlib.sha256(b"a" * 100).hexdigest())
        # The metadata file is not part of the manifest or the counts.
        self.assertNotIn("user1/ps5/PPSA00001/ps5-aio-studio-save.json", manifest["entries"])

    def test_second_deep_check_compares_with_manifest(self):
        self.add_standard()
        self.run_check("all", deep=True)
        self.assertTrue(os.path.isfile(os.path.join(self.backups, "hash-manifest", "saves.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.backups, "hash-manifest", "trophies.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.backups, "hash-manifest", "dumps.json")))
        job = self.run_check("all", deep=True)
        for kind, res in job["result"].items():
            self.assertTrue(res["ok"], (kind, res))
            self.assertTrue(res["compared"])
            self.assertFalse(res["manifestSaved"])
            self.assertEqual(res["missing"], 0)
            self.assertEqual(res["changed"], 0)

    def test_deep_check_finds_a_changed_file_with_the_same_size(self):
        self.add_standard()
        self.run_check("trophies", deep=True)
        path = os.path.join(self.backups, "trophies", "user1", "ps5", "trophy2", "t1.bin")
        with open(path, "wb") as handle:
            handle.write(b"z" * 5)  # same size, different content
        res = self.run_check("trophies", deep=True)["result"]["trophies"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["changed"], 1)
        self.assertEqual(res["missing"], 0)
        self.assertTrue(any("Content changed" in p for p in res["problems"]), res["problems"])

    def test_deep_check_finds_a_missing_file(self):
        self.add_standard()
        self.run_check("dumps", deep=True)
        os.remove(os.path.join(self.dumps, "PPSA00002-app0_Demo", "sce_sys", "param.json"))
        res = self.run_check("dumps", deep=True)["result"]["dumps"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["missing"], 1)
        self.assertTrue(any("Missing file" in p for p in res["problems"]), res["problems"])

    def test_quick_check_uses_the_manifest_when_it_exists(self):
        self.add_standard()
        self.run_check("trophies", deep=True)
        write_tree(os.path.join(self.backups, "trophies", "user1", "ps5", "trophy2"), {"t1.bin": b"x" * 9})
        res = self.run_check("trophies")["result"]["trophies"]
        self.assertFalse(res["ok"])
        self.assertTrue(res["compared"])
        self.assertEqual(res["changed"], 1)
        self.assertTrue(any("Size changed" in p for p in res["problems"]), res["problems"])
        os.remove(os.path.join(self.backups, "trophies", "user1", "ps5", "trophy2", "t2.bin"))
        res = self.run_check("trophies")["result"]["trophies"]
        self.assertEqual(res["missing"], 1)
        self.assertTrue(any("Missing file" in p for p in res["problems"]), res["problems"])

    def test_new_file_after_manifest_is_counted_as_added(self):
        self.add_standard()
        self.run_check("trophies", deep=True)
        write_tree(os.path.join(self.backups, "trophies", "user1", "ps5", "trophy2"), {"t3.bin": b"n"})
        res = self.run_check("trophies", deep=True)["result"]["trophies"]
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["added"], 1)

    def test_deep_check_progress_fields(self):
        self.add_standard()
        job = self.run_check("dumps", deep=True)
        self.assertEqual(job["done"], job["total"])
        self.assertEqual(job["total"], 2)
        self.assertEqual(job["bytes"], job["totalBytes"])
        self.assertFalse(job["deep"] is False)
        self.assertEqual(job["kind"], "dumps")

    def test_unreadable_file_is_reported_as_an_error(self):
        self.add_standard()
        path = os.path.join(self.saves, "user1", "ps5", "PPSA00001", "big.bin")
        real_sha = backupcheck._sha256

        def fake_sha(name, on_bytes=None):
            if os.path.basename(name) == "big.bin":
                raise OSError("disk error")
            return real_sha(name, on_bytes)

        with mock.patch.object(backupcheck, "_sha256", side_effect=fake_sha):
            res = self.run_check("saves", deep=True)["result"]["saves"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"], 1)
        self.assertTrue(any("Cannot read" in p for p in res["problems"]), res["problems"])

    def test_manifest_write_error_is_reported(self):
        make_save(self.saves)
        with mock.patch.object(backupcheck, "_save_manifest", side_effect=OSError("no space")):
            res = self.run_check("saves", deep=True)["result"]["saves"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"], 1)
        self.assertFalse(res["manifestSaved"])
        self.assertTrue(any("hash manifest" in p for p in res["problems"]), res["problems"])

    def test_bad_manifest_file_is_ignored(self):
        make_save(self.saves)
        path = os.path.join(self.backups, "hash-manifest", "saves.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        res = self.run_check("saves", deep=True)["result"]["saves"]
        self.assertTrue(res["ok"])
        self.assertTrue(res["manifestSaved"])


class DummyHandler(routebackupcheck.BackupCheckMixin):
    def __init__(self, body=None):
        self.body = body or {}
        self.sent = []

    def read_json(self):
        return self.body

    def send_json(self, code, payload):
        self.sent.append((code, payload))
        return payload


class RouteTests(Base):
    def test_get_route_returns_status(self):
        handler = DummyHandler()
        out = handler.api_backupcheck_job()
        self.assertTrue(out["ok"])
        self.assertIn("job", out)
        self.assertIn("last", out)
        self.assertEqual(handler.sent[0][0], 200)

    def test_post_route_starts_a_check(self):
        make_save(self.saves)
        handler = DummyHandler({"kind": "saves", "deep": False})
        out = handler.api_backupcheck_start()
        self.assertTrue(out["ok"])
        self.assertEqual(out["job"]["kind"], "saves")
        self.assertTrue(wait_for(lambda: not backupcheck.status()["job"]["active"]))
        self.assertEqual(handler.sent[0][0], 200)

    def test_post_route_rejects_a_bad_kind(self):
        handler = DummyHandler({"kind": "photos"})
        with self.assertRaises(ApiError) as ctx:
            handler.api_backupcheck_start()
        self.assertEqual(ctx.exception.code, 400)
        self.assertIn("kind must be", str(ctx.exception))

    def test_post_route_reports_a_running_check(self):
        entered = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(_kind):
            entered.set()
            release.wait(4.0)
            return {"root": "", "folders": [], "entries": {}, "backups": 0, "files": 0,
                    "bytes": 0, "problems": [], "errors": 0}

        with mock.patch.object(backupcheck, "_collect", side_effect=slow):
            backupcheck.start("saves")
            self.assertTrue(entered.wait(2.0))
            with self.assertRaises(ApiError) as ctx:
                DummyHandler({"kind": "saves"}).api_backupcheck_start()
            self.assertEqual(ctx.exception.code, 409)
            release.set()
            self.assertTrue(wait_for(lambda: not backupcheck.status()["job"]["active"]))


if __name__ == "__main__":
    unittest.main()
