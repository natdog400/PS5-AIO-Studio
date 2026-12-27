import os
import posixpath
import tempfile
import unittest
from unittest import mock

from ps5link import autoloader, ftpclient, settings

CFG = {"host": "192.0.2.10", "ftp_port": 2121, "ftp_user": "u", "ftp_pass": "p"}


class FakeFTP:
    def __init__(self):
        self.dirs = {"/"}
        self.files = {}

    def add_file(self, path, data):
        path = posixpath.normpath(path)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.makedirs(posixpath.dirname(path))
        self.files[path] = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def listdir(self, path):
        path = posixpath.normpath(path)
        if path not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such folder: %s" % path)
        out = []
        for folder in sorted(self.dirs):
            if folder != "/" and posixpath.dirname(folder) == path:
                out.append({"name": posixpath.basename(folder), "dir": True, "size": 0, "path": folder})
        for name, data in sorted(self.files.items()):
            if posixpath.dirname(name) == path:
                out.append({"name": posixpath.basename(name), "dir": False, "size": len(data), "path": name})
        return out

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
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder for %s" % remote)
        with open(local, "rb") as handle:
            self.files[remote] = handle.read()

    def download(self, remote, local):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as handle:
            handle.write(self.files[remote])

    def write_text(self, remote, text, ensure_parent=False):
        remote = posixpath.normpath(remote)
        if ensure_parent:
            self.makedirs(posixpath.dirname(remote))
        if posixpath.dirname(remote) not in self.dirs:
            raise ftpclient.FTPError("PS5 FTP error: 550 no folder for %s" % remote)
        self.files[remote] = str(text).encode("utf-8")

    def read_text(self, remote, missing_ok=False, limit=512 * 1024):
        remote = posixpath.normpath(remote)
        if remote not in self.files:
            if missing_ok:
                return None
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % remote)
        return self.files[remote][:limit].decode("utf-8", "replace")

    def remote_size(self, remote):
        remote = posixpath.normpath(remote)
        return len(self.files[remote]) if remote in self.files else None

    def delete(self, path, is_dir=False):
        path = posixpath.normpath(path)
        if is_dir:
            self.dirs.discard(path)
            return
        if path not in self.files:
            raise ftpclient.FTPError("PS5 FTP error: 550 no such file: %s" % path)
        self.files.pop(path)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.lib = os.path.join(self.temp.name, "payloads")
        self.tmp = os.path.join(self.temp.name, "tmp")
        os.makedirs(self.lib)
        os.makedirs(self.tmp)
        for key, value in (("LIB_DIR", self.lib), ("TMP_DIR", self.tmp), ("DATA_DIR", self.temp.name),
                           ("BACKUP_DIR", os.path.join(self.temp.name, "backups"))):
            patch = mock.patch.object(settings, key, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(settings, "ensure_dirs", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.ftp = FakeFTP()
        patch = mock.patch.object(autoloader.ftpclient, "PS5FTP", lambda cfg: self.ftp)
        patch.start()
        self.addCleanup(patch.stop)

    def test_plan_picks_roles_in_order_with_waits_and_ps5_first(self):
        for name in ("nexHEN.elf", "shsrv.elf", "ftpsrv.elf", "pldmgr_v0.6.6.elf", "kstuff.elf", "other.elf"):
            self.ftp.add_file("/data/nexHEN/payloads/" + name, b"ps5-" + name.encode())
        for name in ("nexHEN.elf", "websrv.elf", "klogsrv.elf", "ftpsrv.elf"):
            with open(os.path.join(self.lib, name), "wb") as handle:
                handle.write(b"lib-" + name.encode())
        plan = autoloader.package_plan(CFG, enabled=True)
        names = [e["name"] for e in plan["entries"]]
        self.assertEqual(names, ["nexHEN.elf", "pldmgr_v0.6.6.elf", "ftpsrv.elf", "shsrv.elf", "klogsrv.elf", "websrv.elf"])
        waits = {e["name"]: e["wait"] for e in plan["entries"]}
        self.assertEqual(waits["nexHEN.elf"], 5000)
        self.assertEqual(waits["pldmgr_v0.6.6.elf"], 1500)
        self.assertEqual(waits["websrv.elf"], 0)
        where = {e["name"]: e["where"] for e in plan["entries"]}
        self.assertEqual(where["nexHEN.elf"], "ps5")
        self.assertEqual(where["ftpsrv.elf"], "ps5")
        self.assertEqual(where["websrv.elf"], "library")
        self.assertEqual(where["klogsrv.elf"], "library")
        self.assertNotIn("kstuff.elf", names)
        self.assertNotIn("other.elf", names)
        self.assertTrue(plan["found"])

    def test_plan_without_payloads_is_empty(self):
        plan = autoloader.package_plan(CFG, enabled=False)
        self.assertEqual(plan["entries"], [])
        self.assertFalse(plan["found"])
        self.assertFalse(plan["enabled"])
        self.assertIn("No nexHEN", plan["message"])

    def test_save_package_writes_autoload_txt_and_copies_payloads(self):
        with open(os.path.join(self.lib, "nexHEN.elf"), "wb") as handle:
            handle.write(b"nexhen-bytes")
        with open(os.path.join(self.lib, "ftpsrv.elf"), "wb") as handle:
            handle.write(b"ftpsrv-bytes")
        res = autoloader.save_package(CFG, True)
        self.assertTrue(res["enabled"])
        self.assertEqual(res["path"], "/data/ps5_autoloader/autoload.txt")
        text = self.ftp.files["/data/ps5_autoloader/autoload.txt"].decode("utf-8")
        lines = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, ["nexHEN.elf", "!5000", "ftpsrv.elf", "!1000"])
        self.assertEqual(self.ftp.files["/data/ps5_autoloader/nexHEN.elf"], b"nexhen-bytes")
        self.assertEqual(self.ftp.files["/data/ps5_autoloader/ftpsrv.elf"], b"ftpsrv-bytes")
        self.assertIn("Autoload package saved: nexHEN.elf, ftpsrv.elf.", res["message"])

    def test_save_package_off_removes_autoload_txt_but_keeps_payloads(self):
        self.ftp.add_file("/data/ps5_autoloader/autoload.txt", "nexHEN.elf\n")
        self.ftp.add_file("/data/ps5_autoloader/nexHEN.elf", b"payload")
        res = autoloader.save_package(CFG, False)
        self.assertFalse(res["enabled"])
        self.assertTrue(res["removed"])
        self.assertNotIn("/data/ps5_autoloader/autoload.txt", self.ftp.files)
        self.assertEqual(self.ftp.files["/data/ps5_autoloader/nexHEN.elf"], b"payload")
        self.assertIn("Payload Manager", res["message"])
        again = autoloader.save_package(CFG, False)
        self.assertFalse(again["removed"])
        self.assertIn("There was no autoload.txt", again["message"])

    def test_save_package_needs_payloads_and_a_bool(self):
        with self.assertRaises(autoloader.AutoloaderError) as ctx:
            autoloader.save_package(CFG, True)
        self.assertIn("No nexHEN", str(ctx.exception))
        with self.assertRaises(autoloader.AutoloaderError) as ctx2:
            autoloader.save_package(CFG, "yes")
        self.assertIn("on or off", str(ctx2.exception))
        self.assertNotIn("/data/ps5_autoloader/autoload.txt", self.ftp.files)

    def test_payload_manager_alone_and_alternate_names(self):
        entries = autoloader.package_entries({"ps5_payloads": [], "library": ["Payload_Manager.elf", "ftpsrv-ps5.elf", "websrv_ps5.elf", "elfldr.elf"]})
        self.assertEqual([e["name"] for e in entries], ["Payload_Manager.elf", "ftpsrv-ps5.elf", "websrv_ps5.elf"])
        self.assertEqual(entries[0]["wait"], 1500)
        self.assertEqual(entries[2]["wait"], 0)


if __name__ == "__main__":
    unittest.main()
