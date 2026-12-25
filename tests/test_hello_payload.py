import hashlib
import io
import os
import tempfile
import unittest
import zipfile
from unittest import mock

from ps5link import hello

CFG = {"host": "192.0.2.10", "elf_port": 9021}


def fake_zip(member, content):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, content)
    return buf.getvalue()


class HelloPayloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(hello.settings, "DATA_DIR", self.tmp.name)
        p.start()
        self.addCleanup(p.stop)
        self.sent = []
        p = mock.patch.object(hello.payloads, "send", side_effect=lambda cfg, data: self.sent.append(data))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(hello.console, "port_open", return_value=True)
        self.port_open = p.start()
        self.addCleanup(p.stop)

    def patch_sample(self, content=b"ELF test hello"):
        data = content
        zipped = fake_zip("samples/hello_world/hello_world.elf", data)
        for key, value in (
            ("HELLO_SHA256", hashlib.sha256(data).hexdigest()),
            ("HELLO_SIZE", len(data)),
            ("HELLO_ZIP_SHA256", hashlib.sha256(zipped).hexdigest()),
        ):
            p = mock.patch.object(hello, key, value)
            p.start()
            self.addCleanup(p.stop)
        return data, zipped

    def test_no_host_is_refused(self):
        with self.assertRaises(hello.HelloError) as ctx:
            hello.run_hello({"host": "", "elf_port": 9021})
        self.assertIn("No PS5 address is set", str(ctx.exception))
        self.assertEqual(self.sent, [])

    def test_elf_loader_off_is_refused_before_download(self):
        self.port_open.return_value = False
        fetch = mock.patch.object(hello, "fetch_hello_zip", side_effect=AssertionError("must not download"))
        fetch.start()
        self.addCleanup(fetch.stop)
        with self.assertRaises(hello.HelloError) as ctx:
            hello.run_hello(CFG)
        self.assertIn("ELF loader did not answer on port 9021", str(ctx.exception))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.port_open.call_args[0], ("192.0.2.10", 9021))

    def test_downloads_once_checks_hashes_and_keeps_the_file(self):
        data, zipped = self.patch_sample()
        fetch = mock.patch.object(hello, "fetch_hello_zip", return_value=zipped)
        fake_fetch = fetch.start()
        self.addCleanup(fetch.stop)
        res = hello.run_hello(CFG)
        self.assertTrue(res["ok"])
        self.assertTrue(res["downloaded"])
        self.assertEqual(res["size"], len(data))
        self.assertIn("hello_world.elf", res["message"])
        self.assertEqual(self.sent, [data])
        kept = hello.hello_path()
        self.assertTrue(kept.replace("\\", "/").endswith("/tools/hello_world.elf"))
        with open(kept, "rb") as f:
            self.assertEqual(f.read(), data)
        # Second run uses the kept copy and does not download again.
        res2 = hello.run_hello(CFG)
        self.assertFalse(res2["downloaded"])
        self.assertEqual(fake_fetch.call_count, 1)
        self.assertEqual(self.sent, [data, data])

    def test_bad_archive_hash_is_refused_and_nothing_is_sent(self):
        self.patch_sample()
        fetch = mock.patch.object(hello, "fetch_hello_zip", return_value=b"not the release")
        fetch.start()
        self.addCleanup(fetch.stop)
        with self.assertRaises(hello.HelloError) as ctx:
            hello.run_hello(CFG)
        self.assertIn("archive from GitHub does not match", str(ctx.exception))
        self.assertEqual(self.sent, [])
        self.assertFalse(os.path.exists(hello.hello_path()))

    def test_bad_elf_hash_in_archive_is_refused(self):
        data, _old = self.patch_sample()
        wrong = fake_zip("samples/hello_world/hello_world.elf", b"different bytes")
        p = mock.patch.object(hello, "HELLO_ZIP_SHA256", hashlib.sha256(wrong).hexdigest())
        p.start()
        self.addCleanup(p.stop)
        fetch = mock.patch.object(hello, "fetch_hello_zip", return_value=wrong)
        fetch.start()
        self.addCleanup(fetch.stop)
        with self.assertRaises(hello.HelloError) as ctx:
            hello.run_hello(CFG)
        self.assertIn("does not match the expected SHA-256", str(ctx.exception))
        self.assertEqual(self.sent, [])
        self.assertFalse(os.path.exists(hello.hello_path()))

    def test_download_error_gives_a_clear_message(self):
        p = mock.patch.object(hello.urllib.request, "urlopen", side_effect=hello.urllib.error.URLError("offline"))
        p.start()
        self.addCleanup(p.stop)
        with self.assertRaises(hello.HelloError) as ctx:
            hello.run_hello(CFG)
        self.assertIn("Cannot download hello_world.elf", str(ctx.exception))
        self.assertIn("offline", str(ctx.exception))
        self.assertEqual(self.sent, [])

    def test_bad_kept_copy_is_downloaded_again(self):
        data, zipped = self.patch_sample()
        path = hello.hello_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"corrupt")
        fetch = mock.patch.object(hello, "fetch_hello_zip", return_value=zipped)
        fetch.start()
        self.addCleanup(fetch.stop)
        res = hello.run_hello(CFG)
        self.assertTrue(res["downloaded"])
        self.assertEqual(self.sent, [data])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)


if __name__ == "__main__":
    unittest.main()
