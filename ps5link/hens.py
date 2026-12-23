"""Auto-detect which HEN runs on the PS5, so settings are only edited for that HEN.

nexHEN is the only HEN with a settings editor now. etaHEN and OnionHEN are
detected and shown, but stay read-only until the console runs that HEN.
"""

from . import ftpclient, services

HENS = (
    {"id": "nexhen", "label": "nexHEN", "config": "/data/nexHEN/config.ini"},
    {"id": "etahen", "label": "etaHEN", "config": "/data/etaHEN/config.ini"},
    {
        "id": "onionhen", "label": "OnionHEN", "config": "/data/OnionHEN/config.ini",
        "alt": ["/data/onionHEN/config.ini", "/user/data/OnionHEN/config.ini"],
    },
)
SUPPORTED = ("nexhen",)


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
