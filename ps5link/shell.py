"""Talk to shsrv, the telnet-like shell server on the PS5 (port 2323).

shsrv (ps5-payload-dev; nexHEN includes it as the shsrv service) offers
UNIX-like commands. `ps` lists running processes and `kill -s <signal> <pid>`
stops one. Prospero Studio uses it to list and stop payloads from the PC.

Protocol, from shsrv's source (sh.c):
  - The server greets, then prints a prompt: "<cwd>$ " (for example "/$ ").
  - One command per line. Output ends with the next prompt.
  - It speaks telnet; the client must strip IAC commands and refuse options.
"""

import re
import socket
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
        raise _unreachable(host, port, exc) from exc
    try:
        sock.settimeout(0.25)
        buf = bytearray()
        stripper = TelnetStripper()
        _read_until_prompt(sock, buf, time.time() + timeout, host, port, stripper)
        buf.clear()
        sock.sendall(command.encode("utf-8") + b"\n")
        return _read_until_prompt(sock, buf, time.time() + timeout, host, port, stripper)
    except OSError as exc:
        raise ShellError("The shell connection to %s:%s failed. [%s]" % (host, port, exc)) from exc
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


def kill_process(cfg, pid, signal=9):
    """Stop one process with kill(1) in shsrv. Returns True when the signal was sent."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise ShellError("Pick a process first.")
    if pid <= 1 or pid > 0x7FFFFFFF:
        raise ShellError("That process ID is not valid.")
    out = run(cfg, "kill -s %d %d" % (int(signal), pid))
    low = out.strip().lower()
    if low and any(word in low for word in ("usage:", "kill:", "not permitted", "no such process", "operation not")):
        raise ShellError("Cannot stop PID %d: %s" % (pid, out.strip()[:200]))
    return True
