import io
import json
import os
import struct
import tarfile
import tempfile
import unittest
from unittest import mock

from ps5link import elnino, settings


def dns_query(name, qtype=1):
    qname = b"".join(bytes([len(part)]) + part.encode("ascii") for part in name.split(".")) + b"\x00"
    return struct.pack(">HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", qtype, 1)


def make_tar(files):
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode="w:gz") as tar:
        for name, data in files.items():
            payload = data.encode("utf-8") if isinstance(data, str) else data
            info = tarfile.TarInfo("elnino-main/" + name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return bio.getvalue()


GOOD_FILES = {
    "index.html": "<html>ElNino</html>",
    "elfldr.elf": b"\x7fELF elf",
    "src/main.js": "console.log('main');",
    "src/firmware/supported.js": "const SUPPORTED_FIRMWARES = ['14.00', '14.42'];\n",
    "certs/localhost.pem": "-----BEGIN CERTIFICATE-----\n",
    "payloads/pldmgr_v0.6.6.elf": b"\x7fELF payload",
}


class ElninoBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for key, value in (
            ("DATA_DIR", self.tmp.name),
            ("BACKUP_DIR", os.path.join(self.tmp.name, "backups")),
            ("LIB_DIR", os.path.join(self.tmp.name, "payloads")),
            ("TMP_DIR", os.path.join(self.tmp.name, "tmp")),
        ):
            p = mock.patch.object(settings, key, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(settings, "ensure_dirs", lambda: None)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(elnino.autoloader, "lan_ip", lambda: "192.0.2.5")
        p.start()
        self.addCleanup(p.stop)


class InfoAndDownloadTests(ElninoBase):
    def test_info_before_download(self):
        info = elnino.info()
        self.assertFalse(info["downloaded"])
        self.assertIn("14.42", info["supported"])
        self.assertEqual(info["publicDns"], "45.56.67.85")
        self.assertEqual(info["page"], "https://breadjs.github.io/elnino/")

    def test_download_saves_the_tools_and_reads_the_firmware_list(self):
        archive = make_tar(GOOD_FILES)
        with mock.patch.object(elnino, "_fetch_archive", lambda: archive):
            res = elnino.download()
        self.assertTrue(elnino.info()["downloaded"])
        self.assertEqual(res["supported"], ["14.00", "14.42"])
        self.assertEqual(res["size"], sum(len(v if isinstance(v, bytes) else v.encode()) for v in GOOD_FILES.values()))
        for name in elnino.REQUIRED_FILES:
            self.assertTrue(os.path.isfile(os.path.join(elnino.elnino_dir(), name.replace("/", os.sep))))
        self.assertTrue(os.path.isfile(os.path.join(elnino.elnino_dir(), "elfldr.elf")))
        info = elnino.info()
        self.assertTrue(info["downloaded"])
        self.assertTrue(info["elfldr"])
        self.assertEqual(info["sha256"], res["sha256"])

    def test_download_skips_unsafe_names(self):
        files = dict(GOOD_FILES)
        files["../../evil.txt"] = "bad"
        with mock.patch.object(elnino, "_fetch_archive", lambda: make_tar(files)):
            elnino.download()
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp.name), "evil.txt")))

    def test_download_refuses_an_archive_without_elfldr(self):
        files = dict(GOOD_FILES)
        files.pop("elfldr.elf")
        with mock.patch.object(elnino, "_fetch_archive", lambda: make_tar(files)):
            with self.assertRaises(elnino.ElninoError) as ctx:
                elnino.download()
        self.assertIn("elfldr.elf", str(ctx.exception))
        self.assertFalse(os.path.isdir(elnino.elnino_dir()))

    def test_parse_supported(self):
        self.assertEqual(elnino._parse_supported(GOOD_FILES["src/firmware/supported.js"]), ["14.00", "14.42"])
        self.assertEqual(elnino._parse_supported("nothing"), [])

    def test_download_refused_while_host_runs(self):
        with mock.patch.object(elnino, "host_status", lambda: {"running": True}):
            with self.assertRaises(elnino.ElninoError) as ctx:
                elnino.download()
        self.assertIn("Stop the ElNino host", str(ctx.exception))


class ResolvePathTests(ElninoBase):
    def setUp(self):
        super().setUp()
        with mock.patch.object(elnino, "_fetch_archive", lambda: make_tar(GOOD_FILES)):
            elnino.download()
        self.root = elnino.elnino_dir()

    def test_user_guide_paths_map_to_the_elnino_page(self):
        index = os.path.realpath(os.path.join(self.root, "index.html"))
        for path in (
            "/document/en/ps5",
            "/document/en/ps5/",
            "/document/de/ps5/",
            "/document/en/ps5/index.html",
            "/",
        ):
            self.assertEqual(elnino.resolve_path(self.root, path), index, path)

    def test_files_and_no_escape(self):
        elf = os.path.realpath(os.path.join(self.root, "elfldr.elf"))
        self.assertEqual(elnino.resolve_path(self.root, "/document/en/ps5/elfldr.elf"), elf)
        self.assertEqual(elnino.resolve_path(self.root, "/elfldr.elf"), elf)
        self.assertIsNone(elnino.resolve_path(self.root, "/missing.js"))
        self.assertIsNone(elnino.resolve_path(self.root, "/../../secret.txt"))


class DnsTests(ElninoBase):
    def test_user_guide_domain_answers_with_this_pc(self):
        reply = elnino.dns_handle(dns_query("manuals.playstation.net"), "192.0.2.5")
        qid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", reply[:12])
        self.assertEqual(qid, 0x1234)
        self.assertEqual(flags, 0x8580)
        self.assertEqual((qd, an), (1, 1))
        self.assertEqual(reply[-4:], bytes([192, 0, 2, 5]))

    def test_other_sony_domains_get_nxdomain(self):
        for name in ("playstation.com", "sonyentertainmentnetwork.com", "scea.com"):
            reply = elnino.dns_handle(dns_query(name), "192.0.2.5")
            _qid, flags, qd, an, _ns, _ar = struct.unpack(">HHHHHH", reply[:12])
            self.assertEqual(flags, 0x8183, name)
            self.assertEqual((qd, an), (1, 0))

    def test_other_domains_are_forwarded(self):
        query = dns_query("example.com")
        self.assertEqual(elnino.dns_handle(query, "192.0.2.5", lambda m: b"reply"), b"reply")
        reply = elnino.dns_handle(query, "192.0.2.5", lambda m: None)
        _qid, flags, _qd, _an, _ns, _ar = struct.unpack(">HHHHHH", reply[:12])
        self.assertEqual(flags, 0x8183)

    def test_bad_query_is_ignored(self):
        self.assertIsNone(elnino.dns_handle(b"x", "192.0.2.5"))
        answer = dns_query("manuals.playstation.net")
        answer = answer[:2] + struct.pack(">H", 0x8100) + answer[4:]
        self.assertIsNone(elnino.dns_handle(answer, "192.0.2.5"))


class HostTests(ElninoBase):
    def test_host_needs_the_tools_and_status_reports_the_pc_address(self):
        with self.assertRaises(elnino.ElninoError) as ctx:
            elnino.host_start()
        self.assertIn("Download the ElNino tools", str(ctx.exception))
        status = elnino.host_stop()
        self.assertFalse(status["running"])
        self.assertFalse(status["downloaded"])
        self.assertEqual(status["lan_ip"], "192.0.2.5")
        self.assertEqual(status["publicDns"], "45.56.67.85")

    def test_download_then_status_is_downloaded(self):
        with mock.patch.object(elnino, "_fetch_archive", lambda: make_tar(GOOD_FILES)):
            elnino.download()
        status = elnino.host_status()
        self.assertTrue(status["downloaded"])
        self.assertFalse(status["running"])


if __name__ == "__main__":
    unittest.main()
