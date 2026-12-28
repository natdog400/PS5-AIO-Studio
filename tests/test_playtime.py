import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from ps5link import playtime, settings, shell

CFG = {"host": "192.0.2.10"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock = {"mono": 1000.0, "now": 1790000000.0}
        for name, fn in (("_mono", lambda: self.clock["mono"]), ("_now", lambda: self.clock["now"])):
            patcher = mock.patch.object(playtime, name, fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(playtime.stop)
        self.exporter = {"online": True, "gameRunning": False, "gameTitleId": "", "error": ""}
        self.rows = []
        self.shell_error = None
        self.shell_calls = 0
        playtime.reset_shsrv_cache()
        self.addCleanup(playtime.reset_shsrv_cache)
        patcher = mock.patch.object(playtime.monitor, "read", lambda cfg: dict(self.exporter))
        patcher.start()
        self.addCleanup(patcher.stop)

        def fake_processes(cfg):
            self.shell_calls += 1
            if self.shell_error:
                raise shell.ShellError(self.shell_error)
            return [dict(r) for r in self.rows]

        patcher = mock.patch.object(playtime.shell, "list_processes", fake_processes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_exporter(self, title_id="", running=True, online=True, error=""):
        self.exporter = {"online": online, "gameRunning": running, "gameTitleId": title_id, "error": error}

    def advance(self, seconds):
        self.clock["mono"] += seconds
        self.clock["now"] += seconds

    def wait_samples(self, count=1, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            if playtime.status()["job"]["samples"] >= count:
                return
            time.sleep(0.005)
        self.fail("The tracker thread did not tick in time.")

    def history_by_key(self):
        return {item["key"]: item for item in playtime.history()["items"]}


class PlaytimeTests(Base):
    def test_start_without_host_is_refused(self):
        with self.assertRaises(playtime.PlaytimeError) as ctx:
            playtime.start({"host": ""})
        self.assertIn("No PS5 address", str(ctx.exception))

    def test_exporter_session_start_and_stop_adds_seconds(self):
        self.set_exporter("PPSA01234")
        res = playtime.start(CFG, interval=7)
        self.assertTrue(res["job"]["active"])
        self.assertEqual(res["job"]["interval"], 7)
        self.wait_samples(1)
        job = playtime.status()["job"]
        self.assertTrue(job["tracking"])
        self.assertEqual(job["game"]["titleId"], "PPSA01234")
        self.assertEqual(job["game"]["source"], "exporter")
        self.advance(25)
        snap = playtime.snapshot(CFG)
        self.assertTrue(snap["tracking"])
        self.assertEqual(snap["elapsed"], 0)  # not ticked yet
        self.assertIn("exporter", snap["sources"])
        stop = playtime.stop()
        self.assertFalse(stop["job"]["active"])
        self.assertFalse(stop["job"]["tracking"])
        hist = playtime.history()
        self.assertEqual(hist["games"], 1)
        item = hist["items"][0]
        self.assertEqual(item["key"], "PPSA01234")
        self.assertEqual(item["titleId"], "PPSA01234")
        self.assertEqual(item["seconds"], 25)
        self.assertEqual(item["sessions"], 1)
        self.assertTrue(item["firstPlayed"])
        self.assertTrue(item["lastPlayed"])
        self.assertEqual(hist["totalSeconds"], 25)

    def test_tick_adds_time_while_running(self):
        self.set_exporter("PPSA01234")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(12)
        playtime._tick()
        self.assertEqual(playtime.status()["job"]["elapsed"], 12)
        self.assertEqual(self.history_by_key()["PPSA01234"]["seconds"], 12)
        self.advance(8)
        playtime._tick()
        self.assertEqual(playtime.status()["job"]["elapsed"], 20)
        self.assertEqual(self.history_by_key()["PPSA01234"]["seconds"], 20)
        playtime.stop()
        self.assertEqual(self.history_by_key()["PPSA01234"]["seconds"], 20)
        self.assertEqual(self.history_by_key()["PPSA01234"]["sessions"], 1)

    def test_game_change_splits_sessions(self):
        self.set_exporter("PPSA01111")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(10)
        self.clock["now"] += 0
        self.set_exporter("PPSA02222")
        playtime._tick()
        self.advance(15)
        playtime.stop()
        items = self.history_by_key()
        self.assertEqual(items["PPSA01111"]["seconds"], 10)
        self.assertEqual(items["PPSA01111"]["sessions"], 1)
        self.assertEqual(items["PPSA02222"]["seconds"], 15)
        self.assertEqual(items["PPSA02222"]["sessions"], 1)
        self.assertEqual(playtime.history()["games"], 2)

    def test_no_game_closes_session_and_pauses(self):
        self.set_exporter("PPSA01234")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(6)
        self.set_exporter("", running=False)
        playtime._tick()
        job = playtime.status()["job"]
        self.assertFalse(job["tracking"])
        self.assertIsNone(job["game"])
        self.assertEqual(job["error"], "")
        self.assertIn("No game", job["message"])
        self.assertEqual(self.history_by_key()["PPSA01234"]["seconds"], 6)
        # The same game starts again: a second session is added.
        self.advance(100)
        self.set_exporter("PPSA01234")
        playtime._tick()
        self.advance(4)
        playtime.stop()
        item = self.history_by_key()["PPSA01234"]
        self.assertEqual(item["seconds"], 10)
        self.assertEqual(item["sessions"], 2)

    def test_exporter_down_falls_back_to_shsrv(self):
        self.set_exporter(online=False, error="ps5-exporter did not answer.")
        self.rows = [
            {"pid": 9, "cmd": "SceShellCore", "title_id": ""},
            {"pid": 77, "cmd": "/app0/eboot.bin", "title_id": "PPSA09999"},
        ]
        snap = playtime.snapshot(CFG)
        self.assertEqual(snap["game"], {"titleId": "PPSA09999", "name": "PPSA09999", "pid": 77, "source": "shsrv"})
        self.assertEqual(snap["sources"], ["exporter", "shsrv"])
        self.assertEqual(snap["error"], "")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(9)
        playtime.stop()
        self.assertEqual(self.history_by_key()["PPSA09999"]["seconds"], 9)

    def test_shsrv_fallback_without_title_id_uses_name(self):
        self.set_exporter("", running=False)
        self.rows = [{"pid": 5, "cmd": "eboot.bin", "title_id": ""}]
        snap = playtime.snapshot(CFG)
        self.assertEqual(snap["game"]["name"], "eboot.bin")
        self.assertEqual(snap["game"]["titleId"], "")
        self.assertEqual(snap["game"]["pid"], 5)

    def test_both_sources_down_sets_error_and_keeps_history(self):
        playtime.add_seconds("PPSA01234", "Old Game", "PPSA01234", 600, new_session=True)
        self.set_exporter(online=False, error="Cannot reach ps5-exporter.")
        self.shell_error = "shsrv did not answer."
        snap = playtime.snapshot(CFG)
        self.assertIsNone(snap["game"])
        self.assertIn("ps5-exporter", snap["error"])
        self.assertIn("shsrv", snap["error"])
        self.assertEqual(snap["sources"], ["exporter", "shsrv"])
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        job = playtime.status()["job"]
        self.assertTrue(job["active"])
        self.assertTrue(job["error"])
        self.assertIsNone(job["game"])
        playtime.stop()
        item = self.history_by_key()["PPSA01234"]
        self.assertEqual(item["seconds"], 600)
        self.assertEqual(item["sessions"], 1)

    def test_second_start_does_not_spawn_a_second_thread(self):
        self.set_exporter("PPSA01234")
        first = playtime.start(CFG, interval=9)
        self.wait_samples(1)
        thread_before = playtime._thread
        count_before = threading.active_count()
        second = playtime.start(CFG, interval=60)
        self.assertIs(playtime._thread, thread_before)
        self.assertEqual(threading.active_count(), count_before)
        self.assertEqual(second["job"]["interval"], 9)
        self.assertEqual(first["job"]["started"], second["job"]["started"])
        self.advance(3)
        playtime._tick()
        self.assertEqual(playtime.status()["job"]["samples"], 2)

    def test_interval_is_clamped(self):
        self.set_exporter("PPSA01234")
        res = playtime.start(CFG, interval=1)
        self.assertEqual(res["job"]["interval"], playtime.MIN_INTERVAL)
        playtime.stop()
        res = playtime.start(CFG, interval=999999)
        self.assertEqual(res["job"]["interval"], playtime.MAX_INTERVAL)
        self.wait_samples(1)
        playtime.stop()

    def test_history_sort_and_totals(self):
        playtime.add_seconds("PPSA01111", "Small", "PPSA01111", 60)
        playtime.add_seconds("PPSA02222", "Big", "PPSA02222", 3600)
        playtime.add_seconds("PPSA03333", "Mid", "PPSA03333", 300)
        playtime.add_seconds("PPSA02222", "Big", "PPSA02222", 60)
        hist = playtime.history()
        self.assertEqual([i["key"] for i in hist["items"]], ["PPSA02222", "PPSA03333", "PPSA01111"])
        self.assertEqual(hist["items"][0]["seconds"], 3660)
        self.assertEqual(hist["totalSeconds"], 4020)
        self.assertEqual(hist["games"], 3)

    def test_reset_one_and_all(self):
        playtime.add_seconds("PPSA01111", "One", "PPSA01111", 60)
        playtime.add_seconds("PPSA02222", "Two", "PPSA02222", 120)
        res = playtime.reset("ppsa01111")
        self.assertTrue(res["ok"])
        self.assertEqual(res["items"], 1)
        self.assertIn("One", res["message"])
        self.assertEqual([i["key"] for i in playtime.history()["items"]], ["PPSA02222"])
        missing = playtime.reset("PPSA99999")
        self.assertEqual(missing["items"], 1)
        self.assertIn("no playtime", missing["message"])
        res = playtime.reset()
        self.assertEqual(res["items"], 0)
        self.assertIn("1 game", res["message"])
        self.assertEqual(playtime.history()["games"], 0)

    def test_corrupt_json_file_is_tolerated(self):
        with open(os.path.join(self.data, playtime.FILE_NAME), "w", encoding="utf-8") as handle:
            handle.write("{not json at all")
        self.assertEqual(playtime.history()["items"], [])
        self.assertEqual(playtime.history()["totalSeconds"], 0)
        playtime.add_seconds("PPSA01234", "Game", "PPSA01234", 30)
        with open(os.path.join(self.data, playtime.FILE_NAME), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        self.assertEqual(raw["items"]["PPSA01234"]["seconds"], 30)
        with open(os.path.join(self.data, playtime.FILE_NAME), "w", encoding="utf-8") as handle:
            json.dump([1, 2, 3], handle)
        self.assertEqual(playtime.history()["games"], 0)

    def test_totals_persist_across_start_and_stop(self):
        self.set_exporter("PPSA01234")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(12)
        playtime.stop()
        self.set_exporter("PPSA01234")
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(8)
        playtime.stop()
        item = self.history_by_key()["PPSA01234"]
        self.assertEqual(item["seconds"], 20)
        self.assertEqual(item["sessions"], 2)
        with open(os.path.join(self.data, playtime.FILE_NAME), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        self.assertEqual(raw["items"]["PPSA01234"]["seconds"], 20)
        self.assertFalse(os.path.exists(os.path.join(self.data, playtime.FILE_NAME + ".tmp")))

    def test_snapshot_does_not_start_tracking(self):
        self.set_exporter("PPSA01234")
        snap = playtime.snapshot(CFG)
        self.assertTrue(snap["ok"])
        self.assertFalse(snap["tracking"])
        self.assertEqual(snap["elapsed"], 0)
        self.assertIn("Game running", snap["message"])
        self.assertFalse(playtime.status()["job"]["active"])

    def test_shsrv_fallback_is_not_called_every_tick_when_exporter_is_off(self):
        # On nexHEN each shsrv call starts a `sh` process on the PS5. With
        # ps5-exporter down, reuse the last shsrv answer for SHSRV_EVERY seconds.
        self.set_exporter(online=False, error="offline")
        self.rows = [{"pid": 77, "cmd": "eboot.bin", "title_id": "PPSA01234"}]
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.assertEqual(self.shell_calls, 1)
        for _ in range(3):
            self.advance(30)
            playtime._tick()
        self.assertEqual(self.shell_calls, 1)
        job = playtime.status()["job"]
        self.assertTrue(job["tracking"])
        self.assertEqual(job["game"]["titleId"], "PPSA01234")
        self.assertEqual(job["elapsed"], 90)
        self.advance(playtime.SHSRV_EVERY)
        playtime._tick()
        self.assertEqual(self.shell_calls, 2)
        self.assertEqual(self.history_by_key()["PPSA01234"]["sessions"], 1)
        playtime.stop()

    def test_exporter_online_no_game_skips_shsrv_after_first_check(self):
        self.set_exporter(online=True, running=False)
        self.rows = [{"pid": 77, "cmd": "eboot.bin", "title_id": "PPSA01234"}]
        snap = playtime.snapshot(CFG)
        self.assertEqual(self.shell_calls, 1)
        self.assertEqual(snap["game"]["source"], "shsrv")
        self.set_exporter(online=True, running=False)
        self.rows = []
        self.advance(30)
        snap = playtime.snapshot(CFG)
        self.assertEqual(self.shell_calls, 1)
        self.assertIsNone(snap["game"])
        self.assertIn("No game is running", snap["message"])

    def test_shsrv_game_without_title_id_and_exporter_title(self):
        # Exporter reports the title ID, shsrv reports the same run: one session.
        self.set_exporter("PPSA01234")
        self.rows = [{"pid": 77, "cmd": "eboot.bin", "title_id": "PPSA01234"}]
        playtime.start(CFG, interval=30)
        self.wait_samples(1)
        self.advance(5)
        self.set_exporter(online=False, error="offline")
        playtime._tick()
        self.advance(5)
        playtime.stop()
        item = self.history_by_key()["PPSA01234"]
        self.assertEqual(item["seconds"], 10)
        self.assertEqual(item["sessions"], 1)


if __name__ == "__main__":
    unittest.main()
