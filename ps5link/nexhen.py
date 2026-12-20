"""Read and write nexHEN's settings files over FTP.

Paths and formats, from nexHEN's source (source/common/headers/globals.h and
source/common/source/payload.cpp):

  /data/nexHEN/config.ini    INI text. The [services] section holds
                             "elfldr = true", "ftpsrv = true", ... switches.
                             nexHEN reads it when it starts.
  /data/nexHEN/payloads.ini  One payload file name per line, in auto-load
                             order. "name.elf?autoload" starts it at boot.
  /data/nexHEN/payloads/     Payload files.
"""

import posixpath
import re

from . import ftpclient

HEN_DIR = "/data/nexHEN"
CONFIG_INI = HEN_DIR + "/config.ini"
PAYLOADS_INI = HEN_DIR + "/payloads.ini"
PAYLOAD_DIR = HEN_DIR + "/payloads"

SERVICES = (
    {"key": "elfldr", "label": "ELF loader", "port": 9021,
     "description": "Receives payloads over the network. Keep it on."},
    {"key": "ftpsrv", "label": "FTP server", "port": 2121,
     "description": "File access for the Store, Files, HEN settings and more."},
    {"key": "klogsrv", "label": "Kernel log server", "port": 3232,
     "description": "Live kernel log used by the Logs page."},
    {"key": "websrv", "label": "Web server", "port": 8080,
     "description": "Serves homebrew web apps on port 8080."},
    {"key": "shsrv", "label": "Shell server", "port": 2323,
     "description": "Needed by the Processes page to list and stop payloads."},
    {"key": "gdbsrv", "label": "GDB debug server", "port": 2159,
     "description": "Debug server for homebrew developers."},
    {"key": "rpcsrv", "label": "RPC server", "port": 8000,
     "description": "RPC server used by some tools."},
)
SERVICE_KEYS = tuple(item["key"] for item in SERVICES)

_SVC_LINE = re.compile(
    r"^(\s*)(@\w+\s+)?([A-Za-z0-9_]+)(\s*=\s*)(true|false|1|0|on|off)(\s*(?:[;#].*)?)$",
    re.IGNORECASE,
)
_PAYLOAD_EXTS = (".elf", ".self", ".bin")
_DEFAULT_HEADER = (
    "; One payload file name per line, in auto-load order.",
    "; Name?autoload starts that payload when the console boots.",
    "; Saved by Prospero Studio.",
)


class NexhenError(Exception):
    pass


# -- config.ini -------------------------------------------------------------

def parse_services(text):
    """Return {key: bool} for the plain keys in the [services] section."""
    values = {}
    section = ""
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section != "services" or not line or line[0] in ";#":
            continue
        match = _SVC_LINE.match(raw)
        if not match or (match.group(2) or "").strip():
            continue  # platform-specific keys like "@PS4 binsrv" are left alone
        values[match.group(3).lower()] = match.group(5).lower() in ("true", "1", "on")
    return values


def set_services(text, changes):
    """Return `text` with the [services] switches in `changes` updated."""
    lines = str(text or "").splitlines()
    found = set()
    section = ""
    last_services_line = None
    next_section_at = None
    for idx, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            if section == "services" and next_section_at is None:
                next_section_at = idx
            section = line[1:-1].strip().lower()
            continue
        if section != "services":
            continue
        if line and line[0] not in ";#":
            last_services_line = idx
        match = _SVC_LINE.match(raw)
        if not match or (match.group(2) or "").strip():
            continue
        key = match.group(3).lower()
        if key in changes:
            new_value = "true" if changes[key] else "false"
            lines[idx] = (
                match.group(1) + (match.group(2) or "") + match.group(3) + match.group(4)
                + new_value + (match.group(6) or "")
            )
            found.add(key)

    missing = [key for key in changes if key not in found]
    if missing:
        new_lines = ["%s = %s" % (key, "true" if changes[key] else "false") for key in missing]
        if last_services_line is not None:
            lines[last_services_line + 1:last_services_line + 1] = new_lines
        elif next_section_at is not None:
            lines[next_section_at:next_section_at] = new_lines
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append("[services]")
            lines.extend(new_lines)
    return "\n".join(lines) + "\n"


def _services_view(values):
    return [
        dict(item, enabled=bool(values.get(item["key"], False)), present=item["key"] in values)
        for item in SERVICES
    ]


def get_config(cfg):
    with ftpclient.PS5FTP(cfg) as client:
        text = client.read_text(CONFIG_INI, missing_ok=True)
    if text is None:
        raise NexhenError(
            "nexHEN's config.ini was not found at %s. Check that nexHEN is loaded on the PS5." % CONFIG_INI
        )
    return {"path": CONFIG_INI, "services": _services_view(parse_services(text))}


def save_services(cfg, changes):
    if not isinstance(changes, dict):
        raise NexhenError("The services list is not valid.")
    clean = {}
    for key, value in changes.items():
        if key not in SERVICE_KEYS:
            raise NexhenError("Unknown nexHEN service: %s" % str(key)[:40])
        clean[key] = bool(value)
    if not clean:
        raise NexhenError("No service changes were sent.")
    with ftpclient.PS5FTP(cfg) as client:
        text = client.read_text(CONFIG_INI, missing_ok=True)
        if text is None:
            raise NexhenError(
                "nexHEN's config.ini was not found at %s. Check that nexHEN is loaded on the PS5." % CONFIG_INI
            )
        new_text = set_services(text, clean)
        client.write_text(CONFIG_INI, new_text)
    return {"ok": True, "services": _services_view(parse_services(new_text))}


# -- payloads.ini -----------------------------------------------------------

def autoload_option(options):
    """Same rules as nexHEN's autoload_option(): options are split on & or ;."""
    autoload = False
    for part in re.split(r"[&;]", str(options or "")):
        name, _sep, value = part.partition("=")
        name = name.lower()
        value = value.lower()
        if name == "autoload":
            autoload = value == "" or value in ("1", "true", "yes", "on", "enable", "enabled")
    return autoload


def parse_payloads(text):
    """Return [{"name", "autoload"}] in file order."""
    entries = []
    index = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        autoload = False
        if "?" in line:
            head, options = line.split("?", 1)
            autoload = autoload_option(options)
            line = head.strip()
        if not line or line != posixpath.basename(line) or "\\" in line or ".." in line:
            continue
        if line in index:
            entries[index[line]]["autoload"] = entries[index[line]]["autoload"] or autoload
            continue
        index[line] = len(entries)
        entries.append({"name": line, "autoload": autoload})
    return entries


def _header_from(text):
    comments = [line for line in str(text or "").splitlines() if line.strip().startswith((";", "#"))]
    return comments[:20] if comments else list(_DEFAULT_HEADER)


def dump_payloads(entries, old_text=None):
    lines = _header_from(old_text)
    if lines and lines[-1].strip():
        lines.append("")
    for entry in entries:
        lines.append(entry["name"] + ("?autoload" if entry.get("autoload") else ""))
    return "\n".join(lines).rstrip() + "\n"


def list_payloads(cfg):
    with ftpclient.PS5FTP(cfg) as client:
        ini_text = client.read_text(PAYLOADS_INI, missing_ok=True)
        try:
            files = client.listdir(PAYLOAD_DIR)
        except ftpclient.FTPError:
            files = []  # the payloads folder may not exist yet
    available = {}
    for item in files:
        name = item["name"]
        if not item["dir"] and name.lower().endswith(_PAYLOAD_EXTS):
            available[name] = item

    entries = []
    seen = set()
    for entry in parse_payloads(ini_text):
        name = entry["name"]
        seen.add(name)
        found = available.get(name)
        entries.append({
            "name": name,
            "autoload": entry["autoload"],
            "listed": True,
            "present": found is not None,
            "size": found["size"] if found else 0,
        })
    for name in sorted(available, key=str.lower):
        if name not in seen:
            entries.append({
                "name": name,
                "autoload": False,
                "listed": False,
                "present": True,
                "size": available[name]["size"],
            })
    return {"path": PAYLOADS_INI, "dir": PAYLOAD_DIR, "entries": entries, "files": len(available)}


def save_payloads(cfg, raw_entries):
    if not isinstance(raw_entries, list):
        raise NexhenError("The payload list is not valid.")
    with ftpclient.PS5FTP(cfg) as client:
        old_text = client.read_text(PAYLOADS_INI, missing_ok=True)
        known = {entry["name"] for entry in parse_payloads(old_text)}
        entries = []
        seen = set()
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or "").strip()
            if (
                not name or name != posixpath.basename(name) or "/" in name or "\\" in name
                or ".." in name or "?" in name or len(name) > 200 or any(ord(ch) < 32 for ch in name)
            ):
                raise NexhenError("Invalid payload name: %s" % name[:60])
            if not name.lower().endswith(_PAYLOAD_EXTS) and name not in known:
                raise NexhenError("Not a payload file: %s" % name[:60])
            if name in seen:
                continue
            seen.add(name)
            entries.append({"name": name, "autoload": bool(raw.get("autoload"))})
        client.write_text(PAYLOADS_INI, dump_payloads(entries, old_text))
    return {"ok": True, "entries": entries}
