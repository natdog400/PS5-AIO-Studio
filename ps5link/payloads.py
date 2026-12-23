"""Send ELF payloads to the PS5 ELF loader (nexHEN default: port 9021)."""

import posixpath
import socket

from . import ftpclient

REMOTE_DIR = "/data/nexHEN/payloads"
REMOTE_EXTS = (".elf", ".self", ".bin")
REMOTE_MAX_BYTES = 256 * 1024 * 1024


class PayloadError(Exception):
    pass


def send(cfg, data):
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise PayloadError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    port = int(cfg.get("elf_port") or 9021)
    if not data:
        raise PayloadError("The payload file is empty.")
    try:
        with socket.create_connection((host, port), timeout=10) as sock:
            sock.sendall(data)
            try:
                sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            sock.settimeout(0.5)
            try:
                sock.recv(64)
            except OSError:
                pass
    except OSError as exc:
        raise PayloadError(
            "Cannot send the payload to %s:%s. Check that the PS5 is on and that the ELF loader "
            "is on in nexHEN (port 9021). [%s]" % (host, port, exc)
        ) from exc


def start_saved(cfg, name):
    """Read a payload from /data/nexHEN/payloads on the PS5 and send it to the ELF loader."""
    name = str(name or "").strip()
    if (
        not name or name != posixpath.basename(name) or "/" in name or "\\" in name
        or ".." in name or "\x00" in name or len(name) > 200
    ):
        raise PayloadError("Pick a payload file name from /data/nexHEN/payloads.")
    if not name.lower().endswith(REMOTE_EXTS):
        raise PayloadError("Only .elf, .self and .bin files from /data/nexHEN/payloads can be started.")
    remote = REMOTE_DIR + "/" + name
    with ftpclient.PS5FTP(cfg) as client:
        try:
            entries = client.listdir(REMOTE_DIR)
        except ftpclient.FTPError as exc:
            raise PayloadError(
                "Cannot read /data/nexHEN/payloads on the PS5. Check that FTP is on in nexHEN. %s" % exc
            ) from exc
        entry = next((e for e in entries if not e.get("dir") and e.get("name") == name), None)
        if entry is None:
            raise PayloadError("%s is not in /data/nexHEN/payloads on the PS5." % name)
        size = int(entry.get("size") or 0)
        if size <= 0:
            raise PayloadError("%s is empty. It was not sent." % name)
        if size > REMOTE_MAX_BYTES:
            raise PayloadError(
                "%s is larger than 256 MB. Start it from the PS5 or copy it to your library first." % name
            )
        data = client.download_bytes(remote, limit=REMOTE_MAX_BYTES)
    if not data:
        raise PayloadError("%s is empty. It was not sent." % name)
    send(cfg, data)
    return {"name": name, "size": len(data), "path": remote}
