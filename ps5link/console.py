"""Check which PS5 network services are reachable."""

import socket
from concurrent.futures import ThreadPoolExecutor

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
        port = cfg.get(port_key) if isinstance(port_key, str) else port_key
        return {
            "id": service_id,
            "label": label,
            "port": int(port),
            "up": port_open(host, port),
        }

    with ThreadPoolExecutor(max_workers=len(SERVICES)) as pool:
        result["services"] = list(pool.map(check, SERVICES))
    return result
