import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from ps5link import cheats, livecheats, settings

# The debugger module is written by a sibling task. Use it when it is there,
# otherwise put a small stand-in in sys.modules and patch its functions.
try:
    from ps5link import debugger as dbg
except Exception:
    dbg = types.ModuleType("ps5link.debugger")
    sys.modules["ps5link.debugger"] = dbg
    import ps5link
    ps5link.debugger = dbg
if not hasattr(dbg, "DebuggerError"):
    class DebuggerError(Exception):
        pass
    dbg.DebuggerError = DebuggerError

CFG = {"host": "192.0.2.10"}
BASE = 0x10000000
GAME = {"pid": 123, "name": "eboot.bin", "appId": 45, "titleId": "PPSA01234"}
SHELL = {"pid": 9, "name": "SceShellCore", "appId": 0, "titleId": ""}
MAPS = [{"start": BASE, "end": BASE + 0x1000000, "offset": 0, "prot": 5, "name": "eboot.bin"}]

JSON_CHEAT = {
    "name": "Test Game",
    "process": "eboot.bin",
    "credits": ["tester"],
    "mods": [
        {"name": "Infinite Health", "description": "Health stays full", "memory": [
            {"offset": "0x100", "on": "90 90 90", "off": "48 8B 00"},
            {"offset": "200", "on": "C3", "off": "55"},
        ]},
        {"name": "Money", "description": "", "memory": [
            {"offset": "0x300", "on": "00-00-00-00", "off": "01-02-03-04"},
        ]},
        {"name": "Empty mod", "description": "no memory", "memory": []},
    ],
}


class FakeDebugger:
    def __init__(self):
        self.mem = []
        self.writes = []
        self.corrupt = False
        self.processes_list = [dict(SHELL), dict(GAME)]
        self.maps_list = [dict(item) for item in MAPS]
        self.info_value = {"ok": True, "protocol": "1.3", "firmware": 1340, "firmware_text": "13.40",
                           "branding": "ps5debug-NG by Pharaoh2k v1.3.4", "port": 744}

    def info(self, cfg):
        return dict(self.info_value)

    def processes(self, cfg):
        return {"ok": True, "processes": [dict(p) for p in self.processes_list]}

    def maps(self, cfg, pid):
        return {"ok": True, "maps": [dict(m) for m in self.maps_list]}

    def module_base(self, maps, name):
        low = str(name or "").lower()
        for item in maps or []:
            if str(item.get("name") or "").lower() == low:
                return int(item.get("start") or 0)
        return 0

    def write_memory(self, cfg, pid, address, data):
        data = bytes(data)
        self.writes.append((int(pid), int(address), data))
        self.mem.append((int(pid), int(address), data))
        return {"ok": True, "written": len(data)}

    def read_memory(self, cfg, pid, address, size):
        if self.corrupt:
            return b"\x00" * size
        for p, a, d in reversed(self.mem):
            if p == pid and a == address and len(d) == size:
                return d
        return b"\x00" * size


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name
        for name, value in (("DATA_DIR", self.data),):
            patcher = mock.patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.fake = FakeDebugger()
        for name in ("info", "processes", "maps", "module_base", "read_memory", "write_memory"):
            patcher = mock.patch.object(dbg, name, getattr(self.fake, name), create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def use_cheat_file(self, data, fmt="json", file="PPSA01234_01.000.000.json", source="etahen"):
        folder = os.path.join(self.data, "cheats", "files", source)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, file)
        if isinstance(data, str):
            raw = data.encode("utf-8")
        elif isinstance(data, dict):
            raw = json.dumps(data).encode("utf-8")
        else:
            raw = data
        with open(path, "wb") as handle:
            handle.write(raw)
        entry = {
            "source": source, "sourceName": "etaHEN", "format": fmt, "file": file,
            "titleId": "PPSA01234", "version": "01.000.000", "extra": "", "game": "Test Game",
        }
        for name, value in (("find_entry", lambda s, f, n: entry), ("ensure_local", lambda e: path)):
            patcher = mock.patch.object(cheats, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return entry, raw


class ParseTests(Base):
    def test_parse_json_offsets_and_bytes(self):
        parsed = livecheats.parse_json(json.dumps(JSON_CHEAT))
        self.assertEqual(parsed["name"], "Test Game")
        self.assertEqual(parsed["process"], "eboot.bin")
        self.assertEqual(parsed["credits"], ["tester"])
        self.assertEqual(len(parsed["mods"]), 3)
        mod = parsed["mods"][0]
        self.assertEqual(mod["name"], "Infinite Health")
        self.assertEqual(len(mod["steps"]), 2)
        first = mod["steps"][0]
        self.assertEqual(first["offset"], 0x100)
        self.assertEqual(first["on"], b"\x90\x90\x90")
        self.assertEqual(first["off"], b"\x48\x8b\x00")
        self.assertEqual(first["section"], 0)
        self.assertFalse(first["absolute"])
        second = mod["steps"][1]
        self.assertEqual(second["offset"], 0x200)
        self.assertEqual(second["on"], b"\xc3")
        money = parsed["mods"][1]
        self.assertEqual(money["steps"][0]["on"], b"\x00\x00\x00\x00")
        self.assertEqual(money["steps"][0]["off"], b"\x01\x02\x03\x04")
        self.assertEqual(parsed["mods"][2]["steps"], [])

    def test_parse_json_skips_bad_entries_and_rejects_bad_files(self):
        data = {"name": "G", "process": "eboot.bin", "mods": [
            {"name": "Ok", "memory": [
                {"offset": "", "on": "90", "off": "00"},
                {"offset": "zz", "on": "90", "off": "00"},
                {"offset": "10", "on": "", "off": "00"},
                {"offset": "10", "on": "9", "off": "00"},
                {"offset": "10", "on": "90 90", "off": "00", "section": 1, "absolute": False},
            ]},
        ]}
        parsed = livecheats.parse_json(json.dumps(data))
        steps = parsed["mods"][0]["steps"]
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["on"], b"\x90\x90")
        self.assertEqual(steps[0]["section"], 1)
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_json("{not json")
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_json("[]")
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_json(json.dumps({"name": "G", "mods": [{"name": "x", "memory": [{"offset": "", "on": "90"}]}]}))

    def test_parse_shn_xml(self):
        text = (
            '<?xml version="1.0" encoding="utf-16"?>'
            '<Trainer xmlns:xsd="http://w3.org/2001/XMLSchema" Game="Rayman" Moder="hejran7" '
            'Cusa="PPSA01234" Version="01.00" Process="eboot.bin">'
            '<Cheat Text="Unlimited Health" Description="stays">'
            '<Cheatline><Offset>F3A4A</Offset><Section>0</Section>'
            '<ValueOn>B9-02-00-90</ValueOn><ValueOff>8B-8F-90-00</ValueOff></Cheatline>'
            '<Cheatline><Offset>0x10</Offset><Section>2</Section>'
            '<ValueOn>90</ValueOn><ValueOff>00</ValueOff></Cheatline>'
            '</Cheat></Trainer>'
        )
        parsed = livecheats.parse_shn(text)
        self.assertEqual(parsed["name"], "Rayman")
        self.assertEqual(parsed["process"], "eboot.bin")
        self.assertEqual(parsed["credits"], ["hejran7"])
        steps = parsed["mods"][0]["steps"]
        self.assertEqual(steps[0]["offset"], 0xF3A4A)
        self.assertEqual(steps[0]["on"], b"\xb9\x02\x00\x90")
        self.assertEqual(steps[0]["off"], b"\x8b\x8f\x90\x00")
        self.assertEqual(steps[1]["section"], 2)
        self.assertEqual(steps[1]["offset"], 0x10)
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_shn("<Trainer><Cheat Text='x'/></Trainer>")
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_shn("<NotATrainer/>")
        with self.assertRaises(livecheats.LiveCheatsError):
            livecheats.parse_shn("<Trainer><Cheat Text='x'><Cheatline>")

    def test_decode_utf16_and_utf8(self):
        shn = '<Trainer Game="G" Process="eboot.bin"/>'
        self.assertTrue(livecheats._decode(shn.encode("utf-16"), "shn").startswith("<Trainer"))
        self.assertTrue(livecheats._decode(b"\xef\xbb\xbf" + shn.encode("utf-8"), "json").startswith("<Trainer"))
        self.assertTrue(livecheats._decode(shn.encode("utf-16-le"), "shn").startswith("<Trainer"))


class PlanTests(Base):
    def test_plan_adds_module_base_and_absolute(self):
        cheat = livecheats.parse_json(json.dumps({"name": "G", "process": "eboot.bin", "mods": [
            {"name": "A", "memory": [
                {"offset": "0x100", "on": "90", "off": "00"},
                {"offset": "0x200000000", "on": "C3", "off": "55", "absolute": True},
            ]},
            {"name": "B", "memory": [{"offset": "300", "on": "01", "off": "02", "section": 1}]},
            {"name": "C", "memory": [{"offset": "400", "on": "06", "off": "07"}]},
        ]}))
        result = livecheats.plan(cheat, MAPS)
        self.assertEqual(result["module_base"], BASE)
        self.assertEqual(result["process"], "eboot.bin")
        self.assertEqual(len(result["writes"]), 3)
        self.assertEqual(result["writes"][0]["address"], BASE + 0x100)
        self.assertEqual(result["writes"][1]["address"], 0x200000000)
        self.assertTrue(result["writes"][1]["absolute"])
        self.assertEqual(result["writes"][2]["address"], BASE + 0x400)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["mod"], 1)
        self.assertIn("section 1", result["skipped"][0]["reason"])

    def test_plan_skips_when_module_base_is_zero(self):
        cheat = livecheats.parse_json(json.dumps(JSON_CHEAT))
        result = livecheats.plan(cheat, [])
        self.assertEqual(result["module_base"], 0)
        self.assertEqual(result["writes"], [])
        self.assertTrue(all("not loaded" in item["reason"] for item in result["skipped"]))
        self.assertEqual({item["mod"] for item in result["skipped"]}, {0, 1})

    def test_plan_skips_absolute_zero_and_no_module(self):
        parsed = livecheats.parse_json(json.dumps({"name": "G", "process": "eboot.bin", "mods": [
            {"name": "A", "memory": [{"offset": "10", "on": "90", "off": "00"},
                                      {"offset": "0", "on": "91", "off": "00", "absolute": True}]},
        ]}))
        parsed["process"] = ""
        cheat = parsed
        result = livecheats.plan(cheat, MAPS)
        self.assertEqual(result["writes"], [])
        reasons = [item["reason"] for item in result["skipped"]]
        self.assertTrue(any("does not name a module" in r for r in reasons))
        self.assertTrue(any("absolute address of 0" in r for r in reasons))


class StatusTests(Base):
    def test_status_with_game(self):
        res = livecheats.status(CFG)
        self.assertTrue(res["running"])
        self.assertEqual(res["game"]["pid"], 123)
        self.assertEqual(res["game"]["titleId"], "PPSA01234")
        self.assertEqual(res["debugger"]["port"], 744)
        self.assertIn("PPSA01234", res["message"])

    def test_status_without_game(self):
        self.fake.processes_list = [dict(SHELL)]
        res = livecheats.status(CFG)
        self.assertFalse(res["running"])
        self.assertIsNone(res["game"])
        self.assertIn("no game is running", res["message"])

    def test_status_wraps_debugger_error(self):
        def fail(cfg):
            raise dbg.DebuggerError("ps5debug-NG is not running on the PS5 (port 744 is closed).")
        with mock.patch.object(dbg, "info", fail, create=True):
            with self.assertRaises(livecheats.LiveCheatsError) as ctx:
                livecheats.status(CFG)
        self.assertIn("port 744 is closed", str(ctx.exception))


class LoadFileTests(Base):
    def test_load_json_file_and_hash(self):
        entry, raw = self.use_cheat_file(JSON_CHEAT)
        res = livecheats.load_file("etahen", "json", entry["file"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["fmt"], "json")
        self.assertEqual(res["source"], "etahen")
        self.assertEqual(res["text"], raw.decode("utf-8"))
        import hashlib
        self.assertEqual(res["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(res["size"], len(raw))

    def test_load_shn_utf16_file(self):
        text = '<Trainer Game="G" Process="eboot.bin"><Cheat Text="A"><Cheatline><Offset>10</Offset><ValueOn>90</ValueOn><ValueOff>00</ValueOff></Cheatline></Cheat></Trainer>'
        entry, _raw = self.use_cheat_file(text.encode("utf-16"), fmt="shn", file="PPSA01234_01.00.shn")
        res = livecheats.load_file("etahen", "shn", entry["file"])
        self.assertIn("<Trainer", res["text"])
        parsed = livecheats.parse_cheat(res["fmt"], res["text"])
        self.assertEqual(parsed["mods"][0]["steps"][0]["offset"], 0x10)

    def test_load_refuses_mc4_and_unknown(self):
        for fmt in ("mc4", "exe", ""):
            with self.assertRaises(livecheats.LiveCheatsError):
                livecheats.load_file("etahen", fmt, "PPSA01234_01.00.mc4")
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.load_file("etahen", "mc4", "PPSA01234_01.00.mc4")
        self.assertIn("encrypted", str(ctx.exception))

    def test_load_wraps_cheats_errors(self):
        def nope(source, fmt, file):
            raise cheats.CheatsError("The cheat file is not in the cheat list.")
        with mock.patch.object(cheats, "find_entry", nope):
            with self.assertRaises(livecheats.LiveCheatsError) as ctx:
                livecheats.load_file("etahen", "json", "PPSA01234_01.00.json")
        self.assertIn("not in the cheat list", str(ctx.exception))

    def test_load_missing_file(self):
        entry, _raw = self.use_cheat_file(JSON_CHEAT)
        with mock.patch.object(cheats, "ensure_local", lambda e: os.path.join(self.data, "missing.json")):
            with self.assertRaises(livecheats.LiveCheatsError) as ctx:
                livecheats.load_file("etahen", "json", entry["file"])
        self.assertIn("Could not read", str(ctx.exception))


class StateTests(Base):
    def test_state_round_trip_and_bad_entries(self):
        state = livecheats.read_state()
        self.assertEqual(state["items"], {})
        state["items"]["PPSA01234|eboot.bin"] = {
            "titleId": "PPSA01234", "process": "eboot.bin", "gameName": "Test",
            "file": {"source": "etahen", "format": "json", "file": "a.json"},
            "mods": [{"index": 0, "name": "A"}, {"index": 2, "name": "C"}],
            "updated": "2026-12-27 10:00:00",
        }
        livecheats.write_state(state)
        back = livecheats.read_state()
        self.assertEqual(back["items"]["PPSA01234|eboot.bin"]["mods"], [{"index": 0, "name": "A"}, {"index": 2, "name": "C"}])
        with open(livecheats.state_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        self.assertEqual(raw["version"], 1)

    def test_state_bad_file_gives_empty(self):
        os.makedirs(self.data, exist_ok=True)
        with open(livecheats.state_path(), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        self.assertEqual(livecheats.read_state()["items"], {})
        with open(livecheats.state_path(), "w", encoding="utf-8") as handle:
            json.dump({"items": {"k": {"mods": [{"index": "x"}, {"index": -1}], "file": "bad"}}}, handle)
        self.assertEqual(livecheats.read_state()["items"], {})

    def test_state_entry_limit(self):
        state = {"version": 1, "items": {}}
        for i in range(205):
            state["items"]["PPSA%05d|eboot.bin" % i] = {
                "titleId": "PPSA%05d" % i, "process": "eboot.bin", "file": {},
                "mods": [{"index": 0, "name": "A"}], "updated": "2026-12-27 %02d:%02d:%02d" % (i % 24, i % 60, i % 60),
            }
        livecheats.write_state(state)
        self.assertLessEqual(len(livecheats.read_state()["items"]), 200)


class ApplyTests(Base):
    def setUp(self):
        super().setUp()
        self.entry, _raw = self.use_cheat_file(JSON_CHEAT)

    def test_enable_one_mod_writes_on_bytes_and_saves_state(self):
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], title_id="PPSA01234", mods=[0])
        self.assertTrue(res["ok"])
        self.assertEqual(res["pid"], 123)
        self.assertEqual(res["titleId"], "PPSA01234")
        self.assertEqual(res["process"], "eboot.bin")
        self.assertEqual(res["applied"], [{"mod": 0, "name": "Infinite Health", "writes": 2}])
        self.assertEqual(res["skipped"], [])
        self.assertEqual(res["state"], ["Infinite Health"])
        on_map = {m["index"]: m["on"] for m in res["mods"]}
        self.assertEqual(on_map, {0: True, 1: False, 2: False})
        self.assertEqual(self.fake.writes, [
            (123, BASE + 0x100, b"\x90\x90\x90"),
            (123, BASE + 0x200, b"\xc3"),
        ])
        self.assertIn("Turned on 1 cheat", res["message"])
        state = livecheats.read_state()["items"]["PPSA01234|eboot.bin"]
        self.assertEqual(state["file"], {"source": "etahen", "format": "json", "file": self.entry["file"]})
        self.assertEqual(state["mods"], [{"index": 0, "name": "Infinite Health"}])

    def test_enable_all_mods_with_writes(self):
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=None)
        self.assertEqual([a["mod"] for a in res["applied"]], [0, 1])
        self.assertEqual(len(self.fake.writes), 3)
        self.assertEqual(res["state"], ["Infinite Health", "Money"])
        self.assertEqual(res["mods"][2]["on"], False)

    def test_enable_one_more_mod_keeps_earlier_state(self):
        livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[1])
        self.assertEqual(res["state"], ["Infinite Health", "Money"])
        on_map = {m["index"]: m["on"] for m in res["mods"]}
        self.assertEqual(on_map, {0: True, 1: True, 2: False})

    def test_enable_section_mod_is_refused(self):
        data = {"name": "G", "process": "eboot.bin", "mods": [
            {"name": "Needs section", "memory": [{"offset": "10", "on": "90", "off": "00", "section": 1}]},
        ]}
        self.use_cheat_file(data)
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=None)
        self.assertIn("section 1", str(ctx.exception))
        self.assertEqual(self.fake.writes, [])
        self.assertEqual(livecheats.read_state()["items"], {})

        with self.assertRaises(livecheats.LiveCheatsError) as ctx2:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.assertIn("section 1", str(ctx2.exception))

    def test_enable_without_module_base_is_refused(self):
        self.fake.maps_list = []
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.assertIn("not loaded", str(ctx.exception))
        self.assertEqual(self.fake.writes, [])

    def test_enable_without_running_game(self):
        self.fake.processes_list = [dict(SHELL)]
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.assertIn("No running game", str(ctx.exception))
        self.assertEqual(self.fake.writes, [])

    def test_enable_readback_mismatch_rolls_back_and_keeps_state(self):
        self.fake.corrupt = True
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.assertIn("Infinite Health", str(ctx.exception))
        self.assertEqual(self.fake.writes[0], (123, BASE + 0x100, b"\x90\x90\x90"))
        self.assertEqual(self.fake.writes[1], (123, BASE + 0x100, b"\x48\x8b\x00"))
        self.assertEqual(livecheats.read_state()["items"], {})

    def test_disable_uses_off_bytes_and_clears_state(self):
        livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.fake.writes.clear()
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], title_id="PPSA01234", mods=None, enable=False)
        self.assertEqual(res["applied"], [{"mod": 0, "name": "Infinite Health", "writes": 2}])
        self.assertEqual(self.fake.writes, [
            (123, BASE + 0x100, b"\x48\x8b\x00"),
            (123, BASE + 0x200, b"\x55"),
        ])
        self.assertEqual(res["state"], [])
        self.assertEqual({m["index"]: m["on"] for m in res["mods"]}, {0: False, 1: False, 2: False})
        self.assertIn("Turned off 1 cheat", res["message"])
        self.assertEqual(livecheats.read_state()["items"], {})

    def test_disable_without_state_is_a_noop(self):
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=None, enable=False)
        self.assertEqual(res["applied"], [])
        self.assertIn("No live cheats are marked as on", res["message"])
        self.assertEqual(self.fake.writes, [])

    def test_disable_without_off_bytes_skips_and_keeps_state(self):
        data = {"name": "G", "process": "eboot.bin", "mods": [
            {"name": "No off", "memory": [{"offset": "10", "on": "90", "off": ""}]},
        ]}
        self.use_cheat_file(data)
        livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.fake.writes.clear()
        res = livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0], enable=False)
        self.assertEqual(res["applied"], [])
        self.assertEqual(self.fake.writes, [])
        self.assertIn("no off bytes", res["skipped"][0]["reason"])
        self.assertEqual(res["state"], ["No off"])
        self.assertEqual(livecheats.read_state()["items"]["PPSA01234|eboot.bin"]["mods"], [{"index": 0, "name": "No off"}])

    def test_disable_readback_mismatch_puts_on_bytes_back(self):
        livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0])
        self.fake.writes.clear()
        self.fake.corrupt = True
        with self.assertRaises(livecheats.LiveCheatsError) as ctx:
            livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0], enable=False)
        self.assertIn("Infinite Health", str(ctx.exception))
        self.assertEqual(self.fake.writes[0], (123, BASE + 0x100, b"\x48\x8b\x00"))
        self.assertEqual(self.fake.writes[1], (123, BASE + 0x100, b"\x90\x90\x90"))
        state = livecheats.read_state()["items"]["PPSA01234|eboot.bin"]
        self.assertEqual(state["mods"], [{"index": 0, "name": "Infinite Health"}])

    def test_disable_all_turns_off_state_mods(self):
        livecheats.apply(CFG, "etahen", "json", self.entry["file"], mods=[0, 1])
        self.fake.writes.clear()
        res = livecheats.disable_all(CFG)
        self.assertEqual({a["mod"] for a in res["applied"]}, {0, 1})
        self.assertEqual([w[1] for w in self.fake.writes], [BASE + 0x100, BASE + 0x200, BASE + 0x300])
        self.assertEqual(res["state"], [])
        self.assertEqual(livecheats.read_state()["items"], {})
        self.assertIn("Turned off 2 cheats", res["message"])

    def test_disable_all_without_state(self):
        res = livecheats.disable_all(CFG)
        self.assertEqual(res["applied"], [])
        self.assertIn("No live cheats are marked as on", res["message"])
        self.assertEqual(self.fake.writes, [])

    def test_shn_apply_through_library(self):
        text = (
            '<Trainer Game="G" Process="eboot.bin">'
            '<Cheat Text="Health"><Cheatline><Offset>100</Offset><Section>0</Section>'
            '<ValueOn>90-90</ValueOn><ValueOff>48-8B</ValueOff></Cheatline></Cheat></Trainer>'
        )
        entry, _raw = self.use_cheat_file(text, fmt="shn", file="PPSA01234_01.00.shn")
        res = livecheats.apply(CFG, "etahen", "shn", entry["file"], mods=[0])
        self.assertEqual(res["applied"], [{"mod": 0, "name": "Health", "writes": 1}])
        self.assertEqual(self.fake.writes, [(123, BASE + 0x100, b"\x90\x90")])


if __name__ == "__main__":
    unittest.main()
