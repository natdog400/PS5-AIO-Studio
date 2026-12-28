"""Check which PS5 network services are reachable."""

import socket
from concurrent.futures import ThreadPoolExecutor

from . import shell

# (id, label, port key or fixed port)
SERVICES = (
    ("ftp", "FTP server", "ftp_port"),
    ("elf", "ELF loader", "elf_port"),
    ("installer", "PKG installer", "pkg_port"),
    ("sh", "Shell server", "sh_port"),
    ("klog", "Kernel log", "klog_port"),
    ("web", "Web server", 8080),
)


def port_open(host, port, timeout=0.8):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as sock:
            return True
    except (OSError, ValueError):
        return False


def probe(cfg):
    host = str(cfg.get("host") or "").strip()
    result = {"host": host, "services": []}
    if not host:
        return result

    def check(service):
        service_id, label, port_key = service
        port = int(cfg.get(port_key) if isinstance(port_key, str) else port_key)
        row = {"id": service_id, "label": label, "port": port, "up": False}
        if service_id == "sh":
            # Do not bare-probe port 2323 (see shell.status): one `sh` process per
            # bare connect on nexHEN. Use the last real shell answer.
            seen = shell.status(cfg)
            row["up"] = seen["up"] is True
            row["checked"] = seen["known"]
            row["lastError"] = seen["error"]
            return row
        row["up"] = port_open(host, port)
        return row

    with ThreadPoolExecutor(max_workers=len(SERVICES)) as pool:
        result["services"] = list(pool.map(check, SERVICES))
    return result
