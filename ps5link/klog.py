"""Live kernel log stream from the PS5 (klogsrv, TCP port 3232).

klogsrv sends kernel log text over a TCP connection. One background thread
keeps a connection open, stores the newest lines in a small buffer, and
reconnects when the console closes the stream.
"""

import re
import socket
import threading
import time

MAX_LINES = 400
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class KlogReader:
    def __init__(self, max_lines=MAX_LINES):
        self.max_lines = max_lines
        self._lock = threading.Lock()
        self._lines = []
        self._seq = 0
        self._host = ""
        self._port = 3232
        self._connected = False
        self._error = ""
        self._sock = None
        self._thread = None
        self._stop = threading.Event()

    # -- public API ---------------------------------------------------------

    def ensure(self, cfg):
        """Point the reader at the console in `cfg` and make sure it runs."""
        host = str(cfg.get("host") or "").strip()
        port = int(cfg.get("klog_port") or 3232)
        old_sock = None
        with self._lock:
            changed = host != self._host or port != self._port
            self._host, self._port = host, port
            self._stop.clear()
            if changed:
                self._connected = False
                self._lines.clear()
                self._error = "" if host else "No PS5 address is set. Open Settings and enter the IP address of your PS5."
                old_sock, self._sock = self._sock, None
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="klog-reader", daemon=True)
                self._thread.start()
        if old_sock is not None:
            try:
                old_sock.close()
            except OSError:
                pass
        return self.status(0)

    def status(self, since=0):
        try:
            since = max(0, int(since or 0))
        except (TypeError, ValueError):
            since = 0
        with self._lock:
            if since <= 0 or since > self._seq:
                lines = list(self._lines)
            else:
                lines = [line for line in self._lines if line["n"] > since]
            return {
                "host": self._host,
                "port": self._port,
                "connected": self._connected,
                "error": self._error,
                "lines": lines,
                "last": self._seq,
                "buffer": len(self._lines),
            }

    def clear(self):
        with self._lock:
            self._lines.clear()

    def stop(self):
        self._stop.set()
        with self._lock:
            sock, self._sock = self._sock, None
            self._connected = False
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    # -- internals ----------------------------------------------------------

    def _add_line(self, raw):
        text = ANSI_RE.sub("", raw.decode("utf-8", "replace")).strip("\r\n\x00")
        if not text.strip():
            return
        with self._lock:
            self._seq += 1
            self._lines.append({"n": self._seq, "t": time.strftime("%H:%M:%S"), "text": text})
            if len(self._lines) > self.max_lines:
                del self._lines[:-self.max_lines]

    def _loop(self):
        while not self._stop.is_set():
            with self._lock:
                host, port = self._host, self._port
            if not host:
                with self._lock:
                    self._connected = False
                    if not self._error:
                        self._error = "No PS5 address is set. Open Settings and enter the IP address of your PS5."
                self._stop.wait(1.0)
                continue

            try:
                sock = socket.create_connection((host, port), timeout=3.0)
            except OSError as exc:
                with self._lock:
                    self._connected = False
                    self._error = (
                        "Cannot reach the kernel log at %s:%d. Check that the PS5 is on and that klogsrv "
                        "(or nexHEN's kernel log service) is on. [%s]" % (host, port, exc)
                    )
                self._stop.wait(2.0)
                continue

            sock.settimeout(0.5)
            with self._lock:
                self._sock = sock
                self._connected = True
                self._error = ""
            buf = b""
            try:
                while not self._stop.is_set():
                    with self._lock:
                        if self._host != host or self._port != port:
                            break
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        self._add_line(raw)
                    if len(buf) > 65536:
                        buf = buf[-65536:]
                if buf.strip():
                    self._add_line(buf)
            except OSError:
                pass
            finally:
                with self._lock:
                    if self._sock is sock:
                        self._sock = None
                    self._connected = False
                try:
                    sock.close()
                except OSError:
                    pass
            if not self._stop.is_set():
                with self._lock:
                    changed = self._host != host or self._port != port
                    if not changed and not self._error:
                        self._error = (
                            "The kernel log at %s:%d closed the connection. Retrying..." % (host, port)
                        )
                self._stop.wait(0.2 if changed else 2.0)


reader = KlogReader()
