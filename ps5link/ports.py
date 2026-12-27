"""Find the FTP port of the PS5 when the user does not know it.

The app assumes port 2121 (nexHEN ftpsrv). etaHEN's built-in FTP uses 1337,
and the OnionHEN FTP plugin also defaults to 1337. This module tries the
saved port, then 2121, then 1337, and checks each open port with a real FTP
login and a folder list.
"""

from . import console, ftpclient

DEFAULT_PORTS = (2121, 1337)
CONNECT_TIMEOUT = 0.6
LOGIN_TIMEOUT = 5
FTP_PORT_HINTS = {
    2121: "nexHEN default",
    1337: "etaHEN / OnionHEN FTP plugin default",
}


class PortsError(Exception):
    pass


def _valid_port(value):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return 0
    return port if 1 <= port <= 65535 else 0


def describe_port(port):
    """Short hint for a known FTP port, or 'custom port'."""
    hint = FTP_PORT_HINTS.get(_valid_port(port))
    return hint or "custom port"


def candidate_ports(cfg, ports=None):
    """Ports to try: the given list, or saved port then 2121 then 1337."""
    if ports is not None:
        raw = list(ports)
    else:
        raw = [_valid_port((cfg or {}).get("ftp_port"))] + list(DEFAULT_PORTS)
    out = []
    for item in raw:
        port = _valid_port(item)
        if port and port not in out:
            out.append(port)
    return out


def find_ftp(cfg, ports=None):
    """Find an FTP port with a working login. Returns {ok, found, port, tried, message}."""
    cfg = cfg or {}
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise PortsError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    candidates = candidate_ports(cfg, ports)
    if not candidates:
        raise PortsError("No valid FTP port was given to try.")
    tried = []
    for port in candidates:
        if not console.port_open(host, port, timeout=CONNECT_TIMEOUT):
            tried.append({"port": port, "ok": False, "error": "The port is closed."})
            continue
        test_cfg = dict(cfg)
        test_cfg["ftp_port"] = port
        try:
            with ftpclient.PS5FTP(test_cfg, timeout=LOGIN_TIMEOUT) as client:
                client.listdir("/")
        except ftpclient.FTPError as exc:
            tried.append({"port": port, "ok": False, "error": str(exc)[:240]})
            continue
        except OSError as exc:
            tried.append({"port": port, "ok": False, "error": str(exc)[:240]})
            continue
        tried.append({"port": port, "ok": True, "error": ""})
        return {
            "ok": True,
            "found": True,
            "port": port,
            "tried": tried,
            "message": "FTP server found on port %d (%s)." % (port, describe_port(port)),
        }
    listed = ", ".join(str(item["port"]) for item in tried)
    return {
        "ok": True,
        "found": False,
        "port": 0,
        "tried": tried,
        "message": (
            "No FTP server answered on port %s. Start FTP on the PS5 (nexHEN ftpsrv: 2121, "
            "etaHEN: 1337, OnionHEN FTP plugin: 1337), then try again." % (listed or "-")
        ),
    }
