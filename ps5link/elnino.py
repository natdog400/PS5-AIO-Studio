"""ElNino jailbreak for higher PS5 firmware (14.00 to 14.42).

ElNino is a WebKit exploit chain by BreadJS, Ascend and GK1899. The user opens
the ElNino page in the PS5 browser. The chain runs in about 20 to 30 seconds,
gives kernel access and starts elfldr, so the user can load nexHEN v1.50 or
newer (nexHEN supports 14.00 to 14.42).

Two ways to use it:
  - Public DNS: set the PS5 Primary DNS to 45.56.67.85, open User's Guide,
    then open https://breadjs.github.io/elnino/ in the browser.
  - This PC as the host: save the ElNino tools from GitHub in data/elnino,
    start the built-in host (DNS on 53, HTTPS on 443), set the PS5 DNS to the
    PC address and open User's Guide. The host answers the User's Guide
    address with the ElNino page and serves the ElNino files from data/elnino.

The host runs inside this app with the Python standard library. It needs no
Node or extra program, but ports 53 and 443 can need administrator rights.
"""

import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import socket
import ssl
import struct
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, autoloader, settings

REPO = "BreadJS/elnino"
REPO_URL = "https://github.com/" + REPO
PAGE_URL = "https://breadjs.github.io/elnino/"
PUBLIC_DNS = "45.56.67.85"
ARCHIVE_URL = "https://codeload.github.com/%s/tar.gz/refs/heads/main" % REPO
USER_AGENT = "PS5AIOStudio/" + __version__

# The list in src/firmware/supported.js of the ElNino repository. Used when the
# tools are not saved on this PC yet.
SUPPORTED = ("14.00", "14.10", "14.20", "14.22", "14.23", "14.40", "14.42")
REQUIRED_FILES = ("index.html", "elfldr.elf", "src/main.js", "certs/localhost.pem")
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_EXTRACT_BYTES = 128 * 1024 * 1024
MAX_LOG_BYTES = 6000

HOST_MATCH = "manuals.playstation"
BLOCK_MATCHES = ("playstation", "sonyentertainmentnetwork", "scea")
QTYPE_A = 1
QCLASS_IN = 1
RESPONSE_FLAGS = 0x8580
NXDOMAIN_FLAGS = 0x8183
UPSTREAM_DNS = ("1.1.1.1", 53)

MIME = {
    ".css": "text/css; charset=utf-8",
    ".elf": "application/octet-stream",
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}


class ElninoError(Exception):
    pass


_host_lock = threading.RLock()
_host = {"dns": None, "server": None, "threads": [], "ip": ""}


# -- folders and files --------------------------------------------------------

def elnino_dir():
    return os.path.join(settings.DATA_DIR, "elnino")


def _marker_path():
    return os.path.join(elnino_dir(), "elnino.json")


def _flag(name):
    return os.path.join(elnino_dir(), name)


def _downloaded(folder=None):
    folder = folder or elnino_dir()
    return all(os.path.isfile(os.path.join(folder, name)) for name in REQUIRED_FILES)


def _parse_supported(text):
    match = re.search(r"SUPPORTED_FIRMWARES\s*=\s*\[(.*?)\]", str(text or ""), re.S)
    if not match:
        return []
    return re.findall(r"['\"]([0-9]+\.[0-9]+)['\"]", match.group(1))


def _supported(folder=None):
    folder = folder or elnino_dir()
    try:
        with open(os.path.join(folder, "src", "firmware", "supported.js"), "r", encoding="utf-8") as handle:
            found = _parse_supported(handle.read(64 * 1024))
    except OSError:
        found = []
    return found or list(SUPPORTED)


def _read_marker():
    try:
        with open(_marker_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _folder_size(folder):
    total = 0
    for base, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total


# -- download the ElNino tools ------------------------------------------------

def _fetch_archive(url=ARCHIVE_URL, limit=MAX_ARCHIVE_BYTES, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = res.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise ElninoError("GitHub answered HTTP %s for the ElNino tools." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise ElninoError("Cannot reach GitHub for the ElNino tools. [%s]" % reason) from exc
    if len(data) > limit:
        raise ElninoError("The ElNino download is larger than %d MB." % (limit // (1024 * 1024)))
    if not data:
        raise ElninoError("The ElNino download is empty.")
    return data


def _extract_archive(data, folder):
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                name = str(member.name or "").replace("\\", "/")
                parts = [part for part in name.split("/") if part not in ("", ".")]
                # GitHub tarballs put everything in one top folder: skip it.
                if len(parts) < 2 or ".." in parts:
                    continue
                rel = posixpath.join(*parts[1:])
                if rel.startswith("/") or not rel:
                    continue
                total += int(member.size or 0)
                if total > MAX_EXTRACT_BYTES:
                    raise ElninoError("The ElNino files are larger than %d MB." % (MAX_EXTRACT_BYTES // (1024 * 1024)))
                target = os.path.realpath(os.path.join(folder, rel.replace("/", os.sep)))
                root = os.path.realpath(folder)
                if target != root and not target.startswith(root + os.sep):
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    continue
                with source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
    except tarfile.TarError as exc:
        raise ElninoError("The ElNino download is not a valid archive: %s" % exc) from exc
    return total


def download():
    """Download the ElNino tools from GitHub into data/elnino."""
    status = host_status()
    if status["running"]:
        raise ElninoError("Stop the ElNino host before you download new tools.")
    settings.ensure_dirs()
    data = _fetch_archive()
    digest = hashlib.sha256(data).hexdigest()
    folder = elnino_dir()
    staging = tempfile.mkdtemp(prefix=".elnino-", dir=settings.DATA_DIR)
    try:
        extracted = _extract_archive(data, staging)
        if not _downloaded(staging):
            missing = [name for name in REQUIRED_FILES if not os.path.isfile(os.path.join(staging, name))]
            raise ElninoError(
                "The ElNino download is missing files: %s. The repository layout may have changed." % ", ".join(missing)
            )
        if os.path.isdir(folder):
            shutil.rmtree(folder)
        elif os.path.exists(folder):
            os.remove(folder)
        os.replace(staging, folder)
        staging = None
        with open(_marker_path(), "w", encoding="utf-8") as handle:
            json.dump({"time": time.time(), "sha256": digest, "source": ARCHIVE_URL}, handle)
    except OSError as exc:
        raise ElninoError("Cannot save the ElNino tools in data/elnino: %s" % exc) from exc
    finally:
        if staging and os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
    return {
        "ok": True,
        "message": "ElNino tools saved in data/elnino (%d files, %d bytes, SHA-256 %s)."
                   % (sum(len(files) for _b, _d, files in os.walk(folder)), extracted, digest[:16]),
        "dir": folder, "size": extracted, "sha256": digest, "verified": False,
        "supported": _supported(),
    }


# -- info ---------------------------------------------------------------------

def info():
    """State of the local ElNino tools and the public way to run ElNino."""
    folder = elnino_dir()
    downloaded = _downloaded(folder)
    marker = _read_marker()
    return {
        "ok": True,
        "repo": REPO,
        "repoUrl": REPO_URL,
        "page": PAGE_URL,
        "publicDns": PUBLIC_DNS,
        "supported": _supported(folder if downloaded else None),
        "downloaded": downloaded,
        "dir": folder,
        "size": _folder_size(folder) if downloaded else 0,
        "time": marker.get("time") or 0,
        "sha256": marker.get("sha256") or "",
        "files": list(REQUIRED_FILES),
        "elfldr": os.path.isfile(os.path.join(folder, "elfldr.elf")),
    }


# -- built-in host: DNS on port 53 and HTTPS on port 443 ----------------------

def _log(message):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), message)
    try:
        os.makedirs(elnino_dir(), exist_ok=True)
        with open(_flag("host.log"), "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def _log_tail(limit=MAX_LOG_BYTES):
    try:
        with open(_flag("host.log"), "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            raw = handle.read()
    except OSError:
        return ""
    return raw.decode("utf-8", "replace").strip()


def _read_name(data, offset):
    labels = []
    pos = offset
    end = None
    jumps = 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated name")
        length = data[pos]
        if length == 0:
            pos += 1
            break
        if (length & 0xC0) == 0xC0:
            if pos + 1 >= len(data):
                raise ValueError("truncated pointer")
            if end is None:
                end = pos + 2
            jumps += 1
            if jumps > 16:
                raise ValueError("compression loop")
            pos = ((length & 0x3F) << 8) | data[pos + 1]
            continue
        if length & 0xC0:
            raise ValueError("unsupported label")
        if pos + 1 + length > len(data):
            raise ValueError("truncated label")
        labels.append(data[pos + 1:pos + 1 + length].decode("ascii", "replace"))
        pos += length + 1
    return ".".join(labels), (end if end is not None else pos)


def _dns_build(qid, flags, qdcount, ancount, question, answer):
    header = struct.pack(">HHHHHH", qid, flags, qdcount, ancount, 0, 0)
    return header + question + (answer or b"")


def _dns_answer_a(qid, question, answer_ip):
    record = struct.pack(">HHHIH", 0xC00C, QTYPE_A, QCLASS_IN, 1, 4) + socket.inet_aton(answer_ip)
    return _dns_build(qid, RESPONSE_FLAGS, 1, 1, question, record)


def _default_forward(message):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.sendto(message, UPSTREAM_DNS)
            return sock.recvfrom(4096)[0]
    except OSError:
        return None


def dns_handle(message, ip, forward=None):
    """Answer one DNS query. Returns the response bytes, or None to ignore the query."""
    try:
        if len(message) < 12:
            return None
        qid, flags, qdcount = struct.unpack(">HHH", message[:6])
        if flags & 0x8000:
            return None
        if ((flags >> 11) & 0x0F) != 0:
            return None
        if qdcount != 1:
            return None
        name, end = _read_name(message, 12)
        if end + 4 > len(message):
            return None
        qtype, qclass = struct.unpack(">HH", message[end:end + 4])
        question = message[12:end + 4]
    except (ValueError, struct.error):
        return None
    if qclass != QCLASS_IN:
        return None
    domain = name.rstrip(".").lower()
    if HOST_MATCH in domain:
        try:
            _log("dns match %s -> %s" % (name, ip))
        except Exception:
            pass
        return _dns_answer_a(qid, question, ip)
    if any(token in domain for token in BLOCK_MATCHES):
        return _dns_build(qid, NXDOMAIN_FLAGS, 1, 0, question, b"")
    if forward is not None:
        reply = forward(message)
        if reply:
            return reply
    _log("dns miss %s" % name)
    return _dns_build(qid, NXDOMAIN_FLAGS, 1, 0, question, b"")


def resolve_path(root, pathname):
    """Map a request path from the PS5 browser to a file in the ElNino folder."""
    raw = urllib.parse.unquote(str(pathname or "/").split("?", 1)[0])
    stripped = re.sub(r"^/document/[^/]+/ps5", "/document/en/ps5", raw)
    candidates = []
    if stripped.startswith("/document/"):
        candidates.append(os.path.join(root, stripped.lstrip("/").replace("/", os.sep)))
        candidates.append(os.path.join(root, stripped[len("/document/"):].replace("/", os.sep)))
    else:
        candidates.append(os.path.join(root, stripped.lstrip("/").replace("/", os.sep)))
    short = re.sub(r"^/document/en/ps5(?=/|$)", "", stripped) or "/"
    candidates.append(os.path.join(root, short.lstrip("/").replace("/", os.sep)))
    real_root = os.path.realpath(root)
    for candidate in candidates:
        resolved = os.path.realpath(candidate)
        if resolved != real_root and not resolved.startswith(real_root + os.sep):
            continue
        if os.path.isfile(resolved):
            return resolved
        if os.path.isdir(resolved):
            index = os.path.join(resolved, "index.html")
            if os.path.isfile(index):
                return index
    return None


class _ElninoServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"


def _make_handler(root):
    real_root = os.path.realpath(root)

    class Handler(BaseHTTPRequestHandler):
        server_version = "ElNinoHost/" + __version__

        def log_message(self, fmt, *args):
            return

        def _send_file(self, head_only):
            file_path = resolve_path(real_root, self.path)
            if not file_path:
                _log("%s %s 404" % (self.command, self.path))
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", "9")
                self.end_headers()
                if not head_only:
                    self.wfile.write(b"not found")
                return
            try:
                stat = os.stat(file_path)
            except OSError:
                self.send_response(404)
                self.end_headers()
                return
            _log("%s %s 200 %s" % (self.command, self.path, os.path.relpath(file_path, real_root)))
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(stat.st_size))
            ext = os.path.splitext(file_path)[1].lower()
            self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
            self.end_headers()
            if head_only:
                return
            try:
                with open(file_path, "rb") as handle:
                    shutil.copyfileobj(handle, self.wfile)
            except OSError:
                pass

        def do_GET(self):
            self._send_file(False)

        def do_HEAD(self):
            self._send_file(True)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length > 0:
                try:
                    self.rfile.read(min(length, 65536))
                except OSError:
                    pass
            _log("POST %s %d" % (self.path, length))
            self.send_response(204)
            self.end_headers()

    return Handler


def host_status():
    with _host_lock:
        server = _host["server"]
        running = server is not None
        ip = _host["ip"] if running else ""
    ip = ip or autoloader.lan_ip()
    folder = elnino_dir()
    return {
        "ok": True,
        "running": running,
        "downloaded": _downloaded(folder),
        "lan_ip": ip,
        "dns_port": 53,
        "https_port": 443,
        "url": PAGE_URL,
        "publicDns": PUBLIC_DNS,
        "log": _log_tail(),
        "error": "",
    }


def host_start():
    """Start the ElNino host on this PC: DNS on port 53 and HTTPS on port 443."""
    folder = elnino_dir()
    if not _downloaded(folder):
        raise ElninoError("Download the ElNino tools first.")
    with _host_lock:
        if _host["server"] is not None:
            return host_status()
        ip = autoloader.lan_ip()
        if not ip:
            raise ElninoError("Cannot find this PC's address on the local network.")
        try:
            cert = os.path.join(folder, "certs", "localhost.pem")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert)
        except (OSError, ssl.SSLError) as exc:
            raise ElninoError("Cannot read the ElNino certificate: %s" % exc) from exc
        dns_sock = None
        try:
            dns_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if os.name != "nt":
                dns_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            dns_sock.bind(("0.0.0.0", 53))
            server = _ElninoServer(("0.0.0.0", 443), _make_handler(folder))
            server.socket = context.wrap_socket(server.socket, server_side=True)
        except OSError as exc:
            if dns_sock is not None:
                try:
                    dns_sock.close()
                except OSError:
                    pass
            try:
                server.server_close()  # type: ignore[has-type]
            except Exception:
                pass
            raise ElninoError(
                "Cannot start the ElNino host on ports 53 and 443 (%s). Another program may use them, "
                "or allow this app through the firewall and run it as administrator. You can also use "
                "the public ElNino DNS %s instead." % (exc, PUBLIC_DNS)
            ) from exc

        stop = threading.Event()

        def dns_loop():
            while not stop.is_set():
                try:
                    data, addr = dns_sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    reply = dns_handle(data, ip, _default_forward)
                except Exception as exc:
                    _log("dns error %s" % exc)
                    continue
                if reply:
                    try:
                        dns_sock.sendto(reply, addr)
                    except OSError:
                        pass

        dns_sock.settimeout(0.5)
        dns_thread = threading.Thread(target=dns_loop, name="elnino-dns", daemon=True)
        https_thread = threading.Thread(target=server.serve_forever, name="elnino-https", daemon=True)
        _host.update({"dns": dns_sock, "server": server, "threads": [dns_thread, https_thread], "ip": ip, "stop": stop})
        _log("host start ip=%s dns=53 https=443 root=%s" % (ip, folder))
        dns_thread.start()
        https_thread.start()
    return host_status()


def host_stop():
    with _host_lock:
        server = _host["server"]
        dns_sock = _host["dns"]
        stop = _host.get("stop")
        threads = _host["threads"]
        _host.update({"dns": None, "server": None, "threads": [], "ip": "", "stop": None})
    if stop is not None:
        stop.set()
    if server is not None:
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
    if dns_sock is not None:
        try:
            dns_sock.close()
        except OSError:
            pass
    for thread in threads:
        thread.join(timeout=1.0)
    if server is not None:
        _log("host stopped")
    return host_status()
