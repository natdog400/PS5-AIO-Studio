"""Auto-detect which HEN runs on the PS5, so settings are only edited for that HEN.

nexHEN is the only HEN with a settings editor now. etaHEN and OnionHEN are
detected and shown, but stay read-only until the console runs that HEN.
"""

import os

from . import ftpclient, payloads, services, settings

HENS = (
    {"id": "nexhen", "label": "nexHEN", "config": "/data/nexHEN/config.ini"},
    {"id": "etahen", "label": "etaHEN", "config": "/data/etaHEN/config.ini"},
    {
        "id": "onionhen", "label": "OnionHEN", "config": "/data/OnionHEN/config.ini",
        "alt": ["/data/onionHEN/config.ini", "/user/data/OnionHEN/config.ini"],
    },
)
SUPPORTED = ("nexhen",)
NEXHEN_PAYLOAD = "nexHEN-PS5.elf"


class HensError(Exception):
    pass


def _match_running(label):
    low = str(label or "").lower().replace(" ", "")
    for item in HENS:
        if item["id"] in low or item["label"].lower().replace(" ", "") == low:
            return item["id"]
    return ""


def running_hen_ids(labels):
    out = []
    for label in labels or []:
        found = _match_running(label)
        if found and found not in out:
            out.append(found)
    return out


def detect(cfg):
    """Return which HEN processes run and which HEN config files exist over FTP."""
    payload_data = services.detect_payloads(cfg)
    running_labels = payload_data.get("hen") or []
    running_ids = running_hen_ids(running_labels)
    ftp_error = ""
    configs = {}
    try:
        with ftpclient.PS5FTP(cfg, timeout=5) as client:
            for item in HENS:
                found = False
                found_path = item["config"]
                for path in [item["config"]] + list(item.get("alt") or []):
                    try:
                        text = client.read_text(path, missing_ok=True, limit=16)
                    except ftpclient.FTPError:
                        text = None
                    if text is not None:
                        found = True
                        found_path = path
                        break
                configs[item["id"]] = (found, found_path)
    except ftpclient.FTPError as exc:
        ftp_error = str(exc)

    detected = []
    for item in HENS:
        if ftp_error:
            config, path = None, item["config"]
        else:
            config, path = configs.get(item["id"], (False, item["config"]))
        detected.append({
            "id": item["id"],
            "label": item["label"],
            "running": item["id"] in running_ids,
            "config": config,
            "path": path,
            "supported": item["id"] in SUPPORTED,
        })
    return {
        "ok": True,
        "running": running_labels,
        "running_ids": running_ids,
        "detected": detected,
        "supported": list(SUPPORTED),
        "shell_ok": bool(payload_data.get("ok")),
        "shell_error": payload_data.get("error") or "",
        "ftp_error": ftp_error,
        "restart_file": NEXHEN_PAYLOAD,
        "restart_ready": bool(_nexhen_payload_path()),
    }


def _nexhen_payload_path():
    """Find nexHEN-PS5.elf in the PC payload library (name match ignores case)."""
    try:
        names = os.listdir(settings.LIB_DIR)
    except OSError:
        return ""
    for name in sorted(names):
        if name.lower() == NEXHEN_PAYLOAD.lower():
            path = os.path.join(settings.LIB_DIR, name)
            if os.path.isfile(path):
                return path
    return ""


def restart(cfg):
    """Restart the running nexHEN from the PC.

    nexHEN has no network restart command: its ACTION IPC (Restart Daemon,
    Reload ShellUI) listens on the console loopback only. Its own reload path
    is sending nexHEN-PS5.elf to the ELF loader again: the new load replaces
    the running daemon and keeps ShellUI and the running services (nexHEN
    restarts ShellUI only when its ShellUI part stops answering). etaHEN
    and OnionHEN have no known reload path from the PC, so they are refused.
    """
    payload_data = services.detect_payloads(cfg)
    if not payload_data.get("ok"):
        raise HensError(
            "Cannot read the running processes from the PS5, so the running HEN is not known. "
            + (payload_data.get("error") or "")
        )
    ids = running_hen_ids(payload_data.get("hen") or [])
    other = next((i for i in ids if i != "nexhen"), "")
    if other:
        label = next((item["label"] for item in HENS if item["id"] == other), other)
        raise HensError(
            "%s is running now. Only nexHEN, running alone, can be restarted from the PC. "
            "Use the toolbox on the PS5 for %s." % (label, label)
        )
    if not ids:
        raise HensError("No running HEN was found on the PS5. Load nexHEN first, then try again.")
    path = _nexhen_payload_path()
    if not path:
        raise HensError(
            "%s is not in the PC payload library (data/payloads). Add it on the Payloads page first."
            % NEXHEN_PAYLOAD
        )
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as exc:
        raise HensError("Cannot read %s: %s" % (os.path.basename(path), exc))
    if not data:
        raise HensError("%s is empty. It was not sent." % os.path.basename(path))
    try:
        payloads.send(cfg, data)
    except payloads.PayloadError as exc:
        raise HensError(str(exc)) from exc
    name = os.path.basename(path)
    return {
        "ok": True,
        "hen": "nexhen",
        "name": name,
        "size": len(data),
        "message": (
            "Restart sent to nexHEN (%s, %d bytes). nexHEN replaces its daemon and keeps ShellUI "
            "and its services on. Wait about 30 seconds, then press Refresh." % (name, len(data))
        ),
    }


def active_offender(cfg):
    """Return the label of a different running HEN when nexHEN is not running.

    Returns "" when nexHEN runs, no HEN is seen, or the shell server is off.
    """
    payload_data = services.detect_payloads(cfg)
    if not payload_data.get("ok"):
        return ""
    ids = running_hen_ids(payload_data.get("hen") or [])
    if ids and "nexhen" not in ids:
        for item in HENS:
            if item["id"] == ids[0]:
                return item["label"]
        return ids[0]
    return ""
