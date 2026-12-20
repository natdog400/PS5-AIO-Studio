"""Send ELF payloads to the PS5 ELF loader (nexHEN default: port 9021)."""

import socket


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
