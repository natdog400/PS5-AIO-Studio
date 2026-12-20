"""Local settings and folder paths for Prospero Studio."""

import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("PROSPERO_STUDIO_DATA") or os.path.join(ROOT, "data")
LIB_DIR = os.path.join(DATA_DIR, "payloads")
TMP_DIR = os.path.join(DATA_DIR, "tmp")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
AUTOLOADER_DIR = os.path.join(DATA_DIR, "autoloader")
APPS_DIR = os.path.join(DATA_DIR, "apps")
DUMPS_DIR = os.path.join(DATA_DIR, "dumps")

DEFAULTS = {
    "host": "",
    "ftp_port": 2121,
    "elf_port": 9021,
    "pkg_port": 9090,
    "sh_port": 2323,
    "klog_port": 3232,
    "ftp_user": "anonymous",
    "ftp_pass": "anonymous",
}

PORT_KEYS = (
    ("ftp_port", "FTP port"),
    ("elf_port", "ELF loader port"),
    ("pkg_port", "PKG installer port"),
    ("sh_port", "Shell server port"),
    ("klog_port", "Kernel log port"),
)


def ensure_dirs():
    for path in (DATA_DIR, LIB_DIR, TMP_DIR, CACHE_DIR, BACKUP_DIR, AUTOLOADER_DIR, APPS_DIR, DUMPS_DIR):
        os.makedirs(path, exist_ok=True)


def load():
    ensure_dirs()
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = None
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                cfg[key] = raw[key]
    cfg["host"] = str(cfg["host"]).strip()
    for key, _label in PORT_KEYS:
        try:
            cfg[key] = int(cfg[key])
        except (TypeError, ValueError):
            cfg[key] = DEFAULTS[key]
    cfg["ftp_user"] = str(cfg["ftp_user"])
    cfg["ftp_pass"] = str(cfg["ftp_pass"])
    return cfg


def save(raw):
    """Validate and save settings. Raises ValueError for bad input."""
    if not isinstance(raw, dict):
        raise ValueError("Settings must be a JSON object.")
    cfg = load()
    host = str(raw.get("host", cfg["host"])).strip()
    if len(host) > 255 or any(ch.isspace() for ch in host):
        raise ValueError("The PS5 address is not valid.")
    cfg["host"] = host
    for key, label in PORT_KEYS:
        try:
            port = int(raw.get(key, cfg[key]))
        except (TypeError, ValueError):
            raise ValueError("%s must be a number." % label)
        if not 1 <= port <= 65535:
            raise ValueError("%s must be between 1 and 65535." % label)
        cfg[key] = port
    user = str(raw.get("ftp_user", cfg["ftp_user"])).strip()[:64]
    cfg["ftp_user"] = user or "anonymous"
    cfg["ftp_pass"] = str(raw.get("ftp_pass", cfg["ftp_pass"]))[:128]
    ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CONFIG_PATH)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return cfg
