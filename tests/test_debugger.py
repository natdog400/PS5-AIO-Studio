import socket
import struct
import threading
import time
import unittest

from ps5link import debugger


class FakeDebugger:
    """Small fake ps5debug-NG server on 127.0.0.1 that speaks the wire format."""

    def __init__(self, fw=1442, processes=None, maps=None, read_data=b"",
                 fail_cmd=None, fail_write=False, silent=False, bad_len=False):
        self.fw = fw
        self.processes = processes if processes is not None else [("eboot.bin", 34), ("SceShellUI", 1)]
        self.maps = maps or []
        self.read_data = read_data
        self.fail_cmd = fail_cmd
        self.fail_write = fail_write
        self.silent = silent
        self.bad_len = bad_len
        self.calls = []
        self.writes = []
        self.reads = []
        self.bad_magic = []
        self._conns = []
        self._stop = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    @property
    def cfg(self):
        return {"host": "127.0.0.1", "debug_port": self.port}

    def close(self):
        self._stop = True
        try:
            self.sock.close()
        except OSError:
            pass
        for conn in list(self._conns):
            try:
                conn.close()
            except OSError:
                pass
        self.thread.join(timeout=1)

    def _accept(self):
        while not self._stop:
            try:
                conn, _addr = self.sock.accept()
            except OSError:
                break
            self._conns.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    @staticmethod
    def _recv(conn, size):
        chunks = []
        got = 0
        while got < size:
            try:
                part = conn.recv(min(size - got, 0x10000))
            except OSError:
                return None
            if not part:
                return None
            chunks.append(part)
            got += len(part)
        return b"".join(chunks)

    def _serve(self, conn):
        try:
            while not self._stop:
                header = self._recv(conn, 12)
                if not header:
                    break
                magic, cmd, datalen = struct.unpack("<III", header)
                if magic != debugger.MAGIC:
                    self.bad_magic.append(magic)
                    break
                body = self._recv(conn, datalen) if datalen else b""
                if body is None:
                    break
                self.calls.append((cmd, body))
                if self.silent:
                    time.sleep(1.5)
                    break
                if not self._handle(conn, cmd, body):
                    break
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    @staticmethod
    def _status(conn, status=debugger.STATUS_SUCCESS):
        conn.sendall(struct.pack("<I", status))

    def _handle(self, conn, cmd, body):
        if self.fail_cmd is not None and cmd == self.fail_cmd and cmd != debugger.CMD_PROC_WRITE:
            self._status(conn, debugger.STATUS_ERROR)
            return True
        if cmd == debugger.CMD_VERSION:
            if self.bad_len:
                conn.sendall(struct.pack("<I", 0xFFFFFFFF))
            else:
                data = b"1.3"
                conn.sendall(struct.pack("<I", len(data)) + data)
        elif cmd == debugger.CMD_FW_VERSION:
            conn.sendall(struct.pack("<H", self.fw))
        elif cmd == debugger.CMD_BRANDING:
            payload = b"ps5debug-NG by Pharaoh2k v1.3.4 [abc]\x001.1"
            conn.sendall(struct.pack("<I", len(payload)) + payload)
        elif cmd == debugger.CMD_PROC_NOP:
            self._status(conn)
        elif cmd == debugger.CMD_PROC_LIST:
            entries = b"".join(
                struct.pack("<32si", name.encode("utf-8"), pid) for name, pid in self.processes
            )
            conn.sendall(struct.pack("<I", debugger.STATUS_SUCCESS) + struct.pack("<I", len(self.processes)) + entries)
        elif cmd == debugger.CMD_PROC_MAPS:
            entries = b"".join(
                struct.pack("<32sQQQH", m["name"].encode("utf-8"), m["start"], m["end"], m["offset"], m["prot"])
                for m in self.maps
            )
            conn.sendall(struct.pack("<I", debugger.STATUS_SUCCESS) + struct.pack("<I", len(self.maps)) + entries)
        elif cmd == debugger.CMD_PROC_INFO:
            pid = struct.unpack("<I", body)[0]
            info = struct.pack(
                "<I40s64s16s64s", pid,
                b"eboot.bin\x00", b"/app0/eboot.bin\x00", b"PPSA01234\x00",
                b"UP0000-PPSA01234_00-0000000000000001\x00",
            )
            conn.sendall(struct.pack("<I", debugger.STATUS_SUCCESS) + info)
        elif cmd == debugger.CMD_PROC_READ:
            pid, address, length = struct.unpack("<IQI", body)
            self.reads.append((pid, address, length))
            data = self.read_data[:length]
            conn.sendall(struct.pack("<I", debugger.STATUS_SUCCESS))
            mid = max(1, len(data) // 2)
            conn.sendall(data[:mid])
            conn.sendall(data[mid:])
        elif cmd == debugger.CMD_PROC_WRITE:
            pid, address, length = struct.unpack("<IQI", body)
            self._status(conn)
            data = self._recv(conn, length)
            if data is None:
                return False
            self.writes.append((pid, address, data))
            self._status(conn, debugger.STATUS_ERROR if self.fail_write else debugger.STATUS_SUCCESS)
        else:
            return False
        return True


class DebuggerTestBase(unittest.TestCase):
    def start(self, **kwargs):
        server = FakeDebugger(**kwargs)
        self.addCleanup(server.close)
        return server


class CommandTests(DebuggerTestBase):
    def test_command_nop_returns_success_and_empty_payload(self):
        server = self.start()
        status, payload = debugger.command(server.cfg, debugger.CMD_PROC_NOP)
        self.assertEqual(status, debugger.STATUS_SUCCESS)
        self.assertEqual(payload, b"")
        self.assertEqual(server.calls, [(debugger.CMD_PROC_NOP, b"")])
        self.assertEqual(server.bad_magic, [])

    def test_command_error_status_is_returned_raw(self):
        server = self.start(fail_cmd=debugger.CMD_PROC_NOP)
        status, payload = debugger.command(server.cfg, debugger.CMD_PROC_NOP)
        self.assertEqual(status, debugger.STATUS_ERROR)
        self.assertEqual(payload, b"")
        self.assertEqual(debugger.status_name(status), "error")

    def test_command_reads_reply_bytes_with_reply_len(self):
        server = self.start()
        status, payload = debugger.command(server.cfg, debugger.CMD_PROC_LIST, reply_len=4)
        self.assertEqual(status, debugger.STATUS_SUCCESS)
        self.assertEqual(struct.unpack("<I", payload)[0], 2)

    def test_command_sends_request_body(self):
        server = self.start()
        server.maps = [{"name": "a", "start": 1, "end": 2, "offset": 0, "prot": 3}]
        status, payload = debugger.command(server.cfg, debugger.CMD_PROC_MAPS, struct.pack("<I", 34), reply_len=4)
        self.assertEqual(status, debugger.STATUS_SUCCESS)
        self.assertEqual(struct.unpack("<I", payload)[0], 1)
        self.assertEqual(server.calls[-1], (debugger.CMD_PROC_MAPS, struct.pack("<I", 34)))

    def test_status_names(self):
        self.assertEqual(debugger.status_name(debugger.STATUS_SUCCESS), "success")
        self.assertEqual(debugger.status_name(debugger.STATUS_DATA_NULL), "data null")
        self.assertEqual(debugger.status_name(debugger.STATUS_ALREADY_DEBUG), "already debugged")
        self.assertEqual(debugger.status_name(debugger.STATUS_INVALID_INDEX), "invalid index")
        self.assertEqual(debugger.status_name(0x12345678), "0x12345678")


class InfoTests(DebuggerTestBase):
    def test_info_reads_version_firmware_and_branding(self):
        server = self.start(fw=1442)
        res = debugger.info(server.cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(res["protocol"], "1.3")
        self.assertEqual(res["firmware"], 1442)
        self.assertEqual(res["firmware_text"], "14.42")
        self.assertEqual(res["branding"], "ps5debug-NG by Pharaoh2k v1.3.4 [abc]")
        self.assertEqual(res["capability"], "1.1")
        self.assertEqual(res["port"], server.port)
        self.assertEqual(
            [cmd for cmd, _body in server.calls],
            [debugger.CMD_VERSION, debugger.CMD_FW_VERSION, debugger.CMD_BRANDING, debugger.CMD_PROC_NOP],
        )

    def test_info_formats_older_firmware(self):
        server = self.start(fw=505)
        res = debugger.info(server.cfg)
        self.assertEqual(res["firmware_text"], "5.05")
        self.assertEqual(res["firmware"], 505)

    def test_info_bad_length_is_refused(self):
        server = self.start(bad_len=True)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.info(server.cfg)
        self.assertIn("bad version length", str(ctx.exception))


class ProcessTests(DebuggerTestBase):
    def test_processes(self):
        server = self.start(processes=[("eboot.bin", 34), ("SceShellUI", 1), ("kstuff.elf", 95)])
        res = debugger.processes(server.cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["processes"]), 3)
        self.assertEqual(res["processes"][0], {"pid": 34, "name": "eboot.bin", "titleId": ""})
        self.assertEqual(res["processes"][1]["name"], "SceShellUI")
        self.assertEqual(res["processes"][2]["pid"], 95)

    def test_processes_empty_list(self):
        server = self.start(processes=[])
        res = debugger.processes(server.cfg)
        self.assertEqual(res["processes"], [])

    def test_processes_error_status(self):
        server = self.start(fail_cmd=debugger.CMD_PROC_LIST)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.processes(server.cfg)
        self.assertIn("refused the process list", str(ctx.exception))
        self.assertIn("error", str(ctx.exception))

    def test_process_info(self):
        server = self.start()
        res = debugger.process_info(server.cfg, 34)
        self.assertEqual(res["pid"], 34)
        self.assertEqual(res["name"], "eboot.bin")
        self.assertEqual(res["path"], "/app0/eboot.bin")
        self.assertEqual(res["titleId"], "PPSA01234")
        self.assertEqual(res["contentId"], "UP0000-PPSA01234_00-0000000000000001")
        self.assertEqual(server.calls[-1], (debugger.CMD_PROC_INFO, struct.pack("<I", 34)))

    def test_bad_pid_is_refused_before_connect(self):
        cfg = {"host": "192.0.2.1"}  # TEST-NET address, never contacted
        for bad in (0, -1, "x", None):
            with self.assertRaises(debugger.DebuggerError):
                debugger.maps(cfg, bad)
            with self.assertRaises(debugger.DebuggerError):
                debugger.process_info(cfg, bad)


class MapTests(DebuggerTestBase):
    MAPS = [
        {"name": "", "start": 0x1000, "end": 0x2000, "offset": 0, "prot": 3},
        {"name": "eboot.bin", "start": 0x900000, "end": 0x950000, "offset": 0, "prot": 5},
        {"name": "eboot.bin", "start": 0x800000, "end": 0x800100, "offset": 0x1000, "prot": 3},
        {"name": "libSceLibcInternal.sprx", "start": 0x700000, "end": 0x710000, "offset": 0, "prot": 5},
    ]

    def test_maps_decode(self):
        server = self.start(maps=self.MAPS)
        res = debugger.maps(server.cfg, 34)
        self.assertTrue(res["ok"])
        self.assertEqual(res["pid"], 34)
        self.assertEqual(len(res["maps"]), 4)
        self.assertEqual(res["maps"][1], {
            "name": "eboot.bin", "start": 0x900000, "end": 0x950000, "offset": 0, "prot": 5,
        })
        self.assertEqual(res["maps"][0]["name"], "")
        self.assertEqual(server.calls[-1], (debugger.CMD_PROC_MAPS, struct.pack("<I", 34)))

    def test_maps_error_status(self):
        server = self.start(fail_cmd=debugger.CMD_PROC_MAPS)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.maps(server.cfg, 34)
        self.assertIn("refused the process maps", str(ctx.exception))

    def test_module_base(self):
        self.assertEqual(debugger.module_base(self.MAPS, "eboot.bin"), 0x900000)
        self.assertEqual(debugger.module_base(self.MAPS, "EBOOT.BIN"), 0x900000)
        self.assertEqual(debugger.module_base(self.MAPS, "/app0/eboot.bin"), 0x900000)
        self.assertEqual(debugger.module_base({"maps": self.MAPS}, "eboot.bin"), 0x900000)
        self.assertEqual(debugger.module_base(self.MAPS, "libSceLibcInternal.sprx"), 0x700000)
        self.assertEqual(debugger.module_base(self.MAPS, "SceShellUI"), 0)
        self.assertEqual(debugger.module_base(self.MAPS, ""), 0)
        self.assertEqual(debugger.module_base([], "eboot.bin"), 0)
        self.assertEqual(debugger.module_base(None, "eboot.bin"), 0)

    def test_module_base_falls_back_to_lowest_start_without_offset_zero(self):
        rows = [
            {"name": "eboot.bin", "start": 0x900000, "offset": 0x1000},
            {"name": "eboot.bin", "start": 0x800000, "offset": 0x2000},
        ]
        self.assertEqual(debugger.module_base(rows, "eboot.bin"), 0x800000)

    def test_module_base_ignores_bad_rows(self):
        rows = [
            {"name": "eboot.bin", "start": 0, "offset": 0},
            {"name": "eboot.bin"},
            "nonsense",
        ]
        rows.append({"name": "eboot.bin", "start": 0x500000, "offset": 0})
        self.assertEqual(debugger.module_base(rows, "eboot.bin"), 0x500000)


class ReadMemoryTests(DebuggerTestBase):
    def test_read_memory_collects_chunks(self):
        data = bytes(range(256)) * 40
        server = self.start(read_data=data)
        got = debugger.read_memory(server.cfg, 34, 0x123456, len(data))
        self.assertEqual(got, data)
        self.assertEqual(server.reads, [(34, 0x123456, len(data))])

    def test_read_small_memory(self):
        server = self.start(read_data=b"\x01\x02\x03\x04")
        self.assertEqual(debugger.read_memory(server.cfg, 7, 0x400000, 4), b"\x01\x02\x03\x04")

    def test_read_zero_bytes_does_not_use_the_socket(self):
        cfg = {"host": "192.0.2.1"}
        self.assertEqual(debugger.read_memory(cfg, 34, 0x1000, 0), b"")

    def test_read_memory_limits(self):
        cfg = {"host": "192.0.2.1"}
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.read_memory(cfg, 34, 0x1000, debugger.MAX_READ + 1)
        self.assertIn("too large", str(ctx.exception))
        for address in (0, -5, 1 << 70):
            with self.assertRaises(debugger.DebuggerError):
                debugger.read_memory(cfg, 34, address, 4)
        with self.assertRaises(debugger.DebuggerError):
            debugger.read_memory(cfg, 0, 0x1000, 4)
        with self.assertRaises(debugger.DebuggerError):
            debugger.read_memory(cfg, 34, 0x1000, -1)

    def test_read_memory_error_status(self):
        server = self.start(read_data=b"abcd", fail_cmd=debugger.CMD_PROC_READ)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.read_memory(server.cfg, 34, 0x1000, 4)
        self.assertIn("refused the memory read", str(ctx.exception))
        self.assertIn("0xF0000001", str(ctx.exception))


class WriteMemoryTests(DebuggerTestBase):
    def test_write_memory_two_phase(self):
        server = self.start()
        data = b"\xDE\xAD\xBE\xEF"
        res = debugger.write_memory(server.cfg, 34, 0x7F0000, data)
        self.assertEqual(res, {"ok": True, "written": 4, "pid": 34, "address": 0x7F0000})
        self.assertEqual(server.writes, [(34, 0x7F0000, data)])
        self.assertEqual(server.calls[-1], (debugger.CMD_PROC_WRITE, struct.pack("<IQI", 34, 0x7F0000, 4)))

    def test_write_memory_chunks_large_data(self):
        server = self.start()
        data = bytes((i % 251) for i in range(70000))
        res = debugger.write_memory(server.cfg, 12, 0x500000, data)
        self.assertEqual(res["written"], 70000)
        self.assertEqual(server.writes, [(12, 0x500000, data)])

    def test_write_memory_final_status_error(self):
        server = self.start(fail_write=True)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.write_memory(server.cfg, 34, 0x7F0000, b"\x01\x02")
        self.assertIn("refused the memory write", str(ctx.exception))
        self.assertEqual(server.writes, [(34, 0x7F0000, b"\x01\x02")])

    def test_write_memory_validation(self):
        cfg = {"host": "192.0.2.1"}
        with self.assertRaises(debugger.DebuggerError):
            debugger.write_memory(cfg, 34, 0x1000, b"")
        with self.assertRaises(debugger.DebuggerError):
            debugger.write_memory(cfg, 34, 0x1000, "text")
        with self.assertRaises(debugger.DebuggerError):
            debugger.write_memory(cfg, 34, 0, b"\x01")
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.write_memory(cfg, 34, 0x1000, b"\x00" * (debugger.MAX_WRITE + 1))
        self.assertIn("too large", str(ctx.exception))
        with self.assertRaises(debugger.DebuggerError):
            debugger.write_memory(cfg, 0, 0x1000, b"\x01")


class ConnectionTests(unittest.TestCase):
    def test_empty_host(self):
        for call in (
            lambda: debugger.info({"host": ""}),
            lambda: debugger.command({}, debugger.CMD_PROC_NOP),
            lambda: debugger.processes({"host": "   "}),
        ):
            with self.assertRaises(debugger.DebuggerError) as ctx:
                call()
            self.assertIn("No PS5 address is set", str(ctx.exception))

    def test_bad_port(self):
        for bad in ("abc", 0, 70000):
            with self.assertRaises(debugger.DebuggerError) as ctx:
                debugger.info({"host": "127.0.0.1", "debug_port": bad})
            self.assertIn("port is not valid", str(ctx.exception))

    def test_connection_refused_message(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.command({"host": "127.0.0.1", "debug_port": port}, debugger.CMD_PROC_NOP, timeout=1.0)
        text = str(ctx.exception)
        self.assertIn("Could not connect to ps5debug-NG at 127.0.0.1:%d" % port, text)
        self.assertIn("Load ps5debug-NG on the PS5", text)
        self.assertIn("port %d" % port, text)

    def test_no_answer_becomes_a_timeout_error(self):
        server = FakeDebugger(silent=True)
        self.addCleanup(server.close)
        with self.assertRaises(debugger.DebuggerError) as ctx:
            debugger.info(server.cfg, timeout=0.3)
        text = str(ctx.exception)
        self.assertIn("ps5debug-NG", text)
        self.assertTrue("did not answer in time" in text or "did not accept" in text, text)


if __name__ == "__main__":
    unittest.main()
