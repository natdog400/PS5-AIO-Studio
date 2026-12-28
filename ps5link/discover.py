"""Find a PS5 on the local network by its open service ports."""

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor

DEFAULT_PORTS = (
    ("ftp", "FTP server", 2121),
    ("elf", "ELF loader", 9021),
    ("installer", "PKG installer", 9090),
    ("klog", "Kernel log", 3232),
    ("web", "Web server", 8080),
    ("pldmgr", "Payload Manager", 8084),
)


def _probe(host, port, timeout):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((host, int(port))) == 0
    except OSError:
        return False
    finally:
        sock.close()


def local_ipv4s():
    """Return the IPv4 addresses of this PC on the local network."""
    ips = set()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # A UDP connect sends no packet. It only selects the outgoing network.
            sock.connect(("192.0.2.1", 9))
            ips.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(
        ip for ip in ips
        if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip != "0.0.0.0"
    )


def candidate_hosts(local_ips):
    """Every other address in the /24 network of each local address."""
    hosts = []
    seen = set()
    own = set(local_ips)
    for ip in local_ips:
        try:
            net = ipaddress.ip_network(ip + "/24", strict=False)
        except ValueError:
            continue
        for addr in net.hosts():
            text = str(addr)
            if text in own or text in seen:
                continue
            seen.add(text)
            hosts.append(text)
    return hosts


def scan(ports=None, hosts=None, timeout=0.35, workers=128):
    """Scan for consoles.

    Returns {"local": [...], "scanned": n, "hosts": [{"host", "services": [{id, label, port}]}]}.
    `hosts` overrides the local /24 scan (used by tests).
    """
    port_list = list(ports or DEFAULT_PORTS)
    local = local_ipv4s()
    targets = list(hosts)[:1024] if hosts is not None else candidate_hosts(local)
    result = {"local": local, "scanned": len(targets), "hosts": []}
    if not targets or not port_list:
        return result

    # Phase 1: the ports a running nexHEN almost always has open. Port 2323 is not
    # probed: a bare connect starts a `sh` process on the PS5.
    primary_ids = ("ftp", "elf", "installer")
    primary = [p for p in port_list if p[0] in primary_ids] or port_list[:3]
    rest = [p for p in port_list if p not in primary]

    hits = {}
    jobs = [(host, p) for host in targets for p in primary]
    with ThreadPoolExecutor(max_workers=max(4, min(workers, len(jobs)))) as pool:
        answers = pool.map(lambda job: _probe(job[0], job[1][2], timeout), jobs)
        for (host, p), ok in zip(jobs, answers):
            if ok:
                hits.setdefault(host, []).append(p)

    # Phase 2: the other ports, only for hosts that answered.
    if hits and rest:
        jobs2 = [(host, p) for host in hits for p in rest]
        with ThreadPoolExecutor(max_workers=max(4, min(workers, len(jobs2)))) as pool:
            answers = pool.map(lambda job: _probe(job[0], job[1][2], timeout), jobs2)
            for (host, p), ok in zip(jobs2, answers):
                if ok:
                    hits[host].append(p)

    found = []
    for host, services in hits.items():
        services.sort(key=lambda p: port_list.index(p))
        found.append({
            "host": host,
            "services": [{"id": p[0], "label": p[1], "port": p[2]} for p in services],
        })
    found.sort(key=lambda r: (-len(r["services"]), [int(x) for x in r["host"].split(".")]))
    result["hosts"] = found
    return result
