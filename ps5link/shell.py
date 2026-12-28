"""Talk to shsrv, the telnet-like shell server on the PS5 (port 2323).

shsrv (ps5-payload-dev; nexHEN includes it as the shsrv service) offers
UNIX-like commands. `ps` lists running processes and `kill -s KILL <pid>`
stops one. PS5-AIO-Studio uses it to list and stop payloads from the PC.

Protocol, from shsrv's source (sh.c):
  - The server greets, then prints a prompt: "<cwd>$ " (for example "/$ ").
  - One command per line. Output ends with the next prompt.
  - It speaks telnet; the client must strip IAC commands and refuse options.
"""

import re
import socket
import threading
import time

IAC = 0xFF
DONT, DO, WONT, WILL, SB, SE = 0xFE, 0xFD, 0xFC, 0xFB, 0xFA, 0xF0
PROMPT_RE = re.compile(rb"[^\r\n]*\$ $")
PS_LINE_RE = re.compile(
    r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+([0-9a-fA-F]+)\s+"
    r"(?:(\S+)\s+)?([\d.]+)\s*/\s*([\d.]+)\s+(.+?)\s*$"
)


class ShellError(Exception):
    pass


# Processes that must never get a Stop button. Guard values:
#   system  - PS5 system process or a file outside the user payload folders
#   core    - nexHEN itself and the core stack payloads
#   service - nexHEN service (ftpsrv, elfldr, shsrv, klogsrv, websrv, ...); stop asks first
#   payload - a payload the user started; the only kind "Stop all my payloads" stops
HEN_SERVICE_RE = re.compile(
    r"^(ftpsrv|elfldr|shsrv|klogsrv|websrv|gdbsrv|rpcsrv|binsrv)[a-z0-9._-]*\.(elf|bin|self)$", re.I
)
CORE_PAYLOAD_RE = re.compile(
    r"^(nexhen|etahen|onion[-_]?hen|kstuff|lite|kstuff[-_]?ng|kstuff[-_]?lite|shadowmount(plus)?|"
    r"nanodns|pldmgrx?|payload[-_]?manager|elf[-_]?arsenal)[a-z0-9._-]*\.(elf|bin|self)$",
    re.I,
)
SYSTEM_NAME_RE = re.compile(
    r"^(agc[a-z0-9._-]*|orbis_.*|sce.*|mini-.*|webrtc.*|fs_cleaner.*|kernel.*|idle|eboot\.bin|"
    r".*syscore.*|.*compositor.*|.*daemon.*|system.*|preinst.*|sflash.*|shellui.*|mms.*|"
    r"appdb.*|playgo.*|crash.*|nvsrv.*)$",
    re.I,
)
PAYLOAD_PATH_RE = re.compile(r"^(/data/|/mnt/usb[0-7]/|/mnt/ext[0-7]/|/mnt/shadowmnt/)", re.I)
PAYLOAD_EXTS = (".elf", ".bin", ".self")

# shsrv's kill command sends a signal by name. shsrv v0.20 hangs on a numeric
# signal (`kill -s 9 <pid>`), so only the KILL signal name is ever sent.
SIGNAL_KILL = 9

# The last real shsrv answer, for the service cards. Never open a bare TCP
# connection to port 2323 just to check it: on nexHEN each bare connect starts
# a short `sh` process, and many can fill the PS5 pipe memory (maxpipekva) and
# stop shsrv from answering.
STATUS_TTL = 600.0
_status_lock = threading.Lock()
_last_answer = {"addr": "", "time": 0.0, "error": ""}


def _note_answer(host, port, error=""):
    """Save the result of a real shsrv call (run or banner). error='' means OK."""
    with _status_lock:
        _last_answer.update({
            "addr": "%s:%d" % (host, int(port)), "time": time.time(),
            "error": str(error or "")[:200],
        })


def reset_status():
    """Forget the saved shell answer (tests, or a new console address)."""
    with _status_lock:
        _last_answer.update({"addr": "", "time": 0.0, "error": ""})


def status(cfg, ttl=STATUS_TTL):
    """What the last real shsrv call saw. No network call.

    Returns {up, known, age, error}. up is True (last call answered), False
    (last call failed) or None (no call yet, another console, or older than ttl).
    """
    host, port = _addr(cfg)
    with _status_lock:
        saved = dict(_last_answer)
    if saved["addr"] != "%s:%d" % (host, port) or not saved["time"]:
        return {"up": None, "known": False, "age": None, "error": ""}
    age = max(0.0, time.time() - saved["time"])
    if age > ttl:
        return {"up": None, "known": False, "age": int(age), "error": ""}
    return {"up": not saved["error"], "known": True, "age": int(age), "error": saved["error"]}

GUARD_REASONS = {
    "system": "System process. It must keep running, so it has no Stop button.",
    "core": "Core nexHEN payload (nexHEN, kstuff, ShadowMountPlus, nanoDNS or Payload Manager). "
            "It must keep running, so it has no Stop button.",
    "service": "nexHEN service. Stopping it turns that service off until nexHEN is reloaded.",
    "payload": "",
}


def classify_process(row):
    """Return the guard kind for one process row: system, core, service or payload."""
    cmd = str((row or {}).get("cmd") or "").strip()
    path = cmd.replace("\\", "/")
    base = path.rsplit("/", 1)[-1].lower()
    if not base or not base.endswith(PAYLOAD_EXTS):
        return "system"
    if "/" in path and not PAYLOAD_PATH_RE.match(path):
        return "system"
    if CORE_PAYLOAD_RE.match(base):
        return "core"
    if HEN_SERVICE_RE.match(base):
        return "service"
    if SYSTEM_NAME_RE.match(base):
        return "system"
    return "payload"


def annotate_processes(rows):
    """Add guard, stoppable and guardReason to each process row."""
    out = []
    for row in rows or []:
        item = dict(row)
        guard = classify_process(item)
        item["guard"] = guard
        item["stoppable"] = guard in ("payload", "service")
        item["guardReason"] = GUARD_REASONS[guard]
        out.append(item)
    return out


def _addr(cfg):
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise ShellError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    return host, int(cfg.get("sh_port") or 2323)


def _unreachable(host, port, exc):
    return ShellError(
        "Cannot reach the shell server (shsrv) at %s:%s. Turn on shsrv in nexHEN (Toolbox, Services) "
        "or in the HEN page, or install shsrv from the Store and send it to the PS5. [%s]"
        % (host, port, exc)
    )


class TelnetStripper:
    """Strip telnet commands and refuse options, also across recv() chunks."""

    def __init__(self):
        self.pending = b""

    def feed(self, data, sock=None):
        data = self.pending + bytes(data)
        self.pending = b""
        out = bytearray()
        reply = bytearray()
        i = 0
        n = len(data)
        while i < n:
            b = data[i]
            if b != IAC:
                out.append(b)
                i += 1
                continue
            if i + 1 >= n:
                self.pending = data[i:]
                break
            cmd = data[i + 1]
            if cmd == IAC:
                out.append(IAC)
                i += 2
            elif cmd == SB:
                j = data.find(bytes([IAC, SE]), i + 2)
                if j < 0:
                    self.pending = data[i:]
                    break
                i = j + 2
            elif cmd in (WILL, WONT, DO, DONT):
                if i + 2 >= n:
                    self.pending = data[i:]
                    break
                opt = data[i + 2]
                if cmd == WILL:
                    reply += bytes([IAC, DONT, opt])
                elif cmd == DO:
                    reply += bytes([IAC, WONT, opt])
                i += 3
            else:
                i += 2
        if reply and sock is not None:
            try:
                sock.sendall(bytes(reply))
            except OSError:
                pass
        return bytes(out)


def _telnet_filter(data, sock=None):
    """Strip telnet commands from one block of data and refuse options."""
    return TelnetStripper().feed(data, sock)


def _read_until_prompt(sock, buf, deadline, host, port, stripper):
    while True:
        match = PROMPT_RE.search(buf)
        if match and match.end() == len(buf):
            text = bytes(buf[:match.start()]).decode("utf-8", "replace")
            return text.replace("\r\n", "\n").replace("\r", "\n").rstrip()
        if time.time() > deadline:
            raise ShellError("The shell server at %s:%s did not answer in time." % (host, port))
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            continue
        if not chunk:
            raise ShellError("The shell server at %s:%s closed the connection." % (host, port))
        buf.extend(stripper.feed(chunk, sock))


def run(cfg, command, timeout=10.0):
    """Run one command in shsrv and return its output text (without the prompt)."""
    host, port = _addr(cfg)
    command = str(command or "").strip()
    if not command:
        raise ShellError("Enter a command first.")
    if "\n" in command or "\r" in command or len(command) > 400:
        raise ShellError("The command must be one line of 400 characters or fewer.")
    try:
        sock = socket.create_connection((host, port), timeout=min(timeout, 6.0))
    except OSError as exc:
        err = _unreachable(host, port, exc)
        _note_answer(host, port, str(err))
        raise err from exc
    try:
        sock.settimeout(0.25)
        buf = bytearray()
        stripper = TelnetStripper()
        _read_until_prompt(sock, buf, time.time() + timeout, host, port, stripper)
        buf.clear()
        sock.sendall(command.encode("utf-8") + b"\n")
        out = _read_until_prompt(sock, buf, time.time() + timeout, host, port, stripper)
        _note_answer(host, port)
        return out
    except OSError as exc:
        err = ShellError("The shell connection to %s:%s failed. [%s]" % (host, port, exc))
        _note_answer(host, port, str(err))
        raise err from exc
    except ShellError as exc:
        _note_answer(host, port, str(exc))
        raise
    finally:
        try:
            sock.close()
        except OSError:
            pass


def banner(cfg, timeout=5.0):
    """Read the greeting shsrv prints before the first prompt. No command is sent.

    The greeting has the model, the S/N, the S/W version, the temperatures and
    the CPU clock, then the prompt. Read the firmware version from it.
    """
    host, port = _addr(cfg)
    try:
        sock = socket.create_connection((host, port), timeout=min(timeout, 6.0))
    except OSError as exc:
        err = _unreachable(host, port, exc)
        _note_answer(host, port, str(err))
        raise err from exc
    try:
        sock.settimeout(0.25)
        buf = bytearray()
        stripper = TelnetStripper()
        out = _read_until_prompt(sock, buf, time.time() + timeout, host, port, stripper)
        _note_answer(host, port)
        return out
    except OSError as exc:
        err = ShellError("The shell connection to %s:%s failed. [%s]" % (host, port, exc))
        _note_answer(host, port, str(err))
        raise err from exc
    except ShellError as exc:
        _note_answer(host, port, str(exc))
        raise
    finally:
        try:
            sock.close()
        except OSError:
            pass


def parse_ps(text):
    """Parse the table printed by shsrv's `ps` command."""
    rows = []
    for line in str(text or "").splitlines():
        if not line.strip() or line.lstrip().startswith("PID"):
            continue
        match = PS_LINE_RE.match(line)
        if not match:
            continue
        pid, _ppid, _pgid, _sid, _uid, state, app_id, title_id, mem, size, cmd = match.groups()
        try:
            mem_mb = round(float(mem), 1)
            size_mb = round(float(size), 1)
        except ValueError:
            mem_mb = size_mb = 0.0
        rows.append({
            "pid": int(pid),
            "state": state,
            "app_id": app_id,
            "title_id": (title_id or "").strip(),
            "mem_mb": mem_mb,
            "size_mb": size_mb,
            "cmd": cmd.strip(),
        })
    return rows


def list_processes(cfg):
    text = run(cfg, "ps")
    rows = parse_ps(text)
    if not rows:
        detail = text.strip()[:200] if text.strip() else "empty answer"
        raise ShellError("The shell server did not return a process list (%s)." % detail)
    return rows


def stop_process(cfg, pid, signal=9, confirm_service=False):
    """Stop one process only when it is a user payload or a confirmed nexHEN service.

    The live process list is read first. System processes, core nexHEN payloads
    (kstuff, ShadowMountPlus, nanoDNS, Payload Manager, nexHEN) and files outside
    the user payload folders are refused and no signal is sent. A nexHEN service
    is refused too unless the caller passes confirm_service=True (the page asks
    the user first and sends an explicit confirm).
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise ShellError("Pick a process first.")
    if pid <= 1 or pid > 0x7FFFFFFF:
        raise ShellError("That process ID is not valid.")
    row = next((p for p in list_processes(cfg) if int(p.get("pid") or 0) == pid), None)
    if row is None:
        raise ShellError("PID %d is not in the process list on the PS5. Nothing was stopped." % pid)
    guard = classify_process(row)
    if guard in ("system", "core"):
        raise ShellError(
            "%s (PID %d) is protected and was not stopped. %s" % (row.get("cmd") or "Process", pid, GUARD_REASONS[guard])
        )
    if guard == "service" and confirm_service is not True:
        raise ShellError(
            "%s (PID %d) is a nexHEN service. Send confirm: true to stop it. %s"
            % (row.get("cmd") or "Process", pid, GUARD_REASONS["service"])
        )
    return kill_process(cfg, pid, signal)


def kill_process(cfg, pid, signal=9):
    """Stop one process with KILL in shsrv. Returns True when the signal was sent.

    Only the KILL signal (9) is accepted and it is sent by name. shsrv v0.20
    hangs on a numeric signal such as `kill -s 9 <pid>`.
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise ShellError("Pick a process first.")
    if pid <= 1 or pid > 0x7FFFFFFF:
        raise ShellError("That process ID is not valid.")
    if type(signal) is not int or signal != SIGNAL_KILL:
        raise ShellError("Only the KILL signal (9) is supported. Nothing was sent to PID %d." % pid)
    out = run(cfg, "kill -s KILL %d" % pid)
    low = out.strip().lower()
    if low and any(word in low for word in ("usage:", "kill:", "not permitted", "no such process", "operation not")):
        raise ShellError("Cannot stop PID %d: %s" % (pid, out.strip()[:200]))
    return True
