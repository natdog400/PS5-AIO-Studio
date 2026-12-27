"""Live cheats with the real debugger module (functions patched to a fake PS5).

The ps5debug-NG process list has no title IDs (debugger.processes returns
titleId ''). These tests check that livecheats still finds the running game by
title_id through debugger.process_info and writes the right bytes.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

from ps5link import cheats, debugger, livecheats, settings

CFG = {"host": "192.0.2.10"}
BASE = 0x20000000
JSON_CHEAT = {
    "name": "Test Game",
    "process": "eboot.bin",
    "credits": ["tester"],
    "mods": [
        {"name": "Infinite Health", "description": "Health stays full",
         "memory": [{"offset": "0x100", "on": "90 90 90", "off": "48 8B 00"}]},
        {"name": "Money", "description": "",
         "memory": [{"offset": "0x300", "on": "00 00 00 00", "off": "01 02 03 04"}]},
    ],
}


class FakeDebugger:
    def __init__(self):
        self.mem = {}
        self.processes_list = [
            {"pid": 9, "name": "SceShellCore", "titleId": ""},
            {"pid": 123, "name": "eboot.bin", "titleId": ""},
        ]
        self.info_by_pid = {
            9: {"ok": True, "pid": 9, "name": "SceShellCore", "titleId": "", "path": "/system/...", "contentId": ""},
            123: {"ok": True, "pid": 123, "name": "eboot.bin", "titleId": "PPSA01234",
                  "path": "/app0/eboot.bin", "contentId": "UP0000-PPSA01234_00-BASE"},
        }
        self.maps_list = [
            {"start": BASE, "end": BASE + 0x1000000, "offset": 0, "prot": 5, "name": "eboot.bin"},
        ]

    def info(self, cfg):
        return {"ok": True, "protocol": "1.3", "firmware": 1340, "firmware_text": "13.40",
                "branding": "ps5debug-NG by Pharaoh2k v1.3.4 [x]", "port": 744}

    def processes(self, cfg):
        return {"ok": True, "processes": [dict(p) for p in self.processes_list]}

    def process_info(self, cfg, pid):
        return dict(self.info_by_pid[int(pid)])

    def maps(self, cfg, pid):
        return {"ok": True, "pid": int(pid), "maps": [dict(m) for m in self.maps_list]}

    def module_base(self, maps, name):
        low = str(name or "").lower()
        for item in (maps.get("maps") if isinstance(maps, dict) else maps) or []:
            if str(item.get("name") or "").lower() == low:
                return int(item.get("start") or 0)
        return 0

    def write_memory(self, cfg, pid, address, data):
        data = bytes(data)
        for i, byte in enumerate(data):
            self.mem[(int(pid), int(address) + i)] = byte
        return {"ok": True, "written": len(data)}

    def read_memory(self, cfg, pid, address, size):
        return bytes(self.mem.get((int(pid), int(address) + i), 0) for i in range(int(size)))


class LiveIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        patcher = mock.patch.object(settings, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeDebugger()
        for name in ("info", "processes", "process_info", "maps", "module_base", "read_memory", "write_memory"):
            patcher = mock.patch.object(debugger, name, getattr(self.fake, name))
            patcher.start()
            self.addCleanup(patcher.stop)
        folder = os.path.join(self.data, "cheats", "files", "etahen")
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, "PPSA01234_01.000.000.json")
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(JSON_CHEAT, handle)
        self.entry = {
            "source": "etahen", "sourceName": "etaHEN", "format": "json",
            "file": "PPSA01234_01.000.000.json", "titleId": "PPSA01234",
            "version": "01.000.000", "extra": "", "game": "Test Game",
        }
        for name, value in (("find_entry", lambda s, f, n: self.entry), ("ensure_local", lambda e: self.path)):
            patcher = mock.patch.object(cheats, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_status_find_game_with_title_from_process_info(self):
        res = livecheats.status(CFG)
        self.assertTrue(res["running"])
        self.assertEqual(res["game"]["pid"], 123)
        self.assertEqual(res["game"]["titleId"], "PPSA01234")
        self.assertIn("PPSA01234", res["message"])

    def test_apply_with_title_id_when_process_list_has_no_title_ids(self):
        res = livecheats.apply(CFG, "etahen", "json", "PPSA01234_01.000.000.json",
                               title_id="PPSA01234", mods=[0], enable=True)
        self.assertEqual(res["pid"], 123)
        self.assertEqual(res["titleId"], "PPSA01234")
        self.assertEqual([a["name"] for a in res["applied"]], ["Infinite Health"])
        self.assertTrue(res["mods"][0]["on"])
        self.assertFalse(res["mods"][1]["on"])
        base = BASE + 0x100
        self.assertEqual(self.fake.read_memory(CFG, 123, base, 3), bytes.fromhex("909090"))
        state = livecheats.read_state()
        self.assertIn("PPSA01234|eboot.bin", state["items"])

        off = livecheats.apply(CFG, "etahen", "json", "PPSA01234_01.000.000.json",
                               title_id="PPSA01234", mods=[0], enable=False)
        self.assertEqual([a["name"] for a in off["applied"]], ["Infinite Health"])
        self.assertEqual(self.fake.read_memory(CFG, 123, base, 3), bytes.fromhex("488B00"))
        self.assertNotIn("PPSA01234|eboot.bin", livecheats.read_state()["items"])

    def test_apply_wrong_title_is_refused(self):
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", "PPSA01234_01.000.000.json",
                             title_id="PPSA99999", mods=[0], enable=True)
        self.assertIn("PPSA99999", str(ctx.exception))
        self.assertEqual(self.fake.mem, {})

    def test_disable_all_with_title_id(self):
        livecheats.apply(CFG, "etahen", "json", "PPSA01234_01.000.000.json",
                         title_id="PPSA01234", mods=[0], enable=True)
        res = livecheats.disable_all(CFG, "PPSA01234")
        self.assertEqual(res["titleId"], "PPSA01234")
        self.assertEqual([a["name"] for a in res["applied"]], ["Infinite Health"])
        self.assertEqual(self.fake.read_memory(CFG, 123, BASE + 0x100, 3), bytes.fromhex("488B00"))


if __name__ == "__main__":
    unittest.main()
