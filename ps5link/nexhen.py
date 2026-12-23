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
PLUGINS_INI = HEN_DIR + "/plugins.ini"
PLUGINS_DIR = HEN_DIR + "/plugins"
_PLUGIN_EXTS = (".prx", ".sprx", ".elf", ".self")
_PLUGIN_SECTION_RE = re.compile(r"^[A-Za-z0-9_]{1,40}$")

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


# -- config.ini options (overlay, fan, general) ------------------------------

_OPTION_DEFAULTS = {
    "overlay": {
        "enable": False, "fps": False, "frame_time": True, "fps_min": True,
        "fps_average": True, "uptime": True, "runtime": False, "cpu_freq": False,
        "cpu_average": False, "threads": False, "ram": False, "vram": False,
        "ram_size": True, "vram_size": True, "ram_percent": True, "vram_percent": True,
        "ip": False, "fan": False, "background": False,
    },
    "temperatures": {"cpu": False, "soc": False, "fahrenheit": False},
    "position": {"bottom": False, "center": False, "right": False},
    "general": {
        "mounts.external": False, "disc.close_player": False, "disc.eject": False,
        "pkg.delete_after": False,
    },
    "home_screen": {"show_title_ids": False, "dev_panel": False},
}
_OPTION_SECTIONS = (
    ("overlay", "overlay"),
    ("temperatures", "overlay.temperatures"),
    ("position", "overlay.position"),
    ("general", "general"),
    ("home_screen", "general.home_screen"),
)
_OPTION_INTS = {
    "text_size": ("overlay.layout", "text_size", 0, 2, 1),
    "fan_target": ("general", "fan.target", 0, 100, 0),
    "cheats_source": ("general", "cheats.source", 0, 2, 0),
}
_DATETIME_KEYS = {
    "source": ("general", "datetime.source", 0, 1, 0),
    "auto": ("general", "datetime.auto", 0, 1, 0),
}
_INI_KV = re.compile(r"^(\s*)([A-Za-z0-9_.]+)(\s*=\s*)(.*?)(\s*)$")


def _ini_parse(text):
    data = {}
    section = ""
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            data.setdefault(section, {})
            continue
        if not section:
            continue
        match = _INI_KV.match(raw)
        if not match:
            continue
        value = re.split(r"\s+[;#]", match.group(4).strip(), maxsplit=1)[0].strip()
        data.setdefault(section, {})[match.group(2).lower()] = value
    return data


def _ini_value_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _set_ini(text, changes):
    """Return INI text with {section: {key: value}} updated; comments stay."""
    lines = str(text or "").splitlines()
    for section, values in changes.items():
        section_low = section.lower()
        for key, value in values.items():
            key_low = key.lower()
            value_text = _ini_value_text(value)
            start = None
            end = None
            for idx, raw in enumerate(lines):
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    name = line[1:-1].strip().lower()
                    if start is not None:
                        end = idx
                        break
                    if name == section_low:
                        start = idx
            if start is None:
                if lines and lines[-1].strip():
                    lines.append("")
                lines.append("[%s]" % section)
                lines.append("%s = %s" % (key, value_text))
                continue
            if end is None:
                end = len(lines)
            found = None
            last_kv = None
            for idx in range(start + 1, end):
                raw = lines[idx]
                line = raw.strip()
                if not line or line[0] in ";#":
                    continue
                match = _INI_KV.match(raw)
                if not match:
                    continue
                last_kv = idx
                if match.group(2).lower() == key_low:
                    found = idx
                    break
            if found is not None:
                match = _INI_KV.match(lines[found])
                lines[found] = "%s%s%s%s" % (match.group(1), match.group(2), match.group(3), value_text)
            else:
                insert_at = (last_kv + 1) if last_kv is not None else (start + 1)
                lines.insert(insert_at, "%s = %s" % (key, value_text))
    return "\n".join(lines) + "\n"


def _bool_raw(raw, default=False):
    text = str(raw).strip().lower() if raw is not None else ""
    if text in ("true", "1", "on", "yes"):
        return True
    if text in ("false", "0", "off", "no"):
        return False
    return default


def _int_raw(raw, default, lo, hi):
    try:
        number = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return number if lo <= number <= hi else default


def _coerce_bool(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "on", "yes"):
        return True
    if text in ("false", "0", "off", "no"):
        return False
    raise NexhenError("%s must be true or false." % label)


def _coerce_int(value, label, lo, hi):
    if isinstance(value, bool):
        raise NexhenError("%s must be a whole number." % label)
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise NexhenError("%s must be a whole number." % label)
    if not lo <= number <= hi:
        raise NexhenError("%s must be between %d and %d." % (label, lo, hi))
    return number


def _options_from_text(text):
    parsed = _ini_parse(text)
    out = {}
    for group, section in _OPTION_SECTIONS:
        values = parsed.get(section, {})
        out[group] = {
            key: _bool_raw(values.get(key.lower()), default)
            for key, default in _OPTION_DEFAULTS[group].items()
        }
    for name, (section, key, lo, hi, default) in _OPTION_INTS.items():
        out[name] = _int_raw(parsed.get(section, {}).get(key.lower()), default, lo, hi)
    out["datetime"] = {
        name: _int_raw(parsed.get(section, {}).get(key.lower()), default, lo, hi)
        for name, (section, key, lo, hi, default) in _DATETIME_KEYS.items()
    }
    return out


def get_options(cfg):
    with ftpclient.PS5FTP(cfg) as client:
        text = client.read_text(CONFIG_INI, missing_ok=True)
    if text is None:
        raise NexhenError(
            "nexHEN's config.ini was not found at %s. Check that nexHEN is loaded on the PS5." % CONFIG_INI
        )
    return {"path": CONFIG_INI, "options": _options_from_text(text)}


def save_options(cfg, body):
    if not isinstance(body, dict):
        raise NexhenError("The nexHEN settings are not valid.")
    allowed = {"overlay", "temperatures", "position", "general", "home_screen",
               "text_size", "fan_target", "cheats_source", "datetime"}
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise NexhenError("Unknown nexHEN setting: %s" % unknown[0][:40])
    with ftpclient.PS5FTP(cfg) as client:
        text = client.read_text(CONFIG_INI, missing_ok=True)
        if text is None:
            raise NexhenError(
                "nexHEN's config.ini was not found at %s. Check that nexHEN is loaded on the PS5." % CONFIG_INI
            )
        if not body:
            raise NexhenError("No nexHEN setting changes were sent.")
        original = _options_from_text(text)
        current = _options_from_text(text)
        changes = {}

        def put(section, key, value):
            changes.setdefault(section, {})[key] = value

        for group, section in _OPTION_SECTIONS:
            if group not in body:
                continue
            raw = body[group]
            if not isinstance(raw, dict):
                raise NexhenError("%s must be a group of settings." % group)
            keys = set(_OPTION_DEFAULTS[group])
            extra = sorted(set(raw) - keys)
            if extra:
                raise NexhenError("Unknown %s setting: %s" % (group, extra[0][:40]))
            for key, value in raw.items():
                bool_value = _coerce_bool(value, "%s.%s" % (group, key))
                if group == "position":
                    current["position"][key] = bool_value
                elif bool(original[group].get(key)) != bool_value:
                    put(section, key, bool_value)
        if "position" in body:
            if current["position"].get("center") and current["position"].get("right"):
                raise NexhenError("Overlay position cannot be both center and right. Pick left, center or right.")
            for key in ("bottom", "center", "right"):
                if bool(original["position"].get(key)) != bool(current["position"].get(key)):
                    put("overlay.position", key, current["position"][key])
        for name, (_section, _key, lo, hi, _default) in _OPTION_INTS.items():
            if name in body:
                number = _coerce_int(body[name], name.replace("_", "."), lo, hi)
                if original.get(name) != number:
                    put(_section, _key, number)
        if "datetime" in body:
            raw = body["datetime"]
            if not isinstance(raw, dict):
                raise NexhenError("datetime must be a group of settings.")
            extra = sorted(set(raw) - set(_DATETIME_KEYS))
            if extra:
                raise NexhenError("Unknown datetime setting: %s" % extra[0][:40])
            for name, value in raw.items():
                section, key, lo, hi, _default = _DATETIME_KEYS[name]
                number = _coerce_int(value, "datetime.%s" % name, lo, hi)
                if original["datetime"].get(name) != number:
                    put(section, key, number)
        if not changes:
            return {
                "ok": True, "path": CONFIG_INI, "options": original, "changed": False,
                "message": "No nexHEN setting changes to save.",
            }
        new_text = _set_ini(text, changes)
        client.write_text(CONFIG_INI, new_text)
    return {"ok": True, "path": CONFIG_INI, "options": _options_from_text(new_text), "changed": True}


# -- plugins.ini and /data/nexHEN/plugins ------------------------------------

def _plugin_section(value):
    text = str(value or "").strip()
    if not text or not _PLUGIN_SECTION_RE.match(text):
        raise NexhenError("Plugin section must be DEFAULT or a title ID like CUSA00001.")
    return "DEFAULT" if text.upper() == "DEFAULT" else text.upper()


def _plugin_path(value):
    raw = str(value or "").strip()
    if not raw or len(raw) > 300 or "\x00" in raw or "\\" in raw or "?" in raw:
        raise NexhenError("That plugin path is not valid.")
    if not raw.startswith("/") or any(part == ".." for part in raw.split("/")):
        raise NexhenError("Plugin paths must be full PS5 paths, like /data/nexHEN/plugins/name.prx.")
    target = posixpath.normpath(raw)
    if not target.lower().endswith(_PLUGIN_EXTS):
        raise NexhenError("Plugin files end in .prx, .sprx, .elf or .self.")
    return target


def parse_plugins(text):
    entries = []
    section = ""
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("[") and line.endswith("]"):
            try:
                section = _plugin_section(line[1:-1])
            except NexhenError:
                section = ""
            continue
        if not section:
            continue
        autoload = False
        path_part = line
        if "?" in line:
            path_part, options = line.split("?", 1)
            autoload = autoload_option(options)
        try:
            path = _plugin_path(path_part.strip())
        except NexhenError:
            continue
        entries.append({
            "section": section, "path": path, "name": posixpath.basename(path),
            "autoload": bool(autoload),
        })
    return entries


def dump_plugins(entries, old_text=None):
    lines = _header_from(old_text) if str(old_text or "").strip() else [
        "; Plugin rules per title.",
        "; [DEFAULT] applies to every title; [CUSA00001] applies to one title.",
        "; Add ?autoload to load a plugin when the title starts.",
        "; Saved by Prospero Studio.",
    ]
    if lines and lines[-1].strip():
        lines.append("")
    order = []
    groups = {}
    for entry in entries or []:
        section = entry["section"]
        if section not in groups:
            groups[section] = []
            order.append(section)
        groups[section].append(entry["path"] + ("?autoload" if entry.get("autoload") else ""))
    for section in order:
        lines.append("[%s]" % section)
        lines.extend(groups[section])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def list_plugins(cfg):
    with ftpclient.PS5FTP(cfg) as client:
        ini_text = client.read_text(PLUGINS_INI, missing_ok=True)
        try:
            raw_files = client.listdir(PLUGINS_DIR)
        except ftpclient.FTPError:
            raw_files = []
    files = []
    for item in raw_files:
        if item.get("dir") or not str(item.get("name") or "").lower().endswith(_PLUGIN_EXTS):
            continue
        files.append({
            "name": item["name"], "path": item.get("path") or posixpath.join(PLUGINS_DIR, item["name"]),
            "size": int(item.get("size") or 0),
        })
    files.sort(key=lambda item: item["name"].lower())
    known_paths = {item["path"] for item in files}
    entries = []
    for entry in parse_plugins(ini_text):
        item = dict(entry)
        item["present"] = (item["path"] in known_paths) if item["path"].startswith(PLUGINS_DIR + "/") else None
        entries.append(item)
    return {"ini_path": PLUGINS_INI, "dir": PLUGINS_DIR, "entries": entries, "files": files}


def save_plugins(cfg, raw_entries):
    if not isinstance(raw_entries, list):
        raise NexhenError("The plugin list is not valid.")
    if len(raw_entries) > 1000:
        raise NexhenError("Keep 1,000 plugin rules or fewer.")
    entries = []
    seen = set()
    for raw in raw_entries:
        if not isinstance(raw, dict):
            raise NexhenError("One plugin rule is not valid.")
        section = _plugin_section(raw.get("section"))
        path = _plugin_path(raw.get("path"))
        key = (section, path)
        if key in seen:
            continue
        seen.add(key)
        entries.append({
            "section": section, "path": path, "name": posixpath.basename(path),
            "autoload": bool(raw.get("autoload")),
        })
    with ftpclient.PS5FTP(cfg) as client:
        old_text = client.read_text(PLUGINS_INI, missing_ok=True)
        client.write_text(PLUGINS_INI, dump_plugins(entries, old_text))
    return {"ok": True, "ini_path": PLUGINS_INI, "entries": entries}
