import json
import os
import socket
import tempfile
import unittest
from unittest import mock

from ps5link import ftpclient, history, media, mediapreview, pkg, settings

CFG = {"host": "192.0.2.5", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


# -- history ---------------------------------------------------------------


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "history.json")
        for patcher in (
            mock.patch.object(history, "_PATH", self.path),
            mock.patch.object(history.settings, "DATA_DIR", self.tmp.name),
            mock.patch.object(history.settings, "ensure_dirs"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _read(self):
        with open(self.path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_add_returns_entry_and_saves_it(self):
        entry = history.add("pkg", "game.pkg", "ok", size=123)
        self.assertEqual(entry["kind"], "pkg")
        self.assertEqual(entry["name"], "game.pkg")
        self.assertEqual(entry["result"], "ok")
        self.assertEqual(entry["size"], 123)
        self.assertRegex(entry["time"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertEqual(history.list_items(), [entry])
        self.assertEqual(self._read(), [entry])

    def test_newest_entry_comes_first(self):
        history.add("a", "first")
        history.add("b", "second")
        history.add("c", "third")
        self.assertEqual([item["name"] for item in history.list_items()], ["third", "second", "first"])

    def test_defaults_and_coercion(self):
        entry = history.add(None, None)
        self.assertEqual(entry["kind"], "None")
        self.assertEqual(entry["name"], "")
        self.assertEqual(entry["result"], "ok")
        entry = history.add("pkg", 42, None)
        self.assertEqual(entry["name"], "42")
        self.assertEqual(entry["result"], "None")

    def test_long_name_is_cut_to_200_chars(self):
        entry = history.add("pkg", "x" * 250)
        self.assertEqual(len(entry["name"]), 200)
        self.assertEqual(len(history.list_items()[0]["name"]), 200)

    def test_extra_none_values_are_skipped(self):
        entry = history.add("pkg", "g.pkg", ok=True, note=None, list=[1, 2], info={"a": 1})
        self.assertNotIn("note", entry)
        self.assertTrue(entry["ok"])
        self.assertEqual(entry["list"], [1, 2])
        self.assertEqual(entry["info"], {"a": 1})
        self.assertEqual(history.list_items()[0], entry)

    def test_keeps_only_max_items(self):
        for index in range(history.MAX_ITEMS + 5):
            history.add("pkg", "n%03d" % index)
        items = history.list_items()
        self.assertEqual(len(items), history.MAX_ITEMS)
        self.assertEqual(items[0]["name"], "n%03d" % (history.MAX_ITEMS + 4))
        self.assertEqual(items[-1]["name"], "n005")
        self.assertEqual(len(self._read()), history.MAX_ITEMS)

    def test_save_leaves_no_temp_files(self):
        history.add("pkg", "a.pkg")
        history.add("pkg", "b.pkg")
        self.assertEqual(os.listdir(self.tmp.name), ["history.json"])

    def test_clear_empties_the_list(self):
        history.add("pkg", "a.pkg")
        history.clear()
        self.assertEqual(history.list_items(), [])
        self.assertEqual(self._read(), [])
        self.assertEqual(os.listdir(self.tmp.name), ["history.json"])

    def test_clear_without_file_creates_empty_list(self):
        history.clear()
        self.assertEqual(self._read(), [])

    def test_load_missing_file(self):
        self.assertEqual(history.list_items(), [])

    def test_load_bad_json_returns_empty(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(history.list_items(), [])
        entry = history.add("pkg", "after.pkg")
        self.assertEqual(history.list_items(), [entry])

    def test_load_non_list_returns_empty(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"a": 1}, f)
        self.assertEqual(history.list_items(), [])

    def test_load_drops_non_dict_entries(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump([{"name": "ok"}, "bad", 3, None, ["x"]], f)
        self.assertEqual(history.list_items(), [{"name": "ok"}])

    def test_load_os_error_returns_empty(self):
        with mock.patch.object(history, "_PATH", self.tmp.name):
            self.assertEqual(history.list_items(), [])

    def test_add_when_save_fails_still_returns_entry(self):
        with mock.patch.object(history, "_PATH", self.tmp.name):
            entry = history.add("pkg", "lost.pkg")
        self.assertEqual(entry["name"], "lost.pkg")


# -- media -----------------------------------------------------------------


def entry(path, name=None, is_dir=False, size=0, modified=""):
    return {
        "name": name if name is not None else path.rsplit("/", 1)[-1],
        "path": path,
        "dir": is_dir,
        "size": size,
        "modified": modified,
    }


class FakeFTP:
    tree = {}
    fail_paths = set()
    fail_connect = None
    deleted = []
    instances = []

    def __init__(self, cfg, timeout=10):
        self.cfg = cfg
        self.closed = False
        FakeFTP.instances.append(self)

    def __enter__(self):
        if FakeFTP.fail_connect is not None:
            raise FakeFTP.fail_connect
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def listdir(self, path):
        if path in FakeFTP.fail_paths:
            raise ftpclient.FTPError("no such folder")
        return FakeFTP.tree.get(path, [])

    def delete(self, path, is_dir=False):
        FakeFTP.deleted.append((path, is_dir))


class MediaTests(unittest.TestCase):
    def setUp(self):
        FakeFTP.tree = {}
        FakeFTP.fail_paths = set()
        FakeFTP.fail_connect = None
        FakeFTP.deleted = []
        FakeFTP.instances = []
        patcher = mock.patch.object(media.ftpclient, "PS5FTP", FakeFTP)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _basic_tree(self):
        photo = "/user/av_contents/photo"
        video = "/user/av_contents/video"
        FakeFTP.tree = {
            photo: [
                entry(photo + "/PPSA12345", is_dir=True),
                entry(photo + "/.hidden", is_dir=True),
                entry(photo + "/.dot.png", size=1, modified="2026-12-22 12:00:00"),
                entry(photo + "/note.meta", size=1, modified="2026-12-22 12:00:00"),
            ],
            photo + "/PPSA12345": [entry(photo + "/PPSA12345/01", is_dir=True)],
            photo + "/PPSA12345/01": [
                entry(photo + "/PPSA12345/01/a.png", size="12", modified="2026-12-22 10:00:00"),
                entry(photo + "/PPSA12345/01/b.jxr", size=20, modified="2026-12-22 11:00:00"),
                entry(photo + "/PPSA12345/01/c.webm", size=30, modified="2026-12-22 09:00:00"),
                entry(photo + "/PPSA12345/01/d.txt", size=4, modified="2026-12-22 09:00:00"),
            ],
            video: [
                entry(video + "/CUSA01234", is_dir=True),
                entry(video + "/e.PNG", size=5, modified="2026-12-22 08:00:00"),
            ],
            video + "/CUSA01234": [
                entry(video + "/CUSA01234/clip.mp4", size="99", modified="2026-12-22 13:00:00"),
            ],
        }

    def test_list_captures_marks_kind_title_and_flags(self):
        self._basic_tree()
        result = media.list_captures(CFG)
        self.assertEqual(result["total"], 6)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["counts"], {"photo": 4, "video": 2})
        by_name = {item["name"]: item for item in result["items"]}
        self.assertEqual(set(by_name), {"a.png", "b.jxr", "c.webm", "d.txt", "e.PNG", "clip.mp4"})

        a = by_name["a.png"]
        self.assertEqual(a["path"], "/user/av_contents/photo/PPSA12345/01/a.png")
        self.assertEqual(a["kind"], "photo")
        self.assertEqual(a["size"], 12)
        self.assertEqual(a["modified"], "2026-12-22 10:00:00")
        self.assertEqual(a["folder"], "PPSA12345/01")
        self.assertEqual(a["ext"], ".png")
        self.assertEqual(a["titleId"], "PPSA12345")
        self.assertTrue(a["previewable"])
        self.assertFalse(a["playable"])
        self.assertFalse(a["hdr"])

        b = by_name["b.jxr"]
        self.assertTrue(b["hdr"])
        self.assertFalse(b["previewable"])
        self.assertFalse(b["playable"])

        c = by_name["c.webm"]
        self.assertTrue(c["playable"])
        self.assertFalse(c["previewable"])

        d = by_name["d.txt"]
        self.assertFalse(d["previewable"])
        self.assertFalse(d["playable"])
        self.assertFalse(d["hdr"])

        e = by_name["e.PNG"]
        self.assertEqual(e["ext"], ".png")
        self.assertEqual(e["kind"], "video")
        self.assertEqual(e["titleId"], "")
        self.assertTrue(e["previewable"])

        clip = by_name["clip.mp4"]
        self.assertEqual(clip["titleId"], "CUSA01234")
        self.assertEqual(clip["size"], 99)
        self.assertTrue(clip["playable"])
        self.assertEqual(clip["folder"], "CUSA01234")

        for item in ("a.png", "b.jxr", "c.webm", "d.txt", "e.PNG", "clip.mp4"):
            self.assertNotEqual(item, ".dot.png")
            self.assertNotEqual(item, "note.meta")

    def test_items_sort_by_modified_then_name_descending(self):
        self._basic_tree()
        names = [item["name"] for item in media.list_captures(CFG)["items"]]
        self.assertEqual(names, ["clip.mp4", "b.jxr", "a.png", "d.txt", "c.webm", "e.PNG"])

    def test_kind_filter_walks_only_that_root(self):
        self._basic_tree()
        photos = media.list_captures(CFG, "photo")
        self.assertEqual(photos["counts"], {"photo": 4, "video": 0})
        self.assertEqual({item["kind"] for item in photos["items"]}, {"photo"})
        videos = media.list_captures(CFG, "video")
        self.assertEqual(videos["counts"], {"photo": 0, "video": 2})
        self.assertEqual({item["kind"] for item in videos["items"]}, {"video"})

    def test_unknown_kind_falls_back_to_all(self):
        self._basic_tree()
        self.assertEqual(media.list_captures(CFG, "bogus")["total"], 6)
        self.assertEqual(media.list_captures(CFG, None)["total"], 6)
        self.assertEqual(media.list_captures(CFG, " PHOTO ")["total"], 4)

    def test_limit_and_truncated_flag(self):
        self._basic_tree()
        result = media.list_captures(CFG, "all", limit=2)
        self.assertEqual(result["total"], 6)
        self.assertTrue(result["truncated"])
        self.assertEqual([item["name"] for item in result["items"]], ["clip.mp4", "b.jxr"])
        self.assertEqual(result["counts"], {"photo": 4, "video": 2})
        exact = media.list_captures(CFG, "all", limit=6)
        self.assertFalse(exact["truncated"])

    def test_unreadable_folder_is_skipped(self):
        self._basic_tree()
        FakeFTP.fail_paths = {"/user/av_contents/photo/PPSA12345/01"}
        result = media.list_captures(CFG)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["counts"], {"photo": 0, "video": 2})

    def test_ftp_error_on_connect_raises_media_error(self):
        FakeFTP.fail_connect = ftpclient.FTPError("FTP is off")
        with self.assertRaises(media.MediaError) as ctx:
            media.list_captures(CFG)
        self.assertIn("FTP is off", str(ctx.exception))

    def test_deep_folders_stop_after_depth_6(self):
        root = "/user/av_contents/photo"
        tree = {root: [entry(root + "/l1", is_dir=True)]}
        for level in range(1, 8):
            path = root + "".join("/l%d" % n for n in range(1, level + 1))
            next_dir = path + "/l%d" % (level + 1)
            tree[path] = [entry(next_dir, is_dir=True), entry(path + "/f%d.txt" % level)]
        FakeFTP.tree = tree
        names = sorted(item["name"] for item in media.list_captures(CFG, "photo")["items"])
        self.assertEqual(names, ["f1.txt", "f2.txt", "f3.txt", "f4.txt", "f5.txt", "f6.txt"])

    def test_visit_cap_stops_the_walk(self):
        root = "/user/av_contents/photo"
        FakeFTP.tree = {
            root: [entry(root + "/f%d.png" % index, size=index) for index in range(6)],
        }
        with mock.patch.object(media, "MAX_VISIT", 3):
            result = media.list_captures(CFG, "photo")
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(result["items"]), 3)

    def test_entries_without_size_or_modified_use_defaults(self):
        root = "/user/av_contents/photo"
        FakeFTP.tree = {
            root: [{"name": "x.png", "path": root + "/x.png", "dir": False}],
        }
        item = media.list_captures(CFG, "photo")["items"][0]
        self.assertEqual(item["size"], 0)
        self.assertEqual(item["modified"], "")

    def test_delete_capture_accepts_capture_files(self):
        self.assertTrue(media.delete_capture(CFG, "/user/av_contents/photo/PPSA12345/01/a.png"))
        self.assertTrue(media.delete_capture(CFG, "/user/av_contents/video/CUSA01234/clip.mp4"))
        self.assertEqual(
            FakeFTP.deleted,
            [
                ("/user/av_contents/photo/PPSA12345/01/a.png", False),
                ("/user/av_contents/video/CUSA01234/clip.mp4", False),
            ],
        )

    def test_delete_capture_accepts_backslash_path(self):
        self.assertTrue(media.delete_capture(CFG, "\\user\\av_contents\\photo\\a.png"))
        self.assertEqual(FakeFTP.deleted, [("/user/av_contents/photo/a.png", False)])

    def test_delete_capture_rejects_other_paths(self):
        for path in (
            "",
            None,
            "/data/homebrew/x.png",
            "/user/av_contents/photo",
            "/user/av_contents/photo/",
            "/user/av_contents/photos/a.png",
            "/user/av_contents/photo/../../data/nexHEN/config.ini",
            "/user/av_contents/photo2/a.png",
            "/user/av_contents/other/a.png",
        ):
            with self.subTest(path=path):
                with self.assertRaises(media.MediaError):
                    media.delete_capture(CFG, path)
        self.assertEqual(FakeFTP.deleted, [])

    def test_video_and_image_extensions_match_preview_module(self):
        self.assertEqual(media.VIDEO_EXTS, tuple(mediapreview.VIDEO_TYPES))
        self.assertEqual(media.SKIP_EXTS, (".meta", ".dat", ".ext"))
        self.assertEqual(media.TITLE_RE.findall("PPSA12345"), ["PPSA12345"])
        self.assertEqual(media.TITLE_RE.findall("PPSA1234"), [])
        self.assertEqual(media.TITLE_RE.findall("ppsa12345"), [])


# -- pkg -------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self.body = body

    def read(self):
        return self.body


class FakeConn:
    def __init__(self, result):
        self.result = result
        self.calls = []
        self.closed = False

    def request(self, method, path, body=b"", headers=None):
        self.calls.append((method, path, body, headers))

    def getresponse(self):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def close(self):
        self.closed = True


class FakeSocket:
    def __init__(self, chunks=None):
        self.chunks = list(chunks or [])
        self.sent = []
        self.timeouts = []
        self.closed = False

    def sendall(self, data):
        self.sent.append(data)

    def settimeout(self, value):
        self.timeouts.append(value)

    def recv(self, size):
        if self.chunks:
            chunk = self.chunks.pop(0)
            if isinstance(chunk, Exception):
                raise chunk
            return chunk
        return b""

    def close(self):
        self.closed = True


STATE = {"deleteAfter": False, "items": [{"id": 1, "state": "done"}]}


class PkgTests(unittest.TestCase):
    def _conn(self, result):
        conn = FakeConn(result)
        patcher = mock.patch.object(pkg.http.client, "HTTPConnection", return_value=conn)
        patcher.start()
        self.addCleanup(patcher.stop)
        return conn

    def _post(self, result=None, default=(200, b"{}")):
        patcher = mock.patch.object(pkg, "_post_small", return_value=result or default)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    # address and helpers

    def test_addr_requires_host(self):
        for cfg in ({}, {"host": ""}, {"host": "   "}):
            with self.subTest(cfg=cfg):
                with self.assertRaises(pkg.PkgError) as ctx:
                    pkg._addr(cfg)
                self.assertIn("No PS5 address is set", str(ctx.exception))

    def test_addr_trims_host_and_uses_port(self):
        self.assertEqual(pkg._addr({"host": " 192.0.2.5 "}), ("192.0.2.5", 9090))
        self.assertEqual(pkg._addr({"host": "192.0.2.5", "pkg_port": 9999}), ("192.0.2.5", 9999))
        self.assertEqual(pkg._addr({"host": "192.0.2.5", "pkg_port": None}), ("192.0.2.5", 9090))
        self.assertEqual(pkg._addr({"host": "192.0.2.5", "pkg_port": "9091"}), ("192.0.2.5", 9091))

    def test_error_text_prefers_json_error(self):
        self.assertEqual(pkg._error_text(400, b'{"error": "bad pkg"}'), "bad pkg")
        self.assertEqual(
            pkg._error_text(400, b'{"items": []}'), 'The PS5 installer answered HTTP 400: {"items": []}'
        )
        self.assertEqual(pkg._error_text(502, b""), "The PS5 installer answered HTTP 502.")
        self.assertEqual(pkg._error_text(500, b"plain text"), "The PS5 installer answered HTTP 500: plain text")
        self.assertEqual(pkg._error_text(500, "text body"), "The PS5 installer answered HTTP 500: text body")
        self.assertEqual(pkg._error_text(500, None), "The PS5 installer answered HTTP 500.")
        self.assertEqual(pkg._error_text(500, b"\xff\xfe bad"), "The PS5 installer answered HTTP 500: \ufffd\ufffd bad")
        self.assertEqual(pkg._error_text(400, b'["x"]'), 'The PS5 installer answered HTTP 400: ["x"]')

    def test_check_state_rejects_other_services(self):
        for data in (
            None,
            [],
            "text",
            {},
            {"items": []},
            {"deleteAfter": False},
            {"deleteAfter": False, "items": {}},
        ):
            with self.subTest(data=data):
                with self.assertRaises(pkg.PkgError) as ctx:
                    pkg._check_state(data, "192.0.2.5", 9090)
                self.assertIn("is not nexHEN's package installer", str(ctx.exception))
        self.assertIs(pkg._check_state(STATE, "192.0.2.5", 9090), STATE)

    def test_parse_state(self):
        self.assertEqual(pkg._parse_state(b'{"a": 1}'), {"a": 1})
        self.assertIsNone(pkg._parse_state(b"[1, 2]"))
        self.assertIsNone(pkg._parse_state(b"not json"))
        self.assertIsNone(pkg._parse_state(b"\xff"))

    # get_state

    def test_get_state_success(self):
        conn = self._conn(FakeResponse(200, json.dumps(STATE).encode("utf-8")))
        self.assertEqual(pkg.get_state(CFG), STATE)
        self.assertEqual([(call[0], call[1]) for call in conn.calls], [("GET", "/state")])
        self.assertTrue(conn.closed)

    def test_get_state_non_200(self):
        conn = self._conn(FakeResponse(500, b""))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.get_state(CFG)
        self.assertIn("not nexHEN's package installer (HTTP 500)", str(ctx.exception))
        self.assertTrue(conn.closed)

    def test_get_state_bad_json(self):
        self._conn(FakeResponse(200, b"<html>"))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.get_state(CFG)
        self.assertIn("is not nexHEN's package installer", str(ctx.exception))

    def test_get_state_bad_json_encoding(self):
        self._conn(FakeResponse(200, b"\xff\xfe"))
        with self.assertRaises(pkg.PkgError):
            pkg.get_state(CFG)

    def test_get_state_unexpected_shape(self):
        self._conn(FakeResponse(200, b'{"hello": "world"}'))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.get_state(CFG)
        self.assertIn("is not nexHEN's package installer", str(ctx.exception))

    def test_get_state_unreachable_closes_connection(self):
        for error in (OSError("refused"), pkg.http.client.HTTPException("bad answer")):
            with self.subTest(error=type(error).__name__):
                conn = self._conn(error)
                with self.assertRaises(pkg.PkgError) as ctx:
                    pkg.get_state(CFG)
                self.assertIn("Cannot reach nexHEN's package installer at 192.0.2.5:9090", str(ctx.exception))
                self.assertIn(str(error), str(ctx.exception))
                self.assertTrue(conn.closed)

    # queue actions

    def test_action_rejects_unknown_action(self):
        for act in ("", "delete", "CANCEL", None):
            with self.subTest(act=act):
                with self.assertRaises(pkg.PkgError) as ctx:
                    pkg.action(CFG, act, 1)
                self.assertIn("Unknown installer action", str(ctx.exception))

    def test_action_rejects_bad_item_id(self):
        for item_id in (None, "", "abc", "1.5", 0, -1, []):
            with self.subTest(item_id=item_id):
                with self.assertRaises(pkg.PkgError) as ctx:
                    pkg.action(CFG, "cancel", item_id)
                self.assertIn("Queue item id is missing", str(ctx.exception))

    def test_action_posts_expected_path(self):
        post = self._post((200, json.dumps(STATE).encode("utf-8")))
        self.assertEqual(pkg.action(CFG, "pause", "12"), STATE)
        self.assertEqual(post.call_args, mock.call("192.0.2.5", 9090, "/pause?id=12"))
        for act in pkg.ACTIONS:
            self.assertIsNotNone(pkg.action(CFG, act, 7))

    def test_action_error_status(self):
        self._post((400, b'{"error": "no such item"}'))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.action(CFG, "remove", 99)
        self.assertEqual(str(ctx.exception), "no such item")

    def test_action_returns_none_for_non_json_answer(self):
        self._post((200, b"OK"))
        self.assertIsNone(pkg.action(CFG, "resume", 3))

    def test_action_checks_address_before_posting(self):
        post = self._post((200, b"{}"))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.action({}, "cancel", 1)
        self.assertIn("No PS5 address is set", str(ctx.exception))
        self.assertFalse(post.called)

    def test_clear(self):
        post = self._post((200, json.dumps(STATE).encode("utf-8")))
        self.assertEqual(pkg.clear(CFG), STATE)
        self.assertEqual(post.call_args, mock.call("192.0.2.5", 9090, "/clear"))
        self._post((500, b"boom"))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.clear(CFG)
        self.assertEqual(str(ctx.exception), "The PS5 installer answered HTTP 500: boom")
        self._post((200, b"not json"))
        self.assertIsNone(pkg.clear(CFG))

    def test_toggle_delete(self):
        post = self._post((200, json.dumps({"deleteAfter": True, "items": []}).encode("utf-8")))
        self.assertEqual(pkg.toggle_delete(CFG), {"deleteAfter": True, "items": []})
        self.assertEqual(post.call_args, mock.call("192.0.2.5", 9090, "/toggle-delete"))
        self._post((200, b"[]"))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.toggle_delete(CFG)
        self.assertIn("unexpected answer", str(ctx.exception).lower())
        self._post((400, b'{"error": "busy"}'))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.toggle_delete(CFG)
        self.assertEqual(str(ctx.exception), "busy")

    # add (link or console path)

    def test_add_accepts_links_and_console_paths(self):
        post = self._post((200, json.dumps(STATE).encode("utf-8")))
        link = "https://example.test/game.pkg?sig=abc"
        self.assertEqual(pkg.add(CFG, "  " + link + " "), STATE)
        self.assertEqual(post.call_args, mock.call("192.0.2.5", 9090, "/add", timeout=8.0, body=link.encode("utf-8"), content_type="text/plain; charset=utf-8"))
        for target in (
            "http://example.test/a.pkg",
            "HTTPS://example.test/a.pkg",
            "/data/nexHEN/pkgs/game.pkg",
            "/a.pkg",
            "/data/x.PKG",
        ):
            with self.subTest(target=target):
                post.reset_mock()
                self.assertEqual(pkg.add(CFG, target), STATE)
                self.assertEqual(post.call_args.kwargs["body"], target.encode("utf-8"))

    def test_add_rejects_bad_targets(self):
        post = self._post((200, b"{}"))
        for target in (
            "",
            None,
            "   ",
            "http://",
            "https://",
            "http://example.test/a b.pkg",
            "http://example.test/a\npkg",
            "http://example.test/a\x01.pkg",
            "example.test/a.pkg",
            "C:\\game.pkg",
            "/data/game.zip",
            "/data/game",
            "/data/game\n.pkg",
            "/data/game\x01.pkg",
        ):
            with self.subTest(target=target):
                with self.assertRaises(pkg.PkgError):
                    pkg.add(CFG, target)
        self.assertFalse(post.called)

    def test_add_error_status(self):
        self._post((400, b'{"error": "file not found"}'))
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.add(CFG, "/data/missing.pkg")
        self.assertEqual(str(ctx.exception), "file not found")

    def test_add_returns_none_for_non_json_answer(self):
        self._post((200, b"queued"))
        self.assertIsNone(pkg.add(CFG, "/data/a.pkg"))

    # upload

    def _upload(self, sock, chunks, length, name="game.pkg", timeout=120.0, connect_error=None):
        create = mock.Mock(return_value=sock)
        if connect_error is not None:
            create.side_effect = connect_error
        patcher = mock.patch.object(pkg.socket, "create_connection", create)
        patcher.start()
        self.addCleanup(patcher.stop)
        return create, pkg.upload(CFG, name, length, chunks, timeout=timeout)

    def _reply(self, head, body=b""):
        return [head + b"\r\n\r\n", body] if body else [head + b"\r\n\r\n"]

    def test_upload_success_sends_head_and_chunks(self):
        sock = FakeSocket(self._reply(b"HTTP/1.1 200 OK\r\nContent-Type: application/json", json.dumps(STATE).encode("utf-8")))
        create, result = self._upload(sock, [b"abc", b"", b"de"], 5, name="my file.pkg", timeout=30.0)
        self.assertEqual(result, STATE)
        create.assert_called_once_with(("192.0.2.5", 9090), timeout=10)
        head = sock.sent[0]
        self.assertTrue(head.startswith(b"POST /upload?name=my+file.pkg HTTP/1.1\r\n"))
        self.assertIn(b"Host: 192.0.2.5:9090\r\n", head)
        self.assertIn(b"Content-Type: application/octet-stream\r\n", head)
        self.assertIn(b"Content-Length: 5\r\n", head)
        self.assertIn(b"Connection: close\r\n", head)
        self.assertTrue(head.endswith(b"\r\n\r\n"))
        self.assertEqual(sock.sent[1:], [b"abc", b"de"])
        self.assertEqual(sock.timeouts, [30.0])
        self.assertTrue(sock.closed)

    def test_upload_with_no_body_reads_until_close(self):
        sock = FakeSocket([b"HTTP/1.1 200 OK\r\n\r\n", b'{"deleteAfter": false, "items": []}'])
        _create, result = self._upload(sock, [b"x"], 1)
        self.assertEqual(result, {"deleteAfter": False, "items": []})

    def test_upload_short_body_raises_and_closes(self):
        sock = FakeSocket()
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"abc"], 10)
        self.assertIn("cut short (3 of 10 bytes)", str(ctx.exception))
        self.assertEqual(sock.sent[1:], [b"abc"])
        self.assertTrue(sock.closed)

    def test_upload_connect_error(self):
        sock = FakeSocket()
        create = mock.Mock(side_effect=OSError("refused"))
        with mock.patch.object(pkg.socket, "create_connection", create):
            with self.assertRaises(pkg.PkgError) as ctx:
                pkg.upload(CFG, "a.pkg", 1, [b"x"])
        self.assertIn("Cannot reach nexHEN's package installer at 192.0.2.5:9090", str(ctx.exception))
        self.assertIn("refused", str(ctx.exception))
        self.assertFalse(sock.closed)

    def test_upload_no_answer(self):
        sock = FakeSocket([])
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertIn("closed the connection without an answer", str(ctx.exception))
        self.assertTrue(sock.closed)

    def test_upload_answer_without_headers(self):
        sock = FakeSocket([b"garbage"])
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertIn("unexpected answer", str(ctx.exception))

    def test_upload_bad_status_line(self):
        for raw in (b"BROKEN", b"HTTP/1.1 abc OK", b"HTTP/1.1"):
            with self.subTest(raw=raw):
                sock = FakeSocket([raw + b"\r\n\r\n"])
                with self.assertRaises(pkg.PkgError) as ctx:
                    self._upload(sock, [b"x"], 1)
                self.assertIn("unexpected answer", str(ctx.exception))
                self.assertTrue(sock.closed)

    def test_upload_error_status_uses_error_text(self):
        sock = FakeSocket([b"HTTP/1.1 400 Bad Request\r\n\r\n", b'{"error": "bad package"}'])
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertEqual(str(ctx.exception), "bad package")
        self.assertTrue(sock.closed)

    def test_upload_error_status_plain_text(self):
        sock = FakeSocket([b"HTTP/1.1 500 Oops\r\n\r\n", b"disk full"])
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertEqual(str(ctx.exception), "The PS5 installer answered HTTP 500: disk full")

    def test_upload_returns_none_for_non_dict_json(self):
        for body in (b"not json", b"[1, 2]"):
            with self.subTest(body=body):
                sock = FakeSocket([b"HTTP/1.1 200 OK\r\n\r\n", body])
                _create, result = self._upload(sock, [b"x"], 1)
                self.assertIsNone(result)

    def test_upload_timeout_during_reply(self):
        sock = FakeSocket([socket.timeout("read timed out")])
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertIn("did not answer in time", str(ctx.exception))
        self.assertIn("read timed out", str(ctx.exception))
        self.assertTrue(sock.closed)

    def test_upload_socket_error_during_send(self):
        class Broken(FakeSocket):
            def sendall(self, data):
                raise OSError("connection reset")

        sock = Broken()
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x"], 1)
        self.assertIn("upload to the PS5 failed: connection reset", str(ctx.exception))
        self.assertTrue(sock.closed)

    def test_upload_needs_address(self):
        with self.assertRaises(pkg.PkgError) as ctx:
            pkg.upload({}, "a.pkg", 1, [b"x"])
        self.assertIn("No PS5 address is set", str(ctx.exception))

    def test_upload_chunk_count_must_match_length(self):
        sock = FakeSocket(self._reply(b"HTTP/1.1 200 OK"))
        with self.assertRaises(pkg.PkgError) as ctx:
            self._upload(sock, [b"x", b"y"], 1)
        self.assertIn("cut short (2 of 1 bytes)", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
