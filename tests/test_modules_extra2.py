"""Tests for dumpcheck, forge and selftest local logic (no real PS5, no network)."""

import io
import json
import os
import tempfile
import time
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

from ps5link import dumpcheck, forge, selftest, settings

GAME = "PPSA12345-app0_Demo"
GAME2 = "PPSA22345-app0_Other"
DLC = "EP9000-PPSA01521_00-BURNINGSHORESPS5-ac"
BIG_SIZE = dumpcheck.MIN_DUP_SIZE + 1


def write(base, rel, data):
    path = os.path.join(base, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


# -- dumpcheck -------------------------------------------------------------


class DumpCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        for patcher in (
            mock.patch.object(settings, "DUMPS_DIR", self.root),
            mock.patch.object(settings, "ensure_dirs", lambda: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.reset()
        self.addCleanup(self.reset)

    def reset(self):
        dumpcheck._state.update({
            "active": False, "state": "idle", "message": "", "folder": "",
            "done": 0, "total": 0, "result": None, "error": "", "cancel": False,
            "started": 0, "finished": 0,
        })

    def add_game(self, folder=GAME, eboot=b"E" * 16, param=b'{"title": "Demo"}', extra=None):
        base = os.path.join(self.root, folder)
        os.makedirs(base, exist_ok=True)
        files = {}
        if eboot is not None:
            files["eboot.bin"] = eboot
        if param is not None:
            files["sce_sys/param.json"] = param
        files.update(extra or {})
        for rel, data in files.items():
            write(base, rel, data)
        return base

    def add_info(self, folder, data):
        path = os.path.join(self.root, folder + ".dump-info.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def test_scan_empty_dump_folder(self):
        res = dumpcheck._scan("")
        self.assertEqual(res["folders"], [])
        self.assertEqual(res["totals"], {"folders": 0, "files": 0, "bytes": 0, "issues": 0})
        self.assertEqual(res["duplicates"], [])
        self.assertEqual(res["duplicatesWasted"], 0)
        self.assertEqual(res["duplicateFiles"], 0)
        self.assertEqual(res["message"], "There are no dump folders in data/dumps yet.")

    def test_healthy_game_folder(self):
        self.add_game()
        entry, big = dumpcheck._check_folder(GAME)
        self.assertEqual(entry["kind"], "game")
        self.assertEqual(entry["titleId"], "PPSA12345")
        self.assertEqual(entry["files"], 2)
        self.assertEqual(entry["bytes"], 16 + len(b'{"title": "Demo"}'))
        self.assertEqual(entry["zeroFiles"], 0)
        self.assertEqual(entry["issues"], [])
        self.assertFalse(entry["hasInfo"])
        self.assertEqual(big, [])

    def test_missing_eboot_and_param_are_reported(self):
        self.add_game(eboot=None, param=None, extra={"readme.txt": b"hi"})
        entry, _big = dumpcheck._check_folder(GAME)
        self.assertEqual(entry["issues"], ["eboot.bin is missing", "sce_sys/param.json is missing"])

    def test_empty_eboot_is_reported_once(self):
        self.add_game(eboot=b"", param=b"{}")
        entry, _big = dumpcheck._check_folder(GAME)
        self.assertEqual(entry["zeroFiles"], 1)
        self.assertIn("eboot.bin is empty", entry["issues"])
        self.assertNotIn("eboot.bin is missing", entry["issues"])
        self.assertTrue(any(item.startswith("1 zero-byte file (for example eboot.bin)") for item in entry["issues"]))

    def test_zero_byte_files_are_counted(self):
        self.add_game(extra={"empties/a.bin": b"", "empties/b.bin": b""})
        entry, _big = dumpcheck._check_folder(GAME)
        self.assertEqual(entry["files"], 4)
        self.assertEqual(entry["zeroFiles"], 2)
        self.assertTrue(any(item.startswith("2 zero-byte files") for item in entry["issues"]))

    def test_dlc_and_other_folders_skip_game_file_checks(self):
        write(os.path.join(self.root, DLC), "data.bin", b"x" * 10)
        write(os.path.join(self.root, "notes"), "readme.txt", b"hi")
        dlc, _ = dumpcheck._check_folder(DLC)
        self.assertEqual(dlc["kind"], "dlc")
        self.assertEqual(dlc["titleId"], "PPSA01521")
        self.assertEqual(dlc["issues"], [])
        other, _ = dumpcheck._check_folder("notes")
        self.assertEqual(other["kind"], "other")
        self.assertEqual(other["titleId"], "")
        self.assertEqual(other["issues"], [])

    def test_dump_info_bytes_mismatch(self):
        self.add_game(eboot=b"E" * 16, param=b"{}")
        self.add_info(GAME, {"bytes": 5})
        entry, _ = dumpcheck._check_folder(GAME)
        self.assertTrue(entry["hasInfo"])
        self.assertEqual(entry["issues"], ["dump-info says 5 B, files add up to 18 B"])
        self.add_info(GAME, {"bytes": 18})
        entry, _ = dumpcheck._check_folder(GAME)
        self.assertEqual(entry["issues"], [])

    def test_same_size_files_are_compared_by_hash(self):
        self.add_game(eboot=b"A" * BIG_SIZE)
        self.add_game(GAME2, eboot=b"A" * BIG_SIZE)
        res = dumpcheck._scan("")
        self.assertEqual(res["totals"]["folders"], 2)
        self.assertEqual(res["duplicateFiles"], 1)
        self.assertEqual(res["duplicatesWasted"], BIG_SIZE)
        self.assertEqual(len(res["duplicates"]), 1)
        dup = res["duplicates"][0]
        self.assertEqual(dup["size"], BIG_SIZE)
        self.assertEqual(dup["count"], 2)
        self.assertEqual(len(dup["hash"]), 16)
        self.assertEqual({item["folder"] for item in dup["files"]}, {GAME, GAME2})
        self.assertIn("1 duplicate file", res["message"])

    def test_different_content_or_small_files_are_not_duplicates(self):
        self.add_game(eboot=b"A" * BIG_SIZE)
        self.add_game(GAME2, eboot=b"B" * BIG_SIZE)
        self.assertEqual(dumpcheck._scan("")["duplicates"], [])
        for folder in (GAME, GAME2):
            write(os.path.join(self.root, folder), "eboot.bin", b"s" * 10)
        res = dumpcheck._scan("")
        self.assertEqual(res["duplicates"], [])
        self.assertEqual(res["duplicateFiles"], 0)

    def test_single_folder_filter_and_missing_folder(self):
        self.add_game()
        res = dumpcheck._scan(GAME)
        self.assertEqual(res["totals"]["folders"], 1)
        self.assertEqual(res["folders"][0]["folder"], GAME)
        with self.assertRaises(dumpcheck.DumpCheckError):
            dumpcheck._check_folder("PPSA99999-app0_Missing")

    def test_start_and_cancel_guards(self):
        with self.assertRaises(dumpcheck.DumpCheckError) as ctx:
            dumpcheck.start("bad/name")
        self.assertIn("not valid", str(ctx.exception))
        self.assertFalse(dumpcheck.cancel())
        dumpcheck._state["active"] = True
        with self.assertRaises(dumpcheck.DumpCheckError) as ctx:
            dumpcheck.start("")
        self.assertIn("already running", str(ctx.exception))
        self.assertTrue(dumpcheck.cancel())
        self.assertTrue(dumpcheck._cancelled())
        dumpcheck._state["active"] = False
        self.assertFalse(dumpcheck.cancel())


# -- forge -----------------------------------------------------------------


class FakeResponse:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = io.BytesIO(b"".join(line + b"\n" for line in lines))
        self.code = code
        self.terminated = False

    def wait(self, timeout=None):
        return self.code

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True


class ForgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.dumps = os.path.join(self.root, "dumps")
        self.tools = os.path.join(self.root, "tools")
        os.makedirs(self.dumps)
        os.makedirs(self.tools)
        for patcher in (
            mock.patch.object(settings, "DUMPS_DIR", self.dumps),
            mock.patch.object(settings, "ensure_dirs", lambda: None),
            mock.patch.object(forge, "TOOLS_DIR", self.tools),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        forge._cancel.clear()
        self.addCleanup(forge._cancel.clear)
        self.reset()
        self.addCleanup(self.reset)

    def reset(self):
        with forge._lock:
            forge._state.update({
                "active": False, "state": "idle", "message": "", "error": "",
                "folder": "", "title": "", "format": "", "formatLabel": "",
                "output": "", "outputName": "", "outputBytes": 0,
                "stage": "", "stageLabel": "", "stageDone": 0, "stageTotal": 0,
                "done": 0, "total": 0, "speed": 0.0, "eta": None,
                "cliVersion": "", "startedAt": 0.0, "finishedAt": 0.0, "log": [],
            })
            forge._proc["p"] = None

    def add_game(self, folder=GAME, eboot=b"E" * 16, param=b"{}"):
        base = os.path.join(self.dumps, folder)
        write(base, "eboot.bin", eboot)
        write(base, "sce_sys/param.json", param)
        return base

    def test_stage_labels(self):
        self.assertEqual(forge._stage_label("compress-assets"), "Compressing the game assets")
        self.assertEqual(forge._stage_label("DONE"), "Done")
        self.assertEqual(forge._stage_label("verify-hash"), "Verify hash")
        self.assertEqual(forge._stage_label("new_stage"), "New stage")
        self.assertEqual(forge._stage_label(""), "")
        self.assertEqual(forge._stage_label(None), "")

    def test_paths_and_system_flags(self):
        self.assertEqual(forge._cli_path(), os.path.join(self.tools, "ps5-dump-forge-cli.exe" if os.name == "nt" else "ps5-dump-forge-cli"))
        self.assertEqual(forge._meta_path(), os.path.join(self.tools, "ps5-dump-forge-cli.json"))
        with mock.patch.object(forge.sys, "platform", "win32"):
            self.assertEqual(forge._flag_os(), "windows")
        with mock.patch.object(forge.sys, "platform", "darwin"):
            self.assertEqual(forge._flag_os(), "macos")
        with mock.patch.object(forge.sys, "platform", "linux"):
            self.assertEqual(forge._flag_os(), "linux")
        with mock.patch.object(forge.platform, "machine", return_value="AMD64"):
            self.assertEqual(forge._flag_arch(), "x86-64")
        with mock.patch.object(forge.platform, "machine", return_value="aarch64"):
            self.assertEqual(forge._flag_arch(), "arm64")

    def test_pick_asset_for_this_system(self):
        name = "ps5-dump-forge-cli-%s-%s%s" % (
            forge._flag_os(), forge._flag_arch(), ".exe" if os.name == "nt" else "",
        )
        other = "ps5-dump-forge-cli-other-arch"
        assets = [{"name": "SHA256SUMS"}, {"name": other}, {"name": name, "size": 5}]
        self.assertEqual(forge._pick_asset(assets)["name"], name)
        self.assertIsNone(forge._pick_asset([{"name": other}, {"name": "README.md"}]))
        self.assertIsNone(forge._pick_asset([]))

    def test_load_title_from_info_or_folder_name(self):
        self.assertEqual(forge._load_title(GAME), GAME)
        path = os.path.join(self.dumps, GAME + ".dump-info.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"title": "Demo Game"}, f)
        self.assertEqual(forge._load_title(GAME), "Demo Game")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(forge._load_title(GAME), GAME)

    def test_cleanup_output_removes_only_this_output(self):
        keep = write(self.dumps, "other.pkg", b"x")
        keep2 = write(self.dumps, "out.pkg.bak", b"x")
        write(self.dumps, "out.pkg", b"x")
        write(self.dumps, "out.pkg.tmp.part", b"x")
        write(self.dumps, "out.pkg.part", b"x")
        forge._cleanup_output(os.path.join(self.dumps, "out.pkg"))
        self.assertTrue(os.path.isfile(keep))
        self.assertTrue(os.path.isfile(keep2))
        for name in ("out.pkg", "out.pkg.tmp.part", "out.pkg.part"):
            self.assertFalse(os.path.exists(os.path.join(self.dumps, name)), name)

    def test_note_truncates_and_keeps_tail(self):
        forge._note("")
        self.assertEqual(forge._state["log"], [])
        forge._note("x" * 400)
        self.assertEqual(len(forge._state["message"]), 300)
        for index in range(forge.LOG_TAIL + 5):
            forge._note("line %d" % index)
        log = forge._state["log"]
        self.assertEqual(len(log), forge.LOG_TAIL)
        self.assertEqual(log[-1], "line %d" % (forge.LOG_TAIL + 4))
        self.assertEqual(log[0], "line 5")

    def test_status_defaults_and_existing_output(self):
        snap = forge.status()
        self.assertFalse(snap["active"])
        self.assertEqual(snap["percent"], 0.0)
        self.assertEqual(snap["speed"], 0.0)
        self.assertIsNone(snap["eta"])
        self.assertFalse(snap["outputExists"])
        self.assertFalse(snap["cliReady"])
        self.assertEqual(snap["cliVersion"], "")
        self.assertEqual([f["id"] for f in snap["formats"]], ["pkg", "ffpkg", "exfat"])
        out = write(self.dumps, GAME + ".pkg", b"12345")
        forge._state.update(state="done", done=5, total=5, output=out)
        snap = forge.status()
        self.assertFalse(snap["active"])
        self.assertEqual(snap["percent"], 100.0)
        self.assertTrue(snap["outputExists"])
        self.assertEqual(snap["outputBytes"], 5)

    def test_status_eta_from_speed_or_elapsed_time(self):
        with mock.patch.object(forge.time, "time", return_value=1000.0):
            forge._state.update(state="running", startedAt=990.0, done=20, total=100, speed=0.0)
            snap = forge.status()
            self.assertTrue(snap["active"])
            self.assertAlmostEqual(snap["speed"], 2.0)
            self.assertEqual(snap["eta"], 40)
            forge._state.update(speed=10.0)
            self.assertEqual(forge.status()["eta"], 8)
            forge._state.update(done=100)
            self.assertIsNone(forge.status()["eta"])
            forge._state.update(state="done")
            snap = forge.status()
            self.assertEqual(snap["speed"], 0.0)
            self.assertIsNone(snap["eta"])

    def test_start_validation_errors(self):
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start("bad/name")
        self.assertIn("not valid", str(ctx.exception))
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start("PPSA99999-app0_Missing")
        self.assertIn("not on this PC", str(ctx.exception))
        os.makedirs(os.path.join(self.dumps, GAME))
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start(GAME)
        self.assertIn("Pick a game dump folder", str(ctx.exception))
        self.add_game()
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start(GAME, "zip")
        self.assertIn("Pick FPKG", str(ctx.exception))
        write(self.dumps, GAME + ".pkg", b"old")
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start(GAME, "pkg")
        self.assertEqual(ctx.exception.status, 409)
        self.assertTrue(ctx.exception.exists)
        self.assertIn("already exists", str(ctx.exception))
        forge._state["active"] = True
        with self.assertRaises(forge.ForgeError) as ctx:
            forge.start(GAME, "ffpkg")
        self.assertIn("already running", str(ctx.exception))

    def test_start_prepares_state_and_starts_worker(self):
        self.add_game()
        thread = mock.Mock()
        with mock.patch.object(forge.threading, "Thread", return_value=thread) as thread_cls:
            res = forge.start(GAME, "ffpkg")
        self.assertTrue(res["active"])
        self.assertEqual(res["state"], "preparing")
        self.assertEqual(res["folder"], GAME)
        self.assertEqual(res["title"], GAME)
        self.assertEqual(res["format"], "ffpkg")
        self.assertEqual(res["formatLabel"], "FFPKG (.ffpkg)")
        self.assertEqual(res["output"], os.path.join(self.dumps, GAME + ".ffpkg"))
        self.assertEqual(res["outputName"], GAME + ".ffpkg")
        self.assertTrue(thread.start.called)
        args = thread_cls.call_args.kwargs["args"]
        self.assertEqual(args[1:], (GAME, "ffpkg", os.path.join(self.dumps, GAME + ".ffpkg")))

    def test_cancel_when_idle_and_active(self):
        self.assertFalse(forge._cancel.is_set())
        self.assertEqual(forge.cancel()["state"], "idle")
        self.assertFalse(forge._cancel.is_set())
        forge._state.update(active=True, state="running")
        res = forge.cancel()
        self.assertTrue(forge._cancel.is_set())
        self.assertEqual(res["message"], "Stopping the conversion...")

    def test_ensure_cli_uses_a_kept_tool(self):
        path = forge._cli_path()
        with open(path, "wb") as f:
            f.write(b"x" * (1024 * 1024 + 1))
        with mock.patch.object(forge.urllib.request, "urlopen", side_effect=AssertionError("downloaded again")):
            self.assertEqual(forge.ensure_cli(), path)

    def test_ensure_cli_release_without_matching_tool(self):
        notes = []
        body = json.dumps({"tag_name": "v1.0", "assets": [{"name": "README.md"}]}).encode("utf-8")
        with mock.patch.object(forge.urllib.request, "urlopen", return_value=FakeResponse(body)):
            with self.assertRaises(forge.ForgeError) as ctx:
                forge.ensure_cli(notes.append)
        self.assertIn("has no PC tool", str(ctx.exception))
        self.assertEqual(notes, ["Getting the PS5 Dump Forge tool from GitHub..."])
        self.assertFalse(os.path.exists(forge._cli_path()))

    def test_ensure_cli_rate_limit_message(self):
        error = urllib.error.HTTPError("https://example.test", 403, "rate limited", {}, None)
        self.addCleanup(error.close)
        with mock.patch.object(forge.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(forge.ForgeError) as ctx:
                forge.ensure_cli()
        self.assertIn("limiting requests", str(ctx.exception))

    def test_worker_builds_output_and_replaces_old_file(self):
        base = self.add_game()
        out_path = os.path.join(self.dumps, GAME + ".pkg")
        work_path = os.path.join(self.dumps, GAME + ".forge-new.pkg")
        with open(out_path, "wb") as f:
            f.write(b"old")
        calls = {}

        def fake_popen(cmd, **kwargs):
            calls["cmd"] = cmd
            calls["cwd"] = kwargs.get("cwd")
            with open(cmd[cmd.index("-o") + 1], "wb") as f:
                f.write(b"new-package")
            return FakeProc([
                b'{"kind": "progress", "stage": "compress", "done": 50, "total": 100, "bytes_per_s": 10, '
                b'"stage_done": 1, "stage_total": 2}',
                b"plain tool line",
            ])

        with mock.patch.object(forge, "ensure_cli", return_value="cli"), \
                mock.patch.object(forge.shutil, "disk_usage", return_value=SimpleNamespace(free=3 * 1024 ** 3)), \
                mock.patch.object(forge.subprocess, "Popen", side_effect=fake_popen):
            forge._worker(base, GAME, "pkg", out_path)
        self.assertEqual(calls["cmd"], ["cli", "convert", base, "--to", "pkg", "--kraken", "fast", "-o", work_path])
        self.assertEqual(calls["cwd"], base)
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), b"new-package")
        self.assertFalse(os.path.exists(work_path))
        snap = forge.status()
        self.assertEqual(snap["state"], "done")
        self.assertFalse(snap["active"])
        self.assertEqual(snap["stage"], "done")
        self.assertEqual(snap["percent"], 100.0)
        self.assertEqual(snap["outputBytes"], len(b"new-package"))
        self.assertIn("saved to data/dumps/%s.pkg" % GAME, snap["log"][-1])
        self.assertIn("plain tool line", snap["log"])

    def test_worker_failure_keeps_old_output(self):
        base = self.add_game()
        out_path = os.path.join(self.dumps, GAME + ".pkg")
        with open(out_path, "wb") as f:
            f.write(b"old")

        with mock.patch.object(forge, "ensure_cli", return_value="cli"), \
                mock.patch.object(forge.shutil, "disk_usage", return_value=SimpleNamespace(free=3 * 1024 ** 3)), \
                mock.patch.object(forge.subprocess, "Popen", return_value=FakeProc([
                    b'{"kind": "error", "message": "disk exploded"}',
                ], code=1)):
            forge._worker(base, GAME, "pkg", out_path)
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertFalse(os.path.exists(os.path.join(self.dumps, GAME + ".forge-new.pkg")))
        snap = forge.status()
        self.assertEqual(snap["state"], "error")
        self.assertFalse(snap["active"])
        self.assertIn("disk exploded", snap["error"])
        self.assertIn("disk exploded", snap["message"])
        self.assertIn("disk exploded", snap["log"])


# -- selftest --------------------------------------------------------------


class FakeFTP:
    files = {}
    dirs = {}
    fail_login = None
    fail_exit = False
    logins = 0

    def __init__(self, cfg):
        self.cfg = cfg

    def __enter__(self):
        FakeFTP.logins += 1
        if FakeFTP.fail_login is not None:
            raise FakeFTP.fail_login
        return self

    def __exit__(self, *args):
        if FakeFTP.fail_exit:
            raise selftest.ftpclient.FTPError("close failed")
        return False

    def listdir(self, path):
        if path not in FakeFTP.dirs:
            raise selftest.ftpclient.FTPError("no such folder")
        return [dict(item) for item in FakeFTP.dirs[path]]

    def read_text(self, path, missing_ok=True, limit=None, **kwargs):
        if path in FakeFTP.files:
            return FakeFTP.files[path]
        if missing_ok:
            return None
        raise selftest.ftpclient.FTPError("missing file")


class MemFTP:
    store = {}
    dirs = set()
    fail_makedirs = False
    extra_after = 0
    data_lists = 0

    def __init__(self, cfg):
        self.cfg = cfg

    @classmethod
    def reset(cls, initial_dirs=("/data",), initial_files=None):
        cls.store = dict(initial_files or {})
        cls.dirs = set(initial_dirs)
        cls.fail_makedirs = False
        cls.extra_after = 0
        cls.data_lists = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def listdir(self, path):
        if path not in self.dirs:
            raise selftest.ftpclient.FTPError("no such folder")
        prefix = path.rstrip("/") + "/"
        entries = []
        for full in sorted(set(self.store) | self.dirs):
            if not full.startswith(prefix):
                continue
            rest = full[len(prefix):]
            if not rest or "/" in rest:
                continue
            entries.append({
                "name": rest, "path": full, "dir": full in self.dirs,
                "size": len(self.store.get(full, b"")), "modified": "",
            })
        if path == "/data":
            cls = type(self)
            cls.data_lists += 1
            if cls.extra_after and cls.data_lists >= cls.extra_after:
                entries.append({"name": "leftover", "path": "/data/leftover", "dir": False, "size": 0, "modified": ""})
        return entries

    def makedirs(self, path):
        if type(self).fail_makedirs:
            raise selftest.ftpclient.FTPError("cannot make folder")
        current = ""
        for part in path.strip("/").split("/"):
            current += "/" + part
            self.dirs.add(current)

    def write_bytes(self, path, data, atomic=True):
        self.store[path] = data

    def remote_size(self, path):
        if path not in self.store:
            raise selftest.ftpclient.FTPError("missing")
        return len(self.store[path])

    def download_bytes(self, path, limit=None):
        if path not in self.store:
            raise selftest.ftpclient.FTPError("missing")
        return self.store[path]

    def rename(self, src, dst):
        if src not in self.store:
            raise selftest.ftpclient.FTPError("missing")
        self.store[dst] = self.store.pop(src)

    def delete(self, path, is_dir=False):
        if is_dir:
            self.dirs.discard(path)
            for full in list(self.store):
                if full.startswith(path + "/"):
                    del self.store[full]
        else:
            self.store.pop(path, None)


class SelftestBase(unittest.TestCase):
    def setUp(self):
        self.cfg = {
            "host": "192.0.2.10", "ftp_port": 2121, "elf_port": 9021,
            "pkg_port": 9090, "sh_port": 2323, "klog_port": 3232,
        }
        self.open_ports = {2121, 9021, 9090, 3232, 8080}
        self.port_calls = []
        self.pkg_state = {"items": [{"state": "done"}, {"state": "downloading"}]}
        self.pkg_error = None
        self.procs = [{"pid": 1, "cmd": "a"}, {"pid": 2, "cmd": "b"}, {"pid": 3, "cmd": "c"}]
        self.process_error = None
        self.run_output = "Filesystem      Size  Used Avail Capacity\n/dev/da0  100G  1G  99G  1%\n"
        self.run_error = None
        self.klog_state = {"connected": True, "error": "", "buffer": 10, "host": "192.0.2.10", "port": 3232}
        self.klog_ensured = 0
        self.catalog = [{"name": "Demo App", "repo": "x/y"}]
        self.catalog_error = None
        self.release = {"tag": "v1.2.3"}
        FakeFTP.files = {
            selftest.nexhen.CONFIG_INI: "[services]\nelfldr = true\nftpsrv = true\ngdbsrv = false\n",
            selftest.nexhen.PAYLOADS_INI: "ps5-exporter.elf?autoload\n",
            selftest.autoloader.AUTOLOAD_TXT: "ps5-exporter.elf\n",
        }
        FakeFTP.dirs = {
            "/data": [{"name": "nexHEN", "path": "/data/nexHEN", "dir": True}],
            selftest.nexhen.PAYLOAD_DIR: [
                {"name": "ps5-exporter.elf", "path": selftest.nexhen.PAYLOAD_DIR + "/ps5-exporter.elf", "dir": False},
            ],
        }
        FakeFTP.fail_login = None
        FakeFTP.fail_exit = False
        FakeFTP.logins = 0

        def port_open(host, port, timeout=0.8):
            self.port_calls.append((host, port))
            return port in self.open_ports

        def get_state(cfg):
            if self.pkg_error:
                raise self.pkg_error
            return self.pkg_state

        def list_processes(cfg):
            if self.process_error:
                raise self.process_error
            return list(self.procs)

        def run(cfg, command):
            if self.run_error:
                raise self.run_error
            return self.run_output

        def ensure(cfg):
            self.klog_ensured += 1
            return {}

        def load_catalog():
            if self.catalog_error:
                raise self.catalog_error
            return self.catalog

        patchers = (
            mock.patch.object(selftest.console, "port_open", side_effect=port_open),
            mock.patch.object(selftest.ftpclient, "PS5FTP", FakeFTP),
            mock.patch.object(selftest.pkg, "get_state", side_effect=get_state),
            mock.patch.object(selftest.shell, "list_processes", side_effect=list_processes),
            mock.patch.object(selftest.shell, "run", side_effect=run),
            mock.patch.object(selftest.klog.reader, "ensure", side_effect=ensure),
            mock.patch.object(selftest.klog.reader, "status", side_effect=lambda since=0: dict(self.klog_state)),
            mock.patch.object(selftest.store, "load_catalog", side_effect=load_catalog),
            mock.patch.object(selftest.store, "latest_release", side_effect=lambda item: dict(self.release)),
        )
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def rows(self, result):
        return {row["id"]: row for row in result["results"]}


class SelftestTests(SelftestBase):
    def test_run_without_host(self):
        res = selftest.run({"host": ""})
        self.assertTrue(res["ok"])
        self.assertEqual(res["title"], "Full PS5 test")
        self.assertEqual(res["host"], "")
        self.assertEqual(res["failed"], 1)
        self.assertEqual(len(res["results"]), 1)
        self.assertEqual(res["results"][0]["id"], "address")
        self.assertEqual(res["results"][0]["status"], "fail")
        self.assertEqual(self.port_calls, [])

    def test_result_counts(self):
        rows = [
            {"id": "a", "label": "A", "status": "pass", "detail": ""},
            {"id": "b", "label": "B", "status": "fail", "detail": ""},
            {"id": "c", "label": "C", "status": "warn", "detail": ""},
            {"id": "d", "label": "D", "status": "skip", "detail": ""},
        ]
        res = selftest._result("h", rows, time.monotonic() - 0.05)
        self.assertTrue(res["ok"])
        self.assertEqual((res["passed"], res["failed"], res["warned"], res["skipped"]), (1, 1, 1, 1))
        self.assertGreaterEqual(res["duration_ms"], 40)
        self.assertIs(res["results"], rows)
        self.assertEqual(res["host"], "h")

    def test_run_all_good_and_no_bare_shell_probe(self):
        res = selftest.run(self.cfg)
        rows = self.rows(res)
        self.assertEqual(res["failed"], 0)
        self.assertEqual(res["warned"], 0)
        self.assertEqual(res["skipped"], 0)
        self.assertEqual(len(res["results"]), 16)
        self.assertEqual(set(rows), {
            "address", "port-ftp", "port-elf", "port-installer", "port-klog", "port-web", "port-sh",
            "ftp", "hen-config", "hen-payloads", "autoload", "pkg", "sh-ps", "sh-df", "klog", "store",
        })
        self.assertEqual(res["passed"], 16)
        self.assertEqual(rows["port-sh"]["detail"], "Answers on 192.0.2.10:2323.")
        self.assertEqual(rows["port-sh"]["status"], "pass")
        self.assertIn("3 processes listed", rows["sh-ps"]["detail"])
        self.assertIn("99G", rows["sh-df"]["detail"])
        self.assertIn("2 item(s), 1 still active", rows["pkg"]["detail"])
        self.assertIn("Connected to 192.0.2.10:3232", rows["klog"]["detail"])
        self.assertIn("Demo App v1.2.3", rows["store"]["detail"])
        self.assertIn("elfldr", rows["hen-config"]["detail"])
        self.assertIn("gdbsrv", rows["hen-config"]["detail"])
        self.assertIn("1 payload(s)", rows["autoload"]["detail"])
        self.assertIn("1 startup entry", rows["hen-payloads"]["detail"])
        called_ports = [port for _host, port in self.port_calls]
        self.assertNotIn(2323, called_ports, "port 2323 must not be bare-probed")
        self.assertEqual(sorted(called_ports), [2121, 3232, 8080, 9021, 9090])
        self.assertNotIn(None, res["results"])

    def test_shell_failure_keeps_df_row(self):
        self.process_error = selftest.shell.ShellError("The shell server did not answer in time.")
        res = selftest.run(self.cfg)
        rows = self.rows(res)
        self.assertEqual(rows["port-sh"]["status"], "fail")
        self.assertEqual(rows["port-sh"]["detail"], "No answer on 192.0.2.10:2323.")
        self.assertEqual(rows["sh-ps"]["status"], "fail")
        self.assertIn("did not answer", rows["sh-ps"]["detail"])
        self.assertEqual(rows["sh-df"]["status"], "pass")
        self.assertEqual(res["failed"], 1 + 1)

    def test_ftp_closed_skips_ftp_rows(self):
        self.open_ports.discard(2121)
        res = selftest.run(self.cfg)
        rows = self.rows(res)
        self.assertEqual(FakeFTP.logins, 0)
        for cid in ("ftp", "hen-config", "hen-payloads", "autoload"):
            self.assertEqual(rows[cid]["status"], "skip", cid)
            self.assertEqual(rows[cid]["detail"], "Skipped: the FTP port is closed.")
        self.assertEqual(rows["pkg"]["status"], "pass")
        self.assertEqual(rows["port-ftp"]["status"], "fail")

    def test_ftp_login_failure_skips_ftp_rows(self):
        FakeFTP.fail_login = selftest.ftpclient.FTPError("login refused")
        res = selftest.run(self.cfg)
        ids = [row["id"] for row in res["results"]]
        self.assertEqual(ids.count("ftp"), 1, "the FTP row must not be added twice")
        rows = self.rows(res)
        self.assertEqual(rows["ftp"]["status"], "fail")
        self.assertEqual(rows["ftp"]["detail"], "login refused")
        for cid in ("hen-config", "hen-payloads", "autoload"):
            self.assertEqual(rows[cid]["status"], "skip", cid)
            self.assertEqual(rows[cid]["detail"], "Skipped: FTP login failed.")

    def test_ftp_close_error_keeps_the_report(self):
        FakeFTP.fail_exit = True
        res = selftest.run(self.cfg)
        rows = self.rows(res)
        self.assertEqual(len(res["results"]), 16)
        self.assertEqual(rows["ftp"]["status"], "pass")
        self.assertEqual(rows["sh-ps"]["status"], "pass")
        self.assertEqual(rows["store"]["status"], "pass")

    def test_missing_ftp_files_warn_or_fail(self):
        FakeFTP.files = {}
        res = selftest.run(self.cfg)
        rows = self.rows(res)
        self.assertEqual(rows["ftp"]["status"], "pass")
        self.assertEqual(rows["hen-config"]["status"], "fail")
        self.assertIn("was not found", rows["hen-config"]["detail"])
        self.assertEqual(rows["hen-payloads"]["status"], "warn")
        self.assertIn("payloads.ini was not found yet", rows["hen-payloads"]["detail"])
        self.assertEqual(rows["autoload"]["status"], "warn")
        self.assertIn("Not set up yet", rows["autoload"]["detail"])

    def test_missing_startup_payload_is_listed(self):
        FakeFTP.files[selftest.nexhen.PAYLOADS_INI] = "present.elf\nmissing.elf\n"
        FakeFTP.dirs[selftest.nexhen.PAYLOAD_DIR] = [
            {"name": "present.elf", "path": selftest.nexhen.PAYLOAD_DIR + "/present.elf", "dir": False},
        ]
        res = selftest.run(self.cfg)
        row = self.rows(res)["hen-payloads"]
        self.assertEqual(row["status"], "pass")
        self.assertIn("Missing files: missing.elf.", row["detail"])

    def test_pkg_failure_and_closed_port(self):
        self.pkg_error = selftest.pkg.PkgError("is not nexHEN's package installer")
        res = selftest.run(self.cfg)
        row = self.rows(res)["pkg"]
        self.assertEqual(row["status"], "fail")
        self.assertIn("not nexHEN's package installer", row["detail"])
        self.pkg_error = None
        self.open_ports.discard(9090)
        res = selftest.run(self.cfg)
        row = self.rows(res)["pkg"]
        self.assertEqual(row["status"], "skip")
        self.assertIn("the PKG installer port is closed", row["detail"])

    def test_klog_failure_and_closed_port(self):
        self.klog_state = {"connected": False, "error": "stream refused", "buffer": 0, "host": "192.0.2.10", "port": 3232}
        res = selftest.run(self.cfg)
        row = self.rows(res)["klog"]
        self.assertEqual(row["status"], "fail")
        self.assertEqual(row["detail"], "stream refused")
        self.assertEqual(self.klog_ensured, 1)
        self.open_ports.discard(3232)
        res = selftest.run(self.cfg)
        row = self.rows(res)["klog"]
        self.assertEqual(row["status"], "skip")
        self.assertIn("the kernel log port is closed", row["detail"])
        self.assertEqual(self.klog_ensured, 1)

    def test_store_empty_and_error(self):
        self.catalog = []
        res = selftest.run(self.cfg)
        row = self.rows(res)["store"]
        self.assertEqual(row["status"], "fail")
        self.assertIn("catalog.json has no items", row["detail"])
        self.catalog_error = selftest.store.StoreError("GitHub is offline")
        res = selftest.run(self.cfg)
        row = self.rows(res)["store"]
        self.assertEqual(row["status"], "fail")
        self.assertEqual(row["detail"], "GitHub is offline")

    def test_listing_names_and_old_test_folders(self):
        self.assertEqual(
            selftest._listing_names([
                {"name": "b", "dir": False}, {"name": "a", "dir": True}, {"name": "A", "dir": False},
            ]),
            ["A", "a/", "b"],
        )

        class RawClient:
            def __init__(self):
                self.deleted = []
                self.tree = {
                    "/data": [
                        {"name": selftest.SAFE_TEST_NAME + "old", "path": "/data/" + selftest.SAFE_TEST_NAME + "old", "dir": True},
                        {"name": selftest.SAFE_TEST_NAME + "mix", "path": "/data/" + selftest.SAFE_TEST_NAME + "mix", "dir": True},
                        {"name": "other", "path": "/data/other", "dir": True},
                    ],
                    "/data/" + selftest.SAFE_TEST_NAME + "old": [
                        {"name": "test.bin", "path": "/data/" + selftest.SAFE_TEST_NAME + "old/test.bin", "dir": False},
                    ],
                    "/data/" + selftest.SAFE_TEST_NAME + "mix": [
                        {"name": "keep.txt", "path": "/data/" + selftest.SAFE_TEST_NAME + "mix/keep.txt", "dir": False},
                    ],
                }

            def listdir(self, path):
                return [dict(item) for item in self.tree.get(path, [])]

            def delete(self, path, is_dir=False):
                self.deleted.append((path, is_dir))

        client = RawClient()
        rows = []
        selftest._remove_old_test_folders(client, rows)
        self.assertEqual(client.deleted, [
            ("/data/" + selftest.SAFE_TEST_NAME + "old/test.bin", False),
            ("/data/" + selftest.SAFE_TEST_NAME + "old", True),
        ])
        self.assertEqual([(r["id"], r["status"]) for r in rows], [("leftovers", "pass"), ("leftovers", "warn")])
        self.assertIn("Removed 1 test folder(s)", rows[0]["detail"])
        self.assertIn(selftest.SAFE_TEST_NAME + "mix", rows[1]["detail"])


class SafeWriteTests(SelftestBase):
    def setUp(self):
        super().setUp()
        MemFTP.reset()
        patcher = mock.patch.object(selftest.ftpclient, "PS5FTP", MemFTP)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_safe_write_without_host(self):
        res = selftest.run_safe_write({"host": ""})
        self.assertTrue(res["ok"])
        self.assertEqual(res["title"], "Safe write test")
        self.assertFalse(res["clean"])
        self.assertEqual([(r["id"], r["status"]) for r in res["results"]], [("address", "fail")])

    def test_safe_write_happy_path_leaves_data_unchanged(self):
        MemFTP.reset(initial_dirs=("/data", "/data/homebrew"), initial_files={"/data/readme.txt": b"hi"})
        before_files = dict(MemFTP.store)
        before_dirs = set(MemFTP.dirs)
        res = selftest.run_safe_write(self.cfg)
        self.assertTrue(res["ok"])
        self.assertTrue(res["clean"])
        self.assertEqual(res["failed"], 0)
        self.assertEqual([r["id"] for r in res["results"]], [
            "address", "snapshot", "mkdir", "upload", "read", "rename", "delete", "cleanup", "after",
        ])
        self.assertTrue(all(r["status"] == "pass" for r in res["results"]))
        rows = self.rows(res)
        self.assertIn("Uploaded", rows["upload"]["detail"])
        self.assertIn("same size", rows["upload"]["detail"])
        self.assertIn("Removed /data/" + selftest.SAFE_TEST_NAME, rows["cleanup"]["detail"])
        self.assertIn("same 2 item(s) as before", rows["after"]["detail"])
        self.assertEqual(MemFTP.store, before_files)
        self.assertEqual(MemFTP.dirs, before_dirs)

    def test_safe_write_folder_not_created(self):
        MemFTP.reset(initial_dirs=("/data",))
        MemFTP.fail_makedirs = True
        res = selftest.run_safe_write(self.cfg)
        rows = self.rows(res)
        self.assertEqual(rows["mkdir"]["status"], "fail")
        self.assertIn("cannot make folder", rows["mkdir"]["detail"])
        self.assertEqual(rows["cleanup"]["status"], "pass")
        self.assertIn("was not created", rows["cleanup"]["detail"])
        self.assertEqual(rows["after"]["status"], "pass")
        self.assertTrue(res["clean"])

    def test_safe_write_reports_data_change(self):
        MemFTP.reset(initial_dirs=("/data",))
        MemFTP.extra_after = 4
        res = selftest.run_safe_write(self.cfg)
        row = self.rows(res)["after"]
        self.assertEqual(row["status"], "fail")
        self.assertIn("new: leftover", row["detail"])
        self.assertFalse(res["clean"])


if __name__ == "__main__":
    unittest.main()
