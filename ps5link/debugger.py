"""Client for the ps5debug-NG payload on a jailbroken PS5 (TCP port 744).

ps5debug-NG (Pharaoh2k/ps5debug-NG) is a debugger payload that listens on TCP
port 744. This module is the small Python standard-library client for it: info,
process list, process maps, process metadata, and process memory read/write.
The app uses it for live cheats (memory writes) and a small debug card.

Wire format (from PROTOCOL.md, protocol version "1.3"):
  request:  u32 magic (0xFFAABBCC), u32 cmd, u32 datalen, then datalen bytes
  reply:    usually u32 status word, then payload bytes
  status:   the server bit-swaps status words, so the wire values are
            CMD_SUCCESS 0x80000000, CMD_ERROR 0xF0000001, CMD_DATA_NULL
            0xF0000003, CMD_ALREADY_DEBUG 0xF0000004, CMD_INVALID_INDEX
            0xF0000005. Payload bytes are not swapped. All integers are
            little-endian and all wire structs are packed.

The loads (CMD_VERSION, CMD_FW_VERSION, CMD_BRANDING) reply with length or
fixed data and NO status word. Everything else here starts with a status word.

Only a few commands are implemented: the ones the app needs. The debugger
(breakpoints), kernel read/write, scans, RPC calls and console commands are not
in this client.
"""

import socket
import struct

DEBUG_PORT = 744
MAGIC = 0xFFAABBCC
HEADER = struct.Struct("<III")

# Command IDs (PROTOCOL.md, section 4).
CMD_VERSION = 0xBD000001
CMD_FW_VERSION = 0xBD000500
CMD_BRANDING = 0xBD000501
CMD_PLATFORM_ID = 0xBD000502
CMD_PROC_NOP = 0xBDAACC06
CMD_PROC_LIST = 0xBDAA0001
CMD_PROC_READ = 0xBDAA0002
CMD_PROC_WRITE = 0xBDAA0003
CMD_PROC_MAPS = 0xBDAA0004
CMD_PROC_INFO = 0xBDAA000A

# Status words as they come over the wire (after the server's bit-swap).
STATUS_SUCCESS = 0x80000000
STATUS_ERROR = 0xF0000001
STATUS_DATA_NULL = 0xF0000003
STATUS_ALREADY_DEBUG = 0xF0000004
STATUS_INVALID_INDEX = 0xF0000005
STATUS_NAMES = {
    STATUS_SUCCESS: "success",
    STATUS_ERROR: "error",
    STATUS_DATA_NULL: "data null",
    STATUS_ALREADY_DEBUG: "already debugged",
    STATUS_INVALID_INDEX: "invalid index",
}

PROC_LIST_ENTRY = struct.Struct("<32si")
PROC_MAP_ENTRY = struct.Struct("<32sQQQH")
PROC_INFO = struct.Struct("<I40s64s16s64s")

CHUNK = 0x10000
MAX_READ = 16 * 1024 * 1024
MAX_WRITE = 1024 * 1024
MAX_TEXT = 4096
MAX_PROCESSES = 100000
MAX_MAPS = 500000


class DebuggerError(Exception):
    pass


def _host(cfg):
    host = str((cfg or {}).get("host") or "").strip()
    if not host:
        raise DebuggerError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    return host


def _port(cfg):
    cfg = cfg or {}
    raw = cfg.get("debug_port")
    if raw is None or raw == "":
        raw = DEBUG_PORT
    try:
        port = int(raw)
    except (TypeError, ValueError):
        raise DebuggerError("The ps5debug-NG port is not valid: %s" % str(raw)[:20])
    if port < 1 or port > 65535:
        raise DebuggerError("The ps5debug-NG port is not valid: %s" % port)
    return port


def _connect(cfg, timeout=5.0):
    """Open a TCP connection to ps5debug-NG. Returns (socket, host, port)."""
    host = _host(cfg)
    port = _port(cfg)
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except (socket.timeout, TimeoutError) as exc:
        raise DebuggerError(
            "Could not connect to ps5debug-NG at %s:%d (no answer in time). Load ps5debug-NG on "
            "the PS5 (port %d; install it from the Store or send its ELF to the ELF loader), then try again. [%s]"
            % (host, port, port, exc)
        )
    except OSError as exc:
        raise DebuggerError(
            "Could not connect to ps5debug-NG at %s:%d. Load ps5debug-NG on the PS5 (port %d; "
            "install it from the Store or send its ELF to the ELF loader), then try again. [%s]"
            % (host, port, port, exc)
        )
    try:
        sock.settimeout(timeout)
    except OSError:
        pass
    return sock, host, port


def _write_all(sock, data):
    try:
        sock.sendall(data)
    except (socket.timeout, TimeoutError):
        raise DebuggerError("ps5debug-NG did not accept the data in time. Try again.")
    except OSError as exc:
        raise DebuggerError("The connection to ps5debug-NG failed: %s" % exc)


def _recv_exact(sock, size):
    chunks = []
    got = 0
    while got < size:
        try:
            part = sock.recv(min(size - got, CHUNK))
        except (socket.timeout, TimeoutError):
            raise DebuggerError(
                "ps5debug-NG did not answer in time. Check that the console is on and "
                "ps5debug-NG is still loaded, then try again."
            )
        except OSError as exc:
            raise DebuggerError("The connection to ps5debug-NG failed: %s" % exc)
        if not part:
            raise DebuggerError("ps5debug-NG closed the connection before the reply was complete.")
        chunks.append(part)
        got += len(part)
    return b"".join(chunks)


def _send_packet(sock, cmd, body=b""):
    if not isinstance(cmd, int) or cmd < 0 or cmd > 0xFFFFFFFF:
        raise DebuggerError("The ps5debug-NG command is not valid.")
    body = bytes(body or b"")
    if len(body) > MAX_WRITE:
        raise DebuggerError("The ps5debug-NG request is too large.")
    _write_all(sock, HEADER.pack(MAGIC, cmd, len(body)) + body)


def _read_status(sock):
    return struct.unpack("<I", _recv_exact(sock, 4))[0]


def status_name(status):
    """Text for a status word as it comes over the wire."""
    return STATUS_NAMES.get(status, "0x%08X" % (status & 0xFFFFFFFF))


def _check_status(status, what):
    if status != STATUS_SUCCESS:
        raise DebuggerError(
            "ps5debug-NG refused %s (%s, 0x%08X)." % (what, status_name(status), status & 0xFFFFFFFF)
        )


def _read_id(sock, what="reply"):
    size = struct.unpack("<I", _recv_exact(sock, 4))[0]
    if size > MAX_TEXT * 16:
        raise DebuggerError("ps5debug-NG sent a bad %s length (%d)." % (what, size))
    return _recv_exact(sock, size)


def _cstr(raw):
    return raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip("\x00")


def command(cfg, cmd, body=b"", timeout=5.0, reply_len=0):
    """Send one command that replies with a status word.

    Returns (status, payload). payload is the next reply_len bytes (b"" when
    reply_len is 0). The status is the raw wire word: compare it with
    STATUS_SUCCESS (0x80000000). This helper does not handle the loads
    (CMD_VERSION and friends) that reply without a status word, and it does not
    handle the two-phase write; use info() and write_memory() for those.
    """
    if not isinstance(reply_len, int) or reply_len < 0 or reply_len > MAX_READ:
        raise DebuggerError("The ps5debug-NG reply length is not valid.")
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, cmd, body)
        status = _read_status(sock)
        payload = _recv_exact(sock, reply_len) if reply_len else b""
        return status, payload
    finally:
        try:
            sock.close()
        except OSError:
            pass


def info(cfg, timeout=3.0):
    """Protocol version, firmware and branding of the running ps5debug-NG."""
    sock, _host_name, port = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_VERSION)
        protocol = _read_id(sock, "version").decode("utf-8", "replace")

        _send_packet(sock, CMD_FW_VERSION)
        firmware = struct.unpack("<H", _recv_exact(sock, 2))[0]

        _send_packet(sock, CMD_BRANDING)
        raw = _read_id(sock, "branding")
        brand_raw, _sep, cap_raw = raw.partition(b"\x00")
        branding = brand_raw.decode("utf-8", "replace").strip("\x00")
        capability = cap_raw.decode("utf-8", "replace").strip("\x00")

        _send_packet(sock, CMD_PROC_NOP)
        _check_status(_read_status(sock), "the keepalive check")
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return {
        "ok": True,
        "protocol": protocol,
        "firmware": firmware,
        "firmware_text": "%d.%02d" % (firmware // 100, firmware % 100),
        "branding": branding,
        "capability": capability,
        "port": port,
    }


def processes(cfg, timeout=5.0):
    """List the processes on the PS5. Returns {ok, processes: [{pid, name, titleId}]}."""
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_PROC_LIST)
        _check_status(_read_status(sock), "the process list")
        count = struct.unpack("<I", _recv_exact(sock, 4))[0]
        if count > MAX_PROCESSES:
            raise DebuggerError("ps5debug-NG sent a bad process count (%d)." % count)
        raw = _recv_exact(sock, count * PROC_LIST_ENTRY.size)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    rows = []
    for index in range(count):
        name_raw, pid = PROC_LIST_ENTRY.unpack_from(raw, index * PROC_LIST_ENTRY.size)
        rows.append({"pid": int(pid), "name": _cstr(name_raw), "titleId": ""})
    return {"ok": True, "processes": rows}


def process_info(cfg, pid, timeout=5.0):
    """Name, path, title ID and content ID of one process (CMD_PROC_INFO)."""
    pid = _check_pid(pid)
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_PROC_INFO, struct.pack("<I", pid))
        _check_status(_read_status(sock), "the process info")
        raw = _recv_exact(sock, PROC_INFO.size)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    got_pid, name_raw, path_raw, title_raw, content_raw = PROC_INFO.unpack(raw)
    return {
        "ok": True,
        "pid": int(got_pid) or pid,
        "name": _cstr(name_raw),
        "path": _cstr(path_raw),
        "titleId": _cstr(title_raw),
        "contentId": _cstr(content_raw),
    }


def maps(cfg, pid, timeout=6.0):
    """Memory map of one process. Returns {ok, pid, maps: [{name, start, end, offset, prot}]}."""
    pid = _check_pid(pid)
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_PROC_MAPS, struct.pack("<I", pid))
        _check_status(_read_status(sock), "the process maps")
        count = struct.unpack("<I", _recv_exact(sock, 4))[0]
        if count > MAX_MAPS:
            raise DebuggerError("ps5debug-NG sent a bad map count (%d)." % count)
        raw = _recv_exact(sock, count * PROC_MAP_ENTRY.size)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    rows = []
    for index in range(count):
        name_raw, start, end, offset, prot = PROC_MAP_ENTRY.unpack_from(raw, index * PROC_MAP_ENTRY.size)
        rows.append({
            "name": _cstr(name_raw),
            "start": int(start),
            "end": int(end),
            "offset": int(offset),
            "prot": int(prot),
        })
    return {"ok": True, "pid": pid, "maps": rows}


def module_base(maps_value, name):
    """Base address of a module (for example 'eboot.bin') from a maps list.

    Accepts the list from maps()["maps"] or the whole maps() result. Names are
    compared by their file part, case-insensitively. The entry with offset 0
    wins; otherwise the lowest start address. Returns 0 when not found.
    """
    if isinstance(maps_value, dict):
        rows = maps_value.get("maps") or []
    else:
        rows = maps_value or []
    wanted = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    if not wanted:
        return 0
    found = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        entry_name = str(row.get("name") or "").replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
        if entry_name != wanted:
            continue
        try:
            start = int(row.get("start") or 0)
            offset = int(row.get("offset") or 0)
        except (TypeError, ValueError):
            continue
        if start <= 0:
            continue
        found.append((start, offset))
    if not found:
        return 0
    first = [start for start, offset in found if offset == 0]
    if first:
        return min(first)
    return min(start for start, _offset in found)


def _check_pid(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise DebuggerError("The process ID is not valid.")
    if pid <= 0:
        raise DebuggerError("The process ID is not valid.")
    return pid


def _check_address(address, what="address"):
    try:
        address = int(address)
    except (TypeError, ValueError):
        raise DebuggerError("The memory %s is not valid." % what)
    if address <= 0 or address > 0xFFFFFFFFFFFFFFFF:
        raise DebuggerError("The memory %s is not valid." % what)
    return address


def read_memory(cfg, pid, address, size, timeout=10.0):
    """Read size bytes from a process. Returns the bytes (up to 16 MiB)."""
    pid = _check_pid(pid)
    address = _check_address(address)
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise DebuggerError("The read size is not valid.")
    if size < 0:
        raise DebuggerError("The read size is not valid.")
    if size == 0:
        return b""
    if size > MAX_READ:
        raise DebuggerError("Read size %d is too large (limit %d bytes)." % (size, MAX_READ))
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_PROC_READ, struct.pack("<IQI", pid, address, size))
        _check_status(_read_status(sock), "the memory read")
        return _recv_exact(sock, size)
    finally:
        try:
            sock.close()
        except OSError:
            pass


def write_memory(cfg, pid, address, data, timeout=10.0):
    """Write bytes to a process (up to 1 MiB). Returns {ok, written, pid, address}."""
    pid = _check_pid(pid)
    address = _check_address(address)
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        raise DebuggerError("The data to write must be bytes.")
    if not data:
        raise DebuggerError("There is no data to write.")
    if len(data) > MAX_WRITE:
        raise DebuggerError("Write size %d is too large (limit %d bytes)." % (len(data), MAX_WRITE))
    sock, _host_name, _port_num = _connect(cfg, timeout=timeout)
    try:
        _send_packet(sock, CMD_PROC_WRITE, struct.pack("<IQI", pid, address, len(data)))
        _check_status(_read_status(sock), "the memory write")
        for start in range(0, len(data), CHUNK):
            _write_all(sock, data[start:start + CHUNK])
        _check_status(_read_status(sock), "the memory write")
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return {"ok": True, "written": len(data), "pid": pid, "address": address}
