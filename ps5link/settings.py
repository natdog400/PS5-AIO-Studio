"""Local settings and folder paths for PS5-AIO-Studio."""

import json
import os
import sys
import tempfile

FROZEN = bool(getattr(sys, "frozen", False))
# In the .exe, the bundled files (web/, catalog.json, ...) are in the PyInstaller folder.
ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _default_data_dir():
    """Project folder data/ when run from source; data/ next to the .exe when frozen."""
    if not FROZEN:
        return os.path.join(ROOT, "data")
    folder = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data")
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, ".write-test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(probe)
        return folder
    except OSError:
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        new = os.path.join(local, "PS5-AIO-Studio", "data")
        old = os.path.join(local, "Prospero Studio", "data")
        if not os.path.isdir(new) and os.path.isdir(old):
            return old
        return new


# PS5_AIO_STUDIO_DATA wins; PROSPERO_STUDIO_DATA still works for older setups.
DATA_DIR = (
    os.environ.get("PS5_AIO_STUDIO_DATA")
    or os.environ.get("PROSPERO_STUDIO_DATA")
    or _default_data_dir()
)
LIB_DIR = os.path.join(DATA_DIR, "payloads")
TMP_DIR = os.path.join(DATA_DIR, "tmp")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
AUTOLOADER_DIR = os.path.join(DATA_DIR, "autoloader")
APPS_DIR = os.path.join(DATA_DIR, "apps")
DUMPS_DIR = os.path.join(DATA_DIR, "dumps")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
SAVES_DIR = os.path.join(DATA_DIR, "saves")

DEFAULTS = {
    "host": "",
    "ftp_port": 2121,
    "elf_port": 9021,
    "pkg_port": 9090,
    "sh_port": 2323,
    "klog_port": 3232,
    "ftp_user": "anonymous",
    "ftp_pass": "anonymous",
    "keep_app_backup": True,
    "auto_update_apps": False,
    "auto_update_app": False,
    "check_updates_startup": True,
    "github_token": "",
    "store_betas": False,
    "autoload_package": True,
    "shellwatch_auto_restart": False,
    "consoles": [],
}

BOOL_KEYS = ("keep_app_backup", "auto_update_apps", "auto_update_app", "check_updates_startup", "store_betas", "autoload_package", "shellwatch_auto_restart")
CONSOLE_MAX = 12

def clean_consoles(raw):
    """Keep a short list of named console profiles: [{name, host}]."""
    if not isinstance(raw, list):
        return []
    out = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        host = str(item.get("host") or "").strip()
        if not host or len(host) > 255 or any(ch.isspace() for ch in host):
            continue
        if host.lower() in seen:
            continue
        name = str(item.get("name") or "").strip()[:40] or host
        seen.add(host.lower())
        out.append({"name": name, "host": host})
        if len(out) >= CONSOLE_MAX:
            break
    return out

PORT_KEYS = (
    ("ftp_port", "FTP port"),
    ("elf_port", "ELF loader port"),
    ("pkg_port", "PKG installer port"),
    ("sh_port", "Shell server port"),
    ("klog_port", "Kernel log port"),
)


def _as_bool(value, default):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "on", "yes"):
        return True
    if text in ("0", "false", "off", "no", ""):
        return False
    return default


def ensure_dirs():
    for path in (DATA_DIR, LIB_DIR, TMP_DIR, CACHE_DIR, BACKUP_DIR, AUTOLOADER_DIR, APPS_DIR, DUMPS_DIR, LOGS_DIR, SAVES_DIR):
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
    cfg["github_token"] = str(cfg.get("github_token") or "").strip()[:200]
    for key in BOOL_KEYS:
        cfg[key] = _as_bool(cfg.get(key), DEFAULTS[key])
    cfg["consoles"] = clean_consoles(raw.get("consoles") if isinstance(raw, dict) else [])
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
    cfg["github_token"] = str(raw.get("github_token", cfg["github_token"])).strip()[:200]
    for key in BOOL_KEYS:
        if key in raw:
            cfg[key] = _as_bool(raw[key], cfg[key])
    if "consoles" in raw:
        cfg["consoles"] = clean_consoles(raw["consoles"])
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


EXPORT_KIND = "ps5-aio-studio-settings"
EXPORT_KEYS = (
    "host", "ftp_port", "elf_port", "pkg_port", "sh_port", "klog_port",
    "ftp_user", "ftp_pass", "keep_app_backup", "auto_update_apps", "auto_update_app",
    "check_updates_startup", "store_betas", "autoload_package", "shellwatch_auto_restart", "consoles",
)


def export_settings():
    """Settings for a file the user can move to another PC. The GitHub token stays out."""
    cfg = load()
    return {
        "kind": EXPORT_KIND,
        "version": 1,
        "app": "PS5-AIO-Studio",
        "settings": {key: cfg.get(key) for key in EXPORT_KEYS},
    }


def import_settings(payload):
    """Load settings from an export file. The saved GitHub token stays as it is."""
    if not isinstance(payload, dict) or payload.get("kind") != EXPORT_KIND:
        raise ValueError("This file is not a PS5-AIO-Studio settings file.")
    if payload.get("version") != 1 or not isinstance(payload.get("settings"), dict):
        raise ValueError("This settings file has an unknown format.")
    raw = {key: value for key, value in payload["settings"].items() if key in EXPORT_KEYS}
    if not raw:
        raise ValueError("This settings file has no settings.")
    return save(raw)
