import unittest
from unittest import mock

from ps5link import shell

CFG = {"host": "192.0.2.10", "sh_port": 2323}


def row(pid, cmd, **extra):
    item = {
        "pid": pid, "cmd": cmd, "state": "S", "app_id": "0", "title_id": "",
        "mem_mb": 1.0, "size_mb": 1.0,
    }
    item.update(extra)
    return item


CORE_CMDS = [
    "kstuff.elf", "kstuff-lite.elf", "kstuff-ng.elf",
    "shadowmountplus.elf", "ShadowMountPlus.elf",
    "nanodns.elf", "nanoDNS.elf",
    "pldmgr.elf", "pldmgrx.elf", "payload-manager.elf",
    "nexhen.elf", "etaHEN.elf", "onionhen.elf", "elf-arsenal.elf",
    "/data/nexHEN/payloads/kstuff.elf",
    "/data/ps5-aio-studio-backup/pldmgr.elf",
]

SYSTEM_CMDS = [
    "AgcCompositor.elf", "orbis_audiod.elf", "mini-syscore.elf",
    "webrtc_daemon.self", "fs_cleaner.elf", "eboot.bin",
    "/system/sce_sys/something.elf", "/system_data/priv/x.self",
    "/app0/eboot.bin", "idle", "kernel", "12345", "unknown_process",
]

USER_CMDS = [
    ("ps5-exporter.elf", "payload"),
    ("garlic-savemgr.elf", "payload"),
    ("/data/nexHEN/payloads/ps5-exporter.elf", "payload"),
    ("/mnt/usb0/ps5-aio-studio/payloads/ps5-exporter.elf", "payload"),
    ("/mnt/ext0/payloads/app-dumper.elf", "payload"),
    ("ftpsrv.elf", "service"),
    ("shsrv.elf", "service"),
    ("elfldr.elf", "service"),
    ("/data/nexHEN/payloads/klogsrv.elf", "service"),
]


class ClassifyTests(unittest.TestCase):
    def test_core_payloads_are_protected(self):
        for cmd in CORE_CMDS:
            with self.subTest(cmd=cmd):
                self.assertEqual(shell.classify_process(row(1, cmd)), "core")
                item = shell.annotate_processes([row(1, cmd)])[0]
                self.assertFalse(item["stoppable"])
                self.assertTrue(item["guardReason"])

    def test_system_elf_and_self_processes_are_protected(self):
        for cmd in SYSTEM_CMDS:
            with self.subTest(cmd=cmd):
                self.assertEqual(shell.classify_process(row(1, cmd)), "system")
                item = shell.annotate_processes([row(1, cmd)])[0]
                self.assertFalse(item["stoppable"])

    def test_user_payloads_and_services(self):
        for cmd, guard in USER_CMDS:
            with self.subTest(cmd=cmd):
                self.assertEqual(shell.classify_process(row(1, cmd)), guard)
                item = shell.annotate_processes([row(1, cmd)])[0]
                self.assertTrue(item["stoppable"])
                self.assertEqual(item["guard"], guard)

    def test_annotate_keeps_row_fields_and_does_not_change_input(self):
        source = row(7, "ps5-exporter.elf", mem_mb=2.5, title_id="PPSA00001")
        item = shell.annotate_processes([source])[0]
        self.assertEqual(item["pid"], 7)
        self.assertEqual(item["mem_mb"], 2.5)
        self.assertEqual(item["title_id"], "PPSA00001")
        self.assertEqual(item["guard"], "payload")
        self.assertNotIn("guard", source)

    def test_annotate_handles_empty_rows(self):
        self.assertEqual(shell.annotate_processes([]), [])
        self.assertEqual(shell.classify_process({}), "system")
        self.assertEqual(shell.classify_process(None), "system")


class StopProcessTests(unittest.TestCase):
    def test_protected_processes_never_get_a_kill(self):
        for cmd in CORE_CMDS[:10] + SYSTEM_CMDS[:8]:
            with self.subTest(cmd=cmd):
                rows = [row(20, cmd)]
                with mock.patch.object(shell, "list_processes", return_value=rows), \
                        mock.patch.object(shell, "kill_process") as kill:
                    with self.assertRaises(shell.ShellError) as ctx:
                        shell.stop_process(CFG, 20)
                    self.assertIn("protected", str(ctx.exception).lower())
                    kill.assert_not_called()

    def test_payload_can_be_stopped_without_confirm(self):
        rows = [row(40, "ps5-exporter.elf")]
        with mock.patch.object(shell, "list_processes", return_value=rows), \
                mock.patch.object(shell, "kill_process", return_value=True) as kill:
            self.assertTrue(shell.stop_process(CFG, 40))
            kill.assert_called_once_with(CFG, 40, 9)

    def test_service_needs_an_explicit_confirm(self):
        rows = [row(41, "ftpsrv.elf"), row(42, "shsrv.elf")]
        with mock.patch.object(shell, "list_processes", return_value=rows), \
                mock.patch.object(shell, "kill_process", return_value=True) as kill:
            for pid in (41, 42):
                with self.subTest(pid=pid):
                    with self.assertRaises(shell.ShellError) as ctx:
                        shell.stop_process(CFG, pid)
                    self.assertIn("confirm", str(ctx.exception).lower())
                    self.assertIn("nexhen service", str(ctx.exception).lower())
            for bad in ("yes", "true", 1, [1]):
                with self.subTest(confirm=bad):
                    with self.assertRaises(shell.ShellError):
                        shell.stop_process(CFG, 41, confirm_service=bad)
            kill.assert_not_called()
            self.assertTrue(shell.stop_process(CFG, 41, confirm_service=True))
            kill.assert_called_once_with(CFG, 41, 9)

    def test_kill_refuses_anything_but_kill_signal(self):
        with mock.patch.object(shell, "run") as run:
            for sig in (0, 15, 19, 99, -9, True, False, "9", "KILL", 9.0, None):
                with self.subTest(sig=sig):
                    with self.assertRaises(shell.ShellError):
                        shell.kill_process(CFG, 40, sig)
            run.assert_not_called()

    def test_kill_sends_kill_by_name(self):
        # shsrv v0.20 hangs on `kill -s 9 <pid>`; the signal name works.
        with mock.patch.object(shell, "run", return_value="") as run:
            self.assertTrue(shell.kill_process(CFG, 40))
            run.assert_called_once_with(CFG, "kill -s KILL 40")

    def test_unknown_or_bad_pid_is_refused(self):
        rows = [row(40, "ps5-exporter.elf")]
        with mock.patch.object(shell, "list_processes", return_value=rows), \
                mock.patch.object(shell, "kill_process") as kill:
            for pid in (999, "abc", 0, -1):
                with self.subTest(pid=pid):
                    with self.assertRaises(shell.ShellError):
                        shell.stop_process(CFG, pid)
            kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
